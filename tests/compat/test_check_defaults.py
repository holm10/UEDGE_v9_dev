"""tests/compat: the data check tools/compat/check_defaults.py (T261, epic T159 7.4 and 11 (a)-(h)).

Each criterion is shown on synthetic diffs: a throwaway git repository holds small valid compat documents as the base
commit, a branch commits the head, and check() judges the pair with a description, as compat-guard.yml does. No
build is needed: the checker and seed_changes.py are loaded by path, and git is the only tool.
"""
import ast
import copy
import importlib.util
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CHECKER = os.path.join(ROOT, "tools", "compat", "check_defaults.py")
SEED = os.path.join(ROOT, "tools", "compat", "seed_changes.py")
RESTORE = os.path.join(ROOT, "src", "uedge", "compat", "restore.py")  # T257 (B4); absent before it merges
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "compat-guard.yml")
DATA = "src/uedge/compat/data/"
DEV, CHANGES, EXCL = DATA + "snapshots/dev.json", DATA + "changes.json", DATA + "exclusions.json"
SHA = "0" * 64


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def cd():
    return _load("check_defaults_under_test", CHECKER)


# --- synthetic documents ------------------------------------------------------------------------------------------

def var(value, type_="integer", group="Grp", dynamic=False):
    return {"group": group, "type": type_, "dynamic": dynamic, "attrs": [], "value": value}


def dev_doc():
    return {
        "schema": 1, "kind": "snapshot", "entries": ["C0001", "C0002", "C0003"], "exclusions_sha256": SHA,
        "forthon_methods": ["varlist"], "build": {"kind": "serial"}, "versions": {"python": "3"},
        "platform": {"system": "Linux"}, "reference_allocation": [],
        "packages": {"bbb": {"routines": ["allocate", "exmain", "oldsolve"]}, "com": {"routines": []}},
        "packages_absent": [],
        "counts": {"exposed": 6, "excluded": 2, "tracked": 4, "unreadable": 0},
        "variables": {
            "bbb.isfoo": var(1),
            "bbb.ftol": var(1e-10, "double"),
            "bbb.methx": var(22),
            "com.nx": var(6),
        },
    }


def excl_doc():
    return {"schema": 1, "kind": "exclusions", "source": {},
            "classes": {"output": {"bbb.fnix": {"group": "Comflo", "basis": "flux"}},
                        "state": {"bbb.ni": {"group": "Compla", "basis": "state"}}},
            "derived_when": {}, "run_state_when": {}}


def entry(i, kind, **f):
    e = {"id": "C%04d" % i, "kind": kind, "reason": "r", "source": "s"}
    e.update(f)
    return e


def changes_doc():
    return {"schema": 1, "kind": "changes", "source": "test", "graph": {"dev": []}, "entries": [
        # bbb.gone: removed; bbb.back: removed, then added again (the latest entry decides: live)
        entry(1, "removed", var="bbb.gone", last_tags=["v1"], neutral_then=0),
        entry(2, "removed", var="bbb.back", last_tags=["v1"], neutral_then=0),
        entry(3, "model-removed", routines=["bbb.oldmodel"], selected_by=["bbb.methx=33"], last_tags=["v1"],
              archive="v1", reason="unknown"),
    ]}


def dump(doc):
    return json.dumps(doc, indent=1, sort_keys=True) + "\n"


def sha256(text):
    import hashlib
    return hashlib.sha256(text.encode()).hexdigest()


