"""The data check of the version-compatibility record (epic T159 7.4, ticket T261).

Usage (from anywhere; PR_BODY holds the PR description, or pass --body-file):
    python tools/compat/check_defaults.py check --base REV --head REV [--repo PATH] [--body-file FILE]
                                                [--summary FILE] [--json FILE]

check reads the compat data of the PR as data: it computes the merge base M of --base and --head once, lists the
changed paths from M to the head (git diff --no-renames), and reads src/uedge/compat/data/snapshots/dev.json,
changes.json and exclusions.json at M and at the head with git cat-file (and dev.json and exclusions.json at the
commit a backfill names and its first parent). It never imports, runs or checks out code of the head:
compat-guard.yml runs the default branch's copy of this script on pull_request_target, and this script loads the
schema (src/uedge/compat/schema.py) from its own tree, never from the head. It imports the standard library only (ast
parses a selected_by item, as T257 does, never evaluating it). The PR description is read without its HTML comments
and fenced code blocks; every printed line has its control characters escaped (\\x0a).

Rules (epic 7.4 and 11 (a)-(h)); each failure is an error line, and a missing entry also prints its skeleton:

    documents     the head's dev.json, changes.json and exclusions.json validate with this tree's schema (ids
                  unique and consecutive from C0001); none is deleted; the head's dev.json records the SHA-256 of
                  the head's exclusions.json when the merge base's pair agreed (dev.json regenerated)
    (e) history   the head's entries start with the merge base's, same ids in the same places; an old entry's field
                  changes only to fill an unknown: a field whose old value is "unknown", or commit null (or absent)
                  set; filling neutral_status also lets neutral and default change
    (a)(b)        every difference between the two dev.json (a tracked variable added, removed, its type or its
                  value (or unreadable reason) changed; a routine added or removed; group, attrs and dynamic are
                  metadata) is explained by a new entry with the head's end state: added (var: default or neutral
                  equals the head value; routine), removed, default-changed (old and new), type-changed (both
                  types and values), model-removed (routines), renamed (old_name gone, new_name added),
                  reclassified (a variable leaving or entering the tracked set); a new removal entry (removed,
                  model-removed routine, renamed old_name) of a name still in the head's dev.json fails
    (c) tombstones  the latest entry per name, among the entries of the merge base's dev.json (the tip's history),
                  decides whether a name is tombstoned (removed, model-removed routines, renamed old_name) or live
                  (added, default-changed, type-changed, reclassified, renamed new_name); a name new to the head
                  (not a variable, routine or excluded name at the merge base) that is tombstoned fails. A
                  model-removed entry's selected_by item "pkg.name == literal" (or "=") tombstones that value: a
                  head default the item selects (any element; with "pkg.name[i]" the element i) where the merge
                  base's did not fails; items with another operator are listed as not checkable
    selectors     every selected_by item of a new entry, or of an old entry whose selected_by the PR changes (every
                  entry when changes.json is new), follows T257's grammar (restore.parse_selector): pkg.name OP
                  literal or pkg.name[i] OP literal (i a Python index of the C-order elements), OP one of == != < <=
                  > >= (a single = reads as ==), literal a number or a quoted string; an item outside it fails
    (f) classes   a name's class is tracked (a dev.json variable) or its exclusions.json class; a name whose class
                  changes between the merge base and the head needs a new reclassified entry with old_class and
                  new_class as moved (and value_at_change equal to the tracked side's value); a reclassified entry
                  for a name with no class at the merge base fails (a new name is added); a name new to
                  exclusions.json needs none; other exclusions.json edits (basis, group, tags, rule maps) are notes.
                  A backfill, a reclassified entry for a move the PR does not make (the name already in new_class at
                  the merge base), names in commit the commit that made it: an ancestor of the merge base whose
                  compat data moves the name old_class -> new_class from its first parent, value_at_change the
                  tracked side's value there, and no other entry records the same move; else it fails
    (h) membership  the head's dev.json entries keep every id of the merge base's, name only existing ids, and hold
                  every new id, unless a tag snapshot the PR adds lists it (a v8-line release; the snapshot must
                  validate as a tag snapshot of this tree's schema and be snapshots/<tag>.json, else it is an error)
    (g) criteria  a change to src/uedge/compat/snapshot.py, src/uedge/compat/schema.py, exclusions.json, this
                  script, compat-guard.yml, compat-build-check.yml or the build check's tests/compat/build_check.py
                  and tests/compat/test_build_check.py needs the line Compat criteria: changed with a justification
                  (on the line, or the next non-empty one); Compat criteria: unchanged is no declaration
    (d) models    a change to a *.m, *.F90, *.f or *.v file outside tests/, or to src/uedge/*.py (not its
                  subpackages), or a new model-removed entry, needs the line Models removed: none, or
                  Models removed: <ids>, whose ids are exactly the new model-removed entries

A line matches with leading list markers, '>' and surrounding ** or backticks ignored; the keywords are exact; the
first such line counts. A dev.json difference is what seed_changes.diffs finds (Python == on the loaded JSON, so a
default moving 1 -> 1.0 or 0.0 -> -0.0 is no difference); an entry's old, new, neutral, default and value_at_change
match the documents by their canonical JSON text (1 != 1.0); a selector item compares as restore._holds does (Python
==, a number never equals a string, strings without trailing blanks or NULs).

Exit codes: 0 every rule holds, 1 a rule fails (or a head document does not parse), 2 usage (an unknown revision,
no merge base, no description, a document over 64 MiB).
"""
import argparse
import ast
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_FILE = os.path.join(HERE, "..", "..", "src", "uedge", "compat", "schema.py")

