# ADR-0028: A Consumer Takes the Code Checker from the Commit Its Lock Names

Status: Accepted. This is a technical decision under rule DR-10, recorded on 2026-12-25. The Owner did not approve it as a separate decision. She ordered the connection of the check to other repositories, which depends on it.

## Context & Constraints

- ADR-0025 states that another repository keeps taking a pinned version through its `.tooltempest.lock`, and does not design how it gets the checker.
- A consumer does not track its materialized scripts, so its own default branch holds no checker.

## Decision

A repository that holds `.tooltempest.lock` takes the checker from the commit that the lock names, read from a local ToolTempest clone.

## Alternatives & Rationale

| Option | Why rejected |
|---|---|
| Track the checker, the launcher, and the reader in each consumer | It breaks the rule that installed payload stays out of Git, and it changes the consumer contract. |
| Take the checker from the consumer's default branch | That branch holds no checker. |

## Consequences

- A consumer's checker changes only with a repin of its lock.
- A ToolTempest clone that does not hold the pinned commit gives "not checked".

## Confirmation & Revisit

`python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck` holds the tests of the pinned source (class `PinnedCheckerTests`). Revisit when a repository that cannot use a lock is to be connected.

## Source

The architect session of the project, in the thread about the connection to all repositories, on 2026-12-18. On 2026-12-24 the Owner told that thread that the commit with this behavior was pushed and to go on. The thread and both messages are outside the repository: not verified here.
