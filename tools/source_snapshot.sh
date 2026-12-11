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
#       Exit 0 when the tag's commit is exactly what this tool builds from the commit's own trailers, its
#       Snapshot-format is this tool's, its source is an ancestor of origin/v9-develop and its parent is the parent
#       tag's commit. It is local: it proves the local tag is reproducible. That origin holds the same tag id is
#       `git ls-remote origin refs/tags/<tag>`'s job.
#
# Refuses: a source commit that is not an ancestor of origin/v9-develop (fetch first), a source without
# src/uedge/VERSION, a malformed point, a --parent that is not a local src/* snapshot tag or whose source is not an
# ancestor of the new source, and a tag name that exists locally or on origin (tags are never moved or reused).
# Every git step that builds the snapshot is checked, and the written tree is verified to hold none of EXCLUDED.
set -eu

BASE_REF="origin/v9-develop"
# Any change to EXCLUDED or to the message format of build_commit changes every snapshot id: bump FORMAT with it.
# --check refuses a tag whose Snapshot-format trailer is not FORMAT.
FORMAT=1
EXCLUDED=(.claude CLAUDE.md .mcp.json .githooks .github tests tools docs logs)

die() { printf 'source_snapshot: %s\n' "$*" >&2; exit 1; }

# git with the user config that would change a commit id or a log text pinned.
g() { git -c i18n.commitEncoding=UTF-8 -c i18n.logOutputEncoding=UTF-8 -c core.quotePath=false "$@"; }

top=$(git rev-parse --show-toplevel) || die "not inside a git checkout"
cd "$top" || exit 1

tmpd=$(mktemp -d "${TMPDIR:-/tmp}/source_snapshot.XXXXXX") || die "cannot make a temporary directory"
trap 'rm -rf "$tmpd"' EXIT

trailer() {  # trailer <commit> <key>: the value of a trailer line of the commit's message
    local msg
    msg=$(g log -1 --no-show-signature --format=%B "$1") || die "cannot read commit $1"
    printf '%s\n' "$msg" | sed -n "s/^$2: //p" | head -n 1
}

# build_commit <source sha> <point> <parent tag or empty>: print the snapshot commit id (creates the object only).
# Runs in $(...), where set -e does not act: every step ends in || die.
build_commit() {
    local src=$1 point=$2 ptag=$3 pcommit="" psrc="" version tree idx msg log pargs x cn ce cd short
    version=$(g show "$src:src/uedge/VERSION") || die "cannot read VERSION of $src"
    version=$(printf '%s' "$version" | tr -d '[:space:]')
    if [ -n "$ptag" ]; then
        pcommit=$(git rev-parse --verify -q "refs/tags/$ptag^{commit}") || die "parent $ptag is not a local tag"
        psrc=$(trailer "$pcommit" Source-commit) || exit 1
        [ -n "$psrc" ] || die "parent $ptag is not a snapshot (no Source-commit trailer)"
        [ "$psrc" != "$src" ] || die "parent $ptag already snapshots $src"
        git merge-base --is-ancestor "$psrc" "$src" || die "parent $ptag's source $psrc is not an ancestor of $src"
    fi
    pargs=()
    if [ -n "$pcommit" ]; then pargs=(-p "$pcommit"); fi
    idx=$tmpd/index.$$
    msg=$tmpd/msg.$$
    rm -f "$idx" "$msg"
    GIT_INDEX_FILE=$idx g read-tree "$src" || die "git read-tree $src failed"
    GIT_INDEX_FILE=$idx g rm -r -q -f --cached --ignore-unmatch -- "${EXCLUDED[@]}" || die "git rm of the excluded paths failed"
    tree=$(GIT_INDEX_FILE=$idx g write-tree) || die "git write-tree failed"
    [[ $tree =~ ^[0-9a-f]{40}$ ]] || die "write-tree gave no tree id"
    for x in "${EXCLUDED[@]}"; do
        log=$(g ls-tree --name-only "$tree" -- "$x") || die "git ls-tree $tree failed"
        [ -z "$log" ] || die "the snapshot tree $tree still holds $x"
    done
    short=$(git rev-parse --short=12 "$src") || die "cannot abbreviate $src"
    {
        printf '%s\n' "Source-only snapshot of $short ($point, VERSION $version)"
        printf '\n'
        printf '%s\n' "The tree of $src without: ${EXCLUDED[*]}."
        printf '%s\n' "VERSION is src/uedge/VERSION at the source commit, not a release tag."
        if [ -n "$ptag" ]; then
            printf '\n'
            printf '%s\n' "First-parent commits since $ptag (source $psrc) that change the snapshot's paths:"
            log=$(g log --no-show-signature --first-parent --abbrev=12 --format='%h %s' "$psrc..$src" -- . "${EXCLUDED[@]/#/:!}") \
                || die "git log of the commit list failed"
            printf '%s\n' "${log:-(none)}"
        fi
        printf '\n'
        printf '%s\n' "Source-commit: $src"
        printf '%s\n' "Snapshot-point: $point"
        printf '%s\n' "Snapshot-parent: ${ptag:-none}"
        printf '%s\n' "Snapshot-format: $FORMAT"
    } > "$msg" || die "cannot write the commit message"
    cn=$(g log -1 --no-show-signature --format=%cn "$src") || die "cannot read the committer of $src"
    ce=$(g log -1 --no-show-signature --format=%ce "$src") || die "cannot read the committer of $src"
    cd=$(g log -1 --no-show-signature --format=%cI "$src") || die "cannot read the date of $src"
    x=$(GIT_AUTHOR_NAME=$cn GIT_AUTHOR_EMAIL=$ce GIT_AUTHOR_DATE=$cd GIT_COMMITTER_NAME=$cn \
        GIT_COMMITTER_EMAIL=$ce GIT_COMMITTER_DATE=$cd \
        g commit-tree "$tree" ${pargs[@]+"${pargs[@]}"} -F "$msg") || die "git commit-tree failed"
    [[ $x =~ ^[0-9a-f]{40}$ ]] || die "commit-tree gave no commit id"
    printf '%s\n' "$x"
}

