#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""
Helper of the `yolo-record` skill (SKILL.md next to this file): the YOLO line's writes to its record in the tracker,
`docs/T455-create-a-yolo-branch/yolo/` (status.md, findings/, lessons.md, choices.md, context/, ledger.md, tags.md),
and its F12 issue comments. It replaces the guarded `ticket-page` for the YOLO line and keeps its git rules: a clean
tracker checkout on its main branch, `git fetch` + `git rebase @{u}` before the write, one commit per write (message
starting `T455 yolo:`), then `git push`. Every written path must lie under `docs/T455-create-a-yolo-branch/`.

  status   T<N>|#<PR> <status> [--commit SHA] [--guarded TEXT|auto] [--note TEXT] [--findings-file F]
                                 a status.md row (issue row or Ports row); with --findings-file, findings/T<N>.md is
                                 written and linked in the same commit
  finding  T<N> --file F         findings/T<N>.md (created or replaced), linked from the row
  lesson   <text>                one line in lessons.md (`- <date> ` is prepended unless the text starts with `- `)
  choice   T<N> --file F         one entry in choices.md (the file starts `## T<N>: <question>`)
  context  <topic> --file F [--what TEXT] [--commit SHA]
                                 context/<topic>.md and its row in context/index.md
  ledger   commits|transfer|actions --row "| ... |"
                                 one row appended to a ledger.md table (column count checked)
  tag      --file F              one entry in tags.md under `## Tags`; prints the tag message (its first text line)
  comment  T<N> --file F         an F12 comment: on T455 or one of its own sub-issues a milestone comment (links to
                                 status.md and tags.md added when missing); on any other issue only a comment whose
                                 body starts `YOLO finding:` and whose findings/T<N>.md exists (link added when
                                 missing), at most 15 lines. Logged in ledger.md -> Issue actions in one commit.

Global options (before the command): --dry-run (print the edit as a diff, the commit message and the gh call; write,
commit, push and post nothing), --tracker-dir, --date.

