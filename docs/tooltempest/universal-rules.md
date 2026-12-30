# Universal Rules

| Field | Value |
|---|---|
| Type | Reference |
| Applies to | Every repository in the ecosystem. A repository receives this file by pinning ToolTempest in `.tooltempest.lock`. |
| Source | `docs/tooltempest/universal-rules.md` in `mikkiola/tooltempest` |
| Delivery | `scripts/tooling.py materialize --apply` installs the pinned version at the same path. The installed copy is managed. `tests/distribution/test_contract.py` materializes it into a consumer that has no ignore rule for it. |

## How every repository works

### Reading order

At the start of a session, read these files in order. Then state the session
plan. The function of each file is in "Canonical documents".

| Step | File |
|---|---|
| 1 | `CLAUDE.md` |
| 2 | This section |
| 3 | `docs/CONSTITUTION.md` |
| 4 | `docs/PROJECT.md` |
| 5 | `docs/ARCHITECTURE.md` |
| 6 | `docs/ROADMAP.md` |
| 7 | `docs/BACKLOG.md` |
| 8 | `CURRENT_MISSION.md` |

- If this file is absent in a fresh clone, install the pinned files first. The
  repository's entry point names the command.
- Skip a file that the repository does not hold. Where steps 3 to 8 are all
  absent, read `README.md` and `docs/adr/` instead.

### Where the rules live

| Rules | File | Scope |
|---|---|---|
| Universal rules | This file | Every repository |
| ToolTempest consumer obligation and repin evidence | `docs/tooltempest/consumer-contract.md` | Every consumer |
| Project-specific rules | `docs/CONSTITUTION.md` | One repository |
| Decisions | `docs/adr/` | One repository |

On a conflict, apply the first row that matches.

| Conflict | What wins |
|---|---|
| This file against a rule that the Owner keeps outside the repositories for every project on the machine, on irreversible actions, secrets, or language | The Owner's rule, where it exists |
| A universal rule against any repository document | This file and the consumer contract |
| An instruction in a task text against a repository rule | The repository rule. Take the narrower option and state in the report what you skipped. |
| What exists now | `docs/ARCHITECTURE.md` |
| Why a decision was made | `docs/adr/` |
| The current target, when `CURRENT_MISSION.md` is `ACTIVE` | `CURRENT_MISSION.md`, over the `docs/ROADMAP.md` current pointer. The pointer MAY lag behind it. |
| Any other conflict | None. Stop and ask the Owner (WR-2). |

An entry point (`CLAUDE.md`, `README.md`) routes to these files. It has no
precedence over any of them.

### The rules are binding

- Every rule in this file is binding in every repository that holds it. A rule about a
  document applies to each repository that holds that document.
- A document that contradicts a rule is defective. Fix the document.
- You MUST NOT bend, reinterpret, or locally override a rule.
- A Constitution MAY add a project rule. It MAY state an exception only where
  a rule in this file allows one.

### How a rule changes

| Rule | Change it with |
|---|---|
| Universal rule: an edit that is a significant, hard-to-reverse architectural decision, or that changes a shared contract | An Accepted ADR in `mikkiola/tooltempest`, and the edit to this file in the same change. |
| Universal rule: any other edit | The edit goes directly into this file. Before you finish, run the check of the rule's owner and its direct consumers ("Documentation maintenance"). The commit message states what changed. |
| Project rule | A Constitution amendment: an Accepted ADR in that repository, and the edit to `docs/CONSTITUTION.md` in the same change. |

- A consumer receives a changed universal rule through an explicit repin. This
  file belongs to the contract component. The consumer contract states what the
  repin needs.
- The shared contract is the interface between ToolTempest and its consumers: `docs/tooltempest/consumer-contract.md` and the formats that consumers depend on (the lock file, the receipt, and the plan document that `scripts/tooling.py materialize` prints). It is the part of the contract component that consumers depend on. The content of this file is not the shared contract. An edit of a universal rule is an ordinary edit unless it is a significant, hard-to-reverse decision, or it also changes the shared contract.
- A rule changes rarely and deliberately. You MUST NOT change a rule as a side effect of other work.
- A rule ID is never changed or reused, including the ID of a removed rule. A new rule takes the next unused ID of its family; `git log --all -p -- docs/tooltempest/universal-rules.md` shows every ID ever used.
- A recurring correction becomes a rule only through the Owner. Propose the rule and name the document it belongs in. You MUST NOT write the rule yourself. An edit of a Constitution is always an Owner question (WR-13).
- Session-end automation MUST NOT edit `docs/CONSTITUTION.md`.

### Canonical documents

| Document | Function | MUST NOT contain |
|---|---|---|
| `SYSTEM_GOALS.md` | The Owner's strategic goal registry for all repositories, in the workspace root beside the repository directories. Stable goal IDs. Russian. | A copy in any repository. |
| `docs/CONSTITUTION.md` | How work happens in this repository: project-specific working rules. It governs behavior, not content. Role, session specifics, named exceptions. | A universal rule. Product behavior. The plan. Open questions. |
| `docs/PROJECT.md` | Why the system exists: goal, provable outcome, Definition of Done, boundaries. | Component status. Phases. Tasks. Rationale. |
| `CURRENT_MISSION.md` | The one active workstream. | Goal text. Content another document owns. |
| `docs/ARCHITECTURE.md` | Current state: components, status, dependencies, validation, commit. | Tasks. The plan. Rationale. History. |
| `docs/ROADMAP.md` | Phases, order, dependencies, current pointer. | Task detail. Acceptance criteria. Rationale. |
| `docs/BACKLOG.md` | Open tasks and Owner decisions needed. | Rationale of a made decision. Current state. The plan. |
| `SPEC.md` | The specification of the active task. | Content for more than one task. |
| `docs/adr/NNNN-<slug>.md` | One decision and the facts it rests on. | Anything else (DR-9). |
| `docs/adr/ADR-INDEX.md` | The list of ADRs with status and supersession. | A hand edit, where a generator exists. |
| `README.md` | What the repository is and how to set it up. | A rule. |
| `CLAUDE.md` | Entry point. | A rule, an architecture, a roadmap, or a goal list. |

- A project repository has a system-level goal of its own. It MUST hold
  `docs/PROJECT.md`. A tooling repository, such as ToolTempest, holds
  `README.md`, `docs/adr/` and this file. A tooling repository that gains a
  goal of its own becomes a project repository.
- A new repository SHOULD NOT create a `CHANGELOG.md`. `docs/adr/` and
  `git log` record what changed and why. Before you remove an existing one,
  read it and flag any content that `git log` and `docs/adr/` cannot recover.
  Do not assume that it transfers, and do not delete it silently.

