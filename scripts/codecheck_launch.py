#!/usr/bin/env python3
"""ToolTempest code check: the launcher (standard library only).

The launcher never judges code. It finds the commit C of the local copy of the remote default branch,
reads the checker (`scripts/codecheck.py`)
from C through the verified Git object reader, and runs it. A checker that a
pushed commit could change would let that commit weaken its own check, so the checker always comes from C.

The reader (`scripts/tooling_core/objects.py`) is the one file the launcher must trust before it can read
anything from Git. The launcher holds its sha256 as a constant and refuses to start on a copy that differs.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import secrets
import shlex
import subprocess
import sys
import tempfile
import time

# sha256 of scripts/tooling_core/objects.py. A test fails when the file and this constant differ.
READER_SHA256 = "a71737d6470c6efb9efab091fc28623f21567671e41b3dc88c430b2da292b1b5"

CHECKER_PATH = "scripts/codecheck.py"
ZERO_OID = {"0" * 40, "0" * 64}
EXIT = {"PASS": 0, "BLOCKED": 1, "NOT CHECKED": 2}


class Unavailable(Exception):
    """The check cannot start. The message says why; the verdict is NOT CHECKED."""


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def here():
    return os.path.dirname(os.path.abspath(__file__))


def load_reader(directory=None, expected=None):
    """Load the reader next to the launcher: `objects.py` (installed copy) or `tooling_core/objects.py`.

    The bytes are read once, compared with the constant, and compiled from those same bytes, so the file
    cannot change between the comparison and the use. Returns (module, sha256 of the bytes).
    """
    base = directory or here()
    for candidate in (os.path.join(base, "objects.py"), os.path.join(base, "tooling_core", "objects.py")):
        if os.path.isfile(candidate):
            break
    else:
        raise Unavailable("no reader copy (objects.py) next to the launcher")
    with open(candidate, "rb") as handle:
        data = handle.read()
    digest = _sha256(data)
    want = expected if expected is not None else READER_SHA256
    if digest != want:
        raise Unavailable("the reader copy %s has sha256 %s, the launcher expects %s"
                          % (candidate, digest, want))
    module = type(sys)("codecheck_reader")
    module.__file__ = candidate
    sys.modules["codecheck_reader"] = module
    try:
        exec(compile(data, candidate, "exec"), module.__dict__)
    except Exception:
        sys.modules.pop("codecheck_reader", None)
        raise
    return module, digest


def load_checker(reader, store, commit):
    """Read scripts/codecheck.py from the commit and execute it as a module. Returns the module."""
    entry = store.resolve(commit, CHECKER_PATH)
    if entry is None or entry.mode not in ("100644", "100755"):
        raise Unavailable("commit %s holds no %s" % (commit, CHECKER_PATH))
    source = store.read_blob(entry.oid)
    module = type(sys)("codecheck_checker")
    module.__file__ = "git:%s:%s" % (commit, CHECKER_PATH)
    sys.modules["codecheck_checker"] = module  # registered before it runs, as dataclasses need it
    try:
        exec(compile(source, module.__file__, "exec"), module.__dict__)
    except Exception:
        sys.modules.pop("codecheck_checker", None)
        raise
    return module


def run_checker(repo, commit, request, out, reader_dir=None, source=None):
    """Run the checker of `commit` on `request`. Returns the checker's result dict; never raises."""
    try:
        reader, reader_hash = load_reader(reader_dir)
        with open(os.path.abspath(__file__), "rb") as handle:
            launcher_hash = _sha256(handle.read())
        store = reader.ObjectStore(source or repo)
        try:
            checker = load_checker(reader, store, commit)
        finally:
            store.close()
        out.write("CODE CHECK checker commit %s\n" % commit)
        request = dict(request, repo=repo, commit=commit, source=source,
                       installed={"launcher": launcher_hash, "reader": reader_hash})
        result = checker.run(reader, request, out)
        if (not isinstance(result, dict) or result.get("verdict") not in EXIT
                or not isinstance(result.get("files"), int) or not isinstance(result.get("findings"), int)):
            raise Unavailable("the checker at %s gave an answer that is not a known verdict" % commit)
        return result
    except Unavailable as exc:
        return {"verdict": "NOT CHECKED", "files": 0, "findings": 0, "seconds": 0.0, "reason": str(exc)}
    except Exception as exc:
        return {"verdict": "NOT CHECKED", "files": 0, "findings": 0, "seconds": 0.0,
                "reason": "the checker could not be loaded: %s: %s" % (type(exc).__name__, exc)}


