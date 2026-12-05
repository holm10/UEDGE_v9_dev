"""Restore engine (epic T159 6 and 7.3, ticket T257): take a case's inputs to another version's defaults.

Two phases around the deck::

    from uedge.compat import restore_version, finish_restore
    restore_version("v8.1.1-patch.0")   # before the deck: scalars and static arrays
    exec(open("input.py").read())       # the deck; its own settings win
    bbb.allocate()                      # the deck's allocate (finish_restore calls it too)
    finish_restore()                    # dynamic arrays the deck left at the running build's default

The target T is a release tag (``data/snapshots/<tag>.json``) or a save whose ``provenance`` group holds the entry list
of the build that wrote it (owner decision D11). The running build R is ``data/snapshots/dev.json``, the snapshot the
build check keeps equal to the build's values. What differs comes from the two snapshots, variable by variable (added,
removed, value or type); the change-log entries in exactly one of the two histories (``entries``) only explain each
difference (they can cancel, and a tombstoned name can be live again: T257 findings). A difference no entry explains is
*unaccounted*. Every message starts ``UEDGE-COMPAT``, followed by the ids of the entries that explain it.

``restore_version`` and ``finish_restore`` print their ``Report`` and return it. Inputs only: results still differ
wherever code changed without a switch (the ``behaviour-changed`` entries listed in the report).

This module imports the standard library only at module level (``uedge`` and numpy when applying), and loads
``schema.py`` next to it by path when it is not imported as part of the package, as ``tests/compat`` does.
"""
import ast
import copy
import json
import os
import re

PREFIX = "UEDGE-COMPAT"
# Package order for a bare name in a derived_when condition (a Fortran name; no package given)
LOOKUP_ORDER = ("bbb", "com", "flx", "grd", "aph", "api", "svr", "wdf", "ppp", "ncl")
NAME_KEYS = ("var", "routine", "old_name", "new_name")

_session = None  # the pending phase 2 of the last restore_version(apply=True)


def _schema():
    """schema.py, next to this file: by relative import in the package, by path otherwise."""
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
# Values as the snapshots encode them (snapshot._enc): scalars, {shape, fill} or {shape, data} in Fortran order,
# "nan"/"inf"/"-inf" for non-finite doubles, [re, im] for a complex

def _scalar(x, typ):
    if isinstance(x, str) and not typ.startswith("character") and x in ("nan", "inf", "-inf"):
        return float(x)
    if "complex" in typ and isinstance(x, list) and len(x) == 2:
        return complex(_scalar(x[0], "double"), _scalar(x[1], "double"))
    return x


def _elements(v, typ):
    """(shape or None for a scalar, list of elements in Fortran order) of an encoded value."""
    if isinstance(v, dict):
        shape = tuple(v["shape"])
        n = 1
        for d in shape:
            n *= d
        flat = [v["fill"]] * n if "fill" in v else list(v["data"])
        return shape, [_scalar(x, typ) for x in flat]
    return None, [_scalar(v, typ)]


def _eq(a, b):
    if isinstance(a, float) and isinstance(b, float) and a != a and b != b:
        return True
    if isinstance(a, str) and isinstance(b, str):
        return a.rstrip() == b.rstrip()
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    return a == b


def _uniform(v, typ):
    """The single value of a scalar or of an array whose elements are all equal; (False, None) otherwise."""
    _, flat = _elements(v, typ)
    if flat and all(_eq(x, flat[0]) for x in flat):
        return True, flat[0]
    return False, None


def same_value(a, b, typ_a="double", typ_b="double"):
    """True when two encoded values hold the same elements: equal shapes and elements, or both uniform with the same
    value (a scalar equals a uniform array of it: nothing to set)."""
    if a is None or b is None:
        return a is b
    sa, fa = _elements(a, typ_a)
    sb, fb = _elements(b, typ_b)
    if sa == sb:
        return len(fa) == len(fb) and all(_eq(x, y) for x, y in zip(fa, fb))
    ua, va = _uniform(a, typ_a)
    ub, vb = _uniform(b, typ_b)
    return ua and ub and _eq(va, vb)


def _show(v, typ="double"):
    if v is None:
        return "absent"
    if isinstance(v, dict):
        u, x = _uniform(v, typ)
        shape = "x".join(str(d) for d in v["shape"])
        return ("%r [%s]" % (x, shape)) if u else ("array [%s]" % shape)
    return repr(_scalar(v, typ))


def _kind_of(typ):
    if typ.startswith("character"):
        return "str"
    if "complex" in typ:
        return "complex"
    if typ.startswith("integer") or typ == "logical":
        return "int"
    return "float"


def convert(value, typ_from, typ_to):
    """(ok, value) of an encoded value converted to another type, elementwise and lossless only: integer to real,
    real to integer when every element is integral, real to complex; strings only to strings."""
    kf, kt = _kind_of(typ_from), _kind_of(typ_to)
    if kf == kt:
        return True, value
    if "str" in (kf, kt):
        return False, None

    def one(x):
        x = _scalar(x, typ_from)
        if kt == "float":
            if isinstance(x, complex) or (isinstance(x, int) and abs(x) > 2 ** 53):
                raise ValueError
            return float(x)
        if kt == "complex":
            return [float(x), 0.0] if not isinstance(x, complex) else [x.real, x.imag]
        if isinstance(x, complex) or not float(x).is_integer():
            raise ValueError
        return int(x)
    try:
        if isinstance(value, dict):
            out = {"shape": list(value["shape"])}
            if "fill" in value:
                out["fill"] = one(value["fill"])
            else:
                out["data"] = [one(x) for x in value["data"]]
            return True, out
        return True, one(value)
    except (ValueError, TypeError, OverflowError):
        return False, None


