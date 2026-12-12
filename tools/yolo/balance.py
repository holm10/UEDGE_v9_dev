#!/usr/bin/env python3
"""Particle, parallel-momentum and power balance of a converged UEDGE state in three closure kinds (T464, epic T455 F6).

Builds on src/uedge/balance.py (UeBalance: the classic whole-domain power and particle accounting from the flux and
source arrays). This tool works from the residual itself: every number below comes from one full RHS evaluation
`pandf(-1,-1)` at the saved state (and from further evaluations with one switch changed, see "toggles"), so it
describes the equations the solver actually solved.

Equations (one per species): n<i> ion/inertial-atom continuity (resco, particles/s), g<k> gas continuity (resng),
u<i> parallel momentum (resmo, N), te/ti electron/ion energy (resee/resei, W), tg<k> gas energy (reseg, W).
Totals: nuclei of each element (ions + atoms + 2 x molecules), parallel momentum ions + atoms, energy te + ti + tg.

Cells. An equation's cells are the interior cells whose yldot row is that residual (yldot == (1-iseqalg) res/norm);
rows that bouncon overwrites (plates, cuts, limiter, symmetry) are not cells of the balance. Regions: core,
sol (all SOL incl. legs), pfr_l<j>/pfr_r<j> (private flux of each leg), leg_l<j>/leg_r<j> (whole leg, SOL + PFR) and
whole. A momentum cell (ix,iy) is the staggered cell around the east face of cell ix and belongs to ix's region.

Kind 1, flux-form closure. For a region R:  res_c = V_c - D_c in every cell, with D_c the residual's own flux
divergence, rebuilt from its face arrays exactly as the Fortran forms it (fnix/fniy, fngx/fngy, fmix/fmiy/fmixy,
feex/feey, feix/feiy, fegx/fegy, with fluxfacy, cfneutdiv), and V_c = res_c + D_c everything else (all volume terms).
  phi_out  = net outflow through R's boundary faces (faces to a cell outside R, to a guard cell or to a BC row),
             split by what lies behind the face (plate, core boundary, wall, another region, a BC row)
  T        = sum_R D - phi_out: the part of the divergence that does not telescope (a face that the two cells on its
             sides do not share with opposite signs). Zero to round-off for a conservative discretization.
  gap      = sum_R V - phi_out = sum_R res + T. Closes to the solver tolerance if the discretization is conservative.
  budget   = sum_R ftol * norm_c / sfscal_c: the largest |sum_R res| the convergence test (max|sfscal*yldot| <= ftol)
             allows. Status: 'round-off' (|gap| <= 1e-12 x the face and source magnitudes), 'tol' (<= budget),
             'ABOVE' (> budget).
  V is split into named terms (sum_R of each) and the unnamed remainder (V minus the exclusive named terms).

Kind 2, exchange pairs. Each pair's two sides, per region, over the cells where both sides are equations; the defect
(side A + side B) against round-off and against the tolerance budget of both equations. A side is measured with a
toggle (the residual change when one coefficient that multiplies that side is set to 0) or read from the arrays.

Kind 3, named non-conservative terms (v.grad p work, Joule, viscous heating, pressure-gradient force): their sum per
region, with the stencil's order p and the expected order of the case (min(p, 1) when any equation is upwinded,
meth = 33). `order` compares a term between a case and its doubled grids (tools/yolo/refine.py): observed change,
observed order and the Richardson error estimate of the fine value.

Commands:
  report  --python P --case C --state S --out DIR [--label L] [--ftol 1e-8]   one case (one subprocess)
  all     --python P --out DIR [--cases a,b] [--jobs 4]                        the baseline cases, start states of T463
  order   --out DIR --runs name=dir,name=dir,...                                observed order between refinement levels
  md      --out DIR                                                             rebuild balance.md from the JSON files
  child   spec.json                                                             internal
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# Case data lives outside the repository: $YOLO_DATA_ROOT, or <parent of this worktree>/data/T455
# (../uedge-wt/data/T455 for the worktree ../uedge-wt/yolo).
DATA_ROOT = os.environ.get("YOLO_DATA_ROOT") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "data", "T455")
BASELINE = os.path.join(DATA_ROOT, "baseline-v0.0-base")
GUARDS = ("core_bdry", "pfr_bdry", "wall", "other_guard")
RO = 1e-12          # round-off level, relative to the magnitudes summed
FTOL = 1e-8         # reconverge.py's ftol_conv (max |sfscal*yldot| of a converged state)

# --------------------------------------------------------------------------------------------------------------
# Terms. toggles: {name: value}; the term is res(base) - res(toggled) (its contribution to V, at fixed yl).
# excl: equation kinds for which the term is part of the exclusive split of V (the unnamed remainder subtracts it).
# --------------------------------------------------------------------------------------------------------------
TOGGLES = [
    dict(key="cnsor", name="atomic particle sources, plasma side (cnsor: psor, psorxr, psori)", toggles={"cnsor": 0.0},
         excl={"n"}),
    dict(key="cngsor", name="atomic particle sources, gas side (cngsor: psorg, psorcxg, psorrg)",
         toggles={"cngsor": 0.0}, excl={"g"}),
    dict(key="cpgx", name="pressure-gradient force (cpgx)", toggles={"cpgx": 0.0}, excl={"u"}, kind3=True,
         p=2, stencil="face gradient (p(ix+1)-p(ix))*gxf at the momentum cell's centre: central, p = 2"),
    dict(key="cfneutsor_mi", name="neutral momentum coupling, ion side (cfneutsor_mi: CX, iz, rc, cngmom, cmwall)",
         toggles={"cfneutsor_mi": 0.0}, excl={"u_ion"}),
    dict(key="cfupcx", name="ion-atom CX momentum exchange (cfupcx)", toggles={"cfupcx": 0.0}, excl={"u_atom"}),
    dict(key="cfmsor", name="msor + msorxr momentum (cfmsor)", toggles={"cfmsor": 0.0}, excl={"u_ion"}),
    dict(key="cvgp", name="v.grad(p) work, e and i (cvgp)", toggles={"cvgp": 0.0}, excl={"te", "ti"}, kind3=True,
         p=2, stencil="face products v*grad p averaged to the cell centre (parallel and drift parts): p = 2 on a "
                      "smooth mesh, 1 where gx/gy jump (X-point, cuts)"),
    dict(key="cfvgp_atom", name="inertial-atom v.grad(p) work in the Ti equation (cfvgpx[1], cfvgpy[1])",
         # cfvgpx(2) = 0 would switch to the old up*grad(p) branch (pandf_plasma_continuity.m:970); 1e-300 keeps
         # the branch and removes the term
         toggles={"cfvgpx[1]": 1e-300, "cfvgpy[1]": 0.0}, excl={"ti"}, kind3=True, p=2, needs_atoms=True,
         stencil="as cvgp, atom velocities (uuxg*gpix, vyg*gpiy face products averaged; isupgon branch)"),
    dict(key="cvgpg", name="gas v.grad(pg) work (cvgpg)", toggles={"cvgpg": 0.0}, excl={"tg"}, kind3=True, p=2,
         stencil="as cvgp, gas velocities"),
    dict(key="jhswitch", name="Joule heating J.E (jhswitch)", toggles={"jhswitch": 0}, excl={"te"}, kind3=True, p=2,
         stencil="jhswitch=1: -div(phi J) with face averages; >1: E.J face averages: p = 2"),
    dict(key="visc", name="viscous heating (cfvisx, cfvisy)", toggles={"cfvisx": 0.0, "cfvisy": 0.0},
         excl={"ti", "tg"}, kind3=True, p=2,
         stencil="eta (dup/dx)^2 central (p = 2); dup/dy one-sided on the X-point rows (isxpty = 0/-1): p = 1 there"),
    # the two parts of the viscous heating separately (T477: which part does not converge); they overlap "visc"
    dict(key="visc_x", name="viscous heating, poloidal part visx (dup/dx)^2 (cfvisx)", toggles={"cfvisx": 0.0},
         excl=set(), kind3=True, p=2, stencil="eta (dup/dx)^2, dup/dx across the cell from its two faces: p = 2"),
    dict(key="visc_y", name="viscous heating, radial part visy (dup/dy)^2 - sin(theta) visy dup/dx dup/dy (cfvisy)",
         toggles={"cfvisy": 0.0}, excl=set(), kind3=True, p=2,
         stencil="dup/dy: average of the two radial face gradients (p = 2); one-sided on the four cells at each "
                 "X-point (isxpty = 0/-1): p = 1 there"),
    dict(key="cftgeqp", name="gas-ion thermal equipartition (cftgeqp)", toggles={"cftgeqp": 0.0}, excl={"ti", "tg"}),
    dict(key="cfneutsor_ee", name="atomic energy terms, electron side (cfneutsor_ee: vsoree = ionization, "
                                  "recombination, H radiation, dissociation)", toggles={"cfneutsor_ee": 0.0},
         excl={"te"}),
    dict(key="cfneutsor_ei", name="atomic energy terms, ion side (cfneutsor_ei)", toggles={"cfneutsor_ei": 0.0},
         excl={"ti"}),
    dict(key="chrad", name="hydrogen radiation loss (chradi, chradr)", toggles={"chradi": 0.0, "chradr": 0.0},
         excl=set()),
    dict(key="cnimp", name="impurity radiation loss (cnimp)", toggles={"cnimp": 0.0}, excl={"te"}),
    dict(key="cftiimpg", name="ion cooling on cold impurity gas (cftiimpg)", toggles={"cftiimpg": 0.0}, excl={"ti"}),
    dict(key="cfupimpg", name="ion drag on cold impurity gas (cfupimpg)", toggles={"cfupimpg": 0.0},
         excl={"u_ion"}),
]


# ==============================================================================================================
# child
# ==============================================================================================================

def _child(spec_path):
    import numpy as np
    with open(spec_path) as f:
        spec = json.load(f)
    os.chdir(spec["rundir"])
    out = dict(case=spec["case"], label=spec["label"], state=spec["state"], ftol=spec["ftol"], error=None)
    t0 = time.time()
    try:
        import reconverge
        reconverge._stub_matplotlib()
        from uedge import bbb, com
        from uedge.hdf5 import hdf5_restore
        out["uedge_ver"] = bbb.uedge_ver[0].decode().strip() if hasattr(bbb.uedge_ver, "__len__") else str(
            bbb.uedge_ver)
        ns = {"__name__": "__deck__", "__file__": spec["deck"]}
        with open(spec["deck"]) as f:
            exec(compile(f.read(), spec["deck"], "exec"), ns)
        bbb.restart = 1
        hdf5_restore(spec["state"])
        # initialise (sfscal, all arrays) without moving the state: nksol stops at its first norm test
        bbb.dtreal = 1e20
        bbb.isbcwdt = 0
        bbb.ftol = 1e20
        bbb.itermx = 1
        bbb.icntnunk = 0
        bbb.exmain()
        out["iterm_init"] = int(bbb.iterm)
        out.update(analyse(np, bbb, com, spec))
    except BaseException as e:
        import traceback
        out["error"] = "".join(traceback.format_exception_only(type(e), e)).strip()
        out["traceback"] = traceback.format_exc()
    out["wall_s"] = time.time() - t0
    with open(os.path.join(spec["rundir"], "balance.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True, default=_jdefault)


def _jdefault(x):
    try:
        return float(x)
    except Exception:
        return str(x)


def _split(name):
    """'cfvgpx[1]' -> ('cfvgpx', 1); 'cvgp' -> ('cvgp', None)"""
    if name.endswith("]"):
        b, i = name[:-1].split("[")
        return b, int(i)
    return name, None


def _get(bbb, com, name):
    import numpy as np
    b, i = _split(name)
    for m in (bbb, com):
        if hasattr(m, b):
            v = getattr(m, b)
            return float(np.asarray(v).ravel()[i]) if i is not None else v
    raise AttributeError(name)


def _set(bbb, com, name, value):
    import numpy as np
    b, i = _split(name)
    for m in (bbb, com):
        if hasattr(m, b):
            cur = getattr(m, b)
            if i is not None:
                cur[i] = value
            elif isinstance(cur, np.ndarray) and cur.ndim > 0:
                cur[...] = value
            else:
                setattr(m, b, value)
            return
    raise AttributeError(name)


def analyse(np, bbb, com, spec):
    nx, ny = int(com.nx), int(com.ny)
    neq = int(bbb.neq)
    nisp, nusp, ngsp = int(com.nisp), int(com.nusp), int(com.ngsp)
    nhsp, nhgsp = int(com.nhsp), int(com.nhgsp)
    nzsp = [int(v) for v in np.atleast_1d(com.nzsp)]
    zi = np.array(bbb.zi[:nisp], dtype=float)
    isupgon = [int(v) for v in np.atleast_1d(bbb.isupgon)]
    iigsp = int(bbb.iigsp) - 1 if isupgon and isupgon[0] == 1 else None
    ishymol = int(bbb.ishymol)
    isnonog = int(com.isnonog)
    fluxfacy = float(bbb.fluxfacy)
    ixm1 = np.array(bbb.ixm1, dtype=int)
    ixp1 = np.array(bbb.ixp1, dtype=int)
    vol = np.array(com.vol)
    volv = np.array(com.volv)
    sfscal = np.array(bbb.sfscal[:neq])
    iseqalg = np.array(bbb.iseqalg[:neq])
    ftol = float(spec["ftol"])

    def evaluate():
        bbb.pandf(-1, -1, neq, 1.0, bbb.yl, bbb.yldot)
        e = {}
        e["yldot"] = np.array(bbb.yldot[:neq])
        for a in ("resco", "resng", "resmo", "resee", "resei", "reseg", "fnix", "fniy", "fngx", "fngy", "fmix",
                  "fmiy", "fmixy", "feex", "feey", "feix", "feiy", "fegx", "fegy"):
            e[a] = np.array(getattr(bbb, a))
        return e

    # the convergence test sees yldot after rscalf (isrscalf = 1 reorders the u, te, ti, tg rows: equations for
    # d(nv)/dt, d(nT)/dt become dv/dt, dT/dt); the balance needs the rows before it (residual / (vol norm))
    isrscalf0 = int(bbb.isrscalf)
    v = evaluate()["yldot"] * sfscal
    bbb.isrscalf = 0
    base = evaluate()
    meta = dict(nx=nx, ny=ny, neq=neq, nisp=nisp, nusp=nusp, ngsp=ngsp, nhsp=nhsp, nhgsp=nhgsp, nzsp=nzsp,
                zi=zi.tolist(), isupgon=isupgon[:ngsp], iigsp=iigsp, ishymol=ishymol, isnonog=isnonog,
                fluxfacy=fluxfacy, nxpt=int(com.nxpt), ixlb=_l(com.ixlb), ixrb=_l(com.ixrb), ixpt1=_l(com.ixpt1),
                ixpt2=_l(com.ixpt2), iysptrx=int(com.iysptrx), iysptrx1=_l(com.iysptrx1),
                iysptrx2=_l(com.iysptrx2), geometry=_s(com.geometry), ixmp=int(bbb.ixmp),
                fnrm_max=float(np.max(np.abs(v))), fnrm_l2=float(np.sqrt(np.sum(v * v))),
                meth={k: int(getattr(bbb, k)) for k in ("methn", "methu", "methe", "methi", "methg")},
                switches={k: _scalar(_get(bbb, com, k)) for k in
                          ("isimpon", "jhswitch", "isphion", "cftiexclg", "iseesorave", "ineudif", "istgon", "cftiimpg", "isgpye",
                           "isngon", "cfvisx", "cfvisy", "cvgp", "cvgpg", "cngmom", "cmwall", "cfupcx",
                           "cnsor", "cngsor", "cpgx", "cftgeqp", "cfneut", "cmneut", "isofric", "isxpty")
                          if _has(bbb, com, k)})
    FNRM_SCALE[0] = min(1.0, meta["fnrm_max"] / ftol)
    meta["fnrm_scale"] = FNRM_SCALE[0]
    upwind = any(val == 33 for val in meta["meth"].values())
    meta["p_scheme"] = 1 if upwind else 2

    # ----- equations -----
    def eqlist():
        L = []
        for i in range(nisp):
            L.append(dict(key="n%d" % i, kind="n", sp=i, res="resco", idx=bbb.idxn[:, :, i],
                          on=bbb.isnionxy[:, :, i], norm=vol * float(bbb.n0[i]), unit="1/s"))
        for k in range(ngsp):
            L.append(dict(key="g%d" % k, kind="g", sp=k, res="resng", idx=bbb.idxg[:, :, k],
                          on=bbb.isngonxy[:, :, k], norm=vol * float(bbb.n0g[k]), unit="1/s"))
        for i in range(nusp):
            L.append(dict(key="u%d" % i, kind="u", sp=i, res="resmo", idx=bbb.idxu[:, :, i],
                          on=bbb.isuponxy[:, :, i], norm=volv * float(bbb.fnorm[i]), unit="N"))
        L.append(dict(key="te", kind="te", sp=None, res="resee", idx=bbb.idxte, on=bbb.isteonxy,
                      norm=vol * float(bbb.ennorm), unit="W"))
        L.append(dict(key="ti", kind="ti", sp=None, res="resei", idx=bbb.idxti, on=bbb.istionxy,
                      norm=vol * float(bbb.ennorm), unit="W"))
        for k in range(ngsp):
            L.append(dict(key="tg%d" % k, kind="tg", sp=k, res="reseg", idx=bbb.idxtg[:, :, k],
                          on=bbb.istgonxy[:, :, k], norm=vol * float(bbb.ennorm), unit="W"))
        return L

    eqs = eqlist()
    cfnd = float(bbb.cfneutdiv)

    def res_of(e, ev):
        a = ev[e["res"]]
        return a[:, :, e["sp"]] if a.ndim == 3 else a

    # face contributions: list of (contribution array over cells, neighbour ix array, neighbour iy array)
    IX, IY = np.meshgrid(np.arange(nx + 2), np.arange(ny + 2), indexing="ij")
    IYm = np.maximum(IY - 1, 0)
    IYp = np.minimum(IY + 1, ny + 1)

    def faces(e, ev):
        k, s = e["kind"], e["sp"]
        if k == "n":
            c = 1.0 if zi[s] != 0 else cfnd * float(bbb.cfneutdiv_fng)
            FX, FY, ff = ev["fnix"][:, :, s], ev["fniy"][:, :, s], fluxfacy
        elif k == "g":
            c = cfnd * float(bbb.cfneutdiv_fng)
            FX, FY, ff = ev["fngx"][:, :, s], ev["fngy"][:, :, s], fluxfacy
        elif k == "te":
            c, FX, FY, ff = 1.0, ev["feex"], ev["feey"], fluxfacy
        elif k == "ti":
            c, FX, FY, ff = 1.0, ev["feix"], ev["feiy"], fluxfacy
        elif k == "tg":
            c, FX, FY, ff = 1.0, ev["fegx"][:, :, s], ev["fegy"][:, :, s], 1.0
        if k in ("n", "g", "te", "ti", "tg"):
            return [(c * FX, ixp1, IY), (-c * FX[ixm1, IY], ixm1, IY), (c * ff * FY, IX, IYp),
                    (-c * ff * FY[IX, IYm], IX, IYm)]
        # momentum: cell (ix,iy) between centres ix and ixp1; east face flux fmix(ixp1), west fmix(ix)
        c = 1.0 if zi[s] > 1e-20 else cfnd * float(bbb.cfneutdiv_fmg)
        FX, FY, FXY = ev["fmix"][:, :, s], ev["fmiy"][:, :, s], ev["fmixy"][:, :, s]
        east = FX[ixp1, IY] - isnonog * FXY[ixp1, IY]
        west = -(FX - isnonog * FXY)
        return [(c * east, ixp1, IY), (c * west, ixm1, IY), (c * fluxfacy * FY, IX, IYp),
                (-c * fluxfacy * FY[IX, IYm], IX, IYm)]

    def divergence(e, ev):
        return sum(f[0] for f in faces(e, ev))

    # ----- cell masks (the residual rows) -----
    interior = np.zeros((nx + 2, ny + 2), bool)
    interior[1:nx + 1, 1:ny + 1] = True
    for e in eqs:
        idx = np.array(e["idx"], dtype=int)
        on = np.array(e["on"]) == 1
        m = interior & on & (idx >= 1) & (idx <= neq)
        r = res_of(e, base)
        exp = np.zeros_like(r)
        got = np.zeros_like(r)
        ii = np.clip(idx - 1, 0, neq - 1)
        alg = iseqalg[ii]
        exp[m] = (1 - alg[m]) * r[m] / e["norm"][m]
        got[m] = base["yldot"][ii[m]]
        same = np.abs(got - exp) <= 1e-7 * (np.abs(got) + np.abs(exp)) + 1e-300
        e["mask"] = m & same & (alg == 0)
        e["bcrows"] = int(np.sum(m & ~(same & (alg == 0))))
        e["ii"] = ii
        e["tolt"] = np.where(e["mask"], ftol / sfscal[ii], 0.0)   # tolerance of the row the test sees
        e["sfv"] = np.where(e["mask"], np.abs(v[ii]), 0.0)
    rscalf_budgets(np, bbb, com, eqs, isrscalf0, zi, iigsp)

    # ----- regions -----
    part, labels = partition(np, meta, nx, ny)
    regions = region_sets(meta, labels)
    meta["regions"] = {k: sorted(v) for k, v in regions.items()}
    meta["cells_per_label"] = {labels[i]: int(np.sum(part == i)) for i in range(len(labels))}

    # ----- toggles -----
    tog = {}
    for t in TOGGLES:
        present = [n for n in t["toggles"] if _has(bbb, com, n)]
        if not present or (t.get("needs_atoms") and iigsp is None):
            continue
        old = {n: np.copy(_get(bbb, com, n)) if isinstance(_get(bbb, com, n), np.ndarray) else _get(bbb, com, n)
               for n in present}
        if all(_iszero(np, old[n]) for n in present):
            tog[t["key"]] = dict(inactive=True)
            continue
        for n in present:
            _set(bbb, com, n, t["toggles"][n])
        try:
            ev = evaluate()
        finally:
            for n in present:
                _set(bbb, com, n, old[n])
        dV, dD = {}, {}
        for e in eqs:
            Db, Dt = divergence(e, base), divergence(e, ev)
            Vb = res_of(e, base) + Db
            Vt = res_of(e, ev) + Dt
            dV[e["key"]] = np.where(e["mask"], Vb - Vt, 0.0)
            dD[e["key"]] = float(np.sum(np.abs(np.where(e["mask"], Db - Dt, 0.0))))
        tog[t["key"]] = dict(dV=dV, dD=dD)
    again = evaluate()
    meta["reproducible"] = bool(all(np.array_equal(base[k], again[k]) for k in base))
    meta["isrscalf"] = isrscalf0

    # divergence check: cfneutdiv_fng / cfneutdiv_fmg toggles must remove exactly the rebuilt neutral divergence
    checks = {}
    for nm, kinds in (("cfneutdiv_fng", ("g", "n")), ("cfneutdiv_fmg", ("u",))):
        if not _has(bbb, com, nm):
            continue
        old = float(_get(bbb, com, nm))
        _set(bbb, com, nm, 0.0)
        try:
            ev = evaluate()
        finally:
            _set(bbb, com, nm, old)
        worst = 0.0
        for e in eqs:
            neutral = (e["kind"] == "g") or (e["kind"] in ("n", "u") and zi[e["sp"]] == 0)
            if not neutral or e["kind"] not in kinds or not np.any(e["mask"]):
                continue
            d = (res_of(e, ev) - res_of(e, base)) - divergence(e, base)
            scale = np.sum(np.abs(np.where(e["mask"], divergence(e, base), 0))) + 1e-300
            worst = max(worst, float(np.sum(np.abs(np.where(e["mask"], d, 0))) / scale))
        checks[nm] = worst
    meta["divergence_rebuild_check"] = checks
    bbb.isrscalf = isrscalf0
    evaluate()

    # ----- array terms (exactly the expressions in the Fortran) -----
    ne, te, ti = np.array(bbb.ne), np.array(bbb.te), np.array(bbb.ti)
    ni = np.array(bbb.ni)
    eqp = np.array(bbb.eqp)
    w0 = vol * eqp * (te - ti)
    nuvl = np.array(bbb.nuvl)
    # e-i friction heating in seec (pandf_plasma_continuity.m, "friction part of Q_e"), reproduced
    upe, upi, frice, nz2 = np.array(bbb.upe), np.array(bbb.upi), np.array(bbb.frice), np.array(bbb.nz2)
    fric = np.zeros_like(vol)
    for i in range(nusp):
        if zi[i] > 1e-20:
            tv = 0.25 * (frice + frice[ixm1, IY]) * (upe + upe[ixm1, IY] - upi[:, :, i] - upi[ixm1, IY, i])
            fric = fric - zi[i] ** 2 * ni[:, :, i] * tv * vol / nz2
    arr = {}
    for e in eqs:
        k, s = e["kind"], e["sp"]
        d = {}
        if k == "n":
            d["ext"] = (np.array(bbb.volpsor)[:, :, s] + np.array(bbb.snic)[:, :, s]
                        + np.array(bbb.sniv)[:, :, s] * ni[:, :, s] + np.array(bbb.voljcsor) / float(bbb.qe))
            d["nuvl"] = -nuvl[:, :, s] * vol * ni[:, :, s]
        elif k == "g":
            d["ext"] = np.array(bbb.volpsorg)[:, :, s] + np.array(bbb.psgov_use)[:, :, s] * vol
            if s == 0 and ishymol == 1:
                d["psordis"] = np.array(bbb.psordis)[:, :, 1]
        elif k == "u":
            d["ext"] = np.array(bbb.volmsor)[:, :, s] if zi[s] != 0 else np.zeros_like(vol)
            d["smov"] = np.array(bbb.smov)[:, :, s] * np.array(bbb.up)[:, :, s] if zi[s] != 0 else np.zeros_like(vol)
        elif k == "te":
            d["eqp"] = -w0
            d["fric"] = fric
            d["lin"] = np.array(bbb.seev) * te + np.array(bbb.pwrsore)
            d["nuvl"] = -nuvl[:, :, 0] * vol * float(bbb.bcee) * ne * te
            if int(bbb.isimpon) >= 2:
                d["bkg"] = np.array(bbb.pwrebkg) * vol
        elif k == "ti":
            d["eqp"] = w0
            d["lin"] = np.array(bbb.seiv) * ti + np.array(bbb.pwrsori)
            d["nuvl"] = -nuvl[:, :, 0] * vol * float(bbb.bcei) * ne * ti
            d["bkg"] = np.array(bbb.pwribkg) * vol
        arr[e["key"]] = {n: np.where(e["mask"], a, 0.0) for n, a in d.items()}
    ARRNAMES = dict(ext="external volume sources (volpsor, snic, sniv n, voljcsor / volpsorg, psgov_use / volmsor)",
                    nuvl="1-D volume loss nuvl", psordis="H2 dissociation source psordis", smov="smov*up",
                    eqp="e-i equipartition (eqp)", lin="linearised sources seev*te/seiv*ti + pwrsore/pwrsori",
                    bkg="artificial background power (pwrebkg / pwribkg)",
                    fric="e-i friction heating -zi^2 ni frice (upe - upi) vol / nz2 (reproduced)")

    def excl_kinds(e):
        k = e["kind"]
        s = {k}
        if k == "u":
            s.add("u_ion" if zi[e["sp"]] != 0 else "u_atom")
        return s

    # ----- kind 1 -----
    eq_out = {}
    for e in eqs:
        if not np.any(e["mask"]):
            eq_out[e["key"]] = dict(unit=e["unit"], cells=0, bcrows=e["bcrows"])
            continue
        r = np.where(e["mask"], res_of(e, base), 0.0)
        fl = faces(e, base)
        D = np.where(e["mask"], sum(f[0] for f in fl), 0.0)
        V = r + D
        absF = np.where(e["mask"], sum(np.abs(f[0]) for f in fl), 0.0)
        named = {}
        excl_sum = np.zeros_like(V)
        ek = excl_kinds(e)
        for t in TOGGLES:
            tt = tog.get(t["key"])
            if not tt or tt.get("inactive"):
                continue
            a = tt["dV"][e["key"]]
            if np.any(a != 0):
                named[t["key"]] = a
                if t["excl"] & ek:
                    excl_sum = excl_sum + a
        for n, a in arr[e["key"]].items():
            if np.any(a != 0):
                named["arr:" + n] = a
                excl_sum = excl_sum + a
        U = V - excl_sum
        regs = {}
        for rn, labs in regions.items():
            M = e["mask"] & np.isin(part, [labels.index(x) for x in labs])
            if not np.any(M):
                continue
            phi, by = 0.0, {}
            for (contrib, nbx, nby) in fl:
                outside = ~M[nbx, nby]
                cval = np.where(M & outside, contrib, 0.0)
                phi += float(np.sum(cval))
                # what lies behind each boundary face
                lab = np.where(e["mask"][nbx, nby], part[nbx, nby], -1 - part[nbx, nby])
                for code in np.unique(lab[M & outside]):
                    sel = M & outside & (lab == code)
                    if code >= 0:
                        name = labels[code]
                    elif labels[-1 - code] in GUARDS or labels[-1 - code].startswith("plate_"):
                        name = labels[-1 - code]
                    else:
                        name = "bcrow:" + labels[-1 - code]
                    by[name] = by.get(name, 0.0) + float(np.sum(contrib[sel]))
            sD = float(np.sum(D[M]))
            sV = float(np.sum(V[M]))
            sres = float(np.sum(r[M]))
            budget = float(np.sum(e["tolc"][M]))
            scaleF = float(np.sum(absF[M]))
            T = sD - phi
            gap = sV - phi
            named_r = {n: float(np.sum(a[M])) for n, a in named.items()}
            scaleV = float(np.sum(np.abs(V[M]))) + sum(abs(x) for x in named_r.values())
            lvl = RO * (scaleF + scaleV)
            regs[rn] = dict(cells=int(np.sum(M)), phi_out=phi, phi_by=by, sum_V=sV, sum_res=sres, budget=budget,
                            T=T, T_level=RO * scaleF, gap=gap, level_ro=lvl, status=_status(gap, lvl, budget),
                            T_status=_status(T, RO * scaleF, budget), named=named_r,
                            unnamed=float(np.sum(U[M])), unnamed_level=RO * (float(np.sum(np.abs(V[M]))) + scaleV),
                            max_sfscal_yldot=float(np.max(e["sfv"][M])))
        exclusive = [t["key"] for t in TOGGLES if t["key"] in named and t["excl"] & ek] + \
            ["arr:" + n for n in arr[e["key"]] if ("arr:" + n) in named]
        eq_out[e["key"]] = dict(unit=e["unit"], cells=int(np.sum(e["mask"])), bcrows=e["bcrows"], regions=regs,
                                exclusive=exclusive)
        e["V"], e["D"], e["r"], e["fl"], e["absF"] = V, D, r, fl, absF

    # ----- totals (kind 1 of conserved sums) -----
    totals = {}
    elems = elements(meta)
    for el, members in elems.items():
        totals["nuclei:" + el] = _total(np, [(m[0], m[1]) for m in members], eqs, part, labels, regions)
    if iigsp is not None:
        totals["momentum:ions+atoms"] = _total(np, [("u0", 1.0), ("u%d" % iigsp, 1.0)], eqs, part, labels, regions)
    # The atoms' energy is split by cftiexclg = c: the Ti equation carries c of it (feix, seic, wvh, eqpg), the atom tg
    # equation (gas species 0) the whole atom energy, and every atom-ion/atom-molecule exchange enters reseg(,,1) in
    # full and resei with (1 - c) (T476). The conserved total is te + ti + (1 - c) tg0 + the other tg.
    wtg0 = 1.0 - float(bbb.cftiexclg)
    meta["weight_tg0"] = wtg0
    totals["energy:te+ti+tg"] = _total(np, [("te", 1.0), ("ti", 1.0)] +
                                       [("tg%d" % k, wtg0 if k == 0 else 1.0) for k in range(ngsp)],
                                       eqs, part, labels, regions)

    # ----- kind 2 pairs -----
    pairs = []
    E = {e["key"]: e for e in eqs}

    def pair(name, sideA, sideB, how, note="", single=False, whole_only=False):
        """sideX: list of (eqkey, array over cells, weight). Defect over cells where every side's equation holds.
        whole_only: the whole domain only (a side smoothed over neighbouring cells, iseesorave, moves amounts across
        the region borders: only its total is conserved)."""
        sideA = [x for x in sideA if x[0] in E and np.any(E[x[0]]["mask"])]
        sideB = [x for x in sideB if x[0] in E and np.any(E[x[0]]["mask"])]
        keys = [s[0] for s in sideA + sideB]
        if not sideA:
            return
        both = np.ones_like(part, bool)
        for k in keys:
            both &= E[k]["mask"]
        A = sum(w * a for _, a, w in sideA)
        B = sum((w * a for _, a, w in sideB), np.zeros_like(vol))
        if not any(np.any(a != 0) for _, a, _ in sideA + sideB):
            return
        tolc = sum(E[k]["tolc"] for k in set(keys))
        regs = {}
        for rn, labs in regions.items():
            if whole_only and rn != "whole":
                continue
            M = both & np.isin(part, [labels.index(x) for x in labs])
            if not np.any(M):
                continue
            a, b = float(np.sum(A[M])), float(np.sum(B[M]))
            # round-off of a toggle side is set by the residual it is the difference of (V of the equation and its
            # face terms, T476), not by the side's own size
            mag = sum(float(np.sum(np.abs(E[k]["V"][M]) + E[k]["absF"][M])) for k in set(keys) if "V" in E[k])
            lvl = RO * (float(np.sum(np.abs(A[M])) + np.sum(np.abs(B[M]))) + mag)
            budget = float(np.sum(tolc[M]))
            cell = np.abs(A + B)[M]
            regs[rn] = dict(A=a, B=b, defect=a + b, level_ro=lvl, budget=budget, status=_status(a + b, lvl, budget),
                            max_cell_defect=float(np.max(cell)),
                            cells_excluded=int(np.sum(np.isin(part, [labels.index(x) for x in labs]) & interior
                                                      & ~both)))
        pairs.append(dict(name=name, how=how, note=note, sideA=[s[0] for s in sideA], sideB=[s[0] for s in sideB],
                          regions=regs))

    def tdv(key, eqk):
        t = tog.get(key)
        if not t or t.get("inactive"):
            return None
        return t["dV"].get(eqk)

    # particles: atomic exchange per element: charged states (cnsor) vs neutrals (inertial atoms in the ion arrays,
    # cnsor; gas species, cngsor), nuclei-weighted
    for el, members in elems.items():
        sa, sb = [], []
        for (k, w) in members:
            a = tdv("cnsor" if k.startswith("n") else "cngsor", k)
            if a is None:
                continue
            charged = k.startswith("n") and zi[int(k[1:])] != 0
            (sa if charged else sb).append((k, a, w))
        how = "toggles cnsor (ion arrays, incl. inertial atoms) and cngsor (gas species), nuclei-weighted"
        note = "within the charged states, ionization/recombination between charge states cancels inside side A"
        nimp = sum(1 for z in meta["nzsp"] if z > 0)
        if el.startswith("Z") and sa and int(bbb.isimpon) >= 5 and nimp == 1:
            # the nzbackg floors of the charge-state chain create nuclei (a state loses (n - floor) k, the next gains
            # n k): the artificial background source, reported in psorbgz (T476: its ionization part had the wrong
            # sign before the T476 fix)
            sb = sb + [(sa[0][0], -np.array(bbb.psorbgz), 1.0)]
            how += "; minus the artificial background source psorbgz (nzbackg floors)"
            note += "; the nzbackg floors are a source of nuclei by design (psorbgz), taken out as a third side"
        if el == "H" and ishymol == 1 and "g1" in E and np.any(E["g1"]["mask"]) and any(k == "g1" for k, _, _ in sb):
            # the molecules' ngbackg floor: psorg(,,2) holds + psorbgg(,,2), the dissociation products psordis do not:
            # an artificial source of molecules (T466-S8), taken out as a third side (2 nuclei each)
            sb = sb + [("g1", -np.array(bbb.psorbgg)[:, :, 1], 2.0)]
            how += "; minus the molecules' artificial background source psorbgg(,,2) (ngbackg(2))"
            note += "; the molecules' ngbackg(2) floor is a source of nuclei by design (psorbgg(,,2), T466-S8)"
        pair("atomic particle exchange, %s (ionization, recombination, CX): charged states vs neutrals" % el, sa, sb,
             how, note=note)
    # momentum CX ion-atom
    if iigsp is not None:
        a, b = tdv("cfupcx", "u0"), tdv("cfupcx", "u%d" % iigsp)
        if a is not None and b is not None:
            pair("ion-atom CX momentum exchange (cfupcx)", [("u0", a, 1.0)], [("u%d" % iigsp, b, 1.0)],
                 "toggle cfupcx (multiplies both sides)")
        cp0, cp1 = tdv("cpgx", "u0"), tdv("cpgx", "u%d" % iigsp)
        if "V" in E.get("u0", {}) and "V" in E.get("u%d" % iigsp, {}) and cp0 is not None and cp1 is not None:
            pair("ion-atom momentum exchange, all processes (CX, ionization, recombination): V - pressure force of "
                 "the ions vs of the atoms", [("u0", E["u0"]["V"] - cp0, 1.0)],
                 [("u%d" % iigsp, E["u%d" % iigsp]["V"] - cp1, 1.0)],
                 "all volume terms of each momentum equation except its pressure-gradient force (cpgx toggle)",
                 note="any other momentum source in either equation (volmsor, user sources, drag on impurity "
                      "gas) would also show here")
    # e-i equipartition
    pair("e-i equipartition (w0 = vol eqp (te - ti))", [("te", -w0, 1.0)], [("ti", w0, 1.0)],
         "arrays (the same w0 enters resee and resei)")
    # gas-ion thermal equipartition
    tgk = [("tg%d" % k) for k in range(ngsp)]
    a = tdv("cftgeqp", "ti")
    sb = [(k, tdv("cftgeqp", k), wtg0 if k == "tg0" else 1.0) for k in tgk if tdv("cftgeqp", k) is not None
          and k in E and np.any(E[k]["mask"])]
    if a is not None and sb:
        pair("gas-ion and atom-molecule thermal equipartition (cftgeqp), tg0 weighted by 1 - cftiexclg",
             [("ti", a, 1.0)], sb, "toggle cftgeqp (both sides)",
             note="eqpg(,,1) enters reseg(,,1) in full and seic with (1 - cftiexclg) (calc_atom_seic); the atom-"
                  "molecule term enters reseg(,,2) with (1 - cftiexclg) and reseg(,,1) in full: the atom tg "
                  "equation counts with weight 1 - cftiexclg in the energy total (T476)")
    cfx = float(bbb.cftiexclg)
    # atom-ion convective thermal exchange seit (ionization, recombination, CX of the inertial atoms):
    # resei (1 - c) seit, reseg(,,1) - seit
    if iigsp is not None and "tg0" in E and np.any(E["tg0"]["mask"]):
        seit = np.array(bbb.seit)
        if np.any(seit != 0):
            pair("atom-ion thermal energy carried by ionization, recombination and CX (seit), tg0 weighted by "
                 "1 - cftiexclg", [("ti", (1.0 - cfx) * seit, 1.0)], [("tg0", -seit, wtg0)],
                 "arrays (seit enters resei with 1 - cftiexclg and reseg(,,1) with -1)")
    # molecular dissociation energy: the molecules' sink psorg(,,2)*1.5*tg(,,2) in reseg(,,2) against the fragments'
    # 0.75*tg(,,2) each, eiamoldiss(,,1) to the ions (seic), eiamoldiss(,,2) to the atoms (cftiexclg of it in seic,
    # all of it in reseg(,,1), whose tg0 counts with weight 1 - cftiexclg: c + (1 - c) = 1; T476), and the
    # molecules' background floor psorbgg(,,2), which is in psorg(,,2) but not in psordis (T466-S8)
    if ishymol == 1 and ngsp >= 2 and "tg1" in E and np.any(E["tg1"]["mask"]):
        ead = np.array(bbb.eiamoldiss)
        tg2 = np.array(bbb.tg)[:, :, 1]
        sink = np.array(bbb.psorg)[:, :, 1] * 1.5 * tg2
        sideB = [("ti", ead[:, :, 0] + cfx * ead[:, :, 1], 1.0)]
        if "tg0" in E and np.any(E["tg0"]["mask"]):
            sideB.append(("tg0", ead[:, :, 1], wtg0))
        sideB.append(("tg1", -np.array(bbb.psorbgg)[:, :, 1] * 1.5 * tg2, 1.0))
        pair("molecular dissociation energy: molecule sink psorg(2)*1.5*tg(2) vs fragments eiamoldiss (ions, atoms)",
             [("tg1", sink, 1.0)], sideB, "arrays, as the Fortran forms them (calc_gas_energy, "
                                         "calc_gas_energy_residuals); tg0 weighted by 1 - cftiexclg",
             note="the molecules' background source psorbgg(,,2) is inside psorg(,,2) but not in psordis: taken out "
                  "as 1.5*tg(2)*psorbgg(2)")
    # ion cooling on the impurity gas (cftiimpg): the ions' loss against the impurity gas's gain
    a = tdv("cftiimpg", "ti")
    if a is not None:
        sb = [(k, tdv("cftiimpg", k), 1.0) for k in tgk if tdv("cftiimpg", k) is not None and k in E
              and np.any(E[k]["mask"])]
        pair("ion cooling on the impurity gas (cftiimpg)", [("ti", a, 1.0)], sb, "toggle cftiimpg (both sides)",
             note="no gas side when the impurity gas temperature is not an equation (istgon(2) = 0)")
    # radiation: electron loss vs reported radiated power
    a = tdv("chrad", "te")
    if a is not None:
        pr = np.array(bbb.pradhyd) * vol
        sm = float(bbb.iseesorave) > 0
        pair("hydrogen radiation: electron loss (chradi, chradr) vs radiated power pradhyd*vol", [("te", a, 1.0)],
             [("te", pr, 1.0)], "toggle chradi, chradr vs the pradhyd diagnostic",
             note="iseesorave > 0 smooths the electron loss over neighbours, pradhyd is cell-centre: whole domain only"
             if sm else "", whole_only=sm)
    a = tdv("cnimp", "te")
    if a is not None and int(bbb.isimpon) >= 2:
        if int(bbb.isimpon) >= 4:
            # charge-state impurities: the electrons lose radiation plus the binding (ionization) energy, pwrze; prad
            # is the radiated part only (oderhs.m pradzbind = pwrze - prad)
            pr = np.array(bbb.pwrze) * vol
            nm = "impurity radiation and binding energy: electron loss (cnimp) vs pwrze*vol (prad + binding)"
        else:
            pr = np.array(bbb.prad) * vol if np.array(bbb.prad).shape == vol.shape else None
            nm = "impurity radiation: electron loss (cnimp) vs radiated power prad*vol"
        if pr is not None:
            pair(nm, [("te", a, 1.0)], [("te", pr, 1.0)], "toggle cnimp vs the pwrze/prad diagnostic")
    # source averaging: cell-averaged vs cell-centre atomic sources (both should carry the same total)
    if "te" in E:
        vs, vc = np.array(bbb.vsoree), np.array(bbb.vsoreec)
        if float(bbb.iseesorave) > 0 and np.any(vs != vc):
            pair("electron atomic energy source: cell-averaged vsoree vs cell-centre vsoreec (iseesorave)",
                 [("te", vs, 1.0)], [("te", -vc, 1.0)], "arrays", whole_only=True,
                 note="the smoothing moves amounts between neighbouring cells: only the total is conserved")
    # ishosor = 1 averages the hydrogenic sources over the cell (psor from psorc); psorc is the cell-centre value of
    # the hydrogen species only, and psor(,,1) also holds psordis(,,1) (T476)
    for i in range(nhsp if int(bbb.ishosor) == 1 else 0):
        k = "n%d" % i
        ps, pc = np.array(bbb.psor)[:, :, i], np.array(bbb.psorc)[:, :, i]
        if ishymol == 1:
            ps = ps - np.array(bbb.psordis)[:, :, min(i, np.array(bbb.psordis).shape[2] - 1)]
        if k in E and np.any(ps != pc):
            pair("ionization source of species %d: cell-averaged psor vs cell-centre psorc" % i, [(k, ps, 1.0)],
                 [(k, -pc, 1.0)], "arrays")

    # ----- kind 3 -----
    k3 = []
    for t in TOGGLES:
        if not t.get("kind3"):
            continue
        tt = tog.get(t["key"])
        if not tt or tt.get("inactive"):
            k3.append(dict(key=t["key"], name=t["name"], p=t["p"], stencil=t["stencil"], inactive=True))
            continue
        per = {}
        for e in eqs:
            a = tt["dV"][e["key"]]
            if not np.any(a != 0):
                continue
            rr = {}
            for rn, labs in regions.items():
                M = e["mask"] & np.isin(part, [labels.index(x) for x in labs])
                if np.any(M):
                    rr[rn] = dict(sum=float(np.sum(a[M])), abs=float(np.sum(np.abs(a[M]))),
                                  budget=float(np.sum(e["tolc"][M])))
            per[e["key"]] = dict(regions=rr, dD=tt["dD"][e["key"]])
        k3.append(dict(key=t["key"], name=t["name"], p=t["p"], p_expected=min(t["p"], meta["p_scheme"]),
                       stencil=t["stencil"], eqs=per))

    if "te" in E and np.any(arr["te"].get("fric", 0) != 0):
        a = arr["te"]["fric"]
        rr = {}
        for rn, labs in regions.items():
            M = E["te"]["mask"] & np.isin(part, [labels.index(x) for x in labs])
            if np.any(M):
                rr[rn] = dict(sum=float(np.sum(a[M])), abs=float(np.sum(np.abs(a[M]))),
                              budget=float(np.sum(E["te"]["tolc"][M])))
        k3.append(dict(key="fric", name=ARRNAMES["fric"], p=2, p_expected=min(2, meta["p_scheme"]),
                       stencil="face averages of frice and (upe - upi) at the cell centre: p = 2",
                       eqs={"te": dict(regions=rr, dD=0.0)}))
    # ----- per-cell kind-3 arrays (T477): refine.py localize maps them between refinement levels -----
    if spec.get("rundir"):
        cells = dict(vol=vol, gx=np.array(com.gx), gy=np.array(com.gy), part=part, labels=np.array(labels),
                     ixm1=ixm1, ixp1=ixp1, nx=nx, ny=ny, ixpt1=np.array(meta["ixpt1"]),
                     ixpt2=np.array(meta["ixpt2"]), ixlb=np.array(meta["ixlb"]), ixrb=np.array(meta["ixrb"]),
                     iysptrx=meta["iysptrx"], isxpty=np.array(_get(bbb, com, "isxpty")),
                     isfixlb=np.array(bbb.isfixlb),
                     isfixrb=np.array(bbb.isfixrb))
        for nm in ("ni", "up", "te", "ti", "ng", "upi", "visx", "visy", "pri", "pre", "angfx", "gxf", "gyf",
                   "cfvcsx", "cfvcsy"):
            if _has(bbb, com, nm):
                cells["sol|" + nm] = np.array(_get(bbb, com, nm))
        for t in k3:
            if t.get("inactive"):
                continue
            for q in t["eqs"]:
                a = arr[q]["fric"] if t["key"] == "fric" else tog[t["key"]]["dV"][q]
                cells["k3|%s|%s" % (t["key"], q)] = np.where(E[q]["mask"], a, 0.0)
                cells["mask|" + q] = E[q]["mask"]
        np.savez_compressed(os.path.join(spec["rundir"], "kind3_cells.npz"), **cells)
    termnames = {t["key"]: t["name"] for t in TOGGLES}
    termnames.update({"arr:" + k: v for k, v in ARRNAMES.items()})
    toggled_dD = {k: {q: x for q, x in t["dD"].items() if x} for k, t in tog.items() if not t.get("inactive")}
    return dict(meta=meta, equations=eq_out, totals=totals, pairs=pairs, kind3=k3, termnames=termnames,
                toggle_flux_change=toggled_dD,
                inactive_toggles=[k for k, t in tog.items() if t.get("inactive")])


def rscalf_budgets(np, bbb, com, eqs, isrscalf, zi, iigsp):
    """e["tolc"]: the largest |res| per cell that the convergence test max|sfscal*yldot| <= ftol allows. With
    isrscalf = 1 the tested u/te/ti/tg rows are rscalf's (raw*k - yl*sum(n rows))/dens; inverted with the triangle
    inequality: |raw| <= (tol*dens + |yl| * sum |n-row tolerance|) / k (oderhs.m rscalf, isflxvar = 0)."""
    E = {e["key"]: e for e in eqs}
    yl = np.array(bbb.yl[:int(bbb.neq)])
    n0 = np.array(bbb.n0, dtype=float)
    n0g = np.array(bbb.n0g, dtype=float)
    nnorm = float(bbb.nnorm)
    ne, nit, ni, ng = np.array(bbb.ne), np.array(bbb.nit), np.array(bbb.ni), np.array(bbb.ng)
    nisp = len(zi)
    raw = isrscalf == 1 and int(bbb.isflxvar) == 0
    def nt(i):
        e = E.get("n%d" % i)
        return e["tolt"] if e is not None else 0.0
    for e in eqs:
        k, s, t = e["kind"], e["sp"], e["tolt"]
        if not raw or k in ("n", "g"):
            ty = t
        elif k == "te":
            ty = (t * ne + np.abs(yl[e["ii"]]) * sum(zi[i] * nt(i) * n0[i] for i in range(nisp))) / nnorm
        elif k == "ti":
            ions = sum(nt(i) * n0[i] for i in range(nisp) if not (iigsp is not None and zi[i] == 0))
            if iigsp is not None:
                cf = float(bbb.cftiexclg)
                ty = (t * (nit + cf * ni[:, :, iigsp]) + np.abs(yl[e["ii"]]) * (ions + cf * nt(iigsp) * n0[iigsp])
                      ) / nnorm
            else:
                cg = float(np.atleast_1d(bbb.cngtgx)[0])
                tg = E["g0"]["tolt"] * n0g[0] if "g0" in E else 0.0
                ty = (t * (nit + cg * ng[:, :, 0]) + np.abs(yl[e["ii"]]) * (ions + cg * tg)) / nnorm
        elif k == "tg":
            if s == 0 and iigsp is not None:
                ty = (t * ni[:, :, iigsp] + np.abs(yl[e["ii"]]) * nt(iigsp) * n0[iigsp]) / n0g[s]
            else:
                tgs = E["g%d" % s]["tolt"] * n0g[s] if ("g%d" % s) in E else 0.0
                ty = (t * ng[:, :, s] + np.abs(yl[e["ii"]]) * tgs) / n0g[s]
        elif k == "u":
            ixp1 = np.array(bbb.ixp1, dtype=int)
            IY = np.meshgrid(np.arange(ne.shape[0]), np.arange(ne.shape[1]), indexing="ij")[1]
            tn = nt(s)
            tn2 = tn[ixp1, IY] if isinstance(tn, np.ndarray) else 0.0
            nbv = 0.5 * (ni[:, :, s] + ni[ixp1, IY, s])
            ty = (t * nbv + np.abs(yl[e["ii"]]) * 0.5 * (tn + tn2) * n0[s]) / n0[s]
        e["tolc"] = np.where(e["mask"], ty * np.abs(e["norm"]), 0.0)


def _total(np, members, eqs, part, labels, regions):
    E = {e["key"]: e for e in eqs}
    members = [(k, w) for k, w in members if k in E and "V" in E[k]]
    if not members:
        return None
    regs = {}
    for rn, labs in regions.items():
        lab_idx = [labels.index(x) for x in labs]
        phi = sV = sres = budget = T = scale = 0.0
        cells = 0
        for k, w in members:
            e = E[k]
            M = e["mask"] & np.isin(part, lab_idx)
            if not np.any(M):
                continue
            cells += int(np.sum(M))
            p = 0.0
            for (contrib, nbx, nby) in e["fl"]:
                p += float(np.sum(np.where(M & ~M[nbx, nby], contrib, 0.0)))
            phi += w * p
            sV += w * float(np.sum(e["V"][M]))
            sres += w * float(np.sum(e["r"][M]))
            budget += abs(w) * float(np.sum(e["tolc"][M]))
            T += w * (float(np.sum(e["D"][M])) - p)
            scale += abs(w) * (float(np.sum(e["absF"][M])) + float(np.sum(np.abs(e["V"][M]))))
        if cells:
            lvl = RO * scale
            regs[rn] = dict(cells=cells, phi_out=phi, sum_V=sV, sum_res=sres, budget=budget, T=T, gap=sV - phi,
                            level_ro=lvl, status=_status(sV - phi, lvl, budget))
    return dict(members=members, regions=regs)


FNRM_SCALE = [1.0]   # achieved max|sfscal*yldot| / ftol of the case being analysed (set in analyse)


def _status(x, lvl, budget):
    """round-off: |x| <= 1e-12 x magnitudes; fnrm: <= the budget at the case's achieved fnrm (epic F6 level);
    tol: <= the budget at the convergence tolerance ftol; ABOVE otherwise."""
    if abs(x) <= lvl:
        return "round-off"
    if abs(x) <= budget * FNRM_SCALE[0]:
        return "fnrm"
    if abs(x) <= budget:
        return "tol"
    return "ABOVE"


def _l(a):
    import numpy as np
    return [int(v) for v in np.atleast_1d(a)]


def _s(a):
    import numpy as np
    a = np.atleast_1d(a)[0]
    return a.decode().strip() if isinstance(a, bytes) else str(a).strip()


def _has(bbb, com, n):
    n = _split(n)[0]
    return hasattr(bbb, n) or hasattr(com, n)


def _scalar(x):
    import numpy as np
    a = np.atleast_1d(np.asarray(x))
    if a.size == 1:
        return float(a[0])
    return [float(v) for v in a.ravel()[:8]]


def _iszero(np, x):
    return bool(np.all(np.asarray(x) == 0))


def partition(np, meta, nx, ny):
    """Label every interior cell with the finest region (core, sol_main, pfr_l<j>, pfr_r<j>, sol_l<j>, sol_r<j>);
    guard cells with the boundary behind them (plate_l<j>, plate_r<j>, core_bdry, pfr_bdry, wall)."""
    labels = []

    def lab(n):
        if n not in labels:
            labels.append(n)
        return labels.index(n)

    part = np.full((nx + 2, ny + 2), -1, int)
    nxpt = meta["nxpt"]
    for jx in range(nxpt):
        lb, rb = meta["ixlb"][jx], meta["ixrb"][jx]
        x1, x2 = meta["ixpt1"][jx], meta["ixpt2"][jx]
        s1, s2 = meta["iysptrx1"][jx], meta["iysptrx2"][jx]
        score = min(s1, s2, meta["iysptrx"]) if nxpt > 1 else meta["iysptrx"]
        for ix in range(lb + 1, rb + 1):
            for iy in range(1, ny + 1):
                if ix <= x1:
                    part[ix, iy] = lab("pfr_l%d" % jx) if iy <= s1 else lab("sol_l%d" % jx)
                elif ix <= x2:
                    part[ix, iy] = lab("core") if iy <= score else lab("sol_main")
                else:
                    part[ix, iy] = lab("pfr_r%d" % jx) if iy <= s2 else lab("sol_r%d" % jx)
        for iy in range(0, ny + 2):
            part[lb, iy] = lab("plate_l%d" % jx)
            part[rb + 1, iy] = lab("plate_r%d" % jx)
        for ix in range(lb + 1, rb + 1):
            part[ix, 0] = lab("core_bdry") if x1 < ix <= x2 else lab("pfr_bdry")
            part[ix, ny + 1] = lab("wall")
    part[part < 0] = lab("other_guard")
    return part, labels


def region_sets(meta, labels):
    regs = {"whole": [l for l in labels if l.startswith(("core", "sol", "pfr"))
                      and not l.endswith("bdry")]}
    if "core" in labels:
        regs["core"] = ["core"]
    regs["sol"] = [l for l in labels if l.startswith("sol")]
    for l in labels:
        if l.startswith("pfr_") and not l.endswith("bdry"):
            regs[l] = [l]
    for jx in range(meta["nxpt"]):
        for side in ("l", "r"):
            members = [l for l in ("pfr_%s%d" % (side, jx), "sol_%s%d" % (side, jx)) if l in labels]
            if members:
                regs["leg_%s%d" % (side, jx)] = members
    return {k: v for k, v in regs.items() if v}


def elements(meta):
    """{element: [(equation key, nuclei weight)]}: hydrogen = ion species < nhsp (incl. inertial atoms) + gas
    species < nhgsp (molecules weight 2); impurity j = its charge states + gas species nhgsp + j."""
    el = {"H": [("n%d" % i, 1.0) for i in range(meta["nhsp"])]}
    for k in range(meta["nhgsp"]):
        if k < meta["ngsp"]:
            el["H"].append(("g%d" % k, 2.0 if (k == 1 and meta["ishymol"] == 1) else 1.0))
    i0 = meta["nhsp"]
    for j, nz in enumerate(meta["nzsp"]):
        if nz <= 0:
            continue
        g = meta["nhgsp"] + j
        members = [("n%d" % (i0 + q), 1.0) for q in range(nz) if i0 + q < meta["nisp"]]
        if g < meta["ngsp"]:
            members.append(("g%d" % g, 1.0))
        el["Z%d" % (j + 1)] = members
        i0 += nz
    return el


# ==============================================================================================================
# parent
# ==============================================================================================================

def run_case(python, case, state, out, label, ftol):
    import reconverge
    rundir = os.path.join(out, case["name"])
    if os.path.exists(rundir):
        shutil.rmtree(rundir)
    reconverge._link_case(case, rundir)
    spec = dict(rundir=rundir, deck=os.path.join(rundir, case["deck"]), state=os.path.abspath(state),
                case=case["name"], label=label, ftol=ftol)
    sp = os.path.join(rundir, "spec.json")
    with open(sp, "w") as f:
        json.dump(spec, f, indent=1)
    env = dict(os.environ)
    env["HOME"] = rundir
    env["OMP_NUM_THREADS"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("PYTHONPATH", None)
    with open(os.path.join(rundir, "run.log"), "w") as lf:
        p = subprocess.Popen([python, "-I", os.path.abspath(__file__), "child", sp], cwd=rundir, env=env,
                             stdout=lf, stderr=subprocess.STDOUT)
    return p, rundir


def load(rundir):
    with open(os.path.join(rundir, "balance.json")) as f:
        return json.load(f)


def fmt(x, f="{:.3e}"):
    if x is None:
        return "-"
    if isinstance(x, (int, float)):
        return f.format(x)
    return str(x)


def case_md(b):
    L = []
    m = b.get("meta", {})
    L.append("## {} ({})".format(b["case"], b.get("label", "")))
    L.append("")
    if b.get("error"):
        L += ["ERROR: `{}`".format(b["error"]), ""]
        return L
    L.append("State `{}`; grid {}x{}, neq {}; geometry {}; max|sfscal*yldot| = {:.2e} (tolerance {:g}); "
             "schemes {} -> expected order of the solution p_scheme = {}; RHS re-evaluation reproducible: {}; "
             "rebuilt neutral divergence vs cfneutdiv toggles (rel): {}.".format(
                 b["state"], m["nx"], m["ny"], m["neq"], m["geometry"], m["fnrm_max"], b["ftol"], m["meth"],
                 m["p_scheme"], m["reproducible"],
                 ", ".join("{} {:.1e}".format(k, v) for k, v in m["divergence_rebuild_check"].items()) or "-"))
    L.append("")
    L.append("Regions (cells per finest label): " + ", ".join("{} {}".format(k, v) for k, v in
                                                                 m["cells_per_label"].items()))
    L.append("")
    L.append("### Kind 1: flux-form closure per equation and region")
    L.append("")
    L.append("phi_out = net outflow through the region's faces; sum V = all volume terms; gap = sum V - phi_out = "
             "sum res + T; T = non-telescoping part of the divergence; budget = tolerance allowance of sum res at ftol; "
             "status: round-off (<= 1e-12 x magnitudes), fnrm (<= budget scaled to the achieved fnrm, the epic's "
             "level), tol (<= budget at ftol), ABOVE. "
             "Units: 1/s (n, g), N (u), W (te, ti, tg).")
    L.append("")
    L.append("| eq | region | cells | phi_out | sum V | gap | budget | gap status | T | T status | unnamed V |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for q, e in b["equations"].items():
        if not e.get("regions"):
            L.append("| {} | (no equation cells; BC rows {}) | | | | | | | | | |".format(q, e.get("bcrows")))
            continue
        for rn, r in e["regions"].items():
            L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                q, rn, r["cells"], fmt(r["phi_out"]), fmt(r["sum_V"]), fmt(r["gap"]), fmt(r["budget"]),
                r["status"], fmt(r["T"]), r["T_status"], fmt(r["unnamed"])))
    L.append("")
    L.append("Totals (conserved sums; exchange terms cancel inside sum V when the pairs close):")
    L.append("")
    L.append("| total | region | phi_out | sum V | gap | budget | status | T |")
    L.append("|---|---|---|---|---|---|---|---|")
    for q, t in b["totals"].items():
        if not t:
            continue
        for rn, r in t["regions"].items():
            L.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(q, rn, fmt(r["phi_out"]), fmt(r["sum_V"]),
                                                                    fmt(r["gap"]), fmt(r["budget"]), r["status"],
                                                                    fmt(r["T"])))
    L.append("")
    L.append("Named volume terms (whole domain), per equation:")
    L.append("")
    L.append("| eq | term | whole | core | sol |")
    L.append("|---|---|---|---|---|")
    for q, e in b["equations"].items():
        regs = e.get("regions") or {}
        if "whole" not in regs:
            continue
        for n in regs["whole"]["named"]:
            L.append("| {} | {}{} | {} | {} | {} |".format(
                q, b["termnames"].get(n, n), "" if n in e.get("exclusive", []) else " (overlaps)",
                fmt(regs["whole"]["named"][n]),
                fmt(regs.get("core", {}).get("named", {}).get(n)), fmt(regs.get("sol", {}).get("named", {}).get(n))))
        L.append("| {} | unnamed remainder | {} | {} | {} |".format(
            q, fmt(regs["whole"]["unnamed"]), fmt(regs.get("core", {}).get("unnamed")),
            fmt(regs.get("sol", {}).get("unnamed"))))
    L.append("")
    L.append("Boundary outflow by what lies behind the face (whole domain):")
    L.append("")
    for q, e in b["equations"].items():
        regs = e.get("regions") or {}
        if "whole" in regs:
            L.append("- {}: ".format(q) + ", ".join("{} {}".format(k, fmt(v)) for k, v in
                                                     sorted(regs["whole"]["phi_by"].items())))
    L.append("")
    L.append("### Kind 2: exchange pairs")
    L.append("")
    L.append("| pair | region | side A | side B | defect | round-off level | budget | status | max cell defect |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for p in b["pairs"]:
        for rn, r in p["regions"].items():
            L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                p["name"], rn, fmt(r["A"]), fmt(r["B"]), fmt(r["defect"]), fmt(r["level_ro"]), fmt(r["budget"]),
                r["status"], fmt(r["max_cell_defect"])))
    L.append("")
    for p in b["pairs"]:
        if p.get("note"):
            L.append("- {}: {}".format(p["name"], p["note"]))
    L.append("")
    L.append("### Kind 3: named non-conservative terms")
    L.append("")
    L.append("| term | eq | p (stencil) | p expected | whole | core | sol | budget (whole) | flux change of toggle |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for t in b["kind3"]:
        if t.get("inactive"):
            L.append("| {} | - | {} | - | off in this case | | | | |".format(t["name"], t["p"]))
            continue
        for q, e in t["eqs"].items():
            rr = e["regions"]
            L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                t["name"], q, t["p"], t["p_expected"], fmt(rr.get("whole", {}).get("sum")),
                fmt(rr.get("core", {}).get("sum")), fmt(rr.get("sol", {}).get("sum")),
                fmt(rr.get("whole", {}).get("budget")), fmt(e["dD"])))
    L.append("")
    return L


def build_md(out, title=None, refine=None):
    runs = sorted(d for d in os.listdir(out) if os.path.exists(os.path.join(out, d, "balance.json")))
    L = ["# Balance report {}".format(title or os.path.basename(out)), "",
         "Generated {} by tools/yolo/balance.py (T464). Every number is from pandf(-1,-1) at the saved converged "
         "state (yl fixed); a toggle term is res(base) - res(coefficient set to 0) at the same yl.".format(
             time.strftime("%Y-%m-%d %H:%M")), ""]
    L += summary_md(out, runs)
    for r in runs:
        L += case_md(load(os.path.join(out, r)))
    if refine and os.path.isdir(refine):
        for c in sorted(os.listdir(refine)):
            op = os.path.join(refine, c, "order.json")
            if os.path.exists(op):
                with open(op) as f:
                    o = json.load(f)
                L += ["# Refinement: {} ({})".format(c, os.path.join(refine, c)), ""]
                rj = os.path.join(refine, c, "refine.json")
                if os.path.exists(rj):
                    with open(rj) as f:
                        rr = json.load(f)
                    L += ["| level | grid | route | Newton its | wall s | final fnrm max | kind 1 status counts | "
                          "kind 2 status counts |", "|---|---|---|---|---|---|---|---|"]
                    for lev in rr["levels"]:
                        rc = lev.get("reconverge") or {}
                        g = lev["interp"].get("new") or {}
                        k1, k2 = {}, {}
                        if lev.get("balance"):
                            bb = load(lev["balance"])
                            for e in bb.get("equations", {}).values():
                                for x in (e.get("regions") or {}).values():
                                    k1[x["status"]] = k1.get(x["status"], 0) + 1
                            for pp in bb.get("pairs", []):
                                for x in pp["regions"].values():
                                    k2[x["status"]] = k2.get(x["status"], 0) + 1
                        L.append("| x{} | {}x{} (neq {}) | {} | {} | {} | {} | {} | {} |".format(
                            lev["factor"], g.get("nx"), g.get("ny"), g.get("neq"), rc.get("route"),
                            rc.get("newton_iterations"), fmt(rc.get("wall_s"), "{:.0f}"), fmt(rc.get("fnrm_max")),
                            k1, k2))
                    L.append("")
                L += order_md(o)
    with open(os.path.join(out, "balance.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    return "\n".join(L)


def summary_md(out, runs):
    L = ["## Summary", "",
         "| case | achieved fnrm | kind 1 (eq x region) round-off / fnrm / tol / ABOVE | worst kind-1 gap / budget "
         "(at ftol) | T not round-off | kind 2 (pair x region) round-off / fnrm / tol / ABOVE | kind 3 terms active |",
         "|---|---|---|---|---|---|---|",
         ]
    for r in runs:
        b = load(os.path.join(out, r))
        if b.get("error"):
            L.append("| {} | ERROR {} | | | | | |".format(r, b["error"]))
            continue
        c1 = {"round-off": 0, "fnrm": 0, "tol": 0, "ABOVE": 0}
        worst, wname, tbad = 0.0, "-", 0
        for q, e in b["equations"].items():
            for rn, x in (e.get("regions") or {}).items():
                c1[x["status"]] += 1
                tbad += x["T_status"] != "round-off"
                ratio = abs(x["gap"]) / x["budget"] if x["budget"] > 0 else float("inf")
                if ratio > worst:
                    worst, wname = ratio, "{}:{}".format(q, rn)
        c2 = {"round-off": 0, "fnrm": 0, "tol": 0, "ABOVE": 0}
        for p in b["pairs"]:
            for rn, x in p["regions"].items():
                c2[x["status"]] += 1
        k3 = sum(1 for t in b["kind3"] if not t.get("inactive"))
        L.append("| {} | {:.1e} | {} / {} / {} / {} | {:.2e} ({}) | {} | {} / {} / {} / {} | {} |".format(
            r, b["meta"]["fnrm_max"], c1["round-off"], c1["fnrm"], c1["tol"], c1["ABOVE"], worst, wname, tbad,
            c2["round-off"], c2["fnrm"], c2["tol"], c2["ABOVE"], k3))
    L.append("")
    return L


# --------------------------------------------------------------------------------------------------------------
# observed order between refinement levels
# --------------------------------------------------------------------------------------------------------------

def order(runs):
    """runs: list of (name, balance.json dict) from coarse to fine (each a doubling). Per kind-3 term, equation and
    region: values, successive differences, observed order (three levels) and the Richardson error estimate of the
    finest value with the observed order (or the expected one when only two levels exist)."""
    import math
    res = dict(levels=[n for n, _ in runs], terms=[])
    names, budgets = {}, {}
    for n, b in runs:
        for t in b["kind3"]:
            if t.get("inactive"):
                continue
            for q, e in t["eqs"].items():
                for rn, r in e["regions"].items():
                    names.setdefault((t["key"], t["name"], t["p"], t["p_expected"], q, rn), {})[n] = r["sum"]
                    budgets.setdefault((t["key"], q, rn), {})[n] = r.get("budget", 0.0)
    for (key, name, p, pexp, q, rn), vals in sorted(names.items()):
        seq = [vals.get(n) for n, _ in runs]
        if any(v is None for v in seq):
            continue
        d = [seq[i + 1] - seq[i] for i in range(len(seq) - 1)]
        # every three successive levels give one observed order (T477: four levels and more)
        pall = [math.log(abs(d[i] / d[i + 1]), 2) if d[i] != 0 and d[i + 1] != 0 and d[i] / d[i + 1] > 0 else None
                for i in range(len(d) - 1)]
        pobs = pall[-1] if pall else None
        monotone = bool(d) and (all(x > 0 for x in d) or all(x < 0 for x in d))
        pu = pobs if (pobs is not None and pobs > 0.2) else pexp
        err = abs(d[-1]) / (2 ** pu - 1) if d else None
        budget = runs[-1][1]["kind3"]
        bmax = max(budgets.get((key, q, rn), {}).values() or [0.0])
        negligible = max(abs(x) for x in seq) <= bmax
        if negligible:
            verdict = "negligible (|term| <= tolerance budget at every level)"
        elif pobs is None:
            verdict = "not monotone: no observed order"
        elif pobs < pexp - 0.5:
            verdict = "BELOW expected order"
        else:
            verdict = "consistent with expected order"
        res["terms"].append(dict(key=key, name=name, eq=q, region=rn, p=p, p_expected=pexp, values=seq, diffs=d,
                                 p_observed=pobs, p_observed_all=pall, monotone=monotone, err_fine=err,
                                 budget_max=bmax, verdict=verdict,
                                 rel_change_last=abs(d[-1]) / abs(seq[-1]) if d and seq[-1] else None,
                                 rel_err_fine=err / abs(seq[-1]) if err is not None and seq[-1] else None))
    # controls (T477): the solution's own boundary fluxes (kind 1, whole domain) at the same levels; a kind-3 term
    # that converges like them is limited by the solution, not by its own stencil
    res["controls"] = []
    first = runs[0][1].get("equations", {})
    for q in sorted(first):
        if "regions" not in first[q] or "whole" not in first[q]["regions"]:
            continue
        by0 = first[q]["regions"]["whole"]["phi_by"]
        big = max([abs(v) for v in by0.values()] or [0.0])
        for lab in sorted(by0):
            if not (lab.startswith("plate_") or lab in ("core_bdry", "wall", "pfr_bdry")):
                continue
            seq = [b.get("equations", {}).get(q, {}).get("regions", {}).get("whole", {}).get("phi_by", {}).get(lab)
                   for _, b in runs]
            if any(v is None for v in seq) or max(abs(v) for v in seq) <= 1e-6 * big:
                continue
            d = [seq[i + 1] - seq[i] for i in range(len(seq) - 1)]
            pall = [math.log(abs(d[i] / d[i + 1]), 2) if d[i] != 0 and d[i + 1] != 0 and d[i] / d[i + 1] > 0
                    else None for i in range(len(d) - 1)]
            res["controls"].append(dict(eq=q, face=lab, values=seq, diffs=d, p_observed_all=pall,
                                        monotone=bool(d) and (all(x > 0 for x in d) or all(x < 0 for x in d)),
                                        rel_change_last=abs(d[-1]) / abs(seq[-1]) if d and seq[-1] else None))
    return res


def order_md(o):
    L = ["## Kind 3 under refinement ({})".format(" -> ".join(o["levels"])), "",
         "p_observed = log2(d1/d2) of the last two differences (three levels); err = |last difference| / "
         "(2^p - 1) with p_observed (or p expected when it is not defined): the Richardson estimate of the "
         "discretization error of the finest value.", "",
         "| term | eq | region | p stencil | p expected | values | monotone | rel change last doubling | "
         "p observed (each triple) | err (finest) | rel err | verdict |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for t in o["terms"]:
        if t["region"] not in ("whole", "core", "sol"):
            continue
        pall = t.get("p_observed_all") or [t["p_observed"]]
        L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            t["name"], t["eq"], t["region"], t["p"], t["p_expected"], ", ".join(fmt(v) for v in t["values"]),
            {True: "yes", False: "no", None: "-"}[t.get("monotone")],
            fmt(t.get("rel_change_last"), "{:.1e}"), ", ".join(fmt(x, "{:.2f}") for x in pall), fmt(t["err_fine"]),
            fmt(t["rel_err_fine"], "{:.1e}"), t.get("verdict", "")))
    L.append("")
    if o.get("controls"):
        L += ["Controls: the solution's boundary fluxes (whole domain, outflow through the faces behind which the "
              "label lies; kind 1) at the same levels. A kind-3 term that converges like them is limited by the "
              "solution's convergence, not by its own stencil.", "",
              "| eq | face | values | monotone | rel change last doubling | p observed (each triple) |",
              "|---|---|---|---|---|---|"]
        for t in o["controls"]:
            L.append("| {} | {} | {} | {} | {} | {} |".format(
                t["eq"], t["face"], ", ".join(fmt(v) for v in t["values"]), "yes" if t["monotone"] else "no",
                fmt(t.get("rel_change_last"), "{:.1e}"), ", ".join(fmt(x, "{:.2f}") for x in t["p_observed_all"])))
        L.append("")
    return L


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("child"); c.add_argument("spec")
    p = sub.add_parser("report")
    p.add_argument("--python", required=True); p.add_argument("--case", required=True)
    p.add_argument("--state", required=True); p.add_argument("--out", required=True)
    p.add_argument("--label", default="v0.0-base"); p.add_argument("--ftol", type=float, default=FTOL)
    p.add_argument("--deck-dir", default=None, help="case directory override (refined decks of refine.py)")
    p = sub.add_parser("all")
    p.add_argument("--python", required=True); p.add_argument("--out", required=True)
    p.add_argument("--cases", default=None); p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--label", default="v0.0-base"); p.add_argument("--ftol", type=float, default=FTOL)
    p.add_argument("--baseline", default=BASELINE)
    p = sub.add_parser("order")
    p.add_argument("--out", required=True)
    p.add_argument("--runs", required=True, help="name=dir,... coarse to fine; each dir holds balance.json")
    p = sub.add_parser("md"); p.add_argument("--out", required=True)
    p.add_argument("--refine", default=None, help="refine.py output dir: add each case's refinement and order")
    p.add_argument("--title", default=None)
    a = ap.parse_args()
    if a.cmd == "child":
        _child(a.spec)
        return 0
    if a.cmd == "md":
        print(build_md(os.path.abspath(a.out), a.title, a.refine))
        return 0
    if a.cmd == "order":
        runs = []
        for item in a.runs.split(","):
            n, d = item.split("=", 1)
            runs.append((n, load(d)))
        o = order(runs)
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, "order.json"), "w") as f:
            json.dump(o, f, indent=1)
        print("\n".join(order_md(o)))
        return 0
    import cases as reg
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    if a.cmd == "report":
        case = reg.get(a.case)
        if a.deck_dir:
            case["dir"] = a.deck_dir
        pr, rd = run_case(os.path.abspath(a.python), case, a.state, out, a.label, a.ftol)
        pr.wait()
        b = load(rd)
        print("\n".join(case_md(b)))
        return 1 if b.get("error") else 0
    if a.cmd == "all":
        names = a.cases.split(",") if a.cases else reg.BASELINE_CASES
        todo = [(n, os.path.join(a.baseline, n, "prepare", "start_state.h5")) for n in names]
        running = []
        while todo or running:
            while todo and len(running) < a.jobs:
                n, st = todo.pop(0)
                running.append((n,) + run_case(os.path.abspath(a.python), reg.get(n), st, out, a.label, a.ftol))
            time.sleep(1)
            for r in list(running):
                if r[1].poll() is not None:
                    running.remove(r)
                    print("done", r[0], "exit", r[1].returncode, flush=True)
        print(build_md(out, a.label))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
