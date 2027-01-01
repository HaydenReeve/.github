"""Runs Vale on the base commit and on the pull request, compares the findings, applies the gate, and writes the
comment. For an issue, it reads only the title and the description. It works in `prose-quality/` in the runner's
temporary folder.
"""

import json
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

from checks import (
    RED,
    Change,
    Context,
    Finding,
    Side,
    Verdict,
    badge,
    badges,
    blocking,
    compare,
    details,
    finding_lines,
    fix_request,
    log,
    parse_suppressions,
    passed,
    plural,
    publish,
    read,
    read_moves,
    run_context,
    run_page,
    suppression_lines,
    text,
    to_read,
    with_repeated,
)
from leaks import DEPENDABOT

# A finding in a file of the repository, or in the title or description of a pull request or an issue.
FILES, PULL = "files", "pull"
TITLE, DESCRIPTION = "title.md", "description.md"
TEAM = ("OWNER", "MEMBER", "COLLABORATOR")
AI = re.compile(
    r"claude\.ai/code/session_|chatgpt\.com/codex/(?:cloud/)?tasks|\(aider\) <|"
    r"<(?:[\w+-]{0,40}(?:claude|copilot|cursor|devin|gemini|codex|jules)[\w-]{0,40}\[bot\]@|(?:noreply|claude)@anthropic|"
    r"(?:noreply|codex)@openai|cursoragent@cursor|amp@ampcode|(?:\d{1,12}\+)?[Cc]opilot@|81847\+claude@)|"
    r"(?i:(?<!\bno )(?<!\bnot )(?<!n.t )(?<!\bwithout ))(?<![^\W_])(?:AI[- ](?:coding )?(?:assistance|assisted|helped)\b|"
    r"(?:(?:I|[Ww]e) used|(?i:(?:authored|assisted|created|generated|made|prepared|written)[- ](?:\w{1,20} )?(?:by|using|with)))\b"
    r"\W{1,4}(?:the help of |help from )?(?:an |GitHub )?"
    r"(?:(?:AI|[Aa]ider|ChatGPT|Codex|[Cc]opilot|Cursor|Gemini|[Oo]pen[Cc]ode)\b(?!\.\w)|"
    r"(?:Amp|[Cc]laude|Devin|Jules)\b(?![^<\n]{0,99}<[^\s<>@]{1,99}@)))"
)
# These files decide what the check reads, and which rules it applies.
OWN_FILES = (
    ".vale.ini",
    ".github/workflows/prose_quality.yml",
    ".github/actions/prose-quality/",
    # The shared check runs its own copy of these on a pull request to its own repository.
    "actions/prose-quality/",
    "src/prose.py",
    "src/checks.py",
    "src/leaks.py",
    "vale/House/",
)
# Vale's output for clean text is the same as its output without any rules. So each run also lints these faults, which
# rules from House, from a public package, and in Markdown from Plainsong must find.
CANARIES = {
    "canary.md": "# A canary\n\nThis color is simply wrong. You can leverage it.\n",
    "canary.py": "# This color is simply wrong.\n",
}

SESSION = re.compile(r"(?:https?://)?claude\.ai/code/session\\?_\w+", re.IGNORECASE)
# A comment that silences a rule. The comment can cover more than one line.
MARKER = re.compile(r"(?:<!--\s*|^)vale\s+(?:off|styles?\s+=.*?|[^=<>]+=\s+(?:NO|off))\s*(?=-->|$)")
# A comment that ends one of those. It isn't a reason for the next one.
END = re.compile(r"<!--\s*vale\s+(?:on|[^=<>]+=\s+(?:YES|on))\s*-->")
# The start of a commit message's trailer, which House lets link to its session when one space follows the colon. That
# exception doesn't cover a title or a description, because attribution belongs in commit messages.
TRAILER = re.compile(r"^(Claude-Session:) ", re.IGNORECASE | re.MULTILINE)
# Text in backticks. Vale obeys no marker there, so it's an example.
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")
FRONT_MATTER = re.compile(rb"\A\s*(---|\+\+\+)[ \t\r]*\n.*?^\1[ \t\r]*$", re.DOTALL | re.MULTILINE)
# A first line that Vale reads as the start of front matter.
OPENING = re.compile(r"\A(\s*)(?:---|\+\+\+|\{)[ \t\r]*$", re.MULTILINE)


def without_markers(value: str) -> str:
    """Stops every marker from working, and moves no line."""
    return re.sub(r"(<!--[\s#/*]*)vale\b", r"\1-vale", value)


