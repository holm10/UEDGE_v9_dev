#!/usr/bin/env python3
"""Refinement driver of the balance diagnostic (T464, epic T455 F6): a case at doubled nxleg/nxcore/nysol/nycore,
the solution carried over with gridseq/refpla (bbb/griddubl.m), reconverged with reconverge.py's route.

A level k (factor F = 2^k) is made from level k-1 (k = 1: the registry case and its converged base state):
  1. case directory <out>/<case>/x<F>/case/: links to the case's files and a wrapper deck input.py that runs the
     original deck, multiplies com.nxleg, nxcore, nysol, nycore by F, sets newgeo = 1 and calls allocate() again
     (the grid is regenerated: gengrid = 1 for both refinable cases, slab and EFIT).
  2. interpolation (one subprocess): the level k-1 deck, restore its converged state, double the four counts,
     newgeo = 1, isnintp = 0 (the old interpolator: refpla, which needs exactly doubled nx and ny), one exmain with
     ftol = 1e20 (no Newton step: the state is refpla's interpolation), hdf5_save -> interp.h5.
  3. reconverge (reconverge.reconverge: forced Newton, then the rundt ladder) from interp.h5 with the wrapper deck.
  4. balance.py on the converged state; `order` across x1 (the base report), x2, x4.

Commands:
  run        --case C --python P --out DIR [--levels 2] [--base-state S] [--base-balance DIR]   one case, all levels
  rebalance  --case C --python P --out DIR [--jobs 2]     balance.py again on x1 (base state) and every level (T477)
  localize   --case C --out DIR [--top 5]                 where each kind-3 term changes: per x1 cell class, the
                                                          plate-adjacent fine cells, the largest cells (T477)
  report     --case C --out DIR                           rebuild order.json and refine.md from refine.json
  child      spec.json                                    internal (step 2)
Example:
  python tools/yolo/refine.py run --case box2 --python .venv/bin/python --out ../uedge-wt/data/T455/refine-v0.0-base
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

COUNTS = ("nxleg", "nxcore", "nysol", "nycore")

WRAPPER = '''# refine.py (T464): {case} at {factor} x nxleg, nxcore, nysol, nycore; generated, do not edit
_orig = {orig!r}
exec(compile(open(_orig).read(), _orig, "exec"))
from uedge import bbb, com
for _a in (com.nxleg, com.nxcore, com.nysol, com.nycore):
    _a[...] = _a * {factor}
bbb.newgeo = 1
bbb.allocate()
'''


def _child(spec_path):
    with open(spec_path) as f:
        spec = json.load(f)
    os.chdir(spec["rundir"])
    out = dict(error=None)
    t0 = time.time()
    try:
        import reconverge
        reconverge._stub_matplotlib()
        import numpy as np
        from uedge import bbb, com
        from uedge.hdf5 import hdf5_restore, hdf5_save
        ns = {"__name__": "__deck__", "__file__": spec["deck"]}
        with open(spec["deck"]) as f:
            exec(compile(f.read(), spec["deck"], "exec"), ns)
        bbb.restart = 1
        hdf5_restore(spec["state"])
        nx0, ny0 = int(com.nx), int(com.ny)
        out["old"] = dict(nx=nx0, ny=ny0, counts={k: np.array(getattr(com, k)).tolist() for k in COUNTS})
        for k in COUNTS:
            a = getattr(com, k)
            a[...] = a * 2
        bbb.newgeo = 1
        bbb.isnintp = 0
        bbb.icntnunk = 0
        bbb.dtreal = 1e20
        bbb.isbcwdt = 0
        bbb.ftol = 1e20
        bbb.itermx = 1
        bbb.exmain()
        out["new"] = dict(nx=int(com.nx), ny=int(com.ny), neq=int(bbb.neq),
                          counts={k: np.array(getattr(com, k)).tolist() for k in COUNTS})
        if int(com.nx) != 2 * nx0 or int(com.ny) != 2 * ny0:
            raise Exception("refine: nx, ny = {}, {} is not twice {}, {}".format(com.nx, com.ny, nx0, ny0))
        bbb.pandf(-1, -1, bbb.neq, 1.0, bbb.yl, bbb.yldot)
        v = np.asarray(bbb.yldot[:bbb.neq]) * np.asarray(bbb.sfscal[:bbb.neq])
        out["fnrm_max_interp"] = float(np.max(np.abs(v)))
        hdf5_save(os.path.join(spec["rundir"], "interp.h5"))
    except BaseException as e:
        import traceback
        out["error"] = "".join(traceback.format_exception_only(type(e), e)).strip()
        out["traceback"] = traceback.format_exc()
    out["wall_s"] = time.time() - t0
    with open(os.path.join(spec["rundir"], "interp.json"), "w") as f:
        json.dump(out, f, indent=1)


def _run_child(python, rundir, spec):
    sp = os.path.join(rundir, "spec.json")
    with open(sp, "w") as f:
        json.dump(spec, f, indent=1)
    env = dict(os.environ)
    env["HOME"] = rundir
    env["OMP_NUM_THREADS"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("PYTHONPATH", None)
    with open(os.path.join(rundir, "run.log"), "w") as lf:
        subprocess.run([python, "-I", os.path.abspath(__file__), "child", sp], cwd=rundir, env=env, stdout=lf,
                       stderr=subprocess.STDOUT)
    with open(os.path.join(rundir, "interp.json")) as f:
        return json.load(f)


def make_case_dir(case, factor, d):
    """Links to every file of the registry case except its deck, plus the wrapper deck."""
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    for f in os.listdir(case["dir"]):
        src = os.path.join(case["dir"], f)
        if os.path.isfile(src) and f != case["deck"]:
            os.symlink(src, os.path.join(d, f))
    with open(os.path.join(d, case["deck"]), "w") as f:
        f.write(WRAPPER.format(case=case["name"], factor=factor, orig=case["deck_path"]))
    c = dict(case)
    c["dir"] = d
    c["deck_path"] = os.path.join(d, case["deck"])
    c["origin"] = "refine.py: {} x {}".format(case["name"], factor)
    return c


def run(args):
    import cases as reg
    import reconverge
    import balance
    python = os.path.abspath(args.python)
    case = reg.get(args.case)
    out = os.path.join(os.path.abspath(args.out), args.case)
    os.makedirs(out, exist_ok=True)
    state = args.base_state or os.path.join(balance.BASELINE, args.case, "prepare", "start_state.h5")
    prev_case = case
    opts = argparse.Namespace(**{k: v for k, v in reconverge.DEFAULTS.items()})
    opts.route = "auto"
    opts.timeout = args.timeout
    summary = dict(case=args.case, python=python, base_state=state, levels=[])
    runs = [("x1", os.path.join(args.base_balance, args.case))] if args.base_balance else []
    for k in range(1, args.levels + 1):
        F = 2 ** k
        ld = os.path.join(out, "x%d" % F)
        os.makedirs(ld, exist_ok=True)
        lcase = make_case_dir(case, F, os.path.join(ld, "case"))
        # 2. interpolation from the previous level
        idir = os.path.join(ld, "interp")
        if os.path.exists(idir):
            shutil.rmtree(idir)
        reconverge._link_case(prev_case, idir)
        t0 = time.time()
        ir = _run_child(python, idir, dict(rundir=idir, deck=os.path.join(idir, prev_case["deck"]), state=state))
        lev = dict(factor=F, interp=ir, interp_wall_s=time.time() - t0)
        summary["levels"].append(lev)
        print("x{}: interpolation {}".format(F, "ok" if not ir.get("error") else ir["error"]), flush=True)
        if ir.get("error"):
            break
        # 3. reconverge
        cdir = os.path.join(ld, "converge")
        os.makedirs(cdir, exist_ok=True)
        r = reconverge.reconverge(python, lcase, os.path.join(idir, "interp.h5"), cdir, opts, "x%d" % F)
        crashes = [a.get("exit") for a in r.get("attempts", []) if isinstance(a.get("exit"), int) and a["exit"] < 0]
        if not r["converged"] and crashes:
            # a child killed by a signal (seen once: d3dHsm x2 rundt, SIGTRAP, not reproduced on rerun): retry once
            lev["crashed_attempts"] = [dict(route=a.get("route"), exit=a.get("exit"), log=a.get("rundir"))
                                       for a in r["attempts"]]
            print("x{}: a child died by signal {}; retrying once".format(F, crashes), flush=True)
            cdir2 = os.path.join(ld, "converge-retry")
            os.makedirs(cdir2, exist_ok=True)
            r = reconverge.reconverge(python, lcase, os.path.join(idir, "interp.h5"), cdir2, opts, "x%d" % F)
        lev["reconverge"] = {k: r.get(k) for k in ("route", "converged", "newton_iterations", "wall_s", "fnrm_max",
                                                   "fnrm_l2", "final_state", "grid", "fnrm_start")}
        print("x{}: reconverge route {} converged {} fnrm_max {} wall {:.0f} s".format(
            F, r["route"], r["converged"], r.get("fnrm_max"), r["wall_s"]), flush=True)
        if not r["converged"]:
            break
        # 4. balance
        bdir = os.path.join(ld, "balance")
        p, rd = balance.run_case(python, lcase, r["final_state"], bdir, "x%d" % F, args.ftol)
        p.wait()
        b = balance.load(rd)
        lev["balance"] = rd
        lev["balance_error"] = b.get("error")
        runs.append(("x%d" % F, rd))
        print("x{}: balance {}".format(F, b.get("error") or "ok"), flush=True)
        prev_case, state = lcase, r["final_state"]
    summary["runs"] = runs
    with open(os.path.join(out, "refine.json"), "w") as f:
        json.dump(summary, f, indent=1, default=str)
    write_report(out, summary)
    return 0 if all((lv.get("reconverge") or {}).get("converged") for lv in summary["levels"]) and \
        len(summary["levels"]) == args.levels else 1


def write_report(out, summary):
    """order.json and refine.md of one case from its refine.json (balance.order over x1, x2, x4, ...)."""
    import balance
    runs = summary.get("runs") or []
    args = argparse.Namespace(case=summary["case"])
    if len(runs) >= 2:
        o = balance.order([(n, balance.load(d)) for n, d in runs])
        o["case"] = args.case
        with open(os.path.join(out, "order.json"), "w") as f:
            json.dump(o, f, indent=1)
        L = ["# Refinement of {} (T464)".format(args.case), ""]
        L += ["| level | grid | route | Newton its | wall s | final fnrm max |", "|---|---|---|---|---|---|"]
        for lev in summary["levels"]:
            rc = lev.get("reconverge") or {}
            g = (lev["interp"].get("new") or {})
            L.append("| x{} | {}x{} (neq {}) | {} | {} | {} | {} |".format(
                lev["factor"], g.get("nx"), g.get("ny"), g.get("neq"), rc.get("route"), rc.get("newton_iterations"),
                balance.fmt(rc.get("wall_s"), "{:.0f}"), balance.fmt(rc.get("fnrm_max"))))
        L.append("")
        L += balance.order_md(o)
        with open(os.path.join(out, "refine.md"), "w") as f:
            f.write("\n".join(L) + "\n")
        print("\n".join(L))


def _level_case(case, out, F):
    """The registry case (F = 1) or the wrapper case of level F as make_case_dir made it (no rewrite)."""
    if F == 1:
        return case
    d = os.path.join(out, "x%d" % F, "case")
    c = dict(case)
    c["dir"] = d
    c["deck_path"] = os.path.join(d, case["deck"])
    c["origin"] = "refine.py: {} x {}".format(case["name"], F)
    return c


def rebalance(args):
    """balance.py on every level's converged state again (x1 from the base state into <out>/<case>/x1/balance),
    e.g. after balance.py gained an output (kind3_cells.npz, T477); refine.json's runs then name these dirs."""
    import cases as reg
    import balance
    python = os.path.abspath(args.python)
    case = reg.get(args.case)
    out = os.path.join(os.path.abspath(args.out), args.case)
    with open(os.path.join(out, "refine.json")) as f:
        summary = json.load(f)
    jobs = [(1, case, summary["base_state"], os.path.join(out, "x1", "balance"))]
    for lv in summary["levels"]:
        rc = lv.get("reconverge") or {}
        if rc.get("converged"):
            F = lv["factor"]
            jobs.append((F, _level_case(case, out, F), rc["final_state"], os.path.join(out, "x%d" % F, "balance")))
    runs, procs = [], []
    for F, c, st, bdir in jobs:
        while len([p for p in procs if p.poll() is None]) >= args.jobs:
            time.sleep(1)
        p, rd = balance.run_case(python, c, st, bdir, "x%d" % F, args.ftol)
        procs.append(p)
        runs.append(("x%d" % F, rd))
    for p in procs:
        p.wait()
    for n, rd in runs:
        print("{}: balance {}".format(n, balance.load(rd).get("error") or "ok"), flush=True)
    summary["runs"] = runs
    with open(os.path.join(out, "refine.json"), "w") as f:
        json.dump(summary, f, indent=1, default=str)
    write_report(out, summary)
    return 0


