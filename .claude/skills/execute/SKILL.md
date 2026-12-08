---
name: execute
description: Executes an implementation plan task-by-task with validation at every step. Use when you have a completed feature plan and want to implement it in one pass.
argument-hint: [path-to-plan, default .claude/work/<KEY>/plan.md] [--no-tracker] [--tracker-dry-run]
---

# Execute: Implement from Plan

## Plan to Execute

Read plan file: `$ARGUMENTS` (default `.claude/work/<KEY>/plan.md` in the ticket's worktree: a local working copy,
never committed).

## Execution Instructions

### 1. Read and Understand

- Check the branch first: you must be on the plan's **Branch / worktree** (`git branch --show-current`). If you
  aren't, `cd` into that worktree. If it doesn't exist, create it as in `plan-feature` Phase 0b. Never execute on a
  protected branch, nor on a branch whose kind doesn't match the plan (product work on an AI-layer branch or the
  reverse; `uv run .claude/hooks/change_kind.py --range origin/v9-develop...HEAD` reports it,
  `.claude/context/branching.md`; AIUE-193)
- **No plan file?** In a fresh worktree or on another machine the working copy isn't there (it is never committed).
  For a tracker ticket `T<N>`, read the published plan next to its record in the tracker checkout
  (`docs/*/T<N>-*/plan.md`; the record header cites its publish date and sha256) and copy it to
  `.claude/work/T<N>/plan.md`. Say in the report that the plan came from the record. No `plan.md` there, or no ticket:
  stop and ask for the plan (or run `plan-feature`)
- Read the ENTIRE plan carefully
- Read `CLAUDE.md` and every `.claude/context/` module the plan references
- Note the plan's **type** (physics / refactor / numerics / bug fix / Python-build) and whether default results
  are expected to change
- Understand all tasks and their dependencies
- Note the validation commands to run
- Review the testing strategy

### 1b. Iterate fast

