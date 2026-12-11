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
- OD-2: One checker and one rule list in ToolTempest, taken at a pinned version (`docs/adr/0025-one-code-checker-and-rule-list-pinned-from-tooltempest.md`).
- OD-3: The end-of-answer check is registered in the Claude Code user settings on the Mac, through a wrapper outside this repository. The wrapper acts only in listed repositories and holds no rules and no check logic. Writing the settings entry is a separate step that the Owner approves. Source: the Owner's answer in the `/spec` interview and the review that the Owner passed to the session, 2026-12-11.
- OD-4: A rule blocks only when its finding means that the code does not parse or fails when it runs. Rules are selected one by one. F633 and PLE2514 block. F722 and PLE0704 do not. Source: the Owner's two answers in the `/spec` interview, 2026-12-11.
- OD-5: Disk writes take no lock of their own. The journal is append-only, repeats drop out at counting, and a torn line is skipped with a visible warning. The install record and the switch are written whole or not at all. An unfinished install means "not checked". Source: the Owner's answer in the `/spec` interview, 2026-12-11.
- OD-6: This task does not install or overwrite `/spec`. The `/verify` source takes the paragraph that only the installed copy holds ("after one observation") in the same change as R-10. Source: the review that the Owner passed to the session, 2026-12-11.

## Tech Stack

- Python, standard library only. The checker runs on Python 3.9.6 and 3.14.5.
- Ruff 0.17.7, installed from PyPI as a package. No Ruff code is copied into the repository. The `METADATA` file of the installed package states `License-Expression: MIT`.
- Git hooks, GitHub Actions, and a Claude Code `Stop` hook that lives outside this repository.

## Design

### Components

| Component | Location | Role |
|---|---|---|
| Checker | `scripts/codecheck.py`, listed in `MANIFEST.txt` | Rule list, Ruff version, selection, verdicts, self-test, journal. It holds nothing specific to one AI client. |
| Installed state | Directory `codecheck/` in the Git common directory | Record of the pinned commit, Ruff environment, entry point `codecheck/run`, journal, counters. All worktrees share it. It is never committed. |
| Push hook | `pre-push` in the `hooks` directory of the Git common directory | Calls the entry point. |
| GitHub workflow | `.github/workflows/code-check.yml` | Runs the check on GitHub. `checks.yml` stays unchanged. |
| Wrapper | A file in `~/.claude/hooks/`, outside this repository | Maps the exit codes of the checker to the `Stop` hook protocol. |
| Case records | `docs/code-check-cases.md` | Missed breakage, false blocks, and decisions on proposals. |
| Tests | `tests/codecheck/` | Test suite and the acceptance script. The suite fails, and does not skip, without Ruff of the pinned version. |

### Which checker version runs

The remote default branch is the one that `refs/remotes/origin/HEAD` names. When that ref is unset, a run returns NOT CHECKED and prints `git remote set-head origin -a`.

1. On the Mac, the push check, the end-of-answer check, and the `/verify` run execute the checker file that the Git objects of the pinned commit hold. The content of a work tree or branch does not change what runs.
2. The install step accepts only a commit that the remote default branch contains, as last fetched. An edit in the current task therefore cannot change its own check.
3. A changed checker takes effect on the Mac after two steps: publication to the default branch, and a new run of the install step by the Owner from a checkout of that branch. The step reads every byte that it installs from the objects of the pinned commit.
4. When the checker file on the remote default branch differs from the file at the pinned commit, a run that has something to check returns NOT CHECKED and prints the install command.
5. GitHub runs the checker file of the default branch. Until the default branch holds one, GitHub runs the file of the pushed commit and prints which commit it used.

### Selection

- A Python file is a tree entry with mode 100644 or 100755 whose path ends in `.py` or `.pyi`. The check does not read symlinks, submodules, notebooks, or files with other names.
- Commits, by one rule on the Mac and on GitHub, for each pushed ref. For a push to the default branch: the commits reachable from the new head and not from the previous head. For any other ref: the commits reachable from the new head, and reachable neither from the previous head nor from the default branch. A previous head that does not exist, or that the repository does not hold, excludes nothing. A deleted ref has no commits.
- Files of a commit: the files that it adds or changes against its parent, with rename detection off, so that a renamed file counts as added. For a merge commit, the files that differ from every parent. For a root commit, every file.
- Content is the blob of that commit. The checker reads it with plumbing commands that start no filter and no text conversion, and with replace objects turned off.

