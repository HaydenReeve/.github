## ❌ Code quality fails: a tool did not finish

[![errors: 0](https://img.shields.io/badge/errors-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![warnings: 12](https://img.shields.io/badge/warnings-12-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![suggestions: 0](https://img.shields.io/badge/suggestions-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![inspection: did not finish](https://img.shields.io/badge/inspection-did%20not%20finish-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

### Results

> [!CAUTION]
> **Blocks merging.** The badges above name each tool that did not finish. Run the job again, because a failed download can cause this. If it fails again, open the [workflow run](https://github.com/o/r/actions/runs/1) and read the output of the Check step from the top. The first error there says why. Fix every item marked ❌ too.

- ❌ **9 new compiler warnings**
  - [<code>Faults.cs:17</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L17) Missing XML comment for publicly visible type or member 'Faults.Undocumented()' <code>CS1591</code>
  - [<code>Faults.cs:24</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L24) Dereference of a possibly null reference. <code>CS8602</code>
  - [<code>Faults.cs:41</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L41) Unnecessary assignment of a value to 'length' (https://learn.microsoft.com/dotnet/fundamentals/code-analysis/style-rules/ide0059) <code>IDE0059</code>
  - [<code>Faults.cs:42</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L42) Expression value is never used (https://learn.microsoft.com/dotnet/fundamentals/code-analysis/style-rules/ide0058) <code>IDE0058</code>
  - [<code>Faults.cs:47</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L47) Security uses a broken cryptographic algorithm MD5 (https://learn.microsoft.com/dotnet/fundamentals/code-analysis/quality-rules/ca5351) <code>CA5351</code>
  - [<code>Faults.cs:52</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L52) Forward the 'token' parameter to the 'CopyToAsync' method or pass in 'CancellationToken.None' explicitly to indicate intentionally not propagating the token (https://learn.microsoft.com/dotnet/fundamentals/code-analysis/quality-rules/ca2016) <code>CA2016</code>
  - [<code>Faults.cs:59</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L59) Exception type System.Exception is not sufficiently specific (https://learn.microsoft.com/dotnet/fundamentals/code-analysis/quality-rules/ca2201) <code>CA2201</code>
  - [<code>Old.cs:12</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L12) Dereference of a possibly null reference. <code>CS8602</code>
  - [<code>SaveHeader.cs:8</code>](https://github.com/o/r/blob/abcdef1234567/src/App/SaveHeader.cs#L8) 'floor' and 'version' take values from 'reader' in order, and cleanup can change that order. Check that each one still gets the right value. Then set them in the constructor's body, or mark 'SaveHeader' with \[NoReorder\]. <code>HR0001</code>
- ❌ **2 newly untidy files**
  - [<code>Faults.cs:36</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L36) Untidy file. Its formatter changes this line first.
  - [<code>Untidy.cs:8</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Untidy.cs#L8) Untidy file. Its formatter changes this line first.

  These commands clean up the whole solution, including files that were untidy before this pull request. Commit only the files listed above. The job log lists every file and shows each change.

  ```sh
  dotnet tool restore
  dotnet jb cleanupcode App.sln --include="**/*.cs" --profile="Custom: Full Cleanup" --disable-settings-layers="GlobalAll;GlobalPerProduct"
  ```

### Details

<details><summary>1 finding from before this pull request</summary>

  - [<code>Old.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L7) Untidy file. Its formatter changes this line first.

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
