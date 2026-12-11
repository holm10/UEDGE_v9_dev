"""The symmetry face of a half slab gets its own dxnog (tracker T428).

With com.isnonog = 1 and a symmetry point (isfixlb = 2 at ix = 0, isfixrb = 2 at ix = nx), bbb/geometry.m sets the
face's dxnog, the distance between its interpolation points, to 1/gxf. It took gxf from the closed X-point cut face
(ix = ixpt2(1) or ixpt1(1)) instead of its own, so on slab_fixlb2 the distance came out 1.82 times too large and
the nonorthogonal fluxes divided by it (gas, electron and ion energy, parallel viscosity) no longer cancelled
against the orthogonal part there. Both faces are orthogonal, so dxnog * gxf = 1 on each. One case per symmetry
point: the family's input.py (slab_fixlb2, slab_fixrb2) with com.isnonog = 1, run in a fresh process under a hard
timeout (no state is read: restart = 0, ftol = 1e30), HOME in tmp_path (no .uedgerc.py), the synthetic rate files of
tests/yldot/data.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent
DATA = SUITE / "data"
TIMEOUT_S = 180  # a case takes a few seconds (macOS arm64)

DECK = '''import json, os, sys
job = json.loads(sys.argv[1])
os.chdir("fam")
exec(compile(open("input.py").read(), "input.py", "exec"), {"__name__": "__family_input__"})
from uedge import bbb, com, aph, api
import numpy as np
com.iprint = 0
aph.aphdir = api.apidir = job["data"]
com.isnonog = 1
bbb.restart = 0
bbb.ftol = 1e30
bbb.allocate()
try:
    bbb.exmain()
except RuntimeError as e:
    print("REFUSED " + str(e).replace("\\n", " "), flush=True)
    raise SystemExit(3)
lb, rb = int(bbb.isfixlb[0]), int(bbb.isfixrb[0])
ix2 = 0 if lb == 2 else int(com.nx)                       # the symmetry face
ixc = int(com.ixpt2[0]) if lb == 2 else int(com.ixpt1[0])  # the closed cut face
prod = np.asarray(com.dxnog) * np.asarray(com.gxf)
print("SYMFACE " + json.dumps({"isfixlb": lb, "isfixrb": rb, "ix2": ix2, "ixc": ixc, "nx": int(com.nx),
                               "sym": prod[ix2, :].tolist(), "cut": prod[ixc, 0:int(com.iysptrx1[0]) + 2].tolist()}),
      flush=True)
'''


@pytest.mark.parametrize("family", ["slab_fixlb2", "slab_fixrb2"])
def test_symmetry_face_dxnog_is_inverse_gxf_of_its_own_face(tmp_path, family):
    (tmp_path / "fam").mkdir()
    for f in (SUITE / "families" / family).iterdir():
        if f.name == "input.py" or f.name.startswith("gridue"):
            shutil.copy(f, tmp_path / "fam" / f.name)
    job = {"data": str(DATA)}
    try:
        p = subprocess.run([sys.executable, "-I", "-c", DECK, json.dumps(job)], cwd=tmp_path, capture_output=True,
                           text=True, errors="replace", timeout=TIMEOUT_S,
                           env=dict(os.environ, HOME=str(tmp_path), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("{}: no result after {} s".format(family, TIMEOUT_S))
    out = p.stdout + p.stderr
    assert p.returncode == 0, out[-2000:]
    res = json.loads(next(x for x in p.stdout.splitlines() if x.startswith("SYMFACE "))[len("SYMFACE "):])
    # the case is the one it names: isfixlb = 2 (face ix = 0) or isfixrb = 2 (face ix = nx)
    if family == "slab_fixlb2":
        assert (res["isfixlb"], res["ix2"]) == (2, 0), res
    else:
        assert (res["isfixrb"], res["ix2"]) == (2, res["nx"]), res
    # the symmetry face: dxnog = 1/gxf of its own face in every row, as the cut face's own line sets it
    assert res["sym"] == pytest.approx([1.0] * len(res["sym"]), rel=1e-12), res["sym"]
    assert res["cut"] == pytest.approx([1.0] * len(res["cut"]), rel=1e-12), res["cut"]
