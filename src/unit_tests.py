"""Reads what a repository's test command printed, applies the gate, and writes the comment. The output is in
`unit-tests/` in the runner's temporary folder.
"""

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from checks import GREEN, GREY, RED, badge, capped, fold, plural, publish, run_page, text

# The line that names a failing test, in the output of `unittest`, `dotnet test`, `vale test`, Playwright, and a runner
# that prints `FAIL <name>`. Any other runner's failure shows the end of its output without a name. `dotnet test` puts
# the test's duration after the name, such as `[< 1 ms]`.
FAILED = re.compile(
    r"^(?:(?:FAIL|ERROR): (?=\S+ \()|  Failed (?=.* \[.+\]$)|✗ |  \d+\) (?=.* › )|FAIL (?=\S+$))"
    r"(.+?)(?: \[(?:< )?\d+ m?[smh]\b[^\[\]]*\])?$",
    re.MULTILINE,
)
# The number of tests that passed in the same runners' output. The last one prints a line for each test.
PASSED = re.compile(
    r"^Ran (\d+) tests? in |\bPassed: +(\d+)(?:,|$)|(?:^  |\u2014 )(\d+) passed\b|^(pass) \S+$", re.MULTILINE
)
SKIPPED = re.compile(r"[( ]skipped=(\d+)[,)]|\bSkipped: +(\d+)(?:,|$)|^  (\d+) skipped$", re.MULTILINE)
# The line where `unittest` prints a character for each result, with a dot for each test that passed.
PROGRESS = re.compile(r"^([.sxu]+)\n-+\nRan ", re.MULTILINE)
COLOUR = re.compile(r"\x1b\[[\d;?]*[A-Za-z]")

# These keep the comment within GitHub's 65,536-character limit. The job log has the whole output.
TAIL_LINES = 60
TAIL_LENGTH = 20_000


@dataclass(frozen=True)
class Tests:
    # Whether the command finished without an error, or nothing when it never started.
    succeeded: bool | None
    failed: list[str]
    passed: int
    skipped: int
    tail: str

    @property
    def passes(self) -> bool:
        return self.succeeded is True and self.passed > 0 and not self.failed


def read(outcome: str, output: str) -> Tests:
    lines = COLOUR.sub("", output).splitlines()
    output = "\n".join("".join(char for char in line if char.isprintable() or char == "\t") for line in lines)
    output = output.strip("\n")
    passed = sum(1 if "pass" in match.groups() else int(match[match.lastindex]) for match in PASSED.finditer(output))
    skips = list(SKIPPED.finditer(output))
    # `unittest` counts a skipped test in its total. It counts a skipped subtest, or a class that skips itself during
    # its setup, only as a skip. The total can then be too low, and the dots give the number. A test that prints can
    # break up the dots or add its own, so a line with more characters than results doesn't count.
    skipped = sum(int(match[1]) for match in skips if match[1])
    dots = "".join(PROGRESS.findall(output))
    passed = max(passed - skipped, dots.count(".") if len(dots) <= passed + skipped else 0)
    # Playwright draws a line after each name, and `unittest` gives a test's own name before its full one.
    failed = list(
        dict.fromkeys(re.sub(r"^(\S+) \((\S+\.\1)\)", r"\2", name).rstrip(" ─") for name in FAILED.findall(output))
    )
    return Tests(
        {"success": True, "failure": False}.get(outcome),
        failed,
        passed,
        sum(int(match[match.lastindex]) for match in skips),
        "\n".join(output.splitlines()[-TAIL_LINES:])[-TAIL_LENGTH:],
    )


def fenced(content: str, language: str = "text") -> list[str]:
    """Shows text as it is. No run of backticks inside it is long enough to end the block."""
    fence = "`" * max([3, *(len(run) + 1 for run in re.findall("`+", content))])
    return [f"{fence}{language}", content, fence]


def markdown(tests: Tests, command: str, sha: str, run: str) -> str:
    output = fenced(tests.tail or "The command printed nothing.")
    rerun = ["Run the tests on your own machine with this command:", "", *fenced(command.strip(), "sh"), ""]
    badges, details = [badge("tests", "did not pass", RED, run)], []
    if tests.passes:
        title = f"✅ Unit tests pass: {plural(tests.passed, 'test')}"
        badges = [badge("passed", f"{tests.passed:,}", GREEN, run)]
        badges += [badge("skipped", f"{tests.skipped:,}", GREY, run)] if tests.skipped else []
        results = ["Every test that ran passed.", ""]
    elif tests.succeeded is None:
        title = "❌ Unit tests fail: the tests did not start"
        results = [
            "### Results",
            "",
            "> [!CAUTION]",
            (
                "> **Tests that don't run block merging.** An earlier step of "
                f"the job failed. Open the [workflow run]({run}) and read the first error there."
            ),
            "",
        ]
    elif tests.failed:
        title = f"❌ Unit tests fail: {len(tests.failed):,} to fix"
        badges = [badge("failed", f"{len(tests.failed):,}", RED, run)]
        results = [
            "### Results",
            "",
            "> [!CAUTION]",
            "> **A failing test blocks merging.** Fix every test marked ❌.",
            "",
            *capped([f"- ❌ <code>{text(name)}</code>" for name in tests.failed]),
            "",
            *rerun,
        ]
        details = fold("The end of the output", output)
    elif tests.succeeded:
        title = "❌ Unit tests fail: no test passed"
        results = [
            "### Results",
            "",
            "> [!CAUTION]",
            (
                "> **A run without a passing test blocks merging.** The command "
                "finished without an error, but its output doesn't report a test that passed."
            ),
            "",
            *output,
            "",
            *rerun,
        ]
    else:
        title = "❌ Unit tests fail: the command stopped with an error"
        results = [
            "### Results",
            "",
            "> [!CAUTION]",
            "> **A command that fails blocks merging.** Its output doesn't name a failing test. This is how it ends:",
            "",
            *output,
            "",
            *rerun,
        ]
    details += fold(
        "What this check enforces",
        [
            "- A failing test blocks merging, even when the same test fails on the base branch.",
            (
                "- The check also fails when an earlier step of the job fails, when the command stops with an error, or when "
                "no test passes."
            ),
            "- A pull request that changes only Markdown outside a `tests` folder passes without a run.",
            (
                "- The check is in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github). This repository's workflow "
                "sets up the tools."
            ),
        ],
    )
    return "\n".join(
        [
            f"## {title}",
            "",
            " ".join(badges),
            "",
            *results,
            "### Details",
            "",
            *details,
            f"<sub>Tested {sha[:9]} · [Workflow run]({run})</sub>",
            "",
        ]
    )


def report(out: Path) -> int:
    log = out / "output.log"
    tests = read(os.environ["OUTCOME"], log.read_text(encoding="utf-8", errors="replace") if log.exists() else "")
    body = markdown(tests, os.environ["COMMAND"], os.environ["SHA"], run_page())
    publish(out, body)
    print(body.splitlines()[0].removeprefix("## "))
    return 0 if tests.passes else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(report(Path(os.environ["RUNNER_TEMP"]) / "unit-tests"))
