#!/usr/bin/env bash
# Self-test of yolo_finding.py on a fixture tracker (T459): row + findings printed with the label; absent row, file
# and checkout print nothing. Usage: .claude/skills/prime/yolo_selftest.sh   Exit 0 = all passed.
set -u
D="$(cd "$(dirname "$0")" && pwd)"; Y="uv run -q $D/yolo_finding.py"
W="$(mktemp -d)"; B="$W/docs/T455-create-a-yolo-branch/yolo"; mkdir -p "$B/findings"
cat > "$B/status.md" <<'EOF'
Intro text.

| PR | merge commit | guarded tickets | product files | YOLO status | YOLO commit | reason / note |
|---|---|---|---|---|---|---|
| #206 (open) | - | T107-B7: T400 | `bbb/x.m` | `todo` | - | port note |
| #206 | - | T9 | `bbb/y.m` | `ported` | zzz9999 | ports-row-note |

| T | title (type, parent) | class | wave | order | YOLO status | commit | guarded state when taken | findings | reason / note |
|---|---|---|---|---|---|---|---|---|---|
| T9 | Demo defect (Bug, in T1) | code defect | T468 W1 | 1 | `done` | abc1234 | open | findings/T9.md | real-layout-note |
| T10 | No findings file | doc | T468 W2 | 2 | `skip` | - | - | - | - |

| T | title | YOLO status | commit | guarded state when taken | findings |
|---|---|---|---|---|---|
| T12 | Minimal layout | partial | def5678 | open | - |
| T13 | Todo with a finding | todo | - | open | findings/T13.md |
| T14 | Todo without a finding | todo | - | open | - |
EOF
printf '# T9 finding\nSummary: fixed the demo.\nChecked: compiled\n' > "$B/findings/T9.md"
P=0; F=0
ok(){ if [ "$1" = "$2" ]; then P=$((P+1)); echo "PASS $3"; else F=$((F+1)); echo "FAIL $3"; fi; }
out="$($Y T9 --tracker "$W")"
for s in "YOLO finding, not verified by the guarded suite" "YOLO status: done" "commit: abc1234" "Summary: fixed the demo." "never as evidence"; do
  printf '%s' "$out" | grep -q "$s"; ok $? 0 "T9 prints: $s"
done
out="$($Y '#9' --tracker "$W")"; printf '%s' "$out" | grep -q "YOLO status: done"; ok $? 0 "#9 is the same key"
printf '%s' "$($Y T9 --tracker "$W")" | grep -q "class: code defect   wave: T468 W1"; ok $? 0 "T9 prints class and wave"
printf '%s' "$($Y T9 --tracker "$W")" | grep -q "reason / note: real-layout-note"; ok $? 0 "T9 prints the reason / note"
printf '%s' "$($Y T9 --tracker "$W")" | grep -q "guarded state when taken: open"; ok $? 0 "T9 guarded state is its own column"
printf '%s' "$($Y T9 --tracker "$W")" | grep -q "ports-row-note"; [ $? -ne 0 ]; ok $? 0 "T9 not taken from the Ports table"
printf '%s' "$($Y T12 --tracker "$W")" | grep -q "YOLO status: partial   commit: def5678   guarded state when taken: open"; ok $? 0 "T12 minimal layout"
[ -z "$($Y '#206' --tracker "$W")" ]; ok $? 0 "a Ports row (#206) is never matched"
[ -z "$($Y T10 --tracker "$W")" ]; ok $? 0 "T10 skip row without a findings file prints nothing"
out="$($Y T10 --all --tracker "$W")"; printf '%s' "$out" | grep -q "YOLO status: skip" && ! printf '%s' "$out" | grep -q "findings/T10.md"; ok $? 0 "T10 --all prints the row without a findings file"
[ -z "$($Y T14 --tracker "$W")" ]; ok $? 0 "T14 todo row without a findings file prints nothing"
printf '# T13 finding\nSummary: researched only.\n' > "$B/findings/T13.md"
printf '%s' "$($Y T13 --tracker "$W")" | grep -q "findings/T13.md"; ok $? 0 "T13 todo row with a findings file prints"
[ -z "$($Y T11 --tracker "$W")" ]; ok $? 0 "T11 absent row prints nothing"
[ -z "$($Y T9 --tracker "$W/none")" ]; ok $? 0 "absent tracker prints nothing"
rm -f "$B/status.md"; [ -z "$($Y T9 --tracker "$W")" ]; ok $? 0 "absent status.md prints nothing"
echo "RESULT: $P passed, $F failed"; [ "$F" = 0 ]
