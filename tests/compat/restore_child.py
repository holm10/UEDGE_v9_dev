"""Child process of tests/compat/test_restore_deck.py (T257): one deck run in a fresh interpreter of the installed build.

    python -I restore_child.py <mode> <spec.json> <out.json>

spec: {"deck": path, "cwd": dir, "tag": tag or null, "data": {"t", "r", "changes", optional "exclusions": paths} or null,
"extra": python source run after finish_restore (synthetic checks)}. Modes:

- ``engine``: restore_version(T) -> deck -> bbb.allocate() -> finish_restore() -> dump
- ``oracle``: S_T of epic 11, without the engine: T's scalars and static arrays straight from the snapshot JSON, and
  each tracked name T lacks at the neutral value of its latest ``added`` entry in changes.json -> deck -> allocate ->
  dump
- ``plain``: S_R: deck -> allocate -> dump

The dump holds every readable variable of the ten packages (``snapshot._enc``), and in engine mode the two reports.
"""
import json
import os
import sys
import tempfile


def main():
    mode, spec_path, out_path = sys.argv[1:4]
    with open(spec_path) as f:
        spec = json.load(f)
    home = tempfile.mkdtemp(prefix="uedge-restore-child-")
    os.environ["HOME"] = home
    sys.argv = sys.argv[:1] + ["--dummy"]  # Forthon parses argv at import
    import urllib.request

    def _offline(*a, **k):
        raise OSError("offline")
    urllib.request.urlopen = _offline
    os.chdir(home)
    import numpy as np  # noqa: F401
    import uedge  # noqa: F401
    from uedge import bbb
    from uedge.compat import restore, schema, snapshot

    data = spec.get("data")
    loaded = None
    if data:
        loaded = (schema.load(data["changes"]), schema.load(data.get("exclusions") or schema.data_path("exclusions.json")),
                  schema.load(data["r"]))
    t_doc = schema.load(data["t"]) if data else schema.load(schema.data_path("snapshots", spec["tag"] + ".json"))
    out = {}
    if mode == "engine":
        target = t_doc if data else spec["tag"]
        rep1 = restore.restore_version(target, quiet=True, _data=loaded)
    elif mode == "oracle":
        changes = loaded[0] if data else schema.load(schema.data_path("changes.json"))
        r_doc = loaded[2] if data else schema.load(schema.data_path("snapshots", "dev.json"))
        load_t(t_doc, r_doc, changes)
    os.chdir(spec["cwd"])
    with open(spec["deck"]) as f:
        src = f.read()
    exec(compile(src, spec["deck"], "exec"), {"__name__": "__deck__"})
    bbb.allocate()
    if mode == "engine":
        rep2 = restore.finish_restore(quiet=True)
        out["reports"] = [report_dict(rep1), report_dict(rep2)]
    if spec.get("extra"):
        scope = {"out": out}
        exec(spec["extra"], scope)
    out["dump"] = dump(snapshot)
    with open(out_path, "w") as f:
        json.dump(out, f, sort_keys=True, allow_nan=False)


def report_dict(rep):
    return {"set": {n: dict(v) for n, v in rep.set.items()}, "pending": rep.pending, "deck": rep.deck,
            "neutral": rep.neutral, "unaccounted": rep.unaccounted, "unused": rep.unused,
            "warnings": [str(m) for m in rep.warnings], "info": [str(m) for m in rep.info],
            "messages": [str(m) for m in rep.messages], "text": str(rep)}


def load_t(t_doc, r_doc, changes):
    """The oracle's load: plain numpy assignments, no engine code."""
    import numpy as np
    import uedge
    tv, rv = t_doc["variables"], r_doc["variables"]
    added = {}
    for e in changes["entries"]:
        if e["kind"] == "added" and "var" in e:
            added[e["var"]] = e
    for name, re_ in sorted(rv.items()):
        if re_["dynamic"]:
            continue
        if name in tv:
            if "value" not in tv[name]:
                continue
            value = tv[name]["value"]
        elif name in added:
            value = added[name]["neutral"]
        else:
            continue
        pkg, var = name.split(".", 1)
        mod = getattr(uedge, pkg)
        cur = getattr(mod, var)
        if isinstance(value, dict):
            n = 1
            for d in value["shape"]:
                n *= d
            flat = [value["fill"]] * n if "fill" in value else value["data"]
            if isinstance(cur, np.ndarray) and cur.dtype.kind in "SU":
                if list(cur.shape) == value["shape"]:
                    setattr(mod, var, np.array(flat, dtype=object).reshape(value["shape"], order="F").tolist())
                continue
            flat = [float(x) if x in ("nan", "inf", "-inf") else (complex(*x) if isinstance(x, list) else x)
                    for x in flat]
            arr = np.array(flat).reshape(value["shape"], order="F")
            if isinstance(cur, np.ndarray) and cur.ndim and list(cur.shape) != value["shape"]:
                if "fill" in value:
                    cur[...] = value["fill"]
                continue
            cur[...] = arr
        else:
            if isinstance(value, list):  # a complex [re, im]
                value = complex(*value)
            elif value in ("nan", "inf", "-inf") and "character" not in re_["type"]:
                value = float(value)
            if isinstance(cur, np.ndarray) and cur.ndim:
                cur[...] = value
            else:
                setattr(mod, var, value)


def dump(snapshot):
    import uedge
    from uedge.compat import schema
    out = {}
    for p in schema.PACKAGES:
        mod = getattr(uedge, p, None)
        if mod is None:
            continue
        for name in mod.varlist():
            r = snapshot._read(mod, name)
            if "value" in r:
                out["%s.%s" % (p, name)] = r["value"]
    return out


if __name__ == "__main__":
    main()
