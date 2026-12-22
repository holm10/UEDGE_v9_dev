# CLAUDE.md — UEDGE (v9), YOLO line

This is the **YOLO line** of UEDGE (tracker epic T455): the branch `yolo/main` on the holm10 fork, started from the
source-only snapshot `src/v9.0.0-beta.2-pre-T107` (`c0e92311`, tag `yolo/v0.0-base`), where agents fix bugs and
improve UEDGE without the guarded line's gates (no yldot suite, reference regenerations, impact declarations, CI or
releases). The source rules below are the guarded line's and still hold; the process is the YOLO process.

UEDGE is a 2D fluid code for edge plasma and neutrals in magnetic fusion devices. It solves for density, momentum, ion and electron temperature, potential, and neutral gas with a fully implicit Newton–Krylov solver.
The physics is written in **MPPL Fortran** (`*/*.m`). `setup.py` converts it to `.F`, and **Forthon** wraps it as the Python package `uedge` (`bbb`, `com`, `grd`, `flx`, `svr`, `api`, `aph`, `wdf`, `ppp`, `ncl`).

## Naming conventions

- **Packages** are three-letter directories. Each one has `<pkg>.v` (variables and Python-callable routines), `*.m` sources, `Package` and `PackageMake` (BASIS build files), and `<pkg>.h` (`bbb/bbb.h`).
- **Variable groups** in `.v` files are `***** GroupName:` (for example `***** Compla:` at `bbb/bbb.v:1745`). Fortran pulls a group in with `Use(GroupName)` (`bbb/pandf.m:541-550`).
- **Equation switches** are `is<eq>on`: `isnion`, `isupon`, `isteon`, `istion`, `isngon`, `istgon`, `isphion` (`bbb/bbb.v:271-276`). Their per-cell versions are `is<eq>onxy` (`bbb/bbb.v:290`).
- **Multipliers on terms** are `cf<term>`: `cfneut`, `cfvisx`, `cfvisxy` (`bbb/bbb.v:340,392,397`). Differencing methods are `meth<eq>`: 22 = central, 33 = upwind, and so on (`bbb/bbb.v:33-48`).
- **Index names:** `ix` is poloidal, `iy` is radial, `ifld` is ion species, `igsp` is gas species. Neighbours come from `ixm1(ix,iy)` and `ixp1(ix,iy)`, never from `ix-1` (`bbb/pandf_plasma_continuity.m:626-627`).
- **Saved variables** end in `s`: `nis`, `ups`, `tes`, `tis`, `ngs`, `tgs`, `phis`. The live working arrays are `ni`, `up`, `te`, and so on.
- **Physics files** in `bbb/` are split by equation: `pandf_<plasma|gas>_<continuity|momentum|energy>.m`, `pandf_boundary.m`, `pandf_potencur.m`, `pandf_jacobian.m`.

## Core code patterns

- **MPPL source layout** (`bbb/pandf_plasma_continuity.m:1-21`): `c!include` headers come first, then `IMPLICIT NONE`, local declarations, and `Use(...)` lines. `setup.py`'s `MoveDecs` rule reorders declarations ahead of the uses (`setup.py:232`).
- **Comments:** `c` in column 1 marks a full-line comment. `#` starts an inline comment and is rewritten to `!` (`setup.py:650`). Continuation lines use `.` in column 6 (`bbb/pandf.m:592-594`).
- **Fatal errors** use `call xerrab('Error in subroutine <name>: message')` (`api/fimp.m:166-168`; older stops read `'*** message ***'`, `bbb/pandf_plasma_continuity.m:29`), never a bare `xerrab("")`. Informational output uses `call remark(...)` (`bbb/convert.m:347`). There is no other error mechanism in Fortran.
- **Dynamic arrays** are declared in `.v` with a leading `_` (`_real`, `_integer`) and allocated with `call gchange("Group",0)` (`bbb/odesetup.m:90`).
- **The RHS and Jacobian go through `pandf(xc, yc, neq, time, yl, yldot)`** (`bbb/pandf.m:519`). `xc,yc = -1` evaluates the full RHS. Otherwise it evaluates locally around the perturbed cell for the finite-difference Jacobian. Loop ranges come from `initialize_ranges` (`bbb/pandf.m:31`). New terms must use those ranges and must not loop over the whole grid.
- **Shared state written inside `pandf`** must be marked `+threadprivate` in `.v` (`bbb/bbb.v:1752`), or the OpenMP RHS and Jacobian will race (or be written only when it changes; see `openmp-jacobian.md` rule 1).
- **The Python layer** (`src/uedge/`) imports with `from uedge import bbb, com` (`src/uedge/hdf5.py:2`). It reports through `print`, raises plain `Exception` (`src/uedge/hdf5.py:27`), and has no logging framework.

