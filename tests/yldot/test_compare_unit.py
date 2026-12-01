"""Unit tests of harness/compare.py (AIUE-83): index truth, regions, the per-entry tolerance rule with its floor and
fallbacks (PRD section 7.4, safeguard (a)) and the comparator. Pure Python on synthetic index arrays built the way
bbb/convert.m builds them; no uedge import, no child process.
"""
import re
import tomllib

import numpy as np
import pytest

from yldot.harness import FAMILIES
from yldot.harness.compare import (EQUATIONS, PANDF_ORDER, REGIONS, RESIDUAL_ROWS, RULE_FAMILY, RULE_OWN,
                                   RULE_REGION, SWITCHES, UNORDERED, IndexTruthError, ToleranceEscalation,
                                   check_masks, check_order, check_regions, compare, expected_rows, first_difference,
                                   index_map, layout_rows, layout_sha, mapping, mask_dead, midplane_nxc, region_cells,
                                   region_of, row_keys, tolerances)

NX, NY, NISP, NUSP, NGSP = 3, 2, 2, 1, 1
SPEC = {"nx": NX, "ny": NY, "ix_inner_leg": [1, 1], "ix_core": [2, 2], "ix_outer_leg": [3, 3], "iy_closed": [1, 1],
        "iy_open": [2, 2], "source": {"ixpt1": 1, "ixpt2": 2, "iysptrx": 1},
        "cells": {"guard": 14, "core": 1, "pf": 2, "inner_leg": 1, "sol": 1, "outer_leg": 1}}


def make_data(bcl=(1, 1, 1, 1), phi_off=((0, 0), (4, 3)), edit=None):
    """A result dict as state.py returns it: masks, then idx*/igyl filled in convert.m's loop order (iy outer, ix
    inner; per cell ni, up, te, ti, ng, tg, phi). isuponxy has nisp slices, as in bbb/bbb.v:237; ng and tg are off;
    phi is off at phi_off. edit(masks): changes to the masks, for another equation set (T24)."""
    shape = (NX + 2, NY + 2)
    masks = {"isnionxy": np.ones(shape + (NISP,), int), "isuponxy": np.ones(shape + (NISP,), int),
             "isteonxy": np.ones(shape, int), "istionxy": np.ones(shape, int),
             "isngonxy": np.zeros(shape + (NGSP,), int), "istgonxy": np.zeros(shape + (NGSP,), int),
             "isphionxy": np.ones(shape, int)}
    for c in phi_off:
        masks["isphionxy"][c] = 0
    if edit:
        edit(masks)
    idx = {"idxn": np.zeros(shape + (NISP,), int), "idxu": np.zeros(shape + (NUSP,), int),
           "idxte": np.zeros(shape, int), "idxti": np.zeros(shape, int), "idxg": np.zeros(shape + (NGSP,), int),
           "idxtg": np.zeros(shape + (NGSP,), int), "idxphi": np.zeros(shape, int)}
    igyl = np.zeros((200, 2), int)
    iv = 0
    ixmn, ixmx, iymn, iymx = bcl
    for iy in range(1 - iymn, NY + iymx + 1):
        for ix in range(1 - ixmn, NX + ixmx + 1):
            slots = [("idxn", "isnionxy", s) for s in range(NISP)] + [("idxu", "isuponxy", s) for s in range(NUSP)]
            slots += [("idxte", "isteonxy", None), ("idxti", "istionxy", None)]
            slots += [("idxg", "isngonxy", s) for s in range(NGSP)] + [("idxtg", "istgonxy", s) for s in range(NGSP)]
            slots += [("idxphi", "isphionxy", None)]
            for name, mask, s in slots:
                cell = (ix, iy) if s is None else (ix, iy, s)
                if masks[mask][cell] == 1:
                    iv += 1
                    idx[name][cell] = iv
                    igyl[iv - 1] = (ix, iy)
    grid = {"nx": np.array(NX), "ny": np.array(NY), "ixmnbcl": np.array(ixmn), "ixmxbcl": np.array(ixmx),
            "iymnbcl": np.array(iymn), "iymxbcl": np.array(iymx), "mhdgeo": np.array(1), "nxpt": np.array(1),
            "iysptrx": np.array(1), "ixpt1": np.array([1]), "ixpt2": np.array([2]), "ixlb": np.array([0]),
            "ixrb": np.array([NX]), "nxcore": np.zeros((30, 2), int), "nxleg": np.zeros((30, 2), int),
            "nycore": np.zeros(30, int), "nysol": np.zeros(30, int), "geometry": "snull"}
    return dict(idx, neq=iv, igyl=igyl, masks=masks, grid=grid)


def family_regions(name):
    with open(FAMILIES / name / "family.toml", "rb") as f:
        return tomllib.load(f)["regions"]


def other_set(masks):
    """Another equation set than make_data's: te off everywhere, ti off in one cell, ng and tg on (tg not in a cell)."""
    masks["isteonxy"][:] = 0
    masks["istionxy"][2, 1] = 0
    masks["isngonxy"][:] = 1
    masks["istgonxy"][:] = 1
    masks["istgonxy"][3, 2, 0] = 0


# ---------------------------------------------------------------- index truth


def test_bijection_accepted():
    d = make_data()
    imap = index_map(d, SPEC)
    assert imap.neq == d["neq"] == 5 * 4 * (NISP + NUSP + 3) - 2  # ni x2, up, te, ti, phi; phi off at 2 cells
    for name, eq, sp in (("idxn", "ni", 2), ("idxu", "up", 1), ("idxte", "te", 1), ("idxphi", "phi", 1)):
        a = d[name] if d[name].ndim == 3 else d[name][..., None]
        for (ix, iy) in [(0, 0), (2, 1), (4, 3)]:
            row = a[ix, iy, sp - 1]
            if row:
                i = row - 1
                assert (imap.eq[i], imap.species[i], imap.ix[i], imap.iy[i]) == (eq, sp, ix, iy)
                assert imap.region[i] == region_of(ix, iy, SPEC)
    assert set(imap.blocks()) == {("ni", 1), ("ni", 2), ("up", 1), ("te", 1), ("ti", 1), ("phi", 1)}
    assert sum(r.size for r in imap.groups().values()) == imap.neq
    assert imap.label(int(d["idxte"][2, 1]) - 1) == "te[1] ix=2 iy=1 core (row {})".format(d["idxte"][2, 1])


def reject(d, *words):
    with pytest.raises(IndexTruthError) as e:
        index_map(d)
    msg = str(e.value)
    assert "ask the epic owner" in msg
    for w in words:
        assert w in msg, msg
    return msg


@pytest.mark.parametrize("a,b", [(("idxn", (1, 1, 0)), ("idxn", (2, 1, 0))),
                                 (("idxte", (1, 1)), ("idxn", (3, 2, 1))),
                                 (("idxphi", (0, 1)), ("idxu", (4, 3, 0))),
                                 (("idxte", (1, 1)), ("idxte", (1, 2)))])  # same ix: only igyl's iy can catch it
def test_permuted_map_rejected(a, b):
    """The deliberately permuted map: two rows exchanged between cells keep a bijection, igyl catches them."""
    d = make_data()
    (na, ca), (nb, cb) = a, b
    d[na][ca], d[nb][cb] = d[nb][cb], d[na][ca]
    reject(d, "igyl disagrees")


def test_duplicate_and_missing_rejected():
    d = make_data()
    d["idxti"][1, 1] = d["idxte"][1, 1]
    reject(d, "claimed more than once", "claimed by no active cell")


@pytest.mark.parametrize("value,word", [(0, "outside 1.."), (-3, "outside 1.."), (10 ** 6, "outside 1..")])
def test_row_out_of_range_rejected(value, word):
    d = make_data()
    d["idxn"][2, 2, 1] = value
    reject(d, word, "claimed by no active cell")


def test_stale_index_at_inactive_cell_rejected():
    d = make_data()
    d["idxg"][2, 2, 0] = 7  # ng is off everywhere
    reject(d, "idxg[1] holds a row number at 1 inactive cells")
    d = make_data()
    d["idxphi"][0, 0] = 9  # phi is off at (0, 0)
    reject(d, "idxphi[1] holds a row number")


@pytest.mark.parametrize("delta", [-1, 1])
def test_wrong_neq_rejected(delta):
    d = make_data()
    d["neq"] += delta
    reject(d, "outside 1.." if delta < 0 else "claimed by no active cell")


