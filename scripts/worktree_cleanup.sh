#!/bin/bash
# Worktree cleanup executor (universal rules, "Worktree lifecycle", stage "Clean up").
#
# usage: worktree_cleanup.sh dry|apply WORKLIST
#
# WORKLIST: one item per line, `repo|path suffix|expected short HEAD|expected branch`. The path suffix is the end of a path
# printed by `git worktree list` of that repository, without a leading slash. The script matches it as plain text against the
# end of each path after a `/`, so it starts at a path component (`wt` matches `.../wt` and never `.../awt`, and a leading
# slash matches nothing) and cannot contain `|`. Exactly one worktree must match, otherwise the run stops. A matching path
# that contains a backslash also stops the run. The repository field names a directory below TT_WORKSPACE; a `..` component
# in it would leave TT_WORKSPACE and stops the run.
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
#   - a worklist item that does not have exactly four non-empty fields, whose repository field has a `..` component, or
#     whose expected head is shorter than 7 characters;
#   - a missing VS Code storage file;
#   - an item whose path does not resolve to exactly one entry of `git worktree list` of its repository (the path comes
#     from that list, never from a prefix), a resolved path that contains a backslash or does not start with
#     TT_SCRATCH_PREFIX, a HEAD that does not start with the expected head, or a branch that is not the expected one;
#   - apply only: the path still exists after `git worktree remove` returned 0.
#
# Item gates: an item that fails one is skipped and reported, and the run goes on. Per item, in this order:
#   1. the directory exists; the registered path is its physical path, so no symlink stands in the path or in one of its
#      parents (the checks and the deletion then work on one directory); the path holds only printable ASCII characters
#      (ps and lsof print any other character differently in each locale; the rejection holds only while the filter step
#      that tests the path succeeds, see "What a pass does" below); and the directory is not empty (an empty directory is
#      reported with the command that prunes it; the script never prunes);
#   2. the path is not named in the VS Code storage file (a worktree named there is in use);
#   3. `ps` and `lsof` ran with exit 0 and printed output; otherwise every item that reaches this gate is skipped (the
#      process gate fails closed);
#   4. no process uses the worktree. A process does when its command line holds the path or the name of its session
#      directory (field 6 of the path split on `/`), or when a row of the open-file list (an open file or the working
#      directory) holds the path; the match is conservative, see "What a pass does" below. A longer name does not match:
#      the path counts only when the next character cannot continue a file name
#      (the end, `/`, or any character except a letter, a digit, and . _ - + @ % ~), and the session directory name only
#      when neither the character before it nor the one after it can. A process in `wt2` or `radar-wt` does not use `wt`,
#      and a session directory name that is followed or preceded by such a character (`SID.old`, `x-SID`) is another name.
#      The path is not tested on its left: a command line that holds it inside a longer absolute path still counts. A path
#      with no sixth component has no session directory name: every row of the process table then counts, so the gate
#      stays closed. The exit status of the two filters is read: a filter that fails skips the item, like a `ps` or `lsof`
#      that fails. A multibyte character in another process's row cannot stop a filter: the test for "can continue a name"
#      is a lookup in a fixed list of ASCII characters, so such a character ends the name (the row blocks);
#   5. HEAD is the expected head;
#   6. HEAD is an ancestor of origin/main, so the branch holds no commit that is not integrated;
#   7. no index entry carries a flag that hides a change from `git status` (`git ls-files -v` shows every entry as `H`:
#      assume-unchanged and skip-worktree entries block the item; a sparse checkout is blocked only through such an entry,
#      so one whose entries all show `H` passes);
#      and `git status --ignored`, run with --untracked-files=normal and --ignore-submodules=none whatever the
#      configuration says and with its exit status read, shows nothing but `!!` entries that the allowlist below names:
#      caches, and the installed payload of a ToolTempest pin (scripts/, schemas/, docs/tooltempest/ and the receipt;
#      each file is named in the allowlist below, and the distribution tests fail when MANIFEST.txt lists an installed
#      file that the allowlist lacks). A modified, staged or untracked entry, an ignored entry that is not allowlisted,
#      and an allowlisted ignored directory that holds a `.git` or an `objects` entry at any depth (a nested repository,
#      a bare repository, another worktree, a submodule) block the item;
#   8. the branch exists and its tip is the expected head;
#   9. `git rev-list --count origin/main..BRANCH` is 0 (a second check of the branch itself).
#
# Apply mode, per item: it runs gates 1 to 9 again, with their output hidden (a failure skips the item "at apply
# time"); then it reads the process table and the open-file list anew and repeats gate 4 on that reading, which is taken
# after the last slow step and just before the removal (a failure skips the item "at apply time"); then `git worktree
# remove` (a refusal skips the item); then it checks that the path is gone (run stop, above), that the branch still
# exists, that its tip is the one before the removal, and that no worktree has it checked out (a failure skips the item
# and leaves the branch as it is; so does a Git command of these checks that exits non-zero, an empty list of worktrees
# (a list always names the main worktree) and a failed filter of that list: none of them is read as "the branch is not
# checked out"; the one exception is `rev-parse -q --verify` exit 1, which means that the branch vanished); then it reads the
# branch tip once more, immediately before the deletion, and skips the item if it changed; then `git branch -d` (a refusal
# skips the item and leaves the branch); then it lists the local keys of the configuration (`git config --local`), and for
# a `branch.NAME` section that `git branch -d` left behind in that listing it runs `git config --remove-section`. It prints
# a LEFTOVER line when that removal fails and when the listing of the keys fails (a failed removal adds no skip and no exit
# code; the script exited 0 when the listing failed). A section that comes from an included configuration file is not in
# that listing: the script does not remove it and prints no LEFTOVER line.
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
#   - Gate 4 is conservative, not exact. It blocks when the path or the session directory name stands in a row of the
#     process table or of the open-file list with a character after it that cannot continue a name. That covers a process
#     in the worktree, and also a row that only holds the path inside a longer path, in a quoted option, after a comma or a
#     space, or before a non-ASCII byte. It does not block a longer name (`wt2`, `radar-wt`). A block is no proof that a
#     process works in the worktree; a pass is no proof that none does.
#   - Gate 4 rests on `ps` and `lsof` exiting 0 and printing output. Whether that output is complete (every process,
#     every open file, the processes of other users) is not verified. A process that holds nothing in the worktree and
#     names neither the path nor the session directory is not seen.
#   - The rejection of a path with a character that is not printable ASCII (gate 1) holds only while the filter step that
#     tests the path succeeds. An independent audit of commit 5a227fd measured this: with an exit 42 and empty output
#     injected into that step (C locale), a path with a non-ASCII character was admitted, and apply removed the worktree
#     while a process held it as its working directory.
#   - Every check is a point-in-time check, and the script takes no lock. The process table and the open-file list are
#     read once at the start of the run (a dry run decides on that reading) and, in apply mode, once more for each item
#     just before `git worktree remove`; that last reading authorizes the removal. A process that starts after it, and a
#     commit, a file or a symlink that appears after the check of its gate and before the removal, are not detected.
#   - The branch is deleted by `git branch -d`, so Git itself refuses, at the moment of deletion, a branch that any worktree
#     has checked out, deletes a symbolic ref itself and never its target, and refuses a tip that the branch's upstream does
#     not contain (the repository's HEAD, for a branch without upstream). The same audit measured three limits of that:
#     - A branch name that became a symbolic ref after another worktree took the branch is not protected. `git branch -d`
#       deleted the alias, the canonical branch that it named stayed, and the HEAD of the other worktree no longer resolved
#       (`git rev-parse --verify HEAD` there exited 128). This held when the substitution came before the listing after the
#       removal and when it came immediately before the deletion.
#     - The upstream, or the HEAD of the repository for a branch without one, decides whether Git refuses; the repository's
#       main does not. A tip that gate 6 verified in origin/main was refused when that upstream or HEAD did not contain it
#       (also when main contained it), and was deleted when it did contain it (also when main was behind origin/main). When
#       the branch stays, the worktree is removed and the item is skipped with the reason.
#     - `git branch -d` reads the tip again after the script's last read, which happens immediately before the call: a tip
#       that moves in between to a commit that the upstream (or the HEAD) contains is deleted. A branch configured with itself
#       as its upstream was deleted when its tip moved in that interval to a new commit that origin/main does not contain: no
#       ref then contained that commit, and the reflog of the branch was gone. The commit object was still present afterwards
#       (`git cat-file -t` printed `commit`) and can be found by its SHA; the script runs no garbage collection, and how long
#       the object survives was not measured.
#     The ancestry check of gate 6 runs once per gate pass (twice in apply mode), not at the moment of deletion.
#   - Gate 7 passes an ignored entry that the allowlist names. A modified, staged or untracked entry, and an ignored
#     entry that the allowlist does not name, block the item. The index flags, `--untracked-files=normal` and
#     `--ignore-submodules=none` close the ways to hide a change from `git status` that were reproduced; other settings
#     that change how Git compares files (`core.fsmonitor`, `core.fileMode`, filters) are not neutralized and not
#     verified. A nested repository is found by a `.git` or `objects` entry; a directory with such a name that is no
#     repository also blocks.
#   - A partial outcome is possible. When `git worktree remove` has exited 0 and then the branch tip has changed,
#     another worktree has the branch checked out (not when the branch name became a symbolic ref, see above), or
#     `git branch -d` refuses, the worktree is removed and the branch stays; if the branch has vanished, the script only
#     reports that. After its `=== [R] PATH` heading line, such an item prints, in this order: the two lines of the process
#     reading taken just before the removal; the command line `$ git -C REPO worktree remove PATH` and the line `[exit 0]`
#     followed by Git's output (normally none); for a `git branch -d` refusal, also the command line
#     `$ git -C REPO branch -d BRANCH` and `[exit N]` with Git's message; and a SKIP line. The other three cases print
#     nothing between the `[exit 0]` line and their SKIP line. The script goes on with the next item, lists the item under
#     `=== skipped:` in its last lines, and exits 0. The directory and Git's registration of the worktree are gone. The
#     test suite reproduces the `git branch -d` refusal (a branch without upstream whose tip is in origin/main while the
#     repository's HEAD does not contain it), the branch checked out in another worktree, and the failure of each Git
#     command and of the filter of the checks after the removal; the vanished branch and the tip that changed at the
#     re-check are read from the code.
#   - The allowlist matches the paths that `git status --ignored` prints, not the content behind them. Git prints a
#     wholly ignored directory as one entry, and an allowlisted path covers every file inside it, except a `.git` or an
#     `objects` entry (gate 7). Such a file is not read, compared or counted as a change, and `git worktree remove` does
#     not count an ignored file either, so the file is deleted with the worktree.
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
    scripts/tt_pin_check.py|scripts/check_mutable_reads.py|scripts/worktree_cleanup.sh|scripts/evidence.py|scripts/codecheck.py|scripts/codecheck_launch.py|scripts/check-adr-citation.sh|scripts/test_adr_citation_check.py|scripts/shared_checks.py|scripts/codecheck_push.py) return 0;;   # installed payload files added since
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
  case "/$f1/" in */../*) die "the repository field leaves TT_WORKSPACE (a '..' component): $f1";; esac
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

# awk helpers of gate 4. holds(s, p): s holds the text p anywhere, and the character after it cannot continue a file name
# (so s may hold p inside a longer path or after a comma; that is more than "equal to p or below it"). names(s, t): s holds
# the name t as a whole (neither neighbour can continue a name); an empty name matches every row. The values reach awk
# through ENVIRON, not -v (awk reads backslash escapes in a -v value).
HOLDS='function cont(c) { return c != "" && index("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._@%+~-", c) > 0 }
function holds(s, p,   i) { while ((i = index(s, p)) > 0) { if (!cont(substr(s, i + length(p), 1))) return 1; s = substr(s, i + 1) } return 0 }
function names(s, t,   i, o, b) { if (t == "") return 1; o = 0
  while ((i = index(substr(s, o + 1), t)) > 0) { i += o; b = (i == 1) ? "" : substr(s, i - 1, 1)
    if (!cont(b) && !cont(substr(s, i + length(t), 1))) return 1; o = i }
  return 0 }
'
proc_gate() {  # gate 4 for the worktree $P on the current reading of the process table and the open-file list; returns 0 if nothing uses it
  IFS=/ read -r _ _ _ _ _ SID _ <<SID_EOF   # field 6 of the path split on `/` (the first field is empty); no process, no filter
$P
SID_EOF
  if [ -n "$PS_ERR$LS_ERR" ]; then GATE_WHY="${PS_ERR:+$PS_ERR }${LS_ERR}"; echo "   gate lsof/ps: cannot tell whether a process uses the worktree: $GATE_WHY"; return 1; fi
  # this script is not a user of the worktree: its own ps rows (pid $$, its subshells and children) and its own
  # open-file rows other than the working directory are left out; every other process still counts
  # Each filter prints its first two rows itself (`exit` after the second) and its exit status is read: behind `| head -2`
  # an awk that aborted would read as "no process". The character test of `cont` is a lookup in a fixed list, not a regex:
  # the system awk aborts a regex match in a UTF-8 locale on a multibyte character that `substr` cut in two, and the rows
  # after it were never read. The rows of the process table that name the temporary file PSF are the script's own readers
  # and are left out.
  LSM=$(TT_P="$P" awk -F'\t' -v me="$$" "$HOLDS"'($1!=me || $3=="cwd") && holds($0, ENVIRON["TT_P"]) { print; if (++n == 2) exit }' "$LSF") \
    || { GATE_WHY="the lsof filter failed, so it cannot be told whether a process uses the worktree"; echo "   gate lsof/ps: $GATE_WHY"; return 1; }
  PSM=$(TT_P="$P" TT_SID="$SID" TT_PSF="$PSF" awk -v me="$$" "$HOLDS"'$1!=me && $2!=me && index($0, ENVIRON["TT_PSF"]) == 0 && (holds($0, ENVIRON["TT_P"]) || names($0, ENVIRON["TT_SID"])) { print; if (++n == 2) exit }' "$PSF") \
    || { GATE_WHY="the ps filter failed, so it cannot be told whether a process uses the worktree"; echo "   gate lsof/ps: $GATE_WHY"; return 1; }
  echo "   gate lsof: ${LSM:-none}   ps: ${PSM:-none}"; [ -z "$LSM$PSM" ] || return 1
}

gate() {  # $1 repo $2 path $3 tip $4 branch ; prints details; returns 0 if all gates pass
  R=$1; P=$2; TIP=$3; BR=$4; REPO="$M/$R"; G="git -C $REPO"; GATE_WHY=""
  [ -d "$P" ] || { echo "   gate: directory missing"; return 1; }
  # one physical path: the process, scope and status checks use the registered spelling and the deletion follows the
  # symlinks, so a symlink in the path (the worktree itself or any parent) would send them to different directories
  PHYS=$(cd -P -- "$P" 2>/dev/null && pwd -P) || PHYS=""
  if [ "$PHYS" != "$P" ]; then
    GATE_WHY="the registered path is not its physical path (${PHYS:-unresolved}): a symlink in the path would send the checks and the deletion to different directories"
    echo "   gate: $GATE_WHY"; return 1
  fi
  if [ -n "$(printf '%s' "$P" | LC_ALL=C tr -d ' -~')" ]; then
    GATE_WHY="the path has a character that is not printable ASCII, and ps and lsof print such a character differently in each locale, so a process in it could be missed"
    echo "   gate: $GATE_WHY"; return 1
  fi
  if empty_dir "$P"; then
    GATE_WHY="the directory is empty, so there is no checkout to inspect (processes were not checked); Git still lists the worktree: run 'git -C $REPO worktree prune' (add -n to preview), this script does not prune"
    echo "   gate: $GATE_WHY"; return 1
  fi
  n=$(grep -c -F -- "$P" "$ST"); echo "   gate storage.json matches: $n"; [ "$n" = 0 ] || return 1
  proc_gate || return 1
  H=$(git -C "$P" rev-parse HEAD); case "$H" in "$TIP"*) echo "   gate HEAD == $TIP: yes";; *) echo "   gate HEAD $H != $TIP"; return 1;; esac
  $G merge-base --is-ancestor "$H" origin/main && echo "   gate ancestor of origin/main: yes" || { echo "   gate ancestor of origin/main: NO"; return 1; }
  # an index flag (assume-unchanged `h`, skip-worktree `S`) hides a changed tracked file from `git status`: every entry must be `H`
  FL=$(git -C "$P" ls-files -v) || { echo "   gate index flags: git ls-files failed"; return 1; }
  HID=$(printf '%s\n' "$FL" | grep -v -e '^H ' -e '^$'); [ $? -le 1 ] || { echo "   gate index flags: the list could not be read"; return 1; }
  [ -z "$HID" ] || { echo "      index flag that hides changes from git status (assume-unchanged or skip-worktree): $(printf '%s\n' "$HID" | head -3 | tr '\n' ' ')"; return 1; }
  # -u normal overrides status.showUntrackedFiles and --ignore-submodules=none overrides diff.ignoreSubmodules and
  # submodule.NAME.ignore; an exit status that is not 0 must not read as an empty status
  OUT=$(git -C "$P" status --porcelain=v1 --ignored --untracked-files=normal --ignore-submodules=none) || { echo "   gate status --ignored: git status failed"; return 1; }
  BAD=0; N=0
  while IFS= read -r l; do [ -z "$l" ] && continue; N=$((N+1)); c=${l:0:2}; f=${l:3}
    case "$c" in
      '!!') if ! allow "$f"; then echo "      not allowlisted: $l"; BAD=1
            else   # an allowlisted ignored directory is deleted with its content: not when a repository or a worktree is inside it
              case "$f" in */)   # a `.git` entry (repository, worktree, submodule) or an `objects` entry (a bare repository has no `.git`)
                nest=$(find "$P/$f" \( -name .git -o -name objects \) -print -quit 2>&1); rc=$?
                if [ $rc -ne 0 ]; then echo "      could not scan the allowlisted ignored directory $f for a nested repository (find exit $rc): $nest"; BAD=1
                elif [ -n "$nest" ]; then echo "      nested git repository or worktree in an allowlisted ignored directory: $nest"; BAD=1; fi;; esac
            fi;;
      *) echo "      blocking entry: $l"; BAD=1;;
    esac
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
  case "$cur" in "$TIP"*) ;; *) skip "[$R] $P: the branch tip is no longer the verified head $TIP (at apply time)"; continue;; esac
  # the reading that authorizes the removal: taken after the slow gates above, just before `git worktree remove`
  read_procs; echo "   process reading taken just before the removal:"
  proc_gate || { skip "[$R] $P: gate failed at apply time, in the process reading taken just before the removal${GATE_WHY:+ ($GATE_WHY)}"; continue; }
  echo "\$ git -C $REPO worktree remove $P"
  OUT=$($G worktree remove "$P" 2>&1); rc=$?; echo "[exit $rc] $OUT"
  if [ $rc -ne 0 ]; then skip "[$R] $P: worktree remove refused (exit $rc): $OUT"; continue; fi
  [ ! -e "$P" ] || die "path still exists after remove"
  # the checks of the branch, in this order; each of them keeps the branch when it cannot be made. A listing of worktrees
  # always names the main worktree, so an empty listing is a failed one; `grep -q` exits 1 for "no match" and 2 or more for
  # an error, and only 1 means that no worktree has the branch checked out
  LST=$($G worktree list --porcelain) || { skip "[$R] $BR: the worktree list could not be read after the removal (exit $?)"; continue; }
  [ -n "$LST" ] || { skip "[$R] $BR: the worktree list after the removal was empty, so it cannot be told whether a worktree has the branch"; continue; }
  printf '%s\n' "$LST" | grep -qx -- "branch refs/heads/$BR"; rc=$?
  case $rc in
    0) skip "[$R] $BR: still checked out"; continue;;
    1) ;;
    *) skip "[$R] $BR: the filter of the worktree list failed (exit $rc), so it cannot be told whether a worktree has the branch"; continue;;
  esac
  # the tip is read once more immediately before the deletion; `rev-parse -q --verify` exits 1 for a ref that does not exist,
  # and any other status is a check that did not run
  cur2=$($G rev-parse -q --verify "refs/heads/$BR"); rc=$?
  if [ $rc -ne 0 ]; then
    [ $rc -eq 1 ] && skip "[$R] $BR: vanished" || skip "[$R] $BR: could not be re-checked after the removal (exit $rc)"; continue
  fi
  [ "$cur2" = "$cur" ] || { skip "[$R] $BR: tip changed at re-check"; continue; }
  # Git refuses here a branch that any worktree has checked out, at the moment of deletion, and deletes a symbolic ref
  # itself, never its target; it also refuses a tip that the branch's upstream does not contain (the repository's HEAD, for a
  # branch without upstream), although gate 6 has verified the tip against origin/main
  echo "\$ git -C $REPO branch -d $BR"
  OUT=$($G branch -d "$BR" 2>&1); rc=$?; echo "[exit $rc] $OUT"
  if [ $rc -ne 0 ]; then
    skip "[$R] branch -d $BR refused (exit $rc), the branch stays: $OUT -- the script verified the tip in origin/main (gate 6); git branch -d also refuses a tip that the branch's upstream does not contain (the repository's HEAD, for a branch without upstream), and a branch that a worktree has checked out"; continue
  fi
  # `git branch -d` removes the branch.NAME section of the configuration and only warns when it cannot. What is left is found by
  # listing the keys, not by the text of a message: a key of exactly this section is `branch.NAME.` plus a name with no dot
  KEYS=$($G config --local --name-only --get-regexp '^branch\.' 2>&1); rc=$?   # exit 1: the repository configuration has no such key
  if [ $rc -eq 0 ]; then
    LEFT=0
    while IFS= read -r k; do case "$k" in "branch.$BR."*) case "${k#"branch.$BR."}" in *.*) ;; *) LEFT=1;; esac;; esac; done <<KEYS_EOF
$KEYS
KEYS_EOF
    if [ $LEFT = 1 ]; then
      OUT=$($G config --remove-section "branch.$BR" 2>&1); rc=$?
      [ $rc -eq 0 ] || echo "   LEFTOVER: the section [branch \"$BR\"] of the configuration of $REPO was not removed (exit $rc): $OUT"
    fi
  elif [ $rc -ne 1 ]; then
    echo "   LEFTOVER: the configuration of $REPO could not be read, so it is not known whether the section [branch \"$BR\"] is gone (exit $rc): $KEYS"
  fi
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
