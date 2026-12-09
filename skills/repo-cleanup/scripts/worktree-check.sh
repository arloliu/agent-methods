#!/usr/bin/env bash
#
# worktree-check.sh: judge every worktree of the repository that contains the current directory,
# fix the surviving refs, compute the reflog-only sets, and print every worktree and branch operation.
# Read-only.
#
#   worktree-check.sh [--scope all|branches|worktrees|none] [--expect <checksum>]
#
# Standard input: one line `<full ref> <evidence code>` for every branch that has merge evidence
# and is not protected, a backup branch, or a symref, as in `refs/heads/feat/login ancestor`.
# The code is `ancestor`, `patch-per-commit`, or `patch-aggregate`.
# An empty input is valid.
#   --scope all        branches and worktrees may both be proposed (default)
#   --scope branches   no worktree will be removed, so every branch a worktree uses is in use
#   --scope worktrees  no branch will be deleted, so every ref survives
#   --scope none       neither: the request is about something else, such as residue
#   --expect <checksum>  print one line, `worktree-check unchanged` or a `DRIFT` line, and exit 0 or 1
#
# Output: the headings `Operations:`, `Kept:`, `Protected:`, `Not assessed:`, `Branches:`, `Reflog-only:`,
# and `Details:`, each followed by its lines or `none`, with tabs between fields,
# then `worktree-check done<TAB><checksum>`.
#
# Exit status: 0 finished; 1 `--expect` found a difference; 2 usage error or a wrong input line;
# 3 not assessed, with the reason on standard error.
# On 2 and 3 standard output stays empty.
#
# See references/worktree-checks.md for what each code means.

set -u
LC_ALL=C
export LC_ALL

TAB=$(printf '\t')
NL='
'

not_assessed() {
  printf 'not assessed: %s\n' "$1" >&2
  exit 3
}

usage() {
  sed -n '3,25p' "$0" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

G() { git --no-optional-locks --no-replace-objects -c core.fsmonitor=false "$@"; }

has_line() { printf '%s\n' "$1" | grep -qxF -e "$2"; }

# The rest of the line of $1 that starts with the word $2.
lookup() {
  local line
  while IFS= read -r line; do
    [ "${line%% *}" != "$2" ] || {
      printf '%s\n' "${line#* }"
      return
    }
  done <<<"$1"
}

# Physical path of a directory, or of a missing entry in an existing directory; otherwise the text as given.
canonical() {
  local p=$1 parent
  parent=${p%/*}
  if [ -d "$p" ]; then
    (cd "$p" 2>/dev/null && pwd -P) || printf '%s\n' "$p"
  elif [ -n "$parent" ] && [ "$parent" != "$p" ] && [ -d "$parent" ]; then
    printf '%s/%s\n' "$(cd "$parent" 2>/dev/null && pwd -P)" "${p##*/}"
  else
    printf '%s\n' "$p"
  fi
}

# A path as Git's C-style quoting writes it; unchanged when it has no special character.
cquote() {
  local s=$1 out='"' c n i
  case $s in
  *[![:print:]]* | *\"* | *\\*) ;;
  *)
    printf '%s' "$s"
    return
    ;;
  esac
  for ((i = 0; i < ${#s}; i++)); do
    c=${s:i:1}
    case $c in
    \") out+='\"' ;;
    \\) out+="\\\\" ;;
    "$NL") out+='\n' ;;
    "$TAB") out+='\t' ;;
    [[:print:]]) out+=$c ;;
    *)
      printf -v n '%d' "'$c"
      [ "$n" -lt 0 ] && n=$((n + 256))
      printf -v n '%03o' "$n"
      out+="\\$n"
      ;;
    esac
  done
  printf '%s"' "$out"
}

