"""Runs the unit test action's steps on made-up pull requests, and reads the exit code and the comment."""

import re
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from pull_request import PullRequest

PYTHON = Path(sys.executable).as_posix()
UNITTEST = f'"{PYTHON}" -m unittest discover -s tests'
SUITE = """import unittest


class Till(unittest.TestCase):
    def test_a_discount_never_goes_below_zero(self):
        self.assertEqual({total}, 0)

    def test_an_empty_basket_is_free(self):
        self.assertEqual(0, 0)
"""
PASSING, FAILING = ({"tests/test_till.py": SUITE.format(total=total)} for total in (0, -5))
# A test that passes, a test that skips each of its subtests, and a class that skips itself.
SKIPPING = """import unittest


class Till(unittest.TestCase):
    def test_an_empty_basket_is_free(self):
        self.assertEqual(0, 0)

    def test_each_currency_rounds(self):
        for currency in ("AUD", "JPY", "KWD"):
            with self.subTest(currency):
                self.skipTest("No rates")


class Printer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raise unittest.SkipTest("No printer")

    def test_prints_the_total(self):
        self.fail()
"""

# Short samples in the format that each runner prints for a failing suite, then the names that the comment shows.
RUNNERS = {
    "dotnet test": (
        """
        [xUnit.net 00:00:00.17]     Core.Tests.PolicyTests.IsBusy(phase: NotPlayPhase, expected: True) [FAIL]
          Failed Core.Tests.PolicyTests.IsBusy(phase: NotPlayPhase, expected: True) [< 1 ms]
          Error Message:
           Assert.Equal() Failure: Values differ

        Failed!  - Failed:     1, Passed:    99, Skipped:     0, Total:   100, Duration: 33 ms - Core.Tests.dll (net9.0)
        """,
        ["Core.Tests.PolicyTests.IsBusy(phase: NotPlayPhase, expected: True)"],
    ),
    "vale test": (
        """
        ✗ a section that opens on a list has no lead \u2014 output does not contain "Plainsong.Tacet"

          from  src/Plainsong/Plainsong.test.yml

            (no alerts)

          ERROR   1 file \u2014 79 passed, 1 failed
        """,
        ['a section that opens on a list has no lead \u2014 output does not contain "Plainsong.Tacet"'],
    ),
    "Playwright": (
        """
        Running 7 tests using 1 worker
        F······

          1) tests/extension.test.mjs:12:1 › your pull requests come first ──────────────

            Error: expect(received).toEqual(expected) // deep equality

          1 failed
            tests/extension.test.mjs:12:1 › your pull requests come first ───────────────
          6 passed (34.7s)
        """,
        ["tests/extension.test.mjs:12:1 › your pull requests come first"],
    ),
    "unittest": (
        """
        FAIL: test_rounds (test_till.Till.test_rounds) [AUD]
        FAIL: test_rounds (test_till.Till.test_rounds) [JPY] (total=5)
        ERROR: test_prints (test_till.Till.test_prints)

        Ran 2 tests in 0.001s

        FAILED (failures=2, errors=1)
        """,
        [
            "test_till.Till.test_rounds [AUD]",
            "test_till.Till.test_rounds [JPY] (total=5)",
            "test_till.Till.test_prints",
        ],
    ),
    "tests/run.ps1": (
        """
          FAIL tests/mod_test.cpp:90: !Tapped()
        FAIL PlainTapSummonsAndMasksStart
        pass HeldKeyRepeatsKeepTheTap
        """,
        ["PlainTapSummonsAndMasksStart"],
    ),
}
# How each runner reports a suite that passes, and the number of tests that passed. The skips are made up.
PASSES = {
    "dotnet test": ("Passed!  - Failed:     0, Passed:   100, Skipped:     2, Total:   102, Duration: 9 ms", 100),
    "dotnet test with a detailed log": ("Total tests: 102\n     Passed: 100\n    Skipped: 2\n", 100),
    "vale test": (" SUCCESS  1 file \u2014 80 passed, 0 failed", 80),
    "Playwright": ("Running 7 tests using 1 worker\n·······\n  7 passed (5.9s)", 7),
    "tests/run.ps1": ("pass HeldKeyRepeatsKeepTheTap\npass NewKeyWithWinIsAChord", 2),
    "unittest": ("Ran 4 tests in 0.026s\n\nOK (skipped=1)", 3),
}


