"""tests/compat: the build check tests/compat/build_check.py and its workflow compat-build-check.yml (T262, epic T159
7.4 and 11).

The decision (build or not) and the comparison are shown on synthetic data and throwaway git repositories, without a
build; the compare command also runs on the installed build (a dump in a fresh child, under a second), against the
committed dev.json and against a doctored copy. The workflow is read as text and checked against the rules of its
header (no path filter, pull_request, the head commit, the image's pins).
"""
import copy
import importlib.util
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT = os.path.join(ROOT, "tests", "compat", "build_check.py")
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "compat-build-check.yml")
WHEEL_WORKFLOW = os.path.join(ROOT, ".github", "workflows", "build-test-wheel.yml")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def bc():
    return _load("build_check_under_test", SCRIPT)


def run(*args, cwd=ROOT):
    r = subprocess.run([sys.executable, "-I", SCRIPT] + list(args), cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True, timeout=600)
    return r.returncode, r.stdout


# --- the decision: build unless every changed path is an AI-layer path ---------------------------------------------

AI_LAYER = ["CLAUDE.md", ".mcp.json", ".claude/context/testing.md", ".claude/skills/x/SKILL.md", ".githooks/pre-push",
            ".github/workflows/claude-review.yml", ".github/workflows/claude-x.yaml"]
PRODUCT = ["bbb/bbb.v", "bbb/pandf.m", "com/blasext.F90", "com/dsum.f", "bbb/bbb.h", "Makefile.Forthon",
           "uedgeC_Forthon.c", "setup.py", "pyproject.toml", "src/uedge/hdf5.py",
           "src/uedge/compat/data/snapshots/dev.json", "src/uedge/compat/data/changes.json",
           "src/uedge/compat/snapshot.py", "tests/compat/build_check.py", ".github/workflows/compat-build-check.yml",
           "README.md", "docs/physics_specs/x.md", "tests/yldot/test_x.py", ".github/CODEOWNERS",
           "subdir/CLAUDE.md", "x.claude/y", ".github/workflows/claude.yml.bak"]


def test_ai_layer_only_needs_no_build(bc):
    assert bc.needs_build([]) is False
    assert bc.needs_build(AI_LAYER) is False
    for p in AI_LAYER:
        assert bc.needs_build([p]) is False, p


@pytest.mark.parametrize("path", PRODUCT)
def test_any_other_path_needs_the_build(bc, path):
    assert bc.needs_build([path]) is True
    assert bc.needs_build(AI_LAYER + [path]) is True


def _paths_ignore_lists(text):
    """Each paths-ignore list of a workflow, read as text: the quoted items under each 'paths-ignore:' line."""
    lists, cur = [], None
    for line in text.splitlines():
        if re.match(r"^\s*paths-ignore:\s*$", line):
            cur = []
            lists.append(cur)
        elif cur is not None and re.match(r'^\s*-\s*"[^"]*"\s*$', line):
            cur.append(re.search(r'"([^"]*)"', line).group(1))
        elif cur is not None and line.strip():
            cur = None
    return lists


def _glob_regex(glob):
    """A paths-ignore glob as a regex over repository paths: ** any path, * any part of one name."""
    out = re.escape(glob).replace(r"\*\*", "\0").replace(r"\*", "[^/]*").replace("\0", ".*")
    return re.compile("^" + out + "$")


def test_process_list_is_build_test_wheels_paths_ignore(bc):
    """The decision equals build-test-wheel.yml's skip on every sample path (its push and pull_request lists)."""
    with open(WHEEL_WORKFLOW) as f:
        lists = _paths_ignore_lists(f.read())
    assert len(lists) == 2 and lists[0] == lists[1] and len(lists[0]) >= 6, lists
    globs = [_glob_regex(g) for g in lists[0]]
    for p in AI_LAYER + PRODUCT:
        ignored = any(g.match(p) for g in globs)
        assert bc.needs_build([p]) is (not ignored), p


def test_process_list_is_change_kinds_process(bc):
    ck = _load("change_kind_for_build_check", os.path.join(ROOT, ".claude", "hooks", "change_kind.py"))
    assert ck.PROCESS.pattern == bc.PROCESS.pattern
    for p in AI_LAYER + PRODUCT:
        assert bool(ck.PROCESS.match(p)) is (not bc.needs_build([p])), p