# The administrative directory whose `gitdir` file records this worktree path; fails unless exactly one does.
find_admin() {
  local want d g n=0
  want=$(canonical "$1")
  ADMIN=
  for d in "$COMMON"/worktrees/*; do
    [ -f "$d/gitdir" ] || continue
    g=$(cat "$d/gitdir" 2>/dev/null) || continue
    case $g in /*) ;; *) g=$d/$g ;; esac
    if [ "$(canonical "${g%/.git}")" = "$want" ]; then
      ADMIN=$d
      n=$((n + 1))
    fi
  done
  [ "$n" -eq 1 ]
}

# True when the nearest existing ancestor is a directory that can be listed and does not hold the next name.
confirmed_absent() {
  local p=$1 parent
  while :; do
    parent=${p%/*}
    [ -n "$parent" ] || parent=/
    [ -L "$p" ] && return 1
    if [ -e "$parent" ]; then
      [ -d "$parent" ] && ls -A "$parent" >/dev/null 2>&1 && [ ! -e "$p" ]
      return
    fi
    [ "$parent" != "$p" ] || return 1
    p=$parent
  done
}

# A Git query with NUL-separated output, printed as lines and closed by the line `ok` when Git succeeded.
# A newline inside a field becomes the byte 001.
query() { { G "$@" 2>/dev/null && printf 'ok\0'; } | tr '\n\0' '\001\n'; }

# Strip the closing `ok` from a query result held in $1 into REPLY; fails when Git had failed.
answered() {
  case $1 in
  ok) REPLY= ;;
  *"${NL}ok") REPLY=${1%"${NL}ok"} ;;
  *) return 1 ;;
  esac
}

result() {
  R_CLASS=$1
  R_CODE=$2
  R_NOTE=$3
}

# Standard input with $1 and a tab before every line.
labelled() {
  local line
  while IFS= read -r line; do printf '%s\t%s\n' "$1" "$line"; done
}

# The commits reachable from the IDs in $1 and from none of the IDs in $2, one ID per line in each.
unreached() {
  [ -n "$1" ] || return 0
  { printf '%s\n' "$1" | grep . && printf '%s\n' "$2" | sed -n 's/^./^&/p'; } | G rev-list --stdin
}

# Sections 1 to 3 of worktree-checks.md, except the three tests that need the surviving refs.
early_checks() {
  local i=$1 a f name c message
  find_admin "${W_PATH[$i]}" && W_ADMIN[i]=$ADMIN
  if [ "${W_LOCKED[$i]}" = 1 ]; then
    result kept locked "lock reason: ${W_REASON[$i]:-none given}"
    return
  fi
  a=${W_ADMIN[$i]}
  if [ -z "$a" ]; then
    result not-assessed unreadable "no single administrative directory records this path"
    return
  fi
  if ! { [ -r "$a" ] && [ -x "$a" ] && ls -A "$a" >/dev/null 2>&1; }; then
    result not-assessed unreadable "the administrative directory cannot be read"
    return
  fi
  for name in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD BISECT_LOG sequencer; do
    if [ -e "$a/$name" ]; then
      result kept in-progress "$name is present"
      return
    fi
  done
  for f in "$a"/* "$a"/.[!.]* "$a"/..?*; do
    [ -e "$f" ] || [ -L "$f" ] || continue
    case ${f##*/} in
    HEAD | ORIG_HEAD | FETCH_HEAD | COMMIT_EDITMSG | AUTO_MERGE | commondir | gitdir | index | logs | refs) ;;
    *)
      result kept private-state "unexpected entry in the administrative directory: ${f##*/}"
      return
      ;;
    esac
  done
  if [ -n "$(find "$a/refs" ! -type d 2>/dev/null | head -n 1)" ]; then
    result kept private-state "a per-worktree ref"
  elif [ -e "$a/logs" ] && [ "$(ls -A "$a/logs" 2>/dev/null)" != HEAD ]; then
    result kept private-state "a reflog other than HEAD's"
  elif ! W_HEAD[i]=$(G --git-dir="$a" rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null); then
    result kept private-state "HEAD does not resolve to a commit"
  elif ! G --git-dir="$a" diff-index --cached --quiet HEAD >/dev/null 2>&1; then
    result kept private-state "staged changes"
  elif [ -e "$a/COMMIT_EDITMSG" ]; then
    message=
    for c in "${W_HEAD[$i]}" $(G --git-dir="$a" reflog show --format=%H HEAD 2>/dev/null); do
      G cat-file commit "$c" 2>/dev/null | sed '1,/^$/d' | cmp -s - "$a/COMMIT_EDITMSG" && message=found
    done
    [ -n "$message" ] || result kept private-state "COMMIT_EDITMSG equals no commit message of this worktree"
  fi
}

