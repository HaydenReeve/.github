## ✅ Code quality passes: 3 findings not compared

[![errors: 0](https://img.shields.io/badge/errors-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![warnings: 3](https://img.shields.io/badge/warnings-3-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![suggestions: 3](https://img.shields.io/badge/suggestions-3-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

### Results

> [!NOTE]
> The base branch doesn't build, so the check couldn't compare the findings marked ⚠️ with it. They don't block merging.

- ⚠️ **1 compiler warning**
  - [<code>Old.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L7) Dereference of a possibly null reference. <code>CS8602</code>
- ⚠️ **1 inspection warning**
  - [<code>Old.cs:12</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L12) Redundant 'Object.ToString()' call <code>RedundantToStringCall</code>
- ⚠️ **1 untidy file**
  - [<code>Old.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L7) Untidy file. Its formatter changes this line first.

  These commands clean up the whole solution, including files that were untidy before this pull request. Commit only the files listed above. The job log lists every file and shows each change.

  ```sh
  dotnet tool restore
  dotnet jb cleanupcode App.sln --include="**/*.cs" --profile="Custom: Full Cleanup" --disable-settings-layers="GlobalAll;GlobalPerProduct"
  ```

### Details

<details><summary>3 suggestions, including any from before this pull request</summary>

  - [<code>Old.cs:3</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L3) Class 'Old' is never used <code>UnusedType.Global</code>
  - [<code>Old.cs:5</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L5) Method 'Length' is never used <code>UnusedMember.Global</code>
  - [<code>Old.cs:10</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L10) Method 'Name' is never used <code>UnusedMember.Global</code>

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
