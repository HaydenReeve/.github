"""Runs the prose quality action's steps on made-up pull requests, with Vale and the rules in `vale/House`."""

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from pull_request import PullRequest, expected

CHANGES, RULES, LINT, REPORT = "Find the changes", "Install the rules", "Lint", "Report"
# The check looks for a marker in every line that a pull request adds, so these two aren't written in full.
OFF, ON = ("<!-- vale" + state for state in (" off -->", " on -->"))
# An error, a warning, and a suggestion.
COLOUR, LEVERAGE, CARRY = "The color is new.", "You can leverage the tool.", "They carry the box."
# YAML reads the second colon as another key.
BROKEN = "---\ndescription: Use this: it helps.\n---\n\n"
SOMEONE, DEPENDABOT = "someone", "dependabot[bot]"
PIN = ".github/actions/prose-quality/action.yml"


class ProseTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        """Downloads the rules once, because each test uses the same ones."""
        cls.rules = PullRequest(Path(cls.enterClassContext(tempfile.TemporaryDirectory())), "prose-quality")
        code, log = cls.rules.run(RULES)
        if code:
            raise RuntimeError(log)

    def open(self, base, head, title="Added a page", body="It adds a page.", author=SOMEONE):
        """Opens a pull request that turns one set of files into another. A stand-in for `gh` gives its text."""
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "bin").mkdir()
        (folder / "bin" / "gh").write_text('#!/usr/bin/env bash\n[ "$*" = "api repos/o/r/pulls/7" ] && cat "$API"\n',
                                           newline="\n")
        (folder / "bin" / "gh").chmod(0o755)
        (folder / "api").write_text(json.dumps({"title": title, "body": body, "user": {"login": author}}))
        pull = PullRequest(folder, "prose-quality", folder / "bin", PULL="7", API=(folder / "api").as_posix())
        pull.merge(base, head)
        shutil.copy(self.rules.out / "rules.ini", pull.out)
        return pull

    def check(self, base, head, **text):
        """Gives the exit code, the new errors and warnings as `path:line: rule`, and the comment, if it posts one."""
        self.pull = self.open(base, head, **text)
        # A job passes only when each of its steps does.
        code, self.log = self.pull.run(CHANGES, LINT)
        self.assertEqual(code, 0, self.log)
        code, log = self.pull.run(REPORT)
        self.log += log
        new = re.findall(r"^new (?:error|warning): (.*?:\d+): .* (\S+)$", self.log, re.MULTILINE)
        posts = self.pull.output.read_text() == "comment=true\n"
        return code, [f"{place} {rule}" for place, rule in new], self.pull.comment if posts else None

    def test_new_text_that_breaks_a_rule_blocks(self):
        code, new, comment = self.check({"page.md": "# Page\n"}, {
            "page.md": f"# Page\n\n{COLOUR}\n\n{CARRY}\n", ".github/hidden.md": f"{LEVERAGE}\n",
            "a.py": "# The color is new.\ncolor = 'color'\n", "a.cs": "/// <summary>The color is new.</summary>\n",
            "a.js": "// You can leverage it.\n"}, title="Changed the color",
            body=f"First line.\n\n{LEVERAGE}\n\n{CARRY}\n")
        self.assertEqual(code, 1, self.log)
        self.assertEqual(sorted(new), [
            ".github/hidden.md:1 House.BannedWords", ".github/hidden.md:1 ai-tells.OverusedVocabularyVerbs",
            "a.cs:1 House.Spelling", "a.js:1 House.BannedWords", "a.js:1 ai-tells.OverusedVocabularyVerbs",
            "a.py:1 House.Spelling", "description.md:3 House.BannedWords",
            "description.md:3 ai-tells.OverusedVocabularyVerbs", "page.md:3 House.Spelling", "title.md:1 House.Spelling"])
        self.assertEqual(comment, expected("prose_fails"))

    def test_old_text_never_blocks(self):
        old = f"# Page\n\n{COLOUR}\n\n{LEVERAGE}\n"
        code, new, comment = self.check(
            {"same.md": old, "moved.md": old, "old name.md": old * 3, "wrapped.md": "We asked various stakeholders.\n",
             "fixed.md": old, "a.py": "# The color is old.\n", "quotes/one.md": old,
             # The pull request ends this exemption, and leaves the text as it is.
             ".vale.ini": "[quotes/**]\nBasedOnStyles =\n",
             # Vale can't read the front matter of either file. The pull request mends one, and leaves the other.
             "broken.md": "\n" + BROKEN + COLOUR, "mended.md": BROKEN + COLOUR},
            {"same.md": old + "\nMore text.\n", "moved.md": f"# Page\n\nMore text.\n\n{LEVERAGE}\n\n{COLOUR}\n",
             "new name.md": old * 3, "wrapped.md": "We asked various\nstakeholders.\n",
             "fixed.md": "# Page\n", "a.py": "\n\n\n# The color is old, and more.\n", "quotes/one.md": old,
             "broken.md": "\n" + BROKEN + COLOUR, "mended.md": BROKEN.replace(": it", ", it") + COLOUR})
        self.assertEqual((code, new), (0, []), self.log)
        self.assertIn("✅ Prose quality passes: 4 fixed", comment)

    def test_a_fix_does_not_make_up_for_a_new_finding(self):
        code, new, comment = self.check(
            {"rule.md": f"{COLOUR}\n", "word.md": f"{COLOUR}\n", "copy.md": f"{COLOUR}\n", "from.md": f"{COLOUR}\n",
             "fixed.md": f"{COLOUR}\n" * 9},
            {"rule.md": "You can leverage\n", "word.md": "The behavior is new.\n", "copy.md": f"{COLOUR}\n\n{COLOUR}\n",
             "from.md": "Text.\n", "to.md": f"Text.\n\n{COLOUR}\n", "fixed.md": "Text.\n"})
        self.assertEqual(code, 1)
        self.assertEqual({finding.split(":")[0] for finding in new}, {"rule.md", "word.md", "copy.md", "to.md"})
        self.assertIn("A cleared finding doesn't make up for a new one.", comment)

    def test_only_dependabot_text_is_exempt_on_its_branch(self):
        text = {"title": "Bump the color package", "body": f"{COLOUR}\n", "author": DEPENDABOT}
        old = {"page.md": f"{COLOUR}\n"}
        # An update of the rules finds the same old faults on both sides, and the comment lists them.
        code, new, comment = self.check({**old, PIN: "uses: old\n"}, {**old, PIN: "uses: new\n"}, **text)
        self.assertEqual((code, new), (0, []), self.log)
        self.assertIn("1 finding from before this pull request", comment)
        self.assertIn(PIN, comment)
        code, new, _ = self.check(old, {"page.md": f"{COLOUR}\n\n{LEVERAGE}\n"}, **text)
        self.assertEqual((code, new[0]), (1, "page.md:3 House.BannedWords"))

    def test_the_comment_appears_only_when_it_says_something(self):
        code = "x = 1\n"
        self.assertEqual(self.check({"a.py": code}, {"a.py": "# A comment.\nx = 2\n"}), (0, [], None))
        self.assertIsNotNone(self.check({"a.py": code}, {"a.py": "# The color.\n"})[2])
        self.assertIsNotNone(self.check({"a.py": f"# {OFF}\n"}, {"a.py": f"# {OFF}\n\n# The color.\n"})[2])
        self.assertIsNotNone(self.check({"a.md": "One.\n"}, {"a.md": "Two.\n"})[2])

    def test_a_repository_exempts_text_with_the_comment_saying_so(self):
        reason = "<!-- Quoted from the release notes. -->"
        rule, end = "<!-- vale" + " House.Spelling = NO -->", "<!-- vale" + " House.Spelling = YES -->"
        exempt = "Packages = nothing\nStylesPath = nowhere\nMinAlertLevel = error\n\n[quotes/**]\nBasedOnStyles =\n"
        code, new, comment = self.check({"page.md": "# Page\n"}, {
            "page.md": f"# Page\n\n{OFF} {reason}\n\n{COLOUR}\n\n{ON}\n\nIts {rule}color{end} is new.\n",
            "quotes/one.md": f"{COLOUR}\n", ".vale.ini": exempt, "vale/House/.vale.ini": "", "src/prose.py": "",
            "a.py": f"# The next line comes from the specification.\n# {OFF}\n\n# The color is new.\n"})
        self.assertEqual((code, new), (1, []), self.log)
        self.assertIn("1 to fix", comment)
        self.assertRegex(comment, r"\*\*1 new suppression without a reason\*\*\n.*page\.md:9")
        self.assertRegex(comment, r"\*\*2 new suppressions with a reason\*\*\n.*a\.py:2.*\n.*page\.md:3")
        self.assertRegex(comment, r"\*\*3 changed check files\*\*\n  - <code>\.vale\.ini</code>")
        # The quoted text, the text in the comment, and the text without a reason.
        self.assertRegex(comment, r"\*\*3 new findings hidden by a suppression\*\*\n"
                                  r".*a\.py:4.*\n.*page\.md:5.*\n.*page\.md:9")

    def test_new_text_that_an_old_suppression_hides_is_listed(self):
        quote = f"{OFF} <!-- Quoted from the release notes. -->\n\n{LEVERAGE}\n\n"
        old = f"Text.\n\n{quote}{ON}\n\nMore text.\n"
        for name, page in (("the end goes", f"Text.\n\n{quote}More text.\n\n{COLOUR}\n"),
                           ("the start moves up", f"{OFF} <!-- Quoted from the release notes. -->\n\n{COLOUR}\n\n"
                                                  f"{LEVERAGE}\n\n{ON}\n\nMore text.\n"),
                           ("text goes inside", old.replace(LEVERAGE, f"{LEVERAGE}\n\n{COLOUR}"))):
            with self.subTest(name):
                code, new, comment = self.check({"page.md": old}, {"page.md": page})
                self.assertEqual((code, new), (0, []), self.log)
                self.assertRegex(comment, r"\*\*1 new finding hidden by a suppression\*\*\n.*House\.Spelling")

    def test_new_front_matter_that_vale_cannot_read_blocks(self):
        code, new, comment = self.check({}, {"page.md": BROKEN + COLOUR})
        self.assertEqual((code, new), (1, ["page.md:1 E201", "page.md:5 House.Spelling"]))
        self.assertIn("mapping values are not allowed in this context. Fix it, or exempt the file", comment)
        # A repository can't exempt its description.
        _, new, comment = self.check({}, {}, body=BROKEN + "Text.")
        self.assertEqual(new, ["description.md:1 E201"])
        self.assertTrue("Fix it." in comment and "exempt the file" not in comment, comment)

    def test_new_text_in_front_matter_that_vale_cannot_read_blocks(self):
        page = f"{BROKEN}One.\n"
        for name, head in (("a new line", page.replace("\n---", "\nsummary: You can leverage it.\n---")),
                           ("the block grows", f"{BROKEN.rstrip()[:-3]}\n{COLOUR}\n\n---\n\nOne.\n")):
            with self.subTest(name):
                self.assertEqual(self.check({"page.md": page}, {"page.md": head})[:2], (1, ["page.md:1 E201"]))

    def test_a_suppression_without_a_reason_blocks(self):
        off = OFF[5:-4]
        for page in (f"{OFF}\n{COLOUR}\n", f"# A heading in words\n{OFF}\n\n{COLOUR}\n",
                     f'She said "{OFF}\n\n{COLOUR}\n', f"Run `x`{OFF}\n\n{COLOUR}\n",
                     f"<!--\n{off}\n-->\n\n{COLOUR}\n", "<!-- vale" + " styles = Plainsong -->\n\n" + COLOUR):
            with self.subTest(page):
                code, new, comment = self.check({"page.md": "# Page\n"}, {"page.md": page})
                self.assertEqual((code, new), (1, []), self.log)
                self.assertIn("**1 new suppression without a reason**", comment)
        # The diff doesn't show the title or the description, so no suppression works there.
        code, new, _ = self.check({}, {}, body=f"{OFF}\r\n\r\n{COLOUR}\r\n")
        self.assertEqual((code, new), (1, ["description.md:3 House.Spelling"]))
        # An example in a code span silences nothing.
        self.assertEqual(self.check({}, {"page.md": f"Write `{OFF}` above it.\n"})[:2], (0, []))

    def test_a_check_that_cannot_finish_never_passes(self):
        page = {"page.md": "# Page\n"}

        def unfinished(pull, lint_fails=True):
            code, log = pull.run(CHANGES, LINT)
            self.assertEqual(bool(code), lint_fails, log)
            code, more = pull.run(REPORT)
            log += more
            self.assertEqual((code, pull.output.read_text()), (1, "comment=true\n"), log)
            self.assertIn("❌ Prose quality fails: the check did not finish", pull.comment)
            self.assertIn("::error::The check did not finish", log)

        with self.subTest("the title and the description don't arrive"):
            pull = self.open(page, page)
            Path(pull.env["API"]).unlink()
            unfinished(pull)
        with self.subTest("the rules don't arrive"):
            pull = self.open(page, page)
            (pull.out / "rules.ini").unlink()
            unfinished(pull)
        with self.subTest("Vale runs without its rules, and finds nothing"):
            pull = self.open(page, page)
            # The settings that switch the rules on are missing.
            shutil.copytree(self.rules.out / "styles", pull.out / "styles", ignore=lambda *_: [".vale-config"])
            rules = (pull.out / "rules.ini").read_text().replace(self.rules.out.as_posix(), pull.out.as_posix())
            (pull.out / "rules.ini").write_text(rules, newline="\n")
            unfinished(pull, lint_fails=False)
        with self.subTest("the repository names a style that doesn't exist"):
            pull = self.open(page, {**page, ".vale.ini": "[*.md]\nBasedOnStyles = Missing\n"})
            unfinished(pull)
            self.assertRegex(pull.comment, "Vale's error: .*Missing")


if __name__ == "__main__":
    unittest.main()
