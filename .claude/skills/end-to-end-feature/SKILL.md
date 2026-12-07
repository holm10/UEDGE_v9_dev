---
name: end-to-end-feature
description: Autonomously develops a complete feature or tracker ticket from priming through planning, execution, an adversarial uedge-reviewer gate, and commit by chaining the core PIV-loop skills. Use when you want a full hands-off feature build from a single description or ticket key.
argument-hint: [ticket-key or feature-description] [--no-tracker] [--tracker-dry-run]
---

# End-to-End Feature Development

**Feature Description**: $ARGUMENTS

This skill chains the core PIV-loop skills for autonomous feature development, with an independent adversarial
review (`uedge-reviewer`) that a ticket must pass before it counts as done. Never run it on
`v9-develop`/`v9-main` or on the legacy shared AI-layer branch `v9-agentic`. It runs on the ticket's own branch and
worktree, which `plan-feature` creates in its Phase 0b (`.claude/context/branching.md`): `feature/v9-T<N>-<slug>` for
product work, or `feature/v9-ai-<slug>` for a ticket labelled `ai-layer` (T29). `change_kind.py` keeps product files
off an AI-layer branch.
After Step 1, `cd` into that worktree and stay there for every later step.

**Ticket input.** For a tracker key `T<N>`, take the scope and acceptance criteria from the `## Ticket` section of
its `record.md` in the tracker (the ticket as filed by `spec`) and from the issue (`gh issue view <N> -R
<owner>/<repo> --json number,title,body,state,issueType,labels,comments`, owner and repo from `.claude/tracker.toml`;
never `--comments` alone, `prime` Step 0, T35). The acceptance criteria are what the reviewer
checks against, so quote them verbatim. **A batch** `T<E>-B<k>` (from `run-batches`): the same for each of its
tickets; one plan, one commit per ticket, one review loop on the batch's whole diff, and every record step of this
skill and of the loop runs for each ticket, except `progress`, written once for the batch through its first ticket
(`branching.md` → Batched PRs).

**Working documents.** The plan, the probe scripts it cites (`probes/`), the review reports and responses,
validation records, the execution report and the system review are written to the ticket's working folder
`<worktree>/.claude/work/<KEY>/` and never committed (`.claude/context/branching.md`). What must last goes to the
ticket's record at the milestones below. The folder goes with the worktree; the record is in the tracker checkout,
outside it, so removing a worktree loses no entry.

**Worktrees and subagents.** The ticket's worktree is always an explicit one (`git worktree add … ../uedge-wt/<KEY>`,
`plan-feature` Phase 0b), never the Agent tool's `isolation: "worktree"`, which is removed automatically and takes the
working folder with it (`branching.md` → Worktrees). When this skill runs as a subagent (one per ticket, tickets in
parallel), the caller creates the worktree and passes its path. The subagent's report names any `push failed` line a
`ticket-page` call printed (the commit is in the tracker checkout; the next call pushes it).

**No ticket record** (no tracker key, or `--no-tracker`): nothing reaches a record, so the PR description is the
lasting record. Collect for it what the record would get: the plan's summary, each review round's verdict, counts, one line per
finding and the response, the validate report block, and the criteria not independently verified.

**Ticket record.** For a tracker key `T<N>`, the run keeps the ticket's record through the `ticket-page` skill
(`uv run .claude/skills/ticket-page/ticket_page.py --caller <skill> <command> T<N> …`, run from the worktree): the
issue plus `docs/<epic>/T<N>-<slug>/record.md` in the tracker, which `spec` created when it filed the ticket.
`plan-feature` publishes `plan.md` next to it (creating the record only if the ticket has none), and entries are
written only at milestones: the end of `execute`, each `validate` run, each closed review round, an escalation or
owner decision, and the end of the ticket (the commit, execution report and system review; `ticket-page` → "When to
write"). Each call is one commit in the tracker checkout; nothing is queued. Pass `--no-tracker` or
`--tracker-dry-run` on to every skill, to every sub-agent's prompt, and to whoever takes over a review loop, and run
`validate` with `--ticket T<N>`. A failed call never stops a step: note it (and any `push failed` line) in the
report.

**Size the run to the ticket** (`.claude/context/process-tiers.md`). The ticket's tier (S/M/L, from its breakdown
entry, else set in the plan) decides the plan's length, whether Step 2b runs, and the validation scope. An S ticket
runs Steps 1-4 with a ≤150-line plan, no plan review and one implementation round.

