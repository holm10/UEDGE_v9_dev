# Physics model index — what is implemented, where, and how it is switched

Load this module before planning, specifying, implementing or reviewing anything that touches an equation. It is
the map from **a model** to **its switches, its code and its spec**. A new agent uses it to find out what already
exists before proposing something new.

## How this index stays true

- **`uedge-implementer`** adds or updates a row in the same ticket that lands a model or changes its switches,
  defaults or location (commit trailer `AI-layer: code-facts`, see `branching.md`).
- **`uedge-physics`** checks this index first, and states in the spec which row it adds or changes.
- **`uedge-reviewer`** (implementation stage) fails the review if a landed model has no row, or if a row is wrong.
- Every `path:line` reference here is guarded by the drift check (`.claude/hooks/check_context_refs.py`).
- Rows marked *pre-spec* describe physics that predates `docs/physics_specs/`. When a ticket touches one, it writes
  the spec link it has, or leaves *pre-spec*.
- **Rows name their guards.** A model landed through `physics-change.md` lists each guard switch in Switches, marked
  `(guard)`, with the value that turns it on; Default is each guard's current default (off when it lands), and the
  flip PR of a guard changes it. The guard's declared blocks are in the spec's Expected impact, which the row links.

## Equations (the residuals `pandf` assembles)

