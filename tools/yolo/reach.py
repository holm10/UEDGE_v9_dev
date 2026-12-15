#!/usr/bin/env python3
"""Stencil reach of the pandf terms, from their REACH declarations (T481 C0; interface-layer.md § 6).

  reach.py [--root DIR] [--out DIR] [--set name=value ...] [--defaults] [--xlinc 2 --xrinc 1 --yinc 2] [--strict]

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
     L5 per output (T481 C8; reads it cannot place are listed with L2's): a data-flow scan of the body. Each assignment's reads (the declared inputs at their
        offsets, the scalars and local arrays assigned before, the conditions of the enclosing ifs) are carried to
        the output array element it writes, and on to an output that reads an output written above it (fngx
        += fngx4ord); a read of an input that has no `REACH <that output> <- <input>`, or lies outside that
        pair's box (relative to the written element), is reported. Reported, not proven: a scalar keeps the reads
        of its last assignment, or of all its assignments inside an if block. The outputs are the REACH outputs
        and every intent(inout)/out array dummy (T482 M1). A pair's boxes are merged whatever their `if`
        conditions, so a narrowed unconditional line hidden by a wider conditional one is not found; a routine
        with no REACH line is not linted;
     S  the STAGE lines (T481 C8): a STAGE line belongs to the routine that follows it; the stage's terms are the
        REACH routines that routine calls (transitively). S1 a term's output (its actual argument) missing from
        the stage's OUT; S2 a term's input that the stage does not produce missing from its IN; S3 an IN name no
        term reads; S4 an IN name that only later stages produce (a lagged read);
  3. maps each REACH routine's dummy names to the actual arguments of each of its calls (one call site at a time,
     on through the callers' dummies when a caller passes its own), so the composition joins terms by the arrays
     they share, not by the dummies' names (fd2tra's phi is ng in the gas flux, te in the electron energy);
  4. composes the declarations into the dependency box B(residual <- state) (Minkowski sum along each path, union
     over paths) for the switch values given with --set, and with --defaults the .v defaults for the names not
     set (an `if` whose names are not all set counts as true); a path through a non-local reach (row, ring,
     column) is reported apart, so the local box of the same pair still gives the window;
  5. the window: perturbing a cell changes rows r = c - d for d in B, so xlinc >= max d_x, xrinc >= -min d_x,
     yinc >= max |d_y|; compared with --xlinc/--xrinc/--yinc (bbb.v defaults 2, 1, 2);
  6. xrinc_jac (bbb/oderhs.m): each of its widening rules is composed with the rule's switch on and off (on top of
     the .v defaults and --set); a rule reproduced gives xrinc 2 on and 1 off;
  7. writes report.md and sparsity.json (the boxes, the input of T487's colouring) to --out.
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
                routines[name] = dict(file=rel, line=n, args=args, intent={}, arrays=set(), body=[],
                                      locals_decl=set())
                rcur = routines[name]
                continue
            if re.match(r"^\s*end\s*(subroutine\b.*)?$", t, re.I) and "rcur" in dir():
                pass
            if routines and t:
                rcur = routines[list(routines)[-1]]
                rcur["body"].append((n, t))
                m = re.match(r"^\s*(real|integer|logical)\s*,\s*intent\s*\(\s*(in|out|inout)\s*\)\s*::\s*(.*)$",
                             t, re.I)
                if not m:
                    md = re.match(r"^\s*(real|integer|logical)\s+(?!function)(.*)$", t, re.I)
                    if md and "::" not in t:
                        for decl in split_top(md.group(2)):
                            rcur["locals_decl"].add(decl.split("(")[0].strip().lower())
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
    """(file, line, callee, nargs, args, caller) for every call in bbb/*.m and ppp/*.F90."""
    res = []
    paths = [os.path.join(root, "bbb", f) for f in os.listdir(os.path.join(root, "bbb")) if f.endswith(".m")]
    paths += [os.path.join(root, "ppp", f) for f in os.listdir(os.path.join(root, "ppp")) if f.endswith(".F90")]
    for p in sorted(paths):
        caller = None
        for n, t in logical_lines(p):
            ms = SUB_RE.match(t)
            if ms:
                caller = ms.group(1).lower()
            for m in re.finditer(r"\bcall\s+(\w+)\s*(\((.*))?", t, re.I):
                name = m.group(1).lower()
                if m.group(2) is None:
                    res.append((os.path.relpath(p, root), n, name, 0, [], caller))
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
                res.append((os.path.relpath(p, root), n, name, len(args), args, caller))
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


def v_defaults(root):
    """{name: float} of the .v variables whose default is one number (`/0./`, `/ngspmx*0./`, `/1/`, `/.false./`)."""
    res = {}
    for v in sorted(glob.glob(os.path.join(root, "*", "*.v"))):
        with open(v, errors="replace") as f:
            for line in f:
                line = re.sub(r"\[[^\]]*\]", "", line)    # a unit bracket such as [m**4/s]
                m = re.match(r"^(\w+)(\([^)]*\))?\s+(?:_)?(real|integer|logical)\b[^/#]*/([^/]*)/", line, re.I)
                if not m:
                    continue
                val = m.group(4).strip().lower()
                if "*" in val:
                    val = val.split("*", 1)[1]
                if val in (".false.", "f"):
                    res.setdefault(m.group(1).lower(), 0.0)
                    continue
                if val in (".true.", "t"):
                    res.setdefault(m.group(1).lower(), 1.0)
                    continue
                try:
                    res.setdefault(m.group(1).lower(), float(val.replace("d", "e")))
                except ValueError:
                    pass
    return res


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


