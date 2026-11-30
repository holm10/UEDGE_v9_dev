"""Unit tests of mirror_check.py's row pairing, measure and table assignment (tracker T236; owner, 2026-11-29).

No build: synthetic idx arrays. Cell rows pair (ix, iy) with (nx+1-ix, iy); up rows (faces) pair ix with nx-ix with
the sign flipped, the face nx+1 unpaired. Each rule has a positive and a negative case.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

import mirror_check as mc  # noqa: E402

NX, NY = 4, 2


def idx_layout():
    """idx arrays numbering ni (2 species), up (2), te, ti, phi per cell, Fortran rows; no gas rows."""
    shape = (NX + 2, NY + 2)
    idx = {"idxn": np.zeros(shape + (2,), int), "idxu": np.zeros(shape + (2,), int), "idxte": np.zeros(shape, int),
           "idxti": np.zeros(shape, int), "idxphi": np.zeros(shape, int), "idxg": np.zeros(shape + (1,), int),
           "idxtg": np.zeros(shape + (1,), int)}
    r = 1
    for iy in range(NY + 2):
        for ix in range(NX + 2):
            for s in range(2):
                idx["idxn"][ix, iy, s] = r
                r += 1
            for s in range(2):
                idx["idxu"][ix, iy, s] = r
                r += 1
            for k in ("idxte", "idxti", "idxphi"):
                idx[k][ix, iy] = r
                r += 1
    return idx, r - 1


def test_pairs_follow_the_mirror_maps():
    idx, neq = idx_layout()
    rows = mc.rows_of(idx)
    assert len(rows) == neq
    pairs, un_l, un_r = mc.pair_rows(rows, rows, NX)
    got = {p[0]: p for p in pairs}
    _, i, j, sign = got[("idxte", 0, 1, 2)]
    assert j == rows[("idxte", 0, NX, 2)] and sign == 1.0
    _, i, j, sign = got[("idxu", 1, 1, 2)]
    assert j == rows[("idxu", 1, NX - 1, 2)] and sign == -1.0
    assert ("idxu", 0, NX + 1, 0) in un_l and ("idxu", 0, NX + 1, 0) in un_r  # face nx+1: no partner
    assert not any(k[0] != "idxu" for k in un_l)  # negative: every cell row has a partner
    assert len(pairs) == neq - 2 * (NY + 2)


def test_measure_with_a_block_floor():
    idx, neq = idx_layout()
    rows = mc.rows_of(idx)
    pairs, _, _ = mc.pair_rows(rows, rows, NX)
    yl = np.arange(1.0, neq + 1.0)
    yr = np.empty(neq)
    for key, i, j, sign in pairs:
        yr[j] = sign * yl[i]
    assert max(m[3] for m in mc.measure(pairs, yl, yr)) == 0.0
    k = next(p for p in pairs if p[0] == ("idxti", 0, 2, 1))
    yr[k[2]] *= 1 + 1e-6
    m = {x[0]: x[3] for x in mc.measure(pairs, yl, yr)}
    assert 9e-7 < m[("idxti", 0, 2, 1)] < 1.1e-6
    yl0 = yl.copy()
    yl0[k[1]], yr[k[2]] = 0.0, 1e-30  # both near zero: the block floor keeps the measure small
    m = {x[0]: x[3] for x in mc.measure(pairs, yl0, yr)}
    assert m[("idxti", 0, 2, 1)] < 1e-10
    yr[k[2]] = 1.0  # negative: a real difference at a zero row is not hidden by the floor
    m = {x[0]: x[3] for x in mc.measure(pairs, yl0, yr)}
    assert m[("idxti", 0, 2, 1)] == 1.0


def test_table_assignment():
    table = [{"id": "R2", "blocks": ["idxu"], "ix": [0]}, {"id": "TI", "blocks": ["idxti"]},
             {"id": "N1", "blocks": ["idxn"], "species": [1], "iy": [0]}]
    assert mc.explain(("idxu", 0, 0, 3), table) == "R2"
    assert mc.explain(("idxu", 0, 1, 3), table) is None  # outside the ix list
    assert mc.explain(("idxti", 0, 7, 7), table) == "TI"
    assert mc.explain(("idxn", 1, 3, 0), table) == "N1"
    assert mc.explain(("idxn", 0, 3, 0), table) is None  # another species


def test_beyond_the_suite_tolerance():
    idx, neq = idx_layout()
    rows = mc.rows_of(idx)
    pairs, _, _ = mc.pair_rows(rows, rows, NX)
    yl = np.arange(1.0, neq + 1.0)
    yr = np.empty(neq)
    for key, i, j, sign in pairs:
        yr[j] = sign * yl[i]
    rtol = {"ni": 1e-10, "up": 1e-10, "te": 1e-10, "ti": 1e-10, "phi": 1e-10, "ng": 1e-10, "tg": 1e-10}
    sigma = np.zeros(neq)
    assert mc.beyond_tolerance(pairs, yl, yr, sigma, rtol, 100.0) == {}
    k = next(p for p in pairs if p[0] == ("idxte", 0, 3, 1))
    yr[k[2]] = yl[k[1]] * (1 + 1e-8)  # 100 x rtol
    over = mc.beyond_tolerance(pairs, yl, yr, sigma, rtol, 100.0)
    assert list(over) == [("idxte", 0, 3, 1)] and 90 < over[("idxte", 0, 3, 1)][2] < 110
    sigma[k[2]] = yl[k[1]] * 1e-9  # k * sigma = 1e-7 relative covers it
    assert mc.beyond_tolerance(pairs, yl, yr, sigma, rtol, 100.0) == {}
    sigma[k[2]] = 0.0  # the threshold is tol itself: 1.5 x tol is beyond it, 0.5 x tol is not
    yr[k[2]] = yl[k[1]] * (1 + 1.5e-10)
    over = mc.beyond_tolerance(pairs, yl, yr, sigma, rtol, 100.0)
    assert list(over) == [("idxte", 0, 3, 1)] and 1.4 < over[("idxte", 0, 3, 1)][2] < 1.6
    yr[k[2]] = yl[k[1]] * (1 + 0.5e-10)
    assert mc.beyond_tolerance(pairs, yl, yr, sigma, rtol, 100.0) == {}


def test_parse_set():
    assert mc.parse_set(["cpgx=0.0", "methu=22"]) == [("cpgx", 0.0), ("methu", 22)]
    try:
        mc.parse_set(["cpgx"])
    except mc.mm.Stop as e:
        assert e.code == 2
    else:
        raise AssertionError("--set without a value must be refused")
