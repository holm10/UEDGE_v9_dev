# T400: conservative merged-pair rows for the limiter pair's electron and ion energy (`islbce = 3`, `islbci = 3`)

Tracker T400 (epic T107, batch B7). Written by `uedge-physics`; **revision 5, adopted by the owner on 2026-12-11**
(their answers are in 9).
**Why revision 5:** review finding I1-B1. Revision 4 (2026-12-10) closes the limiter's tip face for the fluxes, but
keeps the work and the viscous heating of the flow through that face. Revision 5 takes these out of the two merged rows
(option B of the tip-terms proposal). Passages marked **[rev 5]** are new or changed. Section 8.2 lists the criteria
that changed with it, what each one replaced, and which changes are loosenings. Scope: `islbce` and
`islbci`. `islbcg = 3` is deferred to T419 (Appendix A), `islbcp` by the owner's choice Q8. This spec extends T249's
`islbcn = 3` (`docs/physics_specs/T249-limiter-conservative-pair-bc.md`, revision 3) to the
pair's energy, and copies its tip-face rule and its time-term design.

**Code base.** Line references are to batch B6 at 58718874 (T249's `islbcn = 3` and `set_dt_algebraic`), and for T122's
`chkbcsel` to batch B3 at d0b330d4. B3 merges before B6, and B6 before B7; the implementer re-locates every line.
References in passages marked [rev 5] are to df19580e.

**Probes** are in `../uedge-wt/data/T400/spec/`, run on the B6 build (venv `T107-B6-serial`):

| File | What it holds |
|---|---|
| `common4.py`, `proto4.py`, `cmp.py`, `*.txt` | Round 1: the dense-Newton prototype on T249's reproducer (8.1) |
| `round2/limd_r2.py`, `round2/limd_base_*.txt` | Round 2: limiter_d's rows, flag differences and time terms at the harness's base state (`tests/yldot/harness/state.py` steps 2-8b) |
| `round3/rows_r3.py`, `rows_r3.txt` | Round 3: the rows in plasma quantities against revision 2's (with `yl`) and against UEDGE's own interior rows |
| `round3/floor_r3.py`, `floor_native.py`, `floor_exact.py`, `.txt` | Round 3: the rows at the `temin` floor |
| `round4/rows_r4.py`, `.txt` | Round 4: the ion row with diffusive atoms, `ineudif` 2 and 3 |
| `round4/limd_r4.py`, `.txt` | Round 4: limiter_d's rows and flag differences with `islbcn = 3` |
| `round4/refuse_r4.py`, `impact_r4.py`, `.txt` | Round 4: when `chkbcsel` stops a run (B3's build); what `impact.py switch` does with such stops |
| `round3/spec_rev2.md`, `round4/spec_rev3.md` | Revisions 2 and 3 of this spec in full |

Labels: **[lit]** established in the literature; **[code]** read from the source; **[probe]** measured by the probes;
**[derived]** derived here; **[assumed]** assumed and not checked.

## 1. Summary

**What is wrong today [code, probe].** On closed field lines (`iy = 1..iy_lims-1`) the limiter pair `ix_lim`,
`ix_lim+1` is two guard cells with an algebraic row each (`idalg`, `bbb/pandf_boundary.m:326-360`; `limiter_patch`,
`:4499`). For `te` and `ti` the default value 2 of `islbce` and `islbci` asks in the `ix_lim` row that the parallel
flux be continuous through the pair (`feex(ix_lim-1) = feex(ix_lim+1)`, `feix` for `ti`) and copies the value in the
`ix_lim+1` row (`:4684-4691, 4715-4722`). But the pair is two finite volumes: radial fluxes cross four of its faces
and it carries volume sources. The value-2 row ignores them, so the pair creates or destroys energy.

- **Size of the error [probe].** In T249's reproducer at steady state (`islbcn = 3`, `islbce = islbci = 2`) the pair's
  net electron energy rate is −1.18 MW at iy 1 and +1.32 MW at iy 2 (ions −1.57 and +1.67 MW), about 100 % of the
  radial flux the row ignores. The core boundary power is 0.63 MW.
- **With the merged rows [probe].** At steady state the pair's balance holds to the solve's tolerance:
  |R|/(largest term) ≤ 1.6e-8 for electrons and ≤ 6.9e-5 for ions. The core power is 1.79 MW, and `te` and `ti` differ
  by up to 84 % and 99 % (8.1).

**What is added [derived].** One new value, 3, of each selector. The `ix_lim` row becomes the energy balance of the
pair as one control volume `V_p = vol(ix_lim) + vol(ix_lim+1)`, with its own time term and the tip face closed (no
flux through it and, **[rev 5]**, no work done at it); the
`ix_lim+1` row stays value 2's copy row. In plasma quantities the electron row says (3.1):

```
isflxvar = 0 (default):  R_e/V_p − 1.5·te·G_e − 1.5·ne·(te − te_old)/dt = 0
isflxvar = 1, 2:         R_e/V_p − (1.5·ne·te − W_old)/dt = 0
```

where `R_e` [W] is the pair's energy balance, `G_e` [m⁻³ s⁻¹] its net rate of electrons and `W_old` its energy density
at the previous time level. The ion row has the same form. **The rows read nothing from the solution vector `yl`**
(owner, 2026-12-10): only converted plasma quantities and the stored old solution `ylodt`, as T249's row does. No
routine changes its arguments.

In every case the row stays algebraic (`iseqalg = 1`); its time term is written for nksol and petsc with `isbcwdt = 0`
and `dtreal < 1e15`; and `set_dt_algebraic` keeps a differential row's `dtuse` on it (3.2). Without volume terms,
radial fluxes and time term the merged row is the value-2 row (2.4).

**The refusal** (owner, 2026-12-10). With the limiter on, `islbce = 3` or `islbci = 3` needs `islbcn = 3`: otherwise
`ueinit` stops with an error (3.4). Either energy selector may be 3 without the other.

**Kind: change to existing physics** (confirmed by the owner, 2026-12-10). Each form is a new value of an existing
selector; the old forms 0, 1 and 2 stay selectable and the default 2 is unchanged, bit for bit.

**Index (`physics-models.md`).** Extend T249's row "Limiter pair, closed field lines: merged-pair particle balance" to
"merged-pair particle and energy balances": switches `islbcn`, `islbce`, `islbci` (on at 3, default 2), routines
`limiter_patch` and `set_dt_algebraic`, specs T249 and T400. The same branch updates `boundary-conditions.md`'s
limiter selector entries (`AI-layer: code-facts`).

## 2. Physics model

### 2.1 The pair's rows today [code]

- **Calling and ranges.** `bouncon` calls `limiter_patch` after `calc_rhs` (`bbb/pandf.m:700-708`) when
  `i2 ≤ ix_lim+1` and `i5 ≥ ix_lim-1`. The patch loops over `iy = j2..min(j5, iy_lims-1)`; in a full evaluation
  `j2 = 1` and `j5 = ny`.
- **The `te` chain** (`bbb/pandf_boundary.m:4664-4693`, gated on `isteonxy(ix_lim)·isteonxy(ix_lim+1) = 1`).
  - Values 0 and 1 set `te` from the neighbours, as `(−te + avg)·1.5·ne/ennorm`.
  - Value 2's `ix_lim` row is `nurlxe·(feex(ix_lim+1) − feex(ix_lim-1))/(sx(ix_lim-1)·vpnorm·ennorm)`.
  - Value 2's `ix_lim+1` row is `nurlxe·(te(ix_lim) − te(ix_lim+1))·1.5·ne(ix_lim+1)/ennorm`.
- **The `ti` chain** (4695-4724) is the same with `feix`. Neither chain has an `else`: any other value leaves both rows
  at `calc_rhs`'s 0.
- **The residuals** `resee`, `resei` (W per cell, `Rhsides`, `+threadprivate`, `bbb/bbb.v:2327-2328`).
  `calc_plasma_energy_residuals` (`bbb/pandf_plasma_energy.m:1027-1037`) subtracts the divergence
  `feex(ix) − feex(ix-1) + fluxfacy·(feey(iy) − feey(iy-1))` (`feix`, `feiy` for ions) from the volume terms added
  before it. In `resee`: `seec`, `seev·te`, `pwrsore`, equipartition `w0`, radiation and ionisation losses, Joule
  heating, `nuvl`, the MC source. In `resei`: `w0`, charge exchange, viscous heating, `pwribkg`, `pwrsori`, MC terms.
- **The limiter face** `feex(ix_lim)`, `feix(ix_lim)` is zeroed only for `iy ≥ iy_lims`
  (`bbb/pandf_plasma_energy.m:551-553`); on closed field lines the pair's internal face is live.
- **Around `bouncon`.** `calc_rhs` writes `(1−iseqalg)·resee/(vol·ennorm)` (`bbb/pandf.m:291-307`). After `bouncon`,
  `rscalf` (`bbb/pandf.m:724`, `bbb/oderhs.m:537-692`) rescales the differential `te` and `ti` rows when
  `isflxvar = 0` and `isrscalf = 1`, and `add_timestep` (`bbb/pandf.m:432-492`) subtracts `(yl − ylodt)/dtuse`. Both
  skip the algebraic pair rows (`add_timestep` for `isbcwdt = 0`).

### 2.2 What is wrong with each existing value [derived, probe]

- **0 and 1** set the pair's temperature from its neighbours and conserve nothing.
- **2** is the pair's energy balance with the four radial faces, the volume sources and the time derivative dropped.
  In the reproducer the dropped radial term is 1.2-1.7 MW per row at iy 1-2, the whole residual of the pair's balance
  (`steps_e2_9999.txt`: `R/max` 0.56-1.32). The value-2 pair is a 1-2 MW radial short circuit: an artificial source in
  one row and an artificial sink in the next.

### 2.3 Routes considered

| Route | Description | Verdict |
|---|---|---|
| R1 | Keep value 2 | Not conservative (2.2) |
| R2 | Merged pair, no time term (algebraic `0 = P`) | Same steady state as R3. But the first step of the reproducer at `iy_lims = 2` fails at itermx 100 where R1 and R3 converge in 47 iterations (`first.txt`): an algebraic constraint on a quantity whose content changes in time raises the index of the DAE (Brenan, Campbell & Petzold, Ch. 3; Hairer & Wanner, Ch. VII), T249's M-a |
| R3 | **Merged pair with its own time term (chosen)** | Conservative at steady state; per step as 2.4. First step at `iy_lims = 9999`: 2 Newton iterations (R1 10, R2 3) |
| R4 | Make the `ix_lim` rows differential, so that `calc_rhs`, `rscalf` and `add_timestep` handle them | Rejected, as in T249: `rscalf` would read `yldot(idxn(ix_lim))`, an algebraic row's value, as a rate; the residual would be the cell's and not the pair's; and the design would split from `islbcn = 3` |
| R5 | Write out fluxes and sources instead of the `res*` sums | Rejected: it duplicates the source lists of `resee` and `resei`; the sums cancel the internal face exactly |

### 2.4 The model: merged-pair control volume [lit, derived]

**The conservation law** for each species' thermal energy is ∂(3/2 n T)/∂t + ∇·q = S (Braginskii 1965, for the form).
Integrated over the pair Ω_p = Ω(ix_lim) ∪ Ω(ix_lim+1) (finite-volume balance, Patankar 1980, Ch. 3):

```
d/dt ∫_Ωp (3/2 n_e T_e) dV = − Σ_{faces of Ωp} q_e·dA + ∫_Ωp S_e dV
```

**Discrete** [derived from 2.1]. The cell residual is
`resee(c) = (sources of c) − [feex(c) − feex(c-1) + fluxfacy·(feey(c,iy) − feey(c,iy-1))]`, so

```
R_e(iy) ≡ resee(ix_lim, iy) + resee(ix_lim+1, iy)
        = S_e(ix_lim) + S_e(ix_lim+1) − [feex(ix_lim+1) − feex(ix_lim-1)]
          − fluxfacy·Σ_{c = ix_lim, ix_lim+1} [feey(c, iy) − feey(c, iy-1)]
```

`feex(ix_lim)` cancels exactly, and `dE_p/dt = R_e` with `E_p = Σ_c 3/2 n_e T_e vol(c)`. `R_i` is the same with
`resei`, `feix`, `feiy`.

**The copy row** `te(ix_lim+1) = te(ix_lim)` keeps the pair at one temperature. With `islbcn = 3` the density is
copied as well, so `E_p = 3/2·ne(ix_lim)·te(ix_lim)·V_p`: one cell of volume `V_p` whose balance is the `ix_lim` row.

**The tip face** (T249 section 2.5; the owner confirmed it for energy, 2026-12-10). At `iy = iy_lims−1`, when
`iy_lims ≤ ny`, the pair's outer radial face touches the limiter's open-field-line guard cells. T249 closes it for
particles; this spec closes it for energy, by adding back `fluxfacy·(feey(ix_lim, iy) + feey(ix_lim+1, iy))` to `R_e`
and the same with `feiy` to `R_i`. With particles closed but energy open, the face would carry heat without the
particles that convect it. In limiter_d's base state the term is 8.99e4 W for ions (1.35 times the rest of the row)
and 82 W for electrons (2.0e-4 of the rest).

**The tip face does no work either [rev 5; derived].** UEDGE's energy equation is
∂(3/2 p)/∂t + ∇·(5/2 p v + q) = v·∇p + … (`cfloyi`, `cfloye` = 2.5; `cvgp` = 1). Take the tip face, of area A, between
the pair (pressure p_P) and the guard cells above (p_N), with outward velocity v and p̄ = (p_P + p_N)/2. The flux part
is −5/2·p̄·v·A. The face's half of v·∇p is ½·v·A·(p_N − p_P) = v·A·(p̄ − p_P). Together:

```
−(3/2)·p̄·v·A  −  p_P·v·A          internal energy carried out, and the compression work p·div v
```

Both vanish with v, but only together. Dropping the flux alone leaves v·A·(p̄ − p_P): a source with no flow, partner or
limit. The same holds for the viscous heating: no momentum flux through a face means no dissipation there. So at the
tip row the pair's balance also loses that face's part of

- the electrons' and ions' v·∇p, and the term that moves the ions' radial work from `resee` to `resei`;
- the inertial atoms' v·∇p (`isupgon(1) = 1`);
- the radial part of the viscous heating `wvh` (owner, Q2).

3.1 gives them as W_e and W_i [W].

- **Why it matters** [probe, the proposal's]. After the reproducer's first step (`iy_lims` 2) the atoms' tip work is
  −75.7 MW and the radial viscous heating +5.1 MW, in an ion row whose other terms sum to 0.6 MW. The guard atoms jump
  to 1e20 m⁻³ in that step and the flow is T249's fictitious 2.2e25 s⁻¹ (T249 2.5). The pair's `ti` falls from 94 eV
  to the 0.03 eV floor in 2.4e-6 s. With W_e and W_i removed the run reaches 1.60e-5 s, as with `islbce = islbci = 2`,
  and then stops as that run does: `te(0..4,2)`, the electron energy of the first open flux tube, leads both, and the
  closed pair is quiet [review].
- **Precedent** [code]. The symmetry plane `nxc` zeroes the flux and the velocity, so its work vanishes too
  (`bbb/pandf_plasma_continuity.m:1163-1173`); a half-slab cut does so for the gas
  (`bbb/pandf_gas_continuity.m:1790-1798`). The proposal found no balanced cell in UEDGE that keeps the work of a face
  without flux.
- **T249's particle row needs nothing:** `resco` has no term at a face besides the flux that T249 closes.

**Steady-state limit.** Without volume terms, radial faces and time term, `R_e = 0` is
`feex(ix_lim-1) = feex(ix_lim+1)`, value 2's row: value 3 is value 2 completed.

**Temperature form and energy form** [derived]. With the default `isflxvar = 0` UEDGE evolves `te`, not `ne·te`:
`rscalf` turns each interior energy balance into one for `te` by subtracting `1.5·te·(dne/dt)`. The merged row does
the same with the pair's own particle balance, `G_e = Σ zi·R_n/V_p` (3.1). So:

- **Steady state.** The row gives `R_e = 1.5·te·V_p·G_e`. With `islbcn = 3`, `G_e = 0` and energy is conserved exactly.
  With `islbcn ≠ 3` the balance would be off by the thermal energy of the pair's particle imbalance: hence the refusal.
- **Per step, `isflxvar = 0`** (levels 0 and 1, copy rows holding at both). With T249's converged row,
  `V_p·G_e = V_p·(ne¹ − ne⁰)/dt`, so
  `R_e = 1.5·V_p·[ne¹(te¹ − te⁰) + te¹(ne¹ − ne⁰)]/dt = ΔE_p/dt + 1.5·V_p·(ne¹ − ne⁰)(te¹ − te⁰)/dt`:
  conservative to the product term, as every interior `te` cell is today (Q-L; T421 investigates that term).
- **Per step, `isflxvar` = 1 or 2.** The evolved variable is `ne·te` and `R_e = ΔE_p/dt`: exact.
- **Ions.** The same with the ion content. For `isflxvar` 1 and 2 UEDGE's `ti` content is
  `1.5·(nit + cngtgx(1)·ng(,,1))·ti` (`bbb/convert.m:90-92`), which leaves out the atoms that `cftiexclg` puts into
  `resei`. Every interior `ti` cell has that today; T400 does not change it.

**Regime of validity.** The same fluid model as the rest of UEDGE. Some volume terms (`wvh`, the pressure work) read the
internal face through `upi(ix_lim)` and `up(ix_lim)`; they are the pair's real interior work and do not cancel.
**[rev 5]** At the tip these stay in the rows: the φ·J face terms of the Joule
heating (`jhswitch = 1`, default 0; accepted, Q-D; its size today: T436); the Monte-Carlo terms (`fegy_ue`,
`bbb/pandf_plasma_energy.m:564`; accepted, Q-J); the drift heating by the gas's radial velocities; and the source
averaging of `ishosor` and `iseesorave` (default 0), which smooths every cell. The first two are revision 4's list; the
others are added here. The drift heating is off by default and sits in three places:

- the atoms' `vy` in `seik` (`bbb/pandf_plasma_energy.m:715-733`; `cfnidhgy`, default 0);
- the atoms' `vy` in the dissociation term at `bbb/pandf_plasma_energy.m:1058-1082` (`cfnidhdis` and `cfnidhgy`, both
  default 0);
- with molecules, the atoms' `vy` and the gas's `vyg` at `bbb/pandf_gas_energy.m:629-652` (`cfnidhdis`, with `cfnidhgy`
  or `cfnidhmol`, all default 0).

## 3. UEDGE formulation

### 3.1 The rows

For `iy = j2..min(j5, iy_lims-1)`, with `il = ix_lim`, `il1 = ix_lim+1`.

**The pair's balances.** `R_n(s)` is T249's pair sum; species count where `isnionxy` = 1 in both cells.

```
V_p    = vol(il,iy) + vol(il1,iy)                                                         [m^3]
δ      = 1 if (iy = iy_lims-1 and iy_lims ≤ ny) else 0                                    tip row
R_e    = resee(il,iy) + resee(il1,iy) + δ·fluxfacy·(feey(il,iy) + feey(il1,iy)) − δ·W_e   [W]   [rev 5: − δ·W_e]
R_i    = resei(il,iy) + resei(il1,iy) + δ·fluxfacy·(feiy(il,iy) + feiy(il1,iy)) − δ·W_i   [W]   [rev 5: − δ·W_i]
R_n(s) = resco(il,iy,s) + resco(il1,iy,s) + δ·w_s·fluxfacy·(fniy(il,iy,s) + fniy(il1,iy,s))   [s^-1]
         w_s = 1 for zi(s) ≠ 0, cfneutdiv·cfneutdiv_fng for zi(s) = 0
```

**The tip face's volume terms [rev 5].** W_e and W_i [W] are what `resee` and `resei` hold of the tip face's work and of
the radial viscous heating, so subtracting them takes it out. At `iy = iy_lims-1`, `c` = `il`, `il1`, `cm = ixm1(c,iy)`:

```
W_e = Σ_c vol(c,iy)·{ (1−oldseec)·½·cvgp·[ vey(c,iy)·g(iy) + (vey(c,iy) − vey(c,iy-1))·g(iy-1) ]
                      − fluxfacy·Σ_{s ≤ nusp, zi(s) > 1e-20} t_e(s) }
W_i = Σ_c vol(c,iy)·{ fluxfacy·Σ_{s ≤ nusp, zi(s) > 1e-20} cfvgpy(s)·t_i(s)
                      + a·cftiexclg·½·cfvgpy(2)·vyg(c,iy,1)·gpiy(c,iy,2)
                      + Σ_{s ≤ nusp} w(s)·wvhy(c,s) }

g(j)      = ave(gy(c,iy), gy(c,j'))·gpey(c,j)/gyf(c,j),  j' the cell across face j
            (g(iy): j' = iy+1; g(iy-1): j' = iy-1);  ave(x,y) = 2xy/(cutlo + x + y)                    [N m^-3]
a         = 1 if isupgon(1) = 1 and zi(2) < 1e-20 and cfvgpx(2) > 0, else 0                             [1]
w(s)      = cftiexclg if zi(s) = 0 and s = iigsp, else 1                                                [1]
wvhy(c,s) = cfvcsy(s)·cfvisy·visy(c,iy,s)·dy·(dy − sin θ·dx),  θ = ½(angfx(cm,iy) + angfx(c,iy))     [W m^-3]
dx        = gx(c,iy)·(upi(c,iy,s) − upi(cm,iy,s))                                                        [s^-1]
dy        = wvh's radial derivative dupdy, by its isxpty and isvhyha cases                              [s^-1]
            (bbb/pandf_plasma_energy.m:1187-1217)
```

| `isgpye` | t_e(s) [W m⁻³] | t_i(s) [W m⁻³] |
|---|---|---|
| 0 (default) | ½·cvgp·vygp(c,iy,s)·gpiy(c,iy,s) | t_e(s) |
| 1 | −½·vy(c,iy,s)·gpey(c,iy) | t_e(s) |
| 2 | −½·vy(c,iy,s)·gpey(c,iy) | **0** (T437) |
| any other | 0 | 0 |

- **Where each term comes from** [code, checked line by line]. The two `vey` terms:
  `bbb/pandf_plasma_continuity.m:868-881`. t_e: `:958` (with a minus sign in `seec`). t_i: `:959`. The atoms:
  `:978-984`. wvhy: `bbb/pandf_plasma_energy.m:1187-1226`.
- **The factors.** The ½ is the upper face's share of the code's two-face average. `fluxfacy` multiplies the ions' terms
  only, as in the code: not the `vey` terms and not the atoms'. `cvgp` multiplies the `vey` terms and the ion term at
  `isgpye = 0`; not that of `isgpye = 1`, nor the atoms'.
- **Switches.** `oldseec = 1`: no `vey` terms (the old form has no radial part). `cvgp = 0`: none, and no ion term at
  `isgpye = 0`. `cfvgpy(s)` scales the ions' and the atoms' work in `resei`, as in the code. `cfvgpx(2) = 0`: no
  atoms' term, since the code's other branch is poloidal only. `isupgon(1) = 0`: no atoms' term, and every species has
  w = 1, since `iigsp` is then 1. `nusp` stays `nhsp` (2 in both decks; `bbb/odesetup.m:280`), but `visy(,,2)` is then
  never computed (`bbb/pandf_plasma_momentum.m:1510`) and is 0, so slot 2 adds nothing. `nisp = 1` stays supported
  (`nusp` is then 1, and slot 2 is read only under `isupgon(1) = 1`).
- **`isgpye = 2`.** `calc_srcmod` sets t1 there, so `seec` holds it, but never assigns t2, so `seic` gets an undefined
  value. Measured: −6.0219e3 W m⁻³ in four cells, the same at `isgpye` 2 and 3. That looks like a defect of its own. W_e
  removes the part that is really there; W_i has no ion term, as there is no defined value to remove (owner; T437). For
  any other value the code leaves t1 undefined as well, and nothing is removed.
- **Choice 1 (owner, 2026-12-11, Q2).** All of the tip row's radial viscous heating goes, the bottom face's half
  included; wvh's poloidal part (dx²) stays. Two reasons:
  - The bottom half is small: at most 0.2 % (reproducer) or 1.3 % (limiter_d) of the row in the proposal, at most 0.1 %
    in the review's runs.
  - The atoms' `visy(ix,iy)` averages the cells ix, ix+1 at iy and iy+1 (`bbb/pandf_plasma_momentum.m:1548-1591`), so it
    reads the guard cells' density even for the bottom half. The ions' `visy` is cell-centred.

  **An inconsistency, put to the owner with Q2.** The proposal gives a third reason: the pair's velocities come from
  `islbcu`'s conditions and not from a momentum balance. That applies just as much to the poloidal heating, which is
  kept. And the kept part is the large one: 4.6e4 W in limiter_d, more than the whole row (3.0e4 W), where the radial
  part dropped is −45 W [review]. So this reason does not support dropping one part and keeping the other; the two
  above do.
- **Choice 2 (owner, 2026-12-11, Q3).** The code multiplies the *lower* face's `gpey` by the *upper* face's `vey`
  (`bbb/pandf_plasma_continuity.m:876-877`). W_e replaces that by the lower face's own work, vey(c,iy-1)·g(iy-1),
  because that face is open. `vey(c,iy)` is on cell c's upper face: the heat flux uses it there
  (`bbb/pandf_plasma_energy.m:213-215`). With this choice the bottom face's flux and work have one velocity. The code
  line itself is T435.
- **Not `wvh`, `seec` or `seic` themselves.** Every `pandf`, a local one included, zeroes these three arrays and refills
  only its own range, while `resee` and `resei` keep their values outside it. A row that reads them has wrong Jacobian
  entries (3.3, V18).

**The electron row** (`islbce = 3`; gated on `isteonxy(il,iy)·isteonxy(il1,iy) = 1`; `iv = idxte(il,iy)`):

```
G_e   = Σ_s zi(s)·R_n(s)/V_p                              the pair's net rate of electrons         [m^-3 s^-1]
n_W   = nnorm (isflxvar = 0)  or  ne(il,iy) (isflxvar = 1, 2)                                      [m^-3]
W     = 1.5·n_W·te(il,iy)                                 energy content now                       [J m^-3]
W_old = ylodt(iv)·ennorm                                  energy content at the previous level     [J m^-3]

isflxvar = 0 and isrscalf = 1:  yldot(iv) = [ (R_e/V_p − 1.5·te(il,iy)·G_e)·nnorm/ne(il,iy) ] / ennorm
otherwise:                      yldot(iv) = [ R_e/V_p ] / ennorm
then, with isbcwdt = 0, dtreal < 1e15 and svrpkg 'nksol' or 'petsc':
                                yldot(iv) = yldot(iv) − (W/ennorm − ylodt(iv))/dtuse(iv)

yldot(idxte(il1,iy)) = islbce = 2's copy row, unchanged
```

**The ion row** (`islbci = 3`; `istionxy`; `iv = idxti(il,iy)`) has the same three lines with `R_i`, `ti`, `G_i`, `n_i`
for `R_e`, `te`, `G_e`, `ne`, and `n_W = nnorm` (`isflxvar = 0`) or `nit(il,iy) + cngtgx(1)·ng(il,iy,1)`
(`isflxvar` 1, 2):

```
isupgon(1) = 1:  n_i = nit(il,iy) + cftiexclg·ni(il,iy,2)
                 G_i = [Σ_{s: zi(s) ≠ 0} R_n(s) + cftiexclg·Σ_{s: zi(s) = 0} R_n(s)]/V_p
isupgon(1) = 0:  n_i = nit(il,iy) + cngtgx(1)·ng(il,iy,1)
                 G_i = [Σ_s R_n(s) + cngtgx(1)·R_g]/V_p
                 R_g = resng(il,iy,1) + resng(il1,iy,1) + δ·cfneutdiv·cfneutdiv_fng·fluxfacy·(fngy(il,iy,1)
                       + fngy(il1,iy,1)) if isngonxy(·,iy,1) = 1 in both cells, else 0
```

`n_i`, `G_i` and slot 2 are `rscalf`'s (`bbb/oderhs.m:578-596, 648-656`; one atom species), with the pair's balances in
place of the cell's. `rscalf` reads its rates before `add_timestep`, so they hold no time term; neither do these.

**Diffusive atoms** (review L3-m1). `R_g` matters only for `isupgon(1) = 0`, `isngon(1) = 1` and `cngtgx(1) ≠ 0`
(default 0). It is the same for `ineudif = 3`, where the unknown is log(ng): `calc_rhs` writes `resng/(vol·n0g)`, a
physical rate, into the `ng` row for every `ineudif` (`bbb/pandf.m:302-307`), and the log form enters only in
`add_timestep` (`:476`), after `rscalf`. The same holds for the inertial atoms' `ni` row.

**No `yl`** (Q-K). UEDGE's unknown is `yl(iv) = 1.5·n_W·T/ennorm` (`bbb/convert.m:300-304, 332-336`), so `W/ennorm` is
its value now and `ylodt(iv)`, shared and read-only in `pandf`, its value at the old level.

**What `W_old` is physically.** For `isflxvar` 1 and 2 it is the pair's thermal energy density at the previous time
level, `1.5·(ne·te)_old`. For `isflxvar = 0` the old solution holds the old *temperature* only,
`te_old = W_old/(1.5·nnorm)`: `W` and `W_old` are energies at the fixed reference density `nnorm`, and the row times
`ne·ennorm/nnorm` is the summary's `R_e/V_p − 1.5·te·G_e − 1.5·ne·(te − te_old)/dt`. The change of density is in the
`G_e` term. (`isflxvar = 0` with `isrscalf = 0` leaves `nnorm` in the time term and no `G_e`, so its transient is not
physical; every interior cell does the same.)

**Checked** [probe] (`round3/rows_r3.txt`, `round4/rows_r4.txt`), at a state with every unknown moved by up to 1 % and
`ylodt ≠ yl`:

- 18 combinations of `isflxvar` 0/1/2, `isrscalf` 0/1, `isupgon(1)` 0/1 and `cngtgx(1)` 0/1 on limiter_d (tip row
  included) and T249's reproducer (`iy_lims` 9999 and 2). The rows equal revision 2's (with `yl`) to 3.9e-16 of the
  largest term; their one-cell form equals UEDGE's own `te` and `ti` rows (`rscalf` and `add_timestep` included) in
  every interior cell to 4.4e-16.
- **[rev 5]** With W_e and W_i, on a scratch build with 3.3's subroutine: 48 cases (V5 (i)'s list) at the tip row of
  limiter_d and the reproducer. The `te` and `ti` rows equal this section to 1.8e-16 of the largest term. Revision 4's
  rows miss it by 4e-7 to 2.5e-2 (except `te` at `cvgp = 0`, `isgpye = 0`, where W_e = 0).
- The diffusive-atom branch on limiter_d with `isupgon(1) = 0`, `isngon(1) = 1` (216 `ng` rows; `resng` at the pair up
  to 1.2e23 s⁻¹), `cngtgx(1)` 0.5 and 1, `isflxvar` 0/1/2, `isrscalf` 0/1 and `ineudif` 2 and 3: the one-cell form equals
  UEDGE's interior rows to 3.7e-16, and to 5.4e-16 with inertial atoms and `ineudif = 3`.

**Dimensions** [derived]. `R_e/V_p` and `1.5·te·G_e` are W m⁻³ (`te` in J); `ennorm` is J m⁻³ and `nnorm` m⁻³
(`bbb/odesetup.m:988-994`), so the balance part is s⁻¹, as `calc_rhs`'s `resee/(vol·ennorm)`. `W/ennorm` and `ylodt` are
dimensionless, so the time term is s⁻¹. **[rev 5]** Pressure gradients are N m⁻³ and velocities m s⁻¹, so their
products are W m⁻³; `visy` [kg m⁻¹ s⁻¹] times (s⁻¹)² is W m⁻³. Times `vol`: W.

**Grid location** [code]. Everything read is cell-centred (`res*`, `vol`, `ne`, `nit`, `ni`, `ng`, `te`, `ti`, `ylodt`,
`dtuse`) or a flux through the pair's outer radial faces (`feey`, `feiy`, `fniy`, `fngy`). The row is the `ix_lim` cell's.
**[rev 5]** The tip row also reads: on cell (c,iy)'s upper radial face `vey`, `vygp`, `vy`, `vyg(,,1)`, `gpey`, `gpiy`,
`gyf` (and at iy-1, the lower face); on its right poloidal face `upi`, `angfx`; cell-centred `gx`, `gy`, `vol`; `visy`
as in choice 1.

### 3.2 The time term's step, and what stays as it is (T249 3.2 applied)

**`iseqalg` stays 1 on all pair rows** (`idalg` unchanged). So `calc_rhs` writes 0 there, `rscalf` and (for
`isbcwdt = 0`) `add_timestep` skip them, and `jac_calc` adds no `−1/dtuse` to their diagonal (`bbb/oderhs.m:1172-1175`).
The time term lives in the row, in the nksol and the Jacobian evaluation alike, so the finite-difference Jacobian
carries its −1/dtuse once.

**`set_dt_algebraic`** (`bbb/oderhs.m:2640-2690`; called by `set_dt` and `get_fnrm`) keeps the merged `ni` rows' `dtuse`
out of its 1e20 override when `islimon ≠ 0` and `islbcn = 3`. This spec extends the exception (`isbcwdt = 0`,
`iy = 1..min(ny, iy_lims-1)`):

| Rows | Condition |
|---|---|
| `idxte(ix_lim, iy)` | `islimon ≠ 0`, `islbce = 3` and `isteonxy` = 1 in both cells |
| `idxti(ix_lim, iy)` | `islimon ≠ 0`, `islbci = 3` and `istionxy` = 1 in both cells |

Every other algebraic row keeps 1e20, the copy rows included. `set_dt` gives every `te` and `ti` row a `model_dt` step
before the override (from `bbb/oderhs.m:2464`). The loop bound `iymx` becomes "any of the three selectors is 3"; the
saved arrays are local, filled with one-line logical IFs. `dtuse` is shared and written outside `pandf` only.

**`isbcwdt = 1`.** The row's own time term is off; `add_timestep` adds `(1−fdttexy)·yldot − (yl−ylodt)/dtuse` (same for
`ti`) and `jac_calc` adds −1/dtuse, with the same `dtuse(iv)`. The time term is counted once either way (away from the
`temin` floor, section 7).

