#!/usr/bin/env python3
"""Thermal v.grad p work split and the kinetic-energy budget of the parallel flow (T464-9, epic T455).

balance.py (kind 3) measures the net "non-conservative" work in the te/ti equations (cvgp, the inertial-atom v.grad p,
viscous heating, e-i friction heating). This tool asks where that energy goes. All numbers come from one full RHS
evaluation pandf(-1,-1) at a saved state (isrscalf = 0) and from further evaluations with one switch changed
("toggles", as balance.py), over the residual rows of each equation (balance.py's masks and regions).

1. Split. Each thermal term is rebuilt from the arrays with exactly the Fortran's expressions
   (bbb/pandf_plasma_continuity.m calc_srcmod; bbb/pandf_plasma_energy.m calc_plasma_energy_residuals) and split
   by the velocity components that bbb/pandf_plasma_momentum.m calc_elec_velocities and bbb/pandf_potencur.m
   calc_driftterms1/2 build them from:
     electron poloidal  vex*gpex  = parallel flow (upe*rrv: ion part + current part) + ExB (v2ce) + grad-B (ve2cb)
                                    + diamagnetic (ve2cd) - vytan (non-orthogonal correction)
     electron radial    vey*gpey  = sum over ions zi n vy / ne (vy split into diamagnetic vycp, resistive vyrd,
                                    anomalous vydd (convective vcony + vy_use + vy_cft, the rest diffusive), ExB vyce,
                                    grad-B vycb, vycf, vycr, vyavis) - cfjve fqy / (sy qe ne)
     ion drift (isgpye = 0)       vygp*gpiy + v2xgp*gpix: in seic (+) and in seec (-)
     ion parallel       up*gpix (cfvgpx);  inertial atoms  uuxg*gpix, vyg*gpiy (cfvgpx(2), cfvgpy(2), cftiexclg)
     friction heating (seec), Joule heating wjdote (jhswitch), viscous heating wvh (poloidal, radial).
   Proof: the sum of the parts equals the toggle (cvgp, the atom cfvgpx/cfvgpy, cfvisx+cfvisy, jhswitch) per region.
2. Kinetic side. For each momentum species s (ions, inertial atoms) the residual resmo (N, on the staggered momentum
   cell around the east face of cell ix) is split into named forces F_k (pressure: cpgx toggle, rebuilt as electron
   and ion pressure [+ E field, friction with one equation per ion]; convection: cmfx = cmfy = 0 toggle; viscous:
   the flux divergence left with cmfx = cmfy = 0; CX: cfupcx toggle; ionization, recombination: arrays; the rest
   'other'). The discrete work is W_k = sum up(ix,iy,s) * F_k(ix,iy): the face velocity up of the momentum cell
   times the force on it. This approximates the continuous identity d/dt(1/2 m n u^2) = u.F (the discrete product
   of a cell-face velocity and a cell force is not an exact discrete energy identity). sum_k W_k = sum up*resmo, which
   is the converged residual's work (reported with its tolerance budget).
   Kinetic-energy flux 1/2 m u^2 Gamma through the plates (up and fnix at the plate face) and through core, PFR and
   outer wall (cell-centred up at the boundary cell, fniy at the face).
3. Electron identity. With Ohm's law 0 = -grad|| pe - e n E|| + R (R = frice), the electron parallel v.grad p,
   the friction heating -R.(ue - ui) and the ions' work against the electron pressure force combine to J.E.
   Reported per region: the three terms, J||.E|| = sum fqp*ex/gxf (poloidal faces), the Joule term wjdote, and the
   Ohm's-law residual work sum upe*(-gpex rrv - qe ne ex rrv + frice)*sx/gxf.

Commands:
  all     --python P --out DIR [--cases a,b] [--states DIR]   registry cases at <states>/<case>/prepare/start_state.h5
  report  --python P --case C --state S --out DIR              one registry case
  uetools --python P --out DIR --name N --src DIR --state S --boot F [--yaml input.yaml]
                                                               a UETOOLS deck: DIR/N is a copy of src (input.yaml and
                                                               its files), the boot module F puts uetools on sys.path
  md      --out DIR                                            rebuild kinetic.md from the JSON files
  child   spec.json                                            internal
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

import balance  # noqa: E402  (regions, getters; no side effects at import)

STATES_V20 = os.path.join(balance.DATA_ROOT, "v2.0", "states")
FTOL = balance.FTOL
REGS_MD = ("whole", "core", "sol")


# ==============================================================================================================
# child
# ==============================================================================================================

def _child(spec_path):
    import numpy as np
    with open(spec_path) as f:
        spec = json.load(f)
    os.chdir(spec["rundir"])
    out = dict(case=spec["case"], label=spec.get("label", ""), state=spec["state"], error=None)
    t0 = time.time()
    try:
        if spec.get("mode") == "uetools":
            sys.path.insert(0, os.path.dirname(spec["boot"]))
            __import__(os.path.splitext(os.path.basename(spec["boot"]))[0])
            from uedge import bbb, com
            from uetools import Case
            Case(spec.get("yaml", "input.yaml"))
        else:
            import reconverge
            reconverge._stub_matplotlib()
            from uedge import bbb, com
            ns = {"__name__": "__deck__", "__file__": spec["deck"]}
            with open(spec["deck"]) as f:
                exec(compile(f.read(), spec["deck"], "exec"), ns)
        from uedge.hdf5 import hdf5_restore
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
    with open(os.path.join(spec["rundir"], "kinetic.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True, default=balance._jdefault)


def analyse(np, bbb, com, spec):
    A = lambda n: np.array(balance._get(bbb, com, n), dtype=float)  # noqa: E731
    has = lambda n: balance._has(bbb, com, n)  # noqa: E731
    S = lambda n: float(np.asarray(balance._get(bbb, com, n)).ravel()[0])  # noqa: E731
    nx, ny = int(com.nx), int(com.ny)
    neq = int(bbb.neq)
    nisp, nusp, ngsp = int(com.nisp), int(com.nusp), int(com.ngsp)
    zi = A("zi")[:nisp]
    mi = A("mi")[:nisp]
    isupgon = int(np.atleast_1d(bbb.isupgon)[0])
    iig = int(bbb.iigsp) - 1 if isupgon == 1 else None
    ixm1 = np.array(bbb.ixm1, dtype=int)
    ixp1 = np.array(bbb.ixp1, dtype=int)
    IX, IY = np.meshgrid(np.arange(nx + 2), np.arange(ny + 2), indexing="ij")
    IYm = np.maximum(IY - 1, 0)
    IYp = np.minimum(IY + 1, ny + 1)
    vol, volv = A("vol"), A("volv")
    gx, gy, gxf, gyf = A("gx"), A("gy"), A("gxf"), A("gyf")
    sx, sy, rrv = A("sx"), A("sy"), A("rrv")
    cutlo = float(com.cutlo)
    qe = float(bbb.qe)
    fluxfacy = float(bbb.fluxfacy)
    isnonog = int(com.isnonog)
    sfscal = np.array(bbb.sfscal[:neq])
    ftol = float(spec.get("ftol", FTOL))

    def ave(a, b):
        return 2 * a * b / (cutlo + a + b)

    bbb.isrscalf = 0

    def evaluate():
        bbb.pandf(-1, -1, neq, 1.0, bbb.yl, bbb.yldot)
        e = dict(yldot=np.array(bbb.yldot[:neq]))
        for a in ("resee", "resei", "reseg", "resmo", "fmix", "fmiy", "fmixy"):
            e[a] = np.array(getattr(bbb, a))
        return e

    base = evaluate()

    # ----- masks: the interior rows whose yldot is the residual (balance.py's rule) -----
    interior = np.zeros((nx + 2, ny + 2), bool)
    interior[1:nx + 1, 1:ny + 1] = True
    iseqalg = np.array(bbb.iseqalg[:neq])

    def mask(res, idx, on, norm):
        idx = np.array(idx, dtype=int)
        m = interior & (np.array(on) == 1) & (idx >= 1) & (idx <= neq)
        ii = np.clip(idx - 1, 0, neq - 1)
        alg = iseqalg[ii]
        exp = np.zeros_like(res)
        got = np.zeros_like(res)
        exp[m] = (1 - alg[m]) * res[m] / norm[m]
        got[m] = base["yldot"][ii[m]]
        same = np.abs(got - exp) <= 1e-7 * (np.abs(got) + np.abs(exp)) + 1e-300
        mm = m & same & (alg == 0)
        tol = np.where(mm, ftol * norm / sfscal[ii], 0.0)   # |res| the convergence test allows in the row
        return mm, tol

    ennorm = float(bbb.ennorm)
    Mte, Tte = mask(base["resee"], bbb.idxte, bbb.isteonxy, vol * ennorm)
    Mti, Tti = mask(base["resei"], bbb.idxti, bbb.istionxy, vol * ennorm)
    Mu, Tu = {}, {}
    for s in range(nusp):
        Mu[s], Tu[s] = mask(base["resmo"][:, :, s], bbb.idxu[:, :, s], bbb.isuponxy[:, :, s],
                            volv * float(bbb.fnorm[s]))
    Mtg = {}
    for k in range(ngsp):
        Mtg[k], _ = mask(base["reseg"][:, :, k], bbb.idxtg[:, :, k], bbb.istgonxy[:, :, k], vol * ennorm)

    # ----- regions -----
    meta = dict(nx=nx, ny=ny, neq=neq, nisp=nisp, nusp=nusp, ngsp=ngsp, zi=zi.tolist(), mi=mi.tolist(), iigsp=iig,
                nxpt=int(com.nxpt), ixlb=balance._l(com.ixlb), ixrb=balance._l(com.ixrb),
                ixpt1=balance._l(com.ixpt1), ixpt2=balance._l(com.ixpt2), iysptrx=int(com.iysptrx),
                iysptrx1=balance._l(com.iysptrx1), iysptrx2=balance._l(com.iysptrx2), isnonog=isnonog)
    v0 = base["yldot"] * sfscal
    meta["fnrm_max"] = float(np.max(np.abs(v0)))
    for k in ("isgpye", "cvgp", "oldseec", "cfjve", "cf2ef", "cf2bf", "cf2dd", "cfyef", "cfybf", "cfydd", "cfrd",
              "cfvycf", "cfvycr", "cfvyavis", "isnewpot", "isybdrywd", "jhswitch", "isphion", "isimpon", "cftiexclg",
              "cfvisx", "cfvisy", "cpgx", "cmfx", "cmfy", "cfupcx", "cfneut", "cfneutsor_mi", "methu", "cfupwsm",
              "fracvgpgp", "isupdrag", "isofric", "cfnetap", "cthe", "ckinfl", "bcei", "bcee", "cmneutdiv",
              "isfixlb", "isfixrb", "isudsym", "cfqydt", "fupe_cur"):
        if has(k):
            v = np.asarray(balance._get(bbb, com, k)).ravel()
            meta[k] = [float(x) for x in v[:4]] if v.size > 1 else float(v[0])
    meta["cfvgpx"] = [float(x) for x in A("cfvgpx")[:nusp]]
    meta["cfvgpy"] = [float(x) for x in A("cfvgpy")[:nusp]]
    part, labels = balance.partition(np, meta, nx, ny)
    regions = balance.region_sets(meta, labels)
    meta["regions"] = {k: sorted(v) for k, v in regions.items()}
    RM = {rn: np.isin(part, [labels.index(x) for x in labs]) for rn, labs in regions.items()}

    def rs(a, M):
        """{region: sum of a over the cells of M in the region}"""
        return {rn: float(np.sum(np.where(M & R, a, 0.0))) for rn, R in RM.items() if np.any(M & R)}

    # ----- toggles -----
    def toggled(settings):
        old = {}
        for n, v in settings.items():
            cur = balance._get(bbb, com, n)
            old[n] = np.copy(cur) if isinstance(cur, np.ndarray) else cur
            balance._set(bbb, com, n, v)
        try:
            return evaluate()
        finally:
            for n in settings:
                balance._set(bbb, com, n, old[n])

    TG = {}
    TG["cvgp"] = toggled({"cvgp": 0.0})
    if iig is not None:
        TG["atom"] = toggled({"cfvgpx[%d]" % iig: 1e-300, "cfvgpy[%d]" % iig: 0.0})
    TG["visc"] = toggled({"cfvisx": 0.0, "cfvisy": 0.0})
    if int(bbb.jhswitch) > 0:
        TG["jh"] = toggled({"jhswitch": 0})
    TG["cpgx"] = toggled({"cpgx": 0.0})
    TG["cmf"] = toggled({"cmfx": 0.0, "cmfy": 0.0})
    TG["cfupcx"] = toggled({"cfupcx": 0.0})
    if has("cvgpg"):
        TG["cvgpg"] = toggled({"cvgpg": 0.0})
    if iig is not None:
        # seik's perpendicular atom-velocity terms (vycc, v2cc), off by default: what they would add at this state
        TG["nidh"] = toggled({"cfnidhgy": 1.0, "cfnidhg2": 1.0})
    again = evaluate()
    meta["reproducible"] = bool(all(np.array_equal(base[k], again[k]) for k in base))

    def dres(key, arr, s=None):
        a, b = base[arr], TG[key][arr]
        if s is not None:
            a, b = a[:, :, s], b[:, :, s]
        return a - b

    # ===== thermal side: arrays (state after the base evaluation) =====
    cvgp = float(bbb.cvgp)
    oldseec = float(bbb.oldseec)
    gpex, gpey = A("gpex"), A("gpey")
    gpix, gpiy = A("gpix"), A("gpiy")
    ne, ni, up, upi, upe = A("ne"), A("ni"), A("up"), A("upi"), A("upe")
    rbf = 0.5 * (A("rbfbt") + A("rbfbt")[ixp1, IY])
    with np.errstate(all="ignore"):
        def xcell(v, g):
            """the code's poloidal face-to-cell product: .5*(v g ave(gx) / gxf on the east and west faces) * vol"""
            return 0.5 * (v * ave(gx, gx[ixp1, IY]) * g / gxf
                          + v[ixm1, IY] * ave(gx, gx[ixm1, IY]) * g[ixm1, IY] / gxf[ixm1, IY]) * vol

        def ycell(v, g):
            return 0.5 * (v * ave(gy, gy[IX, IYp]) * g / gyf
                          + v[IX, IYm] * ave(gy, gy[IX, IYm]) * g[IX, IYm] / gyf[IX, IYm]) * vol

        # -- vex components (calc_elec_velocities) --
        nexf = 0.5 * (ne + ne[ixp1, IY])
        isimpon = int(bbb.isimpon)
        afqp = float(bbb.fupe_cur) if isimpon in (6, 7) else 1.0
        fqp = A("fqp")
        vexc = {}
        ionflow = np.zeros_like(vol)
        for i in range(nisp):
            ionflow = ionflow + upi[:, :, i] * zi[i] * 0.5 * (ni[:, :, i] + ni[ixp1, IY, i])
        if isimpon != 5:
            vexc["par_ion"] = ionflow / nexf * rrv
            vexc["par_current"] = (-afqp * fqp / (rrv * sx * qe)) / nexf * rrv
        else:
            vexc["par_upe_mombal"] = upe * rrv
        vexc["ExB"] = float(bbb.cf2ef) * A("v2ce")[:, :, 0] * rbf
        vexc["gradB"] = float(bbb.cf2bf) * A("ve2cb") * rbf
        vexc["diamagnetic"] = float(bbb.cf2dd) * A("bfacxrozh") * A("ve2cd")[:, :, 0] * rbf
        vexc["vytan"] = -A("vytan")[:, :, 0]
        vex = A("vex")
        # -- vey components --
        ney = 0.5 * (A("ney0") + A("ney1"))
        niy = 0.5 * (A("niy0") + A("niy1"))
        vy = A("vy")
        comps_y = {}

        def addc(k, a):
            comps_y[k] = comps_y.get(k, 0.0) + a

        vycomp_names = []
        for i in range(nisp):
            if zi[i] == 0:
                continue
            w = zi[i] * niy[:, :, i] / ney
            c = dict(
                diamagnetic=float(bbb.cfydd) * A("bfacyrozh") * A("vycp")[:, :, i],
                resistive=float(bbb.cfrd) * A("vyrd")[:, :, i],
                anom_convective=float(A("vcony")[i]) + A("vy_use")[:, :, i] + A("vy_cft")[:, :, i],
                ExB=float(bbb.cfyef) * A("vyce")[:, :, i],
                gradB=float(bbb.cfybf) * A("vycb")[:, :, i],
                vycf=float(bbb.cfvycf) * A("vycf"),
                vycr=float(bbb.cfvycr) * A("vycr"))
            c["anom_diffusive"] = A("vydd")[:, :, i] - c["anom_convective"]
            if i == 0 and float(bbb.cfvyavis) > 0:
                c["vyavis"] = float(bbb.cfvyavis) * A("vyavis")[:, :, 0]
            c["unidentified"] = vy[:, :, i] - sum(c.values())
            for k, a in c.items():
                addc(k, w * a)
            vycomp_names = list(c)
        addc("current", -float(bbb.cfjve) * A("fqy") / (sy * qe) / ney)
        # iy = 0 with isnewpot = 1 and the isybdrywd wall faces are set directly (calc_elec_velocities)
        rows0 = np.zeros_like(vol, bool)
        if int(bbb.isnewpot) == 1:
            rows0[:, 0] = True
            override = dict(gradB=float(bbb.cfybf) * A("veycb"), anom_diffusive=A("vydd")[:, :, 0]
                            - (float(A("vcony")[0]) + A("vy_use")[:, :, 0] + A("vy_cft")[:, :, 0]),
                            anom_convective=float(A("vcony")[0]) + A("vy_use")[:, :, 0] + A("vy_cft")[:, :, 0],
                            ExB=float(bbb.cfyef) * A("vyce")[:, :, 0])
            for k in list(comps_y):
                comps_y[k] = np.where(rows0, override.get(k, 0.0), comps_y[k])
            for k, a in override.items():
                if k not in comps_y:
                    comps_y[k] = np.where(rows0, a, 0.0)
        if int(bbb.isybdrywd) == 1:
            wi, wo = np.array(bbb.matwalli) > 0, np.array(bbb.matwallo) > 0
            W = np.zeros_like(vol, bool)
            W[:, 0] |= wi
            W[:, ny] |= wo
            vd = A("vydd")[:, :, 0]
            cv = float(A("vcony")[0]) + A("vy_use")[:, :, 0] + A("vy_cft")[:, :, 0]
            for k in list(comps_y):
                comps_y[k] = np.where(W, {"anom_convective": cv, "anom_diffusive": vd - cv}.get(k, 0.0),
                                      comps_y[k])
        vey = A("vey")
        # -- face rebuild checks (the velocity arrays themselves; interior faces used by the cells) --
        fx = np.zeros_like(vol, bool)
        fx[0:nx + 1, 1:ny + 1] = True
        fy = np.zeros_like(vol, bool)
        fy[1:nx + 1, 0:ny + 1] = True

        def relmax(a, b, F):
            d = np.where(F, np.abs(a - b), 0.0)
            sc = np.max(np.where(F, np.abs(b), 0.0)) + 1e-300
            return float(np.max(d) / sc)

        checks = dict(vex_rebuild=relmax(sum(vexc.values()), vex, fx), vey_rebuild=relmax(sum(comps_y.values()), vey,
                                                                                            fy))
        if isimpon != 5:
            checks["upe_rebuild"] = relmax((vexc["par_ion"] + vexc["par_current"]), upe * rrv, fx)

        parts = {}   # name -> (equation, per-cell W array)
        # electron poloidal and radial (oldseec = 0 branch)
        for k, v in vexc.items():
            parts["e_pol:" + k] = ("te", (1 - oldseec) * cvgp * xcell(v, gpex))
        for k, v in comps_y.items():
            parts["e_rad:" + k] = ("te", (1 - oldseec) * cvgp * ycell(v, gpey))
        if oldseec != 0:
            t1old = 0.5 * cvgp * (upe * rrv * ave(gx, gx[ixp1, IY]) * gpex / gxf
                                  + upe[ixm1, IY] * rrv[ixm1, IY] * ave(gx, gx[ixm1, IY]) * gpex[ixm1, IY]
                                  / gxf[ixm1, IY])
            fqpv = A("fqp")
            t2old = 1e-20 * 0.25 * (fqpv + fqpv[ixm1, IY]) * (A("ex") + A("ex")[ixm1, IY]) / gx
            parts["e_old:t1old"] = ("te", t1old * vol * oldseec)
            parts["e_oldnocvgp:t2old"] = ("te", -t2old * oldseec)   # not multiplied by cvgp: not in its proof
        # ions
        isgpye = int(bbb.isgpye)
        frac = float(bbb.fracvgpgp)
        cfvgpx, cfvgpy = A("cfvgpx"), A("cfvgpy")
        v2xgp_chk, vygp_chk = 0.0, 0.0
        for i in range(nusp):
            if zi[i] <= 1e-20:
                continue
            t1 = 0.5 * cvgp * (up[:, :, i] * rrv * ave(gx[ixp1, IY], gx) * gpix[:, :, i] / gxf
                               + up[ixm1, IY, i] * rrv[ixm1, IY] * ave(gx, gx[ixm1, IY]) * gpix[ixm1, IY, i]
                               / gxf[ixm1, IY])
            parts["i_par:sp%d" % i] = ("ti", cfvgpx[i] * t1 * vol)
            if isgpye == 0:
                rbx = 0.5 * (A("rbfbt") + A("rbfbt")[ixp1, IY])
                cy = dict(diamagnetic=(float(bbb.cfydd) + float(bbb.cfybf)) * A("bfacyrozh") * A("vycp")[:, :, i],
                          resistive=float(bbb.cfrd) * A("vyrd")[:, :, i],
                          anom_convective=float(A("vcony")[i]) + A("vy_use")[:, :, i] + A("vy_cft")[:, :, i],
                          ExB=float(bbb.cfyef) * A("vyce")[:, :, i],
                          vycf=float(bbb.cfvycf) * A("vycf"), vycr=float(bbb.cfvycr) * A("vycr"))
                cy["anom_diffusive"] = A("vydd")[:, :, i] - cy["anom_convective"]
                cx = dict(diamagnetic=rbx * (float(bbb.cf2dd) + float(bbb.cf2bf)) * A("bfacxrozh")
                          * A("v2cd")[:, :, i],
                          resistive=rbx * float(bbb.cfrd) * A("v2rd")[:, :, i],
                          anom_diffusive=rbx * A("v2dd")[:, :, i],
                          ExB=rbx * float(bbb.cf2ef) * A("v2ce")[:, :, i])
                vygp, v2xgp = A("vygp")[:, :, i], A("v2xgp")[:, :, i]
                vygp_chk = max(vygp_chk, relmax(sum(cy.values()), vygp, fy))
                v2xgp_chk = max(v2xgp_chk, relmax(sum(cx.values()), v2xgp, fx))
                cy["unidentified"] = vygp - sum(cy.values())
                cx["unidentified"] = v2xgp - sum(cx.values())
                for k in set(cy) | set(cx):
                    a_y = cy.get(k, np.zeros_like(vol))
                    a_x = cx.get(k, np.zeros_like(vol))
                    # vygp(ix,iy-1) with iy-1 (not clipped): rows iy >= 1 only are cells
                    t = 0.5 * cvgp * (a_y * gpiy[:, :, i] + a_y[IX, IYm] * gpiy[IX, IYm, i]
                                      + a_x * ave(gx, gx[ixp1, IY]) * gpix[:, :, i] / gxf
                                      + a_x[ixm1, IY] * ave(gx, gx[ixm1, IY]) * gpix[ixm1, IY, i] / gxf[ixm1, IY])
                    parts["i_drift:%s:sp%d" % (k, i)] = ("ti", fluxfacy * cfvgpy[i] * t * vol)
                    parts["e_iondrift:%s:sp%d" % (k, i)] = ("te", -fluxfacy * t * vol)
                if frac != 1.0:
                    meta["warn_fracvgpgp"] = "fracvgpgp != 1: vyiy0 etc. are computed but unused by the code"
            else:
                t1 = -0.5 * (vy[:, :, i] * gpey + vy[IX, IYm, i] * gpey[IX, IYm])
                t2 = t1 if isgpye == 1 else np.zeros_like(vol)
                parts["e_isgpye%d:sp%d (not cvgp)" % (isgpye, i)] = ("te", -fluxfacy * t1 * vol)
                parts["i_isgpye%d:sp%d (not cvgp)" % (isgpye, i)] = ("ti", fluxfacy * cfvgpy[i] * t2 * vol)
        checks["vygp_rebuild"] = vygp_chk
        checks["v2xgp_rebuild"] = v2xgp_chk
        # inertial atoms
        cfx = float(bbb.cftiexclg)
        atom_parts = {}
        if iig is not None and zi[1] < 1e-20:
            if cfvgpx[1] > 0:
                uuxg, vyg = A("uuxg")[:, :, 0], A("vyg")[:, :, 0]
                # uuxg = (fngx + fngxy) / (ng sx): the atoms' whole poloidal velocity; split into the parallel
                # flow's projection up(,,iigsp)*rrv and the rest (perpendicular diffusion)
                upar = up[:, :, iig] * rrv
                for nm_, uu_ in (("a_pol:par", upar), ("a_pol:perp", uuxg - upar)):
                    atom_parts[nm_] = cfx * 0.5 * cfvgpx[1] * (uu_ * gpix[:, :, 1] + uu_[ixm1, IY]
                                                               * gpix[ixm1, IY, 1]) * vol
                atom_parts["a_rad"] = cfx * 0.5 * cfvgpy[1] * (vyg * gpiy[:, :, 1] + vyg[IX, IYm]
                                                               * gpiy[IX, IYm, 1]) * vol
            else:
                t1 = 0.5 * cvgp * (up[:, :, 1] * rrv * ave(gx[ixp1, IY], gx) * gpix[:, :, 1] / gxf
                                   + up[ixm1, IY, 1] * rrv[ixm1, IY] * ave(gx, gx[ixm1, IY]) * gpix[ixm1, IY, 1]
                                   / gxf[ixm1, IY])
                parts["a_old:up2*gpix2 (cvgp)"] = ("ti", cfx * t1 * vol)
        for k, a in atom_parts.items():
            parts[k] = ("ti", a)
        # friction heating (seec), Joule, viscous heating
        frice = A("frice")
        fric = np.zeros_like(vol)
        for i in range(nusp):
            if zi[i] > 1e-20:
                tv = 0.25 * (frice + frice[ixm1, IY]) * (upe + upe[ixm1, IY] - upi[:, :, i] - upi[ixm1, IY, i])
                fric = fric - zi[i] ** 2 * ni[:, :, i] * tv * vol / A("nz2")
        parts["fric"] = ("te", fric)
        if int(bbb.jhswitch) > 0:
            parts["joule"] = ("te", A("wjdote"))
        if isupgon == 1:
            # 1/2 m (du)^2 per ionization, recombination and CX event (resei, calc_plasma_energy_residuals): the
            # thermal counterpart of the kinetic energy the ion-atom momentum exchange removes; not a kind-3 term
            parts["seik (ion-atom relative-flow heating)"] = ("ti", A("seik"))
        # viscous heating rebuilt (calc_plasma_energy_residuals)
        visx, visy = A("visx"), A("visy")
        angfx, isxpty = A("angfx"), np.array(balance._get(bbb, com, "isxpty"))
        cfvcsx, cfvcsy = A("cfvcsx"), A("cfvcsy")
        cfvisx_, cfvisy_ = float(bbb.cfvisx), float(bbb.cfvisy)
        isvhyha, upvhflr = int(bbb.isvhyha), float(bbb.upvhflr)
        ix2y = ixm1[IX, IYp]
        ix3y = ixm1[IX, IYm]
        wvh_chk = 0.0
        for i in range(nusp):
            u = upi[:, :, i]
            th = 0.5 * (angfx[ixm1, IY] + angfx)
            dupdx = gx * (u - u[ixm1, IY])
            wx = cfvcsx[i] * cfvisx_ * np.cos(th) * visx[:, :, i] * dupdx ** 2
            d0 = 0.5 * (u + u[ixm1, IY] - u[IX, IYm] - u[ix3y, IYm]) * gyf[IX, IYm]
            dm = 0.5 * (u[IX, IYp] + u[ix2y, IYp] - u - u[ixm1, IY]) * gyf
            pa = 0.5 * (u[IX, IYp] + u[ix2y, IYp])
            p0 = 0.5 * (u + u[ixm1, IY])
            pm = 0.5 * (u[IX, IYm] + u[ix3y, IYm])
            f0 = 2 * pa * p0 * (pa + p0) / ((pa + p0) ** 2 + upvhflr ** 2)
            fm = 2 * p0 * pm * (p0 + pm) / ((p0 + pm) ** 2 + upvhflr ** 2)
            dh = (f0 - fm) * gy
            dl = 0.25 * ((u[IX, IYp] + u[ix2y, IYp] - u - u[ixm1, IY]) * gyf
                         + (u + u[ixm1, IY] - u[IX, IYm] - u[ix3y, IYm]) * gyf[IX, IYm])
            dupdy = np.where(isxpty == 0, d0, np.where(isxpty == -1, dm,
                                                       np.where((isxpty == 1) & (isvhyha == 1), dh, dl)))
            vc = visy[:, :, i]
            if isupgon == 1 and zi[i] == 0:
                vc = 0.25 * (visy[:, :, i] + visy[ixm1, IY, i] + visy[IX, IYm, i] + visy[ix3y, IYm, i])
            wy = cfvcsy[i] * cfvisy_ * vc * dupdy ** 2 - np.sin(th) * cfvcsy[i] * cfvisy_ * vc * dupdx * dupdy
            c = cfx if (zi[i] == 0 and iig is not None and i == iig) else 1.0
            parts["visc_x:sp%d" % i] = ("ti", c * wx * vol)
            parts["visc_y:sp%d" % i] = ("ti", c * wy * vol)
        # (bbb.wvh holds the last writer's values: the gas-energy routine rewrites the atoms' slot)
        wvh = A("wvh")
        for i in range(nusp):
            if zi[i] > 1e-20:
                c = parts["visc_x:sp%d" % i][1] + parts["visc_y:sp%d" % i][1]
                wvh_chk = max(wvh_chk, relmax(c, wvh[:, :, i] * vol, interior))
        checks["wvh_rebuild_ions"] = wvh_chk

    # ----- proofs: parts vs toggles per region -----
    def mk(eq):
        return Mte if eq == "te" else Mti

    proofs = {}

    def prove(name, eq, keys, tg, arr):
        t = dres(tg, arr)
        M = mk(eq)
        a = sum(parts[k][1] for k in keys if parts[k][0] == eq) if keys else np.zeros_like(vol)
        a = np.where(M, a, 0.0)
        pr = {}
        worst = 0.0
        for rn, R in RM.items():
            if not np.any(M & R):
                continue
            x, y = float(np.sum(a[M & R])), float(np.sum(t[M & R]))
            sc = float(np.sum(np.abs(t[M & R]))) + float(np.sum(np.abs(a[M & R]))) + 1e-300
            rel = abs(x - y) / sc
            worst = max(worst, rel)
            pr[rn] = dict(parts=x, toggle=y, rel=rel)
        proofs[name] = dict(eq=eq, toggle=tg, regions=pr, max_rel=worst,
                            cell_max_rel=float(np.max(np.abs(np.where(M, a - t, 0))) /
                                               (np.max(np.abs(np.where(M, t, 0))) + 1e-300)))

    cv_e = [k for k in parts if k.startswith(("e_pol:", "e_rad:", "e_iondrift:", "e_old:"))]
    cv_i = [k for k in parts if k.startswith(("i_par:", "i_drift:", "a_old:"))]
    prove("cvgp te", "te", cv_e, "cvgp", "resee")
    prove("cvgp ti", "ti", cv_i, "cvgp", "resei")
    if "atom" in TG and atom_parts:
        prove("atom v.grad p ti (cfvgpx(2), cfvgpy(2))", "ti", list(atom_parts), "atom", "resei")
    prove("viscous heating ti (cfvisx, cfvisy)", "ti", [k for k in parts if k.startswith("visc_")], "visc", "resei")
    if "jh" in TG:
        prove("Joule heating te (jhswitch)", "te", ["joule"], "jh", "resee")

    thermal = {k: dict(eq=eq, regions=rs(a, mk(eq))) for k, (eq, a) in parts.items()
               if np.any(np.where(mk(eq), a, 0) != 0)}

    # ----- face split of the poloidal products: each cell takes half of v*grad p from its east and its west face.
    # A face whose momentum row is an equation (u mask) has a force-balance counterpart; a face that is a BC row
    # (plates: up is set by the Bohm condition; cuts, symmetry) has none. -----
    def xsplit(v, g, coef, Fm):
        with np.errstate(all="ignore"):
            ce = 0.5 * v * ave(gx, gx[ixp1, IY]) * g / gxf * vol
            cw = 0.5 * v[ixm1, IY] * ave(gx, gx[ixm1, IY]) * g[ixm1, IY] / gxf[ixm1, IY] * vol
        ce, cw = np.nan_to_num(ce), np.nan_to_num(cw)
        inside = coef * (ce * Fm + cw * Fm[ixm1, IY])
        return inside, coef * (ce + cw) - inside

    facesplit = {}
    if 0 in Mu and zi[0] > 1e-20:
        Fm0 = Mu[0]
        for k in ("par_ion", "par_current", "par_upe_mombal"):
            if k in vexc:
                a, b = xsplit(vexc[k], gpex, (1 - oldseec) * cvgp, Fm0)
                facesplit["e_pol:" + k] = dict(eq="te", momentum_faces=rs(a, Mte), bc_faces=rs(b, Mte))
        for i in range(nusp):
            if zi[i] > 1e-20 and i in Mu:
                a, b = xsplit(up[:, :, i] * rrv, gpix[:, :, i], cfvgpx[i] * cvgp, Mu[i])
                # the weight test: the thermal term gives the face east of cell ix the weight
                # wth = .5 ave(gx)/gxf (vol(ix) + vol(ixp1)) (cells that are ti rows), the force sx/gxf; on the
                # momentum faces, thermal + force work = sum up rrv gpix (wth - sx/gxf) exactly when the face's two
                # cells are ti rows (assigned to cell ix's region here)
                with np.errstate(all="ignore"):
                    wth = 0.5 * ave(gx, gx[ixp1, IY]) / gxf * (vol * Mti + vol[ixp1, IY] * Mti[ixp1, IY])
                    wk = sx / gxf
                    md = np.nan_to_num(cfvgpx[i] * cvgp * up[:, :, i] * rrv * gpix[:, :, i] * (wth - wk))
                    both = Mu[i] & Mti & Mti[ixp1, IY]
                    rat = np.where(both, wth / wk, np.nan)
                facesplit["i_par:sp%d" % i] = dict(
                    eq="ti", momentum_faces=rs(a, Mti), bc_faces=rs(b, Mti),
                    weight_difference=rs(md, both),
                    weight_ratio_pct=[float(np.nanpercentile(rat, q)) for q in (0, 5, 50, 95, 100)]
                    if np.any(both) else None)
    if "a_pol:par" in atom_parts and iig in Mu:
        uuxg = up[:, :, iig] * rrv
        ce = 0.5 * uuxg * gpix[:, :, 1] * vol
        cw = 0.5 * uuxg[ixm1, IY] * gpix[ixm1, IY, 1] * vol
        c = cfx * cfvgpx[1]
        a = c * (ce * Mu[iig] + cw * Mu[iig][ixm1, IY])
        facesplit["a_pol:par"] = dict(eq="ti", momentum_faces=rs(a, Mti), bc_faces=rs(c * (ce + cw) - a, Mti))

    # other kind-3 toggles reported without split
    extra = {}
    if "cvgpg" in TG:
        for k in range(ngsp):
            d = dres("cvgpg", "reseg")[:, :, k]
            if np.any(np.where(Mtg[k], d, 0) != 0):
                extra["gas v.grad pg (cvgpg), tg%d" % k] = rs(d, Mtg[k])

    if "nidh" in TG:
        d = -dres("nidh", "resei")
        extra["seik perpendicular terms if cfnidhgy = cfnidhg2 = 1 (now %g, %g), ti" % (
            float(bbb.cfnidhgy), float(bbb.cfnidhg2))] = rs(d, Mti)

    # core power input and tolerance budgets
    feey, feiy = A("feey"), A("feiy")
    cb = np.zeros_like(vol, bool)
    cb[:, 0] = (part[:, 0] == labels.index("core_bdry")) if "core_bdry" in labels else False
    pcore = float(np.sum(np.where(cb, fluxfacy * (feey + feiy), 0.0)))
    meta["p_core_W"] = pcore
    budgets = dict(te=rs(Tte, Mte), ti=rs(Tti, Mti))
    resid = dict(te=rs(base["resee"], Mte), ti=rs(base["resei"], Mti))

    # ===== kinetic side =====
    kin = {}
    ex = A("ex")
    for s in range(nusp):
        if not np.any(Mu[s]):
            continue
        M = Mu[s]
        us = up[:, :, s]
        res = base["resmo"][:, :, s]
        F = {}
        F["pressure (cpgx)"] = dres("cpgx", "resmo", s)
        cmf = dres("cmf", "resmo", s)
        F["convection (cmfx, cmfy)"] = cmf

        def div(ev):
            FX, FY, FXY = ev["fmix"][:, :, s], ev["fmiy"][:, :, s], ev["fmixy"][:, :, s]
            c = 1.0 if zi[s] > 1e-20 else float(bbb.cfneutdiv) * float(bbb.cfneutdiv_fmg)
            east = FX[ixp1, IY] - isnonog * FXY[ixp1, IY]
            west = -(FX - isnonog * FXY)
            return c * (east + west) + c * fluxfacy * (FY - FY[IX, IYm])

        F["viscous flux divergence"] = -div(TG["cmf"])
        F["CX (cfupcx)"] = dres("cfupcx", "resmo", s)
        # ionization and recombination exchange (calc_plasma_momentum_residuals), isupgon = 1
        if iig is not None:
            nm = A("nm")
            nuiz, nurc = A("nuiz")[:, :, 0], A("nurc")[:, :, 0]
            ip = ixp1
            iz = 0.25 * volv * (nuiz + nuiz[ip, IY]) * (nm[:, :, iig] + nm[ip, IY, iig]) * up[:, :, iig]
            rc = 0.25 * volv * (nurc + nurc[ip, IY]) * (nm[:, :, 0] + nm[ip, IY, 0]) * up[:, :, 0]
            fac = float(bbb.cfneut) * float(bbb.cfneutsor_mi)
            if s == 0:
                F["ionization (atom momentum gained)"] = fac * iz
                F["recombination (ion momentum lost)"] = -fac * rc
            elif s == iig:
                F["ionization (atom momentum gained)"] = -iz
                F["recombination (ion momentum lost)"] = rc
        F["other (rest of resmo)"] = res - sum(F.values())
        # split of the pressure force (smoc, calc_srcmod)
        Fp = {}
        cpgx = float(bbb.cpgx)
        if zi[s] > 1e-20:
            single = (nusp - isupgon == 1)
            if single and s == 0:
                Fp["electron pressure"] = -cpgx * gpex * rrv * sx / gxf
                pi_ = np.zeros_like(vol)
                for i in range(nusp):
                    if zi[i] > 1e-20:
                        pi_ = pi_ + cpgx * (-float(A("cpiup")[i]) * (gpix[:, :, i] * rrv
                                                                     - A("pondomfpari_use")[:, :, i]) * sx / gxf)
                Fp["ion pressure"] = pi_
            elif not single:
                Fp["ion pressure"] = cpgx * (-float(A("cpiup")[s]) * (gpix[:, :, s] * rrv
                                                                      - A("pondomfpari_use")[:, :, s]) * sx / gxf)
                Fp["E field"] = cpgx * qe * zi[s] * 0.5 * (ni[:, :, s] + ni[ixp1, IY, s]) * ex * rrv * sx / gxf
                Fp["friction frici"] = cpgx * A("frici")[:, :, s] * sx / gxf
        else:
            tg1 = A("tg")[:, :, 0]
            tiv = A("ti")
            Fp["atom pressure"] = -sx * rrv * cpgx * (cfx * (ni[ixp1, IY, s] * tiv[ixp1, IY] - ni[:, :, s] * tiv)
                                                      + (1 - cfx) * (ni[ixp1, IY, s] * tg1[ixp1, IY]
                                                                     - ni[:, :, s] * tg1))
        W = {k: rs(us * a, M) for k, a in F.items()}
        # summation by parts of the viscous work: sum_R u (-div F) = sum over faces inside R of F (u_+ - u_-)
        # (discrete dissipation, <= 0 for F = -eta du) + the faces on R's boundary (viscous energy flux, u F)
        ev = TG["cmf"]
        cdiv = 1.0 if zi[s] > 1e-20 else float(bbb.cfneutdiv) * float(bbb.cfneutdiv_fmg)
        FXw = cdiv * (ev["fmix"][:, :, s] - isnonog * ev["fmixy"][:, :, s])
        FYv = cdiv * fluxfacy * ev["fmiy"][:, :, s]
        cw = FXw * us                    # west face of cell ix (the face at centre ix)
        ce = -FXw[ixp1, IY] * us         # east face (at centre ixp1)
        cs = FYv[IX, IYm] * us           # south face
        cn = -FYv * us                   # north face
        vd, vb, vdx = {}, {}, {}
        for rn, R in RM.items():
            MR = M & R
            if not np.any(MR):
                continue
            inw = MR[ixm1, IY]
            ine = MR[ixp1, IY]
            ins = MR[IX, IYm]
            inn = MR[IX, IYp]
            tot_in = np.where(inw, cw, 0) + np.where(ine, ce, 0) + np.where(ins, cs, 0) + np.where(inn, cn, 0)
            tot_b = np.where(~inw, cw, 0) + np.where(~ine, ce, 0) + np.where(~ins, cs, 0) + np.where(~inn, cn, 0)
            vd[rn] = float(np.sum(tot_in[MR]))
            vb[rn] = float(np.sum(tot_b[MR]))
            vdx[rn] = float(np.sum((np.where(inw, cw, 0) + np.where(ine, ce, 0))[MR]))
        W["  viscous work: inside faces (dissipation)"] = vd
        W["  viscous work: region-boundary faces"] = vb
        W["  viscous work: inside faces, poloidal only"] = vdx
        Wp = {k: rs(us * a, M) for k, a in Fp.items()}
        pp = {}
        if Fp:
            t = F["pressure (cpgx)"]
            a = sum(Fp.values())
            for rn, R in RM.items():
                if np.any(M & R):
                    x, y = float(np.sum((us * a)[M & R])), float(np.sum((us * t)[M & R]))
                    sc = float(np.sum(np.abs((us * t)[M & R]))) + 1e-300
                    pp[rn] = dict(parts=x, toggle=y, rel=abs(x - y) / sc)
            proofs["pressure force work, species %d (cpgx)" % s] = dict(
                eq="u%d" % s, toggle="cpgx", regions=pp, max_rel=max(v["rel"] for v in pp.values()))
        Wres = rs(us * res, M)
        Wbud = rs(np.abs(us) * Tu[s], M)
        # kinetic-energy flux 1/2 m u^2 Gamma out of the domain
        m = mi[s]
        fnix, fniy = A("fnix")[:, :, s], A("fniy")[:, :, s]
        ke = {}
        for jx in range(meta["nxpt"]):
            lb, rb = meta["ixlb"][jx], meta["ixrb"][jx]
            ys = slice(1, ny + 1)
            ke["plate_l%d" % jx] = float(np.sum(-0.5 * m * up[lb, ys, s] ** 2 * fnix[lb, ys]))
            ke["plate_r%d" % jx] = float(np.sum(0.5 * m * up[rb, ys, s] ** 2 * fnix[rb, ys]))
        uc = 0.5 * (us + us[ixm1, IY])
        for nm_, iyc, iyf, sg in (("core_bdry", 1, 0, -1.0), ("pfr_bdry", 1, 0, -1.0), ("wall", ny, ny, 1.0)):
            if nm_ not in labels:
                continue
            sel = part[:, iyf if nm_ == "wall" else 0] == labels.index(nm_) if nm_ != "wall" else \
                part[:, ny + 1] == labels.index("wall")
            ke[nm_] = float(np.sum(np.where(sel, sg * 0.5 * m * uc[:, iyc] ** 2 * fluxfacy * fniy[:, iyf], 0.0)))
        kin["u%d" % s] = dict(zi=float(zi[s]), mass=float(m), work=W, pressure_split=Wp, work_resmo=Wres,
                              work_budget=Wbud, ke_flux_out=ke, cells=int(np.sum(M)))

    # ===== electron identity =====
    eid = {}
    M = Mte
    with np.errstate(all="ignore"):
        JE = fqp * ex / gxf                        # J||.E|| on the poloidal face east of the cell (W)
        ohm = (-gpex * rrv - qe * nexf * ex * rrv + frice)   # 0 = -grad|| pe - e n E|| + R (per m^3)
        ohm_w_e = upe * ohm * sx / gxf
        ohm_w_i = up[:, :, 0] * ohm * sx / gxf
        gpe_scale = np.abs(gpex * rrv) * np.abs(upe) * sx / gxf
    F0 = np.zeros_like(vol, bool)
    F0[0:nx + 1, 1:ny + 1] = True
    Mface = Mu[0] if 0 in Mu else F0 & interior
    eid["e_par_vgradp (e_pol:par_ion + par_current)"] = rs(
        parts.get("e_pol:par_ion", ("te", 0))[1] + parts.get("e_pol:par_current", ("te", 0))[1], M)
    eid["e_par_vgradp: par_current only (-(j/en).grad pe)"] = rs(parts.get("e_pol:par_current", ("te", 0))[1], M)
    eid["friction heating"] = rs(fric, M)
    if "joule" in parts:
        eid["Joule wjdote"] = rs(parts["joule"][1], M)
    eid["J||.E|| (fqp*ex/gxf, faces of momentum cells)"] = rs(np.nan_to_num(JE), Mface)
    eid["Ohm residual work, upe (faces)"] = rs(np.nan_to_num(ohm_w_e), Mface)
    eid["Ohm residual work, up ion (faces)"] = rs(np.nan_to_num(ohm_w_i), Mface)
    eid["scale |upe grad|| pe| (faces)"] = rs(np.nan_to_num(gpe_scale), Mface)
    if "u0" in kin and "electron pressure" in kin["u0"]["pressure_split"]:
        eid["ion work against the electron pressure force"] = kin["u0"]["pressure_split"]["electron pressure"]
    # face forms (the momentum cell's volume sx/gxf): P + Fr = EJe + R_e.u_i - upe*ohm*V exactly (algebra), so
    # with Ohm's law satisfied the electron's friction work is R_e.u_i = -R_i.u_i
    with np.errstate(all="ignore"):
        Vf = sx / gxf
        u0 = up[:, :, 0]
        ff = dict(P=upe * gpex * rrv * Vf, Fr=-frice * (upe - u0) * Vf, EJe=-qe * nexf * ex * rrv * upe * Vf,
                  Re_ui=frice * u0 * Vf, Kpe=-u0 * gpex * rrv * Vf, JE=qe * nexf * (u0 - upe) * ex * rrv * Vf)
    names = dict(P="face: upe grad|| pe", Fr="face: -R_e.(upe - u_i)", EJe="face: -e n E||.upe",
                 Re_ui="face: R_e.u_i (= -R_i.u_i)", Kpe="face: ion work against grad pe, -u_i grad|| pe",
                 JE="face: J||.E|| = e n (u_i - upe) E||")
    for k, a in ff.items():
        eid[names[k]] = rs(np.nan_to_num(a), Mface)
    eid["face: P + Fr + Kpe - JE (= -(upe - u_i)*ohm*V)"] = rs(
        np.nan_to_num(ff["P"] + ff["Fr"] + ff["Kpe"] - ff["JE"]), Mface)
    # where Ohm's law is not met: frice (calc_friction) carries the thermal force with flxlimf and the simple face
    # average of ne; fqp (calc_currents, isfqpave = 0) the unlimited thermal force and the gx-weighted average:
    # ohm = qe (nbar_fqp - nexf) rrv ex + cthe rrv gtex (nbar_fqp - flxlimf nexf) where fqp has its formula
    with np.errstate(all="ignore"):
        te_ = A("te")
        gtex = A("gtex")
        ev = float(bbb.ev)
        ltmax = np.minimum(np.abs(te_ / (rrv * gtex + cutlo)), A("lcone"))
        lmfpe = 2e16 * (te_ / ev) ** 2 / ne
        fl = float(bbb.flalftf)
        flxlimf = fl * ltmax / (fl * ltmax + lmfpe)
        if int(bbb.isfqpave) == 0:
            nbq = (ne[ixp1, IY] * gx[ixp1, IY] + ne * gx) / (gx + gx[ixp1, IY])
        else:
            nbq = nexf
        cthe = float(bbb.cthe)
        o_n = qe * (nbq - nexf) * rrv * ex
        o_t = cthe * rrv * gtex * (nbq - flxlimf * nexf)
    eid["Ohm residual work, upe: density-average part"] = rs(np.nan_to_num(upe * o_n * Vf), Mface)
    eid["Ohm residual work, upe: thermal-force part (flxlimf, averages)"] = rs(np.nan_to_num(upe * o_t * Vf), Mface)
    eid["Ohm residual work, upe: thermal-force part, (1 - flxlimf) only"] = rs(
        np.nan_to_num(upe * cthe * rrv * gtex * (1 - flxlimf) * nexf * Vf), Mface)

    # ===== the PR-114..118 form of seec/seic (llnl/UEDGE v8 line, oderhs.m seecnew/seicnew; not in this code):
    # +-qe phi psor(,,1); -+ zi^2 ni/nz2 0.25(frici(ix)+frici(ix1))(upi(ix)+upi(ix1)) vol (seic -, seec +);
    # the inertial-atom v.grad p (all iy here: iyseicgmin not known for these decks); phi energy convection in
    # floxe/floye (-cfvphite .5 qe phiface/teface (ne+ne) vex sx, times te upwinded) and floxi/floyi
    # (+cfvphiti qe zi phiface/tiface fnix, times ti upwinded), cfvphite = cfvphiti = 1, only with
    # isphion + isphiofft = 1. The upwinding here uses the sign of the phi part alone (fd2tra upwinds on the
    # whole flo); y faces use simple averages (no non-orthogonal stencil): the flux terms are approximate.
    pr = {}
    phion = int(bbb.isphion) + int(bbb.isphiofft) == 1
    phi = A("phi")
    te, ti = A("te"), A("ti")
    if phion:
        t = qe * phi * A("psor")[:, :, 0]
        pr["phi*psor (seic +, seec -)"] = dict(te=rs(-t, Mte), ti=rs(t, Mti))
    frici = A("frici")
    tvs = np.zeros_like(vol)
    for i in range(nusp):
        tv = 0.25 * (frici[:, :, i] + frici[ixm1, IY, i]) * (upi[:, :, i] + upi[ixm1, IY, i])
        tvs = tvs + zi[i] ** 2 * ni[:, :, i] * tv * vol / A("nz2")
    pr["friction work R_i.u_i (seic -, seec +; PR sign)"] = dict(te=rs(tvs, Mte), ti=rs(-tvs, Mti))
    if atom_parts:
        pr["inertial-atom v.grad p (unchanged, all iy)"] = dict(ti=rs(sum(atom_parts.values()), Mti))
    if phion:
        def upw(f, p1, p2):
            return np.maximum(f, 0) * p1 + np.minimum(f, 0) * p2

        with np.errstate(all="ignore"):
            phx = 0.5 * (phi + phi[ixp1, IY])
            tex = 0.5 * (te + te[ixp1, IY])
            tix = 0.5 * (ti + ti[ixp1, IY])
            phy = 0.5 * (phi + phi[IX, IYp])
            tey = 0.5 * (te + te[IX, IYp])
            tiy = 0.5 * (ti + ti[IX, IYp])
            Fex = np.nan_to_num(upw(-0.5 * qe * phx / tex * (ne + ne[ixp1, IY]) * vex * sx, te, te[ixp1, IY]))
            Fey = np.nan_to_num(upw(-0.5 * qe * phy / tey * (ne + ne[IX, IYp]) * vey * sy, te, te[IX, IYp]))
            Fix = np.zeros_like(vol)
            Fiy = np.zeros_like(vol)
            fnixa, fniya = A("fnix"), A("fniy")
            for i in range(nisp):
                if zi[i] > 1e-20:
                    Fix = Fix + np.nan_to_num(upw(qe * zi[i] * phx / tix * fnixa[:, :, i], ti, ti[ixp1, IY]))
                    Fiy = Fiy + np.nan_to_num(upw(qe * zi[i] * phy / tiy * fniya[:, :, i], ti, ti[IX, IYp]))
        Fey[:, ny + 1] = 0.0
        Fiy[:, ny + 1] = 0.0

        def mdiv(FX, FY):
            return -(FX - FX[ixm1, IY] + fluxfacy * (FY - FY[IX, IYm]))

        pr["phi energy convection, -div (approx.)"] = dict(te=rs(mdiv(Fex, Fey), Mte), ti=rs(mdiv(Fix, Fiy), Mti))
        # the same as central products e phi Gamma (no upwinding, no T ratio): Gamma_e = ne vex sx
        Fex2 = np.nan_to_num(-qe * phx * 0.5 * (ne + ne[ixp1, IY]) * vex * sx)
        Fey2 = np.nan_to_num(-qe * phy * 0.5 * (ne + ne[IX, IYp]) * vey * sy)
        Fix2 = np.zeros_like(vol)
        Fiy2 = np.zeros_like(vol)
        for i in range(nisp):
            if zi[i] > 1e-20:
                Fix2 = Fix2 + qe * zi[i] * phx * fnixa[:, :, i]
                Fiy2 = Fiy2 + qe * zi[i] * phy * fniya[:, :, i]
        Fey2[:, ny + 1] = 0.0
        Fiy2[:, ny + 1] = 0.0
        pr["phi energy convection, -div (central e phi Gamma)"] = dict(te=rs(mdiv(Fex2, Fey2), Mte),
                                                                      ti=rs(mdiv(Fix2, Fiy2), Mti))
    return dict(meta=meta, checks=checks, proofs=proofs, thermal=thermal, extra=extra, kinetic=kin,
                electron_identity=eid, budgets=budgets, resid=resid, facesplit=facesplit, pr114=pr)


