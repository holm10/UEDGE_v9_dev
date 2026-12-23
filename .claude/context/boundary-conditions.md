# Boundary conditions: options, models and known issues

The only live copy, for agents and people. The Confluence page `UEDGE boundary conditions: options, models and known
issues` (SD space, page 25067521) is a frozen archive copy as of 2026-11-18: it is no longer updated (owner, 2026-11-18,
tracker #5; until then the two named each other, AIUE-257 D-doc2). Compiled from code reading at `v9-develop` 4ff060d and **not yet reviewed
by the owner**: an issue marked *bug candidate* is unconfirmed. Before fixing one, or relying on what an option
means, ask the owner (CLAUDE.md, decision 23). The branch each yldot combination set takes is
its `reason` in `tests/yldot/combinations.toml` (AIUE-257); the archived page has the per-branch table as of then.

## Dispatch and guard cells

- `bouncon` (`bbb/pandf_boundary.m:4`) calls:
  - `iwall_boundary` (`bbb/pandf_boundary.m:1240`, iy = 0: the core where `isixcore(ix)=1`, the PF wall elsewhere);
  - `owall_boundary` (`bbb/pandf_boundary.m:2379`, iy = ny+1);
  - `left_boundary` (`bbb/pandf_boundary.m:2968`) and `right_boundary` (`bbb/pandf_boundary.m:3695`): the plates `ixlb(jx)` and `ixrb(jx)+1`;
  - `dnull_patch` (`bbb/pandf_boundary.m:4517`: `isudsym=1` or `dnXtarget`), `limiter_patch` (`bbb/pandf_boundary.m:4661`: `islimon`), `igas_patch`
    (`bbb/pandf_boundary.m:5504`: `igas=1`).
- `idalg` (`bbb/pandf_boundary.m:90`) marks the guard-cell equations algebraic.
- The limiter (`islimon`): `idalg` marks `ix_lim` and `ix_lim+1` algebraic for `iy = 1..ny` (`bbb/pandf_boundary.m:330`),
  and `up` at `ix_lim±1` for `iy ≥ iy_lims`. `limiter_patch` fills the closed field lines up to `iy_lims-1` and the
  SOL up to `ny-1`. Since T225 it closes `iy = ny` with a zero radial gradient, `y(ny) = y(ny-1)`, for `ni`, `up`, `te`,
  `ti` and `ng` (`bbb/pandf_boundary.m:5340`). `phi` at `iy = ny` keeps the interior potential equation, which
  `calc_rhs` does not mask. Whether `iy = ny` should get the SOL limiter equations again, as before 37ba8249, is T228.
  - `limiter_patch` has no `tg` condition, so `ueinit` refuses `islimon` with an evolved `tg` (`bbb/odesetup.m:1232`;
    T229; tested in `tests/yldot/test_limiter_setup.py`).
  - Still empty: the SOL `ng` rows at `iy < ny` of a gas species `igsp > nhgsp`, unless `isimpon` is 4..7 with
    `nzspt ≥ 1` (T225 plan review).
  - Tested by the yldot family `limiter_d` (T15): d_only's deck on the circular annulus (`mhdgeo = 2`) read from
    `gridue`, `ix_lim = 8`, `iy_lims = 5`, D ions and inertial atoms only, so the empty gas rows above do not arise
    there (owner, 2026-11-29). With the default `islbcn = 2` a limiter case cannot take a time step from a state with
    flow converging on the pair: the closed-field-line `ix_lim` row `fnix(ix_lim-1) = fnix(ix_lim+1)` is then an
    index-2 constraint (T249). `islbcn = 3` (or 0, 1) can on closed field lines, so the deck sets `islbcn = 3`
    (T413). The family's state is still the unrelaxed `restart = 0` profile (owner, 2026-11-29).
    - **Closed core rows** (T413): on a limiter geometry (`mhdgeo = 2`, one X-point, both plates, a SOL, no
      `isfixlb`/`isfixrb`) the core rows `iy <= iysptrx` (iy 0..`iysptrx`, with the limiter off too) close on themselves (`ixp1(ixrb,iy) = ixlb+1`), so face `ixrb` is
      interior there, not a plate. `closed_face(ix,iy)` (`bbb/geometry.m`) tells the two apart, and every plate site
      at `ixrb` asks it: `up(ixrb)` keeps its momentum equation (no Bohm row, no algebraic row, the time term of any
      other cell, `bbb/pandf_boundary.m:206`, `bbb/pandf.m:451`, `bbb/oderhs.m:2435`); the guard cells 0 and `nx+1`
      of those rows get zero-gradient rows (`closed_row_guard`, `bbb/pandf_boundary.m`, after `right_boundary`); the
      face's parallel current (`calc_fqp2`), flux limits, conduction averages, `ex`, neutral enthalpy, `gcfacgx` and
      impurity Bohm velocity take their interior forms. Before T413 the plate loops wrote a Bohm row on that interior
      face and sheath rows at `nx+1`, and no time step converged on the annulus, with the limiter on or off (T395's
      probe P3b). The atoms' per-column flux limits at `ixrb` are still the plate's there (T439).
      `tests/yldot/test_closed_core.py` checks the rows, the face forms and the scope.
  - `islbcn = 3` (T249, `bbb/pandf_boundary.m:4734`; `docs/physics_specs/T249-limiter-conservative-pair-bc.md`): on
    the closed field lines the `ix_lim` ni row is the merged pair's particle balance,
    `(resco(ix_lim)+resco(ix_lim+1))/((vol(ix_lim)+vol(ix_lim+1))·n0)` minus its own time term
    `(ni − n_old)/(n0·dtuse)` (`isbcwdt = 0`, `dtreal < 1e15`, nksol or petsc), with the tip face closed: at
    `iy = iy_lims-1` (`iy_lims ≤ ny`) the row adds back the `fniy(ix_lim..ix_lim+1, iy_lims-1)` that `resco` subtracts,
    so no flux to the limiter's SOL guard cells enters it. The `ix_lim+1` row is the copy `n(ix_lim+1) = n(ix_lim)`.
    The row stays algebraic (`idalg` unchanged); its `dtuse` is a differential row's (Time term on BC rows, below).
  - `islbce = 3` and `islbci = 3` (T400, `bbb/pandf_boundary.m:4858`, `bbb/pandf_boundary.m:4935`;
    `docs/physics_specs/T400-limiter-pair-energy-gas-balance.md`): the `ix_lim` te and ti rows are the same merged
    pair's energy balance, `resee` (`resei`) summed over the pair, with the tip face closed (adding back `feey`, `feiy`,
    and taking out that face's work and the tip row's radial viscous heating: `limiter_tip_work`,
    `bbb/pandf_boundary.m:5435`, which repeats formulas of `calc_srcmod` and the `wvh` loop, so a change there belongs
    in it too),
    less `1.5·T` times the pair's particle rate from `resco` (`rscalf`'s rescaling, `isflxvar = 0` and
    `isrscalf = 1`), minus its own time term as `islbcn = 3`'s; the `ix_lim+1` rows are value 2's copies. They
    read plasma quantities and `ylodt`, never the solution vector `yl`. `jhswitch = 1`'s Joule heating through the
    tip face is kept. They need `islbcn = 3` (Values outside an option list, below). `islbcg = 3` is T419.