## Build & check commands

```bash
# Build and install into the worktree's venv (OpenMP by default; needs gfortran with -fopenmp; on macOS set CC to a libomp-capable clang)
pip install -v .                                   # OpenMP build (.venv-omp in ../uedge-wt/yolo)
pip install . -C "--build-option=--serial"        # serial build (.venv in ../uedge-wt/yolo)
pip install . -C "--build-option=--debug"         # -fcheck=all, FPE traps, -Og (setup.py:92-99)
pip install . -C "--build-option=--checkbounds"
pip install . -C "--build-option=--noopt"         # -O0, no FPE traps (round-off measurement); not with --debug
pip install . -C "--build-option=--nofma"         # adds -ffp-contract=off (no FMA): level N of a YOLO refactor step's round-off check (T481)
pip install . -C "--build-option=--coverage"      # serial, -O0 --coverage (gcov); not with --debug
pip install -v . -C "--build-option=--noclean"    # keeps build/ between builds

# Smoke test
python -c "import uedge; from uedge import bbb; print(bbb.uedge_ver)"

# YOLO checks (tools/yolo/, plain Python, not installed): convergence comparison, balance report, Jacobian check,
# instability scan (epic T455 F5-F8)
python tools/yolo/reconverge.py --help
# Refactor steps of the interface layer (T481): start-state yldot + Jacobian of two builds bit for bit (levels B/N/R),
# RHS and Jacobian timing (ABAB), the REACH stencil lint and window report, and the three together per step
python tools/yolo/yldot_bit.py --a <A python> --b <B python> --out <dir> [--variants <cases.py names>]
python tools/yolo/rhstime.py run --a <A python> --b <B python> --out <dir> [--mode serial|omp]
python tools/yolo/reach.py --out <dir>
tools/yolo/stepcheck.sh <A python> <B python> <dir> [--variants <list>]

# Drift check of the AI layer's code references (before a commit that touches CLAUDE.md or .claude/, and at each tag)
uv run .claude/hooks/check_context_refs.py
```

There is no test suite on this line (no `tests/`, no CI: the base has no `.github/`). A change is checked by building
it and reconverging a case (`Checked: converged`), by building it (`compiled`), or by reading the code (`reasoned`).
Compiler warnings come from `-Wconversion -fimplicit-none` (`setup.py:81-88`).

## On-demand context

The modules describe the code of the base (`fd5734c8`, whose source tree equals `c0e92311`) and are kept true as the
YOLO line moves the code (Hard rules). Their mentions of the guarded process (yldot families, `testing.md`,
`branching.md`, `physics-change.md`, `validate`, impact declarations, CI) describe the guarded line and do not apply
here.

