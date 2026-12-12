"""Limiter (com.islimon = 1) setup: the iy = ny rows get an equation, and tg is refused (tracker T225).

limiter_patch's idalg setup flags the ix_lim, ix_lim+1 surface algebraic, but its loop stops at iy = ny-1, so the
iy = ny rows had no equation and sfsetnk stopped ("Jacobian row = 0"). Since T225 limiter_patch closes them with a
zero radial gradient, and ueinit refuses islimon with tg evolved at the limiter surface (limiter_patch has no tg
condition; T229). Each case runs the T225 reproducer, a generated 16 x 10 toroidal annulus (mhdgeo = 2), in a fresh
process under a hard timeout, since a Fortran loop never returns to Python; HOME in tmp_path (no .uedgerc.py), the
synthetic rate files of tests/yldot/data. The yldot family limiter_d runs islimon = 1 on a gridue annulus (T15).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent
DATA = SUITE / "data"
TIMEOUT_S = 120  # a case takes about 2 s (macOS arm64, T225)
REFUSAL = ("Error in subroutine ueinit: islimon with istgon = 1 is not supported "
           "(limiter_patch has no tg boundary condition)")

DECK = '''import json, sys
job = json.loads(sys.argv[1])
from uedge import bbb, com, grd, aph, api
com.iprint = 0
aph.aphdir = api.apidir = job["data"]
com.nhsp = 2; bbb.ziin[1] = 0.; bbb.isupgon[0] = 1; bbb.isngon[0] = 0
bbb.ineudif = 2; com.istabon = 10
bbb.isnion = 1; bbb.isupon = 1; bbb.isteon = 1; bbb.istion = 1; bbb.isphion = 0
bbb.istgon[0] = job["istgon"]
bbb.ngrid = 1; bbb.mhdgeo = 2; bbb.gengrid = 1; com.islimon = 1
com.nxleg[0, :] = 0; com.nxcore[0, 0] = 8; com.nxcore[0, 1] = 8
com.nycore[0] = 4; com.nysol[0] = 6
grd.dthlim = 1e-3
bbb.ncore = 2e19; bbb.isnicore = 1; bbb.iflcore = 1; bbb.pcoree = 1e5; bbb.pcorei = 1e5
bbb.recycp = 0.99; bbb.ftol = 1e30; bbb.restart = 0
bbb.allocate()
com.ix_lim = 8                  # torancomp sets neither ix_lim nor iy_lims
com.iy_lims = job["iy_lims"]
if job["tgoff_lim"]:
    bbb.istgoffxy[8, :, 0] = 1  # tg off at ix_lim only: idalg flags no tg row there
try:
    bbb.exmain()
except RuntimeError as e:
    print("REFUSED " + str(e), flush=True)
    raise SystemExit(3)
print("RAN neq={}".format(int(bbb.neq)), flush=True)
'''


def run_deck(tmp_path, istgon=0, iy_lims=5, tgoff_lim=0):
    job = {"data": str(DATA), "istgon": istgon, "iy_lims": iy_lims, "tgoff_lim": tgoff_lim}
    try:
        return subprocess.run([sys.executable, "-I", "-c", DECK, json.dumps(job)], cwd=tmp_path, capture_output=True,
                              text=True, errors="replace", timeout=TIMEOUT_S,
                              env=dict(os.environ, HOME=str(tmp_path), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("{}: no result after {} s".format(job, TIMEOUT_S))


@pytest.mark.parametrize("iy_lims", [5, 9999])
def test_limiter_setup_runs(iy_lims, tmp_path):
    """The reproducer passes exmain's setup: no empty Jacobian row (sfsetnk), with and without the iy_lims rows."""
    p = run_deck(tmp_path, iy_lims=iy_lims)
    out = p.stdout + p.stderr
    assert p.returncode == 0, out[-2000:]
    assert any(x.startswith("RAN ") for x in p.stdout.splitlines()), out[-2000:]


def test_limiter_tg_refused(tmp_path):
    p = run_deck(tmp_path, istgon=1)
    out = p.stdout + p.stderr
    assert p.returncode == 3, out[-2000:]
    line = next(x for x in p.stdout.splitlines() if x.startswith("REFUSED "))
    assert REFUSAL in line, line


def test_limiter_tg_off_at_limiter_not_refused(tmp_path):
    """tg off at ix_lim: the refusal's condition (tg on at both ix_lim and ix_lim+1) is false, so ueinit passes.

    The run gets past ueinit to the Jacobian setup; whether that passes is not judged here: tg switched off in one
    column (istgoffxy) leaves an empty tg row at ix = 16, iy = 11 in sfsetnk, with or without the limiter, before T225
    too.
    """
    p = run_deck(tmp_path, istgon=1, tgoff_lim=1)
    out = p.stdout + p.stderr
    assert REFUSAL not in out, out[-2000:]
    assert "Error in subroutine ueinit" not in out, out[-2000:]
    assert p.returncode == 0 or "Error in subroutine sfsetnk" in out, out[-2000:]  # got past ueinit


