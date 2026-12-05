"""tests/compat: the restore engine on a real deck (T257, epic 11 "Restore on a real deck").

For each built tag T, the d_only yldot deck runs in three fresh children of the installed build (restore_child.py):
the engine (restore_version(T) -> deck -> allocate -> finish_restore()), the oracle S_T (T's scalars and static arrays
loaded straight from the JSON, without the engine) and S_R (the plain deck, once). The engine's state just before
exmain must equal the expected merge: tracked scalars and static arrays, and every excluded variable, as in S_T; a
dynamic array S_R's value where S_R differs from R's default (the deck set it) and T's default elsewhere, with the parts
a derived_when rule names as in S_T.

A synthetic case (a slab deck and a made-up T) covers what no real tag exercises: dynamic arrays restored around the
deck's own settings, a derived part left to setup, a non-uniform default at other dimensions, model-removed entries
selected by T and by the deck.
"""
import copy
import importlib.util
import json
import os
import subprocess
import sys

import numpy as np
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
COMPAT = os.path.join(ROOT, "src", "uedge", "compat")


def _load(name):
    """A module of the tree's compat package, by path (this process never imports uedge; conftest.py's pattern)."""
    spec = importlib.util.spec_from_file_location("tree_compat_deck_" + name, os.path.join(COMPAT, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

CHILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "restore_child.py")
FAMILY = os.path.join(ROOT, "tests", "yldot", "families", "d_only")
DATA = os.path.join(COMPAT, "data")
TAGS = sorted(f[:-5] for f in os.listdir(os.path.join(DATA, "snapshots")) if f.endswith(".json") and f != "dev.json")


def _run(mode, spec, tmp):
    sp = os.path.join(tmp, "%s-spec.json" % mode)
    out = os.path.join(tmp, "%s-out.json" % mode)
    with open(sp, "w") as f:
        json.dump(spec, f)
    env = dict(os.environ)
    env["OMP_NUM_THREADS"] = "1"
    env.pop("PYTHONPATH", None)
    r = subprocess.run([sys.executable, "-I", CHILD, mode, sp, out], cwd=tmp, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True, timeout=600)
    assert r.returncode == 0, "%s child failed:\n%s" % (mode, "\n".join(r.stdout.splitlines()[-40:]))
    with open(out) as f:
        return json.load(f)


def _arr(v, typ="double"):
    """numpy array of an encoded value (elements in Fortran order); a scalar as a 0-d array."""
    if isinstance(v, dict):
        n = int(np.prod(v["shape"])) if v["shape"] else 1
        flat = [v["fill"]] * n if "fill" in v else v["data"]
        flat = [float(x) if isinstance(x, str) and x in ("nan", "inf", "-inf") and not typ.startswith("character")
                else x for x in flat]
        return np.array(flat, dtype=object).reshape(v["shape"], order="F")
    return np.array(v, dtype=object)


def _expand(v, shape, typ):
    """T's or R's default at the live shape: same shape, or uniform; None when not uniform at another shape."""
    a = _arr(v, typ)
    if a.shape == tuple(shape):
        return a
    flat = list(a.ravel())
    if flat and all(x == flat[0] for x in flat):
        return np.full(shape, flat[0], dtype=object)
    return None


def _eq(a, b):
    return a == b or (isinstance(a, float) and isinstance(b, float) and a != a and b != b)


def _same(x, y):
    a, b = _arr(x), _arr(y)
    if a.shape != b.shape:
        return False
    return all(_eq(p, q) for p, q in zip(a.ravel(), b.ravel()))


def _derived_mask(name, rules, shape, lbounds):
    """Every part any derived_when rule of the name names, whatever its condition (the oracle does not evaluate)."""
    restore = _load("restore")
    m = np.zeros(shape, dtype=bool)
    for r in rules.get(name, {}).get("rules", []):
        idx = restore.part_index(r["part"], lbounds, shape)
        if idx is None:
            m[...] = True
        else:
            m[idx] = True
    return m


def expected_merge(s_t, s_r, t_doc, r_doc, changes, exclusions, lbounds):
    """The engine-free expected state of epic 11 (see the module docstring)."""
    added = {e["var"]: e for e in changes["entries"] if e["kind"] == "added" and "var" in e}
    rules = exclusions["derived_when"]
    exp = dict(s_t)
    for name, re_ in r_doc["variables"].items():
        if not re_["dynamic"] or name not in s_r or "value" not in re_:
            continue
        if name in t_doc["variables"]:
            tv = t_doc["variables"][name].get("value")
        elif name in added:
            tv = added[name]["neutral"]
        else:
            continue
        sr = _arr(s_r[name])
        shape = sr.shape
        rdef, tdef = _expand(re_["value"], shape, re_["type"]), (
            _expand(tv, shape, re_["type"]) if tv is not None else None)
        if rdef is None or tdef is None:
            exp[name] = s_r[name] if name not in s_t else s_t[name]
            continue
        deck = np.vectorize(lambda a, b: not _eq(a, b), otypes=[bool])(sr, rdef)
        e = np.where(deck, sr, tdef)
        if name in rules:
            st = _arr(s_t[name])
            m = _derived_mask(name, rules, shape, lbounds.get(name))
            e = np.where(m, st, e)
        exp[name] = e
    return exp


def compare(dump, exp):
    bad = []
    for name in sorted(set(exp) | set(dump)):
        if name not in dump or name not in exp:
            bad.append("%s: in %s only" % (name, "the engine's state" if name in dump else "the expected merge"))
            continue
        e = exp[name]
        if isinstance(e, np.ndarray):
            a = _arr(dump[name])
            if a.shape != e.shape or not all(_eq(p, q) for p, q in zip(a.ravel(), e.ravel())):
                bad.append("%s: engine %s, expected %s" % (name, str(dump[name])[:80], str(e.ravel()[:4])))
        elif not _same(dump[name], e):
            bad.append("%s: engine %s, expected %s" % (name, str(dump[name])[:80], str(e)[:80]))
    return bad


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    tmp = str(tmp_path_factory.mktemp("plain"))
    spec = {"deck": os.path.join(FAMILY, "input.py"), "cwd": FAMILY, "tag": "dev"}
    out = _run("plain", spec, tmp)
    return out["dump"]


@pytest.fixture(scope="module")
def docs():
    with open(os.path.join(DATA, "changes.json")) as f:
        changes = json.load(f)
    with open(os.path.join(DATA, "exclusions.json")) as f:
        exclusions = json.load(f)
    with open(os.path.join(DATA, "snapshots", "dev.json")) as f:
        r_doc = json.load(f)
    return changes, exclusions, r_doc


# Fortran lower bounds of the dynamic arrays with derived_when rules, from the .v declarations' Dimension (the
# engine reads them from Forthon's listvar at run time; here they come from the child's dump of listvar)
LBOUNDS_SRC = r"""
import json
from uedge.compat import restore, schema
import uedge
ex = schema.load(schema.data_path("exclusions.json"))
lb = {}
for name in ex["derived_when"]:
    pkg, var = name.split(".", 1)
    mod = getattr(uedge, pkg)
    if var in mod.varlist() and mod.isdynamic(var):
        lb[name] = restore.lower_bounds(restore._dimension(mod, var))
out["lbounds"] = lb
"""


@pytest.mark.parametrize("tag", TAGS)
def test_real_deck(tag, plain, docs, tmp_path):
    """Epic 11: restore_version(T) -> d_only -> allocate -> finish_restore() equals the expected merge."""
    changes, exclusions, r_doc = docs
    spec = {"deck": os.path.join(FAMILY, "input.py"), "cwd": FAMILY, "tag": tag, "extra": LBOUNDS_SRC}
    eng = _run("engine", spec, str(tmp_path))
    ora = _run("oracle", dict(spec, extra=None), str(tmp_path))
    with open(os.path.join(DATA, "snapshots", tag + ".json")) as f:
        t_doc = json.load(f)
    rep1, rep2 = eng["reports"]
    assert rep1["unaccounted"] == [] and rep2["unaccounted"] == []
    assert len(eng["dump"]) > 3000  # every readable variable of the ten packages, not only the tracked ones
    exp = expected_merge(ora["dump"], plain, t_doc, r_doc, changes, exclusions, eng["lbounds"])
    bad = compare(eng["dump"], exp)
    assert not bad, "%d variables differ from the expected merge:\n  %s" % (len(bad), "\n  ".join(bad[:30]))


# ---------------------------------------------------------------------------------------------------------------------
# Synthetic: what the real tags do not exercise

SLAB = r"""
from uedge import bbb, com
com.nxleg[0, :] = [0, 2]; com.nxcore[0, :] = [0, 6]; com.nycore[0] = 0; com.nysol[0] = 3; com.nyout[0] = 0
com.geometry = "snull"; com.nhsp = 1; com.ngsp = 1; bbb.mhdgeo = -1; bbb.gengrid = 1; bbb.newgeo = 1
bbb.flalfe = 0.3          # the deck wins over T's 0.5
bbb.iswobcvsix = 1        # outer-wall rows of the per-cell wall arrays are the user's, not derived
bbb.allocate()
bbb.difniv[4, 0] = 7.0     # one element of a dynamic array T restores
"""

CHECKS = r"""
import numpy as np
from uedge import bbb
for n in ("lyniix", "lyni", "difniv", "fngxlb_use"):
    out[n] = np.asarray(getattr(bbb, n)).tolist()
out["flalfe"] = float(bbb.flalfe)
out["flalfi"] = float(bbb.flalfi)
out["ineudif"] = int(bbb.ineudif)
"""

# Rules on bbb.difniv (Dimension (0:ny+1,1:nisp); ny = 3 in SLAB): row 0 derived in the case (geometry holds), row 1
# not (mhdgeo = -1), row 2 on the allocate path with a condition that held at R's reference allocation (flalfe 0.21)
# but not in the case (0.3), row 3 a condition that cannot be evaluated (an array element); row 4 has no rule
DIFNIV_RULES = [
    {"condition": "(geometry .eq. \"snull\")", "kind": "assign", "part": "(0,:)", "path": "ueinit", "where": "test"},
    {"condition": "(mhdgeo .eq. 1)", "kind": "assign", "part": "(1,:)", "path": "ueinit", "where": "test"},
    {"condition": "(flalfe .eq. 0.21)", "kind": "assign", "part": "(2,:)", "path": "allocate > test", "where": "test"},
    {"condition": "(inewton(igrid) .eq. 0)", "kind": "assign", "part": "(3,:)", "path": "ueinit", "where": "test"},
]


def synthetic(dev, changes, exclusions):
    """(T, R, changes, exclusions, ids) for the synthetic case: R is dev with seven new entries, T is dev with their
    changes undone and two differences no entry explains; difniv gets the rules of DIFNIV_RULES."""
    t, r, ch, ex = copy.deepcopy(dev), copy.deepcopy(dev), copy.deepcopy(changes), copy.deepcopy(exclusions)
    n = len(ch["entries"])
    ids = ["C%04d" % (n + i) for i in range(1, 8)]

    def entry(i, kind, **kw):
        e = {"id": ids[i], "kind": kind, "reason": "synthetic (T257 test)", "source": "tests/compat"}
        e.update(kw)
        ch["entries"].append(e)
    tv, rv = t["variables"], r["variables"]
    tv["bbb.flalfe"]["value"] = 0.5
    entry(0, "default-changed", var="bbb.flalfe", old=0.5, new=0.21)
    tv["bbb.flalfi"]["value"] = 0.4
    entry(1, "default-changed", var="bbb.flalfi", old=0.4, new=0.21)
    tv["bbb.lyniix"]["value"] = {"fill": 0.05, "shape": tv["bbb.lyniix"]["value"]["shape"]}
    entry(2, "default-changed", var="bbb.lyniix", old=tv["bbb.lyniix"]["value"], new=rv["bbb.lyniix"]["value"])
    tv["bbb.difniv"]["value"] = {"fill": 3.0, "shape": tv["bbb.difniv"]["value"]["shape"]}
    entry(6, "default-changed", var="bbb.difniv", old=tv["bbb.difniv"]["value"], new=rv["bbb.difniv"]["value"])
    entry(3, "model-removed", selected_by=["bbb.flalfe == 0.5", "bbb.flalfi == 0.4"], routines=["bbb.fake_t"],
          last_tags=["8.0.3"],
          archive="8.0.3")
    entry(4, "model-removed", selected_by=["bbb.iswobcvsix == 1"], routines=["bbb.fake_deck"], last_tags=["8.0.3"],
          archive="8.0.3")
    entry(5, "model-removed", selected_by=["bbb.flalfe == 9.0"], routines=["bbb.fake_none"], last_tags=["8.0.3"],
          archive="8.0.3")
    ch["entries"].sort(key=lambda e: e["id"])
    # no entry: a non-uniform dynamic array (at the reference shape; the deck's dimensions differ) and a scalar
    shape = tv["bbb.fngxlb_use"]["value"]["shape"]
    tv["bbb.fngxlb_use"]["value"] = {"data": [float(i) for i in range(int(np.prod(shape)))], "shape": shape}
    tv["bbb.ineudif"]["value"] = 1
    r["entries"] = list(r["entries"]) + ids
    ex["derived_when"]["bbb.difniv"] = {"group": "Comtra", "relative_to": None, "rules": DIFNIV_RULES}
    return t, r, ch, ex, ids


def test_synthetic_deck(docs, tmp_path):
    changes, exclusions, dev = docs
    t, r, ch, ex, ids = synthetic(dev, changes, exclusions)
    paths = {}
    for k, d in (("t", t), ("r", r), ("changes", ch), ("exclusions", ex)):
        paths[k] = str(tmp_path / ("%s.json" % k))
        with open(paths[k], "w") as f:
            json.dump(d, f)
    deck = tmp_path / "deck.py"
    deck.write_text(SLAB)
    spec = {"deck": str(deck), "cwd": str(tmp_path), "tag": None, "data": paths, "extra": CHECKS}
    out = _run("engine", spec, str(tmp_path))
    rep1, rep2 = out["reports"]
    # phase 1: T's scalars, the deck wins; one warning per model-removed entry T selects, first
    assert out["flalfe"] == 0.3 and out["flalfi"] == 0.4 and out["ineudif"] == 1
    assert sorted(rep1["unaccounted"]) == ["bbb.fngxlb_use", "bbb.ineudif"]
    mr1 = [w for w in rep1["warnings"] if "model-removed" in w]
    assert len(mr1) == 1 and mr1[0].startswith("UEDGE-COMPAT %s model-removed" % ids[3]) and "8.0.3" in mr1[0]
    assert rep1["messages"][0] == mr1[0]
    assert not any(ids[5] in w for w in rep1["warnings"]) and not any(ids[4] in w for w in rep1["warnings"])
    assert set(rep1["pending"]) >= {"bbb.lyniix", "bbb.difniv", "bbb.fngxlb_use"}
    # phase 2, difniv by rows: 0 derived in the case, 1 restored, 2 derived at R's reference allocation, 3 cannot be
    # evaluated (left), 4 set by the deck
    difniv = np.array(out["difniv"])[:, 0]
    assert difniv.tolist() == [0.0, 3.0, 0.0, 0.0, 7.0]
    assert rep2["deck"]["bbb.difniv"] == [1, 5]
    # lyniix: both rows are derived at the reference allocation (ispfbcvsix = iswobcvsix = 0), so the snapshots
    # hold derived values there, not defaults: left as setup made it
    lyniix = np.array(out["lyniix"])
    assert np.all(lyniix[0] == out["lyni"][0]) and not np.any(lyniix == 0.05)
    # fngxlb_use: T's default not uniform, the deck's dimensions differ: warned, left at R's default
    assert any("fngxlb_use" in w and "dimensions" in w for w in rep2["warnings"])
    assert np.all(np.array(out["fngxlb_use"]) == dev["variables"]["bbb.fngxlb_use"]["value"]["fill"])
    # the deck selects ids[4] (iswobcvsix = 1): warned once, in phase 2; ids[3], which the case now selects too
    # (flalfi 0.4 after phase 1), was warned in phase 1 and is not repeated
    mr2 = [w for w in rep2["warnings"] if "model-removed" in w]
    assert len(mr2) == 1 and ids[4] in mr2[0] and "the case's settings" in mr2[0]
