#!/usr/bin/env python3
"""Acceptance test of the shared pre-push checks on an isolated copy of a consumer (goal requirement G-10).

    python3 -B tests/shared_checks/acceptance.py --tt TT_REPO --old REV --new REV --wrong REV --consumer REPO
                                                 [--out DIR] [--keep] [--after-hook FILE]

TT_REPO is a ToolTempest repository that holds the three revisions. OLD is the commit that the consumer pins now,
NEW is the commit it would pin, WRONG is any other commit with a different payload (used by the wrong-pin
scenario). REPO is a clone of the consumer; only its committed HEAD is used. Two modes, chosen from the consumer:

  transition  the consumer's hook does not call scripts/shared_checks.py. The new side gets the hook of
              consumer-after-pre-push.sh (--after-hook replaces it), the ignore line of the new file, and the repin.
  repin       the consumer's hook already calls it. The new side keeps the consumer's own hook and gets the repin
              only (contract evidence for a later repin).

Everything happens under a temporary directory: a throwaway HOME with a cache that is a clone of TT_REPO, local
bare repositories as the "remote", and shims named `bash`, `python3` and `gitleaks` at the front of PATH. A shim
records, in start order, the arguments, the kind of standard input (file or pipe), the SHA-256 of its raw bytes,
the exit status and both output streams of each start of `bash` or `python3` on a path under `scripts/`, and runs
the real program on the same input. A start through an absolute interpreter path is not seen. The `gitleaks` shim is a stub: it stands for the consumer's own check and no
real secret scan runs. The shims exist only in this directory: the working systems get no log. No network is used
and no repository other than the temporary clones is written.

For each scenario the same push is made with the old and with the new side. Each record is checked against the
expected verdict and reason, the expected input bytes and the expected order; then the two records are compared.
Only the differences declared in EXPECTED DIFFERENCES below are accepted. Commit and tree ids of the run and the
side's own pin are replaced by symbols; every other id stays literal, so an unexpected one is a difference.
The rollback of the new side is then performed and the scenarios run again on it.

The code check row (track code-check-consumers) is found from NEW: when it holds scripts/codecheck_push.py, the
new side gets the ignore line of that file and a Ruff environment in its Git directory (a link to
CODECHECK_RUFF_ENVS, which must be set), and two more scenarios run on the new side: a push with a broken
Python file, and a push with the push script cut to nothing.

Limits: an installed file that the hook starts in a way the shims do not see (above); the interleaving of a check's stdout with its stderr is not compared; a set of pushes is not every push.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
AFTER_HOOK = os.path.join(HERE, "consumer-after-pre-push.sh")
SHIM = """#!{py}
import hashlib, json, os, stat, subprocess, sys
REAL = {{"bash": "/bin/bash", "python3": "{py}"}}
name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
def is_script(arg):  # any spelling of a path under scripts/: scripts/x, ./scripts/x, /repo/scripts/x
    path = os.path.normpath(arg)
    return path.startswith("scripts/") or "/scripts/" in path

if name != "gitleaks" and not any(is_script(a) for a in args):
    os.execv(REAL[name], [REAL[name]] + args)

def emit(record):
    with open(os.environ["SHIM_TRACE"], "a") as handle:
        handle.write(json.dumps(record) + "\\n")

mode = os.fstat(0).st_mode
kind = "file" if stat.S_ISREG(mode) else "pipe" if stat.S_ISFIFO(mode) else "other"
data, feed = b"", None
if kind == "file":  # read, then rewind: the check gets the same file, as without the shim
    position = os.lseek(0, 0, os.SEEK_CUR)
    data = sys.stdin.buffer.raw.readall()
    os.lseek(0, position, os.SEEK_SET)
elif kind == "pipe":
    data = feed = sys.stdin.buffer.read()
ident = os.getpid()
emit({{"id": ident, "argv": [name] + args, "stdin_kind": kind, "stdin_sha256": hashlib.sha256(data).hexdigest()}})
if name == "gitleaks":
    code = int(os.environ.get("GITLEAKS_STUB_RC", "0"))
    out, err = ("gitleaks-stub exit %d\\n" % code).encode(), b""
else:
    done = subprocess.run([REAL[name]] + args, input=feed, capture_output=True, check=False)
    code, out, err = done.returncode, done.stdout, done.stderr
