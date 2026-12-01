"""Index truth, regions and the per-entry comparator of the yldot suite (PRD sections 6 and 7.4; decisions 19, 20, 26).

    imap = index_map(result.data, load_regions("d_only"))      # every row -> (equation, species, ix, iy, region)
    tol = tolerances(ref, sigma, rtol, k, imap)                 # tol_i = max(rtol_eq*|ref_i|, k*sigma_i), floors
    c = compare(new, ref, tol.tol, imap);  c.ok, c.report(diag_ref, diag_new)

Index truth (decision 19): the equation, species and cell of a yldot row come only from UEDGE's own index arrays.
bbb/convert.m:31-152 numbers the rows over iy = 1-iymnbcl..ny+iymxbcl, ix = 1-ixmnbcl..nx+ixmxbcl, one row per
equation where its is<eq>onxy mask is 1, and writes (ix, iy) to igyl(iv,1:2). index_map inverts idx* over exactly
those active cells and checks that the inverse is a bijection onto 1..neq that agrees with igyl. No variable order
is assumed anywhere. Limitation: igyl holds the cell only, so two equations' rows swapped within one cell keep a
valid bijection; the check sees every permutation that moves a row to another cell. For a variant with another
equation set (class EQSET, T24) check_order and check_masks close that gap: the rows equal the ones convert.m's loops
give for the masks and the grid, and the masks equal the product setonxy forms from the switches.

Regions: the [regions] table of family.toml, confirmed by the epic owner per family (2026-10-20, AIUE-83 ticket
page): guard, core, pf, inner_leg, sol, outer_leg. A double null (nxpt = 2, owner, 2026-10-21, AIUE-91 ticket page)
has one private-flux region per X-point, the band between the two separatrices and four legs instead: guard, core,
pf_upper, pf_lower, sol_between, sol, lower_inner_leg, upper_inner_leg, upper_outer_leg, lower_outer_leg. An
up/down-symmetric half (geometry = dnbot, owner, 2026-11-28, T14) has the single-null regions, with the two midplane
guard columns nxc, nxc+1 of the symmetry cut counted as guard. Guard rows are compared under the same rule as interior
rows (decision 20).

Every failure that needs the epic owner raises IndexTruthError or ToleranceEscalation; nothing is masked.
"""
import hashlib
import tomllib
from dataclasses import dataclass

import numpy as np

from .process import family_dir

# (equation, index array, mask array); the names follow the is<eq>on switches (bbb/bbb.v:217-222)
EQUATIONS = (("ni", "idxn", "isnionxy"), ("up", "idxu", "isuponxy"), ("te", "idxte", "isteonxy"),
             ("ti", "idxti", "istionxy"), ("ng", "idxg", "isngonxy"), ("tg", "idxtg", "istgonxy"),
             ("phi", "idxphi", "isphionxy"))
# (mask array, on switch, per-cell off switch) of setonxy (bbb/odesetup.m:644-664): mask = on * (1 - off)
SWITCHES = tuple((m, m[:-2], m[:-4] + "offxy") for _, _, m in EQUATIONS)
REGIONS = ("guard", "core", "pf", "inner_leg", "sol", "outer_leg", "pf_upper", "pf_lower", "sol_between",
           "lower_inner_leg", "upper_inner_leg", "upper_outer_leg", "lower_outer_leg",
           "pf_a", "pf_b", "between")  # the last three: snowflake105 (owner, 2026-11-28, T21); appended, so the
                                       # blocks of the other families keep their order
DNULL_SOURCE = {"ixlb", "ixrb", "ixpt1", "ixpt2", "iysptrx1", "iysptrx2"}  # one value per mesh half
DNULL_IX = ("ix_lower_inner_leg", "ix_inner_core", "ix_upper_inner_leg", "ix_upper_outer_leg", "ix_outer_core",
            "ix_lower_outer_leg")
SF105_IX = ("ix_a1", "ix_x", "ix_core", "ix_b1", "ix_b2", "ix_a2")  # snowflake 105, 75, 45: poloidal segments
SF15_IX = ("ix_a1", "ix_core1", "ix_b1", "ix_b2", "ix_core2", "ix_a2")  # 15 and 165: a core segment per half (T300)
SF_IY = ("iy_inner", "iy_between", "iy_open")  # the snowflake rules' rows
MIDPLANE_SOURCE = {"ixpt1", "ixpt2", "iysptrx", "nxc"}  # geometry = dnbot: a single null cut at the midplane (T14)
MIDPLANE_IX = ("ix_inner_leg", "ix_core_inner", "ix_core_outer", "ix_outer_leg")
HALF_SOURCE = {"nxcore", "nxleg", "nycore"}  # the slab half mesh, com.nxcore[0,1], nxleg[0,1], nycore[0]
MIRRORED_HALF = "mirrored_half"  # its mirror in ix, read from a gridue with mhdgeo = 1 (owner, 2026-11-29, T236 Q4)
SNOWFLAKE_RULES = ("snowflake105", "snowflake75", "snowflake45", "snowflake15",  # on the two-half source; each equals
                   "snowflake165")                                                # the com.geometry it reads (T300)
KNOWN_RULES = ((DNULL_SOURCE, SNOWFLAKE_RULES), (HALF_SOURCE, (MIRRORED_HALF,)))  # the rules each source takes
RULE_OWN, RULE_REGION, RULE_FAMILY = 0, 1, 2  # tol_i from sigma_i, the region floor, the eq/species fallback
# first_difference's array-scaled threshold for Store.check reports: max|a-b| / max|a| over an array. Between macOS
# runs and the Linux-built references the largest is 3.5e-10 (d_only, d_c; owner, 2026-10-22, AIUE-89)
DIAG_SCALED_RTOL = 1e-8
OWNER = "ask the epic owner (decision 23)"
MAX_LISTED = 10

