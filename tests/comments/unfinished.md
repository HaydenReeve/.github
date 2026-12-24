## ❌ Code quality fails: a tool did not finish

[![errors: 0](https://img.shields.io/badge/errors-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![warnings: 5](https://img.shields.io/badge/warnings-5-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![suggestions: 0](https://img.shields.io/badge/suggestions-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![inspection: did not finish](https://img.shields.io/badge/inspection-did%20not%20finish-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

### Results

> [!CAUTION]
> **Blocks merging.** The badges above name each tool that did not finish. Run the job again, because a failed download can cause this. If it fails again, open the [workflow run](https://github.com/o/r/actions/runs/1) and read the output of the Check step from the top. The first error there says why. Fix every item marked ❌ too.

- ❌ **1 new compiler warning**
  - [<code>Faults.cs:9</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L9) Dereference of a possibly null reference. <code>CS8602</code>
- ❌ **2 newly untidy files**
  - [<code>Faults.cs:21</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L21) Untidy file. Cleanup changes this line first.
  - [<code>Untidy.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Untidy.cs#L7) Untidy file. Cleanup changes this line first.

  These commands clean up the whole solution, including files that were untidy before this pull request. Commit only the files listed above. The job log lists every file and shows each change.

  ```sh
  dotnet tool restore
  dotnet jb cleanupcode App.sln --profile="Custom: Full Cleanup" --disable-settings-layers="GlobalAll;GlobalPerProduct"
  ```

### Details

<details><summary>2 findings from before this pull request</summary>

  - [<code>Old.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L7) Dereference of a possibly null reference. <code>CS8602</code>
  - [<code>Old.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L7) Untidy file. Cleanup changes this line first.

</details>

<details><summary>What this check enforces</summary>

- A new error or warning from the compiler or from inspection fails the check. So does a tidy file that becomes untidy, a failed build, a tool that doesn't finish, or a project outside the solution.
- A suppression silences a rule, such as with `#pragma warning disable` or `NoWarn`. A new one needs a written reason.
- A file is untidy when `jb cleanupcode` would change it. Each untidy file counts as one warning, so another formatting problem in it passes.
- The check runs the same rules on the base branch and on the pull request. A finding that is on both never blocks, even when its line moves. If you edit the code that a compiler or inspection finding points at, the finding counts as new.
- Each badge shows the total for the whole solution, then any change from the base branch. Suggestions never block.
- Inspection runs `jb inspectcode`. The rules are in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github).

</details>

<sub>Checked App.sln at abcdef123 · [Workflow run](https://github.com/o/r/actions/runs/1)</sub>
