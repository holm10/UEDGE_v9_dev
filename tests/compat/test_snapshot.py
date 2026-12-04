"""tests/compat: the defaults snapshot of the installed build (T254). Each dump runs a fresh child (a few seconds)."""
import filecmp
import importlib.metadata
import os
import subprocess
import sys

import pytest

# A plain `import uedge` in a child, isolated only by -I; it prints what the tests ask for
CHILD = r"""
import sys, urllib.request
names = sys.argv[1:]
sys.argv = sys.argv[:1] + ["--dummy"]
def _off(*a, **k):
    raise OSError("offline")
urllib.request.urlopen = _off
import uedge
if names == ["--varlist"]:
    for p in ("com", "aph", "api", "flx", "grd", "bbb", "svr", "ppp", "wdf", "ncl"):
        m = getattr(uedge, p, None)
        if m is not None:
            for n in m.varlist():
                print("VAR %s.%s" % (p, n))
else:
    for full in names:
        p, n = full.split(".")
        print("VAL %s %r" % (full, getattr(getattr(uedge, p), n)))
"""


def run_child(args, home, cwd):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["HOME"] = str(home)
    r = subprocess.run([sys.executable, "-I", "-c", CHILD] + list(args), cwd=str(cwd), env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=300)
    assert r.returncode == 0, r.stdout[-3000:]
    return r.stdout


@pytest.fixture(scope="module")
def dumps(tmp_path_factory, snapshot):
    d = tmp_path_factory.mktemp("snap")
    a, b = d / "a.json", d / "b.json"
    snapshot.take(str(a))
    snapshot.take(str(b))
    return a, b


def compared(schema, doc):
    return {k: doc[k] for k in schema.COMPARED_KEYS}


def test_two_dumps_of_one_build_are_identical(dumps):
    a, b = dumps
    assert a.read_bytes() == b.read_bytes()


def test_dump_validates_as_dev(schema, dumps):
    doc = schema.load(str(dumps[0]))
    assert schema.snapshot_problems(doc, dev=True) == []
    assert doc["entries"] == []
    assert not {"tag", "commit", "uedge_version"} & set(doc)


def test_committed_dev_json_is_this_build(schema, dumps):
    """Variable values, types and routine names of the committed dev.json equal a fresh dump (metadata aside)."""
    new, dev = schema.load(str(dumps[0])), schema.load(schema.data_path("snapshots", "dev.json"))
    assert compared(schema, new) == compared(schema, dev)
    assert new["counts"] == dev["counts"]
    assert new["exclusions_sha256"] == dev["exclusions_sha256"]


def test_statics_read_at_import_dynamics_after_the_reference_allocation(schema, dumps):
    v = schema.load(str(dumps[0]))["variables"]
    assert v["com.nx"]["value"] == 8 and v["com.ny"]["value"] == 4  # the .v defaults; REF + allocate make 6, 2
    assert v["bbb.afracs"]["dynamic"] and v["bbb.afracs"]["value"]["shape"] == [8, 4]  # (0:nx+1, 0:ny+1) of REF


def test_every_exposed_variable_is_tracked_or_excluded(schema, tmp_path, dumps):
    """An independent child lists varlist() of the ten packages: each name is a variable of the snapshot or in
    exactly one excluded class, and every excluded name is exposed unless it is marked as an old tag's."""
    out = run_child(["--varlist"], tmp_path, tmp_path)
    exposed = {ln[4:] for ln in out.splitlines() if ln.startswith("VAR ")}
    tracked = set(schema.load(str(dumps[0]))["variables"])
    ex = schema.load(schema.data_path("exclusions.json"))
    excl = schema.excluded(ex)
    tagged = {n for members in ex["classes"].values() for n, e in members.items() if "tags" in e}
    assert len(exposed) > 4000
    assert not tracked & set(excl)
    assert sorted(exposed - tracked - set(excl)) == []
    assert sorted(tracked - exposed) == []
    assert sorted(set(excl) - tagged - exposed) == []  # a stale exclusion
    assert sorted(tagged & exposed) == []  # an old tag's name that the tip exposes again
    for m in ("derived_when", "run_state_when"):
        assert sorted(set(ex[m]) - tracked) == []


