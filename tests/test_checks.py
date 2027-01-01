"""Gives the shared check module the results of the tools, and reads the exit code and the comment.

`recorded/` holds what `dotnet` and `jb` wrote about the seeded pull request, with `{root}` in place of the folder they
ran in. Each inspection report keeps only the fields that the check reads. `test_real_tools.py` runs the tools again.
"""

import json
import re
import tempfile
import unittest
from pathlib import Path

from code_quality import BASE, BROKEN, CHECK, CLEAN, DOTNET, FAULTY, REPORT, TO_FIX, pull_request
from pull_request import ROOT, expected

EMPTY = '{"runs": [{"results": []}]}'
# What a build writes when a download fails, and then what it writes when something stops it.
NO_RESULT = (
    (
        "/sdk/NuGet.targets(196,5): error : Failed to download package 'Some.Package.1.0.0' from "
        "'https://api.nuget.org/some.package.1.0.0.nupkg'. [{root}/App.sln]\n"
        "/sdk/NuGet.targets(196,5): error : Response status code does not indicate success: 503. [{root}/App.sln]\n"
    ),
    (
        "/sdk/NuGet.targets(196,5): error : The feed 'nuget.org' lists package 'Some.Package.1.0.0' but multiple "
        "attempts to download the nupkg have failed. The feed is invalid, or packages were removed. [{root}/App.sln]\n"
    ),
    (
        "{root}/App.csproj : error NU1301: Unable to load the service index for source https://api.nuget.org/index.json. "
        "[{root}/App.sln]\n"
    ),
    (
        '{root}/App.csproj : error : Could not resolve SDK "Some.Sdk".\n'
        "{root}/App.csproj : error :   Failed to download package 'Some.Sdk.1.0.0' from 'https://api.nuget.org/some'.\n"
        "{root}/App.csproj : error MSB4236: The SDK 'Some.Sdk/1.0.0' specified could not be found.\n"
    ),
    (
        "{root}/App.csproj : warning : Unable to load the service index for source https://api.nuget.org/index.json.\n"
        "{root}/App.csproj : error MSB4236: The SDK 'Some.Sdk/1.0.0' specified could not be found.\n"
    ),
    'MSBUILD : error MSB4166: Child node "2" exited prematurely. Shutting down.\n',
    '/sdk/Microsoft.CSharp.Core.targets(89,5): error MSB6006: "csc.dll" exited with code 137. [{root}/App.csproj]\n',
    "CSC : error CS0016: Could not write to output file 'A.dll' -- 'No space left on device' [{root}/App.csproj]\n",
    (
        "CSC : error CS8104: An error occurred while writing the output file: System.IO.IOException: No space left on "
        "device. [{root}/App.csproj]\n"
    ),
    "MSBUILD : error MSB4014: The build stopped unexpectedly because of an internal failure.\n",
    (
        "MSBUILD : error MSB5003: Failed to create a temporary file. Temporary files folder is full or its path is "
        "incorrect. No space left on device\n"
    ),
    # The next project then can't find what the first one didn't write.
    (
        '/sdk/Microsoft.Common.targets(5,5): error MSB3021: Unable to copy file "A.dll". No space left on device\n'
        "CSC : error CS0006: Metadata file 'A.dll' could not be found [{root}/App.csproj]\n"
    ),
)


class ReportTests(unittest.TestCase):
    """Runs the report on results that a test writes."""

    maxDiff = None

    def setUp(self):
        self.pull = pull_request(Path(self.enterContext(tempfile.TemporaryDirectory())))
        (self.pull.out / "tools").write_text("compiler inspection cleanup\n")

    def write(self, side, files, build="", inspection=EMPTY, cleanup=""):
        """Writes one commit's source and its results. A result of `None` is a tool that didn't finish."""
        folder = self.pull.out / side
        (folder / "tree").mkdir(parents=True, exist_ok=True)
        root = (folder / "tree").resolve().as_posix()
        for path, source in files.items():
            (folder / "tree" / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / "tree" / path).write_text(source, encoding="utf-8")
        for name, content in (("build.log", build), ("inspection.sarif", inspection), ("cleanup.diff", cleanup)):
            (folder / name).unlink(missing_ok=True)
            if content is not None:
                content = content if isinstance(content, bytes) else content.replace("{root}", root).encode()
                (folder / name).write_bytes(content)

    def recorded(self, side, name, files, **changes):
        """Writes what `dotnet` and `jb` reported about one commit of the seeded pull request."""
        results = {
            tool: file.read_text(encoding="utf-8") if file.exists() else None
            for tool, file in (
                (file.split(".")[0], ROOT / "tests" / "recorded" / name / file)
                for file in ("build.log", "inspection.sarif", "cleanup.diff")
            )
        }
        self.write(side, files, **results | changes)

    def report(self):
        (self.pull.out.parent / "summary.md").unlink(missing_ok=True)
        code, self.log = self.pull.run(REPORT)
        # A pull request from a fork has its report only on the run's page.
        self.assertEqual((self.pull.out.parent / "summary.md").read_text(encoding="utf-8"), self.pull.comment, self.log)
        return code


