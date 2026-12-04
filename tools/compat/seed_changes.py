"""Seed the change log from the snapshot differences along the tag graph (epic T159 7.2, ticket T256).

The 21 snapshots (the 20 tags of ``build_history.py`` and ``dev.json``) form a graph: each snapshot's parents are its
maximal ancestor snapshots by git ancestry of the tag commits (``dev`` is ``HEAD``). Along each edge A -> B, every
difference of the tracked variables (added, removed, type, value: ``value`` or ``unreadable``) and of the packages'
routines is an entry, unless it is already **explained**: an entry found on another edge into B, or on the other
line of a merge (an entry in B's history but not in A's), that names the variable or routine with B's end state.
Group and attribute changes are metadata (epic 6) and make no entry. A removal's ``last_tags`` are computed at the
end (``last_tags()``): the snapshots that still hold the name and lack the entry, each the parent of an edge on which
it disappears or the latest such snapshot of its line.

One entry per change (owner, T256 I1-M1): an entry belongs to every snapshot whose git history contains the commit
that made the change (``git rev-list`` of the tag commit, ``HEAD`` for ``dev``), so a commit that both lines contain
(the two lines out of v8.0.6-beta.2) is one entry, found on the first edge and reused on the other line's. An entry
without a commit belongs to the snapshot it was found in and every descendant. ``entries`` of a snapshot = the sorted
ids of its entries; the entries outside the tip's history (the v8 line after the merge base) are in ``changes.json``
but not in ``dev.json``'s ``entries``. ``changes.json`` stores the graph, so ``coverage()`` needs no git.

Annotation from git (per edge, ``git log --no-merges -p -U0 A..B``): a variable or routine whose declaration line in
its package's ``.v`` files changed in the range gets that commit (``commit``), its subject (``reason``) and the
commit in ``source``; the earliest such commit for an addition, the latest for a change or a removal (preferring
commits that change more than a comment). A name of a package the older snapshot lacks (``ncl`` before 8.0.0rc3)
without its own declaration change gets the package's first build (the earliest commit whose build files name the
package). Without either, the single commit in the range whose changed ``.m``/Python
lines mention the name is used; otherwise ``reason`` is ``"unknown"`` and ``commit`` is ``null``. An ``added``
variable's ``neutral`` is its value at introduction with ``neutral_status`` ``presumed``, or ``unknown`` when the
commit message carries ``Default results: changed``. Removed routines are grouped into ``model-removed`` entries by
the commit that removed them (``selected_by`` ``"unknown"``: the settings that chose a model are not in the
snapshots). ``python3 tools/compat/seed_changes.py --unknown`` lists every unknown field for the owner. The owner's
answers and the history's evidence against a presumption (an ``added`` default that git shows is not the
introduction default) are applied after seeding from ``CURATED``, so ``--check`` still reproduces the file. The
``behaviour-changed`` entries (results changed with no input to restore them, epic 7.2) are no snapshot difference:
``CURATED`` lists them by commit (owner, T256: every commit with a ``Default results: changed`` declaration that
changed UEDGE, plus AIUE-254's ee8ff04f, the albedo coupling of 174ce097 and the non-default changes of #6, #12
and #30; the search is in T256's record), and
they are appended after the seeded entries, each in the snapshots whose history holds its commit.

Usage, from the repository root (host Python >= 3.8, git with the tags)::

    python3 tools/compat/seed_changes.py            # writes changes.json and every snapshot's entries
    python3 tools/compat/seed_changes.py --check    # recompute and compare with the committed files (exit 1 on drift)
    python3 tools/compat/seed_changes.py --unknown  # the unknown list of the committed changes.json

``coverage(changes, snapshots)`` is the git-free check (``tests/compat/test_changes.py``): every difference on every
edge of the committed graph is explained by ``entries(B) - entries(A)``.
"""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
COMPAT = os.path.join(ROOT, "src", "uedge", "compat")
DEV = "dev"
CHANGES_SOURCE = ("seeded by tools/compat/seed_changes.py from the snapshot differences along the graph (T256); "
                  "entries after the seed are added by the pull request that makes the change (epic 7.4)")
DECL_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)")
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
DEFAULT_RESULTS_CHANGED = re.compile(r"^\s*Default results:\s*changed", re.M | re.I)
# Curated fields (T256 record, Findings and decisions, 2026-12-03): (kind, the entry's name as unknown_list() prints
# it) -> fields to set, and the evidence cited in the entry's source. The owner's answers to the unknown list, and the
# added inputs whose default at the snapshot is not their introduction default (git history): those are non-neutral,
# `neutral` is the introduction default that keeps the old behaviour and `default` the value at the snapshot. An entry
# that matches no seeded entry, or more than one, is an error: the table must follow the seed.
# A ("behaviour-changed", <commit>) key is a new entry instead (no snapshot difference shows it): its fields are the
# commit's subject (`reason`), `summary` and, where the change carries one, its `Default results: changed` declaration
# (`yldot`, the pull request's declaration condensed: the moved items or their count; for #6, #12 and #30, added by
# the owner without such a declaration, the pull request's own Default results section, condensed); appended after the
# seeded entries in the table's order (by commit date).
PR = "holm10/UEDGE_v9_dev#"
OWNER_BC = "owner T256 2026-12-03: behaviour-changed entries seeded from the Default results: changed declarations"
OWNER_BC_ADDED = ("owner T256 2026-12-04 (review I2-m1): added by name; the pull request changed non-default results "
                  "on purpose without a Default results: changed declaration")
