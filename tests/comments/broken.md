## ❌ Code quality fails: the build is broken

[![build: failed](https://img.shields.io/badge/build-failed-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

### Results

> [!CAUTION]
> **Blocks merging.** Fix every item marked ❌ to merge. Inspection and cleanup need a build, so they did not run.

- ❌ **1 build error**
  - [<code>Broken.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Broken.cs#L7) The name 'missing' does not exist in the current context <code>CS0103</code>

### Details

<details><summary>1 finding from before this pull request</summary>

  - [<code>Old.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L7) Dereference of a possibly null reference. <code>CS8602</code>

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
