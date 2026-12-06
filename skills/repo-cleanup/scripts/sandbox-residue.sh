#!/usr/bin/env bash
#
# sandbox-residue.sh: list, re-check, and remove possible sandbox placeholder files
# in the Git worktree that contains the current directory.
#
#   sandbox-residue.sh scan
#       Read-only. One line per candidate: <type><TAB><relative path>, type is file or dir.
#   sandbox-residue.sh check <type>:<relative path>...
#       Read-only. One line per item: ok<TAB><item>, or refused: <reason><TAB><item>.
#   sandbox-residue.sh delete <type>:<relative path>...
#       Removes only the items given. One line per item: removed<TAB><item>,
#       or refused: <reason><TAB><item>, after which it stops.
#
# Exit status: 0 finished; 1 an item was refused; 2 usage error;
# 3 not assessed, with the reason on standard error.
#
# Exit 0 means no sandbox signal was found.
# It does not confirm a host filesystem.
# A candidate is a possible placeholder: an empty read-only file or an empty directory
# with a known name, which a user could also have created.
# See references/sandbox-residue.md for the name list and the conditions.

set -u
LC_ALL=C
export LC_ALL

# Names a host sandbox may leave in any directory.
FILE_NAMES=(.bash_profile .bashrc .gitconfig .gitmodules .mcp.json .profile
  .ripgreprc .zprofile .zshrc .idea .vscode)
# Names it may leave directly under a .claude/ directory.
CLAUDE_NAMES=(agents commands hooks skills workflows routines output-styles
  launch.json loop.md scheduled_tasks.json settings.json settings.local.json)
SKIPPED_DIRS=(.git node_modules vendor)

ROOT=
ROOT_DEVICE=
REASON=
EMPTY_CONTAINER_OK=0

not_assessed() {
  printf 'not assessed: %s\n' "$1" >&2
  exit 3
}

usage() {
  sed -n '3,13p' "$0" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

in_list() {
  local needle=$1 item
  shift
  for item; do
    [ "$item" = "$needle" ] && return 0
  done
  return 1
}

# Stop unless the platform, the tools, and the environment are the ones this script was written for.
require() {
  local tool name
  [ "$(uname -s 2>/dev/null)" = Linux ] || not_assessed "this script supports Linux only"
  for tool in git find stat sort id readlink; do
    command -v "$tool" >/dev/null 2>&1 || not_assessed "missing command: $tool"
  done
  for name in $(git rev-parse --local-env-vars 2>/dev/null) GIT_NAMESPACE; do
    case "$name" in GIT_CONFIG_PARAMETERS | GIT_CONFIG_COUNT | GIT_NO_REPLACE_OBJECTS) continue ;; esac
    [ -z "${!name+set}" ] || not_assessed "the environment redirects Git: $name is set"
  done
  [ "$(git rev-parse --is-inside-work-tree 2>/dev/null)" = true ] ||
    not_assessed "not inside a Git worktree"
  ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || not_assessed "cannot resolve the worktree root"
  ROOT=$(cd "$ROOT" 2>/dev/null && pwd -P) || not_assessed "cannot resolve the worktree root"
  [ "$ROOT" != / ] || not_assessed "the worktree root is the filesystem root"
  ROOT_DEVICE=$(stat -c %d -- "$ROOT") || not_assessed "cannot stat the worktree root"
}

# find(1) arguments shared by every traversal; run from $ROOT with relative paths.
prune_expression() {
  local name first=1
  printf '%s\0' '('
  for name in "${SKIPPED_DIRS[@]}"; do
    [ "$first" = 1 ] || printf '%s\0' -o
    printf '%s\0' -name "$name"
    first=0
  done
  printf '%s\0' ')' -prune
}

name_expression() {
  local name
  printf '%s\0' '('
  for name in "${FILE_NAMES[@]}"; do
    printf '%s\0' -name "$name" -o
  done
  for name in "${CLAUDE_NAMES[@]}"; do
    printf '%s\0' -path "*/.claude/$name" -o
  done
  printf '%s\0' -name .claude ')'
}