def report(result, out):
    out.write("CODE CHECK %s: %d file(s), %d finding(s)%s\n"
              % (result["verdict"], result["files"], result["findings"],
                 "; " + result["reason"] if result.get("reason") else ""))
    return EXIT[result["verdict"]]


def cmd_ci(args, out):
    """The check on GitHub: C comes from the command line and the launcher asks no remote."""
    request = {"environment": "github", "run_id": args.run_id or "ci"}
    if args.ruff_envs:
        request["ruff_envs"] = args.ruff_envs
    if args.base or args.head:
        if not (args.base and args.head) or args.ref or args.before or args.after:
            return _usage(out, "ci takes either --base and --head, or --ref, --before, --after")
        request.update(kind="pr", base=args.base, head=args.head)
    else:
        if not (args.ref and args.before and args.after and args.default_branch):
            return _usage(out, "ci needs --ref, --before, --after and --default-branch for a push")
        request.update(kind="push", default_head=args.checker,
                       refs=[{"ref": args.ref, "before": args.before, "after": args.after,
                              "is_default": args.ref == "refs/heads/" + args.default_branch}])
    out.write("CODE CHECK checked %s\n" % (args.head or args.after))
    if args.base:
        out.write("CODE CHECK base %s\n" % args.base)
    return report(run_checker(args.repo, args.checker, request, out), out)


# --- The Mac: switch, install, hook, trial ------------------------------------------------

HOOK_MARKER = "# codecheck: managed pre-push hook"
HOOK_TEXT = (
    "#!/bin/sh\n" + HOOK_MARKER + "\n"
    'd="$(dirname "$0")/.."\n'
    'if [ "$(git config --file "$d/config" --null --get codecheck.enabled 2>/dev/null | tr \'\\0\' @)" = "false@" ]; then\n'
    '  echo "CODE CHECK IS OFF"\n'
    "  exit 0\n"
    "fi\n"
    'exec python3 "$d/codecheck/run" pre-push "$@"\n'
)
RUNS_FILE = "runs.jsonl"
CASES_FILE = os.path.join("docs", "code-check-cases.md")
SCRIPT_PATHS = {"launcher": "scripts/codecheck_launch.py", "reader": "scripts/tooling_core/objects.py"}


def _plain_env():
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def common_dir(cwd=None):
    done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                          cwd=cwd or os.getcwd(), capture_output=True, env=_plain_env())
    if done.returncode != 0:
        raise Unavailable("this directory is not inside a Git repository")
    return done.stdout.decode("utf-8", "replace").strip()


def check_is_off(common):
    """The switch, read only from the config file of the Git common directory, before any other step."""
    done = subprocess.run(["git", "config", "--file", os.path.join(common, "config"), "--null", "--get",
                           "codecheck.enabled"], capture_output=True, env=_plain_env())
    return done.returncode == 0 and done.stdout == b"false\0"   # the exact value, a newline in it included


def new_run_id():
    return "%s-%s" % (datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
                      secrets.token_hex(3))


def append_run(common, run_id, verdict, files, seconds, out):
    line = json.dumps({"run": run_id, "date": datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="seconds"), "verdict": verdict, "files": files, "seconds": seconds}, sort_keys=True)
    try:
        directory = os.path.join(common, "codecheck")
        os.makedirs(directory, exist_ok=True)
        fd = os.open(os.path.join(directory, RUNS_FILE), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, (line + "\n").encode("utf-8"))
        finally:
            os.close(fd)
    except OSError as exc:
        out.write("warning: the run record was not written: %s\n" % exc)


