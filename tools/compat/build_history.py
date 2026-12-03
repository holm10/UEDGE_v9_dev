"""Build UEDGE's v8/v9 release tags and write their defaults snapshots (epic T159 7.1, ticket T255).

Each tag is built from ``git archive <tag>`` in a fresh container of the Linux image that made ``dev.json``
(``yldot-linux:24.04``, serial, the image's own Forthon/numpy/setuptools pinned into a venv per tag), then dumped
with this tree's ``src/uedge/compat/snapshot.py`` (``take(python=<the tag's venv>, tag=..., commit=...)``), keeping
the ``entries`` list of the committed ``<tag>.json`` (``seed_changes.py`` writes it). A tag
that does not build or dump is recorded as ``build-failed`` with its log tail, and the run goes on.

Usage, from the repository root (the host needs git, docker and Python >= 3.8)::

    python3 tools/compat/build_history.py --work ../uedge-wt/data/<KEY>/history     # all 20 tags, 4 at a time
    python3 tools/compat/build_history.py --work W --dump-only  # re-dump the kept builds (after exclusions change)
    python3 tools/compat/build_history.py --work W2 --tags 8.0.3 --out-dir '' \
        --compare src/uedge/compat/data/snapshots               # rebuild one tag elsewhere and compare

After any change to ``exclusions.json`` (a ``reclassified`` change-log entry, epic 7.4) all 20 tag snapshots are
re-dumped (owner, T256): ``tests/compat/test_history.py`` requires every tag snapshot's ``exclusions_sha256`` to equal
the committed file's. ``--dump-only`` re-dumps the kept builds of a ``--work`` directory; without them, rebuild.

The work directory (``--work``, outside the tree) keeps per tag: ``src.tar``, ``inside.sh``, the
venv with the build, ``build.log``, ``names.json`` (every name the build exposes, for the classification of names
that only old builds have), ``snapshot.json`` and ``status.json``.
"""
import argparse
import concurrent.futures
import json
import os
import subprocess
import sys

TAGS = ("8.0.0rc1", "8.0.0rc2", "8.0.0rc3", "8.0.0", "8.0.1", "8.0.2", "8.0.3", "v8.0.4-patch.0", "8.0.4-patch.1",
        "8.0.5-beta.0", "v8.0.5-beta.1", "8.0.5-beta.2", "8.0.5-patch.0", "v8.0.6-beta.2", "v8.1.0-patch.0",
        "v8.1.0-patch.1", "v8.1.1-patch.0", "v8.1.2-beta.0", "v8.1.2-patch.0", "v9.0.0-beta.1")
IMAGE = "yldot-linux:24.04"
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SNAPSHOTS = os.path.join(ROOT, "src", "uedge", "compat", "data", "snapshots")
EXCLUSIONS_IN_TREE = "src/uedge/compat/data/exclusions.json"
SNAPSHOTS_IN_TREE = "src/uedge/compat/data/snapshots"
TAIL_LINES = 40

# Runs in the container: /hist is the tag's work directory, /tree this repository (read-only). MODE build|dump.
INSIDE = r"""#!/bin/bash
set -uo pipefail
MODE=$1
BUILD_OPTION=$2
cd /hist || exit 1
rm -f /hist/inside-status.txt
if [ "$MODE" = build ]; then
  rm -rf /hist/venv /hist/build.log /hist/names.json /hist/snapshot.json
  python3 -m venv /hist/venv || { echo venv > /hist/inside-status.txt; exit 1; }
  grep -iE '^(forthon|numpy|setuptools|h5py)==' /opt/pip-freeze.txt > /hist/pins.txt
  /hist/venv/bin/pip install -q --no-cache-dir -r /hist/pins.txt > /hist/pins.log 2>&1 \
    || { echo pins > /hist/inside-status.txt; exit 1; }
  mkdir -p /work/src && tar -xf /hist/src.tar -C /work/src
  cd /work/src || exit 1
  export PWD=/work/src
  if [ -n "$BUILD_OPTION" ]; then
    PATH=/hist/venv/bin:$PATH /hist/venv/bin/pip install -v --no-build-isolation --no-deps --force-reinstall . \
      "--config-settings=--build-option=$BUILD_OPTION" > /hist/build.log 2>&1
  else
    PATH=/hist/venv/bin:$PATH /hist/venv/bin/pip install -v --no-build-isolation --no-deps --force-reinstall . \
      > /hist/build.log 2>&1
  fi
  [ $? -eq 0 ] || { echo build > /hist/inside-status.txt; exit 1; }
  /hist/venv/bin/pip freeze > /hist/pip-freeze.txt
  cd /hist || exit 1
fi
SITE=$(/hist/venv/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
nm -D --undefined-only "$SITE"/uedge/*.so 2>/dev/null | grep -c ' GOMP_' > /hist/gomp.txt || true
nm -D --undefined-only "$SITE"/uedge/*.so 2>/dev/null | grep -c '_ZGV' > /hist/zgv.txt || true
gfortran --version | head -1 > /hist/gfortran.txt
/opt/venv/bin/python /tree/tools/compat/build_history.py --inside-dump \
  > /hist/dump.log 2>&1 || { echo dump > /hist/inside-status.txt; exit 1; }
echo ok > /hist/inside-status.txt
"""

