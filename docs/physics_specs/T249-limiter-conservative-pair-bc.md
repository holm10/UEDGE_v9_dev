# T249: a conservative, well-posed particle balance for the limiter pair on closed field lines (`islbcn = 3`)

Tracker T249 (epic T107, batch B6), option B, chosen by the owner on 2026-12-05 (T107 autonomy-log #52; record,
Findings and decisions). Written by `uedge-physics` on 2026-12-05 against the worktree `T107-B6` (v9-develop
4625d8e6), to apply on top of batch B1 (`feature/v9-T107-B1-walls-plates-phi`). On 2026-12-08 its file:line references
were moved to v9-develop cdb149e3, which has merged B1 (#208, T117's edits in `limiter_patch` included), B0 and B4: a
text fix, no change to the model. Revised after review round 1, and on 2026-12-08 after the implementation's
escalation (revision 3: the time term's step is the row's `dtuse`, and `set_dt` gives the merged rows a differential
row's `dtuse`, the owner's option B; section Reviews). Starting points: the RCA (tracker
`docs/T15-intake-a-limiter-com-islimon-1-case-as-a/T249-limiter-islimon-1-newton-makes-no-progre/rca.md`; draft and
probes in `../uedge-wt/data/T249/`). This spec's prototype and its output are in `../uedge-wt/data/T249/specB/`
(`proto.py`, `stencil.py`, `run_all.sh`, `run_iy2.sh` and the `*.txt` results), and the round-2 probes in
`../uedge-wt/data/T249/specB/r2/` (`face.py`, `tipcols.py`, `run_face.sh`, `face_*.txt`, `tipcols.txt`).

Labels used below: **[lit]** established in the literature, **[code]** read from the UEDGE source (file:line),
**[probe]** measured by this spec's prototype or the RCA's probes, **[derived]** derived here, **[assumed]** assumed and
not checked.

## 1. Summary

**What.** A new value `islbcn = 3` of the existing selector for the ion-density rows of the limiter's guard-cell pair
(`ix_lim`, `ix_lim+1`) on the closed field lines (`iy < iy_lims`). It replaces the `ix_lim` row by the finite-volume
particle balance of the **merged pair**, the two guard cells taken as one control volume with one density, including
its time derivative:

```
d/dt [ n_p (V_ix_lim + V_ix_lim+1) ] = Γx(ix_lim-1) − Γx(ix_lim+1) + (net radial inflow of both cells) + (sources in both cells)
```

The control volume's top face at `iy = iy_lims-1`, the radial face to the limiter's own SOL guard cells (the limiter
tip), is closed: no flux crosses it, as no equation counts it under `islbcn = 0, 1, 2` today (section 2.5). The
`ix_lim+1` row stays the copy `n(ix_lim+1) = n(ix_lim)`, as in `islbcn = 1` and `2`. The default stays `islbcn = 2`:
with the default nothing changes, bit for bit. Any flip is a later PR of its own.

**Why.** With the default `islbcn = 2` the `ix_lim` row is the algebraic constraint `fnix(ix_lim-1) = fnix(ix_lim+1)`.
Under upwind differencing (`methn = 33`), wherever the parallel flow converges on the pair, neither face flux carries
the pair's own density. The row then constrains only the face velocities, which are differential unknowns with a
`-1/dt` diagonal: an index-2 constraint. Its Schur complement, and with it the smallest singular value of the Newton
matrix, is proportional to dt, so the Newton step from any state that violates the constraint grows as 1/dt (RCA
probes 2-5: |S dx| 2.9e6 at dt 1e-10). No limiter case can take a time step. The merged-pair row always contains the
pair's own density through its time term (`V_p/dt`), and at any dt through the pair's radial transport and sources.
It is the conservation law of the pair's volume, so particles are conserved through the pair, also in the radial
direction and with ionisation in the pair, which `islbcn = 2` drops (section 2.2).

**Recommended variant: the merged pair with a closed tip** (sections 2.4-2.5, variant M). It is the smaller and more
reversible of the two routes the RCA names. It is one new branch in `limiter_patch` that reads arrays `pandf` already
has, and one exception in the rule that gives algebraic rows `dtuse = 1e20` (`set_dt`, and `get_fnrm`, which copies
that rule): the merged rows keep a differential row's `dtuse`, which their time term uses (revision 3, the owner's
option B; 3.2). It needs no change to `idalg`, `rscalf`, `add_timestep`, `jac_calc`, `ppp/` or the geometry. The other
route, bridging the closed field lines across the pair (`ixp1`/`ixm1` skipping the guard cells), is rejected: it would
change every equation's stencil, the Jacobian window, the OpenMP chunking and the face metrics. It is a geometry
option, not a value of `islbcn`, and on the two test grids it would remove two real cells of plasma (section 2.3).

