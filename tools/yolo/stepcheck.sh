#!/bin/bash
# The per-step check of a YOLO interface-layer refactor step (T481 C0; interface-layer.md §§ 7.2-7.4, § 10.1).
#
#   tools/yolo/stepcheck.sh <A python> <B python> <out dir> [--variants v1,v2] [--set stmt]... [--notime]
#                           [--omp-a <A omp python> --omp-b <B omp python>]
#
#   1. yldot_bit.py: start-state yldot and Jacobian, A against B, on the five cases and the step's variants
#      (level B: BITWISE; levels N and R: the round-off bound is printed for every differing case);
#   2. reach.py on the B tree (lint, window), when the B python's tree is this worktree;
#   3. rhstime.py serial (and omp when --omp-a/--omp-b are given): ABAB, the +3 % per-step budget;
#   4. with --omp-a/--omp-b also yldot_bit.py on the OpenMP builds (before/after on the default build, § 7.4).
# Writes <out dir>/{bit,bit-omp,reach,time}/ and <out dir>/summary.txt. Exit 0 when every part passed.
set -eu
if [ $# -lt 3 ]; then
  echo "usage: stepcheck.sh <A python> <B python> <out dir> [--variants LIST] [--set STMT]... [--notime] [--omp-a PY --omp-b PY]" >&2
  exit 2
fi
A=$1; B=$2; OUT=$3; shift 3
VARIANTS=""
SETS=()
TIME=1
OMPA=""; OMPB=""
while [ $# -gt 0 ]; do
  case "$1" in
    --variants) VARIANTS=$2; shift ;;
    --set) SETS+=("--set" "$2"); shift ;;
    --notime) TIME=0 ;;
    --omp-a) OMPA=$2; shift ;;
    --omp-b) OMPB=$2; shift ;;
    *) echo "stepcheck.sh: unknown argument $1" >&2; exit 2 ;;
  esac
  shift
done
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
SUM="$OUT/summary.txt"
: > "$SUM"
RC=0
echo "## yldot_bit (serial) A=$A B=$B variants=${VARIANTS:-none}" | tee -a "$SUM"
if python3 "$HERE/yldot_bit.py" --a "$A" --b "$B" --out "$OUT/bit" --variants "$VARIANTS" ${SETS[@]+"${SETS[@]}"} --jobs 6 \
    > "$OUT/bit.stdout" 2>&1; then :; else RC=1; fi
grep -v '^$' "$OUT/bit/summary.txt" | tee -a "$SUM" || true
if [ -n "$OMPA" ] && [ -n "$OMPB" ]; then
  echo "## yldot_bit (OpenMP builds, serial RHS and Jacobian in each)" | tee -a "$SUM"
  if python3 "$HERE/yldot_bit.py" --a "$OMPA" --b "$OMPB" --out "$OUT/bit-omp" ${SETS[@]+"${SETS[@]}"} --jobs 6 \
      > "$OUT/bit-omp.stdout" 2>&1; then :; else RC=1; fi
  grep -v '^$' "$OUT/bit-omp/summary.txt" | tee -a "$SUM" || true
fi
echo "## reach.py" | tee -a "$SUM"
python3 "$HERE/reach.py" --out "$OUT/reach" > "$OUT/reach.stdout" 2>&1 || RC=1
grep -E "REACH declarations|^Needed|^Given|^## Lint" "$OUT/reach/report.md" | tee -a "$SUM" || true
if [ $TIME = 1 ]; then
  echo "## rhstime serial" | tee -a "$SUM"
  python3 "$HERE/rhstime.py" run --a "$A" --b "$B" --out "$OUT/time" --mode serial > "$OUT/time-serial.stdout" 2>&1 || RC=1
  grep -E "^\||Verdict" "$OUT/time/report-serial.md" | tee -a "$SUM" || true
  if [ -n "$OMPA" ] && [ -n "$OMPB" ]; then
    echo "## rhstime omp" | tee -a "$SUM"
    python3 "$HERE/rhstime.py" run --a "$OMPA" --b "$OMPB" --out "$OUT/time" --mode omp > "$OUT/time-omp.stdout" 2>&1 || RC=1
    grep -E "^\||Verdict" "$OUT/time/report-omp.md" | tee -a "$SUM" || true
  fi
fi
echo "stepcheck exit $RC" | tee -a "$SUM"
exit $RC