def lint_text(out: Path) -> None:
    """Runs Vale on the text from outside the repository. A marker in the title or the description would silence a rule
    with no diff to show it, so none works there.
    """
    pull = json.loads(read(out / "api.json"))
    # GitHub shows an opening `---` or `{` in a description as text, and Vale would start front matter there.
    texts = {TITLE: pull["title"], DESCRIPTION: OPENING.sub(r"\1***", pull["body"] or "")}
    (out / "pull").mkdir(exist_ok=True)
    for name, value in (texts | CANARIES).items():
        # A second space ends the exception, and the line still starts as it did.
        value = TRAILER.sub(r"\1  ", without_markers(value).replace("\r", ""))
        (out / "pull" / name).write_text(value + "\n", encoding="utf-8", newline="\n")
    # Plainsong judges the structure of a page, which a short description doesn't have.
    rules = (out / "rules.ini").read_text(encoding="utf-8")
    (out / "pull.ini").write_text(
        f"{rules}[{{title,description}}.md]\nBasedOnStyles = House, A11y\n", encoding="utf-8", newline="\n"
    )
    run_vale(out, "pull", "pull.ini", "pull.json")


def run_vale(out: Path, folder: str, config: str, result: str) -> None:
    """Leaves Vale's findings in `result`, or no file at all when Vale fails.

    Vale fails when the front matter of any file, or any JSON that it reads, isn't valid, even in a file that the pull
    request doesn't touch. That becomes a finding, which the gate pairs like any other, and Vale reads the rest.
    An error in the settings names a file outside the folder, and it stops the check.
    """

    def run() -> tuple[subprocess.CompletedProcess[str], list[dict]]:
        done = subprocess.run(
            ["vale", "--no-global", "--no-exit", "--output=JSON", "--config", str(out / config), "."],
            check=False,
            cwd=out / folder,
            capture_output=True,
            encoding="utf-8",
        )
        errors = re.findall(r"^{$.*?^}$", done.stderr, re.DOTALL | re.MULTILINE) if done.returncode else []
        return done, [json.loads(error) for error in errors]

    unreadable = {}
    done, errors = run()
    # Vale can name one broken file at a time, so this reads again until every broken file is out of the way.
    while True:
        found = {}
        for error in errors:
            if error["Code"] != "E201":
                continue
            # For JSON, Vale gives the config as the path, and starts the text with the file's name.
            name, _, reason = error["Text"].partition(": ")
            if name.endswith(".json"):
                error = {**error, "Path": name, "Text": reason}
            if error["Path"] not in unreadable and (out / folder / error["Path"]).is_relative_to(out / folder):
                found[error["Path"]] = error
        if not found:
            break
        for name, error in found.items():
            path = out / folder / name
            content = path.read_bytes()
            if path.suffix == ".md" and (block := FRONT_MATTER.match(content)):
                error["Match"] = block[0].decode("utf-8", "replace")
                rest = b"\n" * block[0].count(b"\n") + content[block.end() :]
            else:
                # Vale reads nothing in the file, so its whole text is the match.
                error["Match"], rest = content.decode("utf-8", "replace"), b"{}"
            path.write_bytes(rest)
        unreadable |= found
        done, errors = run()
    if done.returncode:
        reason = "; ".join(f"{error['Path']}: {error['Text']}".removeprefix(": ") for error in errors) or done.stderr
        (out / "error").write_text(reason, encoding="utf-8")
        raise SystemExit(f"::error::Vale failed on {folder}. {reason}")
    findings = json.loads(done.stdout)
    for name, error in unreadable.items():
        findings.setdefault(name, []).append(
            {
                "Line": error["Line"],
                "Check": error["Code"],
                "Severity": "error",
                "Match": error["Match"],
                "Message": f"Vale can't read this: {' '.join(error['Text'].split())}. Fix it, or exempt the file in .vale.ini.",
            }
        )
    (out / result).write_text(json.dumps(findings), encoding="utf-8")


def lint(out: Path) -> None:
    lint_text(out)
    for side in ("head", "base"):
        run_vale(out, side, "files.ini", f"{side}.json")
        # A second reading without the markers shows what they hide.
        for path in (out / side).rglob("*"):
            if path.is_file() and not path.is_symlink():
                old = path.read_bytes().decode("utf-8", "surrogateescape")
                if (new := without_markers(old).replace("[sic]", "[-sic]")) != old:
                    path.write_bytes(new.encode("utf-8", "surrogateescape"))
        run_vale(out, side, "files.ini", f"{side}-unmarked.json")


def read_findings(result: Path, tool: str) -> list[Finding]:
    """Takes any session link out of each message, because the check posts it in public, where the link is banned."""
    findings = [
        Finding(
            tool,
            path.replace("\\", "/"),
            alert["Line"],
            alert["Check"],
            SESSION.sub("(session link)", alert["Message"]),
            alert["Severity"],
            " ".join(alert["Match"].split()) or alert["Message"],
        )
        for path, alerts in json.loads(read(result)).items()
        for alert in alerts
    ]
    return sorted(findings, key=lambda finding: (finding.path, finding.line))


