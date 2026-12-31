"""The pull request that the code quality tests seed, and the steps that check it."""

from pull_request import PullRequest

CHECK, REPORT = "Check", "Report"
# The exit code when the change has something to fix. Code 1 says that the check itself broke.
TO_FIX = 3
# A stand-in for `dotnet`. It cleans up double spaces, its build fails on a file named `Broken.cs`, and its solution file
# lists the projects. In the folder that RUNS names, each build adds a line to `runs`, and waits for the seconds in `slow`.
DOTNET = """#!/usr/bin/env bash
if [ "$1" = --version ]; then [ ! -f global.json ]; exit; fi
if [ "$1" = sln ]; then cat "$2"; exit; fi
for argument; do case $argument in
  -flp:LogFile=*)
    if [ -n "${RUNS:-}" ]; then echo build >> "$RUNS/runs"; fi
    if [ -n "${STS2_GAME_DIR:-}" ]; then touch "$STS2_GAME_DIR/mod"; fi
    if [ -f "${RUNS:-}/slow" ]; then sleep "$(cat "$RUNS/slow")"; fi
    log=${argument#*=}
    if [ -f Broken.cs ]; then echo 'Broken.cs(1,1,1,2): error CS1: Broken. [A.csproj]' > "${log%;*}"; exit 1; fi
    : > "${log%;*}" ;;
  --output=*) echo '{"runs": [{"results": []}]}' > "${argument#*=}" ;;
  cleanupcode) if ls *.cs > /dev/null 2>&1; then sed -i 's/  */ /g' *.cs; fi ;;
esac; done
"""


def pull_request(folder, solution="App.sln", tools=None):
    pull = PullRequest(folder, "code-quality", tools, SOLUTION=solution, BASE="HEAD^1")
    # The last part of the Check step, for a test that writes the results of the tools itself.
    pull.steps[REPORT] = 'python3 "$GITHUB_ACTION_PATH/../../src/checks.py"'
    return pull


# ---- The seeded pull request ----------------------------------------------------------------------------------------

# An old warning would stop this project's build, and its own settings and rule files switch every rule off. The check
# overrides them all.
PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <Nullable>enable</Nullable>
    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
    <WarningsAsErrors>nullable</WarningsAsErrors>
    <EnableNETAnalyzers>false</EnableNETAnalyzers>
    <EnforceCodeStyleInBuild>false</EnforceCodeStyleInBuild>
    <GenerateDocumentationFile>false</GenerateDocumentationFile>
    <AnalysisLevel>8.0</AnalysisLevel>
  </PropertyGroup>
</Project>
"""
# The check doesn't override this mode. The comment lists it instead.
OUTSIDE = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <AnalysisMode>None</AnalysisMode>
  </PropertyGroup>
</Project>
"""
# `Microsoft.NET.Test.Sdk` sets `IsTestProject` in a real test project. xunit v3 runs without that package.
TEST_PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <IsTestProject>true</IsTestProject>
    <GenerateDocumentationFile>true</GenerateDocumentationFile>
  </PropertyGroup>
</Project>
"""
RUNNER_PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <OutputType>Exe</OutputType>
  </PropertyGroup>
  <ItemGroup>
    <PackageReference Include="xunit.v3" Version="4.0.4" />
  </ItemGroup>
</Project>
"""
OWN_RULES = "root = true\n[*.cs]\ngenerated_code = true\ndotnet_analyzer_diagnostic.severity = none\n"
SOLUTION = """Microsoft Visual Studio Solution File, Format Version 12.00
Project("{FAE04EC0-301F-11D3-BF4B-00C04F79EFBC}") = "App", "src\\App\\App.csproj", \
"{ED1279B5-1030-4EED-84C7-427C91795462}"
EndProject
Project("{FAE04EC0-301F-11D3-BF4B-00C04F79EFBC}") = "App.Tests", "tests\\App.Tests\\App.Tests.csproj", \
"{0D4B2B0A-6A0C-4C0B-9C57-1D9B7B1B6A11}"
EndProject
Project("{FAE04EC0-301F-11D3-BF4B-00C04F79EFBC}") = "App.Runner.Tests", \
"tests\\App.Runner.Tests\\App.Runner.Tests.csproj", "{8E5B7C52-3F0D-4C39-9A57-6B1F0E2D4C22}"
EndProject
Global
\tGlobalSection(SolutionConfigurationPlatforms) = preSolution
\t\tDebug|Any CPU = Debug|Any CPU
\tEndGlobalSection
\tGlobalSection(ProjectConfigurationPlatforms) = postSolution
\t\t{ED1279B5-1030-4EED-84C7-427C91795462}.Debug|Any CPU.ActiveCfg = Debug|Any CPU
\t\t{ED1279B5-1030-4EED-84C7-427C91795462}.Debug|Any CPU.Build.0 = Debug|Any CPU
\t\t{0D4B2B0A-6A0C-4C0B-9C57-1D9B7B1B6A11}.Debug|Any CPU.ActiveCfg = Debug|Any CPU
\t\t{0D4B2B0A-6A0C-4C0B-9C57-1D9B7B1B6A11}.Debug|Any CPU.Build.0 = Debug|Any CPU
\t\t{8E5B7C52-3F0D-4C39-9A57-6B1F0E2D4C22}.Debug|Any CPU.ActiveCfg = Debug|Any CPU
\t\t{8E5B7C52-3F0D-4C39-9A57-6B1F0E2D4C22}.Debug|Any CPU.Build.0 = Debug|Any CPU
\tEndGlobalSection
EndGlobal
"""
# Contains one fault for each tool. The double space sits before the first one, so cleanup moves the text it points at.
OLD = """namespace App;

internal static class Old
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
# Fixes the old null warning, and adds one with the same rule and message.
SWAPPED = OLD.replace("name.Length", "name?.Length ?? 0").replace(
    "    public static string",
    """\
    public static int Count(string? word)
    {
        return word.Length;
    }

    public static string""",
)
TIDY = """namespace App;

