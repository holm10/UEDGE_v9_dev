# Synthetic ion-atom thermal exchange at the charge-exchange frequency (T267 rehearsal)

Status: draft for spec review (round 0). Tracker ticket T267, a rehearsal of the physics-change workflow. This
spec lives in `.claude/work/T267/` and is **never committed** (owner's rule for this rehearsal); the change it
specifies is never merged. Source lines cited below are at worktree HEAD `1ab39c9f`.

Provenance labels used throughout: **[assumed]** = part of the synthetic rehearsal model as requested, no physical
source; **[derived here]** = follows from the requested formula and the UEDGE source; **[code]** = read from the
UEDGE source at the cited line. No literature is cited (owner's instruction: the model is synthetic).

---

## 1. Summary

Two separable source terms are added to the neutral-gas energy routine `engbalg` (`bbb/pandf_gas_energy.m:11`),
next to its existing `cftiimpg` loop (`bbb/pandf_gas_energy.m:288-305`):

- **Term A (guard `cfsyntgh`)**: a thermal energy gain of the hydrogen atoms (gas species `igsp = 1`) from the ions at
  the charge-exchange frequency, added to the gas energy source `segc(ix,iy,1)`. One-sided: the ions do not lose it
  in this term.
- **Term B (guard `cfsyntil`)**: the matching thermal energy loss of the ions, added to the ion energy source
  `seic(ix,iy)`.

Both apply only when the atoms have their own energy equation and their energy is not counted in the ion energy
equation: `istgon(1) = 1` and `cftiexclg = 0`. With both multipliers at 1 the pair is an energy-conserving ion-atom
exchange (pointwise: S_A + S_B = 0 in every cell).

The model is **[assumed] (synthetic rehearsal term)**: it exists to exercise the spec → review → implement → review
pipeline and the impact/coverage tooling, not to improve UEDGE's physics. Section 9 records that, in the families that
reach it, the pair duplicates a CX exchange the code already has (`seit`), so it is not a physically correct addition.

**Proposed kind of change** (`.claude/context/physics-change.md` → Kinds of change): **New physics**. Two new
multiplier switches, default 0 (off, bit for bit), permanent, one flip PR per switch (in the order of Section 5).
It is not a change to existing physics: no existing term's form or coefficient is altered or replaced; the new terms
are additive and the old behaviour is the default. It is not a bug fix and not numerics.

**Physics-model index** (`.claude/context/physics-models.md` → Models): adds one row (the rehearsal is never merged,
so the row lives only on the rehearsal branch):

```
| Synthetic ion-atom thermal exchange at nucx (T267 rehearsal, never merged) | `cfsyntgh` `bbb/bbb.v:<line>` (guard, on at 1), `cfsyntil` `bbb/bbb.v:<line>` (guard, on at 1); active only with `istgon(1) = 1` and `cftiexclg = 0` | off (0.) | `engbalg` `bbb/pandf_gas_energy.m:11` | `.claude/work/T267/spec-synthetic-atom-ion-exchange.md` (uncommitted) |
```

No row of the Equations table changes (the terms enter the existing ion energy and gas energy residuals).

---

## 2. Physics model

### 2.1 Equations [assumed]

Per unit volume, for the hydrogen atoms (density n_a, temperature T_a) and the ions (temperature T_i), with ν_cx the
charge-exchange frequency seen by one atom (rate coefficient times ion density):

    atom energy equation:  d/dt(3/2 n_a T_a) + ...  =  ... + C_A * (3/2) n_a ν_cx (T_i - T_a)        (A)
    ion  energy equation:  d/dt(3/2 n_i T_i) + ...  =  ... - C_B * (3/2) n_a ν_cx (T_i - T_a)        (B)

C_A = `cfsyntgh`, C_B = `cfsyntil`. Interpretation [assumed]: each CX event per unit time and volume
(n_a ν_cx) is taken to move a thermal energy 3/2 (T_i - T_a) from the ion population to the atom population.

### 2.2 Assumptions and regime [assumed]

- Atoms and ions are each Maxwellian with their own temperatures; the exchange is a pure relaxation of T_a toward
  T_i at frequency ν_cx (no momentum or kinetic-energy part, no velocity dependence of the rate beyond what `nucx`
  already contains).
- Only the hydrogen atom species (`igsp = 1`); no molecules, no impurity gas.
- Valid as a rehearsal wherever UEDGE runs with an evolved atom temperature (`istgon(1) = 1`) whose energy is
  excluded from the ion energy equation (`cftiexclg = 0`). No regime restriction is claimed beyond that.

### 2.3 Properties [derived here]

- Sign: S_A > 0 (atoms heated) where T_i > T_a; S_B has the opposite sign of S_A.
- Relaxation: term A alone drives T_a toward T_i at rate ν_cx (from (A), dT_a/dt contribution = C_A ν_cx (T_i - T_a));
  term B alone drives T_i toward T_a at rate C_B (n_a/n_i) ν_cx. Both are restoring (negative feedback), never
  destabilising.
- Conservation: S_A + S_B = (C_A - C_B) (3/2) n_a ν_cx (T_i - T_a) vol. Zero pointwise for C_A = C_B; otherwise term
  A alone creates energy and term B alone destroys it (intentionally one-sided, separable terms).
- Vanishes identically when T_i = T_a, when n_a = 0 or ν_cx = 0, when either multiplier is 0 (for its own term), and
  whenever `istgon(1) /= 1` or `cftiexclg /= 0`.

---

## 3. UEDGE formulation

### 3.1 Discrete form (cell centred) [derived here from the request]

For every cell `(ix,iy)` with `iy = j2omp..j5omp`, `ix = i2omp..i5omp` (the same ranges as the `cftiimpg` loop,
`bbb/pandf_gas_energy.m:290-291`), and only if `istgon(1) == 1` and `cftiexclg == 0.`:

    S_A(ix,iy) =  cfsyntgh * 1.5 * ng(ix,iy,1) * nucx(ix,iy,1) * (ti(ix,iy) - tg(ix,iy,1)) * vol(ix,iy)
    S_B(ix,iy) = -cfsyntil * 1.5 * ng(ix,iy,1) * nucx(ix,iy,1) * (ti(ix,iy) - tg(ix,iy,1)) * vol(ix,iy)

    segc(ix,iy,1) = segc(ix,iy,1) + S_A(ix,iy)
    seic(ix,iy)   = seic(ix,iy)   + S_B(ix,iy)

No neighbour cell is read: `ixm1`/`ixp1` are not needed. All quantities are cell-centred.

### 3.2 Quantities, storage and units [code]

| Symbol | UEDGE array | Declared | Units (internal) | Grid |
|---|---|---|---|---|
| n_a | `ng(ix,iy,1)` | Compla | m^-3 | cell centre; for inertial atoms (`isupgon(1)=1`) a copy of `ni(,,iigsp)` (`bbb/convert.m:283`) |
| ν_cx | `nucx(ix,iy,1)` | `bbb/bbb.v:2210` "charge-exchg rate for neut(sigv*ni)" | 1/s | cell centre; set in `calc_volumetric_sources` (`bbb/pandf_plasma_continuity.m:312-321`, `icnucx` 0/1/2; for multispecies `bbb/pandf_plasma_continuity.m:494`, `:597`) |
| T_i | `ti(ix,iy)` | Compla | **J** (not eV) | cell centre |
| T_a | `tg(ix,iy,1)` | Compla | **J** | cell centre |
| vol | `vol(ix,iy)` | Comgeo | m^3 | cell centre |
| gas energy source | `segc(0:nx+1,0:ny+1,1:ngsp)` | `bbb/bbb.v:2291`, `+threadprivate` | J/s per cell (see note) | cell centre |
| ion energy source | `seic(0:nx+1,0:ny+1)` | `bbb/bbb.v:2290`, `+threadprivate` | J/s per cell | cell centre |

Note on `segc` units: its `.v` bracket reads `[J/(sm**3)]`, but every existing contribution is multiplied by
`vol(ix,iy)` (`bbb/pandf_gas_energy.m:69-77`) and it is added to `reseg` without a volume factor
(`bbb/pandf_gas_energy.m:350-352`), so it is in J/s per cell, as `seic` is. The new term follows the code, not the
bracket (the bracket is left as is; not in scope).

### 3.3 Dimensional analysis [derived here]

    [1.5] [ng] [nucx] [ti - tg] [vol] = 1 * m^-3 * s^-1 * J * m^3 = J/s

matches `segc` and `seic` (J/s per cell), and the residual normalisation `reseg/(vol*ennorm)`, `resei/(vol*ennorm)`
(`bbb/pandf.m:298-311`; `ennorm` [J/m**3], `bbb/bbb.v:1304`) gives 1/s, as every energy row. No `ev` factor
appears: temperatures are already in J.

### 3.4 Where the terms enter the residuals [code]

Call order in `pandf` (`bbb/pandf.m:623-696`): `calc_volumetric_sources` (zeroes `seic`,
`bbb/pandf_plasma_continuity.m:193`; computes `nucx`) → … → `engbalg` (`bbb/pandf.m:654`; zeroes `segc` at
`bbb/pandf_gas_energy.m:59`) → … → `calc_gas_energy_residuals` (`bbb/pandf.m:693`; `reseg(ix,iy,igsp) = -div fegx/fegy
+ segc(ix,iy,igsp)`, `bbb/pandf_gas_energy.m:350-352`) → `calc_atom_seic` (`bbb/pandf.m:694`, additive) →
`calc_plasma_energy_residuals` (`bbb/pandf.m:696`; `resei = seic + …`, `bbb/pandf_plasma_energy.m:1018-1019`).

Hence:

- Term A must be added **after** `segc = 0.0` and the v·∇p_g loop (`bbb/pandf_gas_energy.m:59-80`), i.e. at the end
  of `engbalg` next to the `cftiimpg` block. It reaches the **tg[1]** row (`reseg(,,1)` → `yldot(idxtg(,,1))`).
- Term B is added to `seic` inside `engbalg`, after `seic` is zeroed in `calc_volumetric_sources` and before
  `calc_plasma_energy_residuals` reads it. It reaches the **ti[1]** row.
- `rscalf` (`bbb/oderhs.m:537`; `isflxvar = 0`, `isrscalf = 1`) rescales the ti and tg rows using only **density**
  time derivatives (`bbb/oderhs.m:649-652`, `:668-670`, `:680-682`), so a change to an energy residual is not carried
  into any other row.
- No boundary row reads `segc`, `seic`, `reseg` or `resei` (none of the four names occurs in
  `bbb/pandf_boundary.m`).

### 3.5 Placement and form for the implementer [derived here]

At the end of `engbalg`, after the `cftiimpg` block (`bbb/pandf_gas_energy.m:288-305`) and before `return`:

    if (ngsp >= 1 .and. istgon(1) == 1 .and. cftiexclg == 0.) then
      do iy = j2omp, j5omp
        do ix = i2omp, i5omp
          (local) t0 = 1.5*ng(ix,iy,1)*nucx(ix,iy,1)*(ti(ix,iy) - tg(ix,iy,1))*vol(ix,iy)
          if (cfsyntgh .ne. 0.) segc(ix,iy,1) = segc(ix,iy,1) + cfsyntgh*t0
          if (cfsyntil .ne. 0.) seic(ix,iy)   = seic(ix,iy)   - cfsyntil*t0
        enddo
      enddo
    endif

Requirements (not style suggestions):

1. **Bit for bit with the guards off.** With `cfsyntgh = cfsyntil = 0` no store to `segc` or `seic` may happen
   (no `x + 0*y`, which is not an identity for non-finite `y` and can change `-0.0`). The per-term `if` above, or an
   outer test that skips the loop when both are 0, satisfies this.
2. The two terms must be separately switchable (each its own statement under its own multiplier): term A on alone
   must leave `seic` untouched, and term B alone must leave `segc` untouched.
3. Loop ranges are exactly `j2omp..j5omp`, `i2omp..i5omp` (`initialize_ranges`; `CLAUDE.md` → Core code patterns).
   Never the whole grid.
4. Use an existing local scratch real of `engbalg` (e.g. `t0`, declared at `bbb/pandf_gas_energy.m:23`) or a new local;
   no new module array. `segc` and `seic` are already `+threadprivate` (`bbb/bbb.v:2290-2291`), so no new shared state
   is written inside `pandf` (`openmp-jacobian.md`).
5. `cftiexclg == 0.` is an exact test on an input real (the gate the request names). It depends only on inputs, never
   on the state, so it introduces no discontinuity in the Newton Jacobian.
6. MPPL: the names contain none of the converter's substrings (`float`, `break`, `while (`, `#` in strings).

---

## 4. Inputs and data

| Name | Group (`bbb/bbb.v`) | Type | Units | Default | Physical value | Meaning |
|---|---|---|---|---|---|---|
| `cfsyntgh` | `Coefeq` (after `cftiimpg`, `bbb/bbb.v:289`) | real, `+input` | `[ ]` (dimensionless) | `/0./` | 1 | multiplier of term A |
| `cfsyntil` | `Coefeq` (after `cfsyntgh`) | real, `+input` | `[ ]` | `/0./` | 1 | multiplier of term B |

No rate tables or new coefficients: `nucx(,,1)` is the existing CX frequency, computed by whatever `icnucx` selects.
Default 0 leaves every existing run unchanged bit for bit (Section 3.5, requirement 1).

---

## 5. Guards

In flip order (each flip a later PR of its own; this spec flips nothing):

1. **`cfsyntgh`** — `real [ ] /0./ +input`, group `Coefeq`. On at **1**. Suggested description:
   `#Coef, synthetic T267 term: atom (igsp=1) heating 1.5*ng*nucx*(ti-tg) in segc; only istgon(1)=1, cftiexclg=0`
2. **`cfsyntil`** — `real [ ] /0./ +input`, group `Coefeq`. On at **1**. Suggested description:
   `#Coef, synthetic T267 term: ion cooling -1.5*ng*nucx*(ti-tg) in seic; only istgon(1)=1, cftiexclg=0`

Both default **off** (0.), bit for bit with the switches off; both permanent. Each is a new yldot variant key
(`bbb.cfsyntgh`, `bbb.cfsyntil`): the PR tier reports `missing:` for both until their `--only` references exist
(`physics-workflow.md` → A new switch in the yldot suite).

---

## 6. Expected impact

### 6.1 Which families run the code [derived here, from the family inputs and the stored manifests]

The terms run only where `istgon(1) = 1` **and** `cftiexclg = 0` in a judged run:

- **d_only_tg**: `bbb.istgon[0] = 1`, `bbb.cftiexclg = 0.0` (`tests/yldot/families/d_only_tg/input.py:112-113`); stored
  blocks include `ti[1]` and `tg[1]`. Inertial atoms (`isupgon[0] = 1`, `:79`), so `ng(,,1)` is the copy of `ni(,,2)`.
- **d_mols_tg**: `bbb.istgon[0:2] = 1`, `bbb.cftiexclg = 0.0` (`tests/yldot/families/d_mols_tg/input.py:157-158`);
  stored blocks include `ti[1]`, `tg[1]`, `tg[2]`.

Every other family is a negative control. Checked against every manifest's classes for `bbb.istgon` and
`bbb.cftiexclg` and against `tests/yldot/combinations.toml`:

- `cftiexclg` is 1.0 in all other families' defaults; their `bbb.cftiexclg` SENSITIVE variant applies 1.1. So the
  `bbb.istgon` EQSET variants that set `istgon(1) = 1` (all of `d_c`, `d_mols`, `d_only`, `dnbot_d`, `dnull_imp2`,
  `imp7`, `ortho`, the `sf*_imp6`, the `slab_*`; `large_dd2c`'s applies `[1,0,1,1,1,1]`) still have `cftiexclg = 1`
  and the terms stay off. `limiter_d`'s `bbb.istgon` variant is INVALID.
- `large_dd2c` evolves `tg(,,2)` only (`bbb.istgon[1] = 1`, `tests/yldot/families/large_dd2c/input.py:250`, Python
  index 1 = Fortran `igsp = 2`), with `cftiexclg = 1`: off.
- The `slab_fixlb2`/`slab_fixrb2` sets `set:isfixlb2-tg-rlimiter`, `set:isfixrb2-tg-rlimiter` turn `istgon` on with
  `cftiexclg = 1`: off.
- In the two declared families, the runs that switch the terms off are the `bbb.istgon` EQSET variant (it sets
  `istgon(1) = 0`), the `bbb.cftiexclg` variant (applies 1.0) and `set:tg-cftiexclg05` (0.5, not 0). A primary that
  does not fire there is not a miss (`impact.py` judging rules). The `bbb.isupgon` SENSITIVE variant (all 0) keeps the
  gate open and runs the terms with diffusive atoms: still only `ti[1]`/`tg[1]`.

### 6.2 Blocks and routes [derived here]

- Term A changes `segc(,,1)` → `reseg(,,1)` → the **tg[1]** row only. Term B changes `seic` → `resei` → the
  **ti[1]** row only.
- **No coupled blocks.** No density residual changes, so `rscalf` carries nothing into another row (it rescales the
  energy rows by density derivatives only, `bbb/oderhs.m:649-682`); neither `segc` nor `seic` is read by any other
  residual or by a boundary row (Section 3.4). Equipartition-like feedback between ti and tg happens through the
  state, never within one evaluation, so it does not create a coupled block.
- **Flag difference: none expected.** The terms are cell-local (only `(ix,iy)` values, all inside the local Jacobian
  window), use `initialize_ranges`' ranges, and `nucx` is saved/restored around the local evaluation
  (`bbb/pandf_jacobian.m:27`, `:114`). Hence `Check: yldot` only.
- **First differing intermediate** on the defaults (the diagnostic order of `tests/yldot/harness/compare.py`
  `PANDF_ORDER`, where `seic` is placed under `calc_volumetric_sources`, before `segc` under `engbalg`): `segc` for
  term A alone, `seic` for term B alone and for both together.
- Both configurations: the steady and timestep defaults of both families evaluate the same residuals (the time step
  adds a term to the same rows), so `Configs: steady, timestep`.
- Not an owner family: `--owner-variants` is not needed for the final `switch` run.

### 6.3 Declaration

```impact
Guard: bbb.cfsyntgh=1
Check: yldot
Configs: steady, timestep
Families: d_only_tg, d_mols_tg
Blocks: d_only_tg: primary tg[1]
 d_mols_tg: primary tg[1]
Intermediate: segc; d_only_tg: seic (coordinator stand-in, 2026-12-04, T374 throwaway rehearsal: the accepted seic write precedes segc); d_mols_tg: seic (coordinator stand-in, 2026-12-04, T374 throwaway rehearsal: the accepted seic write precedes segc)
Accepted: d_only_tg yldot ti[1] (coordinator stand-in, 2026-12-04, T374 throwaway rehearsal: the planted seic write, bbb/pandf_gas_energy.m:317)
 d_only_tg bbb.fdttixy flag difference ti[1] (coordinator stand-in, 2026-12-04, T374 throwaway rehearsal: the same write in the ti equation-off variant)
 d_mols_tg yldot ti[1] (coordinator stand-in, 2026-12-04, T374 throwaway rehearsal: the planted seic write, bbb/pandf_gas_energy.m:317)
 d_mols_tg bbb.fdttixy flag difference ti[1] (coordinator stand-in, 2026-12-04, T374 throwaway rehearsal: the same write in the ti equation-off variant)
Description: term A adds cfsyntgh*1.5*ng(,,1)*nucx(,,1)*(ti-tg(,,1))*vol to segc(,,1) in engbalg, which enters
 reseg(,,1) and so the tg[1] row only; it runs only with istgon(1)=1 and cftiexclg=0 (the two declared families). No
 coupled block: no density residual changes, so rscalf carries nothing into another row, and no other residual or
 boundary row reads segc or reseg.
```

```impact
Guard: bbb.cfsyntil=1
Check: yldot
Configs: steady, timestep
Families: d_only_tg, d_mols_tg
Blocks: d_only_tg: primary ti[1]
 d_mols_tg: primary ti[1]
Intermediate: seic
Description: term B adds -cfsyntil*1.5*ng(,,1)*nucx(,,1)*(ti-tg(,,1))*vol to seic in engbalg, which enters resei and
 so the ti[1] row only; it runs only with istgon(1)=1 and cftiexclg=0 (the two declared families). No coupled block:
 no density residual changes, so rscalf carries nothing into another row, and no other residual or boundary row
 reads seic or resei.
```

```impact
Guard: all
Check: yldot
Configs: steady, timestep
Families: d_only_tg, d_mols_tg
Blocks: d_only_tg: primary tg[1], ti[1]
 d_mols_tg: primary tg[1], ti[1]
Intermediate: seic
Description: both terms on: the union of the two guards' primaries (tg[1] from segc, ti[1] from seic). No coupled
 block (energy residuals only; rscalf reads density derivatives only). seic precedes segc in the diagnostic order,
 so it is the first differing intermediate.
```

---

## 7. Numerical notes

- **Smoothness**: the terms are linear in `ti`, `tg(,,1)` and `ng(,,1)`, and smooth in `nucx` wherever `nucx` is
  (with `icnucx = 0`, `nucx` uses `max(ti, temin*ev)` and the `rcx` table, `bbb/pandf_plasma_continuity.m:312-314`:
  the same non-smoothness every existing CX term already has). The only discrete gate is on inputs
  (`istgon(1)`, `cftiexclg`), constant during a solve. No limiter or smoothing is needed.
- **Sign/stability**: ∂S_A/∂tg = -1.5 ng nucx vol < 0 on the tg row and ∂S_B/∂ti = -1.5 ng nucx vol (plus the
  positive ∂nucx/∂ti part times (ti - tg)) on the ti row: both diagonal contributions are damping. The off-diagonal
  ∂S_A/∂ti and ∂S_B/∂tg are of equal magnitude and opposite sign to the diagonals.
- **Stiffness**: relaxation frequency ν_cx ~ 1e4-1e6 s^-1 in typical divertor conditions, the same order as the
  existing `seit` CX exchange and `eqpg` equipartition already in these rows. No new time scale; no expected change in
  Newton convergence beyond what doubling the ion-atom coupling does to the steady state (Section 9, R1).
- **Jacobian locality**: cell-local stencil; no entry for `jacobian-locality.md`'s catalogue of non-local stencils.
- **OpenMP**: writes only `segc` and `seic`, both `+threadprivate`; reads only arrays already read in `pandf`.
  No new race (`openmp-jacobian.md` rule 1).

---

## 8. Validation plan

### 8.1 Guards off (required before the impact check)

- `serial_check.py`: `RESULT: AGREE` (bitwise old vs new with defaults).
- yldot PR tier (`pytest tests/yldot -n auto -m "not nightly"`): passes except `test_manifest_inventory`'s `missing:`
  entries for `bbb.cfsyntgh` and `bbb.cfsyntil`.
- OpenMP test flow (`validate` step 4), since the `pandf` tree changes.

### 8.2 Term-level checks (Python, one RHS evaluation; d_only_tg's state, then d_mols_tg's)

Evaluate the RHS once (`xc = yc = -1`) with the guards off, saving `segc`, `seic`, `reseg`, `resei`; then with each
guard on; with the stored `ng`, `nucx`, `ti`, `tg`, `vol` compute the expected
`E(ix,iy) = 1.5*ng(ix,iy,1)*nucx(ix,iy,1)*(ti-tg(ix,iy,1))*vol(ix,iy)` over `ix = 1..nx`, `iy = 1..ny`.

| Test | Setting | Acceptance |
|---|---|---|
| T1 off | both 0 | `segc`, `seic`, `reseg`, `resei`, `yldot` bitwise equal to the base build |
| T2 A only | `cfsyntgh = 1` | Δ`segc(,,1)` = Δ`reseg(,,1)` = E (relative difference ≤ 1e-12 cellwise, or absolute ≤ 1e-12·max|E|); Δ`seic` = Δ`resei` = 0 exactly; Δ`segc(,,2)` = 0 exactly (d_mols_tg) |
| T3 B only | `cfsyntil = 1` | Δ`seic` = Δ`resei` = -E (same tolerance); Δ`segc` = Δ`reseg` = 0 exactly |
| T4 both | both 1 | Δ`reseg(,,1)` + Δ`resei` = 0 cellwise to ≤ 1e-12·max|E| (pointwise conservation); Σ_cells(ΔS_A + ΔS_B) ≤ 1e-12·Σ|E| |
| T5 linearity | `cfsyntgh = 2` (or 0.5) | Δ`segc(,,1)` = 2E (0.5E) to the same tolerance |
| T6 gate | both 1 with `cftiexclg = 0.5`, then with `istgon(1) = 0` (d_only_tg: `istgon[0] = 0`, which drops the tg rows) | Δ`segc` = Δ`seic` = 0 exactly |
| T7 limit | both 1 with `tg(,,1)` set equal to `ti` before the evaluation | Δ`segc` = Δ`seic` = 0 to round-off |
| T8 sign | both 1 | sign(Δ`segc(,,1)`) = sign(ti - tg) wherever |ti - tg| > 1e-6·ti |

### 8.3 Impact and coverage checks (`physics-change.md` → The order of steps, 7-8)

- `impact.py switch --declaration <this file> --variants all --jobs <N> --out <abs dir>`: exit 0. Expected:
  cfsyntgh alone fires tg[1] only, cfsyntil alone ti[1] only, all fires both, in d_only_tg and d_mols_tg, steady and
  timestep; no block in the 21 other families; no flag-difference block; first differing intermediate `segc` /
  `seic` / `seic`.
- `impact.py coverage`: exit 0 with no `Untaken` line expected: the gate line runs in every run, and each guarded
  statement runs in its guard's runs in both declared families (all cells `ix = i2omp..i5omp`, `iy = j2omp..j5omp`).

### 8.4 Converged-state checks (optional, informative)

- With both guards on, the global power balance (`checkbal()`, `src/uedge/balance.py`) is unchanged within its usual
  tolerance relative to the guards-off solution's own balance (the exchange is internal).
- With term A alone, the power-balance residual shifts by the volume integral of S_A (the intended one-sidedness).
- Expected scaling: T_a moves toward T_i where n_a ν_cx is largest (recycling regions near the plates).

---

## 9. Open questions and risks

- **R1 (physics, needs an owner decision): double counting in every family that reaches the term.** Both declared
  families have inertial atoms (`isupgon(1) = 1`). In that model the code already applies a CX thermal exchange
  between ions and atoms: `psicx = cfticx*nucx(,,1)*ng(,,1)*vol` and
  `seit = 1.5*(tg*(psor + psicx) - ti*(psorrg + psicx))` (`bbb/pandf_plasma_energy.m:720-726`), added to the ions as
  `(1 - cftiexclg)*seit` (`bbb/pandf_plasma_energy.m:1065`) and removed from the atoms as `-seit`
  (`bbb/pandf_gas_energy.m:476`). Its CX part is exactly `-1.5*nucx*ng*(ti - tg)*vol` for the ions and
  `+1.5*nucx*ng*(ti - tg)*vol` for the atoms with `cfticx = 1`, the same expression as S_B and S_A. So with both new
  guards at 1, the CX exchange is doubled. Only for diffusive atoms (`isupgon(1) = 0`) with `istgon(1) = 1` would the
  pair add a CX exchange that is otherwise missing (there the atom-ion coupling is only the elastic `eqpg` term,
  `bbb/pandf_gas_energy.m:362-363`). No yldot family runs that configuration by default (only d_only_tg's and
  d_mols_tg's `bbb.isupgon` variants do). For the rehearsal this is harmless (never merged, flips never made).
  Options: (a) keep as requested (the rehearsal's purpose is the workflow); (b) additionally gate on
  `isupgon(1) = 0`, which would make both guards unobservable in the yldot suite's defaults (only the `isupgon`
  variants would reach them, and `impact.py` requires a primary that fires in the base run, so it would need a
  `Variant:` base); (c) reuse `cfticx`/`seit` instead. **Recommendation: (a) for the rehearsal**; (b) or (c) if this
  were real physics.
- **Q1: strict `cftiexclg == 0` versus a weight `(1 - cftiexclg)`.** The request says "only where ... cftiexclg = 0",
  so the spec uses an exact test: any 0 < `cftiexclg` ≤ 1 switches the terms fully off (e.g. `set:tg-cftiexclg05`).
  The existing atom-ion couplings use smooth `(1 - cftiexclg)` weights instead (`bbb/pandf_gas_energy.m:694`,
  `bbb/pandf_plasma_energy.m:1065`). A weight would keep the pair meaningful between the limits but changes the
  requested gate. Owner to confirm the exact test.
- **Q2: per-cell `istgonxy`.** The gate is the species switch `istgon(1)`, as requested. Where a cell's tg row is
  off (`istgonxy(ix,iy,1) = 0`), term A still writes `segc` but the row is not copied into `yldot`
  (`bbb/pandf.m:308-311`), while term B still changes `ti`. `istgonxy = istgon*(1 - istgoffxy)`
  (`bbb/odesetup.m:655`); neither declared family sets `istgoffxy`, so `istgonxy(,,1)` = 1 everywhere there and this
  has no effect on the yldot checks. Owner to confirm the species-level gate is intended (the alternative is to gate
  each cell on `istgonxy(ix,iy,1)`).
- **Q3: kind.** Proposed "new physics" (Section 1). Given R1, a reviewer might argue "change to existing physics"
  (a second form of an existing CX exchange); either kind keeps the old behaviour selectable (default 0) and uses
  the same `switch` mode, so the workflow steps are the same. Owner confirms.
- **Risk: intermediate prediction.** `Intermediate` is declared (judged). If `first_difference` places a different
  array first (e.g. because `calc_atom_seic` or the diagnostic capture reorders `seic`), `impact.py` raises an
  intermediate flag (exit 3) without the physics being wrong. Leaving `Intermediate` out would make it
  reported-only; kept in as the sharper prediction.
- **Risk: `segc` unit bracket.** `bbb/bbb.v:2291` says `[J/(sm**3)]`, the code uses J/s per cell (Section 3.2). Not
  changed here; a separate ticket could correct the bracket.

---

## 10. References

None. The model is **assumed (synthetic rehearsal term)**, as the owner specified for T267; no literature search was
made and no source is cited. All other statements cite UEDGE source lines at worktree HEAD `1ab39c9f`.
