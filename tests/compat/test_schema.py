"""tests/compat: the schema of the compat data and the committed files (T254). No build needed (conftest)."""
import copy
import json

import pytest

SHA = "0" * 64


def small_snapshot():
    return {
        "schema": 1, "kind": "snapshot", "entries": [], "exclusions_sha256": SHA, "forthon_methods": ["varlist"],
        "build": {"kind": "serial"}, "versions": {"python": "3"}, "platform": {"system": "Linux"},
        "reference_allocation": [], "packages": {"bbb": {"routines": ["allocate", "exmain"]}},
        "packages_absent": ["ncl"],
        "counts": {"exposed": 5, "excluded": 2, "tracked": 3, "unreadable": 1},
        "variables": {
            "bbb.ftol": {"group": "Lsode", "type": "double", "dynamic": False, "attrs": ["input"], "value": 1e-10},
            "bbb.isnion": {"group": "Ynorm", "type": "integer", "dynamic": False, "attrs": [],
                           "value": {"shape": [3], "data": [1, 0, 1]}},
            "bbb.lyni": {"group": "Bcond", "type": "double", "dynamic": True, "attrs": [], "unreadable": "unallocated"},
        },
    }


def small_exclusions():
    return {
        "schema": 1, "kind": "exclusions", "source": {},
        "classes": {"derived": {"com.nisp": {"group": "Dim", "basis": "nhsp + nzspt"}},
                    "state": {"bbb.ni": {"group": "Compla", "basis": "state"}}},
        "derived_when": {"com.nx": {"group": "Dim", "rules": [
            {"where": "com/comutil.m:25", "path": "allocate > com_set_dims", "condition": "(gengrid == 1)",
             "part": "all", "kind": "assign"}]}},
        "run_state_when": {"bbb.ftol": {"group": "Lsode", "relative_to": "pandf", "rules": [
            {"where": "bbb/pandf.m:1", "path": "pandf", "condition": "(isx == 1)", "part": "all", "kind": "assign"}]}},
    }


def small_changes():
    return {"schema": 1, "kind": "changes", "entries": [
        {"id": "C0001", "kind": "default-changed", "var": "bbb.isoldalbarea", "old": 1, "new": 0,
         "reason": "unknown", "source": "git history"},
        {"id": "C0002", "kind": "behaviour-changed", "summary": "x", "reason": "r", "source": "s"},
        {"id": "C0003", "kind": "added", "var": "bbb.isnewx", "neutral": 0, "reason": "r", "source": "s"},
        {"id": "C0004", "kind": "added", "routine": "bbb.newroutine", "reason": "r", "source": "s"},
    ]}


# --- the committed data -------------------------------------------------------------------------------------------

def test_schema_version(schema):
    assert schema.SCHEMA_VERSION == 1


def test_committed_exclusions_validate(schema):
    ex = schema.load(schema.data_path("exclusions.json"))
    assert schema.exclusions_problems(ex) == []
    # the owner-accepted classification (T253, 2026-12-03) as committed by T254, plus the two names only old tags
    # expose that T255 excluded (bbb.runid output, bbb.tend workspace), plus api.avgz, api.avgz2 and api.xno moved to
    # derived with their siblings read from the inelrad namelist (T258 rework, owner D11 review, 2026-12-04), plus
    # the nine Jacobian_restore plate-face arrays T291 added as workspace (bbb.isplfo ... bbb.uupplfo)
    assert {c: len(m) for c, m in ex["classes"].items()} == {
        "derived": 221, "import-set": 2, "output": 1421, "run-state": 18, "state": 14, "workspace": 937}
    assert (len(ex["derived_when"]), len(ex["run_state_when"])) == (143, 51)
    assert not any("daspk" in r["condition"] for e in ex["run_state_when"].values() for r in e["rules"])
    assert all(e.get("relative_to") == "pandf" for e in ex["run_state_when"].values())


