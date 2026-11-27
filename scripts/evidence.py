#!/usr/bin/env python3
"""Evidence records written by a tool, and a gate over them (ADR-0024).

    evidence.py run  [--repo PATH]
    evidence.py gate [--repo PATH] [--commit REV | --push-stdin]

A verified status rests on records that a tool wrote, not on text that an agent wrote. The commands that a
repository requires are listed, one per line, in `.evidence-checks` at its root (`#` starts a comment line, a
blank line is skipped, a line is split like a shell would split it, with no shell: `shlex.split`). The
repository chooses them, so a change of the list shows in a diff.

`run` executes each command of the list as it stands in the index, in the root of the work tree, and writes one
record for it under `<git common dir>/evidence/<index tree>/` (the Git directory, not a tracked file; linked
worktrees share it): `<id>.json` and `<id>.log`. It is the only command that creates a record, and it takes no
command and no exit code as an argument. A record holds `argv`, `exit_code`, `error`, `output_sha256` and
`output_bytes` (the combined stdout and stderr that was kept), `env.id` (`local:<os>-<arch>:py<ver>:git<ver>`,
no host name), `started_at` and `finished_at` (UTC), `commit` (HEAD when the command started), `tree_before`
and `tree_after` (the tree that `git write-tree` would give the index), `fit` and `unfit`. A record is unfit,
and the gate ignores it, for one or more of:

    DIRTY_BEFORE / DIRTY_AFTER  the work tree differed from the index before / after the command: an unstaged
                                change, a submodule checked out at another commit than the index pins or holding
                                an untracked file (`git diff --name-only --ignore-submodules=none`, so that
                                `ignore` settings do not hide it), or an untracked file that is not ignored
                                (`git ls-files --others --exclude-standard`)
    TREE_CHANGED                the index tree after the command is not the one before it
    NO_EXIT                     the command did not start, or a signal ended it
    TRUNCATED                   the output went over MAX_OUTPUT_BYTES (the kept bytes are what the hash covers)

The gate adds one more reason of its own: LOG_MISMATCH (the log is missing, or its bytes do not match
`output_sha256` and `output_bytes`).

`gate` reads the list from the tree of the commit it checks, never from the work tree, and prints

    CHECK <n> GREEN_NOW=<yes|no> RED_BEFORE=<yes|no> runs=<k> red=<m> :: <command>
    GATE <PASS|REFUSE|INERT|ERROR> commit=<oid> tree=<oid>

GREEN_NOW is yes when the latest fit record (by `finished_at`) of that command on the tree of the commit has
exit code 0; `runs` and `red` count the fit records of that command on that tree, so repeated runs are visible.
RED_BEFORE is yes when a fit record of the same command with a non-zero exit code exists on the tree of one of
the last RED_BEFORE_DEPTH commits before it; it is information and never changes the exit code. A list that is
absent from the tree, or that holds no command, is INERT.

`--push-stdin` reads the pre-push contract (`<local ref> <local oid> <remote ref> <remote oid>` per line) and
checks the tip of every updated ref. A deleted ref is skipped, a destination under `refs/tags/` is skipped with a
note (tags are not expanded), an oid that is repeated is checked once, empty input is INERT. For every checked ref
it prints `LIST=same|changed|new`: the list at the pushed tip against the list at the remote tip, or at
`refs/remotes/origin/main` when the remote oid is zero (a new branch), or against none when that ref does not
exist. A list that is present at the remote tip and absent at the pushed tip is REFUSE with the reason
LIST_REMOVED (it prints `LIST=changed`); a changed list changes no exit code.

Exit codes. `gate`: 0 every checked command is GREEN_NOW or the result is INERT; 1 REFUSE; 2 ERROR (Git, list,
input or an internal error, never a pass). When refs differ, 2 wins over 1. `run`: 0 every command ran, is fit and
exited 0, or the result is INERT; 1 a command exited non-zero or its record is unfit; 2 the run could not be done
(the index holds unmerged entries, the list is invalid, Git or I/O failed). A usage error is exit 2 on stderr.

What a record shows, and what it does not. It shows that this tool started the command from the list on this
index tree, with the exit code, the output hash, the environment id and the times it recorded, and that the work
tree and the index tree were unchanged around it. It does not show that the command tests any requirement, that
the list is complete, that a file ignored by Git did not influence the result, or that nobody wrote the files by
hand: a user who can write the Git directory can forge a record, and a tracked file marked assume-unchanged or
skip-worktree in the index is not seen as changed. The gate checks the tip of a pushed ref, not the commits
between. `run` executes the commands of the list with the privileges of its caller. The history search of
RED_BEFORE is bounded by RED_BEFORE_DEPTH and by what the clone holds (a shallow clone holds less).

Git is read through `docops_core.gitstate` (read-only, no network, no optional locks). Standard library only.
`run` writes only the record files, in the Git directory.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import platform
import secrets
import shlex
import subprocess
import unicodedata
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from docops_core import gitstate
    from docops_core.gitstate import GitError
except Exception as exc:  # missing or broken package: never look like a pass
    sys.stderr.write("evidence.py: docops_core could not be imported: %s: %s\n" % (type(exc).__name__, exc))
    sys.exit(2)

LIST_NAME = ".evidence-checks"
SCHEMA_VERSION = 1
MAX_OUTPUT_BYTES = 16 * 1024 * 1024
MAX_RECORD_BYTES = 1024 * 1024
RED_BEFORE_DEPTH = 200
BASELINE_REF = "refs/remotes/origin/main"
# The order in which the reasons are stored in a record.
UNFIT_REASONS = ("DIRTY_BEFORE", "DIRTY_AFTER", "TREE_CHANGED", "NO_EXIT", "TRUNCATED")


class ListError(Exception):
    """`.evidence-checks` cannot be used: never read as an empty list."""


class ToolError(Exception):
    """The run or the gate cannot give a verdict. `code` is printed with the message."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _safe(value: object) -> str:
    """Text that came from a command line, a ref name or a path, safe for one terminal line: control, format,
    separator and lone-surrogate characters become escapes."""
    out = []
    for c in str(value):
        if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp"):
            out.append("\\x%02x" % ord(c) if ord(c) < 256 else "\\u%04x" % ord(c))
        else:
            out.append(c)
    return "".join(out)