def test_igyl_too_short_rejected():
    d = make_data()
    d["igyl"] = d["igyl"][:10]
    reject(d, "igyl has shape")


def test_mask_slices_past_the_idx_bound_ignored():
    """isuponxy has nisp slices, idxu nusp: convert.m reads only 1..nusp (d_c: nisp 8, nusp 2)."""
    d = make_data()
    d["masks"]["isuponxy"][..., 1] = 0  # never read
    assert index_map(d).neq == d["neq"]
    d["masks"]["isuponxy"] = d["masks"]["isuponxy"][..., :0]  # fewer slices than idxu: does not fit
    reject(d, "do not fit")


def test_loop_range_from_bcl():
    """ixmnbcl = 0: convert.m starts at ix = 1, so ix = 0 is inactive whatever the mask says."""
    d = make_data(bcl=(0, 1, 1, 1))
    imap = index_map(d)
    assert imap.ix.min() == 1
    d["idxte"][0, 1] = 1
    reject(d, "idxte[1] holds a row number")


# ---------------------------------------------------------------- regions


@pytest.mark.toml_only
@pytest.mark.parametrize("family", ["d_only", "d_mols", "ortho", "d_c", "slab_phi", "large_dd2c", "dnull_imp2",
                                    "imp7", "d_mols_tg", "d_only_tg", "sf105_imp6", "sf75_imp6", "dnbot_d",
                                    "slab_fixlb2", "slab_fixlb1", "limiter_d", "sf45_imp6", "sf15_imp6",
                                    "sf15a_imp6", "sf165_imp6", "sf75i_imp6"])
def test_family_regions_counts(family):
    spec = family_regions(family)
    check_regions(spec)
    assert region_cells(spec) == {r: int(spec["cells"].get(r, 0)) for r in REGIONS}


# The circular annulus (mhdgeo = 2; owner, 2026-11-29, T15): the mhdgeo = 1 rule with ixpt1 = 0, ixpt2 = nx, no legs
ANNULUS = {"nx": 4, "ny": 3, "ix_inner_leg": [1, 0], "ix_core": [1, 4], "ix_outer_leg": [5, 4], "iy_closed": [1, 1],
           "iy_open": [2, 3], "source": {"ixpt1": 0, "ixpt2": 4, "iysptrx": 1},
           "cells": {"guard": 18, "core": 4, "sol": 8}}


def annulus_grid(mhdgeo=2):
    return {"nx": np.array(4), "ny": np.array(3), "mhdgeo": np.array(mhdgeo), "nxpt": np.array(1),
            "ixpt1": np.array([0]), "ixpt2": np.array([4]), "iysptrx": np.array(1),
            "nxcore": np.array([[2, 2]]), "nxleg": np.array([[0, 0]]), "nycore": np.array([1])}


def test_annulus_regions_take_the_mhdgeo1_rule():
    check_regions(ANNULUS, annulus_grid())
    assert [region_of(ix, 1, ANNULUS) for ix in range(6)] == ["guard"] + ["core"] * 4 + ["guard"]
    assert [region_of(ix, 2, ANNULUS) for ix in range(6)] == ["guard"] + ["sol"] * 4 + ["guard"]


def test_annulus_refuses_the_half_mesh_source():
    spec = dict(ANNULUS, source={"nxcore": 4, "nxleg": 0, "nycore": 1}, ix_outer_leg=[5, 4])
    with pytest.raises(IndexTruthError, match="mhdgeo = 2 but"):
        check_regions(spec, annulus_grid())


def test_slab_grid_still_refuses_the_mhdgeo1_source():
    with pytest.raises(IndexTruthError, match="mhdgeo = -1 but"):
        check_regions(ANNULUS, annulus_grid(mhdgeo=-1))


def test_region_of_synthetic():
    assert [region_of(ix, 1, SPEC) for ix in range(5)] == ["guard", "pf", "core", "pf", "guard"]
    assert [region_of(ix, 2, SPEC) for ix in range(5)] == ["guard", "inner_leg", "sol", "outer_leg", "guard"]
    assert region_of(2, 0, SPEC) == region_of(2, 3, SPEC) == "guard"
    assert region_cells(SPEC) == {r: SPEC["cells"].get(r, 0) for r in REGIONS}


# An upper-primary double null, nx = 14, ny = 6: half 1 is ix 0..7 (guard 7 = ixrb(1)+1), half 2 ix 8..15 (guard
# 8 = ixlb(2)); upper separatrix iy = 2, lower iy = 4 (owner, 2026-10-21)
DNULL = {"nx": 14, "ny": 6, "ix_lower_inner_leg": [1, 2], "ix_inner_core": [3, 4], "ix_upper_inner_leg": [5, 6],
         "ix_upper_outer_leg": [9, 10], "ix_outer_core": [11, 12], "ix_lower_outer_leg": [13, 14],
         "iy_closed": [1, 2], "iy_between": [3, 4], "iy_open": [5, 6],
         "source": {"ixlb": [0, 8], "ixrb": [6, 14], "ixpt1": [2, 10], "ixpt2": [4, 12], "iysptrx1": [4, 2],
                    "iysptrx2": [2, 4]},
         "cells": {"guard": 56, "core": 8, "pf_upper": 8, "pf_lower": 16, "sol_between": 16, "sol": 8,
                   "lower_inner_leg": 4, "upper_inner_leg": 4, "upper_outer_leg": 4, "lower_outer_leg": 4}}


def dnull_grid(spec=DNULL):
    g = {"nx": np.array(spec["nx"]), "ny": np.array(spec["ny"]), "mhdgeo": np.array(1), "nxpt": np.array(2)}
    g.update({k: np.array(v) for k, v in spec["source"].items()})
    return g


def test_dnull_region_of_synthetic():
    g, pl, pu, c, sb = "guard", "pf_lower", "pf_upper", "core", "sol_between"
    closed = [g, pl, pl, c, c, pu, pu, g, g, pu, pu, c, c, pl, pl, g]
    between = [g, pl, pl, sb, sb, sb, sb, g, g, sb, sb, sb, sb, pl, pl, g]
    li, ui, uo, lo = "lower_inner_leg", "upper_inner_leg", "upper_outer_leg", "lower_outer_leg"
    open_ = [g, li, li, "sol", "sol", ui, ui, g, g, uo, uo, "sol", "sol", lo, lo, g]
    for iy, want in ((1, closed), (2, closed), (3, between), (4, between), (5, open_), (6, open_)):
        assert [region_of(ix, iy, DNULL) for ix in range(16)] == want, iy
    assert {region_of(ix, iy, DNULL) for ix in range(16) for iy in (0, 7)} == {"guard"}
    assert region_cells(DNULL) == {r: DNULL["cells"].get(r, 0) for r in REGIONS}
    check_regions(DNULL)
    check_regions(DNULL, dnull_grid())


def test_dnull_connected_has_no_band():
    src = dict(DNULL["source"], iysptrx1=[3, 3], iysptrx2=[3, 3])
    spec = dict(DNULL, source=src, iy_closed=[1, 3], iy_between=[], iy_open=[4, 6],
                cells={"guard": 56, "core": 12, "pf_upper": 12, "pf_lower": 12, "sol": 12, "lower_inner_leg": 6,
                       "upper_inner_leg": 6, "upper_outer_leg": 6, "lower_outer_leg": 6})
    check_regions(spec, dnull_grid(spec))
    assert region_cells(spec)["sol_between"] == 0
    without = {k: v for k, v in spec.items() if k != "iy_between"}
    with pytest.raises(IndexTruthError, match=r"\['iy_between'\] missing"):
        check_regions(without)


@pytest.mark.parametrize("key,value,word", [
    ("ix_outer_core", [11, 13], "the owner's rule gives"),
    ("iy_between", [3, 5], "the owner's rule gives"),
    ("cells", dict(DNULL["cells"], guard=55), "differ from the recorded cells"),
    ("source", dict(DNULL["source"], iysptrx1=[2, 4], iysptrx2=[4, 2]), "upper X-point primary"),
    ("source", dict(DNULL["source"], iysptrx1=[4, 3]), "upper X-point primary"),
    ("source", dict(DNULL["source"], ixlb=[1, 8]), "upper X-point primary")])
def test_bad_dnull_regions_rejected(key, value, word):
    with pytest.raises(IndexTruthError, match=word):
        check_regions(dict(DNULL, **{key: value}))


