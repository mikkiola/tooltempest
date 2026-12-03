"""The SPEC formats that ToolTempest's own canonical sources prescribe, judged by the checker.

`skills/spec/SKILL.md` (Step 4) tells an author what to write into SPEC.md, and
`rules/drift-control.md` shows how milestone fields are laid out. Both are read
as SPEC content by `docops check` (ADR-0013 deny-list grammar), so an example
the checker rejects sends authors into a failing commit. These tests extract the
fenced example from each canonical file (no copy of it lives here), commit it
into a throwaway Git repository and run the production checker on it. They do
not show that the surrounding prose is correct, only that the prescribed
format is accepted.
"""
import re
import unittest
from pathlib import Path

from helpers import REPO_ROOT, DocopsTestCase, GitFixture, run_check_json

SPEC_SKILL = Path(REPO_ROOT) / "skills" / "spec" / "SKILL.md"
DRIFT_CONTROL = Path(REPO_ROOT) / "rules" / "drift-control.md"

# A fence opened and closed at column 0, as the checker itself requires.
MARKDOWN_BLOCK = re.compile(r"^```markdown\n(.*?)^```$", re.DOTALL | re.MULTILINE)


def sole_markdown_block(text, label):
    """The one ```markdown block of `text`; AssertionError if there is none or several."""
    blocks = [match.group(1) for match in MARKDOWN_BLOCK.finditer(text)]
    if len(blocks) != 1:
        raise AssertionError("expected exactly one ```markdown block in %s, found %d" % (label, len(blocks)))
    if not blocks[0].strip():
        raise AssertionError("the ```markdown block in %s is empty" % label)
    return blocks[0]


def canonical_block(path):
    return sole_markdown_block(path.read_text(encoding="utf-8"), str(path.relative_to(REPO_ROOT)))


# The SPEC layout of SP-6, SP-8 and SP-11 of the universal rules, checked at text level only:
# `docops check` does not evaluate it.
SPRINT_HEADING = re.compile(r"^### Sprint [0-9]+$")
RISK_LABEL = re.compile(r"\(risk: (high|low)\)$")
ACCEPTANCE_HEADER = "| Requirement | Check command | Expected result |"
ACCEPTANCE_SEPARATOR = "|---|---|---|"
REQUIREMENT_ROW = re.compile(r"^\| R-[0-9]+ \|[^|]+\|[^|]+\|$")


def section(lines, heading):
    """The lines under the level-2 `heading` up to the next level-1 or level-2 heading, None if absent."""
    if heading not in lines:
        return None
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if re.match(r"#{1,2} ", lines[i])), len(lines))
    return lines[start:end]


def milestones_layout_defects(lines):
    """The defects of SP-6 and SP-8 in the lines of a Milestones section; empty when it has none.
    A `### Sprint N` heading comes before the first checkbox item, and each checkbox line ends
    with a risk label."""
    defects = []
    in_sprint = False
    items = 0
    for line in lines:
        if SPRINT_HEADING.match(line):
            in_sprint = True
        elif line.startswith("- ["):
            items += 1
            if not in_sprint:
                defects.append("item before the first Sprint heading: %r" % line)
            if not RISK_LABEL.search(line):
                defects.append("item without a risk label: %r" % line)
    if not in_sprint:
        defects.append("no Sprint heading")
    if not items:
        defects.append("no milestone item")
    return defects


def template_layout_defects(block):
    """The defects of SP-6, SP-8 and SP-11 in a SPEC template; empty when it has none. Besides the
    Milestones layout, the `## Acceptance` section opens with the table header and its separator,
    and the table holds at least one row, each with a requirement ID and three cells."""
    lines = block.splitlines()
    milestones = section(lines, "## Milestones")
    defects = ["no Milestones section"] if milestones is None else milestones_layout_defects(milestones)
    acceptance = section(lines, "## Acceptance")
    if acceptance is None:
        return defects + ["no Acceptance section"]
    while acceptance and not acceptance[0].strip():
        acceptance = acceptance[1:]
    if acceptance[:2] != [ACCEPTANCE_HEADER, ACCEPTANCE_SEPARATOR]:
        return defects + ["the Acceptance section does not start with the table header"]
    rows = []  # a table ends at its first line that is not a table line
    for line in acceptance[2:]:
        if not line.startswith("|"):
            break
        rows.append(line)
    if not rows:
        defects.append("no Acceptance row")
    defects += ["Acceptance row without a requirement ID: %r" % r for r in rows if not REQUIREMENT_ROW.match(r)]
    return defects


def first_sprint_heading_after_the_first_item(lines):
    heading = next(i for i, l in enumerate(lines) if SPRINT_HEADING.match(l))
    item = next(i for i in range(heading, len(lines)) if lines[i].startswith("- ["))
    return lines[:heading] + lines[heading + 1:item + 1] + [lines[heading]] + lines[item + 1:]