def _error_code(exc: BaseException) -> str:
    return exc.code if isinstance(exc, ToolError) else "GIT_ERROR" if isinstance(exc, GitError) else "IO_ERROR"


def _show(argv: List[str]) -> str:
    return _safe(shlex.join(argv))


def _git(repo: "gitstate.Repository", *args: str, stdin: Optional[bytes] = None) -> bytes:
    # gitstate._run is the one place that sets the read-only, no-network Git environment; the checker of this
    # repository (docops_core) is its only other user, and both ship in the same pin.
    return gitstate._run(repo.cwd, list(args), stdin)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _common_dir(repo: "gitstate.Repository") -> str:
    """The Git common directory, derived as gitstate.impact_report_path does (that function returns a path
    inside it, so it cannot be reused for another subdirectory)."""
    common = _git(repo, "rev-parse", "--git-common-dir").decode("utf-8", "surrogateescape").strip()
    if not os.path.isabs(common):
        common = os.path.join(repo.cwd, common)
    return common


def _hex_length(repo: "gitstate.Repository") -> int:
    try:
        return 64 if _git(repo, "rev-parse", "--show-object-format").decode().strip() == "sha256" else 40
    except GitError:
        return 40


def _env_id(repo: "gitstate.Repository") -> str:
    try:
        words = _git(repo, "--version").decode("utf-8", "replace").split()
        git_version = words[2] if len(words) > 2 else "unknown"
    except GitError:
        git_version = "unknown"
    return "local:%s-%s:py%s:git%s" % (platform.system().lower(), platform.machine().lower() or "unknown",
                                      platform.python_version(), git_version)


# ---------------------------------------------------------------- the list

