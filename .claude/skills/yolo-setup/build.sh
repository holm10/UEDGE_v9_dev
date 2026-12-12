#!/bin/bash
# Helper of the `yolo-setup` skill (and of yolo-fix, yolo-port, yolo-tag): builds the YOLO worktree's UEDGE into its
# venv and runs the smoke test.
#
#   build.sh serial|omp [--dry-run] [--python PY] [--opt OPTION]...
#
#   serial  -> <worktree>/.venv      pip install . -C --build-option=--serial   (what the guarded CI builds)
#   omp     -> <worktree>/.venv-omp  pip install .                              (OpenMP, the default build)
#   --opt   adds -C --build-option=--<OPTION> (debug, checkbounds, noopt, noclean, coverage); repeatable
#   --python  the interpreter that creates a missing venv (default python3; the existing venvs use 3.13)
#   --dry-run prints the commands and runs nothing
#
# macOS: CC is an OpenMP-capable clang (/opt/homebrew/opt/llvm/bin/clang; Apple clang has no OpenMP) and LDFLAGS
# points at libomp (/opt/homebrew/opt/libomp/lib, or llvm's own lib where libomp.dylib also lives). The variables are
# set inside this script, since the permission check refuses `VAR=... cmd` prefixes on the command line.
# The smoke test runs with python -I from an empty scratch directory, so no .uedgerc.py is executed.
set -eu
MODE=${1:-}
shift || true
DRY=0
PY=python3
OPTS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --python) PY=$2; shift ;;
    --opt) OPTS+=("-C" "--build-option=--$2"); shift ;;
    *) echo "build.sh: unknown argument $1" >&2; exit 2 ;;
  esac
  shift
done
WT=$(cd "$(dirname "$0")/../../.." && pwd)
case "$MODE" in
  serial) VENV="$WT/.venv"; OPTS=("-C" "--build-option=--serial" ${OPTS[@]+"${OPTS[@]}"}) ;;
  omp) VENV="$WT/.venv-omp" ;;
  *) echo "usage: build.sh serial|omp [--dry-run] [--python PY] [--opt OPTION]..." >&2; exit 2 ;;
esac
if [ "$(uname)" = Darwin ]; then
  export CC=/opt/homebrew/opt/llvm/bin/clang
  if [ -d /opt/homebrew/opt/libomp/lib ]; then
    export LDFLAGS=-L/opt/homebrew/opt/libomp/lib
  else
    export LDFLAGS=-L/opt/homebrew/opt/llvm/lib
  fi
fi
export FC=gfortran
export PATH="$VENV/bin:$PATH"   # the Makefile calls python and Forthon from PATH: the venv's
say() { echo "+ $*"; }
if [ ! -x "$VENV/bin/python" ]; then
  say "$PY -m venv $VENV"
  say "$VENV/bin/pip install -q --upgrade pip 'setuptools>=61' 'forthon>=0.10.7' numpy h5py"
  if [ $DRY = 0 ]; then
    "$PY" -m venv "$VENV"
    "$VENV/bin/pip" install -q --upgrade pip "setuptools>=61" "forthon>=0.10.7" numpy h5py
  fi
fi
# --no-build-isolation builds against the venv's own setuptools/Forthon/numpy (one set of build dependencies for
# builds that are compared with each other); a venv made without them gets them first
if [ -x "$VENV/bin/python" ] && ! "$VENV/bin/python" -c "import setuptools, Forthon, numpy" 2>/dev/null; then
  say "$VENV/bin/pip install -q 'setuptools>=61' 'forthon>=0.10.7' numpy"
  [ $DRY = 1 ] || "$VENV/bin/pip" install -q "setuptools>=61" "forthon>=0.10.7" numpy
fi
say "cd $WT"
say "CC=${CC:-} LDFLAGS=${LDFLAGS:-} $VENV/bin/pip install -v --no-build-isolation --no-deps . ${OPTS[*]+${OPTS[*]}}"
SMOKE=$(mktemp -d)
say "cd $SMOKE && OMP_NUM_THREADS=1 $VENV/bin/python -I -c 'import uedge; from uedge import bbb; print(bbb.uedge_ver)'"
if [ $DRY = 1 ]; then
  rmdir "$SMOKE"
  exit 0
fi
cd "$WT" || exit 1
mkdir -p "$WT/.claude/work/builds"   # not .../build: make clean deletes every directory named build
LOG="$WT/.claude/work/builds/build-$MODE.log"   # gitignored
if ! "$VENV/bin/pip" install -v --no-build-isolation --no-deps . ${OPTS[@]+"${OPTS[@]}"} > "$LOG" 2>&1; then
  echo "BUILD FAILED ($MODE); first errors from $LOG:"
  grep -n -m 10 -E "Error|error:" "$LOG" || tail -30 "$LOG"
  exit 1
fi
echo "build ok ($MODE), log $LOG"
cd "$SMOKE" || exit 1
OMP_NUM_THREADS=1 "$VENV/bin/python" -I -c "import uedge; from uedge import bbb; print('smoke ok:', bbb.uedge_ver[0].decode().strip(), uedge.__file__)"
cd "$WT" || exit 1
rmdir "$SMOKE"
