"""Check a result-moving change against its declared impact on the yldot references (epic T161, Phase 1; tracker
T263).

Usage (from a checkout whose tests/yldot is the change's, references/ aside):
    python impact.py parse DECLARATION
    python impact.py diff --declaration FILE [--from-commit BASE] [--change REV] [--variants all|none]
                          [--owner-variants] [--jobs N] --out DIR
    <built python> impact.py _child --family F --out FILE [--defaults] [--ids FILE]

parse  reads every fenced ```impact block of DECLARATION (any markdown file: a spec, a plan, an RCA) and checks it
       against the stored references and the input inventory (below). Exit 0 valid, 1 refused (every defect listed).
diff   (a bug fix, D6) one `Guard: diff` block. Builds BASE (default: the merge base of REV with origin/v9-develop)
       and then REV (default HEAD) --serial in one scratch worktree DIR/src and venv DIR/venv (run_mutations.Scratch;
       make_references.PINS). After each build, every referenced family's defaults in both configurations (with
       diagnostics) and its judged stored variants and sets, each in a fresh child, --jobs at a time; the base build is
       the baseline: a run that fails or fires unmodified is excluded with its reason, never attributed to the change.
       A build is stale, and refused (exit 2), when the SHA-256s of every package extension (site-packages/uedge/*.so:
       aphpy, apipy, bbbpy, compy, ...) equal the baseline's or one is missing, or when its build record
       (uedge/_build_info.json) names another commit or a dirty tree; so a fix outside bbb/ is built and judged
       (run_mutations' rule reads bbbpy alone). Refused (exit 1) when tests/yldot differs from REV's (references/
       excepted), when the references at BASE, at REV and in the working tree differ (the stored references must be
       the base's), when a reference file is absent, or when DIR is not empty. Writes DIR/impact.json (a working document, never committed)
       and DIR/impact.md, prints the SHA-256 of impact.md and the guard's line
       `Impact: <declaration> diff diff exit <code> sha256 <digest>`.
_child runs inside the built venv: one family's defaults and/or the variant ids listed in a JSON file, each in a
       fresh child, every comparison against a STORED reference (a live default would carry the change on both sides).

Stored references (epic D1). Defaults: Store.check against the stored default and flag difference under the
default's tol_i (test_default.py's rule), with the first differing intermediate (array-scaled). Variants and
combination sets, their recorded applied value replayed:
    SENSITIVE  its stored reference under make_references.variant_tolerance (test_variants.py's rule); in a sketch store
               (the owner families: only with --owner-variants) the sketch comparator with the run's own yldot in the
               rtol term (AIUE-99 Q2), blocks without cells;
    EQSET      its index truth and stored layout (a changed layout is unexpected), then its stored reference through
               Store.check_eqset under make_references.eqset_tolerance (not test_eqset's live-default check);
    INERT      the stored default under the default's tol_i; a based INERT set the first stored entry along its chain of
               bases (a SENSITIVE or EQSET base's reference, or the stored default for an INERT base);
    MARGINAL, INVALID, EXCLUDED, and a based INERT set whose base is one of them: not judged, counted per family.
--variants none runs only the defaults and each declared Variant base.

Declaration (a fenced block opened by a line ```impact and closed by ```; `Key: value`, a line starting with a space
continues the previous key, one entry per line for the list keys):
    Guard          diff (a bug fix: the only block of its file), <pkg>.<name>=<number> (a tagged +input/+maybeinput
                   variable of the inventory, the value that turns the guard on), or all (every guard on: required with
                   two or more switch guards, and its Families and blocks cover the union of theirs)
    Check          yldot, flag difference, or both (comma-separated): the parts the change may move; a part with
                   no Blocks / Flag blocks key of its own moves only in the runs that Variant blocks names (never
                   on the defaults) and needs a Variant blocks entry (any one, of any family, waives the refusal)
    Configs        the configurations where the check fires (steady, timestep)
    Families       the families where the code runs in some judged run; the others are negative controls
    Blocks         (list; when Check names yldot) <family>: primary <eq[sp]>, ...[; coupled <eq[sp]>, ...]
    Flag blocks    (list; when Check names flag difference) the same for the flag difference yldot_J - yldot;
                   either key may be left out when a Variant blocks entry covers its part
    Cells          (list, optional) <family>: <eq[sp]> (ix,iy), ...: the primary block fails only in these cells,
                   in every checked part where that block fires (not only the part whose key lists it)
    Variant        (list, optional) <family>: <variant id>, or one bare <variant id> for every family: the base of
                   that family's blocks instead of the defaults; a stored SENSITIVE, EQSET or INERT entry of a full
                   store whose configuration is in Configs
    Variant blocks (list, optional) <family> <variant id>: <eq[sp]>, ...: blocks that variant may move besides the
                   family's primary and coupled ones (in every checked part of that run: the entry names no
                   part, so it is the way a part that moves only in a variant is declared)
    Intermediate   (optional) the first differing intermediate expected on the defaults, or none, with optional
                   per-family exceptions (run_mutations.parse_intermediate's form); absent: reported, not judged
    Accepted       (list, optional) <family> <eq[sp]> (<who, date, why>): an owner acceptance (the block moved to
                   coupled, or a dropped primary; never a primary); unobservable (<who, date, ticket>): the guard has
                   no primary block in any family (a coverage gap, checked by the guards-off proof only)
    Description    free text (not empty): the route of every coupled block (rscalf, an intermediate another residual reads, a
                   boundary row that reads the changed quantity)
Species are Fortran's 1-based ifld/igsp, as in the mutation headers.

Judging (judge), per family and run (the defaults, or a variant id), the fired blocks those of run_mutations.fired:
  - a family not in Families is a negative control: any fired block is unexpected;
  - in a declared family, every run: a fired part not in Check, a fired configuration not in Configs, or a block
    outside the part's primary and coupled blocks (and the run's Variant blocks) is unexpected;
  - in the family's base run (the defaults, or its Variant) every primary block of each checked part fires in each
    declared configuration the run evaluates, else missed (also when only some primaries fire: run_mutations.verdict
    says unexpected there); Cells limits the primary block's failing cells; a declared Intermediate that differs is a
    flag (the defaults only: no variant stores diagnostics); a primary that does not fire in another variant is not
    a miss (the variant may switch the term off);
  - verdict crash (failed on the change, ok on the baseline) > unexpected > missed > expected; excluded when every
    configuration of the run failed or fired on the baseline. A guard whose base runs were all excluded is missed,
    and so is a declared configuration that no base run of a family with a primary block judged (a declaration
    problem, exit 3).
Owner acceptance: the tool never widens a declaration; an Accepted line, mirrored by an Owner entry in the ticket
record's Decisions, is the only way past an unexpected or missed block, and accepted blocks are listed apart.

Exit codes (as run_mutations.py): 0 every verdict expected (parse: valid); 1 refused (an invalid declaration, a tree
that differs, absent or moved references, a non-empty --out); 2 usage, a failed or stale build or a harness error; 3
the owner (missed, unexpected, crash, or an intermediate flag).
"""
import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # tests/, for the yldot package
sys.path.insert(0, str(Path(__file__).resolve().parent))  # tools/, for run_mutations and make_references

