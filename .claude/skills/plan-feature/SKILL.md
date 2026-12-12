---
name: plan-feature
description: Creates a context-rich, one-pass implementation plan for a UEDGE change (refactor, numerics, OpenMP, build, Python layer, or wiring of an approved physics spec) through codebase analysis and research. Use before writing code for any non-trivial change.
argument-hint: [feature-description] [--no-tracker] [--tracker-dry-run]
---

# Plan a new task

## Feature: $ARGUMENTS

## Mission

Turn the request into an implementation plan that an execution agent can complete in one pass. **No code is
written in this phase.** The plan must carry everything needed: files and routines, patterns with `file:line`,
gotchas, and executable validation.

## Phase 0: Route the request

Classify first — it decides the workflow and how the defaults rule applies (`CLAUDE.md` → Hard rules):

| Type | Examples | Workflow |
|---|---|---|
| **New physics** | new transport term, atomic/molecular process, BC, source, closure, neutral/impurity model | **Stop.** Physics goes through `uedge-physics` → `uedge-reviewer` → `uedge-implementer` (`.claude/context/physics-workflow.md`). Only plan here if an **approved** spec exists in `docs/physics_specs/`; then the plan implements that spec and must not change its physics, and carries its impact steps (`.claude/context/physics-change.md` → The order of steps). |
| **Refactor / restructure** | splitting routines, v9 reorganisation, renaming, moving code between files/packages | Plan here. Default results must be unchanged to round-off. A change to Fortran sources still runs the coverage check, on a `Guard: none` declaration (Phase 2, step 7; T358). |
| **Numerics / parallel** | OpenMP chunking, Jacobian, preconditioner, solver options | Plan here. Defaults unchanged unless the change is an intended, documented numerics change: then it adds a selector value or switch and follows `.claude/context/physics-change.md` (the declaration in this plan). |
| **Bug fix** | wrong results, crash, wrong BC indexing | Prefer `rca` → `implement-fix`; plan here if large. A fix that moves defaults follows `.claude/context/physics-change.md` (`Guard: diff`, the declaration in the RCA or plan). |
| **Python / build / tooling** | `src/uedge/*.py`, `setup.py`, `Makefile.Forthon`, CI | Plan here. |

If the type is unclear, ask the user before continuing.

**Tier** (`.claude/context/process-tiers.md`): take it from the ticket's breakdown entry (`Tier:`), else assign it now
from what the change touches (L: the `pandf` tree, Jacobian/preconditioner, `ppp/`, `.v`, the build, physics; at
least M: any other Fortran source (`change_kind.py`'s `FORTRAN` pattern), whose implementation review runs on Opus; S: investigation, characterisation,
doc/tooling, small fixes elsewhere; M: the rest). Check the files the plan modifies against `HIGH_RISK` (L) and
`FORTRAN` (at least M) in `.claude/hooks/change_kind.py`, so the review gate doesn't re-tier the ticket after the
code is written. The tier sets the plan's budget:
**S ≤150 lines, M ≤300, L ≤300** (up to 500 with a one-line reason in Notes). Omit template sections that don't apply
("n/a") rather than filling them.

## Phase 0b: Branch and worktree

Each ticket gets its own branch and worktree (`.claude/context/branching.md`). Do this before writing anything:

1. Name it. Use `feature/v9-T<N>-<slug>` for a tracker ticket `T<N>` (take the branch from the ticket's `Branch:`
   line in its breakdown entry, i.e. the `## Ticket` section of its record or the epic's `breakdown.md` in the
   tracker, if `spec` wrote one), `bugfix/v9-T<N>-<slug>` for a tracker bug,
   `bugfix/v9-issue-<N>-<slug>` for a GitHub issue, and `feature/v9-<slug>` when there is no ticket.
   **If the request changes the AI layer itself** (skills, agents, hooks, settings), use `feature/v9-ai-<slug>`
   (the issue carries the label `ai-layer`) and note that the plan is process work.
   **A batch** `T<E>-B<k>` takes its branch from the epic's `## Batches` and the key `T<E>-B<k>`: one plan, its tasks
   grouped per ticket, published to each ticket in Phase 6 (`branching.md` → Batched PRs).
2. If the current branch already is that branch, continue. Otherwise create a worktree from the base: `origin/v9-develop`, or
   the parent ticket's branch for a stacked ticket. Until the AI layer is merged, use the AI-layer tip (see Bootstrap in
   `branching.md`).
   ```bash
   git fetch origin
   git worktree add -b <branch> ../uedge-wt/<KEY-or-slug> <base>
   ```
   The path is relative to the main checkout (the first line of `git worktree list`): run the command from there, or
   give the absolute path. From inside a ticket worktree a bare `../uedge-wt` nests the new worktree under
   `uedge-wt/uedge-wt/` (AIUE-217).
3. Tell the user the worktree path and that it needs its own venv before building
   (`python -m venv .venv && . .venv/bin/activate`), with the test plugins `validate` step 3 uses (`pip install
   pytest pytest-xdist pytest-timeout h5py`; T348). Write the plan in the worktree's working folder
   `.claude/work/<KEY>/` (gitignored; `<slug>` for work without a ticket).
4. Never plan product work on an AI-layer branch, and never plan AI-layer process changes on a ticket branch.

## Phase 1: Understand the request

- Core problem, who benefits (users running cases, developers, CI), complexity (Low/Medium/High). For a tracker
  ticket, the scope and acceptance criteria as filed are in the `## Ticket` section of its `record.md` and in the
  issue (`gh issue view <N> -R <owner>/<repo> --json number,title,body,state,issueType,labels,comments`, owner and
  repo from `.claude/tracker.toml`; never `--comments` alone, `prime` Step 0, T35); `prime` reads both.
