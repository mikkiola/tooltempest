#!/bin/bash
# Worktree cleanup executor (universal rules, "Worktree lifecycle", stage "Clean up").
#
# usage: worktree_cleanup.sh dry|apply WORKLIST
#
# WORKLIST: one item per line, `repo|path suffix|expected short HEAD|expected branch`. The path suffix is the end of a path
# printed by `git worktree list` of that repository, without a leading slash. The script matches it as plain text against the
# end of each path after a `/`, so it starts at a path component (`wt` matches `.../wt` and never `.../awt`, and a leading
# slash matches nothing) and cannot contain `|`. Exactly one worktree must match, otherwise the run stops. A matching path
# that contains a backslash also stops the run.
# Blank lines and lines starting with # are ignored. Environment (all required except TT_VSCODE_STORAGE):
#   TT_WORKSPACE        directory that holds the repositories named in the worklist
#   TT_BACKUP_DIR       (required, but not a gate) directory with <repo>/backup-branches.bundle for each
#                       repository; read only to report whether a bundle holds the tip of a branch that has
#                       commits outside origin/main (such a branch is refused whatever the bundle holds)
#   TT_SCRATCH_PREFIX   a worktree path must start with this prefix, otherwise the item stops the run
#   TT_VSCODE_STORAGE   VS Code globalStorage/storage.json (default below; an override is meant for tests only);
#                       a worktree named there is in use. The file must exist.
#
# It removes a worktree and its branch only when every gate passes. Nothing is guessed, and the script never uses a
# force option (`git worktree remove` and `git branch -d` only). A dry run runs every check and prints the planned
# commands; it changes nothing. A gate failure has one of two effects.
#
# Run stops: the whole run ends at once (STOP, exit 1; exit 2 for the usage cases), in a dry run as well. Nothing more
# is removed. Except for the last one, they are checked for every item before any item is gated:
#   - a mode that is not dry or apply, a worklist that is not a readable file or holds no item, or a missing required
#     variable (TT_WORKSPACE, TT_BACKUP_DIR, TT_SCRATCH_PREFIX);
#   - a worklist item that does not have exactly four non-empty fields, or whose expected head is shorter than 7
#     characters;
#   - a missing VS Code storage file;
#   - an item whose path does not resolve to exactly one entry of `git worktree list` of its repository (the path comes
#     from that list, never from a prefix), a resolved path that contains a backslash or does not start with
#     TT_SCRATCH_PREFIX, a HEAD that does not start with the expected head, or a branch that is not the expected one;
#   - apply only: the path still exists after `git worktree remove` returned 0.
#
# Item gates: an item that fails one is skipped and reported, and the run goes on. Per item, in this order:
#   1. the directory exists and is not empty (an empty directory is reported with the command that prunes it; the
#      script never prunes);
#   2. the path is not named in the VS Code storage file (a worktree named there is in use);
#   3. `ps` and `lsof` ran with exit 0 and printed output; otherwise every item that reaches this gate is skipped (the
#      process gate fails closed);
#   4. no process uses the worktree. A process does when its command line holds the path or the name of its session
#      directory (field 6 of the path split on `/`), or when one of its open files or its working directory is the path or
#      below it. A longer name does not match: the path counts only when the next character cannot continue a file name
#      (the end, `/`, or any character except a letter, a digit, and . _ - + @ % ~), and the session directory name only
#      when neither the character before it nor the one after it can. A process in `wt2` or `radar-wt` does not use `wt`,
#      and a session directory name that is followed or preceded by such a character (`SID.old`, `x-SID`) is another name.
#      The path is not tested on its left: a command line that holds it inside a longer absolute path still counts. A path
#      with no sixth component has no session directory name: every row of the process table then counts, so the gate
#      stays closed;
#   5. HEAD is the expected head;
#   6. HEAD is an ancestor of origin/main, so the branch holds no commit that is not integrated;
#   7. `git status --ignored` shows nothing but `!!` entries that the allowlist below names: caches, and the installed
#      payload of a ToolTempest pin (scripts/, schemas/, docs/tooltempest/ and the receipt; each file is named in the
#      allowlist below, and the distribution tests fail when MANIFEST.txt lists an installed file that the allowlist
#      lacks). A modified, staged or untracked entry, and an ignored entry that is not allowlisted, block the item;
#   8. the branch exists and its tip is the expected head;
#   9. `git rev-list --count origin/main..BRANCH` is 0 (a second check of the branch itself).
#
# Apply mode, per item: it runs gates 1 to 9 again, with their output hidden (a failure skips the item "at apply
# time"); then it reads the process table and the open-file list anew and repeats gate 4 on that reading, which is taken
# after the last slow step and just before the removal (a failure skips the item "at apply time"); then `git worktree
# remove` (a refusal skips the item); then it checks that the path is gone (run stop, above), that the branch still
# exists, that its tip is the one before the removal, and that no worktree has it checked out (a failure skips the item
# and leaves the branch as it is); then `git branch -d` (a refusal skips the item).
#
# A backup bundle is not a gate and never authorizes removal: a branch with commits outside origin/main is refused
# whatever the bundle holds. The script does not check who runs it.
# The script's own process and the processes it starts (`ps`, `lsof`, subshells) are not counted as a user of the
# worktree, and neither are the files that its own process holds open (bash holds the script file open, which matters
# when the script is an installed copy inside the worktree); the working directory of any process, its parent, and
# every other process are counted. A parent shell whose command line names the worktree or its session directory
# (for example through the worklist path) therefore blocks the item: start the script so that its parent does not.
#
# What a pass does and does not establish:
#   - Gate 7 passes an ignored entry that the allowlist names. A modified, staged or untracked entry, and an ignored entry
#     that the allowlist does not name, block the item.
#   - Gate 4 is a point-in-time check, not a guarantee. The process table and the open-file list are read once at the
#     start of the run (a dry run decides on that reading) and, in apply mode, once more for each item just before
#     `git worktree remove`; that last reading authorizes the removal. A process that starts after it is not detected,
#     and neither is a process that holds nothing in the worktree and names neither the path nor the session directory.
#   - A partial outcome is possible. When `git worktree remove` has exited 0 and then the branch tip has changed, another
#     worktree has the branch checked out, or `git branch -d` refuses, the worktree is removed and the branch stays; if the
#     branch has vanished, the script only reports that. After its `=== [R] PATH` heading line, such an item prints, in this
#     order: the two lines of the process reading taken just before the removal; the command line
#     `$ git -C REPO worktree remove PATH` and the line `[exit 0]` followed by Git's output (normally none); for a
#     `git branch -d` refusal, also the command line `$ git -C REPO branch -d BRANCH` and `[exit N]` with Git's message;
#     and a SKIP line. The other three cases print nothing between the `[exit 0]` line and their SKIP line. The script goes
#     on with the next item, lists the item under `=== skipped:` in its last lines, and exits 0. The directory and Git's
#     registration of the worktree are gone. The test suite reproduces the `git branch -d` refusal (a tip that is in
#     origin/main while the repository's own main is behind it); the other cases are read from the code.
#   - The allowlist matches the paths that `git status --ignored` prints, not the content behind them. Git prints a
#     wholly ignored directory as one entry, and an allowlisted path covers every file inside it. Such a file is not read,
#     compared or counted as a change, and `git worktree remove` does not count an ignored file either, so the file is
#     deleted with the worktree.
# bash 3.2 safe.
export GIT_OPTIONAL_LOCKS=0
MODE=${1:-dry}; [ "$MODE" = dry ] || [ "$MODE" = apply ] || { echo "usage: $0 dry|apply WORKLIST"; exit 2; }
WORKLIST=${2:-}; [ -n "$WORKLIST" ] && [ -f "$WORKLIST" ] || { echo "usage: $0 dry|apply WORKLIST (a readable worklist file is required)"; exit 2; }
for v in TT_WORKSPACE TT_BACKUP_DIR TT_SCRATCH_PREFIX; do
  eval "val=\${$v:-}"; [ -n "$val" ] || { echo "STOP: environment variable $v is required"; exit 2; }