class CommentTests(ReportTests):
    def check(self, comment, code):
        self.assertEqual((self.report(), self.pull.comment), (code, expected(comment)), self.log)

    def test_nothing_new(self):
        self.recorded("base", "base", BASE)
        self.recorded("head", "clean", CLEAN)
        self.check("passes", 0)

    def test_every_kind_of_fault(self):
        self.recorded("base", "base", BASE)
        self.recorded("head", "faulty", FAULTY)
        (self.pull.out / "changes.diff").write_text(
            "diff --git a/src/App/Faults.cs b/src/App/Faults.cs\n--- a/src/App/Faults.cs\n+++ b/src/App/Faults.cs\n"
            "@@ -12,0 +29 @@\n+#pragma warning disable CS8602\n"
            "diff --git a/src/Outside/Outside.csproj b/src/Outside/Outside.csproj\n--- /dev/null\n"
            "+++ b/src/Outside/Outside.csproj\n@@ -0,0 +4 @@\n+    <AnalysisMode>None</AnalysisMode>\n",
            newline="\n",
        )
        (self.pull.out / "checks").write_text(".github/workflows/code_quality.yml\0")
        (self.pull.out / "head" / "outside").write_text("src/Outside/Outside.csproj\n")
        self.check("fails", TO_FIX)

    def test_old_faults_fixed(self):
        self.recorded("base", "faulty", FAULTY)
        self.write("head", {})
        self.check("fixed", 0)

    def test_a_build_that_fails(self):
        self.recorded("base", "base", BASE)
        self.recorded("head", "broken", {**BASE, "src/App/Broken.cs": BROKEN})
        self.check("broken", TO_FIX)

    def test_a_repair_of_a_base_branch_that_does_not_compile(self):
        self.recorded("base", "broken", {**BASE, "src/App/Broken.cs": BROKEN})
        self.recorded("head", "base", BASE)
        self.check("repair", 0)
        self.assertNotIn("::error::", self.log)

    def test_a_base_branch_whose_build_does_not_finish(self):
        self.recorded("head", "clean", CLEAN)
        for log in NO_RESULT:
            with self.subTest(log):
                self.write("base", BASE, log, None, None)
                self.check("no_base_result", 1)

    def test_a_tool_that_does_not_finish(self):
        self.recorded("base", "base", BASE)
        self.recorded("head", "faulty", FAULTY, inspection=None)
        self.check("unfinished", 1)

    def test_the_longest_comment_fits_the_limit_on_github(self):
        line = "$" * 90 + "{0}/New.cs({0},1,{0},2): warning " + "X" * 40 + ": {0}" + "$" * 900 + "\n"
        build = "".join(map(line.format, range(1, 31)))
        results = [
            {"ruleId": "R" * 40, "level": level, "message": {"text": f"{number}" + "$" * 900}}
            for number in range(30)
            for level in ("warning", "note")
        ]
        diff = "".join(
            f"diff --git a/{0} b/{0}\n--- a/{0}\n+++ b/{0}\n@@ -1 +1 @@\n-a\n+b\n".format("$" * 90 + str(n))
            for n in range(30)
        )
        self.write("base", {}, build.replace("New", "Old"))
        self.write("head", {}, build.replace("New", "Old") + build, json.dumps({"runs": [{"results": results}]}), diff)
        (self.pull.out / "changes.diff").write_text(
            "diff --git a/A.cs b/A.cs\n+++ b/A.cs\n@@ -0,0 +1 @@\n"
            + "".join(
                f"+#pragma warning disable {'$' * 900}{number} {reason}\n"
                for number in range(30)
                for reason in ("", "// A reason in words " + "$" * 900)
            ),
            newline="\n",
        )
        for name, separator in (("head/outside", "\n"), ("checks", "\0")):
            (self.pull.out / name).write_text(
                "".join("$" * 200 + f"{number}/A.csproj{separator}" for number in range(30))
            )
        self.assertEqual(self.report(), TO_FIX)
        self.assertIn("20 more in the job log", self.pull.comment)
        self.assertLess(len(self.pull.comment), 65_536)

    def test_a_repeated_name_shows_its_path(self):
        self.write("base", {})
        self.write(
            "head",
            {},
            "".join(
                f"{path}(1,1): warning X1: A fault\n"
                for path in ("/sdk/8/X.targets", "/sdk/9/X.targets", "A.cs", "src/A.cs", "src/B.cs")
            ),
        )
        self.assertEqual(self.report(), TO_FIX)
        # The first two aren't in the repository, so they have no link.
        self.assertEqual(
            re.findall(r"- \[?<code>(.*?)</code>", self.pull.comment),
            ["/sdk/8/X.targets:1", "/sdk/9/X.targets:1", "A.cs:1", "src/A.cs:1", "B.cs:1"],
        )

    def test_tool_text_stays_text(self):
        """A code snippet could otherwise mention a stranger or break the layout."""
        self.write("base", {})
        self.write("head", {}, "x` @someone $a$.cs(1,1): warning X1: List<int> by @someone in #12\n")
        self.assertEqual(self.report(), TO_FIX)
        self.assertIn("List&lt;int&gt; by @<!-- -->someone in #<!-- -->12", self.pull.comment)
        self.assertIn(r"[<code>x\` @<!-- -->someone <span>$</span>a<span>$</span>.cs:1</code>](", self.pull.comment)


