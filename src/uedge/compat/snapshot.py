"""Defaults snapshot of a UEDGE build: every tracked variable's value and each package's Python-callable routines.

The dump always runs in a fresh child process (epic T159 7.1): ``HOME`` and the working directory are a new empty
directory, so no ``.uedgerc.py`` runs at ``import uedge``, and the Python-level defaults that ``src/uedge/__init__.py``
sets are included. Scalars and static arrays are read right after the import; dynamic arrays after the reference
allocation (``REF``, then ``bbb.allocate()``). The tracked set is every variable of the ten packages minus the
excluded classes of ``data/exclusions.json``.

Library use (any interpreter with ``uedge.compat``; the child may be another build's interpreter, which needs only
numpy and its own ``uedge``)::

    from uedge.compat import snapshot
    doc = snapshot.take("dev.json")                                # this build
    doc = snapshot.take("8.0.0rc1.json", python="/venvs/8.0.0rc1/bin/python", tag="8.0.0rc1", commit="d9b3604d")

Command line, from the repository root (regenerates dev.json from this tree's exclusions.json, keeping its entries
list)::

    python src/uedge/compat/snapshot.py --out src/uedge/compat/data/snapshots/dev.json \\
        --entries-from src/uedge/compat/data/snapshots/dev.json

Run by path, the parent imports no uedge: only the child does. ``import uedge.compat`` and
``python -m uedge.compat.snapshot`` run ``uedge/__init__.py`` in the parent (the Fortran packages, ``.uedgerc.py``,
the PyPI check), which does not reach the dump. Module level imports the standard library only, and the file stays
Python 3.8-compatible: the child may be an old build's interpreter.
"""
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile

# The reference allocation (owner, T253 Q1): the tip's own defaults of the setup inputs, set explicitly so that every
# tag allocates the same problem: a slab (mhdgeo = -1, gengrid = 1, no grid file) with nx = 6, ny = 2, one ion and one
# gas species (com_set_dims, com/comutil.m:13-26; bbb/odesetup.m:129-150).
# (package, name, index or None, value); an index is a tuple of ints and slices.
REF = (
    ("com", "nxleg", (0, slice(None)), [0, 2]),
    ("com", "nxcore", (0, slice(None)), [0, 4]),
    ("com", "nycore", (0,), 0),
    ("com", "nysol", (0,), 2),
    ("com", "nyout", (0,), 0),
    ("com", "nxomit", None, 0),
    ("com", "nyomitmx", None, 0),
    ("com", "geometry", None, "snull"),
    ("com", "nhsp", None, 1),
    ("com", "ngsp", None, 1),
    ("com", "nzsp", (slice(None),), 0),
    ("bbb", "isimpon", None, 0),
    ("bbb", "mhdgeo", None, -1),
    ("bbb", "gengrid", None, 1),
    ("bbb", "newgeo", None, 1),
    ("bbb", "svrpkg", None, "nksol"),
)
TAIL_LINES = 30