import make_references as mr  # noqa: E402
import run_mutations as rm  # noqa: E402

from yldot.harness import manifest as mf  # noqa: E402

SUITE = rm.SUITE
CONFIGS = rm.CONFIGS
PARTS = ("yldot", "flag difference")
PART_KEYS = {"yldot": "Blocks", "flag difference": "Flag blocks"}
REQUIRED = ("Guard", "Check", "Configs", "Families", "Description")
OPTIONAL = ("Blocks", "Flag blocks", "Cells", "Variant", "Variant blocks", "Intermediate", "Accepted")
LIST_KEYS = ("Blocks", "Flag blocks", "Cells", "Variant", "Variant blocks", "Accepted")
JUDGED = ("SENSITIVE", "EQSET", "INERT")
KEY_RE = re.compile(r"^[A-Z][a-z]+( [a-z]+)?$")
GUARD_RE = re.compile(r"^([a-z]{3}\.\w+)=(\S+)$")
OPEN_RE = re.compile(r"^```impact\s*$")
CLOSE_RE = re.compile(r"^```\s*$")
ACCEPTED_RE = re.compile(r"^(\w+) (\w+\[\d+\]) \((.+)\)$")
UNOBSERVABLE_RE = re.compile(r"^unobservable \((.+)\)$")
VARIANT_BLOCKS_RE = re.compile(r"^(\w+) (\S+): (.+)$")
HEADER_RE = re.compile(r"^(added rows: )?(yldot|flag difference) (PASS|FAIL)")
FAILING_RE = re.compile(r"^failing per equation: (.*)$")
SKETCH_LINE_RE = re.compile(r"^  (\w+\[\d+\])\S* .*worst \|dP\|/bound (\S+);")
ENTRY_RE = re.compile(r"^  (\w+\[\d+\]) ix=")
SEVERITY = ("expected", "missed", "unexpected", "crash")  # worst last; "excluded" is outside the order
OWNER = ("a block moved outside the declaration, or a declared one did not: ask the owner; fix the code, or record "
         "an Accepted line with an Owner decision in the ticket record. Never widen a declaration to pass.")