def parse_list(blob: bytes) -> List[List[str]]:
    """The commands of a list, in order. An unreadable list raises ListError; an empty one is []."""
    try:
        text = blob.decode("utf-8")
    except UnicodeDecodeError:
        raise ListError("%s is not valid UTF-8" % LIST_NAME)
    if "\0" in text:
        raise ListError("%s holds a NUL byte" % LIST_NAME)
    commands = []
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            argv = shlex.split(line)
        except ValueError as exc:
            raise ListError("line %d: %s" % (number, exc))
        if not argv or not argv[0]:
            raise ListError("line %d: no command" % number)
        commands.append(argv)
    return commands


def _list_entry(snapshot: "gitstate.Snapshot") -> Optional["gitstate.Entry"]:
    for entry in snapshot.entries:
        if entry.path == LIST_NAME and entry.stage == 0:
            return entry
    return None


def _read_list(snapshot: "gitstate.Snapshot", entry: "gitstate.Entry") -> List[List[str]]:
    if entry.mode not in gitstate.MODE_REGULAR:
        raise ListError("%s is not a regular file (mode %s)" % (LIST_NAME, entry.mode))
    return parse_list(snapshot.read_blob(entry.oid))


# ---------------------------------------------------------------- run

def _dirty_paths(repo: "gitstate.Repository") -> List[str]:
    """Paths where the work tree differs from the index: tracked files changed or deleted, and untracked files
    that Git does not ignore."""
    changed = _git(repo, "diff", "--name-only", "--no-ext-diff", "--no-renames", "--ignore-submodules=none", "-z")
    untracked = _git(repo, "ls-files", "--others", "--exclude-standard", "-z")
    names = {raw.decode("utf-8", "surrogateescape") for raw in (changed + b"\0" + untracked).split(b"\0") if raw}
    return sorted(names)


def _index_tree(repo: "gitstate.Repository", hex_length: int) -> Optional[str]:
    return gitstate.index_tree_oid(gitstate.index_snapshot(repo).entries, hex_length)


def _execute(argv: List[str], cwd: str, limit: int) -> Tuple[Optional[int], bytes, bool, Optional[str]]:
    """Start `argv` without a shell and wait for it. Returns (exit code or None, kept output, truncated, error).
    stdout and stderr are one stream; what goes past `limit` is read and dropped, so the command never blocks."""
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
    except (OSError, ValueError) as exc:
        return None, b"", False, "%s: %s" % (type(exc).__name__, exc)
    kept: List[bytes] = []
    size = 0
    truncated = False
    try:
        while True:
            data = proc.stdout.read1(65536)
            if not data:
                break
            room = limit - size
            if room > 0:
                kept.append(data[:room])
                size += min(len(data), room)
            if len(data) > room:
                truncated = True
        code = proc.wait()
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    finally:
        proc.stdout.close()
    if code < 0:
        return None, b"".join(kept), truncated, "ended by signal %d" % -code
    return code, b"".join(kept), truncated, None