# A snowflake105 mesh (owner, 2026-11-28, T21), nx = 14, ny = 6: half 1 ix 0..7 (guard 7 = ixrb(1)+1), half 2
# ix 8..15 (guard 8 = ixlb(2)); inner separatrix iy = 2 (iysptrx1(1) = iysptrx2(2)), outer iy = 4
SF105 = {"nx": 14, "ny": 6, "rule": "snowflake105", "ix_a1": [1, 1], "ix_x": [2, 2], "ix_core": [3, 4],
         "ix_b1": [5, 6], "ix_b2": [9, 11], "ix_a2": [12, 14], "iy_inner": [1, 2], "iy_between": [3, 4],
         "iy_open": [5, 6],
         "source": {"ixlb": [0, 8], "ixrb": [6, 14], "ixpt1": [1, 4], "ixpt2": [2, 11], "iysptrx1": [2, 4],
                    "iysptrx2": [4, 2]},
         "cells": {"guard": 56, "core": 8, "pf_a": 8, "pf_b": 12, "between": 20, "sol": 24}}


def test_sf105_region_of_synthetic():
    g, a, b, c, w, s = "guard", "pf_a", "pf_b", "core", "between", "sol"
    inner = [g, a, b, c, c, b, b, g, g, b, b, b, a, a, a, g]
    between = [g, w, w, c, c, w, w, g, g, w, w, w, w, w, w, g]
    open_ = [g, s, s, s, s, s, s, g, g, s, s, s, s, s, s, g]
    for iy, want in ((1, inner), (2, inner), (3, between), (4, between), (5, open_), (6, open_)):
        assert [region_of(ix, iy, SF105) for ix in range(16)] == want, iy
    assert {region_of(ix, iy, SF105) for ix in range(16) for iy in (0, 7)} == {"guard"}
    assert region_cells(SF105) == {r: SF105["cells"].get(r, 0) for r in REGIONS}
    check_regions(SF105)
    check_regions(SF105, sf_grid(SF105))


@pytest.mark.parametrize("key,value,word", [
    ("ix_core", [3, 5], "the owner's rule gives"),
    ("iy_between", [3, 5], "the owner's rule gives"),
    ("cells", dict(SF105["cells"], pf_b=11), "differ from the recorded cells"),
    ("source", dict(SF105["source"], iysptrx1=[4, 2], iysptrx2=[2, 4]), "rule needs"),  # the outer one inside
    ("source", dict(SF105["source"], iysptrx2=[4, 3]), "rule needs"),
    ("source", dict(SF105["source"], ixpt2=[1, 11]), "rule needs"),  # no x segment
    ("source", dict(SF105["source"], ixlb=[1, 8]), "rule needs")])
def test_bad_sf105_regions_rejected(key, value, word):
    with pytest.raises(IndexTruthError, match=word):
        check_regions(dict(SF105, **{key: value}))


def test_sf105_needs_its_rule():
    """Without rule = "snowflake105" the same source is read by the double-null rule, which refuses it (the outer
    separatrix iysptrx2(1) lies beyond iysptrx1(1)); with it, a missing segment key is reported."""
    with pytest.raises(IndexTruthError, match="upper X-point primary"):
        check_regions({k: v for k, v in SF105.items() if k != "rule"})
    with pytest.raises(IndexTruthError, match=r"\['ix_x'\] missing"):
        check_regions({k: v for k, v in SF105.items() if k != "ix_x"})


def sf_grid(spec):
    """The live grid of a snowflake [regions] spec: the two-half grid with com.geometry = the rule (Forthon's padded
    string, as state.GRID reads it)."""
    return dict(dnull_grid(spec), geometry=np.array(spec["rule"].ljust(16).encode()))


# A snowflake75 mesh (owner, 2026-11-30, T237), nx = 14, ny = 6: half 1 ix 0..7 (guard 7), half 2 ix 8..15 (guard 8);
# segments a1 1, core 2-3, x 4, b1 5-6 | b2 9-11, a2 12-14; inner separatrix iy = 2 (iysptrx1(2) = iysptrx2(2)),
# outer iy = 4 (iysptrx1(1) = iysptrx2(1))
SF75 = {"nx": 14, "ny": 6, "rule": "snowflake75", "ix_a1": [1, 1], "ix_core": [2, 3], "ix_x": [4, 4],
        "ix_b1": [5, 6], "ix_b2": [9, 11], "ix_a2": [12, 14], "iy_inner": [1, 2], "iy_between": [3, 4],
        "iy_open": [5, 6],
        "source": {"ixlb": [0, 8], "ixrb": [6, 14], "ixpt1": [1, 4], "ixpt2": [3, 11], "iysptrx1": [4, 2],
                   "iysptrx2": [4, 2]},
        "cells": {"guard": 56, "core": 8, "pf_a": 10, "pf_b": 10, "between": 20, "sol": 24}}


def test_sf75_region_of_synthetic():
    """pf_a chains a1 > x > a2 and pf_b b2 > b1 in the inner rows: the one-cell segment x is pf_a (in 105 it is
    pf_b); the core sits between a1 and x."""
    g, a, b, c, w, s = "guard", "pf_a", "pf_b", "core", "between", "sol"
    inner = [g, a, c, c, a, b, b, g, g, b, b, b, a, a, a, g]
    between = [g, w, c, c, w, w, w, g, g, w, w, w, w, w, w, g]
    open_ = [g, s, s, s, s, s, s, g, g, s, s, s, s, s, s, g]
    for iy, want in ((1, inner), (2, inner), (3, between), (4, between), (5, open_), (6, open_)):
        assert [region_of(ix, iy, SF75) for ix in range(16)] == want, iy
    assert {region_of(ix, iy, SF75) for ix in range(16) for iy in (0, 7)} == {"guard"}
    assert region_cells(SF75) == {r: SF75["cells"].get(r, 0) for r in REGIONS}
    check_regions(SF75)
    check_regions(SF75, sf_grid(SF75))


@pytest.mark.parametrize("key,value,word", [
    ("ix_core", [2, 4], "the owner's rule gives"),
    ("iy_between", [3, 5], "the owner's rule gives"),
    ("cells", dict(SF75["cells"], pf_a=11), "differ from the recorded cells"),
    ("source", dict(SF75["source"], iysptrx1=[2, 4], iysptrx2=[2, 4]), "rule needs"),  # the outer one inside
    ("source", dict(SF75["source"], iysptrx2=[4, 3]), "rule needs"),
    ("source", dict(SF75["source"], ixpt1=[1, 3]), "rule needs"),  # no x segment
    ("source", dict(SF75["source"], ixlb=[1, 8]), "rule needs")])
def test_bad_sf75_regions_rejected(key, value, word):
    with pytest.raises(IndexTruthError, match=word):
        check_regions(dict(SF75, **{key: value}))


def test_sf75_needs_its_rule():
    """Without the rule the double-null rule refuses the SF75 source; the snowflake105 rule refuses it too (its
    separatrices pair the other way round)."""
    with pytest.raises(IndexTruthError, match="upper X-point primary"):
        check_regions({k: v for k, v in SF75.items() if k != "rule"})
    with pytest.raises(IndexTruthError, match="snowflake105 source .* rule needs"):
        check_regions(dict(SF75, rule="snowflake105"))


# A snowflake45 mesh (owner, 2026-11-30, T300 D3), nx = 14, ny = 6: the segments of SF75 (a1 1, core 2-3, x 4, b1 5-6 |
# b2 9-11, a2 12-14) with the separatrices the other way round: inner iy = 2 in half 1 (iysptrx1(1) = iysptrx2(1)),
# outer iy = 4 in half 2 (iysptrx1(2) = iysptrx2(2))
SF45 = {"nx": 14, "ny": 6, "rule": "snowflake45", "ix_a1": [1, 1], "ix_core": [2, 3], "ix_x": [4, 4],
        "ix_b1": [5, 6], "ix_b2": [9, 11], "ix_a2": [12, 14], "iy_inner": [1, 2], "iy_between": [3, 4],
        "iy_open": [5, 6],
        "source": {"ixlb": [0, 8], "ixrb": [6, 14], "ixpt1": [1, 4], "ixpt2": [3, 11], "iysptrx1": [2, 4],
                   "iysptrx2": [2, 4]},
        "cells": {"guard": 56, "core": 4, "pf_a": 10, "pf_b": 20, "between": 14, "sol": 24}}

