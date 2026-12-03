# CLAUDE.md — UEDGE (v9)

UEDGE is a 2D fluid code for edge plasma and neutrals in magnetic fusion devices. It solves for density, momentum, ion and electron temperature, potential, and neutral gas with a fully implicit Newton–Krylov solver.
The physics is written in **MPPL Fortran** (`*/*.m`). `setup.py` converts it to `.F`, and **Forthon** wraps it as the Python package `uedge` (`bbb`, `com`, `grd`, `flx`, `svr`, `api`, `aph`, `wdf`, `ppp`, `ncl`).

## Naming conventions

- **Packages** are three-letter directories. Each one has `<pkg>.v` (variables and Python-callable routines), `*.m` sources, `Package` and `PackageMake` (BASIS build files), and `<pkg>.h` (`bbb/bbb.h`).
- **Variable groups** in `.v` files are `***** GroupName:` (for example `***** Compla:` at `bbb/bbb.v:1622`). Fortran pulls a group in with `Use(GroupName)` (`bbb/pandf.m:535-544`).
- **Equation switches** are `is<eq>on`: `isnion`, `isupon`, `isteon`, `istion`, `isngon`, `istgon`, `isphion` (`bbb/bbb.v:217-222`). Their per-cell versions are `is<eq>onxy` (`bbb/bbb.v:236`).
- **Multipliers on terms** are `cf<term>`: `cfneut`, `cfvisx`, `cfvisxy` (`bbb/bbb.v:279,331,336`). Differencing methods are `meth<eq>`: 22 = central, 33 = upwind, and so on (`bbb/bbb.v:33-41`).
- **Index names:** `ix` is poloidal, `iy` is radial, `ifld` is ion species, `igsp` is gas species. Neighbours come from `ixm1(ix,iy)` and `ixp1(ix,iy)`, never from `ix-1` (`bbb/pandf_plasma_continuity.m:387-388`).
- **Saved variables** end in `s`: `nis`, `ups`, `tes`, `tis`, `ngs`, `tgs`, `phis`. The live working arrays are `ni`, `up`, `te`, and so on.
- **Physics files** in `bbb/` are split by equation: `pandf_<plasma|gas>_<continuity|momentum|energy>.m`, `pandf_boundary.m`, `pandf_potencur.m`, `pandf_jacobian.m`.

## Core code patterns

- **MPPL source layout** (`bbb/pandf_plasma_continuity.m:1-21`): `c!include` headers come first, then `IMPLICIT NONE`, local declarations, and `Use(...)` lines. `setup.py`'s `MoveDecs` rule reorders declarations ahead of the uses (`setup.py:231`).
- **Comments:** `c` in column 1 marks a full-line comment. `#` starts an inline comment and is rewritten to `!` (`setup.py:649`). Continuation lines use `.` in column 6 (`bbb/pandf.m:573-575`).
- **Fatal errors** use `call xerrab('Error in subroutine <name>: message')` (`api/fimp.m:166-168`; older stops read `'*** message ***'`, `bbb/pandf_plasma_continuity.m:29`), never a bare `xerrab("")`. Informational output uses `call remark(...)` (`bbb/convert.m:345`). There is no other error mechanism in Fortran.
- **Dynamic arrays** are declared in `.v` with a leading `_` (`_real`, `_integer`) and allocated with `call gchange("Group",0)` (`bbb/odesetup.m:88`).
- **The RHS and Jacobian go through `pandf(xc, yc, neq, time, yl, yldot)`** (`bbb/pandf.m:513`). `xc,yc = -1` evaluates the full RHS. Otherwise it evaluates locally around the perturbed cell for the finite-difference Jacobian. Loop ranges come from `initialize_ranges` (`bbb/pandf.m:31`). New terms must use those ranges and must not loop over the whole grid.
- **Shared state written inside `pandf`** must be marked `+threadprivate` in `.v` (`bbb/bbb.v:1629`), or the OpenMP RHS and Jacobian will race (or be written only when it changes; see `openmp-jacobian.md` rule 1).
- **The Python layer** (`src/uedge/`) imports with `from uedge import bbb, com` (`src/uedge/hdf5.py:2`). It reports through `print`, raises plain `Exception` (`src/uedge/hdf5.py:27`), and has no logging framework.

