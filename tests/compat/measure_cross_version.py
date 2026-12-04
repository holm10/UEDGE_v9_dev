"""The cross-version measurement of epic T159 11 (ticket T259; owner decision D11: measurement only).

One yldot family's residual at its reference state, evaluated three times in fresh processes:

- ``old``: an old release's own build (``--old-python``, the interpreter of a venv with that tag installed),
- ``tip``: the installed build (this interpreter), plain,
- ``restored``: the installed build after ``restore_version(<tag>)`` before the deck and ``finish_restore()`` after it.

Each run follows the yldot harness's intake configuration (``tests/yldot/harness/state.py`` ``intake``): the deck
from the family directory, ``allocate`` (``finish_restore`` in the restored run), ``hdf5_restore`` of
``reference_state.h5``, ``restart = 1``, ``issfon = 1``, ``ftol = 1e50``, ``dtreal = 1e20``, one ``exmain``, then one
``pandf(-1, -1, neq, 0, yl, yldot)``. The rows are grouped by equation block from the index arrays (``idxn``, ``idxu``,
``idxte``, ``idxti``, ``idxg``, ``idxtg``, ``idxphi``; species by the last index), and each pair of runs is compared
per block as max |sfscal*(yldot_a - yldot_b)| next to max |sfscal*yldot_a|. The restore's ``behaviour-changed``
entries are listed with it: the code changes no input restores, which the difference is expected to come from.
Informational: no agreement is promised (epic 9).

Run from the repository root with the installed build's interpreter, e.g.::

    python tests/compat/measure_cross_version.py --old-python ../uedge-wt/data/T159-B4/venv-v8.1.1-patch.0/bin/python \\
        --tag v8.1.1-patch.0 --family d_only --json /tmp/measure.json

Not a pytest test (it needs an old tag's build); pytest does not collect it (no ``test_`` prefix).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
IDX = ("idxn", "idxu", "idxte", "idxti", "idxg", "idxtg", "idxphi")

CHILD = r'''
import json, os, sys
family, out_path, tag = sys.argv[1], sys.argv[2], sys.argv[3]
sys.argv = sys.argv[:1] + ["--dummy"]
import urllib.request
def _offline(*a, **k):
    raise OSError("offline")
urllib.request.urlopen = _offline
import numpy as np
import uedge
from uedge import bbb, com
from uedge.hdf5 import hdf5_restore
rep = None
if tag:
    from uedge.compat import restore_version, finish_restore
    rep = restore_version(tag, quiet=True)
os.chdir(family)
src = open("input.py").read()
exec(compile(src, os.path.join(family, "input.py"), "exec"), {"__name__": "__family_input__"})
if tag:
    rep2 = finish_restore(quiet=True)
else:
    bbb.allocate()
hdf5_restore("reference_state.h5")
bbb.restart = 1
bbb.issfon = 1
bbb.ftol = 1e50
bbb.dtreal = 1e20
bbb.exmain()
neq = int(bbb.neq)
bbb.yl[neq] = -1.0
bbb.yl[neq + 1] = 0.0
bbb.pandf(-1, -1, neq, 0.0, bbb.yl, bbb.yldot)
ver = np.asarray(bbb.uedge_ver).ravel()[0]
out = {"neq": neq, "yldot": bbb.yldot[:neq].tolist(), "sfscal": bbb.sfscal[:neq].tolist(),
       "uedge_ver": (ver.decode() if isinstance(ver, bytes) else str(ver)).strip(),
       "idx": {n: np.asarray(getattr(bbb, n)).tolist() for n in %r if n in bbb.varlist()}}
if rep is not None:
    out["report"] = str(rep)
    out["report2"] = str(rep2)
    out["behaviour_changed"] = [[m.ids, m.text] for m in rep.info if m.kind == "behaviour-changed"]
    out["set"] = {n: v for n, v in rep.set.items()}
with open(out_path, "w") as f:
    json.dump(out, f)
''' % (IDX,)


def run(python, family, tag, work, name):
    """One evaluation in a fresh child of `python`; returns its result dict."""
    script = os.path.join(work, "child.py")
    with open(script, "w") as f:
        f.write(CHILD)
    out = os.path.join(work, name + ".json")
    home = tempfile.mkdtemp(prefix="measure-home-", dir=work)
    env = dict(os.environ)
    env["HOME"] = home
    env["OMP_NUM_THREADS"] = "1"
    env.pop("PYTHONPATH", None)
    p = subprocess.run([python, "-I", script, family, out, tag or ""], cwd=home, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True, timeout=1800)
    with open(os.path.join(work, name + ".log"), "w") as f:
        f.write(p.stdout)
    if p.returncode != 0 or not os.path.exists(out):
        raise Exception("%s run failed (exit %d):\n%s" % (name, p.returncode, "\n".join(p.stdout.splitlines()[-30:])))
    with open(out) as f:
        return json.load(f)


def blocks(res):
    """{label: [row, ...]} from the index arrays (0-based rows; the label names the variable and species)."""
    import numpy as np
    out = {}
    for name, arr in res["idx"].items():
        a = np.asarray(arr)
        if a.ndim == 3:
            for s in range(a.shape[2]):
                rows = sorted(int(x) - 1 for x in a[:, :, s].ravel() if 0 < int(x) <= res["neq"])
                if rows:
                    out["%s[%d]" % (name[3:], s)] = rows
        else:
            rows = sorted(int(x) - 1 for x in a.ravel() if 0 < int(x) <= res["neq"])
            if rows:
                out[name[3:]] = rows
    return out


def compare(a, b, labels):
    import numpy as np
    ya, yb = np.asarray(a["yldot"]) * np.asarray(a["sfscal"]), np.asarray(b["yldot"]) * np.asarray(b["sfscal"])
    rows = {}
    for label, idx in labels.items():
        d = np.abs(ya[idx] - yb[idx])
        rows[label] = {"rows": len(idx), "max_abs_diff": float(d.max()), "max_abs_a": float(np.abs(ya[idx]).max()),
                       "max_abs_b": float(np.abs(yb[idx]).max()), "differing_rows": int((d > 0).sum())}
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--old-python", required=True, help="interpreter of a venv with the old tag's build")
    ap.add_argument("--tag", default="v8.1.1-patch.0", help="the old build's tag (a compat snapshot name)")
    ap.add_argument("--family", default="d_only", help="yldot family under tests/yldot/families")
    ap.add_argument("--json", help="write the results here")
    ap.add_argument("--keep", help="keep the children's files in this directory")
    a = ap.parse_args(argv)
    family = os.path.join(ROOT, "tests", "yldot", "families", a.family)
    work = a.keep or tempfile.mkdtemp(prefix="measure-")
    os.makedirs(work, exist_ok=True)
    try:
        res = {"old": run(a.old_python, family, None, work, "old"),
               "tip": run(sys.executable, family, None, work, "tip"),
               "restored": run(sys.executable, family, a.tag, work, "restored")}
    finally:
        if not a.keep:
            shutil.rmtree(work, ignore_errors=True)
    if not (res["old"]["neq"] == res["tip"]["neq"] == res["restored"]["neq"]):
        raise Exception("neq differs: %s" % {k: v["neq"] for k, v in res.items()})
    labels = blocks(res["tip"])
    out = {"family": a.family, "tag": a.tag, "neq": res["tip"]["neq"],
           "uedge_ver": {k: v["uedge_ver"] for k, v in res.items()},
           "restored_vs_old": compare(res["restored"], res["old"], labels),
           "tip_vs_old": compare(res["tip"], res["old"], labels),
           "restored_vs_tip": compare(res["restored"], res["tip"], labels),
           "set": res["restored"]["set"], "behaviour_changed": res["restored"]["behaviour_changed"],
           "report": res["restored"]["report"], "report2": res["restored"]["report2"]}
    if a.json:
        with open(a.json, "w") as f:
            json.dump(out, f, indent=1, sort_keys=True)
    print("%s at its reference state, neq %d; builds %s" % (a.family, out["neq"], out["uedge_ver"]))
    print("restore_version(%r) set: %s" % (a.tag, ", ".join("%s %s -> %s" % (n, v["from"], v["to"])
                                                            for n, v in sorted(out["set"].items())) or "nothing"))
    for key in ("restored_vs_old", "tip_vs_old", "restored_vs_tip"):
        print("\n%s: block, rows, rows that differ, max |sfscal*dyldot|, max |sfscal*yldot| (first, second)" % key)
        for label, r in out[key].items():
            print("  %-8s %5d %5d  %.3e  %.3e %.3e" % (label, r["rows"], r["differing_rows"], r["max_abs_diff"],
                                                     r["max_abs_a"], r["max_abs_b"]))
    print("\nbehaviour-changed entries between %s and the tip:" % a.tag)
    for ids, text in out["behaviour_changed"]:
        print("  %s %s" % (",".join(ids), text[:160]))


if __name__ == "__main__":
    main()
