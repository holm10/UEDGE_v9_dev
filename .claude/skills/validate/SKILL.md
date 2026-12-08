---
name: validate
description: Run UEDGE's quality gate — serial build (as CI), import smoke test, the yldot suite (`tests/yldot`), the version-compatibility data check (`tests/compat`, change log and declarations), the AIUE-8 OpenMP test flow when RHS/Jacobian code changed, the serial old-vs-new bitwise check when Fortran, `.v` or `ppp/` changed, the impact check of a change that moves results on purpose, and the changed-line coverage check of every change to a `.m`, `.F90` or `.f` source — and report health with ✅/❌. Use before opening a PR and at the end of execute/implement-fix.
argument-hint: [nightly] [--omp] [--ticket T<N>[,T<M>...]] [--no-tracker] [--tracker-dry-run]
---

# Validate

Run the UEDGE gate and report results. Mirror CI (`.github/workflows/build-test-wheel.yml`) so "green
locally" means "green in CI". Commands and background: `CLAUDE.md` → *Build & validation commands*,
`.claude/context/testing.md`.

Arguments: `$ARGUMENTS`. Step 3 runs the yldot suite's PR tier; `nightly` adds the nightly tier (required for an
L-tier change); `--omp` forces step 4.

This is the **full gate**: run it once a change is complete, not after every edit. While iterating, run the subset
(one case, two thread counts, the one affected suite) and leave heavy matrices to CI (`.claude/context/testing.md` →
Fast iteration).