ASSIGN_RE = re.compile(r"^\s*(?:if\s*\((.*)\)\s*)?(\w+)\s*(\((.*?)\))?\s*=(?!=)\s*(.+)$", re.I)


def _subscripts(t, start):
    s = t[start:]
    depth, end = 1, None
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                end = i
                break
    return split_top(s[:end] if end is not None else s)


def _split_if(t):
    """'if (cond) stmt' -> (cond, stmt); else (None, t)."""
    m = re.match(r"^\s*if\s*\(", t, re.I)
    if not m:
        return None, t
    depth = 1
    for i in range(m.end(), len(t)):
        if t[i] == "(":
            depth += 1
        elif t[i] == ")":
            depth -= 1
            if depth == 0:
                return t[m.end():i], t[i + 1:].strip()
    return None, t


def flow_body(r, decl_in, decl_pair, outs, unresolved=None):
    """L5: per-output reads. decl_in: the inputs with a REACH line; decl_pair: {(out, inp): [boxes]};
    outs: the REACH outputs of the routine and its intent(inout)/out array dummies. Returns findings.
    Limitation: the boxes of one (out, inp) pair are merged whatever their `if` conditions, so a read is
    accepted inside a conditional box even where it is unconditional (a narrowed unconditional line hidden by
    a wider conditional one is not found; T482 M1 review I1-m3). A routine with no REACH line is not linted."""
    locals_x, locals_y = {}, {}
    deps = {}          # scalar or local array -> set of (inp, dx, dy) or (inp, None, None)
    out_deps = {}      # an output written above -> set of (inp, dx, dy) relative to its written element
    cond_stack = []    # reads of the enclosing block ifs
    found, seen = [], set()

    def reads_of(expr):
        out = set()
        for name, dd in out_deps.items():
            for m in re.finditer(r"\b%s\s*\(" % re.escape(name), expr, re.I):
                subs = _subscripts(expr, m.end())
                qx = offsets_x(subs[0], locals_x) if subs else None
                qy = offsets_y(subs[1], locals_y) if len(subs) > 1 else None
                for inp, dx, dy in dd:
                    if None in (qx, qy, dx, dy):
                        out.add((inp, None, None))
                    else:
                        out.add((inp, dx + qx, dy + qy))
        for name in decl_in:
            for m in re.finditer(r"\b%s\s*\(" % re.escape(name), expr, re.I):
                subs = _subscripts(expr, m.end())
                if len(subs) < 2:
                    out.add((name, None, None))
                    continue
                out.add((name, offsets_x(subs[0], locals_x), offsets_y(subs[1], locals_y)))
        for w in set(x.lower() for x in re.findall(r"[A-Za-z_]\w*", expr)):
            if w in deps:
                out |= deps[w]
        return out

    for n, t in r["body"]:
        if re.match(r"^\s*(real|integer|logical|character|double|dimension|type|use|implicit)\b", t, re.I):
            continue
        low = t.strip().lower()
        if re.match(r"^(end\s*if|endif)\b", low):
            if cond_stack:
                cond_stack.pop()
            continue
        if re.match(r"^else\s*if\s*\(", low) or re.match(r"^elseif\s*\(", low):
            c, _ = _split_if(re.sub(r"^\s*else\s*", "", t, flags=re.I))
            if cond_stack:
                cond_stack[-1] = cond_stack[-1] | reads_of(c or "")
            continue
        if re.match(r"^else\b", low):
            continue
        cond, stmt = _split_if(t)
        if cond is not None and re.match(r"^then\b", stmt.lower()):
            cond_stack.append(reads_of(cond))
            continue
        m = re.match(r"^\s*(\w+)\s*(\((.*)\))?\s*=(?!=)\s*(.+)$", stmt)
        if not m or m.group(1).lower() in ("do", "if", "call", "select", "case", "where"):
            continue
        lhs = m.group(1).lower()
        rhs = m.group(4)
        ctrl = set().union(*cond_stack) if cond_stack else set()
        if cond is not None:
            ctrl = ctrl | reads_of(cond)
        rd = reads_of(rhs) | ctrl
        if lhs in outs and m.group(2):
            subs = _subscripts(stmt, stmt.index("(") + 1)
            ox = offsets_x(subs[0], locals_x) if subs else None
            oy = offsets_y(subs[1], locals_y) if len(subs) > 1 else None
            if None not in (ox, oy):
                out_deps.setdefault(lhs, set()).update(
                    (i, None, None) if None in (dx, dy) else (i, dx - ox, dy - oy) for i, dx, dy in rd if i != lhs)
            for inp, dx, dy in rd:
                if inp == lhs:
                    continue
                boxes = decl_pair.get((lhs, inp))
                if boxes is None:
                    key = ("none", lhs, inp)
                    if key not in seen:
                        seen.add(key)
                        found.append("L5 %s %s:%d %s reads %s with no REACH %s <- %s" % (
                            r["name"], r["file"], n, lhs, inp, lhs, inp))
                    continue
                if None in (dx, dy, ox, oy):
                    key = ("unres", lhs, inp)
                    if unresolved is not None and key not in seen:
                        seen.add(key)
                        unresolved.append((r["name"], r["file"], n, "L5 %s <- %s (first; offset not placed)" % (
                            lhs, inp), "?", "?"))
                    continue
                rx, ry = dx - ox, dy - oy
                if not any(inside(rx, b[0]) and inside(ry, b[1]) for b in boxes):
                    key = ("box", lhs, inp, rx, ry)
                    if key not in seen:
                        seen.add(key)
                        found.append("L5 %s %s:%d %s reads %s at x %+d y %+d outside REACH %s <- %s" % (
                            r["name"], r["file"], n, lhs, inp, rx, ry, lhs, inp))
            continue
        if lhs in decl_in or lhs in outs:
            continue
        # a scalar or local array: in an if block its reads add up, else they replace
        if cond_stack or cond is not None or m.group(2):
            deps[lhs] = deps.get(lhs, set()) | rd
        else:
            deps[lhs] = rd
        if lhs not in ("ix", "iy") and not m.group(2):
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
    """edges: out -> list of (inp, bx, by). Returns {(res, state): (bx, by, nonlocal)} by DFS over paths: (bx, by)
    the union of the local paths' boxes (None if every path is non-local), nonlocal True if a path crosses a
    non-local reach."""
    res = {}

    def walk(node, bx, by, nl, seen, root):
        for inp, ex, ey in edges.get(node, []):
            if inp in seen:
                continue
            nl2 = nl or isinstance(ex, str) or isinstance(ey, str)
            nx_ = bx if nl2 else add(bx, ex)
            ny_ = by if nl2 else add(by, ey)
            if inp in STATE:
                k = (root, inp)
                old = res.get(k, (None, None, False))
                if nl2:
                    res[k] = (old[0], old[1], True)
                else:
                    res[k] = (union(old[0], nx_), union(old[1], ny_), old[2])
            if len(seen) < 40:
                walk(inp, nx_, ny_, nl2, seen | {inp}, root)

    for r in RESID:
        walk(r, (0, 0), (0, 0), False, {r}, r)
    return res


