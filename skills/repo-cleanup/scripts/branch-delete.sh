#!/usr/bin/env bash
#
# branch-delete.sh: delete one local branch of the repository that contains the current directory,
# and say what the deletion did.
#
#   branch-delete.sh <full ref> <approved tip>
#
# The ref is under `refs/heads/`, and the tip is the full commit ID shown in the proposal.
# It runs `LC_ALL=C git branch -D -- <short name>` once, and only when the ref still holds the approved tip.
# It reads Git's answer itself, so a host that rewrites commands or filters their output cannot hide it.
#
# Output, with tabs between fields:
#   config<TAB><key><TAB><value>   a `branch.<name>.*` setting found before the deletion
#   left<TAB><key><TAB><value>     such a setting that is still there afterwards
# and as the last line one verdict:
#   DELETED<TAB><ref><TAB><commit>      the ref is gone, Git named the approved commit, and no setting is left
#   CONFIG-LEFT<TAB><ref><TAB><commit>  the ref is gone and Git named the approved commit, but settings are left
#   UNVERIFIED<TAB><ref><TAB><reason>   the ref is gone, but Git did not name the approved commit
#   FAILED<TAB><ref><TAB><reason>       the ref is still there, or was not there to begin with
# Git's own messages go to standard error.
#
# Exit status: 0 `DELETED`; 1 any other verdict; 2 usage error, with nothing on standard output.

set -u
LC_ALL=C
export LC_ALL
TAB=$(printf '\t')
NL='
'

G() { git --no-optional-locks --no-replace-objects -c core.fsmonitor=false "$@"; }

usage() {
  sed -n '3,22p' "$0" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

[ $# -eq 2 ] || usage
ref=$1
tip=$2
case $ref in refs/heads/?*) ;; *) usage ;; esac
case $tip in *[!0-9a-f]*) usage ;; esac
[ ${#tip} -eq 40 ] || [ ${#tip} -eq 64 ] || usage
name=${ref#refs/heads/}

verdict() {
  printf '%s\t%s\t%s\n' "$1" "$ref" "$2"
  [ "$1" = DELETED ] && exit 0
  exit 1
}

# One line `<key><TAB><value>` for every setting of this branch in the repository's own configuration file,
# the only one that `git branch -D` edits.
settings() {
  local key rest value seen=
  while IFS= read -r -d '' key; do
    case $key in "branch.$name."*) ;; *) continue ;; esac
    rest=${key#"branch.$name."}
    case $rest in *.*) continue ;; esac
    case "$NL$seen" in *"$NL$key$NL"*) continue ;; esac
    seen="$seen$key$NL"
    value=$(G config --local --get "$key")
    printf '%s\t%s\n' "$key" "${value//[$TAB$NL]/ }"
  done < <(G config --local -z --name-only --get-regexp '^branch\.' 2>/dev/null)
}

found=$(G rev-parse -q --verify "$ref")
[ -n "$found" ] || verdict FAILED "no such ref; nothing was deleted"
[ "$found" = "$tip" ] || verdict FAILED "the tip is $found, not the approved commit; nothing was deleted"

before=$(settings)
[ -z "$before" ] || printf '%s\n' "$before" | sed "s/^/config$TAB/"

out=$(git branch -D -- "$name" 2>&1)
status=$?
[ -z "$out" ] || printf '%s\n' "$out" >&2

if G show-ref --verify --quiet "$ref"; then
  verdict FAILED "Git refused (exit $status) and the branch is still there: $(printf '%s' "$out" | head -n 1 | tr '\t' ' ')"
fi

was=$(printf '%s\n' "$out" | sed -n 's/^Deleted branch .* (was \([0-9a-f]\{4,\}\))\.$/\1/p' | tail -n 1)
named=
[ -z "$was" ] || named=$(G rev-parse -q --verify "$was^{commit}")
if [ "$status" -ne 0 ] || [ "$named" != "$tip" ]; then
  verdict UNVERIFIED "the branch is gone, but Git (exit $status) named '${named:-$was}' as the deleted commit, not the approved one"
fi

after=$(settings)
if [ -n "$after" ]; then
  printf '%s\n' "$after" | sed "s/^/left$TAB/"
  verdict CONFIG-LEFT "$tip"
fi
verdict DELETED "$tip"