# The three private-state tests that compare against the surviving refs.
late_private_state() {
  local i=$1 a=${W_ADMIN[$1]} undo tree='' need ids
  local keep="${W_HEAD[$1]}$NL$SURVIVING"
  undo=$(G --git-dir="$a" ls-files --resolve-undo 2>/dev/null) || {
    result kept private-state "resolve-undo records cannot be read"
    return
  }
  undo=$(printf '%s\n' "$undo" | awk '{print $2}')
  if [ -e "$a/AUTO_MERGE" ]; then
    if [ "$(G --git-dir="$a" cat-file -t AUTO_MERGE 2>/dev/null)" != tree ]; then
      result kept private-state "AUTO_MERGE is not a tree"
      return
    fi
    tree=$(G --git-dir="$a" rev-parse AUTO_MERGE)
  fi
  need=$(printf '%s\n%s\n' "$undo" "$tree" | grep . | sort -u)
  if [ -n "$need" ]; then
    ids=$(printf '%s\n' "$keep" | grep . | G rev-list --objects --no-object-names --stdin | grep -xF -e "$need" | sort -u)
    if [ "$ids" != "$need" ]; then
      result kept private-state "a resolve-undo blob or the AUTO_MERGE tree is reachable from no surviving ref"
      return
    fi
  fi
  if [ -e "$a/FETCH_HEAD" ]; then
    if ! ids=$(awk 'NF {print $1}' "$a/FETCH_HEAD" 2>/dev/null) ||
      ! need=$(unreached "$ids" "$keep" 2>/dev/null) || [ -n "$need" ]; then
      result kept private-state "FETCH_HEAD names a commit that no surviving ref reaches"
    fi
  fi
}

