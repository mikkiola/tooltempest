#!/usr/bin/env bash
# Pre-push check of universal rule DR-11 (docs/tooltempest/universal-rules.md):
# fails if a literal ADR-NNNN citation is found in docs/ARCHITECTURE.md,
# docs/ROADMAP.md, or docs/CONSTITUTION.md. These three describe decisions in
# prose without citing a specific ADR number. docs/BACKLOG.md is exempt by
# DR-11 (task log, not architectural description); it is not checked here, by
# design, not by omission.
#
# Shared implementation of DR-11, delivered to consumers from ToolTempest
# (ADR-0026). It is Brain's copy (fa0c8f1) plus one deliberate fix that
# Archi-KG d13c6e9 introduced: the documents of the tip are read before
# `git grep`, because `git grep` exits 1 (no match) also when a document
# object cannot be read. Do not drop that block.
# A second deviation: local replacement objects (`git replace`) are ignored, because
# the receiver does not see them. Do not drop that line either.
#
# Input: Git's pre-push standard input, one line per ref update:
#   <local ref> <local sha> <remote ref> <remote sha>
# For each update that publishes a commit, the script reads the three
# files from the tree of the pushed tip of that update (`git grep` on the
# commit), never from the working copy, so an unpublished draft cannot block
# a push and a citation in the pushed tip always does.
# Only plain files named like a document count: a directory, a submodule or a
# symbolic link with such a name is skipped, and a link is not followed.
# A deletion (local sha of all zeros) publishes no commit and is skipped.
# When the input holds no publishing ref update (zero bytes, or only
# deletions) there is nothing to check: the script reports N/A and exits 0.
#
# Exit status: 0 no citation (or N/A), 1 citation found, 2 a failure to
# check (unreadable, malformed or ref-less non-empty input, unknown commit,
# unreadable document object, git grep error). A failure never passes.
#
# Checks the destination file's state directly, not how a citation got
# there (manual edit, migration from BACKLOG.md) -- same "protect the
# invariant, not the writing process" design as the source project.
set -euo pipefail

# The receiver reads the real objects of the pushed commit, never a local `refs/replace` substitute.
export GIT_NO_REPLACE_OBJECTS=1

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$REPO_ROOT"

target_docs=(docs/ARCHITECTURE.md docs/ROADMAP.md docs/CONSTITUTION.md)

if ! input="$(cat && printf x)"; then
  echo "FAIL: cannot read the pre-push input."
  exit 2
fi
input="${input%x}"

found=0
checked=0
deleted=0
while read -r local_ref local_sha remote_ref remote_sha extra || [ -n "${local_ref:-}" ]; do
  [ -n "${local_ref:-}${local_sha:-}" ] || continue
  if [ -z "${local_sha:-}" ] || [ -z "${remote_sha:-}" ] || [ -n "${extra:-}" ] \
     || [[ ! "$local_sha" =~ ^[0-9a-fA-F]+$ ]]; then
    echo "FAIL: malformed pre-push input line for '${local_ref}'; expected '<local ref> <local sha> <remote ref> <remote sha>'."
    exit 2
  fi
  case "$local_sha" in
    *[!0]*) ;;                          # not all zeros: a commit is published
    *) deleted=$((deleted + 1)); continue ;;  # all zeros (any hash length): a deletion
  esac
  checked=$((checked + 1))
  if ! git rev-parse --verify --quiet "${local_sha}^{commit}" >/dev/null; then
    echo "FAIL: cannot check ${local_ref}: '${local_sha}' is not a commit in this repository."
    exit 2
  fi
  # `git grep` exits 1 for "no match" and also when an object cannot be read,
  # so it cannot tell the two apart. Read every target document of the tip
  # first; a document that is listed but cannot be read is a failure to check.
  # Only the exact entries of the three paths count, and only files: a
  # directory, a submodule or a symbolic link with the name of a document is not
  # the document.
  if ! entries="$(git ls-tree "$local_sha" -- "${target_docs[@]}")"; then
    echo "FAIL: cannot list the documents of ${local_ref} at ${local_sha}."
    exit 2
  fi
  files=()
  while read -r mode type oid path; do
    [ -n "$oid" ] || continue
    case "$type:$mode" in
      blob:120000) continue ;;   # a symbolic link is not followed
      blob:*) ;;
      *) continue ;;             # a directory or a submodule
    esac
    if ! git cat-file blob "$oid" >/dev/null; then
      echo "FAIL: cannot read a document object of ${local_ref} at ${local_sha}."
      exit 2
    fi
    files+=("$path")
  done <<< "$entries"
  [ "${#files[@]}" -gt 0 ] || continue
  rc=0
  git grep -n -E 'ADR-[0-9]+' "$local_sha" -- "${files[@]}" || rc=$?
  case "$rc" in
    0) found=1; echo "(above: ${local_ref} at ${local_sha})" ;;
    1) ;;
    *) echo "FAIL: git grep failed (status ${rc}) for ${local_ref} at ${local_sha}."; exit 2 ;;
  esac
done <<< "$input"

if [ "$checked" -eq 0 ]; then
  if [ -n "$input" ] && [ "$deleted" -eq 0 ]; then
    echo "FAIL: non-empty pre-push input holds no ref update."
    exit 2
  fi
  echo "N/A: no published commit to check for ADR-number citations."
  exit 0
fi

if [ "$found" -eq 1 ]; then
  echo "FAIL: found ADR-number citation(s) above in a top-level doc of the tip of an updated ref."
  echo "docs/ARCHITECTURE.md, docs/ROADMAP.md, and docs/CONSTITUTION.md describe decisions in prose, never by ADR number -- see universal rule DR-11 in docs/tooltempest/universal-rules.md; decisions live in docs/adr/."
  echo "(docs/BACKLOG.md is exempt -- it's a task log, not an architectural description.)"
  exit 1
fi

echo "OK: no ADR-number citations in ARCHITECTURE.md/ROADMAP.md/CONSTITUTION.md in the tip of each updated ref."
exit 0