CURATED = {
    ("model-removed", "bbb.rundt"): ({"selected_by": []}, "owner T256 2026-12-03: script-called, no setting selects it"),
    ("model-removed", "bbb.pandf1"): ({"selected_by": []}, "owner T256 2026-12-03: script-called, no setting selects it"),
    ("added", "bbb.ismolcrm"): (
        {"neutral_status": "non-neutral", "neutral": 0.0, "default": 1.0},
        "git: f5bd464e05 declares it /0/ ('=0 uses old model'), 174ce09796 'Makes molecular CRMs the default' (/1./)"),
    ("behaviour-changed", "174ce097966cd30245bc0157408f2238bc6df24b"): ({
        "reason": "Implements new molecular BCs",
        "summary": "With molecules (ishymol = 1), the recycling BCs of atoms and molecules at material walls and plates "
                   "(recycling > 0) differ between v8.1.x and v9.0.0-beta.1. This is the net change of a series of "
                   "commits on that edge: 174ce097 is the one named, and later commits reworked it before the tag. "
                   "With R_1 and R_2 the recycling coefficients of gas species 1 (atoms) and 2 (molecules), the "
                   "atom BC's thermal outflux becomes ((1 - albedo) + (1 - R_1)*albedo) instead of (1 - albedo), and "
                   "it gains a term -(1 - R)*Gamma_a, where Gamma_a is the atoms' own flux in the ion arrays "
                   "(fniy/fnix(,,2)) and R is R_1 at the plates and R_2 at the walls. The molecule BC's recycled flux becomes "
                   "0.5*(Gamma_i + Gamma_a - albedo*atom thermal outflux)*(1 - R_1) instead of "
                   "0.5*(Gamma_i + Gamma_a). No input restores the v8.1.x coupling. bbb.ismolcrm's change to 1 on the "
                   "same edge is its own added entry, non-neutral."},
        "git 174ce09796 'Implements new molecular BCs' ('Removes albedo coupling from the atom BCs', 'Fixes "
        "molecular albedo coupling'); the summary is the net change v8.1.2-beta.0 -> v9.0.0-beta.1 of "
        "bbb/boundary.m and bbb/pandf_boundary.m (cd2546ee ... e7fc291c, 096c3065); no declaration; " + OWNER_BC
        + ", plus this one by name"),
    ("behaviour-changed", "e7f5e9f4d63b838261af682649aa6e610e799bb7"): ({
        "reason": "Installs the CRUMPET rate files with the package; fills cosangfx for isnonog=0 — AIUE-110 (#6)",
        "summary": "Two changes against v9.0.0-beta.1; v8.x has neither cosangfx nor the CRUMPET reader. (1) Toroidal "
                   "(not slab) cases with isnonog = 0, the default, stopped in ueinit ('error in sign sx, sy': "
                   "cosangfx was 0, so sx = 0 on every x-face); cosangfx is now 1 (cos 0) there and they run, as "
                   "before cf38b97. isnonog >= 1 and slab cases are unchanged. (2) The CRUMPET rate files "
                   "(ishymol = 1, ismolcrm != 0) are installed with the package and aph.crmdir points at them "
                   "(uedge/rates/aph; before, the package root, which held no such file); crumpet_Erates.dat is "
                   "looked up in crmdir like crumpet_nrates.dat (before: aphdir, then the cwd). Both are found in "
                   "crmdir first, then aphdir and the cwd, so the installed files take precedence over copies of "
                   "the same name; set aph.crmdir (or crmnfname, crmefname) to read others. aph.crmdir holds 256 "
                   "characters, and import uedge raises when the install path is longer or not ASCII.",
        "yldot": PR + "6: Default results and behaviour changes: changed on purpose: toroidal cases with isnonog=0, "
                 "which stopped in ueinit, now run; the only reference case that moves is "
                 "fulltests/orthogonal_unittest (failed before, passes now). Every isnonog>=1 and slab case is "
                 "bitwise identical; the CRUMPET files are the same bytes, read from a different path."},
        PR + "6; " + OWNER_BC_ADDED),
    ("behaviour-changed", "00acc431baa90bddbc5d4044eb14023c260a6843"): ({
        "reason": "Fixes stale nonorthogonal log arrays and concap's tiave — AIUE-116 (#12)",
        "summary": "(1) With isnonog = 1, the nonorthogonal stencils read logte, logti, logng and logtg, which "
                   "v9.0.0-beta.1 refreshed only where te, ti, ng and tg are unloaded from yl: they stayed stale (0 at "
                   "first) in cells with Te or Ti off (is*offxy), for atoms carried in ni (isupgon = 1) and for tg "
                   "set from ti. convsr_aux1 now refreshes all four in every cell, which gives the logs v8.x took in "
                   "place. (2) With concap = 1, the ion mean-free-path limit of the poloidal ion conductivity read a "
                   "tiave that branch never set (v8.x too); tiave is now 0 there (no limit with the fixed "
                   "conductivity), which reproduces the LLNL reference. Cases that moved: isnonog = 1 with ineudif "
                   "0, 1 or 3 and ng or tg not evolved, ineudif = 2 with tg not evolved and alftng != 0 or "
                   "isintlog = 1, evolved cells next to Te/Ti-off cells, and concap = 1 (by up to 5e-2 relative in "
                   "the PR's cases). Default cases are unchanged.",
        "yldot": PR + "12: Default results unchanged. Changed on purpose, back to the pre-June-2025 and LLNL "
                 "behaviour: isnonog=1 with ineudif=0/1/3 and ng/tg not evolved, ineudif=2 with tg not evolved and "
                 "alftng!=0 or isintlog=1, evolved cells next to Te/Ti-off cells, concap=1 (pytests D_only "
                 "ineudif0/1/3 and concap: relerr from up to 5.3e-2 to below 1.1e-8 of their references)."},
        PR + "12; " + OWNER_BC_ADDED),
    ("behaviour-changed", "c860c805359c2a4753e2904bf4b5ce2d32e14e17"): ({
        "reason": "Copies the state on a same-mesh restart instead of interpolating — AIUE-132 (#26)",
        "summary": "A second or later exmain on an unchanged mesh copies the saved state (as isimesh = 1 does) instead "
                   "of interpolating it onto the same mesh: round-off differences, no ng floor 0.1*ngbackg, afrac "
                   "from afracs only for isimpon 2 and 7, and a stop on nis <= 0 or ngs <= 0. Changing the X-point "
                   "topology between exmain calls without isimesh = 1 now stops. A single exmain per process is "
                   "bitwise unchanged.",
        "yldot": PR + "26: Default results: changed on purpose. A single exmain per process: bitwise unchanged. A "
                 "second or later exmain on an unchanged mesh gives the same result as isimesh=1: every pytests case "
                 "and every serial-check preset that calls exmain twice moves at round-off; no reference values are "
                 "changed."},
        PR + "26; " + OWNER_BC),
    ("behaviour-changed", "806e7316120b00f174002bda5e97c189dc44a744"): ({
        "reason": "Makes a Python allocate() start a fresh load (isimesh=1) — AIUE-141 (#30)",
        "summary": "A Python bbb.allocate() (ifexmain = 0) sets isimesh = 1, so the next exmain copies the restored "
                   "state onto the current mesh instead of interpolating it from the old-mesh data of an earlier "
                   "converged exmain in the same process (gridseq leaves isimesh = 0). A case loaded after another "
                   "with different dimensions or X-point indices now gives the same result as in a fresh process; "
                   "before, it was silently wrong or stopped on 'ni <= 0'. A same-mesh allocate() after a converged "
                   "exmain now drops the gridseq data: set bbb.isimesh = 0 after the allocate to interpolate onto a "
                   "new grid. One case per process, and exmain's own allocate, are unchanged.",
        "yldot": PR + "30: Default results: unchanged for one case per process; changed on purpose: the multi-case "
                 "loads (allocate() + restore after another case's converged exmain) now match a fresh process. "
                 "No reference case moves."},
        PR + "30; " + OWNER_BC_ADDED),
    ("behaviour-changed", "45ee607894a6a7fa19e9816bf0f516925eda5d52"): ({
        "reason": "Refuses a non-integer bbb.ziin and varies it as an integer charge — AIUE-161 (#60)",
        "summary": "ueinit stops on a non-integer ion charge bbb.ziin (chkziin: '*** ziin must be an integer ion "
                   "charge ***'); before, the case ran with the fractional charge. Decks with integer ziin are "
                   "unchanged.",
        "yldot": PR + "60: Default results: changed: d_c:bbb.ziin, d_mols:bbb.ziin, d_only:bbb.ziin, "
                 "ortho:bbb.ziin, slab_phi:bbb.ziin. Only these variant entries move (EXCLUDED -> SENSITIVE); every "
                 "default dataset and every other variant keeps its SHA-256."},
        PR + "60; " + OWNER_BC),
    ("behaviour-changed", "c8431d5d116f90507c4ffd1ef281478cd15fb3ef"): ({
        "reason": "Keeps gfortran's math calls scalar on Linux, so results don't follow the CPU vendor — AIUE-211 (#75)",
        "summary": "The Linux build keeps gfortran's math calls scalar (libm, no libmvec; setup.py build flags): Linux "
                   "results move by round-off wherever a vectorized exp, log, pow, sin or cos was called, and no "
                   "longer differ between Intel and AMD CPUs. No physics change; no input restores the old build.",
        "yldot": PR + "75: Default results: changed. Linux results move by round-off wherever libmvec was called: "
                 "1816 items in eight families; the guarded defaults moved in d_c, d_mols, d_only, dnull_imp2, imp7 "
                 "and large_dd2c (steady and timestep defaults, locality patterns, sketch weights); ortho and "
                 "slab_phi move only in bbb.ineudif."},
        PR + "75; " + OWNER_BC),
    ("behaviour-changed", "d6e7f04dbfa88e90863c1e92f85fd6e2fae8966b"): ({
        "reason": "Refuses ion and limiter sputtering without the syld96 data in ueinit — AIUE-225 (#82)",
        "summary": "ueinit stops (chksputt) when wall or private-flux ion sputtering (isi_sputw or isi_sputpf >= 1 "
                   "for igsp >= 2) or limiter sputtering (islim_sput, with islimon != 0, 4 <= isimpon <= 7 and "
                   "nzspt >= 1) is on without the syld96 data; before, such a case read cidata out of bounds. Every "
                   "sputtering switch defaults to 0.",
        "yldot": PR + "82: Default results: changed: d_mols:bbb.isi_sputw, d_mols:bbb.isi_sputpf (both stay "
                 "INVALID; their reason becomes the refusal). No default and no other variant moves."},
        PR + "82; " + OWNER_BC),
    ("behaviour-changed", "ee8ff04f5323d610aab67344b25a1d7746338a70"): ({
        "reason": "Skips boundary-condition rows in add_timestep, internal ones included — AIUE-254 (#101)",
        "summary": "With isbcwdt = 0, add_timestep no longer adds the time term and the (1 - fdt*) factor to the "
                   "algebraic rows inside the domain (the nxpt = 2 cut guards, up at ixrb(1); in principle the "
                   "limiter, isudsym and isfixlb = 2 rows): every row with iseqalg*(1 - isbcwdt) != 0 is skipped, "
                   "as the Jacobian diagonal already did. The time-stepped residual of those rows moves; a "
                   "time-dependent exmain on dnull_imp2 is unchanged (set_dt already gives those rows dtuse = 1e20).",
        "yldot": PR + "101: Default results: changed for dnull_imp2 only (616 timestep rows at ix 36-38): "
                 "dnull_imp2:timestep/default, dnull_imp2:timestep/sketch_weight, dnull_imp2:bbb.cfqydt, "
                 "dnull_imp2:bbb.fdtnixy, dnull_imp2:bbb.fdttexy, dnull_imp2:bbb.fdttixy, dnull_imp2:bbb.fdtupxy, "
                 "dnull_imp2:bbb.isbcwdt, dnull_imp2:bbb.istipfc."},
        PR + "101; " + OWNER_BC + ", and this one by name"),
    ("behaviour-changed", "d5420dda9d6858d242d20c680f677438aff7e6c9"): ({
        "reason": "Refuses isimpon = 7 without impurity species (tracker T178) (#128)",
        "summary": "ueinit stops on isimpon = 7 without impurity species (nzspt = 0); before, such a case ran with "
                   "neither radiation model (pandf evaluates neither without impurity species). Cases with impurity "
                   "species are unchanged.",
        "yldot": PR + "128: Default results: changed: dnull_imp2:bbb.isimpon=7 (refused, INVALID instead of "
                 "SENSITIVE). No family's default results change."},
        PR + "128; " + OWNER_BC),
}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _schema():
    return _load("uedge_compat_schema", os.path.join(COMPAT, "schema.py"))


