---
name: yolo-setup
description: Sets up the YOLO line of UEDGE (tracker epic T455) on a machine or after a clean checkout — the YOLO worktree ../uedge-wt/yolo on branch yolo/main, the tracker checkout next to uedge-wt/, the two venvs (.venv serial, .venv-omp OpenMP), both builds and the smoke test. Replaces the guarded init-project on the YOLO line. Use on a fresh machine, a new worktree, or when a venv is broken.
argument-hint: "[--rebuild serial|omp|both] [--dry-run]"
---

# yolo-setup: worktree, venvs, builds, smoke test

The YOLO line has no yldot suite, no CI and no regression worktree: setup is the worktree, two builds and the smoke
test. Everything runs from the YOLO worktree, whose `.claude/` (hooks, skills, `CLAUDE.md`) governs the session.
`--dry-run` prints the commands of every step and runs none.

## 1. Toolchain

- gfortran with OpenMP, `uv` (the hooks run through it), `gh` (logged in; the tracker and the fork are on GitHub),
  Python 3.11 or later (the existing venvs use 3.13).
- macOS: `brew install gcc llvm uv gh` (and `libomp`, optional: llvm ships `libomp.dylib` too). Apple clang has no
  OpenMP; the build helper sets `CC=/opt/homebrew/opt/llvm/bin/clang` and `LDFLAGS=-L/opt/homebrew/opt/libomp/lib`
  (or llvm's own lib when libomp is not installed) inside its script, since the permission check refuses a
  `VAR=… cmd` prefix on the command line.

## 2. Worktree and tracker checkout

From the main checkout of the repository (the one whose `origin` is the holm10 fork), skip what exists:

```bash
git fetch origin yolo/main 'refs/tags/yolo/*:refs/tags/yolo/*'
git worktree add ../uedge-wt/yolo yolo/main            # or: git branch yolo/main origin/yolo/main first
gh repo clone uedge-sandbox/uedge-tracker ../uedge-tracker   # next to uedge-wt/ (.claude/tracker.toml names it)
mkdir -p ../uedge-wt/data/T455                         # case data and run outputs, never in a repository
```

Start every YOLO session **in** `../uedge-wt/yolo` (or `EnterWorktree` with `path=../uedge-wt/yolo`; a call without
a path makes a stray worktree). The tracker checkout stays on `main` and clean; only `yolo-record` writes to it.

## 3. Builds and smoke test

```bash
.claude/skills/yolo-setup/build.sh serial        # .venv      (pip install . -C --build-option=--serial)
.claude/skills/yolo-setup/build.sh omp           # .venv-omp  (pip install ., OpenMP)
.claude/skills/yolo-setup/build.sh omp --dry-run # the commands only
.claude/skills/yolo-setup/build.sh serial --opt debug   # -fcheck=all and FPE traps (any setup.py build option)
```

The helper creates a missing venv (`--python <interpreter>`), installs the build dependencies into it
(`setuptools`, `forthon`, `numpy`, `h5py`), builds with `--no-build-isolation` against them (one set of build
dependencies for builds that are compared with each other), writes the build log to `.claude/work/builds/` (not a directory named `build`: `make clean` deletes every one in the tree) and runs
the smoke test with `python -I` from an empty scratch directory (no `.uedgerc.py` executed, one OpenMP thread).
On a build error it prints the first error lines; map them back to the `.m` source (`.claude/context/mppl-fortran.md`).
Report a failure verbatim. Both builds take a few minutes each; run them in the background when other work waits.

## 4. Check

- `python3 tools/yolo/cases.py` lists the cases of the convergence tools and whether their files exist under
  `../uedge-wt/data/T455/cases/` (case data is local only; rate tables are read where they already live).
- `uv run .claude/skills/yolo-prime/yolo_prime.py` reads the tracker record and prints the next unblocked row.
- `uv run .claude/hooks/check_context_refs.py` is clean (exit 0) on a committed tree.

Report: worktree path and branch, both builds ✅/❌ with the smoke-test line, the case list, the next row.