def local_default(reader, repo):
    """(branch name, commit) of the local refs/remotes/origin/HEAD, or raises Unavailable."""
    try:
        done = reader.run_git(["symbolic-ref", "-q", "refs/remotes/origin/HEAD"], cwd=repo, ok_codes=(0, 1))
        if done.returncode != 0:
            raise Unavailable("the local default branch is not known; run `git remote set-head origin -a`")
        target = done.stdout.decode("utf-8", "replace").strip()
        prefix = "refs/remotes/origin/"
        if not target.startswith(prefix):
            raise Unavailable("refs/remotes/origin/HEAD names %s; run `git remote set-head origin -a`" % target)
        oid = reader.run_git(["rev-parse", "--verify", "-q", target + "^{commit}"], cwd=repo,
                             ok_codes=(0, 1))
        if oid.returncode != 0:
            raise Unavailable("the local %s holds no commit; run `git fetch origin`" % target)
        return target[len(prefix):], oid.stdout.decode("ascii").strip()
    except (reader.GitFailure, reader.GitMissing) as exc:
        raise Unavailable("a Git command did not finish: %s" % exc)


def commit_held(reader, repo, oid):
    done = reader.run_git(["cat-file", "-e", oid + "^{commit}"], cwd=repo, ok_codes=(0, 1, 128))
    return done.returncode == 0


LOCK_PATH = ".tooltempest.lock"
DEFAULT_SOURCE = "~/.cache/tooltempest/repo"


def pinned_checker(reader, common, tip):
    """(commit, source directory) of the checker that the consumer pins, or (None, None) without a pin.

    A consumer does not track the materialized scripts, so the checker cannot come from its own tree. It
    comes from the commit that `.tooltempest.lock` holds at the local default branch, read from the
    ToolTempest clone that `tooling.py` uses (the variable CODECHECK_SOURCE overrides the path).
    ToolTempest itself has no lock and keeps the rule of its own default branch.
    """
    store = reader.ObjectStore(common)
    try:
        entry = store.resolve(tip, LOCK_PATH)
        if entry is None:
            return None, None
        try:
            commit = json.loads(store.read_blob(entry.oid).decode("utf-8")).get("commit")
        except (ValueError, AttributeError):
            raise Unavailable("%s at the default branch is not readable" % LOCK_PATH)
    finally:
        store.close()
    if not (isinstance(commit, str) and reader.is_oid(commit)):
        raise Unavailable("%s holds no full commit id" % LOCK_PATH)
    source = os.path.abspath(os.path.expanduser(os.environ.get("CODECHECK_SOURCE") or DEFAULT_SOURCE))
    return commit, source


def parse_push_lines(text, reader):
    lines = []
    for raw in text.splitlines():
        parts = raw.split()
        if len(parts) != 4 or not (reader.is_oid(parts[1]) and reader.is_oid(parts[3])):
            raise Unavailable("a line of the push standard input is not understood: %r" % raw)
        lines.append({"ref": parts[2], "before": parts[3], "after": parts[1]})
    return lines


