# UEDGE gotchas: traps that are by design, not bugs

Behaviour that is intended (or at least not a defect to ticket) but has cost a ticket time because a model or a person
assumed otherwise. YOLO edition (tracker epic T455): taken from the guarded line at `fd5734c8`, with the yldot test-tooling
entries left out (the YOLO line has no `tests/`); add a new by-design trap of UEDGE itself here, in the commit that
finds it. Mentions of yldot families and decks name the guarded line's test cases. Traps that can bite in any session (the MPPL
converter, hooks, the shell) stay in `CLAUDE.md` → Gotchas. Each entry cites its evidence (a probe, a run id or a
`file:line`); a claim taken from a ticket or an earlier run and not re-checked says so (presumed, with its source;
AIUE-216).

## Running UEDGE from Python

- **Forthon runtime.** Reading an unallocated dynamic array raises `Array is unallocated` (it does not return an empty array). `allocate()` keeps a dynamic array's values when its dimensions are unchanged; when they change, `gchange` keeps the overlapping block and zero-fills the rest (probed on `Interp`, AIUE-141). Importing `Forthon` (e.g. `Forthon.interfaceparser`) parses `sys.argv` and exits with usage when argv has one entry, so set `sys.argv` first. Count `+input`/`+maybeinput` variables with Forthon's parser or the built module's `getvarattr`, not with grep (`.claude/context/variables-forthon.md`).
- **A string-array element set from Python is NUL-padded in Fortran's memory** (AIUE-239). A Forthon string array (`Filename` or `character*N`: `com.mcfilename`, `hdfilename`,
  `api.inelrad`, `inelmc`, `inelrates`, …) reaches Python as a numpy view of the Fortran storage (`com.mcfilename` is
  `|S256`, `owndata` False). Assigning one element, `com.mcfilename[0] = "abc"` (as every impurity deck does), is numpy's assignment: it stores `abc` and 253 NULs. Assigning the whole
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
- **`bbb.pandf` needs an `exmain` first.** The equation indices (`idxn`, `idxu`, `idxte`, …) are set by `convert`
  in `ueinit`, which `exmain` runs. Before that they are 0, and a `pandf(-1,-1,…)` call after a deck and an
  `hdf5_restore` read `yl(0)` and wrote `yldot(0)`. That heap overwrite surfaced later as an intermittent SIGTRAP
  in malloc (6 of 30 runs). Since YOLO T479, `pandf` stops with an `xerrab` unless `neqidx` (set by `convert`)
  equals `neq`. To evaluate the RHS at a restored state, run one `exmain` with `ftol = 1e20` first. It takes no
  Newton step, and `yl` then holds the restored state. Then call `pandf`, as `tools/yolo/rhsomp.py` does.
- **UEDGE has a time-dependent and a continuation solver; don't loop `exmain` by hand** (owner, 2026-11-28, T21). To
  advance or relax a state in time use `rundt` with `t_stop`; to move an input towards a target use
  `continuation_solve` (`.claude/context/python-layer.md` → Solvers). A hand-written `exmain` loop recomputes setup,
  Jacobian and preconditioner on every call and cost T21 about 45 min for four steps of about 1e-8 s.
- **Several cases in one Python process** behave differently from a fresh process, by design (owner, 2026-10-21). Check a multi-case run against a fresh process:
  - A second deck's grid is read only if `bbb.newgeo = 1` is set before its `exmain`. `ueinit` sets `newgeo = 0` after reading a grid (`bbb/odesetup.m:1273-1275`) and the decks never set it, so without it the new state runs on the old mesh.
  - Settings the first deck sets and the second does not reset carry over. Example: nonog's `com.isnonog = 1` carried into orthogonal_unittest gives fnrm 1.35 vs 0.128 fresh, with the state copied exactly. When only the mesh should differ, use one deck for both cases.
  - With the default `isgindx = 1` (`bbb/bbb.v:3189`), the normalised mesh `xnrm`/`ynrm` is built from the indices only (`bbb/geometry.m:3034-3062`; `isgindx = 0` uses true distances). Two gridue files with the same nx, ny and X-point indices give identical `xnrm`/`ynrm`, however different their geometry. Interpolation onto a stretched mesh is not a supported path.
  - To compare two decks' inputs, run `bbb.allocate()` on both first (owner, 2026-10-28, AIUE-191). `allocate` runs `setwallbcarrays` (`bbb/odesetup.m:339`), which fills the
    per-cell wall-BC arrays (`*ix`) from their scalars. A deck that allocates mid-way, such as the guarded line's yldot deck
    d_only, leaves those arrays holding the scalars from that point, so a raw
    comparison reports differences the run never sees (AIUE-106).
  - A deck that calls `bbb.allocate()` before it has set every species count can stop when it runs a second time in the same process, because the values its first run set later in the file are still there. The guarded line's yldot deck d_mols sets `com.ngsp = 1`, allocates, then sets `bbb.igspsori[1] = 2` and `com.ngsp = 2`. Run again, that `allocate` stops with `wall source isor=2 has igspsori=2 …; each must be in 1..ngsp` (`bbb/odesetup.m:212`; the lower bound and the plate sources are checked too since T182, YOLO line). Run each evaluation in its own process (the yldot suite does: `child_reuse = false` in every measured `family.toml`, AIUE-86); don't reorder the deck.
  - Rate tables read by one run stay for the next: `newaph = 0` / `newapi = 0` keep them (the Multicharge tables too, since YOLO T147, `bbb/odesetup.m:1180-1202`), and a fresh process with `newaph = 0` and a table `istabon` stops in `ueinit` (`chkaphtab`, `aph/aphread.m:137`). Nothing checks that kept tables match a changed `istabon`. `api.readmc` appends to the tables in memory and refuses a file whose sizes or grid differ from them (YOLO T403).