### Ruff invocation

The checker starts one Ruff process for each file and passes the content on standard input, with `--isolated --ignore-noqa --no-cache --target-version py314 --output-format json`, `--select` with the blocking list, and `--stdin-filename` with the path. Each diagnostic in the output is a finding, a syntax error included (Ruff 0.17.7 reports it with the code `invalid-syntax`); E902 is the exception and gives NOT CHECKED.

The target is Python 3.14, the version that `.github/workflows/checks.yml` pins and that `python3 --version` shows on the Mac. The check does not test compatibility with an older Python.

### Blocking rules

| Finding means | Rules |
|---|---|
| The code does not parse | Any syntax error that Ruff reports, F701, F702, F704, F706, F707, PLE0115, PLE0117, PLE0118, PLE1142, PLE1700, PLE2514 |
| The code fails when it runs | F633, F821, F822, F823, PLE0100, PLE0101, PLE0237, PLE0241, PLE0302, PLE0303, PLE0304, PLE0305, PLE0307, PLE0308, PLE0309, PLE0604, PLE0605, PLE0643, PLE1132, PLE1300, PLE1307, PLE1507, PLE1520 |

The basis is a probe of 2026-12-11 with Ruff 0.17.7 and Python 3.14.5, one example for each candidate rule of the selectors E9, F63, F7, F82, and PLE: `ruff check --select` with the rule reports the example, and `python3` on the example either fails to compile it, raises (a rule about `__all__` raises at a star import), or runs. A rule blocks in the first two cases, when the finding does not also arise on code that runs (OD-4). The output of the probe is a file of the Owner outside the repository. The self-test (R-11) repeats the Ruff part for each blocking rule, and the test suite repeats the Python part.

These candidates do not block: F631, F632, F634, F722, PLE0116, PLE0704, PLE1205, PLE1206, PLE1310, PLE1519, PLE2502, PLE2510, PLE2512, PLE2513, PLE2515. E902 means that a file could not be read, and gives NOT CHECKED.

With this list, the 76 tracked Python files of the tree b4783b6 give no finding: `ruff check` with the flags of "Ruff invocation" on the output of `git ls-files '*.py' '*.pyi'` prints `All checks passed!` and exits 0. The wider trial set reported three findings, invisible characters in test data of `tests/docops/test_specparse.py`. Those rules do not block (OD-4), and this task leaves that test data unchanged.

## Detailed Requirements

### Functional Requirements

