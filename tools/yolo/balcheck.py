#!/usr/bin/env python3
"""Like-for-like check of UeBalance's Python diagnostics against the Fortran ones (T464-18, epic T455).

src/uedge/balance.py ports the Fortran post-processing routines bbb.engbal, pradpltwl, plateflux, wallflux and
outwallflux to UeBalance (attributes named and shaped as the Fortran arrays). UeBalance.compare_fortran runs both at
one state and returns, per output array, the largest absolute difference, the largest Fortran magnitude and their
ratio. This tool runs it on registry cases (tools/yolo/cases.py), one child process per check, and writes
<out>/<check>/balcheck.json plus <out>/balcheck.md.

Each child: the case's deck, hdf5_restore of the state, the check's settings, then one bbb.exmain() that does not move
the state (ftol 1e20, itermx 1) with bbb.isoutwall = 1, which fills the outwallflux reference; outwallflux is compared
first, then a full pandf evaluation, then the other routines.

Acceptance is TOL relative, except engbal's fetx and engerr at plate faces (FMA_NOTE, written into balcheck.md).

The UeBalance compared is the one in this worktree's src/uedge/balance.py (loaded from its file, so the installed
build's own copy is not used); --balance names another file. The JSON records the file loaded.

Frozen reference (T464-18 step 7): the Fortran routines were removed once the ports were checked. --freeze writes the
Fortran outputs each check compared (every array, exactly) to <frozen>/<check>/reference.npz with meta.json; it was
run once on the last build that had them (ee7ac5eb's serial build). A routine the build no longer has is compared
against <frozen>/<check>/reference.npz (default --frozen: data/T455/T464-18/step7/frozen); the JSON records, per
routine, whether the reference was the live Fortran or the frozen file. The frozen outputs belong to that build and
state: a change to the case, its state, the deck or the code before the diagnostics makes them stale (the check
then fails, as it should).

Commands:
  run  --python P --out DIR [--checks a,b] [--balance FILE] [--routines engbal,...] [--freeze] [--frozen DIR]
                                                                                    the checks below (default all)
  md   --out DIR                                                                     rebuild balcheck.md
  child spec.json                                                                    internal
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
DATA_ROOT = os.environ.get("YOLO_DATA_ROOT") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "data", "T455")
BASELINE = os.path.join(DATA_ROOT, "baseline-v0.0-base")
FROZEN = os.path.join(DATA_ROOT, "T464-18", "step7", "frozen")
TOL = 1e-12    # acceptance: largest difference relative to the largest Fortran value of the array
FMA_NOTE = (
    "Known exception: engbal's fetx and engerr in cases with plate residue cells (ckinfl = 1, guard-cell up equal "
    "to the plate's). The Fortran build contracts u2**2 - u1**2 into a fused multiply-add, which leaves a rounding "
    "residue (times the guard viscosity) where Python gives the exact 0; seen up to fetx 1.3e-11 and engerr 7.7e-11 "
    "relative, all at or next to the plate faces (T464-18 step 2). In the double null the residue cells exceed the "
    "residue bound (ratio 632) but fetx stays within 3.6e-13 relative; that case is not explained further.")


def _start(case):
    """the converged start state of a baseline case, else the registry state"""
    st = os.path.join(BASELINE, case, "prepare", "start_state.h5")
    return st if os.path.exists(st) else None


# check name: (case, settings run after the restore, what it exercises)
CHECKS = {
    "box2": ("box2", [], "slab, inertial atoms"),
    "d3dHsm": ("d3dHsm", [], "single null"),
    "input_example": ("input_example", [], "single null, inertial atoms, potential"),
    "dnull": ("standin_dnull_imp2", [], "double null (nxpt 2), fixed-fraction carbon"),
    "d_c": ("d_c", [], "isimpon 6: pradimp, pradzbind"),
    "d_mols_tg": ("d_mols_tg", [], "ishymol 1: the molecular terms"),
    "limiter_d": ("limiter_d", [], "closed core rows (closed_face)"),
    "d3dHsm_ckinfl": ("d3dHsm", ["bbb.ckinfl = 0.5"], "engbal's ckinfl != 1 plate branch"),
    "limiter_d_ckinfl": ("limiter_d", ["bbb.ckinfl = 0.5"], "ckinfl != 1 with closed core rows"),
    "d_c_ishosor": ("d_c", ["bbb.ishosor = 1"], "ishosor 1: engbal's prad/pradz volume averages"),
    "d3dHsm_terms": ("d3dHsm", ["bbb.cngmom[0] = 1.", "bbb.cmwall[0] = 1.", "bbb.ccoldsor = 1.", "bbb.isrecmon = 1"],
                     "terms 0 in the other checks: pmomv, pibirth's cold-atom part"),
    "input_example_rc": ("input_example", ["bbb.isrecmon = 1"], "recombination radiation (pradrc, pwr_plth)"),
}


# ==============================================================================================================
# child
# ==============================================================================================================

def _load_balance(path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("uebalance_checked", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _child(spec_path):
    with open(spec_path) as f:
        spec = json.load(f)
    os.chdir(spec["rundir"])
    out = dict(check=spec["check"], case=spec["case"], state=spec["state"], settings=spec["settings"], error=None)
    t0 = time.time()
    try:
        import reconverge
        reconverge._stub_matplotlib()
        import uedge
        from uedge import bbb, com
        from uedge.hdf5 import hdf5_restore
        mod = _load_balance(spec["balance"])
        out["balance_file"] = os.path.abspath(mod.__file__)
        out["uedge_file"] = os.path.abspath(uedge.__file__)
        ns = {"__name__": "__deck__", "__file__": spec["deck"]}
        with open(spec["deck"]) as f:
            exec(compile(f.read(), spec["deck"], "exec"), ns)
        bbb.restart = 1
        hdf5_restore(spec["state"])
        for stmt in spec["settings"]:
            exec(stmt, {"bbb": bbb, "com": com})
        bbb.isoutwall = 1
        bbb.dtreal = 1e20
        bbb.isbcwdt = 0
        bbb.ftol = 1e20
        bbb.itermx = 1
        bbb.icntnunk = 0
        bbb.exmain()
        meta = {}
        for k in ("nx", "ny", "nxpt", "nisp", "nusp", "nfsp", "ngsp", "nhgsp", "islimon"):
            meta[k] = int(getattr(com, k))
        for k in ("isimpon", "ishosor", "ishymol", "ismolcrm", "ckinfl", "mhdgeoe"):
            meta[k] = float(getattr(bbb, k))
        meta["isupgon1"] = int(bbb.isupgon[0])
        out["meta"] = meta
        bal = mod.UeBalance()
        routines = spec["routines"]
        # The frozen reference of each routine this build no longer has (T464-18 step 7)
        frozen, out["reference"], data = {}, {}, None
        for r in routines:
            if bal.has_fortran(r):
                out["reference"][r] = "Fortran (this build)"
                continue
            if spec.get("freeze"):
                # never overwrite a frozen reference from a build that cannot produce it
                raise RuntimeError("--freeze: this build has no Fortran %s (removed, T464-18 step 7)" % r)
            data = data if data is not None else _load_frozen(spec["frozen"])
            if r not in data:
                raise RuntimeError("no frozen reference of %s in %s" % (r, spec["frozen"]))
            frozen[r] = data[r]
            out["reference"][r] = "frozen " + os.path.join(spec["frozen"], "reference.npz")
        res, used = {}, {}
        if "outwallflux" in routines:
            res.update(bal.compare_fortran(["outwallflux"], reference=frozen))
            used.update(bal.fortran_reference)
        bbb.pandf(-1, -1, bbb.neq, 1.0, bbb.yl, bbb.yldot)
        res.update(bal.compare_fortran([r for r in routines if r != "outwallflux"], pwrin=1.0, reference=frozen))
        used.update(bal.fortran_reference)
        out["result"] = res
        if spec.get("freeze"):
            _save_frozen(spec["frozen"], used, dict(out, state_sha256=_sha256(spec["state"])))
    except BaseException as e:
        import traceback
        out["error"] = "".join(traceback.format_exception_only(type(e), e)).strip()
        out["traceback"] = traceback.format_exc()
    out["wall_s"] = time.time() - t0
    with open(os.path.join(spec["rundir"], "balcheck.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _save_frozen(d, used, meta):
    """reference.npz: one array per routine.array (exact float64 copies); meta.json: the check, its state (sha256),
    the build and the arrays the Fortran left unallocated (None)"""
    import numpy as np
    os.makedirs(d, exist_ok=True)
    arrays, unallocated = {}, []
    for r, ref in used.items():
        for var, a in ref.items():
            if a is None:
                unallocated.append(r + "." + var)
            else:
                arrays[r + "." + var] = np.asarray(a)
    np.savez(os.path.join(d, "reference.npz"), **arrays)
    meta = {k: meta.get(k) for k in ("check", "case", "state", "state_sha256", "settings", "uedge_file", "meta",
                                     "balance_file")}
    meta.update(unallocated=unallocated, arrays=sorted(arrays), frozen_at=time.strftime("%Y-%m-%d %H:%M %Z"))
    with open(os.path.join(d, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1, sort_keys=True)


def _load_frozen(d):
    """{routine: {array: ndarray or None}} from _save_frozen's files"""
    import numpy as np
    with open(os.path.join(d, "meta.json")) as f:
        meta = json.load(f)
    out = {}
    with np.load(os.path.join(d, "reference.npz")) as z:
        for k in z.files:
            r, var = k.split(".", 1)
            out.setdefault(r, {})[var] = z[k].copy()
    for k in meta["unallocated"]:
        r, var = k.split(".", 1)
        out.setdefault(r, {})[var] = None
    return out