# ---------------------------------------------------------------------------------------------------------------------
# selected_by items of model-removed entries, and equivalent settings: "pkg.name OP literal", "pkg.name[i] OP literal"
# (Python 0-based index), OP one of == != < <= > >= (a single = reads as ==), literal a number or a quoted string

_OPS = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b,
        ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b}
_OP_TEXT = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}


def _literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant) \
            and isinstance(node.operand.value, (int, float)) and not isinstance(node.operand.value, bool):
        return -node.operand.value
    raise ValueError("not a number or a quoted string")


def parse_selector(text):
    """(name, index or None, op, literal) of one selected_by item; raises ValueError when it does not follow the
    grammar ``pkg.name OP literal`` or ``pkg.name[i] OP literal``."""
    schema = _schema()
    try:
        node = ast.parse(text.strip(), mode="eval").body
    except SyntaxError:
        try:  # "pkg.name = literal" reads as ==
            node = ast.parse(re.sub(r"(?<![=!<>])=(?!=)", "==", text.strip(), count=1), mode="eval").body
        except SyntaxError:
            raise ValueError("not an expression: %r" % text)
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _OPS):
        raise ValueError("one comparison expected: %r" % text)
    left, index = node.left, None
    if isinstance(left, ast.Subscript):
        sl = left.slice
        if hasattr(ast, "Index") and isinstance(sl, getattr(ast, "Index")):  # Python 3.8
            sl = sl.value
        index = _literal(sl)
        if not isinstance(index, int):
            raise ValueError("an integer index expected: %r" % text)
        left = left.value
    if not (isinstance(left, ast.Attribute) and isinstance(left.value, ast.Name)):
        raise ValueError("pkg.name expected: %r" % text)
    name = "%s.%s" % (left.value.id, left.attr)
    if not schema.NAME_RE.match(name):
        raise ValueError("unknown package in %r" % text)
    return name, index, type(node.ops[0]), _literal(node.comparators[0])


def _holds(values, index, op, lit):
    """Whether op(element, lit) holds for the element at index, or for any element when index is None."""
    if index is not None:
        if not -len(values) <= index < len(values):
            return False
        values = [values[index]]
    for v in values:
        if isinstance(v, (bytes, bytearray)):
            v = bytes(v).decode("latin-1")
        if isinstance(v, str) != isinstance(lit, str):
            continue
        if isinstance(v, str):
            v, lit2 = v.rstrip(" \x00"), lit.rstrip()
        else:
            lit2 = lit
        try:
            if _OPS[op](v, lit2):
                return True
        except TypeError:
            continue
    return False


def selector_holds(text, lookup):
    """True/False whether one selected_by item holds for the values lookup(name) gives (a flat list in Python index
    order, or None for a name it does not have); raises ValueError for an item outside the grammar."""
    name, index, op, lit = parse_selector(text)
    values = lookup(name)
    if values is None:
        return False
    return _holds(values, index, op, lit)


def _doc_lookup(doc):
    """lookup(name) over a snapshot's values, elements in Python (C) order."""
    def lookup(name):
        e = doc["variables"].get(name)
        if e is None or "value" not in e:
            return None
        shape, flat = _elements(e["value"], e["type"])
        if shape and len(shape) > 1:  # Fortran order -> C order
            import itertools
            idx = list(itertools.product(*[range(d) for d in shape]))
            strides, s = [], 1
            for d in shape:
                strides.append(s)
                s *= d
            flat = [flat[sum(i * st for i, st in zip(ix, strides))] for ix in idx]
        return flat
    return lookup


def _live_lookup(mods):
    def lookup(name):
        pkg, var = name.split(".", 1)
        m = mods.get(pkg)
        if m is None or var not in m.varlist():
            return None
        if m.isdynamic(var) and not m.allocated(var):
            return None
        import numpy as np
        try:
            a = np.asarray(getattr(m, var))
        except Exception:  # noqa: BLE001 - unreadable: selects nothing
            return None
        return list(a.ravel()) if a.ndim else [a[()]]
    return lookup


# ---------------------------------------------------------------------------------------------------------------------
# derived_when conditions (Fortran text, data/exclusions.json) evaluated against the live scalars: True, False, or None
# when the condition names something that is not a scalar input (a loop index, an array element, a local)

class _Unknown(Exception):
    pass


_FORTRAN = [(r"\.eq\.", "=="), (r"\.ne\.", "!="), (r"\.ge\.", ">="), (r"\.le\.", "<="), (r"\.gt\.", ">"),
            (r"\.lt\.", "<"), (r"\.and\.", " and "), (r"\.or\.", " or "), (r"\.not\.", " not "),
            (r"\.true\.", " True "), (r"\.false\.", " False "), (r"/=", "!=")]


def _python_condition(cond):
    s = cond
    for pat, rep in _FORTRAN:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    return re.sub(r"(\d)\.?[dD]([+-]?\d)", r"\1e\2", s)