1. R-01: The checker holds one list, the table of "Blocking rules", and the Ruff version. A finding outside the list does not block.
2. R-02: The push check checks each commit of each pushed ref as "Selection" states. It reads neither the work tree nor the index.
3. R-03: With the check on, the hook exits non-zero when a selected file has a finding, and prints the commit, file, line, and rule. Each hook run appends one line to `codecheck/runs.jsonl`: date, verdict, number of files, seconds. These lines are the trial records of the goal. The install step stops without a change, and prints the reason and the line to add, in two cases: `core.hooksPath` is set at any level (Git then runs hooks from another directory, which `git rev-parse --git-path hooks` shows), or a `pre-push` hook exists that the step did not write. When the installed hook is later missing, changed, or bypassed by `core.hooksPath`, `changed` returns NOT CHECKED. Connecting a repository that has either case is its own task.
4. R-04: The workflow runs on a push to any branch and on each pull request, with read-only permissions. For a push, it takes the commits by the rule of "Selection", as the Mac does. For a pull request, it checks the commits of the head that the base does not contain. It uses the selection and verdict code of the Mac. It is not a required check, and this task changes no repository setting. One limit applies: the Mac reads the default branch as last fetched, so a Mac that has not fetched can check more commits than GitHub.
5. R-05: The verdicts are PASS (exit 0), BLOCKED (exit 1), and NOT CHECKED (exit 2). These cases give NOT CHECKED: no install record, no Ruff or another version, a Ruff exit code other than 0 or 1, unreadable Ruff output or Git object, E902, a number of files with a Ruff result that differs from the number selected, and the case of item 4 of "Which checker version runs". With an empty selection the verdict is PASS and Ruff is not needed. A push goes out only on PASS, or with the check off.
6. R-06: The flags of "Ruff invocation" make Ruff ignore suppression comments and local configuration files.
7. R-07: A push whose commits add or change no Python file passes, a deletion included. A deletion together with breakage in another file is blocked.
8. R-08: `git config codecheck.enabled false` turns the check off for all worktrees of the repository, and `git config codecheck.enabled true` turns it on. Only the value `false` turns it off. With the check off, the push hook prints `CODE CHECK IS OFF` and lets the push go. The switch also stops the end-of-answer check: the Owner sees a message that the check is off, and a `/verify` run reports SKIP. GitHub does not read the switch. The universal rules get rule WR-25: in a repository where the check is installed, an agent MUST NOT change `codecheck.enabled`, run the install step, edit the installed state or the hook, or push past the hook; only the Owner does these. The same rule states that a blocking rule is added or removed only by the Owner's decision, and that an agent records a missed breakage or a false block (R-12).
9. R-09: The command `changed` checks the work of the current task. The task base is the merge base of `HEAD` and the remote default branch.
10. R-10: `skills/verify/SKILL.md` holds no `--fix`, keeps the instruction to fix your own errors by hand, takes the paragraph of OD-6, and gets a step that runs `changed` when `codecheck/run` exists in the Git common directory. The step reports exit 0 and 4 as PASS, 1 and 3 as FAIL, and 2, a missing entry point, or a check that is off as SKIP. Where `codecheck/run` exists and the project holds no Ruff configuration of its own, the step replaces the existing `ruff check .` line.
11. R-11: The command `selftest` requires that each blocking rule blocks its planted example, that a syntax error, a suppression comment, and a local configuration file are blocked, and that a clean example and a style-only example pass. It runs inside the install step, where a failure leaves the previous state in force. The GitHub workflow runs it, and the test suite, on the files of the pushed commit when the checked commits change the checker, its tests, or the workflow file. It does not run at a push from the Mac.
12. R-12: `docs/code-check-cases.md` holds a table with the columns Case, Date, Kind (missed breakage or false block), Cause (a rule code, "no rule", "launch or selection failure", or "unknown so far"), Owner decision, and Reason. Claude writes the rows. A second table in the same file records each decision on a proposal and its reason. The file stays when the experiment is removed. It holds no personal data and no information about private repositories.
13. R-13: `README.md` gets a section that names Ruff, the version 0.17.7, the MIT license, the install, run, and switch commands, and that the check is mandatory.
14. E-01: The journal `codecheck/journal.jsonl` holds the rule, file, line, and commit ID. The commit ID is the merge base of the checked commit or work tree with the remote default branch, so a finding at the end of an answer and the same finding at the push are one case. The push check and `changed` write it; GitHub writes none. A journal failure prints a warning and does not change the exit code.
15. E-02: When one rule has three different cases and no proposal mark, `changed` prints `PROPOSAL DUE` with the rule and the cases and writes the mark. Claude then writes the Owner, in Russian, in its answer, a proposed requirement for code or a proposed skill instruction that would prevent the mistake. The Owner answers "accept" or "reject", and Claude records the answer (R-12).
16. E-03: The `PROPOSAL DUE` text states that the effect of a rule is unknown without a comparison with and without it. Claude's proposal and reports say "unknown", not that the rule helped.
17. E-04: `changed` also runs Ruff with `--select SIM` on the changed files and reports hints only on lines that differ from the task base. It shows a hint only when its case is new in the journal. It writes no source file, and hints do not enter the verdict. Claude may simplify only code that it wrote in this task.

Details of R-09:

