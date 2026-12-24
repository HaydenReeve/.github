"""Compares Vale's findings on the base commit with those on the pull request, applies the gate, and writes the comment.
It reads Vale's results from `prose-quality/` in the runner's temporary folder.
"""

import json
import os
import re
import sys
from pathlib import Path

from checks import (
    RED, Change, Context, Finding, Side, Verdict, badge, badges, blocking, capped, compare, details, finding_lines,
    fix_request, log, parse_suppressions, passed, plural, publish, read, read_moves, run_context,
    suppression_lines, text, to_read)
from leaks import DEPENDABOT

# A finding in a file of the repository, or in the pull request's title or description.
FILES, PULL = "files", "pull"
TITLE, DESCRIPTION = "title.md", "description.md"
# These files decide what the check reads, and which rules it applies.
OWN_FILES = (".vale.ini", ".github/workflows/prose_quality.yml", ".github/actions/prose-quality/")
# Vale's output for clean text is the same as its output without any rules. So each run also lints these faults, which
# rules from House, from a public package, and in Markdown from Plainsong must find.
CANARIES = {"canary.md": "# A canary\n\nThis color is simply wrong. You can leverage it.\n",
            "canary.py": "# This color is simply wrong.\n"}

# A comment that silences a rule. The comment can cover more than one line. A backtick or a quote before it makes it an
# example.
MARKER = re.compile(r"""(?:(?<![`"'])<!--\s*|^)vale\s+(?:off|styles?\s+=.*?|[^=<>]+=\s+(?:NO|off))\s*(?=-->|$)""")
# A comment that ends one of those. It isn't a reason for the next one.
END = re.compile(r"<!--\s*vale\s+(?:on|[^=<>]+=\s+(?:YES|on))\s*-->")


def write_text(out: Path) -> None:
    """Writes the text that Vale reads from outside the repository. A marker in the title or the description would
    silence a rule with no diff to show it, so none works there.
    """
    pull = json.loads(read(out / "api.json"))
    texts = {TITLE: pull["title"], DESCRIPTION: pull["body"] or ""}
    texts = {name: re.sub(r"(<!--\s*)vale\b", r"\1-vale", value) for name, value in texts.items()}
    (out / "pull").mkdir(exist_ok=True)
    for name, value in (texts | CANARIES).items():
        (out / "pull" / name).write_text(value.replace("\r", "") + "\n", encoding="utf-8", newline="\n")


def read_findings(result: Path, tool: str) -> list[Finding]:
    findings = [Finding(tool, path.replace("\\", "/"), alert["Line"], alert["Check"], alert["Message"],
                        alert["Severity"], " ".join(alert["Match"].split()) or alert["Message"])
                for path, alerts in json.loads(read(result)).items() for alert in alerts]
    return sorted(findings, key=lambda finding: (finding.path, finding.line))


def read_verdict(out: Path) -> Verdict:
    """Raises an error when a result is missing or unreadable, or when Vale missed a fault in a canary."""
    pull = read_findings(out / "pull.json", PULL)
    for name in CANARIES:
        packages = {finding.rule.split(".")[0] for finding in pull if finding.path == name}
        ours = {"House", "Plainsong"} if name.endswith(".md") else {"House"}
        if not (ours <= packages and packages - {"House", "Plainsong"}):
            raise ValueError(f"Vale missed a known fault in {name}, so some of its rules are missing.")
    # Dependabot's descriptions quote release notes from other projects.
    dependabot = json.loads(read(out / "api.json"))["user"]["login"] == DEPENDABOT
    pull = [finding for finding in pull if finding.path not in CANARIES and not dependabot]
    changed = read(out / "changed").split("\0")[:-1]
    change = Change(read_moves(out), parse_suppressions(END.sub("", read(out / "changes.diff")), lambda path: MARKER),
                    checks=[path for path in changed if path.startswith(OWN_FILES)])
    return compare(Side(read_findings(out / "base.json", FILES)),
                   Side(read_findings(out / "head.json", FILES) + pull), change)