- Each option writes the guard row of `yldot`, as `nurlx*·(target − value)/norm` or as a flux balance.
- In a Jacobian evaluation a wall row is built only when the window reaches it: `j3`/`isextr*`, `j7`, and
  `xcnearlb`/`xcnearrb`/`openbox`.
- The set-up routines run once, from `bbb/odesetup.m:1391-1397`:
  - `walsor` (`bbb/pandf_boundary.m:415`): wall gas sources `igasi`/`igaso`, albedos `albdsi`, material walls `matwsi`.
    PF sources skip every core cell (`isixcore = 1`, `bbb/pandf_boundary.m:562`, `bbb/pandf_boundary.m:562`; `wsmodi`
    likewise, `bbb/pandf_boundary.m:663`, `bbb/pandf_boundary.m:663`; the second X-point's core too since T329).
    A source's profile is cos(π(x − x0)/`wgasi`) over |x − x0| < `wgasi`/2 and zero beyond it, so a width narrower
    than the PF wall cuts it off inside the wall (`bbb/pandf_boundary.m:561-565, 595-609`; the yldot set
    `set:pfpuff-narrow`, `wgasi(1)` = 0.2 m, takes the cut-off branches, T20);
  - `pltsor` (`bbb/pandf_boundary.m:768`): plate sources and evaporation;
  - `recyprof` (`bbb/pandf_boundary.m:938`): recycling and albedo profiles, `sputtr`, tabulated `ndatlb`. The table
    loops read point `idat + 1` up to `ndatlb + 1`, one past the count (`bbb/pandf_boundary.m:986-990`; T193).
- **Wall-source coupling** (`wsmodi`, `bbb/pandf_boundary.m:626`; `wsmodo`, `bbb/pandf_boundary.m:699`), in the PF and outer-wall gas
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
- `lyupix` is read by `isupwiix`/`isupwoix = 3` since T119 (batch T107-B3); `isulyupx`, which nothing read, is gone.

## Values outside an option list

Most selectors have no `else`. Before T122 (batch T107-B3) a value the code did not handle wrote no equation for
those guard rows, and the run stopped at the first Jacobian with `*** Error: Jacobian row = 0 for eqn iv = N`, which
names no input. Since T122, `ueinit` calls `chkbcsel` (`bbb/odesetup.m`, after `setwallbcarrays` and any user
edit), which stops with `xerrab` naming the variable, the cell or species, the value and the allowed values, where the
equation is on and for active species: the per-cell PF/outer `istepfcix`, `istipfcix`, `istewcix`, `istiwcix` (0-4),
`istgpfcix`, `istgwcix` (0-5), `iphibcwiix`, `iphibcwoix` (0, 1, 3, 4); diffusive `isngcore` (0, 1, 3, 4);
`istglb`/`istgrb = 4` without `isupgon`; `ibctepl`/`ipl`/`epr`/`ipr` (0-2); `ikapmod` (0, 1); `isfixlb`/`isfixrb`
(0-2); with `islimon /= 0` `islbcn` (0-3 since T249), `islbce`/`islbci` (0-3 since T400; 3 is refused
unless `islbcn = 3`), `islbcg`/`islbcp` (0-2) and `islbcu` (0-6); the per-cell `isnwconiix`/`isnwconoix` (0-3) of
every species with its density on there but the inertial atoms, which never read them (T410); and always the
sputtering ranges `ipsputt_s` (1 or more), `ipsputt_e` (`nisp` or less; below `ipsputt_s` is allowed, no ion
sputtering) and `isch_sput` (0-7, and not 0 where a `sputchem` call reads it without testing it: `isi_sputpf` or
`isi_sputw >= 2`, or, for an impurity gas with `isimpon` 4-7, `isph_sput` or `islim_sput >= 2`, each where that gas
row is on; `sputchem` itself stops on an option outside 1-7) (T108).
`tests/yldot/test_bc_selectors.py` runs one case per check. Not checked: the catch-all selectors and the ones that
stop by themselves.

Probe on d_only before T122, AIUE-257 (unwritten rows):

| Input | Unwritten rows |
|---|---|
| `istepfc=7` | 4 |
| `isnwconi=9` | 4 |
| `istewc=9` | 8 |
| `iphibcwo=2` | 10 |
| `ibctepl=3` | 4 |
| `isupwi=7` (falls to up = 0) | 0 |
| `isngcore=7` with inertial atoms (falls to zero gradient) | 0 |

The selectors with no `else` are listed under issue #14 below; they are refused since T122 (`isnwconi`/`isnwcono`
since T410).

