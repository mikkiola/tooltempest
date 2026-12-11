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
- OD-2: One checker and one rule list in ToolTempest, taken at a pinned version. The pin of the code check is an explicit SHA of a published commit, in this repository too (`docs/adr/0025-one-code-checker-and-rule-list-pinned-from-tooltempest.md`).
- OD-3: The end-of-answer check is registered in the Claude Code user settings on the Mac, through a wrapper outside this repository. The wrapper acts only in listed repositories and holds no rules and no check logic. Writing the settings entry is a separate step that the Owner approves. Source: the Owner's answer in the `/spec` interview and the review that the Owner passed to the session, 2026-12-11.
- OD-4: A rule blocks only when its finding means that the code does not parse or fails when it runs. Rules are selected one by one. F633 and PLE2514 block. F722 and PLE0704 do not. Source: the Owner's two answers in the `/spec` interview, 2026-12-11.
- OD-5: Disk writes take no lock of their own. The journal is append-only, repeats drop out at counting, and a torn line is skipped with a visible warning. The install record and the switch are written whole or not at all. An unfinished install means "not checked". Source: the Owner's answer in the `/spec` interview, 2026-12-11.
- OD-6: This task does not install or overwrite `/spec`. The `/verify` source takes the paragraph that only the installed copy holds ("after one observation") in the same change as R-10. Source: the review that the Owner passed to the session, 2026-12-11.
- OD-7: A branch without the workflow file gets no GitHub check until it has the file. A pull request with a merge conflict, and a pull request from a fork that waits for an approval to run, get no `pull_request` run until then. These are accepted limits of R-04. Source: the Owner's choice and answer, 2026-12-11.
- OD-8: A wrapper that cannot start is an accepted limit. The settings command holds no logic. Source: the Owner's choice, 2026-12-11.
- OD-9: The checker and its tests are published first. The GitHub workflow is connected afterwards, to an explicit approved SHA of that version. Each publication needs a separate permission of the Owner. Source: the Owner's choice, 2026-12-11.
- OD-10: The wrapper follows the conventions of the user hooks on the Mac: a script in `~/.claude/hooks/`, registered in the user settings by the same path form, its test in `~/.claude/hooks/tests/`, its row in the hooks README, and versioned there. That work is a separate task in that directory, with its own Owner approval. Source: the Owner, 2026-12-11.
- OD-11: F821 and F822 block, although Ruff also reports them on code that runs: a name that the code creates through `globals()`, and, for F821, an undefined name in an annotation. This is an exception to OD-4 for the unknown name of R-01. Source: the Owner's answer, 2026-12-11.
- OD-12: A push that does not pass the Mac hook (the check off, another machine, or a merge on GitHub) can publish a changed checker together with the pin that names it. The job of the default branch is then red, and a job of another branch can run that checker. This is an accepted limit. Source: the Owner's answer, 2026-12-11.

## Tech Stack

- Python, standard library only. The checker runs on Python 3.9.6 and 3.14.5.
- Ruff 0.17.7, installed from PyPI as a package. No Ruff code is copied into the repository. The `METADATA` file of the installed package states `License-Expression: MIT`.
- `scripts/tooling_core/objects.py`, the existing reader of verified Git objects.
- Git hooks, GitHub Actions, and a Claude Code `Stop` hook that lives outside this repository.

## Design

### Components

| Component | Location | Role |
|---|---|---|
| Checker | `scripts/codecheck.py`, listed in `MANIFEST.txt` | Rule list, Ruff version, selection, verdicts, self-test, journal, and the text of the launcher and the hook. It holds nothing specific to one AI client. |
| Installed state | Directory `codecheck/` in the Git common directory | Version directories, install record, launcher `codecheck/run`, journal, counters. All worktrees share it. It is never committed. |
| Push hook | `pre-push` in the `hooks` directory of the Git common directory | Reads the switch and calls the launcher, which reads the switch too. |
| GitHub workflow | `.github/workflows/code-check.yml` | Holds the pin and runs the check on GitHub. `checks.yml` stays unchanged. |
| Wrapper | `~/.claude/hooks/codecheck-stop.py`, outside this repository (OD-10) | Maps the exit codes of the checker to the `Stop` hook protocol. |
| Case records | `docs/code-check-cases.md` | Missed breakage, false blocks, and decisions on proposals. |
| Tests | `tests/codecheck/` | Test suite and the acceptance script. The suite fails, and does not skip, without Ruff of the pinned version. |