# xrinc_jac's widening rules (bbb/oderhs.m, jacobian-locality.md items 1, 4, 8, 9, 11): switches on, switches off
XRINC_RULES = [
    ("difgx4order /= 0 and isngon (catalogue 4, T447-1)",
     {"difgx4order": 1.0, "isngon": 1.0}, {"difgx4order": 0.0}),
    ("isnonog = 1 with cfnidhgy, cfnidhg2 or the molecular dissociation heating (drift heating cell speeds, T191)",
     {"isnonog": 1.0, "cfnidhgy": 1.0}, {"isnonog": 0.0}),
    ("isnonog = 1, inertial atoms, cftiexclg*cfneut*cfneutsor_ei /= 0 (catalogue 1, feixy's hcyn)",
     {"isnonog": 1.0, "isupgon": 1.0, "cftiexclg": 1.0}, {"isnonog": 0.0}),
    ("cfrd /= 0 (catalogue 9, etaper and v2rd)", {"cfrd": 1.0}, {"cfrd": 0.0}),
    ("isqshcons = 1, isnonog = 1, inertial atoms (T303-2, visy)",
     {"isqshcons": 1.0, "isnonog": 1.0, "isupgon": 1.0}, {"isqshcons": 0.0}),
]


def window_need(boxes):
    need = dict(xlinc=0, xrinc=0, yinc=0)
    for (bx, by, nl) in boxes.values():
        if bx is None or by is None:
            continue
        need["xlinc"] = max(need["xlinc"], bx[1])
        need["xrinc"] = max(need["xrinc"], -bx[0])
        need["yinc"] = max(need["yinc"], max(abs(by[0]), abs(by[1])))
    return need