- `changed` checks the work-tree content of the Python files that differ from the task base (committed, staged, unstaged, and untracked files that Git does not ignore), and, by the file rules of "Selection", the unpublished commits: those that `HEAD` holds and no remote-tracking ref holds.
- A work-tree finding is new when the base version of the file has no finding of that rule on a line with the same text. For a renamed file, the base version is the file that Git's rename detection names.
- A finding that the base version already holds, in a file that the task changed, gives "ask the Owner": Claude does not fix it, and the push check blocks that file.
- Breakage that an unpublished commit holds and the work tree no longer holds gives the result "ask the Owner". Claude does not rewrite commits without the Owner's yes.
- With `--session` and a key, the checker counts consecutive runs with breakage for the key and work tree. The fourth such run, after three failed fix attempts, gives "ask the Owner". A run without breakage resets the count.
- Exit codes of `changed`: 0 nothing to report, 1 new breakage, 2 not checked, 3 ask the Owner, 4 no breakage but a new hint or a due proposal. With the check off, it prints that and exits 0. When the journal or the proposal file cannot be written, it prints a warning and does not exit 4.

Behavior of the wrapper:

- Its arguments are the Git common directories that the Owner connected. In any other directory it exits 0 and prints nothing. It keeps the last result that it blocked for each session; a lost value blocks once more.
- It identifies the repository from the working directory in the hook input, or from its own working directory when the input cannot be read. Its `--session` key is the session identifier of the hook input, or `unknown` without one.
- To block, it exits 2 and writes the text to standard error. To allow, it exits 0. A system message and a continuation that is not an error go out as JSON on standard output with exit 0.
- An error inside the wrapper counts as exit 2 of the checker, except when Git shows that the directory is in no listed repository.
- Limit: a wrapper that cannot start at all (missing file, syntax error) gives a hook error that does not block the stop.
- In a listed repository it runs `codecheck/run changed` with the `--session` key, under its own time limit, which is shorter than the time limit of the hook.
- Exit 0 with no output: it allows the stop. Exit 0 with output (the check is off): it allows the stop and shows the output to the Owner as a system message.
- Exit 1: it blocks the stop and passes the checker output, with the instruction to fix only the listed lines by hand, run the check again, and not report completion before a clean result.
- Exit 2 or 3: it blocks the stop once. When Claude stops again with the same result, it allows the stop and shows the Owner a system message with the result.
- Exit 4: it continues the turn once with the text, not as an error.
- A fault in a listed repository (missing entry point, crash, time limit, unreadable output) counts as exit 2.

### Non-Functional Requirements

No requirement here has its own ID. These limits apply to the IDs above.

- The push check and the end-of-answer check make no network call. Only the install step and the GitHub job download Ruff.
- The protection must cost almost nothing (goal): the push check prints the seconds that it took.

## UI/UX Specification

The Owner has four actions:

1. Run `python3 scripts/codecheck.py install` once, and again after a published change of the checker.
2. Turn the check off or on with one `git config` command (R-08).
3. Answer "accept" or "reject" to a proposal.
4. Approve the wrapper and the settings entry.

Program output is in English. Claude writes proposals and questions to the Owner in Russian.

## API Design

| Command | Caller | Result |
|---|---|---|
| `python3 scripts/codecheck.py install` | The Owner | Installs the entry point, Ruff, and the hook; exit 0, or non-zero with the reason |
| `codecheck/run pre-push` with the arguments and standard input of Git | Push hook | Exit 0, 1, or 2 (R-05) |
| `codecheck/run changed`, optionally with `--session` and a key | Wrapper and `/verify` | Exit 0 to 4 (details of R-09) |
| `python3 scripts/codecheck.py ci` | GitHub workflow | Exit 0, 1, or 2 |
| `python3 scripts/codecheck.py tree` | First run and acceptance | Checks each tracked Python file of `HEAD`; exit 0, 1, or 2 |
| `python3 scripts/codecheck.py selftest` | Install step and GitHub workflow | Exit 0, or non-zero |

## Data Model