DATA = "src/uedge/compat/data/"
SNAPSHOTS = DATA + "snapshots/"
DEV = SNAPSHOTS + "dev.json"
CHANGES = DATA + "changes.json"
EXCLUSIONS = DATA + "exclusions.json"
DOCS = (DEV, CHANGES, EXCLUSIONS)
# What the build check sees and the judges themselves (epic 7.4; round-3 finding P3-m1): Compat criteria: changed.
# The build check's script and test joined the list with T262 (it runs the PR's own copy, on pull_request).
CRITERIA_PATHS = ("src/uedge/compat/snapshot.py", "src/uedge/compat/schema.py", EXCLUSIONS,
                  "tools/compat/check_defaults.py", ".github/workflows/compat-guard.yml",
                  ".github/workflows/compat-build-check.yml", "tests/compat/build_check.py",
                  "tests/compat/test_build_check.py")
MODEL_SUFFIXES = (".m", ".F90", ".f", ".v")
MODEL_PY_RE = re.compile(r"^src/uedge/[^/]+\.py$")  # src/uedge/*.py (epic 7.4): the package's own modules
CRITERIA, MODELS = "criteria", "models"
KEYWORDS = {CRITERIA: "Compat criteria: changed", MODELS: "Models removed:"}
MAX_BLOB = 64 * 2**20
TRACKED = "tracked"
TODO = "TODO"

PREFIX = re.compile(r"^\s*(?:>\s*)*(?:(?:[-*+]|\d+[.)])\s+)?")
PUNCT = " \t-:;,.–—"
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
ENTRY_ID_RE = re.compile(r"\bC\d{4}\b")
NONE_RE = re.compile(r"^none(?![A-Za-z0-9_])", re.IGNORECASE)
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
MAX_PAST = 20  # backfill commits read per run
# selected_by items: T257's grammar (src/uedge/compat/restore.py, parse_selector), mirrored with the standard library
SELECTOR_OPS = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}
SELECTOR_GRAMMAR = ("pkg.name OP literal or pkg.name[i] OP literal, OP one of == != < <= > >= (= reads as ==), "
                    "literal a number or a quoted string")


class CheckError(Exception):
    """A usage problem: exit 2."""