def _write_atomic(path: str, data: bytes) -> None:
    tmp = "%s.tmp-%s" % (path, secrets.token_hex(4))
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _run_one(repo: "gitstate.Repository", common: str, env_id: str, hex_length: int,
             argv: List[str]) -> Tuple[dict, str]:
    """Run one command, write its record. Returns (record, path of the record file)."""
    tree_before = _index_tree(repo, hex_length)
    if tree_before is None:
        raise ToolError("UNMERGED_INDEX", "the index holds unmerged entries and has no tree")
    dirty_before = _dirty_paths(repo)
    commit = gitstate.head_commit(repo)
    started = _now()
    code, output, truncated, error = _execute(argv, repo.cwd, MAX_OUTPUT_BYTES)
    finished = _now()
    tree_after = _index_tree(repo, hex_length)
    dirty_after = _dirty_paths(repo)

    reasons = set()
    if dirty_before:
        reasons.add("DIRTY_BEFORE")
    if dirty_after:
        reasons.add("DIRTY_AFTER")
    if tree_after != tree_before:
        reasons.add("TREE_CHANGED")
    if code is None:
        reasons.add("NO_EXIT")
    if truncated:
        reasons.add("TRUNCATED")
    unfit = [reason for reason in UNFIT_REASONS if reason in reasons]

    stamp = finished.replace("-", "").replace(":", "").replace(".", "")
    record_id = "%s-%s" % (stamp, secrets.token_hex(4))
    record = {
        "schema_version": SCHEMA_VERSION,
        "id": record_id,
        "argv": argv,
        "exit_code": code,
        "error": error,
        "output_sha256": hashlib.sha256(output).hexdigest(),
        "output_bytes": len(output),
        "env": {"id": env_id},
        "started_at": started,
        "finished_at": finished,
        "commit": commit,
        "tree_before": tree_before,
        "tree_after": tree_after,
        "fit": not unfit,
        "unfit": unfit,
    }
    directory = os.path.join(common, "evidence", tree_before)
    os.makedirs(directory, exist_ok=True)
    base = os.path.join(directory, record_id)
    _write_atomic(base + ".log", output)  # the log first: a record file never exists without its log
    _write_atomic(base + ".json", (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    for name, paths in (("DIRTY_BEFORE", dirty_before), ("DIRTY_AFTER", dirty_after)):
        if paths:
            print("NOTE %s: %s%s" % (name, ", ".join(_safe(p) for p in paths[:5]),
                                     " (and %d more)" % (len(paths) - 5) if len(paths) > 5 else ""))
    return record, base + ".json"


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        repo = gitstate.open_repository(args.repo)
        hex_length = _hex_length(repo)
        snapshot = gitstate.index_snapshot(repo)
        if gitstate.index_tree_oid(snapshot.entries, hex_length) is None:
            raise ToolError("UNMERGED_INDEX", "the index holds unmerged entries and has no tree; nothing was run")
        entry = _list_entry(snapshot)
        if entry is None:
            print("RUN INERT: %s is not in the index; no record was written" % LIST_NAME)
            return 0
        try:
            commands = _read_list(snapshot, entry)
        except ListError as exc:
            raise ToolError("LIST_INVALID", str(exc))
        if not commands:
            print("RUN INERT: %s holds no command; no record was written" % LIST_NAME)
            return 0
        common = _common_dir(repo)
        env_id = _env_id(repo)
        worst = 0
        for number, argv in enumerate(commands, start=1):
            record, path = _run_one(repo, common, env_id, hex_length, argv)
            good = record["fit"] and record["exit_code"] == 0
            worst = max(worst, 0 if good else 1)
            print("RUN %d/%d exit=%s fit=%s%s record=%s :: %s" % (
                number, len(commands), "none" if record["exit_code"] is None else record["exit_code"],
                "yes" if record["fit"] else "no",
                " unfit=" + ",".join(record["unfit"]) if record["unfit"] else "", _safe(path), _show(argv)))
        print("RUN DONE commands=%d tree=%s" % (len(commands), record["tree_before"]))
        return worst
    except ToolError as exc:
        print("RUN ERROR %s: %s" % (exc.code, _safe(exc)))
        return 2
    except (GitError, OSError) as exc:
        print("RUN ERROR %s: %s" % (_error_code(exc), _safe(exc)))
        return 2


# ---------------------------------------------------------------- gate

def _is_timestamp(value: object) -> bool:
    """Whether `value` has the form that `_now` writes; the gate orders records by it."""
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    return parsed.strftime("%Y-%m-%dT%H:%M:%S.%fZ") == value  # strptime also accepts unpadded fields


def _check_record(path: str, tree: str) -> Tuple[Optional[dict], List[str]]:
    """Validate one record file on `tree`. Returns (the usable fields, []) or (None, the reasons it is ignored)."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_RECORD_BYTES + 1)
        doc = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_RECORD_BYTES else None
    except (ValueError, UnicodeDecodeError, RecursionError):  # RecursionError: JSON nested deeper than the parser allows
        doc = None
    if not isinstance(doc, dict):
        return None, ["BAD_RECORD"]
    argv, unfit = doc.get("argv"), doc.get("unfit")
    if not (type(doc.get("schema_version")) is int and doc["schema_version"] == SCHEMA_VERSION
            and isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv)
            and isinstance(unfit, list) and all(isinstance(u, str) for u in unfit)
            and isinstance(doc.get("fit"), bool) and _is_timestamp(doc.get("finished_at"))
            and isinstance(doc.get("output_sha256"), str) and type(doc.get("output_bytes")) is int):
        return None, ["BAD_RECORD"]
    if doc["fit"] is not True or unfit:
        return None, list(unfit) or ["BAD_RECORD"]
    code = doc.get("exit_code")
    if type(code) is not int or doc.get("tree_before") != tree or doc.get("tree_after") != tree:
        return None, ["BAD_RECORD"]
    try:
        with open(path[:-len(".json")] + ".log", "rb") as handle:
            log = handle.read()
    except OSError:
        return None, ["LOG_MISMATCH"]
    if len(log) != doc["output_bytes"] or hashlib.sha256(log).hexdigest() != doc["output_sha256"]:
        return None, ["LOG_MISMATCH"]
    return {"argv": argv, "exit_code": code, "finished_at": doc["finished_at"],
            "name": os.path.basename(path)}, []


def _load_records(common: str, tree: str) -> Tuple[List[dict], Dict[str, int]]:
    """The usable records of `tree`, and, per reason, how many records were ignored for it."""
    directory = os.path.join(common, "evidence", tree)
    try:
        names = sorted(os.listdir(directory))
    except FileNotFoundError:
        return [], {}
    records: List[dict] = []
    ignored: Dict[str, int] = {}
    for name in names:
        if not name.endswith(".json"):
            continue
        record, reasons = _check_record(os.path.join(directory, name), tree)
        if record is not None:
            records.append(record)
        for reason in reasons:
            ignored[reason] = ignored.get(reason, 0) + 1
    return records, ignored


def _ancestor_trees(repo: "gitstate.Repository", commit: str, own_tree: str) -> List[str]:
    out = _git(repo, "log", "--no-show-signature", "--format=%T", "-n", str(RED_BEFORE_DEPTH), "--end-of-options",
               commit).decode().split()
    trees: List[str] = []
    for oid in out:
        if not gitstate.is_oid(oid):
            raise GitError("git log printed %r, not a tree id" % oid[:80])
        if oid != own_tree and oid not in trees:
            trees.append(oid)
    return trees


class Gate:
    """The verdict on one commit: the lines to print and its status."""

    def __init__(self, commit: str, tree: str):
        self.commit, self.tree = commit, tree
        self.status = "INERT"
        self.notes: List[str] = []
        self.checks: List[str] = []
        self.reasons: List[str] = []
        self.list_oid: Optional[str] = None
        self.printed = False

    def lines(self, status: Optional[str] = None, extra_reasons: Tuple[str, ...] = ()) -> List[str]:
        return (["NOTE " + n for n in self.notes] + self.checks
                + ["REASON " + r for r in list(self.reasons) + list(extra_reasons)]
                + ["GATE %s commit=%s tree=%s" % (status or self.status, self.commit or "-", self.tree or "-")])


def _gate_commit(repo: "gitstate.Repository", common: str, rev: str) -> Gate:
    snapshot = gitstate.commit_snapshot(repo, rev)
    commit, tree = snapshot.identity["commit"], snapshot.identity["tree"]
    gate = Gate(commit, tree)
    entry = _list_entry(snapshot)
    if entry is None:
        gate.notes.append("%s is not in the tree of this commit" % LIST_NAME)
        return gate
    gate.list_oid = entry.oid
    try:
        commands = _read_list(snapshot, entry)
    except ListError as exc:
        gate.status = "ERROR"
        gate.reasons.append("LIST_INVALID: %s" % _safe(exc))
        return gate
    if not commands:
        gate.notes.append("%s holds no command" % LIST_NAME)
        return gate

    records, ignored = _load_records(common, tree)
    if ignored:
        gate.notes.append("records ignored on this tree: " + ", ".join(
            "%s=%d" % (why, count) for why, count in sorted(ignored.items())))
    evidence_root = os.path.join(common, "evidence")
    try:
        present = set(os.listdir(evidence_root))
    except FileNotFoundError:
        present = set()
    earlier = [t for t in _ancestor_trees(repo, commit, tree) if t in present]
    earlier_records = {t: _load_records(common, t)[0] for t in earlier}

    refused = False
    for number, argv in enumerate(commands, start=1):
        mine = [r for r in records if r["argv"] == argv]
        latest = max(mine, key=lambda r: (r["finished_at"], r["name"])) if mine else None
        green = latest is not None and latest["exit_code"] == 0
        red_before = any(r["argv"] == argv and r["exit_code"] != 0
                         for t in earlier for r in earlier_records[t])
        refused = refused or not green
        gate.checks.append("CHECK %d GREEN_NOW=%s RED_BEFORE=%s runs=%d red=%d :: %s" % (
            number, "yes" if green else "no", "yes" if red_before else "no", len(mine),
            sum(1 for r in mine if r["exit_code"] != 0), _show(argv)))
    gate.status = "REFUSE" if refused else "PASS"
    return gate


def _parse_push(raw: bytes) -> List[dict]:
    """One request per non-blank stdin line; a malformed line becomes an `invalid` request."""
    updates = []
    for number, line in enumerate(raw.decode("utf-8", "surrogateescape").split("\n"), start=1):
        line = line.rstrip("\r")
        if not line.strip():
            continue
        fields = line.split(" ")
        if len(fields) != 4:
            updates.append({"kind": "invalid", "line": number, "text": line[:200],
                            "error": "line %d: expected <local ref> <local oid> <remote ref> <remote oid>" % number})
            continue
        local_ref, local_oid, remote_ref, remote_oid = fields
        bad = [name for name, oid in (("local", local_oid), ("remote", remote_oid)) if not gitstate.is_oid(oid)]
        if bad:
            updates.append({"kind": "invalid", "line": number, "text": line[:200],
                            "error": "line %d: the %s object name is not a full hexadecimal OID" % (number, bad[0])})
            continue
        if gitstate.is_zero_oid(local_oid):
            kind = "deleted"
        elif remote_ref.startswith("refs/tags/"):
            kind = "tag"
        else:
            kind = "ref"
        updates.append({"kind": kind, "line": number, "local_ref": local_ref, "local_oid": local_oid,
                        "remote_ref": remote_ref, "remote_oid": remote_oid})
    return updates


def _baseline_list(repo: "gitstate.Repository", update: dict) -> Optional["gitstate.Entry"]:
    """The list entry at the remote tip, or at origin/main for a new branch; None when there is no such tree or
    it holds no list. An unavailable remote tip is a ToolError."""
    if gitstate.is_zero_oid(update["remote_oid"]):
        found = _git(repo, "for-each-ref", "--format=%(objectname)", BASELINE_REF).decode().split()
        if not found:
            return None
        rev = found[0]
    else:
        rev = update["remote_oid"]
    try:
        return _list_entry(gitstate.commit_snapshot(repo, rev))
    except GitError as exc:
        raise ToolError("REMOTE_TIP_UNAVAILABLE", "cannot read the list at %s: %s" % (rev, exc))


def _list_state(base: Optional["gitstate.Entry"], tip_oid: Optional[str]) -> Tuple[str, bool]:
    """(the LIST= value, whether the list was removed) for the list at the baseline against the pushed tip."""
    base_oid = base.oid if base is not None else None
    if tip_oid is None:
        return ("same", False) if base_oid is None else ("changed", True)
    if base_oid is None:
        return "new", False
    return ("same" if base_oid == tip_oid else "changed"), False


def _worse(first: str, second: str) -> str:
    order = ["INERT", "PASS", "REFUSE", "ERROR"]
    return max(first, second, key=order.index)


def _gate_push(repo: "gitstate.Repository", common: str, raw: bytes) -> int:
    updates = _parse_push(raw)
    if not updates:
        print("NOTE no ref update on stdin")
        print("PUSH INERT refs=0 evaluated=0 skipped=0")
        return 0
    overall = "INERT"
    evaluated = skipped = 0
    seen: Dict[str, Gate] = {}
    for update in updates:
        if update["kind"] == "invalid":
            print("REF line %d: %s" % (update["line"], _safe(update["text"])))
            print("REASON INVALID_PUSH_UPDATE: %s" % _safe(update["error"]))
            overall = _worse(overall, "ERROR")
            continue
        print("REF %s %s %s %s" % (_safe(update["local_ref"]), update["local_oid"], _safe(update["remote_ref"]),
                                   update["remote_oid"]))
        if update["kind"] == "deleted":
            print("NOTE deletion: nothing is pushed, no tree is checked")
            skipped += 1
            continue
        if update["kind"] == "tag":
            print("NOTE refs/tags/*: not checked, a tag is not expanded to a commit")
            skipped += 1
            continue
        evaluated += 1
        status = "INERT"
        try:
            oid = update["local_oid"]
            gate = seen.get(oid)
            if gate is None:
                gate = seen[oid] = _gate_commit(repo, common, oid)
            value, removed = _list_state(_baseline_list(repo, update), gate.list_oid)
            print("LIST=%s" % value)
            extra = ("LIST_REMOVED: %s exists at the remote tip and is absent in the pushed tree" % LIST_NAME,) \
                if removed else ()
            status = _worse(gate.status, "REFUSE") if removed else gate.status
            if not gate.printed:
                gate.printed = True
                for text in gate.lines(status, extra):
                    print(text)
            else:
                print("NOTE commit %s already checked above, counted once" % gate.commit)
                for reason in extra:
                    print("REASON " + reason)
        except (ToolError, GitError, OSError) as exc:
            print("REASON %s: %s" % (_error_code(exc), _safe(exc)))
            status = "ERROR"
        overall = _worse(overall, status)
    print("PUSH %s refs=%d evaluated=%d skipped=%d" % (overall, len(updates), evaluated, skipped))
    return {"INERT": 0, "PASS": 0, "REFUSE": 1, "ERROR": 2}[overall]


def _cmd_gate(args: argparse.Namespace) -> int:
    try:
        repo = gitstate.open_repository(args.repo)
        common = _common_dir(repo)
        if args.push_stdin:
            return _gate_push(repo, common, sys.stdin.buffer.read())
        gate = _gate_commit(repo, common, args.commit or "HEAD")
        for text in gate.lines():
            print(text)
        return {"INERT": 0, "PASS": 0, "REFUSE": 1, "ERROR": 2}[gate.status]
    except (GitError, OSError, ToolError) as exc:
        print("REASON %s: %s" % (_error_code(exc), _safe(exc)))
        print("GATE ERROR commit=- tree=-")
        return 2


# ---------------------------------------------------------------- command line

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evidence.py",
        description="Evidence records written by a tool, and a gate over them (ADR-0024). `run` is the only command "
                    "that creates a record; it takes no command and no exit code, only the list "
                    "%s of the repository." % LIST_NAME,
        epilog="Exit codes. gate: 0 every checked command is GREEN_NOW, or INERT; 1 REFUSE; 2 ERROR (never a "
               "pass). run: 0 all commands fit and green, or INERT; 1 a command failed or a record is unfit; "
               "2 the run could not be done. A usage error is 2.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="{run,gate}")
    run = commands.add_parser("run", help="run the commands of %s in the index and write a record for each" % LIST_NAME,
                              description="Run each command of %s as it stands in the index, in the root of the "
                                          "work tree, and write one record for it in the Git directory." % LIST_NAME)
    run.add_argument("--repo", default=".", metavar="PATH", help="a path inside the repository (default: .)")
    gate = commands.add_parser("gate", help="print, for each command of the list, whether a fit green record exists",
                               description="Read the list from the tree of a commit and print one CHECK line per "
                                           "command and one GATE line.")
    gate.add_argument("--repo", default=".", metavar="PATH", help="a path inside the repository (default: .)")
    which = gate.add_mutually_exclusive_group()
    which.add_argument("--commit", metavar="REV", help="the commit to check (default: HEAD)")
    which.add_argument("--push-stdin", action="store_true",
                       help="read '<local ref> <local oid> <remote ref> <remote oid>' lines from stdin (pre-push)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(errors="backslashreplace")
    except (AttributeError, ValueError, OSError):
        pass
    args = build_parser().parse_args(argv)
    try:
        return _cmd_run(args) if args.command == "run" else _cmd_gate(args)
    except KeyboardInterrupt:
        print("evidence.py: interrupted", file=sys.stderr)
        return 2
    except Exception as exc:  # never a pass
        print("evidence.py: internal error: %s: %s" % (type(exc).__name__, _safe(exc)), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