**Proposed kind of change** (`physics-change.md` → Kinds): **change to existing physics.** It is another form of an
existing boundary model (the limiter pair's particle balance), behind a new value of an existing selector, and the
old form stays the default and selectable. It is not a bug fix: `islbcn = 2` is a coded, documented option, and it
works where the flow passes through the pair (RCA: the first step from the through-flow state converges). Someone may
select it. In doubt, the table makes it a change to existing physics. The reviewer checked the kind (round 1: "right");
the owner confirms it (record, Findings and decisions) before the freeze.

**Index row** (`physics-models.md`): this spec **adds** a row to Models (no limiter row exists; the equations' BCs
point to `boundary-conditions.md`):

```
| Limiter pair, closed field lines: merged-pair particle balance | `islbcn` `bbb/bbb.v:<line>` (guard, on at 3) | 2 | `limiter_patch` `bbb/pandf_boundary.m:<line>` | `docs/physics_specs/T249-limiter-conservative-pair-bc.md` |
```

The `boundary-conditions.md` limiter paragraph changes on the same branch (section 8.6).

## 2. Physics model

### 2.1 The limiter pair today [code]

With `com.islimon = 1` the cells `ix_lim` and `ix_lim+1` are guard cells inside the poloidal grid. `setlimindex`
places them at the in/outboard mesh interface of a flux grid (`grd/grdcomp.m:6012-6040`). The geometry treats them as
non-physical (`bbb/geometry.m:2157-2158` skips them in the non-orthogonal stencil). `idalg` marks every ion-density,
energy and potential row of the pair algebraic for `iy = 1..ny` (`bbb/pandf_boundary.m:326-333`). `limiter_patch`
(`bbb/pandf_boundary.m:4499`) then writes them. On the closed field lines (`iy = j2..min(j5, iy_lims-1)`,
`bbb/pandf_boundary.m:4532`) the ion-density rows are (`bbb/pandf_boundary.m:4539-4563`):

| `islbcn` | row `ix_lim` | row `ix_lim+1` |
|---|---|---|
| 0 | `n(ix_lim) = ½[n(ix_lim-1) + n(ix_lim+2)]` | `n(ix_lim+1) = ½[n(ix_lim-1) + n(ix_lim+2)]` |
| 1 | as 0 | `n(ix_lim+1) = n(ix_lim)` |
| 2 (default) | `nurlxn·[fnix(ix_lim+1) − fnix(ix_lim-1)]/(sx(ix_lim-1)·n0·vpnorm)` | `n(ix_lim+1) = n(ix_lim)` |

On closed field lines the face flux between the pair, `fnix(ix_lim)`, is computed as anywhere else. It is zeroed
only for `iy ≥ iy_lims` (`bbb/pandf_plasma_continuity.m:1175`). It goes through the guard face velocity `up(ix_lim)`,
whose row `islbcu` writes. The pair's radial fluxes `fniy(ix_lim, ·)`, `fniy(ix_lim+1, ·)` and its volume sources are
computed too, and `resco` holds each pair cell's full continuity residual, because `calc_plasma_particle_residuals`
fills `resco` for every cell with `isnionxy = 1` whatever `iseqalg` is (`bbb/pandf_plasma_continuity.m:1028-1075`).
`calc_rhs` then zeroes the algebraic rows (`bbb/pandf.m:272-279`, factor `1-iseqalg`), and `bouncon` overwrites them.

Above the closed pair, for `iy_lims ≤ iy ≤ ny-1`, the pair cells are the guard cells of the limiter's two plates.
Their ion rows copy the neighbouring plasma cell, `n(ix_lim) = n(ix_lim-1)` and `n(ix_lim+1) = n(ix_lim+2)`; the
inertial atoms' rows set the plate's recycled flux, `fnix(ix_lim-1, atoms) = −recyllim·fnix(ix_lim-1, ions)` and its
mirror (`bbb/pandf_boundary.m:4760-4781`); `iy = ny` is closed by a zero radial gradient (`:5044-5054`). No row there
is a balance. The radial face between the closed pair at `iy_lims-1` and these guard cells at `iy_lims` (the "tip
face", `fniy(ix_lim, iy_lims-1)` and `fniy(ix_lim+1, iy_lims-1)`) enters only the `resco` of the four cells around it,
all four rows of which `limiter_patch` overwrites. So under `islbcn = 0, 1, 2` the tip face enters no equation. No
code zeroes or recycles it (`grep -n 'fniy(ix_lim\|fngy(ix_lim' bbb/*.m` is empty).

### 2.2 What is wrong with each existing value

- **`islbcn = 2`: ill-posed at a stagnation point [probe, RCA].** At the reproducer's state, uu(3,1) = +226 m/s and
  uu(5,1) = −2688 m/s, so the flow converges on the pair. With `methn = 33` the upwind face density of `fnix(ix_lim-1)`
  is `n(ix_lim-1)` and that of `fnix(ix_lim+1)` is `n(ix_lim+2)` (`bbb/pandf_plasma_continuity.m:1126-1132`), and the
  row's own derivatives are −3.5e-6 and 1.0e-6 against 1.0 for `up(5,1)` (RCA probe 3). It is an algebraic
  constraint on differential unknowns (the face velocities, whose momentum rows have `−1/dt` on the diagonal), so the
  DAE has index 2 there. For backward Euler on an index-2 DAE the Newton matrix has a Schur complement of order h.
  Its smallest singular value scales with the step, and a constraint violation of size m needs a correction of order
  m/h **[lit]** (Brenan, Campbell and Petzold 1996, Ch. 3 and 5; Hairer and Wanner 1996, Ch. VII; the section-level
  statement is not re-checked here). The measured scaling agrees: σ = 9.9e-7 at dt 1e-10 and 5.1e-5 at 1e-8, and the
  step |S dx| grows as 1/dt (RCA probe 5).
- **`islbcn = 2`: conservative only for a volume-less pair [derived, probe].** The row balances only the two parallel
  faces. The pair column exchanges particles with the rest of the plasma through `fnix(ix_lim-1)` and
  `fnix(ix_lim+1)`. It also exchanges them through its radial ends: the core boundary face `fniy(·,0)` and, for
  `iy_lims > ny`, the wall face `fniy(·,ny)`. And it has its own volume sources: ionisation, recombination,
  `volpsor`. With `islbcn = 2`, radial fluxes into the pair cells and sources in them are balanced by no equation. Where
  the guard cells are thin, as in a flux grid, these terms are small. On the two grids of the tests the pair cells
  are full cells (d_only's 8 × 4 core with `ix_lim = 4`, limiter_d's annulus with `ix_lim = 8`), and there the terms
  dominate. In the prototype's islbcn = 3 run at t = 1.7e-3 s (section 8.1), the pair at iy = 2 has an ion source of
  1.5e21 s⁻¹ (ionisation of atoms that reach the pair radially, 1.5e21 s⁻¹) against a net parallel outflow of
  1.17e21 s⁻¹ (`balance_mode3_9999.txt`). `islbcn = 2` would force the two parallel fluxes equal and drop that source.
- **`islbcn = 0` and `1`: non-conservative [probe, RCA].** The pair's density is interpolated, and `fnix(ix_lim-1)`
  and `fnix(ix_lim+1)` are free to differ. At the t = 1e-3 s state of the RCA's islbcn = 1 run, they differ by 26-88 %
  (ions) and 58-190 % (atoms) on iy = 1..4 (RCA probe 13). They are well-posed (the row contains `n(ix_lim)` with
  weight 1), which is why they converge.

### 2.3 Routes considered

| Route | Row `ix_lim` (closed field lines) | Conservative | Own density in the row | Code touched | Verdict |
|---|---|---|---|---|---|
| **M (recommended)** merged pair, with time term, tip closed | `(resco(il)+resco(il+1) + tip)/((V_il+V_il+1)·n0) − (n−n_old)/(n0·dt)` (3.1) | yes: the pair's full finite-volume balance | always: `1/dt`; and radial diffusion and sources at any dt | one branch in `limiter_patch` | first step at iy_lims 9999 in 10 Newton iterations; 24 steps to 1.7e-3 s, no failure; steady solve from there in 14 iterations; at iy_lims 2 identical to `islbcn = 1` step by step [probe] |
| M-a merged pair, algebraic (no time term) | `(resco(il)+resco(il+1))/((V_il+V_il+1)·n0)` | yes in steady state | through radial diffusion and sources only | same | 9999: like M (11 iterations, 24 steps). iy_lims 2 at itermx 100: **fails** (reaches 2e-4), M converges in 47 iterations [probe] |
| F flux continuity with the pair's inertia | `(fnix(il-1)−fnix(il+1))/(V_p·n0) − (n−n_old)/(n0·dt)` | parallel only (as 2) | `1/dt` only; at large dt `islbcn = 2`'s row | same | 9999: like M (24 steps, no failure). Rejected on its steady state: it is islbcn = 2's, which drops the pair's sources and radial transport (2.2) [probe, derived] |
| C central differencing at the pair's outer faces only | 2's row, with `fnix(il-1)`, `fnix(il+1)` taking ½(n_il-1 + n_il) and ½(n_il+1 + n_il+2) | parallel only | weight ½·uu·sx, so it vanishes at uu → 0 | the flux loop in `calc_plasma_transport` (moves every residual that reads those fluxes) | not prototyped; still degenerate at a true stagnation point (RCA: `methn = 22` removes the mode at this state) |
| B bridging: `ixp1(ix_lim-1) = ix_lim+2`, `ixm1(ix_lim+2) = ix_lim-1` for iy < iy_lims, as at the core cut | the pair is disconnected; the guard rows become dummies | yes (the pair is no longer plasma) | n/a | `ixp1/ixm1` and every residual's stencil (ni, up, te, ti, ng, tg, phi, drifts, viscosity, non-orthogonal stencils `bbb/geometry.m:1652-1661, 2157-2158`), face metrics of the bridged face (`gxf`, `sx`, `dx`), the Jacobian window (an `xccuts`-like widening in `initialize_ranges`, `bbb/pandf.m:112-120, 151-160`), OpenMP chunk padding (`ppp/omp_parallel.F90`), every `limiter_patch` closed-field-line row | rejected |

**Why not bridging [derived].**
- It changes every equation at the pair, so it cannot be a value of `islbcn`, the ion-density selector. It would be
  a geometry switch read when `nphygeo` builds the neighbour arrays, not a per-run reversible selector.
- Its Jacobian needs a window widening like `xccuts` (`bbb/pandf.m:112-120, 151-160`, the full ix range near the cuts),
  because `ix_lim-1` and `ix_lim+2` become neighbours three indices apart. The OpenMP RHS chunks need the same
  treatment as the X-point cuts (`openmp-jacobian.md`).
- It is right only where the guard cells are geometrically thin. On d_only's and limiter_d's grids the pair cells are
  full cells, so bridging deletes two cells of closed-surface plasma and leaves the bridged face's metric (`gxf`
  between centres two cells apart) wrong unless the geometry is recomputed.

**Why the time term (M rather than M-a or F) [probe, derived].**
- The time term makes the pair a control volume with content. Its row then has a `1/dt` diagonal like every interior
  density row: index 1, well conditioned at small dt.
- M-a converges on the iy_lims 9999 reproducer, but it fails the iy_lims 2 first step at itermx 100 where M takes it
  (`iylims2_itermx100.txt`).
- F is not rejected on conditioning. The degenerate mode of `islbcn = 2` is worst at small dt (σ ∝ dt), where F's
  `1/dt` diagonal dominates, and F ran the 24 steps to 1.68e-3 s like M (`steps.txt`). At large dt F tends to
  `islbcn = 2`'s row, whose smallest non-phi σ at the reproducer's state is 9.3e-5 at dt 1e20 (reviewer's probe, round
  1), so it does not become singular there either. F is rejected because its steady state is `islbcn = 2`'s: the two
  parallel fluxes equal, the pair's sources and radial transport dropped (2.2).

### 2.4 The model: merged-pair control volume [derived]

The two guard cells of one closed flux surface are taken as one finite volume Ω_p = Ω(ix_lim, iy) ∪ Ω(ix_lim+1, iy).
The volume is V_p = vol(ix_lim, iy) + vol(ix_lim+1, iy), and it holds one density n_p per species. The `ix_lim+1` row
`n(ix_lim+1) = n(ix_lim)` is unchanged. Integrating the continuity equation ∂n/∂t + ∇·Γ = S over Ω_p gives
**[lit]** (finite-volume conservation; Patankar 1980, Ch. 3, the consistency of fluxes at control-volume faces;
section not re-checked):

```
V_p dn_p/dt = Γx(ix_lim-1) − Γx(ix_lim+1)                                    (parallel/poloidal faces)
            − Σ_{c ∈ {ix_lim, ix_lim+1}} [Γy(c, iy) − Γy(c, iy-1)]            (radial faces; Γy(c, iy_lims-1) = 0, 2.5)
            + Σ_{c} ∫_Ω(c) S dV                                               (volume sources and sinks)
```

The face between the two cells, Γx(ix_lim), is internal to Ω_p and cancels. So the merged balance does not depend on
the guard face velocity `up(ix_lim)`, which `islbcu` sets by a guard-cell condition, not by physics.

**Properties [derived].**
- *Conservative.* Every flux through a face of Ω_p that the balance counts is the same flux the neighbouring cell's
  balance uses: the interior rows of `ix_lim-1` and `ix_lim+2`, the merged pairs at iy ± 1, and at iy = 1 the core
  boundary face that every core cell has. The one face of the closed pair column that borders no balance, the tip face
  at `iy_lims-1` (2.1), is closed (2.5): it is counted by neither side. So the particle content of the whole domain
  changes only by the domain-boundary fluxes (core, walls, and the limiter's plate faces, which the SOL limiter rows
  recycle) and the volume sources. For `iy_lims > ny` the column's top face is the outer-wall face `fniy(·, ny)`, a
  domain boundary that the wall BC treats as it treats every wall cell; it stays open.
- *Well-posed.* The row's derivative with respect to its own unknown contains `−1/dt` (time-dependent runs), the
  radial diffusive fluxes (`−D·sy·gyf` type terms of the radial faces it keeps) and the ionisation source's dependence
  on `ne`. It does not vanish at a stagnation point. A converging parallel flow in steady state is balanced by radial
  transport and sources, the 2-D steady state a stagnation point has.
- *Steady-state relation to `islbcn = 2`.* With no volume sources in the pair and no net radial flux into it, the
  steady merged balance is `fnix(ix_lim-1) = fnix(ix_lim+1)`, `islbcn = 2`'s row. So `islbcn = 2` is the volume-less
  limit of `islbcn = 3`, the limit of a thin pair in a flux grid, at the tip row too, because both leave the tip face
  out.
- *Regime.* It is a conservation statement: no closure, collisionality or temperature condition beyond those of the
  continuity equation the interior cells already solve. It holds for every ion species `ifld = 1..nisp`, the inertial
  atoms (`zi = 0`, `isupgon(1) = 1`) included, with the same terms `resco` has for them
  (`cfneutdiv·cfneutdiv_fng` on the divergence, `bbb/pandf_plasma_continuity.m:1059-1061`).
- *Assumed.* The pair has one density per species (the copy row): its two halves are not resolved. The pair cells'
  geometry (`vol`, `sy`, `gyf`) is the grid's. For a thin pair in a flux grid this is the geometry UEDGE already uses
  for the pair's radial fluxes (`dynog` set from the neighbours, `bbb/geometry.m:2266-2270`) **[assumed]**: no family
  has such a grid, so it is not tested (Open question Q7).

### 2.5 The limiter tip face (review round 1, S1-M1)

**The face.** For `iy_lims ≤ ny` the closed pair column ends at `iy = iy_lims-1` against the guard cells of the
limiter's plates (2.1). Summing `resco(ix_lim) + resco(ix_lim+1)` at that row takes in the tip-face fluxes
`fniy(ix_lim, iy_lims-1)` and `fniy(ix_lim+1, iy_lims-1)`. On the other side of the face no row is a balance: the
guard cells' ion densities copy the plasma next to the plates, and their atom densities are set by the plates'
recycling rows. So a live tip face would be an exchange with a reservoir whose content no equation tracks: a sink of
ions that nothing recycles, and a source or sink of atoms set by the plate recycling's guard density. That is not a
flux to a material surface: a plate's flux is recycled, the tip's would not be.

**Its size [probe]** (`r2/face_*.txt`; d_only's reproducer, `ix_lim = 4`, the merged row's terms in s⁻¹: `par` the
net parallel inflow, `bot` the radial inflow from below, `src` the volume sources; the domain's ion core influx is
9.0e21 s⁻¹ at t = 0 and 1.9e21 s⁻¹ in the iy_lims 9999 steady state):

| State | Row | tip-face outflow | largest other term | tip / largest other | tip / ion core influx |
|---|---|---|---|---|---|
| iy_lims 2, t = 0 (the reference state) | ions (4,1) | +2.36e22 | bot 7.8e21 | 3.0 | 2.6 |
| iy_lims 2, t = 0 | atoms (4,1) | −2.22e21 (inflow) | bot 1.3e21 | 1.7 | 0.25 |
| iy_lims 2, after the first step (t = 1e-10 s, live face) | ions (4,1) | +1.48e22 | bot 7.3e21 | 2.0 | 1.7 |
| iy_lims 2, after the first step (live face) | atoms (4,1) | −2.2e25 (inflow) | src 2.7e21 | 8.2e3 | 2.6e3 |
| iy_lims 9999, any state | — | no tip face: the column's top is the outer-wall face at iy = ny = 4 | | | |
| iy_lims 9999, wall face for reference, t = 0 / 1.68e-3 s / steady | ions (4,4) | +1.9e21 / +2.5e21 / +2.8e21 | bot 1.6e21 / 2.7e21 / 3.0e21 | 1.2 / 0.94 / 0.95 | 0.21 / 1.7 / 1.5 |

After the first step the plates' recycling rows raise the atom density of the guard cells above the tip from 7.9e15 to
1.0e20 m⁻³ (`n_guard_above`), and a live tip face then pumps 2.2e25 atoms/s into the closed pair: its atom density
rises from 5.7e15 to 1.5e16 m⁻³ within the 1e-10 s step. With the face closed it stays at 5.7e15 m⁻³. The face is not
a correction term: at iy_lims 2 it is the largest term of the row for both species.

**Its effect on the iy_lims 2 runs [probe]** (`r2/face_2_*.txt`, itermx 100, 24 steps from dt 1e-10):

| Steps | `islbcn = 1` | `3`, tip face live (round 1) | **`3`, tip face closed** |
|---|---|---|---|
| first step | 47 iterations | 47 iterations | **47 iterations** |
| steps 2-6 (dt 2e-10 to 3.2e-9) | 1 iteration each, fmax0 1.6e-3 to 1.2e-2 | 4 iterations each, fmax0 1.54, worst row the merged ion row `ni[1](4,1)` | **as `islbcn = 1`, to the printed digit** |
| first failure | step 17, dt 6.55e-6: σ 2.9e-6, step led by the SOL guard atoms `ni[2](5,2)`, `(4,3)`, `(5,3)` | step 17, dt 6.55e-6: σ 2.8e-6, step led by the pair's atoms `ni[2](4,1)`, `(5,1)` and `ni[2](5,2)` | **as `islbcn = 1`** (σ 2.9e-6, `ni[2](5,2)`, `(4,3)`, `(5,3)`) |
| 24 steps (the probe stops at 12 failed steps) | 22 steps to t = 1.46e-5 s, 12 failed | 22 steps to t = 1.46e-5 s, 12 failed | **22 steps to t = 1.46e-5 s, 12 failed** |
| steady solve (dt 1e20) from there, itermx 100 | fails, max\|sf·f\| 2.1e-3, worst row `ti(2,2)`, step led by the SOL guard atoms | fails, 0.61, worst row the merged ion row `ni[1](4,1)`, \|S dx₀\| 1.5e4 | **fails, 5.5e-4, worst row `ti(2,2)`, step led by the SOL guard atoms (as `islbcn = 1`)** |

So the later iy_lims 2 failures are the SOL limiter's (the RCA's open question 3, with `islbcn = 1` too): their σ
(about 2.8e-6) and their onset (dt 6.55e-6 at t = 6.6e-6 s) are the same with and without the tip face. The live tip
face couples the closed pair's atoms into that mode, which is why round 1's run showed `ni[2](4,1)`, `(5,1)` in it,
and it costs 4 Newton iterations a step where `islbcn = 1` needs 1. Round 1's §8.1 attribution ("not this row's") was
right about the failure's cause and wrong about its composition; with the tip closed both are the SOL limiter's.
A steady solve (dt 1e20) from the last state fails for all three (the SOL limiter's mode, σ about 7e-8), but
with the tip closed it ends nearer convergence than `islbcn = 1` (5.5e-4 against 2.1e-3), and with the tip live far
from it (0.61, the merged ion row the worst). At that state the closed pair's ion balance shows the closure at work:
parallel inflow +2.356e21 s⁻¹, radial inflow from the core side −2.357e21 s⁻¹, sources 5.5e17 s⁻¹, while 1.8e22 s⁻¹
would cross the tip face if it were live.

**Coupling to the guard cells [probe]** (`r2/tipcols.txt`, iy_lims 2, dt 1e-10, centred-difference Jacobian of the
full residual): the merged rows' scaled entries in the columns of the guard cells above the tip (`ni`, `up`, `te`,
`ti` of (4,2) and (5,2)), relative to the row's largest:

| Row | tip face live | tip face closed |
|---|---|---|
| ions `ni[1](4,1)` | up to 1.0e-6 | ≤ 5.1e-12 |
| atoms `ni[2](4,1)` | up to 3.1e-3 (`ni[2](5,2)`, `ti(5,2)`) | ≤ 2.5e-8 (a real, step-size-independent dependence through `fnix(ix_lim+1, iy_lims-1)`'s non-orthogonal stencil, `isnonog = 1`; not the add-back's round-off) |

**Options.**

| Option | Model of the tip face | Conservative | Code | Reversible | Verdict |
|---|---|---|---|---|---|
| (a) keep the face live | an unrecycled sink of ions and an atom exchange with the plates' recycling guard density | no: it leaks into guard cells no balance tracks | none beyond round 1's row | yes | rejected: at iy_lims 2 it is the row's largest term (2-3× the other terms for ions, 8e3× for atoms after one step), costs 4× the Newton iterations, and has no physical basis (below) |
| **(b) close the face in the pair's balance (recommended)** | zero flux through the limiter tip, as `islbcn = 0, 1, 2` have it (no equation counts it) | yes | one added term in the merged row at `iy = iy_lims-1` (3.1) | yes: one `if` inside the new branch | **recommended** |
| (b') zero `fniy(ix_lim..ix_lim+1, iy_lims-1)` in `calc_plasma_transport`, as `fnix(ix_lim)` is zeroed for `iy ≥ iy_lims` | as (b) | yes | the flux loop: every residual that reads that `fniy` (energy convection, the guard rows' `resco`) and every `islbcn` value, the default included | no: a default-moving change outside the selector | rejected |
| (c) recycle the tip flux | the tip as a material surface: ions in, atoms back with a recycling coefficient | yes, with the recycling closure | a new coefficient (or `recyllim` reused), a choice of which cell gets the recycled atoms, their energy, and the same in the energy rows (`islbce`, `islbci`, `islbcg`) | no | rejected for T249: it gives the tip a full cell's area on the test grids, an artificial wall; a finite-thickness limiter is a geometry ticket |

