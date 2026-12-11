#!/bin/bash
# Source-only snapshot commits and tags (tracker T407).
#
# A snapshot is a new commit holding the tree of a v9-develop commit without the development and process layer
# (EXCLUDED below: the AI layer, CI, the test suites, the repository tools and the working documents), so that
# `git diff src/<a> src/<b>` between two snapshot tags shows only the product source that changed between their
# source commits. Each snapshot's parent is the previous snapshot (--parent), so the tags form a chain. The commit is
# reproducible: its author and committer are the source commit's committer, with its date, and --check rebuilds a
# tag's commit and compares the ids.
#
# Usage (from anywhere in the checkout; nothing is pushed, the push command is printed):
#   tools/source_snapshot.sh <source-commit> <point> [--parent <src/* tag>] [--tag]
#       <point> is pre-<KEY> or post-<KEY> (e.g. pre-T107). Without --tag it only prints the snapshot commit id.
#       With --tag it makes the annotated tag src/v<VERSION>-<point>, VERSION being src/uedge/VERSION at the source.
#   tools/source_snapshot.sh --check <src/* tag>
#       Exit 0 when the tag's commit is exactly what this tool builds from the commit's own trailers.
#
# Refuses: a source commit that is not an ancestor of origin/v9-develop (fetch first), a source without
# src/uedge/VERSION, a malformed point, a --parent that is not a local src/* snapshot tag or whose source is not an
# ancestor of the new source, and a tag name that exists locally or on origin (tags are never moved or reused).
set -eu

BASE_REF="origin/v9-develop"
EXCLUDED=(.claude CLAUDE.md .mcp.json .githooks .github tests tools docs logs)

die() { echo "source_snapshot: $*" >&2; exit 1; }

top=$(git rev-parse --show-toplevel) || die "not inside a git checkout"
cd "$top" || exit 1

trailer() {  # trailer <commit> <key>: the value of a trailer line of the commit's message
    git log -1 --format=%B "$1" | sed -n "s/^$2: //p" | head -n 1
}

# build_commit <source sha> <point> <parent tag or empty>: print the snapshot commit id (creates the object only).
build_commit() {
    local src=$1 point=$2 ptag=$3 pcommit="" psrc="" version tree idx log pargs
    version=$(git show "$src:src/uedge/VERSION" | tr -d '[:space:]')
    if [ -n "$ptag" ]; then
        pcommit=$(git rev-parse --verify -q "refs/tags/$ptag^{commit}") || die "parent $ptag is not a local tag"
        psrc=$(trailer "$pcommit" Source-commit)
        [ -n "$psrc" ] || die "parent $ptag is not a snapshot (no Source-commit trailer)"
        [ "$psrc" != "$src" ] || die "parent $ptag already snapshots $src"
        git merge-base --is-ancestor "$psrc" "$src" || die "parent $ptag's source $psrc is not an ancestor of $src"
    fi
    pargs=()
    if [ -n "$pcommit" ]; then pargs=(-p "$pcommit"); fi
    idx=$(mktemp "${TMPDIR:-/tmp}/source_snapshot.XXXXXX")
    rm -f "$idx"
    GIT_INDEX_FILE=$idx git read-tree "$src"
    GIT_INDEX_FILE=$idx git rm -r -q -f --cached --ignore-unmatch -- "${EXCLUDED[@]}"
    tree=$(GIT_INDEX_FILE=$idx git write-tree)
    rm -f "$idx"
    {
        echo "Source-only snapshot of $(git rev-parse --short=12 "$src") ($point, VERSION $version)"
        echo
        echo "The tree of $src without: ${EXCLUDED[*]}."
        echo "VERSION is src/uedge/VERSION at the source commit, not a release tag."
        if [ -n "$ptag" ]; then
            echo
            echo "First-parent commits since $ptag (source $psrc) that change the snapshot's paths:"
            log=$(git log --first-parent --abbrev=12 --format='%h %s' "$psrc..$src" -- . "${EXCLUDED[@]/#/:!}")
            echo "${log:-(none)}"
        fi
        echo
        echo "Source-commit: $src"
        echo "Snapshot-point: $point"
        echo "Snapshot-parent: ${ptag:-none}"
    } > "${TMPDIR:-/tmp}/source_snapshot.msg.$$"
    GIT_AUTHOR_NAME=$(git log -1 --format=%cn "$src") GIT_AUTHOR_EMAIL=$(git log -1 --format=%ce "$src") \
    GIT_AUTHOR_DATE=$(git log -1 --format=%cI "$src") GIT_COMMITTER_NAME=$(git log -1 --format=%cn "$src") \
    GIT_COMMITTER_EMAIL=$(git log -1 --format=%ce "$src") GIT_COMMITTER_DATE=$(git log -1 --format=%cI "$src") \
        git commit-tree "$tree" ${pargs[@]+"${pargs[@]}"} -F "${TMPDIR:-/tmp}/source_snapshot.msg.$$"
    rm -f "${TMPDIR:-/tmp}/source_snapshot.msg.$$"
}