def test_committed_dev_validates_and_holds_no_commit(schema):
    dev = schema.load(schema.data_path("snapshots", "dev.json"))
    assert schema.snapshot_problems(dev, dev=True) == []
    assert not {"tag", "commit", "uedge_version"} & set(dev)
    # the tip's history in the change log (T256: seed_changes.py), sorted ids that all exist
    ids = [e["id"] for e in schema.load(schema.data_path("changes.json"))["entries"]]
    assert dev["entries"] == sorted(dev["entries"]) and set(dev["entries"]) <= set(ids) and dev["entries"]
    assert dev["exclusions_sha256"] == schema.sha256_file(schema.data_path("exclusions.json"))


def test_committed_files_are_canonical(schema):
    for p in (schema.data_path("exclusions.json"), schema.data_path("snapshots", "dev.json")):
        with open(p) as f:
            text = f.read()
        assert schema.dumps(json.loads(text)) == text, p


# --- positive and negative cases per rule --------------------------------------------------------------------------

def test_small_documents_validate(schema):
    assert schema.snapshot_problems(small_snapshot(), dev=True) == []
    assert schema.exclusions_problems(small_exclusions()) == []
    assert schema.changes_problems(small_changes()) == []


def test_tag_snapshot_needs_tag_and_commit(schema):
    s = small_snapshot()
    assert any("needs tag and commit" in p for p in schema.snapshot_problems(s))
    s.update(tag="8.0.0rc1", commit=None)
    assert any("needs tag and commit" in p for p in schema.snapshot_problems(s))
    s.update(tag="8.0.0rc1", commit="d9b3604d", uedge_version="8.0.0rc1")
    assert schema.snapshot_problems(s) == []
    assert any("holds no tag" in p for p in schema.snapshot_problems(s, dev=True))


@pytest.mark.parametrize("mutate, expect", [
    (lambda s: s.pop("variables"), "missing 'variables'"),
    (lambda s: s.update(schema=2), "schema 2"),
    (lambda s: s.update(kind="exclusions"), "kind"),
    (lambda s: s.update(stray=1), "unknown keys"),
    (lambda s: s["variables"]["bbb.isnion"]["value"].update(shape=[4]), "shape [4] needs 4"),
    (lambda s: s["variables"]["bbb.isnion"]["value"].update(fill=1), "exactly one of fill, data"),
    (lambda s: s["variables"]["bbb.ftol"].update(unreadable="x"), "exactly one of value, unreadable"),
    (lambda s: s["variables"]["bbb.ftol"].pop("type"), "missing 'type'"),
    (lambda s: s["variables"].update({"xyz.a": s["variables"]["bbb.ftol"]}), "bad name"),
    (lambda s: s["variables"].update({"com.nx": s["variables"]["bbb.ftol"]}), "bad name"),
    (lambda s: s.update(entries=["C1"]), "entries"),
    (lambda s: s.update(entries=["C0001", "C0001"]), "duplicate"),
    (lambda s: s["packages"]["bbb"].update(routines=["b", "a"]), "routines"),
    (lambda s: s.update(packages_absent=["bbb"]), "both present and absent"),
    (lambda s: s["counts"].update(tracked=4), "counts.tracked"),
    (lambda s: s["counts"].update(unreadable=0), "counts.unreadable"),
    (lambda s: s["build"].update(kind="mpi"), "build: an object"),
    (lambda s: s.update(exclusions_sha256="abc"), "exclusions_sha256"),
    (lambda s: s.update(counts={}), "counts: integers"),
    (lambda s: s["counts"].update(tracked="3"), "counts: integers"),
    (lambda s: s.update(packages=[]), "packages: an object"),
    (lambda s: s.update(packages_absent="ncl"), "packages_absent: a list"),
    (lambda s: s["variables"]["bbb.ftol"].update(dynamic=0), "dynamic a bool"),
    (lambda s: s["variables"]["bbb.ftol"].update(attrs="input"), "attrs a list"),
    (lambda s: s["variables"]["bbb.lyni"].update(unreadable=""), "needs its reason"),
])
def test_snapshot_rules(schema, mutate, expect):
    s = small_snapshot()
    mutate(s)
    problems = schema.snapshot_problems(s, dev=True)
    assert any(expect in p for p in problems), problems