def _tags():
    return list(_load("build_history", os.path.join(ROOT, "tools", "compat", "build_history.py")).TAGS)


# ---------------------------------------------------------------------------------------------------------------------
# Differences and explanations (no git)

def var_state(snap, name):
    """None when the snapshot does not track the variable, else (type, value) with value the JSON value or
    {"unreadable": reason}."""
    e = snap["variables"].get(name)
    if e is None:
        return None
    return e["type"], (e["value"] if "value" in e else {"unreadable": e["unreadable"]})


def routines(snap):
    return {"%s.%s" % (p, r) for p, e in snap["packages"].items() for r in e["routines"]}


def diffs(a, b):
    """[(what, name, kind)] of the edge a -> b: what is "var" or "routine"; kind added, removed, type-changed or
    default-changed (variables), added or removed (routines). Sorted (variables first, then routines, by name)."""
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
        elif sa[1] != sb[1]:
            out.append(("var", n, "default-changed"))
    ra, rb = routines(a), routines(b)
    out += [("routine", n, "added") for n in sorted(rb - ra)]
    out += [("routine", n, "removed") for n in sorted(ra - rb)]
    return out


def explains(entry, what, name, b):
    """True when the entry names the variable/routine with snapshot b's end state."""
    k = entry["kind"]
    if what == "routine":
        present = name in routines(b)
        if k == "added":
            return entry.get("routine") == name and present
        if k == "model-removed":
            return name in entry["routines"] and not present
        return False
    if entry.get("var") != name:
        return False
    sb = var_state(b, name)
    if k == "removed":
        return sb is None
    if sb is None:
        return False
    if k == "added":  # a non-neutral input's value at the snapshot is its `default`
        return entry.get("default", entry["neutral"]) == sb[1]
    if k == "default-changed":
        return entry["new"] == sb[1]
    if k == "type-changed":
        return entry["new_type"] == sb[0] and entry["new"] == sb[1]
    return False