class Stop(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- the declaration


@dataclass
class Impact:
    source: str  # "<path>:<line>" of the block's opening fence
    keys: dict
    guard: str = ""
    check: list = field(default_factory=list)
    configs: list = field(default_factory=list)
    families: list = field(default_factory=list)
    blocks: dict = field(default_factory=dict)  # {part: {family: {"primary": [...], "coupled": [...]}}}
    cells: dict = field(default_factory=dict)  # {family: (block, [(ix, iy), ...])}
    variant: dict = field(default_factory=dict)  # {family: variant id}: the family's base
    variant_blocks: dict = field(default_factory=dict)  # {(family, variant id): [block, ...]}
    intermediate: str = None  # None: not declared
    intermediate_by: dict = field(default_factory=dict)
    accepted: list = field(default_factory=list)  # [(family, block, why)]
    unobservable: str = None
    description: str = ""

    @property
    def switch(self):
        return self.guard not in ("diff", "all")

    @property
    def guard_key(self):
        return self.guard.partition("=")[0] if self.switch else None

    def primary(self, part, family):
        return list(self.blocks.get(part, {}).get(family, {}).get("primary", []))

    def allowed(self, part, family, run=None):
        b = self.blocks.get(part, {}).get(family, {})
        out = set(b.get("primary", [])) | set(b.get("coupled", []))
        if run is not None:
            out |= set(self.variant_blocks.get((family, run), []))
        return out

    def base(self, family):
        """The name of the family's base run: its Variant, or "defaults"."""
        return self.variant.get(family, "defaults")

    def accepted_blocks(self, family):
        return {b for f, b, _ in self.accepted if f == family}

    def summary(self):
        return {"source": self.source, "guard": self.guard, "check": self.check, "configs": self.configs,
                "families": self.families, "blocks": self.blocks,
                "cells": {f: [b, [list(c) for c in cells]] for f, (b, cells) in self.cells.items()},
                "variant": self.variant,
                "variant_blocks": {"{} {}".format(*k): v for k, v in self.variant_blocks.items()},
                "intermediate": self.intermediate, "intermediate_by": self.intermediate_by,
                "accepted": [list(a) for a in self.accepted], "unobservable": self.unobservable}


def fenced(text):
    """[(line number of the opening fence, block text)] of every ```impact block; ValueError on an unclosed one."""
    out, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        if OPEN_RE.match(lines[i]):
            start = i
            i += 1
            body = []
            while i < len(lines) and not CLOSE_RE.match(lines[i]):
                body.append(lines[i])
                i += 1
            if i == len(lines):
                raise ValueError("line {}: an ```impact block is not closed".format(start + 1))
            out.append((start + 1, "\n".join(body)))
        i += 1
    return out


def parse_keys(text):
    """{key: value} (a list of lines for the list keys) of one block; ValueError on a malformed line."""
    keys, last = {}, None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith(" "):
            if last is None:
                raise ValueError("continuation line before any key: {!r}".format(line))
            if last in LIST_KEYS:
                keys[last].append(line.strip())
            else:
                keys[last] += " " + line.strip()
            continue
        key, colon, value = line.partition(": ")
        if not colon or not KEY_RE.match(key):
            raise ValueError("not a `Key: value` line: {!r}".format(line))
        if key in keys:
            raise ValueError("key {} twice".format(key))
        if key not in REQUIRED + OPTIONAL:
            raise ValueError("unknown key {}".format(key))
        keys[key] = [value.strip()] if key in LIST_KEYS else value.strip()
        last = key
    missing = [k for k in REQUIRED if k not in keys]
    if missing:
        raise ValueError("keys missing {}".format(missing))
    return keys


def parse_variant(entries, families):
    """{family: variant id} of the Variant entries: per family, or one bare id for every family."""
    if len(entries) == 1 and ": " not in entries[0]:
        return {f: entries[0] for f in families}
    out = {}
    for entry in entries:
        family, sep, vid = entry.partition(": ")
        if not sep or not vid or " " in vid:
            raise ValueError("Variant entry {!r}: need `<family>: <variant id>` or one bare id".format(entry))
        if family in out:
            raise ValueError("Variant: family {} twice".format(family))
        out[family] = vid
    return out


def build(keys, source):
    """The Impact of one block's keys; ValueError on a malformed entry."""
    if not keys["Description"].strip():
        raise ValueError("Description is empty: it must give the route of every coupled block")
    d = Impact(source, keys, guard=keys["Guard"], description=keys["Description"])
    d.check = rm.split_list(keys["Check"])
    d.configs = rm.split_list(keys["Configs"])
    d.families = rm.split_list(keys["Families"])
    for part, key in PART_KEYS.items():
        if key in keys:
            d.blocks[part] = rm.parse_blocks(keys[key])
    d.cells = rm.parse_cells(keys.get("Cells", []))
    d.variant = parse_variant(keys.get("Variant", []), d.families)
    for entry in keys.get("Variant blocks", []):
        hit = VARIANT_BLOCKS_RE.match(entry)
        if not hit:
            raise ValueError("Variant blocks entry {!r}: need `<family> <variant id>: <eq[sp]>, ...`".format(entry))
        k = (hit.group(1), hit.group(2))
        if k in d.variant_blocks:
            raise ValueError("Variant blocks: {} {} twice".format(*k))
        d.variant_blocks[k] = rm.split_list(hit.group(3))
    if "Intermediate" in keys:
        d.intermediate, d.intermediate_by = rm.parse_intermediate(keys["Intermediate"])
    for entry in keys.get("Accepted", []):
        un = UNOBSERVABLE_RE.match(entry)
        hit = ACCEPTED_RE.match(entry)
        if un:
            if d.unobservable is not None:
                raise ValueError("Accepted: unobservable twice")
            d.unobservable = un.group(1)
        elif hit:
            d.accepted.append((hit.group(1), hit.group(2), hit.group(3)))
        else:
            raise ValueError("Accepted entry {!r}: need `<family> <eq[sp]> (<who, date, why>)` or "
                             "`unobservable (<who, date, ticket>)`".format(entry))
    return d


def loads(text, name="<text>"):
    """The Impacts of every ```impact block of a markdown text; ValueError naming the block at fault."""
    out = []
    for line, body in fenced(text):
        source = "{}:{}".format(name, line)
        try:
            out.append(build(parse_keys(body), source))
        except ValueError as e:
            raise ValueError("{}: {}".format(source, e))
    if not out:
        raise ValueError("{}: no ```impact block".format(name))
    return out


def load(path):
    return loads(Path(path).read_text(), str(path))


@dataclass
class Facts:
    """What parse checks a declaration against: store_facts of the referenced families, their manifests, the variant
    plan {id: Variant} and the input inventory {key: inputs.Var}."""
    stores: dict
    manifests: dict
    plan: dict
    inventory: dict


def facts(families=None):
    from yldot.harness import inputs, variants

    families = rm.referenced() if families is None else families
    return Facts(rm.store_facts(families), {f: mf.load(f) for f in families}, {v.id: v for v in variants.plan()},
                 inputs.parse())


def label_problems(where, labels, valid):
    out = []
    for label in labels:
        hit = rm.BLOCK_RE.match(label)
        if not hit or hit.group(1) not in rm.EQ_NAMES:
            out.append("{}: {!r} is not eq[species]".format(where, label))
        elif valid is not None and label not in valid:
            out.append("{}: {} is not a block of the stored reference".format(where, label))
    return out


def variant_entry_problems(d, where, family, vid, fx, base):
    """The defects of a variant a block names (a base or a Variant blocks entry), and its valid labels (or None)."""
    m = fx.manifests.get(family)
    if m is None:
        return ["{}: {} has no references".format(where, family)], None
    e = (m.get("variables") or {}).get(vid)
    if e is None:
        return ["{}: {} stores no variant {}".format(where, family, vid)], None
    out = []
    if m["store"] != "full" and base:
        out.append("{}: {} is a {} store; a base needs a full store (run_mutations.variant_problems)".format(
            where, family, m["store"]))
    if e["class"] not in JUDGED:
        out.append("{}: {} stores {} as {}, not judged (need one of {})".format(where, family, vid, e["class"],
                                                                                ", ".join(JUDGED)))
    if base and e["config"] not in d.configs:
        out.append("{}: {} runs in {}, not among Configs {}".format(where, vid, e["config"], d.configs))
    v = fx.plan.get(vid)
    if v is None:
        out.append("{}: {} is not a variant of the inventory".format(where, vid))
    elif d.switch and d.guard_key in v.keys:
        out.append("{}: the guard {} is one of {}'s keys {} (the order of the two would decide)".format(
            where, d.guard_key, vid, list(v.keys)))
    valid = sorted(e["layout"]["rows"]) if e["class"] == "EQSET" and e.get("layout") else None
    return out, valid


def block_problems(d, fx):
    """Every defect of one block taken alone."""
    out = []
    if d.guard not in ("diff", "all"):
        hit = GUARD_RE.match(d.guard)
        if not hit:
            out.append("Guard {!r}: need diff, all or <pkg>.<name>=<number>".format(d.guard))
        else:
            var = fx.inventory.get(hit.group(1))
            if var is None:
                out.append("Guard {}: no such variable in any .v file".format(hit.group(1)))
            elif not var.tagged:
                out.append("Guard {}: not tagged +input or +maybeinput".format(hit.group(1)))
            try:
                if not math.isfinite(float(hit.group(2))):
                    raise ValueError
            except ValueError:
                out.append("Guard {}: the value {!r} is not a finite number".format(hit.group(1), hit.group(2)))
    if not d.check or set(d.check) - set(PARTS) or len(set(d.check)) != len(d.check):
        out.append("Check {} not a subset of {}".format(d.check, list(PARTS)))
    if not d.configs or set(d.configs) - set(CONFIGS) or len(set(d.configs)) != len(d.configs):
        out.append("Configs {} not a subset of {}".format(d.configs, list(CONFIGS)))
    if not d.families or len(set(d.families)) != len(d.families):
        out.append("Families {} empty or repeated".format(d.families))
    for f in d.families:
        if f not in fx.stores:
            out.append("Families: {} is not a family with references".format(f))
    for part, key in PART_KEYS.items():
        if part in d.check and key not in d.keys and not d.variant_blocks:
            out.append("Check names {} but {} is missing (and no Variant blocks entry covers it)".format(part, key))
        if part not in d.check and key in d.keys:
            out.append("{} given but Check does not name {}".format(key, part))
    named = set()
    for part, fams in d.blocks.items():
        key = PART_KEYS[part]
        for f, b in fams.items():
            named.add(f)
            if f not in d.families:
                out.append("{}: {} is not in Families".format(key, f))
            valid = fx.stores[f]["blocks"] if f in fx.stores else None
            out += label_problems("{} {}".format(key, f), b["primary"] + b["coupled"], valid)
            both = sorted(set(b["primary"]) & set(b["coupled"]))
            if both:
                out.append("{} {}: {} both primary and coupled".format(key, f, both))
    for f in d.families:
        if f not in named:
            out.append("Families: {} has no entry in {}".format(f, " or ".join(PART_KEYS[p] for p in d.check)))
    if not any(d.primary(p, f) for p in d.blocks for f in d.families) and d.unobservable is None:
        out.append("no primary block in any family: the change is unobservable in yldot; only an owner's "
                   "`Accepted: unobservable (<who, date, ticket>)` lets it pass")
    for f, (block, _) in d.cells.items():
        if not any(block in d.primary(p, f) for p in d.blocks):
            out.append("Cells {}: {} is not a primary block of that family".format(f, block))
    for f, vid in d.variant.items():
        if f not in d.families:
            out.append("Variant: {} is not in Families".format(f))
        out += variant_entry_problems(d, "Variant {}".format(f), f, vid, fx, True)[0]
    for (f, vid), labels in d.variant_blocks.items():
        where = "Variant blocks {} {}".format(f, vid)
        if f not in d.families:
            out.append("{}: {} is not in Families".format(where, f))
        bad, valid = variant_entry_problems(d, where, f, vid, fx, False)
        out += bad + label_problems(where, labels, valid if valid is not None else fx.stores.get(f, {}).get("blocks"))
    for f in d.intermediate_by:
        if f not in d.families:
            out.append("Intermediate: exception for {}, which is not in Families".format(f))
    for f, block, _ in d.accepted:
        if f not in d.families:
            out.append("Accepted: {} is not in Families".format(f))
        if any(block in d.primary(p, f) for p in d.blocks):
            out.append("Accepted {} {}: still a primary block (an acceptance moves it to coupled or drops it)".format(
                f, block))
        out += label_problems("Accepted {}".format(f), [block], fx.stores.get(f, {}).get("blocks"))
    return out


def problems(decls, fx):
    """Every defect of a declaration file's blocks, each prefixed with its block's source."""
    out = []
    for d in decls:
        out += ["{}: {}".format(d.source, p) for p in block_problems(d, fx)]
    guards = [d for d in decls if d.switch]
    alls = [d for d in decls if d.guard == "all"]
    diffs = [d for d in decls if d.guard == "diff"]
    if diffs and len(decls) > 1:
        out.append("a Guard: diff block must be the only block of its file ({} blocks)".format(len(decls)))
    keys = [d.guard_key for d in guards]
    for k in sorted({k for k in keys if keys.count(k) > 1}):
        out.append("Guard {} in more than one block".format(k))
    if len(guards) >= 2 and len(alls) != 1:
        out.append("{} switch guards need one Guard: all block, found {}".format(len(guards), len(alls)))
    if len(guards) < 2 and alls:
        out.append("a Guard: all block needs two or more switch guards, found {}".format(len(guards)))
    for a in alls:
        for d in guards:
            lost = sorted(set(d.families) - set(a.families))
            if lost:
                out.append("{}: Guard all lacks {}'s families {}".format(a.source, d.guard, lost))
            for part in d.blocks:
                for f in d.blocks[part]:
                    short = sorted(d.allowed(part, f) - a.allowed(part, f))
                    if short:
                        out.append("{}: Guard all {} {} lacks {}'s blocks {}".format(a.source, PART_KEYS[part], f,
                                                                                       d.guard, short))
    return out


def from_mutation(m):
    """The `Guard: diff` impact block (text) of a mutation's header (a run_mutations.Mutation): its Check, Configs,
    Families, Blocks (as Blocks or Flag blocks), Cells, Variant and Intermediate as declared. A locality mutation has
    no impact form (ValueError)."""
    if m.check not in PART_KEYS:
        raise ValueError("{}: Check {!r} has no impact form".format(m.name, m.check))
    lines = ["Guard: diff", "Check: {}".format(m.check), "Configs: {}".format(", ".join(m.configs)),
             "Families: {}".format(", ".join(m.families))]
    entries = ["{}: primary {}{}".format(f, ", ".join(b["primary"]), "; coupled " + ", ".join(b["coupled"])
                                         if b["coupled"] else "") for f, b in m.blocks.items()]
    lines += ["{}: {}".format(PART_KEYS[m.check], entries[0])] + [" " + e for e in entries[1:]]
    cells = ["{}: {} {}".format(f, b, ", ".join("({},{})".format(*c) for c in cs)) for f, (b, cs) in m.cells.items()]
    if cells:
        lines += ["Cells: " + cells[0]] + [" " + c for c in cells[1:]]
    if m.variant:
        lines.append("Variant: {}".format(m.variant))
    lines.append("Intermediate: {}".format(m.keys["Intermediate"]))
    lines.append("Description: the header of tests/yldot/mutations/{}.patch, translated (T263, S2)".format(m.name))
    return "```impact\n" + "\n".join(lines) + "\n```\n"


# ---------------------------------------------------------------- judging


def reference_of(variables, vid):
    """(kind, id) of the stored reference a judged variant is compared with: ("variant", id) a SENSITIVE entry's,
    ("eqset", id) an EQSET entry's, ("default", None); or (None, reason) when the entry is not judged."""
    e = variables[vid]
    if e["class"] == "SENSITIVE":
        return "variant", vid
    if e["class"] == "EQSET":
        return "eqset", vid
    if e["class"] != "INERT":
        return None, e["class"]
    if not e.get("base"):
        return "default", None
    b = variables.get(e["base"])
    if b is None:
        return None, "INERT, base {} not stored".format(e["base"])
    if b["class"] == "SENSITIVE":
        return "variant", e["base"]
    if b["class"] == "EQSET":
        return "eqset", e["base"]
    if b["class"] == "INERT" and not b.get("base"):
        return "default", None
    return None, "INERT, base {} {}".format(e["base"], b["class"])


def worse(a, b):
    """The more severe of two verdicts (crash > unexpected > missed > expected; excluded below expected)."""
    rank = {v: i for i, v in enumerate(("excluded",) + SEVERITY)}
    return a if rank[a] >= rank[b] else b


def judge_run(d, family, name, result, baseline):
    """{"verdict", "problems", "flags", "excluded", "accepted", "fired", "max_ratio"} of one run (the defaults, or a
    variant id) of one family: result and baseline are the child's {config: ...} on the change's and the base's
    build. problems: dicts {kind, text, config, part, block, ratio, cells, intermediate}."""
    active = family in d.families
    base = active and name == d.base(family)
    out = {"verdict": "expected", "problems": [], "flags": [], "excluded": [], "accepted": [], "fired": {},
           "max_ratio": 0.0, "base": base}
    ok = {}
    for config, r in result.items():
        b = (baseline or {}).get(config)
        if b is None:
            out["excluded"].append("{}: no baseline run".format(config))
        elif b.get("status") != "ok":
            out["excluded"].append("{}: baseline {}: {}".format(config, b.get("status"), b.get("message", "")))
        elif rm.fired({config: b}):
            out["excluded"].append("{}: baseline fired {}".format(config, sorted(
                "{} {}".format(p, sorted(cells)) for (c, p), cells in rm.fired({config: b}).items())))
        elif r.get("status") == "layout":
            out["problems"].append({"kind": "unexpected", "config": config, "text": "{}: the equation layout "
                                    "changed: {}".format(config, r.get("message", ""))})
        elif r.get("status") != "ok":
            out["problems"].append({"kind": "crash", "config": config, "text": "{}: {}: {}".format(
                config, r.get("status"), r.get("message", ""))})
        else:
            ok[config] = r
    out["judged_configs"] = sorted(ok)
    if not ok and not out["problems"]:
        out["verdict"] = "excluded"
        return out
    got = rm.fired(ok)
    out["intermediate"] = {c: r["intermediate"] for c, r in ok.items() if r.get("intermediate")}
    accepted = d.accepted_blocks(family) if active else set()
    for (config, part), cells in sorted(got.items()):
        p = ok[config]["parts"][part]
        ratios = p.get("block_ratio", {})
        out["max_ratio"] = max(out["max_ratio"], p.get("max_ratio", 0.0))
        out["fired"]["{} {}".format(config, part)] = sorted(cells)

        def unexpected(block, why):
            out["problems"].append({"kind": "unexpected", "config": config, "part": part, "block": block,
                                    "ratio": ratios.get(block), "cells": cells.get(block, []),
                                    "intermediate": ok[config].get("intermediate"), "text": why})

        if not active:
            for block in sorted(cells):
                unexpected(block, "{} {}: {} fired where the change is inactive (not in Families)".format(
                    config, part, block))
            continue
        if part not in d.check:
            for block in sorted(cells):
                unexpected(block, "{} {}: {} fired in a part Check does not name".format(config, part, block))
            continue
        if config not in d.configs:
            for block in sorted(cells):
                unexpected(block, "{} {}: {} fired in a configuration Configs does not name".format(config, part,
                                                                                                  block))
            continue
        allowed = d.allowed(part, family, name)
        for block in sorted(set(cells) - allowed):
            unexpected(block, "{} {}: {} fired outside primary and coupled".format(config, part, block))
        out["accepted"] += ["{} {}: {}".format(config, part, b) for b in sorted(set(cells) & accepted)]
        if base and family in d.cells:
            block, want = d.cells[family]
            outside = sorted({tuple(c) for c in cells.get(block, [])} - set(want))
            if outside:
                unexpected(block, "{} {}: {} failed in cells {} outside {}".format(config, part, block, outside, want))
    if base:
        for config in sorted(ok):
            if config not in d.configs:
                continue
            for part in d.check:
                missing = sorted(set(d.primary(part, family)) - set(got.get((config, part), {})))
                if missing:
                    out["problems"].append({"kind": "missed", "config": config, "part": part, "text": "{} {}: "
                                            "primary {} did not fire".format(config, part, missing)})
            if (name == "defaults" and d.intermediate is not None and "yldot" in d.check
                    and (config, "yldot") in got):
                first = ok[config].get("intermediate")
                want = d.intermediate_by.get(family, d.intermediate)
                if (first or "none") != want:
                    out["flags"].append("{}: first differing intermediate {}, expected {}".format(config, first, want))
    for p in out["problems"]:
        out["verdict"] = worse(out["verdict"], p["kind"])
    return out


def judge(d, family, runs, baseline, not_judged=None):
    """The result of one family: runs and baseline {"defaults" | variant id: {config: ...}} on the change's and the
    base's build; not_judged: {reason: count} of its variants left out. verdict: the worst run's; base_verdict: the
    base run's (the defaults, or the family's Variant), the one compared with run_mutations' verdict."""
    res = {"runs": {}, "not_judged": dict(not_judged or {})}
    for name in sorted(runs, key=lambda n: (n != "defaults", n)):
        res["runs"][name] = judge_run(d, family, name, runs[name], baseline.get(name))
    base = d.base(family) if family in d.families else "defaults"
    res["base"] = base
    res["base_verdict"] = res["runs"][base]["verdict"] if base in res["runs"] else "not run"
    verdict = "expected"
    for r in res["runs"].values():
        verdict = worse(verdict, r["verdict"])
    res["verdict"] = verdict
    res["flags"] = [f for r in res["runs"].values() for f in r["flags"]]
    return res


def guard_missed(d, results):
    """A declaration-level problem (text, or None) when no base run of a family with a primary block was judged (all
    excluded or not run), or when a declared configuration was judged in no such base run: the guard's primary
    blocks were never checked there."""
    with_primary = [f for f in d.families if any(d.primary(p, f) for p in d.blocks)]
    if not with_primary:
        return None
    judged = [f for f in with_primary if results.get(f, {}).get("base_verdict") not in ("excluded", "not run", None)]
    if not judged:
        return "no base run of {} was judged (excluded or not run)".format(with_primary)
    seen = set()
    for f in with_primary:
        r = results.get(f, {})
        seen |= set(r.get("runs", {}).get(r.get("base"), {}).get("judged_configs", []))
    lost = [c for c in d.configs if c not in seen]
    if lost:
        return "no base run judged in {} (declared in Configs; excluded, not run or not evaluated)".format(
            ", ".join(lost))
    return None


def exit_code(results, declaration_problems=()):
    """0 when every family is expected (or excluded) without flags and the guard was checked somewhere, else 3."""
    bad = any(r["verdict"] in ("missed", "unexpected", "crash") or r["flags"] for r in results.values())
    if bad or declaration_problems:
        print(OWNER, file=sys.stderr)
        return 3
    return 0


# ---------------------------------------------------------------- report


def fmt_ratio(x):
    return "-" if x is None else "{:.3g}".format(x)


def markdown(d, results, meta):
    """The owner's table (one per change), the variant summary per family and every problem."""
    fams = list(results)
    lines = ["# Impact: {} ({})".format(d.guard, d.source), "",
             "Change {} against base {}; declared families {}; check {}; configs {}.".format(
                 meta.get("change", "?")[:12], meta.get("base", "?")[:12], ", ".join(d.families), ", ".join(d.check),
                 ", ".join(d.configs)), "",
             "| family | run | config | verdict | fired blocks | largest \\|diff\\|/tol | first intermediate | "
             "accepted |", "|---|---|---|---|---|---|---|---|"]
    for f in fams:
        r = results[f]
        base = r["base"]
        for name in ["defaults"] + ([base] if base != "defaults" else []):
            run = r["runs"].get(name)
            if run is None:
                lines.append("| {} | {} | | not run | | | | |".format(f, name))
                continue
            configs = sorted({k.split(" ")[0] for k in run["fired"]}) or ["-"]
            for config in configs:
                fired = "; ".join("{}: {}".format(k.partition(" ")[2], ", ".join(v)) for k, v in run["fired"].items()
                                  if k.startswith(config + " "))
                inter = run.get("intermediate", {}).get(config, "")
                lines.append("| {} | {}{} | {} | {} | {} | {} | {} | {} |".format(
                    f, name, " (base)" if run["base"] else "", config, run["verdict"], fired, fmt_ratio(
                        run["max_ratio"] if run["fired"] else None), inter or "",
                    ", ".join(a for a in run["accepted"] if a.startswith(config + " "))))
    lines += ["", "## Variants", "",
              "| family | judged | quiet | moved within | unexpected | missed | crash | excluded (baseline) | "
              "not judged |", "|---|---|---|---|---|---|---|---|---|"]
    for f in fams:
        r = results[f]
        vs = {n: x for n, x in r["runs"].items() if n != "defaults"}
        count = {k: 0 for k in ("quiet", "within", "unexpected", "missed", "crash", "excluded")}
        for x in vs.values():
            if x["verdict"] == "expected":
                count["within" if x["fired"] else "quiet"] += 1
            else:
                count[x["verdict"]] += 1
        nj = ", ".join("{} {}".format(k, v) for k, v in sorted(r["not_judged"].items())) or "0"
        lines.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            f, len(vs), count["quiet"], count["within"], count["unexpected"], count["missed"], count["crash"],
            count["excluded"], nj))
    probs = []
    for f in fams:
        for name, run in results[f]["runs"].items():
            what = "defaults" if name == "defaults" else "variant {}".format(name)
            for p in run["problems"]:
                extra = ""
                if p["kind"] == "unexpected" and p.get("block"):
                    extra = " (largest |diff|/tol {}{}{})".format(
                        fmt_ratio(p.get("ratio")), "; first intermediate {}".format(p["intermediate"])
                        if name == "defaults" and p.get("intermediate") else "",
                        "; cells {}".format(p["cells"][:12]) if p.get("cells") else "")
                probs.append("- {} {} ({}): {}: {}{}".format(f, what, p.get("config", ""), p["kind"], p["text"],
                                                             extra))
            for flag in run["flags"]:
                probs.append("- {} {}: flag: {}".format(f, what, flag))
            if run["base"] and run["excluded"]:
                probs.append("- {} {} (base): excluded: {}".format(f, what, "; ".join(run["excluded"])))
    for p in meta.get("declaration_problems", []):
        probs.append("- declaration: missed: {}".format(p))
    excluded = ["- {} {}: {}".format(f, n, "; ".join(x["excluded"])) for f in fams
                for n, x in results[f]["runs"].items() if x["excluded"] and not x["base"]]
    lines += ["", "## Problems", ""] + (probs or ["none"])
    if excluded:
        lines += ["", "## Excluded by the baseline (not attributed to the change)", ""] + excluded
    acc = ["- {} {}: {}".format(f, b, why) for f, b, why in d.accepted]
    if d.unobservable:
        acc.append("- unobservable: {}".format(d.unobservable))
    if acc:
        lines += ["", "## Accepted (owner)", ""] + acc
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- child side


