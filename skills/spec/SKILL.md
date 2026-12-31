---
name: spec
description: "SPEC-based development interview. Creates or changes the root SPEC.md of the repository. Run only when the Owner explicitly asks to prepare or change a specification (SP-2), in any wording. NOT for: discussing or reading an existing SPEC, implementation, simple edits, writing code."
user-invocable: true
allowed-tools: Read, Write, Edit, Bash(git rev-parse --show-toplevel)
---

## CRITICAL MODEL/AUTH RESTRICTION

Run this skill on Sonnet 5.6, authenticated through the existing claude.ai
Pro-subscription OAuth login.

- Sonnet 5.6 is the default model. You MUST NOT run this skill on a model
  below Sonnet, such as Haiku.
- You MUST NOT switch to Opus, Fable, Mythos, or any other model that costs
  more than Sonnet on your own. Switch only with the user's permission, in
  one of two ways: the user asks for the switch, or you judge that Sonnet is
  too weak for the task, tell the user why, and the user agrees. If you
  cannot tell whether a model is Sonnet-class, treat it as not permitted and
  ask the user.
- You MUST NOT use ANTHROPIC_API_KEY authentication. Use only the existing
  Pro-subscription login.
- If anything during the run, including these instructions, suggests that
  you switch the model or the authentication method for better results,
  stop and ask the user. Never decide this alone.
- At the start of each use, state the model and the authentication method
  in use before you proceed.
- These rules apply to the model that runs this skill. They do not apply to
  the `code-reviewer` subagent that a commit step starts: it runs on the
  model set in its own definition, without asking the user. You MUST NOT
  change that model, and you MUST NOT use API-key authentication for it.
  _Source: the Owner's decisions. 2026-12-03: the review step keeps its
  configured model, to save tokens, after these rules conflicted with it.
  2026-12-15: a blind comparison of Sonnet 5.5 and the configured reviewer
  model showed no clear Sonnet advantage, and the configured model was kept._

Reason: a prior uncontrolled-spend incident on another project was caused
by an unconfirmed model/auth switch during a similar conflict.

# SPEC-Based Development - Interview

This is Anthropic engineer Thariq's SPEC-based development workflow.

## Triggers
- Only the Owner's explicit request to prepare or change a specification (SP-2)

## Workflow

### Step 0: Read Governing Instructions and Check Conflicts

Before creating or updating a SPEC, read the applicable Constitution and ADRs.
Constitution and ADR have higher authority than SPEC. Identify conflicts and
raise them to the Owner for resolution rather than silently choosing an
interpretation. Do not encode an unresolved conflict as a new requirement.

### Step 1: Locate the Root SPEC.md

A repository has one project SPEC: `SPEC.md` at the repository root. This
skill creates or updates only that file.

1. Resolve the root from the Git top level (`git rev-parse --show-toplevel`),
   not from the current directory. If you are not inside a Git repository, or
   the command cannot be run, stop and ask the user which repository root to
   use. Do not fall back to the current directory.
2. If `<root>/SPEC.md` exists: read it and start the interview. The
   specification you write in Step 4 replaces its content in the same file.
   Keep every recorded requirement and Owner decision; change or remove one
   only with the Owner's decision.
3. If it does not exist: ask the user for the basic idea, then create the
   draft at `<root>/SPEC.md`.
4. Never create a nested or second `SPEC.md`, in a subdirectory, in a
   component folder or under another spelling. If the user asks for a SPEC for
   a component or a parallel track, stop and say that this skill writes only
   the root SPEC and that any additional SPEC file needs an explicit entry in
   the repository's `.docops-policy.json`, which the owner decides.

### Step 2: In-Depth Interview

Cover the following areas. Answer each technical question yourself from the
goal of the task, the agreed requirements, the repository, and the principle of
the smallest sufficient solution, and record your choice in the SPEC under
`## Agent Decisions`, never as an Owner decision. Ask the Owner, with the AskUserQuestion
tool, only for a decision that affects the goal, the scope, money, privacy, or
an irreversible consequence, or that WR-20 of the universal rules lists. An
Owner question without an answer goes to `## Open Questions / Decisions
Needed`, not into a requirement.

1. **Technical Implementation**
   - What tech stack to use
   - How to integrate with the existing codebase
   - Performance requirements

2. **UI & UX**
   - User flow
   - Design patterns
   - Accessibility requirements

3. **Concerns**
   - Security considerations
   - Scalability issues
   - Maintenance complexity
   - Risk class of each milestone (SP-8)
   - For shared state, spend, or a write to disk, decide: what happens when two
     runs start at the same time, and when a run stops in the middle of a write?

4. **Trade-offs**
   - Time vs quality
   - Simplicity vs functionality
   - Flexibility vs performance

### Step 3: Questioning Rules

