# Code check without AI Specification

## Overview

A Ruff check without AI stops a push from the Mac when a pushed commit holds Python code that does not parse or fails when it runs, shows the same verdict on GitHub, and shows Claude its own breakage; the first slice covers this repository only.

The requirements source is `docs/goals/tooltempest-goal-code-check-v1.0.1.md` (the goal). The goal states what each requirement ID asks. This SPEC states how the work meets it. Where the two differ, the goal wins and the session stops (SP-12).

## Goals

- [ ] Mandatory protection: R-01 to R-08, R-11, R-13.
- [ ] Claude feedback and case records: R-09, R-10, R-12.
- [ ] Disposable experiment: E-01 to E-04.

## Owner Decisions

- OD-1: The goal, version 1.0.1, approved by the Owner on 2026-12-11 (header of the goal file).
- OD-2: One checker and one rule list in ToolTempest. In this repository the checker that judges a push is the one that the remote default branch already holds: for a push to the default branch, its previous head; for any other push and for a pull request, its current head. The Mac reads that head from the remote with one read-only call (OD-15). There is no separate version line, and a task never runs its own unpublished checker. Another repository keeps its own `.tooltempest.lock` pin; its connection is a separate task (`docs/adr/0025-one-code-checker-and-rule-list-pinned-from-tooltempest.md`). Source: the Owner's choice (a), 2026-12-15, which replaces the explicit-SHA decision of 2026-12-11.
- OD-3: The end-of-answer check is registered in the Claude Code user settings on the Mac, through a wrapper outside this repository. The wrapper acts only in listed repositories and holds no rules and no check logic. Writing the settings entry is a separate step that the Owner approves. Source: the Owner's answer in the `/spec` interview and the review that the Owner passed to the session, 2026-12-11.
- OD-4: A rule blocks only when its finding means that the code does not parse or fails when it runs. Rules are selected one by one. PLE2514 blocks. F633 blocks by OD-13. F722 and PLE0704 do not. Source: the Owner's two answers in the `/spec` interview, 2026-12-11; the choice (c) of 2026-12-15 moved F633 to OD-13.
- OD-5: Disk writes take no lock of their own. The journal is append-only, repeats drop out at counting, and a torn line is skipped with a visible warning. The Ruff environment is built under a temporary name and renamed once. The launcher, the reader copy, and the hook are each written to a temporary file and renamed. An unfinished install means "not checked". Source: the Owner's answer in the `/spec` interview, 2026-12-11; the install record and the version directories of that answer no longer exist after OD-14.
- OD-6: This task does not install or overwrite `/spec`. The `/verify` source takes the paragraph that only the installed copy holds ("after one observation") in the same change as R-10. Source: the review that the Owner passed to the session, 2026-12-11.
- OD-7: A branch without the workflow file gets no GitHub check until it has the file. A pull request with a merge conflict, and a pull request from a fork that waits for an approval to run, get no `pull_request` run until then. These are accepted limits of R-04. Source: the Owner's choice and answer, 2026-12-11.
- OD-8: A wrapper that cannot start is an accepted limit. The settings command holds no logic. Source: the Owner's choice, 2026-12-11.
- OD-9: The checker of both sprints and its tests are published first, with no workflow file. The workflow is published second, alone, in its own commit. Each publication needs a separate permission of the Owner. There is no third publication. Source: the Owner's choice, 2026-12-11, amended by the choice (d), 2026-12-15.
- OD-10: The wrapper follows the conventions of the user hooks on the Mac: a script in `~/.claude/hooks/`, registered in the user settings by the same path form, its test in `~/.claude/hooks/tests/`, its row in the hooks README, and versioned there. That work is a separate task in that directory, with its own Owner approval. Source: the Owner, 2026-12-11.
- OD-11: F821 and F822 block, although Ruff also reports them on code that runs: a name that the code creates through `globals()`, and, for F821, an undefined name in an annotation. This is an exception to OD-4 for the unknown name of R-01. Source: the Owner's answer, 2026-12-11.
- OD-12: A push that does not pass the Mac hook (the check off, another machine, or a merge on GitHub) can publish a changed or weakened checker. It judges the pushes after it. The push that publishes it is judged by the previous checker, and on GitHub the self-test and the tests of the candidate run for that push (R-11). A weakened rule list is stopped only by those tests and by the Owner's review of the diff; a commit that also changes the expected set of the tests passes its own tests. This is an accepted limit. Source: the Owner's answer, 2026-12-11; the text follows the choice (a) of 2026-12-15, which removed the pin.
- OD-13: F633 blocks, although Ruff also reports it on code that runs: its false block needs the right operand of a right shift on `print` to be an object of a class with a custom `__rrshift__`. This is a second narrow exception to OD-4, like OD-11. Source: the Owner's choice (c), 2026-12-15.
- OD-14: The checker has no installed copy. A launcher (`scripts/codecheck_launch.py`, installed as `codecheck/run`) reads `scripts/codecheck.py` from the verified Git objects of the commit of OD-2 through the ADR-0022 reader, compared by its sha256 constant, and runs those bytes. The Mac keeps only the launcher, a copy of the reader, the hook, and a Ruff environment of the one required version. Source: the Owner's choice (b), 2026-12-15.
- OD-15: The Mac judges a push by the checker commit that GitHub uses: the current tip of the remote default branch. Before the check, the pre-push hook reads that tip from the remote with one read-only call, with no fetch and no change to a local ref. When the tip equals the local copy of the default branch, the check runs. When it differs, the verdict is NOT CHECKED with the text `fetch the default branch first`. When the remote cannot be reached, or the call exceeds a short time limit, the verdict is NOT CHECKED. The call must not prompt for a credential. The window in which the tip changes between the call and the push is a stated limit. A second network step, a retry, or a cache is not part of this decision. Source: the Owner's answer of 2026-12-15 to the escalation on the goal's R-04, which replaced the limit "the Mac reads the default branch as last fetched".

## Tech Stack

- Python, standard library only. The checker is required to run on Python 3.9.6 and on 3.14.5. Not verified for the real checker: only a toy checker ran on both ("Which checker version runs").
- Git, for the read-only call of OD-15 (`git ls-remote`) and for the reads that the checker makes.
- Ruff 0.17.7, installed from PyPI as a package. No Ruff code is copied into the repository. The `METADATA` file of the installed package states `License-Expression: MIT`.
- `scripts/tooling_core/objects.py`, the existing reader of verified Git objects (ADR-0022).
- `scripts/codecheck_launch.py`, the launcher: standard library only, one file, with the sha256 constant of the reader.
- Git hooks, GitHub Actions, and a Claude Code `Stop` hook that lives outside this repository.

## Design

### Components