### Which checker version runs

The remote default branch is the one that `refs/remotes/origin/HEAD` names.

The pin is the one line `CODECHECK_PIN:` followed by a full 40-digit commit ID in `.github/workflows/code-check.yml` on the remote default branch. The Mac and GitHub use this line. No such line, or more than one, gives NOT CHECKED. A work tree, an index, or `HEAD` does not set the version.

A changed checker takes effect in three steps: publication of the checker, publication of a pin that names that commit, and a new run of the install step by the Owner.

Reads of pinned content follow ADR-0022: through `scripts/tooling_core/objects.py`, with no fetch. A missing or damaged object gives NOT CHECKED.

A pin is published before a push can use it. In a push to the default branch that has something to check, when the new head holds a pin, the previous head of that branch must contain the commit that the pin names; otherwise, or when the previous head cannot be read, the verdict is NOT CHECKED. The Mac and GitHub apply this rule, so a push through the Mac hook cannot publish a changed checker together with its pin.

On the Mac:

1. The install step reads the pin on the remote default branch, as last fetched, and requires that this branch contains the pinned commit. It reads each file that it installs from the objects of that commit: `scripts/codecheck.py`, `scripts/tooling_core/__init__.py`, and `scripts/tooling_core/objects.py`.
2. It writes them into a new directory under `codecheck/versions/`, with a Ruff environment of its own, and runs the self-test there.
3. It then replaces `codecheck/record.json` with one rename. The record holds the pin, the directory, the sha256 of each installed file, and the Ruff version and path. This rename is the activation.
4. The first install then writes the launcher, and last the `pre-push` hook. A later install writes neither. When one of them differs from what the pinned checker writes, the step stops before the rename and names the files that the Owner removes. No push is checked between that removal and the next install.
5. In each run, the launcher reads the record once and compares the sha256 of each installed file with it before it runs one. The checker of that directory then compares its files with the objects of the pinned commit and prints the pin, the directory, and the hashes. A difference gives NOT CHECKED.
6. When the pin differs from the record, a run that has something to check returns NOT CHECKED and prints the install command.

On GitHub:

1. The job checks out the pushed commit with full history and takes the name of the default branch from the event. It reads the pin on that branch: for a push to it, in the new head; otherwise, in its current head. A pin in another branch is not used. It checks out the pinned commit into a directory of its own and installs Ruff of the version of the pinned checker.
2. For a push to the default branch, the rule on publication above applies, with `before` of the event as the previous head. For any other event, the default branch must contain the pin; otherwise a job that has something to check ends NOT CHECKED.
3. It runs the checker of the pinned directory, which compares its files with the pinned objects as on the Mac, and prints the checker SHA (the pin) and the checked SHA.

### Selection

- A Python file is a tree entry with mode 100644 or 100755 whose path ends in `.py` or `.pyi`. The check does not read symlinks, submodules, notebooks, or files with other names.
- Commits, by one rule on the Mac and on GitHub, for each pushed ref. For a push to the default branch: the commits reachable from the new head and not from the previous head. For any other ref: the commits reachable from the new head, and reachable neither from the previous head nor from the default branch. A previous head that does not exist, or that the repository does not hold, excludes nothing. A deleted ref has no commits.
- When `refs/remotes/origin/HEAD` is unset, the default branch excludes nothing, and a run that has something to check returns NOT CHECKED and prints `git remote set-head origin -a`.
- Files of a commit: the files that it adds or changes against its first parent, a merge commit included, with rename detection off, so that a renamed file counts as added. For a root commit, every file.
- Each Git call of the check runs in the environment that `git_env` of `scripts/tooling_core/objects.py` builds: inherited `GIT_*` variables cleared, replace refs off, no network protocol. The commit list comes from `git rev-list`. The checker reads the commits, trees, and blobs of the selection through the verified object reader of that module, which rehashes each object. Content is the blob of that commit, with no filter and no text conversion.
- A selection is complete only when each of its Git commands exits 0 and each of its objects is read and verified. An incomplete selection, or a shallow history, gives NOT CHECKED, never an empty selection.

