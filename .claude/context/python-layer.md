# Python layer (`src/uedge/`)

## Conventions observed

- Access Fortran state through package objects: `from uedge import bbb, com` (`src/uedge/hdf5.py:2`).
  Generic var lookup uses Forthon: `from Forthon import package, packageobject` (`src/uedge/hdf5.py:11`).
- Classes are `Ue<Thing>` (`UeRun`, `src/uedge/rundt.py:17`; `UeBalance`, `src/uedge/balance.py:5`) with a thin
  function wrapper (`rundt(**kwargs)`, `src/uedge/rundt.py:1317`; `checkbal()`, `src/uedge/balance.py:2151`).
- User messages via `print`; failures via `raise Exception("...")` (`src/uedge/hdf5.py:27,70`). No logging module.
- Imports frequently local to functions (heavy optional deps like matplotlib/scipy are in the `ueplot` extra,
  `pyproject.toml` `[project.optional-dependencies]`).
- Version is single-sourced from `src/uedge/VERSION` (`pyproject.toml` `[tool.setuptools.dynamic]`,
  `src/uedge/__init__.py:55-57`).
- No type hints, no formatter. Match the surrounding file.

## Save/restore

`hdf5_save(file, varlist=[...])` / `hdf5_restore(file)` (`src/uedge/hdf5.py:82,14`) handle three formats:
flat old-style, UETOOLS-style, and `uedge.hdf5` groups. Restored values land in the `*s` arrays (`nis`, `tes`, …).