| Component | Location | Role |
|---|---|---|
| Checker | `scripts/codecheck.py`, one file, listed in `MANIFEST.txt` | Rule list, Ruff version, selection, verdicts, self-test, journal. It imports only the standard library and receives the reader module from the launcher. It reads no file by its own path and holds nothing specific to one AI client. |
| Launcher | `scripts/codecheck_launch.py`, listed in `MANIFEST.txt` | Reads the switch, compares the reader with its constant, makes the one tip call of OD-15 on the Mac, chooses the commit of OD-2, reads the checker from that commit through the reader, runs those bytes, and writes the run line when the checker cannot run. It also holds the `install` command and the text of the hook. |
| Reader | `scripts/tooling_core/objects.py`, existing | Verified Git-object reads (ADR-0022). A test fails when the constant of the launcher differs from the sha256 of this file in the same tree. |
| Installed state | Directory `codecheck/` in the Git common directory | The launcher `run`, the reader copy `objects.py`, the Ruff environment `ruff/VERSION`, journal, counters. All worktrees share it. It is never committed and holds no copy of the checker. |
| Push hook | `pre-push` in the `hooks` directory of the Git common directory | Reads the switch and calls the launcher, which reads the switch too. |
| GitHub workflow | `.github/workflows/code-check.yml` | Chooses the commit of OD-2 and runs the check on GitHub, with a Ruff environment for the judge and one for the candidate. `checks.yml` stays unchanged. |
| Wrapper | `~/.claude/hooks/codecheck-stop.py`, outside this repository (OD-10) | Maps the exit codes of the checker to the `Stop` hook protocol. |
| Case records | `docs/code-check-cases.md` | Missed breakage, false blocks, and decisions on proposals. |
| Tests | `tests/codecheck/` | Test suite and the acceptance script. The suite fails, and does not skip, without Ruff of the version that the checker names. |

### Which checker version runs

The remote default branch is the one that `refs/remotes/origin/HEAD` names on the Mac, and the one that the event names on GitHub. On the Mac, a push is judged only when the tip that the remote reports equals the local copy of that branch (the tip call, below); GitHub reads the clone of its job. The checker commit, C, is a commit of that branch:

- A push to the default branch: the previous head of that ref. On GitHub it is `before` of the event; on the Mac it is the remote object name of the ref in the standard input of `pre-push`.
- Any other push, and a pull request: the current head of the default branch.

A work tree, an index, `HEAD`, and the pushed commits never set C, so a task cannot weaken its own check: it never runs its own unpublished checker. When one push updates several refs, each ref gets its own C. A run prints C and the checked SHA. No version line exists: no `CODECHECK_PIN`, no record, and no rule on the publication of a pin. The command `changed` (R-09) is not a push: it takes the head of the default branch as last fetched and makes no network call.

The tip call on the Mac (OD-15). With the check on, the launcher makes one call for each run of the pre-push hook, before it chooses C: `git ls-remote origin` with the full name of the default branch, the one that `refs/remotes/origin/HEAD` names. It compares the commit ID in the answer with the local copy of that branch, `refs/remotes/origin/` and the branch name, and then:

- Equal: the run goes on and chooses C by the rule above.
- Different: NOT CHECKED, with the text `fetch the default branch first`. The run reads no object of C.
- No answer: the call fails, runs out of time (10 seconds), would need a credential that Git cannot supply without a prompt, or prints no line for the branch. NOT CHECKED, with the reason.

The form of the call, decided here as the smallest that fits the rules of `git_env` in `scripts/tooling_core/objects.py` (ADR-0022): the launcher runs `git_env` of the reader copy that it has already compared with its constant, and changes two environment values and adds one argument for this one call. `GIT_ALLOW_PROTOCOL` is `https:ssh:file` instead of `none`, because `none` refuses every transport; `GIT_SSH_COMMAND` is `ssh -o BatchMode=yes`, so that ssh never asks; the argument is `-c protocol.ext.allow=never`, as `fetch_commit` passes it, because `git_env` does not set it. `GIT_NO_LAZY_FETCH=1` and `GIT_TERMINAL_PROMPT=0` stay as `git_env` sets them, and there is no fetch, no write to a ref, no `FETCH_HEAD`, no retry, and no cache. The ssh setting replaces `core.sshCommand` for this call, so a remote that needs that setting gives NOT CHECKED.

Why the call does not break ADR-0022, in the author's reading of its points 2 and 4 (the Owner's answer gave the reason; ADR-0022 does not state it): its point 2 keeps the verifier away from the network, and its point 4 forbids a fetch and a write by a gate. The call is made outside the reader. It only compares a commit ID and never reads pinned content from the network; the checker, and the blobs that it compares the launcher and the reader with, are still read from local verified objects with no fetch, and a mismatch stops the run before any object of C is read.

Probe of 2026-12-15 (`~/Dev/_scratch/code-check-20261211/probe-b-evidence/tip-evidence.txt`, script `tip-probe.py`; the real reader; the probe did not record its Git version, and `git --version` read afterwards on the same Mac printed 2.44.0, so the version of the probe run is not verified): with the default `git_env`, the call failed with `transport 'https' not allowed`. With the values above it returned the tip of `refs/heads/main` of the real remote of this repository in 0.81 seconds, equal to the local copy. `git for-each-ref` was the same before and after, and `FETCH_HEAD` kept its date. A remote path that does not exist, a refused ssh port, a hanging ssh stand-in under a limit of 2 seconds, and an `ext::` remote each gave a non-zero result or a time-out; the probe ran with no terminal, so it does not show that no prompt appears. Not verified: ssh with a key or a passphrase, an https credential helper that opens a window (only the time limit stops it), and a remote that answers slowly.

How the checker runs. The launcher reads `scripts/codecheck.py` from C through the reader (ADR-0022: no fetch, each object rehashed, a missing or damaged object gives NOT CHECKED) and runs those bytes. It registers the module in `sys.modules` before it runs them, because a module with dataclasses and string annotations fails otherwise. It passes the reader module, the directory of the Ruff environments, and the sha256 of its own file and of the reader. The checker is one file; a helper module would need a loader in the launcher and a new install, and none is planned. The first thing the checker does is compare the two hashes with the blobs `scripts/codecheck_launch.py` and `scripts/tooling_core/objects.py` at C, and the Ruff version of the environment with its own constant. A difference gives NOT CHECKED and names the install step.

Probe of 2026-12-15 (kept outside the repository, `~/Dev/_scratch/code-check-20261211/probe-b-evidence/evidence.txt`): a toy checker with a dataclass and `from __future__ import annotations`, stored in a Git commit, was run from bytes read through the real `scripts/tooling_core/objects.py` by a probe launcher. Its self-test with Ruff 0.17.7 passed on Python 3.9.6 and 3.14.5. A changed byte of the reader, an unknown commit, a commit without the checker, a corrupted blob, and a checker that names another Ruff version each gave NOT CHECKED, exit 2. A replace ref and an inherited `GIT_DIR` did not change the result. Without the registration in `sys.modules`, the import failed with an `AttributeError`. The real checker, the real launcher, and Python 3.9.6 with the real Ruff run are not written: not verified.

