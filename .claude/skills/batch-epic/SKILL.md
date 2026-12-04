---
name: batch-epic
description: Groups an epic's open tickets into batches, one PR each, by the source files a fix touches and the yldot reference families it moves, so that an epic pays one CI cycle and one reference regeneration per batch instead of per ticket. Surveys every open sub-issue (read-only agents, spot-checked), groups and orders the batches into waves, has the grouping checked by a uedge-reviewer round, asks the owner to approve it, and records it as a `## Batches` section in the epic's breakdown.md in the tracker named by .claude/tracker.toml, a progress.md line, a comment on the epic, and an entry in each ticket's record. Use on an epic whose tickets were filed or gathered after the fact (a collection epic such as T107), or again when an epic's open tickets or owner decisions change. spec uses its grouping rules (Steps 3-4) when it slices a PRD.
argument-hint: "T<E> [--tickets T<a>,T<b>,...] [--tracker-dry-run] [--no-tracker] [--tracker-dir <dir>]"
---

# /batch-epic: group an epic's tickets into batched PRs

One PR per ticket makes every ticket pay a CI cycle (about an hour) and, when it moves stored results, a
`regenerate-references.yml` run (minutes on a small family, hours on an owner family: an `--only` dispatch on d_c,
large_dd2c and imp7 took 316 min, `testing.md` → `regenerate-references.yml`), with reference releases serialised. A **batch** is one branch,
one PR with one commit per ticket, one regeneration and one CI cycle (`.claude/context/branching.md` → Batched PRs).
This skill decides the batches; `run-batches` runs them. The worked example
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
   --limit 1000` (sub-issues labelled with `[tracker.uetools].label` take their Status and Tier from that table's Project, listed the same way; the item Project 1's auto-add gives them is ignored).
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
| Region | every region the fix edits: file, routine and line range (`bbb/pandf_boundary.m` `owall_boundary` 2468-2490); Rule 9 compares these |
| State | actionable / owner decision (the question in one line, each option, and the recommended one) / unreachable (the guard's `file:line`) / blocked by #M |
| Tier | S, M or L from `change_kind.py`'s `HIGH_RISK` and `FORTRAN` patterns on those files (`process-tiers.md`) |
| Default moves | the families whose default result a fix changes, with the deck line that takes the branch, or "no" |
| Regenerates | per family: `full` (its default moves) or `entries` (named sets and variants, or a count), or `locality`, each with its evidence; for an owner decision, one entry per option. Families the survey can't name ("up to 17", "maybe") are listed conservatively and marked *to confirm at plan* |

**Owner families** are those whose manifest names release assets (`manifest.owner_family`); list them from the
checkout root with `python3 -c "import os,sys; sys.path.insert(0,'tests'); from yldot.harness import manifest;
print(' '.join(f for f in sorted(os.listdir('tests/yldot/families')) if manifest.owner_family(f)))"` (2026-12-01:
dnbot_d, dnull_imp2, imp7, large_dd2c and the seven sf families). The others are **small families**.

**Spot checks.** The coordinator re-reads, in the main session, every "default moves" claim and every "unreachable"
claim (the code line and the deck line), and corrects the row. The survey section then says which tickets were
spot-checked and that the rest is the agents' reading, not runs (T107: T110, T112, T117, T130 and T134 checked, and
T134's claim that it moves large_dd2c and imp7 did not hold). Write the survey table to the working copy.

### Step 3: Group

