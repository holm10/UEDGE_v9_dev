#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
Drift check: are the AI layer's code references still true?

CLAUDE.md, .claude/context/*.md, .claude/agents/*.md and .claude/skills/*/SKILL.md cite code as
`path:line`, `path:a-b` or `path:a,b,c`, and name files as `path/to/file.ext`. Tickets move that code. This
script finds the references that a change has made wrong, so the fix ships on the same ticket
(`.claude/context/branching.md`, trailer `AI-layer: code-facts`).

How it knows: `.claude/context/refs.lock.json` stores, for every cited `file:line`, the text of that line
when someone last checked the reference by hand. A reference is

  OK       the cited line still has the locked text;
  MOVED    the locked text now sits on exactly one other line, or, for a number whose text is not unique (a
           range end like `],`), on the line the nearest such number of the same reference moved it to, or else
           on the line the nearest anchor in the same file moved it to: an anchor is a cited number, of any
           reference, whose locked text is on exactly one line of the file now (in place: shift 0), nearest by its
           old line; anchors at the same distance that disagree move nothing (T392). `--fix` rewrites the number
           in the doc and moves its lock entry. The second and third kinds are heuristics, marked `(with line k)`
           and `(by shift d of line k: check it)`: check them in the doc diff. `--fix` holds back a move onto a
           line that another reference cites as STALE or NEW, so no lock entry is overwritten. A range end whose
           text is not unique and still sits on its old line moves with its start when its text is on the shifted
           line (AIUE-243);
  STALE    the locked text is gone, or a range's start moved and its non-unique end text is still in place but not
           on the shifted line (then the start is not moved either). The claim must be re-checked by a person or
           agent, then `--update`;
  BROKEN   the file is missing, or the line is past the end of the file;
  NEW      the reference isn't in the lock yet. Check it, then `--update`;
  MISSING  a backticked repo path (no line number) that doesn't exist.

A reference followed by `at <sha>` (7-40 hex digits, backticks allowed: `path:12` at 1a2b3c4d) states what a past
commit held. It is skipped: not checked, locked, moved or listed by --changed, and a note counts the skipped ones
(T392: a hand move by the known shift made such a statement false).

A cited path exists only if git tracks it (it is in the index: committed or `git add`ed), as in CI's clean checkout:
a generated `.F` or another build product that git ignores, or a file never added, is BROKEN or MISSING with the
reason (T375). A directory counts when git tracks a file under it. Without git (not installed, not a repository, or
the script's root is not the repository's top level) the check falls back to the file system and says so on stderr.

Usage
  uv run .claude/hooks/check_context_refs.py                    # check everything (exit 1 on any problem)
  uv run .claude/hooks/check_context_refs.py --fix              # rewrite MOVED line numbers in the docs
  uv run .claude/hooks/check_context_refs.py --update           # accept current text for all refs (after review)
  uv run .claude/hooks/check_context_refs.py --changed origin/v9-develop
        # also list which AI-layer docs cite files changed since that base (working tree included)

Exit 0 = clean, 1 = problems, 2 = could not run.
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / ".claude/context/refs.lock.json"
DOC_GLOBS = ["CLAUDE.md", ".claude/context/*.md", ".claude/agents/*.md", ".claude/skills/*/SKILL.md"]

EXT = r"(?:m|v|F|F90|f|py|c|h|yml|yaml|toml|json|md|pack|cfg|txt)"
PATH = rf"(?:[A-Za-z0-9_.-]+/)*(?:[A-Za-z0-9_.-]+\.{EXT}|Makefile\.[A-Za-z]+)"
# `path:12`, `path:12-30`, `path:12,14,20` (inside or outside backticks)
REF = re.compile(rf"(?<![A-Za-z0-9_./-])(?P<path>{PATH}):(?P<nums>\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*)")
# what follows a reference that pins a past commit: `path:12 at 1a2b3c4d`, `path:12` at `1a2b3c4d` (T392)
PINNED = re.compile(r"`?\s+at\s+`?[0-9a-f]{7,40}(?![0-9A-Za-z_])")
# a bare `:12` reference (ambiguous: which file?)
BARE = re.compile(r"`:(\d+)")
# backticked path without line number
TICKPATH = re.compile(rf"`(?P<path>{PATH})`")
# paths that legitimately live outside this checkout or are created later (.claude/work/ and the legacy
# working-document paths are local and untracked: .claude/context/branching.md)
EXTERNAL = ("../", "./", "~", "docs/", ".claude/work/", ".claude/plans/", ".claude/execution-reports/",
            ".claude/system-reviews/", ".claude/code-reviews/", "logs/", "build/", "upstream/")


