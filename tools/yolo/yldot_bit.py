#!/usr/bin/env python3
"""Start-state yldot and Jacobian of two builds, bit for bit, with the level-N/R round-off bound (T481 C0; from
T478's land/tools/yldot_bit.py).

  yldot_bit.py --a PY_A --b PY_B --out DIR [--cases c1,c2] [--variants v1,v2] [--set pkg.var=val ...]
               [--set-b pkg.var=val ...] [--state CASE=PATH ...] [--jobs N] [--bound 1e-12]

Per case and build one fresh process (one thread): the deck, the restore of the start state (the v2.0 states of
the four registry cases, limiter_d's v1.0 state, else the case's own state from cases.py; a `seed = "profiles"`
case keeps the deck's profiles), the --set statements, then:
  - the Jacobian: one exmain with itermx = 1, ftol = 1e20, dtreal = 1e20, capturing jac_calc's raw CSR Jacobian
    through bbb.jaccapture (AIUE-47);
  - the restore again and pandf(-1,-1) -> yldot.
The Jacobian is always captured: without it the run would call pandf before exmain, which compared nothing at T478
and which pandf refuses since T479 (findings/T478.md Traps). --nojac is refused.

Comparison of A and B per case:
  - yldot: rows that differ, max |A-B|*sfscal;
  - Jacobian: same pattern and values bit for bit;
  - the round-off bound of interface-layer.md § 7.3 (levels N and R): per row the term magnitude
    M_i = sum_j |J_ij| * |yl_j| from A's captured Jacobian (the row's linearised dependence on every unknown it reads:
    for a linear BC row a*y1 + b*y0 it is |a*y1| + |b*y0| exactly, for a flux-divergence row it is of the order of
    the sum of its face and source terms; it covers BC and phi rows, which balance.py leaves out), and the ratio
    |yldot_A - yldot_B| / M_i. A differing row is within the bound when the ratio is <= --bound (default 1e-12).
Verdict per case: BITWISE (yldot and Jacobian), WITHIN-BOUND (yldot rows differ, every ratio <= bound), BEYOND-BOUND,
or ERROR. Exit 0 when every case is BITWISE, 1 otherwise (2 on a refused option).
"""
import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import cases as C  # noqa: E402

V2 = os.path.join(C.DATA_ROOT, "v2.0", "states")
STATES = {c: os.path.join(V2, c, "prepare", "start_state.h5")
          for c in ["standin_dnull_imp2", "d3dHsm", "box2", "input_example"]}
# limiter_d has no v2.0 state (v2.0's comparison ran the four registry cases); its v1.0 state is the fixed state
STATES["limiter_d"] = os.path.join(C.DATA_ROOT, "v1.0", "states-lim", "limiter_d", "prepare", "start_state.h5")
FIVE = "standin_dnull_imp2,d3dHsm,box2,input_example,limiter_d"

CHILD = r'''
import json, os, sys
import numpy as np
spec = json.load(open(sys.argv[1]))
os.chdir(spec["rundir"])
sys.path.insert(0, spec["tools"])
import reconverge
reconverge._stub_matplotlib()
from uedge import bbb, com, ppp
from uedge.hdf5 import hdf5_restore
ns = {"__name__": "__deck__", "__file__": spec["deck"]}
exec(compile(open(spec["deck"]).read(), spec["deck"], "exec"), ns)
def restore():
    if spec["state"]:
        bbb.restart = 1
        hdf5_restore(spec["state"])
    for s in spec["set"]:
        exec(s, {"bbb": bbb, "com": com, "ppp": ppp})
restore()
out = {}
bbb.jaccapture = 1; bbb.jaccapskip = 0; bbb.jaccapcount = 0; bbb.jaccapn = 0
bbb.ftol = 1e20; bbb.itermx = 1; bbb.dtreal = 1e20; bbb.icntnunk = 0
com.iprint = 0
bbb.exmain()
nnz = int(bbb.jaccapnnz[0]); neq = int(bbb.jaccapneq[0])
out["jv"] = np.array(bbb.jaccapv[:nnz, 0]); out["jj"] = np.array(bbb.jaccapj[:nnz, 0])
out["ji"] = np.array(bbb.jaccapi[:neq + 1, 0])
restore()
bbb.pandf(-1, -1, bbb.neq, 1.0, bbb.yl, bbb.yldot)
neq = int(bbb.neq)
out["yldot"] = np.array(bbb.yldot[:neq]); out["sfscal"] = np.array(bbb.sfscal[:neq])
out["yl"] = np.array(bbb.yl[:neq])
np.savez(os.path.join(spec["rundir"], "out.npz"), **out)
'''