def cmd_pre_push(args, out, stdin):
    """The hook entry: exit 0 lets the push go, anything else stops it."""
    try:
        common = common_dir()
    except Unavailable as exc:
        out.write("CODE CHECK NOT CHECKED: %s\n" % exc)
        return 2
    if os.path.realpath(common) != os.path.realpath(os.path.dirname(here())):
        out.write("CODE CHECK NOT CHECKED: the current directory is in another repository than the one that "
                  "installed this hook\n")
        installed = os.path.dirname(here())
        append_run(installed, new_run_id(), "NOT CHECKED", 0, 0.0, out)   # the journal of the installing repository
        return 2
    if check_is_off(common):
        out.write("CODE CHECK IS OFF\n")
        return 0
    started = time.monotonic()
    run_id = new_run_id()
    out.write("CODE CHECK run %s\n" % run_id)
    verdicts, files, reasons = [], 0, []
    try:
        reader, _digest = load_reader()
        pushed = parse_push_lines(stdin.read(), reader)
        for entry in pushed:
            out.write("CODE CHECK checked %s %s\n" % (entry["ref"], entry["after"]))
        if not pushed:
            raise Unavailable("the hook got no pushed refs, so there is nothing that a verdict could cover")
        default_name, tip = local_default(reader, common)   # the local copy; no network call, no address read
        pin, source = pinned_checker(reader, common, tip)
        groups = {}
        for entry in pushed:
            is_default = entry["ref"] == "refs/heads/" + default_name
            entry = dict(entry, is_default=is_default)
            if pin:
                chosen = pin
            elif is_default and entry["after"] not in ZERO_OID:
                if entry["before"] in ZERO_OID:
                    raise Unavailable("%s is new on the default branch, so no previous head gives a checker"
                                      % entry["ref"])
                chosen = entry["before"]
            else:
                chosen = tip
            groups.setdefault(chosen, []).append(entry)
        for chosen, entries in groups.items():
            if not commit_held(reader, source or common, chosen):
                if pin:
                    raise Unavailable("the ToolTempest clone %s does not hold the pinned commit %s; update that "
                                      "clone (`git -C %s fetch origin`) and push again"
                                      % (source, chosen, shlex.quote(source)))
                raise Unavailable("the clone does not hold commit %s that holds the checker; "
                                  "run `git fetch origin %s` and push again"
                                  % (chosen, shlex.quote("refs/heads/" + default_name)))
            request = {"kind": "push", "refs": entries, "default_head": tip, "environment": "mac",
                       "run_id": run_id, "ruff_envs": os.path.join(common, "codecheck", "ruff")}
            result = run_checker(common, chosen, request, out, source=source)
            verdicts.append(result["verdict"])
            files += result["files"]
            if result.get("reason"):
                reasons.append(result["reason"])
    except Unavailable as exc:
        verdicts.append("NOT CHECKED")
        reasons.append(str(exc))
    except Exception as exc:
        verdicts.append("NOT CHECKED")
        reasons.append("the launcher failed: %s: %s" % (type(exc).__name__, str(exc)))
    verdict = ("BLOCKED" if "BLOCKED" in verdicts else
               "PASS" if verdicts and all(v == "PASS" for v in verdicts) else "NOT CHECKED")
    seconds = round(time.monotonic() - started, 2)
    append_run(common, run_id, verdict, files, seconds, out)
    out.write("CODE CHECK %s: run %s, %d file(s), %.2f s%s\n"
              % (verdict, run_id, files, seconds, "; " + "; ".join(reasons) if reasons else ""))
    return EXIT[verdict]


def _atomic_write(path, data, mode):
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _hooks_path_set(cwd):
    done = subprocess.run(["git", "config", "--get", "core.hooksPath"], cwd=cwd, capture_output=True,
                          env=_plain_env())
    return done.returncode == 0


def _build_ruff(version, target, out):
    """A virtual environment with Ruff of `version` at `target`. pip reads its own PIP_* settings."""
    subprocess.run([sys.executable, "-m", "venv", target], check=True, capture_output=True)
    done = subprocess.run([os.path.join(target, "bin", "python"), "-m", "pip", "install",
                           "--disable-pip-version-check", "--quiet", "ruff==" + version],
                          capture_output=True)
    if done.returncode != 0:
        detail = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Unavailable("pip could not install ruff==%s: %s" % (version, detail[-1] if detail else "no output"))


def _ruff_prints(path, version):
    done = subprocess.run([path, "--version"], capture_output=True, cwd=tempfile.gettempdir())
    return done.returncode == 0 and done.stdout.decode("utf-8", "replace").strip() == "ruff " + version


