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
| Ion continuity | `isnion` `bbb/bbb.v:225` | on | `calc_plasma_transport` `bbb/pandf_plasma_continuity.m:1087`, `calc_volumetric_sources` `bbb/pandf_plasma_continuity.m:143` | `calc_plasma_particle_residuals` `bbb/pandf_plasma_continuity.m:1014` |
| Parallel ion momentum | `isupon` `bbb/bbb.v:226` | on | `calc_plasma_momentum` `bbb/pandf_plasma_momentum.m:155`, `calc_friction` `bbb/pandf_plasma_momentum.m:568`, `calc_plasma_viscosities` `bbb/pandf_plasma_momentum.m:1493` | `calc_plasma_momentum_residuals` `bbb/pandf_plasma_momentum.m:370` |
| Electron energy | `isteon` `bbb/bbb.v:230` | on | `calc_plasma_energy` `bbb/pandf_plasma_energy.m:7`, `calc_plasma_heatconductivities` `bbb/pandf_plasma_energy.m:1267` | `calc_plasma_energy_residuals` `bbb/pandf_plasma_energy.m:983` |
| Ion energy | `istion` `bbb/bbb.v:231` | on | as electron energy, plus `calc_plasma_equipartition` `bbb/pandf_plasma_energy.m:1578` | `calc_plasma_energy_residuals` |
| Neutral gas density | `isngon` `bbb/bbb.v:232` | on | `neudif` `bbb/pandf_gas_continuity.m:19`, `neudifpg` `bbb/pandf_gas_continuity.m:501` | `calc_gas_continuity_residuals` `bbb/pandf_gas_continuity.m:1031` |
| Neutral gas energy | `istgon` `bbb/bbb.v:233` | off | `calc_gas_energy` `bbb/pandf_gas_energy.m:565`, `engbalg` `bbb/pandf_gas_energy.m:11` | `calc_gas_energy_residuals` `bbb/pandf_gas_energy.m:317` |
| Potential | `isphion` `bbb/bbb.v:234` | off | `calc_currents` `bbb/pandf_potencur.m:39`, `calc_fqp` `bbb/pandf_potencur.m:313` | `calc_potential_residuals` `bbb/pandf_potencur.m:656` |

Boundary conditions for all equations: `bouncon` `bbb/pandf_boundary.m:4`, which dispatches to
`iwall_boundary`, `owall_boundary`, `left_boundary` and `right_boundary` (`bbb/pandf_boundary.m:1240`).
Every selector, its options and the known issues: `boundary-conditions.md`.

## Models

