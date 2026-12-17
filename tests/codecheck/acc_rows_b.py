"""Acceptance rows R-05, R-07, R-08, R-11, R-13 (standard library only)."""
from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from acc_common import (BAD, GOOD, Tally, check, checker, installed_mac,  # noqa: E402
                        launcher, push_line, ref_state, run_hook)
from helpers import CHECKER_FILE, LAUNCHER_FILE, READER_FILE, REPO_ROOT  # noqa: E402


@contextlib.contextmanager
def replaced(path, data=None, mode=0o755):
    """Put `data` at `path` for a while (or move it away when data is None); restore it afterwards."""
    saved = path + ".saved-by-row"
    os.rename(path, saved)
    try:
        if data is not None:
            with open(path, "wb") as handle:
                handle.write(data if isinstance(data, bytes) else data.encode())
            os.chmod(path, mode)
        yield
    finally:
        if os.path.lexists(path):
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                os.unlink(path)
        os.rename(saved, path)


def ruff_path(mac):
    return os.path.join(mac.common, "codecheck", "ruff", checker.RUFF_VERSION, "bin", "ruff")


def new_branch_commit(mac, files, name="x"):
    mac.git("checkout", "-q", "-B", name, "main")
    return mac.commit(files, "row commit")


def other_clone(mac, name="other"):
    path = os.path.join(mac.tmp, name)
    mac.run(["git", "clone", "-q", mac.remote, path], cwd=mac.tmp)
    mac.run(["git", "-C", path, "config", "commit.gpgsign", "false"])
    return path


def land_on_remote(mac, branch="main", name="other"):
    path = other_clone(mac, name)
    mac.run(["git", "-C", path, "checkout", "-q", "-B", branch])
    mac.run(["git", "-C", path, "commit", "-q", "--allow-empty", "-m", "landed"])
    mac.run(["git", "-C", path, "push", "-q", "origin", branch])
    return mac.run(["git", "-C", path, "rev-parse", "HEAD"]).stdout.decode().strip()


def loose_object(mac, oid):
    return os.path.join(mac.common, "objects", oid[:2], oid[2:])


def is_nc(code, out):
    return code != 0 and "NOT CHECKED" in out


