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
