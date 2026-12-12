#!/usr/bin/env python3
"""Jacobian-RHS consistency check of a UEDGE build (T465, epic T455 F7).

Four parts, each run per case in fresh subprocesses of a build's python (one case per process, uedge-gotchas.md):

  (a) dd       directional derivative in nksol's scaled variables: Jhat v against [Fhat(y + eps v/su) - Fhat(y)]/eps
               (forward) and the central difference, Jhat = diag(sfscal) J diag(1/suscal), Fhat = sfscal*F, over an eps
               sweep. J is the Jacobian jac_calc returned (raw capture, bbb.jaccapture), with its -1/dtuse, -1/dtphi
               and -nufak diagonal terms removed (recomputed here exactly as jac_calc adds them). v: random in [-1, 1]
               over all variables, and restricted to one variable type (ni, up, te, ti, ng, tg, phi). A second capture
               at del2 = 10*del gives J's own finite-difference error, |(Jhat(del) - Jhat(del2)) v|, per row.
  (b) columns  locality: per column, the stored (windowed, banded) Jacobian column against the column from full
               evaluations (xc = yc = -1) at the same perturbation dyl = del*(|y| + dylconst/suscal), plus the
               column from a local evaluation made here from the unperturbed state (separates the window miss from
               jac_calc's history and band). Mismatching columns are re-run at two larger perturbations: a missed
               coupling keeps its size in J units, round-off falls as 1/dyl.
  (c) omp      the same capture in the OpenMP build: OMPParallelJac = 0 and 1 at 1, 2, 4 threads, compared with the
               serial build's Jacobian entry by entry, and the dd test at one eps. --pandf1: OMPParallelPandf1 = 1
               in the OpenMP runs too (the parallel RHS; tools/yolo/rhsomp.py compares that RHS with the serial one).
  (d) newton   preconditioner statistics on the case's ramp step (cases.py): Newton iterations, Krylov iterations per
               Newton step (nksol's iprint = 3 "m , res, eps" lines), preconditioner evaluations, ILU storage
               (MSR jlu(neq+1)-1 from bbb.iwwp) against lenplumx, Jacobian and factorisation time; the condition of
               Jhat (dense 2-norm for neq <= 1000, scipy 1-norm estimate above) in the analysis. Window variants
               (xlinc, xrinc, yinc, isjaccorall) and jaccliplim variants repeat (a), (b) on a column sample, and (d).

The Jacobian used everywhere is the one psetnk builds at the restored state (exmain with itermx = 1: sfsetnk, then
psetnk, both at y0); its difference to sfsetnk's (same state, an earlier jac_calc) is recorded as the Jacobian's
repeatability. y0 is reset afterwards and F(y0) checked bit for bit.

Commands:
  run      run the parts for the cases (children with --serial / --omp pythons, at most --jobs at once)
  kink     one-sided derivative probe of given rows (0-based) of one case: which columns F is not differentiable in
  analyse  read the children's data and write report.md and summary.json in --out (python with numpy; scipy
           optional, for the condition estimate of large cases)
  child    internal: one run inside a build's python

Example:
  python3 tools/yolo/jaccheck.py run --serial ../uedge-wt/yolo/.venv/bin/python --omp ../uedge-wt/yolo/.venv-omp/bin/python \
      --out ../uedge-wt/data/T455/jaccheck-v0.0-base
  python3 tools/yolo/jaccheck.py analyse --out ../uedge-wt/data/T455/jaccheck-v0.0-base
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

EPS_SWEEP = [1e-2, 3e-3, 1e-3, 3e-4, 1e-4, 3e-5, 1e-5, 3e-6, 1e-6, 3e-7, 1e-7, 3e-8, 1e-8, 1e-9, 1e-10, 1e-11]
EPS_ONE = [1e-5, 1e-7]
RECHECK = [1e-6, 1e-4]
VTYPES = ["all", "ni", "up", "te", "ti", "ng", "tg", "phi"]
STORE_TOL = 1e-12      # scaled entries kept in the column data
RECHECK_TOL = 1e-7     # scaled |full - local| that triggers a recheck at larger dyl

VARIANTS = {
    "default": {},
    "xlinc3": {"bbb.xlinc": 3},
    "xrinc2": {"bbb.xrinc": 2},
    "yinc3": {"bbb.yinc": 3},
    "isjaccorall0": {"bbb.isjaccorall": 0},
    "clip1e-8": {"bbb.jaccliplim": 1e-8},
    "clip1e-6": {"bbb.jaccliplim": 1e-6},
    # T478: couplings that xrinc_jac widens for, and the switch that turns the widening off
    "noauto": {"bbb.isxrincauto": 0},
    "cfrd1": {"bbb.cfrd": 1.0},
    "cfrd1-noauto": {"bbb.cfrd": 1.0, "bbb.isxrincauto": 0},
    "difgx4": {"bbb.difgx4order": 1.0},
    "difgx4-noauto": {"bbb.difgx4order": 1.0, "bbb.isxrincauto": 0},
}
# T478: VARIANTS run by default in the variants/newton parts (the T478 ones only with --variants)
DEFAULT_VARIANTS = ["default", "xlinc3", "xrinc2", "yinc3", "isjaccorall0", "clip1e-8", "clip1e-6"]

ITER_RE = re.compile(r"iter=\s*(\d+)\s+fnrm=\s*(\S+)\s+nfe=\s*(\d+)")
KRY_RE = re.compile(r"^\s*m , res, eps")


# ---------------------------------------------------------------------------------------------------------------
# child
# ---------------------------------------------------------------------------------------------------------------

def _labels(np, bbb, com, neq):
    """eq[iv] (e.g. 'te', 'ni1', 'ng2'), etype[iv] ('te', 'ni', ...), region[iv] for 0-based iv."""
    nx, ny = int(com.nx), int(com.ny)
    eq = np.array([""] * neq, dtype=object)

    def put(idx, name, on=True):
        if not on:
            return
        a = np.asarray(idx)
        for ix in range(nx + 2):
            for iy in range(ny + 2):
                iv = int(a[ix, iy]) - 1
                if 0 <= iv < neq and eq[iv] == "":
                    eq[iv] = name
    nisp, ngsp = int(com.nisp), int(com.ngsp)
    for i in range(nisp):
        if int(np.asarray(bbb.isnion)[i]):
            put(np.asarray(bbb.idxn)[:, :, i], "ni%d" % (i + 1))
    for i in range(int(com.nusp)):
        if int(np.asarray(bbb.isupon)[i]):
            put(np.asarray(bbb.idxu)[:, :, i], "up%d" % (i + 1))
    put(bbb.idxte, "te", int(bbb.isteon))
    put(bbb.idxti, "ti", int(bbb.istion))
    for i in range(ngsp):
        if int(np.asarray(bbb.isngon)[i]):
            put(np.asarray(bbb.idxg)[:, :, i], "ng%d" % (i + 1))
        if int(np.asarray(bbb.istgon)[i]):
            put(np.asarray(bbb.idxtg)[:, :, i], "tg%d" % (i + 1))
    put(bbb.idxphi, "phi", int(bbb.isphion))
    etype = np.array([re.sub(r"\d+$", "", e) for e in eq], dtype=object)
    # regions per cell (precedence top first)
    nxpt = int(com.nxpt)
    g = lambda n: np.atleast_1d(np.asarray(getattr(com, n), dtype=int))[:nxpt]  # noqa: E731
    lb, rb, p1, p2, s1, s2 = g("ixlb"), g("ixrb"), g("ixpt1"), g("ixpt2"), g("iysptrx1"), g("iysptrx2")
    reg = np.empty((nx + 2, ny + 2), dtype=object)
    for ix in range(nx + 2):
        jx = 0
        for k in range(nxpt):
            if lb[k] <= ix <= rb[k] + 1:
                jx = k
        for iy in range(ny + 2):
            cuts = [p1[jx], p1[jx] + 1, p2[jx], p2[jx] + 1]
            sep = max(s1[jx], s2[jx])
            core = (p1[jx] < ix <= p2[jx]) and iy <= min(s1[jx], s2[jx]) and p1[jx] > 0
            if ix == lb[jx] or ix == rb[jx] + 1:
                r = "plate_guard"
            elif ix == lb[jx] + 1 or ix == rb[jx]:
                r = "plate"
            elif p1[jx] > 0 and ix in cuts and iy in (s1[jx], s1[jx] + 1, s2[jx], s2[jx] + 1):
                r = "xpt"
            elif p1[jx] > 0 and ix in cuts and iy <= sep:
                r = "cut"
            elif iy == 0:
                r = "core_bdry" if core else "pfr_bdry"
            elif iy == ny + 1:
                r = "wall_bdry"
            elif iy in (s1[jx], s1[jx] + 1, s2[jx], s2[jx] + 1) and p1[jx] > 0:
                r = "sep"
            elif core:
                r = "core"
            elif iy <= sep and p1[jx] > 0:
                r = "pfr"
            else:
                r = "sol"
            reg[ix, iy] = r
    igyl = np.asarray(bbb.igyl)[:neq]
    region = np.array([reg[int(a), int(b)] for a, b in igyl], dtype=object)
    return eq, etype, region


def _s(np, x):
    x = np.asarray(x).ravel()[0] if not isinstance(x, (str, bytes)) else x
    return (x.decode() if isinstance(x, bytes) else str(x)).strip()


def _csr(np, bbb, k, neq):
    nnz = int(np.asarray(bbb.jaccapnnz)[k])
    v = np.array(bbb.jaccapv[:nnz, k], dtype=np.float64)
    j = np.array(bbb.jaccapj[:nnz, k], dtype=np.int64) - 1
    i = np.array(bbb.jaccapi[:neq + 1, k], dtype=np.int64) - 1
    return v, j, i


def _matvec(np, v, j, i, x):
    prod = v * x[j]
    out = np.zeros(len(i) - 1)
    rows = np.repeat(np.arange(len(i) - 1), np.diff(i))
    np.add.at(out, rows, prod)
    return out


def _child(spec_path):
    import numpy as np
    with open(spec_path) as f:
        spec = json.load(f)
    os.chdir(spec["rundir"])
    res = dict(case=spec["case"], name=spec["name"], mode=spec["mode"], error=None, settings=spec["settings"])
    t0 = time.time()
    data = {}
    try:
        import reconverge
        reconverge._stub_matplotlib()
        from uedge import bbb, com, ppp  # noqa: F401
        from uedge.hdf5 import hdf5_restore
        try:
            import uedge
            res["uedge_file"] = uedge.__file__
        except Exception:
            pass
        ns = {"__name__": "__deck__", "__file__": spec["deck"]}
        with open(spec["deck"]) as f:
            exec(compile(f.read(), spec["deck"], "exec"), ns)
        bbb.restart = 1
        hdf5_restore(spec["state"])
        for kv in spec.get("set", []):
            key, _, val = kv.partition("=")
            pkg, var = key.split(".")
            setattr({"bbb": bbb, "com": com, "ppp": ppp}[pkg], var, json.loads(val))
        for key, val in spec["settings"].items():
            pkg, var = key.split(".")
            setattr({"bbb": bbb, "com": com, "ppp": ppp}[pkg], var, val)
        res["omp"] = dict(OMPParallelJac=int(ppp.OMPParallelJac), Nthreads=int(ppp.Nthreads),
                          OMPParallelPandf1=int(ppp.OMPParallelPandf1))
        bbb.dtreal = 1e20
        if spec["mode"] == "newton":
            _child_newton(np, bbb, com, spec, res, ns, data)
        elif spec["mode"] == "kink":
            _child_kink(np, bbb, com, spec, res, data)
        else:
            _child_jac(np, bbb, com, spec, res, data)
    except BaseException as e:  # a Fortran xerrab arrives as an exception; keep the record
        import traceback
        res["error"] = "".join(traceback.format_exception_only(type(e), e)).strip()
        res["traceback"] = traceback.format_exc()
    res["wall_s"] = time.time() - t0
    if data:
        np.savez_compressed(os.path.join(spec["rundir"], "data.npz"), **data)
    with open(os.path.join(spec["rundir"], "result.json"), "w") as f:
        json.dump(res, f, indent=1, sort_keys=True, default=float)
    sys.stdout.flush()


def _capture(bbb, skip, ftol, itermx):
    bbb.jaccapcount = 0
    bbb.jaccapn = 0
    bbb.jaccapture = 1
    bbb.jaccapskip = skip
    bbb.ftol = ftol
    bbb.stptol = 1e-30
    bbb.itermx = itermx
    bbb.icntnunk = 0
    t = time.time()
    bbb.exmain()
    return time.time() - t


def _child_jac(np, bbb, com, spec, res, data):
    # 1. sfsetnk Jacobian at y0 (ftol = 1e20: nksol stops before psetnk, yl stays at y0)
    tA = _capture(bbb, 0, 1e20, 1)
    neq = int(bbb.neq)
    y0 = np.array(bbb.yl[:neq + 2])
    sf = np.array(bbb.sfscal[:neq])
    su = np.array(bbb.suscal[:neq])
    vA, jA, iA = _csr(np, bbb, 0, neq)
    res["capture_A"] = dict(src=int(bbb.jaccapsrc[0]), frm=int(bbb.jaccapfrom[0]), nnz=len(vA), t_exmain=tA)
    # 2. psetnk Jacobian at y0: exmain with itermx = 1 (sfsetnk again, then psetnk), the 2nd Jacobian
    tB = _capture(bbb, 1, 1e-30, 1)
    vB, jB, iB = _csr(np, bbb, 0, neq)
    res["capture_B"] = dict(src=int(bbb.jaccapsrc[0]), frm=int(bbb.jaccapfrom[0]), nnz=len(vB), t_exmain=tB,
                            n=int(bbb.jaccapn))
    sfB = np.array(bbb.sfscal[:neq])
    res["sfscal_B_equals_A"] = bool(np.array_equal(sf, sfB))
    del2 = spec.get("del2")
    if del2:
        del1 = float(getattr(bbb, "del"))
        setattr(bbb, "del", del2)
        tC = _capture(bbb, 0, 1e20, 1)
        setattr(bbb, "del", del1)
        vC, jC, iC = _csr(np, bbb, 0, neq)
        res["capture_C"] = dict(del2=del2, nnz=len(vC), t_exmain=tC,
                                y_equal=bool(np.array_equal(np.array(bbb.yl[:neq]), y0[:neq])))
        data.update(vC=vC, jC=jC, iC=iC)
    # back to y0
    yl = bbb.yl
    yl[:neq] = y0[:neq]
    yl[neq] = 1.0      # Jacobian flag: no add_timestep, as in jac_calc
    yl[neq + 1] = 0.0
    f0 = np.zeros_like(np.asarray(bbb.yldot))
    bbb.pandf(-1, -1, neq, 0.0, yl, f0)
    f0 = f0.copy()
    # diagonal terms jac_calc adds (bbb/oderhs.m jac_calc): -1/dtuse unless algebraic, -1/dtphi, -nufak
    dtuse = np.array(bbb.dtuse[:neq])
    iseqalg = np.array(bbb.iseqalg[:neq])
    igyl = np.array(bbb.igyl[:neq]).astype(int)
    idxphi = np.asarray(bbb.idxphi)
    diag = np.zeros(neq)
    alg = iseqalg * (1 - int(bbb.isbcwdt))
    diag[alg == 0] -= 1.0 / dtuse[alg == 0]
    if float(bbb.dtphi) < 1e10:
        for iv in range(neq):
            if int(idxphi[igyl[iv, 0], igyl[iv, 1]]) == iv + 1:
                diag[iv] -= 1.0 / float(bbb.dtphi)
    if float(bbb.nufak) > 0:
        diag -= float(bbb.nufak)
    res["diag_removed_max_abs_scaled"] = float(np.max(np.abs(diag * sf / su)))
    eq, etype, region = _labels(np, bbb, com, neq)
    # jac_calc's row band per column
    ml, mu = int(bbb.lbw), int(bbb.ubw)
    numvar, nx = int(bbb.numvar), int(com.nx)
    iv1 = np.arange(1, neq + 1)
    ii1 = np.maximum(iv1 - mu, 1)
    ii2 = np.minimum(iv1 + ml, neq)
    if int(bbb.ExtendedJacPhi) > 0 and int(bbb.isphion) * int(bbb.isnewpot) == 1:
        m = (iv1 % numvar) == 0
        ii1[m] = np.maximum(iv1[m] - 4 * numvar * nx, 1)
        ii2[m] = np.minimum(iv1[m] + 4 * numvar * nx, neq)
    if int(bbb.isextrnpf + bbb.isextrtpf + bbb.isextrngc + bbb.isextrnw + bbb.isextrtw) > 0:
        ii1 = np.maximum(iv1 - 2 * numvar * (nx + 3), 1)
        ii2 = np.minimum(iv1 + 2 * numvar * (nx + 3), neq)
    data.update(vA=vA, jA=jA, iA=iA, vB=vB, jB=jB, iB=iB, sf=sf, su=su, y0=y0[:neq], f0=f0[:neq], diag=diag,
                igyl=igyl, eq=eq.astype(str), etype=etype.astype(str), region=region.astype(str),
                band_lo=ii1 - 1, band_hi=ii2 - 1)
    res["neq"] = neq
    res["case_inputs"] = dict(jaccliplim=float(bbb.jaccliplim), dl=float(getattr(bbb, "del")),
                              dylconst=float(bbb.dylconst), xlinc=int(bbb.xlinc), xrinc=int(bbb.xrinc),
                              yinc=int(bbb.yinc), isjaccorall=int(bbb.isjaccorall), lbw=ml, ubw=mu,
                              premeth=_s(np, bbb.premeth), isnonog=int(com.isnonog), nxpt=int(com.nxpt),
                              isphion=int(bbb.isphion), isimpon=int(bbb.isimpon))
    res["sfsetnk_vs_psetnk"] = _jdiff(np, (vA, jA, iA), (vB, jB, iB), sf, su, neq)

    def F(y):
        out = np.zeros_like(f0)
        yl[:neq] = y
        bbb.pandf(-1, -1, neq, 0.0, yl, out)
        return out[:neq].copy()

    stale = []
    # (a) directional derivative
    dd = spec.get("dd")
    if dd:
        rng = np.random.default_rng(int(dd["seed"]))
        vall = rng.uniform(-1.0, 1.0, neq)
        names, vecs = [], []
        for t in dd["vtypes"]:
            v = vall.copy() if t == "all" else np.where(etype == t, vall, 0.0)
            if not np.any(v):
                continue
            names.append(t)
            vecs.append(v)
        eps = dd["eps"]
        Df = np.zeros((len(vecs), len(eps), neq))
        Dc = np.zeros((len(vecs), len(eps), neq))
        bad = []
        for a, v in enumerate(vecs):
            for b, e in enumerate(eps):
                try:
                    fp = F(y0[:neq] + e * v / su)
                    fm = F(y0[:neq] - e * v / su)
                    Df[a, b] = sf * (fp - f0[:neq]) / e
                    Dc[a, b] = sf * (fp - fm) / (2 * e)
                except Exception as ex:
                    Df[a, b] = np.nan
                    Dc[a, b] = np.nan
                    bad.append([names[a], e, repr(ex)])
        if not np.array_equal(F(y0[:neq]), f0[:neq]):
            stale.append("dd")
        data.update(dd_vtypes=np.array(names), dd_v=np.array(vecs), dd_eps=np.array(eps), dd_Df=Df, dd_Dc=Dc)
        res["dd_failed"] = bad
    # (b) columns
    cols = spec.get("columns")
    if cols is not None:
        if cols == "all":
            cols = list(range(neq))
        elif isinstance(cols, dict):
            cols = _sample_columns(np, etype, region, cols["per_group"], cols["seed"], neq,
                                   cols.get("chunk"), cols.get("nchunks"))
        # stored column values (CSC of B, raw, diagonal removed)
        rowsB = np.repeat(np.arange(neq), np.diff(iB))
        vBd = vB.copy()
        dmask = rowsB == jB
        vBd[dmask] -= diag[rowsB[dmask]]
        order = np.argsort(jB, kind="stable")
        jBs, rBs, vBs = jB[order], rowsB[order], vBd[order]
        cptr = np.searchsorted(jBs, np.arange(neq + 1))
        dl, dylconst = float(getattr(bbb, "del")), float(bbb.dylconst)
        out = {k: [] for k in ("col", "row", "full", "local", "capt")}
        rc = {k: [] for k in ("col", "row", "delta", "d")}
        colstat = {k: [] for k in ("col", "nnz_full", "nnz_capt", "max_fl", "max_lc", "n_outband", "max_outband")}
        wk = f0.copy()
        ff = f0.copy()
        sc = f0.copy()
        base = f0[:neq]

        def evalcol(iv, delta):
            xc, yc = int(igyl[iv, 0]), int(igyl[iv, 1])
            y = y0[iv]
            dyl = delta * (abs(y) + dylconst / su[iv])
            wk[:] = f0
            yl[iv] = y + dyl
            bbb.pandf(xc, yc, neq, 0.0, yl, wk)
            bbb.pandf(-1, -1, neq, 0.0, yl, ff)
            yl[iv] = y
            bbb.pandf(xc, yc, neq, 0.0, yl, sc)
            bbb.pandf(-1, -1, neq, 0.0, yl, sc)
            ok = np.array_equal(sc[:neq], base)
            s = sf / su[iv] / dyl
            return (ff[:neq] - base) * s, (wk[:neq] - base) * s, ok

        tcol = time.time()
        for iv in cols:
            full, local, ok = evalcol(iv, dl)
            if not ok:
                stale.append(int(iv))
            capt = np.zeros(neq)
            a, b = cptr[iv], cptr[iv + 1]
            capt[rBs[a:b]] = vBs[a:b] * sf[rBs[a:b]] / su[iv]
            dfl = full - local
            dlc = local - capt
            keep = np.flatnonzero((np.abs(dfl) > STORE_TOL) | (np.abs(dlc) > STORE_TOL))
            for k, arr in (("full", full), ("local", local), ("capt", capt)):
                out[k].append(arr[keep])
            out["col"].append(np.full(keep.size, iv))
            out["row"].append(keep)
            lo, hi = ii1[iv] - 1, ii2[iv] - 1
            outb = np.ones(neq, bool)
            outb[lo:hi + 1] = False
            colstat["col"].append(iv)
            colstat["nnz_full"].append(int(np.count_nonzero(full)))
            colstat["nnz_capt"].append(int(b - a))
            colstat["max_fl"].append(float(np.max(np.abs(dfl))))
            colstat["max_lc"].append(float(np.max(np.abs(dlc[~outb]))) if np.any(~outb) else 0.0)
            colstat["n_outband"].append(int(np.count_nonzero(local[outb])))
            colstat["max_outband"].append(float(np.max(np.abs(local[outb]))) if np.any(outb) else 0.0)
            if np.max(np.abs(dfl)) > RECHECK_TOL:
                rows = np.flatnonzero(np.abs(dfl) > RECHECK_TOL)
                for delta in RECHECK:
                    f2, l2, _ = evalcol(iv, delta)
                    rc["col"].append(np.full(rows.size, iv))
                    rc["row"].append(rows)
                    rc["delta"].append(np.full(rows.size, delta))
                    rc["d"].append((f2 - l2)[rows])
        res["columns_n"] = len(cols)
        res["columns_s"] = time.time() - tcol
        cat = lambda p, dt: np.concatenate(p).astype(dt) if p else np.zeros(0, dt)  # noqa: E731
        for k in out:
            data["col_" + k] = cat(out[k], np.int64 if k in ("col", "row") else np.float64)
        for k in rc:
            data["rc_" + k] = cat(rc[k], np.int64 if k in ("col", "row") else np.float64)
        for k in colstat:
            data["cs_" + k] = np.asarray(colstat[k])
    res["stale"] = stale[:50]
    res["n_stale"] = len(stale)
    yl[neq] = -1.0


def _child_kink(np, bbb, com, spec, res, data):
    """One-sided derivatives of the given rows with respect to each variable of their stored Jacobian row (plus the
    variables of the row's cell and its 5x5 neighbourhood): D+ = [F(y + h e_c) - F(y)]/h and D- = [F(y) - F(y - h e_c)]/h,
    scaled, at h = hrel*(|y_c| + dylconst/suscal_c) for each hrel. A pair whose D+ and D- differ by far more than the
    change between the two hrel is a kink of F at y0 (F not differentiable there)."""
    _capture(bbb, 0, 1e20, 1)
    neq = int(bbb.neq)
    y0 = np.array(bbb.yl[:neq])
    sf = np.array(bbb.sfscal[:neq])
    su = np.array(bbb.suscal[:neq])
    v, j, i = _csr(np, bbb, 0, neq)
    igyl = np.array(bbb.igyl[:neq]).astype(int)
    eq, etype, region = _labels(np, bbb, com, neq)
    yl = bbb.yl
    yl[neq] = 1.0
    yl[neq + 1] = 0.0
    f0 = np.zeros_like(np.asarray(bbb.yldot))
    bbb.pandf(-1, -1, neq, 0.0, yl, f0)
    f0 = f0.copy()
    ff = f0.copy()
    rows = spec["rows"]
    cols = set()
    for r in rows:
        cols.update(j[i[r]:i[r + 1]].tolist())
    cols = sorted(cols)
    out = []
    dylconst = float(bbb.dylconst)
    for c in cols:
        rec = []
        for hrel in spec.get("hrel", [1e-6, 1e-8]):
            h = hrel * (abs(y0[c]) + dylconst / su[c])
            yl[c] = y0[c] + h
            bbb.pandf(-1, -1, neq, 0.0, yl, ff)
            dp = (ff[rows] - f0[rows]) / h
            yl[c] = y0[c] - h
            bbb.pandf(-1, -1, neq, 0.0, yl, ff)
            dm = (f0[rows] - ff[rows]) / h
            yl[c] = y0[c]
            rec.append((dp * sf[rows] / su[c], dm * sf[rows] / su[c]))
        for k, r in enumerate(rows):
            dp1, dm1 = rec[0][0][k], rec[0][1][k]
            dp2, dm2 = rec[-1][0][k], rec[-1][1][k]
            jump = abs(dp2 - dm2)
            drift = abs(dp1 - dp2) + abs(dm1 - dm2)
            if jump > 1e-6 and jump > 10 * drift:
                out.append(dict(row=int(r), row_eq=str(eq[r]), row_ix=int(igyl[r, 0]), row_iy=int(igyl[r, 1]),
                                row_region=str(region[r]), col=int(c), col_eq=str(eq[c]), col_ix=int(igyl[c, 0]),
                                col_iy=int(igyl[c, 1]), dplus=float(dp2), dminus=float(dm2), jump=float(jump),
                                drift=float(drift)))
    bbb.pandf(-1, -1, neq, 0.0, yl, ff)
    res["kink_stale"] = not bool(np.array_equal(ff[:neq], f0[:neq]))
    res["kinks"] = sorted(out, key=lambda x: -x["jump"])
    res["n_cols_probed"] = len(cols)
    yl[neq] = -1.0


def _jdiff(np, A, B, sf, su, neq):
    """Entry-wise difference of two raw CSR Jacobians in scaled units (pattern union)."""
    def dense_rows(M):
        v, j, i = M
        rows = np.repeat(np.arange(neq), np.diff(i))
        return rows * neq + j, v
    ka, va = dense_rows(A)
    kb, vb = dense_rows(B)
    keys = np.union1d(ka, kb)
    xa = np.zeros(keys.size)
    xb = np.zeros(keys.size)
    xa[np.searchsorted(keys, ka)] = va
    xb[np.searchsorted(keys, kb)] = vb
    r, c = keys // neq, keys % neq
    d = (xa - xb) * sf[r] / su[c]
    nzd = np.flatnonzero(d)
    rel = np.abs(xa - xb) / np.maximum(np.maximum(np.abs(xa), np.abs(xb)), 1e-300)
    out = dict(nnz_a=int(ka.size), nnz_b=int(kb.size), pattern_equal=bool(np.array_equal(ka, kb)),
               n_diff=int(nzd.size), bitwise_equal=bool(nzd.size == 0 and np.array_equal(ka, kb)),
               max_abs_scaled=float(np.max(np.abs(d))) if d.size else 0.0,
               max_rel=float(np.max(rel)) if rel.size else 0.0)
    if nzd.size:
        k = int(np.argmax(np.abs(d)))
        out["worst"] = dict(row=int(r[k]), col=int(c[k]), a=float(xa[k]), b=float(xb[k]))
    return out


def _sample_columns(np, etype, region, per_group, seed, neq, chunk=None, nchunks=None):
    """Up to per_group columns per (variable type, region), seeded; the columns of every 'plate', 'cut', 'xpt'
    region cell up to 3*per_group."""
    rng = np.random.default_rng(seed)
    cols = []
    for t in sorted(set(etype)):
        for r in sorted(set(region)):
            idx = np.flatnonzero((etype == t) & (region == r))
            n = per_group * (3 if r in ("plate", "cut", "xpt", "plate_guard") else 1)
            if idx.size > n:
                idx = np.sort(rng.choice(idx, n, replace=False))
            cols.extend(idx.tolist())
    cols = sorted(set(cols))
    if chunk is not None:
        cols = cols[chunk::nchunks]
    return cols


def _child_newton(np, bbb, com, spec, res, ns, data):
    for stmt in spec.get("ramp", []):
        exec(stmt, ns)
    res["ramp"] = spec.get("ramp", [])
    com.iprint = 3
    bbb.ftol = spec.get("ftol", 1e-10)
    bbb.itermx = spec.get("itermx", 10)
    bbb.icntnunk = 0
    bbb.isbcwdt = 0
    for n in ("ttjstor", "ttmatfac", "ttmatsol", "ttjrnorm", "ttjreorder"):
        setattr(com, n, 0.0)
    t = time.time()
    try:
        bbb.exmain()
    except BaseException as e:
        res["exmain_error"] = repr(e)
    res["t_exmain"] = time.time() - t
    neq = int(bbb.neq)
    res["neq"] = neq
    res["iterm"] = int(bbb.iterm)
    for n in ("nni", "nli", "npe", "nps", "nfe", "ncfl"):
        try:
            res[n] = int(np.asarray(getattr(bbb, n))[0, 0])
        except Exception:
            pass
    res["timers"] = {n: float(getattr(com, n)) for n in ("ttjstor", "ttmatfac", "ttmatsol", "ttjrnorm",
                                                          "ttjreorder")}
    res["premeth"] = _s(np, bbb.premeth)
    res["inputs"] = dict(lfililut=int(bbb.lfililut), tolilut=float(bbb.tolilut), lenpfac=int(bbb.lenpfac),
                         lenplufac=int(bbb.lenplufac), lenplumx=int(bbb.lenplumx), nnzmx=int(bbb.nnzmx),
                         mmaxu=int(bbb.mmaxu), mfnksol=int(bbb.mfnksol), incpset=int(bbb.incpset),
                         ireorder=int(bbb.ireorder))
    if res["premeth"] == "ilut":
        iw = np.asarray(bbb.iwwp)
        if iw.size >= 2 * neq + 1:
            jlu = iw[neq:2 * neq + 1]
            res["ilu_msr_jlu1_ok"] = bool(int(jlu[0]) == neq + 2)
            res["ilu_msr_len"] = int(jlu[neq]) - 1
            res["ilu_nnz_LU"] = int(jlu[neq]) - 2   # n diagonal + off-diagonals (MSR slot n+1 unused)
        res["jac_nnz_last"] = int(np.asarray(bbb.jaci)[neq]) - 1
    else:
        rc = np.asarray(bbb.rconds)
        res["rconds"] = [float(x) for x in rc[:, 0] if x != 0][:50]
    l2 = np.zeros_like(np.asarray(bbb.yldot))
    bbb.pandf(-1, -1, neq, 0.0, bbb.yl, l2)
    v = l2[:neq] * np.asarray(bbb.sfscal[:neq])
    res["fnrm_max_end"] = float(np.max(np.abs(v)))


# ---------------------------------------------------------------------------------------------------------------
# parent: run
# ---------------------------------------------------------------------------------------------------------------

def _state_of(opts, case):
    return os.path.join(opts.states, case, "prepare", "start_state.h5")


def run_child(python, case, name, spec_extra, opts, threads=1):
    import cases
    c = cases.get(case)
    rundir = os.path.join(opts.out, case, name)
    if os.path.exists(rundir):
        if opts.keep and os.path.exists(os.path.join(rundir, "result.json")):
            return rundir
        shutil.rmtree(rundir)
    os.makedirs(rundir)
    for f in os.listdir(c["dir"]):
        src = os.path.join(c["dir"], f)
        if os.path.isfile(src):
            os.symlink(src, os.path.join(rundir, f))
    spec = dict(rundir=rundir, deck=os.path.join(rundir, c["deck"]), state=_state_of(opts, case), case=case,
                name=name, python=python, settings={})
    spec.update(spec_extra)
    spec["set"] = list(getattr(opts, "set", []) or [])
    spec_path = os.path.join(rundir, "spec.json")
    with open(spec_path, "w") as f:
        json.dump(spec, f, indent=1)
    env = dict(os.environ)
    env["HOME"] = rundir
    env["OMP_NUM_THREADS"] = str(threads)
    env["OMP_STACKSIZE"] = "512M"
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("PYTHONPATH", None)
    t0 = time.time()
    with open(os.path.join(rundir, "run.log"), "w") as lf:
        try:
            p = subprocess.run([python, "-I", os.path.abspath(__file__), "child", spec_path], cwd=rundir, env=env,
                               stdout=lf, stderr=subprocess.STDOUT, timeout=opts.timeout)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    with open(os.path.join(rundir, "exit.json"), "w") as f:
        json.dump(dict(exit=rc, wall_s=time.time() - t0), f)
    print("{:20s} {:28s} exit {} {:.0f} s".format(case, name, rc, time.time() - t0), flush=True)
    return rundir


def jobs_for(case, opts, neq_large):
    import cases
    c = cases.get(case)
    J = []
    dd_full = dict(seed=465, vtypes=VTYPES, eps=EPS_SWEEP)
    dd_one = dict(seed=465, vtypes=VTYPES, eps=EPS_ONE)
    parts = opts.parts
    if "dd" in parts or "columns" in parts:
        if neq_large:
            n = opts.chunks
            for k in range(n):
                ex = dict(mode="jac", del2=1e-7 if k == 0 else None, dd=dd_full if k == 0 else None,
                          columns=dict(per_group=10 ** 9, seed=1, chunk=k, nchunks=n))
                J.append((opts.serial, "serial-default-%d" % k, ex, 1))
        else:
            J.append((opts.serial, "serial-default", dict(mode="jac", del2=1e-7, dd=dd_full, columns="all"), 1))
    sel = [v for v in (opts.variants or DEFAULT_VARIANTS)]
    unknown = [v for v in sel if v not in VARIANTS]
    if unknown:
        raise SystemExit("jaccheck: unknown variant(s) {}; known: {}".format(unknown, sorted(VARIANTS)))
    if "variants" in parts:
        for vn, st in VARIANTS.items():
            if vn == "default" or vn not in sel:
                continue
            cols = dict(per_group=opts.per_group, seed=2) if neq_large else "all"
            J.append((opts.serial, "serial-" + vn, dict(mode="jac", settings=st, dd=dd_one, columns=cols), 1))
    if "newton" in parts:
        for vn, st in VARIANTS.items():
            if vn not in sel and vn != "default":
                continue
            J.append((opts.serial, "newton-" + vn, dict(mode="newton", settings=st, ramp=c["ramp"],
                                                        itermx=opts.newton_iters), 1))
    if "omp" in parts:
        J.append((opts.omp, "omp-serial", dict(mode="jac", settings={"ppp.OMPParallelJac": 0}, dd=dd_one), 1))
        for t in (1, 2, 4):
            for r in range(opts.omp_repeats):
                J.append((opts.omp, "omp-t%d-r%d" % (t, r),
                          dict(mode="jac", settings={"ppp.OMPParallelJac": 1, "ppp.Nthreads": t,
                                                     "ppp.OMPParallelPandf1": 1 if getattr(opts, "pandf1", False)
                                                     else 0}, dd=dd_one), t))
    return J


def cmd_run(opts):
    os.makedirs(opts.out, exist_ok=True)
    large = {"standin_dnull_imp2", "owner"}
    jobs = []
    for case in opts.cases:
        for j in jobs_for(case, opts, case in large):
            jobs.append((case,) + j)
    # the long ones first
    jobs.sort(key=lambda j: (j[0] not in large, "default" not in j[2]))
    with ThreadPoolExecutor(max_workers=opts.jobs) as ex:
        futs = [ex.submit(run_child, py, case, name, extra, opts, threads) for case, py, name, extra, threads in jobs]
        for f in futs:
            f.result()


# ---------------------------------------------------------------------------------------------------------------
# parent: analyse
# ---------------------------------------------------------------------------------------------------------------

def _load(rundir):
    import numpy as np
    r = None
    p = os.path.join(rundir, "result.json")
    if os.path.exists(p):
        with open(p) as f:
            r = json.load(f)
    e = os.path.join(rundir, "exit.json")
    ex = json.load(open(e)) if os.path.exists(e) else {}
    d = os.path.join(rundir, "data.npz")
    data = np.load(d, allow_pickle=False) if os.path.exists(d) else None
    return r, ex, data


def _jhat_v(np, data, which, v):
    vv, j, i = data["v" + which], data["j" + which], data["i" + which]
    neq = len(data["sf"])
    rows = np.repeat(np.arange(neq), np.diff(i))
    vals = vv.copy()
    dm = rows == j
    vals[dm] -= data["diag"][rows[dm]]
    x = v / data["su"]
    out = np.zeros(neq)
    np.add.at(out, rows, vals * x[j])
    return out * data["sf"]


def _scaled_csr(np, data, which="B"):
    vv, j, i = data["v" + which], data["j" + which], data["i" + which]
    neq = len(data["sf"])
    rows = np.repeat(np.arange(neq), np.diff(i))
    vals = vv.copy()
    dm = rows == j
    vals[dm] -= data["diag"][rows[dm]]
    return rows, j, vals * data["sf"][rows] / data["su"][j]


def analyse_dd(np, data, floor=1e-8, factor=10.0, corr=None):
    """Per v type and eps: the relative error ||Jv - D||/||D|| (forward and central), per (etype, region) for v=all,
    and the rows whose error over all eps stays above factor*|(J - J(del2)) v| + floor.
    corr: (rows, cols, scaled values) added to Jhat (the full-evaluation columns minus the stored ones)."""
    names = list(data["dd_vtypes"])
    eps = list(data["dd_eps"])
    etype, region, eq = data["etype"], data["region"], data["eq"]
    igyl = data["igyl"]
    out = dict(eps=eps, vtypes={}, groups={}, flagged=[])
    for a, t in enumerate(names):
        v = data["dd_v"][a]
        Jv = _jhat_v(np, data, "B", v)
        JvC = _jhat_v(np, data, "C", v) if "vC" in data else None
        if corr is not None:
            dv = np.zeros(len(Jv))
            np.add.at(dv, corr[0], corr[2] * v[corr[1]])
            Jv = Jv + dv
            if JvC is not None:
                JvC = JvC + dv
        rel_f, rel_c, absmax_c = [], [], []
        for b in range(len(eps)):
            Df, Dc = data["dd_Df"][a, b], data["dd_Dc"][a, b]
            nD = np.linalg.norm(Dc)
            rel_f.append(float(np.linalg.norm(Jv - Df) / max(nD, 1e-300)))
            rel_c.append(float(np.linalg.norm(Jv - Dc) / max(nD, 1e-300)))
            absmax_c.append(float(np.nanmax(np.abs(Jv - Dc))))
        bstar = int(np.nanargmin(rel_c))
        rec = dict(rel_fwd=rel_f, rel_cen=rel_c, absmax_cen=absmax_c, best_eps=eps[bstar], best_rel=rel_c[bstar],
                   norm_Jv=float(np.linalg.norm(Jv)))
        if JvC is not None:
            tr = np.abs(Jv - JvC)
            rec["rel_J_del_vs_del2"] = float(np.linalg.norm(Jv - JvC) / max(np.linalg.norm(Jv), 1e-300))
            err = np.minimum(np.nanmin(np.abs(Jv[None, :] - data["dd_Dc"][a]), axis=0),
                             np.nanmin(np.abs(Jv[None, :] - data["dd_Df"][a]), axis=0))
            thr = factor * tr + floor
            # one-sided derivatives differ (forward and central disagree as eps -> 0): F is not differentiable at y0
            small = [b for b, e in enumerate(eps) if 1e-8 <= e <= 1e-5]
            kink = np.nanmin(np.abs(data["dd_Df"][a][small] - data["dd_Dc"][a][small]), axis=0) if small else \
                np.zeros(len(Jv))
            fl = np.flatnonzero(err > thr)
            rec["n_flagged"] = int(fl.size)
            rec["n_flagged_nonsmooth"] = int(np.count_nonzero(kink[fl] > thr[fl]))
            for r in fl:
                out["flagged"].append(dict(v=t, row=int(r), eq=str(eq[r]), region=str(region[r]),
                                           ix=int(igyl[r, 0]), iy=int(igyl[r, 1]), err=float(err[r]),
                                           trunc=float(tr[r]), Jv=float(Jv[r]), kink=float(kink[r]),
                                           nonsmooth=bool(kink[r] > thr[r])))
        out["vtypes"][t] = rec
        if t == "all":
            Dc = data["dd_Dc"][a, bstar]
            for et in sorted(set(etype)):
                for rg in sorted(set(region)):
                    m = (etype == et) & (region == rg)
                    if not np.any(m):
                        continue
                    errs = []
                    for b in range(len(eps)):
                        d = data["dd_Dc"][a, b][m]
                        errs.append(float(np.linalg.norm(Jv[m] - d) / max(np.linalg.norm(d), 1e-300)))
                    out["groups"]["%s/%s" % (et, rg)] = dict(n=int(m.sum()), rel_cen=errs,
                                                            absmax_best=float(np.max(np.abs(Jv[m] - Dc[m]))))
    return out


def analyse_cols(np, data, thr=1e-6):
    """Locality: entries with |full - local| (scaled) above thr, classified by the recheck at larger dyl;
    history/band: |local - capt| inside and outside the band."""
    if "col_col" not in data:
        return None
    col, row = data["col_col"], data["col_row"]
    full, local, capt = data["col_full"], data["col_local"], data["col_capt"]
    eq, region, igyl = data["eq"], data["region"], data["igyl"]
    blo, bhi = data["band_lo"], data["band_hi"]
    dfl = full - local
    dlc = local - capt
    inband = (row >= blo[col]) & (row <= bhi[col])
    res = dict(n_columns=int(len(data["cs_col"])))
    res["max_full_minus_local"] = float(np.max(np.abs(dfl))) if dfl.size else 0.0
    # T478: what the solver sees. The local evaluation above uses the input xrinc; jac_calc widens it
    # (xrinc_jac), so the stored column can hold what the local one misses
    dfc = np.abs(full - capt)
    res["n_full_minus_stored"] = int(np.count_nonzero(dfc > thr))
    res["max_full_minus_stored"] = float(np.max(dfc)) if dfc.size else 0.0
    res["max_local_minus_capt_inband"] = float(np.max(np.abs(dlc[inband]))) if np.any(inband) else 0.0
    ob = ~inband & (np.abs(local) > 0)
    res["n_outside_band"] = int(ob.sum())
    res["max_outside_band"] = float(np.max(np.abs(local[ob]))) if np.any(ob) else 0.0
    res["n_stale_cols"] = None
    obk = np.flatnonzero(ob & (np.abs(local) > thr))
    res["outside_band_above"] = [dict(col=int(col[k]), row=int(row[k]), col_eq=str(eq[col[k]]),
                                      row_eq=str(eq[row[k]]), col_ix=int(igyl[col[k], 0]), col_iy=int(igyl[col[k], 1]),
                                      row_ix=int(igyl[row[k], 0]), row_iy=int(igyl[row[k], 1]),
                                      dix=int(igyl[row[k], 0] - igyl[col[k], 0]),
                                      diy=int(igyl[row[k], 1] - igyl[col[k], 1]), row_region=str(region[row[k]]),
                                      col_region=str(region[col[k]]), d=float(local[k]), full=float(full[k]),
                                      local=float(local[k]), real=True, drow=int(row[k] - col[k]))
                                 for k in obk]
    # recheck classification
    rc = {}
    if "rc_col" in data and data["rc_col"].size:
        for c, r, dl, d in zip(data["rc_col"], data["rc_row"], data["rc_delta"], data["rc_d"]):
            rc.setdefault((int(c), int(r)), {})[float(dl)] = float(d)
    ent = []
    big = np.flatnonzero(np.abs(dfl) > thr)
    for k in big:
        c, r = int(col[k]), int(row[k])
        re_ = rc.get((c, r), {})
        d0 = float(dfl[k])
        ratios = [re_[x] / d0 for x in sorted(re_) if d0 != 0]
        # a missed coupling keeps its size in J units (ratio ~ 1 at 100x dyl); round-off falls with the larger dyl.
        # The 1e4x ratio is recorded but not used: at 1e-4 a guard-cell or plate perturbation can cross a kink.
        real = bool(ratios) and 0.3 < ratios[0] < 3.0
        ent.append(dict(col=c, row=r, col_eq=str(eq[c]), row_eq=str(eq[r]), col_ix=int(igyl[c, 0]),
                        col_iy=int(igyl[c, 1]), row_ix=int(igyl[r, 0]), row_iy=int(igyl[r, 1]),
                        dix=int(igyl[r, 0] - igyl[c, 0]), diy=int(igyl[r, 1] - igyl[c, 1]),
                        col_region=str(region[c]), row_region=str(region[r]), d=d0, full=float(full[k]),
                        local=float(local[k]), recheck=ratios, real=real))
    res["entries_above"] = ent
    res["n_above"] = len(ent)
    res["n_above_real"] = sum(1 for e in ent if e["real"])
    hl = np.flatnonzero(inband & (np.abs(dlc) > thr))
    res["history_above"] = [dict(col=int(col[k]), row=int(row[k]), col_eq=str(eq[col[k]]), row_eq=str(eq[row[k]]),
                                 d=float(dlc[k]), local=float(local[k]), capt=float(capt[k])) for k in hl[:200]]
    res["n_history_above"] = int(hl.size)
    return res


def _cond(np, data):
    rows, cols, vals = _scaled_csr(np, data)
    neq = len(data["sf"])
    if neq <= 1000:
        M = np.zeros((neq, neq))
        np.add.at(M, (rows, cols), vals)
        s = np.linalg.svd(M, compute_uv=False)
        return dict(method="dense SVD of Jhat (2-norm)", cond=float(s[0] / s[-1]), smax=float(s[0]),
                    smin=float(s[-1]))
    try:
        import scipy.sparse as sp
        import scipy.sparse.linalg as sla
    except ImportError:
        return dict(method="none (no scipy)")
    A = sp.csc_matrix((vals, (rows, cols)), shape=(neq, neq))
    lu = sla.splu(A)
    Ainv = sla.LinearOperator((neq, neq), matvec=lu.solve, rmatvec=lambda x: lu.solve(x, trans="T"))
    n1 = sla.onenormest(A)
    ninv = sla.onenormest(Ainv)
    return dict(method="scipy splu + onenormest (1-norm estimate)", cond=float(n1 * ninv), norm1=float(n1),
                norm1_inv=float(ninv))


def _krylov(log):
    """Krylov iterations per Newton step from the iprint = 3 output."""
    per, cur, fn = [], 0, []
    started = False
    with open(log, errors="replace") as f:
        for line in f:
            m = ITER_RE.search(line)
            if m:
                if started:
                    per.append(cur)
                started = True
                cur = 0
                fn.append(float(m.group(2).replace("D", "E")))
                continue
            if KRY_RE.match(line):
                cur += 1
    if started and cur:
        per.append(cur)
    return per, fn


def cmd_analyse(opts):
    import numpy as np
    summary = {}
    for case in sorted(os.listdir(opts.out)):
        cdir = os.path.join(opts.out, case)
        if not os.path.isdir(cdir):
            continue
        S = summary[case] = dict(runs={})
        names = sorted(os.listdir(cdir))
        # default (possibly chunked)
        defaults = [n for n in names if n.startswith("serial-default")]
        cols_all, cdatas, ddata = [], [], None
        for n in defaults:
            r, ex, data = _load(os.path.join(cdir, n))
            if data is not None and "col_col" in data:
                cdatas.append(data)
            S["runs"][n] = dict(exit=ex.get("exit"), error=(r or {}).get("error"), wall=ex.get("wall_s"))
            if data is None:
                continue
            if "dd_Dc" in data:
                ddata = data
                S["dd"] = analyse_dd(np, data)
                S["inputs"] = r["case_inputs"]
                S["neq"] = r["neq"]
                S["sfsetnk_vs_psetnk"] = r["sfsetnk_vs_psetnk"]
                S["diag_removed_max_abs_scaled"] = r["diag_removed_max_abs_scaled"]
                S["capture"] = dict(A=r["capture_A"], B=r["capture_B"], C=r.get("capture_C"))
                S["cond"] = _cond(np, data)
            cr = analyse_cols(np, data)
            if cr:
                cr["n_stale_cols"] = r.get("n_stale")
                cols_all.append(cr)
        if cols_all:
            S["columns"] = _merge_cols(cols_all)
            if ddata is not None and S["columns"]["n_columns"] == S["neq"]:
                # every column compared: Jhat + (full - stored) is the full-evaluation Jacobian; its dd error must
                # fall to truncation if locality, band and history explain every inconsistency
                rows = np.concatenate([d["col_row"] for d in cdatas])
                cols = np.concatenate([d["col_col"] for d in cdatas])
                vals = np.concatenate([d["col_full"] - d["col_capt"] for d in cdatas])
                S["dd_corrected"] = analyse_dd(np, ddata, corr=(rows, cols, vals))
        # variants
        S["variants"] = {}
        for n in names:
            if not n.startswith("serial-") or n.startswith("serial-default"):
                continue
            r, ex, data = _load(os.path.join(cdir, n))
            V = dict(exit=ex.get("exit"), error=(r or {}).get("error"))
            if data is not None and r and not r.get("error"):
                dd = analyse_dd(np, data)
                V["dd_rel_cen"] = {t: dict(zip([str(e) for e in dd["eps"]], x["rel_cen"]))
                                   for t, x in dd["vtypes"].items()}
                V["nnz"] = r["capture_B"]["nnz"]
                V["t_exmain_B"] = r["capture_B"]["t_exmain"]
                cr = analyse_cols(np, data)
                if cr:
                    cr["n_stale_cols"] = r.get("n_stale")
                    V["columns"] = {k: v for k, v in cr.items() if k not in ("entries_above", "history_above")}
                    V["columns"]["by_pair"] = _pairs(cr["entries_above"])
            S["variants"][n[len("serial-"):]] = V
        # newton
        S["newton"] = {}
        for n in names:
            if not n.startswith("newton-"):
                continue
            r, ex, _ = _load(os.path.join(cdir, n))
            per, fn = _krylov(os.path.join(cdir, n, "run.log"))
            N = dict(exit=ex.get("exit"), krylov_per_newton=per, fnrm=fn)
            if r:
                for k in ("iterm", "nni", "nli", "npe", "nps", "nfe", "ncfl", "t_exmain", "timers", "ilu_msr_len",
                          "ilu_nnz_LU", "ilu_msr_jlu1_ok", "jac_nnz_last", "inputs", "rconds", "fnrm_max_end",
                          "error", "exmain_error", "premeth"):
                    if k in r:
                        N[k] = r[k]
            S["newton"][n[len("newton-"):]] = N
        # omp
        S["omp"] = _omp(np, cdir, names)
    with open(os.path.join(opts.out, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1, sort_keys=True, default=float)
    with open(os.path.join(opts.out, "report.md"), "w") as f:
        f.write(report_md(summary, opts.out))
    print("wrote", os.path.join(opts.out, "report.md"))


def _merge_cols(parts):
    m = dict(n_columns=sum(p["n_columns"] for p in parts))
    for k in ("max_full_minus_local", "max_local_minus_capt_inband", "max_outside_band", "max_full_minus_stored"):
        m[k] = max(p.get(k, 0.0) for p in parts)
    for k in ("n_outside_band", "n_above", "n_above_real", "n_history_above", "n_stale_cols",
              "n_full_minus_stored"):
        m[k] = sum((p[k] or 0) for p in parts)
    m["entries_above"] = [e for p in parts for e in p["entries_above"]]
    m["history_above"] = [e for p in parts for e in p["history_above"]][:200]
    m["by_pair"] = _pairs(m["entries_above"])
    m["outside_band_above"] = [e for p in parts for e in p["outside_band_above"]]
    m["outside_band_pairs"] = _pairs(m["outside_band_above"])
    return m


def _pairs(ents):
    """Group locality entries by (row eq, column eq, dix, diy, row region, real)."""
    g = {}
    for e in ents:
        k = "{} <- {} dix {:+d} diy {:+d} @{} {}".format(e["row_eq"], e["col_eq"], e["dix"], e["diy"],
                                                          e["row_region"], "real" if e["real"] else "roundoff?")
        x = g.setdefault(k, dict(n=0, max_abs=0.0, example=None))
        x["n"] += 1
        if abs(e["d"]) > x["max_abs"]:
            x["max_abs"] = abs(e["d"])
            x["example"] = "{}({},{}) <- {}({},{}) d={:.3e} full={:.3e}".format(
                e["row_eq"], e["row_ix"], e["row_iy"], e["col_eq"], e["col_ix"], e["col_iy"], e["d"], e["full"])
    return dict(sorted(g.items(), key=lambda kv: -kv[1]["max_abs"]))


def _omp(np, cdir, names):
    ref_dir = None
    for n in names:
        if n.startswith("serial-default"):
            ref_dir = os.path.join(cdir, n)
            break
    if ref_dir is None:
        return {}
    _, _, ref = _load(ref_dir)
    if ref is None:
        return {}
    out = {}
    omp_serial = None
    for n in names:
        if not n.startswith("omp-"):
            continue
        r, ex, data = _load(os.path.join(cdir, n))
        O = dict(exit=ex.get("exit"), error=(r or {}).get("error"), omp=(r or {}).get("omp"))
        if data is not None and r and not r.get("error"):
            O["src"] = r["capture_B"]["src"]
            O["vs_serial_build"] = _jdiff(np, (data["vB"], data["jB"], data["iB"]), (ref["vB"], ref["jB"], ref["iB"]),
                                          ref["sf"], ref["su"], len(ref["sf"]))
            O["sfscal_equal"] = bool(np.array_equal(data["sf"], ref["sf"]))
            O["f0_equal"] = bool(np.array_equal(data["f0"], ref["f0"]))
            if n == "omp-serial":
                omp_serial = data
            elif omp_serial is not None:
                O["vs_omp_serial"] = _jdiff(np, (data["vB"], data["jB"], data["iB"]),
                                            (omp_serial["vB"], omp_serial["jB"], omp_serial["iB"]),
                                            ref["sf"], ref["su"], len(ref["sf"]))
            dd = analyse_dd(np, data)
            O["dd_rel_cen"] = {t: x["rel_cen"] for t, x in dd["vtypes"].items()}
        out[n] = O
    # thread-to-thread
    keys = [n for n in out if n.startswith("omp-t") and "vs_serial_build" in out[n]]
    if len(keys) > 1:
        _, _, d0 = _load(os.path.join(cdir, keys[0]))
        for n in keys[1:]:
            _, _, d1 = _load(os.path.join(cdir, n))
            out[n]["vs_" + keys[0]] = _jdiff(np, (d1["vB"], d1["jB"], d1["iB"]), (d0["vB"], d0["jB"], d0["iB"]),
                                             ref["sf"], ref["su"], len(ref["sf"]))
    return out


def _e(x):
    return "-" if x is None else "{:.2e}".format(x)


def report_md(S, out):
    L = ["# Jacobian-RHS consistency check (T465)", "",
         "Output of `tools/yolo/jaccheck.py analyse` for `{}`. Units: nksol's scaled variables "
         "(Jhat = diag(sfscal) J diag(1/suscal); sfsetnk normalises Jhat's rows, so an entry of 1e-6 is 1e-6 of its "
         "row's norm).".format(out), ""]
    for case, C in S.items():
        L += ["## " + case, ""]
        if "dd" not in C:
            L += ["No default run data: " + json.dumps(C.get("runs")), ""]
            continue
        inp = C["inputs"]
        L += ["neq {}; inputs: {}".format(C["neq"], ", ".join("{}={}".format(k, v) for k, v in inp.items())), "",
              "Jacobian (psetnk, y0): nnz {}; sfsetnk vs psetnk at the same state: bitwise {} ({} entries differ, "
              "max scaled {}); diagonal removed (-1/dtuse, -1/dtphi, -nufak) max scaled {}.".format(
                  C["capture"]["B"]["nnz"], C["sfsetnk_vs_psetnk"]["bitwise_equal"],
                  C["sfsetnk_vs_psetnk"]["n_diff"], _e(C["sfsetnk_vs_psetnk"]["max_abs_scaled"]),
                  _e(C["diag_removed_max_abs_scaled"])), ""]
        cd = C.get("cond", {})
        L += ["Condition of Jhat: {} ({}).".format(_e(cd.get("cond")), cd.get("method")), ""]
        dd = C["dd"]
        L += ["### (a) Directional derivative, ||Jhat v - D(eps)|| / ||D||, central difference", "",
              "| v | " + " | ".join("{:.0e}".format(e) for e in dd["eps"]) + " | best | J(del) vs J(10 del) | "
              "rows above |", "|---|" + "---|" * (len(dd["eps"]) + 3)]
        for t, x in dd["vtypes"].items():
            L.append("| {} | ".format(t) + " | ".join(_e(y) for y in x["rel_cen"]) +
                     " | {} | {} | {} |".format(_e(x["best_rel"]), _e(x.get("rel_J_del_vs_del2")), x.get("n_flagged")))
        L += ["", "Forward difference, v = all: " + ", ".join(
            "{:.0e}: {}".format(e, _e(y)) for e, y in zip(dd["eps"], dd["vtypes"]["all"]["rel_fwd"])), ""]
        L += ["Per equation and region (v = all), relative error at eps = 1e-2 / 1e-4 / 1e-6 / 1e-8 / 1e-10 and the "
              "largest absolute row error at the best eps:", "",
              "| eq/region | rows | 1e-2 | 1e-4 | 1e-6 | 1e-8 | 1e-10 | max abs |", "|---|---|---|---|---|---|---|---|"]
        pick = [dd["eps"].index(e) for e in (1e-2, 1e-4, 1e-6, 1e-8, 1e-10) if e in dd["eps"]]
        for g, x in dd["groups"].items():
            L.append("| {} | {} | ".format(g, x["n"]) + " | ".join(_e(x["rel_cen"][i]) for i in pick) +
                     " | {} |".format(_e(x["absmax_best"])))
        fl = dd["flagged"]
        L += ["", "Rows above truncation (min over eps of |Jhat v - D| > 10 |(Jhat(del) - Jhat(10 del)) v| + 1e-8): "
              "{}".format(len(fl)), ""]
        if fl:
            L += ["| v | row | region | err | trunc | Jv | |Df - Dc| (nonsmooth) |", "|---|---|---|---|---|---|---|"]
            for x in sorted(fl, key=lambda x: -x["err"])[:40]:
                L.append("| {} | {}({},{}) | {} | {} | {} | {} | {} {} |".format(
                    x["v"], x["eq"], x["ix"], x["iy"], x["region"], _e(x["err"]), _e(x["trunc"]), _e(x["Jv"]),
                    _e(x["kink"]), "yes" if x["nonsmooth"] else ""))
            L.append("")
        dc = C.get("dd_corrected")
        if dc:
            L += ["With Jhat corrected by the full-evaluation columns (every column compared in (b)): "
                  "best relative error per v " + ", ".join("{} {}".format(t, _e(x["best_rel"]))
                                                         for t, x in dc["vtypes"].items()) +
                  "; rows still above truncation: {} ({} where F is not differentiable at y0: forward and central "
                  "differences disagree as eps -> 0).".format(len(dc["flagged"]),
                                                              sum(1 for x in dc["flagged"] if x["nonsmooth"])), ""]
            if dc["flagged"]:
                L += ["| v | row | region | err | trunc | Jv | |Df - Dc| (nonsmooth) |", "|---|---|---|---|---|---|---|"]
                for x in sorted(dc["flagged"], key=lambda x: -x["err"])[:30]:
                    L.append("| {} | {}({},{}) | {} | {} | {} | {} | {} {} |".format(
                        x["v"], x["eq"], x["ix"], x["iy"], x["region"], _e(x["err"]), _e(x["trunc"]), _e(x["Jv"]),
                        _e(x["kink"]), "yes" if x["nonsmooth"] else ""))
                L.append("")
        cr = C.get("columns")
        if cr:
            L += ["### (b) Locality: stored column vs full-evaluation column", "",
                  "{} columns; stale (F(y0) not reproduced) {}; max |full - local| {}; max |local - stored| in band {}; "
                  "local entries outside jac_calc's row band {} (max {}); entries |full - local| > 1e-6: {} "
                  "({} keep their size at 100x and 1e4x dyl = missed couplings); |local - stored| > 1e-6 in band: {}."
                  .format(cr["n_columns"], cr["n_stale_cols"], _e(cr["max_full_minus_local"]),
                          _e(cr["max_local_minus_capt_inband"]), cr["n_outside_band"], _e(cr["max_outside_band"]),
                          cr["n_above"], cr["n_above_real"], cr["n_history_above"]), "",
                  "Stored column vs full evaluation (what the solver sees; jac_calc's window is xrinc_jac, the local "
                  "evaluation above uses the input xrinc): entries |full - stored| > 1e-6: {} (max {}).".format(
                      cr.get("n_full_minus_stored"), _e(cr.get("max_full_minus_stored", 0.0))), ""]
            if cr["by_pair"]:
                L += ["| row <- column, offset, row region, class | n | max |d| | largest |", "|---|---|---|---|"]
                for k, x in list(cr["by_pair"].items())[:60]:
                    L.append("| {} | {} | {} | {} |".format(k, x["n"], _e(x["max_abs"]), x["example"]))
                L.append("")
            if cr.get("outside_band_pairs"):
                L += ["Entries > 1e-6 that jac_calc drops because the row lies outside its band iv-ubw..iv+lbw "
                      "(lbw = ubw = {}):".format(C["inputs"]["lbw"]), "",
                      "| row <- column, offset, row region | n | max | largest |", "|---|---|---|---|"]
                for k, x in list(cr["outside_band_pairs"].items())[:40]:
                    L.append("| {} | {} | {} | {} |".format(k.replace(" real", ""), x["n"], _e(x["max_abs"]),
                                                            x["example"]))
                L.append("")
        if C.get("omp"):
            L += ["### (c) OpenMP Jacobian vs the serial build", "", "| run | exit | src | vs serial build: bitwise / "
                  "n diff / max scaled | vs omp-serial | vs first threaded | dd rel (v=all, eps 1e-5, 1e-7) |",
                  "|---|---|---|---|---|---|---|"]
            for n, O in C["omp"].items():
                def jd(k):
                    x = O.get(k)
                    return "-" if not x else "{} / {} / {}".format(x["bitwise_equal"], x["n_diff"],
                                                                   _e(x["max_abs_scaled"]))
                other = [k for k in O if k.startswith("vs_omp-t")]
                L.append("| {} | {} | {} | {} | {} | {} | {} |".format(
                    n, O["exit"], O.get("src", "-"), jd("vs_serial_build"), jd("vs_omp_serial"),
                    jd(other[0]) if other else "-",
                    ", ".join(_e(y) for y in O.get("dd_rel_cen", {}).get("all", [])) or (O.get("error") or "-")))
            L.append("")
        if C.get("newton"):
            L += ["### (d) Preconditioner statistics on the ramp step", "",
                  "| variant | exit | iterm | Newton its | Krylov per Newton step | npe | ILU nnz (L+U) / Jac nnz | "
                  "lenplumx | t exmain s | t jac s | t fact s | fnrm max end |", "|---|---|---|---|---|---|---|---|---|"
                  "---|---|---|"]
            for v, N in C["newton"].items():
                ilu = "-"
                if N.get("ilu_nnz_LU"):
                    ilu = "{} / {} = {:.2f}".format(N["ilu_nnz_LU"], N.get("jac_nnz_last"),
                                                    N["ilu_nnz_LU"] / max(N.get("jac_nnz_last", 1), 1))
                elif N.get("rconds"):
                    ilu = "banded; rcond " + ", ".join(_e(x) for x in N["rconds"][:3])
                t = N.get("timers", {})
                L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                    v, N["exit"], N.get("iterm"), N.get("nni"), N["krylov_per_newton"], N.get("npe"), ilu,
                    N.get("inputs", {}).get("lenplumx"), "{:.1f}".format(N.get("t_exmain", 0)),
                    "{:.1f}".format(t.get("ttjstor", 0)), "{:.2f}".format(t.get("ttmatfac", 0)),
                    _e(N.get("fnrm_max_end"))))
            L.append("")
        if C.get("variants"):
            L += ["### Window and clip variants: Jacobian nnz, dd error, locality", "",
                  "| variant | exit | nnz | dd rel (v=all) eps 1e-5 / 1e-7 | columns | |full-local| > 1e-6 (real) | "
                  "stale | max outside band | |full-stored| > 1e-6 |", "|---|---|---|---|---|---|---|---|---|"]
            for v, V in C["variants"].items():
                c = V.get("columns", {})
                L.append("| {} | {} | {} | {} | {} | {} ({}) | {} | {} | {} |".format(
                    v, V["exit"], V.get("nnz"), " / ".join(_e(y) for y in V.get("dd_rel_cen", {}).get("all", {})
                                                          .values()),
                    c.get("n_columns"), c.get("n_above"), c.get("n_above_real"), c.get("n_stale_cols"),
                    _e(c.get("max_outside_band")), c.get("n_full_minus_stored")))
            L.append("")
            for v, V in C["variants"].items():
                bp = V.get("columns", {}).get("by_pair")
                if bp:
                    L += ["Variant {} locality pairs:".format(v), ""] + [
                        "- {}: n {}, max {}, {}".format(k, x["n"], _e(x["max_abs"]), x["example"])
                        for k, x in list(bp.items())[:15]] + [""]
    return "\n".join(L) + "\n"


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "child":
        _child(sys.argv[2])
        return
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--serial", required=True, help="python of the serial build")
    p.add_argument("--omp", help="python of the OpenMP build")
    p.add_argument("--out", required=True)
    p.add_argument("--states", default=os.path.join(__import__("cases").DATA_ROOT, "baseline-v0.0-base"),
                   help="reconverge.py baseline directory: <states>/<case>/prepare/start_state.h5")
    p.add_argument("--cases", nargs="+", default=["standin_dnull_imp2", "d3dHsm", "box2", "input_example"])
    p.add_argument("--parts", nargs="+", default=["dd", "columns", "variants", "newton", "omp"])
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--chunks", type=int, default=3, help="processes for the all-column run of a large case")
    p.add_argument("--per-group", type=int, default=12, help="sampled columns per (type, region) in large variants")
    p.add_argument("--omp-repeats", type=int, default=2)
    p.add_argument("--pandf1", action="store_true",
                   help="omp part: OMPParallelPandf1 = 1 as well (the parallel RHS; T474), default 0")
    p.add_argument("--newton-iters", type=int, default=10)
    p.add_argument("--variants", nargs="+", default=None,
                   help="names from VARIANTS for the variants/newton parts (default: the T465 set)")
    p.add_argument("--set", action="append", default=[],
                   help="pkg.var=value applied in every child after the restore (T478), before a variant's own")
    p.add_argument("--timeout", type=int, default=5400)
    p.add_argument("--keep", action="store_true", help="skip runs that already have a result.json")
    p = sub.add_parser("kink", help="one-sided derivative probe of the given rows (0-based) of one case")
    p.add_argument("--python", required=True)
    p.add_argument("--case", required=True)
    p.add_argument("--rows", type=int, nargs="+", required=True)
    p.add_argument("--name", default="kink")
    p.add_argument("--out", required=True)
    p.add_argument("--states", default=os.path.join(__import__("cases").DATA_ROOT, "baseline-v0.0-base"))
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--keep", action="store_true")
    p = sub.add_parser("analyse")
    p.add_argument("--out", required=True)
    opts = ap.parse_args()
    if opts.cmd == "kink":
        rd = run_child(opts.python, opts.case, opts.name, dict(mode="kink", rows=opts.rows), opts)
        with open(os.path.join(rd, "result.json")) as f:
            r = json.load(f)
        print("error:", r.get("error"), "stale:", r.get("kink_stale"), "columns probed:", r.get("n_cols_probed"))
        for k in r.get("kinks", [])[:60]:
            print("{row_eq}({row_ix},{row_iy}) {row_region} <- {col_eq}({col_ix},{col_iy}): D+ {dplus:.4e} "
                  "D- {dminus:.4e} jump {jump:.2e} drift {drift:.1e}".format(**k))
        return
    if opts.cmd == "run":
        if "omp" in opts.parts and not opts.omp:
            opts.parts = [x for x in opts.parts if x != "omp"]
        cmd_run(opts)
    else:
        cmd_analyse(opts)


if __name__ == "__main__":
    main()
