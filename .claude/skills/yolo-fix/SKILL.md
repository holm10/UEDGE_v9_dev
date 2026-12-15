---
name: yolo-fix
description: Takes one ticket on the YOLO line (tracker epic T455) — a guarded tracker issue from status.md (a wave unit) or a YOLO ticket — through research (read-only research agents, code and literature), the fix, the build, a convergence check with tools/yolo/reconverge.py, one commit on yolo/main with the Yolo-Ticket, Checked and attribution trailers, and the record (status row, findings, choices, lessons, an F12 comment where the rule allows). One uedge-reviewer pass in YOLO mode for changes to the pandf tree, the Jacobian or a .v file. Replaces rca/plan-feature → execute/implement-fix → commit on the YOLO line. --dry-run stops before the commit with the message and trailers drafted.
argument-hint: "T<N> [--dry-run]"
---

# yolo-fix: one ticket, one commit, one record entry

`$ARGUMENTS`: `T<N>` (default: the next unblocked row from `yolo-prime`) and optionally `--dry-run`.

The YOLO line has no plan file, no review rounds, no yldot, no impact declaration, no PR and no CI (`CLAUDE.md` → YOLO
process). What it keeps: the source rules, a build, a convergence check where a case can show the change, one commit
with trailers, and a record entry that says how the change was checked. A YOLO finding is input for the guarded line,
never evidence: write it so that the guarded agent knows where to look and what to distrust.

## 0. Take the row

1. `yolo-prime T<N>` (or run its helper): the row, the issue with its comments, the guarded record's
   `## Findings and decisions`, lessons and context in the same area. A row already `in-progress` that is not yours
   stops here (one writer on `yolo/main`).
2. `git status` is clean apart from untracked work files, HEAD is `yolo/main` (a ticket that touches only
   `tools/yolo/` may use a short-lived `yolo/T<N>-<slug>` branch, fast-forwarded into `yolo/main`).
3. Mark the row taken, with the guarded state at this moment (Project Status and `v9-develop` head):

   ```bash
   uv run .claude/skills/yolo-record/yolo_record.py status T<N> in-progress --guarded auto
   ```

   (`--dry-run` mode: run it with `--dry-run` before `status`, which prints the edit and writes nothing.)

## 1. Research (read-only)

- Read the code the ticket names, at HEAD (`yolo/main`, not `v9-develop`: the line has its own fixes). Load the
  `.claude/context/` modules of the area (`boundary-conditions.md`, `openmp-jacobian.md`, `jacobian-locality.md`,
  `physics-models.md` …).