def call_sites(routines, calls):
    """{callee: [(caller, {dummy: actual array name})]}, one entry per call site with the matching count."""
    sites = {}
    for f, n, callee, nargs, args, caller in calls:
        r = routines.get(callee)
        if r is None or nargs != len(r["args"]):
            continue
        m = {}
        for d, act in zip(r["args"], args):
            b = re.match(r"\s*([A-Za-z_]\w*)\s*(\(|$)", act)
            if b:
                m[d] = b.group(1).lower()
        sites.setdefault(callee, []).append((caller, m))
    return sites


def site_names(routines, sites):
    """A function (routine, site index or None, name) -> set of actual names: the name the call site passes for
    a dummy, resolved on through the caller's own call sites when the caller passes its own dummy."""
    memo = {}

    def through(rt, d, depth):
        key = (rt, d)
        if key in memo:
            return memo[key]
        memo[key] = {d}
        out = set()
        for k in range(len(sites.get(rt, []))):
            out |= one(rt, k, d, depth + 1)
        memo[key] = out or {d}
        return memo[key]

    def one(rt, k, d, depth=0):
        caller, m = sites[rt][k]
        if d not in m:
            return {d}
        a = m[d]
        cr = routines.get(caller)
        if cr is not None and a in cr["args"] and depth < 8:
            return through(caller, a, depth)
        return {a}

    def names(rt, k, d):
        if k is None or d not in routines.get(rt, {}).get("args", []):
            return {d}
        return one(rt, k, d)
    return names

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    here = os.path.dirname(os.path.abspath(__file__))
    p.add_argument("--root", default=os.path.dirname(os.path.dirname(here)))
    p.add_argument("--out", default=None)
    p.add_argument("--set", action="append", default=[], help="switch=value for the `if` conditions")
    p.add_argument("--xlinc", type=int, default=2)
    p.add_argument("--xrinc", type=int, default=1)
    p.add_argument("--yinc", type=int, default=2)
    p.add_argument("--defaults", action="store_true", help="the .v defaults for the switch names not --set")
    p.add_argument("--strict", action="store_true")
    a = p.parse_args()
    sets = {}
    vdef = v_defaults(a.root)
    if a.defaults:
        sets.update(vdef)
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
        pairs = {}
        for e in es:
            pairs.setdefault((e["out"], e["inp"]), []).append((e["x"], e["y"]))
        # outputs: the REACH outputs and every array dummy the routine may write (intent inout/out), so that an
        # array written with no REACH line at all is checked too (T482 M1 negative control: a dropped
        # `kxbohm <- te` line passed, kxbohm being no REACH output any more)
        wr = set(d for d in r["args"] if r["intent"].get(d) in ("inout", "out") and d in r["arrays"])
        findings += flow_body(r, set(declared), pairs, set(e["out"] for e in es) | wr, l2u)
    # L3, L4
    tp, allv = threadprivate(a.root)
    ncalls = 0
    calls = calls_in(a.root)
    for f, n, callee, nargs, args, caller in calls:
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
    # dummy -> actual names, per call site
    sites = call_sites(routines, calls)
    site_nm = site_names(routines, sites)
    raw_actuals = {}
    for f, n, callee, nargs, args, caller in calls:
        r = routines.get(callee)
        if r is None or nargs != len(r["args"]):
            continue
        k = len([1 for key in raw_actuals if key[0] == callee])
        raw_actuals[(callee, k)] = {d: a.strip() for d, a in zip(r["args"], args)}

    def site_ids(rt):
        return list(range(len(sites.get(rt, [])))) or [None]

    def names(rt, nm):
        out = set()
        for k in site_ids(rt):
            out |= site_nm(rt, k, nm)
        return out
    renamed = []
    for rt, es in sorted(by_routine.items()):
        for d in sorted(set([e["out"] for e in es] + [e["inp"] for e in es])):
            v = names(rt, d)
            if v != {d}:
                renamed.append((rt, d, sorted(v)))

    # STAGE use
    order = sorted((r["file"], r["line"], nm) for nm, r in routines.items())
    callees = {}
    for f, n, callee, nargs, args, caller in calls:
        if caller and callee in routines:
            callees.setdefault(caller, set()).add(callee)
    stage_info = {}
    for st in stages:
        # the routine whose header holds the line (no statement between its SUBROUTINE line and the STAGE line),
        # else the routine that follows it
        prev = [(ln, nm) for f, ln, nm in order if f == st["file"] and ln < st["line"]]
        owner = None
        if prev:
            pl, pn = prev[-1]
            if not any(pl < n < st["line"] for n, _ in routines[pn]["body"]):
                owner = pn
        if owner is None:
            owner = next((nm for f, ln, nm in order if f == st["file"] and ln > st["line"]), None)
        terms, todo = set(), [owner] if owner else []
        while todo:
            x = todo.pop()
            if x in terms:
                continue
            terms.add(x)
            todo += sorted(callees.get(x, ()))
        si = stage_info.setdefault(st["stage"], dict(out=set(), inp=set(), terms=set(), owners=[], all=set()))
        si["all"] |= terms
        si["out"] |= set(st["out"])
        si["inp"] |= set(st["inp"])
        si["terms"] |= {t for t in terms if t in by_routine}
        si["owners"].append(owner)
    producers = {}
    for sn, si in stage_info.items():
        for x in si["out"]:
            producers.setdefault(x, set()).add(int(sn))
    for sn, si in sorted(stage_info.items(), key=lambda kv: int(kv[0])):
        read, wrote = set(), set()

        def snames(rt, nm):
            # only the call sites inside this stage's routines
            ks = [k for k, (caller, m) in enumerate(sites.get(rt, [])) if caller in si["all"]] or [None]
            out = set()
            for k in ks:
                out |= site_nm(rt, k, nm)
            return out
        for rt in sorted(si["terms"]):
            for e in by_routine[rt]:
                for o in snames(rt, e["out"]):
                    wrote.add(o)
                    if o not in si["out"] and o not in RESID or (o in RESID and o not in si["out"]):
                        findings.append("S1 stage %s: %s writes %s, not in the STAGE OUT" % (sn, rt, o))
                for i in snames(rt, e["inp"]):
                    read.add(i)
                    if i not in si["inp"] and i not in si["out"] and i not in STATE:
                        findings.append("S2 stage %s: %s reads %s, not in the STAGE IN" % (sn, rt, i))
        for i in sorted(si["inp"] - read):
            findings.append("S3 stage %s: IN %s is read by no term with REACH lines" % (sn, i))
        for i in sorted(si["inp"]):
            pr = producers.get(i)
            if pr and min(pr) > int(sn):
                findings.append("S4 stage %s: IN %s is produced only by later stages %s (a lagged read)" % (
                    sn, i, sorted(pr)))
    findings = list(dict.fromkeys(findings))

    # compose
    def site_sets(rt, k, sw):
        """sw plus the dummies this call site passes as numeric literals (a condition such as `pos == 0`)."""
        if k is None:
            return sw
        lit = {}
        for d, a in raw_actuals.get((rt, k), {}).items():
            try:
                lit[d] = float(a)
            except ValueError:
                pass
        if not lit:
            return sw
        out = dict(sw)
        out.update(lit)
        return out

    def edges_for(sw):
        ed, unres = {}, set()
        for e in reach:
            if "error" in e:
                continue
            for k in site_ids(e["routine"]):
                ok, missing = cond_true(e["cond"], site_sets(e["routine"], k, sw))
                if missing:
                    unres.update(missing)
                if not ok:
                    continue
                for o in site_nm(e["routine"], k, e["out"]):
                    for i in site_nm(e["routine"], k, e["inp"]):
                        ed.setdefault(o, []).append((i, e["x"], e["y"]))
        return ed, unres

    edges, unresolved = edges_for(sets)
    cond_names = set()
    for e in reach:
        if e.get("cond"):
            cond_names |= set(re.findall(r"[a-z_]\w*", e["cond"].lower())) - {"and", "or", "not"}
    boxes = compose(edges)
    need = window_need(boxes)
    nonlocal_pairs = ["%s <- %s" % k for k, v in sorted(boxes.items()) if v[2]]
    short = [k for k in need if need[k] > getattr(a, k)]
    # inputs reached from a residual that no REACH line produces and that are not state: the composition ends
    # there, so the boxes are partial until their producers are declared (review C6-C8 I1-M1)
    reach_set, todo = set(), list(RESID)
    while todo:
        x = todo.pop()
        for i, _, _ in edges.get(x, []):
            if i not in reach_set:
                reach_set.add(i)
                todo.append(i)
    leaves = sorted(i for i in reach_set if i not in edges and i not in STATE)
    xrows = []
    for label, on, off in XRINC_RULES:
        base = dict(vdef)
        base.update({k: v for k, v in sets.items()})
        s_on, s_off = dict(base), dict(base)
        s_on.update(on)
        s_off.update(off)
        n_on = window_need(compose(edges_for(s_on)[0]))["xrinc"]
        n_off = window_need(compose(edges_for(s_off)[0]))["xrinc"]
        verdict = "reproduced" if (n_on >= 2 and n_off < 2) else (
            "not reproduced (its terms have no REACH lines yet)" if n_on < 2 else "xrinc 2 without the rule")
        xrows.append("| %s | %d | %d | %s |" % (label, n_on, n_off, verdict))
    lines = ["# reach.py report", "",
             "Root `%s`. %d REACH declarations in %d routines, %d STAGE lines, %d routines parsed, %d calls to them "
             "checked." % (a.root, sum(1 for e in reach if "error" not in e), len(by_routine), len(stages),
                           len(routines), ncalls), "",
             "Switches (the names the REACH conditions use; %s): %s; names left unset (their conditions counted "
             "true): %s" % ("--set, then the .v defaults" if a.defaults else "--set only",
                            ", ".join("%s = %g" % (k, v) if isinstance(v, float) else "%s = %s" % (k, v)
                                      for k, v in sorted(sets.items()) if k in cond_names) or "none",
                            ", ".join(sorted(unresolved)) or "none"), "",
             "## Dependency boxes B(residual <- state)", "",
             "x, y: the union of the local paths; non-local: a path through a row, ring or column reach too.", ""]
    if boxes:
        lines += ["| residual | state | x | y | non-local |", "|---|---|---|---|---|"]
        for (res, st), (bx, by, nl) in sorted(boxes.items()):
            lines.append("| %s | %s | %s | %s | %s |" % (res, st, "-" if bx is None else "%+d:%+d" % bx,
                                                         "-" if by is None else "%+d:%+d" % by,
                                                         "yes" if nl else ""))
    else:
        lines.append("none (no REACH path from a residual to a state variable yet)")
    lines += ["", "## Window", "",
              "Needed from the local boxes: xlinc >= %(xlinc)d, xrinc >= %(xrinc)d, yinc >= %(yinc)d." % need,
              "Given: xlinc %d, xrinc %d, yinc %d. %s" % (a.xlinc, a.xrinc, a.yinc,
                                                          ("SHORT: " + ", ".join(short)) if short else (
                                                              "covered by the declared terms (PARTIAL: %d inputs "
                                                              "have no producer, below)" % len(leaves)
                                                              if leaves else "covered")),
              "Inputs with no REACH producer (not state; their dependence on the state is not composed): %s" % (
                  ", ".join(leaves) or "none"),
              "Species slots are not told apart: a term that writes one slot of an array (the atoms' vy(,,iigsp) "
              "in ng_cf_vel_*) joins every reader of that array.",
              "Non-local (ring, row, column; § 6.4): %s" % (", ".join(nonlocal_pairs) or "none"), "",
              "## xrinc_jac's rules from the composition", "",
              "Each rule's switches on and off, on top of the .v defaults and --set; xrinc needed by the local boxes.",
              "", "| rule | xrinc on | xrinc off | result |", "|---|---|---|---|"] + xrows + [
              "", "## Dummies joined to other arrays (%d; every call site, REACH conditions not applied)" % len(
                  renamed), ""] + (
              ["- %s: %s -> %s" % (rt, d, ", ".join(v)) for rt, d, v in renamed] or ["none"]) + [
              "", "## Lint (%d)" % len(findings), ""]
    lines += ["- " + x for x in findings] or ["none"]
    lines += ["", "## L2/L5 subscripts not resolved (%d; not checked, listed so none passes silently)" % len(l2u), ""]
    lines += ["- %s %s:%d %s(%s, %s)" % u for u in sorted(l2u)] or ["none"]
    txt = "\n".join(lines) + "\n"
    print(txt)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        open(os.path.join(a.out, "report.md"), "w").write(txt)
        json.dump(dict(boxes={"%s<-%s" % k: [v[0], v[1], v[2]] for k, v in boxes.items()}, need=need,
                       reach=[e for e in reach if "error" not in e], stages=stages, findings=findings),
                  open(os.path.join(a.out, "sparsity.json"), "w"), indent=1, default=list)
    sys.exit(1 if a.strict and (findings or short) else 0)


if __name__ == "__main__":
    main()