def state_of(case, overrides):
    if case in overrides:
        return overrides[case]
    if case in STATES and os.path.exists(STATES[case]):
        return STATES[case]
    c = C.get(case)
    if c.get("seed") == "profiles" or not c.get("state"):
        return None
    s = c["state"]
    return s if os.path.isabs(s) else os.path.join(c["dir"], s)


def run(py, case, label, out, sets, state):
    c = C.get(case)
    rd = os.path.join(out, case, label)
    os.makedirs(rd, exist_ok=True)
    for f in os.listdir(c["dir"]):
        s, d = os.path.join(c["dir"], f), os.path.join(rd, f)
        if os.path.isfile(s) and not os.path.lexists(d):
            os.symlink(s, d)
    spec = dict(rundir=rd, tools=TOOLS, deck=os.path.join(rd, c["deck"]), state=state, set=sets)
    sp = os.path.join(rd, "spec.json")
    with open(sp, "w") as f:
        json.dump(spec, f)
    cp = os.path.join(rd, "child.py")
    with open(cp, "w") as f:
        f.write(CHILD)
    npz = os.path.join(rd, "out.npz")
    if os.path.exists(npz):
        os.remove(npz)
    r = None
    for attempt in range(2):
        with open(os.path.join(rd, "log.txt"), "w") as lg:
            r = subprocess.run([py, "-I", cp, sp], cwd=rd, stdout=lg, stderr=subprocess.STDOUT,
                               env=dict(os.environ, OMP_NUM_THREADS="1"))
        if r.returncode >= 0:
            break
        with open(os.path.join(out, "signals.txt"), "a") as f:   # a signal: one retry, recorded
            f.write("%s %s exit %d, retried\n" % (case, label, r.returncode))
    return r.returncode, npz


def magnitude(np, A):
    """M_i = sum_j |J_ij| |yl_j| from A's CSR Jacobian (1-based ia/ja)."""
    ia, ja, jv, yl = A["ji"].astype(int), A["jj"].astype(int), A["jv"], A["yl"]
    neq = len(yl)
    prod = np.abs(jv) * np.abs(yl[ja - 1])
    rows = np.repeat(np.arange(neq), np.diff(ia))
    m = np.zeros(neq)
    np.add.at(m, rows, prod)
    return m


def compare(np, case, fa, fb, bound):
    A, B = np.load(fa), np.load(fb)
    ya, yb = A["yldot"], B["yldot"]
    d = (ya != yb) & ~((ya == 0) & (yb == 0)) & ~(np.isnan(ya) & np.isnan(yb))
    n = int(d.sum())
    mx = float(np.max(np.abs(ya - yb) * A["sfscal"])) if n else 0.0
    same_jac = (len(A["jv"]) == len(B["jv"]) and np.array_equal(A["jv"], B["jv"])
                and np.array_equal(A["jj"], B["jj"]) and np.array_equal(A["ji"], B["ji"]))
    res = dict(case=case, neq=len(ya), ndiff=n, max_scaled=mx, jac_nnz_a=len(A["jv"]), jac_nnz_b=len(B["jv"]),
               jac_bitwise=bool(same_jac))
    if not same_jac and len(A["jv"]) == len(B["jv"]) and np.array_equal(A["jj"], B["jj"]):
        dj = A["jv"] != B["jv"]
        res["jac_ndiff"] = int(dj.sum())
        res["jac_max_rel"] = float(np.max(np.abs(A["jv"] - B["jv"])[dj] /
                                          np.maximum(np.abs(A["jv"][dj]), 1e-300))) if dj.any() else 0.0
    if n:
        m = magnitude(np, A)
        ratio = np.abs(ya - yb)[d] / np.maximum(m[d], 1e-300)
        res["max_ratio"] = float(np.nanmax(ratio)) if np.isfinite(ratio).any() else float("nan")
        # a non-finite difference or magnitude never passes (NaN > bound is False: review I1-M1)
        res["n_beyond"] = int((~(ratio <= bound)).sum())
        res["worst_rows"] = [int(i) + 1 for i in np.nonzero(d)[0][np.argsort(-ratio)[:5]]]
        res["max_rel_to_row"] = float(np.max(np.abs(ya - yb)[d] / np.maximum(np.abs(ya[d]), 1e-300)))
    if n == 0 and same_jac:
        res["verdict"] = "BITWISE"
    elif n == 0:
        res["verdict"] = "YLDOT-BITWISE-JAC-DIFFERS"
    elif res["n_beyond"] == 0:
        res["verdict"] = "WITHIN-BOUND"
    else:
        res["verdict"] = "BEYOND-BOUND"
    return res