# A fault in the source of a gate case: the tool, the level, the rule, and then the code that the tool points at.
FAULT = re.compile(r"\{(compiler|inspection|both) (error|warning|suggestion) (\w+): (.*?)\}")
SAME = "class A { void B() { C({compiler warning X1: d}); } }\n"
WHOLE = "class A { }\n"


class GateTests(ReportTests):
    def write_faults(self, side, files):
        """Writes the results that the tools give for the marked faults."""
        build, results = "", []
        for path, source in files.items():
            for number, line in enumerate(source.split("\n"), 1):
                while fault := FAULT.search(line):
                    tool, level, rule, code = fault.groups()
                    # The tools count columns in UTF-16.
                    start = len(line[: fault.start()].encode("utf-16-le")) // 2 + 1
                    line = line[: fault.start()] + code + line[fault.end() :]
                    end = start + len(code)
                    if tool != "inspection":
                        # A build repeats a warning for each target framework.
                        build += "".join(
                            f"{{root}}/{path}({number},{start},{number},{end}): {level} {rule}: A fault. "
                            f"[{{root}}/A.csproj::TargetFramework=net{net}.0]\n"
                            for net in (9, 10)
                        )
                    if tool != "compiler":
                        results.append(
                            {
                                "ruleId": f"CSharpWarnings::{rule}" if tool == "both" else rule,
                                "level": "note" if level == "suggestion" else level,
                                "message": {"text": "A fault"},
                                "locations": [
                                    {
                                        "physicalLocation": {
                                            "artifactLocation": {"uri": path.replace(" ", "%20")},
                                            "region": {
                                                "startLine": number,
                                                "startColumn": start,
                                                "endLine": number,
                                                "endColumn": end,
                                            },
                                        }
                                    }
                                ],
                            }
                        )
        self.write(
            side,
            {path: FAULT.sub(r"\4", source) for path, source in files.items()},
            build,
            json.dumps({"runs": [{"results": results}]}),
        )

    def test_what_a_change_to_the_code_does(self):
        old, second = SAME, SAME.replace(" B", " E")
        inspection = SAME.replace("compiler", "inspection")
        error = inspection.replace("warning", "error")
        for name, before, after, title, listed in (
            ("a new compiler warning", {"A.cs": WHOLE}, {"A.cs": old}, "fails: 1 to fix", ["A.cs:1"]),
            ("a new inspection warning", {"A.cs": WHOLE}, {"A.cs": inspection}, "fails: 1 to fix", ["A.cs:1"]),
            ("a new inspection error", {"A.cs": WHOLE}, {"A.cs": error}, "fails: 1 to fix", ["A.cs:1"]),
            (
                "a new suggestion",
                {"A.cs": WHOLE},
                {"A.cs": inspection.replace("warning", "suggestion")},
                "passes: nothing to fix",
                [],
            ),
            (
                "the same faults on both sides",
                {"A.cs": old + error},
                {"A.cs": old + error},
                "passes: nothing new to fix",
                [],
            ),
            ("a fix", {"A.cs": old + inspection}, {"A.cs": old}, "passes: 1 fixed", []),
            (
                "a fix and a new fault of the same rule",
                {"A.cs": old},
                {"A.cs": old.replace(": d}", ": e}")},
                "fails: 1 to fix",
                ["A.cs:1"],
            ),
            (
                "a fix and a new fault of another rule",
                {"A.cs": old},
                {"A.cs": old.replace("X1", "X2")},
                "fails: 1 to fix",
                ["A.cs:1"],
            ),
            (
                "a fix and a new fault in another file",
                {"A.cs": old, "B.cs": WHOLE},
                {"A.cs": WHOLE, "B.cs": old},
                "fails: 1 to fix",
                ["B.cs:1"],
            ),
            ("a second copy of an old fault", {"A.cs": old}, {"A.cs": old + second}, "fails: 1 to fix", ["A.cs:2"]),
            (
                "a second copy on the same line",
                {"A.cs": old},
                {"A.cs": old.replace("C({", "C({compiler warning X1: d}, {")},
                "fails: 1 to fix",
                ["A.cs:1"],
            ),
            ("an old fault on another line", {"A.cs": old}, {"A.cs": "\n\n\n" + old}, "passes: nothing new to fix", []),
            (
                "an edit elsewhere on the line of an old fault",
                {"A.cs": old},
                {"A.cs": old.replace("C(", 'Changed("\U0001f600", ')},
                "passes: nothing new to fix",
                [],
            ),
            ("a warning that becomes an error", {"A.cs": inspection}, {"A.cs": error}, "fails: 1 to fix", ["A.cs:1"]),
            (
                "a fault that both tools report",
                {"A B.cs": WHOLE},
                {"A B.cs": SAME.replace("compiler", "both") + inspection},
                "fails: 2 to fix",
                ["A B.cs:1", "A B.cs:2"],
            ),
            (
                "a build that fails on both sides",
                {"A.cs": old.replace("warning", "error")},
                {"A.cs": old.replace("warning", "error")},
                "fails: the build is broken",
                ["A.cs:1"],
            ),
        ):
            with self.subTest(name):
                self.write_faults("base", before)
                self.write_faults("head", after)
                code = self.report()
                comment = self.pull.comment
                results = comment.split("### Details")[0]
                self.assertEqual(comment.split("\n")[0][5:], f"Code quality {title}")
                self.assertEqual(code, TO_FIX if "fails" in title else 0)
                self.assertEqual(re.findall(r"^  - \[<code>(.*?)</code>", results, re.MULTILINE), listed)

    def test_code_that_moves_to_another_file_keeps_its_old_faults(self):
        first, second = (
            f"class {name}\n{{\n"
            + "".join(f"    int item{number} = {name}Size({number});\n" for number in range(5))
            + "    Draw({compiler warning X1: spare});\n}\n"
            for name in ("Map", "Route")
        )
        for name, before, after, new in (
            ("to a file of its own", {"A.cs": first + second}, {"A.cs": first, "B c.cs": second}, 0),
            (
                "above the same fault in another file",
                {"A.cs": second, "B.cs": first},
                {"A.cs": "", "B.cs": second + first},
                0,
            ),
            (
                "with another indent",
                {"A.cs": first + second},
                {"A.cs": first, "B.cs": f"namespace B\n{{\n{second.replace('    ', '        ')}}}\n"},
                0,
            ),
            (
                "out of a file that gets a new name",
                {"A.cs": first * 3 + second},
                {"Æ.cs": first * 3, "B.cs": second},
                0,
            ),
            (
                "with a new word beside the fault",
                {"A.cs": first + second},
                {"A.cs": first, "B.cs": second.replace("Draw(", "await Draw(")},
                0,
            ),
            ("with a second fault", {"A.cs": first + second}, {"A.cs": first, "B.cs": second + SAME}, 1),
            ("with a changed fault", {"A.cs": second}, {"A.cs": "", "B.cs": second.replace("spare", "other")}, 1),
            ("as a copy", {"A.cs": first + second}, {"A.cs": first + second, "B.cs": second}, 1),
        ):
            with self.subTest(name):
                self.pull.merge(before, after)
                renames = self.pull.git("diff", "--name-status", "--find-renames", "--diff-filter=R", "-z", "HEAD^1")
                (self.pull.out / "renames").write_text(renames, encoding="utf-8")
                self.write_faults("base", before)
                self.write_faults("head", after)
                self.assertEqual(self.report(), TO_FIX if new else 0, self.log)
                self.assertEqual(self.log.count("new warning: "), new, self.log)

    def test_a_swap_says_that_the_fix_does_not_count(self):
        self.write_faults("base", {"A.cs": SAME})
        self.write_faults("head", {"A.cs": SAME.replace("X1", "X2")})
        self.assertEqual(self.report(), TO_FIX)
        self.assertIn(
            "adds 1 finding and clears 1. A cleared finding doesn't make up for a new one.", self.pull.comment
        )

    def test_a_package_update_never_blocks_for_an_old_fault(self):
        known = "{root}/A.csproj : warning NU1903: Package 'A.Json' %s has a known vulnerability [{root}/A.sln]\n"
        old = "{root}/A.csproj : warning : : Package A %s is old. [{root}/A.sln]\n"
        inside = "/packages/a.json/%s/build/A.Json.targets(4,5): warning : A.Json %s is old. [{root}/A.csproj]\n"
        framework = "{root}/A.csproj : warning X1: Framework '%s' is out of support. [{root}/A.sln]\n"
        name = "{root}/A.csproj : warning X1: Package '%s' has a known vulnerability. [{root}/A.sln]\n"
        for title, before, after, code in (
            ("a new version", known % "12.0.1", known % "13.0.0-beta.2", 0),
            ("a new version in a warning with no rule", old % "1.0.0", old % "1.0.1", 0),
            ("a new version in the path of a package", inside % ("9.0.0", "9.0.0"), inside % ("9.0.1", "9.0.1"), 0),
            ("another package", known % "12.0.1", known.replace("A.Json", "B.Json") % "12.0.1", TO_FIX),
            ("a second version", known % "12.0.1", known % "9.0.1" + known % "12.0.1", TO_FIX),
            ("another framework", framework % "net6.0", framework % "net5.0", TO_FIX),
            ("a package with a number in its name", name % "A.Shell.14.0", name % "A.Shell.15.0", TO_FIX),
        ):
            with self.subTest(title):
                self.write("base", {}, before)
                self.write("head", {}, after)
                self.assertEqual(self.report(), code)
        # The comment names the version that the pull request added, and not the old one.
        self.write("base", {}, known % "12.0.1")
        self.write("head", {}, known % "9.0.1" + known % "12.0.1")
        self.report()
        self.assertRegex(self.pull.comment, r"\*\*1 new compiler warning\*\*\n.* Package 'A\.Json' 9\.0\.1 has")

    def test_every_missing_or_unreadable_result_fails(self):
        failed = '{"runs": [{"results": [], "invocations": [{"executionSuccessful": false}]}]}'
        for side in ("base", "head"):
            for result in (
                {"build": None},
                {"inspection": None},
                {"cleanup": None},
                {"build": "Not a build log.\n"},
                {"inspection": "{"},
                {"inspection": '{"runs": []}'},
                {"inspection": failed},
                *({"build": log} for log in NO_RESULT),
            ):
                with self.subTest(side=side, result=result):
                    self.write("base", {})
                    self.write("head", {})
                    self.write(side, {}, **result)
                    self.assertEqual(self.report(), 1)
                    self.assertIn("Run the job again", self.pull.comment)

    def test_a_mistake_on_the_base_branch_lets_its_repair_through(self):
        self.write("head", {})
        for error in (
            "{root}/A.csproj : error NU1101: Unable to find package A. [{root}/A.sln]\n",
            "/sdk/Sdk.targets(1,5): error NETSDK1045: The current .NET SDK doesn't support .NET 99.0.\n",
            "CSC : error CS5001: Program does not contain a static 'Main' method [{root}/A.csproj]\n",
            "{root}/A.csproj(9,1): error MSB4025: The project file could not be loaded.\n",
            "{root}/A.cs(1,1,1,2): error GD0001: Missing partial modifier. [{root}/A.csproj]\n",
        ):
            with self.subTest(error):
                self.write("base", {}, error, None, None)
                self.assertEqual(self.report(), 0)

    def test_the_comment_quotes_each_line_that_msbuild_writes(self):
        self.write("base", {})
        self.write(
            "head",
            {},
            (
                "{root}/A.csproj : warning NU1603: Newer found. [{root}/A.sln]\n"
                f"CSC : warning CS8784: No file {(self.pull.out / 'head' / 'tree').resolve() / 'a.txt'} [A.csproj]\n"
                "{root}/A.targets(9,5): warning : Use [Flag] here. [{root}/A.csproj]\n  A second line.\n"
                "{root}/A.cs(1,1): warning CS1056: Unexpected character '\\' [A.csproj]\n"
            ),
            cleanup=(
                # Code can look like a diff, and doesn't have to be UTF-8.
                b"diff --git a/B C.cs b/B C.cs\n--- a/B C.cs\t\n+++ b/B C.cs\t\n@@ -3,2 +3,2 @@ class A\n \xa9\n"
                b"--- a/D.cs  x\rdiff --git a/D.cs b/D.cs\n+++ b/D.cs\n"
            ),
        )
        self.assertEqual(self.report(), TO_FIX)
        found = re.findall(r"^  - \[?<code>(.*?)</code>(?:]\(.*?\))? (.*)", self.pull.comment, re.MULTILINE)
        self.assertEqual(
            found,
            [
                ("A.cs:1", r"Unexpected character '\\' <code>CS1056</code>"),
                ("A.csproj", "Newer found. <code>NU1603</code>"),
                ("A.targets:9", r"Use \[Flag\] here."),
                ("CSC", "No file a.txt <code>CS8784</code>"),
                ("B C.cs:4", "Untidy file. Its formatter changes this line first."),
            ],
        )


