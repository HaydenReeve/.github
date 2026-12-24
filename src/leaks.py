"""Reads the leak guard's logs, applies the gate, and writes the comment. The logs are in `leak-guard/` in the runner's
temporary folder. They name rules and locations, and never the text that a rule matched.
"""

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from checks import GREY, LIST_LIMIT, RED, badge, fold, plural, publish, run_page, text

# Each rule's name for one leak, and for several.
RULES = {"credential": ("credential", "credentials"), "profile-path": ("user profile path", "user profile paths"),
         "drive-path": ("drive path", "drive paths"), "email": ("email address", "email addresses")}
# Its commits end with a GitHub support address, and its description quotes release notes from other projects.
DEPENDABOT = "dependabot[bot]"
PURGE_DOCS = ("https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/"
              "removing-sensitive-data-from-a-repository")

# One finding, such as `leakguard: email 1a2b3c4:docs/setup.md:12`, `… 1a2b3c4:message:3`, or `… text:1`.
FINDING = re.compile(r"^leakguard: (?P<rule>[\w-]+) (?:(?P<commit>[0-9a-f]{7}):)?(?P<place>.+):(?P<line>\d+)$")
# The last line of a scan that finished.
FINISHED = re.compile(r"^leakguard: (?:clean \(|\d+ finding\(s\) in )(?P<commits>\d+) commit\(s\)")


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
        where = f"line {self.line} of its message" if self.place == "message" else (
            f"<code>{text(self.place)}:{self.line}</code>")
        return f"Commit <code>{self.commit}</code>, {where}"


@dataclass(frozen=True)
class Scan:
    leaks: list[Leak]
    commits: int


def read_scan(log: str) -> Scan | None:
    """Reads one scan. A log without the guard's last line means that the scan did not finish."""
    lines = log.splitlines()
    finished = next(filter(None, map(FINISHED.match, reversed(lines))), None)
    if not finished:
        return None
    leaks = [Leak(match["rule"], match["commit"] or "", match["place"], int(match["line"]))
             for match in map(FINDING.match, lines) if match]
    # A Windows profile path is also a drive path.
    profiles = {(leak.commit, leak.place, leak.line) for leak in leaks if leak.rule == "profile-path"}
    return Scan([leak for leak in leaks if leak.rule != "drive-path" or
                 (leak.commit, leak.place, leak.line) not in profiles], int(finished["commits"]))


def leak_lines(leaks: list[Leak], mark: str = "") -> list[str]:
    """Lists the leaks under a heading for each rule."""
    lines = []
    for rule, names in RULES.items():
        found = [leak for leak in leaks if leak.rule == rule]
        if found:
            rest = len(found) - LIST_LIMIT
            lines += [f"- {mark}**{len(found):,} {names[len(found) > 1]}**",
                      *(f"  - {leak}" for leak in found[:LIST_LIMIT])]
            lines += [f"  - {rest:,} more in the job log"] if rest > 0 else []
    return lines


def purge_steps(leaks: list[Leak], base: str) -> list[str]:
    steps, commits = [], any(leak.commit for leak in leaks)
    title = any(not leak.commit and leak.line == 1 for leak in leaks)
    if any(leak.rule == "credential" for leak in leaks):
        steps += ["Revoke each credential first. Anyone may already have a copy, and a purge doesn't undo that."]
    if commits:
        steps += ["Rewrite the branch so that none of its commits contains the leak. A new commit that deletes the "
                  "text leaves it in the older one. These commands turn the branch into one new commit:\n\n"
                  "   ```sh\n"
                  "   git fetch origin\n"
                  f'   git reset --soft "$(git merge-base origin/{base} HEAD)"\n'
                  "   # Remove each leak from the files and stage them, then write a clean message.\n"
                  "   git commit\n"
                  "   git push --force-with-lease\n"
                  "   ```\n"]
    if title:
        steps += ["Edit the title."]
    if any(not leak.commit and leak.line > 1 for leak in leaks):
        steps += ["Edit the description. Then open its edit history and delete the old revision."]
    if commits or title:
        kept = " and ".join(["the old commits"] * commits + ["the old title"] * title)
        steps += [f"Ask GitHub Support to [remove {kept}]({PURGE_DOCS}). GitHub keeps showing {kept} until then, even "
                  "after this check passes."]
    return [f"{number}. {step}" for number, step in enumerate(steps, 1)]


def markdown(new: Scan | None, old: Scan | None, author: str, base: str, run: str) -> tuple[bool, str]:
    """Gives the verdict and the comment."""
    finished = new is not None and old is not None
    leaks, earlier = new.leaks if new else [], old.leaks if old else []
    blocks = bool(leaks) and author != DEPENDABOT
    if not finished:
        title = "❌ Leak guard fails: the scan did not finish"
        summary = ["### Results", "", "> [!CAUTION]", f"> **Blocks merging.** Open the [workflow run]({run}) and read "
                   "the output of the Check step from the top. The first error there says why.", "",
                   *leak_lines(leaks, "❌ "), ""]
    elif blocks:
        title = f"❌ Leak guard fails: {len(leaks):,} to purge"
        summary = ["### Results", "", "> [!CAUTION]", "> **Blocks merging.** Everything on this list is already "
                   "public. Purge every item marked ❌ to merge.", "", *leak_lines(leaks, "❌ "), "",
                   "### How to purge a leak", "", *purge_steps(leaks, base), ""]
    elif leaks:
        title = f"✅ Leak guard passes: {plural(len(leaks), 'finding')} in a Dependabot update"
        summary = ["### Results", "", "> [!NOTE]", "> Dependabot wrote this text from public sources, so these "
                   "findings don't block merging.", "", *leak_lines(leaks), ""]
    else:
        title = "✅ Leak guard passes: nothing to purge"
        summary = ["The commits, the title, and the description of this pull request don't contain a leak.", ""]
    strip = [badge("leaks", f"{len(leaks):,}", RED if blocks else GREY, run)] if new else []
    strip += [badge("older leaks", f"{len(earlier):,}", GREY, run)] if earlier else []
    lines = [f"## {title}", "", " ".join(strip or [badge("scan", "did not finish", RED, run)]), "", *summary,
             "### Details", ""]
    if earlier:
        lines += fold(f"{plural(len(earlier), 'leak')} from before this pull request", [
            f"These are in the history of `{base}`, so this pull request can't remove them. They don't block merging.",
            "", *leak_lines(earlier)])
    lines += fold("What this check enforces", [
        "- A user profile path, a drive path, an email address, or a credential fails the check. An address that "
        "contains `noreply` passes.",
        "- The check reads every commit of the pull request with its message, and the pull request's title and "
        "description. A leak that a later commit deletes still fails.",
        "- It can't find a private name, because a public check can't hold the list of them. The hooks in `.githooks/` "
        "check those before each commit and push.",
        "- It names the rule and the place of each leak, and never the text.",
        "- Its script and rules are in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github)."])
    lines += [f"<sub>Checked {plural(new.commits if new else 0, 'commit')} · [Workflow run]({run})</sub>", ""]
    return finished and not blocks, "\n".join(lines)


def report(out: Path) -> int:
    scans = []
    for name in ("new", "old"):
        log = out / f"{name}.log"
        content = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        scans.append(read_scan(content))
        print(f"--- {'The pull request' if name == 'new' else 'The base branch'}\n{content}")
    passes, body = markdown(*scans, os.environ.get("AUTHOR", ""), os.environ["GITHUB_BASE_REF"], run_page())
    publish(out, body)
    return 0 if passes else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(report(Path(os.environ["RUNNER_TEMP"]) / "leak-guard"))