def eval_condition(cond, scalar):
    """True, False or None (cannot tell) for a derived_when condition; scalar(name) gives a live scalar's value or
    raises _Unknown."""
    if cond.strip() == "always":
        return True
    try:
        node = ast.parse(_python_condition(cond).strip(), mode="eval").body
    except SyntaxError:
        return None

    def ev(n):
        if isinstance(n, ast.BoolOp):
            vals = [ev(v) for v in n.values]
            if isinstance(n.op, ast.And):
                return False if False in vals else (True if all(v is True for v in vals) else None)
            return True if True in vals else (False if all(v is False for v in vals) else None)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            v = ev(n.operand)
            return None if v is None else not v
        if isinstance(n, ast.Compare):
            try:
                left = val(n.left)
                for op, right in zip(n.ops, n.comparators):
                    r = val(right)
                    if type(op) not in _OPS:
                        return None
                    if isinstance(left, str) != isinstance(r, str):
                        return None
                    if not _OPS[type(op)](left, r):
                        return False
                    left = r
                return True
            except _Unknown:
                return None
        try:
            v = val(n)
        except _Unknown:
            return None
        return bool(v) if isinstance(v, (bool, int)) else None

    def val(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, str, bool)):
            return n.value.rstrip() if isinstance(n.value, str) else n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            v = val(n.operand)
            if isinstance(v, str):
                raise _Unknown
            return -v
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = val(n.left), val(n.right)
            if isinstance(a, str) or isinstance(b, str):
                raise _Unknown
            if isinstance(n.op, ast.Add):
                return a + b
            if isinstance(n.op, ast.Sub):
                return a - b
            if isinstance(n.op, ast.Mult):
                return a * b
            if not b:
                raise _Unknown
            return a / b
        if isinstance(n, ast.Name):
            return scalar(n.id)
        raise _Unknown
    return ev(node)


def _live_scalar(mods):
    import numpy as np

    def scalar(name):
        for p in LOOKUP_ORDER:
            m = mods.get(p)
            if m is None or name not in m.varlist():
                continue
            if m.isdynamic(name):
                raise _Unknown
            a = np.asarray(getattr(m, name))
            if a.size != 1:
                raise _Unknown
            x = a.ravel()[0]
            if isinstance(x, (bytes, np.bytes_)):
                return bytes(x).decode("latin-1").rstrip(" \x00")
            return x.item() if hasattr(x, "item") else x
        raise _Unknown
    return scalar


def _doc_scalar(doc):
    """scalar(name) at a snapshot's reference allocation: the snapshot's scalars (a string as its one element) with
    the reference allocation's settings over them; raises _Unknown for a name it does not hold as a scalar (excluded
    names, arrays)."""
    ref = {}
    for pkg, name, idx, value in doc.get("reference_allocation", []):
        if idx is None and value != "absent":
            ref[name] = value

    def scalar(name):
        if name in ref:
            return ref[name]
        for p in LOOKUP_ORDER:
            e = doc["variables"].get("%s.%s" % (p, name))
            if e is None:
                continue
            if e["dynamic"] or "value" not in e:
                raise _Unknown
            shape, flat = _elements(e["value"], e["type"])
            if len(flat) != 1:
                raise _Unknown
            x = flat[0]
            return x.rstrip() if isinstance(x, str) else x
        raise _Unknown
    return scalar


def derived_in_setup(rule, live, refs):
    """Whether a derived_when rule's part is left to setup by finish_restore: its condition holds, or cannot be
    evaluated, in the live case (setup derives it); or the rule is on the allocate path and its condition held, or
    cannot be evaluated, at a snapshot's reference allocation (the snapshot's value there was derived from the
    reference settings, not a default)."""
    if eval_condition(rule["condition"], live) is not False:
        return True
    if rule["path"].split(">")[0].strip() == "allocate":
        return any(eval_condition(rule["condition"], f) is not False for f in refs)
    return False


def lower_bounds(dimension):
    """Fortran lower bounds of a Forthon Dimension text such as '(2,0:nx+1,nisp)' -> [1, 0, 1]; None for a bound
    that is not an integer literal."""
    text = dimension.strip()
    if not (text.startswith("(") and text.endswith(")")):
        return None
    dims, depth, cur = [], 0, ""
    for ch in text[1:-1]:
        if ch == "," and depth == 0:
            dims.append(cur)
            cur = ""
            continue
        depth += ch == "("
        depth -= ch == ")"
        cur += ch
    dims.append(cur)
    out = []
    for d in dims:
        if ":" in d:
            try:
                out.append(int(d.split(":", 1)[0].strip()))
            except ValueError:
                return None
        else:
            out.append(1)
    return out


def part_index(part, lbounds, shape):
    """A numpy index (tuple) for a rule's part such as '(1,:,:)' or '(:,:,0)' (Fortran indices), or None for the
    whole array ('all', or a part that cannot be mapped)."""
    if part.strip() == "all" or lbounds is None or len(lbounds) != len(shape):
        return None
    p = part.strip()
    if not (p.startswith("(") and p.endswith(")")):
        return None
    items = [x.strip() for x in p[1:-1].split(",")]
    if len(items) != len(shape):
        return None
    idx = []
    for item, lb, n in zip(items, lbounds, shape):
        if item == ":":
            idx.append(slice(None))
            continue
        try:
            i = int(item) - lb
        except ValueError:
            return None
        if not 0 <= i < n:
            return None
        idx.append(i)
    return tuple(idx)


# ---------------------------------------------------------------------------------------------------------------------
# The data

def known_tags():
    schema = _schema()
    d = schema.data_path("snapshots")
    return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json") and f != "dev.json")


def _load_snapshot(name):
    schema = _schema()
    return schema.load(schema.data_path("snapshots", name + ".json"))


def resolve_tag(target):
    tags = known_tags()
    for t in (target, "v" + target, target[1:] if target.startswith("v") else None):
        if t in tags:
            return t
    raise Exception("unknown version %r: the known tags are %s (or pass a save written with its provenance group)"
                    % (target, ", ".join(tags)))


