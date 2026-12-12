#!/usr/bin/env python3
"""Stencil reach of the pandf terms, from their REACH declarations (T481 C0; interface-layer.md § 6).

  reach.py [--root DIR] [--out DIR] [--set name=value ...] [--xlinc 2 --xrinc 1 --yinc 2] [--strict]

Declarations, plain fixed-form comments in the .m sources, right after a routine's header:

  c REACH <out> <- <in> x <lo>:<hi> y <lo>:<hi> [; <in> x <lo>:<hi> y <lo>:<hi>]... [if <switch expression>]
  c STAGE <n> OUT <a>,<b> IN <c>,<d>

Offsets are neighbour hops (ixm1/ixp1 in x, iy-1/iy+1 in y) of the input relative to the output element. A
non-local reach is written `x ring`, `x row` or `y column` (§ 6.4) and composes to "non-local".

What it does:
  1. parses every REACH and STAGE line and every subroutine's dummy list and intent declarations in bbb/*.m;
  2. lint:
     L1 every intent(in) real grid-array dummy (rank >= 2) of a routine that carries REACH lines appears as an
        input of one of them;
     L2 a textual scan of the body: the offsets at which each declared input is indexed (ix, ixp1/ixm1 and the
        locals assigned from them; iy, iy+-k and iyp1/iym1-style locals) lie inside the declared box (reported, not
        proven);
     L3 every `call <name>(...)` in bbb/*.m and ppp/*.F90 to a routine defined in bbb/*.m passes as many arguments
        as the routine has dummies (no explicit interfaces in fixed-form MPPL, § 10.2);
     L4 an actual argument passed to an intent(inout) or intent(out) dummy of a REACH routine is +threadprivate in
        bbb/bbb.v or is not a .v variable (§ 10.6 a);
  3. composes the declarations into the dependency box B(residual <- state) (Minkowski sum along each path, union
     over paths) for the switch values given with --set (an `if` whose names are not all set counts as true);
  4. the window: perturbing a cell changes rows r = c - d for d in B, so xlinc >= max d_x, xrinc >= -min d_x,
     yinc >= max |d_y|; compared with --xlinc/--xrinc/--yinc (bbb.v defaults 2, 1, 2);
  5. writes report.md and sparsity.json (the boxes, the input of T487's colouring) to --out.
Exit 0; with --strict 1 when a lint finding or a window shortfall is reported.
"""
import argparse
import glob
import json
import os
import re
import sys

STATE = ["ni", "up", "te", "ti", "ng", "tg", "phi"]
RESID = ["resco", "resmo", "resee", "resei", "resng", "reseg", "resphi"]
NONLOCAL = {"ring", "row", "column"}


def logical_lines(path):
    """(first line number, text) of each logical fixed-form line, comments dropped, '#' comments cut."""
    out = []
    cur = None
    with open(path, errors="replace") as f:
        for n, raw in enumerate(f, 1):
            line = raw.rstrip("\n")
            if not line.strip():
                continue
            if line[:1] in "cC*!":
                continue
            if "#" in line:
                line = line[:line.index("#")]
            if (len(line) > 5 and "\t" not in line[:6] and line[5] not in " 0" and line[:5].strip() == ""
                    and cur is not None):
                cur[1] += " " + line[6:].strip()
                continue
            if line.lstrip().startswith("&") and cur is not None:
                cur[1] += " " + line.lstrip()[1:].strip()
                continue
            cur = [n, line.strip()]
            out.append(cur)
    # free-form trailing '&'
    merged = []
    for n, t in out:
        if merged and merged[-1][1].endswith("&"):
            merged[-1][1] = merged[-1][1][:-1] + " " + t
        else:
            merged.append([n, t])
    return merged


def parse_box(spec):
    """'x -1:+1 y 0:+1' -> ((lo, hi) or 'ring'..., (lo, hi) or ...)."""
    box = {"x": (0, 0), "y": (0, 0)}
    toks = spec.split()
    i = 0
    while i < len(toks):
        d = toks[i]
        if d in ("x", "y") and i + 1 < len(toks):
            v = toks[i + 1]
            if v in NONLOCAL:
                box[d] = v
            else:
                lo, hi = v.split(":")
                box[d] = (int(lo), int(hi))
            i += 2
        else:
            raise ValueError("bad box '%s'" % spec)
    return box["x"], box["y"]


