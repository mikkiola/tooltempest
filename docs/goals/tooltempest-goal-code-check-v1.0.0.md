# ToolTempest: task goal, code check without AI

**Version:** 1.0.0
**Status:** The Owner approved the Russian text on 2026-12-11 and asked for the process chain, which was added after the approval. This English text is a translation. Its equivalence check is pending. Approval confirms the requirements of this task. It does not mean that anything is implemented.
**Russian source of the approved text:** Claude Doc `6ede035c-53bc-4ac3-baf4-87b68ba265bd`, revision 6. SHA-256 of the exported Markdown: `da08ce1e6b28143c07fc5d30a52d0ec2b3e16877c2a3f5cec4ae439743406a31`.
**Serves goals of the registry:** none. The Owner has not linked a goal.

This is the goal of one task, not a system-level goal of ToolTempest.

## Goal

Obviously broken Python code does not leave the Owner's Mac for GitHub, whoever wrote it, and a repeated mistake can become a rule.

The first slice covers only the ToolTempest repository, end to end.

The protection must cost almost nothing: the products are small and internal, and a broken script is reversible. Remove anything that needs noticeable effort.

## Requirements and how each is checked

Ruff, a program without AI, runs the check. An experiment that can fail confirms each requirement.

| ID | Requirement | How it is checked |
| --- | --- | --- |
| R-01 | Only obvious breakage blocks: code that does not parse, an undefined name, and similar. A trial run fixes the exact rule list. Style does not block. | Planted breakage is stopped and clean examples pass. The rule list and the Ruff version are recorded. |
| R-02 | The check covers each pushed commit, and exactly what the commit holds, not the files on disk. | Breakage in an intermediate commit, fixed in a later one, stops the push. Edits on disk do not change the result. |
| R-03 | A broken change stops the push from the Mac. | A planted error does not leave a disposable copy. |
| R-04 | On GitHub the same commits give the same result, and breakage shows as a red check. | One set of commits gives the same outcome on the Mac and on GitHub. |
| R-05 | A check that did not run is not a pass. Changed code with zero files checked is a failure. | Without Ruff, on a Ruff failure, and with zero files, the push does not pass. |
| R-06 | A code comment or a local configuration file does not disable a blocking rule. | Planted breakage with such a comment or configuration is still blocked. |
| R-07 | A push without Python code passes as before. | A push that holds only notes, and the deletion of a Python file, pass. |
| R-08 | Only the Owner turns the check off, with one action. A rule forbids agents to do it. This is a prohibition and visibility, not a technical lock. | The Owner turns the check off and on with one action. The prohibition is written in the rules. With the check off, breakage is still red on GitHub. |
| R-09 | Claude fixes its own breakage before it reports completion, and asks after three failed attempts. It does not fix other or old code on its own. It gets the findings at the end of its answer and at `/verify`. | An experiment with a planted error shows a fix, or a question after the third failure. Without a check result, Claude does not report completion. |
| R-10 | The `/verify` skill no longer tells the agent to fix findings automatically. | The skill text holds no such instruction. |
| R-11 | The checker itself is tested on planted breakage at installation and when the version, the rules, or the launch code change. | If the checker does not catch the breakage, the result is "not passed". |
| R-12 | A missed breakage and a false block are recorded, with an answer to which rule is at fault. A rule is added and removed only by the Owner's decision, with a reason. | The record holds the case, the answer, and the Owner's decision. |
| R-13 | The README names Ruff, its version, its license, how to run it, and that it is mandatory. | The README holds all of these. |

### Disposable experiment

| ID | Requirement | How it is checked |
| --- | --- | --- |
| E-01 | Findings go to a local journal. One mistake counts once, however many times it is found. A journal failure is visible and does not change the check verdict. | A repeated run does not raise the count. |
| E-02 | After repeats (proposed value: three), Claude drafts a rule proposal in Russian. The Owner decides. | Three separate cases give one proposal. |
| E-03 | Without a comparison with and without the rule, the text says "unknown", not "it helped". | Read the text of the proposals and reports. |

Remove the experiment if no useful proposal appears in 30 days, or if it needs manual work from the Owner.

## Process chain

1. Someone (Claude, another agent, or the Owner) changes Python code and commits.
2. If Claude works, the check shows Claude its breakage at the end of the answer and at `/verify`, and Claude fixes it.
3. At push, the check on the Mac reads each commit. With breakage, the push stops. Without it, the code goes out.
4. GitHub repeats the same check and shows a green or red check.
5. The check program keeps the journal: it records a finding and counts repeats. No one writes to it by hand.
6. When one kind of mistake reaches three separate cases, Claude reads the journal at its next check and sends the Owner a rule proposal in Russian. There is no scheduler and no separate service: while Claude does not work in the repository, the proposal waits.
7. The Owner answers "accept" or "reject". The decision and the reason are recorded.

Claude records a missed breakage or a false block when it learns of it from the Owner, from a review, or from a failure. The Owner does not keep the journal.

## Done when

An experiment in a disposable copy confirms each of R-01 to R-13, and someone other than the implementer confirms the result. The three current findings in the ToolTempest tests are fixed or explicitly excluded.

The trial records the check time, confirmed findings, false blocks, and failures. The Owner uses them to decide whether to connect the next repository.

## Boundaries

**Out of scope:** other repositories (each is a separate task), type checking, style rules, a scheduler, a separate journal service, cleanup of old findings, a paid experiment, a separate simplification review, and GitHub branch protection.

**Invariants:** the repository is public, so it holds no personal data and no details of private repositories. Other repositories receive the checker only later, through a separate pin update.

## Open decisions

- The exact list of blocking rules: after the trial run.
- The repeat threshold of three: a proposal, changed by experience.
- The decision shared by all repositories (one checker from ToolTempest): put to the Owner separately, after this document.