def summarize(new, ref, tol, imap):
    """A part's summary (run_mutations.part_summary's keys, which run_mutations.fired reads) plus the largest
    |diff|/tol per failing block."""
    import numpy as np

    from yldot.harness import compare

    c = compare.compare(new, ref, tol, imap, worst=1)
    with np.errstate(invalid="ignore", over="ignore", divide="ignore"):
        r = np.abs(np.asarray(new, dtype=float) - np.asarray(ref, dtype=float)) / np.asarray(tol, dtype=float)
    r[~np.isfinite(r)] = np.inf
    cells, ratios = {}, {}
    for i in map(int, c.fail_mask.nonzero()[0]):
        label = "{}[{}]".format(imap.eq[i], imap.species[i])
        cells.setdefault(label, []).append([int(imap.ix[i]), int(imap.iy[i])])
        ratios[label] = max(ratios.get(label, 0.0), float(r[i]))
    return {"ok": bool(c.ok), "n_fail": int(c.n_fail), "max_ratio": max(ratios.values(), default=0.0),
            "cells": cells, "block_ratio": ratios}


def sketch_parts(lines):
    """{part: summary} from a Store check's report lines on a sketch store: the failing blocks of each part (no cells;
    the ratio of a sketch block is its |dP| / bound, of an added row |diff| / tol)."""
    parts, part = {}, None
    for line in lines:
        hit = HEADER_RE.match(line)
        if hit:
            part = hit.group(2)
            parts.setdefault(part, {"ok": True, "n_fail": 0, "max_ratio": 0.0, "cells": {}, "block_ratio": {}})
            if hit.group(3) == "FAIL":
                parts[part]["ok"] = False
            continue
        if part is None:
            continue
        p = parts[part]
        failing = FAILING_RE.match(line)
        if failing:
            for entry in rm.split_list(failing.group(1)):
                block, _, n = entry.rpartition(" ")
                if int(n):
                    p["cells"].setdefault(block, [])
            continue
        sk = SKETCH_LINE_RE.match(line)
        if sk:
            block, ratio = sk.group(1), float(sk.group(2))
            p["cells"].setdefault(block, [])
            p["block_ratio"][block] = max(p["block_ratio"].get(block, 0.0), ratio)
            continue
        en = ENTRY_RE.match(line)
        if en:
            p["cells"].setdefault(en.group(1), [])
            ratio = re.search(r" ratio (\S+) ", line)
            if ratio:
                p["block_ratio"][en.group(1)] = max(p["block_ratio"].get(en.group(1), 0.0), float(ratio.group(1)))
    for p in parts.values():
        p["n_fail"] = len(p["cells"])
        p["max_ratio"] = max(p["block_ratio"].values(), default=0.0)
    return parts


