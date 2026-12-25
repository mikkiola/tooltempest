#!/usr/bin/env python3
"""Acceptance experiment for scripts/shared_checks.py on an isolated copy of a consumer (G-2..G-12).

    python3 -B tests/shared_checks/acceptance.py [all|G-n ...] --tt TT_REPO --old REV --new REV --consumer REPO [--out DIR]

TT_REPO is a ToolTempest repository that holds both revisions. OLD is the pinned commit that the consumer holds
now. NEW is a commit that differs from OLD by the shared file (and its manifest line) only. REPO is a clone of the
consumer; only its committed HEAD is used. Everything happens under a temporary directory: a throwaway HOME with a
cache that is a clone of TT_REPO, local bare repositories as the "remote", and two shims named `bash` and `python3`
at the front of PATH. A shim records the arguments, standard input, exit status and output of each check script
(an argument that starts with `scripts/`) and runs the real program. The shims exist only in this directory: the
working systems get no log (G-10). No network is used and no repository other than the temporary clones is written.

For each scenario the same push is made with the old hook (pin OLD) and the new hook (pin NEW, repinned and
transitioned), and the records are compared: which checks started and in which order, the input each received
(commit ids replaced by symbols), what each printed, and whether the push was allowed. The rollback of the new
state is then performed and the old scenarios are run again on it.
"""
import argparse
import difflib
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
import hashlib, json, os, subprocess, sys
REAL = {{"bash": "/bin/bash", "python3": "{py}"}}
name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
if not any(a.startswith("scripts/") for a in args):
    os.execv(REAL[name], [REAL[name]] + args)
data = sys.stdin.buffer.read()
done = subprocess.run([REAL[name]] + args, input=data, capture_output=True, check=False)
sys.stdout.buffer.write(done.stdout)
sys.stderr.buffer.write(done.stderr)
with open(os.environ["SHIM_TRACE"], "a") as handle:
    handle.write(json.dumps({{"argv": [name] + args, "stdin": data.decode("utf-8", "replace"),
                              "rc": done.returncode,
                              "out": (done.stdout + done.stderr).decode("utf-8", "replace")}}) + "\\n")
