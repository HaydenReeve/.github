## ❌ Code quality fails: the base branch gave no result

[![base branch: no result](https://img.shields.io/badge/base%20branch-no%20result-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

### Results

> [!CAUTION]
> **Blocks merging.** The base branch's build didn't finish, so the check can't tell which findings are new. Run the job again, because a failed download can cause this. If it fails again, open the [workflow run](https://github.com/o/r/actions/runs/1) and read the output of the Check step from the top. The first error there says why.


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