# ==============================================================================================================
# parent
# ==============================================================================================================

def run_check(python, name, out, balance, routines, freeze=False, frozen=FROZEN):
    import cases as reg
    import reconverge
    case_name, settings, _ = CHECKS[name]
    case = reg.get(case_name)
    state = _start(case_name) or os.path.join(case["dir"], case["state"])
    rundir = os.path.join(out, name)
    if os.path.exists(rundir):
        shutil.rmtree(rundir)
    reconverge._link_case(case, rundir)
    spec = dict(rundir=rundir, deck=os.path.join(rundir, case["deck"]), state=os.path.abspath(state),
                check=name, case=case_name, settings=settings, balance=os.path.abspath(balance), routines=routines,
                freeze=freeze, frozen=os.path.join(os.path.abspath(frozen), name))
    sp = os.path.join(rundir, "spec.json")
    with open(sp, "w") as f:
        json.dump(spec, f, indent=1)
    env = dict(os.environ)
    env["HOME"] = rundir
    env["OMP_NUM_THREADS"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("PYTHONPATH", None)
    with open(os.path.join(rundir, "run.log"), "w") as lf:
        p = subprocess.run([python, "-I", os.path.abspath(__file__), "child", sp], cwd=rundir, env=env,
                           stdout=lf, stderr=subprocess.STDOUT)
    return p.returncode


def build_md(out):
    lines = ["# UeBalance vs Fortran diagnostics (tools/yolo/balcheck.py)", "",
             "rel = max|Python - Fortran| / max|Fortran| per array; acceptance %g. Arrays at or below it are "
             "counted, the others listed." % TOL, "", FMA_NOTE, ""]
    for name in sorted(os.listdir(out)):
        f = os.path.join(out, name, "balcheck.json")
        if not os.path.exists(f):
            continue
        with open(f) as fh:
            b = json.load(fh)
        lines.append("## %s (case %s%s)" % (name, b["case"], ", " + "; ".join(b["settings"]) if b["settings"]
                                             else ""))
        if b.get("error"):
            lines += ["", "ERROR: " + b["error"], ""]
            continue
        lines.append("")
        lines.append("balance.py: %s; meta: %s" % (b.get("balance_file"), b.get("meta")))
        lines.append("")
        if b.get("reference"):
            lines.append("reference: " + "; ".join("%s %s" % kv for kv in b["reference"].items()))
            lines.append("")
        lines.append("| routine | arrays within %g | largest rel (array) | other arrays (rel, or error) |" % TOL)
        lines.append("|---|---|---|---|")
        for routine, arrays in b["result"].items():
            ok, bad, worst = 0, [], (0.0, "-")
            for var, d in arrays.items():
                if "error" in d:
                    bad.append("%s: %s" % (var, d["error"]))
                    continue
                if d["rel"] > worst[0]:
                    worst = (d["rel"], var)
                if d["rel"] <= TOL and d["nonfinite"] == 0:
                    ok += 1
                else:
                    bad.append("%s %.2e%s" % (var, d["rel"], " nonfinite %d" % d["nonfinite"]
                                              if d["nonfinite"] else ""))
            lines.append("| %s | %d/%d | %.2e (%s) | %s |" % (routine, ok, len(arrays), worst[0], worst[1],
                                                           "; ".join(bad) or "-"))
        lines.append("")
    text = "\n".join(lines) + "\n"
    with open(os.path.join(out, "balcheck.md"), "w") as f:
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
    p.add_argument("--checks", default=None, help="comma list of: " + ", ".join(CHECKS))
    p.add_argument("--balance", default=BALANCE)
    p.add_argument("--routines", default="outwallflux,engbal,pradpltwl,plateflux,wallflux")
    p.add_argument("--freeze", action="store_true",
                   help="write the Fortran outputs to --frozen (on a build that still has the routines)")
    p.add_argument("--frozen", default=FROZEN, help="the frozen references (default %(default)s)")
    p = sub.add_parser("md")
    p.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.cmd == "child":
        _child(a.spec)
        return 0
    out = os.path.abspath(a.out)
    if a.cmd == "md":
        print(build_md(out))
        return 0
    os.makedirs(out, exist_ok=True)
    names = a.checks.split(",") if a.checks else list(CHECKS)
    for n in names:
        t0 = time.time()
        rc = run_check(os.path.abspath(a.python), n, out, a.balance, a.routines.split(","), a.freeze, a.frozen)
        print("done %s exit %d %.0f s" % (n, rc, time.time() - t0), flush=True)
    print(build_md(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
