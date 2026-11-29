# Python layer (`src/uedge/`)

## Conventions observed

- Access Fortran state through package objects: `from uedge import bbb, com` (`src/uedge/hdf5.py:2`).
  Generic var lookup uses Forthon: `from Forthon import package, packageobject` (`src/uedge/hdf5.py:11`).
- Classes are `Ue<Thing>` (`UeRun`, `src/uedge/rundt.py:17`; `UeBalance`, `src/uedge/balance.py:5`) with a thin
  function wrapper (`rundt(**kwargs)`, `src/uedge/rundt.py:1300`; `checkbal()`, `src/uedge/balance.py:1363`).
- User messages via `print`; failures via `raise Exception("...")` (`src/uedge/hdf5.py:27,70`). No logging module.
- Imports frequently local to functions (heavy optional deps like matplotlib/scipy are in the `ueplot` extra,
  `pyproject.toml` `[project.optional-dependencies]`).
- Version is single-sourced from `src/uedge/VERSION` (`pyproject.toml` `[tool.setuptools.dynamic]`,
  `src/uedge/__init__.py:54-56`).
- No type hints, no formatter. Match the surrounding file.

## Save/restore

`hdf5_save(file, varlist=[...])` / `hdf5_restore(file)` (`src/uedge/hdf5.py:82,14`) handle three formats:
flat old-style, UETOOLS-style, and `uedge.hdf5` groups. Restored values land in the `*s` arrays (`nis`, `tes`, …).

## Solvers: time-dependent and continuation (`rundt.py`)

Advance, relax or move a state with these, never with a hand-written loop of `bbb.exmain()` calls (owner, 2026-11-28,
T21: such a loop took about 45 min for four steps of about 1e-8 s on a neq 29820 case, since every `exmain` redid the
setup, the Jacobian and the preconditioner, every step restarted at the first `dtreal`, and each step solved to
`ftol` 1e-8).

- **Time-dependent:** `UeRun().converge(dtreal=2e-9, t_stop=100, ftol_min=1e-9, itermx=7, ftol=1e-5, mult_dt=3.4,
  numrevjmax=2, numfwdjmax=1, ...)` (`src/uedge/rundt.py:408`), or `rundt(**kwargs)` (`src/uedge/rundt.py:1300`). Each outer loop
  multiplies `dtreal` by `mult_dt` (by 3 after a cut, `src/uedge/rundt.py:671`) and a failed step divides it by `3*mult_dt` (`src/uedge/rundt.py:767`),
  the next loop then retrying at a third of the failed step; it keeps the Jacobian
  until `numrevjmax`/`numfwdjmax` step changes, and stops when the accumulated plasma time `bbb.dt_tot` reaches
  `t_stop` or the L2 norm of `sfscal*yldot` drops below `ftol_min` (`issuccess`, `src/uedge/rundt.py:543-568`); below `dt_kill` it gives
  up (`src/uedge/rundt.py:570`). To relax a state for a given plasma time, set `t_stop`.
- **Continuation:** `UeRun().continuation_solve(var, target, index=None, ...)` (`src/uedge/rundt.py:780`) steps an input variable (a name,
  or a nested dict of several with their targets and indices) towards its target in growing deltas of steady solves,
  and falls back to a time-dependent solve (`dtreal`, `converge`'s kwargs) when the steps stall.
- Both write save files (`savedir`, `savefname`; `converge` defaults to `../solutions` and falls back to `.` when that
  directory does not exist, `src/uedge/rundt.py:493-496`); pass a path inside the run's working folder.

## Packaging

`pyproject.toml` maps `uedge` → `src/uedge`, `uedge.rates` → `rates/`, `uedge.rates.aph` → `rates/aph/`; package data
`*.dat`, which installs the CRUMPET files (`aph.crmdir` points at them, `_set_crmdir` in `__init__.py`). CLI scripts:
`pyscripts/pdb2hdf5`, `bas2py`, `hdf52pdb`.
