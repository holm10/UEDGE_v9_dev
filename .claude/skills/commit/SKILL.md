---
name: commit
description: Creates a git commit for the current work with an explicit file list and a repo-style imperative message. Use when work is complete and ready to be committed.
---

# Commit

## Process

1. Inspect the work: `git status`, `git diff HEAD --stat`, `git diff HEAD`.
2. Check the branch and the change class (`.claude/context/branching.md`). After staging (step 3), run
   `uv run .claude/hooks/change_kind.py --staged` and resolve every VIOLATION before committing:
   - protected branch (`main`, `develop`, `v9-main`, `v9-develop`) → stop and create the ticket branch;
   - a working document on any branch (anything in `.claude/work/`, a plan, review report or response, validation
     record, RCA, execution or system review, PRD copy, breakdown, progress log or close-out record, also under the
     old paths `.claude/plans/`, `docs/{prds,specs,reviews,rca}/`) → unstage it. It is never committed: its lasting
     content belongs in the ticket's record (`ticket-page`) or the epic's documents in the tracker. Physics specs
     (`docs/physics_specs/`) are product files and are committed with the physics change;
   - product files on an AI-layer branch (`feature/v9-ai-*`, `v9-agentic`) → unstage them and commit them on their
     ticket branch;
   - AI-layer process files on a ticket branch → if they only keep `CLAUDE.md`/`.claude/context/` accurate about
     code this branch changes, add the trailer `AI-layer: code-facts`. Otherwise unstage them and move them to a
     `feature/v9-ai-<slug>` branch. `--staged` can't see the message, so for `CLAUDE.md`/`.claude/context/` it prints
     a `NOTE:` instead of a VIOLATION; add `--message "<the message>"` to check the trailer before committing.
     The hook reads the trailer from the command text: give the message in the command (`-m`, or `-F -` with a
     here-document as in step 6), never from a file (`-F <file>`); a `--fixup` commit of code-facts adds `-m
     "AI-layer: code-facts"` (T107-B0: `-F <file>` was blocked, the same message inline passed).
   The PreToolUse hook runs the same check on `git commit` and blocks violations, so fix them here instead of
   working around the block. **Never** add the trailer to get a process change through.
3. **Stage explicitly** by path: only files that belong to this change. Never `git add -A` / `git add .`.
   Do not stage `logs/`, build output, generated sources, scratch scripts, large data files unless asked, or
   working documents (`.claude/work/` and the old working paths are gitignored; never `git add -f` them).
   New `.f`/`.c` sources need `git add -f` (gitignored patterns).
4. **Version-compatibility data** (epic T159; `.claude/context/testing.md` → Version-compatibility declarations and
   change-log entries, the one description). When the staged diff changes what a build exposes or defaults to (a
   `.v` default, type, added, removed or renamed variable, a new or deleted Python-callable routine), deletes a
   model or selector value, changes results with no input that restores them (`behaviour-changed`), or changes `src/uedge/compat/data/exclusions.json`, the same change carries its entry in
   `src/uedge/compat/data/changes.json` and the entry's id in `dev.json`'s `entries`; stage both. Write the entry
   with that section's snippet: next id, the kind from its table, `commit` `null`, `source` `T<N>, PR #<n>`. Skeleton of the
   commonest, a default change (values as `dev.json` writes them):

   ```json
   {"id": "C<NNNN>", "kind": "default-changed", "var": "bbb.<name>", "old": <base dev.json value>,
    "new": <new value>, "commit": null, "reason": "<why, one line>", "source": "T<N>, PR #<n>"}
   ```

   Regenerate `dev.json` from the branch's serial build (`python-layer.md` → the `dev.json` bullet) when a default
   or the tracked set changed; without that build, say so in the output (the build check will fail until it is
   done). Note for the pull request description (below) which declaration lines the change needs.