sys.stdout.buffer.write(out)
sys.stderr.buffer.write(err)
emit({{"id": ident, "rc": code, "out": out.decode("utf-8", "backslashreplace"),
      "err": err.decode("utf-8", "backslashreplace")}})
sys.exit(code)
"""

SCENARIOS = ["clean", "docops", "adr", "both", "wrong-pin", "empty", "missing", "modified"]  # the eight of the goal
EXTRA = ["own-check-fails", "dirty-copy", "dirty-fix"]  # the last two: the pushed commit and the work tree differ
RUNNER = ["missing-runner", "modified-runner"]
CODE_ONLY = ["code-breakage", "cut-checker"]  # new side only, when NEW adds the code check row
CODE_FILE = "scripts/codecheck_push.py"
CODE_RUN = "[shared-checks] Running Code check (python3 -B scripts/codecheck_push.py pre-push)..."
INTEGRITY = "local integrity      FAILED"
ZERO = "0" * 40

# name: (push allowed, substrings that the output must hold: the reason)
EXPECT = {
    "clean": (True, ["All hard checks passed"]),
    "docops": (False, ["OUT_OF_SCOPE_SPEC"]),
    "adr": (False, ["See ADR-0001."]),
    "both": (False, ["OUT_OF_SCOPE_SPEC", "See ADR-0001."]),
    "wrong-pin": (False, ["[tt-pin] BLOCKED", "pinned commit <WRONG12> has"]),
    "empty": (True, ["N/A -- no ref updates to validate", "All hard checks passed"]),
    "missing": (False, ["[tt-pin] BLOCKED", INTEGRITY]),
    "modified": (False, ["[tt-pin] BLOCKED", INTEGRITY]),
    "own-check-fails": (False, ["gitleaks found a potential secret"]),
    "dirty-copy": (True, ["All hard checks passed"]),
    "dirty-fix": (False, ["See ADR-0001."]),
    "no-gitleaks": (True, ["gitleaks not installed", "All hard checks passed"]),
    "missing-runner": (False, ["[tt-pin] BLOCKED", INTEGRITY]),
    "modified-runner": (False, ["[tt-pin] BLOCKED", INTEGRITY]),
    "code-breakage": (False, ["F821", "Blocked by: DocOps check, Code check."]),
    "cut-checker": (False, ["[tt-pin] BLOCKED", INTEGRITY]),
}
# name: role -> (exit status, what that check itself must print). A role that is not named must exit 0.
REASONS = {
    "docops": {"docops": (1, ["OUT_OF_SCOPE_SPEC"])},
    "adr": {"adr": (1, ["See ADR-0001."])},
    "both": {"adr": (1, ["See ADR-0001."]), "docops": (1, ["OUT_OF_SCOPE_SPEC"])},
    "dirty-fix": {"adr": (1, ["See ADR-0001."])},
    "wrong-pin": {"pin": (1, ["pinned commit <WRONG12> has", "`tooling.py verify` exited 1 (" + INTEGRITY])},
    "missing": {"pin": (1, ["`tooling.py verify` exited 1 (" + INTEGRITY])},
    "modified": {"pin": (1, ["`tooling.py verify` exited 1 (" + INTEGRITY])},
    "missing-runner": {"pin": (1, ["`tooling.py verify` exited 1 (" + INTEGRITY])},
    "modified-runner": {"pin": (1, ["`tooling.py verify` exited 1 (" + INTEGRITY])},
    "own-check-fails": {"own": (1, [])},
    # DocOps blocks it too: a changed code path needs an impact report.
    "code-breakage": {"docops": (1, ["IMPACT_REPORT_REQUIRED"]), "code": (1, ["F821", "CODE CHECK BLOCKED"])},
    "cut-checker": {"pin": (1, ["`tooling.py verify` exited 1 (" + INTEGRITY])},
}
PIN_BLOCKS = {"wrong-pin", "missing", "modified", "missing-runner", "modified-runner", "cut-checker"}

# EXPECTED DIFFERENCES of a transition, and nothing else:
# 1. hook and wrapper lines, as expected_hook_lines() derives them from the old run;
# 2. one invocation of scripts/shared_checks.py after the pin check and the own check;
# 3. the ADR and DocOps checks read their input from a pipe instead of the saved file.
# And of a repin that changes a file the lock declares, in either mode:
# 4. in wrong-pin only, the value of "upstream provenance" in the pin check's refusal (each side declares its own
#    hash, and the wrong commit does not hold both).
# And when NEW adds the code check row, in either mode:
# 5. one start of scripts/codecheck_push.py after the DocOps check, its "Running" line, and its "CODE CHECK" output.
OLD_RUN = "[pre-push] Running DocOps check (scripts/docops.py check --push-stdin)..."
OLD_FAIL = "[pre-push] FAIL: the DocOps checker did not return exit status 0."
OLD_NA = ["[pre-push] ADR citation check: N/A -- no ref updates to validate.",
          "[pre-push] Pin check and DocOps check: N/A -- no ref updates to validate."]
NEW_NA = "[pre-push] Pin check and shared checks: N/A -- no ref updates to validate."
END = ("[pre-push] Push blocked. Fix the FAIL items above and try again.", "[pre-push] All hard checks passed.")


def run(argv, cwd=None, env=None, data=None, check=True):
    done = subprocess.run(argv, cwd=cwd, env=env, input=data, capture_output=True, check=False)
    if check and done.returncode != 0:
        raise SystemExit("FAILED %s\n%s%s" % (argv, done.stdout.decode(errors="replace"), done.stderr.decode(errors="replace")))
    return done


def read(path):
    with open(path) as handle:
        return handle.read()


def role(call):
    text = " ".join(call["argv"])
    for key, needle in (("pin", "scripts/tt_pin_check.py"), ("shared", "scripts/shared_checks.py"),
                        ("adr", "scripts/check-adr-citation.sh"), ("docops", "scripts/docops.py"), ("code", CODE_FILE)):
        if needle in text:
            return key
    return "own" if call["argv"][0] == "gitleaks" else text


class Lab:
    def __init__(self, args):
        self.args = args
        self.dir = tempfile.mkdtemp(prefix="shared-checks-lab-")
        self.home = os.path.join(self.dir, "home")
        os.makedirs(self.home)
        self.shims = {}
        for label, names in (("all", ("bash", "python3", "gitleaks")), ("nogitleaks", ("bash", "python3"))):
            self.shims[label] = os.path.join(self.dir, "shims-" + label)
            os.makedirs(self.shims[label])
            for name in names:
                path = os.path.join(self.shims[label], name)
                with open(path, "w") as handle:
                    handle.write(SHIM.format(py=sys.executable))
                os.chmod(path, 0o755)
        self.env = dict(os.environ, HOME=self.home, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                        GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
        self.env.pop("PYTHONPATH", None)
        self.git = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "user.name=exp", "-c", "user.email=exp@example.invalid"]

    def sh(self, argv, cwd=None, check=True, data=None):
        return run(argv, cwd=cwd, env=self.env, check=check, data=data)

    def out(self, argv, cwd):
        return self.sh(argv, cwd=cwd).stdout.decode().strip()

    def blob_sha256(self, rev, path):
        return hashlib.sha256(self.sh(["git", "cat-file", "blob", "%s:%s" % (rev, path)], cwd=self.src["old"]).stdout).hexdigest()

    def prepare(self):
        tt = os.path.abspath(self.args.tt)
        cache = os.path.join(self.home, ".cache", "tooltempest", "repo")
        os.makedirs(os.path.dirname(cache))
        self.sh(["git", "clone", "-q", "--no-checkout", tt, cache])
        self.src, self.commit_of = {}, {}
        for label, rev in (("old", self.args.old), ("new", self.args.new), ("wrong", self.args.wrong)):
            path = os.path.join(self.dir, "src-" + label)
            self.sh(["git", "clone", "-q", "--no-checkout", tt, path])
            oid = self.out(["git", "rev-parse", "--verify", rev + "^{commit}"], tt)  # a branch name is resolved in TT_REPO
            self.sh(["git", "checkout", "-q", "--detach", oid], cwd=path)
            self.src[label], self.commit_of[label] = path, self.out(["git", "rev-parse", "HEAD"], path)
        self.old = os.path.join(self.dir, "c-old")
        self.sh(["git", "clone", "-q", os.path.abspath(self.args.consumer), self.old])
        self.head0 = self.out(["git", "rev-parse", "HEAD"], self.old)
        lock = self.read_lock(self.old)
        if lock["commit"] != self.commit_of["old"]:
            raise SystemExit("the consumer pins %s, not --old %s" % (lock["commit"], self.commit_of["old"]))
        self.code = {label: os.path.isfile(os.path.join(self.src[label], CODE_FILE)) for label in ("old", "new")}
        envs = os.environ.get("CODECHECK_RUFF_ENVS")
        if self.code["new"] and not envs:
            raise SystemExit("NEW adds the code check: set CODECHECK_RUFF_ENVS to a directory of Ruff environments")
        self.declared = ([lock["path"]] if "path" in lock else []) + [f["path"] for f in lock.get("files", [])]
        self.mode = "repin" if "scripts/shared_checks.py" in read(os.path.join(self.old, ".githooks", "pre-push")) else "transition"
        self.install(self.old, "old")
        self.sh(["git", "config", "core.hooksPath", ".githooks"], cwd=self.old)
        self.new = os.path.join(self.dir, "c-new")
        shutil.copytree(self.old, self.new, symlinks=True)
        if self.mode == "transition":
            hook = os.path.join(self.new, ".githooks", "pre-push")
            shutil.copyfile(self.args.after_hook, hook)
            os.chmod(hook, 0o755)
            with open(os.path.join(self.new, ".gitignore"), "a") as handle:
                handle.write("/scripts/shared_checks.py\n")
        if self.code["new"]:
            ignore = os.path.join(self.new, ".gitignore")
            if "/" + CODE_FILE not in read(ignore).splitlines():
                with open(ignore, "a") as handle:
                    handle.write("/%s\n" % CODE_FILE)
        lock["commit"] = self.commit_of["new"]
        if "path" in lock:
            lock["sha256"] = self.blob_sha256(lock["commit"], lock["path"])
        for item in lock.get("files", []):
            item["sha256"] = self.blob_sha256(lock["commit"], item["path"])
        with open(os.path.join(self.new, ".tooltempest.lock"), "w") as handle:
            json.dump(lock, handle, indent=2)
            handle.write("\n")
        self.sh(self.git + ["commit", "-qam", "experiment: %s" % self.mode], cwd=self.new)
        self.install(self.new, "new")
        if self.code["new"]:
            os.makedirs(os.path.join(self.new, ".git", "codecheck"), exist_ok=True)
            link = os.path.join(self.new, ".git", "codecheck", "ruff")
            if not os.path.lexists(link):
                os.symlink(os.path.abspath(envs), link)

    @staticmethod
    def read_lock(root):
        return json.loads(read(os.path.join(root, ".tooltempest.lock")))

    def materialize(self, root, label):
        return self.sh([sys.executable, "-B", os.path.join(self.src[label], "scripts", "tooling.py"), "materialize",
                        "--root", root, "--source", self.src[label], "--apply"], check=False)

    def verify(self, root):
        return self.sh([sys.executable, "-B", os.path.join(root, "scripts", "tooling.py"), "verify"], cwd=root, check=False)

    def install(self, root, label):
        done = self.materialize(root, label)
        check = self.verify(root)
        if done.returncode != 0 or check.returncode != 0:
            raise SystemExit("install of %s failed:\n%s%s" % (label, done.stdout.decode(), check.stdout.decode()))

    # ---- scenarios -------------------------------------------------------------------------------------------

    def change(self, repo, branch, files):
        self.sh(self.git + ["checkout", "-q", "-b", branch], cwd=repo)
        for rel, text, mode in files:
            path = os.path.join(repo, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, mode) as handle:
                handle.write(text)
        self.sh(self.git + ["add", "-A"], cwd=repo)
        self.sh(self.git + ["commit", "-q", "-m", branch], cwd=repo)

    def arrange(self, repo, name):
        """Make the situation that the scenario names, on a new branch."""
        readme = ("README.md", "\nexperiment line\n", "a")
        spec = ("extra/SPEC.md", "# unregistered SPEC\n", "w")
        adr = ("docs/ARCHITECTURE.md", "\nSee ADR-0001.\n", "a")
        branch = "s-" + name
        if name == "wrong-pin":  # another pinned version; the installed files and the declared hashes stay
            lock = self.read_lock(repo)
            lock["commit"] = self.commit_of["wrong"]
            self.change(repo, branch, [(".tooltempest.lock", json.dumps(lock, indent=2) + "\n", "w")])
            return branch
        broken = ("extra/broken.py", "print(nope)\n", "w")
        self.change(repo, branch, {"docops": [spec], "adr": [adr], "both": [spec, adr], "dirty-fix": [adr],
                                   "code-breakage": [broken]}.get(name, [readme]))
        document = os.path.join(repo, adr[0])
        if name == "dirty-copy":  # a violation in the work tree only
            with open(document, "a") as handle:
                handle.write(adr[1])
        elif name == "dirty-fix":  # a violation in the commit, gone from the work tree
            with open(document) as handle:
                text = handle.read()
            with open(document, "w") as handle:
                handle.write(text.replace(adr[1], ""))
        target = os.path.join(repo, "scripts", "shared_checks.py" if name.endswith("-runner") else "check-adr-citation.sh")
        if name == "cut-checker":
            with open(os.path.join(repo, CODE_FILE), "w"):
                pass
        elif name.startswith("missing"):
            os.remove(target)
        elif name.startswith("modified"):
            with open(target, "a") as handle:
                handle.write("\n# tampered\n")
        return branch

    def scenario(self, base, pin, name):
        """Copy BASE, arrange, push; return the record."""
        repo = os.path.join(self.dir, "run-%s-%s" % (os.path.basename(base), name))
        shutil.copytree(base, repo, symlinks=True)
        remote = repo + ".git"
        self.sh(["git", "init", "-q", "--bare", remote])
        self.sh(self.git + ["remote", "add", "exp", remote], cwd=repo)
        self.sh(self.git + ["push", "-q", "exp", "HEAD:refs/heads/main"], cwd=repo)
        base_head = self.out(["git", "rev-parse", "HEAD"], repo)
        branch = self.arrange(repo, name)
        tip = self.out(["git", "rev-parse", "HEAD"], repo)
        trace = repo + ".trace"
        shims = self.shims["nogitleaks" if name == "no-gitleaks" else "all"]
        env = dict(self.env, PATH=shims + os.pathsep + self.env["PATH"], SHIM_TRACE=trace,
                   GITLEAKS_STUB_RC="1" if name == "own-check-fails" else "0")
        if name == "empty":
            sent = b""
            done = run([os.path.join(repo, ".githooks", "pre-push"), "exp", remote], cwd=repo, env=env, data=sent, check=False)
            pushed = done.returncode == 0
        else:
            sent = ("refs/heads/%s %s refs/heads/%s %s\n" % (branch, tip, branch, ZERO)).encode()
            done = run(["git", "push", "exp", branch], cwd=repo, env=env, check=False)
            pushed = self.sh(["git", "rev-parse", "--verify", "-q", "refs/heads/" + branch], cwd=remote, check=False).returncode == 0
        output = (done.stdout + done.stderr).decode("utf-8", "backslashreplace")
        symbols = {tip: "<TIP>", base_head: "<BASE>", ZERO: "<ZERO>",
                   self.out(["git", "rev-parse", tip + "^{tree}"], repo): "<TIP_TREE>",
                   self.out(["git", "rev-parse", base_head + "^{tree}"], repo): "<BASE_TREE>"}
        own_pin = self.commit_of[pin]
        for path in set(self.declared) | {"scripts/tooling.py"}:
            symbols[self.blob_sha256(own_pin, path)] = "<SHA256 %s>" % path
        symbols[own_pin] = "<PIN>"
        symbols[own_pin[:12]] = "<PIN12>"
        symbols[self.commit_of["wrong"][:12]] = "<WRONG12>"

        def norm(text):
            for value in sorted(symbols, key=len, reverse=True):
                text = text.replace(value, symbols[value])
            return text.replace(repo, "<REPO>").replace(self.dir, "<LAB>")

        calls, by_id = [], {}
        if os.path.exists(trace):
            for line in read(trace).splitlines():
                event = json.loads(line)
                if "argv" in event:
                    by_id[event["id"]] = event
                    calls.append(event)
                else:
                    by_id[event["id"]].update(event)
        for call in calls:
            call.pop("id")
            call["argv"] = [norm(a) for a in call["argv"]]
            call["out"], call["err"] = norm(call.get("out", "")), norm(call.get("err", ""))
        lines = norm(output).splitlines()
        hook = [l for l in lines if l.startswith(("[pre-push]", "[shared-checks]"))]
        return {"name": name, "rc": done.returncode, "pushed": pushed, "calls": calls, "hook_lines": hook,
                "other_lines": [l for l in lines if l not in hook], "sent_sha256": hashlib.sha256(sent).hexdigest()}

    def run_set(self, base, pin, names):
        return {n: self.scenario(base, pin, n) for n in names}


SHARED_ARGV = ["python3", "-B", "scripts/shared_checks.py", "pre-push", "--root", "<REPO>"]


def validate(rec, uses_shared, uses_code=False):
    """Problems of one record taken alone: verdict, reason, input bytes, order, the wrapper's result."""
    name, problems = rec["name"], []
    allowed, reasons = EXPECT[name]
    text = "\n".join(rec["hook_lines"] + rec["other_lines"])
    if rec["pushed"] != allowed or (rec["rc"] == 0) != allowed:
        problems.append("expected %s, got rc=%s pushed=%s" % ("push" if allowed else "block", rec["rc"], rec["pushed"]))
    problems += ["reason not in the output: %s" % r for r in reasons if r not in text]
    roles = [role(c) for c in rec["calls"]]
    if name == "empty":
        want = ["own"]
    elif name in PIN_BLOCKS:
        want = ["pin"]
    else:
        want = ["pin"] + ([] if name == "no-gitleaks" else ["own"]) + (["shared"] if uses_shared else []) + ["adr", "docops"] + (["code"] if uses_code else [])
    if roles != want:
        problems.append("invocations in start order: %s, expected %s" % (roles, want))
    for call, what in zip(rec["calls"], roles):
        if what != "own" and call["stdin_sha256"] != rec["sent_sha256"]:
            problems.append("%s did not receive the bytes of the push input" % what)
        code, needles = REASONS.get(name, {}).get(what, (0, []))
        if what != "shared":
            if call.get("rc") != code:
                problems.append("%s returned %s, expected %s" % (what, call.get("rc"), code))
            problems += ["%s did not print: %s" % (what, n) for n in needles if n not in call["out"] + call["err"]]
        elif call["argv"] != SHARED_ARGV:
            problems.append("the shared file was started as %s" % call["argv"])
    codes = {role(c): c.get("rc") for c in rec["calls"]}
    if "shared" in codes:
        expected_rc = 0 if codes.get("adr") == 0 and codes.get("docops") == 0 and codes.get("code", 0) == 0 else 1
        if codes["shared"] != expected_rc:
            problems.append("shared_checks.py returned %s, its checks give %s" % (codes["shared"], expected_rc))
    return problems


