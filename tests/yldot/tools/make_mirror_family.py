"""Grid and source state of the mirrored half-slab yldot families slab_fixrb2 and slab_fixrb1 (tracker T236; owner,
2026-11-29).

Usage (from anywhere):
    python make_mirror_family.py grid <family> --from <T16 family> [--r0 100] [--out FILE] [--left FILE] [--check]
    python make_mirror_family.py state <family> --from <T16 family> --out FILE

bbb.isfixrb (1 fixed profiles, 2 symmetry point at ix = nx+1) needs the mirror image of T16's half slab: the plate at
ix = 0 and the core next to the symmetry boundary at ix = nx+1 (ixpt1 > 0, ixpt2 >= nx, bbb/odesetup.m:1210). UEDGE
cannot make that mesh from its generator: bbb.mhdgeo = -1 always generates the slab with the core first
(bbb/geometry.m:508-510, bbb/odesetup.m:134-140), a grid file is read only for mhdgeo 1, 2 and <= -3
(bbb/geometry.m:481-519), and com.nxomit < 0 is not applied to a generated mesh (nx = nxm - |nxomit| only on the
gengrid = 0 path, bbb/odesetup.m:177; T236 planning probe P2). So (owner, 2026-11-29, T236 Q1):

grid   runs the T16 family's deck (cwd its directory) with the generator, takes the mesh (com.rm, zm, psi, br, bz,
       bpol, bphi, b), shifts rm by --r0 (default 100 m, a large-aspect torus: the families read it with
       bbb.mhdgeo = 1, whose volumes carry 2 pi R) and writes FILE (default: the family's gridue.hdf5) mirrored in
       ix: cell ix -> nx+1-ix, corners 1 <-> 2 and 3 <-> 4, zm -> zax - zm (grd.zax), bz -> -bz, the cut indices
       ixpt1 -> nx - ixpt2 and ixpt2 -> nx - ixpt1 (T16's -1/8 -> 24/33), iysptrx1 kept; uedge.gridue's hdf5 layout
       (com.isgriduehdf5 = 1). --left FILE also writes the unmirrored, shifted mesh: the left side of the mirror
       comparison (tools/mirror_check.py), never a family's. --check writes nothing and exits 1 unless the family's
       file holds the same datasets, value for value (h5py's file bytes are not compared).
state  mirrors the T16 family's reference_state.h5 for the mirrored family: cell arrays ix -> nx+1-ix; ups lives on
       the faces (face ix between cells ix and ix+1), face ix -> nx-ix with its sign flipped, and the new face nx+1
       (no partner in the T16 state) is 0; every zero written +0.0 (owner, 2026-11-29, T16 Q1). FILE is the --source
       of make_base_state.py make. Not relaxed: T16's state was relaxed on its mesh (owner T16 decision 2).

Every UEDGE run is a fresh child process with the T16 family directory as cwd (its input.py reads the rate files
through ../../data), HOME in an empty temporary directory, UEDGE_BANNER=0 and one thread. Exit codes: 0 ok, 1 --check
found a difference, 2 usage or evaluation error.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

FAMILIES = Path(__file__).resolve().parent.parent / "families"
GRID_ARRAYS = ("rm", "zm", "psi", "br", "bz", "bpol", "bphi", "b")
STATE_VARS = ("nis", "ups", "tes", "tis", "ngs", "tgs", "phis")
GRIDUE = "gridue.hdf5"
R0 = 100.0  # [m], the major radius the mirrored slab is shifted to (agent choice, owner may change; T236 plan)


class Stop(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- mirror maps (pure, unit-tested)


def plus_zero(a):
    """a with every zero as +0.0 (a -0.0 in a saved state fails the bitwise ylodt == y_c check; T16)."""
    a = np.asarray(a, dtype=float)
    return np.where(a == 0, 0.0, a)


def mirror_cells(a):
    """A cell array (nx+2, ...) mirrored in ix: cell ix -> nx+1-ix."""
    return np.asarray(a)[::-1].copy()


def mirror_faces(a, sign=-1.0):
    """A face array (nx+2, ...), face ix between cells ix and ix+1: face ix -> nx-ix, times `sign` (a velocity
    changes sign); the last face, nx+1, has no partner and is 0."""
    a = np.asarray(a, dtype=float)
    out = np.zeros_like(a)
    out[:-1] = sign * a[:-1][::-1]
    return out


def mirror_grid(name, a, zax):
    """A gridue array (nx+2, ny+2, 5) mirrored: cells reversed, corners 1 <-> 2 and 3 <-> 4 (the cell's left and
    right sides swap), zm -> zax - zm, bz -> -bz; the centre (index 0) stays."""
    m = np.asarray(a, dtype=float)[::-1].copy()
    m[..., [1, 2, 3, 4]] = m[..., [2, 1, 4, 3]]
    if name == "zm":
        m = zax - m
    elif name == "bz":
        m = -m
    return m


def mirror_cut(nx, ixpt1, ixpt2):
    """The cut indices of the mirror: the face at ix maps to nx - ix."""
    return nx - ixpt2, nx - ixpt1


def mirror_state(arrays):
    """The saved arrays mirrored: ups by mirror_faces, the others by mirror_cells; every zero +0.0."""
    return {v: plus_zero(mirror_faces(a) if v == "ups" else mirror_cells(a)) for v, a in arrays.items()}


# ---------------------------------------------------------------- child


def worker(job):
    family = Path.cwd()
    if (family / ".uedgerc.py").exists():
        raise Stop(2, "refused: {} holds .uedgerc.py".format(family))
    exec(compile((family / "input.py").read_text(), "input.py", "exec"), {"__name__": "__family_input__"})
    from uedge import bbb, com, grd
    com.iprint = 0
    bbb.allocate()
    bbb.restart = 0
    bbb.issfon, bbb.ftol, bbb.dtreal = 0, 1e50, 1e20
    bbb.exmain()  # sets up the generated mesh; no Newton step
    np.savez(job["out"], nx=int(com.nx), ny=int(com.ny), nxm=int(com.nxm), nym=int(com.nym),
             ixpt1=int(com.ixpt1[0]), ixpt2=int(com.ixpt2[0]), iysptrx1=int(com.iysptrx1[0]), zax=float(grd.zax),
             mhdgeo=int(bbb.mhdgeo), **{n: np.array(getattr(com, n)).copy() for n in GRID_ARRAYS})
    return 0


def run_child(family_dir, job):
    with tempfile.TemporaryDirectory(prefix="yldot-home-") as home, \
            tempfile.TemporaryDirectory(prefix="yldot-out-") as outdir:
        job = dict(job, out=os.path.join(outdir, "out.npz"))
        env = dict(os.environ, HOME=home, UEDGE_BANNER="0", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_worker", json.dumps(job)],
                              cwd=family_dir, env=env, capture_output=True, text=True)
        if proc.returncode != 0:
            tail = "\n".join((proc.stdout + proc.stderr).splitlines()[-20:])
            raise Stop(2, "child exit {} in {}:\n{}".format(proc.returncode, family_dir.name, tail))
        with np.load(job["out"]) as data:
            return {k: data[k] for k in data.files}


# ---------------------------------------------------------------- parent


def family_dir(name):
    d = FAMILIES / name
    if not (d / "input.py").is_file():
        raise Stop(2, "no family {} ({} has no input.py)".format(name, d))
    return d


def grid_datasets(g, r0, mirrored):
    """{dataset: value} of the gridue for the generated mesh g (the child's report), shifted by r0, mirrored or not."""
    arrays = {n: np.array(g[n], dtype=float) for n in GRID_ARRAYS}
    arrays["rm"] = arrays["rm"] + r0
    nx, p1, p2 = int(g["nx"]), int(g["ixpt1"]), int(g["ixpt2"])
    if mirrored:
        arrays = {n: mirror_grid(n, a, float(g["zax"])) for n, a in arrays.items()}
        p1, p2 = mirror_cut(nx, p1, p2)
    out = {"nxm": int(g["nxm"]), "nym": int(g["nym"]), "ixpt1": p1, "ixpt2": p2, "iysptrx1": int(g["iysptrx1"])}
    out.update(arrays)
    return out


def write_gridue(path, data, runid):
    import h5py
    with h5py.File(path, "w") as hf:
        c = hf.require_group("grid").require_group("com")
        hf["grid"].require_group("grd")
        for k, v in data.items():
            c.create_dataset(k, data=v)
        c.create_dataset("runid", data=runid)


def read_gridue(path):
    import h5py
    with h5py.File(path, "r") as hf:
        c = hf["grid"]["com"]
        return {k: np.array(c[k][()]) for k in c.keys() if k != "runid"}


def digest(data):
    """SHA-256 over the datasets' names, dtypes, shapes and bytes, in name order: the grid's identity in family.toml."""
    h = hashlib.sha256()
    for k in sorted(data):
        a = np.ascontiguousarray(np.asarray(data[k]))
        h.update("{}|{}|{}|".format(k, a.dtype.str, a.shape).encode())
        h.update(a.tobytes())
    return h.hexdigest()


def differences(a, b):
    """The dataset names whose values differ (or that one side lacks)."""
    keys = sorted(set(a) | set(b))
    return [k for k in keys if k not in a or k not in b or np.asarray(a[k]).shape != np.asarray(b[k]).shape
            or not np.array_equal(np.asarray(a[k]), np.asarray(b[k]))]


def cmd_grid(args):
    src = family_dir(args.source)
    g = run_child(src, {"mode": "grid"})
    if int(g["mhdgeo"]) != -1 or int(g["ixpt1"]) != -1:
        raise Stop(2, "{} is not a T16 half slab (mhdgeo {}, ixpt1 {}): the mirror needs mhdgeo = -1, ixpt1 = -1"
                   .format(args.source, int(g["mhdgeo"]), int(g["ixpt1"])))
    data = grid_datasets(g, args.r0, mirrored=True)
    rep = {"from": args.source, "r0": args.r0, "nx": int(g["nx"]), "ny": int(g["ny"]), "ixpt1": data["ixpt1"],
           "ixpt2": data["ixpt2"], "iysptrx1": data["iysptrx1"], "grid_sha256": digest(data)}
    target = Path(args.out).resolve() if args.out else family_dir(args.family) / GRIDUE
    if args.check:
        diff = differences(read_gridue(target), data) if target.is_file() else ["(no file)"]
        rep.update(checked=str(target), differs=diff)
        print(json.dumps(rep, indent=1))
        return 0 if not diff else 1
    write_gridue(target, data, "{} mirrored in ix, rm + {} m (tracker T236)".format(args.source, args.r0))
    rep["written"] = str(target)
    if args.left:
        left = grid_datasets(g, args.r0, mirrored=False)
        write_gridue(Path(args.left).resolve(), left, "{} unmirrored, rm + {} m (tracker T236)".format(args.source,
                                                                                                      args.r0))
        rep.update(left=str(Path(args.left).resolve()), left_sha256=digest(left))
    print(json.dumps(rep, indent=1))
    return 0


def read_state(path):
    import h5py
    with h5py.File(path, "r") as hf:
        return {v: np.array(hf["bbb"][v][()]) for v in STATE_VARS}


def write_state(path, arrays):
    import h5py
    with h5py.File(path, "w") as hf:
        g = hf.create_group("bbb")
        for v in STATE_VARS:
            g.create_dataset(v, data=arrays[v])


def cmd_state(args):
    family_dir(args.family)
    src = family_dir(args.source) / "reference_state.h5"
    mirrored = mirror_state(read_state(src))
    out = Path(args.out).resolve()
    write_state(out, mirrored)
    print(json.dumps({"written": str(out), "from": str(src),
                      "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest()}, indent=1))
    return 0


def main(argv):
    try:
        if argv[:1] == ["_worker"]:
            return worker(json.loads(argv[1]))
        p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
        sub = p.add_subparsers(dest="cmd", required=True)
        g = sub.add_parser("grid")
        g.add_argument("family")
        g.add_argument("--from", dest="source", required=True, help="the T16 family (slab_fixlb2 or slab_fixlb1)")
        g.add_argument("--r0", type=float, default=R0, help="major radius shift [m]")
        g.add_argument("--out", default=None)
        g.add_argument("--left", default=None, help="also write the unmirrored mesh here (comparison only)")
        g.add_argument("--check", action="store_true")
        s = sub.add_parser("state")
        s.add_argument("family")
        s.add_argument("--from", dest="source", required=True)
        s.add_argument("--out", required=True)
        args = p.parse_args(argv)
        return {"grid": cmd_grid, "state": cmd_state}[args.cmd](args)
    except Stop as e:
        print(str(e), file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