def snapshot_from_entries(entries, uedge_ver=None, changes=None, snapshots=None):
    """(label, doc) of the defaults of the build whose change-log history is `entries` (a save's provenance list):
    the shipped snapshot with the same list, else the nearest shipped snapshot whose list holds it, with its extra
    entries undone in reverse id order. Raises when the list names ids this change log lacks or no snapshot holds
    it."""
    schema = _schema()
    changes = changes or schema.load(schema.data_path("changes.json"))
    byid = {e["id"]: e for e in changes["entries"]}
    want = set(entries)
    unknown = sorted(want - set(byid))
    if unknown:
        raise Exception("the save names change-log entries this build does not know (%s): it was written by a newer "
                        "or another build; name the version instead, restore_version('<tag>')" % ", ".join(unknown))
    if snapshots is None:
        snapshots = {t: _load_snapshot(t) for t in known_tags() + ["dev"]}
    exact = [t for t, d in snapshots.items() if set(d.get("entries", [])) == want]
    if exact:
        exact.sort(key=lambda t: (t == "dev", snapshots[t].get("uedge_version") != uedge_ver, t))
        return exact[0], snapshots[exact[0]]
    supers = [t for t, d in snapshots.items() if set(d.get("entries", [])) >= want]
    if not supers:
        raise Exception("no shipped snapshot holds the save's history (%d entries): name the version instead, "
                        "restore_version('<tag>')" % len(want))
    supers.sort(key=lambda t: (len(set(snapshots[t]["entries"]) - want), t != "dev", t))
    base = supers[0]
    doc = copy.deepcopy(snapshots[base])
    extra = sorted(set(doc["entries"]) - want, reverse=True)
    for i in extra:
        _undo(doc, byid[i])
    doc["entries"] = [e for e in doc["entries"] if e in want]
    return "%s minus %s" % (base, ",".join(sorted(extra))), doc


def _undo(doc, e):
    vs, k = doc["variables"], e["kind"]
    if k in ("default-changed", "type-changed") and e["var"] in vs:
        vs[e["var"]] = dict(vs[e["var"]], value=e["old"])
        vs[e["var"]].pop("unreadable", None)
        if k == "type-changed":
            vs[e["var"]]["type"] = e["old_type"]
    elif k == "added" and "var" in e:
        vs.pop(e["var"], None)
    elif k == "added":
        pkg, name = e["routine"].split(".", 1)
        r = doc["packages"].get(pkg, {}).get("routines", [])
        if name in r:
            r.remove(name)
    elif k == "removed":
        typ = "integer" if isinstance(e["neutral_then"], int) else "double"
        if isinstance(e["neutral_then"], str):
            typ = "character"
        vs[e["var"]] = {"attrs": [], "dynamic": False, "group": "", "type": typ, "value": e["neutral_then"]}
    elif k == "renamed" and e["new_name"] in vs:
        vs[e["old_name"]] = vs.pop(e["new_name"])
    elif k == "model-removed":
        for r in e["routines"]:
            pkg, name = r.split(".", 1)
            lst = doc["packages"].setdefault(pkg, {"routines": []})["routines"]
            if name not in lst:
                lst.append(name)
                lst.sort()


# ---------------------------------------------------------------------------------------------------------------------
# The report

class Message(object):
    def __init__(self, ids, kind, text, level):
        self.ids, self.kind, self.text, self.level = list(ids), kind, text, level

    def __str__(self):
        return "%s %s%s: %s" % (PREFIX, ",".join(self.ids) + " " if self.ids else "", self.kind, self.text)

    def __repr__(self):
        return "Message(%r)" % str(self)


class Report(object):
    """What a restore phase did (or would do with apply=False). Attributes:

    target, phase ('restore_version', 'finish_restore' or 'check_settings'), applied; ``set`` {name: {'from', 'to',
    'ids', 'how'}} ('set', 'converted', 'neutral', 'deck' for elements left as the deck set them); ``pending``
    {name: ids}: dynamic arrays for finish_restore; ``deck`` {name: (elements the deck set, elements)}; ``neutral``:
    names added since T at their presumed-neutral default (reported as one count); ``routines_added``: routines R
    has and T lacks (one count); ``warnings`` and ``info``:
    Messages (model-removed warnings first); ``unaccounted``: differences no change-log entry explains; ``unused``:
    entries of the symmetric difference that explain no difference (cancelling pairs);
    ``untracked_reclassified``: ``reclassified`` entries whose variable neither snapshot tracks (a tracked -> derived
    change backfilled after the tag snapshots were taken), listed apart from ``unused`` and not counted in it.
    """

    def __init__(self, target, phase, applied):
        self.target, self.phase, self.applied = target, phase, applied
        self.set, self.pending, self.deck = {}, {}, {}
        self.neutral, self.warnings, self.info, self.unaccounted, self.unused = [], [], [], [], []
        self.untracked_reclassified = []
        self.routines_added = []
        self.header = None

    def warn(self, ids, kind, text):
        self.warnings.append(Message(ids, kind, text, "warning"))

    def note(self, ids, kind, text):
        self.info.append(Message(ids, kind, text, "info"))

    @property
    def messages(self):
        """Every message in print order: model-removed warnings, other warnings, set, info."""
        mr = [m for m in self.warnings if m.kind == "model-removed"]
        other = [m for m in self.warnings if m.kind != "model-removed"]
        sets = [Message(v["ids"], v["how"], "%s %s -> %s" % (n, v["from"], v["to"]), "set")
                for n, v in sorted(self.set.items())]
        pend = [Message(ids, "pending", "%s (dynamic; set by finish_restore where the deck leaves it)" % n, "set")
                for n, ids in sorted(self.pending.items())]
        return mr + other + sets + pend + self.info

    def __str__(self):
        lines = []
        if self.header:
            lines.append("%s %s" % (PREFIX, self.header))
        lines += [str(m) for m in self.messages]
        if self.neutral:
            lines.append("%s %d inputs added since %s left at their presumed-neutral defaults (Report.neutral)"
                         % (PREFIX, len(self.neutral), self.target))
        if self.routines_added:
            lines.append("%s %d Python-callable routines added since %s (Report.routines_added)"
                         % (PREFIX, len(self.routines_added), self.target))
        if self.unused:
            lines.append("%s %d change-log entries between the versions cancel out or change nothing tracked "
                         "(Report.unused)" % (PREFIX, len(self.unused)))
        if self.untracked_reclassified:
            lines.append("%s %d reclassified entries concern names neither version tracks (Report.untracked_reclassified)"
                         % (PREFIX, len(self.untracked_reclassified)))
        return "\n".join(lines)

    def __repr__(self):
        return "<Report %s %s: %d set, %d pending, %d warnings, %d unaccounted>" % (
            self.phase, self.target, len(self.set), len(self.pending), len(self.warnings), len(self.unaccounted))