done
M="$TT_WORKSPACE"
BK="$TT_BACKUP_DIR"
SCRATCH_PREFIX="$TT_SCRATCH_PREFIX"
ST="${TT_VSCODE_STORAGE:-$HOME/Library/Application Support/Code/User/globalStorage/storage.json}"
SKIPPED=""
die(){ echo "STOP: $*"; exit 1; }
skip(){ echo "   SKIP: $*"; SKIPPED="$SKIPPED
 - $*"; }
allow() {
  case "$1" in
    __pycache__/|*/__pycache__/|.pytest_cache/|*/.pytest_cache/) return 0;;
    scripts/doc_sync.py|scripts/doc_sync_tier2.py|schemas/execution-record.schema.json|.tooltempest.receipt.json) return 0;;
    docs/tooltempest/|docs/tooltempest/*|scripts/docops.py|scripts/docops_core/|scripts/docops_core/*|scripts/tooling.py|scripts/tooling_core/|scripts/tooling_core/*) return 0;;
    schemas/docops-*.schema.json|schemas/tooling-*.schema.json) return 0;;
    schemas/|scripts/check_manifest.py) return 0;;   # the two entries added by the Owner
    scripts/tt_pin_check.py|scripts/check_mutable_reads.py|scripts/worktree_cleanup.sh) return 0;;   # installed payload files added since
  esac
  return 1
}
empty_dir(){ local f; for f in "$1"/* "$1"/.[!.]* "$1"/..?*; do { [ -e "$f" ] || [ -L "$f" ]; } && return 1; done; return 0; }   # unmatched globs stay literal and do not exist
dig(){ printf '%s HEAD=%s status=%s lines=%s\n' "$1" "$(git -C "$M/$1" rev-parse HEAD)" "$(git -C "$M/$1" status --porcelain=v1 -z | shasum -a 256 | cut -c1-16)" "$(git -C "$M/$1" status --porcelain=v1 | wc -l | tr -d ' ')"; }

# repo|path suffix as found in `git worktree list`|expected short HEAD|expected branch
ITEMS=$(grep -v -e '^[[:space:]]*#' -e '^[[:space:]]*$' "$WORKLIST")
[ -n "$ITEMS" ] || { echo "STOP: the worklist has no items"; exit 2; }
# every item needs four non-empty fields and a head of at least 7 characters: an empty head would match any commit
while IFS='|' read -r f1 f2 f3 f4 f5; do
  [ -n "$f1" ] && [ -n "$f2" ] && [ -n "$f3" ] && [ -n "$f4" ] && [ -z "$f5" ] && [ "${#f3}" -ge 7 ] \
    || die "malformed worklist item (need repo|path suffix|head of 7+ characters|branch): $f1|$f2|$f3|$f4${f5:+|$f5}"
done <<WL_EOF
$ITEMS
WL_EOF
REPOS=$(printf '%s\n' "$ITEMS" | cut -d'|' -f1 | sort -u)
[ -f "$ST" ] || die "the VS Code storage file does not exist: $ST"

echo "mode=$MODE  snapshot $(date '+%F %T')"
BEFORE_ALL=""
for r in $REPOS; do d=$(dig $r); echo "BEFORE $d"; BEFORE_ALL="$BEFORE_ALL
$d"; done
echo "claude-like processes:"; ps -axo pid,command | grep -i -E '(^| )[^ ]*/claude( |$)' | grep -v grep | cut -c1-120