The cost is the regeneration, not the code. A fix that moves a family's default regenerates every entry of that
family, and an `--only` dispatch on an owner family still re-runs its default and its stored variant locality
patterns (`.claude/context/testing.md` → `regenerate-references.yml`, AIUE-242): any move on an owner family costs
about a full regeneration of it (hours: imp7's 22 children took 18549 s in that run), while entries on a small family
are cheap. So the batches are built
around the owner families, and the rest rides along. Apply these steps in order, and write each step's result to the
working copy:

1. **Close.** Unreachable tickets are listed to be closed (with the guard's line), not batched.
2. **Undecided tickets** are placed by their recommended option (from the record, else the survey's recommendation,
   marked as the agent's), never by the union of the options. Note where each other option would put the ticket; the
   owner sees both at Step 5, and a decision that picks another option moves the ticket (`--tickets` re-run).
3. **Units, per class.** First split the tickets by `change_kind.py` class: **product** (a ticket branch) and
   **process** (skills, agents, hooks, settings, context: an AI-layer branch, `feature/v9-ai-*`). Each branch refuses
   the other class's files, so a batch holds one class, and the rules below group each class on its own (a process
   batch moves no family). A ticket whose scope names both is split into two tickets, one per class (`spec` Step 2);
   a product ticket whose scope leaves process text stale (a skill, agent or hook its branch may not edit; T361:
   T358 and T359 needed T366) gets an `ai-layer` follow-up ticket, batched by rule 9 (owner, 2026-12-03, T361 Q1
   (a)). Then: tickets that edit the same region (the same lines, `if`-chain or loop) form one unit, which moves as
   one: its families are the union of its tickets'. List each unit and its reason. A decided ticket whose partner is
   undecided waits with it, unless the owner splits them at Step 5.
4. **Every family, last.** Units that move every family or nearly (every owner family and at least half the small
   ones; or that turn EXCLUDED entries into stored ones across families) form the last batch, and only they. A unit with fewer
   families stays in an earlier batch, although the last batch regenerates its families again: its fix should not
   wait for the slowest decisions (name the cost).
5. **Owner-family batches.** Of the other units, those that move an owner family (its default or entries) are merged
   transitively on shared owner families: two units that move the same owner family are in the same batch. Each
   owner family is then regenerated by one batch (plus the last). Two kinds of move don't merge here, and ride along
   in rule 6 instead: a locality-only move, and families the survey could not name (*to confirm at plan*), which are
   placed by their named families only. If the plan finds them outside the batch, the ticket moves (`--tickets`
   re-run).
6. **Ride-along.** A unit that moves only small families, or only locality patterns, joins a batch of Step 5 that
   already regenerates all of its families (T107: T291's locality move rode in B2, which regenerates large_dd2c and
   the sf families anyway). Where several batches would do, it joins the one that regenerates the fewest owner
   families (the cheaper, earlier one). The units left group by their small families (union-find on shared
   families, as in Step 5). A unit that names no family at all goes in its own *provisional* batch, placed when its
   plan names them.
7. **Nothing moves.** Units that move no stored result form one batch per class: `B0` for product units (its
   evidence is the serial bitwise check, `validate` step 5), and one AI-layer batch for process units (its evidence
   is the hook tests and the drift check; branch `feature/v9-ai-T<E>-B<k>-<slug>`, owner, 2026-12-03, T361 Q5 (a)).
8. **Size.** A batch takes its highest ticket's tier (`process-tiers.md`), and its plan must fit that tier's budget
   (L: up to 500 lines with a reason); as a guide, about 12 tickets. A batch over it splits along regions, choosing
   the cut that adds the fewest owner-family regenerations: peel off the units that share the fewest owner families
   with the rest, and keep the units that move the most owner families together (T107 peeled its hydrogen-wall
   tickets, B1, off the impurity batch, B2: they share only large_dd2c, regenerated once more). The parts are
   ordered (Rule 9). The draft shows the split, with the merged alternative and the regeneration it would save; the
   owner chooses at Step 5. A merge proposed to save a regeneration is shown the same way.
9. **Concurrent batches are disjoint** in edited regions and in regenerated families (any entry of the same
   manifest). Same file, different regions is not an overlap: the conflict is mechanical (line numbers, the line
   locks of `boundary-conditions.md` and `refs.lock.json`) and is resolved at rebase. Batches that share a region or a
   family are ordered: the later one rebases onto the earlier one's merge and regenerates on top of it. B0 runs beside
   any batch it shares no region with. An AI-layer batch that holds a product ticket's process follow-up is ordered
   after that ticket's batch (it describes the merged code); one that shares no paragraph with a running batch runs
   beside it.

Name the batches `B0`, `B1`, … with a short slug each.

### Step 4: Order

- Every batch branches off `v9-develop`, never off another batch (no stacking). A wave is the set of batches that can
  run at once (Rule 9). An ordered batch may be planned, implemented and validated locally while the one before it is
  in CI or regeneration; it dispatches its own regeneration only after that one merges.
- The longest regeneration goes first among the batches whose owner decisions are made (or will be before its
  implementation ends): owner-family batches before small-family ones, with ETAs from the measured child times in
  `testing.md` → `regenerate-references.yml`, not from variant counts. A batch still waiting on decisions doesn't hold
  the others back; B0 fills the gaps.
- Reference releases are serialised (`yldot-data-release`: one running, one pending; a third queued publish cancels
  the pending one): no more than two batches' publishes queued at a time.
- Owner decisions on the critical path come first: list the open decisions per batch, the earliest batch's first.

Write the batches and the order to the working copy in the shape of `## Batches` (Step 6).

### Step 5: Gate

1. One `uedge-reviewer` round (`model: sonnet`, `stage: plan`: the batching is the epic's plan) on the working copy,
   with the sha and this checklist: each "default moves", "regenerates" and "unreachable" claim against its code and
   deck lines; each step of Step 3 (the close list, units kept whole, undecided tickets by their recommended option,
   only every-family units in the last batch, B0 holding only no-move units, each batch one `change_kind.py` class
   with its branch form, no ticket in two batches, each batch's
   tier, concurrent batches disjoint in regions and families, every split or merge named as an owner question); the
   order against Step 4. Round 2
   only for an open BLOCKER or MAJOR, as a verification round (`process-tiers.md`); minors are fixed or declined in a
   line.
2. **The owner approves.** AskUserQuestion with the batch table (batch, tickets, families regenerated, runs beside,
   wave) and the open owner decisions per batch; the owner may move tickets or merge batches (re-check Step 3's
   rule 9 after each change). Without an owner to ask, stop here with the working copy and say so. Nothing is written to the
   tracker before the owner's yes.

### Step 6: Record (after the owner's yes)

1. One tracker commit (**Tracker writes**, `T<E> batch-epic: Batches (<n> batches)`) of:
   - `breakdown.md`: the `## Batches` section after the tickets (a re-run replaces it), with a dated line saying who
     asked and when, then: **Survey** (sha, agents, spot checks), **Principle** (Step 3's first paragraph),
     `### Survey per ticket` (the table of Step 2), `### The batches` (Batch, Tickets, Regenerates, Runs beside,
     Wave, Branch `feature/v9-T<E>-B<k>-<slug>`, or `feature/v9-ai-T<E>-B<k>-<slug>` for an AI-layer batch), the units of Step 3 rule 3 (T107: "Pairs kept together"), `### Order (staggered)`, `### Rules for a batch that
     moves results` (as T107's: the plan names the entries each ticket moves; local attribution per commit; the
     regeneration runs on the batch's final code, and a decision that arrives after its batch has dispatched moves
     the ticket to the next batch on the same families), `### Findings from the survey`, `### Decisions` (owner,
     with source).
   - `progress.md`: one line `- <date> T<E> (batch-epic): batched <n> open tickets into B0-B<k> (breakdown.md,
     Batches)`.
2. `gh issue comment <E> -R <o>/<r> --body-file <file>`: the batch table and the path of the section.
3. Per batched ticket: `uv run .claude/skills/ticket-page/ticket_page.py --caller batch-epic log T<N> "Findings and
   decisions" "Owner: batch B<k> of T<E> (branch <the batch's Branch column>), approved <date>; see breakdown.md,
   Batches"`. A ticket without a record gets `ticket-page create T<N>` first. A failed call never stops the run: report
   it verbatim (a re-run writes only what is missing).

## Output

The batch table (batch, tickets, tier, families, runs beside, wave, branch), the tickets to close, the open owner
decisions per batch, the reviewer's verdict, and what was written (the tracker commit, the comment, the record
entries) or, with `--tracker-dry-run`, the commands. Next: `run-batches T<E>`, which runs the batches in this
order.

## Notes

- A survey row is a prediction. Each batch's plan names, per ticket, the entries expected to move, and `validate`
  checks exactly those.
- Use it on a planned epic too: `spec` applies Steps 3-4 to its new tickets; run this skill before the first wave
  when `spec` marked the batches provisional (families unknown before planning).
