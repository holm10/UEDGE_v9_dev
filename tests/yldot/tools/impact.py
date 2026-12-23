"""Check a result-moving change against its declared impact on the yldot references (epic T161; trackers T263 parse,
diff; T264 switch, regen-check; T344 coverage; T359 derived equation-off blocks; T358 Guard: none and coverage in
CI; T399 covered families).

Usage (from a checkout whose tests/yldot is the change's, references/ aside):
    python impact.py parse DECLARATION
    python impact.py diff --declaration FILE [--from-commit BASE] [--change REV] [--variants all|none]
                          [--owner-variants] [--jobs N] --out DIR
    python impact.py switch --declaration FILE [--change REV] [--python VENV/bin/python] [--variants all|none]
                            [--owner-variants] [--jobs N] --out DIR
    python impact.py regen-check --declaration FILE --guard KEY|diff --before REV --after REV|DIR --out DIR
    python impact.py coverage --declaration FILE [--from-commit BASE] [--change REV] [--variants all|none]
                              [--owner-variants] [--families F[,F...]] [--jobs N] --out DIR
    python impact.py coverage-plan --body FILE [--from-commit BASE] [--change REV] --out DIR
    python impact.py coverage-merge --plan DIR --out DIR [SHARD_DIR ...]
    <built python> impact.py _child --family F --out FILE [--defaults] [--ids FILE] [--guards FILE]

parse  reads every fenced ```impact block of DECLARATION (any markdown file: a spec, a plan, an RCA) and checks it
       against the stored references and the input inventory (below). Exit 0 valid, 1 refused (every defect listed;
       also, as in every mode that reads them, a reference file not installed: run fetch_data.py first).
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
switch (new physics, changed physics and numerics behind default-off guards, D2) the switch guards of the file (and its
       Guard: all block). One --serial build of REV (default HEAD) in DIR/src and DIR/venv, or --python, a venv whose
       build record names REV and a clean tree (else exit 1). Runs every referenced family's defaults and judged
       variants (selection, as diff) first with every guard off (the baseline: a default that fails or fires against
       its stored reference is a problem, exit 3; a variant that does is excluded from every set as in diff), then
       once per guard set: each guard alone, in the file's order; the first k together for k = 2 .. n-1, judged
       against their union (union: a family's base its Variant only when every guard naming the family agrees, else
       the defaults with that guard's primaries as coupled); all of them, judged against the Guard: all block. A guard
       is set in the child by the hooks impact:guard_pre / impact:guard_post (harness/state.py: PRE after input.py,
       POST after the restore; each before the variant of its phase), from the JSON list the _child process puts in
       IMPACT_GUARDS before its Runner starts: the variable's value cast to its dtype without loss and read back bit for
       bit; the phase is the inventory variant's of that key, else POST for a dynamic array and PRE otherwise; a guard
       is a scalar (parse refuses an array). A variant that sets a guard key of the set is not run in that set
       (counted `sets a guard key`). Refusals as diff (tree, references at the merge base, files, --out; a Guard: diff
       block). Writes DIR/impact.md (a section per set) and impact.json, prints
       `Impact: <declaration> switch <guard key, or all with several guards> exit <code> sha256 <digest>`.
regen-check (after a default flip and its regeneration) the manifest items that moved from --before (a commit) to
       --after (a commit, or a make_references preview directory DIR or DIR/references: each <family>.json completed
       as assemble does, release null and the before side's externals), as check_reference_change.diff_manifest finds
       them (its default-change findings; the others are listed as notes), judged against the block of --guard (the
       guard's key or the whole guard, or diff; all is refused, exit 2):
         a declared family with blocks may move anything, and its base entry must move (each declared
         configuration's default that the manifest guards, or its Variant's entry), else missed;
         in another family (a covered one, `<family>: none`, included) a moved item is unexpected, except the
         switch's own entries (<key> or <key>=...) that changed only d, applied, reason or class and are INERT or
         EXCLUDED after the flip;
         an Accepted `<family>:<item> (<who, date, why>)` passes, listed apart (in a covered family too).
       Provenance, per family on both sides: equal compiler, flags and base image by digest (the last parentheses of
       runner_image; a local --platform linux preview builds its own image id over the same base); a host preview
       names no base image. A mismatch is exit 1. A family absent from a preview is listed, not checked. Writes
       DIR/regen.md and regen.json, prints `Impact: <declaration> regen <guard key | diff> exit <code> sha256 <digest>`.
coverage (D7) every changed Fortran statement executed, or disposed of by an Untaken line. The changed lines are
       those `git diff -U0 -w BASE REV` adds or modifies in .m, .F90 and .f files (not under tests/), numbered in REV
       (BASE as diff). One --coverage build of REV (serial, -O0 --coverage; gcovr in the venv) in DIR/src and DIR/venv
       runs, under YLDOT_START_METHOD=spawn (forkserver children leave no counts), counted and not judged: for a
       Guard: diff block its Families' defaults, Variant bases and judged variants (as diff selects them; a covered
       family, `<family>: none`, is one of the Families, so its runs count: T399); for switch
       guards the guards-off pass over the union of the guard blocks' Families, each guard alone on its block's
       Families and all of them on the Guard: all block's (cumulative sets not repeated). gcov's records (gcovr JSON,
       read by coverage_compare.load) are of the compiled text: the generated .F of a .m, which keeps the .m's line
       count (checked, else exit 2), a .m line n mapped to .F line n when they agree after setup.py's M2F string rules
       (M2F_PAIRS) and the elseif-then rule, else to the one .F line with that text, else unmapped. Each changed line
       is judged by its whole statement (initial and continuation lines: gcov counts a continued statement on one of
       them, P2; a fixed-form line with a tab in columns 1-6 is a continuation only when blanks precede the tab and a
       digit 1-9 follows it, gfortran's tab form): not executable (blank, comment, preprocessor, declaration, format,
       an F90 module's module/private/public line, an entry statement, a statement function whose name its unit
       types as a scalar, else/endif/enddo/continue/end/contains: no verdict, unless gcov records the line, as for a
       labelled continue, END SUBROUTINE, an automatic array's declaration or (GCC 15) an entry statement: then
       judged by its count; Linux GCC 13.3 and macOS GCC 15.2 record the same lines but entry, T358 P2);
       executed (a record in the span with a count > 0); untaken: count 0, not compiled in this build (no .gcno for
       the file, or no record inside a #if branch of the compiled text), no record (outside one), unmapped. Branches
       on a changed statement are reported, never gating. Runs that do not finish ok are listed (no counts from a
       killed child). No changed Fortran lines: nothing is built, exit 0. A Guard: none block runs as a diff block
       (its Families, one pass). --families: only those families of the declaration (a CI shard; others refused,
       exit 1). Refusals as diff, except that the references are only checked in the working tree against REV's
       (the runs are counted, not judged: a change that regenerates references is covered). Writes DIR/coverage.md
       and coverage.json, copies the changed sources and their compiled text to DIR/sources (DIR/src, the scratch
       tree, is removed), prints `coverage: <declaration> exit <code> sha256 <digest of coverage.md>` (not an Impact:
       line).
coverage-plan (the coverage-check workflow's plan job, T358) reads the Coverage line of the PR description in --body
       (check_reference_change.parse_coverage, outside comments and fences): exactly one declaration source, a
       docs/physics_specs/....md of the checkout or `description` (the description's own ```impact blocks, its HTML
       comments dropped); writes it to DIR/declaration.md, checks it as parse does (exit 1) and writes DIR/plan.json:
       base, change, changed files and the shards (coverage_shards: one per full-store family of the declaration,
       the largest first, and one `owner` shard with the sketch-store families). No changed Fortran line: no shard,
       no Coverage line needed, exit 0.
coverage-merge (its merge job) reads each SHARD_DIR/coverage.json (coverage --families on the shard's families), refuses
       (exit 2) a shard of another base, change or changed files, and a plan family no shard ran; one entry per
       statement (executed when any shard executed it, its largest count), the declaration's Untaken lines applied
       after the merge; writes DIR/coverage.md and coverage.json, prints `coverage: <source> exit <code> sha256
       <digest>`, the Coverage line's form.
_child runs inside the built venv: one family's defaults and/or the variant ids listed in a JSON file, each in a
       fresh child, every comparison against a STORED reference (a live default would carry the change on both sides);
       with --guards FILE, those guards on in every run.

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
                   variable of the inventory, the value that turns the guard on), all (every guard on: required with
                   two or more switch guards, and its Families and blocks cover the union of theirs), or none (T358:
                   a change that moves no result, a refactor; the only block of its file; only Families, Description
                   and Untaken, Families `all` = every family with references; only parse and coverage take it)
    Check          yldot, flag difference, or both (comma-separated): the parts the change may move; a part with
                   no Blocks / Flag blocks key of its own moves only in the runs that Variant blocks names (never
                   on the defaults) and needs a Variant blocks entry (any one, of any family, waives the refusal)
    Configs        the configurations where the check fires (steady, timestep)
    Families       the families where the code runs in some judged run; the others are negative controls. Each has
                   an entry in Blocks or Flag blocks: its blocks, or `<family>: none` (covered, below)
    Blocks         (list; when Check names yldot) <family>: primary <eq[sp]>, ...[; coupled <eq[sp]>, ...], or
                   <family>: none (T399, owner 2026-12-07): a covered family, one that runs the changed code in some
                   judged run but where nothing may move. coverage runs it as any family of Families; diff, switch
                   and regen-check judge it as a negative control (any fired block, any moved manifest item is
                   unexpected; no primary, no miss, no derived block). It has no block in any part (`none` beside
                   blocks in the other key is refused, and so is the family twice in one key), no per-family
                   Variant, Variant blocks, Cells or Intermediate exception, and no Accepted line of the bare or
                   run/part form (no fired block of a negative control is accepted: the code is fixed; a moved
                   manifest item is, by regen-check's <family>:<item> form, as in any negative control); one bare
                   Variant id skips it. A declaration still needs a primary block somewhere (a change that moves
                   no result is Guard: none)
    Flag blocks    (list; when Check names flag difference) the same for the flag difference yldot_J - yldot,
                   `<family>: none` included (the form when Check names only the flag difference);
                   either key may be left out when a Variant blocks entry covers its part
    Cells          (list, optional) <family>: <eq[sp]> (ix,iy), ...: the primary block fails only in these cells,
                   in every checked part where that block fires (not only the part whose key lists it)
    Variant        (list, optional) <family>: <variant id>, or one bare <variant id> for every family with blocks
                   (not a covered one): the base of
                   that family's blocks instead of the defaults; a stored SENSITIVE, EQSET or INERT entry of a full
                   store whose configuration is in Configs
    Variant blocks (list, optional) <family> <variant id>: <eq[sp]>, ...: blocks that variant may move besides the
                   family's primary and coupled ones (in every checked part of that run: the entry names no
                   part, so it is the way a part that moves only in a variant is declared)
    Intermediate   (optional) the first differing intermediate expected on the defaults, or none, with optional
                   per-family exceptions (run_mutations.parse_intermediate's form); absent: reported, not judged
    Accepted       (list, optional) <family> <eq[sp]> (<who, date, why>): an owner acceptance (the block moved to
                   coupled, or a dropped primary; never a primary); <family> [<variant id> | defaults] [yldot | flag
                   difference] <eq[sp]> (<who, date, why>), at least one of run and part (T359): the block may fire
                   in that run and/or part, also outside Check, Configs or the declared blocks, listed apart (never
                   a miss or a Cells violation); its block is one the named variant stores (an EQSET's layout rows,
                   as for Variant blocks), else (defaults, no run, a variant without its own layout) one of the
                   family's default blocks (T107-B5); <family>:<manifest item> (<who, date, why>): a
                   moved manifest item regen-check lets pass (an item as check_reference_change names it:
                   steady/default, a variant id, ...); unobservable (<who, date, ticket>): the guard has no primary
                   block in any family (a coverage gap, checked by the guards-off proof only)
    Untaken        (list, optional; coverage only, any block) <path>:<line>[-<line>] deferred T<N> (<who>, <YYYY-MM-DD>,
                   <why>): a branch some input reaches but no judged run sets, accepted by the owner with a ticket;
                   <path>:<line>[-<line>] unreachable (<reason>; <file>:<line>): code no run of the build can execute,
                   the cited line showing why. Path relative (.m, .F90, .f), lines numbered in the change; it disposes
                   of an untaken statement whose source lines its range meets; one that disposes of none is stale
                   (listed, exit unchanged). Written after the run, like Accepted (D7, narrow reading). parse
                   checks the form only: that the owner accepted a deferral is the ticket record's Owner entry,
                   which the reviewer checks
    Description    free text (not empty): the route of every coupled block (rscalf, an intermediate another residual reads, a
                   boundary row that reads the changed quantity)
Species are Fortran's 1-based ifld/igsp, as in the mutation headers.

Judging (judge), per family and run (the defaults, or a variant id), the fired blocks those of run_mutations.fired:
  - a family not in Families, or covered (`<family>: none`), is a negative control: any fired block is unexpected;
  - in a declared family with blocks, every run: a fired part not in Check, a fired configuration not in Configs, or
    a block outside the part's primary and coupled blocks (and the run's Variant blocks) is unexpected;
  - in the family's base run (the defaults, or its Variant) every primary block of each checked part fires in each
    declared configuration the run evaluates, else missed (also when only some primaries fire: run_mutations.verdict
    says unexpected there); Cells limits the primary block's failing cells; a declared Intermediate that differs is a
    flag (the defaults only: no variant stores diagnostics); a primary that does not fire in another variant is not
    a miss (the variant may switch the term off);
  - derived (T359, listed apart, never a problem): in a declared family's run of an equation-off timestep variant
    (EQ_OFF: bbb.fdtnixy, fdtupxy, fdttexy, fdttixy, fdtngxy, fdttgxy, any value; not the family's base), when Check
    names yldot and Configs timestep, the flag difference in timestep of every block of that equation the yldot part
    allows (primary and coupled): add_timestep scales the unflagged evaluation's physics part only. phi is left out
    (add_timestep touches its rows only with isbcwdt = 1);
  - verdict crash (failed on the change, ok on the baseline) > unexpected > missed > expected; excluded when every
    configuration of the run failed or fired on the baseline. A guard whose base runs were all excluded is missed,
    and so is a declared configuration that no base run of a family with a primary block judged (a declaration
    problem, exit 3).
Owner acceptance: the tool never widens a declaration; an Accepted line, mirrored by an Owner entry in the ticket
record's Decisions, is the only way past an unexpected or missed block, and accepted blocks are listed apart (an
Accepted line naming a run or a part passes an unexpected block only).

Exit codes (as run_mutations.py): 0 every verdict expected (parse: valid); 1 refused (an invalid declaration, a tree
that differs, absent or moved references, a non-empty --out, a --python venv not built from the change, invalid
manifests, a provenance mismatch, an invalid Untaken line); 2 usage, a failed or stale build or a harness error (for
coverage also a missing gcov or gcovr, a .F whose line count differs from its .m, runs that left no counts); 3 the
owner (missed, unexpected, crash, an intermediate flag, a default that moves with every guard off; for coverage an
untaken statement without a disposition).
"""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # tests/, for the yldot package
sys.path.insert(0, str(Path(__file__).resolve().parent))  # tools/, for run_mutations and make_references

