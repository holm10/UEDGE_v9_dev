"""Unit tests of make_half_slab_state.py's mapping and sanity guard (tracker T16; owner, 2026-11-28).

No build: synthetic slabs. slab_phi's plate is its ix = 0 guard column, the half slab's is ix = nx+1; a cell takes
slab_phi's value at the same distance from the plate and the same radial position. Each rule has a positive and a
negative case.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

import make_half_slab_state as hs  # noqa: E402


def slab(nx, ny, length):
    """zm, rm of a uniform slab of nx interior cells over `length` (m), guard cells on both ends; rm by row. zm
    increases with ix in both meshes (probe: slab_phi -1.5..1.5 m, the half slab 0..1.5 m); the plate is ix = 0 for
    slab_phi's left half and ix = nx+1 for the half slab."""
    z = np.linspace(0.0, length, nx + 2)
    zm = np.repeat(z[:, None], ny + 2, axis=1)
    rm = np.repeat(np.linspace(0.0, 0.04, ny + 2)[None, :], nx + 2, axis=0)
    return zm, rm


def source(nxs=8, nys=3):
    """slab_phi-like: plate at ix = 0, values depending only on the distance d from it."""
    zs, rs = slab(nxs, nys, 2.0)
    d = zs - zs[0]
    a2 = 1e19 * np.exp(-d)  # positive: log-linear
    return zs, rs, d, {"nis": np.stack([a2, 0.1 * a2], axis=2), "ups": np.stack([d, 2 * d], axis=2),
                       "tes": 10.0 + d, "tis": 20.0 + d, "ngs": a2[:, :, None].copy(),
                       "tgs": (1.0 + d)[:, :, None], "phis": 3.0 - d}