**Why (b) is the physical model [derived].** UEDGE's limiter has zero thickness: its two plates sit at the faces
`ix_lim-½` and `ix_lim+1½` of the guard pair, and the pair is a gap in the poloidal grid, not material. The tip of a
zero-thickness limiter has zero area for a radial flux. The guard cells' finite poloidal width gives the tip face a
finite area on a grid, a discretisation artefact that is small on a flux grid (thin guard cells) and a full cell's area
on the test grids. Closing it is what `islbcn = 0, 1, 2` already do implicitly. It keeps `islbcn = 2` the volume-less
limit of 3 at the tip row too (2.4).

The choice between (a), (b) and (c) is the owner's question QM1 (section 9), with (b) recommended. The spec is written
for (b).

## 3. UEDGE formulation

### 3.1 The rows

For `islbcn = 3`, in `limiter_patch`'s closed-field-line loop (`do iy = j2, min(j5,iy_lims-1)`), for each `ifld = 1,
nisp` with `isnionxy(ix_lim,iy,ifld)·isnionxy(ix_lim+1,iy,ifld) = 1`, with `iv = idxn(ix_lim,iy,ifld)` and
`iv2 = idxn(ix_lim+1,iy,ifld)`:

```
V_p   = vol(ix_lim,iy) + vol(ix_lim+1,iy)                                            [m^3]
R     = resco(ix_lim,iy,ifld) + resco(ix_lim+1,iy,ifld)                              [1/s]
        + δ_tip · w · fluxfacy · (fniy(ix_lim,iy,ifld) + fniy(ix_lim+1,iy,ifld))
          δ_tip = 1  if  iy = iy_lims-1  and  iy_lims ≤ ny  (the tip face),  else 0
          w     = 1  if  zi(ifld) ≠ 0,   cfneutdiv·cfneutdiv_fng  if  zi(ifld) = 0
P     = R / (V_p * n0(ifld))                                                         [1/s]
T     = (ni(ix_lim,iy,ifld) − n_old) / (n0(ifld) * dtuse(iv))                        [1/s]
          only if  isbcwdt = 0  and  dtreal < 1e15  and  (svrpkg = 'nksol' or svrpkg = 'petsc'),  else T = 0
          dtuse(iv): the row's own step, a differential row's value under isbcwdt = 0 (set_dt, 3.2; revision 3)
n_old = ylodt(iv) * n0(ifld),   or  exp(ylodt(iv))  if  zi(ifld) = 0  and  ineudif = 3     [m^-3]