import check_reference_change as crc  # noqa: E402
import coverage_compare as cc  # noqa: E402
import make_references as mr  # noqa: E402
import run_mutations as rm  # noqa: E402

from yldot.harness import manifest as mf  # noqa: E402

SUITE = rm.SUITE
CONFIGS = rm.CONFIGS
PARTS = ("yldot", "flag difference")
PART_KEYS = {"yldot": "Blocks", "flag difference": "Flag blocks"}
REQUIRED = ("Guard", "Check", "Configs", "Families", "Description")
REQUIRED_NONE = ("Guard", "Families", "Description")  # Guard: none (T358): a change that predicts no result
NONE_FORBIDDEN = ("Check", "Configs", "Blocks", "Flag blocks", "Cells", "Variant", "Variant blocks", "Intermediate",
                  "Accepted")
OPTIONAL = ("Blocks", "Flag blocks", "Cells", "Variant", "Variant blocks", "Intermediate", "Accepted", "Untaken")
LIST_KEYS = ("Blocks", "Flag blocks", "Cells", "Variant", "Variant blocks", "Accepted", "Untaken")
JUDGED = ("SENSITIVE", "EQSET", "INERT")
KEY_RE = re.compile(r"^[A-Z][a-z]+( [a-z]+)?$")
GUARD_RE = re.compile(r"^([a-z]{3}\.\w+)=(\S+)$")
OPEN_RE = re.compile(r"^```impact\s*$")
CLOSE_RE = re.compile(r"^```\s*$")
# <family> [<run>] [<part>] <eq[sp]> (<why>): the run a variant id or defaults (never the words flag or yldot), the part
# yldot or flag difference; neither given: the bare form (a block moved to coupled, or a dropped primary)
ACCEPTED_RE = re.compile(r"^(\w+)(?: (?!flag\b|yldot\b)(\S+))?(?: (yldot|flag difference))? (\w+\[\d+\]) \((.+)\)$")
ACCEPTED_ITEM_RE = re.compile(r"^(\w+):(\S+) \((.+)\)$")
UNOBSERVABLE_RE = re.compile(r"^unobservable \((.+)\)$")
VARIANT_BLOCKS_RE = re.compile(r"^(\w+) (\S+): (.+)$")
COVERED_RE = re.compile(r"^(\w+): none$")  # a Blocks / Flag blocks entry: a covered family (T399)
FORTRAN_SUFFIXES = crc.FORTRAN_SUFFIXES  # the changed sources coverage judges (one list with the guard, T358)
UNTAKEN_RE = re.compile(r"^([\w./-]+\.(?:m|F90|f)):(\d+)(?:-(\d+))? (deferred|unreachable) (.+)$")
DEFERRED_RE = re.compile(r"^T(\d+) \(([^,()]+), (\d{4}-\d{2}-\d{2}), (.+)\)$")
UNREACHABLE_RE = re.compile(r"^\((.+); ([\w./-]+:\d+(?:-\d+)?)\)$")
HEADER_RE = re.compile(r"^(added rows: )?(yldot|flag difference) (PASS|FAIL)")
FAILING_RE = re.compile(r"^failing per equation: (.*)$")
SKETCH_LINE_RE = re.compile(r"^  (\w+\[\d+\])\S* .*worst \|dP\|/bound (\S+);")
ENTRY_RE = re.compile(r"^  (\w+\[\d+\]) ix=")
SEVERITY = ("expected", "missed", "unexpected", "crash")  # worst last; "excluded" is outside the order
GUARDS_ENV = "IMPACT_GUARDS"  # the child's guards (switch mode), JSON: guard_specs
HOOK_PRE, HOOK_POST = "impact:guard_pre", "impact:guard_post"  # tools/ is on the harness child's sys.path
# the per-cell equation-off timestep variants: add_timestep (bbb/pandf.m:390-495, called for the unflagged evaluation
# only, bbb/pandf.m:738-741) scales the physics part of that equation's residual by (1 - fdt...xy), so a term in both
# evaluations moves its block's flag difference there (T359 probes). phi is left out: add_timestep touches its rows
# only with isbcwdt = 1, and bbb.fdtphixy is INERT in every manifest
EQ_OFF = {"ni": "bbb.fdtnixy", "up": "bbb.fdtupxy", "te": "bbb.fdttexy", "ti": "bbb.fdttixy", "ng": "bbb.fdtngxy",
          "tg": "bbb.fdttgxy"}
EQ_OF_OFF = {v: k for k, v in EQ_OFF.items()}
NONE_ONLY = "a Guard: none block predicts no result: only parse and coverage take it"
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
    covered_in: dict = field(default_factory=dict)  # {part: [family, ...]}: its `<family>: none` entries (T399)
    cells: dict = field(default_factory=dict)  # {family: (block, [(ix, iy), ...])}
    variant: dict = field(default_factory=dict)  # {family: variant id}: the family's base
    variant_blocks: dict = field(default_factory=dict)  # {(family, variant id): [block, ...]}
    intermediate: str = None  # None: not declared
    intermediate_by: dict = field(default_factory=dict)
    accepted: list = field(default_factory=list)  # [(family, block, why)]
    accepted_items: list = field(default_factory=list)  # [(family, manifest item, why)]: regen-check's
    accepted_parts: list = field(default_factory=list)  # [(family, run or None, part or None, block, why)]
    unobservable: str = None
    untaken: list = field(default_factory=list)  # [Untaken]: coverage's dispositions
    description: str = ""

    @property
    def switch(self):
        return self.guard not in ("diff", "all", "none")

    @property
    def guard_key(self):
        return self.guard.partition("=")[0] if self.switch else None

    @property
    def covered(self):
        """The covered families (T399): a `<family>: none` entry in Blocks or Flag blocks, in order. They run the
        changed code but move nothing: coverage runs them, the judging treats them as negative controls."""
        out = []
        for fams in self.covered_in.values():
            out += [f for f in fams if f not in out]
        return out

    def active(self, family):
        """True when family is judged by its blocks: in Families and not covered (a covered family, like one outside
        Families, is a negative control)."""
        return family in self.families and family not in self.covered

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

    def accepted_part(self, family, run, part, block):
        """The why of an Accepted line naming a run and/or a part that lets block pass in family's run and part, or
        None."""
        return next((why for f, r, p, b, why in self.accepted_parts
                     if f == family and b == block and r in (None, run) and p in (None, part)), None)

    def derived(self, family, run):
        """The flag-difference blocks expected without being declared in family's run (T359): when the run is the
        equation-off timestep variant of an equation (EQ_OFF, also with a value), not the family's base, and the
        declaration checks yldot in the timestep configuration, the blocks of that equation the yldot part allows
        (primary and coupled): add_timestep scales the unflagged evaluation's physics part only."""
        eq = EQ_OF_OFF.get(run.partition("=")[0])
        if eq is None or run == self.base(family) or "yldot" not in self.check or "timestep" not in self.configs:
            return set()
        return {b for b in self.allowed("yldot", family) if b.partition("[")[0] == eq}

    def summary(self):
        return {"source": self.source, "guard": self.guard, "check": self.check, "configs": self.configs,
                "families": self.families, "covered": self.covered, "blocks": self.blocks,
                "cells": {f: [b, [list(c) for c in cells]] for f, (b, cells) in self.cells.items()},
                "variant": self.variant,
                "variant_blocks": {"{} {}".format(*k): v for k, v in self.variant_blocks.items()},
                "intermediate": self.intermediate, "intermediate_by": self.intermediate_by,
                "accepted": [list(a) for a in self.accepted],
                "accepted_items": [list(a) for a in self.accepted_items],
                "accepted_parts": [list(a) for a in self.accepted_parts], "unobservable": self.unobservable,
                "untaken": [u.text for u in self.untaken]}


@dataclass(frozen=True)
class Untaken:
    """One `Untaken` entry: lines first..last of path (numbered in the change), deferred (ticket, who, date, why) or
    unreachable (reason, cited line)."""
    text: str
    path: str
    first: int
    last: int
    kind: str
    ticket: str = None
    who: str = None
    date: str = None
    why: str = None
    cited: str = None


def parse_untaken(entry):
    """The Untaken of one entry; ValueError naming what is missing."""
    hit = UNTAKEN_RE.match(entry)
    if not hit:
        raise ValueError("Untaken entry {!r}: need `<path>:<line>[-<line>] deferred T<N> (<who>, <YYYY-MM-DD>, <why>)` "
                         "or `<path>:<line>[-<line>] unreachable (<reason>; <file>:<line>)`, path relative with suffix "
                         ".m, .F90 or .f".format(entry))
    path, a, b, kind, rest = hit.groups()
    first, last = int(a), int(b or a)
    if path.startswith("/") or ".." in Path(path).parts:
        raise ValueError("Untaken entry {!r}: the path must be relative to the repository root".format(entry))
    if not 1 <= first <= last:
        raise ValueError("Untaken entry {!r}: lines {}-{} are not a range".format(entry, first, last))
    if kind == "deferred":
        d = DEFERRED_RE.match(rest)
        if not d:
            raise ValueError("Untaken entry {!r}: a deferred line needs a ticket and the owner's attribution, "
                             "`deferred T<N> (<who>, <YYYY-MM-DD>, <why>)`".format(entry))
        return Untaken(entry, path, first, last, kind, ticket="T" + d.group(1), who=d.group(2).strip(),
                       date=d.group(3), why=d.group(4).strip())
    u = UNREACHABLE_RE.match(rest)
    if not u or not u.group(1).strip():
        raise ValueError("Untaken entry {!r}: an unreachable line needs its reason and the cited line that shows it, "
                         "`unreachable (<reason>; <file>:<line>)`".format(entry))
    return Untaken(entry, path, first, last, kind, why=u.group(1).strip(), cited=u.group(2))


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
    missing = [k for k in (REQUIRED_NONE if keys.get("Guard") == "none" else REQUIRED) if k not in keys]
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
    d.check = rm.split_list(keys.get("Check", ""))
    d.configs = rm.split_list(keys.get("Configs", ""))
    d.families = rm.split_list(keys["Families"])
    for part, key in PART_KEYS.items():
        if key in keys:
            covered = [hit.group(1) for hit in map(COVERED_RE.match, keys[key]) if hit]
            d.blocks[part] = rm.parse_blocks([e for e in keys[key] if not COVERED_RE.match(e)])
            for f in covered:
                if covered.count(f) > 1 or f in d.blocks[part]:
                    raise ValueError("{}: family {} twice".format(key, f))
            d.covered_in[part] = covered
    d.cells = rm.parse_cells(keys.get("Cells", []))  # one bare Variant id: the base of every family with blocks
    d.variant = parse_variant(keys.get("Variant", []), [f for f in d.families if f not in d.covered])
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
        item = ACCEPTED_ITEM_RE.match(entry)
        if un:
            if d.unobservable is not None:
                raise ValueError("Accepted: unobservable twice")
            d.unobservable = un.group(1)
        elif hit and (hit.group(2) or hit.group(3)):
            d.accepted_parts.append((hit.group(1), hit.group(2), hit.group(3), hit.group(4), hit.group(5)))
        elif hit:
            d.accepted.append((hit.group(1), hit.group(4), hit.group(5)))
        elif item:
            d.accepted_items.append((item.group(1), item.group(2), item.group(3)))
        else:
            raise ValueError("Accepted entry {!r}: need `<family> <eq[sp]> (<who, date, why>)`, `<family> [<variant "
                             "id | defaults>] [yldot | flag difference] <eq[sp]> (<who, date, why>)`, "
                             "`<family>:<manifest item> (<who, date, why>)` or `unobservable (<who, date, ticket>)`"
                             .format(entry))
    d.untaken = [parse_untaken(e) for e in keys.get("Untaken", [])]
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

    from yldot.harness.store import StoreError

    families = rm.referenced() if families is None else families
    try:  # a reference file not installed (a fresh worktree): a refusal naming the fetch, not a traceback (T267)
        stores = rm.store_facts(families)
    except StoreError as e:
        raise Stop(1, "the reference files are not all present: run tests/yldot/tools/fetch_data.py from the "
                      "worktree root first ({})".format(e))
    return Facts(stores, {f: mf.load(f) for f in families}, {v.id: v for v in variants.plan()}, inputs.parse())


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
    return out, stored_labels(e)


def stored_labels(e):
    """The blocks a stored variant entry stores (an EQSET's layout rows), or None: the family's default blocks."""
    return sorted(e["layout"]["rows"]) if e and e.get("class") == "EQSET" and e.get("layout") else None


def none_problems(d, fx):
    """Every defect of a Guard: none block (T358): Families (every family with references, or all) and Description;
    no key that predicts a result; Untaken lines allowed."""
    out = ["Guard none predicts no result: {} is not allowed (use Guard diff or a switch to declare one)".format(k)
           for k in NONE_FORBIDDEN if k in d.keys]
    if not d.families or len(set(d.families)) != len(d.families):
        out.append("Families {} empty or repeated".format(d.families))
    out += ["Families: {} is not a family with references".format(f) for f in d.families if f not in fx.stores]
    return out


