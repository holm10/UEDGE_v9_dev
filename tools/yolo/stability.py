#!/usr/bin/env python3
"""Numerical-instability scan of converged UEDGE states (T466, epic T455 F8).

For each case (tools/yolo/cases.py) and its converged state (by default the T463 baseline's prepare/final.h5), five
indicators, each per region (core, SOL, PF; plus the plate-adjacent cells) and each with a stated threshold:

  a. oddeven   grid-scale (2-cell, checkerboard) content of up, phi, te, ti, ni, ng, poloidally (along ixp1, so cuts
               are followed) and radially. Per interior cell k with the 5-point window k-2..k+2 (guard cells allowed in
               the window): A = |2 d2(k) - d2(k-1) - d2(k+1)| / 16 (the amplitude of a pure (-1)^k mode; d2 is the
               second difference), g = |f(k+2) - f(k-2)| / 4 (smooth variation per cell; zero for the 2-cell mode),
               r = A / (A + g + floor). A cell is grid-scale if r > ODDEVEN_R, d2 alternates in sign over k-1, k, k+1
               and A > ODDEVEN_AMIN * max|f| on the line. A checkerboard MODE is a run of >= ODDEVEN_RUN consecutive
               grid-scale cells on one line (a single-cell spike flags at most 3).
  b. floors    negative densities in yl; te, ti, tg clipped by temin/tgmin in convsr_vo1 (the raw value from yl below
               the floor); te, ti within 2x of the floor; ng < 10 ngbackg and ni < 10 nzbackg (the artificial
               background sources are >= 10 % of the local loss); pwrebkg/pwribkg (tebg/tibg); and the flux limiters:
               the RHS change (max |d(yldot*sfscal)|) when a limiter group is switched off (factors x 1e20), plus the
               conductance ratio conxe, conxi, visx limited/unlimited per face. Switch values listed.
  c. traps     with the --debug build (-fcheck=all, -finit-real=snan): FPE traps (invalid and overflow, the build's
               -ffpe-trap without underflow, which exp() of large negative arguments raises by design; the Newton
               stage once more with divide-by-zero added, trap-zero-newton) switched on through
               libgfortran's set_fpe around every Fortran call (a Python extension has no Fortran main program, so the
               build's -ffpe-trap is not applied on its own); steps: set-up + RHS, a Newton solve (2 iterations),
               the RHS at a smooth and an odd-even perturbation, one time step from the perturbed state. A trap kills
               the step's process: the exit code and the log tail (gfortran backtrace, Python faulthandler) are kept.
  d. relax     perturb the converged state (smooth sin*sin and odd-even (-1)^(ix+iy), relative amplitude EPS_RELAX on
               ni, te, ti, ng, tg; up by EPS_RELAX * max|up|; phi by EPS_RELAX * te[eV]; interior cells only), advance
               with UeRun().converge (rundt.py; never an exmain loop) to t_stop, then a steady Newton solve. Decay:
               d(t) = max relative distance to the converged state over ni, up, te, ti, ng, phi (time slices); finding
               if d(t_end)/d(0) > RELAX_DECAY, if max d(t)/d(0) > RELAX_GROWTH, or if the steady solve from the
               relaxed state lands elsewhere (d > RELAX_SAME).
  e. spectrum  the Jacobian J = d yldot / d yl at the converged state: UEDGE's own (jac_calc via one exmain, the
               1/dtuse diagonal removed) for every case, and a full-RHS finite-difference J for neq <= DENSE_MAX.
               Time-stepping matrix M - dt J (M = 1 on differential rows, 0 on algebraic rows, as jac_calc): shift-
               invert Arnoldi (scipy eigs of (M - dt J)^-1 M, k = 8 largest |g|) for dt in DT_SCAN; g is the implicit-
               Euler amplification, lambda = (1 - 1/g)/dt. Dense generalized eigenvalues (scipy.linalg.eig(J, M)) for
               neq <= DENSE_MAX. Findings: |g| > 1 + 1e-6 at any dt, or Re(lambda) > GROWTH_MAX [1/s].

Commands:
  run      run the children (a/b static, c trap, d relax, e jac) for cases, then analyse; --tasks to choose
  analyse  analyse an output directory again (no runs)
  child    internal

The parent needs numpy (and scipy for e; without scipy e is reported infeasible). Example:
  <debug venv>/bin/python tools/yolo/stability.py run --python .venv/bin/python \
      --debug-python ../yolo-debug/.venv/bin/python --out ../data/T455/stability-v0.0-base
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from cases import DATA_ROOT  # noqa: E402
BASELINE = os.path.join(DATA_ROOT, "baseline-v0.0-base")

ODDEVEN_R = 0.3
ODDEVEN_AMIN = 1e-4
ODDEVEN_RUN = 4
ODDEVEN_FRAC = 0.05       # info only: grid-scale cells >= 5 % of the region's cells (a kink or a peak on a coarse
                          # grid flags up to 3 cells); a finding is a mode: a run of >= ODDEVEN_RUN cells
EPS_RELAX = 1e-2
EPS_TRAP = 1e-2
EPS_SMALL = 1e-4
RELAX_DECAY = 0.1
RELAX_GROWTH = 10.0
RELAX_SAME = 1e-4
LIMITER_ACTIVE = 1e-6     # max |d(yldot*sfscal)| when a limiter is switched off; ftol_conv is 1e-8
LIMITER_FACTOR = 0.5      # conductance limited/unlimited below this: the limiter removes > 50 %
DENSE_MAX = 1000
DT_SCAN = [1e-8, 1e-6, 1e-4, 1e-2, 1.0, 1e2]
GROWTH_MAX = 1.0          # 1/s
T_STOP = {"standin_dnull_imp2": 1e-2}
T_STOP_DEFAULT = 1.0
TIMEOUT = {"standin_dnull_imp2": 5400}
TIMEOUT_DEFAULT = 1800
JAC_REPEATS = 4

LIMITER_GROUPS = {
    "electron heat (flalfe)": (["flalfe"], ["flalfea"]),
    "ion heat (flalfi)": (["flalfi"], ["flalfia"]),
    "ion velocity/viscosity (flalfv)": (["flalfv"], ["flalfva"]),
    "gas density (flalfgx,gy,gxy)": (["flalfgx", "flalfgy", "flalfgxy"], ["flalfgxa", "flalfgya", "flalfgxya"]),
    "gas temperature (flalftgx,gy)": (["flalftgx", "flalftgy", "flalftgxy"], ["flalftgxa", "flalftgya"]),
    "gas velocity (flalfvgx,gy,gxy)": (["flalfvgx", "flalfvgy", "flalfvgxy"], ["flalfvgxa", "flalfvgya", "flalfvgxya"]),
}

SWITCHES = ["temin", "temin2", "tgmin", "tebg", "tibg", "iteb", "ngbackg", "ingb", "nzbackg", "inzb", "flalfe",
            "flalfi", "flalfv", "flalfgx", "flalfgy", "flalftgx", "flalfvgx", "isplflxl", "flalfepl", "flalfipl",
            "isflxlde", "isflxldi", "lmfplim", "isnfmiy", "itrap_negni", "itrap_negng", "ineudif", "isupgon",
            "isflxvar", "model_dt", "nufak", "isbcwdt", "nlimix", "nlimiy", "nlimgx", "nlimgy", "alfkxe", "alfkxi",
            "cfwjdotelim", "isphion", "isnewpot", "jaccliplim"]


# ---------------------------------------------------------------------------------------------------------------
# child side (inside a build's python)
# ---------------------------------------------------------------------------------------------------------------

class _Fpe:
    """FPE traps through libgfortran's set_fpe (bits: invalid 1, denormal 2, zero 4, overflow 8, underflow 16)."""

    def __init__(self, on, mask=1 | 4 | 8):
        self.fn = None
        self.mask = mask
        if not on:
            return
        import ctypes
        import ctypes.util
        import glob
        from uedge import bbb  # noqa: F401
        cands = ["/opt/homebrew/opt/gcc/lib/gcc/current/libgfortran.5.dylib"] + glob.glob("/usr/lib*/**/libgfortran.so.5",
                                                                                        recursive=True)
        for c in cands + [ctypes.util.find_library("gfortran") or ""]:
            if c and os.path.exists(c):
                lib = ctypes.CDLL(c)
                self.fn = lib._gfortran_set_fpe
                self.fn.argtypes = [ctypes.c_int]
                try:
                    so = lib._gfortran_set_options
                    arr = (ctypes.c_int * 7)(0, 0, 0, 1, 0, 1, 0)   # backtrace on (installs the signal handlers)
                    so(7, arr)
                except Exception:
                    pass
                self.lib = c
                break

    def __enter__(self):
        if self.fn:
            sys.stdout.flush()
            self.fn(self.mask)
        return self

    def __exit__(self, *a):
        if self.fn:
            self.fn(0)
        return False