@check("R-05")
def r05():
    t, mac = Tally(), installed_mac()
    try:
        def case(label, lines, setup=None, need=("NOT CHECKED",), extra_env=None):
            before = ref_state(mac)
            code, out = run_hook(mac, lines, extra_env)
            same = ref_state(mac) == before
            t.expect(label, code != 0 and all(n in out for n in need) and same, out)
            return out

        sha = new_branch_commit(mac, {"a.py": GOOD})
        line = [push_line(sha, "refs/heads/x")]
        code, out = run_hook(mac, line)
        t.expect("baseline: a clean push is judged and passes", code == 0 and "CODE CHECK PASS" in out, out)
        with replaced(os.path.join(mac.common, "codecheck", "ruff")):
            case("no Ruff environment", line, need=("NOT CHECKED", "install"))
        with replaced(ruff_path(mac), "#!/bin/sh\necho 'ruff 0.0.1'\n"):
            case("an environment that prints another version", line, need=("NOT CHECKED", "0.0.1"))
        with replaced(ruff_path(mac), "#!/bin/sh\n[ \"$1\" = --version ] && { echo 'ruff %s'; exit 0; }\n"
                                      "cat >/dev/null; exit 3\n" % checker.RUFF_VERSION):
            case("a Ruff crash", line, need=("NOT CHECKED", "Ruff exited 3"))
        blob = mac.git("rev-parse", sha + ":a.py")
        with replaced(loose_object(mac, blob), b"", 0o644) if os.path.exists(loose_object(mac, blob)) else \
                contextlib.nullcontext():
            case("a missing selected blob", line)
        shallow = os.path.join(mac.common, "shallow")
        with open(shallow, "w") as handle:
            handle.write(mac.p0 + "\n")
        try:
            case("a shallow history", line, need=("NOT CHECKED",))
        finally:
            os.unlink(shallow)
        cblob = mac.git("rev-parse", mac.p0 + ":scripts/codecheck.py")
        obj = loose_object(mac, cblob)
        if t.expect("the checker blob at C is a loose object the row can damage", os.path.exists(obj)):
            with replaced(obj, b"garbage", 0o444):
                case("a damaged object at C", line)
        with replaced(os.path.join(mac.common, "codecheck", "objects.py"),
                      READER_FILE.read_bytes() + b"\n# changed\n", 0o644):
            out = case("a changed byte in the reader copy", line, need=("NOT CHECKED", "reader"))
            t.expect("the checker never starts: no line names C", "checker commit" not in out, out)
        both_launcher = LAUNCHER_FILE.read_text().replace(launcher.READER_SHA256, __import__("hashlib").sha256(
            READER_FILE.read_bytes() + b"\n# changed\n").hexdigest())
        with replaced(os.path.join(mac.common, "codecheck", "objects.py"), READER_FILE.read_bytes() + b"\n# changed\n",
                      0o644), replaced(os.path.join(mac.common, "codecheck", "run"), both_launcher):
            case("a launcher and a reader copy changed together", line, need=("NOT CHECKED", "differs"))
        with replaced(os.path.join(mac.common, "codecheck", "run"), LAUNCHER_FILE.read_text() + "\n# stale\n"):
            case("a stale launcher", line, need=("NOT CHECKED", "launcher"))
        other = os.path.join(mac.tmp, "elsewhere")
        mac.run(["git", "init", "-q", other], cwd=mac.tmp)
        code2, out2 = run_hook(mac, line, extra_env={"GIT_DIR": os.path.join(other, ".git")})
        t.expect("an inherited GIT_DIR that names another repository does not change the verdict",
                 code2 == 0 and "CODE CHECK PASS" in out2, out2)
        notes = mac.commit({"notes.txt": "n\n"}, "notes")
        with replaced(os.path.join(mac.common, "codecheck", "ruff")):
            code, out = run_hook(mac, [push_line(notes, "refs/heads/x", sha)])
        t.expect("a notes-only push with a matching tip call goes out without Ruff", code == 0, out)
        # C that holds no checker: the default head is a commit without scripts/codecheck.py
        mac.git("checkout", "-q", "main")
        mac.git("rm", "-q", "scripts/codecheck.py")
        mac.commit({}, "remove the checker")
        pushed = mac.push("origin", "main")
        t.expect("a push that removes the checker is judged by the previous checker", pushed[0] == 0, pushed[1])
        mac.git("fetch", "-q", "origin")
        sha2 = new_branch_commit(mac, {"b.py": GOOD}, "y")
        case("no checker at C", [push_line(sha2, "refs/heads/y")], need=("NOT CHECKED", "scripts/codecheck.py"))
    finally:
        mac.cleanup()
    return t.ok


