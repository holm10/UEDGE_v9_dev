#!/usr/bin/env python3
"""RHS and Jacobian wall time of two builds, interleaved (T481 C0; interface-layer.md § 10.1, budget D12).

  rhstime.py run --a PY_A --b PY_B --out DIR [--mode serial|omp] [--cases standin_dnull_imp2,input_example]
                 [--rounds 3] [--nrhs 200] [--batches 5] [--threads 4] [--newton 3] [--budget 3]
  rhstime.py report --out DIR [--mode serial|omp] [--budget 3]

One fresh process per (build, case, round): the deck, the start state (yldot_bit.py's states), one exmain with
itermx = 1, ftol = 1e20 (the OpenMP workers initialised), then
  - RHS: nrhs calls of bbb.pandf(-1,-1) (mode serial; one thread) or bbb.ffun with OMPParallelPandf1 = 1 (mode omp;
    --threads threads), in --batches batches; the best batch, per call;
  - Jacobian: --newton forced Newton iterations from the restored state (ftol and stptol 1e-30; incpset at its
    default 5, so one Jacobian; OMPParallelJac = 1 with --threads threads in mode omp): com.ttotjf (the whole
    Jacobian evaluation, jac_calc: its f evaluations and the assembly) and the wall time of the exmain.
A and B run interleaved (A B A B ...), one process at a time, so they see the same machine load; the minima over the
rounds are compared. Report: per case the three numbers of A and B, B/A - 1 in percent and each side's spread
(max/min - 1 over the rounds, the noise to read the change against); a timing above +budget %
is flagged. Exit 0 within budget, 1 above, 2 a child failed.
"""
import argparse
import json
import os
import subprocess
import sys
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import cases as C  # noqa: E402
import yldot_bit as YB  # noqa: E402

CHILD = r'''
import json, os, sys, time
import numpy as np
spec = json.load(open(sys.argv[1]))
os.chdir(spec["rundir"])
sys.path.insert(0, spec["tools"])
import reconverge
reconverge._stub_matplotlib()
from uedge import bbb, com, ppp
from uedge.hdf5 import hdf5_restore
omp = spec["mode"] == "omp"
def flags():
    if omp:
        ppp.ParallelWarning = 0
        ppp.OMPParallelJac = 1
        ppp.OMPParallelPandf1 = 1
        ppp.Nthreads = spec["threads"]
        ppp.CheckPandf1 = 0
ns = {"__name__": "__deck__", "__file__": spec["deck"]}
exec(compile(open(spec["deck"]).read(), spec["deck"], "exec"), ns)
def restore():
    if spec["state"]:
        bbb.restart = 1
        hdf5_restore(spec["state"])
restore()
flags()
com.iprint = 0
bbb.dtreal = 1e20; bbb.ftol = 1e20; bbb.itermx = 1; bbb.icntnunk = 0
bbb.exmain()
neq = int(bbb.neq)
yl = np.array(bbb.yl[:neq + 2]); out = np.zeros(neq + 2)
res = dict(neq=neq)
best = 1e30
for b in range(spec["batches"]):
    t = time.perf_counter()
    for i in range(spec["nrhs"]):
        if omp:
            bbb.ffun(neq, 0.0, yl, out)
        else:
            bbb.pandf(-1, -1, neq, 0.0, yl, out)
    best = min(best, (time.perf_counter() - t) / spec["nrhs"])
res["rhs_s"] = best
restore()
flags()
bbb.dtreal = 1e20; bbb.ftol = 1e-30; bbb.stptol = 1e-30; bbb.itermx = spec["newton"]
bbb.icntnunk = 0
com.ttotjf = 0.0
t = time.perf_counter()
bbb.exmain()
res["newton_wall_s"] = time.perf_counter() - t
res["ttotjf_s"] = float(com.ttotjf)
res["iterm"] = int(bbb.iterm)
json.dump(res, open(os.path.join(spec["rundir"], "result.json"), "w"))
'''

KEYS = ["rhs_s", "ttotjf_s", "newton_wall_s"]