def docs():
    out = []
    for g in DOC_GLOBS:
        out += sorted(glob.glob(str(ROOT / g)))
    return [Path(p) for p in out]


_tracked = []  # [(files, directories)] in git's index, or [None] when git can't tell (filled on first use)


def tracked():
    """git's index as (files, directories), or None without git (not installed, not a repository, or ROOT is not
    the repository's top level). The index, not HEAD: a new file that is `git add`ed counts before its commit."""
    if not _tracked:
        try:
            top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=ROOT, capture_output=True, text=True,
                                 check=True).stdout.strip()
            if Path(top).resolve() != ROOT:
                raise ValueError(top)
            out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True,
                                 check=True).stdout
        except (OSError, subprocess.CalledProcessError, ValueError):
            print("note: git unavailable: ignored and untracked files are not detected", file=sys.stderr)
            _tracked.append(None)
        else:
            files = set(filter(None, out.split("\0")))
            dirs = {str(d) for f in files for d in Path(f).parents if str(d) != "."}
            _tracked.append((files, dirs))
    return _tracked[0]


def present(path: str, file_only=False):
    """A cited path is present when it exists here and, with git, is in the index: CI's clean checkout has only
    those (T375: the generated, gitignored `bbb/oderhs.F` passed in a built worktree and failed in CI)."""
    p = ROOT / path
    if not (p.is_file() if file_only else p.exists()):
        return False
    t = tracked()
    return t is None or path in t[0] or (not file_only and path in t[1])


def why_absent(path: str, default: str) -> str:
    """The reason for a problem line: an existing path that git ignores or does not track, else `default`."""
    if tracked() is None or not (ROOT / path).exists():
        return default
    ignored = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT, capture_output=True).returncode == 0
    return ("ignored by git (a build product? CI's clean checkout has no such file)" if ignored
            else "not tracked by git (git add it, or cite another file)")


def resolve(path: str):
    """Return a repo-relative path for a cited path, or None if it cannot be found."""
    if present(path, file_only=True):
        return path
    if "/" not in path:  # bare file name: accept a unique match
        t = tracked()
        if t is None:
            hits = [str(p.relative_to(ROOT)) for p in ROOT.glob(f"**/{path}")
                    if ".git" not in p.parts and "build" not in p.parts]
        else:
            hits = [f for f in t[0] if f.rsplit("/", 1)[-1] == path and (ROOT / f).is_file()]
        if len(hits) == 1:
            return hits[0]
    return None


def numbers(spec: str):
    """'12-30,40' -> [(12, 30), (40, 40)]."""
    out = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.append((int(a), int(b or a)))
    return out


_cache, _counts = {}, {}
_pinned = []  # doc:line of each reference the last scan skipped because it pins a past commit
_by_shift = set()  # (doc, line, offset, old) of each move by a nearby anchor's shift in the last check


def lines_of(path):
    if path not in _cache:
        _cache[path] = (ROOT / path).read_text(errors="replace").splitlines()
    return _cache[path]


def norm(text: str) -> str:
    return " ".join(text.split())


def counts_of(path):
    """How many lines of the file hold each normalised text."""
    if path not in _counts:
        c = {}
        for t in lines_of(path):
            c[norm(t)] = c.get(norm(t), 0) + 1
        _counts[path] = c
    return _counts[path]