# The diagnostic arrays (state.DIAGNOSTIC_GROUPS) in the order pandf first assigns them. Static: from pandf
# (bbb/pandf.m:513-747) the call tree is walked in source order, each routine once, skipping the ismcnon and
# local-Jacobian routines (initialize_ismcnon, scale_mcnsor, jacobian_store_*, jacobian_reset); an array is placed at
# the first line that assigns it by name, whatever the branch. Built at 00acc43 (AIUE-83).
PANDF_ORDER = (
    # calc_driftterms2 (bbb/pandf_potencur.m)
    "fdiaxlb", "fdiaxrb",
    # calc_currents (bbb/pandf_potencur.m)
    "fq2d", "fq2", "fqyae", "fqyai", "fqyao", "fqyd", "fqyb", "fmity", "fqymi", "fqydti", "fqya", "fqym", "fqydt",
    "fqy", "fqygp",
    # calc_fqp1 (bbb/pandf_potencur.m)
    "fqp",
    # calc_fqp2 (bbb/pandf_potencur.m)
    "fqxb", "fqx",
    # calc_volumetric_sources (bbb/pandf_plasma_continuity.m)
    "snic", "sniv", "psori", "smoc", "smov", "seec", "seev", "seic", "seiv", "seik", "seid", "seidh", "psorbgz",
    "psorbgg", "psorgc", "psorc", "psordis", "psorxrc", "psorrgc", "msor", "msorxr", "psorg", "psor", "psorxr",
    "psorrg",
    # calc_curr_cx (bbb/pandf_potencur.m)
    "fqyn",
    # calc_volumetric_sources (bbb/pandf_plasma_continuity.m)
    "psorcxg", "psordisg",
    # neudif (bbb/pandf_gas_continuity.m)
    "fngxy", "fngx", "fngy", "resng",
    # neudifpg (bbb/pandf_gas_continuity.m)
    "fngy4ord", "fngx4ord",
    # neudifl (bbb/pandf_gas_continuity.m)
    "flngxy", "flngx",
    # calc_plasma_heatconductivities (bbb/pandf_plasma_energy.m)
    "qipar",
    # engbalg (bbb/pandf_gas_energy.m)
    "segc", "fegx", "fegxy",
    # calc_plasma_transport (bbb/pandf_plasma_continuity.m)
    "fnix", "fnixcb", "fniy", "fniycb", "fniy4ord",
    # calc_fniycbo (bbb/pandf_plasma_continuity.m)
    "fniycbo",
    # calc_plasma_momentum (bbb/pandf_plasma_momentum.m)
    "fmixy", "fmiy",
    # calc_plasma_energy (bbb/pandf_plasma_energy.m)
    "feiycbo", "feeycbo", "wvh", "floxibgt", "floxebgt", "feey4ord", "feey", "feiy4ord", "feiy", "feexy", "feixy",
    "feex", "feix", "erliz", "erlrc", "edisse", "vsoreec", "vsoree", "emolia", "psicx", "seit", "seak", "sead",
    "seadh", "pwrebkg", "pwribkg",
    # calc_gas_energy (bbb/pandf_gas_energy.m)
    "eiamoldiss",
    # calc_plasma_particle_residuals (bbb/pandf_plasma_continuity.m)
    "resco",
    # calc_plasma_momentum_residuals (bbb/pandf_plasma_momentum.m)
    "resmo",
    # calc_gas_energy_residuals (bbb/pandf_gas_energy.m)
    "reseg",
    # calc_plasma_energy_residuals (bbb/pandf_plasma_energy.m)
    "resee", "resei", "wjdote",
    # calc_potential_residuals (bbb/pandf_potencur.m)
    "resphi",
)
# Diagnostic arrays the walk above cannot place: written only through call arguments (e.g. fmix in the call at
# bbb/pandf_plasma_momentum.m:200), or not by name on that path. first_difference checks them after PANDF_ORDER.
UNORDERED = (
    "fegy", "flngy", "flnix", "flniy", "fmgx", "fmgy", "fmix", "fngxs", "fngyx", "fnixtot", "fniytot", "fq2pneo",
    "fq2qneo", "fqypneo", "fqyqneo", "newfnglb", "newfnglbth", "newfngpf", "newfngpfth", "newfngrb", "newfngrbth",
    "newfngw", "newfngwth", "psor_tmpov", "psorcxgc", "psort", "qgpar",
)
# The residual arrays that calc_rhs copies into yldot (bbb/pandf.m:272-359): residual -> (index array, mask array).
# An entry whose row is algebraic or that bouncon overwrites never reaches yldot; the harness child marks the live
# entries (state.live_residuals) and Store.diagnostic_pair zeroes the others for first_difference (AIUE-176).
RESIDUAL_ROWS = {"resco": ("idxn", "isnionxy"), "resmo": ("idxu", "isuponxy"), "resee": ("idxte", "isteonxy"),
                 "resei": ("idxti", "istionxy"), "resng": ("idxg", "isngonxy"), "reseg": ("idxtg", "istgonxy"),
                 "resphi": ("idxphi", "isphionxy")}


class IndexTruthError(Exception):
    """The index arrays or the recorded regions do not describe the yldot rows: the epic owner has to look."""


class ToleranceEscalation(Exception):
    """Entries with sigma_i = 0 and no non-zero sigma in their equation and species: PRD section 7.4 sends them to
    the epic owner."""


def listed(items):
    items = list(items)
    more = " (+{} more)".format(len(items) - MAX_LISTED) if len(items) > MAX_LISTED else ""
    return "{}{}".format(items[:MAX_LISTED], more)


# ---------------------------------------------------------------- regions


def span(r):
    """A [first, last] range from family.toml (inclusive, as in Fortran), or [] for none, as a range object."""
    if len(r) == 0:
        return range(0)
    first, last = (int(v) for v in r)
    return range(first, last + 1)


def grid_geometry(grid):
    """com.geometry of a grid dict (state.GRID; '' when the dict has none), stripped."""
    g = grid.get("geometry", "")
    g = g.item() if isinstance(g, np.ndarray) else g
    return (g.decode(errors="replace") if isinstance(g, bytes) else str(g)).strip()


def midplane_nxc(grid):
    """The centre index nxc of an up/down-symmetric (geometry = dnbot) grid, from the grid's nxleg and nxcore:
    nxc = nxleg(1,1) + nxcore(1,1) (bbb/geometry.m:756, igrid = 1; owner, 2026-11-28, T14). The ix = nxc and nxc+1
    columns are the guard cells of the midplane symmetry cut. The rule assumes nxxpt = nxomit = 0 (bbb/geometry.m:756-765),
    which the grid data does not hold and the suite does not check (dnbot_d: com.nxc = 30, nxxpt = nxomit = 0 after
    its deck, T14 probes). Any other geometry: IndexTruthError."""
    geometry = grid_geometry(grid)
    if geometry != "dnbot":
        raise IndexTruthError("nxc (the midplane cut) is defined only for geometry = dnbot, the grid has {!r}; {}"
                              .format(geometry, OWNER))
    nxleg, nxcore = np.asarray(grid["nxleg"]), np.asarray(grid["nxcore"])
    return int(nxleg[0, 0]) + int(nxcore[0, 0])


def source_value(grid, key, dnull=False):
    """The live grid value behind a [regions] source key; for a double null, the values of both mesh halves."""
    if dnull:
        return [int(v) for v in np.asarray(grid[key]).flat[:2]]
    if key == "nxc":
        return midplane_nxc(grid)
    getters = {"ixpt1": lambda g: g["ixpt1"].flat[0], "ixpt2": lambda g: g["ixpt2"].flat[0],
               "iysptrx": lambda g: g["iysptrx"], "nxcore": lambda g: g["nxcore"][0, 1],
               "nxleg": lambda g: g["nxleg"][0, 1], "nycore": lambda g: g["nycore"][0]}
    return int(getters[key](grid))


def recorded_source(spec):
    """The [regions] source values as ints (double null: a list of two per key)."""
    return {k: [int(x) for x in v] if isinstance(v, list) else int(v) for k, v in spec["source"].items()}


def is_dnull(spec):
    return set(spec["source"]) == DNULL_SOURCE


def checked_rule(spec):
    """The [regions] rule key, or None. IndexTruthError for a rule its source does not take, which also refuses a
    misspelt rule and a rule on a source that takes none (T21 handover, owner 2026-11-29; T237): KNOWN_RULES."""
    rule = spec.get("rule")
    if rule is None:
        return None
    src = set(spec["source"])
    for source, rules in KNOWN_RULES:
        if src == source:
            if rule in rules:
                return rule
            raise IndexTruthError("[regions] rule {!r} with source {}: this source knows only {}; {}".format(
                rule, sorted(src), list(rules), OWNER))
    raise IndexTruthError("[regions] rule {!r} with source {}: this source takes no rule (rules exist only for {}); {}"
                          .format(rule, sorted(src), [sorted(s) for s, _ in KNOWN_RULES], OWNER))


def snowflake_rule(spec):
    """The snowflake rule a two-half mesh's [regions] name (rule = "snowflake105", T21; "snowflake75", T237;
    "snowflake45", "snowflake15", "snowflake165", T300), or None for the double-null rule; IndexTruthError for any
    other rule (checked_rule)."""
    rule = checked_rule(spec)
    return rule if rule in SNOWFLAKE_RULES else None


def is_snowflake105(spec):
    """A two-half mesh whose [regions] name the snowflake105 rule (rule = "snowflake105"; owner, 2026-11-28, T21)."""
    return snowflake_rule(spec) == "snowflake105"


