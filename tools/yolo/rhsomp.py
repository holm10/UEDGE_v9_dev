#!/usr/bin/env python3
"""Parallel RHS against serial RHS in one OpenMP build (T474, epic T455; after the guarded
tests/deterministic_omp/rhs/rhs_probe.py of AIUE-58).

No other YOLO tool runs the parallel RHS (reconverge.py sets OMPParallelJac only unless --pandf1, jaccheck.py pins
OMPParallelPandf1 = 0). This one does, per case (tools/yolo/cases.py), per thread count, K fresh processes each
(one case per process, uedge-gotchas.md):

  deck, restore of the start state, OMPParallelJac = OMPParallelPandf1 = 1 and Nthreads (with --flags-first: set
  before the deck, so allocate() runs InitParallel with them), ftol = 1e20 and one exmain (one Jacobian, so
  ijactot > 0 and the workers hold the state OMPJacBuilder copied). Then each step compares P (bbb.ffun, which goes
  through PandfRHS_interface to OMPPandf1Rhs: the parallel RHS) with S (bbb.pandf(-1,-1): the serial RHS) at the
  same yl, in the same process:
    same          P(yl0) twice, then S(yl0); also S twice (serial repeatability)
    pert:<eps>    yl1 = yl0*(1 + eps*r), r uniform in [-1, 1]: P(yl1), S(yl1), P(yl1) again
    afrac:<f>     bbb.afrac *= f on the master only (no Jacobian follows): P, S; then restored, P, S
    atau:<f>      the same for bbb.atau
    afracstale:<f>, ataustale:<f>  the same, with bbb.OMPWorkersStale = 1 after each change (the documented remedy
                  for a threadprivate input changed from Python: the next parallel RHS refreshes the workers; T478)
    ueinit        bbb.ueinit() (what every exmain runs first; reallocates the api Imslwrk tables), then P, S
    reexmain      a second exmain, icntnunk = 0, ftol = 1e20 (a new Jacobian after ueinit), then P, S at its yl
    cont          two exmain as rundt takes them: dtreal = 1e-9, icntnunk = 0, itermx = 2 (forced iterations), then
                  bbb.afrac *= 1.05 on the master and icntnunk = 1 (no new Jacobian), itermx = 2; then P, S at the
                  final yl (the parallel RHS on the worker state of the earlier Jacobian: T53 R2/Q6)
Each comparison records the differing rows, their largest relative difference |P-S|/max(|P|,|S|) and largest
scaled difference |P-S|*sfscal per variable type (ni, up, te, ti, ng, tg, phi), and the worst rows with equation,
cell and region. A child that dies (signal, xerrab) is recorded with its exit code: a crash is a result.

Commands:
  run     children for --cases x --threads x --repeats with the OpenMP build's python; then report
  report  rebuild report.md / summary.json of --out from the children's results
  child   internal

Example:
  python3 tools/yolo/rhsomp.py run --omp .venv-omp/bin/python --threads 1,2,4 --repeats 2 \
      --out ../uedge-wt/data/T455/T474/rhsomp-base
Exit: 0 every comparison within --tol (default 1e-12 relative) and no crash; 1 otherwise; 2 tool error.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

DEFAULT_STEPS = ["same", "pert:1e-6", "afrac:1.1", "ueinit", "reexmain", "cont"]
VTYPES = ["ni", "up", "te", "ti", "ng", "tg", "phi"]


# ---------------------------------------------------------------------------------------------------------------
# child
# ---------------------------------------------------------------------------------------------------------------

def _child(spec_path):
    import numpy as np
    with open(spec_path) as f:
        spec = json.load(f)
    os.chdir(spec["rundir"])
    res = dict(case=spec["case"], threads=spec["threads"], repeat=spec["repeat"], error=None, steps=[])
    t0 = time.time()
    try:
        import reconverge
        import jaccheck
        reconverge._stub_matplotlib()
        from uedge import bbb, com, ppp
        from uedge.hdf5 import hdf5_restore
        import uedge
        res["uedge_file"] = uedge.__file__
        pk = {"bbb": bbb, "com": com, "ppp": ppp}

        def flags():
            ppp.ParallelWarning = 0
            ppp.OMPParallelJac = 1
            ppp.OMPParallelPandf1 = 1
            ppp.Nthreads = spec["threads"]
            ppp.CheckPandf1 = 0

        if spec.get("flags_first"):
            flags()
        ns = {"__name__": "__deck__", "__file__": spec["deck"]}
        with open(spec["deck"]) as f:
            exec(compile(f.read(), spec["deck"], "exec"), ns)
        if spec.get("state"):
            bbb.restart = 1
            hdf5_restore(spec["state"])
        for key, val in spec.get("settings", {}).items():
            p, var = key.split(".")
            setattr(pk[p], var, val)
        flags()
        bbb.dtreal = 1e20
        bbb.ftol = 1e20
        bbb.icntnunk = 0
        t1 = time.time()
        bbb.exmain()
        res["exmain_s"] = time.time() - t1
        neq = int(bbb.neq)
        res["neq"] = neq
        res["ijactot"] = int(bbb.ijactot)
        res["omp"] = dict(ParallelPandf1=int(bbb.ParallelPandf1), ParallelJac=int(bbb.ParallelJac),
                          Nthreads=int(ppp.Nthreads), OMP_NUM_THREADS=os.environ.get("OMP_NUM_THREADS"))
        def get(f):
            try:
                return f()
            except Exception as e:  # e.g. an unallocated (zero-extent) chunk array
                return "unavailable: " + str(e)
        res["layout"] = dict(nx=int(com.nx), ny=int(com.ny), nxpt=int(com.nxpt),
                             iysptrx1=np.atleast_1d(com.iysptrx1).tolist(),
                             Nchunks=int(ppp.Nchunks), Nxchunks=int(ppp.Nxchunks), Nychunks=int(ppp.Nychunks),
                             Nxptchunksmax=int(ppp.Nxptchunksmax),
                             Nxptchunks=get(lambda: np.atleast_1d(ppp.Nxptchunks).tolist()),
                             rangexptchunk=get(lambda: np.array(ppp.rangexptchunk).tolist()))
        if res["omp"]["ParallelPandf1"] != 1 or res["ijactot"] < 1:
            raise Exception("the parallel RHS is not active (ParallelPandf1 {}, ijactot {}): not an OpenMP build?"
                            .format(res["omp"]["ParallelPandf1"], res["ijactot"]))
        eq, etype, region = jaccheck._labels(np, bbb, com, neq)
        igyl = np.array(bbb.igyl[:neq]).astype(int)
        rng = np.random.default_rng(spec.get("seed", 474))
        times = dict(P=[], S=[])

        def par(yl):
            out = np.zeros(neq + 2)
            t = time.time()
            bbb.ffun(neq, 0.0, yl.copy(), out)
            times["P"].append(time.time() - t)
            return out[:neq].copy()

        def ser(yl):
            out = np.zeros(neq + 2)
            t = time.time()
            bbb.pandf(-1, -1, neq, 0.0, yl.copy(), out)
            times["S"].append(time.time() - t)
            return out[:neq].copy()

        def compare(name, p, s):
            sf = np.asarray(bbb.sfscal[:neq], dtype=float)
            both_zero = (p == 0) & (s == 0)
            diff = (p != s) & ~both_zero
            idx = np.nonzero(diff)[0]
            ad = np.abs(p - s)
            rel = ad / np.maximum(np.maximum(np.abs(p), np.abs(s)), 1e-300)
            rel[~diff] = 0.0
            scaled = ad * np.abs(sf)
            scaled[~diff] = 0.0
            by = {}
            for vt in VTYPES:
                m = (etype == vt)
                if not m.any():
                    continue
                n = int(np.count_nonzero(diff & m))
                by[vt] = dict(n=int(m.sum()), ndiff=n, max_rel=float(rel[m].max()), max_scaled=float(scaled[m].max()))
            worst = []
            for i in idx[np.argsort(-rel[idx])][:8]:
                worst.append(dict(iv=int(i) + 1, eq=str(eq[i]), ix=int(igyl[i, 0]), iy=int(igyl[i, 1]),
                                  region=str(region[i]), par=float(p[i]), ser=float(s[i]), rel=float(rel[i]),
                                  scaled=float(scaled[i])))
            fin = bool(np.all(np.isfinite(p)) and np.all(np.isfinite(s)))
            ent = dict(name=name, ndiff=int(idx.size), max_rel=float(rel.max()) if idx.size else 0.0,
                       max_scaled=float(scaled.max()) if idx.size else 0.0, finite=fin, by_type=by, worst=worst,
                       ncells=len({(int(igyl[i, 0]), int(igyl[i, 1])) for i in idx}))
            res["steps"].append(ent)
            print("STEP {:24s} ndiff {:6d} max_rel {:.3e} max_scaled {:.3e}".format(name, ent["ndiff"], ent["max_rel"],
                                                                                 ent["max_scaled"]), flush=True)
            return ent

        yl0 = np.array(bbb.yl[:neq + 2])
        for step in spec["steps"]:
            kind, _, arg = step.partition(":")
            if kind == "same":
                pa, pb = par(yl0), par(yl0)
                s0, s1 = ser(yl0), ser(yl0)
                compare("same/P1", pa, s0)
                compare("same/P2", pb, s0)
                compare("same/S2-vs-S1", s1, s0)
            elif kind == "pert":
                eps = float(arg)
                r = rng.uniform(-1.0, 1.0, neq)
                yl1 = yl0.copy()
                yl1[:neq] = yl0[:neq] * (1.0 + eps * r)
                pa = par(yl1)
                s1 = ser(yl1)
                pc = par(yl1)
                compare("pert{}/P1".format(arg), pa, s1)
                compare("pert{}/P2-after-S".format(arg), pc, s1)
            elif kind in ("afrac", "atau", "afracstale", "ataustale"):
                fac = float(arg)
                stale = kind.endswith("stale")
                arr = getattr(bbb, kind.replace("stale", ""))
                saved = np.array(arr)
                arr[...] = saved * fac
                if stale:
                    # the documented remedy for a threadprivate input changed from Python (openmp-jacobian.md, T53)
                    bbb.OMPWorkersStale = 1
                pa = par(yl0)
                s = ser(yl0)
                compare("{}{}/P1".format(kind, arg), pa, s)
                arr[...] = saved
                if stale:
                    bbb.OMPWorkersStale = 1
                pa = par(yl0)
                s = ser(yl0)
                compare("{}{}/restored".format(kind, arg), pa, s)
            elif kind == "ueinit":
                bbb.ueinit()
                pa = par(yl0)
                s0 = ser(yl0)
                compare("ueinit/P1", pa, s0)
            elif kind == "reexmain":
                bbb.icntnunk = 0
                bbb.ftol = 1e20
                bbb.dtreal = 1e20
                bbb.exmain()
                yl0 = np.array(bbb.yl[:neq + 2])
                pa = par(yl0)
                s0 = ser(yl0)
                compare("reexmain/P1", pa, s0)
            elif kind == "cont":
                saved = np.array(bbb.afrac)
                bbb.dtreal = 1e-9
                bbb.ftol = 1e-30
                bbb.stptol = 1e-30
                bbb.itermx = 2
                bbb.icntnunk = 0
                bbb.exmain()
                its = [int(bbb.ijactot)]
                bbb.afrac[...] = saved * 1.05
                bbb.icntnunk = 1
                bbb.exmain()
                its.append(int(bbb.ijactot))
                res["cont_ijactot"] = its
                yl0 = np.array(bbb.yl[:neq + 2])
                pa = par(yl0)
                s0 = ser(yl0)
                compare("cont/P1", pa, s0)
                bbb.afrac[...] = saved
                bbb.icntnunk = 0
            else:
                raise Exception("unknown step " + step)
        res["time_P_s"] = float(np.median(times["P"])) if times["P"] else None
        res["time_S_s"] = float(np.median(times["S"])) if times["S"] else None
    except BaseException as e:  # a Fortran xerrab arrives as an exception; keep the record
        import traceback
        res["error"] = "".join(traceback.format_exception_only(type(e), e)).strip()
        res["traceback"] = traceback.format_exc()
    res["wall_s"] = time.time() - t0
    with open(os.path.join(spec["rundir"], "result.json"), "w") as f:
        json.dump(res, f, indent=1, sort_keys=True, default=float)
    sys.stdout.flush()


# ---------------------------------------------------------------------------------------------------------------
# parent
# ---------------------------------------------------------------------------------------------------------------

def _state(opts, case):
    if opts.state_map and case in opts.state_map:
        return opts.state_map[case]
    p = os.path.join(opts.states, case, "prepare", "start_state.h5")
    return p if os.path.exists(p) else None


def run_child(opts, case, threads, rep):
    import cases
    c = cases.get(case)
    rundir = os.path.join(opts.out, case, "t{}-r{}".format(threads, rep))
    if os.path.exists(rundir):
        shutil.rmtree(rundir)
    os.makedirs(rundir)
    for f in os.listdir(c["dir"]):
        src = os.path.join(c["dir"], f)
        if os.path.isfile(src):
            os.symlink(src, os.path.join(rundir, f))
    state = _state(opts, case)
    if state is None:
        state = c["state_path"]
    spec = dict(rundir=rundir, deck=os.path.join(rundir, c["deck"]), state=state, case=case, threads=threads,
                repeat=rep, steps=opts.steps, settings=opts.settings, flags_first=opts.flags_first, seed=474 + rep)
    spec_path = os.path.join(rundir, "spec.json")
    with open(spec_path, "w") as f:
        json.dump(spec, f, indent=1)
    env = dict(os.environ)
    env["HOME"] = rundir
    env["OMP_NUM_THREADS"] = str(threads)
    env["OMP_STACKSIZE"] = "512M"
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("PYTHONPATH", None)
    t0 = time.time()
    with open(os.path.join(rundir, "run.log"), "w") as lf:
        try:
            p = subprocess.run([opts.omp, "-I", os.path.abspath(__file__), "child", spec_path], cwd=rundir, env=env,
                               stdout=lf, stderr=subprocess.STDOUT, timeout=opts.timeout)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    with open(os.path.join(rundir, "exit.json"), "w") as f:
        json.dump(dict(exit=rc, wall_s=time.time() - t0), f)
    print("{:20s} t{} r{} exit {} {:.0f} s".format(case, threads, rep, rc, time.time() - t0), flush=True)


def _load(rundir):
    r = {}
    p = os.path.join(rundir, "result.json")
    if os.path.exists(p):
        with open(p) as f:
            r = json.load(f)
    e = os.path.join(rundir, "exit.json")
    if os.path.exists(e):
        with open(e) as f:
            r.update(json.load(f))
    if "exit" not in r:
        r["exit"] = None
    if not os.path.exists(p):
        r["error"] = "no result.json (exit {}): crash; see run.log".format(r.get("exit"))
        r["steps"] = []
    return r


def report(out, tol):
    cases = sorted(d for d in os.listdir(out) if os.path.isdir(os.path.join(out, d)))
    S = dict(out=out, tol=tol, cases={})
    L = ["# Parallel RHS vs serial RHS (rhsomp.py, {})".format(time.strftime("%Y-%m-%d %H:%M %Z")), "",
         "P = bbb.ffun with OMPParallelPandf1 = 1 (OMPPandf1Rhs), S = bbb.pandf(-1,-1), same process, same yl. "
         "max rel = max |P-S|/max(|P|,|S|) over the differing rows; scaled = |P-S|*sfscal. Tolerance {:g}.".format(tol),
         "", "## Summary per case and thread count (worst over repeats and steps)", "",
         "| case | threads | runs | crashes/errors | worst step | rows differing | max rel | max scaled | worst row |",
         "|---|---|---|---|---|---|---|---|---|"]
    detail = []
    ok_all = True
    for case in cases:
        runs = sorted(d for d in os.listdir(os.path.join(out, case)) if d.startswith("t"))
        by_t = {}
        for rd in runs:
            t = int(rd[1:].split("-")[0])
            by_t.setdefault(t, []).append((rd, _load(os.path.join(out, case, rd))))
        cs = S["cases"].setdefault(case, {})
        for t in sorted(by_t):
            rs = by_t[t]
            bad = [(rd, r) for rd, r in rs if r.get("error") or r.get("exit") not in (0,)]
            worst = None
            for rd, r in rs:
                for st in r.get("steps", []):
                    if st["name"].startswith("same/S2"):
                        continue
                    if worst is None or st["max_rel"] > worst[1]["max_rel"]:
                        worst = (rd, st)
            wrow = "-"
            if worst and worst[1]["worst"]:
                w = worst[1]["worst"][0]
                wrow = "{} ({},{}) {}".format(w["eq"], w["ix"], w["iy"], w["region"])
            fails = bool(bad) or (worst is not None and worst[1]["max_rel"] > tol)
            ok_all = ok_all and not fails
            cs[str(t)] = dict(runs=len(rs), crashes=[dict(run=rd, exit=r.get("exit"), error=r.get("error"))
                                                   for rd, r in bad],
                              worst_step=worst[1]["name"] if worst else None,
                              max_rel=worst[1]["max_rel"] if worst else None,
                              max_scaled=worst[1]["max_scaled"] if worst else None,
                              ndiff=worst[1]["ndiff"] if worst else None, worst_row=wrow, ok=not fails)
            L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                case, t, len(rs), len(bad) if not bad else "{}: {}".format(
                    len(bad), "; ".join("{} exit {} {}".format(rd, r.get("exit"), (r.get("error") or "")[:80])
                                        for rd, r in bad)),
                worst[1]["name"] if worst else "-", worst[1]["ndiff"] if worst else "-",
                "{:.2e}".format(worst[1]["max_rel"]) if worst else "-",
                "{:.2e}".format(worst[1]["max_scaled"]) if worst else "-", wrow))
            for rd, r in rs:
                detail.append("### {} {}: exit {}, ijactot {}, neq {}, Nxptchunks {}, Nchunks {}, P {} s, S {} s{}".format(
                    case, rd, r.get("exit"), r.get("ijactot"), r.get("neq"),
                    (r.get("layout") or {}).get("Nxptchunks"), (r.get("layout") or {}).get("Nchunks"),
                    _f(r.get("time_P_s")), _f(r.get("time_S_s")),
                    ", error: " + r["error"] if r.get("error") else ""))
                if r.get("steps"):
                    detail += ["", "| step | rows differing | cells | max rel | max scaled | by type (ndiff/max rel) |",
                               "|---|---|---|---|---|---|"]
                    for st in r["steps"]:
                        bt = ", ".join("{} {}/{:.1e}".format(k, v["ndiff"], v["max_rel"])
                                       for k, v in st["by_type"].items() if v["ndiff"])
                        detail.append("| {} | {} | {} | {:.2e} | {:.2e} | {} |".format(
                            st["name"], st["ndiff"], st["ncells"], st["max_rel"], st["max_scaled"], bt or "-"))
                    ws = [st for st in r["steps"] if st["worst"]]
                    if ws:
                        st = max(ws, key=lambda s: s["max_rel"])
                        detail += ["", "Worst rows of {}: ".format(st["name"]) + "; ".join(
                            "{} ({},{}) {} rel {:.1e}".format(w["eq"], w["ix"], w["iy"], w["region"], w["rel"])
                            for w in st["worst"][:6])]
                detail.append("")
    S["ok"] = ok_all
    L += ["", "Verdict: **{}**".format("PASS" if ok_all else "FAIL"), "", "## Runs", ""] + detail
    with open(os.path.join(out, "summary.json"), "w") as f:
        json.dump(S, f, indent=1, sort_keys=True, default=str)
    with open(os.path.join(out, "report.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    return ok_all, "\n".join(L[:L.index("## Runs")])


def _f(x):
    return "-" if x is None else "{:.3f}".format(x)


def _value(s):
    for conv in (int, float):
        try:
            return conv(s)
        except ValueError:
            pass
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("child")
    c.add_argument("spec")
    p = sub.add_parser("run")
    p.add_argument("--omp", required=True, help="python of the OpenMP build")
    p.add_argument("--out", required=True)
    p.add_argument("--cases", default=None, help="comma list (default cases.BASELINE_CASES)")
    p.add_argument("--threads", default="1,2,4")
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--steps", default=",".join(DEFAULT_STEPS))
    p.add_argument("--states", default=None,
                   help="directory with <case>/prepare/start_state.h5 (default DATA_ROOT/baseline-v0.0-base); "
                        "a case without one uses its registry state")
    p.add_argument("--state", action="append", default=[], help="CASE=PATH: the start state of one case")
    p.add_argument("--set", action="append", default=[], help="pkg.var=value after the restore (e.g. bbb.ineudif=1)")
    p.add_argument("--flags-first", action="store_true", help="set the ppp switches before the deck (allocate)")
    p.add_argument("--jobs", type=int, default=2, help="children at once (each uses its thread count)")
    p.add_argument("--timeout", type=float, default=1800)
    p.add_argument("--tol", type=float, default=1e-12)
    p = sub.add_parser("report")
    p.add_argument("--out", required=True)
    p.add_argument("--tol", type=float, default=1e-12)
    a = ap.parse_args()
    if a.cmd == "child":
        _child(a.spec)
        return 0
    if a.cmd == "report":
        ok, md = report(os.path.abspath(a.out), a.tol)
        print(md)
        return 0 if ok else 1
    import cases as reg
    a.out = os.path.abspath(a.out)
    a.omp = os.path.abspath(a.omp)
    a.states = a.states or os.path.join(reg.DATA_ROOT, "baseline-v0.0-base")
    a.state_map = dict(s.split("=", 1) for s in a.state)
    a.settings = {k: _value(v) for k, v in (s.split("=", 1) for s in a.set)}
    a.steps = [s for s in a.steps.split(",") if s]
    names = a.cases.split(",") if a.cases else reg.BASELINE_CASES
    threads = [int(t) for t in a.threads.split(",")]
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "options.json"), "w") as f:
        json.dump(vars(a), f, indent=1, default=str)
    jobs = [(n, t, r) for n in names for t in threads for r in range(a.repeats)]
    # the big case first
    jobs.sort(key=lambda j: j[0] != "standin_dnull_imp2")
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for f in [ex.submit(run_child, a, n, t, r) for n, t, r in jobs]:
            f.result()
    ok, md = report(a.out, a.tol)
    print(md)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