### Ruff invocation

The checker starts one Ruff process for each file and passes the content on standard input, with `--isolated --ignore-noqa --no-cache --target-version py314 --output-format json`, `--select` with the blocking list, and `--stdin-filename` with the path. Each diagnostic in the output is a finding, a syntax error included (Ruff 0.17.7 reports it with the code `invalid-syntax`); E902 is the exception and gives NOT CHECKED.

The target is Python 3.14, the version that `.github/workflows/checks.yml` pins and that `python3 --version` shows on the Mac. The check does not test compatibility with an older Python.

### Blocking rules

| Finding means | Rules |
|---|---|
| The code does not parse | Any syntax error that Ruff reports, F701, F702, F704, F706, F707, PLE0115, PLE0117, PLE0118, PLE1142, PLE1700, PLE2514 |
| The code fails when it runs | F633, F821, F822, F823, PLE0100, PLE0101, PLE0241, PLE0302, PLE0303, PLE0304, PLE0305, PLE0307, PLE0308, PLE0309, PLE0643, PLE1132, PLE1300, PLE1307, PLE1507, PLE1520 |

A rule is in the table when Ruff 0.17.7 reports it on an example that Python 3.14.5 fails to compile or that raises when it runs (a rule about `__all__` raises at a star import). PLE0237, PLE0604, and PLE0605 are not in the table, because Ruff reports them on code that runs (OD-4): an assignment outside `__slots__` in a class with its own `__setattr__`, `__all__ = [a.__name__]`, and `__all__ = sorted(['a'])`. F821 and F822 are in the table by OD-11. Only these five rules were probed for variants of their findings. Each other rule had one example: whether Ruff reports it on code that runs is not verified. A false block is recorded under R-12, and the Owner decides on the rule. The probe is the observation of the author, kept outside the repository: not verified until the test suite holds the examples. The self-test (R-11) repeats the Ruff part for each blocking rule, and the test suite repeats the Python part.

These candidates also do not block: F631, F632, F634, F722, PLE0116, PLE0704, PLE1205, PLE1206, PLE1310, PLE1519, PLE2502, PLE2510, PLE2512, PLE2513, PLE2515. E902 means that a file could not be read, and gives NOT CHECKED.

## Detailed Requirements

### Functional Requirements

