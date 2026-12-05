"""tests/compat: the restore engine's planning and rules (T257). No build needed except the two child tests at the end:
src/uedge/compat/restore.py is loaded by path (conftest.py's pattern), so this process never imports uedge."""
import copy
import importlib.util
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
COMPAT = os.path.join(ROOT, "src", "uedge", "compat")


def _load(name):
    spec = importlib.util.spec_from_file_location("tree_compat_restore_" + name, os.path.join(COMPAT, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def r():
    return _load("restore")


@pytest.fixture(scope="module")
def data(r):
    return r._load_data()  # changes, exclusions, dev.json


def _diff(t_doc, r_doc, r):
    """Independent of plan(): the tracked names whose values differ (equal elements, or a scalar and a uniform
    array of it, are no difference), and the names in one snapshot only."""
    tv, rv = t_doc["variables"], r_doc["variables"]

    def flat(e):
        v = e.get("value")
        if isinstance(v, dict):
            n = 1
            for d in v["shape"]:
                n *= d
            return [v["fill"]] * n if "fill" in v else v["data"]
        return [v]

    both = []
    for n in set(tv) & set(rv):
        a, b = flat(tv[n]), flat(rv[n])
        if a == b or (len(set(map(repr, a))) == 1 and len(set(map(repr, b))) == 1 and a[0] == b[0]):
            continue
        both.append(n)
    return sorted(both), sorted(set(rv) - set(tv)), sorted(set(tv) - set(rv))


@pytest.mark.parametrize("tag", sorted(f[:-5] for f in os.listdir(os.path.join(COMPAT, "data", "snapshots"))
                                       if f.endswith(".json") and f != "dev.json"))
def test_every_tag_accounted(tag, r, data):
    """Epic 11: for every tag the unaccounted list is empty, and every difference of a direct snapshot diff is set,
    pending, presumed neutral, or named in a warning or an information line; no real entry selects a removed model
    (their selected_by are [])."""
    changes, exclusions, dev = data
    t_doc = r._load_snapshot(tag)
    rep = r.plan(t_doc, dev, changes, exclusions, tag)
    assert rep.unaccounted == []
    both, added, removed = _diff(t_doc, dev, r)
    text = "\n".join(str(m) for m in rep.warnings + rep.info)
    handled = set(rep.set) | set(rep.pending) | set(rep.neutral)
    for n in both + added:
        assert n in handled or (n + " ") in text or (n + ":") in text, n
    for n in removed:
        assert (n + " ") in text, n
    assert not [m for m in rep.warnings if m.kind == "model-removed"]
    assert all(str(m).startswith("UEDGE-COMPAT C") for m in rep.messages)


def test_known_values(r, data):
    """The real differences the snapshots hold (plan Notes): oldseec, isoldalbarea and the non-neutral ismolcrm."""
    changes, exclusions, dev = data
    rep = r.plan(r._load_snapshot("v8.0.6-beta.2"), dev, changes, exclusions, "v8.0.6-beta.2")
    assert rep.set["bbb.isoldalbarea"]["to"] == "1.0" and "C0113" in rep.set["bbb.isoldalbarea"]["ids"]
    assert rep.set["bbb.oldseec"]["to"] == "1.0"
    assert rep.set["bbb.ismolcrm"]["to"] == "0.0" and rep.set["bbb.ismolcrm"]["how"] == "neutral"
    assert [m for m in rep.warnings if m.kind == "added" and "ismolcrm" in m.text]
    assert "bbb.isfniycbozero" not in rep.set  # 0.0 against a uniform array of 0.0: nothing to set
    rep = r.plan(r._load_snapshot("8.0.5-patch.0"), dev, changes, exclusions, "8.0.5-patch.0")
    assert rep.set["bbb.oldseec"]["how"] == "converted" and rep.set["bbb.oldseec"]["to"] == "1.0"
    rep = r.plan(r._load_snapshot("v8.1.1-patch.0"), dev, changes, exclusions, "v8.1.1-patch.0")
    assert {"C0241", "C0250"} <= {i for m in rep.info if m.kind == "behaviour-changed" for i in m.ids}
    assert {"C0180", "C0182", "C0240"} <= set(rep.unused)  # cancelling pairs between the versions


@pytest.mark.parametrize("tag", sorted(
    f[:-5] for f in os.listdir(os.path.join(os.path.dirname(__file__), "..", "..", "src", "uedge", "compat", "data",
                                            "snapshots")) if f.endswith(".json") and f != "dev.json"))
def test_untracked_reclassified(r, data, tag):
    """T379: C0251-C0253 (api.avgz, api.avgz2, api.xno: tracked -> derived, backfilled) are in no snapshot, so a
    restore to any tag lists them in Report.untracked_reclassified, not in Report.unused."""
    changes, exclusions, dev = data
    rep = r.plan(r._load_snapshot(tag), dev, changes, exclusions, tag)
    assert {"C0251", "C0252", "C0253"} <= set(rep.untracked_reclassified)
    assert not set(rep.untracked_reclassified) & set(rep.unused)
    byid = {e["id"]: e for e in changes["entries"]}
    assert all(byid[i]["kind"] == "reclassified" for i in rep.untracked_reclassified)
    assert "Report.untracked_reclassified" in str(rep)


def test_unknown_tag(r):
    with pytest.raises(Exception) as e:
        r.restore_version("9.9.9", apply=False, quiet=True)
    msg = str(e.value)
    assert "unknown version '9.9.9'" in msg and "8.0.0rc1" in msg and "v9.0.0-beta.1" in msg
    with pytest.raises(Exception, match="no such save file"):
        r.restore_version(os.path.join("absent", "save.h5"), apply=False, quiet=True)
    assert r.resolve_tag("8.1.1-patch.0") == "v8.1.1-patch.0" and r.resolve_tag("v8.0.0") == "8.0.0"
    assert r.resolve_tag("v8.1.1-patch.0") == "v8.1.1-patch.0"


# ---------------------------------------------------------------------------------------------------------------------
# model-removed selection

def _with(changes, dev, *entries, in_t=False):
    ch = copy.deepcopy(changes)
    r_doc = copy.deepcopy(dev)
    ids = []
    for kw in entries:
        e = {"id": "C%04d" % (len(ch["entries"]) + 1), "reason": "synthetic", "source": "test"}
        e.update(kw)
        ch["entries"].append(e)
        ids.append(e["id"])
    r_doc["entries"] = list(r_doc["entries"]) + ids
    return ch, r_doc, ids


def _mr(sel, **kw):
    e = {"kind": "model-removed", "selected_by": sel, "routines": ["bbb.fake"], "last_tags": ["v8.1.1-patch.0"],
         "archive": "v8.1.1-patch.0"}
    e.update(kw)
    return e


def test_model_removed_selection(r, data):
    """One warning per selected entry, first, naming the last tag and the archive tag; [] and unselected ones are
    information; 'unknown' is warned; several matching items give one warning; the case's settings select too."""
    changes, exclusions, dev = data
    t_doc = r._load_snapshot("v8.1.1-patch.0")
    ch, r_doc, ids = _with(changes, dev, _mr(["bbb.svrpkg == 'nksol'", "bbb.ineudif == 2"]),
                           _mr(["bbb.svrpkg == 'vodpk'"]), _mr([]), _mr("unknown"), _mr(["bbb.ineudif = 5"]))
    case = lambda name: [5] if name == "bbb.ineudif" else None  # noqa: E731
    rep = r.plan(t_doc, r_doc, ch, exclusions, "v8.1.1-patch.0", case=case)
    mr = [m for m in rep.warnings if m.kind == "model-removed"]
    assert [m.ids for m in mr] == [[ids[0]], [ids[3]], [ids[4]]]
    assert rep.messages[:3] == mr
    assert "last in v8.1.1-patch.0; archive v8.1.1-patch.0" in mr[0].text and "by T's settings" in mr[0].text
    assert "the case's" in mr[2].text
    assert {ids[1], ids[2]} <= {i for m in rep.info for i in m.ids}
    assert str(rep).splitlines()[0].startswith("UEDGE-COMPAT %s model-removed" % ids[0])
    # an entry already in T's history is not part of this restore (check_settings covers the case's settings)
    t2 = copy.deepcopy(t_doc)
    t2["entries"] = list(t2["entries"]) + [ids[0]]
    rep = r.plan(t2, r_doc, ch, exclusions, "T")
    assert ids[0] not in [i for m in rep.warnings for i in m.ids]


def test_equivalent_replaces_warning(r, data):
    changes, exclusions, dev = data
    ch, r_doc, ids = _with(changes, dev, _mr(["bbb.svrpkg == 'nksol'"]))
    ch2, r_doc2, ids2 = _with(ch, r_doc, {"kind": "equivalent", "replaces": ids[0], "settings": {"bbb.ineudif": 3},
                                          "tolerance": 1e-6, "test": "tests/x.py"})
    rep = r.plan(r._load_snapshot("v8.1.1-patch.0"), r_doc2, ch2, exclusions, "T")
    assert not [m for m in rep.warnings if m.kind == "model-removed"]
    assert [m for m in rep.info if m.kind == "equivalent" and ids[0] in m.ids]


def test_selector_grammar(r):
    assert r.parse_selector("bbb.svrpkg == 'vodpk'")[0::3] == ("bbb.svrpkg", "vodpk")
    assert r.parse_selector("bbb.isupgon[1] == 1")[:2] == ("bbb.isupgon", 1)
    assert r.parse_selector("com.nhsp >= 2")[3] == 2
    assert r.parse_selector("bbb.ftol = -1e-8")[3] == -1e-8
    for bad in ("svrpkg == 'x'", "bbb.x == y", "bbb.x == 1 and bbb.y == 2", "foo.x == 1", "bbb.x[1.5] == 1",
                "bbb.x", "bbb.x == ("):
        with pytest.raises(ValueError):
            r.parse_selector(bad)
    look = {"bbb.isupgon": [0, 1], "bbb.svrpkg": [b"vodpk   "]}.get
    assert r.selector_holds("bbb.isupgon[1] == 1", look) and not r.selector_holds("bbb.isupgon[0] == 1", look)
    assert r.selector_holds("bbb.isupgon == 1", look)  # any element
    assert not r.selector_holds("bbb.isupgon[5] == 1", look)  # out of range
    assert r.selector_holds("bbb.svrpkg == 'vodpk'", look) and not r.selector_holds("bbb.svrpkg == 1", look)
    assert not r.selector_holds("bbb.absent == 1", look)


def test_doc_lookup_order(r):
    doc = {"variables": {"bbb.a": {"type": "integer", "value": {"shape": [2, 3], "data": [1, 2, 3, 4, 5, 6]}}}}
    assert r._doc_lookup(doc)("bbb.a") == [1, 3, 5, 2, 4, 6]  # Fortran order in, Python (C) order out


# ---------------------------------------------------------------------------------------------------------------------
# derived_when conditions and parts

def test_eval_condition(r):
    s = {"ispfbcvsix": 0, "gengrid": 1, "geometry": "snull", "kyet": 0.0, "isturbcons": 2, "pi": 3.14}

    def scalar(name):
        if name in s:
            return s[name]
        raise r._Unknown
    ev = r.eval_condition
    assert ev("(ispfbcvsix == 0)", scalar) is True and ev("(ispfbcvsix .ne. 0)", scalar) is False
    assert ev("always", scalar) is True
    assert ev("(kyet .gt. 1.e-20 .and. isturbcons .eq. 2)", scalar) is False
    assert ev("(kyet .gt. 1.d-20 .or. isturbcons .eq. 2)", scalar) is True
    assert ev('(geometry=="snull")', scalar) is True and ev("(not(geometry==\"dnull\"))", scalar) is True
    assert ev("(inewton(igrid) .eq. 0)", scalar) is None  # an array element
    assert ev("(unknown .eq. 1) .and. (gengrid .eq. 0)", scalar) is False  # False wins an and
    assert ev("(unknown .eq. 1) .and. (gengrid .eq. 1)", scalar) is None
    assert ev("(unknown .eq. 1) .or. (gengrid .eq. 1)", scalar) is True
    assert ev("(abs(x) .lt. pi/2.)", scalar) is None
    assert ev("(gengrid/0 .eq. 1)", scalar) is None
    assert ev("geometry(1:5)=='snull'", scalar) is None  # not Python


def test_parts(r):
    assert r.lower_bounds("(2,0:nx+1,nisp)") == [1, 0, 1]
    assert r.lower_bounds("(0:ny+1,1:nisp)") == [0, 1] and r.lower_bounds("(-1:nx)") == [-1]
    assert r.lower_bounds("(nxm:nx)") is None and r.lower_bounds("") is None
    assert r.part_index("(1,:,:)", [1, 0, 1], (2, 8, 1)) == (0, slice(None), slice(None))
    assert r.part_index("(:,:,0)", [1, 0, 1], (2, 8, 1)) is None  # out of range: the whole array
    assert r.part_index("(2,:)", [0, 1], (5, 1)) == (2, slice(None))
    assert r.part_index("all", [1], (3,)) is None and r.part_index("(1,:)", [1], (3,)) is None


def test_derived_in_setup(r):
    def look(d):
        def scalar(name):
            if name in d:
                return d[name]
            raise r._Unknown
        return scalar
    alloc = {"condition": "(iswobcvsix == 0)", "path": "allocate > setwallbcarrays"}
    uein = dict(alloc, path="ueinit")
    live1, live0 = look({"iswobcvsix": 1}), look({"iswobcvsix": 0})
    ref0 = look({"iswobcvsix": 0})
    assert r.derived_in_setup(alloc, live0, []) is True  # holds in the case
    assert r.derived_in_setup(alloc, live1, [ref0]) is True  # held at the reference allocation: a derived value
    assert r.derived_in_setup(alloc, live1, [look({"iswobcvsix": 1})]) is False
    assert r.derived_in_setup(uein, live1, [ref0]) is False  # ueinit never ran in a snapshot
    assert r.derived_in_setup(uein, look({}), []) is True  # cannot tell: left


def test_doc_scalar_reference_allocation(r):
    doc = {"variables": {"bbb.gengrid": {"dynamic": False, "type": "integer", "value": 0},
                         "com.geometry": {"dynamic": False, "type": "character(16)",
                                          "value": {"fill": "dnull", "shape": [1]}},
                         "bbb.arr": {"dynamic": False, "type": "double", "value": {"fill": 1.0, "shape": [3]}}},
           "reference_allocation": [["bbb", "gengrid", None, 1], ["com", "nxleg", "0,:", [0, 2]]]}
    s = r._doc_scalar(doc)
    assert s("gengrid") == 1 and s("geometry") == "dnull"
    for name in ("arr", "nxleg", "absent"):
        with pytest.raises(r._Unknown):
            s(name)


# ---------------------------------------------------------------------------------------------------------------------
# values

def test_values(r):
    assert r.same_value(0.0, {"fill": 0.0, "shape": [31]}) and not r.same_value(1.0, {"fill": 0.0, "shape": [3]})
    assert r.same_value("nan", "nan") and r.same_value(1, 1.0, "integer", "double")
    assert not r.same_value({"data": [1, 2], "shape": [2]}, {"data": [2, 1], "shape": [2]})
    assert r.convert(1, "integer", "double") == (True, 1.0)
    assert r.convert(2.0, "double", "integer") == (True, 2)
    assert r.convert(2.5, "double", "integer") == (False, None)
    assert r.convert("a", "character(8)", "double") == (False, None)
    assert r.convert({"data": [1, 2], "shape": [2]}, "integer", "double") == (True, {"data": [1.0, 2.0], "shape": [2]})
    assert r.convert([1.0, 0.0], "double complex", "double") == (False, None)


def test_type_and_shape_conversion_warnings(r, data):
    changes, exclusions, dev = data
    ch, r_doc, ids = _with(changes, dev, {"kind": "type-changed", "var": "bbb.ineudif", "old_type": "double",
                                          "old": 2.5, "new_type": "integer", "new": 2},
                           {"kind": "default-changed", "var": "bbb.lyni", "old": {"data": [1.0, 2.0, 3.0],
                                                                                    "shape": [3]}, "new": 0})
    t = copy.deepcopy(dev)
    t["variables"]["bbb.ineudif"] = dict(t["variables"]["bbb.ineudif"], type="double", value=2.5)
    t["variables"]["bbb.lyni"] = dict(t["variables"]["bbb.lyni"], value={"data": [1.0, 2.0, 3.0], "shape": [3]})
    rep = r.plan(t, r_doc, ch, exclusions, "T")
    kinds = {m.kind: m for m in rep.warnings}
    assert "bbb.ineudif" in kinds["type-changed"].text and "bbb.lyni" in kinds["shape-changed"].text
    assert "bbb.ineudif" not in rep.set and "bbb.lyni" not in rep.set and rep.unaccounted == []
    t["variables"]["bbb.lyni"] = dict(t["variables"]["bbb.lyni"], value={"fill": 4.0, "shape": [3]})
    rep = r.plan(t, r_doc, ch, exclusions, "T")
    assert rep.set["bbb.lyni"]["how"] == "converted" and rep.set["bbb.lyni"]["to"] == "4.0 [2]"


def test_removed_and_unreadable(r, data):
    changes, exclusions, dev = data
    t = copy.deepcopy(r._load_snapshot("v8.1.1-patch.0"))
    t["variables"]["bbb.recycl"]["value"] = 0.5  # not the tombstone's neutral 1.0
    rep = r.plan(t, dev, changes, exclusions, "T")
    w = [m for m in rep.warnings if m.kind == "removed"]
    assert len(w) == 1 and "C0169" in w[0].ids and "bbb.recycl = 0.5" in w[0].text and "v8.1.1-patch.0" in w[0].text
    t["variables"]["bbb.flalfe"] = {k: v for k, v in t["variables"]["bbb.flalfe"].items() if k != "value"}
    t["variables"]["bbb.flalfe"]["unreadable"] = "test"
    rep = r.plan(t, dev, changes, exclusions, "T")
    assert "bbb.flalfe" in rep.unaccounted and [m for m in rep.warnings if m.kind == "unreadable"]


# ---------------------------------------------------------------------------------------------------------------------
# a save as the target (owner decision D11)

def test_snapshot_from_entries(r, data):
    changes, exclusions, dev = data
    t = r._load_snapshot("v8.1.1-patch.0")
    assert r.snapshot_from_entries(t["entries"], changes=changes)[0] == "v8.1.1-patch.0"
    e800 = r._load_snapshot("8.0.0")["entries"]
    # four tags share 8.0.0's list (equal lists hold equal values); the save's uedge_ver picks among them
    assert r.snapshot_from_entries(e800, uedge_ver="8.0.0rc3", changes=changes)[0] == "8.0.0rc3"
    assert r.snapshot_from_entries(e800, uedge_ver="none", changes=changes)[0] == "8.0.0"
    # a development build between the tip and a later entry: dev with the later entry undone
    ch, r_doc, ids = _with(changes, dev, {"kind": "default-changed", "var": "bbb.flalfe", "old": 0.5, "new": 0.21})
    snaps = {"dev": r_doc, "v8.1.1-patch.0": t}
    label, doc = r.snapshot_from_entries(dev["entries"], changes=ch, snapshots=snaps)
    assert label == "dev minus %s" % ids[0] and doc["variables"]["bbb.flalfe"]["value"] == 0.5
    rep = r.plan(doc, r_doc, ch, exclusions, label)
    assert rep.set["bbb.flalfe"]["to"] == "0.5" and rep.set["bbb.flalfe"]["ids"] == ids and not rep.unaccounted
    # two later changes of one variable: undone in reverse id order, back to the first one's old value
    ch2, r_doc2, ids2 = _with(changes, dev, {"kind": "default-changed", "var": "bbb.flalfe", "old": 0.5, "new": 0.3},
                              {"kind": "default-changed", "var": "bbb.flalfe", "old": 0.3, "new": 0.21})
    label, doc = r.snapshot_from_entries(dev["entries"], changes=ch2, snapshots={"dev": r_doc2})
    assert doc["variables"]["bbb.flalfe"]["value"] == 0.5
    with pytest.raises(Exception, match="does not know"):
        r.snapshot_from_entries(dev["entries"] + ["C9999"], changes=changes)
    with pytest.raises(Exception, match="no shipped snapshot holds"):
        r.snapshot_from_entries(dev["entries"] + ids, changes=ch, snapshots={"v8.1.1-patch.0": t})


def test_undo_kinds(r):
    doc = {"variables": {"bbb.a": {"type": "double", "value": 2.0, "dynamic": False},
                         "bbb.n": {"type": "double", "value": 1.0, "dynamic": False}},
           "packages": {"bbb": {"routines": ["f", "g"]}}, "entries": []}
    for e in ({"kind": "default-changed", "var": "bbb.a", "old": 1.0, "new": 2.0},
              {"kind": "type-changed", "var": "bbb.n", "old_type": "integer", "old": 1, "new_type": "double",
               "new": 1.0},
              {"kind": "added", "routine": "bbb.g"},
              {"kind": "removed", "var": "bbb.gone", "neutral_then": 3, "last_tags": ["x"]},
              {"kind": "model-removed", "routines": ["bbb.old"], "selected_by": [], "last_tags": ["x"],
               "archive": "x"}):
        r._undo(doc, e)
    v = doc["variables"]
    assert v["bbb.a"]["value"] == 1.0 and v["bbb.n"]["type"] == "integer" and v["bbb.gone"]["value"] == 3
    assert doc["packages"]["bbb"]["routines"] == ["f", "old"]


def test_save_without_entries_raises(r, tmp_path):
    h5py = pytest.importorskip("h5py")
    p = str(tmp_path / "old.h5")
    with h5py.File(p, "w") as hf:
        hf.create_group("bbb")
    with pytest.raises(Exception, match="no provenance group.*name the version"):
        r.restore_version(p, apply=False, quiet=True)
    p2 = str(tmp_path / "new.h5")
    t = r._load_snapshot("v8.1.1-patch.0")
    with h5py.File(p2, "w") as hf:
        g = hf.create_group("provenance")
        g.attrs["entries"] = json.dumps(t["entries"])
        g.attrs["uedge_ver"] = "8.1.0.0"
    rep = r.restore_version(p2, apply=False, quiet=True)
    assert rep.target == "new.h5 (save, uedge_ver 8.1.0.0, as v8.1.1-patch.0)" and "bbb.ismolcrm" in rep.set


SAVE_CHILD = r"""
import json, os, sys
d = sys.argv[1]
sys.argv = sys.argv[:1] + ["--dummy"]
import urllib.request
def _off(*a, **k):
    raise OSError("offline")
urllib.request.urlopen = _off
from uedge import bbb, com
from uedge.hdf5 import hdf5_save
from uedge.compat import restore_version, provenance
com.nxleg[0, :] = [0, 2]; com.nxcore[0, :] = [0, 4]; com.nycore[0] = 0; com.nysol[0] = 2; com.nyout[0] = 0
com.geometry = "snull"; com.nhsp = 1; com.ngsp = 1; bbb.mhdgeo = -1; bbb.gengrid = 1; bbb.newgeo = 1
bbb.allocate()
hdf5_save(os.path.join(d, "new.h5"))
provenance.write_provenance = lambda h5, prov=None: None
hdf5_save(os.path.join(d, "old.h5"))
rep = restore_version(os.path.join(d, "new.h5"), apply=False, quiet=True)
out = {"target": rep.target, "set": sorted(rep.set), "pending": sorted(rep.pending), "warnings": [str(m) for m in rep.warnings]}
try:
    restore_version(os.path.join(d, "old.h5"), apply=False, quiet=True)
except Exception as e:
    out["old"] = str(e)
with open(os.path.join(d, "out.json"), "w") as f:
    json.dump(out, f)
"""


def test_save_round_trip_child(tmp_path):
    """A save the installed build writes names the tip's own history: restoring it changes nothing; a save written
    without the group raises, saying to name the version (read through provenance.read_provenance)."""
    script = tmp_path / "child.py"
    script.write_text(SAVE_CHILD)
    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    env.pop("PYTHONPATH", None)
    p = subprocess.run([sys.executable, "-I", str(script), str(tmp_path)], cwd=str(tmp_path), env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=600)
    assert p.returncode == 0, p.stdout[-3000:]
    out = json.loads((tmp_path / "out.json").read_text())
    assert out["target"].startswith("new.h5 (save, uedge_ver ") and out["target"].endswith("as dev)")
    assert out["set"] == [] and out["pending"] == [] and out["warnings"] == []
    assert "no provenance group" in out["old"] and "name the version" in out["old"]