## Options (value: model). Lines are `bbb/pandf_boundary.m`

**Core (iy = 0, `isixcore=1`)**

| Selector | Values |
|---|---|
| `isnicore` (ions; `bbb/pandf_boundary.m:1414`) | 1 `ncore`; 0 flux `curcore`; 2 as 0 + `ncore` on `ixfixnc..+incixc`; 3 const ni + integral balance at `ix_fl_bc`: ion outflux = `curcore`/qe + `recycc(1)`·atom influx + 2·`recycc(2)`·molecule influx (`ishymol=1`, T331; a second hydrogenic ion: no neutral term; an impurity's highest charge state with `isrecyccimp=1`: + `recycc(nhgsp+jz)`·its own gas influx, T398; the other charge states none); the core sums run over the `isixcore = 1` cells (`do ii = 0, nx+1`, as every core sum of `pandf_boundary.m` since T409: the power sums of `iflcore = 1`, the momentum sums of `isupcore = 4/5`, the current sums of `isnewpot = -2` and `1`); 5 `lynicore`/`ncoremin`; 4 impurity-only `fnzysi`; else `xerrab`. With `isimpon` 5-7 the first loop skips the impurity slots (`bbb/pandf_boundary.m:1315`), which the impurity loop (`bbb/pandf_boundary.m:1601`) writes alone, every option into its own row (T110, T111, T133) |
| `isngcore` (inertial atoms `bbb/pandf_boundary.m:1328`; diffusive gas `bbb/pandf_boundary.m:1891`) | 0 albedo `albedoc`; 1 `ngcore`; 2 refused by `allocate` for every gas (#13; the diffusive gradient-length code is unreachable); 3 limited extrapolation; 4 zero gradient (diffusive); else zero gradient (inertial) or no equation (diffusive) |
| `isupcore` (`bbb/pandf_boundary.m:1532`) | 0 `upcore`; 1 dup/dy = 0; 2 d²up/dy² = 0; 3 `fmiy` = 0; 4 `lzflux`; 5 `utorave`; else `xerrab` |
| `iflcore` (`bbb/pandf_boundary.m:1772`) | 0 `tcoree`/`tcorei`; 1 `pcoree`/`pcorei`; −1 zero gradient |
| `istgcore` (`bbb/pandf_boundary.m:2020`) | 0 ti·`cftgticore`; 1 `tgcore`; 2 `cfalbedo` flux; else zero gradient |
| phi (`bbb/pandf_boundary.m:2104`, `bbb/pandf_boundary.m:2251`) | `lyphiix(1,ix)` scale length on core cells for every `isnewpot` (PF cells: `iphibcwiix`, below); `isnewpot` −1 (`bbb/pandf_boundary.m:2120`), −2 (`bbb/pandf_boundary.m:2131`); `isnewpot*isphion=1`: `iphibcc` 1-3 + midplane `icoreelec`/`eycore`; `isphicore0=1` sends core cells to `iphibcwi` |

**PF wall (iy = 0)**

| Selector | Values |
|---|---|
| `isnwconiix` (`bbb/pandf_boundary.m:1474`) | 0 zero flux (`ifluxni`) or zero gradient (impurities: `fnzysi`); 1 `nwalli`; 2 extrapolation; 3 `lyniix` + `nwimin` |
| `isupwiix` (`bbb/pandf_boundary.m:1579`) | 1 `fmiy` = 0; 2 dup/dy = 0; 3 `lyupix(1,ix,ifld)` (T119); else up = 0 |
| `istepfcix`/`istipfcix` (`bbb/pandf_boundary.m:1791`, `bbb/pandf_boundary.m:1842`) | 0 zero flux; 1 `tewalli`/`tiwalli`; 2 extrapolation ≥ `tbmin`; 3 `lyteix`/`lytiix`; 4 `bceew`/`bceiw` sheath-like (Ti: ion flux + `bcenw`, `cgengw`) |
| `istgpfcix` (`bbb/pandf_boundary.m:2044`) | 0 `tgwall`; 1 extrapolation; 2 `lytg(1,)`; 3 Maxwellian `cgengmw`; 4 half-Maxwellian; 5 `cftgtipfc` |
| `iphibcwiix` (`bbb/pandf_boundary.m:2110`, `bbb/pandf_boundary.m:2356`) | every `isnewpot` on PF cells with phi on at iy = 0 and 1 (T123; before, only `isnewpot=1`): 0 dphi/dy = 0; 1 `phintewi`·Te; 3 `lyphiix` (≡ 0 at 1e20); 4 `phiwi`; core cells only with `isphicore0 = isnewpot = 1` |
| gas (`bbb/pandf_boundary.m:1876`) | albedo `albedoi`; chemical sputtering `isch_sput`/`chemsputi`; ion sputtering `isi_sputpf`; `matwalli` + `recycwit(ix,·,jx)` > 0 recycling, < −1 `ngbackg`, ≤ 0 albedo, with `jx` the mesh region that holds the cell (`jxregion`, `bbb/pandf_boundary.m:5530`; T329); a puff without a material wall adds the source and puff fluxes to the row and keeps its albedo and sputtering terms (T129) |

**Outer wall (iy = ny+1).** Mirrors the PF wall: `isnwconoix` `bbb/pandf_boundary.m:2487`, `isupwoix` `bbb/pandf_boundary.m:2542`, `istewcix`/`istiwcix`
`bbb/pandf_boundary.m:2622`/`bbb/pandf_boundary.m:2645`, `istgwcix` `bbb/pandf_boundary.m:2779`, `iphibcwoix` `bbb/pandf_boundary.m:2838`. The differences:
- `iphibcwo` is read for every `isnewpot` (as `iphibcwi` on PF cells since T123); a value outside 0, 1, 3, 4 is refused by `ueinit` (T122).

**Plates**

| Selector | Values |
|---|---|
| `isextrnp` (`bbb/pandf_boundary.m:3189`) | 0 zero gradient; 1 extrapolation |
| `recylb`/`recyrb` (atoms `bbb/pandf_boundary.m:3155`, gas `bbb/pandf_boundary.m:3443`) | > 0 recycling; [−1, 0] albedo; (−2, −1) `nglfix`/`ngrfix`; ≤ −2 zero gradient. Also `is1D_gbx` and `isnglf`/`isngrf`. On a periodic core (`ixp1(nx,iy) = 1`, no plate in that row) the right inertial-atom row with `recyrb > 0` is the zero gradient (`bbb/pandf_boundary.m:3898`, T395); on a limiter's closed core rows every density row of the right guard cell is the zero gradient, and the left one's too (`closed_face`, T413) |
| `isbohmms`/`isupss` (`bbb/pandf_boundary.m:3250`) | Bohm or multispecies Bohm; `isupss` 1 supersonic, −1 slip, −2 extrapolation, −3 soft Bohm: plate-face up + ueb = 2 cs w/(cs + w), w = max(interior-face up + its ueb toward the plate, 0), both plates alike (T124) |
| `recycmlb` (`bbb/pandf_boundary.m:3230`) | > −9.9 up = −Rm·up(ion); (−10.1, −9.9] zero gradient; < −10.1 thermal flux |
| sheath (`bbb/pandf_boundary.m:3290`) | `ikapmod` 0 log κ / 1 `kappa()`; `isphilbc=1` phi = `phi0l`, else phi0 + κ·Te (`bctype`); `isnewpot=100` skips iy = 1, ny |
| `ibctepl`/`ibctipl` (and `r`) (`bbb/pandf_boundary.m:3361`, `bbb/pandf_boundary.m:3392`) | 1 sheath transmission; 0 `tepltl`/`tipltl`; 2 zero gradient; other values refused by `ueinit` (T122) |
| `isph_sput`/`sputtlb` (`bbb/pandf_boundary.m:3504`, `bbb/pandf_boundary.m:3539`) | 1 physical, 2 + chemical from ions, 3 + chemical from H neutrals; sputt ≥ 0 flux balance, [−9.9, 0) albedo, < −9.9 `ngplatlb` (with physical sputtering on too since T135, #26) |
| `istglb`/`istgrb` (`bbb/pandf_boundary.m:3568`, `bbb/pandf_boundary.m:4335`) | 0 `tgwall`; 1 extrapolation; 2 `xerrab`; 3 Maxwellian; 4 half-Maxwellian (needs `isupgon`, else refused by `ueinit`, T122); 5 `cftgtipltl` (`+threadprivate`, not `+input`) |
| `isfixlb`/`isfixrb` (`bbb/pandf_boundary.m:3015`, `bbb/pandf_boundary.m:3740`) | 1 fixed profiles, 2 symmetry plane. Family-level: `isfixlb` 2 in `slab_fixlb2`, 1 in `slab_fixlb1` (half slab, T16; coverage: the block for ni, up, te, ti, phi, gas and tg taken, with its rlimiter branches and `is1D_gbx = 1` (the gas and tg ones through slab_fixlb2's `set:isfixlb2-*` sets), `testing.md` → Coverage); `isfixrb` 2 in `slab_fixrb2`, 1 in `slab_fixrb1` (their mirrors, read from a `gridue.hdf5`, T236; `set:isfixrb2-*` sets, `set:isfixrb2-ng-rlimiter-is1dgbx` included). Since T301 (batch T107-B4) the two sides are coded as mirrors: `= 2` sets up = 0 on face 0 / face nx (rlimiter: `-cs` / `cs`), `= 1` sets `up(0) = upb*upbprof` / `up(nx) = -upb*upbprof` (a positive `upb` flows in on both sides; the dummy `up(nx+1)` keeps its own row), the gas rows loop over `ngsp` with the right plate's index `nxpt`, `is1D_gbx` acts on both sides, and the closed cut's up = 0 rows (face `ixpt2(1)` left, `ixpt1(1)` right, every core row, no `isupcore` gate) are written in `bouncon` after both plate routines (`bbb/pandf_boundary.m:36-68`), with `uug` = 0 on the cut face at the four gas sites (`bbb/pandf_gas_continuity.m:410`) and `sx` scaled there (`bbb/odesetup.m:1205`). A half slab with a core (`ixpt1 < 0`, or `ixpt2 > nx`, with `iysptrx1 > 0`) closes its cut for every `isfix` value and is wired singly connected (`bbb/odesetup.m:2710`; T230; `tests/yldot/test_setup_refusals.py`). By design: a value outside 0-2 is refused by `ueinit` (T122; before, the left plate took a negative one as 1 and the right ignored it), the albedo `albrb(iy,igsp,nxpt)`, the fy/dxnog reset at `ix2 = nx` (x-face arrays: face nx mirrors face 0), and the start profile for `isfixlb > 0` only (`restart = 0`). Known issues: `nibprof`/`upbprof`/`tebprof`/`tibprof` come from `yylb` only (`bbb/pandf_boundary.m:485`), so `isfixrb = 1` uses the left plate's radial distances (equal on a mirrored slab); the `iflcore = 1` core power walk includes guard cell 0 on a left half slab but not nx+1 on a right one (T390). Table and dispositions: T301's record (`isfix-table.md`), `tests/yldot/tools/mirror_check.py` |

## Time term on BC rows

Under nksol (`yl(neq+1) < 0`) or petsc, with `dtreal < 1e15` (`bbb/pandf.m:742`), `add_timestep` adds
`-(yl - ylodt)/dtuse` and the `(1 - fdt*xy)` factor to each row. With `isbcwdt = 0`, the default, it skips both on every
algebraic row (`iseqalg = 1`: guard cells, internal BC rows such as cuts, limiter and symmetry, and every phi row,
`bbb/pandf_boundary.m:189`), and the Jacobian skips their `-1/dtuse` (`bbb/oderhs.m:1172`); `set_dt` sets `dtuse = 1e20`
there through `set_dt_algebraic` (`bbb/oderhs.m:2652`, the one copy of the rule). With `isbcwdt = 0` it also skips the
`up` rows at `ix = nx` (`bbb/pandf.m:451`), except on a limiter's closed core rows, where face `nx` is interior
(`closed_face`, T413; `set_dt` the same, `bbb/oderhs.m:2435`). So `fdt*xy` acts on BC rows only with `isbcwdt = 1` (AIUE-254 D1, kept by
T136 (b); `bbb/bbb.v:179`). `get_fnrm(dt)` (`bbb/ext_neutrals.m:1169`) applies the same `dtuse` rule since T136, by the
same helper since T249, so it leaves `dtuse` as nksol's step has it; its return value is the same as with
`dtuse = dt` on the algebraic rows, since no row reads `dtuse` where the rule sets 1e20. The exception (T249, T400): with
`islimon ≠ 0` the merged limiter-pair rows at `ix_lim`, `iy = 1..min(ny, iy_lims-1)` (ni with `islbcn = 3`, te with
`islbce = 3`, ti with `islbci = 3`), keep the differential row's `dtuse` (the `model_dt` value, or `get_fnrm`'s `dt`), which their own time term in
`limiter_patch` reads; so the norm `get_fnrm` returns contains those rows' time terms, as nksol's residual does.
`tests/yldot/test_get_fnrm_timestep.py` checks both on the limiter annulus, and `tests/yldot/test_limiter_setup.py`
checks `set_dt`'s exception on the T249 reproducer.

## Known issues (page §7)

Each is filed under the epic AIUE-259 (2026-11-12); the key follows the number. Lines are
`bbb/pandf_boundary.m`.

1. AIUE-260: **fixed** (T109, T107-B3; it writes the gas zero gradient now): `bbb/pandf_boundary.m:3405` at 8d2f2ea9: the left plate, gas `recylb ≤ −2`, wrote `yldot(iv1)` (the Te row) with an ion-density difference; the gas
   row was unwritten. The right plate (`bbb/pandf_boundary.m:4241`) is correct. The stale `ifld` is 3 in d_mols (`nisp = 2`):
   the `--checkbounds` audit stopped there (AIUE-257, run 43355786083; AIUE-260 comment 10364), so d_mols
   `set:plate-mol-zerograd` was stored INVALID until yldot-data-v56.
2. AIUE-261: **fixed** (T110, T107-B2): impurity core `isnicore=3` wrote the stale `yldot(iv1)`, with the opposite sign to the hydrogen version; it showed only in local evaluations with `isjaccorall = 0` (d_c's locality pattern).
3. AIUE-262: **fixed** (T111, T107-B2): impurity core `isnicore=5` wrote a zero gradient into the stale `iv1`, normalised by `n0(ifld)`; it now writes the documented `lynicore`/`ncoremin` rows into its own row.
4. AIUE-263: **fixed** (T112, T107-B1): `bbb/pandf_boundary.m:2463` outer wall, `ishymol` atoms used `sy(ix,0)` where `sy(ix,ny)` is meant.
5. AIUE-264: **fixed** (T113, T107-B1): `bbb/pandf_boundary.m:2464` used `recycwot(ix,1)` where the PF wall uses the molecules' `recycwit(ix,2,jx)`.
6. AIUE-265: **fixed** (T114, T107-B1): `bbb/pandf_boundary.m:1975` the molecular `nharmave` used `ng(ix,0,1)` twice.
7. AIUE-266: **fixed** (T115, T107-B2): the outer Tg extrapolation used `gyf(ix,ny)/gyf(ix,ny)`; it now uses
   `gyf(ix,ny-1)/gyf(ix,ny)`, as every other outer-wall extrapolation (Te `bbb/pandf_boundary.m:2628`).
8. AIUE-267: **fixed** (T116, T107-B2): the left Tg extrapolation used the radial `gyf`; it now uses `gxf`, as the right plate (`bbb/pandf_boundary.m:4339`).
9. AIUE-268: **fixed** (T117, T107-B1): `bbb/pandf_boundary.m:3549`, `bbb/pandf_boundary.m:4316`, `bbb/pandf_boundary.m:5236`, `bbb/pandf_boundary.m:5318` impurity gas was normalised by `n0(igsp)` instead of `n0g`.
10. AIUE-269: **fixed** (T118, T107-B2): option 5 of `istgpfc`/`istgwc` tested the scalar, not the per-cell array.
11. AIUE-270: **fixed** (T119, T107-B3): `lyupix` is read by `isupwiix`/`isupwoix = 3`; `isulyupx` is removed.
12. AIUE-271: `bbb/pandf_boundary.m:2272` `iphibcc` outside 1-3 stops with `xerrab`, so `dphi_iy1` and `isutcore` (`bbb/pandf_boundary.m:2328-2339`) are unreachable. Kept on purpose (T120, owner decision #15 delegated): the `> 3` branch set the non-`ixmp` core rows to `dphi_iy1`, rows that do not depend on phi, so the Jacobian was singular there (T332); `bbb.v` says so.
13. AIUE-272: `bbb/pandf_boundary.m:1340` inertial `isngcore=2` stops with `xerrab`. The diffusive-gas code for 2
    (`bbb/pandf_boundary.m:1891`) is unreachable too: `allocate` refuses `isngcore=2` for every gas (`bbb/odesetup.m:195`;
    corrected 2026-11-12, AIUE-272 comment 10361), so `.v`'s "refused by allocate (every gas)" (T131) holds for both.
14. AIUE-273: **fixed** (T122, T107-B3; `isnwconi`/`isnwcono` by T410, T107-B5): `ueinit`'s `chkbcsel` refuses the
    values with no `else`. The selectors with no `else` were `isnwconi`/`o`, `istepfc`/`istipfc`/
    `istewc`/`istiwc`, `iphibcwo`, `ibctep*`/`ibctip*`, diffusive `isngcore`, `istgpfc`/`istgwc` < 0, `istglb=4`
    without `isupgon`, and `ikapmod`.
15. AIUE-274: **fixed** (T123, T107-B3): `iphibcwi` acts on PF cells for every `isnewpot`, as `iphibcwo`; before, it needed
    `isnewpot=1`, which is why `iphibcwi=1/4` were INERT in the `isnewpot=0` families.
16. AIUE-275: **fixed** (T124, T107-B3): `isupss=−3` had a pole on the left and `rrv` only on the right; both plates now take the
    soft Bohm form (`bbb/pandf_boundary.m:3265`, `bbb/pandf_boundary.m:4024`).
17. AIUE-276: **fixed** (T125, T107-B1): Ti option 4 uses the ion flux on the PF wall (`bbb/pandf_boundary.m:1859`) and now on the outer wall
    too (`bbb/pandf_boundary.m:2662`; it used the electron flux).
18. AIUE-277: **fixed** (T126, T107-B1): the outer-wall atom albedo (`bbb/pandf_boundary.m:2476`) now uses the harmonic mean.
19. AIUE-278: Relaxation factors. **Fixed by T127** (batch T107-B0): every row below now uses its own equation's
    factor, bit-identical at `cnur* = 1`. `isupcore=4/5` uses `nurlxu` (`bbb/pandf_boundary.m:1546`); Ti `iflcore=−1`
    uses `nurlxi` (`bbb/pandf_boundary.m:1834`); the diffusive gas `isngcore=3/4` uses `nurlxg`
    (`bbb/pandf_boundary.m:1914`); PF and outer-wall Tg options 1-2 use `nurlxg` (`bbb/pandf_boundary.m:2051`,
    `bbb/pandf_boundary.m:2786`); the `dnull_patch` phi rows use `nurlxp` (`bbb/pandf_boundary.m:4628`). Left as
    they are: the dead `isngcore=2` row (`bbb/pandf_boundary.m:1905`, T333). Since T387 (batch T107-B5) every
    inertial-atom density row uses `nurlxg` and every ion density row `nurlxn` (the local `nurlxs` in the boundary
    routines' species loops).
20. AIUE-279: the PF corner at `ixrb` checked the `ixrb` cell's switch but wrote the `ixrb+1` row. **Fixed by T128**
    (batch T107-B0): the `ng`, `tg` and second `up` rows test their own cell, `ixrb+1` (`bbb/pandf_boundary.m:2205`,
    `bbb/pandf_boundary.m:2228`, `bbb/pandf_boundary.m:2236`); results differ only where the per-cell switches of the two cells differ.
21. AIUE-280: **fixed** (T129, T107-B1): a wall puff without a material wall replaced the whole equation; it now adds to the default row
    (`bbb/pandf_boundary.m:1409`, `bbb/pandf_boundary.m:2006`, `bbb/pandf_boundary.m:2482`, `bbb/pandf_boundary.m:2772`).
22. AIUE-282: Question: `bcel` weights by `isphion+isphiofft`, which could be 2. **Answered by T130**: ueinit refuses
    `isphion` with `isphiofft` (`bbb/odesetup.m:906`), so the sum is 0 or 1; a comment says so at both plates
    (`bbb/pandf_boundary.m:3339`, `bbb/pandf_boundary.m:3339`).
23. AIUE-285: `.v` documentation errors. **Fixed by T131** (batch T107-B0): the `istgcore` label and its "any other
    value", `isngcore` (2 refused, 4 zero gradient, "any other value"), the `tepltr`/`tipltr` selector names and
    `isphicore0`. `isupss` values and `iphibcwi` needing `isnewpot` fixed by T124 and T123 (batch T107-B3); still open: T120's text.
24. AIUE-286: Dead code. **T132** (batch T107-B0) removed `fluxsurfav2`/`fluxsurfav1` and the second fills of
    `isupwiix`/`isupwoix` in `setwallbcarrays`. The `isnewpot*isphion=1000` block (`bbb/pandf_boundary.m:2948`) stays
    for now (coordinator decision, owner away); its removal is T384.
25. AIUE-292: **fixed** (T133, T107-B2): impurity core `isnicore=4` was refused when the impurities are ion species (`isimpon`
    6, 7): the first core-ni loop ran over every ion and stopped on 4 before the impurity loop that codes it. The first loop
    now skips the impurity slots; the impurity loop ends in the same `xerrab` for other values. Seen in d_c (AIUE-257
    prototype, a62f121).
26. AIUE-295: **fixed** (T135, T107-B1; the test is now `sputtlb >= 0`, `bbb/pandf_boundary.m:3539`, right
    `bbb/pandf_boundary.m:4306`, and the limiter twins): the flux-balance test `sputtlb >= 0 .or. abs(sputflxlb) > 0` was always true with physical sputtering on (`isph_sput >= 1`), so a negative `sputtr` never reached the
    albedo (`bbb/pandf_boundary.m:3550`) or fixed-density (`bbb/pandf_boundary.m:3556`) branch and acted as a negative sputtering
    coefficient. Shown in d_c (AIUE-257 preview, 30c420d).
27. AIUE-298: **fixed** (T134, T107-B1; now `tg(ix,0,1)`, `bbb/pandf_boundary.m:1862`, signs kept): PF-wall Ti option 4 read `tg(ix,0,iigsp)`: `iigsp` is an ion index (`bbb/bbb.v:160`),
    `tg` is indexed by gas, and the outer wall uses gas 1 (`bbb/pandf_boundary.m:2665`). With one gas the read was out of bounds
    (`--checkbounds` stopped; d_only, ortho, slab_phi); with two it took gas 2's temperature (d_mols, d_c). AIUE-257 run 43355786083.