def unexplained(a, b, candidates):
    return [d for d in diffs(a, b) if not any(explains(e, d[0], d[1], b) for e in candidates)]


def coverage(changes, snaps):
    """Problems of the committed data, without git: for every edge A -> B of changes["graph"], every difference is
    explained by an entry in entries(B) - entries(A); entries(B) holds entries(A); every id exists."""
    byid = {e["id"]: e for e in changes["entries"]}
    problems = []
    for b, parents in sorted(changes["graph"].items()):
        eb = set(snaps[b]["entries"])
        missing = eb - set(byid)
        if missing:
            problems.append("%s: unknown entry ids %s" % (b, sorted(missing)[:5]))
        for a in parents:
            ea = set(snaps[a]["entries"])
            if not ea <= eb:
                problems.append("%s -> %s: %s lacks %d entries of its ancestor" % (a, b, b, len(ea - eb)))
            cand = [byid[i] for i in sorted(eb - ea) if i in byid]
            for what, name, kind in unexplained(snaps[a], snaps[b], cand):
                problems.append("%s -> %s: %s %s %s not explained" % (a, b, what, name, kind))
    roots = [n for n, p in changes["graph"].items() if not p]
    for r in roots:
        if snaps[r]["entries"]:
            problems.append("%s: a root snapshot holds entries" % r)
    return problems