# ----------------------------------------------------------------------------------------------------------------
# localize (T477): where under refinement a kind-3 term changes
# ----------------------------------------------------------------------------------------------------------------

def _classes(np, c):
    """Class of every interior cell of the coarse (x1) grid: plate (the column next to a plate), xpt (the cells
    around an X-point: the columns on either side of each cut, the two rows at the separatrix), rbdry (the rows
    next to the core/PFR boundary and the wall), interior. Priority in that order."""
    nx, ny = int(c["nx"]), int(c["ny"])
    cls = np.full((nx + 2, ny + 2), "", dtype=object)
    cls[1:nx + 1, 1:ny + 1] = "interior"
    cls[1:nx + 1, 1] = "rbdry"
    cls[1:nx + 1, ny] = "rbdry"
    sep = int(c["iysptrx"])
    for j in range(len(np.atleast_1d(c["ixpt1"]))):
        for ix in (int(np.atleast_1d(c["ixpt1"])[j]), int(np.atleast_1d(c["ixpt1"])[j]) + 1,
                   int(np.atleast_1d(c["ixpt2"])[j]), int(np.atleast_1d(c["ixpt2"])[j]) + 1):
            if 1 <= ix <= nx:
                for iy in (sep, sep + 1):
                    if 1 <= iy <= ny:
                        cls[ix, iy] = "xpt"
    for j in range(len(np.atleast_1d(c["ixlb"]))):
        lb, rb = int(np.atleast_1d(c["ixlb"])[j]), int(np.atleast_1d(c["ixrb"])[j])
        if int(np.atleast_1d(c["isfixlb"])[j]) == 0:
            cls[lb + 1, 1:ny + 1] = "plate"
        if int(np.atleast_1d(c["isfixrb"])[j]) == 0:
            cls[rb, 1:ny + 1] = "plate"
    return cls


