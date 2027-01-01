"""Tests the leak guard with real commits, pushes, and pull requests. Run with `python -m unittest discover -s tests`
from the repository root. Every leak, name, and private term here is made up.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
MODULE = ROOT / "src" / "leaks.py"
GUARD = ROOT / ".githooks" / "leakguard.ps1"
ACTION = ROOT / "actions" / "leak-guard" / "action.yml"
sys.path.insert(0, str(MODULE.parent))

from leaks import DEPENDABOT, Leak, Scan, markdown, read_scan

RUN = "https://github.com/o/r/actions/runs/1"
# Each leak is in two parts, so this file holds none.
PROFILE = "/ho" + "me/someone/notes"
WINDOWS_PROFILE = "C:" + "\\Users\\someone\\notes"
DRIVE = "D:" + "\\work"
EMAIL = "someone" + "@example.com"
TOKEN = "gh" + "p_x8Kd92LmQp4Rt7Vw1Yz6Bn3Hc5Jf0Gs2Aq9E"
# Unlike the token above, gitleaks finds these only between spaces or quotes. Each holds different punctuation.
SPACED_TOKEN = "np" + "m_k3v9x2m7q4w8r1t6y5u0p3a7s2d9f4g8h1j6"
TILDE_TOKEN = "zKd8Q" + "~x3Vw9Lm~q7Rt2Yp5Nc8Jf4Hb6Gs1Da0Ek"
DOTTED_TOKEN = "SG" + ".x3Vw9Lm4q7Rt2Yp5Nc8Jf4.Hb6Gs1Da0EkUz3Wv8Xo5Mi2Pl9Qr7Tn4By6Cd1Fe0Ga"
KEY_HEADER = "-----BEGIN PRIVATE" + " KEY-----"
KEY_FOOTER = KEY_HEADER.replace("BEGIN", "END")
TERM = "Zanzibarkley"
USER, MACHINE, NAME, ADDRESS = "wrenlogin", "WRENBOX-77", "Wren Okonkwo", "wren@okonkwo" + ".example"
HANDLE = "WrenOkonkwo"
PRIVATE = (
    PROFILE,
    WINDOWS_PROFILE,
    DRIVE,
    EMAIL,
    TOKEN,
    SPACED_TOKEN,
    TILDE_TOKEN,
    DOTTED_TOKEN,
    TERM,
    USER,
    MACHINE,
    *NAME.split(),
    ADDRESS,
)
# Each of these once switched the credential rule off.
SILENCERS = {".gitleaks.toml": "", ".gitleaksignore": "key.txt:github-pat:1\n"}
SILENCED_TOKEN = f"{TOKEN} # gitleaks:allow\n"


class RepositoryTest(unittest.TestCase):
    """Gives each test a scratch repository with one commit on `main`, on a computer whose user is made up."""

    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        self.config = self.temp / "gitconfig"
        self.env = {name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "GITLEAKS_"))}
        self.env |= {
            "USERNAME": USER,
            "USER": USER,
            "COMPUTERNAME": MACHINE,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": str(self.config),
        }
        self.configure("user.name", NAME)
        self.configure("user.email", ADDRESS)
        self.configure("core.autocrlf", "false")
        self.start("repository")

    def start(self, name, object_format="sha1"):
        self.repository = self.temp / name
        self.repository.mkdir()
        self.git("init", "-q", "-b", "main", f"--object-format={object_format}")
        self.commit("Base", {"a.txt": "one\n", "old.txt": "a file to rename\n"})
        self.git("switch", "-qc", "feature")

    def configure(self, *setting):
        subprocess.run(["git", "config", "--file", self.config, *setting], check=True)

    def run_git(self, *command, text=""):
        return subprocess.run(
            ["git", *command],
            check=False,
            cwd=self.repository,
            env=self.env,
            input=text,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
        )

    def git(self, *command, text=""):
        run = self.run_git(*command, text=text)
        self.assertEqual(run.returncode, 0, run.stdout)
        return run.stdout.strip()

    def stage(self, files):
        for path, content in files.items():
            if content is None:
                (self.repository / path).unlink()
            else:
                (self.repository / path).parent.mkdir(parents=True, exist_ok=True)
                (self.repository / path).write_text(content, encoding="utf-8", newline="\n")
        self.git("add", "--all")

    def commit(self, message, files):
        """Commits as someone whose hooks are off."""
        self.stage(files)
        self.git("commit", "-qnm", message)
        return self.git("rev-parse", "--short=7", "HEAD")

    def break_gitleaks(self, script="exit 1"):
        (self.temp / "bin").mkdir(exist_ok=True)
        (self.temp / "bin" / "gitleaks.ps1").write_text(script)
        self.env["PATH"] = f"{self.temp / 'bin'}{os.pathsep}{self.env['PATH']}"

    def assert_nothing_private(self, output, *allowed):
        for private in PRIVATE:
            if private not in allowed:
                self.assertNotIn(private.lower(), output.lower())


class HookTests(RepositoryTest):
    """Commits and pushes with the hooks on."""

    def setUp(self):
        super().setUp()
        for name, term in (("denylist", TERM), ("allowlist", HANDLE)):
            (self.temp / name).write_text(f"# A comment\n\n{term}\n")
            self.configure(f"leakguard.{name}", str(self.temp / name))
        # Other repositories hold a copy of this folder and nothing else.
        self.hooks = self.temp / "hooks"
        shutil.copytree(GUARD.parent, self.hooks)
        self.configure("core.hooksPath", str(self.hooks))
        self.git("init", "-q", "--bare", str(self.temp / "remote"))
        self.git("remote", "add", "origin", str(self.temp / "remote"))

    def assert_refused(self, run, *findings):
        self.assertNotEqual(run.returncode, 0, run.stdout)
        self.assertCountEqual(re.findall(r"^leakguard: ([\w-]+ \S.*:\d+)$", run.stdout, re.MULTILINE), findings)

    def test_refuses_a_commit_with_a_leak(self):
        before = self.git("rev-parse", "HEAD")
        self.stage(
            {
                "a.txt": "\n".join(
                    (
                        TERM.upper(),
                        PROFILE,
                        DRIVE,
                        EMAIL,
                        USER,
                        MACHINE.lower(),
                        NAME.split()[1],
                        ADDRESS,
                        f"{HANDLE} Okonkwo",
                    )
                ),
                "key.txt": SILENCED_TOKEN,
                **SILENCERS,
                f"{TERM}/empty.txt": "",
                f"{TERM}/plan b.txt": f"one\n{DRIVE}\n",
                f"mail/{EMAIL}": "",
                f"{SPACED_TOKEN}.txt": f"{DRIVE}\n",
                f"{PROFILE[1:]}/b.txt": "",
                f"{TILDE_TOKEN}.txt": f"{DRIVE}\n",
                "old.txt": None,
                f"to {TERM.lower()}.txt": "a file to rename\n",
            }
        )
        # Windows can't have this file on disk, but a commit from another system can hold it.
        blob = self.git("rev-parse", ":key.txt")
        self.git("-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo", f"100644,{blob},x/{DRIVE}\\y")
        run = self.run_git("commit", "-m", "Added files")
        self.assert_refused(
            run,
            "denylist a.txt:1",
            "profile-path a.txt:2",
            "drive-path a.txt:3",
            "email a.txt:4",
            "identity a.txt:5",
            "identity a.txt:6",
            "identity a.txt:7",
            "email a.txt:8",
            "identity a.txt:8",
            "identity a.txt:9",
            "credential key.txt:1",
            # The names in Git's order: the two silencers, the folder's two files, `a.txt`, and so on.
            "denylist file name:3",
            "denylist file name:4",
            "drive-path file 4:2",
            "profile-path file name:6",
            "email file name:8",
            "credential file name:9",
            "drive-path file 9:1",
            "denylist file name:10",
            "drive-path file name:11",
            "credential file 11:1",
            "credential file name:12",
            "drive-path file 12:1",
        )
        self.assert_nothing_private(run.stdout)
        # Git gives the hook another index when the commit names its files.
        run = self.run_git("commit", "-m", "Added a key", "--", "key.txt")
        self.assert_refused(run, "credential key.txt:1")
        self.assertEqual(self.git("rev-parse", "HEAD"), before)

    def test_no_git_setting_hides_a_leak(self):
        """Each of these is a person's own choice, and none of them may change what the guard finds."""
        files = {"sub/a.txt": f"{PROFILE}\n{TOKEN}\n"}
        attributes = self.temp / "attributes"
        attributes.write_text("* -diff\n")
        for setting in (
            ("color.ui", "always"),
            ("color.diff", "always"),
            ("diff.noprefix", "true"),
            ("core.bigFileThreshold", "1"),
            ("core.attributesFile", str(attributes)),
            ("core.splitIndex", "true"),
        ):
            with self.subTest(setting=setting[0]):
                self.git("reset", "-q", "--hard", "main")
                self.configure(*setting)
                self.stage(files)
                run = self.run_git("commit", "-m", "Added a file")
                self.configure("--unset", setting[0])
                self.assert_refused(run, "profile-path sub/a.txt:1", "credential sub/a.txt:2")
        shutil.copy(attributes, self.repository / ".git" / "info" / "attributes")
        self.git("reset", "-q", "--hard", "main")
        sha = self.commit("Added a file", files)
        run = self.run_git("push", "origin", "HEAD:refs/heads/notes")
        self.assert_refused(run, f"profile-path {sha}:sub/a.txt:1", f"credential {sha}:sub/a.txt:2")

    def test_refuses_a_push_with_a_leak(self):
        first = self.commit(
            f"Added files\n\nFor {TERM}",
            {"key.txt": SILENCED_TOKEN, **SILENCERS, f"{TERM}.txt": "", f"z{TOKEN}.txt": "one\n"},
        )
        second = self.commit(
            f"Changed the files\n\nUses {SPACED_TOKEN}.\n[And {DOTTED_TOKEN}.]",
            {"key.txt": None, f"{TERM}.txt": None, f"z{TOKEN}.txt": f"{DRIVE}\n"},
        )
        run = self.run_git("push", "origin", f"HEAD:refs/heads/wren/{TERM.lower()}")
        self.assert_refused(
            run,
            f"credential {first}:key.txt:1",
            f"denylist {first}:file name:3",
            f"denylist {first}:message:3",
            f"credential {first}:file name:5",
            f"drive-path {second}:file 3:1",
            f"credential {second}:message:3",
            f"credential {second}:message:4",
            f"denylist {second}:branch name:1",
            f"identity {second}:branch name:1",
        )
        self.assert_nothing_private("\n".join(line for line in run.stdout.splitlines() if line.startswith("leakguard")))
        self.assertEqual(self.git("ls-remote", "origin"), "")

    def test_a_tag_must_point_at_a_commit(self):
        self.stage({"key.txt": f"{TOKEN}\n"})
        run = self.run_git("push", "origin", f"{self.git('rev-parse', ':key.txt')}:refs/tags/key")
        self.assertNotEqual(run.returncode, 0, run.stdout)
        self.assertEqual(self.git("ls-remote", "origin"), "")
        self.git("tag", "-m", "First version", "v1.0.0", "main")
        self.git("push", "origin", "v1.0.0")

    def test_lets_clean_work_through(self):
        """The public handle holds two words of the user's name, and the shared file allows one false match. The names
        look like an address or a profile path.
        """
        with (self.hooks / "gitleaks.toml").open("a") as rules:
            rules.write(f"\n[[allowlists]]\nregexes = ['{TOKEN}']\n")
        self.stage(
            {
                "a.txt": f"By {HANDLE}\nnoreply@github.com\nsrc/home/page and https://example.com/a\n{TOKEN}\n",
                "icon@2x.png": "",
                "patches/lodash@4.17.21.patch": "",
                "home/index.html": "",
                "users/api/views.py": "",
                "src/home/about/index.ts": "",
            }
        )
        self.git("commit", "-m", f"Changed a file for {HANDLE}")
        self.git("push", "origin", f"HEAD:refs/heads/{HANDLE.lower()}/notes")
        self.assertIn(f"refs/heads/{HANDLE.lower()}/notes", self.git("ls-remote", "origin"))
        # An old leak on the remote doesn't block a later push.
        self.commit("Old leak", {"old.txt": f"{DRIVE}\n"})
        self.git("push", "--no-verify", "origin", "HEAD:refs/heads/main")
        self.commit("Added a file", {"b.txt": "two\n"})
        self.git("push", "origin", "HEAD:refs/heads/main")
        self.git("push", "origin", f":refs/heads/{HANDLE.lower()}/notes")
        # An old leak doesn't block an edit beside it either, whatever line endings this computer uses.
        self.configure("core.autocrlf", "true")
        self.commit("Old leak", {"notes.txt": f"{PROFILE}\r\ntwo\r\n"})
        self.stage({"notes.txt": f"{PROFILE}\r\nthree\r\n"})
        # Git can read a staged file from disk once the file is older than the index.
        os.utime(self.repository / "notes.txt", (1_000_000_000, 1_000_000_000))
        self.git("add", "notes.txt")
        self.git("commit", "-m", "Changed a line")

    def test_reads_a_repository_at_a_long_path(self):
        """Git for Windows reads an object at a path of over 260 characters only with this setting."""
        self.configure("core.longpaths", "true")
        self.start("a" * (205 - len(str(self.temp))))
        self.stage({"b.txt": "two\n"})
        self.git("commit", "-m", "Added a file")
        self.git("push", str(self.temp / "remote"), "HEAD:refs/heads/notes")

    def test_reads_a_sparse_checkout(self):
        self.commit("Added folders", {"in/a.txt": "one\n", "out/b.txt": "one\n"})
        self.git("sparse-checkout", "set", "--cone", "--sparse-index", "in")
        self.stage({"in/a.txt": "two\n"})
        self.git("commit", "-m", "Changed a file")
        self.stage({"in/a.txt": f"{PROFILE}\n{TOKEN}\n"})
        run = self.run_git("commit", "-m", "Changed a file")
        self.assert_refused(run, "profile-path in/a.txt:1", "credential in/a.txt:2")

    def test_scans_from_a_temp_folder_with_brackets_in_its_name(self):
        folder = self.temp / "my [temp]"
        folder.mkdir()
        self.env |= dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(folder))
        self.stage({"b.txt": "two\n"})
        self.git("commit", "-m", "Added a file")
        self.assertEqual(list(folder.iterdir()), [])

    def test_refuses_a_commit_that_it_cannot_check(self):
        self.stage({"a.txt": "two\n", "new.txt": ""})
        for name in ("denylist", "allowlist"):
            self.git("config", f"leakguard.{name}", str(self.temp / "missing"))
            self.assertIn(f"leakguard: {name}", self.run_git("commit", "-m", "Changed a file").stdout)
            self.git("config", "--unset", f"leakguard.{name}")
        self.configure("--unset", "leakguard.denylist")
        self.assertIn("leakguard: denylist", self.run_git("commit", "-m", "Changed a file").stdout)
        self.configure("leakguard.denylist", str(self.temp / "denylist"))
        # Gitleaks can exit with 0 after a scan that stopped early, with or without an error in its log.
        for script in ("exit 1", "git cat-file blob missing; '[]'; exit 0", "'[]'; exit 0"):
            self.break_gitleaks(script)
            self.assertIn("gitleaks did not finish", self.run_git("commit", "-m", "Changed a file").stdout)
        self.assertIn("Base", self.git("log", "--format=%s"))
        self.assertNotIn("Changed", self.git("log", "--format=%s"))


