## ❌ Code quality fails: 9 to fix

[![errors: 4 +2](https://img.shields.io/badge/errors-4%20%2B2-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![warnings: 8 +4](https://img.shields.io/badge/warnings-8%20%2B4-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![suggestions: 0](https://img.shields.io/badge/suggestions-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

### Results

> [!CAUTION]
> **Blocks merging.** Fix every item marked ❌ to merge.

- ❌ **1 new Ruff error**
  - [<code>new.py:1</code>](https://github.com/o/r/blob/abcdef1234567/new.py#L1) \`os\` imported but unused <code>F401</code>
- ❌ **1 new Biome error**
  - [<code>new.ts:1</code>](https://github.com/o/r/blob/abcdef1234567/src/new.ts#L1) Using == may be unsafe if you are relying on type coercion. <code>lint/suspicious/noDoubleEquals</code>
- ❌ **1 new PSScriptAnalyzer warning**
  - [<code>new.ps1:8</code>](https://github.com/o/r/blob/abcdef1234567/new.ps1#L8) 'gci' is an alias of 'Get-ChildItem'. Alias can introduce possible problems and make scripts hard to maintain. Please consider changing alias to its full content. <code>PSAvoidUsingCmdletAliases</code>
- ❌ **3 newly untidy files**
  - [<code>tidy.js:1</code>](https://github.com/o/r/blob/abcdef1234567/tidy.js#L1) Untidy file. Its formatter changes this line first.
  - [<code>tidy.ps1:2</code>](https://github.com/o/r/blob/abcdef1234567/tidy.ps1#L2) Untidy file. Its formatter changes this line first.
  - [<code>tidy.py:2</code>](https://github.com/o/r/blob/abcdef1234567/tidy.py#L2) Untidy file. Its formatter changes this line first.

  To tidy the files listed above, run this at the root of the repository. The job log shows each change. See [what each command needs](https://github.com/HaydenReeve/.github#tidy-a-file).

  ```sh
  uvx ruff@1.0.0 format --isolated --line-length=120 'tidy.py'
  npx '@biomejs/biome@1.0.0' format --write --indent-style=space --line-width=120 --javascript-formatter-quote-style=single 'tidy.js'
  'tidy.ps1' | ForEach-Object { Set-Content -LiteralPath $_ (Invoke-Formatter (Get-Content -LiteralPath $_ -Raw)) -NoNewline }
  ```
- ❌ **3 new suppressions without a reason**
  - [<code>new.ps1:2</code>](https://github.com/o/r/blob/abcdef1234567/new.ps1#L2) <code>\[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidUsingCmdletAliases', '')\]</code>
  - [<code>new.py:2</code>](https://github.com/o/r/blob/abcdef1234567/new.py#L2) <code>#<!-- --> noqa: F401</code>
  - [<code>new.ts:2</code>](https://github.com/o/r/blob/abcdef1234567/src/new.ts#L2) <code>// biome-ignore lint/suspicious/noDebugger: TODO</code>

  Write the reason in three words or more, in a comment on the same line or directly above. An attribute can hold it in `Justification`.


### Details

<details><summary>6 findings from before this pull request</summary>

  - [<code>old.py:1</code>](https://github.com/o/r/blob/abcdef1234567/old.py#L1) \`os\` imported but unused <code>F401</code>
  - [<code>old.js:1</code>](https://github.com/o/r/blob/abcdef1234567/old.js#L1) Using == may be unsafe if you are relying on type coercion. <code>lint/suspicious/noDoubleEquals</code>
  - [<code>old.ps1:2</code>](https://github.com/o/r/blob/abcdef1234567/old.ps1#L2) 'gci' is an alias of 'Get-ChildItem'. Alias can introduce possible problems and make scripts hard to maintain. Please consider changing alias to its full content. <code>PSAvoidUsingCmdletAliases</code>
  - [<code>old.js:1</code>](https://github.com/o/r/blob/abcdef1234567/old.js#L1) Untidy file. Its formatter changes this line first.
  - [<code>old.ps1:1</code>](https://github.com/o/r/blob/abcdef1234567/old.ps1#L1) Untidy file. Its formatter changes this line first.
  - [<code>old.py:4</code>](https://github.com/o/r/blob/abcdef1234567/old.py#L4) Untidy file. Its formatter changes this line first.

</details>

<details><summary>What this check enforces</summary>

- A new error or warning from the compiler, inspection, or a linter fails the check. So does a tidy file that becomes untidy, a failed build, a tool that doesn't finish, or a project outside the solution.
- A suppression silences a rule, such as with `#pragma warning disable`, `NoWarn`, `noqa`, or `biome-ignore`. A new one needs a written reason.
- A file is untidy when its formatter would change it. That is `jb cleanupcode` for C#, Ruff for Python, Biome for JavaScript, and PSScriptAnalyzer for PowerShell. Each untidy file counts as one warning, so another formatting problem in it passes.
- The check runs the same rules on the base branch and on the pull request. A finding that is on both never blocks, even when its line moves. If you edit the code that a finding points at, the finding counts as new.
- Each badge shows the total for every file that the check read, then any change from the base branch. Suggestions never block.
- Inspection runs `jb inspectcode`. The rules are in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github).

</details>

<sub>Checked Python, JavaScript, PowerShell, comments at abcdef123 · [Workflow run](https://github.com/o/r/actions/runs/1)</sub>