for r in $REPOS; do echo; echo "### git worktree list ($r), full paths:"; git -C "$M/$r" worktree list; done

# A tool that cannot run, exits non-zero or prints nothing (a machine always has processes and open files) leaves a
# reason in PS_ERR / LS_ERR; the gate then fails closed instead of reading an empty snapshot as "nothing uses it".
PSF=$(mktemp); LSR=$(mktemp); LSF=$(mktemp); LSE=$(mktemp)
read_procs(){   # reads the process table into PSF and the open-file list into LSF; called at the start and, in apply mode, once more per item
  PS_ERR=""; LS_ERR=""
  PS_MSG=$(ps -axo pid,ppid,command 2>&1 >"$PSF"); rc=$?
  if [ $rc -ne 0 ]; then PS_ERR="ps unusable: exit $rc ${PS_MSG:0:120}"
  elif [ ! -s "$PSF" ]; then PS_ERR="ps unusable: no output"; fi
  # lsof runs as a direct child, not inside $(...): a subshell would inherit the descriptor that holds this script file,
  # and the open-file rows of this script's own pid are dropped below ($$ is the script, not a subshell)
  lsof -Fpcfn 2>"$LSE" >"$LSR"; rc=$?; LS_MSG=$(head -c 120 "$LSE" | tr '\n' ' ')
  if [ $rc -ne 0 ]; then LS_ERR="lsof unusable: exit $rc ${LS_MSG:0:120}"
  elif [ ! -s "$LSR" ]; then LS_ERR="lsof unusable: no output"
  else
    awk '/^p/{p=substr($0,2)} /^c/{c=substr($0,2)} /^f/{f=substr($0,2)} /^n/{print p"\t"c"\t"f"\t"substr($0,2)}' < "$LSR" > "$LSF" || LS_ERR="lsof unusable: its output could not be parsed"
  fi
}
read_procs
[ -z "$PS_ERR" ] || echo "WARNING: $PS_ERR; every item will be skipped"
[ -z "$LS_ERR" ] || echo "WARNING: $LS_ERR; every item will be skipped"

