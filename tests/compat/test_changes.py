"""tests/compat: the change log (T256), seeded by tools/compat/seed_changes.py. No build, no git: the committed data
and synthetic graphs are checked with seed_changes' own diff, explanation and coverage rules."""
import copy
import importlib.util
import json
import os

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TAGS = ("8.0.0rc1", "8.0.0rc2", "8.0.0rc3", "8.0.0", "8.0.1", "8.0.2", "8.0.3", "v8.0.4-patch.0", "8.0.4-patch.1",
        "8.0.5-beta.0", "v8.0.5-beta.1", "8.0.5-beta.2", "8.0.5-patch.0", "v8.0.6-beta.2", "v8.1.0-patch.0",
        "v8.1.0-patch.1", "v8.1.1-patch.0", "v8.1.2-beta.0", "v8.1.2-patch.0", "v9.0.0-beta.1")


@pytest.fixture(scope="module")
def seed():
    spec = importlib.util.spec_from_file_location("seed_changes", os.path.join(ROOT, "tools", "compat",
                                                                               "seed_changes.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def data(schema):
    changes = schema.load(schema.data_path("changes.json"))
    snaps = {n: schema.load(schema.data_path("snapshots", n + ".json")) for n in TAGS + ("dev",)}
    return changes, snaps


# --- the committed data -------------------------------------------------------------------------------------------

def test_changes_validates_and_its_graph_holds_the_21_snapshots(schema, data):
    changes, _ = data
    schema.validate_changes(changes)
    assert set(changes["graph"]) == set(TAGS) | {"dev"}
    assert changes["graph"]["8.0.0rc1"] == [] and changes["graph"]["dev"] == ["v9.0.0-beta.1"]
    # the tag graph is not a chain (epic 11): two merges of the two lines
    assert sorted(changes["graph"]["v8.1.2-patch.0"]) == ["v8.1.1-patch.0", "v8.1.2-beta.0"]
    assert sorted(changes["graph"]["v9.0.0-beta.1"]) == ["v8.1.1-patch.0", "v8.1.2-beta.0"]


def test_every_difference_on_every_edge_is_explained(seed, data):
    changes, snaps = data
    assert seed.coverage(changes, snaps) == []


def test_every_difference_between_any_two_snapshots_is_in_their_symmetric_difference(seed, data):
    changes, snaps = data
    assert seed.pair_coverage(changes, snaps) == []
    # negative: without the entries of 40f8c8fc, which undid 305133c6 inside v8.1.2-beta.0 -> v9.0.0-beta.1, the
    # coronalimpfname move of v8.1.2-patch.0 is unexplained against the tip
    undo = {e["id"] for e in changes["entries"] if (e.get("commit") or "").startswith("40f8c8fc")}
    assert len(undo) == 3
    bad = copy.deepcopy(snaps)
    for s in bad.values():
        s["entries"] = [i for i in s["entries"] if i not in undo]
    assert any("v8.1.2-patch.0 vs dev: var com.coronalimpfname" in p for p in seed.pair_coverage(changes, bad))


def test_one_entry_per_change(data):
    changes, snaps = data
    seen = {}
    for e in changes["entries"]:
        if e["kind"] == "behaviour-changed":
            continue
        k = (e["kind"], e.get("var") or e.get("routine") or tuple(e.get("routines", ())), e.get("commit"),
             json.dumps({f: e.get(f) for f in ("neutral", "default", "new", "new_type")}, sort_keys=True))
        assert k not in seen, (seen.get(k), e["id"])
        seen[k] = e["id"]
    # the changes of a commit both lines contain (out of v8.0.6-beta.2, review I1-M1) are one entry each, held by both
    alb = [e for e in changes["entries"] if e["kind"] == "default-changed" and e["var"] == "bbb.isoldalbarea"]
    assert len(alb) == 1
    for tag in ("v8.1.0-patch.0", "v8.1.2-beta.0", "v9.0.0-beta.1", "dev"):
        assert alb[0]["id"] in snaps[tag]["entries"], tag
    assert alb[0]["id"] not in snaps["v8.0.6-beta.2"]["entries"]


def test_the_two_defaults_yaml_settings_are_explained(data):
    changes, _ = data
    by = {}
    for e in changes["entries"]:
        by.setdefault((e["kind"], e.get("var")), []).append(e)
    oldseec = by[("type-changed", "bbb.oldseec")][0]
    assert (oldseec["old_type"], oldseec["old"], oldseec["new_type"], oldseec["new"]) == ("integer", 1, "double", 1.0)
    assert oldseec["source"].startswith("snapshots 8.0.5-patch.0 -> v8.0.6-beta.2")
    assert [(e["old"], e["new"]) for e in by[("default-changed", "bbb.oldseec")]][0] == (1.0, 0.0)
    alb = by[("default-changed", "bbb.isoldalbarea")]
    assert alb and all((e["old"], e["new"]) == (1.0, 0.0) for e in alb)
    assert by[("added", "bbb.isoldalbarea")][0]["neutral"] == 1.0


def test_the_behaviour_changed_entries(data):
    """Owner, T256: every commit with a Default results: changed declaration that changed UEDGE, AIUE-254's ee8ff04f,
    the albedo coupling of 174ce097 and #6, #12, #30 by name (the search and the ones left out are in T256's record)."""
    changes, snaps = data
    allbc = [e for e in changes["entries"] if e["kind"] == "behaviour-changed"]
    # later entries (C0254 on, T107-B0 the first) carry their own pull request's source
    later = [e for e in allbc if int(e["id"][1:]) > 250]
    assert all(e["summary"] and e["reason"] != "unknown" for e in later)
    assert all(e.get("yldot") is None or "Default results: changed" in e["yldot"] for e in later)
    assert set(e["id"] for e in later) <= set(snaps["dev"]["entries"])
    bc = [e for e in allbc if int(e["id"][1:]) <= 250]  # the seed, C0241-C0250 (T256)
    assert [e["commit"][:8] for e in bc] == ["174ce097", "e7f5e9f4", "00acc431", "c860c805", "806e7316", "45ee6078",
                                             "c8431d5d", "d6e7f04d", "ee8ff04f", "d5420dda"]
    assert [e["id"] for e in bc] == ["C%04d" % i for i in range(241, 251)]  # by commit date, after the seeded ones
    assert all(e["summary"] and e["reason"] != "unknown" for e in bc)
    assert [e["commit"][:8] for e in bc if "yldot" not in e] == ["174ce097"]  # no declaration
    by_name = {"e7f5e9f4", "00acc431", "806e7316"}  # owner 2026-12-04: no declaration, the PR's results section
    for e in bc[1:]:
        assert e["yldot"].startswith("holm10/UEDGE_v9_dev#")
        assert ("Default results" if e["commit"][:8] in by_name else "Default results: changed") in e["yldot"]
        assert ("added by name" in e["source"]) == (e["commit"][:8] in by_name)
    ids = [e["id"] for e in bc]
    assert set(ids) <= set(snaps["dev"]["entries"])
    assert ids[0] in snaps["v9.0.0-beta.1"]["entries"] and ids[0] not in snaps["v8.1.2-patch.0"]["entries"]
    assert not set(ids[1:]) & set(snaps["v9.0.0-beta.1"]["entries"])  # v9-develop after the tag


def test_the_owner_answers_leave_no_unknown_field(seed, data):
    changes, _ = data
    assert seed.unknown_list(changes) == []
    mr = {e["routines"][0]: e for e in changes["entries"] if e["kind"] == "model-removed"}
    assert sorted(mr) == ["bbb.pandf1", "bbb.poteneq", "bbb.rundt", "ppp.Make2DChunks"]
    assert all(e["selected_by"] == [] and "owner T256" in e["source"] for e in mr.values())
    # the history's evidence against the neutral presumption (T256 neutral check)
    ism = [e for e in changes["entries"] if e.get("var") == "bbb.ismolcrm"]
    assert [(e["kind"], e["neutral_status"], e["neutral"], e["default"]) for e in ism] == [
        ("added", "non-neutral", 0.0, 1.0)]
    assert [e["var"] for e in changes["entries"] if e.get("neutral_status") not in (None, "presumed")] == [
        "bbb.ismolcrm"]


def test_membership_follows_ancestry(data):
    changes, snaps = data
    graph = changes["graph"]
    anc = {}

    def ancestors(n):
        if n not in anc:
            anc[n] = set(graph[n]).union(*(ancestors(p) for p in graph[n])) if graph[n] else set()
        return anc[n]
    for b in graph:
        for a in ancestors(b):
            assert set(snaps[a]["entries"]) <= set(snaps[b]["entries"]), (a, b)
    # membership by commit (owner, T256): the commits of v8.1.2-patch.0 after the merge base are all in the tip's
    # history too, though the tag is not, so dev holds its entries; the tag lacks v9's own
    assert set(snaps["v8.1.2-patch.0"]["entries"]) < set(snaps["dev"]["entries"])
    ids = {e["id"] for e in changes["entries"]}
    assert set().union(*(set(s["entries"]) for s in snaps.values())) == ids  # every entry belongs somewhere


# --- synthetic graphs ----------------------------------------------------------------------------------------------

class FakeLog:
    """No git: the commit of a change is looked up in COMMITS {(pkg, name): sha}."""
    COMMITS = {}

    def __init__(self, a, b):
        self.subject = {sha: "subject of %s" % sha for sha in self.COMMITS.values()}

    def commit_for(self, pkg, name, kind, new_package=False):
        sha = self.COMMITS.get((pkg, name))
        return (sha, "test") if sha else (None, None)


def snap(variables, routines=()):
    vs = {n: {"type": t, "value": v, "group": "G", "attrs": [], "dynamic": False} for n, (t, v) in variables.items()}
    return {"variables": vs, "packages": {"bbb": {"routines": sorted(routines)}}, "packages_absent": [],
            "entries": []}


def run(seed, snaps, graph, commits=None, history=None):
    """history {node: commits in its history}; none given: no commit is in any history, so membership is the
    found-in-plus-descendants rule."""
    FakeLog.COMMITS = commits or {}
    order = seed.topo(graph, list(graph))
    hist = history or {}
    entries, mem = seed.seed(snaps, graph, order, log_for=FakeLog, history=lambda n: set(hist.get(n, ())))
    for n in snaps:
        snaps[n]["entries"] = mem[n]
    changes = {"schema": 1, "kind": "changes", "graph": graph, "entries": entries}
    return changes, snaps


def test_a_chain_adds_and_changes(seed, schema):
    snaps = {"R": snap({"bbb.x": ("integer", 0)}),
             "A": snap({"bbb.x": ("integer", 0), "bbb.y": ("double", 1.5)}),
             "B": snap({"bbb.x": ("integer", 2), "bbb.y": ("double", 1.5)})}
    changes, snaps = run(seed, snaps, {"R": [], "A": ["R"], "B": ["A"]}, {("bbb", "x"): "a" * 40})
    schema.validate_changes(changes)
    kinds = [(e["kind"], e["var"]) for e in changes["entries"]]
    assert kinds == [("added", "bbb.y"), ("default-changed", "bbb.x")]
    assert changes["entries"][0]["neutral_status"] == "presumed" and changes["entries"][0]["reason"] == "unknown"
    assert changes["entries"][1]["commit"] == "a" * 40 and changes["entries"][1]["reason"] == "subject of " + "a" * 40
    assert (snaps["R"]["entries"], snaps["A"]["entries"], snaps["B"]["entries"]) == ([], ["C0001"],
                                                                                     ["C0001", "C0002"])
    assert seed.coverage(changes, snaps) == []
    bad = copy.deepcopy(snaps)
    bad["B"]["entries"] = ["C0001"]  # negative: B's own entry missing
    assert any("bbb.x default-changed not explained" in p for p in seed.coverage(changes, bad))


def test_a_merge_is_explained_by_the_other_parent(seed):
    snaps = {"R": snap({"bbb.x": ("integer", 0)}),
             "X": snap({"bbb.x": ("integer", 1)}),
             "Y": snap({"bbb.x": ("integer", 0)}),
             "M": snap({"bbb.x": ("integer", 1)})}
    changes, snaps = run(seed, snaps, {"R": [], "X": ["R"], "Y": ["R"], "M": ["X", "Y"]})
    assert [e["id"] for e in changes["entries"]] == ["C0001"]  # Y -> M is explained by X's entry
    assert snaps["Y"]["entries"] == [] and snaps["M"]["entries"] == ["C0001"]  # a sibling does not hold it
    assert seed.coverage(changes, snaps) == []
    bad = copy.deepcopy(changes)
    bad["entries"][0]["new"] = 5  # negative: the entry no longer names M's end state
    assert len(seed.coverage(bad, snaps)) == 2  # X -> M and Y -> M


def test_a_merge_that_reverts_gets_its_own_entry(seed):
    snaps = {"R": snap({"bbb.x": ("integer", 0)}),
             "X": snap({"bbb.x": ("integer", 1)}),
             "Y": snap({"bbb.x": ("integer", 0)}),
             "M": snap({"bbb.x": ("integer", 0)})}
    changes, snaps = run(seed, snaps, {"R": [], "X": ["R"], "Y": ["R"], "M": ["X", "Y"]})
    assert [(e["kind"], e["old"], e["new"]) for e in changes["entries"]] == [("default-changed", 0, 1),
                                                                              ("default-changed", 1, 0)]
    assert seed.coverage(changes, snaps) == []
    bad = copy.deepcopy(snaps)
    bad["M"]["entries"] = ["C0001"]  # negative: the revert entry dropped
    assert seed.coverage(changes, bad)


def test_a_type_change_and_a_removal_from_both_parents(seed, schema):
    snaps = {"R": snap({"bbb.x": ("integer", 1), "bbb.z": ("double", 3.0)}),
             "X": snap({"bbb.x": ("double", 1.0), "bbb.z": ("double", 3.0)}),
             "Y": snap({"bbb.x": ("integer", 1), "bbb.z": ("double", 3.0)}),
             "M": snap({"bbb.x": ("double", 1.0)})}
    changes, snaps = run(seed, snaps, {"R": [], "X": ["R"], "Y": ["R"], "M": ["X", "Y"]})
    schema.validate_changes(changes)
    e = {(x["kind"], x["var"]): x for x in changes["entries"]}
    t = e[("type-changed", "bbb.x")]
    assert (t["old_type"], t["old"], t["new_type"], t["new"]) == ("integer", 1, "double", 1.0)
    r = e[("removed", "bbb.z")]
    assert r["neutral_then"] == 3.0 and r["last_tags"] == ["X", "Y"]  # both parents had it
    assert len(changes["entries"]) == 2 and seed.coverage(changes, snaps) == []
    bad = copy.deepcopy(changes)
    bad["entries"] = [x for x in bad["entries"] if x["kind"] != "type-changed"]
    bad_snaps = copy.deepcopy(snaps)
    for s in bad_snaps.values():
        s["entries"] = [i for i in s["entries"] if i != t["id"]]
    assert any("type-changed not explained" in p for p in seed.coverage(bad, bad_snaps))


def test_a_commit_both_sibling_lines_contain_is_one_entry(seed, schema):
    # R -> X and R -> Y -> Z: commit c (x 0 -> 1) is in X's and Y's history; d (x 1 -> 2) in Z's only
    c, d = "c" * 40, "d" * 40
    snaps = {"R": snap({"bbb.x": ("integer", 0)}), "X": snap({"bbb.x": ("integer", 1)}),
             "Y": snap({"bbb.x": ("integer", 1)}), "Z": snap({"bbb.x": ("integer", 2)})}
    graph = {"R": [], "X": ["R"], "Y": ["R"], "Z": ["Y"]}
    history = {"R": ["r"], "X": ["r", c], "Y": ["r", c], "Z": ["r", c, d]}
    FakeLog.COMMITS = {}

    class Log(FakeLog):
        def commit_for(self, pkg, name, kind, new_package=False):
            return (d, "test") if self.b == "Z" else (c, "test")

        def __init__(self, a, b):
            super().__init__(a, b)
            self.b = b
            self.subject = {c: "c", d: "d"}
    order = seed.topo(graph, list(graph))
    entries, mem = seed.seed(snaps, graph, order, log_for=Log, history=lambda n: set(history[n]))
    for n in snaps:
        snaps[n]["entries"] = mem[n]
    changes = {"schema": 1, "kind": "changes", "graph": graph, "entries": entries}
    schema.validate_changes(changes)
    assert [(e["id"], e["commit"], e["new"]) for e in entries] == [("C0001", c, 1), ("C0002", d, 2)]
    assert mem == {"R": [], "X": ["C0001"], "Y": ["C0001"], "Z": ["C0001", "C0002"]}
    assert seed.coverage(changes, snaps) == [] and seed.pair_coverage(changes, snaps) == []
    assert seed.membership_problems(entries, mem, history=lambda n: set(history[n])) == []
    # negative: without the histories (the former rule) the sibling line gets a second entry for the same change
    snaps2 = {n: dict(s, entries=[]) for n, s in snaps.items()}
    entries2, _ = seed.seed(snaps2, graph, order, log_for=Log, history=lambda n: set())
    assert [(e["commit"], e["new"]) for e in entries2] == [(c, 1), (c, 1), (d, 2)]
    assert seed.membership_problems(entries2, _, history=lambda n: set(history[n]))


def test_a_change_undone_between_snapshots_gets_the_undoing_entry(seed, schema):
    # R -> P (u: x added) and R -> Q (u then v: x removed again inside the edge); Q's history holds u but its state
    # does not: the pair (P, Q) needs v's entry
    u, v = "1" * 40, "2" * 40
    snaps = {"R": snap({}), "P": snap({"bbb.x": ("integer", 3)}), "Q": snap({})}
    graph = {"R": [], "P": ["R"], "Q": ["R"]}
    history = {"R": [], "P": [u], "Q": [u, v]}

    class Log(FakeLog):
        def __init__(self, a, b):
            super().__init__(a, b)
            self.b = b
            self.subject = {u: "u", v: "v"}

        def commit_for(self, pkg, name, kind, new_package=False):
            return (v, "test") if kind == "removed" else (u, "test")
    seed._body_cache[u] = "no declaration"  # the commit message an added variable's neutral_status reads
    order = seed.topo(graph, list(graph))
    entries, mem = seed.seed(snaps, graph, order, log_for=Log, history=lambda n: set(history[n]))
    for n in snaps:
        snaps[n]["entries"] = mem[n]
    changes = {"schema": 1, "kind": "changes", "graph": graph, "entries": entries}
    schema.validate_changes(changes)
    assert [(e["kind"], e["commit"]) for e in entries] == [("added", u), ("removed", v)]
    assert "no edge" in entries[1]["source"] and entries[1]["last_tags"] == ["P"]
    assert mem == {"R": [], "P": ["C0001"], "Q": ["C0001", "C0002"]}
    assert seed.coverage(changes, snaps) == [] and seed.pair_coverage(changes, snaps) == []


def test_behaviour_changes_are_curated_by_commit(seed, schema):
    entries = [{"id": "C0001", "kind": "added", "var": "bbb.x", "neutral": 0, "reason": "r", "source": "s",
                "commit": None}]
    table = {("behaviour-changed", "e" * 40): ({"reason": "subj", "summary": "what changed", "yldot": "decl"}, "PR"),
             ("added", "bbb.x"): ({"neutral_status": "presumed"}, "why")}
    added = seed.add_behaviour(entries, table)
    seed.apply_curated(entries, table)  # skips the behaviour-changed key, matches the added one
    assert [e["id"] for e in added] == ["C0002"] and entries[1]["commit"] == "e" * 40
    assert entries[1]["source"] == "PR" and entries[0]["source"] == "s; neutral_status set by why"
    schema.validate_changes({"schema": 1, "kind": "changes", "entries": entries})


def test_last_tags_name_every_line_that_kept_the_variable(seed, schema):
    # R -> X removes x; R -> Y keeps it until the merge M; R -> L keeps it in a leaf (review I2-M1)
    snaps = {"R": snap({"bbb.x": ("integer", 1)}), "X": snap({}), "Y": snap({"bbb.x": ("integer", 1)}),
             "M": snap({}), "L": snap({"bbb.x": ("integer", 1)})}
    graph = {"R": [], "X": ["R"], "Y": ["R"], "M": ["X", "Y"], "L": ["R"]}
    changes, snaps = run(seed, snaps, graph)
    schema.validate_changes(changes)
    assert [(e["kind"], e["last_tags"]) for e in changes["entries"]] == [("removed", ["R", "Y", "L"])]
    assert snaps["M"]["entries"] == ["C0001"] and snaps["Y"]["entries"] == snaps["L"]["entries"] == []
    assert seed.coverage(changes, snaps) == [] and seed.pair_coverage(changes, snaps) == []


def test_the_committed_tombstones_name_both_lines(data):
    changes, _ = data
    recycl = [e for e in changes["entries"] if e["kind"] == "removed" and e["var"] == "bbb.recycl"]
    assert [e["last_tags"] for e in recycl] == [["v8.0.6-beta.2", "v8.1.1-patch.0"]]
    pandf1 = [e for e in changes["entries"] if e["kind"] == "model-removed" and e["routines"] == ["bbb.pandf1"]]
    assert [e["last_tags"] for e in pandf1] == [["v8.1.1-patch.0", "v8.1.2-beta.0", "v8.1.2-patch.0"]]


def test_removed_routines_are_grouped_by_commit(seed, schema):
    snaps = {"R": snap({}, ["r1", "r2", "r3", "keep"]), "B": snap({}, ["keep", "new"])}
    changes, snaps = run(seed, snaps, {"R": [], "B": ["R"]},
                         {("bbb", "r1"): "1" * 40, ("bbb", "r2"): "1" * 40, ("bbb", "r3"): "2" * 40})
    schema.validate_changes(changes)
    got = [(e["kind"], e.get("routine") or e.get("routines"), e.get("commit")) for e in changes["entries"]]
    assert got == [("added", "bbb.new", None), ("model-removed", ["bbb.r1", "bbb.r2"], "1" * 40),
                   ("model-removed", ["bbb.r3"], "2" * 40)]
    mr = changes["entries"][1]
    assert mr["selected_by"] == "unknown" and mr["last_tags"] == ["R"] and mr["archive"] == "R"
    assert seed.coverage(changes, snaps) == []
    assert [r[1:] for r in seed.unknown_list(changes)] == [("added", "bbb.new", "reason"),
                                                           ("model-removed", "bbb.r1,bbb.r2", "selected_by"),
                                                           ("model-removed", "bbb.r3", "selected_by")]


def test_owner_overrides_apply_to_exactly_one_entry(seed, schema):
    snaps = {"R": snap({}, ["r1", "r3"]), "B": snap({}, [])}
    changes, snaps = run(seed, snaps, {"R": [], "B": ["R"]}, {("bbb", "r1"): "1" * 40, ("bbb", "r3"): "2" * 40})
    seed.apply_curated(changes["entries"], {("model-removed", "bbb.r1"): ({"selected_by": []}, "owner X")})
    schema.validate_changes(changes)
    r1, r3 = changes["entries"]
    assert r1["selected_by"] == [] and r1["source"].endswith("; selected_by set by owner X")
    assert r3["selected_by"] == "unknown"
    with pytest.raises(Exception, match="matches 0 seeded entries"):
        seed.apply_curated(changes["entries"], {("model-removed", "bbb.gone"): ({"selected_by": []}, "owner X")})


def test_schema_refuses_a_bad_graph_and_bad_optional_fields(schema):
    base = {"schema": 1, "kind": "changes", "entries": []}
    assert schema.changes_problems(dict(base, graph={"a": [], "b": ["a"]})) == []
    assert any("cycle" in p for p in schema.changes_problems(dict(base, graph={"a": ["b"], "b": ["a"]})))
    assert any("not a node" in p for p in schema.changes_problems(dict(base, graph={"a": ["z"]})))
    e = {"id": "C0001", "kind": "added", "var": "bbb.x", "neutral": 0, "reason": "r", "source": "s"}
    assert schema.changes_problems(dict(base, entries=[dict(e, commit=None, neutral_status="presumed")])) == []
    assert any("commit" in p for p in schema.changes_problems(dict(base, entries=[dict(e, commit="abc")])))
    assert any("neutral_status" in p for p in schema.changes_problems(dict(base, entries=[
        dict(e, neutral_status="maybe")])))
    assert any("unknown keys" in p for p in schema.changes_problems(dict(base, entries=[dict(e, extra=1)])))
    mr = {"id": "C0001", "kind": "model-removed", "selected_by": "unknown", "routines": ["rundt"], "last_tags": ["a"],
          "archive": "a", "reason": "r", "source": "s"}
    assert any("routines" in p for p in schema.changes_problems(dict(base, entries=[mr])))
    ok = dict(mr, routines=["bbb.rundt"])
    assert schema.changes_problems(dict(base, entries=[ok])) == []
    assert schema.changes_problems(dict(base, entries=[dict(ok, selected_by=[])])) == []
    assert any("selected_by" in p for p in schema.changes_problems(dict(base, entries=[dict(ok, selected_by="none")])))
    assert any("selected_by" in p for p in schema.changes_problems(dict(base, entries=[dict(ok, selected_by=[1])])))
    assert schema.changes_problems(dict(base, entries=[dict(e, neutral_status="non-neutral", default=1)])) == []
    assert any("default belongs" in p for p in schema.changes_problems(dict(base, entries=[dict(e, default=1)])))
    bc = {"id": "C0001", "kind": "behaviour-changed", "summary": "s", "reason": "r", "source": "s"}
    assert schema.changes_problems(dict(base, entries=[dict(bc, yldot="decl", commit="f" * 40)])) == []
    assert any("non-empty text" in p for p in schema.changes_problems(dict(base, entries=[dict(bc, yldot=[])])))
    assert any("non-empty text" in p for p in schema.changes_problems(dict(base, entries=[dict(bc, summary=" ")])))
