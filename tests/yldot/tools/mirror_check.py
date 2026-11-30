"""Mirror comparison of a slab_fixrb family with its T16 slab_fixlb family (tracker T236; owner, 2026-11-29, Q2).

Usage (from anywhere):
    python mirror_check.py <family> --from <T16 family> [--drifts off|on] [--r0 R0] [--bound 1e-10]
                           [--measure relative|tolerance] [--table FILE] [--rows N] [--json FILE]
                           [--set NAME=VALUE ...]

The question (owner, 2026-11-28): are bbb.isfixrb and bbb.isfixlb coded the same, so that the two boundaries are
equivalent? A slab_fixrb family is its T16 family mirrored in ix (tools/make_mirror_family.py). The T16 family's
generated slab (mhdgeo = -1) cannot be read from a file, so the left side is the T16 deck run on the unmirrored,
shifted mesh (make_mirror_family.grid_datasets(..., mirrored=False), the same R0 and mhdgeo = 1) with the core power
the mirrored deck uses; the right side is the slab_fixrb family as it is. Each side runs in a fresh child at its
reference state (the right family's must be the left's mirrored, value for value: checked) and gives the raw yldot
of one pandf at the harness's steady settings.

--drifts off (the default; owner Q2): every drift multiplier (DRIFTS) is 0 on both sides; the ExB drifts are not
  mirror-symmetric, by design. --drifts on: the decks as they are (the right side's b0 = -1). --set NAME=VALUE (bbb,
  repeatable) is applied to both sides, after the deck: for bisecting a difference (task 9).

Rows pair as the mirror maps the unknowns: cell rows (ni, te, ti, phi, ng, tg) at (ix, iy) with (nx+1-ix, iy); up
rows on the faces at ix with nx-ix, the sign flipped, for ix = 0..nx; the up rows at the face nx+1 of either side have
no partner. The measure of a pair (a, b) is |a - b| / max(|a|, |b|, FLOOR * RMS of the left block), and a pair beyond
--bound (default BOUND) is a difference. It prints the counts per block and per left ix, and with --table FILE the
table row each difference falls in (FILE: TOML, [[row]] entries with id, blocks, and optional ix and iy lists of
left indices; a difference in no entry is "unexplained"). Exit codes: 0 every pair within the bound or explained,
1 an unexplained difference, 2 usage or evaluation error.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_mirror_family as mm  # noqa: E402

DRIFTS = ("cfyef", "cf2ef", "cfybf", "cf2bf", "cfqybf", "cfq2bf", "cftef", "cftdd", "cfqym", "cfydd", "cf2dd",
          "cfrd", "cfbgt")  # bbb/bbb.v:270-400, the drift multipliers of the T16 decks (the last four are 0 there)
IDX = ("idxn", "idxu", "idxte", "idxti", "idxphi", "idxg", "idxtg")
FACE_BLOCKS = ("idxu",)
BOUND = 1e-10
FLOOR = 1e-8


# ---------------------------------------------------------------- pairing (pure, unit-tested)


def rows_of(idx):
    """{(block, species, ix, iy): 0-based row} from a side's idx arrays (Fortran rows, 0 = no row)."""
    out = {}
    for blk in IDX:
        a = np.asarray(idx[blk])
        a3 = a if a.ndim == 3 else a[:, :, None]
        for (ix, iy, s), v in np.ndenumerate(a3):
            if v > 0:
                out[(blk, s, ix, iy)] = int(v) - 1
    return out


def pair_rows(left, right, nx):
    """[(key, left row, right row, sign)] for every left row with a mirror partner, and the unpaired keys of each side."""
    pairs, used = [], set()
    for key, i in left.items():
        blk, s, ix, iy = key
        if blk in FACE_BLOCKS:
            if ix > nx:
                continue
            other, sign = (blk, s, nx - ix, iy), -1.0
        else:
            other, sign = (blk, s, nx + 1 - ix, iy), 1.0
        if other in right:
            pairs.append((key, i, right[other], sign))
            used.add(other)
    unpaired_left = sorted(set(left) - {p[0] for p in pairs})
    unpaired_right = sorted(set(right) - used)
    return pairs, unpaired_left, unpaired_right


def measure(pairs, yl, yr, floor=FLOOR):
    """[(key, a, b, m)] with m = |a - b| / max(|a|, |b|, floor * RMS of the left block)."""
    blocks = {}
    for key, i, _, _ in pairs:
        blocks.setdefault(key[:2], []).append(yl[i])
    rms = {k: float(np.sqrt(np.mean(np.square(v)))) for k, v in blocks.items()}
    out = []
    for key, i, j, sign in pairs:
        a, b = float(yl[i]), sign * float(yr[j])
        scale = max(abs(a), abs(b), floor * rms[key[:2]], 1e-300)
        out.append((key, a, b, abs(a - b) / scale))
    return out


