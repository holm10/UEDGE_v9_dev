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
# docs/physics_specs/T400-limiter-pair-energy-gas-balance.md, 8.2 V2, V5 (i) and (iii), V8, V11 and V14), run in the
# same deck with islbcn = 3.
PAIR_DECK = '''import json, os, sys
job = json.loads(sys.argv[1])
os.chdir(job["family_dir"])
import numpy as np
from uedge import bbb, com
from uedge.hdf5 import hdf5_restore
com.iprint = 0
exec(open("input.py").read(), {})
com.islimon = 1
bbb.allocate()
com.ix_lim = 4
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


def energy_row(kind, iy, yold, dtuse):
    """(P, T, scale) of T400's merged te or ti row (spec 3.1, isupgon(1) = 1, isflxvar = 0, isrscalf = 1), from the
    arrays the last pandf left: balance part P, time term T, the row's largest term."""
    c, d = ilim, ilim + 1
    tip = 1.0 if iy == int(com.iy_lims) - 1 and int(com.iy_lims) <= ny else 0.0
    vp, fac = com.vol[c, iy] + com.vol[d, iy], tip * float(bbb.fluxfacy)
    e = kind == "te"
    res, fl, t, dens = ((bbb.resee, bbb.feey, bbb.te, bbb.ne[c, iy]) if e else
                        (bbb.resei, bbb.feiy, bbb.ti, bbb.nit[c, iy] + bbb.cftiexclg * bbb.ni[c, iy, 1]))
    r = res[c, iy] + res[d, iy] + fac * (fl[c, iy] + fl[d, iy])
    g = 0.0
    for s in range(nisp):
        w = 1.0 if bbb.zi[s] != 0 else float(bbb.cfneutdiv * bbb.cfneutdiv_fng)
        rn = bbb.resco[c, iy, s] + bbb.resco[d, iy, s] + w * fac * (bbb.fniy[c, iy, s] + bbb.fniy[d, iy, s])
        g += (bbb.zi[s] if e else 1.0 if bbb.zi[s] != 0 else bbb.cftiexclg) * rn
    fs = bbb.nnorm / (dens * vp * bbb.ennorm)
    new = 1.5 * bbb.nnorm * t[c, iy] / bbb.ennorm
    p = (r - 1.5 * t[c, iy] * g) * fs
    scale = max(abs(res[c, iy]) * fs, abs(res[d, iy]) * fs, abs(1.5 * t[c, iy] * g) * fs, abs(new / dtuse))
    return float(p), float((new - yold) / dtuse), float(scale)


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
else:                                   # "rows", V8 and V5 (i): dtreal 1e-6, yl != ylodt, ylodt(iv2) = ylodt(iv)
    out = {}
    for isbcwdt in (0, 1):
        neq = start(1e-6, 1e50, model_dt=job["model_dt"], isbcwdt=isbcwdt)
        y0 = np.array(bbb.yl[:neq])
        yold = y0.copy()
        ynew = y0.copy()
        for key, iv, iv2 in pairs():
            yold[iv2] = yold[iv]
            ynew[iv] *= 1.01
            ynew[iv2] = ynew[iv]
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
                p, t, scale = energy_row(key[-2:], int(key[:-3]), yold[iv], dtuse)
                out["{},{}".format(isbcwdt, key)] = {"row": float(bbb.yldot[iv]), "p": p, "t": t, "dtuse": dtuse,
                                                     "scale": scale}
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


def run_pair(tmp_path, mode, iy_lims, islbcn=3, energy=2, own_y=False, **kw):
    """energy: islbce and islbci (T400); own_y: the rows mode evaluates pandf at an array that is not bbb.yl."""
    job = dict(family_dir=str(SUITE / "families" / "d_only"), mode=mode, iy_lims=iy_lims, islbcn=islbcn,
               islbce=energy, islbci=energy, own_y=own_y, **kw)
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
    deck's ILUT and default itermx) with islbcn = 3, at the default isdtsfscal = 0 and at 1, and with the energy
    selectors at 2 (T249) and at 3 (T400)."""
    r = run_pair(tmp_path, "step", 9999, energy=energy, isdtsfscal=isdtsfscal)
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