def two_halves(spec, rule):
    """The recorded source of a snowflake rule, (lb, rb, p1, p2, y1, y2), after the two-half identities every snowflake
    grid has (owner, 2026-11-30, T300 D8, T237's handover I1-m2): ixlb(1) = 0, ixrb(2) = nx, and ixlb(2) = ixrb(1) + 2,
    the two guard columns ixrb(1)+1 and ixlb(2) between the mesh halves (sf105_imp6, sf75_imp6 and the INGRID grids)."""
    s = recorded_source(spec)
    lb, rb = s["ixlb"], s["ixrb"]
    if lb[0] != 0 or rb[1] != int(spec["nx"]) or lb[1] != rb[0] + 2:
        raise IndexTruthError("[regions] {} source {}: the rule needs ixlb(1) = 0, ixrb(2) = nx = {} and ixlb(2) = "
                              "ixrb(1) + 2 (two guard columns between the mesh halves); {}"
                              .format(rule, s, spec["nx"], OWNER))
    return tuple(s[k] for k in ("ixlb", "ixrb", "ixpt1", "ixpt2", "iysptrx1", "iysptrx2"))


def derived_ranges_sf105(spec):
    """snowflake105 (owner, 2026-11-28, T21), from the cut map of bbb/odesetup.m (geometry == "snowflake105"): cut 1
    at ixpt1(1) and cut 4 at ixpt2(2) for iy <= iysptrx1(1) (= iysptrx2(2), the inner separatrix yi); cut 2 at
    ixpt2(1) and cut 3 at ixpt1(2) for iy <= iysptrx2(1) (= iysptrx1(2), the outer separatrix yo > yi). The poloidal
    segments: a1 = ixlb(1)+1..ixpt1(1), x = ixpt1(1)+1..ixpt2(1), core = ixpt2(1)+1..ixpt1(2), b1 = ixpt1(2)+1..ixrb(1),
    b2 = ixlb(2)+1..ixpt2(2), a2 = ixpt2(2)+1..ixrb(2). Rows 1..yi chain a1 > a2 (pf_a) and b2 > x > b1 (pf_b), rows
    yi+1..yo chain a1, x > b1 and b2, a2 (between); core is a closed ring for rows 1..yo; rows yo+1..ny are open (sol)."""
    s = recorded_source(spec)
    ny = int(spec["ny"])
    lb, rb, p1, p2, y1, y2 = two_halves(spec, "snowflake105")
    yi, yo = y1[0], y2[0]
    if y2[1] != yi or y1[1] != yo or not yi < yo or not p1[0] < p2[0] < p1[1] < rb[0] < lb[1] < p2[1]:
        raise IndexTruthError("[regions] snowflake105 source {}: the rule needs ixlb(1) = 0, iysptrx1(1) = iysptrx2(2) "
                              "< iysptrx2(1) = iysptrx1(2) and ixpt1(1) < ixpt2(1) < ixpt1(2) < ixrb(1) < ixlb(2) < "
                              "ixpt2(2); {}".format(s, OWNER))
    return {"ix_a1": [lb[0] + 1, p1[0]], "ix_x": [p1[0] + 1, p2[0]], "ix_core": [p2[0] + 1, p1[1]],
            "ix_b1": [p1[1] + 1, rb[0]], "ix_b2": [lb[1] + 1, p2[1]], "ix_a2": [p2[1] + 1, rb[1]],
            "iy_inner": [1, yi], "iy_between": [yi + 1, yo], "iy_open": [yo + 1, ny]}


def region_of_sf105(ix, iy, spec):
    if iy in span(spec["iy_open"]):
        return "sol"
    if ix in span(spec["ix_core"]):
        return "core"
    if iy in span(spec["iy_between"]):
        return "between"
    return "pf_a" if ix in span(spec["ix_a1"]) or ix in span(spec["ix_a2"]) else "pf_b"


def derived_ranges_sf75(spec):
    """snowflake75 (owner, 2026-11-30, T237), from the poloidal chains ix -> ixp1(ix, iy) of sf75_imp6's grid
    (sf105_imp6's grid with each half reversed in ix and z mirrored, T238) under geometry = "snowflake75": the outer
    separatrix yo = iysptrx1(1) = iysptrx2(1), the inner one yi = iysptrx1(2) = iysptrx2(2) < yo. The poloidal
    segments: a1 = ixlb(1)+1..ixpt1(1), core = ixpt1(1)+1..ixpt2(1), x = ixpt2(1)+1..ixpt1(2), b1 = ixpt1(2)+1..ixrb(1),
    b2 = ixlb(2)+1..ixpt2(2), a2 = ixpt2(2)+1..ixrb(2). Rows 1..yi chain a1 > x > a2 (pf_a) and b2 > b1 (pf_b), rows
    yi+1..yo chain a1 > x, b1 and b2, a2 (between); core is a closed ring for rows 1..yo; rows yo+1..ny are open (sol).
    The mirror image of snowflake105: the one-cell segment x lies in pf_a here, in pf_b there. sf75i_imp6's INGRID
    grid (T300) has the same chains with a six-cell x segment."""
    s = recorded_source(spec)
    ny = int(spec["ny"])
    lb, rb, p1, p2, y1, y2 = two_halves(spec, "snowflake75")
    yo, yi = y1[0], y1[1]
    if y2[0] != yo or y2[1] != yi or not yi < yo or not p1[0] < p2[0] < p1[1] < rb[0] < lb[1] < p2[1]:
        raise IndexTruthError("[regions] snowflake75 source {}: the rule needs ixlb(1) = 0, iysptrx1(2) = iysptrx2(2) "
                              "< iysptrx1(1) = iysptrx2(1) and ixpt1(1) < ixpt2(1) < ixpt1(2) < ixrb(1) < ixlb(2) < "
                              "ixpt2(2); {}".format(s, OWNER))
    return {"ix_a1": [lb[0] + 1, p1[0]], "ix_core": [p1[0] + 1, p2[0]], "ix_x": [p2[0] + 1, p1[1]],
            "ix_b1": [p1[1] + 1, rb[0]], "ix_b2": [lb[1] + 1, p2[1]], "ix_a2": [p2[1] + 1, rb[1]],
            "iy_inner": [1, yi], "iy_between": [yi + 1, yo], "iy_open": [yo + 1, ny]}


def region_of_sf75(ix, iy, spec):
    if iy in span(spec["iy_open"]):
        return "sol"
    if ix in span(spec["ix_core"]):
        return "core"
    if iy in span(spec["iy_between"]):
        return "between"
    return "pf_a" if any(ix in span(spec[k]) for k in ("ix_a1", "ix_x", "ix_a2")) else "pf_b"


def segments_sf45(lb, rb, p1, p2):
    """snowflake45's poloidal segments (ixpt1(1) < ixpt2(1) < ixpt1(2) < ixrb(1) < ixlb(2) < ixpt2(2)), the same as
    derived_ranges_sf75 writes out for 75."""
    return {"ix_a1": [lb[0] + 1, p1[0]], "ix_core": [p1[0] + 1, p2[0]], "ix_x": [p2[0] + 1, p1[1]],
            "ix_b1": [p1[1] + 1, rb[0]], "ix_b2": [lb[1] + 1, p2[1]], "ix_a2": [p2[1] + 1, rb[1]]}


def derived_ranges_sf45(spec):
    """snowflake45 (owner, 2026-11-30, T300 D3), from the poloidal chains ix -> ixp1(ix, iy) of sf45_imp6's INGRID grid
    under geometry = "snowflake45": the segments of snowflake75 (a1, core, x, b1 | b2, a2), but the separatrices the
    other way round: the inner one yi = iysptrx1(1) = iysptrx2(1) in half 1, the outer one yo = iysptrx1(2) =
    iysptrx2(2) > yi in half 2. Rows 1..yi chain a1 > x > a2 (pf_a) and b2 > b1 (pf_b), and core is a closed ring;
    rows yi+1..yo chain a1, core, x, a2 (between) and still b2 > b1 (pf_b); rows yo+1..ny are open (sol)."""
    s = recorded_source(spec)
    ny = int(spec["ny"])
    lb, rb, p1, p2, y1, y2 = two_halves(spec, "snowflake45")
    yi, yo = y1[0], y1[1]
    if y2[0] != yi or y2[1] != yo or not yi < yo or not p1[0] < p2[0] < p1[1] < rb[0] < lb[1] < p2[1]:
        raise IndexTruthError("[regions] snowflake45 source {}: the rule needs ixlb(1) = 0, iysptrx1(1) = iysptrx2(1) "
                              "< iysptrx1(2) = iysptrx2(2) and ixpt1(1) < ixpt2(1) < ixpt1(2) < ixrb(1) < ixlb(2) < "
                              "ixpt2(2); {}".format(s, OWNER))
    return dict(segments_sf45(lb, rb, p1, p2), iy_inner=[1, yi], iy_between=[yi + 1, yo], iy_open=[yo + 1, ny])


