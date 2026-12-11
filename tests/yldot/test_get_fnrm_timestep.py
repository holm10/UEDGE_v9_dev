"""The time term on boundary-condition rows, and bbb.get_fnrm (tracker T136).

AIUE-254's D1 (owner, kept by T136 (b)): with isbcwdt = 0, add_timestep (bbb/pandf.m) adds neither the time term
-(yl - ylodt)/dtuse nor the (1 - fdt*xy) factor to an algebraic row (iseqalg = 1): the guard cells and the internal
boundary-condition rows (cuts, limiter, symmetry) stay enforced; physics rows take both. T136 (c): get_fnrm(dt)
returns the norm nksol sees for that step with model_dt = 0, so it applies set_dt's rule (bbb/oderhs.m): dtuse = dt,
and 1e20 on the algebraic rows when isbcwdt = 0.

Each case runs the generated 16 x 10 limiter annulus of test_limiter_setup.py (com.islimon = 1, ix_lim = 8), whose
limiter surface ix_lim, ix_lim + 1 is a column of algebraic rows inside 1..nx, in a fresh process under a hard
timeout; HOME in tmp_path (no .uedgerc.py), the synthetic rate files of tests/yldot/data. These checks are not a
judged yldot run: the coverage check defers get_fnrm's lines to tracker T385.

T249 (docs/physics_specs/T249-limiter-conservative-pair-bc.md, 3.2, 8.2 V14): set_dt's rule, shared by set_dt and
get_fnrm, keeps dtuse = dt on the islbcn = 3 merged limiter-pair ni rows (ix_lim, iy < iy_lims), which carry their
own time term; T400 (docs/physics_specs/T400-limiter-pair-energy-gas-balance.md, 3.2, 8.2 V14) does the same for the
islbce = 3 te and islbci = 3 ti rows.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent
DATA = SUITE / "data"
TIMEOUT_S = 120  # a case takes a few seconds (macOS arm64)
DT = 1e-4
IX_LIM = 8       # the limiter surface's ix (com.ix_lim below); ix_lim and ix_lim + 1 are algebraic for iy = 1..ny
IY = 3           # a row inside the domain, below iy_lims
IX_PHYS = 4      # a physics cell inside the closed field lines

DECK = '''import json, sys
import numpy as np
job = json.loads(sys.argv[1])
from uedge import bbb, com, grd, aph, api
com.iprint = 0
aph.aphdir = api.apidir = job["data"]
com.nhsp = 2; bbb.ziin[1] = 0.; bbb.isupgon[0] = 1; bbb.isngon[0] = 0
bbb.ineudif = 2; com.istabon = 10
bbb.isnion = 1; bbb.isupon = 1; bbb.isteon = 1; bbb.istion = 1; bbb.isphion = 0
bbb.istgon[0] = 0
bbb.ngrid = 1; bbb.mhdgeo = 2; bbb.gengrid = 1; com.islimon = 1
com.nxleg[0, :] = 0; com.nxcore[0, 0] = 8; com.nxcore[0, 1] = 8
com.nycore[0] = 4; com.nysol[0] = 6
grd.dthlim = 1e-3
bbb.ncore = 2e19; bbb.isnicore = 1; bbb.iflcore = 1; bbb.pcoree = 1e5; bbb.pcorei = 1e5
bbb.recycp = 0.99; bbb.ftol = 1e30; bbb.restart = 0
bbb.allocate()
com.ix_lim = job["ix_lim"]
com.iy_lims = 5
bbb.islbcn = job["islbcn"]
bbb.islbce = bbb.islbci = job["energy"]
bbb.exmain()
neq = int(bbb.neq)
bbb.isbcwdt = job["isbcwdt"]
yl = np.array(bbb.yl[:neq])
ylodt = yl - 1e-3*np.abs(yl) - 1e-8
bbb.ylodt[:neq] = ylodt
bbb.yl[neq] = -1.0                       # yl(neq+1) < 0: a call from nksol, so pandf adds the time term
for name, (ix, iy, val) in job["fdttexy"].items():
    bbb.fdttexy[ix, iy] = val
dtreal = float(bbb.dtreal)
r_inf = float(bbb.get_fnrm(1e20)); yd_inf = np.array(bbb.yldot[:neq])
r_dt = float(bbb.get_fnrm(job["dt"])); yd_dt = np.array(bbb.yldot[:neq]); dtuse = np.array(bbb.dtuse[:neq])
sfscal = np.array(bbb.sfscal[:neq])
iv = {name: int(bbb.idxte[ix, iy]) - 1 for name, (ix, iy) in job["cells"].items()}
ilim, nisp = int(com.ix_lim), int(com.nisp)
pair = [(iy, s) for iy in range(1, min(int(com.ny), int(com.iy_lims) - 1) + 1) for s in range(nisp)]
def pair_rows(ix):
    iv = [bbb.idxn[ix, iy, s] for iy, s in pair]
    if job["energy"] == 3:
        iv += [i[ix, iy] for i in (bbb.idxte, bbb.idxti) for iy in sorted({iy for iy, s in pair})]
    return [int(i) - 1 for i in iv]


out = {
    "merged": pair_rows(ilim),
    "copy": pair_rows(ilim + 1),
    "neq": neq,
    "alg": [int(x) for x in np.nonzero(np.asarray(bbb.iseqalg[:neq]) == 1)[0]],
    "iv": iv,
    "yd_inf": yd_inf.tolist(), "yd_dt": yd_dt.tolist(), "dtuse": dtuse.tolist(),
    "dterm": ((yl - ylodt)/job["dt"]).tolist(),
    "r_dt": r_dt, "norm_dt": float(np.sqrt(np.sum((yd_dt*sfscal)**2))),
    "dtreal_before": dtreal, "dtreal_after": float(bbb.dtreal),
}
print("RESULT " + json.dumps(out), flush=True)
'''


def run_case(tmp_path, isbcwdt=0, fdttexy=None, islbcn=2, energy=2):
    job = {"data": str(DATA), "ix_lim": IX_LIM, "isbcwdt": isbcwdt, "dt": DT, "fdttexy": fdttexy or {},
           "islbcn": islbcn, "energy": energy,
           "cells": {"bc": [IX_LIM, IY], "bc1": [IX_LIM + 1, IY], "phys": [IX_PHYS, IY]}}
    try:
        p = subprocess.run([sys.executable, "-I", "-c", DECK, json.dumps(job)], cwd=tmp_path, capture_output=True,
                           text=True, errors="replace", timeout=TIMEOUT_S,
                           env=dict(os.environ, HOME=str(tmp_path), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("{}: no result after {} s".format(job, TIMEOUT_S))
    line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert p.returncode == 0 and line is not None, (p.stdout + p.stderr)[-2000:]
    return json.loads(line[len("RESULT "):])


def test_get_fnrm_algebraic_rows_isbcwdt0(tmp_path):
    """isbcwdt = 0: no time term on the algebraic rows, the time term on the others, dtuse as set_dt sets it."""
    r = run_case(tmp_path)
    alg = set(r["alg"])
    iv = r["iv"]
    assert iv["bc"] in alg and iv["bc1"] in alg and iv["phys"] not in alg  # the case has internal BC rows
    assert all(r["yd_dt"][i] == r["yd_inf"][i] for i in alg)             # bitwise: the row is not touched
    i = iv["phys"]
    assert r["yd_dt"][i] == pytest.approx(r["yd_inf"][i] - r["dterm"][i], rel=1e-12)
    assert r["dterm"][i] != 0.0
    assert all(r["dtuse"][i] == 1e20 for i in alg)                         # set_dt's rule (T136 (c))
    assert all(r["dtuse"][i] == DT for i in range(r["neq"]) if i not in alg)
    assert r["r_dt"] == pytest.approx(r["norm_dt"], rel=1e-13)            # ||yldot*sfscal|| (sum order differs)
    assert r["dtreal_after"] == r["dtreal_before"]                        # get_fnrm restores dtreal


def test_fdt_on_internal_bc_row_isbcwdt0(tmp_path):
    """fdt*xy != 0 acts on a physics row only: the internal BC row stays enforced (AIUE-254 D1, T136 (b))."""
    base = run_case(tmp_path)
    r = run_case(tmp_path, fdttexy={"bc": [IX_LIM, IY, 0.5], "phys": [IX_PHYS, IY, 0.5]})
    ib, ip = r["iv"]["bc"], r["iv"]["phys"]
    assert r["yd_dt"][ib] == base["yd_dt"][ib] == r["yd_inf"][ib]
    assert r["yd_dt"][ip] == pytest.approx(0.5*r["yd_inf"][ip] - r["dterm"][ip], rel=1e-12)
    assert r["yd_dt"][ip] != pytest.approx(base["yd_dt"][ip], rel=1e-6)


def test_get_fnrm_algebraic_rows_isbcwdt1(tmp_path):
    """isbcwdt = 1 (the counterpart): dtuse = dt everywhere and the internal BC row takes the time term and fdt."""
    r = run_case(tmp_path, isbcwdt=1, fdttexy={"bc": [IX_LIM, IY, 0.5]})
    ib = r["iv"]["bc"]
    assert ib in set(r["alg"])
    assert all(d == DT for d in r["dtuse"])
    assert r["yd_dt"][ib] == pytest.approx(0.5*r["yd_inf"][ib] - r["dterm"][ib], rel=1e-12)


@pytest.mark.parametrize("energy, nrows", [(2, 8), (3, 16)])        # iy = 1..4: ni[1], ni[2], and te, ti
def test_get_fnrm_merged_rows_islbcn3(energy, nrows, tmp_path):
    """V14 (T249; the energy rows with islbce = islbci = 3, T400): with islbcn = 3 get_fnrm keeps dtuse = dt on the
    merged limiter-pair ni rows (and te, ti rows), whose own time term
    then enters the norm; every other algebraic row, the ix_lim + 1 copy rows included, keeps 1e20 and is untouched.
    With islbcn = 2 every algebraic row's is 1e20 (test_get_fnrm_algebraic_rows_isbcwdt0)."""
    r = run_case(tmp_path, islbcn=3, energy=energy)
    alg, merged = set(r["alg"]), set(r["merged"])
    assert len(merged) == nrows
    assert merged and merged <= alg and set(r["copy"]) <= alg
    assert all(r["dtuse"][i] == DT for i in merged)
    assert all(r["dtuse"][i] == 1e20 for i in alg - merged)
    assert all(r["dtuse"][i] == DT for i in range(r["neq"]) if i not in alg)
    for i in merged:                                  # T = (ni - n_old)/(n0*dt), (1.5*nnorm*te/ennorm - ylodt)/dt
        assert r["dterm"][i] != 0.0
        assert r["yd_dt"][i] == pytest.approx(r["yd_inf"][i] - r["dterm"][i], rel=1e-12,
                                              abs=1e-12 * abs(r["dterm"][i]))
    assert all(r["yd_dt"][i] == r["yd_inf"][i] for i in alg - merged)    # bitwise: those rows are not touched
    assert r["r_dt"] == pytest.approx(r["norm_dt"], rel=1e-13)
