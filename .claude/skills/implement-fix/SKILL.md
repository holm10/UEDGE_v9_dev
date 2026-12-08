---
name: implement-fix
description: Implements a UEDGE bug fix for a GitHub issue from its RCA document, verifies it on the reproducing case, and runs the validate gate. Use after an RCA document exists and you are ready to fix the issue.
argument-hint: [github-issue-id] [--no-tracker] [--tracker-dry-run]
allowed-tools: Read, Write, Edit, Grep, Glob, Bash(git:*), Bash(gh:*), Bash(pip:*), Bash(python:*), Bash(python3:*), Bash(pytest:*), Bash(make:*), Bash(uv:*)
---

# Implement Fix: GitHub Issue #$ARGUMENTS

## Prerequisites

- RCA at `.claude/work/issue-$ARGUMENTS/rca.md` in the issue's worktree (a local working copy, never committed;
  create it with the `rca` skill first). If the worktree has no copy (a fresh worktree, another machine), take it
  from its published copy: with a tracker key `T<N>`, copy `rca.md` next to the ticket's record in the tracker
  checkout (`docs/*/T<N>-*/rca.md`) to that path; otherwise from the RCA comment on the GitHub issue (`gh issue view
  $ARGUMENTS --comments`). Neither exists → run `rca` again.
- On the issue's own branch `bugfix/v9-issue-<N>-<slug>` and worktree (created by `rca`; create it now as in
  `.claude/context/branching.md` if missing), never on `v9-develop` or an AI-layer branch.
- Ticket record: only if the issue maps to a tracker ticket `T<N>` (the RCA or the user names the key); a GitHub
  issue with no tracker key gets no record (its RCA is a comment on the GitHub issue, posted by `rca`). The RCA is
  this ticket's plan: `rca` has normally published it already; if not (or after a revision), run from the worktree
  ```bash
  uv run .claude/skills/ticket-page/ticket_page.py --caller implement-fix create T<N>
  uv run .claude/skills/ticket-page/ticket_page.py --caller implement-fix publish T<N> --rca .claude/work/issue-$ARGUMENTS/rca.md
  ```
  (`create` leaves an existing record alone and makes one only when there is none; `publish` writes `rca.md` next
  to the record, cited by publish date and sha256). Each call is one commit in the tracker checkout; nothing is
  committed on the branch. `--no-tracker` skips the record; `--tracker-dry-run` only shows it.
- Optional: `gh` authenticated. Issues may live upstream — use `gh issue view $ARGUMENTS -R LLNL/UEDGE` if the
  issue is not on `origin`.

## 1. Read and understand

- Read the RCA in full: root cause, fix strategy, files, reproduction, validation.
- Read `CLAUDE.md` and the `.claude/context/` modules for the files involved (the one `CLAUDE.md` → On-demand
  context names for each file's source form, `variables-forthon.md` for `.v`, `openmp-jacobian.md` for anything in the `pandf` tree or `ppp/`,
  `uedge-gotchas.md` when reproducing or checking the fix runs cases).
- Decide whether the fix **changes default results**. A bug fix in physics/numerics often does: if so, the
  moved cases are expected but must be listed and explained (`CLAUDE.md` → Hard rules). A fix in a refactor
  path or Python/build code should leave results unchanged.
- **A fix that moves defaults** follows `.claude/context/physics-change.md` (kind bug fix, mode `diff`). Before step
  3: the RCA has its Expected impact (a `Guard: diff` block, `rca`); the owner has confirmed the kind (a Findings
  and decisions entry; if the old behaviour is one someone could want, it is a change to existing physics, which
  keeps it behind a switch and is planned with `plan-feature`, not here); `python tests/yldot/tools/impact.py parse
  .claude/work/issue-$ARGUMENTS/rca.md` gives exit 0; and the record holds the freeze entry (`physics-change.md` →
  The freeze). The freeze and the PR's `Impact:` line need a ticket record: a fix without a tracker key gets one
  (ask the owner to file the ticket) before the freeze.