| File or key | Content | Writes |
|---|---|---|
| `codecheck/record.json` | Pinned commit, Ruff version and path | Temporary file, then rename |
| `codecheck/run` and the `pre-push` hook | Launch code | Temporary file, then rename |
| `codecheck/journal.jsonl` | Rule, file, line, commit ID | One line for each append |
| `codecheck/proposals.jsonl` | Rule and date of a printed proposal | One line for each append |
| `codecheck/runs.jsonl` | Date, verdict, number of files, seconds | One line for each append |
| `codecheck/attempts/` | Consecutive failing runs for each session key | Temporary file, then rename |
| `codecheck.enabled` in the repository configuration | The switch | Git writes it |
| `docs/code-check-cases.md` | Case and decision rows (R-12) | Claude edits it in its own worktree; Git merges concurrent rows |

Two runs at the same time and a run that stops mid-write (OD-5):

- Appends: readers drop repeated journal cases, skip a torn line, and print a warning. No append changes a verdict. Two sessions that run at the same moment can print one proposal twice.
- The install step writes the hook last, after the self-test passed and the record is in place. A first install that stops early therefore leaves no hook: the push is not checked, the step exits non-zero, and `changed` returns NOT CHECKED. A later install that stops early keeps the previous state. Of two installs at once, the last rename wins.
- A lost attempt counter restarts at zero.

## Security Considerations

- The wrapper runs entry points only in the Git common directories that its arguments name, so a cloned or unpacked repository does not run through it.
- The checker passes file content on standard input and paths as arguments, through no shell.
- The switch and rule WR-25 are a prohibition and visibility, not a lock: whoever can write the Git directory can change the installed state. GitHub checks independently of the Mac.
- GitHub takes the workflow file from the pushed ref, so a branch that edits that file changes its own GitHub check. The Mac check does not depend on it.
- The repository is public. The journal and the installed state stay in the Git directory.

## Acceptance

Each `acceptance.py` command creates a disposable repository with a disposable bare remote, runs the real install step and a real `git push`, and prints the requirement ID with PASS or FAIL. Someone other than the implementer runs the rows and sets the marks. A milestone item is checked off when the rows of its requirements pass.

The goal's mark on the findings of the first run has no requirement ID: `python3 scripts/codecheck.py tree` exits 0 on this repository. The check ignores suppression comments (R-06), so no comment makes it pass.

| Requirement | Check command | Expected result |
|---|---|---|
| R-01 | `python3 -B tests/codecheck/acceptance.py R-01` | Exit 0: each blocking rule and a syntax error stop a push; clean and style-only pushes go out; the output prints the list and the Ruff version |
| R-02 | `python3 -B tests/codecheck/acceptance.py R-02` | Exit 0: breakage in an intermediate commit and in a second branch is rejected; edits on disk do not change the verdict |
| R-03 | `python3 -B tests/codecheck/acceptance.py R-03` | Exit 0: the rejection names commit, file, line, and rule; the remote ref does not move; the install step stops with `core.hooksPath` set and with a foreign hook; `changed` reports NOT CHECKED when the hook is gone |
| R-04 | `python3 -B tests/codecheck/acceptance.py R-04`, then the Owner pushes a clean and a broken test branch and reads the GitHub check | Script exit 0: the Mac and GitHub entry points select the same commits, also when one push creates two branches; GitHub shows green for the clean branch and red for the broken one |
| R-05 | `python3 -B tests/codecheck/acceptance.py R-05` | Exit 0: no Ruff, another version, a Ruff crash, a file that drops out, a changed published checker, and no record each reject the push as NOT CHECKED |
| R-06 | `python3 -B tests/codecheck/acceptance.py R-06` | Exit 0: breakage with a suppression comment and breakage with a local configuration are each rejected |
| R-07 | `python3 -B tests/codecheck/acceptance.py R-07` | Exit 0: a notes-only push and the deletion of the last Python file go out; a deletion with breakage elsewhere is rejected |
| R-08 | `python3 -B tests/codecheck/acceptance.py R-08`, then the Owner turns the check off and on once in a disposable copy | Script exit 0: off lets a broken push go out with `CODE CHECK IS OFF`, on rejects it; `grep -n 'WR-25' docs/tooltempest/universal-rules.md` prints the rule |
| R-09 | `python3 -B tests/codecheck/acceptance.py R-09`, then the Owner judges a live Claude Code session in a disposable copy that registers the wrapper in its own local settings | Script exit 0: each exit code gives the wrapper behavior, an unlisted repository is silent, a fault gives "not checked"; the session shows fix and recheck, or a question after three failures, no "done" without a result, and an untouched old example |
| R-10 | `grep -n -- '--fix' skills/verify/SKILL.md`, `grep -c 'one observation' skills/verify/SKILL.md`, `grep -n 'codecheck/run' skills/verify/SKILL.md`, and the Owner sees one `/verify` run in the R-09 session | The first prints nothing and exits 1; the second prints 1 or more; the third shows the step; the run reports the check result as R-10 states |
| R-11 | `python3 -B tests/codecheck/acceptance.py R-11` | Exit 0: install and a checker change run the self-test, a push does not, and a weakened list fails the install and keeps the previous record |
| R-12 | The Owner decides one missed breakage and one false block in a disposable copy, then `python3 -B tests/codecheck/acceptance.py R-12` with the path of that copy | Exit 0: the case file of the copy holds both rows with all six columns filled |
| R-13 | `python3 -B tests/codecheck/acceptance.py R-13` | Exit 0: the README section names Ruff, 0.17.7, MIT, the commands, and that the check is mandatory |
| E-01 | `python3 -B tests/codecheck/acceptance.py E-01` | Exit 0: a repeated run adds no case, a new case adds one, an unwritable journal warns and keeps the verdict |
| E-02 | `python3 -B tests/codecheck/acceptance.py E-02`, then the Owner judges the proposal text | Script exit 0: two cases print nothing, the third prints one proposal, the next run none; the proposal that Claude writes is in Russian and says that the effect is unknown |
| E-03 | `python3 -B tests/codecheck/acceptance.py E-03` | Exit 0: the proposal text states that the effect is unknown |
| E-04 | `python3 -B tests/codecheck/acceptance.py E-04` | Exit 0: a planted example on a new line gives a hint, the push goes out, no file changes, and an old line gives no hint |