# ---------------------------------------------------------------------------------------------------------------------
# Git: the graph and the annotation

def _git(*args):
    return subprocess.run(["git"] + list(args), cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, errors="replace", check=True).stdout


def _ref(node):
    return "HEAD" if node == DEV else node + "^{commit}"


def tag_graph(nodes):
    """{node: [maximal ancestor nodes]} by git ancestry (dev = HEAD), parents in the order of `nodes`."""
    def anc(a, b):
        return subprocess.run(["git", "merge-base", "--is-ancestor", _ref(a), _ref(b)], cwd=ROOT).returncode == 0
    A = {b: [a for a in nodes if a != b and anc(a, b)] for b in nodes}
    return {b: [a for a in A[b] if not any(a in A[c] for c in A[b] if c != a)] for b in nodes}


def topo(graph, nodes):
    order, done = [], set()
    while len(order) < len(nodes):
        ready = [n for n in nodes if n not in done and all(p in done for p in graph[n])]
        if not ready:
            raise Exception("the snapshot graph has a cycle")
        order.append(ready[0])
        done.add(ready[0])
    return order


class EdgeLog:
    """The commits of A..B (no merges, newest first) and, per package and name, the commits whose changed lines
    declare it in the package's .v files, or mention it in .m / Python files."""

    def __init__(self, a, b):
        self.subject, self.decl, self.mention = {}, {}, {}
        self._parse(_git("log", "--no-merges", "-p", "-U0", "--format=%x00%H%x09%s", "%s..%s" % (_ref(a), _ref(b)),
                         "--", "*.v"), self._decl_line)
        self._parse(_git("log", "--no-merges", "-p", "-U0", "--format=%x00%H%x09%s", "%s..%s" % (_ref(a), _ref(b)),
                         "--", "*.m", "src/uedge/*.py", "pyscripts/*.py"), self._mention_line)
        self.build_mention = {}
        self._parse(_git("log", "--no-merges", "-p", "-U0", "--format=%x00%H%x09%s", "%s..%s" % (_ref(a), _ref(b)),
                         "--", "setup.py", "Makefile.Forthon", "pyproject.toml"), self._build_line)
        self.order = {}
        for i, line in enumerate(_git("log", "--no-merges", "--format=%H", "%s..%s" % (_ref(a), _ref(b))).split()):
            self.order[line] = i  # 0 = newest

    def _parse(self, text, handle):
        for chunk in text.split("\x00")[1:]:
            head, _, body = chunk.partition("\n")
            sha, _, subj = head.partition("\t")
            self.subject[sha] = subj
            path, header = None, False
            for line in body.splitlines():
                if line.startswith("diff --git "):
                    m = re.match(r"^diff --git a/(.*) b/(.*)$", line)
                    path, header = (m.group(2) if m else None), True
                    continue
                if header:
                    header = not line.startswith("@@")
                    continue
                if line[:1] in "+-" and path:
                    handle(sha, path, line[0], line[1:])

    def _decl_line(self, sha, path, sign, text):
        if text.lstrip().startswith("#") or text.lstrip().startswith("*"):
            return
        m = DECL_RE.match(text)
        if not m:
            return
        pkg = path.split("/")[0]
        d = self.decl.setdefault((pkg, m.group(1)), {}).setdefault(sha, {"+": set(), "-": set()})
        d[sign].add(re.sub(r"\s+", " ", text.split("#")[0]).strip())

    def _mention_line(self, sha, path, sign, text):
        code = text.split("#")[0] if path.endswith(".py") else text
        top = path.split("/")[0]
        for w in set(WORD_RE.findall(code)):
            self.mention.setdefault(w, {}).setdefault(sha, set()).add(top)

    def _build_line(self, sha, path, sign, text):
        for w in set(WORD_RE.findall(text)):
            self.build_mention.setdefault(w, set()).add(sha)

    def package_commit(self, pkg):
        """The earliest commit of the range whose build files (setup.py, Makefile.Forthon, pyproject.toml) changed a
        line naming the package: for every name of a package that the older snapshot lacks."""
        shas = sorted(self.build_mention.get(pkg, ()), key=lambda s: self.order.get(s, 1 << 30))
        return (shas[-1], "the first build of package %s" % pkg) if shas else (None, None)

    def commit_for(self, pkg, name, kind, new_package=False):
        """(sha, how) of the commit that made the change, or (None, None). new_package: the older snapshot lacks
        the package, so an addition without its own declaration change comes from the package's first build."""
        cands = self.decl.get((pkg, name), {})
        if cands:
            shas = sorted(cands, key=lambda s: self.order.get(s, 1 << 30))  # newest first
            if kind in ("added",):
                pure = [s for s in shas if cands[s]["+"] and not cands[s]["-"]]
                pick = (pure or shas)[-1]
            elif kind in ("removed",):
                pure = [s for s in shas if cands[s]["-"] and not cands[s]["+"]]
                pick = (pure or shas)[0]
            else:
                real = [s for s in shas if cands[s]["+"] != cands[s]["-"]]
                pick = (real or shas)[0]
            return pick, "%s/*.v declaration" % pkg
        if new_package:
            return self.package_commit(pkg)
        shas = [s for s, tops in self.mention.get(name, {}).items() if pkg in tops or "src" in tops
                or "pyscripts" in tops]
        if len(shas) == 1:
            return shas[0], "the only commit whose changed code names it"
        return None, None


