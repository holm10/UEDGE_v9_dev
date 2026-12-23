#!/usr/bin/env python3
"""Wall time per call of UeBalance's Python diagnostics against the Fortran routines they port (T464-18, epic T455).

src/uedge/balance.py ports bbb.engbal, pradpltwl, plateflux, wallflux and outwallflux to UeBalance and adds
UeBalance.engbal_corrected (the corrected total-energy balance, no Fortran counterpart: timed against bbb.engbal).
This tool times each pair at one state of a registry case, one child process per case, single thread
(OMP_NUM_THREADS = 1):

  - the deck, the case's start state (balcheck.py's), one bbb.exmain() that does not move the state (ftol 1e20,
    itermx 1, isoutwall 1) and one full pandf(-1,-1);
  - per routine: --warmup calls of each side, then --calls rounds of one Fortran call and one Python call
    (interleaved, so both see the same machine load), each timed with time.perf_counter;
  - Fortran outwallflux has no Python wrapper: it is called through ctypes (the symbol outwallflux_ of the loaded
    bbbpy library, the same module data).
The Fortran routines were removed at T464-18 step 7: on a build without them only the Python side is timed (the
Fortran columns read "-"); the Fortran timings of step 8 are in data/T455/T464-18/step8/time-*.

Writes <out>/<case>/baltime.json and <out>/baltime.md: median and minimum per call [ms] of each side, and the ratio
Python / Fortran of the medians. The UeBalance timed is the one in this worktree's src/uedge/balance.py (loaded from
its file); --balance names another file. The JSON records the file loaded and the machine load (uptime) before and
after each case.

Commands:
  run --python P --out DIR [--cases a,b] [--calls 15] [--warmup 3] [--balance FILE] [--label L]
  md  --out DIR [--before DIR]          rebuild baltime.md (with --before: the before/after table of two runs)
  child spec.json                        internal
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
BALANCE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "src", "uedge", "balance.py")
CASES = ["box2", "d3dHsm", "input_example", "standin_dnull_imp2", "d_c"]
# (name, Fortran call, Python method); engbal_corrected has no Fortran routine: bbb.engbal is its reference
ROUTINES = [
    ("engbal", "engbal", "engbal"),
    ("pradpltwl", "pradpltwl", "pradpltwl"),
    ("plateflux", "plateflux", "plateflux"),
    ("wallflux", "wallflux", "wallflux"),
    ("outwallflux", "outwallflux", "outwallflux"),
    ("engbal_corrected", "engbal", "engbal_corrected"),
]


def _uptime():
    try:
        return subprocess.run(["uptime"], capture_output=True, text=True).stdout.strip()
    except Exception:
        return ""


# ==============================================================================================================
# child
# ==============================================================================================================

def _child(spec_path):
    import ctypes
    import statistics
    with open(spec_path) as f:
        spec = json.load(f)
    os.chdir(spec["rundir"])
    out = dict(case=spec["case"], state=spec["state"], error=None, uptime_start=_uptime())
    try:
        import balcheck
        import reconverge
        reconverge._stub_matplotlib()
        import uedge
        from uedge import bbb, com
        from uedge.hdf5 import hdf5_restore
        mod = balcheck._load_balance(spec["balance"])
        out["balance_file"] = os.path.abspath(mod.__file__)
        out["uedge_file"] = os.path.abspath(uedge.__file__)
        ns = {"__name__": "__deck__", "__file__": spec["deck"]}
        with open(spec["deck"]) as f:
            exec(compile(f.read(), spec["deck"], "exec"), ns)
        bbb.restart = 1
        hdf5_restore(spec["state"])
        bbb.isoutwall = 1
        bbb.dtreal = 1e20
        bbb.isbcwdt = 0
        bbb.ftol = 1e20
        bbb.itermx = 1
        bbb.icntnunk = 0
        com.iprint = 0
        bbb.exmain()
        bbb.pandf(-1, -1, bbb.neq, 1.0, bbb.yl, bbb.yldot)
        if int(bbb.ishosor) == 1:
            raise RuntimeError("ishosor = 1: engbal overwrites prad at every call; not timed")
        out["meta"] = dict(nx=int(com.nx), ny=int(com.ny), nxpt=int(com.nxpt), nisp=int(com.nisp),
                           ngsp=int(com.ngsp), isimpon=int(bbb.isimpon))
        import uedge.bbbpy as bbbpy
        lib = ctypes.CDLL(bbbpy.__file__)
        fortran = {}        # the routines this build still has (none after T464-18 step 7)
        if hasattr(bbb, "engbal"):
            fortran["engbal"] = lambda: bbb.engbal(1.0)
        for fname in ("pradpltwl", "plateflux", "wallflux"):
            if hasattr(bbb, fname):
                fortran[fname] = getattr(bbb, fname)
        if hasattr(lib, "outwallflux_"):
            fortran["outwallflux"] = lib.outwallflux_
        bal = mod.UeBalance()
        res = {}
        for name, fname, pname in ROUTINES:
            if spec["routines"] and name not in spec["routines"]:
                continue
            if not hasattr(bal, pname):
                res[name] = dict(error="no UeBalance." + pname)
                continue
            meth = getattr(bal, pname)
            pcall = (lambda m=meth: m(1.0)) if pname in ("engbal", "engbal_corrected") else meth
            fcall = fortran.get(fname, lambda: None)
            for _ in range(spec["warmup"]):
                fcall()
                pcall()
            tf, tp = [], []
            for _ in range(spec["calls"]):
                t = time.perf_counter()
                fcall()
                tf.append(time.perf_counter() - t)
                t = time.perf_counter()
                pcall()
                tp.append(time.perf_counter() - t)
            res[name] = dict(fortran_routine=fname, python_method=pname, calls=spec["calls"],
                             python_median_ms=1e3 * statistics.median(tp), python_min_ms=1e3 * min(tp))
            if fname in fortran:
                res[name].update(fortran_median_ms=1e3 * statistics.median(tf), fortran_min_ms=1e3 * min(tf))
                res[name]["ratio"] = res[name]["python_median_ms"] / res[name]["fortran_median_ms"]
        out["result"] = res
    except BaseException as e:
        import traceback
        out["error"] = "".join(traceback.format_exception_only(type(e), e)).strip()
        out["traceback"] = traceback.format_exc()
    out["uptime_end"] = _uptime()
    with open(os.path.join(spec["rundir"], "baltime.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)


# ==============================================================================================================
# parent
# ==============================================================================================================

def run_case(python, case_name, out, balance, a):
    import balcheck
    import cases as reg
    import reconverge
    case = reg.get(case_name)
    state = balcheck._start(case_name) or os.path.join(case["dir"], case["state"])
    rundir = os.path.join(out, case_name)
    if os.path.exists(rundir):
        shutil.rmtree(rundir)
    reconverge._link_case(case, rundir)
    spec = dict(rundir=rundir, deck=os.path.join(rundir, case["deck"]), state=os.path.abspath(state), case=case_name,
                balance=os.path.abspath(balance), calls=a.calls, warmup=a.warmup,
                routines=a.routines.split(",") if a.routines else [])
    sp = os.path.join(rundir, "spec.json")
    with open(sp, "w") as f:
        json.dump(spec, f, indent=1)
    env = dict(os.environ)
    env["HOME"] = rundir
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS"):
        env[k] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("PYTHONPATH", None)
    with open(os.path.join(rundir, "run.log"), "w") as lf:
        p = subprocess.run([python, "-I", os.path.abspath(__file__), "child", sp], cwd=rundir, env=env,
                           stdout=lf, stderr=subprocess.STDOUT)
    return p.returncode


def _load(out):
    data = {}
    for name in sorted(os.listdir(out)):
        f = os.path.join(out, name, "baltime.json")
        if os.path.exists(f):
            with open(f) as fh:
                data[name] = json.load(fh)
    return data


def build_md(out, before=None):
    data = _load(out)
    old = _load(before) if before else {}
    lines = ["# UeBalance vs Fortran: wall time per call (tools/yolo/baltime.py)", "",
             "Median (minimum) per call in ms over interleaved calls, one thread; ratio = Python / Fortran of the "
             "medians. engbal_corrected has no Fortran routine: its Fortran column is bbb.engbal.", ""]
    if before:
        lines.append("Before: %s; after: %s." % (before, out))
        lines.append("")
    hdr = "| case (grid) | routine | Fortran ms | Python ms | ratio |"
    sep = "|---|---|---|---|---|"
    if before:
        hdr += " Python ms before | ratio before |"
        sep += "---|---|"
    lines += [hdr, sep]
    for case, b in data.items():
        if b.get("error"):
            lines.append("| %s | ERROR: %s |" % (case, b["error"]))
            continue
        m = b["meta"]
        for name, r in b["result"].items():
            if "error" in r:
                lines.append("| %s | %s | %s |" % (case, name, r["error"]))
                continue
            fort = ("%.3f (%.3f)" % (r["fortran_median_ms"], r["fortran_min_ms"])) if "ratio" in r else "-"
            row = "| %s (%dx%d) | %s | %s | %.3f (%.3f) | %s |" % (
                case, m["nx"], m["ny"], name, fort, r["python_median_ms"], r["python_min_ms"],
                ("%.2f" % r["ratio"]) if "ratio" in r else "-")
            if before:
                o = old.get(case, {}).get("result", {}).get(name)
                row += (" %.3f | %.2f |" % (o["python_median_ms"], o["ratio"])) if o and "ratio" in o else " - | - |"
            lines.append(row)
    lines.append("")
    for case, b in data.items():
        lines.append("- %s: balance.py %s; uptime at start: %s; at end: %s" % (
            case, b.get("balance_file"), b.get("uptime_start"), b.get("uptime_end")))
    text = "\n".join(lines) + "\n"
    with open(os.path.join(out, "baltime.md"), "w") as f:
        f.write(text)
    return text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("child")
    c.add_argument("spec")
    p = sub.add_parser("run")
    p.add_argument("--python", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--cases", default=",".join(CASES))
    p.add_argument("--calls", type=int, default=15)
    p.add_argument("--warmup", type=int, default=3)
    p.add_argument("--balance", default=BALANCE)
    p.add_argument("--routines", default="", help="comma list (default all): " + ", ".join(r[0] for r in ROUTINES))
    p.add_argument("--before", default=None, help="a previous run's DIR, for the before/after table")
    p = sub.add_parser("md")
    p.add_argument("--out", required=True)
    p.add_argument("--before", default=None)
    a = ap.parse_args()
    if a.cmd == "child":
        _child(a.spec)
        return 0
    out = os.path.abspath(a.out)
    if a.cmd == "md":
        print(build_md(out, a.before))
        return 0
    os.makedirs(out, exist_ok=True)
    for n in a.cases.split(","):
        t0 = time.time()
        rc = run_case(os.path.abspath(a.python), n, out, a.balance, a)
        print("done %s exit %d %.0f s" % (n, rc, time.time() - t0), flush=True)
    print(build_md(out, a.before))
    return 0


if __name__ == "__main__":
    sys.exit(main())
