"""Runs the linters for scripts and comments on both sides of a pull request.

Usage: `linters.py scope` names the tools that the pull request needs, and `linters.py lint` leaves their results for
`checks.py`. It works in `code-quality/` in the folder that `RUNNER_TEMP` names.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from filelock import FileLock

from checks import (
    AST_GREP,
    BIOME,
    COMPLEXIPY,
    FORMATTING,
    HUB,
    LINTERS,
    RUFF,
    SCRIPT_ANALYZER,
    needed,
    parse_inspection,
)

OUT = Path(os.environ["RUNNER_TEMP"]) / "code-quality"
# Both folders stay for the next check. The first is for a tool that has no lock file.
TOOLS, NODE = HUB / ".tools", HUB / "node_modules" / "@biomejs"
RULES = HUB / "actions" / "code-quality" / "rules"
SCRIPT_ANALYZER_SHA256 = "14e634c828eb98efb9f40b2918ba90f139ed5eccdf663a2a747736d996995d60"
POWERSHELL = (
    "pwsh",
    "-NoProfile",
    "-NonInteractive",
    "-File",
    str(Path(__file__).with_name("script_analyzer.ps1")),
    LINTERS[SCRIPT_ANALYZER].version,
)
# Biome otherwise looks for its settings in each folder above the files too.
BIOME_RULES = f"--config-path={RULES}"
# The commands that find the faults, and the ones that tidy the files in place.
LINT = {
    # These two rules need the file mode, which Git on Windows doesn't record.
    RUFF: (
        "ruff",
        "check",
        "--isolated",
        "--line-length=120",
        "--ignore=EXE001,EXE002",
        "--output-format=sarif",
    ),
    BIOME: ("biome", "lint", BIOME_RULES, "--max-diagnostics=none", "--reporter=sarif"),
    AST_GREP: ("ast-grep", "scan", f"--config={RULES / 'sgconfig.yml'}", "--format=sarif"),
    COMPLEXIPY: (
        "complexipy",
        "--isolated",
        "--max-complexity-allowed=15",
        "--quiet",
        "--output-format=sarif",
        "--output=-",
    ),
    SCRIPT_ANALYZER: (*POWERSHELL, "lint"),
}
TIDY = {
    RUFF: ("ruff", *LINTERS[RUFF].tidy.split()),
    BIOME: ("biome", *LINTERS[BIOME].tidy.split(), BIOME_RULES),
    SCRIPT_ANALYZER: (*POWERSHELL, "tidy"),
}
# The rules that report a file which the linter can't read, such as one with a syntax error. A formatter can't tidy it.
UNREADABLE = ("invalid-syntax", "E902", "parse", "fs/io", "internalError/fs", "lint")


def git(*command: str, folder: Path | None = None) -> bytes:
    return subprocess.run(
        ["git", "--icase-pathspecs", *command],
        cwd=folder,
        check=True,
        stdout=subprocess.PIPE,
    ).stdout


def scope() -> None:
    """Names each linter whose files the pull request changes. A change to a workflow can change any result."""
    checks = git("diff-tree", "-r", "--name-only", "HEAD^1", "HEAD", "--", ".github/workflows", ".github/actions")
    found = []
    for tool, linter in LINTERS.items():
        files = [f"*{suffix}" for suffix in linter.suffixes]
        if (
            git("diff-tree", "-r", "--name-only", "HEAD^1", "HEAD", "--", *files)
            or checks
            and git("ls-files", "--", *files)
        ):
            found.append(tool)
    print(" ".join([*found, FORMATTING] if found else []))


def install() -> None:
    """Brings each tool that this check needs to its own version. The Python tools come with the Python that runs this."""
    TOOLS.mkdir(exist_ok=True)
    with FileLock(TOOLS / "lock"):
        # npm writes this list last. The program itself is in a package that npm can leave out.
        installed = NODE.parent / ".package-lock.json"
        packages = json.loads(installed.read_bytes())["packages"] if installed.exists() else {}
        biome = packages.get("node_modules/@biomejs/biome", {})
        if BIOME in needed(OUT) and (biome.get("version") != LINTERS[BIOME].version or not any(NODE.glob("cli-*"))):
            subprocess.run([shutil.which("npm") or "npm", "ci", "--silent"], cwd=HUB, check=True)
        version = LINTERS[SCRIPT_ANALYZER].version
        module = TOOLS / SCRIPT_ANALYZER / version
        if SCRIPT_ANALYZER in needed(OUT) and not module.exists():
            package = TOOLS / f"{SCRIPT_ANALYZER}.{version}.nupkg"
            url = f"https://github.com/PowerShell/{SCRIPT_ANALYZER}/releases/download/{version}/{package.name}"
            subprocess.run(["curl", "-fsSL", "--retry", "3", "--output", package, url], check=True)
            if hashlib.sha256(package.read_bytes()).hexdigest() != SCRIPT_ANALYZER_SHA256:
                raise SystemExit(f"::error::{package.name} doesn't have the expected SHA-256.")
            shutil.unpack_archive(package, TOOLS / "unfinished", "zip")
            module.parent.mkdir(exist_ok=True)
            (TOOLS / "unfinished").rename(module)


def commands(command: tuple[str, ...], files: list[str]) -> list[list[str]]:
    """Splits the files over several commands, because Windows limits the length of one. A name can start with a dash."""
    return [[*command, *(f"./{file}" for file in files[start : start + 100])] for start in range(0, len(files), 100)]


def readable(tool: str, tree: Path, unreadable: set[str]) -> list[str]:
    """Lists the files for a linter, without the ones that a linter can't read."""
    kinds = [f"*{suffix}" for suffix in LINTERS[tool].suffixes]
    files = git("ls-files", "-z", "--", *kinds, ":!*node_modules/*", folder=tree).decode().split("\0")[:-1]
    return [file for file in files if file not in unreadable]


