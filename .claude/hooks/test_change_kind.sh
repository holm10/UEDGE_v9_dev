#!/usr/bin/env bash
# Test of the branch policy (change_kind.py) and its PreToolUse hook (pre_tool_use.py) in throwaway git repos:
# working documents refused on every branch (deletions of tracked ones allowed), physics specs as product, renames,
# paths with spaces, in-command file creation, here-documents, three-dot ranges, the unchanged process rules, and
# commits that conclude a merge of origin/v9-develop (T404).
# Usage: .claude/hooks/test_change_kind.sh [workdir]   (default: a new temporary directory). Exit 0 = all passed.
set -u
HOOKS="$(cd "$(dirname "$0")" && pwd)"; SRC="$(cd "$HOOKS/../.." && pwd)"
CK="uv run -q $HOOKS/change_kind.py"; PRE="uv run -q $HOOKS/pre_tool_use.py"
W="${1:-$(mktemp -d)}"; mkdir -p "$W"; echo "workdir: $W"; PASS=0; FAIL=0
ok(){ if [ "$1" = "$2" ]; then PASS=$((PASS+1)); echo "PASS $3"; else FAIL=$((FAIL+1)); echo "FAIL $3 (exit $1, want $2)"; fi; }
ck(){ (cd "$R" && $CK "$@" >"$W/out.txt" 2>&1); }
# The hook checks only commits in its project's repository: the throwaway repo $R is "this repository" here.
pre(){ printf '%s' "$1" | python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","cwd":sys.argv[1],"tool_input":{"command":sys.stdin.read()}}))' "$R" | CLAUDE_PROJECT_DIR="$R" $PRE 2>"$W/err.txt"; }
stage(){ git -C "$R" reset -q; for f in "$@"; do mkdir -p "$R/$(dirname "$f")"; [ -e "$R/$f" ] || echo x > "$R/$f"; git -C "$R" add -f -- "$f"; done; }
clean(){ git -C "$R" reset -q --hard; git -C "$R" clean -qfdx -e .gitignore; }

R="$W/repo"; git init -q "$R"; git -C "$R" checkout -q -b v9-develop
git -C "$R" config user.email t@t; git -C "$R" config user.name t
cp "$SRC/.gitignore" "$R/.gitignore"; mkdir -p "$R/docs/prds" "$R/docs/reviews" "$R/.claude/plans" "$R/doc"
echo old > "$R/docs/prds/E-1-old.md"; echo plan > "$R/.claude/plans/T-1.md"; echo rev > "$R/docs/reviews/T-1 plan round1.md"
echo d > "$R/doc/x.txt"; (cd "$R" && git add -f . && git -c core.hooksPath=/dev/null commit -qm base)

echo "== A. change_kind.py --staged on a ticket branch"
git -C "$R" checkout -q -b feature/v9-T-1-demo
stage .claude/plans/x.md; ck --staged; ok $? 1 "A1 .claude/plans/x.md refused"
grep -q 'working documents are never committed' "$W/out.txt"; ok $? 0 "A1 the message points to the working folder and the record"
stage docs/reviews/x.md; ck --staged; ok $? 1 "A2 docs/reviews/x.md refused"
stage .claude/work/T-1/plan.md; ck --staged; ok $? 1 "A3 .claude/work/T-1/plan.md refused"
stage .claude/execution-reports/r.md; ck --staged; ok $? 1 "A4 .claude/execution-reports/ refused"
stage bbb/pandf.m docs/physics_specs/x.md; ck --staged; ok $? 0 "A5 physics change + docs/physics_specs/x.md allowed"
grep -q 'product  docs/physics_specs/x.md' "$W/out.txt"; ok $? 0 "A5 the physics spec is product"
stage docs/physics_specs/x-review-round1.md; ck --staged; ok $? 0 "A6 a file under docs/physics_specs is product (no exception)"
stage bbb/pandf.m; ck --staged; ok $? 0 "A7 plain product commit"
stage .claude/context/testing.md; ck --staged; ok $? 0 "A8 context, --staged without a message: a note, not a violation"
grep -q "^NOTE: .*\.claude/context/testing\.md.*AI-layer: code-facts.*hook checks it on git commit" "$W/out.txt" \
  && ! grep -q VIOLATION "$W/out.txt"; ok $? 0 "A8 the note names the trailer and the file"
ck --staged --message 'x'; ok $? 1 "A8 context with a message lacking the trailer refused"
ck --staged --message ''; ok $? 1 "A8 an explicitly empty message is checked, not noted"
ck --staged --message $'x\n\nAI-layer: code-facts'; ok $? 0 "A8 context with the trailer allowed (unchanged)"
grep -q '^NOTE' "$W/out.txt"; ok $? 1 "A8 no note when the message is given"
stage .claude/skills/commit/SKILL.md; ck --staged; ok $? 1 "A9 a skill on a ticket branch refused (unchanged)"
grep -q '^NOTE' "$W/out.txt"; ok $? 1 "A9 a skill gets no note"
stage docs/physics_specs/foo.md .claude/skills/a/SKILL.md; ck --staged; ok $? 1 "A9 physics spec + skill: the skill refused"
stage CLAUDE.md .claude/skills/a/SKILL.md; ck --staged; ok $? 1 "A9 CLAUDE.md + skill: the skill still refused"
grep -q '^NOTE: .*CLAUDE.md' "$W/out.txt" && grep -c '^VIOLATION' "$W/out.txt" | grep -qx 1; ok $? 0 "A9 CLAUDE.md as a note, the skill as the one violation"
clean; git -C "$R" rm -q docs/prds/E-1-old.md; ck --staged; ok $? 0 "A10 deleting a tracked legacy PRD copy allowed"
clean; echo more >> "$R/.claude/plans/T-1.md"; git -C "$R" add -f .claude/plans/T-1.md; ck --staged; ok $? 1 "A11 modifying a tracked legacy plan refused"
clean; git -C "$R" mv .claude/plans/T-1.md doc/plan-T-1.md; ck --staged; ok $? 1 "A12 renaming a working document into a product path refused"
grep -q 'being moved into the repo' "$W/out.txt"; ok $? 0 "A12 the rename is named"
clean; git -C "$R" mv doc/x.txt docs/reviews/x.txt; ck --staged; ok $? 1 "A13 renaming a product file into a working path refused"
clean

echo "== B. change_kind.py --staged on an AI-layer branch"
git -C "$R" checkout -q -b feature/v9-ai-demo v9-develop
stage .claude/plans/x.md; ck --staged; ok $? 1 "B1 .claude/plans/x.md refused"
stage docs/reviews/x.md; ck --staged; ok $? 1 "B2 docs/reviews/x.md refused"
stage .claude/skills/commit/SKILL.md CLAUDE.md .gitignore; ck --staged; ok $? 0 "B3 normal AI-layer commit allowed"
stage docs/physics_specs/x.md; ck --staged; ok $? 1 "B4 a physics spec (product) refused on an AI branch"
clean; git -C "$R" rm -q docs/prds/E-1-old.md; ck --staged; ok $? 0 "B5 deleting a tracked legacy PRD copy allowed"
clean
git -C "$R" checkout -q v9-develop; stage doc/y.txt; ck --staged; ok $? 1 "B6 protected branch refused"; clean

echo "== C. pre_tool_use.py on git commit commands (ticket branch)"
git -C "$R" checkout -q feature/v9-T-1-demo
mkdir -p "$R/docs/reviews"; echo y > "$R/docs/reviews/y.md"
pre 'git add -f docs/reviews/y.md && git commit -m x'; ok $? 2 "C1 git add -f of a review + commit blocked"
grep -q 'BLOCKED by branch policy' "$W/err.txt"; ok $? 0 "C1 reason given"
pre 'mkdir -p .claude/work/T-1 && echo x > .claude/work/T-1/new.md && git add -f .claude/work/T-1/new.md && git commit -m x'; ok $? 2 "C2 create + add -f + commit in one command blocked (a missing untracked path is not a deletion)"
pre 'cp doc/x.txt docs/reviews/copy.md && git add -f docs/reviews/copy.md && git commit -m x'; ok $? 2 "C3 cp into a legacy path + add -f + commit blocked"
clean; rm "$R/docs/reviews/T-1 plan round1.md"
pre 'git add "docs/reviews/T-1 plan round1.md" && git commit -m x'; ok $? 0 "C4 explicit git add of a deleted tracked path with a space (a deletion) allowed"
pre 'git add -A && git commit -m x'; ok $? 0 "C5 git add -A deleting a tracked file with a space allowed"
clean; echo z >> "$R/docs/reviews/T-1 plan round1.md"
pre 'git add -A && git commit -m x'; ok $? 2 "C6 git add -A modifying a tracked review with a space blocked (porcelain -z)"
pre 'git commit -am x'; ok $? 2 "C7 commit -a modifying a tracked review with a space blocked"
git -C "$R" add -A; pre 'git commit -m x'; ok $? 2 "C8 an already staged modification of a review with a space blocked"
clean; mkdir -p "$R/.claude/work/T-1"; echo p > "$R/.claude/work/T-1/plan.md"; echo y >> "$R/doc/x.txt"
pre 'git add -A && git commit -m x'; ok $? 0 "C9 git add -A with an ignored work folder + a product change allowed (git ignores the folder)"
pre 'git add . && git commit -m x'; ok $? 0 "C10 git add . likewise"
clean; git -C "$R" mv .claude/plans/T-1.md doc/plan-T-1.md
pre 'git commit -m x'; ok $? 2 "C11 a staged rename out of a working path blocked"
clean; mkdir -p "$R/.claude/skills/a"; echo k > "$R/.claude/skills/a/SKILL.md"
pre 'git add .claude/skills/a/SKILL.md && git commit -m x'; ok $? 2 "C12 a skill on a ticket branch blocked (unchanged)"
clean; stage .claude/context/testing.md
pre 'git commit -m x'; ok $? 2 "C13 committing context without the trailer is still blocked (the --staged note defers to this)"
pre $'git commit -m "x\n\nAI-layer: code-facts"'; ok $? 0 "C13 with the trailer allowed"
printf 'x\n\nAI-layer: code-facts\n' > "$W/msg.txt"
pre "git commit -F $W/msg.txt"; ok $? 2 "C13 the trailer only in a -F file is not seen: blocked (T394)"
grep -q 'does not read -F <file>' "$W/err.txt"; ok $? 0 "C13 the message says to give the trailer in the command"
clean

echo "== D. here-documents are text, not commands"
pre $'cat > /dev/null <<EOF\nthen git commit -m x\nEOF'; ok $? 0 "D1 a here-document mentioning git commit (ticket branch) is not a commit"
pre $'cat > /dev/null <<\'EOF\'\nrun git add .claude/plans/x.md and git commit\nEOF'; ok $? 0 "D2 a quoted here-document mentioning git add of a working path is not a commit"
git -C "$R" checkout -q v9-develop
pre $'cat > /dev/null <<EOF\ngit commit\nEOF'; ok $? 0 "D3 a here-document mentioning git commit on a protected branch is not a commit"
pre $'git commit -F - <<\'EOF\'\nSubject\nEOF'; ok $? 2 "D4 a real commit with its message in a here-document is still checked (protected)"
pre $'cat <<EOF | git commit -F -\nSubject\nEOF'; ok $? 2 "D6 a command after <<EOF on the opening line is still checked (protected)"
pre $'cat <<\'EOF\' > m && git commit -F m\nSubject\nEOF'; ok $? 2 "D7 cat <<'EOF' > m && git commit -F m is still checked"
pre $'python3 - <<\'PY\' && git commit -am x\nprint(1)\nPY'; ok $? 2 "D8 python3 - <<'PY' && git commit -am x is still checked"
pre $'cat <<<EOF\ngit commit -m x\nEOF'; ok $? 2 "D9 a herestring (<<<) is not a here-document: the next line's commit is checked"
pre $'cat > /dev/null <<EOF\nEOF\ngit commit -m x\nEOF'; ok $? 2 "D10 an empty here-document doesn't swallow the commit after it"
pre $'bash <<EOF\ngit commit -m x\nEOF'; ok $? 0 "D11 documented limitation: commands fed to a shell through a here-document are not checked"
git -C "$R" checkout -q feature/v9-T-1-demo
stage .claude/context/testing.md
pre $'git commit -F - <<\'EOF\'\nSubject\n\nAI-layer: code-facts\nEOF'; ok $? 0 "D5 the code-facts trailer inside the here-document message still counts"
clean
mkdir -p "$R/.claude/work/T-1"
pre $'cat <<\'EOF\' > .claude/work/T-1/x.md && git add -f .claude/work/T-1/x.md && git commit -m x\nbody\nEOF'; ok $? 2 "D12 create a work doc from a here-document, force-add and commit on a ticket branch: blocked"
clean

echo "== E. ranges"
git -C "$R" checkout -q -b feature/v9-T-2-inflight v9-develop
mkdir -p "$R/.claude/plans"; echo p > "$R/.claude/plans/T-2.md"; git -C "$R" add -f .claude/plans/T-2.md
git -C "$R" -c core.hooksPath=/dev/null commit -qm "plan (before the rule)"; echo c >> "$R/doc/x.txt"; git -C "$R" -c core.hooksPath=/dev/null commit -qam code
ck --range v9-develop...HEAD; ok $? 1 "E1 an in-flight branch that tracks its plan fails the range check"
git -C "$R" rm -q .claude/plans/T-2.md; git -C "$R" -c core.hooksPath=/dev/null commit -qm "drop plan"
ck --range v9-develop...HEAD; ok $? 0 "E2 after git rm the range is clean"
git -C "$R" checkout -q v9-develop; echo n > "$R/doc/new-on-base.txt"; mkdir -p "$R/docs/reviews"; git -C "$R" rm -q "docs/reviews/T-1 plan round1.md"
git -C "$R" add doc/new-on-base.txt; git -C "$R" -c core.hooksPath=/dev/null commit -qm "base moves"
git -C "$R" checkout -q feature/v9-T-2-inflight
ck --range v9-develop..HEAD; ok $? 1 "E3 a two-dot range after the base moved shows the base's changes (false violation)"
ck --range v9-develop...HEAD; ok $? 0 "E4 the three-dot range shows only the branch's own changes"

echo "== F. PR size budget (--range; warnings only)"
budget(){ git -C "$R" checkout -q -b "$1" v9-develop; shift; mkdir -p "$R/bud"; "$@"; git -C "$R" add -f bud
  git -C "$R" -c core.hooksPath=/dev/null commit -qm budget; ck --range v9-develop...HEAD; }
budget feature/v9-T-3-small sh -c "echo x > '$R/bud/a.txt'"; ok $? 0 "F1 a small branch passes"
grep -q 'WARNING: PR size budget' "$W/out.txt"; ok $? 1 "F1 no budget warning"
budget feature/v9-T-4-many sh -c "for i in \$(seq 1 41); do echo x > '$R/bud/r'\$i.md; done"; ok $? 0 "F2 41 added report files: still exit 0"
grep -q 'adds 41 files' "$W/out.txt" && grep -q 'not a failure' "$W/out.txt"; ok $? 0 "F2 warned: too many files, with the hint"
budget feature/v9-T-5-code sh -c "for i in \$(seq 1 41); do echo 'x=1' > '$R/bud/m'\$i.py; done"; ok $? 0 "F3 41 added source files"
grep -q 'WARNING: PR size budget' "$W/out.txt"; ok $? 1 "F3 source and test code is not counted"
budget feature/v9-T-6-lines sh -c "seq 1 3001 > '$R/bud/table.txt'"; grep -q '3001 lines' "$W/out.txt"; ok $? 0 "F4 3001 added lines in one file: warned"
budget feature/v9-T-7-big sh -c "head -c 1100000 /dev/zero | tr '\\0' x > '$R/bud/blob.bin'"; grep -q 'over 1 MB: bud/blob.bin' "$W/out.txt"; ok $? 0 "F5 a file over 1 MB: warned"
budget feature/v9-T-8-data sh -c "for f in r.npz s.hdf5 t.log u.json; do echo x > '$R/bud/'\$f; done"; ok $? 0 "F6 data-like files: still exit 0"
grep -q 'data-like files added (4)' "$W/out.txt"; ok $? 0 "F6 warned: npz, hdf5, log and json named"
git -C "$R" checkout -q feature/v9-T-8-data; stage .claude/work/T-8/plan.md; git -C "$R" -c core.hooksPath=/dev/null commit -qm plan
ck --range v9-develop...HEAD; ok $? 1 "F7 a violation still fails with budget warnings present"
clean

echo "== G. HIGH-RISK line (--range)"
for f in bbb/pandf_x.m ppp/a.py src/x.v setup.py bbb/Package bbb/oderhs.m svr/svrut3.m svr/svrut4.m \
         bbb/odesetup.m svr/nksol.m svr/svrut1.m; do
  git -C "$R" checkout -q -b "feature/v9-T-9-$(echo $f | tr -c 'a-z0-9\n' _)" v9-develop; mkdir -p "$R/$(dirname $f)"; echo x > "$R/$f"; git -C "$R" add -f "$f"
  git -C "$R" -c core.hooksPath=/dev/null commit -qm hr; ck --range v9-develop...HEAD; ok $? 0 "G1 $f: exit 0"
  grep -q "HIGH-RISK: yes ($f)" "$W/out.txt"; ok $? 0 "G1 $f: high-risk"
done
git -C "$R" checkout -q -b feature/v9-T-9-low v9-develop; echo x > "$R/doc/y.txt"; git -C "$R" add doc/y.txt
git -C "$R" -c core.hooksPath=/dev/null commit -qm low; ck --range v9-develop...HEAD
grep -q '^HIGH-RISK: no$' "$W/out.txt"; ok $? 0 "G2 a doc-only diff is not high-risk"
grep -q '^FORTRAN: no$' "$W/out.txt"; ok $? 0 "G2 a doc-only diff has no other Fortran source"
git -C "$R" checkout -q -b feature/v9-T-9-fortran v9-develop; mkdir -p "$R/bbb"; echo x > "$R/bbb/griddubl.m"; echo x > "$R/bbb/pandf_y.m"
git -C "$R" add -f bbb/griddubl.m bbb/pandf_y.m; git -C "$R" -c core.hooksPath=/dev/null commit -qm m; ck --range v9-develop...HEAD
grep -q '^HIGH-RISK: yes (bbb/pandf_y.m)$' "$W/out.txt"; ok $? 0 "G3 a pandf .m is high-risk, another .m is not"
grep -q '^FORTRAN: yes (bbb/griddubl.m)$' "$W/out.txt"; ok $? 0 "G3 another .m is listed as FORTRAN, the pandf one is not"
git -C "$R" checkout -q -b feature/v9-T-9-f90 v9-develop; mkdir -p "$R/com" "$R/svr" "$R/ppp" "$R/bbb"
for f in com/x.f svr/y.F90 ppp/z.F90 bbb/gen.F; do echo x > "$R/$f"; done
git -C "$R" add -f com/x.f svr/y.F90 ppp/z.F90 bbb/gen.F; git -C "$R" -c core.hooksPath=/dev/null commit -qm f; ck --range v9-develop...HEAD
grep -q '^FORTRAN: yes (com/x.f, svr/y.F90)$' "$W/out.txt"; ok $? 0 "G4 hand-written .f and .F90 outside ppp/ are FORTRAN; ppp/ .F90 and a .F are not"
grep -q '^HIGH-RISK: yes (ppp/z.F90)$' "$W/out.txt"; ok $? 0 "G4 a ppp/ .F90 stays high-risk"
git -C "$R" checkout -q -b feature/v9-ai-t9-jacdoc v9-develop; mkdir -p "$R/.claude/context"; echo x > "$R/.claude/context/openmp-jacobian.md"
git -C "$R" add -f .claude/context/openmp-jacobian.md; git -C "$R" -c core.hooksPath=/dev/null commit -qm doc; ck --range v9-develop...HEAD
grep -q '^HIGH-RISK: no$' "$W/out.txt"; ok $? 0 "G5 a context doc named after the Jacobian is not high-risk (AIUE-142)"
git -C "$R" checkout -q -b feature/v9-T-9-jactool v9-develop; mkdir -p "$R/tests/deterministic_omp/ci" "$R/svr"
echo x > "$R/tests/deterministic_omp/ci/jac_bound.py"; echo x > "$R/svr/daspk.m"
git -C "$R" add -f tests/deterministic_omp/ci/jac_bound.py svr/daspk.m; git -C "$R" -c core.hooksPath=/dev/null commit -qm tool; ck --range v9-develop...HEAD
grep -q '^HIGH-RISK: no$' "$W/out.txt"; ok $? 0 "G6 a test tool named jac_* and svr/daspk.m are not high-risk"
grep -q '^FORTRAN: yes (svr/daspk.m)$' "$W/out.txt"; ok $? 0 "G6 svr/daspk.m is another Fortran source"
git -C "$R" checkout -q -b feature/v9-T-9-frozen v9-develop; mkdir -p "$R/bbb" "$R/svr"
for f in bbb/pandf_z.F90 bbb/oderhs.F90 svr/nksol.F90 bbb/griddubl.F90; do echo x > "$R/$f"; done
git -C "$R" add -f bbb/pandf_z.F90 bbb/oderhs.F90 svr/nksol.F90 bbb/griddubl.F90; git -C "$R" -c core.hooksPath=/dev/null commit -qm frozen; ck --range v9-develop...HEAD
grep -q '^HIGH-RISK: yes (bbb/oderhs.F90, bbb/pandf_z.F90, svr/nksol.F90)$' "$W/out.txt"; ok $? 0 "G7 a frozen (.F90) L-tier file stays high-risk (T78)"
grep -q '^FORTRAN: yes (bbb/griddubl.F90)$' "$W/out.txt"; ok $? 0 "G7 another frozen file is FORTRAN, not high-risk"
clean

echo "== T. tracker ticket keys and repository scope (tracker #3)"
git -C "$R" checkout -q -b feature/v9-T3-demo v9-develop
stage bbb/pandf.m; ck --staged; ok $? 0 "T1 feature/v9-T<N>-<slug>: product allowed"
stage .claude/skills/x/SKILL.md; ck --staged; ok $? 1 "T1 feature/v9-T<N>-<slug>: a skill refused"
grep -q "is a ticket branch" "$W/out.txt"; ok $? 0 "T1 feature/v9-T<N>-<slug> is a ticket branch"
git -C "$R" checkout -q -b bugfix/v9-T3-demo v9-develop
stage bbb/pandf.m; ck --staged; ok $? 0 "T2 bugfix/v9-T<N>-<slug>: product allowed"
stage .claude/skills/x/SKILL.md; ck --staged; ok $? 1 "T2 bugfix/v9-T<N>-<slug>: a skill refused"
git -C "$R" checkout -q -b bugfix/v9-issue-7-demo v9-develop
stage bbb/pandf.m; ck --staged; ok $? 0 "T3 bugfix/v9-issue-<N>-<slug>: product allowed (unchanged)"
clean
O="$W/other"; git init -q -b main "$O"; git -C "$O" config user.email t@t; git -C "$O" config user.name t
echo r > "$O/README.md"; git -C "$O" add README.md; git -C "$O" -c core.hooksPath=/dev/null commit -qm base
mkdir -p "$O/docs/T1-x/T2-y" "$O/.claude/work"; echo r > "$O/docs/T1-x/T2-y/record.md"; echo w > "$O/.claude/work/x.md"
git -C "$O" add -f docs .claude/work
pre "cd $O && git commit -m record"; ok $? 0 "T4 a commit to main of another repository (cd): not checked"
pre "git -C $O commit -m record"; ok $? 0 "T4 a commit to main of another repository (git -C): not checked"
git -C "$R" worktree add -q -b develop "$W/wt" v9-develop
echo x > "$W/wt/doc/wt.txt"; git -C "$W/wt" add doc/wt.txt
pre "cd $W/wt && git commit -m x"; ok $? 2 "T5 a worktree of this repository on a protected branch: blocked"
grep -q "protected" "$W/err.txt"; ok $? 0 "T5 the reason names the protected branch"
git -C "$R" worktree remove --force "$W/wt"; git -C "$R" branch -q -D develop
git -C "$R" checkout -q v9-develop; stage doc/t6.txt
pre "git commit -m x"; ok $? 2 "T6 this repository on v9-develop: still blocked"
pre "cd $O && git commit -m record && cd $R && git commit -m x"; ok $? 2 "T7 another repository's commit first, then this repository on v9-develop: blocked (every commit is checked)"
grep -q "protected" "$W/err.txt"; ok $? 0 "T7 the reason names the protected branch"
pre "git -C $O commit -m record; git commit -m x"; ok $? 2 "T7 the same with git -C: blocked"
clean
git -C "$R" checkout -q -b feature/v9-ai-t8-demo v9-develop; stage .claude/skills/x/SKILL.md
pre "cd $O && git add docs/T1-x/T2-y/record.md && git commit -m record && cd $R && git commit -m skill"; ok $? 0 "T8 a later commit here is checked without the other repository's adds (docs/ would be product)"
pre "cd $R && git add bbb/pandf.m && git commit -m x"; ok $? 2 "T8 control: the same add in this repository on an AI-layer branch is refused"
clean
git -C "$R" checkout -q v9-develop; stage doc/t9.txt
pre "git checkout -b feature/v9-T9-demo && git commit -m a && git commit --allow-empty -m b"; ok $? 0 "T9 a branch created before two commits applies to both (round 2)"
pre "git -C $O checkout -b feature/v9-T9-other && git commit -m a"; ok $? 2 "T9 a branch created in another repository doesn't apply here"
clean
# T10: a newline separates commands like ; and && do, so a cd on a later line moves the commits after it (tracker #8).
git -C "$R" checkout -q v9-develop; stage doc/t10.txt
pre $'git status\ncd '"$O"$' && git commit -m record'; ok $? 0 "T10 a second line that cds into another repository and commits: not checked"
pre $'cd '"$O"$' && git commit -m record\ncd '"$R"$' && git commit -m x'; ok $? 2 "T10 another repository first, then a later line back here on v9-develop: blocked"
grep -q "protected" "$W/err.txt"; ok $? 0 "T10 the reason names the protected branch"
pre $'cd '"$R"$' && cat <<\'EOF\' > /dev/null\nbody\nEOF\ncd '"$O"$' && git commit -m record'; ok $? 0 "T10 a cd on the line after a here-document applies (the tracker #2 incident)"
pre $'cd '"$O"$' && cat <<EOF > /dev/null\ncd '"$R"$'\nEOF\ngit commit -m x'; ok $? 0 "T10 a cd inside a here-document body is text, not a command"
pre $'cd '"$O"$'\n  cd '"$R"$'\ngit commit -m x'; ok $? 2 "T10 an indented cd on a later line applies"
pre $'cd '"$O"$' && \\\n  cd '"$R"$' && git commit -m x'; ok $? 2 "T10 a cd continued onto the next line with a backslash applies"
pre $'cd '"$O"$' && echo a \\\ncd '"$R"$'\ngit commit -m x'; ok $? 0 "T10 a backslash-continued 'cd' is an argument of the line before, not a command"
clean

echo "== M. a commit that concludes a merge of origin/v9-develop is judged by its result against it (T404)"
nc(){ git -C "$R" -c core.hooksPath=/dev/null commit -q "$@"; }
mg(){ clean; git -C "$R" checkout -q "$1"; git -C "$R" merge -q --no-ff --no-commit "$2" >/dev/null 2>&1; }
git -C "$R" checkout -q v9-develop; mkdir -p "$R/.claude/skills/m" "$R/.claude/context" "$R/bbb"
git -C "$R" checkout -q -b feature/v9-T-11-merge; echo t > "$R/doc/t11.txt"; git -C "$R" add doc/t11.txt; nc -m "ticket: product"
git -C "$R" checkout -q -b feature/v9-T-12-facts v9-develop; echo f > "$R/.claude/context/m.md"; git -C "$R" add -f .claude/context/m.md
nc -m $'facts\n\nAI-layer: code-facts'
git -C "$R" checkout -q -b feature/v9-T-13-plain v9-develop; echo t > "$R/doc/t13.txt"; git -C "$R" add doc/t13.txt; nc -m "ticket: product"
git -C "$R" checkout -q -b feature/v9-ai-m-skill v9-develop; mkdir -p "$R/.claude/skills/m2"; echo s > "$R/.claude/skills/m2/SKILL.md"
git -C "$R" add -f .claude/skills/m2/SKILL.md; nc -m "ai: skill"
git -C "$R" checkout -q v9-develop; echo s1 > "$R/.claude/skills/m/SKILL.md"; echo p1 > "$R/bbb/m.m"
git -C "$R" add -f .claude/skills/m/SKILL.md bbb/m.m; nc -m "v9-develop moves: a skill and a product file"
git -C "$R" update-ref refs/remotes/origin/v9-develop v9-develop
mg feature/v9-T-11-merge origin/v9-develop
git -C "$R" diff --cached --name-only HEAD | grep -qx .claude/skills/m/SKILL.md; ok $? 0 "M1 control: the merge stages v9-develop's skill against HEAD"
pre 'git commit --no-edit'; ok $? 0 "M1 a clean merge of origin/v9-develop into a ticket branch (result: product only) allowed"
pre 'git commit -m "Merge origin/v9-develop"'; ok $? 0 "M1 the same with -m"
pre 'git add -A && git commit --no-edit'; ok $? 0 "M1 git add -A does not re-add what the merge staged"
ck --staged; ok $? 0 "M1 change_kind.py --staged agrees"
grep -q '^merge of origin/v9-develop: checking its result' "$W/out.txt"; ok $? 0 "M1 --staged says it checked the merge result"
echo x >> "$R/.claude/skills/m/SKILL.md"; git -C "$R" add -f .claude/skills/m/SKILL.md
pre 'git commit --no-edit'; ok $? 2 "M2 a merge whose result changes a skill refused"
grep -q 'skills, agents, hooks and settings.*\.claude/skills/m/SKILL.md' "$W/err.txt"; ok $? 0 "M2 the reason names the skill"
mg feature/v9-T-11-merge origin/v9-develop; echo x >> "$R/.claude/skills/m/SKILL.md"
pre 'git add .claude/skills/m/SKILL.md && git commit --no-edit'; ok $? 2 "M2 a skill added in the same command refused"
mg feature/v9-T-12-facts origin/v9-develop
pre 'git commit --no-edit'; ok $? 0 "M3 the branch's own code-facts context edit (trailer in its log) allowed"
mg feature/v9-T-13-plain origin/v9-develop; mkdir -p "$R/.claude/context"; echo n > "$R/.claude/context/n.md"; git -C "$R" add -f .claude/context/n.md
pre 'git commit --no-edit'; ok $? 2 "M3 a context edit made in the merge, no trailer anywhere: refused"
pre $'git commit -m "Merge\n\nAI-layer: code-facts"'; ok $? 0 "M3 the same with the trailer in -m allowed"
mg feature/v9-T-11-merge feature/v9-ai-m-skill
pre 'git commit --no-edit'; ok $? 2 "M4 merging an AI branch (not in origin/v9-develop) into a ticket branch refused as before"
mg feature/v9-T-12-facts origin/v9-develop; nc --no-edit
mg feature/v9-T-11-merge feature/v9-T-12-facts
pre 'git commit --no-edit'; ok $? 2 "M4 merging another ticket branch that carries v9-develop's skill refused as before (stacking)"
mg feature/v9-ai-m-skill origin/v9-develop
pre 'git commit --no-edit'; ok $? 0 "M5 an AI-layer branch merging origin/v9-develop (product brought in) allowed"
git -C "$R" update-ref -d refs/remotes/origin/v9-develop; mg feature/v9-T-11-merge v9-develop
pre 'git commit --no-edit'; ok $? 2 "M6 without an origin/v9-develop ref the staged set is checked, as before"
git -C "$R" update-ref refs/remotes/origin/v9-develop v9-develop
git -C "$R" worktree add -q "$W/wtm" feature/v9-T-13-plain; git -C "$W/wtm" merge -q --no-ff --no-commit origin/v9-develop >/dev/null 2>&1
pre "cd $W/wtm && git commit --no-edit"; ok $? 0 "M7 the same merge in a linked worktree allowed (MERGE_HEAD found by --git-path)"
git -C "$R" worktree remove --force "$W/wtm"
mg feature/v9-T-11-merge origin/v9-develop; nc --no-edit
stage .claude/skills/x/SKILL.md; pre 'git commit -m x'; ok $? 2 "M8 a normal commit after the merge: a skill refused (unchanged)"
stage bbb/pandf.m; pre 'git commit -m x'; ok $? 0 "M8 a normal commit after the merge: product allowed (unchanged)"
clean

echo "== Y. yolo/* branches (T458, tracker epic T455)"
git -C "$R" checkout -q -b yolo/main v9-develop
stage bbb/pandf.m .claude/skills/x/SKILL.md CLAUDE.md; ck --staged; ok $? 0 "Y1 yolo/main: product + skill + CLAUDE.md together allowed"
grep -q '^branch: yolo/main (yolo)' "$W/out.txt"; ok $? 0 "Y1 the branch kind is yolo"
stage .claude/work/T-1/plan.md; ck --staged; ok $? 1 "Y2 yolo/main: a working document still refused"; clean
pre 'git add bbb/pandf.m .claude/skills/x/SKILL.md && git commit -m x'; ok $? 0 "Y3 hook: a product + skill commit on yolo/main not refused"
pre 'git add .claude/work/T-1/plan.md && git commit -m x'; ok $? 2 "Y4 hook: a working document on yolo/main blocked"
pre 'cat .env'; ok $? 2 "Y5 hook: a secrets read still blocked on yolo/main"
git -C "$R" checkout -q -b yolo/T1-x yolo/main
stage bbb/pandf.m .claude/hooks/pre_tool_use.py; ck --staged; ok $? 0 "Y6 yolo/T1-x: product + hook allowed"
git -C "$R" checkout -q -b yoloish/x v9-develop; stage .claude/skills/x/SKILL.md; ck --staged; ok $? 1 "Y7 yoloish/x is a ticket branch: a skill refused (unchanged)"
git -C "$R" checkout -q -b feature/v9-T-77-nonyolo v9-develop; stage bbb/pandf.m; ck --staged; ok $? 0 "Y8 ticket branch: product allowed (unchanged)"
stage bbb/pandf.m .claude/skills/x/SKILL.md; ck --staged; ok $? 1 "Y8 ticket branch: product + skill refused (unchanged)"
clean

echo "RESULT: $PASS passed, $FAIL failed"
[ "$FAIL" = 0 ]
