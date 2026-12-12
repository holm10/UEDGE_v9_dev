---
name: yolo-record
description: Writes the YOLO line's record in the tracker (epic T455) — status.md rows, findings/T<N>.md, lessons.md, choices.md, context/, ledger.md, tags.md under docs/T455-create-a-yolo-branch/yolo/ — and its F12 issue comments (milestones on T455 and its sub-issues; `YOLO finding:` on a guarded ticket only when the finding matters to it), logging every issue action in ledger.md. Follows ticket-page's git rules: clean checkout on main, fetch and rebase, one commit per write starting `T455 yolo:`, push. Replaces ticket-page, execution-report and system-review on the YOLO line. Supports --dry-run.
argument-hint: "status|finding|lesson|choice|context|ledger|tag|comment ... [--dry-run]"
---

# yolo-record: the YOLO line's only path to the tracker

Everything the YOLO line writes to the tracker goes through the helper; nothing else edits the tracker checkout or
acts on an issue. The tree and its formats: `docs/T455-create-a-yolo-branch/yolo/README.md` (read it once), with
the formats at the top of each file.

```bash
uv run .claude/skills/yolo-record/yolo_record.py [--dry-run] <command> ...
```

## Commands

| command | writes | one commit |
|---|---|---|
| `status T<N> <status> [--commit SHA] [--guarded TEXT\|auto] [--note TEXT] [--findings-file F]` | the `status.md` row (`todo`, `in-progress`, `done`, `partial`, `failed`, `skip`, `ported`); with `--findings-file` also `findings/T<N>.md`, linked from the row; `--guarded auto` fills "Project Status, v9-develop head" (read-only `gh` and `git fetch`) | `T455 yolo: T<N> <status> (<sha>)` |
| `status '#<PR>' <status> [--commit SHA] [--note TEXT]` | a Ports row | `T455 yolo: #<PR> ported (<sha>)` |
| `finding T<N> --file F` | `findings/T<N>.md` (format checked: `# T<N>:` title, `YOLO status:`, `Checked:`, `## Summary`), linked from the row | `T455 yolo: T<N> findings` |
| `lesson "<area>: <lesson> (links) Checked: <level>"` | one dated line in `lessons.md` | `T455 yolo: lesson: …` |
| `choice T<N> --file F` | one entry in `choices.md` (`## T<N>: <question>`, `- Taken:`, `- Why:` …) | `T455 yolo: T<N> choice` |
| `context <topic> --file F [--what TEXT] [--commit SHA]` | `context/<topic>.md` and its row in the context index | `T455 yolo: context <topic>` |
| `ledger commits\|transfer\|actions --row "\| … \|"` | one row in that `ledger.md` table (column count checked) | `T455 yolo: ledger …` |
| `tag --file F` | one entry under `tags.md` → Tags; prints the tag message (the entry's first text line) | `T455 yolo: tag yolo/…` |
| `comment T<N> --file F [--note TEXT]` | an F12 comment (below) and its row in `ledger.md` → Issue actions | `T455 yolo: T<N> comment (…)` |

Write long texts (findings, choices, context, tag entries, comments) to `.claude/work/<KEY>/` first (gitignored),
then pass the file.

## Git rules (as ticket-page)

- The tracker checkout is `../uedge-tracker` next to `uedge-wt/` (`.claude/tracker.toml`; `--tracker-dir` for
  another). It must be clean (tracked files) and on its main branch, or the call writes nothing (exit 2).
- Before reading anything: `git fetch` and `git rebase @{u}`; a conflict aborts the rebase and writes nothing. An
  unreachable remote writes locally and the next call pushes.
- One commit per call, message starting `T455 yolo:`, then `git push`; a failed push is reported, the commit stays.
- Every path written lies under `docs/T455-create-a-yolo-branch/` (refused otherwise, exit 1). Secret-like strings are
  refused; the home directory is written as `~`. A lock serializes calls on the checkout.
- `--dry-run` prints the checks, the edit as a unified diff, the commit message and the `gh` call; it writes,
  commits, pushes and posts nothing.

## Issue comments (F12)

- **T455 and its own sub-issues and sub-epics** (`status.md` class `T455`): a milestone comment at each wave and each
  tag. The helper adds links to `status.md` and `tags.md` when the text lacks them.
- **Any other (guarded) issue:** only when a YOLO finding matters to the guarded work (the fix did not behave as the
  ticket expects, or a pitfall or complication was found and resolved). The text starts `YOLO finding:`, is a few
  lines (the helper refuses more than 15), and `findings/T<N>.md` must exist; the helper adds its link and the line
  "A YOLO finding, not verified by the guarded suite: input, never evidence."
- Every comment is logged in `ledger.md` → Issue actions (date, issue, kind, URL, note) in the same call.
- **Never** a Status, field, label, body, sub-issue or record change on any issue other than T455's own; never a YOLO
  choice on an open owner question presented as a decision (it goes to `choices.md` as a proposal). The helper has
  no command for any of these, on purpose. T455's own sub-issues (creating a sub-epic, its Status) are the
  coordinator's work through the guarded skills in the main checkout, logged here with `ledger actions`.

## Retrospective

There is no execution report or system review on the YOLO line: what a ticket taught that reaches beyond it goes to
`lessons.md` (one line, linked, with its `Checked:` level), and deep context to `context/<topic>.md`. A process
problem with these skills is a lesson with the area `process`.
