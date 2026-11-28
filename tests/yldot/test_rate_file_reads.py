"""Each family's family.toml rate_files list equals the rate files of tests/yldot/data its runs read (tracker T220).

tools/rate_file_reads.py observes the reads by absence: every run in a sandbox whose data directory holds only some
files, discovering each run's read set from the "not found" lines of its failures. The list must equal the union
of the reads both ways (owner, 2026-11-28, T220 D3). The PR tier runs the default and every runnable variant and
set that assigns a reader switch (rate_file_reads.READERS), 1-8 s per family on macOS arm64 (T220); the nightly
tier runs every runnable variant and set (T220 D2) in NIGHTLY_PARTS items per family, one run at a time, for the
reads the list lacks (rate_file_reads.py, Parts).
The three owner families list thin.dat for their stored com.istabon variant (10 -> 11; T220 D1).
"""
import sys
from pathlib import Path

import pytest

from yldot.harness import FAMILIES

SUITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SUITE / "tools"))  # before any child starts: the POST hook is imported there

import rate_file_reads as rr  # noqa: E402

FAMILY_NAMES = sorted(p.name for p in FAMILIES.iterdir() if (p / "input.py").is_file())
NIGHTLY_PARTS = 16


@pytest.mark.parametrize("family", FAMILY_NAMES)
def test_rate_files_read(runner, family):
    rep = rr.check(family, "readers", runner)
    assert rep.ok, rep.text()


@pytest.mark.nightly
@pytest.mark.parametrize("part", range(NIGHTLY_PARTS))
@pytest.mark.parametrize("family", FAMILY_NAMES)
def test_rate_files_read_all(runner, family, part):
    rep = rr.check(family, "all", runner, part=(part, NIGHTLY_PARTS))
    assert rep.ok, rep.text()


@pytest.mark.toml_only
@pytest.mark.parametrize("family", FAMILY_NAMES)
def test_family_dir_holds_no_rate_file(family):
    """findFile falls back to the working directory (aph/aphread.m:236-238), where the sandbox could not hide it."""
    assert rr.rate_files_in(FAMILIES / family) == []
    assert set(rr.listed(family)) <= set(rr.NAMES), "rate_files names a file that tests/yldot/data lacks"


def test_rate_files_in(tmp_path):
    (tmp_path / "ehr2.dat").write_text("x")
    (tmp_path / "ehr2.dat.bak").write_text("x")
    (tmp_path / "input.py").write_text("x")
    assert rr.rate_files_in(tmp_path) == ["ehr2.dat"]


@pytest.mark.parametrize("family", ["d_c"])
def test_check_names_unlisted_and_unread_files(runner, family):
    """d_c's default reads C_rates.synthetic and ehr2.dat (istabon = 10, ismctab = 2; T220 probes)."""
    rep = rr.check(family, "default", runner, files=["C_rates.synthetic"])
    assert (rep.default, rep.unlisted, rep.unread, rep.errors) == (["C_rates.synthetic", "ehr2.dat"], ["ehr2.dat"],
                                                                   [], {})
    assert "d_c: ehr2.dat is read but not in rate_files (read by default)" in rep.text()
    rep = rr.check(family, "default", runner, files=["C_rates.synthetic", "ehr2.dat", "thin.dat"])
    assert (rep.unlisted, rep.unread, rep.errors) == ([], ["thin.dat"], {})
    assert "d_c: thin.dat is in rate_files but no run of scope default reads it" in rep.text()
    assert rr.check(family, "default", runner, files=["C_rates.synthetic", "ehr2.dat"]).ok
    rep = rr.check(family, "all", runner, files=["C_rates.synthetic"], part=(0, 64))  # each run from the list
    assert (rep.default, rep.unlisted, rep.unread, rep.errors) == ([], ["ehr2.dat"], [], {}), rep.text()
    assert "d_c: scope all, part 0/64, " in rep.text()
    rep = rr.check(family, "all", runner, files=["C_rates.synthetic", "ehr2.dat", "thin.dat"], part=(0, 64))
    assert rep.ok and rep.runs == len(rr.runs(family, "all", (0, 64))), rep.text()  # one run each, from the list