# A snowflake15 mesh (T300 D3), nx = 14, ny = 6: a core segment per half, a1 1, core1 2-3, b1 4-6 | b2 9-10,
# core2 11-12, a2 13-14; inner iy = 2 (iysptrx1(1) = iysptrx2(2)), outer iy = 4 (iysptrx2(1) = iysptrx1(2))
SF15 = {"nx": 14, "ny": 6, "rule": "snowflake15", "ix_a1": [1, 1], "ix_core1": [2, 3], "ix_b1": [4, 6],
        "ix_b2": [9, 10], "ix_core2": [11, 12], "ix_a2": [13, 14], "iy_inner": [1, 2], "iy_between": [3, 4],
        "iy_open": [5, 6],
        "source": {"ixlb": [0, 8], "ixrb": [6, 14], "ixpt1": [1, 10], "ixpt2": [3, 12], "iysptrx1": [2, 4],
                   "iysptrx2": [4, 2]},
        "cells": {"guard": 56, "core": 8, "pf_a": 6, "pf_b": 20, "between": 14, "sol": 24}}

# A snowflake165 mesh (T300 D3): SF15's segments with the separatrix pairs swapped, inner iy = 2 (iysptrx2(1) =
# iysptrx1(2)), outer iy = 4 (iysptrx1(1) = iysptrx2(2))
SF165 = dict(SF15, rule="snowflake165", source=dict(SF15["source"], iysptrx1=[4, 2], iysptrx2=[2, 4]),
             cells={"guard": 56, "core": 8, "pf_a": 12, "pf_b": 10, "between": 18, "sol": 24})


def test_sf45_region_of_synthetic():
    """Rows 1..yi: pf_a chains a1 > x > a2, pf_b b2 > b1, core a closed ring; rows yi+1..yo: a1, core, x, a2 are
    between, b2 > b1 is still pf_b (the outer separatrix belongs to half 2)."""
    g, a, b, c, w, s = "guard", "pf_a", "pf_b", "core", "between", "sol"
    inner = [g, a, c, c, a, b, b, g, g, b, b, b, a, a, a, g]
    between = [g, w, w, w, w, b, b, g, g, b, b, b, w, w, w, g]
    open_ = [g, s, s, s, s, s, s, g, g, s, s, s, s, s, s, g]
    for iy, want in ((1, inner), (2, inner), (3, between), (4, between), (5, open_), (6, open_)):
        assert [region_of(ix, iy, SF45) for ix in range(16)] == want, iy
    assert {region_of(ix, iy, SF45) for ix in range(16) for iy in (0, 7)} == {"guard"}
    assert region_cells(SF45) == {r: SF45["cells"].get(r, 0) for r in REGIONS}
    check_regions(SF45)
    check_regions(SF45, sf_grid(SF45))


def test_sf15_region_of_synthetic():
    """Rows 1..yi: pf_a chains a1 > a2, pf_b b2 > b1, core1 > core2 a closed ring; rows yi+1..yo: a1, core1, core2, a2
    are between, b2 > b1 is still pf_b."""
    g, a, b, c, w, s = "guard", "pf_a", "pf_b", "core", "between", "sol"
    inner = [g, a, c, c, b, b, b, g, g, b, b, c, c, a, a, g]
    between = [g, w, w, w, b, b, b, g, g, b, b, w, w, w, w, g]
    open_ = [g, s, s, s, s, s, s, g, g, s, s, s, s, s, s, g]
    for iy, want in ((1, inner), (2, inner), (3, between), (4, between), (5, open_), (6, open_)):
        assert [region_of(ix, iy, SF15) for ix in range(16)] == want, iy
    assert region_cells(SF15) == {r: SF15["cells"].get(r, 0) for r in REGIONS}
    check_regions(SF15)
    check_regions(SF15, sf_grid(SF15))


def test_sf165_region_of_synthetic():
    """Rows 1..yi as SF15; rows yi+1..yo: b2, core2, core1, b1 are between, a1 > a2 is still pf_a."""
    g, a, b, c, w, s = "guard", "pf_a", "pf_b", "core", "between", "sol"
    inner = [g, a, c, c, b, b, b, g, g, b, b, c, c, a, a, g]
    between = [g, a, w, w, w, w, w, g, g, w, w, w, w, a, a, g]
    for iy, want in ((1, inner), (2, inner), (3, between), (4, between)):
        assert [region_of(ix, iy, SF165) for ix in range(16)] == want, iy
    assert region_cells(SF165) == {r: SF165["cells"].get(r, 0) for r in REGIONS}
    check_regions(SF165)
    check_regions(SF165, sf_grid(SF165))


@pytest.mark.parametrize("spec,key,value,word", [
    (SF45, "ix_x", [4, 5], "the owner's rule gives"),
    (SF45, "cells", dict(SF45["cells"], pf_b=19), "differ from the recorded cells"),
    (SF45, "source", dict(SF45["source"], iysptrx1=[4, 2], iysptrx2=[4, 2]), "rule needs"),  # the outer one in half 1
    (SF45, "source", dict(SF45["source"], iysptrx2=[2, 3]), "rule needs"),
    (SF45, "source", dict(SF45["source"], ixpt1=[1, 3]), "rule needs"),  # no x segment
    (SF15, "ix_core2", [11, 13], "the owner's rule gives"),
    (SF15, "cells", dict(SF15["cells"], core=9), "differ from the recorded cells"),
    (SF15, "source", dict(SF15["source"], iysptrx1=[4, 2], iysptrx2=[2, 4]), "rule needs"),  # 165's pairs
    (SF15, "source", dict(SF15["source"], iysptrx2=[4, 3]), "rule needs"),
    (SF15, "source", dict(SF15["source"], ixpt1=[1, 4]), "rule needs"),  # ixpt1(2) in half 1
    (SF165, "source", dict(SF165["source"], iysptrx1=[2, 4], iysptrx2=[4, 2]), "rule needs"),  # 15's pairs
    (SF165, "iy_between", [3, 5], "the owner's rule gives")])
def test_bad_sf45_sf15_sf165_regions_rejected(spec, key, value, word):
    with pytest.raises(IndexTruthError, match=word):
        check_regions(dict(spec, **{key: value}))


@pytest.mark.parametrize("spec", [SF105, SF75, SF45, SF15, SF165], ids=lambda s: s["rule"])
def test_snowflake_two_half_identities(spec):
    """Every snowflake rule needs ixrb(2) = nx and ixlb(2) = ixrb(1) + 2, the two guard columns between the mesh
    halves (owner, 2026-11-30, T300 D8; T237's handover I1-m2 wrote + 1, off by one on every snowflake grid)."""
    check_regions(spec, sf_grid(spec))  # the control
    rb, lb = spec["source"]["ixrb"], spec["source"]["ixlb"]
    for source in (dict(spec["source"], ixrb=[rb[0], rb[1] - 1]),  # ixrb(2) = nx - 1
                   dict(spec["source"], ixrb=[rb[0] + 1, rb[1]]),  # ixlb(2) = ixrb(1) + 1
                   dict(spec["source"], ixlb=[lb[0], lb[1] + 1])):  # ixlb(2) = ixrb(1) + 3
        with pytest.raises(IndexTruthError, match=r"ixrb\(2\) = nx = 14 and ixlb\(2\) = ixrb\(1\) \+ 2"):
            check_regions(dict(spec, source=source))


def test_new_snowflake_rules_need_their_own_rule():
    """The neighbouring rules refuse each other's sources (75 reads SF45's separatrices the other way round, 165 and
    15 swap their pairs); the 15 rule reports missing per-half core segments; a 45 rule on a snowflake75 grid is
    refused by the live-geometry check."""
    with pytest.raises(IndexTruthError, match="snowflake75 source .* rule needs"):
        check_regions(dict(SF45, rule="snowflake75"))
    with pytest.raises(IndexTruthError, match="snowflake45 source .* rule needs"):
        check_regions(dict(SF75, rule="snowflake45"))
    with pytest.raises(IndexTruthError, match="snowflake165 source .* rule needs"):
        check_regions(dict(SF15, rule="snowflake165"))
    with pytest.raises(IndexTruthError, match="snowflake15 source .* rule needs"):
        check_regions(dict(SF165, rule="snowflake15"))
    with pytest.raises(IndexTruthError, match=r"\['ix_core1', 'ix_core2'\] missing"):
        check_regions(dict({k: v for k, v in SF15.items() if k not in ("ix_core1", "ix_core2")}))
    with pytest.raises(IndexTruthError, match="rule 'snowflake45' but the grid has geometry 'snowflake75'"):
        check_regions(SF45, dict(sf_grid(SF45), geometry=np.array(b"snowflake75     ")))