@check("R-05", "tip")
def r05_tip():
    t, mac = Tally(), installed_mac()
    try:
        sha = new_branch_commit(mac, {"a.py": GOOD})
        line = [push_line(sha, "refs/heads/x")]
        land_on_remote(mac)
        before = ref_state(mac)
        started = time.monotonic()
        code, out = run_hook(mac, line)
        print("  info: the hook with the tip call against a local remote took %.2f s" % (time.monotonic() - started))
        t.expect("a second commit on the remote default branch: NOT CHECKED with `fetch the default branch first`",
                 is_nc(code, out) and "fetch the default branch first" in out, out)
        t.expect("no object of C is read (no checker line) and no local ref or FETCH_HEAD changes",
                 "checker commit" not in out and ref_state(mac) == before)
        mac.git("fetch", "-q", "origin")
        code, out = run_hook(mac, line)
        t.expect("after the fetch the same push goes out", code == 0, out)
        for label, same_commit in (("a new default branch at a new commit", False), ("one at the same commit", True)):
            clone = other_clone(mac, "o-" + str(same_commit))
            if not same_commit:
                mac.run(["git", "-C", clone, "commit", "-q", "--allow-empty", "-m", "t"])
            mac.run(["git", "-C", clone, "push", "-q", "origin", "HEAD:refs/heads/trunk"])
            mac.run(["git", "--git-dir", mac.remote, "symbolic-ref", "HEAD", "refs/heads/trunk"])
            code, out = run_hook(mac, line)
            t.expect("%s: NOT CHECKED with the fetch text and `git remote set-head origin -a`" % label,
                     is_nc(code, out) and "fetch the default branch first" in out
                     and "git remote set-head origin -a" in out, out)
            mac.git("fetch", "-q", "origin")
            code, out = run_hook(mac, line)
            t.expect("%s: after `git fetch origin` alone it still ends NOT CHECKED" % label, is_nc(code, out), out)
            mac.git("remote", "set-head", "origin", "-a")
            code, out = run_hook(mac, line)
            t.expect("%s: after `git remote set-head origin -a` it goes out" % label, code == 0, out)
            mac.run(["git", "--git-dir", mac.remote, "symbolic-ref", "HEAD", "refs/heads/main"])
            mac.git("remote", "set-head", "origin", "main")
            mac.run(["git", "--git-dir", mac.remote, "update-ref", "-d", "refs/heads/trunk"])
            mac.git("remote", "prune", "origin")
        remote_main = mac.remote_ref("refs/heads/main")
        mac.run(["git", "--git-dir", mac.remote, "update-ref", "--no-deref", "HEAD", remote_main])
        code, out = run_hook(mac, line)
        t.expect("a remote HEAD with no `ref:` line ends NOT CHECKED with the reason",
                 is_nc(code, out) and "no branch name" in out, out)
        mac.run(["git", "--git-dir", mac.remote, "symbolic-ref", "HEAD", "refs/heads/main"])
        mac.run(["git", "--git-dir", mac.remote, "update-ref", "refs/heads/x/HEAD", remote_main])
        code, out = run_hook(mac, line)
        t.expect("a remote branch named x/HEAD does not change the verdict", code == 0, out)
        mac.git("remote", "set-url", "origin", os.path.join(mac.tmp, "gone.git"))
        code, out = run_hook(mac, line)
        t.expect("a remote whose path is gone ends NOT CHECKED with the reason", is_nc(code, out), out)
        mac.git("remote", "set-url", "origin", mac.remote)
        fake = os.path.join(mac.tmp, "fakebin")
        os.makedirs(fake)
        with open(os.path.join(fake, "ssh"), "w") as handle:
            handle.write("#!/bin/sh\nsleep 30\n")
        os.chmod(os.path.join(fake, "ssh"), 0o755)
        mac.git("remote", "set-url", "origin", "ssh://nohost.invalid/x.git")
        env = {"PATH": fake + os.pathsep + mac.env["PATH"]}
        started = time.monotonic()
        code, out = run_hook(mac, line, extra_env=env)
        seconds = time.monotonic() - started
        t.expect("a remote that does not answer within 10 seconds ends NOT CHECKED (waited %.1f s)" % seconds,
                 is_nc(code, out) and 9 < seconds < 20, out)
        mac.git("config", "codecheck.enabled", "false")
        started = time.monotonic()
        code, out = run_hook(mac, line, extra_env=env)
        t.expect("with the check off no call is made (%.2f s)" % (time.monotonic() - started),
                 code == 0 and "CODE CHECK IS OFF" in out and time.monotonic() - started < 5, out)
    finally:
        mac.cleanup()
    return t.ok