def load_schema(path=SCHEMA_FILE):
    """This tree's schema module, loaded by path (in CI the default branch's copy: never the head's)."""
    spec = importlib.util.spec_from_file_location("compat_check_schema", os.path.abspath(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------------------------------------------------
# git, as data only

def git(repo, *args):
    """stdout (bytes) of a git command in repo; never through a shell, never with external diff or textconv."""
    r = subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True)
    if r.returncode != 0:
        raise CheckError("git {} failed ({}): {}".format(" ".join(args), r.returncode,
                                                         r.stderr.decode(errors="replace").strip()))
    return r.stdout


def commit(repo, rev):
    try:
        return git(repo, "rev-parse", "--verify", "--quiet", rev + "^{commit}").decode().strip()
    except CheckError:
        raise CheckError("unknown revision {!r}".format(rev)) from None


def merge_base(repo, base, head):
    try:
        return git(repo, "merge-base", base, head).decode().strip()
    except CheckError:
        raise CheckError("{} and {} have no merge base".format(base[:12], head[:12])) from None


def name_status(repo, base, head):
    """[(status letter, path)] from base (the merge base) to head; renames are a delete and an add."""
    raw = git(repo, "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-status", "-z",
              "{}..{}".format(base, head)).decode()
    parts = raw.split("\0")
    return [(parts[i][0], parts[i + 1]) for i in range(0, len(parts) - 1, 2)]


def blob(repo, rev, path):
    """The bytes of path at rev, or None if it is not there; a file over MAX_BLOB is a usage error."""
    spec = "{}:{}".format(rev, path)
    r = subprocess.run(["git", "-C", str(repo), "cat-file", "-s", spec], capture_output=True)
    if r.returncode != 0:
        return None
    if int(r.stdout.decode().strip()) > MAX_BLOB:
        raise CheckError("{} at {} is over {} bytes".format(path, rev[:12], MAX_BLOB))
    r = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", spec], capture_output=True)
    return r.stdout if r.returncode == 0 else None


# ---------------------------------------------------------------------------------------------------------------------
# the PR description

def strip_noise(body):
    """The description without HTML comments (an unclosed one runs to the end) and fenced code blocks (``` or ~~~;
    an unclosed one runs to the end), as the yldot reference guard reads it."""
    body = re.sub(r"<!--.*?(?:-->|\Z)", "", body, flags=re.DOTALL)
    out, fence = [], None
    for line in body.splitlines():
        hit = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence is None and hit:
            fence = hit.group(1)
        elif fence is not None:
            if hit and hit.group(1)[0] == fence[0] and len(hit.group(1)) >= len(fence) \
                    and not line.strip().strip(fence[0]):
                fence = None
        else:
            out.append(line)
    return "\n".join(out)


def declaration(line):
    """(requirement, rest of the line) if the line is a declaration, else None."""
    s = PREFIX.sub("", line, count=1).lstrip("*`")
    for req, kw in KEYWORDS.items():
        if s.startswith(kw) and not s[len(kw):len(kw) + 1].isalnum():
            return req, s[len(kw):].lstrip("*`").strip(PUNCT + "*`")
    return None


def parse_declarations(body):
    """{requirement: text} of the first line of each declaration; an empty Compat criteria text takes the next
    non-empty line that is no declaration (its justification), a Models removed value stays on its own line."""
    lines = body.splitlines()
    out = {}
    for i, line in enumerate(lines):
        hit = declaration(line)
        if not hit or hit[0] in out:
            continue
        req, text = hit
        if not text and req == CRITERIA:
            nxt = next((x for x in lines[i + 1:] if x.strip()), "")
            if not declaration(nxt):
                text = PREFIX.sub("", nxt, count=1).strip(PUNCT + "*`")
        out[req] = text
    return out


def parse_models_removed(text):
    """("none", []) | ("ids", [C<NNNN>, ...]) | ("malformed", []) of a Models removed value."""
    t = text.strip().strip("*`").strip()
    if NONE_RE.match(t):
        return ("malformed", []) if ENTRY_ID_RE.search(t) else ("none", [])
    ids = ENTRY_ID_RE.findall(t)
    return ("ids", ids) if ids else ("malformed", [])


# ---------------------------------------------------------------------------------------------------------------------
# the data

def canon(v):
    return json.dumps(v, sort_keys=True)


def same(a, b):
    """Canonical JSON text equality (1 != 1.0, -0.0 != 0.0)."""
    return canon(a) == canon(b)


def var_state(snap, name):
    """None when the snapshot does not track the variable, else (type, value) with value the JSON value or
    {"unreadable": reason} (as tools/compat/seed_changes.py)."""
    e = snap["variables"].get(name)
    if e is None:
        return None
    return e["type"], (e["value"] if "value" in e else {"unreadable": e["unreadable"]})


def routines(snap):
    return {"%s.%s" % (p, r) for p, e in snap.get("packages", {}).items() for r in e.get("routines", [])}


def diffs(a, b):
    """[(what, name, kind)] from snapshot a to b: what "var" or "routine"; kind added, removed, type-changed or
    default-changed (variables), added or removed (routines); as tools/compat/seed_changes.py's diffs."""
    out = []
    for n in sorted(set(a["variables"]) | set(b["variables"])):
        sa, sb = var_state(a, n), var_state(b, n)
        if sa == sb:
            continue
        if sa is None:
            out.append(("var", n, "added"))
        elif sb is None:
            out.append(("var", n, "removed"))
        elif sa[0] != sb[0]:
            out.append(("var", n, "type-changed"))
        elif not same(sa[1], sb[1]):
            out.append(("var", n, "default-changed"))
    ra, rb = routines(a), routines(b)
    out += [("routine", n, "added") for n in sorted(rb - ra)]
    out += [("routine", n, "removed") for n in sorted(ra - rb)]
    return out


def explains(e, diff, a, b):
    """True when the new entry e explains the difference diff from snapshot a to b with b's end state."""
    what, name, kind = diff
    k = e.get("kind")
    if k == "renamed":
        return (kind == "removed" and e.get("old_name") == name) or (kind == "added" and e.get("new_name") == name)
    if what == "routine":
        if kind == "added":
            return k == "added" and e.get("routine") == name
        return k == "model-removed" and name in (e.get("routines") or [])
    if e.get("var") != name:
        return False
    sa, sb = var_state(a, name), var_state(b, name)
    if k == "reclassified":
        return (kind == "removed" and e.get("old_class") == TRACKED) or \
               (kind == "added" and e.get("new_class") == TRACKED)
    if kind == "added":
        return k == "added" and same(e.get("default", e.get("neutral")), sb[1])
    if kind == "removed":
        return k == "removed"
    if kind == "type-changed":
        return k == "type-changed" and e.get("old_type") == sa[0] and e.get("new_type") == sb[0] \
            and same(e.get("old"), sa[1]) and same(e.get("new"), sb[1])
    return k == "default-changed" and same(e.get("old"), sa[1]) and same(e.get("new"), sb[1])


def name_events(e):
    """[(name, live)] that the entry sets, in order."""
    k = e.get("kind")
    if k == "added":
        return [(e.get("var") or e.get("routine"), True)]
    if k in ("default-changed", "type-changed", "reclassified"):
        return [(e.get("var"), True)]
    if k == "removed":
        return [(e.get("var"), False)]
    if k == "model-removed":
        return [(r, False) for r in (e.get("routines") or [])]
    if k == "renamed":
        return [(e.get("old_name"), False), (e.get("new_name"), True)]
    return []


def latest_state(entries, history=None):
    """{name: (id, live)} of the latest entry per name, in the order of entries, among the ids in history (all when
    None)."""
    out = {}
    for e in entries:
        if history is not None and e.get("id") not in history:
            continue
        for name, live in name_events(e):
            if isinstance(name, str):
                out[name] = (e.get("id"), live)
    return out


def _literal(node):
    """A number or a quoted string of a selector item (restore._literal)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str)) \
            and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant) \
            and isinstance(node.operand.value, (int, float)) and not isinstance(node.operand.value, bool):
        return -node.operand.value
    raise ValueError("not a number or a quoted string")


def parse_selector(text, name_re=None):
    """(name, index or None, op text, literal) of one selected_by item, read as T257's restore.parse_selector reads
    it (the text is parsed, never evaluated); ValueError when it is outside the grammar SELECTOR_GRAMMAR."""
    if not isinstance(text, str):
        raise ValueError("not text: %r" % (text,))
    name_re = name_re or load_schema().NAME_RE
    try:
        try:
            node = ast.parse(text.strip(), mode="eval").body
        except SyntaxError:  # "pkg.name = literal" reads as ==
            node = ast.parse(re.sub(r"(?<![=!<>])=(?!=)", "==", text.strip(), count=1), mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise ValueError("not an expression: %r" % text) from None
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in SELECTOR_OPS):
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
    if not name_re.match(name):
        raise ValueError("unknown package in %r" % text)
    return name, index, SELECTOR_OPS[type(node.ops[0])], _literal(node.comparators[0])


def _scalar(x, typ):
    """An encoded element as restore._scalar decodes it ("nan"/"inf"/"-inf" doubles, [re, im] complex)."""
    if isinstance(x, str) and not typ.startswith("character") and x in ("nan", "inf", "-inf"):
        return float(x)
    if "complex" in typ and isinstance(x, list) and len(x) == 2:
        return complex(_scalar(x[0], "double"), _scalar(x[1], "double"))
    return x


def selector_elements(var, index):
    """The elements of a snapshot variable a selector item compares, as restore._doc_lookup and _holds read them:
    every element (index None) or the one at Python index `index` of the C-order elements (a snapshot stores an
    array's data in Fortran order); [] for no variable, an unreadable one or an index out of range."""
    if not isinstance(var, dict) or "value" not in var:
        return []
    v, typ = var["value"], var.get("type", "")
    if isinstance(v, dict):
        shape = list(v.get("shape") or [])
        n = 1
        for d in shape:
            n *= d
        if "fill" in v:
            flat = [v["fill"]] * min(n, 1)
            if index is not None:
                flat = flat if -n <= index < n else []
            return [_scalar(x, typ) for x in flat]
        data = list(v.get("data") or [])
        if index is None:
            return [_scalar(x, typ) for x in data]
        if not -n <= index < n or len(data) != n:
            return []
        k, f, stride = index % n, 0, 1
        sub = []
        for d in reversed(shape):  # C order: the last index runs fastest
            sub.append(k % d)
            k //= d
        for i, d in zip(reversed(sub), shape):  # Fortran order: the first index runs fastest
            f += i * stride
            stride *= d
        return [_scalar(data[f], typ)]
    if index is not None and not -1 <= index < 1:
        return []
    return [_scalar(v, typ)]


def selector_selects(var, index, lit):
    """True when the == item (index, literal) holds for the snapshot variable, as restore._holds decides it."""
    for x in selector_elements(var, index):
        if isinstance(x, str) != isinstance(lit, str):
            continue
        if isinstance(x, str):
            if x.rstrip(" \x00") == lit.rstrip():
                return True
        elif x == lit:
            return True
    return False


def classes(dev, excl):
    """({name: class}, [names both tracked and excluded]): tracked for a dev.json variable, else its exclusions
    class."""
    out = {n: TRACKED for n in (dev or {}).get("variables", {})}
    both = []
    for cls, members in sorted(((excl or {}).get("classes") or {}).items()):
        for n in members:
            if out.get(n) == TRACKED:
                both.append(n)
            else:
                out[n] = cls
    return out, sorted(both)


def changed_fields(old, new):
    """The fields of an old entry that changed in a way the history rule (e) does not allow."""
    bad = []
    filled_status = old.get("neutral_status") == "unknown" and new.get("neutral_status") != "unknown"
    for k in sorted(set(old) | set(new)):
        o, n = old.get(k), new.get(k)
        if k in old and k in new and same(o, n):
            continue
        if k in new and old.get(k) == "unknown":
            continue
        if k == "commit" and o is None and k in new:
            continue
        if filled_status and k in ("neutral", "default") and k in new:
            continue
        bad.append(k)
    return bad


# ---------------------------------------------------------------------------------------------------------------------
# skeletons

def skeleton(kind, ident, **fields):
    e = {"id": ident, "kind": kind}
    e.update(fields)
    e.update(commit=None, reason=TODO, source=TODO)
    return e


# ---------------------------------------------------------------------------------------------------------------------
# the judgement

def new_verdict():
    return {"required": [], "missing": [], "errors": [], "notes": [], "skeletons": []}


def judge(m_docs, h_docs, changed, body, added_snapshots=None, schema=None, past=None):
    """The verdict of a PR. m_docs, h_docs: {DEV, CHANGES, EXCLUSIONS: parsed JSON or None} at the merge base and the
    head (h_docs may hold the exception text of a head document that does not parse, as {"__error__": text});
    changed: [(status, path)]; added_snapshots: {path: parsed JSON or {"__error__": text}} of the snapshots the PR
    adds; body: the description, comments and fences already stripped or not (they are stripped here); past: {commit:
    {"before": docs, "after": docs} at its first parent and itself, or None when it is no ancestor of the merge base}
    for the commits that new reclassified entries name (backfills)."""
    schema = schema or load_schema()
    v = new_verdict()
    err, note = v["errors"].append, v["notes"].append
    decl = parse_declarations(strip_noise(body))
    paths = {p for _, p in changed}

    # (g) and (d): what the paths require
    crit = sorted(p for p in paths if p in CRITERIA_PATHS)
    models_paths = sorted(p for p in paths if not p.startswith("tests/") and (
        p.endswith(MODEL_SUFFIXES) or MODEL_PY_RE.match(p)))

    # documents
    for p in DOCS:
        h = h_docs.get(p)
        if isinstance(h, dict) and "__error__" in h:
            err("{}: does not parse at the head: {}".format(p, h["__error__"]))
            h_docs[p] = None
        elif h is None and m_docs.get(p) is not None:
            err("{}: deleted by the PR".format(p))
    mdev, mchg, mexc = (m_docs.get(p) for p in DOCS)
    hdev, hchg, hexc = (h_docs.get(p) for p in DOCS)
    for p, doc, problems in ((DEV, hdev, lambda d: schema.snapshot_problems(d, dev=True)),
                             (CHANGES, hchg, schema.changes_problems),
                             (EXCLUSIONS, hexc, schema.exclusions_problems)):
        if doc is None:
            continue
        probs = problems(doc)
        for pr in probs[:20]:
            err("{}: {}".format(p, pr))
        if len(probs) > 20:
            err("{}: {} more problems".format(p, len(probs) - 20))
        if probs:
            h_docs[p] = None
    hdev, hchg, hexc = (h_docs.get(p) for p in DOCS)
    for p, d in ((DEV, mdev), (CHANGES, mchg), (EXCLUSIONS, mexc)):
        if d is None and h_docs.get(p) is not None:
            note("{} is absent at the merge base: the rules that compare it are skipped".format(p))
    sha = m_docs.get("__sha__", {})
    if mdev and hdev and sha.get(EXCLUSIONS) and mdev.get("exclusions_sha256") == sha[EXCLUSIONS] \
            and h_docs.get("__sha__", {}).get(EXCLUSIONS) not in (None, hdev.get("exclusions_sha256")):
        err("{}: exclusions_sha256 is not the SHA-256 of the head's exclusions.json: regenerate dev.json after "
            "changing exclusions.json (python-layer.md, dev.json)".format(DEV))

    m_entries = (mchg or {}).get("entries") or []
    h_entries = (hchg or {}).get("entries") or []
    new = []
    # (e) history
    if mchg is not None and hchg is not None:
        if len(h_entries) < len(m_entries):
            err("{}: {} entries at the merge base, {} at the head: entries are never removed".format(
                CHANGES, len(m_entries), len(h_entries)))
        for old, cur in zip(m_entries, h_entries):
            if old.get("id") != cur.get("id"):
                err("{}: entry {} became {}: existing entries keep their ids and places".format(
                    CHANGES, old.get("id"), cur.get("id")))
                continue
            bad = changed_fields(old, cur)
            if bad:
                err("{}: {} edited ({}): existing entries are unchanged except to fill an unknown field or a null "
                    "commit".format(CHANGES, old.get("id"), ", ".join(bad)))
        new = h_entries[len(m_entries):]
    elif hchg is not None:
        new = []
    new_ids = [e.get("id") for e in new]
    next_id = len(h_entries) + 1

    # selectors: the selected_by items of new entries, and of old entries whose selected_by the PR changes, follow
    # T257's grammar (an item it cannot read would count as selecting)
    if hchg is not None:
        if mchg is None:
            touched = list(h_entries)
        else:
            touched = list(new) + [cur for old, cur in zip(m_entries, h_entries)
                                   if old.get("id") == cur.get("id")
                                   and not same(old.get("selected_by"), cur.get("selected_by"))]
        for e in touched:
            sel = e.get("selected_by")
            for item in (sel if isinstance(sel, list) else []):
                try:
                    parse_selector(item, schema.NAME_RE)
                except ValueError as x:
                    err("{}: selected_by item {} is outside the selector grammar ({}): {}".format(
                        e.get("id"), canon(item), SELECTOR_GRAMMAR, x))

    def take_id():
        nonlocal next_id
        ident = "C%04d" % next_id
        next_id += 1
        return ident

    mcls, _ = classes(mdev, mexc)
    hcls, both = classes(hdev, hexc)
    for n in both:
        err("{} is both tracked (dev.json) and excluded (exclusions.json) at the head".format(n))

    # (f) classes
    moved, backfills, backfilled = {}, set(), {}

    def backfill(e, n):
        """A reclassified entry for a move made before the merge base: checked against the commit it names."""
        oc, nc, sha = e.get("old_class"), e.get("new_class"), e.get("commit")
        what = "{} reclassifies {} {} -> {}, a move the PR does not make (a backfill)".format(e.get("id"), n, oc, nc)
        got = (past or {}).get(sha) if isinstance(sha, str) else None
        if not sha:
            err(what + ": a backfill names in commit the commit that made the move")
            return
        dup = [x.get("id") for x in m_entries if x.get("kind") == "reclassified" and x.get("var") == n
               and (x.get("old_class"), x.get("new_class")) == (oc, nc)] + backfilled.get((n, oc, nc), [])
        if dup:
            err("{}: the move is already recorded by {}".format(what, ", ".join(dup)))
            return
        backfilled.setdefault((n, oc, nc), []).append(e.get("id"))
        if got is None:
            err("{}: its commit {} is not an ancestor of the merge base".format(what, str(sha)[:12]))
            return
        bdev, bexc = got["before"].get(DEV), got["before"].get(EXCLUSIONS)
        adev, aexc = got["after"].get(DEV), got["after"].get(EXCLUSIONS)
        bcls, acls = classes(bdev, bexc)[0], classes(adev, aexc)[0]
        if (bcls.get(n), acls.get(n)) != (oc, nc):
            err("{}: its commit {} moves it {} -> {}".format(what, sha[:12], bcls.get(n, "(no class)"),
                                                              acls.get(n, "(no class)")))
            return
        side = bdev if oc == TRACKED else adev if nc == TRACKED else None
        val = side["variables"][n].get("value") if side else None
        if side and "value" in side["variables"][n] and not same(e.get("value_at_change"), val):
            err("{}: value_at_change {} is not the tracked value {} at {}".format(
                e.get("id"), canon(e.get("value_at_change")), canon(val), sha[:12]))
            return
        backfills.add(e.get("id"))
        note("{} backfills the move of {} {} -> {} made by {}".format(e.get("id"), n, oc, nc, sha[:12]))
    if mdev is not None and hdev is not None and mexc is not None and hexc is not None:
        for n in sorted(set(mcls) & set(hcls)):
            if mcls[n] != hcls[n]:
                moved[n] = (mcls[n], hcls[n])
        for e in new:
            if e.get("kind") != "reclassified":
                continue
            n = e.get("var")
            if n not in mcls:
                err("{} reclassifies {}, which has no class at the merge base (a new name is an added entry)".format(
                    e.get("id"), n))
            elif mcls[n] == hcls.get(n) == e.get("new_class") != e.get("old_class"):
                backfill(e, n)
            elif (e.get("old_class"), e.get("new_class")) != (mcls[n], hcls.get(n)):
                err("{} reclassifies {} {} -> {}; the PR moves it {} -> {}".format(
                    e.get("id"), n, e.get("old_class"), e.get("new_class"), mcls[n], hcls.get(n)))
            else:
                side = mdev if mcls[n] == TRACKED else hdev if hcls.get(n) == TRACKED else None
                val = side["variables"][n].get("value") if side else None
                if side and "value" in side["variables"][n] and not same(e.get("value_at_change"), val):
                    err("{}: value_at_change {} is not the tracked value {}".format(
                        e.get("id"), canon(e.get("value_at_change")), canon(val)))
        for n, (oc, nc) in sorted(moved.items()):
            ok = [e for e in new if e.get("kind") == "reclassified" and e.get("var") == n
                  and (e.get("old_class"), e.get("new_class")) == (oc, nc)]
            if not ok:
                err("{} moves {} -> {} without a reclassified entry".format(n, oc, nc))
                side = mdev if oc == TRACKED else hdev if nc == TRACKED else None
                val = side["variables"][n].get("value") if side else None
                v["skeletons"].append(skeleton("reclassified", take_id(), var=n, old_class=oc, new_class=nc,
                                               value_at_change=val))
        if canon({k: mexc.get(k) for k in mexc if k != "classes"}) != \
                canon({k: hexc.get(k) for k in hexc if k != "classes"}):
            note("{}: rule maps or source changed (no class moves; Compat criteria: changed covers them)".format(
                EXCLUSIONS))
        mflat = {n: m for c in mexc["classes"].values() for n, m in c.items()}
        hflat = {n: m for c in hexc["classes"].values() for n, m in c.items()}
        edited = sorted(n for n in set(mflat) & set(hflat) if not same(mflat[n], hflat[n]))
        if edited:
            note("{}: basis, group or tags edited for {}".format(EXCLUSIONS, ", ".join(edited[:20])))
        added_ex = sorted(set(hflat) - set(mcls))
        if added_ex:
            note("{}: new excluded names (no entry needed): {}".format(EXCLUSIONS, ", ".join(added_ex[:20])))
        left = sorted(n for n in set(mflat) - set(hflat) if n not in hcls)
        if left:
            note("{}: names no longer listed and not tracked (no entry needed): {}".format(
                EXCLUSIONS, ", ".join(left[:20])))

    # (a)(b) dev.json differences
    if mdev is not None and hdev is not None:
        missing, used = [], set()
        for d in diffs(mdev, hdev):
            hits = [e.get("id") for e in new if explains(e, d, mdev, hdev)]
            used.update(hits)
            if not hits and not (d[0] == "var" and d[1] in moved):  # a class move is judged by (f)
                missing.append(d)
        for e in new:
            if name_events(e) and e.get("id") not in used and e.get("id") not in backfills and not (
                    e.get("kind") == "reclassified" and e.get("var") in moved):
                note("{} ({}) explains no difference between the two dev.json".format(e.get("id"), e.get("kind")))
        removed_routines = []
        for what, n, kind in missing:
            err("dev.json: {} {} {} has no new entry explaining it".format(what, n, kind))
            sa, sb = var_state(mdev, n), var_state(hdev, n)
            if what == "routine":
                if kind == "added":
                    v["skeletons"].append(skeleton("added", take_id(), routine=n))
                else:
                    removed_routines.append(n)
            elif kind == "added":
                v["skeletons"].append(skeleton("added", take_id(), var=n, neutral=sb[1], neutral_status="presumed"))
            elif kind == "removed":
                v["skeletons"].append(skeleton("removed", take_id(), var=n, last_tags=[TODO], neutral_then=sa[1]))
            elif kind == "type-changed":
                v["skeletons"].append(skeleton("type-changed", take_id(), var=n, old_type=sa[0], old=sa[1],
                                               new_type=sb[0], new=sb[1]))
            else:
                v["skeletons"].append(skeleton("default-changed", take_id(), var=n, old=sa[1], new=sb[1]))
        if removed_routines:
            v["skeletons"].append(skeleton("model-removed", take_id(), routines=removed_routines,
                                           selected_by="unknown", last_tags=[TODO], archive=TODO))
        live = set(hdev["variables"]) | routines(hdev)
        for e in new:
            for n, alive in name_events(e):
                if not alive and n in live:
                    err("{} tombstones {}, which the head's dev.json still holds".format(e.get("id"), n))

    # (c) tombstones
    if mdev is not None and hdev is not None:
        history = set(mdev.get("entries") or [])
        state = latest_state(m_entries, history)
        m_names = set(mcls) | routines(mdev)
        h_names = set(hcls) | routines(hdev)
        for n in sorted(h_names - m_names):
            if n in state and not state[n][1]:
                err("{} reuses a tombstoned name (latest entry {}): never reuse a removed name".format(n, state[n][0]))
        for e in m_entries:
            if e.get("kind") != "model-removed" or e.get("id") not in history:
                continue
            sel = e.get("selected_by")
            for s in (sel if isinstance(sel, list) else []):
                try:
                    n, index, op, lit = parse_selector(s, schema.NAME_RE)
                except ValueError:
                    note("{}: selected_by item {} is outside the selector grammar (not checkable)".format(
                        e.get("id"), canon(s)))
                    continue
                if op != "==":
                    note("{}: selected_by item {} compares with {}: only == items are checked for a tombstoned "
                         "value".format(e.get("id"), canon(s), op))
                    continue
                hv, mv = hdev["variables"].get(n), mdev["variables"].get(n)
                if selector_selects(hv, index, lit) and not selector_selects(mv, index, lit):
                    err("{}{} defaults to {}, a selector value tombstoned by {} (model removed)".format(
                        n, "" if index is None else "[{}]".format(index), canon(lit), e.get("id")))

    # (h) membership
    if mdev is not None and hdev is not None and hchg is not None:
        md, hd = list(mdev.get("entries") or []), list(hdev.get("entries") or [])
        dropped = sorted(set(md) - set(hd))
        if dropped:
            err("dev.json: entries drops {}: the tip's history only grows".format(", ".join(dropped[:20])))
        known = {e.get("id") for e in h_entries}
        unknown = sorted(set(hd) - known)
        if unknown:
            err("dev.json: entries names ids changes.json lacks: {}".format(", ".join(unknown[:20])))
        tagged = set()
        for path, doc in sorted((added_snapshots or {}).items()):
            if not isinstance(doc, dict) or "__error__" in doc:
                err("{}: added snapshot does not parse: {}".format(
                    path, doc.get("__error__") if isinstance(doc, dict) else "not a JSON object"))
                continue
            probs = schema.snapshot_problems(doc, dev=False)
            stem = path.rsplit("/", 1)[-1][:-len(".json")]
            if probs:
                err("{}: added snapshot is no valid tag snapshot: {}".format(path, "; ".join(probs[:3])))
            elif stem != doc.get("tag") or path != SNAPSHOTS + stem + ".json":
                err("{}: added snapshot is named {}, its tag is {} (tag snapshots are snapshots/<tag>.json)".format(
                    path, stem, doc.get("tag")))
            else:
                tagged |= set(doc.get("entries") or [])
        for i in new_ids:
            if i not in hd and i not in tagged:
                err("{} is a new entry, not appended to dev.json's entries".format(i))
        extra = sorted(set(hd) - set(md) - set(new_ids) - set(unknown))
        if extra:
            note("dev.json: entries gains ids that are not new entries: {}".format(", ".join(extra[:20])))

    # (g) Compat criteria: changed
    if crit:
        v["required"].append(KEYWORDS[CRITERIA])
        if CRITERIA not in decl:
            v["missing"].append("{} with a justification (the PR changes {})".format(KEYWORDS[CRITERIA],
                                                                                     ", ".join(crit)))
        elif not decl[CRITERIA]:
            v["missing"].append("a justification for {}".format(KEYWORDS[CRITERIA]))

    # (d) Models removed
    new_mr = [e.get("id") for e in new if e.get("kind") == "model-removed"]
    if models_paths or new_mr or MODELS in decl:
        why = ", ".join(models_paths[:10]) + (" and more" if len(models_paths) > 10 else "")
        if models_paths or new_mr:
            v["required"].append(KEYWORDS[MODELS])
        if MODELS not in decl:
            if models_paths or new_mr:
                v["missing"].append("{} none, or {} <ids of the new model-removed entries> (the PR changes {})".format(
                    KEYWORDS[MODELS], KEYWORDS[MODELS], why or "model-removed entries: " + ", ".join(new_mr)))
        else:
            form, ids = parse_models_removed(decl[MODELS])
            if form == "malformed":
                err("'{} {}' is neither none nor a list of entry ids".format(KEYWORDS[MODELS], decl[MODELS]))
            elif form == "none" and new_mr:
                err("{} none, but the PR adds model-removed entries {}".format(KEYWORDS[MODELS], ", ".join(new_mr)))
            elif form == "ids":
                for i in sorted(set(ids) - set(new_mr)):
                    err("{} names {}, which is not a new model-removed entry".format(KEYWORDS[MODELS], i))
                for i in sorted(set(new_mr) - set(ids)):
                    err("{} does not name {}, a new model-removed entry".format(KEYWORDS[MODELS], i))
    return v


def read_docs(repo, rev, paths=DOCS):
    """{path: parsed JSON | None | {"__error__": text}} plus "__sha__": {path: sha256 of the bytes}."""
    out, sha = {}, {}
    for p in paths:
        b = blob(repo, rev, p)
        if b is None:
            out[p] = None
            continue
        sha[p] = hashlib.sha256(b).hexdigest()
        try:
            out[p] = json.loads(b.decode("utf-8"))
        except ValueError as e:
            out[p] = {"__error__": str(e)}
    out["__sha__"] = sha
    return out


def past_docs(repo, mbase, mchg, hchg):
    """{commit: {"before": docs, "after": docs} | None} for the commits the new reclassified entries name (at most
    MAX_PAST): the compat data at the commit's first parent and at the commit, None when it is no ancestor of the merge
    base (or not in the repository)."""
    if not (isinstance(mchg, dict) and isinstance(hchg, dict) and isinstance(hchg.get("entries"), list)):
        return {}
    out = {}
    for e in hchg["entries"][len(mchg.get("entries") or []):]:
        sha = e.get("commit") if isinstance(e, dict) and e.get("kind") == "reclassified" else None
        if not (isinstance(sha, str) and COMMIT_RE.match(sha)) or sha in out or len(out) >= MAX_PAST:
            continue
        r = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", sha, mbase], capture_output=True)
        if r.returncode != 0:
            out[sha] = None
            continue
        got = {"before": read_docs(repo, sha + "^", (DEV, EXCLUSIONS)),
               "after": read_docs(repo, sha, (DEV, EXCLUSIONS))}
        for docs in got.values():
            for p in (DEV, EXCLUSIONS):
                if isinstance(docs.get(p), dict) and "__error__" in docs[p]:
                    docs[p] = None
        out[sha] = got
    return out


def clean(text):
    """text with its control characters escaped (\\x0a), so that it stays one log line."""
    return CONTROL_RE.sub(lambda c: "\\x{:02x}".format(ord(c.group())), text)


def failed(v):
    return bool(v["missing"] or v["errors"])


def report(v, out):
    out("required: {}".format(", ".join(v["required"]) or "nothing"))
    for n in v["notes"]:
        out("note: " + n)
    for m in v["missing"]:
        out("missing: " + m)
    for e in v["errors"]:
        out("error: " + e)
    if v["skeletons"]:
        out("entry skeletons: append each to changes.json and its id to dev.json's entries; fill TODO, commit stays "
            "null until merged:")
        for s in v["skeletons"]:
            out(json.dumps(s, sort_keys=True))
    out("compat data check: {}".format("FAIL" if failed(v) else "pass"))


def summary_md(v):
    lines = []
    report(v, lines.append)
    body = "\n".join("    " + clean(x) for x in lines)  # indented: no line closes the fence
    return "### compat data check\n\n~~~~text\n{}\n~~~~\n".format(body)


def check(repo, base, head, body, summary=None, json_out=None, out=print):
    """Returns the exit code."""
    emit, out = out, lambda line: emit(clean(line))
    try:
        base, head = commit(repo, base), commit(repo, head)
        mbase = merge_base(repo, base, head)
        changed = name_status(repo, mbase, head)
        m_docs, h_docs = read_docs(repo, mbase), read_docs(repo, head)
        for p in DOCS:  # a broken base document is treated as absent
            if isinstance(m_docs.get(p), dict) and "__error__" in m_docs[p]:
                m_docs[p] = None
        added = {p: read_docs(repo, head, (p,))[p] for s, p in changed
                 if s == "A" and p.startswith(SNAPSHOTS) and p.endswith(".json") and p != DEV}
        past = past_docs(repo, mbase, m_docs.get(CHANGES), h_docs.get(CHANGES))
    except CheckError as e:
        out("error: {}".format(e))
        return 2
    out("compat data check: base {}, merge base {} .. head {}".format(base[:12], mbase[:12], head[:12]))
    v = judge(m_docs, h_docs, changed, body, added, past=past)
    report(v, out)
    if summary:
        with open(summary, "a") as f:
            f.write(summary_md(v))
    if json_out:
        with open(json_out, "w") as f:
            f.write(json.dumps(dict(v, base=base, merge_base=mbase, head=head), indent=2, sort_keys=True) + "\n")
    return 1 if failed(v) else 0


def main(argv, out=print):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="judge a PR's compat data against its description (PR_BODY)")
    c.add_argument("--base", required=True)
    c.add_argument("--head", required=True)
    c.add_argument("--repo", default=".", help="the git checkout to read (default: the current directory)")
    c.add_argument("--body-file", help="read the description from this file instead of PR_BODY (local use)")
    c.add_argument("--summary", help="append a Markdown summary (GITHUB_STEP_SUMMARY)")
    c.add_argument("--json", help="write the verdict as JSON")
    args = parser.parse_args(argv[1:])
    if args.body_file is not None:
        with open(args.body_file) as f:
            body = f.read()
    else:
        body = os.environ.get("PR_BODY")
        if body is None:
            out("error: PR_BODY is not set (the PR description; empty is allowed), and no --body-file")
            return 2
    return check(args.repo, args.base, args.head, body, summary=args.summary, json_out=args.json, out=out)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