Never: a Status, field, label, body or sub-issue change on any issue; a write outside docs/T455-create-a-yolo-branch/.
Exit codes: 0 ok (a failed push is reported; the commit stays and the next call pushes it); 1 refused (rule or
secret-like text); 2 could not run (dirty or wrong-branch checkout, rebase conflict, missing row or file).
"""
import argparse
import difflib
import fcntl
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from datetime import date
from pathlib import Path

EPIC = 455
EPIC_DIR = "docs/T455-create-a-yolo-branch"
YOLO = EPIC_DIR + "/yolo"
STATUSES = ("todo", "in-progress", "done", "partial", "failed", "skip", "ported")
WORKTREE = Path(__file__).resolve().parents[3]
SECRET_PATTERNS = [
    ("GitHub token", r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"),
    ("GitHub fine-grained token", r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    ("Anthropic key", r"\bsk-ant-[A-Za-z0-9_\-]{10,}"),
    ("AWS key id", r"\bAKIA[0-9A-Z]{16}\b"),
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
ISSUE_ACTIONS_HEAD = ("## Issue actions (F12)\n\nEvery issue action of the YOLO line (comments only, epic.md F12), "
                      "logged by `yolo-record`.\n\n| date | issue | kind | comment | note |\n|---|---|---|---|---|\n")


def die(msg, code=2):
    print("yolo_record: " + msg, file=sys.stderr)
    sys.exit(code)


def run(cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        die(f"{' '.join(cmd[:3])} failed: {r.stderr.strip()}")
    return r


def clean_text(text):
    hits = sorted({n for n, p in SECRET_PATTERNS if re.search(p, text)})
    if hits:
        die(f"refused: the text contains secret-like strings ({', '.join(hits)}); rewrite it", 1)
    return text.replace(str(Path.home()), "~")


def split_row(line):
    """Cells of a markdown table row (unescaped pipes only), stripped, without the outer empty cells."""
    cells = re.split(r"(?<!\\)\|", line.rstrip("\n"))
    return [c.strip() for c in cells[1:-1]]


def join_row(cells):
    return "| " + " | ".join(cells) + " |"


class Tracker:
    def __init__(self, a):
        cfg = tomllib.loads((WORKTREE / ".claude" / "tracker.toml").read_text())["tracker"]
        self.owner, self.repo = cfg["owner"], cfg["repo"]
        self.slug = f"{self.owner}/{self.repo}"
        # the tracker checkout sits next to uedge-wt/: <parent of uedge-wt>/<repo>
        self.dir = Path(a.tracker_dir).resolve() if a.tracker_dir else WORKTREE.parent.parent / self.repo
        if not (self.dir / EPIC_DIR).is_dir():
            die(f"no {EPIC_DIR} in the tracker checkout {self.dir} (clone {self.slug} there, or pass --tracker-dir)")
        self.dry = a.dry_run
        self.today = a.date or date.today().isoformat()
        self.pending = {}  # path -> new text
        self.lock = None

    def url(self, rel):
        return f"https://github.com/{self.slug}/blob/main/{rel}"

    def path(self, rel):
        p = (self.dir / rel).resolve()
        if not str(p).startswith(str((self.dir / EPIC_DIR).resolve()) + "/"):
            die(f"refused: {rel} is outside {EPIC_DIR}/", 1)
        return p

    def read(self, rel):
        if rel in self.pending:
            return self.pending[rel]
        p = self.path(rel)
        return p.read_text() if p.exists() else None

    def write(self, rel, text):
        self.path(rel)
        self.pending[rel] = text

    def prepare(self):
        """ticket-page's rules: clean checkout on the main branch, fetch, rebase onto the upstream (a dry run only
        reports the checks)."""
        dirty = run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=self.dir).stdout.strip()
        head = run(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=self.dir, check=False).stdout.strip()
        main = run(["git", "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD"], cwd=self.dir,
                   check=False).stdout.strip().removeprefix("origin/") or "main"
        problems = []
        if dirty:
            problems.append(f"the tracker checkout has uncommitted changes:\n{dirty}")
        if head != main:
            problems.append(f"the tracker checkout is on '{head or 'a detached HEAD'}', not '{main}'")
        if self.dry:
            for p in problems:
                print(f"[dry-run] would refuse: {p}")
            print(f"[dry-run] would run in {self.dir}: git fetch -q; git rebase -q @{{u}}")
            return
        if problems:
            die("; ".join(problems) + "; nothing written")
        gitdir = Path(run(["git", "rev-parse", "--absolute-git-dir"], cwd=self.dir).stdout.strip())
        self.lock = open(gitdir / "yolo-record.lock", "w")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        if run(["git", "fetch", "-q"], cwd=self.dir, check=False).returncode:
            print("yolo_record: fetch failed, writing locally (pushed on the next call)")
            return
        if run(["git", "rebase", "-q", "@{u}"], cwd=self.dir, check=False).returncode:
            run(["git", "rebase", "--abort"], cwd=self.dir, check=False)
            die("rebase onto the tracker's remote failed; nothing written (resolve it in the tracker checkout)")

    def commit(self, message):
        if not message.startswith("T455 yolo: "):
            message = "T455 yolo: " + message
        if self.dry:
            for rel, new in self.pending.items():
                p = self.path(rel)
                old = p.read_text() if p.exists() else ""
                diff = difflib.unified_diff(old.splitlines(True), new.splitlines(True), "a/" + rel, "b/" + rel)
                sys.stdout.writelines(diff)
            print(f"[dry-run] would commit in {self.dir}: {message!r} ({', '.join(self.pending)})")
            print("[dry-run] would push: git push -q (nothing written)")
            return None
        for rel, new in self.pending.items():
            p = self.path(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(new)
        paths = list(self.pending)
        run(["git", "add", "--", *paths], cwd=self.dir)
        run(["git", "commit", "-q", "-m", message, "--", *paths], cwd=self.dir)
        sha = run(["git", "rev-parse", "--short", "HEAD"], cwd=self.dir).stdout.strip()
        push = run(["git", "push", "-q"], cwd=self.dir, check=False)
        if push.returncode:
            print(f"yolo_record: committed {sha}, push failed (retried on the next call): {push.stderr.strip()}")
        else:
            print(f"yolo_record: committed and pushed {sha}: {message}")
        return sha


# ---------------------------------------------------------------- status.md


def find_row(text, key):
    """(line index, kind) of the row for T<N> ('issue') or #<PR> ('port'); exactly one must exist."""
    lines = text.split("\n")
    if key.startswith("T"):
        hits = [i for i, l in enumerate(lines) if l.startswith(f"| {key} |")]
        kind = "issue"
    else:
        hits = [i for i, l in enumerate(lines) if re.match(rf"\| {re.escape(key)}( \(open\))? \|", l)]
        kind = "port"
    if len(hits) != 1:
        die(f"status.md has {len(hits)} rows for {key} (expected 1)")
    return lines, hits[0], kind