# ---------------------------------------------------------------------------------------------------------------------
# Planning: pure Python on the documents

def _subjects(e):
    out = [e[k] for k in NAME_KEYS if k in e]
    return out + list(e.get("routines", []))


def plan(t_doc, r_doc, changes, exclusions, label, case=None, report=None):
    """The Report of a restore from R (r_doc, the running build's snapshot) to T (t_doc), without applying anything.

    Report.set holds scalars and static arrays to set, Report.pending the dynamic ones, each with its target value in
    Report._targets. case: lookup(name) of the case's current values for model-removed selection (None: T's only)."""
    schema = _schema()
    rep = report or Report(label, "restore_version", False)
    rep._targets = {}
    byid = {e["id"]: e for e in changes["entries"]}
    t_ids, r_ids = set(t_doc.get("entries", [])), set(r_doc.get("entries", []))
    sym = sorted((t_ids ^ r_ids) & set(byid))
    for i in sorted((t_ids ^ r_ids) - set(byid)):
        rep.warn([], "unknown-entry", "%s is in one history but not in this change log" % i)
    explains = {}
    for i in sym:
        for s in _subjects(byid[i]):
            explains.setdefault(s, []).append(i)
    used = set()
    excluded = schema.excluded(exclusions)
    tv, rv = t_doc["variables"], r_doc["variables"]

    def ids_for(*names):
        out = sorted(set(i for n in names for i in explains.get(n, [])))
        used.update(out)
        return out

    def target(name, value, typ, ids, how):
        re_ = rv[name]
        if re_["dynamic"]:
            rep.pending[name] = ids
            rep._targets[name] = (value, typ, how)
        else:
            rep.set[name] = {"from": _show(re_.get("value"), re_["type"]), "to": _show(value, re_["type"]),
                             "ids": ids, "how": how}
            rep._targets[name] = (value, typ, how)

    def set_value(name, value, typ, ids, how="set"):
        """Queue T's value (of type typ) for R's variable, converting when lossless."""
        re_ = rv[name]
        ok, v = convert(value, typ, re_["type"])
        if not ok:
            rep.warn(ids, "type-changed", "%s: T's value %s (%s) cannot be converted to %s without loss; left at %s"
                     % (name, _show(value, typ), typ, re_["type"], _show(re_.get("value"), re_["type"])))
            return
        conv = _kind_of(typ) != _kind_of(re_["type"])
        rshape = tuple(re_["value"]["shape"]) if isinstance(re_.get("value"), dict) else None
        vshape = tuple(v["shape"]) if isinstance(v, dict) else None
        if not re_["dynamic"] and rshape != vshape:
            u, x = _uniform(v, re_["type"])
            if not u:
                rep.warn(ids, "shape-changed", "%s: T's value %s does not fit R's shape %s; left at %s" % (
                    name, _show(v, re_["type"]), list(rshape or []), _show(re_.get("value"), re_["type"])))
                return
            v = {"shape": list(rshape), "fill": x} if rshape else x
            conv = True
        if conv:
            how = "converted" if how == "set" else how + ", converted"
        target(name, v, re_["type"], ids, how)

    # Variables in both
    for name in sorted(set(tv) & set(rv)):
        te, re_ = tv[name], rv[name]
        if "value" not in te:
            if "value" in re_:
                ids = ids_for(name)
                rep.warn(ids, "unreadable", "%s was unreadable in T (%s); left at R's %s" % (
                    name, te["unreadable"], _show(re_["value"], re_["type"])))
                if not ids:
                    rep.unaccounted.append(name)
            continue
        if "value" in re_ and same_value(te["value"], re_["value"], te["type"], re_["type"]):
            continue
        ids = ids_for(name)
        if not ids:
            rep.unaccounted.append(name)
        if "value" not in re_ and not re_["dynamic"]:
            rep.warn(ids, "unreadable", "%s is unreadable in R (%s); T's %s not set" % (
                name, re_["unreadable"], _show(te["value"], te["type"])))
            continue
        set_value(name, te["value"], te["type"], ids)

    # Added after T: R has it, T does not
    for name in sorted(set(rv) - set(tv)):
        re_ = rv[name]
        ids = ids_for(name)
        if not ids:
            rep.unaccounted.append(name)
            continue
        ren = [i for i in ids if byid[i]["kind"] == "renamed" and byid[i]["new_name"] == name
               and byid[i]["old_name"] in tv]
        if ren:
            old = tv[byid[ren[-1]]["old_name"]]
            if "value" in old:
                set_value(name, old["value"], old["type"], ids)
            continue
        added = [i for i in ids if byid[i]["kind"] == "added" and byid[i].get("var") == name]
        if not added:
            rep.warn(ids, "added", "%s: no added entry gives its neutral value; left at R's %s" % (
                name, _show(re_.get("value"), re_["type"])))
            continue
        e = byid[added[-1]]
        status = e.get("neutral_status", "presumed")
        typ = "integer" if isinstance(e["neutral"], int) else re_["type"]
        if status == "presumed" and "value" in re_ and same_value(e["neutral"], re_["value"], typ, re_["type"]):
            rep.neutral.append(name)
            continue
        if status != "presumed":
            rep.warn(ids, "added", "%s added after %s with neutrality %s: set to its neutral value %s (R's default %s)"
                     % (name, label, status, _show(e["neutral"], typ), _show(re_.get("value"), re_["type"])))
        set_value(name, e["neutral"], typ, ids, how="neutral")

    # Removed after T: T has it, R does not
    for name in sorted(set(tv) - set(rv)):
        te = tv[name]
        ids = ids_for(name)
        if name in excluded:
            rep.note(ids, "excluded", "%s is tracked in T but excluded at R (%s); not restored" % (
                name, excluded[name]))
            continue
        if not ids:
            rep.unaccounted.append(name)
            continue
        if any(byid[i]["kind"] == "renamed" and byid[i]["old_name"] == name for i in ids):
            continue  # restored under its new name
        rem = [i for i in ids if byid[i]["kind"] == "removed" and byid[i]["var"] == name]
        tval = te.get("value")
        if rem:
            e = byid[rem[-1]]
            if tval is not None and same_value(tval, e["neutral_then"], te["type"], te["type"]):
                rep.note(ids, "removed", "%s removed after %s at its neutral value %s (last in %s)" % (
                    name, label, _show(tval, te["type"]), ", ".join(e["last_tags"])))
            else:
                rep.warn(ids, "removed", "%s = %s in %s, removed since (neutral then %s; last in %s): not restorable"
                         % (name, _show(tval, te["type"]), label, _show(e["neutral_then"], te["type"]),
                            ", ".join(e["last_tags"])))
        else:
            rep.warn(ids, "removed", "%s = %s in %s is gone from R: not restorable" % (
                name, _show(tval, te["type"]), label))

    # Routines
    for p in sorted(set(t_doc["packages"]) | set(r_doc["packages"])):
        tr = set(t_doc["packages"].get(p, {}).get("routines", []))
        rr = set(r_doc["packages"].get(p, {}).get("routines", []))
        for r in sorted(tr ^ rr):
            full = "%s.%s" % (p, r)
            if not ids_for(full):
                rep.unaccounted.append(full)
            elif r in rr:
                rep.routines_added.append(full)

    # model-removed and equivalent entries; behaviour-changed
    lookups = [("T's settings", _doc_lookup(t_doc))] + ([("the case's", case)] if case else [])
    warned = _model_removed(rep, [byid[i] for i in sym if byid[i]["kind"] == "model-removed"], lookups, changes,
                            r_ids, label)
    rep._warned = warned
    for i in sym:
        e = byid[i]
        if e["kind"] == "behaviour-changed":
            side = "since" if i in r_ids else "only in"
            rep.note([i], "behaviour-changed", "(%s %s) %s" % (side, label, e["summary"]))
            used.add(i)
        elif e["kind"] == "model-removed":
            used.add(i)
    rep.untracked_reclassified = [i for i in sym if i not in used and byid[i]["kind"] == "reclassified"
                                  and byid[i]["var"] not in tv and byid[i]["var"] not in rv]
    rep.unused = [i for i in sym if i not in used and i not in rep.untracked_reclassified]
    for n in rep.unaccounted:
        rep.warn([], "unaccounted", "%s differs between %s and R and no change-log entry explains it" % (n, label))
    return rep