class _Unauthorized(BaseHTTPRequestHandler):
    def _deny(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="x"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_POST = _deny

    def log_message(self, *args):
        pass


@check("R-05", "cred")
def r05_cred():
    t, mac = Tally(), installed_mac()
    server = None
    try:
        cert, key = os.path.join(mac.tmp, "c.pem"), os.path.join(mac.tmp, "k.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert,
                        "-days", "1", "-subj", "/CN=127.0.0.1"], check=True, capture_output=True)
        server = HTTPServer(("127.0.0.1", 0), _Unauthorized)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        marks = os.path.join(mac.tmp, "marks")
        os.makedirs(marks)
        for name in ("helper", "askpass", "sshaskpass"):
            path = os.path.join(mac.tmp, name + ".sh")
            with open(path, "w") as handle:
                handle.write("#!/bin/sh\necho called >> %s/%s\necho x\n" % (marks, name))
            os.chmod(path, 0o755)
        with open(os.path.join(mac.home, ".gitconfig"), "w") as handle:
            handle.write("[credential]\n\thelper = %s\n[core]\n\taskPass = %s\n[http]\n\tsslVerify = false\n"
                         % (os.path.join(mac.tmp, "helper.sh"), os.path.join(mac.tmp, "askpass.sh")))
        env = {"SSH_ASKPASS": os.path.join(mac.tmp, "sshaskpass.sh")}
        mac.git("remote", "set-url", "origin", "https://127.0.0.1:%d/x.git" % server.server_port)
        sha = new_branch_commit(mac, {"a.py": GOOD})
        line = [push_line(sha, "refs/heads/x")]
        before = ref_state(mac)
        started = time.monotonic()
        code, out = run_hook(mac, line, extra_env=env)
        seconds = time.monotonic() - started
        t.expect("the push ends NOT CHECKED with the reason (%.2f s)" % seconds, is_nc(code, out) and seconds < 10, out)
        t.expect("no credential program was called", not os.listdir(marks), os.listdir(marks))
        t.expect("no local ref and no FETCH_HEAD changed", ref_state(mac) == before)
        # The hook run above stops at the self-signed certificate (the call ignores the user's Git config, so
        # `sslVerify = false` there does nothing). To see the call reach the authentication step, the same
        # call runs in this process with the certificate check off; it must fail without a prompt.
        class _Reader:
            def __getattr__(self, name):
                return getattr(real_reader, name)

            @staticmethod
            def git_env(extra=None):
                return real_reader.git_env(dict(extra or {}, GIT_SSL_NO_VERIFY="1", **env))

        real_reader, _ = launcher.load_reader()
        try:
            launcher.tip_call(_Reader(), "https://127.0.0.1:%d/x.git" % server.server_port)
            reason = "the call answered"
        except launcher.Unavailable as exc:
            reason = str(exc)
        t.expect("the call reaches the authentication step and stops without a prompt",
                 "terminal prompts disabled" in reason or "Authentication failed" in reason or "401" in reason,
                 reason)
        t.expect("still no credential program was called", not os.listdir(marks), os.listdir(marks))
        # the form of commit b802fb3: no `-c` option. The row must see the prompt, or it proves nothing.
        reader, _ = launcher.load_reader()
        genv = reader.git_env({"GIT_ALLOW_PROTOCOL": "https:ssh:file", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes",
                               "HOME": mac.home, **env})
        subprocess.run(["git", "-C", mac.work, "ls-remote", "--symref", "origin", "HEAD"], env=genv,
                       capture_output=True, timeout=30)
        t.expect("without the two -c options a credential program is called (the row can see a prompt)",
                 bool(os.listdir(marks)), os.listdir(marks))
        # ssh: a stand-in records its arguments; BatchMode=yes must be among them
        fake = os.path.join(mac.tmp, "fakebin")
        os.makedirs(fake)
        record = os.path.join(mac.tmp, "ssh-args")
        with open(os.path.join(fake, "ssh"), "w") as handle:
            handle.write("#!/bin/sh\necho \"$@\" > %s\nexit 255\n" % record)
        os.chmod(os.path.join(fake, "ssh"), 0o755)
        mac.git("remote", "set-url", "origin", "ssh://nohost.invalid/x.git")
        run_hook(mac, line, extra_env={"PATH": fake + os.pathsep + mac.env["PATH"]})
        args = open(record).read() if os.path.exists(record) else ""
        t.expect("a stand-in ssh sees `-o BatchMode=yes`", "BatchMode=yes" in args, args)
    finally:
        if server:
            server.shutdown()
        mac.cleanup()
    return t.ok