def _prelude(spec):
    import numpy as np
    os.chdir(spec["rundir"])
    import reconverge
    reconverge._stub_matplotlib()
    import faulthandler
    faulthandler.enable()
    from uedge import bbb, com, grd, ppp  # noqa: F401
    from uedge.hdf5 import hdf5_restore
    ns = {"__name__": "__deck__", "__file__": spec["deck"]}
    with open(spec["deck"]) as f:
        code = compile(f.read(), spec["deck"], "exec")
    exec(code, ns)
    bbb.restart = 1
    hdf5_restore(spec["state"])
    return np, bbb, com, ns


def _init_state(bbb, fpe=None):
    """Set yl from the restored arrays: one exmain whose ftol is met at iteration 0 (no Newton step)."""
    bbb.dtreal = 1e20
    bbb.ftol = 1e30
    bbb.itermx = 1
    bbb.icntnunk = 0
    if fpe:
        with fpe:
            bbb.exmain()
    else:
        bbb.exmain()


def _rhs(np, bbb, fpe=None):
    if fpe:
        with fpe:
            bbb.pandf(-1, -1, bbb.neq, 1.0, bbb.yl, bbb.yldot)
    else:
        bbb.pandf(-1, -1, bbb.neq, 1.0, bbb.yl, bbb.yldot)
    n = int(bbb.neq)
    return np.array(bbb.yldot[:n]) * np.array(bbb.sfscal[:n])


def _labels(np, bbb, com):
    """Equation label per yl index (0-based): kind, ix, iy."""
    n = int(bbb.neq)
    kind = np.array(["?"] * n, dtype=object)

    def put(arr, name):
        a = np.asarray(arr)
        idx = a.ravel() - 1
        ok = (idx >= 0) & (idx < n)
        for i in np.unique(idx[ok]):
            kind[i] = name
    for i in range(int(com.nisp)):
        put(np.asarray(bbb.idxn)[:, :, i], "ni{}".format(i + 1))
    for i in range(int(com.nusp)):
        put(np.asarray(bbb.idxu)[:, :, i], "up{}".format(i + 1))
    put(bbb.idxte, "te")
    put(bbb.idxti, "ti")
    for i in range(int(com.ngsp)):
        put(np.asarray(bbb.idxg)[:, :, i], "ng{}".format(i + 1))
        put(np.asarray(bbb.idxtg)[:, :, i], "tg{}".format(i + 1))
    if int(bbb.isphion):
        put(bbb.idxphi, "phi")
    igyl = np.asarray(bbb.igyl)[:n]
    return [str(k) for k in kind], igyl[:, 0].tolist(), igyl[:, 1].tolist()


def _fields(np, bbb):
    return dict(ni=np.array(bbb.ni), up=np.array(bbb.up), te=np.array(bbb.te), ti=np.array(bbb.ti),
                ng=np.array(bbb.ng), tg=np.array(bbb.tg), phi=np.array(bbb.phi), ne=np.array(bbb.ne))


def _grid(np, bbb, com):
    return dict(nx=int(com.nx), ny=int(com.ny), nxpt=int(com.nxpt), ixlb=np.atleast_1d(com.ixlb).tolist(),
                ixrb=np.atleast_1d(com.ixrb).tolist(), ixpt1=np.atleast_1d(com.ixpt1).tolist(),
                ixpt2=np.atleast_1d(com.ixpt2).tolist(), iysptrx1=np.atleast_1d(com.iysptrx1).tolist(),
                iysptrx2=np.atleast_1d(com.iysptrx2).tolist(), neq=int(bbb.neq), nisp=int(com.nisp),
                nusp=int(com.nusp), ngsp=int(com.ngsp), geometry=bytes(np.asarray(com.geometry).ravel()[0]).decode().strip()
                if hasattr(com, "geometry") else "", isphion=int(bbb.isphion), zi=np.atleast_1d(bbb.zi).tolist())


def _val(bbb, name):
    import numpy as np
    try:
        v = getattr(bbb, name)
    except Exception:
        return None
    a = np.asarray(v)
    if a.size == 1:
        x = a.ravel()[0]
        return x.decode().strip() if isinstance(x, bytes) else float(x)
    return a.ravel()[:10].tolist()


def _child_static(spec, res):
    np, bbb, com, ns = _prelude(spec)
    _init_state(bbb)
    n = int(bbb.neq)
    f0 = _rhs(np, bbb)
    res["fnrm_max"] = float(np.max(np.abs(f0)))
    res["fnrm_l2"] = float(np.sqrt(np.sum(f0 ** 2)))
    res["grid"] = _grid(np, bbb, com)
    res["switches"] = {k: _val(bbb, k) for k in SWITCHES}
    kind, ixl, iyl = _labels(np, bbb, com)
    res["labels"] = dict(kind=kind, ix=ixl, iy=iyl)
    fl = _fields(np, bbb)
    ev = float(bbb.ev)
    yl = np.array(bbb.yl[:n])
    # raw (unclipped) temperatures and densities from yl, as convsr_vo1 forms them
    ennorm = float(bbb.ennorm)
    raw = {}
    nx, ny = int(com.nx), int(com.ny)
    te_raw = np.full((nx + 2, ny + 2), np.nan)
    ti_raw = np.full((nx + 2, ny + 2), np.nan)
    tg_raw = np.full((nx + 2, ny + 2, int(com.ngsp)), np.nan)
    ne = fl["ne"]
    nit = np.zeros_like(ne)
    for i in range(int(com.nisp)):
        if not (int(np.atleast_1d(bbb.isupgon)[0]) == 1 and float(np.atleast_1d(bbb.zi)[i]) == 0):
            nit = nit + fl["ni"][:, :, i]
    cng = float(np.atleast_1d(bbb.cngtgx)[0])
    for ix in range(nx + 2):
        for iy in range(ny + 2):
            if int(bbb.isteonxy[ix, iy]) == 1:
                nt = ne[ix, iy] if int(bbb.isflxvar) != 0 else float(bbb.nnorm)
                te_raw[ix, iy] = yl[bbb.idxte[ix, iy] - 1] * ennorm / (1.5 * nt)
            if int(bbb.istionxy[ix, iy]) == 1:
                nt = nit[ix, iy] + cng * fl["ng"][ix, iy, 0] if int(bbb.isflxvar) != 0 else float(bbb.nnorm)
                ti_raw[ix, iy] = yl[bbb.idxti[ix, iy] - 1] * ennorm / (1.5 * nt)
            for g in range(int(com.ngsp)):
                if int(bbb.istgonxy[ix, iy, g]) == 1:
                    nt = fl["ng"][ix, iy, g] if int(bbb.isflxvar) != 0 else float(np.atleast_1d(bbb.n0g)[g])
                    tg_raw[ix, iy, g] = yl[bbb.idxtg[ix, iy, g] - 1] * ennorm / (1.5 * nt)
    raw["te_raw"] = te_raw / ev
    raw["ti_raw"] = ti_raw / ev
    raw["tg_raw"] = tg_raw / ev
    # negative densities in yl
    neg = {}
    for i in range(int(com.nisp)):
        idx = np.asarray(bbb.idxn)[1:nx + 1, 1:ny + 1, i].ravel() - 1
        ok = (idx >= 0) & (idx < n)
        neg["ni{}".format(i + 1)] = int(np.sum(yl[idx[ok]] < 0))
    for g in range(int(com.ngsp)):
        idx = np.asarray(bbb.idxg)[1:nx + 1, 1:ny + 1, g].ravel() - 1
        ok = (idx >= 0) & (idx < n)
        neg["ng{}".format(g + 1)] = int(np.sum(yl[idx[ok]] < 0))
    res["negative_in_yl"] = neg
    arrays = dict(fl)
    arrays.update(raw)
    arrays["vol"] = np.array(com.vol)
    arrays["ixp1"] = np.array(bbb.ixp1)
    arrays["ixm1"] = np.array(bbb.ixm1)
    for k in ("pwrebkg", "pwribkg", "psorbgg", "conxe", "conxi", "visx"):
        try:
            arrays[k] = np.array(getattr(bbb, k))
        except Exception:
            pass
    # flux limiters off, one group at a time
    lim = {}
    for gname, (scal, arrs) in LIMITER_GROUPS.items():
        saved = {}
        for v in scal + arrs:
            try:
                saved[v] = np.array(getattr(bbb, v)).copy()
            except Exception:
                continue
        if not saved:
            continue
        for v, a in saved.items():
            setattr(bbb, v, a * 1e20)
        try:
            f1 = _rhs(np, bbb)
            d = np.abs(f1 - f0)
            i = int(np.argmax(d))
            ent = dict(max_dF=float(d[i]), at=dict(kind=kind[i], ix=ixl[i], iy=iyl[i]),
                       n_above=int(np.sum(d > LIMITER_ACTIVE)), vars=sorted(saved))
            by = {}
            for j in np.nonzero(d > LIMITER_ACTIVE)[0]:
                by[kind[j]] = by.get(kind[j], 0) + 1
            ent["by_kind"] = by
            if gname.startswith("electron"):
                arrays["conxe_unlim"] = np.array(bbb.conxe)
            if gname.startswith("ion heat"):
                arrays["conxi_unlim"] = np.array(bbb.conxi)
            if gname.startswith("ion velocity"):
                arrays["visx_unlim"] = np.array(bbb.visx)
        finally:
            for v, a in saved.items():
                setattr(bbb, v, a)
        lim[gname] = ent
    fchk = _rhs(np, bbb)
    res["limiter_restore_exact"] = bool(np.array_equal(fchk, f0))
    res["limiters"] = lim
    np.savez(os.path.join(spec["rundir"], "static.npz"), **arrays)


