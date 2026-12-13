#!/bin/bash
# The per-step check of a YOLO interface-layer refactor step (T481 C0; interface-layer.md § 7.2 tools, § 7.4 accept
# criteria, § 10.1 budget).
#
#   tools/yolo/stepcheck.sh <A python> <B python> <out dir> [--variants v1,v2] [--set stmt]... [--notime]
#                           [--omp-a <A omp python> --omp-b <B omp python>]
#
#   1. yldot_bit.py: start-state yldot and Jacobian, A against B, on the five cases and the step's variants
#      (level B: BITWISE; a differing case prints the round-off bound, which covers yldot only);
#   2. with --omp-a/--omp-b: yldot_bit.py on the OpenMP builds (their serial pandf and Jacobian, one thread), and
#      rhsomp.py on both OpenMP builds (parallel RHS against serial in one process, 1, 2 and 4 threads, the default
#      chunk layout and Nxchunks = Nychunks = 3 with Nxptchunks = 1). B passes when every case that passes on A
#      passes on B (a case failing on A, the T53 standin_dnull_imp2 race, is listed for both);
#   3. reach.py --defaults on this worktree (lint, STAGE use, window at the .v defaults, xrinc_jac rules);
#   4. rhstime.py serial (and omp with the OpenMP builds): ABAB, the +3 % per-step budget.
# Not run here: the level-N rerun with --nofma builds (build both with --nofma, then run this script on them) and the
# OpenMP Jacobian against serial (rhsomp's steps include the parallel Jacobian only through jaccheck; § 7.4 at the
# ticket end). Writes <out dir>/{bit,bit-omp,rhsomp-*,reach,time}/ and summary.txt. Exit 0 when every part passed.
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
if [ -n "$OMPA" ] && [ -n "$OMPB" ]; then
  ST=/Users/holma/Documents/uedge/src/uedge-wt/data/T455/v2.0/states
  LIM=limiter_d=/Users/holma/Documents/uedge/src/uedge-wt/data/T455/v1.0/states-lim/limiter_d/prepare/start_state.h5
  for lay in default c33x1; do
    LS=()
    if [ $lay = c33x1 ]; then LS=(--set ppp.Nxchunks=3 --set ppp.Nychunks=3 --set ppp.Nxptchunks=1); fi
    for side in a b; do
      if [ $side = a ]; then PY=$OMPA; else PY=$OMPB; fi
      python3 "$HERE/rhsomp.py" run --omp "$PY" --out "$OUT/rhsomp-$lay-$side" --threads 1,2,4 --repeats 1 \
          --states "$ST" --state "$LIM" ${LS[@]+"${LS[@]}"} ${SETS[@]+"${SETS[@]}"} --jobs 1 \
          > "$OUT/rhsomp-$lay-$side.stdout" 2>&1 || true
    done
    echo "## rhsomp $lay (A then B)" | tee -a "$SUM"
    if python3 - "$OUT/rhsomp-$lay-a/report.md" "$OUT/rhsomp-$lay-b/report.md" <<'PYEOF' | tee -a "$SUM"
import sys
def fails(p):
    bad, seen = set(), set()
    for ln in open(p):
        if ln.startswith("## Runs"):
            break    # only the summary table (case, threads, ...), not the per-run step tables
        c = [x.strip() for x in ln.split("|")]
        if len(c) > 7 and c[2].isdigit():
            seen.add(c[1])
            if c[4] != "0" or c[6] != "0":
                bad.add(c[1])
    return seen, bad
sa, fa = fails(sys.argv[1]); sb, fb = fails(sys.argv[2])
new = sorted((fb - fa) | (sa - sb))
print("A fails: %s; B fails: %s; new on B: %s" % (sorted(fa) or "none", sorted(fb) or "none", new or "none"))
sys.exit(1 if new else 0)
PYEOF
    then :; else RC=1; fi
  done
fi
echo "## reach.py" | tee -a "$SUM"
python3 "$HERE/reach.py" --defaults --out "$OUT/reach" > "$OUT/reach.stdout" 2>&1 || RC=1
grep -E "REACH declarations|^Needed|^Given|^## Lint|reproduced" "$OUT/reach/report.md" | tee -a "$SUM" || true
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
