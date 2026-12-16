# ToolTempest: task goal, code check without AI

**Version:** 1.0.2
**Status:** The Owner approved the Russian text of version 1.0.1 on 2026-12-11. Version 1.0.2 adds one exception to R-04 and one to R-07, which the Owner approved on 2026-12-16. Approval confirms the requirements of this task. It does not mean that anything is implemented.
**Date:** 2026-12-16
**Russian source of the approved text:** Claude Doc `6ede035c-53bc-4ac3-baf4-87b68ba265bd`, revision 15, which adds the two exceptions to the text of revision 14 (version 1.0.1). SHA-256 of the exported Markdown of revision 14: `7e22cb5b46f9fad3f47ff12e761730550e6487f22032a148d4359a9a3843d07c`. No SHA-256 of revision 15 has been computed.
**Translation:** This English text is a translation. An external review checked the translation of version 1.0.0. The translation of version 1.0.1 has not had an external review, and the translation of the two sentences that version 1.0.2 adds has not had one either. The Russian text also holds a table that maps the Owner's questions to the requirements. This file omits that table.
**Serves goals of the registry:** none. The Owner has not linked a goal.

## Goal

Obviously broken Python code does not leave the Owner's Mac for GitHub, whoever wrote it, and a repeated mistake can become a rule.

The first slice covers only the ToolTempest repository, end to end. This is the goal of one task, not a goal of ToolTempest as a whole. Nothing is implemented yet.

The protection must cost almost nothing: the products are small and internal, and a broken script is reversible. Remove everything that needs noticeable effort.

## Requirements and how each is checked

Ruff, a program without AI, runs the check. An experiment that can fail confirms each requirement.

| ID | Requirement | How it is checked |
| --- | --- | --- |
| R-01 | Only obvious breakage blocks: code that does not parse, an unknown name, and similar. The exact rule list is recorded after the trial run. Style does not block. | Each blocking rule has a broken example, and that example is blocked. A clean example and an example with only a style finding pass. The rule list and the Ruff version are recorded. |
| R-02 | The check covers each pushed commit of each pushed branch: the Python files that the commit adds or changes, as they are in the commit, not on disk. | Breakage in an intermediate commit, or in a second branch of the same push, stops the push. Edits on disk do not change the result. |
| R-03 | While the check on the Mac is on, a broken change stops the push. | A push with a planted error is rejected with a named reason, and the receiver does not change. |
| R-04 | GitHub checks each push to any branch and each pull request. The same commits give the same verdict, and breakage shows as a red check. Accepted exception: when the checker on the default branch changes during a push, or one push updates the default branch and another branch, the Mac and GitHub can give different verdicts once. | On a test branch, the clean case is green and the broken case is red. The test branch is pushed with the Owner's permission. |
| R-05 | When there is something to check (a commit adds or changes a Python file), "did not start" means "not passed", and zero checked files means failure. | No Ruff, a Ruff failure, or a file that drops out of the selection: the push does not pass. |
| R-06 | A comment in the code does not disable a blocking rule. A local configuration file does not disable it either. | Two separate experiments, one with the comment and one with the configuration: both are blocked. |
| R-07 | A push that adds and changes no Python file passes as before. Exception: when the Mac cannot get the current checker from GitHub (no answer, or the local copy is behind), such a push also stops as "not checked". | A push of notes only, or a push that deletes the last Python file, passes. A deletion together with breakage in another file is stopped. |
| R-08 | The switch acts only on the Mac, with one action, and only the Owner uses it. A rule forbids agents to use it. GitHub keeps checking. This is a prohibition and visibility, not a lock. | The Owner turns the check off and on with one action. The prohibition is written in the rules. With the check off, broken code goes out, and GitHub is red. |
| R-09 | The check shows Claude its breakage at the end of its answer and at `/verify`. Claude fixes its own breakage and asks after three failures. Claude says "done" only after a successful repeated check. It does not fix other or old code. | Three outcomes: Claude fixed and checked again; three failures and a question; no check result and no "done". An old broken example stays untouched. |
| R-10 | `/verify` no longer tells the agent to run automatic repair (`--fix`) for any check. The instruction to fix your own errors by hand stays. | The instruction text holds no `--fix`. |
| R-11 | The checker itself is tested on planted breakage only at installation and when the version, the rules, or the launch code change. | The checker test runs in these cases and does not run at an ordinary push. If the checker does not catch the breakage, the result is "not passed". |
| R-12 | A missed breakage and a false block are recorded: the case, the cause (which rule, "no rule", "launch or selection failure", or "unknown so far"), the Owner's decision, and why. Claude writes the record. The record stays even when the journal experiment is removed. A rule is added and removed only by the Owner's decision. | One missed breakage and one false block are carried through to the Owner's decision. |
| R-13 | The ToolTempest README names Ruff, the version, the license, how to run it, and that it is mandatory. Ruff is installed as a ready package, and its code is not copied into the repository. If the code is copied, the license notice goes with it. | The README holds all of this. |

