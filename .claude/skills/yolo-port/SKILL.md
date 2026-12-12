---
name: yolo-port
description: Ports one guarded PR merged into v9-develop onto yolo/main (tracker epic T455 F3) — takes its product files (everything outside tests/, .claude/, .github/, docs/, tools/ and CLAUDE.md) and its code-facts hunks in .claude/context/ and CLAUDE.md, by cherry-pick or by re-applying them; builds; reconverges a case; makes one commit with Yolo-Ticket, Ported-From, Checked and attribution trailers; records the ledger row and status `ported` for the PR and its tickets. Use for each Ports row of status.md (T467) and at each tag for guarded PRs merged since the last port.
argument-hint: "#<PR> [--dry-run]"
---

# yolo-port: one guarded PR onto yolo/main

`$ARGUMENTS`: `#<PR>` (default: the next Ports row from `yolo-prime`) and optionally `--dry-run` (stop before the
commit, as `yolo-fix --dry-run`: staged list, check, drafted message, record calls with `--dry-run`).

`yolo/main` shares no commit with `v9-develop` (the base `c0e92311` is a snapshot root), but the guarded commits are
in the same repository, so `git cherry-pick` works with the three-way merge of the snapshot's tree (equal to
`fd5734c8`'s source). Port in the order of the Ports table: later PRs build on earlier ones.

## 1. The PR

```bash
uv run .claude/skills/yolo-prime/yolo_prime.py '#<PR>'          # the row: merge commit, guarded tickets, files, note
git fetch origin v9-develop
git show --stat <merge sha>                                       # squash merges: one parent on v9-develop
gh pr view <PR> --repo holm10/UEDGE_v9_dev --json title,body,files
```

Read the PR body's summary and its tickets' records (`## Findings and decisions`): the port's findings cite them.
Mark the row taken (one writer):

```bash
uv run .claude/skills/yolo-record/yolo_record.py status '#<PR>' in-progress
```

## 2. Apply

**Product files** are every changed file outside `tests/`, `.claude/`, `.github/`, `docs/`, `tools/` and
`CLAUDE.md` (so `pyscripts/` and `src/uedge/compat/data/` are in). **Code-facts hunks** are the PR's changes to
`.claude/context/*.md` (and to `CLAUDE.md`'s source rules or gotchas) that describe the code it changed; process
changes (skills, hooks, agents, testing, branching) are not taken.

```bash
git cherry-pick -n <merge sha>                    # -n: nothing committed yet
git status --short                                # conflicts: UU, DU/UD (modify/delete) ...
```

- The guarded merges are squash commits (one parent); a two-parent merge needs `git cherry-pick -n -m 1 <sha>`.
- Drop everything that is not a product file or a code-facts hunk, path by path (never a whole directory:
  `tools/yolo/` and the YOLO `.claude/` are this line's own): a path that exists at HEAD goes back with
  `git restore --source=HEAD --staged --worktree -- <path>`, a path the PR added with `git rm -q -f -- <path>`;
  modify/delete conflicts on `tests/` resolve the same way (drop the path). Keep `.claude/context/` hunks, and adapt
  them where the YOLO copy differs (its guarded-process mentions are not ported); restore the rest of `.claude/`.
- A conflict in a product file: resolve it by hand so that the PR's intent holds on top of what `yolo/main` already
  changed (an earlier YOLO fix of the same site wins only where the PR's own fix is wrong; say so in the findings).
- When the cherry-pick does not apply (a YOLO fix rewrote the area), re-apply by hand from `git show <sha> -- <file>`.
  A PR whose fix the YOLO line already made differently is `skip` with the reason, not ported twice.
- `git diff --cached --stat` must list product files and context hunks only.

## 3. Build and check

```bash
.claude/skills/yolo-setup/build.sh serial
.claude/skills/yolo-setup/build.sh omp            # when the pandf tree, ppp/ or threadprivate state changed
```

Reconverge a case that the PR's change reaches (`yolo-fix` step 3, with tools/yolo/reconverge.py, labels
`before`/`#<PR>`); the guarded PR's own evidence (yldot) does not count on this line. A port whose `.v` defaults move
results says so in the findings (the guarded PR's `Default results:` line names the families). If the AI layer
changed: `uv run .claude/hooks/check_context_refs.py` must be clean (refresh the lock with `--update` only for
references you checked).

## 4. Commit

```bash
uv run .claude/skills/yolo-fix/yolo_commit.py check
uv run .claude/skills/yolo-fix/yolo_commit.py draft --ticket T<first guarded ticket> --ported-from <merge sha> \
    --checked converged --subject "Port #<PR>: <the PR's title>" --body-file .claude/work/PR<PR>/body.md \
    --out .claude/work/PR<PR>/commit-msg.txt
git commit -F .claude/work/PR<PR>/commit-msg.txt
```

The body lists every guarded ticket of the PR, what was dropped (tests, process files) and any hand resolution.
`--dry-run` stops before `git commit`.

## 5. Record

```bash
uv run .claude/skills/yolo-record/yolo_record.py status '#<PR>' ported --commit <yolo sha>
uv run .claude/skills/yolo-record/yolo_record.py ledger commits --row "| \`<yolo sha>\` | T<N> | port | \`<merge sha>\` | #<PR> | converged | <tickets; dropped paths> |"
uv run .claude/skills/yolo-record/yolo_record.py status T<M> ported --commit <yolo sha> --note "fixed by #<PR>"   # each of its tickets that has a status.md row
```

Write `findings/T<M>.md` for a ticket of the PR only when the port taught something (a conflict, a case that did not
reconverge, a trap): `--findings-file` on its status call. A YOLO finding comment on the guarded ticket follows the
F12 rule (`yolo-record`); a clean port needs none. A tag (`yolo-tag`) re-runs this skill for every guarded PR merged
since the last port.

## 6. Report

PR, merge sha, YOLO commit, how it applied (clean / resolved / re-applied), dropped paths, `Checked:` evidence, the
tracker commits.
