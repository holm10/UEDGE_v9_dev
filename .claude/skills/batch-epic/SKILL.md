---
name: batch-epic
description: Groups an epic's open tickets into batches, one PR each, by the source files a fix touches and the yldot reference families it moves, so that an epic pays one CI cycle and one reference regeneration per batch instead of per ticket. Surveys every open sub-issue (read-only agents, spot-checked), groups and orders the batches into waves, has the grouping checked by a uedge-reviewer round, asks the owner to approve it, and records it as a `## Batches` section in the epic's breakdown.md in the tracker named by .claude/tracker.toml, a progress.md line, a comment on the epic, and an entry in each ticket's record. Use on an epic whose tickets were filed or gathered after the fact (a collection epic such as T107), or again when an epic's open tickets or owner decisions change. spec uses its grouping rules (Steps 3-4) when it slices a PRD.
argument-hint: "T<E> [--tickets T<a>,T<b>,...] [--tracker-dry-run] [--no-tracker] [--tracker-dir <dir>]"
---

# /batch-epic: group an epic's tickets into batched PRs

One PR per ticket makes every ticket pay a CI cycle (about an hour) and, when it moves stored results, a
`regenerate-references.yml` run (27 min to about 4 h), with reference releases serialised. A **batch** is one branch,
one PR with one commit per ticket, one regeneration and one CI cycle (`.claude/context/branching.md` → Batched PRs).
This skill decides the batches; running them is T338's (until it lands, by hand under that rule). The worked example
is T107's `## Batches` (tracker `docs/T107-fix-boundary-condition-bugs-and-inconsis/breakdown.md`, 2026-12-01).

## Configuration

As `spec` → Configuration: the tracker `<o>/<r>` and Project `<P>` from `.claude/tracker.toml` (never written out
here), the tracker checkout `<T>`, the epic directory `docs/T<E>-<slug>/`. Every write to `<T>` follows `spec` →
**Tracker writes**; records are written with `ticket-page` (`uv run .claude/skills/ticket-page/ticket_page.py --caller
batch-epic <command> T<N> …`). Local working copy: `.claude/work/T<E>/batching.md` (gitignored, never committed).

## Input

- `T<E>`: the epic (`t<E>`, `#<E>` and a bare number are the same key). Not an epic (`issueType`): stop and say so.
- `--tickets T<a>,T<b>,…`: survey and place only these (new tickets, or ones whose scope or decision changed); the
  rest of an existing `## Batches` stays as it is.
- `--tracker-dry-run`: write nothing to the tracker or GitHub; print each write as the command it would run (the
  files under the session scratchpad). `--no-tracker`: stop after Step 5 with the local working copy. `--tracker-dir`:
  as in `spec`.

## Process

### Step 1: Load

1. `gh issue view <E> -R <o>/<r> --json number,title,body,state,issueType,labels,comments`.
2. The open sub-issues: `gh api repos/<o>/<r>/issues/<E>/sub_issues --paginate --jq '.[] | select(.state=="open") |
   [.number, .title] | @tsv'`, and their Status and Tier from `gh project item-list <P> --owner <o> --format json
   --limit 1000`.
3. In `<T>` (pulled as **Tracker writes** says, nothing written): `breakdown.md` (an existing `## Batches`), each
   ticket's `record.md` (Ticket section, Findings and decisions) and its `plan.md` or `rca.md`.
4. The survey's base: `git rev-parse --short origin/v9-develop` after `git fetch origin`. Every `file:line` of the
   survey is at that sha.

**A re-run** revises the existing section. A ticket in a batch whose PR is open or merged keeps that batch (a ticket
that missed it joins the next batch on the same families); a closed ticket leaves the tables, with a line saying why.

### Step 2: Survey (read-only)

