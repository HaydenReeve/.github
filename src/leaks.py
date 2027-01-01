"""Reads the leak guard's logs, applies the gate, and writes the comment. The logs are in `leak-guard/` in the runner's
temporary folder. They name rules and locations, and never the text that a rule matched.
"""

import os
import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path

from checks import GREY, RED, badge, capped, fold, plural, publish, run_page, text

# Each rule's name for one leak, and for several.
RULES = {
    "credential": ("credential", "credentials"),
    "profile-path": ("user profile path", "user profile paths"),
    "drive-path": ("drive path", "drive paths"),
    "email": ("email address", "email addresses"),
}
# Dependabot's commit messages and descriptions quote release notes from other projects.
DEPENDABOT = "dependabot[bot]"
# The author and the committer of a commit that Dependabot wrote. Whoever amends or rebases one becomes its committer.
DEPENDABOT_COMMIT = "49699333+dependabot[bot]@users.noreply.github.com noreply@github.com"
PURGE_DOCS = (
    "https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/"
    "removing-sensitive-data-from-a-repository"
)

# One finding, such as `leakguard: email 1a2b3c4:docs/setup.md:12`, `… 1a2b3c4:message:3`, or `… text:1`. When a file's
# name contains a leak, its number in the commit replaces it: `… 1a2b3c4:file name:2`, or `… 1a2b3c4:file 2:12`.
FINDING = re.compile(
    r"^leakguard: (?P<rule>[\w-]+) (?:(?P<commit>[0-9a-f]{7}):)?(?P<place>.+):(?P<line>\d+)$", re.MULTILINE
)
# The last line of a scan that finished.
FINISHED = re.compile(
    r"^leakguard: (?:clean \(|(?P<findings>\d+) finding\(s\) in )(?P<commits>\d+) commit\(s\)", re.MULTILINE
)


@dataclass(frozen=True)
class Leak:
    rule: str
    # Empty for the pull request's own title and description.
    commit: str
    place: str
    line: int

    def __str__(self) -> str:
        if not self.commit:
            return "The title" if self.line == 1 else f"Line {self.line - 1} of the description"
        where = {"message": f"line {self.line} of its message", "file name": f"the name of file {self.line}"}.get(
            self.place, f"<code>{text(self.place)}:{self.line}</code>"
        )
        return f"Commit <code>{self.commit}</code>, {where}"


@dataclass(frozen=True)
class Scan:
    leaks: list[Leak]
    commits: int


def read_scan(log: str) -> Scan | None:
    """Reads one scan. It gives nothing when the guard's last line is missing, or counts more findings than the log
    shows, because the scan then did not finish.
    """
    finished = FINISHED.search(log)
    leaks = [
        Leak(match["rule"], match["commit"] or "", match["place"], int(match["line"]))
        for match in FINDING.finditer(log)
    ]
    if not finished or int(finished["findings"] or 0) != len(leaks):
        return None
    # A Windows profile path is also a drive path.
    repeats = {replace(leak, rule="drive-path") for leak in leaks if leak.rule == "profile-path"}
    return Scan([leak for leak in leaks if leak not in repeats], int(finished["commits"]))


def leak_lines(leaks: list[Leak], mark: str = "") -> list[str]:
    """Lists the leaks under a heading for each rule."""
    lines = []
    for rule, names in RULES.items():
        found = [f"  - {leak}" for leak in leaks if leak.rule == rule]
        if found:
            lines += [f"- {mark}**{len(found):,} {names[len(found) > 1]}**", *capped(found)]
    return lines


def purge_steps(leaks: list[Leak], base: str) -> list[str]:
    steps, commits = [], any(leak.commit for leak in leaks)
    title = any(not leak.commit and leak.line == 1 for leak in leaks)
    if any(leak.rule == "credential" for leak in leaks):
        steps += ["Revoke each credential first. Anyone may already have a copy, and a purge doesn't undo that."]
    if any(leak.place.startswith("file ") for leak in leaks):
        steps += [
            (
                "Find each numbered file. Its name holds a leak, so this comment can't show it. Count down the list "
                "that `git show --remerge-diff --format= --name-only <commit>` prints. For a merge of three or more "
                "branches, use `--first-parent` in place of `--remerge-diff`."
            )
        ]
    if commits:
        steps += [
            (
                "Rewrite the branch so that none of its commits contains the leak. A new commit that deletes the "
                "text leaves it in the older one. These commands turn the branch into one new commit:\n\n"
                "   ```sh\n"
                "   git fetch origin\n"
                f'   git reset --soft "$(git merge-base origin/{base} HEAD)"\n'
                "   # Remove each leak from the files and stage them, then write a clean message.\n"
                "   git commit\n"
                "   git push --force-with-lease --force-if-includes\n"
                "   ```\n"
            )
        ]
    if title:
        steps += ["Edit the title."]
    if any(not leak.commit and leak.line > 1 for leak in leaks):
        steps += ["Edit the description. Then open its edit history and delete the old revision."]
    if (commits or title) and any(leak.rule != "credential" for leak in leaks):
        kept = " and ".join(["the old commits"] * commits + ["the old title"] * title)
        steps += [
            (
                f"GitHub keeps showing {kept}, even after this check passes. Its support team can "
                f"[remove personal data]({PURGE_DOCS}), and it can decline."
            )
        ]
    return [f"{number}. {step}" for number, step in enumerate(steps, 1)]


