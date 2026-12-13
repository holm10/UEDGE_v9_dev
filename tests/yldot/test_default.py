"""The default tests of the yldot suite (AIUE-89; PRD sections 6, 7.3, 7.4 and story 1; decision 27): per family with a
reference file and per configuration, one fresh evaluation compared entry by entry with the stored default, and its
Jacobian-flag difference yldot_J - yldot under the same per-entry tolerance, through Store.check.

open_store checks the reference file against its manifest at test time (the file's SHA-256, its datasets and the
manifest's derived fields) and every dataset read recomputes its SHA-256. An absent reference file fails with the
fetch command (owner, 2026-10-22; the policy for absent external data is AIUE-156). A failure starts with one line in
the story 1 format: family::default[config], the part (yldot or flag difference), the worst entry, its relative
difference and tolerance, and the first differing intermediate (array-scaled, as in Store.check's report).
"""
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest

from yldot.harness import CONFIGS, FAMILIES, compare, load_evaluation, open_store
from yldot.harness import manifest as mf
from yldot.harness.compare import DIAG_SCALED_RTOL, first_difference, listed
from yldot.harness.store import differs

SUITE = Path(__file__).resolve().parent
FAMILY_NAMES = sorted(p.name for p in FAMILIES.iterdir() if (p / "input.py").is_file())
# the families whose manifest names a reference file: the five small ones (AIUE-88); the owner families join with
# their references (AIUE-92)
REFERENCED = [f for f in FAMILY_NAMES if mf.path(f).is_file() and mf.reference_path(f) in mf.load(f)["external"]]


@pytest.fixture(scope="module")
def tol():
    with open(SUITE / "tolerances.toml", "rb") as f:
        return tomllib.load(f)


def sigma_h5(family, config):
    import h5py

    with h5py.File(FAMILIES / family / "sigma.h5", "r") as f:
        return f[config]["sigma"][()]


def tolerance(s, config, tol, imap):
    """The per-entry tolerance of the stored default (PRD section 7.4)."""
    return compare.tolerances(s.default(config), s.sigma(config), tol["rtol"], tol["rule"]["k"], imap).tol


def headline(family, config, part, new, ref, t, imap, diag=None):
    """The story 1 line for the worst entry of one part; formatting only (Store.check decides)."""
    c = compare.compare(new, ref, t, imap, worst=1)
    if c.ok:
        return "{}::default[{}]: {} within tolerance".format(family, config, part)
    w = c.worst[0]
    if w["ref"] != 0:
        diff = "rel diff {:.2e} > tol {:.2e}".format(abs(w["diff"]) / abs(w["ref"]), w["tol"] / abs(w["ref"]))
    else:
        diff = "abs diff {:.2e} > tol {:.2e} (ref 0)".format(abs(w["diff"]), w["tol"])
    first = first_difference(*diag, rtol=DIAG_SCALED_RTOL, scaled=True) if diag is not None else "n/a"
    return "{}::default[{}]: {} {} {}; first differing intermediate: {}".format(
        family, config, part, w["label"], diff, first if first is not None else "none")


@pytest.mark.parametrize("config", CONFIGS)
@pytest.mark.parametrize("family", REFERENCED)
def test_default(tol, runner, family, config):
    """The live default against the stored one: yldot and the Jacobian-flag difference, entry by entry (decision 27)."""
    r = runner.evaluate(family, config=config, diagnostics=True)
    assert r.ok, (r.status, r.message, r.log_tail)
    with open_store(family) as s:
        bad = np.flatnonzero(differs(s.sigma(config), sigma_h5(family, config)))
        assert not bad.size, "{}: the reference's {} sigma differs from families/{}/sigma.h5 at rows {}".format(
            family, config, family, listed(bad + 1))
        imap = compare.index_map(r.data, compare.load_regions(family))
        t = tolerance(s, config, tol, imap)
        yldot, yldot_j = r.data["yldot"], r.data["yldot_J"]
        chk = s.check(config, None, yldot, yldot_j, t, imap, r.data["diagnostics"], r.data.get("live"))
        if not chk.ok:
            ref = s.default(config)
            lines = [headline(family, config, "yldot", yldot, ref, t, imap,
                              s.diagnostic_pair(config, r.data["diagnostics"], r.data.get("live"))),
                     headline(family, config, "flag difference", np.asarray(yldot_j) - np.asarray(yldot),
                              s.jflag(config), t, imap)]
            pytest.fail("\n".join(lines + [chk.report]), pytrace=False)