# Sections 4 to 7 of worktree-checks.md.
tree_checks() {
  local i=$1 p=${W_PATH[$1]} a=${W_ADMIN[$1]} index attributes scan flags listing want got value mode
  if [ -e "$p" ] || [ -L "$p" ]; then
    W_EXISTS[i]=1
    value=$(sed -n '1s/^gitdir: //p' "$p/.git" 2>/dev/null)
    case $value in /* | '') ;; *) value=$p/$value ;; esac
    if [ "${W_PRUNABLE[$i]}" = 1 ] || [ ! -f "$p/.git" ] || [ -z "$value" ] ||
      [ "$(canonical "$value")" != "$(canonical "$a")" ] || ! ls -A "$p" >/dev/null 2>&1; then
      result not-assessed broken-link "the path exists but its link to the repository is broken"
      return
    fi
  elif confirmed_absent "$p"; then
    W_EXISTS[i]=0
  else
    result not-assessed unreadable "the path can be neither read nor confirmed absent"
    return
  fi
  if ! answered "$(query --git-dir="$a" ls-files -s -z)" ||
    printf '%s\n' "$REPLY" | grep -q -e '^160000 ' -e "$TAB"'\.gitmodules$'; then
    result kept unsupported-structure "the index holds a gitlink or tracks .gitmodules, or cannot be read"
    return
  fi
  index=$REPLY
  [ "${W_EXISTS[$i]}" = 1 ] || return 0
  if [ -n "$(find "$p" -mindepth 2 -name .git 2>/dev/null | head -n 1)" ]; then
    result kept unsupported-structure "a nested .git entry"
  elif ! value=$(find "$p" -type d -exec "${DEVICE[@]}" {} + 2>/dev/null) ||
    [ "$(printf '%s\n' "$value" | sort -u | wc -l)" -ne 1 ]; then
    result kept unsupported-structure "a directory on another device, or one that cannot be read"
  elif [ "$(G -C "$p" config --type=bool --get core.fileMode 2>/dev/null)" = false ]; then
    result kept unsupported-structure "core.fileMode is false"
  elif G -C "$p" config --get core.sparseCheckout >/dev/null 2>&1; then
    result kept unsupported-structure "sparse checkout is configured"
  fi
  [ "$R_CLASS" = pending ] || return 0
  # One attribute per three lines: path, name, value.
  attributes=$(G -C "$p" ls-files -z 2>/dev/null |
    query -C "$p" check-attr --stdin -z ident filter working-tree-encoding eol)
  if ! answered "$attributes"; then
    result kept conversion-attributes "the attributes cannot be read"
    return
  fi
  attributes=$(printf '%s\n' "$REPLY" | awk 'NR % 3 == 2 { name = $0 } NR % 3 == 0 { print name "=" $0 }' | sort -u)
  if printf '%s\n' "$attributes" | grep -v -e '^eol=' -e '=unspecified$' -e '=unset$' | grep -q .; then
    result kept conversion-attributes "a tracked file sets ident, filter, or working-tree-encoding"
    return
  fi
  for value in '' "$(G -C "$p" config --type=bool --get core.ignoreCase 2>/dev/null)"; do
    [ "$value" != false ] || continue
    scan=$(query -C "$p" ${value:+-c core.ignoreCase=false} status --porcelain=v1 -z --untracked-files=all --ignored)
    if ! answered "$scan"; then
      result kept dirty "the status scan failed"
    elif [ -z "$REPLY" ]; then
      continue
    elif printf '%s\n' "$REPLY" | grep -qv '^!! '; then
      result kept dirty "the status scan lists modified, staged, or untracked files"
    else
      result kept ignored-files "ignored files that removal would delete"
    fi
    return
  done
  if ! flags=$(G -C "$p" ls-files -v 2>/dev/null) || printf '%s\n' "$flags" | grep -q '^[a-zS] '; then
    result kept hidden-index-flags "assume-unchanged or skip-worktree entries"
    return
  fi
  # Byte comparison of every tracked regular file with what a checkout would write: one line per file, ID then path.
  listing=$(printf '%s\n' "$index" |
    awk -F'\t' '{ split($1, m, " ") } m[1] == "100644" || m[1] == "100755" { sub(/^[^\t]*\t/, ""); print m[2] "\t" $0 }')
  [ -n "$listing" ] || return 0
  want=$(printf '%s\n' "$listing" | cut -f1)
  # With no line-ending conversion on checkout, the bytes on disk must hash to the blob the index names.
  mode=slow
  case $(G -C "$p" config --get core.autocrlf 2>/dev/null | tr '[:upper:]' '[:lower:]') in
  '' | false | input)
    case $(G -C "$p" config --get core.eol 2>/dev/null | tr '[:upper:]' '[:lower:]') in '' | lf | native) mode=fast ;; esac
    ;;
  esac
  case $(uname -s) in Linux | Darwin | *BSD) ;; *) mode=slow ;; esac
  if has_line "$attributes" eol=crlf || printf '%s\n' "$listing" | cut -f2- | grep -q -e "$(printf '\001')" -e '^"'; then
    mode=slow
  fi
  if [ "$mode" = fast ]; then
    got=$(printf '%s\n' "$listing" | cut -f2- | (cd "$p" && G hash-object --no-filters --stdin-paths 2>/dev/null))
  else
    got=$(printf '%s\n' "$listing" | while IFS="$TAB" read -r value flags; do
      flags=$(printf '%s' "$flags" | tr '\001' '\n')
      G -C "$p" cat-file --filters ":0:$flags" 2>/dev/null | cmp -s - "$p/$flags" && printf '%s\n' "$value"
    done)
  fi
  [ "$got" = "$want" ] || result kept dirty "a tracked file's bytes differ from what a checkout would write"
}

# Record the branches a worktree uses: the one its HEAD names and the subject of a rebase or bisect.
record_uses() {
  local i=$1 a=$2 ref name
  for ref in "${W_BRANCH[$i]}" "$(cat "$a/rebase-merge/head-name" 2>/dev/null)" "$(cat "$a/rebase-apply/head-name" 2>/dev/null)"; do
    case $ref in refs/heads/*)
      USE_REF[USES]=$ref
      USE_WT[USES]=$i
      USES=$((USES + 1))
      ;;
    esac
  done
  name=$(cat "$a/BISECT_START" 2>/dev/null)
  if [ -n "$name" ] && G show-ref --verify --quiet "refs/heads/$name"; then
    USE_REF[USES]=refs/heads/$name
    USE_WT[USES]=$i
    USES=$((USES + 1))
  fi
}

SCOPE=all
EXPECT=
while [ $# -gt 0 ]; do
  case $1 in
  --scope)
    [ $# -ge 2 ] || usage
    SCOPE=$2
    shift 2
    ;;
  --expect)
    [ $# -ge 2 ] || usage
    EXPECT=$2
    shift 2
    ;;
  *) usage ;;
  esac
done
case $SCOPE in all | branches | worktrees | none) ;; *) usage ;; esac
[ ! -t 0 ] || usage
case $SCOPE in branches | none) WORKTREES_STAY=1 ;; *) WORKTREES_STAY=0 ;; esac
case $SCOPE in worktrees | none) BRANCHES_STAY=1 ;; *) BRANCHES_STAY=0 ;; esac

for tool in git find stat sort awk sed tr cut cmp cksum grep; do
  command -v "$tool" >/dev/null 2>&1 || not_assessed "missing command: $tool"
done
for name in $(git rev-parse --local-env-vars 2>/dev/null) GIT_NAMESPACE; do
  case "$name" in GIT_CONFIG_PARAMETERS | GIT_CONFIG_COUNT | GIT_NO_REPLACE_OBJECTS) continue ;; esac
  [ -z "${!name+set}" ] || not_assessed "the environment redirects Git: $name is set"
done
if stat -c %d / >/dev/null 2>&1; then DEVICE=(stat -c %d); else DEVICE=(stat -f %d); fi

COMMON=$(G rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || not_assessed "not inside a Git repository"
COMMON=$(canonical "$COMMON")
if [ "$(G rev-parse --is-inside-work-tree 2>/dev/null)" = true ]; then
  INVOKING=$(canonical "$(G rev-parse --show-toplevel)")
else
  INVOKING=
fi

# Read the input with a bounded wait, so that a call without a heredoc ends instead of blocking.
# Bash before 4.0 reports a timeout like the end of input and leaves the variable unset,
# so the wait is measured as well.
GIVEN_LINES=
while :; do
  ref=
  began=$SECONDS
  IFS= read -r -t 5 ref
  status=$?
  [ -z "$ref" ] || GIVEN_LINES="$GIVEN_LINES${ref//$TAB/ }$NL"
  [ "$status" -eq 0 ] && continue
  [ "$status" -le 128 ] && [ $((SECONDS - began)) -lt 4 ] && break
  echo "no input arrived on standard input: give the branches in a heredoc, or an empty heredoc" >&2
  exit 2
done
# A line without a known evidence code is refused: the approval class is never guessed.
GIVEN_LINES=$(printf '%s' "$GIVEN_LINES" | sort -u)
CANDIDATES=
wrong() {
  printf '%s: %s\nwrite each line as: refs/heads/<name> <ancestor|patch-per-commit|patch-aggregate>\n' "$1" "$2" >&2
  exit 2
}
while IFS= read -r line; do
  [ -n "$line" ] || continue
  ref=${line%% *}
  case $ref in refs/heads/?*) ;; *) wrong "not a full branch ref" "$line" ;; esac
  [ "$ref" != "$line" ] || wrong "no evidence code" "$line"
  case ${line#* } in ancestor | patch-per-commit | patch-aggregate) ;; *) wrong "unknown evidence code" "$line" ;; esac
  ! has_line "$CANDIDATES" "$ref" || wrong "two evidence codes for one branch" "$ref"
  G show-ref --verify --quiet "$ref" || wrong "unknown ref" "$ref"
  CANDIDATES="$CANDIDATES${CANDIDATES:+$NL}$ref"
done <<<"$GIVEN_LINES"
GIVEN=$(printf '%s\n' "$CANDIDATES" | grep -c .)

# The worktree records.
G worktree list --porcelain -z >/dev/null 2>&1 || not_assessed "cannot list the worktrees"
N=-1
BARE=0
while IFS= read -r -d '' field || [ -n "$field" ]; do
  case $field in
  "worktree "*)
    N=$((N + 1))
    W_PATH[N]=${field#worktree }
    W_HEAD[N]='' W_BRANCH[N]='' W_LOCKED[N]=0 W_REASON[N]='' W_PRUNABLE[N]=0 W_ADMIN[N]='' W_EXISTS[N]=1
    W_CLASS[N]='' W_CODE[N]='' W_NOTE[N]='' W_LATE[N]=0 W_ID[N]='' W_KEEPER[N]=''
    ;;
  "HEAD "*) W_HEAD[N]=${field#HEAD } ;;
  "branch "*) W_BRANCH[N]=${field#branch } ;;
  bare) BARE=1 ;;
  locked) W_LOCKED[N]=1 ;;
  "locked "*) W_LOCKED[N]=1 W_REASON[N]=${field#locked } ;;
  prunable*) W_PRUNABLE[N]=1 ;;
  esac
done < <(G worktree list --porcelain -z)
[ "$N" -ge 0 ] || not_assessed "cannot list the worktrees"

# First pass: everything that does not depend on the surviving refs.
USES=0
OWN=
for ((i = 0; i <= N; i++)); do
  if [ "$i" -eq 0 ]; then
    W_CLASS[0]=protected
    # Protected branches: the one a bare repository's HEAD names, and the current branch.
    if [ "$BARE" = 1 ]; then
      W_BRANCH[0]=$(G --git-dir="$COMMON" symbolic-ref -q HEAD 2>/dev/null)
      OWN=${W_BRANCH[0]}
    elif [ -z "$INVOKING" ] || [ "$(canonical "${W_PATH[0]}")" = "$INVOKING" ]; then
      OWN=${W_BRANCH[0]}
    fi
    record_uses 0 "$COMMON"
    continue
  fi
  result pending "" ""
  if [ -n "$INVOKING" ] && [ "$(canonical "${W_PATH[$i]}")" = "$INVOKING" ]; then
    result protected "" ""
    OWN="$OWN$NL${W_BRANCH[$i]}"
    find_admin "${W_PATH[$i]}" && W_ADMIN[i]=$ADMIN
  else
    early_checks "$i"
    if [ "$R_CLASS" = pending ]; then
      W_LATE[i]=1
      tree_checks "$i"
    fi
  fi
  W_CLASS[i]=$R_CLASS W_CODE[i]=$R_CODE W_NOTE[i]=$R_NOTE
  [ -z "${W_ADMIN[$i]}" ] || record_uses "$i" "${W_ADMIN[$i]}"
done

# A branch used by a worktree that stays is in use; the others given on standard input are the candidates.
IN_USE=
for ((k = 0; k < USES; k++)); do
  if [ "$WORKTREES_STAY" = 1 ] || [ "${W_CLASS[${USE_WT[$k]}]}" != pending ]; then
    IN_USE="$IN_USE${USE_REF[$k]}$NL"
  fi
done
# With a worktree that cannot be read, which branches are in use is unknown, so none is deletable.
BLIND=0
for ((i = 1; i <= N; i++)); do
  [ "${W_CODE[$i]}" != unreadable ] || BLIND=1
done
DELETABLE=
if [ "$BRANCHES_STAY" = 0 ] && [ "$BLIND" = 0 ]; then
  while IFS= read -r ref; do
    [ -z "$ref" ] || has_line "$IN_USE" "$ref" || DELETABLE="$DELETABLE$ref$NL"
  done <<<"$CANDIDATES"
fi
REFS=$(G for-each-ref --format='%(refname) %(objectname)' refs/heads refs/tags refs/remotes) ||
  not_assessed "cannot list the refs"
SURVIVING=$(printf '%s\n' "$REFS" | while read -r ref oid; do
  has_line "$DELETABLE" "$ref" || printf '%s\n' "$oid"
done | sort -u)

# Second pass: the tests that need the surviving refs, then the ref that preserves each worktree's commit.
for ((i = 1; i <= N; i++)); do
  [ "${W_LATE[$i]}" = 1 ] || continue
  R_CLASS=${W_CLASS[$i]} R_CODE=${W_CODE[$i]} R_NOTE=${W_NOTE[$i]}
  late_private_state "$i"
  if [ "$R_CLASS" = pending ]; then
    if [ -n "${W_BRANCH[$i]}" ]; then
      if has_line "$CANDIDATES" "${W_BRANCH[$i]}"; then
        W_KEEPER[i]="${W_BRANCH[$i]} ${W_HEAD[$i]}"
      else
        result kept branch-kept "its branch ${W_BRANCH[$i]} was not given as having merge evidence"
      fi
    else
      W_KEEPER[i]=$(G for-each-ref --contains "${W_HEAD[$i]}" --format='%(refname) %(objectname)' \
        refs/heads refs/tags refs/remotes | while read -r ref oid; do
        has_line "$DELETABLE" "$ref" || printf '%s %s\n' "$ref" "$oid"
      done | head -n 1)
      [ -n "${W_KEEPER[$i]}" ] || result kept no-surviving-ref "its detached HEAD is in no surviving ref"
    fi
  fi
  if [ "$R_CLASS" = pending ] && [ "$WORKTREES_STAY" = 1 ]; then
    result kept out-of-scope "it would be a candidate, and the request leaves worktrees out"
  fi
  W_CLASS[i]=$R_CLASS W_CODE[i]=$R_CODE W_NOTE[i]=$R_NOTE
done

# IDs in byte order of the path.
ORDER=
for ((i = 1; i <= N; i++)); do
  [ "${W_CLASS[$i]}" = pending ] || continue
  rank=1
  for ((j = 1; j <= N; j++)); do
    [ "${W_CLASS[$j]}" = pending ] && [[ ${W_PATH[$j]} < ${W_PATH[$i]} ]] && rank=$((rank + 1))
  done
  W_ID[i]=W$rank
  ORDER="$ORDER$rank $i$NL"
done

OPERATIONS='' KEPT='' PROTECTED='' UNKNOWN='' BRANCHES='' REFLOG=''
DETAILS="input$TAB$GIVEN branches given on standard input, scope $SCOPE$NL"
for i in $(printf '%s' "$ORDER" | sort -n | cut -d' ' -f2); do
  a=${W_ADMIN[$i]}
  if ! ids=$(G --git-dir="$a" reflog show --format=%H HEAD 2>/dev/null) ||
    { [ -e "$a/ORIG_HEAD" ] && ! ids="$ids$NL$(G --git-dir="$a" rev-parse --verify ORIG_HEAD 2>/dev/null)"; } ||
    ! only=$(unreached "$ids" "$SURVIVING" 2>/dev/null); then
    not_assessed "cannot compute the reflog-only set of ${W_PATH[$i]}"
  fi
  if [ "${W_EXISTS[$i]}" = 1 ]; then evidence=clean; else evidence=missing; fi
  if [ "$evidence" = clean ] && [ -z "$only" ]; then class=group; else class=named; fi
  OPERATIONS="$OPERATIONS${W_ID[$i]}$TAB""worktree$TAB$(cquote "${W_PATH[$i]}")$TAB${W_HEAD[$i]}$TAB$evidence$TAB""none$TAB$class$NL"
  DETAILS="$DETAILS${W_ID[$i]}$TAB""its commit stays in ${W_KEEPER[$i]% *} at ${W_KEEPER[$i]#* }$NL"
  [ -z "$only" ] || REFLOG="$REFLOG$(printf '%s\n' "$only" | sort | labelled "${W_ID[$i]}")$NL"
done
for ((i = 0; i <= N; i++)); do
  path=$(cquote "${W_PATH[$i]}")
  case ${W_CLASS[$i]} in
  protected) PROTECTED="$PROTECTED$path$NL" ;;
  kept) KEPT="$KEPT$path$TAB${W_CODE[$i]}$NL" ;;
  not-assessed) UNKNOWN="$UNKNOWN$path$TAB${W_CODE[$i]}$NL" ;;
  esac
  [ -z "${W_NOTE[$i]}" ] || DETAILS="$DETAILS$path$TAB${W_NOTE[$i]}$NL"
done

# Every branch given on standard input, and every branch a staying worktree uses, in byte order of the ref.
B=0
while IFS= read -r ref; do
  [ -n "$ref" ] || continue
  users='' holders='' state=in-use
  for ((k = 0; k < USES; k++)); do
    [ "${USE_REF[$k]}" = "$ref" ] || continue
    i=${USE_WT[$k]}
    if [ "${W_CLASS[$i]}" = pending ]; then
      users="$users${users:+,}${W_ID[$i]}"
    else
      holders="$holders${holders:+, }$(cquote "${W_PATH[$i]}")"
    fi
  done
  ! has_line "$OWN" "$ref" || state=protected
  if [ -n "$holders" ]; then
    BRANCHES="$BRANCHES$ref$TAB$state$TAB$holders$NL"
  elif [ "$BRANCHES_STAY" = 1 ]; then
    BRANCHES="$BRANCHES$ref$TAB""out-of-scope$TAB""none$NL"
  elif [ "$BLIND" = 1 ]; then
    BRANCHES="$BRANCHES$ref$TAB""not-assessed$TAB""unreadable$NL"
  else
    if ! ids=$(G reflog show --format=%H "$ref" 2>/dev/null) || ! only=$(unreached "$ids" "$SURVIVING" 2>/dev/null); then
      not_assessed "cannot compute the reflog-only set of $ref"
    fi
    evidence=$(lookup "$GIVEN_LINES" "$ref")
    tip=$(lookup "$REFS" "$ref")
    if [ -z "$evidence" ] || [ -z "$tip" ]; then not_assessed "cannot read the evidence or the tip of $ref"; fi
    if [ "$evidence" = ancestor ] && [ -z "$only" ]; then class=group; else class=named; fi
    B=$((B + 1))
    OPERATIONS="$OPERATIONS""B$B$TAB""branch$TAB$ref$TAB$tip$TAB$evidence$TAB${users:-none}$TAB$class$NL"
    [ -z "$only" ] || REFLOG="$REFLOG$(printf '%s\n' "$only" | sort | labelled "$ref")$NL"
  fi
done <<<"$(printf '%s\n%s' "$CANDIDATES" "$IN_USE" | grep . | sort -u)"

BODY=$(
  for section in "Operations:$NL$OPERATIONS" "Kept:$NL$KEPT" "Protected:$NL$PROTECTED" "Not assessed:$NL$UNKNOWN" \
    "Branches:$NL$BRANCHES" "Reflog-only:$NL$REFLOG" "Details:$NL$DETAILS"; do
    # Bash before 4.0 cannot parse a pattern without its opening parenthesis inside a command substitution.
    case $section in (*:"$NL") printf '%snone\n' "$section" ;; (*) printf '%s' "$section" ;; esac
  done
)
SUM=$(printf '%s\n' "$BODY" | cksum | tr ' ' '-')
if [ -n "$EXPECT" ]; then
  if [ "$EXPECT" = "$SUM" ]; then
    echo "worktree-check unchanged"
    exit 0
  fi
  echo "DRIFT worktree-check: approved '$EXPECT', found '$SUM'"
  exit 1
fi
printf '%s\nworktree-check done\t%s\n' "$BODY" "$SUM"