sys.exit(done.returncode)
"""
COMMON = ["clean", "docops", "adr", "both", "wrong-pin", "empty", "missing", "modified"]
NEW_ONLY = ["missing-runner", "modified-runner"]


def run(argv, cwd=None, env=None, data=None, check=True):
    done = subprocess.run(argv, cwd=cwd, env=env, input=data, capture_output=True, check=False)
    if check and done.returncode != 0:
        raise SystemExit("FAILED %s\n%s%s" % (argv, done.stdout.decode(errors="replace"), done.stderr.decode(errors="replace")))
    return done


class Lab:
    def __init__(self, args):
        self.args = args
        self.dir = tempfile.mkdtemp(prefix="shared-checks-lab-")
        self.home = os.path.join(self.dir, "home")
        os.makedirs(self.home)
        self.shims = os.path.join(self.dir, "shims")
        os.makedirs(self.shims)
        for name in ("bash", "python3"):
            path = os.path.join(self.shims, name)
            with open(path, "w") as handle:
                handle.write(SHIM.format(py=sys.executable))
            os.chmod(path, 0o755)
        self.env = dict(os.environ, HOME=self.home, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                        GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
        self.env.pop("PYTHONPATH", None)
        self.git = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "user.name=exp", "-c", "user.email=exp@example.invalid"]

    def sh(self, argv, cwd=None, check=True, data=None):
        return run(argv, cwd=cwd, env=self.env, check=check, data=data)

    def prepare(self):
        tt = os.path.abspath(self.args.tt)
        cache = os.path.join(self.home, ".cache", "tooltempest", "repo")
        os.makedirs(os.path.dirname(cache))
        self.sh(["git", "clone", "-q", "--no-checkout", tt, cache])
        self.src = {}
        for label, rev in (("old", self.args.old), ("new", self.args.new)):
            path = os.path.join(self.dir, "src-" + label)
            self.sh(["git", "clone", "-q", "--no-checkout", tt, path])
            self.sh(["git", "checkout", "-q", "--detach", rev], cwd=path)
            self.src[label] = path
            self.src[label + "_commit"] = self.sh(["git", "rev-parse", "HEAD"], cwd=path).stdout.decode().strip()
        self.old = os.path.join(self.dir, "c-old")
        self.sh(["git", "clone", "-q", os.path.abspath(self.args.consumer), self.old])
        self.head0 = self.sh(["git", "rev-parse", "HEAD"], cwd=self.old).stdout.decode().strip()
        lock = self.read_lock(self.old)
        if lock["commit"] != self.src["old_commit"]:
            raise SystemExit("the consumer pins %s, not --old %s" % (lock["commit"], self.src["old_commit"]))
        self.install(self.old, "old")
        self.sh(["git", "config", "core.hooksPath", ".githooks"], cwd=self.old)
        # The transition: the new hook, the ignore line of the new installed file, the repin.
        self.new = os.path.join(self.dir, "c-new")
        shutil.copytree(self.old, self.new, symlinks=True)
        shutil.copyfile(AFTER_HOOK, os.path.join(self.new, ".githooks", "pre-push"))
        os.chmod(os.path.join(self.new, ".githooks", "pre-push"), 0o755)
        with open(os.path.join(self.new, ".gitignore"), "a") as handle:
            handle.write("/scripts/shared_checks.py\n")
        lock["commit"] = self.src["new_commit"]
        with open(os.path.join(self.new, ".tooltempest.lock"), "w") as handle:
            json.dump(lock, handle, indent=2)
            handle.write("\n")
        self.sh(self.git + ["commit", "-qam", "transition to the shared checks"], cwd=self.new)
        self.install(self.new, "new")

    @staticmethod
    def read_lock(root):
        with open(os.path.join(root, ".tooltempest.lock")) as handle:
            return json.load(handle)

    def install(self, root, label):
        self.sh([sys.executable, "-B", os.path.join(self.src[label], "scripts", "tooling.py"), "materialize",
                 "--root", root, "--source", self.src[label], "--apply"])
        done = self.sh([sys.executable, "-B", os.path.join(root, "scripts", "tooling.py"), "verify"], cwd=root, check=False)
        if done.returncode != 0:
            raise SystemExit("verify failed after install of %s:\n%s" % (label, done.stdout.decode()))

    # ---- scenarios -------------------------------------------------------------------------------------------

    def commit(self, repo, branch, files, message):
        self.sh(self.git + ["checkout", "-q", "-b", branch], cwd=repo)
        for rel, text, mode in files:
            path = os.path.join(repo, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, mode) as handle:
                handle.write(text)
        self.sh(self.git + ["add", "-A"], cwd=repo)
        self.sh(self.git + ["commit", "-q", "-m", message], cwd=repo)

    def scenario(self, base, name):
        """Copy BASE, make the scenario's change, push; return the record."""
        repo = os.path.join(self.dir, "run-%s-%s" % (os.path.basename(base), name))
        shutil.copytree(base, repo, symlinks=True)
        remote = repo + ".git"
        self.sh(["git", "init", "-q", "--bare", remote])
        self.sh(self.git + ["remote", "add", "exp", remote], cwd=repo)
        self.sh(self.git + ["push", "-q", "exp", "HEAD:refs/heads/main"], cwd=repo)
        branch = "s-" + name
        root_files = {"clean": [("README.md", "\nexperiment line\n", "a")],
                      "docops": [("extra/SPEC.md", "# unregistered SPEC\n", "w")],
                      "adr": [("docs/ARCHITECTURE.md", "\nSee ADR-0001.\n", "a")],
                      "both": [("extra/SPEC.md", "# unregistered SPEC\n", "w"), ("docs/ARCHITECTURE.md", "\nSee ADR-0001.\n", "a")]}
        if name in root_files:
            self.commit(repo, branch, root_files[name], name)
        elif name == "wrong-pin":
            lock = os.path.join(repo, ".tooltempest.lock")
            with open(lock) as handle:
                text = handle.read()
            text = re.sub(r'("sha256": ")[0-9a-f]{2}', lambda m: m.group(1) + ("00" if text[m.end() - 2:m.end()] != "00" else "ff"), text)
            self.commit(repo, branch, [(".tooltempest.lock", text, "w")], name)
        else:
            self.commit(repo, branch, [("README.md", "\nexperiment line\n", "a")], name)
            if name == "missing":
                os.remove(os.path.join(repo, "scripts", "check-adr-citation.sh"))
            elif name == "modified":
                with open(os.path.join(repo, "scripts", "check-adr-citation.sh"), "a") as handle:
                    handle.write("\n# tampered\n")
            elif name == "missing-runner":
                os.remove(os.path.join(repo, "scripts", "shared_checks.py"))
            elif name == "modified-runner":
                with open(os.path.join(repo, "scripts", "shared_checks.py"), "a") as handle:
                    handle.write("\n# tampered\n")
        tip = self.sh(["git", "rev-parse", "HEAD"], cwd=repo).stdout.decode().strip()
        trace = os.path.join(repo + ".trace")
        env = dict(self.env, PATH=self.shims + os.pathsep + self.env["PATH"], SHIM_TRACE=trace)
        if name == "empty":
            hook = run([os.path.join(repo, ".githooks", "pre-push"), "exp", remote], cwd=repo, env=env, data=b"", check=False)
            output = (hook.stdout + hook.stderr).decode(errors="replace")
            rc, pushed = hook.returncode, hook.returncode == 0
        else:
            push = run(["git", "push", "exp", branch], cwd=repo, env=env, check=False)
            output = (push.stdout + push.stderr).decode(errors="replace")
            rc = push.returncode
            pushed = self.sh(["git", "rev-parse", "--verify", "-q", "refs/heads/" + branch], cwd=remote, check=False).returncode == 0
        calls = []
        if os.path.exists(trace):
            with open(trace) as handle:
                calls = [json.loads(line) for line in handle if line.strip()]
        symbols = {tip: "TIP", "0" * 40: "ZERO"}
        base_head = self.sh(["git", "rev-parse", "HEAD~1"], cwd=repo, check=False).stdout.decode().strip()
        symbols[base_head] = "BASE"

        def norm(text):
            for key in ("old_commit", "new_commit"):  # the pin differs by design: it is the repin itself
                text = text.replace(self.src[key], "<PIN>").replace(self.src[key][:12], "<PIN12>")
            text = re.sub(r"\b[0-9a-f]{40}\b", lambda m: symbols.get(m.group(0), "SHA"), text)
            return text.replace(repo, "<REPO>").replace(self.dir, "<LAB>")
        return {"name": name, "rc": rc, "pushed": pushed,
                "calls": [{"argv": [norm(a) for a in c["argv"]], "stdin": norm(c["stdin"]), "rc": c["rc"], "out": norm(c["out"])} for c in calls],
                "output": norm(output)}

    def run_set(self, base, names):
        return {n: self.scenario(base, n) for n in names}


