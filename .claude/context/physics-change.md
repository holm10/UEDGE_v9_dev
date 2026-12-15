# Changing results on purpose — the physics-change workflow

Load this module for any change meant to move UEDGE's results: new physics, a change to existing physics, a numerics
change that moves results, or a bug fix that moves defaults (epic T161; owner decisions D1-D7, 2026-11-29 and
2026-12-02, in the tracker's `docs/T161-create-physics-change-workflow/epic.md`). A refactor never moves results
(`CLAUDE.md` → Hard rules) and does not use this workflow, except its coverage check, which every change to Fortran
sources runs (Coverage and dispositions, below; T358).

The rule it enforces: every moved residual block traces back to a declared guard and a declared route, written down
**before** the change is run, and nothing moves that was not predicted. The tool is `tests/yldot/tools/impact.py`
(its module docstring is the reference for every key, class and exit code); the reference guard
(`tests/yldot/tools/check_reference_change.py`) refuses a default-moving PR without its `Impact:` line.

## Kinds of change and who decides (D4, D6)

| Kind | Guard | Declaration lives in | Mode |
|---|---|---|---|
| New physics | new `is<x>on` / `cf<x>` switches, default off, permanent | the spec, `docs/physics_specs/<feature>.md` (committed) | `switch`, then one flip per switch |
| Change to existing physics (another closure, coefficient or form of a model) | a new selector value or switch that keeps the old form selectable | the spec | `switch`, then flips |
| Numerics (differencing, limiters, any method change that moves results) | always a new selector value (`meth*`) or switch | the spec, or the plan (`plan.md` next to the ticket's record) | `switch`, then flips |
| Bug fix that moves defaults | none: the old behaviour is a defect nobody would select (a wrong index, sign, unit, loop bound, or code contradicting its own documented intent) | the RCA or plan (`rca.md` / `plan.md` next to the record) | `diff`, one regeneration |

The author of the spec, RCA or plan proposes the kind with this table; `uedge-reviewer` checks it; the **owner
confirms it** as an Owner entry in the record's Findings and decisions before the declaration is frozen. In doubt
between a bug fix and a change to existing physics, it is a change to existing physics (the old form stays
selectable). Only a bug fix lands without a switch.

## The guard model (D2)

- One switch per **separable** term (a term that can be right while another is wrong): `is<x>on` for on/off,
  `cf<x>` for a multiplier, a new value of an existing selector for an alternative form. Each is an `+input` scalar in
  the matching `.v` group with a units bracket and a `#` description (`CLAUDE.md` → Hard rules;
  `variables-forthon.md`).
- **Default off, bit for bit.** With every new switch at its default, the code reproduces the base exactly: the
  serial old-vs-new bitwise check (`testing.md` → Serial old-vs-new bitwise check) gives `RESULT: AGREE`.
- **Permanent.** The switches stay as user inputs after their defaults are flipped.
- **One switch, one flip, one regeneration.** Defaults move one switch at a time, each in its own PR, so every
  moved reference item belongs to one declared guard.
- A new `+input` switch is a new yldot variant key at once (`physics-workflow.md` → A new switch in the yldot suite).

## The declaration

Fenced ```` ```impact ```` blocks (an opening line ```` ```impact ```` at column 1, `Key: value` lines, a line starting
with a space continues the previous key). A spec or plan with switch guards has one block per guard plus a `Guard:
all` block (required with two or more guards: its Families and blocks cover the union); a bug fix has one `Guard:
diff` block, the only block of its file. Keys (grammar in `impact.py`'s docstring):

- `Guard`: `<pkg>.<name>=<value>` (the value that turns it on), `all`, or `diff`. `Check`: `yldot`, `flag difference`
  or both. `Configs`: `steady`, `timestep`.
- `Families`: every family where the code runs in some judged run (the defaults or a stored variant). Every other
  family is a **negative control**: any block that fires there is unexpected. Find them from the condition the code
  needs (molecules, impurities, geometry, a switch) in each family's `input.py`/`family.toml` and `testing.md` →
  Families; a condition a variant can switch on in another family counts when that variant is judged (its manifest
  class SENSITIVE, EQSET or INERT; a family-level switch such as `bbb.ishymol` is EXCLUDED everywhere).
- `Blocks` (and `Flag blocks` for the flag-difference part): per family `primary <eq[sp]>, …; coupled <eq[sp]>, …`.
  **Primary** = the residuals the term enters; each must fire in the family's base run. **Coupled** = blocks it may
  move, each only with a **residual-level route** named in `Description`: `rscalf` (`bbb/pandf.m:728`,
  `bbb/oderhs.m:537-692`: a change to an ion density residual moves the `up`, `te` and `ti` rows; a change to a gas
  density residual moves that gas species' `tg` row where `tg` is evolved, `yl(iv)*nbg2dot(igsp)`; and depending on
  the family's switches also others: the inertial atoms' density (`isupgon(1)=1`) reaches `ti` through `cftiexclg`
  and `tg[1]`, the gas `ng(,,1)` reaches `ti` through `cngtgx(1)` when `isupgon(1)=0`; read the whole routine for the
  full set; `uedge-gotchas.md` → the rscalf coupling), an intermediate the term writes that another residual reads,
  or a boundary row that reads the changed quantity. A term in one evaluation never couples through the physics the state
  would evolve under: a term in `resee` alone has no coupled block (equipartition couples `te` and `ti` through the
  state, not within one evaluation). Species are Fortran's 1-based `ifld`/`igsp`.
- **Covered family** (T399; owner, 2026-12-07): a family of `Families` where the code runs in some judged run but
  nothing may move (the change only restructures there, or writes the values the old code wrote) is declared with the
  entry `<family>: none` in `Blocks` (in `Flag blocks` when `Check` names only the flag difference), exactly that
  text. `coverage` runs it like every family of `Families` (its runs count, so a statement only it executes needs no
  `Untaken` line); `diff`, `switch` (every guard set) and `regen-check` judge it as a **negative control**: any block
  that fires in any of its runs, parts or configurations, and any manifest item that moves there, is unexpected; it
  has no primary (never missed) and no derived equation-off block. `parse` refuses (exit 1) a covered family with
  blocks in either key, twice in one key, outside `Families`, or named by a per-family `Variant`, `Variant blocks`,
  `Cells`, an `Intermediate` exception or an `Accepted` line of the bare or run/part form (one bare `Variant` id
  skips it); only `regen-check`'s `Accepted: <family>:<item>` form names it, as it may any negative control. A
  declaration still needs a primary block in some family; one that predicts no result anywhere is a `Guard: none`
  block. Under switch guards, a family covered by every guard that lists it stays covered in their
  union; `Guard: all` lists it in its `Families` with its own entry. Example (T107-B2: T110 rewrites the impurity
  core loop, whose rows equal the old ones, and d_c runs it in every run):
  `Blocks: d_mols: primary ni[1]` / ` d_c: none`.
- Labels must be blocks of each family's stored reference. List them (after `fetch_data.py`, below):
  `python -c "import sys; sys.path[:0] = ['tests', 'tests/yldot/tools']; import run_mutations as rm; [print(f, *v['blocks']) for f, v in rm.store_facts(rm.referenced()).items()]"`
  (from the worktree root; e.g. d_mols' atoms are the inertial ion species `ni[2]`, so it has no `ng[1]` block).
- Optional: `Cells` (the cells where a primary block may fail), `Variant` (a base other than the defaults: a stored
  SENSITIVE, EQSET or INERT entry of a full-store family, for code the defaults never run), `Variant blocks` (blocks
  one variant may move besides the family's), `Intermediate` (the first differing residual array expected on the
  defaults; absent: reported, not judged).
- **Equation-off variants** (derived, T359). `--variants all` runs each family's stored per-cell equation-off
  timestep variants (`bbb.fdtnixy`, `fdtupxy`, `fdttexy`, `fdttixy`, `fdtngxy`, `fdttgxy`, `fdtphixy` = 1, in every
  manifest). `add_timestep` (called for the unflagged evaluation only, `bbb/pandf.m:742-745`) scales the physics part
  of that equation's residual by `(1 - fdt…xy)`, so a term in that residual moves its block's flag difference
  (`yldot_J - yldot`) in the matching variant, for every guard set that switches the term on (T267 rehearsal:
  sources in `tg[1]` and `ti[1]` fired the flag difference under `fdttgxy` and `fdttixy`, run switch-all-1, exit 3).
  `impact.py` derives this expectation itself: in a declared family's run of the equation-off variant of
  `bbb.fdtnixy`, `fdtupxy`, `fdttexy`, `fdttixy`, `fdtngxy` or `fdttgxy` (any value; not the family's base run),
  when `Check` names yldot and `Configs` timestep, the timestep flag difference of every declared yldot block of that
  equation, primary and coupled (owner, 2026-12-03), is expected and listed apart as derived (`impact.md` →
  Derived), never a problem and never a miss. Not the base run, and not phi: `add_timestep` touches phi rows only
  with `isbcwdt = 1` (`bbb/pandf.m:496`), and `bbb.fdtphixy` is INERT in every manifest. Probed for the other six
  equations on a build with a term added in both evaluations (T361-B2 probe P1, 1b2becb9): each moves its flag
  difference on every row only in its own off variant, and so do blocks moved through `rscalf`. These need no
  `Flag blocks` or `Variant blocks` entry; any other flag difference (another equation's block, a block not in the
  yldot part, the base run, a declaration without yldot or timestep) is judged by the declaration as before.
- Written after a run, never part of the prediction: `Accepted` (owner acceptances, with the per-family
  `Intermediate` exceptions that go with them, below) and `Untaken` (coverage dispositions, below). `Description`:
  the route of every coupled block, never empty.

**Check it:** from the worktree root, with the stored references installed:

```bash
python tests/yldot/tools/fetch_data.py                        # once per worktree; parse needs every reference file
python tests/yldot/tools/impact.py parse docs/physics_specs/<feature>.md      # exit 0 valid, 1 refused (all listed)
```

`parse` accepts a switch guard only once a `.v` file declares it (`Guard bbb.<name>: no such variable in any .v
file`). Before that (the spec stage), parse a copy with each guard replaced by an existing tagged scalar (e.g.
`bbb.cfrecom`, `bbb.cfgti`): every other refusal is the declaration's. For a bug fix, parse the working copy
`.claude/work/<KEY>/rca.md` (or `plan.md`).

## The order of steps

**Switch kinds** (new physics, changed physics, numerics):

1. **Spec or plan** with Guards and Expected impact (`uedge-physics` → step 5; `plan-feature` for numerics). Kind
   proposed.
2. **Review** (`uedge-reviewer`, spec or plan stage): physics, the kind, every declared block against the code. For a
   numerics change this is the plan-stage loop of `end-to-end-feature`, run by `plan-feature` whatever the tier.
   **Owner confirms the kind** (Decisions entry).
3. **Switches in the `.v`** (default off), then `impact.py parse` on the declaration: exit 0.
4. **Freeze** (below): a record entry with the declaration's blocks, before any `diff`, `switch` or `coverage` run.
5. **Implement** behind the switches (`uedge-implementer`).
6. **Guards-off proof**: `serial_check.py` `RESULT: AGREE` (`validate` step 5); the yldot PR tier passes except
   four tests, all failing on the new switches' absent manifest entries (`validate` step 3):
   `test_manifest_inventory` (`missing: <pkg>.<name>`, in every family), `test_inventory_detects_removed_entry` and
   `test_owner_family_must_be_complete` (the same `missing:` entries), and
   `test_make_references_unit.py::test_manifests_with_data` (the new keys extra in the inventory) (T267 rehearsal).
7. **Impact check**: `python tests/yldot/tools/impact.py switch --declaration docs/physics_specs/<feature>.md
   --variants none --jobs <N> --out <abs dir>` while iterating, `--variants all` (plus `--owner-variants` when
   Families names dnull_imp2, large_dd2c or imp7) for the final run (`validate` step 6). It builds the change in
   `<dir>` (or takes `--python <venv>/bin/python`, a venv built from HEAD on a clean tree), runs the guards off, each
   guard alone, the first k together, then all. `--variants all` includes the per-cell equation-off timestep
   variants, which move a source term's flag difference in every guard set; `impact.py` derives that expectation
   from the declared yldot blocks (The declaration → equation-off variants). Exit 0, or 3: the code is fixed, or the
   owner accepts
   (below). A re-run after an `Accepted` or `Untaken` line is added: the edited declaration is read from the working
   tree, but `--python` and the default `--change HEAD` must name the build's commit. A committed declaration (a
   spec): commit the edit and pass `--change <the sha the venv was built from>` (the edit touches no compiled code),
   or leave `--python` out and let the run build HEAD again. A declaration in the gitignored working folder
   (`.claude/work/<KEY>/rca.md` or `plan.md`, a rehearsal's spec) is never committed: edit it in place and re-run
   with the same `--python` and no `--change`, since HEAD is still the build's commit (T267 rehearsal, run
   switch-all-2).
8. **Coverage check** (the change adds or modifies `.m`, `.F90` or hand-written `.f` sources outside `tests/`):
   `python tests/yldot/tools/impact.py coverage --declaration docs/physics_specs/<feature>.md --variants all --jobs
   <N> --out <abs dir>` (a numerics change declared in its plan: `--declaration .claude/work/<KEY>/plan.md`, and its
   PR carries the blocks, The PR description lines). Exit 0, or 3: an untaken changed statement without a
   disposition (below). Not only for
   result-moving changes: every PR that adds or modifies such a source, a refactor or a bug fix included, carries a
   `Coverage:` line (The PR description lines, below) and runs the `coverage-check` workflow (Coverage and
   dispositions, below; T358).
9. **Review** (`uedge-reviewer`, implementation stage): the reports, the frozen and final text, every `Accepted`
   line, `Intermediate` exception and `Untaken` line.
10. **PR 1** (the switches land, defaults unchanged): the new switches' variants by `make_references.py generate
    --from-commit <sha> <families> --only <pkg>.<name> …` through `regenerate-references.yml`
    (`physics-workflow.md` → A new switch in the yldot suite). `<families>` is every family, not only the declared
    ones: a new `+input` is a variant key of every manifest (`test_manifest_inventory` reports it `missing:` in each,
    23 failures in the T267 rehearsal), and the default list (no family named) leaves out every owner family (a
    family whose manifest names release assets under `families/<family>/`, `manifest.owner_family`; 11 of the 23
    at the time of writing), so name every family explicitly. The new entries are an addition: no `Default results`
    and no `Impact:` line is required. The impact check (7) comes first, so a code fix it forces does not use up a
    release number (releases are never reused).
11. **One flip PR per switch**, in the declared order: the default changed in the `.v`, a full regeneration of the
    families (`regenerate-references.yml`), then `python tests/yldot/tools/impact.py regen-check --declaration
    docs/physics_specs/<feature>.md --guard <pkg>.<name> --before origin/v9-develop --after HEAD --out <abs dir>`
    (`--after` the regenerated commit, or a preview's directory): exit 0. Its `regen.md` digest goes in the PR's
    `Impact:` line; `physics-models.md` gets the new default.

**Bug fix** (`Guard: diff`): RCA with Expected impact (`rca`), review (the plan-stage loop, run by `implement-fix`
§2b whatever the tier) and the owner's kind entry, `parse`, freeze, the fix (`implement-fix`), `impact.py diff
--declaration .claude/work/<KEY>/rca.md --variants all --jobs <N> --out <abs dir>` (it builds the merge base and HEAD
itself), `impact.py coverage` with the same declaration, review, then
the one regeneration and `regen-check --guard diff` in the same PR. The freeze and the `Impact:` line's source need
a ticket record, so a fix from a GitHub issue with no tracker key gets a ticket (the owner files it) before the freeze.
The `Coverage:` line cannot name the record (CI cannot read the tracker): the PR description carries the `Guard:
diff` block itself, the text frozen in the record, and the line names `description` (The PR description lines,
below). A numerics change declared in its plan does the same with its switch blocks (T373).

Run every command from the worktree root, the declaration path relative to it (the tool prints it into its
`Impact:` line), `--out` a new absolute directory, kept outside the worktree so the reviewer can re-check it:
`<uedge-wt>/data/<KEY>/<mode>-<n>/` (`branching.md` → Working documents). Each run prints its line: `Impact:
<declaration> <diff|switch|regen> <guard> exit <code> sha256 <digest of impact.md|regen.md>`, or `coverage:
<declaration> exit <code> sha256 <digest of coverage.md>`. `validate` logs these lines and the directories in the
record's Validation section.

## The freeze

The prediction is fixed before the change is run (principle 1), as a mutation header is drafted before its run.
A branch commit can't hold it (branches are rebased and squash-merged): the freeze is a Findings and decisions entry
in the ticket's record holding the blocks' text and their SHA-256. Write it with a script file (the helper takes the
text as an argument; `CLAUDE.md` → Gotchas, the Bash workaround):

```bash
#!/bin/bash
set -eu
cd <worktree> || exit 1
decl=docs/physics_specs/<feature>.md          # or .claude/work/<KEY>/rca.md, plan.md
blocks="$(sed -n '/^```impact[[:space:]]*$/,/^```[[:space:]]*$/p' "$decl")"
digest="$(printf '%s\n' "$blocks" | shasum -a 256 | cut -c1-64)"
uv run .claude/skills/ticket-page/ticket_page.py --caller <skill> log T<N> "Findings and decisions" \
  "Freeze: impact declaration $decl at $(git rev-parse --short HEAD), blocks sha256 $digest, before any impact run
$blocks"
```

The reviewer recomputes the digest with `sed -n '/^```impact[[:space:]]*$/,/^```[[:space:]]*$/p' <decl> | shasum -a
256`. Before the first run, a corrected declaration is frozen again (a new entry saying what changed and why).

**After the first run the freeze is strict** (owner, 2026-12-03, #352): the declaration changes only by added
`Accepted` lines, with the move each one records (a block to `coupled`, a primary dropped; none for a line naming a
run or part, Exit 3 below) and the per-family
`Intermediate` exceptions that go with them, and by added `Untaken` lines. A miss is fixed in the code or accepted
by the owner (Exit 3, below), never re-declared: no new `Check` part, family (a covered `<family>: none` entry
included), block or `Variant blocks` entry. Any other change is a new prediction fitted to a run, refused by the
reviewer. The T267 rehearsal re-declared `Check` and `Variant blocks` after its `--variants all` run on a stand-in ruling (record T267); that is no precedent.

## Exit 3 and owner acceptance

`impact.py` never widens a declaration. Exit 3 (missed, unexpected, crash, an intermediate flag) goes to the owner,
with the report's table (`impact.md`: family, configuration, defaults or variant, block, largest |diff|/tol, first
differing intermediate, cells) and its Problems, one line per family, kind and problem across runs (the run count,
the worst run and example variant ids; every run's problems in `impact.json`, T377). It has two outcomes, and only
two:

1. **The code is fixed** (the term was wrong, or reached a residual it should not), and the run repeated: the
   declaration is unchanged.
2. **The owner accepts** the result as it is, in one of the forms below, each written after the run.

Re-declaring (another `Check` part, family, block or `Variant blocks` entry) is not an outcome (The freeze, above).
A result in a run, part or configuration the declaration did not name (such as a flag difference in an
equation-off variant outside the derived set) is accepted with the run/part form below (T359), which moves nothing
in the declaration. The owner's forms:

- an unexpected block: `Accepted: <family> <eq[sp]> (<owner>, <YYYY-MM-DD>, <why>)` and the block moved to `coupled`
  with its route in `Description`; a missed primary: the same line and the primary dropped;
- an unexpected block in a run or part the declaration does not name: `Accepted: <family> [<variant id>|defaults]
  [yldot|flag difference] <eq[sp]> (<who, date, why>)`, at least one of the run and the part (T359). In that
  declared family's run and/or part the block may fire, also outside `Check`, `Configs` or the declared blocks, and
  is listed apart as accepted; the declaration's blocks are not widened. `parse` checks the block against the named
  variant's stored blocks (an EQSET variant's layout rows, as for `Variant blocks`, such as `tg[1]` in a
  `bbb.istgon` variant) and otherwise (`defaults`, no run, a variant that stores the default layout) against the
  family's default blocks (T107-B5). It turns an unexpected block into an
  accepted one only: it never passes a missed primary or a `Cells` violation, nor a block in a negative control (a
  covered family included: `parse` refuses a bare or run/part `Accepted` line naming one; a moved manifest item
  there passes by the `<family>:<item>` form below, as in any negative control);
- an intermediate flag (the first differing intermediate on a family's defaults is not the declared one): a
  per-family exception on the `Intermediate` line, `Intermediate: <declared>; <family>: <array or none> (<owner>,
  <YYYY-MM-DD>, <why>)`, one `; <family>: …` per family (`run_mutations.parse_intermediate`; the line is split at
  `; `, so the why contains none). It goes with the `Accepted` line of the block that intermediate moved, when there
  is one (T267: a write to `seic` moved `ti[1]`, `Accepted: d_only_tg ti[1] (…)` with `Intermediate: segc;
  d_only_tg: seic (…)`);
- a moved manifest item for `regen-check`: `Accepted: <family>:<item> (<owner>, <date>, <why>)`;
- a guard with no primary block in any family: `Accepted: unobservable (<owner>, <date>, T<N>)` with a coverage-gap
  ticket filed (the test-suite extension's scope); the guard is then checked by the guards-off proof only. A term
  that only MARGINAL variants reach (never judged) is the same case.

Each acceptance (an `Accepted` line or an `Intermediate` exception) is mirrored by an Owner entry in Findings and
decisions (`Owner: accepted … (<source>)`). An agent never writes either on its own; unattended, it records the
report, the options and its proposal, sets the ticket Escalated (`end-to-end-feature` → Escalation) and stops at the
decision.

## Coverage and dispositions (D7)

`impact.py coverage` repeats the declaration's evaluations on a `--coverage` build (serial, `-O0`, never judged) and
reports every changed Fortran statement (`git diff -U0 -w` of `.m`, `.F90`, `.f`) as executed, or untaken with a
reason: no run executed it (count 0), not compiled in this build, no record, unmapped. Branches are reported, never
gating. An untaken statement passes only with an `Untaken` line in the declaration (any block), written after the
run:

- `Untaken: <path>:<a>[-<b>] unreachable (<reason>; <file>:<line>)`: **no run of this build can execute it, whatever
  the inputs**: not compiled in the serial coverage build (an OpenMP, PETSc or MPI branch; a file outside
  `Makefile.Forthon`), an input combination the code refuses (the cited `xerrab`), a condition the code itself
  excludes (the cited line). The agent writes it; the reviewer checks the cited line.
- `Untaken: <path>:<a>[-<b>] deferred T<N> (<owner>, <YYYY-MM-DD>, <why>)`: some input reaches it, but no judged run
  of the declared families sets that input. A coverage gap: **only the owner** accepts it, with a filed ticket and an
  Owner entry in Findings and decisions (owner, 2026-12-02, the narrow reading: an input-reachable branch is never
  `unreachable`). A statement that a family's judged runs execute without moving anything there is not deferred: the
  family is declared covered, `<family>: none` (The declaration; T399).

A block holds one `Untaken` key (`parse` refuses a second, `key Untaken twice`): each further entry is a continuation
line (a line starting with a space, The declaration), one entry per line (T393). The `<owner>` field of a `deferred`
line holds no comma and no parenthesis (`DEFERRED_RE` in `impact.py`; write `coordinator provisional for the absent
owner`, not `coordinator, provisional`); the `<why>` may hold both.

`parse` refuses a `deferred` line without a ticket and an attribution (exit 1). A line that names a statement some
run executed, or no changed statement, is listed as stale and does not change the exit. Exit 2 is a build or
harness problem (a missing gcov or gcovr, a `.F` whose line count differs from its `.m`, runs that left no counts).
T344's acceptance runs show the cycle (S8, c265f0d0): a statement added in a branch no judged run of the declared
families sets gave exit 3 naming it, and exit 0 once an owner-attributed `deferred` line covered it; a continued
statement whose count gcov puts on its last line was reported executed through it.

**Every Fortran change, not only result-moving ones** (T358). A change that predicts no result (a refactor, a
restructuring, a comment-only edit) declares one `Guard: none` block, the only block of its file, with only
`Families`, `Description` and `Untaken` (`Families: all` = every family with references; owner, 2026-12-03, T358
(c): a refactor is judged on all families). `parse` and `coverage` take it (`diff`, `switch` and `regen-check` refuse
it); `coverage` runs it as a `Guard: diff` block, its `Families` in one pass. A declaration that is not a spec (a
bug fix's `Guard: diff`, a refactor's `Guard: none`, a numerics change's switch blocks in its plan) lives in the PR
description's own ```` ```impact ```` blocks (owner, 2026-12-03, T358 (b)); a physics change's is its spec. Either is
named by the PR's `Coverage:` line (below). A declaration frozen in an RCA or plan goes into the description as the
same text (owner, 2026-12-04, T373: a written rule, no guard change): the frozen blocks with only the `Accepted` and
`Untaken` lines added since (The freeze), i.e. the final text the last coverage run read.

**The coverage check in CI**: `.github/workflows/coverage-check.yml`, on `pull_request` with a path filter on
`**.m`, `**.F90`, `**.f` and the workflow file itself (owner, 2026-12-03, T358 (a)). Job `coverage plan` runs
`impact.py coverage-plan` on the PR description's `Coverage:` line: it writes the declaration it names (the spec
in the PR head, or the description's ```` ```impact ```` blocks), checks it as `parse` does (exit 1) and lists the
shards (one per full-store family of `Families`, the largest first, and one `owner` shard with the sketch-store
families' defaults); no changed Fortran line, no shard. One `coverage (<shard>)` leg per shard builds the PR head
with `--coverage` and runs `impact.py coverage --families <shard's> --variants all` (ubuntu-24.04, timeout 45 min;
an exit 3 there is left to the merge). Job `coverage merge` runs `impact.py coverage-merge` (a statement is
executed when any shard executed it, the `Untaken` lines applied after the merge), puts `coverage.md` in the step
summary and fails on an untaken statement without an `Untaken` line (exit 3) or a leg that did not succeed; it
prints `coverage: <source> exit <code> sha256 <digest>`, the `Coverage:` line's form. The jobs run Python 3.12
(the scratch venv's numpy pin needs it) and install Forthon beside numpy and h5py. It is not a required check (a
path-filtered required check stays pending); the guard's required `Coverage:` line is the required half. Neither the
workflow nor the guard checks that a `deferred` line's owner acceptance exists: the reviewer checks the record's
Owner entry. Details: `testing.md` → CI facts / quirks (the coverage check in CI).

## The PR description lines

A PR that moves stored results (a flip PR, a bug fix's regeneration PR) carries the guard's lines (`CLAUDE.md` →
Hard rules; `testing.md` → Reference guard): `Default results: changed` with every moved `<family>:<id>` or the
families' digest lines, and at least one

```
Impact: docs/physics_specs/<feature>.md regen <pkg>.<name> exit 0 sha256 <digest of regen.md>
```

The source is the spec's path, or for a declaration in an RCA or plan the record's path
`docs/<epic>/T<N>-<slug>/record.md` (it holds the frozen text, with `rca.md`/`plan.md` beside it), in place of the
local path the tool printed. `diff` and `switch` lines may be added beside the `regen` line. The guard checks the
form only; the reviewer checks the digest against the report. A regeneration with no result-moving code change (new
rate files, tolerances) writes `Impact: not applicable <justification>` instead.

The coverage line is not an `Impact:` line. A PR that adds or modifies a `.m`, `.F90` or `.f` outside `tests/`
(any such PR, a refactor included; a deletion has no changed line) needs one line (T358; `testing.md` → Reference
guard → Coverage line)

```
Coverage: <docs/physics_specs/….md | description> exit 0 sha256 <digest of coverage.md>
```

the line `impact.py coverage` or `coverage-merge` prints (`Coverage:` or `coverage:`). The source is the spec's
path (a physics change) or the word `description`: the ```` ```impact ```` blocks of the PR description itself (a
bug fix's `Guard: diff`, a refactor's `Guard: none`; owner, 2026-12-03, T358 (b)), in place of the local path the
tool printed. A tracker record is not a source (CI cannot read it), and there is no not-applicable form: a
comment-only change runs coverage too (no executable changed statement, exit 0). The guard
(`check_reference_change.parse_coverage`) checks presence and form only; the `coverage-check` workflow runs the
check itself.

**A change declared in its `rca.md` or `plan.md`** (a bug fix's `Guard: diff`, a numerics change's switch blocks;
owner, 2026-12-04, T373: a written rule only, no guard change): the PR description carries its ```` ```impact ````
blocks, the same text as frozen in the record plus only the `Accepted` and `Untaken` lines added since (The freeze),
and its `Coverage:` line names `description` in place of the local path the tool printed, with the printed digest
unchanged (`coverage.md`'s first line names the path the run read, so the digest is the local report's, which the
reviewer checks; `coverage-check.yml` prints its own line and compares no digest); its `Impact:` line still names
the record. Nothing checks the copy
mechanically: the reviewer recomputes both digests (`sed -n '/^```impact[[:space:]]*$/,/^```[[:space:]]*$/p' <file>
| shasum -a 256`, on the working copy and on the description saved to a file) and treats a difference as a finding.

## The release-free preview path

Every step before a publish can run without a data release (a rehearsal, a check before the owner's dispatch):

- the `--only` step as a preview in the pinned Linux image (`--platform linux`, the default), without `--release`
  and `--write`: `python tests/yldot/tools/make_references.py generate --from-commit <sha> --no-audit --out <abs
  dir> <families> --only <pkg>.<name> …` (families before `--only`, which takes every following word). Exit 0 means
  the stored defaults are reproduced with the switches off; exit 3, a default moved. Its `references/<family>.json`
  carry no `release` key (only `--write` installs manifests with one). A preview of the declared families alone is
  enough to check the defaults; the real PR 1 names every family (step 10).
- a flip as a full preview of the flipped commit (`--only` left out; the families the declaration names), then
  `impact.py regen-check … --after <abs dir>/references`, which needs no `release` key in the preview's manifests
  (T267 rehearsal: exit 0). Its provenance must match the released manifests' (compiler, flags, base image by
  digest): a Linux-image preview does, a `--platform host` preview names no base image and is refused (exit 1).

## Worked example

Two hypothetical terms in the molecular families, behind `bbb.cfmoldiss` (an electron energy loss to molecular
dissociation, in `resee` only) and `bbb.cfmolion` (molecular ionization: an ion source in `resco(,,1)` and the
molecule loss in `resng(,,2)`). Both run only with `ishymol=1`: d_mols, d_mols_tg and large_dd2c (`bbb.ishymol` is
EXCLUDED in every manifest, so no variant switches it on elsewhere). The spec's Expected impact:

````
```impact
Guard: bbb.cfmoldiss=1
Check: yldot
Configs: steady, timestep
Families: d_mols, d_mols_tg, large_dd2c
Blocks: d_mols: primary te[1]
 d_mols_tg: primary te[1]
 large_dd2c: primary te[1]
Description: the dissociation loss enters resee only, and only where molecules are evolved (ishymol=1, the three
 families). No coupled block: no density residual changes, so rscalf carries nothing into another row.
```

```impact
Guard: bbb.cfmolion=1
Check: yldot
Configs: steady, timestep
Families: d_mols, d_mols_tg, large_dd2c
Blocks: d_mols: primary ni[1], ng[2]; coupled up[1], te[1], ti[1]
 d_mols_tg: primary ni[1], ng[2]; coupled up[1], te[1], ti[1], tg[2]
 large_dd2c: primary ni[1], ng[2]; coupled up[1], te[1], ti[1], tg[2]
Description: the source enters resco(,,1) and the loss resng(,,2): primary ni[1] and ng[2]. Coupled, all through
 rscalf (isflxvar=0, isrscalf=1): up[1] from yldot(ni(,,1)) in nbvdot, te[1] and ti[1] from the ion density
 derivatives; tg[2] from yldot(ng(,,2)) in the families that evolve tg(,,2) (d_mols_tg, large_dd2c).
```

```impact
Guard: all
Check: yldot
Configs: steady, timestep
Families: d_mols, d_mols_tg, large_dd2c
Blocks: d_mols: primary te[1], ni[1], ng[2]; coupled up[1], ti[1]
 d_mols_tg: primary te[1], ni[1], ng[2]; coupled up[1], ti[1], tg[2]
 large_dd2c: primary te[1], ni[1], ng[2]; coupled up[1], ti[1], tg[2]
Description: both guards on; the coupled blocks and their routes are bbb.cfmolion's (rscalf).
```
````

The other 20 families are negative controls. Before the switches exist, `parse` of this text refuses only the two
guards; with them replaced by `bbb.cfrecom` and `bbb.cfgti` it prints "3 block(s) valid", exit 0 (probed at
c265f0d0, T266). Then: the owner confirms "new physics"; the `.v` gets both switches (default 0); `parse` exit 0;
the freeze entry; the code; `serial_check.py` AGREE and the PR tier red only on `missing: bbb.cfmoldiss`,
`bbb.cfmolion`; `impact.py switch` (cfmoldiss alone, cfmolion alone, all). Suppose cfmolion's code also wrote an
intermediate that the potential residual reads: `phi[1]` fires in d_mols outside the declaration, and the report
names `unexpected`, d_mols, the run, `phi[1]`, its largest |diff|/tol and the first differing intermediate, exit 3.
The owner decides: the code is fixed, or the owner accepts (`Accepted: d_mols phi[1] (owner, <date>, <why>)`,
`phi[1]` moved to coupled with that intermediate as its route, an Owner entry). `impact.py coverage` lists, say, a
changed statement in a branch that no judged run of the three families reaches: the owner defers it with a ticket
(`Untaken: … deferred T<N> (owner, …)`); until then the run stays exit 3. After the
implementation review: PR 1 with the `--only` release; then a flip PR for `bbb.cfmoldiss`
with `regen-check --guard bbb.cfmoldiss` exit 0 and `Impact: docs/physics_specs/<feature>.md regen bbb.cfmoldiss exit
0 sha256 <regen.md>`, and later one for `bbb.cfmolion`.