def region_of_sf45(ix, iy, spec):
    if iy in span(spec["iy_open"]):
        return "sol"
    if ix in span(spec["ix_b1"]) or ix in span(spec["ix_b2"]):
        return "pf_b"
    if iy in span(spec["iy_between"]):
        return "between"
    return "core" if ix in span(spec["ix_core"]) else "pf_a"


def derived_ranges_sf15_pair(spec, rule):
    """snowflake15 and snowflake165 (owner, 2026-11-30, T300 D3): a core segment in each mesh half. Order ixpt1(1) <
    ixpt2(1) < ixrb(1) < ixlb(2) < ixpt1(2) < ixpt2(2); segments a1 = ixlb(1)+1..ixpt1(1), core1 = ixpt1(1)+1..ixpt2(1),
    b1 = ixpt2(1)+1..ixrb(1), b2 = ixlb(2)+1..ixpt1(2), core2 = ixpt1(2)+1..ixpt2(2), a2 = ixpt2(2)+1..ixrb(2).
    15: yi = iysptrx1(1) = iysptrx2(2) < yo = iysptrx2(1) = iysptrx1(2); 165: the pairs swapped, yi = iysptrx2(1) =
    iysptrx1(2) < yo = iysptrx1(1) = iysptrx2(2)."""
    s = recorded_source(spec)
    ny = int(spec["ny"])
    lb, rb, p1, p2, y1, y2 = two_halves(spec, rule)
    inner, outer = (y1, y2) if rule == "snowflake15" else (y2, y1)
    yi, yo = inner[0], outer[0]
    if inner[1] != yo or outer[1] != yi or not yi < yo or not p1[0] < p2[0] < rb[0] < lb[1] < p1[1] < p2[1]:
        pair = ("iysptrx1(1) = iysptrx2(2) < iysptrx2(1) = iysptrx1(2)" if rule == "snowflake15" else
                "iysptrx2(1) = iysptrx1(2) < iysptrx1(1) = iysptrx2(2)")
        raise IndexTruthError("[regions] {} source {}: the rule needs ixlb(1) = 0, {} and ixpt1(1) < ixpt2(1) < "
                              "ixrb(1) < ixlb(2) < ixpt1(2) < ixpt2(2); {}".format(rule, s, pair, OWNER))
    return {"ix_a1": [lb[0] + 1, p1[0]], "ix_core1": [p1[0] + 1, p2[0]], "ix_b1": [p2[0] + 1, rb[0]],
            "ix_b2": [lb[1] + 1, p1[1]], "ix_core2": [p1[1] + 1, p2[1]], "ix_a2": [p2[1] + 1, rb[1]],
            "iy_inner": [1, yi], "iy_between": [yi + 1, yo], "iy_open": [yo + 1, ny]}


def derived_ranges_sf15(spec):
    """snowflake15, from sf15_imp6's and sf15a_imp6's INGRID grids: rows 1..yi chain a1 > a2 (pf_a) and b2 > b1 (pf_b),
    and core1 > core2 is a closed ring; rows yi+1..yo chain a1, core1, core2, a2 (between) and still b2 > b1 (pf_b);
    rows yo+1..ny are open (sol)."""
    return derived_ranges_sf15_pair(spec, "snowflake15")


def derived_ranges_sf165(spec):
    """snowflake165, from sf165_imp6's INGRID grid: rows 1..yi as 15; rows yi+1..yo chain b2, core2, core1, b1
    (between) and still a1 > a2 (pf_a); rows yo+1..ny are open (sol)."""
    return derived_ranges_sf15_pair(spec, "snowflake165")


def region_of_sf15(ix, iy, spec, still="pf_b"):
    """still: the PF region that reaches the outer separatrix (15: b2 > b1, pf_b; 165: a1 > a2, pf_a)."""
    if iy in span(spec["iy_open"]):
        return "sol"
    pf = {"pf_a": ("ix_a1", "ix_a2"), "pf_b": ("ix_b1", "ix_b2")}
    if any(ix in span(spec[k]) for k in pf[still]):
        return still
    if iy in span(spec["iy_between"]):
        return "between"
    if ix in span(spec["ix_core1"]) or ix in span(spec["ix_core2"]):
        return "core"
    return "pf_a" if still == "pf_b" else "pf_b"


def region_of_sf165(ix, iy, spec):
    return region_of_sf15(ix, iy, spec, still="pf_a")


SNOWFLAKE = {"snowflake105": (derived_ranges_sf105, region_of_sf105, SF105_IX),  # rule -> (derived ranges, region of
             "snowflake75": (derived_ranges_sf75, region_of_sf75, SF105_IX),     # a cell, the poloidal segment keys)
             "snowflake45": (derived_ranges_sf45, region_of_sf45, SF105_IX),
             "snowflake15": (derived_ranges_sf15, region_of_sf15, SF15_IX),
             "snowflake165": (derived_ranges_sf165, region_of_sf165, SF15_IX)}


def is_midplane(spec):
    return set(spec["source"]) == MIDPLANE_SOURCE


def is_mirrored_half(spec):
    """A slab half mesh mirrored in ix, the plate at ix = 0 and the symmetry boundary at nx+1 (rule = "mirrored_half";
    owner, 2026-11-29, T236 Q4)."""
    return set(spec["source"]) == HALF_SOURCE and spec.get("rule") == MIRRORED_HALF