def block_problems(d, fx):
    """Every defect of one block taken alone."""
    if d.guard == "none":
        return none_problems(d, fx)
    out = []
    if d.guard not in ("diff", "all"):
        hit = GUARD_RE.match(d.guard)
        if not hit:
            out.append("Guard {!r}: need diff, all, none or <pkg>.<name>=<number>".format(d.guard))
        else:
            var = fx.inventory.get(hit.group(1))
            if var is None:
                out.append("Guard {}: no such variable in any .v file".format(hit.group(1)))
            elif not var.tagged:
                out.append("Guard {}: not tagged +input or +maybeinput".format(hit.group(1)))
            elif var.dims:
                out.append("Guard {}: an array ({}); a guard is a scalar switch".format(hit.group(1), var.dims))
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
    with_blocks = set(named)
    for part, fams in d.covered_in.items():  # `<family>: none` (T399): covered, a negative control
        key = PART_KEYS[part]
        for f in fams:
            named.add(f)
            if f not in d.families:
                out.append("{}: {} is not in Families".format(key, f))
            if f in with_blocks:
                out.append("{}: {} is covered (`{}: none`) but has blocks in {}: a covered family has no block in any "
                           "part".format(key, f, f, " and ".join(PART_KEYS[p] for p in d.blocks if f in d.blocks[p])))
    for f in d.families:
        if f not in named:
            out.append("Families: {} has no entry in {}".format(f, " or ".join(PART_KEYS[p] for p in d.check)))
    if not any(d.primary(p, f) for p in d.blocks for f in d.families) and d.unobservable is None:
        out.append("no primary block in any family: the change is unobservable in yldot; only an owner's "
                   "`Accepted: unobservable (<who, date, ticket>)` lets it pass (a change that moves no result is "
                   "`Guard: none`)")
    negative = "is covered (`<family>: none`), a negative control"
    for f in d.covered:
        if f in d.variant:
            out.append("Variant: {} {}: it has no base".format(f, negative))
        for vf, vid in d.variant_blocks:
            if vf == f:
                out.append("Variant blocks {} {}: {} {}: no block may move there".format(vf, vid, f, negative))
        if f in d.intermediate_by:
            out.append("Intermediate: exception for {}, which {}".format(f, negative))
        for af, block, _ in d.accepted:
            if af == f:
                out.append("Accepted {} {}: {} {}: no Accepted line passes its blocks (fix the code)".format(
                    af, block, f, negative))
        for af, run, part, block, _ in d.accepted_parts:
            if af == f:
                out.append("Accepted {} {}{}{}: {} {}: no Accepted line passes its blocks (fix the code)".format(
                    af, run + " " if run else "", part + " " if part else "", block, f, negative))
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
    for f, run, part, block, _ in d.accepted_parts:
        where = "Accepted {} {}{}".format(f, run + " " if run else "", part + " " if part else "")
        if f not in d.families:
            out.append("{}: {} is not in Families".format(where, f))
        m = fx.manifests.get(f)
        e = (m.get("variables") or {}).get(run) if m is not None and run not in (None, "defaults") else None
        if run not in (None, "defaults") and m is not None and e is None:
            out.append("{}: {} stores no variant {}".format(where, f, run))
        valid = stored_labels(e)  # a stored variant's own blocks, as a Variant blocks entry's; else the defaults'
        out += label_problems(where.rstrip(), [block],
                              valid if valid is not None else fx.stores.get(f, {}).get("blocks"))
    return out


def problems(decls, fx, root=None):
    """Every defect of a declaration file's blocks, each prefixed with its block's source. root: the tree the Untaken
    paths are checked in (default this checkout)."""
    out = []
    root = Path(root) if root is not None else SUITE.parents[1]
    for d in decls:  # Guard: none's Families: all is every family with references (owner, T358 (c))
        if d.guard == "none" and d.families == ["all"]:
            d.families = sorted(fx.stores)
    for d in decls:
        out += ["{}: {}".format(d.source, p) for p in block_problems(d, fx)]
        out += ["{}: Untaken names {}: no such file in the tree".format(d.source, u.path) for u in d.untaken
                if not (root / u.path).is_file()]
    guards = [d for d in decls if d.switch]
    alls = [d for d in decls if d.guard == "all"]
    diffs = [d for d in decls if d.guard in ("diff", "none")]
    if diffs and len(decls) > 1:
        out.append("a Guard: {} block must be the only block of its file ({} blocks)".format(diffs[0].guard,
                                                                                          len(decls)))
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
    active = d.active(family)  # a covered family (`<family>: none`, T399) is a negative control, as one not in Families
    base = active and name == d.base(family)
    out = {"verdict": "expected", "problems": [], "flags": [], "excluded": [], "accepted": [], "derived": [],
           "fired": {}, "max_ratio": 0.0, "base": base}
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
    derived = d.derived(family, name) if active else set()
    for (config, part), cells in sorted(got.items()):
        p = ok[config]["parts"][part]
        ratios = p.get("block_ratio", {})
        out["max_ratio"] = max(out["max_ratio"], p.get("max_ratio", 0.0))
        out["fired"]["{} {}".format(config, part)] = sorted(cells)

        def unexpected(block, why, acceptable=True):
            owner = d.accepted_part(family, name, part, block) if active and acceptable else None
            if owner is not None:  # an Accepted line naming the run or part: listed apart, never a problem
                out["accepted"].append("{} {}: {}".format(config, part, block))
                return
            out["problems"].append({"kind": "unexpected", "config": config, "part": part, "block": block,
                                    "ratio": ratios.get(block), "cells": cells.get(block, []),
                                    "intermediate": ok[config].get("intermediate"), "text": why})

        if derived and config == "timestep" and part == "flag difference":
            out["derived"] += ["{} {}: {}".format(config, part, b) for b in sorted(set(cells) & derived)]
            cells = {b: c for b, c in cells.items() if b not in derived}
        if not active:
            where = ("in a covered family (`{}: none`, a negative control)".format(family) if family in d.families
                     else "where the change is inactive (not in Families)")
            for block in sorted(cells):
                unexpected(block, "{} {}: {} fired {}".format(config, part, block, where))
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
                unexpected(block, "{} {}: {} failed in cells {} outside {}".format(config, part, block, outside, want),
                           acceptable=False)  # a Cells violation is never accepted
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
    base = d.base(family) if d.active(family) else "defaults"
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


def without_config(p):
    """A problem's text without its leading configuration (judge_run starts each text with it: "{config} {part}:
    ...", "{config}: {status}: ..."), so the same block, part and reason read the same in every configuration."""
    text, config = p["text"], p.get("config", "")
    if config and text.startswith(config) and text[len(config):len(config) + 1] in (" ", ":"):
        return text[len(config):].lstrip(": ")
    return text


def plural(n, word):
    return "{} {}{}".format(n, word, "" if n == 1 else "s")


def grouped_problems(family, runs):
    """The Problems lines of one family's runs ({"defaults" | variant id: judge_run}, in judge's order), one per (kind,
    problem text without its configuration): the run count, the configurations, the largest |diff|/tol and the run
    that has it, the defaults' first intermediate, the cells of that run and up to three example variant ids (T377;
    owner, 2026-12-04: every run's problems are in impact.json only)."""
    groups = {}
    for name, run in runs.items():
        for p in run["problems"]:
            g = groups.setdefault((p["kind"], without_config(p)), {"runs": [], "configs": set(), "worst": (p, name),
                                                                    "inter": {}})
            if name not in g["runs"]:
                g["runs"].append(name)
            if p.get("config"):
                g["configs"].add(p["config"])
            worst = g["worst"][0].get("ratio")
            if p.get("ratio") is not None and (worst is None or p["ratio"] > worst):
                g["worst"] = (p, name)
            if name == "defaults" and p["kind"] == "unexpected" and p.get("block") and p.get("intermediate"):
                g["inter"][p.get("config", "")] = p["intermediate"]
    lines = []
    for (kind, text), g in groups.items():
        variants = [n for n in g["runs"] if n != "defaults"]
        who = " and ".join((["defaults"] if "defaults" in g["runs"] else []) +
                           ([plural(len(variants), "variant")] if variants else []))
        out = "- {} {}: {}: {} ({})".format(family, kind, text, plural(len(g["runs"]), "run"), who)
        if g["configs"]:
            out += ", {} {}".format("config" if len(g["configs"]) == 1 else "configs", ", ".join(sorted(g["configs"])))
        p, name = g["worst"]
        if kind == "unexpected" and p.get("block"):
            out += "; largest |diff|/tol {} in {} ({})".format(fmt_ratio(p.get("ratio")), name, p.get("config", ""))
            values = sorted(set(g["inter"].values()))
            if len(values) == 1:
                out += "; first intermediate {} (defaults)".format(values[0])
            elif values:
                out += "; first intermediate (defaults) {}".format(", ".join(
                    "{} {}".format(c, x) for c, x in sorted(g["inter"].items())))
            if p.get("cells"):
                out += "; cells {}".format(p["cells"][:12])
        if variants:
            out += "; e.g. {}{}".format(", ".join(variants[:3]), " and {} more".format(len(variants) - 3)
                                        if len(variants) > 3 else "")
        lines.append(out)
    return lines