def norm_key(k):
    k = k.strip()
    if re.fullmatch(r"[Tt]?\d+", k):
        return "T" + k.lstrip("Tt")
    if re.fullmatch(r"#\d+", k):
        return k
    die(f"bad key {k!r}: T<N> for an issue row, #<PR> for a Ports row")


def guarded_auto(t, n):
    """The issue's Project Status and the v9-develop head, read-only."""
    status = "?"
    r = run(["gh", "issue", "view", str(n), "--repo", t.slug, "--json", "projectItems"], check=False)
    if r.returncode == 0:
        items = json.loads(r.stdout).get("projectItems") or []
        names = [(i.get("status") or {}).get("name") for i in items if i.get("status")]
        status = names[0] if names else "no Project status"
    run(["git", "fetch", "-q", "origin", "v9-develop"], cwd=WORKTREE, check=False)
    head = run(["git", "rev-parse", "--short=8", "origin/v9-develop"], cwd=WORKTREE, check=False).stdout.strip()
    return f"{status}, v9-develop `{head or '?'}`"


def cmd_status(a, t):
    key = norm_key(a.key)
    if a.status not in STATUSES:
        die(f"status must be one of {', '.join(STATUSES)}")
    rel = YOLO + "/status.md"
    lines, i, kind = find_row(t.read(rel), key)
    cells = split_row(lines[i])
    if kind == "issue":
        si, ci, gi, fi, ni = 5, 6, 7, 8, 9
    else:
        si, ci, gi, fi, ni = 4, 5, None, None, 6
    cells[si] = f"`{a.status}`"
    if a.commit:
        cells[ci] = f"`{a.commit[:8]}`"
    if a.guarded:
        if gi is None:
            die("--guarded applies to issue rows only")
        cells[gi] = clean_text(guarded_auto(t, key[1:]) if a.guarded == "auto" else a.guarded)
    if a.note is not None:
        cells[ni] = clean_text(a.note)
    if a.findings_file:
        if kind != "issue":
            die("--findings-file applies to issue rows; a port's findings go to its tickets' rows")
        write_finding(t, key, a.findings_file)
        cells[fi] = f"[{key}](findings/{key}.md)"
    lines[i] = join_row(cells)
    t.write(rel, "\n".join(lines))
    extra = f" ({a.commit[:8]})" if a.commit else ""
    t.commit(f"{key} {a.status}{extra}" + (", findings" if a.findings_file else ""))


def write_finding(t, key, file):
    body = clean_text(Path(file).read_text())
    if not body.lstrip().startswith(f"# {key}:"):
        die(f"the findings file must start with '# {key}: <title>' (format: findings/README.md)")
    for needed in ("YOLO status:", "Checked:", "## Summary"):
        if needed not in body:
            die(f"the findings file lacks '{needed}' (format: findings/README.md)")
    t.write(f"{YOLO}/findings/{key}.md", body if body.endswith("\n") else body + "\n")


def cmd_finding(a, t):
    key = norm_key(a.key)
    write_finding(t, key, a.file)
    rel = YOLO + "/status.md"
    text = t.read(rel)
    if re.search(rf"^\| {key} \|", text, re.M):
        lines, i, _ = find_row(text, key)
        cells = split_row(lines[i])
        cells[8] = f"[{key}](findings/{key}.md)"
        lines[i] = join_row(cells)
        t.write(rel, "\n".join(lines))
    t.commit(f"{key} findings")


# ---------------------------------------------------------------- lessons, choices, context


def replace_placeholder(text, heading, block):
    """Append `block` to the section `heading`, dropping a `(none yet...)` placeholder line in it."""
    if heading not in text:
        return text.rstrip("\n") + f"\n\n{heading}\n\n{block.rstrip()}\n"
    head, rest = text.split(heading, 1)
    nxt = re.search(r"^## ", rest, re.M)
    body, tail = (rest[:nxt.start()], rest[nxt.start():]) if nxt else (rest, "")
    body = re.sub(r"^\(none yet[^\n]*\)\n?", "", body, flags=re.M).rstrip("\n")
    return head + heading + body + "\n\n" + block.rstrip("\n") + "\n" + ("\n" + tail if tail else "")