def consistent(family, name, chk, parts):
    if chk.ok != all(p["ok"] for p in parts.values()):
        raise Stop(2, "{} {}: Store.check says {} but the comparisons {}".format(
            family, name, chk.ok, {k: p["ok"] for k, p in parts.items()}))


def defaults_result(runner, s, family, regions, tol):
    """{config: ...} of the defaults, as run_mutations.child decides them (Store.check with diagnostics)."""
    import numpy as np

    from yldot.harness import compare
    from yldot.harness.compare import DIAG_SCALED_RTOL, first_difference

    res = {}
    for config in CONFIGS:
        r = runner.evaluate(family, config=config, diagnostics=True)
        if not r.ok:
            res[config] = {"status": r.status, "message": mr.error_reason(r), "log_tail": r.log_tail}
            continue
        imap = compare.index_map(r.data, regions)
        t = compare.tolerances(s.default(config), s.sigma(config), tol["rtol"], tol["rule"]["k"], imap).tol
        y, yj = np.asarray(r.data["yldot"]), np.asarray(r.data["yldot_J"])
        try:
            chk = s.check(config, None, y, yj, t, imap, r.data["diagnostics"], r.data.get("live"))
        except Exception as e:  # noqa: BLE001  the index map differs: the change moved the layout
            res[config] = {"status": "layout", "message": str(e)}
            continue
        parts = {"yldot": summarize(y, s.default(config), t, imap),
                 "flag difference": summarize(yj - y, s.jflag(config), t, imap)}
        consistent(family, config, chk, parts)
        d = first_difference(*s.diagnostic_pair(config, r.data["diagnostics"], r.data.get("live")),
                             rtol=DIAG_SCALED_RTOL, scaled=True)
        res[config] = {"status": "ok", "parts": parts, "intermediate": d.name if d else None,
                       "first_difference": str(d) if d else None}
    return res