def requirement_rows_moved_to_the_end(lines):
    rows = [l for l in lines if REQUIREMENT_ROW.match(l)]
    return [l for l in lines if not REQUIREMENT_ROW.match(l)] + [""] + rows


def first_risk_label_removed(lines):
    i = next(i for i, l in enumerate(lines) if RISK_LABEL.search(l))
    return lines[:i] + [RISK_LABEL.sub("", lines[i]).rstrip()] + lines[i + 1:]


# (what the mutation does to the template, the mutation, a fragment of the defect it must cause)
TEMPLATE_MUTATIONS = (
    ("every Sprint heading removed", lambda ls: [l for l in ls if not SPRINT_HEADING.match(l)],
     "no Sprint heading"),
    ("the first Sprint heading moved below the first item", first_sprint_heading_after_the_first_item,
     "item before the first Sprint heading"),
    ("every Acceptance row removed", lambda ls: [l for l in ls if not REQUIREMENT_ROW.match(l)],
     "no Acceptance row"),
    ("the Acceptance rows moved out of the table", requirement_rows_moved_to_the_end,
     "no Acceptance row"),
    ("the risk label of the first item removed", first_risk_label_removed,
     "item without a risk label"),
)


class SpecSkillLocationTests(unittest.TestCase):
    """The /spec skill is an instruction to a model, so what it makes the model do cannot be
    tested here. These tests pin only the instruction text: the skill must tell the model to
    resolve the repository root from the Git top level, to write or update the root SPEC.md
    only, and never to create a nested or second SPEC.md, and must not tell it to use the
    current directory. They cannot show that a model follows the text."""

    def setUp(self):
        self.text = SPEC_SKILL.read_text(encoding="utf-8")
        self.frontmatter, body = self.text.split("\n---\n", 1)
        self.body = " ".join(body.split())  # line wrapping is not part of the instruction

    def test_the_skill_resolves_the_root_from_the_git_top_level_not_the_current_directory(self):
        self.assertIn("git rev-parse --show-toplevel", self.body)
        self.assertIn("not from the current directory", self.body)
        self.assertNotIn("exists in the current directory", self.body)

    def test_the_skill_writes_only_the_root_spec_and_never_a_second_one(self):
        self.assertIn("`SPEC.md` at the repository root", self.body)
        self.assertIn("Never create a nested or second `SPEC.md`", self.body)
        self.assertIn(".docops-policy.json", self.body)
        self.assertIn("root `SPEC.md` of Step 1", self.body)  # Step 4 writes to the Step 1 file

    def test_the_only_shell_permission_is_the_git_root_lookup(self):
        line = next(l for l in self.frontmatter.splitlines() if l.startswith("allowed-tools:"))
        tools = [t.strip() for t in line.split(":", 1)[1].split(",")]
        self.assertEqual(tools, ["Read", "Write", "Edit", "Bash(git rev-parse --show-toplevel)"])


class DocSyncSkillTests(unittest.TestCase):
    """The doc-sync skill must describe the shared checker. Text-level only: the tests cannot
    show that the description is true of a given consumer's hooks."""

    def setUp(self):
        text = (Path(REPO_ROOT) / "skills" / "doc-sync" / "SKILL.md").read_text(encoding="utf-8")
        self.text = " ".join(text.split())

    def test_it_describes_the_shared_checker_its_exit_codes_and_the_unregistered_spec_rule(self):
        for fragment in ("scripts/docops.py check --tree index", "scripts/docops.py check --push-stdin",
                         "OUT_OF_SCOPE_SPEC", "Any other `SPEC.md` is a FAIL (exit 1)",
                         "The root `SPEC.md` is always evaluated", "non_active_specs",
                         "| 0 |", "| 1 |", "| 2 |", "| 3 |"):
            self.assertIn(fragment, self.text)

    def test_it_states_the_absent_root_rule_with_its_exception_and_the_extra_fail_cases(self):
        for fragment in ("is absent and no policy entry names it", "`SPEC_MISSING`",
                         "`SPEC_IS_DIRECTORY`", "a track named `root` at another path"):
            self.assertIn(fragment, self.text)
        self.assertNotIn("If the root `SPEC.md` is absent, there is no SPEC", self.text)

    def test_it_says_the_checker_writes_no_run_record(self):
        self.assertIn("writes no run record", self.text)
        self.assertIn("no `.tempest/runs/` record", self.text)