**Row scaling.** With `isdtsfscal = 0` (default), `sfsetnk` runs before `set_dt` while `dtuse` = 1e20
(`bbb/odesolve.m:292-303`), so `sfscal` leaves the time term out; with `isdtsfscal = 1` it is in. Both as for
differential rows.

**`model_dt` 1-6.** The merged rows' `dtoptv` comes from their `f0`, now a rate instead of a boundary-condition
residual. With a mix of selectors at 3 and 2, T249's caveat (rates mixed with BC residuals in `model_dt` 4-6's
minimum) stays for the value-2 rows. Under `model_dt` 4-6 no `ti` row gets a step (T414): the merged `ti` row then has
no time term in effect, like every interior one.

**Other solvers.** With `svrpkg = 'vodpk'` the row is integrated as `d(yl)/dt = yldot`, the pair's exact ODE for the
rescaled form. With `'daspk'` the row is algebraic, `0 = P` (R2).

**The old content** is the `ix_lim` cell's. The first step from a state whose `ylodt` breaks the copy row (for example
one converged with `islimon = 0`) is not conservative, once (Q-I, as T249 Q8). `nufak` is unchanged.

### 3.3 Implementation notes

- **Where.** In `limiter_patch`, an `elseif (islbce .eq. 3)` branch after the `islbce = 2` one, and the same for
  `islbci`. Loop and gates as they are. **No signature changes; the branches must not use `Lsode`'s `yl`**: that array
  is not the evaluated vector (in nksol's line search it holds the previous iterate, and the OpenMP Jacobian perturbs
  per-thread copies, `ppp/omp_parallel.F90:728,740`). V5 (iii) and V9 test it.