## Activation

These steps follow publication to the default branch. Each is a separate step that the Owner approves. They are not sprint items.

1. Run the install step in the main checkout of this repository.
2. Replace the installed `~/.claude/skills/verify/SKILL.md` with the published source, after a `diff` that shows no line that only the installed copy holds. No `~/.claude/.tooltempest.lock` exists (`ls` fails), so `tooling.py materialize` does not manage that file.
3. Place the wrapper in `~/.claude/hooks/` and add the `Stop` entry to the user settings, with the Git common directory of this repository as its argument.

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

- [ ] Checker core with rule list, selection, verdicts, and self-test, listed in the manifest, with its test suite described in CLAUDE.md: R-01, R-02, R-05, R-06, R-07, R-11 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
- [ ] Install step, push hook, switch, and rule WR-25: R-03, R-08 (risk: high)
  verify: python3 -B -m unittest discover -s tests/distribution -t tests/distribution
- [ ] GitHub workflow and README section: R-04, R-13 (risk: high)
  verify: python3 scripts/check_manifest.py

### Sprint 2

- [ ] Command changed, wrapper file outside the repository, verify skill text, and case records: R-09, R-10, R-12 (risk: high)
- [ ] Journal, hints, and proposals: E-01, E-02, E-03, E-04 (risk: high)

## Open Questions / Decisions Needed

- Limit of R-04, for the Owner to accept or reject before Sprint 1: GitHub takes a workflow from the pushed ref, so a push to a branch that lacks the workflow file gets no check until that branch merges the default branch. Not verified in this session.
- Not verified: the exact fields, exit behavior, and output keys of the Claude Code `Stop` hook (read as a summary of https://code.claude.com/docs/en/hooks). The session verifies them before it writes the wrapper; where one does not exist, that is a wrong design (SP-12).
- Limit before the first publication: GitHub runs the checker of the pushed commit, so a branch can change its own GitHub verdict until the default branch holds a checker.
- Limit: a Python script without a `.py` or `.pyi` name is not checked. This repository holds none (`git ls-files`).
- Not verified: Ruff on a GitHub runner, and a Python file that is not UTF-8 (NOT CHECKED is expected).
- The threshold of three cases (E-02) is a proposal of the goal that experience can change.
- Connecting each other repository is a separate task.