def expected_hook_lines(old):
    """The hook and wrapper lines that the new hook of a transition must print, derived from the old run."""
    lines = old["hook_lines"]
    if OLD_NA[0] in lines:
        return [NEW_NA if l == OLD_NA[0] else l for l in lines if l != OLD_NA[1]]
    if OLD_RUN not in lines:  # the pin check blocked: the hook exits before any later step
        return lines
    codes = {role(c): c["rc"] for c in old["calls"]}
    block, failed = [], []
    for key, label, argv in (("adr", "ADR citation check", "bash scripts/check-adr-citation.sh"),
                             ("docops", "DocOps check", "python3 -B scripts/docops.py check --push-stdin")):
        block.append("[shared-checks] Running %s (%s)..." % (label, argv))
        if codes[key] != 0:
            failed.append(label)
            block.append("[shared-checks] FAIL: %s did not return exit status 0 (returned %d)." % (label, codes[key]))
    if failed:
        block.append("[shared-checks] Blocked by: %s." % ", ".join(failed))
    kept = [l for l in lines if l not in (OLD_RUN, OLD_FAIL)]
    end = next(i for i, l in enumerate(kept) if l in END)
    return kept[:end] + block + kept[end:]


def compare(old, new, transition, declared_changed=False, adds_code=False):
    """Every difference between two records of one scenario that is not declared as expected."""
    problems = []
    if adds_code:  # difference 5
        new = {**new, "other_lines": [l for l in new["other_lines"] if not l.startswith("CODE CHECK ")],
               "calls": [c for c in new["calls"] if role(c) != "code"],
               "hook_lines": [l for l in new["hook_lines"] if l != CODE_RUN]}
    if declared_changed and old["name"] == "wrong-pin":
        def loose(text):
            return re.sub(r"(upstream provenance +)[^)]*\)", r"\1<ANY>)", text)
        old, new = ({**r, "other_lines": [loose(l) for l in r["other_lines"]],
                     "calls": [{**c, "out": loose(c["out"]), "err": loose(c["err"])} for c in r["calls"]]} for r in (old, new))
    if (old["rc"] == 0) != (new["rc"] == 0) or old["pushed"] != new["pushed"]:
        problems.append("verdict differs: old rc=%s pushed=%s, new rc=%s pushed=%s" % (old["rc"], old["pushed"], new["rc"], new["pushed"]))
    skip = {"shared"} if transition else set()
    oc = [c for c in old["calls"] if role(c) not in skip]
    nc = [c for c in new["calls"] if role(c) not in skip]
    if [c["argv"] for c in oc] != [c["argv"] for c in nc]:
        problems.append("checks started differ: %s / %s" % ([c["argv"] for c in oc], [c["argv"] for c in nc]))
    else:
        for a, b in zip(oc, nc):
            for key in ("rc", "out", "err", "stdin_kind"):
                want = a.get(key)
                if transition and key == "stdin_kind" and role(a) in ("adr", "docops") and want == "file":
                    want = "pipe"
                if b.get(key) != want:
                    problems.append("%s of %s differs: %r / %r" % (key, role(a), a.get(key), b.get(key)))
    want_lines = expected_hook_lines(old) if transition else old["hook_lines"]
    if new["hook_lines"] != want_lines:
        problems.append("hook lines are not the expected ones: expected %s, got %s" % (want_lines, new["hook_lines"]))
    if old["other_lines"] != new["other_lines"]:
        problems.append("output outside the hook lines differs: %s / %s" % (
            [l for l in old["other_lines"] if l not in new["other_lines"]],
            [l for l in new["other_lines"] if l not in old["other_lines"]]))
    return problems