| Equation | Switch (`bbb/bbb.v`) | Default | Transport / sources | Residual |
|---|---|---|---|---|
| Ion continuity | `isnion` `bbb/bbb.v:271` | on | `calc_plasma_transport` `bbb/pandf_plasma_continuity.m:1215` (stage 22: the `ni_fx_*`/`ni_fy_*` kernels below it, T481 C3), `calc_volumetric_sources` `bbb/pandf_plasma_continuity.m:143` (stage 14: rate, source and pair terms, T481 C4) | `calc_plasma_particle_residuals` `bbb/pandf_plasma_continuity.m:1022` (stage 31: `ni_asm`, T481 C5) |
| Parallel ion momentum | `isupon` `bbb/bbb.v:272` | on | `calc_plasma_momentum` `bbb/pandf_plasma_momentum.m:210`, `calc_friction` `bbb/pandf_plasma_momentum.m:1089`, `calc_plasma_viscosities` `bbb/pandf_plasma_momentum.m:2519` | `calc_plasma_momentum_residuals` `bbb/pandf_plasma_momentum.m:718` |
| Electron energy | `isteon` `bbb/bbb.v:276` | on | `calc_plasma_energy` `bbb/pandf_plasma_energy.m:7`, `calc_plasma_heatconductivities` `bbb/pandf_plasma_energy.m:1387` (YOLO line: the radial v·∇p_e work in `calc_srcmod` takes each radial face's own `vey`, T435, moves defaults; `isfoldan = 1` (default, T464-17, moves defaults) drops the anomalous `vydd` part of the radial v·∇p_e and of the ions' `isgpye = 0` v·∇p_i (`veyanom` in `bbb/pandf_plasma_continuity.m`, mirrored in `limiter_tip_work`), so `floye`/`floyi` (`cfloye`/`cfloyi` 2.5 or 1.5) carry that energy conservatively; on non-orthogonal faces it also drops `vex`'s `-vytan` part (the poloidal projection of the same flux) from `calc_srcmod`'s `t1new`, and `floxe` convects it with the ions' charge-weighted `vytan` (T464-23, moves defaults); `cfloye`/`cfloyi` also set the energy per particle of the `-vytan` parts of `floxe` and `floxi` whatever `isfoldan` (T464-23, default results unchanged); `isfoldan = 0` is the old form, `isfoldani = 0` keeps the ion half (the ions' `vydd` term) unfolded, T464-23; the Joule-heating option `jhswitch` (which counted J·E twice) is removed, T464-12; `isgpye = 1, 2` (old B2, Knoll) are retired: `ueinit` stops on any `isgpye` other than 0, T464-23; feex/feix are recomputed whatever `isteon`/`istion`, T137) | `calc_plasma_energy_residuals` `bbb/pandf_plasma_energy.m:1157` |
| Ion energy | `istion` `bbb/bbb.v:277` | on | as electron energy, plus `calc_plasma_equipartition` `bbb/pandf_plasma_energy.m:1704` | `calc_plasma_energy_residuals` |
| Neutral gas density | `isngon` `bbb/bbb.v:278` | on | stage 15, by `ineudif`: `neudif` `bbb/pandf_gas_continuity.m:27` (1), `neudifpg` `bbb/pandf_gas_continuity.m:114` (2, and always with the parallel RHS), `neudifl` (3), `neudifo` (else), each a dispatch of the `ng_cf_*`, `ng_fx_*`, `ng_fy_*` kernels below them (T481 C6) | `calc_gas_continuity_residuals` `bbb/pandf_gas_continuity.m:226` (stage 32: `ng_asm`, `ng_asm_mcflux`, `ng_src_gbox`, T481 C6) |
| Neutral gas energy | `istgon` `bbb/bbb.v:279` | off | `calc_gas_energy` `bbb/pandf_gas_energy.m:589`, `engbalg` `bbb/pandf_gas_energy.m:11` (YOLO line: `isgpgyfix` `bbb/bbb.v:413`, default 1, T464-18 / tracker issue 495, moves defaults where `istgon = 1` and `ineudif = 2` with a radial gas flow: `segc`'s radial v·∇p_g divides the face pressure difference by `dynog` (`bbb/pandf_gas_energy.m:75`; it multiplied; with other `ineudif` there are no face pressures and no radial term), and the cross-field part of the ion-atom relative-flow heating (`seik`, `seak`, `seadh`; `cfnidhgy`, `cfnidhg2`) is the gas closure's friction work, L v² averaged over the cell's two faces of each direction (`bbb/pandf_plasma_energy.m:852`), with L the flux-limit factor `flimgx`, `flimgy` (`bbb/bbb.v:1821`) that `ng_cf_x_pg` and `ng_cf_y_pg` store; the parallel part is unchanged; `isgpgyfix = 0` is the old form) | `calc_gas_energy_residuals` `bbb/pandf_gas_energy.m:345` |
| Potential | `isphion` `bbb/bbb.v:280` | off | `calc_currents` `bbb/pandf_potencur.m:39`, `calc_fqp` `bbb/pandf_potencur.m:313` | `calc_potential_residuals` `bbb/pandf_potencur.m:656` |

Boundary conditions for all equations: `bouncon` `bbb/pandf_boundary.m:4`, which dispatches to
`iwall_boundary`, `owall_boundary`, `left_boundary` and `right_boundary` (`bbb/pandf_boundary.m:1165`).
Every selector, its options and the known issues: `boundary-conditions.md`.

## Models

| Model | Switches (`bbb/bbb.v`) | Default | Main code | Spec |
|---|---|---|---|---|
| Inertial (parallel-momentum) neutrals | `isupgon` `bbb/bbb.v:275` (most code tests only `isupgon(1)`); the atoms become ion species `iigsp` (`bbb/odesetup.m:977-978`), evolved under `isnion(iigsp)` and `isupon(iigsp)`, with `ng(,,1)` a copy of `ni(,,iigsp)` (`bbb/convert.m:284-286`); atom temperature `tg(,,1)` evolved if `istgon(1) = 1` (`bbb/bbb.v:279`), else set from `ti` (owner, 2026-10-22; `uedge-gotchas.md` → Model layout) | off | `bbb/pandf_gas_continuity.m`, `bbb/pandf_plasma_momentum.m` | pre-spec |
| Molecular hydrogen | `ishymol` `bbb/bbb.v:174` (needs `nhgsp=2`); CRUMPET rates `ismolcrm` `bbb/bbb.v:315` | off; CRUMPET on | `bbb/pandf_gas_*.m`, `bbb/pandf_plasma_energy.m`, `bbb/oderhs.m` | pre-spec |
| Impurities (fixed fraction / multi-charge-state) | `isimpon` `bbb/bbb.v:3965` | off | `api/` (rates, sputtering, `fmombal`), `bbb/pandf_plasma_momentum.m`, `bbb/pandf_plasma_energy.m` | pre-spec |
| Volume recombination | `isrecmon` `bbb/bbb.v:85`, `cfrecom` `bbb/bbb.v:88` | off | `bbb/pandf_plasma_continuity.m`, `bbb/pandf_plasma_energy.m` | pre-spec |
| Drifts: E×B, ∇B, diamagnetic, B×∇T | `cf2ef` `bbb/bbb.v:432`, `cfyef` `bbb/bbb.v:433`, `cftef` `bbb/bbb.v:434`, `cf2bf` `bbb/bbb.v:435`, `cfydd` `bbb/bbb.v:446`, `cfbgt` `bbb/bbb.v:429` | off (0.) | `calc_driftterms` `bbb/pandf_potencur.m:1267` | pre-spec |
| Slab or annulus mesh from a gridue file (YOLO line, T426) | `mhdgeo` `bbb/bbb.v:3167` = 1 with `geometry` `com/com.v:256` = "slab" or "annulus" and `gengrid` = 0; the physics reads `mhdgeoe` `bbb/bbb.v:3178` | off ("snull") | `setmhdgeoe` `bbb/geometry.m:111` (called by `ueinit`, `nphygeo`, `globalmesh`): "slab" is `mhdgeoe = -1` (1 m deep, the curvature and grad-B block `bbb/geometry.m:1284` skipped, `epsneo` = 1e-100, no closed core rows), "annulus" `mhdgeoe = 0` (2πR deep, curvature and grad-B factors computed, as `mhdgeo = 0`: the owner, 2026-12-11; the ticket's scope said 1 m); refuses `gengrid = 1` with the names, and a slab with `nxpt = 2` | none (derivation note in T426's YOLO findings) |
| Potential from toroidal momentum balance | `isnewpot` `bbb/bbb.v:287` | off | `bbb/pandf_potencur.m`, `bbb/pandf_boundary.m` | pre-spec |
| Sheath energy transmission | `bcee` `bbb/bbb.v:2127`, `bcei` `bbb/bbb.v:2129` | 4.0 / 2.5 | `bbb/pandf_boundary.m` | pre-spec |
| Parallel heat-flux limits | `flalfe` `bbb/bbb.v:1500`, `flalfi` `bbb/bbb.v:1501` | 0.21 | `calc_plasma_heatconductivities` | pre-spec |
| Anomalous radial transport | `kye` `bbb/bbb.v:1524`, `kyi` `bbb/bbb.v:1531`, `dif_use` `bbb/bbb.v:2265`, `isbohmcalc` `bbb/bbb.v:1488` | constant | `calc_plasma_diffusivities` `bbb/pandf_plasma_momentum.m:2034` (kernels `co_diff_bohm`, `co_diff_bohmave`, `co_diff_bscal`, `co_diff_betap`, T482) | pre-spec |
| Turbulence-based transport | `isturbnloc` `bbb/bbb.v:1681` (group `Turbulence`) | 1, only used when the turbulence model is active | `turbdif` `bbb/turbulence.m:306` | pre-spec |
| Interspecies friction / thermal force | `isofric` `bbb/bbb.v:264`, `cfgti` `bbb/bbb.v:2193` | new form / 1.0 | `calc_friction` (kernels `xp_fric_ei`, `up_cf_mombal`, `up_cf_mombalni`, `up_cf_upi`, T482), `isofric = 1`: `xp_fric_ii` (stage 33), `mombal` `bbb/pandf_plasma_momentum.m:1818` | pre-spec |
| Viscosity | `cfvisx` `bbb/bbb.v:392`, `cfvisy` `bbb/bbb.v:393`; `isqshcons` in `bbb/bbb.v` (UEpar; guard, on at 1, YOLO line T478: the inertial atoms' radial limiter `qsh` takes `cony`'s mean of gy and `fd2tra`'s non-orthogonal difference, T303-2) | 1.0 | `calc_plasma_viscosities`, kernels `co_vis_atom` and `co_vis_ion` (T482; `isgxvon` other than 0, 1 refused in `ueinit`) (YOLO line: the ion viscosity and `etaper` read loglambda, an x-face value, as the mean of the cell's two faces, T302; the inertial atoms' `visy` is the value at the face corner (ix+1/2, iy+1/2): `cony` reads it once (`up_cf_tra_y`, T482), T303, and is zero on a wall face whose up BC is zero-gradient (`isupwiix`/`isupwoix` = 2; with `isnonog` = 1 the face stencil otherwise leaves a wall momentum flux, the T303 fold), the viscous heating `wvh` and the `fety` diagnostic as corner means, T449; at a cut the cells above the face are those above ix and ix2, T304; `fmixy`'s orthogonal-part distance is unchanged (`isgxvon` selects; T457 tried and reverted); default-off `isfmixyvis = 1` gives the atoms' `fmixy` `min(visx,visy)`, so its orthogonal part cancels `fmix`'s where the poloidal flux limit makes `visx < visy`, T423) | pre-spec |
| Smooth upwind in `fd2tra` (YOLO line, T478) | `cfupwsm` (guard, on at > 0; 0.01 suggested) in `bbb/bbb.v` (UEpar) | 0 (upwind) | `fd2tra` `bbb/oderhs.m` (`meth` 3, x and y, orthogonal and `isnonog`): \|f\| of the upwind term becomes sqrt(f²+e²), e = `cfupwsm`·\|dif\| of the face, so a face flux through zero no longer kinks the residual (T465-B, C); a face with dif = 0 keeps its kink; `meth` 4/5 and upwinding outside `fd2tra` are untouched | none (YOLO line) |
| Monte-Carlo neutral coupling | `ismcnon` `bbb/bbb.v:2422` | off | `bbb/ext_neutrals.m`, `initialize_ismcnon` `bbb/pandf_plasma_continuity.m:7` | pre-spec |
| Neoclassical transport (NCLASS) | `ncl/ncl.v` | off | `ncl/ncl_driver.m` | pre-spec |
| Limiter pair, closed field lines: merged-pair particle and energy balances (`com.islimon = 1`) | `islbcn` `bbb/bbb.v:854` (guard, on at 3); `islbce` `bbb/bbb.v:865` and `islbci` `bbb/bbb.v:871` (guards, on at 3; need `islbcn = 3`); `islbcg` `bbb/bbb.v:877` (gas, on at 3, T419 on the YOLO line; needs `islbcn = 3`) | 3 (2 refused, T431, YOLO line), 2, 2 | `limiter_patch` `bbb/pandf_boundary.m:4569` (the `islbcn = 3` branch `bbb/pandf_boundary.m:4644`, `islbce = 3` `bbb/pandf_boundary.m:4768`, `islbci = 3` `bbb/pandf_boundary.m:4845`); the closed tip face's work, left out of the energy rows, in `limiter_tip_work` `bbb/pandf_boundary.m:5445`; the merged rows' `dtuse` in `set_dt_algebraic` `bbb/oderhs.m:2817` (called by `set_dt` and `get_fnrm`); the refusal in `chkbcsel` `bbb/odesetup.m:2389` | `docs/physics_specs/T249-limiter-conservative-pair-bc.md`, `docs/physics_specs/T400-limiter-pair-energy-gas-balance.md` (guarded line) |
| Impurity own-gas core recycling, `isnicore = 3` (highest charge state) | `isrecyccimp` `bbb/bbb.v:1061` (guard, on at 1; with `recycc(nhgsp+jz)`, `isimpon` ≥ 5) | 0 | the impurity `isnicore = 3` row of `iwall_boundary` (`bbb/pandf_boundary.m:1561`) | `docs/physics_specs/T398-impurity-core-own-gas-recycling.md` (guarded line, untracked there; YOLO findings T398) |

## Adding a row

```
| <Model> | `<switch>` `bbb/bbb.v:<line>` | <default> | `<routine>` `<file>:<line>` | `docs/physics_specs/<x>.md` |
```

- Cite the `.v` line of each switch (a guard: `` `cf<x>` `bbb/bbb.v:<line>` (guard, on at 1) ``) and the first line of
  each routine. Then run
  `uv run .claude/hooks/check_context_refs.py` and lock the new references with `--update` after checking them.
- A model that changes defaults also notes the moved reference cases in its spec. This table states only the new default.