def _perturb_saved(np, bbb, com, shape, eps):
    nx, ny = int(com.nx), int(com.ny)
    ix = np.arange(nx + 2)[:, None]
    iy = np.arange(ny + 2)[None, :]
    if shape in ("smooth", "small"):
        s = np.sin(np.pi * (ix - 0.5) / nx) * np.sin(np.pi * (iy - 0.5) / ny)
    else:                  # oddeven, oddsmall
        s = (-1.0) ** (ix + iy)
    m = np.zeros((nx + 2, ny + 2))
    m[1:nx + 1, 1:ny + 1] = 1.0
    s = s * m
    ev = float(bbb.ev)
    for name in ("nis", "tes", "tis", "ngs", "tgs"):
        a = np.array(getattr(bbb, name))
        if a.ndim == 3:
            a = a * (1 + eps * s[:, :, None])
        else:
            a = a * (1 + eps * s)
        setattr(bbb, name, a)
    ups = np.array(bbb.ups)
    for i in range(ups.shape[2]):
        sc = np.max(np.abs(ups[:, :, i]))
        ups[:, :, i] = ups[:, :, i] + eps * sc * s
    bbb.ups = ups
    if int(bbb.isphion):
        bbb.phis = np.array(bbb.phis) + eps * s * np.array(bbb.tes) / ev


def _dist(np, cur, ref, nx, ny):
    """max over fields of max|cur - ref| / (max|ref| on the field), interior cells."""
    out = {}
    for k in ("ni", "up", "te", "ti", "ng", "phi"):
        if k not in cur or k not in ref:
            continue
        a = np.asarray(cur[k])[1:nx + 1, 1:ny + 1]
        b = np.asarray(ref[k])[1:nx + 1, 1:ny + 1]
        sc = np.max(np.abs(b)) + 1e-300
        out[k] = float(np.max(np.abs(a - b)) / sc)
    return out


def _child_relax(spec, res):
    np, bbb, com, ns = _prelude(spec)
    from uedge.hdf5 import hdf5_save
    _init_state(bbb)
    nx, ny = int(com.nx), int(com.ny)
    f0 = _rhs(np, bbb)
    ref = _fields(np, bbb)
    res["fnrm_ref_max"] = float(np.max(np.abs(f0)))
    _perturb_saved(np, bbb, com, spec["shape"], spec["eps"])
    _init_state(bbb)
    fp = _rhs(np, bbb)
    res["fnrm_perturbed_l2"] = float(np.sqrt(np.sum(fp ** 2)))
    d0 = _dist(np, _fields(np, bbb), ref, nx, ny)
    res["d0"] = d0
    from uedge.rundt import UeRun
    for stmt in spec.get("td", []):
        exec(stmt, ns)
    bbb.ftol = 1e-5
    bbb.stptol = 0.0
    t_stop = spec["t_stop"]
    t0 = time.time()
    err = None
    dt0 = 1e-9
    tries = []
    while True:
        r = UeRun()
        bbb.ftol = 1e-5
        bbb.stptol = 0.0
        bbb.itermx = 7     # _init_state left itermx = 1; converge sets its own only after its first step
        bbb.iterm = 0      # the set-up exmain stopped at iteration 0 (no Jacobian pair): converge takes its first step
        try:
            ok = r.converge(dtreal=dt0, t_stop=t_stop, itermx=7, savedir=spec["rundir"], savefname="relax",
                            ftol_min=1e-10, n_stor=12, storedist="log", tstor=(1e-7, t_stop))
        except Exception as e:
            ok, err = None, repr(e)
        tries.append(dict(dtreal=dt0, returned=ok, dt_tot=float(bbb.dt_tot), error=err))
        # None with no time advanced: converge could not take its first step; retry it 100x smaller (as reconverge)
        if err is None and ok is None and float(bbb.dt_tot) == 0.0 and dt0 > 1e-15:
            dt0 /= 100.0
            continue
        break
    res["converge_tries"] = tries
    res["converge_returned"] = ok
    res["converge_error"] = err
    res["converge_wall_s"] = time.time() - t0
    res["dt_tot"] = float(bbb.dt_tot)
    cv = r.classvars
    res["history"] = dict(dt_tot=[float(x) for x in cv.get("dt_tot", [])],
                          fnorm=[float(x) for x in cv.get("fnorm", [])])
    slices = []
    for j, t in enumerate(cv.get("slice_dt_tot", [])):
        cur = {k: cv["slice_" + k][j] for k in ("ni", "up", "te", "ti", "ng", "phi") if len(cv.get("slice_" + k, [])) > j}
        slices.append(dict(t=float(t), d=_dist(np, cur, ref, nx, ny)))
    res["slices"] = slices
    fe = _rhs(np, bbb)
    res["fnrm_end_l2"] = float(np.sqrt(np.sum(fe ** 2)))
    res["d_end"] = _dist(np, _fields(np, bbb), ref, nx, ny)
    hdf5_save(os.path.join(spec["rundir"], "relax_end.h5"))
    # steady solve from the relaxed state: does it land on the reference solution?
    try:
        bbb.dtreal = 1e20
        bbb.isbcwdt = int(spec.get("isbcwdt_deck", 0))
        bbb.ftol = 1e-10
        bbb.stptol = 1e-30
        bbb.itermx = 30
        bbb.icntnunk = 0
        bbb.exmain()
        res["newton_iterm"] = int(bbb.iterm)
    except Exception as e:
        res["newton_error"] = repr(e)
    fn = _rhs(np, bbb)
    res["fnrm_newton_max"] = float(np.max(np.abs(fn)))
    res["d_newton"] = _dist(np, _fields(np, bbb), ref, nx, ny)