def scan():
    """Yield (doc, lineno, match, resolved_path) for every line reference, except those that pin a past commit."""
    _pinned.clear()
    for doc in docs():
        rel = str(doc.relative_to(ROOT))
        for i, line in enumerate(doc.read_text().splitlines(), 1):
            for m in REF.finditer(line):
                if PINNED.match(line, m.end()):
                    _pinned.append(f"{rel}:{i}")
                    continue
                yield rel, i, m, resolve(m.group("path"))


def nearest_shift(anchors, n):
    """(line, shift) of the anchor nearest to old line n, or None without anchors or when the nearest disagree."""
    if not anchors:
        return None
    dist = min(abs(k - n) for k, _d in anchors)
    near = sorted((k, d) for k, d in anchors if abs(k - n) == dist)
    return near[0] if len({d for _k, d in near}) == 1 else None


def check(lock, changed=None):
    problems, moved, seen, unsettled = [], [], set(), set()
    _by_shift.clear()
    refs = []  # (doc, line, match, path, file lines, found) of every reference to a file that exists
    for doc, i, m, path in scan():
        if path is None:
            if not m.group("path").startswith(EXTERNAL):
                problems.append(("BROKEN", f"{doc}:{i}", m.group(0), why_absent(m.group("path"), "file not found")))
            continue
        lines = lines_of(path)
        found = []  # (n, locked text, lines now holding it) for every number of this reference
        for a, b in numbers(m.group("nums")):
            for n in {a, b}:
                seen.add(f"{path}:{n}")
                want = lock.get(f"{path}:{n}")
                gone = n <= len(lines) and want is not None and want != norm(lines[n - 1])
                found.append((n, want, [k for k, t in enumerate(lines, 1) if norm(t) == want] if gone else []))
        refs.append((doc, i, m, path, lines, found))
    # anchors per file: cited numbers whose locked text is on exactly one line of the file now, with their shift
    anchors = {}
    for _doc, _i, _m, path, lines, found in refs:
        for n, want, hits in found:
            if want is None or n > len(lines) or counts_of(path).get(want, 0) != 1:
                continue
            anchors.setdefault(path, set()).add((n, 0 if want == norm(lines[n - 1]) else hits[0] - n))
    for doc, i, m, path, lines, found in refs:
        where = f"{doc}:{i}"
        cited = m.group(0)
        # numbers whose text sits on exactly one other line; a number whose text is not unique (a range end
        # like `],`) moves by the shift of the nearest of these, if its text is on the shifted line, else by the
        # shift of the nearest anchor in the file (T392)
        shifts = [(n, hits[0] - n) for n, _want, hits in found if len(hits) == 1]
        for n, want, hits in found:
            if n > len(lines):
                problems.append(("BROKEN", where, cited, f"{path} has only {len(lines)} lines"))
                continue
            have = norm(lines[n - 1])
            if want is None:
                unsettled.add(f"{path}:{n}")
                problems.append(("NEW", where, cited, f"line {n}: {have[:70]!r}"))
            elif want != have:
                if len(hits) == 1:
                    moved.append((doc, i, m.start(), path, n, hits[0]))
                    problems.append(("MOVED", where, cited, f"line {n} -> {hits[0]}"))
                    continue
                for k, d in sorted(shifts, key=lambda s: abs(s[0] - n)):
                    if 0 < n + d <= len(lines) and norm(lines[n + d - 1]) == want:
                        moved.append((doc, i, m.start(), path, n, n + d))
                        problems.append(("MOVED", where, cited, f"line {n} -> {n + d} (with line {k})"))
                        break
                else:
                    near = nearest_shift(anchors.get(path), n)
                    if near and 0 < n + near[1] <= len(lines) and norm(lines[n + near[1] - 1]) == want:
                        k, d = near
                        moved.append((doc, i, m.start(), path, n, n + d))
                        _by_shift.add((doc, i, m.start(), n))
                        problems.append(("MOVED", where, cited,
                                         f"line {n} -> {n + d} (by shift {d:+d} of line {k}: check it)"))
                        continue
                    unsettled.add(f"{path}:{n}")
                    problems.append(("STALE", where, cited, f"line {n} was {want[:60]!r}, now {have[:60]!r}"))
        # a range end whose text is not unique can still sit on its old line by chance after its start moved (an
        # `endif` shifted onto it, AIUE-243): it moves by the start's shift if its text is there, else the whole
        # reference is held for a hand fix (the start's move too: once it is fixed, the end would look OK again).
        # The start's move is any of this reference's moves above
        shift_of = {old: new - old for d_, i_, s_, _p, old, new in moved if (d_, i_, s_) == (doc, i, m.start())}
        for a, b in numbers(m.group("nums")):
            d = shift_of.get(a)
            want = lock.get(f"{path}:{b}")
            if a == b or d is None or want is None or b > len(lines) or want != norm(lines[b - 1]):
                continue  # not a range, start not moved, or the end is NEW, BROKEN or handled above
            if sum(1 for t in lines if norm(t) == want) < 2:
                continue  # a unique end text in place is trusted (the range grew or shrank inside)
            if 0 < b + d <= len(lines) and norm(lines[b + d - 1]) == want:
                moved.append((doc, i, m.start(), path, b, b + d))
                problems.append(("MOVED", where, cited, f"line {b} -> {b + d} (with line {a})"))
            else:
                moved[:] = [mv for mv in moved if mv[:3] != (doc, i, m.start())]
                unsettled.add(f"{path}:{b}")
                problems.append(("STALE", where, cited, f"line {a} moved by {d:+d}, but end line {b}'s text "
                                 f"{want[:40]!r} is not on line {b + d} and also elsewhere: set the range by hand "
                                 f"(--fix moves neither end)"))
    for doc in docs():
        rel = str(doc.relative_to(ROOT))
        for i, line in enumerate(doc.read_text().splitlines(), 1):
            for m in BARE.finditer(line):
                problems.append(("BROKEN", f"{rel}:{i}", m.group(0) + "`", "bare line number; write path:line"))
            for m in TICKPATH.finditer(line):
                p = m.group("path")
                if "/" in p and not p.startswith(EXTERNAL) and "<" not in p and "*" not in p \
                        and not present(p):
                    problems.append(("MISSING", f"{rel}:{i}", p, why_absent(p, "path does not exist")))
    return problems, moved, seen, unsettled