class SpecFormatTests(DocopsTestCase):
    def check_spec(self, content):
        """Commit `content` as SPEC.md and return (exit code, SPEC_STRUCTURE check)."""
        with GitFixture() as fx:
            fx.commit_files({"SPEC.md": content})
            code, result, _ = run_check_json(["--repo", fx.root, "--tree", "HEAD"])
        self.assertValidResult(result)
        return code, result["snapshots"][0]["checks"]["SPEC_STRUCTURE"]

    def assertSpecPasses(self, content, milestones_total):
        code, check = self.check_spec(content)
        message = "the checker rejected the canonical format: %r" % (check,)
        self.assertEqual(check["status"], "PASS", message)
        self.assertEqual(code, 0, message)
        tracks = check["tracks"]
        self.assertEqual(len(tracks), 1, message)
        self.assertEqual(tracks[0]["milestones"]["total"], milestones_total, message)

    def test_the_spec_skill_template_passes_the_checker(self):
        template = canonical_block(SPEC_SKILL)
        self.assertIn("## Milestones", template, "the /spec template lost its Milestones section")
        self.assertSpecPasses(template, milestones_total=2)

    def test_the_spec_skill_template_carries_sprints_risk_labels_and_the_acceptance_table(self):
        """SP-6, SP-8 and SP-11 of the universal rules: a sprint heading before the first item, a
        risk label on each Milestones checkbox line, and the three-column Acceptance table with a
        requirement row. The same check must fail on the template with one of them removed or
        misplaced."""
        lines = canonical_block(SPEC_SKILL).splitlines()
        self.assertEqual(template_layout_defects("\n".join(lines)), [])
        for name, mutate, expected in TEMPLATE_MUTATIONS:
            with self.subTest(name):
                mutated = mutate(list(lines))
                self.assertNotEqual(mutated, lines, "the mutation changed nothing")
                defects = template_layout_defects("\n".join(mutated))
                self.assertTrue(any(expected in d for d in defects), "%r" % (defects,))

    def test_the_checker_accepts_sprints_risk_labels_and_the_acceptance_table_and_rejects_forbidden_forms(self):
        accepted = (
            "# Probe Specification\n\n## Acceptance\n"
            "| Requirement | Check command | Expected result |\n|---|---|---|\n"
            "| R-01 | `python3 -m unittest tests.test_x.test_R_01_does_x` | exit 0, 1 test OK |\n"
            "| R-02 | Owner judgment of the page | MET, PARTIALLY MET, NOT MET or UNKNOWN |\n\n"
            "## Milestones\n### Sprint 1\n"
            "- [ ] M1 write the parser (risk: low)\n  verify: python3 -m unittest\n"
            "  done-when: the R-01 row passes\n"
            "- [ ] M2 write the Owner's data file (risk: high)\n### Sprint 2\n"
            "- [ ] M3 document it (risk: low)\n")
        self.assertSpecPasses(accepted, milestones_total=3)
        rejected = {
            "DENIED_NESTED_LIST": "# Probe\n\n## Milestones\n- [ ] M1 write the parser\n  - risk: low\n",
            "DENIED_HTML": ("# Probe\n\n## Acceptance\n| Requirement | Check command | Expected result |\n"
                            "|---|---|---|\n| R-01 | `python3 x.py <path>` | exit 0 |\n\n"
                            "## Milestones\n- [ ] M1 write it (risk: low)\n"),
        }
        for code, content in rejected.items():
            check = self.check_spec(content)[1]
            self.assertEqual(check["status"], "FAIL", code)
            self.assertIn(code, repr(check), code)

    def test_the_drift_control_example_passes_the_checker_as_a_spec(self):
        example = canonical_block(DRIFT_CONTROL)
        self.assertEqual(milestones_layout_defects(example.splitlines()), [],
                         "the drift-control example does not follow SP-6 and SP-8")
        self.assertIn("#### M1:", example, "the drift-control example lost its milestone heading")
        self.assertIn("  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0", example.splitlines(),
                      "the drift-control example lost its two-space-indented single-key drift: line")
        for axis in ("goal", "constraint", "scope", "combined"):
            self.assertNotIn("drift-%s:" % axis, example, "the example uses a separate drift-%s: key" % axis)
        spec = "# Drift example\n\n## Milestones\n\n" + example
        self.assertSpecPasses(spec, milestones_total=1)

    def test_a_missing_duplicated_or_empty_block_is_an_error_not_a_pass(self):
        for text in ("no fences here\n", "```markdown\na\n```\n\n```markdown\nb\n```\n", "```markdown\n\n```\n"):
            with self.assertRaises(AssertionError, msg=text):
                sole_markdown_block(text, "fixture")
        self.assertEqual(sole_markdown_block("```markdown\nx\n```\n", "fixture"), "x\n")

    def test_the_checker_rejects_the_formats_the_canonical_files_used_to_prescribe(self):
        legacy = {
            "DENIED_HEADING_MARKUP": "# [Feature Name] Specification\n\n## Milestones\n\n- [ ] Phase 1\n",
            "DENIED_ORDERED_LIST": "# Feature\n\n## Milestones\n\n1. [ ] Phase 1\n",
            "DENIED_NESTED_LIST": "# Feature\n\n## Milestones\n\n- [ ] M1\n- drift:\n  - goal: 0.0\n",
        }
        for code, content in legacy.items():
            check = self.check_spec(content)[1]
            self.assertEqual(check["status"], "FAIL", code)
            self.assertIn(code, repr(check), code)


if __name__ == "__main__":
    unittest.main()
