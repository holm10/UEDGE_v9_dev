"""Case registry of the YOLO convergence tools (T463, epic T455 F5).

Every case's data (deck, grid, EFIT files, saved state) lives OUTSIDE the repository, under DATA_ROOT/cases/<name>/.
Rate tables are never copied: a deck points at the directory where the tables already live on this machine.
Nothing in this file is case data; it only names paths.

A case entry:
  name      registry key
  dir       directory holding the deck and its input files; each run links them into a fresh run directory
  deck      deck file in `dir`: set-up only (it calls bbb.allocate() but no exmain and no hdf5_restore)
  state     saved state restored after the deck (None: the deck sets initial profiles itself, `seed = "profiles"`)
  seed      "state" (restore `state`) or "profiles" (the deck's own initial profiles, no restore)
  origin    where the deck and the state come from
  rates     where its rate tables are read from (never in a repository)
  ramp      the T424 ramp benchmark step for this case: list of (python expression to exec after restore), or []
  td        optional: python statements run before each time-dependent (rundt) rung, e.g. bbb.isbcwdt = 1
  status    "ready" or "placeholder"

Use from Python: `from cases import CASES, get`; from the shell: `python tools/yolo/cases.py` lists them and checks
that their files exist.
"""
import os
import sys

# Case data lives outside the repository: $YOLO_DATA_ROOT, or <parent of this worktree>/data/T455
# (../uedge-wt/data/T455 for the worktree ../uedge-wt/yolo).
DATA_ROOT = os.environ.get("YOLO_DATA_ROOT") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "data", "T455")
CASES_ROOT = os.path.join(DATA_ROOT, "cases")

CASES = {
    "owner": dict(
        dir=os.path.join(CASES_ROOT, "owner"),
        deck="input.py",
        state="state.h5",
        seed="state",
        origin="the owner's example case (deck, grid, converged state); to be supplied before yolo/v1.0-bugfix "
               "(epic T455 Assumptions). Until then the stand-in below is the baseline case.",
        rates="to be named when the case arrives",
        ramp=[],
        status="placeholder",
    ),
    "standin_dnull_imp2": dict(
        dir=os.path.join(CASES_ROOT, "standin_dnull_imp2"),
        deck="input.py",
        state="reference_state.h5",
        seed="state",
        origin="yldot owner family dnull_imp2 (82x44 double null, D + D0 + force-balance C, drifts and potential on, "
               "neq 27048): input.py at fd5734c8 (= yolo/v0.0-base), reference_state.h5/gridue.hdf5/inputs.h5 of "
               "release yldot-data-v21 (the owner's fwdB.hdf5, round-trip fixed point). The deck's rate paths point "
               "at the real local tables (fmax 1.9e-9 with them; with the synthetic yldot tables the state is not "
               "converged, fmax 1.45).",
        rates="aph.aphdir = <local rate directory>/aph (ehr2.dat); com.coronalimpfname = "
              "<main checkout>/.claude/work/AIUE-91/data/mist_c.dat (the case's own "
              "mist.dat, sha256 82a79755...)",
        ramp=["bbb.pcoree *= 1.2", "bbb.pcorei *= 1.2"],
        status="ready",
    ),
    "d3dHsm": dict(
        dir=os.path.join(CASES_ROOT, "d3dHsm"),
        deck="input.py",
        state="d3dHsm.h5",
        seed="state",
        origin="pyexamples/d3dHsmNew/rd_d3dHsm_in.py (DIII-D single null from EFIT aeqdsk/neqdsk, 16x8, analytic "
               "rates) up to its restore block; state d3dHsm.h5 of pyexamples/d3dHsmNew (pyexamples/d3dHsm has the "
               "same deck and EFIT files but no state).",
        rates="none (com.istabon = 0, analytic)",
        ramp=["bbb.ncore[0] *= 1.2"],
        status="ready",
    ),
    "box2": dict(
        dir=os.path.join(CASES_ROOT, "box2"),
        deck="input.py",
        state=None,
        seed="profiles",
        origin="pyexamples/box2/box2_in.py (slab, generated grid, analytic rates, inertial atoms) plus runcase.py's "
               "flat initial profiles; no saved state exists, so the first (prepare) run converges it from profiles.",
        rates="none (com.istabon = 0, analytic)",
        ramp=["bbb.pcoree *= 1.2", "bbb.pcorei *= 1.2"],
        td=["bbb.isbcwdt = 1"],  # runcase.py's time-dependent set-up
        status="ready",
    ),
    "input_example": dict(
        dir=os.path.join(CASES_ROOT, "input_example"),
        deck="input.py",
        state="solution.h5",
        seed="state",
        origin="pyexamples/input_example (single null from gridue, D only with inertial atoms, potential on); "
               "input.py with its hdf5_restore removed; state solution.h5.",
        rates="com.istabon = 7 (Campbell polynomial fits, no table read)",
        ramp=["bbb.ncore[0] *= 1.2"],
        status="ready",
    ),
    "limiter_d": dict(
        dir=os.path.join(CASES_ROOT, "limiter_d"),
        deck="input.py",
        state="base_state.h5",
        seed="state",
        origin="yldot family limiter_d of the guarded line (tests/yldot/families/limiter_d at v9-develop 6501d636: "
               "d_only's deck on a circular toroidal annulus, mhdgeo = 2, gengrid = 0 with its gridue, com.islimon = 1 "
               "at ix_lim = 8, iy_lims = 5; nx 16, ny 10, neq 1512; core rows iy 0..4 closed in ix). input.py with its "
               "rate paths made absolute; base_state.h5 (also reference_state.h5) is UEDGE's restart = 0 profile, "
               "not converged on purpose. The W2 case (T469): the only registry case with a closed core and a "
               "limiter; the four baseline cases are negative controls for limiter and periodic-core edits.",
        rates="aph.aphdir, api.apidir = <main checkout>/tests/yldot/data (synthetic ehr1.dat, mist_c.synthetic; "
              "the default reads none)",
        ramp=[],
        status="ready",
    ),
}

