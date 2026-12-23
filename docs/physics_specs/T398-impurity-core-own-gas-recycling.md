# T398: the impurity's own gas in the core balance `isnicore = 3`, returned on the highest charge state (`isrecyccimp`)

This is item 1 of tracker T398 (epic T107, batch B5). It implements option **Q10 (c)**: the returned impurity nuclei go
on the highest charge state, following the SOLPS-ITER convention. The owner chose (c) on 2026-12-08 at about 09:20
PST, after spec review round 1. That choice replaces the option (a) chosen earlier the same day (first charge state;
T107 batching, Q10). The owner confirmed the kind on 2026-12-08 as a change to existing physics (section 1, Kind):
a default-off switch that keeps the old form selectable, with this spec first.

`uedge-physics` wrote this spec on 2026-12-08 in the worktree `T107-B5` (branch `feature/v9-T107-B5-every-family`,
v9-develop cdb149e3) and revised it the same day (round 2, section 11). It builds on batch B2 (PR #209, branch
`feature/v9-T107-B2-impurity-core-tg`, head 36806996), which has merged since. B2's Fortran is unchanged since
64af0c02; only its references moved after that. B2 gives every impurity charge state its own `isnicore = 3` row
(T110, T133) and adds the molecule term to the hydrogen balance (T331).

Every `file:line` is given at cdb149e3 **and** at B2's head, the text this spec changes. B2 is merged, so B2's numbers
are the ones that hold. B5 is never rebased: v9-develop is merged into it. Re-grep each line at B5's base before
coding. B2 changes only two of the Fortran-side files cited here, `bbb/pandf_boundary.m` and `bbb/bbb.v` (three lines
added before line 955). A single line number with no "at" names the same line at both commits. A number marked "at
B2" in those two files is B2's.

**Scope:** item 1 of T398 only. Items 2 and 3 are not physics additions (section 9, Q6, decided 2026-12-11):
- item 2, `bbb/odesolve.m:1095-1107`, the 1D core inversion that sums gas 1 only: **not fixed in B5**. It is T448 in
  the pruning epic, a sub-issue of T152 (owner, 2026-12-11, B5 plan Q2);
- item 3, the option-3 sums walk `ixp1` from `ixpt1(1)+1` instead of the `isixcore` cells (T241's rule): **in B5**,
  through B5's core-walk fix (T409 and the other core walks, B5 plan Q3 (a); B5's commit 5).

Section 3.3 says how this term follows item 3's change of the walk.

**Labels:**
- **[lit]** established in the literature;
- **[code]** read from the UEDGE source (file:line);
- **[probe]** measured by this spec's probe (section 8.1);
- **[derived]** derived here;
- **[assumed]** assumed and not checked.

## 1. Summary

**What.** A new scalar switch `bbb.isrecyccimp`, default 0. Setting it to 1 changes one row: the `isnicore = 3`
integral particle balance of the **highest charge state** of each multi-charge-state impurity. The conditions are:
- `isimpon` 5-7, the models that evolve and ionise the impurity gas;
- the impurity's ion slots run from `ifld_fcs` to `ifld_lcs`; the row is the last slot, `ifld_lcs`.

That row gains the neutral influx of the impurity's **own gas** across the core boundary, times the existing core
recycling coefficient of that gas, `recycc(igsp)`:

```
Σ_core [fniy − fniycbo](Z_max)  +  recycc(igsp_z) · Σ_core fngy(igsp_z)  =  curcore(Z_max)/qe   (isrecyccimp = 1)
Σ_core [fniy − fniycbo](Z_max)                                          =  curcore(Z_max)/qe   (today, and isrecyccimp = 0)
```

Here `igsp_z = nhgsp + jz` is the gas species of impurity `jz`. It is the same ion→gas map that the volumetric
ionisation source uses for `isimpon >= 5` (`bbb/pandf_plasma_continuity.m:429,438-460`, unchanged by B2). The lower
charge states keep their balance `Σ fniy(Z) = curcore(Z)/qe` unchanged.

**Why.** The core boundary of the grid is the inner face of a closed volume with no volumetric impurity sink.
- A neutral impurity atom that crosses it inward (fngy < 0 at iy = 0) is ionised inside. In steady state it must leave
  again as an ion.
