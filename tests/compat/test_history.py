"""tests/compat: the snapshots of the 20 v8/v9 release tags (T255), written by tools/compat/build_history.py.

No build and no uedge import: the committed files are read and checked. The tag commits are compared with git only
when the checkout has the tags (CI checkouts may not).
"""
import os
import re
import subprocess

import pytest

TAGS = ("8.0.0rc1", "8.0.0rc2", "8.0.0rc3", "8.0.0", "8.0.1", "8.0.2", "8.0.3", "v8.0.4-patch.0", "8.0.4-patch.1",
        "8.0.5-beta.0", "v8.0.5-beta.1", "8.0.5-beta.2", "8.0.5-patch.0", "v8.0.6-beta.2", "v8.1.0-patch.0",
        "v8.1.0-patch.1", "v8.1.1-patch.0", "v8.1.2-beta.0", "v8.1.2-patch.0", "v9.0.0-beta.1")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _tag_commit(tag):
    try:
        r = subprocess.run(["git", "rev-parse", "--verify", "-q", tag + "^{commit}"], cwd=ROOT,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True)
    except OSError:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def test_the_tool_and_the_tests_name_the_same_20_tags():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_history", os.path.join(ROOT, "tools", "compat",
                                                                                "build_history.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert tuple(mod.TAGS) == TAGS


def test_snapshots_dir_holds_the_20_tags_and_dev(schema):
    names = sorted(f[:-5] for f in os.listdir(schema.data_path("snapshots")) if f.endswith(".json"))
    assert names == sorted(TAGS + ("dev",))


def tag_problems(schema, doc, tag):
    """What a committed tag snapshot must hold beyond the schema (T255): its file's tag, the commit, the build."""
    problems = list(schema.snapshot_problems(doc))
    if doc.get("tag") != tag:
        problems.append("tag %r in %s.json" % (doc.get("tag"), tag))
    if not re.match(r"^[0-9a-f]{40}$", str(doc.get("commit"))):
        problems.append("commit %r is not 40 hex digits" % doc.get("commit"))
    b = doc.get("build", {})
    if not (b.get("kind") == "serial" and b.get("gomp_symbols") == 0):  # serial evidence: no GOMP_ symbol
        problems.append("build not serial: %r" % b)
    if not (b.get("fcompiler") == "gfortran" and str(b.get("fcompiler_version")).startswith("GNU Fortran")):
        problems.append("compiler not recorded")
    if not str(b.get("image")).startswith("yldot-linux:24.04 sha256:"):
        problems.append("image %r" % b.get("image"))
    if not (set(doc.get("versions", {})) == {"python", "numpy", "forthon"}
            and doc.get("platform", {}).get("system") == "Linux"):
        problems.append("versions or platform")
    if not (doc.get("reference_allocation") and isinstance(doc.get("uedge_version"), str)):
        problems.append("reference_allocation or uedge_version")
    # owner, T256 (review I1-m3): a change to exclusions.json re-dumps all 20 tags, so this stays an equality
    if doc.get("exclusions_sha256") != schema.sha256_file(schema.data_path("exclusions.json")):
        problems.append("exclusions_sha256 is not the committed exclusions.json's (re-dump: build_history.py "
                        "--dump-only)")
    return problems


@pytest.mark.parametrize("tag", TAGS)
def test_tag_snapshot_validates_and_names_its_build(schema, tag):
    path = schema.data_path("snapshots", tag + ".json")
    doc = schema.load(path)
    assert tag_problems(schema, doc, tag) == []
    with open(path) as f:
        assert f.read() == schema.dumps(doc)  # the canonical text
    want = _tag_commit(tag)
    if want is None:
        pytest.skip("git does not resolve %s here (a checkout without tags)" % tag)
    assert doc["commit"] == want


def test_every_old_tag_only_name_is_classified_or_tracked(schema):
    """An excluded name that only old builds expose carries the UEDGE version strings of the builds it was found in
    (T253, extended by T255 to all 20 builds)."""
    ex = schema.load(schema.data_path("exclusions.json"))
    versions = {schema.load(schema.data_path("snapshots", t + ".json"))["uedge_version"] for t in TAGS}
    for cls, members in ex["classes"].items():
        for name, e in members.items():
            if "tags" in e:
                assert set(e["tags"]) <= versions, (name, sorted(set(e["tags"]) - versions))
    assert ex["classes"]["workspace"]["bbb.tend"]["tags"]  # renamed bbb.tendoned (workspace) at the tip


def test_tag_problems_catches_a_wrong_name_commit_and_build(schema):
    doc = schema.load(schema.data_path("snapshots", "8.0.3.json"))
    assert tag_problems(schema, doc, "8.0.3") == []
    assert any("tag '8.0.3' in 8.0.2.json" in p for p in tag_problems(schema, doc, "8.0.2"))
    bad = dict(doc, commit="d9b3604d3b")
    assert any("40 hex" in p for p in tag_problems(schema, bad, "8.0.3"))
    bad = dict(doc, build=dict(doc["build"], kind="openmp", gomp_symbols=12))
    assert any("not serial" in p for p in tag_problems(schema, bad, "8.0.3"))
    bad = dict(doc, exclusions_sha256="0" * 64)
    assert any("exclusions_sha256" in p for p in tag_problems(schema, bad, "8.0.3"))