yldot(iv)  = P − T
yldot(iv2) = nurlxn * (−ni(ix_lim+1,iy,ifld) + ni(ix_lim,iy,ifld)) / n0(ifld)         (islbcn = 2's ix_lim+1 row)
```

The `δ_tip` term adds back exactly what `resco` subtracts for the two tip faces
(`− w·fluxfacy·fniy(c,iy)`, `bbb/pandf_plasma_continuity.m:1055-1062`), so the row holds no tip-face flux (2.5). For
`iy_lims > ny` the column's top face is the outer wall's and `δ_tip = 0` everywhere. The Monte-Carlo neutral term
`sng_ue` (`get_neutral_moments` with `cmneutdiv_fng ≠ 0`, `:1064-1071`) has its own tip-face flux `fngy_ue`; it is
not removed **[assumed]**: no family runs a limiter with MC neutrals, and that coupling is out of scope (Q7's risk
list).

**Units [derived].** `resco` and `fniy` are particles per second (`fniy` `[1/s]`, `bbb/bbb.v:1958`; `resco`, the
continuity residual integrated over the cell, `bbb/pandf_plasma_continuity.m:1033-1075`). `fluxfacy` and `w` are
dimensionless. `vol` is m³ (`com/com.v:373`), `n0` m⁻³ (`Ynorm`), so P is in s⁻¹. That is the unit and normalisation
of an interior density row, `resco/(vol·n0)` (`bbb/pandf.m:277-278`). T is in s⁻¹ and is `add_timestep`'s
`(yl − ylodt)/dtuse` for a density row (`bbb/pandf.m:438-444`, the `ineudif = 3` log branch included), term for term
and with the same `dtuse(iv)`, because `convert` sets `ni = yl·n0`, or `exp(yl)` for that branch
(`bbb/convert.m:270, 277-278`). No `nurlxn` factor: the row is a physical balance with an interior row's scale, not a
relaxation of a boundary value.

**The gate.** T's condition (`isbcwdt = 0`, `dtreal < 1e15`, nksol or petsc) is the one under which `pandf` calls
`add_timestep` for the differential rows (`bbb/pandf.m:738-740`), without its `yl(neq+1) < 0` part: T is in the
Jacobian's evaluations too (3.2). There is no gate on `dtuse(iv)` itself. Where `dtuse(iv)` is 1e20 (exmain's `sfsetnk`
at `isdtsfscal = 0`, which runs before `set_dt`; 3.2 and 7), T's weight is `1/1e20`, the same negligible diagonal
`jac_calc` gives every differential row there (`bbb/oderhs.m:1172-1175`). (The implementation escalation's prototype
gated T on the neighbour's `dtuse(idxn(ix_lim-1,iy,ifld)) < 1e15` instead, `../uedge-wt/data/T107-B6/proto-T-gate.diff`;
at `model_dt = 0` it computes the same rows up to round-off, so its runs stand for this form in 7 and 8.2.)

**Grid location.** The row is the unknown `ni(ix_lim, iy, ifld)` at the cell centre. P reads the cell-centred `resco`
and `vol` of both pair cells, and at the tip row the north-face `fniy` of both. Everything it needs (`fnix` at faces
`ix_lim-1..ix_lim+1`, `fniy` at both cells' radial faces, the sources) is already in `resco` and `fniy` when `bouncon`
runs: `calc_rhs` is called before `bouncon` (`bbb/pandf.m:700, 708`).

**The rows it replaces.** The new value adds one `elseif (islbcn .eq. 3) then` branch to the `islbcn` if-chain of the
closed-field-line loop, after the `islbcn = 2` branch:

| Tree | `islbcn` chain | `islbcn = 2` branch | `endif` |
|---|---|---|---|
| v9-develop cdb149e3 (B1 merged; this worktree) | `bbb/pandf_boundary.m:4539` | 4555-4562 | 4563 |

No other row changes. B1's edits in `limiter_patch` (T117, the `n0g` normalisation of the impurity-gas sputtering rows
and their `sputflx` conditions) are in the SOL limiter loop (4875-5034). The two do not overlap. The SOL rows
(`iy ≥ iy_lims`), the `iy = ny` closure (T225), and the `up`, `te`, `ti`, `ng` and `phi` rows of the pair are
unchanged.

### 3.2 The time term's step, and what stays as it is

- **`iseqalg` stays 1 on both pair rows** (`idalg` unchanged). If the `ix_lim` row were made differential so that
  `add_timestep` supplied the time term, `rscalf` would change `up(ix_lim-1)`'s row. For that face it would switch from
  the one-sided branch (`iseqalg(iv1) = 1`, `bbb/oderhs.m:622-624`) to the averaged one (`bbb/oderhs.m:626-631`). With
  `isnupdot1sd = 0` (default) the averaged branch reads `resco(ix_lim)/(vol(ix_lim)·n0)`, the single guard cell's
  residual, which does not vanish in steady state under the merged balance (only the sum does). That would change the
  **steady-state** momentum equation at `ix_lim-1`. Keeping the row algebraic keeps `rscalf`, `add_timestep`
  (`bbb/pandf.m:437`) and `jac_calc`'s diagonal (`bbb/oderhs.m:1172-1175`) as they are. `set_dt`'s rule for the
  algebraic rows' step gets one exception (below).
- **So the time term is written in the row itself, in every evaluation** (the nksol residual, `yl(neq+1) < 0`, and the
  Jacobian's, `yl(neq+1) = 1`). The finite-difference Jacobian then contains the term's diagonal
  `−∂T/∂y = −1/dtuse(iv)` itself, the diagonal `jac_calc` adds to a differential row, and nothing is added twice:
  `jac_calc` adds `−1/dtuse` only to rows with `iseqalg·(1−isbcwdt) = 0` (`bbb/oderhs.m:1172-1175`; the OpenMP and
  PETSc builders the same, `ppp/parallel.F90:273-275`, `svr/petsc-uedge.F90:663-665`). The base residual `yldot00`
  that the Jacobian differences against contains T too.
- **The merged rows' `dtuse` (revision 3; the owner's option B, 2026-12-08) [code, derived].**
  - *Today.* `set_dt` gives every density row with `isnionxy = 1` its `model_dt` step, the algebraic pair rows
    included (`bbb/oderhs.m:2417-2432` for `model_dt` 0-3, `2546-2561` for 4-6), and then, under `isbcwdt = 0`,
    overwrites every algebraic row's step with 1e20 (`bbb/oderhs.m:2634-2639`, "Be sure that algebraic equations (esp.
    limiter) have large dt"). `get_fnrm` copies that override for its trial step (`bbb/ext_neutrals.m:1193-1198`,
    T136). Revision 2's T used `dtreal` because `dtuse(iv)` was 1e20 there.
  - *The change.* Under `isbcwdt = 0` the override skips the merged rows: `iv = idxn(ix_lim,iy,ifld)` for
    `iy = 1..min(ny, iy_lims-1)` and every `ifld` with `isnionxy(ix_lim,iy,ifld)·isnionxy(ix_lim+1,iy,ifld) = 1`,
    when `islimon ≠ 0` and `islbcn = 3`. These are exactly the rows the `islbcn = 3` branch writes in a full evaluation
    (`limiter_patch`'s loop `iy = j2..min(j5, iy_lims-1)` with `j2 = 1`, `j5 = ny`, `bbb/pandf.m:82-86`). They keep
    the value the `model_dt` rule just gave them (`set_dt`) or `dtreal_try` (`get_fnrm`): a differential row's step.
    Every other algebraic row keeps 1e20, the `ix_lim+1` copy rows and the pair's `up`, `te`, `ti`, `ng` and `phi`
    rows included.
  - *`isbcwdt = 1`.* Nothing changes: the override does not run (`bbb/oderhs.m:2635`), the merged row's `dtuse` is
    already its `model_dt` value, `add_timestep` adds the time term with it and `jac_calc` its `−1/dtuse`, and the row's
    own T is off. So the merged row's step is the same `dtuse(iv)` with `isbcwdt = 0` and `1`, for every `model_dt`
    (8.2 V8; `set_dt`'s `f0` is taken at `yl = ylodt`, where both time terms vanish, so with the default
    `fdt*xy = 0` both runs see the same `dtoptv`). This holds for `isyloext = 0`. With `isyloext = 1` (the yldot
    harness's timestep configuration) `f0` is not taken at `yl = ylodt`: `isbcwdt = 0` then carries T and
    `isbcwdt = 1` carries `add_timestep`'s term, each with the old `dtuse`, so V8 is stated at `isyloext = 0`.
  - *Guard off.* With `islbcn ≠ 3` or `islimon = 0` the exception is never taken: `set_dt` and `get_fnrm` are
    unchanged bit for bit.
  - *Form (for the implementer).* The rule lives in one place: a helper in `bbb/oderhs.m` that applies the
    `isbcwdt = 0` override with the exception, called by `set_dt` (callers `bbb/odesolve.m:302` and `svr/petsc-uedge.F90:1927`) in place of `bbb/oderhs.m:2634-2639` and by
    `get_fnrm` in place of `bbb/ext_neutrals.m:1193-1198` (T136 had to keep the two in step by hand). The simplest exact
    form saves the merged rows' `dtuse` before the existing loop and restores it after (a local array over `iy` and
    `ifld`; no `save`, no module variable). It reads `islimon`, `ix_lim`, `iy_lims` (`Share`, `com/com.v:288-293`),
    `islbcn` (`Bcond`), `isnionxy` (`UEpar`), `idxn`, `iseqalg` (`Indexes`) and writes `dtuse` (`Time_dep_nwt`).
    Conditional assignments as one-line logical `IF`s (3.3, coverage). An inline exception in each caller is
    acceptable too, at the cost of two copies.
  - *Row scaling (the reason for option B; section 7).* With `isdtsfscal = 0` (default) exmain calls `sfsetnk` before
    `set_dt` (`bbb/odesolve.m:292-303`), while `dtuse` still holds the 1e20 `ueinit` gave it
    (`bbb/odesetup.m:982-986`, `dtuse` at 985). Every differential row's `sfscal` then leaves out its `1/dt`. With
    option B the merged row's T has `dtuse(iv) = 1e20` there as well, so its `sfscal` leaves T out in the same way.
    With `isdtsfscal = 1`, `set_dt` runs first, and every row's `sfscal`, the merged row's included, contains its
    `1/dtuse`. Revision 2's T used `dtreal` in both cases, so at `isdtsfscal = 0` the merged rows alone were scaled
    by their time term.
  - *OpenMP.* `dtuse` is shared (`bbb/bbb.v:2919`, not `+threadprivate`) and written only outside the RHS and the
    Jacobian: `ueinit`, `set_dt` (called by `odesolve` before nksol, `bbb/odesolve.m:302`), `get_fnrm` (before its
    own serial `pandf`) and Python. Inside `pandf` it is read only (`add_timestep`, now the merged row), as in the
    Jacobian builders. The helper is called from those two routines only, outside any parallel region: no
    `+threadprivate` change (`openmp-jacobian.md` rule 1).
  - *The yldot harness.* Its timestep configuration sets `dtuse = dt` on every row itself after its exmain
    (`tests/yldot/harness/state.py:296-298`), and its steady configuration has `dtreal = 1e20`, where T is off. So the
    `set_dt` change moves no stored yldot of its own: the merged row's T there is `(ni − n_old)/(n0·dt)`, as in
    revision 2. `set_dt` does run in the harness's exmain (nksol, `bbb/odesolve.m:302`), so the helper's statements
    are executed by limiter_d's guard-on runs; `get_fnrm` is called by no judged run (8.2 V12, Q10).
- **`isbcwdt = 1`.** Then `add_timestep` already adds `−(yl−ylodt)/dtuse` and the `(1−fdtnixy)` factor to every
  algebraic row (`bbb/pandf.m:437`). `set_dt` leaves `dtuse` at its `model_dt` value there (`bbb/oderhs.m:2635`), and
  `jac_calc` adds `−1/dtuse`. The row's own T is therefore off for `isbcwdt = 1`, so the time term is counted once,
  with the same `dtuse(iv)` as under `isbcwdt = 0`.
- **`fdtnixy`** acts on the merged row only with `isbcwdt = 1`, as on every boundary row (`boundary-conditions.md` →
  Time term on BC rows). Under `isbcwdt = 0` a user's `fdtnixy` at the pair cells is ignored: the row's own T has no
  `(1−fdtnixy)` weighting, and `add_timestep` skips the row (`bbb/pandf.m:437`).
- **`model_dt ≠ 0` (revision 2's Q8, answered by option B).** T uses `dtuse(iv)`, so the merged row follows
  `model_dt` as every density row does. For `model_dt` 1-3 its step comes from its own
  `dtoptv(iv) = deldt·|ylodt(iv)/f0(iv)|` (`bbb/oderhs.m:2420`), where `f0(iv)` is the merged row's residual at the
  step's start (`rhsnk`, `bbb/oderhs.m:2410`, with `yl = ylodt`, so T = 0 and `f0(iv)` = P): the pair's own content
  time scale, with an interior row's normalisation. For `model_dt` 4-6 it comes from `dtoptx(ix_lim,iy)`, the minimum
  of `dtoptv` over the guard cell's `ni`, `te`, `ti`, `ng` and `tg` rows (`bbb/oderhs.m:2421, 2466, 2481, 2497,
  2514`). Revision 2's caveat (with `model_dt` 2 or 5 and a large `dtreal` the merged row was in effect M-a while its
  neighbours kept finite steps) is gone. Left **[assumed, not tested]**: for `model_dt` 4-6, `dtoptx(ix_lim,iy)` also
  takes the pair's algebraic `te` and `ti` rows, whose `f0` are boundary-condition residuals, not rates. Every guard
  cell's `dtoptx` is built that way today, but at the pair it now sets a balance row's step. No family runs
  `model_dt ≠ 0` with the limiter. In steady runs (`dtreal ≥ 1e15`) T is off; with `model_dt` 2 or 5 the differential
  rows then still get `−1/dtuse` in their Jacobian (`jac_calc` adds it whatever `dtreal` is) but no time term in their
  residual, and the merged row gets neither: a difference in the Newton matrix only, not in the solution.
- **Other solver packages.** T is written only for nksol and petsc. With `svrpkg = 'vodpk'` the row's `yldot` is P,
  and vodpk integrates every row as `dy/dt = yldot`: the merged row becomes the pair's ODE `d(n/n0)/dt = P`, its exact
  conservation law. With `svrpkg = 'daspk'` the row is algebraic (`iseqalg = 1`), `0 = P`: M-a.
- **`n_old` comes from `ylodt(iv)` only**, as `add_timestep`'s does. Where the copy row holds in `ylodt`
  (`ylodt(iv2) = ylodt(iv)`, every converged `islbcn = 0, 1, 2, 3` state), this is the pair's old content over V_p.
  The first step from a state where it does not hold (the reproducer's `islimon = 0` reference state, or any
  unconverged state) is not conservative by `vol(ix_lim+1)·(n_old(ix_lim+1) − n_old(ix_lim))` particles, once. A
  volume-weighted `n_old = [vol(ix_lim)·n_old(iv) + vol(ix_lim+1)·n_old(iv2)]/V_p` would be conservative on that
  step too, but it would make `isbcwdt = 0` and `1` differ there (`add_timestep` uses `ylodt(iv)`), so it is not
  specified; an option for the owner (Q8).
- **`nufak`** (pseudo time step) is unchanged: `jac_calc` adds it on every diagonal, algebraic rows included
  (`bbb/oderhs.m:1182-1185`).
- **Floating point.** `resco(ix_lim) + resco(ix_lim+1)` cancels `fnix(ix_lim)` exactly in exact arithmetic and to
  round-off of |fnix(ix_lim)| in floating point. So `up(ix_lim)` enters the merged row only at round-off. The tip
  add-back cancels `fniy(·, iy_lims-1)` to round-off of its size likewise (at iy_lims 2 after one step, 2.2e25 s⁻¹ ×
  1e-16 ≈ 2e9 s⁻¹ against row terms of 1e21 s⁻¹; `tipcols.txt` measures the residual coupling at 2.5e-8 of the row's
  scale, the same at FD steps 1e-9 to 1e-3: a real dependence through `fnix(ix_lim+1, iy_lims-1)`'s non-orthogonal
  stencil (`isnonog = 1`), not round-off). An explicit form without the internal and tip faces is possible:
  `fnix(ix_lim-1) − fnix(ix_lim+1) − fluxfacy·Σ[fniy(c,iy)(1−δ_tip) − fniy(c,iy-1)] + Σ sources`. But it would
  duplicate the source list of `resco` (`bbb/pandf_plasma_continuity.m:1033-1046`) and the atoms' `cfneutdiv` factors,
  so the sum of `resco` with the add-back is the specified form.

### 3.3 Implementation notes for `limiter_patch` and `set_dt`

- New `Use` lines: `Use(Rhsides)` (`resco`, `+threadprivate`, `bbb/bbb.v:2319`), `Use(Time_dep_nwt)` (`dtreal`,
  `ylodt`, `dtuse`, `bbb/bbb.v:2901, 2905, 2919`), `Use(Comtra)` (`fluxfacy`, `bbb/bbb.v:1469`) and `Use(MCN_sources)` (`cfneutdiv`,
  `cfneutdiv_fng`, `bbb/bbb.v:2384-2385`). `fniy` is in `Comflo` (`bbb/bbb.v:1958`), `vol` in `Comgeo`, `n0` in
  `Ynorm`, `ni` and `zi` in `Compla`, `isbcwdt`, `svrpkg` and `ineudif` in `UEpar`, `iy_lims` in `Share`, `ny` in
  `Dim`. The routine already uses those seven groups.
- New locals only (for example `vpair`, `ppair`, `wdiv`, `tterm`, `nold`, real). No `save`, no module variable written.
- **Write each conditional assignment as a one-line logical `IF`** (as in the sketch), not as a block `IF`.
  `impact.py coverage` gates per statement (`tests/yldot/tools/impact.py:65-85`: "every changed Fortran statement
  executed"; branches are reported, never gating). A one-line logical `IF` is one statement, executed whenever its
  enclosing block runs. So the `ineudif = 3` statement is executed by the guard-on `timestep` run of limiter_d (the T
  block runs: `dtreal = dtuse` 1e-6, `isbcwdt = 0`, nksol), and the `wdiv` statement by every guard-on run (limiter_d's
  `iy_lims = 5 ≤ ny = 10`). A block `IF` would make the inner assignment a statement of its own that no counted run
  takes for `ineudif = 3` (8.2 V12, Q5). The same holds for the `set_dt` helper (3.2): its statements run in the
  harness's exmain, so limiter_d's guard-on runs with `isbcwdt = 0` execute them, one-line logical `IF`s included.
- A sketch of the branch (for orientation; the implementer writes the MPPL and its line breaks):

```
                elseif (islbcn .eq. 3) then
ccc islbcn=3: merged-pair particle balance with its time term, tip face closed (T249)
                  vpair = vol(ix_lim,iy) + vol(ix_lim+1,iy)
                  ppair = resco(ix_lim,iy,ifld) + resco(ix_lim+1,iy,ifld)
                  if (iy.eq.iy_lims-1 .and. iy_lims.le.ny) then
                    wdiv = 1.
                    if (zi(ifld).eq.0.) wdiv = cfneutdiv*cfneutdiv_fng
                    ppair = ppair + wdiv*fluxfacy*
     .                      (fniy(ix_lim,iy,ifld) + fniy(ix_lim+1,iy,ifld))
                  endif
                  yldot(iv) = ppair/(vpair*n0(ifld))
                  if (isbcwdt.eq.0 .and. dtreal.lt.1.e15 .and.
     .                (svrpkg.eq.'nksol' .or. svrpkg.eq.'petsc')) then
                    nold = ylodt(iv)*n0(ifld)
                    if (zi(ifld).eq.0. .and. ineudif.eq.3) nold = exp(ylodt(iv))
                    yldot(iv) = yldot(iv) - (ni(ix_lim,iy,ifld) - nold)/(n0(ifld)*dtuse(iv))
                  endif
                  yldot(iv2) = <islbcn = 2's ix_lim+1 row>
```

- A sketch of the `set_dt` exception (3.2; a helper called by `set_dt` and `get_fnrm` in place of their override
  loops; names and layout are the implementer's):

```
c ... Algebraic rows get dtuse = 1e20 unless isbcwdt = 1 (set_dt, get_fnrm). The islbcn = 3 merged
c ... limiter-pair ni rows keep a differential row's dtuse, which their own time term uses (T249)
      if (isbcwdt .eq. 0) then
        <if islimon.ne.0 and islbcn.eq.3: save dtuse(idxn(ix_lim,iy,ifld)) for iy = 1..min(ny,iy_lims-1),
         ifld with isnionxy(ix_lim,iy,ifld)*isnionxy(ix_lim+1,iy,ifld) = 1>
        do iv = 1, neq
          if (iseqalg(iv).eq.1) dtuse(iv) = 1.e20
        enddo
        <restore the saved values, same rows>
      endif
```

  (`setup.py`'s substring rules: no identifier may contain `float`, `break` or `while (`; the names above are safe.)
- The `.v` description of `islbcn` (`bbb/bbb.v:753-756`) gets the value: `# =3 ni in 1 cell (copy), merged-pair
  particle balance with time term, tip face closed, on closed field lines (T249)`. The default stays `/2/`.
- The `.v` descriptions that state the algebraic rows' `dtuse` rule get the exception (revision 3): `isbcwdt`
  (`bbb/bbb.v:179-184`: with `isbcwdt = 0` the `islbcn = 3` merged limiter rows keep a differential row's `dtuse` and
  carry their own time term) and `get_fnrm` (`bbb/bbb.v:3836-3842`: "1e20 on the algebraic rows ... as set_dt does",
  except those rows). The routine comment of `get_fnrm` (`bbb/ext_neutrals.m:1170-1173`) likewise.

## 4. Inputs and data

- No new input variable, no rate data, no constants. One new value, `bbb.islbcn = 3` (group `Bcond`, `bbb/bbb.v:753`,
  `+input`). Physical default: none is proposed now (the default stays 2; the owner decides any flip, section 9).
  Default that leaves existing runs unchanged: `2`, the current one.
- The row reads only existing state: `resco`, `fniy`, `vol`, `n0`, `ni`, `ylodt`, `dtuse`, `dtreal`, `isbcwdt`,
  `svrpkg`, `ineudif`, `zi`, `fluxfacy`, `cfneutdiv`, `cfneutdiv_fng`, `iy_lims`, `ny`. The `set_dt` exception
  (3.2) writes `dtuse` of the merged rows, outside `pandf`, as `set_dt` does today.

## 5. Guards

| Guard | `.v` group | Units | Description (`#`) | On at | Default |
|---|---|---|---|---|---|
| `bbb.islbcn` (new value of the existing selector) | `Bcond` (`bbb/bbb.v:753`) | none (selector) | `=3 ni in 1 cell (copy), merged-pair particle balance with time term, tip face closed, on closed field lines (T249)` | 3 | 2 (off), unchanged |

**One guard [derived].** The merged balance, its time term and its closed tip are one model, the conservation law of
the pair's volume. The time term is that law's `d/dt`, not a separate physical process. Without it the row is not the
balance of a volume with content, and M-a fails the iy_lims 2 first step that M takes (2.3). The closed tip is the
control volume's boundary, not a term of its own: with the face live the balance leaks into cells no equation tracks
(2.5). So the three are not separable in the sense of `physics-change.md` (a term that can be right while another is
wrong). Nor is revision 3's `set_dt` exception (3.2): it is taken only with `islbcn = 3`, and only the row's own T reads
the step it keeps. Open question Q1 asks the owner whether to split them anyway (for example a value 4 for M-a). If the owner
chooses option (c) for the tip (QM1), its recycling source is a separable term and gets a switch of its own.

**Flips.** None in this ticket. A later flip of the default to 3 is its own PR, after the owner's decision, with a full
limiter_d regeneration and `regen-check --guard bbb.islbcn` (`physics-change.md` → The order of steps, step 11).

**Ordering with B3.** If B3's T122 lands a `ueinit` range check of the limiter selectors before B6 (record T122,
owner 2026-12-01: "each scalar selector ... with xerrab naming ... the allowed values"), that check must list 3 among
the allowed `islbcn` values in B6. Until T122 lands, an out-of-range `islbcn` still writes no equation, as today.

## 6. Expected impact

Only limiter_d runs `com.islimon = 1`. `com.islimon` is EXCLUDED as family-level in every other manifest
(`tests/yldot/overrides.toml:127-129`), so no variant turns the limiter on elsewhere. Every other family is a negative
control. In limiter_d (`ix_lim = 8`, `iy_lims = 5`, nx = 16, ny = 10; closed field lines iy = 1..4, tip row iy = 4;
`tests/yldot/families/limiter_d/family.toml`), the guard replaces the `ix_lim` density rows of both ion slots, `ni[1]`
(D⁺) and `ni[2]` (the inertial atoms). In the stored `bbb.islbcn=0` and `=1` variants both slots' core blocks move, so
the rows are live.

```impact
Guard: bbb.islbcn=3
Check: yldot
Configs: steady, timestep
Families: limiter_d
Blocks: limiter_d: primary ni[1], ni[2]
Cells: limiter_d: ni[1] (8,1), (8,2), (8,3), (8,4)
 limiter_d: ni[2] (8,1), (8,2), (8,3), (8,4)
Description: islbcn = 3 replaces only the closed-field-line ni row at ix_lim (iy = 1..iy_lims-1) of every ion slot,
 the inertial atoms ni[2] included, by the merged-pair balance (resco(ix_lim)+resco(ix_lim+1))/((vol(ix_lim)+
 vol(ix_lim+1))*n0) minus its time term (ni-n_old)/(n0*dtuse(iv)), with the tip face closed: at iy = iy_lims-1
 (limiter_d iy = 4) the row adds back the fniy(ix_lim..ix_lim+1, iy_lims-1) terms resco subtracts, so no flux to the
 limiter's SOL guard cells enters it (bbb/pandf_boundary.m, limiter_patch, the islbcn chain at 4539-4563); the
 ix_lim+1 row is islbcn = 2's copy. No coupled block: the row stays algebraic (idalg unchanged), so rscalf reads no
 yldot of it (up(ix_lim-1) takes its one-sided branch, bbb/oderhs.m:622-624; up(ix_lim+1) reads resco(ix_lim+2),
 615-620; the te, ti rows at ix_lim are algebraic and skipped), add_timestep skips it, the code in pandf writes no
 module array (it reads resco, fniy, vol, ylodt, dtuse), and no routine after limiter_patch reads yldot there. With
 isbcwdt = 0, set_dt and get_fnrm keep a differential row's dtuse on these rows instead of the algebraic rows' 1e20
 (bbb/oderhs.m:2634-2639, bbb/ext_neutrals.m:1193-1198; outside pandf). That moves no stored yldot of its own: the
 harness's timestep configuration sets dtuse = dt on every row after its exmain (tests/yldot/harness/state.py:298),
 and its steady configuration has dtreal = 1e20, where the time term is off. No flag difference: the time term is in
 both the nksol and the Jacobian evaluation, and with bbb.isbcwdt = 1 the row adds none, add_timestep's being the
 same as for islbcn = 2. In the timestep configuration (dtreal = dtuse = 1e-6, ylodt the reference state) the time
 term is nonzero and part of the move.
Accepted: limiter_d bbb.ishosor flag difference ni[1] (owner, 2026-12-08, ishosor = 1 averages the ion source in the full evaluation only (pandf_plasma_continuity.m:703-740) and the merged row sums two cells' resco; every interior ni row has the same flag difference; follow-up T416)
 limiter_d bbb.ishosor flag difference ni[2] (owner, 2026-12-08, ishosor = 1 averages the ion source in the full evaluation only (pandf_plasma_continuity.m:703-740) and the merged row sums two cells' resco; every interior ni row has the same flag difference; follow-up T416)
Untaken: bbb/ext_neutrals.m:1194 deferred T385 (owner, 2026-12-08, get_fnrm's dtuse line runs only in nksol's norm; V14's unit test covers it)
```

**Stand-in `parse` (spec stage).** The guard is a value of an existing variable, so `parse` accepts `bbb.islbcn=3` as
it is. The run below also checks a copy with the guard replaced by an existing tagged scalar, as `physics-change.md`
asks. Copies in the session scratchpad:

```
$ python tests/yldot/tools/impact.py parse <scratchpad>/T249-standin.md      # Guard: bbb.cfrecom=1
<scratchpad>/T249-standin.md:551: Guard bbb.cfrecom=1; Check yldot; Configs steady, timestep; Families limiter_d
1 block(s) valid
exit 0
$ python tests/yldot/tools/impact.py parse docs/physics_specs/T249-limiter-conservative-pair-bc.md
docs/physics_specs/T249-limiter-conservative-pair-bc.md:551: Guard bbb.islbcn=3; Check yldot; Configs steady, timestep; Families limiter_d
1 block(s) valid
exit 0
```

(2026-12-05, round 2, B6 worktree at 4625d8e6, venv `base-serial-4625d8e6`.) Blocks sha256
`7bfe7d3a959b4553fb966697ed993fbd0599a7ff2f5c1dc5000c93feb56fc1f9` (`physics-change.md` → The freeze; round 1's was
`e7637c8f…`). Re-parsed on 2026-12-08 at cdb149e3 (venv `base-serial-cdb149e3`): `1 block(s) valid`, exit 0. Only the
Description's line reference to the `islbcn` chain moved (4496-4520, on B1 4500-4524, now 4539-4563), so the blocks
sha256 was `6df0510d9db6044c148cd3acbd5d5a672ff642aef52815f37d6ef14d37106a92`, the text frozen in the record (Findings
and decisions) before any impact run.

**Revision 3 (2026-12-08).** The Description changed (the time term's `dtuse(iv)`; the `set_dt`/`get_fnrm` exception
and why it moves no stored yldot); `Guard`, `Check`, `Configs`, `Families`, `Blocks` and `Cells` did not. No impact or
coverage run had been made (`.claude/work/T107-B6/handoff.md`: "Not run ... impact, coverage"), so the corrected
declaration is frozen again (`physics-change.md` → The freeze: "Before the first run, a corrected declaration is
frozen again"). Re-parsed above at cdb149e3 with the venv `T107-B6-serial` (built from the uncommitted revision-2
implementation; `parse` reads only the declaration): both `1 block(s) valid`, exit 0. Blocks sha256
`3aa2ac8b0f4ea34367f16780dbb02d04ee4b340455793c86fd2ad25981ce29e5`.

**After the first runs (2026-12-08).** The runs on 58718874 gave `switch` exit 3 (the flag difference of `ni[1]`
and `ni[2]` in limiter_d's `bbb.ishosor` variant; the Description's "No flag difference" is wrong there) and
`coverage` exit 3 (`bbb/ext_neutrals.m:1194`). The owner's `Accepted` and `Untaken` lines (record, Findings and
decisions, 2026-12-08) were added to the block; nothing else in it changed. Blocks sha256 with them
`17a604a1f45b7b4e782268b416054a61a9c2e4d8d4fc78c0282882a6f044e15c`.