## Build & validation commands

```bash
# Build and install (OpenMP by default; needs gfortran with -fopenmp; on macOS set CC to a libomp-capable clang)
pip install -v .
pip install . -C "--build-option=--serial"        # what CI builds (build-test-wheel.yml: pip wheel, then tests)
pip install . -C "--build-option=--debug"         # -fcheck=all, FPE traps, -Og (setup.py:91-98)
pip install . -C "--build-option=--checkbounds"
pip install . -C "--build-option=--noopt"         # -O0, no FPE traps (round-off measurement); not with --debug
pip install . -C "--build-option=--coverage"      # serial, -O0 --coverage (gcov); writes .gcno/.gcda under build/; not with --debug; Linux links with gcc
pip install -v . -C "--build-option=--noclean"    # keeps build/ unless it holds objects of other options, compilers, .v/.h/.inc files or a foreign build (T27; uedge-gotchas.md)

# Smoke test
python -c "import uedge; from uedge import bbb; print(bbb.uedge_ver)"

# tests/yldot/ is the yldot suite (epic AIUE-9; run `pytest tests/yldot`, never `pytest tests/`); CI runs its PR tier
pip install ".[test]"                                # pytest, pytest-xdist, pytest-timeout, h5py, numpy, setuptools
pytest tests/yldot -n auto -m "not nightly"         # the PR tier (one CI shard: add --yldot-shard <family|common>)
tests/yldot/tools/coverage.sh new OUT --jobs 10      # pandf*.F and grid-setup coverage under the yldot suite (a --coverage build; testing.md)
# tests/deterministic_omp/ holds the OpenMP reproducer. The old regression suite is retired (AIUE-107, testing.md)
```

There is no linter, formatter, or type checker, and CI runs none. Compiler warnings come from `-Wconversion -fimplicit-none` (`setup.py:80-87`).

## On-demand context