# --- changed: the paths from the merge base to the head --------------------------------------------------------------

class Repo:
    def __init__(self, path):
        self.path = str(path)
        os.makedirs(self.path)
        for args in (("init", "-q", "-b", "main"), ("config", "user.email", "t@example.invalid"),
                     ("config", "user.name", "t"), ("config", "commit.gpgsign", "false"),
                     ("config", "core.hooksPath", "/dev/null")):
            self.git(*args)

    def git(self, *args):
        r = subprocess.run(["git", "-C", self.path] + list(args), capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    def commit(self, files):
        for rel, text in files.items():
            p = os.path.join(self.path, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"bbb/bbb.v": "x\n", "CLAUDE.md": "x\n"})
    return r


def test_changed_counts_the_head_side_only(repo, tmp_path):
    """A base-branch commit after the fork point (a product file) does not make an AI-layer PR build."""
    repo.git("checkout", "-q", "-b", "pr")
    head = repo.commit({".claude/context/x.md": "y\n"})
    repo.git("checkout", "-q", "main")
    base = repo.commit({"bbb/bbb.v": "changed on the base\n"})
    out_file = tmp_path / "out.txt"
    rc, out = run("changed", "--base", base, "--head", head, "--repo", repo.path, "--github-output", str(out_file))
    assert rc == 0 and "build: no (AI-layer paths only)" in out, out
    assert out_file.read_text() == "build=false\n"


def test_changed_builds_on_a_product_path(repo, tmp_path):
    base = repo.git("rev-parse", "HEAD")
    repo.git("checkout", "-q", "-b", "pr")
    repo.commit({".claude/context/x.md": "y\n"})
    head = repo.commit({"bbb/bbb.v": "a default changed\n"})
    out_file = tmp_path / "out.txt"
    out_file.write_text("earlier=1\n")
    rc, out = run("changed", "--base", base, "--head", head, "--repo", repo.path, "--github-output", str(out_file))
    assert rc == 0 and "build: yes (1 path(s) outside the AI layer, first bbb/bbb.v)" in out, out
    assert out_file.read_text() == "earlier=1\nbuild=true\n"  # appended, as GITHUB_OUTPUT is


def test_changed_with_no_change_needs_no_build(repo, tmp_path):
    head = repo.git("rev-parse", "HEAD")
    rc, out = run("changed", "--base", head, "--head", head, "--repo", repo.path)
    assert rc == 0 and "build: no (no path changed)" in out, out


def test_changed_unknown_revision_is_a_usage_error(repo, tmp_path):
    out_file = tmp_path / "out.txt"
    head = repo.git("rev-parse", "HEAD")
    rc, out = run("changed", "--base", "0" * 40, "--head", head, "--repo", repo.path, "--github-output",
                  str(out_file))
    assert rc == 2 and "error:" in out, out
    assert not out_file.exists()  # no decision written: the workflow's "Refuse a missing decision" step fails


def test_changed_without_merge_base_is_a_usage_error(repo):
    head = repo.git("rev-parse", "HEAD")
    repo.git("checkout", "-q", "--orphan", "other")
    other = repo.commit({"a": "b\n"})
    rc, out = run("changed", "--base", other, "--head", head, "--repo", repo.path)
    assert rc == 2 and "merge-base" in out, out


# --- the comparison ------------------------------------------------------------------------------------------------

def var(value, type_="integer", dynamic=False):
    return {"group": "Grp", "type": type_, "dynamic": dynamic, "attrs": ["input"], "value": value}


def snap():
    return {"schema": 1, "kind": "snapshot", "entries": ["C0001"], "build": {"kind": "serial"},
            "versions": {"python": "3.12.3"}, "platform": {"system": "Linux"},
            "counts": {"exposed": 3, "excluded": 0, "tracked": 3, "unreadable": 0},
            "packages": {"bbb": {"routines": ["allocate", "exmain"]}, "com": {"routines": []}},
            "variables": {"bbb.ftol": var(1e-8, "double"), "bbb.isteon": var(1),
                          "bbb.afracs": var({"fill": 0.0, "shape": [8, 4]}, "double", True)}}


