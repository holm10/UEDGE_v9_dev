# Boundary conditions: options, models and known issues

The only live copy, for agents and people. The Confluence page `UEDGE boundary conditions: options, models and known
issues` (SD space, page 25067521) is a frozen archive copy as of 2026-11-18: it is no longer updated (owner, 2026-11-18,
tracker #5; until then the two named each other, AIUE-257 D-doc2). Compiled from code reading at `v9-develop` 4ff060d and **not yet reviewed
by the owner**: an issue marked *bug candidate* is unconfirmed. Before fixing one, or relying on what an option
means, ask the owner (CLAUDE.md, decision 23). The branch each yldot combination set takes is
its `reason` in `tests/yldot/combinations.toml` (AIUE-257); the archived page has the per-branch table as of then.

## Dispatch and guard cells

- `bouncon` (`bbb/pandf_boundary.m:4`) calls:
  - `iwall_boundary` (`bbb/pandf_boundary.m:1316`, iy = 0: the core where `isixcore(ix)=1`, the PF wall elsewhere);
  - `owall_boundary` (`bbb/pandf_boundary.m:2456`, iy = ny+1);
  - `left_boundary` (`bbb/pandf_boundary.m:3045`) and `right_boundary` (`bbb/pandf_boundary.m:3770`): the plates `ixlb(jx)` and `ixrb(jx)+1`;
  - `dnull_patch` (`bbb/pandf_boundary.m:4576`: `isudsym=1` or `dnXtarget`), `limiter_patch` (`bbb/pandf_boundary.m:4720`: `islimon`), `igas_patch`
    (`bbb/pandf_boundary.m:5670`: `igas=1`).
- `idalg` (`bbb/pandf_boundary.m:90`) marks the guard-cell equations algebraic.
- The limiter (`islimon`): `idalg` marks `ix_lim` and `ix_lim+1` algebraic for `iy = 1..ny` (`bbb/pandf_boundary.m:331`),
  and `up` at `ix_lim±1` for `iy ≥ iy_lims`. `limiter_patch` fills the closed field lines up to `iy_lims-1` and the
  SOL up to `ny-1`. Since T225 it closes `iy = ny` with a zero radial gradient, `y(ny) = y(ny-1)`, for `ni`, `up`, `te`,
  `ti`, `ng` and (T229) `tg` (`bbb/pandf_boundary.m:5492`). `phi` at `iy = ny` keeps the interior potential equation, which
  `calc_rhs` does not mask. Whether `iy = ny` should get the SOL limiter equations again, as before 37ba8249, is T228
  (kept on the YOLO line).
  - `chklimidx` (`bbb/odesetup.m:2301`, called by `nphygeo` and `ueinit`) refuses `ix_lim` outside 2..nx-2 (3..nx-2
    with `redopltvtag = 1` and `isnonog >= 1`): the pair's stencil reads `ix_lim-2..ix_lim+2` unguarded, and a pair touching a plate
    cell (`ix_lim = 1` or `nx-1`) leaves the atoms' iy = 0 row of that cell empty (T438, YOLO line).
  - `tg` (T229, YOLO line; the refusal in `ueinit` is gone): on closed field lines the pair follows `islbcg` (0: both
    cells the mean of the outer neighbours; else `ix_lim` the mean, `ix_lim+1` a copy); on the SOL faces `ix_lim` takes
    `istgrb` and `ix_lim+1` `istglb`, forms 0, 1 and 5 only (`chkbcsel` refuses 2-4 with `islimon`). limiter_d with
    `istgon = 1` needs `tgwall >= tgmin` (the deck's 0.025 eV is below the 0.03 eV floor: the outer-wall row
    `tg(1, ny+1)` and the form-0 targets fall onto `convert`'s floor, an empty Jacobian row, ILUT ierr -5); with
    `tgwall = 0.04` it takes a first step with form 5 (dtreal 1e-8) and form 0 (1e-10), not with form 1.
  - Still empty: the SOL `ng` rows at `iy < ny` of a gas species `igsp > nhgsp`, unless `isimpon` is 4..7 with
    `nzspt ≥ 1` (T225 plan review).
  - Tested by the yldot family `limiter_d` (T15): d_only's deck on the circular annulus (`mhdgeo = 2`) read from
    `gridue`, `ix_lim = 8`, `iy_lims = 5`, D ions and inertial atoms only, so the empty gas rows above do not arise
    there (owner, 2026-11-29). With `islbcn = 2` (the default before T431; refused by `chkbcsel` since T431 on the YOLO line, default 3) a limiter case cannot take a time step from a state with
    flow converging on the pair: the closed-field-line `ix_lim` row `fnix(ix_lim-1) = fnix(ix_lim+1)` is then an
    index-2 constraint (T249). `islbcn = 3` (or 0, 1) can on closed field lines; limiter_d's annulus has its own
    singularity (T395). The family's state is unrelaxed for these reasons.
    With `islimon = 0` the annulus takes no first step either (T395's probe P3b, in its record): T395 gave the
    right guard-cell atom density its own row (its Jacobian column was empty); the right plate loop also ran
    through the periodic core's rows (a Bohm row on the interior face `nx`, sheath rows at `nx+1`), T413.
  - **Closed core rows (T413, YOLO line):** `closed_face(ix,iy)` (`bbb/geometry.m:19`) is true at `ix = ixrb(1)` of a
    row that closes on itself (`mhdgeoe >= 0`, T426: the gridue limiter and, since T445, a periodic-core grid file of
    `mhdgeo = 1`; `nxpt = 1`, `ixmnbcl = ixmxbcl = 1`, `iysptrx < ny`, no `isfixlb`/`isfixrb`,
    `ixp1(ixrb,iy) = ixlb+1`; limiter_d's iy 0..4). There no site takes its plate form: `up(nx)` is the momentum
    balance with its time term (not algebraic in `idalg`, `add_timestep`, `set_dt`), the guard cells 0 and nx+1 get
    zero-gradient rows (`closed_row_guard`, `bbb/pandf_boundary.m`; ni in the density loops' first branch), and fqp, ex,
    the flux limits, the face averages, the non-orthogonal stencils of face and cell nx (`nonorthg`, T441) and the
    plate-only corrections at face nx are the interior ones; the X-point vertex mean takes cells 1 and nx on the closed
    row and keeps the plate guard cells on the SOL row above (T446), and `plateflux` and `engbal`'s `ckinfl` correction
    count no plate on closed rows (T440). limiter_d then
    takes its first step with `islbcn = 3` (the default since T431). The atoms' per-column flux limits
    (`odesetup.m` arrays) are read as the plain limits on closed rows (`flxlimpl`/`flxlimplv`, `bbb/geometry.m`; T439). A grid without plates (`ixmxbcl = 0`: the generated annulus, a
    core-only case) is not `closed_face`; since T445 its face nx keeps the interior flux limits (`odesetup.m` sets the
    plate's 1e20 only where `ixmnbcl`/`ixmxbcl = 1`) and up(nx) its time term. `isfixlb = 1` on a closed core is
    left as it was (T445 findings).
  - `islbcn = 3` (T249, `bbb/pandf_boundary.m:4795`; `docs/physics_specs/T249-limiter-conservative-pair-bc.md`): on
    the closed field lines the `ix_lim` ni row is the merged pair's particle balance,
    `(resco(ix_lim)+resco(ix_lim+1))/((vol(ix_lim)+vol(ix_lim+1))·n0)` minus its own time term
    `(ni − n_old)/(n0·dtuse)` (`isbcwdt = 0`, `dtreal < 1e15`, nksol or petsc), with the tip face closed: at
    `iy = iy_lims-1` (`iy_lims ≤ ny`) the row adds back the `fniy(ix_lim..ix_lim+1, iy_lims-1)` that `resco` subtracts,
    so no flux to the limiter's SOL guard cells enters it. The `ix_lim+1` row is the copy `n(ix_lim+1) = n(ix_lim)`.
    The row stays algebraic (`idalg` unchanged); its `dtuse` is a differential row's (Time term on BC rows, below).
  - `islbce = 3` and `islbci = 3` (T400, `bbb/pandf_boundary.m:4919`, `bbb/pandf_boundary.m:4996`; spec
    `docs/physics_specs/T400-limiter-pair-energy-gas-balance.md` on the guarded line, PR #221): the `ix_lim` te and ti
    rows are the same merged pair's energy balance, `resee` (`resei`) summed over the pair, with the tip face closed
    (adding back `feey`, `feiy`, and taking out that face's work and the tip row's radial viscous heating:
    `limiter_tip_work`, `bbb/pandf_boundary.m:5596`, which repeats formulas of `calc_srcmod` and the `wvh` loop, so a
    change there belongs in it too), less `1.5·T` times the pair's particle rate from `resco` (`rscalf`'s rescaling,
    `isflxvar = 0` and `isrscalf = 1`; with `isrscalfodt = 1`, T421 on the YOLO line, the interior rows take the old
    step's `T` there and these rows still the new one), minus its own time term as `islbcn = 3`'s; the `ix_lim+1` rows are value 2's
    copies. They read plasma quantities and `ylodt`, never the solution vector `yl`. `jhswitch = 1`'s Joule heating
    through the tip face is kept. They need `islbcn = 3` (Values outside an option list, below). `islbcg = 3` (T419, YOLO line) is the
    same merged-pair balance for a diffusive gas (`resng`, time term, ix_lim+1 copy, the tip add-back weighted as `resng`
    weights `fngy` for each `ineudif`; needs `islbcn = 3`). On a diffusive-gas limiter_d variant it steps with
    `islbci = islbce = 3`; with `islbci = 2` the ti pair falls onto `convert`'s `temin` floor in the first Newton
    iteration, whose zero derivative empties Jacobian rows (ILUT ierr -5; T419 findings).
- Each option writes the guard row of `yldot`, as `nurlx*·(target − value)/norm` or as a flux balance.
- In a Jacobian evaluation a wall row is built only when the window reaches it: `j3`/`isextr*`, `j7`, and
  `xcnearlb`/`xcnearrb`/`openbox`.
- The set-up routines run once, from `bbb/odesetup.m:1479-1485`:
  - `walsor` (`bbb/pandf_boundary.m:416`): wall gas sources `igasi`/`igaso`, albedos `albdsi`, material walls `matwsi`.
    PF sources skip every core cell (`isixcore = 1`, `bbb/pandf_boundary.m:566`, `bbb/pandf_boundary.m:610`; `wsmodi`
    likewise, `bbb/pandf_boundary.m:722`, `bbb/pandf_boundary.m:741`; the second X-point's core too since T329).
    A source's profile is cos(π(x − x0)/`wgasi`) over |x − x0| < `wgasi`/2 and zero beyond it, so a width narrower
    than the PF wall cuts it off inside the wall (`bbb/pandf_boundary.m:565-569, 598-612`; the yldot set
    `set:pfpuff-narrow`, `wgasi(1)` = 0.2 m, takes the cut-off branches, T20);
  - `pltsor` (`bbb/pandf_boundary.m:827`): plate sources and evaporation;
  - `recyprof` (`bbb/pandf_boundary.m:997`): recycling and albedo profiles, `sputtr`, tabulated `ndatlb`. `ndatlb`/`ndatrb`
    count points: the table loops run to `ndat - 1` (`bbb/pandf_boundary.m:1060`, `bbb/pandf_boundary.m:1086`; before T193, YOLO
    line, they read point `ndat + 1`, index 51 for `ndat = 50`; `ndat = 1` is refused since).
- **Wall-source coupling** (`wsmodi`, `bbb/pandf_boundary.m:685`; `wsmodo`, `bbb/pandf_boundary.m:758`), in the PF and outer-wall gas
  conditions of cells where `walsor` set the output flag `iscpli`/`iscplo` = 1 (not inputs; it does so for `ncpli(isor)` > 0
  or `cplsori(isor)` > 0, so a negative `ncpli` alone flags no cell). For source `isor` of the gas, `ncpli(isor)` = 0:
  none. k > 0: the albedo loss `(1 - albedoi)·ng·v·sy` summed over inner source `isor` is re-injected on the inner wall at source k, times `cplsori(k)`. -k (described in `bbb.v` since T194, YOLO line): the loss is that of
  the OUTER wall over outer source `isor`, re-injected on the inner wall at source k, times `cplsori(k)`. `ncplo` is
  the mirror with `cplsoro`. The re-injected flux is a wall sum, so it is outside the Jacobian window (code reading),
  races under OpenMP (T65) and had unchecked index ranges (T194: `walsor` refuses them since, YOLO line, `bbb/pandf_boundary.m:626`). Stored as `set:wscpl*` (tracker T23).

## Per-cell wall options (the trap)

`setwallbcarrays` (`bbb/odesetup.m:591`), called by `allocate` (`bbb/odesetup.m:339`), copies the scalar PF and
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
`istgpfcix`, `istgwcix` (0-5), `iphibcwiix`, `iphibcwoix` (0, 1, 3, 4); `isnwconiix` (non-core PF cells) and
`isnwconoix` (0-3, every ion species but the inertial atoms, since T410 on the YOLO line); diffusive `isngcore` (0, 1, 3, 4);
`istglb`/`istgrb = 4` without `isupgon`; `ibctepl`/`ipl`/`epr`/`ipr` (0-2); `ikapmod` (0, 1); `isfixlb`/`isfixrb`
(0-2); with `islimon /= 0` `islbcn` (0-3 since T249), `islbce`/`islbci` (0-3 since T400; 3 is refused
unless `islbcn = 3`), `islbcg` (0-3 since T419, 3 needs
`islbcn = 3`), `islbcp` (0-2) and `islbcu` (0-6). `islbcn = 2` is refused since T431.
Since T108 (YOLO line) also the sputtering inputs `isch_sput(igsp)` (0-7, every gas), `ipsputt_s` (1 or more) and
`ipsputt_e` (`nisp` or less; below `ipsputt_s` means no ion sputtering); `sputchem` (`api/sputt.m`) itself stops on an
option outside 1-7, which a caller reaches with `isch_sput = 0` and `isph_sput`/`isi_sputpf`/`isi_sputw`/`islim_sput` ≥ 2.
`tests/yldot/test_bc_selectors.py` runs one case per check on the guarded line; the YOLO line has no `tests/`, and
its T410 and T108 checks were probed by hand only (findings T410, T108). Not checked: the catch-all selectors and the ones that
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

The selectors with no `else` are listed under issue #14 below; all are refused since T122 (`isnwconi`/`isnwcono` since T410, YOLO line).

## Options (value: model). Lines are `bbb/pandf_boundary.m`

**Core (iy = 0, `isixcore=1`)**

| Selector | Values |
|---|---|
| `isnicore` (ions; `bbb/pandf_boundary.m:1492`) | 1 `ncore`; 0 flux `curcore`; 2 as 0 + `ncore` on `ixfixnc..+incixc`; 3 const ni + integral balance at `ix_fl_bc`: ion outflux = `curcore`/qe + `recycc(1)`·atom influx + 2·`recycc(2)`·molecule influx (`ishymol=1`, T331; a second hydrogenic ion: no neutral term; impurities: with `isrecyccimp = 1` (default 0) and `isimpon` ≥ 5 the highest charge state of impurity jz adds `recycc(nhgsp+jz)`·its own gas influx, T398 on the YOLO line; the sums run over the `isixcore` cells since T398/T409); 5 `lynicore`/`ncoremin`; 4 impurity-only `fnzysi`; else `xerrab`. With `isimpon` 5-7 the first loop skips the impurity slots (`bbb/pandf_boundary.m:1395`), which the impurity loop (`bbb/pandf_boundary.m:1679`) writes alone, every option into its own row (T110, T111, T133) |
| `isngcore` (inertial atoms `bbb/pandf_boundary.m:1406`; diffusive gas `bbb/pandf_boundary.m:1968`) | 0 albedo `albedoc`; 1 `ngcore`; 2 refused by `allocate` for every gas (#13; the diffusive gradient-length code is unreachable); 3 limited extrapolation; 4 zero gradient (diffusive); else zero gradient (inertial) or no equation (diffusive) |
| `isupcore` (`bbb/pandf_boundary.m:1610`) | 0 `upcore`; 1 dup/dy = 0; 2 d²up/dy² = 0; 3 `fmiy` = 0; 4 `lzflux`; 5 `utorave`; else `xerrab` |
| `iflcore` (`bbb/pandf_boundary.m:1849`) | 0 `tcoree`/`tcorei`; 1 `pcoree`/`pcorei`; −1 zero gradient. Since T409 (YOLO line) the core sums of `iflcore = 1`, `isupcore` 4/5 and `isnewpot` −2/1 run over the `isixcore` cells (`do ii = 0, nx+1`), no longer the `ixp1` walk from `ixc1` to `ix_fl_bc`; same cells and order where the two agree (all local cases), and the right half slab's guard cell nx+1 now counts |
| `istgcore` (`bbb/pandf_boundary.m:2097`) | 0 ti·`cftgticore`; 1 `tgcore`; 2 `cfalbedo` flux; else zero gradient |
| phi (`bbb/pandf_boundary.m:2181`, `bbb/pandf_boundary.m:2328`) | `lyphiix(1,ix)` scale length on core cells for every `isnewpot` (PF cells: `iphibcwiix`, below); `isnewpot` −1 (`bbb/pandf_boundary.m:2197`), −2 (`bbb/pandf_boundary.m:2208`); `isnewpot*isphion=1`: `iphibcc` 1-3 + midplane `icoreelec`/`eycore`; `isphicore0=1` sends core cells to `iphibcwi` |

**PF wall (iy = 0)**

| Selector | Values |
|---|---|
| `isnwconiix` (`bbb/pandf_boundary.m:1552`) | 0 zero flux (`ifluxni`) or zero gradient (impurities: `fnzysi`); 1 `nwalli`; 2 extrapolation; 3 `lyniix` + `nwimin` |
| `isupwiix` (`bbb/pandf_boundary.m:1657`) | 1 `fmiy` = 0; 2 dup/dy = 0 (YOLO line: the inertial atoms' `cony` on the face is 0 too, since with `isnonog` = 1 the face stencil otherwise leaves a viscous flux; same for `isupwoix` = 2; T303 fold; `bc_up_cony_wall` since T482); 3 `lyupix(1,ix,ifld)` (T119); else up = 0 |
| `istepfcix`/`istipfcix` (`bbb/pandf_boundary.m:1868`, `bbb/pandf_boundary.m:1919`) | 0 zero flux; 1 `tewalli`/`tiwalli`; 2 extrapolation ≥ `tbmin`; 3 `lyteix`/`lytiix`; 4 `bceew`/`bceiw` sheath-like (Ti: ion flux + `bcenw`, `cgengw`) |
| `istgpfcix` (`bbb/pandf_boundary.m:2121`) | 0 `tgwall`; 1 extrapolation; 2 `lytg(1,)`; 3 Maxwellian `cgengmw`; 4 half-Maxwellian; 5 `cftgtipfc` |
| `iphibcwiix` (`bbb/pandf_boundary.m:2187`, `bbb/pandf_boundary.m:2433`) | every `isnewpot` on PF cells with phi on at iy = 0 and 1 (T123; before, only `isnewpot=1`): 0 dphi/dy = 0; 1 `phintewi`·Te; 3 `lyphiix` (≡ 0 at 1e20); 4 `phiwi`; core cells only with `isphicore0 = isnewpot = 1` |
| gas (`bbb/pandf_boundary.m:1953`) | albedo `albedoi`; chemical sputtering `isch_sput`/`chemsputi`; ion sputtering `isi_sputpf`; `matwalli` + `recycwit(ix,·,jx)` > 0 recycling, < −1 `ngbackg`, ≤ 0 albedo, with `jx` the mesh region that holds the cell (`jxregion`, `bbb/pandf_boundary.m:5696`; T329); a puff without a material wall adds the source and puff fluxes to the row and keeps its albedo and sputtering terms (T129) |

**Outer wall (iy = ny+1).** Mirrors the PF wall: `isnwconoix` `bbb/pandf_boundary.m:2564`, `isupwoix` `bbb/pandf_boundary.m:2619`, `istewcix`/`istiwcix`
`bbb/pandf_boundary.m:2699`/`bbb/pandf_boundary.m:2722`, `istgwcix` `bbb/pandf_boundary.m:2856`, `iphibcwoix` `bbb/pandf_boundary.m:2915`. The differences:
- `iphibcwo` is read for every `isnewpot` (as `iphibcwi` on PF cells since T123); a value outside 0, 1, 3, 4 is refused by `ueinit` (T122).

**Plates**

| Selector | Values |
|---|---|
| `isextrnp` (`bbb/pandf_boundary.m:3326`) | 0 zero gradient; 1 extrapolation |
| `recylb`/`recyrb` (atoms `bbb/pandf_boundary.m:3231`, gas `bbb/pandf_boundary.m:3519`) | > 0 recycling; [−1, 0] albedo; (−2, −1) `nglfix`/`ngrfix`; ≤ −2 zero gradient. Also `is1D_gbx` and `isnglf`/`isngrf`. On a periodic core (`ixp1(nx,iy) = 1`, no plate in that row) every species' guard-cell density row is the zero gradient on a closed row (`closed_face`, T413, ahead of T395's atom branch `bbb/pandf_boundary.m:3972`, which still covers the layouts `closed_face` leaves out) |
| `isbohmms`/`isupss` (`bbb/pandf_boundary.m:3326`) | Bohm or multispecies Bohm; `isupss` 1 supersonic, −1 slip, −2 extrapolation, −3 soft Bohm: plate-face up + ueb = 2 cs w/(cs + w), w = max(interior-face up + its ueb toward the plate, 0), both plates alike (T124) |
| `recycmlb` (`bbb/pandf_boundary.m:3306`) | > −9.9 up = −Rm·up(ion); (−10.1, −9.9] zero gradient; < −10.1 thermal flux |
| sheath (`bbb/pandf_boundary.m:3366`) | `ikapmod` 0 log κ / 1 `kappa()`; `isphilbc=1` phi = `phi0l`, else phi0 + κ·Te (`bctype`); `isnewpot=100` skips iy = 1, ny |
| `ibctepl`/`ibctipl` (and `r`) (`bbb/pandf_boundary.m:3437`, `bbb/pandf_boundary.m:3468`) | 1 sheath transmission; 0 `tepltl`/`tipltl`; 2 zero gradient; other values refused by `ueinit` (T122) |
| `isph_sput`/`sputtlb` (`bbb/pandf_boundary.m:3580`, `bbb/pandf_boundary.m:3615`) | 1 physical, 2 + chemical from ions, 3 + chemical from H neutrals; sputt ≥ 0 flux balance, [−9.9, 0) albedo, < −9.9 `ngplatlb` (with physical sputtering on too since T135, #26) |
| `istglb`/`istgrb` (`bbb/pandf_boundary.m:3644`, `bbb/pandf_boundary.m:4414`) | 0 `tgwall`; 1 extrapolation; 2 `xerrab`; 3 Maxwellian; 4 half-Maxwellian (needs `isupgon`, else refused by `ueinit`, T122); 5 `cftgtipltl` (`+threadprivate`, not `+input`) |
| `isfixlb`/`isfixrb` (`bbb/pandf_boundary.m:3092`, `bbb/pandf_boundary.m:3815`) | 1 fixed profiles, 2 symmetry plane. Family-level: `isfixlb` 2 in `slab_fixlb2`, 1 in `slab_fixlb1` (half slab, T16; coverage: the block for ni, up, te, ti, phi, gas and tg taken, with its rlimiter branches and `is1D_gbx = 1` (the gas and tg ones through slab_fixlb2's `set:isfixlb2-*` sets), `testing.md` → Coverage); `isfixrb` 2 in `slab_fixrb2`, 1 in `slab_fixrb1` (their mirrors, read from a `gridue.hdf5`, T236; `set:isfixrb2-*` sets, `set:isfixrb2-ng-rlimiter-is1dgbx` included). Since T301 (batch T107-B4) the two sides are coded as mirrors: `= 2` sets up = 0 on face 0 / face nx (rlimiter: `-cs` / `cs`), `= 1` sets `up(0) = upb*upbprof` / `up(nx) = -upb*upbprof` (a positive `upb` flows in on both sides; the dummy `up(nx+1)` keeps its own row), the gas rows loop over `ngsp` with the right plate's index `nxpt`, `is1D_gbx` acts on both sides, and the closed cut's up = 0 rows (face `ixpt2(1)` left, `ixpt1(1)` right, every core row, no `isupcore` gate) are written in `bouncon` after both plate routines (`bbb/pandf_boundary.m:36-68`), with `uug` = 0 on the cut face at the four gas sites (the `ng_cf_vel_<v>` kernels since T481 C6, `ng_cf_vel_n` `bbb/pandf_gas_continuity.m:1158`) and `sx` scaled there (`bbb/odesetup.m:1281`). A half slab with a core (`ixpt1 < 0`, or `ixpt2 > nx`, with `iysptrx1 > 0`) closes its cut for every `isfix` value and is wired singly connected (`bbb/odesetup.m:2951`; T230; `tests/yldot/test_setup_refusals.py`); a one-legged single null, an X-point on a plate (`ixpt1 = 0` or `ixpt2 = nx`, not both: both is the periodic core) with its cut wired, is refused in `set_indirect_address` since T443 on the YOLO line (`walsor`'s iy = 0 walk never reached `ixrb`). By design: a value outside 0-2 is refused by `ueinit` (T122; before, the left plate took a negative one as 1 and the right ignored it), the albedo `albrb(iy,igsp,nxpt)`, the fy/dxnog reset at `ix2 = nx` (x-face arrays: face nx mirrors face 0), and the start profile for `isfixlb > 0` only (`restart = 0`). Known issues: `nibprof`/`upbprof`/`tebprof`/`tibprof` come from `yylb` only (`bbb/pandf_boundary.m:489`), so `isfixrb = 1` uses the left plate's radial distances (equal on a mirrored slab); the `iflcore = 1` core power walk included guard cell 0 on a left half slab but not nx+1 on a right one (T390; the sums run over `isixcore` since T409 on the YOLO line). Table and dispositions: T301's record (`isfix-table.md`), `tests/yldot/tools/mirror_check.py` |

## Time term on BC rows

Under nksol (`yl(neq+1) < 0`) or petsc, with `dtreal < 1e15` (`bbb/pandf.m:663`), `add_timestep` adds
`-(yl - ylodt)/dtuse` and the `(1 - fdt*xy)` factor to each row. With `isbcwdt = 0`, the default, it skips both on every
algebraic row (`iseqalg = 1`: guard cells, internal BC rows such as cuts, limiter and symmetry, and every phi row,
`bbb/pandf_boundary.m:189`), and the Jacobian skips their `-1/dtuse` (`bbb/oderhs.m:1260`); `set_dt` sets `dtuse = 1e20`
there through `set_dt_algebraic` (`bbb/oderhs.m:2817`, the one copy of the rule). With `isbcwdt = 0` it also skips the
`up` rows at `ix = nx` (`bbb/pandf.m:452`), except on a closed core row (`closed_face`, T413) or with no plate at ixrb
(`ixmxbcl = 0`, T445), where up(nx) is a differential row. So `fdt*xy` acts on BC rows only with `isbcwdt = 1` (AIUE-254 D1, kept by
T136 (b); `bbb/bbb.v:202`). `get_fnrm(dt)` (`bbb/ext_neutrals.m:1169`) applies the same `dtuse` rule since T136, by the
same helper since T249, so it leaves `dtuse` as nksol's step has it; its return value is the same as with
`dtuse = dt` on the algebraic rows, since no row reads `dtuse` where the rule sets 1e20. The exception (T249, T400): with
`islimon ≠ 0` the merged limiter-pair rows at `ix_lim`, `iy = 1..min(ny, iy_lims-1)` (ni with `islbcn = 3`, te with
`islbce = 3`, ti with `islbci = 3`),
keep the differential row's `dtuse` (the `model_dt` value, or `get_fnrm`'s `dt`), which their own time term in
`limiter_patch` reads; so the norm `get_fnrm` returns contains those rows' time terms, as nksol's residual does.
`tests/yldot/test_get_fnrm_timestep.py` checks both on the limiter annulus, and `tests/yldot/test_limiter_setup.py`
checks `set_dt`'s exception on the T249 reproducer.

## Known issues (page §7)

Each is filed under the epic AIUE-259 (2026-11-12); the key follows the number. Lines are
`bbb/pandf_boundary.m`.

1. AIUE-260: **fixed** (T109, T107-B3; it writes the gas zero gradient now): `bbb/pandf_boundary.m:3405` at 8d2f2ea9: the left plate, gas `recylb ≤ −2`, wrote `yldot(iv1)` (the Te row) with an ion-density difference; the gas
   row was unwritten. The right plate (`bbb/pandf_boundary.m:4320`) is correct. The stale `ifld` is 3 in d_mols (`nisp = 2`):
   the `--checkbounds` audit stopped there (AIUE-257, run 43355786083; AIUE-260 comment 10364), so d_mols
   `set:plate-mol-zerograd` was stored INVALID until yldot-data-v56.
2. AIUE-261: **fixed** (T110, T107-B2): impurity core `isnicore=3` wrote the stale `yldot(iv1)`, with the opposite sign to the hydrogen version; it showed only in local evaluations with `isjaccorall = 0` (d_c's locality pattern).
3. AIUE-262: **fixed** (T111, T107-B2): impurity core `isnicore=5` wrote a zero gradient into the stale `iv1`, normalised by `n0(ifld)`; it now writes the documented `lynicore`/`ncoremin` rows into its own row.
4. AIUE-263: **fixed** (T112, T107-B1): `bbb/pandf_boundary.m:2540` outer wall, `ishymol` atoms used `sy(ix,0)` where `sy(ix,ny)` is meant.
5. AIUE-264: **fixed** (T113, T107-B1): `bbb/pandf_boundary.m:2541` used `recycwot(ix,1)` where the PF wall uses the molecules' `recycwit(ix,2,jx)`.
6. AIUE-265: **fixed** (T114, T107-B1): `bbb/pandf_boundary.m:2052` the molecular `nharmave` used `ng(ix,0,1)` twice.
7. AIUE-266: **fixed** (T115, T107-B2): the outer Tg extrapolation used `gyf(ix,ny)/gyf(ix,ny)`; it now uses
   `gyf(ix,ny-1)/gyf(ix,ny)`, as every other outer-wall extrapolation (Te `bbb/pandf_boundary.m:2705`).
8. AIUE-267: **fixed** (T116, T107-B2): the left Tg extrapolation used the radial `gyf`; it now uses `gxf`, as the right plate (`bbb/pandf_boundary.m:4418`).
9. AIUE-268: **fixed** (T117, T107-B1): `bbb/pandf_boundary.m:3625`, `bbb/pandf_boundary.m:4395`, `bbb/pandf_boundary.m:5353`, `bbb/pandf_boundary.m:5435` impurity gas was normalised by `n0(igsp)` instead of `n0g`.
10. AIUE-269: **fixed** (T118, T107-B2): option 5 of `istgpfc`/`istgwc` tested the scalar, not the per-cell array.
11. AIUE-270: **fixed** (T119, T107-B3): `lyupix` is read by `isupwiix`/`isupwoix = 3`; `isulyupx` is removed.
12. AIUE-271: `bbb/pandf_boundary.m:2349` `iphibcc` outside 1-3 stops with `xerrab`, so `dphi_iy1` and `isutcore` (`bbb/pandf_boundary.m:2405-2416`) are unreachable. Kept on purpose (T120, owner decision #15 delegated): the `> 3` branch set the non-`ixmp` core rows to `dphi_iy1`, rows that do not depend on phi, so the Jacobian was singular there (T332); `bbb.v` says so.
13. AIUE-272: `bbb/pandf_boundary.m:1418` inertial `isngcore=2` stops with `xerrab`. The diffusive-gas code for 2
    (`bbb/pandf_boundary.m:1968`) is unreachable too: `allocate` refuses `isngcore=2` for every gas (`bbb/odesetup.m:197`;
    corrected 2026-11-12, AIUE-272 comment 10361), so `.v`'s "refused by allocate (every gas)" (T131) holds for both.
14. AIUE-273: **fixed** (T122, T107-B3; `isnwconi`/`isnwcono` by T410 on the YOLO line, which on the guarded line moves
    stored entries of the owner families): `ueinit`'s `chkbcsel` refuses the other values. The selectors with no `else` were `isnwconi`/`o`, `istepfc`/`istipfc`/
    `istewc`/`istiwc`, `iphibcwo`, `ibctep*`/`ibctip*`, diffusive `isngcore`, `istgpfc`/`istgwc` < 0, `istglb=4`
    without `isupgon`, and `ikapmod`.
15. AIUE-274: **fixed** (T123, T107-B3): `iphibcwi` acts on PF cells for every `isnewpot`, as `iphibcwo`; before, it needed
    `isnewpot=1`, which is why `iphibcwi=1/4` were INERT in the `isnewpot=0` families.
16. AIUE-275: **fixed** (T124, T107-B3): `isupss=−3` had a pole on the left and `rrv` only on the right; both plates now take the
    soft Bohm form (`bbb/pandf_boundary.m:3341`, `bbb/pandf_boundary.m:4103`).
17. AIUE-276: **fixed** (T125, T107-B1): Ti option 4 uses the ion flux on the PF wall (`bbb/pandf_boundary.m:1936`) and now on the outer wall
    too (`bbb/pandf_boundary.m:2739`; it used the electron flux).
18. AIUE-277: **fixed** (T126, T107-B1): the outer-wall atom albedo (`bbb/pandf_boundary.m:2553`) now uses the harmonic mean.
19. AIUE-278: Relaxation factors. **Fixed by T127** (batch T107-B0): every row below now uses its own equation's
    factor, bit-identical at `cnur* = 1`. `isupcore=4/5` uses `nurlxu` (`bbb/pandf_boundary.m:1624`); Ti `iflcore=−1`
    uses `nurlxi` (`bbb/pandf_boundary.m:1911`); the diffusive gas `isngcore=3/4` uses `nurlxg`
    (`bbb/pandf_boundary.m:1991`); PF and outer-wall Tg options 1-2 use `nurlxg` (`bbb/pandf_boundary.m:2128`,
    `bbb/pandf_boundary.m:2863`); the `dnull_patch` phi rows use `nurlxp` (`bbb/pandf_boundary.m:4687`). Left as
    they are: the dead `isngcore=2` row (`bbb/pandf_boundary.m:1982`, T333), and, until T387 (YOLO line), the inertial-atom
    density rows, which mixed `nurlxg` and `nurlxn` under one selector. Since T387 every inertial-atom density row takes
    `nurlxg`: the atom branches directly, the species-generic rows (corner resets, `isfixlb`/`isfixrb`, `dnull_patch`,
    `limiter_patch`) through a local `nurlxs` set per `ifld`; bit-identical at `cnurn = cnurg`.
20. AIUE-279: the PF corner at `ixrb` checked the `ixrb` cell's switch but wrote the `ixrb+1` row. **Fixed by T128**
    (batch T107-B0): the `ng`, `tg` and second `up` rows test their own cell, `ixrb+1` (`bbb/pandf_boundary.m:2282`,
    `bbb/pandf_boundary.m:2305`, `bbb/pandf_boundary.m:2313`); results differ only where the per-cell switches of the two cells differ.
21. AIUE-280: **fixed** (T129, T107-B1): a wall puff without a material wall replaced the whole equation; it now adds to the default row
    (`bbb/pandf_boundary.m:1487`, `bbb/pandf_boundary.m:2083`, `bbb/pandf_boundary.m:2559`, `bbb/pandf_boundary.m:2849`).
22. AIUE-282: Question: `bcel` weights by `isphion+isphiofft`, which could be 2. **Answered by T130**: ueinit refuses
    `isphion` with `isphiofft` (`bbb/odesetup.m:956`), so the sum is 0 or 1; a comment says so at both plates
    (`bbb/pandf_boundary.m:3415`, `bbb/pandf_boundary.m:3415`).
23. AIUE-285: `.v` documentation errors. **Fixed by T131** (batch T107-B0): the `istgcore` label and its "any other
    value", `isngcore` (2 refused, 4 zero gradient, "any other value"), the `tepltr`/`tipltr` selector names and
    `isphicore0`. `isupss` values and `iphibcwi` needing `isnewpot` fixed by T124 and T123 (batch T107-B3); still open: T120's text.
24. AIUE-286: Dead code. **T132** (batch T107-B0) removed `fluxsurfav2`/`fluxsurfav1` and the second fills of
    `isupwiix`/`isupwoix` in `setwallbcarrays`. The `isnewpot*isphion=1000` block (`bbb/pandf_boundary.m:3025`) stays
    for now (coordinator decision, owner away); its removal is T384.
25. AIUE-292: **fixed** (T133, T107-B2): impurity core `isnicore=4` was refused when the impurities are ion species (`isimpon`
    6, 7): the first core-ni loop ran over every ion and stopped on 4 before the impurity loop that codes it. The first loop
    now skips the impurity slots; the impurity loop ends in the same `xerrab` for other values. Seen in d_c (AIUE-257
    prototype, a62f121).
26. AIUE-295: **fixed** (T135, T107-B1; the test is now `sputtlb >= 0`, `bbb/pandf_boundary.m:3615`, right
    `bbb/pandf_boundary.m:4385`, and the limiter twins): the flux-balance test `sputtlb >= 0 .or. abs(sputflxlb) > 0` was always true with physical sputtering on (`isph_sput >= 1`), so a negative `sputtr` never reached the
    albedo (`bbb/pandf_boundary.m:3626`) or fixed-density (`bbb/pandf_boundary.m:3632`) branch and acted as a negative sputtering
    coefficient. Shown in d_c (AIUE-257 preview, 30c420d).
27. AIUE-298: **fixed** (T134, T107-B1; now `tg(ix,0,1)`, `bbb/pandf_boundary.m:1939`, signs kept): PF-wall Ti option 4 read `tg(ix,0,iigsp)`: `iigsp` is an ion index (`bbb/bbb.v:183`),
    `tg` is indexed by gas, and the outer wall uses gas 1 (`bbb/pandf_boundary.m:2742`). With one gas the read was out of bounds
    (`--checkbounds` stopped; d_only, ortho, slab_phi); with two it took gas 2's temperature (d_mols, d_c). AIUE-257 run 43355786083.