# ---- resolve every path from the repository's own worktree list; stop if anything differs from the scope
echo; echo "### scope resolution (path from git worktree list, expected HEAD, expected branch)"
RESOLVED=""
while IFS='|' read -r R SUF TIP BR; do
  [ -z "$R" ] && continue
  P=$(git -C "$M/$R" worktree list --porcelain | TT_SUF="/$SUF" awk 'BEGIN{suf=ENVIRON["TT_SUF"]} index($0,"worktree ")==1{p=substr($0,10); n=length(p); m=length(suf); if(n>=m && substr(p,n-m+1)==suf){print p}}')   # ENVIRON, not -v: awk reads backslash escapes in a -v value
  cnt=$(printf '%s\n' "$P" | grep -c .)
  [ "$cnt" = 1 ] || die "[$R] expected exactly one worktree ending with $SUF, found $cnt"
  case "$P" in *\\*) die "[$R] a worktree path with a backslash is not supported (the lookups below would read it as escapes): $P";; esac
  case "$P" in "$SCRATCH_PREFIX"*) ;; *) die "[$R] resolved path outside the scratch area: $P";; esac
  H=$(git -C "$M/$R" worktree list --porcelain | awk -v p="$P" '$0=="worktree " p{f=1;next} f&&/^HEAD /{print $2; exit}')
  B=$(git -C "$M/$R" worktree list --porcelain | awk -v p="$P" '$0=="worktree " p{f=1;next} f&&/^branch /{print substr($0,8); exit} f&&/^$/{exit}')
  case "$H" in "$TIP"*) ;; *) die "[$R] $P: HEAD $H != expected $TIP";; esac
  [ "$B" = "refs/heads/$BR" ] || die "[$R] $P: branch '$B' != expected refs/heads/$BR"
  echo "[$R] $P"; echo "      expected HEAD $TIP (actual $H)  branch $BR"
  RESOLVED="$RESOLVED
$R|$P|$TIP|$BR"
done <<ITEMS_EOF
$ITEMS
ITEMS_EOF

# awk helpers of gate 4. holds(s, p): s holds the path p as a whole, equal to it or below it (the character after p cannot
# continue a file name). names(s, t): s holds the name t as a whole (neither neighbour can continue a name); an empty
# name matches every row. The values reach awk through ENVIRON, not -v (awk reads backslash escapes in a -v value).
HOLDS='function cont(c) { return c ~ /[A-Za-z0-9._@%+~-]/ }
function holds(s, p,   i) { while ((i = index(s, p)) > 0) { if (!cont(substr(s, i + length(p), 1))) return 1; s = substr(s, i + 1) } return 0 }
function names(s, t,   i, o, b) { if (t == "") return 1; o = 0
  while ((i = index(substr(s, o + 1), t)) > 0) { i += o; b = (i == 1) ? "" : substr(s, i - 1, 1)
    if (!cont(b) && !cont(substr(s, i + length(t), 1))) return 1; o = i }
  return 0 }