class PullRequestTests(unittest.TestCase):
    """Runs the action's steps on a pull request, with a stand-in for `dotnet`."""

    TIDY = "".join(f"int item{number} = {number};\n" for number in range(9))
    UNTIDY = TIDY.replace("item4 =", "item4  =")
    NEW_MESS = UNTIDY.replace("item7 =", "item7  =")

    def open(self, base, head):
        """Opens a pull request that turns one set of files into another."""
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "bin").mkdir()
        (folder / "bin" / "dotnet").write_text(DOTNET, newline="\n")
        (folder / "bin" / "dotnet").chmod(0o755)
        pull = pull_request(folder, "A.sln", folder / "bin")
        pull.merge(
            *(
                {path: source for path, source in {"A.sln": "", **files}.items() if source is not None}
                for files in (base, head)
            )
        )
        return pull

    def check(self, base, head):
        """Gives the exit code, the log, and the comment."""
        pull = self.open(base, head)
        return *pull.run(CHECK), pull.comment

    def test_only_a_file_that_becomes_untidy_is_new(self):
        tidy, untidy, new_mess = self.TIDY, self.UNTIDY, self.NEW_MESS
        renamed = {name: source.replace("item", "thing") for name, source in (("old", untidy), ("new", new_mess))}
        # Git ignores the shared rule files here. The pull request hides its code from a diff, and adds its own tools.
        ignored = {".gitignore": "*.DotSettings\n.editorconfig\n.config/\n"}
        code, log, comment = self.check(
            {
                **ignored,
                "Mess.cs": tidy,
                "Tidied.cs": untidy,
                "NewMess.cs": untidy,
                "LessMess.cs": new_mess,
                "Same.cs": tidy,
                "Old Name.cs": renamed["old"],
            },
            {
                **ignored,
                ".gitattributes": "*.cs -diff\n",
                ".config/dotnet-tools.json": "{}",
                "Mess.cs": new_mess,
                "Tidied.cs": tidy,
                "NewMess.cs": new_mess,
                "Added.cs": untidy,
                "LessMess.cs": new_mess.replace("int item4  = 4;\n", ""),
                "Same.cs": tidy,
                "New Name.cs": renamed["new"],
            },
        )
        self.assertEqual(code, TO_FIX)
        new = re.findall(r"^new warning: (.+?): Untidy file", log, re.MULTILINE)
        self.assertEqual(new, ["Added.cs:5", "Mess.cs:5"])
        self.assertIn("**2 newly untidy files**", comment)
        self.assertIn("-int item7  = 7;\n+int item7 = 7;\n", log)

    def test_a_new_name_for_the_solution_hides_nothing(self):
        code, _, comment = self.check(
            {"A.sln": None, "Old.sln": "", "A.cs": self.TIDY, "B.cs": self.UNTIDY},
            {"A.cs": self.UNTIDY, "B.cs": self.UNTIDY},
        )
        self.assertEqual(code, TO_FIX)
        self.assertIn("**1 newly untidy file**", comment)

    def test_a_base_branch_that_cannot_build_lets_a_repair_through(self):
        for broken in ("Broken.cs", "global.json"):
            with self.subTest(broken):
                code, log, comment = self.check({"A.cs": self.UNTIDY, broken: "{}"}, {"A.cs": self.UNTIDY})
                self.assertEqual(code, 0)
                self.assertIn("**1 untidy file**", comment)
                self.assertIn("uncompared warning: A.cs:5:", log)

    def test_a_pull_request_that_rules_out_the_sdk_fails(self):
        code, _, comment = self.check({"A.cs": self.TIDY}, {"A.cs": self.TIDY, "global.json": "{}"})
        self.assertEqual(code, 1)
        self.assertIn("The .NET 10 SDK is missing, or no installed SDK meets the version in global.json.", comment)

    def test_every_finding_is_new_when_the_base_has_no_solution(self):
        code, _, comment = self.check({"A.sln": None, "README.md": ""}, {"A.cs": self.UNTIDY})
        self.assertEqual(code, TO_FIX)
        self.assertIn("**1 newly untidy file**", comment)

    def test_nothing_blocks_when_the_base_has_its_solution_in_a_folder(self):
        code, _, comment = self.check({"A.sln": None, "src/A.sln": "", "A.cs": self.UNTIDY}, {"A.cs": self.UNTIDY})
        self.assertEqual(code, 0)
        self.assertIn("**1 untidy file**", comment)

    def test_a_project_outside_the_solution_fails(self):
        inside = {"A.sln": "Project(s)\r\n----------\r\nsrc\\A B\\A.csproj\r\n", "src/A B/A.csproj": ""}
        self.assertEqual(self.check({}, inside)[0], 0)
        code, _, comment = self.check(inside, {**inside, "tests/T.csproj": ""})
        self.assertEqual(code, TO_FIX)
        self.assertIn("**1 project outside the solution**\n  - [<code>T.csproj</code>]", comment)

    def test_only_a_change_that_the_check_covers_runs_the_tools(self):
        for path, runs in (("README.md", False), ("src/A.CS", True), (".github/workflows/a.yml", True)):
            with self.subTest(path):
                pull = self.open({path: ""}, {path: "Words.\n"})
                self.assertEqual(pull.run(CHECK)[0], 0)
                # The next step posts the comment that this names, or removes an older one.
                self.assertEqual(pull.output.exists(), runs)

    def test_a_solution_and_scripts_share_one_comment(self):
        fault, tidy = "import os\n", "import os\n\nos.getcwd()\n"
        for name, base, head, code, listed in (
            (
                "a fault in each",
                {"A.cs": self.TIDY, "a.py": tidy},
                {"A.cs": self.UNTIDY, "a.py": fault},
                TO_FIX,
                ["- ❌ **1 newly untidy file**", "- ❌ **1 new Ruff error**"],
            ),
            (
                "a base branch that doesn't build",
                {"Broken.cs": "", "A.cs": self.UNTIDY, "old.py": fault},
                {"A.cs": self.UNTIDY, "old.py": fault, "a.py": fault},
                TO_FIX,
                ["- ⚠️ **1 untidy file**", "- ❌ **1 new Ruff error**"],
            ),
            (
                "a pull request that doesn't build",
                {"old.py": fault},
                {"Broken.cs": "", "old.py": fault, "a.py": fault},
                TO_FIX,
                ["- ❌ **1 build error**", "- ❌ **1 new Ruff error**"],
            ),
            (
                "an old fault beside a repair",
                {"Broken.cs": "", "old.py": fault},
                {"A.cs": "", "old.py": fault, "a.py": tidy},
                0,
                [],
            ),
        ):
            with self.subTest(name):
                pull = self.open(base, head)
                result, log = pull.run(CHECK)
                self.assertEqual(re.findall(r"^- .*\*\*$", pull.comment, re.MULTILINE), listed, log)
                self.assertEqual(result, code)
                self.assertIn("Checked A.sln, Python, comments at", pull.comment)

    def test_the_comment_names_a_changed_workflow_or_pin(self):
        changed = {".github/workflows/tests.yml": "on: push\n", ".github/actions/code-quality/action.yml": "a: b\n"}
        code, _, comment = self.check({"A.cs": ""}, {"A.cs": "", **changed})
        self.assertEqual(code, 0)
        self.assertIn("### Read these before you merge", comment)
        for path in changed:
            self.assertIn(path.replace("_", r"\_"), comment)

    def test_a_new_suppression_needs_a_reason(self):
        pragma, reason = "#pragma warning disable CS8602", "// The caller checks the name."
        package = '<PackageReference Include="A" Version="%s" NoWarn="NU1701" />\n'
        attribute = (
            '[SuppressMessage("Usage", "CA1801:Review unused parameters", Justification = "%s", '
            'Scope = "member", Target = "~M:App.Faults.Length(System.String)~System.Int32")]'
        )
        # Cleanup writes a long attribute this way.
        wrapped = attribute.replace("(", "(\n    ", 1).replace(", ", ",\n    ").replace(")]", "\n)]")
        described = "The game's own code calls this method (by name)."
        with_reason, without_reason, mark = "with a reason", "without a reason", "#"
        cases = {
            "Pragma.cs": ("", pragma, without_reason),
            "Nullable.cs": ("", "#nullable disable", without_reason),
            "ReSharper.cs": ("", "// ReSharper disable All", without_reason),
            "Generated.cs": ("", "// <auto-generated/>", without_reason),
            "Attribute.cs": ("", attribute % "<Pending>", without_reason),
            "Empty.cs": ("", attribute % "", without_reason),
            "Wrapped.cs": (
                "",
                f"{wrapped % '<Pending>'}\nint a; // The next line says something else.",
                without_reason,
            ),
            "Short.cs": ("", f"{pragma} // TODO", without_reason),
            "Documented.cs": ("", f"/// <summary>Reads the length of the name.</summary>\n{pragma}", without_reason),
            "Second.cs": (f"{pragma}\nint a;\n", f"{pragma}\nint a;\n{pragma}\n", without_reason),
            "Project.csproj": ("", "<NoWarn>CS8602</NoWarn>", without_reason),
            "Switch.props": ("", "<Nullable>disable</Nullable>", without_reason),
            "Annotated.props": ("", "<Nullable>annotations</Nullable>", without_reason),
            "Mode.props": ("", "<AnalysisMode>None</AnalysisMode>", without_reason),
            "Older.props": ("", "<AnalysisMode>AllDisabledByDefault</AnalysisMode>", without_reason),
            "Category.props": ("", "<AnalysisModeSecurity>None</AnalysisModeSecurity>", without_reason),
            "Level.props": ("", "<AnalysisLevel>latest-none</AnalysisLevel>", without_reason),
            "Directory.Build.rsp": ("", "-p:RunAnalyzers=false", without_reason),
            "MSBuild.rsp": ("", "-warnAsMessage:CS8602", without_reason),
            "Compiler.rsp": ("", "/nowarn:CS8602", without_reason),
            "Project.csproj.user": ("", "<NoWarn>CS8602</NoWarn>", without_reason),
            "Wide.cs": ("", f"{pragma}\n".encode("utf-16"), without_reason),
            "SameLine.cs": ("", f"{pragma} {reason}", with_reason),
            "LineAbove.cs": ("", f"{reason}\n{pragma}", with_reason),
            "Dash.cs": (
                "",
                "// ReSharper disable once UnusedMember.Local \u2014 called by the game itself.",
                with_reason,
            ),
            "LinesAbove.cs": (
                "",
                f"// The caller has already checked that the name is\n// not null.\n{pragma}",
                with_reason,
            ),
            "OldComment.cs": (
                f"int a;\n{reason}\n//\n// Always.\nint b;",
                f"int a;\n{reason}\n//\n// Always.\n{pragma}\nint b;",
                with_reason,
            ),
            "Justified.cs": ("", attribute % described, with_reason),
            "WrappedReason.cs": ("", wrapped % described, with_reason),
            "Explained.csproj": ("", "<NoWarn>CS1591</NoWarn> <!-- Nothing outside reads the docs. -->", with_reason),
            "List.props": (
                "",
                "<!--\n  Nothing outside reads the docs.\n-->\n<NoWarn>\n  CS1591\n</NoWarn>",
                with_reason,
            ),
            "Cleaned.cs": (attribute % "", wrapped % "", None),
            "Moved.cs": (f"{pragma}\nint a;\n", f"int b;\nint a;\n\t{pragma}\n", None),
            "Update.csproj": (package % "1.0.0", package % "1.0.1", None),
            "Enabled.props": ("", "<Nullable>enable</Nullable>", None),
            "Stricter.props": ("", "<AnalysisLevel>latest-all</AnalysisLevel>", None),
            "Notes.md": ("", pragma, None),
            # The check reads this file too. Each Python mark comes from outside the text, to hide it.
            "line.py": ("", f"import os  {mark} noqa: PLR0913, PLW0603, SIM102", without_reason),
            "file.py": ("", f"{mark} ruff: noqa", without_reason),
            "ignore.pyi": ("", f"{mark} ruff: ignore[unused-import, unused-variable, other-rule]", without_reason),
            "layout.py": ("", f"{mark} fmt: off", without_reason),
            "comment.py": ("", f"import os  {mark} noqa: F401  # The game imports this name.", with_reason),
            "dash.py": ("", f"import os  {mark} noqa: F401 - the game imports this name.", with_reason),
            "above.py": ("", f"{mark} The game imports this name.\nimport os  {mark} noqa: F401", with_reason),
            "todo.js": ("", "// biome-ignore lint/a11y/noAutofocus: <explanation>", without_reason),
            "file.tsx": ("", "/* biome-ignore-all lint: The game writes this file. */", with_reason),
            "end.js": ("", "// biome-ignore-end lint/a11y/noAutofocus", None),
            "empty.ps1": (
                "",
                "[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidLongLines', '')]",
                without_reason,
            ),
            "single.ps1": (
                "",
                "[SuppressMessage('PSAvoidLongLines', '', Justification = 'It''s the game (by name).')]",
                with_reason,
            ),
        }
        projects = {"A.sln": "".join(f"{path}\n" for path in cases if path.endswith(".csproj"))}
        code, log, comment = self.check(
            {**projects, **{path: base for path, (base, _, _) in cases.items()}, "Old.cs": f"{self.TIDY}{pragma}\n"},
            {**projects, **{path: head for path, (_, head, _) in cases.items()}, "New.cs": f"{self.TIDY}{pragma}\n"},
        )
        self.assertEqual(code, TO_FIX)
        found = {
            path: state
            for state, path in re.findall(r"^new suppression (with(?:out)? a reason): (.+?):\d", log, re.MULTILINE)
        }
        self.assertEqual(found, {path: state for path, (_, _, state) in cases.items() if state})
        self.assertIn("**28 new suppressions without a reason**", comment)

        code, _, comment = self.check({"A.cs": ""}, {"A.cs": f"{pragma} {reason}\n"})
        self.assertEqual(code, 0)
        self.assertIn("**1 new suppression with a reason**\n  - [<code>A.cs:1</code>]", comment)
        self.assertIn("The caller checks the name.", comment)


class RulesTests(unittest.TestCase):
    def test_no_compiler_rule_is_an_error(self):
        """A rule at `error` stops the build. An update that raised one would block every repository that breaks it."""
        rules = (ROOT / "actions" / "code-quality" / "rules" / ".editorconfig").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^[^#\n]*[=:]\s*error\b.*", rules, re.MULTILINE | re.IGNORECASE), [])


if __name__ == "__main__":
    unittest.main()
