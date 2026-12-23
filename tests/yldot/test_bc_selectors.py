"""Out-of-range boundary-condition selectors stop in ueinit (tracker T122).

A selector value that pandf_boundary.m does not handle wrote no equation for its guard rows, and the run stopped
later with "Jacobian row = 0 for eqn iv = N", which names no input. Since T122, ueinit's chkbcsel (bbb/odesetup.m)
refuses such a value with xerrab, naming the variable, the cell or species and the allowed values, wherever its
equation is on; istglb/istgrb = 4 is refused for a gas without isupgon = 1 (no tg plate row then). One case per check,
and one gated-off case per kind of gate (the equation off, an inertial gas, the limiter off, a core cell for a PF
per-cell selector, ipsputt_e below ipsputt_s) that must run; and one sequence of three runs in a process (T400). T108
adds the sputtering ranges (ipsputt_s, ipsputt_e, isch_sput) and isch_sput = 0 where a sputchem call reads it, T410
the PF and outer wall density selectors isnwconiix and isnwconoix (the inertial atoms never read them). A refusal's
whole message is compared, so a wrong variable, index, value or list of allowed values fails (T418). Each case runs in
a fresh process under a hard timeout (a Fortran loop never returns to Python): the family's input.py, the case's PRE
settings, allocate, its value (a per-cell *ix array set alone needs ispfbcvsix or iswobcvsix = 1, else exmain's
allocate copies the scalar over it, as in the yldot sets), then exmain from restart = 0 with ftol = 1e30.
HOME in tmp_path (no .uedgerc.py), the synthetic rate files of tests/yldot/data.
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
TIMEOUT_S = 120  # a case takes about 1-2 s (macOS arm64, T122)

PER_CELL = {"istepfcix": "ispfbcvsix", "istipfcix": "ispfbcvsix", "iphibcwiix": "ispfbcvsix",
            "istgpfcix": "ispfbcvsix", "istewcix": "iswobcvsix", "istiwcix": "iswobcvsix",
            "iphibcwoix": "iswobcvsix", "istgwcix": "iswobcvsix", "isnwconiix": "ispfbcvsix",
            "isnwconoix": "iswobcvsix"}

# islbce, islbci = 3 (T400): the limiter pair's merged energy rows need its merged density row
ENERGY = " is not a valid option; allowed: 0, 1, 2, and 3 with islbcn = 3"

# (family, variable, index or None (numpy, 0-based), value, PRE settings {name: value} (bbb, or com with a "com."
# prefix), the whole message after
# "Error in subroutine ueinit: " or None for a case that must run)
CASES = [
    ("d_only", "istepfc", None, 7, {}, "istepfcix(ix) = 7 at ix = 0 is not a valid option; allowed: 0 to 4"),
    ("d_only", "istepfcix", (1,), 7, {}, "istepfcix(ix) = 7 at ix = 1 is not a valid option; allowed: 0 to 4"),
    ("d_only", "istipfcix", (1,), -1, {}, "istipfcix(ix) = -1 at ix = 1 is not a valid option; allowed: 0 to 4"),
    ("d_only", "istewcix", (1,), 5, {}, "istewcix(ix) = 5 at ix = 1 is not a valid option; allowed: 0 to 4"),
    ("d_only", "istiwcix", (1,), 9, {}, "istiwcix(ix) = 9 at ix = 1 is not a valid option; allowed: 0 to 4"),
    ("d_only", "iphibcwiix", (1,), 2, {}, "iphibcwiix(ix) = 2 at ix = 1 is not a valid option; allowed: 0, 1, 3, 4"),
    ("d_only", "iphibcwo", None, 2, {}, "iphibcwoix(ix) = 2 at ix = 0 is not a valid option; allowed: 0, 1, 3, 4"),
    ("d_only", "iphibcwoix", (1,), -1, {}, "iphibcwoix(ix) = -1 at ix = 1 is not a valid option; "
                                          "allowed: 0, 1, 3, 4"),
    ("d_only", "ibctepl", None, 3, {}, "ibctepl = 3 is not a valid option; allowed: 0, 1, 2"),
    ("d_only", "ibctipl", None, -1, {}, "ibctipl = -1 is not a valid option; allowed: 0, 1, 2"),
    ("d_only", "ibctepr", None, 3, {}, "ibctepr = 3 is not a valid option; allowed: 0, 1, 2"),
    ("d_only", "ibctipr", None, 3, {}, "ibctipr = 3 is not a valid option; allowed: 0, 1, 2"),
    ("d_only", "ikapmod", None, 2, {}, "ikapmod = 2 is not a valid option; allowed: 0, 1"),
    ("d_only", "isfixlb", (0,), -1, {}, "isfixlb(jx) = -1 at jx = 1 is not a valid option; allowed: 0, 1, 2"),
    ("d_only", "isfixrb", (0,), 3, {}, "isfixrb(jx) = 3 at jx = 1 is not a valid option; allowed: 0, 1, 2"),
    ("d_mols", "isngcore", (1,), 5, {}, "isngcore(igsp) = 5 at igsp = 2 is not a valid option; allowed: 0, 1, 3, 4"),
    ("d_mols_tg", "istglb", (1,), 4, {}, "istglb(igsp) = 4 at igsp = 2 is not a valid option; allowed: 0, 1, 3, 5, "
                                         "and 4 with isupgon(igsp) = 1"),
    ("d_mols_tg", "istgrb", (1,), 4, {}, "istgrb(igsp) = 4 at igsp = 2 is not a valid option; allowed: 0, 1, 3, 5, "
                                         "and 4 with isupgon(igsp) = 1"),
    ("d_mols_tg", "istgpfcix", (1, 0), 6, {}, "istgpfcix(ix,igsp) = 6 at ix, igsp = 1, 1 is not a valid option; "
                                              "allowed: 0 to 5"),
    ("d_mols_tg", "istgpfc", (0,), -1, {}, "istgpfcix(ix,igsp) = -1 at ix, igsp = 0, 1 is not a valid option; "
                                          "allowed: 0 to 5"),
    ("d_mols_tg", "istgwcix", (1, 1), -1, {}, "istgwcix(ix,igsp) = -1 at ix, igsp = 1, 2 is not a valid option; "
                                              "allowed: 0 to 5"),
    ("limiter_d", "islbcn", None, 4, {}, "islbcn = 4 is not a valid option; allowed: 0, 1, 2, 3"),
    ("limiter_d", "islbcu", None, 7, {}, "islbcu = 7 is not a valid option; allowed: 0 to 6"),
    ("limiter_d", "islbce", None, 3, {"islbcn": 2}, "islbce = 3" + ENERGY),  # the code's default islbcn (deck: 3, T413)
    ("limiter_d", "islbci", None, 3, {"islbcn": 2}, "islbci = 3" + ENERGY),  # the code's default islbcn (deck: 3, T413)
    ("limiter_d", "islbci", None, 3, {"islbcn": 1}, "islbci = 3" + ENERGY),
    ("limiter_d", "islbce", None, 4, {"islbcn": 3}, "islbce = 4" + ENERGY),
    ("limiter_d", "islbci", None, -1, {"islbcn": 3}, "islbci = -1" + ENERGY),
    ("limiter_d", "islbcp", None, 3, {}, "islbcp = 3 is not a valid option; allowed: 0, 1, 2"),
    ("limiter_d", "islbcg", None, 3, {"isngon": 1}, "islbcg = 3 is not a valid option; allowed: 0, 1, 2"),
    # T108: the sputtering ranges
    ("d_only", "ipsputt_s", None, 0, {}, "ipsputt_s = 0 is not a valid option; allowed: 1 or more"),
    ("d_only", "ipsputt_e", None, 3, {}, "ipsputt_e = 3 is not a valid option; allowed: nisp or less"),
    ("d_only", "isch_sput", (0,), 8, {}, "isch_sput(igsp) = 8 at igsp = 1 is not a valid option; allowed: 0 to 7"),
    ("d_only", "isch_sput", (0,), -1, {}, "isch_sput(igsp) = -1 at igsp = 1 is not a valid option; allowed: 0 to 7"),
    # T108 (I1-B1): isch_sput = 0 where a sputchem call reads it without testing isch_sput /= 0; d_c's carbon gas
    # (igsp = 2) has isph_sput = 3 (the plates), and with isph_sput = 1 the PF or the outer wall's ion term
    ("d_c", "isch_sput", (1,), 0, {}, "isch_sput(igsp) = 0 at igsp = 2 is not a valid option; "
                                      "allowed: 1 to 7 with isph_sput(igsp) >= 2"),
    ("d_c", "isch_sput", (1,), 0, {"isph_sput": 1, "isi_sputpf": 2},
     "isch_sput(igsp) = 0 at igsp = 2 is not a valid option; allowed: 1 to 7 with isi_sputpf(igsp) >= 2"),
    ("d_c", "isch_sput", (1,), 0, {"isph_sput": 1, "isi_sputw": 2},
     "isch_sput(igsp) = 0 at igsp = 2 is not a valid option; allowed: 1 to 7 with isi_sputw(igsp) >= 2"),
    # T410: the PF and outer wall density selectors, per cell and species
    ("d_only", "isnwconi", None, 4, {}, "isnwconiix(ix,ifld) = 4 at ix, ifld = 0, 1 is not a valid option; "
                                        "allowed: 0 to 3"),
    ("d_only", "isnwconiix", (1, 0), -1, {}, "isnwconiix(ix,ifld) = -1 at ix, ifld = 1, 1 is not a valid option; "
                                             "allowed: 0 to 3"),
    ("d_only", "isnwcono", None, 4, {}, "isnwconoix(ix,ifld) = 4 at ix, ifld = 0, 1 is not a valid option; "
                                        "allowed: 0 to 3"),
    ("d_only", "isnwconoix", (1, 0), 5, {}, "isnwconoix(ix,ifld) = 5 at ix, ifld = 1, 1 is not a valid option; "
                                            "allowed: 0 to 3"),
    # gated off: the equation is off, the gas is inertial, no gas equation at the limiter, the limiter is off, a core
    # cell (d_only's isixcore = 1 at ix 3-6) for a PF per-cell selector (isnewpot = 0, so iphibcwiix too)
    ("d_only", "ibctepl", None, 3, {"isteon": 0}, None),
    ("d_only_tg", "istglb", (0,), 4, {}, None),
    ("limiter_d", "islbcg", None, 3, {}, None),
    ("d_only", "islbcn", None, 4, {}, None),
    ("limiter_d", "islbce", None, 3, {"isteon": 0}, None),
    ("limiter_d", "islbci", None, 3, {"istion": 0}, None),
    ("d_only", "islbce", None, 3, {}, None),
    # the limiter pair's energy rows with the density row they need (T400): each alone, and both
    ("limiter_d", "islbce", None, 3, {"islbcn": 3}, None),
    ("limiter_d", "islbci", None, 3, {"islbcn": 3}, None),
    ("limiter_d", "islbci", None, 3, {"islbcn": 3, "islbce": 3}, None),
    ("d_only", "istepfcix", (4,), 7, {}, None),
    ("d_only", "iphibcwiix", (4,), 2, {}, None),
    # T108: ipsputt_e < ipsputt_s (no ion sputtering) is allowed; T410: a core cell (PF wall), the inertial atoms
    ("d_only", "ipsputt_e", None, 0, {}, None),
    ("d_only", "isnwconiix", (4, 0), 4, {}, None),
    ("d_only", "isnwconiix", (1, 1), 4, {}, None),
    ("d_only", "isnwconoix", (1, 1), 4, {}, None),
    # T108 (I1-B1): isch_sput = 0 where no sputchem call reads it: physical sputtering only (isph_sput = 1, the
    # walls' ion terms at 1), the gas row off (isngon = 0), no impurity gas at the limiter (limiter_d: isimpon = 2)
    ("d_c", "isch_sput", (1,), 0, {"isph_sput": 1, "isi_sputpf": 1, "isi_sputw": 1}, None),
    ("d_c", "isch_sput", (1,), 0, {"isngon": 0}, None),
    ("limiter_d", "isch_sput", (0,), 0, {"islim_sput": 2}, None),
    # T108 (I2-m1): the limiter gate, refused: d_c's impurity gas with a limiter at limiter_d's indices (ix_lim 8, a
    # core cell between d_c's X-points 4 and 12; iy_lims 5, d_c's first SOL surface, iysptrx = 4; owner, 2026-12-22)
    ("d_c", "isch_sput", (1,), 0, {"com.islimon": 1, "com.ix_lim": 8, "com.iy_lims": 5, "isph_sput": 1,
                                   "islim_sput": 2},
     "isch_sput(igsp) = 0 at igsp = 2 is not a valid option; allowed: 1 to 7 with islim_sput(igsp) >= 2"),
]

SETUP = '''import json, os, sys
job = json.loads(sys.argv[1])
os.chdir("fam")
exec(compile(open("input.py").read(), "input.py", "exec"), {"__name__": "__family_input__"})
from uedge import bbb, com, aph, api
com.iprint = 0
aph.aphdir = api.apidir = job["data"]
for k, v in job["pre"].items():  # "com.<name>" sets com, a bare name bbb
    pkg, _, name = k.rpartition(".")
    setattr({"": bbb, "com": com}[pkg], name, v)
bbb.restart = 0
bbb.ftol = 1e30
bbb.allocate()
'''

DECK = SETUP + '''if job["switch"]:
    setattr(bbb, job["switch"], 1)
if job["idx"] is None:
    setattr(bbb, job["name"], job["value"])
else:
    getattr(bbb, job["name"])[tuple(job["idx"])] = job["value"]
try:
    bbb.exmain()
except RuntimeError as e:
    print("REFUSED " + str(e).replace("\\n", " "), flush=True)
    raise SystemExit(3)
print("RAN", flush=True)
'''

# (restart, islbcn) of each exmain, in one process
RESTART_DECK = SETUP + '''for restart, islbcn in ((0, 3), (1, 2), (1, 3)):
    bbb.restart, bbb.islbcn = restart, islbcn
    try:
        bbb.exmain()
    except RuntimeError as e:
        print("REFUSED " + str(e).replace("\\n", " "), flush=True)
    else:
        print("RAN", flush=True)
'''


def case_id(c):
    return "{}-{}{}{}".format(c[0], c[1], "" if c[2] is None else list(c[2]), "-gated" if c[5] is None else "")


def run_deck(tmp_path, family, deck, job):
    """The deck in a fresh process, with the family's input.py and grid file (gridue, d_c's gridue_16x8) in
    tmp_path/fam."""
    (tmp_path / "fam").mkdir()
    src = SUITE / "families" / family
    for f in ["input.py"] + sorted(p.name for p in src.glob("gridue*")):
        shutil.copy(src / f, tmp_path / "fam" / f)
    try:
        return subprocess.run([sys.executable, "-I", "-c", deck, json.dumps(job)], cwd=tmp_path, capture_output=True,
                              text=True, errors="replace", timeout=TIMEOUT_S,
                              env=dict(os.environ, HOME=str(tmp_path), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    except subprocess.TimeoutExpired:
        pytest.fail("{}: no result after {} s".format(job, TIMEOUT_S))


@pytest.mark.parametrize("family, name, idx, value, pre, text", CASES, ids=[case_id(c) for c in CASES])
def test_bc_selector(tmp_path, family, name, idx, value, pre, text):
    job = {"data": str(DATA), "name": name, "idx": list(idx) if idx else None, "value": value, "pre": pre,
           "switch": PER_CELL.get(name)}
    p = run_deck(tmp_path, family, DECK, job)
    out = p.stdout + p.stderr
    if text is None:
        assert p.returncode == 0 and "RAN" in p.stdout.splitlines(), out[-2000:]
    else:
        assert p.returncode == 3, out[-2000:]
        line = next(x for x in p.stdout.splitlines() if x.startswith("REFUSED "))
        assert line == "REFUSED Error in subroutine ueinit: " + text


def test_limiter_energy3_restart(tmp_path):
    """T400 (spec 8.2, V15): ueinit checks the selectors at every exmain, not only the first. limiter_d with islbcn =
    islbce = islbci = 3 runs; islbcn = 2 then stops the next exmain (restart = 1); with islbcn = 3 again it runs."""
    p = run_deck(tmp_path, "limiter_d", RESTART_DECK, {"data": str(DATA), "pre": {"islbce": 3, "islbci": 3}})
    out = p.stdout + p.stderr
    assert p.returncode == 0, out[-2000:]
    got = [x for x in p.stdout.splitlines() if x.startswith(("RAN", "REFUSED "))]
    assert len(got) == 3 and got[0] == got[2] == "RAN", (got, out[-2000:])
    assert "Error in subroutine ueinit: islbce = 3" + ENERGY in got[1], got