'
proc_gate() {  # gate 4 for the worktree $P on the current reading of the process table and the open-file list; returns 0 if nothing uses it
  SID=$(echo "$P" | awk -F/ '{print $6}')
  if [ -n "$PS_ERR$LS_ERR" ]; then GATE_WHY="${PS_ERR:+$PS_ERR }${LS_ERR}"; echo "   gate lsof/ps: cannot tell whether a process uses the worktree: $GATE_WHY"; return 1; fi
  # this script is not a user of the worktree: its own ps rows (pid $$, its subshells and children) and its own
  # open-file rows other than the working directory are left out; every other process still counts
  LSM=$(TT_P="$P" awk -F'\t' -v me="$$" "$HOLDS"'($1!=me || $3=="cwd") && holds($0, ENVIRON["TT_P"])' "$LSF" | head -2)
  PSM=$(TT_P="$P" TT_SID="$SID" awk -v me="$$" "$HOLDS"'$1!=me && $2!=me && (holds($0, ENVIRON["TT_P"]) || names($0, ENVIRON["TT_SID"]))' "$PSF" | grep -v -F "$PSF" | head -2)
  echo "   gate lsof: ${LSM:-none}   ps: ${PSM:-none}"; [ -z "$LSM$PSM" ] || return 1
}

gate() {  # $1 repo $2 path $3 tip $4 branch ; prints details; returns 0 if all gates pass
  R=$1; P=$2; TIP=$3; BR=$4; REPO="$M/$R"; G="git -C $REPO"; GATE_WHY=""
  [ -d "$P" ] || { echo "   gate: directory missing"; return 1; }
  if empty_dir "$P"; then
    GATE_WHY="the directory is empty, so there is no checkout to inspect (processes were not checked); Git still lists the worktree: run 'git -C $REPO worktree prune' (add -n to preview), this script does not prune"
    echo "   gate: $GATE_WHY"; return 1
  fi
  n=$(grep -c -F -- "$P" "$ST"); echo "   gate storage.json matches: $n"; [ "$n" = 0 ] || return 1
  proc_gate || return 1
  H=$(git -C "$P" rev-parse HEAD); case "$H" in "$TIP"*) echo "   gate HEAD == $TIP: yes";; *) echo "   gate HEAD $H != $TIP"; return 1;; esac
  $G merge-base --is-ancestor "$H" origin/main && echo "   gate ancestor of origin/main: yes" || { echo "   gate ancestor of origin/main: NO"; return 1; }
  OUT=$(git -C "$P" status --porcelain=v1 --ignored); BAD=0; N=0
  while IFS= read -r l; do [ -z "$l" ] && continue; N=$((N+1)); c=${l:0:2}; f=${l:3}
    case "$c" in '!!') allow "$f" || { echo "      not allowlisted: $l"; BAD=1; };; *) echo "      blocking entry: $l"; BAD=1;; esac
  done <<EOF
$OUT
EOF
  echo "   gate status --ignored: $N entries, all '!!' allowlisted: $([ $BAD = 0 ] && echo yes || echo NO)"; [ $BAD = 0 ] || return 1
  cur=$($G rev-parse -q --verify "refs/heads/$BR") || { echo "   gate branch missing"; return 1; }
  case "$cur" in "$TIP"*) ;; *) echo "   gate branch tip != expected"; return 1;; esac
  # the ancestor gate above already refuses a tip outside origin/main; this count is a second check of the branch itself
  ah=$($G rev-list --count origin/main.."$BR")
  if [ "$ah" = 0 ]; then
    echo "   gate branch tip=${cur:0:12} ahead=0: contained in origin/main, no backup bundle entry required"
  else
    bt=$(git bundle list-heads "$BK/$R/backup-branches.bundle" "refs/heads/$BR" 2>/dev/null | cut -d' ' -f1)
    echo "   gate branch tip=${cur:0:12} ahead=${ah:-unknown}: holds commits that are not in origin/main (backup bundle: $([ "$bt" = "$cur" ] && echo "holds the tip" || echo "${bt:-no entry}")); refused whatever the bundle holds"
    return 1
  fi
  return 0
}