# Run with the tag's interpreter, -I, in an empty directory: every name the build exposes
NAMES_CHILD = r"""
import json, os, sys, urllib.request
out = sys.argv[1]
sys.argv = sys.argv[:1] + ["--dummy"]
def _off(*a, **k):
    raise OSError("network disabled")
urllib.request.urlopen = _off
import uedge
names = {}
for p in ("com", "aph", "api", "flx", "grd", "bbb", "svr", "ppp", "wdf", "ncl"):
    m = getattr(uedge, p, None)
    if m is None:
        continue
    for n in m.varlist():
        g = m.getgroup(n)
        names["%s.%s" % (p, n)] = {"group": g, "type": m.getvartype(n), "dynamic": bool(m.isdynamic(n)),
                                   "attrs": sorted(set(m.getvarattr(n).split()) - {g})}
with open(out, "w") as f:
    json.dump(names, f, sort_keys=True, indent=0)
"""


def _git(*args):
    return subprocess.run(["git"] + list(args), cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, check=True).stdout


def tag_commit(tag):
    return _git("rev-parse", tag + "^{commit}").strip()


def build_option(tag):
    """--serial for a tag whose setup.py has a serial option (v9.0.0-beta.1 on); older tags build OpenMP only with
    --omp, so they need none (T253 F1)."""
    setup = _git("show", tag + ":setup.py")
    return "--serial" if "'serial'" in setup else ""


def image_id(image):
    r = subprocess.run(["docker", "image", "inspect", image, "--format", "{{.Id}}"], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True)
    if r.returncode != 0:
        raise Exception("docker image %s not found: %s" % (image, r.stdout.strip()))
    return r.stdout.strip()


def _tail(path, n=TAIL_LINES):
    try:
        with open(path, errors="replace") as f:
            return "\n".join(f.read().splitlines()[-n:])
    except OSError:
        return "(no %s)" % os.path.basename(path)


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def run_tag(tag, work, out_dir, image, image_sha, dump_only):
    """Build (unless dump_only) and dump one tag; returns its status dict (also written to <work>/<tag>/status.json)."""
    d = os.path.join(work, tag)
    os.makedirs(d, exist_ok=True)
    commit = tag_commit(tag)
    opt = build_option(tag)
    if not dump_only:
        with open(os.path.join(d, "src.tar"), "wb") as f:
            subprocess.run(["git", "archive", "--format=tar", commit], cwd=ROOT, stdout=f, check=True)
    elif not os.path.isdir(os.path.join(d, "venv")):
        raise Exception("%s: --dump-only needs the kept build in %s" % (tag, d))
    with open(os.path.join(d, "inside.sh"), "w") as f:
        f.write(INSIDE)
    with open(os.path.join(d, "identity.json"), "w") as f:
        json.dump({"tag": tag, "commit": commit, "build_option": opt, "image": image, "image_id": image_sha,
                   "recipe": "pyproject.toml" if _has_pyproject(tag) else "setup.py"}, f, sort_keys=True)
    cmd = ["docker", "run", "--rm", "--platform", "linux/amd64", "-v", "%s:/hist" % d, "-v", "%s:/tree:ro" % ROOT,
           image, "bash", "/hist/inside.sh", "dump" if dump_only else "build", opt]
    with open(os.path.join(d, "docker.log"), "w") as f:
        rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode
    stage = _read(os.path.join(d, "inside-status.txt")) or "docker"
    status = {"tag": tag, "commit": commit}
    snap = os.path.join(d, "snapshot.json")
    if rc == 0 and stage == "ok" and os.path.exists(snap):
        status["status"] = "ok"
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
            with open(snap) as fi, open(os.path.join(out_dir, tag + ".json"), "w") as fo:
                fo.write(fi.read())
    else:
        log = {"venv": "docker.log", "pins": "pins.log", "build": "build.log", "dump": "dump.log"}.get(stage,
                                                                                                         "docker.log")
        status.update(status="build-failed", stage=stage, log=os.path.join(d, log),
                      log_tail=_tail(os.path.join(d, log)))
    with open(os.path.join(d, "status.json"), "w") as f:
        json.dump(status, f, indent=1, sort_keys=True)
    return status


