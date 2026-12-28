#!/usr/bin/env bash
# Update the gh-pages branch, which GitHub Pages serves.
#   push_pages.sh stage <dir>  write the files to serve into an empty directory, for a preview
#   push_pages.sh deploy       replace the site root with this checkout's commit, keeping the pr-* previews
#   push_pages.sh clean <N>    remove the preview of pull request N
# Merging a pull request starts both at once. When the other run pushes first this push is rejected, so each try starts
# again from the branch as it is by then.
set -euo pipefail

mode=${1:-} arg=${2:-}
[[ $mode == deploy || ($mode == stage && -n $arg) || ($mode == clean && $arg =~ ^[0-9]+$) ]] ||
  { echo "usage: $0 stage <dir> | deploy | clean <N>" >&2; exit 2; }
root=$(git rev-parse --show-toplevel)
stage() { git -C "$root" archive HEAD -- . ':!.github' ':!tools' | tar -x -C "$1"; }
if [[ $mode == stage ]]; then mkdir -p "$arg"; stage "$arg"; exit 0; fi

pages=$(mktemp -d)/pages
trap 'git -C "$root" worktree remove --force "$pages" 2>/dev/null || true' EXIT
git -C "$root" fetch -q origin gh-pages
git -C "$root" worktree add -q --detach "$pages" FETCH_HEAD

for try in 1 2 3 4 5; do
  git -C "$pages" fetch -q origin gh-pages
  git -C "$pages" reset -q --hard FETCH_HEAD
  if [[ $mode == deploy ]]; then
    find "$pages" -mindepth 1 -maxdepth 1 ! -name .git ! -name 'pr-[0-9]*' -exec rm -rf {} +
    stage "$pages"
    message="Deploy main @ $(git -C "$root" rev-parse --short HEAD)"
  else
    rm -rf "$pages/pr-$arg"
    message="Clean preview for pr-$arg"
  fi
  git -C "$pages" add -A
  if git -C "$pages" diff --cached --quiet; then echo "nothing to change"; exit 0; fi
  git -C "$pages" commit -q -m "$message"
  if git -C "$pages" push -q origin HEAD:gh-pages; then echo "pushed: $message"; exit 0; fi
  echo "try $try was rejected"
  sleep $((try * 2))
done
exit 1
