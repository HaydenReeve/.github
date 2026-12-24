"""Tests the leak guard's script and the module that writes its comment. Run with
`python -m unittest discover -s tests` from the repository root. Every leak here is made up.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
MODULE = ROOT / "src" / "leaks.py"
sys.path.insert(0, str(MODULE.parent))

from leaks import DEPENDABOT, Leak, Scan, markdown, read_scan  # noqa: E402

RUN = "https://github.com/o/r/actions/runs/1"
CLEAN = Scan([], 2)
PROFILE = "/ho" + "me/someone/notes"
DRIVE = "D:" + "\\work"
EMAIL = "someone" + "@example.com"


def leak(rule="email", commit="1a2b3c4", place="docs/setup.md", line=12):
    return Leak(rule, commit, place, line)


def comment(*leaks, old=CLEAN, author="someone"):
    return markdown(Scan(list(leaks), 2), old, author, "main", RUN)


class ReadScanTests(unittest.TestCase):
    def test_reads_each_kind_of_place(self):
        scan = read_scan("leakguard: email 1a2b3c4:docs/a b.md:12\nleakguard: drive-path 1a2b3c4:message:3\n"
                         "leakguard: credential text:1\nleakguard: 3 finding(s) in 2 commit(s) [email]; ci blocked\n")
        self.assertEqual(scan, Scan([leak(place="docs/a b.md"), leak("drive-path", place="message", line=3),
                                     leak("credential", "", "text", 1)], 2))
        self.assertEqual([str(found) for found in scan.leaks], [
            "Commit <code>1a2b3c4</code>, <code>docs/a b.md:12</code>",
            "Commit <code>1a2b3c4</code>, line 3 of its message", "The title"])
        self.assertEqual(str(leak("email", "", "text", 4)), "Line 3 of the description")

    def test_a_windows_profile_path_counts_once(self):
        scan = read_scan("leakguard: profile-path text:1\nleakguard: drive-path text:1\nleakguard: drive-path text:2\n"
                         "leakguard: 3 finding(s) in 1 commit(s) [profile-path, drive-path]; ci blocked\n")
        self.assertEqual([(found.rule, found.line) for found in scan.leaks], [("profile-path", 1), ("drive-path", 2)])

    def test_a_scan_without_its_last_line_did_not_finish(self):
        for log in ("", "leakguard: email text:1\n", "leakguard: gitleaks did not finish\n"):
            self.assertIsNone(read_scan(log))

    def test_a_finding_that_the_module_cannot_read_never_passes(self):
        last = "leakguard: 2 finding(s) in 1 commit(s) [email]; ci blocked\n"
        self.assertIsNone(read_scan(f"leakguard: email text:1\nleakguard: email with no place\n{last}"))


class MarkdownTests(unittest.TestCase):
    def test_a_clean_pull_request_passes(self):
        passes, body = comment()
        self.assertTrue(passes)
        self.assertIn("✅ Leak guard passes: nothing to purge", body)
        self.assertNotIn("### Results", body)

    def test_a_leak_blocks_and_explains_the_purge(self):
        passes, body = comment(leak(), leak(line=13), leak("drive-path"))
        self.assertFalse(passes)
        for part in ("❌ Leak guard fails: 3 to purge", "- ❌ **2 email addresses**", "- ❌ **1 drive path**",
                     "origin/main HEAD", "keeps showing the old commits"):
            self.assertIn(part, body)
        self.assertNotIn("Revoke", body)

    def test_a_credential_is_revoked_first(self):
        body = comment(leak("credential"))[1]
        self.assertIn("1. Revoke each credential first.", body)
        # GitHub doesn't remove a credential that its owner can revoke.
        self.assertNotIn("support team", body)

    def test_the_purge_covers_only_where_the_leak_is(self):
        title, description = (comment(leak("email", "", "text", line))[1] for line in (1, 2))
        self.assertIn("1. Edit the title.\n2. GitHub keeps showing the old title,", title)
        self.assertIn("1. Edit the description.", description)
        for body in (title, description):
            self.assertNotIn("git reset", body)
        self.assertNotIn("support team", description)

    def test_a_leak_on_the_base_branch_passes(self):
        passes, body = comment(old=Scan([leak()], 9))
        self.assertTrue(passes)
        self.assertIn("<summary>1 leak from before this pull request</summary>", body)
        self.assertIn("badge/older%20leaks-1-", body)

    def test_a_dependabot_update_passes_with_its_findings(self):
        passes, body = comment(leak(), author=DEPENDABOT)
        self.assertTrue(passes)
        self.assertIn("1 finding in a Dependabot update", body)
        self.assertIn("- **1 email address**", body)

    def test_an_unfinished_scan_fails(self):
        for new, old in ((None, CLEAN), (CLEAN, None), (None, None)):
            for author in ("someone", DEPENDABOT):
                passes, body = markdown(new, old, author, "main", RUN)
                self.assertFalse(passes)
                self.assertIn("the scan did not finish", body)

    def test_stops_a_long_list(self):
        self.assertIn("  - 5 more in the job log", comment(*(leak(line=line) for line in range(15)))[1])


class GuardTests(unittest.TestCase):
    """Runs the guard and the module on real commits. The stand-in for `gitleaks` reports the leaks in `CREDENTIALS`."""

    GITLEAKS = """if ($args[0] -eq $env:FAILS) { exit 1 }