At most 3 `research-agent` agents (sonnet), about a third of the tickets each, in the background
(`process-tiers.md` → Session SOP: they count against the 3). Each gets: its ticket numbers, the sha, the row schema
below, and where to look: the ticket's record and plan, the code (`bbb/pandf_boundary.m`, the other `pandf*` files,
`bbb/odesetup.m`, …), and the yldot inputs: each family's deck `tests/yldot/families/<f>/input.py` and
`family.toml`, `tests/yldot/combinations.toml` (a set's `families` defaults to the five small ones),
`tests/yldot/overrides.toml`, and `tests/yldot/references/<f>.manifest.json` (which variants and sets are stored, and
their class). One row per ticket:

| Column | Content |
|---|---|
| T | the ticket |
| Locus | `file:line` at the sha and the routine a fix touches |
| State | actionable / owner decision (the question, in one line) / unreachable (the guard's `file:line`) / blocked by #M |
| Tier | S, M or L from `change_kind.py`'s `HIGH_RISK` and `FORTRAN` patterns on those files (`process-tiers.md`) |
| Default moves | the families whose default result a fix changes, with the deck line that takes the branch, or "no" |
| Regenerates | the families regenerated in full, or the named sets and variants, each with its evidence |

**Spot checks.** The coordinator re-reads, in the main session, every "default moves" claim and every "unreachable"
claim (the code line and the deck line), and corrects the row. The survey section then says which tickets were
spot-checked and that the rest is the agents' reading, not runs (T107: T110, T112, T117, T130 and T134 checked, and
T134's claim that it moves large_dd2c and imp7 did not hold).

An owner-decision ticket is surveyed for its likely outcomes (each option's families) and batched by them, labelled
"joins when decided". Write the survey table to the working copy.

### Step 3: Group

The cost is the regeneration, not the code. A fix that moves a family's default regenerates every entry of that
family, and an `--only` dispatch on an owner family still re-runs its default and its stored variant locality
patterns (`.claude/context/testing.md` → `regenerate-references.yml`, AIUE-242), so a variant-only move on an owner
family is expensive too. The rules, in this order:

1. **Unreachable tickets** are listed to be closed (with the guard's line), not batched.
2. **Pairs stay together:** tickets on the same lines, the same `if`-chain or the same loop. List each pair and its
   reason.
3. **Same families, same batch:** every ticket that moves a family (default or entries) goes in the batch that
   regenerates that family. A ticket whose families (or pair partner) sit in two batches is a conflict, never placed
   silently: merge the two batches, or keep them apart, ordered by Rule 7, with the ticket in one of them and the cost
   named (the shared families regenerated twice; T107 kept B1 and B2 apart that way, both regenerating large_dd2c
   and d_mols). Which one is the owner's choice at Step 5.
4. **Nothing moves:** tickets that move no stored result form one batch (its evidence is the serial bitwise check,
   `validate` step 5). It runs beside any other.
5. **Every family last:** a change that moves every family goes in the last batch.
6. **Size:** a batch takes its highest ticket's tier (`process-tiers.md`) and its plan must fit that tier's budget (L:
   up to 500 lines with a reason). A batch that would not splits along files or families. Two batches that share
   families may be kept apart to keep each review reviewable; say what that costs (one more regeneration of the
   shared families).
7. **Concurrent batches are disjoint** in source files and in regenerated families. Batches that share either are
   ordered: the later one rebases and regenerates on top of the earlier one's merge. A shared AI-layer file only
   (`boundary-conditions.md`'s line locks, `refs.lock.json`) is a mechanical conflict resolved at rebase, not a
   reason to order.

Name the batches `B0`, `B1`, … (B0 the no-move batch, if any), each with a short slug.

### Step 4: Order

- Every batch branches off `v9-develop`, never off another batch (no stacking). A wave is the set of batches that can
  run at once (Rule 7).
- The longest regeneration goes first: owner families (imp7, large_dd2c, dnull_imp2, the sf families) before the
  small ones, with ETAs from the measured child times in `testing.md` → `regenerate-references.yml`, not from variant
  counts. The no-move batch fills the gaps.
- Reference releases are serialised (`yldot-data-release`: one running, one pending; a third queued publish cancels
  the pending one): no more than two batches' publishes queued at a time.
- Owner decisions on the critical path come first: list the open decisions per batch, the earliest batch's first.

Write the batches and the order to the working copy in the shape of `## Batches` (Step 6).

### Step 5: Gate

1. One `uedge-reviewer` round (`model: sonnet`) on the working copy, with the sha and this checklist: each "default
   moves", "regenerates" and "unreachable" claim against its code and deck lines; each rule of Step 3 (pairs kept,
   no ticket in two batches, concurrent batches disjoint in files and families); the order against Step 4. Round 2
   only for an open BLOCKER or MAJOR, as a verification round (`process-tiers.md`); minors are fixed or declined in a
   line.
2. **The owner approves.** AskUserQuestion with the batch table (batch, tickets, families regenerated, runs beside,
   wave) and the open owner decisions per batch; the owner may move tickets or merge batches (re-check Rule 7 after
   each change). Without an owner to ask, stop here with the working copy and say so. Nothing is written to the
   tracker before the owner's yes.

### Step 6: Record (after the owner's yes)

1. One tracker commit (**Tracker writes**, `T<E> batch-epic: Batches (<n> batches)`) of:
   - `breakdown.md`: the `## Batches` section after the tickets (a re-run replaces it), with a dated line saying who
     asked and when, then: **Survey** (sha, agents, spot checks), **Principle** (Step 3's first paragraph),
     `### Survey per ticket` (the table of Step 2), `### The batches` (Batch, Tickets, Regenerates, Runs beside,
     Wave, Branch `feature/v9-T<E>-B<k>-<slug>`), the pairs, `### Order (staggered)`, `### Rules for a batch that
     moves results` (as T107's: the plan names the entries each ticket moves; local attribution per commit; the
     regeneration runs on the batch's final code, and a decision that arrives after its batch has dispatched moves
     the ticket to the next batch on the same families), `### Findings from the survey`, `### Decisions` (owner,
     with source).
   - `progress.md`: one line `- <date> T<E> (batch-epic): batched <n> open tickets into B0-B<k> (breakdown.md,
     Batches)`.
2. `gh issue comment <E> -R <o>/<r> --body-file <file>`: the batch table and the path of the section.
3. Per batched ticket: `uv run .claude/skills/ticket-page/ticket_page.py --caller batch-epic log T<N> "Findings and
   decisions" "Owner: batch B<k> of T<E> (branch feature/v9-T<E>-B<k>-<slug>), approved <date>; see breakdown.md,
   Batches"`. A ticket without a record gets `ticket-page create T<N>` first. A failed call never stops the run: report
   it verbatim (a re-run writes only what is missing).

## Output

The batch table (batch, tickets, tier, families, runs beside, wave, branch), the tickets to close, the open owner
decisions per batch, the reviewer's verdict, and what was written (the tracker commit, the comment, the record
entries) or, with `--tracker-dry-run`, the commands. Next: run the batches (T338's `run-batches`; until then, by hand
as `branching.md` → Batched PRs says), the first wave's first.

## Notes

- A survey row is a prediction. Each batch's plan names, per ticket, the entries expected to move, and `validate`
  checks exactly those.
- Use it on a planned epic too: `spec` applies Steps 3-4 to its new tickets; run this skill before the first wave
  when `spec` marked the batches provisional (families unknown before planning).
