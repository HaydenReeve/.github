## ✅ Prose quality passes: 3 to consider

[![errors: 2 +2](https://img.shields.io/badge/errors-2%20%2B2-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![warnings: 0](https://img.shields.io/badge/warnings-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![suggestions: 0](https://img.shields.io/badge/suggestions-0-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

### Results

> [!NOTE]
> None of this blocks merging. Fix what you agree with, and leave the rest to the maintainer.

- **1 new finding**
  - [<code>page.md:3</code>](https://github.com/o/r/blob/abcdef1234567/page.md#L3) Use Australian spelling: 'colour' instead of 'color'. <code>House.Spelling</code>
- **1 finding in the title and the description**
  - The title: Use Australian spelling: 'colour' instead of 'color'. <code>House.Spelling</code>
- **1 new suppression without a reason**
  - [<code>page.md:5</code>](https://github.com/o/r/blob/abcdef1234567/page.md#L5) <code>&lt;!-- vale off --&gt;</code>

  Write the reason in three words or more, in a second comment on the same line or directly above.


### Details

<details><summary>What this check enforces</summary>

- A new error or warning in a Markdown file, an `eng.json` file, a manifest, a code comment, the title, or the description fails the check. So does a new suppression without a reason. Suggestions never block.
- The check runs the same rules on the base branch and on the pull request. A finding that is on both never blocks, even when its line moves. If you edit the text that a rule flags, the finding counts as new.
- To silence a wrong finding, put `<!-- vale Style.Rule = NO -->` above the text and `<!-- vale Style.Rule = YES -->` below it. Give the reason in three words or more, in a comment beside the first one. This doesn't work in the title or the description.
- After you edit the title or the description, the check runs again. It doesn't read either one in a pull request from Dependabot.
- In a pull request from a fork, findings don't block a person outside the team. They do when a commit or the description names an AI that helped, such as in a `Co-Authored-By` line, or when a bot opened it.
- Each badge shows the total for the repository, the title, and the description, then any change from the base branch.
- The rules are in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github#prose-rules). The repository's own `.vale.ini` can change them, or exempt files.

</details>

<sub>Checked the Markdown, `eng.json` files, code comments, title, and description at abcdef123 · [Workflow run](https://github.com/o/r/actions/runs/1)</sub>