tag_name() {  # tag_name <source sha> <point>
    echo "src/v$(git show "$1:src/uedge/VERSION" | tr -d '[:space:]')-$2"
}

if [ "${1:-}" = "--check" ]; then
    [ $# -eq 2 ] || die "usage: --check <src/* tag>"
    tag=$2
    [[ $tag == src/* ]] || die "$tag is not a src/* tag"
    commit=$(git rev-parse --verify -q "refs/tags/$tag^{commit}") || die "no local tag $tag"
    src=$(trailer "$commit" Source-commit); point=$(trailer "$commit" Snapshot-point)
    ptag=$(trailer "$commit" Snapshot-parent)
    [ -n "$src" ] && [ -n "$point" ] && [ -n "$ptag" ] || die "$tag's commit lacks the snapshot trailers"
    [ "$ptag" = none ] && ptag=""
    [ "$(tag_name "$src" "$point")" = "$tag" ] || die "$tag is not the name of its source and point"
    rebuilt=$(build_commit "$src" "$point" "$ptag")
    if [ "$rebuilt" = "$commit" ]; then
        echo "source_snapshot: $tag OK ($commit, source $src)"
        exit 0
    fi
    die "$tag points at $commit, but its trailers rebuild $rebuilt"
fi

[ $# -ge 2 ] || die "usage: <source-commit> <point> [--parent <src/* tag>] [--tag] | --check <src/* tag>"
src=$(git rev-parse --verify -q "$1^{commit}") || die "unknown commit $1"
point=$2; shift 2
ptag=""; do_tag=0
while [ $# -gt 0 ]; do
    case $1 in
        --parent) [ $# -ge 2 ] || die "--parent needs a tag"; ptag=$2; shift 2 ;;
        --tag) do_tag=1; shift ;;
        *) die "unknown argument $1" ;;
    esac
done
[[ $point =~ ^(pre|post)-[A-Za-z0-9]+$ ]] || die "point $point is not pre-<KEY> or post-<KEY>"
if [ -n "$ptag" ]; then [[ $ptag == src/* ]] || die "--parent $ptag is not a src/* tag"; fi
git rev-parse --verify -q "$BASE_REF" > /dev/null || die "no $BASE_REF (git fetch origin)"
git merge-base --is-ancestor "$src" "$BASE_REF" || die "$src is not an ancestor of $BASE_REF"
git cat-file -e "$src:src/uedge/VERSION" 2> /dev/null || die "$src has no src/uedge/VERSION"
name=$(tag_name "$src" "$point")
git check-ref-format "refs/tags/$name" || die "$name is not a valid tag name"
if git rev-parse --verify -q "refs/tags/$name" > /dev/null; then die "tag $name exists locally"; fi
remote=$(git ls-remote --tags origin "refs/tags/$name") || die "cannot list origin's tags"
[ -z "$remote" ] || die "tag $name exists on origin"

commit=$(build_commit "$src" "$point" "$ptag")
if [ $do_tag -eq 0 ]; then
    echo "$commit"
    exit 0
fi
git tag -a "$name" -m "$(git log -1 --format=%s "$commit")" -m "Source-commit: $src" "$commit"
echo "source_snapshot: tagged $name -> $commit"
echo "push with: git push origin refs/tags/$name"