def _child_jac(spec, res):
    np, bbb, com, ns = _prelude(spec)
    _init_state(bbb)
    n = int(bbb.neq)
    f0 = _rhs(np, bbb)
    res["fnrm_max"] = float(np.max(np.abs(f0)))
    kind, ixl, iyl = _labels(np, bbb, com)
    res["labels"] = dict(kind=kind, ix=ixl, iy=iyl)
    res["grid"] = _grid(np, bbb, com)
    yl0 = np.array(bbb.yl[:n]).copy()
    out = dict(iseqalg=np.array(bbb.iseqalg[:n]), sfscal=np.array(bbb.sfscal[:n]), suscal=np.array(bbb.suscal[:n]))
    # dense full-RHS forward-difference J (the dyl of jac_calc: del*(|y| + dylconst/suscal))
    if n <= DENSE_MAX and spec.get("dense", True):
        yld0 = np.array(bbb.yldot[:n]).copy()
        J = np.zeros((n, n))
        dl = float(getattr(bbb, "del"))
        suscal = out["suscal"]
        yl = bbb.yl
        for j in range(n):
            dy = dl * (abs(yl0[j]) + float(bbb.dylconst) / suscal[j])
            yl[j] = yl0[j] + dy
            bbb.pandf(-1, -1, n, 1.0, bbb.yl, bbb.yldot)
            J[:, j] = (np.array(bbb.yldot[:n]) - yld0) / dy
            yl[j] = yl0[j]
        bbb.pandf(-1, -1, n, 1.0, bbb.yl, bbb.yldot)
        out["J_fd"] = J
    # UEDGE's Jacobian: one exmain (forced: ftol, stptol tiny; itermx 1) at dtreal = 1e20; the raw (unscaled)
    # jac_calc matrix through the AIUE-47 capture hook (bbb.jac itself is scaled by sfscal and 1/suscal)
    bbb.dtreal = 1e20
    bbb.ftol = 1e-30
    bbb.stptol = 1e-30
    bbb.itermx = 1
    bbb.icntnunk = 0
    bbb.jaccapture = 1
    bbb.jaccapskip = 0
    bbb.jaccapcount = 0
    bbb.jaccapn = 0
    bbb.exmain()
    jaci = np.array(bbb.jaccapi[:n + 1, 0])
    nnz = int(jaci[-1] - 1)
    out["jac"] = np.array(bbb.jaccapv[:nnz, 0])
    out["jacj"] = np.array(bbb.jaccapj[:nnz, 0])
    out["jaci"] = jaci
    res["jaccapn"] = int(bbb.jaccapn)
    out["dtuse"] = np.array(bbb.dtuse[:n])
    res["nnz"] = nnz
    res["dtreal"] = float(bbb.dtreal)
    res["isbcwdt"] = int(bbb.isbcwdt)
    res["dtphi"] = float(bbb.dtphi)
    res["nufak"] = float(bbb.nufak)
    res["isbcwdt_td"] = 1 if any("isbcwdt = 1" in s for s in spec.get("td", [])) else 0
    np.savez(os.path.join(spec["rundir"], "jac.npz"), **out)


def _child_trap(spec, res):
    """Debug build. Steps in order; res is rewritten after each, so a killed process leaves the last step done."""
    rpath = os.path.join(spec["rundir"], "result.json")

    def mark(step, **kw):
        res.setdefault("steps", []).append(dict(step=step, **kw))
        with open(rpath, "w") as f:
            json.dump(res, f, indent=1, default=float)

    np, bbb, com, ns = _prelude(spec)
    # an EFIT-generated grid (gengrid = 1 with mhdgeo = 1) stops the debug build in grd (codsys passes the
    # unallocated xconst, nconst = 0, to fch: -fcheck=pointer); read the grid the optimised build wrote instead
    gsrc = os.path.join(os.path.dirname(spec["state"]), "gridue")
    if int(bbb.gengrid) == 1 and int(bbb.mhdgeo) == 1 and spec.get("gridue_workaround", True) and os.path.exists(gsrc):
        dst = os.path.join(spec["rundir"], "gridue")
        if os.path.lexists(dst):
            os.remove(dst)
        shutil.copy(gsrc, dst)
        bbb.gengrid = 0
        res["grid_from_gridue"] = gsrc
    fpe = _Fpe(True, spec.get("fpe_mask", 1 | 4 | 8))
    res["fpe_mask"] = fpe.mask
    res["fpe_lib"] = getattr(fpe, "lib", None)
    mark("deck+restore", ok=True)
    stage = spec["stage"]
    _init_state(bbb, fpe)
    n = int(bbb.neq)
    f0 = _rhs(np, bbb, fpe)
    mark("init+rhs", finite=bool(np.all(np.isfinite(f0))), fmax=float(np.max(np.abs(f0))))
    if stage == "newton":
        bbb.dtreal = 1e20
        bbb.ftol = 1e-19
        bbb.stptol = 1e-30
        bbb.itermx = 2
        bbb.icntnunk = 0
        with fpe:
            bbb.exmain()
        f1 = _rhs(np, bbb, fpe)
        mark("newton(2 it)", iterm=int(bbb.iterm), finite=bool(np.all(np.isfinite(f1))),
             fmax=float(np.max(np.abs(f1))))
    elif stage in ("smooth", "oddeven"):
        _perturb_saved(np, bbb, com, stage, EPS_TRAP)
        _init_state(bbb, fpe)
        f1 = _rhs(np, bbb, fpe)
        mark("perturbed rhs", finite=bool(np.all(np.isfinite(f1))), fmax=float(np.max(np.abs(f1))))
        for stmt in spec.get("td", []):
            exec(stmt, ns)
        bbb.dtreal = 1e-7
        bbb.ftol = 1e-8
        bbb.itermx = 7
        bbb.icntnunk = 0
        with fpe:
            bbb.exmain()
        f2 = _rhs(np, bbb, fpe)
        mark("one time step dt 1e-7", iterm=int(bbb.iterm), finite=bool(np.all(np.isfinite(f2))),
             fmax=float(np.max(np.abs(f2))))


