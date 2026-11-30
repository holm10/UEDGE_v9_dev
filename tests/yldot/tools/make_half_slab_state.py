"""Start states for the half-slab yldot families (tracker T16; owner, 2026-11-28).

Usage (from anywhere):
    python make_half_slab_state.py map <family> --out FILE [--source-family slab_phi]
    python make_half_slab_state.py relax <family> --start FILE --out FILE [--wall S] [--max-fail N] [--dt0 DT]
    python make_half_slab_state.py fmax <family> --state FILE

The half-slab families (slab_fixlb2, slab_fixlb1) run slab_phi's generated slab with com.isgrdsym = 0: the
symmetry plane za0 at ix = 0 and the plate at ix = nx+1. No deck of that kind starts from flat profiles
(restart = 0): nksol's first step stops at its iteration limit even at dtreal 1e-16, slab_phi's own deck
included (T16 planning probes). slab_phi itself (com.isgrdsym = 1) is the full symmetric slab with plates at
both ends (its density peaks next to the plate at ix = 1). So:

map    takes slab_phi's reference_state.h5 and gives each half-slab cell slab_phi's left-half value at the same
       distance from the plate (guard cell to guard cell, along zm) and the same radial position (rm), per
       species: log-linear for densities and temperatures that are positive along the profile, linear otherwise
       and for phis; ups changes sign, since the flow to the plate runs the other way. It writes FILE in
       hdf5_restore's layout (group bbb, the saved arrays) and prints, for an isfixlb = 1 deck, the values at
       ix = 0 (peak over iy) that the owner chose for nib, teb and tib (owner, 2026-11-28, T16 decision 4).
relax  restores --start and takes implicit time steps (dtreal from --dt0, x3 after a converged step, /4
       after a failed one, nksol ftol 1e-5 per step) until --wall seconds, --max-fail failures or dtreal
       >= 1e3. After each converged step a sanity guard checks every ni species, te and ti against the start
       state: finite, and within [0.5 x min, 2 x max] of the start's range for that array. A step that fails
       the guard counts as a failed one. FILE holds the last state that passed (the start itself if none did),
       as the saved arrays; the report gives the steps, the time reached and fmax. Not a solver: a
       reproducible start state, relaxed a few steps and not converged (owner, 2026-11-28, T16 decision 2).
fmax   evaluates the family at a state as make_base_state.py check does (issfon = 1, no Newton step) and prints
       max|sfscal*yldot| and the L2 norm.

Every UEDGE evaluation runs in a fresh child process with the family directory as cwd (its input.py reads
the rate files through ../../data), HOME in an empty temporary directory, UEDGE_BANNER=0 and one thread.
Exit codes: 0 ok, 2 usage or evaluation error.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

FAMILIES = Path(__file__).resolve().parent.parent / "families"
STATE_VARS = ["nis", "ups", "tes", "tis", "ngs", "tgs", "phis"]
LIVE = {"nis": "ni", "ups": "up", "tes": "te", "tis": "ti", "ngs": "ng", "tgs": "tg", "phis": "phi"}
LOG_VARS = ("nis", "tes", "tis", "ngs", "tgs")
GUARD_LOW, GUARD_HIGH = 0.5, 2.0  # sanity guard: fraction of the start's min, multiple of its max
STEP_FTOL = 1e-5  # nksol's tolerance per time step (src/uedge/rundt.py's default)


class Stop(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- mapping (pure, unit-tested)


def plus_zero(a):
    """a with every zero as +0.0. The flow's sign flip makes -0.0 of slab_phi's zeros (the up = 0 rows), and a -0.0 in
    a saved state fails the harness's bitwise ylodt == y_c check of the timestep configuration (test_smoke.py; T16)."""
    a = np.asarray(a, dtype=float)
    return np.where(a == 0, 0.0, a)


def snapshot(pkg):
    """{saved name: plus_zero copy of the live array} of pkg (bbb, or a stand-in with the live names) after a step."""
    return {v: plus_zero(getattr(pkg, LIVE[v])) for v in STATE_VARS}