def derived_ranges(spec):
    """The ranges the owner's rule gives from the recorded source values (owner, 2026-10-20):
    mhdgeo = 1: inner leg 1..ixpt1, core ixpt1+1..ixpt2, outer leg ixpt2+1..nx; closed rows 1..iysptrx; the same rule
    for the circular annulus (mhdgeo = 2, ixpt1 = 0, ixpt2 = nx: no legs; owner, 2026-11-29, T15);
    slab half mesh (symmetry boundary at ix = 0, one leg): core 1..nxcore, outer leg nxcore+1..nxcore+nxleg;
    closed rows 1..nycore.
    Mirrored slab half mesh (rule = "mirrored_half"; owner, 2026-11-29, T236 Q4): the plate at ix = 0, the leg
    1..nxleg, the core nxleg+1..nxleg+nxcore next to the symmetry boundary at nx+1; closed rows 1..nycore. The leg
    keeps the half mesh's region name outer_leg, so a mirrored cell has its original's region.
    Up/down-symmetric half (geometry = dnbot; owner, 2026-11-28, T14): the mhdgeo = 1 rule with the core split at the
    midplane guard columns nxc, nxc+1: inner core ixpt1+1..nxc-1, outer core nxc+2..ixpt2. The up rows at nxc-1 are
    algebraic too (bbb/pandf_boundary.m:246) but stay core: the guard columns are nxc and nxc+1 only (owner).
    Double null (owner, 2026-10-21), upper X-point primary: half 1 (ixlb(1) = 0..ixrb(1)) runs from the lower inner
    plate over ixpt1(1) (lower X-point) and ixpt2(1) (upper) to the upper inner plate, half 2 (ixlb(2)..ixrb(2)) from
    the upper outer plate over ixpt1(2) (upper) and ixpt2(2) (lower) to the lower outer plate. Each leg and core side
    is the interior between those cuts. Rows 1..su are closed (su = iysptrx2(1), the upper separatrix), su+1..sl lie
    between the separatrices (sl = iysptrx1(1)), sl+1..ny are open."""
    src, nx, ny = spec["source"], int(spec["nx"]), int(spec["ny"])
    rule = snowflake_rule(spec)  # refuses a rule the source does not take (checked_rule)
    if rule is not None:
        return SNOWFLAKE[rule][0](spec)
    if set(src) == DNULL_SOURCE:
        s = recorded_source(spec)
        lb, rb, p1, p2, y1, y2 = (s[k] for k in ("ixlb", "ixrb", "ixpt1", "ixpt2", "iysptrx1", "iysptrx2"))
        su, sl = y2[0], y1[0]
        if lb[0] != 0 or y1[1] != su or y2[1] != sl or su > sl:
            raise IndexTruthError("[regions] double-null source {}: the rule needs ixlb(1) = 0, iysptrx1(2) = "
                                  "iysptrx2(1) <= iysptrx1(1) = iysptrx2(2) (upper X-point primary); {}"
                                  .format(s, OWNER))
        return {"ix_lower_inner_leg": [lb[0] + 1, p1[0]], "ix_inner_core": [p1[0] + 1, p2[0]],
                "ix_upper_inner_leg": [p2[0] + 1, rb[0]], "ix_upper_outer_leg": [lb[1] + 1, p1[1]],
                "ix_outer_core": [p1[1] + 1, p2[1]], "ix_lower_outer_leg": [p2[1] + 1, rb[1]],
                "iy_closed": [1, su], "iy_between": [su + 1, sl] if sl > su else [], "iy_open": [sl + 1, ny]}
    if set(src) == MIDPLANE_SOURCE:
        a, b, c, n = (int(src[k]) for k in ("ixpt1", "ixpt2", "iysptrx", "nxc"))
        if not (a + 1 <= n - 1 and n + 2 <= b):
            raise IndexTruthError("[regions] midplane source {}: the rule needs ixpt1 < nxc-1 and nxc+2 <= ixpt2 (the cut "
                                  "inside the core); {}".format(dict(src), OWNER))
        return {"ix_inner_leg": [1, a], "ix_core_inner": [a + 1, n - 1], "ix_core_outer": [n + 2, b],
                "ix_outer_leg": [b + 1, nx], "iy_closed": [1, c], "iy_open": [c + 1, ny]}
    if set(src) == {"ixpt1", "ixpt2", "iysptrx"}:
        a, b, c = int(src["ixpt1"]), int(src["ixpt2"]), int(src["iysptrx"])
        return {"ix_inner_leg": [1, a], "ix_core": [a + 1, b], "ix_outer_leg": [b + 1, nx], "iy_closed": [1, c],
                "iy_open": [c + 1, ny]}
    if set(src) == HALF_SOURCE:
        a, b, c = int(src["nxcore"]), int(src["nxleg"]), int(src["nycore"])
        if is_mirrored_half(spec):  # any other rule on this source was refused above (checked_rule)
            return {"ix_inner_leg": [], "ix_core": [b + 1, b + a], "ix_outer_leg": [1, b], "iy_closed": [1, c],
                    "iy_open": [c + 1, ny]}
        return {"ix_inner_leg": [], "ix_core": [1, a], "ix_outer_leg": [a + 1, a + b], "iy_closed": [1, c],
                "iy_open": [c + 1, ny]}
    raise IndexTruthError("[regions] source {} is neither (ixpt1, ixpt2, iysptrx), {}, (nxcore, nxleg, nycore) nor {}: "
                          "{}".format(sorted(src), sorted(MIDPLANE_SOURCE), sorted(DNULL_SOURCE), OWNER))


def guard_ix(spec):
    """The guard columns: 0 and nx+1, for a double null also the cut between the halves, ixrb(1)+1 and ixlb(2)
    (owner, 2026-10-21), and for an up/down-symmetric half the midplane cut, nxc and nxc+1 (owner, 2026-11-28, T14)."""
    nx = int(spec["nx"])
    if is_dnull(spec):
        s = spec["source"]
        return {0, int(s["ixrb"][0]) + 1, int(s["ixlb"][1]), nx + 1}
    if is_midplane(spec):
        n = int(spec["source"]["nxc"])
        return {0, n, n + 1, nx + 1}
    return {0, nx + 1}


def region_of_dnull(ix, iy, spec):
    if iy in span(spec["iy_closed"]):
        if ix in span(spec["ix_inner_core"]) or ix in span(spec["ix_outer_core"]):
            return "core"
        if ix in span(spec["ix_upper_inner_leg"]) or ix in span(spec["ix_upper_outer_leg"]):
            return "pf_upper"
        return "pf_lower"
    if iy in span(spec["iy_between"]):
        if ix in span(spec["ix_lower_inner_leg"]) or ix in span(spec["ix_lower_outer_leg"]):
            return "pf_lower"
        return "sol_between"
    for leg in ("lower_inner_leg", "upper_inner_leg", "upper_outer_leg", "lower_outer_leg"):
        if ix in span(spec["ix_" + leg]):
            return leg
    return "sol"


def region_of(ix, iy, spec):
    """The region of cell (ix, iy) under a [regions] spec."""
    nx, ny = int(spec["nx"]), int(spec["ny"])
    if is_dnull(spec):
        if ix in guard_ix(spec) or iy in (0, ny + 1):
            return "guard"
        rule = snowflake_rule(spec)
        return SNOWFLAKE[rule][1](ix, iy, spec) if rule is not None else region_of_dnull(ix, iy, spec)
    if ix in guard_ix(spec) or iy in (0, ny + 1):
        return "guard"
    core = (span(spec["ix_core_inner"]), span(spec["ix_core_outer"])) if is_midplane(spec) else (span(spec["ix_core"]),)
    in_core = any(ix in r for r in core)
    if iy in span(spec["iy_closed"]):
        return "core" if in_core else "pf"
    if ix in span(spec["ix_inner_leg"]):
        return "inner_leg"
    if in_core:
        return "sol"
    return "outer_leg"


def region_cells(spec):
    """Cell count per region over the whole (0..nx+1) x (0..ny+1) mesh."""
    nx, ny = int(spec["nx"]), int(spec["ny"])
    counts = dict.fromkeys(REGIONS, 0)
    for ix in range(nx + 2):
        for iy in range(ny + 2):
            counts[region_of(ix, iy, spec)] += 1
    return counts