_body_cache = {}


def _body(sha):
    if sha not in _body_cache:
        _body_cache[sha] = _git("show", "-s", "--format=%B", sha)
    return _body_cache[sha]


# ---------------------------------------------------------------------------------------------------------------------
# Seeding

def git_history(node):
    """The commits in a snapshot's git history (the tag commit's ancestors and itself; HEAD for dev)."""
    return set(_git("rev-list", _ref(node)).split())


def seed(snaps, graph, order, log_for=EdgeLog, history=git_history):
    """(entries, membership) seeded along the graph. membership {node: sorted ids}: an entry with a commit belongs to
    every node whose history(node) holds it (one entry per change, owner T256), and also to the node it was found in
    and its descendants (the same nodes in git; the only rule for an entry without a commit). An entry of another
    line whose commit is in B's history but not in A's explains a difference of A -> B as an entry of A -> B does."""
    entries, mem, found = [], {}, {}
    hist = {n: history(n) for n in order}

    def new_entry(e):
        e["id"] = "C%04d" % (len(entries) + 1)
        entries.append(e)
        return e

    for b in order:
        inherited = set().union(*(mem[p] for p in graph[b])) if graph[b] else set()
        via_commit = {e["id"] for e in entries if e["commit"] and e["commit"] in hist[b]} - inherited
        mb = inherited | via_commit
        for a in graph[b]:
            cand = [entries[int(i[1:]) - 1] for i in sorted(mb - mem[a])]
            cand = [e for e in cand if not (e["commit"] and e["commit"] in hist[a])]  # a holds it (other line)
            todo = unexplained(snaps[a], snaps[b], cand)
            if not todo:
                continue
            log = log_for(a, b)
            removed_routines = {}
            for what, name, kind in todo:
                sha, e = _entry(snaps, a, b, what, name, kind, log)
                if e is None:
                    removed_routines.setdefault(sha, []).append(name)
                    continue
                e = new_entry(e)
                mb.add(e["id"])
                found[e["id"]] = b
            for sha in sorted(removed_routines, key=lambda s: (s is None, s or "")):
                names = sorted(removed_routines[sha])
                e = new_entry({"kind": "model-removed", "selected_by": "unknown", "routines": names,
                               "last_tags": [a], "archive": a, "commit": sha,
                               "reason": log.subject.get(sha, "unknown") if sha else "unknown",
                               "source": "snapshots %s -> %s" % (a, b) + (
                                   "; git %s (routine declarations removed)" % sha[:10] if sha else "")})
                mb.add(e["id"])
                found[e["id"]] = b
        mem[b] = mb
    for e in entries:  # a node processed before the entry was found, on the other line
        for n in order:
            if e["commit"] and e["commit"] in hist[n]:
                mem[n].add(e["id"])
    # A change that a later commit undid before the next snapshot is in that snapshot's history, and so is its
    # undoing, but no edge shows either (305133c6 moved coronalimpfname from com to api, 40f8c8fc moved it back, both
    # inside v8.1.2-beta.0 -> v9.0.0-beta.1, while v8.1.2-patch.0 holds only the first). Every difference between two
    # snapshots T and R must be explained by an entry of exactly one history (pair_coverage); one that is not gets the
    # commit of R's history that git names for it, with R's end state, in the snapshots whose history holds it.
    for r in order:
        for t in order:
            if t == r:
                continue
            todo = _pair_unexplained(snaps, t, r, entries, mem)
            if not todo:
                continue
            log = log_for(t, r)
            for what, name, kind in todo:
                sha, e = _entry(snaps, t, r, what, name, kind, log)
                if e is None or not sha or sha not in hist[r] or sha in hist[t]:
                    continue  # the pair (r, t) may name it, else build() reports it
                e["source"] = e["source"].replace("snapshots %s -> %s" % (t, r), "snapshots %s vs %s (no edge: "
                                                  "undone in the history between them)" % (t, r))
                e = new_entry(e)
                found[e["id"]] = r
                for n in order:
                    if sha in hist[n]:
                        mem[n].add(e["id"])
    for e in entries:
        if e["kind"] in ("removed", "model-removed"):
            e["last_tags"] = last_tags(e, snaps, graph, order, mem)
    return entries, {n: sorted(m) for n, m in mem.items()}