def test_uedgerc_does_not_reach_the_dump(tmp_path, monkeypatch, snapshot, dumps):
    """A .uedgerc.py in the caller's HOME and cwd sets bbb.ftol for a plain import there, but not in the dump."""
    (tmp_path / ".uedgerc.py").write_text("from uedge import bbb\nbbb.ftol = 0.5\n")
    assert "VAL bbb.ftol 0.5" in run_child(["bbb.ftol"], tmp_path, tmp_path)  # positive control
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "c.json"
    snapshot.take(str(out))
    assert out.read_bytes() == dumps[0].read_bytes()


def test_child_isolates_itself(tmp_path, schema, snapshot, dumps):
    """The child, started directly from a directory and HOME that hold a .uedgerc.py, still dumps the defaults:
    it moves HOME and cwd itself, whoever starts it (take() also starts it isolated)."""
    (tmp_path / ".uedgerc.py").write_text("from uedge import bbb\nbbb.ftol = 0.5\n")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["HOME"] = str(tmp_path)
    raw = tmp_path / "raw.json"
    r = subprocess.run([sys.executable, "-I", snapshot.__file__, "--child", str(raw), schema.data_path("exclusions.json")],
                       cwd=str(tmp_path), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=300)
    assert r.returncode == 0, r.stdout[-3000:]
    assert schema.load(str(raw))["variables"] == schema.load(str(dumps[0]))["variables"]


def test_child_failure_raises_with_its_output(tmp_path, snapshot):
    bad = tmp_path / "python"
    bad.write_text("#!/bin/sh\necho child-said-this\nexit 3\n")
    bad.chmod(0o755)
    with pytest.raises(Exception, match="(?s)exit 3.*child-said-this"):
        snapshot.take(python=str(bad))


def test_relative_python_path_is_resolved_before_the_child_moves(tmp_path, monkeypatch, snapshot):
    """The child runs in a temp dir, so a relative interpreter path is made absolute first (review I1-m1)."""
    bad = tmp_path / "python"
    bad.write_text("#!/bin/sh\necho relative-path-ran\nexit 4\n")
    bad.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(Exception, match="(?s)exit 4.*relative-path-ran"):
        snapshot.take(python="./python")


def test_tag_needs_commit(snapshot):
    with pytest.raises(Exception, match="both tag and commit"):
        snapshot.take(tag="8.0.0rc1")


def test_tag_snapshot_records_identity(schema, snapshot, tmp_path):
    doc = snapshot.take(str(tmp_path / "t.json"), tag="vX", commit="abc", entries=["C0001"],
                        build={"note": "test"})
    assert (doc["tag"], doc["commit"], doc["entries"]) == ("vX", "abc", ["C0001"])
    assert doc["uedge_version"] and doc["uedge_version"] != "unknown"
    assert doc["build"]["note"] == "test"
    assert schema.snapshot_problems(doc) == []


def installed_record():
    """{path: PackagePath} of the uedge distribution installed from a wheel (its RECORD holds uedge/_build_info.json).
    A uedge.egg-info in the source tree, which `python -m pytest` from the repository root puts first on sys.path, is
    another distribution of the same name, listing src/uedge/... (probed): it is passed over."""
    for dist in importlib.metadata.distributions():
        if (dist.metadata["Name"] or "").lower() != "uedge":
            continue
        names = {str(f).replace(os.sep, "/"): f for f in (dist.files or [])}
        if "uedge/_build_info.json" in names:
            return names
    return None


def test_compat_files_are_in_the_installed_distribution(schema):
    names = installed_record()
    if names is None:
        pytest.skip("no uedge installed from a wheel (no RECORD with uedge/_build_info.json): an editable install")
    for rel in ("__init__.py", "schema.py", "snapshot.py", "provenance.py", "data/exclusions.json", "data/changes.json",
                "data/snapshots/dev.json",
                "data/snapshots/8.0.0rc1.json", "data/snapshots/v9.0.0-beta.1.json"):
        key = "uedge/compat/" + rel
        assert key in names, key
        installed = str(names[key].locate())
        tree = os.path.join(os.path.dirname(schema.__file__), *rel.split("/"))
        assert filecmp.cmp(installed, tree, shallow=False), "installed %s differs from the tree" % key