def child(py, case, label, rnd, a):
    c = C.get(case)
    rd = os.path.join(a.out, a.mode, case, "%s-r%d" % (label, rnd))
    os.makedirs(rd, exist_ok=True)
    for f in os.listdir(c["dir"]):
        s, d = os.path.join(c["dir"], f), os.path.join(rd, f)
        if os.path.isfile(s) and not os.path.lexists(d):
            os.symlink(s, d)
    spec = dict(rundir=rd, tools=TOOLS, deck=os.path.join(rd, c["deck"]), state=YB.state_of(case, {}),
                mode=a.mode, nrhs=a.nrhs, batches=a.batches, threads=a.threads, newton=a.newton)
    sp = os.path.join(rd, "spec.json")
    json.dump(spec, open(sp, "w"))
    cp = os.path.join(rd, "child.py")
    open(cp, "w").write(CHILD)
    rj = os.path.join(rd, "result.json")
    if os.path.exists(rj):
        os.remove(rj)
    nth = str(a.threads if a.mode == "omp" else 1)
    with open(os.path.join(rd, "log.txt"), "w") as lg:
        r = subprocess.run([py, "-I", cp, sp], cwd=rd, stdout=lg, stderr=subprocess.STDOUT,
                           env=dict(os.environ, OMP_NUM_THREADS=nth))
    if r.returncode or not os.path.exists(rj):
        return None
    return json.load(open(rj))


def report(out, budget, mode):
    data = json.load(open(os.path.join(out, "times-%s.json" % mode)))
    lines = ["# rhstime (%s), A = %s, B = %s" % (data["mode"], data["a"], data["b"]), "",
             "Minimum over %d rounds; B/A - 1 in percent; budget +%g %% per timing." % (data["rounds"], budget), "",
             "| case | timing | A | B | B/A-1 % | spread A % | spread B % | flag |",
             "|---|---|---|---|---|---|---|---|"]
    over = False
    for case, per in data["cases"].items():
        for k in KEYS:
            va = [r[k] for r in per["A"] if r]
            vb = [r[k] for r in per["B"] if r]
            if not va or not vb:
                lines.append("| %s | %s | - | - | - | - | - | missing |" % (case, k))
                over = True
                continue
            ma, mb = min(va), min(vb)
            pct = 100.0 * (mb / ma - 1.0) if ma > 0 else 0.0
            flag = "OVER" if pct > budget else ""
            over = over or bool(flag)
            sa = 100.0 * (max(va) / ma - 1.0) if ma > 0 else 0.0
            sb = 100.0 * (max(vb) / mb - 1.0) if mb > 0 else 0.0
            lines.append("| %s | %s | %.4g | %.4g | %+.2f | %.2f | %.2f | %s |" % (case, k, ma, mb, pct, sa, sb,
                                                                            flag))
    lines.append("")
    lines.append("Verdict: " + ("OVER BUDGET" if over else "within budget"))
    txt = "\n".join(lines) + "\n"
    open(os.path.join(out, "report-%s.md" % data["mode"]), "w").write(txt)
    print(txt)
    return over


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--a", required=True)
    r.add_argument("--b", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--mode", choices=["serial", "omp"], default="serial")
    r.add_argument("--cases", default="standin_dnull_imp2,input_example")
    r.add_argument("--rounds", type=int, default=3)
    r.add_argument("--nrhs", type=int, default=200)
    r.add_argument("--batches", type=int, default=5)
    r.add_argument("--threads", type=int, default=4)
    r.add_argument("--newton", type=int, default=3)
    r.add_argument("--budget", type=float, default=3.0)
    q = sub.add_parser("report")
    q.add_argument("--out", required=True)
    q.add_argument("--budget", type=float, default=3.0)
    q.add_argument("--mode", choices=["serial", "omp"], default="serial")
    a = p.parse_args()
    if a.cmd == "report":
        sys.exit(1 if report(a.out, a.budget, a.mode) else 0)
    a.a, a.b, a.out = os.path.abspath(a.a), os.path.abspath(a.b), os.path.abspath(a.out)
    os.makedirs(a.out, exist_ok=True)
    data = dict(mode=a.mode, a=a.a, b=a.b, rounds=a.rounds, nrhs=a.nrhs, threads=a.threads, newton=a.newton,
                started=time.strftime("%Y-%m-%d %H:%M"), cases={})
    failed = False
    for rnd in range(a.rounds):
        for case in a.cases.split(","):
            per = data["cases"].setdefault(case, dict(A=[], B=[]))
            for label, py in (("A", a.a), ("B", a.b)) if rnd % 2 == 0 else (("B", a.b), ("A", a.a)):
                res = child(py, case, label, rnd, a)
                failed = failed or res is None
                per[label].append(res)
                print("%s r%d %s %s" % (case, rnd, label, res), flush=True)
    json.dump(data, open(os.path.join(a.out, "times-%s.json" % a.mode), "w"), indent=1)
    over = report(a.out, a.budget, a.mode)
    sys.exit(2 if failed else (1 if over else 0))


if __name__ == "__main__":
    main()
