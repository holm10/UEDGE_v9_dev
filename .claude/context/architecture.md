# Architecture — package map, build pipeline, RHS call graph

## Packages (Forthon build order, `Makefile.Forthon:12`, `src/uedge/__init__.py:23-34`)

| Pkg | Role | Key files |
|---|---|---|
| `com` | Shared constants/dims/geometry used by every package (`nx`, `ny`, `nxpt`, `ixm1/ixp1`, `iprint`) | `com.v`, `comutil.m`, `misc.m`, `blasext.m`, `petscMod.F90` |
| `aph` | Hydrogenic atomic rates (reads the CRUMPET files `rates/aph/*.dat`, installed as `uedge/rates/aph/`; `aph.crmdir` points there, set in `__init__.py`) | `aphrates.m`, `aphread.m` |
| `api` | Impurities: rates, sputtering, force balance (`fmombal`) | `apifcn.m`, `sputt.m`, `fmombal.m`, `inelrates.m` |
| `flx` | Flux-surface construction from EFIT eqdsk | `flxcomp.m`, `flxdriv.m`, `flxread.m` |
| `grd` | Mesh generation from flux surfaces, `gridue` I/O | `grdcomp.m`, `grddriv.m`, `grdread.m` |
| `bbb` | **All plasma/neutral physics, BCs, solver driver** | see below |
| `svr` | Solvers: `nksol` (Newton–Krylov), `vodpk`, `daspk`, ILUT precond. | `nksol.m`, `svrut*.m` |
| `ppp` | OpenMP-parallel RHS + Jacobian (J. Guterl, GA) | `omp_parallel.F90`, `parallel.F90`, `ppp.v` |
| `wdf` | Wall/dust coupling stubs | `wdf.m` |
| `ncl` | NCLASS neoclassical transport | `ncl_driver.m`, `nclass_mod.f` |

`bbb` depends on `com`; `svr` depends on `bbb`; `ppp` depends on `com`+`bbb` (`Makefile.Forthon:27-44`).

## `bbb/` layout

| File | Contents |
|---|---|
| `odesetup.m` (~8k lines) | Problem setup, allocation (`gchange`), indexing `yl`↔(ix,iy,eq), `exmain` prelims |
| `odesolve.m` | `exmain`/`uedriv` — solver loop, time stepping |
| `oderhs.m` | Rates, sources, MC-neutral glue, misc RHS helpers |
| `pandf.m` | **RHS driver** `pandf(xc,yc,neq,time,yl,yldot)` (`bbb/pandf.m:519`), `initialize_ranges` (`bbb/pandf.m:31`), `calc_rhs` (`bbb/pandf.m:257`), `add_timestep` (`bbb/pandf.m:392`) |
| `pandf_plasma_{continuity,momentum,energy}.m` | Ion continuity, parallel momentum, Te/Ti equations |
| `pandf_gas_{continuity,energy}.m` | Neutral gas equations |
| `pandf_potencur.m` | Potential & currents (`calc_currents`, `calc_fqp`) |
| `pandf_boundary.m` (~5k lines) | `bouncon` — all boundary conditions |
| `pandf_jacobian.m` | Finite-difference Jacobian helpers (`jacobian_store_*`) |
| `geometry.m`, `griddubl.m` | Metric coefficients; grid refinement/interp |
| `convert.m` | `convsr_vo`/`convsr_aux`: unpack `yl` → `ni`, `up`, `te`, … |
| `turbulence.m`, `ext_neutrals.m` | Anomalous-transport models; external/MC neutrals coupling |

## RHS evaluation order (`bbb/pandf.m:519-689`)