| Model | Switches (`bbb/bbb.v`) | Default | Main code | Spec |
|---|---|---|---|---|
| Inertial (parallel-momentum) neutrals | `isupgon` `bbb/bbb.v:229` (most code tests only `isupgon(1)`); the atoms become ion species `iigsp` (`bbb/odesetup.m:927-928`), evolved under `isnion(iigsp)` and `isupon(iigsp)`, with `ng(,,1)` a copy of `ni(,,iigsp)` (`bbb/convert.m:282-284`); atom temperature `tg(,,1)` evolved if `istgon(1) = 1` (`bbb/bbb.v:233`), else set from `ti` (owner, 2026-10-22; `uedge-gotchas.md` → Model layout) | off | `bbb/pandf_gas_continuity.m`, `bbb/pandf_plasma_momentum.m` | pre-spec |
| Molecular hydrogen | `ishymol` `bbb/bbb.v:152` (needs `nhgsp=2`); CRUMPET rates `ismolcrm` `bbb/bbb.v:269` | off; CRUMPET on | `bbb/pandf_gas_*.m`, `bbb/pandf_plasma_energy.m`, `bbb/oderhs.m` | pre-spec |
| Impurities (fixed fraction / multi-charge-state) | `isimpon` `bbb/bbb.v:3917` | off | `api/` (rates, sputtering, `fmombal`), `bbb/pandf_plasma_momentum.m`, `bbb/pandf_plasma_energy.m` | pre-spec |
| Volume recombination | `isrecmon` `bbb/bbb.v:62`, `cfrecom` `bbb/bbb.v:65` | off | `bbb/pandf_plasma_continuity.m`, `bbb/pandf_plasma_energy.m` | pre-spec |
| Drifts: E×B, ∇B, diamagnetic, B×∇T | `cf2ef` `bbb/bbb.v:369`, `cfyef` `bbb/bbb.v:370`, `cftef` `bbb/bbb.v:371`, `cf2bf` `bbb/bbb.v:372`, `cfydd` `bbb/bbb.v:383`, `cfbgt` `bbb/bbb.v:365` | off (0.) | `calc_driftterms` `bbb/pandf_potencur.m:1267` | pre-spec |
| Potential from toroidal momentum balance | `isnewpot` `bbb/bbb.v:241` | off | `bbb/pandf_potencur.m`, `bbb/pandf_boundary.m` | pre-spec |
| Sheath energy transmission | `bcee` `bbb/bbb.v:2077`, `bcei` `bbb/bbb.v:2079` | 4.0 / 2.5 | `bbb/pandf_boundary.m` | pre-spec |
| Parallel heat-flux limits | `flalfe` `bbb/bbb.v:1398`, `flalfi` `bbb/bbb.v:1399` | 0.21 | `calc_plasma_heatconductivities` | pre-spec |
| Anomalous radial transport | `kye` `bbb/bbb.v:1422`, `kyi` `bbb/bbb.v:1429`, `dif_use` `bbb/bbb.v:2215`, `isbohmcalc` `bbb/bbb.v:1386` | constant | `calc_plasma_diffusivities` `bbb/pandf_plasma_momentum.m:1274` | pre-spec |
| Turbulence-based transport | `isturbnloc` `bbb/bbb.v:1579` (group `Turbulence`) | 1, only used when the turbulence model is active | `turbdif` `bbb/turbulence.m:306` | pre-spec |
| Interspecies friction / thermal force | `isofric` `bbb/bbb.v:218`, `cfgti` `bbb/bbb.v:2143` | new form / 1.0 | `calc_friction`, `mombal` `bbb/pandf_plasma_momentum.m:938` | pre-spec |
| Viscosity | `cfvisx` `bbb/bbb.v:346`, `cfvisy` `bbb/bbb.v:347` | 1.0 | `calc_plasma_viscosities` (YOLO line: the ion viscosity and `etaper` read loglambda, an x-face value, as the mean of the cell's two faces, T302; the inertial atoms' `visy` is the value at the face corner (ix+1/2, iy+1/2): `cony` reads it once, T303, and is zero on a wall face whose up BC is zero-gradient (`isupwiix`/`isupwoix` = 2; with `isnonog` = 1 the face stencil otherwise leaves a wall momentum flux, the T303 fold), the viscous heating `wvh` and the `fety` diagnostic as corner means, T449; at a cut the cells above the face are those above ix and ix2, T304; `fmixy`'s orthogonal-part distance is unchanged (`isgxvon` selects; T457 tried and reverted)) | pre-spec |
| Monte-Carlo neutral coupling | `ismcnon` `bbb/bbb.v:2373` | off | `bbb/ext_neutrals.m`, `initialize_ismcnon` `bbb/pandf_plasma_continuity.m:7` | pre-spec |
| Neoclassical transport (NCLASS) | `ncl/ncl.v` | off | `ncl/ncl_driver.m` | pre-spec |
| Limiter pair, closed field lines: merged-pair particle and energy balances (`com.islimon = 1`) | `islbcn` `bbb/bbb.v:767` (guard, on at 3); `islbce` `bbb/bbb.v:778` and `islbci` `bbb/bbb.v:784` (guards, on at 3; need `islbcn = 3`); `islbcg` `bbb/bbb.v:790` (gas, on at 3, T419 on the YOLO line; needs `islbcn = 3`) | 3 (2 refused, T431, YOLO line), 2, 2 | `limiter_patch` `bbb/pandf_boundary.m:4638` (the `islbcn = 3` branch `bbb/pandf_boundary.m:4713`, `islbce = 3` `bbb/pandf_boundary.m:4837`, `islbci = 3` `bbb/pandf_boundary.m:4914`); the closed tip face's work, left out of the energy rows, in `limiter_tip_work` `bbb/pandf_boundary.m:5504`; the merged rows' `dtuse` in `set_dt_algebraic` `bbb/oderhs.m:2652` (called by `set_dt` and `get_fnrm`); the refusal in `chkbcsel` `bbb/odesetup.m:2193` | `docs/physics_specs/T249-limiter-conservative-pair-bc.md`, `docs/physics_specs/T400-limiter-pair-energy-gas-balance.md` (guarded line) |
| Impurity own-gas core recycling, `isnicore = 3` (highest charge state) | `isrecyccimp` `bbb/bbb.v:973` (guard, on at 1; with `recycc(nhgsp+jz)`, `isimpon` ≥ 5) | 0 | the impurity `isnicore = 3` row of `iwall_boundary` (`bbb/pandf_boundary.m:1635`) | `docs/physics_specs/T398-impurity-core-own-gas-recycling.md` (guarded line, untracked there; YOLO findings T398) |

## Adding a row

```
| <Model> | `<switch>` `bbb/bbb.v:<line>` | <default> | `<routine>` `<file>:<line>` | `docs/physics_specs/<x>.md` |
```

- Cite the `.v` line of each switch (a guard: `` `cf<x>` `bbb/bbb.v:<line>` (guard, on at 1) ``) and the first line of
  each routine. Then run
  `uv run .claude/hooks/check_context_refs.py` and lock the new references with `--update` after checking them.
- A model that changes defaults also notes the moved reference cases in its spec. This table states only the new default.
