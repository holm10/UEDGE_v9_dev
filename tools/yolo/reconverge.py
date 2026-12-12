#!/usr/bin/env python3
"""Convergence comparison of two UEDGE builds (T463, epic T455 F5, after T424's goal).

A case (tools/yolo/cases.py) is reconverged from one start state in build A and in build B, each run in its own
subprocess with that build's venv python (several cases in one process are a trap, uedge-gotchas.md). The two results
are then compared.

Route of a run (the same in A and in B):
  1. newton: one steady exmain (dtreal = 1e20) with forced Newton iterations: ftol AND stptol tiny (ftol alone stops on
     stptol), itermx = --newton-iters. Converged when the final max|sfscal*yldot| <= --ftol-conv.
  2. rundt: if 1 fails, a fresh child restores the start state again and runs UeRun().converge (src/uedge/rundt.py)
     with a t_stop ladder (--ladder); after each rung a steady Newton solve (ftol = --ftol-conv); the next rung goes on
     from the end of the previous one. Never a hand-written exmain time loop.
  3. failed: no rung converged.
Recorded per run: route, Newton iterations (nksol's own "iter=" lines in the run's log), wall time, final fnrm (L2 and
max of sfscal*yldot), and diagnostics: profiles (ne, te, ti, up, phi, ng) at the outer midplane and at every plate,
volume and plate integrals (particle content, plate particle and gas fluxes, plate power, hydrogenic radiation).

Commands (run with any python >= 3.8 that has numpy; the builds' pythons need uedge, numpy, h5py):
  prepare   converge a case's registry state (or its profiles) in build A; writes the start state for compare
  compare   reconverge from a start state in A and in B; JSON + Markdown comparison
  self      compare with B = A (must give zero differences and the Newton route)
            (--threads / --threads-b > 1 switch on OMPParallelJac; with --pandf1 also OMPParallelPandf1, the
            parallel RHS: tools/yolo/rhsomp.py checks that one against the serial RHS at a fixed state)
  baseline  prepare + self for a list of cases (the tag baseline), one summary for all
  report    rebuild baseline.md/json of an output directory from its runs (re-parses the logs)
  ramp      T424 ramp benchmark: from a converged start state, apply the case's ramp step (raise power or density)
            and reconverge in A and in B; the route, iterations and wall time measure how hard the new solution is.
  child     internal: one run inside a build's python

Outputs go under --out (outside the repository). Example:
  python tools/yolo/reconverge.py baseline --python ../uedge-wt/yolo/.venv/bin/python \
      --out ../uedge-wt/data/T455/baseline-v0.0-base
  python tools/yolo/reconverge.py compare --case d3dHsm --a <venvA>/bin/python --b <venvB>/bin/python \
      --state <A's prepared state.h5> --out <dir> --label-a v0.0-base --label-b v1.0-bugfix
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

DEFAULTS = dict(
    newton_iters=10,
    ftol_conv=1e-8,
    ladder=[1e-4, 1e-2, 1.0, 100.0],
    dtreal=1e-9,
    rundt_itermx=7,
    timeout=3600,
    threads=1,
)

PROFILES = ["ne", "te", "ti", "up", "phi", "ng"]


# ---------------------------------------------------------------------------------------------------------------
# child: runs inside a build's python
# ---------------------------------------------------------------------------------------------------------------

def _child(spec_path):
    import numpy as np
    with open(spec_path) as f:
        spec = json.load(f)
    rundir = spec["rundir"]
    os.chdir(rundir)
    res = dict(label=spec["label"], route=spec["route"], case=spec["case"], start_state=spec["start_state"],
               converged=False, error=None)
    t0 = time.time()
    try:
        _stub_matplotlib()
        from uedge import bbb, com, grd, ppp  # noqa: F401
        from uedge.hdf5 import hdf5_restore, hdf5_save
        res["uedge_ver"] = bbb.uedge_ver[0].decode().strip() if hasattr(bbb.uedge_ver, "__len__") else str(bbb.uedge_ver)
        try:
            import uedge
            res["uedge_file"] = uedge.__file__
        except Exception:
            pass
        if spec["threads"] > 1:
            ppp.OMPParallelJac = 1
            ppp.Nthreads = spec["threads"]
            if spec.get("pandf1"):
                # --pandf1: the parallel RHS too (OMPPandf1Rhs), wherever OpenMP is on (T474)
                ppp.OMPParallelPandf1 = 1
        ns = {"__name__": "__deck__", "__file__": spec["deck"]}
        with open(spec["deck"]) as f:
            code = compile(f.read(), spec["deck"], "exec")
        exec(code, ns)
        if spec["start_state"]:
            bbb.restart = 1
            hdf5_restore(spec["start_state"])
        for stmt in spec.get("ramp", []):
            exec(stmt, ns)
        res["ramp"] = spec.get("ramp", [])
        # --set-b (T478): pkg.var=json value, build B only, after the restore and the ramp
        for kv in spec.get("set", []):
            key, val = kv.split("=", 1)
            pkg, var = key.split(".")
            import uedge
            setattr(getattr(uedge, pkg), var, json.loads(val))
        res["set"] = spec.get("set", [])
        res["t_setup_s"] = time.time() - t0

        def fnrm():
            bbb.pandf(-1, -1, bbb.neq, 1.0, bbb.yl, bbb.yldot)  # as rundt.py's calc_fnrm
            v = np.asarray(bbb.yldot[:bbb.neq]) * np.asarray(bbb.sfscal[:bbb.neq])
            if not np.all(np.isfinite(v)):
                return float("nan"), float("nan")
            return float(np.sqrt(np.sum(v ** 2))), float(np.max(np.abs(v)))

        def steady_newton(ftol, itermx, stptol=1e-30):
            bbb.dtreal = 1e20
            bbb.isbcwdt = 0
            bbb.ftol = ftol
            bbb.stptol = stptol
            bbb.itermx = itermx
            bbb.icntnunk = 0
            bbb.exmain()
            return int(bbb.iterm)

        t1 = time.time()
        if spec["route"] == "newton":
            iterm = steady_newton(1e-19, spec["newton_iters"])
            res["iterm"] = iterm
            res["nni"] = int(np.asarray(bbb.nni).ravel()[0]) if np.asarray(bbb.nni).size else None
            l2, mx = fnrm()
            res.update(fnrm_l2=l2, fnrm_max=mx)
            res["converged"] = bool(np.isfinite(mx) and mx <= spec["ftol_conv"])
        elif spec["route"] == "rundt":
            from uedge.rundt import UeRun
            res["rungs"] = []
            isbcwdt_deck = int(bbb.isbcwdt)
            for k, t_stop in enumerate(spec["ladder"]):
                tr = time.time()
                dt0 = spec["dtreal"]
                tries = []
                while True:
                    bbb.isbcwdt = isbcwdt_deck
                    for stmt in spec.get("td", []):
                        exec(stmt, ns)
                    bbb.ftol = 1e-5
                    bbb.stptol = 0.0
                    r = UeRun()
                    err = None
                    try:
                        ok = r.converge(dtreal=dt0, t_stop=t_stop, itermx=spec["rundt_itermx"],
                                        savedir=rundir, savefname="rung{}".format(k), ftol_min=1e-12)
                    except RuntimeError as e:
                        # rundt.py at the base: when the initial step converges at iteration 0 (a state that is
                        # already steady), no Jacobian pair is saved and the next exmain (icntnunk = 1) stops with
                        # "need initial Jacobian-pair for icntnunk=1"; go on to the steady solve
                        ok, err = None, repr(e)
                    steps = len(r.classvars.get("ii2", []))
                    tries.append(dict(dtreal=dt0, returned=ok, steps=steps, dt_tot=float(bbb.dt_tot), error=err))
                    if err is not None:
                        break
                    # None: converge could not take its initial time step; retry it smaller (rundt.py prints
                    # "converge an initial time-step first")
                    if ok is None and steps == 0 and float(bbb.dt_tot) == 0.0 and dt0 > 1e-15:
                        dt0 /= 100.0
                        continue
                    break
                rung = dict(t_stop=t_stop, converge_returned=ok, dt_tot=float(bbb.dt_tot), tries=tries,
                            steps=steps, iterm_after_converge=int(bbb.iterm))
                # Go on from the end of converge: re-save it, then try the steady Newton solve
                hdf5_save(os.path.join(rundir, "rung{}_end.h5".format(k)))
                try:
                    iterm = steady_newton(spec["ftol_conv"], 30)
                except Exception as e:
                    iterm = None
                    rung["newton_error"] = repr(e)
                l2, mx = fnrm()
                rung.update(newton_iterm=iterm, fnrm_l2=l2, fnrm_max=mx, wall_s=time.time() - tr)
                res["rungs"].append(rung)
                if np.isfinite(mx) and mx <= spec["ftol_conv"]:
                    res["converged"] = True
                    res.update(fnrm_l2=l2, fnrm_max=mx, iterm=iterm)
                    break
                # steady solve failed: back to the end of converge for the next rung
                bbb.restart = 1
                hdf5_restore(os.path.join(rundir, "rung{}_end.h5".format(k)))
                bbb.dtreal = spec["dtreal"]
                res.update(fnrm_l2=l2, fnrm_max=mx, iterm=iterm)
        else:
            raise Exception("unknown route " + spec["route"])
        res["t_route_s"] = time.time() - t1
        res["omp"] = dict(OMPParallelJac=int(ppp.OMPParallelJac), Nthreads=int(ppp.Nthreads),
                          OMPParallelPandf1=int(ppp.OMPParallelPandf1), requested_threads=spec["threads"])
        if res["converged"]:
            # pandf at the final yl sets ni, up, te, ... from it; copy them to the saved arrays, which exmain
            # updates only after iterm = 1 (a forced Newton solve ends with iterm 2-4)
            fnrm()
            _sync_saved(bbb)
            hdf5_save(os.path.join(rundir, "final.h5"))
            diag = _diagnostics(np, bbb, com)
            np.savez(os.path.join(rundir, "diag.npz"), **diag["arrays"])
            res["integrals"] = diag["integrals"]
            res["grid"] = diag["grid"]
    except BaseException as e:  # a Fortran xerrab arrives as an exception; keep the record
        import traceback
        res["error"] = "".join(traceback.format_exception_only(type(e), e)).strip()
        res["traceback"] = traceback.format_exc()
    res["wall_s"] = time.time() - t0
    with open(os.path.join(rundir, "result.json"), "w") as f:
        json.dump(res, f, indent=1, sort_keys=True, default=float)
    sys.stdout.flush()


def _sync_saved(bbb):
    for live, saved in (("ni", "nis"), ("up", "ups"), ("te", "tes"), ("ti", "tis"), ("ng", "ngs"), ("tg", "tgs"),
                        ("phi", "phis")):
        getattr(bbb, saved)[...] = getattr(bbb, live)


def _stub_matplotlib():
    """src/uedge/rundt.py imports matplotlib.pyplot at module level (for ion()), and the decks import rundt; the
    build venvs need not have matplotlib (an optional extra). When it is missing, give the run a no-op stand-in:
    the convergence route plots nothing."""
    try:
        import matplotlib  # noqa: F401
        return
    except ImportError:
        pass
    import types

    class _Noop:
        def __getattr__(self, name):
            return _Noop()

        def __call__(self, *a, **k):
            return _Noop()

    mpl = types.ModuleType("matplotlib")
    plt = types.ModuleType("matplotlib.pyplot")
    plt.__getattr__ = lambda name: _Noop()
    mpl.__getattr__ = lambda name: _Noop()
    mpl.pyplot = plt
    sys.modules["matplotlib"] = mpl
    sys.modules["matplotlib.pyplot"] = plt
    for sub in ("gridspec", "collections", "patches", "colors", "cm", "lines", "ticker"):
        m = types.ModuleType("matplotlib." + sub)
        m.__getattr__ = lambda name: _Noop()
        sys.modules["matplotlib." + sub] = m
        setattr(mpl, sub, m)


def _diagnostics(np, bbb, com):
    nx, ny = int(com.nx), int(com.ny)
    ev = float(bbb.ev)
    ixmp = int(bbb.ixmp)
    nxpt = int(com.nxpt)
    ixlb = [int(i) for i in np.atleast_1d(com.ixlb)]
    ixrb = [int(i) for i in np.atleast_1d(com.ixrb)]
    vol = np.asarray(com.vol)
    inner = (slice(1, nx + 1), slice(1, ny + 1))
    fields = dict(ne=np.asarray(bbb.ne), te=np.asarray(bbb.te) / ev, ti=np.asarray(bbb.ti) / ev,
                  up=np.asarray(bbb.up)[:, :, 0], phi=np.asarray(bbb.phi), ng=np.asarray(bbb.ng)[:, :, 0])
    arrays = {}
    for k, v in fields.items():
        arrays["full_" + k] = v.copy()
        arrays["omp_" + k] = v[ixmp, :].copy()
        for jx in range(nxpt):
            arrays["plate_l{}_{}".format(jx, k)] = v[ixlb[jx], :].copy()
            arrays["plate_r{}_{}".format(jx, k)] = v[ixrb[jx] + 1, :].copy()
    for k in ("ni", "ng"):
        arrays["full_" + k + "_all"] = np.asarray(getattr(bbb, k)).copy()
    integ = {}
    ni = np.asarray(bbb.ni)
    ng = np.asarray(bbb.ng)
    for i in range(ni.shape[2]):
        integ["N_ion[{}]".format(i)] = float(np.sum(ni[inner + (i,)] * vol[inner]))
    for i in range(ng.shape[2]):
        integ["N_gas[{}]".format(i)] = float(np.sum(ng[inner + (i,)] * vol[inner]))
    fnix = np.asarray(bbb.fnix)
    fngx = np.asarray(bbb.fngx)
    pwr = np.asarray(bbb.feex) + np.asarray(bbb.feix)
    ys = slice(1, ny + 1)
    for jx in range(nxpt):
        for side, ix in (("l", ixlb[jx]), ("r", ixrb[jx])):
            tag = "{}{}".format(side, jx)
            for i in range(fnix.shape[2]):
                integ["plate_{}_fnix[{}]".format(tag, i)] = float(np.sum(fnix[ix, ys, i]))
            for i in range(fngx.shape[2]):
                integ["plate_{}_fngx[{}]".format(tag, i)] = float(np.sum(fngx[ix, ys, i]))
            integ["plate_{}_feex+feix".format(tag)] = float(np.sum(pwr[ix, ys]))
    try:
        integ["P_rad_hyd(erliz+erlrc)"] = float(np.sum((np.asarray(bbb.erliz) + np.asarray(bbb.erlrc))[inner]))
    except Exception:
        pass
    try:
        prad = np.asarray(bbb.prad)
        if prad.size and prad.ndim == 2:
            integ["P_rad_imp(prad*vol)"] = float(np.sum(prad[inner] * vol[inner]))
    except Exception:
        pass
    grid = dict(nx=nx, ny=ny, ixmp=ixmp, nxpt=nxpt, ixlb=ixlb, ixrb=ixrb, neq=int(bbb.neq))
    return dict(arrays=arrays, integrals=integ, grid=grid)


# ---------------------------------------------------------------------------------------------------------------
# parent side
# ---------------------------------------------------------------------------------------------------------------

# not anchored: rundt.py's prints (end='') and the Fortran output share lines in the log
ITER_RE = re.compile(r"iter=\s*(\d+)\s+fnrm=\s*(\S+)\s+nfe=\s*(\d+)")


def _link_case(case, rundir):
    os.makedirs(rundir, exist_ok=True)
    for f in os.listdir(case["dir"]):
        src = os.path.join(case["dir"], f)
        dst = os.path.join(rundir, f)
        if os.path.isfile(src) and not os.path.lexists(dst):
            os.symlink(src, dst)


def run_one(python, case, start_state, route, rundir, opts, label, ramp=None):
    """Run one child; returns its result dict (plus the parsed Newton iterations from its log)."""
    if os.path.exists(rundir):
        shutil.rmtree(rundir)
    _link_case(case, rundir)
    spec = dict(rundir=rundir, deck=os.path.join(rundir, case["deck"]), start_state=start_state, route=route,
                case=case["name"], label=label, newton_iters=opts.newton_iters, ftol_conv=opts.ftol_conv,
                ladder=opts.ladder, dtreal=opts.dtreal, rundt_itermx=opts.rundt_itermx, threads=opts.threads,
                pandf1=bool(getattr(opts, "pandf1", False)), ramp=ramp or [], td=case.get("td", []),
                set=list(getattr(opts, "set", None) or []))
    spec_path = os.path.join(rundir, "spec.json")
    with open(spec_path, "w") as f:
        json.dump(spec, f, indent=1)
    env = dict(os.environ)
    env["HOME"] = rundir           # no ~/.uedgerc.py; cwd is the run directory, so no ./.uedgerc.py either
    env["OMP_NUM_THREADS"] = str(opts.threads)
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("PYTHONPATH", None)
    log = os.path.join(rundir, "run.log")
    t0 = time.time()
    with open(log, "w") as lf:
        try:
            p = subprocess.run([python, "-I", os.path.abspath(__file__), "child", spec_path], cwd=rundir, env=env,
                               stdout=lf, stderr=subprocess.STDOUT, timeout=opts.timeout)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    wall = time.time() - t0
    rpath = os.path.join(rundir, "result.json")
    if os.path.exists(rpath):
        with open(rpath) as f:
            res = json.load(f)
    else:
        res = dict(label=label, route=route, case=case["name"], converged=False,
                   error="child produced no result (exit {}); see {}".format(rc, log))
    res["exit"] = rc
    res["process_wall_s"] = wall
    res["python"] = python
    res["rundir"] = rundir
    with open(log, errors="replace") as f:
        text = f.read()
    its = [(int(a), float(b.replace("D", "E")), int(c)) for a, b, c in ITER_RE.findall(text)]
    res["newton_iter_lines"] = len(its)
    # nksol prints iter=0 (start) and each iteration; count the iterations proper
    res["newton_iterations"] = sum(1 for i in its if i[0] > 0)
    if its:
        res["fnrm_start_nksol"] = its[0][1]
        firsts = [i for i in its if i[1] <= opts.ftol_conv]
        res["newton_iters_to_ftol_l2"] = firsts[0][0] if firsts and route == "newton" else None
    return res


def reconverge(python, case, start_state, outdir, opts, label, ramp=None):
    """newton, else rundt ladder. Returns the summary dict of the run that ended it."""
    route = getattr(opts, "route", "auto")
    attempts = []
    r1 = {}
    if route in ("auto", "newton"):
        r1 = run_one(python, case, start_state, "newton", os.path.join(outdir, "newton"), opts, label, ramp)
        attempts.append(r1)
    if route == "rundt" or (route == "auto" and not r1.get("converged")):
        r2 = run_one(python, case, start_state, "rundt", os.path.join(outdir, "rundt"), opts, label, ramp)
        attempts.append(r2)
    final = attempts[-1]
    out = dict(label=label, python=python, case=case["name"], start_state=start_state,
               route=final["route"] if final.get("converged") else "failed",
               converged=bool(final.get("converged")),
               newton_iterations=sum(a.get("newton_iterations", 0) for a in attempts),
               newton_iters_to_tol=r1.get("newton_iters_to_ftol_l2"),
               fnrm_start=r1.get("fnrm_start_nksol"),
               wall_s=sum(a.get("process_wall_s", 0.0) for a in attempts),
               fnrm_l2=final.get("fnrm_l2"), fnrm_max=final.get("fnrm_max"),
               final_state=os.path.join(final["rundir"], "final.h5") if final.get("converged") else None,
               diag=os.path.join(final["rundir"], "diag.npz") if final.get("converged") else None,
               integrals=final.get("integrals"), grid=final.get("grid"), uedge_ver=final.get("uedge_ver"),
               ramp=ramp or [], threads=opts.threads, omp=final.get("omp"), attempts=attempts)
    with open(os.path.join(outdir, "summary.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True, default=float)
    return out


def _relmax(a, b):
    import numpy as np
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if a.shape != b.shape:
        return dict(shape_a=list(a.shape), shape_b=list(b.shape))
    d = np.abs(a - b)
    s = np.maximum(np.maximum(np.abs(a), np.abs(b)), 1e-300)
    return dict(identical=bool(np.array_equal(a, b)), max_abs=float(np.max(d)) if d.size else 0.0,
                max_rel=float(np.max(d / s)) if d.size else 0.0)


def compare_diags(ra, rb):
    import numpy as np
    comp = dict(profiles={}, integrals={}, identical=None)
    if not (ra.get("diag") and rb.get("diag")):
        comp["note"] = "a run did not converge: no comparison"
        return comp
    da = np.load(ra["diag"])
    db = np.load(rb["diag"])
    ident = True
    for k in sorted(set(da.files) | set(db.files)):
        if k not in da.files or k not in db.files:
            comp["profiles"][k] = "missing in " + ("A" if k not in da.files else "B")
            ident = False
            continue
        c = _relmax(da[k], db[k])
        comp["profiles"][k] = c
        ident = ident and c.get("identical", False)
    ia, ib = ra.get("integrals") or {}, rb.get("integrals") or {}
    for k in sorted(set(ia) | set(ib)):
        a, b = ia.get(k), ib.get(k)
        if a is None or b is None:
            comp["integrals"][k] = dict(a=a, b=b)
            ident = False
            continue
        rel = abs(a - b) / max(abs(a), abs(b), 1e-300)
        comp["integrals"][k] = dict(a=a, b=b, rel=rel, identical=(a == b))
        ident = ident and (a == b)
    comp["identical"] = ident
    worst = sorted(((v["max_rel"], k) for k, v in comp["profiles"].items() if isinstance(v, dict) and "max_rel" in v
                    and not k.startswith("full_")), reverse=True)
    comp["worst_profile"] = worst[0] if worst else None
    worst_i = sorted(((v["rel"], k) for k, v in comp["integrals"].items() if "rel" in v), reverse=True)
    comp["worst_integral"] = worst_i[0] if worst_i else None
    return comp


def _count_iters(log):
    with open(log, errors="replace") as f:
        return sum(1 for a, _, _ in ITER_RE.findall(f.read()) if int(a) > 0)


def recount(r):
    """Re-parse the Newton iteration counts of a reconverge summary from its runs' logs (current ITER_RE)."""
    total = 0
    for a in r.get("attempts", []):
        log = os.path.join(a["rundir"], "run.log")
        if os.path.exists(log):
            a["newton_iterations"] = _count_iters(log)
        total += a.get("newton_iterations", 0)
    r["newton_iterations"] = total
    return r