Since T481 C1, `pandf` and the OpenMP drivers `OMPPandf`, `OMPPandf_XPT` and `OMPPandf1Rhs` call the RHS as numbered
stages of `pandf_stage(istage, ipardrv, ...)` (`bbb/pandf_ifc.m`): 0 the per-chunk init, 1-4 the unpacking, 5-37
coefficients, fluxes, sources and residuals, 38 `calc_rhs`, 39 `bouncon`. `pandf` runs 1-39 in order; each driver
runs the same numbers in its own order and range nesting (the file's header lists them).

`initialize_ranges(xc,yc,…)` → (`jacobian_store_*` if local) → `convsr_vo1/vo2` / `convsr_aux1/aux2` (unpack `yl`) →
`calc_plasma_diffusivities` → `initialize_driftterms` / `calc_driftterms1/2` → `calc_currents`, `calc_fqp1/2` (if
`isphion`) → `calc_friction` → … equation residuals … → `calc_rhs` → `bouncon` → `rscalf` → `add_timestep`.

The interface layer (design: tracker `docs/T455-create-a-yolo-branch/yolo/context/interface-layer.md`) puts each term
into a routine of its equation's file with its arrays as arguments and `c REACH out <- in x lo:hi y lo:hi` lines
under its header (`c STAGE n OUT ... IN ...` on the stage routine); a stage routine dispatches on switches and
methods. Done so far (T481), in `bbb/pandf_plasma_continuity.m`: the volumetric sources of stage 14 (`co_rtau`,
`co_rates_h`, `co_rates_h2`, `co_parloss`, `src_copy_ps`/`src_smooth_ps`; `ni_src_fixed` in stage 16), the ion
particle fluxes of stages 22-23 (`ni_fx_*`, `ni_fy_*`, `bc_fx_zero`, `ni_fy_4ord`, `ni_fy_corecbo`) and the ion
continuity residual of stage 31 (`ni_asm`, `ni_asm_mcflux`); in `bbb/pandf_gas_continuity.m`: stage 15's four
`ineudif` models (`neudif`, `neudifpg`, `neudifl`, `neudifo`) as dispatches of `ng_cf_x_<v>`/`ng_cf_y_<v>` (v = n,
pg, log, old), `fd2tra` (`bbb/oderhs.m`), the non-orthogonal fluxes and limits, `ng_fx_4ord`/`ng_fy_4ord` and the
velocities, and the gas residual of stage 32 (`ng_asm`, `ng_asm_mcflux`, `ng_src_gbox`); in
`bbb/pandf_plasma_momentum.m` (T482): the diffusivities of stage 5 (`co_diff_bohm`, `co_diff_bohmave`, `co_diff_bscal`,
`co_diff_betap`), the friction of stage 12 (`xp_fric_ei`, `co_ex`, `up_cf_mombal`/`up_cf_mombalni` and `up_cf_upi`
on a face list, `bc_up_pl_fric`, `up_cf_uu`, `up_cf_impbohm`), the electron velocities of stage 13 (`co_vel_e_*`,
`bc_vel_e_vey`), the viscosities of stage 17 (`co_vis_atom`, `co_vis_ion`), the momentum conductances of stage 25
(`up_cf_tra_x`, `up_cf_tra_y`, `bc_up_cony_wall`), in stage 26 `fd2tra` (`pos = 1`), `up_fx_nonog`, the B-field drag
`up_src_drag` and the X-point flux fix `up_xp_xpt` (its window test stays at the call site), the parallel forces of
stage 16 (`up_src_gradp`, called from `calc_srcmod`) and the neoclassical viscosity of stage 27 (`up_src_neovis`, from
`upvisneo`), and in stage 33 the up residual's sources `up_asm_src`, the ion-atom momentum exchange `xp_mom_ia`
(both sides, after every species' sources), the flux divergence `up_asm_div` (`div_ucell` for the ions) and the old
B2 ion-ion friction `xp_fric_ii` (`isofric = 1`). Shared helpers (`div_cell`,
`div_ucell`, `yint_lin`/`yint_log`, `sp_lists`, `rng_runs`/`rng_rect` run lists, and `co_up_centre`, the cell-centre
`up` that the energy residuals' drift heating reads) are in `bbb/pandf_ifc.m`; the
exchange pairs (`xp_ioniz_h`, `xp_recomb_h`, `xp_imp_chain` with `imp_rate`, `xp_h2_dissoc`), which write both
partners' sources, are in `bbb/pandf_pairs.m`. `tools/yolo/reach.py` lints the REACH and STAGE lines (per-output
data flow, each stage's inputs and outputs), joins the terms through their call sites' actual arguments, and composes
them into the Jacobian window they need; with `--defaults` it takes the `.v` defaults for the switches the REACH
conditions name, and it checks which of `xrinc_jac`'s rules the declarations reproduce (the `difgx4order` one, so
far).

`xc = yc = -1` → full-domain RHS. Otherwise only a box around `(xc,yc)` is evaluated (Jacobian column).

## Build pipeline

1. `pip install .` → `setup.py` `uedgeBuild.run` (`setup.py:831`). It assembles the flags and make's environment, then
   runs `make clean` (`setup.py:949-973`): always without `--noclean`; with it, only if the build tree does not match
   this build (T27). The tree matches if `build/.uedge_build_stamp.json` (`setup.py:750`) holds this build's flags,
   compilers and their versions (the C compiler's null when `shlex.split` refuses `CC`, T189), make's environment, the conversion's variables and a SHA-256 of each `.v`, `.h`
   and `.inc` file (`build_stamp`, `setup.py:759`; null if the file cannot be opened),
   and no object, extension or converted `.F` is newer than the stamp, whose file time is the end of the last build
   (`stamp_changes`, `setup.py:802`). The stamp is removed before the clean, written again before the conversion and
   touched after make and `build.run`, also when they fail (`setup.py:974-991`). `uedge-gotchas.md` → Build has the
   limits.
2. `mppl2f90` then converts every `*.m` → `*.F` in place via the `M2F` rule list (`setup.py:646-688`), in the build's
   working directory. Before AIUE-163 it returned to `$PWD` instead, so a build whose `PWD` differed from its working
   directory (launched from Python with another `cwd`, or `pip install /path/to/tree` from elsewhere) converted, made
   and packaged the `PWD` tree; builds of such commits still need `PWD` set to the tree.
3. `make -f Makefile.Forthon` runs `Forthon3` per package with `--interfacefile <pkg>/<pkg>.v`, producing the `uedge/<pkg>py.so` extensions (not `uedgeC`). In the OpenMP build on Linux, `setup.py` runs that make with `-fopenmp` appended to `LDFLAGS`, because Forthon passes no OpenMP flag to the extension link (`setup.py:918-932,986`). macOS relies on `uedgeC` loading libomp. A `--coverage` build adds GCC's coverage runtime to `LDFLAGS` for the same make, because Forthon links without `--fargs`: `--coverage` on Linux (gcc then adds `-lgcov` after the objects), the `libgcov.a` path on macOS (`setup.py:933-948`).
4. `build.run` then builds the C extension `uedgeC` (`setup.py:988,1006,1022`), linked with `-fopenmp` in the OpenMP build. A `--serial` build removes its OpenMP flags at module level, before `setup()` copies `FLAGS['CARGS']` into the `uedgeC` link arguments (`setup.py:106-111`, AIUE-109).
5. After `build.run`, `uedgeBuild.run` writes the build record `<build_lib>/uedge/_build_info.json`, so the wheel installs it (`setup.py:992-995`, `build_info` at `setup.py:712-743`, AIUE-181): the options, the `--fargs`/`--cargs` strings and `OMPFLAGS` passed to make, make's `LDFLAGS`, `forthon_fopt`, the Fortran compiler and its `--version`, platform, machine, and `git_sha`/`git_branch`/`git_commit_date_iso`/`git_dirty` (only when the source tree has its own `.git`; `git_dirty` counts tracked files only), the keys `src/uedge/_provenance.py` reads; without a record (an editable install) `_provenance.py` reports no git or build field and looks nothing up in git (owner, T159 D11; the save provenance group of `src/uedge/compat/provenance.py` copies the same fields, `python-layer.md`). `forthon_fopt` is Forthon's own optimisation flags, which `Forthon3` puts before `--fargs` on every Fortran source compile (not the `*_p.F90` wrappers): `-O3 -ftree-vectorize -ftree-vectorizer-verbose=0`, plus `-fopenmp` in an OpenMP build, in every build kind, since make never passes Forthon `-g`; a later `-O0`/`-Og` from `--fargs` sets the level, but the explicit `-f` flags stay. Forthon's precision and form flags (`-fdefault-real-8`, `-fdefault-integer-8`, `-DISZ=8`, `-fno-second-underscore`, `-ffixed-line-length-132`, `-fPIC` on Linux) are not recorded. On Linux, `uedgeBuild.run` appends `-nostdinc -fintrinsic-modules-path <dir>` to `--fargs` in every build kind, `<dir>` from `<fc> -print-file-name=finclude` (AIUE-211). A Linux build stops with AIUE-211's message when that lookup fails (a compiler that is not GCC's driver) or gives no absolute directory without spaces; such a build ran before, possibly calling libmvec. On glibc the gfortran driver pre-includes `math-vector-fortran.h`, so `-O3 -ftree-vectorize` turned loops calling `exp`, `log`, `pow`, `sin` and `cos` into calls to libmvec, whose 2-lane `log` uses `rcpps` and gives different bits on Intel and AMD (AIUE-210). `-nostdinc` drops that pre-include, and with it the intrinsic module path (`omp_lib`, `iso_c_binding`), which is passed back. The math calls stay scalar, and only the seven objects that called libmvec change (`comutil`, `ext_neutrals`, `grdcomp`, `oderhs`, `odesetup`, `pandf_boundary`, `pandf_gas_continuity`). macOS gfortran pre-includes nothing and gets no flag. Forthon still names `-lmvec` on every link; `--as-needed` drops it. Editable installs never run `uedgeBuild.run` (no record).
6. `src/uedge/__init__.py` imports each `<pkg>py` with `RTLD_GLOBAL` so cross-package symbols resolve; order matters.

BASIS build (legacy, no CI since AIUE-178) uses `*/Package`, `*/PackageMake`, `uedge.pack`.

## Python layer (`src/uedge/`)

| Module | Purpose |
|---|---|
| `__init__.py` | Loads packages, sets `bbb.uedge_ver`, `aph.crmdir`, runs `.uedgerc.py`, banner/provenance |
| `hdf5.py` | `hdf5_save`, `hdf5_restore`, `hdf5_dump`, `hdf5_restore_dump` |
| `rundt.py` | `UeRun` / `rundt()` — robust time-step continuation driver |
| `balance.py` | `UeBalance` — particle & power balance diagnostics, Python ports of the Fortran diagnostics `engbal`, `pradpltwl`, `plateflux`, `wallflux`, `outwallflux`, which were removed from `bbb` with their Postproc arrays once the ports matched (T464-18 step 7); `checkbal()`/`compare_fortran` compare them with a build that still has the Fortran or with its frozen outputs (`tools/yolo/balcheck.py`); `export_outwallflux()` writes the isoutwall = 1 wall-code export into `bbb.ue_*`, called by `rundt`/`UeRun` after convergence (a bare `exmain` no longer exports); `engbal_corrected()` is the corrected total-energy balance (engbal's defects fixed, each correction a named term in `engcorr`) |
| `gridue.py`, `uedgeplots.py`, `uedge_lists.py` | Grid file I/O, plotting, Forthon var-list helpers |
| `_banner.py`, `_provenance.py`, `_checkver.py` | Startup banner, run provenance, PyPI version check |
| `compat/` (`schema.py`, `snapshot.py`, `provenance.py` (the `provenance` group of `hdf5_save`), `restore.py` (the restore engine: `restore_version`, `finish_restore`, `check_settings`), `src/uedge/compat/data/exclusions.json`, `src/uedge/compat/data/snapshots/dev.json` and the 20 tag snapshots `<tag>.json`, built by `tools/compat/build_history.py`; the change log `src/uedge/compat/data/changes.json`, seeded by `tools/compat/seed_changes.py`) | Version compatibility of inputs (epic T159): the tracked set, the defaults snapshots of the tip and the release tags, the change log, their schema, the provenance of saves, the restore engine; not imported by `__init__.py` (`python-layer.md` → Version-compatibility data) |