def cmd_lesson(a, t):
    text = clean_text(" ".join(a.text).strip())
    line = text if text.startswith("- ") else f"- {t.today} {text}"
    if not re.search(r"Checked: (converged|compiled|reasoned)", line):
        die("a lesson ends with 'Checked: converged | compiled | reasoned' (format: lessons.md)")
    rel = YOLO + "/lessons.md"
    old = t.read(rel)
    if old is None:
        die(f"{rel} is missing")
    if "## Lessons" in old and re.search(r"^- \d{4}-", old.split("## Lessons", 1)[1], re.M):
        new = old.rstrip("\n") + "\n" + line + "\n"
    else:
        new = replace_placeholder(old, "## Lessons", line)
    t.write(rel, new)
    t.commit("lesson: " + re.sub(r"^- \d{4}-\d\d-\d\d ", "", line)[:60])


def cmd_choice(a, t):
    key = norm_key(a.key)
    body = clean_text(Path(a.file).read_text()).strip()
    if not body.startswith(f"## {key}:"):
        die(f"a choice starts with '## {key}: <the question>' (format: choices.md)")
    if "- Taken:" not in body or "- Why:" not in body:
        die("a choice needs '- Taken:' and '- Why:' lines (format: choices.md)")
    rel = YOLO + "/choices.md"
    old = t.read(rel)
    if f"\n## {key}:" in old:
        die(f"choices.md already has an entry for {key}; edit it by hand in one tracker commit")
    head, _, rest = old.partition("\n## Choices\n")
    rest = re.sub(r"^\s*\(none yet[^\n]*\)\n?", "", rest).rstrip("\n")
    t.write(rel, head + "\n## Choices\n" + (rest + "\n" if rest.strip() else "") + "\n" + body + "\n")
    t.commit(f"{key} choice")


def cmd_context(a, t):
    topic = a.topic.removesuffix(".md")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", topic):
        die("a topic is lower-case letters, digits, '-' and '_'")
    body = clean_text(Path(a.file).read_text())
    t.write(f"{YOLO}/context/{topic}.md", body if body.endswith("\n") else body + "\n")
    rel = YOLO + "/context/index.md"
    idx = t.read(rel)
    lines = idx.split("\n")
    row = join_row([topic, f"[{topic}.md]({topic}.md)", clean_text(a.what or "-"),
                    f"`{a.commit[:8]}`" if a.commit else "-"])
    hits = [i for i, l in enumerate(lines) if l.startswith(f"| {topic} |")]
    if hits:
        old = split_row(lines[hits[0]])
        new = split_row(row)
        if not a.what:
            new[2] = old[2]
        lines[hits[0]] = join_row(new)
    else:
        lines = [l for l in lines if not l.startswith("| (none yet) |")]
        last = max(i for i, l in enumerate(lines) if l.startswith("|"))
        lines.insert(last + 1, row)
    t.write(rel, "\n".join(lines))
    t.commit(f"context {topic}")


# ---------------------------------------------------------------- ledger, tags


LEDGER_SECTIONS = {"commits": "## Commits", "transfer": "## AI-layer transfer", "actions": "## Issue actions (F12)"}


def ledger_append(text, section, row):
    """Append a row to the first table under the section heading; the column count must match its header."""
    if LEDGER_SECTIONS[section] not in text:
        if section != "actions":
            die(f"ledger.md has no section {LEDGER_SECTIONS[section]!r}")
        text = text.rstrip("\n") + "\n\n" + ISSUE_ACTIONS_HEAD
    lines = text.split("\n")
    start = next(i for i, l in enumerate(lines) if l.startswith(LEDGER_SECTIONS[section]))
    first = next(i for i in range(start, len(lines)) if lines[i].startswith("|"))
    last = first
    while last + 1 < len(lines) and lines[last + 1].startswith("|"):
        last += 1
    ncol = len(split_row(lines[first]))
    if not row.startswith("|") or len(split_row(row)) != ncol:
        die(f"the row must be a table row with {ncol} cells: {lines[first]}")
    lines.insert(last + 1, row)
    return "\n".join(lines)


def cmd_ledger(a, t):
    rel = YOLO + "/ledger.md"
    t.write(rel, ledger_append(t.read(rel), a.section, clean_text(a.row.strip())))
    cells = split_row(a.row.strip())
    t.commit(f"ledger {a.section}: {' '.join(cells[:2])}")


def tag_message(entry):
    """The first text line after the `## yolo/...` heading."""
    for line in entry.strip().split("\n")[1:]:
        if line.strip():
            return line.strip()
    die("the tag entry has no message line after its heading")


def cmd_tag(a, t):
    body = clean_text(Path(a.file).read_text()).strip()
    m = re.match(r"## (yolo/v[\w.\-]+)\s", body)
    if not m:
        die("a tag entry starts with '## yolo/<vX.Y-name>  (YYYY-MM-DD)' (format: tags.md)")
    rel = YOLO + "/tags.md"
    old = t.read(rel)
    if f"\n## {m.group(1)} " in old:
        die(f"tags.md already has an entry for {m.group(1)}")
    t.write(rel, replace_placeholder(old, "## Tags", body))
    print(f"tag message: {tag_message(body)}")
    t.commit(f"tag {m.group(1)}")