### Disposable experiment

| ID | Requirement | How it is checked |
| --- | --- | --- |
| E-01 | Findings go to a local journal. The journal is not committed and holds only the rule, the file, the line, and the commit ID. One case is one rule at one place of one change, however many times and wherever it is found. A journal failure is visible and does not change the verdict. | A repeated run does not raise the count, and a new case raises it. An unavailable journal is visible, and the verdict stays the same. |
| E-02 | When the threshold number of different cases is reached (proposed value: three), Claude, at its next run, writes the Owner a rule proposal in Russian directly in its answer. | Two cases: no proposal. The third case: one proposal. The next run does not repeat it. |
| E-03 | Without a comparison with and without the rule, the text says "unknown", not "it helped". | Visible in the text of the proposals and reports. |
| E-04 | Simplification hints without AI: Ruff, rule group `SIM`, on the files that the task changed, at the end of Claude's answer and at `/verify`. The hints block nothing, and the program repairs nothing itself. Claude may simplify only code that it wrote in this task. The hints go to the same journal, and repeats give a rule proposal (E-02). | A planted example that can be simplified gives a hint. The push passes, the program changed no file, and old code is untouched. |

Remove the experiment if, within 30 days from the first journal record, the Owner accepted no proposal, or the experiment required anything of the Owner besides the answer "accept" or "reject".

## Process chain

1. Someone (Claude, another agent, or the Owner) changes Python code and commits.
2. If Claude works, the check shows Claude its breakage at the end of the answer and at `/verify`, and Claude fixes its own breakage (R-09). Claude sees the simplification hints there too (E-04).
3. The push follows the usual rule: it needs the Owner's permission, and a green check does not replace the permission. The Mac checks each commit. With breakage, the push stops.
4. GitHub repeats the check and shows a green or red mark.
5. The check program itself records a finding in the journal and counts the cases.
6. When the threshold number of cases is reached (E-02), Claude, at its next run, reads the journal and writes the Owner a rule proposal in its answer. While Claude does not work in the repository, the proposal waits.
7. The Owner answers "accept" or "reject". Claude records the decision and the reason.

Claude records missed breakage and false blocks separately (R-12), when it learns of them from the Owner, from a review, or from a failure. The Owner keeps nothing by hand.

## Done when

Someone other than the implementer sets each check mark, from the result of an experiment in a disposable copy.

- [ ] R-01: only obvious breakage blocks
- [ ] R-02: each commit is checked
- [ ] R-03: breakage does not leave the Mac
- [ ] R-04: GitHub gives the same verdict
- [ ] R-05: "not checked" does not mean "passed"
- [ ] R-06: a comment and settings do not bypass the check
- [ ] R-07: a push without Python passes
- [ ] R-08: only the Owner turns the check off, and GitHub keeps checking
- [ ] R-09: Claude fixes its own breakage or asks
- [ ] R-10: `/verify` has no automatic repair
- [ ] R-11: the checker is tested at installation and at changes
- [ ] R-12: missed breakage and false blocks are recorded
- [ ] R-13: README and license
- [ ] The findings of the first run in the ToolTempest code are fixed without comments that silence them
- [ ] The journal experiment is accepted separately: E-01, E-02, E-03, E-04

The trial records the check time, confirmed findings, false blocks, and failures. From these records, the Owner decides whether to connect the next repository.

## Boundaries

**Out of scope:** other repositories (each is a separate task), type checking, style rules, a scheduler, a separate service for the journal, cleanup of old findings, a paid experiment, a separate AI review for simplification, and branch protection on GitHub.

**Invariants:** the repository is public, so it holds no personal data and no information about private repositories. Other repositories receive the checker later, through separate steps: update the pinned version, install, enable.

## Open decisions

- The exact list of blocking rules: after the trial run.
- The repeat threshold of three: a proposal, changed by experience.
- The decision shared by all repositories (one checker from ToolTempest): the Owner agreed on 2026-12-11. A separate decision record holds it.