def test_report_ok():
    """A run that failed without naming a rate file fails the report, as a difference in either direction does."""
    assert rr.Report("f", "default", ["a"], default=["a"]).ok
    assert not rr.Report("f", "default", ["a"], default=["a"], errors={"x": "error"}).ok
    assert not rr.Report("f", "default", ["a"], default=["a"], extra={"x": ["b"]}).ok
    assert not rr.Report("f", "default", ["a", "b"], default=["a"]).ok
    assert "f: run x failed: error" in rr.Report("f", "default", [], errors={"x": "error"}).text()
    assert rr.Report("f", "all", ["a", "b"], part=(0, 2)).ok  # a part judges no listed-but-unread file
    assert not rr.Report("f", "all", ["a"], extra={"x": ["b"]}, part=(0, 2)).ok
    assert not rr.Report("f", "all", ["a"], errors={"x": "error"}, part=(0, 2)).ok


@pytest.mark.parametrize("family", ["d_c"])
def test_paths_outside_sandbox_fail(runner, family, tmp_path):
    """A deck that reaches the rate files by another path than ../../data fails the run, naming the path."""
    fdir = rr.sandbox(tmp_path, family, ["C_rates.synthetic", "ehr2.dat"])
    deck = (fdir / "input.py").read_text()
    (fdir / "input.py").unlink()
    (fdir / "input.py").write_text(deck + "\napi.apidir = {!r}\n".format(str(rr.DATA)))
    res = runner.evaluate(str(fdir), post=rr.HOOK)
    assert res.status == "error" and "rate-file paths outside the sandbox data directory" in res.message
    assert "api.apidir=" in res.message and "aph.aphdir=" not in res.message
    assert "aph.data_directory=" not in res.message
    (fdir / "input.py").write_text(deck + "\naph.data_directory = {!r}\n".format(str(rr.DATA)))
    res = runner.evaluate(str(fdir), post=rr.HOOK)
    assert res.status == "error" and "aph.data_directory=" in res.message and "api.apidir=" not in res.message


@pytest.mark.parametrize("family", ["d_only"])
def test_scope_selection(family):
    """readers: runnable entries that assign a READERS key; all: every runnable entry; default: none."""
    readers = {v.id for v in rr.runs(family, "readers")}
    every = {v.id for v in rr.runs(family, "all")}
    assert {"com.istabon=11", "bbb.isimpon=2", "set:isimpon2-afracs"} <= readers < every
    assert "com.istabon=7" not in every  # EXCLUDED in d_only (value equals d)
    assert "bbb.isimpon=7" not in every  # INVALID in d_only
    assert "bbb.ishymol" not in every  # EXCLUDED (family-level)
    assert "bbb.cfvisx" in every and "bbb.cfvisx" not in readers
    assert rr.runs(family, "default") == []
    paths = {"aph.aphdir", "api.apidir", "com.coronalimpfname", "aph.data_directory"}  # what the POST hook checks
    assert not any(paths & set(v.keys) for v in rr.runs(family, "all")), "a variant sets a path after the hook"
    parts = [[v.id for v in rr.runs(family, "all", (k, 3))] for k in range(3)]
    assert sorted(sum(parts, [])) == sorted(every) and all(parts), "the parts partition the scope"
    with pytest.raises(ValueError):
        rr.runs(family, "all", (3, 3))
    with pytest.raises(ValueError):
        rr.check(family, "some")
    with pytest.raises(ValueError, match="no manifest"):
        rr.runs("no_such_family", "readers")


@pytest.mark.parametrize("text, have, names", [
    (" Cannot find ehr2.dat in:", (), ["ehr2.dat"]),
    ("Error in subroutine readpost: data file ../../data/mist_c.synthetic not found", (), ["mist_c.synthetic"]),
    ("Error in subroutine readmc: input file C_rates.synthetic not found", (), ["C_rates.synthetic"]),
    (" Cannot find ehr2.dat in:", ("ehr2.dat",), []),
    (" *** Reading from impurity excitation rate file: ehr2.dat", (), []),
    ("ehr2.dat.bak not found", (), []),
    ("xthin.dat not found", (), []),
    ("**** hydrogenic rate file not found; set aphdir path", (), []),
])
def test_missing_names(text, have, names):
    assert rr.missing_names(text, have) == names
