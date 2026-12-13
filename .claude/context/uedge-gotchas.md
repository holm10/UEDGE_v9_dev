# UEDGE gotchas: traps that are by design, not bugs

Behaviour that is intended (or at least not a defect to ticket) but has cost a ticket time because a model or a person
assumed otherwise. This module is the only live copy, for agents and people; the Confluence page
`UEDGE gotchas` (SD space, page 9437185) is a frozen archive copy as of 2026-11-18 (owner, tracker #5). Add a new
by-design trap of UEDGE itself here, on a `feature/v9-ai-*` branch (owner, 2026-10-21); traps of the repo's
test tooling go here too (Test tooling, below; owner, 2026-10-22). Traps that can bite in any session (the MPPL
converter, hooks, the shell) stay in `CLAUDE.md` → Gotchas. Each entry cites its evidence (a probe, a run id or a
`file:line`); a claim taken from a ticket or an earlier run and not re-checked says so (presumed, with its source;
AIUE-216).

## Running UEDGE from Python

- **Forthon runtime.** Reading an unallocated dynamic array raises `Array is unallocated` (it does not return an empty array). `allocate()` keeps a dynamic array's values when its dimensions are unchanged; when they change, `gchange` keeps the overlapping block and zero-fills the rest (probed on `Interp`, AIUE-141). Importing `Forthon` (e.g. `Forthon.interfaceparser`) parses `sys.argv` and exits with usage when argv has one entry, so set `sys.argv` first. Count `+input`/`+maybeinput` variables with Forthon's parser or the built module's `getvarattr`, not with grep (`.claude/context/variables-forthon.md`).
- **A string-array element set from Python is NUL-padded in Fortran's memory** (AIUE-239). A Forthon string array (`Filename` or `character*N`: `com.mcfilename`, `hdfilename`,
  `api.inelrad`, `inelmc`, `inelrates`, …) reaches Python as a numpy view of the Fortran storage (`com.mcfilename` is
  `|S256`, `owndata` False). Assigning one element, `com.mcfilename[0] = "abc"` (as every impurity deck does,
  `tests/yldot/families/d_c/input.py:122`), is numpy's assignment: it stores `abc` and 253 NULs. Assigning the whole
  array (`com.mcfilename = [...]`, Forthon's setter), the `.v` defaults and `"abc".ljust(256)` store blanks (probed on
  4044e91, 2026-11-12, through a `uint8` view of the array).
  - Python never sees the NULs: numpy drops trailing NULs when it reads an `S` element, so `com.mcfilename[0]` is
    `b'abc'`, and `.decode()` or `.strip()` on the Python side changes nothing in Fortran's copy.
  - Fortran does. `trim` removes blanks only, so a message composed from the element stops at the first NUL once it
    becomes the Python `RuntimeError` (AIUE-239 lost `not found` from readmc's message), `write(*,*)` prints the
    NULs, and a comparison with a literal is false (Fortran pads the shorter operand with blanks; by the standard, not
    probed). Fortran code that uses such an element cuts it at the first NUL (`.claude/context/mppl-fortran.md` →
    Errors and output; `api/fimp.m` `readmc`, `api/inelrates.m` `inelinput`).
  - `open(file=…)` works anyway: the impurity families open their rate files from such a name every run (`api/fimp.m`
    `readmc`).
- **UEDGE has a time-dependent and a continuation solver; don't loop `exmain` by hand** (owner, 2026-11-28, T21). To
  advance or relax a state in time use `rundt` with `t_stop`; to move an input towards a target use
  `continuation_solve` (`.claude/context/python-layer.md` → Solvers). A hand-written `exmain` loop recomputes setup,
  Jacobian and preconditioner on every call and cost T21 about 45 min for four steps of about 1e-8 s.
- **Several cases in one Python process** behave differently from a fresh process, by design (owner, 2026-10-21). Check a multi-case run against a fresh process:
  - A second deck's grid is read only if `bbb.newgeo = 1` is set before its `exmain`. `ueinit` sets `newgeo = 0` after reading a grid (`bbb/odesetup.m:1197-1199`) and the decks never set it, so without it the new state runs on the old mesh.
  - Settings the first deck sets and the second does not reset carry over. Example: nonog's `com.isnonog = 1` carried into orthogonal_unittest gives fnrm 1.35 vs 0.128 fresh, with the state copied exactly. When only the mesh should differ, use one deck for both cases.
  - With the default `isgindx = 1` (`bbb/bbb.v:3122`), the normalised mesh `xnrm`/`ynrm` is built from the indices only (`bbb/geometry.m:2852-2880`; `isgindx = 0` uses true distances). Two gridue files with the same nx, ny and X-point indices give identical `xnrm`/`ynrm`, however different their geometry. Interpolation onto a stretched mesh is not a supported path.
  - To compare two decks' inputs, run `bbb.allocate()` on both first (owner, 2026-10-28, AIUE-191). `allocate` runs `setwallbcarrays` (`bbb/odesetup.m:319`), which fills the
    per-cell wall-BC arrays (`*ix`) from their scalars. A deck that allocates mid-way, such as d_only
    (`tests/yldot/families/d_only/input.py:61`), leaves those arrays holding the scalars from that point, so a raw
    comparison reports differences the run never sees (AIUE-106).
  - A deck that calls `bbb.allocate()` before it has set every species count can stop when it runs a second time in the same process, because the values its first run set later in the file are still there. d_mols (`tests/yldot/families/d_mols/input.py:33-137`) sets `com.ngsp = 1`, allocates, then sets `bbb.igspsori[1] = 2` and `com.ngsp = 2`. Run again, that `allocate` stops with `*** igspsori,o refers to igsp > ngsp ***` (`bbb/odesetup.m:207`). Run each evaluation in its own process (the yldot suite does: `child_reuse = false` in every measured `family.toml`, AIUE-86); don't reorder the deck.

## Model layout

- **Inertial neutrals (`isupgon(1) = 1`) live in the ion arrays** (owner, 2026-10-22). Indices here are Fortran (1-based):
  - The hydrogenic atoms are ion species `iigsp`, the hydrogenic slot with `zi = 0` (`bbb/odesetup.m:925-926`; `ifld = 2` in large_dd2c, dnull_imp2 and imp7, probed). Their density is `ni(,,iigsp)` under `isnion(iigsp)`, their parallel velocity `up(,,iigsp)` under `isupon(iigsp)`.
  - `ng(,,1)` is a copy of `ni(,,iigsp)` (`bbb/convert.m:282-284`), so `isngon(1) = 0` does not mean the atoms are not evolved.
  - Atom temperature: `istgon(1) = 1` evolves `tg(,,1)` separately; `istgon(1) = 0` sets it from `ti`, whose equation is then a common ion and atom energy equation.
  - Saved states hold the copies: `ngs(,,1) = nis(,,iigsp)` and, with `istgon(1) = 0`, `tgs(,,1) = tis`, bit for bit (every yldot state checked, AIUE-91).
  - Never infer a species slot's meaning from its position: read `ziin`, `znuclin`, `isupgon`, `istgon` from the run, and say which index convention (Fortran or Python) a label uses.
- **A continuity fault shows in the up, te and ti rows of `yldot` too** (owner, 2026-10-23, AIUE-158). With the defaults `isflxvar = 0` and `isrscalf = 1` (`bbb/bbb.v:1330,1333`), `pandf` calls `rscalf` (`bbb/pandf.m:728`), which turns the conservative residuals d(nv)/dt and d(nT)/dt into dv/dt and dT/dt (`bbb/oderhs.m:537-692`): `yldot(up)` subtracts `up·nbvdot`, built from `yldot(ni)` and the neighbour's `resco` (`bbb/oderhs.m:612,633`), te subtracts `te·` the charge-weighted sum of the ion density derivatives, and ti `ti·` their sum over ions (the inertial atoms enter only through `cftiexclg` when `isupgon(1) = 1`, the gas through `cngtgx(1)` otherwise; `bbb/oderhs.m:642-656`). AIUE-89's continuity sign flip fired `ni[1]` 32, `up[1]` 28, `te[1]` 32 and `ti[1]` 32 rows on d_only. A per-block expectation (a mutation header, a coverage matrix, localization by block) includes the coupled blocks; "fires outside its block" is not by itself a defect.
- **`ix == ixrb` is not always a plate** (T413). On a limiter geometry's closed core rows (`mhdgeo = 2`, `iy <=
  iysptrx`, `ixp1(ixrb,iy) = ixlb+1`, limiter_d's annulus) face `ixrb` is interior and the guard cells 0 and `nx+1`
  are read by no flux. Plate code at `ixrb` asks `closed_face(ix,iy)` (`bbb/geometry.m`, a `logical` function each
  caller declares) and keeps the interior form there; new plate code must do the same. The atoms' per-column flux
  limits at `ixrb` are still the plate's on those rows (T439).

## Build

- **What a `--noclean` rebuild does not see** (owner, 2026-11-18, AIUE-9 close-out O17; T49; fixed by T27). make compares
  file times only, so before T27 a `--noclean` build with other options compiled nothing, installed the old objects and
  recorded the new flags in `_build_info.json` (probed on macOS and Linux: 0 compile lines, 93 of 93 `.o` unchanged,
  record `-O0`). A `.v` edit was worse: Forthon regenerated its C wrapper but no Fortran was compiled, at the next build
  either (probed: a variable added to `com/com.v`, then a segfault on `com.iprint`, macOS; 0 compile lines on Linux too;
  by reading, Forthon's make rule for `<pkg>_p.F90` has no recipe). make does not know the `.h` files, nor the
  `ncl/pamx_*.inc` that `ncl/nclass_mod.f` includes, at all (probed).
  For such a commit, make a clean build after a change of options, `.v`, `.h` or `.inc`.
  Since T27 a `--noclean` build prints why and cleans when the stamp of the last build (`setup.py:749`;
  `architecture.md` → Build pipeline: flags, compilers, environment, the hashes of the `.v`, `.h` and `.inc` files) is
  missing or differs, or an object, extension or converted `.F` is newer than the end of that build (an older `setup.py`, make
  by hand, a killed build, an interrupted conversion). A compile error or Ctrl-C in make under the same options keeps
  the objects. pip shows the note only with `-v`. A clean that must happen and leaves files in `build/` stops the build;
  a build without `--noclean` goes on as it always has, but then leaves no stamp, so the next `--noclean` build cleans.
  By design still **not seen**: another Python of the same ABI tag (presumed; another tag fails at import, probed),
  other numpy or Forthon
  versions, an edited `Makefile.Forthon` or conversion rule in `setup.py`, a file from another build that keeps an old
  time (`cp -p`, `rsync -t`), a source (`.m`, `.F90`, `.f`) restored with an old time (a `cp -p` backup moved back;
  `.v`, `.h` and `.inc` are hashed, so such a restore is seen) and two builds in one tree at once: make a clean build
  after these.
- **A source tar made on macOS carries AppleDouble `._*` files** (T254, T368). macOS `tar` (bsdtar) stores each
  file's extended attributes as a `._<name>` member next to it, so a tar of a checkout, unpacked in a Linux container,
  has `._*.m` files, which broke the MPPL converter in T254's Linux build (its record; the UnicodeDecodeError and the
  lost build round are from issue #368, not re-run). Make the tar with `COPYFILE_DISABLE=1 tar --no-xattrs --no-mac-metadata -cf …`
  (from a script file: the permission check refuses a `VAR=… cmd` prefix, `CLAUDE.md` → Gotchas). macOS `tar -tf`
  hides the `._*` members; list with Python's `tarfile` instead (probed 2026-12-07, bsdtar 3.5.3: a file with an
  xattr gave a `._a.m` member in a plain tar and nothing with the flags).

## Platform

- **On Linux x86-64, a build that calls glibc's vector math library gives results that follow the CPU vendor**
  (owner, 2026-10-26, AIUE-210; fixed by AIUE-211). Since AIUE-211 the
  Linux build adds `-nostdinc -fintrinsic-modules-path <finclude>` (`setup.py:890-902`), so gfortran no longer
  pre-includes glibc's `math-vector-fortran.h` and the math calls stay scalar (libm): Intel and AMD runners and
  Rosetta give bit-identical yldot references (`yldot-data-v14`, `v15`). `test_installed_no_vector_math` and
  `tests/yldot/linux/generate.sh` refuse a build with `_ZGV` symbols. The trap remains for a build without those
  flags (a commit before AIUE-211, or a custom flag set) and for references before v14, which came from Intel
  runners. Without the flags, gfortran `-O3` vectorizes loops that call `exp`, `log`,
  `pow`, `sin` or `cos` into libmvec's 2-lane `_ZGVbN2v_*` functions (glibc 2.39, the yldot image). An example is
  `fd2tra`'s log interpolation (`bbb/oderhs.m:468-484`, used with `methg = 66`). libmvec's SSE4.1 `log` kernel uses
  `rcpps`, an approximate reciprocal whose bits differ between Intel and AMD. Probed on dnull_imp2, large_dd2c and
  imp7:
  - Intel 8573C and 8370C agree with Rosetta (x86 emulation on Apple silicon), shown for dnull_imp2's base. AMD EPYC 7763, 9V45 and 9V74 agree with each
    other, and differ from Intel by round-off in 80-89 steady `yldot` rows.
  - The same binary and inputs give the same result on every run of one vendor. The AVX-512 (present or not) does not
    matter.
  - `GLIBC_TUNABLES=glibc.cpu.hwcaps=-SSE4_1` makes libmvec fall back to scalar libm, and Intel and AMD then agree
    bit for bit, at other values.
  - The five small families' defaults reproduce on both vendors (AIUE-101, run 40268809315). Three of their variant
    vectors, `d_only:bbb.ineudif`, `d_c:bbb.ineudif` and `d_c:bbb.rtg2ti`, differed between native and emulated runs
    whose CPU was not logged. Those are presumed to be AMD runs with the same cause, which is not probed.
  - So, with such a build, a bitwise comparison of two Linux runs holds only on one CPU vendor. With the scalar
    build every case that reached a vectorized call moved by round-off from v13 (1816 yldot entries, all eight
    families; AIUE-211's PR #75), on every CPU.

## Test tooling

- **Importing the yldot harness pins OpenMP to one thread.** `tests/yldot/__init__.py` and `tests/yldot/harness/__init__.py` set `OMP_NUM_THREADS=1` at import (`tests/yldot/harness/__init__.py:10`), and libgomp reads it once, while `import uedge` runs (macOS links gcc's libgomp too; probed 2026-10-22: setting it after the import changes nothing). A process that imports anything under `tests/yldot/` before `uedge` is single-threaded whatever its caller set, and `ppp` quietly lowers a larger `ppp.Nthreads` to what is available (`ppp/omp_parallel.F90:339-342`). A multi-threaded run through the yldot tools starts a child with `OMP_NUM_THREADS` in its environment, imports `uedge` before `yldot.harness`, sets `ppp.Nthreads` itself, and checks the effective `ppp.Nthreads` after the run (`tests/yldot/tools/measure_roundoff.py:66-70`, AIUE-87).
- **The yldot `Runner`'s forkserver keeps the environment of its first start** (T192, T213). In forkserver mode (the
  default where available, `tests/yldot/harness/process.py:163`), the server starts once per process, at the first
  `start()`, and every child forks from it, so an environment variable the caller sets between evaluations never
  reaches a child: T192's probes set perturbation variables per entry and had to be redone with a control file the
  parent rewrites and the child reads. Pass a per-run setting through such a file (read, for example, by an
  `evaluate(pre='module:function')` hook, which runs in the child), or run with `YLDOT_START_METHOD=spawn` (probed
  2026-11-28 with plain `multiprocessing`, Python 3.14.3: a variable set after the first start reached a spawn child,
  not a forkserver one). The forkserver's heap layout follows the environment size at that first start too
  (presumed, from T192's CI probe run 45867784394).
- **The yldot `Runner` switches the parent's cwd and `HOME` while a child starts.** `isolated()` sets both to its
  isolation directory around each child start (`tests/yldot/harness/process.py:103-117`). A script that evaluates on
  threads, or does anything else meanwhile, uses absolute paths: T299's probe saved `.npz` files under a relative
  path from 5 threads, and a write during a start failed with FileNotFoundError (T299).
- **pytest's `-W` cannot name a warning class from `tests/yldot`.** `-W` (and `filterwarnings` in an ini) imports the
  warning's class before `tests/` is on the path, so `-W error::yldot.<module>.<Class>` fails ("Failed to import
  filter module 'yldot'"; AIUE-96, AIUE-189). Give such warnings a fixed message prefix and filter on it with a
  builtin category: `-W "error:<prefix>:UserWarning"` (`tests/yldot/harness/build.py:17-19`, `REPORTED`;
  `tests/yldot/tools/run_mutations.py:826`).
- **A script that drives the yldot harness itself needs a `__main__` guard.** A script that calls
  `Runner(...).evaluate` outside pytest puts the calls under `if __name__ == "__main__":`. Under spawn
  (`YLDOT_START_METHOD=spawn`, which coverage runs need, `testing.md` → Coverage), the child re-imports the script,
  and a module-level call crashes it at once ("An attempt has been made to start a new process before the current
  process has finished its bootstrapping phase"; the harness reports `status='crash'` with no result). pytest never
  hits this, since conftest imports are not `__main__` (AIUE-107 probe 6, AIUE-248; the mechanism re-probed
  2026-11-10 with a plain `multiprocessing` spawn at module level: the same message, child exit code 1).
- **In a checkout, `importlib.metadata` may find the tree's `uedge.egg-info` before the installed `uedge`** (T254,
  T369). `python -m pytest` from the repository root puts the root first on `sys.path`, and a `uedge.egg-info` a
  build left in the tree is a second distribution of the same name, listing `src/uedge/…`. So
  `importlib.metadata.distribution("uedge")` and `files("uedge")` can describe the checkout instead of the venv's
  dist-info; T254's installed-files test then skipped silently, found by mutation testing (issue #369; T254's record
  lists it as a recommendation; not re-run). To check installed files, iterate `importlib.metadata.distributions()` and take the `uedge` one whose
  RECORD holds the build record `_build_info.json` (`installed_record`, `tests/compat/test_snapshot.py:156-166`,
  whose docstring records the probe).
- **A worktree that runs UEDGE cases must have a short path: UEDGE's rate paths are 120 characters** (T267, T355).
  `aph.aphdir`, `api.apidir` and `com.coronalimpfname` are `character*120` (`aph/aph.v:19`, `api/api.v:102`,
  `com/com.v:322`). The OpenMP repro deck falls back to a relative path and then stops with "Rate directory path
  longer than 120 characters" (`tests/deterministic_omp/case/input_mod4.py:19-24`). In T267 a throwaway worktree in
  the session scratchpad made `serial_check.py`'s repro presets `HARNESS ERROR` and failed 9 PR-tier tests
  (`test_limiter_setup` x4, `test_setup_refusals` x5: "Cannot find ehr2.dat"); the same runs passed from
  `../uedge-wt/T267` (T267 record, Validation, rehearsal steps 6a-6b; not re-run). So every worktree that runs cases (the yldot
  suite, `serial_check.py`, a reviewer's or a probe's), throwaway ones included, goes under `../uedge-wt/`
  (`branching.md` → Worktrees). A worktree that only runs the reference guard (`validate` step 3) evaluates no case.
