# ToolTempest maintainer entry point

ToolTempest is the client-agnostic source for shared tooling primitives, not a
consumer installation or an adapter. Read [README](README.md) for composition,
lifecycle and scope, and [docs/adr](docs/adr/) for decisions. The binding rules
for documents and process are in
[universal rules](docs/tooltempest/universal-rules.md); start with its section
"How every repository works". This maintainer navigation file is not a
distributable primitive.

## Source and distribution boundaries

- [MANIFEST.txt](MANIFEST.txt) is the consumer file list. Preserve its distinction
  between shared mechanisms and reference documents; reference docs are not
  installed as client rules.
- `skills/` and `rules/` contain canonical shared source. They are not this
  project's active skills/settings. Do not copy them into `.claude/` here.
- `scripts/` contains DocOps and tooling-bootstrap code and the independent
  manifest validator; `schemas/` contains protocol schemas. No
  consumer-specific integration code, account configuration or private
  runtime state belongs in this repository.
- A source change does not repin, install or activate anything for consumers.
  Preserve explicit source-selection and delivery decisions separately.

Retain the existing no-client-specific-directory boundary: add no `.claude/`,
adapter scaffolding, copied consumer workflow, project agent or duplicate shared
skill merely for uniformity. This project uses its existing README/ADR/reference
structure; do not fabricate a five-document canon or owner goal registry.

## Offline verification

For maintainer-instruction edits, check links, exact scope and `git diff --check`.
The existing independent completeness command is:

```bash
python3 scripts/check_manifest.py
```

The script compares tracked composition paths; an untracked file there
still needs review and inclusion before publication.

The DocOps checker (`scripts/docops.py`, `scripts/docops_core/`,
`schemas/docops-*.schema.json`) has its own standard-library test suite:

```bash
python3 -B -m unittest discover -s tests/docops -t tests/docops
```

It builds throwaway Git repositories under the system temp directory, with
hooks disabled (the no-mutation tests also install trap hooks and filters, to
show that the checker never starts them), and runs the checker against them; it
neither touches this repository's index or refs nor any consumer. It verifies
the checker's behaviour: the
SPEC-state policy and body checks, exact-snapshot reading (index, commit, pushed
refs), failure modes that must never read as PASS, the impact-report validator
(report structure, binding to the snapshot, completeness against the change,
evidence freshness), conformance of the output to the result schema, the
documented command-line contract (exit codes, `check` and `report` output,
help), a before/after proof over a defined input matrix that `check` and
`report` change nothing they inspect (its input classes and limits are stated in
the test file). It does not verify that any document is correct. Run it
after changes to those paths.

The tooling bootstrap (`scripts/tooling.py`, `scripts/tooling_core/`,
`schemas/tooling-*.schema.json`) and the pinned-checker launch check
(`scripts/tt_pin_check.py`, ADR-0022) have their own suite:

```bash
python3 -B -m unittest discover -s tests/tooling -t tests/tooling
```

It builds throwaway Git repositories (a fixture ToolTempest, fixture consumers,
linked worktrees) and a throwaway HOME, hooks disabled, and runs the tool
against them; the "network" is only ever a local `file://` repository. It
neither touches this repository nor any consumer nor `~/.claude`. It verifies
the tool's behaviour (verified
Git-object reads, the three reported properties, dry-run-first materialize,
refusal to overwrite, journal recovery, serialisation, the documented
command-line contract in both output formats), not that any consumer is
installed correctly. The launch check is tested by its complete decision table
and against a real consumer that holds a real install of this checkout's
payload (linked worktrees, a main checkout that is behind, the effective index,
a source without the pin). Run it after changes to those paths.

The mutable-read scan (`scripts/check_mutable_reads.py`, ADR-0022) has its own suite:

```bash
python3 -B -m unittest discover -s tests/mutable_reads -t tests/mutable_reads
```

It runs the scan on fixtures: a positive and a negative one for each of the seven
patterns, and neutral rewrites of the shapes found in the two incidents and in the audit that followed (a guard that imports its
siblings from its own directory). Hygiene cases use
throwaway repositories. The suite proves that the scan recognizes those fixture shapes;
`python3 scripts/check_mutable_reads.py --limits` lists what it does not cover.
The scan of real hook files is run by hand and is not part of CI. `--allow PATTERN:PATHSUFFIX:REASON` excludes a
reasoned finding from the exit code (the suffix matches whole path components); the finding is still printed, with its
reason.