tag_name() {  # tag_name <source sha> <point>
    local v
    v=$(g show "$1:src/uedge/VERSION") || die "cannot read VERSION of $1"
    printf 'src/v%s-%s\n' "$(printf '%s' "$v" | tr -d '[:space:]')" "$2"
}

if [ "${1:-}" = "--check" ]; then
    [ $# -eq 2 ] || die "usage: --check <src/* tag>"
    tag=$2
    [[ $tag == src/* ]] || die "$tag is not a src/* tag"
    commit=$(git rev-parse --verify -q "refs/tags/$tag^{commit}") || die "no local tag $tag"
    src=$(trailer "$commit" Source-commit) || exit 1
    point=$(trailer "$commit" Snapshot-point) || exit 1
    ptag=$(trailer "$commit" Snapshot-parent) || exit 1
    fmt=$(trailer "$commit" Snapshot-format) || exit 1
    [ -n "$src" ] && [ -n "$point" ] && [ -n "$ptag" ] || die "$tag's commit lacks the snapshot trailers"
    [ "$fmt" = "$FORMAT" ] || die "$tag has Snapshot-format '${fmt:-none}', this tool builds format $FORMAT"
    [ "$ptag" = none ] && ptag=""
    name=$(tag_name "$src" "$point") || exit 1
    [ "$name" = "$tag" ] || die "$tag is not the name of its source and point"
    git rev-parse --verify -q "$BASE_REF" > /dev/null || die "no $BASE_REF (git fetch origin)"
    git merge-base --is-ancestor "$src" "$BASE_REF" || die "source $src of $tag is not an ancestor of $BASE_REF"
    if [ -n "$ptag" ]; then
        pc=$(git rev-parse --verify -q "refs/tags/$ptag^{commit}") || die "parent tag $ptag is not a local tag"
        actual=$(git rev-parse --verify -q "$commit^1") || die "$tag has no parent, its trailers name $ptag"
        [ "$actual" = "$pc" ] || die "$tag's parent is $actual, not $ptag ($pc)"
    fi
    rebuilt=$(build_commit "$src" "$point" "$ptag") || exit 1
    [[ $rebuilt =~ ^[0-9a-f]{40}$ ]] || die "rebuild gave no commit id"
    if [ "$rebuilt" = "$commit" ]; then
        printf 'source_snapshot: %s OK (%s, source %s)\n' "$tag" "$commit" "$src"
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
name=$(tag_name "$src" "$point") || exit 1
git check-ref-format "refs/tags/$name" || die "$name is not a valid tag name"
if git rev-parse --verify -q "refs/tags/$name" > /dev/null; then die "tag $name exists locally"; fi
remote=$(git ls-remote --tags origin "refs/tags/$name") || die "cannot list origin's tags"
[ -z "$remote" ] || die "tag $name exists on origin"

commit=$(build_commit "$src" "$point" "$ptag") || exit 1
[[ $commit =~ ^[0-9a-f]{40}$ ]] || die "build gave no commit id"
if [ $do_tag -eq 0 ]; then
    printf '%s\n' "$commit"
    exit 0
fi
subject=$(g log -1 --no-show-signature --format=%s "$commit") || die "cannot read the snapshot subject"
git tag -a "$name" -m "$subject" \
    -m "VERSION is src/uedge/VERSION at the source commit, not a release tag." \
    -m "Source-commit: $src" "$commit" || die "git tag failed"
printf 'source_snapshot: tagged %s -> %s\n' "$name" "$commit"
printf 'push with: git push origin refs/tags/%s\n' "$name"