def line(r):
    if r["verdict"] == "ERROR":
        return "%-28s ERROR %s" % (r["case"], r.get("why", ""))
    s = "%-28s yldot rows differing %d / %d, max scaled %.3e; jac nnz A %d B %d bitwise %s" % (
        r["case"], r["ndiff"], r["neq"], r["max_scaled"], r["jac_nnz_a"], r["jac_nnz_b"], r["jac_bitwise"])
    if "jac_ndiff" in r:
        s += " (%d entries, max rel %.2e)" % (r["jac_ndiff"], r["jac_max_rel"])
    if r["ndiff"]:
        s += "; max |dA-B|/M %.3e (beyond bound %d; max rel to row %.2e)" % (
            r["max_ratio"], r["n_beyond"], r["max_rel_to_row"])
    s += "  -> " + r["verdict"]
    if r["verdict"] == "WITHIN-BOUND" and not r["jac_bitwise"]:
        s += " (the bound covers yldot only: check the Jacobian with a --nofma pair, level N, or jaccheck, level R)"
    return s


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--a", required=True, help="python of build A")
    p.add_argument("--b", required=True, help="python of build B")
    p.add_argument("--out", required=True)
    p.add_argument("--cases", default=FIVE)
    p.add_argument("--variants", default="", help="comma list of further cases.py entries (switch variants)")
    p.add_argument("--set", action="append", default=[], help="statement for A and B after the restore")
    p.add_argument("--set-b", action="append", default=[], help="statement for B only")
    p.add_argument("--state", action="append", default=[], help="CASE=PATH: the start state of one case")
    p.add_argument("--jobs", type=int, default=4, help="children at once (one thread each)")
    p.add_argument("--bound", type=float, default=1e-12, help="level-N/R bound on |dyldot|/M per row")
    p.add_argument("--jac", action="store_true", help="accepted for compatibility: the Jacobian is always captured")
    p.add_argument("--nojac", action="store_true", help="refused")
    a = p.parse_args()
    if a.nojac:
        print("yldot_bit.py: --nojac is refused: without the Jacobian's exmain the comparison calls pandf before "
              "exmain and compares nothing (findings/T478.md Traps; T479)", file=sys.stderr)
        sys.exit(2)
    import numpy as np
    a.a, a.b, a.out = os.path.abspath(a.a), os.path.abspath(a.b), os.path.abspath(a.out)
    overrides = dict(s.split("=", 1) for s in a.state)
    names = [c for c in a.cases.split(",") if c] + [v for v in a.variants.split(",") if v]
    os.makedirs(a.out, exist_ok=True)
    jobs = []
    for case in names:
        st = state_of(case, overrides)
        jobs.append((a.a, case, "A", a.out, a.set, st))
        jobs.append((a.b, case, "B", a.out, a.set + a.set_b, st))
    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        done = list(ex.map(lambda j: run(*j), jobs))
    results = []
    for i, case in enumerate(names):
        (ra, fa), (rb, fb) = done[2 * i], done[2 * i + 1]
        if ra or rb or not (os.path.exists(fa) and os.path.exists(fb)):
            results.append(dict(case=case, verdict="ERROR", why="exit A %s B %s" % (ra, rb)))
            continue
        results.append(compare(np, case, fa, fb, a.bound))
    ok = all(r["verdict"] == "BITWISE" for r in results)
    within = all(r["verdict"] in ("BITWISE", "WITHIN-BOUND") for r in results)
    hdr = "A %s\nB %s\nset %s set-b %s bound %g\n" % (a.a, a.b, a.set, a.set_b, a.bound)
    txt = hdr + "\n".join(line(r) for r in results) + "\nverdict: " + (
        "BITWISE" if ok else ("WITHIN-BOUND" if within else "DIFFERS")) + "\n"
    print(txt)
    with open(os.path.join(a.out, "summary.txt"), "w") as f:
        f.write(txt)
    with open(os.path.join(a.out, "summary.json"), "w") as f:
        json.dump(dict(a=a.a, b=a.b, set=a.set, set_b=a.set_b, bound=a.bound, results=results), f, indent=1)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