def checks_of(record):
    """The check invocations, without the invocation of the shared file itself (its wrapper)."""
    return [c for c in record["calls"] if "scripts/shared_checks.py" not in " ".join(c["argv"])]


def wrapper_lines(record):
    return [l for l in record["output"].splitlines() if l.startswith("[shared-checks]") or l.startswith("[pre-push]")]


def compare(old, new):
    """(list of problems, list of listed differences) for two records of the same scenario."""
    problems, listed = [], []
    if (old["rc"] == 0) != (new["rc"] == 0) or old["pushed"] != new["pushed"]:
        problems.append("verdict differs: old rc=%s pushed=%s, new rc=%s pushed=%s" % (old["rc"], old["pushed"], new["rc"], new["pushed"]))
    oc, nc = checks_of(old), checks_of(new)
    if [c["argv"] for c in oc] != [c["argv"] for c in nc]:
        problems.append("checks started differ: %s vs %s" % ([c["argv"] for c in oc], [c["argv"] for c in nc]))
    else:
        for a, b in zip(oc, nc):
            for key in ("stdin", "rc", "out"):
                if a[key] != b[key]:
                    problems.append("%s differs for %s" % (key, " ".join(a["argv"][:3])))
    for rec in (old, new):
        stdins = {c["stdin"] for c in checks_of(rec) if "tt_pin_check" in " ".join(c["argv"]) or "check-adr" in " ".join(c["argv"]) or "docops.py check --push" in " ".join(c["argv"])}
        if len(stdins) > 1:
            problems.append("checks of one run received different input")
    diff = [l for l in difflib.unified_diff(wrapper_lines(old), wrapper_lines(new), "old", "new", lineterm="", n=0) if l[:1] in "+-" and l[:3] not in ("+++", "---")]
    listed.extend(diff)
    other_old = [l for l in old["output"].splitlines() if not (l.startswith("[shared-checks]") or l.startswith("[pre-push]"))]
    other_new = [l for l in new["output"].splitlines() if not (l.startswith("[shared-checks]") or l.startswith("[pre-push]"))]
    if other_old != other_new:
        problems.append("output of the checks differs: " + " | ".join(l for l in difflib.unified_diff(other_old, other_new, lineterm="", n=0) if l[:1] in "+-")[:600])
    return problems, listed