def test_unknown_rule_refused():
    """A rule its source does not take is refused, never read as the source's default rule (T21 handover, owner
    2026-11-29; T237): a misspelt snowflake rule on the two-half source, a snowflake rule on a single-null source."""
    with pytest.raises(IndexTruthError, match=r"'snowflake76'.*knows only \['snowflake105', 'snowflake75', "
                                              r"'snowflake45', 'snowflake15', 'snowflake165'\]"):
        check_regions(dict(SF75, rule="snowflake76"))
    with pytest.raises(IndexTruthError, match=r"'snowflake76'.*knows only"):
        region_of(1, 1, dict(SF75, rule="snowflake76"))
    with pytest.raises(IndexTruthError, match="'snowflake105'.*takes no rule"):
        check_regions(dict(SPEC, rule="snowflake105"))
    check_regions(SPEC)  # the controls: the same specs with their own rule or none
    check_regions(SF105)


def test_snowflake_rule_needs_its_geometry():
    """A snowflake rule reads its own geometry's cut map, so the live grid must have that com.geometry (T237)."""
    with pytest.raises(IndexTruthError, match="rule 'snowflake75' but the grid has geometry 'snowflake105'"):
        check_regions(SF75, dict(sf_grid(SF75), geometry=np.array(b"snowflake105    ")))
    with pytest.raises(IndexTruthError, match="rule 'snowflake105' but the grid has geometry ''"):
        check_regions(SF105, dnull_grid(SF105))
    check_regions(SF75, sf_grid(SF75))


def test_dnull_regions_against_live_grid():
    with pytest.raises(IndexTruthError, match="differ from the live grid"):
        check_regions(DNULL, dict(dnull_grid(), ixlb=np.array([0, 9])))
    with pytest.raises(IndexTruthError, match="mhdgeo = 1, nxpt = 1 but"):
        check_regions(DNULL, dict(dnull_grid(), nxpt=np.array(1), iysptrx=np.array(2)))
    with pytest.raises(IndexTruthError, match="mhdgeo = 1, nxpt = 2 but"):
        check_regions(SPEC, dict(make_data()["grid"], nxpt=np.array(2), iysptrx1=np.array([1, 1]),
                                 iysptrx2=np.array([1, 1])))


@pytest.mark.parametrize("key,value,word", [("ix_core", [2, 3], "the owner's rule gives"),
                                            ("ix_outer_leg", [3, 4], "the owner's rule gives"),
                                            ("iy_open", [3, 3], "the owner's rule gives"),
                                            ("cells", {"guard": 13}, "differ from the recorded cells"),
                                            ("source", {"ixpt1": 1, "ixpt2": 3, "iysptrx": 1}, "the owner's rule gives")])
def test_bad_regions_rejected(key, value, word):
    spec = dict(SPEC, **{key: value})
    with pytest.raises(IndexTruthError, match=word):
        check_regions(spec)


def test_regions_against_live_grid():
    d = make_data()
    check_regions(SPEC, d["grid"])
    g = dict(d["grid"], ixpt2=np.array([3]))
    with pytest.raises(IndexTruthError, match="differ from the live grid"):
        check_regions(SPEC, g)
    with pytest.raises(IndexTruthError, match="mhdgeo = -1"):
        check_regions(SPEC, dict(d["grid"], mhdgeo=np.array(-1)))


# An up/down-symmetric half (geometry = dnbot; owner, 2026-11-28, T14), nx = 10, ny = 4: X-point cuts ixpt1 = 2,
# ixpt2 = 8, separatrix iy = 2, the midplane cut nxc = nxleg(1,1) + nxcore(1,1) = 5 with guard columns 5 and 6
MIDPLANE = {"nx": 10, "ny": 4, "ix_inner_leg": [1, 2], "ix_core_inner": [3, 4], "ix_core_outer": [7, 8],
            "ix_outer_leg": [9, 10], "iy_closed": [1, 2], "iy_open": [3, 4],
            "source": {"ixpt1": 2, "ixpt2": 8, "iysptrx": 2, "nxc": 5},
            "cells": {"guard": 40, "core": 8, "pf": 8, "inner_leg": 4, "sol": 8, "outer_leg": 4}}


def midplane_grid(nxleg00=2, nxcore00=3, geometry="dnbot"):
    nxleg, nxcore = np.zeros((30, 2), int), np.zeros((30, 2), int)
    nxleg[0, 0], nxcore[0, 0], nxleg[0, 1], nxcore[0, 1] = nxleg00, nxcore00, 7, 9  # row 0 col 1: not part of nxc
    return {"nx": np.array(10), "ny": np.array(4), "mhdgeo": np.array(1), "nxpt": np.array(1),
            "ixpt1": np.array([2]), "ixpt2": np.array([8]), "iysptrx": np.array(2), "nxleg": nxleg,
            "nxcore": nxcore, "geometry": geometry}


def test_midplane_region_of_synthetic():
    g = "guard"
    closed = [g, "pf", "pf", "core", "core", g, g, "core", "core", "pf", "pf", g]
    open_ = [g, "inner_leg", "inner_leg", "sol", "sol", g, g, "sol", "sol", "outer_leg", "outer_leg", g]
    for iy, want in ((1, closed), (2, closed), (3, open_), (4, open_)):
        assert [region_of(ix, iy, MIDPLANE) for ix in range(12)] == want, iy
    assert {region_of(ix, iy, MIDPLANE) for ix in range(12) for iy in (0, 5)} == {"guard"}
    assert region_cells(MIDPLANE) == {r: MIDPLANE["cells"].get(r, 0) for r in REGIONS}
    check_regions(MIDPLANE)
    check_regions(MIDPLANE, midplane_grid())
    assert midplane_nxc(midplane_grid(nxleg00=16, nxcore00=14)) == 30


@pytest.mark.parametrize("key,value,word", [
    ("ix_core_inner", [3, 5], "the owner's rule gives"),
    ("ix_core_outer", [6, 8], "the owner's rule gives"),
    ("cells", dict(MIDPLANE["cells"], guard=39), "differ from the recorded cells"),
    ("source", dict(MIDPLANE["source"], nxc=2), "the cut inside the core"),
    ("source", dict(MIDPLANE["source"], nxc=7), "the cut inside the core"),
    ("source", dict(MIDPLANE["source"], nxc=6), "the owner's rule gives")])
def test_bad_midplane_regions_rejected(key, value, word):
    with pytest.raises(IndexTruthError, match=word):
        check_regions(dict(MIDPLANE, **{key: value}))


def test_midplane_regions_against_live_grid():
    with pytest.raises(IndexTruthError, match="differ from the live grid"):
        check_regions(MIDPLANE, midplane_grid(nxleg00=3))
    with pytest.raises(IndexTruthError, match="only for geometry = dnbot"):
        check_regions(MIDPLANE, midplane_grid(geometry="snull"))
    with pytest.raises(IndexTruthError, match="only for geometry = dnbot"):
        midplane_nxc(dict(midplane_grid(), geometry=np.array(b"snowflake105    ")))
    assert midplane_nxc(dict(midplane_grid(), geometry=np.array(b"dnbot           "))) == 5
    single = {"nx": 10, "ny": 4, "ix_inner_leg": [1, 2], "ix_core": [3, 8], "ix_outer_leg": [9, 10],
              "iy_closed": [1, 2], "iy_open": [3, 4], "source": {"ixpt1": 2, "ixpt2": 8, "iysptrx": 2},
              "cells": {"guard": 32, "core": 12, "pf": 8, "inner_leg": 4, "sol": 12, "outer_leg": 4}}
    check_regions(single, midplane_grid(geometry="snull"))
    with pytest.raises(IndexTruthError, match="geometry = dnbot but"):
        check_regions(single, midplane_grid())