- **YOLO finding** (tracker epic T455, F11b): for a tracker ticket, run `uv run .claude/skills/prime/yolo_finding.py
  T<N>` (`prime` Step 0, 2b) unless `prime` already printed it. When it prints a row, the plan's Context references
  cite it as **input, never as evidence**: it is "YOLO finding, not verified by the guarded suite". Use it to find
  the defect's location, the options tried and the traps, then re-check each claim against the code and the guarded
  tests, and never use it for an acceptance criterion or as the reason a result is right. Nothing printed: no step.
- Affected packages and equations (`isnion`, `isupon`, `isteon`, `istion`, `isngon`, `istgon`, `isphion`).
- Whether default results are expected to change, and if so which cases. A change that moves them on purpose follows
  `.claude/context/physics-change.md`: propose its kind (its table; the owner confirms it as a Findings and decisions
  entry before the freeze) and write its Expected impact (template below), or cite the spec's.

## Phase 2: Codebase intelligence

1. Read `CLAUDE.md` and the matching `.claude/context/` modules (`architecture.md` always, and the
   modules `CLAUDE.md` → On-demand context names for the files and the task, e.g. `testing.md`,
   `uedge-gotchas.md`).
2. Locate the code: the `pandf` call chain, the equation file, boundary code and setup/allocation
   (`architecture.md` → `bbb/` layout and RHS evaluation order),
   and the `.v` groups involved (`Use(Group)` sites). A new local the plan declares in a `.m` routine is grepped in
   the `.v` groups the routine `Use`s (its `Use(...)` lines name them; a group is the block from `***** <Group>:` to
   the next `*****` line of its package's `.v`): a module variable of the same name is a compile error (T299: a
   local `ixs` in `calc_fniycbo` met `Selec`'s `ixs`, "Symbol 'ixs' at (1) conflicts with symbol from module
   'selec'"; T312).
3. Find the closest existing pattern to mirror (a similar term, switch, or BC) and record it with `file:line`.
4. Check RHS/Jacobian implications: loop ranges (`initialize_ranges`), stencil width, `+threadprivate` needs,
   X-point/cut handling (`ixm1/ixp1`), OMP chunk padding.
5. Check build implications: new source files and their registration (`CLAUDE.md` → Gotchas), new `.v` routines,
   `.h` parameter mirrors, save/restore lists (`src/uedge/hdf5.py`).
6. Recent history in the area: `git log --oneline -15 -- <paths>`.
   Then the parallel work on the same files: the open PRs (`gh pr list --repo holm10/UEDGE_v9_dev --state open
   --limit 100 --json number,headRefName,files`; the fork, since plain `gh` resolves to upstream LLNL/UEDGE), the
   other active ticket worktrees (`git worktree list`; `git diff --name-only origin/v9-develop...<branch>`), and the
   Files touched of the other tickets in the same wave (their breakdown entries or plans). A sibling that has no
   commits or PR yet is not evidence of no overlap: its breakdown entry is. Without `gh`, use the worktrees and the
   breakdown, and say so in Notes. For each file this plan modifies that another ticket also touches, record the
   expected conflict and the merge order in Notes (the second to merge rebases and re-runs its tests).
   A count that an in-flight sibling will change (entries per class, test totals, sets) is written once in Notes as
   `base + sibling term`, with every place that repeats it (tests, `testing.md`, the PR body) listed, so the rebase
   recomputes it (T24: 106 equation-set entries became 133 when T22 merged; T207).
   A ticket that publishes a `yldot-data-vN` release through `regenerate-references.yml` doesn't reserve a number:
   its N is the next free one when the owner approves the publish job (`release_data.py --renumber`; in AIUE-98's A4
   the second dispatch got v11), and it records the N it got in its record. A hand publish with
   `release_data.py` (no `--renumber`) still reserves N = highest + 1 as a Findings and decisions entry once the owner
   agrees (AIUE-161 planned v8 while AIUE-174 held v7 with no manifests yet). Planning reads the in-flight tickets'
   records for both (`testing.md` → Tools, `release_data.py`; AIUE-207). A new owner family reaches CI by a two-step
   bootstrap (owner, 2026-11-29, T21 Q3; T14): (1) commit an assets-only manifest (externals the family's files,
   release vN, no reference); (2) open the draft PR, and the owner publishes vN by hand (`release_data.py --tag
   yldot-data-vN --target <sha> --publish`); (3) dispatch the sweep (vN+1); (4) make the data commit. The plan lists
   the tests the assets-only manifest fails by design, from a probe run with that manifest of the whole PR tier
   (`common` shard included) and of the family's nightly legs (T21 predicted 3 from the family's shard, and 4 failed;
   T14's list is in `testing.md` → `regenerate-references.yml`). With two intakes in flight, the second waits for the
   first's merge, rebases, merges `OWNER_ANSWERS`, re-runs `analyze --write` over all families, then commits its
   manifest naming the next free N (owner, 2026-11-28). When another in-flight ticket regenerates
   the same family, which ticket owns the release (one joint run or two, and the order) is an owner question at
   planning, asked after reading the sibling's record; the answer goes in Notes and in both records' Findings and
   decisions. Never defer it to PR time (AIUE-253, AIUE-254; T42). Read the sibling tickets' Findings and
   decisions and the issue comments for work handed over to this ticket: a handover is planned, or asked about
   (AIUE-240). List each handed-over item on its own line, with its `file:line`, as a task or as a Notes line saying
   why it is not done; never summarise a handover list (T33).
7. **Probe runtime claims.** Check every claim the plan makes about run-time behaviour (Forthon, UEDGE, the compiler,
   the build) with a short probe before writing it down: in the worktree's venv if it has one, else in a base venv
   (name its commit). Examples: what reading an unallocated array does, whether `allocate()` keeps values, which
   assignment types Forthon accepts, what a link line pulls in. Cite the probe in the plan (the command and the output
   line that settles it). A probe script the plan cites, or that a later task re-runs, is saved under
   `.claude/work/<KEY>/probes/` (gitignored, kept with the worktree), not only in the session scratchpad, which does
   not outlive the session (AIUE-238). When the conclusion depends on what an input value means (a solver option
   set to 0, a flag that selects a path), cite the source line that defines that meaning next to the output: an
   output code alone (`iterm`, a return flag) doesn't show which path ran (AIUE-134: `itermx = 0` means 200
   iterations in `nksol`). A claim not probed, including behaviour that only the ticket's own change creates,
   is marked *assumed*, and the task that relies on it checks it first. An *assumed* claim that scopes a follow-up or
   a Note, and that a probe in an existing venv can settle in minutes, is probed at planning instead (AIUE-233). For
   a build change, plan a link check on every platform the change claims (the link line, plus `nm -u` or an import),
   and give every runtime gate a way to fail (a count, not a file's existence). The same holds for a repo tool used
   as a VALIDATE step: probe what that mode actually verifies (run it once on the current tree, or cite the contract
   in its docstring), else mark it
   *assumed* (AIUE-91: `fetch_data.py --check` verifies only cached files, not the files at their manifest paths).
   An estimate that decides a gate (a size cap, a budget, a runtime) is probed with the code that will produce it:
   the real writer and serializer on each case the gate applies to, from that case's own output (a sibling's pattern
   is *assumed*), and the plan states the margin to the cap: a margin under about 10 % before a run of an hour or
   more is an owner question at planning. An estimate from a hand-built subset is *assumed* (AIUE-94: a subset
   put the manifests at 3 MB; the real `manifest.dumps` wrote 8.9 MB. AIUE-99, AIUE-196: d_c's pattern put
   imp7 at 11.15 of 12 MB; it wrote 12.06 MB after a 2 h sweep). A runtime estimate for a CI job names the runner
   CPU it was measured on, and a job limit is checked against the slowest model the job accepts (AIUE-214: the fastest runner seen set
   two wrong ETAs; `testing.md` → `regenerate-references.yml`). A `regenerate-references.yml` dispatch's ETA comes
   from the measured child times in `testing.md`, not from the variant count (AIUE-242: an `--only` dispatch planned
   as "well under 350 min" took 316). For new families with no CI run yet, the ETA comes from the CI child walls in
   `testing.md`: per family, the closest existing family's (same grid size, same locality set) scaled by evaluation
   count, on the slowest CPU model seen, combined as the dispatch runs them: one family alone, its child wall divided
   by the runner's CPUs (`--jobs` children at once); several families, one process each packed onto the CPUs, so
   about the largest of (total child wall / CPUs, the longest single family's wall) (`testing.md` →
   `regenerate-references.yml`). A re-estimate at execute follows the
   same rule. A ratio of host-preview child times is never an ETA (T300: re-estimated at 90-100 min from macOS `-O0`
   preview child times, the run took 137.5 min, its 19 locality children per family dominating the CI wall time).
   A run of a suite in a slower build (`-O0`, `--coverage`, `--checkbounds`) checks
   every harness timeout it can hit, not only the largest. That covers the per-child `timeout_s` for the most
   expensive single child (`--durations` from a CI or base run, scaled by the measured slowdown and by the planned
   worker count's load), as well as the locality factor. A margin under about 2× is an owner question at planning
   (AIUE-246: `test_inert[imp7-bbb.isdtsfscal]` was killed at 120 s in the -O0 coverage run).
   A local run of an hour or more that the acceptance judges by timeouts or wall time names a reference run of the
   same build and worker count (its JUnit file, in `../uedge-wt/data/<KEY>/`) and the rule for a slow run: compare per
   test with the reference, and count a child as a load timeout when its siblings slowed by the same factor. It also
   notes any load the base adds, such as a new test that runs children in parallel (T224: two 3.8 h coverage runs on
   a shared Mac ended with 5 and 2 timeouts, of children that took ≤ 1503 s and ≤ 35 s in T20's run of the same build).
   A change that adds tests to an existing CI leg (a nightly `-k` leg or a PR shard) also checks the per-child
   `timeout_s` of the tests already in that leg: their `--durations` on the slowest CPU model the leg has drawn (`gh run
   list` of the workflow; the nightly legs print the model (the `model name` echo of `.github/workflows/nightly-tests.yml`), the PR tier only
   `nproc`), compared on that one model, against the timeout with the leg's new load. Under 2× is an owner question at
   planning (owner, 2026-11-28, T224 D2: at least 2× on AMD EPYC 7763 under full nightly load). A new or extended
   nightly leg also checks its slowest single test against the leg's pytest `--timeout` (1800 s,
   `.github/workflows/nightly-tests.yml`) on the slowest CPU model the nightly legs have drawn (`testing.md`'s CPU
   ratios); under 2× is an owner question at planning (T21: the per-child check passed at 3.7×, but sf105_imp6's
   slowest locality test took 914 s on an EPYC 9V74, about 1050 s on a 7763). A planned test never
   runs evaluations concurrently inside one item (threads or processes): CI runs one xdist worker per vCPU, so split
   the work into parametrized items (T220: #143's four-thread item got `test_inert[imp7-bbb.isdtsfscal]` killed at
   120 s in the same leg; T227).
   A claim about what a check reports on a fault (which blocks fire, what it localizes to, the message text) is
   probed with the fault applied, against the references the suite really uses (another platform's, if they are),
   even when a build takes minutes (AIUE-89: `rscalf` couples a continuity fault into the up/te/ti rows, and the
   localizer fired on macOS-vs-Linux round-off).
   When a check is report-only on some builds (a `BuildLimitWarning` on macOS FMA builds), the fault-proof task and
   its acceptance line name the build on which the check fails hard (a non-FMA `-O0` build), and the probe that claims
   the catch runs on that build (T24: F2 and F3 only warned on `-O3`; T206).
   For a checker that judges several run kinds (defaults, variants, negative controls), each expected outcome names
   the run kinds it covers; an outcome about the defaults only says so, and the variant runs get their own expectation
   or a probe (T263: the plan probed the defaults path, its "judged expected" also covered the variant runs, and those
   fired an undeclared part; T288).
   A VALIDATE line that expects a value a test prints only when it fails (a localization hint, a warning, a report
   line) names how that value is observed on a passing run: a script through the same code path, or a forced
   failure. Naming the test is not enough (AIUE-176, T37: `test_default` shows the hint only on failure).
   A probe that classifies real text with a pattern (a regex, a keyword) prints each match with its surrounding text,
   not only counts or captures, so an ambiguous match is seen at planning (T31: `Tier S|M|L` read "Tier M or L" as M).
   When the change touches code that a repo tool or test drives through stubs, read how it calls that code and run a
   prototype of the change through it before writing the per-task VALIDATE lines (AIUE-181: `build_flags.py` runs
   `uedgeBuild.run` with a fake `self` and a fake `FCompiler`, so task 1's check could only pass after task 2). A task
   whose check needs a later task is a plan defect: merge the tasks or move the check.
   Specific probes:
   - **A command the change writes into a skill, agent or doc is probed as written:** the same arguments, with only
     the placeholders filled, run from the directory the text implies. For each path argument, say what it is
     relative to (AIUE-102, AIUE-194: the probe used an absolute `--out`, the text a relative one, and the text's
     form gave ERROR in every group).
   - **A step added to a workflow** (a review, a check, a record entry) is traced through every place that decides
     whether it runs: a review loop's Required/Skipped list, an "only when" or tier clause in another skill or agent.
     Grep `.claude/skills` and `.claude/agents` for the step's skill names and the gating words (`grep -rnE
     "Required|Skipped|only when|tier" .claude/skills .claude/agents`, then the hits that name the step's stage).
     Each place gets a task line or an "unchanged, because …" line in Notes (T266 I1-M1: the impact declaration's
     plan review was added to `physics-change.md`, but `implement-fix` §2b, `plan-feature` and `end-to-end-feature`
     Step 2b still ran plan reviews for L plans only; T349).
   - **A rule that selects or partitions tests** (a marker, a `-k`, a conftest option) is probed itself: a throwaway
     conftest plugin applied to `--collect-only` on the real suite, with the per-group counts, not an approximation
     from node ids (AIUE-103, AIUE-203).
   - **A new `workflow_dispatch` workflow** can be dispatched only once its file is on the default branch. Plan that
     step (a placeholder PR with the same inputs and no permissions, or merge first and test after), and probe `gh
     workflow run <file> --ref <branch>` during planning (AIUE-98, AIUE-205).
   - **A change to a workflow's triggers or a release step** lists which refs start the workflow today, tags
     included (`gh run list --repo holm10/UEDGE_v9_dev --workflow <file> --limit 50 --json headBranch,event`), and
     reads the repository's release settings (`gh api repos/holm10/UEDGE_v9_dev/immutable-releases`) before it plans
     a release step. An acceptance that needs every macOS arm64 leg plans a `gh run rerun --failed` round for runner
     capacity cancellations and does not count on every leg running in one attempt (`testing.md` →
     `build-test-wheel.yml` bullet; T212: the data tags started the wheel build, so `tags-ignore`; immutable
     releases, so tag push → draft → owner publishes; 5 of 6 arm64 legs cancelled; T364).
   - **Platform- or CPU-dependent results** (round-off between machines, emulated vs native): first list the math
     symbols the build links (`nm -u` on the built objects, or `nm` of the extension), separating scalar libm (`exp`,
     `log`, …) from glibc's vector library libmvec (`_ZGV*`). Vectorized calls do not go through scalar libm, so a
     probe of `libm.so.6` alone can return a false negative (AIUE-210, AIUE-215).
   - **A population probe whose result decides a data release** runs on the reference platform (the pinned Linux
     image, or native CI for what only it reproduces), or the plan marks its expected set as measured on <platform>
     and *assumed* for the reference platform, so the pre-publish check treats a difference as expected-possible, not
     as a surprise (AIUE-229: `bbb.newaph` tripped the `--checkbounds` audit only on Linux).
   - **A supported-version range** (a CI or wheel matrix, `requires-python`): run the smoke import on the lowest and
     the highest version the plan keeps, in a venv each; the dependencies' wheel availability is not enough (T145:
     `import uedge` failed on Python 3.9, so every cp39 leg was red; T216).
   - **A change to the guarded set** (`tests/yldot/**` and its five workflows): commit a prototype of the planned
     test-tree change in a detached scratch worktree and run the guard on it as `validate` step 3 does (`v9-develop`'s
     copy), with an empty PR description. Copy its `required:` line into the plan's Acceptance criteria and PR-body
     notes, and name the CODEOWNER approval when `Test criteria: loosened` is required. Never infer the declarations
     from the rules: the guard counts any test-code change as a loosening (T20 planned `changed` only, and T17's PR
     #136 met the same `loosened` requirement; T222's probe: one added test function in `tests/yldot/test_inputs.py`
     printed `required: Test criteria: changed, Test criteria: loosened`).
   - **Restricted data** (the real rate tables, which are not public): derive its format from the code that reads it
     (`aph/aphread.m`, `api/fimp.m`, `api/apip93.m`, `api/inelrates.m`), never by printing the data or its header.
     Design the synthetic replacement before any comparison with the real file, and the comparison prints only counts
     (T169 printed five tables' first lines and had to redo the grids; T200).
   - **A build's input set** (a stamp, a hash list, a rebuild trigger): list every kind of file the compiler reads
     that make does not track (headers, `.inc`, generated includes) from the sources' include lines, not from the
     build files (T27 missed `.v`/`.h`, then `.inc`; T186).
   - **A skip or reuse rule** (an earlier build counted, a step skipped, a cache or result reused): list every input
     the reused artifact depends on, not only those the rule names (its build options, untracked files in the paths
     it reads, the refs it compares and whether they exist, an editable or a plain install; a build's include kinds
     as "A build's input set" says), then ask what else would change the artifact (the toolchain, environment
     variables, the working directory), and probe one negative case per input before the review. A check whose pass is an
     empty output also checks the command's exit status, so a failed command does not read as a pass (T171: three
     inputs found only by review round 1, among them an unknown sha whose `git diff` exits 128 with nothing on
     stdout; T235).
   - **A refusal or guard** (an `xerrab` on a condition): list every input of the condition and the routine that sets
     it on each path (read from a file, set by the user, computed in setup such as `nphygeo`), and place the check
     after the last of them, before the first code that would fail on the condition (T225: the limiter `tg` refusal
     first read `ix_lim` before `nphygeo` set it; T244).
   - **New variant ids' preview** (every id of a new family, every id added to an existing family) is compared with a
     second build of the same commit (`--noopt`) over those ids before the PR, and an id added later before the
     dispatch (`execute` 2e); each entry that differs by more than its tolerance is listed and is an owner question
     before the dispatch (T22: `d_mols_tg-bbb.sigvi_floor` was round-off-dominated, seen only on the CI artifact
     after a 2 h release run; T202; T236: an id added after the comparison failed it only after the release).
   - **A new family, or a deck change of one,** probes one child's peak RSS over the process tree at the worker count
     CI runs (4 on the 16 GB runners): the harness's forkserver children report 0 in `RUSAGE_CHILDREN`, so sample the
     tree (`ps` of the child's pid and its descendants). When 4 × the peak exceeds about half the runner's memory,
     that is an owner question at planning; a runner lost without a log is memory first (T21: 4.1 GB per child with
     `premeth = "banded"` lost the runners, 1.3 GB with `"ilut"`). Its states need not be converged: the suite checks
     yldot and the Jacobian at a fixed state, so a state is chosen by its ratio rule and σ (`accepted_ratio` for
     blocks far from balance), not by Newton convergence (`testing.md` → Families; owner, T21, T15). A new owner
     family's nightly cost (legs, `-k` splits) is measured with a manifest that names its release assets installed: a
     local preview's manifest names none, so its variant items are not nightly (`tests/yldot/test_variants.py:53-57`)
     and the run under-counts. Never copy a sibling family's leg count (T14: two legs copied from dnull_imp2, 34
     nightly items timed, not 994; measured, the shard took 8.3 min locally and 15.8 min on CI, one leg).
   - **An acceptance criterion that names a source line range** is planned with a per-line disposition table from a
     coverage probe of the base (`testing.md` → Coverage): each untaken line is marked taken by <family/test>,
     deferred to <ticket> (owner), or not reachable with <input>, with its cited source line. A line without one is an
     owner question at planning (T300: review found untaken lines of `bbb/pandf_boundary.m` 2255-2330 with no
     disposition, and the owner confirmed them after execute; T322).
   - **Any change that adds or modifies a `.m`, `.F90` or `.f` outside `tests/`**, a refactor included, runs the
     changed-line coverage check (`validate` step 6, item 3) and its PR carries a `Coverage:` line (T358). The plan
     names the declaration it runs on: the spec, the plan's or RCA's `Guard: diff`, a numerics plan's switch blocks,
     or for a change that predicts no result one `Guard: none` block with `Families: all` (owner, 2026-12-03, T358
     (c): judged on every family). Every declaration but a spec goes into the PR description, a frozen one as the
     frozen text plus only the `Accepted` and `Untaken` lines added since, and the `Coverage:` line names
     `description` (`physics-change.md` → Coverage and dispositions; T373). A changed branch no judged run
     takes needs a judged run (a yldot variant of a declared family) that takes it or an owner's `deferred` line
     with a coverage-gap ticket: name the likely ones at planning, from the base's coverage (`testing.md` →
     Coverage), as owner questions.
8. Use `research-agent` instances in parallel only when the user has asked for subagents.

## Phase 3: External research (when needed)

Numerical methods, Forthon/gfortran/OpenMP behaviour, or library docs — with section-anchored URLs. Physics
literature belongs in the physics spec, not here.

## Phase 4: Think it through

- Order of operations and dependencies between files.
- What could break: guard cells, multi-species indexing, double-null/snowflake topologies, `nxpt=2`,
  slab geometry, time-dependent vs steady-state (`dtreal`), MC-neutral paths (`ismcnon`).
- Solver impact: differentiability, Jacobian sparsity, preconditioner.
- Backward compatibility of inputs and save files.
- **Inputs a later ticket regenerates from.** If a later ticket will rebuild this ticket's output from its raw data
  (measurement collections, build records; AIUE-87's `tolerances.toml`, which AIUE-92 rewrites), the plan names where
  that data is kept after the worktree goes (`branching.md` → Working documents) and ends with a task that puts it
  there.
- **Changed input data with kept states.** A plan that regenerates a family whose input data changes while its states
  are kept probes how the per-row tolerances move, old against new (T169's `tol_widening.py`, kept in
  `../uedge-wt/data/T169/work/probes/`), and runs the weakest mutations (the range ones) on a local preview of the new
  references (`testing.md` → `regenerate-references.yml`) before any publishing generation (T169: the matrix ran
  after v25 and v26 and failed G2; T199).
- **Generated data that records its own commit** (provenance, a build id): plan the commit order (the tool, then a
  data-only commit), check that the plan's own tests pass at every commit in that order, and plan one regeneration
  after every later change to the generator and after every rebase, since the recorded commit must stay in the PR's
  history. Note the cost of one regeneration (AIUE-88 regenerated its manifests twice, unplanned).
  Budget one targeted regeneration round (`--only` or the tool's equivalent) after the authoritative-build validation
  and the owner's review of the classified lists, and prototype, at planning, every generator mode the plan may need
  on each store kind it will write (AIUE-99, AIUE-197: `--only` on a sketch store always refused; -O0 found three
  switches to exclude after a 2 h sweep). A rebase whose diff to the generating commit, over everything the
  generator builds or runs (tool tree and compiled sources), is empty, or touches only code that cannot run during
  generation (name the routine and why, e.g. a signal handler), needs no regeneration if the owner agrees. The
  release tag keeps the generating commit reachable (keep it as a local tag until merge otherwise); the PR body says
  why the data still holds (AIUE-230: AIUE-95 kept yldot-data-v16 across a rebase that changed only `int_handler`).
  A check that reproduces a data release reads the release's history first (`git log` of its
  manifests, and the releases they were regenerated from): an `--only` release copies every other entry, and its
  `reason` text, from the installed release, so the manifest's provenance commit is where only the regenerated
  entries were computed (AIUE-98, AIUE-206).
  A task that publishes data checks it on the generated artifact before the publish approval, not only after the
  release (`testing.md` → `regenerate-references.yml`; T38). A task that dispatches a publishing (`--gate`-checked)
  run from a ticket branch comes after a task that opens the (draft) PR: the gate accepts only a commit in
  `origin/v9-develop`'s history or the head of an open PR into it (`tests/yldot/tools/release_data.py:155`; T17's
  first dispatch was refused; T219). A plan whose data commit follows the implementation
  APPROVE ends with a task for that commit's verification round (a fresh reviewer on `<reviewed sha>..HEAD`, the
  evidence named, no `status Committed` before its APPROVE; `end-to-end-feature` → Adversarial review loop, step 3;
  T178's plan review found it missing; T188). A plan that regenerates a family whose default moves
  names the guard declarations its new manifest will need. On a sketch store a full sweep takes new weights w = 1/tol
  of the new default, so a moved default or a tolerance change moves `sketch_weight`, which puts every variant with a
  stored sketch in the `Default results: changed` list whether or not its yldot changes, and, with the same N and
  blocks, leaves the thresholds c·sqrt(N) as they are; an `--only` run
  keeps the stored weights and recomputes the thresholds, and each changed `<config>/sketch_threshold` is `Test
  criteria: loosened` (CODEOWNER) (`tests/yldot/harness/store.py:286`; `testing.md` → Reference guard; T22 declared
  thresholds that did not move; T203). A plan whose family's default results move also names the mutation control:
  an existing `run_mutations.py` matrix at the same Fortran (its path and commit) or a planned base run, and that
  control's known G2/G4 failures, so the run is judged as a per-family diff (verdicts, problems, flags, `max_ratio`) and not by the gate line alone
  (`execute` 2e; T306: R5's `FAIL G2` matched T236's matrix ee880de1 except slab_fixrb2's margins; T325).
  Any plan that sweeps a family, to regenerate it or only to check it (`expect_ref`, no publish),
  lists the generator and classification changes since that family's last **full sweep** (`git log` of its manifest,
  back past its `--only` releases; the manifest does not mark them, the release list in `testing.md` → Families
  does, else ask), not since its last release: an `--only` release copies the other entries' reasons
  (T19: imp7's v20 was `--only`, its last full sweep v15 predated the `--checkbounds` audit, and `bbb.newaph`'s reason
  differed; T174). It treats reclassified variants as expected-possible owner questions (AIUE-254:
  `bbb.istipfc` became INVALID in dnull_imp2's first `--checkbounds` sweep; T44). A change to the manifest schema,
  `manifest.validate` or the guard that ships with manifests using it is split into a prerequisite PR, merged first
  and named in the plan, since CI judges with the base's copy (`testing.md` → The reference guard in CI; T48).
- **Change-log entries.** A plan that adds version-compatibility entries (`src/uedge/compat/data/changes.json`) of a
  kind greps `tests/compat` for tests that pin that kind and plans their update in the same commit (`testing.md` →
  Version-compatibility declarations and change-log entries, Adding an entry; T391).
- **Package data.** A change that adds files the package ships (JSON, tables) lists each data directory in
  `pyproject.toml` `packages` with its package-data glob, as `rates/aph` and `uedge.compat.data` are (`python-layer.md`
  → Packaging): package-data on the parent package alone is ignored with a warning. Its validation is `validate` step
  3c, the wheel-content check (T254, T370).
- **Outcomes cited from another run.** When a gate's expected result comes from another ticket's run (a matrix, a
  measurement, a report), copy that run's entries into the plan, not its summary line, so execute can tell a known
  entry from a new one (AIUE-188).
- **Report-only paths.** When a test reports a condition instead of failing (a warning, a print), name every consumer
  of that test (CI tiers, the mutation cross-check, tools that run it in a child) and say whether each one treats the
  report as a pass or a failure (AIUE-188).
- **Readers of what the change writes.** When the change writes or rewrites a stored field (a manifest class or
  reason, a stored dataset, a saved variable, a tolerance), grep for every test and tool that reads that field back
  and say in the plan what each does with the new value. A reader that would now fail goes into the plan's files
  list (AIUE-228: `test_invalid` re-runs stored INVALID entries in the serial build, so AIUE-95's audit-INVALID
  entries needed `(serial build: …)` pinned).
- **CI gating.** A change that un-gates or re-gates CI jobs (removes a job they `needs`, changes an `if:`) checks
  their run history (`gh run list --workflow <file>`) and states their expected first run; jobs that have never run
  get an owner decision (AIUE-103, AIUE-203). A job that `needs:` a matrix whose legs can be cancelled or fail
  (capacity-limited runners such as macOS arm64) states its rule for those legs (`!cancelled()`, or the default
  success rule, which skips the job when any leg was cancelled or failed) (T145: one cancelled leg skipped `gather_wheels` for every leg that succeeded; T216).
- **Bulk writes to a third-party service.** When a run writes many objects through an API whose limits or error text
  are *assumed* (GitHub, a tracker), plan the stop partway as the main path: the resume command, idempotence shown by
  a re-run that creates nothing, no blind retry of a non-idempotent create, one job at a time with pacing between
  creates, and the check that finds a half-finished object. Don't size windows from documented limits alone (T163:
  T28's burst limit was invisible to `gh api rate_limit`).
- **Retiring a tool, service or route** (an MCP, an importer, a legacy workflow): grep the AI layer for what it did
  (its write paths, the states and routes it served, the words for them), not only for its name. Every hit is a task
  line or an explicit "stays" in Notes (T166: T164's name grep missed three passages that described its routes).
- **Samples and populations.** When an acceptance criterion confirms a property on a sample (the criterion's ≥ N
  cases) and checking the whole population would take under about 10 minutes, or under about twice the sample's run,
  the plan checks the population too; otherwise it records that estimate in one line. A sample
  pass alone is reported as a sample pass, not as the property (AIUE-94: 26 of ~330 variants per family passed the
  tolerance check; the full replay, minutes per family, found failures).
- **Owner questions cover the whole class.** When a rule needs exceptions that are the owner's to decide (the meaning
  of an index, term, flag or layout; an epic rule such as AIUE-9's decision 23), list every member of the class, not
  only the examples the ticket or PRD names, and ask once, during planning. Build the list with the same tool or query
  the ticket implements, e.g. every integer input whose name or `.v` comment marks an index, a cell range or an
  enumerated selector. Unattended (no owner to ask), put the whole list in the plan's Notes as one open owner
  decision with the proposed answer for each member, and stop there as `end-to-end-feature` does for owner decisions.

## Phase 5: Write the plan

Save to `.claude/work/<KEY>/plan.md` in the worktree (create the directory if needed; `<slug>` instead of `<KEY>`
without a ticket), using the template below. It is a **working document**: gitignored, never committed
(`.claude/context/branching.md`). For a tracker ticket its lasting copy is `plan.md` next to the ticket's record in
the tracker (Phase 6); without a ticket record it lives only in this worktree, so whatever must outlive it goes in the
PR description.

```markdown
# Feature: <name>

Validate the patterns and file references below before implementing.

## Summary
**Type**: Physics (spec: docs/physics_specs/<x>.md) | Refactor | Numerics/Parallel | Bug fix | Python/Build
**Tier**: S | M | L (why) · **Complexity**: Low/Medium/High
**Default results**: Unchanged | Changed — <which defaults, why, which reference cases move>; kind <new physics |
change to existing physics | numerics | bug fix> (`physics-change.md`), declaration <spec path | Expected impact below>
**Packages / files**: <list>
**Branch / worktree**: <branch> @ <worktree path> (base: <base>)
**Ticket**: T<N> (tracker) | none

## Problem and solution
<What is wrong or missing; how this change addresses it.>

## Context references — read before implementing
- `<pkg>/<file>:<lines>` — why
- `bbb/bbb.v:<lines>` (group `<Group>`) — why
- `.claude/context/<module>.md` — which section applies

## Patterns to mirror
<Actual snippets from the code with file:line: the analogous term/switch, its .v declaration, the loop/range
idiom, error handling via xerrab/remark.>

## Expected impact (results moved on purpose only; else omit)
<The `impact` blocks (`physics-change.md` → The declaration), or "the spec's" with its path; checked with
`impact.py parse` (a stand-in copy while the `.v` lacks the switches) and its output line. The tasks then include, in
`physics-change.md`'s order: the owner's kind entry, the `.v` switches and `parse` exit 0, the freeze entry before
any run, the guards-off proof (switch kinds), `impact.py switch` or `diff`, and `impact.py coverage`, each with its
command, `--out` directory and expected exit. The flag differences of the declared yldot blocks in their equations'
off variants are derived by the tool (`physics-change.md` → The declaration, equation-off variants).>

## Coverage (any change to a `.m`, `.F90` or `.f` outside `tests/`; else omit)
<The declaration `impact.py coverage` runs on: the spec's or Expected impact's blocks, or for a change that predicts
no result one `Guard: none` block (`Families: all`, `Description`; `physics-change.md` → Coverage and
dispositions) for the PR description; the `impact.py coverage` command, its `--out` directory, wall-time estimate and
expected exit; the changed branches no family is expected to take, each an owner question.>

## Step-by-step tasks
Execute top to bottom; each task is atomic.

### {CREATE|UPDATE|ADD|REMOVE|REFACTOR|MIRROR} <file>
- **IMPLEMENT**: <specific change>
- **PATTERN**: <file:line>
- **GOTCHA**: <threadprivate / ranges / source-form hazard / units in J / registration>
- **VALIDATE**: `<command>` (e.g. build, a python one-liner checking a new variable)

## Testing strategy
- The yldot tier to run (PR, or nightly for L) and expected outcome (unchanged / named cases move).
- Case-level checks: a specific input deck, `bbb.exmain()` convergence, `checkbal()` balances.
- The regression suite is the yldot suite (`validate` step 3); a new `+input` switch also gets its variant (`physics-workflow.md`).
- Results moved on purpose: the impact runs of `validate` step 6, with their wall-time estimates.
- Any change to a `.m`, `.F90` or `.f` outside `tests/`, a refactor included: the coverage run of `validate` step 6
  (item 3), with its declaration and wall-time estimate, and the PR's `Coverage:` line.
- OpenMP check (the AIUE-8 test flow, `validate` step 4) if the `pandf` tree or threadprivate vars change.
- Edge cases: <topologies, species counts, switches>.
- Tooling: each rule the tool applies to data (a match, a selection, a precedence, a skip-if-exists) gets a positive
  and a negative case (T32). A plan that adds a manifest class or entry kind also lists an inventory-level test that
  the expected ids come out in it (the count and a named sample), besides the per-rule tests (T24's EQSET class had
  per-rule tests only, a review MAJOR; T208).
- A tool that parses or classifies repo source text (`.m`, `.F`, `.v`, decks, gcov records): a sweep over the real
  corpus against an independent ground truth (e.g. every line of the real sources against gcov records), and unit
  fixtures drawn from that sweep's input shapes (tab-led, labelled, continued, preprocessor lines) (T344 I1-B1: 151
  tab-led lines of `bbb/pandf_boundary.m` read as continuations, while 238 unit tests and 44 one-rule mutants passed;
  T350).
- A skill whose output is a judgement (grouping, ordering, scheduling, triage): a rehearsal, in which a fresh agent
  given only the skill and the inputs of a precedent the owner made by hand reproduces it, and a negative rehearsal
  (one input perturbed) whose conflict must be flagged, not placed silently. Write the rules as an ordered procedure
  and budget two or more rounds (T327: principles gave 8 batches against T107's six; the ordered third round matched).
- The scope `validate` requires for the plan's tier (L: the yldot nightly tier too; the full suite took 4 h 21 min on
  a serial macOS build in AIUE-224), with a wall-time estimate, not a narrower set (AIUE-235).

## AI-layer facts affected
<Every fact in `CLAUDE.md`, `.claude/context/*.md` (incl. `physics-models.md`, `architecture.md`) that this change
makes untrue or incomplete: moved routines, new or renamed files, new switches/models, changed build steps,
changed defaults. Find candidates with `uv run .claude/hooks/check_context_refs.py --changed origin/v9-develop`
after a dry run, or by grepping the AI layer for the files and routines you touch. Write "none" only after
checking. Each entry becomes a final task with the trailer `AI-layer: code-facts`. A plan that removes or renames
a heading in `CLAUDE.md` or `.claude/context/` greps `.claude/skills`, `.claude/agents`, `.claude/hooks` and
`.claude/context` for the heading's text: a heading that is still cited stays, or its citations change on an AI-layer
branch first. The drift check does not see headings (AIUE-247). For each file the plan modifies, list its `path:line`
citations in `.claude/skills` and `.claude/agents` (`grep -rn '<path>:[0-9]' .claude/skills .claude/agents`). Code
added above a cited line moves it, and a ticket branch can't fix a skill or agent: plan the line-free citation (name
the function or the text) on a `feature/v9-ai-<slug>` branch merged before the ticket's validate (T21, T265; T290).>

## Validation commands
Run the `validate` skill (`nightly` for an L-tier change; `--omp` if applicable), plus any feature-specific commands,
with each one's wall-time estimate (AIUE-235). A process-only or workflow-only diff states that scope (`validate` →
Scope of a process-only diff, Scope of a workflow-only diff) and budgets no local build or suite run: a workflow is
judged by actionlint and its CI run on the PR (T212, T362).

## Acceptance criteria
- [ ] Builds without new warnings in touched files
- [ ] Refactor: the yldot suite unchanged · Physics: only the documented cases move
- [ ] New variables visible from Python with units/docs
- [ ] OpenMP test flow passes (if applicable; `validate` step 4)
- [ ] AI-layer facts updated; drift check clean (`check_context_refs.py`)
- [ ] <feature-specific criteria>

## Notes
<Design decisions, trade-offs, open questions.>
```

## Quality bar

- Within the tier's line budget; no section padded to look complete.
- Another developer could execute it with no extra context; every file reference has line numbers.
- Every task has a runnable validation step.
- Every run-time or build claim cites its probe or is marked *assumed* (Phase 2, step 7).
- No generic placeholders left; no physics invented in a non-physics plan.

## Phase 6: Publish the plan to the ticket record (no commit)

1. **Don't commit the plan.** It stays in `.claude/work/<KEY>/` (gitignored; `change_kind.py` refuses it on every
   branch). Nothing is committed in this phase.
2. For a tracker ticket `T<N>`, run the `ticket-page` skill from the worktree:
   ```bash
   uv run .claude/skills/ticket-page/ticket_page.py --caller plan-feature create T<N>
   uv run .claude/skills/ticket-page/ticket_page.py --caller plan-feature status T<N> Planning
   uv run .claude/skills/ticket-page/ticket_page.py --caller plan-feature publish T<N>
   ```
   `create` leaves the record `spec` made as it is and makes one only when there is none, never a second one.
   `status Planning` (`Plan review` if the review below is required) also sets the Project Status (To Do → In
   Progress), so nothing else moves the ticket. `publish` copies `.claude/work/T<N>/plan.md` to `plan.md` next to the
   record, cited by publish date and sha256; the Ticket section and any earlier entries stay. Pass on `--no-tracker`
   (skip the record) or `--tracker-dry-run` (as `--dry-run`: show the calls without running them; the plan is still
   written). Each call is one commit in the tracker checkout; a failed push is noted in the report and goes out with
   the next call. It never stops planning. On a batch `T<E>-B<k>`, the three calls run for each ticket, with
   `publish T<N> --plan .claude/work/T<E>-B<k>/plan.md`.
3. Done follows the merge (`conclude T<N> --file <md>`, the final Resolution, then `status T<N> Committed <merge
   sha>`; `ticket-page` → Calls; `branching.md` → worktree removal; AIUE-201, T401).

## Adversarial plan review (L tier only)

If the plan touches the `pandf` tree, `ppp/`, Jacobian or preconditioner code, a `.v` file, or the build
(`setup.py`, `Makefile.Forthon`), run the **Adversarial review loop** in `.claude/skills/end-to-end-feature/SKILL.md` with `stage: plan` before any code is written.
The review is also required, whatever the tier, for a plan whose Default results line says Changed with its own Expected impact (a numerics change that moves results; `.claude/context/physics-change.md`): the reviewer checks the declaration before the run. A plan that only implements a reviewed spec is exempt, the spec stage having checked it. Every other plan (S, and M outside those areas) skips this review: it is published and executed.
The loop records each round in the ticket's record. A revision is published, not committed: `ticket-page T<N> log
Progress "Plan revised: <what changed>"`, then `ticket-page T<N> publish` (the record cites the new date and
sha256).

## Report

Plan path (local working copy, not committed), type, tier, length in lines and complexity, whether defaults change, key risks, the ticket
record (its path, `docs/<epic>/T<N>-<slug>/record.md` in the tracker, or why it was skipped), and a confidence score (#/10) for one-pass execution.