On the Mac, the install step. The Owner runs `python3 scripts/codecheck_launch.py install` in the main checkout, after the checkout holds the published head of the default branch. The step:

1. Requires that the running launcher and the work-tree reader equal, byte for byte, the blobs at the head of the default branch as last fetched, and that the reader matches the constant of the launcher. Otherwise it stops and names the files.
2. Reads the Ruff version that the checker at that head names, builds a Ruff environment of that version under a temporary name in `codecheck/ruff/`, and renames it once to `codecheck/ruff/VERSION`. An existing directory of that name is used only when it prints the version; otherwise the step stops and names it. It then runs the self-test of that checker with that environment. A failure writes nothing more.
3. Writes the launcher `codecheck/run`, the reader copy `codecheck/objects.py`, and the `pre-push` hook, each to a temporary file and one rename. When one of them exists and differs from the published text, the step stops before it writes anything, and names the files that the Owner removes. No push is checked between that removal and the next install.

On the Mac, each run. The hook calls `codecheck/run`. The launcher reads the switch (R-08), compares `codecheck/objects.py` with its constant and loads it, makes the tip call, chooses C, reads the checker at C, and runs it as above. A previous head that the repository does not hold gives NOT CHECKED and prints `git fetch`.

On GitHub:

1. The job checks out the pushed commit with full history, takes the name of the default branch from the event, and chooses C by the rule above with a few lines of shell.
2. It writes the launcher and the reader of C to a directory of the runner with `git show`, and runs that launcher, which compares the reader with its constant as on the Mac. It installs the Ruff version that the checker at C names into an environment of its own (the judge), runs the check, and prints C, the checked SHA, and the Ruff version.
3. When the checked commits change the checker, the launcher, the reader, their tests, or the workflow file, a second step runs the self-test and the tests of the candidate: the tree of the checked head in a directory of its own, with the Ruff version that its checker names in a second environment. It prints the SHA and the Ruff version of each step, and adds to the verdict of step 2 (R-11).

Limits, each shown by the acceptance row or the open question that names it:

- The first publication has no previous checker. The push that publishes it is not checked: on the Mac no hook exists yet, because install needs a published checker; on GitHub no workflow exists on the default branch yet. A run that finds no checker at C ends NOT CHECKED with that reason. This includes a push that creates the default branch (no previous head) and a workflow that a branch carries before the first publication.
- The workflow is published after the install, so the Mac hook judges that push.
- The tip of the default branch can change between the tip call and the push, and between the call and the read of GitHub. The Mac then judges by a checker that is no longer the tip, and a push to another branch can be judged by two checkers on the two sides; the verdicts can differ when the checker changed in between. No retry, lock, or second call closes this window; it is a stated limit.
- A published checker takes effect on the Mac with the fetch that the tip call requires, with no install and no self-test on the Mac. Its self-test ran in the GitHub run that published it (the candidate step of R-11) and, for the checker that the install found, at the install. A record of "self-test passed for C" would be a new mechanism and is not designed.
- The tip call is the only network call of the push check. A remote that cannot be reached, or does not answer in 10 seconds, gives NOT CHECKED, so a push from the Mac waits at most that time longer.
- A published checker that needs another launcher, reader, or Ruff version gives NOT CHECKED on the Mac until the Owner runs the install step.
- Another repository keeps its own `.tooltempest.lock` pin. This SPEC does not design how it gets the checker.

### Selection

- A Python file is a tree entry with mode 100644 or 100755 whose path ends in `.py` or `.pyi`. The check does not read symlinks, submodules, notebooks, or files with other names.
- Commits, by one rule on the Mac and on GitHub, for each pushed ref. For a push to the default branch: the commits reachable from the new head and not from the previous head. For any other ref: the commits reachable from the new head, and reachable neither from the previous head nor from the default branch. For a push to the default branch, a previous head that the repository does not hold, and a default branch that is new, give NOT CHECKED (R-05). For any other ref, a previous head that does not exist (a new branch), or that the repository does not hold, excludes nothing. A deleted ref has no commits.
- When `refs/remotes/origin/HEAD` is unset, the default branch excludes nothing, and a run that has something to check returns NOT CHECKED and prints `git remote set-head origin -a`.
- Files of a commit: the files that it adds or changes against its first parent, a merge commit included, with rename detection off, so that a renamed file counts as added. For a root commit, every file.
- Each Git call of the check runs in the environment that `git_env` of `scripts/tooling_core/objects.py` builds: inherited `GIT_*` variables cleared, replace refs off, no network protocol; the tip call is the one exception, with its own two values and one argument ("Which checker version runs"). The commit list comes from `git rev-list`. The checker reads the commits, trees, and blobs of the selection through the verified object reader that the launcher passes in, which rehashes each object. Content is the blob of that commit, with no filter and no text conversion.
- A selection is complete only when each of its Git commands exits 0 and each of its objects is read and verified. An incomplete selection, or a shallow history, gives NOT CHECKED, never an empty selection.

### Ruff invocation

The checker starts one Ruff process for each file and passes the content on standard input, with `--isolated --ignore-noqa --no-cache --target-version py314 --output-format json`, `--select` with the blocking list, and `--stdin-filename` with the path. Each diagnostic in the output is a finding, a syntax error included (Ruff 0.17.7 reports it with the code `invalid-syntax`); E902 is the exception, means that a file could not be read, and gives NOT CHECKED.

The target is Python 3.14, the version that `.github/workflows/checks.yml` pins and that `python3 --version` shows on the Mac. The check does not test compatibility with an older Python.

### Blocking rules

| Finding means | Rules |
|---|---|
| The code does not parse | Any syntax error that Ruff reports, F701, F702, F704, F706, F707, PLE0115, PLE0117, PLE0118, PLE1142, PLE1700, PLE2514 |
| The code fails when it runs | F633, F821, F822, F823, PLE0100, PLE0241, PLE0302, PLE0303, PLE0304, PLE0305, PLE0308, PLE0309, PLE0643, PLE1132, PLE1300, PLE1307, PLE1507 |

A rule is in the table when Ruff 0.17.7 reports it on an example that Python 3.14.5 fails to compile or that raises when it runs (a rule about `__all__` raises at a star import). Six rules are not in the table, because Ruff reports them on code that runs (OD-4): PLE0237 (an assignment outside `__slots__` in a class with its own `__setattr__`), PLE0604 (`__all__ = [a.__name__]`), PLE0605 (`__all__ = sorted(['a'])`), PLE0101 (a `return 1` only in an `if False` branch of `__init__`), PLE0307 (a `__str__` that returns bytes, overridden later in the same class body by `lambda self: 'x'`), and PLE1520 (a module function decorated with `@singledispatchmethod`, called as `f.__get__(object(), object)(1)`). The last three come from pass 2 of the design review; the author reproduced each on 2026-12-15 (Ruff 0.17.7 reports it; `python3 -I` on Python 3.14.5 runs the example with no exception; files in `~/Dev/_scratch/code-check-20261211/probe-b-evidence/f3`). F821 and F822 are in the table by OD-11, and F633 by OD-13. Only these nine rules were probed for variants of their findings. Each other rule had one example: whether Ruff reports it on code that runs is not verified. A false block is recorded under R-12, and the Owner decides on the rule. The probe is the observation of the author, kept outside the repository: not verified until the test suite holds the examples. The self-test (R-11) repeats the Ruff part for each blocking rule, and the test suite repeats the Python part and holds the six working examples.

