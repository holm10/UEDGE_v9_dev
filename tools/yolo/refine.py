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
  run    --case C --python P --out DIR [--levels 2] [--base-state S] [--base-balance DIR]   one case, all levels
  child  spec.json                                                                         internal (step 2)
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
    return run(a)


if __name__ == "__main__":
    sys.exit(main())
