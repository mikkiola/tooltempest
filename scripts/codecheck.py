#!/usr/bin/env python3
"""ToolTempest code check: the checker (standard library only).

The checker decides whether the Python files of the commits that a push or a pull request adds contain a
defect that Python rejects at parse time or that fails at run time. It selects commits and files, reads
them from verified Git objects (never from the work tree or the index), runs Ruff on each file, and
returns one of three verdicts: PASS, BLOCKED or NOT CHECKED. It never reports "nothing found" when it
could not look.

Two entry points exist:

* ``run(reader, request, out)``: called by the launcher (``scripts/codecheck_launch.py``), which reads
  this file from the commit C on the remote default branch and passes in the verified reader module
  (``scripts/tooling_core/objects.py``), the directory of Ruff environments and the hashes of the
  launcher and the reader that are installed.
* The command line (``tree``, ``selftest``), which runs the work-tree copy of this file and the reader
  that sits next to it. This is the only place where the checker reads a file by its own path.

The rule list below is the single source of the blocking rules and of the Ruff version.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import shlex
import sys
import tempfile
import time

RUFF_VERSION = "0.17.7"

# Parse rules: Python rejects the file before it runs. A syntax error (Ruff code "invalid-syntax") is
# always blocking and is not a rule in the select list.
PARSE_RULES = (
    "F701", "F702", "F704", "F706", "F707",
    "PLE0115", "PLE0117", "PLE0118", "PLE1142", "PLE1700", "PLE2514",
)
# Runtime rules: the code parses and fails when it runs.
RUNTIME_RULES = (
    "F633", "F821", "F822", "F823",
    "PLE0100", "PLE0241", "PLE0302", "PLE0303", "PLE0304", "PLE0305", "PLE0308", "PLE0309",
    "PLE0643", "PLE1132", "PLE1300", "PLE1307", "PLE1507",
)
BLOCKING_RULES = tuple(sorted(PARSE_RULES + RUNTIME_RULES))
SYNTAX_ERROR = "invalid-syntax"

RULE_REASON = {}
for _code in PARSE_RULES:
    RULE_REASON[_code] = "parse"
for _code in RUNTIME_RULES:
    RULE_REASON[_code] = "runtime"
RULE_REASON[SYNTAX_ERROR] = "parse"

PASS, BLOCKED, NOT_CHECKED = "PASS", "BLOCKED", "NOT CHECKED"
EXIT = {PASS: 0, BLOCKED: 1, NOT_CHECKED: 2}

LAUNCHER_PATH = "scripts/codecheck_launch.py"
READER_PATH = "scripts/tooling_core/objects.py"
CHECKER_PATH = "scripts/codecheck.py"
INSTALL_HINT = "run `python3 scripts/codecheck_launch.py install` again"

ZERO_OID = {"0" * 40, "0" * 64}
RUFF_TIMEOUT = 60.0
MODE_FILES = ("100644", "100755")
MODE_TREE = "40000"

# One planted example for each blocking rule: Ruff must report exactly that code for it.
PLANTED = {
    "F633": "import sys\nprint >> sys.stderr, 'x'\n",
    "F701": "break\n",
    "F702": "continue\n",
    "F704": "yield 1\n",
    "F706": "return 1\n",
    "F707": "try:\n    pass\nexcept:\n    pass\nexcept ValueError:\n    pass\n",
    "F821": "print(nope)\n",
    "F822": "__all__ = ['nope']\n",
    "F823": "x = 1\ndef f():\n    print(x)\n    x = 2\nf()\n",
    "PLE0100": "class A:\n    def __init__(self):\n        yield\n",
    "PLE0115": "x = 1\ndef o():\n    x = 2\n    def f():\n        nonlocal x\n        global x\n    f()\n",
    "PLE0117": "def f():\n    nonlocal x\n",
    "PLE0118": "x = 1\ndef f():\n    print(x)\n    global x\n",
    "PLE0241": "class A:\n    pass\nclass B(A, A):\n    pass\n",
    "PLE0302": "class A:\n    def __len__(self, x):\n        return 0\n",
    "PLE0303": "class A:\n    def __len__(self):\n        return 'a'\n",
    "PLE0304": "class A:\n    def __bool__(self):\n        return 'a'\n",
    "PLE0305": "class A:\n    def __index__(self):\n        return 'a'\n",
    "PLE0308": "class A:\n    def __bytes__(self):\n        return 'a'\n",
    "PLE0309": "class A:\n    def __hash__(self):\n        return 'a'\n",
    "PLE0643": "print([1, 2, 3][5])\n",
    "PLE1132": "def f(a):\n    pass\nf(a=1, **{'a': 2})\n",
    "PLE1142": "async def g():\n    pass\ndef f():\n    await g()\n",
    "PLE1300": "print('%z' % 1)\n",
    "PLE1307": "print('%d' % 'a')\n",
    "PLE1507": "import os\nos.getenv(1)\n",
    "PLE1700": "async def f():\n    yield from []\n",
    "PLE2514": "x = 'a\x00b'\n",
}
# Code that Ruff's other rules flag but that works: the check must let it pass.
WORKING_EXAMPLES = {
    "PLE0237": ("class A:\n    __slots__ = ('a',)\n    def __setattr__(self, k, v):\n"
                "        object.__setattr__(self, k, v)\n    def set(self):\n        self.b = 1\n"),
    "PLE0604": "class a:\n    pass\n__all__ = [a.__name__]\n",
    "PLE0605": "a = 1\n__all__ = sorted(['a'])\n",
    "PLE0101": "class A:\n    def __init__(self):\n        if False:\n            return 1\n",
    "PLE0307": "class A:\n    def __str__(self):\n        return b'x'\n    __str__ = lambda self: 'x'\n",
    "PLE1520": "from functools import singledispatchmethod\n@singledispatchmethod\ndef f(x):\n    return x\n",
}
STYLE_ONLY = "import os\nx=1\ny  =  2\n"
CLEAN = "def f(a):\n    return a + 1\n"


class NotChecked(Exception):
    """The check could not look at everything it had to. The message says why and what to do."""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# --- Ruff -------------------------------------------------------------------------------------------

def ruff_path(envs_dir):
    return os.path.join(envs_dir, RUFF_VERSION, "bin", "ruff")


def locate_ruff(envs_dir):
    """The Ruff executable of the checker's version, or NotChecked. Prints no guess about versions."""
    if not envs_dir:
        raise NotChecked("no directory of Ruff environments is known; run the install step")
    path = ruff_path(envs_dir)
    if not os.path.isfile(path) or not os.access(path, os.X_OK):
        raise NotChecked("no Ruff %s environment at %s; %s" % (RUFF_VERSION, path, INSTALL_HINT))
    try:
        done = subprocess.run([path, "--version"], capture_output=True, timeout=30,
                              cwd=tempfile.gettempdir(), env=_ruff_env(), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise NotChecked("Ruff at %s did not run: %s" % (path, exc))
    printed = done.stdout.decode("utf-8", "replace").strip()
    if done.returncode != 0 or printed != "ruff " + RUFF_VERSION:
        raise NotChecked("Ruff at %s prints %r, the checker needs 'ruff %s'; %s"
                         % (path, printed or "nothing", RUFF_VERSION, INSTALL_HINT))
    return path


def _ruff_env():
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tempfile.gettempdir(),
           "LC_ALL": "C.UTF-8", "RUFF_NO_CACHE": "true"}
    return env


