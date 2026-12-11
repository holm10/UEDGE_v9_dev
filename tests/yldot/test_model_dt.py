"""Every differential row gets its own cell's time step for model_dt = 4-6 (tracker T414).

For model_dt >= 4, set_dt (bbb/oderhs.m) sets each row's step dtuse from its cell's dtoptx: 4 is
dtreal*dtoptx/(dtreal + dtoptx), 5 is dtoptx, 6 is sqrt(dtreal*dtoptx); algebraic rows get 1e20. Before T414 its ti
block was empty, so every ti row kept 1e20, and the ng and tg blocks assigned outside their if, so a cell with those
equations off overwrote the step of the row indexed last, one of the cell before it. No stored run sets model_dt
(T425). d_mols_tg's deck and reference state (it evolves ti, two gas densities and tg), one exmain that stops after
its first evaluation (ftol = 1e50), in a fresh process under a hard timeout; HOME in tmp_path (no .uedgerc.py).
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent
FAMILY = SUITE / "families" / "d_mols_tg"
TIMEOUT_S = 120  # a case takes about 2 s (macOS arm64, T414)

DECK = '''import json, os, sys
job = json.loads(sys.argv[1])
os.chdir("fam")
import numpy as np
exec(compile(open("input.py").read(), "input.py", "exec"), {"__name__": "__family_input__"})
from uedge import bbb, com, aph, api
from uedge.hdf5 import hdf5_restore
com.iprint = 0
aph.aphdir = api.apidir = job["data"]
bbb.allocate()
hdf5_restore("reference_state.h5")
bbb.restart = 1
if job["off"]:  # every equation off in one cell
    for n in ("isnioffxy", "isupoffxy", "isteoffxy", "istioffxy", "isngoffxy", "istgoffxy", "isphioffxy"):
        getattr(bbb, n)[tuple(job["off"])] = 1
bbb.ftol = 1e50
bbb.dtreal = 1e-6
bbb.model_dt = job["model_dt"]
bbb.exmain()
neq, dt = int(bbb.neq), float(bbb.dtreal)
step = {4: lambda x: dt*x/(dt + x), 5: lambda x: x, 6: lambda x: np.sqrt(dt*x)}[job["model_dt"]]
eqs = {"ni": ("idxn", "isnionxy"), "up": ("idxu", "isuponxy"), "te": ("idxte", "isteonxy"),
       "ti": ("idxti", "istionxy"), "ng": ("idxg", "isngonxy"), "tg": ("idxtg", "istgonxy")}
rows, algebraic, wrong = {}, {}, {}
for eq, (idx, on) in eqs.items():
    idx, on = np.asarray(getattr(bbb, idx)), np.asarray(getattr(bbb, on))
    for cell in zip(*np.nonzero(on == 1)):
        iv = int(idx[cell]) - 1
        if not 0 <= iv < neq:
            continue
        alg = int(bbb.iseqalg[iv])
        n = algebraic if alg else rows
        n[eq] = n.get(eq, 0) + 1
        want = 1e20 if alg else float(step(bbb.dtoptx[cell[:2]]))
        if not abs(bbb.dtuse[iv] - want) <= 1e-12*want:
            wrong.setdefault(eq, []).append([[int(i) for i in cell], float(bbb.dtuse[iv]), want])
on_at = [int(np.asarray(getattr(bbb, on))[tuple(job["off"])].max()) for _, on in eqs.values()] if job["off"] else []
print("RES " + json.dumps({"rows": rows, "algebraic": algebraic, "wrong": wrong, "on_at": on_at}), flush=True)
'''


def run_deck(tmp_path, model_dt, off=None):
    (tmp_path / "fam").mkdir()
    for f in ("input.py", "gridue", "reference_state.h5"):
        shutil.copy(FAMILY / f, tmp_path / "fam" / f)
    job = {"data": str(SUITE / "data"), "model_dt": model_dt, "off": off}
    try:
        p = subprocess.run([sys.executable, "-I", "-c", DECK, json.dumps(job)], cwd=tmp_path, capture_output=True,
                           text=True, errors="replace", timeout=TIMEOUT_S,
                           env=dict(os.environ, HOME=str(tmp_path), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("{}: no result after {} s".format(job, TIMEOUT_S))
    res = [x[4:] for x in p.stdout.splitlines() if x.startswith("RES ")]
    assert p.returncode == 0 and len(res) == 1, (p.stdout + p.stderr)[-2000:]
    return json.loads(res[0])


def report(wrong):
    return "\n".join("{}: {} wrong rows, the first three [cell, dtuse, its step]: {}".format(eq, len(w), w[:3])
                     for eq, w in wrong.items())


@pytest.mark.parametrize("model_dt", [4, 5, 6])
def test_every_row_has_its_cells_time_step(tmp_path, model_dt):
    r = run_deck(tmp_path, model_dt)
    assert set(r["rows"]) == {"ni", "up", "te", "ti", "ng", "tg"} and r["rows"]["ti"] > 0, r["rows"]
    assert sum(r["algebraic"].values()) > 0, r["algebraic"]
    assert not r["wrong"], report(r["wrong"])


@pytest.mark.parametrize("model_dt", [4, 5, 6])
def test_a_cell_switched_off_leaves_its_neighbours_steps(tmp_path, model_dt):
    """Cell (4, 3) solves no equation: the cell before it, (3, 3), keeps its own step in every row."""
    r = run_deck(tmp_path, model_dt, off=[4, 3])
    assert r["on_at"] == [0]*6, r["on_at"]  # the cell is really off
    assert not {eq: w for eq, w in r["wrong"].items() if eq != "ti"}, report(r["wrong"])
    assert not r["wrong"], report(r["wrong"])