def read_text(out: Path) -> list[Finding]:
    """Gives the findings in the title, then the description. Raises an error when Vale missed a fault in a canary."""
    pull = read_findings(out / "pull.json", PULL)
    for name in CANARIES:
        packages = {finding.rule.split(".")[0] for finding in pull if finding.path == name}
        ours = {"House", "Plainsong"} if name.endswith(".md") else {"House"}
        if not (ours <= packages and packages - {"House", "Plainsong"}):
            raise ValueError(f"Vale missed a known fault in {name}, so some of its rules are missing.")
    return sorted(
        (finding for finding in pull if finding.path not in CANARIES), key=lambda finding: finding.path != TITLE
    )


def read_verdict(out: Path) -> Verdict:
    """Raises an error when a result is missing or unreadable."""
    pull = read_text(out)
    # Dependabot's descriptions quote release notes from other projects.
    if json.loads(read(out / "api.json"))["user"]["login"] == DEPENDABOT:
        pull = []
    base, head = (read_findings(out / f"{side}.json", FILES) for side in ("base", "head"))
    base_hidden, head_hidden = (
        list((Counter(read_findings(out / f"{side}-unmarked.json", FILES)) - Counter(seen)).elements())
        for side, seen in (("base", base), ("head", head))
    )
    diff = SESSION.sub("(session link)", read(out / "changes.diff"))
    diff = CODE_SPAN.sub(lambda span: span[0].replace("<!--", ""), END.sub("", diff))
    change = Change(
        read_moves(out),
        parse_suppressions(diff, lambda path: MARKER),
        checks=[path for path in read(out / "changed").split("\0")[:-1] if path.startswith(OWN_FILES)],
    )
    hidden = blocking(compare(Side(base_hidden), Side(head_hidden), change).new)
    return compare(Side(base), Side(head + pull), replace(change, hidden=hidden))


def only_advises(out: Path) -> bool:
    """Tells whether a person outside the team wrote the pull request without an AI. The team, and the apps it installs,
    work without a fork.

    `AI` matches how an AI signs a commit or a description, and how people say that one helped. Amp, Claude, Devin, and
    Jules are people's names too, so in a line with an email address, the address decides. A stranger chooses this text,
    so each part of `AI` that repeats has a limit, and no text can hang the check.
    """
    pull = json.loads(read(out / "api.json"))
    fork = (pull["head"]["repo"] or {}).get("id") != pull["base"]["repo"]["id"]
    if not fork or pull["author_association"] in TEAM or pull["user"]["type"] == "Bot":
        return False
    signed = [pull["body"] or ""]
    for commit in (each["commit"] for page in json.loads(read(out / "commits.json")) for each in page):
        people = (commit["author"], commit["committer"])
        signed += [commit["message"], *(f"Authored by {person['name']} <{person['email']}>" for person in people)]
    if named := AI.search("\n".join(signed)):
        print(f"An AI helped, because the pull request says {named[0]!r}.")
    return not named


def placed(finding: Finding) -> Finding:
    """Names the place of a finding in the title or the description, which has no file to link to."""
    if finding.tool != PULL:
        return finding
    place = "The title" if finding.path == TITLE else f"Line {finding.line} of the description"
    return replace(finding, path="", message=f"{place}: {finding.message}")


def results(verdict: Verdict, context: Context, mark: str = "❌ ") -> list[str]:
    """Lists what blocks, or what would block the team."""
    lines, new = [], blocking(verdict.new)
    files, pull = ([finding for finding in new if finding.tool == tool] for tool in (FILES, PULL))
    if files:
        lines += [f"- {mark}**{plural(len(files), 'new finding')}**", *finding_lines(files, context)]
    if pull:
        lines += [
            f"- {mark}**{plural(len(pull), 'finding')} in the title and the description**",
            *finding_lines(pull, context),
        ]
    if verdict.change.unexplained:
        lines += [
            f"- {mark}**{plural(len(verdict.change.unexplained), 'new suppression')} without a reason**",
            *suppression_lines(verdict.change.unexplained, context),
            "",
            "  Write the reason in three words or more, in a second comment on the same line or directly above.",
            "",
        ]
    return lines