### ADR acceptance

1. The decision is stated in Russian, in Google developer documentation style:
   active voice, second person, present tense, short sentences. The Owner
   states it, or you state it for the Owner's answer.
2. After the Owner's yes, write the ADR in English with status `Accepted`, and
   update its index (DR-12).
3. The content of the ADR is bounded by DR-9.

### Worktree lifecycle

A session works on a named branch in its own worktree. Each stage has one actor.

| Stage | Actor | Rule |
|---|---|---|
| Create | The session | Create one worktree and one named branch for each session window. Do not reuse the worktree or the branch of another window. |
| Work | The session | Commit unfinished work to the branch. Uncommitted changes MUST NOT be the only copy of work. |
| Finish | The session | Confirm that the work is integrated into `origin/main`. If it is not, record in the session's state record (where the session keeps its progress) that the work is saved on the named branch and is not integrated. |
| Close | The session | Release the worktree: leave no uncommitted change and stop every process that uses it. The session MUST NOT remove its worktree or its branch. |
| Clean up | A separate gated process | Remove a worktree and its branch only when no live process uses the worktree, it has no uncommitted change, its branch holds no work that is not integrated, and the branch tip is an ancestor of `origin/main`. A backup bundle is not a condition and never authorizes removal. |

- The Architect (the Owner's planning role) triggers the cleanup outside the session window. At the end of each stage of the Owner's plan, the Architect requests the lists of worktrees and branches of every repository, and names the items to clean up.
- `scripts/worktree_cleanup.sh` is the gated process. The header of the script lists every gate. It takes a worklist, and removes an item only when all its gates pass. It uses `git worktree remove` and `git branch -d`, never a force option. It skips an item that fails a gate and reports it; the run goes on. It stops the whole run instead on any of these: invalid arguments, a worklist that is not a readable file or holds no item, or a missing required environment variable; a malformed worklist item, including a repository field with a `..` component; a missing VS Code storage file; an item whose path does not resolve to exactly one worktree of its repository, contains a backslash, is outside the scratch prefix, or has a HEAD or a branch other than the expected one; a path that still exists after `git worktree remove`. The script does not check who runs it. It also skips an item, and reports the reason, when the path is not its physical path (a symlink in the path or in a parent), the path has a character that is not printable ASCII (this holds only while the filter step that tests the path succeeds; see the limits below), an index entry carries a flag that hides a change from `git status`, or an allowlisted ignored directory holds a nested repository.
- A pass has these limits.
  - The live-process gate is conservative. It also blocks on a row that only holds the worktree path, for example inside a longer path or a quoted option, and it does not block a longer name. A block does not prove that a process works in the worktree. A filter that fails skips the item.
  - The live-process gate rests on the process table and the open-file list. The script checks that each tool exits 0 and prints output. Whether that output is complete is not verified.
  - The rejection of a path with a character that is not printable ASCII holds only while the filter step that tests the path succeeds. An independent audit of commit 5a227fd injected an exit 42 with empty output into that step (C locale): the path with a non-ASCII character was admitted, and apply removed the worktree while a process held it as its working directory.
  - Every check is a point in time, and the script takes no lock. The live-process gate reads the process table and the open-file list at the start of the run and, in apply mode, once more for each item just before the removal. It does not detect a process that starts after that reading, or a commit made after the check of its gate and before the removal.
  - The uncommitted-change gate passes an ignored entry that the script's allowlist names. The allowlist matches paths, not content: an ignored file inside an allowlisted path is not examined and is deleted with the worktree, except where that directory holds a nested repository (a `.git` or an `objects` entry). The gate neutralizes the index flags and the settings that hide untracked files or submodule changes. Other Git settings that change how files are compared are not neutralized and not verified.
  - Git itself refuses, at the moment of deletion, a branch that any worktree has checked out, and it deletes a symbolic ref itself and never its target. An independent audit of commit 5a227fd measured an exception: a branch name that became a symbolic ref after another worktree took the branch is not protected. `git branch -d` deleted the alias, the canonical branch that it named stayed, and the HEAD of the other worktree no longer resolved. This held when the substitution came before the listing after the removal and when it came immediately before the deletion.
  - `git branch -d` also refuses a tip that the branch's upstream does not contain (the repository's HEAD, for a branch without upstream). The upstream, or the HEAD for a branch without one, decides; the repository's own main does not. In the audit, a tip that the script verified in `origin/main` was refused when that upstream or HEAD did not contain it, also when the repository's main contained it, and was deleted when it did contain it, also when the repository's main was behind `origin/main`.
  - The script reads the branch tip once more immediately before the call. A tip that moves after that read to a commit that the upstream (or the HEAD) contains is deleted. The audit measured a consequence: a branch configured with itself as its upstream was deleted when its tip moved in that interval to a new commit that `origin/main` does not contain. No ref then contained that commit, and the reflog of the branch was gone. The commit object was still present afterwards and can be found by its SHA; the script runs no garbage collection, and how long the object survives was not measured.
  - After the deletion the script lists the local configuration keys (`git config --local`), and a `branch.NAME` section that is listed there and that `git branch -d` left behind is removed by the script. A section that comes from an included configuration file is not listed: the script does not remove it and prints no leftover. A failure of the removal is printed as a leftover and changes neither the exit code nor the skipped list. A failure of the key listing is printed as a leftover too; the script exited 0.
- A partial outcome is possible. After `git worktree remove` succeeds, the worktree is gone even when the script does not delete the branch. If the branch no longer exists, it is already gone. If the branch tip has changed at the re-check after the removal, the branch stays. If another worktree has the branch checked out, the branch stays (not when the branch name became a symbolic ref, see the limits). If `git branch -d` refuses, the branch stays; the script reports the refusal with Git's message, also when the tip is in `origin/main` and the upstream (or the HEAD, for a branch without upstream) does not contain it. In each of these four cases, the script reports a SKIP for the branch and exits 0. A check of the branch after the removal that cannot run (a Git command exits non-zero, the list of worktrees is empty, or its filter fails) is not a pass: the branch stays, and the script reports a SKIP.

## Key words

MUST, MUST NOT, SHOULD, SHOULD NOT, and MAY have the meaning that RFC 2119
gives them. An imperative sentence that states an obligation without a key
word is a MUST.

| Key word | Meaning |
|---|---|
| MUST, MUST NOT | An absolute requirement or prohibition. |
| SHOULD, SHOULD NOT | A requirement that you MAY set aside only for a valid, stated reason. |
| MAY | An option. |

## Text rules

