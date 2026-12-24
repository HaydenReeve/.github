# Leak guard

These hooks block commits and pushes that contain personal or machine-specific data. `pre-commit` scans the staged diff and the names of new files. `pre-push` scans every pushed commit, its message, and the name of the pushed branch, catching commits made with `git commit --no-verify`.

Each finding prints only its rule and location:

| Location | Where the leak is |
| --- | --- |
| `docs/setup.md:12` | Line 12 of a staged file. A push puts the commit first, as in `1a2b3c4:docs/setup.md:12`. |
| `file name:2` | The name of the second changed file, or of a folder in its path |
| `file 2:12` | Line 12 of the second changed file, whose own name contains a leak |
| `1a2b3c4:message:3` | Line 3 of the commit's message |
| `1a2b3c4:branch name:1` | The name of the first pushed branch or tag |

To find a numbered file, count down the list that `git diff --cached --name-only` prints for a commit, or `git show --remerge-diff --format= --name-only <commit>` for a push.

| Rule | Blocks |
| --- | --- |
| `profile-path` | User profile paths on Windows, macOS, and Linux |
| `drive-path` | Any drive-rooted path |
| `email` | Email addresses, except `noreply` addresses and the GitHub support address that Dependabot signs with |
| `identity` | The current username, computer name, git `user.email`, git `user.name`, and each word in `user.name`, each at least three characters long, in any case |
| `denylist` | Terms from your private denylist file, in any case |
| `credential` | Secrets, through [gitleaks](https://github.com/gitleaks/gitleaks) and the rules in `gitleaks.toml` |

The credential rule ignores `gitleaks:allow` comments, and `.gitleaks.toml` and `.gitleaksignore` files. When a match isn't a leak, reword the text. For a false credential, you can instead add an allowlist entry to `gitleaks.toml` in [`HaydenReeve/.github`](https://github.com/HaydenReeve/.github/blob/main/.githooks/gitleaks.toml), and copy the file from there.

The hooks don't read a commit's author, the message of a tag, or a file that Git calls binary, such as an image or a UTF-16 file. The credential rule also skips files that `gitleaks` expects to be safe, such as an SVG image or an npm lock file.

## Setup

The guard needs PowerShell 7 (`pwsh`), Git 2.41 or later, and `gitleaks` on `PATH`. While `gitleaks` or the denylist is missing, it blocks every commit and push.

Run these once in each clone.

```sh
git config core.hooksPath .githooks
git config --local leakguard.denylist <path>
```

The denylist file contains one term per line. The guard skips blank lines and lines starting with `#`.

You can also point `leakguard.allowlist` at a file of exact strings, such as your public handle. It uses the same format as the denylist.

```sh
git config --local leakguard.allowlist <path>
```

The guard removes each exact, case-sensitive allowed string from a line before testing it against `identity` and `denylist`. The same term elsewhere on the line still blocks. The other rules still test the allowed string. In the name of a pushed branch, the allowed string matches in any case, because branches often start with a lower-case handle.

If `leakguard.allowlist` points to a missing file, the guard blocks every commit and push.