**Stacking.** A ticket may start on a parent ticket's branch while the parent is still in review. When the parent
changes (review fixes, rebase), rebase the child onto it and re-run the child's validation before its review.

---

## Step 0: Route

If the request is **new physics** (new transport term, atomic/molecular process, BC, source, closure, neutral or
impurity model) and there is no approved spec in `docs/physics_specs/`, **stop**: tell the user it must go
through `uedge-physics` → `uedge-reviewer` → `uedge-implementer` (`.claude/context/physics-workflow.md`).
This skill handles refactors, numerics/parallel work, Python/build changes, and implementing approved specs.
Bug fixes from an RCA follow `implement-fix`, which uses the same review loop.

---

## Step 1: Prime - Load Codebase Context

Execute the priming workflow to understand the codebase.

Run the `prime` skill (`.claude/skills/prime/SKILL.md`).

---

## Step 2: Planning - Create Implementation Plan

Create a detailed implementation plan for the feature.

Run the `plan-feature` skill (`.claude/skills/plan-feature/SKILL.md`) with the feature description: **$ARGUMENTS**.

**IMPORTANT**: Note the feature name (and plan file path) that the planning step creates, and the tier.

---

## Step 2b: Adversarial plan review (required for high-risk plans)

**Required** when the plan touches the `pandf` tree (`architecture.md` → RHS evaluation order), `ppp/`, Jacobian or
preconditioner code, a `.v` file, or the build (`setup.py`, `Makefile.Forthon`): the L tier. It is also
**required**, whatever the tier, when the plan (or the RCA of a fix) declares impact: a Default results line of
Changed with its own Expected impact, not a plan that only implements a reviewed spec
(`.claude/context/physics-change.md`). **Skipped** for every other ticket (S, and M outside those areas). A wrong
design costs more to fix after execution than before, which is why the high-risk plans keep this gate.

Run the **Adversarial review loop** below with `stage: plan`. The reviewer checks the plan against the ticket's
acceptance criteria and the code it cites. Revise the plan, not the code, until it is approved. Nothing is built
or run at this stage, so there is no re-validation between rounds.

---

## Step 3: Execute - Implement the Feature

Implement the feature from the plan document.

Run the `execute` skill (`.claude/skills/execute/SKILL.md`) with the plan file path: `.claude/work/<KEY>/plan.md`.

Do not continue unless the `validate` gate is green (or the only moved cases are the ones the plan documents for an
intended physics/numerics change). `execute` ends by writing the handoff note `.claude/work/<KEY>/handoff.md`, which
every later fixer and reviewer prompt uses instead of the implementer's history.

(Use the feature name from Step 2.)

---

## Step 3b: Adversarial implementation review (always required)

Run the **Adversarial review loop** below with `stage: implementation`, on the ticket's whole diff against its base
(committed and uncommitted). The reference is the approved physics spec if there is one, otherwise the ticket's
acceptance criteria and the plan.

**Committing and "done".** You may commit as you go (the code, then the code-facts commit, as `execute` and `commit`
describe), and the reviewer reviews `<base>...HEAD`. What makes a ticket **done** is a fresh reviewer's APPROVE on
the final diff, not the existence of a commit. Until then, don't report the ticket as complete, don't set `status
Committed`, and don't open a PR for it.

---

## Adversarial review loop

Used by Step 2b and Step 3b here, and by `plan-feature`, `execute` and `implement-fix`. Inside this skill, Steps 2b
and 3b **are** those skills' review gates: run each loop once, not again from `plan-feature` or `execute`, so the
3-round cap counts one loop.