def check_regions(spec, grid=None):
    """IndexTruthError unless the [regions] spec is the owner's rule applied to its source values, partitions the
    interior, matches its recorded cell counts and, given the live grid, matches nx, ny and the source values."""
    errors = []
    nx, ny = int(spec["nx"]), int(spec["ny"])
    derived = derived_ranges(spec)
    missing = [key for key in derived if key not in spec]
    if missing:
        raise IndexTruthError("[regions]: {} missing for source {}; {}".format(missing, sorted(spec["source"]), OWNER))
    for key, want in derived.items():
        if [int(v) for v in spec[key]] != want:
            errors.append("{} = {}, the owner's rule gives {} from source {}".format(key, spec[key], want,
                                                                                    spec["source"]))
    dnull, midplane = is_dnull(spec), is_midplane(spec)
    rule = snowflake_rule(spec)
    if rule is not None:
        ix_keys, iy_keys = SNOWFLAKE[rule][2], SF_IY
    else:
        ix_keys = DNULL_IX if dnull else MIDPLANE_IX if midplane else ("ix_inner_leg", "ix_core", "ix_outer_leg")
        iy_keys = ("iy_closed", "iy_between", "iy_open") if dnull else ("iy_closed", "iy_open")
    ix_interior = sorted(set(range(1, nx + 1)) - guard_ix(spec))
    if sorted(i for k in ix_keys for i in span(spec[k])) != ix_interior:
        errors.append("the ix ranges do not partition 1..{}{}".format(
            nx, " without the guard columns {}".format(sorted(guard_ix(spec) - {0, nx + 1}))
            if dnull or midplane else ""))
    if sorted(i for k in iy_keys for i in span(spec[k])) != list(range(1, ny + 1)):
        errors.append("the iy ranges do not partition 1..{}".format(ny))
    if not errors:
        counts = region_cells(spec)
        recorded = {r: int(spec["cells"].get(r, 0)) for r in REGIONS}
        if counts != recorded:
            errors.append("cell counts {} differ from the recorded cells {}".format(counts, recorded))
    if grid is not None:
        live_dnull = int(grid["mhdgeo"]) == 1 and int(grid["nxpt"]) == 2
        live = {"nx": int(grid["nx"]), "ny": int(grid["ny"])}
        if not dnull or live_dnull:
            live.update({k: source_value(grid, k, dnull) for k in spec["source"]})
        rec = {"nx": nx, "ny": ny}
        rec.update(recorded_source(spec))
        if live != rec:
            errors.append("recorded {} differ from the live grid {}".format(rec, live))
        if rule is not None and grid_geometry(grid) != rule:  # a snowflake rule reads its own geometry's cut map (T237)
            errors.append("rule {!r} but the grid has geometry {!r}".format(rule, grid_geometry(grid)))
        if live_dnull:
            scheme = DNULL_SOURCE
        elif is_mirrored_half(spec):
            scheme = HALF_SOURCE
            s = recorded_source(spec)
            cut = (s["nxleg"], s["nxleg"] + s["nxcore"] + 1)  # the mirror of the half mesh's (-1, nxcore)
            live_cut = (int(grid["ixpt1"].flat[0]), int(grid["ixpt2"].flat[0]))
            if int(grid["mhdgeo"]) != 1 or live_cut != cut:
                errors.append("the mirrored half-mesh rule needs mhdgeo = 1 and ixpt1, ixpt2 = {} (the gridue's), the "
                              "grid has mhdgeo = {}, {}".format(cut, int(grid["mhdgeo"]), live_cut))
        elif int(grid["mhdgeo"]) in (1, 2):
            scheme = MIDPLANE_SOURCE if grid_geometry(grid) == "dnbot" else {"ixpt1", "ixpt2", "iysptrx"}
        else:
            scheme = {"nxcore", "nxleg", "nycore"}
        if set(spec["source"]) != scheme:
            errors.append("mhdgeo = {}{}{} but [regions] source is {}".format(
                int(grid["mhdgeo"]), ", nxpt = {}".format(int(grid["nxpt"])) if int(grid["mhdgeo"]) == 1 else "",
                ", geometry = dnbot" if scheme == MIDPLANE_SOURCE else "", sorted(spec["source"])))
        if scheme == {"nxcore", "nxleg", "nycore"} and (grid["nxcore"][0, 0] != 0 or grid["nxleg"][0, 0] != 0):
            errors.append("the half-mesh rule needs nxcore[0,0] = nxleg[0,0] = 0, the grid has {}, {}".format(
                int(grid["nxcore"][0, 0]), int(grid["nxleg"][0, 0])))
    if errors:
        raise IndexTruthError("[regions]: {}; {}".format("; ".join(errors), OWNER))


def load_regions(family):
    """The [regions] table of the family's family.toml."""
    toml = family_dir(family) / "family.toml"
    with open(toml, "rb") as f:
        spec = tomllib.load(f).get("regions")
    if spec is None:
        raise IndexTruthError("{}: no [regions] table; {}".format(toml, OWNER))
    return spec


# ---------------------------------------------------------------- index truth


@dataclass
class IndexMap:
    """Per yldot row (0-based i, Fortran row i+1): equation, species (1-based), cell and region."""
    neq: int
    eq: np.ndarray
    species: np.ndarray
    ix: np.ndarray
    iy: np.ndarray
    region: np.ndarray

    def label(self, i):
        region = " " + self.region[i] if self.region[i] else ""
        return "{}[{}] ix={} iy={}{} (row {})".format(self.eq[i], self.species[i], self.ix[i], self.iy[i], region,
                                                      i + 1)

    def blocks(self):
        """{(equation, species): rows}, in EQUATIONS order."""
        out = {}
        for name, _, _ in EQUATIONS:
            for sp in np.unique(self.species[self.eq == name]):
                out[(name, int(sp))] = np.flatnonzero((self.eq == name) & (self.species == sp))
        return out

    def groups(self):
        """{(equation, species, region): rows}."""
        out = {}
        for (name, sp), rows in self.blocks().items():
            for r in REGIONS:
                sel = rows[self.region[rows] == r]
                if sel.size:
                    out[(name, sp, r)] = sel
        return out


def cells3(a):
    a = np.asarray(a)
    return a[..., None] if a.ndim == 2 else a


def index_map(data, regions=None):
    """The inverse of idx* over the active cells, checked against neq and igyl. data: an evaluation result (neq,
    the idx* arrays, igyl, masks, grid). regions: a [regions] spec, checked and applied."""
    neq, grid, masks = int(data["neq"]), data["grid"], data["masks"]
    nx, ny = int(grid["nx"]), int(grid["ny"])
    in_range = np.zeros((nx + 2, ny + 2), dtype=bool)
    in_range[1 - int(grid["ixmnbcl"]):nx + int(grid["ixmxbcl"]) + 1,
             1 - int(grid["iymnbcl"]):ny + int(grid["iymxbcl"]) + 1] = True
    eq = np.full(neq, "", dtype=object)
    species = np.zeros(neq, dtype=np.int64)
    ix = np.full(neq, -1, dtype=np.int64)
    iy = np.full(neq, -1, dtype=np.int64)
    count = np.zeros(neq, dtype=np.int64)
    errors = []
    for name, idx_name, mask_name in EQUATIONS:
        idx, mask = cells3(data[idx_name]), cells3(masks[mask_name])
        # convert.m loops the species of each equation up to the idx* array's own bound (idxu: nusp), while
        # isuponxy is dimensioned nisp (bbb/bbb.v:237): mask slices past that bound are never read
        if idx.shape[:2] != (nx + 2, ny + 2) or mask.shape[:2] != idx.shape[:2] or mask.shape[2] < idx.shape[2]:
            errors.append("{} {} / {} {} do not fit the ({}, {}) mesh".format(idx_name, idx.shape, mask_name,
                                                                             mask.shape, nx + 2, ny + 2))
            continue
        mask = mask[..., :idx.shape[2]]
        for s in range(idx.shape[2]):
            a = idx[..., s]
            active = (mask[..., s] == 1) & in_range
            stale = ~active & (a != 0)
            if stale.any():
                errors.append("{}[{}] holds a row number at {} inactive cells, first (ix, iy) {}".format(
                    idx_name, s + 1, int(stale.sum()), listed(map(tuple, np.argwhere(stale).tolist()))))
            where = np.argwhere(active)  # row-major, the same order as a[active]
            rows = a[active].astype(np.int64)
            bad = (rows < 1) | (rows > neq)
            if bad.any():
                errors.append("{}[{}] has row numbers outside 1..{} at (ix, iy) {}".format(
                    idx_name, s + 1, neq, listed(map(tuple, where[bad].tolist()))))
            r = rows[~bad] - 1
            np.add.at(count, r, 1)
            eq[r], species[r] = name, s + 1
            ix[r], iy[r] = where[~bad, 0], where[~bad, 1]
    missing, twice = np.flatnonzero(count == 0), np.flatnonzero(count > 1)
    if missing.size:
        errors.append("{} of rows 1..{} claimed by no active cell: {}".format(missing.size, neq,
                                                                            listed(missing + 1)))
    if twice.size:
        errors.append("{} rows claimed more than once: {}".format(twice.size, listed(twice + 1)))
    igyl = np.asarray(data["igyl"])
    if igyl.ndim != 2 or igyl.shape[0] < neq or igyl.shape[1] != 2:
        errors.append("igyl has shape {}, need (>= {}, 2)".format(igyl.shape, neq))
    else:
        once = count == 1
        off = np.flatnonzero(once & ((igyl[:neq, 0] != ix) | (igyl[:neq, 1] != iy)))
        if off.size:
            errors.append("{} rows where igyl disagrees with the idx* cell, first {}".format(off.size, listed(
                "row {}: idx* ({}, {}) igyl ({}, {})".format(i + 1, ix[i], iy[i], igyl[i, 0], igyl[i, 1])
                for i in off)))
    if errors:
        raise IndexTruthError("index truth: {}; {}".format("; ".join(errors), OWNER))
    region = np.full(neq, "", dtype=object)
    if regions is not None:
        check_regions(regions, grid)
        region = np.array([region_of(int(a), int(b), regions) for a, b in zip(ix, iy)], dtype=object)
    return IndexMap(neq, eq.astype(str), species, ix, iy, region.astype(str))