# The snowflake cases of tracker epic T294 (W3, T470): the guarded yldot owner families sf105_imp6 (T21), sf75_imp6
# (T237) and the INGRID families sf15_imp6, sf15a_imp6, sf165_imp6, sf45_imp6, sf75i_imp6 (T300). Decks of the guarded
# line at 7e9ad239 (tests/yldot/families/<f>/input.py) with the rate paths made absolute; grid, inputs.h5 and
# reference_state.h5 copied from the yldot data releases (v50: sf105, v51: sf75, v49: INGRID). None of the states is
# converged (fmax ~1.5 with the synthetic tables, accepted by the owner): use them for start-state yldot comparisons and
# jaccheck, not for reconverge.
_SF_RATES = ("aph.aphdir, api.apidir = <main checkout>/tests/yldot/data (synthetic tables, NOT actual data; "
             "com.mcfilename[0] = C_rates.synthetic)")
for _f, _orig in [
        ("sf105_imp6", "snowflake105, 69x28, nxpt 2, D + D0 + C 1+..6+, drifts and potential (iphibcc 3, isnewpot 1), "
                       "iflcore 1, isfniycbozero[0] 1, neq 29820; gridue.hdf5 + inputs.h5 of yldot-data-v50"),
        ("sf75_imp6", "sf105_imp6's deck and grid with each mesh half reversed in ix and z mirrored, run as "
                      "snowflake75 (T238 D1); yldot-data-v51"),
        ("sf15_imp6", "INGRID SF15 grid 56x12 (T238 i_gE15_n64), text gridue, com.epslon 1e-3; yldot-data-v49"),
        ("sf15a_imp6", "INGRID SF15 grid 56x12, second equilibrium (T300), text gridue, com.epslon 1e-3; "
                       "yldot-data-v49"),
        ("sf165_imp6", "INGRID SF165 grid 56x12 (T300), text gridue, com.epslon 1e-3; yldot-data-v49"),
        ("sf45_imp6", "INGRID SF45 grid 56x12 (T300), text gridue, com.epslon 1e-3; yldot-data-v49"),
        ("sf75i_imp6", "INGRID SF75 grid 56x12 (T300), text gridue, com.epslon 1e-3; yldot-data-v49")]:
    CASES[_f] = dict(
        dir=os.path.join(CASES_ROOT, _f),
        deck="input.py",
        state="reference_state.h5",
        seed="state",
        origin="yldot owner family " + _f + " (guarded tests/yldot/families at 7e9ad239): " + _orig +
               ". Not converged (fmax ~1.5, accepted by the owner).",
        rates=_SF_RATES,
        ramp=["bbb.pcoree *= 1.2", "bbb.pcorei *= 1.2"],
        status="ready",
    )

