# Contributing

Bug reports, ideas, and pull requests are all welcome here.

I hold this code to a strict standard, my own work included. Automatic checks explain that standard on your pull request, so you don't have to learn it first.

## Report a bug or suggest an idea

Open an issue, and pick **Bug** or **Idea**.

Report a security problem privately instead. Open the project's repository, and select **Security and quality**, then **Report a vulnerability**.

## Open a pull request

For anything bigger than a small fix, open an issue first. I'd rather talk it through than turn down work you've already finished.

1. Keep each pull request to one change.
2. Say what changes for the person who uses it, and why.
3. Show that it works. Add a test for the behaviour you changed, and a screenshot of anything visible.

I squash each pull request into one commit, so don't worry about tidying your history.

## Automatic checks

Each check names what to fix. On a pull request from a fork, open the check and select **Summary** to read its report.

- On your first pull request, the checks wait until I start them. You don't need to do anything.
- All unit tests must pass. Most other problems block only when your pull request adds them.
- The prose check reads Markdown, `eng.json` files, code comments, and your pull request's title and description. It wants plain words and Australian spelling. If you don't use AI, it only advises you, and it never blocks your pull request.
- The leak guard looks for email addresses, file paths from your computer, passwords, and keys. It reads every commit, so deleting a leak in a later commit isn't enough. The report shows how to fix it.
- To keep your own email address private, commit with your [GitHub `noreply` address](https://docs.github.com/en/account-and-profile/setting-up-and-managing-your-personal-account-on-github/managing-email-preferences/setting-your-commit-email-address).

If you think a check is wrong, say so in the pull request.

## Using AI

Using AI is fine, but any code you ship is your responsibility as its author. AI does not absolve you of that responsibility.

Make sure you know what your code does before you open a pull request.

## Licence

Your contribution uses the licence of the repository you send it to.
