# .github

This repository contains the shared checks and rules for `HaydenReeve` repositories. Each repository calls a check at a pinned version, and the check always uses the rules from here.

## Code quality

`actions/code-quality` checks C#, Python, JavaScript, TypeScript, and PowerShell, and the comments in those languages, Lua, and C++. It fails a pull request that introduces an error or a warning, and it never fails one for a finding that existed before.

These linters check the scripts, and most of them also have a formatter:

| Linter | Files | Settings |
| --- | --- | --- |
| [Ruff](https://docs.astral.sh/ruff/) | `.py` and `.pyi` | The default rules, with a line length of 120. Every finding is an error. The check leaves out `EXE001` and `EXE002`, because Git on Windows doesn't record that a file can run. |
| [complexipy](https://github.com/rohaquinlop/complexipy) | `.py` | [The complexity limit](#limits-on-complexity) |
| [Biome](https://biomejs.dev) | `.js`, `.mjs`, `.cjs`, `.ts`, `.mts`, `.cts`, `.jsx`, and `.tsx` | The recommended rules, and [the complexity limit](#limits-on-complexity). The formatter uses 2 spaces, single quotes, and a line width of 120. |
| [PSScriptAnalyzer](https://github.com/PowerShell/PSScriptAnalyzer) | `.ps1`, `.psm1`, and `.psd1` | The default rules without `PSAvoidUsingWriteHost`, because a script can print for a person, and without `PSUseBOMForUnicodeEncodedFile`, because PowerShell 7 reads UTF-8 without a mark. [The comment rule](#comments) too. |
| [ast-grep](https://ast-grep.github.io) | `.cs`, `.js`, `.mjs`, `.cjs`, `.ts`, `.mts`, `.cts`, `.jsx`, `.tsx`, `.py`, `.lua`, `.cpp`, and `.hpp` | [The comment rule](#comments) |

A linter runs only when a pull request changes one of its files, a workflow, or a file in `.github/actions/`. It then reads every file of its language. A script is untidy when its formatter would change it.

For C#, the check builds the solution, then runs two JetBrains tools: `jb inspectcode` finds code problems, and `jb cleanupcode` cleans up the code. It checks the pull request and the base branch in parallel. Both sides use the rules in `actions/code-quality/rules/`, so an update to the rules never blocks a pull request.

The tools don't read a project that the solution leaves out, and they don't report a rule that the code silences. The check fails for each project outside the solution, and for each new suppression without a written reason. A suppression is code that silences a rule, such as `#pragma warning disable`, `NoWarn`, `noqa`, or `biome-ignore`.

Write the reason in at least three words, in a comment on the same line or directly above, such as `# noqa: F401  # The game imports this name.` An attribute such as `SuppressMessage` can hold the reason in its `Justification`.

A `.cs` file is untidy when `jb cleanupcode` would change it. Each untidy file counts as one warning.

These C# rules block a new finding in every project that doesn't already silence them:

- A public member needs an XML comment, and `<inheritdoc/>` counts as one. Test projects are exempt, because xunit needs its tests public and their names say what they prove.
- .NET's security, reliability, and usage rules apply, such as the ones against MD5 and `throw new Exception`.
- A result or a value that nothing uses needs a discard, such as `_ = list.Remove(item);`. In a test project, an unused result passes, because many assertions return a value.
- An `async void` method must catch every exception and not throw it again, because one that escapes can stop the whole process.
- Initialisers that take values in order from one source, such as two calls to `reader.ReadInt32()`, need a safe order. Set the values in the constructor's body, or mark the type with `[NoReorder]`. Cleanup can otherwise swap them, and the code still compiles.
- Names, dead code, and layout follow the JetBrains settings.

| Result | Outcome |
| --- | --- |
| A new error or warning from the compiler, inspection, or a linter | Fails, even when the pull request fixes another one |
| A tidy file that becomes untidy, or a new file that is untidy | Fails, even when the pull request tidies another one |
| Another formatting problem in a file that was already untidy | Passes |
| A finding that is also on the base branch, even when its line moved to another file or its file has a new name | Passes |
| A new suggestion | Passes |
| A project that isn't in the solution, even an old one | Fails |
| A new suppression without a reason | Fails |
| A new suppression with a reason | Passes, and the comment lists it |
| A changed file in `.github/workflows/` or `.github/actions/` | Passes, and the comment names it |
| A build that fails, or a tool that doesn't finish | Fails |
| A base branch whose build doesn't finish, such as after a failed package download or a crash | Fails, and the comment asks you to run the job again |
| A base branch that doesn't compile, whose only solution files are in folders, or whose `global.json` no installed .NET SDK satisfies | Passes when nothing else in this table fails. The comment lists the C# findings, which don't block. |
| A base branch with no solution file | Every C# finding is new |
| A pull request that changes no .NET file, script, workflow, or file in `.github/actions/` | Passes, with no comment |

Each run posts one comment, and later runs update it. A pull request from a fork has its report in the job summary, because GitHub gives it a read-only token. A check that can't start fails and removes any older comment, and the job log says why.

### Limits on complexity

A function with many branches inside each other is hard to follow, so a new one over these limits blocks:

| Measure | Limit | Languages | Tool |
| --- | --- | --- | --- |
| Cognitive complexity, from [the paper by G. Ann Campbell](https://www.sonarsource.com/docs/CognitiveComplexity.pdf) | 15 | C#, JavaScript, TypeScript, and Python | `HR0002`, a rule in this repository, for C#. Biome and complexipy for the others. |
| Cyclomatic complexity | 25 | C# | [`CA1502`](https://learn.microsoft.com/dotnet/fundamentals/code-analysis/quality-rules/ca1502), a rule of .NET |

The first measure adds more for each level of nesting, and passes a long flat `switch`. The second one catches a `switch` statement of that kind. To fix a finding, use fewer levels, or move a part of the code into a function of its own. When neither makes the code clearer, silence the rule with a reason.

### Comments

A comment stays only when it would prevent a mistake, and then it belongs in the documentation of the code. So a new comment of any other kind blocks:

| Language | Documentation |
| --- | --- |
| C# and C++ | `///` or `/** */` |
| JavaScript and TypeScript | `/** */` |
| Python | A docstring |
| Lua | `---` |
| PowerShell | A comment block with `.SYNOPSIS` or `.DESCRIPTION` |

These comments pass too:

- a licence notice at the top of a file, with the comments below it
- an instruction to a tool, such as `// biome-ignore`, with the reason above it
- any comment in configuration, such as YAML, TOML, a `.psd1` file, or a script with a name such as `playwright.config.mjs`
- the description of a Windhawk mod

To keep another line, write `ast-grep-ignore` and the name of the rule above it, and the reason above that:

```js
// The page copies this line into its own script.
// ast-grep-ignore: documentation-comments-javascript
// This line runs in the page.
```

In PowerShell, use `SuppressMessageAttribute` with a `Justification`.

### Check your work before you push

GitHub runs `src/check.sh`, and you can run it too. Clone this repository beside your own, then run the command at the root of your own repository:

```sh
bash ../.github/src/check.sh
```

It reads your branch as the one commit that a squash merge would make, along with the files that you haven't committed. It leaves out a file that Git ignores. It compares that commit with the one where your branch left `origin/HEAD`, and leaves out old findings.

| Exit code | Meaning |
| --- | --- |
| 0 | Nothing new needs a fix |
| 3 | Something new does, such as a fault or a suppression without a reason |
| Any other | The check itself broke, such as after a failed download, or without the .NET SDK that the solution needs |

- It needs Git, [uv](https://docs.astral.sh/uv/), and `origin/HEAD`, which `git clone` sets. It also needs [Node.js](https://nodejs.org) for JavaScript, PowerShell 7 for PowerShell, and the .NET 10 SDK for a solution. On Windows, run it in Git Bash.
- It checks the first solution file at the root of the repository. To choose another one, set `SOLUTION` to its name. To leave out the .NET tools, set it to an empty value.
- It works in a temporary folder, and removes it at the end. Your own files stay as they are.
- Checks of one working copy take turns, and the same work gives the last result again.
- It never installs a Slay the Spire 2 mod into the game, because it clears `STS2_GAME_DIR`.

### Tidy a file

The comment gives one command for each language that has a newly untidy file. Run it at the root of the repository.

- The Python command needs [uv](https://docs.astral.sh/uv/), and downloads Ruff.
- The JavaScript command needs [Node.js](https://nodejs.org), and downloads Biome.
- The PowerShell command runs in PowerShell 7. It needs the linter's module, which `Install-Module PSScriptAnalyzer -RequiredVersion 1.25.0` installs. It stops at a file with mixed line endings, so give that file one kind first.
- The C# commands need the .NET 10 SDK and the three files that [Use it](#use-it) describes.

### Use it

Copy these files from [`sts2-ludicrous-speed`](https://github.com/HaydenReeve/sts2-ludicrous-speed).

- `.github/actions/code-quality/action.yml` calls the shared action and names its version. Set `solution` to the name of your solution file at the repository root, or remove it if the repository has no C#. GitHub's built-in token can't merge a change to a workflow file, so this separate file lets a Dependabot update merge itself.
- `.github/workflows/code_quality.yml` runs that action on each pull request.
- `.github/dependabot.yml` and `.github/workflows/merge_shared_updates.yml` update the version. After you merge these files, add `Code quality` to the repository's `required_checks` in `rulesets/repositories.json`, and [apply the rules](#apply-the-rules). That also turns on auto-merge, and GitHub then merges an update only after the check passes.

For C#, copy three files from `actions/code-quality/rules/` into your repository: `.editorconfig`, `Solution.sln.DotSettings` as `Example.sln.DotSettings`, and `dotnet-tools.json` as `.config/dotnet-tools.json`. Replace `Example.sln` with the name of your solution file. Rider and the cleanup commands in the comment read these copies. The check itself uses the shared files.

Commit each project's `packages.lock.json` if it has one. The build restores in locked mode, so an out-of-date lock file fails it.

The check turns on the .NET analysers and the XML comment rules itself. To see the same warnings in your own build, set `EnableNETAnalyzers` and `EnforceCodeStyleInBuild` to `true` in `Directory.Build.props`, and `GenerateDocumentationFile` to `true` in each project except the test projects.

### Limits

The check can miss some problems, and it can block a pull request that you expect to pass.

- On your computer, the check uses the rules and the tools of your own copy of this repository. It can give another result on GitHub, where your repository names the version.
- The check pairs findings by file, rule, and flagged text, and it ignores line numbers. The flagged text is the code that the tool points at. A pull request can fix one finding and add another with the same rule and text in the same file, or in a file that its code went to. The check reads that as a moved line and passes it.
- When a pull request edits the flagged text of an old finding, the finding counts as new.
- Git's own record of moved lines, `git blame -w -C`, names the files that a file's code came from, and an old finding there pairs too. Git doesn't see a move of fewer than 40 letters and digits. It names only one file when several contained the same code. In both cases, an old finding can count as new.
- A suppression that moves to another file counts as new, so it needs a reason there.
- The check reads a base branch as broken code when each build error comes from a mistake in the repository. Such an error is in a `.cs` file, or has a compiler, SDK, NuGet, or MSBuild code that reports a mistake of that kind. A base branch whose only solution files are in folders, or whose `global.json` no installed .NET SDK satisfies, also reads as broken code. Any other error counts as a build that didn't finish.
- Some mistakes give an error like that on every run, such as a package source that no longer exists. The base branch then blocks its own repair. To merge it, an owner removes the required check from the Main ruleset in the repository's settings, merges, then [applies the rules](#apply-the-rules) again.
- When a package source is down and NuGet reports only that a package doesn't exist, the base branch reads as broken code. New findings then pass, and the comment says that it couldn't compare them.
- The check ignores a repository's own `.editorconfig`, `.globalconfig`, `.DotSettings`, `CodeMetricsConfig.txt`, `ruff.toml`, `complexipy.toml`, `pyproject.toml`, `biome.json`, `package.json`, and `PSScriptAnalyzerSettings.psd1` files in every folder. For C#, it also turns off `TreatWarningsAsErrors` and `WarningsAsErrors`, so an old warning can't stop the build.
- It overrides `EnableNETAnalyzers`, `EnforceCodeStyleInBuild`, and `GenerateDocumentationFile`, whatever a project sets them to. It doesn't override `NoWarn`, `RunAnalyzers`, `AnalysisMode`, or `AnalysisLevel`. A new line that turns rules off with one of these needs a written reason. The rules stay off when that line is already on the base branch, and the comment doesn't list it.
- The rules that .NET turns off by default stay off, such as `CA2000` for an object that is never disposed.
- The check doesn't see an exception that escapes an `async void` method past a `catch` with a `when` filter, or from an `await` inside a `catch` or `finally`. It also misses one that a helper method or `ExceptionDispatchInfo` throws again, and any that escapes an `async` lambda on an event.
- The rule for initialisers that depend on their order is `HR0001`, and it goes by names. It knows methods such as `ReadInt32`, `Pop`, and `NextId`, and types whose name ends in a word such as `Reader`, `Stream`, or `Random`. It misses any other source, a call after `?.`, and a call inside a lambda that runs at once.
- `[NoReorder]` comes from the `JetBrains.Annotations` package, or from a class of that name in that namespace. It doesn't stop cleanup from turning a field into the property that returns it. For such a field, the check asks for the constructor's body even when the type has the mark.
- An old comment that a pull request rewords counts as new. Delete it, or move it into the documentation.
- The comment rule can't judge whether a documentation comment is useful, or read the words after an instruction to a tool. It doesn't read shell, CSS, or HTML, a C++ header that ends in `.h`, or a file that isn't in UTF-8.
- An old comment counts as new when its file changes from JavaScript to TypeScript.
- An old function over a complexity limit passes when it grows. It counts as new under a new name, and in JavaScript and TypeScript also with a new first line.
- These have no complexity limit: C# without a solution file, Lua, C++, PowerShell, the code of a script outside its functions, and a getter or setter in JavaScript or TypeScript.
- Arrow functions whose parameters end on a line of their own, `) => {`, look the same to the check. A new one over the limit can then pass in the place of an old one.
- `CA1502` doesn't count the arms of a `switch` expression.
- `HR0002` gives a feature of C# that the paper doesn't name the score in `tests/test_cognitive_complexity.py`. It also misses recursion through an interface or a base class.
- Rider and your own build don't show `HR0001` and `HR0002`, because only the check loads them. Rider's own hint for complexity can give a lower score.
- A project counts as a test project when `IsTestProject` or `IsTestingPlatformApplication` is `true`. `Microsoft.NET.Test.Sdk` sets the first and `Microsoft.Testing.Platform` the second. Any other project can set one to skip the rules for XML comments and unused results.
- A pull request can weaken its own check, because GitHub runs the pull request's version of the workflow. The comment names each changed file in `.github/workflows/` and `.github/actions/`, but a changed workflow can also stop the comment. Read those files in the diff before you merge.
- The check looks for suppressions in the added lines of scripts, and of `.cs`, `.csproj`, `.csproj.user`, `.props`, `.targets`, and `.rsp` files. It finds these:
  - in Python, `noqa`, `ruff: ignore`, `ruff: file-ignore`, `ruff: disable`, `fmt: off`, `fmt: skip`, `yapf: disable`, `isort: skip`, `isort: skip_file`, `isort: off`, and `complexipy: ignore`
  - in every language that ast-grep reads, `ast-grep-ignore`
  - in JavaScript, `biome-ignore`, `biome-ignore-all`, and `biome-ignore-start`
  - in PowerShell, `SuppressMessageAttribute`
  - in C#, `#pragma warning disable`, `#nullable disable`, `// ReSharper disable`, `// @formatter:off`, `<auto-generated>`, `SuppressMessage`, and `GeneratedCode`
  - in the other .NET files, `NoWarn`, `WarningsAsMessages`, `warnAsMessage`, `WarningLevel`, `CodeAnalysisRuleSet`, `NuGetAuditSuppress`, and a setting that turns off nullable checks, analysers, or the NuGet audit
- It misses other ways of silencing a rule, such as these:
  - a deleted `<Nullable>enable</Nullable>`
  - a rule added to a `NoWarn` list on a line of its own
  - a second suppression on one line
  - code inside `#if`
  - a file that a project excludes
  - a file with a generated name such as `A.g.cs`
- It also finds a suppression in a string, such as in a test of a linter. Build that string from two parts.
- The linters read every script that Git tracks, minified and vendored files too, except those in `node_modules`. Biome doesn't read a file larger than 1 MiB, and a pull request that adds one is blocked.
- A Python or JavaScript file with a syntax error has no other findings. A pull request that repairs the error can then be blocked by the faults that it uncovers.
- It doesn't notice when a pull request deletes the reason of an old suppression.
- It counts the words of a reason, and can't tell a good one from a bad one. The comment lists each reason for you to judge.
- A suppression that a pull request deletes and adds again in the same file passes, even when it moves to other code.
- It doesn't notice a project other than a `.csproj` outside the solution, or a project that the solution lists and its build configuration skips.
- A `global.json` file must allow the .NET 10 SDK, because an older one can't install the JetBrains tools.
- In a repository with several solutions, a pull request that renames the checked one compares it with the first solution on the base branch.

## Unit tests

`actions/unit-tests` fails a pull request unless all the repository's unit tests pass, and its comment names each test that failed.

| Result | Outcome |
| --- | --- |
| A failing test, even one that also fails on the base branch | Fails |
| A command that stops with an error, such as a build that fails | Fails, and the comment shows the end of the output |
| Tests that don't finish in 10 minutes | Fails, and the comment shows the end of the output |
| A run that doesn't find a test, or skips them all | Fails |
| An earlier step of the job that fails, such as a tool that doesn't install | Fails |
| A pull request that changes only Markdown outside a `tests` folder | Passes without running the tests, and has no comment |

Each run posts one comment, and later runs update it. A push to a branch always runs the tests. Its report is only in the job summary, and so is the report of a pull request from a fork.

### Write a test

In every repository, a test names something that a user would notice, and gives a real input against an expected outcome.

Aim for few, strong tests, and remove a test of mechanics once an outcome test covers it. Break the thing that a new test guards, and watch the test fail before you trust it.

A mechanical test reads the code's private state or its inner steps. It fails after a harmless rewrite, and it can pass while the user's outcome is wrong.

### Use it

Your workflow chooses the runner and installs the tools, and the shared action does the rest.

First, create `.github/actions/unit-tests/action.yml`, with the newest tag of this repository as the version and the command that runs your tests.

```yaml
name: Unit tests
description: Runs the shared check on this repository. The version appears only here.

runs:
  using: composite
  steps:
    - uses: HaydenReeve/.github/actions/unit-tests@<version>
      with:
        command: dotnet test
```

The command runs in Bash on both Linux and Windows. It can have several lines, and stops at the first one that fails.

Then copy [`.github/workflows/tests.yml`](.github/workflows/tests.yml) and fit it to your repository:

1. Remove `workflow_call` and its comment, unless your release calls this workflow. If it does, give the calling job the `pull-requests: write` permission.
2. Replace the steps between `Check out` and `Check` with the ones that install your tools. On Windows, `runs-on` is `windows-latest`.
3. End the `Check` step with `uses: ./.github/actions/unit-tests`, without a `with`.
4. If the setup is slow, raise `timeout-minutes`. The job needs time for the setup, 10 minutes of tests, and the comment.

Next, list `/.github/actions/unit-tests` under `directories` in `.github/dependabot.yml`. Dependabot then updates the version, as it does for the other checks in [`sts2-ludicrous-speed`](https://github.com/HaydenReeve/sts2-ludicrous-speed). Last, after you merge the workflow, require the `Unit tests` check. In this repository, add it to your repository's `required_checks` in `rulesets/repositories.json`, then [apply the rules](#apply-the-rules).

### Limits

The check can judge only the tests that your command runs and the output that it prints.

- The check counts passing tests in the output of `unittest`, `dotnet test`, `vale test`, and Playwright. It also reads a tool that prints `pass <name>` or `FAIL <name>` for each test, where the name is one word. Any other tool's run fails until `src/unit_tests.py` can read it.
- The command must fail when a test fails. If it doesn't, the check blocks only when it can read the failing test's name in the output.
- When GitHub cancels the job, or the `Check out` step fails, the comment from the last run stays. The merge is still blocked.
- The comment shows the end of the output to everyone who can read the repository. GitHub hides a secret in the job log and not in a comment, so don't give the tests a secret.
- A pull request can delete or skip a test, or change the command. The diff shows it to the reviewer.
- A test that reads Markdown outside a `tests` folder doesn't run for a pull request that changes only that Markdown.

## Leak guard

`actions/leak-guard` fails a pull request that contains a leak: a user profile path, a drive path, an email address, or a credential.

An email address that contains `noreply` passes, and so does the GitHub support address that Dependabot signs with.

The check runs `.githooks/leakguard.ps1`, the same script as the [local hooks](.githooks/README.md). The hooks stop a leak before it leaves your machine. The check catches one from a clone where the hooks didn't run.

You don't need a copy of the guard in your repository. The check brings its own script, and the [hooks run from one shared clone](.githooks/README.md#setup).

It reads every commit of the pull request with its message and the names of its new files, then the pull request's title and description. GitHub keeps every pushed commit, so a leak that a later commit deletes still fails. The pull request passes after you rewrite the branch without the leak.

| Result | Outcome |
| --- | --- |
| A leak in a file, a file or folder name, a commit message, the title, or the description | Fails |
| A credential with a `gitleaks:allow` comment, or beside a `.gitleaks.toml` or `.gitleaksignore` file | Fails |
| A leak that a later commit deletes | Fails |
| A leak in a commit that is already on the base branch | Passes, and the comment lists it |
| A leak that Dependabot wrote in its own pull request | Passes, and the comment lists it |
| A leak that anyone else commits to a Dependabot branch | Fails |
| A scan that doesn't finish | Fails |

Each run posts one comment, and later runs update it. A pull request from a fork has its report only in the job summary. The comment names the rule and the place of each leak, never the text that matched, and explains how to purge it. A file whose name contains a leak appears as its number in the commit.

A rule can match text that isn't a leak, such as the SSH address of a Git remote, or a web route with a user's name. Reword the text.

If gitleaks matches text that isn't a secret, you can instead add an allowlist entry to [`.githooks/gitleaks.toml`](.githooks/gitleaks.toml). A repository's check reads the entry once it calls a version that has it. Your hooks read it once your shared clone is at that version.

### Use it

Create `.github/actions/leak-guard/action.yml`, with the newest tag of this repository as the version.

```yaml
name: Leak guard
description: Runs the shared check on this repository. The version appears only here.

runs:
  using: composite
  steps:
    - uses: HaydenReeve/.github/actions/leak-guard@<version>
```

Copy [`.github/workflows/leak_guard.yml`](.github/workflows/leak_guard.yml) and change its last line to `uses: ./.github/actions/leak-guard`. After you merge it, add the repository and its other `required_checks` to `rulesets/repositories.json`, and [apply the rules](#apply-the-rules). They require `Leak guard` in every repository that the file lists.

### Limits

A leak can still get past the check, so read the diff as well.

- A pass after a rewrite doesn't mean that the leak is gone. GitHub keeps the old commits, and its support team removes only sensitive data that you can't revoke.
- The check doesn't know any private name, because a public check can't hold the list of them. Only the local hooks apply the `identity` and `denylist` rules.
- It doesn't read a commit's author name or email address, the name of the branch, or a file that Git calls binary. Git calls a UTF-16 file binary.
- In a file's name, it finds a user profile path only at the root of the repository, such as `home/<user>/notes.txt`. The same folders deeper in the repository can pass.
- It doesn't read issues, comments, reviews, or release notes.
- The credential rule skips files that `gitleaks` expects to be safe, such as an SVG image, an npm lock file, or any file with `gitleaks.toml` in its path, including the shared one. The other rules read them. A match that looks like a placeholder to `gitleaks` passes, such as an AWS key that ends in `EXAMPLE`.
- Some types of credential pass when they touch other text. In a file's name, a commit message, the title, or the description, a `-`, `_`, `~`, `+`, or `=` beside the key can hide it, as in `<key>-old.txt`. Any other punctuation that joins a key to other text can hide one that contains dots or slashes itself, as in `<SendGrid key>.txt`. Inside a file, most punctuation can hide a key. When a file's name passes this way, a leak inside that file makes the comment and the job log show the name.
- The check recognises Dependabot's commits by their author and committer addresses. Anyone who can push to a Dependabot branch can fake those.
- A pull request can change the workflow that runs the check, or the version it calls. A pull request to this repository can also change the guard itself. The diff shows it to the reviewer.
- A second run of an old job reads the title and the description from the time of that job.

## Repository rules

`rulesets/` holds the rules for every repository, and one command shows which repositories differ from them.

```sh
python src/rulesets.py
```

It needs Python 3.11 or later, and the [GitHub CLI](https://cli.github.com) with an admin's login. It only reads, and it exits with an error when a repository differs. It finds the repositories on GitHub and skips forks.

- `rulesets/rules.json` holds the rulesets, the merge settings, and the security settings. The main branch requires the `Leak guard` check everywhere. In a branch name, `{owner}` stands for the owner's handle in lowercase.
- `rulesets/repositories.json` lists each public repository with the other checks it requires. A repository can also ask for these:
  - `"release_branches": true` protects `release/*` branches with the rules of the main branch.
  - `"tested_tags": ["Unit tests"]` adds the Tested Tags ruleset. It tells GitHub to refuse a version tag until the checks in this list pass on its commit. List only checks that run on pushes to `main`, or GitHub refuses every version tag there. `Prose quality` and `Leak guard` run only on pull requests. `.github` uses it, because the other repositories take its version tags straight away.
  - `"bare_version_tags": true` makes that repository's version tags `1.2.3` in place of `v1.2.3`. Use it only where a host needs the tag to equal the version, as Obsidian's plugin directory does. The repository's older tags with a `v` then have no protection.

### Apply the rules

Name one repository to change only that one, or none to change every one that differs.

```sh
python src/rulesets.py --apply sts2-ludicrous-speed
```

The command prints each difference, fixes what it can, then reads the repository again and reports what still differs. It names each change that failed.

- It doesn't change a public repository until `repositories.json` lists it.
- It keeps a required check that the rules here don't list, and the repository still counts as different. To stop requiring the check, name the repository and add `--remove-check "Docs lint"`.
- Merge the workflow that runs a new check before you list the check. A required check that never runs blocks every pull request.

### Limits

The rules can't stop everything, and the command reports only what it reads.

- The report has one line for a private repository. GitHub's free plan gives it no rulesets and no automatic merge, so a check can comment there but can't block. After you make a private repository public, add it to `repositories.json` and apply the rules.
- A pull request runs its own copy of the workflows. It can edit the job behind a required check so that the job always passes, and only the diff shows it.
- The command doesn't read workflows. A new test job can't block a pull request until you list its check in `repositories.json` and apply the rules.
- An admin can still change a ruleset or turn it off. The report shows that only when somebody runs it.
- GitHub accepts a tag such as `v1.2.3.4`, because its patterns can't match a version exactly.
- Without Tested Tags, a version tag can go on a commit whose tests fail.
- Tested Tags reads the results on the commit, and doesn't check that the commit is on `main`.
- The command reports a ruleset that `rules.json` doesn't have, and never deletes it.
- It checks the settings in `rules.json` and no others.

## Prose quality

`actions/prose-quality` fails a pull request that adds text which breaks the [prose rules](#prose-rules). Text that was already there blocks only when you edit the flagged part, move it to another file, or remove a marker that hid it.

It reads every Markdown file, every `eng.json` file, the public text in a `manifest.json`, `plugin.json`, or `workshop.json` file, the comments in code, and the pull request's title and description. The rules come from `vale/House` at the version your repository calls. Both the base branch and the pull request are read with the same rules, so an update to the rules never blocks a pull request.

| Result | Outcome |
| --- | --- |
| A new error or warning in a Markdown file, an `eng.json` file, a manifest, or a code comment | Fails, even when the pull request fixes another one |
| An error or a warning in the title or the description | Fails, and the check runs again when you edit them |
| The footer that a Claude cloud session adds to the owner's description | Deleted from the description before the check reads it |
| A finding that is also on the base branch, even when its line moved or its file has a new name | Passes |
| A new suggestion | Passes |
| A new suppression without a reason | Fails |
| A new suppression with a reason | Passes, and the comment lists it |
| A new error or warning in text that a suppression covers, even an old suppression | Passes, and the comment lists it |
| A new or changed file that Vale fails to read, such as one with invalid YAML front matter, or a JSON file with a byte order mark | Fails, and the comment names the file |
| A change to `.vale.ini` or to the files that run this check | Passes, and the comment names each file |
| Anything above that fails, in a pull request from a person outside the team | Passes, and the report lists it as advice |
| The same, when the pull request names an AI as its author or helper | Fails |
| The title and the description of a pull request from Dependabot | Not read |
| A download that fails, or a missing rule package | Fails, and the comment asks you to run the job again |

A pull request that changes a Markdown file gets one comment, and later runs update it. When only code changes, the comment appears only if there is something to fix or to read. The report of a pull request from a fork is only in the job summary.

### Advise people outside the team

The check blocks the team and pull requests that an AI helped with, and only advises everyone else, because the rules are mainly for AI.

A person is outside the team when their pull request comes from a fork and they aren't the owner, a member, or a collaborator. The check still blocks when a bot opened the pull request, or when an AI appears in one of these places:

- The author or the committer of a commit, such as `Claude <noreply@anthropic.com>` or `devin-ai-integration[bot]`.
- A line in a commit message or the description, such as `Co-Authored-By: Copilot <…>`, or `Assisted-by: Claude`, or a footer that says which tool generated the text. A plain sentence counts too, such as `I used AI for the tests` or `Written with the help of Claude`.
- A link to a Codex task or a Claude Code session.

The check knows Aider, Amp, ChatGPT, Claude, Codex, Copilot, Cursor, Devin, Gemini, Jules, and OpenCode. Dependabot isn't an AI. The job log quotes the text that named one.

### Exempt text that must not change

You can exempt whole files, a passage in one, or a sentence.

For whole files, such as a folder of quotes or a licence notice, add a section to the `.vale.ini` at the root of your repository. [Change a rule](#change-a-rule) shows how. The check reads the sections, and ignores the lines above the first one.

To exempt a sentence that you quote word for word, write `[sic]` after it. Each `[sic]` covers the one sentence before it, and the check reads the next one as usual. This works in Markdown, in a comment in code, in a title, and in a description. The comment on the pull request lists what it hides in a file.

```markdown
The button says "Pick a color." [sic] It opens the colour picker.
```

To exempt a passage, put it between two comments, and give the reason in three words or more. The reason goes in a second comment on the same line, or directly above.

```markdown
<!-- vale off --> <!-- Quoted from the release notes. -->

The behavior of the color picker is new.

<!-- vale on -->
```

`<!-- vale House.Spelling = NO -->` switches off one rule, and `<!-- vale House.Spelling = YES -->` switches it on again. In code, write the same comments inside a code comment. They do nothing in a title or a description.

For an `eng.json` file, switch the rule off in `.vale.ini`, as [Change a rule](#change-a-rule) shows. A comment there would ship in the text.

### Use it

Create `.github/actions/prose-quality/action.yml`, with the newest tag of this repository as the version. GitHub's built-in token can't merge a change to a workflow file, so this separate file lets a Dependabot update merge itself.

```yaml
name: Prose quality
description: Runs the shared check on this repository. The version appears only here.

runs:
  using: composite
  steps:
    - uses: HaydenReeve/.github/actions/prose-quality@<version>
```

Copy [`.github/workflows/prose_quality.yml`](.github/workflows/prose_quality.yml) and change its last line to `uses: ./.github/actions/prose-quality`. In `.github/dependabot.yml`, add `/.github/actions/prose-quality` to the `directories` list. If the repository has no `dependabot.yml`, first set up the update files and auto-merge as [Code quality](#code-quality) describes. After you merge the workflow, add `Prose quality` to the repository's `required_checks` in `rulesets/repositories.json`, and [apply the rules](#apply-the-rules).

### Comment on issues

The same action comments on an issue when its title or description breaks a rule, and lists what to fix. Each edit updates that one comment, or removes it once the text is clean.

| Issue | Outcome |
| --- | --- |
| An error or a warning in the title or the description | One comment, and the run still passes |
| Only suggestions, or nothing to fix | No comment |
| The footer that a Claude cloud session adds to the owner's issue | Deleted from the issue before the check reads it |
| An issue from anyone but the owner, a member, or a collaborator | Not read |
| A download that fails | The run fails and removes any older comment, because the text may have changed since |

The check reads only the issues that the repository's own people open, including through an agent that uses their account. The prose rules are for all the text that these repositories publish, so leaving out a stranger's report is a choice, made to welcome the report. The check doesn't read an issue that a bot opens under its own name either.

Put a quote or a pasted log that must keep its wording in a code block, which the check doesn't read.

To use it, first set up the action file as [Use it](#use-it-3) describes. Then copy [`.github/workflows/issue_prose.yml`](.github/workflows/issue_prose.yml) and change its last line to `uses: ./.github/actions/prose-quality`. The workflow runs once it's on the default branch.

### Limits

Some text that breaks a rule can still pass, and some old text can block.

- The check pairs findings by file, rule, and flagged text, and it ignores line numbers. A pull request can fix one finding and add another with the same rule and text in the same file, and the check then passes it. A rule about long sentences flags only the first word, so a swap of two long sentences that both start with "The" passes.
- When a pull request edits the flagged text of an old finding, the finding counts as new. So does a finding that moves to another file, unless Git reads the move as a rename of the whole file.
- It reads comments and JSON only in the files that [Prose rules](#prose-rules) names. It doesn't read the values in a YAML or TOML file, commit messages, or replies to an issue or a pull request.
- In PowerShell and shell files, it reads only a comment that starts its line, and a `#` comment needs a space after the `#`. It can take a line inside a text for a comment. In a shell file, `<<` can hide the comments after it, up to the next line of one word.
- It reads commented-out code as prose, so `# uses: actions/upload-artifact@v4` breaks the spelling rule. Delete the code, or put it in backticks.
- `House.AttributionFooter` reads the whole file, so it also finds a footer in a YAML value or in code.
- `House.NegativePolarity` looks for a few forms of send, collect, upload, share, and transmit, and for forms such as `is not stored`, and can't tell what their subject is. It flags `the thread does not share memory`, and a condition such as `if the data is not sent, retry`. It passes `we collect no data`, `your data was not sent`, and `your saves are never edited`. It doesn't read code comments.
- A `vale` marker in any string of an `eng.json` file can silence the whole file. A marker that writes its `<!--`, or the space after it, as an escape such as `\u003c` hides findings, and the comment says nothing.
- Text that a pull request adds to a file that `.vale.ini` already exempts passes, and the comment doesn't list it.
- The check finds an AI only by what the AI or its user writes, commit messages included. An AI that signs nothing passes as a person. `Written by Claude Dupont` counts as an AI in a sentence, and as a person in a line with an email address. A commit that the team adds to a stranger's branch counts too, and GitHub lists only the first 250 commits.
- A check that can't finish fails for everyone.
- When a pull request mends front matter or an `eng.json` that Vale couldn't read, an old fault inside it counts as new.
- A sentence starts after a full stop, a question mark, or an exclamation mark, so `e.g.` also starts one. So does a line that begins with a number, a list marker, or a `>`. `[sic]` then exempts only what comes after it, and it exempts nothing longer than 400 characters or in front matter. A rule that reads the whole file, such as `House.AttributionFooter`, ignores `[sic]`.
- It counts the words of a reason, and can't tell a good one from a bad one. The comment lists each reason for you to judge.
- A suppression needs a reason even where Vale ignores it, such as inside a block of example code or a string. Backticks mark an example, which needs none.
- The check deletes a cloud session's footer only from the end of text that the repository's owner posted, and never from a comment. If GitHub refuses the edit, the footer counts as an error.
- An edit that you save while the check deletes a footer can be overwritten. GitHub's edit history keeps your version.
- A pull request can change the workflow that runs the check, or the version it calls. The comment names a change to those files, but a changed workflow can also stop the comment.

## Prose rules

`vale/House` is a [Vale](https://vale.sh) package that checks Markdown, code comments, and English interface text.

It reads comments in `.bash`, `.cpp`, `.cs`, `.css`, `.h`, `.js`, `.lua`, `.mjs`, `.ps1`, `.psm1`, `.py`, `.sh`, `.toml`, `.ts`, `.tsx`, `.yaml`, and `.yml` files. Its own `House` style checks Australian spelling, banned words, vague verbs, clauses such as "nobody asked for", slashes, em dashes, and footers that say Claude wrote the text.

In Markdown and `eng.json`, the `House` style also flags some promises about data that are worded as what doesn't happen, such as `your files are never sent`.

A file named `eng.json` stores the English text of a mod. The package checks each string in that file with the `House` style alone. In a file named `manifest.json`, `plugin.json`, or `workshop.json`, it checks each `title`, `description`, and `changeNote` the same way. Other JSON files stay unread.

The package also switches on rules from 12 public packages, and runs [Plainsong](https://github.com/HaydenReeve/vale-plainsong) on Markdown.

It flags a link to a Claude Code session, except on a line that starts with `Claude-Session:`. The Prose quality check drops that exception for a title or a description, because attribution belongs in commit messages.

| Level | What to do |
| --- | --- |
| Error | Fix it |
| Warning | Fix it before you ask for a review |
| Suggestion | Weigh it, and leave the text when it reads better as it is |

### Use it

Each repository needs Vale 3.33.1 or later and a short `.vale.ini`.

Older versions apply the public packages last, so they override these rules.

1. Add this `.vale.ini` to the root of your repository:

   ```ini
   StylesPath = .vale/styles
   Packages = https://github.com/HaydenReeve/.github/releases/latest/download/House.zip
   ```

2. Add `.vale/` to `.gitignore`.
3. Run `vale sync`, then `vale .`.

### Change a rule

Settings in your `.vale.ini` apply after the package's own. The [Prose quality](#prose-quality) check reads them too.

Start a Markdown section with `[**/*.md]`, because this package overrides many settings in a plain `[*.md]` section. For example, these lines switch off one rule in Markdown, and every rule in a folder of quoted text:

```ini
[**/*.md]
Microsoft.Adverbs = NO

[quotes/**]
BasedOnStyles =
```

In an `eng.json` file, switch off a rule under `[**/eng.json]`:

```ini
[**/eng.json]
House.NegativePolarity = NO
```

Put an identifier in backticks to exempt it, such as `` `color` ``. That works in Markdown and in code comments. It doesn't work inside a tag such as `<summary>`. In a C# comment, use `<c>color</c>`.

## Development

Write each test as [Write a test](#write-a-test) describes.

Run the tests from the repository root, in Git Bash on Windows. They need Git 2.41 or later, [gitleaks](https://github.com/gitleaks/gitleaks), [jq](https://jqlang.org), PowerShell 7, [uv](https://docs.astral.sh/uv/), Node.js, and the .NET 10 SDK. A missing tool fails a test.

```sh
uv run python -m unittest discover -s tests
```

Dependabot updates Ruff and Biome in `pyproject.toml`, `package.json`, and their lock files, which hold the fingerprint of each download. It doesn't update PSScriptAnalyzer. Change that version in `src/checks.py` and in this README, and its fingerprint in `src/linters.py`.

`test_real_tools.py` takes a few minutes, because it builds a small solution and runs the JetBrains tools on it. For a quick run while you work, add `-p test_checks.py`.

`test_prose.py` and the `House` tests need Vale 3.33.1 or later, and `test_prose.py` also needs the [GitHub CLI](https://cli.github.com). The `House` tests install the package with `vale sync`, then run it on short samples.

```sh
cd vale/tests
vale sync
vale test styles/House config.test.yml
```

A version tag such as `v1.2.3` publishes `House.zip` only after the unit tests and the `House` tests pass on its commit. A pre-release tag publishes nothing. No one can bypass the rule against moving or deleting a version tag, so fix a bad release by publishing the next version. Other repositories receive the tag itself, so read the Limits under [Repository rules](#repository-rules) before you tag.

The repository's leak guard blocks commits and pushes that contain personal or machine-specific data. See the [hooks README](.githooks/README.md) to set it up once in each clone.

## Layout

These folders contain the shared checks, the rules they apply, and the tests.

- `actions/code-quality/` holds the action, the script that runs the .NET tools, and the .NET rules. Repositories call the action by this path, so it stays here.
- `actions/unit-tests/` holds the action that runs a repository's unit tests.
- `actions/leak-guard/` holds the action that runs the leak guard on a pull request.
- `actions/prose-quality/` holds the action that runs Vale on a pull request or an issue.
- `rulesets/` holds the rules for every repository, and `src/rulesets.py` reports and applies them.
- `src/` also holds a Python module for each check, which applies its gate and writes its comment. `src/check.sh` runs the code quality check, and `src/linters.py` runs its linters.
- `tests/` holds the tests of the checks. `tests/comments/` holds the comments they expect, and `tests/recorded/` holds real output from the .NET tools.
- `vale/House/` holds the Vale package. Its folder and the released zip are both named `House`.
- `vale/tests/` holds the tests of the package.
- `.githooks/` holds the leak guard's script, its credential rules, and the git hooks.
- `.github/` also holds the contributing guide, the security policy, the issue forms, and the pull request template. GitHub uses them in each `HaydenReeve` repository that doesn't have its own.
- `.github/workflows/` holds the test workflows, the code quality, leak guard, prose quality, and issue prose workflows, and the release. A ruleset requires the `Unit tests` job by that name.

## Licence

This repository uses the GNU Affero General Public License, version 3 only (`AGPL-3.0-only`). See [LICENSE](LICENSE).

Running a check on your repository does not change its licence. Each file you copy from here or from `sts2-ludicrous-speed` keeps the licence of the repository it came from.