def test_equal_snapshots_have_no_difference(bc):
    assert bc.differences(snap(), snap()) == []


def test_metadata_is_not_compared(bc):
    b = snap()
    b.update(entries=[], build={"kind": "openmp"}, versions={"python": "3.14"}, platform={"system": "Darwin"},
             counts={"exposed": 9, "excluded": 6, "tracked": 3, "unreadable": 0}, exclusions_sha256="0" * 64)
    assert bc.differences(b, snap()) == []


def test_a_changed_default_names_the_variable_and_both_values(bc):
    b = snap()
    b["variables"]["bbb.ftol"]["value"] = 1e-7
    assert bc.differences(b, snap()) == ["bbb.ftol value: built 1e-07, dev.json 1e-08"]


def test_int_and_float_of_one_value_are_equal_the_type_field_carries_it(bc):
    """Values compare as Python ==, so 1 and 1.0 are equal (as the data check's diffs reads them); the type field
    carries a type change."""
    b = snap()
    b["variables"]["bbb.isteon"]["value"] = 1.0
    assert bc.differences(b, snap()) == []
    b["variables"]["bbb.isteon"]["type"] = "double"
    assert bc.differences(b, snap()) == ['bbb.isteon type: built "double", dev.json "integer"']


def test_type_unreadable_and_attribute_fields(bc):
    b = snap()
    del b["variables"]["bbb.afracs"]["value"]
    b["variables"]["bbb.afracs"]["unreadable"] = "unallocated"
    b["variables"]["bbb.isteon"]["attrs"] = []
    assert bc.differences(b, snap()) == [
        'bbb.afracs value: built <none>, dev.json {"fill": 0.0, "shape": [8, 4]}',
        'bbb.afracs unreadable: built "unallocated", dev.json <none>',
        'bbb.isteon attrs: built [], dev.json ["input"]']


def test_variables_and_routines_on_one_side(bc):
    b, d = snap(), snap()
    b["variables"]["bbb.new"] = var(3)
    del b["variables"]["bbb.isteon"]
    b["packages"]["bbb"]["routines"] = ["allocate", "newroutine"]
    b["packages"]["wdf"] = {"routines": []}
    del b["packages"]["com"]
    assert bc.differences(b, d) == [
        "routine bbb.newroutine: added in the build (not in dev.json)",
        "routine bbb.exmain: missing from the build (in dev.json)",
        "package com: only in dev.json",
        "package wdf: only in the build",
        "bbb.isteon: only in dev.json (dev.json 1)",
        "bbb.new: only in the build (built 3)"]


def test_a_long_value_is_cut(bc):
    b = snap()
    b["variables"]["bbb.afracs"]["value"] = {"data": list(range(500)), "shape": [500]}
    (line,) = bc.differences(b, snap())
    built = line.split("built ", 1)[1].split(", dev.json")[0]
    assert built.endswith("chars)") and len(built) < 260, line


def test_the_compared_keys_are_the_schemas(bc):
    schema = _load("schema_for_build_check", os.path.join(ROOT, "src", "uedge", "compat", "schema.py"))
    assert tuple(schema.COMPARED_KEYS) == ("packages", "variables")


# --- compare on the installed build ---------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def built(tmp_path_factory):
    snapshot = _load("snapshot_for_build_check", os.path.join(ROOT, "src", "uedge", "compat", "snapshot.py"))
    out = tmp_path_factory.mktemp("built") / "built.json"
    snapshot.take(str(out))
    return out


def test_compare_passes_on_the_committed_dev_json(built, tmp_path):
    summary = tmp_path / "summary.md"
    rc, out = run("compare", "--built", str(built), "--summary", str(summary))
    assert rc == 0 and "dev.json equals this build" in out, out
    assert "**dev.json equals this build**" in summary.read_text()


