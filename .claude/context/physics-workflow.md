# Adding physics — derive → implement → review (YOLO edition)

YOLO edition (tracker epic T455): lightened from the guarded line's module at `fd5734c8`. On the YOLO line there is
no approved spec before Fortran, no impact declaration, no default-off guard requirement and no yldot suite; the
guarded pipeline's spec, freeze, impact, coverage, regeneration and flip steps are left out.

New physics (transport terms, atomic/molecular processes, BCs, sources, closures, neutral/impurity models) uses the
agents in `.claude/agents/` (each has a YOLO mode section):

1. **`uedge-physics`** — researches the literature and derives the equations in UEDGE's formulation and units. On
   this line it writes a **derivation note** (equations, units, sources, the switches and routines touched, what a
   reconvergence should show) into the ticket's findings, `docs/T455-create-a-yolo-branch/yolo/findings/T<N>.md` in
   the tracker checkout, so that the guarded line can later turn it into a `docs/physics_specs/` spec. Does not touch
   Fortran.
2. **`uedge-implementer`** — implements the note in `.m`/`.v`, builds (serial, and OpenMP when the `pandf` tree,
   `ppp/` or `.v` changed), runs the smoke test and reconverges a case with `tools/yolo/`. Does not change the
   physics; returns questions instead.
3. **`uedge-reviewer`** — one pass in YOLO mode on the implementation (and on the note when the physics is new):
   correctness, units, signs, MPPL traps, threadprivate state, the Jacobian window, the evidence of the `Checked:`
   trailer.

`.claude/context/physics-models.md` is the index of implemented models. Read it before deriving anything. The
implementer updates it in the same commit as the code.

## Where things go

| Change | Location |
|---|---|
| Ion continuity sources/fluxes | `bbb/pandf_plasma_continuity.m` |
| Parallel momentum, friction, viscosity | `bbb/pandf_plasma_momentum.m` |
| Te/Ti equations, heat fluxes, equipartition, radiation | `bbb/pandf_plasma_energy.m` |
| Neutral gas density/energy | `bbb/pandf_gas_continuity.m`, `bbb/pandf_gas_energy.m` |
| Potential, currents, drifts | `bbb/pandf_potencur.m`, `calc_driftterms` |
| Boundary conditions | `bbb/pandf_boundary.m` (`bouncon`) |
| Anomalous transport models | `bbb/turbulence.m`, `calc_plasma_diffusivities` |
| Hydrogenic rates | `aph/`; impurity rates/sputtering → `api/` |
| New switches/coefficients | `bbb/bbb.v` in the matching group (`UEpar`, `Coefeq`, `Bcond`, …) |

## Implementation conventions

- Gate each separable new term with a switch (`is<name>on`) or multiplier (`cf<name>`). A new model defaults to the
  old behaviour; a bug fix may change a default, and its findings say which and why.
- Respect existing switch semantics (`isnion`, `isupon`, `isteon`, `istion`, `isngon`, `istgon`, `isphion`) and
  `meth*` differencing choices.
- SI units except temperatures, which are stored in **Joules** internally (`te`, `ti` in J; `ev` conversion factor).
  Check neighbours before assuming.
- Read `openmp-jacobian.md` before writing anything inside the `pandf` tree.
- Check: with the feature off, the RHS at a fixed state is unchanged to round-off; with it on, the case reconverges
  (`tools/yolo/`), and `UeBalance().balancee()` (`src/uedge/balance.py`) shows the particle and power balance; with OpenMP, the
  serial and OpenMP builds agree on the RHS to round-off.