def cmd_install(args, out):
    """The install step of the Owner on the Mac, run from the main checkout."""
    try:
        common = common_dir()
        reader, _digest = load_reader()
        if _hooks_path_set(os.getcwd()):
            out.write("install stopped: core.hooksPath is set, so Git would not run %s/hooks/pre-push. Add "
                      "this line to the hook that core.hooksPath names:\n  python3 %s pre-push \"$@\"\n"
                      % (common, shlex.quote(os.path.join(common, "codecheck", "run"))))
            return 1
        hook = os.path.join(common, "hooks", "pre-push")
        if os.path.exists(hook):
            with open(hook, "rb") as handle:
                lines = handle.read().decode("utf-8", "replace").split("\n")
            if len(lines) < 2 or lines[1] != HOOK_MARKER:
                out.write("install stopped: %s is not a managed hook and nothing was written. Add this line "
                          "to it:\n  python3 %s pre-push \"$@\"\n"
                          % (hook, shlex.quote(os.path.join(common, "codecheck", "run"))))
                return 1
        name, head = local_default(reader, common)
        pin, source = pinned_checker(reader, common, head)
        origin = "the head of the default branch as last fetched"
        if pin:
            head, origin = pin, "the commit that %s names" % LOCK_PATH
        store = reader.ObjectStore(source if pin else common)
        try:
            blobs = {}
            for label, path in SCRIPT_PATHS.items():
                entry = store.resolve(head, path)
                if entry is None:
                    raise Unavailable("commit %s, %s, holds no %s" % (head[:12], origin, path))
                blobs[label] = store.read_blob(entry.oid)
            with open(os.path.abspath(__file__), "rb") as handle:
                running = handle.read()
            module_reader = sys.modules["codecheck_reader"].__file__
            with open(module_reader, "rb") as handle:
                work_reader = handle.read()
            bad = [path for label, path, data in (("launcher", SCRIPT_PATHS["launcher"], running),
                                                  ("reader", SCRIPT_PATHS["reader"], work_reader))
                   if blobs[label] != data]
            if bad:
                out.write("install stopped: these files differ from %s (%s): %s. Update the checkout and "
                          "run install again.\n" % (origin, head[:12], ", ".join(bad)))
                return 1
            checker = load_checker(reader, store, head)
        finally:
            store.close()
        version = checker.RUFF_VERSION
        envs = os.path.join(common, "codecheck", "ruff")
        final = os.path.join(envs, version)
        os.makedirs(envs, exist_ok=True)
        if os.path.exists(final):
            ruff = os.path.join(final, "bin", "ruff")
            if not _ruff_prints(ruff, version):
                out.write("install stopped: %s exists and does not print ruff %s; remove it and run install "
                          "again\n" % (final, version))
                return 1
            failures = checker.selftest(ruff, out)
            if failures:
                out.write("install stopped: the self-test failed on %s; nothing was changed\n" % final)
                return 1
        else:
            tmp = os.path.join(envs, ".tmp-" + secrets.token_hex(4))
            _build_ruff(version, tmp, out)
            ruff = os.path.join(tmp, "bin", "ruff")
            if not _ruff_prints(ruff, version):
                out.write("install stopped: the new environment does not print ruff %s (kept at %s)\n"
                          % (version, tmp))
                return 1
            failures = checker.selftest(ruff, out)
            if failures:
                out.write("install stopped: the self-test failed (%d failure(s)); the environment stays at %s "
                          "and nothing is installed\n" % (len(failures), tmp))
                return 1
            os.rename(tmp, final)
        for path, data, mode in ((os.path.join(common, "codecheck", "run"), blobs["launcher"], 0o755),
                                 (os.path.join(common, "codecheck", "objects.py"), blobs["reader"], 0o644),
                                 (hook, HOOK_TEXT.encode("utf-8"), 0o755)):
            if os.path.isfile(path) and open(path, "rb").read() == data and (os.stat(path).st_mode & 0o777) == mode:
                continue
            _atomic_write(path, data, mode)
        out.write("install done: hook %s, Ruff %s, checker of %s\n" % (hook, version, head[:12]))
        return 0
    except Unavailable as exc:
        out.write("install stopped: %s\n" % exc)
        return 1
    except Exception as exc:
        out.write("install failed: %s: %s\n" % (type(exc).__name__, exc))
        return 1


def cmd_trial(args, out):
    """Counts of confirmed findings, false blocks and NOT CHECKED runs, from the run log and the case file."""
    try:
        common = common_dir()
    except Unavailable as exc:
        out.write("trial: %s\n" % exc)
        return 1
    runs = []
    path = os.path.join(common, "codecheck", RUNS_FILE)
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    runs.append(row)
    blocked = {r.get("run") for r in runs if r.get("verdict") == "BLOCKED"}
    cases = args.cases
    if cases is None:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, env=_plain_env())
        cases = os.path.join(top.stdout.decode("utf-8", "replace").strip(), CASES_FILE) if top.returncode == 0 else None
    false_blocks = set()
    if cases and os.path.isfile(cases):
        with open(cases, encoding="utf-8") as handle:
            for line in handle:
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) >= 3 and cells[2].lower() == "false block":
                    for run_id in blocked:
                        if run_id and cells[0].startswith(run_id):
                            false_blocks.add(run_id)
    not_checked = sum(1 for r in runs if r.get("verdict") == "NOT CHECKED")
    out.write("trial: %d run(s); confirmed findings %d; false blocks %d; NOT CHECKED %d\n"
              % (len(runs), len(blocked) - len(false_blocks), len(false_blocks), not_checked))
    return 0