$args[0] -eq 'git' ? $env:CREDENTIALS : '[]'
exit 0
"""

    def setUp(self):
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repository, self.out = temp / "repository", temp / "leak-guard"
        for folder in (self.repository, self.out, temp / "bin"):
            folder.mkdir()
        (temp / "bin" / "gitleaks.ps1").write_text(self.GITLEAKS)
        self.env = {**os.environ, "RUNNER_TEMP": str(temp), "PATH": f"{temp / 'bin'}{os.pathsep}{os.environ['PATH']}",
                    "GITHUB_RUN_ID": "1", "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "o/r",
                    "GITHUB_BASE_REF": "main", "GITHUB_STEP_SUMMARY": str(temp / "summary.md"), "CREDENTIALS": "[]",
                    # The guard must not read the lists of the person who runs the tests.
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        self.git("init", "-q", "-b", "main")
        self.commit("base", {"a.txt": "one\n"})
        self.git("switch", "-qc", "feature")

    def git(self, *command):
        options = "-c", "user.name=a", "-c", "user.email=a", "-c", "core.autocrlf=false"
        return subprocess.run(["git", *options, *command], cwd=self.repository, env=self.env, check=True,
                              capture_output=True, encoding="utf-8").stdout.strip()

    def commit(self, message, files):
        for path, content in files.items():
            if content is None:
                (self.repository / path).unlink()
            else:
                (self.repository / path).write_text(content, encoding="utf-8", newline="\n")
        self.git("add", "--all")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "--short=7", "HEAD")

    def scan(self, *arguments):
        run = subprocess.run(["pwsh", "-NoProfile", "-File", str(ROOT / ".githooks/leakguard.ps1"), "ci", *arguments],
                             cwd=self.repository, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             encoding="utf-8")
        return run.returncode, run.stdout

    def test_reads_every_commit_and_the_text(self):
        first = self.commit("Added a page", {"page.md": f"one\nsee {PROFILE}\n"})
        self.commit("Removed the page", {"page.md": None})
        second = self.commit(f"Changed a\n\nFrom {EMAIL}", {"a.txt": f"one\n{DRIVE}\n", ".gitattributes": "* -diff\n"})
        (self.out / "text").write_text(f"Title\nBody\n{EMAIL}\n", encoding="utf-8")
        code, log = self.scan("main..feature", str(self.out / "text"))
        self.assertEqual(code, 1, log)
        self.assertEqual(set(read_scan(log).leaks), {
            leak("profile-path", first, "page.md", 2), leak("drive-path", second, "a.txt", 2),
            leak("email", second, "message", 3), leak("email", "", "text", 3)})
        for private in (PROFILE, DRIVE, EMAIL):
            self.assertNotIn(private, log)

    def test_no_character_hides_a_leak(self):
        """Each line of the diff keeps its number, so no line can pass as the header of another file."""
        sha = self.commit("Added files", {"a.txt": f"one\nprogress\r{PROFILE}\r+two\nthree\n{DRIVE}\n",
                                          "b.txt": f"\N{COMBINING ACUTE ACCENT} {PROFILE}\n",
                                          "c\N{LINE SEPARATOR}.txt": f"{PROFILE}\n"})
        self.assertEqual(set(read_scan(self.scan("main..feature")[1]).leaks), {
            leak("profile-path", sha, "a.txt", 2), leak("drive-path", sha, "a.txt", 4),
            leak("profile-path", sha, "b.txt", 1), leak("profile-path", sha, "c\N{LINE SEPARATOR}.txt", 1)})

    def test_finds_each_form_of_a_profile_path(self):
        users = "/Us" + "ers/someone"
        paths = f"/c{users}/x", f"/mnt/c{users}/x", f"{users}/x", f"C:{users}/x", "C:" + users.replace("/", "\\")
        self.commit("Added paths", {"a.txt": "\n".join(paths)})
        found = read_scan(self.scan("main..feature")[1]).leaks
        self.assertEqual([(leak.rule, leak.line) for leak in found], [("profile-path", line) for line in range(1, 6)])

    def test_a_dependabot_sign_off_is_no_leak(self):
        sign_off = "Signed-off-by: dependabot[bot] <support@github" + ".com>"
        self.commit(f"Bump a check\n\n{sign_off}", {"a.txt": "two\n"})
        self.assertEqual(read_scan(self.scan("main..feature")[1]).leaks, [])
        sha = self.commit(f"Added a page\n\n{sign_off.replace('support', 'not-support')}", {"a.txt": "three\n"})
        self.assertEqual(read_scan(self.scan("main..feature")[1]).leaks, [leak("email", sha, "message", 3)])

    def test_a_merge_counts_only_its_own_changes(self):
        self.git("switch", "-q", "main")
        self.commit("Old leak", {"old.txt": f"{PROFILE}\n"})
        self.git("switch", "-q", "feature")
        self.commit("Clean", {"b.txt": "two\n"})
        self.git("merge", "-q", "--no-edit", "main")
        self.assertEqual(read_scan(self.scan("main..feature")[1]), Scan([], 2))
        self.git("switch", "-qc", "other", "main~1")
        self.commit("Other", {"c.txt": "three\n"})
        self.git("merge", "-q", "--no-commit", "--no-ff", "feature")
        merge = self.commit("Merged", {"d.txt": f"{PROFILE}\n"})
        self.assertEqual(read_scan(self.scan("feature..other")[1]).leaks, [leak("profile-path", merge, "d.txt", 1)])

    def test_reads_a_merge_of_three_branches(self):
        tips = []
        for name in ("x", "y", "z"):
            self.git("switch", "-qc", name, "main")
            self.commit(name, {f"{name}.txt": f"{name}\n"})
            tips += ["-p", name]
        (self.repository / "leak.txt").write_text(f"{PROFILE}\n")
        self.git("add", "--all")
        self.git("update-ref", "refs/heads/octopus", self.git("commit-tree", self.git("write-tree"), *tips, "-m", "m"))
        self.assertIn("profile-path", self.scan("main..octopus")[1])

    def test_places_a_credential(self):
        sha = self.commit("Added a key", {"key.txt": "key\n"})
        self.env["CREDENTIALS"] = json.dumps([{"Commit": sha + "0" * 33, "File": "key.txt", "StartLine": 1}])
        self.assertEqual(read_scan(self.scan("main..feature")[1]).leaks, [leak("credential", sha, "key.txt", 1)])
        self.env["CREDENTIALS"] = self.env["CREDENTIALS"].replace("key.txt", "a\\nb.txt")
        self.assertEqual(read_scan(self.scan("main..feature")[1]).leaks, [leak("credential", sha, "a?b.txt", 1)])

    def test_a_scan_that_cannot_run_did_not_finish(self):
        (self.out / "text").write_text("Title\n")
        self.assertIsNone(read_scan(self.scan("nothing..feature")[1]))
        for fails in ("git", "dir"):
            self.env["FAILS"] = fails
            self.assertIsNone(read_scan(self.scan("main..feature", str(self.out / "text"))[1]))

    def report(self, new, old):
        for name, log in (("new", new), ("old", old)):
            if log is not None:
                (self.out / f"{name}.log").write_text(log, encoding="utf-8")
        return subprocess.run([sys.executable, str(MODULE)], env=self.env, capture_output=True).returncode

    def test_the_report_writes_the_comment(self):
        clean = "leakguard: clean (1 commit(s))\n"
        found = "leakguard: email text:1\nleakguard: 1 finding(s) in 1 commit(s) [email]; ci blocked\n"
        for new, old, code, title in ((None, None, 1, "did not finish"), (found, clean, 1, "1 to purge"),
                                      (clean, found, 0, "nothing to purge")):
            self.assertEqual(self.report(new, old), code)
            self.assertIn(title, (self.out / "comment.md").read_text(encoding="utf-8").splitlines()[0])


if __name__ == "__main__":
    unittest.main()