def markdown(verdict: Verdict | None, context: Context, error: str = "", advises: bool = False) -> str:
    enforces = [
        (
            "- A new error or warning in a Markdown file, an `eng.json` file, a code comment, the title, or the "
            "description fails the check. "
            "So does a new suppression without a reason. Suggestions never block."
        ),
        (
            "- The check runs the same rules on the base branch and on the pull request. A finding that is on both never "
            "blocks, even when its line moves. If you edit the text that a rule flags, the finding counts as new."
        ),
        (
            "- To silence a wrong finding, put `<!-- vale Style.Rule = NO -->` above the text and "
            "`<!-- vale Style.Rule = YES -->` below it. Give the reason in three words or more, in a comment beside the "
            "first one. This doesn't work in the title or the description."
        ),
        (
            "- After you edit the title or the description, the check runs again. It doesn't read either one in a pull "
            "request from Dependabot."
        ),
        (
            "- In a pull request from a fork, findings don't block a person outside the team. They do when a commit or "
            "the description names an AI that helped, such as in a `Co-Authored-By` line, or when a bot opened it."
        ),
        (
            "- Each badge shows the total for the repository, the title, and the description, then any change from the base "
            "branch."
        ),
        (
            "- The rules are in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github#prose-rules). The "
            "repository's own `.vale.ini` can change them, or exempt files."
        ),
    ]
    if verdict is None:
        return "\n".join(
            [
                "## ❌ Prose quality fails: the check did not finish",
                "",
                badge("Vale", "did not finish", RED, context.run),
                "",
                "### Results",
                "",
                "> [!CAUTION]",
                (
                    "> **Blocks merging.** Run the job again, because a failed download "
                    f"can cause this. If it fails again, open the [workflow run]({context.run}) and read its output from the "
                    "top. The first error there says why."
                ),
                *[f">\n> Vale's error: <code>{text(error)}</code>"] * bool(error),
                "",
                *details(compare(Side([]), Side([]), Change()), context, enforces),
            ]
        )
    verdict = replace(verdict, new=[placed(finding) for finding in verdict.new])
    context = with_repeated(context, verdict)
    new, old, fixed = (blocking(findings) for findings in (verdict.new, verdict.old, verdict.fixed))
    if verdict.passes:
        title, summary = passed("Prose quality", old, fixed, verdict.change)
    elif advises:
        title = f"✅ Prose quality passes: {verdict.to_fix:,} to consider"
        summary = [
            "### Results",
            "",
            "> [!NOTE]",
            "> None of this blocks merging. Fix what you agree with, and leave the rest to the maintainer.",
            "",
            *results(verdict, context, ""),
            "",
        ]
    else:
        title = f"❌ Prose quality fails: {verdict.to_fix:,} to fix"
        summary = [
            "### Results",
            "",
            "> [!CAUTION]",
            f"> **Blocks merging.** {' '.join(fix_request(new, fixed))}",
            "",
            *results(verdict, context),
            "",
        ]
    return "\n".join(
        [
            f"## {title}",
            "",
            badges(verdict, context),
            "",
            *summary,
            *to_read(verdict.change, context),
            *details(verdict, context, enforces),
        ]
    )


def report(out: Path) -> int:
    try:
        verdict, advises = read_verdict(out), only_advises(out)
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as error:
        print(f"::error::The check did not finish: {type(error).__name__}: {error}")
        verdict, advises = None, False
    publish(
        out,
        markdown(
            verdict,
            run_context("the Markdown, `eng.json` files, code comments, title, and description"),
            read(out / "error"),
            advises,
        ),
    )
    if verdict:
        log(verdict)
    # A pull request that changes only code gets a comment only when there is something to fix or to read.
    says = (
        not verdict
        or not verdict.passes
        or verdict.change.checks
        or verdict.change.suppressions
        or verdict.change.hidden
        or any(path.lower().endswith(".md") for path in read(out / "changed").split("\0"))
    )
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"comment={'true' if says else 'false'}\n")
    return 0 if verdict and (verdict.passes or advises) else 1


def issue(out: Path) -> int:
    """Checks an issue, which has no gate. Leaves a comment only when there is an error or a warning to fix."""
    # GitHub lets only the author and these people edit an issue, so this covers every editor too.
    if json.loads(read(out / "api.json"))["author_association"] not in TEAM:
        print("The check reads only an issue from the owner, a member, or a collaborator.")
        return 0
    lint_text(out)
    findings = read_text(out)
    log(compare(Side([]), Side(findings), Change()))
    if found := blocking(findings):
        # The first line marks the comment, so a later run can find it.
        (out / "comment.md").write_text(
            "\n".join(
                [
                    "<!-- prose-quality -->",
                    f"### Prose quality: {len(found):,} to fix",
                    "",
                    *finding_lines([placed(finding) for finding in found], run_context("")),
                    "",
                    (
                        "<sub>Edit the issue to run the check again. The check removes this comment when nothing is left to fix, "
                        "and also when a run fails. · [The rules](https://github.com/HaydenReeve/.github#prose-rules) · "
                        f"[Workflow run]({run_page()})</sub>"
                    ),
                    "",
                ]
            ),
            encoding="utf-8",
            newline="\n",
        )
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    folder = Path(os.environ["RUNNER_TEMP"]) / "prose-quality"
    sys.exit({"lint": lint, "issue": issue}.get("".join(sys.argv[1:]), report)(folder))