## Detailed Requirements

### Functional Requirements

1. R-01: The checker holds one list, the table of "Blocking rules", and the Ruff version. A finding outside the list does not block.
2. R-02: The push check checks each commit of each pushed ref as "Selection" states. It reads neither the work tree nor the index.
3. R-03: With the check on, the hook exits non-zero when a selected file has a finding, and prints the run ID, commit, file, line, and rule. Each hook run prints a run ID (the date and a random token) and appends one line to `codecheck/runs.jsonl`: run ID, date, verdict, number of files, seconds; the launcher writes it when the checker cannot run. These lines are the trial records of the goal. BLOCKED stays a raw verdict. A BLOCKED line is a confirmed finding, unless a case row of kind false block (R-12) starts with its run ID; then it is a false block. A NOT CHECKED line is a failure. The command `trial` prints the three counts from `runs.jsonl` and the case file. The install step stops without a change, and prints the reason and the line to add, in two cases: `core.hooksPath` is set at any level (Git then runs hooks from another directory, which `git rev-parse --git-path hooks` shows), or a `pre-push` hook exists that the step did not write. When the installed hook is later missing, changed, or bypassed by `core.hooksPath`, `changed` returns NOT CHECKED. Connecting a repository that has either case is its own task.
4. R-04: The workflow runs on a push to any branch and on each pull request, with read-only permissions. It takes the previous and the new head of a push, and the base and the head of a pull request, from the event. It chooses C as "Which checker version runs" states, computes the commits with Git from full history, and does not use the commit list of the event. For a push it applies the rule of "Selection"; for a pull request it checks the commits of the head that the base does not contain. It runs the launcher and the checker of C and prints C and the checked SHA. It is not a required check, and this task changes no repository setting. Limits: OD-7, OD-12, and the limits of "Which checker version runs", among them the first publication and the window in which the tip changes between the tip call and the push.
5. R-05: The verdicts are PASS (exit 0), BLOCKED (exit 1), and NOT CHECKED (exit 2). These cases give NOT CHECKED: the tip of the remote default branch differs from the local copy (the text is `fetch the default branch first`); the tip call fails, runs out of time, or finds no line for the branch (OD-15); C cannot be chosen or read (the default branch is unknown, or, for a push to the default branch, the previous head is not in the repository or the branch is new), or C holds no checker (the first publication); a reader copy that differs from the constant of the launcher (the checker does not start); an installed launcher or reader copy that differs from the blob at C; no Ruff environment of the version that the checker at C names, or one that prints another version; an incomplete selection; a Ruff exit code other than 0 or 1; unreadable Ruff output; E902; a number of files with a Ruff result that differs from the number selected; and any exception while the launcher loads or runs the checker. With a complete and empty selection the verdict is PASS and Ruff is not needed. The checker of C proves that a selection is empty, so a checker that cannot be read gives NOT CHECKED also for a push of notes only. A push goes out only on PASS, or with the check off.
6. R-06: The flags of "Ruff invocation" make Ruff ignore suppression comments and local configuration files.
7. R-07: A push whose commits add or change no Python file passes, a deletion included, with a tip call that equals the local copy, a readable checker at C, and no Ruff available. A deletion together with breakage in another file is blocked.
8. R-08: `git config codecheck.enabled false` turns the check off for all worktrees of the repository, and `git config codecheck.enabled true` turns it on. Only the value `false` turns it off. The hook and the launcher read the switch only from the configuration file of the Git common directory, so a worktree setting, a global setting, or `git -c` does not turn the check off. Each reads it before any other step, the tip call included, so a damaged install does not keep the check on and an off check makes no network call. With the check off, the hook prints `CODE CHECK IS OFF` and lets the push go. The switch also stops the end-of-answer check: the Owner sees a message that the check is off, and a `/verify` run reports SKIP. GitHub does not read the switch. The universal rules get rule WR-25. In a repository where the check is installed, an agent MUST NOT change `codecheck.enabled`, run the install step, edit the installed state or the hook, or push past the hook; only the Owner does these. An agent MUST NOT report work that changed Python files as done while `codecheck/run changed` reports breakage or gives no result; with the check off, the report says so. A blocking rule is added or removed only by the Owner's decision, and an agent records a missed breakage or a false block (R-12).
9. R-09: The command `changed` checks the work of the current task. The task base is the merge base of `HEAD` and the remote default branch.
10. R-10: `skills/verify/SKILL.md` holds no `--fix`, keeps the instruction to fix your own errors by hand, takes the paragraph of OD-6, and gets a step that runs `changed` when `codecheck/run` exists in the Git common directory. The step reports exit 0 and 4 as PASS, 1 and 3 as FAIL, and 2, a missing entry point, or a check that is off as SKIP. Where `codecheck/run` exists and the project holds no Ruff configuration of its own, the step replaces the existing `ruff check .` line. A project holds its own configuration when a tracked file is named `ruff.toml` or `.ruff.toml`, or a tracked `pyproject.toml` has a line that matches `^[[:space:]]*\[tool\.ruff(\]|\.)` under `grep -E`, which accepts an indented `[tool.ruff.lint]` and refuses `[tool.ruff_extra]`. The skill holds that pattern on one line.
11. R-11: The command `selftest` requires that each blocking rule blocks its planted example under its own code, that a syntax error, a suppression comment, and a local configuration file are blocked, and that a clean example, a style-only example, and the six working examples of "Blocking rules" pass. The expected set of blocking codes is a literal in a file of `tests/codecheck/`, and a test compares it with the list of the checker, so a rule dropped from the checker fails that test. The install step runs the self-test of the checker at the head of the default branch with the Ruff environment of that checker's version, and a failure leaves the installed state unchanged. A checker that is published later takes effect on the Mac after the fetch that the tip call requires; its self-test ran in the GitHub run that published it, not on the Mac. The GitHub job runs the candidate step of "Which checker version runs" with its own Ruff environment, so the version of the judge never decides the result of the candidate. That step adds to the verdict of the checker of C and does not replace it. The self-test runs neither at a push from the Mac nor in a GitHub run of other changes.
12. R-12: `docs/code-check-cases.md` holds a table with the columns Case, Date, Kind (missed breakage or false block), Cause (a rule code, "no rule", "launch or selection failure", or "unknown so far"), Owner decision, and Reason. The Case cell of a false-block row starts with the run ID of the BLOCKED line (R-03). Claude writes the rows. A second table in the same file records each decision on a proposal and its reason. The file stays when the experiment is removed. It holds no personal data and no information about private repositories.
13. R-13: `README.md` gets a section that names Ruff, the version 0.17.7, the MIT license, the install, run, and switch commands, and that the check is mandatory.
14. E-01: The journal `codecheck/journal.jsonl` holds the rule, file, line, and commit ID. The commit ID is the merge base of the checked commit or work tree with the remote default branch, so a finding at the end of an answer and the same finding at the push are one case. A case is one distinct combination of the four fields. The push check and `changed` write the journal; GitHub writes none. A journal failure prints a warning and does not change the exit code. Limits: two branches from one base that hold the same rule on the same line of a file count once, and a finding that an edit moves to another line counts again, so a proposal can come from fewer than three mistakes.
15. E-02: When one rule has three different cases and no proposal mark, `changed` prints `PROPOSAL DUE` with the rule and the cases and writes the mark. Claude then writes the Owner, in Russian, in its answer, a proposed requirement for code or a proposed skill instruction that would prevent the mistake. The Owner answers "accept" or "reject", and Claude records the answer (R-12). Limit: a session that ends between the mark and Claude's answer loses that proposal; the cases stay in the journal. Keeping the proposal until a delivery is confirmed would need a new mechanism and is not designed.
16. E-03: The `PROPOSAL DUE` text states that the effect of a rule is unknown without a comparison with and without it. Claude's proposal and reports say "unknown", not that the rule helped.
17. E-04: `changed` also runs Ruff with `--select SIM` on the changed files and reports hints only on lines that differ from the task base. It shows a hint only when its case is new in the journal. Hints go to the same journal and count for E-02. It writes no source file, and hints do not enter the verdict. Claude may simplify only code that it wrote in this task.