# ---------------------------------------------------------------- equation sets (T24)


def row_keys(imap):
    """[(equation, species, ix, iy)] per row: what a row means, whatever its number."""
    return list(zip(imap.eq.tolist(), imap.species.tolist(), imap.ix.tolist(), imap.iy.tolist()))


def expected_rows(data):
    """row_keys as convert.m's loops number the rows (bbb/convert.m:31-152: iy outer, ix, then ni, up, te, ti, ng, tg,
    phi, each over the species of its idx* array), from the masks and the grid alone; no idx* value is read."""
    grid, masks = data["grid"], data["masks"]
    spec = [(name, cells3(masks[mask]), cells3(data[idx]).shape[2]) for name, idx, mask in EQUATIONS]
    return [(name, s + 1, ix, iy)
            for iy in range(1 - int(grid["iymnbcl"]), int(grid["ny"]) + int(grid["iymxbcl"]) + 1)
            for ix in range(1 - int(grid["ixmnbcl"]), int(grid["nx"]) + int(grid["ixmxbcl"]) + 1)
            for name, mask, n in spec for s in range(n) if mask[ix, iy, s] == 1]


def check_order(imap, data):
    """IndexTruthError unless the rows of imap (index_map of data) are expected_rows in that order."""
    got, want = row_keys(imap), expected_rows(data)
    if got != want:
        bad = [i for i, (a, b) in enumerate(zip(got, want)) if a != b]
        if bad:
            what = "{} rows differ, first {}".format(len(bad), listed(
                "row {}: {} expected {}".format(i + 1, got[i], want[i]) for i in bad))
        else:  # the common rows agree: the shorter list lacks the rows the longer one has
            n = min(len(got), len(want))
            what = "the rows agree up to row {}; {}".format(
                n, "extra row {}".format(got[n]) if len(got) > n else "missing row {}".format(want[n]))
        raise IndexTruthError("row order: {} rows, the masks and the grid give {}; {}; {}".format(
            len(got), len(want), what, OWNER))


def check_masks(masks, switches):
    """IndexTruthError unless every is<eq>onxy equals is<eq>on * (1 - is<eq>offxy) (setonxy, bbb/odesetup.m:644-664) at
    every cell of every species slice. switches: the live is<eq>on and is<eq>offxy (state.index_data)."""
    errors = []
    for mask_name, on_name, off_name in SWITCHES:
        mask, off = cells3(masks[mask_name]), cells3(switches[off_name])
        on = np.atleast_1d(np.asarray(switches[on_name]))  # per species, dimensioned past the species in use
        if off.shape != mask.shape or on.ndim != 1 or on.size < mask.shape[2]:
            errors.append("{} {} / {} {} / {} {} do not fit".format(mask_name, mask.shape, on_name, on.shape, off_name,
                                                                    off.shape))
            continue
        bad = np.argwhere(mask != on[:mask.shape[2]] * (1 - off))
        if bad.size:
            errors.append("{} differs from {} * (1 - {}) at {} cells, first (ix, iy, species) {}".format(
                mask_name, on_name, off_name, len(bad), listed((ix, iy, s + 1) for ix, iy, s in bad.tolist())))
    if errors:
        raise IndexTruthError("equation masks: {}; {}".format("; ".join(errors), OWNER))


def layout_sha(imap):
    """SHA-256 of the "equation species ix iy" line of every row, in row order."""
    return hashlib.sha256("".join("{} {} {} {}\n".format(*key) for key in row_keys(imap)).encode()).hexdigest()


def layout_rows(imap):
    """{"ni[1]": number of rows, ...}."""
    return {"{}[{}]".format(name, sp): int(rows.size) for (name, sp), rows in imap.blocks().items()}


def mapping(base, imap):
    """(i0, i1, added): the rows the two maps share (the same equation, species and cell) as row numbers of base, in
    base's order, and of imap, and the rows of imap that base lacks, in imap's order (0-based)."""
    at = {key: i for i, key in enumerate(row_keys(imap))}
    pairs = [(i, at.pop(key)) for i, key in enumerate(row_keys(base)) if key in at]
    i0, i1 = (np.array([pair[n] for pair in pairs], dtype=np.int64) for n in (0, 1))
    return i0, i1, np.array(sorted(at.values()), dtype=np.int64)


# ---------------------------------------------------------------- tolerances and comparison


@dataclass
class Tolerance:
    tol: np.ndarray
    rule: np.ndarray  # RULE_OWN, RULE_REGION or RULE_FAMILY per entry


def tolerances(ref, sigma, rtol, k, imap):
    """PRD section 7.4: tol_i = max(rtol_eq*|ref_i|, k*sigma_i) where sigma_i > 0; where sigma_i = 0, k*sigma_min,r
    with sigma_min,r the smallest non-zero sigma of the entry's (equation, species, region), else of its (equation,
    species) over the family; else ToleranceEscalation. rtol: {equation: rtol_eq}. Needs imap with regions."""
    ref, sigma = np.asarray(ref, dtype=float), np.asarray(sigma, dtype=float)
    for name, a in (("ref", ref), ("sigma", sigma)):
        if a.shape != (imap.neq,):
            raise ValueError("{} has shape {}, need ({},)".format(name, a.shape, imap.neq))
        if not np.isfinite(a).all():
            raise ValueError("{} has non-finite entries at rows {}".format(name, listed(
                np.flatnonzero(~np.isfinite(a)) + 1)))
    if (sigma < 0).any():
        raise ValueError("sigma is negative at rows {}".format(listed(np.flatnonzero(sigma < 0) + 1)))
    if not (np.isfinite(k) and k > 0):
        raise ValueError("k = {}, need a finite k > 0".format(k))
    if (imap.region == "").any():
        raise ValueError("tolerances need an index map with regions")
    missing = sorted(set(imap.eq) - set(rtol))
    if missing:
        raise ValueError("rtol has no value for equations {}".format(missing))
    if not all(np.isfinite(rtol[e]) and rtol[e] >= 0 for e in set(imap.eq)):
        raise ValueError("rtol values must be finite and >= 0: {}".format(rtol))
    base = np.array([rtol[e] for e in imap.eq], dtype=float) * np.abs(ref)
    tol = np.maximum(base, k * sigma)
    rule = np.full(imap.neq, RULE_OWN, dtype=np.int8)
    zero = sigma == 0
    escalate = []
    for (name, sp), rows in imap.blocks().items():
        if not zero[rows].any():
            continue
        nonzero = sigma[rows][sigma[rows] > 0]
        family_min = nonzero.min() if nonzero.size else None
        for r in REGIONS:
            group = rows[imap.region[rows] == r]
            z = group[zero[group]]
            if not z.size:
                continue
            nz = sigma[group][sigma[group] > 0]
            if nz.size:
                floor, code = nz.min(), RULE_REGION
            elif family_min is not None:
                floor, code = family_min, RULE_FAMILY
            else:
                escalate.append("{}[{}] {}: {} entries".format(name, sp, r, z.size))
                continue
            tol[z] = np.maximum(base[z], k * floor)
            rule[z] = code
    if escalate:
        raise ToleranceEscalation("sigma = 0 in a whole equation and species, no floor: {}; {}".format(
            "; ".join(escalate), OWNER))
    return Tolerance(tol, rule)