def find(tool: str, tree: Path, files: list[str]) -> tuple[str, set[str]]:
    """Gives a linter's findings, and the files that it can't read."""
    if not files:
        return '{"runs": [{"results": []}]}', set()
    runs, unreadable = [], set()
    for command in commands(LINT[tool], files):
        done = subprocess.run(command, cwd=tree, check=False, stdout=subprocess.PIPE)
        result = done.stdout.decode()
        findings = parse_inspection(result, tree)
        # A linter can exit with 1 when it finds a fault. Biome also does so when it skips every file.
        if done.returncode not in (0, 1) or done.returncode and not findings:
            raise ValueError(f"it stopped with exit code {done.returncode}")
        runs += json.loads(result)["runs"]
        unreadable |= {finding.path for finding in findings if finding.rule in UNREADABLE}
    return json.dumps({"runs": runs}), unreadable


def lint_side(side: str, commit: str) -> None:
    """Leaves each linter's findings, then one diff of every file that a formatter changes."""
    tree = (OUT / side / "tree").resolve()
    git("worktree", "add", "--quiet", "--detach", str(tree), commit)
    # Biome reads these in every folder. The first two can switch it off, and a package in the last one turns on more
    # rules. The options above keep the other linters from reading a repository's settings.
    settings = ("*biome.json", "*biome.jsonc", "*package.json")
    git("rm", "-r", "--quiet", "--ignore-unmatch", "--", *settings, folder=tree)
    tools = [tool for tool in needed(OUT) if tool in LINTERS]
    unreadable, finished = set(), True
    # Every linter reads the files before a formatter changes them.
    for mode, tool in [("lint", tool) for tool in tools] + [("tidy", tool) for tool in tools if tool in TIDY]:
        try:
            files = readable(tool, tree, unreadable)
            if mode == "lint":
                result, skipped = find(tool, tree, files)
                unreadable |= skipped
                (OUT / side / f"{tool}.sarif").write_text(result, encoding="utf-8")
            else:
                for command in commands(TIDY[tool], files):
                    subprocess.run(command, cwd=tree, check=True)
        except (OSError, ValueError, LookupError, subprocess.CalledProcessError) as error:
            print(f"::error::{tool} did not finish on {side}: {error}")
            finished = False
    if finished:
        # The pull request's own `.gitattributes` could otherwise hide a change from the diff.
        # Git otherwise also lists each file that a formatter wrote again without a change.
        git("status", folder=tree)
        (OUT / side / "formatting.diff").write_bytes(git("diff-files", "--patch", "--text", folder=tree))
    # The report reads each finding's flagged text from the source, and the .NET build needs every file.
    git("reset", "--quiet", "--hard", folder=tree)


def lint() -> None:
    install()
    # Windows cuts a long list of files short when Biome's own script starts it, so this starts the program itself.
    os.environ["PATH"] = os.pathsep.join((*map(str, NODE.glob("cli-*")), os.environ["PATH"]))
    os.environ["PSModulePath"] = os.pathsep.join(filter(None, (str(TOOLS), os.environ.get("PSModulePath"))))
    lint_side("head", "HEAD")
    lint_side("base", "HEAD^1")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    {"scope": scope, "lint": lint}[sys.argv[1]]()