## 7. Numerical notes

**Jacobian locality: inside the window [code, probe].**
- *Stencil.* The merged row at `(ix_lim, iy)` reads `resco` at `ix_lim` and `ix_lim+1`, and at the tip row the
  `fniy(·, iy)` that those `resco` already contain. Each depends on its cell and its poloidal and radial neighbours.
  So the row depends on cells `ix_lim-1..ix_lim+2`, `iy-1..iy+1`; at the tip row the add-back removes the dependence
  on the guard cells above (2.5, `tipcols.txt`).
- *Measured.* The prototype's centred-difference Jacobian of the full residual finds no entry of any merged row
  outside that box, for either species and any iy (`stencil.txt`: e.g. `ni[2](4,1)` reads cells (3..6, 0..2)). That
  is the box `[r-1, r+2] × [iy-1, iy+1]` of an interior row at r = ix_lim. It fits the window `xc-xlinc..xc+xrinc =
  xc-2..xc+1`, `yc±yinc = yc±2` (`bbb/pandf.m:67-77`).
- *Every column that moves the row recomputes it.* `bouncon` calls `limiter_patch` when `i2 ≤ ix_lim+1` and
  `i5 ≥ ix_lim-1` (`bbb/pandf_boundary.m:78-80`), that is for xc in `ix_lim-2..ix_lim+3`, a superset of the row's
  columns `ix_lim-1..ix_lim+2`.
- *Each `resco` it reads is fresh whenever it can have changed.* `resco` is computed on `i2omp..i5pomp = xc-2..xc+1`
  (serial). `resco(ix_lim)` depends on columns `ix_lim-1..ix_lim+1` and is in every such window. `resco(ix_lim+1)`
  depends on columns `ix_lim..ix_lim+2` and is in every such window. Outside them it keeps its base value, because
  `jac_calc` re-evaluates `pandf(xc, yc)` unperturbed after each column (`bbb/oderhs.m:1214-1216`). The tip add-back
  reads the same `fniy(c, iy)` entries that `resco(c, iy)` was built from in the same evaluation, so it is fresh
  exactly when they are.
- `islbcn = 2`'s row already relies on the same property for `fnix(ix_lim+1)` at xc = `ix_lim-1` (computed only up to
  `i5pomp = ix_lim`). The RCA's locality sweep and probe 1 found the windowed Jacobian equal to the full residual's
  difference there.
- *Near the core* (`yc ≤ yinc`) `isjaccorall = 1` opens the whole ix range (`bbb/pandf.m:53-66`).
- *The time term (revision 3).* T reads `dtuse(iv)`, which `set_dt` sets before the solve and no RHS or Jacobian
  evaluation writes (3.2, OpenMP), and depends only on the row's own unknown `ni(ix_lim,iy,ifld)`: one diagonal entry,
  `−1/dtuse(iv)`, in every window, the entry `jac_calc` adds to a differential row. `dtuse` adds no column and no
  stencil.
- *Acceptance (8.2 V6).* The stored locality pattern of the new limiter_d variant has no entry above `m_loc`. The
  family's default pattern is empty (`family.toml` [locality.causes]).

**OpenMP [code].**
- *No new shared write.* The branch writes `yldot` (an argument) and locals only. It reads `resco`, `fniy`, `ni`
  (threadprivate, recomputed by every `pandf`), `vol`, `n0` (set outside `pandf`), and `ylodt`, `dtuse`, `dtreal`,
  `isbcwdt`, `svrpkg`, `ineudif`, `fluxfacy`, `cfneutdiv`, `cfneutdiv_fng` (shared, set outside `pandf`, read-only in
  it, as `add_timestep` and `calc_plasma_particle_residuals` read them). No `+threadprivate` change, no `save`, no
  accumulator (`openmp-jacobian.md` rules 1, 3, 4).
- *`dtuse`* is shared (`bbb/bbb.v:2919`, no `+threadprivate`) and written only by `ueinit`, `set_dt`, `get_fnrm` and
  Python, never inside `pandf` or a Jacobian builder. The `set_dt` exception (3.2) writes it in `set_dt` and
  `get_fnrm`, outside any parallel region, before the RHS and Jacobian evaluations that read it. So every thread reads
  the same value, and no copy-in is needed.
- *Parallel Jacobian* (`OMPJacBuilder`/`LocalJacBuilder`). It evaluates columns with the same windows as serial, so the
  locality argument above holds per thread. Each chunk starts with a full `pandf(-1,-1)`, which recomputes `resco`
  everywhere (rule 6).
- *Parallel RHS* (`OMPPandf1Rhs`). A chunk that owns row `ix_lim` (xs ≤ ix_lim ≤ xe) computes `resco` on
  `i2omp..i5pomp = xs..xe+1`, so `resco(ix_lim+1)` is computed even when `xe = ix_lim`. Its sources come from
  `ixs1..ixf6 = xs-2..xe+2` (`ppp/omp_parallel.F90:910-942`; `bbb/pandf_plasma_continuity.m:278, 349, 431, 644,
  667`), its `fnix` from `i1momp..i5pomp` and its `fniy` from `i4omp..i8pomp` (so `fniy(ix_lim+1, ·)` too).
  `rscalf` already reads `resco(xe+1)` at every chunk's right edge (`bbb/oderhs.m:612`), so the merged row adds no new
  padding requirement. Check it anyway (8.2 V9).

**Smoothness and stiffness [derived].**
- P is a sum of the existing residual's terms, minus two of them at the tip row. T is linear in the unknown, with the
  coefficient `1/dtuse(iv)`, constant within a solve. No threshold, `max`, `abs` or branch on the state is added. The
  only branches are on inputs (`isbcwdt`, `dtreal`, `svrpkg`, `ineudif`, `zi`, and in `set_dt` `islimon`, `islbcn`,
  `isnionxy`) and indices (`iy`, `iy_lims`, `ny`).
- For a thin pair (a flux grid's guard cells), V_p is small. P then carries large coefficients (`flux/(V_p n0)`), a
  fast time scale `V_p·n/Γ`. That is stiff, but backward Euler is L-stable for it, and the row's diagonal (`1/dt` plus
  the flux sensitivities) dominates. On the test grids V_p is two ordinary cells.
- **Scaling (revision 3; revision 2's assumption was wrong) [code, probe].** nksol's `sfscal` is the inverse row
  norm of the column-scaled Jacobian (`sfsetnk`, `bbb/oderhs.m:2304-2379`, the row norms from 2362), computed once
  per exmain. Revision 2 said the merged row's norm is `1/dt`-dominated at small dt "like any interior density row".
  That holds only with `isdtsfscal = 1`. At the default `isdtsfscal = 0`, `sfsetnk` runs before `set_dt`
  (`bbb/odesolve.m:292-303`) while every `dtuse` is still `ueinit`'s 1e20 (`bbb/odesetup.m:985`). The differential rows' `sfscal` then holds no `1/dt`,
  and revision 2's T (with `dtreal`) put `1/dtreal` into the merged rows' `sfscal` alone. The implementation's
  escalation found it (`.claude/work/T107-B6/handoff.md`). Measured at the reproducer's state (iy_lims 9999, dt 1e-10,
  `sfscal` after one exmain at ftol 1e50; `../uedge-wt/data/T107-B6/r3/sc_*.txt`, `scale.py`; option B emulated in the
  revision-2 build by `dtreal = 1e20` for that exmain, which takes T out of `sfsetnk` and leaves every other row's
  `sfscal` as it was: 412 of the 420 rows agree to 1e-12, only the 8 merged rows differ, `r3/all_compare.txt`):

  | Rows (iy = 1..4) | revision 2, `isdtsfscal = 0` | **option B, `isdtsfscal = 0`** | interior neighbours `(3,iy)`, `(6,iy)`, `isdtsfscal = 0` | `isdtsfscal = 1` (revision 2 = option B at `model_dt = 0`): merged / interior |
  |---|---|---|---|---|
  | ions `ni[1](4,iy)` | 5.4e-10, 8.9e-10, 1.7e-9, 3.6e-9 | **1.6e-4, 4.3e-4, 2.1e-3, 5.0e-3** | 1.2e-3 to 5.5e-3 | 5.4e-10 to 3.6e-9 / 5.1e-10 to 2.7e-9 |
  | atoms `ni[2](4,iy)` | 1.7e-6, 1.3e-6, 8.0e-7, 2.8e-7 | **7.5e-5, 4.7e-4, 2.7e-4, 4.2e-5** | 7.5e-5 to 3.8e-2 | 2.8e-7 to 1.7e-6 / 1.8e-7 to 9.8e-6 |

  Under revision 2 the merged rows' `sfscal` was 2.9e5 to 1.4e6 (ions) and 43 to 370 (atoms) times smaller than with
  T left out: in the scaled system their balance P entered at 7e-7 to 3e-6 (ions) and 3e-3 to 2e-2 (atoms) of the
  row's own diagonal, where an interior row's physics is the whole row. With option B the merged row is scaled by P's
  sensitivities, as an interior row is by its physics: the ions at 0.07 to 1.1 times their neighbours' `sfscal`, the
  atoms at 0.009 to 0.6 times, inside the spread of the interior rows themselves (the sampled interior atom rows,
  ix = 3, 6, 7, span 1.5e-5 to 3.8e-2), not revision 2's factors of 43 to 1.4e6. With `isdtsfscal = 1` every row, the
  merged one included, is `1/dt`-scaled. `islbcn = 2`'s row was `nurlxn·uu/vpnorm`-scaled.
