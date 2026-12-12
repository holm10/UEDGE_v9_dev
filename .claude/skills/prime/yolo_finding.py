#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
Print the YOLO line's status and finding for a tracker ticket (tracker epic T455, F11b).

    uv run .claude/skills/prime/yolo_finding.py T<N> [--tracker <tracker checkout>] [--lines 12]

Looks up T<N> in `docs/T455-create-a-yolo-branch/yolo/status.md` of the tracker checkout (default: the sibling of
`uedge-wt/` named by `.claude/tracker.toml`, i.e. `<parent of the main checkout>/<repo>`). The table has one row per
ticket: `T<N> | title | YOLO status | commit | guarded state when taken | findings`. When the row exists, prints the
label, the status, the commit and the first lines of `findings/T<N>.md` next to it; when the file, the row or the
checkout is absent, prints nothing. Always exits 0 (it feeds `prime` and `plan-feature`; it never blocks them).
A YOLO finding is an input for the plan, never evidence: the guarded suite has not verified it.
"""
import argparse
import os
import re
import subprocess
import sys

YOLO_DIR = os.path.join("docs", "T455-create-a-yolo-branch", "yolo")
LABEL = "YOLO finding, not verified by the guarded suite"


def default_tracker():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, "..", "..", ".."))  # this checkout (maybe a worktree)
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=root,
                                capture_output=True, text=True, check=True).stdout.strip()
        main = os.path.dirname(common)  # <main checkout>/.git
    except (OSError, subprocess.SubprocessError):
        main = root
    repo = "uedge-tracker"
    try:
        with open(os.path.join(root, ".claude", "tracker.toml")) as f:
            m = re.search(r'^\s*repo\s*=\s*"([^"]+)"', f.read(), re.M)
        repo = m.group(1) if m else repo
    except OSError:
        pass
    return os.path.join(os.path.dirname(main), repo)


def row_for(status_md, key):
    """The cells of the first table row whose first cell is `key`, or None."""
    try:
        with open(status_md) as f:
            for line in f:
                cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
                if cells and cells[0].upper() == key.upper():
                    return cells
    except OSError:
        pass
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("key", help="ticket key T<N> (t<N>, #<N> and a bare number are the same)")
    ap.add_argument("--tracker", help="the tracker checkout (default: derived from .claude/tracker.toml)")
    ap.add_argument("--lines", type=int, default=12, help="lines of the findings file to print")
    a = ap.parse_args()
    key = "T" + re.sub(r"^[Tt#]", "", a.key.strip())
    tracker = a.tracker or default_tracker()
    base = os.path.join(tracker, YOLO_DIR)
    cells = row_for(os.path.join(base, "status.md"), key)
    if not cells:
        return 0
    cells += [""] * (6 - len(cells))
    title, status, commit, guarded = cells[1:5]
    print(f"{LABEL}")
    print(f"  {key}: {title}")
    print(f"  YOLO status: {status}   commit: {commit or '-'}   guarded state when taken: {guarded or '-'}")
    try:
        with open(os.path.join(base, "findings", f"{key}.md")) as f:
            head = [ln.rstrip() for ln in f.read().splitlines()[:max(a.lines, 0)]]
        print(f"  findings/{key}.md (first {len(head)} lines):")
        for ln in head:
            print("    " + ln)
    except OSError:
        pass
    print("  Use as input to the plan (cite it, then check it); never as evidence.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
