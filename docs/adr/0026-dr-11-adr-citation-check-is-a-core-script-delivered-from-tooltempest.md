# ADR-0026: The DR-11 ADR-Citation Check Is One Core Script, Delivered from ToolTempest

Status: Accepted by the Owner on 2026-12-22 (option A of the comparison of 2026-12-22, confirmed in the project thread). This record changes no consumer and supersedes no ADR.

## Context & Constraints

- DR-11 (`docs/tooltempest/universal-rules.md`) forbids a citation of an ADR by number in `docs/ARCHITECTURE.md`, `docs/ROADMAP.md` and `docs/CONSTITUTION.md`, and allows it in `docs/BACKLOG.md`. At `ea41b30` ToolTempest holds the rule text and no implementation (`git grep -l check-adr-citation ea41b30` prints nothing).
- Brain, article-pipeline and Archi-KG each carry their own `scripts/check-adr-citation.sh` and its test. The copies differ: Archi-KG `d13c6e9` reads every document object of the pushed tip before `git grep`, because `git grep` exits 1, the status of "no match", also when an object cannot be read. Brain `fa0c8f1` and article-pipeline `5261c24` lack that read (`git show <commit>:scripts/check-adr-citation.sh | grep -c cat-file` prints 0 in each repository). Run against the delivered test, the article-pipeline copy fails the tests for an unreadable document object, a local replacement object and a directory named like a document; the Archi-KG copy fails the last two.
- ADR-0015 and ADR-0017 deliver `scripts/` and `schemas/` (the core component) to a consumer from a pinned commit through `scripts/tooling.py materialize`, with `MANIFEST.txt` as the file list. Hooks make no network call (ADR-0017). ADR-0025 rejected a copy of a checker in each repository because copies and versions drift and one input gets different verdicts.
- Reuse check (WR-8): `docops.py` evaluates `SPEC_STRUCTURE` and `DOC_IMPACT_ASSESSMENT` and does not evaluate DR-11; not verified beyond `scripts/docops_core/checks.py`, the one file read in full. `scripts/evidence.py`, `scripts/codecheck.py` and `scripts/check_mutable_reads.py` are existing self-contained core scripts that set the pattern.

## Decision

ToolTempest holds the one implementation of DR-11: the script `scripts/check-adr-citation.sh` in the core component, listed in `MANIFEST.txt`. A consumer receives it through the existing materializer. The check keeps the behavior of the Archi-KG copy that reads document objects before `git grep` (see Context & Constraints) and adds two rules: the document-entry rule (fourth bullet) and the replacement-object rule (fifth bullet):

- It reads the tip of each pushed ref from Git, never the working copy.
- It reports N/A and exits 0 when the pre-push input holds no ref update or only deletions.
- A read error exits 2 and blocks: unreadable input, a line of the input without a ref or a SHA field or with extra fields or a non-hexadecimal local SHA, an unknown commit, an unreadable document object, a `git grep` status above 1. The text that Git writes to stderr is not a criterion.
- It checks exactly the three documents of DR-11, as files of the tip, and exempts `docs/BACKLOG.md`. A directory, a submodule or a symbolic link with such a name is not the document, and a link is not followed.
- It ignores local replacement objects (`git replace`). This follows from the Owner's criterion that the final state of each pushed ref is checked: a replacement lives in the sender's `refs/replace`, and a push to a bare repository delivered the citing commit and no `refs/replace` ref (`git push`, `--all` and `--tags`; `--mirror` was not tried). The Owner approved this rule in the project thread on 2026-12-22.

DR-11 stays the rule; the script is its implementation. Its test is `scripts/test_adr_citation_check.py`, delivered with the script and run in ToolTempest by the existing `distribution` CI job. It drops the hook test of the Archi-KG source, because the hook is not delivered, and adds scenarios for the criteria of the Owner's task. Nothing else changes: no schema, lock, receipt or manifest format.