| Module | Load when |
|---|---|
| `.claude/context/architecture.md` | You need the package map, the build pipeline, or the `pandf` call graph |
| `.claude/context/mppl-fortran.md` | Editing any `.m` file (dialect and conversion pitfalls) or a hand-written free-form `.F90`; the module skills point to for a source form's build errors and review checks |
| `.claude/context/variables-forthon.md` | Adding or changing a variable, group, or Python-callable routine in a `.v` file |
| `.claude/context/openmp-jacobian.md` | Touching `pandf*`, `ppp/`, Jacobian code, or anything that writes shared arrays during RHS evaluation |
| `.claude/context/testing.md` | Running, writing, or reasoning about tests and CI |
| `.claude/context/physics-workflow.md` | Adding new physics (the spec → implement → review agent pipeline) |
| `.claude/context/physics-change.md` | Any change that moves results on purpose (new or changed physics, numerics, a bug fix that moves defaults): its kind and who decides, default-off guards, the declared impact and its freeze, `impact.py` diff/switch/coverage/regen-check, owner acceptance, the `Impact:` PR line, flips |
| `.claude/context/branching.md` | Creating a branch or worktree, committing, writing a plan, review, RCA or epic document (where it goes), or touching both `.claude/`/`CLAUDE.md` and product code |
| `.claude/context/physics-models.md` | Planning, specifying, implementing or reviewing anything that touches an equation or model (index of models, switches, routines, specs) |
| `.claude/context/python-layer.md` | Editing `src/uedge/*.py` (save/restore, `rundt`, balance, packaging), or advancing, relaxing or continuing a state in time or in a parameter (`rundt`'s time-dependent and continuation solvers) |
| `.claude/context/process-tiers.md` | Coordinating tickets or an epic: tiers S/M/L, review rounds, fresh fixers, model mix, report caps, session SOP |
| `.claude/context/boundary-conditions.md` | Reading, testing, documenting or changing a boundary condition (`bbb/pandf_boundary.m`, `setwallbcarrays`, the `Bcond` group in `bbb/bbb.v`): what each selector value does, the per-cell wall arrays, out-of-range values, known issues (the only live copy; Confluence page 25067521 is a frozen archive copy, 2026-11-18, now in the tracker's `docs/archive/confluence/`) |
| `.claude/context/jacobian-locality.md` | Reasoning about the finite-difference Jacobian's window (`xlinc`, `xrinc`, `yinc`, `isjaccorall`), a yldot locality result, or a coupling that the local evaluation misses (catalogue of known non-local stencils) |
| `.claude/context/uedge-gotchas.md` | Running UEDGE from Python (Forthon arrays, `allocate()`), running several cases or decks in one process, reading species slots or saved states (inertial neutrals), writing or running `tests/yldot` families or tools (OpenMP runs through them), or recording a by-design trap (`prime` always loads it) |

## Workflow (skills and agents)

| Work | Path |
|---|---|
| Start of session | `prime` |
| New physics | agents `uedge-physics` (spec in `docs/physics_specs/`, committed with the physics change) → `uedge-reviewer` → `uedge-implementer` → `uedge-reviewer` |
| Result-moving change (new or changed physics, numerics, a bug fix that moves defaults) | `.claude/context/physics-change.md`: kind confirmed by the owner, declared impact frozen in the record, default-off guards, `impact.py switch` (or `diff`) and `coverage`, review, the `--only` release, then one flip PR per switch with `regen-check` and the `Impact:` line |
| Refactor, numerics, OpenMP, Python, build | `plan-feature` → (`uedge-reviewer` on the plan if it touches the `pandf` tree, `ppp/`, Jacobian code, `.v` or the build) → `execute` → `validate` → `code-review` → `uedge-reviewer` on the implementation → `commit` (or `end-to-end-feature`, which runs both review gates; loop in its SKILL.md). Plans, review reports, validation records and the other working documents stay in the untracked working folder `.claude/work/<KEY>/`. For a tracker ticket (`T<N>`), every step writes to the ticket's one record through `ticket-page`: the issue plus `docs/<epic>/T<N>-<slug>/record.md` in the tracker named by `.claude/tracker.toml` (Ticket section with the scope as filed); `plan-feature` publishes the plan next to it, and `execute`, `validate` and the review gates add dated progress, validation, review and decision entries at milestones, each one commit in the tracker. Never blocks a step; `--no-tracker` turns it off |
| Bug from a GitHub issue | `rca` → `implement-fix` (with its `uedge-reviewer` gate) → `commit` (RCA in `.claude/work/issue-<N>/`; `ticket-page` record, mirroring the RCA, when the issue maps to a tracker ticket `T<N>`, otherwise the RCA and the outcome as comments on the GitHub issue) |
| Large epics | Epic documents live in the tracker (`.claude/tracker.toml`) under `docs/T<E>-<slug>/`, the epic is an issue of type Epic and its tickets are sub-issues (no planning branch; local drafts in `.claude/work/T<E>/`). `create-prd` (`T<E>` or `new`; adversarial `uedge-reviewer` gate before `epic.md` is written; review rounds in its Reviews) → `spec` (files each ticket as a sub-issue with Tier, Status and "blocked by", commits `breakdown.md` and `progress.md`, creates each record with `ticket-page create`; `--records-only` backfills an epic already sliced: To Do / In Progress sub-issues only) → `batch-epic` (groups the open tickets into batched PRs by source files and reference families, one CI cycle and one regeneration per batch; owner-approved `## Batches` in `breakdown.md`; `spec` uses its grouping; `branching.md` → Batched PRs) → `run-batches` (starts the approved batches staggered around the regeneration queue and the owner's gates, resumable from the records; or tickets one by one) → `close-epic` (close-out record from the tracker and git only, `uedge-reviewer` gate, `closeout.md` in the epic's directory; the epic closes only on the owner's yes; `--dry-run` is read-only) |
| Process retrospective | `execution-report` → `system-review` (files `ai-layer` issues in the tracker: the label is the grouping, under the parent "AI-layer improvements" while it has room, `branching.md`; runs at the end of `end-to-end-feature` and `implement-fix`) |
| Fresh machine | `init-project` |
| Coordinating (any of the above) | Size each ticket with its tier (S/M/L) and follow the session SOP in `process-tiers.md`: at most ~3 background agents, only when it shortens the critical path; a fresh session per wave; fix rounds by a fresh small agent from a handoff note, never by resuming a long one; `model: sonnet` for mechanical work and verification rounds. `session_guard.py` warns when these are crossed |
| Improve the AI layer itself | `feature/v9-ai-<slug>` branch, never on a ticket branch (`branching.md`) |

## Hard rules

- Edit `.m`, `.v`, `.F90` and hand-written `.f` sources only. **Never edit generated `.F` files.** They are overwritten on every build (`*.F` is gitignored).
- **Refactoring and restructuring must not change results.** With default inputs, the output must match the pre-change code to round-off. Any difference means the refactor is wrong.
- **Physics changes may change default results**, but only on purpose. The PR has to say which defaults changed, why, and which reference cases moved. Such a change follows `.claude/context/physics-change.md` (default-off guards, a declared and checked impact).
- **The yldot reference guard reads four declaration lines from the PR description** (`tests/yldot/tools/check_reference_change.py`, `testing.md`), each with a justification: `Default results: changed`, followed by every moved `<family>:<id>` (or, per family, its count and SHA-256 digest line), and with it `Impact: <declaration source> regen <guard or diff> exit 0 sha256 <report digest>` (or `Impact: not applicable <justification>`); `Test criteria: changed` for any change to the guarded set (`tests/yldot/**` and its four workflows) other than manifests and new files under `mutations/`; `Test criteria: loosened` for a loosening as the guard defines it (larger tolerances, a changed σ, a changed or removed override or set, harness and test code, deleted files, …), which also needs the `tests/yldot/**` CODEOWNER's approval. Run the guard locally (`validate` step 3) before opening the PR.
- New physics needs an approved spec in `docs/physics_specs/` before any Fortran is written (see `physics-workflow.md`).
- **Ticket and epic working documents are never committed.** Plans, review reports and responses, validation records, RCAs, execution and system reviews, PRD copies, breakdowns, progress logs and close-out records go in the gitignored working folder `.claude/work/<KEY>/`; their lasting content goes to the ticket's record in the tracker named by `.claude/tracker.toml` (`ticket-page`: the issue plus `docs/<epic>/T<N>-<slug>/record.md` and `plan.md`/`rca.md`; an epic's `epic.md`, `breakdown.md`, `progress.md` and `closeout.md` under `docs/T<E>-<slug>/`). Only physics specs (`docs/physics_specs/`) are committed. Work without a ticket record puts its review summary in the PR description. Ticket work runs only in explicit worktrees (never the Agent tool's `isolation: "worktree"`), and whatever must outlive the working folder is in the record (or `../uedge-wt/data/<KEY>/`) before a worktree is removed: the folder goes with the worktree (`.claude/context/branching.md`). The work before the tracker (Jira AIUE keys, Confluence page ids) is archived read-only as Markdown in the tracker's `docs/archive/` (T164); Jira and Confluence are no longer read or written.
- Run the `validate` skill (build, smoke test, the yldot suite, plus the OpenMP test flow when the `pandf` tree changed and the serial bitwise check when Fortran, `.v` or `ppp/` changed) before opening a PR. Report failures verbatim.
- Branches: `feature/v9-*` or `bugfix/v9-*` off `v9-develop`, rebased before merge. Never commit to `main`, `develop`, `v9-main`, or `v9-develop` (`doc/workflow.md`, `CONTRIBUTING.md`).
- **One branch (and worktree, with its own venv) per ticket:** `feature/v9-T<N>-<slug>` (or `bugfix/v9-T<N>-<slug>`) for a tracker ticket, `bugfix/v9-issue-<N>-<slug>` for GitHub issues (legacy: `feature/v9-<KEY>-<slug>` for a Jira ticket that was In Progress at the switch to the tracker). **AI-layer process changes** (skills, agents, hooks, settings) go only on `feature/v9-ai-<slug>`. A ticket branch may touch `CLAUDE.md`/`.claude/context/` only to keep them factually in line with its own code change, with the commit trailer `AI-layer: code-facts`. The PreToolUse hook enforces this on every `git commit` in this repository (`.claude/context/branching.md`).
- Every new user-facing variable gets a units bracket and a `#` description in `.v`. Forthon builds the Python docs from them.
- **Keep the AI layer true.** A change that moves, renames or adds code that `CLAUDE.md` or `.claude/context/` describe updates them on the same branch (`physics-models.md` for models and switches, `architecture.md` for files and build steps). `uv run .claude/hooks/check_context_refs.py --changed origin/v9-develop` must be clean before a PR (`validate` runs it). Write a path in the tracker checkout in full from its root (`docs/…`), which the drift check skips; a shortened one with a `/` (such as confluence/index.md) is read as a repo path and reported MISSING (T168).

## Miscellaneous / Gotchas

<!-- Running list — add entries as you discover things the agent repeatedly misunderstands. Traps that bite only when running or reading cases go in .claude/context/uedge-gotchas.md -->
- **UEDGE's by-design traps** are in `.claude/context/uedge-gotchas.md` (load on demand, table above): Forthon's runtime (unallocated arrays, `allocate()`, `sys.argv`), several cases in one Python process (`newgeo`, carried-over settings, `isgindx`, decks that allocate early), inertial neutrals in the ion arrays (`iigsp`, `ng(,,1)` a copy of `ni`), Linux builds that call libmvec give results that follow the CPU vendor (`rcpps`: Intel and AMD differ by round-off; the build avoids it since AIUE-211), and the yldot harness pinning OpenMP to one thread.
- The MPPL converter does **plain substring replacement** (`setup.py:648-674`). It turns `float` into `real`, `#` into `!` (including inside strings), `break` into `exit`, and `while (` into `do while (`. Avoid identifiers and strings that contain these tokens.
- Adding a new `.m` file needs edits in three places: both the dependency list and the `-f` list in `Makefile.Forthon:27-28`, and the package's `Package` `SM =` list for BASIS (`bbb/Package`).
- `*.f` and `*.c` are gitignored (`.gitignore`), but `com/*.f`, `ncl/*.f` and `uedgeC_Forthon.c` are tracked sources. A new `.f` or `.c` file needs `git add -f`.
- The bundled `real` is double precision (Forthon `--realsize` defaults to 8, gfortran gets `-fdefault-real-8`). Do not add `real*8` or `dfloat`; `dfloat` is rewritten to `real`.
- `import uedge` executes `./.uedgerc.py` or `~/.uedgerc.py` if either exists (`src/uedge/__init__.py:59-67`), which can silently change state in tests.
- `com.iprint = 0` silences solver output (`com/com.v:709`).
- `.claude/settings.json` runs its hooks through `uv run`, so `uv` must be on PATH. The `.claude/` scripts carry inline metadata (`# /// script`), so plain `uv run` is safe for them; a script without it, such as `tests/yldot/tools/*.py`, makes `uv run` treat the checkout as a project: it creates `.venv` and tries to build `uedge`, and the hook then refuses `rm -rf` of it in a ticket worktree. Run those with the venv's `python`, or `uv run --no-project` (probed 2026-11-10, AIUE-244). The post-tool hook appends every tool call to `logs/post_tool_use.jsonl` (gitignored). Three layers can refuse a Bash command:
  - **The pre-tool hook** (messages start `BLOCKED`; the whole policy is `.claude/hooks/pre_tool_use.py`) refuses: a command, or a Read/Edit/Write/Grep/Glob path, naming a secret (`.env`-style paths, keys, `.ssh/`, `.netrc`; the `.env` match ignores case and needs no path, so any `.env` or `.Env` in a command is refused too, such as docker's `{{.Config.Env}}` or the same words quoted in a ticket-page entry: reword it); a command that reads the environment (`printenv`, `env` at the start of a command, `echo` of a `$…KEY`/`TOKEN`/`SECRET`-style variable, any mention of `os.environ` or `process.env`, even inside a heredoc); `rm -rf` outside this repo (the session's project directory, `CLAUDE_PROJECT_DIR`; when the session runs from the main checkout, ticket worktrees under `../uedge-wt/` are outside it, so remove a worktree with `git worktree remove --force`), on the repo root or `.git/`, or on a target it can't resolve (`$VARS`, `` `cmd` ``, `<(…)`, `xargs`, `find -exec`); and a `git commit` in this repository that breaks the branch policy (`.claude/context/branching.md`).
  - **Claude Code's permission check** (auto mode, `.claude/settings.json`) refuses other shapes it can't read statically. Seen so far: `$VAR` in path or git-argument positions, `VAR=… cmd` prefixes such as `HOME=…`, multi-step loops with process substitution, a publishing `regenerate-references.yml` dispatch (`gh workflow run … -f publish=true`, "Destructive or Unwanted Actions": the owner runs it, the agent hands over the exact command, `.claude/skills/execute/SKILL.md` step 2e; T306, T324), and `git push --force-with-lease` ("Git Destructive": the owner runs it; an agent only when the owner's own message in the current turn contains that exact command with the old sha in the lease, and then unchanged, once and only if `git ls-remote` shows the remote still at that sha, `.claude/context/branching.md` → Stacked tickets; T175).
  - **Worktree isolation** (a session that ran `EnterWorktree`) refuses git commands it can't prove stay in the worktree ("This session is isolated in the worktree … refusing to run it"): `git -C` another checkout, git or `gh` output piped into `awk` or `python`, a heredoc script that also writes files, or a compound command touching another branch (AIUE-88). Seen in AIUE-211 (AIUE-219), not only for git: any command whose operand is a `$VAR` or `$(…)` ("a value computed at runtime"), a compound command that runs a venv's python after a file copy ("a program assembled at runtime"), and a long `--jq` filter inside a compound command. Run git from the worktree as plain commands and filter with `grep`; spell paths out and keep such commands separate.
  - The workaround for all three: write the steps to a script file in the scratchpad (or edit files with the Edit tool) and run it with literal paths. Code that needs its own `HOME` sets it itself, as the yldot harness does (`tests/yldot/harness/process.py`). Such a script starts with `set -eu` and changes directory only as `cd <literal dir> || exit 1`: a failed `cd` otherwise runs the rest, git included, in the session's worktree (AIUE-237: in AIUE-104 a replay script detached the ticket worktree's HEAD).
- **The Bash tool runs zsh**, which does not word-split an unquoted `$VAR`: after `k="serial-baseline serial"`, `build.sh $k` gets one argument, not two. Pass options inline, use an array (`opts=(--a --b); cmd "${opts[@]}"`), or put loops in a `#!/bin/bash` script, and dry-run a build helper with `echo` before starting a batch of builds.