def _plate_columns(np, c):
    """Fine-grid interior columns next to a plate (ix of the first/last cell) of the level's own grid."""
    cols = []
    for j in range(len(np.atleast_1d(c["ixlb"]))):
        lb, rb = int(np.atleast_1d(c["ixlb"])[j]), int(np.atleast_1d(c["ixrb"])[j])
        if int(np.atleast_1d(c["isfixlb"])[j]) == 0:
            cols.append((lb + 1, lb + 2))
        if int(np.atleast_1d(c["isfixrb"])[j]) == 0:
            cols.append((rb, rb - 1))
    return cols


def _xpt_rings(np, c, a, n=4):
    """The term summed over rings of the level's own cells around the first X-point: ring 0 = the 8 cells that
    touch it, ring k = the cells k cells away (max of the poloidal distance to the nearer cut and the radial
    distance to the separatrix rows). Ring 1's ratio per doubling is 2^(a-2) for an integrand ~ r^-a: 1 = 1/r^2
    (log-divergent integral), 0.25 = bounded, in between an integrable singularity."""
    nx, ny = int(c["nx"]), int(c["ny"])
    x1, x2 = int(np.atleast_1d(c["ixpt1"])[0]), int(np.atleast_1d(c["ixpt2"])[0])
    s = int(c["iysptrx"])
    IX, IY = np.meshgrid(np.arange(nx + 2), np.arange(ny + 2), indexing="ij")
    dy = np.where(IY <= s, s - IY, IY - s - 1)
    dx = np.minimum(np.abs(np.where(IX <= x1, x1 - IX, IX - x1 - 1)), np.abs(np.where(IX <= x2, x2 - IX, IX - x2 - 1)))
    d = np.maximum(dx, dy)
    inner = (IX >= 1) & (IX <= nx) & (IY >= 1) & (IY <= ny)
    return [float(np.sum(a[(d == k) & inner])) for k in range(n)]