# ==============================================================================================================
# parent
# ==============================================================================================================

def _spawn(python, rundir, spec):
    sp = os.path.join(rundir, "spec.json")
    with open(sp, "w") as f:
        json.dump(spec, f, indent=1)
    env = dict(os.environ)
    env["HOME"] = rundir
    env["OMP_NUM_THREADS"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("PYTHONPATH", None)
    with open(os.path.join(rundir, "run.log"), "w") as lf:
        return subprocess.Popen([python, "-I", os.path.abspath(__file__), "child", sp], cwd=rundir, env=env,
                                stdout=lf, stderr=subprocess.STDOUT)


def run_case(python, case, state, out, label):
    import reconverge
    rundir = os.path.join(out, case["name"])
    if os.path.exists(rundir):
        shutil.rmtree(rundir)
    reconverge._link_case(case, rundir)
    spec = dict(rundir=rundir, deck=os.path.join(rundir, case["deck"]), state=os.path.abspath(state),
                case=case["name"], label=label, ftol=FTOL)
    return _spawn(python, rundir, spec), rundir


def run_uetools(python, out, name, src, state, boot, yaml, label):
    rundir = os.path.join(out, name)
    if os.path.exists(rundir):
        shutil.rmtree(rundir)
    shutil.copytree(src, rundir, symlinks=True)
    spec = dict(rundir=rundir, mode="uetools", boot=os.path.abspath(boot), yaml=yaml, state=os.path.abspath(state),
                case=name, label=label, ftol=FTOL)
    return _spawn(python, rundir, spec), rundir


def _f(x):
    return "" if x is None else "{:.3e}".format(x)


def case_md(b):
    L = ["## %s" % b["case"], ""]
    if b.get("error"):
        return L + ["ERROR: " + b["error"], ""]
    m = b["meta"]
    pc = m["p_core_W"]
    L.append("Core power input (feey + feiy through the core boundary) %.4g W; fnrm max %.2e; reproducible %s; "
             "isgpye %s, jhswitch %s, isphion %s, isnewpot %s, cftiexclg %s, methu %s, cfupwsm %s"
             % (pc, m["fnrm_max"], m["reproducible"], m.get("isgpye"), m.get("jhswitch"), m.get("isphion"),
                m.get("isnewpot"), m.get("cftiexclg"), m.get("methu"), m.get("cfupwsm")))
    L.append("")
    L.append("Velocity rebuilds (max |rebuild - array| / max |array| over the faces used): " +
             ", ".join("%s %.1e" % (k, v) for k, v in sorted(b["checks"].items())))
    L += ["", "### Proofs (parts vs toggle)", "", "| term | eq | max rel over regions | whole: parts | toggle |",
          "|---|---|---|---|---|"]
    for n, p in b["proofs"].items():
        w = p["regions"].get("whole", {})
        L.append("| %s | %s | %.1e | %s | %s |" % (n, p["eq"], p["max_rel"], _f(w.get("parts")), _f(w.get("toggle"))))
    regs = [r for r in REGS_MD if any(r in t["regions"] for t in b["thermal"].values())]
    L += ["", "### Thermal-side parts (W)", "", "| part | eq | " + " | ".join(regs) + " | % of P_core (whole) |",
          "|---|---|" + "---|" * len(regs) + "---|"]
    for n, t in sorted(b["thermal"].items()):
        L.append("| %s | %s | %s | %.2f |" % (n, t["eq"], " | ".join(_f(t["regions"].get(r)) for r in regs),
                                              100 * t["regions"].get("whole", 0) / pc if pc else float("nan")))
    for n, r in b["extra"].items():
        L.append("| %s | (extra) | %s | |" % (n, " | ".join(_f(r.get(x)) for x in regs)))
    L += ["", "### Kinetic side: work u * F per momentum species (W)", ""]
    for s, k in b["kinetic"].items():
        L += ["%s (zi %g): sum u*resmo whole %s (budget %s); KE flux out: %s" % (
            s, k["zi"], _f(k["work_resmo"].get("whole")), _f(k["work_budget"].get("whole")),
            ", ".join("%s %s" % (a, _f(v)) for a, v in k["ke_flux_out"].items())), "",
              "| force | " + " | ".join(regs) + " |", "|---|" + "---|" * len(regs)]
        for n, w in list(k["work"].items()) + [("  pressure: " + a, v) for a, v in k["pressure_split"].items()]:
            L.append("| %s | %s |" % (n, " | ".join(_f(w.get(r)) for r in regs)))
        L.append("")
    L += match_md(b, regs)
    L += ["### Poloidal products by face: momentum-equation faces vs BC faces (W)", "",
          "| part | " + " | ".join("%s mom / bc" % r for r in regs) + " |", "|---|" + "---|" * len(regs)]
    for n, t in b.get("facesplit", {}).items():
        L.append("| %s | %s |" % (n, " | ".join("%s / %s" % (_f(t["momentum_faces"].get(r)), _f(t["bc_faces"].get(r)))
                                                 for r in regs)))
    for n, t in b.get("facesplit", {}).items():
        if "weight_difference" in t and t.get("weight_ratio_pct"):
            sp = "u" + n.split("sp")[-1]
            kp = b["kinetic"].get(sp, {}).get("pressure_split", {}).get("ion pressure", {})
            L.append("")
            L.append("%s weight test: momentum-face thermal + ion pressure work vs sum up rrv gpix (wth - sx/gxf): %s; "
                     "wth/(sx/gxf) percentiles 0/5/50/95/100: %s" % (
                         n, ", ".join("%s %s vs %s" % (r, _f(t["momentum_faces"].get(r, 0) + kp.get(r, 0)),
                                                       _f(t["weight_difference"].get(r))) for r in regs),
                         " ".join("%.2f" % x for x in t["weight_ratio_pct"])))
    L += ["", "### Electron identity (W)", "", "| term | " + " | ".join(regs) + " |", "|---|" + "---|" * len(regs)]
    for n, w in b["electron_identity"].items():
        L.append("| %s | %s |" % (n, " | ".join(_f(w.get(r)) for r in regs)))
    L.append("")
    old, new = old_new(b)
    L += ["### Old form (this code) vs the PR-114..118 form (W)", "",
          "| term | eq | " + " | ".join(regs) + " |", "|---|---|" + "---|" * len(regs)]
    for n, t in b.get("pr114", {}).items():
        for eq in ("te", "ti"):
            if eq in t:
                L.append("| %s | %s | %s |" % (n, eq, " | ".join(_f(t[eq].get(r)) for r in regs)))
    for lab, d in (("old form net (all kind-3 parts)", old), ("PR form net (PR terms + viscous + Joule)", new)):
        for eq in ("te", "ti", "e+i"):
            L.append("| **%s** | %s | %s |" % (lab, eq, " | ".join(_f(d[eq].get(r)) for r in regs)))
    L.append("")
    return L


def match(b):
    """[(row, thermal {region: W}, counterpart {region: W} or None, note)]: each thermal part next to the kinetic
    work that is its counterpart in the continuous total-energy identity (remainder = thermal + counterpart)"""
    th, kin = b["thermal"], b["kinetic"]

    def tsum(pred):
        out = {}
        for n, t in th.items():
            if pred(n):
                for r, v in t["regions"].items():
                    out[r] = out.get(r, 0.0) + v
        return out

    cfx = float(b["meta"].get("cftiexclg", 1.0))

    def ksum(pred_species, key, split=False, atomw=1.0):
        """sum of kinetic work; the atoms' share weighted by atomw (cftiexclg: the part of the atom energy that the
        ti equation carries; the rest is in the atom tg equation)"""
        out = {}
        for s, k in kin.items():
            if not pred_species(k):
                continue
            w_ = atomw if k["zi"] <= 1e-20 else 1.0
            src = k["pressure_split"] if split else k["work"]
            for kk, w in src.items():
                if key(kk):
                    for r, v in w.items():
                        out[r] = out.get(r, 0.0) + w_ * v
        return out

    ion = lambda k: k["zi"] > 1e-20  # noqa: E731
    atom = lambda k: k["zi"] <= 1e-20  # noqa: E731
    anysp = lambda k: True  # noqa: E731
    rows = []
    rows.append(("ion parallel up.grad pi", tsum(lambda n: n.startswith("i_par:")),
                 ksum(ion, lambda kk: kk == "ion pressure", True), "ion pressure-force work"))
    je = b["electron_identity"].get("face: J||.E|| = e n (u_i - upe) E||", {})
    ke = ksum(ion, lambda kk: kk == "electron pressure", True)
    cp = {r: ke.get(r, 0.0) - je.get(r, 0.0) for r in set(ke) | set(je)}
    rows.append(("electron parallel upe.grad pe + friction heating", tsum(
        lambda n: n.startswith("e_pol:par") or n == "fric"), cp,
                 "ion work against grad pe, minus J||.E|| (EM exchange)"))
    if any(n == "joule" for n in th):
        rows.append(("Joule heating wjdote (jhswitch)", tsum(lambda n: n == "joule"), None, "none (J.E already above)"))
    rows.append(("electron poloidal drifts (ExB, grad-B, diamagnetic, vytan)",
                 tsum(lambda n: n.startswith("e_pol:") and not n.startswith("e_pol:par")), None, "none"))
    for comp, lab in (("anom_diffusive", "anomalous diffusive"), ("anom_convective", "anomalous convective"),
                      ("current", "radial current (cfjve)")):
        rows.append(("electron radial vey.grad pe: " + lab, tsum(lambda n, c=comp: n == "e_rad:" + c), None, "none"))
    rows.append(("electron radial vey.grad pe: drifts and rest",
                 tsum(lambda n: n.startswith("e_rad:") and n.split(":")[1] not in
                      ("anom_diffusive", "anom_convective", "current")), None, "none"))
    rows.append(("ion drift v.grad pi (isgpye 0): seic + and seec - together",
                 tsum(lambda n: n.startswith(("i_drift:", "e_iondrift:"))), None, "exchange e<->i"))
    rows.append(("atom poloidal, parallel flow (up rrv).grad pa", tsum(lambda n: n == "a_pol:par"),
                 ksum(atom, lambda kk: kk == "atom pressure", True, cfx), "cftiexclg x atom pressure-force work"))
    rows.append(("atom poloidal, perpendicular (uuxg - up rrv).grad pa", tsum(lambda n: n == "a_pol:perp"), None,
                 "none"))
    rows.append(("atom radial vyg.grad pa", tsum(lambda n: n == "a_rad"), None, "none"))
    gk = [n for n in b["extra"] if n.startswith("gas v.grad pg (cvgpg), tg0")]
    if gk and cfx < 1:
        # the atom energy's (1 - cftiexclg) share sits in the tg0 equation (weight 1 - cftiexclg in the total)
        rows.append(("atom v.grad pg in tg0 (cvgpg; poloidal + radial), x (1 - cftiexclg)",
                     {r: (1 - cfx) * v for r, v in b["extra"][gk[0]].items()},
                     ksum(atom, lambda kk: kk == "atom pressure", True, 1 - cfx),
                     "(1 - cftiexclg) x atom pressure-force work"))
    rows.append(("viscous heating wvh", tsum(lambda n: n.startswith("visc_")),
                 ksum(anysp, lambda kk: kk == "  viscous work: inside faces (dissipation)", False, cfx),
                 "viscous dissipation (inside faces; atoms x cftiexclg)"))
    rows.append(("seik: relative-flow heating (iz, rc, CX)", tsum(lambda n: n.startswith("seik")),
                 ksum(anysp, lambda kk: kk.startswith(("CX", "ionization", "recombination"))),
                 "ion-atom momentum-exchange work"))
    return rows


def match_md(b, regs):
    pc = b["meta"]["p_core_W"]
    L = ["### Matching: thermal part, kinetic counterpart, remainder (W; %% of P_core = %.4g W)" % pc, "",
         "| thermal part | counterpart | " + " | ".join("%s: thermal / counterpart / remainder" % r for r in regs)
         + " | whole remainder % |", "|---|---|" + "---|" * len(regs) + "---|"]
    tot = {}
    for row, t, k, note in match(b):
        cells = []
        for r in regs:
            tv = t.get(r, 0.0)
            kv = k.get(r, 0.0) if k is not None else 0.0
            cells.append("%s / %s / %s" % (_f(tv), _f(kv) if k is not None else "-", _f(tv + kv)))
            tot[r] = tot.get(r, 0.0) + tv + kv
        rem = t.get("whole", 0.0) + (k.get("whole", 0.0) if k is not None else 0.0)
        L.append("| %s | %s | %s | %.2f |" % (row, note, " | ".join(cells), 100 * rem / pc if pc else 0))
    L.append("| **sum of remainders** | | %s | %.2f |" % (" | ".join("%s" % _f(tot.get(r)) for r in regs),
                                                       100 * tot.get("whole", 0) / pc if pc else 0))
    conv, ke, vb = {}, {}, {}
    for s, k in b["kinetic"].items():
        for r, v in k["work"].get("  viscous work: region-boundary faces", {}).items():
            vb[r] = vb.get(r, 0.0) + v
        for r, v in k["work"].get("convection (cmfx, cmfy)", {}).items():
            conv[r] = conv.get(r, 0.0) + v
        for a, v in k["ke_flux_out"].items():
            ke[a] = ke.get(a, 0.0) + v
    L += ["", "Kinetic channels with no thermal term: convection work (all species) %s; viscous work at the region "
          "boundary (all species) %s; KE flux 1/2 m u^2 Gamma out (all species): %s" % (
              ", ".join("%s %s" % (r, _f(conv.get(r))) for r in regs),
              ", ".join("%s %s" % (r, _f(vb.get(r))) for r in regs),
              ", ".join("%s %s" % (a, _f(v)) for a, v in ke.items())), ""]
    return L


def old_new(b):
    """net kind-3 work per equation and region: this code's terms vs the PR form (its own terms plus the viscous
    and Joule heating, which the PR keeps)"""
    regs = set()
    for t in b["thermal"].values():
        regs |= set(t["regions"])
    old = {eq: {r: 0.0 for r in regs} for eq in ("te", "ti", "e+i")}
    new = {eq: {r: 0.0 for r in regs} for eq in ("te", "ti", "e+i")}
    for n, t in b["thermal"].items():
        if n.startswith("seik"):
            continue
        for r, v in t["regions"].items():
            old[t["eq"]][r] += v
            old["e+i"][r] += v
            if n.startswith("visc_") or n == "joule":
                new[t["eq"]][r] += v
                new["e+i"][r] += v
    for n, t in b.get("pr114", {}).items():
        if "central" in n:
            continue
        for eq in ("te", "ti"):
            for r, v in t.get(eq, {}).items():
                new[eq][r] = new[eq].get(r, 0.0) + v
                new["e+i"][r] = new["e+i"].get(r, 0.0) + v
    return old, new


def build_md(out):
    L = ["# T464-9: thermal v.grad p split and kinetic-energy budget", ""]
    for d in sorted(os.listdir(out)):
        p = os.path.join(out, d, "kinetic.json")
        if os.path.exists(p):
            with open(p) as f:
                L += case_md(json.load(f))
    s = "\n".join(L)
    with open(os.path.join(out, "kinetic.md"), "w") as f:
        f.write(s)
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("child")
    c.add_argument("spec")
    p = sub.add_parser("report")
    p.add_argument("--python", required=True)
    p.add_argument("--case", required=True)
    p.add_argument("--state", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--label", default="")
    p = sub.add_parser("all")
    p.add_argument("--python", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--cases", default=None)
    p.add_argument("--states", default=STATES_V20, help="<states>/<case>/prepare/start_state.h5")
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--label", default="v2.0")
    p = sub.add_parser("uetools")
    p.add_argument("--python", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--src", required=True, help="directory with the UETOOLS deck and its files (copied)")
    p.add_argument("--state", required=True, help="uedge hdf5_save file to restore")
    p.add_argument("--boot", required=True, help="module that puts uetools on sys.path (imported first)")
    p.add_argument("--yaml", default="input.yaml")
    p.add_argument("--label", default="")
    p = sub.add_parser("md")
    p.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.cmd == "child":
        _child(a.spec)
        return 0
    out = os.path.abspath(a.out)
    if a.cmd == "md":
        print(build_md(out))
        return 0
    os.makedirs(out, exist_ok=True)
    if a.cmd == "uetools":
        pr, rd = run_uetools(os.path.abspath(a.python), out, a.name, a.src, a.state, a.boot, a.yaml, a.label)
        pr.wait()
        print("done", a.name, "exit", pr.returncode)
        return 0
    import cases as reg
    if a.cmd == "report":
        pr, rd = run_case(os.path.abspath(a.python), reg.get(a.case), a.state, out, a.label)
        pr.wait()
        print("done", a.case, "exit", pr.returncode)
        return 0
    if a.cmd == "all":
        names = a.cases.split(",") if a.cases else reg.BASELINE_CASES
        todo = [(n, os.path.join(a.states, n, "prepare", "start_state.h5")) for n in names]
        running = []
        while todo or running:
            while todo and len(running) < a.jobs:
                n, st = todo.pop(0)
                running.append((n,) + run_case(os.path.abspath(a.python), reg.get(n), st, out, a.label))
            time.sleep(1)
            for r in list(running):
                if r[1].poll() is not None:
                    running.remove(r)
                    print("done", r[0], "exit", r[1].returncode, flush=True)
        build_md(out)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