def place(finding: Finding) -> str:
    return "The title" if finding.path == TITLE else f"Line {finding.line} of the description"


def results(verdict: Verdict, context: Context) -> list[str]:
    """Lists what blocks."""
    lines, new = [], blocking(verdict.new)
    files, pull = ([finding for finding in new if finding.tool == tool] for tool in (FILES, PULL))
    if files:
        lines += [f"- ❌ **{plural(len(files), 'new finding')}**", *finding_lines(files, context)]
    if pull:
        lines += [f"- ❌ **{plural(len(pull), 'finding')} in the title and the description**", *capped([
            f"  - {place(finding)}: {text(finding.message)} <code>{text(finding.rule)}</code>"
            for finding in sorted(pull, key=lambda finding: finding.path != TITLE)])]
    if verdict.change.unexplained:
        lines += [f"- ❌ **{plural(len(verdict.change.unexplained), 'new suppression')} without a reason**",
                  *suppression_lines(verdict.change.unexplained, context), "",
                  "  Write the reason in three words or more, in a second comment on the same line or directly above.",
                  ""]
    return lines


def markdown(verdict: Verdict | None, context: Context) -> str:
    enforces = [
        "- A new error or warning in a Markdown file, a code comment, the title, or the description fails the check. "
        "So does a new suppression without a reason. Suggestions never block.",
        "- The check runs the same rules on the base branch and on the pull request. A finding that is on both never "
        "blocks, even when its line moves. If you edit the text that a rule flags, the finding counts as new.",
        "- To silence a wrong finding, put `<!-- vale Style.Rule = NO -->` above the text and "
        "`<!-- vale Style.Rule = YES -->` below it. Give the reason in three words or more, in a comment beside the "
        "first one. This doesn't work in the title or the description.",
        "- After you edit the title or the description, the check runs again. It doesn't read either one in a pull "
        "request from Dependabot.",
        "- Each badge shows the total for the repository, the title, and the description, then any change from the base "
        "branch.",
        "- The rules are in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github#prose-rules). The "
        "repository's own `.vale.ini` can add to them."]
    if verdict is None:
        return "\n".join([
            "## ❌ Prose quality fails: the check did not finish", "", badge("Vale", "did not finish", RED, context.run),
            "", "### Results", "", "> [!CAUTION]", "> **Blocks merging.** Run the job again, because a failed download "
            f"can cause this. If it fails again, open the [workflow run]({context.run}) and read its output from the "
            "top. The first error there says why.", "",
            *details(compare(Side([]), Side([]), Change()), context, enforces)])
    new, old, fixed = (blocking(findings) for findings in (verdict.new, verdict.old, verdict.fixed))
    if verdict.passes:
        title, summary = passed("Prose quality", old, fixed, verdict.change)
    else:
        title = f"❌ Prose quality fails: {verdict.to_fix:,} to fix"
        summary = ["### Results", "", "> [!CAUTION]", f"> **Blocks merging.** {' '.join(fix_request(new, fixed))}", "",
                   *results(verdict, context), ""]
    return "\n".join([f"## {title}", "", badges(verdict, context), "", *summary, *to_read(verdict.change, context),
                      *details(verdict, context, enforces)])


def report(out: Path) -> int:
    try:
        verdict = read_verdict(out)
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as error:
        print(f"::error::The check did not finish: {type(error).__name__}: {error}")
        verdict = None
    publish(out, markdown(verdict, run_context("the Markdown, code comments, title, and description")))
    if verdict:
        log(verdict)
    # A pull request that changes only code gets a comment only when there is something to fix or to read.
    says = (not verdict or not verdict.passes or verdict.change.checks or verdict.change.suppressions
            or any(path.lower().endswith(".md") for path in read(out / "changed").split("\0")))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"comment={'true' if says else 'false'}\n")
    return 0 if verdict and verdict.passes else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    folder = Path(os.environ["RUNNER_TEMP"]) / "prose-quality"
    sys.exit(write_text(folder) if sys.argv[1:] == ["text"] else report(folder))
