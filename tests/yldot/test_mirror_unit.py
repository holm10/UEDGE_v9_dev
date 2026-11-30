"""Unit tests of make_mirror_family.py's mirror maps (tracker T236; owner, 2026-11-29).

No build: synthetic arrays. Cells (ix = 0..nx+1) mirror to nx+1-ix; up lives on the faces (face ix between cells ix
and ix+1), which mirror to nx-ix with the sign flipped, the last face nx+1 being 0; a gridue's corners 1 <-> 2 and
3 <-> 4 swap, zm -> zax - zm, bz -> -bz. Each rule has a positive and a negative case.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

import make_mirror_family as mm  # noqa: E402

NX, NY = 6, 3


def ramp(*extra):
    """A non-palindromic array (nx+2, ny+2, *extra) with distinct entries."""
    return np.arange(float(np.prod((NX + 2, NY + 2) + extra))).reshape((NX + 2, NY + 2) + extra) + 1.0


def test_cells_reverse_and_are_an_involution():
    a = ramp(2)
    m = mm.mirror_cells(a)
    assert m.shape == a.shape
    for ix in range(NX + 2):
        assert np.array_equal(m[ix], a[NX + 1 - ix])
    assert np.array_equal(mm.mirror_cells(m), a)
    assert not np.array_equal(m, a)  # negative: a non-palindrome is not its own mirror


def test_faces_shift_by_one_and_flip_sign():
    u = ramp(2)
    m = mm.mirror_faces(u)
    for ix in range(NX + 1):
        assert np.array_equal(m[ix], -u[NX - ix])
    assert np.array_equal(m[NX + 1], np.zeros_like(u[0]))  # the new face nx+1 has no partner
    assert not np.array_equal(m[:-1], -mm.mirror_cells(u)[:-1])  # negative: not the cell map
    back = mm.mirror_faces(m)
    assert np.array_equal(back[:-1], u[:-1])  # an involution on faces 0..nx (face nx+1 is lost)
    assert np.array_equal(mm.mirror_faces(u, sign=1.0)[0], u[NX])


def test_grid_corners_swap_and_z_reflects():
    a = ramp(5)
    zax = 1.5
    m = mm.mirror_grid("rm", a, zax)
    assert np.array_equal(m[..., 0], a[::-1, :, 0])
    assert np.array_equal(m[..., 1], a[::-1, :, 2]) and np.array_equal(m[..., 2], a[::-1, :, 1])
    assert np.array_equal(m[..., 3], a[::-1, :, 4]) and np.array_equal(m[..., 4], a[::-1, :, 3])
    z = mm.mirror_grid("zm", a, zax)
    assert np.array_equal(z, zax - m)
    assert np.array_equal(mm.mirror_grid("bz", a, zax), -m)
    assert np.array_equal(mm.mirror_grid("bpol", a, zax), m)  # negative: only zm and bz change their values
    assert np.array_equal(mm.mirror_grid("zm", z, zax), a)  # an involution


def test_mirrored_cell_keeps_left_of_right_ordering():
    """A slab cell's corners 1, 3 lie at smaller z than 2, 4; after the mirror (z -> zax - z) they still do."""
    z = np.zeros((NX + 2, NY + 2, 5))
    edges = np.linspace(0.0, 1.5, NX + 3)
    for ix in range(NX + 2):
        z[ix, :, [1, 3]] = edges[ix]
        z[ix, :, [2, 4]] = edges[ix + 1]
        z[ix, :, 0] = 0.5 * (edges[ix] + edges[ix + 1])
    m = mm.mirror_grid("zm", z, 1.5)
    assert (m[..., 1] < m[..., 2]).all() and (m[..., 3] < m[..., 4]).all()
    assert np.all(np.diff(m[:, 0, 0]) > 0)  # centres still increase with ix
    assert np.allclose(m[:, 0, 0], 1.5 - z[::-1, 0, 0])


def test_cut_indices_mirror():
    assert mm.mirror_cut(32, -1, 8) == (24, 33)  # T16's half slab -> the mirror (T236 probe P3)
    assert mm.mirror_cut(32, 24, 33) == (-1, 8)
    assert mm.mirror_cut(32, -1, 8) != (24, 32)  # negative: ixpt2 is nx+1, not nx


def test_state_mirror_writes_plus_zero():
    arrays = {"nis": ramp(2), "ups": np.zeros((NX + 2, NY + 2, 2)), "tes": ramp(), "tis": ramp(), "phis": ramp(),
              "ngs": ramp(1), "tgs": ramp(1)}
    arrays["ups"][1, 1, 0] = 2.0
    m = mm.mirror_state(arrays)
    assert m["ups"][NX - 1, 1, 0] == -2.0
    assert not np.signbit(m["ups"][m["ups"] == 0]).any()  # -0.0 from the sign flip written as +0.0
    assert np.array_equal(m["tes"], arrays["tes"][::-1])


def test_digest_and_differences():
    a = {"nxm": 32, "rm": ramp(5), "ixpt1": 24}
    b = {"nxm": 32, "rm": ramp(5).copy(), "ixpt1": 24}
    assert mm.digest(a) == mm.digest(b) and mm.differences(a, b) == []
    b["rm"][0, 0, 0] = np.nextafter(b["rm"][0, 0, 0], 1e9)
    assert mm.digest(a) != mm.digest(b) and mm.differences(a, b) == ["rm"]
    assert mm.differences(a, {"nxm": 32, "rm": ramp(5)}) == ["ixpt1"]  # a missing dataset counts


def test_grid_datasets_mirror_the_cut_and_shift_rm():
    g = {n: ramp(5) for n in mm.GRID_ARRAYS}
    g.update(nx=NX, ny=NY, nxm=NX, nym=NY, ixpt1=-1, ixpt2=2, iysptrx1=1, zax=1.5)
    left = mm.grid_datasets(g, 100.0, mirrored=False)
    right = mm.grid_datasets(g, 100.0, mirrored=True)
    assert (left["ixpt1"], left["ixpt2"]) == (-1, 2) and (right["ixpt1"], right["ixpt2"]) == (NX - 2, NX + 1)
    assert np.array_equal(left["rm"], g["rm"] + 100.0)
    assert np.array_equal(right["rm"], mm.mirror_grid("rm", g["rm"] + 100.0, 1.5))


@pytest.mark.parametrize("family,source", [("slab_fixrb2", "slab_fixlb2"), ("slab_fixrb1", "slab_fixlb1")])
def test_family_records_its_grid(family, source):
    """family.toml's grid_sha256 is the digest of the committed gridue.hdf5, and its cut is the mirror of the
    source family's (-1, nxcore) (no build: the file is read with h5py)."""
    import tomllib
    fdir = Path(__file__).resolve().parent / "families" / family
    toml = tomllib.loads((fdir / "family.toml").read_text())
    data = mm.read_gridue(fdir / mm.GRIDUE)
    assert mm.digest(data) == toml["source"]["grid_sha256"]
    assert toml["source"]["family"] == source
    nx = int(toml["regions"]["nx"])
    assert (int(data["ixpt1"]), int(data["ixpt2"])) == mm.mirror_cut(nx, -1, int(toml["regions"]["source"]["nxcore"]))