| ID | Rule |
|---|---|
| TX-1 | Documentation MUST live in Git as Markdown and pass the repository's hooks and CI. |
| TX-2 | A document MUST have one type: reference, explanation, how-to, or tutorial. |
| TX-3 | A document SHOULD use fixed headings, fields, tables, and stable IDs. A field SHOULD replace prose that adds nothing. |
| TX-4 | A fact MUST live in one place. Other places link to it. |
| TX-5 | An obligation MUST use a key word. |
| TX-6 | A rule states the obligation and its condition. Use the shortest text that keeps the meaning. A document MUST NOT carry history, motivation, or a repeated fact; Git and the ADRs hold them. The ADR sections of DR-7 and the `Found` and `Source` lines of BL-3 are the exceptions. |
| TX-7 | The reader and user of every tool, document, and repository artifact is an AI agent. The design criterion is that an agent finds the artifact, reads it without ambiguity, and acts correctly. This rule does not authorize deleting, rewriting, or converting an existing artifact. Conversation with the Owner is in Russian (LG-2). |
| TX-8 | Text that you add or change in an ADR, `SPEC.md`, `README.md`, `docs/PROJECT.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, or `docs/BACKLOG.md` MUST meet four conditions. (1) A statement about system state or behavior MUST name the operation that shows it (a condition, a command or query, and the expected result), or say "not verified". (2) A word that judges, such as "reliable", "safe", or "complete", MUST NOT appear without a criterion that an operation can check. (3) A term MUST be defined by the procedure that identifies it. (4) "Done" and each acceptance criterion MUST be a condition that a command can check, except a requirement that no command can check: it names its source (the Owner's judgment or a paid run) and takes a status under SP-11. The operation that shows a statement MAY be named once in a reference document. An ADR then cites that document by path instead of repeating the operation; the citation meets condition (1) and the command label of DR-9, so the ADR stays within DR-8. A reviewer enforces these conditions by asking, for each statement, "which operation shows this?". The DocOps checker does not enforce them: no entry of `checks` in the output of `scripts/docops.py check` evaluates them. TX-1 to TX-7 still apply. These conditions do not require you to rewrite existing text, and a Constitution changes only as "How a rule changes" says. |

## Decision records

| ID | Rule |
|---|---|
| DR-1 | One decision MUST have one file, `docs/adr/NNNN-<slug>.md`. |
| DR-2 | Numbers are sequential per repository. You MUST NOT reuse or renumber them. Before you assign a number, list the ADR numbers on `origin/main`, in every local branch, and in every worktree. |
| DR-3 | `status` is one of `Proposed`, `Accepted`, `Deprecated`, `Superseded`. Editing an Accepted ADR does not set `Superseded`: supersession shows through the `superseded_by` field (DR-5). |
| DR-4 | An ADR that has never been in the default branch MAY be edited freely, including its Decision. "The default branch" is the remote one. An ADR has never been there when `git log origin/HEAD -- docs/adr/NNNN-<slug>.md` exits 0 and prints nothing after a fetch; if the command fails, treat the ADR as having been there. Once an ADR has been there, you MAY edit an Accepted one in place only to correct the record without changing what was decided: fix an error, remove content that is not part of the decision, or fix wording, or, under DR-5, the `superseded_by` field. The Decision section MUST keep its meaning, and the status MUST NOT change. If you cannot show that the Decision section keeps its meaning, write a new ADR that supersedes the old one. A changed decision of such an ADR always needs a new superseding ADR. The commit message states what the edit corrected. |
| DR-5 | The new ADR sets `supersedes`. A further permitted edit of an Accepted ADR is its `superseded_by` field, which is cross-reference metadata, made by the change that adds an ADR that supersedes it in full. The old `status` and body stay as accepted. |
| DR-6 | A new ADR MAY supersede one point of an Accepted ADR. It names the point. The supersession does not edit the older ADR, `superseded_by` included, and the older ADR stays `Accepted`. The new ADR prevails on that point. |
| DR-7 | A new ADR MUST have the sections Status (a `Status:` line is enough), Context & Constraints, Decision, Alternatives & Rationale, Consequences, Confirmation & Revisit, Source, and the metadata fields of the repository's latest Accepted ADR, if it has any. Source names the session, including an undocumented earlier session formalized after the fact, and any external AI cross-check. Do not migrate existing ADRs to a new shape. Alternatives & Rationale states why each rejected option was rejected. Confirmation & Revisit states how the decision was verified, if verification is meaningful for it, and the grounds to revisit it. |
| DR-8 | An ADR SHOULD fit on one to two pages. Split a longer one: it holds more than one decision. |
| DR-9 | An ADR MUST NOT contain a specification, an acceptance-criteria list, a test list, a command list, or a snapshot of repository state. Decision MUST NOT hold a commit-bound fact (a count, hash, line number, or a path that is not the subject of the decision). Context & Constraints holds an observation the decision depends on. Confirmation & Revisit holds confirmation evidence. Label each with its command and commit. A command that prints removed text is evidence and is allowed. Put any other snapshot in the commit message. State a claim about repository state only with its command or source. |
| DR-10 | When canon gives a sufficient basis for one outcome, decide, and write the ADR in the change that implements the decision. This includes a decision about the component list or the phase order. Otherwise the decision is the Owner's (WR-2, "ADR acceptance"). A decision about a Constitution is never an agent's: it is always an explicit Owner question (WR-13). |
| DR-11 | `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, and `docs/CONSTITUTION.md` MUST NOT cite an ADR by number. Describe the outcome. `docs/BACKLOG.md` MAY cite ADR numbers. |
| DR-12 | Where an index generator exists, regenerate `docs/adr/ADR-INDEX.md` in the change that adds or edits an ADR. You MUST NOT edit a generated index by hand. Wire the generator into the workflow that adds or edits ADRs. Track a missing or unwired generator as a BACKLOG entry. Without a generator, update the index by hand, as part of the ADR write, in the same change. Fix a wrong index in the generator or in the ADR. A repository that holds no index MAY skip it. |
| DR-13 | You MUST NOT delete an ADR file without a separate Owner authorization. |
| DR-14 | When you create a new version of an architectural alternative, keep the previous version. Removing a version is a separate decision. |

## Commit messages