@check("R-07")
def r07():
    t, mac = Tally(), installed_mac()
    try:
        envs = os.path.join(mac.common, "codecheck", "ruff")
        sha = new_branch_commit(mac, {"a.py": GOOD})
        code, out = run_hook(mac, [push_line(sha, "refs/heads/x")])
        t.expect("a clean Python push goes out with Ruff", code == 0, out)
        with replaced(envs):
            notes = mac.commit({"notes/n.txt": "n\n"}, "notes")
            code, out = run_hook(mac, [push_line(notes, "refs/heads/x", sha)])
            t.expect("a notes-only push goes out with no Ruff available", code == 0, out)
            mac.git("rm", "-q", "a.py")
            deleted = mac.commit({}, "delete the last Python file")
            code, out = run_hook(mac, [push_line(deleted, "refs/heads/x", notes)])
            t.expect("the deletion of the last Python file goes out with no Ruff available", code == 0, out)
        mac.git("rm", "-q", "--ignore-unmatch", "a.py")
        broken = mac.commit({"z.py": BAD}, "breakage elsewhere")
        code, out = run_hook(mac, [push_line(broken, "refs/heads/x", deleted)])
        t.expect("a push with breakage elsewhere is rejected", code != 0 and "z.py" in out, out)
        cblob = mac.git("rev-parse", mac.p0 + ":scripts/codecheck.py")
        obj = loose_object(mac, cblob)
        if t.expect("the checker blob at C is a loose object the row can damage", os.path.exists(obj)):
            with replaced(obj, b"garbage", 0o444):
                code, out = run_hook(mac, [push_line(notes, "refs/heads/x", sha)])
                t.expect("a notes-only push with an unreadable checker at C ends NOT CHECKED", is_nc(code, out), out)
    finally:
        mac.cleanup()
    return t.ok


@check("R-07", "tip")
def r07_tip():
    t, mac = Tally(), installed_mac()
    try:
        envs = os.path.join(mac.common, "codecheck", "ruff")
        notes = new_branch_commit(mac, {"notes/n.txt": "n\n"})
        line = [push_line(notes, "refs/heads/x")]
        landed = land_on_remote(mac)
        code, out = run_hook(mac, line)
        t.expect("a tip call that differs in the ID: NOT CHECKED with the fetch text",
                 is_nc(code, out) and "fetch the default branch first" in out, out)
        mac.git("fetch", "-q", "origin")
        mac.run(["git", "--git-dir", mac.remote, "symbolic-ref", "HEAD", "refs/heads/other"])
        mac.run(["git", "--git-dir", mac.remote, "update-ref", "refs/heads/other", landed])
        code, out = run_hook(mac, line)
        t.expect("a tip call that differs in the name: NOT CHECKED with the fetch text and set-head",
                 is_nc(code, out) and "git remote set-head origin -a" in out, out)
        mac.run(["git", "--git-dir", mac.remote, "symbolic-ref", "HEAD", "refs/heads/main"])
        mac.git("remote", "set-url", "origin", os.path.join(mac.tmp, "gone.git"))
        code, out = run_hook(mac, line)
        t.expect("a tip call that fails: NOT CHECKED with the reason", is_nc(code, out) and "tip call" in out, out)
        mac.git("remote", "set-url", "origin", mac.remote)
        # a default head that holds no checker
        mac.git("checkout", "-q", "main")
        mac.git("reset", "-q", "--hard", "origin/main")
        mac.git("rm", "-q", "scripts/codecheck.py")
        mac.commit({}, "remove the checker")
        pushed = mac.push("origin", "main")
        mac.git("checkout", "-q", "x")
        code, out = run_hook(mac, line)
        t.expect("a checker at C that is missing: NOT CHECKED with the reason",
                 pushed[0] == 0 and is_nc(code, out) and "scripts/codecheck.py" in out, out + pushed[1])
        mac.git("checkout", "-q", "main")
        mac.git("reset", "-q", "--hard", mac.p0)
        mac.git("config", "codecheck.enabled", "false")      # the restore push is not judged by a checkerless C
        mac.git("push", "-q", "--force", "origin", "main")
        mac.git("config", "codecheck.enabled", "true")
        mac.git("fetch", "-q", "origin")
        mac.git("checkout", "-q", "x")
        marker = os.path.join(mac.tmp, "ruff-called")
        with replaced(os.path.join(envs, checker.RUFF_VERSION, "bin", "ruff"),
                      "#!/bin/sh\necho called > %s\nexit 3\n" % marker):
            code, out = run_hook(mac, line)
            t.expect("a notes-only push with a matching tip and a readable checker goes out", code == 0, out)
            t.expect("the log names no Ruff version and Ruff was not called",
                     checker.RUFF_VERSION not in out and not os.path.exists(marker), out)
            py = mac.commit({"a.py": GOOD}, "one Python file")
        with replaced(envs):
            code, out = run_hook(mac, [push_line(py, "refs/heads/x", notes)])
            t.expect("one Python file selected and no Ruff environment: NOT CHECKED naming the install step",
                     is_nc(code, out) and "install" in out, out)
    finally:
        mac.cleanup()
    return t.ok


