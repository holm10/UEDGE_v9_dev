#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
Print the YOLO line's status and finding for a tracker ticket (tracker epic T455, F11b).

    uv run .claude/skills/prime/yolo_finding.py T<N> [--tracker <tracker checkout>] [--lines 12]

Looks up T<N> in `docs/T455-create-a-yolo-branch/yolo/status.md` of the tracker checkout (default: the sibling of
`uedge-wt/` named by `.claude/tracker.toml`, i.e. `<parent of the main checkout>/<repo>`). The file has several tables;
the columns are found by name in the nearest header row above the ticket's row (real header: `T | title | class | wave |
order | YOLO status | commit | guarded state when taken | findings | reason / note`; the epic's minimal layout
`T | title | YOLO status | commit | guarded state when taken | findings` works too; a missing column prints `-` or is
left out). A `todo` or `skip` row without `findings/T<N>.md` prints nothing (`--all` prints it). Only rows whose first cell is `T<N>` match (the Ports table's `#<PR>` rows never do). When the row exists,
prints the label, the status, the commit, the class, wave and reason/note and the first lines of `findings/T<N>.md`; when the file, the row or the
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


def split_row(line):
    return [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]


def is_sep(line):
    return bool(re.match(r"^\s*\|?\s*:?-{3,}", line)) and set(line.strip()) <= set("|-: ")


def row_for(status_md, key):
    """(header cells, row cells) of the first table row whose first cell is `key`; the header is the nearest table
    header row above it (a row followed by a `|---|` separator line); None when there is no row."""
    try:
        with open(status_md) as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    header = []
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            continue
        if i + 1 < len(lines) and is_sep(lines[i + 1]) and not is_sep(line):
            header = [h.lower() for h in split_row(line)]
            continue
        if is_sep(line):
            continue
        cells = split_row(line)
        if cells and cells[0].upper() == key.upper():
            return header, cells
    return None


def column(header, cells, *names):
    """The cell under the first header that starts with one of `names`; "" when the column or the cell is absent."""
    for n in names:
        for j, h in enumerate(header):
            if h.startswith(n):
                return cells[j] if j < len(cells) else ""
    return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("key", help="ticket key T<N> (t<N>, #<N> and a bare number are the same)")
    ap.add_argument("--tracker", help="the tracker checkout (default: derived from .claude/tracker.toml)")
    ap.add_argument("--lines", type=int, default=12, help="lines of the findings file to print")
    ap.add_argument("--all", action="store_true", help="print a `todo` or `skip` row without a findings file too")
    a = ap.parse_args()
    key = "T" + re.sub(r"^[Tt#]", "", a.key.strip())
    tracker = a.tracker or default_tracker()
    base = os.path.join(tracker, YOLO_DIR)
    found = row_for(os.path.join(base, "status.md"), key)
    if not found:
        return 0
    header, cells = found
    if not header:  # no header row above: the epic's minimal layout
        header = ["t", "title", "yolo status", "commit", "guarded state when taken", "findings"]
    title = column(header, cells, "title")
    status = column(header, cells, "yolo status", "status")
    commit = column(header, cells, "commit")
    guarded = column(header, cells, "guarded state")
    klass = column(header, cells, "class")
    wave = column(header, cells, "wave")
    reason = column(header, cells, "reason")
    findings = os.path.join(base, "findings", f"{key}.md")
    # A row the YOLO line has not worked on (`todo` or `skip`, no findings file) is no finding: print nothing, so a
    # guarded prime or plan sees the block only when there is YOLO work behind it (T459 follow-up, owner 2026-12-11).
    if not a.all and status.strip().lower() in ("", "todo", "skip") and not os.path.isfile(findings):
        return 0
    print(f"{LABEL}")
    print(f"  {key}: {title}")
    print(f"  YOLO status: {status or '-'}   commit: {commit or '-'}   guarded state when taken: {guarded or '-'}")
    if klass or wave:
        print(f"  class: {klass or '-'}   wave: {wave or '-'}")
    if reason:
        print(f"  reason / note: {reason}")
    try:
        with open(findings) as f:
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