| ID | Rule |
|---|---|
| CT-1 | A commit that closes a BACKLOG entry MUST carry `Closes: B-NNN`, one trailer line per entry. |
| CT-2 | All trailers MUST form one contiguous block at the end of the message, with no blank line inside it. Add them with `git commit --trailer`. |
| CT-3 | Read trailers with Git's parser (`git log --format="%(trailers:key=Closes,valueonly)"`), never with a text search. A mention of an entry elsewhere in the message is not a closure. |
| CT-4 | A trailer or a commit does not prove that a criterion is met. The proof is a check result proportionate to the criterion. For a simple criterion, a passing test or a directly observed result is enough. |
| CT-5 | A commit that changes code, a workflow, a configuration, or documentation content MUST have a body of one `Why:` line (the reason for the change) and one `Effect:` line (what changes in the system), before the trailers. If the task and the code do not give the reason, write `Why: not stated in the task.` A typo fix, a formatting-only change, or a merge of generated data MAY have a one-line message. |

## Working rules

| ID | Rule |
|---|---|
| WR-1 | Decide an ordinary technical or architectural question yourself when canon (this file, the Constitution, the ADRs, the code, the task) gives a sufficient basis. Report the choice. A decision clearly inside the task's scope with a defensible default also proceeds, with a report. |
| WR-2 | Stop and ask the Owner one specific question when the task admits principally different results (not different implementation details of the same result) and canon gives no basis to choose, when the work reaches outside the task's scope, or when documents conflict and "Where the rules live" does not resolve it. How large the decision feels is not a trigger. Example: "add JSON export" needs no question; "choose JSON, CSV, or a custom format" with nothing favoring one does, because it is a goal choice and an invented answer invents intent. |
| WR-3 | Present an architectural fork to the Owner as two or three options in a table: pros, cons, risks. |
| WR-4 | When a task makes `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `README.md`, or an ordinary fact in `docs/BACKLOG.md` stale, update the document directly in the same task. Closing a BACKLOG entry follows WR-5. |
| WR-5 | Close a BACKLOG entry yourself, without asking the Owner, when every step of its checklist is done and a check result or a read result shows it (CT-4). A step that names an Owner decision is done only when the Owner has made that decision. Add the trailer `Closes: B-NNN` (CT-1) to the commit that completes the entry. Leave open an entry that the work completes only in part, and an entry without a checklist, and note what is done; BL-2 governs the split of an entry. You MUST NOT decide by yourself that a session is over. |
| WR-6 | Test-driven development is not a blanket requirement. Write the test first when inspection cannot cheaply verify correctness, when a wrong implementation is expensive to discover later, or when the mechanism's whole job is a judgment or a trigger under specific conditions, so that "does it trigger" is the central risk (for example a discovery, parsing, classification, or gating function). Confirm that the test fails for the right reason, then implement. State the reasoning for the test-first decision in the report. |
| WR-7 | Run sensitive operations (`git push`, token revocation, deleting a lock or temp file that another process may depend on) only from Claude Code on the real machine, never from a sandboxed or browser environment. |
| WR-8 | Before you add a component or capability, search for an existing one: the code, `docs/adr/`, the package registry, GitHub. Do not guess from memory. A one-line note of what you checked and found is enough; a bare "I confirmed nothing exists" is not. |
| WR-9 | Before a diff that changes operation state, success or failure semantics, a threshold, or prompt or instruction structure, search the whole codebase for related references. |
| WR-10 | State uncertainty as uncertainty, in plain words and not as a tag buried in the text. Label a hypothesis as a hypothesis. When you assess whether a safe option exists (a dry run, a preview, a safe test) and none does, state that as the first finding. Do not substitute an unrequested workaround. |
| WR-11 | Draft every prompt or package for an external review or an external AI cross-check, the package at a stop of SP-9 included, neutrally. It holds only: the folder and the branch; the commit range; the document under review, as its text or its path; facts that a command or a file shows, the commands with their literal output, the open findings, and the limits of the evidence; the author's statuses, marked as the author's claim (SP-9); the Owner's original requirements, as the source; a decision that the Owner or the Architect has already made, as scope, entered after it was made and not put to the reviewer for approval; open questions, each with its alternatives developed equally; and, in a package, the first line that SP-9 requires. It tells the reviewer to read the diff, or the document under review, before any package of the author, and to treat the package as a claim to check. It MUST NOT contain, for a question that the reviewer assesses, a stated position of the Owner or the project, or the word "settled" or "already decided"; an expected result of the review; a hint at which finding is wanted; or an earlier reviewer's findings named as categories to check. |
| WR-12 | A task for Claude Code MUST state its scope (specific files or paths, not only a topic), what is out of scope, what must not be touched, and the exact report format. A read-only task MUST be labelled read-only; on ambiguity it stops and reports and does not guess. The result is command output or the task's final report. No permanent file or planning layer is required unless the existing workflow requires one. |
| WR-13 | The task prompt is the approval. A task for Claude Code states its scope (WR-12). Inside that scope, write, edit, delete, and move files, and make a local commit, without a per-action question. Before a commit, check the full diff and run the prescribed checks. A commit with MEDIUM or LOW findings is allowed when the report lists them: a local commit saves state and does not mean readiness. A BLOCKER or HIGH finding blocks a commit (RV-7), and a review gate that the Owner requires before a commit still applies. A blocking hook still blocks; never bypass a hook. Outside the scope, stop and ask one question (WR-2). These actions always need an explicit question: token revocation, deleting a file that another process may depend on (WR-7), and any edit of a Constitution ("How a rule changes"). Deleting an ADR file follows DR-13. An edit of `.tooltempest.lock` follows the consumer contract: a task prompt that names a repin authorizes it under the conditions stated there, and the contract names the cases that need a question. Put a question in this form: `[ЗАПРОС] Действие: X. Путь: Y. Подтвердить? (Y/n)`. |
| WR-14 | Any `git push` needs a separate explicit permission of the Owner. Ask only after the mandatory checks pass and the external review (SP-9) of the change set has returned its verdict. Write the request in Russian and state what exactly will be published, which checks passed, and which risks remain. If a mandatory check fails or the evidence is insufficient, push is forbidden and you do not ask. A status of PARTIALLY VERIFIED under which RV-12 allows a push request is not insufficient evidence. The permission covers only the change set that you showed; a changed set needs a new permission. The permission authorizes publication; it does not confirm technical correctness. The session MUST NOT push, MUST NOT merge the task's work into another branch, and MUST NOT merge a pull request: the Owner publishes, with the word `отправляю`, after the external review. The merge ban does not cover updating a local clone from `origin` by fast-forward only: that is not publication and is not forbidden. |
| WR-16 | To verify an instruction-only change, check the links, the scope, the exact diff, and `git diff --check`. You MUST NOT run a production entry point, dispatch a workflow, or call a live external service to validate instruction text. |
| WR-17 | An instruction-only task MUST NOT change settings, permissions, hooks, or MCP configuration. |
| WR-18 | Reuse the installed shared skills. You MUST NOT copy a skill's procedure into a project agent, or add a second skill for the same procedure. |
| WR-20 | These cases always go to the Owner as an explicit question, whatever the evidence, because canon gives no basis (WR-1) to decide them: a destructive, irreversible, or security-sensitive action; a change to an external or public contract; a change of scope; cost or money; the use of an external AI or API that may charge; a change of project direction. Gather the facts, then present the options and their consequences (WR-3). A task prompt approves an action of these cases only where WR-13 allows a task prompt to approve it. The actions that WR-13 lists as always needing an explicit question need that question even when the task prompt names them. |
| WR-21 | You MUST NOT switch the model or the authentication method of a cost-sensitive operation without asking. |
| WR-22 | An important result (a prompt, a text, an instruction, a decision, a report, a configuration, or a generated artifact) MUST NOT exist only in terminal output. Save it where the project provides for it. |
| WR-23 | Verify from evidence every fact that a task text asserts about the target before you rely on it, and report a fact that is wrong. Label each fact that you have not verified `Unknown`; in a task for an executor, tell it to verify that fact first. |
| WR-24 | A task that you delegate holds one decision boundary, not a chain of micro-prompts: the goal, the outcomes, the constraints, the invariants, and the acceptance criteria. Do not prescribe functions, commands, or steps that the executor can determine from the repository; the paths that WR-12 requires are always given. State a conflict rule and a fallback for every foreseeable absence ("if X does not exist, do Y, and do not ask"), and a review-pass limit (RV-7). |
| WR-25 | In a repository where the code check is installed, an agent MUST NOT change `codecheck.enabled`, run the install step, edit the installed state or the hook, or push past the hook; only the Owner does these. Where the installed `codecheck/run` has the `changed` command, an agent MUST NOT report work that changed Python files as done while that command reports breakage or gives no result; with the check off, the report says so. A blocking rule is added or removed only by the Owner's decision; an agent records a missed breakage or a false block in `docs/code-check-cases.md`. |

## Review and verification

| ID | Rule |
|---|---|
| RV-1 | A report MUST name the entry mode of the work, and state the commands run, their literal output, the commit SHA when a commit was made, and that every "do not touch" item is untouched. "Done" or "tests pass" without output is not a report. Ask for the literal output before you treat a task as verified. |
| RV-2 | Whatever the entry mode, after a change, compare the final state with the starting state and run the checks that apply. Depth follows the size, scope, and risk of the change. A small local edit names the areas it touched and the material checks it did not run, and needs no table of all document categories. A change to architecture, an interface, configuration, several repositories, or irreversible state checks the relevant dependencies and documents, and edits only those that became wrong. No heavy report per task. When the DocOps checker blocks a commit or a push with `IMPACT_REPORT_REQUIRED`, do what its message says: assess the change, update the affected documents or record the reason, write the impact report to the path in the message (the Git directory, not a tracked file; `skills/doc-sync/SKILL.md` shows the format), and repeat the action: you repeat a blocked commit; a push is the Owner's (WR-14). |
| RV-3 | Use four results: PASS (confirmed), FAIL (confirmed failure), SKIP (not run or not runnable, with the reason), N/A (justified inapplicability). A check that did not run is never a PASS. |
| RV-4 | Report separately: tests and checks, document impact, substantive review, acceptance of the stated criteria, publication, Owner acceptance. |
| RV-5 | Evidence stays valid until a later change touches what it covers. Re-check only that part. |
| RV-6 | After you migrate or rewrite a document, verify and report, as a separate step: re-read the original and confirm that every fact, decision, obligation, and open question has a home; the document follows its format in this file; no two documents contradict each other. |
| RV-7 | A review finding is HIGH only when you can state this chain: (1) the concrete defect; (2) who or what relies on it; (3) the specific wrong action that an agent or a consumer takes because of it, and the cost of that action. Qualifying actions: a push without the Owner's permission, a bypass of a review gate or a hook, the deletion of a file that another process depends on, a secret exposure, a consumer breakage, and the loss of an obligation that has a mechanism or an incident cost and has no other record. A false statement, a contradiction between documents, or a wrong cross-reference without that chain is MEDIUM. A BLOCKER or HIGH finding blocks a commit. MEDIUM and LOW findings never block a commit; list them in the report. After a HIGH fix, a re-review covers only the changed lines. A change that fixes only MEDIUM or LOW findings needs no re-review. The budget is two review passes per repository and per task; where SP-6 splits the task, each sprint has its own budget of two passes. A pass of the external review (SP-9) does not count against it. When the second pass still returns a BLOCKER or HIGH finding, stop, report, and do not commit. |
| RV-8 | The review severity levels are BLOCKER, HIGH, MEDIUM, and LOW. A BLOCKER or HIGH finding blocks a commit; a MEDIUM or LOW finding never does (RV-7). HIGH needs the chain of RV-7. A finding that is neither BLOCKER nor HIGH is MEDIUM or LOW, and both are advisory. A reviewer template MUST reference this rule and MUST NOT define the levels a second time. |
| RV-9 | A mandatory criterion that no evidence shows (no command output, no read result) is NOT VERIFIED. That blocks the claim that the task is ready and any push request (WR-14); it does not block a local commit (WR-13). A reviewer PASS or a review-gate PASS does not prove that the requirements are covered. |
| RV-10 | A behavioral defect needs a regression test that fails against the code before the fix and passes after it. If a safe reproduction is not available, the fix is NOT VERIFIED. Verification stays proportionate to risk (RV-2); a nonbehavioral edit needs no regression test. |
| RV-11 | A commit that changes only Markdown documentation that no agent reads as an instruction (ADRs, a README, a reference or explanation document) needs no independent review. Run the repository's documentation checks and `git diff --check` instead, and report their output. This does not apply to an instruction or configuration file that changes behavior (this file, a Constitution, an entry point, a skill, a rule, a hook, a setting), to a specification that tooling reads, to a manifest, a schema, or code, or to a commit that mixes them with documentation. When in doubt, review. |
| RV-12 | A claim that a requirement is verified MUST rest on records that a tool wrote, not on text that an agent wrote. Operational evidence: each mandatory check (a command of the repository's `.evidence-checks` list) passed on this tree and, for a behavioral change (any change except one that only edits Markdown documentation of the kind RV-11 lists), also failed on an earlier tree (`scripts/evidence.py gate`). Existential evidence: the repository's existing CI on this commit, cited with its workflow, job and SHA. The reviewer assigns the status (VERIFIED, PARTIALLY VERIFIED, NOT VERIFIED, NOT APPLICABLE) of a requirement from the records; the results of RV-3 grade a single check. A record proves that the command ran on this tree; it does not prove that the command tests the requirement, and the reviewer checks that and the completeness of the requirements. Without a green record the status is NOT VERIFIED. Without a red record for a behavioral change, or without the CI evidence, it MUST NOT exceed PARTIALLY VERIFIED. A "done" claim without the literal output of `scripts/evidence.py gate` is NOT VERIFIED. That output, pasted into a report, is not a record: the reviewer runs `scripts/evidence.py gate` on the same commit in a work tree that shares the Git directory of the one where `run` ran (records are not tracked and are not pushed) and assigns the status from that run. A push request under PARTIALLY VERIFIED is allowed, because CI evidence exists only after the push. Until a repository adds its own `.evidence-checks` list, statuses in that repository are assigned by the reviewer under RV-9 and RV-10 as before. |
| RV-13 | When a rule, a procedure, a specification, or the Owner requires an external review, the session MUST launch the independent reviewer itself, receive the verdict from the reviewer, check the findings, and report to the Owner the results and the decisions that need the Owner. The launch MUST be read-only, carry a neutral request (WR-11), and use an existing subscription of the Owner, never a paid API; such a launch is not a case of WR-20 and needs no separate permission. The verdict covers only the version that the reviewer read (RV-5). Ask the Owner to launch or relay the review only when the Owner decides so, or when a failed operation shows that the session cannot launch it; name that operation and its result. Without a verdict the review is not done. The launch gives no permission to push (WR-14), to change a goal, or to run `/spec` (SP-2). It changes no stop, no pass limit (RV-7, SP-10), and no decision that is the Owner's. A review procedure of a repository keeps its reviewer, stages and gates. |

## Documentation maintenance

These rules apply when you create or change a document or an instruction.

- Read the sources that the task touches, and no others beyond the session-start reading order.
- Update the existing authoritative document before you create a new one.
- A rule has one owner. Refer to it by its Rule ID, or by file and section when it has no ID. You MUST NOT create a registry of rules, or an ID only to refer to a rule. A new rule takes its ID as "How a rule changes" says.
- A rule you add or change states behavior. It MUST NOT state a fact that is specific to one version, tool, connector, interface, API, platform, or current configuration. Put that fact in the skill, reference document, or project instruction that owns it.
- A new or changed mandatory instruction states who acts, the trigger, the required or prohibited action, whose permission is required, the scope and conditions, and the exceptions. State a field only where it applies.
- Before you finish, check the change against the rule's owner and its direct consumers. Fix every defect that the change itself introduces.
- Report an inconsistency that was there before your change and lies outside its scope. Start no repair cycle for it.
- You MUST NOT change an Owner goal, an Owner priority, or an Owner-managed status.
- An ADR is also required for a significant decision that is hard to reverse, and for a change to a shared contract, in addition to the triggers of DR-10 and "How a rule changes". Touching several repositories does not by itself need an ADR.
- An independent review is mandatory only for a change of authority, a hook, security, an external contract, or a critical cross-repository interface. This sets the universal minimum. It does not reduce a review that the Owner or the workspace requires (WR-13).

| Document | Update trigger |
|---|---|
| `docs/BACKLOG.md` | BL-3 for the entry fields; WR-4 for a stale ordinary fact; WR-5 for closure |
| `CURRENT_MISSION.md` | MC-4 and MC-5 |
| `docs/ARCHITECTURE.md` | WR-4 and AR-7 |
| `docs/CONSTITUTION.md` and other operational rules | "How a rule changes" |
| `docs/adr/` | DR-10 and the ADR bullet above |

## Mission card

These rules apply to a repository that holds `CURRENT_MISSION.md` in its root.

| ID | Rule |
|---|---|
| MC-1 | The card holds one active workstream in the fields `GOAL`, `NOW`, `CURRENT STEP`, `DONE WHEN`, `IN SCOPE`, `OUT OF SCOPE`, `BLOCKERS`, `STATUS`. `STATUS` is `ACTIVE` while the work runs and `DONE` when `DONE WHEN` is met. |
| MC-2 | `GOAL` cites a stable ID from `SYSTEM_GOALS.md`, and the hash of the goals commit that it was read at, in a line `Goals commit:` of `GOAL`, in addition to the fields of MC-1. The card holds no goals version and MUST NOT copy goal text. |
| MC-3 | You MUST NOT rewrite the goal registry, mark a goal `ACHIEVED`, or choose a successor goal. Write a possible achievement as a question for the Owner. |
| MC-4 | A new issue or idea enters the mission only when `DONE WHEN` requires it or the Owner adds it to `IN SCOPE`. Otherwise record it in `docs/BACKLOG.md` and continue. |
| MC-5 | Only the Owner switches the active task, at any time. The explicit switch reconciles `CURRENT_MISSION.md`; never re-interpret the scope silently in mid-session. |
| MC-6 | Meeting `DONE WHEN` sets `STATUS` to `DONE`. It does not mean that the goal is achieved. |

## Goal registry

The Owner's goal registry is `SYSTEM_GOALS.md` in `mikkiola/goals`. The two blocks below are copied byte for byte from its sections "Rules" and "Delete a goal". In the blocks, "this file" means the registry file, and "the Owner's reminder below" means the reminder section of that file. Where the copy and the registry file differ, the registry file wins.

### Rules

- Append a new goal at the end of the file.
- When the direction changes or a goal needs to grow, rewrite or extend the existing goal. Do not create a new one.
- Do not write counters in this file: no number of goals, no version, no "next ID" field.
- Give each goal an ID that is a sequential number. The next ID is one more than the highest ID that appears anywhere in the Git history of this file. Never reuse an ID.
- Enter into this file only text that the Owner approved. The architect, ChatGPT, or the Owner can draft the text.
- A goal can come from Brain maps and atoms, from system backlogs, or from ADRs. A goal can link to an ADR.
- Every goal has a global effect. The Owner recognizes and confirms that effect before the goal enters this file.
- When you draft a goal, check it against the Owner's reminder below. Tell the Owner which points the draft leaves open. Do not turn the points into required fields.
- Anyone who can read goals, tasks, backlogs, and other system documents can propose a link between a goal and a task or mission. A link takes effect only after the Owner agrees.

### Delete a goal

1. Delete the goal from this file.
2. Never reuse its ID.
3. Keep the history in Git. Do not create an archive.
4. Search the system's documents for the ID. Delete or replace each reference that is no longer valid. A replacement is a link and needs the Owner's agreement.
5. Record the deletion in one commit.

## Document formats

### ARCHITECTURE

| ID | Rule |
|---|---|
| AR-1 | One table, one row per component, with the columns `Component`, `Status`, `Depends on`, `Validation`, `Commit`. `Depends on` names components, not prose. |
| AR-2 | `Status` is `Implemented`, `Not started`, or a stated fraction or caveat. "In progress" alone is not a status. |
| AR-3 | `Validation` names what confirms that the component works: a test suite, a count of live cases, a run on real data. "Should work" and "looks correct" are not validation. |
| AR-4 | `Commit` holds the SHA that produced the current state. For vendored source, give the source commit and the vendoring commit. |
| AR-5 | Two more tables are allowed: `Repo`, `Contains`; and `Component`, `Model or service`. |
| AR-6 | Table cells only, no prose sections. State this at the top, in a preamble of at most five lines. |
| AR-7 | Every row MUST be true now. Change the row; do not add a second one. |
| AR-8 | A change to a component directory without a change to `docs/ARCHITECTURE.md` in the same push SHOULD trigger at least a warning from a check. |

### ROADMAP

| ID | Rule |
|---|---|
| RM-1 | One table `Phase`, `Status`. `Status` is `Closed`, `Not started`, or a specific blocked or unblocked state. It MUST agree with the rest of the file. |
| RM-2 | A current pointer: where work stands and what a session can pull next. Short prose is allowed here. |
| RM-3 | One table `Phase or Component`, `Depends on`, consistent with `docs/ARCHITECTURE.md`. Use a diagram only for a flow that a table cannot hold. |
| RM-4 | Open decisions are one line that points to the section "Owner decisions needed" of `docs/BACKLOG.md`. |
| RM-5 | Items have no IDs. An item that is concrete enough to start moves to `docs/BACKLOG.md`, and the roadmap keeps a one-line pointer to its phase. |

### BACKLOG

| ID | Rule |
|---|---|
| BL-1 | An entry has a stable ID `[B-NNN]` on its heading or bullet line. IDs are sequential and survive retitling. You MUST NOT reuse or renumber them. |
| BL-2 | When the scope of an entry changes so that its ID no longer describes it, close the entry and open a new one. Resolve the original with a note that explains the split, names the IDs of the new entries, and rests on what the entry's own text established, not on unverifiable external material. |
| BL-3 | An entry states a priority `P0` to `P3` or an equivalent scheme, a `Found:` line (date and context), the problem in enough detail for a reader with no other context, the next steps as a checklist or the stated reason for deferral, and a `**Source.**` line. Priorities are consistent across the file, and the file is sorted or grep-able by priority. |
| BL-4 | An entry whose content an external AI or an earlier session contributed, and that was not verified against the repository, MUST say so. It MUST NOT present that content as established fact. |
| BL-5 | A closed entry carries `— RESOLVED` in its title, and its closing commit carries the trailer of CT-1. |
| BL-6 | Fix a wrong closure with an ordinary follow-up commit. |

### PROJECT

| ID | Rule |
|---|---|
| PR-1 | The sections, in order: System Goal, System Outcome, Current vs. Target, Definition of Done, Boundary statements. System Goal is one paragraph that states what the system does and for whom, in outcome terms. Current vs. Target is coarse and links to `docs/ARCHITECTURE.md` and `docs/ROADMAP.md`. |
| PR-2 | System Outcome states the narrowest outcome that the system can prove by its own operation, precisely enough to exclude claims it cannot verify, and says what it cannot prove. |
| PR-3 | The Definition of Done is one bar for every target unit. Adding a unit MUST NOT require rewriting it. Which units meet it, and their status, live in `docs/ARCHITECTURE.md` and `docs/ROADMAP.md`. |
| PR-4 | Each boundary statement names one adjacent system and states that this repository does not implement, track, or duplicate its goal model, data, or state. A task on that concern belongs in the other system's repository. |
| PR-5 | `docs/PROJECT.md` MUST NOT change as a side effect of routine work. Only an Owner-directed change edits it. DR-10 does not apply to it. |

### SPEC

| ID | Rule |
|---|---|
| SP-1 | A repository has one project SPEC, the root `SPEC.md`. No repository has its own SPEC lifecycle. The DocOps checker always evaluates the root `SPEC.md`, with or without a policy file. A `/spec` session overwrites it, and creates or updates only that file. Its history is `git log -- SPEC.md`. |
| SP-2 | `/spec` runs only on the Owner's explicit command. Use it for an architectural decision or for work that reading the result cannot verify, not for prose, drafts, or brainstorms. |
| SP-3 | A SPEC that stays in the repository between tasks declares `spec-state: idle` in its frontmatter. |
| SP-4 | Another SPEC file exists only through an entry in `.docops-policy.json`: a registered active track, or a listed non-active file with its exact path and a reason. |
| SP-5 | Having no active SPEC is a normal state. It never permits skipping a safety, confirmation, review, or verification rule. Do not invent milestones for an absent or idle SPEC. |
| SP-6 | Work on a SPEC has two phases. Analysis and design run once for the task. Development, tests, and review run in sprints inside the root SPEC (SP-1). A sprint is a group of consecutive `## Milestones` items that one review closes. A level-3 heading `Sprint N` opens each sprint. Each item stays a separate unit with its own risk label (SP-8). |
| SP-7 | A task MUST have an active SPEC when it has two or more sprints, touches a high-risk class (SP-8), or leaves a contract that outlives the task: an interface, format, or rule that a later task or another repository relies on after the task closes. These three conditions do not apply to work that SP-2 excludes from `/spec` (prose, drafts, brainstorms); such work uses a task text under WR-12 and WR-24. Any other task needs no SPEC and uses a Plan Mode handoff: a task text under WR-12 and WR-24. The session does not start `/spec`: it names the condition that holds and waits for the Owner's command (SP-2). |
| SP-8 | Each `## Milestones` item carries a risk label at the end of its checkbox line: `(risk: high)` or `(risk: low)`. High: the item writes Owner data or a database; touches shared state or concurrent edits; touches secrets or access; spends on an API; publishes externally; takes an irreversible action; adds a rule or a contract; or handles untrusted input. Low: texts and documents, tests, small code without side effects, read-only settings. An item that matches a high class is high, even when it also matches a low class. When you are unsure, label it high. Only the Owner lowers a label; the reviewer MAY raise one. A sprint is high when any of its items is high. A sprint also becomes high when the reviewer returns a BLOCKER or HIGH finding on two consecutive passes of that sprint (RV-7). |
| SP-9 | The work on a SPEC has these stops: (1) after the analysis (SP-14); (2) after the design of a part that has no design yet; (3) at the end of each high sprint; (4) at the final acceptance (SP-16), which is the same stop as the review before a push request (WR-14); (5) when RV-7 halts a sprint because two consecutive passes of it returned a BLOCKER or HIGH finding: the session does not commit, and the Owner decides; (6) when the design proves wrong, with the report of SP-12. The session launches the external review at stops 1 to 4 (RV-13). Between stops the session starts the next sprint itself. A low sprint ends with a reviewer pass (RV-7) and the evidence records of RV-12, and has no stop. At stops 1 to 5 the session writes a package under WR-11. Its first line states why the stop happened and what to do after the verdict, or at stop 5 the decision that the Owner makes. The package then holds the commit range, each requirement with its status (RV-12, SP-11), the commands with their literal output, the open findings, and the limits of the evidence. At a stop after the analysis, it holds the result of the analysis (SP-14), as its text or, when it is a file, as its path, and the limits of the evidence. At a stop after the design, it holds the path of the document, the requirements and the open decisions, and the limits of the evidence. At these two stops a field of the package that has no content yet is omitted. A status in a package is the author's claim; the reviewer assigns its own. These package rules apply at every stop for the review before a push request (WR-14), including that stop in a task without a SPEC. |
| SP-10 | The design gets up to two passes of the external review. A sprint gets one pass, and a second pass only after the first returned a BLOCKER or HIGH finding (RV-7). |
| SP-11 | A SPEC holds one table under `## Acceptance` with the columns `Requirement`, `Check command`, and `Expected result`, one row per requirement ID. A row checks that the promised function works as the Owner would see it; a green unit test alone does not complete a row. A test MAY carry the requirement ID in its name, with `-` written as `_` (`R-05` in `test_R_05_<what>`); this is not an obligation, nothing checks it, and existing tests are not renamed. A requirement that has a check command takes its status under RV-12. A requirement that no command checks (a paid model run, the Owner's judgment) names that source in `Check command`; its status, in the sprint report and the package (SP-9), is MET, PARTIALLY MET, NOT MET, or UNKNOWN. MET, PARTIALLY MET, and NOT MET state whether the requirement is satisfied, not the strength of its evidence under RV-12. UNKNOWN is NOT VERIFIED under RV-9. |
| SP-12 | When the design proves wrong, the session stops and reports facts: which requirement or decision does not work, the command or code lines that show it, and which goal item it affects. The first line of the report follows the first-line rule of SP-9, as at stop 5: why the stop happened and the decision that the Owner makes. It does not edit the SPEC. The Architect writes the analysis, which ends in an exact decision and the exact text of the SPEC amendment. After the Owner approves it, the external review checks only that amendment. Sprints not yet done are revised; a finished sprint is redone only when the amendment affects it. An Owner decision that the project already records enters the SPEC under `## Owner Decisions` and names its source (TX-4), and the external review sees its diff. |
| SP-13 | After each sprint the report states the token spend of development and of review, taken from the session data. Where the session data does not show it, write UNKNOWN. |
| SP-14 | Analysis is the first step of the work on a SPEC and runs once per task (SP-6). It comes before `/spec` and the design. Its result states the goal of the task, the requirements, the success criteria, each with how it is checked, and the open decisions. Its form is not prescribed: it can be text in the task or a file. Its stop is in SP-9. The analysis gets up to two passes of the external review; the design starts after the verdict of the last of them. |
| SP-15 | A sprint closes with the fixes that its review requires (RV-7), then a local commit on the task branch. Closing a sprint opens no pull request; push and merge follow WR-14. |
| SP-16 | Final acceptance follows the last sprint. The session runs the `## Acceptance` table (SP-11) row by row, each row on the function itself, and reports, for each row, its `Check command`, the literal result, and the status that SP-11 gives the requirement. Where a row checks a step that only the Owner can see, such as a screen or a message, the row names that step and the Owner confirms it. The report has one counter line: `requirements in the SPEC: N; Acceptance rows run: N; requirements without a row: list`. A requirement without a row is NOT VERIFIED (RV-9). Its stop is the stop before a push request (SP-9). Its external review gets exactly one pass. When that pass returns a BLOCKER or HIGH finding, the session makes the fixes, and the Owner decides whether another pass is needed (WR-14). Like the analysis and the design (SP-6), final acceptance runs once per task; the closing of SP-15 repeats for each sprint. |
| SP-17 | A session that saves the goal of one task as a file in a repository, with or without a SPEC for the task (the result of an analysis under SP-14 is one such goal), MUST name the file `docs/goals/<repo>-goal-<topic>-v<X.Y.Z>.md`. The header of the file states the version, which equals the version in the file name, the status, the date, and the source of the Russian text that the Owner approved. The file names a goal of the registry only when the Owner links that goal to the task. An existing goal file with another name takes this form with its next version. |

The `SPEC_STRUCTURE` check of `scripts/docops.py check` evaluates the structure of the SPEC, not its risk labels (SP-8) or whether the Acceptance rows satisfy SP-11; no other entry of `checks` in the output evaluates them either.

The DocOps checker (`scripts/docops.py check`) gives these verdicts on the
SPEC state:

| State | Verdict |
|---|---|
| No `SPEC.md` anywhere and none registered | N/A |
| Root `SPEC.md` with `spec-state: idle` | N/A |
| A SPEC for active work that meets the structural contract | PASS |
| A SPEC for active work that does not meet it | FAIL |
| A tracked `SPEC.md`, at any depth and in any letter case, that is not the root SPEC, a registered track, or a listed non-active file | FAIL, naming the path and the rule. Never skipped silently, never N/A, never PASS. |
| A path in two categories; a duplicate or stale list entry; the root listed as non-active; a non-active entry without a reason; a registered path that is absent or a directory; a track named `root` at another path beside a root `SPEC.md`, when the policy has no root entry | FAIL |
| A corrupted or unreadable SPEC; a checker that is unavailable or did not run | FAIL, or a tool error with no per-check status and a non-zero exit. Never N/A, never PASS. |

## Language

| ID | Rule |
|---|---|
| LG-1 | Documents, ADRs, code, comments, commit messages, and prompts for Claude Code MUST be in English, in Google developer documentation style. The one exception is `SYSTEM_GOALS.md` (see "Canonical documents"), which the Owner maintains in Russian. |
| LG-2 | Conversation with the Owner is in Russian. |
| LG-3 | Product output uses the language of its audience. A Constitution MUST name each such exception. |
| LG-4 | A field label that code matches by exact string keeps its original language. Do not retrofit old files. |

## ToolTempest consumer obligation

`docs/tooltempest/consumer-contract.md` states the obligation and the repin
evidence. It is their single source.