def ruff_command(ruff, filename):
    return [ruff, "check", "--isolated", "--ignore-noqa", "--no-cache", "--target-version", "py314",
            "--select", ",".join(BLOCKING_RULES), "--output-format", "json",
            "--stdin-filename=" + filename, "-"]


def run_ruff(ruff, content, filename, cwd):
    """Ruff on one file. Returns a list of (line, code, message); raises NotChecked when no result."""
    try:
        done = subprocess.run(ruff_command(ruff, filename), input=content, capture_output=True,
                              timeout=RUFF_TIMEOUT, cwd=cwd, env=_ruff_env())
    except (OSError, subprocess.SubprocessError) as exc:
        raise NotChecked("Ruff did not finish on %s: %s" % (filename, exc))
    if done.returncode not in (0, 1):
        detail = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise NotChecked("Ruff exited %d on %s: %s" % (done.returncode, filename,
                                                       detail[-1] if detail else "no diagnostic"))
    try:
        items = json.loads(done.stdout.decode("utf-8"))   # an empty output is not "no findings"
        if not isinstance(items, list):
            raise ValueError("not a list")
        found = []
        for item in items:
            code = item.get("code") or SYNTAX_ERROR
            if item.get("code") is None and item.get("syntax_error") is False:
                raise ValueError("diagnostic without a code")
            found.append((int(item["location"]["row"]), str(code), str(item.get("message", ""))))
    except (ValueError, KeyError, TypeError) as exc:
        raise NotChecked("Ruff output on %s was not readable: %s" % (filename, exc))
    if done.returncode == 0 and found:
        raise NotChecked("Ruff exited 0 but reported findings on %s" % filename)
    if done.returncode == 1 and not found:
        raise NotChecked("Ruff exited 1 but reported no finding on %s" % filename)
    for _row, code, message in found:
        if code == "E902":
            raise NotChecked("Ruff could not read %s: %s" % (filename, message))
    return found