- **Use lines.** T249 added `Rhsides`, `Time_dep_nwt`, `Comtra` and `MCN_sources`; `Ynorm`, `Compla`, `Comflo`, `Coefeq`
  and `UEpar` are there. The implementer checks each variable's group with `grep` in `bbb/bbb.v`. No new module array
  and no new `+threadprivate`.
- **[rev 5] The tip face's volume terms.** A new subroutine after `limiter_patch` in `bbb/pandf_boundary.m`:

  | | |
  |---|---|
  | Interface | `limiter_tip_work(iy, worke, worki)`; in: `iy` (integer); out: `worke` = W_e, `worki` = W_i (real, W) |
  | Called | in the `islbce = 3` and `islbci = 3` branches, right after `epair` is assigned, only when `tipon = 1` |
  | Use | `Share`, `Dim`, `Selec`, `Compla`, `UEpar`, `Coefeq`, `Comgeo`, `Comtra`, `Conduc`, `Gradients`, `Noggeo` |
  | Writes | its two arguments only: no module array, no `.v` change, no `+threadprivate` |

  In the branches (`worke`, `worki` are new real locals of `limiter_patch`):

  ```
                if (tipon .eq. 1.) call limiter_tip_work(iy, worke, worki)
                if (tipon .eq. 1.) epair = epair - worke         ! - worki in the islbci branch
  ```

  The routine, as compiled and tested in the scratch build (serial):

  ```
        SUBROUTINE limiter_tip_work(iy, worke, worki)
c ... The volume terms that resee (worke) and resei (worki) of the limiter
c ... pair hold at the closed tip face, the upper face of row iy = iy_lims-1
c ... [W] (T400; section 3.1). Repeats calc_srcmod's radial v.grad(p) and
c ... calc_plasma_energy_residuals' radial wvh: a change there belongs here
c ... too. Reads no seec, seic or wvh: each pandf zeroes them outside its range.
        IMPLICIT NONE
        integer iy
        real worke, worki
      Use(Share)
      Use(Dim)
      Use(Selec)
      Use(Compla)
      Use(UEpar)
      Use(Coefeq)
      Use(Comgeo)
      Use(Comtra)
      Use(Conduc)
      Use(Gradients)
      Use(Noggeo)
      integer ix, ix1, ix2, ix3, ifld
      real t0, t1, t2, gtip, gbot, sinth, wgt, dupdx, dupdy, ave
      real upp, up0, upm
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
      worke = 0.
      worki = 0.
      do ix = ix_lim, ix_lim+1
        ix1 = ixm1(ix,iy)
        ix2 = ixm1(ix,iy+1)
        ix3 = ixm1(ix,iy-1)
        sinth = sin(0.5*(angfx(ix1,iy)+angfx(ix,iy)))
        gtip = ave(gy(ix,iy),gy(ix,iy+1))*gpey(ix,iy)/gyf(ix,iy)
        gbot = ave(gy(ix,iy),gy(ix,iy-1))*gpey(ix,iy-1)/gyf(ix,iy-1)
        worke = worke + (1-oldseec)*.5*cvgp*vol(ix,iy)*
     .           (vey(ix,iy)*gtip + (vey(ix,iy)-vey(ix,iy-1))*gbot)
        do ifld = 1, nusp
          t1 = 0.
          if (isgpye .eq. 0) t1 = .5*cvgp*
     .                            vygp(ix,iy,ifld)*gpiy(ix,iy,ifld)
          if (isgpye.eq.1 .or. isgpye.eq.2) t1 =
     .                           -0.5*vy(ix,iy,ifld)*gpey(ix,iy)
          if (zi(ifld) .le. 1.e-20) t1 = 0.
          t2 = t1
          if (isgpye .eq. 2) t2 = 0.
          wgt = 1.
          if (zi(ifld).eq.0. .and. ifld.eq.iigsp) wgt = cftiexclg
          dupdx = gx(ix,iy)*(upi(ix,iy,ifld)-upi(ix1,iy,ifld))
          upp = 0.5*(upi(ix,iy+1,ifld)+upi(ix2,iy+1,ifld))
          up0 = 0.5*(upi(ix,iy  ,ifld)+upi(ix1,iy  ,ifld))
          upm = 0.5*(upi(ix,iy-1,ifld)+upi(ix3,iy-1,ifld))
          dupdy = 0.5*((upp-up0)*gyf(ix,iy) + (up0-upm)*gyf(ix,iy-1))
          if (isxpty(ix,iy).eq.1 .and. isvhyha.eq.1) dupdy = gy(ix,iy)*
     .       ( 2.*upp*up0*(upp+up0)/((upp+up0)**2 + upvhflr**2) -
     .         2.*up0*upm*(up0+upm)/((up0+upm)**2 + upvhflr**2) )
          if (isxpty(ix,iy) .eq. 0) dupdy = (up0-upm)*gyf(ix,iy-1)
          if (isxpty(ix,iy) .eq. -1) dupdy = (upp-up0)*gyf(ix,iy)
          worke = worke - fluxfacy*t1*vol(ix,iy)
          worki = worki + (fluxfacy*cfvgpy(ifld)*t2 +
     .              wgt*cfvcsy(ifld)*cfvisy*visy(ix,iy,ifld)*
     .                    dupdy*(dupdy - sinth*dupdx))*vol(ix,iy)
        enddo
        if (isupgon(1) .eq. 1) then
          if (zi(2).lt.1.e-20 .and. cfvgpx(2).gt.0.) worki = worki +
     .       cftiexclg*0.5*cfvgpy(2)*
     .                    vyg(ix,iy,1)*gpiy(ix,iy,2)*vol(ix,iy)
        endif
      enddo
        END SUBROUTINE limiter_tip_work
  ```

  - The conditions are one-line logical IFs, so that limiter_d's sets (tip row iy 4) should cover every statement
    [derived]. Coverage counts such a line even when its condition is false, so it does not show that
    the `isxpty` 0 and −1 forms ran; V5 (i) runs them (8.2). `zi(2)` sits in a nested IF, because Fortran's `.and.`
    need not short-circuit.
  - **Keep in sync.** It repeats formulas of `calc_srcmod` and of the `wvh` loop. The implementer adds a comment at both
    places that points here. A fix of T435, T437 or T421 there changes this routine too.
  - **Jacobian locality** [probe]. It must not read `seec`, `seic` or `wvh` (3.1). With the form above, all 216 (60)
    local evaluations of limiter_d (the reproducer) leave the merged rows exactly at the full evaluation's value. A
    first form, and the proposal's own prototype, read `wvh`: the local `ti` row was then off by up to 79 %
    (limiter_d) and 6 % (reproducer, `iy_lims` 4; not at `iy_lims` 2, the only case the proposal checked), and the
    `iy_lims` 4 run failed 97 times. With the form above it does not fail (8.2, V4).
  - **OpenMP.** Locals only. In the review's OpenMP build the serial and parallel Jacobians are identical (reproducer at
    `iy_lims` 2, 4 and 9999; limiter_d). The OpenMP RHS is not tested; its chunk boundary at `ix_lim` is T415's, as
    before.