def markdown(new: Scan | None, old: Scan | None, exempt: set[str], base: str, run: str) -> tuple[bool, str]:
    """Gives the verdict and the comment. A leak in an exempt commit doesn't block, and an empty commit in `exempt`
    stands for the title and the description.
    """
    finished = new is not None and old is not None
    found, earlier = new.leaks if new else [], old.leaks if old else []
    leaks = [leak for leak in found if leak.commit not in exempt]
    updates = [leak for leak in found if leak.commit in exempt]
    if not finished:
        title = "❌ Leak guard fails: the scan did not finish"
        summary = [
            "### Results",
            "",
            "> [!CAUTION]",
            (
                f"> **Blocks merging.** Open the [workflow run]({run}) and read "
                "the output of the Check step from the top. The first error there says why."
            ),
            "",
            *leak_lines(leaks, "❌ "),
            "",
        ]
    elif leaks:
        title = f"❌ Leak guard fails: {len(leaks):,} to purge"
        summary = [
            "### Results",
            "",
            "> [!CAUTION]",
            "> **Blocks merging.** Everything on this list is already on GitHub. Purge every item marked ❌ to merge.",
            "",
            *leak_lines(leaks, "❌ "),
            "",
            "### How to purge a leak",
            "",
            *purge_steps(leaks, base),
            "",
            (
                "If a match isn't a leak, "
                "reword it. For a credential that gitleaks matched, you can instead add an entry to the [shared gitleaks file]"
                "(https://github.com/HaydenReeve/.github/blob/main/.githooks/gitleaks.toml), then update this "
                "repository to the version that has it."
            ),
            "",
        ]
    elif updates:
        title = f"✅ Leak guard passes: {plural(len(updates), 'finding')} in a Dependabot update"
        summary = [
            "### Results",
            "",
            "> [!NOTE]",
            "> Dependabot wrote this text, so these findings don't block merging.",
            "",
            *leak_lines(updates),
            "",
        ]
    else:
        title = "✅ Leak guard passes: nothing to purge"
        summary = ["The commits, the title, and the description of this pull request don't contain a leak.", ""]
    strip = [badge("leaks", f"{len(leaks):,}", RED if leaks else GREY, run)] if new else []
    strip += [badge("older leaks", f"{len(earlier):,}", GREY, run)] if earlier else []
    lines = [
        f"## {title}",
        "",
        " ".join(strip or [badge("scan", "did not finish", RED, run)]),
        "",
        *summary,
        "### Details",
        "",
    ]
    if leaks and updates:
        lines += fold(
            f"{plural(len(updates), 'finding')} that Dependabot wrote",
            ["These don't block merging.", "", *leak_lines(updates)],
        )
    if earlier:
        lines += fold(
            f"{plural(len(earlier), 'leak')} from before this pull request",
            [
                f"These are in the history of `{base}`, so this pull request can't remove them. They don't block merging.",
                "",
                *leak_lines(earlier),
            ],
        )
    lines += fold(
        "What this check enforces",
        [
            (
                "- A user profile path, a drive path, an email address, or a credential fails the check. An address that "
                "contains `noreply` passes, and so does the GitHub support address that Dependabot signs with."
            ),
            (
                "- The check reads every commit of the pull request with its message and the names of its new files. It also "
                "reads the pull request's title and description. A leak that a later commit deletes still fails."
            ),
            "- Text that Dependabot wrote passes. A commit that anyone else adds to its branch must be clean.",
            (
                "- It can't find a private name, because a public check can't hold the list of them. The [local "
                "hooks](https://github.com/HaydenReeve/.github/tree/main/.githooks) check those before each commit and push."
            ),
            "- It names the rule and the place of each leak, and never the text that matched.",
            "- Its script and rules are in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github).",
        ],
    )
    lines += [f"<sub>Checked {plural(new.commits if new else 0, 'commit')} · [Workflow run]({run})</sub>", ""]
    return finished and not leaks, "\n".join(lines)


def exempt_commits(out: Path) -> set[str]:
    """Gives what Dependabot wrote in its own pull request: the title and the description, and its commits."""
    log = out / "commits"
    if os.environ.get("AUTHOR") != DEPENDABOT or not log.exists():
        return set()
    commits = (line.split(" ", 1) for line in log.read_text(encoding="utf-8").splitlines())
    return {"", *(sha[:7] for sha, people in commits if people == DEPENDABOT_COMMIT)}


def report(out: Path) -> int:
    scans = []
    for name in ("new", "old"):
        log = out / f"{name}.log"
        content = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        scans.append(read_scan(content))
        print(f"--- {'The pull request' if name == 'new' else 'The base branch'}\n{content}")
    passes, body = markdown(*scans, exempt_commits(out), os.environ["GITHUB_BASE_REF"], run_page())
    publish(out, body)
    return 0 if passes else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(report(Path(os.environ["RUNNER_TEMP"]) / "leak-guard"))