class UnitTestsAction(unittest.TestCase):
    def check(self, command, head, base=PASSING, event="pull_request", setup_failed=False, limit="600"):
        """Gives whether the check passes and its comment, or `None` when it didn't run the tests."""
        with tempfile.TemporaryDirectory() as folder:
            pull = PullRequest(
                Path(folder),
                "unit-tests",
                COMMAND=command,
                LIMIT=limit,
                PYTHON=PYTHON,
                SHA="abcdef1234567",
                GITHUB_EVENT_NAME=event,
            )
            pull.merge(base, head)
            if event == "push":
                pull.git("switch", "-q", "--detach", "HEAD^2")
            code, self.log = pull.run("Find the changed files")
            self.assertEqual(code, 0, self.log)
            if "run=false" in pull.output.read_text():
                return True, None
            pull.env["OUTCOME"] = "skipped"
            if not setup_failed:
                code, self.log = pull.run("Test")
                pull.env["OUTCOME"] = "failure" if code else "success"
            code, log = pull.run("Report")
            self.assertEqual((pull.out.parent / "summary.md").read_text(encoding="utf-8"), pull.comment, log)
            return code == 0, pull.comment

    def prints(self, output, then="exit 0"):
        """Runs a command that prints a made-up result."""
        return self.check(f"cat output.txt\n{then}", PASSING | {"output.txt": textwrap.dedent(output)})

    def assert_title(self, title, comment):
        self.assertEqual(comment.splitlines()[0], f"## {title}")

    def test_a_failing_test_blocks_and_the_comment_names_it(self):
        # The test also fails on the base branch, which excuses nothing.
        passes, comment = self.check(UNITTEST, FAILING | {"till.py": ""}, base=FAILING)
        self.assertFalse(passes)
        self.assert_title("❌ Unit tests fail: 1 to fix", comment)
        self.assertIn(
            "\n- ❌ <code>test_till.Till.test_a_discount_never_goes_below_zero</code>\n", comment.replace("\\", "")
        )
        self.assertNotIn("empty", comment)
        self.assertIn("AssertionError: -5 != 0", comment)

    def test_a_passing_suite_passes_with_its_count(self):
        for event in ("pull_request", "push"):
            with self.subTest(event):
                passes, comment = self.check(UNITTEST, PASSING, base={}, event=event)
                self.assertTrue(passes)
                self.assert_title("✅ Unit tests pass: 2 tests", comment)

    def test_names_the_failing_tests_of_every_runner(self):
        for runner, (output, names) in RUNNERS.items():
            with self.subTest(runner):
                passes, comment = self.prints(output, "exit 1")
                self.assertFalse(passes)
                self.assertEqual(
                    [
                        re.sub(r"\\(.)", r"\1", name)
                        for name in re.findall("^- ❌ <code>(.+)</code>$", comment, re.MULTILINE)
                    ],
                    names,
                )

    def test_a_failing_test_blocks_even_when_the_command_succeeds(self):
        passes, comment = self.prints(RUNNERS["dotnet test"][0], "exit 0")
        self.assertFalse(passes)
        self.assert_title("❌ Unit tests fail: 1 to fix", comment)

    def test_counts_the_passing_tests_of_every_runner(self):
        for runner, (output, count) in PASSES.items():
            with self.subTest(runner):
                passes, comment = self.prints(output)
                self.assertTrue(passes)
                self.assert_title(f"✅ Unit tests pass: {count} tests", comment)

    def test_a_skipped_class_or_subtest_does_not_hide_a_passing_test(self):
        passes, comment = self.check(UNITTEST, {"tests/test_till.py": SKIPPING})
        self.assertTrue(passes, comment)
        self.assert_title("✅ Unit tests pass: 1 test", comment)

    def test_a_run_that_finds_no_test_blocks(self):
        for output in (
            "",
            "Ran 0 tests in 0.000s\n\nOK\n",
            "Ran 2 tests in 0.000s\n\nOK (skipped=2)\n",
            f"...s\n{'-' * 70}\nRan 1 test in 0.000s\n\nOK (skipped=1)\n",
            "Skipped! - Failed:     0, Passed:     0, Skipped:     5, Total:     5, Duration: 3 ms\n",
            "No test is available in A.dll.\n",
        ):
            with self.subTest(output):
                passes, comment = self.prints(output)
                self.assertFalse(passes)
                self.assert_title("❌ Unit tests fail: no test passed", comment)

    def test_a_command_that_stops_blocks_and_shows_why(self):
        # A later line of the command doesn't hide the failure of the first.
        passes, comment = self.prints("Till.cs(4,2): error CS1002: ; expected\n", f"false\n{UNITTEST}")
        self.assertFalse(passes)
        self.assert_title("❌ Unit tests fail: the command stopped with an error", comment)
        self.assertIn("error CS1002: ; expected", comment)
        # Nor do the tests that passed before it stopped.
        self.assertFalse(self.prints(PASSES["vale test"][0], "exit 1")[0])

    def test_a_test_that_hangs_blocks_and_the_comment_says_so(self):
        passes, comment = self.check("echo Till opens\nsleep 60", PASSING, base={}, limit="1")
        self.assertFalse(passes)
        self.assert_title("❌ Unit tests fail: the command stopped with an error", comment)
        self.assertIn("Till opens\n\nThe tests did not finish in 1 seconds, so the check stopped them.\n", comment)

    def test_a_failed_setup_blocks(self):
        passes, comment = self.check(UNITTEST, PASSING, base={}, setup_failed=True)
        self.assertFalse(passes)
        self.assert_title("❌ Unit tests fail: the tests did not start", comment)

    def test_a_markdown_change_gets_no_comment(self):
        self.assertEqual(self.check("exit 1", PASSING | {"README.md": "New\n", "docs/USE.MD": "New\n"}), (True, None))

    def test_markdown_that_a_test_can_read_runs_the_tests(self):
        for path in ("tests/expected.md", "vale/tests/expected.md"):
            self.assertFalse(self.check("exit 1", PASSING | {path: "New\n"})[0], path)

    def test_printed_text_stays_text(self):
        """A test can print a mention, the end of a code block, or a command for the runner."""
        passes, comment = self.prints(
            "FAIL: test_@someone (tests.T.test)\n@someone\n````\n@someone\n::error::Fake\n\x1b[31mred\x1b[0m\0",
            "exit 1",
        )
        self.assertFalse(passes)
        marker = re.match("::stop-commands::(.+)\n", self.log)[1]
        self.assertTrue(self.log.endswith(f"\n::{marker}::\n"), self.log)
        # GitHub ends a block at the first line that has at least as many backticks as its opening line.
        block = re.search(r"^(`{3,})text\n(.*?)^\1`*$", comment, re.MULTILINE | re.DOTALL)
        self.assertTrue(block[2].endswith("@someone\n````\n@someone\n::error::Fake\nred\n"), block[2])
        self.assertNotIn("@someone", comment.replace(block[0], ""))

    def test_a_long_output_fits_in_a_comment(self):
        names = "".join(f"FAIL {'x' * 900}{number}\n" for number in range(200))
        comment = self.prints(names, "exit 1")[1]
        self.assertLess(len(comment), 65_536)
        self.assertIn("190 more in the job log", comment)


if __name__ == "__main__":
    unittest.main()