def interp_profile(x, xp, fp, log):
    """np.interp of fp(xp) at x, log-linear when asked and every fp > 0; xp increasing."""
    if log and np.all(fp > 0):
        return np.exp(np.interp(x, xp, np.log(fp)))
    return np.interp(x, xp, fp)


def map_state(src, zs, rs, zh, rh):
    """The half-slab arrays from slab_phi's.

    src: {name: array (nxs+2, nys+2[, ns])}, slab_phi's saved arrays; zs, rs: its zm, rm (cell centres, [:, :]);
    zh, rh: the half slab's. slab_phi's plate is its ix = 0 guard column (left half: ix 0 .. nxs/2), the half
    slab's is ix = nx+1. Distances are measured from the plate's guard cell along each row; the radial position
    is rm of the plate column. Returns {name: array (nx+2, ny+2[, ns])}."""
    nxs = zs.shape[0] - 2
    half = nxs // 2 + 1
    nx1, ny2 = zh.shape[0], zh.shape[1]
    ys = rs[0, :]
    yh = rh[nx1 - 1, :]
    order = np.argsort(ys)
    out = {}
    for name, a in src.items():
        a3 = a if a.ndim == 3 else a[:, :, None]
        log = name in LOG_VARS
        res = np.empty((nx1, ny2, a3.shape[2]))
        for s in range(a3.shape[2]):
            # radial interpolation of each source column onto the half slab's rows
            col = np.empty((half, ny2))
            for ix in range(half):
                col[ix] = interp_profile(yh, ys[order], a3[ix, order, s], log)
            for iy in range(ny2):
                jy = int(np.argmin(np.abs(ys - yh[iy])))
                ds = zs[:half, jy] - zs[0, jy]  # distance from slab_phi's left plate, increasing
                dh = zh[nx1 - 1, iy] - zh[:, iy]  # distance from the half slab's plate
                res[:, iy, s] = interp_profile(dh, ds, col[:, iy], log)
        if name == "ups":
            res = -res
        res = plus_zero(res)
        out[name] = res if a.ndim == 3 else res[:, :, 0]
    return out


def fixlb_values(mapped, ev):
    """The isfixlb = 1 values at ix = 0, peak over iy (owner, 2026-11-28, T16 decision 4): nib per ion species
    (ions and inertial atoms), teb and tib in eV."""
    return {"nib": [float(v) for v in mapped["nis"][0].max(axis=0)],
            "teb": float(mapped["tes"][0].max() / ev), "tib": float(mapped["tis"][0].max() / ev)}


def guard_bounds(start):
    """{name: (low, high)} for every ni species, te and ti, from the start state."""
    b = {}
    for name in ("nis", "tes", "tis"):
        a = start[name]
        a3 = a if a.ndim == 3 else a[:, :, None]
        for s in range(a3.shape[2]):
            b[(name, s)] = (GUARD_LOW * float(a3[..., s].min()), GUARD_HIGH * float(a3[..., s].max()))
    return b


def guard_failures(state, bounds):
    """The guard's findings for a state: [] when it passes."""
    bad = []
    for (name, s), (lo, hi) in bounds.items():
        a = state[name]
        v = a[..., s] if a.ndim == 3 else a
        if not np.isfinite(v).all():
            bad.append("{}[{}] not finite".format(name, s))
        elif v.min() < lo or v.max() > hi:
            bad.append("{}[{}] range {:.3e}..{:.3e} outside {:.3e}..{:.3e}".format(name, s, v.min(), v.max(), lo, hi))
    return bad


# ---------------------------------------------------------------- child process side


def deck():
    """Runs the family's input.py in its own namespace (the deck's `from uedge import *` must not shadow ours)."""
    family = Path.cwd()
    if (family / ".uedgerc.py").exists():
        raise Stop(2, "refused: {} holds .uedgerc.py".format(family))
    exec(compile((family / "input.py").read_text(), "input.py", "exec"), {"__name__": "__family_input__"})
    from uedge import bbb, com
    com.iprint = 0
    return bbb, com