@dataclass
class Difference:
    """The first diagnostic array that differs (first_difference)."""
    name: str
    ordered: bool
    kind: str  # "values", "shape", "missing in reference", "missing in new"
    max_rel: float = float("nan")
    index: tuple = None
    scaled: bool = False

    def __str__(self):
        where = "pandf order" if self.ordered else "unordered (not placed in pandf order)"
        if self.kind != "values":
            return "{} ({}): {}".format(self.name, where, self.kind)
        what = "max difference / array max" if self.scaled else "max relative difference"
        return "{} ({}): {} {:.3e} at {}".format(self.name, where, what, self.max_rel, self.index)


def mask_dead(diag, live):
    """diag with the dead entries of each array named in live (a bool array of the array's shape, True = the entry
    reaches yldot) set to 0, as on both sides of a first_difference (owner, 2026-11-11, AIUE-176 D1: the form of the
    AIUE-92 option (b) simulation, which also drops them from the array's scale). Arrays not in live pass unchanged;
    live None returns diag. Only the localization hint uses it: no comparison of yldot is masked."""
    if live is None:
        return diag
    out = dict(diag)
    for name, keep in live.items():
        if name not in out:
            continue
        a, keep = np.asarray(out[name], dtype=float), np.asarray(keep, dtype=bool)
        if a.shape != keep.shape:
            raise ValueError("{}: live mask shape {} differs from the array's {}".format(name, keep.shape, a.shape))
        out[name] = np.where(keep, a, 0.0)
    return out


def first_difference(ref_diag, new_diag, rtol=0.0, scaled=False):
    """The first array, in PANDF_ORDER and then the others sorted, whose max relative difference |a-b|/max(|a|,|b|)
    exceeds rtol (0 = bitwise), or that is missing on one side or changed shape. None if all agree. scaled: compare
    max|a-b| over the array with the array's largest |value| instead (index: the largest |a-b|), so that round-off
    in entries that cancel to near zero does not count (owner, 2026-10-22, AIUE-89).

    A heuristic for localization, never a pass/fail decision: an UNORDERED array is reported only when no ordered one
    differs, although pandf may write it earlier (fmix, written through a call argument before fmixy). Residual
    entries that never reach yldot are masked by the caller (mask_dead through Store.diagnostic_pair, AIUE-176)."""
    names = set(ref_diag) | set(new_diag)
    ordered = [n for n in PANDF_ORDER if n in names]
    for n in ordered + sorted(names - set(PANDF_ORDER)):
        in_order = n in PANDF_ORDER
        if n not in ref_diag or n not in new_diag:
            return Difference(n, in_order, "missing in reference" if n not in ref_diag else "missing in new")
        a, b = np.asarray(ref_diag[n], dtype=float), np.asarray(new_diag[n], dtype=float)
        if a.shape != b.shape:
            return Difference(n, in_order, "shape")
        with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
            if scaled:
                diff = np.where(a == b, 0.0, np.abs(a - b))
                diff[np.isnan(diff) & ~(np.isnan(a) & np.isnan(b))] = np.inf
                diff[np.isnan(diff)] = 0.0  # NaN in both: same value for this purpose
                mag = np.maximum(np.abs(a), np.abs(b))
                top = float(np.max(np.where(np.isfinite(mag), mag, 0.0))) if diff.size else 0.0
                i = np.unravel_index(int(np.argmax(diff)), diff.shape) if diff.size else None
                d = float(diff[i]) if diff.size else 0.0
                rel = 0.0 if d == 0 else (d / top if np.isfinite(top) and top > 0 else np.inf)
                if rel > rtol:
                    return Difference(n, in_order, "values", rel, tuple(int(v) for v in i), True)
                continue
            rel = np.where(a == b, 0.0, np.abs(a - b) / np.maximum(np.abs(a), np.abs(b)))
        rel[np.isnan(rel) & ~(np.isnan(a) & np.isnan(b))] = np.inf
        rel[np.isnan(rel)] = 0.0  # NaN in both: same value for this purpose
        if rel.size and rel.max() > rtol:
            i = np.unravel_index(int(np.argmax(rel)), rel.shape)
            return Difference(n, in_order, "values", float(rel[i]), tuple(int(v) for v in i))
    return None


@dataclass
class Comparison:
    ok: bool
    n_fail: int
    fail_mask: np.ndarray
    per_block: dict  # {(equation, species): failing count}
    worst: list  # dicts: row, label, ref, new, diff, tol, ratio, rel (diff / |ref|, None at ref = 0); worst first
    imap: IndexMap

    def report(self, diag_ref=None, diag_new=None, rtol_diag=0.0, scaled=False):
        if self.ok:
            return "PASS: all {} entries within tolerance".format(self.imap.neq)
        lines = ["FAIL: {} of {} entries out of tolerance".format(self.n_fail, self.imap.neq),
                 "failing per equation: " + ", ".join("{}[{}] {}".format(e, s, n)
                                                      for (e, s), n in self.per_block.items() if n)]
        lines.append("worst entries (ratio = |new - ref| / tol; rel = (new - ref) / |ref|, n/a at ref = 0):")
        for w in self.worst:
            rel = "n/a" if w["rel"] is None else "{: .3e}".format(w["rel"])
            lines.append("  {:40s} ref {: .6e} new {: .6e} diff {: .3e} tol {:.3e} ratio {:.3g} rel {}".format(
                w["label"], w["ref"], w["new"], w["diff"], w["tol"], w["ratio"], rel))
        if diag_ref is not None and diag_new is not None:
            d = first_difference(diag_ref, diag_new, rtol_diag, scaled)
            lines.append("first differing intermediate: {}".format(d if d is not None else "none"))
        return "\n".join(lines)


def compare(new, ref, tol, imap, worst=10):
    """Full-vector comparison |new_i - ref_i| <= tol_i (PRD section 7.4); NaN and Inf in new fail.

    imap labels both vectors: the caller must first check that the run that produced new has the same index map as
    the reference (the same idx*, igyl and neq); compare only checks the lengths."""
    new, ref, tol = (np.asarray(a, dtype=float) for a in (new, ref, tol))
    for name, a in (("new", new), ("ref", ref), ("tol", tol)):
        if a.shape != (imap.neq,):
            raise ValueError("{} has shape {}, need ({},)".format(name, a.shape, imap.neq))
    if not (np.isfinite(tol).all() and (tol > 0).all()):
        raise ValueError("tol must be finite and > 0 at every entry")
    if not np.isfinite(ref).all():
        raise ValueError("ref has non-finite entries at rows {}".format(listed(np.flatnonzero(~np.isfinite(ref)) + 1)))
    with np.errstate(invalid="ignore", over="ignore"):
        diff = new - ref
        fail = ~(np.abs(diff) <= tol)
        ratio = np.abs(diff) / tol
    ratio[~np.isfinite(ratio)] = np.inf
    rows = np.flatnonzero(fail)
    rows = rows[np.argsort(-ratio[rows], kind="stable")][:worst]
    entries = [{"row": int(i) + 1, "label": imap.label(i), "ref": float(ref[i]), "new": float(new[i]),
                "diff": float(diff[i]), "tol": float(tol[i]), "ratio": float(ratio[i]),
                "rel": float(diff[i]) / abs(float(ref[i])) if ref[i] != 0 else None} for i in rows]
    per_block = {key: int(fail[r].sum()) for key, r in imap.blocks().items()}
    return Comparison(not fail.any(), int(fail.sum()), fail, per_block, entries, imap)