1. R-01: The checker holds one list, the table of "Blocking rules", and the Ruff version. A finding outside the list does not block.
2. R-02: The push check checks each commit of each pushed ref as "Selection" states. It reads neither the work tree nor the index.
3. R-03: With the check on, the hook exits non-zero when a selected file has a finding, and prints the commit, file, line, and rule. Each hook run appends one line to `codecheck/runs.jsonl`: date, verdict, number of files, seconds. These lines are the trial records of the goal: a NOT CHECKED line is a failure, and a BLOCKED line is a confirmed finding unless a case row (R-12) names it a false block. The install step stops without a change, and prints the reason and the line to add, in two cases: `core.hooksPath` is set at any level (Git then runs hooks from another directory, which `git rev-parse --git-path hooks` shows), or a `pre-push` hook exists that the step did not write. When the installed hook is later missing, changed, or bypassed by `core.hooksPath`, `changed` returns NOT CHECKED. Connecting a repository that has either case is its own task.
4. R-04: The workflow runs on a push to any branch and on each pull request, with read-only permissions. It takes the previous and the new head of a push, and the base and the head of a pull request, from the event. It computes the commits with Git from full history and does not use the commit list of the event. For a push it applies the rule of "Selection"; for a pull request it checks the commits of the head that the base does not contain. It runs the pinned checker. It is not a required check, and this task changes no repository setting. Limits: OD-7 and OD-12; and the Mac reads the default branch as last fetched, so a Mac that has not fetched can check more commits than GitHub.
5. R-05: The verdicts are PASS (exit 0), BLOCKED (exit 1), and NOT CHECKED (exit 2). These cases give NOT CHECKED: no install record; an installed or pinned file that is missing or differs; a pin that differs from the record; a push to the default branch that breaks the rule on publication of the pin; an incomplete selection; no Ruff or another version; a Ruff exit code other than 0 or 1; unreadable Ruff output; E902; and a number of files with a Ruff result that differs from the number selected. With a complete and empty selection the verdict is PASS and Ruff is not needed. A push goes out only on PASS, or with the check off.
6. R-06: The flags of "Ruff invocation" make Ruff ignore suppression comments and local configuration files.
7. R-07: A push whose commits add or change no Python file passes, a deletion included. A deletion together with breakage in another file is blocked.
8. R-08: `git config codecheck.enabled false` turns the check off for all worktrees of the repository, and `git config codecheck.enabled true` turns it on. Only the value `false` turns it off. The hook and the launcher read the switch only from the configuration file of the Git common directory, so a worktree setting, a global setting, or `git -c` does not turn the check off. Each reads it before any other step, so a damaged install does not keep the check on. With the check off, the hook prints `CODE CHECK IS OFF` and lets the push go. The switch also stops the end-of-answer check: the Owner sees a message that the check is off, and a `/verify` run reports SKIP. GitHub does not read the switch. The universal rules get rule WR-25. In a repository where the check is installed, an agent MUST NOT change `codecheck.enabled`, run the install step, edit the installed state or the hook, or push past the hook; only the Owner does these. An agent MUST NOT report work that changed Python files as done while `codecheck/run changed` reports breakage or gives no result; with the check off, the report says so. A blocking rule is added or removed only by the Owner's decision, and an agent records a missed breakage or a false block (R-12).
9. R-09: The command `changed` checks the work of the current task. The task base is the merge base of `HEAD` and the remote default branch.
10. R-10: `skills/verify/SKILL.md` holds no `--fix`, keeps the instruction to fix your own errors by hand, takes the paragraph of OD-6, and gets a step that runs `changed` when `codecheck/run` exists in the Git common directory. The step reports exit 0 and 4 as PASS, 1 and 3 as FAIL, and 2, a missing entry point, or a check that is off as SKIP. Where `codecheck/run` exists and the project holds no Ruff configuration of its own, the step replaces the existing `ruff check .` line. A project holds its own configuration when a tracked file is named `ruff.toml` or `.ruff.toml`, or a tracked `pyproject.toml` has a line that starts with `[tool.ruff`.
11. R-11: The command `selftest` requires that each blocking rule blocks its planted example under its own code, that a syntax error, a suppression comment, and a local configuration file are blocked, and that a clean example, a style-only example, and the three working examples of "Blocking rules" pass. The install step runs it in the new directory, and a failure leaves the record unchanged. The GitHub entry point runs it, and the test suite, on the files of the pushed commit when the checked commits change the checker, the verifier, their tests, or the workflow file. That run adds to the verdict of the pinned checker and does not replace it. It runs neither at a push from the Mac nor in a GitHub run of other changes.
12. R-12: `docs/code-check-cases.md` holds a table with the columns Case, Date, Kind (missed breakage or false block), Cause (a rule code, "no rule", "launch or selection failure", or "unknown so far"), Owner decision, and Reason. Claude writes the rows. A second table in the same file records each decision on a proposal and its reason. The file stays when the experiment is removed. It holds no personal data and no information about private repositories.
13. R-13: `README.md` gets a section that names Ruff, the version 0.17.7, the MIT license, the install, run, and switch commands, and that the check is mandatory.
14. E-01: The journal `codecheck/journal.jsonl` holds the rule, file, line, and commit ID. The commit ID is the merge base of the checked commit or work tree with the remote default branch, so a finding at the end of an answer and the same finding at the push are one case. A case is one distinct combination of the four fields. The push check and `changed` write the journal; GitHub writes none. A journal failure prints a warning and does not change the exit code. Limits: two branches from one base that hold the same rule on the same line of a file count once, and a finding that an edit moves to another line counts again, so a proposal can come from fewer than three mistakes.
15. E-02: When one rule has three different cases and no proposal mark, `changed` prints `PROPOSAL DUE` with the rule and the cases and writes the mark. Claude then writes the Owner, in Russian, in its answer, a proposed requirement for code or a proposed skill instruction that would prevent the mistake. The Owner answers "accept" or "reject", and Claude records the answer (R-12). Limit: a session that ends between the mark and Claude's answer loses that proposal; the cases stay in the journal.
16. E-03: The `PROPOSAL DUE` text states that the effect of a rule is unknown without a comparison with and without it. Claude's proposal and reports say "unknown", not that the rule helped.
17. E-04: `changed` also runs Ruff with `--select SIM` on the changed files and reports hints only on lines that differ from the task base. It shows a hint only when its case is new in the journal. Hints go to the same journal and count for E-02. It writes no source file, and hints do not enter the verdict. Claude may simplify only code that it wrote in this task.