# --- Selection --------------------------------------------------------------------------------------

def _git(reader, repo, args, ok=(0,)):
    try:
        return reader.run_git(args, cwd=repo, ok_codes=ok)
    except (reader.GitFailure, reader.GitMissing) as exc:
        raise NotChecked("a Git command did not finish: %s" % exc)


def _is_oid(reader, value):
    return isinstance(value, str) and reader.is_oid(value)


def _held(reader, repo, oid, commit=True):
    """Whether the clone holds the object; for a range it must be a commit, for a deletion any object."""
    done = _git(reader, repo, ["cat-file", "-e", oid + ("^{commit}" if commit else "")], ok=(0, 1, 128))
    return done.returncode == 0


def _rev_list(reader, repo, include, exclude):
    args = ["rev-list", include] + ["^" + oid for oid in exclude]
    done = _git(reader, repo, args)
    return [line for line in done.stdout.decode("ascii", "replace").split() if line]


def _shallow(reader, repo):
    done = _git(reader, repo, ["rev-parse", "--is-shallow-repository"])
    return done.stdout.strip() != b"false"


def select_commits(reader, repo, request):
    """The commits to check, in a stable order. Raises NotChecked when the list is not complete."""
    environment = request.get("environment", "mac")
    if request.get("kind") == "pr":
        base, head = request.get("base"), request.get("head")
        for name, oid in (("base", base), ("head", head)):
            if not _is_oid(reader, oid):
                raise NotChecked("the pull request %s commit is not a valid object name" % name)
        for name, oid in (("base", base), ("head", head)):
            if not _held(reader, repo, oid):
                raise NotChecked("the checkout does not hold the pull request %s commit %s" % (name, oid))
        if _shallow(reader, repo):
            raise NotChecked("the checkout is shallow, so the commit range is not complete")
        return _rev_list(reader, repo, head, [base])
    chosen, seen = [], set()
    shallow = None
    for entry in request.get("refs", []):
        ref, before, after = entry.get("ref"), entry.get("before"), entry.get("after")
        if not _is_oid(reader, before) or not _is_oid(reader, after):
            raise NotChecked("push line of %s has an invalid object name" % ref)
        exclude = []
        # One rule for every ref, a deleted one included: a previous head that the clone lacks is NOT CHECKED
        # (SPEC "Selection"). A deletion whose previous head the clone holds adds no commit and passes (R-07).
        if before not in ZERO_OID:
            if not _held(reader, repo, before, commit=after not in ZERO_OID):
                if environment == "github":
                    raise NotChecked("the checkout does not hold the previous head %s of %s" % (before, ref))
                raise NotChecked("the clone does not hold the previous head %s of %s; "
                                 "run `git fetch origin %s` and push again"
                                 % (before, ref, shlex.quote(ref)))
            exclude.append(before)
        if after in ZERO_OID:
            continue  # a deleted ref adds no commit
        if entry.get("is_default"):
            if before in ZERO_OID:
                raise NotChecked("%s is new on the default branch, so no previous head limits the range" % ref)
        else:
            default_head = request.get("default_head")
            if default_head:
                if not _is_oid(reader, default_head) or not _held(reader, repo, default_head):
                    raise NotChecked("the default branch head is not held by this clone")
                exclude.append(default_head)
        if shallow is None:
            shallow = _shallow(reader, repo)
        if shallow:
            raise NotChecked("the clone is shallow, so the commit range is not complete")
        listed = _rev_list(reader, repo, after, exclude)
        if listed and not entry.get("is_default") and not request.get("default_head"):
            raise NotChecked("the default branch of this clone is not known; "
                             "run `git remote set-head origin -a` and push again")
        for oid in listed:
            if oid not in seen:
                seen.add(oid)
                chosen.append(oid)
    return chosen