def _model_removed(rep, entries, lookups, changes, r_ids, label, already=(), notes=True):
    """One warning per model-removed entry a lookup selects (or an info line when nothing selects it); returns the
    ids warned. An equivalent entry in R's history that replaces it is listed instead of a warning."""
    eqs = {}
    for e in changes["entries"]:
        if e["kind"] == "equivalent" and e["id"] in r_ids:
            eqs.setdefault(e["replaces"] if isinstance(e["replaces"], str) else tuple(e["replaces"]), []).append(e)
    warned = []
    for e in entries:
        if e["id"] in already:
            continue
        by = []
        sb = e["selected_by"]
        if sb == "unknown":
            by = ["selected_by unknown"]
        else:
            for item in sb:
                for who, lookup in lookups:
                    try:
                        if selector_holds(item, lookup):
                            by.append("%s by %s" % (item, who))
                    except ValueError as err:
                        by.append("%s cannot be read (%s)" % (item, err))
        where = "last in %s; archive %s" % (", ".join(e["last_tags"]), e["archive"])
        routines = ", ".join(e["routines"]) or "(no routine)"
        if by:
            eq = eqs.get(e["id"], [])
            if eq:
                rep.note([e["id"]] + [x["id"] for x in eq], "equivalent", "%s replaced by proven settings %s" % (
                    routines, eq[-1]["settings"]))
                rep._equivalents = getattr(rep, "_equivalents", []) + [eq[-1]]
                continue
            rep.warn([e["id"]], "model-removed", "%s selected (%s); removed from this build (%s); %s" % (
                routines, "; ".join(by), where, e["reason"]))
            warned.append(e["id"])
        elif notes:
            rep.note([e["id"]], "model-removed", "%s removed (%s); no setting selects it" % (routines, where))
    return warned


# ---------------------------------------------------------------------------------------------------------------------
# Applying

def _mods():
    import uedge
    schema = _schema()
    return {p: getattr(uedge, p) for p in schema.PACKAGES if getattr(uedge, p, None) is not None}


def _np_value(value, typ, shape=None):
    """numpy array (Fortran-ordered elements reshaped) of an encoded value, at `shape` for a uniform one."""
    import numpy as np
    vshape, flat = _elements(value, typ)
    kind = _kind_of(typ)
    dt = {"int": np.int64, "float": np.float64, "complex": np.complex128, "str": object}[kind]
    if vshape is None and shape is None:
        return np.asarray(flat[0], dtype=dt)
    if shape is not None and tuple(shape) != tuple(vshape or ()):
        u, x = _uniform(value, typ)
        if not u:
            return None
        return np.full(shape, x, dtype=dt)
    return np.asarray(flat, dtype=dt).reshape(vshape, order="F")