**Scope of a process-only diff** (T167). When every file line of `change_kind.py --range origin/v9-develop...HEAD`
(step 0) is `process` and none is a script (`*.py`, `*.sh`), a hook, a test or a workflow, i.e. Markdown and config
only, steps 1-3 and 3b report `n/a (process-only diff)` and steps 4-6 are skipped as usual: no build or yldot run can
see the change. Step 0 still runs. A diff that changes a hook or helper script runs that script's tests instead of steps 1-3
(`.claude/hooks/README.md` names each hook's test; the `ticket-page` skill has `selftest.sh`).

**Scope of a workflow-only diff** (T212, T362). A diff that changes `.github/workflows/*` files (the process
`claude-*.yml` ones included) and otherwise only files the process-only scope allows (no product source, `setup.py`,
`pyproject.toml`, `tests/`, script or hook) also skips steps 1-3 and 3b locally: no local build or suite runs a
workflow. It is judged by actionlint (`uvx --from actionlint-py actionlint <file>` from the worktree root, exit 0)
and by the workflow's CI run on the PR, whose result the report quotes; step 0 still runs, and steps 4-6 are skipped
as usual. The Build, Smoke, yldot and Compat data lines read `n/a (workflow-only diff: actionlint exit <code>, CI run
<id>)`.

## 0. Branch hygiene

Immediately before the full run, `git fetch origin v9-develop`. If it moved past the branch's merge base (`git
merge-base HEAD origin/v9-develop` is not `origin/v9-develop`'s sha), rebase first and re-run the drift check below,
so the gate runs on the tree the PR will merge (AIUE-204: the base moved twice during AIUE-103, and one full run was
repeated). If the base moved after the gate ran and the new commits touch only `.claude/`, `CLAUDE.md` or other files
no build or test reads, rebase, rerun the drift check, and record in Progress that
`git diff <validated sha> HEAD -- . ':(exclude).claude' ':(exclude)CLAUDE.md'` is empty: the gate stands. Any other
file on the base (product, `tests/`, workflows) means the gate runs again on the rebased tree (T225).

```bash
uv run .claude/hooks/change_kind.py --range origin/v9-develop...HEAD
```

❌ if it reports a VIOLATION, i.e. the wrong kind of change on this branch, or a working document (plan, review,
RCA, validation record) committed on it (`.claude/context/branching.md`). Report it verbatim. ⚠️ for a `WARNING:
PR size budget` line (too many files or lines outside product source and tests, a file over 1 MB, data-like files):
not a failure, but move raw data out of the branch (summarise it in the ticket's record) or justify it in the PR. A ticket started before
working documents left git fails here until they are removed: follow `branching.md` → "Tickets started before this
rule" (their content to the record, the tag `archive/<KEY>-docs`, then `git rm`).

```bash
uv run .claude/hooks/check_context_refs.py --changed origin/v9-develop
```

❌ on any BROKEN, STALE, MOVED, NEW or MISSING line: the AI layer's description of the code is now wrong. Fix it on this
branch: `--fix` handles moved line numbers; anything else means re-reading the claim and rewriting it. Then lock
it with `--update` and commit with the trailer `AI-layer: code-facts`. Also list the "docs that cite files changed"
output: re-read those passages and confirm they are still true (⚠️ until you have). In a worktree, make sure the active venv belongs to this worktree (`python -c "import uedge; print(uedge.__file__)"`).

## 1. Build (serial, as CI)

```bash
pip install -v --no-build-isolation . -C "--build-option=--serial" > /tmp/uedge-build.log 2>&1; echo "pip exit $?"
tail -30 /tmp/uedge-build.log
```

`pip exit` other than 0 is ❌ whatever the log tail shows (no pipe hides the status; T299).

Build in the worktree's own venv, with its `bin` first on `PATH` (the build runs `Forthon3` from `PATH`), and with
the install mode of the base venv it is compared with: same Python, same
Forthon/numpy/setuptools, `--no-build-isolation`, same `CC` (`.claude/context/testing.md` → "Compared builds use one
install mode"). A venv with none of them installed yet: `pip install "forthon>=0.10.7" numpy setuptools h5py` first.

- ❌ on any compile error. Report the first error **mapped back to its hand-written source** (the form's module →
  Build errors and review checks; never fix a generated file).
- List any **new** `-Wconversion` / implicit-typing warnings in files you touched.

**An earlier build counts** for steps 1-2 when it is this step's build and nothing it installs changed since (a
tests-only, `docs/` or `doc/` diff, neither installed; T171: T18 and T27 decided it by hand; `doc/` T354). Read its
installed record, without importing uedge:

```bash
python -c "import json, importlib.util, pathlib; p = pathlib.Path(importlib.util.find_spec('uedge').origin).parent / '_build_info.json'; i = json.loads(p.read_text()); print(i['git_sha'], i['git_dirty'], i['options'])"
git diff --name-only <git_sha> -- . ':!tests' ':!.claude' ':!CLAUDE.md' ':!docs' ':!doc'
git ls-files -o --exclude-standard -- . ':!tests' ':!.claude' ':!CLAUDE.md' ':!docs' ':!doc'
```

It counts only when all of these hold; otherwise rebuild:
- it is a plain `pip install .` (not editable, which imports the live tree) whose `options` are the serial default:
  `serial` true and `debug`, `noopt`, `coverage`, `checkbounds` false (`setup.py:717`);
- `git_sha` is a sha (not `None`) and `git_dirty` is `False`;
- the `git diff` exits 0 and prints nothing (it compares the working tree with the build's commit, so uncommitted edits
  count; an unknown sha exits 128 with nothing on stdout, probed);
- `git ls-files -o` prints nothing: neither `git diff` nor `git_dirty` sees an untracked file, and one under
  `src/uedge/` is installed (probed).

Report `✅ build <sha> reused (no installed file changed)`. Steps 4-5 keep their own rule: `serial_check.py` refuses
builds older than HEAD (T27 rebuilt both venvs for a docs commit).

## 2. Smoke test

```bash
python -c "import uedge; from uedge import bbb, com; print(bbb.uedge_ver)"
```

If new variables/routines were added in a `.v` file, also confirm they are visible:
`python -c "from uedge import bbb; print(bbb.<newvar>)"`.

## 3. yldot regression suite (`tests/yldot`, epic AIUE-9)

In the worktree's own serial venv (step 1), from the worktree root:

```bash
pip install -q pytest pytest-xdist pytest-timeout h5py   # the [test] extra's plugins; uedge is not reinstalled
pytest tests/yldot -n auto -m "not nightly"   # the PR tier, 8 min at -n 8 (T267, macOS arm64); never `pytest tests/`
```

`-n` needs pytest-xdist: without it pytest exits 4 (`unrecognized arguments: -n`; T264, T348).

`pytest tests/yldot` (no `-m`) adds the nightly tier: run it with `nightly` (any L-tier change), as `pytest
tests/yldot -n <N> --dist worksteal`. Without `--dist worksteal` xdist leaves the slow locality variants (imp7's,
minutes each) queued on one worker while the others idle (T27: stopped at 12797 of 12884 after 3 h, all 12899 in 44 min
with `worksteal`; T169, T17; `testing.md` → the nightly CI shards; T184). The session fetches
the reference data first and nothing skips (`.claude/context/testing.md` → the yldot bullets). Reading the result
(the **defaults rule**, `CLAUDE.md` → Hard rules):
- A `test_default.py` failure means the defaults moved. Refactor: ❌. Physics or bug fix: ⚠️ only for the
  `<family>:<id>` entries the plan or RCA names, ❌ for any other.
- `test_manifest_inventory` failing with `missing:` after a new `+input` variable: regenerate its variant
  (`.claude/context/physics-workflow.md` → A new switch in the yldot suite). For the new guard switches of a change
  that moves results on purpose, before its `--only` release, these `missing:` entries are the expected ⚠️ of the
  guards-off proof (`.claude/context/physics-change.md` → The order of steps), and every other failure is ❌.
- On a macOS `-O3` build the `BuildLimitWarning`s that `testing.md` lists as known (search it for `BuildLimitWarning`s:
  the PR-tier bullet of the yldot suite, for both tiers) are recorded limits: ⚠️, not ❌; any other is the change's. That list is the only copy (T192
  spent a base-tree check on two that only it named; T214).
- A failure that the base venv's run shows too is ⚠️ pre-existing (quote it and say so); any other is the change's.
- An installed host preview (a manifest with `release` null) fails `test_manifests_with_data` by design: run the PR
  tier on the committed manifests (move the preview's manifest and `.h5` aside first), and the family's shard against
  the preview separately (T237).
- Never pass `--yldot-no-fetch`, and never edit a tolerance, override, manifest or `family.toml` to get green. A test,
  variant or block that behaves irregularly goes to the epic owner (AIUE-9 decision 23).

When the branch changes anything under `tests/yldot/`, or adds or modifies a `.m`, `.F90` or `.f` outside `tests/`
(its `required:` line then names `Coverage:`, step 6), also run the reference guard, as CI does: `v9-develop`'s copy
of the guard and of `tests/yldot/harness/manifest.py` judges the PR (`testing.md` → The reference guard in CI).
Write the PR description to a file and run the steps from a script file with absolute paths (the permission check
refuses a `VAR=… cmd` prefix, `CLAUDE.md` → Gotchas):

```bash
cd <ticket worktree> || exit 1
git fetch origin v9-develop
git worktree add --detach <scratchpad>/guard-base origin/v9-develop
cd <scratchpad>/guard-base || exit 1
PR_BODY="$(cat <pr description file>)" python tests/yldot/tools/check_reference_change.py check \
    --base origin/v9-develop --head <ticket HEAD sha> --repo <ticket worktree> --no-download
cd <ticket worktree> && git worktree remove --force <scratchpad>/guard-base
```

Running the branch's own copy (`--head HEAD` from the ticket worktree) is a preview only. When the PR changes
`tests/yldot/harness/manifest.py`, `tests/yldot/harness/store.py` or the guard, run both copies and report both
`required:` lines: the branch's copy can pass where the required check fails (AIUE-257, T48).

Report its `required:` line. Exit 1 means the description lacks a declaration it names (`CLAUDE.md` → Hard rules).

## 3b. Version-compatibility data (when the diff touches `*.m`, `*.F90`, `*.f`, `*.v`, `src/uedge/` or `tools/compat/`)

The rules, the two declaration lines and how an entry is added: `.claude/context/testing.md` → Version-compatibility
declarations and change-log entries (epic T159).

1. In step 1's serial venv, from the worktree root: `pytest tests/compat` (seconds). ❌ on any failure: it validates
   `changes.json` and `dev.json` against the schema, and `test_committed_dev_json_is_this_build` compares a fresh
   dump of this build with the committed `dev.json` (the local form of the build check, T262): a `.v` default
   changed without regenerating `dev.json` fails there.
2. The data check (T261), when `git cat-file -e origin/v9-develop:tools/compat/check_defaults.py` succeeds:
   `v9-develop`'s copy, as CI runs it, from the same detached base worktree and PR description file as step 3's
   reference guard (one script file for both), with the arguments its `--help` prints; ✅ on exit 0, ❌ otherwise
   (quote what it names). Before T261 has merged: check rules (a)-(h) of that section by hand against `git diff
   origin/v9-develop...HEAD -- '*.v' src/uedge/compat/` and the description draft; ⚠️ `checked by hand (no
   checker on the base)`.
3. Report the `Models removed:` and `Compat criteria:` lines the description needs, as step 3 reports `required:`.

## 3c. Wheel content (optional: when the diff adds or moves files the package ships, such as JSON or tables)

A data directory is listed in `pyproject.toml` `packages` with its package-data glob (`python-layer.md` →
Packaging). Build a wheel with build isolation, from the worktree root, into a new scratch directory (a venv made by
`build_uedge.sh` has no setuptools, so `--no-build-isolation` fails there; T254, T370):

```bash
pip wheel --no-deps -w <scratch> . -C --build-option=--serial > <scratch>/wheel.log 2>&1; echo "pip wheel exit $?"
grep -c "would be ignored" <scratch>/wheel.log      # 0
unzip -l <scratch>/uedge-*.whl | grep <data dir>     # each new file listed
```

✅ on exit 0, a count of 0 and every new file listed (probed at 58e2e9f7: exit 0, 0, `uedge/compat/data/` and its
`snapshots/` listed; 2 min on macOS arm64). It is not a line of the report: quote it under the Compat data line.

## 4. OpenMP check (when the `pandf` tree or what it calls to unpack `yl` (`architecture.md` → RHS evaluation order), `ppp/`, or any `+threadprivate` var changed, or `--omp`)

The AIUE-8 test flow (`tests/deterministic_omp/README.md` → Test flow). It needs a default (OpenMP) build of this
worktree, in a venv of its own beside the serial one (one venv per build kind), and on macOS also the base OpenMP
venv of the branch point (`.claude/context/testing.md` → Fast iteration). Run the same command with each, from the
worktree root, with an absolute `<venv>` and an absolute, new `--out` (the workers run in their own directories,
so a relative path fails every run with ERROR):

```bash
<venv>/bin/python tests/deterministic_omp/harness/cli.py flow --python <venv>/bin/python \
    --out <worktree>/.claude/work/<KEY>/flow-<base|new>   # quick set: tebox and full at 2 and 4 threads, about 2 min
```

- **Linux:** ✅ on exit 0.
- **macOS:** `full` fails on the base too, from the documented C2 round-off (`.claude/context/openmp-jacobian.md`).
  ✅ when the change's summary table equals the base's: verdict, agreement and determinism of every group, and the
  mismatch rows and first mismatch of every deterministic one (a nondeterministic group's cell moves from run to
  run). ❌ for any group that differs (owner, 2026-10-24, AIUE-102).
- Exit 2 (ERROR, the flow cannot judge) is ❌ everywhere. The `jacrhs` arm is report-only (epic AIUE-70).
- The gate is `build-test-omp.yml`'s run on the PR (Linux, bitwise): quote its result.

While iterating, `--configs tebox --threads 4` takes about 5 s (it passed bitwise on macOS at 45ee607; it did not
at 0fac655, `tests/deterministic_omp/README.md`, so judge it against the base too). When the change touches
`ppp/` or the Jacobian, run `--all` (every configuration at 2, 4 and 8 threads) once, judged the same way. The flow
has one case, the AIUE-8 single-null deck, so for X-point or boundary code also run a double-null case with the
diagnostics of `.claude/context/openmp-jacobian.md` → "Verifying a change touches this correctly" (a diagnostic,
not the gate).

## 5. Serial old-vs-new bitwise check (when `change_kind.py --range` lists a Fortran source on its `HIGH-RISK` or `FORTRAN` line, or a `.v` file or `ppp/` changed; a build file alone on the `HIGH-RISK` line does not count)

Run `tests/deterministic_omp/harness/serial_check.py` against base venvs of the branch point, as in
`.claude/context/testing.md` → "Serial old-vs-new bitwise check" (four venvs from clean committed trees). Base venvs
come from a persistent `uedge-wt/base-<sha>` worktree (`testing.md` → Reuse builds), never a scratch one:
`serial_check` reads each venv's install source, and a removed worktree makes the gate `INCOMPLETE … source unknown`
(T225). ✅ on
`RESULT: AGREE (bitwise identical; complete gate)`. For an intended change to results (a bug fix or physics that is
meant to move cases), ⚠️ when exactly the cases the plan or RCA names move, ❌ for any other. Quote the `RESULT` line.

Build the compared venvs from the final committed HEAD, code and code-facts included. A fix after the gate, even a
comment, needs a rebuild before the gate counts (`RESULT: INCOMPLETE … build older than HEAD`). Keep review-minor
fixes to comments on existing lines where possible, so the AI layer's line references don't move.

## 6. Impact and coverage (impact: results moved on purpose, the plan, RCA or spec has `impact` blocks; coverage: every change that adds or modifies a `.m`, `.F90` or `.f` outside `tests/`)

The final runs of `.claude/context/physics-change.md` → The order of steps, steps 7-8, on the committed HEAD, from
the worktree root with the stored references of the merge base installed (step 3's fetch). `<decl>` is the
declaration's path relative to the worktree root (`docs/physics_specs/<feature>.md`, or the working copy
`.claude/work/<KEY>/rca.md` or `plan.md`), `<out>` a new absolute directory under `<uedge-wt>/data/<KEY>/`.
Items 1-2 run for a change that moves results on purpose; item 3 for every change to those Fortran sources, a
refactor or a fix that moves no result included (T358).

1. Before any run: the record holds the owner's kind entry and the freeze entry (`physics-change.md` → The freeze).
   Missing: ❌, do not run.
2. `python tests/yldot/tools/impact.py switch --declaration <decl> --variants all --jobs <N> --out <out>` for switch
   guards (add `--python <venv>/bin/python` to use step 1's build when its record names HEAD and a clean tree), or
   `impact.py diff --declaration <decl> --variants all --jobs <N> --out <out>` for `Guard: diff`. Add
   `--owner-variants` when the declaration's Families names dnull_imp2, large_dd2c or imp7. ✅ on exit 0; ❌ on exit 1
   or 2 (quote the refusal); exit 3 is the owner's (⚠️ until an `Accepted` line, in one of `physics-change.md` → Exit 3's
   forms (the run/part form for a block in a run or part the declaration did not name, T359), with its Owner entry
   and a re-run at exit 0, with `--change` as `physics-change.md` step 7 says; never widen the declaration). The
   flag differences of the declared yldot blocks in their equations' off variants are derived, listed apart in
   `impact.md` and never exit 3 (`physics-change.md` → The declaration, equation-off variants).
3. When the change adds or modifies `.m`, `.F90` or hand-written `.f` files outside `tests/`: `python
   tests/yldot/tools/impact.py coverage --declaration <decl> --variants all --jobs <N> --out <out2>` (same
   `--owner-variants` rule). `<decl>` is the spec, the RCA's or plan's `Guard: diff`, a numerics plan's switch
   blocks, or, for a change that predicts no result, one `Guard: none` block with `Families: all` (judged on every
   family; `physics-change.md` → Coverage and dispositions) in the PR description draft or the plan; for every
   `<decl>` but a spec, the PR description carries the blocks themselves, since CI cannot read the tracker: for an RCA
   or plan, the text frozen in the record plus only the `Accepted` and `Untaken` lines added since (T373). ✅ on
   exit 0; exit 3
   names each untaken statement without an `Untaken` line: ⚠️ until the owner's `deferred` line or an `unreachable`
   line with its cited reason and a re-run at exit 0. The PR's `Coverage:` line names the spec or `description`
   (`physics-change.md` → The PR description lines); `coverage-check.yml` runs the check again on the PR.
4. Record the printed lines (`Impact: … exit <code> sha256 <digest>`, `coverage: … exit <code> sha256 <digest>`)
   and the `<out>` directories in the ticket's Validation entry; the reviewer checks the reports against these
   digests.

## Report

```
UEDGE validation — <branch> @ <short sha>
  Build (serial) ........ ✅/❌  <first error or "n warnings in touched files">
  Smoke import .......... ✅/❌  uedge_ver=<…>
  yldot suite ........... ✅/⚠️/❌  <passed/failed, moved <family>:<id>; guard: required declarations or "not run">
  Compat data ........... ✅/⚠️/❌/skipped  <tests/compat result; data check exit or "by hand"; Models removed / Compat criteria lines needed>
  OpenMP flow ........... ✅/❌/skipped  <arm verdicts, new vs base on macOS; build-test-omp.yml run; or why skipped>
  Serial bitwise ........ ✅/⚠️/❌/skipped  <RESULT line, moved cases, or why skipped>
  Impact ................ ✅/⚠️/❌/skipped  <the printed Impact: line and <out>, or "no declaration">
  Coverage .............. ✅/⚠️/❌/skipped  <the printed coverage: line and <out2>, or "no changed .m/.F90/.f">
  Branch / AI-layer facts ✅/⚠️/❌  <policy violations; drift check result; docs re-read>
Overall: ✅ READY / ❌ NOT READY
```

For a process-only diff (Scope, above) the Build, Smoke, yldot and Compat data lines read `n/a (process-only diff)`, and a changed
hook or helper adds a line with its tests' result. For a workflow-only diff they read `n/a (workflow-only diff: …)`
(Scope of a workflow-only diff, above).

Quote failing output verbatim. Never loosen tolerances or skip a suite to get green.

Longer validation records and run protocols (full logs, per-case tables) go in the ticket's working folder
`.claude/work/<KEY>/validation/` (`<slug>` without a ticket): local, never committed. What must last goes in the
ticket's record (below): the report block and every failure verbatim.

## Ticket record

The tracker key `T<N>` comes from `--ticket T<N>` (callers pass it: `execute`, `implement-fix` and
`end-to-end-feature` always do, since a `bugfix/v9-issue-<N>-…` branch has none), else from the branch name
(`feature/v9-T<N>-…`, `bugfix/v9-T<N>-…`), else from the `**Ticket**` line or the H1 of the plan or RCA in the
worktree's working folder (`.claude/work/*/`). A batch branch (`feature/v9-T<E>-B<k>-…`, or
`feature/v9-ai-T<E>-B<k>-…`) gives no key (its `T<E>` is
the epic, which has no record): `--ticket T<a>,T<b>,…` names the batch's tickets, and each gets its own Validation
entry, with the `<family>:<id>` entries its commit moved (`branching.md` → Batched PRs). No key: no record (the report block then belongs in the PR
description). With a key, run `ticket-page T<N> log Validation "<entry>"` from the worktree (`uv run
.claude/skills/ticket-page/ticket_page.py --caller validate log T<N> Validation "<entry>"`): the report block's lines
with the branch tip, and for each ❌ the failing output verbatim, trimmed to the failing part (the first error, the
mismatching fnrm or variable lines). When `validate` was run on its own, also `ticket-page T<N> progress "validate:
<Overall line>"`. Each call is one commit in the tracker checkout.
`--no-tracker` skips it; `--tracker-dry-run` shows the helper commands instead of running them (the helper itself
has no dry-run flag; nothing is written). A failed
call is noted under the report and never changes the verdict.
