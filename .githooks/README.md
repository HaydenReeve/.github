# Leak guard

These hooks block commits and pushes that contain personal or machine-specific data.

`pre-commit` scans the staged diff and the names of new files. `pre-push` scans every pushed commit, its message, and the name of the pushed branch, catching commits made with `git commit --no-verify`. It also blocks a tag that points straight at a file or a folder.

Each finding prints only its rule and location:

| Location | Where the leak is |
| --- | --- |
| `docs/setup.md:12` | Line 12 of a staged file. A push puts the commit first, as in `1a2b3c4:docs/setup.md:12`. |
| `file name:2` | The name of the second changed file, or of a folder in its path |
| `file 2:12` | Line 12 of the second changed file, whose own name contains a leak |
| `1a2b3c4:message:3` | Line 3 of the commit's message |
| `1a2b3c4:branch name:1` | The name of the first pushed branch or tag |

To find a numbered file, count down the list that `git diff --cached --name-only` prints for a commit, or `git show --remerge-diff --format= --name-only <commit>` for a push. For a merge of three or more branches, use `--first-parent` in place of `--remerge-diff`.

| Rule | Blocks |
| --- | --- |
| `profile-path` | User profile paths on Windows, macOS, and Linux, and a file inside `home/<user>/` or `Users/<user>/` at the root of the repository |
| `drive-path` | Any drive-rooted path |
| `email` | Email addresses, except `noreply` addresses and the GitHub support address that Dependabot signs with. Names such as `icon@2x.png` and `lodash@4.17.21.patch` pass. |
| `identity` | The current username, computer name, git `user.email`, git `user.name`, and each word in `user.name`, each at least three characters long, in any case |
| `denylist` | Terms from your private denylist file, in any case |
| `credential` | Secrets, through [gitleaks](https://github.com/gitleaks/gitleaks) and the rules in `gitleaks.toml`, and new content inside a private key |

A `gitleaks:allow` comment, a `.gitleaks.toml` file, or a `.gitleaksignore` file can't silence the credential rule. Git's own settings and attributes can't hide a leak either, because the guard scans in an empty repository that reads none of them.

When a match isn't a leak, reword the text. If gitleaks matches text that isn't a secret, you can instead add an allowlist entry to `gitleaks.toml` in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github/blob/main/.githooks/gitleaks.toml). Your clone of the guard then needs a version with that entry.

An entry can't clear a line below the first line of a private key. Where that first line is only a quote, quote the key's last line below it.

These leaks still pass:

- The hooks don't read a commit's author, the message of a tag, or a file that Git calls binary, such as an image or a UTF-16 file.
- In a file's name, they find a profile path only at the root of the repository, so `backup/home/<user>/` can pass.
- `gitleaks` skips files that it expects to be safe, such as an SVG image, an npm lock file, or any file with `gitleaks.toml` in its path.
- A match that looks like a placeholder to `gitleaks` passes, such as an AWS key that ends in `EXAMPLE`.
- Some types of credential pass when they touch other text. In a file's name, a branch name, or a commit message, a `-`, `_`, `~`, `+`, or `=` beside the key can hide it, as in `<key>-old.txt`. Any other punctuation that joins a key to other text can hide one that contains dots or slashes itself, as in `<SendGrid key>.txt`. Inside a file, most punctuation can hide a key. When a file's name passes this way, a finding inside that file prints the name.

## Setup

The hooks run from one clone of [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github) that all your repositories share, so none of them holds a copy.

The guard needs PowerShell 7 (`pwsh`), Git 2.41 or later, and `gitleaks` on `PATH`. While `gitleaks` or the denylist is missing, it blocks every commit and push.

In a partial clone, the guard also blocks a commit or a push that needs a file which Git hasn't fetched.

Clone a version tag of this repository into a folder outside your own work. To move to a newer version, clone it into another folder and point Git there.

```sh
git clone --branch <version> https://github.com/HaydenReeve/.github.git <folder>
```

Then run these once in each clone that the guard covers, with the full path of `<folder>`. An empty denylist file will do until you have a term to add.

```sh
git config core.hooksPath <folder>/.githooks
git config --local leakguard.denylist <path>
```

To check the setup, stage a made-up user profile path and commit it. The commit must fail, and you can then remove the line. A clone that an earlier setup pointed at `.githooks` doesn't run the guard once the repository's copy is gone, so set its path again.

The denylist file contains one term per line. The guard skips blank lines and lines starting with `#`.

You can also point `leakguard.allowlist` at a file of strings that may be public, such as your handle. It uses the same format as the denylist.

```sh
git config --local leakguard.allowlist <path>
```

The guard removes each allowed string, in any letter case, from a line before testing it against `identity` and `denylist`. The same term elsewhere on the line still blocks. The other rules still test the allowed string.

If `leakguard.allowlist` points to a missing file, the guard blocks every commit and push.

To cover every repository that doesn't set its own `core.hooksPath`, set the same keys with `git config --global`. Git then ignores the hooks in each clone's `.git/hooks/` folder.

Without this setup, as in most cloud sessions and a stranger's clone, the `Leak guard` check on the pull request is the only cover. It runs after the push, and it doesn't apply the `identity` or `denylist` rule.

## A repository with hooks of its own

Git reads hooks from one folder, so a repository with its own hooks has to call the guard from them.

Set `core.hooksPath` to the guard's folder with `git config --global`, and run `git config core.hooksPath .githooks` in each clone of that repository. Commit a `pre-commit` and a `pre-push` that start like this `pre-push`, and add them with `git add --chmod=+x`, because Linux and macOS skip a hook that isn't executable:

```sh
#!/usr/bin/env sh
shared=$(git config --type=path --show-scope --get-all core.hooksPath | awk -F '\t' '$1 == "global" { path = $2 } END { print path }')
if [ -x "$shared/pre-push" ] && [ ! "$shared" -ef .githooks ]; then
    "$shared/pre-push" "$@" || exit 1
else
    echo "leak guard: not run, no shared pre-push hook" >&2
fi
```

The repository's own check follows those lines. In `pre-commit`, write `pre-commit` in place of `pre-push`. The `shared=` line reads the global folder, which the clone's own setting hides, and the `.githooks` test keeps a hook from calling itself. A branch without the `.githooks/` folder doesn't run any hook.

The guard reads all the input of `pre-push`, so a hook that needs that input saves it first and gives it to the guard and to its own check.
