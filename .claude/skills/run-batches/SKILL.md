---
name: run-batches
description: Runs an epic's owner-approved batches (the `## Batches` section that batch-epic or spec wrote in the epic's breakdown.md in the tracker named by .claude/tracker.toml) to their merges, staggered. Derives each batch's state from the tickets' records and GitHub (resumable in a fresh session), starts the ready batches in order (longest regeneration first, at most two publishes queued, at most three background agents), one worktree and one fresh end-to-end-feature agent per batch, hands each owner gate over as an exact command or link and moves on to other batches, re-plans on events (red CI, a merge under a running batch, a late decision), and reports planned against actual time per batch. Use after batch-epic's owner approval, and again (or with --status) to resume or check a run.
argument-hint: "T<E> [--batches B<a>,B<b>] [--status] [--tracker-dry-run] [--no-tracker]"
---

# /run-batches: run an epic's batches, staggered

`batch-epic` decides the batches; this skill runs them. A batch is one branch, one PR with one commit per ticket, one
CI cycle and at most one regeneration (`.claude/context/branching.md` → Batched PRs, which also says how the pipeline
skills run on a batch branch). The costs it schedules around: a CI cycle (about an hour), a `regenerate-references.yml`
run (minutes on a small family, hours on an owner family), reference releases serialised in `yldot-data-release`,
and the owner's gates. The worked example is T107's B0-B5 (tracker `docs/T107-fix-boundary-condition-bugs-and-inconsis/breakdown.md`).

## Configuration

As `batch-epic` → Configuration: the tracker `<o>/<r>` and Project `<P>` from `.claude/tracker.toml`, the tracker
checkout `<T>`, the epic directory `docs/T<E>-<slug>/`, record writes through `ticket-page` (`uv run
.claude/skills/ticket-page/ticket_page.py --caller run-batches <command> T<N> …`), hand edits to `<T>` as `spec` →
**Tracker writes**. PRs go to the fork (`gh … --repo holm10/UEDGE_v9_dev`). Run from the main checkout: it creates
the batch worktrees. Local working copy: `.claude/work/T<E>/run.md` (gitignored; a cache of Step 1, never the source
of truth).

## Input

- `T<E>`: the epic. No `## Batches` in its `breakdown.md`, or one without the owner's approval line: stop, run
  `batch-epic T<E>`.
- `--batches B<a>,B<b>`: act on these only (the others are still loaded, for the shared limits).
- `--status`: Step 1 only; print the state table and stop. `--tracker-dry-run`: write nothing to the tracker or
  GitHub, print each write as its command. `--no-tracker`: no record writes (the run is then not resumable).

## Process

### Step 1: Load and derive the state (also the resume)

1. In `<T>` (pulled, nothing written): `## Batches` (the batches, units, `### Order`, `### Rules for a batch that
   moves results`, `### Decisions`), `progress.md`, and each batched ticket's `record.md`: Status, Branch and PR
   rows, the latest Progress entries, open owner decisions.
