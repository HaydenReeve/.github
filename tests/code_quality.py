"""The pull request that the code quality tests seed, and the steps that check it."""

from pull_request import PullRequest

SCOPE, INSPECT_HEAD, INSPECT_BASE, REPORT = (
    "Find the changed files", "Inspect the pull request", "Inspect the base commit", "Report")


def pull_request(folder, solution="App.sln", tools=None):
    return PullRequest(folder, "code-quality", tools, SOLUTION=solution)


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