What a consumer must do (repin, call the script from its pre-push hook, remove its local copy; for an unmanaged file with other bytes or another executable bit at the same path the materializer plans `CONFLICT_UNMANAGED` and refuses, `docs/tooltempest/consumer-contract.md`) is outside this record. Each consumer does it as a separate task with the repin evidence of `docs/tooltempest/consumer-contract.md`.

## Alternatives & Rationale

| Option | Why rejected |
|---|---|
| A new check inside `docops.py` | A new dimension of `checks` needs a change of `schemas/docops-result.schema.json` (`git grep -n SPEC_STRUCTURE ea41b30 -- schemas` shows the dimensions that the schema lists) and of the shared checker, which every consumer runs: a change to the schema and to the checker that every consumer runs. It stays possible later. |
| Keep three copies and patch Brain and article-pipeline | The copies keep diverging; ADR-0025 rejected the same pattern for the code check. |

## Consequences

- One source for fixes and tests. A consumer gets a changed script only through an explicit repin.
- Until a consumer repins and drops its copy, the copies in Brain, article-pipeline and Archi-KG stay as they are; Brain and article-pipeline keep the unreadable-object gap.
- A consumer that pins a commit holding this file and still has its own `scripts/check-adr-citation.sh` gets `CONFLICT_UNMANAGED` from the materializer while its copy has other bytes or another executable bit; an identical copy is recorded.
- The script is Bash and needs Git on the consumer's `PATH`.
- A symbolic link named like a document is not followed, so a link to another file of the tree hides that file's citations from the check. `git ls-tree -r origin/main | awk '$1=="120000"' | wc -l` printed 0 in ToolTempest, Brain, Archi-KG, article-pipeline and Radar on 2026-12-22, so the limit has no instance; failing the check on such a link is the alternative if one appears.
- The pattern `ADR-[0-9]+` is case-sensitive and matches no other form of a citation (`ADR 0007`, `adr-0007`). It is inherited from the copies and is a known limit.

## Confirmation & Revisit

Evidence is labelled with its command. Each item ran on the tree that adds this record's last change, on top of `ea41b30`: the script, `scripts/test_adr_citation_check.py` and `tests/distribution/test_delivered_adr_citation_check.py`.

- `python3 -B -m unittest scripts.test_adr_citation_check`, run from the repository root, exits 0 with the system `bash` of macOS (3.2.57). The CI job `distribution` runs the same class through `tests/distribution/test_delivered_adr_citation_check.py`.
- The same command in a directory that holds only the two delivered files and an empty Git repository exits 0, which shows that the test needs nothing else from ToolTempest.
- The same command with `scripts/check-adr-citation.sh` replaced by `git -C <brain> show fa0c8f1:scripts/check-adr-citation.sh` fails two tests in `scripts/test_adr_citation_check.py`: the one for an unreadable document object and the one for a local replacement object. Each prints OK and exits 0 where the test expects 2 or 1.
- The same command with the script of `dcac369` (`git show dcac369:scripts/check-adr-citation.sh`) fails `test_a_directory_with_the_name_of_a_document_is_not_the_document`: the script blocks and exits 1 where the test expects 0.
- `python3 scripts/check_manifest.py` exits 0 with the script and its test listed.
- The workflow `ToolTempest checks` (`gh run view 51076258002`) ran the six jobs, the `distribution` job among them, on `c3f9e2e` on `main` and all succeeded.

The repository holds no `docs/adr/ADR-INDEX.md` (`ls docs/adr` lists none), so DR-12 asks for no index update; ADR-0026 is named in `README.md`.

Revisit when a symbolic link named like a document appears in a repository, when a consumer needs a check that DocOps would run in the same hook call, when a citation form beyond `ADR-<number>` has to be caught, or when DR-11 changes.

## Source

The Owner's task of 2026-12-22 in the project thread, the comparison of options in `where-to-keep-the-adr-check.md` (a file outside the repository, not verified here), and Archi-KG `d13c6e9`. Two passes of an independent review by Codex checked the change and found the two deviations from the Archi-KG copy; the reports are files outside the repository, not verified here.