- **Locals** for the pair sums and rates (`vpair`, `ppair` exist). Conditional assignments are one-line logical IFs, as
  in T249 (the tip add-back, `n_W`, the atoms' weight, `R_g`), so that coverage counts them when their block runs.
- **`G_e` and `G_i` come from `resco`**, not `yldot(idxn(il))`, which holds T249's P−T.
- **`.v` descriptions** (group `Bcond`, `bbb/bbb.v:767-778` on B6), split to the file's width; the selectors are
  dimensionless:
  - `islbce`: `# =3 te in 1 cell (copy), merged-pair energy balance with time term, tip face closed, on closed field`
    `# lines; needs islbcn=3, else ueinit stops. With jhswitch=1 the tip face's Joule heating is kept (T400)`
  - `islbci`: `# =3 ti in 1 cell (copy), merged-pair energy balance with time term, tip face closed, on closed field`
    `# lines; needs islbcn=3, else ueinit stops (T400)`

### 3.4 The refusal: energy value 3 needs `islbcn = 3`

**Where.** T122's `chkbcsel` (`bbb/odesetup.m`, limiter block, inside its `islimon /= 0` test), by extending its two
existing checks:

| Check | Gate (T122's, unchanged) | Stops when | `allowed` text |
|---|---|---|---|
| `islbce` | `islimon ≠ 0` and `isteon = 1` | `islbce < 0`, `islbce > 3`, or `islbce = 3` and `islbcn ≠ 3` | `0, 1, 2, and 3 with islbcn = 3` |
| `islbci` | `islimon ≠ 0` and `istion = 1` | the same with `islbci` | the same |

So the message is, in T122's style (as `istglb`'s `4 with isupgon(igsp) = 1`):
`Error in subroutine ueinit: islbce = 3 is not a valid option; allowed: 0, 1, 2, and 3 with islbcn = 3`. Each stays one
logical-IF statement calling `bcselstop`. `islbcn`'s own check comes first; B6 extends it to 0-3. With the energy
equation off, or the limiter off, the value is read by nothing and is not refused, as for T122's other selectors.

**When it acts** [code, probe] (`round4/refuse_r4.txt`). `exmain` calls `ueinit` at every call, with `restart` 0 or 1
(`bbb/odesolve.m:119`), and so does the MPI set-up (`:632`). So a first run, a restart, each `rundt` step and a switch
changed from Python after a good `exmain` all stop at the next `exmain`; setting the switch back lets the run go on.
Only a direct `bbb.pandf` call from Python after such a change is not checked, as for every T122 selector. **No check
in `limiter_patch`:** it runs once per Jacobian column, in parallel under OpenMP.

## 4. Inputs and data

- **No new variable**: two new values, `islbce = 3` and `islbci = 3`; the defaults stay 2.
- **No rate data.** The rows read only arrays that `pandf` has already computed.
- Meaningful with `com.islimon ≠ 0` only, and there only with `islbcn = 3` (3.4).

## 5. Guards

| Guard | Group | Bracket | Turns on | Default | Flip order |
|---|---|---|---|---|---|
| `bbb.islbce` (existing selector) | `Bcond` | dimensionless (existing) | 3 | 2 (off) | 2nd, after T249's `islbcn` flip |
| `bbb.islbci` (existing selector) | `Bcond` | dimensionless (existing) | 3 | 2 (off) | 3rd |

The two terms are separable (each row can be right while the other is wrong). With both selectors at 2 the code is the
base, bit for bit. The spec flips no default; each flip is its own later PR. The refusal makes the order binding:
flipped before `islbcn`, either one would stop every default limiter run. Once flipped, a limiter deck that sets
`islbcn` to 0, 1 or 2 itself stops too, and so do limiter_d's `bbb.islbcn=0`, `=1` (and `=2`) entries; the flip's PR
says so.

## 6. Expected impact

**Families.** Only limiter_d runs `com.islimon = 1` (EXCLUDED as family-level everywhere else), so every other family is
a negative control. limiter_d (`ix_lim = 8`, `iy_lims = 5`, nx 16, ny 10): closed rows iy 1-4, tip row iy 4; stored
blocks `ni[1] ni[2] up[1] up[2] te[1] ti[1] phi[1]`.

**Rows probed** [probe] (`round2/limd_base_*.txt`, the harness's base state). The state is not converged (T15), so these
are sizes of the move, not balances. **[rev 5]** W_i moves the `ti` row at (8,4) only; the number in brackets is
revision 4's. The `te` rows and the `ti` rows at (8,1..3) keep their printed digits, but for the last one of `te`
(8,4) in timestep (−3.9846e5; the present build gives −3.9847e5).

| Selector, config | Value-2 row at (8,1..4) | Merged row at (8,1..4) |
|---|---|---|
| `islbce = 3`, steady | +4.13e7, +1.66e7, −7.74e6, +1.65e6 | −1.46e7, −6.04e6, +2.76e6, −4.13e5 |
| `islbci = 3`, steady | +7.55e5, +1.12e5, +7.69e5, +1.50e5 | −2.64e3, +1.16e5, −6.26e4, **+5.92e4** (+5.82e4) |
| `islbce = 3`, timestep | as steady | −1.46e7, −6.07e6, +2.76e6, −3.99e5 |
| `islbci = 3`, timestep | as steady | −1.37e3, +1.33e5, −6.21e4, **+6.37e4** (+6.28e4) |

**With `islbcn = 3`** [probe] (`round4/limd_r4.txt`): the same rows and the same flag differences to every printed
digit, in both configurations, with `ishosor` 0 and 1, and with `isbcwdt = 1`. The energy rows read `resco` and
`resee`/`resei`, never the pair's density row, so at a fixed state `islbcn` does not enter them. (`islbcn = 3` with
`ineudif = 3`, B6's third set, moves the `ti` rows by `resco`'s change of form only: no flag difference.)

In the timestep configuration the rows' own time term is not 0: the harness evaluates the base state with `ylodt` = the
reference state and `dtuse = 1e-6` (`state.py:280-298`). It is in both evaluations, so it gives no flag difference.

**Flag difference** [probe] (`round2/limd_base_steady_ish{0,1}.txt`).

- **Base runs (`ishosor = 0`):** 0 at every pair row, under 2 and under 3.
- **The `bbb.ishosor` variant:** +1.13e6, +1.09e6, +8.33e5, +5.21e5 at the merged `te` rows and +2.53e2, +3.83e2,
  +1.60e2, +1.42e2 at the `ti` rows; 0 under value 2, whose rows read only fluxes. With `ishosor = 1` the full-RHS
  evaluation alone averages `psor`, `psorxr`, `psorg`, `psorrg` and `psorcxg` over neighbouring cells
  (`bbb/pandf_plasma_continuity.m:704-741`); the merged rows read them through `resco` and the psor-dependent terms of
  `resee` and `resei` (`bbb/pandf_plasma_energy.m:599-762`).
- **`bbb.isbcwdt`** (timestep): `add_timestep`'s term, the same under 2 and 3: nothing to declare.
- **`bbb.fdttexy`, `bbb.fdttixy`:** `impact.py` derives these; the algebraic rows will likely not fire there, which is
  never a miss. **`bbb.isupgon`:** 0 at the base state (round-1 reviewer's probe).

**Coupled blocks: none.** The rows stay algebraic, so `rscalf` and `add_timestep` skip them; `rscalf`'s `up(ix_lim-1)`
branch reads `iseqalg(ni(ix_lim))`, unchanged; the code writes no module array; no routine after `limiter_patch` reads
`yldot` at those rows.

**The impact check and the refusal.** `impact.py switch` turns on one guard at a time, and for every guard set it runs
limiter_d's defaults and its judged stored runs (951 at yldot-data-v47). Nearly all have `islbcn` = 2, 0 or 1, so in
the final code they stop in `ueinit`. A base `Variant: limiter_d: bbb.islbcn=3` does not help: it names the run in which the
primary block must fire, but the defaults and the other variants still run, each stop has the verdict `crash`, and no
`Accepted` form passes a crash (T411) [probe] (`round4/impact_r4.txt`). It would also have to wait for B6's references,
and a base covers one configuration only.

So the check runs on the **impact commit**, the branch's commit just before the refusal (owner, 2026-12-10, Q-N). The
`islbcn` condition of 3.4's two checks is committed on its own, as the branch's last code commit, and `switch` runs on
its parent (`--change <parent sha>`). Both are pushed, so anyone can resolve them. There each guard alone moves its row
at the defaults' `islbcn = 2` and in B6's `islbcn = 3` entries alike, and every stored run is judged, against the
declaration below. `git diff <parent> <refusal commit> -- '*.m' '*.v'` must hold only the two checks and their text, and
no later commit may change code; the sha and that diff go in the Validation record. If a later code change is needed,
the commits are reordered before the first push; after it, the refusal is reverted, the change made, the check run
again, and the refusal committed again. The check runs before the regeneration commit (the tool needs the base's
references). The final code's own evidence is V1, V10, V15 and the coverage run at HEAD (V12). This is a departure
from "built from HEAD" in `physics-change.md` (step 7), approved by the owner.

**[rev 5] What option B did to the check.** It is a code change after the first run, which `physics-change.md` allows with
an unchanged declaration (Exit 3, outcome 1). Nothing was pushed, so the commits were reordered as above: the impact
commit is d651f373 and the refusal, the last code commit, e8e2072f. `impact.py switch` on d651f373: exit 0 (trial,
2026-12-11). The regeneration stores all eight of 8.3's sets with revision 5's rows: W_i moves `ti` (8,4) in the seven
with `islbci = 3`, and W_e moves `te` (8,4) in the seven with `islbce = 3`.

Why the declaration still holds [derived, probe; and that run]: only row (8,4) changes,
inside `Cells`; the flag differences at the base state equal the ones printed above, in both configurations, and are 0
at `ishosor = 0`; the new routine writes no module array and only the merged rows read its result, so there is no
coupled block.

**Phrases of the frozen `Description`s that option B makes false, for the PR body.** Each is false at the tip row (8,4)
and still true at (8,1..3). The blocks are not declared again: those below are revision 4's, byte for byte.

| Block | Phrase that becomes false | What is true at (8,4) |
|---|---|---|
| `islbce` | "the tip face closed at iy = iy_lims-1 (iy = 4: the row adds back fluxfacy*(feey(ix_lim,4)+feey(ix_lim+1,4)))" | The row also drops W_e, the face's work |
| `islbce` | "(it reads resee, resco, feey, fniy, vol, ne, te, ylodt, dtuse)" | The tip row also reads `vey`, `vygp`, `vy`, the pressure gradients, the metric factors |
| `islbci` | "the tip face closed at iy = 4 (adds back fluxfacy*(feiy(ix_lim,4)+feiy(ix_lim+1,4)))" | The row also drops W_i, the face's work and the radial viscous heating |
| `islbci` | "(the atoms' energy included as resei includes it)" | The row leaves out the atoms' radial work at that face and their radial viscous heating |
| `all` | "each merged row reads only res* arrays, fluxes, plasma quantities and the stored old solution" | The tip row also reads velocities, pressure gradients and `visy` |

Every statement about coupling, `yl`, the time term and the flag differences stays true.

**The declaration.** It names no B6 entry, so it parses and can be frozen before B6 merges; the runs need B6's code.

```impact
Guard: bbb.islbce=3
Check: yldot, flag difference
Configs: steady, timestep
Families: limiter_d
Blocks: limiter_d: primary te[1]
Cells: limiter_d: te[1] (8,1), (8,2), (8,3), (8,4)
Variant blocks: limiter_d bbb.ishosor: te[1]
Description: islbce = 3 replaces only the closed-field-line te row at ix_lim (iy = 1..iy_lims-1; limiter_d (8,1..4))
 by the electron energy balance of the pair as one volume V_p = vol(ix_lim)+vol(ix_lim+1): R_e/V_p with R_e =
 resee(ix_lim)+resee(ix_lim+1), in which feex(ix_lim) cancels, the tip face closed at iy = iy_lims-1 (iy = 4: the row
 adds back fluxfacy*(feey(ix_lim,4)+feey(ix_lim+1,4))), less 1.5*te times the pair's net rate of electrons from resco,
 times nnorm/ne (isflxvar = 0, isrscalf = 1), over ennorm; minus its own time term
 (1.5*n_W*te/ennorm-ylodt(iv))/dtuse(iv), n_W = nnorm or ne by isflxvar, for isbcwdt = 0, dtreal < 1e15, nksol/petsc
 (bbb/pandf_boundary.m, limiter_patch, the islbce chain; no routine's arguments change and the solution vector yl is
 not read); the ix_lim+1 row is islbce = 2's copy. No coupled block: the row stays algebraic (idalg unchanged), so
 rscalf skips it (iseqalg) and reads no yldot of it, add_timestep skips it, the code writes no module array (it reads
 resee, resco, feey, fniy, vol, ne, te, ylodt, dtuse) and no routine after limiter_patch reads yldot there. With
 isbcwdt = 0, set_dt keeps a differential row's dtuse on these rows (set_dt_algebraic, outside pandf); the harness
 sets dtuse = dt on every row after its exmain (tests/yldot/harness/state.py:296-298), so that moves no stored yldot of
 its own. In the timestep configuration the row's own time term is non-zero (ylodt = y_c, te = the base state's) but
 the same in both evaluations. Flag difference: none in the base runs (the row is the same in both evaluations; with
 isbcwdt = 1 add_timestep's term is the same as for islbce = 2). In the bbb.ishosor variant the full-RHS evaluation
 alone volume-averages psor, psorxr, psorg, psorrg and psorcxg (bbb/pandf_plasma_continuity.m:704-741); the merged row
 reads them through resco (the net rate of electrons) and through the psor-dependent terms of resee
 (bbb/pandf_plasma_energy.m:599-762), so te[1]'s flag difference moves at (8,1..4) (base-state probe 5.2e5-1.1e6; 0
 for islbce = 2, whose row reads only fluxes). Judged on the commit before the refusal (section 6):
 the final code refuses islbce = 3 with islbcn /= 3, and the row itself does not read islbcn.
```

```impact
Guard: bbb.islbci=3
Check: yldot, flag difference
Configs: steady, timestep
Families: limiter_d
Blocks: limiter_d: primary ti[1]
Cells: limiter_d: ti[1] (8,1), (8,2), (8,3), (8,4)
Variant blocks: limiter_d bbb.ishosor: ti[1]
Description: islbci = 3 replaces only the closed-field-line ti row at ix_lim (iy = 1..iy_lims-1; limiter_d (8,1..4))
 by the ion energy balance of the pair as one volume V_p = vol(ix_lim)+vol(ix_lim+1): R_i/V_p with R_i =
 resei(ix_lim)+resei(ix_lim+1), in which feix(ix_lim) cancels (the atoms' energy included as resei includes it), the
 tip face closed at iy = 4 (adds back fluxfacy*(feiy(ix_lim,4)+feiy(ix_lim+1,4))), less 1.5*ti times the pair's net
 rate of ions and, by cftiexclg, atoms from resco, times nnorm/(nit+cftiexclg*ni(,,2)) (isflxvar = 0, isrscalf = 1,
 isupgon(1) = 1), over ennorm; minus its own time term (1.5*n_W*ti/ennorm-ylodt(iv))/dtuse(iv), n_W = nnorm or
 nit+cngtgx(1)*ng(,,1) by isflxvar, for isbcwdt = 0, dtreal < 1e15, nksol/petsc (bbb/pandf_boundary.m, limiter_patch,
 the islbci chain; the solution vector yl is not read); the ix_lim+1 row is islbci = 2's copy. No coupled block, for
 the reasons of the islbce block (algebraic row: rscalf, add_timestep and jac_calc skip it; no module array written;
 nothing after limiter_patch reads it). Flag difference: none in the base runs (the row, its time term included, is
 the same in both evaluations; with isbcwdt = 1 add_timestep's term is the same as for islbci = 2). In the
 bbb.ishosor variant the full-RHS evaluation alone volume-averages psor, psorxr, psorg, psorrg and psorcxg
 (bbb/pandf_plasma_continuity.m:704-741); the merged row reads them through resco (the net rate of ions and atoms)
 and through the psor-dependent terms of resei (bbb/pandf_plasma_energy.m:599-762), so ti[1]'s flag difference moves
 at (8,1..4) (base-state probe 1.4e2-3.8e2, the order of the interior ti rows' and of the stored ti[1] core jflag L2
 868; 0 for islbci = 2). Judged on the commit before the refusal (section 6): the final code
 refuses islbci = 3 with islbcn /= 3, and the row itself does not read islbcn.
```

```impact
Guard: all
Check: yldot, flag difference
Configs: steady, timestep
Families: limiter_d
Blocks: limiter_d: primary te[1], ti[1]
Cells: limiter_d: te[1] (8,1), (8,2), (8,3), (8,4)
 limiter_d: ti[1] (8,1), (8,2), (8,3), (8,4)
Variant blocks: limiter_d bbb.ishosor: te[1], ti[1]
Description: the two rows together. They do not interact within one evaluation: each merged row reads only res*
 arrays, fluxes, plasma quantities and the stored old solution, neither reads the other's yldot, and both read the
 pair's particle rates from resco. They move as in the islbce and islbci blocks, at (8,1..4) in steady and timestep,
 and the bbb.ishosor flag differences of te[1] and ti[1] are those blocks' (ishosor's full-RHS-only averaging of psor,
 psorxr, psorg, psorrg, psorcxg, bbb/pandf_plasma_continuity.m:704-741, read through resco and the psor-dependent
 terms of resee and resei). Judged on the same commit as the islbce and islbci blocks.
```

## 7. Numerical notes

**The `temin` floor** [code, probe] (`round3/floor_*.txt`). `convsr_vo1` sets `te` and `ti` to at least `temin` (0.03
eV). Below the floor `te` no longer depends on its unknown, so a row written in `te` has no derivative to it. Value 3
shares this with the rows of today:

| `te` at or below the floor in | Jacobian with value 2 | Jacobian with value 3 |
|---|---|---|
| `ix_lim` only | column of `te(ix_lim)` is zero | the same |
| both cells | columns of both cells and the `ix_lim+1` copy row are zero | the same |

- **The merged row itself is never a row of zeros**: it keeps its derivatives to the neighbours and densities. The row
  of zeros is the copy row, which values 1, 2 and 3 share.
- **That copy row stops a run today.** With the pair's saved `te` below the floor in both cells, values 1 and 2 stop in
  `sfsetnk` (`Jacobian row = 0`); with `te` and `ti` at the floor, value 2 stops in ILUT (`ierr = -5`, zero row) at
  dtreal 1e-10 and 1e-6. Value 3 will stop the same way.
- **Newton from an iterate put below the floor** (dense prototype, 30 iterations, `te` or `ti` at iy 2): value 2 and
  value 3 both fail in all 12 cases (one cell or both, dt 1e-10, 1e-6, 1e-4). Revision 2's row recovered in 3 of the 6
  one-cell cases because its time term kept a diagonal; that is what the plasma form gives up. With both cells floored
  it failed too (the copy row).
- **So value 3 is not worse than value 2 at the floor**, and no case was found where it fails and value 2 does not. The
  one difference: while `te` sits at the floor the time term leaves a constant residual `(W − W_old)/dt`, so value 3
  needs a smaller time step where value 2 does not react to the step at all.
- **What covers it.** `exmain` rebuilds `yl` from the floored `te` at each call, and nksol limits each iteration's
  change to 40 % (`rlx`) and keeps `te`, `ti` positive (`icnstr`). A limiter pair at 0.03 eV on closed field lines is
  outside the model's use (the reproducer's pair is at 13-94 eV). No row in plasma quantities can restore the
  derivative; a smooth floor in `convsr_vo1` would, for every row (Q-M). V16 checks the table on the built code.

**Jacobian locality: inside the window [code, derived].** The rows read `resee`/`resei`, `resco` of both cells, the
tip faces' fluxes those `res*` already contain, and `te`, `ti`, `ne`, `nit`, `ni` at `ix_lim`; **[rev 5]** at the tip
also what W_e and W_i read (3.1), which every local evaluation fills there (V18). `resee(c)` depends on
columns `c-1..c+1` and rows `iy-1..iy+1`, as `resco(c)`; with `isnonog = 1` the non-orthogonal corner terms can reach
`c-2` (`jacobian-locality.md`, catalogue 1). `bouncon` calls `limiter_patch` for xc in `ix_lim-2..ix_lim+3`, and `resee`
and `resei` are computed on `xc-2..xc+1` (`bbb/pandf.m:224-225`), so every value a perturbed column can change is fresh,
and outside the window it keeps its base value (`bbb/oderhs.m:1214-1216`). The c−2 reach is missed as it is for every
interior `ti` row. limiter_d's stored default locality pattern is empty, so no new miss is expected (V6).

**Stiffness and smoothness.** The rows are linear in the residual arrays, with no threshold apart from the floor above.
The time term's diagonal is −1/dtuse, as a differential row's; the divisions by `ne` and `n_i` are `rscalf`'s.
Prototype: the first step takes 2 iterations (value 2: 10), 24 steps run without a failure, the steady solve takes 7
(value 2: 14). At `iy_lims = 9999` the smallest singular values are the same in every mode (3.4e-3 apart from the
core-potential mode). At `iy_lims = 2` no route gets through (8.1).

**`ishosor = 1`** makes the full-RHS evaluation differ from the Jacobian's; the merged rows inherit this, as every
interior row has it.

**OpenMP RHS (`OMPParallelPandf1 = 1`, `Nxchunks > 1`; both non-default).** A chunk that ends at `xe = ix_lim` reads
`resee(ix_lim+1)` and `resei(ix_lim+1)`, which it never computed: a stale `+threadprivate` value. Value 2 reads a
`feex(ix_lim+1)` without its non-orthogonal part there today. Filed as T415; V9 records it. The OpenMP Jacobian uses
windowed serial ranges and is unaffected.

**Floating point.** `feex(ix_lim)` and the tip add-back cancel to round-off of their size. The time term's difference
of `1.5·n_W·te/ennorm` and `ylodt` carries one or two more roundings than `yl − ylodt`, about 1e-16 of the content.

## 8. Validation plan

### 8.1 What the prototype shows [probe]

T249's reproducer: d_only's deck, `com.islimon = 1`, `ix_lim = 4`, `iy_lims` 9999 (all closed) or 2. The merged rows
are computed in Python from the arrays of the last `pandf(-1,-1)` (`common4.py`; revision 2's form, equal to 3.1 to
round-off) and solved by a dense Newton with nksol-like scaling and step limits. `dt` starts at 1e-10, doubles after a
converged step and halves after a failed one. Modes: e1 = `islbcn`, `islbce`, `islbci` at 1; e2 = `islbcn` 3, the
others 2; e3 = `islbcn` 3 with the merged rows; e3a = e3 without the time term (R2).

| Run | e1 | e2 | e3 | e3a |
|---|---|---|---|---|
| First step, `iy_lims` 9999, dt 1e-10, itermx 30 | 5 it | 10 it | **2 it** | 3 it |
| First step, `iy_lims` 2, itermx 100 | 47 it | 47 it | 47 it | **FAIL** (fmax 5.5e-2, `up[2](4,1)`) |
| 24 steps, `iy_lims` 9999 (to t = 1.678e-3 s) | 0 failed | 0 failed | 0 failed | 0 failed |
| Steady solve after them (dt 1e20) | FAIL (30 it) | OK, 14 it | **OK, 7 it** | OK, 7 it |
| Pair balance \|R\|/(largest term), iy 1-4 | e 0.51-1.33, i 0.31-1.28 (after the steps) | e 0.56-0.995, i 1.00-1.32 | e ≤ 1.6e-8, i ≤ 6.9e-5 | e ≤ 2.2e-9, i ≤ 1.7e-4 |
| Core boundary power at the steady state | — | 0.633 MW | 1.787 MW | 1.787 MW |
| `iy_lims` 2, multi-step | — | 22 steps to 1.46e-5 s, 12 failed; steady FAIL | 18 steps to 2.68e-6 s, 12 failed | — |

- e3 and e3a reach the same steady state (`te` 1.4e-5, `ti` 2.6e-5 relative). e2 and e3 differ by up to 84 % in `te` and
  99 % in `ti`.
- At `iy_lims = 2` e2 and e3 both stall. Corrected after the review of the built code (2026-12-11): e3 here has revision
  2's rows, which stall first because of the tip's work (2.4). Revision 5's rows and value 2 both end at 1.60e-5 s,
  shrink the step alike, and are led by `te(0..4,2)`, the electron energy of the first open flux tube (not by the
  atoms). Acceptance there stays the owner's T249 question.

### 8.2 Acceptance criteria and tests (implementation stage)

Serial and OpenMP builds from the B7 branch after B3 and B6. "The reproducer" is T249's, with `islbcn = 3` and the new
selectors set after `allocate`; "all three" means `islbcn = islbce = islbci = 3`. Every run with an energy selector at
3 has `islbcn = 3`.

| ID | Test | Acceptance |
|---|---|---|
| V1 | Guards off: `serial_check.py` and the yldot PR tier | `RESULT: AGREE`. After 8.3's edits `test_inventory` reports the new sets `missing:` and the changed `=other` reasons until the release. Nothing else fails |
| V2 | Reproducer, `iy_lims` 9999, all three, deck defaults, dtreal 1e-10, ftol 1e-5, one `exmain` | (i) `iterm 1` at itermx 30, for `islbce = islbci` = 2 and 3, **with `bbb.tolilut = 1e-7`** [rev 5] (prototype 2 iterations). (ii) The merged rows' `sfscal` equals, to 1e-12 relative, the one at the same state with `dtreal = 1e20`; every other row's is the same in both. (iii) With `isdtsfscal = 1` and the deck's `tolilut`: `iterm 1` |
| V3 | Reproducer, `iy_lims` 2, all three | itermx 100: `iterm 1` *assumed* (prototype 47 iterations, as with value 2). Reported, not judged, beyond that |
| V4 | `UeRun().converge` (rundt) from dtreal 1e-10 to t_stop 1e-3, all three, **the deck's ILUT with `bbb.tolilut = 1e-7`, at `iy_lims` 9999 (itermx 30) and 4 (itermx 100)** [rev 5]. The itermx is the first step's: `converge` then sets its own 7 | rundt reaches t_stop (time-step cuts allowed and reported). Then a steady solve (dtreal 1e20) converges |
| V5 | Conservation | (i) **The rows.** At a state with `ylodt ≠ yl` (dtreal 1e-6): the merged rows equal an independent Python recomputation of 3.1 from the plasma arrays, `ylodt` and `dtuse`, to 1e-12 of the row's largest term, on limiter_d and the reproducer, for `isflxvar` 0, 1, 2, `isrscalf` 0, 1 and `isupgon(1)` 0, 1; once more on limiter_d with diffusive atoms, set before `allocate` (`isupgon(1) = 0`, `isngon(1) = 1`, `cngtgx(1) = 1`, `ineudif` 2 and 3), which covers `R_g`; start from `round4/rows_r4.py`. (ii) **The pair's discrete balance, built independently.** On every converged step of V4 and at its steady state, per iy, assemble `R_e` from `feex(il-1) − feex(il+1)`, the radial faces (the top one left out at the tip row) and the volume terms read from their arrays (not the `resee` sum), and `V_p·G_e` likewise from `fnix`, `fniy` and the particle sources. Check 2.4's relation: `isflxvar = 0`: `R_e = 1.5·te¹·V_p·G_e + 1.5·ne¹·V_p·(te¹ − te⁰)/dt`; `isflxvar = 1`: `R_e = 1.5·V_p·(ne¹te¹ − ne⁰te⁰)/dt`. Tolerance: the converged row's residual in W, `\|yldot(iv)\|·ne¹·ennorm·V_p/nnorm` (`·ennorm·V_p` for `isflxvar = 1`), plus 1e-10 of the largest term, **plus 2·ε·1.5·n·T·V_p/dtuse** (not at the steady state) [rev 5; ε and n below]. **In the tip row `seec`, `seic` and `wvh` are replaced by the open-face sums below** [rev 5]. Likewise for `ti`. Report, not judge, the `isflxvar = 0` defect `R_e − ΔE_p/dt`, which must equal `1.5·V_p·Δn·ΔT/dt`. Negative control: the relation fails with `islbce = islbci = 2` (prototype: 56-132 % of the largest term). (iii) **Nothing reads the module `yl`.** Call `bbb.pandf(-1, -1, neq, 0., y2, yldot)` with a separate array `y2` (1.01 times `yl` on the `te` and `ti` rows, flag −1) while `bbb.yl` keeps `yl`: the merged rows equal (i)'s recomputation at `y2` |
| V6 | Jacobian | `jac_calc` (via `bbb.jaccapture`) against a centred difference of `pandf(-1,-1)` with the time terms, reproducer at `iy_lims` 9999, 4 [rev 5] and 2: largest scaled difference ≤ 1e-3 of the row maximum, apart from catalogue-1 entries that interior rows show as well. The locality patterns stored for 8.3's sets: no entry above `m_loc` = 100 |
| V7 | Conditioning | Reproducer, dt 1e-10, `iy_lims` 9999: smallest singular value apart from the core-potential mode ≥ 1e-3 (prototype 3.4e-3). \|S dx\| does not grow as 1/dt from 1e-10 to 1e-6 |
| V8 | `isbcwdt` | At a state above the `temin` floor with `ylodt ≠ yl` and the copy rows holding in `ylodt`, dtreal 1e-6, `model_dt` 0 and 1, `isyloext = 0`: each merged row and its `dtuse` are the same with `isbcwdt` 0 and 1, to round-off |
| V9 | OpenMP | Reproducer, all three, 4 threads, `ppp.CheckJac = 1` and `ppp.CheckPandf1 = 1`, `OMPJacMinChunkLen` small: no mismatch beyond the known C2 round-off. `CheckJac` also fails if a row reads the module `yl`: the OpenMP Jacobian perturbs per-thread copies. Then once with `ppp.Nxchunks` chosen so that a chunk ends at `ix_lim`, `CheckPandf1` only: reported, not judged (T415) |
| V10 | yldot sets (8.3) | Stored by B7's regeneration, all **SENSITIVE or EQSET** [rev 5]: `te[1] core` moves in each set with `islbce = 3`, `ti[1] core` in each with `islbci = 3`, besides `islbcn = 3`'s `ni` rows |
| V11 | Regression test | `tests/yldot/test_limiter_setup.py`: the reproducer at `iy_lims` 9999, all three: V2 (i) and (ii), V5 (iii), V8 and V14 |
| V12 | Impact and coverage | `impact.py switch --declaration <spec> --variants all` on the impact commit, the parent of the refusal commit (6): exit 0. `impact.py coverage` at HEAD, after the regeneration: exit 0. At HEAD the guard-on passes stop in `ueinit`, so the counts come from 8.3's stored sets: the tip statements (iy 4), the rescaled and the plain form, both `isupgon(1)` forms, the time term and the `isbcwdt = 1` path. `set_dt_algebraic`'s new statements run in the harness's exmain. (CI's coverage check exits 3 until the regeneration is on the branch.) T400 changes no statement of `get_fnrm` |
| V13 | Tip face closed | **At dtreal 1e-6** [rev 5], at `iy_lims` 2: the merged rows at `iy_lims-1` have no Jacobian entry above 1e-6 of the row's largest in the columns of `(ix_lim..ix_lim+1, iy_lims)`. **In limiter_d (iy 4) the same entries are reported, not judged** [rev 5]. Where the non-orthogonal stencil gives a larger real coupling (T249 measured 1.1e-4 for ions), report it with its source rather than fail |
| V14 | Step rule | After exmain (nksol, `isbcwdt = 0`, dtreal 1e-6, `model_dt = 0`) on the reproducer at `iy_lims` 9999 and 2, and after `get_fnrm(1e-4)` on `tests/yldot/test_get_fnrm_timestep.py`'s annulus: for each selector at 3 its merged rows' `dtuse` is `dtreal` (`dtreal_try`); every other algebraic row's, the copies included, is 1e20. With all selectors at 2, everything is as today |
| V15 | The refusal (3.4) | The cases below, in `tests/yldot/test_bc_selectors.py` |
| V16 | The `temin` floor (7) | Reproducer, `jaccapture` at a state whose `yl` is half the floor in `te`, then `ti`, at iy 2, in `ix_lim`, then in both cells: the zero rows and columns with `islbce = islbci = 3` are those with 2. Seconds to run; no exmain |