2. GitHub: the batch PRs, `gh pr list --repo holm10/UEDGE_v9_dev --state all --limit 200 --json
   number,headRefName,state,createdAt,mergedAt --jq '.[] | select(.headRefName|test("^(feature|bugfix)/v9-(ai-)?T<E>-B"))'`
   (either batch form, `branching.md` → Batched PRs; probed 2026-12-04 on T361: #189 and #193 AI-layer, #192
   product);
   per open PR `gh pr checks <n> --repo holm10/UEDGE_v9_dev --json name,state,startedAt,completedAt`; the
   regeneration runs, `gh run list --repo holm10/UEDGE_v9_dev --workflow regenerate-references.yml --limit 20 --json
   databaseId,headBranch,status,conclusion,createdAt,updatedAt` (every branch: other tickets' runs share the queue),
   per batch run `gh run view <id> --repo holm10/UEDGE_v9_dev --json jobs --jq '.jobs[] |
   [.name,.status,.startedAt,.completedAt,.conclusion] | @tsv'` (jobs `gate`, `generate`, `publish`; a `publish`
   waiting means the owner's approval in `yldot-data`). Locally: `git worktree list`, each batch worktree's
   `.claude/work/T<E>-B<k>/handoff.md`, and per unmerged batch branch whether its base is current (`git fetch
   origin`, then `git merge-base --is-ancestor origin/v9-develop origin/<branch>`: exit 1 means `v9-develop` moved
   under it).
3. Each batch's state, the first that holds: **merged** (PR merged) · **stale** (a batch merged under it that shares
   regions or families: Step 5) · **waiting on owner: <gate>** (Step 4) · **regenerating** (a run of its branch in
   progress) · **CI** (PR open, checks pending or red) · **waiting to dispatch: <why>** (validated, held by Step 2
   rule 3 or 4) · **in review** (handoff says implementation done, no APPROVE in the records) · **implementing**
   (worktree or Executing status) · **not started**, which Step 2 splits into **ready** and **blocked: <why>**. A
   conflict between the sources (a record says Committed, the PR is open) is reported, never resolved by guess.
4. Write the table (batch, tickets, state, since, PR, run, next action) to the working copy. `--status` stops here.

### Step 2: Schedule

A batch is **ready** when `### Order` allows it (its predecessors merged, or in CI or regeneration where the order
lets the next one be implemented meanwhile) and its tickets' owner decisions are made ("scope at plan" counts as
made: the batch's plan settles it). Otherwise an undecided ticket doesn't hold the batch: it waits for the next batch
on the same families, as `### Rules for a batch that moves results` says, recorded by hand (Step 5). A condition the
approved section names for a batch (T107: "B4 ... once T301's rows are decided") wins over that default; where the
two disagree, ask the owner. Among ready batches, in this order:

1. Owner decisions on the critical path first: list them per batch, earliest batch first, and ask (AskUserQuestion)
   before starting anything that depends on them.
2. Longest regeneration first (owner families before small ones; ETAs from the measured times in `testing.md` →
   Families and `regenerate-references.yml`, never variant counts). Batches that move nothing fill the gaps.
3. Shared limits, counted over everything running, other tickets included: at most two publishes in
   `yldot-data-release` (one running, one pending; a third queued publish cancels the pending one), so a batch whose
   dispatch would be the third waits implemented and validated. A `publish` job waiting on the owner's approval
   counts as one of the two (*assumed*: whether GitHub holds the group's slot before the approval is not probed; the
   count errs on the side of never cancelling a pending publish); at most about 3 background agents and the machine's
   cores (`process-tiers.md` → Session SOP; a batch is one ticket in a wave).
4. Batches that share edited regions or regenerated families never run at once (`batch-epic` Step 3 rule 9): the
   later one is implemented while the earlier one is past its implementation (in review, CI, regeneration, stale or
   waiting on the owner), and dispatches only after it merges.

### Step 3: Start a batch

1. From the main checkout: `git fetch origin`, then `git worktree add -b <branch> ../uedge-wt/T<E>-B<k>
   origin/v9-develop`, `<branch>` the `### The batches` table's Branch column as written: `feature/v9-T<E>-B<k>-<slug>`
   (a product batch; `bugfix/…` when every ticket is a bug) or `feature/v9-ai-T<E>-B<k>-<slug>` (an AI-layer batch). A
   section without the column, like T107's, gets the product form with a slug from the batch's name, written into the
   table by hand. Never stacked. A product batch's worktree gets its own venv (`branching.md` → Worktrees); an
   AI-layer batch needs none (nothing is built).
2. Each ticket's record: the Branch row by hand (`ticket-page` → Process, one tracker commit for the batch), then the
   start logged as every event is (Step 5, last bullet).
3. One fresh background agent per batch, in the batch worktree, runs `end-to-end-feature T<E>-B<k>`. Its prompt names
   the batch key, the tickets in commit order, the worktree, the tier (the batch's highest), `branching.md` →
   Batched PRs, and that it returns at the first owner gate (Step 4), at APPROVE with the PR body ready, or at an
   escalation, with `handoff.md` current. `model` by tier (`process-tiers.md` → Model mix). If it cannot spawn its
   reviewer, it returns the prompt and this coordinator runs the review loop. A batch that Step 1 finds
   implementing with no agent of this session on it (agents don't outlive their session) gets a fresh agent that
   continues from its `handoff.md`.
4. Opening the PR, a dispatch and every push are the coordinator's, after `execute` 2e's re-read (issue comments of
   every ticket in the batch, sibling records). The PR body follows `commit` → The pull request description (the
   ticket table). Then the PR row of each record, by hand as in 2.

### Step 4: Owner gates (wait points, never a block)

At each gate: hand over the exact command or link, log "B<k> waiting on owner: <gate>" (Step 5, last bullet), and go
on with another ready batch. The gates:

- the publishing dispatch (auto mode refuses it for an agent): the exact `gh workflow run regenerate-references.yml
  …` command of `execute` 2e, only once the batch's PR is open (`gate` refuses a dispatch otherwise, `testing.md` →
  `regenerate-references.yml`), `git ls-remote` shows the validated tip, and `execute` 2e's pre-dispatch checks are
  done (the `--noopt` replay of the new variant ids; the mutation matrix on the trial references when defaults move);
- the publish approval in `yldot-data` (the run URL); while it waits, the data checks on the `yldot-generated`
  artifact (`execute` 2e) run; nothing is pushed to the branch until `publish` is done;
- the data-only manifest commit's push, with the code-facts commit (`execute` 2e);
- a force-push after a rebase (`branching.md` → Stacked tickets: the owner runs it);
- the merge (squash), and any owner decision the batch's tickets still hold.

When the owner reports a gate done (or Step 1 sees it), log it and continue the batch from its handoff.

### Step 5: Events

- **Red CI**: account for every FAILED or ERROR line (`execute` step 4); a fix is a fresh small agent from the batch's
  `handoff.md` (`process-tiers.md` → Fresh fixer), and after an APPROVE it gets a verification round.
- **A merge moves `v9-develop`** under a batch not yet merged (whichever order `### Order` planned; a later batch
  that merged first is the earlier one now): a batch sharing edited regions (`batch-epic` Step 3 rule 9: the same
  file in different regions is no overlap) or regenerated families (full or entry sets) with the merged one is
  **stale**. A fresh small agent from its `handoff.md` rebases it, dropping its own data-only commit (the manifests
  come back from the new release), and re-validates; the owner force-pushes (gate), which restarts its CI (a run
  still going on the old tip is not read); then a publishing dispatch with `families=` the shared ones and `mode` as the
  batch's plan set it for them (gate), and a new data-only and code-facts commit as `execute` 2e says (its earlier
  release is superseded). Batches sharing nothing rebase at PR time. Say which and why in a Progress entry.
- **A decision after its batch dispatched**: the ticket moves to the next batch on the same families; edit `## Batches`
  by hand (one tracker commit) and log a Findings and decisions entry in the ticket's record.
- **A batch fails its review** (REJECT, or round 3 without APPROVE): the batch is escalated; the others go on unless
  they depend on it.
- Each start, PR, gate, dispatch, approval, merge and re-plan is logged twice: one `progress.md` line for the batch,
  written through its first ticket (`ticket-page T<N> progress "B<k> <event>"`), and a Progress entry in each of the
  batch's tickets' records (`ticket-page T<N> log Progress "B<k> <event>"`), so a fresh session resumes from Step 1.
- **After a merge**, for each ticket of the batch: the final Resolution, `ticket-page T<N> conclude --file
  <draft>` (no `--pending`), the draft being the batch agent's `.claude/work/T<E>-B<k>/conclusion-T<N>.md` (or the
  record's `## Conclusion` when the worktree is gone) with the PR and the merge commit in its Commit / PR line and
  anything that changed since the APPROVE (a rebase, a regeneration, a late decision); then `ticket-page T<N> status
  Committed <merge sha>`, which is refused without that final conclusion (T401). Then the batch worktree is removed
  once its records hold everything (`branching.md` → worktree removal).

Long external work (CI about an hour, a regeneration up to hours) is checked at an interval matched to its measured
duration, not polled every minute; agent completions arrive as notifications.

### Step 6: Timeline report (at a wave's end and after the last merge)

Per batch, from GitHub timestamps (record dates are days only): planned order and ETA against actual; implementation
(batch start to PR `createdAt`); CI (first check `startedAt` to last `completedAt`); regeneration (`generate` job);
waiting on the owner (`generate` `completedAt` to `publish` `startedAt`; last check to `mergedAt`); total. Probed
2026-12-01 (UTC timestamps): PR #179 checks 02:47:07-02:47:34, merged 02:55:38; run 46675408383 `generate` ended 15:21:59, `publish`
started 15:43:18 (21 min waiting on the owner). One `progress.md` line per batch, the table in the output.

## Output

The state table (batch, tickets, state, since, PR, run, next action), what started this session, each owner gate
with its command or link, the open owner decisions per batch, and the next ready batch. At the end, the timeline.

## Notes

- A fresh coordinating session per wave (`process-tiers.md`); it starts with Step 1, nothing else is carried over.
- First use: T107's B0-B5.
