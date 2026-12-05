"""The build check of the version-compatibility record (epic T159 7.4, ticket T262).

Usage, from the repository root (the parent imports no uedge: the dump runs in a fresh child of the installed build)::

    python -I tests/compat/build_check.py changed --base REV --head REV [--repo PATH] [--github-output FILE]
    python -I tests/compat/build_check.py compare [--built FILE] [--dev FILE] [--python PY] [--summary FILE]

changed decides whether a pull request needs the build: it lists the paths changed from the merge base of --base and
--head to --head (git diff --no-renames) and answers build: no only when every one of them is an AI-layer path (the
PROCESS list below, the paths-ignore list of build-test-wheel.yml and change_kind.py's PROCESS) or there is none;
any other path, a product source, compat data, a test, a document or a workflow, answers build: yes. With
--github-output it appends build=true or build=false to that file (GitHub's step outputs).

compare dumps the installed build (this interpreter's, or --python's) with this tree's src/uedge/compat/snapshot.py
(snapshot.take, a fresh isolated child) and compares the keys of schema.COMPARED_KEYS (packages and variables) with
this tree's src/uedge/compat/data/snapshots/dev.json (or --dev). --built FILE compares a snapshot already written
instead of dumping (the release step compares a tag snapshot with the tag's dev.json this way). The other keys
(build, versions, platform, entries, counts, ...) record the dumping build and are not compared. Every difference is
one line: a variable only on one side, or a field of a variable (value, unreadable, type, dynamic, group, attrs) with
both values as canonical JSON; a package present on one side; a routine added in the build or missing from it.
Fields compare with Python == on the loaded JSON, as the data check's diffs do (seed_changes.diffs): a value moving
1 -> 1.0, 1 -> true or 0.0 -> -0.0 is no difference (a type change shows in the type field).

Exit codes: 0 equal (changed: the decision was made), 1 a difference or a --dev document that does not validate,
2 usage (an unknown revision, no merge base, a dump that failed).

compat-build-check.yml runs both on every pull request (its job "compat build check"); it builds and runs the PR's
own code, so this file, its test and the workflow are triggers of the data check's Compat criteria: changed rule
(tools/compat/check_defaults.py CRITERIA_PATHS), which v9-develop's copy judges. Standard library only.
"""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
COMPAT = os.path.join(ROOT, "src", "uedge", "compat")
# The AI-layer (process) paths: build-test-wheel.yml's paths-ignore, change_kind.py's PROCESS. Keep the three in
# step (tests/compat/test_build_check.py compares them).
PROCESS = re.compile(r"^(CLAUDE\.md$|\.mcp\.json$|\.claude/|\.githooks/|\.github/workflows/claude-[^/]*\.ya?ml$)")
FIELDS = ("value", "unreadable", "type", "dynamic", "group", "attrs")
CUT = 200


