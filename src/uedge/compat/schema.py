"""Schema of the version-compatibility data in ``uedge/compat/data`` (epic T159, ticket T254).

Three kinds of JSON document, each with ``"schema": SCHEMA_VERSION`` and a ``"kind"``:

- ``exclusions`` (``data/exclusions.json``): the variables that are not tracked, by class, and the rules under which a
  tracked variable is derived during setup (``derived_when``) or rewritten during a run (``run_state_when``). Every
  variable a build exposes that is not in a class is tracked. An excluded name that only old builds expose carries
  ``tags``: the UEDGE version strings (``bbb.uedge_ver``, such as ``8.1.0-beta.0``) of the builds it was found in, not
  git tag names (a snapshot's ``uedge_version`` holds the same string).
- ``snapshot`` (``data/snapshots/<tag>.json``, ``data/snapshots/dev.json``): the tracked variables' default values of
  one build, written by ``snapshot.py``. ``dev.json`` names no tag, commit or version.
- ``changes`` (``data/changes.json``): the change log, entries ``C0001``, ``C0002``, ..., and the ``graph`` of the
  snapshots it was seeded along (``{snapshot: [maximal ancestor snapshots]}``, ``tools/compat/seed_changes.py``).

This module uses the standard library only: ``snapshot.py`` loads it by path in the interpreters of old builds.
"""
import hashlib
import json
import os
import re

SCHEMA_VERSION = 1

# The ten Forthon packages, named explicitly (uedge_lists.packages leaves out ppp). Old builds lack some (8.0.0rc1 has
# no ppp and ncl): a snapshot lists those in packages_absent.
PACKAGES = ("com", "aph", "api", "flx", "grd", "bbb", "svr", "ppp", "wdf", "ncl")

# Classes of excluded variables (epic 7.1)
EXCLUDED_CLASSES = ("derived", "import-set", "output", "run-state", "state", "workspace")

# Rule maps on tracked variables: the condition under which a part is derived in setup, or rewritten during a run
RULE_MAPS = ("derived_when", "run_state_when")
RULE_FIELDS = ("condition", "kind", "part", "path", "where")
RULE_OPTIONAL = ("self_ref",)
# Where a rule map's conditions start: derived_when at its roots allocate/ueinit (no field), run_state_when at pandf
RELATIVE_TO = {"derived_when": None, "run_state_when": "pandf"}
COUNT_KEYS = ("excluded", "exposed", "tracked", "unreadable")

# Change-log kinds (epic 7.2) and the fields each needs besides id, kind, reason and source. An `added` entry names
# a variable (`var`, with its `neutral` value) or a Python-callable routine (`routine`, no neutral value).
CHANGE_KINDS = {
    "default-changed": ("var", "old", "new"),
    "type-changed": ("var", "old_type", "old", "new_type", "new"),
    "added": (),
    "removed": ("var", "last_tags", "neutral_then"),
    "reclassified": ("var", "old_class", "new_class", "value_at_change"),
    "renamed": ("old_name", "new_name"),
    "model-removed": ("selected_by", "routines", "last_tags", "archive"),
    "behaviour-changed": ("summary",),
    "equivalent": ("replaces", "settings", "tolerance", "test"),
}
CHANGE_COMMON = ("id", "kind", "reason", "source")
# Optional fields of any entry: the commit that made the change (40 hex digits, or null when git names none or the
# entry's pull request is not merged yet: its squash commit does not exist, T256); on an `added` variable, whether its
# introduction default is presumed neutral (epic 7.2 neutral policy). A non-neutral added variable also carries its
# `default` at the snapshot that added it, which differs from its `neutral` value (the one that keeps the old behaviour)
CHANGE_OPTIONAL = ("commit", "neutral_status")
NEUTRAL_STATUS = ("presumed", "non-neutral", "unknown")
# Fields a kind may carry besides its required ones (an added variable or routine; a behaviour change's declaration)
CHANGE_KIND_OPTIONAL = {"added": ("var", "neutral", "routine", "default"), "behaviour-changed": ("yldot",)}
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")