def test_slab_regions_need_the_half_mesh():
    spec = family_regions("slab_phi")
    nxcore, nxleg, nycore = np.zeros((30, 2), int), np.zeros((30, 2), int), np.zeros(30, int)
    nxcore[0, 1], nxleg[0, 1], nycore[0] = 8, 24, 1
    grid = {"nx": 32, "ny": 17, "mhdgeo": np.array(-1), "nxcore": nxcore, "nxleg": nxleg, "nycore": nycore}
    check_regions(spec, grid)
    nxleg = nxleg.copy()
    nxleg[0, 0] = 2
    with pytest.raises(IndexTruthError, match="half-mesh rule"):
        check_regions(spec, dict(grid, nxleg=nxleg))


def mirrored_half(half):
    """slab_fixlb2's [regions] under the mirrored half-mesh rule (T236 Q4): leg 1..24, core 25..32."""
    return dict(half, rule="mirrored_half", ix_core=[25, 32], ix_outer_leg=[1, 24])


def mirrored_grid(**kw):
    nxcore, nxleg, nycore = np.zeros((30, 2), int), np.zeros((30, 2), int), np.zeros(30, int)
    nxcore[0, 1], nxleg[0, 1], nycore[0] = 8, 24, 1
    g = {"nx": 32, "ny": 17, "mhdgeo": np.array(1), "nxpt": np.array(1), "ixpt1": np.array([24]),
         "ixpt2": np.array([33]), "nxcore": nxcore, "nxleg": nxleg, "nycore": nycore}
    g.update(kw)
    return g


def test_mirrored_half_mesh_regions_are_the_mirror_of_the_half_mesh():
    half = family_regions("slab_fixlb2")
    spec = mirrored_half(half)
    check_regions(spec, mirrored_grid())
    for ix in range(34):
        for iy in range(19):
            assert region_of(ix, iy, spec) == region_of(33 - ix, iy, half), (ix, iy)
    assert region_of(1, 5, spec) == "outer_leg" and region_of(25, 1, spec) == "core"


def test_mirrored_half_mesh_rule_refusals():
    half = family_regions("slab_fixlb2")
    spec = mirrored_half(half)
    with pytest.raises(IndexTruthError, match="the owner's rule gives"):
        check_regions(dict(half, rule="mirrored_half"))  # the unmirrored ranges under the mirrored rule
    with pytest.raises(IndexTruthError, match="the owner's rule gives"):
        check_regions({k: v for k, v in spec.items() if k != "rule"})  # the mirrored ranges without the rule
    with pytest.raises(IndexTruthError, match="knows only"):
        check_regions(dict(half, rule="mirror"))
    with pytest.raises(IndexTruthError, match="mirrored half-mesh rule needs"):
        check_regions(spec, mirrored_grid(ixpt2=np.array([32])))
    with pytest.raises(IndexTruthError, match="mirrored half-mesh rule needs"):
        check_regions(spec, mirrored_grid(mhdgeo=np.array(-1)))


# ---------------------------------------------------------------- tolerances


@pytest.fixture
def imap():
    return index_map(make_data(), SPEC)


RTOL = {"ni": 1e-10, "up": 1e-9, "te": 1e-10, "ti": 1e-10, "phi": 1e-8}
K = 100.0


def rows_of(imap, eq, sp, region):
    return imap.groups()[(eq, sp, region)]


def test_tolerance_both_branches(imap):
    ref = np.full(imap.neq, 1.0)
    sigma = np.full(imap.neq, 1e-15)
    sigma[0] = 1e-6  # k*sigma wins
    t = tolerances(ref, sigma, RTOL, K, imap)
    assert t.tol[0] == K * 1e-6
    i = 5
    assert t.tol[i] == RTOL[imap.eq[i]] * 1.0  # rtol*|ref| wins
    assert (t.rule == RULE_OWN).all()


def test_floor_is_the_smallest_nonzero_sigma_of_the_region(imap):
    ref = np.zeros(imap.neq)
    sigma = np.full(imap.neq, 1e-12)
    guard = rows_of(imap, "te", 1, "guard")
    pf = rows_of(imap, "te", 1, "pf")
    sigma[guard] = np.linspace(3e-13, 9e-13, guard.size)
    sigma[guard[:3]] = 0.0
    sigma[pf] = 1e-16  # smaller, but another region: must not be used
    t = tolerances(ref, sigma, RTOL, K, imap)
    nonzero = sigma[guard][sigma[guard] > 0]
    assert np.all(t.tol[guard[:3]] == K * nonzero.min())
    assert np.all(t.rule[guard[:3]] == RULE_REGION)
    assert nonzero.min() < nonzero.max()  # the smallest, not the largest


def test_floor_is_at_least_rtol_ref(imap):
    ref = np.full(imap.neq, 1e3)
    sigma = np.full(imap.neq, 1e-15)
    rows = rows_of(imap, "ni", 2, "sol")
    sigma[rows] = 0.0
    t = tolerances(ref, sigma, RTOL, K, imap)
    assert np.all(t.tol[rows] == RTOL["ni"] * 1e3)  # max(rtol*|ref|, k*sigma_min,r): 1e-7 > 1e-13


def test_region_all_zero_falls_back_to_equation_and_species(imap):
    ref = np.zeros(imap.neq)
    sigma = np.full(imap.neq, 1e-12)
    block = imap.blocks()[("ti", 1)]
    sigma[block] = np.linspace(2e-12, 8e-12, block.size)
    core = rows_of(imap, "ti", 1, "core")
    sigma[core] = 0.0
    sigma[rows_of(imap, "te", 1, "pf")] = 1e-20  # another equation: must not be used
    t = tolerances(ref, sigma, RTOL, K, imap)
    family_min = sigma[block][sigma[block] > 0].min()
    assert np.all(t.tol[core] == K * family_min)
    assert np.all(t.rule[core] == RULE_FAMILY)


def test_equation_and_species_all_zero_escalates(imap):
    sigma = np.full(imap.neq, 1e-12)
    sigma[imap.blocks()[("up", 1)]] = 0.0
    with pytest.raises(ToleranceEscalation, match=r"up\[1\].*ask the epic owner"):
        tolerances(np.ones(imap.neq), sigma, RTOL, K, imap)


@pytest.mark.parametrize("bad", ["rtol", "negative", "nan", "k", "shape", "no regions", "ref nan"])
def test_tolerance_input_errors(imap, bad):
    ref, sigma, rtol, k, m = np.ones(imap.neq), np.full(imap.neq, 1e-12), dict(RTOL), K, imap
    if bad == "rtol":
        del rtol["te"]
    elif bad == "negative":
        sigma[3] = -1e-12
    elif bad == "nan":
        sigma[3] = np.nan
    elif bad == "k":
        k = 0.0
    elif bad == "shape":
        sigma = sigma[:-1]
    elif bad == "no regions":
        m = index_map(make_data())
    elif bad == "ref nan":
        ref[2] = np.nan
    with pytest.raises(ValueError):
        tolerances(ref, sigma, rtol, k, m)


# ---------------------------------------------------------------- comparison


@pytest.fixture
def case(imap):
    rng = np.random.default_rng(83)
    ref = rng.normal(size=imap.neq) * 10.0 ** rng.integers(-8, 3, imap.neq)
    sigma = np.abs(ref) * 1e-14
    sigma[::7] = 0.0
    t = tolerances(ref, sigma, RTOL, K, imap)
    return ref, t.tol


def probe_rows(imap, ref):
    """Per block: the first and last row, the largest and smallest |ref|, and a guard row (safeguard (b))."""
    out = set()
    for rows in imap.blocks().values():
        a = np.abs(ref[rows])
        out.update(int(r) for r in (rows[0], rows[-1], rows[np.argmax(a)], rows[np.argmin(a)]))
        guard = rows[imap.region[rows] == "guard"]
        out.add(int(guard[0]))
    return sorted(out)


def test_ten_tol_fails_and_names_the_entry(imap, case):
    ref, tol = case
    for i in probe_rows(imap, ref):
        for sign in (1, -1):
            new = ref.copy()
            new[i] += sign * 10 * tol[i]
            c = compare(new, ref, tol, imap)
            assert not c.ok and c.n_fail == 1
            w = c.worst[0]
            assert w["row"] == i + 1 and w["label"] == imap.label(i)
            assert "{}[{}] ix={} iy={}".format(imap.eq[i], imap.species[i], imap.ix[i], imap.iy[i]) in c.report()
            assert c.per_block[(imap.eq[i], int(imap.species[i]))] == 1