**[rev 5] New tests.** Both are in `tests/yldot/test_limiter_setup.py` (V11), as modes of `PAIR_DECK`.

**V17, a closed tip.** The merged `te` and `ti` rows at `iy_lims-1` must not depend on the state above the tip.

1. The reproducer, all three selectors at 3, `iy_lims` 2, `bbb.premeth = 'banded'`. Before `allocate`, set
   `com.isnonog = 0` and `bbb.methg = 33`: no open face then reads the cells above the tip. `start(1e-6, 1e50)`. The
   test relies on the deck's `isflxvar` 0, `isrscalf` 1 and `isupgon(1)` 1.
2. Evaluate `pandf(-1, -1)` at the state, with `yl[neq] = -1` and `yl[neq+1] = 0`, into a separate residual array. Keep
   the two rows, and from the arrays of this evaluation S, the row's largest open-face term in the row's units, for
   each kind: S = max(|fx(il-1) − fx(il+1)|, fluxfacy·|fy(il,iy-1) + fy(il1,iy-1)|)·nnorm/(n·V_p·ennorm), with (fx,
   fy, n) = (feex, feey, ne(il)) or (feix, feiy, nit(il) + cftiexclg·ni(il,,2)), fx at iy = `iy_lims-1`.
3. Change the state at iy = `iy_lims`: in the cells il and il1, `te` × 1.7, `ti` × 0.3, the ions' `ni` × 1.5, the atoms'
   `ni` × 1e4; and add 3e3 m/s to `up` of both species at il-1, il and il1 (`3.e3/vpnorm` in `yl`). Evaluate again.