Use the smallest check that can fail for each task: one case, two thread counts, the one yldot family the task touches. Run
the full matrix (the yldot tier, all thread counts, the bitwise checks) **once**, in step 4, and prefer CI for heavy
matrices (`.claude/context/testing.md` → Fast iteration). Reuse builds: one venv per build kind per worktree, rebuilt
only when sources changed. Before a run expected to take more than about 10 minutes in another environment (a
container, CI, a remote host), run the same command there at its smallest size first (one family, a two-id `--only`,
the tool's smallest or dry-run mode, or a single item; if it has none, say so in the report), so mount, path and
environment assumptions fail in a minute (AIUE-94: the first release run in
the Linux image failed after about 40 minutes because the container mounts only `tests/`).
Before a validation run longer than about 15 minutes, compare the smoke run's output with every expected outcome in
the plan: an outcome it contradicts or does not cover (a variant, a new negative control) is updated in the plan as a
divergence first (step 2d), and frozen expectations are re-frozen before the batch starts (T263: a two-hour batch ran
on an expected `impact.py diff` exit 0 that its smoke run had already contradicted).
When a validation run is expected to take more than about 30 minutes (an *assumed* estimate, or none, counts as
longer), start at once everything that does not depend on it (the serial bitwise check, writing the reviewer prompt,
the base check), within the free cores (other tickets' runs count, `process-tiers.md` → Session SOP). A duration
written into a plan, handoff or status is measured at the run's smallest size or marked *assumed*, and an *assumed*
duration never decides the order of the steps (T27: 2 h 15 min idle on the nightly tier while the serial check, assumed 1.5 h, took
272 s; T169: the mutation matrix used one core of 14 for two hours; T185). A re-estimated ETA of a
`regenerate-references.yml` dispatch follows `plan-feature` step 7's rule: CI child walls from `testing.md`, never a
ratio of host-preview child times (T300).
Before a local run of more than about an hour, check the machine for other sessions' builds and suites (`ps`,
`uptime`; other worktrees' fresh build logs), and log the load average at its start and end. A run that overlapped
other heavy jobs is judged per test against the plan's reference run (`plan-feature` step 7), not by its timeout
count (T224).

### 2. Execute Tasks in Order

For EACH task in "Step by Step Tasks":

#### a. Navigate to the task
- Identify the file and action required
- Read existing related files if modifying

#### b. Implement the task
- Follow the detailed specifications exactly
- Maintain consistency with existing code patterns
- Edit hand-written sources only, never generated files (`CLAUDE.md` → Hard rules)
- New variables: units, default and `#` description in the `.v` file; `+threadprivate` if written inside `pandf`
- Physics plans implement the approved spec exactly; do not alter equations or coefficients
- If the work shows that a skill, agent or hook should change, **don't** change it here. Note it for the execution
  report (`branching.md` → "Improving the AI layer while doing ticket work"). Updating `CLAUDE.md`/context
  facts that this change makes untrue is allowed, in its own commit with the trailer `AI-layer: code-facts`
- Text committed on a ticket branch (comments, `family.toml`, tool constants, answers) cites a merged commit or the
  content it depends on ("99d67398's Fortran"), never a branch sha: rebases and squash merges rewrite them (T14)

#### c. Verify as you go
- After each Fortran/`.v` change, rebuild (`pip install . -C "--build-option=--serial"`) and fix any error at
  its hand-written source (the form's module → Build errors and review checks)
- Run the task's VALIDATE command before moving on
- Before reporting a background job finished, read its exit status and the last lines of its log; never infer it
  from elapsed time or expected output. A plan's "no concurrent use" rule (a shared API budget, build or machine)
  counts the session's own background jobs, dry runs included (T162). A build helper never masks pip's exit status,
  and a build counts as done only by its `_build_info.json` sha (`testing.md` → Reuse builds; T299)

#### d. Ticket record (tracker tickets `T<N>`; `--no-tracker` skips it, `--tracker-dry-run` only shows it)
Each call (`ticket-page T<N> …`, i.e. `uv run .claude/skills/ticket-page/ticket_page.py --caller execute <command>
T<N> …` from the worktree) is one commit in the tracker checkout, outside the worktree; nothing is queued.
- At the start: `ticket-page T<N> status Executing`. Per task, nothing is logged; keep notes for the summary.
- A deviation from the plan or an unexpected finding: `ticket-page T<N> log "Findings and decisions" "Agent: …"`.
  An owner decision: the same with `Owner: … (source)`.
- If the plan has to change (an amendment), revise the working copy first (never commit it), then `log Progress
  "Plan amended: <why>"` and `ticket-page T<N> publish` (the record cites the new date and sha256). Then re-read
  every working document and code-facts passage written before the amendment (`pr-body.md`, `handoff.md`, context
  claims and the evidence they cite) and bring them in line before the review round (T145: the PR body still
  described the dropped cp39 legs; T217). An owner decision that changes what is tested (a new or changed override,
  set, family or mutation header, or another family's stored data) counts as an amendment for this re-read, with or
  without a published plan change: re-check also the release scope (the dispatch's `families`) and the PR body's
  `Default results:` / `Test criteria:` lines (T236).
- At the end (after step 4): `ticket-page T<N> progress "execute done: tasks <list>, commits <first>..<last>"` (one
  line for the epic's `progress.md`) and **one** `ticket-page T<N> log Progress "execute: tasks <list> done, commits
  <first>..<last>; <deviations or none>"`.
- Run in the ticket's explicit worktree (never an Agent `isolation: "worktree"` one, `branching.md` → Worktrees). If
  this skill runs as a subagent, it reports any `push failed` line a call printed (the commit is in the tracker
  checkout, and the next call pushes it).
- Run `validate` with `--ticket T<N>` (and `--no-tracker` / `--tracker-dry-run` if given), so its result is a
  `log Validation` entry in the same record.
- A failed ticket-page call never stops execution: note it in the report with its error verbatim.
- **A batch** `T<E>-B<k>` (`branching.md` → Batched PRs): every call above runs for each ticket it concerns, never
  for `T<E>`, except `progress`, written once for the batch through its first ticket; one commit per ticket in the plan's order, its subject ending `(tracker T<N>)`; `validate --ticket
  T<a>,T<b>,…`.

#### e. Owner questions and handovers (also without a ticket record)
- A probe that shows stored suite data is wrong (an INVALID reason, a manifest field, a release asset, a tolerance's
  provenance), even when no test outcome changes, is an owner question asked at once with AskUserQuestion: what is
  wrong, the whole class counted (every entry the same cause can reach), and where to fix it (this ticket, a new
  ticket). Never offer it as an optional follow-up (AIUE-241: imp7's stored `bbb.newapi` INVALID reason named a
  non-fatal remark; now AIUE-239).
- When the owner has delegated (they are away and said to move on), an owner stop point in the plan, or a question
  the bullet above asks at once, becomes a `Findings and decisions` entry `Agent: <decision> (options: …; precedent:
  …), for owner review`. Gated runs are not held for it, and the final summary lists it for the owner. A loosening
  (`Test criteria: loosened`), a reference publish, a force push and a merge still wait for the owner (T310: task 5's
  stop point, decided on T13, T16 and T169's precedent overnight and accepted by the owner the next day).
- Before a write to a shared system that derives fields from source data (a tier, an owner flag, a type), list the
  derived values next to the source text they came from (the dry run's output) and check them (T31: a Tier read as M
  from "Tier M or L" reached the tracker).
- Before an irreversible or shared step (a `regenerate-references.yml` dispatch, a publish, opening the PR), re-read
  the ticket's issue comments since the plan's publish date and the owner-decision records of the sibling tickets the
  plan names (their records' Findings and decisions, the memory index). A handover into this ticket (work another
  ticket moved here) amends the plan first (`ticket-page T<N> publish`), or goes to the owner if its precondition is not
  met (AIUE-240: AIUE-226's dispatch missed AIUE-224's handed-over `bbb.isphioffxy` update). Record the re-read in the
  Progress entry that logs the step: each sibling record's last commit and date (in the tracker checkout, `git log -1
  --format='%h %cs' -- 'docs/*/T<N>-*/record.md'`; a worktree-isolated session runs it as `cd <tracker checkout> &&
  git log …` in a command of its own, as `prime` Step 3 does) and the date of its latest Findings and decisions
  entry, or "none". A shared step without that line is not done (AIUE-253 repeated AIUE-240's miss; T41).
- After opening the PR (whoever opens it: this skill's runner, or `run-batches`' coordinator), check `gh pr view <n>
  -R holm10/UEDGE_v9_dev --json isDraft,statusCheckRollup`. If `isDraft` differs from what was asked, run `gh pr
  ready` (or `gh pr ready --undo` for a draft) or tell the owner. If no `pull_request` run and no `reference guard`
  check exist after about 5 min, report it as GitHub event lag (the merge stays blocked on the required guard until
  it runs); an empty commit or a close and reopen only with the owner's agreement (T212: `gh pr create --draft`
  opened #183 as not a draft, and its events came late; T363).
- Before a publishing `regenerate-references.yml` dispatch, list the variant ids that are new against the last
  preview replayed on a `--noopt` build (every id of a new family, every id added to an existing family since) and
  replay them: `tests/yldot/tools/variant_tolerances.py replay` from a `--noopt` venv against a host preview of the
  dispatched commit replays every SENSITIVE and EQSET variant of the families named, so read those ids' rows. Each
  entry beyond its tolerance is an owner question before the dispatch; the Progress entry that logs the dispatch
  names the replayed ids (T236: slab_fixrb2's `com.isnonog=1`, added after the new families' `--noopt` comparison,
  failed it only after yldot-data-v40 was published).
- A dispatch from a PR branch generates from the remote tip (`--ref <branch>`): `git ls-remote origin <branch>` must
  print the local tip that was validated (after a rebase, the owner's force push comes first), and the dispatch
  request names that sha (T16: the remote still held the pre-rebase tip). Auto mode refuses a publishing dispatch
  for an agent: at the owner's go, after the re-read above, give the owner the exact `gh workflow run
  regenerate-references.yml --repo holm10/UEDGE_v9_dev --ref <branch> -f families=… -f mode=… -f publish=true`
  command and wait for the run URL; then check the run's head sha (`gh run view <run> --json headSha`) against that
  tip (T306).
- After a publishing `regenerate-references.yml` dispatch from a PR branch, push nothing to the branch until its
  `publish` job is done (`testing.md` → `regenerate-references.yml`; T46). Push the data-only commit and the
  code-facts commit that adds the release's line to `testing.md` (Families) together, the code-facts one first or in
  the same push, so one CI round covers both (T22: a second round of about 40 min; T204). After the data commit, move
  the family's local preview `references/<f>.h5` (gitignored) out of the tree before running the tests:
  `fetch_data.py` refuses a regular file whose SHA-256 differs from the manifest (T21: 6 errors and 5 failures until
  it was moved).
- When a family's default results move on purpose, the mutation matrix runs on the trial generation's references (a
  local preview of the `yldot-generated` artifact, `testing.md` → `regenerate-references.yml`) before the publish
  approval. A gate question to the owner (G1-G4) lists, for every family of the mutation, its margin (`max_ratio`)
  next to a control run on the base, not only the verdicts (T169: G2 failed after two publishes, and the first
  question left out d_c's drop from 255.9 to 8.26 times `m_loc`; T199).
- A statistic that supports a loosening (`Test criteria: loosened`) or an owner decision gives its counts per
  condition: the natural one, as CI or a user runs it, apart from every perturbed one (a padded environment, a memory
  fill, a hash seed), and says which conditions produced the events (T192's "8 of 1101 runs" all came from runs with a
  padded environment, none from a natural one; T215).
- An `impact.py` run (`diff`, `switch` or `coverage`) on a throwaway commit or tag of the change (`--change REV`) is
  redone on a new one after any fix to the tool or to `tests/yldot` during review: the change's Fortran cherry-picked
  onto the fix commit, since every mode refuses a REV whose `tests/yldot` differs from the working tree's
  (`make_references.check_tree`: "tests/yldot differs from <sha> (references/ excepted)"). Plan each re-run at
  300-700 s, by load and `--jobs` (T344: new tags `t344-r2-*`, 301-697 s at `--jobs` 10 or 6; T351).

### 3. Implement Testing Strategy

After completing implementation tasks:

- Run the case-level checks the plan lists (input decks, `bbb.exmain()` convergence, `checkbal()`)
- Run the OpenMP check (the AIUE-8 test flow, `validate` step 4) if the plan calls for it
- Add any test or example artefacts the plan specifies. Regression cases live in `tests/yldot`
  (families and variants; a new `+input` switch gets its variant as
  `.claude/context/physics-workflow.md` → A new switch in the yldot suite says). Do not invent a new test location,
  and never edit a tolerance, override or manifest to make a test pass (AIUE-9 decision 23). A deck change after
  intake updates the family's `[source] input_changes` (or `[reference_state] origin`) in `family.toml` in the same
  commit (T21: code review caught a stale one)
- Round-off tolerances: an owner answer on `measure_roundoff.py` items goes into its `OWNER_ANSWERS` and
  `OWNER_ITEMS_ANSWERED`, never into `tests/yldot/tolerances.toml` by hand, which `analyze --write` regenerates
  (T14). Before the review, `analyze --write` into scratch copies of `families/` and `tolerances.toml`
  (`--families`, `--toml`) must reproduce the committed `tolerances.toml` and every `sigma.h5` byte for byte (exit
  3, items raised, is normal), and again after every rebase that merges `tolerances.toml` or a `sigma.h5`, over the
  base's input set (the last analyze input a sibling recorded) with this branch's collections (T306). The record
  names the input directory of the current collections (`analyze input: <path>`), updated whenever the states are
  regenerated, so a later rebase reruns on that set (T16: a rerun on the collections from before a regeneration
  raised 530 items, not 528)
- Tooling: before the review gate, break each rule the tool applies to data once (a one-line mutation), confirm a
  test fails, and restore it; list the mutations in the handoff note (T32: 3 of 9 one-rule mutations survived T6's
  first selftest). A mutation that cannot change behaviour (an equivalent one, e.g. `match` → `search` on a
  `^`-anchored regex) is replaced by one that can, not reported as a test gap (T18; T172). Where the rule reads a set
  of files, mutate the set (one package, one kind of file, the top directory only) and the read (a prefix, the first
  line) as well, with fixtures that span two packages and hold several-line sources of one size (T27: its scenarios
  passed eight, then three wrong versions of `setup.py`; T186)
- Probe and helper scripts: one that diffs against stored data names its baseline ref (`origin/v9-develop` or the base
  sha), never "installed", since the branch's data commit changes what is installed; one that makes a temporary
  worktree sets a `trap … EXIT` before creating it that runs `git worktree remove --force` (a plain remove fails on a
  dirty worktree), which runs also when `set -e` stops the script; one that starts harness
  children has a `__main__` guard (`.claude/context/uedge-gotchas.md` → Test tooling) (T24: one slip of each; T209)

### 3b. Update the AI-layer facts

Before validating, bring the AI layer's description of the code up to date (`.claude/context/branching.md`):

1. Work through the plan's **AI-layer facts affected** list.
2. Run `uv run .claude/hooks/check_context_refs.py --changed origin/v9-develop`. Apply `--fix` for moved line numbers. Rewrite stale claims after re-reading the code. Lock with
   `--update` only once each claim has been checked. Check each move marked `check it` (a citation moved by a nearby
   reference's shift) in the doc diff. A citation followed by `at <sha>` states what a past commit held: the check
   skips it, and it is never moved by hand (T107-B0 I1-m1: a hand move by the known shift made one false; T392).
3. New or changed model, switch or default → update the row in `.claude/context/physics-models.md`. New file,
   package or build step → update `.claude/context/architecture.md` (and `CLAUDE.md` if a rule or gotcha changed).
   When the change removes a CI job, step or tool, also grep `CLAUDE.md` and `.claude/context/` for the names it
   installed or ran (packages, tools, step names), not only for the file's path: the drift check sees cited
   `file:line`s, not prose about a removed step (AIUE-204: "CI installs flake8" outlived its job).
   Each run-time or result claim written into `CLAUDE.md` or `.claude/context/` cites its evidence: a probe, a run id
   or a file:line. A claim taken from a ticket description or an earlier run that this ticket did not re-check says
   so (presumed, with its source), as `plan-feature` step 7 requires of plans (AIUE-216).
   Before a fact about git history, data or code goes into a context module, a ticket record or a data entry's text
   (a change-log `summary`, a reason), run the command that checks it (`git merge-base --is-ancestor`, `git log
   <a>..<b>`, `git diff <a> <b>`, a grep) and keep that command, or its output, in the probe or the entry (T159-B3:
   "every commit after the merge base is in HEAD" was false for 112, and a `summary` described one commit, not the
   difference between its snapshots; both found only in review; T371).
4. Commit these separately with the trailer `AI-layer: code-facts`. Only `CLAUDE.md` and `.claude/context/` may
   change this way. Skills, agents and hooks never change on a ticket branch.
   Commit the code-facts change before step 4's builds: `serial_check.py` refuses builds older than HEAD, so any
   later commit, docs or a comment included, means a rebuild and a re-run (AIUE-181, twice).

### 4. Run Validation Commands

Run the `validate` skill with the yldot tier the plan names, then any feature-specific commands from the plan:

```bash
# Run each command exactly as specified in plan
```

Start the steps that do not depend on a long run at once, as step 1b says (T185).

A CI job that is red for an expected reason is still read in full: list every FAILED or ERROR line (`grep -E
'FAILED|ERROR'` in the job log) and account for each one. An expected failure explains only its own test (AIUE-213:
a 900 s timeout hid behind an expected `test_locality_everywhere` failure for three runs). An accounting of red jobs
names the jobs still running and is final only when none is (T22: two `common` jobs failed after "every failure
accounted for"; T204). Per-test times compared across runs come from one CPU model; the nightly legs print it, the
PR tier does not (T220 first compared an EPYC 7763 leg with a Xeon 6975P-C one; T227).

If any command fails:
- Fix the issue (never loosen tolerances or skip suites)
- Re-run the command
- Continue only when it passes

A fix made after the implementation APPROVE, because a CI run on the PR failed or an owner decided a change, is not a
MINOR: it gets a verification round on its diff, as step 3 of the Adversarial review loop in `end-to-end-feature`
requires, before the PR is marked ready (AIUE-236: two matrix changes merged unreviewed in AIUE-104).

### 5. Final Verification

Before completing:

- ✅ All tasks from plan completed
- ✅ Each Testing-strategy item of the plan run, by name; after a rule or code rewrite, every planned test the rewrite
  can affect ran again on the final text, not only the one that failed (T327: the Step 6 dry run and the final
  negative rehearsal ran only after the PR opened)
- ✅ Validate gate green, the yldot suite included (refactor: the yldot suite unchanged; physics: only documented cases moved)
- ✅ All validation commands pass
- ✅ Code follows project conventions
- ✅ Documentation added/updated as needed
- ✅ AI-layer facts updated and the drift check is clean (step 3b)

### 5b. Handoff note

Before reporting, write `.claude/work/<KEY>/handoff.md` (≤60 lines, never committed): state (what works, what is red),
branch and tip sha, tasks done, each Testing-strategy item with its result or "not run: <why>" (the reviewer prompt
carries this list), open items, how to verify (exact commands, the venv/build to use). Review fixes are
done by a fresh agent from this note, not by resuming this one (`.claude/context/process-tiers.md` → Fresh fixer).

### 6. Adversarial review

The work is not done until a fresh `uedge-reviewer` has approved it: run the **Adversarial review loop** in `.claude/skills/end-to-end-feature/SKILL.md` with `stage: implementation`
(`end-to-end-feature` does this as its Step 3b). Run the tier check against the diff first (`process-tiers.md`). If you can't spawn a reviewer, say so in the report and hand the
caller the ready-to-use reviewer prompt that loop describes. Rounds 2+ are verification rounds on the fix diff;
MINORs alone never start a round.

A ticket run as `plan-feature` → `execute`, not through `end-to-end-feature`, also owns that skill's Step 5 (Learn):
run `execution-report` and `system-review` before the worktree is removed, while `.claude/work/<KEY>/` still holds
the plan; for an S ticket only when the run diverged (`branching.md` → worktree removal).

## Output Report

Provide summary (and the ticket record's status: its path `docs/<epic>/T<N>-<slug>/record.md` in the tracker, and any
`push failed` line):

### Completed Tasks
- List of all tasks completed
- Files created (with paths)
- Files modified (with paths)

### Checks Run
- Case-level checks and results (convergence, balances)
- OpenMP flow verdicts (if applicable; on macOS against the base's)
- Default-results status: unchanged / changed as documented (list moved cases, with the yldot `<family>:<id>`s)

### Validation Results
```bash
# Output from each validation command
```

### Ready for Commit
- Confirm all changes are complete
- Confirm all validations pass
- Ready for the `commit` skill (and for the adversarial review, step 6, if it hasn't run)

## Notes

- If you encounter issues not addressed in the plan, document them
- If you need to deviate from the plan, explain why
- If tests fail, fix implementation until they pass
- Don't skip validation steps
