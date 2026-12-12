"""Does the OpenMP RHS of a limiter case equal the serial one, whatever the chunk layout (tracker T415)?

  <venv>/bin/python -I tests/deterministic_omp/ci/limiter_chunks.py [--jobs N] [--json FILE]

Runs a copy of the yldot family limiter_d (islimon = 1, ix_lim = 8, nx = 16, ny = 10) in fresh processes, with
ppp.OMPParallelPandf1 = 1, ppp.Nxptchunks = 1, every ppp.Nxchunks of NXS with every ppp.Nychunks of NYS, with 1 and 2
threads. In each, every row must be bitwise the serial one, at the stored state and at REPS states moved by a random
1e-2 (the parallel RHS is called first, so it can't read what a serial call at that state left), and ppp.Nxchunks and
ppp.Nychunks must keep the user's values. RECHUNK switches the limiter on after a first exmain without it, on a layout
whose chunk boundary then splits the pair: the chunks must be made again. It runs with 1 thread only: with 2
threads it failed now and then (7 of 40 runs, 2026-12-10) on te rows all over the grid, a fault that isn't the
limiter's (after a second exmain with icntnunk = 1, 2 threads do it on v9-develop too, without T415 (10 of 52) and
with no limiter at all (3 of 12)). The owner dropped the 2-thread run (2026-12-11); T53 tracks the fault, and its fix
brings the run back.
PLATE moves the limiter near the right plate, where fewer x-chunks than 15 leave no cell to move a chunk to.
Only the rows of `T53` (in CHILD) are not judged: limiter_d's X-point chunks hold the plates (its cuts are there) and
never call bouncon, limiter or not (T53).

Three things make a row wrong without T415: a chunk boundary between ix_lim-1 and ix_lim+1 (2 x 1), a chunk next to
the limiter that touches no outer boundary and so never called bouncon (3 x 2), and hcyn one cell past a chunk's last
cell, which no state but the moved ones shows (bbb/pandf_plasma_energy.m). And the cure of the first must not leave a
chunk of the guard cells 0 or nx+1 alone (15 x 2, 16 x 2, PLATE): the plate cell's chunk would then not call bouncon.

A child prints its result and kills itself (an OpenMP process can crash while it exits, T55). One that gives no result
is run once more, and the report says so. Limits: CHILD_S per child and TOTAL_S in all, kept here (the CI job's own
limit is never reached). Exit 0: every run agrees, or the installed build is a serial one (a SKIP line; only
`options.serial` in its _build_info.json says so). Exit 1: a difference, a run without a result, no build record.
"""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

YLDOT = Path(__file__).resolve().parents[2] / "yldot"
FAMILY = YLDOT / "families" / "limiter_d"
NXS = (1, 2, 3, 4, 8, 9, 15, 16)
NYS = (1, 2)
THREADS = (1, 2)
RECHUNK = [{"nx": 2, "ny": 1, "threads": 1, "rechunk": 1}]  # 2 threads: T53 (see the docstring)
PLATE = [{"nx": 12, "ny": 2, "threads": 2, "ix_lim": 13}, {"nx": 11, "ny": 2, "threads": 2, "ix_lim": 14}]
REPS = 5
T53_ROWS = 72  # the rows not judged: ni[1:2], up[1:2], te, ti and phi at 2 x 4 cells, up[1:2] at 2 x 4 more
CHILD_S = 60
TOTAL_S = 180

