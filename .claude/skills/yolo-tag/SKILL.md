---
name: yolo-tag
description: Makes a yolo/* tag of the YOLO line (tracker epic T455 F1) — ports any guarded PR merged since the last port, builds serial and OpenMP with the smoke test, runs the F5 convergence comparison against the previous tag and the F6 balance, F7 Jacobian and F8 instability diagnostics as far as their tools exist, the drift check and the Success-criteria data check, writes the tags.md entry, creates the annotated tag (message = the entry's first line), pushes it and yolo/main to the holm10 fork, and posts the F12 milestone comment on T455. Replaces validate on the YOLO line. --dry-run lists the steps and runs nothing.
argument-hint: "yolo/v<X.Y>-<name> [--prev <tag>] [--dry-run]"
---

# yolo-tag: build, compare, diagnose, tag, record

`$ARGUMENTS`: the tag (planned names in `docs/T455-create-a-yolo-branch/yolo/tags.md` → Planned), optionally
`--prev <tag>` (default: the newest `yolo/v*` tag merged into `yolo/main`) and `--dry-run`.

## --dry-run

```bash
uv run .claude/skills/yolo-tag/yolo_tag.py plan <tag> [--prev <tag>]
```

prints the numbered steps below with their exact commands, and lists the tools/yolo/ diagnostics that do not exist
yet as skipped. Report that list and stop: nothing is built, tagged, pushed, written or posted.

## Steps

Run them in order from the YOLO worktree on `yolo/main`. A ❌ stops the tag: fix it in a `tag-prep` commit
(`Yolo-Ticket: none, tag-prep <tag>` or the ticket it belongs to) and start again at step 1.

1. **Preflight** — `uv run .claude/skills/yolo-tag/yolo_tag.py preflight <tag>`: HEAD is `yolo/main`, the worktree
   is clean, `yolo/main` descends from `c0e92311` and has no `.github/` (a push would start workflows), the tag is
   new locally and on `origin`, and every commit since the base has a `Yolo-Ticket:` trailer.
2. **Ports (F3)** — `git fetch origin v9-develop`; every PR merged since the last one in the Ports table is ported
   (`yolo-port`) or recorded `skip` with its reason (for example: the YOLO line fixed it differently). Add new
   PRs to the Ports table with `yolo-record` before porting them.
3. **Builds** — `.claude/skills/yolo-setup/build.sh serial` and `.claude/skills/yolo-setup/build.sh omp`, each
   with its smoke test. Run both in the background; note platform and compiler (`gfortran --version | head -1`).
4. **F5 convergence comparison** (tools/yolo/reconverge.py, T463) — reconverge each registry case
   (`python3 tools/yolo/cases.py`; the owner's case when it is ready, else the stand-in) from the previous tag's state
   in the previous tag's venv (A) and in this build (B): `reconverge.py compare … --label-a <prev> --label-b <tag>`,
   outputs under `../uedge-wt/data/T455/<tag name>/`. The previous tag's venv is built from a detached worktree of
   that tag (`git worktree add --detach ../uedge-wt/yolo-<prev name> <prev>`, then its own build with
   `--python`); keep it for the next comparison. Record per case: route, iterations, wall time, final fnrm,
   profile differences at the outer midplane and both plates, integrals. For `yolo/v0.1-ailayer` and other tags
   without product changes since the previous one, `reconverge.py self` on the stand-in is enough (zero difference,
   Newton route).
5. **F6 balance (tools/yolo/balance.py, T464), F7 Jacobian check (tools/yolo/jaccheck.py, T465), F8 instability
   scan (tools/yolo/stability.py, T466)** — each only if the tool exists at HEAD (`yolo_tag.py plan` says which);
   run it as its `--help` describes on the four named cases, outputs next to step 4's. A missing tool is written
   in the entry as "not yet (T46x)".
6. **Drift check** — `uv run .claude/hooks/check_context_refs.py` exits 0.
7. **Data check** — `uv run .claude/skills/yolo-tag/yolo_tag.py datacheck`: the Success-criteria diff
   (`git diff --name-only c0e92311 yolo/main -- rates/ '*.dat' '*.h5' '*.hdf5' '*gridue*' '*.pdb'`) lists only files
   that a findings file names as synthetic or owner-approved.
8. **tags.md entry** — write it in the format of `tags.md` → Entry format to
   `.claude/work/<tag name>/tags-entry.md` (heading `## <tag>  (YYYY-MM-DD)`, then the one-line message, then
   Commit, Contents from `status.md`, Ports, Comparison, Balance, Jacobian and instability, Builds; times in Pacific
   local time). Publish it: `uv run .claude/skills/yolo-record/yolo_record.py tag --file <it>` (prints the tag
   message).
9. **Tag** — `git tag -a <tag> -m "<the tag message>" yolo/main`.
10. **Push** — `git push origin yolo/main`, then `git push origin <tag>` (the holm10 fork; never a force-push, never
    another branch). Then `gh run list -R holm10/UEDGE_v9_dev --limit 1000 --json headBranch --jq
    '[.[]|select(.headBranch|startswith("yolo"))]|length'` prints 0.
11. **Milestone comment (F12)** on T455: the tag, its commit, one line per check (✅/❌ or "not yet"), the
    comparison's one-line result; `uv run .claude/skills/yolo-record/yolo_record.py comment T455 --file <it>` (it
    adds the links to `status.md` and `tags.md` and logs the comment in `ledger.md`). When the tag closes a wave or a
    T455 sub-issue, say so in the same comment.
12. **Ledger** — the `tag-prep` commits, if any, as `ledger commits` rows.

## Report

Per step ✅/❌/skipped with the output's key line (build log line, smoke-test version, comparison route and fnrm,
drift check exit, data check), the tag sha, the push result, the tracker commits and the comment URL. A failure is
reported verbatim.
