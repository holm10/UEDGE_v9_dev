# Testing — what actually exists

**The yldot suite (`tests/yldot/`) is the regression suite.** The old one, on the fork's `origin/pytests` branch, is
retired (AIUE-107): the yldot PR and nightly tiers take more `bbb/pandf*.F` branches than it did (Coverage, below),
and its last state is kept in "Retired suite" below. CI runs the yldot PR tier (`build-test-wheel.yml`, AIUE-103, CI
facts below). There are no unit tests of individual Fortran routines.

The repository holds three test trees. `tests/compat/` (T254) tests the `uedge.compat` package: the schema of its data,
the committed `exclusions.json`, `dev.json` and the 20 tag snapshots (`test_history.py`, T255), the change log
(`test_changes.py`, T256), the `provenance` group of saves (`test_provenance.py`, T258), the defaults
snapshot of the installed build (`python-layer.md` →
Version-compatibility data), the data check (`test_check_defaults.py`, T261) and the build check
(`test_build_check.py`, T262); run it as `pytest tests/compat`, about a minute with `-n 8`; no CI job runs it yet
(CI runs only the build check's script, `tests/compat/build_check.py`, CI facts below). `tests/deterministic_omp/` is the OpenMP Jacobian reproducer of AIUE-8 (deck, trimmed
data, `tests/deterministic_omp/tools/fingerprint.py`; see `tests/deterministic_omp/README.md`; its rate
files are the synthetic ones of `tests/yldot/data`, T169), with the bitwise harness in `tests/deterministic_omp/harness/` (OpenMP vs serial: `cli.py`, with the test flow `cli.py flow`, see
`openmp-jacobian.md`; serial old vs new: `serial_check.py`). No CI job runs them yet. Each run directory's
`run.log` is in time order (`GFORTRAN_UNBUFFERED_PRECONNECTED` and the workers' line-buffered stdout, AIUE-239,
probed), so a failed run's reason (`flow.failure_reason`, `serial_check.error_cause`) takes the log's tail of whole
lines (`runner.log_tail`) when the exception has no text or the run crashed without writing its record.

`tests/yldot/` is the yldot suite (epic AIUE-9). Run it as `pytest tests/yldot` (never `pytest tests/`). In a
background or batch run whose log is read later, pass `-rf --tb=short`, so each failure's id and text survive the
session's fetch summary (AIUE-198: with `-q` the summary hid the FAILURES section, AIUE-99). One bullet
per component; a ticket that adds a component adds a bullet, one that changes a component edits only its bullet:

- **Families** `tests/yldot/families/<f>/`: `input.py` in normal form (it never loads a state), the grid,
  `reference_state.h5`, a seeded perturbed `base_state.h5` and `family.toml` (provenance, convergence norms, σ, seed,
  floors, `[evaluation]` W/P/timeout/Δt, owner-confirmed `[regions]`); the rate files once in `data/` (synthetic, next
  bullet). A measured
  family (AIUE-86) has W = P = 1, `child_reuse = false` (owner: one fresh child per evaluation; d_mols' `input.py`
  cannot run twice in one process) and a `[history]` table; an unmeasured one keeps the 2/2 placeholders.
  Both states are round-trip fixed points: re-saved after one `exmain`, so a further `exmain` changes no saved entry
  (AIUE-140: `convert` and `convsr_vo1` do not round-trip exactly, and `gridseq` re-saves the result).
  Neither state need be converged (owner, T21, T15): the suite checks yldot and the Jacobian at a fixed state for
  source changes and `converged` gates nothing, so a state is chosen by its ratio rule and σ (`accepted_ratio` for
  blocks far from balance), not by Newton convergence.
  The Tg families (T22; owner, 2026-11-24) evolve a gas temperature, which no other small family does: `d_mols_tg`
  (atoms and molecules, `istgon(1:2) = 1`, neq 600) and `d_only_tg` (atoms, neq 480, for the `ishymol = 0` drift
  heating). Each takes its parent family's grid and `reference_state.h5` as they are, with no relaxation, and appends
  the owner's settings (cftiexclg 0, the atoms' Tg boundary options 2/4/4/4/4, the drift heating on) to its deck. The
  base state of `d_mols_tg` misses the ratio rule in its two Tg blocks, accepted by the owner
  (`accepted_ratio` in `family.toml`).
  `sf105_imp6` (T21; owner, 2026-11-28) is the first snowflake family: the owner's `snowflake105` case (D, inertial
  D atoms, C 1+..6+ as ion species, drifts and potential on, 69x28, `nxpt = 2`, neq 29820), its UETOOLS deck in
  normal form. It is masked: its files keep no trace of the case's origin, and its state was relaxed four time steps
  on the family grid before `make_base_state` (masking only). Its deck sets `com.redopltvtag = 1`, as imp7's, against
  a macOS -O3 spread at the plate corner ix = 1, iy = 28. Its base state misses the ratio rule in the C5+ continuity
  block, accepted by the owner. Its `[regions]` use the snowflake105 rule (Comparator, below). Its deck sets
  `bbb.premeth = "ilut"` (owner, 2026-11-29): with the owner's `"banded"`, the band across the snowflake cuts made one
  child 4.1 GB, and four at once starved the 16 GB CI runners (generate run 46284318611 and three PR-tier jobs lost
  their runner); `"ilut"` gives 1.3 GB and bit-identical yldot and yldot_J in the steady, timestep and intake
  evaluations. Its child takes 0.52 s steady, about 700 CPU-s for the sweep on an M4 Pro.
  `sf75_imp6` (T237; owner, 2026-11-30) is its mirror: sf105_imp6's deck with `com.geometry = "snowflake75"` on
  sf105_imp6's grid with each mesh half reversed in ix and z mirrored (T238's `sfgrid.py`; owner, T238 D1), its state
  sf105_imp6's, permuted and relaxed with `rundt` for 1.07e-7 s (T238); same neq, cost and accepted `idxn[6]` ratio,
  `[regions]` rule `snowflake75`, five nightly legs as sf105_imp6's. snowflake135 has no family: its neighbour block
  is 105's copied, and `tests/yldot/test_snowflake_geometry.py` (sf105_imp6's PR shard) requires sf105_imp6 run as
  135 to give its yldot bit for bit, and `isnfmiy = 1` to be refused for 45, 75, 105, 135 and 165 (owner,
  2026-11-30, T237).
  The INGRID snowflake families (T300; owner, 2026-11-30, T300 D1-D5) take the angles and cut layouts sf105_imp6
  and sf75_imp6 do not reach: `sf45_imp6` (snowflake45), `sf15_imp6` and `sf15a_imp6` (snowflake15 without and with
  adjacent cuts), `sf165_imp6` (snowflake165) and `sf75i_imp6` (snowflake75 without adjacent cuts). Each runs
  sf105_imp6's deck with `com.geometry` set, a text `gridue` and sf105_imp6's diffusivities as the constants its
  `inputs.h5` holds (no `inputs.h5`), on an INGRID grid (56x12, neq 11368; sf15a_imp6 51x12, neq 10388) that T238
  made once on a synthetic equilibrium (INGRID is not a suite dependency, T238 D5). Their reference states are
  sf105_imp6's state mapped onto each grid and accepted unrelaxed (T238 D2: `rundt` cannot take a first step), so
  every block misses the ratio rule and all 14 are accepted at sigma 0.05 (owner, T300 task 3; `accepted_ratio`).
  Each grid's `fy search failure` faces (16-26, on the separatrix rows; `bbb/geometry.m:2423-2429`) take the
  orthogonal y-stencil on the failed side, accepted (T300 D4, `family.toml` `grid_notes`); they store today's
  behaviour of the faults of epic T294 (T296: sf165_imp6's `ix_fl_bc`; T297: sf15_imp6's and sf15a_imp6's `ixmp` on
  the cut guard; T299: the isfniycbozero range). A child takes 0.26 s steady, about 350 CPU-s for the sweep on an M4
  Pro; two nightly legs each (locality, rest; T300 D5).
  `dnbot_d` (T14; owner, 2026-11-28) is the up/down-symmetric owner family: `geometry = dnbot`, `com.isudsym = 1`,
  the lower half 64x44 with the midplane cut at nxc = 30 (guard columns 30, 31), D with inertial atoms, neq 18216. Its
  case is masked (no trace of its origin is kept), its state relaxed five time steps on the family grid before
  `make_base_state`, its deck sets `com.redopltvtag = 1` (as imp7's: without it macOS `-O3` raised the ni and ti
  rtol of every family) and `idxn[0]` misses the ratio rule (`accepted_ratio`).
  The half-slab families (T16; owner, 2026-11-28) run slab_phi's generated slab with `com.isgrdsym = 0` (the
  symmetry plane at ix = 0, the plate at ix = nx+1) for the family-level `bbb.isfixlb`: `slab_fixlb2` (`nycore = 1`,
  `isfixlb = 2`, the symmetry point, neq 4522) and `slab_fixlb1` (`nycore = 0`, `isfixlb = 1`, fixed profiles from
  `nib`/`upb`/`teb`/`tib` at ix = 0, neq 4284). No such deck starts from flat profiles, so their states come from
  `tests/yldot/tools/make_half_slab_state.py` (slab_phi's state mapped by distance to the plate, a few guarded time steps, not
  converged); `bbb.isfixlb` stays EXCLUDED with its old reason text, which every manifest stores (owner).
  Their mirrors (T236; owner, 2026-11-29) are the family-level `bbb.isfixrb`'s: `slab_fixrb2` (`isfixrb = 2`, neq 4522)
  and `slab_fixrb1` (`isfixrb = 1`, neq 4284), the plate at ix = 0 and the isfixrb boundary at nx+1 (ixpt1, ixpt2 =
  24, 33). UEDGE cannot generate that mesh (`mhdgeo = -1` always builds the core first, `bbb/geometry.m:535-537`, and
  a negative `com.nxomit` is not applied to a generated mesh), so `tests/yldot/tools/make_mirror_family.py` writes
  slab_fixlb2's and slab_fixlb1's generated mesh mirrored and shifted to R0 (`--r0`: slab_fixrb2 10 m since T306,
  slab_fixrb1 100 m, the tool's default) into a committed `gridue.hdf5`,
  read with `mhdgeo = 1` (`[regions]` rule `mirrored_half`, `tests/yldot/harness/compare.py`), and mirrors T16's reference states.
  The decks reverse `b0` and scale `pcoree`/`pcorei` by the core-area ratio (2 pi R: 62.828711 at 10 m, 628.31539 at
  100 m), so the mirrored state balances as T16's (owner, 2026-11-30). R0 is not free under `com.isnonog = 1`: on the
  orthogonal slab `nonorthg`'s stencil weights are round-off of the file's coordinates (1.5e-11 at 100 m, 3.6e-12 at
  10 m) placed by the sign of round-off angles, which libm's one-ulp `acos` differences flip between macOS and Linux;
  at 100 m that moved two rows of slab_fixrb2's `com.isnonog=1` by 7.66 x tol_i, at 10 m 0.0009 (T306,
  `../uedge-wt/data/T306/`). The slab generator is build-dependent at the ulp level, so a re-mirror records its build. `tests/yldot/tools/mirror_check.py` compares each with its T16 twin row by
  row (boundary-conditions.md → isfixlb/isfixrb); `bbb.isfixrb` stays EXCLUDED with its old reason text.
  The limiter family `limiter_d` (T15; owner, 2026-11-29) runs `com.islimon = 1`: d_only's deck on the circular
  annulus (`mhdgeo = 2`, 16 x 10, `ix_lim = 8`, `iy_lims = 5`, neq 1512) that `torangrd` generated once, committed
  as `gridue` and read with `gengrid = 0` (`tools/make_limiter_family.py grid` regenerates it, byte for byte on macOS arm64; another platform may differ
  in the last digit, presumed, not probed). The gridue route keeps
  `ixmnbcl = ixmxbcl = 1`, so the SOL ends at sheath plates at ix = 0 and nx+1 with the limiter between them (the
  generator sets both to 0 for `mhdgeo = 2`, `bbb/odesetup.m:126-127`). Its deck sets `bbb.islbcn = 3` (T413). Its
  reference state is UEDGE's `restart = 0` profile, not relaxed (`make_limiter_family.py start`); the suite needs no
  time step from it. Before T413 none converged (T249, T395): the plate code ran on the closed core rows, which
  `tests/yldot/test_closed_core.py` now checks (rows, face forms, a first step, and the scope: a generated annulus,
  core-only rows, `isfixrb` and a slab without legs keep the plate). Five blocks miss the ratio rule, accepted (`accepted_ratio`); `[regions]` takes the `mhdgeo = 1` rule
  (`ixpt1 = 0`, `ixpt2 = nx`: no legs). `overrides.toml` lists every coded value of the limiter selectors
  (`islbcn`, `islbcu`, `islbce`, `islbci`, `islbcp`) and `recycml = -10` in `limiter_d` only (owner, 2026-11-29).
  Its shard takes 195 of `limiter_patch`'s 281 executable lines (`--coverage` at 086a1812): untaken are the `islbcg`
  options (no `ng` evolved), the sputtering blocks (`isimpon` 4..7, not reachable with D only) and the `tg` rows
  `ueinit` refuses (T225); `bbb.isupgon` is excluded from its locality scope as in d_only (AIUE-208).
  The twelve small families (`d_mols_tg` and `d_only_tg` added by T22, `slab_fixlb2` and `slab_fixlb1` by T16, `limiter_d` by T15, `slab_fixrb2` and `slab_fixrb1` by T236) keep all their files in git; the eleven owner
  families (`large_dd2c`, `dnull_imp2`, `imp7`, AIUE-91; `sf105_imp6`, T21; `dnbot_d`, T14; `sf75_imp6`, T237; the five INGRID snowflake families, T300) keep only `input.py` and `family.toml` there: their grid, `inputs.h5` (none for T300's), states and `sigma.h5` are
  release assets of the release their manifest names (`yldot-data-v13` since AIUE-101; owner, 2026-10-22, D6),
  gitignored, with their SHA-256s only in `references/<f>.manifest.json` (owner, 2026-10-21); a manifest naming
  release assets under `families/<f>/` is what makes an owner family (`manifest.owner_family`). `conftest.py` fetches every manifest's release assets at the start of the session
  (`fetch_data.fetch`: download if absent, SHA-256 check, link; decision 23, owner 2026-10-22, AIUE-156); nothing
  under `tests/yldot/` skips. If the fetch is impossible or `--yldot-no-fetch` is given, a test parametrised over a
  family with absent `families/<f>/` assets fails at setup naming the cause, except those marked `toml_only`;
  different files fail (`test_smoke.py::test_external_files`). The marker `nightly` (AIUE-96) is the nightly tier
  (PRD §4): the PR tier runs `-m "not nightly"`; the owner families' variant tests (AIUE-99), their default
  locality tests and every variant locality test (`test_locality_variant`, about 2,900 with the small families';
  AIUE-101) carry it.
  `--yldot-shard NAME` (repeatable; AIUE-103) keeps one CI shard: a family's tests (by their `family` parameter) or
  `common` (the rest); `tests/yldot/tools/shards.py` defines the shards, so a test is in exactly one. A test that uses a family's
  files takes the family as its `family` parameter, or it lands in `common` (`test_thresholds.py`'s comparator tests
  were re-parametrised for this, AIUE-103). The test dependencies are the `test` extra (`pip install ".[test]"`).
  Every family holds `sigma.h5`, the measured round-off spread σ_i per configuration (see Tolerances). The
  reference files `references/<f>.h5` are release assets of the release their manifest names, gitignored, named by
  `references/<f>.manifest.json`; `fetch_data.py` fetches them. Every family's holds the defaults and the
  SENSITIVE and EQSET variants and its manifest classifies every variant (since AIUE-99, which swept the owner families'
  sketch stores and made `bbb.isfixrb` family-level; AIUE-88, AIUE-94); `yldot-data-v13` (AIUE-101, `locality-only`
  on Intel) keeps every v9 default and variant bit for bit and adds the locality data. `yldot-data-v14` (seven
  families) and `v15` (imp7) are full sweeps with the scalar-math Linux build (AIUE-211), the same on any x86 CPU.
  `yldot-data-v21` is a full dnull_imp2 sweep (run 43282441560 from 979fe041) for AIUE-254 (`add_timestep` skips
  the internal boundary-condition rows) and AIUE-253 (the orthogonal cut-guard face), one regeneration for both.
  `yldot-data-v22` is a full sweep of the five small families with the boundary-condition sets and value lists (run
  43355786083 from 003370ef, AIUE-257), `v23` adds large_dd2c's six sets (`--only`, run 43451194928 from b86d14b8).
  `v25` (imp7, run 45428198918) and `v26` (d_c, slab_phi, large_dd2c, dnull_imp2, run 45428193326), both from 457a81d7,
  are full sweeps with the synthetic rate files (T169, next entry). `v27` (run 45650284601 from 1032dc11, T22) is a full
  sweep of d_mols_tg, d_only_tg and large_dd2c after the tg rtol rise; in large_dd2c only the `tg[2]` sketch weights and
  projections moved (thresholds, defaults and classes as in v26). `v28` (imp7, run 45729539152) and `v29` (the other
  nine families, run 45729542774), both `--only` from 9177593d (T24), store the 133 equation-set variants as EQSET and
  add the 21 set entries of the six `set:eqoff-*` sets; no other entry or dataset moved. `v30` (run 45762306234 from
  2bd360f3, T23, `--only` of d_only, d_mols, d_c, ortho, slab_phi and large_dd2c) adds the 55 entries of T23's 19 sets
  and regenerates the six `set:pfvsix*` sets with their new cycles (30 entries); no other entry or dataset moved.
  `v31` (run 46058824648 from fd950b62, T17) is a full sweep of d_only, d_mols, d_c, ortho, slab_phi, d_only_tg and
  d_mols_tg with the decks reading the synthetic rate files: the `com.istabon` 0-17 lists, T17's seven sets and
  d_mols_tg's `bbb.sigvi_floor = 1e-18` (T201); defaults and σ bit for bit as before, 13 entries moved (T17's record).
  `v32` (run 46155378736 from 240fb32f, T20, mode rename) renames `bbb.ineudif` to `bbb.ineudif=3` in the five small
  families with identical data, and `v33` (run 46158068300 from 37133190, T20, `--only` of the same five) adds
  `bbb.ineudif=0`, `=1`, `=other`, `set:pfpuff-narrow` and `set:ifixsrc` (25 entries); no other entry moved (the
  `/steady/locality_variants/*` datasets of d_only, d_mols and ortho gain the patterns of `=0` and `=1`).
  `v34` (T21, hand publish, no references) holds sf105_imp6's grid, `inputs.h5`, states and `sigma.h5`, the bootstrap
  of a new owner family (owner, 2026-11-29); `v35` (run 46294090331 from 942d3284, T21) is sf105_imp6's first sweep
  from them: 1009 variants (395 SENSITIVE, 544 INERT, 7 MARGINAL, 9 INVALID, 39 EXCLUDED, 15 EQSET), reference file
  10.78 MB, generate 87 min on a Xeon 6975P-C (child wall 15687 s over 1412 evaluations).
  `v36` (T14, hand publish, no references) holds dnbot_d's grid, `inputs.h5`, states and `sigma.h5`, the same
  bootstrap; `v37` (run 46319053263 from 6c7d19a3, T14) is dnbot_d's first sweep from them: 1009 variants (300
  SENSITIVE, 644 INERT, 6 MARGINAL, 4 INVALID, 45 EXCLUDED, 10 EQSET), every class as on the macOS host previews,
  reference file 5.33 MB, generate 22 min on a Xeon 6975P-C (child wall 2978 s over 1311 evaluations).
  `v38` (run 46335395886 from 44f7e121, T16) holds the half-slab families' first sweep: slab_fixlb2 1013 variants
  (281 SENSITIVE, 654 INERT, 9 MARGINAL, 7 INVALID, 47 EXCLUDED, 15 EQSET; 6.74 MB) and slab_fixlb1 1011 (283
  SENSITIVE, 651 INERT, 9 MARGINAL, 7 INVALID, 49 EXCLUDED, 12 EQSET; 6.44 MB), every class as on the macOS host
  previews, `bbb.newaph` INVALID through the Linux-only `--checkbounds` stop as in slab_phi and d_c (AIUE-229);
  generate 14.5 min on a Xeon 6975P-C (child wall 468 s and 432 s over 1305 and 1301 evaluations).
  `v39` (run 46356210291 from 23c510ae, T15) holds limiter_d's first sweep: 1024 variants (319 SENSITIVE, 621
  INERT, 19 MARGINAL, 4 INVALID, 50 EXCLUDED, 11 EQSET; 2.55 MB of its 3 MB cap), the reference file bit-identical to
  the Linux image preview of 086a1812 and every class as on the macOS host preview; the `--checkbounds` audit 0
  findings (the 4 INVALID are setup refusals); generate 22.5 min on an AMD EPYC 9V74 (child wall 3867 s over 2281
  evaluations).
  `v40` (run 46438483231 from 1f031c2e, T236) holds the mirrored half-slab families' first sweep: slab_fixrb2 1012
  variants (281 SENSITIVE, 652 INERT, 12 MARGINAL, 7 INVALID, 46 EXCLUDED, 14 EQSET; 6.83 MB) and slab_fixrb1 1011
  (281 SENSITIVE, 652 INERT, 10 MARGINAL, 7 INVALID, 49 EXCLUDED, 12 EQSET; 6.47 MB), every class and default as on
  the Linux image preview of 746db073, and slab_fixlb2 again for its new `com.isnonog=1` (SENSITIVE; 1013 variants,
  6.77 MB; every other class and every default dataset's SHA-256 as in v38); the `--checkbounds` audit 0 findings,
  its 7 failures per family the 7 INVALID (`bbb.newaph` the Linux-only stop, AIUE-229); generate 17.7 min on a Xeon
  6975P-C (child wall 601 s, 572 s and 608 s over 1304, 1299 and 1307 evaluations).
  `v41` (T237, hand publish, no references) holds sf75_imp6's grid, `inputs.h5`, states and `sigma.h5`, the same
  bootstrap; `v42` (run 46477982300 from 0e82e4b1, T237) is sf75_imp6's first sweep from them: 1009 variants (397
  SENSITIVE, 542 INERT, 7 MARGINAL, 9 INVALID, 39 EXCLUDED, 15 EQSET), every class as on the macOS `--noopt` host
  preview (the `-O3` one has `bbb.fngxlb_use` MARGINAL), reference file 10.83 MB of its 13 MB cap; the `--checkbounds`
  audit 0 findings, its 9 failures the 9 INVALID; generate 102 min on an AMD EPYC 9V74 (child wall 18617 s over 1414
  evaluations).
  `v43` (T300, hand publish, no references) holds the five INGRID snowflake families' grids, states and `sigma.h5` (20
  assets), the same bootstrap; `v44` (run 46598828454 from 8a4ec2fb, T300) is their first sweep from them: 1009
  variants each (sf45_imp6 394 SENSITIVE, 543 INERT, 9 MARGINAL, 9 INVALID; sf15_imp6 392, 547, 8, 8; sf15a_imp6 391,
  547, 9, 8; sf165_imp6 396, 542, 8, 9; sf75i_imp6 395, 543, 8, 9; each 39 EXCLUDED, 15 EQSET), every class as on the
  macOS `--noopt` host preview, reference files 8.17-8.38 MB of their 10 MB caps; the `--checkbounds` audit 0
  findings, its failures the INVALID; generate 137.5 min on a Xeon 6975P-C (child wall 4605, 4600, 2453, 4603 and
  4602 s over 1411, 1409, 1408, 1413 and 1412 evaluations).
  `v45` (run 46675408383 from 13950fad, T306) re-sweeps slab_fixrb2 on its mesh re-mirrored at R0 = 10 m: 1012
  variants (282 SENSITIVE, 653 INERT, 10 MARGINAL, 7 INVALID, 46 EXCLUDED, 14 EQSET; 6.84 MB), the reference file
  bit-identical to the Linux image preview of 3e97ab82; against v40 only `bbb.isimpon=2` MARGINAL -> INERT and
  `bbb.pvoli` MARGINAL -> SENSITIVE (owner, 2026-11-30); the `--checkbounds` audit 0 findings, its 7 failures the 7
  INVALID; generate 13.5 min on an AMD EPYC 7763 (child wall 1003 s over 1305 evaluations).
  `v46` (run 47609715411 from 8d429d2f, T301 and T230) re-sweeps slab_fixrb1 and slab_fixrb2 for the isfixrb coding: slab_fixrb1
  1011 variants (282 SENSITIVE, 651 INERT, 10 MARGINAL, 7 INVALID, 49 EXCLUDED, 12 EQSET), slab_fixrb2 1016 (284, 653, 10, 7, 47,
  15; `bbb.ineudif` now 0/1/3 values and `set:isfixrb2-ng-rlimiter-is1dgbx` added); against v40 and v45 slab_fixrb1's `bbb.upb`
  INERT -> SENSITIVE and the default `yldot` moves only in the face-nx and cut-adjacent up rows (declared); the
  `--checkbounds` audit 0 findings, its 7 failures per family the 7 INVALID; generate 14.9 min (child wall 433 s and 470 s over
  1300 and 1311 evaluations).
  `v47`-`v51` (from 24ff14b8, batch T107-B1: T112, T113, T126, T129, T114, T329, T117, T135, T120, T334, T125, T134,
  T241, T291; mode sweep) re-sweep the families its wall, plate and core-potential rows move, each release a run of its own:
  `v47` (run 47850756298) large_dd2c, dnull_imp2, d_c, d_mols, d_mols_tg, d_only, d_only_tg, limiter_d, ortho,
  slab_fixlb1, slab_fixlb2 and slab_phi (the default moves in large_dd2c's ng[2], ng[3], ni[2] guard and phi[1] core
  rows, dnull_imp2's phi[1] core row, d_c's ng[2] guard rows, d_mols' and d_mols_tg's ni[2] and ng[2] guard rows; the
  other seven move only named sets and variants; classes as before except dnull_imp2 `bbb.istipfc` INVALID ->
  SENSITIVE, d_only, ortho and slab_phi `bbb.istipfc=4` and `set:pfti4` INVALID -> SENSITIVE and `set:pfti4-bceiw`,
  `set:pfti4-neut` EXCLUDED -> SENSITIVE (T134's `tg(ix,0,1)`), d_c `bbb.fngyi_use`, `bbb.fngyo_use` SENSITIVE ->
  INERT (T129); generate 144 min on an AMD EPYC 9V45, child wall 7569 s dnull_imp2, 7480 s large_dd2c, 386-2833 s the
  others); `v48` (run 47850606214) imp7 (1009 variants, every class as in v28; the default moves in 84 ng[2] guard
  rows and the phi[1] core row; its locality patterns, which hold no te row, unchanged; generate 170 min on an AMD
  EPYC 9V74, child wall 31186 s over 1406 evaluations); `v49` (run 47897996725) sf45_imp6, sf15_imp6, sf15a_imp6,
  sf165_imp6 and sf75i_imp6 (48 ng[2] guard rows each and the phi[1] core row in sf45, sf165 and sf75i; sf15's and
  sf15a's phi[1] does not move, accepted; generate 138 min on a Xeon 6975P-C, child wall 2454-4611 s over 1406-1411
  evaluations); `v50` (run 47926748274) sf105_imp6 (112 ng[2] guard rows, the phi[1] core row; generate 129 min on
  an AMD EPYC 7763, child wall 23470 s over 1410 evaluations); `v51` (run 47939572743) sf75_imp6 (112 ng[2] guard
  rows, the phi[1] core row; generate 111 min on an AMD EPYC 9V74, child wall 20414 s over 1412 evaluations). In
  the five snowflake families `bbb.fngyi_use` and `bbb.fngyo_use` go SENSITIVE -> INERT (T129), no other class
  changes. T291 removes the te[1] plate-row locality entries (none added): large_dd2c's default pattern 184 -> 149,
  sf105_imp6 326 -> 245, sf75_imp6 362 -> 315, the five INGRID snowflakes' to 0 (sf15a_imp6 2, ti(3,5)), and te[1]
  entries of the `bbb.meth*` patterns and of `bbb.isimpon=6` in d_mols, d_mols_tg, d_only, d_only_tg, limiter_d and
  ortho. Every `--checkbounds` audit 0 findings, its failures the INVALID set.
  `v52`-`v55` (from 64af0c02, batch T107-B2: T110, T133, T331, T115, T116, T118; mode only, each release a run of its
  own; no default moves): `v52` (run 48074440438) d_mols_tg and d_only_tg (`bbb.istgwc=1`, `set:tg-wcix`,
  `bbb.istglb=1`, `set:tg-pfcix5`, `set:tg-wcix5`: tg[1] guard rows, and tg[2] in d_mols_tg; T115, T116, T118;
  generate 13 min on a Xeon 6975P-C, child wall 438 s and 288 s over 981 and 980 evaluations); `v53` (run
  48080846522) d_mols (`bbb.isnicore=3`, `set:core-nicore3`, `set:core-nicore3-recycc`: the ni[1] guard row at (6,0),
  T331; generate 11 min on an AMD EPYC 7763, child wall 960 s over 1042 evaluations); `v54` (run 48085068768) d_c
  (`set:core-imp-nicore4` INVALID -> SENSITIVE, T133; `bbb.isjaccorall`'s locality pattern loses its 78 `ni[8]`
  entries, 400 -> 322, T110; generate 8 min on a Xeon 6975P-C, child wall 347 s over 30 evaluations); `v55` (run
  48074423385) large_dd2c (`bbb.isnicore` INVALID -> SENSITIVE, T133; `bbb.istgwc` and `bbb.istglb` in their tg[2]
  guard rows, T115, T116; generate 74 min on an AMD EPYC 7763, child wall 13802 s over 27 evaluations, the defaults
  and the 19 stored locality patterns). Every other entry, every default and every other stored locality pattern
  bit-identical; no other class changes (d_c's `bbb.isupwi=3` and `set:pfup3` stay MARGINAL on Linux); every
  `--checkbounds` audit 0 findings and no failure (mode only audits the dispatched ids).
  `v56` and `v57` (from 1658448f, batch T107-B3: T109, T119, T122, T123, T124; mode sweep) re-sweep the twelve small
  families: `v56` (run 48208884198) all but slab_fixlb2, `v57` (run 48575479836) slab_fixlb2, which the first dispatch
  left out. One default row moves: d_mols' phi[1] guard row (7,0), by 1 ulp (T123). `bbb.iphibcwi=1` and `=4` INERT ->
  SENSITIVE in the eleven `isphion = 1` families (phi[1] PF guard rows, T123); `set:pfvsix-lyupix` INERT -> SENSITIVE
  (up[1], up[2], T119) and `bbb.isupss=-3` SENSITIVE with new up[1] plate rows (T124) in d_c, d_mols, d_only, ortho and
  slab_phi; d_mols `set:plate-mol-zerograd` INVALID -> SENSITIVE (ng[2], T109); d_mols_tg `bbb.istglb=4`,
  `bbb.istgrb=4`, `bbb.isupgon` and `set:tg-plt4mol`, and d_only_tg `bbb.isupgon`, SENSITIVE -> INVALID (T122's
  refusals in `ueinit`; the first two lose their stored locality patterns). d_mols `bbb.iphibcwi=3` goes INERT ->
  MARGINAL (it keeps the old row, 1 ulp from the new default; accepted by the owner, 2026-12-10). Besides, only
  texts (INVALID reasons of `set:tg-pfc6` and `set:tg-wc6`, EXCLUDED reasons of the `others` values) and the ulp in
  d_mols' `bbb.isnewpot=1` and `bbb.isbcwdt`. Every `--checkbounds` audit 0 findings, its failures the INVALID set;
  generate 68 min and 10 min, both on a Xeon 6975P-C (child wall 459-2624 s over 1302-2788 evaluations, and 705 s
  over 1309).
  `v58` (run 48702295527 from 6d7da5d5, T249, `--only`) adds limiter_d's `bbb.islbcn=3` (steady; an empty stored
  locality pattern), `set:limiter-islbcn3-dt`, `-bcwdt` and `-ineudif3` (timestep), all SENSITIVE, and
  `bbb.islbcn=other`'s new EXCLUDED reason; no other entry moves (`/steady/locality_variants/*` gains the new pattern);
  audit 0 findings; generate 21 min on an AMD EPYC 9V74 (child wall 3732 s over 973 evaluations).
  `v59` (run 48719554898 from 75627a6f, T428, `--only com.isnonog`) moves slab_fixlb2's and slab_fixrb2's
  `com.isnonog=1` (steady; the symmetry face's own `dxnog`); no entry added or removed, no default moves; audit 0
  findings; generate 16 min on an AMD EPYC 7763 (child wall 500 s and 503 s over 27 evaluations each).
  `v60` and `v61` (from e1167099, batch T107-B8: T395, T389, T402, T386 (i)), each release a run of its own: `v60` (run
  48726089926, sweep) limiter_d and slab_fixlb1: limiter_d's default and its variants move in `ni[2]` at (17, iy =
  1..4) only, the right guard-cell atom rows of the periodic core (T395); slab_fixlb1 gains `com.isnonog=1` (T389;
  slab_fixrb1 not, until T323) and moves nothing else; the `--checkbounds` audit 0 findings, its failures the INVALID
  set; generate 42 min on a Xeon 6975P-C (child wall 2099 s over 2292 evaluations, and 432 s over 1305). `v61` (run
  48859773971, `--only set:wallpuff set:wallpuff-nomat bbb.isnicore`) adds d_mols' `set:wallpuff` and
  `set:wallpuff-nomat` and d_only's `set:wallpuff`, all SENSITIVE (T402, T386 (i)), and `bbb.isnicore=other`'s new
  EXCLUDED reason in d_c, d_mols, d_only, ortho and slab_phi; no stored dataset, class or locality pattern moves; audit
  0 findings and no failure; generate 18 min on a Xeon 6975P-C (child wall 290-549 s per family).
  `v62` (run 48915279378 from d2b68b9d, batch T107-B7: T400, sweep) adds limiter_d's eight `set:limiter-pair3`,
  `-te`, `-ti`, `-dt`, `-bcwdt`, `-isflxvar1` (SENSITIVE) and `-diffgas`, `-isupgon0` (EQSET), and the new EXCLUDED
  reasons of `bbb.islbce=other` and `bbb.islbci=other`; no stored dataset, class or locality pattern moves; audit 0
  findings; generate 18 min on an AMD EPYC 9V45 (child wall 2850 s over 2308 evaluations).
  `v63` (run 49042848559 from fad9d898, batch T107-B10: T413, sweep) moves limiter_d's default and its variants (the
  closed core rows, `iy <= iysptrx`: guard cells 0 and 17, `up` at cell 16, `te`, `ti`, `phi` in cells 1 and 16); adds
  `bbb.islbcn=2` and `set:limiter-islbcn2-dt`, removes `bbb.islbcn=3`, `set:limiter-islbcn3-dt` and `-bcwdt` (1036 ->
  1035 variables); `bbb.isnfmiy` and `bbb.issyvxpt0` go INERT -> SENSITIVE (the X-point options read `up(16,4)`, T489)
  and `bbb.b0`, `bbb.cfgpijr` and `bbb.cfqym` MARGINAL -> SENSITIVE (`phi`, inside the declared block); `--checkbounds`
  audit 1002 evaluated, 0 findings, 4 failed = the 4 INVALID; generate 23 min on an AMD EPYC 9V74 (child wall 4030 s
  over 2311 evaluations).
  `v64`-`v68` (from dbf27619, batch T107-B5: T108, T302, T303, T304, T386 (ii), T387, T398, T409, T410; mode sweep, each
  release a run of its own) re-sweep all 23 families. Every default moves within the declared blocks: `up[1]`, `up[2]`
  and the coupled `ti[1]` (T302, T303, T304), `tg[1]` in d_mols_tg and d_only_tg, and `te[1]`, `ti[1]` in sf165_imp6,
  slab_fixrb1 and slab_fixrb2 and `phi[1]` in sf165_imp6 (T409's core walk); `impact.py regen-check` over all 23:
  exit 0, unexpected 0, missed 0. `bbb.isrecyccimp` is added in every family (T398;
  SENSITIVE in imp7, d_c and large_dd2c, INERT elsewhere), `set:recypf-region` in dnull_imp2 (SENSITIVE, T386 (ii));
  `bbb.isoutwall` goes EXCLUDED -> INERT everywhere (T108), `bbb.isnwconi` and `bbb.isnwcono` SENSITIVE -> INVALID in
  imp7, large_dd2c, dnull_imp2 and the seven snowflake families (T410: value 4 refused in `ueinit`), d_c's
  `bbb.isch_sput=0` SENSITIVE -> INVALID (T108); no entry removed, no other class change. Every `--checkbounds` audit 0
  findings, its failures the INVALID set. `v64` (run 51094559531) imp7 (generate 138 min on an AMD EPYC 9V74, child
  wall 25429 s over 1407 evaluations); `v65` (run 51094768896) large_dd2c, dnull_imp2, dnbot_d, d_c, d_mols,
  d_mols_tg, d_only, d_only_tg, limiter_d, ortho, slab_fixlb1, slab_fixlb2, slab_fixrb1, slab_fixrb2 and slab_phi
  (generate 214 min on an AMD EPYC 9V74, child wall 11272 s large_dd2c, 10644 s dnull_imp2, 3994 s limiter_d, 3609 s
  dnbot_d, 514-1019 s the others; the twin dispatch 51094756813, whose `families` input held a line break, generated
  only the first line's 7 families and its publish was cancelled); `v66` (run 51384864349) sf105_imp6 (generate 88 min
  on a Xeon 6975P-C, child wall 15808 s over 1410 evaluations); `v67` (run 51382874195) sf15_imp6, sf15a_imp6,
  sf165_imp6, sf45_imp6 and sf75i_imp6 (generate 130 min on an AMD EPYC 9V45, child wall 2372-4344 s over 1406-1411
  evaluations); `v68` (run 51429628643) sf75_imp6 (generate 87 min on a Xeon 6975P-C, child wall 15641 s over 1412
  evaluations).
- **Rate files** `tests/yldot/data/` (T169): **synthetic, not actual data**. `tests/yldot/tools/make_rate_files.py`
  (`write`, `check`) writes all 17 from closed formulas in the layouts of UEDGE's readers, with the notice on line 1
  or 2 and on the last line; a file whose name the deck chooses ends in `.synthetic` (`b2frates` and `carbmc.dat` keep
  UEDGE's default names). Real rate tables are not
  publicly shareable: never add one, never fit a formula or a grid to one, never tune one to make a test pass
  (owner, 2026-11-23). `tests/yldot/test_rate_files.py`: the directory is byte for byte the tool's, every notice, no known
  real table tracked in the repository (by SHA-256, compressed files and archives unpacked), and each file read back through UEDGE.
  The same bytes on macOS arm64 and in the Linux image (probed, T169). The states are the old ones, so the five
  families that read a table are far from equilibrium; `converged` gates nothing, and the base-state ratio rule
  (>= 10) fails in slab_phi, large_dd2c and imp7 (accepted, owner, T169 D1). Since T17 the decks of the five small
  families and the two Tg families point `api.apidir` (and `aph.aphdir`) at `../../data` and read a coronal file,
  `mist_c.synthetic` (d_c: `mist_ne.synthetic`, with `com.nhdf = 2`, `b2frates` and `C_rates.synthetic`), and each
  `family.toml`'s `rate_files` lists the files the family reads, the `com.istabon` value list's included.
  `tests/yldot/test_rate_file_reads.py` (T220) checks that each list equals the union of the files its runs read,
  both ways (owner, 2026-11-28, D3), through `tests/yldot/tools/rate_file_reads.py`, which observes the reads by absence: each run
  executes in a sandbox `<tmp>/families/<f>/` (links to the family's files) beside a `<tmp>/data/` holding only some
  rate files, so the decks' `../../data` leads there (a POST hook fails a run whose `aphdir`, `apidir`,
  `coronalimpfname` or a set `data_directory` lead elsewhere), and a missing file is named on a `not found` / `Cannot find` line of the
  message or log tail (`findFile` prints it, `aph/aphread.m:213-251`; aphread's `xerrab` does not). The default's set
  is discovered from nothing, each variant's from the default's. PR tier: the default and the runnable (SENSITIVE,
  INERT, MARGINAL, EQSET) variants and sets that assign a reader switch (`READERS`), 1-8 s per family on macOS
  arm64; nightly: every runnable variant and set (owner, D2), in 16 items per family that each run every 16th run,
  one at a time, from the listed files and check only for unlisted reads (`check(..., part=(k, n))`; the PR tier
  keeps the other direction). One item per family running four threads made the other three xdist workers' children
  time out on a 4-core CI runner (PR #143's first CI run: `test_inert[imp7-bbb.isdtsfscal]` killed at 120 s). Five
  small families' defaults read no rate file, so their lists come from the value lists and sets; the owner
  families list `thin.dat` for their `com.istabon` variant (10 → 11; owner, D1). The CRUMPET files are not checked:
  `import uedge` points `aph.crmdir` at the copies installed with the package (`src/uedge/__init__.py:72-80`).
- **Runner** `tests/yldot/harness/process.py` (package `yldot.harness`): every evaluation in an isolated child
  (forkserver preloading `uedge`, or spawn; HOME/cwd in an empty directory; results
  `ok`/`error`/`crash`/`timeout`, `FamilyError` for a family defect). Timeouts: `family.toml` `timeout_s` per child,
  x `LOCALITY_TIMEOUT_FACTOR` (30) for locality over a column set, x `INTAKE_TIMEOUT_FACTOR` (5) for the intake,
  whose Jacobian took up to 114 s of 120 on CI (owner, 2026-11-12, AIUE-288 D1; `test_intake_timeout_scaled`), and
  for a variant child x `VARIANT_TIMEOUT_FACTORS` of the keys it assigns (`bbb.isdtsfscal` 4: its `sfsetnk` Jacobian
  took 115.5 s of 120 on CI AMD EPYC 7763, run 46163196484; owner, 2026-11-28, T224; `test_variant_timeout_scaled`),
  which scales an explicit `timeout=` too (`make_references.py` and `variant_tolerances.py` pass 5 x `timeout_s`).
  Margin rule (owner, T224 D2): every child at least 2x under its limit on the slowest CI runner the jobs accept
  (AMD EPYC 7763 so far, about 1.35x the Xeon 6975P-C) with the nightly load (4 workers on 4 vCPU); the nightly log
  prints each job's CPU, the PR tier's does not. The coverage build gets no scale of its own (D3).
  Importing the package pins `OMP_NUM_THREADS=1` for the process; an OpenMP run imports `uedge` first (`uedge-gotchas.md` → Test tooling, AIUE-147).
- **Protocol** `tests/yldot/harness/state.py`: PRD §6, the `steady` and `timestep` configurations returning `yldot` and
  `yldot_J`, and the `intake` configuration (`issfon=1` at `reference_state.h5`, no variant) returning `yldot` and
  `sfscal`; every configuration also returns `idx*`, `igyl`, the `is<eq>onxy` masks and the grid indices.
- **Comparator** `tests/yldot/harness/compare.py`: maps every row to (equation, species, ix, iy, region) from those
  arrays only, checked as a bijection (`IndexTruthError`). Regions follow one of nine rules, chosen by the
  `[regions]` source keys and checked against the live grid: single null (ixpt1, ixpt2, iysptrx), slab half mesh
  (nxcore, nxleg, nycore), double null (`nxpt = 2`, upper X-point primary: ixlb, ixrb, ixpt1, ixpt2, iysptrx1,
  iysptrx2 per mesh half; guard also at the cut, ix = ixrb(1)+1 and ixlb(2); regions pf_upper, pf_lower,
  sol_between and four legs; owner, 2026-10-21, AIUE-91), or snowflake105 (the double-null keys plus `rule =
  "snowflake105"`, which that rule refuses since iysptrx2(1) > iysptrx1(1): six poloidal segments from the cut map of
  `bbb/odesetup.m:2569-2603`, regions core, pf_a, pf_b, between and sol; owner, 2026-11-28, T21), or snowflake75
  (the same keys with `rule = "snowflake75"`: the same segments and regions in the mirrored order, the core between
  ixpt1(1) and ixpt2(1) and the one-cell segment in pf_a; owner, 2026-11-30, T237; `compare.py` `SNOWFLAKE`), or
  snowflake45 (snowflake75's segments with the outer separatrix in half 2, where pf_b reaches it), snowflake15 and
  snowflake165 (a core segment per half, `ix_core1`/`ix_core2`; pf_b, resp. pf_a, reaches the outer separatrix;
  owner, 2026-11-30, T300 D3). Every snowflake rule needs ixlb(1) = 0, ixrb(2) = nx and ixlb(2) = ixrb(1) + 2, the
  two guard columns between the halves (T300 D8). A
  `rule` its source does not take is refused, a misspelt one included (`checked_rule`, `KNOWN_RULES`), and a
  snowflake rule needs the live grid's `com.geometry` to be that rule (T21 handover; T237), or up/down-symmetric half (`geometry = dnbot`: ixpt1,
  ixpt2, iysptrx, nxc; the single-null regions with the core split at the midplane cut, whose columns nxc and nxc+1
  are guard; nxc = nxleg(1,1) + nxcore(1,1) from the grid, `compare.midplane_nxc`, which assumes nxxpt = nxomit = 0;
  owner, 2026-11-28, T14). The species in a label is Fortran's 1-based `ifld`/`igsp`.
  Then the PRD §7.4 per-entry tolerance (σ = 0 floors,
  `ToleranceEscalation`), the full-vector comparator and the first differing diagnostic in `pandf` order. Each
  failing-row line of its report names the label, ref, new, diff, tol, ratio = |diff|/tol and rel = diff/|ref|
  (`rel n/a` at ref = 0; PRD F11, owner, 2026-11-20, T26 D1; `test_compare_unit.py`). A
  `Store.check` report finds that diagnostic array-scaled: max|a-b| over the array's max |value| above
  `DIAG_SCALED_RTOL = 1e-8`. The entry-relative measure always fires on round-off between macOS runs and the
  Linux-built references; the scaled one stays below 3.5e-10 unmutated (owner, 2026-10-22, AIUE-89). Only residual
  entries that reach yldot count (owner, 2026-11-11, AIUE-176): with diagnostics on (and no locality), the child
  repeats step 8b's `pandf` with `isrscalf = 0` and marks a `res*` entry live where its yldot row equals `calc_rhs`'s
  copy bit for bit (`state.live_residuals`, `r.data["live"]`), and `Store.diagnostic_pair` zeroes the others on both
  sides (`compare.mask_dead`). Unmasked, dnull_imp2 on macOS `-O3` used to name `resmo` at its plate face (Fortran
  (36,34,2), algebraic, 1.9e-6 by FMA through `fmixy(37)`, which divided by `dxnog(36)+dxnog(37)`) and stored NaN
  in `resei`/`reseg` at the cut guard ix = 37 from its round-off `dxnog`. AIUE-253 made that face orthogonal in
  `nphygeo`; against `yldot-data-v21` it names none unmasked in either configuration (largest 2.9e-10, `resco`;
  AIUE-254 probe, 2026-11-12). Masked, all 8 families x 2 configurations name none (largest 3.0e-10).
  For a sketch store `Store.diagnostic_pair` also cuts the new run's diagnostics to the stored `res*` names.
- **Variants** (PRD §7.2): `tests/yldot/harness/inputs.py` is the input inventory, read with Forthon's own `.v` parser
  (968 `+input`/`+maybeinput` variables; a line grep overcounts); `tests/yldot/harness/variants.py` holds the value
  rules, `plan()` and `apply()` (in the child: `d` read live, the applied value recorded exactly and replayable
  through `Runner.evaluate(..., variant=, replay=)`); `tests/yldot/overrides.toml` holds the additions, exclusions,
  explicit values, bounds, phase and configuration, each with a reason. Switches that pick the geometry, the topology
  or the species model (`isudsym`, `islimon`, `isfixlb`, `isnonog`, `mhdgeo`, `gengrid`, `ishymol`, and `isfixrb`
  since AIUE-99) are EXCLUDED as family-level and are covered only by families of their own (owner, 2026-10-23,
  AIUE-159); one exception, `com.isnonog = 1` in the half slabs slab_fixlb2 and slab_fixrb2, whose half-space
  resets of the non-orthogonal stencil only it reaches (`rest_exclude` keeps the other families' entry; owner,
  2026-11-30, T236), and in slab_fixlb1 (`iysptrx = 0`), whose X-point reset in `nonorthg` only it
  reaches (owner, 2026-12-08, T389; slab_fixrb1 is left out until T323, its `com.isnonog=1` failing `--noopt` at 5.03 x tol: owner, 2026-12-10). `isch_sput` (owner families) and `ipsputt_s` are EXCLUDED
  for their build-dependent results (bug AIUE-195; owner, 2026-10-24, AIUE-99); `ueinit` refuses their out-of-range
  values since T108, which also fixed `outwallflux`'s crash, so `isoutwall` takes the default rule again. `bbb.ziin` (the ion
  charge, integers only: `chkziin` in `allocate` and `ueinit` refuses any other) takes the `charge` rule, d+1 on the
  hydrogenic ion slots (`ziin > 0` among the first `com.nhsp`, read live), atoms and impurity charge states
  unchanged (owner, 2026-10-23, AIUE-161).
  `overrides.toml` also takes `families` (a `values` list runs only in those families; the others keep the key's
  default-rule id) and `rest_exclude` (with `families`: EXCLUDED, with this reason, in the other families); the
  boundary-condition selectors list every coded value in the five small families (owner, 2026-11-12, AIUE-257 D2),
  `others` EXCLUDED with a reason that follows the code (no equation written, same as a coded value, or `xerrab`).
  `com.istabon` lists 0-17 there too, each value reading its synthetic files (T17; the Tg families keep the default
  rule).
  `bbb.ineudif` lists 0, 1 and 3 there as well (T20: the values the retired suite ran), and in slab_fixrb2 (T301,
  T107 decision #21: the closed cut's `uug = 0` line sits in each of the four neutral-diffusion routines); the other
  families keep `bbb.ineudif`, d+1 = 3.
  **Sets** (AIUE-257 D1): `tests/yldot/combinations.toml`, tables `["set:<name>"]`, each assigning several keys at once
  (`variants.load_sets`, fields `assign`, `phase`, `config`, `families`, `base`, `reason`, `issues`). An `assign`
  value is a scalar (elementwise) or a table with one of `value`, `scale` (d·x, reals), `cycle` (a list cycled along
  the 0:nx+1 axis) or `noise` (`[centre, amplitude, seed]`, real arrays: each element of d[at] takes
  centre + amplitude·(2u − 1), u from `variants.unit_noise`, the 53 high bits of numpy's `PCG64` raw stream, not a
  `Generator` method; numbers pinned in `test_inputs.py::test_set_value_noise`; T17), and optional `at` (a numpy index
  prefix, e.g. a species slot or the row of `ly*ix(2,0:nx+1)`).
  Default families: the five small ones; `phase` POST if any key is dynamic. A per-cell wall array (`istepfcix`, …)
  needs its `setwallbcarrays` switch (`ispfbcvsix`/`iswobcvsix`) = 1 in the same set, or `allocate` overwrites it;
  `issues` names AIUE-259 keys. A set with `base = "set:<other>"` must assign every key of its base, and is
  classified against the base set's result instead of the default (`make_references`: evaluated after its base; a base
  that is not SENSITIVE, INERT or MARGINAL makes it EXCLUDED, "base set X is C"). A set's manifest entry carries
  `keys`, `base` and dict `d`/`applied` (one encoded value per key); sets take no locality pattern. The catalogue: 139
  sets of AIUE-257, T23 and T17, 63 of them based (98-123 per small family; seven in large_dd2c for the `isnewpot = 1`
  potential branches, nightly; `load_sets`, T23), plus 56 gas-temperature sets that run in `d_mols_tg` (49 of them in `d_only_tg`) only (T22:
  the Tg selectors 0-6, `lytg`, `cgengmw`, `cfdiss`, `recyce`, `recycwe`, `cfalbedo`, the per-cell Tg arrays, the drift
  heating). The Tg value lists in `overrides.toml` also run in these two, elementwise; `bbb.istglb=4` for the
  molecules (no `isupgon`) is refused by `ueinit` there since T122 (it left their rows unwritten, AIUE-273), and
  `tests/yldot/test_bc_selectors.py` tests every `chkbcsel` refusal, its whole message (T122, T418). Six `set:eqoff-*` sets (T24, 21 set and family pairs, small
  families) turn te, ti, phi or ng[2] off in part of the grid through `is*offxy`; none turns ni or up off in single
  cells, where the code reads array index 0 (T195; owner, 2026-11-24). T20 adds two sets in the five small families
  for branches only the retired suite took: `set:pfpuff-narrow` (based on `set:pfpuff`, `wgasi(1)` = 0.2 m: the
  cosine puff cut off inside the PF wall) and `set:ifixsrc` (`bbb.ifixsrc = 1`, not `+input`: the fixed Gaussian
  source). `test_inputs.py` checks that every option of a
  per-cell PF cycle lies on an interior PF cell of d_only, ortho, d_mols and d_c.
- **Store** (PRD §7.3): `tests/yldot/harness/store.py` writes and reads one HDF5 reference file per family
  (`create`, `open_store`): `FullVectorStore` (full default, variants as the rows that differ bitwise) or
  `SketchStore` (full default, per (equation, species, region) block k = 8 projections of the weighted vector x·w
  onto Rademacher signs from `PCG64.random_raw`, summed with `math.fsum`; `sketch_compare` with c = 6.5 and the
  bound c·sqrt(Σ(tol·w)²), AIUE-174), both with the sparse Jacobian-flag
  difference; files written with `track_times=False` so the bytes are reproducible, in the HDF5 1.10 format
  (`LIBVER`, superblock version 3: smaller group headers keep the variant groups within the caps; owner,
  2026-10-22, AIUE-94); `Writer.copy_variant` copies a stored variant verbatim. `tests/yldot/harness/manifest.py`
  is the schema of `references/<f>.manifest.json`, the only record of the external files' SHA-256s (owner,
  2026-10-21); `dumps` writes it indented and sorted, each encoded value's `data` list on one line (owner,
  2026-10-22, AIUE-94), as `runs` (`[[value, count], ...]`) when they are fewer, and `loads` expands them, so read
  manifest text with `load`/`loads`, never `json.loads` (owner, 2026-10-25, AIUE-190: `tests/yldot` 29.19 → 14.56 MB
  in git); `loads` refuses runs that expand to more than `MAX_RUN_VALUES` (10^7) values per manifest, all its runs
  forms together (T26; the largest real manifest, imp7, holds 1,198,106). `open_store` checks the file SHA-256, the dataset set, the blocks and that the manifest's
  `guarded`, `unguarded` and variant SHA-256s and its variant set follow from the datasets; every read recomputes
  the dataset's SHA-256 (`StoreIntegrityError`). A family with `[locality]` also stores
  `/steady/locality/{delta, column, row, mismatch, dfull}` (the entries with score > 1), guarded as `locality/steady`
  and derived from the datasets like the defaults (AIUE-100), plus `/steady/locality/columns` only for a column set,
  and its variants' patterns packed in `/<config>/locality_variants/{ids, offsets, column, row, mismatch, dfull,
  dropped_offsets, dropped_column, dropped_row}` as differences from the default pattern (`locality.diff`/`apply`),
  guarded as `locality_variants/<config>`, each slice's SHA-256 in the manifest's `locality_variants` and checked at
  open (`Store.locality_variant`, `locality_pattern`; one HDF5 group per variant would break the 8x4 caps; AIUE-101). A sketch store also stores, per configuration, its
  weights `/<config>/default/sketch_weight` (w_i = 1/tol_i of the default at generation; required in every sketch
  store, `open_store` and `Writer.finish` refuse one without and a full store with any; owner, 2026-10-23, AIUE-174),
  guarded as `<config>/sketch_weight`, and
  `/<config>/default/sketch_threshold/{block, cell_ix, cell_iy, cell_m, cell_block}` (`store.sketch_thresholds` of
  the default's tol_i and the weights: per block δ_b = c·sqrt(Σ(tol·w)²), so the smallest detectable single-entry
  change is δ_b/w_i; per cell the smallest multiple of its tolerances; PRD §7.11 d), guarded as
  `<config>/sketch_threshold` (AIUE-92). With the weights every entry is seen at R_i = δ_b/(tol_i·w_i) = c·sqrt(N)
  of its own tolerances while tol is the generation tol (unweighted, the owner families' guard rows needed up to
  1e13), within the owner's R_max = 2·c·sqrt(N_block) (AIUE-92 D3). `make_references.py --only` keeps the stored
  weights, so the copied variant sketches stay valid.
  A variant with another equation set (class EQSET, T24) has other rows than the default: its
  manifest entry also has `layout` (`neq`, `rows` per equation and species, `sha256` of its rows' meaning,
  `compare.layout_sha`, and `moved`, the default's blocks that differ), and `Writer.write_eqset` stores it in
  `/<config>/eqset/<id>/`: the rows it shares with the default (`compare.mapping`, by equation, species and cell) in the
  default's order, sparse in a full store, the default's blocks cut to them in a sketch store with the default's
  weights, and its added rows dense in both. `Store.check_eqset` refuses another layout and compares under
  `make_references.eqset_tolerance` (shared rows as a SENSITIVE variant's, added rows rtol times the larger of the row
  and its block's maximum; owner, 2026-11-24). `compare.check_order` (rows against `bbb/convert.m:31-152`'s loops over
  the masks) and `check_masks` (masks against `setonxy`) are its index truth. The guard judges it by its entry, removal
  like a SENSITIVE one's.
- **Locality** (PRD §7.5; AIUE-100) `tests/yldot/harness/locality.py`: `jac_calc`'s protocol (`bbb/oderhs.m:1095-1226`)
  in the child after step 8b (`Runner.evaluate(family, locality=delta)`; the PR tier: steady, no variant): flag +1, `f00` (must
  equal `yldot_J` bitwise), then per column reset to `f00`, perturb by `delta·(|y|+dylconst/suscal)`, local `pandf`,
  full evaluation, restore, local again, full again (must equal `f00`: no stale column). Score per entry
  `|Δ_full−Δ_local| / (tol_r + rtol_eq·|Δ_full|)`; the pattern P is the stored entries above `M_loc`, (1, M_loc] is the
  unasserted band (owner, 2026-10-22, D3). `family.toml` `[locality]`: `delta_loc = 1e-6`, `m_loc = 100` (the only
  grid δ with no stored entry within 3× of M_loc), the calibration record and the causes. The isnonog = 1 families
  (d_only, d_mols, d_c) have a by-design default pattern, all in the band at 1e-6: the neutral-conductivity
  4-point average in `feixy` (`bbb/pandf_plasma_energy.m:471-472,489-490`) reaches ix−1, one cell beyond `xrinc`
  (owner, D2); ortho and slab_phi are bit-identical on every column. Every column of the five takes about 12 s.
  Nightly tier (PRD §7.5 "Columns and tiers"; AIUE-101): `Runner.evaluate(..., locality=δ, columns=...)` also runs
  with a variant and in the timestep configuration. `[locality]` adds `columns` (`"all"`, or `"special"` with
  `sample` and `seed`: `special_columns`, the owner's rule for any `nxpt` from the live grid, plates
  `ixlb/ixrb(jx)` and +1, radial rows 0, 1, ny, ny+1, separatrix rows `s, s+1` of every `iysptrx1/2(jx)`, cuts
  `ixptK(jx)`, +1 for iy ≤ `iysptrxK(jx)`, for `geometry = dnbot` the midplane cut ix nxc−1..nxc+2 on every row
  (owner, 2026-11-28, T14), plus `sample` interior columns by `PCG64(seed).random_raw`; variants use the special
  cells only), `variants` (`"all"` SENSITIVE/INERT/MARGINAL, `"listed"` `bbb.meth*` and
  `WINDOW_INPUTS`, `"meth"`), optional `excluded` (owner exclusions with their cause: `bbb.isupgon` in the 8x4
  families, `pandf` not repeatable after it, AIUE-208) and `near_margin` (the owner's acceptance of default entries
  within 3× of M_loc). The owner families run δ = 1e-6 on the special cells plus 300 seeded columns (8236 / 8252 /
  9036; dnbot_d 4956): D3 qualified no δ, their near-margin entries are the nonog signature (owner, 2026-10-25; dnbot_d
  2026-11-29, T14); the 3× rule
  calibrates δ on the default pattern only, variant patterns are stored and asserted as they are.
- **Mutations** (PRD §7.8, decision 25) `tests/yldot/mutations/*.patch`: 40 patches. PRD §7.8's 27 (AIUE-89,
  AIUE-90): a sign flip, a factor 2 and a dropped term per equation, the X-point off-by-one, a wrong `cf*` multiplier,
  two range and two flag-gating mutations; `composition()` requires exactly those. Plus 13 `Kind: boundary`
  mutations of `bbb/pandf_boundary.m`, `setwallbcarrays` (owner, 2026-11-13, AIUE-257) and `calc_fqp2` (the two
  `closed_face_*` ones, limiter_d only, T413), checked by yldot and
  outside that composition, among them the fault `wrong selector` (a selector or its per-cell array read in place of
  another, AIUE-269's class); four of them run through stored small-family sets or variants. A `Key: value` header (`Mutation`, `Kind`, `Equation`, `Fault`, `Check`, `Configs`,
  `Blocks` per family, optional `Cells`, `Intermediate`, `Families` with the inner-loop family first, optional
  `Pending`, optional `Variant`, `Source`, `Description`; a line starting with a space continues the previous key's value, e.g. one
  `Blocks` line per family as `<family>: primary <blocks>; coupled <blocks>`; the keys are documented in
  `run_mutations.py`), a blank line, then a single-line `git diff`; `git apply` skips the header. Applied only in a
  scratch worktree, never to a source on a branch. None is `Pending` since AIUE-96: `ishosor_flag_gating` (the
  `ishosor` integration, which no default runs) names `Variant: bbb.ishosor` and is checked through d_only's stored
  `bbb.ishosor` variant, its primary blocks those of the variant's stored flag difference (owner, 2026-10-23,
  AIUE-96 D7); a `Variant` mutation checked by yldot needs its primary blocks among the variant's stored `block_l2`
  (`STORED_BLOCKS`, AIUE-257); the gas-energy ones fire in large_dd2c's `tg[2]` since AIUE-92, which added
  the owner families to the headers (predicted before the run; appended in ascending `neq`, dnull_imp2, large_dd2c,
  imp7), and in the small Tg families since T13, their inner loop (d_only_tg `tg[1]`, d_mols_tg `tg[1]` and `tg[2]`;
  the dissociation sink only in d_mols_tg, `ishymol = 1`). `run_mutations.py` runs every mutation on every family
  with references, and a family not in `Families` is a negative control, so a new family is added to the header of
  every mutation whose code is active in it (T13: d_only_tg or d_mols_tg or both in 32 of 38, placed after the small
  families; quiet controls where the code is inactive or the `Variant` is not stored there, owner 2026-11-27; and
  d_mols_tg in `range_window_coupling`, whose locality it does not catch, an owner question in T13's record; T16:
  slab_fixlb2 and slab_fixlb1 in 19 of 38 with slab_phi's blocks, Cells (18,1) in the quiet-cell mutation, a sigma-0
  cell of theirs too, and slab_fixlb1 alone in `range_window_coupling`; controls: the left-plate sites, which
  `isfixlb != 0` skips, and the set or variant mutations, whose set or value they do not store; T15: `limiter_d` in
  24 of 38 with d_only's blocks, its own `Cells` in `xpoint_neighbour_off_by_one`, where `ixm1(1,iy) = nx` in the
  annulus's periodic core, and the owner's `Intermediate` exception `limiter_d: none` in `potential_radial_dropped`,
  the dropped term 1.6e-9 of `resphi`'s maximum at the limiter columns; T236: slab_fixrb2 and
  slab_fixrb1 after their twins with the twins' blocks in those 18 of the 19 (Cells (18,1), sigma 0 in slab_fixrb2,
  7.3e-12 in slab_fixrb1), in `range_window_coupling` both (4.89 and 3.51 times m_loc; kept by the owner, T305), and in the left-plate
  `plate_atom_recycling_dropped` and `plate_te_sheath_factor2`, their plate being at ix = 0; the right-plate
  `plate_bohm_sign` keeps them as controls; discovery run at da2b8d71, confirmed at ee880de1; T310: the owner
  families dnbot_d in 21 of 38 with dnull_imp2's blocks (controls: no ng or phi block, isnicore, wall selectors),
  sf105_imp6 and sf75_imp6 in 27 with imp7's, the INGRID snowflakes sf15a_imp6, sf45_imp6, sf15_imp6, sf165_imp6 and
  sf75i_imp6 in 26, all but `range_window_coupling`, whose locality they do not catch; Cells (18,1) in all eight and
  measured X-point cells (ixpt+1 per mesh half); dnbot_d's `range_window_coupling` margin 7.43 times m_loc, listed
  (owner, 2026-12-01); placed in ascending `neq` among the owner families; discovery run on the drafted headers
  (7dc61891), confirmed on the fitted ones (2ffd0521)). The
  two range mutations
  (AIUE-100) are `initialize_ranges`' `i5` bound (`bbb/pandf.m:73`) and the point-wise `vsoree` copy
  (`bbb/pandf_plasma_energy.m:661`, a weak `te` self-coupling; owner, D1, after the `j5p` site proved window padding).
  Drafting a mutation, list for each family in `Families` at least one interior cell (not a guard cell that another
  boundary writes) where the mutated expression changes value, under the defaults or, for a `Variant` mutation, the
  variant's stored `applied` values; do it before the run, so a header mismatch is not first seen as a miss
  (AIUE-257: `pfwall_te_scalar_dispatch` put option 0 only on the plate guard corners of the 10-cell grids and
  missed in d_only; T47).
- **Tools** `tests/yldot/tools/`: `make_base_state.py` (`check`, which also reports `fixed_point`; `check
  --fixed-point-only`, an `issfon = 0` finite check of yldot and the round trip only, which `test_states.py` runs (T12);
  `make`, which re-saves both states after one `exmain`, refuses one that is not a fixed point, and takes
  `--accept-ratio BLOCK` for a block the owner lets miss the ratio rule, refused when the block is unknown or meets the
  rule (T22); it writes every zero of a saved state as +0.0, since exmain's `ylodt = 0*yl + yloext`
  (`bbb/odesolve.m:152`) turns a -0.0 into +0.0 and fails `test_smoke.py`'s bitwise `ylodt == y_c` check (T16; the
  fixed-point checks compare values, so the states stay fixed points)); `make_half_slab_state.py` (`map`, `relax`, `fmax`: the half-slab families' source states, Families
  above; `relax` keeps the last time step whose ni, te and ti stay within [0.5x min, 2x max] of the start; T16);
  `make_limiter_family.py` (`grid`: regenerates `limiter_d`'s annulus `gridue` with the deck's
  `gengrid` line set to 1, in a temporary directory, `--check` compares; `start`: the `restart = 0` source state; T15);
  `make_mirror_family.py` (`grid`, `--check`: a T16 family's generated mesh mirrored in ix and shifted by R0 into the
  mirrored family's `gridue.hdf5`, compared by dataset values, `grid_sha256` its digest; `state`: T16's reference
  state mirrored, up faces ix -> nx-ix with the sign flipped; T236) and `mirror_check.py` (a slab_fixrb family against
  its T16 twin run on the unmirrored mesh, drifts off by default, rows paired by the mirror maps, `--measure
  tolerance` judges by the suite's row tolerance, `--set` for bisecting; a tool, not a test: its expected result
  holds owner-filed asymmetries; T236);
  `intake_check.py` (per-row
  scaled residuals at `reference_state.h5`, tables for the owner; its one flag, exit 3, is `fmax_problem`, the rule
  `test_intake.py` applies; T25); `measure_history.py` (`run`:
  W and P from exmain/pandf repeats in fresh processes, the -1 → +1 → -1 flag sequence, steady +1 vs -1 with the
  `ishosor = 0` counterfactual, a reuse sequence in one process, child costs and the sweep estimate, as a TOML
  fragment; `check`: family.toml's W, P against W+1, P+1 and the flag rules; exit 4 = defect, 3 = owner);
  `fetch_data.py` (plain HTTPS download of a manifest's `yldot-data-v<N>` assets, the release being public, with
  `gh release download` as the fallback, into the gitignored `.data/<tag>/`,
  refusing any SHA-256 mismatch, then a relative symlink at each manifest path; `--check` verifies only);
  `shards.py` (the CI shards, standard library only: no arguments prints them as JSON, `common` then the families,
  for `build-test-wheel.yml`'s matrix; `shard_of` is the rule `--yldot-shard` applies; `--check NAME…`; AIUE-103);
  `rate_file_reads.py` (`check [FAMILY…] [--scope default|readers|all] [--jobs N]`: each family's rate-file reads
  against its `rate_files` list, Rate files above; exit 1 on a difference or a run that fails naming no rate file; T220);
  `release_data.py` (the release command: checks the files, the tag number (no remote git tag either) and the
  target, prints `gh release create`; publishes only with `--publish`, which the owner runs or approves; it takes
  only N = highest published + 1, so a hand publish (no `--renumber`) reserves its N in its ticket's record once the
  owner agrees; a publish through `regenerate-references.yml` (`--renumber`, below) reserves none and records the N
  it got; planning reads the in-flight tickets' pages for both, `plan-feature` Phase 2 step 6 (AIUE-207). Every
  publish first creates the tag
  through the git refs API (an existing tag fails the call) and then runs `gh release create --verify-tag`; a tag whose
  release then fails has used up its N. `--generated`: the manifests naming the tag come from a generation of
  `--target` and are not committed (`tests/yldot` outside `references/` must be `--target`'s, and each manifest's
  provenance commit `--target`); `--renumber` (with it) takes the highest release or remote tag + 1, rewriting the
  manifests' `release` (a dry run only reports the N), and moves on after a collision, at most `ATTEMPTS` = 3;
  `--note`; `--gate` checks only `--target` (in `origin/v9-develop`'s history or the head of an open PR into it,
  `tests/yldot/tools/release_data.py:155`, so a dispatch from a ticket branch needs its draft PR open first; T17,
  T219); a successful run ends with `tag=<tag>`. `regenerate-references.yml` runs it, below, AIUE-98);
  `measure_roundoff.py` (`collect`, run with each build's own python or in the Linux image: per family and
  configuration two fresh processes, pickled `yldot`/`yldot_J` and index arrays with the build record; `--omp N` adds
  the `ffun` RHS with the `ppp` OpenMP flags set in the `post` hook; `analyze`: the pairs `same_build:<label>`,
  `o0_vs_o3`, `mac_vs_linux` (serial, they feed σ and rtol), `debug_vs_o3` and the OpenMP rows (report only), the
  floor report, the AIUE-81 re-check; `--write` writes the files below; exit 4 = a nonzero same-build spread, 3 = owner);
  `make_references.py` (`generate --from-commit SHA`: builds SHA `--serial` and writes each family's steady and
  `timestep` defaults, Jacobian-flag difference, diagnostics and σ_i with the manifest's provenance, and for a family
  with `[locality]` the steady locality pattern (AIUE-100) over its column set and, after the sweep, every
  `variant_scope` variant's pattern replayed and scored with the tolerance its test uses (`locality_tolerance`;
  stale columns, failed runs and default entries within 3× of M_loc without `near_margin` are findings, the
  near-margin counts go to `<family>.locality.json`; AIUE-101); `--locality-only` copies every entry of the
  installed reference and computes only the locality data, every guarded SHA-256 kept (exit 3 otherwise; a macOS
  build cannot reproduce Linux defaults, so preview it in the Linux image); `_child --jobs N` runs one process per
  family, largest first (default the CPU count), and with one family N of its evaluations at once on threads of
  one process, taken back and written in plan order (`Ahead`; a SENSITIVE variant's two runs in one task, from the
  one forkserver), so the files are byte for byte those of `--jobs 1` (T19; `test_parallel_*` in
  `test_make_references_unit.py`); `--platform
  linux` (default) in the pinned image through `linux/generate.sh`, the only release-grade path, run by
  `regenerate-references.yml` on native amd64 (owner, 2026-10-25, AIUE-98; locally a preview), `--platform host` a
  temporary worktree and venv, built with `PWD` set to it (for commits before AIUE-163), a preview with `release:
  null` (owner, 2026-10-22, AIUE-88); default families: the small ones
  (with `sigma.h5`, not owner families); an owner family only when named (swept like the others since AIUE-99, or
  `--defaults-only`), its `families/<f>/` assets checked against its manifest and carried into the new one with its
  `sigma.h5` (AIUE-92); `CAPS_MB` 13 MB for each owner family (owner, 2026-10-24, AIUE-99; 14 for large_dd2c and imp7:
  owner, 2026-11-24, T24), 2/3/7/2/9 MB for
  d_only/d_mols/d_c/ortho/slab_phi (d_mols 2 → 3: owner, 2026-11-12, AIUE-257);
  a sketch store also gets the sketch thresholds; refuses a `tests/yldot` that differs from SHA (references/
  excepted; also an ignored file in the families' directories or `data/` other than those owner assets), a
  `sigma.h5` that differs from `tolerances.toml`, a family whose manifest names another family's release assets and
  a preview `--write` over a released manifest; `--write` installs the files and manifests and opens each with
  `open_store`; an installed host preview, a manifest with `release` null, fails `test_manifests_with_data` by design
  at `tests/yldot/test_make_references_unit.py:417`, so `validate` step 3 runs the PR tier on the committed
  manifests, with the preview's manifest and `.h5` moved aside, and the family's shard against the preview
  separately, T237). It also sweeps every variant of `variants.plan()` in a fresh child each and
  classifies it (PRD §7.2, `M_CLS = 100` × the default's `tol_i`, for `yldot` and `yldot_J`): SENSITIVE (evaluated
  twice, stored only if both agree bit for bit, else INVALID "nondeterministic"), INERT (bitwise equal), MARGINAL,
  INVALID (error, crash, timeout, `neq` = 0 (T196), non-finite; owner,
  2026-10-22, AIUE-94), EQSET (T24; finite with another `neq` or another equation layout at the same `neq`: evaluated
  twice too, index arrays included, its index truth a finding if broken (`eqset_map`), stored over its own rows with
  its `layout`, whose `moved` names the default's blocks that differ by more than `MOVED` = 0.01 × `tol_i`), EXCLUDED (as planned, or the application changes nothing
  in the family: value equals d, no valid index, unallocated; owner, 2026-10-22, AIUE-94). Results that fit no class
  and a file over its PRD §7.3 cap (`CAPS_MB`) are findings: exit 3, nothing written. `--defaults-only` (the AIUE-88
  run), `--only VAR…` (the rest copied verbatim from the installed reference, whose defaults must be reproduced bit
  for bit; in a sketch store its stored weights are kept and the thresholds recomputed from them, so `--only` does
  not notice a changed `tolerances.toml` rule, only the guard's changed `sketch_threshold` keys do (a full sweep
  takes new weights w = 1/tol of the new default instead, so there a moved default or a tolerance change moves
  `sketch_weight` and, with the same N and blocks, leaves the thresholds c·sqrt(N) as they are, `tests/yldot/harness/store.py:286`; T22, T203): regenerate in
  full after one, AIUE-99 review; it takes every following word (`nargs="+"`,
  `tests/yldot/tools/make_references.py:1577`), so name the families first: `generate … d_only ortho --only
  bbb.isfixrb`, AIUE-198; the copied entries keep their `reason` text, so an `--only` release's provenance commit is
  where only the regenerated entries were computed, AIUE-98, AIUE-206)
  and `--full` (dense vectors for localization). `--prune` and `--rename OLD=NEW…` (AIUE-95; owner, 2026-10-28, D1;
  `--rename` takes every following word too) run the `--only` path: prune drops the manifest entries no longer in the
  inventory (SENSITIVE and EQSET ones too, then the guard needs `Default results: changed`), rename classifies each NEW again
  and drops OLD; every kept entry is copied with its stored data and its locality pattern
  (`Writer.copy_locality_variant`, never re-run), every other guarded SHA-256 must come out the same (exit 3), and
  NEW must reproduce OLD, the applied value first (exit 1 "applied value differs", then the guard's
  `rename_differences`); plain `--only` with stale entries names them. Replacing a key's ids (an override's `values`
  list: `X` becomes `X=0`, `X=other`) needs a full regeneration of the family: `--prune` refuses while a new id is
  missing, `--only` while the old one remains (T16). Previewing a new or changed key on a family whose stored
  defaults are Linux values also needs a full host preview, since `--only` needs the stored defaults reproduced
  (T236). The `--checkbounds` audit (PRD §4; AIUE-95,
  owner D2, D3): a sweep, `--only` and `--rename` first build SHA `--serial --checkbounds` (`-fbounds-check
  -fcheck=all`, `AUDIT_FLAGS`) and evaluate every variant they classify and both defaults there once (`_child
  --audit-only`, `--jobs` shards per family, merged into `<f>.audit.json`); a variant whose audit run ends in a
  Fortran runtime error is INVALID with the reason `bounds-check: <dir/file.F:line>: <message> (serial build: <class or
  serial reason>)` (the generated `.F`'s line; `runtime_error`; the serial build's own outcome appended by
  `audit_invalid_reason`, owner D5), nothing stored; an audit run that fails otherwise while the serial build classifies
  the variant other than INVALID, a runtime error on a no-op variant and a default that fails there are findings
  (exit 3). A bounds abort reaches the harness as status `crash`, exit code 2, the message only in the log tail
  (probed, AIUE-95). `--no-audit` is for previews (refused with `--release`); `--defaults-only`, `--locality-only`
  and `--prune` never audit. On the five small families the macOS audit at c8431d5 took 70-91 s per family and
  found seven bounds errors (AIUE-95, archived Confluence ticket page). Per family it prints the summary line (PRD §5 story 3, with
  marginal) and the cost, and writes the tolerance-inheritance sample `samples/<f>.npz`. An INVALID reason holds the
  exception's text; Fortran stops outside `grd/` and `flx/` pass their message to `xerrab` (AIUE-239, owner D1). For
  a bare `RuntimeError` (an `xerrab("")`) it holds the tail of the child's log, which is line-buffered and so in time
  order (`tests/yldot/harness/state.py` `run`): whole lines from the end up to the 300-character cap, NULs stripped,
  ending at the stop (`make_references.logged_error`; AIUE-239, owner D2′). The second SENSITIVE run is forked from the same forkserver: it shows run-to-run
  nondeterminism only, not build or memory-layout dependence. Two Linux runs from one
  commit gave the same SHA-256s on one host (x86 emulation on Apple silicon), and so did two native amd64 runs
  (`regenerate-references.yml` on `ubuntu-24.04`, runs 40220476594 and 40234117547, full sweep at `bfca6180`). Native
  and emulated runs of one commit and image differ in three variant vectors, `d_only:bbb.ineudif`, `d_c:bbb.ineudif`
  and `d_c:bbb.rtg2ti`, with everything else bit-identical and every class the same; those native runs are presumed
  to have landed on AMD runners (their CPU was not logged), with the cause below; neither the AMD attribution nor the
  shared cause is probed. References up to `yldot-data-v9` were made emulated. Native CI is the reference platform (owner,
  2026-10-25, AIUE-98): references come only from the workflow, local runs are previews. The `ubuntu-24.04` pool
  mixes CPUs, and results follow the CPU, not the run (AIUE-101): the full sweep at `333af1e` (run 40273278698)
  reproduced every v9 dataset of all eight families, those three entries included. dnull_imp2's defaults reproduce
  v9 on an Intel Xeon 8573C but differ on AMD EPYC 7763, 9V45 and 9V74 (80 `yldot` rows, max |diff| 1.2e-7), the
  same rows on every AMD run. The cause is glibc's vector math library (AIUE-210): gfortran `-O3` vectorizes loops
  that call `exp`, `log`, `pow`, `sin` or `cos` into libmvec's 2-lane `_ZGVbN2v_*` (e.g. `fd2tra`'s log interpolation,
  `bbb/oderhs.m:468-484`, used with `methg = 66`), and libmvec's SSE4.1 `log` kernel uses `rcpps`, whose bits differ
  between Intel and AMD; Rosetta (x86 emulation on Apple silicon) gives Intel's, shown for dnull_imp2's base. With `GLIBC_TUNABLES=glibc.cpu.hwcaps=-SSE4_1`
  libmvec falls back to scalar libm and Intel and AMD agree bit for bit, but every owner family then moves by thousands
  of rows from v9. A bitwise check (`--only`, `--locality-only`, `expect_ref`) of references made before AIUE-211
  passes only on a matching CPU (Intel, owner 2026-10-26, AIUE-101; Xeon 8573C, Platinum 8370C and 6973P-C all
  reproduce v9, and v13 came from a 6973P-C). Since AIUE-211 the Linux build keeps those math calls scalar, and Intel
  and AMD runners and x86 emulation give bit-identical full sweeps of all eight families (probe runs 40412437619,
  40450670163), so the workflow's `cpu` input defaults to empty, any runner (owner, 2026-10-27); every case that
  reached a vectorized call moved by round-off, and v14 and v15 replace the earlier references (1816 entries of all
  eight families, PR #75). A variant is checked with `make_references.variant_tolerance`: the PRD §7.4 rule with the
  variant's own reference in the `rtol_eq` term and the default's σ_i (owner, 2026-10-22, AIUE-94: the default's
  absolute `tol_i` is too small for variants that scale `yldot`; classification still uses the default's). A sketch
  store keeps no dense variant reference: its SENSITIVE variant is checked under the same rule with the replayed
  run's `yldot` in the `rtol_eq` term, through the sketch comparator with the stored weights, ratio the largest
  |dP| / bound (owner, 2026-10-24, AIUE-99 Q2); `run_mutations.py` refuses a `Variant` in a sketch-store family.
  `variant_tolerances.py` (PRD §7.4, AIUE-94): `replay REFS|installed` replays every SENSITIVE and EQSET variant with a
  build's own python and checks it under that rule (exit 3 = owner; `check_sensitive`, one variant's check, is also
  `test_variants.py`'s; `check_eqset` adds an EQSET variant's index truth, layout and unmoved blocks); on the yldot-data-v3 references mac-noopt passes every
  family (largest 0.006 × tol_i) and mac-serial (`-O3`) fails three variants by 1.7–3.1 × (d_c `bbb.mvolcur`, ortho
  `com.isnonog`, slab_phi `bbb.icnucx`; a recorded macOS `-O3` limit, owner, 2026-10-22, for AIUE-96's test
  design); on yldot-data-v5, where `com.isnonog` is EXCLUDED as family-level (AIUE-159), mac-serial fails the other
  two (d_c `bbb.mvolcur` 1.74 ×, slab_phi `bbb.icnucx` 3.07 ×), and the same two on yldot-data-v8, where the integer
  `bbb.ziin` variant replays within 0.017 × tol_i on mac-serial and 4e-4 × on mac-noopt in all five families
  (AIUE-161); `collect` and `check` do the same on the seeded sample against the serial pairs. In
  `test_variants.py` such a macOS mismatch is reported, not failed (owner, 2026-10-23, AIUE-96 D1), when the build
  record says so: `tests/yldot/harness/build.py` reads the installed `<site-packages>/uedge/_build_info.json` (AIUE-181) without
  importing `uedge`; FMA contraction = darwin, the last `-O` of `forthon_fopt` then `fargs` at `-O2` or above, no
  `-ffp-contract=off`; no record fails, naming it (D4).
  `run_mutations.py` (`list`: checks the mutation set; `run --out DIR`: one scratch worktree and venv for the run, a
  baseline build that must pass, then per mutation apply, build `--serial`, evaluate the inner-loop family first (a
  miss there stops the mutation) and then every other referenced family, cross-check with `test_default.py`, revert;
  a mutation with `Variant` runs that stored variant in its `Families` instead of the defaults (`_child --variant`:
  its applied value replayed, Store.check under tol_i(variant), that configuration only) with `test_variants.py`'s
  `test_sensitive` as the cross-check there (by node id, `variant_cases`: a `-k` expression refuses an id with `=`,
  AIUE-257), a `BuildLimitWarning` counting as a failure (selected by its message,
  `build.REPORTED`: pytest's `-W` cannot import `yldot`);
  a range mutation (Check `locality`) also gets the steady part `locality` (`_child --locality`) and
  `test_locality.py`'s `test_locality[<family>]` cases as its cross-check (by node id, `locality_cases`: a `-k`
  expression also selects every `test_locality_variant`, AIUE-101), the others never (owner, 2026-10-22, AIUE-100 D4), and only in families
  with `[locality]` (owner, 2026-10-23, AIUE-92), over the family's column set; every family has one since AIUE-101,
  and both range mutations list the owner families, except `range_window_coupling` dnull_imp2 and imp7 (T169, T197)
  and the five INGRID snowflakes, whose stored pattern it leaves as it is (T310); writes the coverage matrix `matrix.json`/`matrix.md` (a working
  document, not committed) and its four gates (PRD §7.11 c; a run of named mutations evaluates G1 and G2 only and
  prints G3 and G4 as `SKIP`, exit 0 when no gate fails; owner, 2026-11-20, T26 D2; `test_mutations_unit.py`);
  `gates DIR`; exit 3 = owner; run at the end of every phase, about 3 min per mutation; a range mutation about
  30 min, its locality runs on the owner families' column sets, macOS arm64, 2026-10-26, AIUE-101).
  `impact.py` (epic T161: `parse` and `diff` T263, `switch` and `regen-check` T264, `coverage` T344, `Guard: none`,
  `coverage-plan` and `coverage-merge` T358) checks a result-moving change
  against its declared impact: fenced ```` ```impact ```` blocks in a spec, plan or RCA (`Guard` `diff`, a switch
  `<pkg>.<name>=<value>` or `all`; `none` for a change that predicts no result, such as a refactor: only `Families`
  (`all` = every family with references, owner T358 (c)), `Description` and `Untaken`, the only block of its file,
  taken by `parse` and `coverage` only; `Check` yldot and/or flag difference; `Configs`; `Families`, the others negative
  controls; `Blocks`/`Flag blocks` in the mutation header's form, or `<family>: none` for a covered family (runs
  the changed code, moves nothing: `coverage` runs it, the other modes judge it as a negative control; T399,
  `physics-change.md` → The declaration); optional `Cells` (limits the named primary block in every checked part where it fires), `Variant` (a base other than the
  defaults, full stores only), `Variant blocks` (part-agnostic; a part with no `Blocks`/`Flag blocks` key of its own is declared by it alone and moves only in those variants), `Intermediate`, `Accepted` (owner acceptances: `<family> <eq[sp]>`; `<family> [<variant id> | defaults] [yldot |
  flag difference] <eq[sp]>`, a block let through in a run, part or configuration the declaration does not name and
  listed apart, never a miss (T359); `<family>:<manifest item>` for `regen-check`; `unobservable`);
  the module docstring holds the grammar). `parse DECLARATION` checks every block against the stored references and
  the inventory (exit 1 refused). `diff --declaration FILE [--from-commit BASE] [--change REV] [--variants all|none]
  [--owner-variants] [--jobs N] --out DIR`: one `Guard: diff` block; builds BASE (default the merge base with
  `origin/v9-develop`) and then REV `--serial` in one scratch worktree and venv (`run_mutations.Scratch`), evaluates
  after each build every referenced family's defaults (both configurations, diagnostics) and its judged variants and
  sets (full stores; the owner families' only with `--owner-variants`), every comparison against a stored reference
  (SENSITIVE its own, EQSET its own through `Store.check_eqset`, INERT the stored default or a based set's base;
  MARGINAL, INVALID, EXCLUDED and sets on such a base not judged, counted), and judges REV's runs with `judge` on
  `run_mutations.fired`: a fired block outside the declaration, in an undeclared part or configuration, or in a
  negative control (a covered family included) is `unexpected`, a primary block that does not fire in the family's base run is `missed`
  (also when only some primaries fire, where `run_mutations.verdict` says unexpected). The base build is the
  baseline: a run that fails or fires there is excluded with its reason (on macOS `-O3`: d_c `bbb.mvolcur`, d_mols_tg
  `bbb.rsigpl`, slab_phi `bbb.icnucx`, the `BuildLimitWarning` cases). Stale-build rule: every extension's SHA-256
  (each package's `*py*.so` and `uedgeC`) and the build record's `git_sha` and `git_dirty` (every extension's SHA-256
  changes at each build, even of a `bbb/`-only change, T263 probe). Refused (exit 1) when tests/yldot differs from
  REV's or the references at BASE, REV and in the working tree differ. Writes `impact.md` (the owner's table, the
  variant counts per family, and the problems grouped: one line per family, kind and problem text across runs and
  configurations, with the run count, the configurations, the largest |diff|/tol and the run that has it, the
  defaults' first intermediate, that run's cells and up to three example variant ids; flags and base-run exclusions
  one line each; T377, `impact.grouped_problems`) and `impact.json` (every run's problems; owner, 2026-12-04: the
  per-run list is there only) (working documents, never committed), and prints `Impact: <declaration> diff diff exit
  <code> sha256 <digest of impact.md>`. The digest covers the grouped form: a report written before T377 has another
  digest for the same verdicts (T374 run 1a: 2,038 per-run problem lines in one guard set became 8). Exit 3 = owner;
  also a declared configuration that no base run of a family with a primary block judged, and an empty
  `Description`. One run with the full-store variants (7,772 runs per build, measured before sf105_imp6 was added,
  at 70495819, ten families) took 7 min
  17 s at `--jobs 8` on macOS arm64, two builds of about 87 s each (T263 smoke run, 2026-11-29); after the rebase (eleven
  families) an api change with `--variants none` took 196 s at `--jobs 6`; 16 runs at `--jobs 6`
  took 463-631 s each (T263 S2/S3). Declarations translated from a mutation header describe the defaults only:
  timestep and equation-switch variants then fire undeclared blocks (exit 3, T263). Derived (T359): in a declared
  family's run of an equation-off timestep variant (`bbb.fdtnixy`, `fdtupxy`, `fdttexy`, `fdttixy`, `fdtngxy`,
  `fdttgxy`, any value; not the family's base), when `Check` names yldot and `Configs` timestep, the timestep flag
  difference of every block of that equation the yldot part allows (primary and coupled) is expected and listed apart
  (`impact.md` → Derived): `add_timestep` (`bbb/pandf.m:742-745`) scales only the unflagged evaluation's physics part
  by `(1 - fdt…xy)`. Probed on a build with a term added in both evaluations (T361-B2, 1b2becb9): each of ni, up, te,
  ti, ng, tg moves its flag difference on every row only in its own off variant, and so do blocks moved through
  `rscalf`; phi never (`add_timestep` touches phi rows only with `isbcwdt = 1`, `bbb.fdtphixy` INERT in every
  manifest), so phi is left out. `switch --declaration FILE
  [--change REV] [--python VENV/bin/python] [--variants all|none] [--owner-variants] [--jobs N] --out DIR` (D2's
  default-off guards; refuses a `Guard: diff` block): one `--serial` build of REV, or `--python`, a venv whose build
  record names REV and a clean tree (else exit 1); runs the defaults and judged variants with every guard off (the
  baseline: a default that fails or fires against its stored reference is exit 3, a variant that does is excluded
  as in `diff`), then once per guard set: each guard alone, the first k together (k = 2 .. n-1) judged against their
  union, all judged against the `Guard: all` block. A guard is set in the child by the hooks `impact:guard_pre` and
  `impact:guard_post` (each before the variant of its phase) from the JSON list in `IMPACT_GUARDS`, which `_child`
  sets before its `Runner` starts (the forkserver keeps that environment): a scalar only (`parse` refuses an array),
  cast to its dtype without loss and read back; the phase is the inventory variant's of that key. A variant that sets
  a guard key is not run in that set (`sets a guard key`). Prints `Impact: <declaration> switch <guard key | all> exit
  <code> sha256 <digest>`. The guard applied by the hook reproduces the stored `bbb.istepfc=4` of d_only (T264
  probe). One guard over 23 families with every full-store variant: 12,527 runs guards off and 12,476 with the
  guard, 449 s at `--jobs 8` on macOS arm64 under a load average of 11-19 (T264 acceptance A2, c6b50730,
  2026-12-02); `--variants none`, 46 runs, 25 s. `regen-check --declaration FILE --guard KEY|diff --before REV
  --after REV|DIR --out DIR` judges the manifest items a regeneration moved (`check_reference_change.diff_manifest`'s
  default-change findings; its other findings, such as a loosened σ or a new locality pattern, are notes that never
  change the exit, since the guard itself requires their declarations): a declared family may move anything and its base entry
  (each declared configuration's `<config>/default`, or its `Variant`) must move; elsewhere a moved item is
  unexpected but for the flipped switch's own entries (`<key>`, `<key>=…`) that changed only `d`, `applied`,
  `reason` or `class` and are INERT or EXCLUDED, and an `Accepted <family>:<item>` line. Provenance per family: equal
  compiler, flags and base image by digest (the last parentheses of `runner_image`; a local `--platform linux`
  preview has its own image id over the same base and matches; a host preview names none and is exit 1). `--after`
  may be a `make_references` preview directory (`DIR` or `DIR/references`, completed as `assemble` does). Prints
  `Impact: <declaration> regen <guard key | diff> exit <code> sha256 <digest>`. A local `--platform linux` preview of
  d_only `--only bbb.istepfc=4` at c6b50730 matched the released manifest's provenance and moved no item (T264
  acceptance B). `coverage --declaration FILE [--from-commit BASE] [--change REV] [--variants all|none]
  [--owner-variants] [--jobs N] --out DIR` (D7): the changed lines of `git diff -U0 -w BASE REV` in `.m`, `.F90` and
  `.f` (not `tests/`); one `--coverage` build of REV (gcovr 8.8 in its venv) runs, under `YLDOT_START_METHOD=spawn`,
  the evaluations `diff` (a `Guard: diff` block's `Families`) or `switch` (guards off over the guard blocks'
  `Families`, each guard alone, all; not the cumulative sets) makes, counted and not judged; each changed line is
  judged by its whole statement in the generated `.F` (gcov counts a continued statement on one line, its last on
  macOS GCC 15; `else`, `endif`, `enddo`, `end` and an unlabelled `continue` have no record, subroutine headers and
  `return` have one; T344 probes, c7708dee; Linux GCC 13.3 (the ubuntu-24.04 runner's gfortran, in the yldot Linux
  image) records the same lines as macOS GCC 15.2 on all 52 `.F` of 1b2becb9 after the same run, executed state equal
  on every line, except three `entry` statements of `bbb/oderhs.m` that only GCC 15 records (T361-B2 probe P2,
  2026-12-03); a fixed-form line with a tab in columns 1-6 continues the statement only
  when blanks precede the tab and a digit 1-9 follows it, gfortran's tab form, probed with GCC 15): not executable
  (no verdict; also `format`, an F90 module's `module`/`private`/`public` lines, an `entry` statement and a statement
  function whose name its unit types as a scalar, none of which gcov records, GCC 13; a line gcov does record, such as a labelled `continue`,
  `END SUBROUTINE` or an automatic array's declaration, is judged by its count), executed, or untaken (count 0, not
  compiled in this build: no `.gcno`, or a `#if` branch with no record; no record; unmapped). Its `.m`→`.F` map
  applies setup.py's `M2F` string pairs (`M2F_PAIRS`, a unit test compares them with `setup.py` through `ast`); the
  52 `.F` keep their `.m` line counts (checked per file, else exit 2). An untaken statement passes only with an
  `Untaken` line (`<path>:<a>[-<b>] deferred T<N> (<who>, <date>, <why>)`, or `unreachable (<reason>;
  <file>:<line>)`), else exit 3; a line that disposes of nothing is listed as stale. Writes `coverage.md`,
  `coverage.json`, keeps the changed sources and their generated `.F` in `DIR/sources` (`DIR/src` is the scratch
  tree, removed after the run) and prints `coverage: <declaration> exit <code> sha256 <digest>` (not an `Impact:`
  line). A `Guard: none` block runs as a `diff` block (its `Families`, one pass); `--families F[,F…]` runs only those
  families of the declaration (one CI shard); the references are checked only in the working tree against REV's,
  since the runs are counted, not judged (a change that regenerates references is covered too). `coverage-plan
  --body FILE [--from-commit BASE] [--change REV] --out DIR` (the coverage workflow's plan job): the description's one
  `Coverage:` line names the declaration (`check_reference_change.parse_coverage`), a `docs/physics_specs/….md` of
  the change or `description` (the description's own ```` ```impact ```` blocks, HTML comments dropped); writes
  `declaration.md` in DIR, checks it as `parse` does (exit 1) and writes `plan.json` with base, change, changed
  files and the shards: one per full-store family of the declaration, the largest first, and one `owner` shard with
  the sketch-store families (defaults only); no changed Fortran line, no shard and no Coverage line needed.
  `coverage-merge --plan DIR --out DIR SHARD_DIR…`: every shard's `coverage.json` (another base, change or changed
  files, or a plan family no shard ran: exit 2), one entry per statement, executed when any shard executed it (its
  largest count), the `Untaken` lines applied after the merge; writes `coverage.md`/`coverage.json` and prints
  `coverage: <source> exit <code> sha256 <digest>`, the `Coverage:` line's form. On
  macOS arm64 at `--jobs 10` (T344 S8, c265f0d0, 2026-12-02): a build about 35 s; `pfwall_te_sheath_factor2` on its
  five families with every full-store variant, 5721 runs in 301 s, statement 1823-1825 executed through its count
  on 1825; the `api/fimp.m` change on d_c, `--variants none`, 49 s. After a fix to `impact.py` or to `tests/yldot`
  during review, each such run needs a new throwaway commit: the change's Fortran cherry-picked onto the fix commit,
  since `diff`, `switch` and `coverage` refuse a `--change` whose `tests/yldot` differs from the working tree's
  (`make_references.check_tree`); T344's re-runs (tags `t344-r2-*`) took 301-697 s each, by load and `--jobs` 10 or 6
  (T351). `test_impact_unit.py`.
  `sketch_sensitivity.py` (PRD §7.11 d, AIUE-92): `run <family>... --from-collection DIR | --from-store` per
  sketch-store block the weighted single-entry threshold δ_b/w_i (bisection-checked), R_i = δ_b/(tol_i·w_i) against
  R_max = 2·c·sqrt(N) (a block over it is an owner finding), the worst cell's multiple per region and, with
  `--collections`, the round-off pairs against the bound; `--from-store` uses the stored weights and checks the
  stored thresholds, `--from-collection` weights by 1/tol (exit 2 = harness, 3 = owner).
- **Tolerances** (PRD §7.4, §7.7; AIUE-87): `tests/yldot/tolerances.toml`, generated by `measure_roundoff.py analyze
  --write`: `k`, `rtol_eq` per equation (100 × the largest block-normalised spread over the serial pairs, floored at
  1e-14) with its source, the build records, the pairs, the raw spreads, the floor-report counts, the owner's answers
  and the findings; `families/<f>/sigma.h5` (`/<config>/sigma`, `/<config>/source` = the serial pair that set σ_i, -1
  where σ_i = 0). The Linux side is `tests/yldot/linux/` (Ubuntu 24.04 amd64 by digest, exact apt and pip pins;
  `collect.sh` builds a `git archive` of one commit; `generate.sh`, run from the mounted `tests/`, does the same for
  `make_references.py`, and refuses (exit 2) a build whose extensions call libmvec, AIUE-211). macOS `-O3` is the outlier the serial pairs measure. Since AIUE-92 it covered all eight
  families, since T22 ten (the Tg families' own collections added to AIUE-92's, so the eight keep their sigma),
  since T21 eleven (sf105_imp6's own collections added to T22's set, `../uedge-wt/data/T21/analyze-in-v2/`; no rtol
  moved), since T14 twelve (dnbot_d's own added to T21's set, `../uedge-wt/data/T14/analyze-in-v2/`; no rtol
  moved), since T16 fourteen (slab_fixlb2's and slab_fixlb1's own added to T14's set,
  `../uedge-wt/data/T16/analyze-in-v2/`; no rtol moved), since T15 fifteen (limiter_d's own added to T16's set,
  `../uedge-wt/data/T15/analyze-in-v2/`; no rtol moved), since T236 seventeen (slab_fixrb2's and slab_fixrb1's
  own added to T15's set, `../uedge-wt/data/T236/analyze-in-v3/`; no rtol moved), since T237 eighteen (sf75_imp6's
  own added to T236's set, `../uedge-wt/data/T237/analyze-in/`; no rtol moved) and since T300 twenty-three (the five
  INGRID snowflake families' own added to T237's set, `../uedge-wt/data/T300/analyze-in/`; no rtol moved with their
  decks' `com.epslon = 1e-3`: with UEDGE's default 1e-6 the y-guard rows' macOS -O3 round-off at their steep plate
  corners would have raised up, ng, te, ti and phi 8.5x-59x, T300 task 8, T319): `tg` 9.273e-9 (d_only_tg; 2.544e-10 from large_dd2c until
  T22, owner-accepted rise) and `up` 1.589e-8 (dnull_imp2's atoms on its wall ring);
  imp7, sf105_imp6, sf75_imp6 and dnbot_d set none (`com.redopltvtag = 1`, AIUE-170; without it sf105_imp6's plate corner would
  have raised `ti` 36 %, T21). Its collections are kept in `../uedge-wt/data/AIUE-92/`. AIUE-92's are
  runs with the real rate tables; T169 kept the file and every `sigma.h5` for the synthetic ones (owner, D2): with
  them every spread of mac-serial, mac-noopt and linux-serial is at most 0.0114 of its tolerance, in the eight families
  of that time (`../uedge-wt/data/T169/roundoff-final`; measured before T22's `tg` rise).
- **Coverage** (PRD §7.10, AIUE-107) `tests/yldot/tools/coverage.sh` and `coverage_compare.py`: line and branch
  coverage of `bbb/pandf*.F` under the yldot suite, and of the grid-setup files where the geometry switches act
  (the `.F` files generated from `bbb/geometry.m`, `bbb/odesetup.m`, `grd/grdread.m`, `com/comutil.m`; owner, 2026-11-29, T240). Needs a coverage build of the checkout (`pip install . -C
  "--build-option=--coverage"`, AIUE-105: serial, `-O0 --coverage`; it refuses any other build by its record) and
  gcovr in the venv. `coverage.sh new OUTDIR [--jobs N] [-- PYTEST ARGS]` runs the PR tier, then the nightly tier
  (or only the given arguments) and writes `new.json` (gcovr, pandf only, as before T240), `new.txt`, `new.meta`
  (with `pandf_gcda_files` and `grid_gcda_files`), the grid report `new-grid.json` and `new-grid.txt`, and the JUnit XML;
  `coverage.sh report OUTDIR [--base FILE]` compares it with another run (`coverage_compare.py`: branches taken at
  least once, gcov's "branches executed", the branches only one run takes, mapped to `.m` lines), and does the same
  for `new-grid.json` with `--tag grid` (`summary-grid.md`, `old_only-grid.json`), against the `new-grid.json` beside
  `--base` when there is one (a run before T240 has none: the grid report is then summarised only). The grid `.F`
  files keep their `.m` files' line counts, so a cited line is the `.m` line where the text matches (T240 probe:
  same text at the same line for 96 % of geometry, 92 % of odesetup); gcov counts a continued statement (a
  multi-line `if`) on its continuation lines. T240's run of dnbot_d and sf105_imp6 without the locality tests (`-m
  "" -k "(dnbot_d or sf105_imp6) and not test_locality"`, 2013 passed in 21 min at `--jobs 10`, M4 Pro, coverage
  build of 87da103d; `../uedge-wt/data/T240/intakes/`) took every line T14's and T21's records list as taken and none
  they list as untaken except dnbot_d's `else` branch of the `ix_last_core_cell` choice in `bbb/geometry.m` (removed by T241) (T21's run had sf105_imp6 alone; the snowflake105 neighbour block T21
  cites by its 99d67398 lines is at 2335-2369 at 87da103d, now `bbb/odesetup.m:2569-2603`). Facts it relies on
  (AIUE-107 probes, macOS arm64, gcov 15): harness children keep counts only under `YLDOT_START_METHOD=spawn`, which
  it sets (forkserver children leave none); concurrent processes merge `.gcda` counts exactly; it passes no pytest
  `--timeout`, but a harness child timeout still kills a child, which then writes no counts (listed, exit 1);
  locality runs exceed gcovr's 2^32-hit guard with genuine counts (`--gcov-suspicious-hits-threshold 0`); 95.9 % of
  the instrumented `.F` lines map to a `.m` line. Gate result (run `coverage-0745776`, kept in
  `../uedge-wt/data/AIUE-107/`): branches taken, yldot PR + nightly tiers 3081/4580 (67.27 %) against the old suite's
  2665/4580 (58.19 %); the 220 branches only the old suite took (`old_only.json` there: selector values other than one
  step from a family default, and the non-`+input` `ifixsrc`) are T20's. Its suite run at 0b9fed5a
  (`../uedge-wt/data/T20/coverage-0b9fed5a/`, 2026-11-28; branches 3302/4594, 71.9 %) takes the 72 boundary ones
  (`iwall_boundary`, `owall_boundary`, `left_boundary`/`right_boundary`: AIUE-257's, T22's and T23's entries) and none
  of the other 148. T20's entries take those 148 (`bbb.ineudif=0`/`=1` in `neudif`/`neudifo`, `set:pfpuff-narrow` in
  `walsor`, `set:ifixsrc` in `calc_volumetric_sources`/`calc_srcmod`): the same coverage build run on their tests
  with `yldot-data-v33`'s data (`coverage.sh new … -- tests/yldot -k "ineudif or pfpuff-narrow or ifixsrc"`, 41
  tests, 16 s; `../uedge-wt/data/T20/coverage-task5/`) takes them all, so the two runs together take 220/220. The full run takes about 2.5 h at 10 workers on an M4 Pro
  (8899 s at 0b9fed5a; the imp7 locality tests about 1500 s each).
  With AIUE-257's sets (`yldot-data-v22`/`v23`, run at b86d14b8 plus a top-up of large_dd2c's six sets, counts summed)
  the generated pandf_boundary.F takes 1537/2305 lines and 1227/1854 branches (from 1365 and 1110); the untaken rest
  is family-level code (AIUE-171/172/173), the gas temperature until T22's families, known issues (AIUE-259), error stops and the
  gaps of AIUE-301, whose lines T23's sets take (macOS coverage build of 2bd360f3 with `yldot-data-v30`'s data,
  `coverage.sh new` restricted to T23's sets, 2026-11-26: `../uedge-wt/data/T23/`). `coverage.sh report --base` refuses a base built before a change to the generated pandf.F's
  instrumented lines (exit 2), so compare such runs per file.
  T16's half-slab families (coverage build of 26a877ce, run at db8078e6 on their host preview, both families' PR and
  nightly plans, 2052 tests, 8 min at 8 workers on an M4 Pro, 2026-11-29; `../uedge-wt/data/T16/coverage-db8078e6/`;
  1 failed: slab_fixlb1's `bbb.icnucx`, the -O0 build against the -O3 macOS preview, that variant's FMA difference)
  take `isfixlb`'s lines of pandf_boundary.F: the interior-boundary setup for isfixlb = 2 (since T301 one loop over
  both sides' closed cuts, `bbb/pandf_boundary.m:264`),
  the ix = 0 block (`bbb/pandf_boundary.m:3015`, to its `endif` at 3123) for ni, up, te, ti and phi under isfixlb 1 and
  2 with its rlimiter branches for up, te and ti, and its gas and tg rows, those beyond rlimiter and `is1D_gbx = 1`'s
  through slab_fixlb2's three `set:isfixlb2-*` sets (owner, 2026-11-29, T16 Q5; at 2cff32ea, without them, those three
  branches were untaken). Untaken: the `ishymol` row (ngsp = 1 in these families).
  T236's mirrors (coverage build of 746db073, run at da2b8d71 on their host preview, both families' PR and nightly
  plans, 2048 tests, 12 min at 6 workers on an M4 Pro, 2026-11-30; `../uedge-wt/data/T236/coverage/`; 1 failed:
  slab_fixrb1's `bbb.thetar`, the -O0 build against the -O3 macOS preview) take the `isfixrb = 2` side of that setup
  and the ix = nx+1 block (`bbb/pandf_boundary.m:3740`), except its `ishymol` row (ngsp = 1; line numbers of
  that build). T301 (batch T107-B4) rewrote both blocks as mirrors and moved the closed cut's up rows to `bouncon`;
  its coverage run (`impact.py coverage` on the batch declaration) leaves the `ishymol` rows of both sides untaken,
  deferred to T390 with T230's reworded backstop message in `set_indirect_address`. The `isfixrb` lines of `bbb/geometry.m` (1478-1484, 1543-1552, 2106-2113) run only
  under `isnonog = 1`: the variant `com.isnonog=1` of slab_fixrb2 takes them, and slab_fixlb2's the `isfixlb` twins
  (gcov of the same build after one evaluation each, T236's `probes/nonog_cov.sh`; UEDGE remarks that `methg` is
  not 66, not fatal).
- **Build flags** (PRD §8) `tests/yldot/tools/build_flags.py`: runs `setup.py` per option set on `linux` and `darwin`
  without building (Forthon's `FCompiler`, `setup()`, `os.system`, the `make` calls, `mppl2f90`, `check_output` and
  `build.run` stubbed; `argv` as pip passes `-C "--build-option=--<opt>"`) and records the `--fargs`/`--cargs` strings,
  `OMPFLAGS`, make's `LDFLAGS`, `OMP` and other changed environment variables, the uedgeC link and compile
  arguments and macros, and the build record `uedgeBuild.run` writes into a scratch `build_lib`
  (`<build_lib>/uedge/_build_info.json`, AIUE-181; `machine` shown as `<machine>`). Its `check_output` answers only the known
  commands (libgcov lookup, the Linux `finclude` lookup (AIUE-211; the directory shown as `<finclude>`;
  `--finclude ANSWER` / `--finclude-fails` give a bad answer), the compilers' `--version`, the record's git
  probes; anything else raises), and `SRCDIR`
  is a scratch tree with an empty `.git` (`--no-git`: without), so a record does not depend on where the evaluated
  `setup.py` lies. It is the working directory too, so the caller's `build/` is neither read nor written, and
  `clean_noclean` is the `NOCLEAN` that make clean sees (T27). It needs setuptools, which a venv of Python >= 3.12 lacks
  until installed. Not covered: what reaches Forthon's real `FCompiler` and its own flags (the record's `forthon_fopt` is the fake's fixed value),
  `-g`/`-t`/`-F`, `--parallel`, PETSc.
  `--noclean` (T27) instead runs 102 sequences of builds on both platforms (what a `--noclean` build does after a build
  with other options, compilers, environment or `.v`/`.h`/`.inc` files (among them one that cannot be opened), a foreign
  object or `.F`, a failed or interrupted step, a clean that leaves files, or with a `CC` that `shlex.split` refuses
  (a trailing backslash, an unbalanced quote: no C compiler version, the build goes on; T189); make, the conversion
  and `build.run` stubbed, the fake `make clean` honours `NOCLEAN`) and
  prints per step whether it cleaned, the note, the `NOCLEAN` of each make call, the stamp and the exit message (the
  exception's name when `setup.py` stops with an `OSError` or `ValueError`).
  CI makes no `--noclean` build; T27 ran real ones on macOS and in the Linux image.
  `tests/yldot/test_build_flags.py` pins that table (29 cases: the default, `--noclean`, `--serial`, `--debug`,
  `--checkbounds`, `--noopt`, `--coverage`, combinations, the two refusals, a preset `LDFLAGS`), each with its build
  record, to
  `v9-develop`'s plus AIUE-211's Linux `-nostdinc -fintrinsic-modules-path <finclude>`, checks that `--coverage`
  changes only its own build, and edits a copy of `setup.py` ten ways (eight flag changes, among them the Linux
  flags dropped, the record dropped, the record without `platform`) to show each is caught;
  `test_finclude_refusal` gives setup.py a relative, missing, spaced and failing `finclude` and requires every
  Linux build to stop with AIUE-211's message and every macOS one to be unchanged; an unedited copy
  must show no difference and `--no-git` must null only the git fields. `test_noclean_scenarios` holds the expected
  step of every `--noclean` sequence, and `test_detects_stamp_changes` requires each of 53 wrong versions of `setup.py`
  (`STAMP_EDITS`) to change the sequence it should. `test_installed_record` checks the record of
  the UEDGE installed in the running interpreter against its own options (last `-O`, `-fopenmp`, `-nostdinc` exactly
  on Linux, platform, the commit `_provenance.py` reports, loaded by path without importing `uedge`); a UEDGE built
  before AIUE-181 fails it, naming the cause. `test_installed_no_vector_math` counts the `_ZGV` (libmvec)
  symbols of the installed extensions with `nm -D --undefined-only` (`nm -u` off Linux, where the count is 0 by
  construction) and requires none (AIUE-211; Forthon names `-lmvec` on every link, so the symbols are counted, not
  the libraries); it runs on every platform (no skips, `test_inventory.py::test_no_skips`) and fails without `nm`. An intended flag change updates its `EXPECTED`, with the reason in the PR. `build_flags.py --conversion` runs the real
  `mppl2f90` on two scratch trees with the working directory and `$PWD` differing; the test requires it to convert
  in and stay in the working directory, and a copy with the pre-AIUE-163 `getenv("PWD")` lines to fail (AIUE-163).
- **Reference guard** (PRD §7.6; AIUE-97) `tests/yldot/tools/check_reference_change.py`: `check --base --head` reads
  the head only as data (`git diff`/`git cat-file`, base side at the merge base, the PR description from `PR_BODY`
  without its comments and code fences) and prints which of `Default
  results: changed` (with every changed `<family>:<id>` below it, or a family's digest line in place of its items, see
  below, and with it an `Impact:` line, see below), `Test criteria: changed` and `Test criteria:
  loosened` (plus CODEOWNER approval) the change needs, by path class and by the manifest, `tolerances.toml`,
  `overrides.toml` and `family.toml` rules (owner, 2026-10-22, AIUE-97 archived ticket page; `[locality]`, AIUE-100: a new
  section is a change, `m_loc` monotone, `delta_loc` non-monotone, the record keys a change, and a changed or
  removed `locality/steady` key `Default results: changed`; a changed or removed `<config>/sketch_threshold` key is a
  loosening, as a changed σ, since a manifest cannot show it smaller, AIUE-92; a changed or removed
  `<config>/sketch_weight` key is `Default results: changed`, since it changes what every stored variant sketch
  means, AIUE-174; AIUE-101: a narrower `columns`/`variants`, a smaller `sample`, an added `excluded` entry or a
  set `near_margin` loosens, a wider scope or another `seed` is a change; a variant's new locality pattern is a
  change, a changed one `Default results: changed` as `<family>:<id>`, a removed one a loosening, except one that goes
  with its variant's prune or rename with an identical slice, which needs no declaration, AIUE-95 D1; a rename needs
  every compared field, the stored datasets and the locality slice to agree, `rename_differences`; the variant fields,
  the rename check and `overrides.toml` compare values by their canonical JSON text, `same()` as `manifest.runs`:
  -0.0 ≠ 0.0, 1 ≠ 1.0, NaN = NaN, a TOML date by its repr, while `tolerances.toml` and `family.toml` keep `==`,
  owner, 2026-11-10, AIUE-199; `combinations.toml` has its own rule, `diff_sets`: a new set is a change, a changed
  or removed set a loosening unless its entries are pruned in the same change, and a rename also compares `keys` and
  `base`, AIUE-257); it downloads the
  release assets a
  changed manifest names and checks file and dataset SHA-256s. `history` reports the data releases (limit 200 MB), the
  in-git size of `tests/yldot/` (cap 30 MB) and orphan releases. Exit 1 = a declaration missing or a check failed,
  2 = usage. `.github/workflows/reference-guard.yml` (AIUE-104) runs it on every pull request, job `reference guard`
  (CI facts below).
  - **Digest lines** (owner, 2026-11-20, T18): below `Default results: changed`, one line `<family>: <count> items,
    sha256 <hex>` declares all of a family's changed items, so a full regeneration fits GitHub's 65,536-character
    description limit (AIUE-211's 1816 items in PR #75: 36,224 characters as a list, 930 for the whole description
    with eight digest lines, replayed through the guard in T18). `<hex>` is the SHA-256 of the family's items as the
    guard prints them, sorted, each followed by a newline: `grep '^<family>:' items.txt | LC_ALL=C sort | shasum -a 256`
    (`digest`). The line counts where an item does (below the declaration, outside comments and fences) and covers
    its family only when count and hash both match; a line that does not match covers nothing and is a note, so one
    moved item more or less fails. Families may mix the two forms. On a missing item the guard prints both the items
    and each family's digest line to paste; the job summary lists every family's items in a collapsed block.
  - **Impact line** (owner D5, 2026-11-29, epic T161; T265): whenever `Default results: changed` is required (every
    moved stored result: a default, a stored variant's data, a locality pattern, an external file, a removed
    manifest; not an addition, a prune of a class without data or an identical rename), the description also needs
    at least one line `Impact: <declaration source> regen <guard or diff> exit 0 sha256 <report digest>`, or one
    line `Impact: not applicable <justification>` with the justification on the same line (a regeneration without a
    result-moving code change: new rate files, tolerances). Form (`parse_impact`): the source a `docs/physics_specs/….md`
    or a tracker `docs/…/record.md` path, the mode `diff`, `switch` or `regen` (`diff` and `switch` lines are
    accepted beside a `regen` line, never alone), `<guard or diff>` the guard's switch (`bbb.cfnewterm`) or the word
    `diff` (any token, not checked), `exit 0`, a 64-digit hex digest. Every Impact line counts, anywhere
    outside comments and fences, backticks and `**` ignored; a line that starts with `Impact:` but is not in that form
    is a note and covers nothing, so the check fails only when no valid `regen` or not-applicable line is left. The
    guard checks presence and form only: the reviewer checks the report against the digest. It applies to the PRs
    judged after T265's merge, since the CI job runs the default branch's copy.
  - **Coverage line** (T358): a change that adds or modifies a `.m`, `.F90` or `.f` outside `tests/` (status A, M or T;
    a deletion has no changed line) needs one line `Coverage: <declaration source> exit 0 sha256 <coverage.md
    digest>`, the line `impact.py coverage` (or `coverage-merge`) prints (`Coverage:` or `coverage:`). The source is
    a `docs/physics_specs/….md` (a physics change's declaration) or the word `description`: the ```` ```impact ````
    blocks of the PR description itself, a bug fix's `Guard: diff`, a refactor's `Guard: none` or a numerics plan's
    switch blocks (owner, 2026-12-03, T358 (b): a declaration that is not physics lives in the description; one frozen
    in an RCA or plan is copied as the frozen text plus later `Accepted`/`Untaken` lines, a written rule the guard does
    not check, owner 2026-12-04, T373); a tracker record is not readable in CI, so it is not a source. No
    not-applicable form: a comment-only change runs coverage too (no executable changed
    statement, exit 0). Form only (`parse_coverage`), like the Impact line; `coverage-check.yml` runs the check. The
    Fortran suffixes are one list, `FORTRAN_SUFFIXES`, shared with `impact.py`.
- **Tests** (the whole suite, `-m "not nightly"`: about 5,840 tests, none skipped once the data release stores the
  variant locality patterns (before it, `test_locality_variant` has no parameters), about 17 min, serial build, Darwin
  arm64, 2026-10-24 (AIUE-99; AIUE-101); `-m nightly`: the owner families' variant tests, about 2,880, about 37 min on
  that build, plus since AIUE-101 the owner families' default locality and about 2,900 variant locality tests
  (runtime per shard: the ticket's Validation record)
  and 47 min on `--noopt`, one process; update these figures only when a ticket moves the count or the runtime by more than
  about 10 %, the exact count goes in the ticket's Validation record; about 7 min of the runtime are
  `test_variants.py`, about 35 s the owner families' (three before T21) `test_states`, `test_index_truth` and `test_history` runs
  (about 250 s before T12 dropped their unused `issfon = 1` evaluations; the PR tier then: 6,766 tests, 14.5 min
  serial, 152 s wall with `-n 8`, serial build, Darwin arm64, 2026-11-18, T12); with `-n 8` before T12: 325 s wall on
  that machine, 2026-10-25, AIUE-103):
  `tests/yldot/test_default.py` the live steady and timestep defaults of every family whose manifest names a
  reference file against the stored ones, the Jacobian-flag difference under the same tolerance, the story-1
  headline, and `test_timestep_exercised` (timestep − steady equals minus the stored timestep flag difference bit
  for bit, and the rows beyond tolerance are those where that term exceeds tol_i; owner, 2026-10-23, AIUE-92; except
  the limiter-pair rows with islbcn, islbce or islbci = 3, which write their own time term (T249, T400): found from
  the deck's settings, read in one fresh process per family, and the stored index arrays, their flag difference
  must be 0; owner, 2026-12-12, T413; about 6 s with `-n 8`); `tests/yldot/test_thresholds.py` the synthetic threshold test (PRD §7.11 b) of the full-vector,
  flag-difference and sketch comparators on the stored defaults, and for a sketch store the single-entry check (the
  stored thresholds recomputed; 10 δ_b on one entry fails that block alone, 0.1 δ_b passes; AIUE-92), pure Python. The session fetches absent reference files first; one still absent fails both through `open_store`
  (decision 23, AIUE-156); `tests/yldot/test_locality.py` the locality check of every family with `[locality]` (one
  steady child each, every column: the `f00` cross-check, no stale column, the stored delta, the pattern with its
  band; story 6 headline), `test_locality_configured` (every small family) and `compare_pattern`'s band rules on
  synthetic entries (AIUE-100); the owner families' `test_locality` over their column set and
  `test_locality_variant[<family>-<id>]` for every stored variant pattern are `nightly`, and
  `test_locality_everywhere` requires `[locality]` in every family and a pattern for exactly its `variant_scope`
  (AIUE-101);
  `tests/yldot/test_variants.py` every stored SENSITIVE, EQSET, INERT and INVALID variant of every family whose manifest
  classifies variants, one fresh child each, ids `<family>-<id>` (AIUE-96; PRD §7.2): SENSITIVE replayed against
  its stored reference (`variant_tolerances.check_sensitive`), EQSET replayed against its index truth, row order, masks,
  stored layout and reference, and its unmoved blocks against the live default (`check_eqset`; only a finite mismatch with
  the stored reference counts as a macOS FMA limit; T24), INERT replayed against the live default within the
  default's tol_i, INVALID re-run with the rules and still INVALID for the same kind of reason (`classify`; a `bounds-check:` entry instead pins its `serial build:` outcome, the class and for INVALID the reason kind, `invalid_problem`, owner D5; an entry in `NOT_REPRODUCIBLE`, whose serial outcome follows the heap layout, accepts each outcome listed there, `test_not_reproducible` failing once one no longer pins them; empty since T109 fixed its one entry, d_mols `set:plate-mol-zerograd`; owner, 2026-11-27, T192, CI probe run 45867784394); an owner
  family's are `nightly` (the variant locality tests are `nightly` for every family, `test_locality.py`); plus `tests/yldot/harness/build.py`'s FMA rule and the installed record (7,849 tests in
  the PR tier, 119 of them `test_eqset`; the whole PR tier, 9,421 tests, took 7 min at `-n 7` on macOS arm64 with
  yldot-data-v31, T17, and T25's `test_intake.py` adds 23, about 3 s; on macOS `-O3` six `BuildLimitWarning`s (seven before T306), d_c `bbb.mvolcur`, slab_phi `bbb.icnucx`,
  d_mols_tg `bbb.rsigpl` (T22; d_mols_tg's `bbb.sigvi_floor` no longer since it applies 1e-18, T201), slab_fixlb1
  `bbb.icnucx` (2.49, T16's PR tier with v38, 11,575 passed in 8 min at `-n auto` on an M4 Pro) and limiter_d
  `bbb.icnucx` (2.66, T15's shard with v39, 987 passed) and slab_fixrb1 `bbb.thetar` (2.08; T236's shards with v40,
  slab_fixrb2, slab_fixrb1, slab_fixlb2 and common 4369 passed in 6 min at `-n 10` on an M4 Pro), and in the
  nightly tier three, dnull_imp2 `bbb.thetar` (1.69), d_mols_tg `bbb.rsigpl`'s locality test (T17's local nightly
  with v31, stopped in imp7's tail: 7,899 passed) and limiter_d `bbb.icnucx`'s locality test (2.66, T15's leg with
  v39); none on `--noopt` (AIUE-99). slab_fixrb2 `com.isnonog=1` failed `--noopt` at 7.66 and warned at 8.02 on `-O3`
  with v40, its mesh written at R0 = 100 m; re-mirrored at 10 m (T306) every slab_fixrb2 SENSITIVE and EQSET id
  replays within 0.0009 x tol_i on `--noopt` and 0.527 on `-O3` (`bbb.icnucx`), against v45
  (bit-identical to the Linux preview of 3e97ab82 it was replayed against; cause: Families, the mirrored half slabs);
  `tests/yldot/test_smoke.py` the smoke test, `tests/yldot/test_compare_unit.py` the
  comparator's unit tests, `tests/yldot/test_inventory.py` index truth per family and, from the git-tracked files
  (AIUE-96): every manifest holds exactly `variants.plan()`'s ids with its EXCLUDED ones (an owner family's too,
  since AIUE-99 ended D6's "or none"), a reason on every EXCLUDED, MARGINAL and INVALID entry, every manifest in
  `dumps`'s canonical text (AIUE-190), every tagged input `tests/yldot/harness/state.py` assigns
  EXCLUDED, every `input.py` in normal form (no `restart`, `hdf5_restore`, `exmain`) no skip or xfail under
  `tests/yldot/` (through import aliases too) and no `xerrab` with an empty message in a tracked Fortran source outside
  `grd/` and `flx/` (`git ls-files`; AIUE-239, owner D1), each shown failing on a planted defect, `tests/yldot/test_inputs.py` the
  input inventory, overrides and value rules, `tests/yldot/test_variant_apply.py` variant application and replay,
  `tests/yldot/test_states.py` both states of every family are round-trip fixed points, `tests/yldot/test_intake.py`
  the intake `fmax` check (one intake evaluation per family, `max |sfscal*yldot|` against `family.toml`'s `fmax`:
  within 1e-3 relative when the recorded `fmax` is above `ftol`, at most `ftol` when it is not, as d_only's and
  ortho's were until batch T107-B5 moved their residual (now unconverged, recorded; owner, 2026-12-22); the small
  families in the PR tier, about 3 s together, the owner families `nightly`, 21-42 s each on macOS arm64 and an estimated 40-90 s on CI from T12's intake timings, in their `rest` legs; owner, 2026-11-28, T25,
  AIUE-9 close-out O6), `tests/yldot/test_history.py`
  `measure_history.py check` per family (about 3 s each) and the `[evaluation]` keys (measured, or the W = P = 2
  placeholders), `tests/yldot/test_store_unit.py` the store, manifest, `fetch_data.py` and `release_data.py` (sketch
  known-answer vector; fakes for `gh` and `git`), `tests/yldot/test_fetch_unit.py` `fetch_data.py`'s HTTPS download
  and `gh` fallback (fakes, no network), `tests/yldot/test_shards_unit.py` the shards (`shards.py`'s list and rule,
  two `--collect-only` shards disjoint with every family test carrying its family, unknown names refused; ~5 s),
  `tests/yldot/test_build_flags.py` the build options' flags and build record (about 5 s, no build; needs a UEDGE built from AIUE-181 on),
  `tests/yldot/test_roundoff_unit.py` `measure_roundoff.py analyze` on synthetic collections,
  `tests/yldot/test_sketch_sensitivity_unit.py` `sketch_sensitivity.py`'s thresholds, bisection, cell multiple,
  round-off ratio and stored-threshold check on synthetic data,
  `tests/yldot/test_make_references_unit.py` `make_references.py` (its child on `d_only` twice, the same bytes; a
  ten-variant sweep with every class as probed, `--only` reproducing the file bit for bit, a nondeterministic second
  run; `--prune` and `--rename` reproducing the expected manifests with the guard needing no declaration, a rename
  with another applied value refused, the audit's override, findings and shards with synthetic audit files and a fake
  runner; `classify` on synthetic results; its refusals, caps and the git/docker commands with fakes; the manifests that
  hold data), `tests/yldot/test_variant_tolerances_unit.py` `variant_tolerances.py` (synthetic sides; a collect and
  a `replay` on `d_only`, `replay` failing on an offset, a NaN and an error),
  `tests/yldot/test_guard_unit.py` the reference guard on scratch git repositories (about 20 s; fakes for the
  downloads and `gh`),
  `tests/yldot/test_tolerances.py` `tolerances.toml` against `sigma.h5` and a live evaluation per family,
  `tests/yldot/test_mutations_unit.py` the mutation set (headers, single-line diffs, `git apply --check` against the
  tree, so a change to a mutated line fails until its patch is refreshed; the composition), the `Variant` key's
  checks and `run_mutations.py`'s verdicts and gates (no build, about 2 s),
  `tests/yldot/test_impact_unit.py` `impact.py`'s declaration parser and refusals, `judge` on synthetic results and
  its agreement with `run_mutations.verdict` where both define a case, the S2 mutations' translated headers against
  the stored references, the variant selection, the stale-build rule and the report (no build, about 4 s; T263),
  `tests/yldot/test_setup_refusals.py` the half slab with a core (T226's refusal, turned into a run by T230): the
  four shapes (left `ixpt1 = -1` with and without a right leg, and their mirrors from slab_fixrb2's `gridue.hdf5`,
  the second with `com.nxomit = 24` and `isphion = 0`) x `isfix` 0, 1, 2 x `isnonog` 0, 1 run: neighbours in
  `0:nx+1`, the expected `isixcore`, finite `yldot`, the cut closed (`sx` scaled, up = 0 rows equal in the full and
  the local evaluation, `uug = 0`, the cut face's geometry reset as for `isfix = 2`, the slab face of an `isfix`
  0/1 run not reset), plus the no-core controls and the left shapes with `isfixlb` 1, 2 and `isfixrb = 2`
  (`ixpt1 = -1`: the guarded cut `uug` lines, out of bounds only on a `--checkbounds` build; T301 review); 36 tests,
  each case a fresh process under a hard timeout (T226, T230),
  `tests/yldot/test_limiter_family_unit.py` `make_limiter_family.py`'s deck rules (T15),
  `tests/yldot/test_limiter_setup.py` the limiter (`islimon = 1`) setup on a generated toroidal annulus: it passes
  `sfsetnk` (the `iy = ny` closure), stops in `ueinit` with `tg` evolved at the limiter, and passes `ueinit` with `tg`
  off at `ix_lim`; each case a fresh process under a hard timeout, about 2 s (T225),
  `tests/yldot/test_model_dt.py` the time step `dtuse` of every row for `model_dt` 4-6, which no stored entry sets
  (T414, T425), and `tests/yldot/test_python_routines.py` calls `bbb.bouncon`, `bbb.resid` and `ppp.EvalDumpJac` from
  Python, whose `.v` declarations nothing else checks (T420); both in fresh processes.

## Serial old-vs-new bitwise check (required for Fortran, `.v` and `ppp/` changes)

Every PR that touches Fortran (`*.m`, `*.F90`, hand-written `*.f`), a `.v` file or `ppp/` must show that serial
results are **bitwise** unchanged against `v9-develop`, in the `--serial` build and in the default OpenMP build with
`ppp.OMPParallelJac = ppp.OMPParallelPandf1 = 0`. A suite that compares within tolerances cannot show this.

```bash
python tests/deterministic_omp/harness/serial_check.py \
    --base-python BASE_SERIAL/bin/python --new-python NEW_SERIAL/bin/python \
    --base-omp-python BASE_OMP/bin/python --new-omp-python NEW_OMP/bin/python --jobs 4 --out DIR
```

Four venvs: base and change, each built `--serial` and default, from clean committed trees (the tool does not
build). It runs reproducer presets and yldot family cases (`d_only`, `d_c`, `d_mols`, `ortho`, `slab_phi` and 21
settings variants of `d_only`/`d_mols`, the two drift decks among them; `--list`; AIUE-106) once per build in fresh
processes. Cases ending in `-itN` run N Newton iterations,
so `psetnk`, the ILU preconditioner, Krylov and the line search are covered. It compares every Jacobian, `sfscal`,
`suscal`, `yldot` and the `fnrm` sequence bit for bit.
- Exit 0: identical over the complete gate (both pairs, two different builds from clean committed trees with
  known sources, base on `origin/v9-develop`, `--cases all`).
- Exit 1: mismatch (the summary names the case and the first differing entry).
- Exit 2: harness error (a wrong build kind; same build, tree or clean commit; a record not on the serial path; an
  `-itN` case that did not iterate) or an incomplete gate (`RESULT: INCOMPLETE`; `--partial-ok` for a quick look).

The owner families (`large_dd2c`, `dnull_imp2`, `imp7`) run by name only, after
`fetch_data.py`. Paste the build lines and the `RESULT` line into the PR. Details:
`tests/deterministic_omp/README.md`.

## Fast iteration: subset while working, full matrix once

Builds and test matrices were the longest waits of epic AIUE-8 (one ticket 5.7 h, a cost study 2.1 h). While working:

- **Iterate on a subset**: one case (the reproducer preset or the one family case the change touches) at **two
  thread counts** (e.g. 1 and 4 for OpenMP work), and the one suite the change can affect.
- **Run the full matrix once**, at the end (`validate`, the serial bitwise check, the OpenMP flow), not after every
  edit. A failure there sends you back to the subset with the failing case added.
- **Prefer CI for heavy matrices**: push the branch and let `build-test-omp.yml` run its PR set (about 12 min on
  native `ubuntu-24.04`) instead of an emulated or many-thread local matrix; quote its result.
- **Reuse builds**: one base venv per build kind (`--serial`, default OpenMP) per branch point, built once from a clean
  committed `origin/v9-develop` tree and shared by the tickets based on it (read-only: never reinstall into it); each
  ticket worktree keeps its own venv for its own build and rebuilds only when its sources changed. Name base venvs by
  their commit, `uedge-wt/venvs/base-{serial,omp}-<sha>`, so a stale one is visible; build a new pair when
  `v9-develop` moves past it. Base worktrees `uedge-wt/base-<sha>` and their venvs are shared across sessions:
  closing a ticket never removes them; they go once `v9-develop` has moved on and no worktree is based on them.
  Install the test packages when a base venv is built (`pip install pytest pytest-xdist pytest-timeout h5py numpy
  setuptools`, the `test` extra without reinstalling UEDGE, as `init-project` does), so `-n auto` probes and
  `validate` run in it; installing test-only packages later is not a reinstall (AIUE-288, T43).
  Before building a base, look for its `BUILD.txt` and for a build still running in it (`ps`), so two sessions
  never build the same base at once (AIUE-161 and AIUE-181 built `base-1c3010e` together, and AIUE-161's close-out
  removed it while AIUE-181's `BUILD.txt` still named it). A build helper checks pip's exit status itself
  (`if ! pip install …; then echo FAILED; exit 1; fi`) and is never piped into `grep` or `tail` where its status is
  read. A build counts as done only when its `_build_info.json` (read as in `validate` step 1) shows the expected sha
  with `git_dirty` false (T299).
- **Compared builds use one install mode.** Builds whose results or logs are compared (base vs ticket venvs, the
  serial bitwise check, a build-log diff) must differ only in the source tree:
  - the same interpreter: create the venv with the Python named in the base venv's `pyvenv.cfg` (`home`/`version`;
    pyenv 3.13.12 so far), not whatever `python` resolves to;
  - the same build dependencies, installed in the venv (`forthon`, `numpy`, `setuptools`, `h5py`, at the versions
    `pip list` shows in the base venv), and `pip install -v --no-build-isolation .` (plus `-C
    "--build-option=--serial"` for the serial kind). Without `--no-build-isolation`, pip builds in an isolated
    environment with unpinned Forthon, numpy and setuptools. Put the venv's `bin` first on `PATH` (activate it, or
    `export PATH=<venv>/bin:$PATH` in the build script) even when calling `<venv>/bin/pip` directly: the build runs
    `Forthon3` from `PATH` (`Makefile.Forthon:8`), and otherwise picks up another Python's (seen: a pyenv 3.14 shim,
    `No module named 'setuptools'`);
  - the same `CC` (and `CFLAGS`) as the base venv was built with. On macOS the OpenMP build needs an OpenMP-capable
    compiler: a libomp clang (`CC=$(brew --prefix llvm)/bin/clang`) or `CC=gcc-15` (before AIUE-212 it also needs
    `CFLAGS="-std=gnu17 -Wno-error=incompatible-pointer-types"`, which built `base-omp-0480272`). Record the one used
    next to the base venv. The serial build has not needed a `CC` since AIUE-109 (62ac2b1).
- **Probing initialisation without a solve** (grid-change interpolation, `ueinit` checks): after the restore and the
  input changes, `bbb.ifexmain = 1; bbb.allocate(); bbb.ifexmain = 0; bbb.ueinit()`. A Python `allocate()`
  (`ifexmain = 0`) sets `nxold`/`nyold` to the current size, reallocates `Interp` and sets `isimesh = 1`
  (`bbb/odesetup.m:531-536`, AIUE-141). The next `ueinit` then copies the saved state as it is: a restore after the
  allocate is used for the current mesh, and the last `gridseq`'s old-mesh data are dropped. To interpolate after a
  same-mesh allocate (e.g. one made to set wall arrays), set `bbb.isimesh = 0` after it (owner, 2026-10-21). Without
  that, a mesh change with no restore stops with `variable nis=0, no saved solution for interp` (probed through
  `exmain`, nonog 8x4 → 16x8, AIUE-141; before AIUE-141 the recipe above stopped with `ERROR: ni <= 0`, d3dHsm
  8x4 → 16x8 in base-a8446eb-serial).
  Going through `exmain` instead runs the Newton solve (`itermx = 0` means nksol's default of 200 iterations,
  `svr/nksol.m:973`), and after a converged solve `gridseq` overwrites the `Interp` meshes.
- Raw outputs (logs, per-case tables, `.npz`/`.hdf5` dumps) go to `.claude/work/<KEY>/` or a scratch directory and
  are summarised in the ticket's record; they are never committed.
- **The OpenMP flow's output directory**: `tests/deterministic_omp/ci/run_omp_ci.sh` writes `./omp-ci-out/` (ignored by
  `.gitignore`) and refuses to start if it exists. Set `OMP_CI_OUT` to a new path in `.claude/work/<KEY>/` for each run,
  e.g. one for the base and one for the ticket build.

### Bisecting old commits on macOS

Every commit before AIUE-109 (62ac2b1) passes `-fopenmp` to the C compiler, even with `--serial` (which `setup.py` has
had since d32c88b, 2025-01), so Apple clang fails the link. With `CC=gcc-15`, gcc 15's C23 default makes the pointer
assignments in `bbb/exmain.c:71,71` hard errors on every commit before AIUE-212. Build each bisect step with

```bash
CC=gcc-15 CFLAGS="-std=gnu17 -Wno-error=incompatible-pointer-types" OMP_NUM_THREADS=1 \
    pip install -v --no-build-isolation .     # add -C "--build-option=--serial" from d32c88b on
```

(as a script file: the permission check refuses `VAR=… cmd` prefixes, `CLAUDE.md` → Gotchas). Mark a step whose build
fails `git bisect skip`; without these flags a whole range is skipped and the bisect stalls at "N revisions left".

## Retired suite (`pytests` branch)

The old regression suite lives on the fork's `origin/pytests` branch (last commit f695acd; v9's references and their
reasons in `V9_REFERENCE_CHANGES.md` there). It evaluated 157 cases from a stored, perturbed state and compared the
residual `fnrm` per equation against references at `rtol=1e-5`. Nothing in this repository runs it, and no skill or
agent names it since AIUE-108. Its last full run (serial build of `v9-develop` c82a515, 2026-10-21) gave 157 passed
(D_only 125, D+C 1, D_mols 27, slab_D_only 1, fulltests 3); AIUE-107 ran it once more, for the coverage comparison
(`-O0 --coverage`, 0745776, 2026-11-10; Coverage, below), also 157 passed, and retired it.

## Version-compatibility declarations and change-log entries (epic T159, T260)

The version-compatibility data of `src/uedge/compat/` (`python-layer.md` → Version-compatibility data) moves with
the code. A pull request that changes what a build exposes or defaults to adds the change-log entries for it, in the
same pull request, and its description carries two declaration lines. Two CI checks read them (epic §7.4): the
**data check** (T261: `tools/compat/check_defaults.py` in the `pull_request_target` workflow `compat-guard.yml`,
CI facts below, so `v9-develop`'s copy judges the pull request, as the reference guard does) and the
**build check** (T262: `compat-build-check.yml` builds the head and compares its values with the head's `dev.json`,
CI facts below). They become required in ruleset A only after the AI layer knows the lines
(Phase 4 order; the owner adds them, T262). Until they have merged, `code-review` §9 and `validate` step 3b check the same rules by hand.

**The two lines.** Each sits on a line of its own, as the reference guard's declarations do.

- `Models removed: none`, or `Models removed: C0251, C0252`, the ids of the pull request's new `model-removed`
  entries. Needed when the pull request changes a `*.m`, `*.F90`, `*.f`, `*.v` or `src/uedge/*.py` file, and every
  new `model-removed` entry is named on it. A model, selector value or routine deleted without any input changing
  shows in no snapshot: this line and the review are the only check.
- `Compat criteria: changed <justification>`. Needed when the pull request changes what the build check sees or how
  the checks judge: `src/uedge/compat/snapshot.py`, `src/uedge/compat/schema.py`,
  `src/uedge/compat/data/exclusions.json`, the build check's script, test and workflow (T262:
  `tests/compat/build_check.py`, `tests/compat/test_build_check.py`, `.github/workflows/compat-build-check.yml`),
  and the data check itself (`tools/compat/check_defaults.py`, `.github/workflows/compat-guard.yml`; review P3-m1;
  T261). Otherwise write `Compat criteria: unchanged` or leave the line out. Like `Default results: unchanged`, the `unchanged` form is for
  the reader; the checks look for `changed`.
- Write a keyword only at the start of its own declaration line. The reference guard strips list markers, `>` quotes
  and leading spaces before it matches a keyword (`declaration` in `tests/yldot/tools/check_reference_change.py`), so
  a quoted, listed or commented line that starts with one counts as the declaration; the PR template's comments
  avoid that.

**Which change needs which entry** (`src/uedge/compat/data/changes.json`, kinds of epic §7.2, required fields from
`CHANGE_KINDS` in `src/uedge/compat/schema.py`). Every entry has `id` (the last id plus one, never reused), `kind`,
`reason` (one line: why), `source` (`T<N>, PR #<n>`, the number added once the pull request exists) and `commit`
`null`: the squash commit does not exist before the merge, and a later change fills it. A backfill, an entry for a
change an earlier pull request made without one, names that pull request's commit instead, which the data check reads
(C0251-C0253: `api.avgz`, `api.avgz2`, `api.xno`, moved tracked → derived by B3, #194, 2f0c331a; T261). Write values as `dev.json`
writes them, a scalar or `{"fill": …, "shape": […]}` for an array. Copy `old` from the base's `dev.json` and `new`
from the regenerated one.

| The pull request … | Kind | Fields besides the common ones |
|---|---|---|
| changes an input's default (what `dev.json` records: after import, or after the reference allocation for a dynamic array) | `default-changed` | `var`, `old`, `new` |
| changes an input's type | `type-changed` | `var`, `old_type`, `old`, `new_type`, `new` |
| adds a tracked input | `added` | `var`, `neutral` (its default), `neutral_status` `presumed`; when its default changes results, `non-neutral` with `neutral` the value that keeps the old results and `default` its default |
| adds a Python-callable routine | `added` | `routine` alone (a routine has no neutral value) |
| removes an input | `removed` | `var`, `last_tags`, `neutral_then` (`last_tags`: `python-layer.md` → the Change log bullet) |
| deletes a model, a selector value or a routine | `model-removed` | `selected_by` (the settings that chose it, `[]` when none does; each item `pkg.name OP literal` or `pkg.name[i] OP literal`, T257's grammar), `routines`, `last_tags`, `archive` (a tag that still has it); named on `Models removed:` |
| moves a variable into or out of the tracked set (`exclusions.json`) | `reclassified` | `var`, `old_class`, `new_class`, `value_at_change`; with `Compat criteria: changed` |
| renames an input, same meaning | `renamed` | `old_name`, `new_name` |
| changes results with no input that restores them (a fix or reformulation in place) | `behaviour-changed` | `summary`, optional `yldot` (the pull request's `Default results: changed` declaration) |
| makes model B reproduce a removed model A | `equivalent` | `replaces`, `settings`, `tolerance`, `test` (the test's path) |

A new variable of an excluded class (an output, a workspace array) is listed in `exclusions.json` in the same pull
request, with `Compat criteria: changed` and no entry: nothing enters or leaves the tracked set, and `reclassified`
is for a name that had a class before (T261 settles it so).
The `behaviour-changed` row follows the seed (owner, T256: one entry per `Default results: changed` declaration that
covers a change to UEDGE); no snapshot shows such a change, so only review sees a missing one.

**What the data check enforces** (epic §7.4, criteria (a)-(h) of §11): (a) every changed default in `dev.json` has
a new entry of the right kind naming it, and (b) so does every added or removed tracked variable or routine; (c) no
tombstoned name or selector value reappears (read from the latest entry per name), and every new `selected_by`
item follows T257's selector grammar; (d) a change to `*.m`, `*.F90`,
`*.f`, `*.v` or `src/uedge/*.py` carries a `Models removed:` line, and every new `model-removed` entry is declared on
it; (e) existing entries are unchanged, except that an `unknown` field or a null `commit` may be filled, and ids
stay unique and consecutive; (f) a name that moves between `exclusions.json`'s classes and the tracked set has a
`reclassified` entry; (g) a change to the files of the Compat criteria bullet above carries `Compat criteria: changed` with a justification; (h) every new entry's id is appended to `dev.json`'s
`entries`. The build check fails when the built values differ from the head's `dev.json`, one line per
difference with the variable, the field and both values (`bbb.ftol value: built 1e-07, dev.json 1e-08`): a `.v`
default change needs `dev.json` regenerated.

**Adding an entry**, from the worktree root with any Python 3 (`schema.py` is stdlib-only and loaded by path, so no
`uedge` is imported; edit the entry before running):

```bash
python3 - <<'PY'
import importlib.util
spec = importlib.util.spec_from_file_location("compat_schema", "src/uedge/compat/schema.py")
s = importlib.util.module_from_spec(spec); spec.loader.exec_module(s)
ch_p, dev_p = "src/uedge/compat/data/changes.json", "src/uedge/compat/data/snapshots/dev.json"
ch, dev = s.load(ch_p), s.load(dev_p)
e = {"id": "C%04d" % (len(ch["entries"]) + 1), "kind": "default-changed", "var": "bbb.NAME",
     "old": 0, "new": 1, "commit": None, "reason": "WHY", "source": "TN, PR #n"}
ch["entries"].append(e); dev["entries"].append(e["id"])
s.validate_changes(ch)
open(ch_p, "w").write(s.dumps(ch)); open(dev_p, "w").write(s.dumps(dev))
print(e["id"])
PY
```

`schema.dumps` writes both files in their committed form (`dumps(load(f))` reproduces each byte for byte, probed at
2f0c331a). Then regenerate `dev.json` with the worktree's serial build (`validate` step 1's venv; the command is in
`python-layer.md` → the `dev.json` bullet; `--entries-from` keeps the list with the new id) and run `pytest
tests/compat`. The build check compares only `variables` and `packages` (`schema.COMPARED_KEYS`); the other keys
record the dumping build (the committed file came from the serial build in the `yldot-linux:24.04` image, whose
values equal macOS's, T253 finding F4), so a dump elsewhere also changes `build`, `platform` and `versions`: say so
in the pull request. Some tests pin the seeded log: `test_one_entry_per_change` and
`test_the_two_defaults_yaml_settings_are_explained` in `tests/compat/test_changes.py` expect one `default-changed`
entry for `bbb.isoldalbarea` with old 1, new 0 (probed: a new entry for it fails both), so a pull request that changes
such a name updates those tests with it. `test_the_behaviour_changed_entries` pins only the seed's
`behaviour-changed` entries (C0241-C0250, in commit order) and checks a later one by kind: a `summary`, a known
`reason`, `Default results: changed` in its `yldot`, its id in `dev.json`'s `entries` (T107-B4, T107 decision #28), so
a new entry needs no test edit (until T107-B4 it pinned the whole kind: T107-B0 met it only at validate, about 25 min
of history rewrite and rebuilds). Other pins still hold a whole kind: `test_the_owner_answers_leave_no_unknown_field`
expects exactly the `model-removed` entries of `bbb.pandf1`, `bbb.poteneq`, `bbb.rundt` and `ppp.Make2DChunks`
(`tests/compat/test_changes.py:124-125`), each with `owner T256` in its `source`,
so a new `model-removed` entry fails it. A plan that adds change-log entries of a kind greps `tests/compat` for the
kind's name (`grep -n '"<kind>"' tests/compat/*.py`, which also finds the tuple and dict forms), reads the hits that
test the committed `changes.json` (the `data` fixture; the rest are synthetic fixtures), and plans their update in the
same commit (T391). `git diff` of `dev.json` shows the intended variables, `counts` when the tracked set changes,
`entries`, and that metadata, nothing else.

**Running the data check locally** (`validate` step 3b): `v9-develop`'s copy, as CI runs it, from a detached base
worktree with the PR description in a file, as step 3 runs the reference guard; its arguments are those its
`--help` prints. How it reads each rule: CI facts → The compat data check in CI.

## CI facts / quirks

- **An AI-layer-only change runs no tests** (owner, 2026-10-28): `build-test-wheel.yml` and `build-test-omp.yml` have
  `paths-ignore` on `push` and `pull_request` with the process paths of `.claude/hooks/change_kind.py` (`PROCESS`:
  `CLAUDE.md`, `.mcp.json`, `.claude/**`, `.githooks/**`, `.github/workflows/claude-*.yml`), and `nightly-tests.yml`
  has them on `pull_request` together with `docs/**`, `doc/**` and `**/*.md` (AIUE-104); keep the four lists in
  step, and `PROCESS` in `tests/compat/build_check.py` (T262; `test_build_check.py` compares it with
  `change_kind.py` and `build-test-wheel.yml`). One product file in the change runs everything; tag pushes, the nightly schedule and dispatches are
  unaffected. Such a PR still gets `claude-context-drift.yml`, the reference guard, the compat data check and the
  compat build check, which reports success without building (T262). A required
  check whose workflow a path filter skips stays pending and blocks the merge, so the workflows meant to be
  required, `reference-guard.yml`, `compat-guard.yml` and `compat-build-check.yml`, have no path filter. `build-test-wheel.yml` runs nothing on the data tags
  (`tags-ignore: ["yldot-data-*"]`, with `branches: ["**"]` next to it, since a push filter with tags only would stop
  every branch push; T212).
- **The reference guard in CI** (AIUE-104, archived Confluence page 5111855): `.github/workflows/reference-guard.yml`, on
  `pull_request_target` (opened, synchronize, reopened, edited; any base branch), job name `reference guard` (the
  required-check context: rename it only together with the ruleset). GitHub takes a `pull_request_target` workflow
  and its checkout from the default branch (since 2025-12-08, GitHub changelog 2025-11-07), so `v9-develop`'s copy of
  the guard judges every PR, a stacked one too, and a PR that changes the guard or this workflow is judged by the
  old copy (its own change first runs on the next PR). The base's `tests/yldot/harness/manifest.py` validates the
  manifests too, so a PR whose manifests use a schema it adds fails the required check: the schema or guard change
  goes in a prerequisite PR, merged first (AIUE-257: PR #105's 471 combination-set entries failed, split into #107;
  T48). It fetches `refs/pull/<n>/head` as data (never checked out),
  passes the description as `PR_BODY` and `GH_TOKEN` through `env:` only, caps files at 200 MiB (`ulimit -f`), and
  runs `check --base <base sha> --head <head sha>`; its check run lands on the PR head commit. `[skip ci]` does not
  skip it (it skips `push`/`pull_request` only). `.github/CODEOWNERS` names the owner for `tests/yldot/`,
  `.github/workflows/` and itself, and (T261) the compat record's `snapshot.py`, `schema.py`, `data/`, the data check
  and its test. Owner decision D1 (2026-10-28), applied 2026-11-10: two rulesets on `v9-develop`.
  A (`v9-develop guard`) requires the `reference guard` check, with no bypass. B (`v9-develop code owners`) requires
  one approving review and code-owner review, and lets the admin role bypass it on a pull request. Every PR the owner
  opens, including those Claude opens through `gh`, merges only through that bypass, which GitHub records. B first had
  0 required approvals and then demanded nothing on the owner's own PRs (test PR #86: `CLEAN`, `reviewDecision`
  null), hence 1 (owner, 2026-11-10).
- **The compat data check in CI** (T261): `.github/workflows/compat-guard.yml`, on `pull_request_target` (opened,
  synchronize, reopened, edited; any base branch; no path filter), job `compat data check`. It mirrors the reference
  guard: the default branch's workflow and checkout judge, the PR head is fetched as data only, the description
  arrives as `PR_BODY` through `env:`, and `python -I tools/compat/check_defaults.py check --base <base sha> --head
  <head sha> --summary "$GITHUB_STEP_SUMMARY"` reads `dev.json`, `changes.json`, `exclusions.json` and the added tag
  snapshots at the merge base and the head with `git cat-file` (stdlib only; it loads its own tree's `schema.py`, so
  the head's documents validate with the base's schema, and a PR that needs a schema change ships it first, as the
  guard's manifests do). Its module docstring is the contract; rules (a)-(h) as in Version-compatibility
  declarations and change-log entries (above), read as follows: (a)(b) a `dev.json` difference is the one
  `seed_changes.diffs` computes (Python `==` on the loaded JSON, so a default moving `1` → `1.0` or `0.0` → `-0.0` is
  none) and is explained only by an entry the PR adds, with the base's value as `old` and the head's as `new`, matched
  by canonical JSON text (`0` is not `0.0`); `renamed` explains both names and `reclassified` a variable
  entering or leaving `dev.json`; a new tombstone of a name the head still holds fails; (c) "latest entry per name"
  counts only entries in the merge base's `dev.json` `entries` (the tip's history; a v8-only removal tombstones
  nothing on the tip), and a name is new when the merge base has it neither as a variable, a routine nor an excluded
  name; a tombstoned selector value is a `selected_by` item `pkg.name == literal` (or `=`; `pkg.name[i] == literal` for the
  element at Python index i of the C-order elements) of a `model-removed` entry, caught when the head's default
  satisfies the item as T257's `restore` reads it (any element without an index) where the merge base's did not;
  items with `!=`, `<`, `<=`, `>` or `>=` are listed as not checkable, and a selector value reused as a non-default
  option is not visible in data (review); every `selected_by` item of a new entry, or of an old one whose
  `selected_by` the PR changes (filling `unknown`), follows T257's grammar (`restore.parse_selector`: `pkg.name OP
  literal` or `pkg.name[i] OP literal`, OP one of `==` `!=` `<` `<=` `>` `>=` with a single `=` read as `==`, literal a
  number or a quoted string), else the check fails, since an item `restore` cannot read would count as selecting (T257
  review I1-m2; coordinator, 2026-12-04); a removed name re-added with its old meaning fails too (use a new name);
  (e) besides an `unknown` field, a null or absent `commit` may be filled, and filling `neutral_status` lets
  `neutral` and `default` change; (f) only a class move (`tracked` = a `dev.json` variable, or an excluded class)
  needs `reclassified`, with `old_class`, `new_class` and the tracked side's `value_at_change`; a backfill (the name
  already in `new_class` at the merge base, moved by an earlier pull request) names that move's commit in `commit`,
  and the check reads `dev.json` and `exclusions.json` at it and its first parent: it must be an ancestor of the merge
  base that moves the name `old_class` → `new_class`, with `value_at_change` the tracked side's value there, and no
  other entry may record the same move; a variable new to the
  build that goes straight into an excluded class needs no entry (nothing leaves or enters the tracked set), and
  basis, group, tags and rule-map edits and names dropped from the list need only `Compat criteria: changed` (notes
  list them); when the merge base's `dev.json` carried the SHA-256 of its `exclusions.json`, the head's must carry
  the head's (regenerated); (g) the triggers are `src/uedge/compat/snapshot.py`,
  `src/uedge/compat/schema.py`, `exclusions.json`, `tools/compat/check_defaults.py`, `compat-guard.yml` and
  `compat-build-check.yml` (T262 adds its test), and `Compat criteria: unchanged` is no declaration; (h) a new id
  listed by a tag snapshot the PR adds (a v8-line release; it must validate against this tree's schema and be `snapshots/<tag>.json`, directly in that directory, else it is an error) need not be in `dev.json`. Each missing entry prints its
  JSON skeleton with the next id. Exit 0 pass, 1 fail, 2 usage. Locally: `PR_BODY= python -I
  tools/compat/check_defaults.py check --base origin/v9-develop --head HEAD` (or `--body-file <file>`), from a
  `v9-develop` checkout as `validate` step 3b says. Replayed on B3's PR (#194, 36ee3057..2f0c331a, before the rule
  existed) it names the reclassification of `api.avgz`, `api.avgz2` and `api.xno` (tracked → derived) without
  `reclassified` entries and the missing declarations. T261 backfills the three as C0251-C0253 (commit 2f0c331a;
  owner, 2026-12-04): the replay still names them, as it reads B3's own head, and the check on T261's pull request
  notes the three backfills. Required once the owner adds it to ruleset A (next bullet). It runs only while the
  Actions policy below names `compat-guard.yml` (owner, 2026-12-04: policy 21615 names it). Tests: `tests/compat/test_check_defaults.py`
  (synthetic git repositories, a failing and a passing case per criterion, the head-code and stdlib-import checks,
  parity with `seed_changes` on the committed history).
- **The compat build check in CI** (T262): `.github/workflows/compat-build-check.yml`, on `pull_request` (opened,
  synchronize, reopened; any base branch; no path filter), job `compat build check` (the required-check context once
  ruleset A names it: rename it only together with the ruleset). It checks out the PR head commit (not the merge
  ref; epic §7.4 compares "the head's `dev.json`"), then `python -I tests/compat/build_check.py changed --base <base
  sha> --head <head sha>` decides: build unless every path from the merge base to the head is an AI-layer path (the
  `PROCESS` list of `change_kind.py` and of `build-test-wheel.yml`'s `paths-ignore`, kept equal by
  `test_build_check.py`; a superset of §7.4's product list, so a build input that list omits, such as
  `Makefile.Forthon` or a `.c` file, never skips the check). Build: Python 3.12 with the image's pins
  (`make_references.PINS`; the runner's gfortran is the image's GCC 13.3, CI run 47458097886), the serial wheel
  as `build-test-wheel.yml` builds it (111 s there), installed `--no-deps`; then `build_check.py compare` dumps it
  with the tree's `snapshot.py` and compares `schema.COMPARED_KEYS` with the head's `dev.json` (exit 1 on any
  difference, listed in the job log and the step summary with the fix). No build: the step summary says "success
  without building". A `changed` that writes no decision fails the job (step "Refuse a missing decision").
  `pull_request`, not `pull_request_target`, because it builds and runs the PR's own code (read-only token, no
  secrets); a PR can thus change this workflow or `build_check.py`, and the data check (base-run) requires `Compat
  criteria: changed` for them and for `test_build_check.py`. It needs no Actions policy: policy 21615 restricts
  only the workflows its `workflow_path` names to `pull_request_target`, so naming this file there would stop it.
  A head commit whose message holds `[skip ci]` skips `pull_request` runs, and a required check then stays pending:
  never use it on a PR into `v9-develop`. No `edited` trigger: a stacked PR retargeted without a push keeps the
  decision taken against its old base (the rebase after the parent's merge pushes and re-runs it). A PR whose head
  predates T262 lacks `tests/compat/build_check.py` and fails the check until rebased, so open PRs are rebased before
  the owner makes it required. Fields compare with Python `==`, as the data check's diffs do (`1` → `1.0` or `0.0` →
  `-0.0` is no difference). Locally: `python -I tests/compat/build_check.py compare` in a venv with
  the branch's build (`validate` step 3b's `test_committed_dev_json_is_this_build` is the same comparison).
  **Ruleset A** (`v9-develop guard`, id 26917223) requires `reference guard` (integration 15368, GitHub Actions);
  T262 hands the owner the change that adds `compat data check` and `compat build check` with the same
  integration, after both have run green on a real PR into `v9-develop` (`gh api
  repos/<owner>/<repo>/rulesets/26917223 --jq .rules` shows the list).
- **The coverage check in CI** (T358): `.github/workflows/coverage-check.yml` on `pull_request` (opened, synchronize,
  reopened, edited) with a path filter on `**.m`, `**.F90`, `**.f` and itself (owner, 2026-12-03, T358 (a)); it
  builds and runs the PR head (read-only token, the description through `env:` and a file only). Job `coverage
  plan` runs `impact.py coverage-plan` on the merge base of the head with the PR base; one `coverage (<shard>)` leg
  per shard (ubuntu-24.04, timeout 45 min) runs `impact.py coverage --families <shard's> --variants all --jobs
  $(nproc)` (exit 3 there is left to the merge; the plan and leg jobs install `forthon>=0.10.7` beside numpy and h5py,
  because `impact.py` reads the decks through `Forthon.interfaceparser` before any build, T358 run 47203664982; the jobs run Python 3.12, not 3.11, because the `--coverage` scratch venv installs `make_references.PINS`, whose numpy 2.5.4 needs Python >= 3.12; `gcov_executable` and `coverage.sh` take a gcov as GCC's by the Free Software Foundation copyright line in `--version` and no "LLVM", since Ubuntu's prints `gcov (Ubuntu 13.3.0-...)` with no "GCC", T358 run 47204526718); `coverage merge` runs `coverage-merge`, puts `coverage.md` in the
  step summary and fails on an untaken statement without an `Untaken` line (exit 3) or a leg that did not succeed.
  Not a required check (a path-filtered required check stays pending, above); the guard's required `Coverage:` line
  is the required half. A refactor's `Guard: none` with `Families: all` runs every family, one leg each (owner (c)).
  Run time per leg on the runner: *assumed* (no run yet; T344 S8 measured 0.53 job-s per run on an M4 Pro, d_c's
  1168 runs the largest leg), measured by the first run. The workflow runs the PR's own `impact.py`, and neither it
  nor the guard checks that a `deferred` `Untaken` line's owner acceptance exists: that stays the reviewer's check
  against the ticket record (Owner entry). The plan job takes `git merge-base HEAD <PR base sha>`, so a head
  without a common history with the base fails there (exit, no verdict), never passes.
- **The Actions policy the reference guard needs** (T360): since 2026-12-02 GitHub blocks `pull_request_target` in a
  public repository that has no Actions event policy of its own. From 2026-12-03 17:22 UTC every guard run ended in
  `startup_failure` until the owner added policy 21615 the same day: name "Reference guard runs on
  pull_request_target." (Settings → Actions → Policies), enforcement Active, target workflow
  `.github/workflows/reference-guard.yml`, rule Restrict events with `pull_request_target` alone. The guard keeps
  `pull_request_target` rather than `pull_request` because `v9-develop`'s copy of the guard judges the PR (a PR cannot
  change the rule that judges it) and the PR's code is never checked out or run (GitHub's guidance for this trigger).
  Check it with `gh api -H "X-GitHub-Api-Version: 2026-03-10" repos/<owner>/<repo>/actions/policies` (lists id, name
  and enforcement; the list omits conditions and rules), then `gh api -H "X-GitHub-Api-Version: 2026-03-10"
  repos/<owner>/<repo>/actions/policies/<id>` for `conditions.workflow_path.include` and the
  `restrict_action_events` rule's `allowed_events` (probed 2026-12-03 on holm10/UEDGE_v9_dev; works without the
  header too). **Symptom:** a guard run in `startup_failure` (GitHub shows only "likely a workflow file issue", the
  run cannot be re-run, the REST API gives no reason) means the policy is missing, inactive or does not name the
  workflow file; after fixing it, edit the PR description to trigger a new run. **Setup step:** a fork, a fresh
  repository or a transfer sets this policy up together with rulesets A and B above (owner, 2026-12-03, T361 Q2 (a)).
- **The yldot nightly tier** (AIUE-104): `.github/workflows/nightly-tests.yml` on `schedule` (04:43 UTC, default
  branch), `pull_request` (path filter above) and `workflow_dispatch`. It builds the serial wheel as
  `build-test-wheel.yml` does and runs `pytest tests/yldot -n auto --dist worksteal -m nightly --yldot-shard <shard>
  --timeout 1800` per shard; large_dd2c and dnull_imp2 run as two legs with complementary `-k` expressions
  (`locality-gip`: 11 locality tests; `rest`: the other 970 and 967), imp7 as five (`locality-g` 5, `locality-ip` 6,
  `locality-u` 4, `locality-en` 5 incl. the base test, `rest` 961), sf105_imp6 as five (T21; owner, 2026-11-29:
  `locality-gp` 8, `locality-iu` 7, `locality-en-rates` 21 (the other 5 locality tests incl. the base test and the
  16 rate-file parts), `inert` 544, `rest` 420; counts by `--collect-only` under a manifest naming its release assets,
  which makes its variant tests nightly, `tests/yldot/test_variants.py:53-57`; its rest leg as one would take about
  80-115 min on CI, estimated from local junit times and dnull_imp2's Mac-to-CI ratio, measured with the deck's
  earlier `premeth = "banded"`, whose children were about five times slower; first CI run with `"ilut"`, 46303795886
  at 251e9d7c, pytest wall: `locality-gp` 24.5 min and `locality-iu` 22.3 on a Xeon 6975P-C, `locality-en-rates`
  19.6 on an EPYC 9V45, `inert` 5.4 on a Xeon 8573C, `rest` 3.5 on a 6975P-C; its slowest test 730 s,
  `methp=44` on a 6975P-C, about 985 s on a 7763 at 1.35x, 1.8x under `--timeout 1800`; the whole run 40 min, set by
  imp7's `locality-ip`, whose slowest test took 1448 s on a 7763), 22 legs in all (8 shards as
  one leg; 17 before T21, run 46231730737; 23 with dnbot_d's one leg, T14; 25 with slab_fixlb2's and slab_fixlb1's,
  one leg each, T16; 26 with limiter_d's one leg, T15: 974 nightly items, 6.3 min at `-n 4` worksteal on an M4 Pro
  with v39, slowest test 5.6 s; 28 with slab_fixrb2's and slab_fixrb1's, one leg each, T236: 39 nightly items each,
  as their twins' (`--collect-only -m nightly --yldot-shard`); 33 with sf75_imp6's five, T237, the same `-k` expressions
  as sf105_imp6's (owner, 2026-11-30; its mirror at the same cost): 1000 nightly items in legs of 8, 7, 21, 542 and
  422 with v42, sf105_imp6's 1000 as 8, 7, 21, 544 and 420; 43 with the five INGRID snowflake families' two each
  (locality, rest), T300 (owner, 2026-11-30, D5; about 0.4x sf75_imp6's cost each); `tests/yldot/tools/shards.py`
  lists them). `common` has
  no nightly test, and its exit 5 is accepted (a family shard's is not). `--dist worksteal` is needed: xdist's
  default schedule first hands each worker a run of consecutive tests, which put all 20 imp7 locality tests (6-7 min
  each) on one worker (imp7 shard, macOS arm64 `-n 4`, 2026-10-28: 7303 s with `load`, 2314 s with `worksteal`).
  Budget: ≤ 60 min wall (PRD §7.9). A locality test's time on the 4-core runner varies with the runner's hardware:
  large_dd2c 740 s then 450 s, dnull_imp2 490 s then 600 s, imp7 850-900 s then 1255-1267 s (runs 42718886354 and
  42739703331, 2026-11-09/10: 72 min with large_dd2c as one leg, 63.7 min with imp7 as two legs of 3 rounds each),
  hence the splits. With 15 legs (2026-11-10, before the families added since) the run took 41.7 min (run 42747608872, slowest leg imp7/locality-ip 39.6 min).
  dnbot_d (T14) runs as one leg: its 994 nightly items took 8.3 min at `-n 4` worksteal on macOS arm64 (31.4
  worker-min, locality 20.3; its locality tests 3.7× cheaper than dnull_imp2's), about 20 min on CI by dnull_imp2's
  Mac-to-EPYC 7763 ratio (2.8 for locality, 216 s vs about 600 s, run 46269049848); 15.8 min on its first CI run
  (nightly run 46324584307, 2026-11-29, Intel Xeon 6975P-C; T283; `../uedge-wt/data/T14/leg-timing/`).
  Each leg logs its runner's CPU model: that run drew six (AMD EPYC 7763, 9V74, 9V45; Intel Xeon 8370C, 8573C,
  6973P-C), and the slowest test, imp7 `methi=44` at 1488 s on a Xeon 8370C, is only 1.2× under `--timeout 1800`
  (owner: keep 1800, 2026-11-10; a timeout goes back to the owner).
- `build-test-wheel.yml` runs the yldot PR tier (AIUE-103; owner, 2026-10-25, archived Confluence page 5308442): `build-serial`
  builds the `--serial` wheel once (`pip wheel`, Python 3.11, `numpy==1.26.4`, `runs-on: ubuntu-24.04`, not the
  AIUE-98 image: D1) and lists the shards with `tests/yldot/tools/shards.py`; nine `yldot-pr-tier` legs (one per family plus
  `common`, 4 vCPU each) install the wheel with the `test` extra, restore `tests/yldot/.data` from `actions/cache`
  keyed by the manifests, run `tests/yldot/tools/fetch_data.py` (D2: it re-hashes every cached file) and
  `pytest tests/yldot -n auto -m "not nightly" --yldot-shard <shard>` (D3). The references are built in the pinned Linux
  image (`tests/yldot/linux/`), so the tier passes by tolerance, not bit for bit. It does not exercise
  OpenMP. The wheel jobs run only on a tag push (not `yldot-data-*`) or a `workflow_dispatch`, never on a branch push
  or a PR, and start alongside the tier without waiting for it (owner, 2026-12-02, T212; replaces D5): one build per
  tag. On a tag push `release_wheels` (the only job with `contents: write`) attaches the gathered wheels to a draft
  release of that tag, creating it or replacing its files (`--clobber`, a re-run after failed legs), and fails when
  the tag's release is already published: releases here are immutable, so push the tag, then publish the draft CI
  made (a release published from the web UI with a new tag cannot take them; the wheels stay in `all_wheels`). A
  partial set is attached as built. A dispatch on a tag builds but attaches nothing. `gather_wheels` takes only the `cibw-*` artifacts, and runs whenever `build_wheels` ran (`!cancelled()`), so a
  failed leg, or one GitHub cancels for lack of runners, costs only its own wheels. The `macos-15` (arm64) pool cancels legs unstarted
  for lack of runners ("not acquired by Runner … after multiple attempts"): in T212's dispatch (run 47130157202)
  attempt 1 cancelled 5 of the 6 arm64 legs, and `gh run rerun --failed` (attempt 2) built 3 of them, leaving cp311
  and cp313 out (16 of 18 legs; owner, 2026-12-03; probed with `gh run view 47130157202 --attempt <n> --json jobs`).
  An acceptance that needs every arm64 leg plans a rerun round (T364). `build_wheels` (T145; owner,
  2026-11-26) runs `pypa/cibuildwheel@v4.3.5` on `ubuntu-24.04` (manylinux_2_28 x86_64, no musllinux), `macos-15`
  (arm64) and `macos-15-intel`, for cp310–cp315: cibuildwheel v4 builds no cp38, and `import uedge` fails on Python
  3.9 (`src/uedge/__init__.py:113`, a `str | None` default argument; run 45860025768). It builds without isolation
  (`CIBW_BUILD_FRONTEND: "pip; args: --no-build-isolation"`, deps from `before_build`), because `pyproject.toml`'s
  `[build-system] requires` lists `h5py`, whose source build needs libhdf5 (it broke cp39–cp311 in run 45641249059).
  Each wheel gets an import smoke test, except cp315 (`CIBW_TEST_SKIP`: h5py 3.16.0 has no cp315 wheel). macOS uses
  `gfortran-14`, `llvm@18` clang and Homebrew `libomp` with `MACOSX_DEPLOYMENT_TARGET=15.0`. A manylinux wheel builds
  without readline (`setup.py:143-149`'s check finds none in the image: T145's local manylinux_2_28 aarch64 probe;
  the CI x86_64 log does not show it). GitHub's macos-15 arm64 pool
  was short of runners on 2026-11-26: six of seven arm64 legs were cancelled twice, "not acquired by Runner of type
  hosted even after multiple attempts" (run 45860025768); `gh run rerun <id> --failed` retries them.
- `.github/workflows/build-test-omp.yml` (AIUE-57) tests the OpenMP paths: it builds the default OpenMP build
  (`pip install -v .`, Python 3.11, `numpy==1.26.4`; no `LDFLAGS` since AIUE-64) and runs
  `tests/deterministic_omp/ci/run_omp_ci.sh`: harness and CI unit tests, a smoke test, the common-block check
  (`tests/deterministic_omp/ci/common_check.py`), the OpenMP test flow, the C1 bound
  (`tests/deterministic_omp/ci/jac_bound.py`) and `tests/deterministic_omp/ci/report.py`
  (`tests/deterministic_omp/README.md`, "CI"). Triggers: `pull_request`, `push` to `v9-develop`/`main` only, and a
  nightly `schedule` (default branch only). PR set: `tebox1` (2, 4 threads, K=3, `jac`, one evaluation),
  `tebox` (2, 4 threads, K=5, both arms, `--itermx 3`), both Te-box flows with `OMPJacMinChunkLen=1` (25 chunks),
  `up1` (4 threads, K=3, `jac`, one evaluation) and `full` (2, 4 threads, K=2, `jac`, `--itermx 3`); nightly:
  `--all` one evaluation K=2, Te box 25 chunks at 2/4/8 threads, and `--all` `--itermx 3` K=3. Gate: the `jac` arm,
  bitwise, plus the C1 bound on the scaled `post_exmain` Jacobian and the common-block check; `jacrhs` is
  report-only (epic AIUE-70), and so is the last step, `tests/deterministic_omp/ci/limiter_chunks.py` (T415: the
  OpenMP RHS of a limiter case; never in the exit code). `OMP_CI_JAC_TOLERANCE` (≤ 1e-6, empty in the workflow) is a tolerance mode for macOS
  replays. Merges with or after `bugfix/v9-openmp-determinism-fix`, once its first native PR run is green within
  20 min. Same steps locally: `PYTHON=<omp venv python> tests/deterministic_omp/ci/run_omp_ci.sh pr`; in the Ubuntu
  image: `tests/deterministic_omp/linux/run_ci_replay.sh`.
- `.github/workflows/regenerate-references.yml` (AIUE-98) makes the yldot data releases: `workflow_dispatch` only
  (inputs `from_commit`, `families`, `mode` sweep/only/locality-only/prune/rename/defaults-only (prune and rename,
  AIUE-95; sweep, only and rename run the audit, so `generate.sh` builds twice), `only`, `rename` (OLD=NEW pairs),
  `publish`, `expect_ref`,
  `note`, `cpu`: a case-insensitive `grep -E` pattern, default empty, any CPU (`intel` before AIUE-211); `generate`'s first
  step logs the runner's CPU model and stops unless it matches. **Dispatch imp7 alone** for a sweep; it then needs no
  CPU filter (T19): a dispatch of one family evaluates it `--jobs` children at a time (`_child`'s default, the
  runner's CPU count). imp7's full sweep at f50cc892 on 4-CPU, 15-GB runners took 134 min of `Generate` step (audit
  included) on an AMD 9V74 (24811 s in children, run 44805212424) and 116 min on an Intel 6975P-C (21075 s, run
  44804949896), of the job's 350; a 7763 or 8370C is not measured for the full sweep (a 7763 ran imp7's defaults only,
  run 44801810554). Before T19 that sweep was one process: 3.3-4 h on an AMD 9V45 or Intel 6973P-C (11697 s of child
  wall on a 9V45, run 40617746891) and an estimated 6-7 h on a 7763, 9V74 or 8370C, so it needed `cpu: "9V45|6973P"`
  and a manual re-dispatch after each refusal (AIUE-211, AIUE-239). The filter stays a test device, e.g. to force a
  slow runner. `gh run view --log` has no CPU line until
  the job ends (T39). While a run is in progress, `gh run view --log` (and `--log-failed`) refuses ("run … is still in
  progress"). A job of that run that has finished is read with `gh api --allow-escape-sequences
  repos/holm10/UEDGE_v9_dev/actions/jobs/<job id>/logs > <file>` (job ids from `gh run view <run> --repo
  holm10/UEDGE_v9_dev --json jobs`; without the flag gh refuses the log's escape sequences, so write it to a file); a
  job still running gives `HTTP 404` until it ends (probed 2026-11-28 on run 46194001497; T145, T178; T218). Several families in one dispatch still run one process each, N families at a time, so an
  owner family that shares a job runs its evaluations one after another, at the pre-T19 cost. An `--only` dispatch
  re-runs each owner
  family's default and its stored variant locality patterns (only `--prune` and `--rename` copy them,
  `tests/yldot/tools/make_references.py:797`), so run
  42760918518 (`--only bbb.newapi` on d_c, large_dd2c and imp7, AMD EPYC 7763) spent 9315 s in large_dd2c's children
  and 18549 s in imp7's (22 evaluations each) and took 316 of the 350 minutes: dispatch imp7 alone, where its
  locality runs also go `--jobs` at a time (AIUE-242, T19), three
  jobs on `ubuntu-24.04`. A dispatch from a ticket branch therefore needs its (draft) PR open first (T17's run
  46058486850 was refused, T219). It generates from the branch's remote tip, so `git ls-remote origin <branch>`
  shows the validated local tip before the dispatch (T16). Auto mode refuses a publishing dispatch for an agent; the
  agent hands the owner the exact command (`execute` 2e; T306). `gate` refuses a publish unless the dispatched commit is the head of an open PR into
  `v9-develop` or in it, tip or earlier (`release_data.py --gate`; PRD §7.3's "v9-develop itself" read as its
  history), and `from_commit` is empty or that commit. A dispatch runs the dispatched branch's own copy of the
  workflow and of `release_data.py`, so the gate catches mistakes, not a branch that edits it: the owner's approval in
  `yldot-data` is the control, and the approver reads the run's diff of `.github/` and `tests/yldot/tools/` first. `generate` (350 min) runs
  `make_references.py generate` in `yldot-linux:24.04`, pulled from `ghcr.io/holm10/yldot-linux` by its digest
  `sha256:2f833938…` with Docker's containerd image store, so `.Id` is the digest the manifests' `runner_image`
  records, and fails on any other id (owner D1: never rebuilt in CI, a rebuild on 2026-10-25 gave another id and a
  drifted unpinned `zlib1g`); with publish `--release <provisional> --write`, with `expect_ref` it compares each
  `references/<f>.h5`'s SHA-256 with that ref's manifests (a reproduction check). `publish` runs in the environment
  `yldot-data` (required reviewer the epic owner, self-review allowed, branches `v9-develop`, `feature/v9-*`,
  `bugfix/v9-*`) and the concurrency group `yldot-data-release` (one running and one pending: a third queued publish
  cancels the pending one; N follows the order in which publish jobs enter the group, not the dispatch order: in
  AIUE-98's A4 the second dispatch generated first and got v11, the first was renumbered to v12), runs `release_data.py --generated --renumber --publish` and uploads the renumbered
  manifests as the artifact `yldot-manifests-<tag>`, which the developer commits as a data-only commit (owner D2: the
  workflow never pushes; a `GITHUB_TOKEN` push runs no CI). The only `contents: write` in `.github/workflows/`.
  While a publishing run's `publish` waits for the owner, run the ticket's data checks on its `yldot-generated`
  artifact: copy `tests/yldot/references/*.manifest.json` to a scratch directory and lay the artifact's manifests over
  them (it holds only the families the run regenerated, `.github/workflows/regenerate-references.yml:214-227`), then
  check that set, so the owner approves knowing the result; a wrong release is immutable and uses its N (AIUE-239,
  T38). The `--checkbounds` audit (modes sweep, only and rename) leaves its result in the run's artifact
  `yldot-generate-logs` (`.github/workflows/regenerate-references.yml:232`: `build-audit.log` and
  `audit/<family>.audit.json`): its `findings` (owner problems, such as a default that fails under the audit) must be
  empty or explained, and its `failed` (every variant whose audit run failed: INVALID `bounds-check:` on a runtime
  error, a finding when the serial build classifies it other than INVALID) is checked against the plan's expected set
  (`tests/yldot/tools/make_references.py:614`; T178, T187). To run the suite against a `yldot-generated` artifact
  before its publish (a local preview): first run `fetch_data.py` with the installed manifests, since a family whose
  manifest has no release is skipped whole, its unchanged `families/<f>/*.h5` assets too
  (`tests/yldot/tools/fetch_data.py:145`; T23: `test_sensitive[large_dd2c-set:lg-pfphi1]` errored on a clone that had
  never fetched large_dd2c; T199). Then write each regenerated family's manifest with `release` set to null through
  `harness.manifest` (`mf.loads`, then `mf.dumps`; `json.load` plus `validate` fails on the encoded values), and
  replace each of its `references/<f>.h5` symlinks by a copy of the artifact's file. `rm` the link first: a `cp` onto
  it writes through into `.data/<tag>/` and overwrites the cached release (probed 2026-11-28); if that happened,
  delete the overwritten `.data/<tag>/` file and re-run `fetch_data.py`, which otherwise refuses it. `fetch_data.py` skips a
  manifest without a release (`tests/yldot/tools/fetch_data.py:23`), so the copies stay. A preview fails two
  `release is not None` asserts by construction (`tests/yldot/test_make_references_unit.py:417`,
  `tests/yldot/test_variant_tolerances_unit.py:582`; T23's PR tier otherwise passed, 9294 tests). The same preview
  is where the mutation matrix runs before a publish (`execute` 2e; T199). Afterwards restore the
  manifests from git, remove the copies and re-link with `fetch_data.py` (T20's script `task5.sh`, kept in
  `../uedge-wt/data/T20/work/`). T20 measured, on macOS arm64 for the five small families, about 9 min of generate for
  a rename dispatch, about 17 min for an `--only` of 25 entries, and 16 s for a `coverage.sh new` restricted to 41 tests
  (T223). Push nothing to a PR branch between a publishing dispatch and the end of its `publish` job: `--gate` publishes
  only a commit in `v9-develop` or the current head of an open PR, so a new push refuses the dispatched commit
  (`tests/yldot/tools/release_data.py:168`), and a refused publish needs a new dispatch from the new head (AIUE-257:
  run 43377154953's publish was refused; the re-dispatch 43451194928 and a second approval added about 1.5 h; T46).
  A new owner family's first release is the two-step bootstrap (owner, 2026-11-29, T21 Q3; T14, T237, T300; steps in
  `plan-feature` Phase 2 step 6): an assets-only manifest (the family's files, release vN, no reference) is
  committed and the owner publishes vN by hand with `release_data.py`, then the sweep is dispatched (vN+1) and its
  data commit made. Until the data commit, the tests that read the family's stored data fail by design: in the PR
  tier `test_manifest_inventory[<f>]`, `test_rate_files_read[<f>]`, `test_owner_family_must_be_complete` and
  `test_locality_everywhere` (the last two in `common`), and 17 of the family's 18 nightly items under that manifest,
  the 16 `test_rate_files_read_all[<f>-*]` parts and `test_locality[<f>]` (T14).
- There are no CI commit tags. The `check-requests` job that read `@notest`/`@nowheel` was never wired to any job
  (no `outputs:`) and was removed with its tags (T145; owner, 2026-11-26).
- There is no BASIS CI. `build-basis.yml` was removed (AIUE-178, owner 2026-10-23): its `fusionbillm/basisuedge` image
  built LLNL/UEDGE's branch of the same name, never the fork (LLNL `master` for a branch upstream lacks; on
  `v9-develop`, LLNL's `v9-develop`, which fails in BASIS make on `bbb.pack`). A `#@nobasis` tag has no effect.
- `claude-review.yml` runs `/code-review` only on a trusted contributor's `@claude-review` comment on a PR (owner, 2026-11-24).