REACH_RE = re.compile(r"^[cC] REACH\s+(\S+)\s*<-\s*(.*)$")
STAGE_RE = re.compile(r"^[cC] STAGE\s+(\S+)\s+OUT\s+(\S+)\s+IN\s+(\S+)")
SUB_RE = re.compile(r"^\s*(?:recursive\s+)?(?:(?:real|integer|logical)\s+)?(?:subroutine|function)\s+(\w+)\s*"
                    r"(?:\((.*)\))?", re.I)


def parse_sources(root):
    routines = {}
    reach = []
    stages = []
    files = sorted(os.path.join(root, "bbb", f) for f in os.listdir(os.path.join(root, "bbb")) if f.endswith(".m"))
    for path in files:
        rel = os.path.relpath(path, root)
        cur = None
        with open(path, errors="replace") as f:
            raw = f.read().splitlines()
        for n, line in enumerate(raw, 1):
            m = REACH_RE.match(line)
            if m:
                body, cond = m.group(2), None
                if " if " in body:
                    body, cond = body.split(" if ", 1)
                for part in body.split(";"):
                    part = part.strip()
                    if not part:
                        continue
                    name, _, box = part.partition(" ")
                    try:
                        bx, by = parse_box(box)
                    except ValueError as e:
                        reach.append(dict(file=rel, line=n, routine=cur, error=str(e)))
                        continue
                    reach.append(dict(file=rel, line=n, routine=cur, out=m.group(1).lower(), inp=name.lower(),
                                      x=bx, y=by, cond=cond.strip() if cond else None))
                continue
            m = STAGE_RE.match(line)
            if m:
                stages.append(dict(file=rel, line=n, stage=m.group(1), out=m.group(2).lower().split(","),
                                   inp=m.group(3).lower().split(",")))
                continue
            m = SUB_RE.match(line) if line[:1] not in "cC*!" else None
            if m:
                cur = m.group(1).lower()
        for n, t in logical_lines(path):
            m = SUB_RE.match(t)
            if m:
                name = m.group(1).lower()
                args = [a.strip().lower() for a in (m.group(2) or "").split(",") if a.strip()]
                routines[name] = dict(file=rel, line=n, args=args, intent={}, arrays=set(), body=[])
                rcur = routines[name]
                continue
            if re.match(r"^\s*end\s*(subroutine\b.*)?$", t, re.I) and "rcur" in dir():
                pass
            if routines and t:
                rcur = routines[list(routines)[-1]]
                rcur["body"].append((n, t))
                m = re.match(r"^\s*(real|integer|logical)\s*,\s*intent\s*\(\s*(in|out|inout)\s*\)\s*::\s*(.*)$",
                             t, re.I)
                if m:
                    for decl in split_top(m.group(3)):
                        dn = decl.split("(")[0].strip().lower()
                        rcur["intent"][dn] = m.group(2).lower()
                        if "(" in decl and m.group(1).lower() == "real":
                            dims = split_top(decl[decl.index("(") + 1:decl.rindex(")")])
                            if len(dims) >= 2:
                                # L1 asks REACH of real grid arrays: not index lists or per-species vectors
                                # such as mi(1:nisp), which have no stencil (T481 C4)
                                rcur["arrays"].add(dn)
    return routines, reach, stages


def split_top(s):
    out, depth, cur, quote = [], 0, "", None
    for ch in s:
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0 and not quote:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def calls_in(root):
    """(file, line, callee, nargs) for every call in bbb/*.m and ppp/*.F90."""
    res = []
    paths = [os.path.join(root, "bbb", f) for f in os.listdir(os.path.join(root, "bbb")) if f.endswith(".m")]
    paths += [os.path.join(root, "ppp", f) for f in os.listdir(os.path.join(root, "ppp")) if f.endswith(".F90")]
    for p in sorted(paths):
        for n, t in logical_lines(p):
            for m in re.finditer(r"\bcall\s+(\w+)\s*(\((.*))?", t, re.I):
                name = m.group(1).lower()
                if m.group(2) is None:
                    res.append((os.path.relpath(p, root), n, name, 0, []))
                    continue
                s = m.group(3)
                depth, end = 1, None
                for i, ch in enumerate(s):
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        if depth == 0:
                            end = i
                            break
                inner = s[:end] if end is not None else s
                args = [a.strip() for a in split_top(inner)] if inner.strip() else []
                res.append((os.path.relpath(p, root), n, name, len(args), args))
    return res


