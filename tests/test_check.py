"""Runs `check.sh` as a person or an agent does on a computer: from a Git command, before a commit."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from code_quality import DOTNET, TO_FIX
from pull_request import ROOT, PullRequest


class ComputerTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        self.temporary = self.folder / "temporary"
        self.runs = self.folder / "runs"
        (self.folder / "bin").mkdir()
        self.temporary.mkdir()
        (self.folder / "bin" / "dotnet").write_text(DOTNET, newline="\n")
        (self.folder / "bin" / "dotnet").chmod(0o755)
        self.pull = PullRequest(self.folder, "code-quality", self.folder / "bin")
        self.pull.merge({"A.sln": "", "A.cs": "int a = 1;\n"}, {"A.sln": "", "A.cs": "int a = 1;\n"})
        self.pull.git("update-ref", "refs/remotes/origin/HEAD", "HEAD")
        self.pull.git("config", "alias.check", f"!bash '{(ROOT / 'src' / 'check.sh').as_posix()}'")
        self.env = {
            name: value
            for name, value in self.pull.env.items()
            if name != "RUNNER_TEMP" and not name.startswith("GITHUB_")
        } | {"TMPDIR": self.temporary.as_posix(), "RUNS": self.folder.as_posix()}

    def start(self, folder=None, *before):
        return subprocess.Popen(
            [*before, "git", "check"],
            cwd=folder or self.pull.repository,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
        )

    def check(self, folder=None):
        process = self.start(folder)
        log = process.communicate()[0]
        return process.returncode, log

    def assert_nothing_is_left(self):
        self.assertEqual(list(self.temporary.glob("standards-*")), [])
        self.assertNotIn(self.temporary.name, self.pull.git("worktree", "list"))

    def test_a_fault_that_is_not_committed_is_found_and_leaves_nothing_behind(self):
        second = self.folder / "second"
        self.pull.git("worktree", "add", "-q", second.as_posix())
        for folder in (self.pull.repository, second):
            with self.subTest(folder.name):
                self.assertEqual(self.check(folder)[0], 0)
                (folder / "New.cs").write_bytes(b"int b  = 1;\n")
                code, log = self.check(folder)
                self.assertEqual(code, TO_FIX, log)
                self.assertIn("new warning: New.cs:1: Untidy file.", log)
                self.assert_nothing_is_left()

    def test_checks_of_the_same_work_share_one_result(self):
        (self.pull.repository / "New.cs").write_bytes(b"int b  = 1;\n")
        checks = [self.start(), self.start()]
        logs = [check.communicate()[0] for check in checks]
        self.assertEqual([check.returncode for check in checks], [TO_FIX, TO_FIX], logs)
        self.assertEqual(logs[0], logs[1])
        self.assertEqual(self.check(), (TO_FIX, logs[0]))
        # One build for each side.
        self.assertEqual(self.runs.read_text(), "build\n" * 2)

        self.env["SOLUTION"] = ""
        self.assertEqual(self.check()[0], 0)

    def test_a_change_with_nothing_to_check_writes_no_file_of_the_repository(self):
        """Git runs the `smudge` filter for each file that it writes."""
        self.pull.git("config", "filter.count.smudge", f"echo file >> '{self.runs.as_posix()}'; cat")
        (self.pull.repository / ".git" / "info").mkdir(exist_ok=True)
        (self.pull.repository / ".git" / "info" / "attributes").write_text("* filter=count\n")
        for name, writes in (("README.md", False), ("New.cs", True)):
            with self.subTest(name):
                (self.pull.repository / name).write_bytes(b"int b = 1;\n")
                result = self.check()
                self.assertEqual(result[0], 0, result[1])
                self.assertEqual("no file that this check covers" in result[1], not writes)
                self.assertEqual(self.runs.exists(), writes)
                self.assertEqual(self.check(), result)

    def test_a_check_that_is_stopped_leaves_nothing_behind(self):
        (self.pull.repository / "New.cs").write_bytes(b"int b  = 1;\n")
        (self.folder / "slow").write_text("60")
        stopped = self.start(None, shutil.which("bash"), "-c", 'timeout 10 "$@"', "-")
        stopped.communicate()
        self.assertEqual(stopped.returncode, 124)
        self.assertEqual(self.runs.read_text(), "build\n" * 2)
        self.assert_nothing_is_left()

        # Git's own lock, when something stops the check while it reads the files.
        (self.pull.repository / ".git" / "standards" / "index.lock").touch()
        (self.folder / "slow").unlink()
        self.assertEqual(self.check()[0], TO_FIX)

    def test_a_check_never_installs_a_mod_into_the_game(self):
        game = self.folder / "game"
        game.mkdir()
        self.env["STS2_GAME_DIR"] = game.as_posix()
        (self.pull.repository / "New.cs").write_bytes(b"int b = 1;\n")
        self.assertEqual(self.check()[0], 0)
        self.assertEqual(os.listdir(game), [])

    def test_a_check_that_breaks_is_not_a_fault(self):
        (self.pull.repository / "New.cs").write_bytes(b"int b = 1;\n")
        dotnet = self.folder / "bin" / "dotnet"
        dotnet.rename(self.folder / "away")
        dotnet.write_text("#!/usr/bin/env bash\nexit 127\n", newline="\n")
        dotnet.chmod(0o755)
        code, log = self.check()
        self.assertEqual(code, 1)
        self.assertIn("The .NET 10 SDK is missing", log)
        (self.folder / "away").replace(dotnet)
        self.assertEqual(self.check()[0], 0)

        self.pull.git("update-ref", "-d", "refs/remotes/origin/HEAD")
        code, log = self.check()
        self.assertEqual(code, 1)
        self.assertIn("nothing to compare with", log)

    def test_the_settings_of_a_person_never_change_the_result(self):
        settings = (
            ("color.ui", "always"),
            ("diff.external", "echo"),
            ("diff.noprefix", "true"),
            ("core.hooksPath", "hooks"),
            ("core.sparseCheckout", "true"),
        )
        for name, value in settings:
            self.pull.git("config", name, value)
        hook = self.pull.repository / "hooks" / "post-checkout"
        hook.parent.mkdir()
        hook.write_text("#!/usr/bin/env bash\nexit 1\n", newline="\n")
        hook.chmod(0o755)
        (self.pull.repository / ".git" / "info").mkdir(exist_ok=True)
        (self.pull.repository / ".git" / "info" / "sparse-checkout").write_text("/A.cs\n")
        (self.folder / "biome.json").write_text('{"linter": {"enabled": false}}')
        self.env["BIOME_CONFIG_PATH"] = self.folder.as_posix()
        (self.pull.repository / "Größe.cs").write_bytes(b"int b  = 1;\n")
        (self.pull.repository / "new.js").write_bytes(b"// biome-ignore lint/style/useConst: TODO\ndebugger;\n")
        code, log = self.check()
        self.assertEqual(code, TO_FIX, log)
        for found in ("Größe.cs:1: Untidy", "new.js:2: ", "new suppression without a reason: new.js:1"):
            self.assertIn(found, log)

    def test_a_new_file_that_git_ignores_counts_once_it_is_staged(self):
        (self.pull.repository / ".gitignore").write_text("*.cs\n")
        (self.pull.repository / "New.cs").write_bytes(b"int b  = 1;\n")
        self.assertEqual(self.check()[0], 0)
        self.pull.git("add", "--force", "New.cs")
        self.assertEqual(self.check()[0], TO_FIX)


if __name__ == "__main__":
    unittest.main()