def localize(args):
    import math
    import numpy as np
    out = os.path.join(os.path.abspath(args.out), args.case)
    with open(os.path.join(out, "refine.json")) as f:
        summary = json.load(f)
    runs = summary["runs"]
    lv = []
    for n, rd in runs:
        npz = os.path.join(rd, "kind3_cells.npz")
        if not os.path.exists(npz):
            raise SystemExit("localize: {} has no kind3_cells.npz (run `refine.py rebalance` first)".format(rd))
        lv.append((n, int(n[1:]), dict(np.load(npz, allow_pickle=False))))
    c0 = lv[0][2]
    nx0, ny0 = int(c0["nx"]), int(c0["ny"])
    cls = _classes(np, c0)
    classes = ["plate", "xpt", "rbdry", "interior"]
    keys = sorted(k for k in c0 if k.startswith("k3|"))
    res = dict(case=args.case, levels=[n for n, _, _ in lv], terms=[])

    def coarse(F, a):
        """sum of a fine-level cell array over each x1 cell (fine interior ix -> ceil(ix/F))."""
        nxf, nyf = a.shape[0] - 2, a.shape[1] - 2
        if nxf != F * nx0 or nyf != F * ny0:
            raise SystemExit("localize: level x{} grid {}x{} is not {} x {}x{}".format(F, nxf, nyf, F, nx0, ny0))
        ix = (np.arange(1, nxf + 1) + F - 1) // F
        iy = (np.arange(1, nyf + 1) + F - 1) // F
        C = np.zeros((nx0 + 2, ny0 + 2))
        np.add.at(C, (ix[:, None], iy[None, :]), a[1:nxf + 1, 1:nyf + 1])
        return C

    def pord(d):
        return [math.log(abs(d[i] / d[i + 1]), 2) if d[i] and d[i + 1] and d[i] / d[i + 1] > 0 else None
                for i in range(len(d) - 1)]

    for k in keys:
        _, term, eq = k.split("|")
        C = []
        for n, F, c in lv:
            if k not in c:
                break
            C.append(coarse(F, c[k]))
        if len(C) != len(lv):
            continue
        tot = [float(np.sum(x)) for x in C]
        if max(abs(x) for x in tot) == 0.0:
            continue
        byc = {}
        for cl in classes:
            m = cls == cl
            v = [float(np.sum(x[m])) for x in C]
            d = [v[i + 1] - v[i] for i in range(len(v) - 1)]
            byc[cl] = dict(values=v, diffs=d, p_observed=pord(d))
        dt = [tot[i + 1] - tot[i] for i in range(len(tot) - 1)]
        share = {cl: (byc[cl]["diffs"][-1] / dt[-1] if dt and dt[-1] else None) for cl in classes}
        last = C[-1] - C[-2]
        order_ = np.argsort(-np.abs(last), axis=None)[:args.top]
        top = []
        for flat in order_:
            ix, iy = np.unravel_index(flat, last.shape)
            if last[ix, iy] == 0:
                continue
            top.append(dict(ix=int(ix), iy=int(iy), cls=str(cls[ix, iy]), values=[float(x[ix, iy]) for x in C],
                            diff_last=float(last[ix, iy])))
        # the fine cells next to each plate: their own sum over iy at every level (cell-local behaviour)
        platecells = []
        for n, F, c in lv:
            row = {}
            for (c1, c2) in _plate_columns(np, c):
                a = c[k]
                row["ix=%d" % c1] = float(np.sum(a[c1, 1:-1]))
                row["ix=%d" % c2] = float(np.sum(a[c2, 1:-1]))
            platecells.append(dict(level=n, cols=row,
                                   first=sum(v for kk, v in row.items() if kk in
                                             ["ix=%d" % p[0] for p in _plate_columns(np, c)])))
        firsts = [p["first"] for p in platecells]
        ratios = [firsts[i + 1] / firsts[i] if firsts[i] else None for i in range(len(firsts) - 1)]
        rings = [_xpt_rings(np, c, c[k]) for _, _, c in lv]
        r1 = [r[1] for r in rings]
        res["terms"].append(dict(key=term, eq=eq, values=tot, diffs=dt, p_observed=pord(dt), by_class=byc,
                                 share_last=share, top_cells=top, plate_first_cells=firsts,
                                 plate_first_ratio=ratios, plate_cells=platecells, xpt_rings=rings,
                                 xpt_ring1_ratio=[r1[i + 1] / r1[i] if r1[i] else None
                                                  for i in range(len(r1) - 1)]))
    with open(os.path.join(out, "localize.json"), "w") as f:
        json.dump(res, f, indent=1)
    L = ["# Localisation of the kind-3 changes under refinement: {} (T477)".format(args.case), "",
         "Every level's per-cell term (balance.py's kind3_cells.npz) summed over the x1 cell that contains it "
         "(fine interior ix -> ceil(ix/F), iy likewise). Classes of x1 cells: plate (the column next to a plate), "
         "xpt (the columns on each side of a cut, at the two separatrix rows), rbdry (the rows next to the core/PFR "
         "boundary and the wall), interior. p = log2(d_i/d_(i+1)) of successive differences. 'first plate cells': "
         "the term summed over the fine cells next to the plate(s) at each level, and its ratio per doubling (0.5: a "
         "bounded integrand, 0.71: an integrable 1/sqrt singularity, 1: a 1/s singularity, the integral grows by a "
         "constant per doubling).", "",
         "| term | eq | class | values ({}) | differences | p observed | share of last difference |".format(
             ", ".join(res["levels"])),
         "|---|---|---|---|---|---|---|"]
    f3 = lambda v: ", ".join(balance_fmt(x) for x in v)
    for t in res["terms"]:
        L.append("| {} | {} | all | {} | {} | {} | 1 |".format(t["key"], t["eq"], f3(t["values"]), f3(t["diffs"]),
                                                               ", ".join(balance_fmt(x, "{:.2f}")
                                                                         for x in t["p_observed"])))
        for cl in classes:
            b = t["by_class"][cl]
            if not any(b["values"]):
                continue
            L.append("| | | {} | {} | {} | {} | {} |".format(cl, f3(b["values"]), f3(b["diffs"]),
                                                             ", ".join(balance_fmt(x, "{:.2f}")
                                                                       for x in b["p_observed"]),
                                                             balance_fmt(t["share_last"][cl], "{:.2f}")))
    L += ["", "| term | eq | first plate cells per level | ratio per doubling | largest last-doubling changes "
              "(x1 cell ix,iy class: change) |", "|---|---|---|---|---|"]
    for t in res["terms"]:
        L.append("| {} | {} | {} | {} | {} |".format(
            t["key"], t["eq"], f3(t["plate_first_cells"]), ", ".join(balance_fmt(x, "{:.2f}")
                                                                    for x in t["plate_first_ratio"]),
            "; ".join("{},{} {}: {}".format(c["ix"], c["iy"], c["cls"], balance_fmt(c["diff_last"]))
                      for c in t["top_cells"])))
    L += ["", "Rings around the first X-point (each level's own cells; ring 0 = the 8 cells touching it): ring 1's "
              "ratio per doubling is 2^(a-2) for an integrand ~ r^-a: 1 for 1/r^2 (the integral grows by a "
              "constant per doubling), 0.25 for a bounded one.", "",
          "| term | eq | rings 0..3 per level | ring 1 ratio per doubling |", "|---|---|---|---|"]
    for t in res["terms"]:
        L.append("| {} | {} | {} | {} |".format(
            t["key"], t["eq"], "; ".join("{}: {}".format(n, f3(r)) for n, r in zip(res["levels"], t["xpt_rings"])),
            ", ".join(balance_fmt(x, "{:.2f}") for x in t["xpt_ring1_ratio"])))
    with open(os.path.join(out, "localize.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))
    return 0


def balance_fmt(x, f="{:.3e}"):
    import balance
    return balance.fmt(x, f)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("child"); c.add_argument("spec")
    p = sub.add_parser("run")
    p.add_argument("--case", required=True); p.add_argument("--python", required=True)
    p.add_argument("--out", required=True); p.add_argument("--levels", type=int, default=1)
    p.add_argument("--base-state", default=None, help="converged state of the case (default: T463 baseline)")
    p.add_argument("--base-balance", default=None, help="balance output dir of the base (x1) level, for `order`")
    p.add_argument("--ftol", type=float, default=1e-8); p.add_argument("--timeout", type=float, default=3600)
    p = sub.add_parser("rebalance", help="balance.py again on every level (x1 included), then report")
    p.add_argument("--case", required=True); p.add_argument("--python", required=True)
    p.add_argument("--out", required=True); p.add_argument("--ftol", type=float, default=1e-8)
    p.add_argument("--jobs", type=int, default=2)
    p = sub.add_parser("localize", help="where each kind-3 term changes between levels (needs rebalance's npz)")
    p.add_argument("--case", required=True); p.add_argument("--out", required=True)
    p.add_argument("--top", type=int, default=5)
    p = sub.add_parser("report", help="rebuild order.json and refine.md of <out>/<case> from refine.json")
    p.add_argument("--case", required=True); p.add_argument("--out", required=True)
    p.add_argument("--base-balance", default=None, help="x1 balance dir, if refine.json has no runs list")
    a = ap.parse_args()
    if a.cmd == "report":
        d = os.path.join(os.path.abspath(a.out), a.case)
        with open(os.path.join(d, "refine.json")) as f:
            summary = json.load(f)
        if not summary.get("runs"):
            runs = [("x1", os.path.join(a.base_balance, a.case))] if a.base_balance else []
            runs += [("x%d" % lv["factor"], lv["balance"]) for lv in summary["levels"] if lv.get("balance")]
            summary["runs"] = runs
            with open(os.path.join(d, "refine.json"), "w") as f:
                json.dump(summary, f, indent=1, default=str)
        write_report(d, summary)
        return 0
    if a.cmd == "child":
        _child(a.spec)
        return 0
    if a.cmd == "rebalance":
        return rebalance(a)
    if a.cmd == "localize":
        return localize(a)
    return run(a)


if __name__ == "__main__":
    sys.exit(main())