- When the area is wide or the physics is in question, spawn up to 3 `research-agent`s in parallel, each with one
  narrow question (a routine's call graph, where an array is written, the literature form of a term), and act on
  their conclusions. Use `uedge-physics` for a new or changed term, closure or boundary condition: its derivation
  note goes into the findings (step 5), not a committed spec.
- A ticket that asks the owner to choose (an open owner question; the row names `choices.md`): do not wait. Take the
  option you can best justify from the code and the physics, and draft the `choices.md` entry (step 5). Earlier
  owner decisions on the ticket bind the fix, unless the findings record a deliberate departure with the reason.
- Write a short plan in the session (what changes where, which case shows it, what would prove it wrong). No plan
  file.

## 2. Fix

- Edit `.m`, `.v`, `.F90` and hand-written `.f` only; never a generated `.F`. Keep the source rules (`CLAUDE.md` →
  Core code patterns, Hard rules): MPPL converter traps, three registrations of a new `.m`, `+threadprivate` for
  state written in `pandf`, loop ranges from `initialize_ranges`, `xerrab('Error in subroutine …')` messages,
  units and a `#` description for a new `.v` variable, `nisp = 1` supported.
- A new switch keeps today's behaviour by default unless the change is a fix; a fix that moves a default says so in
  the findings. A refactor step keeps the RHS of the case equal to round-off at a fixed state.
- When the change moves code that `CLAUDE.md` or `.claude/context/` describe, update them in the same commit.
- Use `uedge-implementer` for a larger physics implementation (it works from the derivation note).

## 3. Build and check

```bash
.claude/skills/yolo-setup/build.sh serial                    # always
.claude/skills/yolo-setup/build.sh omp                       # when the pandf tree, ppp/ or threadprivate state changed
```

Then the strongest check the ticket allows, which sets the `Checked:` trailer:

- **converged**: the ticket's case, or a registry case that reaches the changed code, reconverges on the new build
  from a state of the previous one. With tools/yolo/reconverge.py (T463):

  ```bash
  python3 tools/yolo/cases.py                                 # which cases exist locally
  python3 tools/yolo/reconverge.py compare --case <case> --a <venv of the build before>/bin/python \
      --b .venv/bin/python --state <state.h5 of A> --out ../uedge-wt/data/T455/T<N>/compare-<case> \
      --label-a before --label-b T<N>
  ```

  (`reconverge.py prepare --case <case> --python <venv A>/bin/python --out …` writes the start state when there is
  none; the build "before" is a second venv, e.g. `../uedge-wt/venvs/yolo-before`, built from the commit before
  the fix with `git worktree add` of a detached checkout; or compare the case with itself on the new build,
  `reconverge.py self`, when only "it still converges" is the claim.) A case the ticket names (a deck in its
  record) is run as well where it exists locally. Never patch a tolerance or a check to make it pass; if it does
  not converge, the ticket is `failed` or `partial` with the reason.
- **compiled**: built both ways (as needed) and the smoke test passes, but no case exercises the change (an input
  check, a refusal message, a path no local case reaches). Show the path with a small Python probe where you can.
- **reasoned**: the change was read, not run (a comment, a dead branch, a build file the platform cannot test).

When the change touches the `pandf` tree, the Jacobian (`bbb/pandf_jacobian.m`, `jac_calc` in `bbb/oderhs.m`,
`svr/`), `ppp/` or a `.v` file: one `uedge-reviewer` pass in YOLO mode on the diff (`git diff`), with the
`Checked:` evidence. Fix what it finds that is a real defect; record what you leave and why in the findings. No
second round.

Every other diff, and every conclusion in the findings that closes a question without a run that tests it ("physical",
"not a defect", "by design", "dead code", "round-off", "unreachable"): one light adversarial check, a fresh
`uedge-reviewer` agent with `model: sonnet` in its "Light check" mode (`CLAUDE.md` → Owner's standing rules). Its
`FOLLOW-UP` flags become `status.md` rows; its `OWNER-PHYSICS` flags go to `choices.md` as proposals and into the
findings' summary, never decided here.

## 4. Commit

```bash
git add <the files>                                                  # explicit list, never -A
uv run .claude/skills/yolo-fix/yolo_commit.py check                  # branch yolo/*, no case data or .F, review due?
uv run .claude/skills/yolo-fix/yolo_commit.py draft --ticket T<N> --checked converged \
    --subject "Fix <what> (T<N>)" --body-file .claude/work/T<N>/body.md
git commit -F .claude/work/T<N>/commit-msg.txt
```

The draft carries, in this order: `Yolo-Ticket: T<N>` (or `none, <reason>`), `Checked: converged | compiled |
reasoned`, and the attribution line `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (another model's
session passes its own with `--attribution`). The body says what changed and why in a few lines, and the check
(case, route, iterations, fnrm). One commit per ticket: a second attempt amends nothing that is pushed; fix forward
with a new commit `Yolo-Ticket: T<N>` and say so in the findings.

**`--dry-run` stops here**, before `git commit`: it reports the staged file list, the `check` result, the drafted
message with its trailers (`yolo_commit.py draft` prints it and writes it under `.claude/work/T<N>/`, gitignored),
and the `yolo-record` calls of step 5 run with `--dry-run` (the status.md diff and the commit message they would
make). Nothing is committed, written to the tracker or posted.

## 5. Record (yolo-record)

Write `findings/T<N>.md` in the format of `docs/T455-create-a-yolo-branch/yolo/findings/README.md` (the head lines
YOLO status, Commit, Checked, Guarded state when taken; `## Summary` first, since the guarded `prime` prints its
first lines; then what was done and why, `## Derivation note` for a physics change (equations in UEDGE's units, the
source cited, enough for a guarded `docs/physics_specs/` spec), what was learned, `## Traps for the guarded line`,
links to code at the commit). Then, each one tracker commit:

```bash
uv run .claude/skills/yolo-record/yolo_record.py status T<N> done --commit <sha> --findings-file .claude/work/T<N>/findings.md
uv run .claude/skills/yolo-record/yolo_record.py ledger commits --row "| \`<sha>\` | T<N> | fix | - | - | converged | <note> |"
uv run .claude/skills/yolo-record/yolo_record.py choice T<N> --file .claude/work/T<N>/choice.md       # owner question taken
uv run .claude/skills/yolo-record/yolo_record.py lesson "<area>: <lesson> ([T<N>](findings/T<N>.md)) Checked: converged"
uv run .claude/skills/yolo-record/yolo_record.py context <topic> --file <f> --what "<one line>" --commit <sha>   # deep context
```

Status: `done`, `partial` (the findings say what is left), `failed` (tried; did not converge or did not fix: why),
`skip` (out of scope, the reason in `--note`).

**F12 comment on the guarded ticket**, only when the finding matters to the guarded work: the fix did not behave as
the ticket expects, or a pitfall or complication was found and resolved. Then one comment starting `YOLO finding:`,
a few lines, linking the findings file (the helper adds the link and the trust line, refuses anything else on a
guarded issue, and logs it in `ledger.md`):

```bash
uv run .claude/skills/yolo-record/yolo_record.py comment T<N> --file .claude/work/T<N>/comment.md
```

Never change the guarded issue's Status, fields, labels, body, sub-issues or record, and never present a choice as a
decision.

## 6. Report

Ticket, commit sha, `Checked:` level with the evidence (case, route, iterations, fnrm), review verdict if any, the
tracker commits, a comment URL if one was posted, and what is left (`partial`) or why it failed.