def saved(bbb):
    return {v: np.array(getattr(bbb, v)).copy() for v in STATE_VARS}


def evaluate(bbb):
    """fmax and L2 at the saved state, as make_base_state.py check (issfon = 1, no Newton step)."""
    bbb.restart = 1
    bbb.issfon, bbb.ftol, bbb.dtreal = 1, 1e50, 1e20
    bbb.exmain()
    neq = int(bbb.neq)
    bbb.yl[neq], bbb.yl[neq + 1] = -1.0, 0.0
    bbb.pandf(-1, -1, neq, 0.0, bbb.yl, bbb.yldot)
    f = np.abs(bbb.sfscal[:neq] * bbb.yldot[:neq])
    return {"neq": neq, "fmax": float(f.max()), "fnrm_l2": float(np.sqrt((f ** 2).sum())),
            "finite": bool(np.isfinite(bbb.yldot[:neq]).all())}


def worker(job):
    bbb, com = deck()
    from uedge.hdf5 import hdf5_restore, hdf5_save

    bbb.allocate()
    if job["mode"] == "grid":
        bbb.restart = 0
        bbb.issfon, bbb.ftol, bbb.dtreal = 0, 1e50, 1e20
        bbb.exmain()  # sets up the mesh; no Newton step
        np.savez(job["out"], zm=np.array(com.zm)[:, :, 0], rm=np.array(com.rm)[:, :, 0], ev=float(bbb.ev),
                 nx=int(com.nx), ny=int(com.ny), **{"shape_" + v: np.array(np.shape(getattr(bbb, v)))
                                                     for v in STATE_VARS})
        return 0
    hdf5_restore(job["state"])
    if job["mode"] == "source":
        bbb.restart = 1
        bbb.issfon, bbb.ftol, bbb.dtreal = 0, 1e50, 1e20
        bbb.exmain()
        np.savez(job["out"], zm=np.array(com.zm)[:, :, 0], rm=np.array(com.rm)[:, :, 0], **saved(bbb))
        return 0
    if job["mode"] == "fmax":
        np.savez(job["out"], **{k: np.array(v) for k, v in evaluate(bbb).items()})
        return 0
    # relax
    t0 = time.time()
    start = saved(bbb)
    bounds = guard_bounds(start)
    last = start
    dt, t, ok, fail, why = float(job["dt0"]), 0.0, 0, 0, []
    bbb.restart = 1
    while dt < 1e3 and time.time() - t0 < job["wall"] and fail < job["max_fail"]:
        bbb.dtreal, bbb.ftol, bbb.issfon = dt, STEP_FTOL, 1
        try:
            bbb.exmain()
            good = int(bbb.iterm) == 1
        except Exception as e:  # noqa: BLE001  (a stop inside the step: a failed step)
            good, why = False, ["exmain: {}".format(e)]
        if good:
            new = snapshot(bbb)
            why = guard_failures(new, bounds)
            good = not why
        if good:
            t, ok, last = t + dt, ok + 1, new
            for v in STATE_VARS:
                setattr(bbb, v, new[v])  # restart = 1 starts the next step from these (as bbb/s.m:1583-1589)
            dt *= 3.0
        else:
            fail += 1
            for v in STATE_VARS:
                setattr(bbb, v, last[v])
            dt /= 4.0
        print("dt {:.3e} t {:.4e} ok {} fail {} {}".format(dt, t, ok, fail, "; ".join(why) if not good else ""),
              flush=True)
    for v in STATE_VARS:
        setattr(bbb, v, last[v])
    hdf5_save(job["save_to"], varlist=["bbb." + v for v in STATE_VARS])
    rep = {"steps": ok, "failures": fail, "t": t, "dt_last": dt, "wall_s": round(time.time() - t0, 1),
           "last_findings": "; ".join(why)}
    np.savez(job["out"], report=json.dumps(rep))
    return 0


