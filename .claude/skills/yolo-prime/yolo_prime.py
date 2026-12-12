#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""
Helper of the `yolo-prime` skill: reads the YOLO record in the tracker checkout (read-only) and says what to do next.

  next            (default) the row in progress, if any; else the next unblocked `todo` in work order:
                  the Ports table (T467), then the waves by their dependencies
                  (Ports -> W1 -> W2;  W1 -> W5 -> W6;  Ports -> W3 -> W4;  W4 + W6 -> W7), each wave in its `order`;
                  plus a one-line state per stage
  T<N> | #<PR>    that row, the head of findings/T<N>.md, and the guarded record (docs/*/T<N>-*/record.md) with its
                  `## Findings and decisions` head
Options: --tracker-dir, --no-fetch (skip the read-only `git fetch` that reports whether the checkout is behind).

Rows outside the Ports table and the seven wave sections (features of later phases, tooling, T455's own) are not
picked here: their YOLO tickets (T463-T466, T475 and later) are T455 sub-issues, taken in the breakdown's order.
"""
import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path

YOLO = "docs/T455-create-a-yolo-branch/yolo"
WORKTREE = Path(__file__).resolve().parents[3]
DEPS = {"Ports": [], "W1": ["Ports"], "W2": ["W1"], "W3": ["Ports"], "W4": ["W3"], "W5": ["W1"], "W6": ["W5"],
        "W7": ["W4", "W6"]}
ORDER = ["Ports", "W1", "W2", "W3", "W4", "W5", "W6", "W7"]
OPEN = ("todo", "in-progress")


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def split_row(line):
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.rstrip("\n"))[1:-1]]


def tracker_dir(a):
    if a.tracker_dir:
        return Path(a.tracker_dir).resolve()
    repo = tomllib.loads((WORKTREE / ".claude" / "tracker.toml").read_text())["tracker"]["repo"]
    return WORKTREE.parent.parent / repo


def parse(text):
    """{stage: [row dict]} for the Ports table and the wave sections; plus every issue row by key."""
    stages = {s: [] for s in ORDER}
    rows = {}
    stage = None
    for line in text.split("\n"):
        if line.startswith("## "):
            stage = "Ports" if line.startswith("## Ports") else None
        m = re.match(r"### Wave (\d) \((T\d+)\)", line)
        if m:
            stage = "W" + m.group(1)
        elif line.startswith("### "):
            stage = None
        if not line.startswith("| ") or line.startswith("| T |") or line.startswith("| PR |"):
            continue
        c = split_row(line)
        if line.startswith("| #"):
            key = c[0].split()[0]
            r = dict(key=key, title=f"merge {c[1]}; {c[2]}", status=c[4].strip("`"), commit=c[5], note=c[6],
                     order="", open_pr="(open)" in c[0], line=line)
        elif line.startswith("| T") and len(c) == 10:
            key = c[0]
            r = dict(key=key, title=c[1], cls=c[2], wave=c[3], order=c[4], status=c[5].strip("`"), commit=c[6],
                     findings=c[8], note=c[9], open_pr=False, line=line)
        else:
            continue
        rows[key] = r
        if stage:
            stages[stage].append(r)
    return stages, rows


def order_key(r):
    m = re.match(r"(\d+)(.*)", r["order"])
    return (int(m.group(1)), m.group(2)) if m else (0, r["order"])


def blocking(rows):
    """Rows that keep a stage open: `todo`/`in-progress`, except a Ports row of a PR still open on the guarded line."""
    return [r for r in rows if r["status"] in OPEN and not r["open_pr"]]


def cmd_next(td, stages, rows):
    busy = [r for r in rows.values() if r["status"] == "in-progress"]
    for r in busy:
        print(f"IN PROGRESS (one writer: finish or reset it first): {r['key']}  {r['title']}")
    done = {s: not blocking(stages[s]) for s in ORDER}
    print("\nStages (Ports = T467; W1-W7 = T468-T474):")
    nxt = None
    for s in ORDER:
        todo = sorted([r for r in stages[s] if r["status"] == "todo"], key=order_key)
        deps = [d for d in DEPS[s] if not done[d]]
        state = "done" if done[s] else (f"blocked by {', '.join(deps)}" if deps else "open")
        extra = f"; waiting on open guarded PRs: {', '.join(r['key'] for r in todo if r['open_pr'])}" \
            if any(r["open_pr"] for r in todo) else ""
        print(f"  {s:5s} {state:18s} todo {len(todo):2d} of {len(stages[s]):2d}{extra}")
        if nxt is None and not deps and not done[s]:
            cand = [r for r in todo if not r["open_pr"]]
            if cand:
                nxt = (s, cand[0])
    if busy:
        nxt = (None, busy[0])
    print()
    if nxt is None:
        print("No unblocked `todo` in the Ports table or the waves: Phase 1 is through; take the next T455 "
              "sub-issue in breakdown.md order (T475 and later).")
        return
    s, r = nxt
    label = "Resume" if r["status"] == "in-progress" else f"Next unblocked todo ({s})"
    print(f"{label}: {r['key']}  {r['title']}")
    if r.get("wave"):
        print(f"  class {r.get('cls')}, wave {r['wave']}, order {r['order']}")
    if r["note"] and r["note"] != "-":
        print(f"  note: {r['note']}")
    print(f"  take it with: yolo-port {r['key']}" if r["key"].startswith("#") else f"  take it with: yolo-fix {r['key']}")
    if not r["key"].startswith("#"):
        show_record(td, r["key"], head=12)
    if not (WORKTREE / ".git").exists() or run(["git", "tag", "-l", "yolo/v0.1-ailayer"], WORKTREE).stdout.strip() == "":
        print("\nNote: yolo/v0.1-ailayer is not tagged yet; the ports (T467) need T462 and T463 done "
              "(breakdown.md).")


def show_record(td, key, head=40):
    hits = sorted(td.glob(f"docs/*/{key}-*/record.md"))
    if not hits:
        print(f"  guarded record: none for {key}")
        return
    rec = hits[0]
    print(f"  guarded record: {rec.relative_to(td)}")
    text = rec.read_text()
    m = re.search(r"^## Findings and decisions\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if m and m.group(1).strip():
        lines = [l for l in m.group(1).strip().split("\n")]
        print("  ## Findings and decisions (head):")
        for l in lines[:head]:
            print("    " + l)
        if len(lines) > head:
            print(f"    ... ({len(lines) - head} more lines)")


def cmd_key(td, rows, key):
    r = rows.get(key)
    if not r:
        print(f"{key}: no row in status.md")
    else:
        print(r["line"])
    if key.startswith("T"):
        f = td / YOLO / "findings" / f"{key}.md"
        if f.exists():
            print(f"\nYOLO finding, not verified by the guarded suite ({f.relative_to(td)}):")
            for l in f.read_text().split("\n")[:20]:
                print("  " + l)
        else:
            print(f"\nNo findings/{key}.md yet.")
        show_record(td, key)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("key", nargs="?", default="next")
    p.add_argument("--tracker-dir")
    p.add_argument("--no-fetch", action="store_true")
    a = p.parse_args()
    td = tracker_dir(a)
    status = td / YOLO / "status.md"
    if not status.exists():
        sys.exit(f"yolo_prime: {status} not found (clone the tracker next to uedge-wt/, or pass --tracker-dir)")
    head = run(["git", "log", "-1", "--format=%h %cs %s"], td).stdout.strip()
    print(f"Tracker {td.name} at {head}")
    if not a.no_fetch and run(["git", "fetch", "-q"], td).returncode == 0:
        behind = run(["git", "rev-list", "--count", "HEAD..@{u}"], td).stdout.strip()
        if behind and behind != "0":
            print(f"  behind its remote by {behind} commit(s): `git pull --rebase` there before trusting this")
    stages, rows = parse(status.read_text())
    key = a.key
    if key == "next":
        cmd_next(td, stages, rows)
    else:
        if re.fullmatch(r"\d+", key):
            key = "T" + key
        cmd_key(td, rows, key)


if __name__ == "__main__":
    main()