# ---------------------------------------------------------------- F12 comments


def own_issue(t, n):
    """T455 itself, or one of its own sub-issues / sub-epics (class `T455` in status.md)."""
    if n == EPIC:
        return True
    text = t.read(YOLO + "/status.md")
    m = re.search(rf"^\| T{n} \|.*$", text, re.M)
    return bool(m) and split_row(m.group(0))[2] == "T455"


def cmd_comment(a, t):
    key = norm_key(a.key)
    n = int(key[1:])
    body = clean_text(Path(a.file).read_text()).strip()
    if own_issue(t, n):
        kind = "milestone"
        for name in ("status.md", "tags.md"):
            if name not in body:
                body += f"\n\n{name}: {t.url(f'{YOLO}/{name}')}"
    else:
        kind = "YOLO finding"
        if not body.startswith("YOLO finding:"):
            die(f"refused: T{n} is a guarded ticket; F12 allows only a comment starting 'YOLO finding:'", 1)
        if t.read(f"{YOLO}/findings/{key}.md") is None:
            die(f"refused: write findings/{key}.md first (yolo_record.py finding {key} --file ...)", 1)
        link = t.url(f"{YOLO}/findings/{key}.md")
        if f"findings/{key}.md" not in body:
            body += f"\n\nFindings: {link}"
        body += "\n\n_A YOLO finding, not verified by the guarded suite: input, never evidence._"
        if len([l for l in body.split("\n") if l.strip()]) > 15:
            die("refused: a YOLO finding comment is a few lines (at most 15) plus the link; shorten it", 1)
    gh_cmd = ["gh", "issue", "comment", str(n), "--repo", t.slug, "--body-file", "<body>"]
    if t.dry:
        print(f"[dry-run] would post ({kind}) on #{n}: {' '.join(gh_cmd)}\n----- body -----\n{body}\n----------------")
        url = "<comment url>"
    else:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write(body + "\n")
        gh_cmd[-1] = f.name
        r = run(gh_cmd, check=False)
        Path(f.name).unlink(missing_ok=True)
        if r.returncode:
            die(f"gh issue comment failed: {r.stderr.strip()}")
        url = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "?"
        print(f"yolo_record: posted {url}")
    rel = YOLO + "/ledger.md"
    note = clean_text(a.note or body.split("\n", 1)[0][:80].replace("|", "/"))
    t.write(rel, ledger_append(t.read(rel), "actions", join_row([t.today, f"#{n}", kind, url, note])))
    t.commit(f"{key} comment ({kind})")


# ---------------------------------------------------------------- main


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--tracker-dir")
    p.add_argument("--date")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status")
    s.add_argument("key")
    s.add_argument("status")
    s.add_argument("--commit")
    s.add_argument("--guarded", help="the guarded state when taken, or 'auto' (Project Status + v9-develop head)")
    s.add_argument("--note")
    s.add_argument("--findings-file")
    s = sub.add_parser("finding")
    s.add_argument("key")
    s.add_argument("--file", required=True)
    s = sub.add_parser("lesson")
    s.add_argument("text", nargs="+")
    s = sub.add_parser("choice")
    s.add_argument("key")
    s.add_argument("--file", required=True)
    s = sub.add_parser("context")
    s.add_argument("topic")
    s.add_argument("--file", required=True)
    s.add_argument("--what")
    s.add_argument("--commit")
    s = sub.add_parser("ledger")
    s.add_argument("section", choices=sorted(LEDGER_SECTIONS))
    s.add_argument("--row", required=True)
    s = sub.add_parser("tag")
    s.add_argument("--file", required=True)
    s = sub.add_parser("comment")
    s.add_argument("key")
    s.add_argument("--file", required=True)
    s.add_argument("--note", help="the ledger row's note (default: the comment's first line)")
    a = p.parse_args()
    t = Tracker(a)
    t.prepare()  # before any read: the edit applies to the rebased files
    {"status": cmd_status, "finding": cmd_finding, "lesson": cmd_lesson, "choice": cmd_choice,
     "context": cmd_context, "ledger": cmd_ledger, "tag": cmd_tag, "comment": cmd_comment}[a.cmd](a, t)


if __name__ == "__main__":
    main()