def last_tags(e, snaps, graph, order, mem):
    """The last snapshots that had what a removal removed (`last_tags`), in `order`: every snapshot that holds the
    variable (or one of the routines) and lacks the entry, and is either the parent of an edge into a snapshot that
    holds the entry and lacks the name, or has no descendant that also holds the name and lacks the entry (the latest
    of its line, a leaf such as v8.1.2-patch.0 included)."""
    def holds(n):
        if e["kind"] == "removed":
            return e["var"] in snaps[n]["variables"]
        return bool(set(e["routines"]) & routines(snaps[n]))
    before = {n for n in order if holds(n) and e["id"] not in mem[n]}
    edge = {a for b in order if e["id"] in mem[b] and not holds(b) for a in graph[b] if a in before}
    desc = {n: set() for n in order}
    for n in reversed(order):  # children come after their parents in a topological order
        for p in graph[n]:
            desc[p] |= desc[n] | {n}
    latest = {n for n in before if not desc[n] & before}
    return [n for n in order if n in edge | latest]


def _entry(snaps, a, b, what, name, kind, log):
    """(sha, entry without id) of a difference of a -> b; entry None for a removed routine (grouped by the caller)."""
    pkg = name.split(".")[0]
    short = name.split(".", 1)[1]
    sha, how = log.commit_for(pkg, short, kind, new_package=pkg in snaps[a]["packages_absent"])
    src = "snapshots %s -> %s" % (a, b) + ("; git %s (%s)" % (sha[:10], how) if sha else "")
    reason = log.subject.get(sha, "unknown") if sha else "unknown"
    if what == "routine" and kind == "removed":
        return sha, None
    e = {"kind": kind, "reason": reason, "source": src, "commit": sha}
    if what == "routine":
        e["routine"] = name
        return sha, e
    e["var"] = name
    sa, sb = var_state(snaps[a], name), var_state(snaps[b], name)
    if kind == "added":
        e["neutral"] = sb[1]
        e["neutral_status"] = "unknown" if sha and DEFAULT_RESULTS_CHANGED.search(_body(sha)) else "presumed"
    elif kind == "removed":
        e.update(last_tags=[a], neutral_then=sa[1])
    elif kind == "type-changed":
        e.update(old_type=sa[0], old=sa[1], new_type=sb[0], new=sb[1])
    else:
        e.update(old=sa[1], new=sb[1])
    return sha, e


def _pair_unexplained(snaps, t, r, entries, mem):
    """The differences t -> r that no entry of exactly one history explains (an entry of r's with r's end state, or
    one of t's with t's end state)."""
    byid = {e["id"]: e for e in entries}
    et, er = set(mem[t]), set(mem[r])
    fwd = [byid[i] for i in sorted(er - et) if i in byid]
    back = [byid[i] for i in sorted(et - er) if i in byid]
    return [d for d in diffs(snaps[t], snaps[r])
            if not (any(explains(e, d[0], d[1], snaps[r]) for e in fwd)
                    or any(explains(e, d[0], d[1], snaps[t]) for e in back))]


def pair_coverage(changes, snaps):
    """Problems, without git: for every pair of snapshots (T, R), every difference T -> R is explained by an entry in
    exactly one of their `entries` lists (the restore's symmetric difference, epic 6)."""
    mem = {n: s["entries"] for n, s in snaps.items()}
    problems = []
    nodes = sorted(changes["graph"])
    for t in nodes:
        for r in nodes:
            if t != r:
                for what, name, kind in _pair_unexplained(snaps, t, r, changes["entries"], mem):
                    problems.append("%s vs %s: %s %s %s not explained" % (t, r, what, name, kind))
    return problems