| Module | Load when |
|---|---|
| `.claude/context/architecture.md` | You need the package map, the build pipeline, or the `pandf` call graph |
| `.claude/context/mppl-fortran.md` | Editing any `.m` file (dialect and conversion pitfalls) or a hand-written free-form `.F90` |
| `.claude/context/variables-forthon.md` | Adding or changing a variable, group, or Python-callable routine in a `.v` file |
| `.claude/context/openmp-jacobian.md` | Touching `pandf*`, `ppp/`, Jacobian code, or anything that writes shared arrays during RHS evaluation |
| `.claude/context/physics-workflow.md` | Adding new physics (the agents; on this line a derivation note in the findings replaces the approved spec) |
| `.claude/context/physics-models.md` | Planning, implementing or reviewing anything that touches an equation or model (index of models, switches, routines, specs) |
| `.claude/context/python-layer.md` | Editing `src/uedge/*.py` (save/restore, `rundt`, balance, packaging), or advancing, relaxing or continuing a state in time or in a parameter (`rundt`'s time-dependent and continuation solvers) |
| `.claude/context/boundary-conditions.md` | Reading, documenting or changing a boundary condition (`bbb/pandf_boundary.m`, `setwallbcarrays`, the `Bcond` group in `bbb/bbb.v`): what each selector value does, the per-cell wall arrays, out-of-range values, known issues |
| `.claude/context/jacobian-locality.md` | Reasoning about the finite-difference Jacobian's window (`xlinc`, `xrinc`, `yinc`, `isjaccorall`), or a coupling that the local evaluation misses (catalogue of known non-local stencils) |
| `.claude/context/uedge-gotchas.md` | Running UEDGE from Python (Forthon arrays, `allocate()`), running several cases or decks in one process, reading species slots or saved states (inertial neutrals), or recording a by-design trap |

Deep, per-topic context written by the YOLO line lives in the tracker, `docs/T455-create-a-yolo-branch/yolo/context/`,
with the cross-cutting lessons in `docs/T455-create-a-yolo-branch/yolo/lessons.md` (paths in the tracker checkout
`../uedge-tracker`).

## Workflow (skills and agents)

The skills live in `.claude/skills/yolo-*/` (SKILL.md each, with a helper script where the steps are mechanical).
Every write to the tracker goes through `yolo-record`; every commit through `yolo-fix` or `yolo-port`.

| Work | Path |
|---|---|
| Fresh machine or worktree | `yolo-setup`: worktree `../uedge-wt/yolo`, tracker checkout, venvs, serial and OpenMP builds (`.claude/skills/yolo-setup/build.sh serial\|omp`), smoke test |
| Start of session | `yolo-prime [T<N>\|#<PR>]`: `CLAUDE.md`, `status.md`, `lessons.md`, the ticket, its findings and guarded record; `.claude/skills/yolo-prime/yolo_prime.py` prints the row in progress or the next unblocked `todo` (Ports, then W1-W7 by their dependencies) |
| One open bug or improvement | `yolo-fix T<N> [--dry-run]`: research → fix → build → converge check (`tools/yolo/reconverge.py`) → one commit (`.claude/skills/yolo-fix/yolo_commit.py check`, `draft`) → record; one `uedge-reviewer` pass in YOLO mode when the change touches the `pandf` tree, the Jacobian, `ppp/` or a `.v` file; `--dry-run` stops before the commit with the trailers drafted |
| One guarded PR to port | `yolo-port '#<PR>' [--dry-run]`: cherry-pick or re-apply the product and code-facts hunks → build → converge → commit with `Ported-From:` → ledger row, status `ported` |
| A tag | `yolo-tag yolo/v<X.Y>-<name> [--dry-run]`: preflight, ports, build both ways, smoke test, convergence comparison, balance, Jacobian and instability diagnostics as far as their tools exist, drift check, data check, `tags.md` entry, annotated tag, push, milestone comment (`.claude/skills/yolo-tag/yolo_tag.py plan` lists the steps) |
| Writing the record | `yolo-record` (`.claude/skills/yolo-record/yolo_record.py [--dry-run] status\|finding\|lesson\|choice\|context\|ledger\|tag\|comment`): `status.md`, `findings/T<N>.md`, `ledger.md`, `lessons.md`, `choices.md`, `context/`, `tags.md`, F12 comments |
| New physics | agents `uedge-physics` (derivation note, not a committed spec) → `uedge-implementer` → `uedge-reviewer` (YOLO mode, one pass) |
| Broad research | `research-agent`, several in parallel when it shortens the work |

Session rules: at most ~3 background agents, and only when it shortens the critical path; a fresh session per wave of
tickets; `model: sonnet` for mechanical work and verification; a fix round goes to a fresh small agent with a handoff
note, not to a resumed long one.

## YOLO process

- **One writer on `yolo/main`.** Work happens in the YOLO worktree `../uedge-wt/yolo` (sessions start there, so its
  `.claude/` governs them). Commits go only on `yolo/*` branches; the pre-tool hook refuses a commit on any other
  branch of this repository. Never push to, merge into or open a PR against `v9-develop`, `main`, `develop`,
  `v9-main` or any guarded `feature/*`/`bugfix/*` branch. `yolo/main` shares no commit with `v9-develop`, so GitHub
  refuses a PR between them; combining the lines later replays `c0e92311..yolo/main` onto `fd5734c8`, driven by the
  ledger.
- **One commit per ticket** (or per ported guarded PR), with the trailers:

  ```
  Yolo-Ticket: T<N>                      (or: none, <reason>)
  Ported-From: <guarded merge sha>       (ports only)
  Checked: converged | compiled | reasoned
  Co-Authored-By: <the session's attribution line>
  ```

- **Every finding says how it was checked** (`converged`, `compiled` or `reasoned`). A physics change (a new or
  changed term, closure or boundary condition) gets a derivation note in its findings file (equations in UEDGE's
  units, the source cited), so that the guarded line can turn it into a `docs/physics_specs/` spec. No approved spec
  is needed before Fortran on this line.
- **Default results may change** on purpose and without declarations; the convergence comparison at each tag records
  how much. A refactor step must keep the RHS of the owner's case equal to round-off at a fixed state: a difference
  means the refactor is wrong.
- **The record** lives in the tracker (`.claude/tracker.toml`, checkout `../uedge-tracker`) under
  `docs/T455-create-a-yolo-branch/yolo/`: `status.md` (one row per issue, starting `| T<N> |`), `findings/T<N>.md`,
  `lessons.md`, `choices.md`, `context/<topic>.md`, `ledger.md` (every `yolo/main` commit and every AI-layer file
  with its source commit), `tags.md`. Its `README.md` is the format. A YOLO finding is input for the guarded line,
  never evidence.
- **Tracker writes** go only under `docs/T455-create-a-yolo-branch/`: clean checkout on `main`, `git pull --rebase`,
  one commit per write with a message starting `T455 yolo:`, push. Nothing else in the tracker is changed.
- **Issue comments (F12):** on T455 and its sub-epics, one at each milestone (each wave, each tag) linking `status.md`
  and `tags.md`. On a guarded ticket, only when a YOLO finding matters to the guarded work (the fix did not behave as
  the ticket expects, or a pitfall was found and resolved): one comment starting `YOLO finding:`, a few lines and the
  link to `findings/T<N>.md`.
- **Guarded tickets are never changed:** no Status, field, label, body, sub-issue or record change on any issue other
  than T455 and its own sub-issues. A YOLO choice on an open owner question is recorded in `choices.md` as a proposal,
  never posted as a decision.
- **No guarded gates:** no yldot runs, reference regenerations, impact or coverage declarations, `validate`, CI,
  releases, multi-round review gates or tracker ticket records (`ticket-page`). Working notes that must outlive a
  session go in the record or in `../uedge-wt/data/T455/`.

## Owner's standing rules

These live in the guarded session's memory, which a YOLO session may not load; they hold here too.

- **Decide autonomously, record it.** Where the guarded line asks the owner about UEDGE structure (what an index, term
  or flag means, or an open owner question on a ticket), the YOLO line takes the best option it can justify from the
  code and the physics, and records the choice and its reason in `choices.md`. Never patch a check, tolerance or
  test to make it pass. The exception is a physics-model question that the light adversarial check below flags
  `OWNER-PHYSICS`: that is the owner's to decide.
- **A light adversarial check on every conclusion and every unreviewed diff** (owner, 2026-12-15, T464-9). One
  short pass by a fresh `uedge-reviewer` agent with `model: sonnet` (YOLO mode, "Light check" in its file), before the
  conclusion is recorded or the commit made, on:
  - every finding that classifies a measured effect: "physical", "not a defect", "by design", "dead code",
    "round-off", "conserved", "unreachable", "pre-existing", or anything else that closes a question without a run
    that tests it (T464 called the net v.grad p work "physical"; nothing had checked the energy's other side);
  - every commit diff that does not get the full `uedge-reviewer` pass (tools, Python, build, context), to catch
    a bug the change brings in.
  Give it the claim (or the diff) and the evidence, not the reasoning that led to it. It returns each point as `OK`,
  `OWNER-PHYSICS` (a physics-model question: which closure, which term is right, whether energy or momentum is
  meant to be conserved and where it goes; the YOLO line does not settle it: a proposal in `choices.md`, named in the
  findings' summary and in the ticket's F12 comment), or `FOLLOW-UP` (a possible defect or a missing check: a
  `status.md` row). One pass, no rounds; it does not replace the full pass on the `pandf` tree, the Jacobian, `ppp/`
  or a `.v` file. The findings file lists its flags and what was done with each.
- **`nisp = 1` stays supported.** Fix a species-slot-2 out-of-bounds access; never `xerrab` on `nisp = 1`.
- **Time stepping uses `rundt`** (`UeRun.converge` with `t_stop`), never a hand-written `exmain` loop.
- **Forced Newton iterations** need a tiny `ftol` **and** a tiny `stptol`; `ftol` alone stops on `stptol`.
- **Rate data is not public.** Never commit or publish real rate tables (beyond the base's own `rates/aph/crumpet_*`),
  case decks, grids or saved states of the owner's cases; the fork is public. Prefer synthetic files. Check with
  `git diff --name-only c0e92311 yolo/main -- rates/ '*.dat' '*.h5' '*.hdf5' '*gridue*' '*.pdb'`: only files the
  findings name as synthetic or owner-approved may appear.
- **Times in Pacific local time** when reporting run times and ETAs.
- **`EnterWorktree`** takes an explicit `path=../uedge-wt/<name>`; a call without one makes a stray worktree.

## Hard rules

- Edit `.m`, `.v`, `.F90` and hand-written `.f` sources only. **Never edit generated `.F` files.** They are overwritten on every build (`*.F` is gitignored).
- **Refactoring and restructuring must not change results.** At a fixed state, the RHS must match the pre-change code to round-off. Any difference means the refactor is wrong.
- **Source rules stay:** the MPPL converter's traps, the three registrations of a new `.m`, `+threadprivate` for state written in `pandf`, `xerrab` messages, ranges from `initialize_ranges`, and units plus a `#` description in `.v` (below and in Core code patterns).
- Every new user-facing variable gets a units bracket and a `#` description in `.v`. Forthon builds the Python docs from them. A new switch keeps the existing behaviour by default unless the change is a fix; a fix that changes a default says so in its findings.
- **Keep the AI layer true.** A change that moves, renames or adds code that `CLAUDE.md` or `.claude/context/` describe updates them in the same commit. `uv run .claude/hooks/check_context_refs.py` must be clean before a commit that touches `CLAUDE.md` or `.claude/`, and at each tag. Write a path in the tracker checkout in full from its root (`docs/…`), which the drift check skips.
- No commit on a branch other than `yolo/*`, no push of anything but `yolo/*` branches and tags, no force-push of `yolo/main`.
- Input decks and save files of the base stay readable on this line through Phase 3 (the owner's case is restored from them).

## Miscellaneous / Gotchas

<!-- Running list. Traps that bite only when running or reading cases go in .claude/context/uedge-gotchas.md -->
- **UEDGE's by-design traps** are in `.claude/context/uedge-gotchas.md` (load on demand, table above): Forthon's runtime (unallocated arrays, `allocate()`, `sys.argv`), several cases in one Python process (`newgeo`, carried-over settings, `isgindx`, decks that allocate early), inertial neutrals in the ion arrays (`iigsp`, `ng(,,1)` a copy of `ni`), and Linux builds that call libmvec give results that follow the CPU vendor (`rcpps`: Intel and AMD differ by round-off).
- The MPPL converter does **plain substring replacement** (`setup.py:649-675`). It turns `float` into `real`, `#` into `!` (including inside strings), `break` into `exit`, and `while (` into `do while (`. Avoid identifiers and strings that contain these tokens.
- Adding a new `.m` file needs edits in three places: both the dependency list and the `-f` list in `Makefile.Forthon:27-28`, and the package's `Package` `SM =` list for BASIS (`bbb/Package`).
- `*.f` and `*.c` are gitignored (`.gitignore`), but `com/*.f`, `ncl/*.f` and `uedgeC_Forthon.c` are tracked sources. A new `.f` or `.c` file needs `git add -f`.
- The bundled `real` is double precision (Forthon `--realsize` defaults to 8, gfortran gets `-fdefault-real-8`). Do not add `real*8` or `dfloat`; `dfloat` is rewritten to `real`.
- `import uedge` executes `./.uedgerc.py` or `~/.uedgerc.py` if either exists (`src/uedge/__init__.py:60-68`), which can silently change state in runs.
- **A build deletes every directory named `build`** in the tree outside `site-packages` (and every `__pycache__`,
  `*.pyc` and `*.F`): `make clean` in `Makefile.Forthon` runs `find . -name build … -exec rm -rf`. Keep logs and notes
  out of such directories (`.claude/work/builds/`, not `.claude/work/build/`). The Makefile calls `python` and
  `Forthon` from `PATH`, so a `--no-build-isolation` build needs the venv's `bin/` first on `PATH`
  (`.claude/skills/yolo-setup/build.sh` sets it).
- `com.iprint = 0` silences solver output (`com/com.v:716`).
- Rate, save and case files are gitignored (`*.h5`, `*.hdf5`, `*.pdb`, `gridue*`, rate tables; `.gitignore`); the base's own tracked examples (`pyexamples/`, `jupyter/`, `rates/aph/`) stay. A synthetic file that must be committed needs `git add -f` and a line in its findings.
- `.claude/settings.json` runs its hooks through `uv run`, so `uv` must be on PATH. The `.claude/` scripts carry inline metadata (`# /// script`), so plain `uv run` is safe for them; a script without it makes `uv run` treat the checkout as a project (it creates `.venv` and tries to build `uedge`). Run such scripts with the venv's `python`, or `uv run --no-project`. The post-tool hook appends every tool call to `logs/post_tool_use.jsonl` (gitignored). Three layers can refuse a Bash command:
  - **The pre-tool hook** (messages start `BLOCKED`; the whole policy is `.claude/hooks/pre_tool_use.py`) refuses: a command, or a Read/Edit/Write/Grep/Glob path, naming a secret (`.env`-style paths, keys, `.ssh/`, `.netrc`; the `.env` match ignores case and needs no path, so any `.env` in a command is refused too: reword it); a command that reads the environment (`printenv`, `env` at the start of a command, `echo` of a `$…KEY`/`TOKEN`/`SECRET`-style variable, any mention of `os.environ` or `process.env`, even inside a heredoc); `rm -rf` outside this worktree (the session's project directory, `CLAUDE_PROJECT_DIR`), on its root or `.git/`, or on a target it can't resolve (`$VARS`, `` `cmd` ``, `<(…)`, `xargs`, `find -exec`); and a `git commit` in this repository on a branch other than `yolo/*` (a `git checkout <x>`/`switch <x>` earlier in the same command counts as the branch).
  - **Claude Code's permission check** (auto mode, `.claude/settings.json`) refuses other shapes it can't read statically: `$VAR` in path or git-argument positions, `VAR=… cmd` prefixes such as `HOME=…`, multi-step loops with process substitution, and force-pushes ("Git Destructive": the owner runs them).
  - **Worktree isolation** (a session that ran `EnterWorktree`) refuses git commands it can't prove stay in the worktree: `git -C` another checkout, git or `gh` output piped into `awk` or `python`, a heredoc script that also writes files, a compound command touching another branch, and commands whose operand is a `$VAR` or `$(…)`. Run git from the worktree as plain commands and filter with `grep`; spell paths out and keep such commands separate.
  - The workaround for all three: write the steps to a script file in the scratchpad (or edit files with the Edit tool) and run it with literal paths. Such a script starts with `set -eu` and changes directory only as `cd <literal dir> || exit 1`: a failed `cd` otherwise runs the rest, git included, in the session's worktree.
- **The Bash tool runs zsh**, which does not word-split an unquoted `$VAR`: after `k="serial-baseline serial"`, `build.sh $k` gets one argument, not two. Pass options inline, use an array (`opts=(--a --b); cmd "${opts[@]}"`), or put loops in a `#!/bin/bash` script, and dry-run a build helper with `echo` before starting a batch of builds.