def variant_result(runner, s, family, plan, vid, regions, tol):
    """{config: ...} of one judged variant, its applied value replayed, against its stored reference (reference_of);
    status "layout" when the change moved its equation layout."""
    import numpy as np

    from yldot.harness import compare
    from yldot.harness.process import family_dir
    from yldot.harness.store import layout_difference

    variables = s.manifest["variables"]
    e = variables[vid]
    config = e["config"]
    kind, ref_id = reference_of(variables, vid)
    if kind is None:
        raise Stop(2, "{} {}: not judged ({}), sent to a child".format(family, vid, ref_id))
    r = runner.evaluate(family, variant=plan[vid], replay=e["applied"])
    if not r.ok:
        return {config: {"status": r.status, "message": mr.error_reason(r), "log_tail": r.log_tail}}
    fdir = family_dir(family)
    y, yj = np.asarray(r.data["yldot"], np.float64), np.asarray(r.data["yldot_J"], np.float64)
    try:
        if kind == "eqset":
            imap = mr.eqset_map(r.data, regions)
            problem = layout_difference(variables[ref_id]["layout"], imap)
            if problem:
                return {config: {"status": "layout", "message": problem}}
            _, _, added = compare.mapping(s.imap, imap)
            if s.kind == "sketch":
                ref = y.copy()
                ref[added] = s.eqset_added(config, ref_id)[0]
                ref_j = None
            else:
                ref, ref_j = s.eqset(config, ref_id, imap)
            t = mr.eqset_tolerance(fdir, ref, config, s.imap, imap)
            chk = s.check_eqset(config, ref_id, y, yj, t, imap)
        else:
            imap = compare.index_map(r.data, regions)
            if kind == "default":
                t = compare.tolerances(s.default(config), s.sigma(config), tol["rtol"], tol["rule"]["k"], imap).tol
                ref, ref_j = s.default(config), s.jflag(config)
                chk = s.check(config, None, y, yj, t, imap)
            elif s.kind == "sketch":
                t = mr.tolerance(fdir, y, config, imap)
                ref = ref_j = None
                chk = s.check(config, ref_id, y, yj, t, imap)
            else:
                ref, ref_j = s.variant(config, ref_id)
                t = mr.variant_tolerance(fdir, ref, config, s.imap)
                chk = s.check(config, ref_id, y, yj, t, imap)
    except compare.IndexTruthError as err:
        return {config: {"status": "layout", "message": str(err)}}
    except Exception as err:  # noqa: BLE001  StoreError: the index map differs from the stored one
        if "index map differs" in str(err):
            return {config: {"status": "layout", "message": str(err)}}
        raise
    if ref is None or (kind == "eqset" and s.kind == "sketch"):
        parts = sketch_parts(chk.lines)
        for part in PARTS:
            parts.setdefault(part, {"ok": True, "n_fail": 0, "max_ratio": 0.0, "cells": {}, "block_ratio": {}})
    else:
        parts = {"yldot": summarize(y, ref, t, imap), "flag difference": summarize(yj - y, ref_j, t, imap)}
    consistent(family, vid, chk, parts)
    return {config: {"status": "ok", "parts": parts, "intermediate": None, "first_difference": None,
                     "reference": "{} {}".format(kind, ref_id or "")}}