@check("R-08")
def r08():
    t, mac = Tally(), installed_mac()
    try:
        mac.git("checkout", "-q", "-b", "x")
        mac.commit({"a.py": BAD}, "broken")
        wt = os.path.join(mac.tmp, "wt")
        mac.git("worktree", "add", "-q", "-b", "w", wt, "main")
        mac.run(["git", "-C", wt, "config", "codecheck.enabled", "false"])
        code, out = mac.push("origin", "x")
        t.expect("off in one worktree lets a broken push from another go out with `CODE CHECK IS OFF`",
                 code == 0 and "CODE CHECK IS OFF" in out, out)
        mac.git("config", "codecheck.enabled", "true")
        mac.commit({"b.py": BAD}, "broken again")
        code, out = mac.push("origin", "x")
        t.expect("on rejects it", code != 0 and "BLOCKED" in out, out)
        proc = mac.run(["git", "-c", "codecheck.enabled=false", "push", "origin", "x"], check=False)
        t.expect("`git -c` does not turn it off", proc.returncode != 0)
        mac.git("config", "extensions.worktreeConfig", "true")
        mac.run(["git", "-C", wt, "config", "--worktree", "codecheck.enabled", "false"])
        mac.git("config", "--worktree", "codecheck.enabled", "false")
        code, out = mac.push("origin", "x")
        t.expect("a worktree setting does not turn it off", code != 0, out)
        for value in ("no", "off", "0", "False", "FALSE"):
            mac.git("config", "codecheck.enabled", value)
            code, out = mac.push("origin", "x")
            t.expect("the value %r does not turn it off" % value, code != 0, out)
    finally:
        mac.cleanup()
    return t.ok