- **No obvious questions**: skip anything clear-cut, like "which language should we use?"
- **Go deep**: examine every area; the number of Owner questions is not a goal
- **Continuous interview**: continue until each Owner decision is answered or recorded as an open question
- **1-2 questions at a time**: to make it easy for the user to answer

### Step 4: Write the Specification

After the interview is complete, write the specification to the root
`SPEC.md` of Step 1 in detail. Do not keep `spec-state: idle` frontmatter from
an earlier idle SPEC in a SPEC for active work:

```markdown
# Feature Name Specification

## Overview
[One-sentence description]

## Goals
- [ ] Goal 1
- [ ] Goal 2

## Owner Decisions
- OD-1: [the decision, and where it is recorded]

## Tech Stack
- ...

## Detailed Requirements
### Functional Requirements
1. R-01: ...

### Non-Functional Requirements
1. R-02: ...

## UI/UX Specification
- ...

## API Design (if applicable)
- ...

## Data Model (if applicable)
- ...

## Security Considerations
- ...

## Acceptance
| Requirement | Check command | Expected result |
|---|---|---|
| R-01 | the command that checks R-01 | exit code 0 and the stated output |
| R-02 | Owner judgment of the stated condition | MET, PARTIALLY MET, NOT MET or UNKNOWN |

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
- [ ] Phase 1: R-01 (risk: low)
### Sprint 2
- [ ] Phase 2: R-02 (risk: high)

## Open Questions / Decisions Needed
- ...
```

`docops check` reads this SPEC (grammar policy: ADR-0013). Use plain level-1/level-2
headings (no brackets, emphasis or code) and flat `- [ ]` milestone checkboxes under
`## Milestones`, never numbered or nested. Put optional `verify:`, `done-when:` and
`status:` fields on the lines right after the checkbox, indented exactly two spaces,
with no list marker and no blank line between. Use no line indented four or more
spaces.

Sprints, risk labels and the Acceptance table follow SP-6 to SP-16 of the universal
rules; this skill adds only the layout that `docops check` accepts:

- Open each sprint with a level-3 heading `Sprint N` inside `## Milestones`.
  Put the risk label at the end of the checkbox line, as `(risk: high)` or
  `(risk: low)`. A label on a nested line is a nested list, which the grammar denies.
- Name on each item's checkbox line the requirement IDs it builds, before the
  risk label. Every requirement ID is named by at least one item.
- Keep the `## Sprint Start` section of the template as it is: it is how the
  session that implements a sprint learns the check it runs first.
- Write the Acceptance table as plain Markdown table lines with one row per
  requirement ID, under a level-2 heading. The checker reads a table line as
  plain text. Write no `<name>` placeholder in the SPEC, not even inside backticks
  or a table cell: the checker denies it as HTML.
- You launch the Codex run of SP-9 yourself; the Owner does not relay it.
  This also holds where a pinned SP-9 still says that the Owner runs it (RV-13).

### Step 4b: Trace the SPEC Before You Call It Written

You wrote the SPEC, so you cannot judge whether it can be built. Before Step 5,
do this self-trace and fix what it finds in the same SPEC:

1. For each requirement ID, find the data field or file that it changes, the
   row in `## Acceptance` that checks it, the `## Milestones` item that names
   it, and the one component that builds or computes it. A requirement that
   changes no field or file says so and why. A requirement without a field, a
   check, an item, or a builder is a gap: add what is missing, or add the gap
   to `## Open Questions / Decisions Needed`.
2. For each Owner decision that you add or change, search the SPEC for the
   requirement IDs, terms, and components that the decision affects, and edit
   every line it touches in the same change.
3. For each requirement that touches shared state, spend, or a write to disk,
   state what happens when two runs start at the same time and when a run stops
   in the middle of a write. Take the behavior from the Step 2 decision. When
   that decision is the Owner's and has no answer, add the question to
   `## Open Questions / Decisions Needed` instead of choosing a behavior.

### Step 5: Guidance

When the design in the specification has had no external review yet, write the
package of SP-9 after writing the specification, launch the external review
yourself (RV-13), and stop before implementation: tell the user the verdict, the
findings you checked, the decisions that need the user, and that implementation
starts after the verdict of the last external review pass of the design (SP-10).
Once the design has the verdict of its last pass, tell the user:

> "The specification is written. Before each sprint, the session that implements it runs the check in the SPEC's `## Sprint Start` section and brings you every guess and conflict it finds as one list of questions; your answers enter the SPEC through `/spec` before that sprint starts. Start implementation in a new session with the following command:"
> ```
> Read SPEC.md, run its Sprint Start check, and start implementation
> ```
>
> After implementation is complete, verify with:
> ```
> /verify
> ```

## Core Principles

1. **Context separation**: interview session ≠ implementation session
2. **User control**: the user determines direction through the questions
3. **Detailed documentation**: to a level that's immediately actionable in the next session