def installed_hashes(root):
    out = {}
    for top in ("scripts", "schemas", "docs/tooltempest"):
        for base, _, files in os.walk(os.path.join(root, top)):
            if "__pycache__" in base:
                continue
            for f in files:
                path = os.path.join(base, f)
                with open(path, "rb") as handle:
                    out[os.path.relpath(path, root)] = hashlib.sha256(handle.read()).hexdigest()
    return out


def rollback(lab):
    """Return a copy of the new state to the old state: hook, lock, ignore line, installed files."""
    rb = os.path.join(lab.dir, "c-rb")
    shutil.copytree(lab.new, rb, symlinks=True)
    steps = []
    with open(os.path.join(rb, ".tooltempest.receipt.json")) as handle:
        receipt_new = json.load(handle)
    lab.sh(lab.git + ["revert", "--no-edit", "HEAD"], cwd=rb)
    steps.append("git revert of the transition commit")
    done = lab.sh([sys.executable, "-B", os.path.join(lab.src["old"], "scripts", "tooling.py"), "materialize", "--root", rb,
                   "--source", lab.src["old"], "--apply"], check=False)
    steps.append("materialize at the previous pin: exit %d" % done.returncode)
    old_paths = set(lab.sh(["git", "ls-tree", "-r", "--name-only", lab.src["old_commit"]], cwd=lab.src["old"]).stdout.decode().split())
    files = receipt_new.get("files", [])
    names = [f["path"] if isinstance(f, dict) else f for f in files]
    leftovers = sorted(p for p in names if p not in old_paths and os.path.exists(os.path.join(rb, p)))
    for p in leftovers:
        os.remove(os.path.join(rb, p))
    steps.append("removed %d installed file(s) that the previous manifest does not list: %s" % (len(leftovers), ", ".join(leftovers) or "-"))
    verify = lab.sh([sys.executable, "-B", os.path.join(rb, "scripts", "tooling.py"), "verify"], cwd=rb, check=False)
    steps.append("tooling.py verify: exit %d" % verify.returncode)
    return rb, steps, verify.returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("what", nargs="*", default=["all"])
    parser.add_argument("--tt", required=True)
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    parser.add_argument("--consumer", required=True)
    parser.add_argument("--out", default=None, help="write the records here as JSON")
    parser.add_argument("--keep", action="store_true", help="keep the temporary directory")
    args = parser.parse_args(argv)
    lab = Lab(args)
    failures = []
    try:
        lab.prepare()
        print("lab: %s" % lab.dir if args.keep else "lab: temporary directory (use --keep to keep it)")
        print("consumer base: %s, OLD pin %s, NEW pin %s" % (lab.head0[:8], lab.src["old_commit"][:8], lab.src["new_commit"][:8]))
        old = lab.run_set(lab.old, COMMON)
        new = lab.run_set(lab.new, COMMON + NEW_ONLY)
        print("\n== G-2 / G-3 / G-10: old hook against new hook, per scenario ==")
        for name in COMMON:
            problems, listed = compare(old[name], new[name])
            status = "SAME" if not problems else "DIFFERENT"
            print("%-10s old: %-7s new: %-7s %s" % (name, "pushed" if old[name]["pushed"] else "blocked", "pushed" if new[name]["pushed"] else "blocked", status))
            print("           checks started: %s" % [" ".join(c["argv"][:3]) for c in checks_of(new[name])])
            for p in problems:
                print("           PROBLEM: " + p)
                failures.append("%s: %s" % (name, p))
            for l in listed:
                print("           wrapper line %s" % l)
        print("\n== G-4: shared file missing or modified (new hook only) ==")
        for name in NEW_ONLY:
            rec = new[name]
            reason = [l for l in rec["output"].splitlines() if "shared_checks" in l or "[tt-pin]" in l][:3]
            print("%-16s %s; first reasons: %s" % (name, "pushed" if rec["pushed"] else "blocked", reason))
            if rec["pushed"]:
                failures.append(name + ": pushed")
        print("\n== G-12: the pin check is the first check in every non-empty scenario ==")
        for name in COMMON:
            if name == "empty":
                continue
            first = [" ".join(c["argv"][:3]) for c in checks_of(new[name])][:1]
            ok = bool(first) and "tt_pin_check" in first[0]
            print("%-10s first check: %s %s" % (name, first, "OK" if ok else "NOT FIRST"))
            if not ok:
                failures.append(name + ": pin check not first")
        wp = [" ".join(c["argv"][:3]) for c in checks_of(new["wrong-pin"])]
        if any("check-adr" in x or "docops" in x for x in wp):
            failures.append("wrong-pin: a shared check started")
        print("wrong-pin: checks started %s" % wp)
        print("\n== G-5: own check stays between the pin check and the shared file ==")
        lines = new["clean"]["output"].splitlines()
        idx = {k: next((i for i, l in enumerate(lines) if k in l), -1) for k in ("Running pin check", "Running gitleaks", "Running ADR citation")}
        print(idx)
        if not (0 <= idx["Running pin check"] < idx["Running gitleaks"] < idx["Running ADR citation"]):
            failures.append("order pin check, gitleaks, shared checks not kept")
        print("\n== G-8: duplication ==")
        with open(os.path.join(lab.old, ".githooks", "pre-push")) as handle:
            before = handle.read()
        with open(os.path.join(lab.new, ".githooks", "pre-push")) as handle:
            after = handle.read()
        pat = re.compile(r"check-adr-citation|docops\.py")
        print("pre-push lines: %d -> %d" % (len(before.splitlines()), len(after.splitlines())))
        print("lines naming the ADR script or docops.py: %d -> %d" % (sum(1 for l in before.splitlines() if pat.search(l) and not l.lstrip().startswith("#")),
                                                                  sum(1 for l in after.splitlines() if pat.search(l) and not l.lstrip().startswith("#"))))
        if any(pat.search(l) and not l.lstrip().startswith("#") for l in after.splitlines()):
            failures.append("the new hook still names a shared check command")
        print("\n== G-6: rollback ==")
        rb, steps, vrc = rollback(lab)
        for s in steps:
            print("  " + s)
        hook_same = open(os.path.join(rb, ".githooks", "pre-push")).read() == before
        lock_same = lab.read_lock(rb) == lab.read_lock(lab.old)
        files_same = installed_hashes(rb) == installed_hashes(lab.old)
        tree_same = lab.sh(["git", "diff", "--quiet", lab.head0, "HEAD"], cwd=rb, check=False).returncode == 0
        print("  previous hook restored: %s; previous pin restored: %s; installed files equal to the old install: %s; tracked tree equal to the base commit: %s"
              % (hook_same, lock_same, files_same, tree_same))
        if not (hook_same and lock_same and files_same and tree_same and vrc == 0):
            failures.append("rollback did not restore the old state")
        back = lab.run_set(rb, COMMON)
        for name in COMMON:
            problems, listed = compare(old[name], back[name])
            print("  %-10s after rollback: %s" % (name, "SAME as old" if not problems and not listed else "DIFFERENT %s %s" % (problems, listed)))
            if problems or listed:
                failures.append("rollback %s: %s %s" % (name, problems, listed))
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            with open(os.path.join(args.out, "records.json"), "w") as handle:
                json.dump({"old": old, "new": new, "after_rollback": back, "rollback_steps": steps}, handle, indent=1)
    finally:
        if not args.keep:
            shutil.rmtree(lab.dir, ignore_errors=True)
    print("\nRESULT: %s" % ("PASS" if not failures else "FAIL"))
    for f in failures:
        print("  " + f)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