@check("R-11", "order")
def r11_order():
    t, mac = Tally(), installed_mac()
    try:
        def listing():
            seen = {}
            root = os.path.join(mac.common, "codecheck")
            for base, dirs, names in os.walk(root):
                dirs[:] = [d for d in dirs if not d.startswith(".tmp-")]
                for n in names:
                    p = os.path.join(base, n)
                    with open(p, "rb") as handle:
                        seen[os.path.relpath(p, root)] = hashlib.sha256(handle.read()).hexdigest()
                for d in dirs:
                    seen[os.path.relpath(os.path.join(base, d), root) + "/"] = ""
            hook = os.path.join(mac.common, "hooks", "pre-push")
            seen["hook"] = "present" if os.path.exists(hook) else "absent"
            return seen

        text = CHECKER_FILE.read_text()
        newer = text.replace('RUFF_VERSION = "%s"' % checker.RUFF_VERSION, 'RUFF_VERSION = "0.17.6"')
        weak = newer.replace('"F821": "print(nope)\\n"', '"F821": "print(1)\\n"', 1)
        t.expect("the fixture checker holds a rule that its planted example does not trigger", weak != newer)
        mac.commit({"scripts/codecheck.py": weak}, "a checker that names Ruff 0.17.6 with a bad planted example")
        pushed = mac.push("origin", "main")
        t.expect("the fixture checker is published", pushed[0] == 0, pushed[1])
        mac.git("fetch", "-q", "origin")
        before = listing()
        code, out = mac.install(check=False)
        t.expect("an install whose self-test fails exits non-zero and names the rule", code != 0 and "F821" in out, out)
        t.expect("the paths and hashes under codecheck/ are the same before and after", listing() == before,
                 (before, listing()))
        t.expect("no directory codecheck/ruff/0.17.6 exists",
                 not os.path.exists(os.path.join(mac.common, "codecheck", "ruff", "0.17.6")))
        mac.commit({"scripts/codecheck.py": newer}, "fix the planted example")
        blocked = mac.push("origin", "main")
        t.expect("until install, a push to the default branch is NOT CHECKED (no Ruff 0.17.6)",
                 blocked[0] != 0 and "NOT CHECKED" in blocked[1], blocked[1])
        mac.git("config", "codecheck.enabled", "false")   # the Owner's switch publishes the fix
        pushed = mac.push("origin", "main")
        mac.git("config", "codecheck.enabled", "true")
        t.expect("the fixed checker is published", pushed[0] == 0, pushed[1])
        mac.git("fetch", "-q", "origin")
        code, out = mac.install(check=False)
        final = os.path.join(mac.common, "codecheck", "ruff", "0.17.6")
        printed = subprocess.run([os.path.join(final, "bin", "ruff"), "--version"], capture_output=True)
        t.expect("an install whose self-test passes leaves codecheck/ruff/VERSION that prints the version",
                 code == 0 and printed.stdout.decode().strip() == "ruff 0.17.6", out)
        inode = os.stat(final).st_ino
        code, out = mac.install(check=False)
        t.expect("a second install runs the self-test and renames nothing (the inode is the same)",
                 code == 0 and os.stat(final).st_ino == inode, out)
    finally:
        mac.cleanup()
    return t.ok