class Repo:
    """A throwaway git repository: base commit on main, head commits on branch pr."""

    def __init__(self, path):
        self.path = str(path)
        os.makedirs(self.path)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", "/dev/null")

    def git(self, *args):
        r = subprocess.run(["git", "-C", self.path] + list(args), capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    def write(self, files):
        for rel, text in files.items():
            p = os.path.join(self.path, rel)
            if text is None:
                if os.path.exists(p):
                    os.remove(p)
                continue
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        return self.git("rev-parse", "HEAD")


def docs_files(dev, changes, excl):
    ex = dump(excl)
    dev = copy.deepcopy(dev)
    dev["exclusions_sha256"] = sha256(ex)
    if "counts" in dev:  # consistent counts, as snapshot.py writes them
        tracked = len(dev["variables"])
        excluded = sum(len(m) for m in excl["classes"].values())
        dev["counts"] = {"tracked": tracked, "excluded": excluded, "exposed": tracked + excluded,
                         "unreadable": sum("unreadable" in e for e in dev["variables"].values())}
    return {DEV: dump(dev), CHANGES: dump(changes), EXCL: ex}


@pytest.fixture
def repo(tmp_path):
    r = Repo(tmp_path / "repo")
    files = docs_files(dev_doc(), changes_doc(), excl_doc())
    files["bbb/odesetup.m"] = "c base\n"
    files["src/uedge/compat/snapshot.py"] = "# base\n"
    r.base = r.write(files)
    r.git("checkout", "-q", "-b", "pr")
    return r


def run(cd, repo, files=None, body="", dev=None, changes=None, excl=None, raw=None):
    """Commit the head (documents from dev/changes/excl, or as given in files) and judge it: (exit code, output)."""
    f = {}
    if dev is not None or changes is not None or excl is not None:
        f.update(docs_files(dev if dev is not None else dev_doc(), changes if changes is not None else changes_doc(),
                            excl if excl is not None else excl_doc()))
    f.update(files or {})
    f.update(raw or {})
    head = repo.write(f)
    lines = []
    rc = cd.check(repo.path, repo.base, head, body, out=lines.append)
    return rc, "\n".join(lines)


def add(changes, *entries):
    c = copy.deepcopy(changes)
    c["entries"] += list(entries)
    return c


def with_entries(dev, *ids):
    d = copy.deepcopy(dev)
    d["entries"] += list(ids)
    return d


# --- no change, and the base itself -------------------------------------------------------------------------------

def test_no_change_passes(cd, repo):
    rc, out = run(cd, repo)
    assert rc == 0, out
    assert "required: nothing" in out


# --- (a) a default changed ----------------------------------------------------------------------------------------

def test_a_default_change_without_an_entry_fails_with_its_skeleton(cd, repo):
    dev = dev_doc()
    dev["variables"]["bbb.isfoo"]["value"] = 0
    rc, out = run(cd, repo, dev=dev)
    assert rc == 1
    assert "error: dev.json: var bbb.isfoo default-changed has no new entry explaining it" in out
    sk = [json.loads(x) for x in out.splitlines() if x.startswith("{")]
    assert sk == [{"commit": None, "id": "C0004", "kind": "default-changed", "new": 0, "old": 1, "reason": "TODO",
                   "source": "TODO", "var": "bbb.isfoo"}]


def test_a_default_change_with_its_entry_passes(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.isfoo"]["value"] = 0
    ch = add(changes_doc(), entry(4, "default-changed", var="bbb.isfoo", old=1, new=0, commit=None))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 0, out


def test_a_default_change_entry_with_wrong_values_fails(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.isfoo"]["value"] = 0
    for old, new in ((1, 2), (5, 0), (1, 0.0)):  # wrong new, wrong old, 0.0 is not the integer 0
        ch = add(changes_doc(), entry(4, "default-changed", var="bbb.isfoo", old=old, new=new))
        rc, out = run(cd, repo, dev=dev, changes=ch)
        assert rc == 1 and "var bbb.isfoo default-changed has no new entry" in out, (old, new, out)


def test_a_type_change_needs_a_type_changed_entry(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.isfoo"].update(type="double", value=1.0)
    bad = add(changes_doc(), entry(4, "default-changed", var="bbb.isfoo", old=1, new=1.0))
    rc, out = run(cd, repo, dev=dev, changes=bad)
    assert rc == 1 and "var bbb.isfoo type-changed has no new entry" in out
    good = add(changes_doc(), entry(4, "type-changed", var="bbb.isfoo", old_type="integer", old=1,
                                    new_type="double", new=1.0))
    rc, out = run(cd, repo, dev=dev, changes=good)
    assert rc == 0, out


def test_a_change_to_metadata_only_needs_no_entry(cd, repo):
    dev = dev_doc()
    dev["variables"]["bbb.isfoo"].update(group="Other", attrs=["input"])
    rc, out = run(cd, repo, dev=dev)
    assert rc == 0, out


def test_an_old_entry_does_not_explain_a_new_difference(cd, repo):
    # C0001 removed bbb.gone; a PR that changes bbb.isfoo cannot lean on an existing entry
    dev = dev_doc()
    dev["variables"]["bbb.isfoo"]["value"] = 0
    ch = changes_doc()
    ch["entries"][0] = entry(1, "removed", var="bbb.gone", last_tags=["v1"], neutral_then=0)
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 1


# --- (b) a tracked variable or routine added or removed -----------------------------------------------------------

def test_b_added_and_removed_variables_and_routines_without_entries_fail(cd, repo):
    dev = dev_doc()
    dev["variables"]["bbb.isnew"] = var(0)
    del dev["variables"]["com.nx"]
    dev["packages"]["bbb"]["routines"] = ["allocate", "exmain", "newroutine"]  # oldsolve removed, newroutine added
    dev["counts"].update(tracked=4, exposed=6)
    rc, out = run(cd, repo, dev=dev)
    assert rc == 1
    for d in ("var bbb.isnew added", "var com.nx removed", "routine bbb.newroutine added",
              "routine bbb.oldsolve removed"):
        assert "error: dev.json: {} has no new entry".format(d) in out, d
    kinds = sorted(json.loads(x)["kind"] for x in out.splitlines() if x.startswith("{"))
    assert kinds == ["added", "added", "model-removed", "removed"]


def test_b_added_and_removed_with_entries_pass(cd, repo):
    dev = with_entries(dev_doc(), "C0004", "C0005", "C0006", "C0007")
    dev["variables"]["bbb.isnew"] = var(0)
    del dev["variables"]["com.nx"]
    dev["packages"]["bbb"]["routines"] = ["allocate", "exmain", "newroutine"]
    ch = add(changes_doc(),
             entry(4, "added", var="bbb.isnew", neutral=0, neutral_status="presumed"),
             entry(5, "removed", var="com.nx", last_tags=["v1"], neutral_then=6),
             entry(6, "added", routine="bbb.newroutine"),
             entry(7, "model-removed", routines=["bbb.oldsolve"], selected_by=[], last_tags=["v1"], archive="v1"))
    rc, out = run(cd, repo, dev=dev, changes=ch, body="Models removed: C0007")
    assert rc == 0, out


def test_b_an_added_entry_must_hold_the_head_value(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.isnew"] = var(1)
    dev["counts"].update(tracked=5, exposed=7)
    ch = add(changes_doc(), entry(4, "added", var="bbb.isnew", neutral=0, neutral_status="presumed"))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 1 and "var bbb.isnew added has no new entry" in out
    # a non-neutral addition: its default is the head value, its neutral the old behaviour
    ch = add(changes_doc(), entry(4, "added", var="bbb.isnew", neutral=0, default=1, neutral_status="non-neutral"))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 0, out


def test_b_a_rename_explains_both_sides(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.isbar"] = dev["variables"].pop("bbb.isfoo")
    ch = add(changes_doc(), entry(4, "renamed", old_name="bbb.isfoo", new_name="bbb.isbar"))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 0, out


def test_b_a_new_tombstone_of_a_live_name_fails(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    ch = add(changes_doc(), entry(4, "removed", var="bbb.isfoo", last_tags=["v1"], neutral_then=1))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 1 and "C0004 tombstones bbb.isfoo, which the head's dev.json still holds" in out


# --- (c) a tombstoned name or selector value reused ---------------------------------------------------------------

def test_c_a_tombstoned_variable_reappearing_fails_even_with_an_added_entry(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.gone"] = var(0)
    ch = add(changes_doc(), entry(4, "added", var="bbb.gone", neutral=0, neutral_status="presumed"))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 1 and "bbb.gone reuses a tombstoned name (latest entry C0001)" in out


def test_c_a_tombstoned_routine_reappearing_fails(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["packages"]["bbb"]["routines"] = ["allocate", "exmain", "oldmodel", "oldsolve"]
    ch = add(changes_doc(), entry(4, "added", routine="bbb.oldmodel"))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 1 and "bbb.oldmodel reuses a tombstoned name (latest entry C0003)" in out


def test_c_a_tombstoned_name_reused_as_an_excluded_name_fails(cd, repo):
    ex = excl_doc()
    ex["classes"]["output"]["bbb.gone"] = {"group": "Comflo", "basis": "a new output"}
    rc, out = run(cd, repo, excl=ex, body="Compat criteria: changed, a new output")
    assert rc == 1 and "bbb.gone reuses a tombstoned name" in out


def test_c_a_renamed_old_name_reappearing_fails(cd, repo):
    base = changes_doc()
    base["entries"].append(entry(4, "renamed", old_name="bbb.isold", new_name="bbb.isfoo"))
    repo.git("checkout", "-q", "main")
    repo.base = repo.write(docs_files(with_entries(dev_doc(), "C0004"), base, excl_doc()))
    repo.git("checkout", "-q", "-B", "pr")
    dev = with_entries(dev_doc(), "C0004", "C0005")
    dev["variables"]["bbb.isold"] = var(0)
    rc, out = run(cd, repo, dev=dev, changes=add(base, entry(5, "added", var="bbb.isold", neutral=0)))
    assert rc == 1 and "bbb.isold reuses a tombstoned name (latest entry C0004)" in out
    assert "bbb.isfoo reuses" not in out


def test_c_the_latest_entry_decides(cd, repo):
    # bbb.back was removed (C0002) and re-added later: live, so it may appear (C0182 -> C0240 in the real log)
    base = changes_doc()
    base["entries"].append(entry(4, "added", var="bbb.back", neutral=0, neutral_status="presumed"))
    files = docs_files(with_entries(dev_doc(), "C0004"), base, excl_doc())
    repo.git("checkout", "-q", "main")
    repo.base = repo.write(files)
    repo.git("checkout", "-q", "-B", "pr")
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.back"] = var(0)
    rc, out = run(cd, repo, dev=dev, changes=base)
    assert "reuses a tombstoned name" not in out
    assert "var bbb.back added has no new entry" in out  # still needs its own entry (a)(b)


def test_c_a_tombstone_outside_the_tips_history_does_not_count(cd, repo):
    # an entry that the base's dev.json does not list (a v8-only change) tombstones nothing on the tip
    dev = with_entries(dev_doc(), "C0004")
    dev["entries"] = ["C0002", "C0003", "C0004"]
    base_dev = copy.deepcopy(dev_doc())
    base_dev["entries"] = ["C0002", "C0003"]
    repo.git("checkout", "-q", "main")
    repo.base = repo.write(docs_files(base_dev, changes_doc(), excl_doc()))
    repo.git("checkout", "-q", "-B", "pr")
    dev["variables"]["bbb.gone"] = var(0)
    ch = add(changes_doc(), entry(4, "added", var="bbb.gone", neutral=0, neutral_status="presumed"))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 0, out


def test_c_a_default_set_to_a_tombstoned_selector_value_fails(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.methx"]["value"] = 33
    ch = add(changes_doc(), entry(4, "default-changed", var="bbb.methx", old=22, new=33))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 1 and "bbb.methx defaults to 33, a selector value tombstoned by C0003" in out
    dev["variables"]["bbb.methx"]["value"] = 44
    ch = add(changes_doc(), entry(4, "default-changed", var="bbb.methx", old=22, new=44))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 0, out


def test_c_an_indexed_selector_value_compares_its_element(cd, repo):
    # selected_by "bbb.arr[1] == 5": the element at Python index 1 of the C-order elements, any element without index
    base = changes_doc()
    base["entries"].append(entry(4, "model-removed", routines=["bbb.oldsolve"], selected_by=["bbb.arr[1] == 5"],
                                 last_tags=["v1"], archive="v1"))
    base_dev = with_entries(dev_doc(), "C0004")
    base_dev["packages"]["bbb"]["routines"] = ["allocate", "exmain"]
    base_dev["variables"]["bbb.arr"] = var({"shape": [3], "data": [5, 0, 0]})
    repo.git("checkout", "-q", "main")
    repo.base = repo.write(docs_files(base_dev, base, excl_doc()))
    repo.git("checkout", "-q", "-B", "pr")
    dev = with_entries(base_dev, "C0005")
    dev["variables"]["bbb.arr"] = var({"shape": [3], "data": [5, 5, 0]})
    ch = add(base, entry(5, "default-changed", var="bbb.arr", old={"shape": [3], "data": [5, 0, 0]},
                         new={"shape": [3], "data": [5, 5, 0]}))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 1 and "bbb.arr[1] defaults to 5, a selector value tombstoned by C0004" in out
    dev["variables"]["bbb.arr"] = var({"shape": [3], "data": [5, 0, 5]})  # element 2 only: not selected
    ch = add(base, entry(5, "default-changed", var="bbb.arr", old={"shape": [3], "data": [5, 0, 0]},
                         new={"shape": [3], "data": [5, 0, 5]}))
    rc, out = run(cd, repo, dev=dev, changes=ch)
    assert rc == 0, out


def test_c_selector_elements_and_matches(cd):
    v = {"type": "integer", "value": {"shape": [2, 3], "data": [1, 2, 3, 4, 5, 6]}}  # Fortran order: a[i,j]
    # C order: a[0,0] a[0,1] a[0,2] a[1,0] ... = 1 3 5 2 4 6
    assert [cd.selector_elements(v, i)[0] for i in range(6)] == [1, 3, 5, 2, 4, 6]
    assert cd.selector_elements(v, -1) == [6] and cd.selector_elements(v, 6) == []
    assert sorted(cd.selector_elements(v, None)) == [1, 2, 3, 4, 5, 6]
    fill = {"type": "double", "value": {"shape": [4], "fill": 33}}
    assert cd.selector_selects(fill, None, 33) and cd.selector_selects(fill, 3, 33.0)
    assert not cd.selector_selects(fill, 4, 33)
    assert cd.selector_selects({"type": "double", "value": 1.0}, None, 1)
    assert cd.selector_selects({"type": "character*8", "value": "dnbot   "}, None, "dnbot")
    assert not cd.selector_selects({"type": "integer", "value": 33}, None, "33")
    assert cd.selector_selects({"type": "double", "value": "nan"}, None, "nan") is False
    assert not cd.selector_selects({"type": "integer", "unreadable": "x"}, None, 33)
    assert not cd.selector_selects(None, None, 33)


SELECTORS_OK = [("bbb.methx=33", ("bbb.methx", None, "==", 33)), ("bbb.methx == 33", ("bbb.methx", None, "==", 33)),
                ("com.geometry='dnbot'", ("com.geometry", None, "==", "dnbot")),
                ("bbb.arr[2] >= -1.5", ("bbb.arr", 2, ">=", -1.5)), ("bbb.x != 0", ("bbb.x", None, "!=", 0)),
                ("bbb.x[-1] < 4", ("bbb.x", -1, "<", 4)), (" api.y <= 1e3 ", ("api.y", None, "<=", 1000.0))]
SELECTORS_BAD = ["isfoo on", 3, None, "", "bbb.methx", "bbb.methx == foo", "bbb.x == 1 == 2", "xyz.a == 1",
                 "bbb.x[1.5] == 1", "bbb.x == True", "__import__('os').system('true') == 0", "bbb.x in (1, 2)",
                 "bbb.x == 1 + 1", "bbb.x.y == 1", "bbb.x == +1", "bbb.x =< 1", "bbb.x = = 1", "bbb.x == [1]"]


def test_selector_grammar(cd):
    for text, want in SELECTORS_OK:
        assert cd.parse_selector(text) == want, text
    for text in SELECTORS_BAD:
        with pytest.raises(ValueError):
            cd.parse_selector(text)


def test_selector_grammar_matches_t257s_parse_selector(cd):
    if not os.path.exists(RESTORE):
        pytest.skip("src/uedge/compat/restore.py (T257) is not in this tree")
    restore = _load("restore_for_check", RESTORE)
    ops = {v: k for k, v in cd.SELECTOR_OPS.items()}
    for text, want in SELECTORS_OK:
        name, index, op, lit = restore.parse_selector(text)
        assert (name, index, cd.SELECTOR_OPS[op], lit) == want, text
    for text in SELECTORS_BAD:
        if isinstance(text, str):
            with pytest.raises(ValueError):
                restore.parse_selector(text)
    assert set(ops) == {"==", "!=", "<", "<=", ">", ">="}


def test_selectors_a_new_entry_with_an_item_outside_the_grammar_fails(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["packages"]["bbb"]["routines"] = ["allocate", "exmain"]
    body = "Models removed: C0004"
    for item in ("isfoo on", "bbb.methx", "bbb.methx == foo"):
        ch = add(changes_doc(), entry(4, "model-removed", routines=["bbb.oldsolve"], selected_by=["bbb.methx=44", item],
                                      last_tags=["v1"], archive="v1"))
        rc, out = run(cd, repo, dev=dev, changes=ch, body=body)
        assert rc == 1 and "C0004: selected_by item {} is outside the selector grammar".format(json.dumps(item)) \
            in out, out
    ch = add(changes_doc(), entry(4, "model-removed", routines=["bbb.oldsolve"],
                                  selected_by=["bbb.methx=44", "bbb.methx[0] != 22", "com.nx > 5"],
                                  last_tags=["v1"], archive="v1"))
    rc, out = run(cd, repo, dev=dev, changes=ch, body=body)
    assert rc == 0, out


def test_selectors_filling_an_unknown_selected_by_is_checked(cd, repo):
    base = changes_doc()
    base["entries"][2]["selected_by"] = "unknown"
    repo.git("checkout", "-q", "main")
    repo.base = repo.write(docs_files(dev_doc(), base, excl_doc()))
    repo.git("checkout", "-q", "-B", "pr")
    ch = copy.deepcopy(base)
    ch["entries"][2]["selected_by"] = ["bbb.methx on"]
    rc, out = run(cd, repo, changes=ch)
    assert rc == 1 and "C0003: selected_by item \"bbb.methx on\" is outside the selector grammar" in out
    ch["entries"][2]["selected_by"] = ["bbb.methx = 33"]
    rc, out = run(cd, repo, changes=ch)
    assert rc == 0, out


def test_c_a_history_item_with_another_operator_is_a_note(cd, repo):
    base = changes_doc()
    base["entries"][2]["selected_by"] = ["bbb.methx > 30", "bbb.methx on"]
    repo.git("checkout", "-q", "main")
    repo.base = repo.write(docs_files(dev_doc(), base, excl_doc()))
    repo.git("checkout", "-q", "-B", "pr")
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.methx"]["value"] = 33
    rc, out = run(cd, repo, dev=dev, changes=add(base, entry(4, "default-changed", var="bbb.methx", old=22, new=33)))
    assert rc == 0, out
    assert "note: C0003: selected_by item \"bbb.methx > 30\" compares with >: only == items are checked" in out
    assert "note: C0003: selected_by item \"bbb.methx on\" is outside the selector grammar (not checkable)" in out


# --- (d) Fortran, .v or Python without a Models removed line ------------------------------------------------------

@pytest.mark.parametrize("path", ["bbb/odesetup.m", "bbb/bbb.v", "api/new.F90", "com/x.f", "src/uedge/rundt.py"])
def test_d_a_source_change_needs_models_removed(cd, repo, path):
    rc, out = run(cd, repo, files={path: "changed\n"})
    assert rc == 1 and "missing: Models removed: none, or Models removed:" in out
    rc, out = run(cd, repo, files={path: "changed again\n"}, body="Some text.\n\n- Models removed: none\n")
    assert rc == 0, out


@pytest.mark.parametrize("path", ["tests/yldot/x.py", "tests/compat/a.f", "docs/x.md", "pyscripts/a.py", "bbb/x.F",
                                  "src/uedge/compat/restore.py"])
def test_d_other_paths_need_no_models_removed(cd, repo, path):
    rc, out = run(cd, repo, files={path: "x\n"})
    assert rc == 0 and "required: nothing" in out, out


def test_d_the_declared_ids_are_the_new_model_removed_entries(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["packages"]["bbb"]["routines"] = ["allocate", "exmain"]
    ch = add(changes_doc(), entry(4, "model-removed", routines=["bbb.oldsolve"], selected_by=["bbb.methx=44"],
                                  last_tags=["v1"], archive="v1"))
    for body, ok, text in (("", False, "missing: Models removed:"),
                           ("Models removed: none", False, "but the PR adds model-removed entries C0004"),
                           ("Models removed: C0005", False, "names C0005, which is not a new model-removed entry"),
                           ("Models removed: maybe", False, "is neither none nor a list of entry ids"),
                           ("<!-- Models removed: C0004 -->", False, "missing: Models removed:"),
                           ("```\nModels removed: C0004\n```", False, "missing: Models removed:"),
                           ("**Models removed:** `C0004` (the old solver)", True, "")):
        rc, out = run(cd, repo, dev=dev, changes=ch, files={"bbb/odesetup.m": body + "\n"}, body=body)
        assert (rc == 0) == ok and text in out, (body, out)


def test_d_parse_models_removed(cd):
    assert cd.parse_models_removed("none") == ("none", [])
    assert cd.parse_models_removed("None (refactor)") == ("none", [])
    assert cd.parse_models_removed("C0251, C0252") == ("ids", ["C0251", "C0252"])
    assert cd.parse_models_removed("none C0251")[0] == "malformed"
    assert cd.parse_models_removed("nonesuch")[0] == "malformed"
    assert cd.parse_models_removed("")[0] == "malformed"


# --- (e) an existing entry edited ---------------------------------------------------------------------------------

def test_e_editing_an_entry_fails(cd, repo):
    ch = changes_doc()
    ch["entries"][0]["neutral_then"] = 1
    rc, out = run(cd, repo, changes=ch)
    assert rc == 1 and "C0001 edited (neutral_then)" in out
    ch = changes_doc()
    ch["entries"][1]["reason"] = "rewritten"
    rc, out = run(cd, repo, changes=ch)
    assert rc == 1 and "C0002 edited (reason)" in out


def test_e_removing_or_reordering_entries_fails(cd, repo):
    ch = changes_doc()
    ch["entries"] = ch["entries"][:2]
    rc, out = run(cd, repo, changes=ch)
    assert rc == 1 and "entries are never removed" in out


def test_e_filling_an_unknown_or_a_null_commit_passes(cd, repo):
    ch = changes_doc()
    ch["entries"][2]["reason"] = "Removes the old model (#99)"  # was "unknown"
    ch["entries"][2]["commit"] = "a" * 40  # was absent
    rc, out = run(cd, repo, changes=ch)
    assert rc == 0, out
    ch["entries"][2]["commit"] = "b" * 40
    repo.git("checkout", "-q", "main")
    repo.base = repo.write(docs_files(dev_doc(), changes_doc(), excl_doc()))
    base = changes_doc()
    base["entries"][2]["commit"] = "a" * 40
    repo.base = repo.write(docs_files(dev_doc(), base, excl_doc()))
    repo.git("checkout", "-q", "-B", "pr")
    rc, out = run(cd, repo, changes=ch)  # a filled commit is not rewritten
    assert rc == 1 and "C0003 edited (commit" in out


def test_e_history_rule(cd):
    old = {"id": "C1", "kind": "added", "var": "bbb.x", "neutral": 0, "neutral_status": "unknown", "commit": None}
    assert cd.changed_fields(old, dict(old, neutral_status="non-neutral", neutral=1, default=0, commit="c" * 40)) == []
    assert cd.changed_fields(old, dict(old, neutral=1)) == ["neutral"]
    assert cd.changed_fields(old, {k: v for k, v in old.items() if k != "neutral"}) == ["neutral"]


# --- (f) exclusions.json changed without a reclassified entry ------------------------------------------------------

def test_f_a_class_move_without_reclassified_fails(cd, repo):
    dev = dev_doc()
    del dev["variables"]["bbb.ftol"]
    dev["counts"].update(tracked=3, excluded=3)
    ex = excl_doc()
    ex["classes"]["output"]["bbb.ftol"] = {"group": "Grp", "basis": "an output after all"}
    rc, out = run(cd, repo, dev=dev, excl=ex, body="Compat criteria: changed: ftol is an output")
    assert rc == 1 and "bbb.ftol moves tracked -> output without a reclassified entry" in out
    assert "var bbb.ftol removed has no new entry" not in out  # judged once, by (f)


def test_f_a_class_move_with_reclassified_passes(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    del dev["variables"]["bbb.ftol"]
    dev["counts"].update(tracked=3, excluded=3)
    ex = excl_doc()
    ex["classes"]["output"]["bbb.ftol"] = {"group": "Grp", "basis": "an output after all"}
    body = "Compat criteria: changed: ftol is an output"
    good = add(changes_doc(), entry(4, "reclassified", var="bbb.ftol", old_class="tracked", new_class="output",
                                    value_at_change=1e-10))
    rc, out = run(cd, repo, dev=dev, excl=ex, changes=good, body=body)
    assert rc == 0, out
    for bad, text in ((dict(old_class="state"), "the PR moves it tracked -> output"),
                      (dict(value_at_change=0.0), "value_at_change 0.0 is not the tracked value 1e-10")):
        e = entry(4, "reclassified", var="bbb.ftol", old_class="tracked", new_class="output", value_at_change=1e-10)
        e.update(bad)
        rc, out = run(cd, repo, dev=dev, excl=ex, changes=add(changes_doc(), e), body=body)
        assert rc == 1 and text in out, out


def test_f_a_move_into_the_tracked_set_needs_reclassified(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    dev["variables"]["bbb.fnix"] = var(0.0, "double")
    ex = excl_doc()
    del ex["classes"]["output"]["bbb.fnix"]
    body = "Compat criteria: changed: fnix is an input"
    rc, out = run(cd, repo, dev=dev, excl=ex,
                  changes=add(changes_doc(), entry(4, "added", var="bbb.fnix", neutral=0.0)), body=body)
    assert rc == 1 and "bbb.fnix moves output -> tracked without a reclassified entry" in out
    ch = add(changes_doc(), entry(4, "reclassified", var="bbb.fnix", old_class="output", new_class="tracked",
                                  value_at_change=0.0))
    rc, out = run(cd, repo, dev=dev, excl=ex, changes=ch, body=body)
    assert rc == 0, out


def test_f_reclassified_needs_a_name_with_a_class_at_the_base(cd, repo):
    dev = with_entries(dev_doc(), "C0004")
    ch = add(changes_doc(), entry(4, "reclassified", var="bbb.brandnew", old_class="tracked", new_class="output",
                                  value_at_change=0))
    ex = excl_doc()
    ex["classes"]["output"]["bbb.brandnew"] = {"group": "Grp", "basis": "new"}
    rc, out = run(cd, repo, dev=dev, excl=ex, changes=ch, body="Compat criteria: changed: new output")
    assert rc == 1 and "reclassifies bbb.brandnew, which has no class at the merge base" in out


def _moved_on_main(repo):
    """main: the base, then a commit that moves bbb.ftol tracked -> output without an entry (as B3 did with api.avgz);
    the PR branches from it. Returns the moving commit."""
    dev = dev_doc()
    del dev["variables"]["bbb.ftol"]
    ex = excl_doc()
    ex["classes"]["output"]["bbb.ftol"] = {"group": "Grp", "basis": "an output after all"}
    repo.git("checkout", "-q", "main")
    repo.base = repo.write(docs_files(dev, changes_doc(), ex))
    repo.git("checkout", "-q", "-B", "pr")
    return repo.base, dev, ex


def test_f_a_backfill_names_the_commit_that_made_the_move(cd, repo):
    first = repo.git("rev-parse", "main")
    move, dev, ex = _moved_on_main(repo)
    dev = with_entries(dev, "C0004")
    good = dict(var="bbb.ftol", old_class="tracked", new_class="output", value_at_change=1e-10, commit=move)
    rc, out = run(cd, repo, dev=dev, excl=ex, changes=add(changes_doc(), entry(4, "reclassified", **good)))
    assert rc == 0, out
    assert "note: C0004 backfills the move of bbb.ftol tracked -> output made by {}".format(move[:12]) in out
    assert "explains no difference" not in out
    side = repo.write({"side.txt": "x"})  # on pr: no ancestor of the merge base
    for bad, text in ((dict(commit=None), "a backfill names in commit the commit that made the move"),
                      (dict(commit=first), "its commit {} moves it (no class) -> tracked".format(first[:12])),  # the root
                      (dict(commit=side), "its commit {} is not an ancestor of the merge base".format(side[:12])),
                      (dict(commit="1" * 40), "is not an ancestor of the merge base"),
                      (dict(value_at_change=0.0), "value_at_change 0.0 is not the tracked value 1e-10 at"),
                      (dict(new_class="state"), "the PR moves it output -> output")):
        e = entry(4, "reclassified", **dict(good, **bad))
        rc, out = run(cd, repo, dev=dev, excl=ex, changes=add(changes_doc(), e))
        assert rc == 1 and text in out, (bad, out)


def test_f_a_backfill_of_a_move_already_recorded_fails(cd, repo):
    move, dev, ex = _moved_on_main(repo)
    good = dict(var="bbb.ftol", old_class="tracked", new_class="output", value_at_change=1e-10, commit=move)
    # twice in the PR
    rc, out = run(cd, repo, dev=with_entries(dev, "C0004", "C0005"), excl=ex,
                  changes=add(changes_doc(), entry(4, "reclassified", **good), entry(5, "reclassified", **good)))
    assert rc == 1 and "C0005 reclassifies bbb.ftol tracked -> output, a move the PR does not make (a backfill): " \
        "the move is already recorded by C0004" in out, out
    # already in the merge base's log
    base = add(changes_doc(), entry(4, "reclassified", **good))
    repo.git("checkout", "-q", "main")
    repo.base = repo.write(docs_files(with_entries(dev, "C0004"), base, ex))
    repo.git("checkout", "-q", "-B", "pr")
    rc, out = run(cd, repo, dev=with_entries(dev, "C0004", "C0005"), excl=ex,
                  changes=add(base, entry(5, "reclassified", **good)))
    assert rc == 1 and "the move is already recorded by C0004" in out, out


def test_f_a_backfill_into_the_tracked_set_takes_the_value_after_the_move(cd, repo):
    dev = dev_doc()
    dev["variables"]["bbb.fnix"] = var(0.5, "double")
    ex = excl_doc()
    del ex["classes"]["output"]["bbb.fnix"]
    repo.git("checkout", "-q", "main")
    move = repo.base = repo.write(docs_files(dev, changes_doc(), ex))
    repo.git("checkout", "-q", "-B", "pr")
    e = entry(4, "reclassified", var="bbb.fnix", old_class="output", new_class="tracked", value_at_change=0.5,
              commit=move)
    rc, out = run(cd, repo, dev=with_entries(dev, "C0004"), excl=ex, changes=add(changes_doc(), e))
    assert rc == 0 and "C0004 backfills the move of bbb.fnix output -> tracked" in out, out
    e["value_at_change"] = 0.0
    rc, out = run(cd, repo, dev=with_entries(dev, "C0004"), excl=ex, changes=add(changes_doc(), e))
    assert rc == 1 and "value_at_change 0.0 is not the tracked value 0.5" in out


def test_f_the_committed_backfills_pass_against_their_commit(cd):
    # C0251-C0253: api.avgz, api.avgz2, api.xno moved tracked -> derived by B3 (#194) without entries (owner, T261)
    schema = cd.load_schema()
    byid = {e["id"]: e for e in schema.load(schema.data_path("changes.json"))["entries"]}
    want = {"C0251": "api.avgz", "C0252": "api.avgz2", "C0253": "api.xno"}
    assert {i: byid[i]["var"] for i in want} == want
    assert {(byid[i]["kind"], byid[i]["old_class"], byid[i]["new_class"]) for i in want} == {
        ("reclassified", "tracked", "derived")}
    sha = byid["C0251"]["commit"]
    r = subprocess.run(["git", "-C", ROOT, "cat-file", "-e", sha + "^{commit}"], capture_output=True)
    if r.returncode != 0:
        pytest.skip("commit %s is not in this clone" % sha[:12])
    past = cd.past_docs(ROOT, "HEAD", {"entries": []}, {"entries": [byid[i] for i in want]})
    before, after = past[sha]["before"], past[sha]["after"]
    for i, n in want.items():
        assert n in before[DEV]["variables"] and n not in after[DEV]["variables"]
        assert n in after[EXCL]["classes"]["derived"]
        assert json.dumps(byid[i]["value_at_change"], sort_keys=True) == json.dumps(
            before[DEV]["variables"][n]["value"], sort_keys=True)


def test_f_a_new_excluded_name_and_a_basis_edit_need_no_entry(cd, repo):
    ex = excl_doc()
    ex["classes"]["output"]["bbb.brandnew"] = {"group": "Grp", "basis": "a new output"}
    ex["classes"]["state"]["bbb.ni"]["basis"] = "the ion density"
    rc, out = run(cd, repo, excl=ex, body="Compat criteria: changed: a new output, a better basis")
    assert rc == 0, out
    assert "new excluded names (no entry needed): bbb.brandnew" in out and "basis, group or tags edited" in out


def test_f_a_name_dropped_from_exclusions_is_a_note(cd, repo):
    ex = excl_doc()
    del ex["classes"]["output"]["bbb.fnix"]
    rc, out = run(cd, repo, excl=ex, body="Compat criteria: changed: fnix is gone from the code")
    assert rc == 0 and "names no longer listed and not tracked (no entry needed): bbb.fnix" in out, out


def test_a_a_default_that_is_equal_as_a_number_is_no_difference(cd, repo):
    dev = dev_doc()
    dev["variables"]["bbb.isfoo"]["value"] = 1.0  # == 1, as seed_changes.diffs reads it
    rc, out = run(cd, repo, dev=dev)
    assert rc == 0 and "required: nothing" in out, out


def test_f_tracked_and_excluded_at_once_fails(cd, repo):
    ex = excl_doc()
    ex["classes"]["output"]["bbb.isfoo"] = {"group": "Grp", "basis": "x"}
    rc, out = run(cd, repo, excl=ex, body="Compat criteria: changed: x")
    assert rc == 1 and "bbb.isfoo is both tracked (dev.json) and excluded" in out


def test_f_dev_json_must_follow_exclusions_json(cd, repo):
    ex = excl_doc()
    ex["classes"]["state"]["bbb.ni"]["basis"] = "the ion density"
    files = docs_files(dev_doc(), changes_doc(), ex)
    files[DEV] = docs_files(dev_doc(), changes_doc(), excl_doc())[DEV]  # dev.json not regenerated
    rc, out = run(cd, repo, files=files, body="Compat criteria: changed: basis")
    assert rc == 1 and "exclusions_sha256 is not the SHA-256 of the head's exclusions.json" in out


# --- (g) what the build check sees, without Compat criteria: changed ----------------------------------------------

@pytest.mark.parametrize("path", ["src/uedge/compat/snapshot.py", "src/uedge/compat/schema.py",
                                  "tools/compat/check_defaults.py", ".github/workflows/compat-guard.yml",
                                  ".github/workflows/compat-build-check.yml", "tests/compat/build_check.py",
                                  "tests/compat/test_build_check.py"])
def test_g_criteria_paths_need_the_declaration(cd, repo, path):
    body = "Models removed: none"
    rc, out = run(cd, repo, files={path: "changed\n"}, body=body)
    assert rc == 1 and "missing: Compat criteria: changed with a justification" in out, out
    rc, out = run(cd, repo, files={path: "changed 2\n"}, body=body + "\nCompat criteria: changed")
    assert rc == 1 and "missing: a justification for Compat criteria: changed" in out, out
    rc, out = run(cd, repo, files={path: "changed 3\n"}, body=body + "\nCompat criteria: changed\n\nwhy: it must\n")
    assert rc == 0, out


def test_g_compat_criteria_unchanged_is_no_declaration(cd, repo):
    rc, out = run(cd, repo, files={"src/uedge/compat/snapshot.py": "changed\n"},
                  body="Models removed: none\nCompat criteria: unchanged")
    assert rc == 1 and "missing: Compat criteria: changed with a justification" in out


def test_g_the_pr_template_passes_an_ai_layer_change_and_names_the_triggers(cd, repo):
    template = open(os.path.join(ROOT, ".github", "PULL_REQUEST_TEMPLATE.md")).read()
    rc, out = run(cd, repo, files={".claude/x.md": "x\n"}, body=template)
    assert rc == 0 and "required: nothing" in out, out
    rc, out = run(cd, repo, files={"bbb/odesetup.m": "c x\n"}, body=template)  # Models removed: none as written
    assert rc == 0, out
    for p in cd.CRITERIA_PATHS[:3]:
        assert p in template, p


def test_g_a_keyword_inside_prose_is_no_declaration(cd, repo):
    rc, out = run(cd, repo, files={"src/uedge/compat/snapshot.py": "changed\n"},
                  body="Models removed: none\nThis PR needs no Compat criteria: changed line, it says.")
    assert rc == 1 and "missing: Compat criteria: changed with a justification" in out


def test_g_exclusions_json_needs_the_declaration(cd, repo):
    ex = excl_doc()
    ex["classes"]["state"]["bbb.ni"]["basis"] = "the ion density"
    rc, out = run(cd, repo, excl=ex)
    assert rc == 1 and "the PR changes src/uedge/compat/data/exclusions.json" in out
    rc, out = run(cd, repo, excl=ex, body="* **Compat criteria: changed** — a clearer basis text")
    assert rc == 0, out


def test_g_deleting_a_criteria_path_needs_the_declaration(cd, repo):
    rc, out = run(cd, repo, files={"src/uedge/compat/snapshot.py": None}, body="Models removed: none")
    assert rc == 1 and "src/uedge/compat/snapshot.py" in out


# --- (h) an entry not appended to dev.json's entries ---------------------------------------------------------------

def test_h_a_new_entry_must_be_in_dev_entries(cd, repo):
    ch = add(changes_doc(), entry(4, "behaviour-changed", summary="results move"))
    rc, out = run(cd, repo, changes=ch)
    assert rc == 1 and "C0004 is a new entry, not appended to dev.json's entries" in out
    rc, out = run(cd, repo, changes=ch, dev=with_entries(dev_doc(), "C0004"))
    assert rc == 0, out


def test_h_a_new_entry_of_an_added_tag_snapshot_passes(cd, repo):
    ch = add(changes_doc(), entry(4, "behaviour-changed", summary="a v8-line change"))
    tag = dev_doc()
    tag.update(tag="v8.9.9", commit="c" * 40, uedge_version="8.9.9", entries=["C0001", "C0004"])
    rc, out = run(cd, repo, changes=ch, files={DATA + "snapshots/v8.9.9.json": dump(tag)})
    assert rc == 0, out


def _tag_snap(**kw):
    tag = dev_doc()
    tag.update(tag="v8.9.9", commit="c" * 40, uedge_version="8.9.9", entries=["C0001", "C0004"])
    tag.update(kw)
    return tag


def test_h_a_junk_added_snapshot_excuses_nothing(cd, repo):
    ch = add(changes_doc(), entry(4, "behaviour-changed", summary="a v8-line change"))
    rc, out = run(cd, repo, changes=ch, files={DATA + "snapshots/zz.json": dump({"entries": ["C0004"]})})
    assert rc == 1
    assert "snapshots/zz.json: added snapshot is no valid tag snapshot" in out
    assert "C0004 is a new entry, not appended to dev.json's entries" in out


def test_h_an_added_snapshot_named_other_than_its_tag_excuses_nothing(cd, repo):
    ch = add(changes_doc(), entry(4, "behaviour-changed", summary="a v8-line change"))
    rc, out = run(cd, repo, changes=ch, files={DATA + "snapshots/other.json": dump(_tag_snap())})
    assert rc == 1
    assert "snapshots/other.json: added snapshot is named other, its tag is v8.9.9" in out
    assert "C0004 is a new entry, not appended to dev.json's entries" in out


def test_h_an_added_snapshot_that_does_not_parse_is_an_error(cd, repo):
    ch = add(changes_doc(), entry(4, "behaviour-changed", summary="a v8-line change"))
    rc, out = run(cd, repo, changes=ch, dev=with_entries(dev_doc(), "C0004"),
                  raw={DATA + "snapshots/v8.9.9.json": "{not json"})
    assert rc == 1 and "snapshots/v8.9.9.json: added snapshot does not parse" in out


def test_h_a_nested_added_snapshot_excuses_nothing(cd, repo):
    ch = add(changes_doc(), entry(4, "behaviour-changed", summary="a v8-line change"))
    tag = dev_doc()
    tag.update(tag="v8.9.9", commit="c" * 40, uedge_version="8.9.9", entries=["C0001", "C0004"])
    rc, out = run(cd, repo, changes=ch, files={DATA + "snapshots/sub/v8.9.9.json": dump(tag)})
    assert rc == 1 and "C0004 is a new entry, not appended" in out, out


def test_h_dropping_or_inventing_dev_entries_fails(cd, repo):
    dev = dev_doc()
    dev["entries"] = ["C0001", "C0002"]
    rc, out = run(cd, repo, dev=dev)
    assert rc == 1 and "entries drops C0003" in out
    rc, out = run(cd, repo, dev=with_entries(dev_doc(), "C0009"))
    assert rc == 1 and "names ids changes.json lacks: C0009" in out


# --- documents ----------------------------------------------------------------------------------------------------

def test_head_documents_must_validate_and_exist(cd, repo):
    ch = add(changes_doc(), entry(9, "behaviour-changed", summary="x"))  # C0009 after C0003: not consecutive
    rc, out = run(cd, repo, changes=ch, dev=with_entries(dev_doc(), "C0009"))
    assert rc == 1 and "expected C0004 (unique, consecutive from C0001)" in out
    rc, out = run(cd, repo, raw={CHANGES: "{not json"})
    assert rc == 1 and "does not parse at the head" in out
    rc, out = run(cd, repo, raw={CHANGES: None})
    assert rc == 1 and "changes.json: deleted by the PR" in out


def test_usage_errors_exit_2(cd, repo, monkeypatch):
    lines = []
    assert cd.check(repo.path, "nosuchrev", repo.base, "", out=lines.append) == 2
    assert "unknown revision" in lines[-1]
    monkeypatch.delenv("PR_BODY", raising=False)
    assert cd.main(["x", "check", "--base", repo.base, "--head", repo.base, "--repo", repo.path],
                   out=lines.append) == 2


def test_output_is_one_line_per_message_and_the_summary_is_fenced(cd, repo, tmp_path):
    dev = dev_doc()
    dev["variables"]["bbb.isfoo"]["value"] = "a\nb"
    head = repo.write(docs_files(dev, changes_doc(), excl_doc()))
    lines = []
    summary = tmp_path / "summary.md"
    rc = cd.check(repo.path, repo.base, head, "", summary=str(summary), out=lines.append)
    assert rc == 1 and all("\n" not in x for x in lines) and any("a\\\\nb" in x or "a\\nb" in x for x in lines)
    text = summary.read_text()
    assert text.startswith("### compat data check\n\n~~~~text\n") and text.rstrip().endswith("~~~~")
    assert all(x.startswith("    ") for x in text.split("~~~~text\n")[1].split("\n~~~~")[0].splitlines())


# --- the checker never imports or runs head code --------------------------------------------------------------------

def test_head_code_is_never_imported_or_run(cd, repo, tmp_path):
    marker = tmp_path / "ran"
    evil = "open({!r}, 'w').write('head code ran')\nraise SystemExit(0)\n".format(str(marker))
    dev = dev_doc()
    dev["variables"]["bbb.isfoo"]["value"] = 0  # a default change without an entry: the base's rules must fail it
    rc, out = run(cd, repo, dev=dev, files={"tools/compat/check_defaults.py": evil,
                                            "src/uedge/compat/schema.py": evil,
                                            "src/uedge/compat/__init__.py": evil,
                                            "conftest.py": evil},
                  body="Compat criteria: changed: test\nModels removed: none")
    assert not marker.exists()
    assert rc == 1 and "var bbb.isfoo default-changed has no new entry" in out


def test_the_checker_imports_the_standard_library_only():
    tree = ast.parse(open(CHECKER).read())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    stdlib = getattr(sys, "stdlib_module_names", None)
    allowed = {"argparse", "ast", "hashlib", "importlib", "json", "os", "re", "subprocess", "sys"}
    assert names <= allowed, names - allowed
    if stdlib:
        assert names <= set(stdlib)


def test_the_workflow_runs_the_default_branchs_checker_on_data():
    text = open(WORKFLOW).read()
    assert "pull_request_target:" in text and "persist-credentials: false" in text
    assert "name: compat data check" in text
    assert "python -I tools/compat/check_defaults.py check" in text
    assert "refs/pull/$PR_NUMBER/head:refs/remotes/pr/head" in text
    # no expression inside a run block (values reach the script through env: only), no checkout of the head
    blocks, cur = [], None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("run: |"):
            cur = len(line) - len(line.lstrip())
            continue
        if cur is not None:
            if s and len(line) - len(line.lstrip()) <= cur:
                cur = None
            else:
                blocks.append(line)
    assert blocks and not any("${{" in b for b in blocks)
    # the checkout takes the default branch: no ref: or repository: input; the head is never checked out or switched to
    assert not any(line.strip().startswith(("ref:", "repository:")) for line in text.splitlines())
    assert not any(w in b for b in blocks for w in ("git checkout", "git switch", "git worktree", "pip install"))


# --- the committed data, and parity with seed_changes ------------------------------------------------------------

def test_diffs_and_explanations_agree_with_seed_changes_on_the_history(cd):
    seed = _load("seed_changes_for_check", SEED)
    schema = cd.load_schema()
    changes = schema.load(schema.data_path("changes.json"))
    snaps = {n: schema.load(schema.data_path("snapshots", n + ".json")) for n in changes["graph"]}
    byid = {e["id"]: e for e in changes["entries"]}
    edges = 0
    for b, parents in sorted(changes["graph"].items()):
        for a in parents:
            edges += 1
            assert cd.diffs(snaps[a], snaps[b]) == seed.diffs(snaps[a], snaps[b]), (a, b)
            new = [byid[i] for i in sorted(set(snaps[b]["entries"]) - set(snaps[a]["entries"]))]
            for d in cd.diffs(snaps[a], snaps[b]):
                # every difference along the history is explained by the entries that edge adds, by the checker's
                # rules where seed_changes' hold (the checker also requires old values: the edge's)
                if any(seed.explains(e, d[0], d[1], snaps[b]) for e in new):
                    assert any(cd.explains(e, d, snaps[a], snaps[b]) for e in new), (a, b, d)
    assert edges >= 21


def test_the_committed_history_holds_no_tombstoned_live_name(cd):
    schema = cd.load_schema()
    changes = schema.load(schema.data_path("changes.json"))
    dev = schema.load(schema.data_path("snapshots", "dev.json"))
    state = cd.latest_state(changes["entries"], set(dev["entries"]))
    live = set(dev["variables"]) | cd.routines(dev)
    assert not [n for n in live if n in state and not state[n][1]]
    # the record's case: com.coronalimpfname removed by C0182, re-added by C0240: live
    assert state["com.coronalimpfname"] == ("C0240", True)


def test_check_on_this_repository_head_passes(cd):
    lines = []
    assert cd.check(ROOT, "HEAD", "HEAD", "", out=lines.append) == 0, lines