5. Write the message in the repo's style:
   - Subject: imperative, capitalised, no tag prefix, ≤ 72 chars — "Fixes …", "Adds …", "Updates …",
     "Simplifies …" (see `git log --oneline`).
   - Body (if needed): what changed and why, wrapped at ~72 chars. For physics changes, state whether default
     results change and which reference cases move.
   - Don't state in the message a claim the plan marks *assumed* unless execute or a probe confirmed it; leave it out
     or say it is unverified (AIUE-233: a commit stated an *assumed* stale `idxphi` as fact, and the reviewer's probe
     disproved it).
   - Trailer `AI-layer: code-facts` (before the attribution line) only in the case described in step 2.
   - End with the attribution line from the session instructions, if one is given.

```
Fixes X-point padding in OMP RHS chunks

Core-boundary cells next to the X-point cut were skipped when
Nchunks > Nthreads.
```

6. Commit with a heredoc, then show `git log -1 --stat`.

## Output

### What Changed
3–6 sentences: the problem solved and the key files touched.

### AI Layer Changes
Only if files under `.claude/` or `CLAUDE.md` changed: one line per file on what evolved and why, and whether it
was a process change (AI-layer branch) or a code-facts update (ticket branch, trailer).

### Resolution (tracker ticket)
The new commit's sha goes into the Commit / PR line of the ticket's Resolution draft,
`.claude/work/<KEY>/conclusion-T<N>.md` (one per ticket on a batch). This skill posts nothing: the review gate posts
the provisional Resolution at APPROVE and whoever handles the merge the final one, before `status Committed`
(`ticket-page` → `conclude`; T401). Without a draft (a ticket run outside `end-to-end-feature` and `implement-fix`),
say so in the output: the final `conclude` writes it from the record.

## The pull request description (when a PR is opened)

This skill doesn't open PRs, but the description that goes with this branch's PR carries what the working documents
can't keep:
- with a ticket record: a link to the ticket's record (`docs/<epic>/T<N>-<slug>/record.md` in the tracker), the
  criteria not independently verified, and which default results changed (`CLAUDE.md` → Hard rules);
- the reference guard's declaration lines the change needs (`CLAUDE.md` → Hard rules; `validate` step 3 prints its
  `required:` line), among them, for any change that adds or modifies a `.m`, `.F90` or `.f` outside `tests/` (a
  refactor included, T358), the `Coverage:` line of the last `impact.py coverage` run, its source the spec's path or
  `description`; with `description`, the PR description carries the ```` ```impact ```` blocks themselves (`Guard:
  diff`, `Guard: none`, or a numerics plan's switch blocks), for a declaration frozen in an RCA or plan the frozen
  text plus only the `Accepted` and `Untaken` lines added since (T373; `.claude/context/physics-change.md` → The PR
  description lines);
- the two version-compatibility lines (`testing.md` → Version-compatibility declarations and change-log entries;
  the data check reads them): `Models removed: none` (or the ids of the new `model-removed` entries) for any change
  to a `*.m`, `*.F90`, `*.f`, `*.v` or `src/uedge/*.py` file, and `Compat criteria: changed <justification>` for a
  change to any file that section's `Compat criteria` bullet names (the data check's rule (g), `CRITERIA_PATHS` in
  `tools/compat/check_defaults.py`: the snapshot and schema code, `exclusions.json`, the build check's script, test
  and workflow, the data check and its workflow; `Compat criteria: unchanged` otherwise). List the new change-log entries (id, kind, subject) beside
  them, and fill `PR #<n>` in their `source` once the number exists;
- **on a batch** `T<E>-B<k>` (`branching.md` → Batched PRs): a table of its tickets (ticket, commit, the
  `<family>:<id>` entries it moves, record path), since the squash merge keeps only the PR; the guard reads the union
  of the moved entries under `Default results: changed`;
- **without a ticket record** (no tracker key, `--no-tracker`, physics without a ticket): also the review summary, i.e.
  each round's verdict, counts, one line per finding and the response, and the validate report block, since nothing
  else keeps them once the worktree is removed (`.claude/context/branching.md`).