def _has_pyproject(tag):
    return subprocess.run(["git", "cat-file", "-e", tag + ":pyproject.toml"], cwd=ROOT,
                          stderr=subprocess.DEVNULL).returncode == 0


def _load_snapshot_module():
    import importlib.util
    path = os.path.join(ROOT, "src", "uedge", "compat", "snapshot.py")
    spec = importlib.util.spec_from_file_location("uedge_compat_snapshot", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def inside_dump():
    """In the container: the names list, then the snapshot of /hist/venv's build (identity from identity.json)."""
    import tempfile
    with open("/hist/identity.json") as f:
        ident = json.load(f)
    py = "/hist/venv/bin/python"
    scratch = tempfile.mkdtemp(prefix="names-")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env.update(HOME=scratch, OMP_NUM_THREADS="1")
    subprocess.run([py, "-I", "-c", NAMES_CHILD, "/hist/names.json"], cwd=scratch, env=env, check=True)
    gomp = int(_read("/hist/gomp.txt") or -1)
    build = {"kind": "serial" if gomp == 0 else "openmp", "fcompiler": "gfortran",
             "fcompiler_version": _read("/hist/gfortran.txt"),
             "options": {"recipe": ident["recipe"], "build_option": ident["build_option"] or None},
             "image": "%s %s" % (ident["image"], ident["image_id"]),
             "gomp_symbols": gomp, "zgv_symbols": int(_read("/hist/zgv.txt") or -1)}
    snapshot = _load_snapshot_module()
    # the change-log ids come from seed_changes.py: a re-dump keeps the committed snapshot's list
    committed = os.path.join("/tree", SNAPSHOTS_IN_TREE, ident["tag"] + ".json")
    entries = []
    if os.path.exists(committed):
        with open(committed) as f:
            entries = json.load(f).get("entries", [])
    doc = snapshot.take("/hist/snapshot.json", python=py, exclusions=os.path.join("/tree", EXCLUSIONS_IN_TREE),
                        tag=ident["tag"], commit=ident["commit"], entries=entries, build=build)
    c = doc["counts"]
    print("%s: %d tracked of %d exposed, %d unreadable" % (ident["tag"], c["tracked"], c["exposed"], c["unreadable"]))


def compare(tags, work, against):
    bad = 0
    for t in tags:
        a, b = os.path.join(work, t, "snapshot.json"), os.path.join(against, t + ".json")
        same = os.path.exists(a) and os.path.exists(b) and open(a, "rb").read() == open(b, "rb").read()
        print("%-16s %s" % (t, "identical" if same else "DIFFERS"))
        bad += not same
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tags", nargs="+", help="tags to build (default: the 20 of epic 7.1)")
    ap.add_argument("--work", help="work directory for sources, venvs and logs (outside the tree; required)")
    ap.add_argument("--out-dir", default=SNAPSHOTS, help="where <tag>.json goes ('' to write none)")
    ap.add_argument("--image", default=IMAGE)
    ap.add_argument("--jobs", type=int, default=4, help="containers at once")
    ap.add_argument("--dump-only", action="store_true", help="re-dump the builds kept in --work")
    ap.add_argument("--compare", metavar="DIR", help="after the run, byte-compare each snapshot with DIR/<tag>.json")
    ap.add_argument("--inside-dump", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.inside_dump:
        inside_dump()
        return 0
    if not a.work:
        ap.error("--work is required")
    tags = a.tags or list(TAGS)
    unknown = [t for t in tags if t not in TAGS]
    if unknown:
        raise SystemExit("not a selected tag (epic 7.1): %s" % ", ".join(unknown))
    work = os.path.abspath(a.work)
    sha = image_id(a.image)
    out_dir = os.path.abspath(a.out_dir) if a.out_dir else None
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        futs = {ex.submit(run_tag, t, work, out_dir, a.image, sha, a.dump_only): t for t in tags}
        results = {}
        for fu in concurrent.futures.as_completed(futs):
            t = futs[fu]
            try:
                results[t] = fu.result()
            except Exception as e:  # noqa: BLE001 - one tag never stops the run
                results[t] = {"tag": t, "status": "build-failed", "stage": "tool", "log_tail": str(e)}
            print("%-16s %s" % (t, results[t]["status"]), flush=True)
    failed = [t for t in tags if results[t]["status"] != "ok"]
    print("\n%d of %d tags ok; build-failed: %s" % (len(tags) - len(failed), len(tags), ", ".join(failed) or "none"))
    for t in failed:
        print("\n--- %s (%s) ---\n%s" % (t, results[t].get("stage"), results[t].get("log_tail")))
    with open(os.path.join(work, "summary.json"), "w") as f:
        json.dump(results, f, indent=1, sort_keys=True)
    if a.compare:
        return 1 if compare(tags, work, os.path.abspath(a.compare)) or failed else 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
