"""Builds the shared C# analysers, and runs them on made-up code."""

import subprocess
import tempfile
from pathlib import Path

from pull_request import ROOT

CHECK = ROOT / "actions" / "code-quality"
PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
  </PropertyGroup>
</Project>
"""


def warnings(test, source, settings="", *options):
    """Builds `source` with `settings` in its `.editorconfig`, and gives the log."""
    folder = Path(test.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
    (folder / "app").mkdir()
    (folder / "app" / "App.csproj").write_text(PROJECT, encoding="utf-8")
    (folder / "app" / "App.cs").write_text(source, encoding="utf-8")
    (folder / "app" / ".editorconfig").write_text(f"root = true\n[*.cs]\n{settings}\n", encoding="utf-8")
    rules = f"{(folder / 'rules').as_posix()}/"

    def build(project, *options):
        done = subprocess.run(
            ["dotnet", "build", project, "-nodeReuse:false", "-v:quiet", "-p:UseSharedCompilation=false", *options],
            check=False,
            cwd=folder / "app",
            capture_output=True,
            encoding="utf-8",
        )
        test.assertEqual(done.returncode, 0, done.stdout)
        return done.stdout

    build(CHECK / "analysers" / "Analysers.csproj", "-o", rules, f"-p:BaseIntermediateOutputPath={rules}obj/")
    return build(
        "App.csproj",
        f"-p:CustomAfterMicrosoftCommonTargets={CHECK / 'shared.targets'}",
        f"-p:Analysers={rules}Analysers.dll",
        *options,
    )
