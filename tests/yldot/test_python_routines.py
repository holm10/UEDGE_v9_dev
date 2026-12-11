"""The Python declarations of bouncon, resid and EvalDumpJac match their Fortran arguments (tracker T420).

Forthon builds a routine's Python wrapper from its line in the .v file and never compares it with the Fortran. Before
T420, bbb.bouncon had an argument the Fortran lacks (its call overwrote yl), bbb.resid lacked cj, so every later
argument was shifted, and ppp.EvalDumpJac declared one argument of four; bbb.poteneq and ppp.Make2DChunks had no
external Fortran routine at all and crashed (both removed, owner, 2026-12-10). d_only's deck and reference state, one
exmain that stops after its first evaluation (ftol = 1e50), then the calls, in one fresh process under a hard timeout;
HOME in its own directory (no .uedgerc.py). Each step prints its own result, so a crash shows which call made it.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent
FAMILY = SUITE / "families" / "d_only"
TIMEOUT_S = 120  # takes about 2 s (macOS arm64, T420)

DECK = '''import json, os, sys
job = json.loads(sys.argv[1])
os.chdir("fam")
import numpy as np
exec(compile(open("input.py").read(), "input.py", "exec"), {"__name__": "__family_input__"})
from uedge import bbb, com, ppp, aph, api
from uedge.hdf5 import hdf5_restore
com.iprint = 0
aph.aphdir = api.apidir = job["data"]
bbb.allocate()
hdf5_restore("reference_state.h5")
bbb.restart = 1
bbb.ftol = 1e50
bbb.dtreal = 1e20
bbb.exmain()
neq = int(bbb.neq)
y = np.array(bbb.yl[:neq + 2])

def out(name, **kw):
    print("RES " + json.dumps(dict(kw, name=name)), flush=True)

def call(f, *args):
    try:
        f(*args)
    except TypeError as e:
        return str(e) or "TypeError"
    return None

def rhs(f, *lead):
    o = np.zeros(neq + 2)
    f(*lead, neq, 0.0, y.copy(), o)
    return o[:neq].copy()

out("names", present=[n for p, n in ((bbb, "poteneq"), (ppp, "Make2DChunks")) if hasattr(p, n)])

# bouncon: every row it writes is the one pandf ends with
full = rhs(bbb.pandf, -1, -1)
unset = 7.25e300
o = np.full(neq + 2, unset)
err = call(bbb.bouncon, neq, o)
rows = np.where(o[:neq] != unset)[0]
out("bouncon", error=err, written=len(rows), equal=int((o[rows] == full[rows]).sum()),
    three_args=call(bbb.bouncon, neq, y.copy(), np.zeros(neq + 2)) if err is None else None)

# resid: the RHS, minus yldot in the rows of no guard cell and not of the potential (res_algeb, bbb/oderhs.m)
rhsval = rhs(bbb.ffun)
alg = np.array([ix in (0, com.nx + 1) or iy in (0, com.ny + 1) or (bbb.isphionxy[ix, iy] == 1 and
                bbb.idxphi[ix, iy] == iv + 1) for iv, (ix, iy) in enumerate(np.array(bbb.igyl[:neq, :2]))])
res = {}
for v in (0.0, 1.0):
    d, yy = np.full(neq + 2, unset), y.copy()
    ires = np.zeros(1, dtype=int)
    err = call(bbb.resid, 0.0, yy, np.full(neq + 2, v), 1.0, d, ires, np.zeros(1), np.array([neq]))
    res[v] = d[:neq]
    if err is not None:
        break
out("resid", error=err, ires=int(ires[0]), yl_kept=bool((yy == y).all()), neq=neq, differential=int((~alg).sum()),
    rhs_rows=int((res[0.0] == rhsval).sum()),
    minus_yldot=int((res[1.0] == rhsval - 1.0)[~alg].sum()) if 1.0 in res else -1,
    kept=int((res[1.0] == rhsval)[alg].sum()) if 1.0 in res else -1)

# EvalDumpJac: the file's column neq/2 is the finite difference of pandf (yl(neq + 1) = 1: no time step)
yy = y.copy()
yy[neq] = 1.0
f0 = rhs(bbb.pandf, -1, -1)
err = call(ppp.EvalDumpJac, "jac.txt", neq, yy, np.append(f0, [0.0, 0.0]))
got = dict(error=err)
if err is None:
    a = np.loadtxt("jac.txt")
    col = neq//2
    dyl = 1e-6*abs(y[col])
    yp = y.copy()
    yp[col] += dyl
    f1 = np.zeros(neq + 2)
    bbb.pandf(-1, -1, neq, 0.0, yp, f1)
    hand = (f1[:neq] - f0)/dyl
    inf = a[a[:, 2] == col + 1]
    filed = np.zeros(neq)
    filed[inf[:, 0].astype(int) - 1] = inf[:, 3]
    got.update(entries=len(a), cols=int(a.shape[1]), rows=[int(a[:, 0].min()), int(a[:, 0].max())], neq=neq,
               finite=bool(np.isfinite(a).all()), yl_kept=bool((yy[:neq] == y[:neq]).all()),
               nonzero=len(inf), diff=float(np.abs(filed - hand).max()/np.abs(hand).max()))
out("EvalDumpJac", **got)
'''


@pytest.fixture(scope="module")
def child(tmp_path_factory):
    home = tmp_path_factory.mktemp("python_routines")
    (home / "fam").mkdir()
    for f in ("input.py", "gridue", "reference_state.h5"):
        shutil.copy(FAMILY / f, home / "fam" / f)
    job = {"data": str(SUITE / "data")}
    try:
        p = subprocess.run([sys.executable, "-I", "-c", DECK, json.dumps(job)], cwd=home, capture_output=True,
                           text=True, errors="replace", timeout=TIMEOUT_S,
                           env=dict(os.environ, HOME=str(home), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("no result after {} s".format(TIMEOUT_S))
    res = [json.loads(x[4:]) for x in p.stdout.splitlines() if x.startswith("RES ")]
    return {r["name"]: r for r in res}, "exit {}\n{}".format(p.returncode, (p.stdout + p.stderr)[-2000:])


def step(child, name):
    res, text = child
    assert name in res, "no result for {}: {}".format(name, text)
    return res[name]


def test_routines_without_fortran_are_gone(child):
    """bbb.poteneq and ppp.Make2DChunks crashed the process when called."""
    assert step(child, "names")["present"] == []


def test_bouncon(child):
    r = step(child, "bouncon")
    assert r["error"] is None, r
    assert r["written"] > 0 and r["equal"] == r["written"], r
    assert r["three_args"], r  # yl is no argument: a call that passes it is refused, not run


def test_resid(child):
    r = step(child, "resid")
    assert r["error"] is None and r["ires"] == 0 and r["yl_kept"], r
    assert 0 < r["differential"] < r["neq"], r
    assert r["rhs_rows"] == r["neq"], r
    assert r["minus_yldot"] == r["differential"] and r["kept"] == r["neq"] - r["differential"], r


def test_evaldumpjac(child):
    r = step(child, "EvalDumpJac")
    assert r["error"] is None, r
    assert r["cols"] == 4 and r["rows"] == [1, r["neq"]] and r["finite"] and r["yl_kept"], r
    assert r["nonzero"] > 0 and r["diff"] < 1e-4, r  # the same column by hand, to the finite difference's error