def fix(moved):
    """Rewrite moved line numbers in the docs (only in the reference that reported the move)."""
    by_line = {}
    for doc, i, start, _path, old, new in moved:
        by_line.setdefault((doc, i), []).append((start, old, new))
    for (doc, i), items in by_line.items():
        p = ROOT / doc
        text = p.read_text().splitlines(keepends=True)
        line = text[i - 1]

        def repl(m):
            mp = {o: n for (s, o, n) in items if s == m.start()}  # offsets in the line as scanned
            parts = []
            for part in m.group("nums").split(","):
                a, sep, b = part.partition("-")
                a2 = str(mp.get(int(a), int(a)))
                b2 = str(mp.get(int(b), int(b))) if b else ""
                parts.append(a2 + (sep + b2 if b else ""))
            return f"{m.group('path')}:{','.join(parts)}"

        text[i - 1] = REF.sub(repl, line)
        p.write_text("".join(text))


def git(args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def changed_files(base):
    files = set(git(["diff", "--name-only", base]).split())
    files |= set(git(["ls-files", "--others", "--exclude-standard"]).split())
    return files


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fix", action="store_true", help="rewrite MOVED line numbers in the docs")
    ap.add_argument("--update", action="store_true", help="lock the current text of every reference")
    ap.add_argument("--changed", metavar="BASE", help="list AI-layer docs citing files changed since BASE")
    a = ap.parse_args()
    try:
        lock = json.loads(LOCK.read_text()) if LOCK.exists() else {}
    except (OSError, ValueError) as e:
        print(f"cannot read {LOCK}: {e}", file=sys.stderr)
        return 2

    if a.update:
        new = {}
        for doc, i, m, path in scan():
            if path is None:
                continue
            lines = lines_of(path)
            for x, y in numbers(m.group("nums")):
                for n in {x, y}:
                    if n <= len(lines):
                        new[f"{path}:{n}"] = norm(lines[n - 1])
        LOCK.write_text(json.dumps(dict(sorted(new.items())), indent=1) + "\n")
        print(f"locked {len(new)} references in {LOCK.relative_to(ROOT)}")
        return 0

    problems, moved, seen, unsettled = check(lock)
    if a.fix and moved:
        # a move onto a line another reference cites as STALE or NEW would overwrite that lock entry: hold it back,
        # and its own old key stays cited, so repeat along chains. A held move holds every move of its reference: a
        # range whose start moved while its end is held would be left wrong (`15-20` for `15-25`), and once the other
        # reference is settled the drift check would pass on it (AIUE-243)
        held, n_held = set(unsettled), 0
        while True:
            keep = [mv for mv in moved if f"{mv[3]}:{mv[5]}" not in held]
            refs = {mv[:3] for mv in moved if mv not in keep}
            keep = [mv for mv in keep if mv[:3] not in refs]
            if len(keep) == len(moved):
                break
            held |= {f"{mv[3]}:{mv[4]}" for mv in moved if mv not in keep}
            n_held += len(moved) - len(keep)
            moved = keep
        if n_held:
            print(f"held back {n_held} move(s) onto lines another reference cites as STALE or NEW: "
                  f"re-check those, then --fix again")
    if a.fix and moved:
        fix(moved)
        snap = dict(lock)  # in a chain (a -> b, b -> c), b's entry is overwritten before it is copied
        for _doc, _i, _s, path, old, new in moved:  # the locked text travels with the line
            lock[f"{path}:{new}"] = snap[f"{path}:{old}"]
        _cache.clear()
        _counts.clear()
        n_shift = sum(1 for mv in moved if (mv[0], mv[1], mv[2], mv[4]) in _by_shift)
        print(f"fixed {len(moved)} moved line number(s) in the docs and the lock"
              + (f"; {n_shift} by a nearby reference's shift: check them in the doc diff" if n_shift else ""))
        olds = {f"{path}:{old}" for _doc, _i, _s, path, old, _new in moved}
        problems, moved, seen, unsettled = check(lock)
        for key in olds - seen:  # moved-from entries that nothing cites any more
            del lock[key]
        LOCK.write_text(json.dumps(dict(sorted(lock.items())), indent=1) + "\n")

    if a.changed:
        try:
            files = changed_files(a.changed)
        except subprocess.CalledProcessError as e:
            print(e.stderr.strip(), file=sys.stderr)
            return 2
        cites = {}
        for doc, i, m, path in scan():
            if path in files:
                cites.setdefault(doc, set()).add(path)
        for doc in docs():
            rel = str(doc.relative_to(ROOT))
            for line in doc.read_text().splitlines():
                for m in TICKPATH.finditer(line):
                    if m.group("path") in files:
                        cites.setdefault(rel, set()).add(m.group("path"))
        if cites:
            print(f"AI-layer docs that cite files changed since {a.changed} (re-read them; update facts with "
                  f"the 'AI-layer: code-facts' trailer):")
            for doc in sorted(cites):
                print(f"  {doc}: " + ", ".join(sorted(cites[doc])))
        else:
            print(f"No AI-layer doc cites a file changed since {a.changed}.")

    for kind, where, cited, info in problems:
        print(f"{kind:8s} {where}  {cited}  ({info})")
    if _pinned:
        print(f"note: {len(_pinned)} reference(s) followed by 'at <sha>' pin a past commit and are not checked "
              f"(first: {_pinned[0]})")
    unused = sorted(set(lock) - seen)
    if unused:
        print(f"note: {len(unused)} lock entries are no longer cited (pruned on next --update)")
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