def child(family, out, defaults=False, ids=()):
    """Evaluate one family's defaults (if asked) and the variant ids; write {name: {config: ...}} as JSON to out."""
    from yldot.harness import Runner, compare, open_store, variants

    with open(SUITE / "tolerances.toml", "rb") as f:
        tol = tomllib.load(f)
    runner, res = Runner(), {}
    regions = compare.load_regions(family)
    plan = {v.id: v for v in variants.plan()} if ids else {}
    with open_store(family) as s:
        if defaults:
            res["defaults"] = defaults_result(runner, s, family, regions, tol)
        for vid in ids:
            res[vid] = variant_result(runner, s, family, plan, vid, regions, tol)
    Path(out).write_text(json.dumps(res, indent=1) + "\n")


# ---------------------------------------------------------------- host side


def extension_shas(venv):
    """{extension stem: SHA-256} of every compiled module of the installed uedge package (one per Forthon package, and
    uedgeC)."""
    sos = sorted(Path(venv).glob("lib/python*/site-packages/uedge/*.so"))
    return {p.name.split(".")[0]: hashlib.sha256(p.read_bytes()).hexdigest() for p in sos}


def stale_problem(builds, shas, record, sha):
    """Why a build does not show a fresh build of sha, or None. shas: its extension SHA-256s, builds: the earlier
    builds' of the run; record: the installed build record (_build_info.json, setup.py), None if absent. Stale: no
    extension, one missing that an earlier build had, every extension equal to an earlier build's, or a record that
    names another commit or a dirty tree. Every extension's SHA-256 changes at each build, even of a bbb/-only
    change (T263 probe), so the record's commit is what ties the build to sha."""
    if not shas:
        return "no uedge extension in the venv"
    for prev in builds:
        missing = sorted(set(prev) - set(shas))
        if missing:
            return "extensions {} missing after the build".format(missing)
        if prev == shas:
            return "every extension unchanged ({} of them): a stale build".format(len(shas))
    if record is None:
        return "no build record (uedge/_build_info.json) in the venv"
    if record.get("git_sha") != sha:
        return "the build record names commit {}, the build was of {}".format(record.get("git_sha"), sha[:12])
    if record.get("git_dirty") is not False:
        return "the build record says the tree was dirty ({})".format(record.get("git_dirty"))
    return None


def build_record(venv):
    found = sorted(Path(venv).glob("lib/python*/site-packages/uedge/_build_info.json"))
    return json.loads(found[0].read_text()) if len(found) == 1 else None


class ImpactScratch(rm.Scratch):
    """run_mutations.Scratch (one scratch worktree and venv for the run) with impact.py's stale rule over every package
    extension and the build record, and this file's children."""

    def __init__(self, sha, out, root, run=mr.run, stream=mr.stream):
        super().__init__(sha, out, root, run, stream)
        self.extensions = []  # {stem: SHA-256} per build of this run
        self.at = sha  # the commit the scratch tree holds

    def build(self, log):
        self.builds = []  # Scratch.build's own rule compares bbbpy alone: an api/-only change keeps it
        super().build(log)
        shas = extension_shas(self.venv)
        problem = stale_problem(self.extensions, shas, build_record(self.venv), self.at)
        if problem:
            raise Stop(2, "{} (log: {})".format(problem, log))
        self.extensions.append(shas)
        return shas

    def checkout(self, sha):
        self.git("checkout", "--quiet", "--detach", sha)
        self.at = sha

    def popen(self, argv):
        log = open(Path(argv[argv.index("--out") + 1]).with_suffix(".log"), "w")
        return subprocess.Popen(argv, cwd=str(self.out), env=self.env, stdout=log, stderr=subprocess.STDOUT)

    def evaluate(self, tasks, jobs):
        """Run the (family, out, defaults, ids) tasks with the built python, jobs at a time; {family: {name: ...}}."""
        argv = []
        for family, out, defaults, ids in tasks:
            out.parent.mkdir(parents=True, exist_ok=True)
            cmd = [str(self.python), str(Path(__file__).resolve()), "_child", "--family", family, "--out", str(out)]
            if defaults:
                cmd.append("--defaults")
            if ids:
                idfile = out.with_suffix(".ids.json")
                idfile.write_text(json.dumps(ids) + "\n")
                cmd += ["--ids", str(idfile)]
            argv.append(("{} {}".format(family, out.stem), cmd))
        mr.run_parallel(argv, jobs, popen=self.popen)
        res = {}
        for family, out, _, _ in tasks:
            res.setdefault(family, {}).update(json.loads(out.read_text()))
        return res


def selection(families, manifests, base_ids, variants="all", owner_variants=False):
    """({family: [variant ids to run]}, {family: {reason: count}}) of the judged variants: a full store's when
    variants is "all", a sketch store's only with owner_variants; every family's declared base (base_ids {family:
    id}) always; the rest counted by class or reason."""
    run, skipped = {}, {}
    for f in families:
        variables = manifests[f].get("variables") or {}
        ids, count = [], {}
        for vid in variables:
            kind, why = reference_of(variables, vid)
            if vid == base_ids.get(f):
                ids.append(vid)
            elif kind is None:
                count[why] = count.get(why, 0) + 1
            elif variants == "none":
                count["not run (--variants none)"] = count.get("not run (--variants none)", 0) + 1
            elif manifests[f]["store"] != "full" and not owner_variants:
                count["not run (--owner-variants)"] = count.get("not run (--owner-variants)", 0) + 1
            else:
                ids.append(vid)
        run[f], skipped[f] = ids, count
    return run, skipped