def _load(name):
    """schema.py or snapshot.py of this tree, by path (never import uedge in this process)."""
    spec = importlib.util.spec_from_file_location("build_check_" + name, os.path.join(COMPAT, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------------------------------------------------
# changed: does the pull request need the build?

def needs_build(paths):
    """True when any path is not an AI-layer path; False for none."""
    return any(not PROCESS.match(p) for p in paths)


class Usage(Exception):
    pass


def _git(repo, *args):
    r = subprocess.run(["git", "-C", repo] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True)
    if r.returncode != 0:
        raise Usage("git %s failed (exit %d): %s" % (" ".join(args), r.returncode, r.stderr.strip()))
    return r.stdout


def changed_paths(base, head, repo=ROOT):
    """The paths changed from the merge base of base and head to head."""
    for rev in (base, head):
        _git(repo, "rev-parse", "--verify", "-q", rev + "^{commit}")
    mb = _git(repo, "merge-base", base, head).strip()
    if not mb:
        raise Usage("no merge base of %s and %s" % (base, head))
    out = _git(repo, "diff", "--name-only", "--no-renames", "-z", mb, head)
    return mb, [p for p in out.split("\0") if p]


# ---------------------------------------------------------------------------------------------------------------------
# compare: the built values against dev.json

def _text(v):
    s = json.dumps(v, sort_keys=True, allow_nan=False)
    return s if len(s) <= CUT else "%s... (%d chars)" % (s[:CUT], len(s))


def _absent(e, field):
    return "<none>" if field not in e else _text(e[field])


def differences(built, dev):
    """Lines naming each difference of the compared keys (schema.COMPARED_KEYS) of two snapshots; [] when equal."""
    out = []
    bp, dp = built.get("packages", {}), dev.get("packages", {})
    for p in sorted(set(bp) | set(dp)):
        if p not in dp:
            out.append("package %s: only in the build" % p)
            continue
        if p not in bp:
            out.append("package %s: only in dev.json" % p)
            continue
        br, dr = set(bp[p].get("routines", [])), set(dp[p].get("routines", []))
        out += ["routine %s.%s: added in the build (not in dev.json)" % (p, r) for r in sorted(br - dr)]
        out += ["routine %s.%s: missing from the build (in dev.json)" % (p, r) for r in sorted(dr - br)]
        other = sorted(set(bp[p]) ^ set(dp[p]) | {k for k in set(bp[p]) & set(dp[p])
                                                    if k != "routines" and bp[p][k] != dp[p][k]})
        out += ["package %s %s: built %s, dev.json %s" % (p, k, _absent(bp[p], k), _absent(dp[p], k)) for k in other]
    bv, dv = built.get("variables", {}), dev.get("variables", {})
    for n in sorted(set(bv) | set(dv)):
        if n not in dv:
            out.append("%s: only in the build (built %s)" % (n, _text(bv[n].get("value", bv[n].get("unreadable")))))
            continue
        if n not in bv:
            out.append("%s: only in dev.json (dev.json %s)" % (n, _text(dv[n].get("value", dv[n].get("unreadable")))))
            continue
        b, d = bv[n], dv[n]
        fields = [f for f in FIELDS if (f in b) != (f in d) or (f in b and b[f] != d[f])]
        fields += sorted(k for k in set(b) | set(d) if k not in FIELDS and b.get(k) != d.get(k))
        out += ["%s %s: built %s, dev.json %s" % (n, f, _absent(b, f), _absent(d, f)) for f in fields]
    return out


def _sameness(built, dev, schema):
    """differences() over exactly the keys the schema compares (a key outside them is never compared)."""
    keys = tuple(schema.COMPARED_KEYS)
    if keys != ("packages", "variables"):
        raise Usage("schema.COMPARED_KEYS is %r; this check compares packages and variables" % (keys,))
    return differences(built, dev)


FIX = ("dev.json must equal the build's values. A default changed on purpose: regenerate dev.json (python "
       "src/uedge/compat/snapshot.py --out src/uedge/compat/data/snapshots/dev.json --entries-from "
       "src/uedge/compat/data/snapshots/dev.json, .claude/context/python-layer.md) and add the change-log entry "
       "(.claude/context/testing.md, Version-compatibility declarations and change-log entries). Otherwise undo the "
       "change that moved it.")


def compare(dev_path=None, built_path=None, python=None, summary=None, stream=sys.stdout):
    schema = _load("schema")
    dev_path = dev_path or schema.data_path("snapshots", "dev.json")
    dev = schema.load(dev_path)
    problems = schema.snapshot_problems(dev, dev="tag" not in dev)
    if built_path:
        built, what = schema.load(built_path), built_path
    else:
        try:
            built = _load("snapshot").take(python=python)
        except Exception as e:  # noqa: BLE001 - the child's failure is a usage error, not a difference
            raise Usage("the dump failed: %s" % e)
        what = "the installed build (%s)" % (python or sys.executable)
    lines = ["invalid %s: %s" % (dev_path, p) for p in problems] + _sameness(built, dev, schema)
    c = built.get("counts", {})
    head = "compat build check: %s against %s (%s tracked, %s unreadable)" % (what, dev_path, c.get("tracked"),
                                                                             c.get("unreadable"))
    print(head, file=stream)
    for ln in lines:
        print("  " + ln, file=stream)
    verdict = ("FAIL: %d difference(s)" % len(lines)) if lines else "dev.json equals this build"
    print(verdict, file=stream)
    if lines:
        print(FIX, file=stream)
    if summary:
        with open(summary, "a") as f:
            f.write("### compat build check\n\n%s\n\n**%s**\n\n" % (head, verdict))
            if lines:
                f.write("```\n%s\n```\n\n%s\n" % ("\n".join(lines[:500]), FIX))
                if len(lines) > 500:
                    f.write("\n(%d more lines in the job log)\n" % (len(lines) - 500))
    return 1 if lines else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ch = sub.add_parser("changed", help="decide whether the pull request needs the build")
    ch.add_argument("--base", required=True)
    ch.add_argument("--head", required=True)
    ch.add_argument("--repo", default=ROOT)
    ch.add_argument("--github-output", help="append build=true|false to this file")
    co = sub.add_parser("compare", help="compare the built values with dev.json")
    co.add_argument("--dev", help="the snapshot to compare with (default: this tree's dev.json)")
    co.add_argument("--built", help="a snapshot already dumped (default: dump the installed build)")
    co.add_argument("--python", help="interpreter of the build to dump (default: this one)")
    co.add_argument("--summary", help="append a Markdown summary to this file")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "changed":
            mb, paths = changed_paths(a.base, a.head, a.repo)
            build = needs_build(paths)
            other = [p for p in paths if not PROCESS.match(p)]
            print("%d path(s) changed from the merge base %s to %s" % (len(paths), mb[:12], a.head))
            for p in paths:
                print("  %s%s" % (p, "" if PROCESS.match(p) else "  (not AI-layer)"))
            if build:
                print("build: yes (%d path(s) outside the AI layer, first %s)" % (len(other), other[0]))
            else:
                print("build: no (%s)" % ("no path changed" if not paths else "AI-layer paths only"))
            if a.github_output:
                with open(a.github_output, "a") as f:
                    f.write("build=%s\n" % ("true" if build else "false"))
            return 0
        return compare(a.dev, a.built, a.python, a.summary)
    except Usage as e:
        print("error: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