**Provenance group** (T258, owner decision D11, `src/uedge/compat/provenance.py`): every `hdf5_save` writes a
top-level `provenance` group next to `bbb` (`write_provenance(hf)` before `hf.close()`) that names the build and the
change log, not the inputs (the full input set and a rebuild are UETOOLS's, #376). Attributes: `schema`, `uedge_ver`,
`changes_version` (last change-log id) and `changes_sha256`, `entries` (the installed `dev.json`'s list); and only when
`_build_info.json` exists next to the package, its `git_sha`, `git_branch`, `git_commit_date_iso`, `git_dirty` (each
as written at build time, left out when the record holds null) and `build_options` (its `options`). Without the record
(an editable install) none of these: no git lookup, no placeholder. `files/<role>`: each external input file the
settings select, as the Fortran reader opens it: the grid (`gengrid = 0`, or `mhdgeo` outside -2..2 without
`manualgrid`; an hdf5 gridue with `isgriduehdf5`), the EFIT files (`mhdgeo = 1`, `gengrid = 1`, `flx.mdsefit = 0`),
the `aphread` file of `com.istabon` through `findFile` (`aphdir`, `data_directory`, the cwd; the bare name unless
`aph.isaphdir = 1`), the `readmc` tables `apidir/<name>` (`com.hdfilename` for `istabon = 16`, `com.mcfilename` for
`ismctab = 2` with `isimpon` 4..7 and impurity species), `api.inelrad` (`isimpon = 3`) or `api.inelmc` (`isimpon`
4..7, `ismctab = 1`), `com.coronalimpfname` (`isimpon` 2 or 7), CRUMPET (`ishymol = 1`, `ismolcrm` not 0;
`crmdir`, then `aphdir`). `newaph`/`newapi` are not read: they decide whether a run re-reads, not which file its
tables came from. Each entry: `name` (base name, never a directory or path), `var`, `found`, and when found `size`,
`sha256` (cached per process by resolved path, size and mtime) and `header`: one line as written, at most 120
characters (the kept `aph.labelht` or `com.labelrt(i)`, else the reader's line: line 2 after one column for
ADPAK/STRAHL/b2frates, the first line for the `ehr*`/`thin`/`thick*` files, CRUMPET, EFIT and Post files; the grid's
runid, the last line of a text gridue unless it is numbers (a blank runid), or `grid/com/runid` of an hdf5 one); none
for formats that start with numbers (`eh.dat`, `atmc.dat`, `nwfits`, `inelmc`) or the `inelrad`
namelist. A file not found: `name` (its base name, `""` for a blank name), `var`, `found = False`. A failure never blocks the save: `hdf5_save` prints `provenance not written` and removes a partial
group. `read_provenance(file)` returns `{attrs, files}` (`entries` and `build_options` decoded), or `None` for a save
without the group. `hdf5_restore` reads only `bbb`/`restore/bbb`; `hdf5_restore_dump` skips the top-level
`provenance` group. `uedge.cite()` (`src/uedge/_provenance.py`) follows the same rule: git and build fields only from
the record.

## Solvers: time-dependent and continuation (`rundt.py`)

Advance, relax or move a state with these, never with a hand-written loop of `bbb.exmain()` calls (owner, 2026-11-28,
T21: such a loop took about 45 min for four steps of about 1e-8 s on a neq 29820 case, since every `exmain` redid the
setup, the Jacobian and the preconditioner, every step restarted at the first `dtreal`, and each step solved to
`ftol` 1e-8).

- **Time-dependent:** `UeRun().converge(dtreal=2e-9, t_stop=100, ftol_min=1e-9, itermx=7, ftol=1e-5, mult_dt=3.4,
  numrevjmax=2, numfwdjmax=1, ...)` (`src/uedge/rundt.py:423`), or `rundt(**kwargs)` (`src/uedge/rundt.py:1317`). Each outer loop
  multiplies `dtreal` by `mult_dt` (by 3 after a cut, `src/uedge/rundt.py:687`) and a failed step divides it by `3*mult_dt` (`src/uedge/rundt.py:783`),
  the next loop then retrying at a third of the failed step; it keeps the Jacobian
  until `numrevjmax`/`numfwdjmax` step changes, and stops when the accumulated plasma time `bbb.dt_tot` reaches
  `t_stop` or the L2 norm of `sfscal*yldot` drops below `ftol_min` (`issuccess`, `src/uedge/rundt.py:558-584`); below `dt_kill` it gives
  up (`src/uedge/rundt.py:586`). To relax a state for a given plasma time, set `t_stop`.
- **isoutwall = 1** (wall-code export, T464-18 step 7): on success `converge` (and `continuation_solve` at its target)
  calls `UeRun.outwallflux` (`src/uedge/rundt.py:380`), which runs `uedge.balance.export_outwallflux()`: pandf at the
  converged state, `UeBalance().outwallflux()`, the arrays written into `bbb.ue_*` (kept as `self.outwall`; not with
  MPI, `ismpion = 1`, as the Fortran; a failed export is printed, not raised). The
  Fortran call in `exmain` is gone: a script that runs `bbb.exmain()` itself calls `export_outwallflux()`.
- **Continuation:** `UeRun().continuation_solve(var, target, index=None, ...)` (`src/uedge/rundt.py:796`) steps an input variable (a name,
  or a nested dict of several with their targets and indices) towards its target in growing deltas of steady solves,
  and falls back to a time-dependent solve (`dtreal`, `converge`'s kwargs) when the steps stall.
- Both write save files (`savedir`, `savefname`; `converge` defaults to `../solutions` and falls back to `.` when that
  directory does not exist, `src/uedge/rundt.py:508-511`); pass a path inside the run's working folder.

## Version-compatibility data (`compat/`, epic T159)

- **Tracked set** = every variable the ten packages expose (`com`, `aph`, `api`, `flx`, `grd`, `bbb`, `svr`, `ppp`,
  `wdf`, `ncl`; `schema.PACKAGES`) minus the excluded classes of `src/uedge/compat/data/exclusions.json`:
  `derived`, `import-set`, `output`, `run-state`, `state`, `workspace`. A name it does not list is tracked, so a new
  `.v` variable shows in `dev.json` by itself. Tracked variables may carry rules: `derived_when` (a part derived in
  setup under a condition, from the roots `allocate`/`ueinit`) and `run_state_when` (rewritten during a run, conditions
  relative to `pandf`). An excluded name that only old builds expose carries `tags`: the UEDGE version strings
  (`bbb.uedge_ver`, such as `8.1.0-beta.0`) it was found in, not git tag names. The classification is the owner-reviewed one of T253 (its record, Q1-Q9), written by T254
  from the spike's draft (`../uedge-wt/data/T159/probes/make_exclusions.py`); a change to it needs a `reclassified`
  change-log entry (epic §7.4, from T261).
- **Snapshot** (`snapshot.py`): static variables read right after `import uedge`, dynamic arrays after the reference
  allocation (`snapshot.REF`: slab, `gengrid = 1`, nx 6, ny 2, one ion, one gas, then `bbb.allocate()`), plus each
  package's routines (`getfunctions()` minus the Forthon methods common to all packages). The dump always runs in a
  fresh child (`-I`, `HOME` and cwd in a new temp dir, so no `.uedgerc.py`; `urlopen` stubbed so the PyPI check at
  import fails at once). `take(out, python=..., tag=..., commit=..., entries=..., build=...)` dumps another build's
  interpreter too: the child needs only that build's `uedge` and numpy and runs `snapshot.py` by path (B3's history
  tool). Two dumps of one build are byte-identical (`schema.dumps`, sorted keys, one variable per line).
- **`dev.json`** (`data/snapshots/`) is the tip's snapshot: no tag, commit or version (epic §6), `entries` the
  change-log ids of the tip's history. Regenerate from the repository root with the tree's own code and data (run by
  path, the parent imports no `uedge`): `python src/uedge/compat/snapshot.py --out
  src/uedge/compat/data/snapshots/dev.json --entries-from src/uedge/compat/data/snapshots/dev.json`. The committed one
  came from the serial Linux build in the local `yldot-linux:24.04` image (T254, regenerated by T255 with the extended
  `exclusions.json`; T291 re-dumped it on macOS for nine new workspace names: its variables equal the image's, T253
  finding F4, and its `build`, `platform` and `versions` metadata are the macOS build's); the build check (T262, `testing.md` → CI facts) compares only `variables` and `packages`
  (`schema.COMPARED_KEYS`), the rest is metadata of the dumping build. Its local form, from the repository root in a
  venv with the branch's build: `python -I tests/compat/build_check.py compare` (exit 0 equal, 1 a difference, each
  printed with the variable, the field and both values).
- **Tag snapshots** (`data/snapshots/<tag>.json`, T255; their values are frozen, their `entries` are the seed's):
  the 20 v8/v9 release tags of epic §7.1 (`8.0.0rc1` …
  `v9.0.0-beta.1`; the file stem is the git tag name, `uedge_version` the build's own string, which several tags share).
  `tools/compat/build_history.py` (host: git, docker, Python ≥ 3.8; run from the repository root) builds each tag from
  `git archive` in a fresh `yldot-linux:24.04` container, serial (`--serial` only where the tag's `setup.py` has it;
  older tags build serial by default), with the image's Forthon/numpy/setuptools pinned into a venv per tag, then
  dumps it with this tree's `snapshot.take(python=<the tag's venv>, tag, commit, build={...})`: `build` records the
  image id, gfortran version, recipe and the serial evidence (`gomp_symbols` 0 in the extension). `--work DIR`
  (outside the tree) keeps the venvs, logs and `names.json` (every name a build exposes); `--dump-only` re-dumps the
  kept builds after `exclusions.json` changes; `--tags T --out-dir '' --compare src/uedge/compat/data/snapshots`
  rebuilds a tag elsewhere and byte-compares it. A tag that does not build is reported `build-failed` and the run goes
  on. Names only old builds expose are tracked unless T255 excluded them (`bbb.tend` workspace, renamed
  `bbb.tendoned`; `bbb.runid` output), with the `tags` of every build exposing them; `tests/compat/test_history.py`.
  **After a change to `exclusions.json`** (a `reclassified` entry, epic §7.4) all 20 tag snapshots are re-dumped
  (owner, T256, review I1-m3): `test_history.py` keeps requiring each snapshot's `exclusions_sha256` to equal the
  committed file's, so the change fails all 20 tag tests until then. `--dump-only` needs the kept `--work` builds;
  without them, the tags are rebuilt.
- **Release step** (epic §7.4, T262; no CI runs it; rehearsed on a throwaway local tag, T262's record): a release
  tag gets its snapshot in a pull request after the tag is pushed (a committed file cannot hold its own commit), from
  the repository root of a ticket worktree off `v9-develop` with its serial build installed, git holding the tag, and
  the `yldot-linux:24.04` image present. **A v9-line tag T** (an ancestor of `v9-develop`, whose `dev.json` the build
  check kept equal to its build): (1) add T to the three tag lists, `TAGS` in `tools/compat/build_history.py`,
  `tests/compat/test_history.py` and `tests/compat/test_changes.py` (the first two are compared; the test names keep
  "20" and "21"), and update the two tests that pin the newest snapshot: `test_changes.py`'s parent of `dev`
  (`["v9.0.0-beta.1"]` → `[T]`) and `test_restore.py`'s `test_save_round_trip_child` (a save of the tip resolves
  `as dev)` → `as T)`: T's list equals `dev.json`'s, and `restore.snapshot_from_entries` prefers a tag to `dev`); (2) build and
  dump it: `python3 tools/compat/build_history.py --work ../uedge-wt/data/<KEY>/history --tags T` (168 s on an Apple
  M-series host in T262's rehearsal; writes `snapshots/<tag>.json` with `entries` `[]`, the tag having no
  committed snapshot yet); (3) freeze `dev.json`'s list: set the new snapshot's `entries` to those of `git show
  T:src/uedge/compat/data/snapshots/dev.json` and write it with `schema.dumps`; (4) check the freeze: `git show
  T:src/uedge/compat/data/snapshots/dev.json > <scratch>/dev-T.json`, then `python -I tests/compat/build_check.py
  compare --built src/uedge/compat/data/snapshots/<tag>.json --dev <scratch>/dev-T.json` (exit 0: the tag's build
  equals its `dev.json`; after an `exclusions.json` change since T the difference is the reclassified names only);
  **commit** steps (1)-(4), so that `HEAD` (the `dev` node) descends from T: with `HEAD` still at T's commit (nothing
  merged since the tag) the next step makes the cycle `dev -> T -> dev`; (5) add T to the `graph` of `changes.json`:
  `seed_changes.tag_graph(sorted(<the graph's nodes> + [T]))` (git ancestry, `dev` = `HEAD`), which changes only T's
  node (its maximal ancestor tags) and `dev`'s parents (now `[T]`), written with `schema.dumps`; (6) reinstall the
  branch's build (the restore and provenance tests read the installed data) and run `pytest tests/compat`; the data
  check (`validate` step 3b) requires nothing. No change-log entry is needed and `seed_changes.py` is not rerun (its
  `--check` drifts once a pull request adds an entry, Change log below). **A v8-line tag** (no compat data on that
  line, no CI): steps (1), (2) and (5) as above (the two pinned tests stay), then the entries of the new edge
  by hand: for each difference that `seed_changes.diffs(<parent snapshot>, <the new snapshot>)` lists, an entry of
  its kind (`testing.md` → Version-compatibility declarations; `commit` from `git log` of the `.v` line), its id
  appended to the new snapshot's `entries` (the parent's list plus the new ids) and not to `dev.json`'s: the data
  check's (h) accepts an id that a tag snapshot the pull request adds lists. Then step (6). (Only the v9-line path
  was rehearsed.)
- **Change log** (`src/uedge/compat/data/changes.json`, T256): entries `C<NNNN>` of the kinds of epic §7.2 (`schema.CHANGE_KINDS`;
  optional `commit`, 40 hex or `null`, and `neutral_status` `presumed`/`non-neutral`/`unknown` on an added variable;
  a non-neutral one also has its `default` at the snapshot, its `neutral` being the value that keeps the old behaviour)
  and the `graph` of the 21 snapshots (`{snapshot: [maximal ancestor snapshots]}` by git ancestry of the tag commits,
  `dev` = `HEAD`; two lines, merged at `v8.1.2-patch.0` and `v9.0.0-beta.1`). `tools/compat/seed_changes.py` (host
  Python, git with the tags) seeds it: along each edge A -> B every difference of the tracked variables (added,
  removed, type, value or `unreadable`) and of the routines is an entry unless an entry already in B's history and not
  in A's names it with B's end state (the other parent's line); group and attribute changes make none. Annotation from
  git: the commit whose `.v` declaration line of the name changed in A..B (earliest for an addition, latest
  otherwise), else the package's first build for a package A lacks (`ncl` before 8.0.0rc3), else the only commit in
  A..B whose changed `.m`/Python lines name it, else `reason` `"unknown"`; removed routines are grouped into `model-removed` entries by that commit. **Membership,
  one entry per change** (owner, T256 review I1-M1): an entry belongs to every snapshot whose git history
  (`git rev-list` of the tag commit, `HEAD` for `dev`) holds its commit, so a commit both lines contain (out of
  `v8.0.6-beta.2`) is one entry, found on one edge and reused on the other line's; an entry without a commit belongs
  to the snapshot it was found in and every descendant. Each snapshot's `entries` lists those ids. Every entry's
  commit is in `HEAD`'s history (not every commit of `v8.1.2-patch.0` is), so `dev.json` holds every entry today. A change
  that a later commit undid before the next snapshot shows on no edge, though both commits are in that snapshot's
  history: a second pass compares every pair of snapshots and gives such an undoing its own entry (40f8c8fc, which
  moved `coronalimpfname` back from `api` to `com`); `pair_coverage()` checks that every difference between any two
  snapshots is explained by an entry in exactly one of their lists (the restore's symmetric difference, epic §6).
  The converse does not hold: a symmetric difference can hold entries that cancel, whose subject is equal in T and R
  (an addition and its later removal, `cfvgpgx`/`cfvgpgy`, `override`; the six `coronalimpfname`/`coronalimppath`
  entries between `v8.1.2-beta.0` and `dev`), and a history can hold a tombstone of a name that is live again
  (C0182 `com.coronalimpfname`, re-added by C0240). So the restore engine (T257) takes what differs from the two
  snapshots and the entries only to explain it, and the data check (T261) reads "a tombstoned name reappears" from
  the latest entry per name. A removal's `last_tags` are the last snapshots that had the name: every snapshot that
  holds it and lacks the entry, and is the parent of an edge on which it disappears or the latest such snapshot of
  its line (a leaf such as `v8.1.2-patch.0` included). A pull request that adds an entry
  for its own change appends its id to `dev.json`'s `entries`, with `commit` `null` until a later change fills it
  (the squash commit does not exist before merge). The change log's version is its last id plus the file's sha256.
  The `CURATED` table sets what the seed cannot: the owner's answers to the unknown list (`selected_by` `[]` for
  `bbb.rundt` and `bbb.pandf1`), the history's evidence against a presumed-neutral addition (`bbb.ismolcrm`), and the
  `behaviour-changed` entries (results changed with no input to restore them; no snapshot difference shows them),
  keyed by commit and appended after the seeded entries with `summary` and the pull request's `Default results:
  changed` declaration in `yldot`: every commit of the history whose declaration covers a change to UEDGE, plus
  ee8ff04f (AIUE-254), 174ce097's albedo coupling and the non-default changes of #6, #12 and #30 (AIUE-110, -116,
  -141; their `yldot` is the pull request's own Default results section) (owner, T256; the search and what it left
  out are in T256's record).
  `--check` recomputes and compares (exit 1 on drift; it reseeds the `dev` edge from `HEAD`, so it holds only for the
  seed: after the first entry a pull request adds by hand, or a new tag, it reports drift and is no longer a check);
  `--unknown` lists the unknown fields;
  `seed_changes.coverage()` is the git-free check of `tests/compat/test_changes.py`. The
  former per-version defaults file is gone (T256): its `oldseec` (type-changed, then default-changed) and
  `isoldalbarea` (default-changed) are entries.
- **Restore engine** (`src/uedge/compat/restore.py`, T257; exported by `uedge.compat`): `restore_version(target,
  apply=True, quiet=False)` before the deck, `finish_restore(quiet=False)` after the deck's `bbb.allocate()` (it calls
  `allocate` itself first, so a deck without one works too; call it before reading a saved state), and
  `check_settings()` from any deck; each prints and returns a `Report` (`set`, `pending`, `deck`, `neutral`,
  `routines_added`, `warnings`, `info`, `unaccounted`, `unused`, `untracked_reclassified` (`reclassified` entries, such as C0251-C0253, whose variable neither snapshot tracks: not in `unused`, not in its count; T379), `messages`; `apply=False` plans only). Every line
  starts `UEDGE-COMPAT`, then the explaining entry ids (header, count and unaccounted lines have none); model-removed
  warnings come first after the report's header line, presumed-neutral additions as one count.
  - **T and R.** R is the installed `dev.json` (the build check keeps it equal to the build), T a tag's snapshot (the
    file stem, with or without a leading `v`; else an Exception listing the known tags) or a save (owner D11): the
    shipped snapshot whose `entries` equal the save's `provenance` list (several tags can share a list, and so equal
    values; the save's `uedge_ver` picks), else the nearest snapshot whose list holds it with its extra entries undone
    in reverse id order (`snapshot_from_entries`). A save without the group, with ids this change log lacks, or held by
    no snapshot raises, saying to name the version.
  - **Kinds from the snapshots, entries only explain** (above): per tracked name, a value that differs is set
    (converted when lossless: integer to real, an integral real to integer, a uniform value to another shape; else
    warned and left); a name only R has takes its latest `added` entry's `neutral` (presumed: counted, set only where R's
    default differs; `non-neutral`/`unknown`: set and warned, e.g. `bbb.ismolcrm` C0207); a name only T has is
    information when T's value equals the tombstone's `neutral_then`, else warned with its `last_tags`. Routines the
    same way. A difference no entry of the symmetric difference names is unaccounted (none for the 20 tags);
    `behaviour-changed` entries there are listed once.
  - **model-removed**: one warning per entry whose `selected_by` holds for T's snapshot values or the case's current
    values (`[]`: information; `"unknown"`: warned); an `equivalent` entry in R's history that `replaces` it applies its
    `settings` (`{name: value}` or a list of `pkg.name = literal`) instead. **`selected_by` grammar**: `pkg.name OP
    literal` or `pkg.name[i] OP literal` (Python 0-based index), OP `==`, `!=`, `<`, `<=`, `>`, `>=` (a single `=`
    reads as `==`), literal a number or a quoted string; an array without an index matches when any element does;
    parsed with `ast`, never `eval` (`parse_selector`). `check_settings` warns for every model-removed entry in R's
    history that the current settings select; `finish_restore` runs it and skips entries phase 1 warned.
  - **Phase 2**, per pending dynamic array, elementwise (the epic 11 oracle): elements still at R's default take T's
    value, the others are "set by deck"; a part named by a `derived_when` rule is left to setup when its condition
    holds or cannot be evaluated in the case, or, for an `allocate`-path rule, held or cannot be evaluated at T's or
    R's reference allocation (the snapshot holds a derived value there, not a default: the per-cell wall arrays at
    `ispfbcvsix = iswobcvsix = 0`) (`derived_in_setup`). Conditions are the Fortran text translated and evaluated with
    `ast` over live scalars (array elements, loop indices and locals cannot be evaluated); parts map to numpy through
    the lower bounds of Forthon's `listvar` Dimension line. A non-uniform default at dimensions other than the
    snapshot's is warned and left. `allocate` runs again when anything was set.
  - Tests: `tests/compat/test_restore.py` (planning and rules, no build; a save round trip in a child) and
    `test_restore_deck.py`: epic 11's real-deck criterion for each tag on d_only (children through
    `tests/compat/restore_child.py`: engine, the engine-free oracle S_T, S_R; every readable variable compared), and a
    synthetic slab case for phase 2. `tests/compat/measure_cross_version.py` (T259, measurement only: owner D11) is
    not a test: it evaluates one family's yldot at its reference state in an old tag's own build, the tip, and the
    tip after `restore_version(<tag>)`, and prints the per-block differences with the behaviour-changed entries.
- `import uedge.compat` (and `python -m uedge.compat.snapshot`) runs `src/uedge/__init__.py` first: the Fortran packages,
  `.uedgerc.py`, the PyPI check. Code that must not, such as a base-run data check or a test without a build, loads
  `schema.py` (stdlib only), `snapshot.py` and `restore.py` by path, as `tests/compat/conftest.py` and
  `tests/compat/test_restore.py` do.

## Packaging

`pyproject.toml` maps `uedge` → `src/uedge` (with the subpackage `uedge.compat`), `uedge.rates` → `rates/`,
`uedge.rates.aph` → `rates/aph/`; package data `*.dat`, which installs the CRUMPET files (`aph.crmdir` points at them,
`_set_crmdir` in `__init__.py`), and `*.json` of `uedge.compat.data` and `uedge.compat.data.snapshots`. A data
directory is listed in `packages` like a package (as `rates/aph` is), else setuptools warns "Package would be ignored"
(T254, build log). `tests/compat/test_snapshot.py` checks the installed RECORD. CLI scripts: `pyscripts/pdb2hdf5`, `bas2py`, `hdf52pdb`.