# islbcn = 3, the merged-pair particle balance of the limiter pair on closed field lines (tracker T249;
# docs/physics_specs/T249-limiter-conservative-pair-bc.md, 8.2 V2, V5 (i), V8, V11 and V14). The T249 reproducer:
# d_only's deck and reference_state.h5 with the limiter on (ix_lim = 4), run in the family directory, whose rate-file
# paths are relative to it. With the default islbcn = 2 its first step fails (the RCA); islbcn = 3 takes it. Each
# exmain starts from the restored reference state. islbce = islbci = 3, the pair's energy balances (tracker T400;
# docs/physics_specs/T400-limiter-pair-energy-gas-balance.md, 8.2 V2, V5 (i) and (iii), V8, V11, V14, V17 and V18), run
# in the same deck with islbcn = 3; V5 (i) at the tip row and V18 also in limiter_d's.
PAIR_DECK = '''import json, os, sys
job = json.loads(sys.argv[1])
os.chdir(job["family_dir"])
import numpy as np
from uedge import bbb, com
from uedge.hdf5 import hdf5_restore
com.iprint = 0
exec(open("input.py").read(), {})
com.islimon = 1


def put(name, v):
    """Set a bbb or com variable, 'cvgp', or one element of it, 'cfvgpy[1]' (0-based)."""
    base, _, i = name.partition("[")
    pkg = bbb if hasattr(bbb, base) else com
    if i:
        getattr(pkg, base)[int(i[:-1])] = v
    else:
        setattr(pkg, base, v)


for k, v in job["pre"].items():
    put(k, v)
bbb.allocate()
com.ix_lim = job["ix_lim"]
com.iy_lims = job["iy_lims"]
bbb.islbcn, bbb.islbce, bbb.islbci = job["islbcn"], job["islbce"], job["islbci"]
ilim, nisp, ny = int(com.ix_lim), int(com.nisp), int(com.ny)
rows = [(iy, s) for iy in range(1, min(ny, int(com.iy_lims) - 1) + 1) for s in range(nisp)]


def start(dtreal, ftol, **kw):
    hdf5_restore("reference_state.h5")
    bbb.restart = 1
    bbb.dtreal = dtreal
    bbb.ftol = ftol                     # 1e50: exmain sets yl, ylodt, sfscal and dtuse (set_dt), no Newton step
    for k, v in kw.items():
        setattr(bbb, k, v)
    bbb.exmain()
    return int(bbb.neq)


def pairs():
    """(key, iv, iv2) of the ix_lim and ix_lim + 1 rows (0-based): ni, and te, ti when their selector is 3."""
    iys = sorted({iy for iy, s in rows})
    out = [("{},{}".format(iy, s), bbb.idxn[ilim, iy, s], bbb.idxn[ilim + 1, iy, s]) for iy, s in rows]
    if bbb.islbce == 3:
        out += [("{},te".format(iy), bbb.idxte[ilim, iy], bbb.idxte[ilim + 1, iy]) for iy in iys]
    if bbb.islbci == 3:
        out += [("{},ti".format(iy), bbb.idxti[ilim, iy], bbb.idxti[ilim + 1, iy]) for iy in iys]
    return [(k, int(iv) - 1, int(iv2) - 1) for k, iv, iv2 in out]


def merged():
    return [iv for k, iv, iv2 in pairs()], [iv2 for k, iv, iv2 in pairs()]


def ave(x, y):
    return 2 * x * y / (float(com.cutlo) + x + y)


def tip_work(iy):
    """W_e, W_i and W_i's sin(theta) part [W] of T400's spec 3.1, the tip face's volume terms in the row iy = iy_lims-1,
    from the velocities, gradients and viscosity the last pandf left and the grid; never from seec, seic or wvh."""
    isg, F, s1 = int(bbb.isgpye), float(bbb.fluxfacy), int(bbb.isupgon[0])
    we = wi = wsin = 0.0
    for c in (ilim, ilim + 1):
        cm, v = int(bbb.ixm1[c, iy]), float(com.vol[c, iy])
        gt = ave(com.gy[c, iy], com.gy[c, iy + 1]) * bbb.gpey[c, iy] / com.gyf[c, iy]
        gb = ave(com.gy[c, iy], com.gy[c, iy - 1]) * bbb.gpey[c, iy - 1] / com.gyf[c, iy - 1]
        we += v * (1 - bbb.oldseec) * 0.5 * bbb.cvgp * (bbb.vey[c, iy] * gt + (bbb.vey[c, iy] - bbb.vey[c, iy - 1]) * gb)
        theta = 0.5 * (com.angfx[cm, iy] + com.angfx[c, iy])
        for s in range(int(com.nusp)):
            if bbb.zi[s] > 1e-20:
                te = {0: 0.5 * bbb.cvgp * bbb.vygp[c, iy, s] * bbb.gpiy[c, iy, s],
                      1: -0.5 * bbb.vy[c, iy, s] * bbb.gpey[c, iy],
                      2: -0.5 * bbb.vy[c, iy, s] * bbb.gpey[c, iy]}.get(isg, 0.0)
                we -= v * F * te
                wi += v * F * bbb.cfvgpy[s] * (te if isg in (0, 1) else 0.0)
            w = float(bbb.cftiexclg) if bbb.zi[s] == 0 and s + 1 == int(bbb.iigsp) else 1.0
            dx = com.gx[c, iy] * (bbb.upi[c, iy, s] - bbb.upi[cm, iy, s])
            u = [0.5 * (bbb.upi[c, k, s] + bbb.upi[int(bbb.ixm1[c, k]), k, s]) for k in (iy - 1, iy, iy + 1)]
            x = int(com.isxpty[c, iy])
            if x == 0:
                dy = (u[1] - u[0]) * com.gyf[c, iy - 1]
            elif x == -1:
                dy = (u[2] - u[1]) * com.gyf[c, iy]
            elif x == 1 and int(bbb.isvhyha) == 1:
                harm = [2 * a * b * (a + b) / ((a + b)**2 + bbb.upvhflr**2) for a, b in ((u[0], u[1]), (u[1], u[2]))]
                dy = (harm[1] - harm[0]) * com.gy[c, iy]
            else:
                dy = 0.5 * ((u[2] - u[1]) * com.gyf[c, iy] + (u[1] - u[0]) * com.gyf[c, iy - 1])
            coef = v * w * bbb.cfvcsy[s] * bbb.cfvisy * bbb.visy[c, iy, s]
            wi += coef * dy * dy
            wsin -= coef * np.sin(theta) * dx * dy
        if s1 == 1 and bbb.zi[1] < 1e-20 and bbb.cfvgpx[1] > 0:
            wi += v * bbb.cftiexclg * 0.5 * bbb.cfvgpy[1] * bbb.vyg[c, iy, 0] * bbb.gpiy[c, iy, 1]
    return float(we), float(wi + wsin), float(wsin)


def energy_row(kind, iy, yold, dtuse):
    """(P, T, scale, w) of T400's merged te or ti row (spec 3.1), from the arrays the last pandf left: balance part P,
    time term T, the row's largest term, and in the tip row w, the closed face's work in the row's units (te [W_e], ti
    [W_i, its sin(theta) part]; elsewhere [])."""
    c, d, e = ilim, ilim + 1, kind == "te"
    tip = iy == int(com.iy_lims) - 1 and int(com.iy_lims) <= ny
    vp, fac = com.vol[c, iy] + com.vol[d, iy], float(bbb.fluxfacy) if tip else 0.0
    wdiv, inertial, fx0 = float(bbb.cfneutdiv * bbb.cfneutdiv_fng), int(bbb.isupgon[0]) == 1, int(bbb.isflxvar) == 0
    rescaled = fx0 and int(bbb.isrscalf) == 1
    res, fl, t = (bbb.resee, bbb.feey, bbb.te[c, iy]) if e else (bbb.resei, bbb.feiy, bbb.ti[c, iy])
    w = []
    if tip:
        we, wi, wsin = tip_work(iy)
        w = [we] if e else [wi, wsin]
    r = res[c, iy] + res[d, iy] + fac * (fl[c, iy] + fl[d, iy]) - (w[0] if w else 0.0)
    g = 0.0
    for s in range(nisp):
        if bbb.isnionxy[c, iy, s] * bbb.isnionxy[d, iy, s] != 1:
            continue
        rn = bbb.resco[c, iy, s] + bbb.resco[d, iy, s] + (1.0 if bbb.zi[s] != 0 else wdiv) * fac * (
            bbb.fniy[c, iy, s] + bbb.fniy[d, iy, s])
        g += (bbb.zi[s] if e else bbb.cftiexclg if inertial and bbb.zi[s] == 0 else 1.0) * rn
    content = bbb.nit[c, iy] + bbb.cngtgx[0] * bbb.ng[c, iy, 0]
    if e:
        dens = content = bbb.ne[c, iy]
    elif inertial:
        dens = bbb.nit[c, iy] + bbb.cftiexclg * bbb.ni[c, iy, 1]
    else:
        dens = content
        if bbb.isngonxy[c, iy, 0] * bbb.isngonxy[d, iy, 0] == 1:
            g += bbb.cngtgx[0] * (bbb.resng[c, iy, 0] + bbb.resng[d, iy, 0]
                                  + wdiv * fac * (bbb.fngy[c, iy, 0] + bbb.fngy[d, iy, 0]))
    fs = (bbb.nnorm / dens if rescaled else 1.0) / (vp * bbb.ennorm)
    heat = 1.5 * t * g if rescaled else 0.0
    new = 1.5 * (bbb.nnorm if fx0 else content) * t / bbb.ennorm
    terms = [abs(x) * fs for x in [res[c, iy], res[d, iy], heat] + w[:1]]
    return (float((r - heat) * fs), float((new - yold) / dtuse), float(max(terms + [abs(new / dtuse)])),
            [float(x * fs) for x in w])


def evaluate(yl, xc=-1, yc=-1, out=None):
    """pandf at yl, into its own array: a copy of out (a local evaluation leaves the other rows as they are)."""
    f = np.zeros_like(bbb.yldot) if out is None else out.copy()
    bbb.pandf(xc, yc, int(bbb.neq), 0.0, yl, f)
    return f


if job["mode"] == "step":               # V2 (i), (iii): the first step
    start(1e-10, 1e-5, isdtsfscal=job["isdtsfscal"])
    out = {"iterm": int(bbb.iterm), "nni": int(bbb.iwork[9])}
elif job["mode"] == "scale":            # V2 (ii): T enters sfsetnk as a differential row's 1/dt does
    neq = start(1e-10, 1e50)
    sf_dt = np.array(bbb.sfscal[:neq])
    start(1e20, 1e50)
    sf_inf = np.array(bbb.sfscal[:neq])
    out = {"merged": merged()[0], "sf_dt": sf_dt.tolist(), "sf_inf": sf_inf.tolist()}
elif job["mode"] == "dtuse":            # V14: the step rule after exmain (set_dt)
    neq = start(1e-6, 1e50, model_dt=0, isbcwdt=0)
    iv, iv2 = merged()
    out = {"merged": iv, "copy": iv2, "nisp": nisp, "nrows": len(rows) // nisp, "dtreal": float(bbb.dtreal), "dtuse": np.array(bbb.dtuse[:neq]).tolist(),
           "alg": [int(x) for x in np.nonzero(np.asarray(bbb.iseqalg[:neq]) == 1)[0]]}
elif job["mode"] == "closed":           # V17: the tip row against a change of the state above the tip
    neq = start(1e-6, 1e50)
    iy, jy = int(com.iy_lims) - 1, int(com.iy_lims)
    c, d, fac = ilim, ilim + 1, float(bbb.fluxfacy)
    vp = com.vol[c, iy] + com.vol[d, iy]
    iv = {"te": int(bbb.idxte[c, iy]) - 1, "ti": int(bbb.idxti[c, iy]) - 1}
    unit, biggest, shut = {}, {}, {}

    def closed():
        """The closed tip face's flux, in the row's units."""
        return {k: float(fac * (fy[c, iy] + fy[d, iy]) * unit[k]) for k, fy in (("te", bbb.feey), ("ti", bbb.feiy))}

    yl = bbb.yl.copy()
    yl[neq], yl[neq + 1] = -1.0, 0.0
    r0 = evaluate(yl)
    for k, fx, fy, n in (("te", bbb.feex, bbb.feey, bbb.ne[c, iy]),
                         ("ti", bbb.feix, bbb.feiy, bbb.nit[c, iy] + bbb.cftiexclg * bbb.ni[c, iy, 1])):
        unit[k] = bbb.nnorm / (n * vp * bbb.ennorm)
        biggest[k] = float(max(abs(fx[c - 1, iy] - fx[d, iy]), fac * abs(fy[c, iy - 1] + fy[d, iy - 1])) * unit[k])
    f0 = closed()
    for x in (c, d):
        yl[int(bbb.idxte[x, jy]) - 1] *= 1.7
        yl[int(bbb.idxti[x, jy]) - 1] *= 0.3
        for s in range(nisp):
            yl[int(bbb.idxn[x, jy, s]) - 1] *= 1.5 if bbb.zi[s] != 0 else 1e4
    for x in (c - 1, c, d):
        for s in range(nisp):
            yl[int(bbb.idxu[x, jy, s]) - 1] += 3e3 / float(bbb.vpnorm)
    r1 = evaluate(yl)
    f1 = closed()
    out = {k: {"row": abs(float(r1[iv[k]] - r0[iv[k]])) / biggest[k], "flux": abs(f1[k] - f0[k]) / biggest[k]} for k in iv}
elif job["mode"] == "local":            # V18: pandf(xc, yc) against pandf(-1, -1), then the same for each column
    neq = start(1e-6, 1e50)
    yl = bbb.yl.copy()
    yl[neq], yl[neq + 1] = 1.0, 0.0
    ivs = np.array([iv for k, iv, iv2 in pairs() if k[-2:] in ("te", "ti")])
    still = 0.0
    for xc in range(int(com.nx) + 2):
        for yc in range(ny + 2):
            f = evaluate(yl)
            still = max(still, float(np.max(np.abs(evaluate(yl, xc, yc, f) - f)[ivs] / np.abs(f[ivs]))))
    y0, r = yl.copy(), evaluate(yl)
    col, miss = np.zeros(len(ivs)), np.zeros(len(ivs))
    for k in range(neq):
        h = 1e-6 * (abs(y0[k]) + 1.0 / bbb.suscal[k])
        yl[k] = y0[k] + h
        f = evaluate(yl)
        yl[k] = y0[k]
        evaluate(yl)                    # the arrays back to the unperturbed state
        yl[k] = y0[k] + h
        loc = evaluate(yl, int(bbb.igyl[k, 0]), int(bbb.igyl[k, 1]), r)
        yl[k] = y0[k]
        col = np.maximum(col, np.abs(f - r)[ivs] / (h * bbb.suscal[k]))
        miss = np.maximum(miss, np.abs(f - loc)[ivs] / (h * bbb.suscal[k]))
    out = {"nrows": len(ivs), "nwin": (int(com.nx) + 2) * (ny + 2), "neq": neq, "col": float(col.min()), "still": still, "miss": float((miss / col).max())}
elif job["mode"] == "cases":            # V5 (i) at the tip row: each case's switches, a state moved by up to 1 %
    out = {}
    iy = int(com.iy_lims) - 1
    rng = np.random.default_rng(1)
    for case, sets in job["cases"].items():
        sets, keep = dict(sets), {}
        xpt = sets.pop("isxpty", None)
        for k, v in sets.items():
            base, _, i = k.partition("[")
            old = getattr(bbb, base)
            keep[k] = old[int(i[:-1])] if i else old
            put(k, v)
        neq = start(1e20, 1e50, issfon=0)
        if xpt is not None:
            com.isxpty[ilim:ilim + 2, iy] = xpt      # exmain's geometry fills it
        yl = bbb.yl.copy()
        bbb.ylodt[:neq] = yl[:neq] * (1 + 0.01 * rng.uniform(-1, 1, neq))
        yl[:neq] *= 1 + 0.01 * rng.uniform(-1, 1, neq)
        yl[neq], yl[neq + 1] = -1.0, 0.0
        bbb.dtreal = 1e-6
        bbb.dtuse[:] = 1e-6
        f = evaluate(yl)
        for kind, idx in (("te", bbb.idxte), ("ti", bbb.idxti)):
            iv = int(idx[ilim, iy]) - 1
            p, t, scale, w = energy_row(kind, iy, float(bbb.ylodt[iv]), float(bbb.dtuse[iv]))
            out[case + " " + kind] = {"row": float(f[iv]), "p": p, "t": t, "scale": scale, "w": w}
        for k, v in keep.items():
            put(k, v)
else:                                   # "rows", V8 and V5 (i): dtreal 1e-6, yl != ylodt, ylodt(iv2) = ylodt(iv)
    out = {}
    for isbcwdt in (0, 1):
        neq = start(1e-6, 1e50, model_dt=job["model_dt"], isbcwdt=isbcwdt, **job["sets"])
        if job["isxpty"] is not None:   # at the two tip cells; exmain's geometry fills it
            com.isxpty[ilim:ilim + 2, int(com.iy_lims) - 1] = job["isxpty"]
        y0 = np.array(bbb.yl[:neq])
        yold = y0.copy()
        ynew = y0.copy()
        for key, iv, iv2 in pairs():
            yold[iv2] = yold[iv]
            ynew[iv] *= 1.01
            ynew[iv2] = ynew[iv]
        top = int(com.iy_lims)
        if job["islbce"] == 3 and top <= ny:    # up moved around the tip: at the deck's state the sin(theta) part of
            for x, jy in ((ilim, top - 1), (ilim - 1, top), (ilim, top), (ilim + 1, top)):  # W_i is too small to test
                for s in range(nisp):
                    ynew[int(bbb.idxu[x, jy, s]) - 1] += 3e3 / float(bbb.vpnorm)
        bbb.ylodt[:neq] = yold
        yl = bbb.yl.copy() if job["own_y"] else bbb.yl      # own_y, V5 (iii): pandf's argument is not the module yl
        yl[:neq] = ynew
        yl[neq] = -1.0                  # the nksol evaluation: add_timestep runs
        yl[neq + 1] = 0.0
        bbb.pandf(-1, -1, neq, 0.0, yl, bbb.yldot)
        assert not job["own_y"] or np.array_equal(bbb.yl[:neq], y0)
        for key, iv, iv2 in pairs():
            if key[-2:] in ("te", "ti"):
                dtuse = float(bbb.dtuse[iv])
                p, t, scale, w = energy_row(key[-2:], int(key[:-3]), yold[iv], dtuse)
                out["{},{}".format(isbcwdt, key)] = {"row": float(bbb.yldot[iv]), "p": p, "t": t, "dtuse": dtuse,
                                                     "scale": scale, "w": w}
        n0, vol = bbb.n0, com.vol
        for iy, s in rows:
            iv = int(bbb.idxn[ilim, iy, s]) - 1
            dtuse = float(bbb.dtuse[iv])
            tip = iy == int(com.iy_lims) - 1 and int(com.iy_lims) <= ny
            w = float(bbb.cfneutdiv * bbb.cfneutdiv_fng) if bbb.zi[s] == 0 else 1.0
            flux = w * float(bbb.fluxfacy) * (bbb.fniy[ilim, iy, s] + bbb.fniy[ilim + 1, iy, s]) if tip else 0.0
            vp = vol[ilim, iy] + vol[ilim + 1, iy]
            p = (bbb.resco[ilim, iy, s] + bbb.resco[ilim + 1, iy, s] + flux) / (vp * n0[s])
            t = (bbb.ni[ilim, iy, s] - yold[iv] * n0[s]) / (n0[s] * dtuse)
            scale = max(abs(bbb.resco[ilim, iy, s]), abs(bbb.resco[ilim + 1, iy, s]), abs(flux)) / (vp * n0[s])
            out["{},{},{}".format(isbcwdt, iy, s)] = {"row": float(bbb.yldot[iv]), "p": float(p), "t": float(t),
                                                      "dtuse": dtuse, "scale": float(max(scale, abs(t)))}
print("RESULT " + json.dumps(out), flush=True)
'''