## 2. Reproduce first

Follow the RCA reproduction on the current build and confirm the failure (error, wrong value, crash,
serial/parallel mismatch). Record the observed output — you will compare against it.

## 2b. Plan review (high-risk fixes only)

Tier the fix (`.claude/context/process-tiers.md`). If it touches the `pandf` tree, `ppp/`, the Jacobian, a `.v` file
or the build (L), run the **Adversarial review loop** in `.claude/skills/end-to-end-feature/SKILL.md` with `stage:
plan` on the intended change (the RCA's fix section, or a short plan) **before writing code**. A fix whose RCA declares impact (`Guard: diff`, a bug fix that moves defaults) gets the same review whatever its tier: the reviewer's "Declared impact: before the run" check of the kind, routes, families and the freeze (`.claude/context/physics-change.md`). Any other fix skips it, until the diff says otherwise: the review gate re-tiers a fix whose diff prints
`HIGH-RISK: yes` (`process-tiers.md` → Check the tier against the diff). A fix in any other Fortran source (`change_kind.py`'s `FORTRAN` pattern) needs no plan
review, but is at least M: its implementation review runs on Opus (`FORTRAN: yes`).

## 3. Implement

- Edit the hand-written sources named in the RCA, never generated files (`CLAUDE.md` → Hard rules).
- Follow surrounding style (the conventions of the module for the source's form, `xerrab`/`remark`, `ixm1`/`ixp1`, `Selec` ranges).
- A new refusal or guard goes after every input of its condition is set (`plan-feature` step 7, "A refusal or
  guard"; T225).
- Keep the change minimal; note any related code that needs the same fix (other BC branches, the other
  X-point, other species loops) and fix it consistently.
- Comment non-obvious fixes briefly (what was wrong, not the history).

## 4. Verify

1. Rebuild: `pip install . -C "--build-option=--serial"`; fix errors at the hand-written source (the form's module → Build errors).
2. Re-run the reproduction — the failure must be gone.
3. If the fix touches the `pandf` tree, threadprivate variables, or `ppp/`: run the AIUE-8 OpenMP test flow
   (`validate --omp`, step 4).
4. Run the `validate` skill (the yldot suite, its step 3; `nightly` for an L-tier fix). Every fix that adds or
   modifies a `.m`, `.F90` or `.f` outside `tests/` runs its step 6 coverage check (T358): on the RCA's `Guard: diff`
   block, or for a fix that predicts no stored result on one `Guard: none` block with `Families: all`, carried in the
   PR description (the RCA's block as the text frozen in the record plus only the `Accepted` and `Untaken` lines
   added since; the `Coverage:` line names `description`; `physics-change.md` → Coverage and dispositions, T373).
   For a fix that moves defaults, step 6 also runs
   the final impact check; while iterating, `python
   tests/yldot/tools/impact.py diff --declaration .claude/work/issue-$ARGUMENTS/rca.md --variants none --jobs <N>
   --out <abs dir>`. Exit 3 is the owner's (`physics-change.md` → Exit 3 and owner acceptance): report it and
   escalate; never edit the declaration to pass.

Do not proceed while anything is ❌. Never loosen tolerances or skip suites.

With a tracker key, log the reproduction before/after (`ticket-page T<N> log Progress "…"`), and run `validate` with
`--ticket T<N>` (the issue branch name has no key), so it logs its result in the same record.

## 4b. AI-layer facts

Run `uv run .claude/hooks/check_context_refs.py --changed origin/v9-develop`. If the fix moved or renamed code that `CLAUDE.md` or `.claude/context/` cite, or changed a default
listed in `.claude/context/physics-models.md`, update those facts (as in `execute` step 3b). Commit them with the
trailer `AI-layer: code-facts`.

## 4c. Adversarial review

Write the handoff note `.claude/work/issue-$ARGUMENTS/handoff.md` (≤60 lines: state, branch and tip, done, open items,
how to verify). Then run the **Adversarial review loop** in `.claude/skills/end-to-end-feature/SKILL.md` with `stage:
implementation`. The reference is the RCA document (root cause, the fix it proposes, the reproduction) and, for a
tracker ticket, its acceptance criteria. The fix is done only after APPROVE on the final diff. Fix rounds follow the
loop: plain MINORs fixed by the loop's runner, BLOCKER/MAJOR fixes by a fresh small agent from the handoff note (never
by resuming the long agent), rounds 2+ as verification rounds.

## 5. Regression coverage

The regression suite is the yldot suite (`tests/yldot`, epic AIUE-9). Do not
add tests for the fix here, except for a refusal or a guard (an `xerrab` on a condition): its test of the condition
goes with the fix, in `tests/yldot/` (owner, AIUE-225: test the condition), as a test file, not a new family or an
intake ticket. A new or edited test file is a loosening for the reference guard: declare `Test criteria: changed` and `Test criteria: loosened` (T226's PR #149). A case that can hang
runs in a child process under a hard timeout, since a Fortran hang never returns to Python
(`tests/yldot/test_setup_refusals.py:136`; T226, T232). Record in the report the exact case (input deck/script and settings) that reproduces the
bug, and, when a yldot family or variant shows it, the family, configuration and variant id. A case no family covers
becomes its own intake ticket (a new family), not part of the fix.

## Output report

```
Fix: GitHub issue #$ARGUMENTS — <title>  (<issue URL>)
Root cause: <one line from RCA>

Changes:
  <file>:<lines> — <what changed>

Reproduction: before <observed>, after <observed>
Default results: unchanged | changed — <cases moved (the yldot <family>:<id>s the guard prints), why this is correct>
Impact: <the diff run's printed Impact: line and --out directory, or "n/a (defaults unchanged)">
Coverage: <the printed coverage: line with its declaration (Guard: diff or Guard: none) and each Untaken line, or "n/a (no changed .m/.F90/.f)">
Validate: <validate report block>
Regression case: <case + settings; the yldot family, configuration and variant id that show it, or "none">
```

Suggested commit message (repo style, see `commit` skill):

```
Fixes <short description> (#$ARGUMENTS)

<What was wrong and how it is fixed; whether default results change.>
```

Optional follow-ups with `gh` (comment, labels, close) only when the user asks.

**Where the record goes without a tracker key.** The review reports and responses are local working files
(`.claude/work/issue-$ARGUMENTS/reviews/`, never committed), and there is no ticket record. Put the review outcome
(verdict, rounds, open or deferred findings, criteria not independently verified) and the reproduction before/after
in the PR description; post it on the issue only when the user asks.

## 5b. Ticket record after the commit

With a tracker key, after the fix is committed: `ticket-page T<N> progress "committed <sha>"` and `ticket-page T<N>
log Progress "Committed <sha>: <subject>"`. The provisional Resolution was posted at the APPROVE (the review loop's
step 3, `conclude --pending`); the commit's sha goes into the Commit / PR line of its draft
`.claude/work/<KEY>/conclusion-T<N>.md`. After the merge: the final Resolution, `ticket-page T<N> conclude --file
<the draft, with the PR and merge commit>` (no `--pending`), then `ticket-page T<N> status Committed <merge sha>`
(Project Done, issue closed; refused without that final conclusion, T401). If this skill runs as a subagent, it runs
in the issue's explicit worktree (never an Agent `isolation: "worktree"` one) and reports any `push failed` line a
call printed.

## 6. Process lessons

After the fix is approved and committed, run `execution-report` and then `system-review`. Its recommendations become `ai-layer`
issues (see `system-review`), never edits on this branch.

## Notes

- If the RCA turns out to be wrong, update the working copy with the new findings before changing more code, and
  publish the revision (`ticket-page T<N> publish --rca …`, or, for a GitHub issue only, a new comment on the issue
  that starts "Revises the RCA above:", asking first as `rca` does).
- Extra problems found along the way go into separate issues/RCAs, not this fix.
