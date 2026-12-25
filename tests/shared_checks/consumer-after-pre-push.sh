#!/usr/bin/env bash
# Integrated ToolTempest DocOps Protocol (Canon: ToolTempest ADR-0001)
# Pinned version in .tooltempest.lock
#
# The shared checks (ADR citations, DocOps) are the ToolTempest file
# `scripts/shared_checks.py`, installed into this clone by
# `scripts/tooling.py materialize --apply`. It reads Git's pre-push input (one
# line per ref update) and runs the checks on the tree of the commit each
# pushed ref names, never the working tree. Only exit status 0 lets the push
# continue: any other status, and a failure to start a check, block it.
#
# One boundary: when Git passes exactly zero bytes (a push with no ref updates)
# no installed file runs: neither the pin check nor the shared checks are
# invoked, and one line reports them as N/A; the project's own checks still run
# and still block. Whitespace-only or malformed input is not empty: the pin check
# receives it first and can stop the hook; the shared checks follow.
#
# The checks must receive the original standard input complete and unaltered,
# and no earlier step may consume it. The hook therefore copies its input
# byte-for-byte to a private temporary file inside this worktree's own Git
# directory first, gives the pin check and the shared checks each its own read
# of the copy, runs every other step with its input closed (</dev/null). A
# failure to make the copy blocks the push.
# The copy is removed on exit and on SIGHUP, SIGINT and SIGTERM. SIGKILL cannot
# be caught: a hook killed that way leaves a pre-push-stdin.* file in the Git
# directory (harmless to later runs; delete it by hand).
#
# Activation: git runs this hook in a clone whose repository-local
# core.hooksPath is `.githooks` (./.githooks/install.sh sets it). Where it is
# already set, writing or checking out this file activates it at once. For a
# non-empty input the hook first runs the pin check scripts/tt_pin_check.py,
# then the shared checks scripts/shared_checks.py, so the pinned payload must be
# installed and verified first (`scripts/tooling.py materialize --apply`, then
# `scripts/tooling.py verify`); without it every non-empty push is blocked.
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

GIT_DIR_ABS="$(git rev-parse --absolute-git-dir)"

# The temporary file lives only in the Git directory that belongs to this
# worktree: the directory itself for a normal clone, the per-worktree
# directory named by the `.git` file for a linked worktree.
git_dir_belongs_to_worktree() {
  local dotgit="${REPO_ROOT}/.git" target
  [ -d "$GIT_DIR_ABS" ] || return 1
  if [ -d "$dotgit" ]; then
    target="$dotgit"
  elif [ -f "$dotgit" ]; then
    target="$(sed -n 's/^gitdir: //p' "$dotgit")"
    case "$target" in
      /*) ;;
      *) target="${REPO_ROOT}/${target}" ;;
    esac
  else
    return 1
  fi
  [ -d "$target" ] || return 1
  [ "$(cd "$target" && pwd -P)" = "$(cd "$GIT_DIR_ABS" && pwd -P)" ]
}

stdin_file=""
cleanup() {
  if [ -n "$stdin_file" ]; then
    rm -f -- "$stdin_file"
  fi
  return 0
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

if ! git_dir_belongs_to_worktree; then
  echo "[pre-push] FAIL: the Git directory '${GIT_DIR_ABS}' does not belong to this worktree '${REPO_ROOT}'. Push blocked."
  exit 1
fi

umask 077
if ! stdin_file="$(mktemp "${GIT_DIR_ABS}/pre-push-stdin.XXXXXX")"; then
  stdin_file=""
  echo "[pre-push] FAIL: cannot create a temporary file for the push input in '${GIT_DIR_ABS}'. Push blocked."
  exit 1
fi
if ! chmod 600 "$stdin_file"; then
  echo "[pre-push] FAIL: cannot restrict permissions of the push input file. Push blocked."
  exit 1
fi
if ! cat > "$stdin_file"; then
  echo "[pre-push] FAIL: cannot save the push input. Push blocked."
  exit 1
fi

fail=0

if [ -s "$stdin_file" ]; then
  # The pin check runs first and gets its own copy of the input. When it does
  # not return exit status 0, the installed checker is not proven to match the
  # pinned commit, so it does not run.
  echo "[pre-push] Running pin check (scripts/tt_pin_check.py push)..."
  if ! python3 -B scripts/tt_pin_check.py push --root "$REPO_ROOT" < "$stdin_file"; then
    echo "[pre-push] FAIL: the pin check did not return exit status 0."
    echo "[pre-push] Push blocked. Fix the FAIL items above and try again."
    exit 1
  fi
fi

echo "[pre-push] Running gitleaks..."
if command -v gitleaks >/dev/null 2>&1; then
  # --redact: the verbose output of a finding must not print the secret value.
  if ! gitleaks detect --source . --no-git -v --redact </dev/null; then
    echo "[pre-push] FAIL: gitleaks found a potential secret."
    fail=1
  fi
else
  echo "[pre-push] WARNING: gitleaks not installed, skipping secret scan."
fi

# The shared checks are one ToolTempest file. It gives each check the complete
# saved input and runs every check, also after one failed. It is an installed
# file, so it runs only after the pin check above, which did not run for a
# zero-byte input: then the file is not run either.
if [ -s "$stdin_file" ]; then
  if ! python3 -B scripts/shared_checks.py pre-push --root "$REPO_ROOT" < "$stdin_file"; then
    fail=1
  fi
else
  echo "[pre-push] Pin check and shared checks: N/A -- no ref updates to validate."
fi

if [ "$fail" -eq 1 ]; then
  echo "[pre-push] Push blocked. Fix the FAIL items above and try again."
  exit 1
fi

echo "[pre-push] All hard checks passed."
exit 0