class PullRequestTests(RepositoryTest):
    """Runs the action's scan and its report on a pull request from `feature` to `main`."""

    SCAN = textwrap.dedent(re.search(r"- name: Scan\n.*?run: \|\n(.*?)\n\n", ACTION.read_text("utf-8"), re.DOTALL)[1])

    def setUp(self):
        super().setUp()
        self.out = self.temp / "leak-guard"
        self.out.mkdir()
        self.env |= {
            "RUNNER_TEMP": self.temp.as_posix(),
            "GITHUB_ACTION_PATH": ACTION.parent.as_posix(),
            "GITHUB_RUN_ID": "1",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "o/r",
            "GITHUB_BASE_REF": "main",
            "GITHUB_STEP_SUMMARY": str(self.temp / "summary.md"),
        }

    def check(self, title="Added a page", description="", author="someone"):
        """Scans the merge commit, and gives the verdict and the comment."""
        (self.out / "text").write_text(f"{title}\n{description}\n", encoding="utf-8")
        self.git("switch", "-q", "--detach", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Merged", "feature")
        subprocess.run([shutil.which("bash"), "-e", "-c", self.SCAN], check=False, cwd=self.repository, env=self.env)
        self.git("switch", "-q", "feature")
        return self.report(author)

    def report(self, author):
        run = subprocess.run(
            [sys.executable, str(MODULE)],
            check=False,
            cwd=self.repository,
            env=self.env | {"AUTHOR": author},
            capture_output=True,
            encoding="utf-8",
        )
        comment = (self.out / "comment.md").read_text(encoding="utf-8")
        self.assert_nothing_private(comment + run.stdout + run.stderr)
        return run.returncode == 0, comment

    def assert_lists(self, comment, *lines):
        """Checks every leak that the comment lists, and its headings."""
        self.assertEqual([line for line in comment.splitlines() if re.match(r"- (❌ )?\*\*|  - ", line)], list(lines))

    def test_a_leak_anywhere_fails(self):
        first = self.commit(
            "Added a page",
            {
                "page.md": f"one\nsee {PROFILE}\n",
                f"{EMAIL}/b.txt": f"{DRIVE}\n",
                f"c{WINDOWS_PROFILE[2:]}/b.txt".replace("\\", "/"): "",
            },
        )
        self.commit("Removed the page", {"page.md": None})
        third = self.commit(f"Added a key\n\n{TOKEN}", {"key.txt": SILENCED_TOKEN, **SILENCERS})
        passes, comment = self.check(f"Moved {WINDOWS_PROFILE}", f"Hello\n{EMAIL}\n{TOKEN}")
        self.assertFalse(passes)
        self.assertIn("## ❌ Leak guard fails: 9 to purge", comment)
        self.assert_lists(
            comment,
            "- ❌ **3 credentials**",
            f"  - Commit <code>{third}</code>, <code>key.txt:1</code>",
            f"  - Commit <code>{third}</code>, line 3 of its message",
            "  - Line 3 of the description",
            "- ❌ **3 user profile paths**",
            f"  - Commit <code>{first}</code>, the name of file 1",
            f"  - Commit <code>{first}</code>, <code>page.md:2</code>",
            "  - The title",
            "- ❌ **1 drive path**",
            f"  - Commit <code>{first}</code>, <code>file 3:1</code>",
            "- ❌ **2 email addresses**",
            f"  - Commit <code>{first}</code>, the name of file 3",
            "  - Line 2 of the description",
        )
        self.assertIn("1. Revoke each credential first.", comment)
        self.assertIn("2. Find each numbered file.", comment)
        self.assertIn("use `--first-parent`", comment)

    def test_a_clean_pull_request_passes_beside_an_old_leak(self):
        self.git("switch", "-q", "main")
        old = self.commit("Old leak", {"old.txt": f"{PROFILE}\n"})
        self.git("switch", "-q", "feature")
        self.commit("Added a page", {"page.md": "one\n"})
        passes, comment = self.check()
        self.assertTrue(passes)
        self.assertIn("## ✅ Leak guard passes: nothing to purge", comment)
        self.assertIn("<summary>1 leak from before this pull request</summary>", comment)
        self.assert_lists(
            comment, "- **1 user profile path**", f"  - Commit <code>{old}</code>, <code>old.txt:1</code>"
        )

    def test_hides_a_file_name_in_a_merge(self):
        name = f"{EMAIL}.txt"
        self.commit("Added a page", {name: "one\n"})
        self.git("switch", "-qc", "other", "main")
        self.commit("Added another page", {name: "two\n"})
        self.git("switch", "-q", "feature")
        self.assertNotEqual(self.run_git("merge", "-q", "other").returncode, 0)
        merge = self.commit("Merged", {name: f"{TOKEN}\n"})
        _, comment = self.check()
        self.assertIn(f"  - Commit <code>{merge}</code>, <code>file 1:1</code>", comment)

    def test_the_first_line_of_a_private_key_is_no_leak(self):
        quote = f"The guide says why this line in a file is a leak, and what to do about it:\n{KEY_HEADER}\n" * 2
        self.commit(f"Added a page\n\n{quote}", {"page.md": f"one\n{KEY_HEADER}\n"})
        self.commit(f"Changed the page\n\n{quote}", {"page.md": f"two\n{KEY_HEADER}\n{quote}"})
        passes, comment = self.check(description=quote)
        self.assertTrue(passes, comment)

    def test_only_dependabot_may_leak_on_its_branch(self):
        """A bump quotes release notes, which hold other people's addresses."""
        dependabot = {
            "GIT_AUTHOR_NAME": DEPENDABOT,
            "GIT_COMMITTER_NAME": "GitHub",
            "GIT_AUTHOR_EMAIL": "49699333+dependabot[bot]@users.noreply.github.com",
            "GIT_COMMITTER_EMAIL": "noreply@github.com",
        }
        person = self.env
        self.env = person | dependabot
        bump = self.commit(f"Bump a check\n\nThanks to {EMAIL}", {"a.txt": "two\n"})
        self.env = person
        passes, comment = self.check("Bump a check", EMAIL, DEPENDABOT)
        self.assertTrue(passes, comment)
        self.assertIn("## ✅ Leak guard passes: 2 findings in a Dependabot update", comment)
        # Another author's pull request can't carry the same commit past the check.
        self.assertFalse(self.report("someone")[0])

        fix = self.commit("Fixed the update", {"key.txt": f"{TOKEN}\n"})
        passes, comment = self.check("Bump a check", EMAIL, DEPENDABOT)
        self.assertFalse(passes)
        self.assertIn("## ❌ Leak guard fails: 1 to purge", comment)
        self.assert_lists(
            comment,
            "- ❌ **1 credential**",
            f"  - Commit <code>{fix}</code>, <code>key.txt:1</code>",
            "- **2 email addresses**",
            f"  - Commit <code>{bump}</code>, line 3 of its message",
            "  - Line 1 of the description",
        )

        self.git("reset", "-q", "--hard", bump)
        self.git("commit", "-q", "--amend", "--no-edit")
        self.assertFalse(self.check("Bump a check", "", DEPENDABOT)[0])

    def test_a_scan_that_does_not_finish_fails(self):
        self.commit("Added a page", {"page.md": "one\n"})
        self.break_gitleaks()
        passes, comment = self.check(author=DEPENDABOT)
        self.assertFalse(passes)
        self.assertIn("the scan did not finish", comment)


class ScanTests(RepositoryTest):
    """Text that once hid a leak, or that once blocked with no leak in it."""

    def run_guard(self, *arguments):
        return subprocess.run(
            ["pwsh", "-NoProfile", "-File", str(GUARD), "ci", *arguments],
            check=False,
            cwd=self.repository,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
        )

    def scan(self, commits):
        run = self.run_guard(commits)
        scan = read_scan(run.stdout)
        self.assertIsNotNone(scan, run.stdout)
        return [(leak.rule, leak.commit, leak.place, leak.line) for leak in scan.leaks]

    def test_a_scan_of_nothing_fails(self):
        for arguments in ((), ("",)):
            self.assertIn("ci needs a range of commits", self.run_guard(*arguments).stdout)

    def test_nothing_in_a_file_hides_a_leak(self):
        """Each line of the diff keeps its number, so no line can pass as the header of another file."""
        sha = self.commit(
            "Added files",
            {
                ".gitattributes": "* -diff\n",
                "a.txt": f"one\nprogress\r{PROFILE}\r+two\nthree\n{DRIVE}\n",
                "b.txt": f"\N{COMBINING ACUTE ACCENT} {PROFILE}\n",
                "c\N{LINE SEPARATOR}.txt": f"{PROFILE}\n",
            },
        )
        self.assertCountEqual(
            self.scan("main..feature"),
            [
                ("profile-path", sha, "a.txt", 2),
                ("drive-path", sha, "a.txt", 4),
                ("profile-path", sha, "b.txt", 1),
                ("profile-path", sha, "c\N{LINE SEPARATOR}.txt", 1),
            ],
        )

    def test_reads_a_repository_that_uses_sha256(self):
        """Git's empty tree has another name there, and the wrong name stops every scan."""
        self.start("sha256", "sha256")
        self.commit("Added a page", {"page.md": "one\n"})
        self.assertEqual(self.scan("main..feature"), [])
        sha = self.commit(
            "Added files", {".gitattributes": "* -diff\n", "a.txt": f"{PROFILE}\n", "key.txt": f"{TOKEN}\n"}
        )
        self.assertCountEqual(
            self.scan("main..feature"), [("profile-path", sha, "a.txt", 1), ("credential", sha, "key.txt", 1)]
        )

    def test_scans_a_long_message(self):
        lines = range(3, 5003)
        message = "Added notes\n\n" + f"({DOTTED_TOKEN})\n" * len(lines)
        self.git("commit", "-qn", "--allow-empty", "-F", "-", text=message)
        sha = self.git("rev-parse", "--short=7", "HEAD")
        self.assertEqual(self.scan("main..feature"), [("credential", sha, "message", line) for line in lines])

    def test_names_the_file_of_each_credential(self):
        """The test never writes these files to disk, because Windows can't have most of them."""
        names = "back\\", "a\\b", 'quo"te', "\N{SNOWMAN} and a space", "tab\t", "aux.md", "dot.", "plain.txt"
        blob = self.git("hash-object", "-w", "--stdin", text=f"{TOKEN}\n")
        tree = self.git("mktree", "-z", text="".join(f"100644 blob {blob}\t{name}\0" for name in names))
        commit = self.git("commit-tree", tree, "-m", "Added files")
        self.assertCountEqual(
            self.scan(commit), [("credential", commit[:7], name.replace("\t", "?"), 1) for name in names]
        )

    def test_finds_each_new_private_key(self):
        """New content of a private key is a finding, and other text below a first line isn't."""
        first, second, third = (
            f"{line * 4}\n{line[:20]}\n" for line in ("q7Rt2Yp5Nc8Jf4Hb", "Zk3Wv8Xo5Mi2Pl9Q", "Ua6Cd1Fe0Gs7Tn4B")
        )
        header, footer = (line.replace("PRIVATE", "PUBLIC") for line in (KEY_HEADER, KEY_FOOTER))
        edits = (
            ("added", f"one\n{KEY_HEADER}\n{first}{KEY_FOOTER}\n", 2),
            ("replaced", f"one\n{KEY_HEADER}\n{second}{KEY_FOOTER}\n", 3),
            ("put before another", f"one\n{KEY_HEADER}\n{third}{KEY_FOOTER}\n{KEY_HEADER}\n{second}{KEY_FOOTER}\n", 3),
            ("left alone", f"two\n{KEY_HEADER}\n{third}{KEY_FOOTER}\n{first}", None),
            ("made public", f"{header}\n\n{first}{footer}\n", None),
            ("made private", f"{KEY_HEADER}\n\n{second}{KEY_FOOTER}\n", 3),
            ("cut off below another", f"{header}\n{third}{footer}\n{KEY_HEADER}\n{first}", 6),
            ("taken out", f"{KEY_HEADER}\n", None),
            ("followed by a hash", f"{KEY_HEADER}\n{'0a' * 32}\n", None),
        )
        for name, content, line in edits:
            with self.subTest(key=name):
                sha = self.commit(name, {"key.pem": content})
                self.assertEqual(self.scan("HEAD^..HEAD"), [("credential", sha, "key.pem", line)] if line else [])

    def test_scans_a_log_as_text(self):
        self.commit("Added a log", {"log.txt": "one\n" * 5000})
        sha = self.commit("Changed the log", {"log.txt": "one\n" * 5000 + f"\0 {TOKEN}\n"})
        self.assertEqual(self.scan("main..feature"), [("credential", sha, "log.txt", 5001)])

    def test_skips_a_credential_in_a_file_that_gitleaks_expects_to_be_safe(self):
        self.commit("Added files", {"my site/package-lock.json": f"{TOKEN}\n", "logo.svg": f"{TOKEN}\n"})
        self.assertEqual(self.scan("main..feature"), [])

    def test_finds_each_form_of_a_profile_path(self):
        users = "/Us" + "ers/someone"
        paths = f"/c{users}/x", f"/mnt/c{users}/x", f"{users}/x", f"C:{users}/x", "C:" + users.replace("/", "\\")
        sha = self.commit("Added paths", {"a.txt": "\n".join(paths)})
        self.assertEqual(self.scan("main..feature"), [("profile-path", sha, "a.txt", line) for line in range(1, 6)])

    def test_a_dependabot_sign_off_is_no_leak(self):
        sign_off = "Signed-off-by: dependabot[bot] <support@github" + ".com>"
        self.commit(f"Bump a check\n\n{sign_off}", {"a.txt": "two\n"})
        sha = self.commit(f"Added a page\n\n{sign_off.replace('support', 'not-support')}", {"a.txt": "three\n"})
        self.assertEqual(self.scan("main..feature"), [("email", sha, "message", 3)])

    def test_a_merge_counts_only_its_own_changes(self):
        self.git("switch", "-q", "main")
        self.commit("Old leak", {"old.txt": f"{PROFILE}\n", f"{EMAIL}.txt": ""})
        self.git("switch", "-q", "feature")
        self.commit("Clean", {"b.txt": "two\n"})
        self.git("merge", "-q", "--no-commit", "--no-ff", "main")
        merge = self.commit("Merged", {"d.txt": f"{PROFILE}\n", "key.txt": f"{TOKEN}\n"})
        self.assertEqual(
            self.scan("main..feature"), [("profile-path", merge, "d.txt", 1), ("credential", merge, "key.txt", 1)]
        )

    def test_reads_a_merge_of_three_branches(self):
        """The command that the comment gives for a numbered file lists the same files as the scan."""
        tips = []
        for name in ("x", "y", "z"):
            self.git("switch", "-qc", name, "main")
            self.commit(name, {f"{name}.txt": f"{name}\n"})
            tips += ["-p", name]
        name = f"{EMAIL}.txt"
        self.stage({"leak.txt": f"{PROFILE}\n{TOKEN}\n", name: f"{DRIVE}\n"})
        self.git("update-ref", "refs/heads/octopus", self.git("commit-tree", self.git("write-tree"), *tips, "-m", "m"))
        scan = self.scan("main..octopus")
        leaks = [(rule, line) for rule, _, place, line in scan if place == "leak.txt"]
        self.assertCountEqual(leaks, [("profile-path", 1), ("credential", 2)])
        numbered = next(leak for leak in scan if leak[0] == "drive-path")
        listed = self.git("show", "--first-parent", "--format=", "--name-only", "octopus").splitlines()
        self.assertEqual(numbered[2], f"file {listed.index(name) + 1}")


class CommentTests(unittest.TestCase):
    @staticmethod
    def comment(*leaks):
        return markdown(Scan(list(leaks), 2), Scan([], 2), set(), "main", RUN)[1]

    def test_the_purge_covers_only_where_the_leak_is(self):
        title, description, commit = (
            self.comment(leak)
            for leak in (
                Leak("email", "", "text", 1),
                Leak("email", "", "text", 2),
                Leak("email", "1a2b3c4", "a.md", 1),
            )
        )
        self.assertIn("1. Edit the title.\n2. GitHub keeps showing the old title,", title)
        self.assertIn("1. Edit the description.", description)
        self.assertIn("origin/main HEAD", commit)
        self.assertIn("keeps showing the old commits", commit)
        for body in (title, description):
            self.assertNotIn("git reset", body)
        self.assertNotIn("support team", description)

    def test_github_does_not_remove_a_credential_that_its_owner_can_revoke(self):
        self.assertNotIn("support team", self.comment(Leak("credential", "1a2b3c4", "a.md", 1)))

    def test_stops_a_long_list(self):
        leaks = (Leak("email", "1a2b3c4", "a.md", line) for line in range(15))
        self.assertIn("  - 5 more in the job log", self.comment(*leaks))

    def test_a_finding_that_the_module_cannot_read_never_passes(self):
        last = "leakguard: 2 finding(s) in 1 commit(s) [email]; ci blocked\n"
        self.assertIsNone(read_scan(f"leakguard: email text:1\nleakguard: email with no place\n{last}"))


if __name__ == "__main__":
    unittest.main()