def _schema():
    """schema.py, next to this file: by relative import in the package, by path when run as a script."""
    if __package__:
        from . import schema
        return schema
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.py")
    spec = importlib.util.spec_from_file_location("uedge_compat_schema", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------------------------------------------------
# The child: runs in a fresh interpreter, imports uedge, reads the variables

def _enc_scalar(x):
    import numpy as np
    if isinstance(x, (bytes, np.bytes_)):
        return bytes(x).rstrip(b" \x00").decode("latin-1")
    if isinstance(x, str):
        return x.rstrip(" \x00")
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        f = float(x)
        if f != f:
            return "nan"
        if f in (float("inf"), float("-inf")):
            return "inf" if f > 0 else "-inf"
        return f
    if isinstance(x, (complex, np.complexfloating)):
        return [_enc_scalar(x.real), _enc_scalar(x.imag)]
    return repr(x)


def _enc(v):
    """A value as JSON: scalars as numbers or strings; arrays as {shape, fill} if uniform, else {shape, data} with
    the elements in Fortran order."""
    import numpy as np
    if isinstance(v, np.ndarray):
        if v.ndim == 0:
            return _enc_scalar(v[()])
        flat = [_enc_scalar(x) for x in v.ravel(order="F")]
        out = {"shape": [int(n) for n in v.shape]}
        if flat and all(x == flat[0] for x in flat):
            out["fill"] = flat[0]
        else:
            out["data"] = flat
        return out
    return _enc_scalar(v)


def _read(mod, name):
    if mod.isdynamic(name) and not mod.allocated(name):
        return {"unreadable": "unallocated"}
    try:
        return {"value": _enc(getattr(mod, name))}
    except Exception as e:  # noqa: BLE001 - recorded, never dropped (epic 7.1)
        return {"unreadable": "%s: %s" % (type(e).__name__, e)}


def _apply_ref(mods):
    done = []
    for pkg, name, idx, val in REF:
        mod = mods.get(pkg)
        if mod is None or name not in mod.varlist():
            done.append([pkg, name, _idx_text(idx), "absent"])
            continue
        if idx is None:
            setattr(mod, name, val)
        else:
            getattr(mod, name)[idx] = val
        done.append([pkg, name, _idx_text(idx), _enc(val) if not isinstance(val, list) else val])
    return done


def _idx_text(idx):
    if idx is None:
        return None
    return ",".join(":" if isinstance(i, slice) else str(i) for i in idx)


def _build_info(uedge):
    """The build's own record (setup.py writes _build_info.json into the wheel); {"kind": "unknown"} without one
    (editable installs, builds before AIUE-181): the caller then passes what it knows, take(build=...)."""
    p = os.path.join(os.path.dirname(os.path.abspath(uedge.__file__)), "_build_info.json")
    try:
        with open(p) as f:
            info = json.load(f)
    except (OSError, ValueError):
        return {"kind": "unknown"}
    opts = info.get("options") or {}
    return {"kind": "serial" if opts.get("serial") else "openmp",
            "fcompiler": info.get("fcompiler"), "fcompiler_version": info.get("fcompiler_version"),
            "options": opts}


def _uedge_version(uedge):
    """UEDGE's own version string, the one saves record as bbb.uedge_ver (8.1.0-beta.0 for v8.1.0-patch.0): the
    package's VERSION file, else its __version__.py, else the distribution's (normalised) version. Not
    uedge.__version__, which 8.0.0rc1 sets to 'unknown' when its PyPI check fails."""
    import re
    pkg = os.path.dirname(os.path.abspath(uedge.__file__))
    try:
        with open(os.path.join(pkg, "VERSION")) as f:
            return f.read().strip()
    except OSError:
        pass
    try:
        with open(os.path.join(pkg, "__version__.py")) as f:
            m = re.search(r"""__version__\s*=\s*['"]([^'"]+)['"]""", f.read())
        if m:
            return m.group(1)
    except OSError:
        pass
    try:
        import importlib.metadata
        return importlib.metadata.version("uedge")
    except Exception:  # noqa: BLE001
        return None


def collect(excluded_names):
    """Dump this process's build. Call only in a fresh process before anything imported uedge (child())."""
    import numpy
    import uedge
    try:
        import Forthon
        fv = getattr(Forthon, "__version__", None)
    except Exception:  # noqa: BLE001
        fv = None
    schema = _schema()
    mods, absent = {}, []
    for p in schema.PACKAGES:
        m = getattr(uedge, p, None)
        if m is None:
            absent.append(p)
        else:
            mods[p] = m
    # Forthon's own package methods (varlist, getgroup, allocated, ...) are listed by getfunctions() of every package
    # next to its routines: they are the names common to all packages (31 with Forthon 0.10.10; no UEDGE routine is
    # in all ten packages), taken from the running Forthon and recorded
    funcs = {p: set(m.getfunctions()) for p, m in mods.items()}
    forthon_methods = set.intersection(*funcs.values()) if len(funcs) > 1 else set()
    packages, variables, exposed = {}, {}, 0
    dynamic = []
    for p, mod in mods.items():
        packages[p] = {"routines": sorted(funcs[p] - forthon_methods)}
        for name in mod.varlist():
            exposed += 1
            full = "%s.%s" % (p, name)
            if full in excluded_names:
                continue
            group = mod.getgroup(name)
            e = {"group": group, "type": mod.getvartype(name), "dynamic": bool(mod.isdynamic(name)),
                 "attrs": sorted(set(mod.getvarattr(name).split()) - {group})}
            if e["dynamic"]:
                dynamic.append((full, p, name))
            else:
                e.update(_read(mod, name))
            variables[full] = e
    ref = _apply_ref(mods)
    mods["bbb"].allocate()
    for full, p, name in dynamic:
        variables[full].update(_read(mods[p], name))
    nun = sum(1 for e in variables.values() if "unreadable" in e)
    return {
        "schema": schema.SCHEMA_VERSION,
        "kind": "snapshot",
        "uedge_version": _uedge_version(uedge),
        "build": _build_info(uedge),
        "versions": {"python": platform.python_version(), "numpy": numpy.__version__, "forthon": fv},
        "platform": {"system": platform.system(), "machine": platform.machine()},
        "reference_allocation": ref,
        "packages": packages,
        "packages_absent": absent,
        "forthon_methods": sorted(forthon_methods),
        "counts": {"exposed": exposed, "excluded": exposed - len(variables), "tracked": len(variables),
                   "unreadable": nun},
        "variables": variables,
    }


def child(out_path, exclusions_path):
    """Entry point of the fresh process (run as a script with -I): isolate, import, dump to out_path."""
    scratch = tempfile.mkdtemp(prefix="uedge-snapshot-")
    os.environ["HOME"] = scratch  # import uedge runs ~/.uedgerc.py if present ...
    os.chdir(scratch)  # ... or ./.uedgerc.py
    sys.argv = sys.argv[:1] + ["--dummy"]  # Forthon parses argv at import (uedge-gotchas.md)
    import urllib.request

    def _no_network(*args, **kwargs):  # the PyPI version check at import (src/uedge/__init__.py) fails at once
        raise OSError("network disabled while taking a snapshot")
    urllib.request.urlopen = _no_network
    try:
        with open(exclusions_path) as f:
            ex = json.load(f)
        names = {n for members in ex["classes"].values() for n in members}
        doc = collect(names)
        with open(out_path, "w") as f:
            json.dump(doc, f, sort_keys=True, allow_nan=False)
    finally:
        os.chdir(os.path.dirname(os.path.abspath(out_path)))
        shutil.rmtree(scratch, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------------------------
# The parent: starts the child, adds the identity, validates, writes

def take(out=None, python=None, exclusions=None, tag=None, commit=None, entries=(), build=None, timeout=600):
    """Snapshot of the build that `python` imports (default: this interpreter's), taken in a fresh process.

    tag and commit name a release tag's build (both, or neither for dev.json); entries is the change-log id list;
    build overrides fields of the recorded build block (e.g. for an old tag without _build_info.json). Writes the
    canonical text to `out` when given and returns the document. Raises Exception when the child fails or the
    document does not validate.
    """
    schema = _schema()
    if (tag is None) != (commit is None):
        raise Exception("a tag snapshot needs both tag and commit; dev.json neither")
    exclusions = os.path.abspath(exclusions or schema.data_path("exclusions.json"))
    work = tempfile.mkdtemp(prefix="uedge-snapshot-parent-")
    try:
        raw = os.path.join(work, "raw.json")
        env = dict(os.environ)
        env["HOME"] = work
        env["OMP_NUM_THREADS"] = "1"
        env.pop("PYTHONPATH", None)
        # A path to the interpreter is made absolute (the child runs in `work`); a bare name is looked up on PATH
        python = python or sys.executable
        if os.sep in python:
            python = os.path.abspath(python)
        cmd = [python, "-I", os.path.abspath(__file__), "--child", raw, exclusions]
        r = subprocess.run(cmd, cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout, universal_newlines=True)
        if r.returncode != 0 or not os.path.exists(raw):
            tail = "\n".join(r.stdout.splitlines()[-TAIL_LINES:])
            raise Exception("snapshot child failed (exit %d): %s\n%s" % (r.returncode, " ".join(cmd), tail))
        doc = schema.load(raw)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if tag is None:
        doc.pop("uedge_version", None)
    else:
        doc["tag"], doc["commit"] = tag, commit
    doc["entries"] = list(entries)
    doc["exclusions_sha256"] = schema.sha256_file(exclusions)
    if build:
        doc["build"].update(build)
    schema.validate_snapshot(doc, dev=tag is None)
    if out:
        with open(out, "w") as f:
            f.write(schema.dumps(doc))
    return doc


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m uedge.compat.snapshot", description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True, help="the snapshot file to write")
    ap.add_argument("--python", help="interpreter of the build to dump (default: this one)")
    ap.add_argument("--exclusions", help="exclusions.json (default: data/exclusions.json next to this file)")
    ap.add_argument("--tag", help="release tag (with --commit); omit both for dev.json")
    ap.add_argument("--commit", help="the tag's commit")
    ap.add_argument("--entries-from", help="copy the entries list of this snapshot (dev.json: its own path)")
    a = ap.parse_args(argv)
    entries = ()
    if a.entries_from:
        entries = _schema().load(a.entries_from).get("entries", [])
    doc = take(a.out, python=a.python, exclusions=a.exclusions, tag=a.tag, commit=a.commit, entries=entries)
    c = doc["counts"]
    print("wrote %s: %d tracked of %d exposed, %d unreadable" % (a.out, c["tracked"], c["exposed"], c["unreadable"]))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3])
    else:
        main()
