---
name: yolo-prime
description: Primes a YOLO session (tracker epic T455) — reads the YOLO CLAUDE.md, the record's status.md and lessons.md, and for a ticket its issue, its YOLO findings and its guarded record; prints the row in progress or the next unblocked todo in wave order (Ports, then W1-W7 by their dependencies). Replaces the guarded prime on the YOLO line. Use at the start of every YOLO session, and before yolo-fix or yolo-port.
argument-hint: "[T<N> | #<PR>]"
---

# yolo-prime: what the YOLO line knows and what comes next

Read-only. Nothing here writes to the tracker or the repository.

## 1. The rules

Read `CLAUDE.md` (the YOLO edition) in full. Load a `.claude/context/` module only when the ticket's area needs it
(the table in `CLAUDE.md`). Check the state of the worktree:

```bash
git branch --show-current          # yolo/main (or a yolo/T<N>-<slug> tools branch)
git status --short                 # uncommitted work of an earlier session?
git log --oneline -5
git tag -l 'yolo/*'
```

If `.claude/work/<KEY>/handoff.md` exists, read it first: it is what the last agent left (state, open items, how to
verify).

## 2. The record (tracker checkout `../uedge-tracker`)

```bash
uv run .claude/skills/yolo-prime/yolo_prime.py              # next unblocked todo, stage states
uv run .claude/skills/yolo-prime/yolo_prime.py T<N>         # one row, its findings head, its guarded record
uv run .claude/skills/yolo-prime/yolo_prime.py '#<PR>'      # one Ports row
```

The helper reads `docs/T455-create-a-yolo-branch/yolo/status.md` and picks:

1. a row that is `in-progress` (one writer on `yolo/main`: finish it, or set it back to `todo` with a note);
2. otherwise the first unblocked stage in the order Ports (T467), W1 … W7 (T468-T474), with the dependencies of
   the breakdown: Ports → W1 → W2; W1 → W5 → W6; Ports → W3 → W4; W4 + W6 → W7. A stage is done when none of its
   rows is `todo` or `in-progress`; a Ports row of a guarded PR that is still open (`#221 (open)`) does not block;
3. inside the stage, the lowest `order` (`8a` after `8`).

Rows outside the Ports table and the wave sections (later-phase features, tooling, T455's own sub-issues) are not
picked: T463-T466 and T475 and later are taken in `breakdown.md` order (`docs/T455-create-a-yolo-branch/breakdown.md`,
Suggested execution order). If the helper says the checkout is behind its remote, `git pull --rebase` there first
(the checkout must be clean and on `main`).

Then read:

- `docs/T455-create-a-yolo-branch/yolo/lessons.md` (all of it: it is short) and the `context/` files the lessons or
  the ticket's area point to (`docs/T455-create-a-yolo-branch/yolo/context/index.md`);
- `docs/T455-create-a-yolo-branch/yolo/choices.md` when the row names it;
- for a ticket: the issue with its comments, read-only:

  ```bash
  gh issue view <N> --repo uedge-sandbox/uedge-tracker --comments
  ```

  and its guarded record (the helper prints the path; read `## Findings and decisions`: earlier owner decisions
  constrain the fix, or the findings record a deliberate departure), plus `findings/T<N>.md` if an earlier YOLO
  session left one;
- for a port: the PR (`gh pr view <PR> --repo holm10/UEDGE_v9_dev --json title,body,files,mergeCommit`) and its
  guarded tickets' records.

## 2b. Phase 0 and the tools

Before the ports, T462 (these skills, tag `yolo/v0.1-ailayer`) and T463 (`tools/yolo/reconverge.py`) must be done;
the helper says so while `yolo/v0.1-ailayer` is not tagged. The diagnostics of T464-T466 (balance.py, jaccheck.py and
stability.py under tools/yolo/) are used as far as they exist.

## 3. Report

- branch, HEAD, uncommitted state, last tag;
- the row to take (key, title, wave/order, note) and the skill that takes it (`yolo-fix T<N>` or
  `yolo-port #<PR>`);
- the lessons and owner decisions that bear on it, with links;
- anything that blocks it (an `in-progress` row, a missing tool or case, a dirty checkout).