def threadprivate(root):
    tp, allv = set(), set()
    for v in sorted(glob.glob(os.path.join(root, "*", "*.v"))):
        with open(v, errors="replace") as f:
            for line in f:
                m = re.match(r"^(\w+)", line)
                if m and not line.startswith("*"):
                    nm = m.group(1).lower()
                    allv.add(nm)
                    if "+threadprivate" in line:
                        tp.add(nm)
    return tp, allv


def _call(s, fn):
    """'fn(a,b)' -> [a, b] (top-level split), else None."""
    if not (s.startswith(fn + "(") and s.endswith(")")):
        return None
    inner = s[len(fn) + 1:-1]
    depth = 0
    for ch in inner:
        depth += ch == "("
        depth -= ch == ")"
        if depth < 0:
            return None
    return split_top(inner)


def offsets_x(sub, locals_x):
    """x hops of a subscript relative to ix: ix, ix+-k, a local, ixp1/ixm1 nested to any depth; None if unknown."""
    s = sub.replace(" ", "").lower()
    if s == "ix":
        return 0
    if s in locals_x:
        return locals_x[s]
    m = re.fullmatch(r"ix([+-])(\d+)", s)
    if m:
        return int(m.group(2)) * (1 if m.group(1) == "+" else -1)
    for fn, hop in (("ixp1", 1), ("ixm1", -1)):
        args = _call(s, fn)
        if args and len(args) == 2:
            inner = offsets_x(args[0], locals_x)
            return None if inner is None else inner + hop
    return None


def offsets_y(sub, locals_y):
    s = sub.replace(" ", "").lower()
    if s == "iy":
        return 0
    if s in locals_y:
        return locals_y[s]
    m = re.fullmatch(r"iy([+-])(\d+)", s)
    if m:
        return int(m.group(2)) * (1 if m.group(1) == "+" else -1)
    for fn in ("max", "min"):
        args = _call(s, fn)
        if args and len(args) == 2:
            for x in args:
                v = offsets_y(x, locals_y)
                if v is not None:
                    return v
    return None


def lint_body(r, decl, unresolved=None):
    """L2: offsets at which each declared input is indexed, against its declared box. Flow-sensitive: a local's
    offset is the one of its last assignment above the read. Subscripts it cannot resolve are counted in
    unresolved (routine, line, array, subscripts) and reported, never passed silently (review I1-M2)."""
    locals_x, locals_y = {}, {}
    found = []
    for n, t in r["body"]:
        if re.match(r"^\s*(real|integer|logical|character|double|dimension|type)\b", t, re.I):
            continue    # a declaration: its bounds are not reads
        for name, boxes in decl.items():
            for m in re.finditer(r"\b%s\s*\(" % re.escape(name), t, re.I):
                s = t[m.end():]
                depth, end = 1, None
                for i, ch in enumerate(s):
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        if depth == 0:
                            end = i
                            break
                subs = split_top(s[:end] if end is not None else s)
                if len(subs) < 2:
                    continue
                dx, dy = offsets_x(subs[0], locals_x), offsets_y(subs[1], locals_y)
                if dx is None or dy is None:
                    if unresolved is not None:
                        unresolved.append((r["name"], r["file"], n, name, subs[0].strip(), subs[1].strip()))
                    continue
                ok = any(inside(dx, b[0]) and inside(dy, b[1]) for b in boxes)
                if not ok:
                    found.append("L2 %s %s:%d reads %s at x %+d y %+d outside its REACH" % (
                        r["name"], r["file"], n, name, dx, dy))
        # assignments after the reads of the line (the right-hand side is read first)
        m = re.match(r"^\s*(\w+)\s*=\s*(.+?)\s*$", t)
        if m and "(" not in m.group(1):
            lhs, rhs = m.group(1).lower(), m.group(2)
            if lhs not in ("ix", "iy"):
                ox, oy = offsets_x(rhs, locals_x), offsets_y(rhs, locals_y)
                locals_x.pop(lhs, None)
                locals_y.pop(lhs, None)
                if ox is not None:
                    locals_x[lhs] = ox
                elif oy is not None:
                    locals_y[lhs] = oy
    return found


