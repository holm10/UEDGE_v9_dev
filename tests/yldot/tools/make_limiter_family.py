"""Grid and start state of the limiter yldot family limiter_d (tracker T15; owner, 2026-11-29).

Usage (from anywhere):
    python make_limiter_family.py grid <family> [--dthlim 0.01] [--out FILE] [--check]
    python make_limiter_family.py start <family> --out FILE

limiter_d runs d_only's deck on a circular toroidal annulus (bbb.mhdgeo = 2) with the limiter switched on
(com.islimon = 1). The family reads its mesh from the committed gridue (bbb.gengrid = 0): the grid generator is to
leave UEDGE (owner, 2026-11-29), and torancomp writes 'gridue' into the working directory on every run
(grd/grdcomp.m:542). So:

grid   runs the family's input.py with its one `bbb.gengrid = 0` line set to 1, so torangrd/torancomp
       (grd/grdcomp.m:413-545) build the annulus from the deck's nxcore, nycore, nysol and the Torannulus
       inputs (grd.dthlim from --dthlim, the others at their grd.v defaults, printed), with the two dthlim-wide
       limiter cells at ix = nxcore(1,1) and nxcore(1,1)+1. It writes the gridue torancomp produced to FILE
       (default: the family's gridue) and prints its SHA-256; --check writes nothing and exits 1 when the
       generated file differs from the family's. The text format is the generator's (%23.15E), so the gridue
       route reproduces the generator's metrics to about 1e-11 (T15 planning probe p13b); a --check on another
       platform may differ in the last digit (presumed: libm cos/sin; not probed).
start  runs the family's input.py at UEDGE's own initial profiles (bbb.restart = 0) and saves that state with
       hdf5_save, as the --source of make_base_state.py make. One exmain with ftol 1e50 and issfon 0: no
       Newton step. The state is not relaxed and not converged, on purpose: the suite evaluates yldot at
       fixed states (tests/yldot/harness/state.py:16) and no limiter time step converges (T249).

Every UEDGE run is a fresh child process with the family directory as cwd (its input.py reads the rate files
through ../../data), HOME in an empty temporary directory, UEDGE_BANNER=0 and one thread. The grid child makes
the deck's relative rate paths absolute and runs exmain in a temporary directory, so the family's gridue is
never overwritten. Exit codes: 0 ok, 1 --check found a difference, 2 usage or evaluation error.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FAMILIES = Path(__file__).resolve().parent.parent / "families"
GENGRID_LINE = re.compile(r"^bbb\.gengrid\s*=\s*0\b", re.M)
PATH_INPUTS = (("aph", "aphdir"), ("api", "apidir"), ("com", "coronalimpfname"))  # what input.py reads by path
TORANNULUS = ("acore", "rm0", "edgewid", "dthlim", "bpol0", "btor0", "ibpmodel")


class Stop(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- deck rules (pure, unit-tested)


def generator_deck(text):
    """input.py with its one `bbb.gengrid = 0` line set to 1. Refuses zero or several such lines."""
    hits = GENGRID_LINE.findall(text)
    if len(hits) != 1:
        raise Stop(2, "input.py must hold exactly one `bbb.gengrid = 0` line, found {}".format(len(hits)))
    return GENGRID_LINE.sub("bbb.gengrid = 1", text)


def absolute(value, family):
    """A deck path made absolute against the family directory; an absolute path stays as it is."""
    value = value.strip()
    return value if os.path.isabs(value) else os.path.normpath(os.path.join(str(family), value))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------------------------------------------------------------- child


def worker(job):
    family = Path.cwd()
    if (family / ".uedgerc.py").exists():
        raise Stop(2, "refused: {} holds .uedgerc.py".format(family))
    text = (family / "input.py").read_text()
    if job["mode"] == "grid":
        text = generator_deck(text)
    exec(compile(text, "input.py", "exec"), {"__name__": "__family_input__"})
    from uedge import bbb, com, grd, aph, api
    com.iprint = 0
    pkgs = {"aph": aph, "api": api, "com": com}
    if job["mode"] == "grid":
        for pkg, name in PATH_INPUTS:
            raw = getattr(pkgs[pkg], name)
            raw = raw.tobytes().decode() if hasattr(raw, "tobytes") else str(raw)
            setattr(pkgs[pkg], name, absolute(raw.rstrip("\x00 "), family))
        grd.dthlim = job["dthlim"]
        os.chdir(job["tmp"])
    bbb.restart = 0
    bbb.issfon, bbb.ftol, bbb.dtreal = 0, 1e50, 1e20
    bbb.exmain()
    rep = {"neq": int(bbb.neq), "nx": int(com.nx), "ny": int(com.ny), "ix_lim": int(com.ix_lim),
           "iy_lims": int(com.iy_lims)}
    if job["mode"] == "grid":
        rep["torannulus"] = {n: float(getattr(grd, n)) for n in TORANNULUS}
    else:
        from uedge.hdf5 import hdf5_save
        hdf5_save(job["out"])
    Path(job["report"]).write_text(json.dumps(rep))
    return 0


def run_child(family, job):
    with tempfile.TemporaryDirectory(prefix="yldot-home-") as home, \
            tempfile.TemporaryDirectory(prefix="yldot-out-") as tmp:
        job = dict(job, tmp=tmp, report=os.path.join(tmp, "report.json"))
        env = dict(os.environ, HOME=home, UEDGE_BANNER="0", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_worker", json.dumps(job)],
                              cwd=family, env=env, capture_output=True, text=True)
        if proc.returncode != 0:
            tail = "\n".join((proc.stdout + proc.stderr).splitlines()[-20:])
            raise Stop(2, "child exit {} in {}:\n{}".format(proc.returncode, family.name, tail))
        rep = json.loads(Path(job["report"]).read_text())
        if job["mode"] == "grid":
            made = Path(tmp) / "gridue"
            if not made.is_file():
                raise Stop(2, "the generator wrote no gridue")
            rep["gridue"] = made.read_bytes()
        return rep


def family_dir(name):
    d = FAMILIES / name
    if not (d / "input.py").is_file():
        raise Stop(2, "no family {} ({} has no input.py)".format(name, d))
    return d


def cmd_grid(args):
    d = family_dir(args.family)
    rep = run_child(d, {"mode": "grid", "dthlim": args.dthlim})
    data = rep.pop("gridue")
    rep["sha256"] = hashlib.sha256(data).hexdigest()
    target = Path(args.out).resolve() if args.out else d / "gridue"
    if args.check:
        same = target.is_file() and target.read_bytes() == data
        rep.update(checked=str(target), same=same)
        print(json.dumps(rep, indent=1))
        return 0 if same else 1
    target.write_bytes(data)
    rep["written"] = str(target)
    print(json.dumps(rep, indent=1))
    return 0


def cmd_start(args):
    d = family_dir(args.family)
    out = Path(args.out).resolve()
    rep = run_child(d, {"mode": "start", "out": str(out)})
    rep.update(written=str(out), sha256=sha256(out))
    print(json.dumps(rep, indent=1))
    return 0


def main(argv):
    try:
        if argv[:1] == ["_worker"]:
            return worker(json.loads(argv[1]))
        p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
        sub = p.add_subparsers(dest="cmd", required=True)
        g = sub.add_parser("grid")
        g.add_argument("family")
        g.add_argument("--dthlim", type=float, default=0.01, help="limiter cell width [rad] (owner, 2026-11-29)")
        g.add_argument("--out", default=None)
        g.add_argument("--check", action="store_true")
        s = sub.add_parser("start")
        s.add_argument("family")
        s.add_argument("--out", required=True)
        args = p.parse_args(argv)
        return {"grid": cmd_grid, "start": cmd_start}[args.cmd](args)
    except Stop as e:
        print(str(e), file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
