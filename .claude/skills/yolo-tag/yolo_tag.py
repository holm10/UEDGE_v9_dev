#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""
Helper of the `yolo-tag` skill: the step list of a tag (with which of the YOLO tools exist), and the checks that are
mechanical. It never builds, tags or pushes: the session runs the steps it prints, one by one.

  plan <tag> [--prev TAG]   the numbered steps with their exact commands; tools/yolo/ checks that do not exist yet
                            are listed as skipped ("as far as they exist", T462). `--dry-run` is the same: it is the
                            whole of `yolo-tag --dry-run`
  datacheck                 the epic's Success-criteria data check: `git diff --name-only c0e92311 yolo/main -- rates/
                            '*.dat' '*.h5' '*.hdf5' '*gridue*' '*.pdb'`; every file listed must be named in a
                            findings/*.md line that also says "synthetic" or "owner-approved" (exit 1 otherwise)
  preflight <tag>           yolo/main has no .github/, the tag does not exist yet, the worktree is clean, HEAD is
                            yolo/main, and every commit since the base has a Yolo-Ticket trailer
Options: --tracker-dir.
"""
import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path

WORKTREE = Path(__file__).resolve().parents[3]
BASE = "c0e92311"
YOLO = "docs/T455-create-a-yolo-branch/yolo"
DATA_SPEC = ["rates/", "*.dat", "*.h5", "*.hdf5", "*gridue*", "*.pdb"]
TOOLS = [
    ("F5 convergence comparison", "reconverge.py",
     "python tools/yolo/reconverge.py compare --case <case> --a <prev venv>/bin/python --b .venv/bin/python "
     "--state <prev tag's prepared state.h5> --out ../uedge-wt/data/T455/<tag>/compare-<case> "
     "--label-a <prev tag> --label-b <tag>   (cases: python tools/yolo/cases.py; owner case when ready, else the "
     "stand-in; prepare the state in the previous tag's venv with `reconverge.py prepare` if it is not there)"),
    ("F6 balance report", "balance.py",
     "python tools/yolo/balance.py --help   (run it on the four named cases, outputs under ../uedge-wt/data/T455/<tag>/)"),
    ("F7 Jacobian-RHS check", "jaccheck.py",
     "python tools/yolo/jaccheck.py --help   (serial and OpenMP venvs, same state)"),
    ("F8 instability scan", "stability.py",
     "python tools/yolo/stability.py --help"),
]


def run(cmd, cwd=WORKTREE):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def tracker_dir(a):
    if a.tracker_dir:
        return Path(a.tracker_dir).resolve()
    repo = tomllib.loads((WORKTREE / ".claude" / "tracker.toml").read_text())["tracker"]["repo"]
    return WORKTREE.parent.parent / repo


def prev_tag():
    tags = run(["git", "tag", "-l", "yolo/v*", "--sort=-creatordate", "--merged", "yolo/main"]).stdout.split()
    return tags[0] if tags else "yolo/v0.0-base"


def cmd_plan(a):
    tag = a.tag
    if not re.fullmatch(r"yolo/v\d+\.\d+-[a-z0-9-]+", tag):
        sys.exit("yolo_tag: a tag is yolo/v<X.Y>-<name> (tags.md, Planned)")
    prev = a.prev or prev_tag()
    steps = [
        ("Preflight", f"uv run .claude/skills/yolo-tag/yolo_tag.py preflight {tag}"),
        ("Ports since the last tag (F3)", "git fetch origin v9-develop; git log --first-parent --oneline "
         "<last ported merge>..origin/v9-develop  -> each new PR: yolo-port, or `skip` with a reason (status.md Ports)"),
        ("Serial build + smoke test", ".claude/skills/yolo-setup/build.sh serial"),
        ("OpenMP build + smoke test", ".claude/skills/yolo-setup/build.sh omp"),
    ]
    skipped = []
    for name, f, cmd in TOOLS:
        if (WORKTREE / "tools" / "yolo" / f).exists():
            steps.append((name, cmd.replace("<tag>", tag.split("/", 1)[1]).replace("<prev tag>", prev)))
        else:
            skipped.append(f"{name}: tools/yolo/{f} does not exist yet (skipped; say so in the tags.md entry)")
    steps += [
        ("Drift check", "uv run .claude/hooks/check_context_refs.py   (must be clean; fix refs in a tag-prep commit)"),
        ("Data check (Success criteria)", "uv run .claude/skills/yolo-tag/yolo_tag.py datacheck"),
        ("tags.md entry", f"write the entry (format: tags.md) to .claude/work/{tag.replace('/', '-')}/tags-entry.md; "
         f"uv run .claude/skills/yolo-record/yolo_record.py tag --file <that file>   (prints the tag message)"),
        ("Annotated tag", f"git tag -a {tag} -m \"<the tag message>\" yolo/main"),
        ("Push", f"git push origin yolo/main; git push origin {tag}   (holm10 fork; never a force-push)"),
        ("No workflow ran", "gh run list -R holm10/UEDGE_v9_dev --limit 1000 --json headBranch --jq "
         "'[.[]|select(.headBranch|startswith(\"yolo\"))]|length'   (must print 0)"),
        ("Milestone comment (F12)", f"write the comment (tag, commit, the comparison's one-line result) and "
         f"uv run .claude/skills/yolo-record/yolo_record.py comment T455 --file <it>"),
        ("Ledger", "one `tag-prep` row per tag-prep commit, if any: yolo_record.py ledger commits --row ..."),
    ]
    print(f"yolo-tag {tag} (previous: {prev}); run in the YOLO worktree {WORKTREE}")
    for i, (name, cmd) in enumerate(steps, 1):
        print(f"{i:2d}. {name}\n      {cmd}")
    for s in skipped:
        print(f"  - {s}")
    print("Nothing was run (plan / --dry-run).")


def cmd_datacheck(a):
    r = run(["git", "diff", "--name-only", BASE, "yolo/main", "--", *DATA_SPEC])
    if r.returncode:
        sys.exit(f"yolo_tag: git diff failed: {r.stderr.strip()}")
    files = [f for f in r.stdout.split("\n") if f]
    print(f"$ git diff --name-only {BASE} yolo/main -- {' '.join(DATA_SPEC)}")
    if not files:
        print("(empty) data check: ok")
        return
    findings = list((tracker_dir(a) / YOLO / "findings").glob("T*.md"))
    lines = [l for f in findings for l in f.read_text().split("\n") if re.search(r"synthetic|owner-approved", l, re.I)]
    bad = []
    for f in files:
        ok = any(f in l or Path(f).name in l for l in lines)
        print(f"  {f}: {'named as synthetic/owner-approved in the findings' if ok else 'NOT named in any finding'}")
        if not ok:
            bad.append(f)
    if bad:
        print(f"data check: FAILED ({len(bad)} file(s) not named in the findings)")
        sys.exit(1)
    print("data check: ok")


def cmd_preflight(a):
    bad = []
    if run(["git", "ls-tree", "yolo/main", ".github"]).stdout.strip():
        bad.append("yolo/main has .github/: a push would start workflows")
    if run(["git", "rev-parse", "-q", "--verify", f"refs/tags/{a.tag}"]).returncode == 0:
        bad.append(f"{a.tag} exists already (never reuse a tag)")
    if run(["git", "ls-remote", "--tags", "origin", a.tag]).stdout.strip():
        bad.append(f"{a.tag} exists on origin already")
    if run(["git", "branch", "--show-current"]).stdout.strip() != "yolo/main":
        bad.append("HEAD is not yolo/main")
    if run(["git", "status", "--porcelain", "--untracked-files=no"]).stdout.strip():
        bad.append("the worktree has uncommitted changes to tracked files")
    if run(["git", "merge-base", "--is-ancestor", BASE, "yolo/main"]).returncode:
        bad.append(f"yolo/main does not descend from {BASE}")
    log = run(["git", "log", f"{BASE}..yolo/main", "--format=%h %(trailers:key=Yolo-Ticket,valueonly,separator=;)"])
    empty = [l.split()[0] for l in log.stdout.split("\n") if l.strip() and len(l.split()) == 1]
    if empty:
        bad.append("commits without a Yolo-Ticket trailer: " + ", ".join(empty))
    n = len([l for l in log.stdout.split("\n") if l.strip()])
    print(f"yolo/main: {n} commit(s) since {BASE}")
    if bad:
        print("preflight: FAILED\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("preflight: ok")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tracker-dir")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("plan")
    s.add_argument("tag")
    s.add_argument("--prev")
    s.add_argument("--dry-run", action="store_true", help="the same as plan (nothing is ever run)")
    sub.add_parser("datacheck")
    s = sub.add_parser("preflight")
    s.add_argument("tag")
    a = p.parse_args()
    {"plan": cmd_plan, "datacheck": cmd_datacheck, "preflight": cmd_preflight}[a.cmd](a)


if __name__ == "__main__":
    main()