def parse_commit(data):
    """(tree oid, parent oids) of a commit object."""
    tree, parents = None, []
    for line in data.split(b"\n"):
        if not line:
            break
        if line.startswith(b"tree "):
            tree = line[5:].decode("ascii")
        elif line.startswith(b"parent "):
            parents.append(line[7:].decode("ascii"))
    if tree is None:
        raise NotChecked("a commit object has no tree line")
    return tree, parents


def _entries(store, reader, tree_oid):
    kind, data = store.read_object(tree_oid)
    if kind != "tree":
        raise NotChecked("object %s is not a tree" % tree_oid)
    return reader.parse_tree(data, len(tree_oid))


def python_files(store, reader, tree, base_tree, prefix=b""):
    """Python files that `tree` adds or changes against `base_tree` (None means everything).

    A Python file is a regular tree entry (mode 100644 or 100755) whose name ends in `.py` or `.pyi`.
    Symbolic links, submodules and notebooks are not Python files.
    """
    now = _entries(store, reader, tree)
    before = _entries(store, reader, base_tree) if base_tree else {}
    found = []
    for name in sorted(now):
        entry = now[name]
        old = before.get(name)
        if entry.mode == MODE_TREE:
            old_tree = old.oid if (old is not None and old.mode == MODE_TREE) else None
            if old_tree == entry.oid:
                continue
            found += python_files(store, reader, entry.oid, old_tree, prefix + name + b"/")
        elif entry.mode in MODE_FILES and (name.endswith(b".py") or name.endswith(b".pyi")):
            if old is not None and old.mode == entry.mode and old.oid == entry.oid:
                continue
            found.append((prefix + name, entry.oid))
    return found


def files_of_commit(store, reader, commit):
    kind, data = store.read_object(commit)
    if kind != "commit":
        raise NotChecked("object %s is not a commit" % commit)
    tree, parents = parse_commit(data)
    base_tree = None
    if parents:
        pkind, pdata = store.read_object(parents[0])
        if pkind != "commit":
            raise NotChecked("parent %s of %s is not a commit" % (parents[0], commit))
        base_tree = parse_commit(pdata)[0]
    return python_files(store, reader, tree, base_tree)


# --- Check ------------------------------------------------------------------------------------------