4. **Pass:** each row changes by at most 1e-10·S. **And the test must bite:** the closed flux
   fluxfacy·(fy(il,iy) + fy(il1,iy)), in the row's units, changes by at least 0.5·S for each kind.

Measured on limiter_d too (`iy_lims` 5, atoms × 10); there it is reported, not a test, because the closed `te` flux
hardly changes.

| \|Δrow\|/S | `te` rev 4 | `te` rev 5 | `ti` rev 4 | `ti` rev 5 |
|---|---|---|---|---|
| **The test** (reproducer, `iy_lims` 2) | 1.45e-1 | 0 | 1.91e2 | 9.9e-14 |
| The same with `isgpye = 1` | 4.39e-1 | 0 | 1.92e2 | 1.7e-13 |
| with `isupgon(1) = 0` (the atoms' step left out) | 1.45e-1 | 0 | 1.28e-1 | 0 |
| with `iy_lims` 4 | 6.4e-2 | 1.1e-16 | 1.18e2 | 1.8e-13 |
| limiter_d | 2.6e-5 | 8.8e-16 | 1.09e-1 | 2.5e-16 |

So the limit is 1000 times the new rows' error, and revision 4's rows fail the test by 1e9 or more. The closed flux changes
by 1.6·S (`te`) and 920·S (`ti`). `oldseec = 1` and `isgpye = 2` pass as well.

**V18, the local evaluation.** limiter_d's deck and state with all three selectors at 3 (`iy_lims` 5), `dtreal` 1e-6,
`ftol` 1e50, one `exmain`, nothing changed. For every xc = 0..nx+1 and yc = 0..ny+1: evaluate `pandf(-1, -1)` into an
array, then `pandf(xc, yc)` into the same array, both with `yl[neq] = 1`. **Pass:** every merged `te` and `ti` row
keeps the full evaluation's value to 1e-9 relative. Measured: 0 at every merged row in all 216 evaluations (and in the
reproducer's 60, `iy_lims` 2 and 4); the prototype that read `wvh` fails with 7.9e-1. The reproducer at `iy_lims` 2
does not see that fault, so V18 uses limiter_d and V6 adds `iy_lims` 4.

*Second part, perturbed* (review S5-m4). The part above finds arrays that a local evaluation zeroes, but not arrays that
it leaves stale. So, for every unknown iv, with h = 1e-6·(|yl(iv)| + 1/suscal(iv)):

1. f: a full `pandf(-1, -1)` with yl(iv) + h. Then a full one at the unperturbed state, to reset the arrays.
2. l: `pandf(igyl(iv,1), igyl(iv,2))` with yl(iv) + h, into a copy of the unperturbed residuals r.
3. **Pass:** in every merged `te` and `ti` row, |f − l|/(h·suscal(iv)) is at most 1e-9 of the row's largest
   |f − r|/(h·suscal(iv)) over all iv.

Measured by the review: 0 in all 1512 columns of limiter_d, and in the reproducer's 420 at `iy_lims` 2. At `iy_lims` 4
the reproducer gives 1.7e-9, `ti` (4,3) against the atoms' `ni` at (2,4): two cells away, so a catalogue-1 entry
[inferred]. That case is not part of V18.

**What V17 and V18 cannot see** (review S5-M1). A wrong W_e or W_i can pass both.

| Test | Catches | Cannot see |
|---|---|---|
| V17 | Too little removed: a row that still depends on the state above the tip | Too much removed: the bottom face's work, the poloidal heating, or any other term that reads nothing above the tip. Q3's choice of velocity. A missing or wrong sin θ term: `isnonog = 0` makes sin θ = 0. A wrong weight, where the weight is 1 in the deck |
| V18 | A row that reads what a local evaluation zeroes or leaves stale | Any wrong W that the full and the local evaluation compute alike |

**What catches both directions: `test_limiter_energy3_rows`**, V5 (i) in the suite
(`tests/yldot/test_limiter_setup.py`). It compares each merged row with a Python recomputation, `energy_row`, so removing
too much fails as removing too little does. With revision 4's formula its `iy_lims` 2 cases fail on revision 5's rows
(the review measured 1957 in the `te` row against a limit of 1e-6), so it was changed:

1. In the tip row, `energy_row` subtracts W_e (`te`) or W_i (`ti`) from its pair sum `r`, and includes |W|·`fs` in
   `scale`.
2. W_e and W_i are built in Python by 3.1's formulas, from the velocities and gradients that the last `pandf` left
   (`vey`, `vygp`, `vyg`, `upi`, `gpey`, `gpiy`), `visy` and the grid (`gx`, `gy`, `gyf`, `vol`, `angfx`, `isxpty`).
   **They must not be read from `seec`, `seic` or `wvh`.** (Python cannot call `limiter_tip_work`: it has no `.v`
   entry.)
3. The sin θ term is included, and the deck's `isnonog = 1` stays, so θ is not 0.
4. The test must bite, as it already requires of the time term: in the tip row W_e, W_i and W_i's sin θ part are each
   above 1000 times the tolerance. W_e is −2.1e5 W and W_i −3.4e5 W there, against a tolerance of about 1e-4 W
   [derived from the probe's `out/rows.txt`].
5. Three more cases at `iy_lims` 2 (`model_dt` 0, `own_y` off): `cftiexclg` 0.5, `fluxfacy` 0.7 and `cfvisy` 0.6
   together; `isxpty` 0; and `isxpty` −1, as in V5 (i) below.

It recomputes 3.1, so it cannot see an error in 3.1 itself. V5 (ii) at the tip can, but it is a probe, not a test of
the suite (review I2-m3); the review read 3.1 against the code's lines and found no difference.

**[rev 5] V5 at the tip row.**

- **(i), the rows.** The recomputation of 3.1 includes W_e and W_i, built in Python from the velocities, gradients,
  viscosity and metric factors (not from the Fortran routine's output), at the approved 1e-12 of the largest term (the
  W's included in "largest"). Cases: the approved `isflxvar` × `isrscalf` × `isupgon(1)`, and at the defaults one at a
  time `isgpye` 1 and 2; `isgpye` 1 with `isupgon(1)` 0; `oldseec` 1; `cvgp` 0; `cvgp` 0 with `isgpye` 1; `cfvgpx(2)`
  0; `cfvgpy(1)`, `cfvgpy(2)`, `cfvcsy(2)` 0.5; `isvhyha` 1; and limiter_d's diffusive atoms. Measured: ≤ 1.8e-16 in
  all 48 × 2 rows; revision 4's rows fail in all but `te` at `cvgp = 0`, `isgpye = 0` (W_e = 0 there).
  **Added after the review (S5-m5):** `cftiexclg`, `fluxfacy` and `cfvisy` 0.5, one at a time, since a wrong
  weight passes where it is 1; and `isxpty` 0 and −1 at the two tip cells, set by hand after `exmain` (the geometry
  fills it, `bbb/geometry.m:1675-1713`), since no case so far reaches those forms [review].
- **(ii), the pair's discrete balance.** As approved in revision 4, (ii) takes `seec`, `seic` and `wvh` as given. So it
  passes revision 4's tip rows, whatever those arrays hold (I1-M2), and fails revision 5's at every step. Instead (owner,
  2026-12-11): at the tip row only, replace the three arrays in each cell c by the sum over its open faces, for the
  deck's switches (`isgpye` 0, `oldseec` 0, `isupgon(1)` 1), with X(f, n) = ave(gx(c), gx(n))·gpix(f,s)/gxf(f), cm =
  ixm1(c), cp = ixp1(c):

  ```
  seec → ½·cvgp·vol·[ vex(c)·ave(gx(c),gx(cp))·gpex(c)/gxf(c) + vex(cm)·ave(gx(c),gx(cm))·gpex(cm)/gxf(cm)
                      + vey(c,iy-1)·g(iy-1) ]
         − fluxfacy·Σ_ions ½·cvgp·vol·[ vygp(c,iy-1)·gpiy(c,iy-1) + v2xgp(c)·X(c,cp) + v2xgp(cm)·X(cm,cm) ]
         − Σ_ions zi²·ni·¼·(frice(c)+frice(cm))·(upe(c)+upe(cm)−upi(c)−upi(cm))·vol/nz2
  seic → Σ_ions ½·cvgp·vol·{ cfvgpx·[ up(c)·rrv(c)·X(c,cp) + up(cm)·rrv(cm)·X(cm,cm) ]
                             + fluxfacy·cfvgpy·[ the same three terms as above ] }
         + ½·cftiexclg·vol·{ cfvgpy(2)·vyg(c,iy-1,1)·gpiy(c,iy-1,2)
                             + cfvgpx(2)·[ uuxg(c,1)·gpix(c,2) + uuxg(cm,1)·gpix(cm,2) ] }
  wvh  → its poloidal part: cfvcsx·cfvisx·cos θ·visx·dx²
  ```

  Measured in the trial (banded, `itermx` 100), tip rows outside the tolerance (with the round-off term):

  | Run | Rows, `te` and `ti` each | Rev 5 | Rev 4 |
  |---|---|---|---|
  | `iy_lims` 2 | 81 (rev 5), 62 (rev 4) | 0, 0 | 62, 62; least error/tolerance 9.3 (`te`), 7.6e4 (`ti`) |
  | `iy_lims` 4 | 74 | 0, 0 | 74, 74; least 4.9e2, 12 |

**[rev 5] Criteria that changed (owner, 2026-12-11).** The table at the head of 8.2 holds the criteria in force; this one
says what each replaced and why. **V2 (i)'s and V4's solver setting and V5 (ii)'s round-off allowance were chosen after
the data:** the runs had failed the approved criterion, and the criterion was then changed. The others were not fitted
to results. The owner decided each change except V4's and V6's `iy_lims` 4 cases, which this spec adds (tightenings).

| ID | Approved in revision 4 | Now | A loosening? | Reason and measurement |
|---|---|---|---|---|
| V2 (i) | The deck's defaults (ILUT, `tolilut` 1e-3), dtreal 1e-10: `iterm 1` at itermx 30 | `tolilut` 1e-7; otherwise as approved, and for `islbce = islbci` = 2 as well as 3. (iii), `isdtsfscal = 1`, keeps the deck's `tolilut` | **Yes, and chosen after the data:** the test failed at the deck's setting (`iterm 4`, 30 iterations). A user with the deck's ILUT at dtreal 1e-10 can still fail | The failure is the preconditioner's: banded takes 3 iterations, and ILUT with `isdtsfscal = 1` takes 2. Over 21 starts that differ by 1e-6, the deck's 1e-3 passes 14 (value 3) and 16 (value 2); 1e-7 passes all, in 3 and 10 iterations. Below 1e-3 it is not monotonic (value 2 passes 7 of 21 at 1e-6, 20 at 3e-7); at 2e-7 and below none of the tested values fails. The fill is not the limit: `lfililut` up to 400 changes nothing, nor does `lenpfac` up to 200 (the deck's 60 is below the 9·`numvar` = 63 that the code uses at least) |
| V4 | rundt to 1e-3 s at `iy_lims` 9999, then the steady solve; no solver named | ILUT with `tolilut` 1e-7, at 9999 (itermx 30), and once more at `iy_lims` 4 (itermx 100) | **`tolilut`: yes, as V2 (i).** `iy_lims` 4: no, an addition, but revision 4's rows pass it too, so it does not guard the tip | With the deck's ILUT the run stops at its first step. With 1e-7, on these rows: 74 exmain, 0 failed at 9999 and at 4; steady solve in 6 and 8 iterations. At `iy_lims` 2 no form reaches 1e-3 s: rev 5 1.60e-5 s, value 2 the same, rev 4 2.44e-6 s |
| V5 (ii) tolerance | The converged row's residual in W plus 1e-10 of the largest term | The same plus 2·ε·1.5·n·T·V_p/dtuse, ε = 2.22e-16, n = ne or nit + cftiexclg·ni(,,2); not at the steady state | **Yes, and its factor was chosen after the data** | I1-m3: the time term is a difference of two contents, each rounded to about ε. Excess over the approved tolerance, in units of ε·content/dt: at most 0.81 in the trial (banded; `iy_lims` 2, 4, 9999), when the factor was chosen; at most 1.00 in V4's runs with `tolilut` 1e-7 (7 of 592 rows at 9999, 8 of 444 at 4). So the factor 2 leaves a margin of 2 |
| V5 (ii) tip | `seec`, `seic`, `wvh` read from their arrays | The open-face sums above | No: a tightening | I1-M2. For the deck's switches only |
| V6 | `iy_lims` 9999 and 2 | And 4 | No: a tightening | `iy_lims` 2 cannot see the `wvh` fault (9.5e3 of the row maximum at 4). Rev 5: merged rows ≤ 9.5e-7 at 2, 4 and 9999 |
| V10 | All SENSITIVE | SENSITIVE or EQSET; the rows must still move | One more verdict passes, but it is not fitted: it removes a contradiction between V10 and 8.3 | I1-m2: `-isupgon0` and `-diffgas` change the equation set (8.3 prescribes it), so the harness must call them EQSET; they are stored and compared all the same |
| V13 | No dt named; limiter_d judged too | dtreal 1e-6; `iy_lims` 2 is judged, limiter_d reported | Tighter at `iy_lims` 2; in limiter_d it can no longer fail | At 1e-10 the 1/dt diagonal hides the coupling. `iy_lims` 2, rev 5: `te` 1.8e-8, `ti` 1.2e-7. **limiter_d, rev 5: `ti` (8,4) 6.8e-2 against 1e-6** [review] (revision 4: 7.7e-2); `te` 9.1e-7. The 6.8e-2 comes from the open faces: their non-orthogonal stencil reads the cells above the tip, and V17's check with `isnonog = 0` gives 2.5e-16 in limiter_d. (`iy_lims` 4, not in V13: `te` 1.2e-7, `ti` 2.6e-6, the same cause [inferred]) |

An earlier draft proposed the banded preconditioner for V2 (i) and V4; the owner kept the deck's ILUT instead.

**V15's cases**, added to `CASES` of `tests/yldot/test_bc_selectors.py` (B3), all in its format (family, selector,
value, settings before `allocate`, expected text):

| Case | Expected |
|---|---|
| limiter_d, `islbce` 3; limiter_d, `islbci` 3 (B3's two cases, text extended) | Stops: `islbce = 3 is not a valid option; allowed: 0, 1, 2, and 3 with islbcn = 3` (`islbci` likewise) |
| limiter_d, `islbci` 3, `islbcn` 1 | Stops, the same text |
| limiter_d, `islbce` 4, `islbcn` 3; limiter_d, `islbci` -1, `islbcn` 3 | Stops: `islbce = 4 …`, `islbci = -1 …` |
| limiter_d, `islbce` 3, `islbcn` 3; limiter_d, `islbci` 3, `islbcn` 3; limiter_d, `islbci` 3, `islbcn` 3 and `islbce` 3 | Runs: each alone, and both |
| limiter_d, `islbce` 3, `isteon` 0; limiter_d, `islbci` 3, `istion` 0; d_only, `islbce` 3 | Runs: the equation, or the limiter, is off |

And one test in the same file, `test_limiter_energy3_restart`: limiter_d with all three selectors at 3 runs; then, in
the same process with `restart = 1`, `islbcn = 2` stops the next `exmain` with the same text; then `islbcn = 3` runs
again.

### 8.3 yldot test plan

- **Overrides** (`tests/yldot/overrides.toml`): `values = [0, 1]` of `["bbb.islbce"]` and `["bbb.islbci"]` stay: a
  single-value 3 would be stored INVALID (the refusal). Only `others` changes: value 3 runs only with `islbcn = 3` (T400)
  and is in the sets `set:limiter-pair3…`; any other value is not a coded option (`chkbcsel`, T122). So the stored
  `=other` entries stay, EXCLUDED, with the new reason. This replaces B7's batching note (new `=3` ids).
- **Sets** (`tests/yldot/combinations.toml`, `families = ["limiter_d"]`), each with `bbb.islbcn = 3`, so that the rows
  are judged in the intended combination:

| Set | Assigns besides `islbcn = 3` | Config | Reaches |
|---|---|---|---|
| `set:limiter-pair3` | `islbce`, `islbci` = 3 | steady | Both rows, rescaled form, tip row (`limiter_tip_work`, in every set) |
| `set:limiter-pair3-te` | `islbce` = 3 | steady | The `te` row alone |
| `set:limiter-pair3-ti` | `islbci` = 3 | steady | The `ti` row alone |
| `set:limiter-pair3-dt` | `islbce`, `islbci` = 3 | timestep | The time term |
| `set:limiter-pair3-bcwdt` | both 3, `isbcwdt` = 1 | timestep | The row without its own time term |
| `set:limiter-pair3-isflxvar1` | both 3, `isflxvar` = 1 | timestep | The plain form, `n_W` = density |
| `set:limiter-pair3-isupgon0` | both 3, `isupgon(1)` = 0, `isupon(2)` = 0 | steady | The `isupgon(1) = 0` form |
| `set:limiter-pair3-diffgas` | both 3, `isupgon(1)` = 0, `isupon(2)` = 0, `isngon(1)` = 1, `cngtgx(1)` = 1 | steady | The ion row's `R_g` (diffusive atoms) |

- **Why `isupon(2) = 0`:** with `isupgon(1) = 0` and the atoms' momentum equation left on, UEDGE never resets their
  `resmo`, which grows with every evaluation (T422), so the harness's two evaluations differ in 128 `up[2]` rows. With
  `isupon(2) = 0` they agree in every row. The T400 rows read no `resmo`.
- **What the reference guard reads.** The overrides' new texts and the edits to `test_bc_selectors.py`,
  `test_limiter_setup.py` and `test_get_fnrm_timestep.py` count as loosened, the sets as changed. So the PR carries
  `Test criteria: changed` and `Test criteria: loosened` and needs the `tests/yldot/**` CODEOWNER's approval (Q-G).
- **Order.** The impact check, then B7's full regeneration of limiter_d (which stores the sets), then coverage at HEAD.

### 8.4 Documentation on the branch

- `boundary-conditions.md` (`AI-layer: code-facts`): in the limiter bullet, after T249's `islbcn = 3` entry, value 3
  of `islbce` and `islbci` (the merged pair's energy rows, their time term and the closed tip face, whose work and
  radial viscous heating `limiter_tip_work` takes out; `jhswitch = 1`'s Joule term kept); in "Values outside an option
  list", their range 0-3 with 3 refused unless `islbcn = 3`; in the time-term paragraph, `set_dt_algebraic`'s two new
  exceptions. `physics-models.md`: the row of section 1.
- **No compat entry:** no default, type or name changes, and no input that ran stops, since T122 refuses `islbce = 3`
  and `islbci = 3` with the limiter on already (C0281); C0281 itself stays as published. `Models removed: none`.

### 8.5 Expected scalings and limits

- **No radial gradients, no sources:** `R_e = 0` reduces to value 2's row.
- **dtreal → ∞:** the time term vanishes; the row is R2's `0 = P`, with 8.1's steady state.
- **Volumes:** doubling one cell's volume at fixed fluxes changes the row's normalisation, not the zero of `R_e`.

### 8.6 Not covered

- `islbcg = 3` (T419, Appendix A); `islbcp` (deferred); `islbcu`; the open-field-line limiter rows (`iy ≥ iy_lims`).
- `tg`: `ueinit` refuses `istgon` with the limiter.
- A sheath condition on the tip face (Q-F), and the Monte-Carlo terms there (Q-J).
- The mismatch between `bbb.bouncon`'s `.v` declaration and its Fortran routine (T420).

## 9. Open questions and risks

**Decided by the owner, 2026-12-10:**

- **Kind:** change to existing physics.
- **Q-A: (b).** `islbcg = 3` is deferred to T419.
- **Q-C: refuse.** `islbce = 3` or `islbci = 3` with `islbcn ≠ 3` stops with an error (3.4).
- **Q-D:** with `jhswitch = 1` the tip face's Joule heating is kept; the `.v` text says so.
- **Q-F:** the tip face stays closed for energy, consistent with T249.
- **Q-K:** no `yl` argument and no signature change: "All yl terms should be decomposed into plasma quantities that are
  accessible" (3.1; its consequence at the `temin` floor is in 7).
- **Q-L:** the default `isflxvar = 0` row stays as specified, like the interior cells. T421 investigates the interior
  cells' leftover `1.5·Δn·ΔT`.

**Settled by the coordinator as recommended:** Q-B (the OpenMP RHS chunk boundary is T415's; V9 records it), Q-E (one
guard per selector), Q-G (the CODEOWNER approves the test criteria at the PR), Q-H (B7 extends the range checks of
`islbce` and `islbci`, B6 `islbcn`'s), Q-I (the old content is the `ix_lim` cell's, as T249's Q8), Q-J (the Monte-Carlo
terms at the tip accepted) and Q-M (the copy rows at the `temin` floor: a separate low-priority ticket for a smooth floor
in `convsr_vo1`).

**Decided by the owner, Q-N (2026-12-10):** the impact check runs on the commit just before the refusal (6), not on the
final code; extending `impact.py` first (T411) was the alternative. (Revision 4: nothing is open.)

**[rev 5] Decided by the owner, 2026-12-11.** Nothing is open.

| # | Question | Answer |
|---|---|---|
| **Q1** | The closed tip's work and viscous heating: **A** leave and document; **B** take them out of the merged rows; **C** the same in `calc_srcmod` and the `wvh` loop | **B**: revision 5 is adopted |
| **Q2** | The tip row's radial viscous heating: drop all of it, or keep the bottom face's half? | Drop all of the radial part and keep the poloidal part (3.1, choice 1) |
| **Q3** | `bbb/pandf_plasma_continuity.m:876-877` multiplies the lower face's `gpey` by the *upper* face's `vey(ix,iy)`; intended? (183178bd, 2023-09-22) And may the tip row use the lower face's own `vey`? | The tip row uses the lower face's own `vey` (3.1, choice 2). The code line is ticket T435 |
| **Q4** | `bbb/pandf_plasma_energy.m:1154-1155` divides the Joule heating by 1 + cfwjdotelim·(te/tebg)^iteb with `te` in J and `tebg` in eV, so `jhswitch = 1` gives almost none; intended? | Ticket T436. It bears on Q-D only: the kept tip term is nil today |
| **Q5** | V2 (i)'s and V4's solver (8.2) | The deck's ILUT stays, with `tolilut` 1e-7 (not the banded preconditioner); V2 (i) is otherwise as approved; the `isdtsfscal = 1` cases keep the deck's `tolilut` |
| **Q6** | `isgpye = 2`: `calc_srcmod` never assigns t2, so `seic` gets an undefined value; intended? | Ticket T437; meanwhile W_i has no ion term there, as built |
| **Q7** | V10's wording, and V13's dtreal | "SENSITIVE or EQSET"; V13 at dtreal 1e-6, judging `iy_lims` 2 only and reporting limiter_d |
| **Q8** | V5 (ii)'s tip form and round-off term | The open-face sums, and 2·ε·content/dt |

**Risks:**

- limiter_d's stored state is not converged (T15): section 6's numbers are sizes, not balances.
- Catalogue-1 locality (7); V6 checks it.
- **[rev 5]** Not verified on the revision 5 form: the OpenMP RHS (V9's `CheckPandf1` half fails on the base code as well)
  and the Monte-Carlo terms. No converged steady state with a real tip gradient exists for any form.
- **[rev 5]** At `iy_lims` 2 the reproducer still stops at 1.6e-5 s, as with value 2 (8.1).
- **[rev 5]** With `isflxvar = 1` every form stalls early on the reproducer with a tip [review]: at `iy_lims` 2 the first
  step fails; at 4 revision 5 reaches 1.3e-5 s, revision 4 1.27e-5 s and value 2 1.6e-6 s.

## 10. References

- S. I. Braginskii, "Transport processes in a plasma", in *Reviews of Plasma Physics*, Vol. 1, ed. M. A. Leontovich,
  Consultants Bureau, New York, 1965, pp. 205-311. The conservative form of the energy equations only (chapter-level;
  equation numbers not re-checked).
- T. D. Rognlien, J. L. Milovich, M. E. Rensink and G. D. Porter, "A fully implicit, time dependent 2-D fluid code for
  modeling tokamak edge plasmas", J. Nucl. Mater. 196-198 (1992) 347-351, doi:10.1016/S0022-3115(06)80058-9. UEDGE's
  finite-volume, fully implicit Newton-Krylov formulation (as cited in T249).
- S. V. Patankar, *Numerical Heat Transfer and Fluid Flow*, Hemisphere, 1980. Ch. 3: one face flux shared by both
  neighbouring volumes, so the internal face cancels in a merged volume (chapter-level).
- K. E. Brenan, S. L. Campbell and L. R. Petzold, *Numerical Solution of Initial-Value Problems in
  Differential-Algebraic Equations*, SIAM Classics in Applied Mathematics 14, 1996, ISBN 0-89871-353-6. Ch. 3, the
  index of a DAE (chapter-level; R2).
- E. Hairer and G. Wanner, *Solving Ordinary Differential Equations II*, 2nd rev. ed., Springer, 1996,
  doi:10.1007/978-3-642-05221-7. Ch. VII (chapter-level; R2).
- J. J. Quirk, "An alternative to unstructured grids for computing gas dynamic flows around arbitrarily complex
  two-dimensional bodies", Computers & Fluids 23 (1994) 125-142, doi:10.1016/0045-7930(94)90031-0. Cell merging as a
  precedent, by analogy (as cited in T249).
- T249's spec (revision 3; T107-B6 worktree), sections 2.4, 2.5, 3.2 and 8.2.

No published benchmark for a merged limiter pair in UEDGE or a comparable edge code was found. The validation is
analytic (8.5) and by conservation (V5).

## Appendix A. The deferred gas row (`islbcg = 3`, T419)

For every `igsp = g` with `isngonxy` = 1 in both cells, with `w = cfneutdiv·cfneutdiv_fng` and `iv = idxg(il,iy,g)`:

```
R_g       = resng(il,iy,g) + resng(il1,iy,g) + δ·w·fluxfacy·(fngy(il,iy,g) + fngy(il1,iy,g))        [s^-1]
yldot(iv) = [ R_g/V_p − (ng(il,iy,g) − ng_old)/dtuse(iv) ]/n0g(g);  ng_old = ylodt(iv)·n0g(g), or exp(ylodt(iv))
            for ineudif = 3; the time term under 3.1's conditions; no rescale; the copy row unchanged
```

The follow-up needs (a) `set_dt_algebraic`'s exception for `idxg(ix_lim,iy,g)`, the `.v` line and `chkbcsel`'s `islbcg`
check; (b) a limiter case that evolves diffusive gas, since limiter_d has none: d_mols's deck with the limiter on gives
a non-zero `resng` but takes no time step from its stored state, and d_only with diffusive atoms is not repeatable; and
(c) `impact.py`'s `block_problems` checking `Blocks` labels against an EQSET base's layout, since `ng[1]` exists only in
limiter_d's `bbb.isngon` variant. Details: `round3/spec_rev2.md`, Q-A.

## Parse record

Run on 2026-12-10 (round 4) in the T107-B6 worktree (limiter_d at yldot-data-v47) and the T107-B3 worktree (at
yldot-data-v56); output in `../uedge-wt/data/T400/spec/round4/parse.txt`. No guard stand-ins are needed: the guards are
values of existing selectors.

```
$ python tests/yldot/tools/impact.py parse docs/physics_specs/T400-limiter-pair-energy-gas-balance.md
…: Guard bbb.islbce=3; Check yldot, flag difference; Configs steady, timestep; Families limiter_d
…: Guard bbb.islbci=3; Check yldot, flag difference; Configs steady, timestep; Families limiter_d
…: Guard all; Check yldot, flag difference; Configs steady, timestep; Families limiter_d
3 block(s) valid
exit 0
```

Blocks sha256 (`sed -n '/^```impact[[:space:]]*$/,/^```[[:space:]]*$/p' <spec> | shasum -a 256`):
`828a12b3ffe91988d20b2ed1c389f9b95b584e52d9b05e3c0985ce783e10689b`.

## Reviews

### Rounds 1 to 3

| Round | Verdict | Findings and response |
|---|---|---|
| 1 (2026-12-08) | REVISE, 0/5/6 | All resolved or moot; the table is in `round4/spec_rev3.md`. S1-M2 (the source of `yl(iv)`) is superseded: the rows read no `yl`. S1-M4 and S1-M5 left with the gas row (T419). S1-m6 (`islbcn = 0`) is moot: refused |
| 2 (2026-12-08) | APPROVE, 0/0/1 | R2-m1 (`get_packages.py` special-cases `bouncon`): not relevant, since no signature changes |
| 3 (2026-12-10) | APPROVE, 0/0/2 | L3-m1 and L3-m2: see round 4 |

### Revision, round 3 (2026-12-10)

The owner's answers on the kind, Q-A, Q-F and Q-K: the gas row, its declaration and its tests removed (Appendix A keeps
the equations); the rows written in plasma quantities, with no `yl` argument; the `temin` floor assessed (7, V16).

### Revision, round 4 (2026-12-10)

The owner's answers on Q-C, Q-D and Q-L, and the response to review round 3:

- **Q-C, the refusal:** new 3.4; V15 and 8.3 rewritten (no `=3` entries, sets with `islbcn = 3`); the uses of
  `islbcn ≠ 3` removed (2.4, 3.3, the old V15); the flip order is now binding (5). Section 6 says how the impact check
  runs (Q-N), and each `Description` has one more sentence, so the digest changes; every other line of the three
  blocks is unchanged. Re-measured with `islbcn = 3`: the same rows and flag differences.
- **Q-D:** the `.v` text (3.3). **Q-L:** no change; T421.
- **L3-m1:** fixed (3.1, V5 (i)). The diffusive-atom branch was compared with UEDGE's own rows on limiter_d, with
  `ineudif` 2 and 3: equal to 3.7e-16. `ineudif = 3` needs no special case: the `ng` row that `rscalf` reads holds the
  physical rate `resng/(vol·n0g)` there too, so the spec's `R_g` is the same quantity.
- **L3-m2:** every question that touches a row or a `Description` is decided (9).
- New: 8.4 (documentation); the Reviews section shortened.

### Round 4 (2026-12-10)

`uedge-reviewer`, verification: APPROVE, 0/0/3. R4-m1: 8.3's reason for having no `R_g` set was wrong (T422); the set is
added. R4-m2: the `Description` sentences reworded. R4-m3: the impact commit is now an ancestor on the branch (6).

### Revision, round 5 (2026-12-11)

Written as a draft while the owner was away, tried on a separate branch, and adopted by the owner the same day (9). The
frozen declaration is unchanged (blocks sha256 828a12b3…, the Parse record's). It answers the implementation review,
round 1:

| Finding | What revision 5 does |
|---|---|
| I1-B1 (the closed tip still does work) | Option B: 2.4, 3.1 (W_e, W_i), 3.3 (`limiter_tip_work`), 6 (order of work, `Description` phrases). Owner: Q1, Q2, Q3, Q6, decided as built |
| I1-M2 (no test sees it) | V17, V18 and V5's companions (8.2) |
| I1-B2 (V2 (i) red) | The draft proposed the banded preconditioner; the owner chose ILUT with `tolilut` 1e-7 (8.2, Q5) |
| I1-m2 (V10) | New wording (8.2, Q7) |
| I1-m3 (V5 (ii)'s round-off) | New term (8.2, Q8) |

**Differences from the proposal:** the rows read `visy` instead of `wvh`, whose use made the Jacobian wrong (3.3);
`isgpye = 2` removes the term from W_e only (3.1); the atoms' viscous weight is the code's `zi = 0 and s = iigsp`;
V17's scale S is the open-face fluxes alone, so its numbers differ from the proposal's.

**Probes** (serial build, native): `../uedge-wt/data/T107-B7/b7rev5/`, files `patch5.py`, `patch5b.py`, `tipwork.py`,
`v17.py`, `win.py`, `rows5.py`, `base5.py`, `probes/v5ii.py`, `probes/v6_jac.py`, `out/`.

### Review of revision 5, round 1 (2026-12-11)

`uedge-reviewer`, `review-spec5-1.md`: **REVISE, 0/2/7**. It found the physics, the equations and the Jacobian claim
right. The answer changes text only: the rows, W_e, W_i, the subroutine and the three `impact` blocks are as they were,
and nothing was run.

| Finding | Disposition |
|---|---|
| S5-M1 (the suite's tests can be met by a wrong W; one goes red unmentioned) | Fixed, 8.2: what V17 and V18 cannot see; `energy_row` gets W_e and W_i, built independently, with the sin θ term; its four `iy_lims` 2 cases are red until then |
| S5-M2 (V13 in limiter_d) | Fixed, 8.2's V13 row: 6.8e-2, its cause, and that V13 then judges `iy_lims` 2 only |
| S5-m1 (`nusp`) | Fixed, 3.1, Switches |
| S5-m2 (drift heating) | Fixed, 2.4. The review's `bbb/pandf_plasma_energy.m:1083-1093` is the `isupgon(1) = 0` branch, which has no radial velocity; the term is at 1058-1082. The dissociation terms also need `cfnidhdis`, default 0 |
| S5-m3 (choice 1's reason) | Stated as an inconsistency in 3.1; the owner then decided Q2 |
| S5-m4 (V18 perturbs nothing) | Fixed: V18 has a second, perturbed part |
| S5-m5 (V5 (i)'s cases) | Fixed: `cftiexclg`, `fluxfacy`, `cfvisy` and `isxpty` added; 3.3 says what coverage does not show |
| S5-m6 ("seven of eight sets") | Fixed, 6: all eight |
| S5-m7 ("incomplete") | Fixed, 6: "false". The blocks are not declared again |

**Not taken:** the review's simpler form, one line in the `wvh` loop. It is not a finding. It would change `wvh` itself,
against the frozen "no module array", and add a test to that loop in every run.

**Also changed:** 3.3 and 9 now say that the review's OpenMP build gave identical serial and parallel Jacobians.

### Implementation review, round 2 (2026-12-11)

`uedge-reviewer`, on the trial of revision 5 (55d2310c): REVISE, 1/1/4, no finding on the Fortran. I2-B1 (V2 (i) red):
Q5. I2-M1 (the PR text): the PR description. I2-m1 (what leads at `iy_lims` 2): corrected in 2.4, 7 and 8.1. I2-m2
(value 2's half of V2 (i) is luck too): Q5. I2-m3 (V5 (ii) at the tip is only a probe): said in 8.2 and the PR. I2-m4
(documentation): done on the branch.