CHILD = r'''import json, os, signal, sys
job = json.loads(sys.argv[1])
import numpy as np
exec(compile(open("input.py").read(), "input.py", "exec"), {"__name__": "__family_input__"})
from uedge import bbb, com, ppp
from uedge.hdf5 import hdf5_restore
com.iprint = 0
bbb.allocate()
com.ix_lim = job.get("ix_lim", com.ix_lim)
hdf5_restore("reference_state.h5")
bbb.restart = 1
bbb.dtreal = 1e20
bbb.ftol = 1e50
ppp.OMPParallelPandf1 = 1
ppp.OMPParallelJac = 1
ppp.Nthreads = job["threads"]
ppp.Nxchunks, ppp.Nychunks = job["nx"], job["ny"]
ppp.gallot("OMPPandf1", 0)
ppp.Nxptchunks[:] = 1
out = {}

def ends():
    return sorted(set(np.array(ppp.rangechunk)[3*int(com.nxpt):, 1].tolist()))

bbb.icntnunk = 0
if job.get("rechunk"):
    com.islimon = 0
    bbb.exmain()
    out["ends_before"] = ends()
    com.islimon = 1
    bbb.icntnunk = 1  # as in rundt; with 0 the first parallel RHS makes the chunks again whatever has changed
    bbb.ijactot = 2   # icntnunk = 1 asks for an earlier Jacobian pair; this evaluation (ftol = 1e50) needs none
bbb.exmain()
neq, xl, nx = int(bbb.neq), int(com.ix_lim), int(com.nx)
row = {}

def T53(nm, ix, iy):
    """A row of the plates' X-point chunks, wrong in every layout with or without a limiter (T53). The up rows of nx-1
    are beside such a chunk, and wrong or not as the threads happen to take the chunks."""
    return 2 <= iy <= int(com.iysptrx1[0]) + 1 and (ix in (0, nx + 1) or nm == "up" and ix in (nx - 1, nx))

for nm, arr, nsp in (("ni", bbb.idxn, com.nisp), ("up", bbb.idxu, com.nusp), ("ng", bbb.idxg, com.ngsp),
                     ("tg", bbb.idxtg, com.ngsp), ("te", bbb.idxte, 0), ("ti", bbb.idxti, 0), ("phi", bbb.idxphi, 0)):
    for ix in range(nx + 2):
        for iy in range(int(com.ny) + 2):
            for s in range(max(1, int(nsp))):
                iv = int(arr[ix, iy, s] if nsp else arr[ix, iy])
                if 1 <= iv <= neq and not T53(nm, ix, iy):
                    row[iv - 1] = "{}{}({},{})".format(nm, "[%d]" % (s + 1) if nsp else "", ix, iy)

def rhs(f, *lead):
    o = np.zeros(neq + 2)
    f(*lead, neq, 0.0, y.copy(), o)
    return o[:neq].copy()

rc = np.array(ppp.rangechunk)[3*int(com.nxpt):]
out.update(guard_only=sorted({(int(a), int(b)) for a, b in rc[:, :2] if b == 0 or a == nx + 1}), neq=neq,
           parallel=int(bbb.ParallelPandf1), ijactot=int(bbb.ijactot), threads=int(ppp.Nthreads),
           nx=int(ppp.Nxchunks), ny=int(ppp.Nychunks), chunks=int(ppp.Nchunks), ends=ends(), ix_lim=xl, rows=len(row))
y0 = np.array(bbb.yl[:neq + 2])
rng = np.random.default_rng(7)
bad, where = {"stored": 0, "moved": 0}, {}
for k in range(1 + job["reps"]):
    y = y0.copy()
    if k:
        y[:neq] *= 1 + 1e-2*rng.uniform(-1, 1, neq)
    par = rhs(bbb.ffun)
    ser = rhs(bbb.pandf, -1, -1)
    out["finite"] = bool(out.get("finite", True) and np.isfinite(ser).all())
    wrong = [i for i in row if not par[i] == ser[i]]
    bad["moved" if k else "stored"] += bool(wrong)
    for i in wrong:
        scale = max(abs(par[i]), abs(ser[i]))
        where[row[i]] = max(where.get(row[i], 0.0), float(abs(par[i] - ser[i])/scale) if scale else 0.0)
out.update(bad=bad, where=dict(sorted(where.items(), key=lambda kv: -kv[1])[:5]), nwhere=len(where))
print("RES " + json.dumps(out), flush=True)
os.kill(os.getpid(), signal.SIGKILL)
'''


def installed_options():
    """The build options of the uedge this Python would import, without importing it."""
    spec = importlib.util.find_spec("uedge")
    if spec is None or not spec.origin:
        raise RuntimeError("no uedge is installed in {}".format(sys.executable))
    return json.loads((Path(spec.origin).parent / "_build_info.json").read_text())["options"]


def run_child(work, job, deadline):
    """(result dict or None, why not). `work` holds families/limiter_d and data."""
    left = deadline - time.monotonic()
    if left <= 1:
        return None, "not run: the {} s of the whole test are used up".format(TOTAL_S)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "OMP_"))}
    env.update(HOME=str(work), UEDGE_BANNER="0", OMP_NUM_THREADS=str(job["threads"]), OMP_STACKSIZE="512M")
    try:
        p = subprocess.run([sys.executable, "-I", "-c", CHILD, json.dumps(job)], cwd=work / "families" / "limiter_d",
                           capture_output=True, text=True, errors="replace", timeout=min(CHILD_S, left), env=env)
    except subprocess.TimeoutExpired:
        return None, "no result after {:.0f} s".format(min(CHILD_S, left))
    res = [x[4:] for x in p.stdout.splitlines() if x.startswith("RES ")]
    if len(res) != 1:
        return None, "exit {}: {}".format(p.returncode, (p.stdout + p.stderr)[-400:].replace("\n", " | "))
    return json.loads(res[0]), ""