def _child(spec_path):
    with open(spec_path) as f:
        spec = json.load(f)
    res = dict(case=spec["case"], task=spec["task"], error=None)
    t0 = time.time()
    try:
        dict(static=_child_static, relax=_child_relax, jac=_child_jac, trap=_child_trap)[spec["kind"]](spec, res)
        res["done"] = True
    except BaseException as e:
        import traceback
        res["error"] = "".join(traceback.format_exception_only(type(e), e)).strip()
        res["traceback"] = traceback.format_exc()
    res["wall_s"] = time.time() - t0
    with open(os.path.join(spec["rundir"], "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=float)


# ---------------------------------------------------------------------------------------------------------------
# parent side
# ---------------------------------------------------------------------------------------------------------------

def _state_of(case):
    p = os.path.join(BASELINE, case, "prepare", "summary.json")
    with open(p) as f:
        s = json.load(f)
    return s["final_state"]


def _run_child(python, case, task, kind, rundir, extra, timeout):
    import reconverge
    from cases import get
    c = get(case)
    if os.path.exists(rundir):
        shutil.rmtree(rundir)
    reconverge._link_case(c, rundir)
    spec = dict(rundir=rundir, deck=os.path.join(rundir, c["deck"]), case=case, task=task, kind=kind,
                td=c.get("td", []))
    spec.update(extra)
    sp = os.path.join(rundir, "spec.json")
    with open(sp, "w") as f:
        json.dump(spec, f, indent=1)
    env = dict(os.environ)
    env["HOME"] = rundir
    env["OMP_NUM_THREADS"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONPATH"] = HERE
    log = os.path.join(rundir, "run.log")
    t0 = time.time()
    with open(log, "w") as lf:
        try:
            p = subprocess.run([python, os.path.abspath(__file__), "child", sp], cwd=rundir, env=env, stdout=lf,
                               stderr=subprocess.STDOUT, timeout=timeout)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    rp = os.path.join(rundir, "result.json")
    res = {}
    if os.path.exists(rp):
        with open(rp) as f:
            res = json.load(f)
    res["exit"] = rc
    res["process_wall_s"] = time.time() - t0
    with open(log, errors="replace") as f:
        lines = f.read().splitlines()
    res["log_tail"] = lines[-40:]
    with open(os.path.join(rundir, "parent.json"), "w") as f:
        json.dump(res, f, indent=1, default=float)
    print("[{}] {} {} exit {} ({:.0f} s)".format(time.strftime("%H:%M:%S"), case, task, rc, time.time() - t0),
          flush=True)
    return res


def cmd_run(a):
    cases = a.cases.split(",")
    tasks = a.tasks.split(",")
    jobs = []
    for case in cases:
        state = a.state or _state_of(case)
        tmo = TIMEOUT.get(case, TIMEOUT_DEFAULT)
        base = os.path.join(a.out, case)
        if "static" in tasks:
            jobs.append((a.python, case, "static", "static", os.path.join(base, "static"), dict(state=state), tmo))
        if "jac" in tasks:
            jobs.append((a.python, case, "jac", "jac", os.path.join(base, "jac"), dict(state=state), tmo))
            for r in range(2, JAC_REPEATS + 1):   # determinism: the same Jacobian in fresh processes
                jobs.append((a.python, case, "jac-r{}".format(r), "jac", os.path.join(base, "jac-r{}".format(r)),
                             dict(state=state, dense=False), tmo))
        if "relax" in tasks:
            for shape in ("small", "smooth", "oddeven", "oddsmall"):
                # small: the smooth shape at EPS_SMALL (an unperturbed state cannot be time-stepped by converge: its
                # first step converges at iteration 0 without a Jacobian pair)
                jobs.append((a.python, case, "relax-" + shape, "relax", os.path.join(base, "relax-" + shape),
                             dict(state=state, shape=shape, eps=EPS_SMALL if shape in ("small", "oddsmall") else EPS_RELAX, t_stop=T_STOP.get(case, T_STOP_DEFAULT)),
                             tmo))
        if "trap" in tasks and a.debug_python:
            # invalid + overflow (the build's -ffpe-trap without underflow), and the Newton stage once more with
            # divide-by-zero added
            for stage in ("newton", "smooth", "oddeven"):
                jobs.append((a.debug_python, case, "trap-" + stage, "trap", os.path.join(base, "trap-" + stage),
                             dict(state=state, stage=stage, fpe_mask=1 | 8), tmo * 2))
            jobs.append((a.debug_python, case, "trap-zero-newton", "trap", os.path.join(base, "trap-zero-newton"),
                         dict(state=state, stage="newton", fpe_mask=1 | 4 | 8), tmo * 2))
    if a.only:
        keep = set(a.only.split(","))
        jobs = [j for j in jobs if j[2] in keep]
    # long jobs first
    jobs.sort(key=lambda j: (j[1] != "standin_dnull_imp2", not j[2].startswith("relax")))
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        list(ex.map(lambda j: _run_child(*j), jobs))
    cmd_analyse(a)


# --------------------------------------------------------------------------- analysis

def _load(path):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None


def _regions(np, g):
    nx, ny = g["nx"], g["ny"]
    reg = np.full((nx + 2, ny + 2), "", dtype=object)
    guards_x = set()
    for j in range(g["nxpt"]):
        guards_x.add(g["ixlb"][j])
        guards_x.add(g["ixrb"][j] + 1)
    for ix in range(1, nx + 1):
        if ix in guards_x:
            continue
        half = [j for j in range(g["nxpt"]) if g["ixlb"][j] <= ix <= g["ixrb"][j] + 1]
        j = half[0] if half else 0
        sep = g["iysptrx1"][j]
        for iy in range(1, ny + 1):
            if iy > sep:
                reg[ix, iy] = "SOL"
            elif g["ixpt1"][j] < ix <= g["ixpt2"][j]:
                reg[ix, iy] = "core"
            else:
                reg[ix, iy] = "PF"
    plate = np.zeros((nx + 2, ny + 2), dtype=bool)
    for j in range(g["nxpt"]):
        for ix in (g["ixlb"][j] + 1, g["ixrb"][j]):
            if 0 < ix <= nx:
                plate[ix, 1:ny + 1] = True
    return reg, plate, sorted(guards_x)


def _oddeven_line(np, vals):
    """vals: values along a line (guard cells included); returns r, A, alt arrays for centers 2..len-3."""
    f = np.asarray(vals, dtype=float)
    m = len(f)
    r = np.zeros(m)
    A = np.zeros(m)
    alt = np.zeros(m, dtype=bool)
    if m < 5:
        return r, A, alt
    d2 = np.zeros(m)
    d2[1:-1] = f[2:] - 2 * f[1:-1] + f[:-2]
    scale = np.max(np.abs(f)) + 1e-300
    floor = 1e-6 * scale
    for k in range(2, m - 2):
        A[k] = abs(2 * d2[k] - d2[k - 1] - d2[k + 1]) / 16.0
        g = abs(f[k + 2] - f[k - 2]) / 4.0
        r[k] = A[k] / (A[k] + g + floor)
        alt[k] = (d2[k - 1] * d2[k] < 0) and (d2[k] * d2[k + 1] < 0) and A[k] > ODDEVEN_AMIN * scale
    return r, A, alt


def _analyse_oddeven(np, arrs, g, reg, plate):
    nx, ny = g["nx"], g["ny"]
    fields = {}
    for i in range(g["nusp"]):
        fields["up{}".format(i + 1)] = arrs["up"][:, :, i]
    if g["isphion"]:
        fields["phi"] = arrs["phi"]
    fields["te"] = arrs["te"]
    fields["ti"] = arrs["ti"]
    fields["ni1"] = arrs["ni"][:, :, 0]
    fields["ng1"] = arrs["ng"][:, :, 0]
    ixp1 = arrs["ixp1"]
    out = {}
    for fname, F in fields.items():
        res = {}
        for direction in ("poloidal", "radial"):
            flag = np.zeros((nx + 2, ny + 2), dtype=bool)
            rmax = np.zeros((nx + 2, ny + 2))
            runs = []
            if direction == "radial":
                lines = [[(ix, iy) for iy in range(0, ny + 2)] for ix in range(1, nx + 1)]
            else:
                lines = []
                guards = set(g["ixlb"]) | set(ix + 1 for ix in g["ixrb"])
                for iy in range(1, ny + 1):
                    seen = set()
                    for s in sorted(set(g["ixlb"])):
                        line = [s]
                        seen.add(s)
                        ix = s
                        while True:
                            nxt = int(ixp1[ix, iy])
                            if nxt == ix or nxt in seen or not (0 <= nxt <= nx + 1):
                                break
                            line.append(nxt)
                            seen.add(nxt)
                            if nxt in guards:
                                break
                            ix = nxt
                        lines.append([(i, iy) for i in line])
                    for ix0 in range(1, nx + 1):     # closed rings (core): wrap the window
                        if ix0 in seen or ix0 in guards:
                            continue
                        ring = [ix0]
                        seen.add(ix0)
                        ix = ix0
                        closed = False
                        while True:
                            nxt = int(ixp1[ix, iy])
                            if nxt == ix0:
                                closed = True
                                break
                            if nxt in seen or nxt == ix or not (0 <= nxt <= nx + 1):
                                break
                            ring.append(nxt)
                            seen.add(nxt)
                            ix = nxt
                        if closed and len(ring) >= 5:
                            ring = ring[-2:] + ring + ring[:2]
                        lines.append([(i, iy) for i in ring])
            for line in lines:
                vals = [F[c] for c in line]
                r, A, alt = _oddeven_line(np, vals)
                cur = []
                for k, c in enumerate(line):
                    if reg[c] == "":
                        if cur:
                            runs.append(cur)
                            cur = []
                        continue
                    rmax[c] = max(rmax[c], r[k])
                    if alt[k] and r[k] > ODDEVEN_R:
                        flag[c] = True
                        cur.append(c)
                    else:
                        if cur:
                            runs.append(cur)
                        cur = []
                if cur:
                    runs.append(cur)
            per = {}
            for rname in ("core", "SOL", "PF", "plate-adjacent"):
                if rname == "plate-adjacent":
                    mask = plate & (reg != "")
                else:
                    mask = reg == rname
                ncell = int(np.sum(mask))
                if ncell == 0:
                    continue
                nflag = int(np.sum(flag & mask))
                modes = [rr for rr in runs if len(rr) >= ODDEVEN_RUN and all(mask[c] for c in rr)]
                longest = max([len(rr) for rr in runs if any(mask[c] for c in rr)] or [0])
                frac = nflag / ncell
                per[rname] = dict(cells=ncell, gridscale_cells=nflag, frac=round(frac, 4),
                                  r_max=round(float(np.max(rmax[mask])), 4), longest_run=longest,
                                  mode_runs=len(modes),
                                  example=[list(map(int, modes[0][0])), list(map(int, modes[0][-1]))] if modes else None,
                                  info=bool(frac >= ODDEVEN_FRAC and nflag >= 2), above=bool(modes))
            res[direction] = per
        out[fname] = res
    return out


def _analyse_floors(np, st, arrs, g, reg, plate):
    sw = st["switches"]
    nx, ny = g["nx"], g["ny"]
    interior = reg != ""
    out = dict(negative_in_yl=st["negative_in_yl"])
    temin = sw["temin"]
    tgmin = sw["tgmin"]

    def count(mask):
        d = {}
        for rname in ("core", "SOL", "PF"):
            m = mask & (reg == rname)
            if np.any(reg == rname):
                d[rname] = int(np.sum(m))
        d["plate-adjacent"] = int(np.sum(mask & plate & interior))
        return d
    with np.errstate(invalid="ignore"):
        te_raw = np.nan_to_num(arrs["te_raw"], nan=np.inf)
        ti_raw = np.nan_to_num(arrs["ti_raw"], nan=np.inf)
        out["te_clipped_by_temin"] = count((te_raw < temin) & interior)
        out["ti_clipped_by_temin"] = count((ti_raw < temin) & interior)
        out["te_below_2temin"] = count((te_raw < 2 * temin) & interior)
        out["ti_below_2temin"] = count((ti_raw < 2 * temin) & interior)
        out["te_min_eV"] = float(np.min(arrs["te"][interior]) / 1.602176634e-19)
        out["ti_min_eV"] = float(np.min(arrs["ti"][interior]) / 1.602176634e-19)
        tg = arrs["tg_raw"]
        for gi in range(g["ngsp"]):
            t = np.nan_to_num(tg[:, :, gi], nan=np.inf)
            if np.any(np.isfinite(t[interior])):
                out["tg{}_clipped_by_tgmin".format(gi + 1)] = count((t < tgmin) & interior)
    ngb = sw["ngbackg"] if isinstance(sw["ngbackg"], list) else [sw["ngbackg"]]
    nzb = sw["nzbackg"] if isinstance(sw["nzbackg"], list) else [sw["nzbackg"]]
    for gi in range(g["ngsp"]):
        ng = arrs["ng"][:, :, gi]
        out["ng{}_below_10ngbackg".format(gi + 1)] = count((ng < 10 * ngb[gi]) & interior)
        out["ng{}_min".format(gi + 1)] = float(np.min(ng[interior]))
    for i in range(g["nisp"]):
        ni = arrs["ni"][:, :, i]
        out["ni{}_below_10nzbackg".format(i + 1)] = count((ni < 10 * nzb[i]) & interior)
        out["ni{}_min".format(i + 1)] = float(np.min(ni[interior]))
    vol = arrs["vol"]
    for k in ("pwrebkg", "pwribkg"):
        if k in arrs:
            out[k + "_W"] = float(np.sum((arrs[k] * vol)[interior]))
    if "psorbgg" in arrs:
        out["psorbgg_total"] = [float(np.sum(arrs["psorbgg"][:, :, gi][interior])) for gi in range(g["ngsp"])]
    # limiter conductance ratios
    ratios = {}
    for k, ku in (("conxe", "conxe_unlim"), ("conxi", "conxi_unlim")):
        if k in arrs and ku in arrs:
            a, b = arrs[k], arrs[ku]
            with np.errstate(divide="ignore", invalid="ignore"):
                q = np.where(np.abs(b) > 0, a / b, 1.0)
            ratios[k] = dict(min=float(np.min(q[interior])), faces_below=count((q < LIMITER_FACTOR) & interior))
    if "visx" in arrs and "visx_unlim" in arrs:
        a, b = arrs["visx"][:, :, 0], arrs["visx_unlim"][:, :, 0]
        with np.errstate(divide="ignore", invalid="ignore"):
            q = np.where(np.abs(b) > 0, a / b, 1.0)
        ratios["visx(1)"] = dict(min=float(np.min(q[interior])), faces_below=count((q < LIMITER_FACTOR) & interior))
    out["limiter_conductance_ratio"] = ratios
    out["limiters_rhs"] = st["limiters"]
    out["limiter_restore_exact"] = st.get("limiter_restore_exact")
    return out


def _analyse_spectrum(np, jr, jpath):
    try:
        import scipy.sparse as sp
        import scipy.sparse.linalg as spla
        import scipy.linalg as la
    except ImportError:
        return dict(infeasible="scipy not importable in the analysing python")
    d = np.load(jpath, allow_pickle=False)
    n = jr["grid"]["neq"]
    kind = jr["labels"]["kind"]
    ixl, iyl = jr["labels"]["ix"], jr["labels"]["iy"]
    jaci = d["jaci"] - 1
    J = sp.csr_matrix((d["jac"], d["jacj"] - 1, jaci), shape=(n, n)).tolil()
    iseqalg = d["iseqalg"]
    isbcwdt = jr.get("isbcwdt", 0)
    dtuse = d["dtuse"]
    diffrow = np.array([(iseqalg[i] * (1 - isbcwdt)) == 0 for i in range(n)])
    # remove jac_calc's -1/dtuse on the differential rows (dtreal = 1e20 there)
    for i in range(n):
        if diffrow[i] and dtuse[i] > 0:
            J[i, i] = J[i, i] + 1.0 / dtuse[i]
    J = J.tocsc()
    Mdiag = diffrow.astype(float)
    M = sp.diags(Mdiag).tocsc()
    out = dict(neq=n, nnz=int(J.nnz), algebraic_rows=int(np.sum(~diffrow)))

    def lab(v):
        i = int(np.argmax(np.abs(v)))
        return "{}({},{})".format(kind[i], ixl[i], iyl[i])

    scan = []
    for dt in DT_SCAN:
        A = (M - dt * J).tocsc()
        try:
            lu = spla.splu(A)
            op = spla.LinearOperator((n, n), matvec=lambda v: lu.solve(M @ v), dtype=float)
            k = min(8, n - 2)
            t0 = time.time()
            gv, vec = spla.eigs(op, k=k, which="LM", tol=1e-8, maxiter=3000, ncv=min(n - 1, 40))
            ent = []
            for j in np.argsort(-np.abs(gv)):
                gg = gv[j]
                lam = (1 - 1 / gg) / dt if abs(gg) > 0 else complex("nan")
                ent.append(dict(g_abs=float(abs(gg)), lam_re=float(lam.real), lam_im=float(lam.imag),
                                where=lab(vec[:, j])))
            print("  arnoldi n {} dt {:g}: max|g| {:.8g} ({:.0f} s)".format(n, dt, float(np.max(np.abs(gv))),
                                                                       time.time() - t0), flush=True)
            scan.append(dict(dt=dt, gmax=float(np.max(np.abs(gv))), top=ent[:4], wall_s=time.time() - t0,
                             above=bool(np.max(np.abs(gv)) > 1 + 1e-6)))
        except Exception as e:
            scan.append(dict(dt=dt, error=repr(e)))
    out["arnoldi_uedge_jac"] = scan
    out["arnoldi_max_g"] = max([s.get("gmax", 0) for s in scan] or [0])

    def dense(Jd, name):
        w, vr = la.eig(Jd, np.diag(Mdiag))
        fin = np.isfinite(w)
        w, vr = w[fin], vr[:, fin]
        order = np.argsort(-w.real)
        top = [dict(re=float(w[j].real), im=float(w[j].imag), where=lab(vr[:, j])) for j in order[:6]]
        return dict(n_finite=int(np.sum(fin)), n_re_pos=int(np.sum(w.real > 0)),
                    n_re_above=int(np.sum(w.real > GROWTH_MAX)), max_re=float(w.real.max()),
                    min_re=float(w.real.min()), max_abs_im=float(np.max(np.abs(w.imag))), top=top), w

    if n <= DENSE_MAX:
        r1, w1 = dense(J.toarray(), "uedge")
        out["dense_uedge_jac"] = r1
        if "J_fd" in d.files:
            Jfd = d["J_fd"]
            r2, w2 = dense(Jfd, "fd")
            out["dense_fullrhs_fd_jac"] = r2
            Ju = J.toarray()
            diff = np.abs(Ju - Jfd)
            sc = np.maximum(np.abs(Jfd), np.abs(Ju)).max(axis=1)[:, None] + 1e-300
            rel = diff / sc
            i, j = np.unravel_index(np.argmax(rel), rel.shape)
            out["uedge_vs_fd_jac"] = dict(max_rowrel=float(rel[i, j]), at_row="{}({},{})".format(kind[i], ixl[i], iyl[i]),
                                          at_col="{}({},{})".format(kind[j], ixl[j], iyl[j]),
                                          entries_rowrel_above_1e_3=int(np.sum(rel > 1e-3)))
    return out


def _analyse_repeats(np, base):
    """Raw UEDGE Jacobian of the same state in JAC_REPEATS fresh processes: identical bit for bit?"""
    runs = []
    ref = None
    for r in range(1, JAC_REPEATS + 1):
        d = os.path.join(base, "jac" if r == 1 else "jac-r{}".format(r))
        rr = _load(os.path.join(d, "result.json"))
        if rr is None:
            continue
        ent = dict(run=r, nnz=rr.get("nnz"), error=rr.get("error"))
        p = os.path.join(d, "jac.npz")
        if rr.get("nnz") is not None and os.path.exists(p):
            z = np.load(p)
            cur = (z["jaci"], z["jacj"], z["jac"])
            if ref is None:
                ref = cur
                ent["identical_to_run1"] = True
            else:
                same = all(a.shape == b.shape and np.array_equal(a, b) for a, b in zip(cur, ref))
                ent["identical_to_run1"] = bool(same)
        runs.append(ent)
    nn = set(e["nnz"] for e in runs)
    errs = [e["error"] for e in runs if e["error"]]
    return dict(runs=runs, deterministic=bool(len(nn) == 1 and not errs and
                                              all(e.get("identical_to_run1") for e in runs)),
                above=not bool(len(nn) == 1 and not errs and all(e.get("identical_to_run1") for e in runs)))


def _analyse_relax(rr):
    if rr is None:
        return None
    if rr.get("error") and "d0" not in rr:
        return dict(error=rr.get("error"), exit=rr.get("exit"))
    d0 = max(rr["d0"].values()) if rr.get("d0") else float("nan")
    de = max(rr["d_end"].values()) if rr.get("d_end") else float("nan")
    dn = max(rr["d_newton"].values()) if rr.get("d_newton") else float("nan")
    sl = [(s["t"], max(s["d"].values()), max(s["d"], key=s["d"].get)) for s in rr.get("slices", []) if s["d"]]
    d1 = sl[0][1] if sl else d0
    jump = dict(ratio=d1 / d0 if d0 else None, field=sl[0][2] if sl else None, t=sl[0][0] if sl else None)
    dmax = max([x[1] for x in sl] or [d1])
    ref = max(d0, d1)
    out = dict(d0=d0, d_end=de, decay=de / ref if ref else None, growth=dmax / d1 if d1 else None, jump=jump,
               d_newton=dn, t_end=rr.get("dt_tot"), converge_returned=rr.get("converge_returned"),
               steps=len(rr["history"]["dt_tot"]), fnrm_perturbed=rr.get("fnrm_perturbed_l2"),
               fnrm_end=rr.get("fnrm_end_l2"), fnrm_newton_max=rr.get("fnrm_newton_max"),
               wall_s=rr.get("converge_wall_s"), d_end_by_field=rr.get("d_end"), d_newton_by_field=rr.get("d_newton"),
               slices=[(x[0], x[1]) for x in sl], error=rr.get("error") or rr.get("converge_error"),
               first_dt=[t["dtreal"] for t in rr.get("converge_tries", [])],
               exit=rr.get("exit"))
    if not d0:   # the unperturbed control: the state must stay (and the steady solve return to it)
        out["decay"] = out["growth"] = None
        out["above"] = bool(not (de <= RELAX_SAME) or not (dn <= RELAX_SAME))
        return out
    out["above"] = bool((out["decay"] is not None and out["decay"] > RELAX_DECAY) or
                        (out["growth"] is not None and out["growth"] > RELAX_GROWTH) or
                        not (dn <= RELAX_SAME))
    return out


def _analyse_trap(tr):
    if tr is None:
        return None
    steps = tr.get("steps", [])
    killed = tr.get("exit") not in (0, None)
    tail = tr.get("log_tail", [])
    if tr.get("_log") and os.path.exists(tr["_log"]):
        with open(tr["_log"], errors="replace") as f:
            tail = f.read().splitlines()
    keep = [l for l in tail if any(s in l for s in ("Fortran runtime", "Program received", "At line", "Error",
                                                    "error", "Fatal", "signal", "Index", "bound"))]
    nonfinite = [s["step"] for s in steps if s.get("finite") is False]
    return dict(exit=tr.get("exit"), steps_done=[s["step"] for s in steps], nonfinite=nonfinite,
                error=tr.get("error"), killed=killed, log=keep[-25:], wall_s=tr.get("process_wall_s"),
                above=bool(killed or nonfinite or tr.get("error")))


def cmd_analyse(a):
    import numpy as np
    cases = a.cases.split(",")
    summary = {}
    for case in cases:
        base = os.path.join(a.out, case)
        cs = {}
        st = _load(os.path.join(base, "static", "result.json"))
        if st and st.get("grid"):
            g = st["grid"]
            arrs = dict(np.load(os.path.join(base, "static", "static.npz"), allow_pickle=False))
            reg, plate, gx = _regions(np, g)
            cs["grid"] = dict(g, guard_ix=gx, regions={r: int(np.sum(reg == r)) for r in ("core", "SOL", "PF")})
            cs["fnrm_state_max"] = st["fnrm_max"]
            cs["oddeven"] = _analyse_oddeven(np, arrs, g, reg, plate)
            cs["floors"] = _analyse_floors(np, st, arrs, g, reg, plate)
            cs["switches"] = st["switches"]
        elif st:
            cs["static_error"] = st.get("error")
        jr = _load(os.path.join(base, "jac", "result.json"))
        if jr and jr.get("grid") and os.path.exists(os.path.join(base, "jac", "jac.npz")):
            jp = os.path.join(base, "jac", "jac.npz")
            cache = os.path.join(base, "jac", "spectrum.json")
            c = _load(cache)
            if c and c.get("_jac_mtime") == os.path.getmtime(jp):
                cs["spectrum"] = c
            else:
                try:
                    cs["spectrum"] = _analyse_spectrum(np, jr, jp)
                except Exception as e:
                    cs["spectrum"] = dict(error=repr(e))
                cs["spectrum"]["_jac_mtime"] = os.path.getmtime(jp)
                with open(cache, "w") as f:
                    json.dump(cs["spectrum"], f, indent=1, default=str)
        elif jr:
            cs["spectrum"] = dict(error=jr.get("error"), exit=jr.get("exit"))
        cs["jac_determinism"] = _analyse_repeats(np, base)
        cs["relax"] = {s: _analyse_relax(_load(os.path.join(base, "relax-" + s, "parent.json")))
                       for s in ("small", "smooth", "oddeven", "oddsmall")}
        cs["trap"] = {s: _analyse_trap(dict(_load(os.path.join(base, "trap-" + s, "parent.json")) or {},
                                            _log=os.path.join(base, "trap-" + s, "run.log"))
                                       if _load(os.path.join(base, "trap-" + s, "parent.json")) else None)
                      for s in ("newton", "smooth", "oddeven", "zero-newton")}
        summary[case] = cs
    with open(os.path.join(a.out, "stability.json"), "w") as f:
        json.dump(summary, f, indent=1, default=str)
    with open(os.path.join(a.out, "stability.md"), "w") as f:
        f.write(_markdown(summary))
    print("wrote", os.path.join(a.out, "stability.md"))


def _fmt(x, p=3):
    if x is None:
        return "-"
    if isinstance(x, float):
        return "{:.{}g}".format(x, p)
    return str(x)


def _markdown(S):
    L = ["# Instability scan (T466, F8)", "",
         "Thresholds: odd-even r > {} with alternating d2 and A > {} max|f| per cell; info if >= {:.0%} of a "
         "region's cells are grid-scale; above (a checkerboard mode) if a run of >= {} consecutive grid-scale cells. Relax: eps {}; d = max over fields of max|f - f*|/max|f*|; above if "
         "d_end/max(d0, d(first slice)) > {}, max d/d(first slice) > {} or the steady "
         "solve lands > {} away. Limiters: active if max|d(yldot*sfscal)| > {} when off; conductance factor < {}. "
         "Spectrum: |g| > 1 + 1e-6 (implicit Euler, dt in {}) or Re(lambda) > {} 1/s.".format(
             ODDEVEN_R, ODDEVEN_AMIN, ODDEVEN_FRAC, ODDEVEN_RUN, EPS_RELAX, RELAX_DECAY, RELAX_GROWTH, RELAX_SAME,
             LIMITER_ACTIVE, LIMITER_FACTOR, DT_SCAN, GROWTH_MAX), ""]
    for case, cs in S.items():
        L += ["## " + case, ""]
        g = cs.get("grid")
        if g:
            L.append("Grid {}x{}, neq {}, regions {}; guard ix {}; state fmax {}.".format(
                g["nx"], g["ny"], g["neq"], g["regions"], g["guard_ix"], _fmt(cs.get("fnrm_state_max"))))
            L.append("")
            L += ["### a. Odd-even", "", "| field | dir | region | cells | grid-scale | frac | r max | longest run | "
                  "mode runs | above |", "|---|---|---|---|---|---|---|---|---|---|"]
            for fn, fr in cs["oddeven"].items():
                for d, per in fr.items():
                    for rn, e in per.items():
                        L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                            fn, d, rn, e["cells"], e["gridscale_cells"], e["frac"], e["r_max"], e["longest_run"],
                            e["mode_runs"], "**yes**" if e["above"] else ("info" if e["info"] else "no")))
            L.append("")
            fl = cs["floors"]
            L += ["### b. Floors and limiters", ""]
            for k, v in fl.items():
                if k in ("limiters_rhs", "limiter_conductance_ratio"):
                    continue
                L.append("- {}: {}".format(k, v))
            L.append("- conductance limited/unlimited: {}".format(fl["limiter_conductance_ratio"]))
            L += ["", "| limiter group | max |dF| off | where | eqs > {} | by kind |".format(LIMITER_ACTIVE),
                  "|---|---|---|---|---|"]
            for gname, e in fl["limiters_rhs"].items():
                L.append("| {} | {} | {}({},{}) | {} | {} |".format(gname, _fmt(e["max_dF"]), e["at"]["kind"],
                                                                     e["at"]["ix"], e["at"]["iy"], e["n_above"],
                                                                     e["by_kind"]))
            L += ["", "Switches: " + ", ".join("{}={}".format(k, v) for k, v in cs["switches"].items()), ""]
        L += ["### c. Traps (debug build)", ""]
        for s, t in cs["trap"].items():
            if t is None:
                L.append("- {}: not run".format(s))
                continue
            L.append("- {}: exit {}, steps {}, nonfinite {}, error {}, wall {} s{}".format(
                s, t["exit"], t["steps_done"], t["nonfinite"], t["error"], _fmt(t["wall_s"]),
                " **ABOVE**" if t["above"] else ""))
            for l in t["log"][-8:] if t["above"] else []:
                L.append("    - `{}`".format(l.strip()[:160]))
        L += ["", "### d. Relaxation", ""]
        for s, r in cs["relax"].items():
            if r is None:
                L.append("- {}: not run".format(s))
                continue
            if "d0" not in r:
                L.append("- {}: error {} (exit {})".format(s, r.get("error"), r.get("exit")))
                continue
            L.append("- {}: d0 {}, first slice d {} at {} s ({}), t_end {} s ({} steps, {} s wall), d_end {} (decay "
                     "{}), growth after the first slice {}, fnrm {} -> {}; steady solve: d {} fmax {}{}".format(
                         s, _fmt(r["d0"]), _fmt(r["jump"]["ratio"] * r["d0"] if r["jump"]["ratio"] else (r["slices"][0][1] if r["slices"] else None)),
                         _fmt(r["jump"]["t"]), r["jump"]["field"], _fmt(r["t_end"]), r["steps"], _fmt(r["wall_s"]),
                         _fmt(r["d_end"]), _fmt(r["decay"]), _fmt(r["growth"]), _fmt(r["fnrm_perturbed"]),
                         _fmt(r["fnrm_end"]),
                         _fmt(r["d_newton"]), _fmt(r["fnrm_newton_max"]), " **ABOVE**" if r["above"] else ""))
            if r.get("first_dt") and len(r["first_dt"]) > 1:
                L.append("    - first step: converge could not start at dtreal {}; started at {}".format(
                    r["first_dt"][:-1], r["first_dt"][-1]))
            L.append("    - slices (t, d): " + ", ".join("({}, {})".format(_fmt(t), _fmt(d)) for t, d in r["slices"]))
            if r.get("error"):
                L.append("    - error: {}".format(r["error"]))
        L += ["", "### e. Spectrum", ""]
        jd = cs.get("jac_determinism")
        if jd:
            L.append("- UEDGE Jacobian in {} fresh processes: {}{}".format(
                len(jd["runs"]), "; ".join("run {} nnz {}{}{}".format(e["run"], e["nnz"],
                                                                      "" if e.get("identical_to_run1") else " (differs)",
                                                                      " error " + e["error"] if e["error"] else "")
                                           for e in jd["runs"]), " **NONDETERMINISTIC**" if jd["above"] else
                " (identical bit for bit)"))
        sp_ = cs.get("spectrum")
        if not sp_:
            L.append("- not run")
        elif "infeasible" in sp_ or "error" in sp_:
            L.append("- {}".format(sp_))
        else:
            L.append("- neq {}, nnz {}, algebraic rows {}; Arnoldi max |g| {}".format(
                sp_["neq"], sp_["nnz"], sp_["algebraic_rows"], _fmt(sp_["arnoldi_max_g"])))
            for s in sp_["arnoldi_uedge_jac"]:
                if "error" in s:
                    L.append("    - dt {}: {}".format(s["dt"], s["error"]))
                    continue
                L.append("    - dt {}: max |g| {}{}; top: {}".format(
                    s["dt"], _fmt(s["gmax"], 8), " **ABOVE**" if s["above"] else "",
                    "; ".join("|g| {} lam {}{:+.3g}i at {}".format(_fmt(t["g_abs"], 6), _fmt(t["lam_re"]), t["lam_im"],
                                                                   t["where"]) for t in s["top"][:3])))
            for key in ("dense_uedge_jac", "dense_fullrhs_fd_jac"):
                if key in sp_:
                    e = sp_[key]
                    L.append("- {}: finite {}, Re>0: {}, Re>{}: {}, max Re {}, min Re {}, max |Im| {}; top: {}".format(
                        key, e["n_finite"], e["n_re_pos"], GROWTH_MAX, e["n_re_above"], _fmt(e["max_re"]),
                        _fmt(e["min_re"]), _fmt(e["max_abs_im"]),
                        "; ".join("{}{:+.3g}i at {}".format(_fmt(t["re"]), t["im"], t["where"]) for t in e["top"][:4])))
            if "uedge_vs_fd_jac" in sp_:
                L.append("- UEDGE J vs full-RHS FD J: {}".format(sp_["uedge_vs_fd_jac"]))
        L.append("")
    return "\n".join(L) + "\n"


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "child":
        _child(sys.argv[2])
        return
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("run", "analyse"):
        q = sub.add_parser(name)
        q.add_argument("--out", required=True)
        q.add_argument("--cases", default="standin_dnull_imp2,d3dHsm,box2,input_example")
        if name == "run":
            q.add_argument("--python", required=True, help="python of the build under test (optimised)")
            q.add_argument("--debug-python", default=None, help="python of the --debug build (traps)")
            q.add_argument("--tasks", default="static,jac,relax,trap")
            q.add_argument("--state", default=None, help="state file (default: the T463 baseline prepare state)")
            q.add_argument("--jobs", type=int, default=4)
            q.add_argument("--only", default=None, help="run only these task names (e.g. relax-oddeven,trap-newton)")
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.cmd == "run":
        cmd_run(a)
    else:
        cmd_analyse(a)


if __name__ == "__main__":
    main()