def build_report(out, label=None):
    """Rebuild baseline.md and baseline.json from the per-case outputs under `out` (re-parsing the logs)."""
    cases = sorted(d for d in os.listdir(out) if os.path.isdir(os.path.join(out, d)))
    md_prep, md_self, md_ramp = [], [], []
    summary = dict(label=label, cases={})
    py = None
    for n in cases:
        cs = summary["cases"].setdefault(n, {})
        p = os.path.join(out, n, "prepare", "summary.json")
        if os.path.exists(p):
            with open(p) as f:
                r = recount(json.load(f))
            py = py or r.get("python")
            label = label or r.get("label")
            cs["prepare"] = r
            md_prep.append(markdown_run_row(r))
        p = os.path.join(out, n, "ramp", "A", "summary.json")
        if os.path.exists(p) and not os.path.exists(os.path.join(out, n, "ramp", "compare.json")):
            with open(p) as f:
                r = recount(json.load(f))
            cs["ramp"] = dict(step=r.get("ramp"), route=r["route"], newton_iterations=r["newton_iterations"],
                              wall_s=r["wall_s"], fnrm_max=r.get("fnrm_max"))
            if not md_ramp:
                md_ramp.append(RAMP_HEADER)
            md_ramp.append(markdown_run_row(r) + " {} |".format("; ".join(r.get("ramp") or [])))
        for kind, md in (("self", md_self), ("ramp", md_ramp)):
            p = os.path.join(out, n, kind, "compare.json")
            if not os.path.exists(p):
                continue
            with open(p) as f:
                rep = json.load(f)
            ra, rb = recount(rep["A"]), recount(rep["B"])
            title = "{}: {} vs {}{}".format(n, ra["label"], rb["label"],
                                           " (ramp: {})".format("; ".join(rep["ramp"])) if rep.get("ramp") else "")
            md.append(markdown_compare(title, ra, rb, rep["comparison"]))
            cs[kind] = dict(identical=rep["comparison"]["identical"], route_a=ra["route"], route_b=rb["route"],
                            newton_iterations_a=ra["newton_iterations"], wall_s_a=ra["wall_s"],
                            step=rep.get("ramp"), compare=os.path.dirname(p))
    summary["label"] = label
    summary["python"] = py
    lines = ["# Baseline {} (report {})".format(label, time.strftime("%Y-%m-%d %H:%M %Z")), "",
             "Build python: `{}`".format(py), "",
             "## Prepare (registry seed converged in this build)", "", RUN_HEADER] + md_prep + \
            ["", "## Self-comparison (start state = the prepared state; A = B = this build)", ""] + md_self + \
            ["## Ramp benchmark (T424; the case's ramp step applied to the prepared state)", ""] + md_ramp
    with open(os.path.join(out, "baseline.json"), "w") as f:
        json.dump(summary, f, indent=1, sort_keys=True, default=str)
    with open(os.path.join(out, "baseline.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    return "\n".join(lines)


def _fmt(x, f="{:.3e}"):
    return "-" if x is None else (f.format(x) if isinstance(x, float) else str(x))


def markdown_run_row(r):
    return "| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
        r["case"], r["label"], r["route"], r["newton_iterations"], _fmt(r.get("newton_iters_to_tol")),
        _fmt(r["wall_s"], "{:.1f}"), _fmt(r.get("fnrm_start")), _fmt(r.get("fnrm_l2")), _fmt(r.get("fnrm_max")))


RUN_HEADER = ("| case | build | route | Newton iterations (all) | Newton its to fnrm <= ftol_conv | wall s "
              "| fnrm at start | final fnrm L2 | final fnrm max |\n|---|---|---|---|---|---|---|---|---|")
RAMP_HEADER = RUN_HEADER.replace("final fnrm max |\n", "final fnrm max | step |\n") + "---|"


def markdown_compare(name, ra, rb, comp):
    lines = ["### {}".format(name), "", RUN_HEADER, markdown_run_row(ra), markdown_run_row(rb), ""]
    if comp.get("note"):
        lines.append(comp["note"])
        return "\n".join(lines) + "\n"
    lines.append("Identical (every profile and integral bit for bit): **{}**".format(comp["identical"]))
    if comp.get("worst_profile"):
        lines.append("Largest profile difference (outer midplane / plates): {} rel {:.3e}".format(
            comp["worst_profile"][1], comp["worst_profile"][0]))
    if comp.get("worst_integral"):
        lines.append("Largest integral difference: {} rel {:.3e}".format(comp["worst_integral"][1],
                                                                        comp["worst_integral"][0]))
    lines += ["", "| profile | max abs | max rel |", "|---|---|---|"]
    for k, v in comp["profiles"].items():
        if k.startswith("omp_") or k.startswith("plate_"):
            if isinstance(v, dict) and "max_rel" in v:
                lines.append("| {} | {:.3e} | {:.3e} |".format(k, v["max_abs"], v["max_rel"]))
    lines += ["", "| integral | A | B | rel |", "|---|---|---|---|"]
    for k, v in comp["integrals"].items():
        lines.append("| {} | {} | {} | {} |".format(k, _fmt(v.get("a")), _fmt(v.get("b")), _fmt(v.get("rel"))))
    return "\n".join(lines) + "\n"


def do_compare(case, a, b, state, outdir, opts, la, lb, ramp=None):
    os.makedirs(outdir, exist_ok=True)
    import copy
    opts_b = copy.copy(opts)
    if getattr(opts, "threads_b", None):
        opts_b.threads = opts.threads_b
    opts.set = []
    opts_b.set = list(getattr(opts, "set_b", None) or [])
    ra = reconverge(a, case, state, os.path.join(outdir, "A"), opts, la, ramp)
    rb = reconverge(b, case, state, os.path.join(outdir, "B"), opts_b, lb, ramp)
    comp = compare_diags(ra, rb)
    rep = dict(case=case["name"], state=state, A=ra, B=rb, comparison=comp, ramp=ramp or [],
               options=vars(opts) if not isinstance(opts, dict) else opts)
    with open(os.path.join(outdir, "compare.json"), "w") as f:
        json.dump(rep, f, indent=1, sort_keys=True, default=str)
    md = markdown_compare("{}: {} vs {}{}".format(case["name"], la, lb, " (ramp: {})".format("; ".join(ramp))
                                                  if ramp else ""), ra, rb, comp)
    with open(os.path.join(outdir, "compare.md"), "w") as f:
        f.write(md)
    return rep, md


def do_prepare(case, python, outdir, opts, label):
    """Converge the registry's seed (state or profiles) in one build; the result is the start state for compare."""
    start = case["state_path"] if case["seed"] == "state" else None
    r = reconverge(python, case, start, outdir, opts, label)
    if r["converged"]:
        shutil.copyfile(r["final_state"], os.path.join(outdir, "start_state.h5"))
        r["start_state_out"] = os.path.join(outdir, "start_state.h5")
    with open(os.path.join(outdir, "summary.json"), "w") as f:
        json.dump(r, f, indent=1, sort_keys=True, default=float)
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("child")
    c.add_argument("spec")

    def common(p):
        p.add_argument("--out", required=True)
        p.add_argument("--newton-iters", type=int, default=DEFAULTS["newton_iters"])
        p.add_argument("--ftol-conv", type=float, default=DEFAULTS["ftol_conv"])
        p.add_argument("--ladder", type=lambda s: [float(x) for x in s.split(",")], default=DEFAULTS["ladder"])
        p.add_argument("--dtreal", type=float, default=DEFAULTS["dtreal"])
        p.add_argument("--rundt-itermx", type=int, default=DEFAULTS["rundt_itermx"])
        p.add_argument("--timeout", type=float, default=DEFAULTS["timeout"])
        p.add_argument("--threads", type=int, default=DEFAULTS["threads"])
        p.add_argument("--route", choices=["auto", "newton", "rundt"], default="auto",
                       help="auto: newton, then rundt on failure (default); newton or rundt: that route only")
        p.add_argument("--pandf1", action="store_true",
                       help="a run with OpenMP (threads > 1) also sets OMPParallelPandf1 = 1: the parallel RHS "
                            "(default: OMPParallelJac only)")

    p = sub.add_parser("prepare"); common(p)
    p.add_argument("--case", required=True); p.add_argument("--python", required=True)
    p.add_argument("--label", default="A")
    p = sub.add_parser("compare"); common(p)
    p.add_argument("--case", required=True); p.add_argument("--a", required=True); p.add_argument("--b", required=True)
    p.add_argument("--state", required=True)
    p.add_argument("--label-a", default="A"); p.add_argument("--label-b", default="B")
    p.add_argument("--threads-b", type=int, default=None, help="OpenMP threads of build B (default --threads)")
    p.add_argument("--set-b", action="append", default=[],
                   help="pkg.var=json value set in build B's run only, after the restore (T478: a switch's A/B)")
    p = sub.add_parser("self"); common(p)
    p.add_argument("--case", required=True); p.add_argument("--python", required=True)
    p.add_argument("--state", required=True); p.add_argument("--label", default="A")
    p = sub.add_parser("ramp"); common(p)
    p.add_argument("--case", required=True); p.add_argument("--a", required=True); p.add_argument("--b", required=True)
    p.add_argument("--state", required=True)
    p.add_argument("--label-a", default="A"); p.add_argument("--label-b", default="B")
    p.add_argument("--threads-b", type=int, default=None, help="OpenMP threads of build B (default --threads)")
    p.add_argument("--step", action="append", help="python statement(s) for the ramp step; default: the case's")
    p = sub.add_parser("baseline"); common(p)
    p.add_argument("--python", required=True); p.add_argument("--label", default="v0.0-base")
    p.add_argument("--cases", default=None, help="comma list; default cases.BASELINE_CASES")
    p.add_argument("--no-ramp", action="store_true")
    p = sub.add_parser("report", help="rebuild baseline.md/json of an output directory from its runs")
    p.add_argument("--out", required=True); p.add_argument("--label", default=None)
    args = ap.parse_args()

    if args.cmd == "child":
        _child(args.spec)
        return 0
    if args.cmd == "report":
        print(build_report(os.path.abspath(args.out), args.label))
        return 0

    import cases as reg
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    if args.cmd == "prepare":
        r = do_prepare(reg.get(args.case), os.path.abspath(args.python), os.path.join(out, args.case, "prepare"),
                       args, args.label)
        print(RUN_HEADER); print(markdown_run_row(r))
        return 0 if r["converged"] else 1
    if args.cmd in ("compare", "self", "ramp"):
        case = reg.get(args.case)
        if args.cmd == "self":
            a = b = os.path.abspath(args.python); la = lb = args.label
        else:
            a, b = os.path.abspath(args.a), os.path.abspath(args.b); la, lb = args.label_a, args.label_b
        ramp = None
        if args.cmd == "ramp":
            ramp = args.step or case["ramp"]
        sub_out = os.path.join(out, args.case, args.cmd)
        rep, md = do_compare(case, a, b, os.path.abspath(args.state), sub_out, args, la, lb, ramp)
        print(md)
        ok = rep["A"]["converged"] and rep["B"]["converged"]
        if args.cmd == "self":
            ok = ok and rep["comparison"]["identical"] and rep["A"]["route"] == "newton"
        return 0 if ok else 1
    if args.cmd == "baseline":
        names = args.cases.split(",") if args.cases else reg.BASELINE_CASES
        py = os.path.abspath(args.python)
        md = ["# Baseline {} ({})".format(args.label, time.strftime("%Y-%m-%d %H:%M %Z")), "",
              "Build python: `{}`".format(py), "",
              "Options: newton_iters {}, ftol_conv {:g}, ladder {}, dtreal {:g}, threads {}".format(
                  args.newton_iters, args.ftol_conv, args.ladder, args.dtreal, args.threads), "",
              "## Prepare (registry seed converged in this build)", "", RUN_HEADER]
        summary = dict(label=args.label, python=py, cases={})
        prepared = {}
        for n in names:
            case = reg.get(n)
            probs = reg.check(n)
            if probs:
                summary["cases"][n] = dict(error="; ".join(probs))
                md.append("| {} | {} | missing data: {} | | | | | | |".format(n, args.label, "; ".join(probs)))
                continue
            r = do_prepare(case, py, os.path.join(out, n, "prepare"), args, args.label)
            summary["cases"][n] = dict(prepare=r)
            md.append(markdown_run_row(r))
            if r["converged"]:
                prepared[n] = r["start_state_out"]
        md += ["", "## Self-comparison (start state = the prepared state; A = B = this build)", ""]
        for n, st in prepared.items():
            rep, m = do_compare(reg.get(n), py, py, st, os.path.join(out, n, "self"), args, args.label, args.label)
            summary["cases"][n]["self"] = dict(identical=rep["comparison"]["identical"], route_a=rep["A"]["route"],
                                               route_b=rep["B"]["route"], compare=os.path.join(out, n, "self"))
            md.append(m)
        if not args.no_ramp:
            # one build only: in a baseline A = B, so a second identical run would add nothing
            md += ["## Ramp benchmark (T424; the case's ramp step applied to the prepared state, this build)", "",
                   RAMP_HEADER]
            for n, st in prepared.items():
                case = reg.get(n)
                if not case["ramp"]:
                    continue
                rdir = os.path.join(out, n, "ramp", "A")
                os.makedirs(rdir, exist_ok=True)
                r = reconverge(py, case, st, rdir, args, args.label, case["ramp"])
                summary["cases"][n]["ramp"] = dict(step=case["ramp"], route=r["route"],
                                                   newton_iterations=r["newton_iterations"], wall_s=r["wall_s"],
                                                   fnrm_max=r["fnrm_max"])
                md.append(markdown_run_row(r) + " {} |".format("; ".join(case["ramp"])))
        with open(os.path.join(out, "baseline.json"), "w") as f:
            json.dump(summary, f, indent=1, sort_keys=True, default=str)
        with open(os.path.join(out, "baseline.md"), "w") as f:
            f.write("\n".join(md) + "\n")
        print("\n".join(md))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