def installed(root):
    """Every file of the work tree that Git does not track (the installed payload): path -> (hash, executable)."""
    listed = subprocess.run(["git", "ls-files", "-z", "--others"], cwd=root, capture_output=True, check=True).stdout
    found = {}
    for rel in filter(None, listed.decode().split("\0")):
        if "__pycache__" not in rel:
            path = os.path.join(root, rel)
            with open(path, "rb") as handle:
                found[rel] = (hashlib.sha256(handle.read()).hexdigest(), os.access(path, os.X_OK))
    return found


def receipt_paths(root):
    data = json.loads(read(os.path.join(root, ".tooltempest.receipt.json")))
    return {f["path"] if isinstance(f, dict) else f for f in data["files"]}


def rollback(lab):
    """Return a copy of the new side to the old state. (copy, steps, problems)"""
    rb = os.path.join(lab.dir, "c-rb")
    shutil.copytree(lab.new, rb, symlinks=True)
    added = receipt_paths(rb) - receipt_paths(lab.old)
    steps, problems = [], []
    lab.sh(lab.git + ["revert", "--no-edit", "HEAD"], cwd=rb)
    steps.append("git revert of the experiment commit")
    done = lab.materialize(rb, "old")
    steps.append("materialize at the previous pin: exit %d" % done.returncode)
    leftovers = sorted(p for p in added if os.path.lexists(os.path.join(rb, p)))
    for rel in leftovers:
        os.remove(os.path.join(rb, rel))
    steps.append("removed %d file(s) that the new install added to the previous one: %s" % (len(leftovers), ", ".join(leftovers) or "-"))
    check = lab.verify(rb)
    steps.append("tooling.py verify: exit %d" % check.returncode)
    if done.returncode != 0:
        problems.append("materialize at the previous pin failed")
    if check.returncode != 0:
        problems.append("verify after the rollback failed")
    if read(os.path.join(rb, ".githooks", "pre-push")) != read(os.path.join(lab.old, ".githooks", "pre-push")):
        problems.append("the previous hook is not back")
    if lab.read_lock(rb) != lab.read_lock(lab.old):
        problems.append("the previous pin is not back")
    before, after = installed(lab.old), installed(rb)
    differing = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    steps.append("untracked and ignored files compared with the old install: %d, differing: %s" % (len(before), ", ".join(differing) or "-"))
    # The receipt is the installer's own journal, not a restored file: verify (above) judges it.
    if [p for p in differing if p != ".tooltempest.receipt.json"]:
        problems.append("installed files differ: %s" % ", ".join(differing))
    if lab.sh(["git", "diff", "--quiet", lab.head0, "HEAD"], cwd=rb, check=False).returncode != 0:
        problems.append("the tracked tree differs from the base commit")
    if lab.out(["git", "status", "--porcelain"], rb):
        problems.append("the work tree is not clean")
    return rb, steps, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tt", required=True)
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    parser.add_argument("--wrong", required=True)
    parser.add_argument("--consumer", required=True)
    parser.add_argument("--after-hook", default=AFTER_HOOK)
    parser.add_argument("--out", default=None, help="write the records here as JSON")
    parser.add_argument("--keep", action="store_true", help="keep the temporary directory")
    args = parser.parse_args(argv)
    lab = Lab(args)
    failures = []

    def report(title, name, problems):
        print("  %-16s %s" % (name, "OK" if not problems else "FAIL"))
        for p in problems:
            print("      " + p)
            failures.append("%s / %s: %s" % (title, name, p))

    try:
        lab.prepare()
        transition = lab.mode == "transition"
        names = SCENARIOS + EXTRA + ([] if shutil.which("gitleaks") else ["no-gitleaks"]) + ([] if transition else RUNNER)
        print("mode: %s; consumer base %s; OLD %s; NEW %s; WRONG %s" % (lab.mode, lab.head0[:8], lab.commit_of["old"][:8],
                                                                        lab.commit_of["new"][:8], lab.commit_of["wrong"][:8]))
        print("%s; %s; python %s" % (lab.out(["git", "--version"], lab.dir), sys.platform, sys.version.split()[0]))
        print("own check: gitleaks is a stub; no real secret scan runs%s" % ("" if "no-gitleaks" in names else "; no-gitleaks SKIP: a real gitleaks is on PATH"))
        declared_changed = any(lab.blob_sha256(lab.commit_of["old"], p) != lab.blob_sha256(lab.commit_of["new"], p) for p in lab.declared)
        old = lab.run_set(lab.old, "old", names)
        new = lab.run_set(lab.new, "new", names + (RUNNER if transition else []) + (CODE_ONLY if lab.code["new"] else []))
        adds_code = lab.code["new"] and not lab.code["old"]
        print("\n== G-3, G-4, G-5, G-12: each run alone (verdict, reason, input bytes, start order, wrapper result) ==")
        for label, records, shared in (("old", old, not transition), ("new", new, True)):
            print(" %s side" % label)
            for name, rec in records.items():
                report("validate " + label, name, validate(rec, shared, lab.code[label]))
        print("\n== G-2, G-10: old against new ==")
        for name in names:
            report("compare", name, compare(old[name], new[name], transition, declared_changed, adds_code))
        print("\n== checks started by the new side, in start order ==")
        for name, rec in new.items():
            print("  %-16s %-7s %s" % (name, "pushed" if rec["pushed"] else "blocked", [role(c) for c in rec["calls"]]))
        if transition:
            print("\n== G-8: duplication ==")
            before = read(os.path.join(lab.old, ".githooks", "pre-push")).splitlines()
            after = read(os.path.join(lab.new, ".githooks", "pre-push")).splitlines()
            pattern = re.compile(r"check-adr-citation|docops\.py")
            counts = [sum(1 for l in t if pattern.search(l) and not l.lstrip().startswith("#")) for t in (before, after)]
            print("  pre-push lines: %d -> %d; uncommented lines naming a shared check: %d -> %d" % (len(before), len(after), *counts))
            if counts[1]:
                failures.append("the new hook still names a shared check command")
        print("\n== G-6: rollback ==")
        rb, steps, problems = rollback(lab)
        for step in steps:
            print("  " + step)
        report("rollback", "restored state", problems)
        back = lab.run_set(rb, "old", names)
        for name in names:
            report("after rollback", name, validate(back[name], not transition, lab.code["old"]) + compare(old[name], back[name], False))
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            with open(os.path.join(args.out, "records.json"), "w") as handle:
                json.dump({"mode": lab.mode, "old": old, "new": new, "after_rollback": back, "rollback_steps": steps}, handle, indent=1)
    finally:
        if args.keep:
            print("lab kept: " + lab.dir)
        else:
            shutil.rmtree(lab.dir, ignore_errors=True)
    print("\nRESULT: %s" % ("PASS" if not failures else "FAIL (%d)" % len(failures)))
    for failure in failures:
        print("  " + failure)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