def problems(job, r):
    """What is wrong with a result, as a list of texts."""
    pb = []
    if not (r["parallel"] == 1 and r["ijactot"] > 0 and r["threads"] == job["threads"] and r["chunks"] > 0):
        pb.append("the parallel RHS did not run as asked: {}".format(
            {k: r[k] for k in ("parallel", "ijactot", "threads", "chunks")}))
    if (r["nx"], r["ny"]) != (job["nx"], job["ny"]):
        pb.append("Nxchunks x Nychunks became {} x {}".format(r["nx"], r["ny"]))
    if not (r["neq"] - T53_ROWS <= r["rows"] and r["finite"]):
        pb.append("{} of {} rows compared, finite {}".format(r["rows"], r["neq"], r["finite"]))
    if r["guard_only"]:
        pb.append("a chunk holds nothing but guard cells: ix {}".format(r["guard_only"]))
    split = [e for e in r["ends"] if r["ix_lim"] - 1 <= e <= r["ix_lim"]]
    if split:
        pb.append("a chunk ends at ix {} (ix_lim {})".format(split, r["ix_lim"]))
    if job.get("rechunk") and not [e for e in r["ends_before"] if r["ix_lim"] - 1 <= e <= r["ix_lim"]]:
        pb.append("before the limiter no chunk ended next to it ({}): nothing tested".format(r["ends_before"]))
    if r["bad"]["stored"] or r["bad"]["moved"]:
        pb.append("not bitwise serial: {} of 1 stored and {} of {} moved states; {} rows, the largest relative "
                  "differences {}".format(r["bad"]["stored"], r["bad"]["moved"], job["reps"], r["nwhere"],
                                          ", ".join("{} {:.1e}".format(*kv) for kv in r["where"].items())))
    return pb


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="children at a time")
    ap.add_argument("--json", help="write every result here")
    a = ap.parse_args()
    try:
        serial = installed_options()["serial"]
    except Exception as e:  # no build record: a failure, never a skip
        print("limiter_chunks: FAIL: cannot read the build's options: {}: {}".format(type(e).__name__, e))
        return 1
    if serial:
        print("limiter_chunks: SKIP: the installed uedge is a serial build (options.serial)")
        return 0
    t0 = time.monotonic()
    jobs = [{"nx": nx, "ny": ny, "threads": t, "reps": REPS} for t in THREADS for ny in NYS for nx in NXS]
    jobs += [dict(j, reps=REPS) for j in RECHUNK + PLATE]
    work = Path(tempfile.mkdtemp(prefix="limiter_chunks_"))
    try:
        fam = work / "families" / "limiter_d"
        fam.mkdir(parents=True)
        for f in ("input.py", "gridue", "reference_state.h5"):
            shutil.copy(FAMILY / f, fam / f)
        os.symlink(YLDOT / "data", work / "data")  # the deck's ../../data

        def one(job):
            r, why = run_child(work, job, t0 + TOTAL_S)
            if r is not None:
                return r, why, 0
            first = why
            r, why = run_child(work, job, t0 + TOTAL_S)
            return r, first + (" || again: " + why if why else ""), 1

        with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
            results = list(ex.map(one, jobs))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    bad = retried = 0
    for job, (r, why, again) in zip(jobs, results):
        name = "{}x{}, {} thread{}{}{}".format(job["nx"], job["ny"], job["threads"], "s" if job["threads"] > 1 else "",
                                             ", limiter switched on after a first exmain" if job.get("rechunk") else "",
                                               ", ix_lim {}".format(job["ix_lim"]) if "ix_lim" in job else "")
        pb = problems(job, r) if r is not None else ["no result: " + why]
        if again and r is not None:
            retried += 1
            print("limiter_chunks: note: {}: the first try gave no result ({})".format(name, why))
        if pb:
            bad += 1
            print("limiter_chunks: FAIL: {}: {}".format(name, "; ".join(pb)))
    if a.json:
        Path(a.json).write_text(json.dumps([dict(job=j, result=r, why=w, again=g)
                                            for j, (r, w, g) in zip(jobs, results)], indent=0))
    print("limiter_chunks: {}: {} runs, {} failed, {} run twice, {:.0f} s".format(
        "FAIL" if bad else "PASS", len(jobs), bad, retried, time.monotonic() - t0))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
