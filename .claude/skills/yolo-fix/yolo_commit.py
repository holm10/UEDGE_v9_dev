#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""
Helper of `yolo-fix` and `yolo-port`: checks what is staged on `yolo/main` and drafts the one commit of a ticket (or a
ported PR) with the YOLO trailers. It never commits: the skill runs `git commit -F <draft>` itself after the check.

  check  [--allow PATH ...]        the branch is yolo/*; the staged files hold no rate table or case data
                                   (rates/, *.dat, *.h5, *.hdf5, *gridue*, *.pdb, unless --allow names them: synthetic
                                   or owner-approved, said in the findings), no generated .F of a .m, nothing under
                                   tests/ or .github/; it says whether a uedge-reviewer pass is due (pandf tree,
                                   Jacobian, ppp/, .v) and runs the drift check when CLAUDE.md or .claude/ is staged
  draft  --ticket T<N>|"none, <reason>" --checked converged|compiled|reasoned --subject TEXT
         [--body-file F] [--ported-from SHA] [--attribution LINE] [--out F]
                                   writes the message (default .claude/work/<ticket>/commit-msg.txt, gitignored) and
                                   prints it with the `git commit -F` line to run
Exit codes: 0 ok, 1 refused, 2 could not run.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

WORKTREE = Path(__file__).resolve().parents[3]
ATTRIBUTION = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
DATA = re.compile(r"(^rates/|\.dat$|\.h5$|\.hdf5$|gridue|\.pdb$)")
REVIEW = re.compile(r"(^bbb/pandf[^/]*\.m$|^bbb/oderhs\.m$|^bbb/odesetup\.m$|^ppp/|\.v$|^svr/)")


def run(cmd, check=True):
    r = subprocess.run(cmd, cwd=WORKTREE, capture_output=True, text=True)
    if check and r.returncode:
        print(f"yolo_commit: {' '.join(cmd[:3])} failed: {r.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    return r


def cmd_check(a):
    branch = run(["git", "branch", "--show-current"]).stdout.strip()
    bad = []
    if not branch.startswith("yolo/"):
        bad.append(f"branch '{branch}' is not yolo/*: YOLO commits go only on yolo/* branches")
    staged = [l for l in run(["git", "diff", "--cached", "--name-only"]).stdout.split("\n") if l]
    if not staged:
        bad.append("nothing is staged")
    allow = set(a.allow or [])
    for f in staged:
        if DATA.search(f) and f not in allow:
            bad.append(f"{f}: rate table or case data (allowed only with --allow, for a synthetic or owner-approved "
                       f"file named in the findings)")
        if f.endswith(".F") and (WORKTREE / (f[:-2] + ".m")).exists():
            bad.append(f"{f}: a generated .F (edit the .m)")
        if f.startswith(("tests/", ".github/")):
            bad.append(f"{f}: tests/ and .github/ are not on the YOLO line")
    print(f"branch {branch}; {len(staged)} staged file(s):")
    for f in staged:
        print("  " + f)
    review = [f for f in staged if REVIEW.search(f)]
    if review:
        print("uedge-reviewer pass (YOLO mode, one pass) due: the change touches " + ", ".join(review))
    if any(f == "CLAUDE.md" or f.startswith(".claude/") for f in staged):
        r = run(["uv", "run", ".claude/hooks/check_context_refs.py"], check=False)
        tail = (r.stdout + r.stderr).strip().split("\n")[-1:]
        print(f"drift check: exit {r.returncode} {' '.join(tail)}")
        if r.returncode:
            bad.append("the drift check is not clean (uv run .claude/hooks/check_context_refs.py)")
    if bad:
        print("REFUSED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("check: ok")


def cmd_draft(a):
    t = a.ticket.strip()
    if not (re.fullmatch(r"T\d+", t) or re.fullmatch(r"none, .+", t)):
        print("yolo_commit: --ticket is T<N> or 'none, <reason>'", file=sys.stderr)
        sys.exit(1)
    if a.ported_from and not re.fullmatch(r"[0-9a-f]{7,40}", a.ported_from):
        print("yolo_commit: --ported-from is a merge commit sha", file=sys.stderr)
        sys.exit(1)
    subject = a.subject.strip()
    if len(subject) > 100 or subject.endswith("."):
        print("yolo_commit: the subject is one imperative line, at most 100 characters, no final period",
              file=sys.stderr)
        sys.exit(1)
    body = Path(a.body_file).read_text().strip() if a.body_file else ""
    trailers = [f"Yolo-Ticket: {t}"]
    if a.ported_from:
        trailers.append(f"Ported-From: {a.ported_from}")
    trailers += [f"Checked: {a.checked}", a.attribution]
    msg = subject + "\n\n" + (body + "\n\n" if body else "") + "\n".join(trailers) + "\n"
    key = t if t.startswith("T") else "none"
    out = Path(a.out) if a.out else WORKTREE / ".claude" / "work" / key / "commit-msg.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(msg)
    # the trailers must parse as git trailers
    parsed = subprocess.run(["git", "interpret-trailers", "--parse"], input=msg, capture_output=True, text=True,
                            cwd=WORKTREE).stdout
    if "Yolo-Ticket:" not in parsed or "Checked:" not in parsed:
        print("yolo_commit: git does not read the trailers; check the body for a final paragraph that breaks them",
              file=sys.stderr)
        sys.exit(1)
    rel = out.relative_to(WORKTREE) if out.is_relative_to(WORKTREE) else out
    print("----- commit message -----")
    print(msg, end="")
    print("--------------------------")
    print(f"draft: {rel}\ncommit with: git commit -F {rel}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("check")
    s.add_argument("--allow", action="append")
    s = sub.add_parser("draft")
    s.add_argument("--ticket", required=True)
    s.add_argument("--checked", required=True, choices=["converged", "compiled", "reasoned"])
    s.add_argument("--subject", required=True)
    s.add_argument("--body-file")
    s.add_argument("--ported-from")
    s.add_argument("--attribution", default=ATTRIBUTION)
    s.add_argument("--out")
    a = p.parse_args()
    {"check": cmd_check, "draft": cmd_draft}[a.cmd](a)


if __name__ == "__main__":
    main()