def markdown(d, results, meta):
    """The owner's table (one per change), the variant summary per family and every problem, grouped per family, kind
    and problem across runs and configurations (grouped_problems); every run's problems are in impact.json."""
    fams = list(results)
    lines = ["# Impact: {} ({})".format(d.guard, d.source), "",
             "Change {} against base {}; declared families {}{}; check {}; configs {}.".format(
                 meta.get("change", "?")[:12], meta.get("base", "?")[:12], ", ".join(d.families),
                 " (covered, judged as negative controls: {})".format(", ".join(d.covered)) if d.covered else "",
                 ", ".join(d.check), ", ".join(d.configs)), "",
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
        probs += grouped_problems(f, results[f]["runs"])
        for name, run in results[f]["runs"].items():
            what = "defaults" if name == "defaults" else "variant {}".format(name)
            for flag in run["flags"]:
                probs.append("- {} {}: flag: {}".format(f, what, flag))
            if run["base"] and run["excluded"]:
                probs.append("- {} {} (base): excluded: {}".format(f, what, "; ".join(run["excluded"])))
    for p in meta.get("declaration_problems", []):
        probs.append("- declaration: missed: {}".format(p))
    excluded = ["- {} {}: {}".format(f, n, "; ".join(x["excluded"])) for f in fams
                for n, x in results[f]["runs"].items() if x["excluded"] and not x["base"]]
    lines += ["", "## Problems", ""] + (["One line per family, kind and problem across runs and configurations; every "
                                         "run's problems are in impact.json.", ""] + probs if probs else ["none"])
    if excluded:
        lines += ["", "## Excluded by the baseline (not attributed to the change)", ""] + excluded
    derived = ["- {} {}: {}".format(f, n, "; ".join(x["derived"])) for f in fams
               for n, x in results[f]["runs"].items() if x.get("derived")]
    if derived:
        lines += ["", "## Derived (equation-off timestep variants)", "",
                  "Expected without a declaration (T359): add_timestep scales the unflagged evaluation's physics part "
                  "of the equation by (1 - fdt...xy) (bbb/pandf.m:738-741), so a declared yldot block of that equation "
                  "(phi excepted) moves its flag difference in the equation's off variant.", ""] + derived
    acc = ["- {} {}: {}".format(f, b, why) for f, b, why in d.accepted]
    acc += ["- {} {}{}{}: {}".format(f, r + " " if r else "", p + " " if p else "", b, why)
            for f, r, p, b, why in d.accepted_parts]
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


def defaults_result(runner, s, family, regions, tol, hooks=None):
    """{config: ...} of the defaults, as run_mutations.child decides them (Store.check with diagnostics)."""
    import numpy as np

    from yldot.harness import compare
    from yldot.harness.compare import DIAG_SCALED_RTOL, first_difference

    res = {}
    for config in CONFIGS:
        r = runner.evaluate(family, config=config, diagnostics=True, **(hooks or {}))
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


def variant_result(runner, s, family, plan, vid, regions, tol, hooks=None):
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
    r = runner.evaluate(family, variant=plan[vid], replay=e["applied"], **(hooks or {}))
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


def guard_specs(guards, fx):
    """[{"key", "value", "phase"}] of switch guards (Impacts): the phase of the inventory variant with that key (the
    first), else POST for a dynamic array and PRE otherwise (variants.py's rule)."""
    out = []
    for d in guards:
        key, _, value = d.guard.partition("=")
        v = next((v for v in fx.plan.values() if v.key == key), None)
        var = fx.inventory.get(key)
        phase = v.phase if v is not None else ("POST" if var is not None and var.dynamic else "PRE")
        out.append({"key": key, "value": float(value), "phase": phase})
    return out


def apply_guards(phase, packages=None):
    """Set the guards of GUARDS_ENV (guard_specs' list as JSON) whose phase is phase: each a scalar, its value cast to
    the live dtype without loss, and read back bit for bit (RuntimeError otherwise). packages: {pkg: module}, default
    the uedge package's. Runs in the child, before the variant of the same phase (harness/state.py)."""
    import numpy as np

    for g in json.loads(os.environ.get(GUARDS_ENV, "[]")):
        if g["phase"] != phase:
            continue
        pkg, _, name = g["key"].partition(".")
        if packages is None:
            import uedge
            module = getattr(uedge, pkg)
        else:
            module = packages[pkg]
        live = np.asarray(getattr(module, name))
        if live.ndim != 0:
            raise RuntimeError("guard {}: shape {}; a guard is a scalar switch".format(g["key"], live.shape))
        value = np.asarray(g["value"]).astype(live.dtype)
        if float(value) != float(g["value"]):
            raise RuntimeError("guard {}={}: not exact as {}".format(g["key"], g["value"], live.dtype))
        setattr(module, name, value.item())
        back = np.asarray(getattr(module, name)).astype(live.dtype)
        if back.tobytes() != value.tobytes():
            raise RuntimeError("guard {}: set {} but reads back {}".format(g["key"], value, back))


def guard_pre(bbb, com):
    apply_guards("PRE")


def guard_post(bbb, com):
    apply_guards("POST")


def child(family, out, defaults=False, ids=(), guards=None):
    """Evaluate one family's defaults (if asked) and the variant ids, with the guards (guard_specs' list) on if given;
    write {name: {config: ...}} as JSON to out."""
    from yldot.harness import Runner, compare, open_store, variants

    with open(SUITE / "tolerances.toml", "rb") as f:
        tol = tomllib.load(f)
    hooks = {}
    if guards:  # before the forkserver starts: it keeps the environment of its first start (uedge-gotchas.md)
        os.environ[GUARDS_ENV] = json.dumps(guards)
        hooks = {"pre": HOOK_PRE, "post": HOOK_POST}
    runner, res = Runner(), {}
    regions = compare.load_regions(family)
    plan = {v.id: v for v in variants.plan()} if ids else {}
    with open_store(family) as s:
        if defaults:
            res["defaults"] = defaults_result(runner, s, family, regions, tol, hooks)
        for vid in ids:
            res[vid] = variant_result(runner, s, family, plan, vid, regions, tol, hooks)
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


class Children:
    """Runs this file's _child with self.python, in self.out with self.env."""

    def popen(self, argv):
        log = open(Path(argv[argv.index("--out") + 1]).with_suffix(".log"), "w")
        return subprocess.Popen(argv, cwd=str(self.out), env=self.env, stdout=log, stderr=subprocess.STDOUT)

    def evaluate(self, tasks, jobs, guards=None, run_parallel=mr.run_parallel):
        """Run the (family, out, defaults, ids) tasks with the built python, jobs at a time, each with the guards
        (guard_specs' list; None or [] for none) on; {family: {name: ...}}."""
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
            if guards:
                gfile = out.with_suffix(".guards.json")
                gfile.write_text(json.dumps(guards) + "\n")
                cmd += ["--guards", str(gfile)]
            argv.append(("{} {}".format(family, out.stem), cmd))
        run_parallel(argv, jobs, popen=self.popen)
        res = {}
        for family, out, _, _ in tasks:
            res.setdefault(family, {}).update(json.loads(out.read_text()))
        return res


class Installed(Children):
    """A venv built elsewhere (switch --python): its python (not resolved: a venv's python is a link), the run's
    directory, OMP_NUM_THREADS=1."""

    def __init__(self, python, out):
        self.python, self.out = Path(python).absolute(), out
        self.venv = self.python.parents[1]
        self.env = dict(os.environ, PATH="{}{}{}".format(self.python.parent, os.pathsep, os.environ.get("PATH", "")),
                        OMP_NUM_THREADS="1")


class ImpactScratch(Children, rm.Scratch):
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



def selection(families, manifests, base_ids, variants="all", owner_variants=False):
    """({family: [variant ids to run]}, {family: {reason: count}}) of the judged variants: a full store's when
    variants is "all", a sketch store's only with owner_variants; every family's declared base (base_ids {family:
    id}) always; the rest counted by class or reason."""
    run, skipped = {}, {}
    for f in families:
        variables = manifests[f].get("variables") or {}
        ids, count = [], {}
        wanted = base_ids.get(f)
        wanted = {wanted} if isinstance(wanted, str) else set(wanted or ())
        for vid in variables:
            kind, why = reference_of(variables, vid)
            if vid in wanted:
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


def references_problem(base, change, root, run=mr.run, why="impact is checked against the base's references"):
    """Why the stored references cannot judge the change, or None: they must be the base's at the change and in the
    working tree (an impact check runs before any regeneration). With base == change: only the working tree against
    the change (coverage, whose runs are counted, not judged)."""
    pairs = [([base], "between {} and the working tree".format(base[:12]))]
    if base != change:
        pairs.insert(0, ([base, change], "between {} and {}".format(base[:12], change[:12])))
    for args, what in pairs:
        rc, _, err = run(["git", "-C", str(root), "diff", "--quiet"] + args + ["--", "tests/yldot/references"])
        if rc == 1:
            return "tests/yldot/references differs {}: {}".format(what, why)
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
    if not bad and decls[0].guard == "none":
        bad.append(NONE_ONLY)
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


def fresh_out(path):
    out = Path(path).resolve()
    if out.exists() and any(out.iterdir()):
        raise Stop(1, "--out {} is not empty".format(out))
    out.mkdir(parents=True, exist_ok=True)
    return out


# ---------------------------------------------------------------- switch mode


def union(ds, name):
    """The Impact judged with the guards ds on together (a cumulative set below Guard: all): Check, Configs, Families,
    Variant blocks and Accepted their unions; per part and family the primaries' union and the coupled blocks' union
    less the primaries; a family's base its Variant when every guard that lists the family names the same one, else
    the defaults, and then the primaries of a guard whose base differs count as coupled (not required to fire); a
    family covered (`<family>: none`) by every guard that lists it stays covered, and a guard that covers it adds no
    block and no base (T399); no Cells, no Intermediate."""
    u = Impact(" + ".join(d.source for d in ds), {}, guard=name,
               description="the union of {}".format(", ".join(d.guard for d in ds)))
    for d in ds:
        u.check += [c for c in d.check if c not in u.check]
        u.configs += [c for c in d.configs if c not in u.configs]
        u.families += [f for f in d.families if f not in u.families]
        for k, v in d.variant_blocks.items():
            u.variant_blocks[k] = sorted(set(u.variant_blocks.get(k, [])) | set(v))
        u.accepted += [a for a in d.accepted if a not in u.accepted]
        u.accepted_parts += [a for a in d.accepted_parts if a not in u.accepted_parts]
    covered = [f for f in u.families if not any(d.active(f) for d in ds)]
    if covered:
        u.covered_in["yldot" if "yldot" in u.check else "flag difference"] = covered
    for f in u.families:
        bases = {d.base(f) for d in ds if d.active(f)}
        base = bases.pop() if len(bases) == 1 else "defaults"
        if base != "defaults":
            u.variant[f] = base
        for d in ds:
            if not d.active(f):
                continue
            same_base = d.base(f) == base
            for part, fams in d.blocks.items():
                b = fams.get(f)
                if b is None:
                    continue
                ub = u.blocks.setdefault(part, {}).setdefault(f, {"primary": [], "coupled": []})
                ub["primary"] += [x for x in (b["primary"] if same_base else []) if x not in ub["primary"]]
                ub["coupled"] += [x for x in b["coupled"] + ([] if same_base else b["primary"])
                                  if x not in ub["coupled"]]
    for fams in u.blocks.values():
        for b in fams.values():
            b["coupled"] = [x for x in b["coupled"] if x not in b["primary"]]
    if all(d.unobservable for d in ds):
        u.unobservable = "; ".join(d.unobservable for d in ds)
    return u


def guard_sets(decls):
    """[(name, guards on, the Impact judged)]: each switch guard alone, in the file's order; the first k together
    for k = 2 .. n-1, judged against their union; all of them, judged against the Guard: all block."""
    gs = [d for d in decls if d.switch]
    out = [(d.guard, [d], d) for d in gs]
    for k in range(2, len(gs)):
        name = " + ".join(d.guard for d in gs[:k])
        out.append((name, gs[:k], union(gs[:k], name)))
    if len(gs) > 1:
        out.append(("all", gs, next(d for d in decls if d.guard == "all")))
    return out


def switch_runs(decls, ids, skipped, plan, out, jobs, weight=None):
    """The passes of a switch run, in order: [{"name", "dir", "guards" (Impacts on), "judged" (Impact, None for the
    guards-off pass), "ids", "skipped", "tasks"}]. The guards-off pass runs the defaults and every selected id; a
    guard set's pass leaves out the variants that set one of its guard keys (counted per family as `sets a guard
    key`). Built apart from the judging so that a coverage build can run the same list (T344)."""
    families = list(ids)
    weight = weight or mr.family_weight
    passes = [{"name": "guards off", "dir": "off", "guards": [], "judged": None, "ids": ids, "skipped": skipped,
               "tasks": tasks_of(families, ids, out / "off", jobs, weight)}]
    for i, (name, guards, judged) in enumerate(guard_sets(decls)):
        keys = {d.guard_key for d in guards}
        set_ids, set_skipped = {}, {}
        for f in families:
            set_ids[f] = [v for v in ids[f] if v not in plan or not set(plan[v].keys) & keys]
            set_skipped[f] = dict(skipped.get(f, {}))
            n = len(ids[f]) - len(set_ids[f])
            if n:
                set_skipped[f]["sets a guard key"] = n
        d = "set-{}".format(i + 1)
        passes.append({"name": name, "dir": d, "guards": guards, "judged": judged, "ids": set_ids,
                       "skipped": set_skipped, "tasks": tasks_of(families, set_ids, out / d, jobs, weight)})
    return passes


def guards_off_problems(results):
    """(problems, notes) of the guards-off pass, each run against the stored references: a default that fails or
    fires in any family is a problem (every guard at its default must leave the references as they are); a variant
    that fails or fires is a note (excluded from every set's judging as its baseline, as in diff)."""
    probs, notes = [], []
    for f in sorted(results):
        for name, run in sorted(results[f].items()):
            for config, r in sorted(run.items()):
                if r.get("status") != "ok":
                    why = "{} {} {}: {}: {}".format(f, name, config, r.get("status"), r.get("message", ""))
                else:
                    got = rm.fired({config: r})
                    if not got:
                        continue
                    why = "{} {} {}: fired {}".format(f, name, config, sorted(
                        "{} {}".format(p, sorted(cells)) for (_, p), cells in got.items()))
                (probs if name == "defaults" else notes).append(why)
    return probs, notes


def demoted(text, title):
    """A markdown report as one section of a longer one: its title replaced, every other heading one level down."""
    out = []
    for line in text.splitlines():
        if line.startswith("# "):
            out.append("## " + title)
        elif line.startswith("#"):
            out.append("#" + line)
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def switch_markdown(sets, off_problems, off_notes, meta):
    lines = ["# Impact: switch ({})".format(meta["declaration"]), "",
             "Change {}, one build; guards-off pass: {} runs; guard sets: {}.".format(
                 meta["change"][:12], meta.get("runs", {}).get("guards off", 0), ", ".join(sets)), "",
             "## Guards off", ""]
    lines += ["- problem: {}".format(p) for p in off_problems] or [
        "every default passes against its stored reference"]
    if off_notes:
        lines += ["", "Variants that failed or fired with every guard off ({}; excluded from every set as their "
                      "baseline):".format(len(off_notes)), ""] + ["- {}".format(n) for n in off_notes]
    text = "\n".join(lines) + "\n"
    for name, s in sets.items():
        d = s["judged"]
        text += "\n" + demoted(markdown(d, s["families"], dict(meta, base="guards off",
                                                               declaration_problems=s["declaration_problems"])),
                               "Guard set {}: judged against {} ({})".format(name, d.guard, d.source))
    return text


def switch(args, run=mr.run, stream=mr.stream):
    root = SUITE.parents[1]
    try:
        decls = load(args.declaration)
    except (OSError, ValueError) as e:
        raise Stop(1, "the declaration: {}".format(e))
    families = rm.referenced()
    fx = facts(families)
    bad = problems(decls, fx)
    if not bad and any(d.guard == "diff" for d in decls):
        bad.append("a Guard: diff block: use diff mode")
    if not bad and any(d.guard == "none" for d in decls):
        bad.append(NONE_ONLY)
    if bad:
        raise Stop(1, "invalid declaration:\n  " + "\n  ".join(bad))
    change = mr.resolve(args.change, root, run)
    owner = mr.owner_assets(families, SUITE)
    mr.check_tree(change, root, families, run, {"tests/yldot/" + p for a in owner.values() for p in a})
    problem = references_problem(merge_base(change, root, run), change, root, run)
    if problem:
        raise Stop(1, problem)
    rc = stream([sys.executable, str(Path(__file__).resolve().parent / "fetch_data.py"), "--check"] + families)
    if rc != 0:
        raise Stop(1, "the reference files are not all present: run tests/yldot/tools/fetch_data.py {}".format(
            " ".join(families)))
    out = fresh_out(args.out)
    guards = [d for d in decls if d.switch]
    bases = {}
    for d in guards:
        for f, vid in d.variant.items():
            bases.setdefault(f, set()).add(vid)
    ids, skipped = selection(families, fx.manifests, bases, args.variants, args.owner_variants)
    meta = {"declaration": str(args.declaration), "change": change, "jobs": args.jobs, "variants": args.variants,
            "owner_variants": args.owner_variants, "python": args.python, "times": {}, "runs": {}}
    t0 = time.time()
    if args.python:
        runner, scratch = Installed(args.python, out), None
        problem = stale_problem([], extension_shas(runner.venv), build_record(runner.venv), change)
        if problem:
            raise Stop(1, "--python {}: {}".format(args.python, problem))
    else:
        runner = scratch = ImpactScratch(change, out, root, run, stream)
    try:
        if scratch:
            scratch.setup()
            scratch.build(out / "build.log")
            meta["times"]["build_s"] = round(time.time() - t0, 1)
        meta["extensions"] = extension_shas(runner.venv)
        passes = switch_runs(decls, ids, skipped, fx.plan, out, args.jobs)
        for p in passes:
            t = time.time()
            p["results"] = runner.evaluate(p["tasks"], args.jobs, guard_specs(p["guards"], fx))
            meta["times"][p["dir"] + "_evaluate_s"] = round(time.time() - t, 1)
            meta["runs"][p["name"]] = sum(len(v) for v in p["results"].values())
            print("{}: evaluated ({} runs)".format(p["name"], meta["runs"][p["name"]]), flush=True)
    finally:
        if scratch:
            scratch.remove()
    meta["times"]["total_s"] = round(time.time() - t0, 1)
    code, digest = switch_report(passes, families, meta, out)
    target = guards[0].guard_key if len(guards) == 1 else "all"
    print("Impact: {} switch {} exit {} sha256 {}".format(args.declaration, target, code, digest))
    return code


def switch_report(passes, families, meta, out):
    """Judge every guard set's runs against its Impact with the guards-off pass as the baseline; write impact.md and
    impact.json; (exit code, impact.md's SHA-256)."""
    off = passes[0]["results"]
    off_problems, off_notes = guards_off_problems(off)
    sets, every = {}, {}
    for p in passes[1:]:
        j = p["judged"]
        results = {f: judge(j, f, p["results"].get(f, {}), off.get(f, {}), p["skipped"][f]) for f in families}
        gm = guard_missed(j, results)
        sets[p["name"]] = {"judged": j, "guards": [d.guard for d in p["guards"]], "families": results,
                           "declaration_problems": [gm] if gm else []}
        every.update({(p["name"], f): r for f, r in results.items()})
    declaration_problems = ["guards off: {}".format(x) for x in off_problems] + [
        "{}: {}".format(n, x) for n, s in sets.items() for x in s["declaration_problems"]]
    meta["declaration_problems"] = declaration_problems
    code = exit_code(every, declaration_problems)
    meta["exit"] = code
    (out / "impact.md").write_text(switch_markdown(sets, off_problems, off_notes, meta))
    digest = sha256_file(out / "impact.md")
    (out / "impact.json").write_text(json.dumps({
        "meta": meta, "guards_off": {"problems": off_problems, "notes": off_notes, "families": off},
        "sets": {n: {"declaration": s["judged"].summary(), "guards": s["guards"], "families": s["families"],
                     "declaration_problems": s["declaration_problems"]} for n, s in sets.items()},
        "impact_md_sha256": digest}, indent=1) + "\n")
    for n, s in sets.items():
        for f, r in s["families"].items():
            print("{:24s} {:12s} base run {}: {}; every run: {}".format(n[:24], f, r["base"], r["base_verdict"],
                                                                        r["verdict"]))
    print("report: {} (sha256 {}) and {}".format(out / "impact.md", digest, out / "impact.json"))
    return code, digest


# ---------------------------------------------------------------- regen-check


def base_image_of(runner_image):
    """The base image by digest that a manifest's runner_image names in its last parentheses, or None (a host
    preview names none)."""
    hit = re.search(r"\(([^()]*@sha256:[0-9a-f]{64})\)\s*$", runner_image or "")
    return hit.group(1) if hit else None


def provenance_problems(family, m0, m1):
    """Why the after manifest was not generated as the before one was: the same compiler and flags and the same base
    image by digest (the image's own id may differ: a local --platform linux preview builds its own)."""
    p0, p1 = m0.get("provenance") or {}, m1.get("provenance") or {}  # absent: every field mismatches
    out = ["{}: {} {!r} before, {!r} after".format(family, k, p0.get(k), p1.get(k)) for k in ("compiler", "flags")
           if p0.get(k) != p1.get(k)]
    b0, b1 = base_image_of(p0.get("runner_image")), base_image_of(p1.get("runner_image"))
    if b0 is None or b0 != b1:
        out.append("{}: base image {} before, {} after (runner_image {!r})".format(family, b0, b1,
                                                                                    p1.get("runner_image")))
    return out


def preview_manifests(path, before):
    """{family: (manifest or None, problem or None)} of a make_references preview directory (DIR or DIR/references):
    each <family>.json completed as make_references.assemble does (release null, the before manifest's externals)
    and validated."""
    d = Path(path)
    if (d / "references").is_dir():
        d = d / "references"
    out = {}
    for js in sorted(d.glob("*.json")):
        hit = re.match(r"^(\w+)\.json$", js.name)
        if not hit:
            continue  # <family>.findings.json, .cost.json, .locality.json, ...
        f = hit.group(1)
        try:
            m = mf.loads(js.read_text())
            m["release"] = None
            m["external"] = dict((before.get(f) or {}).get("external", {}))
            mf.validate(m)
        except (ValueError, KeyError, mf.ManifestError) as e:
            out[f] = (None, "{}: {}".format(f, e))
            continue
        out[f] = (m, None) if m["family"] == f else (None, "{}: the manifest names family {!r}".format(f, m["family"]))
    return out


def own_entry(d, item, m0, m1):
    """True when item (`<family>:<variant id>`) is the flipped switch's own entry (its key, or <key>=...) that only
    changed d, applied, reason or class and stays INERT or EXCLUDED; a reason when it is its own entry otherwise;
    None when it is not its own entry."""
    if not d.switch:
        return None
    vid = item.partition(":")[2]
    if vid != d.guard_key and not vid.startswith(d.guard_key + "="):
        return None
    v0, v1 = (m0 or {}).get("variables", {}).get(vid) or {}, (m1 or {}).get("variables", {}).get(vid)
    if v1 is None:
        return "the switch's own entry was removed"
    changed = sorted(k for k in set(v0) | set(v1) if not crc.same(v0.get(k), v1.get(k)))
    extra = [k for k in changed if k not in ("d", "applied", "reason", "class")]
    if extra:
        return "the switch's own entry changed {}".format(extra)
    if v1["class"] not in ("INERT", "EXCLUDED"):
        return "the switch's own entry is {}, not INERT or EXCLUDED".format(v1["class"])
    return True


def regen_family(d, family, m0, m1, findings):
    """{"moved", "unexpected", "missed", "accepted", "own", "notes"} of one family: the moved items are the guard's
    DEFAULT findings (check_reference_change.diff_manifest), the notes its other findings. A declared family may move
    anything, and its base entry (each declared configuration's default, or its Variant) must move; in another family
    a moved item is unexpected (a covered family, `<family>: none`, is such a family: T399), but for the switch's own
    entries (own_entry). Accepted items pass, listed apart."""
    acc = {"{}:{}".format(f, i): why for f, i, why in d.accepted_items}
    out = {k: [] for k in ("moved", "unexpected", "missed", "accepted", "own", "notes")}
    out["notes"] = [x.why for x in findings if x.req != crc.DEFAULT]
    moved = [(x.item, x.why) for x in findings if x.req == crc.DEFAULT]
    out["moved"] = ["{}: {}".format(i, w) for i, w in moved]
    declared = d.active(family)
    where = ("a covered family (`{}: none`, a negative control)".format(family) if family in d.families
             else "a family where the change is inactive (not in Families)")
    for item, why in moved:
        if declared:
            continue
        if item in acc:
            out["accepted"].append("{}: {} ({})".format(item, why, acc[item]))
            continue
        own = own_entry(d, item, m0, m1)
        if own is True:
            out["own"].append("{}: {}".format(item, why))
        else:
            out["unexpected"].append("{}: {}, in {}{}".format(item, why, where, "; " + own if own else ""))
    if declared:
        items = {i for i, _ in moved}
        vid = d.variant.get(family)
        want = ["{}:{}".format(family, vid)] if vid else [
            "{}:{}/default".format(family, c) for c in d.configs if "{}/default".format(c) in m1.get("guarded", {})]
        for w in want:
            if w in items:
                continue
            if w in acc:
                out["accepted"].append("{}: did not move ({})".format(w, acc[w]))
            else:
                out["missed"].append("{}: the base entry did not move".format(w))
    return out


def regen_markdown(d, results, provenance, not_checked, meta):
    lines = ["# Regen check: {} ({})".format(d.guard, d.source), "",
             "Before {}, after {}; declared families {}{}.".format(
                 meta["before"], meta["after"], ", ".join(d.families),
                 " (covered, judged as negative controls: {})".format(", ".join(d.covered)) if d.covered else ""),
             "", "## Provenance", ""]
    lines += ["- mismatch: {}".format(p) for p in provenance] or [
        "compiler, flags and base image match in every family checked"]
    lines += ["", "## Moved items", "", "| family | declared | moved | unexpected | missed | own entries | accepted |",
              "|---|---|---|---|---|---|---|"]
    for f, r in results.items():
        lines.append("| {} | {} | {} | {} | {} | {} | {} |".format(
            f, "covered" if f in d.covered else "yes" if f in d.families else "no", len(r["moved"]),
            len(r["unexpected"]), len(r["missed"]), len(r["own"]), len(r["accepted"])))
    probs = ["- {} {}: {}".format(f, k, x) for f, r in results.items() for k in ("unexpected", "missed")
             for x in r[k]]
    lines += ["", "## Problems", ""] + (probs or ["none"])
    moved = ["- {}".format(x) for r in results.values() for x in r["moved"]]
    if moved:
        lines += ["", "## Every moved item", ""] + moved
    acc = ["- {}".format(x) for r in results.values() for x in r["accepted"]]
    if acc:
        lines += ["", "## Accepted (owner)", ""] + acc
    notes = ["- {}: {}".format(f, x) for f, r in results.items() for x in r["notes"]]
    if notes:
        lines += ["", "## Other findings (the guard's own requirements, not judged here)", ""] + notes
    if not_checked:
        lines += ["", "## Not checked", ""] + ["- {}".format(x) for x in not_checked]
    return "\n".join(lines) + "\n"


def regen_judge(d, before, after):
    """(provenance problems, {family: regen_family}, not checked, exit code) of the manifests before and after
    ({family: manifest}): provenance compared where both sides have the family; exit 1 on a provenance mismatch, 3
    on an unexpected or missed item, else 0."""
    base_classes = {}
    for m in before.values():
        for vid, v in m.get("variables", {}).items():
            base_classes.setdefault(vid, set()).add(v["class"])
    provenance, results = [], {}
    not_checked = ["{}: not in the preview".format(f) for f in sorted(set(before) - set(after))]
    for f in sorted(after):
        if f in before:
            provenance += provenance_problems(f, before[f], after[f])
        findings, _ = crc.diff_manifest(f, before.get(f), after[f], base_classes)
        results[f] = regen_family(d, f, before.get(f), after[f], findings)
    for f in d.families:
        if f not in after and d.active(f):
            not_checked.append("{}: a declared family, absent after (its base entry is not checked)".format(f))
    if provenance:
        code = 1
    elif any(r["unexpected"] or r["missed"] for r in results.values()):
        code = 3
    else:
        code = 0
    return provenance, results, not_checked, code


def regen_check(args, run=mr.run):
    root = SUITE.parents[1]
    try:
        decls = load(args.declaration)
    except (OSError, ValueError) as e:
        raise Stop(1, "the declaration: {}".format(e))
    bad = problems(decls, facts(rm.referenced()))
    if bad:
        raise Stop(1, "invalid declaration:\n  " + "\n  ".join(bad))
    if args.guard == "all":
        raise Stop(2, "--guard all: regen-check judges one guard's flip (or diff)")
    pick = [d for d in decls if args.guard in (d.guard, d.guard_key)]
    if len(pick) != 1:
        raise Stop(2, "--guard {}: no such block in {} (guards {})".format(args.guard, args.declaration,
                                                                         [d.guard for d in decls]))
    d = pick[0]
    if d.guard == "none":
        raise Stop(1, NONE_ONLY)
    out = fresh_out(args.out)
    before_sha = mr.resolve(args.before, root, run)
    before = crc.manifests_at(root, before_sha)
    if Path(args.after).is_dir():
        after_name = str(Path(args.after).resolve())
        after = preview_manifests(args.after, {f: m for f, (m, _) in before.items() if m})
    else:
        after_name = mr.resolve(args.after, root, run)
        after = crc.manifests_at(root, after_name)
    bad = [p for _, (_, p) in sorted(before.items()) + sorted(after.items()) if p]
    if bad:
        raise Stop(1, "invalid manifests:\n  " + "\n  ".join(bad))
    m1s = {f: m for f, (m, _) in after.items()}
    if not m1s:
        raise Stop(1, "--after {}: no manifest found".format(args.after))
    provenance, results, not_checked, code = regen_judge(d, {f: m for f, (m, _) in before.items()}, m1s)
    if code == 3:
        print(OWNER, file=sys.stderr)
    meta = {"declaration": str(args.declaration), "guard": d.guard, "before": before_sha, "after": after_name,
            "exit": code}
    (out / "regen.md").write_text(regen_markdown(d, results, provenance, not_checked, meta))
    digest = sha256_file(out / "regen.md")
    (out / "regen.json").write_text(json.dumps({"meta": meta, "declaration": d.summary(), "provenance": provenance,
                                                "not_checked": not_checked, "families": results,
                                                "regen_md_sha256": digest}, indent=1) + "\n")
    for f, r in results.items():
        print("{:12s} moved {}, unexpected {}, missed {}, own {}, accepted {}".format(
            f, len(r["moved"]), len(r["unexpected"]), len(r["missed"]), len(r["own"]), len(r["accepted"])))
    for p in provenance:
        print("provenance: " + p, file=sys.stderr)
    print("report: {} (sha256 {}) and {}".format(out / "regen.md", digest, out / "regen.json"))
    print("Impact: {} regen {} exit {} sha256 {}".format(args.declaration, d.guard_key or d.guard, code, digest))
    return code


# ---------------------------------------------------------------- coverage mode (T344, D7)


COVERAGE_FLAGS = "--coverage"  # setup.py: serial, -O0 --coverage on every Fortran compile (AIUE-105)
GCOVR_PIN = "gcovr==8.8"  # the coverage venvs' gcovr (coverage.sh)
# setup.py's M2F string rules, in its order (test_impact_unit reads them from setup.py with ast and compares)
M2F_PAIRS = (("#", "!"), ("c!ifdef", "#ifdef"), ("do i1=", "do_i1: do i1="), ("break (2) ! exit do_i1", "exit do_i1"),
             ("enddo ! do_i1", "enddo do_i1"), ("dfloat", "real"), ("float", "real"), ("c!else", "#else"),
             ("c!endif", "#endif"), ("(Size4)", "(kind=4)::"), (":: function", " function"), (" break ", " exit "),
             (" break\n", " exit\n"), ("while (", "do while ("), ("endwhile", "end do"),
             ("      call ruthere", "c     call ruthere"), ("c!include ", "#include "))
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
DECLARATION_RE = re.compile(r"^(implicit|real|integer|character|parameter|external|intrinsic|logical|dimension|data|"
                            r"use|type|save|common|equivalence|namelist|double\s*precision|complex)\b")
ASSIGNMENT_RE = re.compile(r"^\w+\s*(\([^=]*\))?\s*=[^=]")
BLOCK_RE = re.compile(r"^(else|end\s*if(\s+\w+)?|end\s*do(\s+\w+)?|continue|end|contains|"
                      r"end\s*(subroutine|function|module|program|select|where|type|interface|forall|block)\b.*)$")
LABEL_RE = re.compile(r"^\d+\s+")
# no gcov record (T344 round 1): a format statement, an F90 module header, module procedure, private, public; an
# entry statement (GCC 13 on Linux gives none, GCC 15 one, which then wins: T358 probe, T361-B2 P2)
SPECIFICATION_RE = re.compile(r"^(module\s+\w+|module\s+procedure\b.*|(private|public)(\s*::.*|\s+\w[\w\s,]*)?|"
                              r"entry\s+\w+.*)$")
FORMAT_RE = re.compile(r"^format\s*\(")
STMT_FN_RE = re.compile(r"^([a-z_]\w*)\s*\(\s*[a-z_]\w*(\s*,\s*[a-z_]\w*)*\s*\)\s*=[^=]")  # on statement_text
TYPE_RE = re.compile(r"^(double\s*precision|real|integer|logical|complex|character)\b(\s*\*\s*(\d+|\([^)]*\)))?"
                     r"(\s*\([^)]*\))?")
UNIT_RE = re.compile(r"^(\w+(\s*\*\s*\d+)?\s+)*(subroutine|function|program)\s+\w+")


def m2f(text):
    """A .m line after setup.py's M2F string rules (M2F_PAIRS, in order; the rule classes are not applied)."""
    s = text + "\n"
    for a, b in M2F_PAIRS:
        s = s.replace(a, b)
    return s[:-1] if s.endswith("\n") else s


def norm(text):
    return " ".join(text.split())


def drop_then(text):
    """Without `then` tokens: setup.py's Elseifthen adds one to an elseif that has none."""
    return norm(re.sub(r"\bthen\b", " ", text))


def parse_hunks(text):
    """{path: [line numbers in the new side]} of a `git diff -U0` text: each hunk's added or modified lines; a hunk
    that only deletes (+c,0) adds none; a deleted file (+++ /dev/null) none."""
    out, path = {}, None
    for line in text.splitlines():
        if line.startswith("+++ "):
            p = line[4:]
            path = p[2:] if p.startswith("b/") else None
        elif line.startswith("@@") and path:
            hit = HUNK_RE.match(line)
            if hit:
                c, n = int(hit.group(1)), int(hit.group(2) or 1)
                out.setdefault(path, set()).update(range(c, c + n))
    return {p: sorted(v) for p, v in out.items() if v}


def changed_lines(base, change, root, run=mr.run):
    """{path: [line numbers in change]} of the Fortran sources (.m, .F90, .f; not under tests/) that
    `git diff -U0 -w base change` adds or modifies; -w leaves a line that was only re-indented out."""
    rc, out, err = run(["git", "-C", str(root), "diff", "-U0", "-w", "--no-renames", "--no-color", "--diff-filter=AM",
                        base, change, "--", "*.m", "*.F90", "*.f"])
    if rc != 0:
        raise Stop(2, "git diff failed: {}".format(err.strip()))
    return {p: v for p, v in parse_hunks(out).items()
            if p.endswith(FORTRAN_SUFFIXES) and not p.startswith("tests/")}


def is_comment(line, form):
    """A line that holds no code: blank, a comment, or (fixed form) a column-1 comment character."""
    s = line.strip()
    if not s or s.startswith("!"):
        return True
    return form == "fixed" and line[:1] in "cC*!"


def is_continuation(line, form, previous=None):
    """Fixed form: a tab in columns 1-6 (gfortran's tab form; T344 probe with GCC 15): after blanks only, a
    continuation when the character after the tab is a digit 1-9, else a new statement; after a label (a digit
    before it), a new statement. No tab there: column 6 neither blank nor 0, columns 1-5 blank. Free form: the
    previous code line ends with &."""
    if is_comment(line, form) or line.lstrip().startswith("#"):
        return False
    if form == "fixed":
        tab = line.find("\t", 0, 6)
        if tab >= 0:
            return not line[:tab].strip(" ") and line[tab + 1:tab + 2] in tuple("123456789")
        return len(line) > 5 and not line[:5].strip() and line[5] not in " 0"
    return previous is not None and code_part(previous).rstrip().endswith("&")


def code_part(line):
    """A free-form line without its trailing ! comment (left whole when it holds a quote)."""
    return line if ("'" in line or '"' in line or "!" not in line) else line[:line.index("!")]


def statement_span(lines, n, form):
    """(first, last), 1-based, of the statement holding line n: its initial line and its continuation lines (comment
    and blank lines between them skipped). A comment, blank or preprocessor line is its own span."""
    def code(i):
        return 1 <= i <= len(lines) and not is_comment(lines[i - 1], form) and not lines[i - 1].lstrip().startswith("#")

    def prev_code(i):
        j = i - 1
        while j >= 1 and not code(j):
            j -= 1
        return j

    def next_code(i):
        j = i + 1
        while j <= len(lines) and not code(j):
            j += 1
        return j

    def cont(i):
        p = prev_code(i)
        return code(i) and is_continuation(lines[i - 1], form, lines[p - 1] if p >= 1 else None)

    if not code(n):
        return n, n
    first = n
    while cont(first) and prev_code(first) >= 1:
        first = prev_code(first)
    last = n
    while next_code(last) <= len(lines) and cont(next_code(last)):
        last = next_code(last)
    return first, last


def not_executable(line, form):
    """Why a statement's initial line is not executable (no verdict), or None: blank, a comment, a preprocessor line
    (c!include, c!ifdef ... in .m after m2f), a declaration, a format statement, a specification line of an F90 module
    (module <name>, module procedure, private, public, entry), or a block-structure line gcov gives no record (else,
    endif, enddo, continue, end, end <unit>, contains; T344 probe P2). A statement function needs its unit's
    declarations: statement_function."""
    if not line.strip():
        return "blank"
    if is_comment(line, form):
        return "comment"
    s = line.strip()
    if s.startswith("#"):
        return "preprocessor"
    s = code_part(s).strip().lower()
    s = LABEL_RE.sub("", s).rstrip("&").strip()
    if DECLARATION_RE.match(s) and not ASSIGNMENT_RE.match(s) and "function" not in s.split("!")[0]:
        return "declaration"
    if BLOCK_RE.match(s):
        return "block structure"
    if ASSIGNMENT_RE.match(s):
        return None
    if FORMAT_RE.match(s):
        return "format"
    if SPECIFICATION_RE.match(s):
        return "specification"
    return None


def statement_text(lines, a, b, form):
    """The statement on lines a..b (1-based) as one lower-case string: comment and preprocessor lines dropped, the
    label field, continuation marks and trailing ! comments taken off."""
    parts = []
    for i in range(a, b + 1):
        t = lines[i - 1]
        if is_comment(t, form) or t.lstrip().startswith("#"):
            continue
        if form == "fixed":
            tab = t.find("\t", 0, 6)
            body = (t[tab + 1:] if i == a else t[tab + 2:]) if tab >= 0 else t[6:]
        else:
            body = t.strip() if i == a else t.strip().lstrip("&")
        parts.append(code_part(body).strip().rstrip("&"))
    return " ".join(parts).strip().lower()


def entities(s):
    """The comma-separated items of a declaration's entity list (commas inside parentheses kept)."""
    out, depth, cur = [], 0, ""
    for ch in s:
        depth += (ch == "(") - (ch == ")")
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return [e.strip() for e in out + [cur] if e.strip()]


def statement_function(lines, n, form):
    """True when the statement starting at line n is a statement function: `name(a, b) = expr` with plain dummy names,
    where name is typed earlier in the same program unit by a type declaration that gives it no shape, and no other
    specification statement there names it (dimension, common, allocatable, pointer, ...: then it may be an array).
    An array element assignment has the same form, but a name typed as a scalar cannot be subscripted, and with
    implicit none a statement function's name is always typed, so the reading is unambiguous; anything else (no
    unit header found before an end, an untyped name) stays executable. gcov gives a statement function no record."""
    a, b = statement_span(lines, n, form)
    hit = STMT_FN_RE.match(statement_text(lines, a, b, form))
    if not hit:
        return False
    name, scalar = hit.group(1), False
    i = a - 1
    while i >= 1:
        if is_comment(lines[i - 1], form) or lines[i - 1].lstrip().startswith("#"):
            i -= 1
            continue
        f, last = statement_span(lines, i, form)
        s = statement_text(lines, f, last, form)
        i = f - 1
        if BLOCK_RE.match(s):
            return False
        if ASSIGNMENT_RE.match(s):
            continue
        if UNIT_RE.match(s):
            return scalar
        if not DECLARATION_RE.match(s) and not re.match(r"(allocatable|pointer|target)\b", s):
            continue
        if not re.search(r"\b{}\b".format(name), s):
            continue
        typ = TYPE_RE.match(s)
        if not typ:
            return False  # dimension, common, allocatable, pointer, ... names it
        head, rest = s.split("::", 1) if "::" in s else (typ.group(0), s[typ.end():])
        for e in entities(rest):
            m = re.match(r"(\w+)\s*(.*)$", e)
            if m and m.group(1) == name:
                if "dimension" in head or "(" in m.group(2).split("=")[0]:
                    return False
                scalar = True
    return False


def preprocessor_lines(lines):
    """The 1-based lines inside #if/#ifdef/#ifndef ... #endif of a compiled text (directive lines excluded)."""
    out, depth = set(), 0
    for i, t in enumerate(lines, 1):
        s = t.strip()
        if re.match(r"#\s*(if|ifdef|ifndef)\b", s):
            depth += 1
        elif re.match(r"#\s*endif\b", s):
            depth = max(0, depth - 1)
        elif re.match(r"#\s*(else|elif)\b", s):
            continue
        elif depth:
            out.add(i)
    return out


def map_lines(mlines, flines, wanted):
    """{n: the .F line of .m line n, or None (unmapped)} for the lines wanted: n itself when the two agree after
    m2f and whitespace normalisation (or after dropping `then`, the Elseifthen rule), else the one .F line with that
    text, else None."""
    where = {}
    for k, t in enumerate(flines, 1):
        where.setdefault(norm(t), []).append(k)
        where.setdefault("then-less " + drop_then(t), []).append(k)
    out = {}
    for n in wanted:
        key = norm(m2f(mlines[n - 1])) if n <= len(mlines) else None
        if key is None:
            out[n] = None
        elif n <= len(flines) and (norm(flines[n - 1]) == key or drop_then(flines[n - 1]) == drop_then(key)):
            out[n] = n
        else:
            hits = where.get(key, []) if key else []
            if not hits and key:
                hits = where.get("then-less " + drop_then(key), [])
            out[n] = hits[0] if len(hits) == 1 else None
    return out


def classify_file(path, changed, src, flines, records, compiled):
    """[statement entries] of one changed file. src: the file's lines at the change; flines: the compiled text's
    lines (the generated .F of a .m; src itself for .F90 and .f), None when there is none; records: {.F line: (count,
    [branch counts])} from gcovr (empty when gcov gave none); compiled: the build has the file's .gcno. Each entry:
    path, m_lines [first, last] (the source's statement), changed, class, verdict (executed, untaken or None),
    reason, f_lines, count, branches [taken >= 1, total], text, disposition."""
    form = "free" if path.endswith(".F90") else "fixed"
    is_m = path.endswith(".m")
    text = [m2f(t) for t in src] if is_m else list(src)
    fl = flines if flines is not None else []
    pre = preprocessor_lines(fl)
    spans = {}
    for n in changed:
        if 1 <= n <= len(src):
            spans.setdefault(statement_span(text, n, form), []).append(n)
    fmap = map_lines(src, fl, changed) if is_m else {n: n for n in changed}
    out = []
    for (a, b), lines in sorted(spans.items()):
        e = {"path": path, "m_lines": [a, b], "changed": lines, "class": None, "verdict": None, "reason": None,
             "f_lines": None, "count": None, "branches": None, "text": src[a - 1].strip(), "disposition": None}
        why = not_executable(text[a - 1], form) or ("statement function" if statement_function(text, a, form) else None)
        if why and compiled and flines is not None and all(fmap.get(n) is not None for n in lines):
            # gcov's records win over the text rule: a labelled continue, END SUBROUTINE or an automatic array's
            # declaration has one (T344 review I2-m1), and such a line is judged by its count
            fa, fb = statement_span(fl, fmap[lines[0]], form)
            if any(j in records for j in range(fa, fb + 1)):
                why = None
        if why:
            e.update({"class": "not executable", "reason": why})
        elif not compiled or flines is None:
            e.update({"class": "not compiled", "verdict": "untaken",
                      "reason": "not compiled in this build (no .gcno for {})".format(Path(path).name)})
        elif any(fmap.get(n) is None for n in lines):
            e.update({"class": "unmapped", "verdict": "untaken",
                      "reason": "unmapped: no line of the generated .F has this text"})
        else:
            fa, fb = statement_span(fl, fmap[lines[0]], form)
            recs = [records[j] for j in range(fa, fb + 1) if j in records]
            e["f_lines"] = [fa, fb]
            if recs:
                count = max(c for c, _ in recs)
                br = [x for _, bs in recs for x in bs]
                e.update({"class": "statement", "verdict": "executed" if count > 0 else "untaken", "count": count,
                          "branches": [sum(1 for x in br if x > 0), len(br)] if br else None,
                          "reason": None if count > 0 else "no run executed it"})
            elif any(j in pre for j in range(fa, fb + 1)):
                e.update({"class": "not compiled", "verdict": "untaken",
                          "reason": "not compiled in this build (a preprocessor branch of the compiled text, no "
                                    "record)"})
            else:
                e.update({"class": "no record", "verdict": "untaken",
                          "reason": "no record: gcov gives this executable statement none (outside a preprocessor "
                                    "branch)"})
        out.append(e)
    return out


def dispose(entries, untaken):
    """Mark each untaken entry with the first Untaken line of its path whose range meets its source lines; return the
    stale Untaken lines [(text, reason)]: those that dispose of no untaken statement."""
    used = set()
    for e in entries:
        if e["verdict"] != "untaken":
            continue
        a, b = e["m_lines"]
        for u in untaken:
            if u.path == e["path"] and u.first <= b and a <= u.last:
                used.add(u.text)
                if e["disposition"] is None:
                    e["disposition"] = u.text
    stale = []
    for u in untaken:
        if u.text in used:
            continue
        hit = [e for e in entries if e["path"] == u.path and u.first <= e["m_lines"][1] and e["m_lines"][0] <= u.last
               and e["verdict"] == "executed"]
        stale.append((u.text, "names only executed statements" if hit else "names no changed statement"))
    return stale


def coverage_exit(entries):
    """3 when an untaken statement has no disposition, else 0."""
    return 3 if any(e["verdict"] == "untaken" and not e["disposition"] for e in entries) else 0


def coverage_passes(decls, fx, ids, skipped, out, jobs, weight=None):
    """The evaluations coverage runs, as [{"name", "dir", "guards", "families", "ids", "tasks"}]: a Guard: diff (or
    none) block's Families (defaults, Variant bases, judged variants: ids); for switch guards, switch_runs' guards-off
    pass over the union of the guard blocks' Families, each guard alone on its block's Families, and all guards on the
    Guard: all block's (the cumulative sets are not repeated: their lines are the union of the alone and all runs)."""
    weight = weight or mr.family_weight
    if len(decls) == 1 and decls[0].guard in ("diff", "none"):
        g = decls[0].guard
        fam = list(decls[0].families)
        pid = {f: ids.get(f, []) for f in fam}
        return [{"name": g, "dir": g, "guards": [], "families": fam, "ids": pid,
                 "tasks": tasks_of(fam, pid, out / g, jobs, weight)}]
    union_f = []
    for d in decls:
        if d.switch:
            union_f += [f for f in d.families if f not in union_f]
    sub = {f: ids.get(f, []) for f in union_f}
    passes = []
    for p in switch_runs(decls, sub, {f: skipped.get(f, {}) for f in union_f}, fx.plan, out, jobs, weight):
        if p["judged"] is None:
            fam = union_f
        elif len(p["guards"]) > 1 and p["name"] != "all":
            continue
        else:
            fam = list(p["judged"].families)
        pid = {f: p["ids"].get(f, []) for f in fam}
        passes.append({"name": p["name"], "dir": p["dir"], "guards": p["guards"], "families": fam, "ids": pid,
                       "tasks": tasks_of(fam, pid, out / p["dir"], jobs, weight)})
    return passes


def coverage_scope(decls):
    """Every family of the declaration's blocks, in their order (covered ones, `<family>: none`, included: T399): the
    families coverage runs."""
    scope = []
    for d in decls:
        scope += [f for f in d.families if f not in scope]
    return scope


def restrict_passes(passes, subset, out, jobs, weight=None):
    """The passes limited to the families of subset (coverage --families, one CI shard; None: all), passes left with
    no family dropped."""
    if subset is None:
        return passes
    weight = weight or mr.family_weight
    kept = []
    for p in passes:
        fam = [f for f in p["families"] if f in subset]
        if fam:
            pid = {f: p["ids"].get(f, []) for f in fam}
            kept.append(dict(p, families=fam, ids=pid, tasks=tasks_of(fam, pid, out / p["dir"], jobs, weight)))
    return kept


class CoverageScratch(ImpactScratch):
    """ImpactScratch with a --coverage build (and gcovr) of the change; its children start by spawn, since forkserver
    children leave no counts (coverage.sh)."""

    def __init__(self, sha, out, root, run=mr.run, stream=mr.stream):
        super().__init__(sha, out, root, run, stream)
        self.env = dict(self.env, YLDOT_START_METHOD="spawn")

    def setup(self):
        super().setup()
        if self.stream([str(self.python), "-m", "pip", "install", "-q", GCOVR_PIN], env=self.env) != 0:
            raise Stop(2, "pip install {} failed".format(GCOVR_PIN))

    def build(self, log):
        """run_mutations.Scratch.build's install with --coverage (its own copy: that file is not changed), then the
        stale rule and the build record's --coverage."""
        log.parent.mkdir(parents=True, exist_ok=True)
        env = dict(self.env, PWD=str(self.src))
        if self.stream([str(self.python), "-m", "pip", "install", "-v", "--no-build-isolation", "--no-deps", ".",
                        "-C", "--build-option={}".format(COVERAGE_FLAGS)], cwd=self.src, env=env, log=log) != 0:
            raise Stop(2, "the coverage build failed (log: {})".format(log))
        shas, record = extension_shas(self.venv), build_record(self.venv)
        problem = stale_problem(self.extensions, shas, record, self.at)
        if problem is None and COVERAGE_FLAGS not in (record.get("fargs") or "").split():
            problem = "the build record's fargs lack {}: not a coverage build".format(COVERAGE_FLAGS)
        if problem:
            raise Stop(2, "{} (log: {})".format(problem, log))
        self.extensions.append(shas)
        return shas

    def obj_dir(self):
        found = [d for d in sorted((self.src / "build").glob("temp.*")) if any(d.glob("*.gcno"))]
        if len(found) != 1:
            raise Stop(2, "need one build/temp.* with .gcno files under {}, found {}".format(self.src, len(found)))
        return found[0]


def gcov_executable(run=mr.run, which=None):
    """GCC's gcov for the build's gfortran: $GCOV, else gcov-<gfortran major> when present, else gcov (coverage.sh)."""
    import shutil

    which = which or shutil.which
    g = os.environ.get("GCOV")
    if not g:
        try:
            rc, out, _ = run(["gfortran", "-dumpversion"])
        except OSError:
            rc, out = 1, ""
        major = out.strip().split(".")[0] if rc == 0 else ""
        g = "gcov-" + major if major and which("gcov-" + major) else "gcov"
    try:
        rc, out, _ = run([g, "--version"])
    except OSError:
        rc, out = 1, ""
    # GCC's gcov (Homebrew "GCC 15.2.0", Ubuntu "Ubuntu 13.3.0") prints the Free Software Foundation's copyright; Apple's
    # and LLVM's (llvm-cov) print "LLVM" and no such line
    if rc != 0 or "LLVM" in out or "Free Software Foundation" not in out:
        raise Stop(2, "{} is not GCC's gcov (set GCOV, e.g. GCOV=gcov-15)".format(g))
    return g


def gcovr_records(python, src, obj, gcov, keys, out_json, run=mr.run):
    """{compiled file: {line: (count, [branch counts])}} of the keys (paths of compiled files relative to src), from
    gcovr's JSON report written to out_json and read with coverage_compare.load."""
    if not keys:
        return {}
    argv = [str(python), "-m", "gcovr", "--gcov-executable", gcov, "--root", str(src), "--object-directory",
            str(obj), "--gcov-suspicious-hits-threshold", "0", "--json", str(out_json)]
    for k in keys:
        argv += ["--filter", re.escape(k) + "$"]
    rc, _, err = run(argv, cwd=str(src))
    if rc != 0:
        raise Stop(2, "gcovr failed: {}".format(err.strip()[-2000:]))
    if not json.loads(Path(out_json).read_text()).get("files"):
        return {}
    return cc.load(out_json)


def compiled_key(path):
    """The compiled file of a changed source: the generated .F of a .m, the source itself otherwise."""
    return str(Path(path).with_suffix(".F")) if path.endswith(".m") else path


def analyse(changed, src_root, obj, records):
    """[entries] of every changed file, read from the scratch tree src_root (the change's sources and generated .F)
    with the gcovr records; Stop(2) when a changed .m and its .F differ in line count."""
    entries = []
    for path in sorted(changed):
        src = (src_root / path).read_text(errors="replace").split("\n")
        key = compiled_key(path)
        fpath = src_root / key
        flines = fpath.read_text(errors="replace").split("\n") if fpath.is_file() else None
        if path.endswith(".m") and flines is not None and len(flines) != len(src):
            raise Stop(2, "{} has {} lines and its generated {} {}: the .m -> .F map needs equal counts".format(
                path, len(src), key, len(flines)))
        compiled = (obj / (Path(path).stem + ".gcno")).is_file()
        entries += classify_file(path, changed[path], src, flines, records.get(key, {}), compiled)
    return entries


def coverage_markdown(entries, stale, runs, meta):
    code = meta["exit"]
    lines = ["# Coverage: {}".format(meta["declaration"]), "",
             "Change {}, base {}. Exit {}.".format(meta["change"][:12], meta["base"][:12], code), ""]
    if not entries:
        lines += ["No changed Fortran lines (.m, .F90, .f) between the base and the change: nothing to run.", ""]
    else:
        lines += ["One coverage build of the change (serial, `-O0 --coverage`); every run under "
                  "`YLDOT_START_METHOD=spawn`, counted and not judged. Counts are merged over the passes.", "",
                  "## Runs", "", "| pass | guards | families | runs | evaluate (s) |", "|---|---|---|---|---|"]
        for r in runs:
            lines.append("| {} | {} | {} | {} | {} |".format(r["name"], ", ".join(r["guards"]) or "none",
                                                            ", ".join(r["families"]), r["runs"], r["seconds"]))
        lines += ["", "Times (s): {}. `.gcda` files after the runs: {}.".format(
            ", ".join("{} {}".format(k, v) for k, v in meta["times"].items()), meta.get("gcda_files")), ""]
        if meta.get("not_ok"):
            lines += ["Runs that did not finish ok (a killed child leaves no counts; untaken lines may be due to "
                      "them):", ""] + ["- {}".format(x) for x in meta["not_ok"]] + [""]
        lines += ["## Changed lines", "", "| file | changed lines | not executable | executed | untaken, disposed | "
                  "untaken |", "|---|---|---|---|---|---|"]
        files = sorted({e["path"] for e in entries})
        for f in files:
            es = [e for e in entries if e["path"] == f]
            lines.append("| `{}` | {} | {} | {} | {} | {} |".format(
                f, sum(len(e["changed"]) for e in es), sum(len(e["changed"]) for e in es if e["verdict"] is None),
                sum(1 for e in es if e["verdict"] == "executed"),
                sum(1 for e in es if e["verdict"] == "untaken" and e["disposition"]),
                sum(1 for e in es if e["verdict"] == "untaken" and not e["disposition"])))
        lines.append("")
        for f in files:
            lines += ["### `{}`".format(f), ""]
            for e in (e for e in entries if e["path"] == f):
                a, b = e["m_lines"]
                where = "`{}:{}`".format(f, a if a == b else "{}-{}".format(a, b))
                fl = " (`{}` {})".format(compiled_key(f), "-".join(str(x) for x in sorted(set(e["f_lines"])))) \
                    if e["f_lines"] else ""
                ch = ", ".join(str(n) for n in e["changed"])
                if e["verdict"] is None:
                    lines.append("- {} changed {}: not executable ({})".format(where, ch, e["reason"]))
                    continue
                br = "; branches taken {} of {}".format(*e["branches"]) if e["branches"] else ""
                cnt = "; count {}".format(e["count"]) if e["count"] is not None else ""
                if e["verdict"] == "executed":
                    lines.append("- {}{} changed {}: executed{}{}".format(where, fl, ch, cnt, br))
                else:
                    lines.append("- **untaken** {}{} changed {}: `{}`: {}{}{}; disposition: {}".format(
                        where, fl, ch, e["text"], e["reason"], cnt, br,
                        "`Untaken: {}`".format(e["disposition"]) if e["disposition"] else "**none**"))
            lines.append("")
    lines += ["## Stale Untaken lines", ""]
    lines += ["- `Untaken: {}`: {}".format(t, why) for t, why in stale] or ["none"]
    return "\n".join(lines) + "\n"


def coverage(args, run=mr.run, stream=mr.stream):
    root = SUITE.parents[1]
    try:
        decls = load(args.declaration)
    except (OSError, ValueError) as e:
        raise Stop(1, "the declaration: {}".format(e))
    families = rm.referenced()
    fx = facts(families)
    bad = problems(decls, fx)
    if bad:
        raise Stop(1, "invalid declaration:\n  " + "\n  ".join(bad))
    change = mr.resolve(args.change, root, run)
    base = mr.resolve(args.from_commit, root, run) if args.from_commit else merge_base(change, root, run)
    if base == change:
        raise Stop(1, "the change {} is its base: nothing to check".format(change[:12]))
    changed = changed_lines(base, change, root, run)
    untaken = [u for d in decls for u in d.untaken]
    meta = {"declaration": str(args.declaration), "base": base, "change": change, "jobs": args.jobs,
            "variants": args.variants, "owner_variants": args.owner_variants, "times": {},
            "changed_files": sorted(changed)}
    entries, runs = [], []
    t0 = time.time()
    if changed:
        owner = mr.owner_assets(families, SUITE)
        mr.check_tree(change, root, families, run, {"tests/yldot/" + p for a in owner.values() for p in a})
        # the change's own references (a PR may regenerate them): the runs are counted, not judged (T358)
        problem = references_problem(change, change, root, run, why="coverage runs the change's references")
        if problem:
            raise Stop(1, problem)
        rc = stream([sys.executable, str(Path(__file__).resolve().parent / "fetch_data.py"), "--check"] + families)
        if rc != 0:
            raise Stop(1, "the reference files are not all present: run tests/yldot/tools/fetch_data.py {}".format(
                " ".join(families)))
    scope = coverage_scope(decls)
    subset = None
    if getattr(args, "families", None):
        subset = rm.split_list(args.families)
        outside = [f for f in subset if f not in scope]
        if outside:
            raise Stop(1, "--families {}: not in the declaration's coverage scope {}".format(outside, scope))
        meta["families_subset"] = subset
    out = fresh_out(args.out)
    if changed:
        gcov = gcov_executable(run)
        bases = {}
        for d in decls:
            for f, vid in d.variant.items():
                bases.setdefault(f, set()).add(vid)
        ids, skipped = selection(scope, fx.manifests, bases, args.variants, args.owner_variants)
        passes = restrict_passes(coverage_passes(decls, fx, ids, skipped, out, args.jobs), subset, out, args.jobs)
        scratch = CoverageScratch(change, out, root, run, stream)
        not_ok = []
        try:
            scratch.setup()
            scratch.build(out / "build.log")
            meta["times"]["build_s"] = round(time.time() - t0, 1)
            for p in passes:
                t = time.time()
                res = scratch.evaluate(p["tasks"], args.jobs, guard_specs(p["guards"], fx))
                secs = round(time.time() - t, 1)
                meta["times"][p["dir"] + "_evaluate_s"] = secs
                n = sum(len(v) for v in res.values())
                runs.append({"name": p["name"], "guards": [d.guard for d in p["guards"]], "families": p["families"],
                             "runs": n, "seconds": secs})
                for f in sorted(res):
                    for name, r in sorted(res[f].items()):
                        for config, x in sorted(r.items()):
                            if x.get("status") != "ok":
                                not_ok.append("{} {} {} {}: {} {}".format(p["name"], f, name, config, x.get("status"),
                                                                          (x.get("message") or "")[:200]))
                print("{}: evaluated ({} runs)".format(p["name"], n), flush=True)
            t = time.time()
            obj = scratch.obj_dir()
            meta["gcda_files"] = len(list(obj.glob("*.gcda")))
            if meta["gcda_files"] == 0:
                raise Stop(2, "the runs left no counts (no .gcda in {})".format(obj))
            keys = [compiled_key(p) for p in changed if (scratch.src / compiled_key(p)).is_file()
                    and (obj / (Path(p).stem + ".gcno")).is_file()]
            records = gcovr_records(scratch.python, scratch.src, obj, gcov, keys, out / "gcovr.json", run)
            entries = analyse(changed, scratch.src, obj, records)
            for k in set(keys) | {p for p in changed}:  # DIR/sources: DIR/src is the scratch tree, removed below
                if (scratch.src / k).is_file():
                    (out / "sources" / k).parent.mkdir(parents=True, exist_ok=True)
                    (out / "sources" / k).write_bytes((scratch.src / k).read_bytes())
            meta["times"]["analysis_s"] = round(time.time() - t, 1)
        finally:
            scratch.remove()
        meta["not_ok"] = not_ok
    meta["times"]["total_s"] = round(time.time() - t0, 1)
    stale = dispose(entries, untaken)
    code = coverage_exit(entries)
    meta["exit"] = code
    (out / "coverage.md").write_text(coverage_markdown(entries, stale, runs, meta))
    digest = sha256_file(out / "coverage.md")
    (out / "coverage.json").write_text(json.dumps({"meta": meta, "runs": runs, "statements": entries,
                                                   "stale": [list(s) for s in stale],
                                                   "coverage_md_sha256": digest}, indent=1) + "\n")
    if not entries:
        print("no changed Fortran lines")
    for e in entries:
        if e["verdict"] == "untaken":
            a, b = e["m_lines"]
            print("untaken: {}:{} ({}){}".format(e["path"], a if a == b else "{}-{}".format(a, b), e["reason"],
                                                 "; disposed: " + e["disposition"] if e["disposition"] else ""))
    for t, why in stale:
        print("stale Untaken line: {}: {}".format(t, why))
    print("report: {} (sha256 {}) and {}".format(out / "coverage.md", digest, out / "coverage.json"))
    print("coverage: {} exit {} sha256 {}".format(args.declaration, code, digest))
    return code


# ---------------------------------------------------------------- coverage in CI (T358 Step 2)


def declaration_text(source, body, root):
    """The declaration a Coverage line names: the PR description (its HTML comments dropped, so a commented-out block
    does not count) or a docs/physics_specs/….md of the checkout."""
    if source == "description":
        return re.sub(r"<!--.*?(?:-->|\Z)", "", body, flags=re.DOTALL)
    path = Path(root) / source
    if not path.is_file():
        raise Stop(1, "the Coverage line names {}, which the change does not hold".format(source))
    return path.read_text()


def coverage_shards(scope, manifests, weight=None):
    """[{"name", "families"}]: one shard per full-store family of the scope (the largest first), and one "owner" shard
    with the sketch-store families (their defaults only without --owner-variants)."""
    weight = weight or mr.family_weight
    full = sorted((f for f in scope if manifests[f]["store"] == "full"), key=lambda f: (-weight(f), f))
    owner = [f for f in scope if manifests[f]["store"] != "full"]
    return [{"name": f, "families": [f]} for f in full] + ([{"name": "owner", "families": owner}] if owner else [])


def coverage_plan(args, run=mr.run):
    """The coverage workflow's plan job: the PR's Coverage line (one source), its declaration written to
    DIR/declaration.md and checked, the changed Fortran lines, and DIR/plan.json {"source", "base", "change",
    "changed_files", "shards"}; no changed line: no shard (and no Coverage line needed)."""
    root = SUITE.parents[1]
    body = Path(args.body).read_text()
    change = mr.resolve(args.change, root, run)
    base = mr.resolve(args.from_commit, root, run) if args.from_commit else merge_base(change, root, run)
    changed = changed_lines(base, change, root, run) if base != change else {}
    out = fresh_out(args.out)
    plan = {"source": None, "base": base, "change": change, "changed_files": sorted(changed), "shards": []}
    if changed:
        cov = crc.parse_coverage(crc.strip_noise(body))
        sources = sorted({x["source"] for x in cov["lines"]})
        if len(sources) != 1:
            raise Stop(1, "need one Coverage line naming the declaration ('{}'), found {}{}".format(
                crc.COVERAGE_FORM, sources or "none", "; not in the form: {}".format(cov["malformed"])
                if cov["malformed"] else ""))
        plan["source"] = sources[0]
        (out / "declaration.md").write_text(declaration_text(sources[0], body, root))
        try:
            decls = load(out / "declaration.md")
        except (OSError, ValueError) as e:
            raise Stop(1, "the declaration ({}): {}".format(sources[0], e))
        fx = facts(rm.referenced())
        bad = problems(decls, fx)
        if bad:
            raise Stop(1, "invalid declaration ({}):\n  ".format(sources[0]) + "\n  ".join(bad))
        plan["shards"] = coverage_shards(coverage_scope(decls), fx.manifests)
    (out / "plan.json").write_text(json.dumps(plan, indent=1) + "\n")
    print("changed Fortran files: {}".format(", ".join(plan["changed_files"]) or "none"))
    print("shards: {}".format(json.dumps([x["name"] for x in plan["shards"]])))
    return 0


def merge_entries(shards):
    """One entry per changed statement (path, m_lines) over the shards' entries: an executed one with the largest
    count when any shard executed it (branches taken: the largest over the shards that executed it), else the first;
    dispositions cleared (the merge disposes again)."""
    merged, order = {}, []
    for entries in shards:
        for e in entries:
            k = (e["path"], tuple(e["m_lines"]))
            if k not in merged:
                merged[k] = dict(e)
                order.append(k)
                continue
            m = merged[k]
            if e["verdict"] == "executed" and (m["verdict"] != "executed" or (e["count"] or 0) > (m["count"] or 0)):
                br = m["branches"] if m["verdict"] == "executed" else None
                merged[k] = m = dict(e)
                if br and e["branches"]:
                    m["branches"] = [max(br[0], e["branches"][0]), e["branches"][1]]
            elif e["verdict"] == "executed" and m["verdict"] == "executed" and e["branches"] and m["branches"]:
                m["branches"] = [max(m["branches"][0], e["branches"][0]), m["branches"][1]]
    out = []
    for k in sorted(order):
        e = dict(merged[k], disposition=None)
        out.append(e)
    return out


def coverage_merge(args):
    """The coverage workflow's merge job: every shard's coverage.json (the base, change and changed files of the
    plan; together the plan's families), one entry per statement (merge_entries), the declaration's Untaken lines
    applied, coverage.md and coverage.json in --out, and the line `coverage: <source> exit <code> sha256 <digest>`."""
    plan_dir = Path(args.plan)
    try:
        plan = json.loads((plan_dir / "plan.json").read_text())
    except (OSError, ValueError) as e:
        raise Stop(2, "the plan: {}".format(e))
    untaken = []
    if plan["shards"]:
        try:
            untaken = [u for d in load(plan_dir / "declaration.md") for u in d.untaken]
        except (OSError, ValueError) as e:
            raise Stop(1, "the declaration: {}".format(e))
    shards, runs, covered = [], [], set()
    meta = {"declaration": plan["source"] or "none", "base": plan["base"], "change": plan["change"], "times": {},
            "changed_files": plan["changed_files"], "shards": [], "not_ok": [], "gcda_files": 0}
    for d in args.shards:
        try:
            c = json.loads((Path(d) / "coverage.json").read_text())
        except (OSError, ValueError) as e:
            raise Stop(2, "shard {}: no coverage.json ({})".format(d, e))
        m = c["meta"]
        for k in ("base", "change", "changed_files"):
            if m.get(k) != plan[k]:
                raise Stop(2, "shard {}: {} {} is not the plan's {}".format(d, k, m.get(k), plan[k]))
        sub = m.get("families_subset") or []
        covered |= set(sub)
        name = "+".join(sub) or Path(d).name
        meta["shards"].append(name)
        meta["not_ok"] += ["{}: {}".format(name, x) for x in m.get("not_ok", [])]
        meta["gcda_files"] += m.get("gcda_files") or 0
        meta["times"].update({"{} {}".format(name, k): v for k, v in m.get("times", {}).items()})
        runs += [dict(r, name="{} {}".format(name, r["name"])) for r in c["runs"]]
        shards.append(c["statements"])
    want = {f for x in plan["shards"] for f in x["families"]}
    if want - covered:
        raise Stop(2, "no shard covered {} of the plan".format(sorted(want - covered)))
    entries = merge_entries(shards)
    out = fresh_out(args.out)
    stale = dispose(entries, untaken)
    code = coverage_exit(entries)
    meta["exit"] = code
    (out / "coverage.md").write_text(coverage_markdown(entries, stale, runs, meta))
    digest = sha256_file(out / "coverage.md")
    (out / "coverage.json").write_text(json.dumps({"meta": meta, "runs": runs, "statements": entries,
                                                   "stale": [list(s) for s in stale],
                                                   "coverage_md_sha256": digest}, indent=1) + "\n")
    for e in entries:
        if e["verdict"] == "untaken":
            a, b = e["m_lines"]
            print("untaken: {}:{} ({}){}".format(e["path"], a if a == b else "{}-{}".format(a, b), e["reason"],
                                                 "; disposed: " + e["disposition"] if e["disposition"] else ""))
    for t, why in stale:
        print("stale Untaken line: {}: {}".format(t, why))
    print("report: {} (sha256 {}) and {}".format(out / "coverage.md", digest, out / "coverage.json"))
    print("coverage: {} exit {} sha256 {}".format(meta["declaration"], code, digest))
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
        print("{}: Guard {}; Check {}; Configs {}; Families {}{}{}".format(
            d.source, d.guard, ", ".join(d.check), ", ".join(d.configs), ", ".join(d.families),
            "; covered {}".format(", ".join(d.covered)) if d.covered else "",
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
    p = sub.add_parser("switch", help="build the change once, judge each guard set against its declaration")
    p.add_argument("--declaration", required=True)
    p.add_argument("--change", default="HEAD", help="the commit holding the change (default HEAD)")
    p.add_argument("--python", help="a venv's python built from --change on a clean tree (default: build one)")
    p.add_argument("--variants", choices=("all", "none"), default="all")
    p.add_argument("--owner-variants", action="store_true", help="also the sketch-store owner families' variants")
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--out", required=True, help="an empty or new working directory")
    p = sub.add_parser("regen-check", help="judge the manifest items a regeneration moved against the declaration")
    p.add_argument("--declaration", required=True)
    p.add_argument("--guard", required=True, help="diff, or the flipped guard's key (or <key>=<value>)")
    p.add_argument("--before", required=True, help="the commit whose manifests the regeneration replaces")
    p.add_argument("--after", required=True, help="the commit with the regenerated manifests, or a "
                                                  "make_references preview directory (DIR or DIR/references)")
    p.add_argument("--out", required=True, help="an empty or new working directory")
    p = sub.add_parser("coverage", help="build the change with --coverage, run the declaration's evaluations, report "
                                        "each changed Fortran statement as executed or untaken")
    p.add_argument("--declaration", required=True)
    p.add_argument("--from-commit", help="the base (default: the merge base of --change with origin/v9-develop)")
    p.add_argument("--change", default="HEAD", help="the commit holding the change (default HEAD)")
    p.add_argument("--variants", choices=("all", "none"), default="all")
    p.add_argument("--owner-variants", action="store_true", help="also the sketch-store owner families' variants")
    p.add_argument("--families", help="only these families of the declaration (comma-separated; a CI shard)")
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--out", required=True, help="an empty or new working directory")
    p = sub.add_parser("coverage-plan", help="CI: read the PR's Coverage line, write its declaration and the shards")
    p.add_argument("--body", required=True, help="a file holding the PR description")
    p.add_argument("--from-commit", help="the base (default: the merge base of --change with origin/v9-develop)")
    p.add_argument("--change", default="HEAD", help="the commit holding the change (default HEAD)")
    p.add_argument("--out", required=True, help="an empty or new working directory")
    p = sub.add_parser("coverage-merge", help="CI: merge the shards' coverage.json, apply Untaken, report")
    p.add_argument("--plan", required=True, help="coverage-plan's --out directory")
    p.add_argument("--out", required=True, help="an empty or new working directory")
    p.add_argument("shards", nargs="*", help="each shard's coverage --out directory")
    p = sub.add_parser("_child", help="inside the built venv: evaluate")
    p.add_argument("--family", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--defaults", action="store_true")
    p.add_argument("--ids", help="a JSON list of variant ids")
    p.add_argument("--guards", help="a JSON list of guards to turn on (guard_specs)")
    args = parser.parse_args(argv[1:])
    try:
        if args.cmd == "_child":
            ids = json.loads(Path(args.ids).read_text()) if args.ids else []
            guards = json.loads(Path(args.guards).read_text()) if args.guards else None
            child(args.family, args.out, args.defaults, ids, guards)
            return 0
        if args.cmd == "parse":
            return parse_cmd(args.declaration)
        if args.cmd == "regen-check":
            return regen_check(args)
        if args.cmd == "coverage-plan":
            return coverage_plan(args)
        if args.cmd == "coverage-merge":
            return coverage_merge(args)
        if args.jobs < 1:
            raise Stop(2, "--jobs {}: need at least 1".format(args.jobs))
        if args.cmd == "coverage":
            return coverage(args)
        return switch(args) if args.cmd == "switch" else diff(args)
    except (Stop, mr.Stop, rm.Stop) as e:
        print(str(e), file=sys.stderr)
        return e.code
    except crc.GuardError as e:  # a failed git command reading the manifests
        print(str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