@check("R-11", "install")
def r11_install():
    t, mac = Tally(), installed_mac()
    try:
        common = mac.common
        snap = lambda: {n: open(os.path.join(common, *n.split("/")), "rb").read() for n in  # noqa: E731
                        ("codecheck/run", "codecheck/objects.py", "hooks/pre-push")}
        first = snap()
        mac.install()
        t.expect("a second install with equal files changes nothing", snap() == first)
        # every rename keeps the hook in place
        seen = []
        real = launcher._atomic_write

        def watching(path, data, mode):
            real(path, data, mode)
            seen.append(os.path.exists(os.path.join(common, "hooks", "pre-push")))
        for name in ("codecheck/run", "codecheck/objects.py"):
            os.unlink(os.path.join(common, name))
        launcher._atomic_write = watching
        cwd = os.getcwd()
        try:
            os.chdir(mac.work)
            import io
            ns = launcher.build_parser().parse_args(["install"])
            hook = os.path.join(common, "hooks", "pre-push")
            with open(hook, "a") as handle:
                handle.write("# stale\n")
            launcher.cmd_install(ns, io.StringIO())
        finally:
            launcher._atomic_write = real
            os.chdir(cwd)
        t.expect("the managed hook exists after each rename of an update", seen and all(seen), seen)
        t.expect("a published change of the hook text replaces the managed hook",
                 "# stale" not in open(os.path.join(common, "hooks", "pre-push")).read())
        mac.git("checkout", "-q", "-b", "x")
        sha = mac.commit({"a.py": GOOD}, "py")
        # interruption after the launcher rename: new launcher, old reader copy
        with replaced(os.path.join(common, "codecheck", "objects.py"), READER_FILE.read_bytes() + b"\n# old\n", 0o644):
            code, out = run_hook(mac, [push_line(sha, "refs/heads/x")])
            t.expect("after the first interruption (new launcher, old reader copy) a push ends NOT CHECKED",
                     is_nc(code, out) and os.path.exists(os.path.join(common, "hooks", "pre-push")), out)
        mac.install()
        code, out = run_hook(mac, [push_line(sha, "refs/heads/x")])
        t.expect("after the second interruption (complete pair) and a repeated install the push is judged",
                 code == 0 and "CODE CHECK PASS" in out, out)
        # a published checker that names another Ruff version
        mac.git("checkout", "-q", "main")
        newer = CHECKER_FILE.read_text().replace('RUFF_VERSION = "%s"' % checker.RUFF_VERSION, 'RUFF_VERSION = "0.17.6"')
        mac.commit({"scripts/codecheck.py": newer}, "another Ruff version")
        pushed = mac.push("origin", "main")
        mac.git("checkout", "-q", "-B", "y", "main")
        sha2 = mac.commit({"b.py": GOOD}, "py2")
        code, out = run_hook(mac, [push_line(sha2, "refs/heads/y")])
        t.expect("a published checker that names another Ruff version gives NOT CHECKED until install",
                 pushed[0] == 0 and is_nc(code, out) and "0.17.6" in out, out + pushed[1])
        code, out = mac.install(check=False)
        envs = os.path.join(common, "codecheck", "ruff")
        t.expect("the install builds the new environment next to the old",
                 code == 0 and os.path.isdir(os.path.join(envs, "0.17.6")) and os.path.isdir(
                     os.path.join(envs, checker.RUFF_VERSION)), out)
        code, out = run_hook(mac, [push_line(sha2, "refs/heads/y")])
        t.expect("after the install the push is judged", code == 0, out)
        # a published change of the launcher gives NOT CHECKED until install
        mac.git("checkout", "-q", "main")
        mac.commit({"scripts/codecheck_launch.py": LAUNCHER_FILE.read_text() + "\n# published change\n"}, "launcher")
        mac.push("origin", "main")
        mac.git("checkout", "-q", "-B", "z", "main")
        sha3 = mac.commit({"c.py": GOOD}, "py3")
        code, out = run_hook(mac, [push_line(sha3, "refs/heads/z")])
        t.expect("a published change of the launcher gives NOT CHECKED until install",
                 is_nc(code, out) and "launcher" in out, out)
        # a checker that is published and not yet fetched
        clone = other_clone(mac, "pub")
        mac.run(["git", "-C", clone, "config", "user.email", "t@example.invalid"])
        mac.run(["git", "-C", clone, "config", "user.name", "t"])
        with open(os.path.join(clone, "scripts", "codecheck.py"), "a") as handle:
            handle.write("\n# published later\n")
        mac.run(["git", "-C", clone, "commit", "-q", "-a", "-m", "checker change"])
        mac.run(["git", "-C", clone, "push", "-q", "origin", "main"])
        code, out = run_hook(mac, [push_line(sha3, "refs/heads/z")])
        t.expect("a checker published and not yet fetched gives NOT CHECKED with `fetch the default branch first`",
                 is_nc(code, out) and "fetch the default branch first" in out, out)
    finally:
        mac.cleanup()
    return t.ok


@check("R-13")
def r13():
    t = Tally()
    text = open(os.path.join(str(REPO_ROOT), "README.md"), encoding="utf-8").read()
    start = text.find("## Code check")
    section = text[start:text.find("\n## ", start + 5)] if start >= 0 else ""
    t.expect("README has a `Code check` section", start >= 0)
    for needle in ("Ruff", checker.RUFF_VERSION, "MIT", "install", "codecheck.enabled", "trial", "mandatory"):
        t.expect("the section names %r" % needle, needle in section)
    return t.ok