# T476 coverage cases: decks that switch on what the baseline cases do not exercise (balance pairs, T464-2) and the
# deferred variant checks (T444-1 ineudif = 3, T398-1 isimpon >= 5, T409-1 right half slab and isudsym = 1). Family
# cases: the guarded yldot family's deck at 7e9ad239 with the rate paths made absolute (the synthetic tables of the
# main checkout's tests/yldot/data, read in place, NOT actual data), its grid, inputs.h5 and reference_state.h5 copied;
# their reference states are not converged with the synthetic tables: `reconverge.py prepare` converges them. Variant
# cases: a deck that runs the parent case's deck and then sets the variant's switches (the parent's files linked).
# Made by data/T455/T476/tools/mk_cases.py. Their time steps (rundt) include the boundary rows (isbcwdt = 1): with
# isbcwdt = 0 the first step of d_only_tg from its reference state does not converge even at dtreal = 1e-12.
_T476_RATES = "aph.aphdir, api.apidir = <main checkout>/tests/yldot/data (synthetic tables, NOT actual data)"
for _f, _orig, _seed in [
        ("d_c", "16x8 DIII-D single null, D + D0 + C 1+..6+ (isimpon 6, force balance), impurity gas, isnicore(8) = 3, "
                "isnonog 1, neq 2340", "reference_state.h5"),
        ("d_mols_tg", "8x4 single null, D + inertial D0 + D2 molecules (ishymol 1), tg of atoms and molecules "
                      "(istgon 1, cftiexclg 0), potential on, neq 600", "reference_state.h5"),
        ("d_only_tg", "8x4 single null, D + inertial D0, atom tg (istgon(1) 1, cftiexclg 0), potential on, neq 480",
         "reference_state.h5"),
        ("d_only", "8x4 single null, D + inertial D0, potential on, neq 420 (input_example's sibling)",
         "reference_state.h5"),
        ("slab_fixlb2", "left half slab (isfixlb 2, symmetry at ix = 0), one core row, iflcore 1, neq 4522",
         "reference_state.h5"),
        ("slab_fixrb2", "slab_fixlb2 mirrored: right half slab (isfixrb 2, symmetry at ix = nx+1), R0 = 10 m, "
                        "iflcore 1, neq 4522", "reference_state.h5"),
        ("slab_fixrb1", "slab_fixlb1 mirrored: isfixrb 1 (fixed values at ix = nx+1), no core, R0 = 100 m, neq 4284",
         "reference_state.h5"),
        ("dnbot_d", "bottom half of a double null with up-down symmetry (com.isudsym 1), D only, neq 18216",
         "reference_state.h5")]:
    CASES[_f] = dict(dir=os.path.join(CASES_ROOT, _f), deck="input.py", state=_seed, seed="state",
                     origin="yldot family " + _f + " (guarded tests/yldot/families at 7e9ad239): " + _orig + " (T476)",
                     rates=_T476_RATES, ramp=[], td=["bbb.isbcwdt = 1"], status="ready")