def hook_in_order(common):
    """None when the installed hook is the managed one and Git will run it, else the reason."""
    hook = os.path.join(common, "hooks", "pre-push")
    try:
        with open(hook, "rb") as handle:
            data = handle.read()
    except OSError:
        return "the pre-push hook is missing; run `python3 scripts/codecheck_launch.py install`"
    if data != HOOK_TEXT.encode("utf-8"):
        return "the pre-push hook differs from the managed hook; run the install step again"
    if not os.access(hook, os.X_OK):
        return "the pre-push hook is not executable, so Git ignores it; run the install step again"
    if _hooks_path_set(os.getcwd()):
        return "core.hooksPath is set, so Git does not run the managed hook"
    return None


def cmd_changed(args, out):
    """The work of the current task: exit 0 nothing, 1 new breakage, 2 not checked, 3 ask the Owner."""
    try:
        common = common_dir()
    except Unavailable as exc:
        out.write("CODE CHECK NOT CHECKED: %s\n" % exc)
        return 2
    if check_is_off(common):
        out.write("CODE CHECK IS OFF\n")
        return 0
    try:
        reason = hook_in_order(common)
        if reason:
            raise Unavailable(reason)
        worktree = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                                  env=_plain_env()).stdout.decode("utf-8", "replace").strip()
        reader, _digest = load_reader()
        name, tip = local_default(reader, common)
        pin, source = pinned_checker(reader, common, tip)
        chosen = pin or tip
        if not commit_held(reader, source or common, chosen):
            raise Unavailable("the clone does not hold commit %s that holds the checker" % chosen)
        request = {"kind": "changed", "default_head": tip, "environment": "mac", "worktree": worktree,
                   "ruff_envs": os.path.join(common, "codecheck", "ruff"), "session": args.session,
                   "attempts_dir": os.path.join(common, "codecheck", "attempts")}
        result = run_checker(common, chosen, request, out, source=source)
    except Unavailable as exc:
        out.write("CODE CHECK NOT CHECKED: %s\n" % exc)
        return 2
    except Exception as exc:
        out.write("CODE CHECK NOT CHECKED: %s: %s\n" % (type(exc).__name__, exc))
        return 2
    code = result.get("exit", EXIT[result["verdict"]])
    out.write("CODE CHECK changed: exit %d, %d file(s), %d finding(s)%s\n"
              % (code, result["files"], result["findings"],
                 "; " + result["reason"] if result.get("reason") else ""))
    return code


def _usage(out, text):
    out.write("usage error: %s\n" % text)
    return 64


def build_parser():
    parser = argparse.ArgumentParser(prog="codecheck_launch.py")
    sub = parser.add_subparsers(dest="command")
    ci = sub.add_parser("ci", help="check a pull request or a push on GitHub")
    ci.add_argument("--repo", default=os.getcwd())
    ci.add_argument("--checker", required=True, help="commit C that holds the checker")
    ci.add_argument("--ruff-envs", default=None)
    ci.add_argument("--run-id", default=None)
    ci.add_argument("--base")
    ci.add_argument("--head")
    ci.add_argument("--ref")
    ci.add_argument("--before")
    ci.add_argument("--after")
    ci.add_argument("--default-branch")
    sub.add_parser("install", help="install the hook, the launcher, the reader and the Ruff environment")
    pre = sub.add_parser("pre-push", help="the hook entry (Git passes the remote name and address; the launcher ignores both)")
    pre.add_argument("remote", nargs="*")
    changed = sub.add_parser("changed", help="check the work of the current task")
    changed.add_argument("--session", default=None)
    trial = sub.add_parser("trial", help="count the trial records")
    trial.add_argument("--cases", default=None)
    return parser


def main(argv=None, out=None):
    out = out or sys.stdout
    try:
        args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as exc:
        return 64 if exc.code not in (0, None) else 0
    if args.command == "ci":
        return cmd_ci(args, out)
    if args.command == "install":
        return cmd_install(args, out)
    if args.command == "pre-push":
        return cmd_pre_push(args, sys.stderr if out is sys.stdout else out, sys.stdin)
    if args.command == "trial":
        return cmd_trial(args, out)
    if args.command == "changed":
        return cmd_changed(args, out)
    return _usage(out, "a command is required: ci, install, pre-push, changed or trial")


if __name__ == "__main__":
    sys.exit(main())
