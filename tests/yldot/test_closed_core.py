"""The closing face of a closed core row is interior, not a plate (tracker T413).

On limiter_d's annulus (com.islimon = 1, mhdgeo = 2, plates at ix = 0 and nx + 1 on the gridue route) the core rows
iy = 0..4 close on themselves: ixp1(16, iy) = 1 and ixm1(1, iy) = 16. Code that asked only `ix == ixrb` treated face
16 of these rows as a right plate: a Bohm row for up(16), a plate current fqp(16), a sheath flux limit, plate guard
rows (sheath te, ti and phi) at the guard cells 0 and 17 that the interior rows then read, and no time term on up(16).
Since T413 bbb/geometry.m's closed_face(ix, iy) tells such a face (mhdgeo = 2 with plates, one X-point, a SOL, no
fixed boundary; ixp1(ixrb, iy) = ixlb + 1), every plate form at face ixrb skips it, and the guard cells 0 and 17 of a
closed row get zero-gradient rows (closed_row_guard and the density loops of bbb/pandf_boundary.m).

Each case runs limiter_d's deck in a fresh process under a hard timeout (a Fortran loop never returns to Python), in
the family directory, whose rate-file paths are relative to it, with HOME in tmp_path (no .uedgerc.py). Each case
sets bbb.islbcn and com.islimon itself, so it does not depend on the deck's values. The state is the family's
base_state.h5 (UEDGE's restart = 0 profile) unless the case says restart = 0.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent
FAMILY = SUITE / "families" / "limiter_d"
DATA = SUITE / "data"
TIMEOUT_S = 240  # a case takes 1-20 s (macOS arm64); the unread scan the longest
NX = 16          # limiter_d's nx: face 16 closes the core rows on cell 1, the guard cells are 0 and 17
CORE = [1, 2, 3, 4]  # the closed core rows inside the domain (iy = 0 is the core boundary row, closed too)

DECK = r'''import json, os, sys
import numpy as np
job = json.loads(sys.argv[1])
import uedge  # before the chdir: import uedge would run a .uedgerc.py of the family directory
assert not os.path.exists(os.path.join(job["family_dir"], ".uedgerc.py")), "the family holds .uedgerc.py"
os.chdir(job["family_dir"])
from uedge import bbb, com, grd, aph, api
from uedge.hdf5 import hdf5_restore
CORE = [1, 2, 3, 4]
com.iprint = 0
exec(open(job["input"]).read(), {})
if job.get("cwd"):                       # a case that writes files (gridue): absolute rate paths, then its own cwd
    aph.aphdir = api.apidir = job["data"]
    com.coronalimpfname = os.path.join(job["data"], "mist_c.synthetic")
    os.chdir(job["cwd"])


def put(name, v):
    """Set a bbb, com or grd variable, 'nyomitmx', or one element of it, 'isngon[0]' or 'nxleg[0,1]' (0-based)."""
    base, _, i = name.partition("[")
    pkg = next(p for p in (bbb, com, grd) if hasattr(p, base))
    if i:
        idx = tuple(int(x) for x in i[:-1].split(","))
        getattr(pkg, base)[idx if len(idx) > 1 else idx[0]] = v
    else:
        setattr(pkg, base, v)


for k, v in job["pre"].items():
    put(k, v)
bbb.allocate()
if job["limiter"]:
    com.ix_lim = 8
    com.iy_lims = 5
if job["state"] == "base":
    hdf5_restore("base_state.h5")
    bbb.restart = 1
else:
    bbb.restart = 0
for k, v in job["post"].items():
    put(k, v)
bbb.dtreal = job["dtreal"]
bbb.ftol = job["ftol"]                     # 1e50: exmain sets yl, ylodt, sfscal and dtuse (set_dt), no Newton step
bbb.exmain()
neq = int(bbb.neq)
nx, ny = int(com.nx), int(com.ny)
y = np.array(bbb.yl[:neq])


def ev(yy, flag=1.0, n=2):
    """pandf(-1, -1) at yy; flag +1: the Jacobian's evaluation (no time term), -1: nksol's (time term added)."""
    for _ in range(n):
        bbb.yl[:neq] = yy
        bbb.yl[neq] = flag
        bbb.pandf(-1, -1, neq, 0.0, bbb.yl, bbb.yldot)
    out = np.array(bbb.yldot[:neq])
    bbb.yl[:neq] = y
    bbb.yl[neq] = -1.0
    return out


def unknowns():
    """(label, 0-based iv) of every unknown, label 'name[species](ix,iy)' with 1-based species."""
    out = []
    for ix in range(nx + 2):
        for iy in range(ny + 2):
            for nm, arr, ns in (("ni", bbb.idxn, int(com.nisp)), ("up", bbb.idxu, int(com.nusp)),
                                ("ng", bbb.idxg, int(com.ngsp)), ("tg", bbb.idxtg, int(com.ngsp))):
                for s in range(ns):
                    iv = int(arr[ix, iy, s])
                    if 1 <= iv <= neq:
                        out.append(("{}[{}]({},{})".format(nm, s + 1, ix, iy), iv - 1))
            for nm, arr in (("te", bbb.idxte), ("ti", bbb.idxti), ("phi", bbb.idxphi)):
                iv = int(arr[ix, iy])
                if 1 <= iv <= neq:
                    out.append(("{}({},{})".format(nm, ix, iy), iv - 1))
    return out


mode = job["mode"]
r = {"neq": neq, "nx": nx, "ny": ny, "iterm": int(bbb.iterm)}
if mode == "step":
    pass
elif mode == "alg":
    r["alg"] = [[int(bbb.iseqalg[int(bbb.idxu[nx, iy, s]) - 1]) for iy in range(ny + 2)]
                for s in range(int(com.nusp))]
elif mode == "dtuse":
    r["dtuse"] = [[float(bbb.dtuse[int(bbb.idxu[nx, iy, s]) - 1]) for iy in range(ny + 2)]
                  for s in range(int(com.nusp))]
    r["dtoptx"] = [float(bbb.dtoptx[nx, iy]) for iy in range(ny + 2)]
    r["dtreal"] = float(bbb.dtreal)
elif mode == "time_term":
    ylodt = y - 1e-3 * np.abs(y) - 1e-8
    bbb.ylodt[:neq] = ylodt
    fj, f = ev(y, 1.0), ev(y, -1.0)
    rows = []
    for s in range(int(com.nusp)):
        for iy in job["rows"]:
            iv = int(bbb.idxu[nx, iy, s]) - 1
            rows.append({"s": s, "iy": iy, "diff": float(f[iv] - fj[iv]), "phys": float(fj[iv]),
                         "term": float(-(y[iv] - ylodt[iv]) / bbb.dtuse[iv])})
    r["rows"] = rows
elif mode == "scope":
    ylodt = y - 1e-3 * np.abs(y) - 1e-8      # exmain leaves ylodt = yl: shift it, so a time term is not zero
    bbb.ylodt[:neq] = ylodt
    bbb.dtuse[:neq] = job["dtreal"]
    fj, f = ev(y, 1.0, 1), ev(y, -1.0, 1)
    iys = range(1, int(com.iysptrx) + 1)
    r["bcl"] = [int(bbb.ixmnbcl), int(bbb.ixmxbcl)]
    r["iysptrx"] = int(com.iysptrx)
    r["flag_nx"] = [float((f - fj)[int(bbb.idxu[nx, iy, 0]) - 1]) for iy in iys]
    r["flag_nxm1"] = [float((f - fj)[int(bbb.idxu[nx - 1, iy, 0]) - 1]) for iy in iys]
    r["ixp1_nx"] = [int(bbb.ixp1[nx, iy]) for iy in iys]
elif mode == "corner":
    f0 = ev(y)
    iv = int(bbb.idxu[nx, 0, 0]) - 1
    reads = {}
    for name, (ix, iy) in (("up(15,0)", (nx - 1, 0)), ("up(16,1)", (nx, 1))):
        j = int(bbb.idxu[ix, iy, 0]) - 1
        yy = y.copy()
        yy[j] = yy[j] * 1.1 + 1.0
        reads[name] = float(ev(yy)[iv] - f0[iv])
    r["reads"] = reads
elif mode == "unread":
    f0 = ev(y)
    assert (ev(y) == f0).all()
    lab = unknowns()
    name = {iv: l for l, iv in lab}
    seen = {}
    for l, j in lab:
        if not (l.endswith("(17,{})".format(job["iy"])) ):
            continue
        yy = y.copy()
        yy[j] *= 1.1
        for i in np.nonzero(ev(yy) != f0)[0]:
            if name[int(i)].split("(")[1] in ["17,{})".format(k) for k in job["rows"]]:
                continue
            seen.setdefault(name[int(i)], []).append(l)
    r["moved"] = seen
elif mode == "guard_rows":
    f = ev(y)
    bad, checked = [], 0
    s = bbb
    n0, n0g = np.array(s.n0), np.array(s.n0g)
    for ixg, ixi in ((0, 1), (nx + 1, nx)):
        for iy in CORE:
            def chk(lab, idx, want):
                global checked
                if 1 <= idx <= neq:
                    got = f[idx - 1]
                    checked += 1
                    if not np.isclose(got, want, rtol=1e-12, atol=1e-14 * max(1.0, abs(want))):
                        bad.append([lab, float(got), float(want)])
            for k in range(int(com.nisp)):
                chk("ni[{}]({},{})".format(k + 1, ixg, iy), int(s.idxn[ixg, iy, k]),
                    s.nurlxn * (s.ni[ixi, iy, k] - s.ni[ixg, iy, k]) / n0[k])
            for k in range(int(com.nusp)):
                chk("up[{}]({},{})".format(k + 1, ixg, iy), int(s.idxu[ixg, iy, k]),
                    s.nurlxu * (s.up[ixi, iy, k] - s.up[ixg, iy, k]) / s.vpnorm)
            chk("te({},{})".format(ixg, iy), int(s.idxte[ixg, iy]),
                s.nurlxe * (s.te[ixi, iy] - s.te[ixg, iy]) * 1.5 * s.ne[ixg, iy] / s.ennorm)
            chk("ti({},{})".format(ixg, iy), int(s.idxti[ixg, iy]),
                s.nurlxi * (s.ti[ixi, iy] - s.ti[ixg, iy]) * 1.5 * s.ne[ixg, iy] / s.ennorm)
            chk("phi({},{})".format(ixg, iy), int(s.idxphi[ixg, iy]),
                s.nurlxp * (s.phi[ixi, iy] - s.phi[ixg, iy]) / s.temp0)
            for g in range(int(com.ngsp)):
                chk("ng[{}]({},{})".format(g + 1, ixg, iy), int(s.idxg[ixg, iy, g]),
                    s.nurlxg * (s.ng[ixi, iy, g] - s.ng[ixg, iy, g]) / n0g[g])
                chk("tg[{}]({},{})".format(g + 1, ixg, iy), int(s.idxtg[ixg, iy, g]),
                    s.nurlxg * (s.tg[ixi, iy, g] - s.tg[ixg, iy, g]) / (s.temp0 * s.ev))
    r["bad"], r["checked"] = bad, checked
    r["eqs"] = {"ng": int((np.array(bbb.idxg[0, 1:5, :]) > 0).sum()), "tg": int((np.array(bbb.idxtg[0, 1:5, :]) > 0).sum())}
elif mode == "exunif_rows":
    f = ev(y)
    rows = []
    for ix in (1, nx):
        for iy in CORE:
            iv = int(bbb.idxphi[ix, iy]) - 1
            rows.append([ix, iy, float(f[iv]), float(bbb.resphi[ix, iy] / (com.vol[ix, iy] * bbb.temp0))])
    r["rows"] = rows
elif mode == "face_form":
    names = ["fqp", "fqx", "hcxe", "hcxij", "conxe", "conxi", "floxe", "floxi", "floxge", "conxg", "floxg", "fngx",
             "feex", "feix", "ex"]
    yy = y.copy()
    for (nm, ix, iy, fac) in job["scale"]:
        iv = int(getattr(bbb, nm)[ix, iy]) - 1
        yy[iv] *= fac
    ev(yy)
    a = {n: np.array(getattr(bbb, n)) for n in names}
    phi = np.array(bbb.phi)
    r["ex_formula"] = [float((phi[nx, iy] - phi[1, iy]) * com.gxf[nx, iy]) for iy in CORE]
    r["ex"] = [float(a["ex"][nx, iy]) for iy in CORE]
    r["fqp_sign"] = [float(np.sign(a["fqp"][nx, iy])) for iy in CORE]
    save = (int(bbb.ixmnbcl), int(bbb.ixmxbcl), float(bbb.flalfea[nx]), float(bbb.flalfia[nx]),
            int(bbb.isfeexpl0), int(bbb.isfeixpl0))
    bbb.ixmnbcl = bbb.ixmxbcl = 0         # the code's own no-plate form at face nx (pandf's ranges do not use them)
    bbb.flalfea[nx] = bbb.flalfe
    bbb.flalfia[nx] = bbb.flalfi
    bbb.isfeexpl0 = bbb.isfeixpl0 = 0
    ev(yy)
    b = {n: np.array(getattr(bbb, n)) for n in names}
    (bbb.ixmnbcl, bbb.ixmxbcl, bbb.flalfea[nx], bbb.flalfia[nx], bbb.isfeexpl0, bbb.isfeixpl0) = save
    diff = {}
    for n in names:
        x, z = a[n][nx, 1:5], b[n][nx, 1:5]
        diff[n] = float(np.abs(x - z).max() / (np.abs(z).max() or 1.0))
    r["diff"] = diff
print("RESULT " + json.dumps(r), flush=True)
'''


def run(tmp_path, mode, pre=None, post=None, state="base", dtreal=1e20, ftol=1e50, family="limiter_d", cwd=None,
        **kw):
    job = dict(family_dir=str(SUITE / "families" / family), input="input.py", data=str(DATA), mode=mode,
               pre=pre or {}, post=post or {}, state=state, dtreal=dtreal, ftol=ftol,
               limiter=family == "limiter_d", cwd=str(cwd) if cwd else None, **kw)
    try:
        p = subprocess.run([sys.executable, "-I", "-c", DECK, json.dumps(job)], cwd=tmp_path, capture_output=True,
                           text=True, errors="replace", timeout=TIMEOUT_S,
                           env=dict(os.environ, HOME=str(tmp_path), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("{}: no result after {} s".format(mode, TIMEOUT_S))
    out = p.stdout + p.stderr
    assert p.returncode == 0, out[-3000:]
    line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line is not None, out[-3000:]
    return json.loads(line[len("RESULT "):])


LIMITER = {"islimon": 1, "islbcn": 3}


@pytest.mark.parametrize("dt", [1e-10, 1e-8])
def test_first_step(dt, tmp_path):
    """limiter_d's deck takes its first time step from restart = 0 with islbcn = 3 (the deck's value since T413).

    Before T413 nksol stopped at iterm 4 at every dt tried (1e-10 to 1e-6): the plate guard rows of the closed core
    rows (sheath te, ti, phi at cells 0 and 17, read by the interior) left near-singular modes (T413's RCA)."""
    r = run(tmp_path, "step", pre=LIMITER, state="restart0", dtreal=dt, ftol=1e-5)
    assert r["iterm"] == 1, r


def test_guards_unread(tmp_path):
    """No row outside the guard cells (17, 1..4) reads them, except nine, each for its own reason.

    Every unknown of (17, iy), iy 1..4, is changed by 10 % in turn. The rows that move besides (17, 1..4) itself:
    ni[1], ni[2], te, ti and phi of (17, 0), the core-boundary corner rows, which read (17, 1) (iwall_boundary; no T413
    site changes them); and phi of (1, 4), (1, 5), (16, 4) and (16, 5), the X-point vertex average (convert.m), which
    reads ni, ti and phi of (17, 4) (tracker T446). Before T413 also te and phi of (1|16, 1..4) (the plate fqp and the
    sheath flux limit) and up[1] of (16, 1..4) (the Bohm row) read them."""
    allowed = {"ni[1](17,0)", "ni[2](17,0)", "te(17,0)", "ti(17,0)", "phi(17,0)",
               "phi(1,4)", "phi(1,5)", "phi(16,4)", "phi(16,5)"}
    moved = {}
    for iy in CORE:
        r = run(tmp_path, "unread", pre=LIMITER, iy=iy, rows=CORE)
        for k, v in r["moved"].items():
            moved.setdefault(k, []).extend(v)
    assert set(moved) == allowed, {k: v for k, v in moved.items() if k not in allowed}


@pytest.mark.parametrize("case", ["islimon1", "islimon0", "ngon", "extrnp", "tgon-islimon0"])
def test_guard_rows(case, tmp_path):
    """The guard cells 0 and 17 of the closed core rows iy = 1..4 have zero-gradient rows from cells 1 and 16, each
    with the norm of an existing row: ni nurlxn/n0, up nurlxu/vpnorm, te and ti nurlxe|nurlxi*1.5*ne/ennorm (the
    ibctepr = 2 row), phi nurlxp/temp0, ng nurlxg/n0g, tg nurlxg/(temp0*ev). With the gas density on (isngon = 1),
    and the gas temperature (istgon = 1, which ueinit refuses with the limiter on, so islimon = 0; tracker T229).
    With isextrnp = 1 the right plate's ion density row is an extrapolation, not the zero gradient: on a closed core
    row it is the zero gradient too (the right density loop's closed-row branch; its knock-out showed that the default
    rows alone, isextrnp = 0, do not tell the branches apart)."""
    pre = {"islimon1": dict(LIMITER), "islimon0": {"islimon": 0, "islbcn": 3},
           "ngon": dict(LIMITER, **{"isngon[0]": 1}), "extrnp": dict(LIMITER, isextrnp=1),
           "tgon-islimon0": {"islimon": 0, "islbcn": 3, "istgon[0]": 1}}[case]
    r = run(tmp_path, "guard_rows", pre=pre)
    assert r["checked"] >= 2 * 4 * 7, r
    if case == "ngon":
        assert r["eqs"]["ng"] == 4, r
    if case == "tgon-islimon0":
        assert r["eqs"]["tg"] == 4, r
    assert r["bad"] == [], r["bad"][:12]


@pytest.mark.parametrize("islimon", [1, 0])
def test_face_is_interior(islimon, tmp_path):
    """up(16, iy) is a differential row on the closed core rows iy = 1..4 (iseqalg 0, as any interior face), and
    algebraic (the Bohm row) on the SOL rows iy = 5..10 (idalg)."""
    r = run(tmp_path, "alg", pre={"islimon": islimon, "islbcn": 3})
    for s, alg in enumerate(r["alg"]):
        assert [alg[iy] for iy in CORE] == [0] * 4, (s, alg)
        assert [alg[iy] for iy in range(5, 11)] == [1] * 6, (s, alg)


@pytest.mark.parametrize("model_dt", [0, 5])
def test_time_step(model_dt, tmp_path):
    """set_dt gives up(16, iy) of the closed core rows a time step: dtreal (model_dt 0) or the cell's dtoptx
    (model_dt 5), as any interior face; on the rows iy = 0 and 5..11 it keeps ueinit's 1e20. exmain at dtreal 1e-6,
    isbcwdt = 0, no Newton step."""
    r = run(tmp_path, "dtuse", pre=dict(LIMITER, model_dt=model_dt, isbcwdt=0), dtreal=1e-6)
    for s, d in enumerate(r["dtuse"]):
        want = [r["dtreal"] if model_dt == 0 else r["dtoptx"][iy] for iy in CORE]
        assert [d[iy] for iy in CORE] == pytest.approx(want, rel=1e-14), (s, d)
        assert [d[iy] for iy in [0] + list(range(5, 12))] == [1e20] * 8, (s, d)


def test_time_term(tmp_path):
    """nksol's evaluation adds the time term -(yl - ylodt)/dtuse to up(16, iy) of the closed core rows (add_timestep),
    with the dtuse exmain left; the Jacobian's evaluation does not. Before T413 the two were equal there."""
    r = run(tmp_path, "time_term", pre=dict(LIMITER, isbcwdt=0), dtreal=1e-6, rows=CORE)
    for row in r["rows"]:
        assert row["term"] != 0 and row["diff"] != 0, row
        assert row["diff"] == pytest.approx(row["term"], rel=1e-9, abs=1e-12 * abs(row["phys"])), row


def test_core_corner(tmp_path):
    """The core-boundary row up(16, 0) is iwall_boundary's core row, as at every other ix of a closed core: it does
    not read up(15, 0) or up(16, 1). Before T413 the plate corner row set it to their mean."""
    r = run(tmp_path, "corner", pre=LIMITER)
    assert r["reads"] == {"up(15,0)": 0.0, "up(16,1)": 0.0}, r


# A diffusive gas: gcfacgx acts in neudifo (ineudif = 0) only on it, not on the inertial atoms (measured, T413).
DIFFGAS = {"isupgon[0]": 0, "isupon[1]": 0, "isngon[0]": 1}
# Per case: settings before allocate, and unknowns scaled at the evaluated state (idx array, ix, iy, factor).
# fqp(16) > 0 at the stored state, where the plate's saturation limit would act; 'fqp_neg' scales phi(16, 1..4) by
# 0.8 so that fqp(16) < 0 (measured, T413). 'feexpl0' scales te and ti of cell 1 so that feex(16), feix(16) flow
# inward, where isfeexpl0 and isfeixpl0 limited them.
FACE_CASES = {
    "default": ({}, []),
    "fqp_neg": ({}, [("idxphi", NX, iy, 0.8) for iy in CORE]),
    "isphion0": ({"isphion": 0, "isphiofft": 1}, []),
    "isflxldi3": ({"isflxldi": 3}, []),
    "isexunif": ({"isexunif": 1}, []),
    "feexpl0": ({"isfeexpl0": 1, "isfeixpl0": 1}, [("idxte", 1, iy, 30.0) for iy in CORE] +
                [("idxti", 1, iy, 30.0) for iy in CORE]),
    "gcfacgx-ineudif1": ({"gcfacgx": 1.1, "ineudif": 1}, []),
    "gcfacgx-ineudif2": ({"gcfacgx": 1.1, "ineudif": 2}, []),
    "gcfacgx-ineudif3": ({"gcfacgx": 1.1, "ineudif": 3}, []),
    "diffgas-gcfacgx-ineudif0": (dict(DIFFGAS, gcfacgx=1.1, ineudif=0), []),
    "diffgas-gcfacgx-ineudif1": (dict(DIFFGAS, gcfacgx=1.1, ineudif=1), []),
    "diffgas-gcfacgx-ineudif3": (dict(DIFFGAS, gcfacgx=1.1, ineudif=3), []),
}


@pytest.mark.parametrize("case", list(FACE_CASES))
def test_face_form(case, tmp_path):
    """At face 16 of the closed core rows (iy = 1..4) the fluxes and their coefficients take the interior form: equal
    to 1e-12 to a second pandf at the same state with ixmnbcl = ixmxbcl = 0 (the code's own no-plate form), the
    per-ix flux limits flalfea, flalfia at their interior value (flalfe, flalfi) and isfeexpl0 = isfeixpl0 = 0. The
    atoms' per-ix flux-limit arrays (fgtdx, flalfgxa, flalfgxya, flalftgxa, flalfvgxa, flalfvgxya) keep their plate
    value in both (tracker T439). Also ex(16) = (phi(16) - phi(1))*gxf(16), the interior difference across the face."""
    pre, scale = FACE_CASES[case]
    r = run(tmp_path, "face_form", pre=dict(LIMITER, **pre), scale=scale)
    if case == "fqp_neg":
        assert r["fqp_sign"] == [-1.0] * 4, r["fqp_sign"]
    if case == "default":
        assert r["fqp_sign"] == [1.0] * 4, r["fqp_sign"]
        assert r["ex"] == pytest.approx(r["ex_formula"], rel=1e-12), r
    # ex: compared only with isphion = 0, where calc_friction computes it; else convert.m's reset of ex(ixrb) to
    # ex(ixrb-1) asks iysptrx < ny, not ixmxbcl, so the no-plate evaluation still resets it (the formula above).
    bad = {k: v for k, v in r["diff"].items() if v > 1e-12 and (k != "ex" or case == "isphion0")}
    assert bad == {}, bad


def test_exunif_rows(tmp_path):
    """With isexunif = 1 the potential rows of cells 1 and 16 of the closed core rows are the interior ones,
    resphi/(vol*temp0): no uniform-field plate row (pandf.m, both plate routines)."""
    r = run(tmp_path, "exunif_rows", pre=dict(LIMITER, isexunif=1))
    for ix, iy, got, want in r["rows"]:
        assert got == pytest.approx(want, rel=1e-12), (ix, iy, got, want)


# The cases where closed_face is false at every row: its row test must not be too wide. 'annulus': the generated
# annulus (no plates, ixmxbcl = 0; its own closing face is tracker T445); 'core-only': iysptrx = ny; 'fixed':
# isfixrb = 1; 'slab': slab_phi's deck without legs (mhdgeo = -1), whose rows close on themselves too.
SCOPE_CASES = {
    "annulus": ("limiter_d", {"gengrid": 1, "dthlim": 1e-3}, True),
    "core-only": ("limiter_d", {"islimon": 0, "nyomitmx": 6}, False),
    "fixed": ("limiter_d", {"islimon": 1, "islbcn": 3, "isfixrb[0]": 1}, False),
    "slab": ("slab_phi", {"nxleg[0,0]": 0, "nxleg[0,1]": 0}, False),
}


@pytest.mark.parametrize("case", list(SCOPE_CASES))
def test_scope(case, tmp_path):
    """Where closed_face is false the plate code is unchanged: up(nx, iy) of the core rows gets no time term (the
    flag difference is 0) while up(nx-1, iy) does. restart = 0, one exmain without a Newton step, ylodt shifted."""
    family, pre, own_cwd = SCOPE_CASES[case]
    r = run(tmp_path, "scope", pre=pre, state="restart0", dtreal=1e-4, family=family,
            cwd=tmp_path if own_cwd else None)
    assert r["flag_nx"] == [0.0] * r["iysptrx"], r
    assert all(x != 0.0 for x in r["flag_nxm1"]), r