## Model layout

- **Inertial neutrals (`isupgon(1) = 1`) live in the ion arrays** (owner, 2026-10-22). Indices here are Fortran (1-based):
  - The hydrogenic atoms are ion species `iigsp`, the hydrogenic slot with `zi = 0` (`bbb/odesetup.m:978-979`; `ifld = 2` in large_dd2c, dnull_imp2 and imp7, probed). Their density is `ni(,,iigsp)` under `isnion(iigsp)`, their parallel velocity `up(,,iigsp)` under `isupon(iigsp)`.
  - `ng(,,1)` is a copy of `ni(,,iigsp)` (`bbb/convert.m:284-286`), so `isngon(1) = 0` does not mean the atoms are not evolved.
  - `ueinit` refuses a layout where `isupgon(1)` and the slots disagree (subroutine `chkneutslot` in `bbb/odesetup.m`, T179 and T143 on the YOLO line): `isupgon(1) = 1` needs `ziin(1) /= 0` and a slot with `ziin = 0` in 2..`nhsp`; such a slot needs `isupgon(1) = 1`. Diffusive neutrals (`isupgon(1) = 0`, no `ziin = 0` slot, e.g. `nisp = 1`) pass. Toggling `isupgon` after `ueinit` is not caught until the next `ueinit`; the momentum residual of a `zi = 0` slot is reset every call since T146, so such a toggle no longer drifts.
  - Atom temperature: `istgon(1) = 1` evolves `tg(,,1)` separately; `istgon(1) = 0` sets it from `ti`, whose equation is then a common ion and atom energy equation.
  - Saved states hold the copies: `ngs(,,1) = nis(,,iigsp)` and, with `istgon(1) = 0`, `tgs(,,1) = tis`, bit for bit (every yldot state checked, AIUE-91).
  - Never infer a species slot's meaning from its position: read `ziin`, `znuclin`, `isupgon`, `istgon` from the run, and say which index convention (Fortran or Python) a label uses.
  - `psordis`, `emolia` and `eiamoldiss` have `nispdis = max(2,nisp)` planes, not `nisp` (`com/com.v:27`, set in `bbb/odesetup.m:290`; T141 on the YOLO line): plane 2 is the "dissociation products to atoms" source even when `nisp = 1`, where it is not an ion species. A Python reader takes `[:,:,1]` from them at any `nisp`; for arrays sized `nisp` it must not.
- **The proton mass is `bbb.mp`** (CODATA 2018 since T335 on the YOLO line): `ueinit` copies it into `aph.m_prot` and `api.promas` (`setmprot` in `bbb/odesetup.m`), so a deck sets `bbb.mp` only; a value written to the other two is overwritten. `ncl.z_protonmass` and `nclass_mod.f`'s locals are separate literals (NCLASS is called from Python only).
- **A continuity fault shows in the up, te and ti rows of `yldot` too** (owner, 2026-10-23, AIUE-158). With the defaults `isflxvar = 0` and `isrscalf = 1` (`bbb/bbb.v:1377,1380`), `pandf` calls `rscalf` (`bbb/pandf.m:742`), which turns the conservative residuals d(nv)/dt and d(nT)/dt into dv/dt and dT/dt (`bbb/oderhs.m:562-762`): `yldot(up)` subtracts `up·nbvdot`, built from `yldot(ni)` and the neighbour's `resco` (`bbb/oderhs.m:664,695`), te subtracts `te·` the charge-weighted sum of the ion density derivatives, and ti `ti·` their sum over ions (the inertial atoms enter only through `cftiexclg` when `isupgon(1) = 1`, the gas through `cngtgx(1)` otherwise; `bbb/oderhs.m:706-722`; with `isrscalfodt = 1`, T421 on the YOLO line, those `T·dn/dt` and `u·dn/dt` terms take the old step's `ylodt` in a real time step). AIUE-89's continuity sign flip fired `ni[1]` 32, `up[1]` 28, `te[1]` 32 and `ti[1]` 32 rows on d_only. A per-block expectation (a mutation header, a coverage matrix, localization by block) includes the coupled blocks; "fires outside its block" is not by itself a defect.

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

## Platform

- **On Linux x86-64, a build that calls glibc's vector math library gives results that follow the CPU vendor**
  (owner, 2026-10-26, AIUE-210; fixed by AIUE-211). Since AIUE-211 the
  Linux build adds `-nostdinc -fintrinsic-modules-path <finclude>` (`setup.py:890-902`), so gfortran no longer
  pre-includes glibc's `math-vector-fortran.h` and the math calls stay scalar (libm): Intel and AMD runners and
  Rosetta give bit-identical yldot references (`yldot-data-v14`, `v15`). On the guarded line, `test_installed_no_vector_math` and
  the yldot Linux generator refuse a build with `_ZGV` symbols (the YOLO line has no such check). The trap remains for a build without those
  flags (a commit before AIUE-211, or a custom flag set) and for references before v14, which came from Intel
  runners. Without the flags, gfortran `-O3` vectorizes loops that call `exp`, `log`,
  `pow`, `sin` or `cos` into libmvec's 2-lane `_ZGVbN2v_*` functions (glibc 2.39, the yldot image). An example is
  `fd2tra`'s log interpolation (`bbb/oderhs.m:493-509`, used with `methg = 66`). libmvec's SSE4.1 `log` kernel uses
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

