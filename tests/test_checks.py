"""Tests the shared check module. Run with `python -m unittest discover -s tests` from the repository root."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
MODULE = ROOT / "src" / "checks.py"
sys.path.insert(0, str(MODULE.parent))

from checks import (  # noqa: E402
    CLEANUP, COMPILER, INSPECTION, Context, Finding, Side, compare, markdown, parse_build, parse_cleanup,
    parse_inspection, read_side, without_repeats)

CONTEXT = Context("A.sln", "https://github.com/o/r/blob/abc", "https://github.com/o/r/actions/runs/1", "abcdef1234567")


def finding(flagged="first", path="src/A.cs", line=4, rule="CS8602", level="warning", tool=COMPILER):
    return Finding(tool, path, line, rule, "Possible null.", level, flagged)


def gate(base, head, moved=None):
    """Compares two lists of findings from tools that all finished."""
    return compare(Side(base), Side(head), moved or {})


def finish(folder):
    """Writes the results of a side where every tool finished and found nothing."""
    (folder / "tree").mkdir(parents=True)
    for name, content in (("build.log", ""), ("inspection.sarif", '{"runs": [{"results": []}]}'), ("cleanup.diff", "")):
        (folder / name).write_text(content)


def run_module(temp):
    """Runs the module as the action does. Gives its exit code, its log, and the comment."""
    env = {**os.environ, "RUNNER_TEMP": str(temp), "SOLUTION": "A.sln", "GITHUB_RUN_ID": "1", "GITHUB_SHA": "abc",
           "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "o/r",
           "GITHUB_STEP_SUMMARY": str(temp / "summary.md")}
    run = subprocess.run([sys.executable, str(MODULE)], env=env, capture_output=True, encoding="utf-8")
    return run.returncode, run.stdout, (temp / "code-quality" / "comment.md").read_text(encoding="utf-8")


class GateTests(unittest.TestCase):
    def test_a_new_error_blocks(self):
        self.assertFalse(gate([], [finding(level="error", tool=INSPECTION)]).passes)

    def test_a_new_warning_blocks(self):
        self.assertFalse(gate([], [finding()]).passes)

    def test_a_new_suggestion_passes(self):
        verdict = gate([], [finding(level="suggestion")])
        self.assertTrue(verdict.passes)
        self.assertEqual(len(verdict.new), 1)

    def test_fixing_one_while_adding_another_blocks(self):
        for added in (finding("second"), finding(rule="CS0219"), finding(path="src/B.cs"),
                      finding("second", level="error", tool=INSPECTION)):
            verdict = gate([finding()], [added])
            self.assertFalse(verdict.passes)
            self.assertEqual((verdict.new, verdict.fixed), ([added], [finding()]))

    def test_a_second_copy_of_an_old_finding_blocks(self):
        verdict = gate([finding()], [finding(), finding(line=9)])
        self.assertFalse(verdict.passes)
        self.assertEqual((len(verdict.new), len(verdict.old)), (1, 1))

    def test_a_moved_line_passes(self):
        self.assertTrue(gate([finding(line=4)], [finding(line=40)]).passes)

    def test_a_renamed_file_passes(self):
        self.assertTrue(gate([finding()], [finding(path="lib/B.cs")], {"src/A.cs": "lib/B.cs"}).passes)

    def test_identical_findings_on_both_sides_pass(self):
        both = [finding(), finding("second"), finding(level="error", tool=INSPECTION)]
        verdict = gate(both, both)
        self.assertTrue(verdict.passes)
        self.assertEqual((verdict.old, verdict.new, verdict.fixed), (both, [], []))

    def test_a_fix_passes(self):
        verdict = gate([finding(), finding("second")], [finding()])
        self.assertTrue(verdict.passes)
        self.assertEqual(verdict.fixed, [finding("second")])

    def test_an_unfinished_tool_blocks(self):
        for tool in (COMPILER, INSPECTION, CLEANUP):
            self.assertFalse(compare(Side([]), Side([], {tool}), {}).passes)
        for tool in (INSPECTION, CLEANUP):
            self.assertFalse(compare(Side([], {tool}), Side([]), {}).passes)

    def test_an_unfinished_tool_fixes_nothing(self):
        verdict = compare(Side([finding(tool=CLEANUP)]), Side([], {CLEANUP}), {})
        self.assertEqual(verdict.fixed, [])

    def test_a_warning_that_becomes_an_error_blocks(self):
        both = [finding(level=level, tool=INSPECTION) for level in ("warning", "error")]
        self.assertFalse(gate(*([one] for one in both)).passes)

    def test_a_broken_build_blocks_even_when_the_base_was_broken(self):
        self.assertFalse(gate([finding(level="error")], [finding(level="error")]).passes)

    def test_nothing_blocks_a_pull_request_that_repairs_the_base(self):
        findings = [finding(), finding(tool=INSPECTION, level="error"), finding(tool=CLEANUP)]
        for base in (Side([finding(level="error")], {INSPECTION, CLEANUP}),
                     Side([], {COMPILER, INSPECTION, CLEANUP})):
            verdict = compare(base, Side(findings), {})
            self.assertTrue(verdict.passes)
            self.assertEqual((verdict.new, verdict.old, verdict.fixed), (findings, [], []))
            self.assertFalse(compare(base, Side([], {INSPECTION}), {}).passes)


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def write(self, path, content):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(content, encoding="utf-8")

    def test_reads_a_warning_once_across_projects(self):
        self.write("src/A.cs", "\n\n\nx = first.Length;\n")
        log = "".join(f"{self.root}/src/A.cs(4,5,4,10): warning CS8602: Possible null. "
                      f"[{self.root}/src/A.csproj::TargetFramework=net{version}]\n" for version in ("9.0", "8.0"))
        self.assertEqual(parse_build(log, self.root), [finding()])

    def test_reads_the_same_warning_twice_on_one_line(self):
        self.write("A.cs", "return Old(1) + Old(2);\n")
        first, second = (f"{self.root}/A.cs(1,{column},1,{column + 3}): warning CS0618: Obsolete. [A.csproj]\n"
                         for column in (8, 17))
        base, head = parse_build(first, self.root), parse_build(first + second, self.root)
        self.assertEqual(len(gate(base, head).new), 1)

    def test_an_edit_elsewhere_on_the_line_keeps_the_flagged_text(self):
        self.write("A.cs", "return total + first.Length; // Changed\n")
        found = parse_build(f"{self.root}/A.cs(1,16,1,21): warning CS8602: Possible null. [A.csproj]\n", self.root)
        self.assertTrue(gate([finding(path="A.cs")], found).passes)

    def test_an_emoji_earlier_on_the_line_keeps_the_flagged_text(self):
        """The tools count columns in UTF-16, where an emoji takes two."""
        log = f"{self.root}/A.cs(1,{{}},1,{{}}): warning CS0219: Never used. [A.csproj]\n"
        self.write("A.cs", 'var a = "\U0001F600"; int unused = 1;\n')
        found = parse_build(log.format(19, 25), self.root)
        self.assertEqual(found[0].flagged, "unused")

    def test_a_version_bump_keeps_an_old_finding_old(self):
        for text in ("NU1903: Package 'A.Json' {} has a known vulnerability, https://a.b/GHSA-1",
                     ": Package A {} is old."):
            base, bumped, other = (parse_build(f"A.csproj : warning {line} [A.sln]\n", self.root) for line in (
                text.format("12.0.1"), text.format("13.0.0-beta.2"), text.format("12.0.1").replace("A", "B")))
            self.assertTrue(gate(base, bumped).passes)
            self.assertFalse(gate(base, other).passes)
            self.assertIn("13.0.0-beta.2", bumped[0].message)

    def test_a_version_bump_keeps_a_finding_in_a_package_old(self):
        line = "/packages/a.json/{0}/build/A.Json.targets(4,5): warning : A.Json {0} is old. [A.csproj]\n"
        base, bumped = (parse_build(line.format(version), self.root) for version in ("9.0.0", "9.0.1"))
        self.assertTrue(gate(base, bumped).passes)
        inside = [[finding(path=f"docs/{version}/A.cs")] for version in ("9.0.0", "9.0.1")]
        self.assertFalse(gate(*inside).passes)

    def test_a_number_that_is_not_a_package_version_makes_a_finding_new(self):
        for origin, message, old, new in (
                ("A.csproj", "Framework '{}' is out of support.", "net6.0", "net5.0"),
                ("A.csproj", "Restored for '{}'.", "net8.0-windows7.0", "net8.0-android34.0"),
                ("A.csproj", "Package '{}' has a known vulnerability.", "A.Shell.14.0", "A.Shell.15.0"),
                ("A.cs(1,1,1,1)", "Host {} is fixed.", "10.0.0.1", "10.0.0.2")):
            base, head = (parse_build(f"{origin} : warning X1: {message.format(value)} [A.sln]\n", self.root)
                          for value in (old, new))
            self.assertFalse(gate(base, head).passes, new)

    def test_a_second_version_of_an_old_finding_is_the_new_one(self):
        line = "A.csproj : warning NU1903: Package 'A.Json' {} has a known vulnerability [A.sln]\n"
        base, head = (parse_build("".join(map(line.format, versions)), self.root)
                      for versions in (["12.0.1"], ["9.0.1", "12.0.1"]))
        verdict = gate(base, head)
        self.assertEqual((verdict.new, verdict.old), (head[:1], head[1:]))

    def test_reads_the_origins_msbuild_writes(self):
        log = (f"{self.root}/A.csproj : warning NU1603: Newer found. [{self.root}/A.sln]\n"
               "MSBUILD : error MSB1009: No project.\n"
               f"CSC : warning CS8784: Generator failed. [{self.root}/A.csproj]\n"
               f"{self.root}/A.targets(9,5): error : Too large. [{self.root}/A.csproj]\n")
        found = parse_build(log, self.root)
        self.assertEqual([(f.path, f.line, f.rule, f.level) for f in found], [
            ("A.csproj", 0, "NU1603", "warning"), ("MSBUILD", 0, "MSB1009", "error"),
            ("CSC", 0, "CS8784", "warning"), ("A.targets", 9, "", "error")])
        self.assertEqual(found[0].flagged, "Newer found.")

    def test_a_message_never_names_the_folder_of_its_side(self):
        found = parse_build(f"CSC : warning X1: No file {self.root / 'a.txt'} [{self.root}/A.csproj]\n", self.root)
        self.assertEqual(found[0].flagged, "No file a.txt")

    def test_a_message_keeps_its_backslash(self):
        found = parse_build("A.cs(1,1): error CS1056: Unexpected character '\\' [A.csproj]\n", self.root)
        self.assertEqual(found[0].message, "Unexpected character '\\'")

    def test_a_message_keeps_its_brackets_and_a_second_line_adds_nothing(self):
        found = parse_build("A.cs(1,1): warning X1: Use [Flag] here [A.csproj]\n  more text\n", self.root)
        self.assertEqual([f.message for f in found], ["Use [Flag] here"])

    def test_an_unknown_build_log_raises(self):
        with self.assertRaises(ValueError):
            parse_build("something else\n", self.root)

    def sarif(self, uri, region, **run):
        return json.dumps({"runs": [{"results": [
            {"ruleId": "R", "level": level, "message": {"text": level}, "locations": [
                {"physicalLocation": {"artifactLocation": {"uri": uri}, "region": region}}]}
            for level in ("error", "warning", "note")], **run}]})

    def test_reads_inspection_results(self):
        self.write("src/A B.cs", "\nint first =\n    2;\n")
        found = parse_inspection(self.sarif(
            "src/A%20B.cs", {"startLine": 2, "startColumn": 5, "endLine": 3, "endColumn": 7}), self.root)
        self.assertEqual([f.level for f in found], ["error", "warning", "suggestion"])
        self.assertEqual(found[0], Finding(INSPECTION, "src/A B.cs", 2, "R", "error", "error", "first ="))

    def test_a_finding_about_the_whole_solution_pairs_by_its_message(self):
        report = json.dumps({"runs": [{"results": [{"ruleId": "R", "level": "warning", "message": {"text": "T"}}]}]})
        self.assertEqual(parse_inspection(report, self.root), [Finding(INSPECTION, "", 0, "R", "T", "warning", "T")])

    def test_an_inspection_that_reports_its_own_failure_raises(self):
        for report in ('{"runs": []}', self.sarif("A.cs", {}, invocations=[{"executionSuccessful": False}])):
            with self.assertRaises(ValueError):
                parse_inspection(report, self.root)

    def test_drops_only_the_inspection_findings_the_compiler_reports(self):
        repeat = finding(rule="CSharpWarnings::CS8602", tool=INSPECTION)
        others = [finding(rule="CSharpWarnings::CS8602", tool=INSPECTION, line=5), finding(rule="R", tool=INSPECTION)]
        self.assertEqual(without_repeats([finding(), repeat, *others]), [finding(), *others])


class CleanupTests(unittest.TestCase):
    def test_each_file_is_one_finding_at_the_first_change(self):
        parts = [f"diff --git a/{name} b/{name}\nindex 1..2 100644\n--- a/{name}{end}\n+++ b/{name}{end}\n"
                 for name, end in (("src/A.cs", ""), ("B C.cs", "\t"))]
        parts[0] += "@@ -3,3 +3,3 @@ class A\n {\n \n-int  a;\n+int a;\n@@ -20 +20 @@\n-int  b;\n+int b;\n"
        parts[1] += "@@ -1 +1 @@\n-a ;\n+a;\n\\ No newline at end of file\n"
        found = parse_cleanup("".join(parts), Path())
        self.assertEqual([(f.path, f.line, f.level, f.diff) for f in found],
                         [("src/A.cs", 5, "warning", parts[0]), ("B C.cs", 1, "warning", parts[1])])

    def test_code_that_looks_like_a_diff_is_content(self):
        found = parse_cleanup("diff --git a/A.cs b/A.cs\n--- a/A.cs\n+++ b/A.cs\n@@ -1,2 +1,2 @@\n"
                              "--- a/B.cs  x\rdiff --git a/B.cs b/B.cs\n+++ b/B.cs\n@@ -9 +9 @@\n", Path())
        self.assertEqual([(f.path, f.line) for f in found], [("A.cs", 1)])

    def test_a_tidy_solution_has_no_findings(self):
        self.assertEqual(parse_cleanup("", Path()), [])


class PullRequestTests(unittest.TestCase):
    """Runs the action's script and module on two commits. The stand-in for `dotnet` cleans up double spaces, and its
    build fails on a file named `Broken.cs`.
    """

    DOTNET = """#!/usr/bin/env bash