- **Effect of the scaling on the first step [probe]** (nksol, the reproducer, iy_lims 9999, dt 1e-10, ftol 1e-5,
  itermx 30, deck defaults: ILUT, `mfnksol = 3`, `incpset = 5`; `handoff.md`, `../uedge-wt/data/T107-B6/step_*.txt`,
  `stepvars/`, `proto/step_9999_3.txt`). Revision 2's form: iterm 4 (fnrm 0.38 to 1.4e-4 by iteration 13, then
  1.5e-4 to 6.5e-5 to the end). With only the scaling changed it converges: `isdtsfscal = 1` 10 iterations; the
  prototype that takes T out of `sfsetnk` (`proto-T-gate.diff`, the same rows as option B at `model_dt = 0`, 3.1) 15.
  With only the preconditioner changed it converges too: banded 10, ILUT with `lfililut = 100`, `tolilut = 1e-5` 12.
  `islbcn = 1` takes 15. The Jacobian is right in every case (V6 ≤ 7e-9). Which part of the ILUT-preconditioned
  Krylov solve the mis-scaled rows stall is not isolated **[assumed]**: ILUT's drop rule acting on the rows' physics
  entries, 1e-6 of their diagonal after scaling, is consistent with the fill and tolerance runs. The Python prototype
  of 8.1 could not show it: it recomputed its row scaling from the full Jacobian, every row's time term included, at
  every iteration, as `isdtsfscal = 1` does.

**Expected effect on convergence [probe].** At the reproducer's state and dt 1e-10, iy_lims 9999 (no tip face there,
so round 1's runs hold for the closed tip unchanged; `r2/face_9999_3*.txt` are identical with and without the
add-back):

| `islbcn` | smallest non-phi singular values (scaled) | Newton step \|S dx₀\| | first step (exact Newton, rlx 0.4, itermx 30) |
|---|---|---|---|
| 2 (default) | 7.37e-7 | 2.96e4 (exact solve 2.87e6) | fails |
| 1 | 3.41e-3, 1.06e-2 | 3.55 | 10 iterations |
| **3 (M)** | 3.41e-3, 1.06e-2 | 2.46 | **10 iterations** |
| 3a (M-a) | 6.23e-4, 3.41e-3 | 4.04 | 11 iterations |

The core-potential mode (σ about 6e-9, present without the limiter) is the same in every row. The prototype's solve
leaves it out, as nksol's Krylov solve does (section 8.1).

## 8. Validation plan

### 8.1 What the prototype shows [probe]

`../uedge-wt/data/T249/specB/proto.py` and `r2/face.py` (serial venv `base-serial-fd5734c8`, the RCA's set-up:
d_only's deck and `reference_state.h5` with `islimon = 1`, `ix_lim = 4`). How they work:
- They replace the closed-field-line `ix_lim` density rows of the nksol residual (`pandf(-1,-1)`, `yl(neq+1) = -1`)
  in Python, by section 3.1's P − T (from `bbb.resco`, `bbb.fniy`, `com.vol`, `bbb.n0`). `proto.py` (round 1) has the
  tip face live; `face.py` mode `3b` closes it as 3.1 does, mode `3` keeps it live.
- They solve each backward-Euler step by Newton with a dense centred-difference Jacobian of that residual, with
  nksol's row scaling (`sfscal` = inverse max row norm) and nksol's `rlx` cap on the constrained unknowns
  (`cnstrt`, `svr/nksol.m:3586-3614`; rlx 0.4). They backtrack on ‖sf·f‖₂ and stop at max|sf·f| < 1e-5. Their
  `sfscal` is recomputed from the full Jacobian, every row's time term included, at each iteration: the scaling of
  `isdtsfscal = 1`, not of the default, so they could not show revision 2's scaling defect (section 7, revision 3).
- The linear solve is a truncated SVD (σ < 1e-8 σ_max dropped). That leaves out d_only's core-potential mode (σ about
  6e-9, present without the limiter), which nksol's Krylov solve does not resolve either. The exact solve gives the
  same first-step result for mode 3 (`first_step.txt`, "exact").
- They are **not** nksol: iteration counts are indicative. The controls reproduce the RCA:
  - `islimon = 0` is converged at once.
  - `islbcn = 2` fails with σ 7.4e-7 and |S dx| 2.87e6 (the RCA's numbers).
  - `islbcn = 1` takes the 9999 step, and at iy_lims 2 needs more than 30 iterations (RCA: nksol 60).

Results (`first_step.txt`, `steps.txt`, `iylims2_itermx100.txt`, `steps_iy2_itermx100.txt`, `balance_mode3_9999.txt`,
and round 2's `r2/face_*.txt`; "3" below is the closed tip, the specified form, unless marked "live"):

| Case | `islbcn = 2` | `islbcn = 1` | **`islbcn = 3`** |
|---|---|---|---|
| iy_lims 9999, first step at dt 1e-10, itermx 30 | fails | 10 iterations | **10 iterations** |
| iy_lims 9999, 24 steps, dt doubled from 1e-10 | 0 steps, 20 failures | t = 1.68e-3 s, no failure | **t = 1.68e-3 s, no failure** (1-7 iterations a step) |
| iy_lims 9999, steady solve (dt 1e20) from t = 1.68e-3 s, itermx 30 | — | — | **14 iterations** |
| iy_lims 2, first step, itermx 30 | fails | fails | fails |
| iy_lims 2, first step, itermx 100 | fails (100) | 47 iterations | **47 iterations** |
| iy_lims 2, 24 steps, itermx 100 (r2: stops at 12 failed steps) | — | t = 1.46e-5 s, 12 failed steps | **t = 1.46e-5 s, 12 failed steps, step for step as `islbcn = 1`** (live: the same times, 4× the iterations on steps 2-6) |
| iy_lims 2, steady solve (dt 1e20) after those steps, itermx 100 | — | fails (2.1e-3) | **fails (5.5e-4)** (live: fails, 0.61) |

- **iy_lims 2, first step.** The first-step limit at the default itermx is the SOL limiter rows', not the
  closed-field-line rows'. With iy_lims 2 only iy = 1 is closed, and `islbcn = 1` and `3` behave identically there
  (the same 47 iterations, the same final residual). The RCA's open question 2 (an itermx 60 criterion for iy_lims 2)
  is unchanged by this value.
- **iy_lims 2, later steps.** With the tip closed, `islbcn = 3` follows `islbcn = 1` step by step (2.5). The failures
  from about 6.5e-6 s come with a mode in the atoms of the SOL limiter's guard cells `ni[2](5,2)`, `ni[2](4,3)`,
  `ni[2](5,3)`, σ about 2.8e-6, not scaling with dt. That is the RCA's open question 3 (the SOL limiter failure at
  1.6e-5 s with `islbcn = 1`, banded). With the tip face live (round 1) the same failure appears at the same step,
  but its Newton step also carries the pair's atoms `ni[2](4,1)`, `(5,1)`: the live face coupled them in (2.5).

### 8.2 Acceptance criteria and tests (implementation stage)

Builds: serial (`--serial`) and OpenMP from the B6 branch, after B1 and B3. The reproducer is the issue's (the RCA's
`repro.py`) with `bbb.islbcn = 3` set after `allocate`.