# Stop when anything suggests the view of the worktree is a sandbox's, or a sandbox is using it.
# $1 is the proc root: always /proc, except from the probe-signals test entry point.
signals() {
  local proc=$1 mount rest dir comm cwd device prune names
  [ -r "$proc/self/mountinfo" ] || not_assessed "cannot read mount information"
  while read -r _ _ _ _ mount rest; do
    mount=$(printf '%b' "${mount//\\/\\0}")
    case "$mount" in
    "$ROOT"/*) not_assessed "a mount point lies inside the worktree: ${mount#"$ROOT"/}" ;;
    esac
  done <"$proc/self/mountinfo"
  mapfile -d '' prune < <(prune_expression)
  mapfile -d '' names < <(name_expression)
  device=$(cd "$ROOT" && find . -xdev "${prune[@]}" -o "${names[@]}" -type c -print -quit 2>/dev/null)
  [ -z "$device" ] || not_assessed "a placeholder name is a character device: ${device#./}"
  for dir in "$proc"/[0-9]*; do
    [ -r "$dir/comm" ] || continue
    read -r comm <"$dir/comm" || continue
    [ "$comm" = bwrap ] || continue
    cwd=$(readlink "$dir/cwd" 2>/dev/null) ||
      not_assessed "cannot read the working directory of a sandbox process"
    case "$cwd/" in "$ROOT"/*) not_assessed "a sandbox process is running in $cwd" ;; esac
    case "$ROOT/" in "$cwd"/*) not_assessed "a sandbox process is running in $cwd" ;; esac
  done
}

is_empty_dir() {
  [ -z "$(find "$1" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]
}

# Decide whether $1 (relative path) is a candidate of type $2 (file or dir).
# Returns 0 for a candidate; otherwise sets REASON and returns 1.
classify() {
  local rel=$1 want=$2 abs base parent part walk mode tracked entry
  local -a parts entries
  REASON=
  case "$want" in file | dir) ;; *)
    REASON="unknown type"
    return 1
    ;;
  esac
  case "$rel" in '' | /* | . | .. | ./* | ../* | */. | */.. | */./* | */../* | *//* | */)
    REASON="not a plain relative path inside the worktree"
    return 1
    ;;
  esac
  case "$rel" in *$'\t'* | *$'\n'*)
    REASON="path contains a tab or newline"
    return 1
    ;;
  esac
  abs=$ROOT/$rel
  base=${rel##*/}
  parent=
  [ "$base" = "$rel" ] || parent=${rel%/*}
  walk=$ROOT
  IFS=/ read -r -a parts <<<"$parent"
  for part in "${parts[@]}"; do
    [ -n "$part" ] || continue
    if in_list "$part" "${SKIPPED_DIRS[@]}"; then
      REASON="inside $part"
      return 1
    fi
    walk=$walk/$part
    if [ -L "$walk" ] || [ ! -d "$walk" ]; then
      REASON="a parent is not a real directory"
      return 1
    fi
    if [ -e "$walk/.git" ] || [ -L "$walk/.git" ]; then
      REASON="inside a nested repository or another worktree"
      return 1
    fi
  done
  if [ -L "$abs" ]; then
    REASON="is a symlink"
    return 1
  fi
  if [ ! -e "$abs" ]; then
    REASON="does not exist"
    return 1
  fi
  if [ "$(stat -c %d -- "$abs" 2>/dev/null)" != "$ROOT_DEVICE" ]; then
    REASON="on another filesystem"
    return 1
  fi
  if [ "$(stat -c %u -- "$abs" 2>/dev/null)" != "$(id -u)" ]; then
    REASON="owned by another user"
    return 1
  fi
  if [ "$want" = dir ] && [ ! -d "$abs" ]; then
    REASON="is not a directory"
    return 1
  fi
  if [ "$want" = file ] && [ ! -f "$abs" ]; then
    REASON="is not a regular file"
    return 1
  fi
  if [ "$base" = .claude ]; then
    if [ "$want" != dir ]; then
      REASON="name is not a known placeholder name"
      return 1
    fi
    mapfile -d '' entries < <(find "$abs" -mindepth 1 -maxdepth 1 -print0 2>/dev/null)
    if [ "${#entries[@]}" = 0 ] && [ "$EMPTY_CONTAINER_OK" != 1 ]; then
      REASON="an empty .claude directory is not a candidate"
      return 1
    fi
    for entry in "${entries[@]}"; do
      entry=${entry##*/}
      if [ -d "$abs/$entry" ] && [ ! -L "$abs/$entry" ]; then
        classify "$rel/$entry" dir || {
          REASON="contains $entry, which is not a placeholder"
          return 1
        }
      else
        classify "$rel/$entry" file || {
          REASON="contains $entry, which is not a placeholder"
          return 1
        }
      fi
    done
  elif in_list "$base" "${FILE_NAMES[@]}" ||
    { [ "${parent##*/}" = .claude ] && in_list "$base" "${CLAUDE_NAMES[@]}"; }; then
    if [ "$want" = dir ]; then
      is_empty_dir "$abs" || {
        REASON="directory is not empty"
        return 1
      }
    else
      if [ -s "$abs" ]; then
        REASON="file is not empty"
        return 1
      fi
      mode=$(stat -c %a -- "$abs" 2>/dev/null) || mode=777
      if (((8#$mode & 8#222) != 0)); then
        REASON="file is writable"
        return 1
      fi
    fi
  else
    REASON="name is not a known placeholder name"
    return 1
  fi
  if ! tracked=$(git -C "$ROOT" --literal-pathspecs ls-files -- "$rel" 2>/dev/null); then
    REASON="cannot ask Git whether it is tracked"
    return 1
  fi
  if [ -n "$tracked" ]; then
    REASON="tracked by Git"
    return 1
  fi
  return 0
}

scan() {
  local path rel kind skipped=0
  local -a prune names found
  mapfile -d '' prune < <(prune_expression)
  mapfile -d '' names < <(name_expression)
  mapfile -d '' found < <(cd "$ROOT" && find . -xdev "${prune[@]}" -o "${names[@]}" -print0 2>/dev/null)
  for path in "${found[@]}"; do
    rel=${path#./}
    case "$rel" in *$'\t'* | *$'\n'*) continue ;; esac
    kind="file"
    [ -d "$ROOT/$rel" ] && [ ! -L "$ROOT/$rel" ] && kind=dir
    classify "$rel" "$kind" && printf '%s\t%s\n' "$kind" "$rel"
  done | sort -t "$(printf '\t')" -k 2
  for path in "${found[@]}"; do
    case "$path" in *$'\t'* | *$'\n'*) skipped=$((skipped + 1)) ;; esac
  done
  [ "$skipped" = 0 ] || printf 'skipped: %s path(s) containing a tab or newline\n' "$skipped" >&2
}

# Split "<type>:<path>" into ITEM_KIND and ITEM_PATH; returns 1 when the form is wrong.
split_item() {
  ITEM_KIND=${1%%:*}
  ITEM_PATH=${1#*:}
  [ "$1" != "$ITEM_KIND" ] && [ "$1" = "$ITEM_KIND:$ITEM_PATH" ]
}

# For a .claude container: every entry it holds must be among the items given.
container_covered() {
  local rel=$1 entry kind
  shift
  local -a entries
  mapfile -d '' entries < <(find "$ROOT/$rel" -mindepth 1 -maxdepth 1 -print0 2>/dev/null)
  for entry in "${entries[@]}"; do
    entry=${entry##*/}
    kind="file"
    [ -d "$ROOT/$rel/$entry" ] && [ ! -L "$ROOT/$rel/$entry" ] && kind=dir
    in_list "$kind:$rel/$entry" "$@" || return 1
  done
  return 0
}

check() {
  local item status=0
  for item; do
    if ! split_item "$item"; then
      REASON="expected <type>:<relative path>"
    elif classify "$ITEM_PATH" "$ITEM_KIND"; then
      if [ "${ITEM_PATH##*/}" = .claude ] && ! container_covered "$ITEM_PATH" "$@"; then
        REASON="its contents are not all among the items given"
      else
        printf 'ok\t%s\n' "$item"
        continue
      fi
    fi
    printf 'refused: %s\t%s\n' "$REASON" "$item"
    status=1
  done
  return "$status"
}

refuse() {
  printf 'refused: %s\t%s\n' "$1" "$2"
  exit 1
}

delete() {
  local item abs depth
  local -a ordered covered
  for item; do
    case "$item" in *$'\n'*) refuse "path contains a tab or newline" "${item//$'\n'/ }" ;; esac
  done
  # Children before the directories that hold them: deepest paths first.
  mapfile -t ordered < <(for item; do
    depth=${item//[^\/]/}
    printf '%s\t%s\n' "${#depth}" "$item"
  done | sort -t "$(printf '\t')" -k 1,1nr -k 2 | cut -f 2-)
  # A container qualifies only if everything it held at the start was given.
  covered=()
  for item in "${ordered[@]}"; do
    if split_item "$item" && [ "${ITEM_PATH##*/}" = .claude ] && [ -d "$ROOT/$ITEM_PATH" ] &&
      ! is_empty_dir "$ROOT/$ITEM_PATH" && container_covered "$ITEM_PATH" "$@"; then
      covered+=("$item")
    fi
  done
  for item in "${ordered[@]}"; do
    split_item "$item" || refuse "expected <type>:<relative path>" "$item"
    abs=$ROOT/$ITEM_PATH
    if [ "${ITEM_PATH##*/}" = .claude ]; then
      in_list "$item" "${covered[@]}" ||
        refuse "it was empty, or its contents were not all among the items given" "$item"
      EMPTY_CONTAINER_OK=1
      classify "$ITEM_PATH" "$ITEM_KIND" || refuse "$REASON" "$item"
      EMPTY_CONTAINER_OK=0
      is_empty_dir "$abs" || refuse "directory is not empty" "$item"
      rmdir -- "$abs" 2>/dev/null
    else
      classify "$ITEM_PATH" "$ITEM_KIND" || refuse "$REASON" "$item"
      if [ "$ITEM_KIND" = dir ]; then
        rmdir -- "$abs" 2>/dev/null
      else
        rm -f -- "$abs" 2>/dev/null
      fi
    fi
    if [ -e "$abs" ] || [ -L "$abs" ]; then
      refuse "could not remove it" "$item"
    fi
    printf 'removed\t%s\n' "$item"
  done
}

[ "$#" -ge 1 ] || usage
command=$1
shift
case "$command" in
scan)
  [ "$#" = 0 ] || usage
  require
  signals /proc
  scan
  ;;
check)
  [ "$#" -ge 1 ] || usage
  require
  signals /proc
  check "$@"
  ;;
delete)
  [ "$#" -ge 1 ] || usage
  require
  signals /proc
  delete "$@"
  ;;
probe-signals)
  # Test entry point: run only the signal detection against a substitute proc root.
  [ "$#" = 1 ] || usage
  require
  signals "$1"
  printf 'no sandbox signal\n'
  ;;
*) usage ;;
esac