Details of R-09:

- `changed` checks the work-tree content of the Python files that differ from the task base (committed, staged, unstaged, and untracked files that Git does not ignore), and, by the file rules of "Selection", the task commits: those that `HEAD` holds and the remote default branch does not hold. A push of `HEAD` checks no commit outside this set.
- A work-tree finding is old only when the base version of the file has a finding of the same rule on the line that the diff maps to its line, which is possible only for an unchanged line. Every other finding is new, a copy of an old broken line included. For a renamed file, the base version is the file that Git's rename detection names.
- A finding that the base version already holds, in a file that the task changed, gives "ask the Owner": Claude does not fix it, and the push check blocks that file.
- Breakage that a task commit holds and the work tree no longer holds gives the result "ask the Owner". Claude does not rewrite commits without the Owner's yes.
- With `--session` and a key, the checker counts consecutive runs with breakage for the key and work tree. The fourth such run, after three failed fix attempts, gives "ask the Owner". A run without breakage resets the count.
- Exit codes of `changed`: 0 nothing to report, 1 new breakage, 2 not checked, 3 ask the Owner, 4 no breakage but a new hint or a due proposal. With the check off, it prints that and exits 0. When the journal or the proposal file cannot be written, it prints a warning and does not exit 4.

Behavior of the wrapper. The task of OD-10 builds it; this SPEC states what it does:

- It is registered under `Stop` as `$HOME/.claude/hooks/codecheck-stop.py`, with a time limit. It keeps its state and logs its errors under `~/.claude/state/hooks/`. It holds the list of the connected Git common directories. In any other directory it exits 0 and prints nothing.
- It identifies the repository from `cwd` in the hook input, or from its own working directory when the input cannot be read. In a listed repository it runs `codecheck/run changed` with `session_id` of the input, or `unknown`, as the `--session` key, under a time limit of its own that is shorter than the time limit of the hook.
- It exits 0 on each outcome that it handles and answers with JSON on standard output: `decision` `block` with `reason` to block, `hookSpecificOutput.additionalContext` to continue without an error, `systemMessage` to tell the Owner. It does not use exit code 2: for `Stop`, Claude Code treats exit 2 with blank standard output and `No such file` or `can't open` in standard error as a non-blocking error (https://code.claude.com/docs/en/hooks, read on 2026-12-11).
- Checker exit 0 without output: it allows the stop. Exit 0 with output (the check is off): it allows the stop and shows the output to the Owner.
- Checker exit 1: it blocks and passes the checker output, with the instruction to fix only the listed lines by hand, run the check again, and not report completion before a clean result.
- Checker exit 2 or 3: it blocks once, with the instruction to state "not checked" (2) or to ask the Owner (3). When Claude stops again with the same result, it allows the stop and shows the result to the Owner.
- Checker exit 4: it continues the turn once with the text.
- A fault in a listed repository (missing entry point, crash, time limit, unreadable output) counts as checker exit 2, and so does an error inside the wrapper, except when Git shows that the directory is in no listed repository. The wrapper keeps the last result that it blocked for each session; a lost value blocks once more.
- Other `Stop` handlers: matching hooks run in parallel. The wrapper decides from its own result and its own stored value, not from `stop_hook_active`, which a continuation that another handler caused can also set. A stop after such a continuation runs the check again and counts as a run of the `--session` key, so the question to the Owner can come after fewer than three fixes.
- Limits: a wrapper that cannot start gives a hook error that does not block (OD-8). The supported mode is an interactive Claude Code session. Read only as a summary of the same page, not verified: a turn that returns structured output is not continued, Claude Code ends a turn after eight continuations in a row without a tool call, and `onFailure` has no effect on `Stop`.

### Non-Functional Requirements

No requirement here has its own ID. These limits apply to the IDs above.

- The push check and the end-of-answer check make no network call. Only the install step and the GitHub job download Ruff.
- The protection must cost almost nothing (goal): the push check prints the seconds that it took.

## UI/UX Specification

The Owner has five actions:

1. Permit each publication: the checker, then the pin (OD-9).
2. Run `python3 scripts/codecheck.py install` after a pin is published.
3. Turn the check off or on with one `git config` command (R-08).
4. Answer "accept" or "reject" to a proposal.
5. Approve the wrapper task and the settings entry.

Program output is in English. Claude writes proposals and questions to the Owner in Russian.

## API Design

| Command | Caller | Result |
|---|---|---|
| `python3 scripts/codecheck.py install` | The Owner | Installs the pinned version; exit 0, or non-zero with the reason |
| `codecheck/run pre-push` with the arguments and standard input of Git | Push hook | Exit 0, 1, or 2 (R-05) |
| `codecheck/run changed`, optionally with `--session` and a key | Wrapper, `/verify`, and agents | Exit 0 to 4 (details of R-09) |
| `codecheck.py ci` of the pinned directory | GitHub workflow | Exit 0, 1, or 2 |
| `python3 scripts/codecheck.py tree` | First run and acceptance | Checks each tracked Python file of `HEAD`; exit 0, 1, or 2 |
| `python3 scripts/codecheck.py selftest` | Install step and GitHub workflow | Exit 0, or non-zero |

## Data Model

| File or key | Content | Writes |
|---|---|---|
| `CODECHECK_PIN` line of the workflow file | The pin | A commit that the Owner publishes |
| One directory for each install run under `codecheck/versions/` | The pinned files and a Ruff environment | Filled once; no later step changes or deletes it |
| `codecheck/record.json` | Pin, directory, file hashes, Ruff version and path | Temporary file, then rename |
| `codecheck/run` and the `pre-push` hook | Launch code | First install only; temporary file, then rename |
| `codecheck/journal.jsonl` | Rule, file, line, commit ID | One line for each append |
| `codecheck/proposals.jsonl` | Rule and date of a printed proposal | One line for each append |
| `codecheck/runs.jsonl` | Date, verdict, number of files, seconds | One line for each append |
| `codecheck/attempts/` | Consecutive failing runs for each session key | Temporary file, then rename |
| `codecheck.enabled` in the repository configuration | The switch | Git writes it |
| `docs/code-check-cases.md` | Case and decision rows (R-12) | Claude edits it in its own worktree; Git merges concurrent rows |

Two runs at the same time and a run that stops mid-write (OD-5):

- Appends: readers drop repeated journal cases, skip a torn line, and print a warning. No append changes a verdict. Two sessions that run at the same moment can print one proposal twice.
- A run uses only the directory that the record named when the run started, so a run during an install uses one whole version. An install that stops before the rename of the record leaves the previous record in force. Two installs at once fill two directories, and the last rename wins.
- A first install that stops early leaves no hook: the push is not checked, the step exits non-zero, and `changed` returns NOT CHECKED.
- Limit: nothing deletes old version directories; each install adds one Ruff environment to the disk.
- A lost attempt counter restarts at zero.

## Security Considerations

- The wrapper runs entry points only in the Git common directories of its list, so a cloned or unpacked repository does not run through it.
- The checker passes file content on standard input and paths as arguments, through no shell.
- The switch and rule WR-25 are a prohibition and visibility, not a lock: whoever can write the Git directory can change the installed state. GitHub checks independently of the Mac.
- The launcher and the verifier are installed files. The record covers them, but not before the launcher itself runs: a copy that was altered to lie is outside the threat model of ADR-0022.
- GitHub takes the workflow file from the pushed ref, so a branch that edits the job changes its own GitHub check. An unedited job, and the Mac, take the pin from the default branch.
- The GitHub job runs code of the pushed commit only for the self-test and the tests of R-11, with read-only permissions.
- The repository is public. The journal and the installed state stay in the Git directory.

## Acceptance

Each `acceptance.py` command creates a disposable repository with a disposable bare remote and exercises the function that its row names. Someone other than the implementer runs the rows and sets the marks. A milestone item is checked off when the rows of its requirements pass.

The goal's mark on the findings of the first run has no requirement ID: `python3 scripts/codecheck.py tree` exits 0 on this repository, and the same person sets that mark. The check ignores suppression comments (R-06), so no comment makes it pass. The Owner accepts the experiment E-01 to E-04 separately.

| Requirement | Check command | Expected result |
|---|---|---|
| R-01 | `python3 -B tests/codecheck/acceptance.py R-01` | Exit 0: each blocking rule and a syntax error stop a push, each under its own code; clean, style-only, and the three working examples go out; the output prints the list and the Ruff version |
| R-02 | `python3 -B tests/codecheck/acceptance.py R-02` | Exit 0: breakage in an intermediate commit, in a second branch, and in a file that a merge takes from its second parent is rejected; edits on disk do not change the verdict |
| R-03 | `python3 -B tests/codecheck/acceptance.py R-03` | Exit 0: the rejection names commit, file, line, and rule; the remote ref does not move; each run adds a line with date, verdict, files, and seconds; the install step stops with `core.hooksPath` set and with a foreign hook; `changed` reports NOT CHECKED when the hook is gone |
| R-04 | `python3 -B tests/codecheck/acceptance.py R-04`, then, each push with the Owner's permission, the Owner pushes a clean and a broken test branch, opens a pull request from the broken one, and reads the GitHub checks | Script exit 0: the Mac and GitHub entry points select the same commits, also when one push creates two branches; the GitHub entry point prints both SHAs; one push that updates the checker together with its pin, alone or with a second branch, is rejected on the Mac and ends NOT CHECKED in the GitHub entry point for the default branch. GitHub shows green for the clean branch, and red for the broken branch and its pull request; each job log names the pin of the default branch |
| R-05 | `python3 -B tests/codecheck/acceptance.py R-05` | Exit 0: no Ruff, another version, a Ruff crash, a missing selected blob, a shallow history, a changed installed file, a missing pinned object, a pin that differs from the record, and no record each reject the push as NOT CHECKED, with no fetch; an inherited `GIT_DIR` that names another repository does not change the verdict; a notes-only push goes out without Ruff |
| R-06 | `python3 -B tests/codecheck/acceptance.py R-06` | Exit 0: breakage with a suppression comment and breakage with a local configuration are each rejected |
| R-07 | `python3 -B tests/codecheck/acceptance.py R-07` | Exit 0: a notes-only push and the deletion of the last Python file go out; a deletion with breakage elsewhere is rejected |
| R-08 | `python3 -B tests/codecheck/acceptance.py R-08`, then the Owner turns the check off, pushes the broken test branch of R-04, reads the GitHub check, and turns the check on; `grep -n 'WR-25' docs/tooltempest/universal-rules.md` | Script exit 0: off in one worktree lets a broken push from another go out with `CODE CHECK IS OFF`, on rejects it, and a worktree setting or `git -c` does not turn it off. GitHub is red for the push with the check off. The grep prints the rule |
| R-09 | `python3 -B tests/codecheck/acceptance.py R-09`, `python3 -B -m unittest discover -s ~/.claude/hooks/tests`, then the Owner judges a live Claude Code session in a disposable copy that the wrapper lists | Script exit 0: each exit code of `changed` arises as stated, a copy of an old broken line is new, and breakage in a commit that another remote branch holds is reported. The hook tests exit 0 and cover each wrapper behavior. The session shows fix and recheck, or a question after three failures, "not checked" without an entry point, no "done" without a result, and an untouched old example |
| R-10 | `grep -n -- '--fix' skills/verify/SKILL.md`, `grep -ciE -e 'manual fix' -e 'by hand' skills/verify/SKILL.md`, `grep -c 'one observation' skills/verify/SKILL.md`, `grep -n -e 'codecheck/run' -e 'ruff.toml' -e 'tool.ruff' skills/verify/SKILL.md`, and the Owner sees one `/verify` run in the R-09 session | The first prints nothing and exits 1; the second and third print 1 or more; the fourth shows the step and the three configuration names; the run reports the check result as R-10 states |
| R-11 | `python3 -B tests/codecheck/acceptance.py R-11` | Exit 0: a weakened list fails the install and keeps the previous record; a second install fills a new directory and leaves the first unchanged; an install that stops before the rename of the record keeps the previous version in force; the GitHub entry point runs the self-test for a change of the checker and not for a change of other files; a push runs none |
| R-12 | The Owner decides one missed breakage and one false block in a disposable copy, then `python3 -B tests/codecheck/acceptance.py R-12` with the path of that copy | Exit 0: the case file of the copy holds both rows with all six columns filled |
| R-13 | `python3 -B tests/codecheck/acceptance.py R-13` | Exit 0: the README section names Ruff, 0.17.7, MIT, the commands, and that the check is mandatory |
| E-01 | `python3 -B tests/codecheck/acceptance.py E-01` | Exit 0: a repeated run adds no case, a new case adds one, an unwritable journal warns and keeps the verdict |
| E-02 | `python3 -B tests/codecheck/acceptance.py E-02`, then the Owner judges the proposal text and answers it | Script exit 0: two cases print nothing, the third prints one proposal, the next run none. The proposal that Claude writes is in Russian and says that the effect is unknown, and the case file holds the Owner's answer |
| E-03 | `python3 -B tests/codecheck/acceptance.py E-03`, then the Owner judges Claude's report on the experiment | Script exit 0: the proposal text states that the effect is unknown. The report says "unknown", not that a rule helped |
| E-04 | `python3 -B tests/codecheck/acceptance.py E-04`, then the Owner looks for the hint in the R-09 session | Script exit 0: a planted example on a new line gives a hint, the push goes out, no file changes, an old line gives no hint, and three hint cases of one rule print one proposal. The session shows a hint at the end of an answer or at `/verify` |

## Activation

These steps follow the sprints. Each is a separate step that the Owner approves. They are not sprint items.

1. Publish the checker and its tests of Sprint 1, after the external review of that sprint.
2. Publish Sprint 2 and the workflow of Sprint 2, whose pin names the published commit of step 1.
3. Publish a pin that names the published commit of step 2, because Sprint 2 changes the checker.
4. Run the install step in the main checkout of this repository.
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

- [ ] Checker core with rule list, selection, verdicts, self-test, the `ci` entry point, and the `tree` command with exit 0 on this repository, listed in the manifest, with its test suite described in CLAUDE.md: R-01, R-02, R-05, R-06, R-07, R-11 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
- [ ] Install step, launcher, push hook, switch, rule WR-25, and README section: R-03, R-08, R-13 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck

### Sprint 2

- [ ] GitHub workflow with the pin of the first publication: R-04 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
- [ ] Command changed, verify skill text, and case records: R-09, R-10, R-12 (risk: high)
- [ ] Journal, hints, and proposals: E-01, E-02, E-03, E-04 (risk: high)

## Open Questions / Decisions Needed

- Not verified: the Claude Code `Stop` protocol, apart from the quoted exit-code exception. The task of OD-10 verifies each input field and output key on a live session before it relies on it; where one does not exist, that is a wrong design (SP-12).
- The end-of-answer part of R-09 and of E-04 gets a status only after the task of OD-10.
- Not verified: Ruff on a GitHub runner, and a Python file that is not UTF-8 (NOT CHECKED is expected).
- Limit: a Python script without a `.py` or `.pyi` name is not checked. This repository holds none (`git ls-files`).
- The threshold of three cases (E-02) is a proposal of the goal that experience can change.
- Connecting each other repository is a separate task.