# ---------------------------------------------------------------- parent side


def run_child(family_dir, job, log=None):
    with tempfile.TemporaryDirectory(prefix="yldot-home-") as home, \
            tempfile.TemporaryDirectory(prefix="yldot-out-") as outdir:
        job = dict(job, out=os.path.join(outdir, "out.npz"))
        env = dict(os.environ, HOME=home, UEDGE_BANNER="0", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_worker", json.dumps(job)],
                              cwd=family_dir, env=env, capture_output=True, text=True)
        if log:
            Path(log).write_text(proc.stdout + proc.stderr)
        if proc.returncode != 0:
            tail = "\n".join((proc.stdout + proc.stderr).splitlines()[-20:])
            raise Stop(2, "child exit {} in {}:\n{}".format(proc.returncode, family_dir.name, tail))
        with np.load(job["out"]) as data:
            return {k: data[k] for k in data.files}


def family_dir(name):
    d = FAMILIES / name
    if not (d / "input.py").is_file():
        raise Stop(2, "no family {} ({} has no input.py)".format(name, d))
    return d


def write_state(path, arrays):
    import h5py
    with h5py.File(path, "w") as hf:
        g = hf.create_group("bbb")
        for v in STATE_VARS:
            g.create_dataset(v, data=arrays[v])


def cmd_map(args):
    src_dir, dst_dir = family_dir(args.source_family), family_dir(args.family)
    src = run_child(src_dir, {"mode": "source", "state": str(src_dir / "reference_state.h5")})
    grid = run_child(dst_dir, {"mode": "grid"})
    arrays = {v: src[v] for v in STATE_VARS}
    mapped = map_state(arrays, src["zm"], src["rm"], grid["zm"], grid["rm"])
    for v in STATE_VARS:
        want = tuple(int(n) for n in grid["shape_" + v])
        if mapped[v].shape != want:
            raise Stop(2, "{}: mapped shape {} != the family's {}".format(v, mapped[v].shape, want))
    out = Path(args.out).resolve()
    write_state(out, mapped)
    print(json.dumps({"written": str(out), "source": args.source_family,
                      "isfixlb1_values": fixlb_values(mapped, float(grid["ev"]))}, indent=1))
    return 0


def cmd_relax(args):
    d = family_dir(args.family)
    out = Path(args.out).resolve()
    res = run_child(d, {"mode": "relax", "state": str(Path(args.start).resolve()), "save_to": str(out),
                        "wall": args.wall, "max_fail": args.max_fail, "dt0": args.dt0}, log=args.log)
    rep = json.loads(str(res["report"]))
    rep.update({k: v.item() for k, v in run_child(d, {"mode": "fmax", "state": str(out)}).items()})
    rep["written"] = str(out)
    print(json.dumps(rep, indent=1))
    return 0


def cmd_fmax(args):
    d = family_dir(args.family)
    res = run_child(d, {"mode": "fmax", "state": str(Path(args.state).resolve())})
    print(json.dumps({k: v.item() for k, v in res.items()}, indent=1))
    return 0


def main(argv):
    if argv[:1] == ["_worker"]:
        return worker(json.loads(argv[1]))
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("map")
    m.add_argument("family")
    m.add_argument("--out", required=True)
    m.add_argument("--source-family", default="slab_phi")
    r = sub.add_parser("relax")
    r.add_argument("family")
    r.add_argument("--start", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--wall", type=float, default=1200.0)
    r.add_argument("--max-fail", type=int, default=40)
    r.add_argument("--dt0", type=float, default=1e-10)
    r.add_argument("--log", default=None, help="the child's output (default: discarded)")
    f = sub.add_parser("fmax")
    f.add_argument("family")
    f.add_argument("--state", required=True)
    args = p.parse_args(argv)
    try:
        return {"map": cmd_map, "relax": cmd_relax, "fmax": cmd_fmax}[args.cmd](args)
    except Stop as e:
        print(str(e), file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
