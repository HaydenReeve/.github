"""Runs the code quality action's own steps on a made-up pull request, as a runner would."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
ACTION = ROOT / "actions" / "code-quality"
SCOPE, INSPECT_HEAD, INSPECT_BASE, REPORT = (
    "Find the changed files", "Inspect the pull request", "Inspect the base commit", "Report")
# Each step's script, by the step's name.
STEPS = {name: re.sub("^ {8}", "", script, flags=re.MULTILINE) for name, script in re.findall(
    r"^    - name: (.+)\n(?:(?!    - name: ).*\n)*?      run: (?:\|\n)?((?: {8}.*\n|\n)+|.+\n)",
    (ACTION / "action.yml").read_text(encoding="utf-8"), re.MULTILINE)}


class PullRequest:
    def __init__(self, folder, solution="App.sln", tools=None):
        """`tools` is a folder that goes first on the path, such as one with a stand-in for `dotnet`."""
        self.repository, self.out, self.output = folder / "repository", folder / "code-quality", folder / "output"
        self.repository.mkdir()
        self.out.mkdir()
        path = os.pathsep.join(filter(None, (str(tools or ""), os.environ["PATH"])))
        self.env = {**os.environ, "PATH": path, "SOLUTION": solution, "RUNNER_TEMP": folder.as_posix(),
                    "GITHUB_ACTION_PATH": ACTION.as_posix(), "GITHUB_OUTPUT": self.output.as_posix(),
                    "GITHUB_STEP_SUMMARY": (folder / "summary.md").as_posix(), "GITHUB_SHA": "abcdef1234567",
                    "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "1"}

    def git(self, *command):
        options = "-c", "user.name=a", "-c", "user.email=a", "-c", "core.autocrlf=false", "-c", "core.longpaths=true"
        return subprocess.run(["git", *options, *command], cwd=self.repository, check=True, capture_output=True,
                              encoding="utf-8").stdout.strip()

    def merge(self, base, head):
        """Leaves the repository on a merge commit that turns one set of files into the other."""
        self.git("init", "-q")
        commits = []
        for files in (base, head):
            self.git("rm", "-rq", "--ignore-unmatch", ".")
            for path, source in files.items():
                (self.repository / path).parent.mkdir(parents=True, exist_ok=True)
                (self.repository / path).write_bytes(source if isinstance(source, bytes) else source.encode())
            self.git("add", "--all")
            self.git("commit", "-qm", "A commit", "--allow-empty")
            commits.append(self.git("rev-parse", "HEAD"))
        self.git("switch", "-q", "--detach", commits[0])
        self.git("merge", "-q", "--no-ff", "-m", "A merge", commits[1])

    def run(self, *steps):
        """Runs the named steps. Gives the last one's exit code, and the log of them all."""
        log = ""
        for step in steps:
            # A Windows PC can have no `python3`.
            script = STEPS[step].replace("python3 ", f'"{Path(sys.executable).as_posix()}" ')
            done = subprocess.run([shutil.which("bash"), "-e", "-o", "pipefail", "-c", script], cwd=self.repository,
                                  env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
            log += done.stdout
        return done.returncode, log

    @property
    def comment(self):
        return (self.out / "comment.md").read_text(encoding="utf-8")


def expected(name):
    """Reads a whole comment. A change to the wording of a comment changes these files."""
    return (ROOT / "tests" / "comments" / f"{name}.md").read_text(encoding="utf-8")


# ---- The seeded pull request ----------------------------------------------------------------------------------------

# An old warning would stop this project's build, and its own rule files switch every rule off. The check overrides
# both.
PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <Nullable>enable</Nullable>
    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
    <WarningsAsErrors>nullable</WarningsAsErrors>
  </PropertyGroup>
</Project>
"""
OWN_RULES = "root = true\n[*.cs]\ngenerated_code = true\ndotnet_analyzer_diagnostic.severity = none\n"
SOLUTION = """Microsoft Visual Studio Solution File, Format Version 12.00
Project("{FAE04EC0-301F-11D3-BF4B-00C04F79EFBC}") = "App", "src\\App\\App.csproj", \
"{ED1279B5-1030-4EED-84C7-427C91795462}"
EndProject
Global
\tGlobalSection(SolutionConfigurationPlatforms) = preSolution
\t\tDebug|Any CPU = Debug|Any CPU
\tEndGlobalSection
\tGlobalSection(ProjectConfigurationPlatforms) = postSolution
\t\t{ED1279B5-1030-4EED-84C7-427C91795462}.Debug|Any CPU.ActiveCfg = Debug|Any CPU
\t\t{ED1279B5-1030-4EED-84C7-427C91795462}.Debug|Any CPU.Build.0 = Debug|Any CPU
\tEndGlobalSection
EndGlobal
"""
# Contains one fault for each tool. The double space sits before the first one, so cleanup moves the text it points at.
OLD = """namespace App;

public static class Old
{
    public static int Length(string? name)
    {
        return  name.Length;
    }

    public static string Name(int number)
    {
        return number.ToString().ToString();
    }
}
"""
TIDY = """namespace App;

public static class Tidy
{
    public static int Next(int number)
    {
        return number + 1;
    }
}
"""
FAULTS = """namespace App;

public static class Faults
{
    private const int badConstant = 1;

    public static int Length(string? name)
    {
        return name.Length + badConstant;
    }

    public static int lowerCase(string? name)
    {
#pragma warning disable CS8602
        return name.Length;
#pragma warning restore CS8602
    }

    public static string Name(int number)
    {
        return number.ToString().ToString();
    }
}
"""
# Only cleanup finds these faults. The shared profile formats code that `#if` leaves out, which the tool's own profile
# doesn't, and the shared rules write the type in place of `var`.
UNTIDY = """namespace App;

public static class Untidy
{
    private static int Second(int number)
    {
#if NEVER
        return  number;
#endif
        var next = number + 1;
        return next * next;
    }

    public static int First(int number)
    {
        return Second(number);
    }
}
"""
# Doesn't compile.
BROKEN = """namespace App;

public static class Broken
{
    public static int Length(string? name)
    {
        return name.Length + missing;
    }
}
"""
BASE = {"App.sln": SOLUTION, "src/App/App.csproj": PROJECT, "src/App/Old.cs": OLD, ".editorconfig": OWN_RULES,
        "src/App/.editorconfig": OWN_RULES}
CLEAN = {**BASE, "src/App/Old.cs": OLD.replace("return  name", "return name"), "src/App/Tidy.cs": TIDY}
FAULTY = {**BASE, "src/App/Faults.cs": FAULTS, "src/App/Untidy.cs": UNTIDY, "src/Outside/Outside.csproj": PROJECT,
          ".github/workflows/code_quality.yml": "on: workflow_dispatch\n"}