def test_tenth_tol_passes(imap, case):
    ref, tol = case
    rows = probe_rows(imap, ref)
    for sign in (1, -1):
        new = ref.copy()
        new[rows] += sign * 0.1 * tol[rows]
        assert compare(new, ref, tol, imap).ok


@pytest.mark.parametrize("value", [np.nan, np.inf, -np.inf])
def test_non_finite_fails(imap, case, value):
    ref, tol = case
    new = ref.copy()
    new[4] = value
    c = compare(new, ref, tol, imap)
    assert not c.ok and c.worst[0]["row"] == 5 and c.worst[0]["ratio"] == np.inf


def test_identical_passes(imap, case):
    ref, tol = case
    c = compare(ref.copy(), ref, tol, imap)
    assert c.ok and c.n_fail == 0 and c.report().startswith("PASS")


def test_worst_ordering_and_counts(imap, case):
    ref, tol = case
    new = ref.copy()
    picks = {3: 5.0, 40: 50.0, 77: 2.0}
    for i, f in picks.items():
        new[i] += f * tol[i]
    new[90] = np.nan
    c = compare(new, ref, tol, imap, worst=3)
    assert c.n_fail == 4 and len(c.worst) == 3
    assert [w["row"] for w in c.worst] == [91, 41, 4]
    assert sum(c.per_block.values()) == 4


def test_report_relative_difference(imap):
    """T26 m3 (PRD F11): each failing-row line also prints rel = (new - ref) / |ref|, and 'rel n/a' at ref = 0
    (owner, 2026-11-20, D1)."""
    ref = np.ones(imap.neq)
    ref[[4, 9]] = [-8.0, 0.0]
    tol = np.full(imap.neq, 1e-3)
    new = ref.copy()
    new[[4, 9]] = [-12.0, 2.0]
    c = compare(new, ref, tol, imap)
    assert [(w["row"], w["rel"]) for w in c.worst] == [(5, -0.5), (10, None)]
    lines = c.report().splitlines()
    assert lines[2] == "worst entries (ratio = |new - ref| / tol; rel = (new - ref) / |ref|, n/a at ref = 0):"
    assert lines[3:5] == [
        "  {:40s} ref -8.000000e+00 new -1.200000e+01 diff -4.000e+00 tol 1.000e-03 ratio 4e+03 rel -5.000e-01".format(
            imap.label(4)),
        "  {:40s} ref  0.000000e+00 new  2.000000e+00 diff  2.000e+00 tol 1.000e-03 ratio 2e+03 rel n/a".format(
            imap.label(9))]


@pytest.mark.parametrize("bad", ["shape", "tol zero", "tol nan", "ref nan"])
def test_compare_input_errors(imap, case, bad):
    ref, tol = case
    new, tol, ref = ref.copy(), tol.copy(), ref.copy()
    if bad == "shape":
        new = new[:-1]
    elif bad == "tol zero":
        tol[0] = 0.0
    elif bad == "tol nan":
        tol[0] = np.nan
    elif bad == "ref nan":
        ref[0] = np.nan
    with pytest.raises(ValueError):
        compare(new, ref, tol, imap)


# ---------------------------------------------------------------- first differing intermediate


def diag(**changes):
    d = {n: np.arange(6.0).reshape(2, 3) for n in ("fqp", "fnix", "resco", "fmix", "qgpar")}
    d.update(changes)
    return d


def test_pandf_order_lists_are_disjoint():
    assert not set(PANDF_ORDER) & set(UNORDERED)
    assert len(set(PANDF_ORDER)) == len(PANDF_ORDER) and len(set(UNORDERED)) == len(UNORDERED)
    assert PANDF_ORDER.index("fqp") < PANDF_ORDER.index("fnix") < PANDF_ORDER.index("resco")


def test_first_difference_follows_pandf_order():
    ref = diag()
    new = diag(resco=ref["resco"] + 1, fnix=ref["fnix"] * (1 + 1e-9), fmix=ref["fmix"] + 5)
    d = first_difference(ref, new)
    assert d.name == "fnix" and d.ordered and d.kind == "values" and d.max_rel == pytest.approx(1e-9, rel=1e-3)
    assert first_difference(ref, new, rtol=1e-6).name == "resco"
    assert first_difference(ref, diag()) is None


def test_first_difference_unordered_after_ordered():
    ref = diag()
    d = first_difference(ref, diag(qgpar=ref["qgpar"] + 1, fmix=ref["fmix"] + 1))
    assert d.name == "fmix" and not d.ordered and "unordered" in str(d)


def test_first_difference_structure_and_nan():
    ref = diag()
    new = diag()
    del new["fnix"]
    assert first_difference(ref, new).kind == "missing in new"
    assert first_difference(ref, diag(fqp=np.zeros(4))).kind == "shape"
    both = diag(fqp=np.array([np.nan, 1.0]))
    assert first_difference(both, diag(fqp=np.array([np.nan, 1.0]))) is None
    d = first_difference(diag(fqp=np.array([1.0, 1.0])), diag(fqp=np.array([np.nan, 1.0])))
    assert d.name == "fqp" and d.max_rel == np.inf and d.index == (0,)


def test_mask_dead_hides_only_dead_residual_entries():
    """AIUE-176: a dead residual entry (its yldot row algebraic or overwritten by bouncon) that differs, by a value or
    by NaN on one side, is no longer the first difference; a live one still is, and other arrays are untouched."""
    ref = diag()
    live = {"resco": np.array([[True, True, False], [True, True, False]])}
    dead = ref["resco"].copy()
    dead[0, 2] += 1.0
    dead[1, 2] = np.nan
    assert first_difference(ref, diag(resco=dead)).name == "resco"
    assert first_difference(mask_dead(ref, live), mask_dead(diag(resco=dead), live)) is None
    both = dead.copy()
    both[1, 0] += 1.0  # a live entry differs as well
    d = first_difference(mask_dead(ref, live), mask_dead(diag(resco=both), live))
    assert d.name == "resco" and d.index == (1, 0)
    fnix = ref["fnix"] + 1.0
    assert first_difference(mask_dead(ref, live), mask_dead(diag(fnix=fnix), live)).name == "fnix"
    assert mask_dead(ref, None) is ref
    same = mask_dead(ref, {"absent": np.ones((2, 3), bool)})
    assert set(same) == set(ref) and all(same[k] is ref[k] for k in ref)
    assert np.array_equal(ref["resco"], np.arange(6.0).reshape(2, 3))  # the input is not modified
    with pytest.raises(ValueError, match="shape"):
        mask_dead(ref, {"resco": np.ones(6, bool)})


def test_residual_rows_follow_the_equations():
    """RESIDUAL_ROWS names one residual per equation of EQUATIONS, with that equation's index and mask arrays."""
    assert sorted(RESIDUAL_ROWS.values()) == sorted((idx, mask) for _, idx, mask in EQUATIONS)
    assert set(RESIDUAL_ROWS) <= set(PANDF_ORDER)


def test_first_difference_scaled_ignores_cancellation_residue():
    """Round-off in an entry that cancels to near zero is a large relative difference but tiny against its array
    (macOS against the Linux references, AIUE-89): the scaled mode skips it and names the real change."""
    ref = diag(fqp=np.array([1e10, 0.0, 5.0]), resco=np.array([1e6, 2e6, 3e6]))
    new = diag(fqp=np.array([1e10, 1e-3, 5.0]), resco=np.array([1e6, -2e6, 3e6]))
    assert first_difference(ref, new, rtol=1e-8).name == "fqp"
    d = first_difference(ref, new, rtol=1e-8, scaled=True)
    assert d.name == "resco" and d.scaled and d.index == (1,) and d.max_rel == pytest.approx(4e6 / 3e6)
    assert "max difference / array max" in str(d)
    assert first_difference(ref, new, rtol=2.0, scaled=True) is None
    assert first_difference(ref, diag(fqp=ref["fqp"], resco=ref["resco"]), scaled=True) is None


def test_first_difference_scaled_nan_and_zero_arrays():
    zero = diag(fqp=np.zeros(3))
    assert first_difference(zero, diag(fqp=np.zeros(3)), scaled=True) is None
    d = first_difference(zero, diag(fqp=np.array([0.0, 1e-300, 0.0])), scaled=True)  # the scale is max of both sides
    assert d.name == "fqp" and d.max_rel == 1.0 and d.index == (1,)
    both = diag(fqp=np.array([np.nan, 1.0]))
    assert first_difference(both, diag(fqp=np.array([np.nan, 1.0])), scaled=True) is None
    d = first_difference(diag(fqp=np.array([1.0, 1.0])), diag(fqp=np.array([np.nan, 1.0])), scaled=True)
    assert d.name == "fqp" and d.max_rel == np.inf and d.index == (0,)