# The family's deck in a fresh process, run as the harness runs it (harness/state.py step 1: the family directory as
# cwd; HOME elsewhere, so no .uedgerc.py): the settings limiter_patch's own time terms depend on.
DECK = r'''import json, os, sys
import uedge  # before the chdir: import uedge would run a .uedgerc.py of the family directory
assert not os.path.exists(os.path.join(sys.argv[1], ".uedgerc.py")), "the family holds .uedgerc.py"
os.chdir(sys.argv[1])
exec(compile(open("input.py").read(), os.path.abspath("input.py"), "exec"), {"__name__": "__family_input__"})
from uedge import bbb, com
svrpkg = bbb.svrpkg.tobytes().decode(errors="replace") if hasattr(bbb.svrpkg, "tobytes") else str(bbb.svrpkg)
print("RESULT " + json.dumps({"islimon": int(com.islimon), "ix_lim": int(com.ix_lim), "iy_lims": int(com.iy_lims),
                              "islbcn": int(bbb.islbcn), "islbce": int(bbb.islbce), "islbci": int(bbb.islbci),
                              "isbcwdt": int(bbb.isbcwdt), "svrpkg": svrpkg.strip().strip("b'\" ")}), flush=True)
'''
DECK_TIMEOUT_S = 120  # 0.4-1 s per family (macOS arm64)


def deck_settings(family, tmp_path):
    """The deck's limiter settings, read live in a fresh process."""
    p = subprocess.run([sys.executable, "-I", "-c", DECK, str(FAMILIES / family)], cwd=tmp_path, capture_output=True,
                       text=True, errors="replace", timeout=DECK_TIMEOUT_S,
                       env=dict(os.environ, HOME=str(tmp_path), UEDGE_BANNER="0", OMP_NUM_THREADS="1"))
    line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert p.returncode == 0 and line is not None, (p.stdout + p.stderr)[-3000:]
    return json.loads(line[len("RESULT "):])


def own_time_term_rows(family, data, deck):
    """The 0-based rows whose boundary form writes its own time term in the timestep configuration, outside
    add_timestep: limiter_patch's merged-pair rows (bbb/pandf_boundary.m), ni at (ix_lim, iy) with islbcn = 3 (T249),
    te with islbce = 3 and ti with islbci = 3 (T400), for iy = j2..min(j5, iy_lims-1) (1..min(ny, iy_lims-1) in the
    full evaluation, initialize_ranges) where the equation is on at ix_lim and ix_lim+1. The term is written when
    islimon /= 0, isbcwdt = 0, dtreal < 1e15 and svrpkg is nksol or petsc. data: the stored index arrays and masks."""
    dt = float(load_evaluation(family)["dt_timestep_s"])
    if (deck["islimon"] == 0 or deck["isbcwdt"] != 0 or not dt < 1e15
            or deck["svrpkg"] not in ("nksol", "petsc")):
        return np.zeros(0, dtype=np.int64)
    ix, ny = deck["ix_lim"], int(data["grid"]["ny"])
    rows = []
    for sel, idx_name, mask_name in (("islbcn", "idxn", "isnionxy"), ("islbce", "idxte", "isteonxy"),
                                     ("islbci", "idxti", "istionxy")):
        if deck[sel] != 3:
            continue
        idx, mask = compare.cells3(data[idx_name]), compare.cells3(data["masks"][mask_name])
        for iy in range(1, min(ny, deck["iy_lims"] - 1) + 1):
            for sp in range(idx.shape[2]):
                if mask[ix, iy, sp] * mask[ix + 1, iy, sp] == 1:
                    assert idx[ix, iy, sp] > 0, "{}: {} has no row at ({}, {}) species {}".format(
                        family, idx_name, ix, iy, sp + 1)
                    rows.append(int(idx[ix, iy, sp]) - 1)
    return np.array(sorted(rows), dtype=np.int64)


