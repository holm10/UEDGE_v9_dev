# Boundary conditions: options, models and known issues

The only live copy, for agents and people. The Confluence page `UEDGE boundary conditions: options, models and known
issues` (SD space, page 25067521) is a frozen archive copy as of 2026-11-18: it is no longer updated (owner, 2026-11-18,
tracker #5; until then the two named each other, AIUE-257 D-doc2). Compiled from code reading at `v9-develop` 4ff060d and **not yet reviewed
by the owner**: an issue marked *bug candidate* is unconfirmed. Before fixing one, or relying on what an option
means, ask the owner (CLAUDE.md, decision 23). The branch each yldot combination set takes is
its `reason` in `tests/yldot/combinations.toml` (AIUE-257); the archived page has the per-branch table as of then.

## Dispatch and guard cells

- `bouncon` (`bbb/pandf_boundary.m:4`) calls:
  - `iwall_boundary` (`bbb/pandf_boundary.m:1237`, iy = 0: the core where `isixcore(ix)=1`, the PF wall elsewhere);
  - `owall_boundary` (`bbb/pandf_boundary.m:2332`, iy = ny+1);
  - `left_boundary` (`bbb/pandf_boundary.m:2918`) and `right_boundary` (`bbb/pandf_boundary.m:3621`): the plates `ixlb(jx)` and `ixrb(jx)+1`;
  - `dnull_patch` (`bbb/pandf_boundary.m:4358`: `isudsym=1` or `dnXtarget`), `limiter_patch` (`bbb/pandf_boundary.m:4499`: `islimon`), `igas_patch`
    (`bbb/pandf_boundary.m:5169`: `igas=1`).
- `idalg` (`bbb/pandf_boundary.m:90`) marks the guard-cell equations algebraic.
- The limiter (`islimon`): `idalg` marks `ix_lim` and `ix_lim+1` algebraic for `iy = 1..ny` (`bbb/pandf_boundary.m:327`),
  and `up` at `ix_lim±1` for `iy ≥ iy_lims`. `limiter_patch` fills the closed field lines up to `iy_lims-1` and the
  SOL up to `ny-1`. Since T225 it closes `iy = ny` with a zero radial gradient, `y(ny) = y(ny-1)`, for `ni`, `up`, `te`,
  `ti` and `ng` (`bbb/pandf_boundary.m:5076`). `phi` at `iy = ny` keeps the interior potential equation, which
  `calc_rhs` does not mask. Whether `iy = ny` should get the SOL limiter equations again, as before 37ba8249, is T228.
  - `limiter_patch` has no `tg` condition, so `ueinit` refuses `islimon` with an evolved `tg` (`bbb/odesetup.m:1232`;
    T229; tested in `tests/yldot/test_limiter_setup.py`).
  - Still empty: the SOL `ng` rows at `iy < ny` of a gas species `igsp > nhgsp`, unless `isimpon` is 4..7 with
    `nzspt ≥ 1` (T225 plan review).
  - Tested by the yldot family `limiter_d` (T15): d_only's deck on the circular annulus (`mhdgeo = 2`) read from
    `gridue`, `ix_lim = 8`, `iy_lims = 5`, D ions and inertial atoms only, so the empty gas rows above do not arise
    there (owner, 2026-11-29). With the default `islbcn = 2` a limiter case cannot take a time step from a state with
    flow converging on the pair: the closed-field-line `ix_lim` row `fnix(ix_lim-1) = fnix(ix_lim+1)` is then an
    index-2 constraint (T249). `islbcn = 3` (or 0, 1) can on closed field lines; limiter_d's annulus has its own
    singularity (T395). The family's state is unrelaxed for these reasons.
  - `islbcn = 3` (T249, `bbb/pandf_boundary.m:4568`; `docs/physics_specs/T249-limiter-conservative-pair-bc.md`): on
    the closed field lines the `ix_lim` ni row is the merged pair's particle balance,
    `(resco(ix_lim)+resco(ix_lim+1))/((vol(ix_lim)+vol(ix_lim+1))·n0)` minus its own time term
    `(ni − n_old)/(n0·dtuse)` (`isbcwdt = 0`, `dtreal < 1e15`, nksol or petsc), with the tip face closed: at
    `iy = iy_lims-1` (`iy_lims ≤ ny`) the row adds back the `fniy(ix_lim..ix_lim+1, iy_lims-1)` that `resco` subtracts,
    so no flux to the limiter's SOL guard cells enters it. The `ix_lim+1` row is the copy `n(ix_lim+1) = n(ix_lim)`.
    The row stays algebraic (`idalg` unchanged); its `dtuse` is a differential row's (Time term on BC rows, below).
- Each option writes the guard row of `yldot`, as `nurlx*·(target − value)/norm` or as a flux balance.
- In a Jacobian evaluation a wall row is built only when the window reaches it: `j3`/`isextr*`, `j7`, and
  `xcnearlb`/`xcnearrb`/`openbox`.
- The set-up routines run once, from `bbb/odesetup.m:1387-1393`:
  - `walsor` (`bbb/pandf_boundary.m:412`): wall gas sources `igasi`/`igaso`, albedos `albdsi`, material walls `matwsi`.
    PF sources skip every core cell (`isixcore = 1`, `bbb/pandf_boundary.m:559`, `bbb/pandf_boundary.m:559`; `wsmodi`
    likewise, `bbb/pandf_boundary.m:660`, `bbb/pandf_boundary.m:660`; the second X-point's core too since T329).
    A source's profile is cos(π(x − x0)/`wgasi`) over |x − x0| < `wgasi`/2 and zero beyond it, so a width narrower
    than the PF wall cuts it off inside the wall (`bbb/pandf_boundary.m:558-562, 595-609`; the yldot set
    `set:pfpuff-narrow`, `wgasi(1)` = 0.2 m, takes the cut-off branches, T20);
  - `pltsor` (`bbb/pandf_boundary.m:765`): plate sources and evaporation;
  - `recyprof` (`bbb/pandf_boundary.m:935`): recycling and albedo profiles, `sputtr`, tabulated `ndatlb`. The table
    loops read point `idat + 1` up to `ndatlb + 1`, one past the count (`bbb/pandf_boundary.m:983-987`; T193).
- **Wall-source coupling** (`wsmodi`, `bbb/pandf_boundary.m:623`; `wsmodo`, `bbb/pandf_boundary.m:696`), in the PF and outer-wall gas
  conditions of cells where `walsor` set the output flag `iscpli`/`iscplo` = 1 (not inputs; it does so for `ncpli(isor)` > 0
  or `cplsori(isor)` > 0, so a negative `ncpli` alone flags no cell). For source `isor` of the gas, `ncpli(isor)` = 0:
  none. k > 0: the albedo loss `(1 - albedoi)·ng·v·sy` summed over inner source `isor` is re-injected on the inner wall at source k, times `cplsori(k)`. -k (no text in `bbb.v` says so): the loss is that of
  the OUTER wall over outer source `isor`, re-injected on the inner wall at source k, times `cplsori(k)`. `ncplo` is
  the mirror with `cplsoro`. The re-injected flux is a wall sum, so it is outside the Jacobian window (code reading),
  races under OpenMP (T65) and has unchecked index ranges (T194). Stored as `set:wscpl*` (tracker T23).

## Per-cell wall options (the trap)

`setwallbcarrays` (`bbb/odesetup.m:548`), called by `allocate` (`bbb/odesetup.m:319`), copies the scalar PF and
outer-wall selectors into their per-cell arrays:
- PF: `istepfcix`, `istipfcix`, `isnwconiix`, `isupwiix`, `istgpfcix`, `iphibcwiix`, `lyteix(1,)`, `lytiix`,
  `lyphiix`, `lyniix`, `lyupix`;
- outer wall: the `o`/`(2,)` forms.

It copies them whenever `ispfbcvsix = 0` (PF) or `iswobcvsix = 0` (outer), which are the defaults. So:
- Setting an `*ix` array does nothing unless its switch is 1.
- With the switch at 1, `gchange` zero-fills the arrays, and every entry the user leaves unset is option 0.
- `lyupix` is never read (`isupwi`/`isupwo = 3` use the scalar `lyup`, `bbb/pandf_boundary.m:1570,2501`).

## Values outside an option list

Most selectors have no `else`. A value the code does not handle writes no equation for those guard rows. The run
stops at the first Jacobian with `*** Error: Jacobian row = 0 for eqn iv = N`, which names no input.

Probe on d_only, AIUE-257 (unwritten rows):

| Input | Unwritten rows |
|---|---|
| `istepfc=7` | 4 |
| `isnwconi=9` | 4 |
| `istewc=9` | 8 |
| `iphibcwo=2` | 10 |
| `ibctepl=3` | 4 |
| `isupwi=7` (falls to up = 0) | 0 |
| `isngcore=7` with inertial atoms (falls to zero gradient) | 0 |

The selectors with no `else` are listed under issue #14 below.

## Options (value: model). Lines are `bbb/pandf_boundary.m`

**Core (iy = 0, `isixcore=1`)**

| Selector | Values |
|---|---|
| `isnicore` (ions; `bbb/pandf_boundary.m:1402`) | 1 `ncore`; 0 flux `curcore`; 2 as 0 + `ncore` on `ixfixnc..+incixc`; 3 const ni + integral `curcore − recycc·fngy`; 5 `lynicore`/`ncoremin`; 4 impurity-only `fnzysi`, refused when the impurities are ion species (#25); else `xerrab` (hydrogen) or no equation (impurities) |
| `isngcore` (inertial atoms `bbb/pandf_boundary.m:1316`; diffusive gas `bbb/pandf_boundary.m:1847`) | 0 albedo `albedoc`; 1 `ngcore`; 2 refused by `allocate` for every gas (#13; the diffusive gradient-length code is unreachable); 3 limited extrapolation; 4 zero gradient (diffusive); else zero gradient (inertial) or no equation (diffusive) |
| `isupcore` (`bbb/pandf_boundary.m:1512`) | 0 `upcore`; 1 dup/dy = 0; 2 d²up/dy² = 0; 3 `fmiy` = 0; 4 `lzflux`; 5 `utorave`; else `xerrab` |
| `iflcore` (`bbb/pandf_boundary.m:1724`) | 0 `tcoree`/`tcorei`; 1 `pcoree`/`pcorei`; −1 zero gradient |
| `istgcore` (`bbb/pandf_boundary.m:1976`) | 0 ti·`cftgticore`; 1 `tgcore`; 2 `cfalbedo` flux; else zero gradient |
| phi (`bbb/pandf_boundary.m:2060`, `bbb/pandf_boundary.m:2195`) | `lyphi(1)` scale length for every `isnewpot`; `isnewpot` −1 (`bbb/pandf_boundary.m:2063`), −2 (`bbb/pandf_boundary.m:2074`); `isnewpot*isphion=1`: `iphibcc` 1-3 + midplane `icoreelec`/`eycore`; `isphicore0=1` sends core cells to `iphibcwi` |

**PF wall (iy = 0)**

| Selector | Values |
|---|---|
| `isnwconiix` (`bbb/pandf_boundary.m:1454`) | 0 zero flux (`ifluxni`) or zero gradient (impurities: `fnzysi`); 1 `nwalli`; 2 extrapolation; 3 `lyniix` + `nwimin` |
| `isupwiix` (`bbb/pandf_boundary.m:1561`) | 1 `fmiy` = 0; 2 dup/dy = 0; 3 `lyup(1)`; else up = 0 |
| `istepfcix`/`istipfcix` (`bbb/pandf_boundary.m:1745`, `bbb/pandf_boundary.m:1798`) | 0 zero flux; 1 `tewalli`/`tiwalli`; 2 extrapolation ≥ `tbmin`; 3 `lyteix`/`lytiix`; 4 `bceew`/`bceiw` sheath-like (Ti: ion flux + `bcenw`, `cgengw`) |
| `istgpfcix` (`bbb/pandf_boundary.m:2000`) | 0 `tgwall`; 1 extrapolation; 2 `lytg(1,)`; 3 Maxwellian `cgengmw`; 4 half-Maxwellian; 5 `cftgtipfc` (tests the scalar, #10) |
| `iphibcwiix` (`bbb/pandf_boundary.m:2309`) | **only when `isnewpot=1`**: 0 dphi/dy = 0; 1 `phintewi`·Te; 3 `lyphi` (≡ 0 at 1e20); 4 `phiwi` |
| gas (`bbb/pandf_boundary.m:1832`) | albedo `albedoi`; chemical sputtering `isch_sput`/`chemsputi`; ion sputtering `isi_sputpf`; `matwalli` + `recycwit(ix,·,jx)` > 0 recycling, < −1 `ngbackg`, ≤ 0 albedo, with `jx` the mesh region that holds the cell (`jxregion`, `bbb/pandf_boundary.m:5195`; T329); a puff without a material wall adds the source and puff fluxes to the row and keeps its albedo and sputtering terms (T129) |

**Outer wall (iy = ny+1).** Mirrors the PF wall: `isnwconoix` `bbb/pandf_boundary.m:2437`, `isupwoix` `bbb/pandf_boundary.m:2492`, `istewcix`/`istiwcix`
`bbb/pandf_boundary.m:2572`/`bbb/pandf_boundary.m:2595`, `istgwcix` `bbb/pandf_boundary.m:2729`, `iphibcwoix` `bbb/pandf_boundary.m:2788`. The differences:
- `iphibcwo` is read for every `isnewpot`, and a value outside 0, 1, 3, 4 leaves the row unwritten.

**Plates**

| Selector | Values |
|---|---|
| `isextrnp` (`bbb/pandf_boundary.m:3127`) | 0 zero gradient; 1 extrapolation |
| `recylb`/`recyrb` (atoms `bbb/pandf_boundary.m:3093`, gas `bbb/pandf_boundary.m:3375`) | > 0 recycling; [−1, 0] albedo; (−2, −1) `nglfix`/`ngrfix`; ≤ −2 zero gradient. Also `is1D_gbx` and `isnglf`/`isngrf` |
| `isbohmms`/`isupss` (`bbb/pandf_boundary.m:3188`) | Bohm or multispecies Bohm; `isupss` 1 supersonic, −1 slip, −2 extrapolation, −3 modified Bohm |
| `recycmlb` (`bbb/pandf_boundary.m:3168`) | > −9.9 up = −Rm·up(ion); (−10.1, −9.9] zero gradient; < −10.1 thermal flux |
| sheath (`bbb/pandf_boundary.m:3222`) | `ikapmod` 0 log κ / 1 `kappa()`; `isphilbc=1` phi = `phi0l`, else phi0 + κ·Te (`bctype`); `isnewpot=100` skips iy = 1, ny |
| `ibctepl`/`ibctipl` (and `r`) (`bbb/pandf_boundary.m:3293`, `bbb/pandf_boundary.m:3324`) | 1 sheath transmission; 0 `tepltl`/`tipltl`; 2 zero gradient; else no equation |
| `isph_sput`/`sputtlb` (`bbb/pandf_boundary.m:3436`, `bbb/pandf_boundary.m:3471`) | 1 physical, 2 + chemical from ions, 3 + chemical from H neutrals; sputt ≥ 0 flux balance, [−9.9, 0) albedo, < −9.9 `ngplatlb` (with physical sputtering on too since T135, #26) |
| `istglb`/`istgrb` (`bbb/pandf_boundary.m:3500`, `bbb/pandf_boundary.m:4236`) | 0 `tgwall`; 1 extrapolation; 2 `xerrab`; 3 Maxwellian; 4 half-Maxwellian (needs `isupgon`); 5 `cftgtipltl` (`+threadprivate`, not `+input`) |
| `isfixlb`/`isfixrb` (`bbb/pandf_boundary.m:2962`, `bbb/pandf_boundary.m:3663`) | 1 fixed profiles, 2 symmetry plane. Family-level: `isfixlb` 2 in `slab_fixlb2`, 1 in `slab_fixlb1` (half slab, T16; coverage: the block for ni, up, te, ti, phi, gas and tg taken, with its rlimiter branches and `is1D_gbx = 1` (the gas and tg ones through slab_fixlb2's `set:isfixlb2-*` sets), `testing.md` → Coverage); `isfixrb` 2 in `slab_fixrb2`, 1 in `slab_fixrb1` (their mirrors, read from a `gridue.hdf5`, T236; `set:isfixrb2-*` sets, `set:isfixrb2-ng-rlimiter-is1dgbx` included). Since T301 (batch T107-B4) the two sides are coded as mirrors: `= 2` sets up = 0 on face 0 / face nx (rlimiter: `-cs` / `cs`), `= 1` sets `up(0) = upb*upbprof` / `up(nx) = -upb*upbprof` (a positive `upb` flows in on both sides; the dummy `up(nx+1)` keeps its own row), the gas rows loop over `ngsp` with the right plate's index `nxpt`, `is1D_gbx` acts on both sides, and the closed cut's up = 0 rows (face `ixpt2(1)` left, `ixpt1(1)` right, every core row, no `isupcore` gate) are written in `bouncon` after both plate routines (`bbb/pandf_boundary.m:36-68`), with `uug` = 0 on the cut face at the four gas sites (`bbb/pandf_gas_continuity.m:407`) and `sx` scaled there (`bbb/odesetup.m:1205`). A half slab with a core (`ixpt1 < 0`, or `ixpt2 > nx`, with `iysptrx1 > 0`) closes its cut for every `isfix` value and is wired singly connected (`bbb/odesetup.m:2480`; T230; `tests/yldot/test_setup_refusals.py`). By design: a negative value (left takes it as 1, right ignores it; to be refused in T122), the albedo `albrb(iy,igsp,nxpt)`, the fy/dxnog reset at `ix2 = nx` (x-face arrays: face nx mirrors face 0), and the start profile for `isfixlb > 0` only (`restart = 0`). Known issues: `nibprof`/`upbprof`/`tebprof`/`tibprof` come from `yylb` only (`bbb/pandf_boundary.m:482`), so `isfixrb = 1` uses the left plate's radial distances (equal on a mirrored slab); the `iflcore = 1` core power walk includes guard cell 0 on a left half slab but not nx+1 on a right one (T390). Table and dispositions: T301's record (`isfix-table.md`), `tests/yldot/tools/mirror_check.py` |

## Time term on BC rows

Under nksol (`yl(neq+1) < 0`) or petsc, with `dtreal < 1e15` (`bbb/pandf.m:738`), `add_timestep` adds
`-(yl - ylodt)/dtuse` and the `(1 - fdt*xy)` factor to each row. With `isbcwdt = 0`, the default, it skips both on every
algebraic row (`iseqalg = 1`: guard cells, internal BC rows such as cuts, limiter and symmetry, and every phi row,
`bbb/pandf_boundary.m:189`), and the Jacobian skips their `-1/dtuse` (`bbb/oderhs.m:1172`); `set_dt` sets `dtuse = 1e20`
there through `set_dt_algebraic` (`bbb/oderhs.m:2640`, the one copy of the rule). With `isbcwdt = 0` it also skips the
`up` rows at `ix = nx` (`bbb/pandf.m:447`). So `fdt*xy` acts on BC rows only with `isbcwdt = 1` (AIUE-254 D1, kept by
T136 (b); `bbb/bbb.v:179`). `get_fnrm(dt)` (`bbb/ext_neutrals.m:1169`) applies the same `dtuse` rule since T136, by the
same helper since T249, so it leaves `dtuse` as nksol's step has it; its return value is the same as with
`dtuse = dt` on the algebraic rows, since no row reads `dtuse` where the rule sets 1e20. The exception (T249): with
`islimon ≠ 0` and `islbcn = 3` the merged limiter-pair ni rows `idxn(ix_lim, iy, ·)`, `iy = 1..min(ny, iy_lims-1)`,
keep the differential row's `dtuse` (the `model_dt` value, or `get_fnrm`'s `dt`), which their own time term in
`limiter_patch` reads; so the norm `get_fnrm` returns contains those rows' time terms, as nksol's residual does.
`tests/yldot/test_get_fnrm_timestep.py` checks both on the limiter annulus, and `tests/yldot/test_limiter_setup.py`
checks `set_dt`'s exception on the T249 reproducer.

## Known issues (page §7)

Each is filed under the epic AIUE-259 (2026-11-12); the key follows the number. Lines are
`bbb/pandf_boundary.m`.

1. AIUE-260: `bbb/pandf_boundary.m:3405` left plate, gas `recylb ≤ −2` writes `yldot(iv1)` (the Te row) with an ion-density difference; the gas
   row is unwritten. The right plate (`bbb/pandf_boundary.m:4142`) is correct. The stale `ifld` is 3 in d_mols (`nisp = 2`):
   the `--checkbounds` audit stops there (AIUE-257, run 43355786083; AIUE-260 comment 10364).
2. AIUE-261: `bbb/pandf_boundary.m:1608` impurity core `isnicore=3` writes the stale `yldot(iv1)`, with the opposite sign to the hydrogen version.
3. AIUE-262: `bbb/pandf_boundary.m:1625` impurity core `isnicore=5` writes the stale `iv1`, normalised by `n0(ifld)` (wrong index).
4. AIUE-263: **fixed** (T112, T107-B1): `bbb/pandf_boundary.m:2413` outer wall, `ishymol` atoms used `sy(ix,0)` where `sy(ix,ny)` is meant.
5. AIUE-264: **fixed** (T113, T107-B1): `bbb/pandf_boundary.m:2414` used `recycwot(ix,1)` where the PF wall uses the molecules' `recycwit(ix,2,jx)`.
6. AIUE-265: **fixed** (T114, T107-B1): `bbb/pandf_boundary.m:1931` the molecular `nharmave` used `ng(ix,0,1)` twice.
7. AIUE-266: `bbb/pandf_boundary.m:2733` outer Tg extrapolation `gyf(ix,ny)/gyf(ix,ny)`; every other outer-wall extrapolation uses
   `gyf(ix,ny-1)/gyf(ix,ny)` (Te `bbb/pandf_boundary.m:2578`).
8. AIUE-267: `bbb/pandf_boundary.m:3504` left Tg extrapolation uses the radial `gyf`; the right plate uses `gxf` (`bbb/pandf_boundary.m:4240`).
9. AIUE-268: **fixed** (T117, T107-B1): `bbb/pandf_boundary.m:3481`, `bbb/pandf_boundary.m:4217`, `bbb/pandf_boundary.m:4972`, `bbb/pandf_boundary.m:5054` impurity gas was normalised by `n0(igsp)` instead of `n0g`.
10. AIUE-269: `bbb/pandf_boundary.m:2042`, `bbb/pandf_boundary.m:2770` option 5 of `istgpfc`/`istgwc` tests the scalar, not the per-cell array.
11. AIUE-270: `lyupix` and `isulyupx` are never read.
12. AIUE-271: `bbb/pandf_boundary.m:2216` `iphibcc` outside 1-3 stops with `xerrab`, so `dphi_iy1` and `isutcore` (`bbb/pandf_boundary.m:2281-2292`) are unreachable. Kept on purpose (T120, owner decision #15 delegated): the `> 3` branch set the non-`ixmp` core rows to `dphi_iy1`, rows that do not depend on phi, so the Jacobian was singular there (T332); `bbb.v` says so.
13. AIUE-272: `bbb/pandf_boundary.m:1328` inertial `isngcore=2` stops with `xerrab`. The diffusive-gas code for 2
    (`bbb/pandf_boundary.m:1847`) is unreachable too: `allocate` refuses `isngcore=2` for every gas (`bbb/odesetup.m:195`;
    corrected 2026-11-12, AIUE-272 comment 10361), so `.v`'s "refused by allocate (every gas)" (T131) holds for both.
14. AIUE-273: No input check: the selectors with no `else` are `isnwconi`/`o`, impurity `isnicore`, `istepfc`/`istipfc`/
    `istewc`/`istiwc`, `iphibcwo`, `ibctep*`/`ibctip*`, diffusive `isngcore`, `istgpfc`/`istgwc` < 0, `istglb=4`
    without `isupgon`, and `ikapmod`.
15. AIUE-274: Asymmetry: `iphibcwi` needs `isnewpot=1`, `iphibcwo` does not. This explains why `iphibcwi=1/4` are INERT in the
    `isnewpot=0` families.
16. AIUE-275: Asymmetry: `isupss=−3` has `rrv` only on the right (`bbb/pandf_boundary.m:3204` vs `bbb/pandf_boundary.m:3931`).
17. AIUE-276: **fixed** (T125, T107-B1): Ti option 4 uses the ion flux on the PF wall (`bbb/pandf_boundary.m:1815`) and now on the outer wall
    too (`bbb/pandf_boundary.m:2612`; it used the electron flux).
18. AIUE-277: **fixed** (T126, T107-B1): the outer-wall atom albedo (`bbb/pandf_boundary.m:2426`) now uses the harmonic mean.
19. AIUE-278: Relaxation factors. **Fixed by T127** (batch T107-B0): every row below now uses its own equation's
    factor, bit-identical at `cnur* = 1`. `isupcore=4/5` uses `nurlxu` (`bbb/pandf_boundary.m:1526`); Ti `iflcore=−1`
    uses `nurlxi` (`bbb/pandf_boundary.m:1790`); the diffusive gas `isngcore=3/4` uses `nurlxg`
    (`bbb/pandf_boundary.m:1870`); PF and outer-wall Tg options 1-2 use `nurlxg` (`bbb/pandf_boundary.m:2007`,
    `bbb/pandf_boundary.m:2736`); the `dnull_patch` phi rows use `nurlxp` (`bbb/pandf_boundary.m:4466`). Left as
    they are: the dead `isngcore=2` row (`bbb/pandf_boundary.m:1861`, T333), and the inertial-atom density rows,
    which mix `nurlxg` and `nurlxn` under one selector (T387: a fix moves stored entries).
20. AIUE-279: the PF corner at `ixrb` checked the `ixrb` cell's switch but wrote the `ixrb+1` row. **Fixed by T128**
    (batch T107-B0): the `ng`, `tg` and second `up` rows test their own cell, `ixrb+1` (`bbb/pandf_boundary.m:2149`,
    `bbb/pandf_boundary.m:2172`, `bbb/pandf_boundary.m:2180`); results differ only where the per-cell switches of the two cells differ.
21. AIUE-280: **fixed** (T129, T107-B1): a wall puff without a material wall replaced the whole equation; it now adds to the default row
    (`bbb/pandf_boundary.m:1397`, `bbb/pandf_boundary.m:1962`, `bbb/pandf_boundary.m:2432`, `bbb/pandf_boundary.m:2722`).
22. AIUE-282: Question: `bcel` weights by `isphion+isphiofft`, which could be 2. **Answered by T130**: ueinit refuses
    `isphion` with `isphiofft` (`bbb/odesetup.m:906`), so the sum is 0 or 1; a comment says so at both plates
    (`bbb/pandf_boundary.m:3271`, `bbb/pandf_boundary.m:3271`).
23. AIUE-285: `.v` documentation errors. **Fixed by T131** (batch T107-B0): the `istgcore` label and its "any other
    value", `isngcore` (2 refused, 4 zero gradient, "any other value"), the `tepltr`/`tipltr` selector names and
    `isphicore0`. Still open: `isupss` values (T123), `iphibcwi` needing `isnewpot` (T124), and T120's text.
24. AIUE-286: Dead code. **T132** (batch T107-B0) removed `fluxsurfav2`/`fluxsurfav1` and the second fills of
    `isupwiix`/`isupwoix` in `setwallbcarrays`. The `isnewpot*isphion=1000` block (`bbb/pandf_boundary.m:2898`) stays
    for now (coordinator decision, owner away); its removal is T384.
25. AIUE-292: Impurity core `isnicore=4` is refused when the impurities are ion species (`isimpon` 6, 7): the first
    core-ni loop runs over every ion (`bbb/pandf_boundary.m:1305`) and stops on 4 (`bbb/pandf_boundary.m:1452`), before the impurity loop
    (`bbb/pandf_boundary.m:1583`) that codes it (`bbb/pandf_boundary.m:1621`); for the shared options the impurity loop writes the rows
    again. Seen in d_c (AIUE-257 prototype, a62f121).
26. AIUE-295: **fixed** (T135, T107-B1; the test is now `sputtlb >= 0`, `bbb/pandf_boundary.m:3471`, right
    `bbb/pandf_boundary.m:4207`, and the limiter twins): the flux-balance test `sputtlb >= 0 .or. abs(sputflxlb) > 0` was always true with physical sputtering on (`isph_sput >= 1`), so a negative `sputtr` never reached the
    albedo (`bbb/pandf_boundary.m:3482`) or fixed-density (`bbb/pandf_boundary.m:3488`) branch and acted as a negative sputtering
    coefficient. Shown in d_c (AIUE-257 preview, 30c420d).
27. AIUE-298: **fixed** (T134, T107-B1; now `tg(ix,0,1)`, `bbb/pandf_boundary.m:1818`, signs kept): PF-wall Ti option 4 read `tg(ix,0,iigsp)`: `iigsp` is an ion index (`bbb/bbb.v:160`),
    `tg` is indexed by gas, and the outer wall uses gas 1 (`bbb/pandf_boundary.m:2615`). With one gas the read was out of bounds
    (`--checkbounds` stopped; d_only, ortho, slab_phi); with two it took gas 2's temperature (d_mols, d_c). AIUE-257 run 43355786083.