**Who reviews.** Never review your own plan or code, and never use a fork or an agent that saw the drafting. Spawn a
**fresh** `uedge-reviewer` agent for every round (Agent tool, `subagent_type: "uedge-reviewer"`), with the `model`
from `process-tiers.md` → Model mix, after the tier check against the diff (`change_kind.py --range` prints
`HIGH-RISK: yes|no` and `FORTRAN: yes|no`; `HIGH-RISK: yes` on an S/M ticket re-tiers it to L, `FORTRAN: yes` an S
ticket to M, see Tiers; also for a verification round's fix diff) (opus for a round-1 review of high-risk code,
physics or any other Fortran source (`change_kind.py`'s `FORTRAN` pattern); sonnet for AI-layer and low-risk reviews and for verification rounds whose fix diff
says `no` on both lines). If you can't spawn
one (no Agent tool, nesting limit reached, running as a subagent without it), **stop after validation** and return
to your caller: the work state, the validation output, the handoff note and the ready-to-use reviewer prompt below.
The caller then runs the loop, and also owns the rest of this skill for that ticket: Step 4 (commit), Step 5 (Learn)
and the Final Summary. Whoever runs the loop records it in the ticket's record (steps 2-4 and the escalation).

**Who fixes** (`process-tiers.md` → Fresh fixer). Plain MINORs: the loop's runner fixes them itself. BLOCKER/MAJOR
fixes: a **fresh, small** agent given only the findings, the diff range, `<worktree>/.claude/work/<KEY>/handoff.md`
(written by the implementer before it returned, ≤60 lines) and the worktree path; it updates the handoff note.
Never resume the long implementing agent with `SendMessage` for a fix round (a resume re-reads its whole history);
`SendMessage` is only for a quick question. The one applying fixes re-validates before the next round.
When the caller's helper-agent cap leaves no room for both a fresh fixer and the verification reviewer, keep the
reviewer: the loop's runner fixes, and says so in the response file and the Reviews entry (T159-B3: a cap of 2
helpers, round 2's two MAJORs fixed by the runner, round 3 APPROVE; T372).

**Scale rounds to the findings.** MINORs alone never start a round: they are fixed (or declined in a line), listed in
the response, and checked by the next gate or the PR. **Rounds 2+ are verification rounds**: the reviewer gets the
earlier findings, the response and the fix diff (`<reviewed sha>..HEAD`) and checks each fix against its finding; a
full re-review only when the fix diff is large (about 200 changed lines or a new design), which the prompt then says.
For AI-layer changes, one round plus their tests; round 2 only for an open BLOCKER/MAJOR.

1. **Prompt.** The reviewer can't see this conversation, so its prompt must be self-contained:
   - `stage` (`plan` or `implementation`), round number and mode (`full` for round 1, `verification` for rounds 2+
     unless the fix diff is large), ticket key (or feature name), tier, branch and worktree path;
   - the reference: the spec path, or the ticket's acceptance criteria quoted verbatim, plus the plan path (the
     local working copy `<worktree>/.claude/work/<KEY>/plan.md`; `plan.md` next to the ticket's record is its
     published copy);
   - for `implementation`: the diff range (`git diff <base>...HEAD` plus uncommitted changes), the validation
     output you got, and the handoff's Testing-strategy item list (each item's result or "not run: <why>").
     For a change that moves results on purpose (`.claude/context/physics-change.md`), also the declaration's path,
     the record's kind and freeze entries, and the `--out` directories of the impact runs with their printed lines
     (`validate` step 6), so the reviewer can check them ("Declared impact: after the run"). For any change that
     adds or modifies a `.m`, `.F90` or `.f` outside `tests/`, a refactor included (T358), the coverage run's
     declaration (`Guard: none` for a change that predicts no result), `--out` directory and printed line.
     Before spawning the reviewer, `git fetch origin v9-develop` again: if the base moved past the merge base, say so in the prompt with the new commits and the files they touch, and record the decision (rebase
     and re-validate now, or at PR time) as a Progress entry (AIUE-234: AIUE-225 merged during AIUE-224's 4 h
     validate run, after `validate` §0's fetch);
   - the **run budget**: which builds/venvs it may use (never to be reinstalled), what it may build in a scratch
     worktree, and a time limit. If it needs scratch files (venvs, logs, builds), it makes a scratch worktree under
     `uedge-wt/` by its absolute path, or with `git worktree add` run from the main checkout (from inside a ticket
     worktree, a relative `../uedge-wt/<name>` lands in `uedge-wt/uedge-wt/`), never in the session scratchpad:
     UEDGE's rate paths are 120 characters (`uedge-gotchas.md` → Test tooling, `branching.md` → Worktrees; T355). It
     keeps them inside it and removes it before returning with `git worktree remove --force` (this deletes untracked
     and ignored files too); the hook refuses `rm -rf` outside the session's project directory (`CLAUDE.md` →
     Gotchas). Also say which acceptance criteria can't be reproduced in its environment
     (another OS, CI, many-run statistics), so it records those as *not independently verified* instead of failing
     or trusting them;
   - the binding decisions and constraints (`CLAUDE.md` hard rules, epic decisions), so the reviewer checks against
     them instead of re-opening them;
   - the **absolute** report path in the working folder: `<worktree>/.claude/work/<KEY>/reviews/<KEY>-<stage>-round<N>.md`
     (a relative path can land in another checkout); the report is a local working file, never committed;
   - on rounds 2+: the previous report path, the response file (step 4) and the fix diff range (`<sha the previous
     round reviewed>..HEAD`). If the report is not in this worktree (another worktree or session), give the record's
     Reviews entries for that round instead (they hold the verdict, every finding in a line and the response).
