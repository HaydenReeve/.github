## ✅ Code quality passes: 19 fixed

[![errors: 0](https://img.shields.io/badge/errors-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![warnings: 0 −19](https://img.shields.io/badge/warnings-0%20%E2%88%9219-1a7f37?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![suggestions: 0 −19](https://img.shields.io/badge/suggestions-0%20%E2%88%9219-1a7f37?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

This pull request clears 19 findings. Nice work.

### Details

<details><summary>What this check enforces</summary>

- A new error or warning from the compiler or from inspection fails the check. So does a tidy file that becomes untidy, a failed build, a tool that doesn't finish, or a project outside the solution.
- A suppression silences a rule, such as with `#pragma warning disable` or `NoWarn`. A new one needs a written reason.
- A file is untidy when `jb cleanupcode` would change it. Each untidy file counts as one warning, so another formatting problem in it passes.
- The check runs the same rules on the base branch and on the pull request. A finding that is on both never blocks, even when its line moves. If you edit the code that a compiler or inspection finding points at, the finding counts as new.
- Each badge shows the total for the whole solution, then any change from the base branch. Suggestions never block.
- Inspection runs `jb inspectcode`. The rules are in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github).

</details>

<sub>Checked App.sln at abcdef123 · [Workflow run](https://github.com/o/r/actions/runs/1)</sub>