def membership_problems(entries, mem, history=git_history):
    """Where the membership differs from the owner's rule (an entry with a commit is in exactly the snapshots whose
    git history holds the commit): found-in plus descendants must add no snapshot that lacks the commit."""
    hist = {n: history(n) for n in mem}
    held = {}
    for n, ids in mem.items():
        for i in ids:
            held.setdefault(i, set()).add(n)
    out = []
    for e in entries:
        if e.get("commit"):
            want = {n for n in mem if e["commit"] in hist[n]}
            if held.get(e["id"], set()) != want:
                out.append("%s: in %s, its commit is in %s" % (e["id"], sorted(held.get(e["id"], ())), sorted(want)))
    return out


def _name(e):
    return e.get("var") or e.get("routine") or ",".join(e.get("routines", [])) or e.get("old_name", "")


def add_behaviour(entries, curated=None):
    """Append the behaviour-changed entries of CURATED (keys ("behaviour-changed", commit)), in the table's order;
    returns them."""
    table = CURATED if curated is None else curated
    added = []
    for (kind, sha), (fields, why) in table.items():
        if kind != "behaviour-changed":
            continue
        e = {"id": "C%04d" % (len(entries) + 1), "kind": kind, "commit": sha, "source": why}
        e.update(fields)
        entries.append(e)
        added.append(e)
    return added


def apply_curated(entries, curated=None):
    """Set the curated fields (CURATED) on the seeded entries; each must match exactly one entry (behaviour-changed
    keys are new entries, add_behaviour)."""
    overrides = CURATED if curated is None else curated
    for (kind, name), (fields, why) in sorted(overrides.items()):
        if kind == "behaviour-changed":
            continue
        hits = [e for e in entries if e["kind"] == kind and _name(e) == name]
        if len(hits) != 1:
            raise Exception("curated (%s, %s) matches %d seeded entries, 1 expected" % (kind, name, len(hits)))
        hits[0].update(fields)
        hits[0]["source"] += "; %s set by %s" % (", ".join(sorted(fields)), why)
    return entries


def unknown_list(changes):
    """[(id, kind, name, field)] of every unknown field: reason, selected_by, neutral_status."""
    out = []
    for e in changes["entries"]:
        name = _name(e)
        for f in ("reason", "selected_by", "neutral_status"):
            if e.get(f) == "unknown":
                out.append((e["id"], e["kind"], name, f))
    return out


def snapshot_paths(nodes):
    return {n: os.path.join(COMPAT, "data", "snapshots", n + ".json") for n in nodes}


def build(nodes):
    schema = _schema()
    paths = snapshot_paths(nodes)
    snaps = {n: schema.load(p) for n, p in paths.items()}
    graph = tag_graph(nodes)
    order = topo(graph, nodes)
    hist = {n: git_history(n) for n in nodes}
    entries, mem = seed(snaps, graph, order, history=hist.get)
    apply_curated(entries)
    for e in add_behaviour(entries):
        _git("cat-file", "-e", e["commit"] + "^{commit}")
        for n in nodes:
            if e["commit"] in hist[n]:
                mem[n] = sorted(set(mem[n]) | {e["id"]})
    problems = membership_problems(entries, mem, history=hist.get)
    if problems:
        raise Exception("membership is not the commit rule:\n  " + "\n  ".join(problems[:30]))
    changes = {"schema": schema.SCHEMA_VERSION, "kind": "changes", "source": CHANGES_SOURCE,
               "graph": {n: graph[n] for n in nodes}, "entries": entries}
    schema.validate_changes(changes)
    for n in nodes:
        snaps[n]["entries"] = mem[n]
    problems = coverage(changes, snaps) + pair_coverage(changes, snaps)
    if problems:
        raise Exception("coverage after seeding:\n  " + "\n  ".join(problems[:30]))
    return schema, changes, snaps, paths


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="recompute; exit 1 when the committed files differ")
    ap.add_argument("--unknown", action="store_true", help="print the unknown list of the committed changes.json")
    a = ap.parse_args(argv)
    nodes = _tags() + [DEV]
    cpath = os.path.join(COMPAT, "data", "changes.json")
    if a.unknown:
        schema = _schema()
        for row in unknown_list(schema.load(cpath)):
            print("%s %-16s %-28s %s" % row)
        return 0
    schema, changes, snaps, paths = build(nodes)
    texts = {cpath: schema.dumps(changes)}
    texts.update({paths[n]: schema.dumps(snaps[n]) for n in nodes})
    if a.check:
        drift = []
        for p, t in texts.items():
            try:
                with open(p) as f:
                    same = f.read() == t
            except OSError:
                same = False
            if not same:
                drift.append(os.path.relpath(p, ROOT))
        print("drift: %s" % (", ".join(drift) or "none"))
        return 1 if drift else 0
    for p, t in texts.items():
        with open(p, "w") as f:
            f.write(t)
    unk = unknown_list(changes)
    kinds = {}
    for e in changes["entries"]:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    print("wrote %s: %d entries %s; dev.json holds %d; %d unknown fields (--unknown lists them)" % (
        os.path.relpath(cpath, ROOT), len(changes["entries"]), kinds, len(snaps[DEV]["entries"]), len(unk)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
