# Jacobian locality: couplings outside the Jacobian window

A catalogue of the places where UEDGE's residual depends on cells **outside the window** that the Jacobian's local
evaluation recomputes, so the finite-difference Jacobian misses or misstates that coupling. It belongs to no ticket:
add an entry whenever a locality check, a probe or a review finds a new one (what is missed, where, when active, the
evidence, whether it was investigated and what was decided, with who decided it). This module is the only live copy.
It was moved here from the Confluence page `Non-local stencils: couplings outside the Jacobian window` (SD space, page
17661953, started 2026-10-26 from the locality data of AIUE-100 and AIUE-101), which is a frozen archive copy as of
2026-11-18 (owner, tracker #5). Code citations re-checked at f09c7888.

## How the window works

- **Building the Jacobian.** `jac_calc` builds it column by column (`bbb/oderhs.m:1182-1316`): it perturbs one
  variable of cell (xc, yc) by `dyl = del·(|y| + dylconst/suscal)` (`bbb/oderhs.m:1244`) and calls
  `pandf(xc, yc, ...)`, which evaluates the residual only on a window around the cell.
- **Window bounds.** `initialize_ranges` (`bbb/pandf.m:31-254`) sets them (`bbb/pandf.m:67-80`): poloidal
  `xc − xlinc` .. `xc + xrinc`, radial `yc ± yinc`; defaults `xlinc = 2`, `xrinc = 1`, `yinc = 2`
  (`bbb/bbb.v:1243-1245`).
- **Near the core boundary.** With `isjaccorall = 1` (default, `bbb/bbb.v:1246`), a column with `yc − yinc ≤ 0` uses
  the **whole** ix range (`bbb/pandf.m:53-66`), because the integrated core-flux boundary condition couples every ix
  there.
- **What can go wrong.** Any term whose stencil reaches beyond the window misses part of the coupling, and so does any
  term computed over a narrower range than the window inside `pandf`. Newton still converges if the miss is small, but
  the Jacobian is not exact there.

## How a missed coupling is found: the locality check

- For a perturbed column, the full evaluation's change Δfull is compared with the windowed one's Δlocal; the mismatch
  d = Δfull − Δlocal scores |d| / (tol_r + rtol·|Δfull|), its size in units of that row's round-off tolerance. A real
  missed coupling's score grows in proportion to δ.
- At δ = 1e-6 (the suite's setting), entries above M_loc = 100 form the asserted pattern; 1-100 is an unasserted band.
  The planted range mutations score 1.2e4 to 2e7.
- Code: `tests/yldot/harness/locality.py`; per-family causes in `tests/yldot/families/<family>/family.toml` under
  `[locality.causes]`; the stored patterns from `yldot-data-v4` on, every variant's from v13 (`Store.locality_pattern`;
  `testing.md`).

Labels: `ti[1](2,3)` = equation, Fortran species, cell (ix, iy); "dix +2" = the affected row is 2 cells right of the
perturbed cell.

## Catalogue

1. **`isnonog = 1`: neutral heat-conductivity 4-point average in `feixy` (ti two cells right).** The `ti` residual at
   dix +2 (diy −1..+1) responds to `ni` (ion and inertial-atom slots) and `ti` at the perturbed cell. Where:
   `bbb/pandf_plasma_energy.m:529-530`, `cftiexclg*cfneut*cfneutsor_ei*0.25*(hcyn(ix,iy)+hcyn(ix,iy1)+hcyn(ix2,iy)+hcyn(ix4,iy1))`:
   the `hcyn(ix4,iy1)` corner reaches ix − 1, so `feix(ix)` depends on ix − 1 and `resei(ix+1)`
   (`bbb/pandf_plasma_energy.m:1285-1287`) on a cell one beyond `xrinc`; the code says so
   (`bbb/pandf_plasma_energy.m:511-512`). Active with `com.isnonog = 1` and `cfneutsor_ei`, `cftiexclg` nonzero.
   Largest score at δ = 1e-6: d_only, d_mols, d_c 15 (all in the band); large_dd2c 87; dnull_imp2 5.5e3 (136 above
   M_loc); imp7 2.4e3 (41). Every entry above M_loc in the owner families has this signature (AIUE-101); ortho and
   slab_phi (`isnonog = 0`) show none. Investigated (AIUE-100 D2: probe chain `feixy` → `feix` → `resei`; with
   `cfneutsor_ei = 0` or `cftiexclg = 0` every column is bit-identical). **By design** (owner, 2026-10-22, AIUE-100
   D2): stored and asserted as the expected pattern; entries near M_loc are accepted as this signature (owner,
   2026-10-25, AIUE-101). **Covered on the YOLO line (T478):** `xrinc_jac` (item 8) also gives `jac_calc` `xrinc = 2`
   while `isnonog = 1`, `isupgon(1) = 1` and `cftiexclg·cfneut·cfneutsor_ei` is nonzero; `isxrincauto = 0` turns
   every such widening off. The reach is not the `hcyn(ix4,iy1)` corner named above (`ix4 = ixp1(ix,iy1)`) but `hcyn`
   itself: its non-orthogonal y-face values (`interptg`'s `fxm` term, `bbb/convert.m:688-693`) read `ixm1`. Stored
   Jacobian against the full evaluation (jaccheck, every column, entries above 1e-6): input_example 12 → 0,
   standin_dnull_imp2 11,179 → 0. Cost on standin_dnull_imp2's ramp step (10 Newton iterations): Jacobian 47.0 →
   49.1 s, Krylov iterations 638 → 492, final fnrm 0.36 → 0.097; nnz 1,388,529 → 1,416,275 of `nnzmx` 1,622,880.
   A YOLO-line choice against the owner's "by design": it widens by default; `tests/yldot`'s locality harness still
   evaluates with `bbb.xrinc` and still sees the pattern.
2. **`isimpon = 6, 7` with the potential on: the plate-face electron friction in the te row of a plate cell (bug
   T291, fixed in T107-B1).** Before the fix, the `te` row of a plate cell (`ixlb+1`, `ixrb`) responds to `ni` and `te` one cell further in (`ixlb+2`,
   `ixrb−1`, dix ∓1) and, where the plate-face current is saturated, to `phi` (and `ni`, `te`) at iy ±1. The cells
   are inside the window, but one array on the path is recomputed over a narrower range:
   - `fqp` at a plate face is extrapolated from the next face, `bbb/pandf_potencur.m:504-510` (left: `pre` and `te` at
     `ixlb+2`) and `bbb/pandf_potencur.m:531-537` (right: cell `ixrb−1`), and limited by the saturation current
     (`bbb/pandf_potencur.m:512-524`, `bbb/pandf_potencur.m:540-552`). With `isfdiax ≠ 0` (default 0) the saturation
     current `fqpsatlb`/`fqpsatrb` holds `v2ce`, which brings in `phi` at iy ±1, and the diamagnetic plate flux
     `fdiaxlb`/`fdiaxrb` (`gpey` at iy and iy − 1, `bbb/pandf_potencur.m:1151-1163`), which brings in `ni` and `te`
     at iy ±1;
   - `mombalni` (`up_cf_mombalni`) puts it into the plate-face friction, `frice = −0.71·flxlimf·den·gradt + cfnetap·qe·netap·fqp/sx`
     (`bbb/pandf_plasma_momentum.m:1931-1932`), and the friction part of Q_e in `seec` of the plate cell averages
     `frice` over the cell's two faces (`bbb/pandf_plasma_continuity.m:928-932`);
   - `fqp` is recomputed over the window, but in a local evaluation `calc_friction`'s face list holds only the faces
     `ixm1(xc,yc)` and `xc` on row `yc` (`bbb/pandf_plasma_momentum.m:1145-1159`, the force balance `up_cf_mombalni`
     per face; `ixs1 = ixf6 = xc`, `iys1 = iyf6 = yc`, `bbb/pandf.m:178-194`), and `jacobian_reset` restores those two faces (`bbb/pandf_jacobian.m:126-215`). The
     plate-face `frice` keeps its unperturbed value.

   Active with `isimpon = 6` or `7` (not 5: `mombal` sets `fqp` itself and `calc_fqp2` is skipped) and
   `isphion + isphiofft = 1` (`calc_fqp1`/`calc_fqp2`, stages 10-11, `bbb/pandf_ifc.m:94,96`) at every plate with `ixmnbcl`/`ixmxbcl = 1`, whatever
   the geometry, as long as `cfnetap` and `frfqpn` are nonzero (both 1 by default); the iy ±1 part needs
   `isfdiax ≠ 0` too (sf105_imp6, large_dd2c and imp7 set 1). Stored default entries at δ = 1e-6 in te plate rows:
   sf105_imp6 81 of 326, 2 above M_loc (`te(59,14) → te(58,14)` 646 and `ni(59,14) → te(58,14)` 357, half 2's left
   plate, `ixlb(2) = 57`; the band holds `phi(0-1,11/13) → te(1,12)` 40-41, `fqp(0,12)` at the saturation limit);
   large_dd2c 35 of 184, all in the band
   (largest `te[1](2,1) → te[1](1,1)` 29.8 with the synthetic rate files, `yldot-data-v26`, T169; 38 with the real
   tables); imp7 none at δ = 1e-6. Earlier counts, not re-attributed one by one: large_dd2c 13 of 44 asserted entries
   at δ = 1e-5 and about 18 % of the 887 entries above 1 on the full grid at δ = 1e-6; imp7 3-17 entries from
   δ = 1e-5 (AIUE-101, real tables). **Investigated** (T250, 2026-11-29, probes in `../uedge-wt/data/T250/`, serial
   -O3 macOS build of 99d67398): on column `te(59,14)` the miss predicted from Δ`frice(57,14)` through `seec(58,14)`
   equals the full − local `resee(58,14)` (1.594e-05); with `cfnetap = 0` every te plate-row mismatch is exactly 0
   on the columns of the stored te plate-row entries (`ni` at ion slot 1): sf105_imp6 113 in 69 columns, |d|/|Δfull|
   up to 0.145 with it on; large_dd2c 42 in 33 columns, up to 0.656; imp7 at both plates on sample columns. Earlier
   recorded as unattributed (`te_ix_minus_1`; owner, 2026-10-25, AIUE-101). **A bug** (owner, 2026-11-29, T250): fix
   ticket T291 (epic T107); default `yldot` is not affected, the stored locality patterns are. The INGRID snowflake
   families (T300) show it at their plate cells, the cut plates included: 1-2 entries above M_loc per family at
   δ = 1e-6 (largest sf15a_imp6 te(39,8) from te(40,8), 228), on sf15_imp6 also te(39,6) from phi at diy ±1 (104),
   filed as T320 (owner, 2026-11-30); with `cfnetap = 0` each of T320's entries and sf75_imp6's three
   (`te_ix_minus_1`, T237) is exactly 0 (T250 probe 8, build dbf92792), so they are this miss.
   **Fixed** (T291, batch T107-B1, owner decision #9 delegated: form (a)): `jacobian_store_momentum` stores `fqp`,
   `frice`, `upe`, `frici`, `upi` and `uup` at every plate face (`ixlb` with `ixmnbcl = 1`, `ixrb` with
   `ixmxbcl = 1`) inside `calc_fqp`'s window `xc − xlinc − 1 .. xc + xrinc`, on rows `yc − 1 .. yc + 1`, under `calc_fqp`'s
   condition (`bbb/pandf_jacobian.m:76`); `calc_friction` recomputes them with `bc_up_pl_fric` (was
   `friction_plate_face`, `bbb/pandf_plasma_momentum.m:1377`), and `jacobian_reset` restores them (`bbb/pandf_jacobian.m:171`), in new
   threadprivate `Jacobian_restore` arrays. Probe on the fixed build (every column within 3 cells of a plate face,
   `cfnetap` 1 against 0; T291's record): none of the mismatches that vanished with `cfnetap = 0` is left in
   large_dd2c, imp7 and T320's six families, except 2 same-cell round-off entries in sf75_imp6; sf105_imp6 keeps 8
   same-cell entries that the fix does not change (|d| ≤ 5.5e-12, round-off). The `cfnetap = 0` patterns are unchanged.
   The families' `te_ix_minus_1` causes say so; the stored patterns lose these entries at the regeneration that
   follows T291.
3. **`isjaccorall = 0`: the core-boundary rows couple across all ix.** With the switch off: d_c `ni` rows at dix +1,
   diy −1, −2 from `ni`/`up` (82 above M_loc); slab_phi `ti`/`te` rows 3-4 cells right at iy 0 (20). Covered **by
   design** by the default 1 (`bbb/pandf.m:53-66`); the variant documents why the default matters (AIUE-101 variant
   patterns, Linux-image preview of f6122cb).
4. **`difgx4order ≠ 0`: 4th-order poloidal gas diffusion.** `ng` rows at dix −2 (diy −2..0) respond to `ni`/`up`.
   Where: `ng_fx_4ord` `bbb/pandf_gas_continuity.m:1657` (`fngx4ord` from `d3ndx3`, wider than the 2nd-order flux; since T447 on the YOLO line its neighbours
   come from `ixm1`/`ixp1`, so it crosses the cuts, `initialize_ranges` widens its `i2p`/`i5m` to 1..nx-1 with `xccuts`, and `ueinit` refuses it with `nxpt > 1`). Active with
   `difgx4order(igsp) ≠ 0` and `isngon(igsp) = 1` (default 0). d_mols with `difgx4order = 1`: 2008 new entries, 1584
   above M_loc (AIUE-101 preview). **Covered on the YOLO line (T478):** two reaches. Left: `initialize_ranges` set
   `fngx4ord`'s first face `i2p` from `xrinc` (`xc-xrinc-1`), so the face `xc-xlinc-1` that feeds row `xc-xlinc` was
   left out; it is `xc-xlinc-1` now (`bbb/pandf.m:73`). Right: the face ix+1 reads `ng(ixm1(ix+1))`, so the `ng` row
   of ix+2 responds to ix (dix +2); `xrinc_jac` gives `xrinc = 2` while `difgx4order(igsp) ≠ 0` and
   `isngon(igsp) = 1`. `tools/yolo/reach.py --defaults` derives this rule from the REACH lines (`fngx4ord <- ng x
   -1:+2`, `resng <- fngx x -1:0`: xrinc 2 with the switch on, 1 off; T481 C8); the other `xrinc_jac` rules need the
   energy and momentum terms' REACH lines (T482-T484). d3dHsm with `difgx4order = 1`: 47 entries above 1e-8 (35 above 1e-6, all `ng ← ng`, dix +2)
   → 0 in the stored Jacobian; `isxrincauto = 0` brings them back.
5. **`ispsorave > 0`: 5-point average of the particle sources.** `ni` rows at diy −1, dix −1..+1 respond to
   `ni`/`up`, inside the window, so the averaged source apparently uses values the local evaluation does not
   recompute. Where: `src_smooth_ps`, `bbb/pandf_plasma_continuity.m:600-655` (`psorg`, `psor` averaged over the neighbours;
   `bbb/bbb.v:236`). With `ispsorave = 1`: d_mols 14,042 new entries, 14,016 above M_loc; ortho 8 above; d_only 37
   new, none above. **Not investigated**.
6. **Minor: `ishosor = 1`, `ineudif = 3`, `dif_use`.** 1-2 new entries each in d_only and d_mols, all below M_loc at
   δ = 1e-6. `ishosor` is documented as full RHS only (`bbb/bbb.v:234`), so a local miss is expected. Not
   investigated; low priority.
7. **The window inputs themselves.** `xrinc = 0` misses the ix+1 couplings everywhere (above M_loc: d_only 133, d_mols
   111, ortho 131, d_c 1355, slab_phi 7735): expected, it confirms the check works. `xlinc = 3` on slab_phi: 28
   **new** entries above M_loc, `up` rows three cells left and two rows down, at the new window edge; a wider window
   should only remove misses. **Not investigated**; possibly an edge cell recomputed with stale neighbour data.
   `yinc = 3`: no change.

8. **Drift heating of the neutrals on `isnonog = 1` (bug T191).** The `tg[1]` rows, and with molecules also `ti[1]`,
   respond to a column two cells to the left (dix +2, one cell beyond `xrinc`). Where: the cell speeds
   `bbb/pandf_plasma_energy.m:788-789` (`vycc`, `v2cc`, in `seik` and `seak`, `bbb/pandf_plasma_energy.m:823`) and
   `calc_gas_energy_residuals` (`uuxgcc`, `vygcc`; the `isgpgyfix = 0` branch since T495) average the faces ix and ix − 1, whose 4-point stencil reaches
   one cell more (read from the code; the switch responses below are measured). Active with `cfnidhgy`, `cfnidhg2`
   (and, with molecules, `cfnidhdis`, `cfnidhmol`) nonzero, all 0 by default. Default patterns: d_mols_tg 12 entries,
   largest score 2.63 (4 with `cfnidhdis = 0` or `cfnidhmol = 0`, 8 with `cfnidhgy = cfnidhg2 = 0`, 8 with
   `cfneutsor_ei = 0`); d_only_tg 4, largest 3.89 (none with `cfnidhgy = cfnidhg2 = 0`). All in the band (tracker T22
   probe, d124e4f4, macOS). Owner, 2026-11-24: a bug, not by design. **Fixed on the YOLO line (T191):** the function
   `xrinc_jac` in `bbb/oderhs.m` gives `jac_calc` (and `jac_calc_interface`, for the OpenMP workers' copyin) `xrinc = 2`
   while `isnonog = 1` and `cfnidhgy` or `cfnidhg2` is nonzero, or `ishymol = 1` with `cfnidhdis·cfnidhmol` nonzero; set
   and restored on the master, never inside `pandf`. With `cfnidhgy = cfnidhg2 = 1` (the rows are `ti` there, via
   `seik`) the stored Jacobian's misses went from 15563 to 0 on standin_dnull_imp2 and from 38 to 8 on input_example
   (the 8 are `phi` rows outside the band, item 2 of jaccheck's report). `tests/yldot`'s locality harness evaluates
   with `bbb.xrinc` (1), not `xrinc_jac`, so it still reports the pattern for d_only_tg and d_mols_tg. Since T478
   `xrinc_jac` also covers items 1, 4, 9 and 11, and `isxrincauto` (`bbb/bbb.v`, Selec, default 1) set to 0 keeps
   `xrinc` as set.
   With `isgpgyfix = 1` (default, T464-18 / issue 495) and `ineudif = 2` the cross-field part of `seik`, `seak`
   no longer uses `vycc`: it takes `vy` on the cell's own y faces (iy − 1, iy) and `v2` on its x faces (ix − 1, ix),
   with the gas flux-limit factors `flimgy`, `flimgx` (the loop after seik's in `calc_plasma_energy`), which reach one
   row lower and one cell less to the left; jaccheck's input-`xrinc` local columns miss 30 entries (d_mols_tg) and 16
   (d_only_tg) where 52 and 44 at 29b4efc6, and the stored Jacobian (`xrinc_jac`) misses none on either (T495 data,
   macOS).
   Since T495's loose ends (same switch, `ineudif = 2`) the vy part of the cell speeds in the dissociation drift
   heating (`calc_plasma_energy_residuals`, `calc_gas_energy`, `calc_gas_energy_residuals`; atoms and molecules) also
   reads the cell's own y faces iy − 1, iy, not the north faces of ix and ix − 1; the x part still reads v2 and
   `uuxg` on faces ix − 1, ix (dix +2 with `isnonog = 1`, so `xrinc_jac` stays). jaccheck's input-`xrinc` local
   columns then miss none on d_mols_tg and d_only_tg (were 30 and 16), and the stored Jacobian none (T495
   loose-ends data, macOS). `pe_drift_xf` carries REACH lines for `seik`, `seak`, `seadh`.
9. **`cfrd ≠ 0`: the resistive drift reads the cell value of loglambda (YOLO line, T302).** Since T302 the statement
   function `etaper` (`calc_driftterms1`, `calc_driftterms2` in `bbb/pandf_potencur.m`) averages loglambda over the
   cell's two x-faces, so `etaper(ix)` reads `te(ixm1(ix))`. `v2rd` at face ix reads `etaper(ix)` and `etaper(ix2)`
   and feeds the rows of cells ix and ix + 1: those rows respond to `te` (and `ne`) two cells to the left (dix +2, one
   beyond `xrinc`). `vyrd` (dix +1) and `ctaui` → `visx` (dix +1) stay inside the window. Active with `cfrd ≠ 0`
   (default 0, `bbb/bbb.v:454`). Read from the code (YOLO review of T302). Measured (T478, input_example with
   `cfrd = 1`): small here, `ni`, `te`, `ti`, `up` rows at dix +2 between 1e-10 and 1e-8 of the row scale, none above
   1e-8 beyond item 1's. **Covered on the YOLO line (T478):** `xrinc_jac` gives `xrinc = 2` while `cfrd ≠ 0` (stored
   misses above 1e-8: 22 → 0). In an OpenMP chunk `vyrd` at
   the top row ye reads `etaper(ix,ye+1)`, one row above the loglambda loop's `j6omp` (older than T302; only with
   `cfrd ≠ 0`).

10. **`isphion = 1` without `isnewpot`: `phi` rows outside `jac_calc`'s row band (YOLO line, T465-A).** `jac_calc`
   keeps rows `iv-ubw..iv+lbw` of each column (`bbb/odesetup.m:351-352`: `(numvar+numvarbwpad)·(nx+…+4)`, about one
   row of cells plus a few). The `phi` rows respond to `phi`, `ni`, `ti` two rows of cells away (diy ±2, `yinc`), which
   is outside that band: input_example (`lbw` 128 at the time) dropped 338 nonzero entries, 8 above 1e-6 (largest
   5.3e-6, `phi(ix,2) ← (ix,0)`). The local evaluation had them; the band cut them. **Fixed on the YOLO line (T478):**
   with `isphion = 1` the band holds `yinc + 1` whole rows of cells, `numvar·(yinc+1)·(nx+2)` (`bbb/odesetup.m:356-363`);
   input_example: 0 dropped, Jacobian nnz 8264 → 8675, Newton and Krylov counts unchanged. The extrapolation-BC
   range (`isextr*`) now widens the band only, no longer cuts it back (`bbb/oderhs.m`, `ppp/parallel.F90`). With
   `premeth = 'banded'` the banded storage grows with the band (about 3x). **Open:** the 4th-order radial terms
   (`kye4order`, `kyi4order`, `difgy4order`; faces read iy−1..iy+2, `bbb/pandf_plasma_energy.m:440-465`,
   `ng_fy_4ord` `bbb/pandf_gas_continuity.m:1621`) couple at diy ±2 too and keep the default band when `isphion = 0` (all off
   by default; not measured).

11. **`isqshcons = 1`: the inertial atoms' radial viscosity limiter (YOLO line, T478, T303-2).** With the switch on
   and `isnonog = 1`, the atoms' `visy(ix,iy)` limits with `fd2tra`'s non-orthogonal difference, which reads
   `up(ixm1(ix))`; the cell value `visyc` in the gas and ion energy rows (`bbb/pandf_gas_energy.m`,
   `bbb/pandf_plasma_energy.m`, `bbb/pandf_boundary.m`) reads `visy(ixm1)`, so `tg` and `ti` rows respond to `up` two
   cells to the left (dix +2). Found by review (T478); `xrinc_jac` gives `xrinc = 2` while `isqshcons = 1`,
   `isnonog = 1` and `isupgon(1) = 1`.

**Not a stencil issue, but it blocks the check:** `isupgon(1)` 1 → 0 after the restore makes `pandf` not repeatable
(the `up[2]` residual grows on every call), so no locality comparison is possible; left out of the 8x4 families'
locality scope (owner, 2026-10-25). Bug AIUE-208 (Jira archive).

## Open items (no ticket yet)

| # | Item | Suggested next step |
|---|---|---|
| 5 | `ispsorave` misses inside the window | Probe the averaging range in the local evaluation |
| 7 | `xlinc = 3` creates new misses at the window edge | Probe an edge cell; check the `i1`/`i2p` bounds (`bbb/pandf.m:67-80`) |

Data: the probes, tables and scripts are in `../uedge-wt/data/AIUE-100/` and `../uedge-wt/data/AIUE-101/calibrate/`
(`d3_table.txt`, `near_attr.txt`, `coupling_geometry.txt`, the Linux-image preview `linux-small/`); catalogue 2's
probes in `../uedge-wt/data/T250/` (`README.md` lists them; the AIUE-100 method of comparing every intermediate array,
full vs local, on one column is `probe2.py`, which flags the arrays `jacobian_reset` restores as stale).