def run_pair(tmp_path, mode, iy_lims, islbcn=3, energy=2, own_y=False, family="d_only", pre=None, sets=None,
             isxpty=None, **kw):
    """energy: islbce and islbci (T400); own_y: the rows mode evaluates pandf at an array that is not bbb.yl; pre:
    switches set before allocate; sets, isxpty: the rows mode's switches after it, and isxpty at the two tip cells."""
    job = dict(family_dir=str(SUITE / "families" / family), mode=mode, iy_lims=iy_lims, islbcn=islbcn,
               ix_lim={"d_only": 4, "limiter_d": 8}[family], islbce=energy, islbci=energy, own_y=own_y,
               pre=pre or {}, sets=sets or {}, isxpty=isxpty, **kw)
    try:
        p = subprocess.run([sys.executable, "-I", "-c", PAIR_DECK, json.dumps(job)], cwd=tmp_path,
                           capture_output=True, text=True, errors="replace", timeout=TIMEOUT_S,
                           env=dict(os.environ, HOME=str(tmp_path), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("{}: no result after {} s".format(job, TIMEOUT_S))
    out = p.stdout + p.stderr
    assert p.returncode == 0, out[-2000:]
    line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line is not None, out[-2000:]
    return json.loads(line[len("RESULT "):])


@pytest.mark.parametrize("energy", [2, 3])
@pytest.mark.parametrize("isdtsfscal", [0, 1])
def test_limiter_islbcn3_first_step(isdtsfscal, energy, tmp_path):
    """V11, V2 (i) and (iii): the T249 reproducer at iy_lims 9999 takes its first step (dtreal 1e-10, ftol 1e-5, the
    default itermx 30) with islbcn = 3, and with the energy selectors at 2 (T249) and at 3 (T400).

    The preconditioner is the deck's ILUT. At the default isdtsfscal = 0 (V2 (i)) its drop tolerance is 1e-7 instead
    of the deck's 1e-3 (owner, 2026-12-11; T400 spec 8.2): at 1e-3 the step fails from 5 (energy 2) and 7 (energy 3)
    of 21 starts that differ by 1e-6, the stored one among the 7; at 1e-7 from none. isdtsfscal = 1 (V2 (iii)) keeps
    the deck's."""
    r = run_pair(tmp_path, "step", 9999, energy=energy, isdtsfscal=isdtsfscal, pre={} if isdtsfscal else {"tolilut": 1e-7})
    assert r["iterm"] == 1, r


@pytest.mark.parametrize("energy", [2, 3])
def test_limiter_islbcn3_scaling(energy, tmp_path):
    """V2 (ii): at isdtsfscal = 0 the merged rows' sfscal leaves their time term out, as every differential row's
    leaves its 1/dt out: an exmain at dtreal 1e-10 gives every row the sfscal of one at dtreal 1e20 (T off)."""
    r = run_pair(tmp_path, "scale", 9999, energy=energy)
    a, b = r["sf_dt"], r["sf_inf"]
    assert r["merged"]
    bad = [(i, a[i], b[i]) for i in range(len(a)) if abs(a[i] - b[i]) > 1e-12 * abs(b[i])]
    assert not bad, bad[:10]


@pytest.mark.parametrize("iy_lims", [2, 9999])
@pytest.mark.parametrize("model_dt", [0, 1])
def test_limiter_islbcn3_rows(model_dt, iy_lims, tmp_path):
    """V8 and V5 (i): the islbcn = 3 ix_lim row is P - T of the spec (3.1, T with the row's dtuse), the tip face closed
    at iy_lims-1; the row's dtuse is the same with isbcwdt = 0 and 1, and with isbcwdt = 1 (add_timestep's time term)
    the row equals the row with isbcwdt = 0 (its own), to round-off."""
    check_rows(run_pair(tmp_path, "rows", iy_lims, model_dt=model_dt))


@pytest.mark.parametrize("own_y", [False, True])
@pytest.mark.parametrize("iy_lims", [2, 9999])
@pytest.mark.parametrize("model_dt", [0, 1])
def test_limiter_energy3_rows(model_dt, iy_lims, own_y, tmp_path):
    """V8, V5 (i) and (iii) of T400: the same for the islbce = islbci = 3 te and ti rows (with islbcn = 3), P and T
    recomputed from the plasma arrays; own_y: pandf is evaluated at an array that is not the module's yl, which keeps
    the state before, so a row that read the module's yl would differ."""
    r = run_pair(tmp_path, "rows", iy_lims, energy=3, own_y=own_y, model_dt=model_dt)
    assert sum(k.endswith(",te") for k in r) == sum(k.endswith(",ti") for k in r) > 0, r
    check_rows(r)
    check_tip_work(r, iy_lims)


@pytest.mark.parametrize("sets, isxpty", [({"cftiexclg": 0.5, "fluxfacy": 0.7, "cfvisy": 0.6}, None), ({}, 0), ({}, -1)],
                         ids=["weights", "isxpty0", "isxpty-1"])
def test_limiter_energy3_rows_tip_forms(sets, isxpty, tmp_path):
    """V5 (i) of T400 (revision 5, 8.2): the rows at iy_lims 2 with the tip work's weights not 1, and with the two
    one-sided forms of the viscous heating's radial derivative, which no grid of the suite has at a limiter tip."""
    r = run_pair(tmp_path, "rows", 2, energy=3, model_dt=0, sets=sets, isxpty=isxpty)
    check_rows(r)
    check_tip_work(r, 2)


def check_tip_work(r, iy_lims):
    """The test bites: the tip row's W_e, W_i and W_i's sin(theta) part are far above check_rows' tolerance."""
    for k in (k for k in r if k.endswith((",te", ",ti"))):
        iy = int(k.split(",")[1])
        assert len(r[k]["w"]) == (0 if iy != iy_lims - 1 else 1 if k.endswith("te") else 2), (k, r[k])
        assert all(abs(w) > 1e3 * 1e-12 * r[k]["scale"] for w in r[k]["w"]), (k, r[k])


def check_rows(r):
    keys = sorted(k for k in r if k.startswith("0,"))
    assert keys, r
    for k in keys:
        a, b = r[k], r["1," + k[2:]]
        tol = 1e-12 * max(a["scale"], b["scale"])
        assert a["dtuse"] < 1e15, (k, a)                                        # a differential row's step
        assert a["dtuse"] == pytest.approx(b["dtuse"], rel=1e-12), (k, a, b)    # one step, either isbcwdt
        assert abs(a["t"]) > 1e3 * tol, (k, a)                                  # the time term is there
        assert abs(a["row"] - (a["p"] - a["t"])) <= tol, (k, a)                 # isbcwdt = 0: the row's own T
        assert abs(b["row"] - (b["p"] - b["t"])) <= tol, (k, b)                 # isbcwdt = 1: add_timestep's
        assert abs(a["row"] - b["row"]) <= tol, (k, a, b)                       # counted once either way


@pytest.mark.parametrize("iy_lims", [2, 9999])
@pytest.mark.parametrize("islbcn, energy", [(2, 2), (3, 2), (3, 3)])
def test_limiter_islbcn3_dtuse(islbcn, energy, iy_lims, tmp_path):
    """V14: after exmain (nksol, isbcwdt = 0, dtreal 1e-6, model_dt = 0) the algebraic rows' dtuse is 1e20, the
    ix_lim + 1 copy rows included, except the merged ix_lim rows, which keep dtreal (set_dt): ni with islbcn = 3, te
    and ti with islbce = islbci = 3 (T400)."""
    r = run_pair(tmp_path, "dtuse", iy_lims, islbcn=islbcn, energy=energy)
    alg, merged, dtuse = set(r["alg"]), set(r["merged"]), r["dtuse"]
    assert merged and merged <= alg and set(r["copy"]) <= alg
    assert len(merged) == r["nrows"] * (r["nisp"] + (2 if energy == 3 else 0))
    kept = merged if islbcn == 3 else set()
    assert all(dtuse[i] == r["dtreal"] for i in kept)
    assert all(dtuse[i] == 1e20 for i in alg - kept)


def test_limiter_energy3_tip_closed(tmp_path):
    """V17 (T400, revision 5): the merged te and ti rows at iy_lims-1 do not depend on the state above the closed tip.

    isnonog = 0 and methg = 33, so that no open face reads the cells above it. "row" and "flux", the changes of the row
    and of the closed face's flux over the row's largest open-face flux, for a change of every plasma quantity above
    the tip; the flux must change, or the test would not see an open face."""
    r = run_pair(tmp_path, "closed", 2, energy=3, pre={"isnonog": 0, "methg": 33, "premeth": "banded"})
    for k in ("te", "ti"):
        assert r[k]["row"] <= 1e-10, (k, r)
        assert r[k]["flux"] >= 0.5, (k, r)


def test_limiter_energy3_local(tmp_path):
    """V18 (T400, revision 5): the merged te and ti rows of limiter_d are the same in a local evaluation as in a full
    one ("still"), at the state and with any one unknown changed ("miss", over the row's largest column). Arrays that
    each pandf zeroes outside its range (seec, seic, wvh) or leaves stale would break it, and the Jacobian."""
    r = run_pair(tmp_path, "local", 5, energy=3, family="limiter_d", pre={"premeth": "banded"})
    assert (r["nrows"], r["nwin"], r["neq"]) == (8, 216, 1512) and r["col"] > 0, r
    assert r["still"] <= 1e-9, r
    assert r["miss"] <= 1e-9, r


# V5 (i) of T400 (revision 5, 8.2) at the tip row: the switches of each case. isupgon(1) and the gas equation are set
# before allocate, so they are the processes' (PROCESSES); every other switch is set in the process.
CASES = {"isflxvar {} isrscalf {}".format(i, j): {"isflxvar": i, "isrscalf": j} for i in (0, 1, 2) for j in (0, 1)}
TIP_CASES = dict(CASES, **{
    "isgpye 1": {"isgpye": 1}, "isgpye 2": {"isgpye": 2}, "oldseec 1": {"oldseec": 1.0}, "cvgp 0": {"cvgp": 0.0},
    "cvgp 0 isgpye 1": {"cvgp": 0.0, "isgpye": 1}, "cfvgpx(2) 0": {"cfvgpx[1]": 0.0},
    "cfvgpy(1) 0.5": {"cfvgpy[0]": 0.5}, "cfvgpy(2) 0.5": {"cfvgpy[1]": 0.5}, "cfvcsy(2) 0.5": {"cfvcsy[1]": 0.5},
    "isvhyha 1": {"isvhyha": 1}, "cftiexclg 0.5": {"cftiexclg": 0.5}, "fluxfacy 0.5": {"fluxfacy": 0.5},
    "cfvisy 0.5": {"cfvisy": 0.5}, "isxpty 0": {"isxpty": 0}, "isxpty -1": {"isxpty": -1}})
OFF = {"isupgon[0]": 0, "isupon[1]": 0}
GAS = dict(OFF, **{"isngon[0]": 1})
PROCESSES = [(fam, iy, {}, TIP_CASES) for fam, iy in (("d_only", 2), ("limiter_d", 5))] + [
    (fam, iy, OFF, dict(CASES, **{"isgpye 1": {"isgpye": 1}})) for fam, iy in (("d_only", 2), ("limiter_d", 5))] + [
    ("limiter_d", 5, dict(GAS, ineudif=i), {"cngtgx(1) 1": {"cngtgx[0]": 1.0}}) for i in (2, 3)]


@pytest.mark.parametrize("family, iy_lims, pre, cases", PROCESSES,
                         ids=["d_only", "limiter_d", "d_only-isupgon0", "limiter_d-isupgon0", "limiter_d-diffgas2",
                              "limiter_d-diffgas3"])
def test_limiter_energy3_tip_rows(family, iy_lims, pre, cases, tmp_path):
    """V5 (i): the tip row's te and ti rows equal spec 3.1, recomputed in Python from the plasma arrays, in every case.

    The isgpye = 2 ti row is not judged: calc_srcmod gives seic an undefined value there (spec 9, Q6)."""
    r = run_pair(tmp_path, "cases", iy_lims, energy=3, family=family, pre=dict(pre, premeth="banded"), cases=cases)
    assert len(r) == 2 * len(cases)
    bad = {k: x for k, x in r.items() if k != "isgpye 2 ti" and not abs(x["row"] - (x["p"] - x["t"])) <= 1e-12 * x["scale"]}
    assert not bad, bad
