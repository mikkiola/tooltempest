# ADR-0026: The DR-11 ADR-Citation Check Is One Core Script, Delivered from ToolTempest

Status: Accepted by the Owner on 2026-12-22 (option A of the comparison of 2026-12-22, confirmed in the project thread). This record changes no consumer and supersedes no ADR.

## Context & Constraints

- DR-11 (`docs/tooltempest/universal-rules.md`) forbids a citation of an ADR by number in `docs/ARCHITECTURE.md`, `docs/ROADMAP.md` and `docs/CONSTITUTION.md`, and allows it in `docs/BACKLOG.md`. ToolTempest holds the rule text and no implementation.
- Brain, article-pipeline and Archi-KG each carry their own `scripts/check-adr-citation.sh` and its test. The copies differ: Archi-KG `d13c6e9` reads every document object of the pushed tip before `git grep`, because `git grep` exits 1, the status of "no match", also when an object cannot be read. Brain `fa0c8f1` and article-pipeline `5261c24` lack that read (`git show <commit>:scripts/check-adr-citation.sh | grep -c cat-file` prints 0 in each repository; the article-pipeline copy was not run against the failing case).
- ADR-0015 and ADR-0017 deliver `scripts/` and `schemas/` (the core component) to a consumer from a pinned commit through `scripts/tooling.py materialize`, with `MANIFEST.txt` as the file list. Hooks make no network call (ADR-0017). ADR-0025 rejected a copy of a checker in each repository because copies and versions drift and one input gets different verdicts.
- Reuse check (WR-8): `docops.py` evaluates `SPEC_STRUCTURE` and `DOC_IMPACT_ASSESSMENT` and does not evaluate DR-11; not verified beyond `scripts/docops_core/checks.py`, the one file read in full. `scripts/evidence.py`, `scripts/codecheck.py` and `scripts/check_mutable_reads.py` are existing self-contained core scripts that set the pattern.

## Decision

ToolTempest holds the one implementation of DR-11: the script `scripts/check-adr-citation.sh` in the core component, listed in `MANIFEST.txt`. A consumer receives it through the existing materializer. The check keeps the behavior of the Archi-KG copy that reads document objects before `git grep` (see Context & Constraints) and adds one rule:

- It reads the tip of each pushed ref from Git, never the working copy.
- It reports N/A and exits 0 when the pre-push input holds no ref update or only deletions.
- A read error exits 2 and blocks: unreadable or malformed input, an unknown commit, an unreadable document object, a `git grep` status above 1. The text that Git writes to stderr is not a criterion.
- It checks exactly the three documents of DR-11 and exempts `docs/BACKLOG.md`.
- It ignores local replacement objects (`git replace`). This follows from the Owner's criterion that the final state of each pushed ref is checked: a replacement lives in the sender's `refs/replace` and a push sends the commit objects (not verified against a real receiver). It is the one deviation from the Archi-KG copy in the script; the Owner approved it in the project thread on 2026-12-22.

DR-11 stays the rule; the script is its implementation. Its test is `scripts/test_adr_citation_check.py`, delivered with the script and run in ToolTempest by the existing `distribution` CI job. It drops the hook test of the Archi-KG source (the hook is not delivered) and adds scenarios for the criteria of the Owner's task: every updated ref, a `git grep` error, a stderr warning alone, and a local replacement object. Nothing else changes: no schema, lock, receipt or manifest format.

What a consumer must do (repin, call the script from its pre-push hook, remove its local copy; for an unmanaged file with other bytes or another executable bit at the same path the materializer plans `CONFLICT_UNMANAGED` and refuses, `docs/tooltempest/consumer-contract.md`) is outside this record. Each consumer does it as a separate task with the repin evidence of `docs/tooltempest/consumer-contract.md`.

## Alternatives & Rationale

| Option | Why rejected |
|---|---|
| A new check inside `docops.py` | It changes the result schema and the shared checker for one rule: a wider change with a higher risk. It stays possible later. |
| Keep three copies and patch Brain and article-pipeline | The copies keep diverging; ADR-0025 rejected the same pattern for the code check. |

## Consequences

- One source for fixes and tests. A consumer gets a changed script only through an explicit repin.
- Until a consumer repins and drops its copy, the copies in Brain, article-pipeline and Archi-KG stay as they are; Brain and article-pipeline keep the unreadable-object gap.
- A consumer that pins a commit holding this file and still has its own `scripts/check-adr-citation.sh` gets `CONFLICT_UNMANAGED` from the materializer while its copy has other bytes or another executable bit; an identical copy is recorded.
- The script is Bash and needs Git on the consumer's `PATH`.
- The pattern `ADR-[0-9]+` is case-sensitive and matches no other form of a citation (`ADR 0007`, `adr-0007`). It is inherited from the copies and is a known limit.

## Confirmation & Revisit

Evidence is labelled with its command and the tree it ran on; the tree is the one that adds this record, on top of `ea41b30`.

- `python3 -B -m unittest scripts.test_adr_citation_check`, run from the repository root, exits 0 with the system `bash` of macOS (3.2.57). The CI job `distribution` runs the same class through `tests/distribution/test_delivered_adr_citation_check.py`.
- The same command in a directory that holds only the two delivered files and an empty Git repository exits 0, which shows that the test needs nothing else from ToolTempest.
- The same command with `scripts/check-adr-citation.sh` replaced by `git -C <brain> show fa0c8f1:scripts/check-adr-citation.sh` fails two tests in `scripts/test_adr_citation_check.py`: the one for an unreadable document object and the one for a local replacement object. Each prints OK and exits 0 where the test expects 2 or 1.
- `python3 scripts/check_manifest.py` exits 0 with the script and its test listed.

Revisit when a consumer needs a check that DocOps would run in the same hook call, when a citation form beyond `ADR-<number>` has to be caught, or when DR-11 changes.

## Source

The Owner's task of 2026-12-22 in the project thread, the comparison of options in `where-to-keep-the-adr-check.md` (a file outside the repository, not verified here), and Archi-KG `d13c6e9`. No external AI cross-check was made.