def test_compare_fails_on_a_changed_default_with_both_values(built, tmp_path):
    dev = json.load(open(os.path.join(ROOT, "src", "uedge", "compat", "data", "snapshots", "dev.json")))
    assert dev["variables"]["bbb.ftol"]["value"] == 1e-8
    doctored = copy.deepcopy(dev)
    doctored["variables"]["bbb.ftol"]["value"] = 1e-7
    p = tmp_path / "dev.json"
    p.write_text(json.dumps(doctored))
    summary = tmp_path / "summary.md"
    rc, out = run("compare", "--built", str(built), "--dev", str(p), "--summary", str(summary))
    assert rc == 1, out
    assert "bbb.ftol value: built 1e-08, dev.json 1e-07" in out and "FAIL: 1 difference(s)" in out, out
    assert "regenerate dev.json" in out
    assert "bbb.ftol value: built 1e-08, dev.json 1e-07" in summary.read_text()


def test_compare_fails_on_an_invalid_dev_json(built, tmp_path):
    dev = json.load(open(os.path.join(ROOT, "src", "uedge", "compat", "data", "snapshots", "dev.json")))
    dev["tag"] = "v0"  # a tag snapshot without its commit
    p = tmp_path / "dev.json"
    p.write_text(json.dumps(dev))
    rc, out = run("compare", "--built", str(built), "--dev", str(p))
    assert rc == 1 and "invalid" in out and "needs tag and commit" in out, out


def test_compare_dumps_the_installed_build_itself(tmp_path):
    rc, out = run("compare", cwd=str(tmp_path))
    assert rc == 0 and "the installed build" in out and "dev.json equals this build" in out, out


def test_compare_dump_failure_is_a_usage_error(tmp_path):
    bad = tmp_path / "python"
    bad.write_text("#!/bin/sh\necho no-uedge-here\nexit 3\n")
    bad.chmod(0o755)
    rc, out = run("compare", "--python", str(bad))
    assert rc == 2 and "the dump failed" in out and "no-uedge-here" in out, out


# --- the workflow ----------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def workflow():
    with open(WORKFLOW) as f:
        return f.read()


def test_workflow_runs_on_every_pull_request_without_a_filter(workflow):
    code = "\n".join(ln for ln in workflow.splitlines() if not ln.lstrip().startswith("#"))
    assert re.search(r"^on:\n  pull_request:\n    types: \[opened, synchronize, reopened\]\n\n", code, re.M), code
    assert "pull_request_target" not in code and "push:" not in code
    assert "paths" not in code and "branches" not in code  # no filter: a required check never stays pending
    assert re.search(r"^    name: compat build check\b", code, re.M)  # the required-check context


def test_workflow_builds_the_head_with_the_images_pins(workflow):
    code = "\n".join(ln for ln in workflow.splitlines() if not ln.lstrip().startswith("#"))
    assert "ref: ${{ github.event.pull_request.head.sha }}" in code
    assert 'python-version: "3.12"' in code
    mr = open(os.path.join(ROOT, "tests", "yldot", "tools", "make_references.py")).read()
    pins = re.search(r"^PINS = \(([^)]*)\)", mr, re.M).group(1)
    for pin in re.findall(r'"([^"]+)"', pins):
        assert pin in code, pin
    assert '-C "--build-option=--serial"' in code and "--no-build-isolation" in code
    assert "pip install --no-deps dist/*.whl" in code


def test_workflow_steps_are_gated_on_the_decision(workflow):
    steps = re.split(r"\n    - name: ", workflow)[1:]
    by_name = {s.split("\n", 1)[0]: s for s in steps}
    assert "tests/compat/build_check.py changed" in by_name["Decide whether the build is needed"]
    assert "--github-output" in by_name["Decide whether the build is needed"]
    gate = "if: steps.changed.outputs.build == 'true'"
    for name in ("Install the build dependencies (the image's pins)", "Build and install the serial wheel",
                 "Compare the built values with dev.json"):
        assert gate in by_name[name], name
    assert "if: steps.changed.outputs.build == 'false'" in by_name["Report success without building"]
    refuse = by_name["Refuse a missing decision"]
    assert "!= 'true' && steps.changed.outputs.build != 'false'" in refuse and "exit 1" in refuse
    assert "tests/compat/build_check.py compare" in by_name["Compare the built values with dev.json"]
    for s in steps:  # no ${{ }} inside run: blocks
        run_block = s.split("run: |", 1)[1] if "run: |" in s else ""
        assert "${{" not in run_block, s
