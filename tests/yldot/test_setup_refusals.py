"""A half slab with a core runs with its X-point cut closed (trackers T226, T230).

On the generated slab with com.isgrdsym = 0 the cut sits at ixpt1 = -1 (the left half of a symmetric slab). With
iysptrx1 > 0 (nycore >= 1) and neither isfixlb nor isfixrb = 2, set_indirect_address wired ixm1(ixpt2+1, iy <=
iysptrx1) to -1 and ixp1(ixpt2, ...) into the left guard cell: nphygeo read angfx(-1) and walsor's wall walk never
ended (exmain hung). T226 made the setup stop there; since T230 the cut is a no-flux plane for every isfix value
(the half slab is wired as singly connected, the cut's up rows are algebraic up = 0, uug = 0 there, its x-face
geometry reset and its sx scaled down), and its mirror (ixpt2 > nx, the right half) the same. Shapes: left 1
(nxleg[0,1] = 24) and left 2 (nxleg[0,1] = 0, the cut is the right boundary) on T226's generated deck with isfixlb
0/1/2; mirror 1 (slab_fixrb2's deck and gridue) and mirror 2 (the same with com.nxomit = 24: ixpt1 = 0, ixpt2 = nx+1)
with isfixrb 0/1/2; each with isnonog 0 and 1. Mirror 2 runs with isphion = 0: with isphion = 1 its left plate te
row on a core row, te(0,1), has a zero Jacobian row (the base too; deferred to T390). Each case runs in a fresh
process under a hard timeout (a Fortran loop never returns to Python); HOME in its own directory (no .uedgerc.py),
the synthetic rate files of tests/yldot/data, isnfmiy = 0 (T243). The no-core controls (nycore = 0, no cut) still run.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

SUITE = Path(__file__).resolve().parent
DATA = SUITE / "data"
MIRROR_FAMILY = SUITE / "families" / "slab_fixrb2"
TIMEOUT_S = 120  # a case takes 1-3 s (macOS arm64, T230)
SHAPES = ("left1", "left2", "mirror1", "mirror2")

DECK = '''import json, os, shutil, sys
job = json.loads(sys.argv[1])
import numpy as np
if job["shape"].startswith("left"):
    from uedge import bbb, com, grd, aph, api
    com.nhsp = 2; bbb.ziin[1] = 0.; bbb.isupgon[0] = 1; bbb.isngon[0] = 0
    bbb.ineudif = 2; com.istabon = 10
    bbb.isnion = 1; bbb.isupon = 1; bbb.isteon = 1; bbb.istion = 1; bbb.isphion = 0
    bbb.ngrid = 1; bbb.mhdgeo = -1; bbb.gengrid = 1
    grd.radx = 4.5e-2; grd.rad0 = 0.; grd.radm = -5.0e-4; grd.alfyt = -2.5
    grd.za0 = 0.; grd.zaxpt = 1.0; grd.zax = 1.5; grd.alfxt = 5.5
    grd.btfix = 2.; grd.bpolfix = .2
    com.nxleg[0, 0] = 0; com.nxcore[0, 0] = 0; com.nxcore[0, 1] = 8
    com.nxleg[0, 1] = 0 if job["shape"] == "left2" else 24
    com.nycore[0] = job["nycore"]; com.nysol[0] = 16; com.isgrdsym = 0
    bbb.isfixlb[0] = job["isfix"]
    bbb.isfixrb[0] = job["isfixrb"]
    bbb.ncore = 2e19; bbb.isnicore = 1; bbb.iflcore = 1; bbb.pcoree = 1e5; bbb.pcorei = 1e5
    bbb.recycp = 0.99
else:
    os.makedirs("fam")
    for f in ("input.py", "gridue.hdf5"):
        shutil.copy(os.path.join(job["family"], f), os.path.join("fam", f))
    os.chdir("fam")
    exec(compile(open("input.py").read(), "input.py", "exec"), {"__name__": "__family_input__"})
    from uedge import bbb, com, aph, api
    bbb.isfixrb[0] = job["isfix"]
    if job["shape"] == "mirror2":
        com.nxomit = 24
        bbb.isphion = 0
com.iprint = 0
aph.aphdir = api.apidir = job["data"]
com.isnonog = job["isnonog"]
bbb.isnfmiy = 0
bbb.restart = 0
bbb.ftol = 1e30
bbb.allocate()
try:
    bbb.exmain()
except RuntimeError as e:
    print("REFUSED " + str(e).replace("\\n", " "), flush=True)
    raise SystemExit(3)
nx, ny = int(com.nx), int(com.ny)
out = dict(nx=nx, ny=ny, ixpt1=int(com.ixpt1[0]), ixpt2=int(com.ixpt2[0]), iysptrx1=int(com.iysptrx1[0]),
           ixm1=np.array(bbb.ixm1).tolist(), ixp1=np.array(bbb.ixp1).tolist())
if job["nycore"] > 0:
    left = job["shape"].startswith("left")
    ixc = out["ixpt2"] if left else out["ixpt1"]
    iyc = int(com.iysptrx2[0]) if left else out["iysptrx1"]
    neq = int(bbb.neq)
    yl = bbb.yl
    yl[neq] = 1.0; yl[neq + 1] = 0.0
    f = np.zeros_like(np.asarray(bbb.yldot))
    bbb.pandf(-1, -1, neq, 0.0, yl, f)
    idxu = np.array(bbb.idxu) - 1
    uson = np.array(bbb.isuponxy)
    nurlxu, vpnorm = float(bbb.nurlxu), float(bbb.vpnorm)
    rows = [(iy, ifld, int(idxu[ixc, iy, ifld])) for ifld in range(int(com.nusp))
            for iy in range(1 - int(bbb.iymnbcl), iyc + 1) if uson[ixc, iy, ifld] == 1]
    up = np.array(bbb.up)
    algebraic = all(f[iv] == nurlxu * (0. - up[ixc, iy, ifld]) / vpnorm for iy, ifld, iv in rows)
    # one cut up value perturbed: its row follows it
    iy0, ifld0, iv0 = rows[0]
    y0 = float(yl[iv0])
    yl[iv0] = y0 * 1.01 + 1e-3
    g = np.zeros_like(f)
    bbb.pandf(-1, -1, neq, 0.0, yl, g)
    up_p = float(bbb.up[ixc, iy0, ifld0])
    follows = bool(up_p != up[ixc, iy0, ifld0] and g[iv0] == nurlxu * (0. - up_p) / vpnorm)
    yl[iv0] = y0
    bbb.pandf(-1, -1, neq, 0.0, yl, g)  # the full evaluation at the state, as jac_calc has before its local ones
    # the local evaluations around the cut write the same cut rows as the full one (the work vector starts as a
    # sentinel, so a row left unwritten fails): yc = 3 (the ix window applies) and isjaccorall = 0 with yc = iyc
    local = []
    for xc in range(max(0, ixc - 1), min(nx + 1, ixc + 1) + 1):
        for yc, jac in ((3, None), (iyc, 0)):
            save = int(bbb.isjaccorall)
            if jac is not None:
                bbb.isjaccorall = jac
            w = np.full_like(f, 1e300)
            bbb.pandf(xc, yc, neq, 0.0, yl, w)
            bbb.isjaccorall = save
            local.append([xc, yc, all(bool(w[iv] == f[iv]) for _, _, iv in rows)])
    bbb.pandf(-1, -1, neq, 0.0, yl, np.zeros_like(f))
    sx = np.array(com.sx)
    geo = {k: np.array(getattr(com, k))[ixc:ixc + 2, 0:iyc + 2].tolist()
           for k in ("fxm", "fx0", "fxp", "fxmy", "fxpy")}
    geo.update({k: np.array(getattr(com, k))[ixc, 0:iyc + 2].tolist()
                for k in ("fym", "fy0", "fyp", "fymx", "fypx", "dxnog")})
    out.update(ixc=ixc, iyc=iyc, finite=bool(np.isfinite(f[:neq]).all()), nrows=len(rows), algebraic=algebraic,
               follows=follows, local=local, sx_ratio=float(np.max(sx[ixc, 0:iyc + 1]) / sx[ixc, iyc + 1]),
               uug=np.array(bbb.uug)[ixc, 0:iyc + 1, :].tolist(),
               isixcore=[i for i, v in enumerate(np.array(com.isixcore).tolist()) if v == 1], geo=geo,
               dxnog_face0=np.array(com.dxnog)[0].tolist(), dxnog_facenx=np.array(com.dxnog)[nx].tolist())
print("RESULT " + json.dumps(out), flush=True)
'''


def run_deck(shape, isfix, isnonog, tmp_path, nycore=1, isfixrb=0):
    """isfixrb: of a left shape (a mirror takes isfix as isfixrb)."""
    job = {"shape": shape, "isfix": isfix, "isnonog": isnonog, "nycore": nycore, "data": str(DATA),
           "family": str(MIRROR_FAMILY), "isfixrb": isfixrb}
    cwd = tmp_path / "{}-{}-{}-{}-{}".format(shape, isfix, isnonog, nycore, isfixrb)
    cwd.mkdir()
    try:
        p = subprocess.run([sys.executable, "-I", "-c", DECK, json.dumps(job)], cwd=cwd, capture_output=True,
                           text=True, errors="replace", timeout=TIMEOUT_S,
                           env=dict(os.environ, HOME=str(cwd), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("{} isfix = {}, isnonog = {}: no result after {} s (the T226 hang)".format(shape, isfix, isnonog,
                                                                                             TIMEOUT_S))
    out = p.stdout + p.stderr
    assert p.returncode == 0, "{} isfix = {}, isnonog = {}: {}".format(shape, isfix, isnonog, out[-2000:])
    return json.loads(next(x for x in p.stdout.splitlines() if x.startswith("RESULT "))[len("RESULT "):])


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    """Every shape x isfix 0/1/2 x isnonog 0/1, run once for the module (about a minute)."""
    tmp = tmp_path_factory.mktemp("half_slab")
    return {(s, f, n): run_deck(s, f, n, tmp) for s in SHAPES for f in (0, 1, 2) for n in (0, 1)}


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("isfix", [0, 1, 2])
@pytest.mark.parametrize("isnonog", [0, 1])
def test_half_slab_core_runs(results, shape, isfix, isnonog):
    r = results[(shape, isfix, isnonog)]
    nx, ixc, iyc = r["nx"], r["ixc"], r["iyc"]
    ixm1, ixp1 = np.array(r["ixm1"]), np.array(r["ixp1"])
    assert ixm1.min() >= 0 and ixp1.max() <= nx + 1
    assert r["iysptrx1"] == 1 and iyc == 1
    if shape.startswith("left"):
        assert (r["ixpt1"], r["ixpt2"], nx) == (-1, 8, 8 if shape == "left2" else 32)
        assert all(ixp1[ixc, iy] == ixc + 1 for iy in range(iyc + 1))  # not into the slab-cut guard cell 0
    else:
        assert (r["ixpt1"], r["ixpt2"], nx) == ((0, 9, 8) if shape == "mirror2" else (24, 33, 32))
        assert all(ixm1[ixc + 1, iy] == ixc for iy in range(iyc + 1))  # not into the guard cell nx+1
    assert r["finite"]
    assert r["nrows"] == 4 and r["algebraic"] and r["follows"]  # up = 0 at the cut, ions and atoms, iy 0..1
    assert all(ok for _, _, ok in r["local"]), r["local"]
    assert r["sx_ratio"] < 1e-9
    assert not np.any(np.array(r["uug"]))
    # isixcore by the code's rule ixpt1 < ix <= ixpt2 over 0..nx+1 (geometry.m), unchanged by T230
    assert r["isixcore"] == list(range(max(r["ixpt1"] + 1, 0), min(r["ixpt2"], nx + 1) + 1))


@pytest.mark.parametrize("shape", ["mirror1", "mirror2"])
def test_half_slab_isixcore_mirrors(results, shape):
    """isixcore of a mirror is the left shape's reflected, ix -> nx+1-ix (left 1: guard cell 0 included, as in
    slab_fixlb2)."""
    r, left = results[(shape, 0, 0)], results[("left" + shape[-1], 0, 0)]
    assert r["nx"] == left["nx"]
    assert sorted(r["nx"] + 1 - ix for ix in left["isixcore"]) == r["isixcore"]


@pytest.mark.parametrize("shape", SHAPES)
def test_half_slab_cut_geometry(results, shape):
    """With isnonog = 1 the cut face carries the same reset geometry for every isfix value (the isfix = 2 one); the
    slab-boundary face (0 on the left, nx on the right) of shape 1 is reset for isfix = 2 only."""
    ref = results[(shape, 2, 1)]["geo"]
    for isfix in (0, 1):
        assert results[(shape, isfix, 1)]["geo"] == ref, isfix
    if shape.endswith("1"):
        face = "dxnog_face0" if shape.startswith("left") else "dxnog_facenx"
        for isfix in (0, 1):
            assert results[(shape, isfix, 1)][face] != results[(shape, 2, 1)][face], isfix


@pytest.mark.parametrize("isfixlb", [0, 1])
def test_no_core_runs(isfixlb, tmp_path):
    """Controls: nycore = 0, no cut."""
    r = run_deck("left1", isfixlb, 0, tmp_path, nycore=0)
    assert np.array(r["ixm1"]).min() >= 0 and np.array(r["ixp1"]).max() <= r["nx"] + 1


@pytest.mark.parametrize("shape", ["left1", "left2"])
@pytest.mark.parametrize("isfixlb", [1, 2])
def test_left_half_slab_isfixrb2(shape, isfixlb, tmp_path):
    """isfixrb = 2 on a left half slab: its right cut ixpt1 = -1 has no face in the mesh, so nothing is written there
    (T301's uug = 0 lines at ixpt1 are guarded by ixpt1 >= 0, as every other right-side cut site; unguarded they
    wrote uug(-1, ...), out of bounds and silent without -fcheck: review I1-B1). Runs, finite yldot, left cut closed.
    Run on a --checkbounds build it catches the write."""
    r = run_deck(shape, isfixlb, 0, tmp_path, isfixrb=2)
    assert (r["ixpt1"], r["iysptrx1"]) == (-1, 1)
    assert r["finite"]
    assert r["nrows"] == 4 and r["algebraic"] and r["follows"]
    assert not np.any(np.array(r["uug"]))
