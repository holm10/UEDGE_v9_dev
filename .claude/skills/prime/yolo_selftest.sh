#!/usr/bin/env bash
# Self-test of yolo_finding.py on a fixture tracker (T459): row + findings printed with the label; absent row, file
# and checkout print nothing. Usage: .claude/skills/prime/yolo_selftest.sh   Exit 0 = all passed.
set -u
D="$(cd "$(dirname "$0")" && pwd)"; Y="uv run -q $D/yolo_finding.py"
W="$(mktemp -d)"; B="$W/docs/T455-create-a-yolo-branch/yolo"; mkdir -p "$B/findings"
cat > "$B/status.md" <<'EOF'
| Ticket | Title | YOLO status | Commit | Guarded state when taken | Findings |
|---|---|---|---|---|---|
| T9 | Demo defect | done | abc1234 | open | findings/T9.md |
| T10 | No findings file | skip | - | open | - |
EOF
printf '# T9 finding\nSummary: fixed the demo.\nChecked: compiled\n' > "$B/findings/T9.md"
P=0; F=0
ok(){ if [ "$1" = "$2" ]; then P=$((P+1)); echo "PASS $3"; else F=$((F+1)); echo "FAIL $3"; fi; }
out="$($Y T9 --tracker "$W")"
for s in "YOLO finding, not verified by the guarded suite" "YOLO status: done" "commit: abc1234" "Summary: fixed the demo." "never as evidence"; do
  printf '%s' "$out" | grep -q "$s"; ok $? 0 "T9 prints: $s"
done
out="$($Y '#9' --tracker "$W")"; printf '%s' "$out" | grep -q "YOLO status: done"; ok $? 0 "#9 is the same key"
out="$($Y T10 --tracker "$W")"; printf '%s' "$out" | grep -q "YOLO status: skip" && ! printf '%s' "$out" | grep -q "findings/T10.md"; ok $? 0 "T10 row without a findings file"
[ -z "$($Y T11 --tracker "$W")" ]; ok $? 0 "T11 absent row prints nothing"
[ -z "$($Y T9 --tracker "$W/none")" ]; ok $? 0 "absent tracker prints nothing"
rm -f "$B/status.md"; [ -z "$($Y T9 --tracker "$W")" ]; ok $? 0 "absent status.md prints nothing"
echo "RESULT: $P passed, $F failed"; [ "$F" = 0 ]