/// <summary>Holds a number.</summary>
public class Tidy
{
    /// <summary>Gives the next number.</summary>
    public static int Next(int number)
    {
        return number + 1;
    }

    /// <inheritdoc/>
    public override string ToString()
    {
        return "1";
    }
}
"""
# Tests are public, and their names say what they prove.
TESTS = """namespace App.Tests;

public class TidyTests
{
    public void Next_adds_one() { }
}
"""
RUNNER_TESTS = """using Xunit;

namespace App.Runner.Tests;

public class TidyTests
{
    [Fact]
    public void A_letter_is_one_character()
    {
        Assert.Single("a");
    }
}
"""
# Cleanup would lay this out again, but the check doesn't cover it.
DATA = "<list><item   name='a'/>\n\n\n</list>\n"
FAULTS = """using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace App;

/// <summary>Holds a fault that each tool finds.</summary>
public static class Faults
{
    private const int badConstant = 1;

    private static event EventHandler? Changed;

    public static int Undocumented()
    {
        return badConstant;
    }

    internal static int Length(string? name)
    {
        return name.Length;
    }

    internal static int lowerCase(string? name)
    {
#pragma warning disable CS8602
        return name.Length;
#pragma warning restore CS8602
    }

    internal static string Name(int number)
    {
        return number.ToString().ToString();
    }

    internal static void Style(StringBuilder text)
    {
        int length = text.Length;
        text.Append('a');
    }

    internal static byte[] Security(byte[] data)
    {
        return MD5.HashData(data);
    }

    internal static async Task Reliability(Stream stream, CancellationToken token)
    {
        await stream.CopyToAsync(Stream.Null);
    }

    internal static void Usage()
    {
        Changed += Handle;
        Changed.Invoke(null, EventArgs.Empty);
        throw new Exception("A fault.");
    }

    internal static async void Crash()
    {
        await Task.Delay(1);
    }

    internal static async void Rethrow()
    {
        try
        {
            await Task.Delay(1);
        }
        catch (Exception exception)
        {
            throw new InvalidOperationException("A fault.", exception);
        }
    }

    private static async void Handle(object? sender, EventArgs arguments)
    {
        await Task.Delay(1);
    }
}
"""
# Cleanup sorts these fields by name, and each one then reads the other one's value.
ORDER = """using System.IO;

namespace App;

internal sealed class SaveHeader(BinaryReader reader)
{
    private readonly int floor = reader.ReadInt32();
    private readonly int version = reader.ReadInt32();

    public override string ToString()
    {
        return $"version {version}, floor {floor}";
    }
}
"""
# Each fix for that, which must pass every other rule too.
ORDERED = """using System;
using System.IO;

using JetBrains.Annotations;

namespace App
{
    internal sealed class SaveHeader
    {
        private readonly int floor;
        private readonly int version;

        public SaveHeader(BinaryReader reader)
        {
            version = reader.ReadInt32();
            floor = reader.ReadInt32();
        }

        public override string ToString()
        {
            return $"version {version}, floor {floor}";
        }
    }

    [NoReorder]
    internal sealed class MarkedHeader(BinaryReader reader)
    {
        private readonly int version = reader.ReadInt32();
        private readonly int floor = reader.ReadInt32();

        public override string ToString()
        {
            return $"version {version}, floor {floor}";
        }
    }
}

namespace JetBrains.Annotations
{
    [AttributeUsage(AttributeTargets.Class)]
    internal sealed class NoReorderAttribute : Attribute;
}
"""
# Only cleanup finds these faults. The shared profile formats code that `#if` leaves out, which the tool's own profile
# doesn't, and the shared rules write the type in place of `var`.
UNTIDY = """namespace App;

internal static class Untidy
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

internal static class Broken
{
    public static int Length(string? name)
    {
        return name.Length + missing;
    }
}
"""
BASE = {
    "App.sln": SOLUTION,
    "src/App/App.csproj": PROJECT,
    "src/App/Old.cs": OLD,
    ".editorconfig": OWN_RULES,
    "src/App/.editorconfig": OWN_RULES,
    "tests/App.Tests/App.Tests.csproj": TEST_PROJECT,
    "tests/App.Runner.Tests/App.Runner.Tests.csproj": RUNNER_PROJECT,
}
CLEAN = {
    **BASE,
    "src/App/Old.cs": OLD.replace("return  name", "return name"),
    "src/App/Tidy.cs": TIDY,
    "src/App/SaveHeader.cs": ORDERED,
    "src/App/data.xml": DATA,
    "tests/App.Tests/TidyTests.cs": TESTS,
    "tests/App.Runner.Tests/TidyTests.cs": RUNNER_TESTS,
}
FAULTY = {
    **BASE,
    "src/App/Old.cs": SWAPPED,
    "src/App/Faults.cs": FAULTS,
    "src/App/Untidy.cs": UNTIDY,
    "src/App/SaveHeader.cs": ORDER,
    "src/Outside/Outside.csproj": OUTSIDE,
    ".github/workflows/code_quality.yml": "on: workflow_dispatch\n",
}