def _assign(mod, name, arr, mask=None):
    """Set a Forthon variable from a numpy value; string arrays are set whole (blank-padded, never NUL-padded:
    uedge-gotchas.md)."""
    import numpy as np
    cur = getattr(mod, name)
    if isinstance(cur, np.ndarray) and cur.ndim > 0:
        if cur.dtype.kind in "SU":
            new = np.array([x.decode("latin-1") if isinstance(x, bytes) else str(x) for x in cur.ravel()],
                           dtype=object).reshape(cur.shape)
            src = arr if mask is None else np.where(mask, arr, new)
            setattr(mod, name, [str(x) for x in np.asarray(src).ravel()] if cur.ndim == 1 else src.tolist())
            return
        if mask is None:
            cur[...] = arr
        else:
            cur[mask] = np.asarray(arr)[mask]
        return
    v = arr.item() if hasattr(arr, "item") else arr
    setattr(mod, name, v)


def _apply_static(rep, mods):
    for name in sorted(rep.set):
        value, typ, how = rep._targets[name]
        pkg, var = name.split(".", 1)
        mod = mods[pkg]
        cur = getattr(mod, var)
        import numpy as np
        shape = np.asarray(cur).shape if np.asarray(cur).ndim else None
        _assign(mod, var, _np_value(value, typ, shape))


def _apply_equivalents(rep, mods):
    for e in getattr(rep, "_equivalents", []):
        settings = e["settings"]
        items = settings.items() if isinstance(settings, dict) else []
        if isinstance(settings, list):
            items = []
            for s in settings:
                name, index, op, lit = parse_selector(s)
                items.append((name if index is None else "%s[%d]" % (name, index), lit))
        for name, value in items:
            m = re.match(r"^(\w+)\.(\w+)(?:\[(-?\d+)\])?$", name)
            pkg, var, index = m.group(1), m.group(2), m.group(3)
            if index is None:
                setattr(mods[pkg], var, value)
            else:
                getattr(mods[pkg], var)[int(index)] = value


def _load_data(changes=None, exclusions=None, r_doc=None):
    schema = _schema()
    return (changes or schema.load(schema.data_path("changes.json")),
            exclusions or schema.load(schema.data_path("exclusions.json")),
            r_doc or _load_snapshot("dev"))


def _resolve(target, changes):
    """(label, T's snapshot) of a tag or a save."""
    if not isinstance(target, str) and not hasattr(target, "__fspath__"):
        raise Exception("restore_version: a tag name or a save file expected, got %r" % (target,))
    path = os.fspath(target)
    if os.path.isfile(path):
        if __package__:
            from .provenance import read_provenance
        else:  # loaded by path (tests): read_provenance's attributes only
            read_provenance = _read_provenance_attrs
        prov = read_provenance(path)
        entries = (prov or {}).get("attrs", {}).get("entries")
        if not isinstance(entries, list):
            raise Exception("%s has no provenance group with an entry list (written before T258, or by a tool that "
                            "does not write it): name the version instead, restore_version('<tag>'); the known tags "
                            "are %s" % (path, ", ".join(known_tags())))
        uver = prov["attrs"].get("uedge_ver")
        label, doc = snapshot_from_entries(entries, uedge_ver=uver, changes=changes)
        return "%s (save, uedge_ver %s, as %s)" % (os.path.basename(path), uver, label), doc
    if os.sep in path or path.lower().endswith((".h5", ".hdf5")):
        raise Exception("restore_version: no such save file %r (a tag name has no path separator or .h5 suffix); "
                        "the known tags are %s" % (path, ", ".join(known_tags())))
    tag = resolve_tag(path)
    return tag, _load_snapshot(tag)


def _read_provenance_attrs(path):
    import h5py
    with h5py.File(path, "r") as hf:
        if "provenance" not in hf:
            return None
        attrs = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in hf["provenance"].attrs.items()}
    if isinstance(attrs.get("entries"), str):
        attrs["entries"] = json.loads(attrs["entries"])
    return {"attrs": attrs, "files": {}}


def restore_version(target, apply=True, quiet=False, _data=None):
    """Phase 1 of a restore to `target` (a release tag such as 'v8.1.1-patch.0', or a save with a provenance group):
    call before the deck. Sets every tracked scalar and static array whose value differs between T and the running
    build R (converting types when lossless), sets inputs added since T to their neutral values, keeps the dynamic
    arrays pending for finish_restore(), warns for every removed model T's or the case's settings select, and prints
    and returns the Report. apply=False only reports. Raises a plain Exception for an unknown tag (listing the known
    ones) or a save without a provenance group."""
    global _session
    changes, exclusions, r_doc = _load_data(*(_data or ()))
    label, t_doc = _resolve(target, changes) if not isinstance(target, dict) else (target.get("tag", "T"), target)
    mods = _mods() if apply else None
    rep = Report(label, "restore_version", apply)
    r_name = _text(mods["bbb"].uedge_ver) if mods else "R"
    last = changes["entries"][-1]["id"] if changes["entries"] else "none"
    rep.header = "restore_version(%r): inputs of %s on %s (change log %s)%s; results can still differ where code " \
                 "changed (behaviour-changed below)" % (os.fspath(target) if not isinstance(target, dict) else label,
                                                         label, r_name, last, "" if apply else ", not applied")
    plan(t_doc, r_doc, changes, exclusions, label, case=_live_lookup(mods) if mods else None, report=rep)
    if apply:
        _apply_static(rep, mods)
        _apply_equivalents(rep, mods)
        _session = {"label": label, "t_doc": t_doc, "r_doc": r_doc, "changes": changes, "exclusions": exclusions,
                    "pending": dict(rep.pending), "targets": {n: rep._targets[n] for n in rep.pending},
                    "warned": set(rep._warned)}
    if not quiet:
        print(rep)
    return rep