def tasks_of(families, ids, out, jobs, weight=mr.family_weight):
    """(family, out file, defaults, ids) per child: per family one defaults task and its variant ids in up to jobs
    round-robin shards, the largest family first."""
    tasks = []
    for f in sorted(families, key=lambda f: (-weight(f), f)):
        tasks.append((f, out / f / "defaults.json", True, []))
        vs = ids.get(f, [])
        n = max(1, min(jobs, len(vs)))
        for i in range(n):
            shard = vs[i::n]
            if shard:
                tasks.append((f, out / f / "variants-{}.json".format(i), False, shard))
    return tasks


def references_problem(base, change, root, run=mr.run):
    """Why the stored references cannot judge the change, or None: they must be the base's at the change and in the
    working tree (an impact check runs before any regeneration)."""
    for args, what in (([base, change], "between {} and {}".format(base[:12], change[:12])),
                       ([base], "between {} and the working tree".format(base[:12]))):
        rc, _, err = run(["git", "-C", str(root), "diff", "--quiet"] + args + ["--", "tests/yldot/references"])
        if rc == 1:
            return "tests/yldot/references differs {}: impact is checked against the base's references".format(what)
        if rc != 0:
            raise Stop(2, "git diff failed: {}".format(err.strip()))
    return None


def merge_base(change, root, run=mr.run):
    rc, out, err = run(["git", "-C", str(root), "merge-base", change, "origin/v9-develop"])
    if rc != 0:
        raise Stop(1, "no merge base of {} with origin/v9-develop ({}): pass --from-commit".format(change[:12],
                                                                                                 err.strip()))
    return out.strip()


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def diff(args, run=mr.run, stream=mr.stream):
    root = SUITE.parents[1]
    try:
        decls = load(args.declaration)
    except (OSError, ValueError) as e:
        raise Stop(1, "the declaration: {}".format(e))
    families = rm.referenced()
    fx = facts(families)
    bad = problems(decls, fx)
    if not bad and (len(decls) != 1 or decls[0].guard != "diff"):
        bad.append("diff mode takes one Guard: diff block")
    if bad:
        raise Stop(1, "invalid declaration:\n  " + "\n  ".join(bad))
    d = decls[0]
    change = mr.resolve(args.change, root, run)
    base = mr.resolve(args.from_commit, root, run) if args.from_commit else merge_base(change, root, run)
    if base == change:
        raise Stop(1, "the change {} is its base: nothing to judge".format(change[:12]))
    owner = mr.owner_assets(families, SUITE)
    mr.check_tree(change, root, families, run, {"tests/yldot/" + p for a in owner.values() for p in a})
    problem = references_problem(base, change, root, run)
    if problem:
        raise Stop(1, problem)
    rc = stream([sys.executable, str(Path(__file__).resolve().parent / "fetch_data.py"), "--check"] + families)
    if rc != 0:
        raise Stop(1, "the reference files are not all present: run tests/yldot/tools/fetch_data.py {}".format(
            " ".join(families)))
    out = Path(args.out).resolve()
    if out.exists() and any(out.iterdir()):
        raise Stop(1, "--out {} is not empty".format(out))
    out.mkdir(parents=True, exist_ok=True)
    ids, skipped = selection(families, fx.manifests, d.variant, args.variants, args.owner_variants)
    meta = {"declaration": str(args.declaration), "base": base, "change": change, "jobs": args.jobs,
            "variants": args.variants, "owner_variants": args.owner_variants, "times": {}}
    scratch = ImpactScratch(base, out, root, run, stream)
    t0 = time.time()
    try:
        scratch.setup()
        for name, sha in (("baseline", base), ("change", change)):
            t = time.time()
            if name == "change":
                scratch.checkout(sha)
            meta[name + "_extensions"] = scratch.build(out / name / "build.log")
            meta["times"][name + "_build_s"] = round(time.time() - t, 1)
            t = time.time()
            res = scratch.evaluate(tasks_of(families, ids, out / name, args.jobs), args.jobs)
            meta["times"][name + "_evaluate_s"] = round(time.time() - t, 1)
            meta[name + "_runs"] = sum(len(v) for v in res.values())
            if name == "baseline":
                baseline = res
            else:
                changed = res
            print("{} {}: built and evaluated ({} runs)".format(name, sha[:12], meta[name + "_runs"]), flush=True)
    finally:
        scratch.remove()
    meta["changed_extensions"] = sorted(k for k, v in meta["change_extensions"].items()
                                        if meta["baseline_extensions"].get(k) != v)
    results = {f: judge(d, f, changed[f], baseline.get(f, {}), skipped[f]) for f in families}
    gm = guard_missed(d, results)
    meta["declaration_problems"] = [gm] if gm else []
    meta["times"]["total_s"] = round(time.time() - t0, 1)
    code = exit_code(results, meta["declaration_problems"])
    meta["exit"] = code
    (out / "impact.md").write_text(markdown(d, results, meta))
    digest = sha256_file(out / "impact.md")
    (out / "impact.json").write_text(json.dumps({"meta": meta, "declaration": d.summary(), "families": results,
                                                 "impact_md_sha256": digest}, indent=1) + "\n")
    for f, r in results.items():
        print("{:12s} base run {}: {}; every run: {}".format(f, r["base"], r["base_verdict"], r["verdict"]))
    print("report: {} (sha256 {}) and {}".format(out / "impact.md", digest, out / "impact.json"))
    print("Impact: {} diff diff exit {} sha256 {}".format(args.declaration, code, digest))
    return code


def parse_cmd(path):
    try:
        decls = load(path)
    except (OSError, ValueError) as e:
        raise Stop(1, "the declaration: {}".format(e))
    bad = problems(decls, facts())
    if bad:
        raise Stop(1, "invalid declaration:\n  " + "\n  ".join(bad))
    for d in decls:
        print("{}: Guard {}; Check {}; Configs {}; Families {}{}".format(
            d.source, d.guard, ", ".join(d.check), ", ".join(d.configs), ", ".join(d.families),
            "; Variant {}".format(d.variant) if d.variant else ""))
    print("{} block(s) valid".format(len(decls)))
    return 0


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("parse", help="check a declaration")
    p.add_argument("declaration")
    p = sub.add_parser("diff", help="build the change and its base, judge the change against its declaration")
    p.add_argument("--declaration", required=True)
    p.add_argument("--from-commit", help="the base (default: the merge base of --change with origin/v9-develop)")
    p.add_argument("--change", default="HEAD", help="the commit holding the change (default HEAD)")
    p.add_argument("--variants", choices=("all", "none"), default="all")
    p.add_argument("--owner-variants", action="store_true", help="also the sketch-store owner families' variants")
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--out", required=True, help="an empty or new working directory")
    p = sub.add_parser("_child", help="inside the built venv: evaluate")
    p.add_argument("--family", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--defaults", action="store_true")
    p.add_argument("--ids", help="a JSON list of variant ids")
    args = parser.parse_args(argv[1:])
    try:
        if args.cmd == "_child":
            ids = json.loads(Path(args.ids).read_text()) if args.ids else []
            child(args.family, args.out, args.defaults, ids)
            return 0
        if args.cmd == "parse":
            return parse_cmd(args.declaration)
        if args.jobs < 1:
            raise Stop(2, "--jobs {}: need at least 1".format(args.jobs))
        return diff(args)
    except (Stop, mr.Stop, rm.Stop) as e:
        print(str(e), file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