The evidence tool (`scripts/evidence.py`, ADR-0024) has its own suite:

```bash
python3 -B -m unittest discover -s tests/evidence -t tests/evidence
```

It builds throwaway Git repositories (isolated Git environment, no network) and
runs the tool against them: the records that `run` writes, each reason a record
is unfit, the verdicts and exit codes of `gate` on a commit and on pre-push
input, `RED_BEFORE`, the comparison of the list on a push (`LIST=same|changed|new`,
`LIST_REMOVED`) and the command-line contract (no option creates a record
without running a command of the list). It neither touches this repository nor
any consumer. It verifies the behaviour of the tool, not that a list of commands
tests any requirement and not that a record cannot be forged by someone who can
write the Git directory. Run it after changes to `scripts/evidence.py`.

The shared pre-push checks (`scripts/shared_checks.py`, ADR-0029) have their own suite:

```bash
python3 -B -m unittest discover -s tests/shared_checks -t tests/shared_checks
```

It runs the script against throwaway directories with stub checks: the input each check receives, the order, a failing or missing check, an added check, the empty input. `tests/shared_checks/acceptance.py` is not part of the suite; it is the experiment on a consumer clone, run as the contract describes (`python3 -B tests/shared_checks/acceptance.py --tt . --old OLD --new NEW --wrong OTHER --consumer CLONE`; when NEW holds the code check, `CODECHECK_RUFF_ENVS` must be set), in throwaway directories with a throwaway HOME and local bare repositories as the remote.

The distribution suite qualifies what consumers receive:

```bash
python3 -B -m unittest discover -s tests/distribution -t tests/distribution
```

It runs `check_manifest.py` against disposable repositories (a complete, an
incomplete and a stale manifest, and damaged variants of the real one; it also
runs from a subdirectory and from a linked worktree), and materializes
the exact HEAD commit of this checkout into a disposable consumer with
`scripts/tooling.py` (the checkout's Git objects are only read; no network, no
consumer; `HOME` is pointed at a temporary directory). It then checks the complete file set against
`MANIFEST.txt`, every content hash, blob id and mode, the receipt, and that the
installed `docops.py` and `tooling.py` run and the installed manifest check
runs. It needs a Git checkout with a HEAD commit. Run it after changes to
composition paths.

The code check (`scripts/codecheck.py`, `scripts/codecheck_launch.py`) has its own suite. It needs
Ruff 0.17.7 in a directory of Ruff environments (`<dir>/0.17.7/bin/ruff`) that the variable
`CODECHECK_RUFF_ENVS` names; without it the suite fails and does not skip:

```bash
CODECHECK_RUFF_ENVS=DIR python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
```

It builds throwaway Git repositories (isolated Git environment, no hooks, no network) and runs the checker and
the launcher against them: the verdicts PASS, BLOCKED and NOT CHECKED, the selection of commits and files for a
push and a pull request, suppression comments and local Ruff config, the reader hash and the installed-file
hashes, and the command-line contract. It neither touches this repository nor any consumer. It verifies the
behaviour of the check, not that the rule list finds every defect. Run it after changes to
`scripts/codecheck.py`, `scripts/codecheck_launch.py` or `scripts/codecheck_push.py` (the code check of a consumer,
ADR-0030). In CI only the candidate step of
`.github/workflows/code-check.yml` runs it, when a push or a pull request changes the checker, the
launcher, the consumer command, the reader, these tests or that workflow.

CI (`.github/workflows/checks.yml`, ADR-0016) runs `scripts/check_manifest.py`
and five of the suites above (not `tests/shared_checks` and not `tests/codecheck`, which run as said above) as six
independent jobs on pull requests to `main` and on pushes to `main`. It is not a required check, and a workflow edit
is validated locally by running its commands (`tests/distribution/test_workflow.py`
pins them at text level, it is not a YAML validation).

Shared `/verify` text is source to review here, not authorization for a live
model-backed invocation.

Do not change consumer locks, global installed files, hooks, permissions or MCP
configuration during project-instruction work.
