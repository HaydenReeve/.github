## ✅ Code quality passes: nothing new to fix

[![errors: 0](https://img.shields.io/badge/errors-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![warnings: 3](https://img.shields.io/badge/warnings-3-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![suggestions: 10 +7](https://img.shields.io/badge/suggestions-10%20%2B7-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

This pull request doesn't add an error or a warning.

### Details

<details><summary>3 findings from before this pull request</summary>

  - [<code>Old.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L7) Dereference of a possibly null reference. <code>CS8602</code>
  - [<code>Old.cs:12</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L12) Redundant 'Object.ToString()' call <code>RedundantToStringCall</code>
  - [<code>Old.cs:12</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L12) Untidy file. Its formatter changes this line first.

</details>

<details><summary>7 new suggestions</summary>

  - [<code>SaveHeader.cs:8</code>](https://github.com/o/r/blob/abcdef1234567/src/App/SaveHeader.cs#L8) Class 'SaveHeader' is never used <code>UnusedType.Global</code>
  - [<code>SaveHeader.cs:13</code>](https://github.com/o/r/blob/abcdef1234567/src/App/SaveHeader.cs#L13) Convert into primary constructor <code>ConvertToPrimaryConstructor</code>
  - [<code>SaveHeader.cs:26</code>](https://github.com/o/r/blob/abcdef1234567/src/App/SaveHeader.cs#L26) Class 'MarkedHeader' is never used <code>UnusedType.Global</code>
  - [<code>Tidy.cs:4</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Tidy.cs#L4) Class 'Tidy' is never used <code>UnusedType.Global</code>
  - [<code>Tidy.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Tidy.cs#L7) Method 'Next' is never used <code>UnusedMember.Global</code>
  - [<code>TidyTests.cs:3</code>](https://github.com/o/r/blob/abcdef1234567/tests/App.Tests/TidyTests.cs#L3) Class 'TidyTests' is never used <code>UnusedType.Global</code>
  - [<code>TidyTests.cs:5</code>](https://github.com/o/r/blob/abcdef1234567/tests/App.Tests/TidyTests.cs#L5) Method 'Next\_adds\_one' is never used <code>UnusedMember.Global</code>

</details>

<details><summary>What this check enforces</summary>

- A new error or warning from the compiler, inspection, or a linter fails the check. So does a tidy file that becomes untidy, a failed build, a tool that doesn't finish, or a project outside the solution.
- A suppression silences a rule, such as with `#pragma warning disable`, `NoWarn`, `noqa`, or `biome-ignore`. A new one needs a written reason.
- A file is untidy when its formatter would change it. That is `jb cleanupcode` for C#, Ruff for Python, Biome for JavaScript, and PSScriptAnalyzer for PowerShell. Each untidy file counts as one warning, so another formatting problem in it passes.
- The check runs the same rules on the base branch and on the pull request. A finding that is on both never blocks, even when its line moves. If you edit the code that a finding points at, the finding counts as new.
- Each badge shows the total for every file that the check read, then any change from the base branch. Suggestions never block.
- Inspection runs `jb inspectcode`. The rules are in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github).

</details>

<sub>Checked App.sln at abcdef123 · [Workflow run](https://github.com/o/r/actions/runs/1)</sub>