SNAPSHOT_KEYS = ("build", "counts", "entries", "exclusions_sha256", "forthon_methods", "kind", "packages",
                 "packages_absent", "platform", "reference_allocation", "schema", "variables", "versions")
# What a build check compares (epic 7.4: values only); every other key is metadata of the build that was dumped
COMPARED_KEYS = ("packages", "variables")
BUILD_KINDS = ("serial", "openmp", "unknown")
TAG_KEYS = ("commit", "tag", "uedge_version")  # in a tag's snapshot, never in dev.json
VARIABLE_KEYS = ("attrs", "dynamic", "group", "type")

NAME_RE = re.compile(r"^(%s)\.[A-Za-z_][A-Za-z0-9_]*$" % "|".join(PACKAGES))
ENTRY_RE = re.compile(r"^C\d{4}$")


def data_path(*parts):
    """Path of a file in this package's data directory (installed with the wheel)."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", *parts)


def load(path):
    with open(path) as f:
        return json.load(f)


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _dump(obj, depth):
    if isinstance(obj, dict) and obj and (depth <= 1 or all(isinstance(v, dict) for v in obj.values())):
        pad = " " * (depth + 1)
        items = ["%s%s: %s" % (pad, json.dumps(k), _dump(obj[k], depth + 1)) for k in sorted(obj)]
        return "{\n" + ",\n".join(items) + "\n" + " " * depth + "}"
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def dumps(doc):
    """The canonical text of a document: sorted keys, one entry per line where it matters for diffs.

    Dicts at the top two levels, and dicts whose values are all dicts, have one key per line; every other value is
    compact on its own line (a variable's whole entry, a rule list, a routine list). json.loads(dumps(d)) == d.
    """
    return _dump(doc, 0) + "\n"


def excluded(exclusions):
    """{name: class} of every excluded name."""
    return {name: cls for cls, members in exclusions["classes"].items() for name in members}


def _need(doc, keys, where, problems):
    for k in keys:
        if k not in doc:
            problems.append("%s: missing %r" % (where, k))


def _check_header(doc, kind, problems):
    if not isinstance(doc, dict):
        problems.append("not a JSON object")
        return False
    if doc.get("schema") != SCHEMA_VERSION:
        problems.append("schema %r, expected %r" % (doc.get("schema"), SCHEMA_VERSION))
    if doc.get("kind") != kind:
        problems.append("kind %r, expected %r" % (doc.get("kind"), kind))
    return True


def _check_value(v, where, problems):
    if isinstance(v, dict):
        shape = v.get("shape")
        if not (isinstance(shape, list) and all(isinstance(n, int) and n >= 0 for n in shape)):
            problems.append("%s: bad shape %r" % (where, shape))
            return
        if ("fill" in v) == ("data" in v) or set(v) - {"shape", "fill", "data"}:
            problems.append("%s: an array needs shape and exactly one of fill, data" % where)
            return
        if "data" in v:
            n = 1
            for d in shape:
                n *= d
            if not isinstance(v["data"], list) or len(v["data"]) != n:
                problems.append("%s: data holds %s values, shape %r needs %d" % (
                    where, len(v["data"]) if isinstance(v["data"], list) else "no list of", shape, n))
    elif not (v is None or isinstance(v, (bool, int, float, str, list))):
        problems.append("%s: value of type %s" % (where, type(v).__name__))


def snapshot_problems(doc, dev=False):
    """Problems of a snapshot; dev=True for dev.json (no tag, commit or version)."""
    problems = []
    if not _check_header(doc, "snapshot", problems):
        return problems
    _need(doc, SNAPSHOT_KEYS, "snapshot", problems)
    unknown = set(doc) - set(SNAPSHOT_KEYS) - set(TAG_KEYS)
    if unknown:
        problems.append("snapshot: unknown keys %s" % sorted(unknown))
    present = [k for k in TAG_KEYS if k in doc]
    if dev and present:
        problems.append("dev snapshot names %s (it holds no tag, commit or version, epic 6)" % present)
    if not dev and not all(isinstance(doc.get(k), str) and doc[k] for k in ("tag", "commit")):
        problems.append("tag snapshot: needs tag and commit")
    b = doc.get("build")
    if not (isinstance(b, dict) and b.get("kind") in BUILD_KINDS):
        problems.append("build: an object with kind in %s expected" % (BUILD_KINDS,))
    sha = doc.get("exclusions_sha256")
    if not (isinstance(sha, str) and re.match(r"^[0-9a-f]{64}$", sha)):
        problems.append("exclusions_sha256: a sha256 hex digest expected")
    entries = doc.get("entries", [])
    if not isinstance(entries, list) or not all(isinstance(e, str) and ENTRY_RE.match(e) for e in entries):
        problems.append("entries: a list of C<NNNN> ids expected")
    elif len(set(entries)) != len(entries):
        problems.append("entries: duplicate ids")
    absent = doc.get("packages_absent", [])
    pk = doc.get("packages", {})
    if not isinstance(pk, dict):
        problems.append("packages: an object expected")
        pk = {}
    if not isinstance(absent, list):
        problems.append("packages_absent: a list expected")
        absent = []
    for p in list(pk) + list(absent):
        if p not in PACKAGES:
            problems.append("unknown package %r" % p)
    if set(pk) & set(absent):
        problems.append("packages both present and absent: %s" % sorted(set(pk) & set(absent)))
    for p, e in pk.items():
        r = e.get("routines") if isinstance(e, dict) else None
        if not (isinstance(r, list) and all(isinstance(x, str) for x in r) and r == sorted(set(r))):
            problems.append("packages.%s.routines: a sorted list of unique names expected" % p)
    vs = doc.get("variables", {})
    if not isinstance(vs, dict):
        problems.append("variables: an object expected")
        vs = {}
    nunread = 0
    for name, e in vs.items():
        if not NAME_RE.match(name) or name.split(".")[0] not in pk:
            problems.append("variables: bad name %r (or its package is not present)" % name)
        if not isinstance(e, dict):
            problems.append("%s: an object expected" % name)
            continue
        _need(e, VARIABLE_KEYS, name, problems)
        if not (isinstance(e.get("group"), str) and isinstance(e.get("type"), str)
                and isinstance(e.get("dynamic"), bool) and isinstance(e.get("attrs"), list)
                and all(isinstance(a, str) for a in e.get("attrs", []))):
            problems.append("%s: group and type strings, dynamic a bool, attrs a list of strings expected" % name)
        if ("value" in e) == ("unreadable" in e):
            problems.append("%s: needs exactly one of value, unreadable" % name)
        elif "value" in e:
            _check_value(e["value"], name, problems)
        else:
            nunread += 1
            if not (isinstance(e["unreadable"], str) and e["unreadable"]):
                problems.append("%s: unreadable needs its reason" % name)
        extra = set(e) - set(VARIABLE_KEYS) - {"value", "unreadable"}
        if extra:
            problems.append("%s: unknown keys %s" % (name, sorted(extra)))
    c = doc.get("counts", {})
    if not (isinstance(c, dict) and set(c) == set(COUNT_KEYS) and all(isinstance(c[k], int) for k in COUNT_KEYS)):
        problems.append("counts: integers %s expected" % ", ".join(COUNT_KEYS))
    else:
        if c.get("tracked") != len(vs):
            problems.append("counts.tracked %r, variables hold %d" % (c.get("tracked"), len(vs)))
        if c.get("unreadable") != nunread:
            problems.append("counts.unreadable %r, variables hold %d" % (c.get("unreadable"), nunread))
        if c.get("exposed") != c.get("tracked", 0) + c.get("excluded", 0):
            problems.append("counts: exposed != tracked + excluded")
    return problems


def exclusions_problems(doc):
    problems = []
    if not _check_header(doc, "exclusions", problems):
        return problems
    _need(doc, ("classes",) + RULE_MAPS, "exclusions", problems)
    unknown = set(doc) - {"schema", "kind", "source", "classes"} - set(RULE_MAPS)
    if unknown:
        problems.append("exclusions: unknown keys %s" % sorted(unknown))
    classes = doc.get("classes", {})
    if not isinstance(classes, dict):
        problems.append("classes: an object expected")
        classes = {}
    seen = {}
    for cls, members in classes.items():
        if cls not in EXCLUDED_CLASSES:
            problems.append("unknown class %r" % cls)
        if not isinstance(members, dict):
            problems.append("class %s: an object of names expected" % cls)
            continue
        for name, e in members.items():
            if not NAME_RE.match(name):
                problems.append("%s: bad name %r" % (cls, name))
            if name in seen:
                problems.append("%s in two classes: %s, %s" % (name, seen[name], cls))
            seen[name] = cls
            if not (isinstance(e, dict) and isinstance(e.get("basis"), str) and e["basis"]
                    and isinstance(e.get("group"), str)):
                problems.append("%s: needs a group and a basis" % name)
            elif set(e) - {"basis", "group", "tags"}:
                problems.append("%s: unknown keys %s" % (name, sorted(set(e) - {"basis", "group", "tags"})))
            elif "tags" in e and not (isinstance(e["tags"], list) and e["tags"]
                                      and all(isinstance(t, str) and t for t in e["tags"])):
                problems.append("%s: tags must be a list of UEDGE version strings" % name)
    for m in RULE_MAPS:
        rmap = doc.get(m, {})
        if not isinstance(rmap, dict):
            problems.append("%s: an object expected" % m)
            continue
        for name, e in rmap.items():
            if not NAME_RE.match(name):
                problems.append("%s: bad name %r" % (m, name))
            if name in seen:
                problems.append("%s: %s is excluded (%s); rules apply to tracked variables" % (m, name, seen[name]))
            if not isinstance(e, dict):
                problems.append("%s.%s: an object expected" % (m, name))
                continue
            if set(e) - {"group", "rules", "relative_to"}:
                problems.append("%s.%s: unknown keys %s" % (m, name, sorted(set(e) - {"group", "rules", "relative_to"})))
            if e.get("relative_to") != RELATIVE_TO[m]:
                problems.append("%s.%s: relative_to %r, expected %r" % (m, name, e.get("relative_to"), RELATIVE_TO[m]))
            rules = e.get("rules")
            if not (isinstance(rules, list) and rules):
                problems.append("%s.%s: needs a list of rules" % (m, name))
                continue
            for i, r in enumerate(rules):
                if not (isinstance(r, dict) and all(isinstance(r.get(k), str) and r[k] for k in RULE_FIELDS)):
                    problems.append("%s.%s rule %d: needs %s" % (m, name, i, ", ".join(RULE_FIELDS)))
                elif set(r) - set(RULE_FIELDS) - set(RULE_OPTIONAL):
                    problems.append("%s.%s rule %d: unknown keys %s" % (
                        m, name, i, sorted(set(r) - set(RULE_FIELDS) - set(RULE_OPTIONAL))))
    return problems


def graph_problems(graph):
    """Problems of a change log's snapshot graph {snapshot: [parent snapshots]}: names are tag file stems or dev,
    every parent is a node, and the graph is acyclic."""
    problems = []
    if not isinstance(graph, dict):
        return ["graph: an object {snapshot: [parents]} expected"]
    for node, parents in graph.items():
        if not (isinstance(parents, list) and all(isinstance(p, str) for p in parents)
                and len(set(parents)) == len(parents)):
            problems.append("graph.%s: a list of unique snapshot names expected" % node)
            continue
        for p in parents:
            if p not in graph:
                problems.append("graph.%s: parent %r is not a node" % (node, p))
    if problems:
        return problems
    state = {}

    def visit(n, path):
        if state.get(n) == 1:
            problems.append("graph: cycle through %s" % " -> ".join(path + [n]))
            return
        if state.get(n) == 2:
            return
        state[n] = 1
        for p in graph[n]:
            visit(p, path + [n])
        state[n] = 2
    for n in sorted(graph):
        visit(n, [])
    return problems


def changes_problems(doc):
    problems = []
    if not _check_header(doc, "changes", problems):
        return problems
    unknown = set(doc) - {"schema", "kind", "source", "graph", "entries"}
    if unknown:
        problems.append("changes: unknown keys %s" % sorted(unknown))
    if "graph" in doc:
        problems += graph_problems(doc["graph"])
    entries = doc.get("entries")
    if not isinstance(entries, list):
        return problems + ["changes: entries must be a list"]
    for i, e in enumerate(entries):
        where = "entry %d" % i
        if not isinstance(e, dict):
            problems.append("%s: an object expected" % where)
            continue
        want = "C%04d" % (i + 1)
        if e.get("id") != want:
            problems.append("%s: id %r, expected %s (unique, consecutive from C0001)" % (where, e.get("id"), want))
        kind = e.get("kind")
        if kind not in CHANGE_KINDS:
            problems.append("%s: unknown kind %r" % (where, kind))
            continue
        _need(e, CHANGE_COMMON + CHANGE_KINDS[kind], "%s (%s)" % (e.get("id"), kind), problems)
        if kind == "added" and not (("var" in e and "neutral" in e and "routine" not in e)
                                    or ("routine" in e and "var" not in e and "neutral" not in e)):
            problems.append("%s (added): needs var and neutral, or routine alone" % e.get("id"))
        for k in ("var", "routine", "old_name", "new_name"):
            if k in e and not NAME_RE.match(str(e[k])):
                problems.append("%s: bad %s %r" % (e.get("id"), k, e[k]))
        extra = (set(e) - set(CHANGE_COMMON) - set(CHANGE_KINDS[kind]) - set(CHANGE_OPTIONAL)
                 - set(CHANGE_KIND_OPTIONAL.get(kind, ())))
        if extra:
            problems.append("%s: unknown keys %s" % (e.get("id"), sorted(extra)))
        if "commit" in e and not (e["commit"] is None or COMMIT_RE.match(str(e["commit"]))):
            problems.append("%s: commit must be 40 hex digits or null" % e.get("id"))
        if "neutral_status" in e and not (kind == "added" and "var" in e and e["neutral_status"] in NEUTRAL_STATUS):
            problems.append("%s: neutral_status (%s) belongs on an added variable" % (
                e.get("id"), "|".join(NEUTRAL_STATUS)))
        if "default" in e and e.get("neutral_status") != "non-neutral":
            problems.append("%s: default belongs on a non-neutral added variable" % e.get("id"))
        if kind == "model-removed":
            r = e.get("routines")
            if not (isinstance(r, list) and all(NAME_RE.match(str(x)) for x in r)):
                problems.append("%s: routines must be a list of pkg.name" % e.get("id"))
            sb = e.get("selected_by")
            if not (sb == "unknown" or (isinstance(sb, list) and all(isinstance(x, str) and x for x in sb))):
                problems.append("%s: selected_by must be \"unknown\" or a list of settings ([] when none selects it)"
                                % e.get("id"))
        if kind == "behaviour-changed" and not all(isinstance(e[k], str) and e[k].strip()
                                                   for k in ("summary", "yldot") if k in e):
            problems.append("%s: summary and yldot must be non-empty text" % e.get("id"))
        if kind in ("removed", "model-removed"):
            lt = e.get("last_tags")
            if not (isinstance(lt, list) and lt and all(isinstance(t, str) and t for t in lt)):
                problems.append("%s: last_tags must be a non-empty list of snapshot names" % e.get("id"))
    return problems


def _raise(problems, what):
    if problems:
        raise Exception("%s does not validate (%d problems):\n  %s" % (what, len(problems), "\n  ".join(problems[:50])))


def validate_snapshot(doc, dev=False):
    _raise(snapshot_problems(doc, dev=dev), "dev snapshot" if dev else "snapshot")


def validate_exclusions(doc):
    _raise(exclusions_problems(doc), "exclusions")


def validate_changes(doc):
    _raise(changes_problems(doc), "change log")