2. Wait for the completion notification, then read the report. A reviewer whose final message has no verdict, or
   whose report file is missing, counts as no review: spawn a fresh reviewer with the same prompt and note the empty
   round in the Reviews entry (T14). Log the report's lasting content (the report itself is not
   kept): `ticket-page T<N> log Reviews "Reviewer: <stage> round <N> <VERDICT> (<B> BLOCKER / <M> MAJOR / <m>
   MINOR), reviewed <the diff range, e.g. <base>...<sha>, or the plan's sha256>. <ID> <one line>; <ID> <one line>; …
   Not independently verified: <criteria or none>."`, one line per finding, every severity (round 1 also `status
   Plan review` or `status Implementation review`).
3. **APPROVE** → done with this stage (implementation stage: `ticket-page T<N> status Approved` and `ticket-page
   T<N> progress "<stage> approved, round <N>"`, then the provisional Resolution: write
   `.claude/work/<KEY>/conclusion-T<N>.md`, the seven fields of `ticket-page` → `conclude` from the record and the
   review, Commit / PR the branch and its commits so far, and run `ticket-page T<N> conclude --file <it> --pending`;
   on a batch, per ticket; T401). MINOR findings may be fixed without a new round:
   list each fix in a `log Reviews "Agent: minors after APPROVE: <ID> fixed (<where>); …"` entry and re-run the
   validation they touch; the PR review checks them. Any other change after APPROVE (code, tests, data, behaviour
   beyond what a MINOR asked) needs a verification round on that diff. List deferred MINORs in the execution report.
4. **REVISE** → fix every BLOCKER and MAJOR (fresh fixer, above), or rebut it with evidence; fix or decline the
   MINORs. Write the response to `<worktree>/.claude/work/<KEY>/reviews/<KEY>-<stage>-round<N>-response.md`, one line
   per finding (fixed where / rebutted why / declined).
   Re-validate (implementation stage). Record the response: `log Reviews "Agent: round <N> response: <ID> fixed
   (<where>); <ID> rebutted (<why, in a line>); …"`; for a revised plan, also `publish` as `plan-feature` says. Start
   round N+1 with a fresh reviewer as a verification round.
   An implementation finding that shows the **plan** is wrong: revise the plan first, and for a high-risk plan
   (Step 2b list) re-run a plan round before changing the code.