- Today the impurity rows of option 3 have no neutral term (`bbb/bbb.v:488-491` at B2: "impurities: no neutral
  term").
- So every impurity atom that enters the core through the gas core condition is lost (fixed `ngcore`, `albedoc < 1`,
  or extrapolation). The core is a sink of impurity nuclei that no input sets.
- The hydrogen rows already close this loop with `recycc(1)`, and with `2·recycc(2)` for molecules since T331. This
  term closes it for the impurity gas.

The charge state that carries the returned nuclei is the owner's choice (c), the highest. This follows the SOLPS-ITER
convention that "neutrals crossing the core boundary are returned as fully ionized particles" (Wang et al. 2024,
Section III; section 2.3). UEDGE's own volumetric source puts ionised gas into the **first** state; section 2.3 says
why the boundary condition follows SOLPS-ITER instead.

**Kind of change** (`physics-change.md` → Kinds): **change to existing physics**, confirmed by the owner on
2026-12-08 (record, Findings and decisions; T107 autonomy-log #130). The spec had proposed new physics.
- It extends an existing model, the `isnicore = 3` core balance of an impurity, with the own-gas term the hydrogen
  rows already carry. The old form (no term) stays the default and stays selectable with `isrecyccimp = 0`.
- It is not a bug fix. The absent term is documented behaviour (`bbb/bbb.v:488-491` at B2, "impurities: no neutral
  term"), and a user may want the core to stay an impurity sink.
- Either kind is declared and checked the same way (`switch` mode, then one flip per switch), so the declaration in
  section 6 does not depend on it.

**Index row** (`physics-models.md`). This spec **adds** a row to Models. The boundary-condition selectors themselves
are indexed in `boundary-conditions.md`, whose `isnicore` row also changes (section 8.6):

```
| Impurity core recycling into the highest charge state (`isnicore = 3`) | `isrecyccimp` `bbb/bbb.v:<line>` (guard, on at 1); `recycc` `bbb/bbb.v:<line>` | off | `iwall_boundary` `bbb/pandf_boundary.m:1237` | `docs/physics_specs/T398-impurity-core-own-gas-recycling.md` |
```

## 2. Physics model

### 2.1 The core boundary condition `isnicore = 3` today [code]

`iwall_boundary` (`bbb/pandf_boundary.m:1237`) writes the iy = 0 rows.
- With `isnicore(ifld) = 3`, the density row on the core cells (`isixcore(ix) = 1`) says that ni is constant
  poloidally: `ni(ix,0) = ni(ixp1(ix,0),0)`. That holds on every core cell but one.
- On the last core cell, `ix_fl_bc`, the row is replaced by the integral particle balance over the core face
  (`bbb/pandf_boundary.m:1291-1298` at cdb149e3, `1292-1299` at B2).
- That sum walks `ixp1` from `ixc1` to `ix_fl_bc` (`1286-1290` at cdb149e3, `1287-1291` at B2).

**Hydrogen** (B2: `bbb/pandf_boundary.m:1424-1453`; cdb149e3: `1420-1438`):

```
-nurlxn·(qe·Σ(fniy−fniycbo) + qe·recycc(1)·Σfngy(,0,1) + qe·2·recycc(2)·Σfngy(,0,2)[ishymol=1] − curcore(ifld))
   /(qe·vpnorm·n0(ifld))
```

A second hydrogenic ion (ifld > 1) gets no neutral term.

**Impurities:** `-nurlxn·(qe·Σ(fniy−fniycbo)(iimp) − curcore(iimp))/(qe·vpnorm·n0(iimp))`, with no neutral term.
- At B2 the row is at `bbb/pandf_boundary.m:1622-1636`, in the impurity loop `do ifld = 1, nzspt` at `1598`, with
  `iimp = nhsp + ifld`.
- At cdb149e3 it is at `1607-1620`, in the loop at `1583`. There the row was written into the stale `iv1`
  (AIUE-261), which B2's T110 fixes.
- Since B2 the first `nisp` loop skips the impurity slots (`bbb/pandf_boundary.m:1309` at B2), so this loop is the
  only writer of these rows (T133).

**Units** [code]:
- `fniy`, `fniycbo` and `fngy` are particle currents through the face, `[1/s]` (`bbb/bbb.v:1961,1988,1997` at B2).
- `curcore` is in `[A]`. For impurities, `curcore/qe` is the particle current (`bbb/bbb.v:520` at B2).

### 2.2 The closed-core particle balance [lit, derived]

Take the region inside the grid's core boundary as one control volume V_c with no volumetric sink of particles. This
is the confined plasma inside the innermost flux surface of the grid, typically at ψ_N ≈ 0.85-0.95. For each nuclear
species s in steady state, the net current of nuclei out through the core face equals the source inside it:

```
Γ_ion,s(out) + Γ_neutral,s(out) = S_s,core                                       (2.1)
```

- Γ(out) is the outward (+y) current through the core face, summed over the core cells.
- S_s,core is the injected source (beam, pellet), which UEDGE parametrises as `curcore/qe`.

A neutral that crosses inward (Γ_neutral(out) = Σfngy < 0) is ionised inside V_c and must leave as an ion. (Neutral
penetration lengths at core-boundary temperatures of tens to hundreds of eV are short compared with the confined
region.) Let a fraction R_c of that influx return as ions:
- R_c = 1 is a closed, unpumped core.
- R_c < 1 treats the rest as a sink, for example to mimic transport losses that the 2D model does not have.

Then (2.1) becomes the form UEDGE uses for hydrogen:

```
Σ_core fniy(s) = curcore(s)/qe − R_c,s · Σ_core fngy(s)                          (2.2)
```

This is the closed-core balance that edge codes use when they couple a neutral model at the core boundary [lit]:
- The TCV-X21 SOLPS-ITER setup models "a multi-component plasma, including carbon impurities", and there "Neutrals
  crossing the core boundary are returned as fully ionized particles" (Wang et al. 2024, Section III; ref. 2).
- The SOLPS-ITER helium cases of ASDEX Upgrade set "The He2+ particle flux … equal and opposite to the neutral He flux
  reaching the core boundary" (Alberti et al. 2025, Appendix A, item 3; ref. 3).

(2.2) has been UEDGE's own rule for hydrogen since its option 3 [code]. Rognlien et al. 1992 describe the code; the
option itself is documented only in `bbb.v`.

For an impurity the atom carries one nucleus, so there is no factor [code]. UEDGE's impurity gas is atomic:
`mg(igsp) = mi(ifld_lcs)` (`bbb/odesetup.m:955-956`).

### 2.3 Which charge state carries the returned particles [lit for the convention, its carbon reading assumed; owner's choice (c)]

UEDGE's option 3 is a separate balance per charge state: each slot `iimp` has its own integral row and its own
`curcore(iimp)`. The returned impurity nuclei have to be put into one or more of these rows. Equation (2.1) fixes only
their sum over the charge states. Summed over the states of impurity jz, every choice gives the same nuclei balance
[derived]:

```
Σ_Z Σ_core fniy(Z) + recycc(igsp_z) · Σ_core fngy(igsp_z) = Σ_Z curcore(Z)/qe     (2.3)
```

What differs between the choices is the charge-state distribution of the ion outflux. The options were (batching
Q10): (a) the first charge state, (b) every state, (c) the highest. The owner chose **(c)** on 2026-12-08, after review
round 1. The basis:

- **The SOLPS-ITER convention [lit].**
  - Wang et al. (Nucl. Fusion 64 (2024) 056040, Section III; read in arXiv:2310.17390) say: "The simulations in this
    work consider a multi-component plasma, including carbon impurities", and "Neutrals crossing the core boundary
    are returned as fully ionized particles."
  - Nothing in the text limits the second sentence to the main species. Read literally for the carbon of that setup,
    it means C6+.
  - The paper gives no code switch. It refers to its Ref. [24] (Wensing 2021, ref. 4, not read here) for the setup
    details. The carbon reading is therefore the plain reading of the text, not checked against the SOLPS-ITER input.
- **A second SOLPS-ITER case that writes the rule out [lit].**
  - Alberti et al. (arXiv:2506.03883, 2025, Appendix A "SOLPS-ITER simulation setup", item 3 "Core"; read in the arXiv
    HTML) set, for helium plasmas: "The He2+ particle flux is assumed equal and opposite to the neutral He flux
    reaching the core boundary", "while zero flux is imposed for He+".
  - This is (c) for a two-state species: the whole returned influx leaves as the highest state, and the lower state
    has no core flux. Helium is the main species there, but its treatment is the one (c) gives each UEDGE impurity.
- **The physical picture [assumed].**
  - The boundary condition stands for the whole core, which is not modelled, not for the local ionisation step.
  - A returned atom is ionised inside the core boundary. Its ions are transported through the confined region, which
    is hotter than the boundary, before they leave again.
  - The charge-state mix of what leaves is therefore set by the core's ionisation balance. For a light impurity in a
    hot core, that balance is dominated by the highest states. (c) is that limit.
- **UEDGE's volumetric source feeds the first state, and why the boundary does not [code; owner's choice].**
  - Inside the grid, `psor(ix,iy,ifld_fcs) = -psorg(ix,iy,jg)` (`bbb/pandf_plasma_continuity.m:460`) puts each ionised
    impurity atom into Z = 1, in a cell whose plasma is resolved. The higher states are then reached through the
    resolved atomic physics.
  - At the core boundary that step and everything after it happen in a region the grid does not resolve. The boundary
    condition replaces it with SOLPS-ITER's closure.
  - The two do not contradict each other: they model different volumes. The owner chose to follow SOLPS-ITER for
    comparability with that code.
- **Its limit [assumed].** (The convention is from the literature; its reading for carbon is literal and unconfirmed, since Wensing 2021 was not read.)
  - Where the core-boundary temperature is low (tens of eV), the ions that leave the core are not fully stripped. The
    same holds for an impurity whose closed-shell states survive to high temperature (for neon, the He-like Ne8+).
  - There, (c) makes the top state's outflux too large and the lower states' too small, by the returned amount.
  - The edge's recombination then redistributes the states within a few cells of the boundary. This biases the
    charge-state mix, and so the line radiation, near the core boundary.
  - Options (a) and (b) are not implemented. A later selector value could add (a) (section 9, Q2).
  - "Highest state" is the highest *tracked* state. With `nzsp < Z` it is not fully ionised, and SOLPS-ITER's "fully
    ionized" reading no longer applies; the term still closes the nuclei balance.
  - **Numerical risk.** Where the core-boundary Te is low, the highest state's density is small, and making it carry
    the whole returned flux can raise a density bump at the boundary or stall Newton when the switch is turned on.
    A flip needs a converged check first (Q4).

### 2.4 Regime of validity

- **Time scale.** Steady state, or slow variation compared with the core particle confinement time. The balance has no
  core inventory term, as for hydrogen.
- **Ionisation inside.** Core-boundary temperatures must be high enough that an impurity atom crossing the core face is
  ionised inside the core region, which is not modelled. The charge state of the return is (c), with the limit given
  in 2.3.
- **A net gas current.** The term means something only where the impurity gas has a net current through the core face
  at the solution:
  - `isngcore(igsp) = 1` (fixed `ngcore`);
  - `isngcore = 0` with `albedoc(igsp) < 1`;
  - `isngcore = 3` (limited extrapolation).

  With `isngcore = 0` and `albedoc = 1` the gas core row drives Σfngy to zero. With `isngcore = 4` (zero gradient) the
  diffusive current through the face is small. In both cases the term vanishes, or nearly so, at convergence. Away
  from convergence it is not zero, as in the yldot suite's perturbed states (section 8.1).
- **Inventory.** With `recycc(igsp) = 1` the core is no longer an impurity sink. A case then needs another impurity
  sink (plate or wall recycling < 1, a pumping albedo) for its steady state to exist. A hydrogen case with
  `recycc(1) = 1` needs the same (section 9, R1).
- **Impurity model.** `isimpon` 5-7. For `isimpon` 3 and 4 (disabled models, `bbb/bbb.v:3901-3910`):
  - `nfsp = nhsp` (`bbb/pandf.m:50`), so the impurity fluxes that the row reads are never computed;
  - no volumetric gas-ion coupling exists either (`bbb/pandf_plasma_continuity.m:429`).

  The term is gated off there (3.1).

## 3. UEDGE formulation

### 3.1 The row

The row is in the impurity loop of `iwall_boundary`, branch `isnicore(iimp) .eq. 3`, cell `ix .eq. ix_fl_bc`:
- at B2: `bbb/pandf_boundary.m:1626-1636`;
- at cdb149e3: `1610-1620`;
- with `iv = idxn(ix_fl_bc,0,iimp)`.

```
igz  = gas species of the impurity whose HIGHEST charge state is iimp, or 0                   (3.1)
       igz = nhgsp + jz  when  isrecyccimp = 1,  isimpon >= 5,  iimp = ifld_lcs(jz),
                               nhgsp + jz <= ngsp,  isngon(nhgsp+jz) = 1
       ifld_lcs(jz) = nhsp + Σ_{k<=jz} nzsp(k)   (bbb/pandf_plasma_continuity.m:438-442; bbb/odesetup.m:943-948)

fngztotc = Σ_{ii in the walk ixc1 → ix_fl_bc} fngy(ii,0,igz)                                 (3.2)

igz > 0:  yldot(iv) = -nurlxn*( qe*fniytotc + qe*recycc(igz)*fngztotc - curcore(iimp) )
                                                              / (qe*vpnorm*n0(iimp))          (3.3)
igz = 0:  yldot(iv) = -nurlxn*( qe*fniytotc - curcore(iimp) ) / (qe*vpnorm*n0(iimp))          (unchanged)
```

`fniytotc` is the existing sum `Σ (fniy(ii,0,iimp) − fniycbo(ii,iimp))` over the same walk. Both sums run over the
walk `ixc1 → ix_fl_bc` along `ixp1` until B5's core-walk fix (item 3, B5's commit 5), and over the `isixcore` cells
after it. In imp7, large_dd2c and d_c these are the same cells in the same order (8.1).

In every family of the suite the impurity is carbon-like, with six states in slots 3-8 (`nzsp(1) = 6`). So
`ifld_lcs(1) = 8`, and the row is `ni[8]` (C6+) [code, probe]. That includes imp7, whose `isimpon = 7` adds a
fixed-fraction neon radiator (`afracs`, `mist_ne.synthetic`) but evolves the carbon chain: `ziin[2:8] = 1..6`,
`znuclin = 6`, `minu = 12` (`tests/yldot/families/imp7/input.py:108-117`).

- **Sign** [derived]:
  - fngy > 0 is outward: +y, `[1/s]`, through the north face of the iy = 0 cell.
  - An inward gas current (fngztotc < 0) raises the ion outflux that the row demands:
    `Σfniy = curcore/qe − recycc·fngztotc`. This is the same as for hydrogen (B2: `bbb/pandf_boundary.m:1450-1453`).
  - (3.3) has the hydrogen row's sign and normalisation, term for term.
- **Dimensions** [derived]:
  - Inside the parentheses every term is a current in A: `qe·fniytotc` [C·s⁻¹], `qe·recycc·fngztotc` [C·s⁻¹]
    (`recycc` is dimensionless), and `curcore` [A].
  - The normalisation `qe·vpnorm·n0` [A·m⁻²] and `nurlxn` are the existing row's, unchanged.
  - The integral row is not divided by the core area, unlike the local option-0 rows. That is the existing form for
    hydrogen and impurities alike, and this spec keeps it.
- **Grid location**:
  - `fngy(ii,0,igz)` is the y-face current on the north face of cell (ii, 0), the same face as `fniy(ii,0,iimp)`.
  - The row is the cell-centred density row of (ix_fl_bc, 0).
  - No new array.
- **Which residual**: only the ion-density boundary row `ni[ifld_lcs]` at (ix_fl_bc, 0), and only for the highest
  charge state of each impurity. That row is algebraic (`iseqalg = 1`, `idalg`, `bbb/pandf_boundary.m:90-129`).
- **Units in the code**: none to convert. All quantities are stored in SI: particles/s, A, m/s, m⁻³.

### 3.2 What stays as it is, and why

- The lower charge states' option-3 rows (owner's choice (c)).
- The hydrogen rows (B2's form).
- The 1D core inversion in `bbb/odesolve.m:1095-1107`, which is hydrogen only (`gamp(0)` from `curcore(1)`). T398
  item 2 is not fixed in B5: it is T448 in the pruning epic (owner, 2026-12-11).
- Options 0, 1, 2, 4 and 5.
- **The gas rows.** The impurity gas core condition (`isngcore(igsp)`, B2: `bbb/pandf_boundary.m:1873-1900`) is not
  changed. The gas balance already loses the inward current at the core face; the term adds the matching ion source,
  which is what closes (2.3).
- **`recycc`** keeps its default `6*1.` and its meaning. `isrecyccimp` extends its use to the impurity gases.

### 3.3 Implementation notes for `iwall_boundary`

This is guidance for the implementer; the text is theirs. The block shows the term on the existing walk, as it is
written at B5's commit 1 (T398 item 1 alone). B5's commit 5 then changes the walk for both sums ("Same walk as
`fniytotc`", below).

```
c ... inside: elseif (isnicore(iimp) .eq. 3) then ... if (ix.eq.ix_fl_bc) then
c ... Own gas of the impurity whose highest charge state is iimp (T398)
                        igz = 0
                        if (isrecyccimp == 1 .and. isimpon >= 5) then
                          ifld_lcs = nhsp
                          do jzc = 1, ngspmx-1
                            if (nzsp(jzc) == 0) break
                            ifld_lcs = ifld_lcs + nzsp(jzc)
                            if (ifld_lcs == iimp .and. nhgsp+jzc <= ngsp) then
                              if (isngon(nhgsp+jzc) == 1) igz = nhgsp + jzc
                            endif
                          enddo
                        endif
                        ii=ixc1
                        fniytotc=fniy(ii,0,iimp)-fniycbo(ii,iimp)
                        fngztotc = 0.
                        if (igz > 0) fngztotc = fngy(ii,0,igz)
                        do
                          ii=ixp1(ii,0)
                          fniytotc=fniytotc+fniy(ii,0,iimp)-fniycbo(ii,iimp)
                          if (igz > 0) fngztotc = fngztotc + fngy(ii,0,igz)
                          if (ii==ix_fl_bc) break
                        enddo
                        if (igz > 0) then
                          yldot(iv)= -nurlxn*(qe*fniytotc +
     .                                 qe*recycc(igz)*fngztotc -
     .                               curcore(iimp))/(qe*vpnorm*n0(iimp))
                        else
                          yldot(iv)= -nurlxn*(qe*fniytotc-                 [the existing statement,
     .                               curcore(iimp))/(qe*vpnorm*n0(iimp))   text unchanged]
                        endif
```

- **Bit for bit off.** With `isrecyccimp = 0`, `igz = 0`. `fniytotc` is accumulated by the same statements in the same
  order, and the row is written by the existing statement. With the switch on, the lower states of the impurity
  (`iimp ≠ ifld_lcs`) also get `igz = 0` and take this path. Do not write the off case as `+ 0.*…`: a separate branch
  keeps the arithmetic identical, FMA contraction included.
- **Bounds.** Read `isngon(nhgsp+jzc)` only inside the `nhgsp+jzc <= ngsp` test. Fortran does not short-circuit
  `.and.`, and `-fcheck=bounds` would trap `nhgsp+jzc > ngspmx`.
- **The `isimpon >= 5` gate** (review S1-m2). The enclosing loop runs for `isimpon` 3-7. For 3 and 4 the impurity
  fluxes are not computed (`nfsp = nhsp`, `bbb/pandf.m:50`), so the term is not formed there.
- **Locals.** New locals of `iwall_boundary` (`bbb/pandf_boundary.m:1268-1277` at B2): `integer jzc, ifld_lcs, igz`
  and `real fngztotc`. No `.v` variable and no existing local of the routine has these names. Do not reuse `jz` or
  `igsp`, which the gas loop further down uses.
- **No shared state.** No module array is written, so nothing needs `+threadprivate` (`openmp-jacobian.md`).
  `isrecyccimp` and `recycc` are only read.
- **Same walk as `fniytotc`.** The gas sum is accumulated inside the existing walk loop, so the cell set that T398
  item 3 gives the walk (the `isixcore` cells, T241's rule) applies to both sums of the row at once. Item 3 is B5's
  commit 5, which turns every core walk into `do ii = 0, nx+1` with `if (isixcore(ii) /= 1) cycle` first and the sums
  set to 0 before the loop. This term takes one edit there, with the rest of the walk:
  - its first-cell start `if (igz > 0) fngztotc = fngy(ii,0,igz)` goes, leaving `fngztotc = 0.`;
  - the walk's `ii=ixc1`, `fniytotc`'s first-term assignment (now `fniytotc = 0.`), the `ii=ixp1(ii,0)` advance and
    the `if (ii==ix_fl_bc) break` stop go.

  The accumulating statements keep their text. In imp7, large_dd2c and d_c the old walk and the `isixcore` cells are
  the same cells in the same order (8.1), and a sum from 0 equals one from its first term bit for bit. So the result
  of the `switch` run at commit 1 holds after commit 5.
- **Coverage.** With the switch on, every new statement executes in imp7, large_dd2c and d_c on their defaults:
  - each has one impurity and `nzsp(2) = 0`, so the `break` runs;
  - `igz > 0` on slot 8;
  - the `else` branch runs for slots 3-7 in imp7 and large_dd2c, and in every family's guards-off pass.

  No `Untaken` line is expected in a run that sets the guard (criterion 8.2(3), the local run). In CI the statements
  are covered differently (owner, 2026-12-11, B5 plan Q1 (a)). B5's PR names one `Coverage:` source, B5's plan
  (`Coverage: description`). CI's judged runs are the stored entries, so T398's statements are covered only through
  d_c's stored `bbb.isrecyccimp` variant, and only after B5's regenerated manifests land. imp7 and large_dd2c run in
  the owner shard with their defaults only. Until the manifests land, CI coverage is red on these lines (accepted).
- **Exit on found.** Do not `break` when the highest state is found. The `nzsp(jzc) == 0` exit would then run in no
  judged run (every family has one impurity), and `impact.py coverage` would report an untaken statement.

## 4. Inputs and data

- **New input**: `bbb.isrecyccimp`, integer scalar, default `0`, which leaves every existing run unchanged bit for bit.
  `1` turns the term on. The physical default would be `1`, the closed-core value, but the default stays `0` in this
  ticket. A flip is a later PR (section 5; section 9, Q4).
- **Existing input reused**: `bbb.recycc(ngspmx)` (`bbb/bbb.v:954` at B2, group `Rccoef`), dimensionless, default
  `6*1.`. Its description changes to name the impurity gases (section 8.6).
- **Read, not changed**: `isnicore`, `curcore`, `isimpon`, `nzsp`, `nhsp`, `nhgsp`, `ngsp`, `isngon`, `fngy`, `fniy`,
  `fniycbo`, `ixp1`, `n0`, `vpnorm`, `nurlxn`, `qe`.
- No rate tables, constants or other data.

## 5. Guards

| Guard | `.v` group | Units | Description (`#`) | On at | Default |
|---|---|---|---|---|---|
| `bbb.isrecyccimp` (new) | `Rccoef` (`bbb/bbb.v`, after `recycc`, `954` at B2) | `[ ]` | `=1: in the isnicore=3 core balance, the highest charge state of impurity jz adds recycc(nhgsp+jz) times the influx of its own gas (gas nhgsp+jz, if ngsp >= nhgsp+jz, isngon(nhgsp+jz)=1 and isimpon>=5), T398; =0: no impurity neutral term` | 1 | 0 (off) |

Proposed `.v` line (the implementer's text): `isrecyccimp integer [ ] /0/ +input #=1: impurity own-gas core recycling
into the highest charge state (isnicore=3, isimpon>=5; recycc(nhgsp+jz), T398)`.

**The name.** The guard model asks for `is<x>on` for an on/off switch (`physics-change.md:30`). The owner accepted
`isrecyccimp`, next to `recycc` in `Rccoef`, as an exception on 2026-12-08 (review S1-m3; section 9, Q2).

**One guard [derived].** The term is one separable piece. The map (3.1), the sum (3.2) and the row (3.3) are one model
and cannot be right separately. `recycc(igz)` is its coefficient, an existing input, not a second switch.

**Why a switch and not a new value of `isnicore`** (the caller asked for a recommendation):

1. `impact.py` takes only a scalar guard ("a guard is a scalar (parse refuses an array)", its docstring). `isnicore` is
   an array (`nispmx`), so a value 6 could not be the declaration's guard.
2. A new `isnicore` value would mean "option 3 plus a term" on one slot only (the highest state), while the other
   states of the same impurity keep 3. That spreads one model over two values of a per-slot selector, which is easy to
   set inconsistently.
3. The switch is a new key in every manifest (generic rule, integer 0 → 1, no `overrides.toml` entry needed). A new
   selector value would need an `overrides.toml` change (`Test criteria: changed`) in the families that list
   `isnicore` values. It would also get no entry in imp7 (whose `isnicore` variant is INVALID) or in large_dd2c (whose
   variant sets 4).

**Flips.** None in this ticket. A flip of the default to 1 is its own PR, after the owner decides (Q4). It needs a
full regeneration of the families declared below and `regen-check --guard bbb.isrecyccimp` (`physics-change.md` → The
order of steps, step 11).

## 6. Expected impact

**Where the code runs.** Sources: each family's `input.py` and every manifest's entries for `isnicore`, `isimpon`,
`nzsp`, `ngsp`, `isngon`, `isngcore`, `albedoc`, `recycc`, `curcore`, `isbcwdt` and `isjaccorall`, and the `set:`
entries. The manifests are B2's references at 36806996; the families' `input.py` is the same at cdb149e3. The term
needs all of the following:
- `isimpon` 5-7 with `nzspt > 0`;
- the impurity's gas (`ngsp >= nhgsp + jz`, `isngon = 1`);
- `isnicore = 3` on the impurity's **highest** charge state.

| Family | Impurity chain / gas | `isnicore` of the highest state (slot 8) | Runs the term |
|---|---|---|---|
| imp7 (owner, sketch) | C1+..C6+ in slots 3-8 (`isimpon = 7`: plus a fixed-fraction Ne radiator, no Ne ions); gas 2 (`nhgsp = 1`, `ngsp = 2`), `isngcore(2) = 1`, `ngcore(2) = 3e12` | 3 (`input.py:115`) | defaults and every judged variant, except `bbb.isngon` (EQSET, `isngon(2) = 0`: gated off). Its `bbb.isnicore` variant is INVALID |
| large_dd2c (owner, sketch) | C1+..C6+ in slots 3-8 (`isimpon = 6`); gas 3 (`ishymol = 1`, `nhgsp = 2`, `ngsp = 3`), `isngcore(3) = 0`, `albedoc(3) = 1` | 3 (`input.py:127`) | defaults and every judged variant, except `bbb.isnicore` (slot 8 set to 4) and `bbb.isngon` (EQSET, gated off) |
| d_c (full) | C1+..C6+ in slots 3-8 (`isimpon = 6`); gas 2 (`ngsp = 2`), `isngcore(2) = 0`, `albedoc(2) = 1`; slots 3-7 have `isnicore = 0` | **3** (`input.py:130`, `bbb.isnicore[7] = 3`) | defaults (steady, timestep) and every judged variant, except those that move slot 8 off 3 or turn the gas off (list below) |
| sf105/sf15/sf15a/sf165/sf45/sf75/sf75i_imp6 (owner, sketch) | C, gas 2 | 1 (`isnicore[2:8] = 1`); the stored `bbb.isnicore` variant sets slots 3-8 to 0, never 3 | no |
| dnull_imp2 (owner) | `isimpon = 2`, `nzsp = 0`, `ngsp = 1`; its `bbb.isimpon=6` variant keeps `nzspt = 0` | n/a | no |
| the other 12 small families, dnbot_d | `nzsp = 0`; their `bbb.isimpon=6` variants keep `nzspt = 0` | n/a | no |

**d_c's judged runs** (classes from B2's manifest):
- **The term runs** in the defaults and in every variant that keeps `isnicore(8) = 3` and `isngon(2) = 1`. Among the
  entries that touch the core:
  - `bbb.isnicore=3` (all slots 3);
  - `bbb.curcore`, `bbb.albedoc`, `bbb.recycc` (the term × 1.1), `bbb.ngcore`;
  - `bbb.isngcore=1/3/4`;
  - `bbb.isbcwdt` (timestep);
  - `set:core-nicore0-curcore` (slot 8 stays 3);
  - `set:core-nicore3-recycc` (`recycc(2)` stays 1);
  - `set:core-gas-ngcore1`, `-ngcore1-ngcore`, `-ngcore3`, `-ngcore4`;
  - `set:core-ngcore1`, `-ngcore1-ngcore`;
  - `set:isimpon7-afracs` (`isimpon = 7` ≥ 5).
- **The term does not run** in:
  - `bbb.isnicore=0/1/2/5` (the whole array, so slot 8 is 0, 1, 2 or 5);
  - the sets `set:core-imp-nicore0/1/2/2-range/4/5`, which set slot 8 (`at = [7]`) to 0, 1, 2, 2, 4 and 5
    (`tests/yldot/combinations.toml:628-666`, the same lines at B2);
  - `bbb.isngon` (EQSET).

  These are variants, not the base, so the primary does not fire there and nothing is missed. `bbb.isimpon=7` is
  MARGINAL (not judged); `bbb.isngcore=2` and `set:core-gas-ngcore2` are INVALID.
- **Slot 1.** The combination sets that touch slot 1 (`set:core-nicore0-curcore`, `set:core-nicore3-recycc`) change
  the hydrogen row only. This term does not enter it.

`com.nzsp`, `com.ngsp` and `bbb.ishymol` are EXCLUDED (family level) in every manifest. So the other 20 families are
negative controls.

**Which blocks move.** Only the row `ni[8]` at (ix_fl_bc, 0): the highest impurity charge state is slot 8 in all three
families. ix_fl_bc is 50 in imp7, 43 in large_dd2c and 12 in d_c [probe]. Nothing else moves:

- **`rscalf`** reads no iy = 0 row. Its loops run over `j2omp..j5omp` with `j2 = 1` (`bbb/pandf.m:82,234`;
  `bbb/oderhs.m:575-576`), and the up row it rescales reads `ni` only at iy ≥ 1.
- **The timestep evaluations.**
  - The row is algebraic (`bbb/pandf_boundary.m:90-129`). With `isbcwdt = 0`, `add_timestep` skips it
    (`bbb/pandf.m:437`, `iseqalg(iv)*(1-isbcwdt) .ne. 0`).
  - The judged `bbb.isbcwdt=1` timestep variant is SENSITIVE in imp7, large_dd2c and d_c. There `add_timestep`
    processes the row: `yldot = (1 − fdtnixy)·yldot − (yl − ylodt)/dtuse` (`bbb/pandf.m:438-445`). With
    `fdtnixy = 0` the term passes unscaled into the unflagged evaluation and is present in the flagged one, so it
    cancels in yldot_J − yldot (review S1-m1).
  - What remains is the round-off of the row's sum. With the term added, the row's magnitude changes, and with it its
    ulp:
    - imp7: |row| from 2.0e6 to 3.3e5, ulp 2.3e-10 → 5.8e-11;
    - d_c: about 1.5e-11;
    - large_dd2c: about 2.8e-14.

    The flag difference uses the default's per-entry tolerance (`tests/yldot/harness/store.py:865-876`). For the
    `ni[8]` row that is 6.9e-2 (imp7), 3.9e-3 (d_c) and 7.0e-7 (large_dd2c) [probe]. The margin is seven or more
    orders of magnitude, so no flag difference is expected.
- **No other writer.** No module array is written (locals only). The only later writers of iy = 0 ni rows are the
  corner relaxation (cells 0 and nx+1) and `dnull_patch`'s cut rows (geometry `dnbot` only). Neither touches
  ix_fl_bc in these families.
- **No intermediate.** The first differing intermediate on the defaults is none. The diagnostics hold `res*` and the
  fluxes, which the term does not write.

**The equation-off variant `bbb.fdtnixy`** (timestep). `impact.py` derives its `ni[8]` flag-difference expectation
itself (T359). With `fdtnixy(8) = 1` the `isbcwdt = 0` path still skips the algebraic row, so none is expected to
fire there. Nothing to declare by hand.

```impact
Guard: bbb.isrecyccimp=1
Check: yldot
Configs: steady, timestep
Families: imp7, large_dd2c, d_c
Blocks: imp7: primary ni[8]
 large_dd2c: primary ni[8]
 d_c: primary ni[8]
Cells: imp7: ni[8] (50,0)
 large_dd2c: ni[8] (43,0)
 d_c: ni[8] (12,0)
Intermediate: none
Description: isrecyccimp = 1 (with isimpon >= 5) adds recycc(nhgsp+jz)*sum fngy(,0,nhgsp+jz) over the core walk to
 the isnicore = 3 integral row of the highest charge state of impurity jz only (iwall_boundary, impurity loop, the
 ix = ix_fl_bc row, bbb/pandf_boundary.m:1626-1636 at B2): slot 8 (C6+), ni[8], at (ix_fl_bc,0) in each family; the
 three families' defaults all have isnicore(8) = 3. No coupled block: the row is algebraic (idalg,
 bbb/pandf_boundary.m:90-129); rscalf does not rescale iy = 0 rows (j2 = 1, bbb/pandf.m:82) and reads no ni at
 iy = 0; add_timestep skips the row with isbcwdt = 0 (bbb/pandf.m:437), and with isbcwdt = 1 (fdtnixy = 0) leaves the
 term unscaled, so it is the same in both evaluations (no flag difference beyond round-off); and it writes no module
 array (no intermediate).
```

**Stand-in `parse` (spec stage).** The guard does not exist yet. A copy with `bbb.isrecyccimp=1` replaced by the
existing tagged scalar `bbb.cfrecom=1` was parsed (`physics-change.md` → Check it). The result is in section 6.1.

### 6.1 Stand-in parse result

The parse ran on 2026-12-08 (round 2) from the B2 worktree (`T107-B2` at 36806996, venv `T107-B2-serial`).
- That worktree's installed references were B2's: d_c, large_dd2c, d_mols, d_mols_tg and d_only_tg, regenerated as
  yldot-data-v52..v55. B2 has merged since. B5 runs against v9-develop's references at its base, which include B2's
  and the later batches' (B5 merges v9-develop in and is never rebased).
- On 2026-12-08 the B5 worktree had no references installed (`fetch_data.py` had not run there), so `parse` refused
  there with "the reference files are not all present". `parse` is re-run in B5 on its base's references.

The copies are in the session scratchpad:

```
$ python tests/yldot/tools/impact.py parse <scratchpad>/T398-standin.md      # Guard: bbb.cfrecom=1
<scratchpad>/T398-standin.md:470: Guard bbb.cfrecom=1; Check yldot; Configs steady, timestep; Families imp7, large_dd2c, d_c
1 block(s) valid
exit 0
$ python tests/yldot/tools/impact.py parse <scratchpad>/T398-real.md         # this file, unchanged
invalid declaration:
  <scratchpad>/T398-real.md:470: Guard bbb.isrecyccimp: no such variable in any .v file
exit 1
```

The only refusal is the guard, which does not exist yet. The blocks sha256 at this text is
`652f5cc62937433d0b67da599a312ceb63534aecd76904e9f8100221fdbcf7d6` (round 1:
`823ce446…58ac6`, for the `ni[3]` declaration). It is informational: the freeze is the record entry after review (`physics-change.md` → The freeze), and `parse` is re-run
in B5 once the `.v` line exists.

**Expected manifest entries at B5's regeneration.** The switch lands off. B5 regenerates every family with a full
sweep, with no `--only` run (B5 plan, Regeneration), so the new key's entries come with it:
- The new key's variant (value 1, generic integer rule) is SENSITIVE in imp7, large_dd2c and d_c (the term moves
  `ni[8]`, section 8.1).
- It is INERT in the other 20 families.
- The switch-off path is checked bit for bit at B5's commit 1, before any other fix: `serial_check.py` AGREE, and the
  guards-off baseline of the `switch` run reproduces v9-develop's references (criteria 8.2(1)-(2)). The full sweep
  stores the defaults that B5's bug fixes move, so it cannot show this.

**Converged-solution impact at a future flip.** The yldot suite does not judge this; it is for the owner's decision
Q4.
- **imp7.** The fixed carbon-gas core density, `ngcore(2) = 3e12 m⁻³`, makes the core face a carbon sink. At the
  perturbed state the carbon gas current into the core is −1.6e20 /s, against a C6+ core current of +1.4e20 /s and a
  C+ current of −9.2e14 /s [probe]. With the term on, that influx returns as C6+, so imp7's converged carbon content
  would rise strongly. (The round-1 text called imp7's impurity neon. That was wrong: neon enters imp7 only as the
  fixed-fraction radiator.)
- **large_dd2c and d_c** (`albedoc = 1`, no net gas current at convergence): the converged effect is small.
- **At the flip's regeneration**, the d_c `bbb.recycc` variant (INERT today) and the `bbb.recycc` variants of imp7 and
  large_dd2c gain `ni[8]`, a declared block.

## 7. Numerical notes

- **Smooth and linear.** The term is linear in `fngy`, with no threshold, limiter or `min`/`max`. `igz` depends only on
  inputs, not on the state. Nothing in it harms the numerical Jacobian.
- **Stencil and the Jacobian window.**
  - The row couples ni(ix_fl_bc, 0, Z_max) to `ng(,0:1,igz)` on every core cell. It also reaches what `fngy`'s
    diffusion coefficient reads at iy = 0-1 (`ti`, `tg`, `ni`). This is the same reach as the existing `fniytotc` and
    the hydrogen `fngytotc`.
  - With `isjaccorall = 1` (the default, `bbb/bbb.v:1127` at cdb149e3, `1130` at B2), every column with `yc − yinc ≤ 0`
    evaluates the whole ix range (`bbb/pandf.m:53-66`). So the coupling is in the Jacobian.
  - With `isjaccorall = 0` the coupling is missed, as the existing core sums already are (`jacobian-locality.md`,
    item 3).
  - d_c stores a locality pattern for `bbb.isjaccorall` (manifest `locality_variants`, 4 entries added). At a flip it
    may gain `ni[8]` (12,0) entries from the `ng[2]` columns of distant core cells: the same by-design kind as item 3,
    changed at the flip's regeneration.
  - The default locality patterns (`isjaccorall = 1`) of all three families are not expected to change. imp7 and
    large_dd2c store no `isjaccorall` locality variant.
- **Conditioning.**
  - The integral row is not divided by the core area. The new term has the same scaling as the hydrogen neutral term
    in the hydrogen row.
  - With `n0(iimp)` as the impurity normalisation, the term is of the same order as the row's present value in the
    perturbed states (section 8.1: 1.2× in imp7, 11× in large_dd2c, 7e-6× in d_c).
  - It is a single algebraic row, whose Jacobian entries are as well conditioned as the hydrogen row's.
- **Steady-state existence.** With `recycc = 1` and no other impurity sink, the impurity inventory has no steady state
  (section 2.4). Newton then stalls, or a time-dependent run drifts. This is physics, not numerics: the user must
  provide a sink (R1).
- **OpenMP.**
  - Only locals are written. `iwall_boundary` runs inside `pandf`'s boundary call, as today, and nothing shared is
    written.
  - The OpenMP RHS core chunk covers ix `ixpt1−1 .. ixpt2+2` and iy 0-1 (`ppp/omp_parallel.F90:69-72`). That includes
    the whole walk `ixc1 .. ix_fl_bc`, so both sums are evaluated inside one chunk.

## 8. Validation plan

### 8.1 Probe: the term's size in the three families [probe]

The round-2 probe is `../uedge-wt/data/T398/spec/round2/probe2.py`, run by `run_probe2.sh` there, with its outputs
in `round2/out/` and the manifest survey in `round2/manifests.txt` (round 1's probe is beside it, in `spec/`).
- It follows the harness steps 1, 3, 5, 7 and 8: `input.py`, `base_state.h5`, one `exmain` at `ftol = 1e50`, one
  `pandf`.
- It runs on B2's serial build (`venvs/T107-B2-serial`, 36806996).
- It evaluates (3.2)-(3.3) in Python for the first and the highest charge state.
- It compares the result with that row's yldot tolerance `max(rtol_ni·|ref|, 100·σ)`. That is the
  `tests/yldot/tolerances.toml` rule, with σ from the family's `sigma.h5`; the steady and timestep σ give the same
  tolerance here.

| Family (run) | ix_fl_bc, walk | Σfngy(igz) [1/s] | Σfniy(C6+) [1/s] | `ni[8]` row yldot | Δ from the term | tol | abs(Δ)/tol |
|---|---|---|---|---|---|---|---|
| imp7 (defaults) | 50; 11..50 = `isixcore` | −1.60e20 (gas 2) | +1.37e20 | −1.98e6 | 2.31e6 | 6.9e-2 | 3.4e7 |
| large_dd2c (defaults) | 43; 14..43 = `isixcore` | −1.58e16 (gas 3) | −1.38e15 | 19.9 | 228 | 7.0e-7 | 3.3e8 |
| d_c (defaults) | 12; 5..12 = `isixcore` | −5.65e13 (gas 2) | +7.76e18 | −1.12e5 | 0.817 | 3.9e-3 | 2.1e2 |
| d_c (`bbb.isnicore=3`) | same | same | same | same | same | same | 2.1e2 |
| d_c (`isngcore(2) = 1` or `4`) | same | same | same | same | same | same | 2.1e2 |

- **Every declared base run fires.** The primary `ni[8]` fires in each, at 2.1e2 to 3.3e8 times its tolerance.
- **d_c has the smallest margin.** Its tolerance is set by `rtol_ni·|ref|` of a large row value. 209 times is still
  well clear of 1.
- **The gas core condition does not enter.** It does not change `fngy` at the evaluated state (the gas core row is a
  residual, not the face flux), so the `isngcore` sets give the same Δ.
- **The walk.** On these grids the `ixp1` walk and the `isixcore` cells agree, so T398 item 3 does not change these
  numbers. B8's census (iy = 0, all 23 families) and B5's iy = 1 census (2026-12-11,
  `uedge-wt/data/T107-B5/probe/census-iy1/`) give the same set in the same order in all three families.
- **The first state, for comparison** (round 1's row `ni[3]`): Δ/tol is 5.0e12 in imp7 and 1.4e11 in large_dd2c. In
  d_c the slot-3 row is option 0 at the defaults.

### 8.2 Acceptance criteria (implementation stage)

1. **Guards off, bit for bit.** `serial_check.py` gives `RESULT: AGREE`. The yldot PR tier passes except for the four
   `missing: bbb.isrecyccimp` tests (`physics-change.md` → order of steps, step 6).
2. **Impact.** `impact.py switch --declaration docs/physics_specs/T398-impurity-core-own-gas-recycling.md --variants
   all --owner-variants` gives exit 0:
   - `ni[8]` fires only at the declared cells, in imp7, large_dd2c and d_c (defaults, both configurations);
   - nothing fires in the 20 negative controls;
   - the `bbb.isbcwdt=1` variants show no `ni[8]` flag difference (section 6).

   It runs at B5's commit 1, T398 item 1 alone on B5's base, against v9-develop's references (section 9, R2). Its
   printed line (`Impact: docs/physics_specs/T398-impurity-core-own-gas-recycling.md switch bbb.isrecyccimp exit 0
   sha256 <digest>`) is recorded in T398's record against this spec's path, apart from B5's own `Impact:` line.
3. **Coverage.** Two parts:
   - **The local run.** `impact.py coverage --declaration docs/physics_specs/T398-impurity-core-own-gas-recycling.md
     --from-commit <parent of T398 item 1's commit> --change <T398 item 1's commit> --variants all --owner-variants`
     gives exit 0 with no `Untaken` line (section 3.3). Its scope is the diff of item 1 alone.
   - **In the PR (decided: owner, 2026-12-11, B5 plan Q1 (a)).** T398 item 1 rides in B5's PR. That PR has one
     `Coverage:` source, B5's plan (`Coverage: description`). A `Guard: diff` block must be the only block of its
     file (`physics-change.md:44-45`), so B5's bug fixes (T302, T303, T304, T108, T387, T409, T410 and T398 item 3)
     are declared there and not in this spec. CI's coverage check reads the change's own manifests. After B5's
     regeneration, d_c (full store) holds the variant `bbb.isrecyccimp = 1`, which runs every new statement. Until the
     manifests land, CI coverage is red on T398's lines (accepted). No PR of its own and no multi-source `Coverage:`
     line is needed.
4. **Nuclei balance (the physics check).** A Python script runs on d_c:
   - inputs: d_c's defaults (slots 3-7 `isnicore = 0`, slot 8 `isnicore = 3`, `curcore = 0`), with `isngcore(2) = 0`
     and `albedoc(2) = 0.5` so that the carbon gas has a net inward current through the core face, `isrecyccimp = 1`
     and `recycc(2) = 1`;
   - it advances the case with `rundt` (`python-layer.md`). d_c does not converge to a steady state with the synthetic
     rate files, but the core rows are algebraic, so the identity holds at every converged time step. Option 0 with
     `curcore = 0` gives slots 3-7 zero core flux per cell.
   - **With the switch on**, the core-face carbon-nuclei current is Σ_Z Σ_core (fniy − fniycbo)(Z) + Σ_core fngy(2).
     It is zero relative to abs(Σ_core fngy(2)) to within the step's residual (< 1e-6 relative), and the whole ion
     part is carried by C6+.
   - **With `isrecyccimp = 0`** the same sum equals Σ_core fngy(2) ≠ 0: the core is a carbon sink.
   - **With `recycc(2) = 0.5`** it equals 0.5·Σ_core fngy(2).
5. **Limits.**
   - `recycc(igz) = 0` with the switch on reproduces the switch-off row to round-off. It is not bitwise, because it is
     a different statement.
   - Each of the following gives the switch-off result bit for bit: an impurity with `isnicore(highest state) ≠ 3`;
     one without its gas (`ngsp < nhgsp + jz`); one with `isngon(igz) = 0`; `isimpon` 3 or 4.
   - The lower states' rows are bitwise unchanged with the switch on.
6. **Linearity.** In d_c's defaults, Δyldot(row) scales linearly with `recycc(2)`: two values, ratio to 1e-12.
7. **Balance tools with the feature on** (`physics-workflow.md:52-55`, review S1-m5).
   - Run `checkbal()` (`src/uedge/balance.py:1363`) at the end of criterion 4's run with `isrecyccimp = 1`. It must
     report no power-balance difference above its 1e-6 threshold.
   - `checkbal()` compares the Python and Fortran power-balance terms; it does not close an impurity particle
     balance. Criterion 4 is the particle check. Print `UeBalance().print_balance_particles()` beside it as a record
     of the core currents.
8. **OpenMP** (`physics-workflow.md:52-55`; `validate` step 4). Two parts:
   - **The required flow.** Run the AIUE-8 OpenMP test flow (`tests/deterministic_omp/harness/cli.py flow`) as
     `validate` step 4 runs it. Its deck (`case/input_mod4.py`) is imp7-like: carbon in slots 3-8,
     `isnicore[2:8] = 3`, `isngcore(2) = 1`, `isimpon = 7`. It runs with the switch off and proves the default path.
   - **With the feature on.** An OpenMP-vs-serial comparison of yldot and the Jacobian (`cli.py run --preset full
     --arm jac`, threads 4). It runs on a scratch copy of that deck with `bbb.isrecyccimp = 1` appended, not committed
     (the harness checks the deck's SHA-256, so the copy is an ad hoc run whose report is recorded). Expected: bitwise
     agreement, as for the default deck.
   - **Decided** (owner, 2026-12-08): the scratch-copy run, recorded in `validate`.

### 8.3 yldot test plan

No new family and no `combinations.toml` set are needed. The guard's own variant (`bbb.isrecyccimp`, value 1) is
stored in every family at B5's regeneration and is SENSITIVE in imp7, large_dd2c and d_c. d_c is a full-store family whose defaults have
`isnicore(8) = 3`, so the term is judged there on its defaults, with its `recycc` variant and the gas-core sets. The
optional extra d_c set of round 1 (Q5) is no longer needed.

### 8.4 Expected scalings

- Δ(row) ∝ `recycc(igz)` and ∝ Σfngy(igz). It is independent of `curcore`.
- At convergence with `isngcore(igz) = 0` and `albedoc(igz) = 1`: Δ → 0 as the gas core residual → 0.
- With `isngcore(igz) = 1`: Σfngy ∝ (ng(,1) − ngcore)·D/Δy, so lowering `ngcore` raises the returned flux.

### 8.5 Not covered

- **Several impurity species** (`nzsp(2) > 0`). No family has one, so the map (3.1) is exercised for jz = 1 only. A
  d_c-like case with two impurities would be a coverage-gap ticket if the owner wants it.
- **`isimpon = 5`.** No family uses it. The gate `isimpon >= 5` is exercised with 6 and 7.

### 8.6 Documentation on the branch (`AI-layer: code-facts`)

- **`bbb/bbb.v`:**
  - the new `isrecyccimp` line;
  - `recycc`'s description: "core recycling coeff. if isnicore=3: hydrogen gases (1 atoms, 2 molecules if ishymol=1),
    and impurity gas nhgsp+jz into its highest charge state if isrecyccimp=1";
  - `isnicore`'s value-3 text: "impurities: no neutral term, unless isrecyccimp=1 (highest charge state,
    recycc(nhgsp+jz))".
- **`boundary-conditions.md`**, the `isnicore` row: "impurities: none yet, T398" becomes the new rule, with the
  inventory caveat (R1).
- **`physics-models.md`**: the row in section 1.

## 9. Open questions and risks

- **Q1 (the `isngon` gate).** Should the term require the impurity gas to be evolved, `isngon(igz) = 1`?
  **Recommended: yes** (in 3.1). With `isngon = 0` the gas density is frozen and its face current belongs to no
  particle balance, so returning it as ions would create nuclei from nothing. The hydrogen rows have no such gate (with
  inertial atoms `isngon(1) = 0` by design), so this is a deliberate difference for the impurity gas. The review found
  it sound.
- **Q2 (name, group, later options).** Settled: `bbb.isrecyccimp` in `Rccoef`, next to `recycc`. The owner accepted the
  exception to the guard model's `is<x>on` form on 2026-12-08 (review S1-m3). Option (a) could later become a second
  value of the same switch (`isrecyccimp = 2`: first charge state) if a user needs it. That would be a change of its
  own and is not proposed.
- **Q3 (inconsistent inputs).** `isrecyccimp = 1` with `isnicore(highest state) ≠ 3`: the impurity silently gets no
  term, even when its lower states use 3. **Recommended: document only** (the `.v` text says "highest charge state"),
  with no `xerrab`. A refusal would forbid per-state mixes that are legitimate, such as d_c's (option 0 below, 3 on
  the top). If wanted, a `ueinit` check can come with T122's selector checks.
- **Q4 (flip).** Whether and when to flip the default to 1. **Recommended: no flip planned yet.** First run a
  converged check on an imp7-like case (section 6: the carbon content rises strongly where the gas core condition is
  a sink, and the returned ions now enter as C6+). Then a flip PR of its own, if the owner wants the closed core as the
  default.
- **Q5 (an extra stored set in d_c).** Resolved by (c): d_c's defaults run the term (8.3). No set is proposed.
- **Q6 (T398 items 2 and 3).** They are outside this spec. **Decided** (owner, 2026-12-11, B5 plan Q2 and Q3 (a)):
  - Item 3 (walk the `isixcore` cells) is a bug fix under T241's rule, like Q11 (a) for T390. It is declared in B5's
    plan (`Guard: diff`) and made in B5's commit 5, which changes every core walk of `bbb/pandf_boundary.m`, this
    row's included. The new sum takes one edit there: its first-cell start goes, as the walk's does (3.3, "Same walk
    as `fniytotc`").
  - Item 2 (the 1D inversion's molecule term with `ishymol = 1`) is not fixed in B5. It is T448 in the pruning epic, a
    sub-issue of T152, with no `Untaken` line in B5.

  The charge state changes nothing here.
- **Q7 (the `isimpon >= 5` gate, new in round 2).** **Decided: gate** (owner, 2026-12-08), as in (3.1) (review S1-m2). The alternative
  is to document that the term is formed but meaningless for `isimpon` 3/4: the fluxes read are never computed there
  (`nfsp = nhsp`), and those models are disabled. The gate costs nothing and no family uses 3 or 4.
- **R1 (inventory).** With `recycc(igz) = 1` the core stops being an impurity sink, and a case with no other impurity
  sink has no steady state (2.4). **Recommended**: put this in `boundary-conditions.md`; one clause in the
  `isrecyccimp` description would make the line too long.
- **R2 (B5's order of runs and its coverage).** **Decided** (owner, 2026-12-11, B5 plan Q1 (a)):
  - **The `switch` baseline.** `impact.py switch` compares against the stored references, and its guards-off baseline
    must reproduce them. B5's bug fixes (T302, T303, T304, T387, T409, the other core walks) move the defaults of
    every family until the regeneration. So T398 item 1 is B5's first commit, on B5's base: v9-develop with B7 and
    B10 merged in (B5 is never rebased). `switch` runs there against v9-develop's references, with `--change` at that
    commit (criterion 8.2(2)). Its digest is recorded in T398's record against this spec's path, apart from B5's
    `Impact:` line. B5's commit 5 changes the walk later. That changes no cell and no order in imp7, large_dd2c or
    d_c (8.1), so the `switch` result holds.
  - **Coverage** (review S1-M2; criterion 8.2(3)). The local run is `coverage --from-commit <its parent> --change
    <item 1's commit>`. In the PR, item 1 rides in B5's PR, whose one `Coverage:` source is B5's plan (`Coverage:
    description`). CI covers T398's statements through d_c's stored `bbb.isrecyccimp` variant after B5's manifests
    land, and is red on them until then (accepted). No PR of its own and no `ai-layer` ticket.
- **R3 (B2's references).** Round 2 read B2's manifests at 36806996 for the family survey (section 6) and the stand-in
  `parse` (6.1). d_c and large_dd2c were regenerated by B2; imp7 was not. B2 has merged, so `parse` is re-run at B5's
  base, on v9-develop's references, before B5's commit 1.
- **R4 (dnbot geometry, pre-existing).** With `geometry = dnbot`, `dnull_patch` overwrites the impurity iy = 0 row at
  `nxc` when option 3 is set (`bbb/pandf_boundary.m:4499-4512` at B2). If `ix_fl_bc = nxc`, the integral row, and this
  term with it, would be lost. No family combines dnbot with impurities; this is not changed here.

## 10. References

1. T. D. Rognlien, J. L. Milovich, M. E. Rensink, G. D. Porter, "A fully implicit, time dependent 2-D fluid code for
   modeling tokamak edge plasmas", J. Nucl. Mater. 196-198 (1992) 347-351, doi:10.1016/S0022-3115(06)80058-9. The
   basis of the code. It does not describe `isnicore = 3`, which is documented only in `bbb/bbb.v`.
2. Y. Wang, C. Colandrea, D. S. Oliveira, C. Theiler, H. Reimerdes, T. Body, D. Galassi, L. Martinelli, K. Lee and the
   TCV team, "Validation of SOLPS-ITER simulations against the TCV-X21 reference case", Nucl. Fusion 64 (2024) 056040,
   doi:10.1088/1741-4326/ad3562; preprint arXiv:2310.17390 (2023). Section III ("SOLPS-ITER Simulations"), read in
   the arXiv HTML: "The simulations in this work consider a multi-component plasma, including carbon impurities …"
   and "Neutrals crossing the core boundary are returned as fully ionized particles." The setup details are deferred
   to its Ref. [24] (ref. 4 here).
3. G. Alberti, E. Tonello, C. Tuccari, F. Mombelli, S. Brezinsek, T. Dittmar, A. Hakola, A. Kirschner, K. Krieger,
   M. Rasinski, J. Romazanov, A. Uccello, A. Widdowson, M. Passoni, the ASDEX Upgrade Team and the EUROfusion Tokamak
   Exploitation Team, "Tungsten erosion and scrape-off layer transport modelling in L-mode helium plasma discharges
   in ASDEX Upgrade", arXiv:2506.03883 (2025). Appendix A "SOLPS-ITER simulation setup", item 3 "Core", read in the
   arXiv HTML: "The He2+ particle flux is assumed equal and opposite to the neutral He flux reaching the core
   boundary", "while zero flux is imposed for He+". No journal version was checked.
4. M. Wensing, "Drift-related transport and plasma-neutral interaction in the TCV divertor", PhD thesis, EPFL Lausanne
   (2021), doi:10.5075/epfl-thesis-8447. Ref. 2 cites it for the boundary conditions. Not read here.
5. P. C. Stangeby, *The Plasma Boundary of Magnetic Fusion Devices*, Institute of Physics Publishing (2000). General
   background on particle balance and impurity ionisation; no specific equation is used.

## 11. Revisions and response to review

### Revision, round 2 (2026-12-08)

**The owner's decisions** (2026-12-08, about 09:20 PST, after review round 1):
1. **Charge state (c), the highest**, following SOLPS-ITER's convention (Wang et al. 2024, Section III). It replaces
   (a). The term goes into the highest charge state's `isnicore = 3` row of each impurity. A short note keeps why
   UEDGE's volumetric source feeds the first state and why the boundary follows SOLPS-ITER (2.3).
2. **Coverage (S1-M2)** is decided at B5's plan. The spec names the problem and the intended run scope (8.2(3), R2).
   (Decided on 2026-12-11 as B5 plan Q1 (a); see the revision of 2026-12-11 below.)
3. **Switch name**: keep `bbb.isrecyccimp` (Rccoef, beside `recycc`). The exception to `is<x>on` is accepted (Q2).

**What changed with the state.**
- **Row and index.** `ni[3]` → `ni[8]`. The highest state of the single carbon-like chain is slot 8 in imp7,
  large_dd2c and d_c. imp7's chain is carbon, not neon (corrected in sections 3.1 and 6).
- **Map and gate.** `ifld_fcs` → `ifld_lcs` in (3.1) and 3.3, and the `isimpon >= 5` gate is added (Q7).
- **Families.** d_c's defaults now run the term, since `isnicore(8) = 3` (`input.py:130`). The `Variant: d_c:
  bbb.isnicore=3` line is removed, d_c is judged on its defaults in both configurations, and the d_c cell is
  `ni[8] (12,0)`.
- **Variants and combination sets.** Every family's `isnicore` defaults, variants and combination sets were re-read
  (section 6, the d_c list). Slot 8 has `isnicore = 3` in no other family. The d_c sets on slot 8 (`at = [7]`) set
  0, 1, 2, 4 and 5 and turn the term off. The sets on slot 1 do not touch it.
- **Probe.** It was redone for slot 8 (8.1). The d_c margin is 2.1e2.
- **Other sections.** The negative controls (20 families), the PR 1 manifest entries (d_c added), the flag-difference
  round-off (`isbcwdt`), the Jacobian locality (d_c's `isjaccorall` pattern at a flip) and OpenMP (the core chunk)
  were re-checked.

### Response to review round 1

- **S1-M1 (citation).** Fixed.
  - Ref. 2 is now quoted accurately, including the carbon (2.2, 2.3, ref. 2).
  - What the source implies is stated: read literally it means C6+ for carbon, and the code switch is unconfirmed
    because the setup is in Wensing 2021, not read.
  - A second source writes the rule out: Alberti et al. 2025 (ref. 3), He2+ only, zero He+ flux.
  - The false claim "no source was found" (old 2.3 and ref. 5) is removed.
  - The owner saw the corrected basis and chose (c) (2026-12-08). The record entry to log is in the hand-back.
- **S1-M2 (coverage delivery).** Named and deferred to B5's plan, as the owner decided. 8.2(3) and R2 state the problem
  (one `Coverage:` source, a `Guard: diff` block alone in its file, CI over the whole diff). They also state the two
  resolutions (item 1 in its own PR, or an `ai-layer` ticket for multi-source lines) and the intended run scope
  (`--from-commit <parent> --change <item 1's commit>`). Superseded on 2026-12-11 by B5 plan Q1 (a): neither
  resolution; item 1 rides in B5's PR with B5's plan as the `Coverage:` source (revision of 2026-12-11 below).
- **S1-m1 (`isbcwdt=1`).** Fixed in section 6, "Which blocks move" (the timestep bullet). `add_timestep` processes the
  row in the judged `bbb.isbcwdt=1` variant. The term cancels in yldot_J − yldot because `fdtnixy = 0`. The round-off
  is the row's ulp (imp7 about 6e-11 to 2e-10), against a row tolerance of 6.9e-2 for `ni[8]`. (The reviewer's 5e-10
  figure was for round 1's `ni[3]` row, with a tolerance of 4.7e-7.)
- **S1-m2 (`isimpon` 3/4).** Fixed. (3.1) and 3.3 gate on `isimpon >= 5`, and 2.4 explains why (Q7). The summary says
  `isimpon` 5-7.
- **S1-m3 (name).** Accepted by the owner (Q2, section 5).
- **S1-m4 (reference).** Fixed. Ref. 2 is now Nucl. Fusion 64 (2024) 056040, doi:10.1088/1741-4326/ad3562, checked
  against the journal's record (DOAJ, EPFL Infoscience).
- **S1-m5 (`checkbal`, OpenMP).** Fixed. Criteria 8.2(7) and 8.2(8) are added. `checkbal()` is a power-balance
  cross-check, so the nuclei-balance script (criterion 4) stays the particle check.
- **Other changes not asked for by the review:**
  - imp7's impurity is carbon, not neon (sections 3.1, 6, 7);
  - section 7's conditioning figures, redone for slot 8;
  - Q5 is resolved;
  - the header names B2's head 36806996 (Fortran unchanged since 64af0c02);
  - the 6.1 parse was re-run in round 2;
  - criterion 2 checks the `isbcwdt` variants;
  - 8.5 drops the `isimpon` 3/4 item (now gated) and adds `isimpon = 5`;
  - the `idalg` citation is widened to `bbb/pandf_boundary.m:90-129`.

**Stand-in parse, round 2** (from the B2 worktree at 36806996, B2's references; section 6.1). The stand-in
(`bbb.cfrecom=1`) gives "1 block(s) valid", exit 0. The real text gives the single refusal "Guard bbb.isrecyccimp:
no such variable in any .v file", exit 1. The blocks sha256 is
`652f5cc62937433d0b67da599a312ceb63534aecd76904e9f8100221fdbcf7d6`.

### Owner's decisions after round 2 (2026-12-08)

Review round 2 (`uedge-reviewer`, verification): **APPROVE**, 0 BLOCKER, 0 MAJOR, 2 MINOR. The owner then confirmed:
the kind is a **change to existing physics** (section 1); Q7, the `isimpon >= 5` gate; 8.2(8), the OpenMP check as a
scratch-copy run. The coordinator applied these and the two minors (S2-m1: the numerical risk and the highest
*tracked* state in 2.3; S2-m2: the 2.3 label) as text; the impact block is unchanged.

### Revision of 2026-12-11 (B5 plan review round 1; the owner's answers of 2026-12-11)

The coordinator edited the text to agree with the owner's answers to B5's plan questions (2026-12-11). The
```` ```impact ```` block is unchanged (blocks sha256 `652f5cc62937433d0b67da599a312ceb63534aecd76904e9f8100221fdbcf7d6`
before and after, the frozen value). What changed and why:
- **Q1 (a): one PR, coverage source B5's plan.** T398 item 1 rides in B5's PR as its first commit, on B5's base (B2
  merged; B5 merges v9-develop in and is never rebased). Its `switch` runs there and its digest is recorded against
  this spec's path. The PR's one `Coverage:` source is B5's plan (`Coverage: description`). CI covers T398's
  statements through d_c's stored `bbb.isrecyccimp` variant after B5's manifests land and is red on them until then
  (accepted). Changed: the header (B2 merged, no rebase), 3.3 (Coverage), 6.1 (reference set, B5's full sweep and no
  `--only` run), 8.2(2), 8.2(3), 8.3, R2, R3, and notes on the round-2 history (decision 2, S1-M2).
- **Q2: item 2 is not fixed.** It is T448 in the pruning epic (a sub-issue of T152), with no `Untaken` line in B5.
  Item 3 is in B5, through its core-walk fix (Q3 (a), commit 5). Changed: Scope, 3.2, Q6.
- **The loop form of the core walks (B5 plan, T409 and Q3).** The walk becomes `do ii = 0, nx+1` with an `isixcore`
  test, so this term's first-cell start goes with the walk's. "No edit of its own" was no longer true. Changed: 3.1
  (the walk after item 3), the 3.3 preamble and "Same walk as `fniytotc`", Q6. B5's iy = 1 census is cited in 8.1.