def test_values_follow_the_distance_from_the_plate():
    zs, rs, _, src = source()
    zh, rh = slab(4, 3, 1.0)  # plate at ix = nx+1, the symmetry plane at ix = 0
    out = hs.map_state(src, zs, rs, zh, rh)
    dmax = zs[zs.shape[0] // 2 - 1, 0] - zs[0, 0]  # the end of slab_phi's left half (ix 0 .. nxs/2)
    dh = np.minimum(zh[-1] - zh, dmax)  # distance of each half-slab cell from its plate; held beyond the source
    assert (zh[-1] - zh).max() > dmax  # the clamp is exercised
    np.testing.assert_allclose(out["nis"][:, :, 0], 1e19 * np.exp(-dh), rtol=1e-12)  # log-linear: exact
    np.testing.assert_allclose(out["tes"], 10.0 + dh, rtol=1e-3)  # log-linear between the nodes of a linear profile
    np.testing.assert_allclose(out["phis"], 3.0 - dh, rtol=1e-12, atol=1e-12)  # linear: exact
    assert out["nis"][-1, 0, 0] > out["nis"][0, 0, 0]  # densest at the plate, not at the symmetry plane


def test_the_flow_changes_sign():
    zs, rs, _, src = source()
    zh, rh = slab(4, 3, 1.0)
    out = hs.map_state(src, zs, rs, zh, rh)
    dh = np.minimum(zh[-1] - zh, zs[zs.shape[0] // 2 - 1, 0] - zs[0, 0])
    np.testing.assert_allclose(out["ups"][:, :, 1], -2 * dh, rtol=1e-12, atol=1e-12)
    assert not np.allclose(out["tes"], -(10.0 + dh))  # only ups flips


def test_log_only_for_positive_profiles():
    zs, rs, d, src = source()
    zh, rh = slab(5, 3, 1.3)
    sq = 1e19 * np.exp(-d)
    out = hs.map_state({"nis": sq}, zs, rs, zh, rh)
    lin = hs.map_state({"phis": sq}, zs, rs, zh, rh)  # phis: linear always
    assert not np.allclose(out["nis"], lin["phis"])
    zero = sq.copy()
    zero[3, :] = 0.0  # a profile with a zero takes the linear branch
    np.testing.assert_allclose(hs.map_state({"nis": zero}, zs, rs, zh, rh)["nis"],
                               hs.map_state({"phis": zero}, zs, rs, zh, rh)["phis"])


def test_rows_follow_the_radial_position():
    zs, rs, _, src = source(nys=3)
    a = np.repeat(np.array([1.0, 2.0, 3.0, 4.0, 5.0])[None, :], zs.shape[0], axis=0)  # value = row index + 1
    zh, rh = slab(4, 2, 1.0)  # 4 rows over the same 0..0.04 m
    out = hs.map_state({"phis": a}, zs, rs, zh, rh)  # phis: linear in the radial position
    np.testing.assert_allclose(out["phis"][0], 1.0 + np.linspace(0, 4, 4), rtol=1e-12)
    by_index = hs.map_state({"phis": a[:, :4]}, zs[:, :4], rs[:, :4], zh, rh)  # the first rows only: other values
    assert not np.allclose(by_index["phis"][0], out["phis"][0])


def test_rows_take_the_plate_columns_radius_and_their_own_length():
    """Each half-slab row reads the source row nearest to its radius at the plate column (ix = nx+1), and distances
    along that row: rows of different lengths, and a radius that differs away from the plate (T16 review I1-m2)."""
    nxs, nys = 8, 3
    lengths = 2.0 * (1.0 + 0.5 * np.arange(nys + 2))  # each source row its own length
    zs = np.stack([np.linspace(0.0, L, nxs + 2) for L in lengths], axis=1)
    rs = np.repeat(np.linspace(0.0, 0.04, nys + 2)[None, :], nxs + 2, axis=0)
    phis = (zs - zs[0]) / lengths[None, :]  # the fraction of the row's length from the plate
    zh, rh = slab(4, 1, 1.0)  # 3 rows at 0, 0.02, 0.04 m: the source rows 0, 2, 4 (not 0, 1, 2)
    rh[:-1] += 0.013  # only the plate column carries the rows' radius
    out = hs.map_state({"phis": phis}, zs, rs, zh, rh)
    jy = [0, 2, 4]
    dmax = np.array([zs[nxs // 2, j] - zs[0, j] for j in jy])  # the end of each row's left half
    dh = zh[-1] - zh  # (nx+2, 3)
    expect = np.minimum(dh, dmax[None, :]) / lengths[jy][None, :]
    np.testing.assert_allclose(out["phis"], expect, rtol=1e-12, atol=1e-12)


@pytest.mark.parametrize("name", ["nis", "tes", "tis", "ngs", "tgs", "phis", "ups"])
def test_which_profiles_interpolate_in_log(name):
    """nis, tes, tis, ngs and tgs log-linear (exact on an exponential), phis and ups linear (T16 review I1-m2)."""
    zs, rs, d, _ = source()
    zh, rh = slab(5, 3, 1.3)
    out = hs.map_state({name: 1e19 * np.exp(-d)}, zs, rs, zh, rh)[name]
    dh = np.minimum(zh[-1] - zh, zs[zs.shape[0] // 2 - 1, 0] - zs[0, 0])
    exact = 1e19 * np.exp(-dh) * (-1 if name == "ups" else 1)
    if name in ("phis", "ups"):
        assert not np.allclose(out, exact, rtol=1e-9)
    else:
        np.testing.assert_allclose(out, exact, rtol=1e-12)


def test_fixlb_values_take_the_peak_at_ix0():
    nis = np.zeros((6, 4, 2))
    nis[0, :, 0] = [1, 5, 3, 2]
    nis[0, :, 1] = [7, 1, 1, 1]
    nis[1, 2, 0] = 99  # not ix = 0: ignored
    tes = np.zeros((6, 4))
    tes[0, 1] = 2.0
    v = hs.fixlb_values({"nis": nis, "tes": tes, "tis": tes * 3}, ev=2.0)
    assert v == {"nib": [5.0, 7.0], "teb": 1.0, "tib": 3.0}


def test_guard_passes_inside_and_flags_outside():
    start = {"nis": np.full((4, 3, 2), 1e19), "tes": np.full((4, 3), 10.0), "tis": np.full((4, 3), 20.0)}
    start["nis"][0, 0, 0] = 1e18
    b = hs.guard_bounds(start)
    assert b[("nis", 0)] == (0.5e18, 2e19)
    ok = {k: v.copy() for k, v in start.items()}
    ok["tes"][1, 1] = 19.9
    assert hs.guard_failures(ok, b) == []
    spike = {k: v.copy() for k, v in start.items()}
    spike["nis"][3, 2, 0] = 1.6e24  # the planning probe's plate-corner spike
    assert hs.guard_failures(spike, b) == ["nis[0] range 1.000e+18..1.600e+24 outside 5.000e+17..2.000e+19"]
    low = {k: v.copy() for k, v in start.items()}
    low["tis"][0, 0] = 9.0
    assert len(hs.guard_failures(low, b)) == 1
    nan = {k: v.copy() for k, v in start.items()}
    nan["tes"][2, 2] = np.nan
    assert hs.guard_failures(nan, b) == ["tes[0] not finite"]


def test_zeros_are_written_positive():
    zs, rs, _, src = source()
    src["ups"][:, 1, :] = 0.0  # an up = 0 row: -res would make it -0.0
    zh, rh = slab(4, 3, 1.0)
    out = hs.map_state(src, zs, rs, zh, rh)
    zero = out["ups"] == 0
    assert zero.any() and not np.signbit(out["ups"][zero]).any()
    assert np.signbit(hs.plus_zero(np.array([-0.0, 1.0]))).tolist() == [False, False]
    assert hs.plus_zero(np.array([-2.0, 3.0])).tolist() == [-2.0, 3.0]
    live = SimpleNamespace(**{n: np.array([-0.0, 1.0]) for n in hs.LIVE.values()})  # bbb after a relax step
    snap = hs.snapshot(live)
    assert sorted(snap) == sorted(hs.STATE_VARS) and not any(np.signbit(a).any() for a in snap.values())
    live.up[1] = 5.0
    assert snap["ups"][1] == 1.0  # a copy, not the live array