5. **REJECT** → stop and escalate (below).
6. **Round 3 without APPROVE** → stop and escalate.
7. Never commit the review reports or responses: they are working documents (gitignored; the hook refuses them).
   Their content is in the ticket's record (steps 2-4). Criteria the reviewer marked *not independently verified* go
   into the PR description and the record (a Findings and decisions entry), for the owner. **Without a ticket record**
   (no tracker key, `--no-tracker`), the same content as steps 2-4 (each round's verdict, counts, one line per finding,
   the response) goes into the PR description instead: it is the only place it survives the worktree.

**Escalation.** Record it first: `ticket-page T<N> log "Findings and decisions" "Escalated: <open findings or the
decision needed>"`, `status Escalated "<one line>"` (it also comments on the issue) and `progress "escalated: <one
line>"`; the owner's answer, when it comes, is recorded the same way as an Owner entry with its source. When a person is available, show them the open BLOCKER/MAJOR findings and ask how to proceed. When
running **unattended** (the user said they can't give feedback): leave the commits on the ticket branch as they are,
record the open findings in the execution report and in the ticket's record (the escalation above), keep the
ticket In Progress, and move on only to tickets that don't depend on it. Do the same for any decision the PRD or ticket
reserves for the owner: prepare the evidence and the options, and stop at the decision.

---

## Step 4: Commit - Save Changes

Commit what is not yet committed (any last fixes; never the working documents in `.claude/work/`) with the `commit`
skill (`.claude/skills/commit/SKILL.md`). Then `ticket-page T<N> progress "committed <sha>"` and `log Progress
"Committed <sha>: <subject>"`; the commit's sha goes into the Commit / PR line of
`.claude/work/<KEY>/conclusion-T<N>.md`. The close follows the merge, not this commit: the final Resolution
(`ticket-page T<N> conclude --file <the draft, with the PR and merge commit>`, no `--pending`), then `status
Committed <merge sha>` (Project Done, issue closed), which is refused without that final conclusion (T401). Whoever
handles the merge runs both (`run-batches` Step 5 for a batch); the draft is in the working folder, or in the
record's `## Conclusion` once the worktree is gone.

---

## Step 5: Learn - Feed process lessons back

Run the `execution-report` skill and then the `system-review` skill on the plan and the report (both local, in
`.claude/work/<KEY>/`). For an S ticket, only when the run diverged from the plan or hit a process problem; otherwise
say "no process lessons" in the Final Summary. Each puts its findings in the ticket's record (a Findings and decisions
entry), and
`system-review` files each recommendation as an `ai-layer` issue. Nothing in `.claude/skills`, `.claude/agents` or
`.claude/hooks` changes on this branch.

---

## Final Summary

After completing all steps, provide:

### Feature Implementation Complete | Ticket Escalated

**Original Request**: $ARGUMENTS

**Feature Name**: [feature-name from planning step] · **Tier**: [S/M/L]

**Steps Executed:**
1. ✅ Prime - Codebase context loaded
2. ✅ Planning - Plan created at `.claude/work/<KEY>/plan.md` (local) and published next to the ticket's record
3. ✅ Execute - Feature implemented and validated
   ✅/❌ Adversarial review - plan: [verdict, rounds or "not required"]; implementation: [verdict, rounds]
4. ✅ Commit - Changes committed to git
5. ✅ Learn - Execution report + system review; ai-layer issues filed: [keys]

**Outputs:**
- Plan document: `.claude/work/<KEY>/plan.md` (local working copy, not committed; published copy `plan.md` next to the record)
- Ticket record: [`docs/<epic>/T<N>-<slug>/record.md` in the tracker / skipped, why; any `push failed` line]
- Files created/modified: [list]
- Validate result: [report block]
- Review reports: local in `.claude/work/<KEY>/reviews/` (not committed; verdicts and findings in the ticket's record,
  or, without a ticket record, in the PR description), findings fixed / rebutted / deferred
- Not independently verified (for the owner): [criteria, or "none"]
- Default results: [unchanged / changed as documented]
- Commit hash: [hash]

**Next Steps:**
- Approved: push and open a PR when the user asks for it (`commit`/branching rules apply).
- Escalated: the open BLOCKER/MAJOR findings or the owner decision needed, and which tickets are blocked by it.
- Continue with the next independent ticket.