def _decode_path(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise NotChecked("a file path is not valid UTF-8: %r" % raw)


def check_commits(store, reader, commits, ruff_finder, out, run_id=""):
    """Run Ruff on the files of `commits`. Returns (verdict, number of files, findings)."""
    plan = []
    for commit in commits:
        for raw_path, blob in files_of_commit(store, reader, commit):
            plan.append((commit, _decode_path(raw_path), blob))
    if not plan:
        return PASS, 0, []
    ruff = ruff_finder()
    out.write("CODE CHECK rules (ruff %s): %s\n" % (RUFF_VERSION, " ".join(BLOCKING_RULES)))
    findings, cache, looked = [], {}, 0
    with tempfile.TemporaryDirectory(prefix="codecheck-") as cwd:
        for commit, path, blob in plan:
            key = (path, blob)
            if key not in cache:
                cache[key] = run_ruff(ruff, store.read_blob(blob), path, cwd)
            looked += 1
            for line, code, message in cache[key]:
                findings.append((commit, path, line, code, message))
    if looked != len(plan):
        raise NotChecked("Ruff results cover %d of %d selected files" % (looked, len(plan)))
    for commit, path, line, code, message in findings:
        out.write("BLOCKED %s commit %s %s:%d %s %s (%s)\n"
                  % (run_id or "-", commit[:12], path, line, code, message, RULE_REASON.get(code, "?")))
    return (BLOCKED if findings else PASS), len(plan), findings


def check_installed(store, reader, commit, installed):
    """The installed launcher and reader must equal the blobs at the commit C."""
    for label, path in (("launcher", LAUNCHER_PATH), ("reader", READER_PATH)):
        entry = store.resolve(commit, path)
        if entry is None or entry.mode not in MODE_FILES:
            raise NotChecked("commit %s holds no %s; %s" % (commit, path, INSTALL_HINT))
        want = sha256(store.read_blob(entry.oid))
        if installed.get(label) != want:
            raise NotChecked("the installed %s differs from %s at %s; %s"
                             % (label, path, commit[:12], INSTALL_HINT))


def run(reader, request, out):
    """Entry point for the launcher. Returns {"verdict", "files", "findings", "reason"}; never raises."""
    started = time.monotonic()
    result = {"verdict": NOT_CHECKED, "files": 0, "findings": 0, "reason": "", "seconds": 0.0}
    store = None
    try:
        repo = request["repo"]
        store = reader.ObjectStore(repo)
        if request.get("installed") is not None:
            source = reader.ObjectStore(request["source"]) if request.get("source") else store
            try:
                check_installed(source, reader, request["commit"], request["installed"])
            finally:
                if source is not store:
                    source.close()
        if request.get("kind") == "changed":
            code, files, count = changed_check(store, reader, request, out)
            result.update(verdict={0: PASS, 1: BLOCKED, 3: BLOCKED}.get(code, NOT_CHECKED), files=files,
                          findings=count, exit=code)
            result["seconds"] = round(time.monotonic() - started, 2)
            return result
        commits = select_commits(reader, repo, request)
        envs = request.get("ruff_envs")
        verdict, files, findings = check_commits(store, reader, commits, lambda: locate_ruff(envs), out,
                                                 request.get("run_id", ""))
        result.update(verdict=verdict, files=files, findings=len(findings))
    except NotChecked as exc:
        result["reason"] = str(exc)
    except Exception as exc:  # any failure to run the check is NOT CHECKED, never PASS
        result["reason"] = "the check failed to run: %s: %s" % (type(exc).__name__, exc)
    finally:
        if store is not None:
            try:
                store.close()
            except Exception:
                pass
    result["seconds"] = round(time.monotonic() - started, 2)
    return result


# --- changed: the work of the current task (R-09) ---------------------------------------------------

ATTEMPTS_LIMIT = 4   # the fourth counted run with breakage asks the Owner


def _is_python_name(name):
    return name.endswith(".py") or name.endswith(".pyi")


def _task_files(reader, worktree, base):
    """(path, base path or None) of the Python files that differ from `base`, untracked files included."""
    found = {}
    done = _git(reader, worktree, ["diff", "--name-status", "-z", "-M", base, "--"])
    parts = done.stdout.split(b"\0")
    i = 0
    while i < len(parts) and parts[i]:
        status = parts[i].decode("ascii", "replace")
        if status[0] in "RC":
            old, new = _decode_path(parts[i + 1]), _decode_path(parts[i + 2])
            i += 3
            found[new] = old
        else:
            path = _decode_path(parts[i + 1])
            i += 2
            if status[0] != "D":
                found[path] = path if status[0] != "A" else None
    done = _git(reader, worktree, ["ls-files", "-z", "--others", "--exclude-standard"])
    for raw in done.stdout.split(b"\0"):
        if raw:
            found.setdefault(_decode_path(raw), None)
    return sorted((p, b) for p, b in found.items() if _is_python_name(p))


def _map_lines(base_text, work_text):
    """{work line: base line} for the lines that the two texts hold unchanged.

    Lines are cut as Ruff counts them: at CR, LF and CR LF.
    """
    import difflib
    a, b = re.split("\r\n?|\n", base_text), re.split("\r\n?|\n", work_text)
    mapped = {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                mapped[j1 + k + 1] = i1 + k + 1
    return mapped


def _identity(code, message):
    """What makes two findings the same one apart from their place: the rule and the message.

    A message may name a line (PLE0118 does), so the line number is left out of it.
    """
    return code, re.sub(r" on line \d+$", "", message)


def _lines_between(one, other):
    """{line of `other`: line of `one`} for the unchanged lines of two file contents, empty if not text."""
    try:
        return _map_lines(one.decode("utf-8"), other.decode("utf-8"))
    except UnicodeDecodeError:
        return {}


def _work_content(worktree, path):
    """The bytes of a work-tree file, or None when there is no regular file (a symlink is none)."""
    full = os.path.join(worktree, path)
    if os.path.islink(full) or not os.path.isfile(full):
        return None
    with open(full, "rb") as handle:
        return handle.read()


def _commit_findings(store, reader, worktree, ruff, cwd, committed, scanned):
    """What the task commits hold and the work-tree check did not report: [(path, code, message, still)].

    A finding of a commit is still in the work tree only when the same rule and message sit on the line that
    the diff from that commit maps to its line. A file that is gone from the work tree is followed to the name
    that Git's rename detection gives it against that commit. `still` tells that the work tree holds it, in a
    file that does not differ from the task base, so the work-tree check did not look at it.
    """
    found, seen, blobs, maps, renames = [], set(), {}, {}, {}
    for commit, path, line, code, message in committed:
        now = path
        if _work_content(worktree, path) is None:
            if commit not in renames:
                renames[commit] = {old: new for new, old in _task_files(reader, worktree, commit)
                                   if old and old != new}
            now = renames[commit].get(path, path)
        if now not in blobs:
            data = _work_content(worktree, now)
            blobs[now] = (data, [] if data is None else run_ruff(ruff, data, now, cwd))
        data, here = blobs[now]
        still = False
        if data is not None:
            oid = store.resolve(commit, path).oid
            if (now, oid) not in maps:
                maps[now, oid] = _lines_between(data, store.read_blob(oid))   # {commit line: work line}
            there = maps[now, oid].get(line)
            still = any(at == there and _identity(c, m) == _identity(code, message) for at, c, m in here)
        if still and now in scanned:
            continue  # reported by the work-tree check as new or old
        key = (path, _identity(code, message), still)
        if key not in seen:
            seen.add(key)
            found.append((path, code, message, still))
    return sorted(found)


def _attempt_path(directory, key):
    return os.path.join(directory, hashlib.sha256(key.encode("utf-8")).hexdigest()[:32] + ".json")


def _is_attempt_record(stored):
    """A record as `_count_attempt` writes it: a SHA-256 hex hash and a count of at least 1."""
    if not isinstance(stored, dict):
        return False
    digest, count = stored.get("hash"), stored.get("count")
    return (isinstance(digest, str) and len(digest) == 64 and set(digest) <= set("0123456789abcdef")
            and type(count) is int and count >= 1)


def _count_attempt(directory, key, digest):
    """Store the attempt of this key. A run with the stored hash adds nothing.

    Returns (count, None), or (count or None, the error) when the count cannot be kept: the stored count
    cannot be read, is damaged, or the new count cannot be stored.
    """
    path = _attempt_path(directory, key)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            stored = json.load(handle)
    except FileNotFoundError:
        stored = {"hash": None, "count": 0}
    except (OSError, ValueError) as exc:
        return None, exc
    else:
        if not _is_attempt_record(stored):
            return None, "the stored count is damaged: %s" % path
    count = stored["count"]
    if stored["hash"] != digest:
        count += 1
        try:
            os.makedirs(directory, exist_ok=True)
            tmp = path + ".tmp-%d" % os.getpid()
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump({"hash": digest, "count": count}, handle)
            os.replace(tmp, path)
        except OSError as exc:
            return count, exc
    return count, None


def _reset_attempt(directory, key):
    try:
        os.remove(_attempt_path(directory, key))
    except OSError:
        pass


def changed_check(store, reader, request, out):
    """Check the work of the task: the work tree against the merge base, and the task commits.

    Exit codes: 0 nothing to report, 1 new breakage, 2 not checked (raised as NotChecked), 3 ask the
    Owner. Exit 4 (a hint or a due proposal) belongs to the experiment E-01 to E-04 and is not produced.
    """
    repo, worktree, default_head = request["repo"], request["worktree"], request["default_head"]
    done = _git(reader, worktree, ["merge-base", "HEAD", default_head], ok=(0, 1))
    if done.returncode != 0:
        raise NotChecked("HEAD and the default branch share no merge base")
    base = done.stdout.decode("ascii").strip()
    ruff = locate_ruff(request.get("ruff_envs"))
    work = _task_files(reader, worktree, base)
    new, old, digest = [], [], hashlib.sha256()
    scanned = set()
    with tempfile.TemporaryDirectory(prefix="codecheck-") as cwd:
        for path, base_path in work:
            data = _work_content(worktree, path)
            if data is None:
                continue
            digest.update(path.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())
            scanned.add(path)
            found = run_ruff(ruff, data, path, cwd)
            if not found:
                continue
            held = {}
            mapped = {}
            if base_path is not None:
                entry = store.resolve(base, base_path)
                if entry is not None and entry.mode in MODE_FILES:
                    old_data = store.read_blob(entry.oid)
                    held = {(line, _identity(code, m)) for line, code, m in run_ruff(ruff, old_data, base_path, cwd)}
                    mapped = _lines_between(old_data, data)
            for line, code, message in found:
                known = (mapped.get(line), _identity(code, message)) in held
                (old if known else new).append((path, line, code, message))
        # task commits: the commits of HEAD that the remote default branch does not hold
        head = _git_head(reader, worktree)
        entry = {"ref": "HEAD", "before": "0" * 40, "after": head, "is_default": False}
        commits = select_commits(reader, repo, {"refs": [entry], "default_head": default_head,
                                                "environment": "mac"})
        _verdict, _n, committed = check_commits(store, reader, commits, lambda: ruff, _Quiet(), "")
        ask = _commit_findings(store, reader, worktree, ruff, cwd, committed, scanned)
    for path, line, code, message in new:
        out.write("BLOCKED work-tree %s:%d %s %s (%s)\n" % (path, line, code, message, RULE_REASON.get(code, "?")))
    for path, line, code, message in old:
        out.write("ASK THE OWNER %s:%d %s %s: the base version of this file holds the same finding; "
                  "do not fix it\n" % (path, line, code, message))
    for path, code, message, still in ask:
        out.write("ASK THE OWNER %s %s %s: a task commit holds this finding and the work tree %s; "
                  "do not rewrite commits without the Owner's yes\n"
                  % (path, code, message,
                     "holds it too, in a file that does not differ from the task base" if still else "does not"))
    count = len(new) + len(old) + len(ask)
    key, directory = request.get("session"), request.get("attempts_dir")
    if new:
        code = 1
        if key and directory:
            attempts, error = _count_attempt(directory, key, digest.hexdigest())
            if error:
                out.write("ASK THE OWNER: the attempt count cannot be kept (%s); stop the automatic fixing "
                          "and ask\n" % error)
                code = 3
            else:
                out.write("CODE CHECK attempt %d of %d\n" % (attempts, ATTEMPTS_LIMIT))
                if attempts >= ATTEMPTS_LIMIT:
                    out.write("ASK THE OWNER: %d counted runs with breakage; stop and ask\n" % attempts)
                    code = 3
    else:
        code = 3 if (old or ask) else 0
        if key and directory and not count:
            _reset_attempt(directory, key)
    return code, len(work), count


class _Quiet:
    def write(self, _text):
        return 0


# --- Command line -----------------------------------------------------------------------------------

def load_reader():
    """The reader that sits next to this file (the work-tree copy). Used by the command line and tests."""
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "tooling_core", "objects.py")
    spec = importlib.util.spec_from_file_location("codecheck_reader", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["codecheck_reader"] = module
    spec.loader.exec_module(module)
    return module


def common_ruff_envs(repo):
    """Directory of Ruff environments for a direct run: the variable, then the Git common directory."""
    named = os.environ.get("CODECHECK_RUFF_ENVS")
    if named:
        return named
    try:
        done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=repo,
                              capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return os.path.join(done.stdout.decode("utf-8", "replace").strip(), "codecheck", "ruff")


def selftest(ruff, out):
    """Each blocking rule blocks its planted example; working code passes. Returns a list of failures."""
    failures = []
    with tempfile.TemporaryDirectory(prefix="codecheck-self-") as cwd:
        def codes(content, name="case.py", where=cwd):
            return {code for _line, code, _msg in run_ruff(ruff, content.encode("utf-8"), name, where)}

        if set(PLANTED) != set(BLOCKING_RULES):
            failures.append("planted examples cover %s, rules are %s"
                            % (sorted(PLANTED), list(BLOCKING_RULES)))
        for code, source in PLANTED.items():
            if code not in codes(source):
                failures.append("rule %s did not block its planted example" % code)
        if SYNTAX_ERROR not in codes("def f(:\n"):
            failures.append("a syntax error did not block")
        if "F821" not in codes("print(nope)  # noqa\n"):
            failures.append("a `# noqa` comment suppressed a finding")
        if "F821" not in codes("# ruff: noqa\nprint(nope)\n"):
            failures.append("a `# ruff: noqa` file comment suppressed a finding")
        with tempfile.TemporaryDirectory(prefix="codecheck-self-cfg-") as cfg:
            with open(os.path.join(cfg, "ruff.toml"), "w") as handle:
                handle.write("[lint]\nselect = []\nignore = [\"F821\"]\n")
            with open(os.path.join(cfg, "pyproject.toml"), "w") as handle:
                handle.write("[tool.ruff.lint]\nselect = []\nignore = [\"F821\"]\n")
            if "F821" not in codes("print(nope)\n", where=cfg):
                failures.append("a local Ruff config file changed the result")
        for label, source in (("clean", CLEAN), ("style-only", STYLE_ONLY)):
            if codes(source):
                failures.append("%s code was blocked" % label)
        for code, source in WORKING_EXAMPLES.items():
            if codes(source):
                failures.append("working example of %s was blocked" % code)
    for line in failures:
        out.write("SELFTEST FAILED: %s\n" % line)
    return failures


def _git_head(reader, repo):
    done = _git(reader, repo, ["rev-parse", "--verify", "HEAD^{commit}"])
    return done.stdout.decode("ascii").strip()


def main(argv=None, out=None):
    out = out or sys.stdout
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("tree", "selftest") or len(argv) > 1:
        out.write("usage: codecheck.py tree | selftest\n")
        return 64
    repo = os.getcwd()
    try:
        reader = load_reader()
        envs = common_ruff_envs(repo)
        if argv[0] == "selftest":
            failures = selftest(locate_ruff(envs), out)
            out.write("SELFTEST %s\n" % ("PASS" if not failures else "FAILED"))
            return 0 if not failures else 1
        store = reader.ObjectStore(repo)
        try:
            head = _git_head(reader, repo)
            verdict, files, findings = check_commits_tree(store, reader, head, envs, out)
        finally:
            store.close()
    except NotChecked as exc:
        out.write("NOT CHECKED: %s\n" % exc)
        return EXIT[NOT_CHECKED]
    except Exception as exc:
        out.write("NOT CHECKED: the check failed to run: %s: %s\n" % (type(exc).__name__, exc))
        return EXIT[NOT_CHECKED]
    out.write("%s: %d file(s) of HEAD checked, %d finding(s)\n" % (verdict, files, len(findings)))
    return EXIT[verdict]


def check_commits_tree(store, reader, head, envs, out):
    """Every tracked Python file of `head` (the tree command)."""
    kind, data = store.read_object(head)
    tree = parse_commit(data)[0]
    plan = [(_decode_path(path), blob) for path, blob in python_files(store, reader, tree, None)]
    if not plan:
        return PASS, 0, []
    ruff = locate_ruff(envs)
    findings = []
    with tempfile.TemporaryDirectory(prefix="codecheck-") as cwd:
        for path, blob in plan:
            for line, code, message in run_ruff(ruff, store.read_blob(blob), path, cwd):
                findings.append((head, path, line, code, message))
    for commit, path, line, code, message in findings:
        out.write("BLOCKED - commit %s %s:%d %s %s\n" % (commit[:12], path, line, code, message))
    return (BLOCKED if findings else PASS), len(plan), findings


if __name__ == "__main__":
    sys.exit(main())