@pytest.mark.parametrize("mutate, expect", [
    (lambda e: e["classes"].update(inputs={}), "unknown class"),
    (lambda e: e["classes"]["state"].update({"com.nisp": {"group": "Dim", "basis": "x"}}), "in two classes"),
    (lambda e: e["classes"]["state"]["bbb.ni"].pop("basis"), "needs a group and a basis"),
    (lambda e: e["classes"]["state"].update({"bbb.ni-x": {"group": "g", "basis": "b"}}), "bad name"),
    (lambda e: e["derived_when"].update({"bbb.ni": e["derived_when"]["com.nx"]}), "rules apply to tracked"),
    (lambda e: e["run_state_when"].update({"bbb.x": {"group": "g", "rules": []}}), "needs a list of rules"),
    (lambda e: e["derived_when"]["com.nx"]["rules"][0].pop("where"), "needs condition"),
    (lambda e: e.pop("run_state_when"), "missing 'run_state_when'"),
    (lambda e: e["derived_when"]["com.nx"].update(when="x"), "unknown keys"),
    (lambda e: e.update(classes=[]), "classes: an object"),
    (lambda e: e["classes"].update(output=["bbb.x"]), "an object of names"),
    (lambda e: e["classes"]["state"]["bbb.ni"].update(tags="8.0.0rc1"), "tags must be a list"),
    (lambda e: e.update(run_state_when=[]), "run_state_when: an object"),
    (lambda e: e["run_state_when"].update({"bbb.x": "rules"}), "an object expected"),
    (lambda e: e["run_state_when"]["bbb.ftol"].pop("relative_to"), "relative_to None, expected 'pandf'"),
    (lambda e: e["run_state_when"]["bbb.ftol"].update(relative_to="exmain"), "relative_to 'exmain'"),
    (lambda e: e["derived_when"]["com.nx"].update(relative_to="pandf"), "relative_to 'pandf', expected None"),
    (lambda e: e["derived_when"]["com.nx"]["rules"][0].update(note="x"), "rule 0: unknown keys ['note']"),
])
def test_exclusions_rules(schema, mutate, expect):
    e = small_exclusions()
    mutate(e)
    problems = schema.exclusions_problems(e)
    assert any(expect in p for p in problems), problems


@pytest.mark.parametrize("mutate, expect", [
    (lambda c: c["entries"][1].update(id="C0003"), "expected C0002"),
    (lambda c: c["entries"][1].update(id="C0001"), "expected C0002"),
    (lambda c: c["entries"][0].update(kind="tweaked"), "unknown kind"),
    (lambda c: c["entries"][0].pop("new"), "missing 'new'"),
    (lambda c: c["entries"][0].pop("reason"), "missing 'reason'"),
    (lambda c: c["entries"][0].update(var="isoldalbarea"), "bad var"),
    (lambda c: c["entries"][2].pop("neutral"), "needs var and neutral, or routine alone"),
    (lambda c: c["entries"][3].update(neutral=0), "needs var and neutral, or routine alone"),
    (lambda c: c["entries"][3].update(var="bbb.x"), "needs var and neutral, or routine alone"),
    (lambda c: c["entries"][3].update(routine="newroutine"), "bad routine"),
])
def test_changes_rules(schema, mutate, expect):
    c = small_changes()
    mutate(c)
    problems = schema.changes_problems(c)
    assert any(expect in p for p in problems), problems


def test_validate_raises(schema):
    s = small_snapshot()
    s.pop("variables")
    with pytest.raises(Exception, match="does not validate"):
        schema.validate_snapshot(s, dev=True)


def test_dumps_round_trips_and_lays_out_one_entry_per_line(schema):
    s = small_snapshot()
    text = schema.dumps(s)
    assert json.loads(text) == s
    assert schema.dumps(copy.deepcopy(s)) == text

    def reverse(o):  # the same document with every dict's keys inserted in reverse order
        return {k: reverse(o[k]) for k in reversed(list(o))} if isinstance(o, dict) else o
    assert schema.dumps(reverse(s)) == text  # key order of the input never shows in the text
    lines = text.splitlines()
    assert sum(1 for ln in lines if ln.lstrip().startswith('"bbb.')) == 3  # one line per variable
    e = schema.dumps(small_exclusions())
    assert any(ln.lstrip().startswith('"com.nisp": {') and ln.rstrip().endswith("}") for ln in e.splitlines())
    with pytest.raises(ValueError):
        schema.dumps({"x": float("nan")})