for argument; do case $argument in
  -flp:LogFile=*)
    log=${argument#*=}
    if [ -f Broken.cs ]; then echo 'Broken.cs(1,1,1,2): error CS1: Broken. [A.csproj]' > "${log%;*}"; exit 1; fi
    : > "${log%;*}" ;;
  --output=*) echo '{"runs": [{"results": []}]}' > "${argument#*=}" ;;
  cleanupcode) sed -i 's/  */ /g' *.cs ;;
esac; done
"""
    TIDY = "".join(f"int item{number} = {number};\n" for number in range(9))
    UNTIDY = TIDY.replace("item4 =", "item4  =")
    NEW_MESS = UNTIDY.replace("item7 =", "item7  =")

    def check(self, base, head):
        """Gives the exit code, the log, and the comment for a pull request that turns one set of files into another."""
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        repository, self.out = temp / "repository", temp / "code-quality"
        for folder in (repository, self.out, temp / "bin"):
            folder.mkdir()
        (temp / "bin" / "dotnet").write_text(self.DOTNET, newline="\n")
        (temp / "bin" / "dotnet").chmod(0o755)
        env = {**os.environ, "RUNNER_TEMP": temp.as_posix(), "SOLUTION": "A.sln",
               "PATH": f"{temp / 'bin'}{os.pathsep}{os.environ['PATH']}"}

        def git(*command):
            options = "-c", "user.name=a", "-c", "user.email=a", "-c", "core.autocrlf=false"
            return subprocess.run(["git", *options, *command], cwd=repository, check=True, capture_output=True).stdout

        git("init", "-q")
        for side, files in (("base", base), ("head", head)):
            git("rm", "-rq", "--ignore-unmatch", ".")
            for path, source in {"A.sln": "", **files}.items():
                if source is not None:
                    (repository / path).parent.mkdir(exist_ok=True)
                    (repository / path).write_bytes(source.encode())
            git("add", "--all")
            git("commit", "-qm", side, "--allow-empty")
            git("tag", side)
        for side in ("head", "base"):
            subprocess.run([shutil.which("bash"), str(ROOT / "actions/code-quality/inspect.sh"), side, side],
                           cwd=repository, env=env, capture_output=True)
        renames = "diff", "--name-status", "--find-renames", "--diff-filter=R", "-z"
        (self.out / "renames").write_bytes(git(*renames, "base", "head"))
        return run_module(temp)

    def test_the_gate_for_cleanup(self):
        tidy, untidy, new_mess = self.TIDY, self.UNTIDY, self.NEW_MESS
        ignored = {".gitignore": "*.DotSettings\n.editorconfig\n.config/\n"}
        for name, base, head, code in (
                ("a tidy file becomes untidy", {"A.cs": tidy}, {"A.cs": untidy}, 1),
                ("a new file is untidy", {"A.cs": untidy}, {"A.cs": untidy, "B.cs": untidy}, 1),
                ("one file is tidied and another becomes untidy",
                 {"A.cs": untidy, "B.cs": tidy}, {"A.cs": tidy, "B.cs": untidy}, 1),
                ("an attribute hides the file from a diff",
                 {"A.cs": tidy}, {"A.cs": untidy, ".gitattributes": "*.cs -diff\n"}, 1),
                ("an untidy file gets new mess", {"A.cs": untidy}, {"A.cs": new_mess}, 0),
                ("an untidy file loses the line with the mess",
                 {"A.cs": new_mess}, {"A.cs": new_mess.replace("int item4  = 4;\n", "")}, 0),
                ("an untidy file gets a new name and new mess", {"Old Name.cs": untidy}, {"New Name.cs": new_mess}, 0),
                ("an untidy file is tidied", {"A.cs": untidy}, {"A.cs": tidy}, 0),
                ("Git ignores the rule files", {"A.cs": tidy, **ignored}, {"A.cs": tidy * 2, **ignored}, 0),
                ("the repository gets its own tools",
                 {"A.cs": tidy}, {"A.cs": tidy, ".config/dotnet-tools.json": "{}"}, 0),
                ("the solution gets a new name and a file becomes untidy",
                 {"A.sln": None, "Old.sln": "", "A.cs": tidy}, {"A.cs": untidy}, 1)):
            with self.subTest(name):
                self.assertEqual(self.check(base, head)[0], code)

    def test_a_pull_request_that_repairs_the_base_lists_its_findings(self):
        code, log, comment = self.check({"A.cs": self.UNTIDY, "Broken.cs": ""}, {"A.cs": self.UNTIDY})
        self.assertEqual(code, 0)
        self.assertIn("**1 untidy file**", comment)
        self.assertIn("A.cs:5", comment)
        self.assertIn("uncompared warning: A.cs:5:", log)

    def test_every_finding_is_new_when_the_base_has_no_solution(self):
        code, _, comment = self.check({"A.sln": None, "README.md": ""}, {"A.cs": self.UNTIDY})
        self.assertEqual(code, 1)
        self.assertIn("**1 newly untidy file**", comment)

    def test_nothing_blocks_when_the_base_has_its_solution_in_a_folder(self):
        code, _, comment = self.check({"A.sln": None, "src/A.sln": "", "A.cs": self.UNTIDY}, {"A.cs": self.UNTIDY})
        self.assertEqual(code, 0)
        self.assertIn("**1 untidy file**", comment)

    def test_cleanup_leaves_the_source_for_the_report(self):
        self.check({}, {"A.cs": self.UNTIDY})
        self.assertEqual((self.out / "head" / "tree" / "A.cs").read_bytes().decode(), self.UNTIDY)

    def test_the_log_shows_the_changes_to_each_newly_untidy_file(self):
        _, log, _ = self.check({"A.cs": self.UNTIDY, "B.cs": self.TIDY}, {"A.cs": self.UNTIDY, "B.cs": self.NEW_MESS})
        for number in (4, 7):
            self.assertEqual(log.count(f"-int item{number}  = {number};\n+int item{number} = {number};\n"), 1)


class RulesTests(unittest.TestCase):
    def test_no_compiler_rule_is_an_error(self):
        """A rule at `error` stops the build. An update that raised one would block every repository that breaks it."""
        rules = (ROOT / "actions/code-quality/rules/.editorconfig").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^[^#\n]*[=:]\s*error\b.*", rules, re.MULTILINE | re.IGNORECASE), [])


class MarkdownTests(unittest.TestCase):
    def test_a_clean_run_passes(self):
        body = markdown(gate([], []), CONTEXT)
        self.assertIn("## ✅ Code quality passes: nothing to fix", body)
        self.assertIn("warnings-0-6e7781", body)
        self.assertNotIn("CAUTION", body)

    def test_a_clean_run_praises_what_it_fixed(self):
        body = markdown(gate([finding(), finding("second")], [finding()]), CONTEXT)
        self.assertIn("passes: 1 fixed", body)
        self.assertIn("clears 1 finding.", body)
        self.assertIn("warnings-1%20%E2%88%921-1a7f37", body)

    def test_a_swap_shows_both_sides(self):
        body = markdown(gate([finding()], [finding("second")]), CONTEXT)
        self.assertIn("fails: 1 to fix", body)
        self.assertIn("adds 1 finding and clears 1. A cleared finding doesn't make up for a new one. Fix every item "
                      "marked ❌ to merge.", body)
        self.assertIn("warnings-1-cf222e", body)

    def test_links_each_new_finding(self):
        body = markdown(gate([], [finding()]), CONTEXT)
        self.assertIn("**1 new compiler warning**", body)
        self.assertIn("[<code>A.cs:4</code>](https://github.com/o/r/blob/abc/src/A.cs#L4) Possible null. "
                      "<code>CS8602</code>", body)
        self.assertIn("warnings-1%20%2B1-cf222e", body)

    def test_counts_errors_and_warnings_apart(self):
        body = markdown(gate([], [finding(tool=INSPECTION, level="error"), finding(tool=INSPECTION)]), CONTEXT)
        self.assertIn("**1 new inspection error and 1 new inspection warning**", body)

    def test_an_untidy_file_shows_the_command(self):
        body = markdown(gate([], [finding(tool=CLEANUP)]), CONTEXT)
        self.assertIn("**1 newly untidy file**", body)
        self.assertIn("Commit only the files listed above. The job log lists every file and shows each change.", body)
        self.assertIn("jb cleanupcode A.sln", body)

    def test_lists_old_findings_without_blocking(self):
        body = markdown(gate([finding()], [finding()]), CONTEXT)
        self.assertIn("passes: nothing new to fix", body)
        self.assertIn("<summary>1 finding from before this pull request</summary>", body)
        self.assertIn("A.cs:4", body)

    def test_lists_new_suggestions_without_blocking(self):
        body = markdown(gate([], [finding(level="suggestion")]), CONTEXT)
        self.assertIn("✅", body)
        self.assertIn("<summary>1 new suggestion</summary>", body)

    def test_a_broken_build_lists_only_errors(self):
        head = Side([finding(), finding(rule="CS0103", level="error")], {INSPECTION, CLEANUP})
        body = markdown(compare(Side([]), head, {}), CONTEXT)
        self.assertIn("the build is broken", body)
        self.assertIn("**1 build error**", body)
        self.assertIn("Fix every error below to merge. The other tools need a build, so they did not run.", body)
        self.assertNotIn("CS8602", body)

    def test_a_build_broken_on_both_sides_lists_each_error_once(self):
        both = Side([finding(rule="CS0103", level="error"), finding("second")], {INSPECTION, CLEANUP})
        body = markdown(compare(both, both, {}), CONTEXT)
        self.assertIn("The base branch doesn't build either. Fix every error below to merge.", body)
        self.assertEqual(body.count("CS0103"), 1)

    def test_a_repair_lists_its_findings_without_blocking(self):
        broken = Side([finding(level="error")], {INSPECTION, CLEANUP})
        findings = [finding(tool=INSPECTION), finding(level="suggestion", tool=INSPECTION)]
        body = markdown(compare(broken, Side(findings), {}), CONTEXT)
        self.assertIn("## ✅ Code quality passes: 1 finding not compared", body)
        self.assertIn("The base branch doesn't build, so the check couldn't compare these findings with it. They don't "
                      "block merging.", body)
        self.assertIn("- ⚠️ **1 inspection warning**", body)
        self.assertIn("warnings-1-6e7781", body)
        self.assertIn("<summary>1 suggestion, including any from before this pull request</summary>", body)
        self.assertNotIn("❌", body)
        clean = markdown(compare(broken, Side([]), {}), CONTEXT)
        self.assertIn("passes: nothing to fix", clean)
        self.assertNotIn("compare these", clean)
        unfinished = markdown(compare(broken, Side(findings[:1] + [finding()], {CLEANUP}), {}), CONTEXT)
        self.assertIn("says why. The base branch doesn't build, so", unfinished)
        self.assertNotIn("Fix every item", unfinished)

    def test_each_unfinished_tool_has_a_badge(self):
        body = markdown(compare(Side([]), Side([], {INSPECTION, CLEANUP}), {}), CONTEXT)
        self.assertIn("fails: a tool did not finish", body)
        self.assertIn("inspection-did%20not%20finish", body)
        self.assertIn("cleanup-did%20not%20finish", body)
        self.assertIn("The badges above name each tool that did not finish. Open the [workflow run]"
                      "(https://github.com/o/r/actions/runs/1) and read the output of the Check step from the top. The "
                      "first error there says why.\n", body)
        self.assertIn("warnings-0", body)

    def test_counts_nothing_without_a_compiler_result(self):
        body = markdown(compare(Side([]), Side([], {COMPILER, INSPECTION, CLEANUP}), {}), CONTEXT)
        self.assertIn("compiler-did%20not%20finish", body)
        self.assertNotIn("warnings-0", body)

    def test_a_tool_with_no_base_result_lists_nothing_as_new(self):
        head = Side([finding(tool=INSPECTION, path="src/Old.cs"), finding()])
        body = markdown(compare(Side([], {INSPECTION}), head, {}), CONTEXT)
        self.assertIn("The first error there says why. Fix every item marked ❌ too.", body)
        self.assertIn("A.cs:4", body)
        self.assertNotIn("Old.cs", body)
        self.assertIn("warnings-2-cf222e", body)
        only_old = Side(head.findings[:1])
        self.assertIn("warnings-1-6e7781", markdown(compare(Side([], {INSPECTION}), only_old, {}), CONTEXT))

    def test_a_base_build_with_no_result_is_not_called_broken(self):
        base = Side([], {COMPILER, INSPECTION, CLEANUP})
        body = markdown(compare(base, Side([finding()]), {}), CONTEXT)
        self.assertIn("passes: 1 finding not compared", body)
        self.assertIn("The base branch's build gave no result, so the check couldn't compare these findings with it. "
                      "They don't block merging. If the base branch does build, run the job again.", body)
        broken = markdown(compare(base, Side([finding(level="error")], {INSPECTION, CLEANUP}), {}), CONTEXT)
        self.assertIn("The base branch's build gave no result. Fix every error below to merge.", broken)
        for comment in (body, broken):
            self.assertNotIn("The base branch doesn't build", comment)

    def test_a_missing_result_on_the_base_shows_no_net_change(self):
        broken = Side([finding(level="error")], {INSPECTION, CLEANUP})
        body = markdown(compare(broken, Side([finding(level="suggestion", tool=INSPECTION)]), {}), CONTEXT)
        self.assertIn("suggestions-1-6e7781", body)

    def test_stops_a_long_list(self):
        body = markdown(gate([], [finding(line=n) for n in range(1, 14)]), CONTEXT)
        self.assertIn("3 more in the job log", body)

    def test_the_longest_comment_fits_the_limit_on_github(self):
        def many(tool, path, level="warning"):
            return [Finding(tool, path, line, "R" * 40, "$" * 900, level, f"{line}" + "$" * 900) for line in range(30)]

        old = many(COMPILER, "src/Old.cs")
        head = [*old, *(f for tool in (COMPILER, INSPECTION, CLEANUP) for f in many(tool, "src/New.cs")),
                *many(INSPECTION, "src/New.cs", "suggestion")]
        self.assertLess(len(markdown(gate(old, head), CONTEXT)), 65_536)

    def test_escapes_tool_text(self):
        hostile = Finding(COMPILER, "x` @someone $a$.cs", 1, "X", "List<int> by @someone in #12\nnext", "warning", "x")
        body = markdown(gate([], [hostile]), CONTEXT)
        self.assertIn("List&lt;int&gt; by @<!-- -->someone in #<!-- -->12 next", body)
        self.assertIn(r"[<code>x\` @<!-- -->someone <span>$</span>a<span>$</span>.cs:1</code>](", body)


class CommandTests(unittest.TestCase):
    WARNING = "A.cs(1,1,1,6): warning X1: M [A.csproj]\n"

    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.out = self.temp / "code-quality"
        for side in ("base", "head"):
            finish(self.out / side)
            (self.out / side / "tree" / "A.cs").write_text("first second\n")
        (self.out / "renames").write_text("")

    def report(self):
        code, self.log, body = run_module(self.temp)
        self.assertEqual((self.temp / "summary.md").read_text(encoding="utf-8"), body)
        return code, body

    def test_a_clean_run_passes(self):
        self.assertEqual(self.report()[0], 0)

    def test_a_new_finding_fails(self):
        (self.out / "head" / "build.log").write_text(self.WARNING)
        self.assertEqual(self.report()[0], 1)

    def test_an_old_finding_in_a_renamed_file_passes(self):
        (self.out / "base" / "build.log").write_text(self.WARNING)
        (self.out / "head" / "build.log").write_text(self.WARNING.replace("A.cs", "B.cs"))
        (self.out / "head" / "tree" / "A.cs").rename(self.out / "head" / "tree" / "B.cs")
        (self.out / "renames").write_text("R087\0C.cs\0D.cs\0R100\0A.cs\0B.cs\0")
        self.assertEqual(self.report()[0], 0)

    def test_each_missing_result_fails(self):
        for side in ("base", "head"):
            for name in ("build.log", "inspection.sarif", "cleanup.diff"):
                if (side, name) == ("base", "build.log"):
                    # A base that never reached its build blocks only a pull request with a finding.
                    continue
                with self.subTest(side=side, name=name):
                    result = self.out / side / name
                    kept = result.read_text()
                    result.unlink()
                    (self.temp / "summary.md").unlink(missing_ok=True)
                    code, body = self.report()
                    self.assertEqual(code, 1)
                    self.assertIn("did not finish", body)
                    result.write_text(kept)

    def test_the_log_calls_a_finding_new_only_after_a_comparison(self):
        (self.out / "head" / "build.log").write_text(self.WARNING)
        (self.out / "head" / "cleanup.diff").write_bytes(
            b"diff --git a/A.cs b/A.cs\n--- a/A.cs\n+++ b/A.cs\n@@ -1 +1 @@\n-x  y\n+x y\n")
        (self.out / "base" / "cleanup.diff").unlink()
        self.assertEqual(self.report()[0], 1)
        self.assertIn("\nnew warning: A.cs:1: M X1\n", self.log)
        self.assertIn("\nuncompared warning: A.cs:1: Untidy file.", self.log)

    def test_a_tool_that_needs_a_build_is_no_error_in_the_log(self):
        base = self.out / "base"
        (base / "build.log").write_text(self.WARNING.replace("warning", "error"))
        (base / "inspection.sarif").rename(base / "unfinished.sarif")
        self.assertEqual(self.report()[0], 0)
        self.assertIn("The inspection step needs a build, so it did not run on the base branch.", self.log)
        self.assertNotIn("::error::", self.log)

    def test_reads_a_result_that_is_not_utf_8(self):
        (self.out / "head" / "cleanup.diff").write_bytes(
            b"diff --git a/A.cs b/A.cs\n--- a/A.cs\n+++ b/A.cs\n@@ -1 +1 @@\n-// \xa9  x\n+// \xa9 x\n")
        self.assertIn("**1 newly untidy file**", self.report()[1])

    def test_tool_text_cannot_issue_a_workflow_command(self):
        (self.out / "head" / "build.log").write_text("A.cs(1,1,1,6): warning X1: ##[error]One [A.csproj]\n")
        (self.out / "head" / "cleanup.diff").write_bytes(
            b"diff --git a/A.cs b/A.cs\n--- a/A.cs\n+++ b/A.cs\n@@ -1 +1 @@\n-x  ##[error]Two\r::error::Three\n+x\n")
        tokens = set()
        for _ in range(2):
            (self.temp / "summary.md").unlink(missing_ok=True)
            self.report()
            # The runner ignores every command from the first line until it reads the token again.
            token, tool_text, rest = re.fullmatch(
                r"::stop-commands::(\w{32,})\n(.*)\n::\1::\n(.*)", self.log, re.DOTALL).groups()
            for hostile in ("##[error]One", "##[error]Two", "::error::Three"):
                self.assertIn(hostile, tool_text)
            self.assertEqual(rest, "")
            tokens.add(token)
        self.assertEqual(len(tokens), 2)

    def test_an_unreadable_result_still_writes_a_failing_comment(self):
        (self.out / "head" / "inspection.sarif").write_text("{")
        self.assertEqual(self.report()[0], 1)


if __name__ == "__main__":
    unittest.main()