Details of R-09:

- `changed` checks the work-tree content of the Python files that differ from the task base (committed, staged, unstaged, and untracked files that Git does not ignore), and, by the file rules of "Selection", the task commits: those that `HEAD` holds and the remote default branch does not hold.
- A work-tree finding is old only when the base version of the file has a finding of the same rule on the line that the diff maps to its line, which is possible only for an unchanged line. Every other finding is new, a copy of an old broken line included. For a renamed file, the base version is the file that Git's rename detection names.
- A finding that the base version already holds, in a file that the task changed, gives "ask the Owner": Claude does not fix it, and the push check blocks that file.
- Breakage that a task commit holds and the work tree no longer holds gives the result "ask the Owner". Claude does not rewrite commits without the Owner's yes.
- With `--session` and a key, the checker keeps for the key the content hash of the checked work-tree files and a count. A run with breakage whose hash differs from the stored one adds one to the count; a run with the same hash is a repeat of the same result and adds nothing. The fourth counted run gives "ask the Owner". A run without breakage resets the count.
- Exit codes of `changed`: 0 nothing to report, 1 new breakage, 2 not checked, 3 ask the Owner, 4 no breakage but a new hint or a due proposal. With the check off, it prints `CODE CHECK IS OFF` as its first line and exits 0. When the journal or the proposal file cannot be written, it prints a line that starts with `WARNING:` and does not exit 4.

Behavior of the wrapper. The task of OD-10 builds it; this SPEC states what it does:

- It is registered under `Stop` as `$HOME/.claude/hooks/codecheck-stop.py`, with a time limit. It keeps its state and logs its errors under `~/.claude/state/hooks/`. It holds the list of the connected Git common directories. In any other directory it exits 0 and prints nothing.
- It identifies the repository from `cwd` in the hook input, or from its own working directory when the input cannot be read. In a listed repository it runs `codecheck/run changed` with `session_id` of the input, or `unknown`, as the `--session` key, under a time limit of its own that is shorter than the time limit of the hook.
- It exits 0 on each outcome that it handles and answers with JSON on standard output: `decision` `block` with `reason` to block, `hookSpecificOutput` with `hookEventName` set to `Stop` and `additionalContext` to continue without an error, `systemMessage` to tell the Owner. It does not use exit code 2: for `Stop`, Claude Code treats exit 2 with blank standard output and `No such file` or `can't open` in standard error as a non-blocking error (https://code.claude.com/docs/en/hooks, read on 2026-12-11). The form of `hookSpecificOutput` for `Stop` was read on the same page on 2026-12-15 through a fetch tool that returns a model summary, not the page text: not verified until the task of OD-10 runs it.
- Checker exit 0: it allows the stop. When the first output line is `CODE CHECK IS OFF`, it shows the output to the Owner as the check being off. Any other output of an exit 0, a `WARNING:` line included, it shows as a warning and does not read as the check being off.
- Checker exit 1: it blocks and passes the checker output, with the instruction to fix only the listed lines by hand, run the check again, and not report completion before a clean result.
- Checker exit 2 or 3: it blocks once, with the instruction to state "not checked" (2) or to ask the Owner (3). When Claude stops again with the same result, it allows the stop and shows the result to the Owner.
- Checker exit 4: it continues the turn once with the text.
- A fault in a listed repository (missing entry point, crash, time limit, unreadable output) counts as checker exit 2, and so does an error inside the wrapper, except when Git shows that the directory is in no listed repository. The wrapper keeps the last result that it blocked for each session; a lost value blocks once more.
- Other `Stop` handlers: matching hooks run in parallel. The wrapper decides from its own result and its own stored value, not from `stop_hook_active`, which a continuation that another handler caused can also set. A stop after such a continuation runs the check again, and an unchanged work tree is a repeat that adds nothing to the count of the `--session` key (details of R-09).
- Limits: a wrapper that cannot start gives a hook error that does not block (OD-8). The supported mode is an interactive Claude Code session. Read only as a summary of the same page, not verified: a turn that returns structured output is not continued, Claude Code ends a turn after eight continuations in a row without a tool call, and `onFailure` has no effect on `Stop`.

### Non-Functional Requirements

No requirement here has its own ID. These limits apply to the IDs above.

- The push check makes one read-only network call, the tip call of OD-15, with a limit of 10 seconds, and downloads nothing. The end-of-answer check makes no network call. Only the install step and the GitHub job download Ruff.
- The protection must cost almost nothing (goal): the push check prints the seconds that it took, the tip call included (0.81 seconds in the probe of "Which checker version runs").

## UI/UX Specification

The Owner has six actions:

1. Permit each publication: the checker of both sprints, then the workflow (OD-9).
2. Run `python3 scripts/codecheck_launch.py install` in the main checkout after the first publication, and again after a publication that changes the launcher, the reader, or the Ruff version that the checker names.
3. Turn the check off or on with one `git config` command (R-08).
4. Answer "accept" or "reject" to a proposal.
5. Approve the wrapper task and the settings entry.
6. Fetch the default branch when a push ends NOT CHECKED with `fetch the default branch first`, and push again.

Program output is in English. Claude writes proposals and questions to the Owner in Russian.

## API Design

| Command | Caller | Result |
|---|---|---|
| `python3 scripts/codecheck_launch.py install` | The Owner | Installs the Ruff environment, the launcher, the reader copy, and the hook, as "Which checker version runs" states; exit 0, or non-zero with the reason |
| `codecheck/run pre-push` with the arguments and standard input of Git | Push hook | Makes the tip call, then exit 0, 1, or 2 (R-05) |
| `codecheck/run changed`, optionally with `--session` and a key | Wrapper, `/verify`, and agents | Exit 0 to 4 (details of R-09) |
| `codecheck/run trial` | The Owner | Counts of confirmed findings, false blocks, and NOT CHECKED runs (R-03); exit 0 |
| `python3 codecheck_launch.py ci`, run in the directory of the runner where the job wrote the launcher of C with `git show` (not the copy in the work tree) | GitHub workflow | Exit 0, 1, or 2; no tip call |
| `python3 scripts/codecheck.py tree` | First run, tests, and acceptance | Checks each tracked Python file of `HEAD` with the work-tree checker and reader; exit 0, 1, or 2. A direct run judges no push |
| `python3 scripts/codecheck.py selftest` | Install step, GitHub candidate step, and tests | Exit 0, or non-zero |

## Data Model

| File or key | Content | Writes |
|---|---|---|
| `codecheck/run`, `codecheck/objects.py`, and the `pre-push` hook | Launcher, reader copy, hook | Install only; each to a temporary file, then rename |
| `codecheck/ruff/VERSION` | A Ruff environment of that one version | Built under a temporary name, then one rename; no later step changes or deletes it |
| `codecheck/journal.jsonl` | Rule, file, line, commit ID | One line for each append |
| `codecheck/proposals.jsonl` | Rule and date of a printed proposal | One line for each append |
| `codecheck/runs.jsonl` | Run ID, date, verdict, number of files, seconds | One line for each append |
| `codecheck/attempts/` | For each session key: content hash and count | Temporary file, then rename |
| `codecheck.enabled` in the repository configuration | The switch | Git writes it |
| `docs/code-check-cases.md` | Case and decision rows (R-12) | Claude edits it in its own worktree; Git merges concurrent rows |

Two runs at the same time and a run that stops mid-write (OD-5):

- Appends: readers drop repeated journal cases, skip a torn line, and print a warning. No append changes a verdict. Two sessions that run at the same moment can print one proposal twice.
- A run reads the checker from Git objects and uses the installed files as they are when it starts. An install writes each file by one rename, so a run during an install sees a whole old or a whole new file. A new launcher with an old reader copy, or the reverse, ends NOT CHECKED, never PASS: the launcher compares the reader with its constant, and the checker compares both with the blobs at C.
- Two installs at once build two temporary environments. The first rename wins; the second finds the directory and uses it when it prints the version, and otherwise stops and names it. The other files are renamed in turn, and the last rename wins with equal content.
- An install that stops before the rename of the environment leaves the previous state in force and a temporary directory behind. A first install that stops early leaves no hook: the push is not checked, the step exits non-zero, and `changed` returns NOT CHECKED.
- Limit: nothing deletes old Ruff environments or temporary directories; each install of a new Ruff version adds one environment to the disk.
- A lost attempt counter restarts at zero.
- The tip call writes nothing locally (no ref, no `FETCH_HEAD`, no state file). Two runs at once make two calls; a run that stops during the call leaves nothing behind.

## Security Considerations

- The wrapper runs entry points only in the Git common directories of its list, so a cloned or unpacked repository does not run through it.
- The checker passes file content on standard input and paths as arguments, through no shell.
- The switch and rule WR-25 are a prohibition and visibility, not a lock: whoever can write the Git directory can change the installed state. GitHub checks independently of the Mac.
- What runs before verification, and what stays unverified (ADR-0022 covers accidental staleness and damage, not an attacker). The checker is never trusted by its path: it is read from C and rehashed. The reader copy is compared with the constant of the launcher before it runs, on the Mac at each run, and on GitHub after `git show` of C. The launcher is trusted as an installed file: the install step compares it with the published text, and the checker compares its reported hash with the blob at C after it starts; a launcher that was altered to report the published hash falsely, or to skip the check, is outside that threat model. The hook text is compared at install only. The Ruff environment is checked by the version that it prints, and by the self-test of the install; not verified: that the package from PyPI is the genuine Ruff (pip over TLS, no hash pin; a pin for each platform would be a new mechanism), and that the environment stays unchanged after the install. Python, Git, and the Ruff binary are not verified. On GitHub the launcher and the reader come from the clone of the job.
- The tip call goes to `origin`, the remote that the Owner configured, over `https`, `ssh`, or `file` only; `ext` is refused. It prompts for nothing, reads one commit ID, and decides only whether the run starts. A remote that reports a false tip equal to the local copy is the same trust as the remote of the push; the bytes of C still come from local verified objects.
- ADR-0022 point 5 asks for an install receipt before a pinned executable runs. This design has none for the launcher and the reader copy: the install step compares them with the published text, and the checker compares them with the blobs at C on each run. ADR-0025 names this departure.
- GitHub takes the workflow file from the pushed ref, so a branch that edits the job changes its own GitHub check, and a push that edits it decides how its own job starts. An unedited job and the Mac choose C from the default branch, never from the pushed commits.
- The GitHub job runs code of the pushed commit only in the candidate step, for the self-test and the tests of R-11, with read-only permissions.
- The repository is public. The journal and the installed state stay in the Git directory.

## Acceptance

Each `acceptance.py` command creates a disposable repository with a disposable bare remote and exercises the function that its row names. The remote is the fixture P0 and stands for the first published version: its default branch holds a commit with the launcher, the reader, and the checker under test, copied from the work tree, and the install step runs against it. A row that needs a changed checker pushes a second published commit to that remote. Someone other than the implementer runs the rows and sets the marks. A milestone item is checked off when the rows of its requirements pass.

Until the workflow is published, these rows stay partly covered, because the script runs the workflow's shell lines and the `ci` command of the launcher locally and sees no GitHub event: R-04 (the GitHub half), R-08 (GitHub red with the check off), and R-11 (the candidate step and Ruff on a runner). R-09 and E-04 stay partly covered until the task of OD-10 and the replacement of the installed `/verify`. After the second publication the Owner reads the live runs, and each live push uses a branch name that no earlier push used, so that a repeated sample raises its own event.

The goal's mark on the findings of the first run has no requirement ID: `python3 scripts/codecheck.py tree` is required to exit 0 on this repository, and the same person sets that mark. NOT VERIFIED until the command has run on the finished checker. The check ignores suppression comments (R-06), so no comment makes it pass. The Owner accepts the experiment E-01 to E-04 separately.

| Requirement | Check command | Expected result |
|---|---|---|
| R-01 | `python3 -B tests/codecheck/acceptance.py R-01` | Exit 0: each blocking rule and a syntax error stop a push, each under its own code; clean, style-only, and the six working examples go out; an F633 example with a custom `__rrshift__` is blocked (OD-13); the output prints the list and the Ruff version |
| R-02 | `python3 -B tests/codecheck/acceptance.py R-02` | Exit 0: breakage in an intermediate commit, in a second branch, and in a file that a merge takes from its second parent is rejected; edits on disk do not change the verdict |
| R-03 | `python3 -B tests/codecheck/acceptance.py R-03` | Exit 0: the rejection names run ID, commit, file, line, and rule; the remote ref does not move; each run adds a line with run ID, date, verdict, files, and seconds; `trial` counts one confirmed finding, one false block (a case row that starts with its run ID), and one NOT CHECKED run from a set of planted lines; the install step stops with `core.hooksPath` set and with a foreign hook; `changed` reports NOT CHECKED when the hook is gone |
| R-04 | `python3 -B tests/codecheck/acceptance.py R-04`, then, after the second publication and each push with the Owner's permission, the Owner pushes a clean and a broken test branch, each under a new name, opens a pull request from the broken one, and reads the GitHub checks | Script exit 0: the Mac entry point, with a tip that equals the local copy, and the GitHub entry point choose the same C and select the same commits for a push to the default branch (C is the previous head), for another branch (C is the default head), for two refs in one push, and for a pull request; one push that publishes a changed checker together with Python files is judged by the previous checker on both, and the printed C is the previous head; the GitHub entry point prints C and the checked SHA; a default branch without a checker ends NOT CHECKED. GitHub shows green for the clean branch, and red for the broken branch and its pull request; each job log names C and the checked SHA |
| R-05 | `python3 -B tests/codecheck/acceptance.py R-05` | Exit 0: no Ruff, another version, a Ruff crash, a missing selected blob, a shallow history, a missing or damaged object at C, no checker at C, a previous head of a push to the default branch that the Mac does not hold, a missing Ruff environment, and an environment that prints another version each reject the push as NOT CHECKED, with no fetch and no change to a local ref (the one network call is the read-only tip call); a changed byte in the reader copy ends NOT CHECKED and the checker prints no first line that names C, because it never starts; a launcher and a reader copy changed together, and a stale launcher, end NOT CHECKED by the comparison of the checker; an inherited `GIT_DIR` that names another repository does not change the verdict; a notes-only push goes out without Ruff |
| R-05, tip call (OD-15) | `python3 -B tests/codecheck/acceptance.py R-05 tip` | Exit 0: after a second commit lands on the remote default branch that the local copy has not fetched, a push of a clean commit ends NOT CHECKED with `fetch the default branch first`, no object of C is read, and no local ref and no `FETCH_HEAD` changes; after the fetch the same push goes out; a remote whose path is gone, and a remote that does not answer within the 10 seconds (a stand-in `ssh` on the path that sleeps; the row waits for the limit), each end NOT CHECKED with the reason; with the check off, no call is made. Not covered by the row: an ssh key or passphrase, a credential helper that opens a window, a slow remote |
| R-06 | `python3 -B tests/codecheck/acceptance.py R-06` | Exit 0: breakage with a suppression comment and breakage with a local configuration are each rejected |
| R-07 | `python3 -B tests/codecheck/acceptance.py R-07` | Exit 0: a notes-only push and the deletion of the last Python file go out, with no Ruff available; a deletion with breakage elsewhere is rejected; a notes-only push with an unreadable checker at C ends NOT CHECKED |
| R-08 | `python3 -B tests/codecheck/acceptance.py R-08`, then, after the second publication, the Owner turns the check off, pushes the broken test branch under a new name, reads the GitHub check, and turns the check on; `grep -n 'WR-25' docs/tooltempest/universal-rules.md` | Script exit 0: off in one worktree lets a broken push from another go out with `CODE CHECK IS OFF`, on rejects it, and a worktree setting or `git -c` does not turn it off. GitHub is red for the push with the check off. The grep prints the rule |
| R-09 | `python3 -B tests/codecheck/acceptance.py R-09`, `python3 -B -m unittest discover -s ~/.claude/hooks/tests`, then the Owner judges a live Claude Code session in a disposable copy that the wrapper lists | Script exit 0: each exit code of `changed` arises as stated, a copy of an old broken line is new, breakage in a commit that another remote branch holds is reported, a repeat with an unchanged work tree adds no attempt, and an exit 0 with a `WARNING:` line is not read as the check being off. The hook tests exit 0 and cover each wrapper behavior. The session shows fix and recheck, or a question after three failures, "not checked" without an entry point, no "done" without a result, and an untouched old example |
| R-10 | `grep -n -- '--fix' skills/verify/SKILL.md`, `grep -ciE -e 'manual fix' -e 'by hand' skills/verify/SKILL.md`, `grep -c 'one observation' skills/verify/SKILL.md`, `grep -n -e 'codecheck/run' -e 'ruff.toml' -e 'tool.ruff' skills/verify/SKILL.md`, `python3 -B tests/codecheck/acceptance.py R-10`, and the Owner sees one `/verify` run in the R-09 session and one in a copy with its own Ruff configuration | The first prints nothing and exits 1; the second and third print 1 or more; the fourth shows the step and the three configuration names; the script applies the pattern of the skill to three `pyproject.toml` files and accepts an indented `[tool.ruff.lint]`, refuses `[tool.ruff_extra]`, and refuses a file with none; the run in the session replaces the `ruff check .` line, and the run in the copy keeps it |
| R-11 | `python3 -B tests/codecheck/acceptance.py R-11` | Exit 0: a checker that drops one rule fails the test of the expected set; an install whose self-test fails leaves the installed state unchanged; a second install with equal files changes nothing; an install that stops before a rename keeps the previous files in force; a published checker that names another Ruff version gives NOT CHECKED until install, and the install builds the new environment next to the old; a published change of the launcher or the reader gives NOT CHECKED until install; a checker that is published on the remote and not yet fetched gives NOT CHECKED with `fetch the default branch first`, and after the fetch it judges the next push, with no self-test on the Mac; the GitHub entry point runs the candidate step, with its own Ruff environment and its own version, for a change of the checker, the launcher, the reader, their tests, or the workflow file, and not for a change of other files; a push from the Mac runs none |
| R-12 | The Owner decides one missed breakage and one false block in a disposable copy, then `python3 -B tests/codecheck/acceptance.py R-12` with the path of that copy | Exit 0: the case file of the copy holds both rows with all six columns filled, and the false-block row starts with the run ID of a BLOCKED line of that copy |
| R-13 | `python3 -B tests/codecheck/acceptance.py R-13` | Exit 0: the README section names Ruff, 0.17.7, MIT, the commands, and that the check is mandatory |
| E-01 | `python3 -B tests/codecheck/acceptance.py E-01` | Exit 0: a repeated run adds no case, a new case adds one, an unwritable journal warns and keeps the verdict; the same finding at a push and at `changed` is one case; two branches from one base with the same rule on the same line count once, and a finding that an edit moves to another line counts again (the stated limits) |
| E-02 | `python3 -B tests/codecheck/acceptance.py E-02`, then the Owner judges the proposal text and answers it | Script exit 0: two cases print nothing, the third prints one proposal, the next run none; a mark written without a delivery is not repeated, and the cases stay in the journal (the stated limit). The proposal that Claude writes is in Russian and says that the effect is unknown, and the case file holds the Owner's answer |
| E-03 | `python3 -B tests/codecheck/acceptance.py E-03`, then the Owner judges Claude's report on the experiment | Script exit 0: the proposal text states that the effect is unknown. The report says "unknown", not that a rule helped |
| E-04 | `python3 -B tests/codecheck/acceptance.py E-04`, then the Owner looks for the hint in the R-09 session, at the end of an answer and at `/verify` | Script exit 0: a planted example on a new line gives a hint, the push goes out, no file changes, an old line gives no hint, and three hint cases of one rule print one proposal. The session shows a hint at the end of an answer and at `/verify`; both are required |

## Activation

These steps follow the sprints. Each is a separate step that the Owner approves. They are not sprint items.

1. Publication 1: the checker of both sprints (launcher, checker, tests, README section, rule WR-25, verify skill text, case records), with no workflow file, after the external review of the last sprint and the final acceptance. The workflow file is alone in the last commit of Sprint 2, so that this publication can stop before it. This push has no previous checker and is not checked (limit of "Which checker version runs").
2. Fetch, update the main checkout to the published head, and run the install step in it. The hook of the next push finds the tip equal to the local copy.
3. Publication 2: the workflow, alone. The Mac hook judges this push, with the checker of publication 1 as C.
4. The live runs of R-04 and R-08 on test branches, each push with the Owner's permission.
5. Replace the installed `~/.claude/skills/verify/SKILL.md` with the published source. Immediately before, check whether a user-level lock manages that file (`ls ~/.claude/.tooltempest.lock`) and run a `diff` that shows no line that only the installed copy holds.
6. Run the task of OD-10 and add the `Stop` entry, with this repository in the list of the wrapper.

Thirty days after the first journal record, the Owner removes the experiment (E-01 to E-04) if the Owner accepted no proposal, or if it asked of the Owner anything besides "accept" or "reject". The case records stay.

## Sprint Start
Before the first item of each sprint, a session that did not write this SPEC
reads the requirement rows that the sprint's items name and writes no code. For
each row it lists how it will build it (file, field, or function), what it would
have to guess, and which other row, decision, or rule it conflicts with. It
reports every guess and conflict to the Owner as one list of questions and does
not choose an answer; the answers enter this SPEC through /spec before the
sprint starts. With no guess and no conflict, the sprint starts.

## Milestones

### Sprint 1

- [ ] Launcher, checker core with rule list, selection, verdicts, self-test, the `ci` command of `scripts/codecheck_launch.py`, and the `tree` command with exit 0 on this repository, both files listed in the manifest, with the test suite described in CLAUDE.md and the test that compares the reader constant: R-01, R-02, R-06, R-07 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
  done-when: the suite exits 0, and `python3 scripts/codecheck.py tree` exits 0 on this repository
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0
- [ ] Install step, push hook with the tip call, switch, `trial` command, rule WR-25, and README section: R-03, R-05, R-08, R-11, R-13 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
  done-when: the suite exits 0, and `python3 -B tests/codecheck/acceptance.py R-05` and `python3 -B tests/codecheck/acceptance.py R-05 tip` exit 0
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0

### Sprint 2

- [ ] Command changed, verify skill text, and case records: R-09, R-10, R-12 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
  done-when: the suite exits 0, and `python3 -B tests/codecheck/acceptance.py R-09` exits 0
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0
- [ ] Journal, hints, and proposals: E-01, E-02, E-03, E-04 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
  done-when: the suite exits 0, and `python3 -B tests/codecheck/acceptance.py E-01` exits 0
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0
- [ ] GitHub workflow with the choice of C, the judge step, and the candidate step, alone in the last commit of the sprint: R-04, R-11 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
  done-when: the suite exits 0, and `python3 -B tests/codecheck/acceptance.py R-04` exits 0
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0

## Open Questions / Decisions Needed

- Limit, for the Owner: the tip of the default branch can change between the tip call and the push (OD-15), and between the call and the read of GitHub. The Mac and GitHub can then judge one push by different checkers. No retry, lock, or second call closes this window.
- Limit, for the Owner: a published checker takes effect on the Mac with the fetch that the tip call requires, with no self-test on the Mac; its self-test ran in the GitHub run that published it. A cache of "self-test passed for C" would be a new mechanism and is not designed. A failing published checker gives wrong verdicts or NOT CHECKED until it is fixed or the switch is turned off.
- Not verified: the tip call with an ssh key or passphrase, with an https credential helper that opens a window, and against a slow remote; the probe covers https on the real remote, a missing path, a refused port, a hanging stand-in, and `ext`. The ssh setting of the call replaces `core.sshCommand` for that call.
- Decision of the author, for the Owner to confirm: `changed` (R-09) takes the default branch as last fetched and makes no network call, because it judges no push and runs at the end of each answer.
- Limit, for the Owner: a weakened rule list that arrives together with a matching change of the expected set in the tests passes its own tests. Only the Owner's review of the diff stops it (OD-12, R-08). A push-time notice for a changed list would be a new mechanism.
- Limit, for the Owner: a proposal is lost when a session ends between the mark and Claude's answer (E-02), and the journal identity merges two branches and doubles a moved line (E-01). Both are stated, tested limits, not fixes.
- Limit, for the Owner: the Ruff package is not verified against a hash (pip over TLS), and the launcher bootstrap on GitHub is as trusted as the clone of the job ("Security Considerations").
- Not verified: the Claude Code `Stop` protocol, apart from the quoted exit-code exception. The task of OD-10 verifies each input field and output key on a live session before it relies on it; where one does not exist, that is a wrong design (SP-12).
- The end-of-answer part of R-09 and of E-04 gets a status only after the task of OD-10.
- Not verified: Ruff on a GitHub runner, the real checker on Python 3.9.6, and a Python file that is not UTF-8 (NOT CHECKED is expected).
- Limit: a Python script without a `.py` or `.pyi` name is not checked. This repository holds none (`git ls-files`).
- The threshold of three cases (E-02) is a proposal of the goal that experience can change.
- Connecting each other repository is a separate task.