echo; echo "### gates per worktree"
PASSED=""
while IFS='|' read -r R P TIP BR; do
  [ -z "$R" ] && continue
  echo; echo "=== [$R] $P"
  if gate "$R" "$P" "$TIP" "$BR"; then echo "   RESULT: all gates pass"; PASSED="$PASSED
$R|$P|$TIP|$BR"; else skip "[$R] $P: gate failed${GATE_WHY:+ ($GATE_WHY)}"; fi
done <<EOF
$RESOLVED
EOF

echo; echo "### planned commands (for worktrees whose gates pass)"
while IFS='|' read -r R P TIP BR; do [ -z "$R" ] && continue
  echo "git -C $M/$R worktree remove $P"; echo "git -C $M/$R branch -d $BR   # after the remove, with tip re-check"
done <<EOF
$PASSED
EOF

if [ "$MODE" = dry ]; then printf "=== skipped (dry run):%s\n" "${SKIPPED:- none}"; echo "DRY RUN: nothing changed."; rm -f "$PSF" "$LSF" "$LSR" "$LSE"; exit 0; fi

echo; echo "### APPLY"
while IFS='|' read -r R P TIP BR; do
  [ -z "$R" ] && continue
  echo; echo "=== [$R] $P"
  gate "$R" "$P" "$TIP" "$BR" >/dev/null 2>&1 || { skip "[$R] $P: gate failed at apply time${GATE_WHY:+ ($GATE_WHY)}"; continue; }
  REPO="$M/$R"; G="git -C $REPO"
  cur=$($G rev-parse "refs/heads/$BR")
  # the reading that authorizes the removal: taken after the slow gates above, just before `git worktree remove`
  read_procs; echo "   process reading taken just before the removal:"
  proc_gate || { skip "[$R] $P: gate failed at apply time, in the process reading taken just before the removal${GATE_WHY:+ ($GATE_WHY)}"; continue; }
  echo "\$ git -C $REPO worktree remove $P"
  OUT=$($G worktree remove "$P" 2>&1); rc=$?; echo "[exit $rc] $OUT"
  if [ $rc -ne 0 ]; then skip "[$R] $P: worktree remove refused (exit $rc): $OUT"; continue; fi
  [ ! -e "$P" ] || die "path still exists after remove"
  cur2=$($G rev-parse -q --verify "refs/heads/$BR") || { skip "[$R] $BR: vanished"; continue; }
  [ "$cur2" = "$cur" ] || { skip "[$R] $BR: tip changed at re-check"; continue; }
  $G worktree list --porcelain | grep -qx -- "branch refs/heads/$BR" && { skip "[$R] $BR: still checked out"; continue; }
  echo "\$ git -C $REPO branch -d $BR"
  OUT=$($G branch -d "$BR" 2>&1); rc=$?; echo "[exit $rc] $OUT"
  [ $rc -eq 0 ] || skip "[$R] branch -d $BR refused (exit $rc): $OUT"
done <<EOF
$PASSED
EOF

echo; echo "################ FINAL REPORT"
for r in $REPOS; do
  G="git -C $M/$r"; echo; echo "##### $r"
  echo '$ git worktree list'; $G worktree list
  echo '$ git for-each-ref refs/heads'; $G for-each-ref refs/heads --format='%(objectname) %(refname:short)'
done
echo; for r in $REPOS; do echo "AFTER  $(dig $r)"; done
echo "BEFORE (for comparison):$BEFORE_ALL"
printf "=== skipped:%s\n" "${SKIPPED:- none}"
rm -f "$PSF" "$LSF" "$LSR" "$LSE"
