## ❌ Code quality fails: 8 to fix

[![errors: 0](https://img.shields.io/badge/errors-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![warnings: 9 +6](https://img.shields.io/badge/warnings-9%20%2B6-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![suggestions: 9 +6](https://img.shields.io/badge/suggestions-9%20%2B6-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

### Results

> [!CAUTION]
> **Blocks merging.** Fix every item marked ❌ to merge.

- ❌ **1 new compiler warning**
  - [<code>Faults.cs:9</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L9) Dereference of a possibly null reference. <code>CS8602</code>
- ❌ **3 new inspection warnings**
  - [<code>Faults.cs:5</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L5) Name 'badConstant' does not match rule 'constants\_should\_be\_snake\_case'. Suggested name is 'BAD\_CONSTANT'. <code>InconsistentNaming</code>
  - [<code>Faults.cs:12</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L12) Name 'lowerCase' does not match rule 'Methods'. Suggested name is 'LowerCase'. <code>InconsistentNaming</code>
  - [<code>Faults.cs:21</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L21) Redundant 'Object.ToString()' call <code>RedundantToStringCall</code>
- ❌ **2 newly untidy files**
  - [<code>Faults.cs:21</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L21) Untidy file. Cleanup changes this line first.
  - [<code>Untidy.cs:8</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Untidy.cs#L8) Untidy file. Cleanup changes this line first.

  These commands clean up the whole solution, including files that were untidy before this pull request. Commit only the files listed above. The job log lists every file and shows each change.

  ```sh
  dotnet tool restore
  dotnet jb cleanupcode App.sln --profile="Custom: Full Cleanup" --disable-settings-layers="GlobalAll;GlobalPerProduct"
  ```
- ❌ **1 project outside the solution**
  - [<code>Outside.csproj</code>](https://github.com/o/r/blob/abcdef1234567/src/Outside/Outside.csproj)

  No tool checks these projects. Add each one with `dotnet sln App.sln add <project>`.

- ❌ **1 new suppression without a reason**
  - [<code>Faults.cs:14</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L14) <code>#<!-- -->pragma warning disable CS8602</code>

  Write the reason in three words or more, in a comment on the same line or directly above. An attribute can hold it in `Justification`.


### Read these before you merge

- **1 changed check file**
  - <code>.github/workflows/code\_quality.yml</code>

  A pull request runs its own version of these files, so a change here can weaken this check or any other.

### Details

<details><summary>3 findings from before this pull request</summary>

  - [<code>Old.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L7) Dereference of a possibly null reference. <code>CS8602</code>
  - [<code>Old.cs:12</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L12) Redundant 'Object.ToString()' call <code>RedundantToStringCall</code>
  - [<code>Old.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Old.cs#L7) Untidy file. Cleanup changes this line first.

</details>

<details><summary>6 new suggestions</summary>

  - [<code>Faults.cs:3</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L3) Class 'Faults' is never used <code>UnusedType.Global</code>
  - [<code>Faults.cs:7</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L7) Method 'Length' is never used <code>UnusedMember.Global</code>
  - [<code>Faults.cs:12</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L12) Method 'lowerCase' is never used <code>UnusedMember.Global</code>
  - [<code>Faults.cs:19</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Faults.cs#L19) Method 'Name' is never used <code>UnusedMember.Global</code>
  - [<code>Untidy.cs:3</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Untidy.cs#L3) Class 'Untidy' is never used <code>UnusedType.Global</code>
  - [<code>Untidy.cs:14</code>](https://github.com/o/r/blob/abcdef1234567/src/App/Untidy.cs#L14) Method 'First' is never used <code>UnusedMember.Global</code>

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