def inside(d, rng):
    return isinstance(rng, str) or rng[0] <= d <= rng[1]


def cond_true(cond, sets):
    if not cond:
        return True, None
    expr = cond.lower()
    for a, b in ((".ne.", "!="), (".eq.", "=="), (".gt.", ">"), (".lt.", "<"), (".ge.", ">="), (".le.", "<="),
                 (".and.", " and "), (".or.", " or "), (".not.", " not "), ("/=", "!=")):
        expr = expr.replace(a, b)
    names = set(re.findall(r"[a-z_]\w*", expr)) - {"and", "or", "not"}
    missing = [n for n in names if n not in sets]
    if missing:
        return True, missing
    try:
        return bool(eval(expr, {"__builtins__": {}}, dict(sets))), None
    except Exception:
        return True, ["(unparsed: %s)" % cond]


def add(a, b):
    if isinstance(a, str) or isinstance(b, str):
        return "nonlocal"
    return (a[0] + b[0], a[1] + b[1])


def union(a, b):
    if a is None:
        return b
    if isinstance(a, str) or isinstance(b, str):
        return "nonlocal"
    return (min(a[0], b[0]), max(a[1], b[1]))


def compose(edges):
    """edges: out -> list of (inp, bx, by). Returns {(res, state): (bx, by)} by DFS over paths."""
    res = {}

    def walk(node, bx, by, seen, root):
        for inp, ex, ey in edges.get(node, []):
            if inp in seen:
                continue
            nx_, ny_ = add(bx, ex), add(by, ey)
            if inp in STATE:
                k = (root, inp)
                old = res.get(k, (None, None))
                res[k] = (union(old[0], nx_), union(old[1], ny_))
            if len(seen) < 40:
                walk(inp, nx_, ny_, seen | {inp}, root)

    for r in RESID:
        walk(r, (0, 0), (0, 0), {r}, r)
    return res


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    here = os.path.dirname(os.path.abspath(__file__))
    p.add_argument("--root", default=os.path.dirname(os.path.dirname(here)))
    p.add_argument("--out", default=None)
    p.add_argument("--set", action="append", default=[], help="switch=value for the `if` conditions")
    p.add_argument("--xlinc", type=int, default=2)
    p.add_argument("--xrinc", type=int, default=1)
    p.add_argument("--yinc", type=int, default=2)
    p.add_argument("--strict", action="store_true")
    a = p.parse_args()
    sets = {}
    for s in a.set:
        k, v = s.split("=", 1)
        try:
            sets[k.lower()] = float(v)
        except ValueError:
            sets[k.lower()] = v
    routines, reach, stages = parse_sources(a.root)
    for nm, r in routines.items():
        r["name"] = nm
    findings = []
    for e in reach:
        if "error" in e:
            findings.append("PARSE %s:%d %s" % (e["file"], e["line"], e["error"]))
    by_routine = {}
    for e in reach:
        if "error" not in e:
            by_routine.setdefault(e["routine"], []).append(e)
    # L1, L2
    l2u = []
    for nm, es in sorted(by_routine.items()):
        r = routines.get(nm)
        if r is None:
            findings.append("L1 REACH lines outside a parsed routine (%s:%d)" % (es[0]["file"], es[0]["line"]))
            continue
        declared = {}
        for e in es:
            declared.setdefault(e["inp"], []).append((e["x"], e["y"]))
        for d in r["args"]:
            if r["intent"].get(d) == "in" and d in r["arrays"] and d not in declared:
                findings.append("L1 %s (%s:%d): intent(in) array %s has no REACH" % (nm, r["file"], r["line"], d))
        findings += lint_body(r, declared, l2u)
    # L3, L4
    tp, allv = threadprivate(a.root)
    ncalls = 0
    for f, n, callee, nargs, args in calls_in(a.root):
        r = routines.get(callee)
        if r is None:
            continue
        ncalls += 1
        if nargs != len(r["args"]):
            findings.append("L3 %s:%d call %s with %d arguments; %s:%d has %d dummies" % (
                f, n, callee, nargs, r["file"], r["line"], len(r["args"])))
            continue
        if callee in by_routine:
            for d, act in zip(r["args"], args):
                if r["intent"].get(d) in ("inout", "out"):
                    base = re.match(r"\s*(\w+)", act)
                    if base and base.group(1).lower() in allv and base.group(1).lower() not in tp:
                        findings.append("L4 %s:%d call %s writes %s (dummy %s), not +threadprivate in its .v" % (
                            f, n, callee, act, d))
    # compose
    edges, unresolved = {}, set()
    for e in reach:
        if "error" in e:
            continue
        ok, missing = cond_true(e["cond"], sets)
        if missing:
            unresolved.update(missing)
        if ok:
            edges.setdefault(e["out"], []).append((e["inp"], e["x"], e["y"]))
    boxes = compose(edges)
    need = dict(xlinc=0, xrinc=0, yinc=0)
    nonlocal_pairs = []
    for (res, st), (bx, by) in sorted(boxes.items()):
        if isinstance(bx, str) or isinstance(by, str):
            nonlocal_pairs.append("%s <- %s" % (res, st))
            continue
        need["xlinc"] = max(need["xlinc"], bx[1])
        need["xrinc"] = max(need["xrinc"], -bx[0])
        need["yinc"] = max(need["yinc"], max(abs(by[0]), abs(by[1])))
    short = [k for k in need if need[k] > getattr(a, k)]
    lines = ["# reach.py report", "",
             "Root `%s`. %d REACH declarations in %d routines, %d STAGE lines, %d routines parsed, %d calls to them "
             "checked." % (a.root, sum(1 for e in reach if "error" not in e), len(by_routine), len(stages),
                           len(routines), ncalls), "",
             "Switches: %s; names left unset (their conditions counted true): %s" % (
                 sets or "none", ", ".join(sorted(unresolved)) or "none"), "",
             "## Dependency boxes B(residual <- state)", ""]
    if boxes:
        lines += ["| residual | state | x | y |", "|---|---|---|---|"]
        for (res, st), (bx, by) in sorted(boxes.items()):
            lines.append("| %s | %s | %s | %s |" % (res, st, bx if isinstance(bx, str) else "%+d:%+d" % bx,
                                                    by if isinstance(by, str) else "%+d:%+d" % by))
    else:
        lines.append("none (no REACH path from a residual to a state variable yet)")
    lines += ["", "## Window", "",
              "Needed from the local boxes: xlinc >= %(xlinc)d, xrinc >= %(xrinc)d, yinc >= %(yinc)d." % need,
              "Given: xlinc %d, xrinc %d, yinc %d. %s" % (a.xlinc, a.xrinc, a.yinc,
                                                          ("SHORT: " + ", ".join(short)) if short else "covered"),
              "Non-local (ring, row, column; § 6.4): %s" % (", ".join(nonlocal_pairs) or "none"), "",
              "## Lint (%d)" % len(findings), ""]
    lines += ["- " + x for x in findings] or ["none"]
    lines += ["", "## L2 subscripts not resolved (%d; not checked, listed so none passes silently)" % len(l2u), ""]
    lines += ["- %s %s:%d %s(%s, %s)" % u for u in l2u] or ["none"]
    txt = "\n".join(lines) + "\n"
    print(txt)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        open(os.path.join(a.out, "report.md"), "w").write(txt)
        json.dump(dict(boxes={"%s<-%s" % k: [v[0], v[1]] for k, v in boxes.items()}, need=need,
                       reach=[e for e in reach if "error" not in e], stages=stages, findings=findings),
                  open(os.path.join(a.out, "sparsity.json"), "w"), indent=1, default=list)
    sys.exit(1 if a.strict and (findings or short) else 0)


if __name__ == "__main__":
    main()
