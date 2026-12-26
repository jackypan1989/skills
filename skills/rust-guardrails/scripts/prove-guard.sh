#!/usr/bin/env bash
# Prove a guard catches a real past mistake: check that HEAD passes, put the mistake
# back, check that the guard now fails for the expected reason, then restore HEAD.
#
#   prove-guard.sh <fix-commit | mistake.patch> <expected-text> -- <check command...>
#
#   <fix-commit>     the commit that fixed the mistake; its *.rs changes are reversed
#   <mistake.patch>  use this when the reversal conflicts: a patch that adds the mistake
#   <expected-text>  fixed string the guard prints, e.g. 'disallowed method `std::env::var`'
#
# Needs a clean tree with the guard committed. Reuses the existing target/ directory.
# Exit: 0 proven, 1 not proven, 2 could not run the proof.
set -uo pipefail

usage() { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; }
case "${1-}" in -h|--help) usage; exit 0 ;; esac
[[ $# -ge 4 && $3 == -- && -n $2 ]] || { usage >&2; exit 2; }
mistake=$1 expected=$2; shift 3

patch=$(mktemp) out=$(mktemp) applied=0
if [[ -f $mistake ]]; then
  cat -- "$mistake" >"$patch"; reverse=()
else
  sha=$(git rev-parse --verify --quiet "$mistake^{commit}") || { echo "not a commit or file: $mistake" >&2; exit 2; }
  # First parent, so a merge commit reverses everything the merge brought in.
  git diff --binary "$sha^1" "$sha" -- ':(top)*.rs' >"$patch" || exit 2
  reverse=(-R)
fi
start=$PWD
cd "$(git rev-parse --show-toplevel)" || exit 2

restore() {
  [[ $applied == 1 ]] && git reset --hard --quiet HEAD
  rm -f "$patch" "$out"
}
trap restore EXIT
trap 'exit 2' INT TERM HUP

[[ -z $(git status --porcelain --untracked-files=no) ]] || { echo "commit or stash your changes first" >&2; exit 2; }
[[ -s $patch ]] || { echo "nothing to apply: no *.rs changes in $mistake" >&2; exit 2; }

run() { (cd "$start" && "$@") >"$out" 2>&1; }

echo "== HEAD must pass: $*"
if ! run "$@"; then
  tail -20 "$out"
  echo "NOT PROVEN: the check already fails on HEAD, so a failure would prove nothing" >&2; exit 1
fi

git apply --check --index ${reverse[@]+"${reverse[@]}"} "$patch" || {
  echo "the mistake no longer applies; write it by hand as a patch and pass that file" >&2; exit 2; }
applied=1
git apply --index ${reverse[@]+"${reverse[@]}"} "$patch" || exit 2

echo "== mistake restored, must fail with: $expected"
if run "$@"; then
  echo "NOT PROVEN: the check passes with the mistake in place" >&2; exit 1
fi
if ! grep -F -- "$expected" "$out"; then
  tail -20 "$out"
  echo "NOT PROVEN: the check failed, but not with the expected text" >&2; exit 1
fi
echo "PROVEN"
