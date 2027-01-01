"""Compares a check's findings on the base commit with those on the pull request, applies the gate, and writes the
comment. It reads the tools' results from `code-quality/` in the folder that `RUNNER_TEMP` names.
"""

import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import cache, partial
from itertools import product
from pathlib import Path
from urllib.parse import quote, unquote


@dataclass(frozen=True)
class Linter:
    """A tool that lints one language and tidies its files."""

    language: str
    version: str
    suffixes: tuple[str, ...]
    # The command that a person runs to tidy files, and the options in it that the check uses too.
    command: str = ""
    tidy: str = ""
    between: str = " "


HUB = Path(__file__).resolve().parents[1]
PYTHON_TOOLS = dict(re.findall(r'"([\w-]+)==([^"]+)"', (HUB / "pyproject.toml").read_text(encoding="utf-8")))
NODE_TOOLS = json.loads((HUB / "package.json").read_text(encoding="utf-8"))["dependencies"]
# The .NET tools need a build, and the others only read the files.
DOTNET = COMPILER, INSPECTION, CLEANUP = "compiler", "inspection", "cleanup"
RUFF, COMPLEXIPY, BIOME, SCRIPT_ANALYZER = "Ruff", "complexipy", "Biome", "PSScriptAnalyzer"
AST_GREP = "ast-grep"
FORMATTING = "formatting"
LINTERS = {
    RUFF: Linter(
        "Python",
        PYTHON_TOOLS["ruff"],
        (".py", ".pyi"),
        "uvx ruff@{version} {tidy} {files}",
        "format --isolated --line-length=120",
    ),
    # Ruff goes first, because this stops at a file that it can't read, and doesn't name it.
    COMPLEXIPY: Linter("Python", PYTHON_TOOLS["complexipy"], (".py",)),
    BIOME: Linter(
        "JavaScript",
        NODE_TOOLS["@biomejs/biome"],
        (".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".jsx", ".tsx"),
        "npx '@biomejs/biome@{version}' {tidy} {files}",
        "format --write --indent-style=space --line-width=120 --javascript-formatter-quote-style=single",
    ),
    SCRIPT_ANALYZER: Linter(
        "PowerShell",
        "1.25.0",
        (".ps1", ".psm1", ".psd1"),
        "{files} | ForEach-Object {{ Set-Content -LiteralPath $_ "
        "(Invoke-Formatter (Get-Content -LiteralPath $_ -Raw)) -NoNewline }}",
        between=", ",
    ),
    AST_GREP: Linter(
        "comments",
        PYTHON_TOOLS["ast-grep-cli"],
        (".cs", ".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".jsx", ".tsx", ".py", ".lua", ".cpp", ".hpp"),
    ),
}
# A tool that isn't in this list has no result to miss, so the check would pass without it.
TOOLS = (*DOTNET, *LINTERS, FORMATTING)
# An error or a warning that the pull request introduces blocks it. A suggestion never does.
BLOCKING = ("error", "warning")
LEVELS = (*BLOCKING, "suggestion")

RED, GREEN, GREY = "cf222e", "1a7f37", "6e7781"
# This rule points at a part of a function that is in many others, such as an arrow. The whole line tells more of them apart.
SCRIPT_COMPLEXITY = "lint/complexity/noExcessiveCognitiveComplexity"
# This rule points at a function's decorator when it has one. Its message names the function.
PYTHON_COMPLEXITY = "CC001"
# A score changes with each edit, and between two projects that compile the same file.
SCORE = re.compile(r"complexity of '?\d+")
# These keep the comment short and within GitHub's 65,536-character limit. The job log lists every finding.
LIST_LIMIT = 10
MESSAGE_LIMIT = 500
PATH_LIMIT = 200
# An empty comment stops a mention or an issue number, and a span stops maths.
ESCAPES = {char: f"\\{char}" for char in "\\`*_[]~|"} | {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    "@": "@<!-- -->",
    "#": "#<!-- -->",
    "$": "<span>$</span>",
}


@dataclass(frozen=True)
class Finding:
    tool: str
    path: str
    line: int
    rule: str
    message: str
    level: str
    # The source text the tool points at, or the message of a finding that points at none.
    flagged: str
    # What cleanup changes in an untidy file. The job log shows it.
    diff: str = ""


@dataclass(frozen=True)
class Side:
    """The findings on one commit, and the tools that did not finish there."""

    findings: list[Finding]
    unfinished: set[str] = field(default_factory=set)

    @property
    def broken(self) -> bool:
        return bool(build_errors(self.findings))


@dataclass(frozen=True)
class Suppression:
    """A line that the pull request adds to silence a rule."""

    path: str
    line: int
    code: str
    reason: str


@dataclass(frozen=True)
class Change:
    """What the pull request changes that no tool reports."""

    # Each renamed file's new path, by its old one.
    moved: dict[str, str] = field(default_factory=dict)
    suppressions: list[Suppression] = field(default_factory=list)
    # The projects that the solution leaves out, so no tool reads them.
    outside: list[str] = field(default_factory=list)
    # The changed files that decide which checks run, and at which version.
    checks: list[str] = field(default_factory=list)
    # The new findings that a suppression hides.
    hidden: list[Finding] = field(default_factory=list)

    @property
    def unexplained(self) -> list[Suppression]:
        return [suppression for suppression in self.suppressions if not suppression.reason]


@dataclass(frozen=True)
class Verdict:
    new: list[Finding]
    old: list[Finding]
    fixed: list[Finding]
    unfinished: list[str]
    broken: bool
    base_broken: bool
    # The base branch's build gave no result, such as after a failed download.
    base_missing: bool
    change: Change

    @property
    def to_fix(self) -> int:
        """Counts what blocks once every tool finishes."""
        return len(blocking(self.compared)) + len(self.change.outside) + len(self.change.unexplained)

    @property
    def passes(self) -> bool:
        return not (self.broken or self.unfinished or self.to_fix)

    @property
    def known(self) -> list[Finding]:
        """The new findings, except from a tool in `unfinished`. The check can't tell which of its findings are new."""
        return [finding for finding in self.new if finding.tool not in self.unfinished]

    @property
    def compared(self) -> list[Finding]:
        """The findings in `known` that block. A base branch that doesn't build shows no .NET finding to be new."""
        return [finding for finding in self.known if not (self.base_broken and finding.tool in DOTNET)]


@dataclass(frozen=True)
class Context:
    # What the check read, such as the solution file.
    target: str
    # The files at the checked commit, such as `https://github.com/owner/repo/blob/<sha>`.
    blob: str
    # The page of the workflow run.
    run: str
    sha: str
    # The file names that more than one path in the comment ends in.
    repeated: frozenset[str] = frozenset()
    solution: str = ""


# ---- Parsing --------------------------------------------------------------------------------------------------------


# One MSBuild line, such as `/repo/src/A.cs(4,2,4,9): warning CS8602: Text. [/repo/src/A.csproj]`.
DIAGNOSTIC = re.compile(
    r"^\s*(?:(?P<origin>.+?)(?:\((?P<region>\d[\d,-]*)\))?\s*:\s+)?(?:[\w ]+ )?(?P<level>warning|error)"
    r"(?: (?P<rule>[\w.-]+))?\s*: (?P<message>.*?)(?: \[[^\[\]]+\])?$"
)
# The code of an error that a mistake in the repository causes. `setup` marks the errors that `inspect.sh` writes. Any
# other error, such as a failed download, a full disk, or a crash, says nothing about the code.
MISTAKE = re.compile(r"setup$|CS\d|NETSDK|NU1|MSB40|MSB50")
# The codes in those ranges that report a failed write, a crash, a stopped task, or a package source that is down.
INTERRUPTED = frozenset(
    (
        "CS0016",
        "CS0041",
        "CS1569",
        "CS2012",
        "CS7038",
        "CS8013",
        "CS8104",
        "CS8751",
        "NU1301",
        "MSB4014",
        "MSB4015",
        "MSB4016",
        "MSB4017",
        "MSB4018",
        "MSB5002",
        "MSB5003",
        "MSB5018",
        "MSB5021",
    )
)
# A dotted number, such as the package version `13.0.0-beta.2`. It skips one in a name, such as `net8.0` or `A.14.0`.
VERSION = re.compile(r"(?<![\w.])v?\d+(?:\.\d+)+(?:[-+][\w-]+(?:[.+][\w-]+)*)?")
SARIF_LEVELS = {"error": "error", "warning": "warning", "note": "suggestion"}
# In one file's part of a `git diff`: its path, the first line shown, and the unchanged lines above the first change.
# Git adds a tab after a path that contains a space.
FIRST_CHANGE = re.compile(r"^\+\+\+ (?:b/)?(.*?)\t?\n@@ -(\d+).*\n((?: .*\n)*)", re.MULTILINE)


@cache
def source(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8-sig", errors="replace").split("\n") if path.is_file() else []


def flagged_text(path: Path, line: int, column: int, end_line: int, end_column: int) -> str:
    """Reads the first line of the text a tool points at. A long finding then stays old when a later line changes."""
    # The tools count columns in UTF-16 units of two bytes each.
    units = "".join(source(path)[line - 1 : line]).encode("utf-16-le")
    units = units[2 * (column - 1) : 2 * (end_column - 1) if end_line == line else None]
    return " ".join(units.decode("utf-16-le", "replace").split())


def parse_build(log: str, root: Path) -> list[Finding]:
    """Reads the warnings and errors, once each, because a build repeats a warning for each target framework."""
    findings: dict[tuple[str | None, ...], Finding] = {}
    for line in filter(str.strip, log.splitlines()):
        match = DIAGNOSTIC.match(line)
        if match:
            # The folder of the side would otherwise make the same finding differ between the two sides.
            path = (match["origin"] or "").replace("\\", "/").replace(f"{root.as_posix()}/", "")
            message = match["message"].replace(f"{root}{os.sep}", "")
            region = [int(number) for number in re.findall(r"\d+", match["region"] or "0")]
            # A package update changes the version in a message, and the finding stays the same one.
            flagged = flagged_text(root / path, *region) if len(region) == 4 else VERSION.sub("", message)
            # The whole region tells two warnings on one line apart.
            findings[path, match["region"], match["rule"], SCORE.sub("", message)] = Finding(
                COMPILER, path, region[0], match["rule"] or "", message, match["level"], flagged or message
            )
        elif not findings:
            raise ValueError(f"The build log opens with a line that is neither a warning nor an error: {line}")
    # The analysers run side by side. A build writes its findings in another order each time.
    return sorted(findings.values(), key=lambda finding: (finding.path, finding.line, finding.rule))


def parse_inspection(sarif: str, root: Path, tool: str = INSPECTION) -> list[Finding]:
    runs = json.loads(sarif)["runs"]
    if not runs or not all(call["executionSuccessful"] for run in runs for call in run.get("invocations", [])):
        raise ValueError("The inspection report doesn't contain a successful run.")
    findings = []
    for result in (result for run in runs for result in run["results"]):
        # A finding about the whole solution has no place.
        place = (result.get("locations") or [{}])[0].get("physicalLocation", {})
        # A linter gives the whole path, which differs between the two sides.
        path = unquote(place.get("artifactLocation", {}).get("uri", "")).rpartition(f"{root.as_posix()}/")[2]
        region = [place.get("region", {}).get(key, 0) for key in ("startLine", "startColumn", "endLine", "endColumn")]
        message = result["message"]["text"].replace(f"{root.as_posix()}/", "")
        if result["ruleId"] == SCRIPT_COMPLEXITY:
            region[1:] = 1, region[0] + 1, 1
        flagged = flagged_text(root / path, *region) if all(region) else ""
        if result["ruleId"] == PYTHON_COMPLEXITY:
            flagged = SCORE.sub("", message)
        findings.append(
            Finding(tool, path, region[0], result["ruleId"], message, SARIF_LEVELS[result["level"]], flagged or message)
        )
    return sorted(findings, key=lambda finding: (finding.path, finding.line))


def parse_cleanup(diff: str, _root: Path, tool: str = CLEANUP) -> list[Finding]:
    """Gives each file that cleanup changes one finding. With `flagged` empty, an untidy file pairs with itself."""
    parts = re.split(r"^(?=diff --git )", diff, flags=re.MULTILINE)
    return [
        Finding(
            tool,
            change[1],
            int(change[2]) + change[3].count("\n"),
            "",
            "Untidy file. Its formatter changes this line first.",
            "warning",
            "",
            part,
        )
        for part in parts
        if (change := FIRST_CHANGE.search(part))
    ]


def without_repeats(findings: list[Finding]) -> list[Finding]:
    """Drops each inspection finding that repeats a compiler warning, such as `CSharpWarnings::CS1030`."""
    known = {(finding.path, finding.line, finding.rule) for finding in findings if finding.tool == COMPILER}
    return [
        finding
        for finding in findings
        if finding.tool != INSPECTION
        or (finding.path, finding.line, finding.rule.removeprefix("CSharpWarnings::")) not in known
    ]


IGNORED_COMMENT = r"\bast-grep-ignore\b(?:\s*:\s*[\w-]+(?:\s*,\s*[\w-]+)*)?"
# The suppressions that the check looks for, in code and in the files that set up a build.
SUPPRESSIONS = {
    ".cs": re.compile(
        r"#\s*pragma\s+warning\s+disable|#\s*nullable\s+disable|(?://|/\*)\s*ReSharper\s+disable|//\s*@formatter:off|"
        r"<auto-?generated|\b(?:SuppressMessage|GeneratedCode)(?:Attribute)?\s*\(|" + IGNORED_COMMENT,
        re.IGNORECASE,
    ),
    ".csproj": re.compile(
        r"(?<!</)\b(?:\w*NoWarn|\w*WarningsAsMessages|WarnAsMessage|WarningLevel|CodeAnalysisRuleSet|"
        r"NuGetAuditSuppress)\b|\b(?:Nullable|NuGetAudit|RunAnalyzers\w*|EnableNETAnalyzers|EnforceCodeStyleInBuild|"
        r"Analysis(?:Mode|Level)\w*)(?:=|\b[^>]*>)\s*(?:disable|false|annotations|"
        r"(?:[\w.]+-)?(?:none|AllDisabledByDefault))",
        re.IGNORECASE,
    ),
}
SUPPRESSIONS |= dict.fromkeys((".props", ".targets", ".rsp", ".user"), SUPPRESSIONS[".csproj"])
SUPPRESSIONS |= dict.fromkeys(
    LINTERS[RUFF].suffixes,
    re.compile(
        # The names of the rules aren't a reason.
        r"#\s*(?:(?:(?:ruff|flake8)\s*:\s*)?noqa(?:\s*:\s*[A-Z]+\d+(?:[\s,]+[A-Z]+\d+)*)?|"
        r"ruff\s*:\s*(?:file-ignore|ignore|disable)\s*\[[^\]]*\]?|fmt\s*:\s*(?:off|skip)|yapf\s*:\s*disable|"
        r"isort\s*:\s*(?:skip_file|skip|off)|complexipy\s*:\s*ignore)|" + IGNORED_COMMENT,
        re.IGNORECASE,
    ),
)
SUPPRESSIONS |= dict.fromkeys(LINTERS[BIOME].suffixes, re.compile(r"\bbiome-ignore(?!-end)[\w-]*|" + IGNORED_COMMENT))
SUPPRESSIONS |= dict.fromkeys((".lua", ".cpp", ".hpp"), re.compile(IGNORED_COMMENT))
SUPPRESSIONS |= dict.fromkeys(
    LINTERS[SCRIPT_ANALYZER].suffixes, re.compile(r"\bSuppressMessage(?:Attribute)?\s*\(", re.IGNORECASE)
)
# A reason on the suppression's own line, either in a second comment or after a dash or a colon.
REASON = re.compile(r"(?://|<!--|#\s|:\s|\s[-\u2013\u2014]+\s)(.*)")
# The arguments of an attribute. Text in quotes can contain a bracket too, and PowerShell has text in single quotes.
ARGUMENTS = re.compile(r"""(?:"(?:\\.|[^"\\])*"|'[^']*'|\([^()"]*\)|[^"'()])*""")
JUSTIFICATION = re.compile(r"""\bJustification\s*=\s*(?:"((?:\\.|[^"\\])*)"|'((?:''|[^'])*)')""")
# The start of a comment, but not of a documentation comment, which describes the code instead of giving a reason.
COMMENT = re.compile(r"//(?!/)|#\s|--(?!-)")
# How many lines a reason or an attribute can cover.
REACH = 20


def words(*lines: str) -> str:
    """Gives a comment's own words, or nothing when it has fewer than three."""
    value = " ".join(filter(None, (re.sub(r"^[\s/*#<!-]+|[\s/*>-]+$", "", line) for line in lines)))
    return value if len(re.findall(r"[^\W\d_]{2,}", value)) > 2 else ""


def comment_above(lines: list[str], pattern: re.Pattern[str], path: str) -> str:
    """Reads the comment that ends on the last of these lines."""
    # In Markdown, a line that starts with `#` is a heading.
    markdown = path.lower().endswith(".md")
    comment, block = [], False
    for line in reversed(lines):
        block = block or line.endswith(("-->", "*/"))
        if not (block or not markdown and COMMENT.match(line)) or pattern.search(line):
            break
        comment.insert(0, line)
        block = block and not re.search(r"<!--|/\*", line)
    return words(*comment)


def silenced(hunk: str, mark: str, path: str, pattern: re.Pattern[str]) -> list[Suppression]:
    """Finds each suppression in the lines of a hunk that have this mark, `+` or `-`."""
    header, *lines = hunk.split("\n")
    start = int(re.match(r"@@ -\S+ \+(\d+)", header)[1])
    lines = [line for line in lines if line[:1] in (" ", mark)]
    codes = [line[1:].strip() for line in lines]
    found = []
    for index, code in enumerate(codes):
        match = pattern.search(code)
        if not match or lines[index][0] != mark:
            continue
        rest, reason = code[match.end() :], ""
        if match[0].endswith("("):
            # Cleanup gives each argument of a long attribute its own line.
            whole = "\n".join(codes[index : index + REACH])
            end = ARGUMENTS.match(whole, match.end()).end()
            justification = JUSTIFICATION.search(whole, match.end(), end)
            reason = words(justification[1] or justification[2] or "") if justification else ""
            rest = whole[end:].split("\n")[0]
            code = " ".join((whole[:end] + rest).split())
        own = REASON.search(rest)
        reason = reason or own and words(own[1])
        if path.lower().endswith(LINTERS[RUFF].suffixes):
            # The suppression shares its line with code, and Ruff reads a reason without a mark in front of it.
            code, reason = code[match.start() :], reason or words(rest)
        reason = reason or comment_above(codes[max(0, index - REACH) : index], pattern, path)
        found.append(Suppression(path, start + index, code, reason))
    return found


def code_suppression(path: str) -> re.Pattern[str] | None:
    return SUPPRESSIONS.get(Path(path).suffix.lower())


def parse_suppressions(
    diff: str, pattern_for: Callable[[str], re.Pattern[str] | None] = code_suppression
) -> list[Suppression]:
    """Finds each suppression that a `git diff` adds. One that the same file also loses only moved."""

    def key(suppression: Suppression) -> str:
        # A package update changes a version beside a suppression, and cleanup can wrap one.
        return re.sub(r"\s", "", VERSION.sub("", suppression.code))

    new = []
    for part in re.split(r"^(?=diff --git )", diff, flags=re.MULTILINE):
        # Every line of a hunk opens with a mark, so none looks like a header.
        header, *hunks = re.split(r"^(?=@@ )", part, flags=re.MULTILINE)
        name = re.search(r"^\+\+\+ b/(.*?)\t?$", header, re.MULTILINE)
        pattern = name and pattern_for(name[1])
        if not pattern:
            continue
        removed = Counter(key(found) for hunk in hunks for found in silenced(hunk, "-", name[1], pattern))
        for found in (found for hunk in hunks for found in silenced(hunk, "+", name[1], pattern)):
            if removed[key(found)]:
                removed[key(found)] -= 1
            else:
                new.append(found)
    return new


# ---- Pairing and the gate -------------------------------------------------------------------------------------------


def blocking(findings: list[Finding]) -> list[Finding]:
    return [finding for finding in findings if finding.level in BLOCKING]


def outside(path: str) -> bool:
    """Tells whether a path is absolute, and so not in the repository, such as a file in a NuGet package."""
    return path.startswith("/") or ":" in path


@cache
def origins(path: str) -> list[str]:
    """Names the files on the base branch that a file's code came from, by Git's own record of moved lines."""
    command = ["git", "blame", "-w", "-C", "--ignore-revs-file=", "--line-porcelain", "HEAD^1..HEAD", "--", path]
    blame = subprocess.run(command, check=False, capture_output=True).stdout.decode("utf-8", "replace")
    return sorted(set(re.findall(r"^filename (.+)$", blame, re.MULTILINE)))


def compare(base: Side, head: Side, change: Change, origins: Callable[[str], list[str]] = lambda path: []) -> Verdict:
    """Pairs each finding with one on the base that has the same tool, level, file, rule, and flagged text. With
    `origins`, a finding also pairs in a file that some code of its own file came from.
    """

    def key(finding: Finding, path: str) -> tuple[str, ...]:
        # The path of a package contains its version, which an update changes.
        path = VERSION.sub("", path) if outside(path) else path
        return finding.tool, finding.level, path, finding.rule or VERSION.sub("", finding.message), finding.flagged

    unpaired = defaultdict(list)
    for finding in base.findings:
        # A base branch that doesn't build has no .NET finding to pair with.
        if base.broken and finding.tool in DOTNET:
            continue
        unpaired[key(finding, change.moved.get(finding.path, finding.path))].append(finding)

    def places(finding: Finding, follow: bool) -> list[str]:
        # An untidy file has no text to follow.
        sources = origins(finding.path) if follow and finding.flagged else []
        return [finding.path, *(change.moved.get(path, path) for path in sources)]

    def pair(finding: Finding, path: str, exact: bool) -> bool:
        old = unpaired[key(finding, path)]
        match = next((each for each in old if not exact or each.message == finding.message), None)
        if match:
            old.remove(match)
        return bool(match)

    # A finding with the same message pairs first. Otherwise a second version of it could pass as the old one.
    paired = set()
    for follow, exact in product((False, True), (True, False)):
        for index, finding in enumerate(head.findings):
            if index not in paired and any(pair(finding, path, exact) for path in places(finding, follow)):
                paired.add(index)
    old = [finding for index, finding in enumerate(head.findings) if index in paired]
    new = [finding for index, finding in enumerate(head.findings) if index not in paired]
    fixed = [
        finding
        for findings in unpaired.values()
        for finding in findings
        if finding.tool not in head.unfinished and not (head.broken and finding.tool in DOTNET)
    ]
    missing = head.unfinished | base.unfinished
    return Verdict(
        new,
        old,
        fixed,
        [tool for tool in TOOLS if tool in missing],
        head.broken,
        base.broken,
        COMPILER in base.unfinished,
        change,
    )


# ---- The comment ----------------------------------------------------------------------------------------------------


def plural(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


def text(value: str) -> str:
    """Escapes tool text for Markdown, and cuts what is too long once escaped."""
    escaped = ""
    for char in " ".join(value.split()):
        if len(escaped) > MESSAGE_LIMIT:
            return escaped + "…"
        escaped += ESCAPES.get(char, char)
    return escaped


def badge(label: str, message: str, colour: str, link: str) -> str:
    image = f"https://img.shields.io/badge/{quote(label)}-{quote(message)}-{colour}?labelColor=30363d&style=flat"
    return f"[![{label}: {message}]({image})]({link})"


def file_name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def with_repeated(context: Context, verdict: Verdict) -> Context:
    """Finds the file names that need their folder in the comment."""
    change = verdict.change
    listed = [*verdict.new, *blocking(verdict.old), *change.suppressions, *change.hidden]
    counts = Counter(map(file_name, {item.path for item in listed} | set(change.outside)))
    return replace(context, repeated=frozenset(name for name, count in counts.items() if count > 1))


def link(path: str, line: int, context: Context) -> str:
    """Shows a file's name, or its path when another file in the comment has the same name."""
    shown = text(path)
    if file_name(path) not in context.repeated or len(shown) > PATH_LIMIT:
        shown = text(file_name(path))
    name = f"<code>{shown}{f':{line}' if line else ''}</code>"
    if not path or outside(path):
        return name if path else ""
    return f"[{name}]({context.blob}/{quote(path)}{f'#L{line}' if line else ''})"


def badges(verdict: Verdict, context: Context) -> str:
    """Shows each level's total and net change, and each tool that did not finish."""
    unfinished = [badge(tool, "did not finish", RED, context.run) for tool in verdict.unfinished]
    if verdict.broken:
        return " ".join([badge("build", "failed", RED, context.run), *unfinished])
    if verdict.base_missing:
        return badge("base branch", "no result", RED, context.run)
    # A side with a missing result can't give a fair count to compare with.
    comparable = not (verdict.unfinished or verdict.base_broken)
    strip = []
    # The other .NET tools need a build, so the count is too low without a compiler result.
    for level in LEVELS if COMPILER not in verdict.unfinished else ():
        new, old, fixed = (
            sum(finding.level == level for finding in findings)
            for findings in (verdict.new, verdict.old, verdict.fixed)
        )
        net = f" {'+' if new > fixed else '−'}{abs(new - fixed):,}" if comparable and new != fixed else ""
        blocks = any(finding.level == level for finding in blocking(verdict.compared))
        colour = RED if blocks else GREEN if fixed > new else GREY
        strip.append(badge(f"{level}s", f"{new + old:,}{net}", colour, context.run))
    return " ".join(strip + unfinished)


def capped(lines: list[str]) -> list[str]:
    rest = len(lines) - LIST_LIMIT
    return lines[:LIST_LIMIT] + ([f"  - {rest:,} more in the job log"] if rest > 0 else [])


def finding_lines(findings: list[Finding], context: Context) -> list[str]:
    return capped(
        [
            "  - "
            + " ".join(
                filter(
                    None,
                    (
                        link(finding.path, finding.line, context),
                        text(finding.message),
                        f"<code>{text(finding.rule)}</code>" if finding.rule else "",
                    ),
                )
            )
            for finding in findings
        ]
    )


def build_errors(findings: list[Finding]) -> list[Finding]:
    return [finding for finding in findings if finding.tool == COMPILER and finding.level == "error"]


def mistake(error: Finding) -> bool:
    """Tells whether a build error describes the code. With any other error, the base branch has no result."""
    return error.path.lower().endswith(".cs") or bool(MISTAKE.match(error.rule)) and error.rule not in INTERRUPTED


def tidy_commands(findings: list[Finding]) -> list[str]:
    """Gives the command for each language that tidies these files."""
    commands = []
    for linter in LINTERS.values():
        # PowerShell reads a curly quote as a straight one. A doubled quote can't end the text in either shell.
        files = [
            "'" + re.sub("(['\u2018-\u201b])", r"\1\1", finding.path) + "'"
            for finding in findings
            if finding.path.lower().endswith(linter.suffixes)
        ]
        if files and linter.command:
            commands.append(
                linter.command.format(version=linter.version, tidy=linter.tidy, files=linter.between.join(files))
            )
    return commands


def results(verdict: Verdict, new: list[Finding], context: Context) -> list[str]:
    """Lists the errors and warnings, under a heading for each tool."""
    lines = []
    if verdict.broken:
        errors = build_errors(verdict.new)
        lines += [f"- ❌ **{plural(len(errors), 'build error')}**", *finding_lines(errors, context)]
        new = [finding for finding in new if finding.tool not in DOTNET]
    for tool in TOOLS:
        found = [finding for finding in new if finding.tool == tool]
        if not found:
            continue
        mark, new_, newly = ("⚠️", "", "") if verdict.base_broken and tool in DOTNET else ("❌", "new ", "newly ")
        counts = Counter(finding.level for finding in found)
        title = " and ".join(
            plural(counts[level], f"{newly}untidy file" if tool in (CLEANUP, FORMATTING) else f"{new_}{tool} {level}")
            for level in BLOCKING
            if counts[level]
        )
        lines += [f"- {mark} **{title}**", *finding_lines(found, context)]
        if tool == CLEANUP:
            lines += [
                "",
                (
                    "  These commands clean up the whole solution, including files that were untidy before this "
                    "pull request. Commit only the files listed above. The job log lists every file and shows each "
                    "change."
                ),
                "",
                "  ```sh",
                "  dotnet tool restore",
                (
                    f'  dotnet jb cleanupcode {context.solution} --include="**/*.cs" '
                    '--profile="Custom: Full Cleanup" --disable-settings-layers="GlobalAll;GlobalPerProduct"'
                ),
                "  ```",
            ]
        if tool == FORMATTING:
            lines += [
                "",
                (
                    "  To tidy the files listed above, run this at the root of the repository. The job log shows "
                    "each change. See [what each command needs](https://github.com/HaydenReeve/.github#tidy-a-file)."
                ),
                "",
                "  ```sh",
                *(f"  {command}" for command in tidy_commands(found[:LIST_LIMIT])),
                "  ```",
            ]
    return lines + unchecked(verdict.change, context)


def suppression_lines(suppressions: list[Suppression], context: Context) -> list[str]:
    return capped(
        [
            f"  - {link(found.path, found.line, context)} <code>{text(found.code)}</code>"
            + (f" {text(found.reason)}" if found.reason and found.reason not in found.code else "")
            for found in suppressions
        ]
    )


def unchecked(change: Change, context: Context) -> list[str]:
    """Lists what would hide a finding from the tools. Each one blocks."""
    lines = []
    if change.outside:
        lines += [
            f"- ❌ **{plural(len(change.outside), 'project')} outside the solution**",
            *capped([f"  - {link(path, 0, context)}" for path in change.outside]),
            "",
            f"  No tool checks these projects. Add each one with `dotnet sln {context.solution} add <project>`.",
            "",
        ]
    if change.unexplained:
        lines += [
            f"- ❌ **{plural(len(change.unexplained), 'new suppression')} without a reason**",
            *suppression_lines(change.unexplained, context),
            "",
            (
                "  Write the reason in three words or more, in a comment on the same line or directly above. An "
                "attribute can hold it in `Justification`."
            ),
            "",
        ]
    return lines


def to_read(change: Change, context: Context) -> list[str]:
    """Lists what passes on trust, for a person to judge."""
    lines, explained = [], [found for found in change.suppressions if found.reason]
    if change.checks:
        lines += [
            f"- **{plural(len(change.checks), 'changed check file')}**",
            *capped([f"  - <code>{text(path)}</code>" for path in change.checks]),
            "",
            (
                "  A pull request runs its own version of these files, so a change here can weaken this check or any "
                "other."
            ),
            "",
        ]
    if explained:
        lines += [
            f"- **{plural(len(explained), 'new suppression')} with a reason**",
            *suppression_lines(explained, context),
            "",
        ]
    if change.hidden:
        lines += [
            f"- **{plural(len(change.hidden), 'new finding')} hidden by a suppression**",
            *finding_lines(change.hidden, context),
            "",
        ]
    return ["### Read these before you merge", "", *lines] if lines else []


def fold(summary: str, lines: list[str]) -> list[str]:
    return [f"<details><summary>{summary}</summary>", "", *lines, "", "</details>", ""]


def run_page() -> str:
    env = os.environ
    return f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"


def publish(out: Path, body: str) -> None:
    """Leaves the comment for the step that posts it, and shows it on the run's page."""
    out.mkdir(exist_ok=True)
    (out / "comment.md").write_text(body, encoding="utf-8")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write(body)


def passed(check: str, old: list[Finding], fixed: list[Finding], change: Change) -> tuple[str, list[str]]:
    """Gives the heading and the summary of a pull request that adds nothing to fix."""
    title = f"✅ {check} passes: " + (
        f"{len(fixed):,} fixed" if fixed else "nothing new to fix" if old else "nothing to fix"
    )
    # A suppression can also clear a finding.
    praise = "" if change.suppressions or change.hidden else " Nice work."
    return title, [
        f"This pull request clears {plural(len(fixed), 'finding')}.{praise}"
        if fixed
        else "This pull request doesn't add an error or a warning.",
        "",
    ]


def fix_request(new: list[Finding], fixed: list[Finding]) -> list[str]:
    """Says what a pull request must do to merge."""
    swap = (
        f"This pull request adds {plural(len(new), 'finding')} and clears {len(fixed):,}. A cleared finding doesn't "
        "make up for a new one."
    )
    return [swap] * bool(new and fixed) + ["Fix every item marked ❌ to merge."]


def details(verdict: Verdict, context: Context, enforces: list[str]) -> list[str]:
    """Lists the findings that don't block, then what the check enforces and what it read."""
    old = blocking(verdict.old)
    suggestions = [finding for finding in verdict.known if finding.level not in BLOCKING]
    lines = ["### Details", ""]
    if old:
        lines += fold(f"{plural(len(old), 'finding')} from before this pull request", finding_lines(old, context))
    if suggestions:
        title = (
            f"{plural(len(suggestions), 'suggestion')}, including any from before this pull request"
            if verdict.base_broken
            else plural(len(suggestions), "new suggestion")
        )
        lines += fold(title, finding_lines(suggestions, context))
    return [
        *lines,
        *fold("What this check enforces", enforces),
        f"<sub>Checked {context.target} at {context.sha[:9]} · [Workflow run]({context.run})</sub>",
        "",
    ]


def markdown(verdict: Verdict, context: Context) -> str:
    context = with_repeated(context, verdict)
    new, old, fixed = (blocking(findings) for findings in (verdict.known, verdict.old, verdict.fixed))
    uncompared = (
        "The base branch doesn't build, so the check couldn't compare the findings marked ⚠️ with it. They "
        "don't block merging."
    )
    if verdict.passes and new:
        title = f"✅ Code quality passes: {plural(len(new), 'finding')} not compared"
        summary = ["### Results", "", "> [!NOTE]", f"> {uncompared}", "", *results(verdict, new, context), ""]
    elif verdict.passes:
        title, summary = passed("Code quality", old, fixed, verdict.change)
    else:
        title = "❌ Code quality fails: " + (
            "the build is broken"
            if verdict.broken
            else "the base branch gave no result"
            if verdict.base_missing
            else "a tool did not finish"
            if verdict.unfinished
            else f"{verdict.to_fix:,} to fix"
        )
        if verdict.broken:
            reasons = [
                "The base branch doesn't build either. Fix every item marked ❌ to merge."
                if verdict.base_broken
                else "Fix every item marked ❌ to merge. Inspection and cleanup need a build, so they did not run."
            ]
            if not all(map(mistake, build_errors(verdict.new))):
                reasons += ["Run the job again first, because a failed download or a crash can cause these errors."]
        elif verdict.unfinished:
            reasons = [
                "The base branch's build didn't finish, so the check can't tell which findings are new."
                if verdict.base_missing
                else "The badges above name each tool that did not finish.",
                (
                    "Run the job again, because a failed download can cause this. If it fails again, open the "
                    f"[workflow run]({context.run}) and read the output of the Check step from the top. The first "
                    "error there says why."
                ),
                *["Fix every item marked ❌ too."] * bool(verdict.to_fix),
            ]
        else:
            reasons = fix_request(blocking(verdict.compared), fixed)
        if len(new) > len(blocking(verdict.compared)) and not verdict.broken:
            reasons += [uncompared]
        summary = [
            "### Results",
            "",
            "> [!CAUTION]",
            f"> **Blocks merging.** {' '.join(reasons)}",
            "",
            *results(verdict, new, context),
            "",
        ]
    summary += to_read(verdict.change, context)
    return "\n".join(
        [
            f"## {title}",
            "",
            badges(verdict, context),
            "",
            *summary,
            *details(
                verdict,
                context,
                [
                    (
                        "- A new error or warning from the compiler, inspection, or a linter fails the check. So does a tidy file that "
                        "becomes untidy, a failed build, a tool that doesn't finish, or a project outside the solution."
                    ),
                    (
                        "- A suppression silences a rule, such as with `#pragma warning disable`, `NoWarn`, `noqa`, or `biome-ignore`. "
                        "A new one needs a written reason."
                    ),
                    (
                        "- A file is untidy when its formatter would change it. That is `jb cleanupcode` for C#, Ruff for Python, "
                        "Biome for JavaScript, and PSScriptAnalyzer for PowerShell. Each untidy file counts as one warning, so another "
                        "formatting problem in it passes."
                    ),
                    (
                        "- The check runs the same rules on the base branch and on the pull request. A finding that is on both never "
                        "blocks, even when its line moves. If you edit the code that a finding points at, the finding counts as new."
                    ),
                    (
                        "- Each badge shows the total for every file that the check read, then any change from the base branch. "
                        "Suggestions never block."
                    ),
                    (
                        "- Inspection runs `jb inspectcode`. The rules are in "
                        "[`HaydenReeve/.github`](https://github.com/HaydenReeve/.github)."
                    ),
                ],
            ),
        ]
    )


# ---- The command ----------------------------------------------------------------------------------------------------


# The file each tool leaves, and the function that reads it.
RESULTS: dict[str, tuple[str, Callable[[str, Path], list[Finding]]]] = {
    COMPILER: ("build.log", parse_build),
    INSPECTION: ("inspection.sarif", parse_inspection),
    CLEANUP: ("cleanup.diff", parse_cleanup),
    **{tool: (f"{tool}.sarif", partial(parse_inspection, tool=tool)) for tool in LINTERS},
    FORMATTING: ("formatting.diff", partial(parse_cleanup, tool=FORMATTING)),
}


def needed(out: Path) -> list[str]:
    """Reads which tools this pull request needs. Without that list the first step failed, so every tool is missing."""
    return read(out / "tools").split() or list(TOOLS)


def read_side(folder: Path) -> Side:
    """Reads each tool's result. A result that is missing or unreadable means that the tool did not finish."""
    findings, unfinished, root = [], set(), (folder / "tree").resolve()
    side = "the base branch" if folder.name == "base" else "the pull request"
    for tool in needed(folder.parent):
        name, parse = RESULTS[tool]
        try:
            # Reading bytes keeps a carriage return without a line feed, which would otherwise split a line of the diff
            # in two.
            found = parse((folder / name).read_bytes().decode("utf-8-sig", "replace"), root)
            failure = next((error for error in build_errors(found) if not mistake(error)), None)
            if failure and folder.name == "base":
                raise ValueError(f"The build didn't finish. {failure.message} {failure.rule}".rstrip())
            findings += found
        except (OSError, ValueError, LookupError, TypeError) as error:
            if tool in DOTNET and build_errors(findings):
                print(f"The {tool} step needs a build, so it did not run on {side}.")
                continue
            print(f"::error::No {tool} result for {side}: {type(error).__name__}: {error}")
            unfinished.add(tool)
    return Side(without_repeats(findings), unfinished)


def read(path: Path) -> str:
    """Reads a file that an earlier step leaves. Without it, that step failed, and so did a tool."""
    return path.read_bytes().decode("utf-8", "replace") if path.exists() else ""


def read_moves(out: Path) -> dict[str, str]:
    """Reads the renames. Git writes a status, an old path, and a new path for each file."""
    renames = read(out / "renames").split("\0")
    return dict(zip(renames[1::3], renames[2::3]))


def run_context(target: str) -> Context:
    env = os.environ
    sha = env["GITHUB_SHA"]
    return Context(target, f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/blob/{sha}", run_page(), sha)


def log(verdict: Verdict) -> None:
    """Lists everything in the job log, because the comment stops a long list. A person at a computer has no comment to
    read, and needs only what is new.
    """
    compared = set(verdict.compared)
    states = ("new", verdict.new), ("old", verdict.old), ("fixed", verdict.fixed)
    for state, findings in states if "GITHUB_STEP_SUMMARY" in os.environ else states[:1]:
        for finding in findings:
            uncompared = findings is verdict.new and finding not in compared
            print(
                f"{'uncompared' if uncompared else state} {finding.level}: {finding.path}:{finding.line}: "
                f"{finding.message} {finding.rule}".rstrip()
            )
            if finding.diff and findings is verdict.new:
                print(finding.diff)
    for path in verdict.change.outside:
        print(f"outside the solution: {path}")
    for found in verdict.change.suppressions:
        print(f"new suppression with{'' if found.reason else 'out'} a reason: {found.path}:{found.line}: {found.code}")
    for finding in verdict.change.hidden:
        print(f"hidden {finding.level}: {finding.path}:{finding.line}: {finding.message} {finding.rule}")
    for path in verdict.change.checks:
        print(f"changed check file: {path}")


def report(out: Path) -> int:
    """Gives 0 when nothing new needs a fix, 3 when something does, and 1 when a tool or a download failed."""
    change = Change(
        read_moves(out),
        # A UTF-16 file has a null in each character that the patterns look for.
        parse_suppressions(read(out / "changes.diff").replace("\0", "")),
        read(out / "head" / "outside").splitlines(),
        read(out / "checks").split("\0")[:-1],
    )
    verdict = compare(read_side(out / "base"), read_side(out / "head"), change, origins)
    solution = os.environ["SOLUTION"]
    languages = [linter.language for tool, linter in LINTERS.items() if tool in needed(out)]
    target = ", ".join(dict.fromkeys([solution] * (COMPILER in needed(out)) + languages))
    if "GITHUB_STEP_SUMMARY" in os.environ:
        publish(out, markdown(verdict, replace(run_context(target), solution=solution)))
    log(verdict)
    if verdict.passes:
        return 0
    # A .NET SDK or a solution that is missing can be a fault of the computer.
    known = all(mistake(error) and error.rule != "setup" for error in build_errors(verdict.new))
    return 3 if known and not verdict.unfinished else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(report(Path(os.environ["RUNNER_TEMP"]) / "code-quality"))
