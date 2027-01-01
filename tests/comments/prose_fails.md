## ❌ Prose quality fails: 10 to fix

[![errors: 4 +4](https://img.shields.io/badge/errors-4%20%2B4-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![warnings: 6 +6](https://img.shields.io/badge/warnings-6%20%2B6-cf222e?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1) [![suggestions: 2 +2](https://img.shields.io/badge/suggestions-2%20%2B2-6e7781?labelColor=30363d&style=flat)](https://github.com/o/r/actions/runs/1)

### Results

> [!CAUTION]
> **Blocks merging.** Fix every item marked ❌ to merge.

- ❌ **7 new findings**
  - [<code>hidden.md:1</code>](https://github.com/o/r/blob/abcdef1234567/.github/hidden.md#L1) Cut 'leverage', or replace it with the plain word. <code>House.BannedWords</code>
  - [<code>hidden.md:1</code>](https://github.com/o/r/blob/abcdef1234567/.github/hidden.md#L1) AI vocabulary (verb form): 'leverage'. Replace with a direct verb. <code>ai-tells.OverusedVocabularyVerbs</code>
  - [<code>a.cs:1</code>](https://github.com/o/r/blob/abcdef1234567/a.cs#L1) Use Australian spelling: 'colour' instead of 'color'. <code>House.Spelling</code>
  - [<code>a.js:1</code>](https://github.com/o/r/blob/abcdef1234567/a.js#L1) Cut 'leverage', or replace it with the plain word. <code>House.BannedWords</code>
  - [<code>a.js:1</code>](https://github.com/o/r/blob/abcdef1234567/a.js#L1) AI vocabulary (verb form): 'leverage'. Replace with a direct verb. <code>ai-tells.OverusedVocabularyVerbs</code>
  - [<code>a.py:1</code>](https://github.com/o/r/blob/abcdef1234567/a.py#L1) Use Australian spelling: 'colour' instead of 'color'. <code>House.Spelling</code>
  - [<code>page.md:3</code>](https://github.com/o/r/blob/abcdef1234567/page.md#L3) Use Australian spelling: 'colour' instead of 'color'. <code>House.Spelling</code>
- ❌ **3 findings in the title and the description**
  - The title: Use Australian spelling: 'colour' instead of 'color'. <code>House.Spelling</code>
  - Line 3 of the description: Cut 'leverage', or replace it with the plain word. <code>House.BannedWords</code>
  - Line 3 of the description: AI vocabulary (verb form): 'leverage'. Replace with a direct verb. <code>ai-tells.OverusedVocabularyVerbs</code>

### Details

<details><summary>2 new suggestions</summary>

  - [<code>page.md:5</code>](https://github.com/o/r/blob/abcdef1234567/page.md#L5) Does 'carry' name a literal action? If not, use the verb for the action. <code>House.PlaceholderVerbs</code>
  - Line 5 of the description: Does 'carry' name a literal action? If not, use the verb for the action. <code>House.PlaceholderVerbs</code>

</details>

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