def test_report_names_the_first_difference(imap, case):
    ref, tol = case
    new = ref.copy()
    new[0] += 10 * tol[0]
    text = compare(new, ref, tol, imap).report(diag(), diag(fnix=diag()["fnix"] + 1))
    assert "first differing intermediate: fnix (pandf order)" in text


# ---------------------------------------------------------------- equation sets (T24)


BASE, EQSET = make_data(), make_data(edit=other_set)


@pytest.mark.parametrize("data", [BASE, EQSET, make_data(bcl=(0, 1, 1, 0), edit=other_set)])
def test_expected_rows_are_the_live_rows(data):
    imap = index_map(data, SPEC)
    assert expected_rows(data) == row_keys(imap)
    check_order(imap, data)


def test_order_check_sees_a_swap_within_one_cell():
    """Two equations' rows swapped in one cell keep the bijection and igyl (index_map's limitation): check_order fails."""
    d = make_data(edit=other_set)
    d["idxn"][1, 1, 0], d["idxtg"][1, 1, 0] = d["idxtg"][1, 1, 0], d["idxn"][1, 1, 0]
    imap = index_map(d, SPEC)
    with pytest.raises(IndexTruthError, match=r"2 rows differ, first .*ask the epic owner") as e:
        check_order(imap, d)
    assert "row {}: ('tg', 1, 1, 1) expected ('ni', 1, 1, 1)".format(d["idxtg"][1, 1, 0]) in str(e.value)


def test_order_check_sees_species_swapped_within_one_cell():
    d = make_data()
    d["idxn"][1, 1] = d["idxn"][1, 1][::-1].copy()
    with pytest.raises(IndexTruthError, match="2 rows differ"):
        check_order(index_map(d, SPEC), d)


def test_order_check_sees_another_count():
    """More masked cells than rows: expected_rows gives another number of rows than the map has."""
    d = make_data()
    imap = index_map(d, SPEC)
    d["masks"]["isphionxy"][0, 0] = 1
    with pytest.raises(IndexTruthError, match="{} rows, the masks and the grid give {}".format(
            imap.neq, imap.neq + 1)):
        check_order(imap, d)


def test_order_check_names_the_missing_or_extra_row(monkeypatch):
    """The compared rows agree and only the count differs: no "0 rows differ", the first row beyond the shorter list."""
    from yldot.harness import compare as cmp
    imap = index_map(BASE, SPEC)
    rows = row_keys(imap)
    monkeypatch.setattr(cmp, "expected_rows", lambda data: rows + [("ni", 9, 9, 9)])
    with pytest.raises(IndexTruthError, match=r"agree up to row {}; missing row \('ni', 9, 9, 9\)".format(
            len(rows))) as e:
        check_order(imap, BASE)
    assert "0 rows differ" not in str(e.value)
    monkeypatch.setattr(cmp, "expected_rows", lambda data: rows[:-1])
    with pytest.raises(IndexTruthError, match="agree up to row {}; extra row {}".format(
            len(rows) - 1, re.escape(str(rows[-1])))):
        check_order(imap, BASE)


def switches(nispmx=31, **over):
    """The live switches whose product gives make_data's masks (phi off in two cells); is<eq>on past the species."""
    shape = (NX + 2, NY + 2)
    off = {"isphioffxy": np.zeros(shape, int)}
    off["isphioffxy"][0, 0] = off["isphioffxy"][4, 3] = 1
    out = {"isnion": np.ones(nispmx, int), "isupon": np.ones(nispmx, int), "isteon": np.array(1),
           "istion": np.array(1), "isngon": np.zeros(6, int), "istgon": np.zeros(6, int), "isphion": np.array(1),
           "isnioffxy": np.zeros(shape + (NISP,), int), "isupoffxy": np.zeros(shape + (NISP,), int),
           "isteoffxy": np.zeros(shape, int), "istioffxy": np.zeros(shape, int),
           "isngoffxy": np.zeros(shape + (NGSP,), int), "istgoffxy": np.zeros(shape + (NGSP,), int), **off}
    out.update(over)
    return out


def test_masks_follow_the_switches():
    assert [m for m, _, _ in SWITCHES] == [m for _, _, m in EQUATIONS]
    check_masks(BASE["masks"], switches())


@pytest.mark.parametrize("mask, cell", [("isnionxy", (2, 1, 1)), ("isuponxy", (4, 3, 0)), ("isteonxy", (0, 0)),
                                        ("istionxy", (3, 2)), ("isngonxy", (1, 1, 0)), ("istgonxy", (1, 1, 0)),
                                        ("isphionxy", (0, 0))])
def test_mask_off_by_one_cell_fails(mask, cell):
    masks = make_data()["masks"]
    masks[mask][cell] = 1 - masks[mask][cell]
    with pytest.raises(IndexTruthError, match=r"{} differs from .* at 1 cells, first \(ix, iy, species\) \[\({}, {}"
                       .format(mask, *cell[:2])):
        check_masks(masks, switches())


def test_mask_of_a_species_past_the_rows_is_checked():
    """isuponxy has nisp slices and idxu nusp: the rows never read the last slice, the mask rule still holds in it."""
    masks = make_data()["masks"]
    masks["isuponxy"][1, 1, NISP - 1] = 0
    with pytest.raises(IndexTruthError, match="isuponxy"):
        check_masks(masks, switches())


@pytest.mark.parametrize("over", [{"isnion": np.ones(1, int)}, {"isteoffxy": np.zeros((2, 2), int)}])
def test_switches_that_do_not_fit_fail(over):
    with pytest.raises(IndexTruthError, match="do not fit"):
        check_masks(BASE["masks"], switches(**over))


def test_mapping_removed_added_and_both():
    base, imap = index_map(BASE, SPEC), index_map(EQSET, SPEC)
    i0, i1, added = mapping(base, imap)
    kb, kv = row_keys(base), row_keys(imap)
    assert [kb[i] for i in i0] == [kv[i] for i in i1]
    assert (np.diff(i0) > 0).all() and (np.diff(added) > 0).all()
    assert set(kb[i][0] for i in set(range(base.neq)) - set(i0.tolist())) == {"te", "ti"}
    assert set(kv[i][0] for i in added) == {"ng", "tg"}
    assert sorted(i1.tolist() + added.tolist()) == list(range(imap.neq))
    assert base.neq - i0.size == 20 + 1 and added.size == 2 * 20 - 1
    assert [a.tolist() for a in mapping(base, base)] == [list(range(base.neq))] * 2 + [[]]
    back = mapping(imap, base)
    assert (np.diff(back[0]) > 0).all() and back[2].size == 21


def test_mapping_is_by_meaning_not_by_row_number():
    """Two rows of the variant swapped within a cell are still paired with the default's rows of the same equation."""
    d = make_data()
    d["idxn"][1, 1, 0], d["idxte"][1, 1] = d["idxte"][1, 1], d["idxn"][1, 1, 0]
    base, imap = index_map(BASE, SPEC), index_map(d, SPEC)
    i0, i1, added = mapping(base, imap)
    assert not added.size and (i0 != i1).sum() == 2
    assert [row_keys(base)[i] for i in i0] == [row_keys(imap)[i] for i in i1]


def test_layout_sha_and_rows():
    base, imap = index_map(BASE, SPEC), index_map(EQSET, SPEC)
    assert layout_rows(base) == {"ni[1]": 20, "ni[2]": 20, "up[1]": 20, "te[1]": 20, "ti[1]": 20, "phi[1]": 18}
    assert layout_rows(imap) == {"ni[1]": 20, "ni[2]": 20, "up[1]": 20, "ti[1]": 19, "ng[1]": 20, "tg[1]": 19,
                                 "phi[1]": 18}
    d = make_data()
    d["idxn"][1, 1] = d["idxn"][1, 1][::-1].copy()  # the same rows and counts in another order
    swapped = index_map(d, SPEC)
    assert layout_rows(swapped) == layout_rows(base)
    assert len({layout_sha(m) for m in (base, imap, swapped)}) == 3
    assert layout_sha(base) == layout_sha(index_map(make_data(), None))  # regions are no part of it