EQ = {"idxn": "ni", "idxu": "up", "idxte": "te", "idxti": "ti", "idxphi": "phi", "idxg": "ng", "idxtg": "tg"}


def beyond_tolerance(pairs, yl, yr, sigma, rtol, k):
    """{key: (a, b, |a-b| / tol)} of the pairs whose difference exceeds the suite's tolerance of the right row,
    tol = max(rtol[eq] * max(|a|, |b|), k * sigma_j) (harness/compare.py's rule without the region floor, so at least
    as strict; sigma from the right family's sigma.h5, steady)."""
    out = {}
    for key, i, j, sign in pairs:
        a, b = float(yl[i]), sign * float(yr[j])
        tol = max(rtol[EQ[key[0]]] * max(abs(a), abs(b)), k * float(sigma[j]), 1e-300)
        if abs(a - b) > tol:
            out[key] = (a, b, abs(a - b) / tol)
    return out


def load_table(path):
    with open(path, "rb") as f:
        return tomllib.load(f).get("row", [])


def explain(key, table):
    """The id of the first table entry that covers a difference's key, or None."""
    blk, s, ix, iy = key
    for e in table:
        if blk not in e["blocks"]:
            continue
        if "species" in e and s not in e["species"]:
            continue
        if "ix" in e and ix not in e["ix"]:
            continue
        if "iy" in e and iy not in e["iy"]:
            continue
        return e["id"]
    return None


# ---------------------------------------------------------------- child


def worker(job):
    family = Path.cwd()
    if (family / ".uedgerc.py").exists():
        raise mm.Stop(2, "refused: {} holds .uedgerc.py".format(family))
    exec(compile((family / "input.py").read_text(), "input.py", "exec"), {"__name__": "__family_input__"})
    from uedge import bbb, com
    from uedge.hdf5 import hdf5_restore
    com.iprint = 0
    if job["side"] == "left":
        bbb.mhdgeo = 1
        bbb.gengrid = 0
        com.geometry = "snull"
        com.isgriduehdf5 = 1
        bbb.GridFileName = job["grid"]
        bbb.pcoree, bbb.pcorei = job["pcoree"], job["pcorei"]
    if job["drifts"] == "off":
        for n in DRIFTS:
            setattr(bbb, n, 0.0)
    for n, v in job["set"]:
        setattr(bbb, n, v)
    bbb.allocate()
    hdf5_restore(job["state"])
    state = {v: np.array(getattr(bbb, v)).copy() for v in mm.STATE_VARS}
    bbb.restart = 1
    bbb.issfon, bbb.ftol, bbb.dtreal = 1, 1e50, 1e20
    bbb.exmain()
    neq = int(bbb.neq)
    bbb.yl[neq], bbb.yl[neq + 1] = -1.0, 0.0
    bbb.pandf(-1, -1, neq, 0.0, bbb.yl, bbb.yldot)
    np.savez(job["out"], yldot=np.array(bbb.yldot[:neq]), neq=neq, nx=int(com.nx), ny=int(com.ny),
             ixpt1=int(com.ixpt1[0]), ixpt2=int(com.ixpt2[0]), mhdgeo=int(bbb.mhdgeo), b0=float(bbb.b0),
             pcoree=float(bbb.pcoree), pcorei=float(bbb.pcorei),
             **{k: np.array(getattr(bbb, k)).copy() for k in IDX}, **{"state_" + k: v for k, v in state.items()})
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
            raise mm.Stop(2, "child exit {} in {}:\n{}".format(proc.returncode, family_dir.name, tail))
        with np.load(job["out"]) as data:
            return {k: data[k] for k in data.files}


# ---------------------------------------------------------------- parent


def parse_set(items):
    out = []
    for item in items or ():
        name, _, value = item.partition("=")
        if not name or not value:
            raise mm.Stop(2, "--set takes NAME=VALUE, got {!r}".format(item))
        out.append((name, float(value) if any(c in value for c in ".eE") else int(value)))
    return out


