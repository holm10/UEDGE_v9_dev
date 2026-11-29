"""Setup refuses neighbour indices outside the arrays (tracker T226).

On the generated slab with com.isgrdsym = 0 the cut sits at ixpt1 = -1. With iysptrx1 > 0 (nycore >= 1) and neither
isfixlb nor isfixrb = 2, set_indirect_address wired ixm1(ixpt2+1, iy <= iysptrx1) to -1 and ixp1(ixpt2, ...) into the
left guard cell: nphygeo read angfx(-1) and walsor's wall walk never ended (exmain hung). Since T226 the setup stops
with an xerrab that names the condition. Each case runs the T226 reproducer in a fresh process under a hard timeout,
since a Fortran loop never returns to Python; HOME in tmp_path (no .uedgerc.py), the synthetic rate files of
tests/yldot/data. The controls (isfixlb = 2, the half-space problem; nycore = 0, no cut) still run.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent
DATA = SUITE / "data"
TIMEOUT_S = 120  # a case takes 1-2 s (macOS arm64, T226)

DECK = '''import json, sys
job = json.loads(sys.argv[1])
from uedge import bbb, com, grd, aph, api
com.iprint = 0
aph.aphdir = api.apidir = job["data"]
com.nhsp = 2; bbb.ziin[1] = 0.; bbb.isupgon[0] = 1; bbb.isngon[0] = 0
bbb.ineudif = 2; com.istabon = 10
bbb.isnion = 1; bbb.isupon = 1; bbb.isteon = 1; bbb.istion = 1; bbb.isphion = 0
bbb.ngrid = 1; bbb.mhdgeo = -1; bbb.gengrid = 1
grd.radx = 4.5e-2; grd.rad0 = 0.; grd.radm = -5.0e-4; grd.alfyt = -2.5
grd.za0 = 0.; grd.zaxpt = 1.0; grd.zax = 1.5; grd.alfxt = 5.5
grd.btfix = 2.; grd.bpolfix = .2
com.nxleg[0, 0] = 0; com.nxcore[0, 0] = 0; com.nxcore[0, 1] = 8; com.nxleg[0, 1] = 24
com.nycore[0] = job["nycore"]; com.nysol[0] = 16; com.isgrdsym = 0
bbb.isfixlb[0] = job["isfixlb"]
bbb.ncore = 2e19; bbb.isnicore = 1; bbb.iflcore = 1; bbb.pcoree = 1e5; bbb.pcorei = 1e5
bbb.recycp = 0.99; bbb.ftol = 1e30; bbb.restart = 0
bbb.allocate()
try:
    bbb.exmain()
except RuntimeError as e:
    print("REFUSED " + str(e), flush=True)
    raise SystemExit(3)
print("RAN ixm1_min={} ixp1_max={} nx={}".format(int(bbb.ixm1.min()), int(bbb.ixp1.max()), int(com.nx)), flush=True)
'''


def run_deck(isfixlb, nycore, tmp_path):
    job = {"data": str(DATA), "isfixlb": isfixlb, "nycore": nycore}
    try:
        return subprocess.run([sys.executable, "-I", "-c", DECK, json.dumps(job)], cwd=tmp_path, capture_output=True,
                              text=True, errors="replace", timeout=TIMEOUT_S,
                              env=dict(os.environ, HOME=str(tmp_path), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("isfixlb = {}, nycore = {}: no result after {} s (the T226 hang)".format(isfixlb, nycore,
                                                                                           TIMEOUT_S))


@pytest.mark.parametrize("isfixlb", [0, 1])
def test_half_slab_cut_refused(isfixlb, tmp_path):
    p = run_deck(isfixlb, 1, tmp_path)
    out = p.stdout + p.stderr
    assert p.returncode == 3, out[-2000:]
    line = next(x for x in p.stdout.splitlines() if x.startswith("REFUSED "))
    assert "Error in subroutine set_indirect_address:" in line, line
    assert "ixpt1=-1" in line and "iysptrx1=1" in line, line
    assert "isfixlb = 2" in line, line


@pytest.mark.parametrize("isfixlb, nycore", [(2, 1), (1, 0), (0, 0)])
def test_half_slab_runs(isfixlb, nycore, tmp_path):
    p = run_deck(isfixlb, nycore, tmp_path)
    out = p.stdout + p.stderr
    assert p.returncode == 0, out[-2000:]
    line = next(x for x in p.stdout.splitlines() if x.startswith("RAN "))
    vals = dict(kv.split("=") for kv in line.split()[1:])
    assert int(vals["ixm1_min"]) >= 0 and int(vals["ixp1_max"]) <= int(vals["nx"]) + 1, line