| ID | Test | Acceptance |
|---|---|---|
| V1 | Guards off: `serial_check.py` (`validate` step 5), the yldot PR tier | `RESULT: AGREE`. A new value adds no new input, so the Fortran alone adds no inventory failure. Once the override and sets of 8.3 are added, `test_inventory` reports, until the `--only` release stores them (`physics-change.md` step 6, by analogy): `missing:` for `bbb.islbcn=3` and the three `set:` ids, and `bbb.islbcn=other: EXCLUDED in the inventory (values other than [0, 1, 3]: …), stored EXCLUDED (values other than [0, 1]: …)` (`tests/yldot/test_inventory.py:115-117`; the reason is built at `tests/yldot/harness/variants.py:386`). The release's `--only bbb.islbcn` names every id of the key, `=other` included (`make_references.py:34`), so it re-stores that reason. Nothing else fails |
| V2 | Reproducer, iy_lims 9999, `islbcn = 3`, deck defaults (ILUT, `mfnksol = 3`, `incpset = 5`, `isdtsfscal = 0`, `model_dt = 0`), dtreal 1e-10, ftol 1e-5, one `exmain` | (i) `iterm 1` at the default itermx 30 [probe: the prototype `proto-T-gate.diff`, the same rows as option B at `model_dt = 0`, 15 iterations; revision 2's form iterm 4; section 7]. (ii) **Scaling.** The merged rows' `sfscal` from that exmain's `sfsetnk` equals, to 1e-12 relative, the one from an exmain at the same state with `dtreal = 1e20` (T off), and every other row's `sfscal` is the same in both: T enters the scaling as a differential row's `1/dt` does, not at all at `isdtsfscal = 0` (revision 2's form fails this by factors 43 to 1.4e6, section 7). (iii) With `isdtsfscal = 1`: `iterm 1` (revision 2's form, the same rows there: 10 iterations) |
| V3 | Reproducer, iy_lims 2, `islbcn = 3` | itermx 30: `iterm 4` expected (the SOL limiter rows, unchanged; prototype). itermx 100: `iterm 1` *assumed* (prototype 47 iterations; RCA: nksol 60 for `islbcn = 1`). The acceptance at iy_lims 2 is the owner's (RCA Q2; Q2 below) |
| V4 | `UeRun().converge` (rundt) from dtreal 1e-10 to t_stop 1e-3 (`ii1max = 200`, `dt_kill = 1e-14`), after V2's first exmain; iy_lims 9999, `islbcn = 3`, `premeth = "banded"` | **rundt reaches t_stop** (its "SUCCESS: dt_tot >= t_stop"). Time-step cuts ("Converg. fails ... reduce time-step") are allowed (owner, 2026-12-08, replacing revision 2's "no failed step"); report their number, the dt of each and the rows the failed solve ends on. Expected [probe; `../uedge-wt/data/T107-B6/proto/v4_*`, `v4_*`]: the option-B prototype reaches t_stop (`dt_tot` 1.12e-3 s) with 3 cuts (banded) and 1 cut (ILUT); revision 2's form 1.22e-3 s with 4 cuts (banded and ILUT), two at the merged atoms `ni[2](4,2)`; `islbcn = 1` 0 cuts (banded). Reported, not judged: ILUT (with `islbcn = 1` rundt stops at 6.2e-9 s on the core-potential mode, RCA) and `isdtsfscal = 1` (revision 2's form, the same rows there: t_stop with 7 cuts; `islbcn = 1`: 2) |
| V5 | Conservation | (i) **The row.** At a non-converged state with `ylodt ≠ yl` (for example the reproducer's state after one Newton iteration of the first step, dtreal 1e-10, `isbcwdt = 0`), at iy_lims 9999 and 2: `yldot(iv)` from `pandf(-1,-1)` equals an independent Python recomputation of 3.1's P − T from `bbb.resco`, `bbb.fniy`, `com.vol`, `bbb.n0`, `bbb.ylodt(iv)` and `bbb.dtuse(iv)`, per species and iy, to round-off (relative 1e-12 of the row's largest term). (ii) **The pair's balance, built independently.** On every converged step of V4 and of the iy_lims 2 run of V3: per species and iy, `V_p·(n−n_old)/dt` equals the balance assembled from `fnix(ix_lim-1) − fnix(ix_lim+1)`, the radial faces `fniy(c, iy-1)` and `fniy(c, iy)` (the latter left out at the tip row) and the named sources (`snic`, `sniv·ni`, `psor`, `psorxr`, `psori`, `volpsor`, `nuvl`, `uesor_ni`, `voljcsor`), not from the `resco` sum, to ≤ 10·ftol of the row's scale, which is 1/sfscal (owner, 2026-12-08): nksol's `ftol` bounds |sfscal·f|, so the check is max |sfscal·f| ≤ 10·ftol over the merged rows; the copy row holds. Negative control: the same check fails with `islbcn = 1` (RCA probe 13: 26-88 % mismatch) |
| V6 | Jacobian | `jac_calc` (via `bbb.jaccapture`) vs a centred difference of `pandf(-1,-1)` with the time term (the RCA's probe 1, `islbcn = 3`), at iy_lims 9999 and 2: largest scaled difference ≤ 1e-3 of the row maximum. The yldot locality pattern of the stored limiter_d `bbb.islbcn=3` variant: no entry above `m_loc` = 100 |
| V7 | Conditioning at the reproducer's state, dt 1e-10 (RCA probe 5 with `islbcn = 3`) | smallest singular value other than the core-potential mode ≥ 1e-4 (prototype 3.4e-3, `islbcn = 2` 7.4e-7). |S dx| does not grow as 1/dt from 1e-10 to 1e-6 |
| V8 | `isbcwdt` | at a state with `ylodt ≠ yl` and `ylodt(iv2) = ylodt(iv)`, dtreal 1e-6, for `model_dt = 0` and `1` (`dtuse` from each run's exmain): the merged row's `dtuse(iv)` is the same with `isbcwdt = 0` and `1`, and the `ix_lim` row with `isbcwdt = 1` equals the row with `isbcwdt = 0` to round-off (the time term is counted once, with one step; 3.2). Unit test in `tests/yldot/test_limiter_setup.py` |
| V9 | OpenMP | Reproducer with `islbcn = 3`, 4 threads, `ppp.CheckJac = 1` and `ppp.CheckPandf1 = 1`, `OMPJacMinChunkLen` small enough to give more than one chunk: no mismatch beyond the known C2 round-off (`openmp-jacobian.md`) |
| V10 | yldot entries (8.3) | the new variant and sets stored by the `--only` release; class SENSITIVE (steady) with `ni[1] core`, `ni[2] core` moved, nothing else |
| V11 | Regression test | `tests/yldot/test_limiter_setup.py`: the reproducer at iy_lims 9999 with `islbcn = 3` takes its first step (`iterm == 1`, V2 (i)), V2 (ii), V8 and V14 |
| V12 | Impact and coverage (`physics-change.md` steps 7-8) | `impact.py switch --declaration docs/physics_specs/T249-limiter-conservative-pair-bc.md --variants all`: exit 0. `impact.py coverage`: exit 0. Every new statement is executed by limiter_d's guard-on runs if 3.3's one-line logical `IF`s are kept: the `ineudif = 3` statement by the guard-on `timestep` run (its assignment branch is reported, not gating), the tip statements by every guard-on run (`iy_lims = 5 ≤ ny`). If the implementation writes a block `IF` anyway, no guard pass takes its inner assignment (they leave out the sets that assign the guard key, `impact.py` `switch_runs`); only the guards-off pass could, through `set:limiter-islbcn3-ineudif3`, if coverage selects that set before it is stored (not checked here). Otherwise it needs the owner's `deferred` Untaken line with a ticket (Q5). The `set_dt` exception (3.2) is executed by limiter_d's guard-on runs: the harness's exmain calls `set_dt` (`bbb/odesolve.m:302`, nksol), with `isbcwdt = 0` at limiter_d's defaults. `get_fnrm`'s changed statement (its call of the shared rule) is executed by no judged run (no family calls `get_fnrm`; T385's gap, kept by the owner on 2026-12-08): untaken, it needs the owner's `deferred` Untaken line with a ticket (Q10) |
| V13 | Tip face closed | **At iy_lims 2 (reproducer):** the merged row at `iy_lims-1` has no Jacobian entry in the columns of the guard cells above it (`ni`, `up`, `te`, `ti`, `ng` of `(ix_lim..ix_lim+1, iy_lims)`) above 1e-6 of the row's largest (prototype ≤ 2.5e-8; 3.1e-3 with the face live, `tipcols.txt`). The 1e-6 limit is an empirical margin, not a structural zero: the leftover coupling is real (the non-orthogonal stencil of `fnix(ix_lim+1, iy_lims-1)`). **In limiter_d (tip row iy = 4), restated by the owner on 2026-12-08:** the tip-face part of those entries is ≤ 1e-6 of the row's largest, i.e. the row's derivative less the part that comes through the outer-face fluxes `fnix(ix_lim-1)` and `fnix(ix_lim+1)`. The entries themselves, 1.1e-4 (ions) and 0.15 (atoms) of the row's largest, are the outer faces' non-orthogonal stencil (`isnonog = 1`), which cell (7,4) shares and `islbcn = 2`'s row has too. At iy_lims 9999 the add-back is never taken (a run with and without it is identical) |
| V14 | The step rule (`set_dt`, `get_fnrm`; 3.2) | After exmain (nksol, `isbcwdt = 0`, dtreal 1e-6, `model_dt = 0`) on the reproducer at iy_lims 9999 and 2, and after `get_fnrm(1e-4)` on `tests/yldot/test_get_fnrm_timestep.py`'s annulus (`islimon = 1`, `ix_lim = 8`, `iy_lims = 5`): with `islbcn = 3` the merged rows' `dtuse` is `dtreal` (`dtreal_try`), every other algebraic row's 1e20, the `ix_lim+1` copy rows included; with `islbcn = 2` every algebraic row's is 1e20, as today. Unit tests in `test_limiter_setup.py` and `test_get_fnrm_timestep.py` |

### 8.3 yldot test plan

- **Override** (`tests/yldot/overrides.toml`, `["bbb.islbcn"]`): `values = [0, 1, 3]`. Update `reason` with the new
  value (`3 ni in 1 cell (copy), merged-pair balance with time term, tip face closed (T249)`; drop the stale line
  number `(4606)`) and `others`, which then covers the values other than 0, 1, 3 (2 is the default and gets no
  variant). The variant runs in the steady configuration, like the other values. It also gets its locality pattern
  (`[locality] variants = "all"` in limiter_d).
- **Sets** (`tests/yldot/combinations.toml`, `families = ["limiter_d"]`, `config = "timestep"`), so the time term is
  stored and checked. A key has one configuration, and `islbcn`'s is steady.
  - `set:limiter-islbcn3-dt`: `assign = { "bbb.islbcn" = 3 }`. Reason: the merged row's time term
    (`isbcwdt = 0`, `dtreal < 1e15`, nksol).
  - `set:limiter-islbcn3-bcwdt`: `assign = { "bbb.islbcn" = 3, "bbb.isbcwdt" = 1 }`. Reason: the row without its own
    time term, which `add_timestep` supplies.
  - `set:limiter-islbcn3-ineudif3`: `assign = { "bbb.islbcn" = 3, "bbb.ineudif" = 3 }`. Reason: the log-variable
    branch of `n_old` for the inertial atoms (`zi = 0`). It is a physics test of that branch, judged by the yldot suite
    once stored; it is not what makes coverage pass (V12). If it comes out INVALID it is stored as INVALID with its
    reason (owner rule, decision 23).
- **What the guard (`check_reference_change.py`) reads, and the PR's lines:**
  - `overrides.toml` `["bbb.islbcn"]` changed (values, `reason`, `others`): "override changed", **loosened**
    (`check_reference_change.py` `diff_overrides`).
  - `combinations.toml`, three new sets: "new set", **changed** (`diff_sets`).
  - `tests/yldot/test_limiter_setup.py` edited (V2, V8, V11, V14) and `tests/yldot/test_get_fnrm_timestep.py` (V14):
    test code, **loosened** on its own
    (`check_reference_change.py:41-49`).
  - The release's limiter_d manifest: the new variant and sets are additions (no line of their own); the new
    variant's locality pattern is "new locality patterns of variants", **changed**; the re-stored reasons of
    `bbb.islbcn=0/1/other` are not compared (`reason` is left out of the variant comparison).
  - So the PR carries `Test criteria: changed` and `Test criteria: loosened`, each with its justification, and needs
    the `tests/yldot/**` CODEOWNER's approval (`CLAUDE.md` → Hard rules). Ask the epic owner before adding the
    override and the sets (`physics-workflow.md` → A new switch in the yldot suite, item 3; AIUE-9 decision 23; T107
    autonomy-log #62 is delegated and provisional).
- **Order.** The impact check (V12) runs before the `--only` release (`physics-change.md` step 10:
  `make_references.py generate --from-commit <sha> limiter_d --only bbb.islbcn set:limiter-islbcn3-dt …`). A new
  value of an existing key adds entries to limiter_d's manifest only. No other family's inventory changes, so naming
  limiter_d alone is enough (it is not an owner family).

### 8.4 Expected scalings and limits

- Switch off (2): bit for bit.
- A volume-less pair (no sources, no net radial flux into the pair): the steady state of 3 equals that of 2.
- dt → small: the row tends to `n = n_old` (the pair's density is frozen over the step). The Newton step stays bounded,
  not ∝ 1/dt.
- dt ≥ 1e15 (steady runs): the row is the steady merged balance, P = 0.
- `iy_lims > ny`: the add-back is never taken; the row is the merged balance of round 1.

### 8.5 Not covered

limiter_d's own grid cannot take a time step for a separate reason (the annulus's empty right-guard columns, T395).
So the time-stepping criteria V2-V4 use the RCA's reproducer, not limiter_d. limiter_d checks the residual (V10,
V12, V13).

### 8.6 Documentation on the branch (`AI-layer: code-facts`)

- `physics-models.md`: the row of section 1.
- `boundary-conditions.md`, limiter paragraph (`.claude/context/boundary-conditions.md:19-31`): `islbcn = 3` and its
  rows, the closed tip face included. The sentence "A limiter case cannot take a time step ... (T249)" changes to: the
  default `islbcn = 2` cannot take a step from a state with flow converging on the pair (T249); `islbcn = 3` (or 0, 1)
  can on closed field lines; limiter_d's annulus has its own singularity (T395).
- `bbb/bbb.v` `islbcn` description (section 3.3), and the `isbcwdt` and `get_fnrm` descriptions (3.3, revision 3).
- `boundary-conditions.md` → Time term on BC rows (`.claude/context/boundary-conditions.md:127-137`): `set_dt` and
  `get_fnrm` give the `islbcn = 3` merged rows a differential row's `dtuse` under `isbcwdt = 0`, and those rows carry
  their own time term (revision 3). Its sentence "its return value is the same as before, since no row reads `dtuse`
  where the rule changes it" stops being true for those rows without the `get_fnrm` exception: that is why `get_fnrm`
  changes with `set_dt` (3.2, Q10).

## 9. Open questions and risks

1. **QM1, the tip face (owner; review round 1, S1-M1).** At `iy = iy_lims-1` the merged row borders the limiter's SOL
   guard cells, which no balance tracks. Options (2.5): (a) keep the face live, an unrecycled sink of ions and an atom
   exchange with the plates' recycling guard density; (b) close it in the pair's balance, zero flux through the tip of
   a zero-thickness limiter, as `islbcn = 0, 1, 2` have it; (c) recycle it, a new recycling closure for the tip.
   **Recommended: (b)**, the smaller and reversible one: one added term inside the new branch, the face then enters no
   equation as today, and on the iy_lims 2 reproducer `islbcn = 3` then follows `islbcn = 1` step by step instead of
   needing 4× the Newton iterations, with the pair's atoms out of the SOL limiter's failing mode. The spec is written
   for (b); (a) would remove the add-back, (c) would need a spec section and a switch of its own. (T107 autonomy-log #63,
   provisional: (b).)
2. **Q1, one guard or two (owner).** The spec proposes one value, the merged balance with its time term and closed tip
   (section 5). Split it (for example `islbcn = 4` for the algebraic merged balance M-a) only if the owner wants M-a
   selectable; the prototype gives no reason to. (T107 autonomy-log #62, provisional: one value.)
3. **Q2, acceptance at iy_lims 2 (owner; RCA Q2).** No closed-field-line form changes the iy_lims 2 first step at
   itermx 30: `islbcn = 1` and `3` behave the same there. Proposed: V2 (iy_lims 9999, default itermx) as the
   regression test, and iy_lims 2 at itermx 100 as a second, reported case. (#62, provisional: as proposed.)
4. **Q3, a later flip (owner).** Should the default move to 3 once it lands, given that 2 cannot take a time step
   whenever the flow converges on the pair? The flip is a separate PR and regenerates limiter_d in full. Not part of
   T249. It should wait for Q4: a flip to 3 with the energy pair rows at their default 2 would make the inconsistency
   of Q4 the default. (#62, provisional: a separate later PR.)
5. **Q4, the other pair selectors (owner).** `islbce = 2`, `islbci = 2`, `islbcg = 2` and `islbcp = 2` are also
   parallel flux-continuity rows that ignore the pair's volume terms. They showed no dt-scaled mode (their fluxes have
   a conductive or diffusive part that reads the pair's own value, RCA). With `islbcn = 3` they are no longer only a
   shared assumption: this value creates an inconsistency. The merged particle balance admits sources in the pair, so
   `fnix(ix_lim-1) ≠ fnix(ix_lim+1)` (prototype, iy_lims 9999 at 1.68e-3 s, iy = 2: parallel −1.17e21 s⁻¹ against
   sources 1.5e21 s⁻¹, `balance_mode3_9999.txt`). The default `islbce = 2` and `islbci = 2` rows still force
   `feex(ix_lim-1) = feex(ix_lim+1)` and `feix(ix_lim-1) = feix(ix_lim+1)` (`bbb/pandf_boundary.m:4648-4654` for
   `islbce = 2`), so conduction through the pair has to carry the difference in convected energy. A merged-pair form
   for the energy rows (and `islbcg`, `islbcp`) is a follow-up ticket, spec first, not this one; Q3's flip is
   conditional on it. (#62, provisional: a follow-up ticket, filed after the spec review.)
6. **Q5, coverage of the `ineudif = 3` statement (owner only if the form changes).** With 3.3's one-line logical `IF`
   the statement is executed by the guard-on `timestep` run, and coverage passes without the set (V12). #62's answer
   (store `set:limiter-islbcn3-ineudif3` in B6's own `--only` regeneration so the line is taken) would not have
   helped: the release is step 10, after the coverage step 8, and the guard passes leave out sets that assign the guard
   key (only the guards-off pass might run the set, if coverage selects it unstored; not checked here). The set stays, as a physics test of the log branch (8.3). Only if the implementation writes a block `IF` does
   the inner assignment need the owner's `deferred` Untaken line with a ticket; an agent never writes that line.
7. **Q6, overrides and sets (owner).** Adding value 3 and the three sets, and the test-file edits, change the guarded
   set: `Test criteria: changed` (the new sets, the new locality pattern) and `loosened` (the changed override, the
   edited `test_limiter_setup.py`). This needs the CODEOWNER's approval and the epic owner's agreement (8.3).
   (#62, provisional: both lines in the PR, the owner approves at merge.)
8. **Q7, real limiter grids (risk).** No family has a flux grid with a limiter (`setlimindex`, thin guard cells,
   `isnonog = 1` set by `grd`). The merged balance there uses the guard cells' small `vol` and radial geometry, which
   the geometry approximates (`dynog` from the neighbours, the non-orthogonal stencil skipped). The form is the same,
   but the test families do not exercise that regime. Monte-Carlo neutral coupling (`get_neutral_moments`) across the
   tip face is not removed (3.1).
9. **Q8, `model_dt` and the first step's `n_old`.**
   - *`model_dt`: answered by the owner on 2026-12-08 (option B).* T uses the row's own `dtuse(iv)`, and `set_dt` gives
     the merged rows a differential row's step by the `model_dt` rule (3.2). Revision 2's caveat (with `model_dt` 2 or
     5 and a large `dtreal` the row was in effect algebraic) is gone, and with `isbcwdt = 0` and `1` the row's step is
     the same. Left as a risk, untested: for `model_dt` 4-6 the step comes from `dtoptx(ix_lim,iy)`, which also takes
     the pair's algebraic `te` and `ti` rows (3.2).
   - *`n_old` (risk; owner if wanted).* `n_old` from `ylodt(iv)` alone makes the first step from a state where the copy
     row does not hold non-conservative by one pair cell's density difference; the volume-weighted `n_old` (3.2) is an
     option the owner may ask for. (#63, provisional: as written.)
10. **Q9, B3/T122 (coordination).** If B3's selector range check lands first, B6 must add 3 to `islbcn`'s allowed
    values (section 5).
11. **Q10, `get_fnrm` and its coverage (owner; new in revision 3). Decided: (a), owner, 2026-12-08.** The step rule is one helper shared by `set_dt`
    and `get_fnrm` (3.2). No judged yldot run calls `get_fnrm` (T385's gap, which the owner kept when closing T385 on
    2026-12-08), so `get_fnrm`'s changed statement, its call of the helper, is untaken in `impact.py coverage`: exit 3
    until an `Untaken` line covers it. Options:
    - (a) change `get_fnrm` with `set_dt`; the owner, after the coverage run, adds a `deferred` line for that
      statement (`Untaken: bbb/ext_neutrals.m:<line> deferred T<N> (<owner>, <date>, <why>)`, naming T385 reopened
      or a new ticket), and V14 checks the routine by unit test as T385's resolution relies on;
    - (b) leave `get_fnrm` as it is: for `islbcn = 3` it then gives the merged rows `dtuse = 1e20`, its norm lacks
      their time terms (no longer "the norm nksol sees", its `.v` promise), and it leaves `dtuse` so that a later
      direct `pandf` call lacks them too; the `.v` description would say so.
    **Decided (a)** (owner, 2026-12-08; it was the recommendation). `get_fnrm` exists to apply `set_dt`'s rule (T136), and `boundary-conditions.md`'s statement
    that the rule is invisible to its return value would become false for these rows under (b). The `deferred` line
    is the owner's to write; an agent never writes it.
12. **Risk: other `pandf` callers.** Any `pandf` call with nksol, `dtreal < 1e15` and `isbcwdt = 0`, the
    Jacobian-flag evaluations included, contains T. Before `exmain` has set `ylodt` and `dtuse` (a user's direct
    `bbb.pandf` call), T uses whatever they hold (`dtuse` 1e20 after `ueinit`, `dtreal_try` after `get_fnrm`), as
    `add_timestep` does for the nksol-flagged evaluation.

## 10. References

- T. D. Rognlien, J. L. Milovich, M. E. Rensink and G. D. Porter, "A fully implicit, time dependent 2-D fluid code for
  modeling tokamak edge plasmas", J. Nucl. Mater. 196-198 (1992) 347-351, doi:10.1016/S0022-3115(06)80058-9. UEDGE's
  finite-volume, fully implicit Newton-Krylov formulation, for divertor and limiter tokamaks.
- K. E. Brenan, S. L. Campbell and L. R. Petzold, *Numerical Solution of Initial-Value Problems in
  Differential-Algebraic Equations*, SIAM Classics in Applied Mathematics 14, Philadelphia, 1996 (corrected
  republication of North-Holland, 1989), ISBN 0-89871-353-6. DOI not verified here. Index of a DAE, BDF on higher-index
  systems (Ch. 3) and the conditioning of the iteration matrix (Ch. 5); chapter-level, sections not re-checked.
- E. Hairer and G. Wanner, *Solving Ordinary Differential Equations II: Stiff and Differential-Algebraic Problems*,
  2nd revised ed., Springer Series in Computational Mathematics 14, Springer, 1996, doi:10.1007/978-3-642-05221-7.
  Ch. VII, index-2 problems and their numerical treatment; chapter-level.
- S. V. Patankar, *Numerical Heat Transfer and Fluid Flow*, Hemisphere, 1980. Ch. 3, the basic rules of control-volume
  discretisation (the same face flux for both neighbouring volumes); chapter-level, section not re-checked.
- J. J. Quirk, "An alternative to unstructured grids for computing gas dynamic flows around arbitrarily complex
  two-dimensional bodies", Computers & Fluids 23 (1994) 125-142, doi:10.1016/0045-7930(94)90031-0. Cell merging for
  degenerate cut cells in finite-volume schemes: the precedent for merging cells that cannot carry their own balance;
  cited as an analogy, the merging details not checked.
- UEDGE source at v9-develop cdb149e3 (moved on 2026-12-08 from 4625d8e6 and B1 24ff14b8), cited by file:line
  throughout; the T249 RCA and its probes (tracker record above; `../uedge-wt/data/T249/probes/`).

## Reviews

### Round 1 (uedge-reviewer, 2026-12-05): REVISE, 0 BLOCKER, 1 MAJOR, 7 MINOR

Report: `.claude/work/T107-B6/reviews/T249-spec-round1.md` (local, not committed). Response, round 2:

| ID | Finding | Disposition |
|---|---|---|
| S1-M1 (MAJOR) | The radial face at `iy_lims-1` to the limiter's SOL guard cells is live in the merged row and nothing recycles it; §2.4 misdescribed it; §8.1's iy_lims 2 attribution unqualified | **Fixed.** 2.1 describes the face and the guard rows; new 2.5 gives its model, its size (2-3× the row's other ion terms and 2.6× the domain's ion core influx at iy_lims 2, t = 0; 2.2e25 atoms/s, 8e3× the other terms, after one step; no tip face at iy_lims 9999), the options (a), (b), (b'), (c), and the recommendation (b), probed: with the tip closed `islbcn = 3` follows `islbcn = 1` step by step at iy_lims 2, the pair's atoms leave the failing mode, and the merged row's coupling to the guard cells drops from 3.1e-3 to ≤ 2.5e-8. 3.1 adds the tip term, 3.3 the sketch and `Use` lines, 2.4 "Conservative" rewritten, 8.1 attribution qualified, new V13, QM1 to the owner, the impact Description updated (Blocks, Cells unchanged) |
| S1-m1 | F's "returns to the stagnation degeneracy as dt grows" not probed and against the measured scaling | **Fixed.** 2.3 table and "Why the time term": F rejected on its steady state alone; its large-dt limit is islbcn = 2's row, not singular at the reproducer's state (σ 9.3e-5, reviewer's probe) |
| S1-m2 | With `islbcn = 3` the pair admits sources, so the `islbce/islbci = 2` rows create an inconsistency, not only share one | **Fixed.** Q4 says so with the numbers; Q3's flip made conditional on Q4 |
| S1-m3 | V5 ambiguous and near-tautological | **Fixed.** V5 split: (i) `yldot(iv)` against an independent recomputation of P − T at a non-converged state, (ii) the pair balance from `fnix`, `fniy` and the named sources, with `islbcn = 1` as the negative control |
| S1-m4 | Coverage gates per statement; the one-line logical IF is executed by the guard-on timestep run; #62's Q5 answer would land after coverage | **Fixed.** 3.3 requires one-line logical `IF`s and says why; V12 and Q5 rewritten; the `ineudif3` set kept as a physics test of the log branch; a block `IF` would need an owner's `deferred` line with a ticket |
| S1-m5 | V1's "nothing else fails" misses the `bbb.islbcn=other` reason; the test-file edit is loosened on its own | **Fixed.** V1 names the `=other` reason report and its fix (the `--only bbb.islbcn` release re-stores it); 8.3 lists every guard consequence (override loosened, new sets changed, test code loosened, new locality pattern changed, reasons not compared) and drops the override reason's stale `(4606)` |
| S1-m6 | Time-term edge cases unstated (vodpk, daspk, model_dt 2/5, fdtnixy, n_old from ylodt(iv) only) | **Fixed.** 3.2 states each; the volume-weighted `n_old` is offered as an option (Q8), not specified, because it would make `isbcwdt = 0` and `1` differ on such a step |
| S1-m7 | v9-develop's `islbcn = 2` branch is 4512-4519; B1's tip is 24ff14b8 | **Fixed.** Header, 3.1 table and References |

Other changes in round 2: 1 Summary (closed tip), 2.4 "Well-posed" and "Steady-state relation" (the tip), 4 inputs read,
5 guard text and the one-guard argument, 7 stencil/locality/OpenMP notes for `fniy`, 8.4 the `iy_lims > ny` limit,
8.5 V13, 8.6 the tip in `boundary-conditions.md`, Q7 the MC-neutral caveat. The impact block's Guard, Check, Configs,
Families, Blocks and Cells lines are unchanged.

### Round 2 (uedge-reviewer, 2026-12-05): APPROVE, 0 BLOCKER, 0 MAJOR, 2 MINOR

Report: `.claude/work/T107-B6/reviews/T249-spec-round2.md` (local, not committed). Round 1's findings are all resolved. The minors were fixed by the coordinator:

| ID | Finding | Disposition |
|---|---|---|
| S2-m1 | The closed row's leftover 2.5e-8 coupling to the guard cells was called finite-difference noise; it is a real dependence through the non-orthogonal stencil of `fnix(ix_lim+1, iy_lims-1)`, so V13's 1e-6 limit is an empirical margin | **Fixed.** 2.5 table, 3.2 and V13 attribute it to the stencil; V13 calls its limit empirical |
| S2-m2 | QM1 and Q8 did not cite #63's provisional answers; 3.3 said "six groups" for seven | **Fixed** |

### Revision 3 (uedge-physics, 2026-12-08): the time term's step, after the implementation's escalation

**Trigger.** The implementation of revision 2 (`../uedge-wt/data/T107-B6/wip-uncommitted.diff`) failed V2 and V11 at
the deck defaults: iterm 4 after 30 iterations at iy_lims 9999, dt 1e-10 (`step_9999_3.txt`), where `islbcn = 1`
takes 15. The Jacobian was right (V6 ≤ 7e-9). The implementer and the batch agent traced it to the row scaling
(`.claude/work/T107-B6/handoff.md`, 08:12 and 08:40 PST): with `isdtsfscal = 0` exmain calls `sfsetnk` before
`set_dt` (`bbb/odesolve.m:292-303`) while `dtuse` is `ueinit`'s 1e20 (`bbb/odesetup.m:985`), so no differential row's
`sfscal` holds its `1/dt`; revision 2's T, written with `dtreal`, put `1/dtreal` into the merged rows' alone. Runs that
change only the scaling (`isdtsfscal = 1`: 10 iterations; the prototype that takes T out of `sfsetnk`,
`proto-T-gate.diff`: 15) or only the preconditioner (banded 10; more ILUT fill 12) converge (`stepvars/`, `proto/`).
V4 reached t_stop with 4 cuts where revision 2 asked for none (`v4_*`). Revision 2's section 7 ("the merged row's norm
is `1/dt`-dominated at small dt, like any interior density row") was wrong at the default.

**Owner's decisions (2026-12-08).**
1. **Option B.** T uses `dtuse(iv)`, and `set_dt` gives the merged rows a differential row's `dtuse` instead of the
   algebraic rows' 1e20 under `isbcwdt = 0` (`bbb/oderhs.m:2634-2639`), so `sfsetnk` treats T exactly as every
   differential row's `1/dt`. This settles revision 2's Q8 (`model_dt`).
2. **V4** becomes "rundt reaches t_stop": time-step cuts allowed, their count reported (replacing "no failed step").
3. **Q10 (a).** `get_fnrm` changes with `set_dt` (one shared helper); its untaken statement gets the owner's
   `deferred` Untaken line after the coverage run (an agent never writes it), and V14 checks it by unit test.

**Changes.** 1 (Summary: the `set_dt` exception); 3.1 (T with `dtuse(iv)`; the gate paragraph); 3.2 (rewritten as
"The time term's step": the merged rows' `dtuse`, the exception in `set_dt` and `get_fnrm` as one shared helper, its
effect with `isbcwdt` 0 and 1 and with `isdtsfscal` 0 and 1, OpenMP, the yldot harness, `model_dt` answered); 3.3
(`Use` of `dtuse`, the sketch with `dtuse(iv)`, a sketch of the exception, coverage of the helper, the `isbcwdt` and
`get_fnrm` `.v` descriptions); 4 (reads `dtuse`); 5 (the exception belongs to the one guard); 6 (Description;
re-frozen, above); 7 (locality and OpenMP of
`dtuse`; Scaling rewritten with the measured `sfscal`, `../uedge-wt/data/T107-B6/r3/`; the first step's dependence on
the scaling); 8.1 (the Python prototype's scaling was `isdtsfscal = 1`'s); 8.2 V2 (probe-backed, and a scaling check),
V4 (reaches t_stop), V5 (i) and V8 (`dtuse(iv)`, `model_dt` 0 and 1), V11, V12 (coverage of the exception and of
`get_fnrm`), new V14 (the step rule); 8.3 (the `get_fnrm` test file); 8.6 (`boundary-conditions.md` → Time term on BC
rows); 9 (Q8 answered for `model_dt`, the `n_old` part kept; new Q10, `get_fnrm` and its coverage; risk 12).
Unchanged: the model (P, the closed tip, the copy row), the kind, the guard, and the impact block's `Guard`, `Check`,
`Configs`, `Families`, `Blocks` and `Cells`.

**Next.** A `uedge-reviewer` verification round on this revision (round 3: REVISE, 0/1/2, all text: Q10 recorded
as decided, V8 qualified for `isyloext`, the second `set_dt` caller named; fixed by the coordinator, 2026-12-08),
then the implementation.

### Implementation review round 1 (uedge-reviewer, 2026-12-08): REVISE, 0 BLOCKER, 3 MAJOR, 3 MINOR, no code change

The MAJORs were the owner's to close (record, Findings and decisions; T107 autonomy-log #149, #150), all on 2026-12-08:

1. The flag difference of `ni[1]` and `ni[2]` in limiter_d's `bbb.ishosor` variant: accepted (6, the `Accepted` lines).
   Under `ishosor = 1` the sources are averaged only in the full RHS evaluation, so the Jacobian is built from the
   unaveraged source, as in every interior ni row. Follow-up: T416.
2. `get_fnrm`'s untaken statement: deferred under T385 (6, the `Untaken` line; Q10).
3. V13 on limiter_d: restated as the tip-face part ≤ 1e-6 (8.2).
4. V5 (ii): the row's scale is 1/sfscal (8.2).

On 2026-12-10 the branch merged v9-develop 4808befb (T107-B3). Its T122 range check of `islbcn` (`chkbcsel`,
`bbb/odesetup.m`) lists 3 since then (section 5, Ordering with B3; Q9).