def compare(args):
    right_dir, left_dir = mm.family_dir(args.family), mm.family_dir(args.source)
    sets = parse_set(args.set)
    g = mm.run_child(left_dir, {"mode": "grid"})
    r0 = args.r0
    off = mm.differences(mm.grid_datasets(g, r0, mirrored=True), mm.read_gridue(right_dir / mm.GRIDUE))
    if off:
        raise mm.Stop(2, "{}'s gridue is not {}'s mesh mirrored with r0 = {} (differs in {})".format(
            args.family, args.source, r0, off))
    with tempfile.TemporaryDirectory(prefix="yldot-mirror-") as tmp:
        grid = os.path.join(tmp, "gridue_left.hdf5")
        mm.write_gridue(grid, mm.grid_datasets(g, r0, mirrored=False), "T236 mirror_check left side")
        right = run_child(right_dir, {"side": "right", "drifts": args.drifts, "set": sets,
                                      "state": str(right_dir / "reference_state.h5")})
        left = run_child(left_dir, {"side": "left", "drifts": args.drifts, "set": sets, "grid": grid,
                                    "pcoree": float(right["pcoree"]), "pcorei": float(right["pcorei"]),
                                    "state": str(left_dir / "reference_state.h5")})
    nx = int(left["nx"])
    want = mm.mirror_state({k: left["state_" + k] for k in mm.STATE_VARS})
    state_diff = [k for k in mm.STATE_VARS if not np.array_equal(want[k], right["state_" + k])]
    pairs, un_l, un_r = pair_rows(rows_of(left), rows_of(right), nx)
    meas = measure(pairs, left["yldot"], right["yldot"])
    if args.measure == "tolerance":
        import h5py
        with h5py.File(right_dir / "sigma.h5", "r") as f:
            sigma = np.array(f["steady"]["sigma"])
        with open(Path(__file__).resolve().parent.parent / "tolerances.toml", "rb") as f:
            t = tomllib.load(f)
        over = beyond_tolerance(pairs, left["yldot"], right["yldot"], sigma, t["rtol"], float(t["rule"]["k"]))
        meas = [(m[0], m[1], m[2], over[m[0]][2] if m[0] in over else 0.0) for m in meas]
        diffs = [m for m in meas if m[3] > 1.0]
    else:
        diffs = [m for m in meas if m[3] > args.bound]
    thr = 1.0 if args.measure == "tolerance" else args.bound
    table = load_table(args.table) if args.table else []
    by_id = Counter(explain(m[0], table) for m in diffs) if table else Counter()
    rep = {"family": args.family, "from": args.source, "drifts": args.drifts, "set": sets, "measure": args.measure, "bound": thr,
           "r0": r0, "neq": [int(left["neq"]), int(right["neq"])],
           "cut": {"left": [int(left["ixpt1"]), int(left["ixpt2"])], "right": [int(right["ixpt1"]),
                                                                           int(right["ixpt2"])]},
           "b0": [float(left["b0"]), float(right["b0"])], "pcoree": float(right["pcoree"]),
           "state_differs": state_diff, "pairs": len(pairs), "unpaired": [len(un_l), len(un_r)],
           "differences": len(diffs), "within": len(pairs) - len(diffs), "blocks": {}, "by_ix": {},
           "explained": {str(k): v for k, v in by_id.items()}}
    for blk in sorted({m[0][:2] for m in meas}):
        sel = [m for m in meas if m[0][:2] == blk]
        d = [m for m in sel if m[3] > thr]
        worst = max(sel, key=lambda m: m[3])
        name = "{}[{}]".format(*blk)
        rep["blocks"][name] = {"pairs": len(sel), "differences": len(d), "max": worst[3],
                               "at": [int(worst[0][2]), int(worst[0][3])]}
        if d:
            rep["by_ix"][name] = dict(sorted(Counter(int(m[0][2]) for m in d).items()))
    rep["worst"] = [{"row": "{}[{}] ix {} iy {}".format(*m[0]), "left": m[1], "mirror": m[2], "measure": m[3],
                     "table": explain(m[0], table) if table else None}
                    for m in sorted(diffs, key=lambda m: -m[3])[:args.rows]]
    return rep


def main(argv):
    try:
        if argv[:1] == ["_worker"]:
            return worker(json.loads(argv[1]))
        p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
        p.add_argument("family")
        p.add_argument("--from", dest="source", required=True)
        p.add_argument("--drifts", choices=("off", "on"), default="off")
        p.add_argument("--r0", type=float, default=mm.R0, help="the family's major radius shift [m]")
        p.add_argument("--bound", type=float, default=BOUND)
        p.add_argument("--measure", choices=("relative", "tolerance"), default="relative",
                       help="relative: --bound on the relative measure; tolerance: beyond the suite tolerance of the row")
        p.add_argument("--table", default=None)
        p.add_argument("--rows", type=int, default=12)
        p.add_argument("--json", default=None)
        p.add_argument("--set", action="append", default=[])
        args = p.parse_args(argv)
        rep = compare(args)
        text = json.dumps(rep, indent=1)
        if args.json:
            Path(args.json).write_text(text)
        print(text)
        if rep["state_differs"]:
            print("the right family's reference state is not the left's mirror in {}".format(rep["state_differs"]),
                  file=sys.stderr)
            return 2
        unexplained = rep["explained"].get("None", 0) if args.table else rep["differences"]
        return 1 if unexplained else 0
    except mm.Stop as e:
        print(str(e), file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
