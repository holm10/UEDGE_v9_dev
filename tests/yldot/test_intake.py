"""The intake fmax check in CI (tracker T25, AIUE-9 close-out item O6; PRD section 7.1, F7).

Each family's reference_state.h5 is evaluated once in the intake configuration (issfon = 1, nksol's scaling), and
max(s), s_i = |sfscal*yldot|_i, is compared with the fmax that family.toml's [reference_state] records, by
tools/intake_check.py's fmax_problem: within FMAX_RTOL (1e-3) relative when the recorded fmax is above ftol, and at
most ftol when it is not (a converged state, at the residual floor; d_only's and ortho's were until batch T107-B5
moved their residual, owner, 2026-12-22). Owner, 2026-11-28 (T25 plan-feature): the
small families run in the PR tier (seconds each), the owner families in the nightly tier (40-90 s each on CI, the
cost T12 removed from the PR tier). Their nightly legs select this file through their "rest" -k expressions
(.github/workflows/nightly-tests.yml).

The per-block and per-region tables and the worst rows stay in the tool, for the owner (intake_check.py); this test
checks the one number family.toml records.
"""
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest

from yldot.harness import FAMILIES, INTAKE
from yldot.harness import manifest as mf

SUITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SUITE / "tools"))

from intake_check import FMAX_RTOL, fmax_problem  # noqa: E402

FAMILY_NAMES = sorted(p.name for p in FAMILIES.iterdir() if (p / "input.py").is_file())
FAMILY_PARAMS = [pytest.param(f, marks=[pytest.mark.nightly] if mf.owner_family(f) else []) for f in FAMILY_NAMES]


def recorded_state(family):
    with open(FAMILIES / family / "family.toml", "rb") as f:
        return tomllib.load(f)["reference_state"]


@pytest.mark.parametrize("family", FAMILY_PARAMS)
def test_intake_fmax(runner, family):
    rec = recorded_state(family)
    res = runner.evaluate(family, config=INTAKE)
    assert res.ok, "{}: {} {}\n{}".format(family, res.status, res.message, res.log_tail)
    d = res.data
    s = np.abs(d["sfscal"] * d["yldot"])
    ftol = float(rec.get("ftol", d["ftol_case"]))
    problem = fmax_problem(float(s.max()), float(rec["fmax"]), ftol)
    assert problem is None, "{}: {} (run tests/yldot/tools/intake_check.py {} for the tables; ask the epic owner)" \
        .format(family, problem, family)


def test_every_family_records_fmax():
    """Every family records ftol and fmax > 0, so test_intake_fmax has something to compare."""
    for family in FAMILY_NAMES:
        rec = recorded_state(family)
        assert rec.get("ftol", 0) > 0 and rec.get("fmax", 0) > 0, family


@pytest.mark.parametrize("fmax, recorded, ftol, ok", [
    (1.0005, 1.0, 1e-8, True),                    # unconverged: within 1e-3 relative
    (0.9995, 1.0, 1e-8, True),
    (1.002, 1.0, 1e-8, False),                    # unconverged: 2e-3 relative
    (0.998, 1.0, 1e-8, False),
    (4e-9, 4e-10, 1e-8, True),                    # converged: 10x off, still <= ftol
    (1e-8, 4e-10, 1e-8, True),                    # converged: at ftol
    (2e-8, 4e-10, 1e-8, False),                   # converged: no longer
    (1e-8, 1e-8, 1e-8, True),                     # recorded at ftol counts as converged
    (5e-9, 1e-8, 1e-8, True),                     # ... so half of it passes (the relative branch would not)
    (2e-8, 2e-8 * (1 + FMAX_RTOL / 2), 1e-8, True),  # just above ftol: the relative branch
])
def test_fmax_rule(fmax, recorded, ftol, ok):
    assert (fmax_problem(fmax, recorded, ftol) is None) is ok


@pytest.mark.parametrize("fmax, recorded, ftol", [
    (1.0, 0.0, 1e-8), (1.0, -1.0, 1e-8), (1.0, 1.0, 0.0), (float("nan"), 1.0, 1e-8), (1.0, float("inf"), 1e-8),
])
def test_fmax_rule_refuses(fmax, recorded, ftol):
    with pytest.raises(ValueError):
        fmax_problem(fmax, recorded, ftol)
