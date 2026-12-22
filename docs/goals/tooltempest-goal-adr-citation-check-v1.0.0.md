# ToolTempest: task goal, one shared ADR-citation check (DR-11)

**Version:** 1.0.0
**Status:** The Owner approved the requirements of this draft on 2026-12-22 in the project thread. Approval confirms the requirements of this task. It does not mean that anything is published.
**Date:** 2026-12-22
**Russian source of the approved text:** the Owner's task text of 2026-12-22 in the project thread (a message that the repository does not hold: not verified here). No separate Russian text of this file exists.
**Serves goals of the registry:** none. The Owner has not linked a goal.

## Goal

The pre-push ADR-citation check of DR-11 exists once, in ToolTempest, and consumers receive it through the materializer. This is the goal of one task. It changes no consumer.

## Requirements and how each is checked

| ID | Requirement | How it is checked |
| --- | --- | --- |
| R-01 | Only the final state of each pushed ref is checked, never the working copy. | `tests/distribution/test_adr_citation_check.py`: a clean tip passes after a citing parent; a citation fixed only in the working copy still blocks. |
| R-02 | Local drafts do not matter. | The same file: an uncommitted citation does not block a clean tip. |
| R-03 | No ref update, or only deletions: N/A, exit 0. | The same file: empty input and deletion-only input, both hash lengths. |
| R-04 | A read error exits 2 and blocks: unreadable input, unknown commit, unreadable document object, `git grep` error. A stderr warning alone is not an error. | The same file, one test for each case; the unreadable-object test fails against Brain `fa0c8f1`. |
| R-05 | The documents and the exemption are those of DR-11: three documents are checked, `docs/BACKLOG.md` is exempt. | The same file. |
| R-06 | The script and its test are in the repository, the script is in `MANIFEST.txt`, and the repository's CI-equivalent commands pass. | `python3 scripts/check_manifest.py` and the suites of `.github/workflows/checks.yml` exit 0. |
| R-07 | The decision is recorded in an ADR. | `docs/adr/0026-dr-11-adr-citation-check-is-a-core-script-delivered-from-tooltempest.md`. |

## Out of scope

Any change to Brain, article-pipeline, Archi-KG, radar or another consumer; repin; the hook of a consumer; the DocOps schema; any push.