# input_example_jh1, input_example_jh2 (jhswitch = 1, 2) are gone: the Joule-heating option is removed (T464-12)
for _v, _p, _what in [
        ("d_only_tg_cfx1", "d_only_tg", "cftiexclg = 1 with the atom tg equation (T464-1)"),
        ("d_only_tg_cfx05", "d_only_tg", "cftiexclg = 0.5 with the atom tg equation (T464-1)"),
        ("input_example_ineudif3", "input_example", "ineudif = 3 (T444-1)"),
        ("input_example_ineudif3_nolim", "input_example", "ineudif = 3, flalfgxy = 1e20: flngxy unlimited, the "
                                                          "pre-T444 behaviour (T444-1)"),
        ("input_example_gpye1", "input_example", "isgpye = 1 (old B2 -vy dp/dy), isfoldan = 0 (the fold needs "
                                                 "isgpye = 0, T464-17)"),
        ("input_example_gpye2", "input_example", "isgpye = 2 (Knoll's -vy dp/dy), isfoldan = 0 (the fold needs "
                                                 "isgpye = 0, T464-17)"),
        ("box2_eesorave", "box2", "iseesorave = 1 (cell-averaged atomic sources)"),
        ("d_mols_tg_cfx05", "d_mols_tg", "cftiexclg = 0.5 with molecules and the atom tg equation (T464-1)"),
        ("d_mols_tg_neudifo", "d_mols_tg", "ineudif = 0: the old gas model neudifo with molecules"),
        ("d_c_impg", "d_c", "cftiimpg = 1 (ion cooling on the impurity gas) with the impurity gas tg evolved "
                            "(istgon(2) = 1, istgcon(2) = 0)"),
        ("d_c_recyccimp", "d_c", "isrecyccimp = 1: the carbon gas entering the core returns as C6+ (isnicore 3, T398)"),
        ("d3dHsm_eesorave", "d3dHsm", "iseesorave = 1 (cell-averaged atomic sources)"),
        ("dnbot_d_eesorave", "dnbot_d", "iseesorave = 1 on the up-down symmetric (isudsym = 1) double null: the "
                                        "midplane guard columns nxc, nxc+1 (T476)"),
        ("limiter_d_eesorave", "limiter_d", "iseesorave = 1 with the limiter guard columns ix_lim, ix_lim+1 (T476)"),
        ("standin_dnull_imp2_eesorave", "standin_dnull_imp2", "iseesorave = 1 on the double null: interior plate "
                                                              "guard columns ixrb(1)+1, ixlb(2) (T476)")]:
    _pc = CASES[_p]
    CASES[_v] = dict(dir=os.path.join(CASES_ROOT, _v), deck="input.py", state=_pc["state"], seed=_pc["seed"],
                     origin="variant of " + _p + ": " + _what + " (T476)", rates=_pc["rates"], ramp=[],
                     td=_pc.get("td") or ["bbb.isbcwdt = 1"], status="ready")

# T464-22b probe: <parent>_g<isgpye>_f<isfoldan>, decks in data/T455/T464-22b/cases (made by its tools/mk_cases.py)
for _p in ("box2", "d3dHsm"):
    for _g in (0, 1, 2):
        for _fo in (0, 1):
            _v = "%s_g%d_f%d" % (_p, _g, _fo)
            _pc = CASES[_p]
            CASES[_v] = dict(dir=os.path.join(DATA_ROOT, "T464-22b", "cases", _v), deck="input.py", state=_pc["state"],
                             seed=_pc["seed"], origin="variant of %s: isgpye = %d, isfoldan = %d (T464-22b)"
                             % (_p, _g, _fo), rates=_pc["rates"], ramp=[], td=_pc.get("td") or [], status="ready")

BASELINE_CASES =["standin_dnull_imp2", "d3dHsm", "box2", "input_example"]


def get(name):
    if name not in CASES:
        raise Exception("unknown case '{}'; known: {}".format(name, ", ".join(sorted(CASES))))
    c = dict(CASES[name])
    c["name"] = name
    if c["state"] is not None:
        c["state_path"] = os.path.join(c["dir"], c["state"])
    else:
        c["state_path"] = None
    c["deck_path"] = os.path.join(c["dir"], c["deck"])
    return c


def check(name):
    """Return a list of problems (missing files) for a case."""
    c = get(name)
    problems = []
    if not os.path.isdir(c["dir"]):
        problems.append("missing directory " + c["dir"])
    if not os.path.isfile(c["deck_path"]):
        problems.append("missing deck " + c["deck_path"])
    if c["state_path"] is not None and not os.path.isfile(c["state_path"]):
        problems.append("missing state " + c["state_path"])
    return problems


if __name__ == "__main__":
    bad = 0
    for n in CASES:
        c = get(n)
        p = check(n)
        print("{:20s} {:12s} {}".format(n, c["status"], "ok" if not p else "; ".join(p)))
        if p and c["status"] == "ready":
            bad += 1
    sys.exit(1 if bad else 0)