def finish_restore(quiet=False):
    """Phase 2 of the last restore_version: call after the deck (and its bbb.allocate(), which this calls again).
    Each pending dynamic array takes T's value in the elements the deck left at R's default; the elements the deck set
    are reported, the parts of derived_when rules are left to allocate/ueinit (derived_in_setup), and a non-uniform
    default whose dimensions differ from the snapshot's is warned. Calls
    bbb.allocate() again when it set anything, then check_settings for removed models the deck selects. Prints and
    returns the Report; raises when no restore_version is pending."""
    global _session
    import numpy as np
    s = _session
    if s is None:
        raise Exception("finish_restore: no restore_version(...) is pending in this process")
    mods = _mods()
    rep = Report(s["label"], "finish_restore", True)
    rep.header = "finish_restore(): dynamic arrays of %s" % s["label"]
    mods["bbb"].allocate()
    rules = s["exclusions"].get("derived_when", {})
    scalar = _live_scalar(mods)
    ref_scalars = [_doc_scalar(s["t_doc"]), _doc_scalar(s["r_doc"])]
    rv = s["r_doc"]["variables"]
    changed = False
    for name in sorted(s["pending"]):
        ids = s["pending"][name]
        value, typ, how = s["targets"][name]
        pkg, var = name.split(".", 1)
        mod = mods[pkg]
        if not mod.allocated(var):
            rep.warn(ids, "unallocated", "%s is not allocated after allocate(); T's %s not set" % (
                name, _show(value, typ)))
            continue
        cur = np.array(getattr(mod, var))
        shape = cur.shape
        tval = _np_value(value, typ, shape)
        rval = _np_value(rv[name]["value"], rv[name]["type"], shape) if "value" in rv[name] else None
        if tval is None or rval is None:
            rep.warn(ids, "dimensions", "%s: %s's default is not uniform and its dimensions %s differ from the "
                     "snapshot's; left as it is" % (name, "T" if tval is None else "R", list(shape)))
            continue
        if cur.dtype.kind in "SU":
            curs = np.array([x.decode("latin-1") if isinstance(x, bytes) else str(x) for x in cur.ravel()],
                            dtype=object).reshape(shape)
            untouched = np.vectorize(lambda a, b: _eq(str(a).rstrip(" \x00"), str(b)))(curs, rval)
        else:
            untouched = (cur == rval) | ((cur != cur) & (rval != rval))
        derived = np.zeros(shape, dtype=bool)
        lb = None
        for r in rules.get(name, {}).get("rules", []):
            if not derived_in_setup(r, scalar, ref_scalars):
                continue
            if lb is None:
                lb = lower_bounds(_dimension(mod, var))
            idx = part_index(r["part"], lb, shape)
            if idx is None:
                derived[...] = True
            else:
                derived[idx] = True
        settable = untouched & ~derived
        deck = ~untouched & ~derived
        if settable.any() and not np.array_equal(np.where(settable, tval, cur), cur):
            _assign(mod, var, tval, mask=settable)
            changed = True
        rep.set[name] = {"from": _show(rv[name]["value"], rv[name]["type"]), "to": _show(value, typ), "ids": ids,
                         "how": "%s (%d of %d elements%s%s)" % (
                             how, int(settable.sum()), settable.size,
                             ", %d set by the deck" % int(deck.sum()) if deck.any() else "",
                             ", %d derived in setup" % int(derived.sum()) if derived.any() else "")}
        if deck.any():
            rep.deck[name] = (int(deck.sum()), int(deck.size))
    if changed:
        mods["bbb"].allocate()
    rep._warned = []
    check_settings(report=rep, already=s["warned"], mods=mods, changes=s["changes"], r_doc=s["r_doc"])
    _apply_equivalents(rep, mods)
    _session = None
    if not quiet:
        print(rep)
    return rep


def _text(v):
    """A Forthon string (a bytes array or scalar) as str without trailing blanks or NULs."""
    import numpy as np
    x = np.asarray(v).ravel()[0] if np.asarray(v).size else b""
    return (x.decode("latin-1") if isinstance(x, bytes) else str(x)).rstrip(" \x00")


def _dimension(mod, var):
    """The Dimension line of Forthon's listvar, such as '(2,0:nx+1,nisp)'."""
    for line in mod.listvar(var).splitlines():
        if line.startswith("Dimension:"):
            return line.split(":", 1)[1].strip()
    return ""


def check_settings(quiet=False, report=None, already=(), mods=None, changes=None, r_doc=None):
    """Warn for every model removed from this build (a model-removed entry in its history) that the case's current
    settings select, one warning per entry. Callable from any deck; both restore phases call it. Prints (unless
    quiet, or called inside a restore) and returns the Report."""
    mods = mods or _mods()
    changes = changes or _load_data()[0]
    r_doc = r_doc or _load_snapshot("dev")
    rep = report or Report("the case", "check_settings", True)
    if report is None:
        rep.header = "check_settings(): removed models the current settings select"
    r_ids = set(r_doc.get("entries", []))
    mr = [e for e in changes["entries"] if e["kind"] == "model-removed" and e["id"] in r_ids]
    warned = _model_removed(rep, mr, [("the case's settings", _live_lookup(mods))], changes, r_ids, rep.target,
                            already=already, notes=False)
    rep._warned = list(getattr(rep, "_warned", [])) + warned
    if report is None and not quiet:
        print(rep)
    return rep