@pytest.mark.parametrize("family", REFERENCED)
def test_timestep_exercised(tol, family, tmp_path):
    """The stored timestep default is the steady one plus the time-step term, exactly: add_timestep acts under the -1
    flag only (bbb/pandf.m:742-745) and is the only difference between the configurations, so the timestep run's +1
    evaluation equals the steady default and timestep - steady is minus the stored timestep flag difference bit for
    bit (IEEE subtraction is antisymmetric, fl(a - b) = -fl(b - a)). The defaults then differ beyond tolerance exactly
    where that term exceeds tol_i. A time-step term below tol_i is possible where the base state's perturbation draw
    is near zero (owner, 2026-10-23, AIUE-92: dnull_imp2 ni[2] at (65,23), 1.9e-7 relative, 0.04 x tol_i).

    One exception (owner, 2026-12-12, T413): a limiter-pair row with islbcn, islbce or islbci = 3 (T249, T400) is
    algebraic and writes its own time term in limiter_patch under both flags, so add_timestep skips it and its flag
    difference is 0 while timestep - steady is that term. Those rows (own_time_term_rows, from the deck's settings and
    the stored index arrays) are left out of the exactness check and of the comparison of the rows beyond tolerance;
    their flag difference must be 0, and timestep - steady must differ from -jflag there (so the exception covers only
    rows that need it). Every other row stays exact."""
    with open_store(family) as s:
        steady, timestep = s.default("steady"), s.default("timestep")
        t = tolerance(s, "steady", tol, s.imap)
        jflag = s.jflag("timestep")
        c = compare.compare(timestep, steady, t, s.imap)
        assert not c.ok, "{}: the timestep default is within tolerance of the steady one".format(family)
        own = own_time_term_rows(family, s.index_data(), deck_settings(family, tmp_path))
        flagged = own[jflag[own] != 0]
        assert not flagged.size, ("{}: the flag difference is not 0 at {} limiter-pair rows with their own time term "
                                  "(first {})".format(family, flagged.size, listed(flagged[:20] + 1)))
        exact = np.ones(steady.size, dtype=bool)
        exact[own] = False
        exact_own = own[(timestep - steady)[own] == -jflag[own]]
        assert not exact_own.size, ("{}: timestep - steady is minus the timestep flag difference at {} limiter-pair "
                                    "rows left out of the exactness check (first {}): the exception is too wide".format(
                                        family, exact_own.size, listed(exact_own[:20] + 1)))
        off = np.flatnonzero(((timestep - steady) != -jflag) & exact)
        assert not off.size, ("{}: timestep - steady is not minus the timestep flag difference at {} rows (first {}): "
                              "something besides add_timestep differs between the configurations".format(
                                  family, off.size, listed(off[:20] + 1)))
        where = np.flatnonzero(c.fail_mask & exact)
        over = np.flatnonzero((np.abs(jflag) > t) & exact)
        per_block = ", ".join("{}[{}] {}".format(e, sp, n) for (e, sp), n in c.per_block.items() if n)
        assert np.array_equal(where, over), (
            "{}: timestep differs from steady at {} rows ({}), the time-step term exceeds tol_i at {}; rows only in "
            "the first {}, only in the second {}".format(
                family, where.size, per_block, over.size, listed(np.setdiff1d(where, over) + 1),
                listed(np.setdiff1d(over, where) + 1)))
