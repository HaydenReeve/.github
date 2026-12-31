"""Runs `check.sh` as a person or an agent does on a computer, through a Git command and before a commit.

A stand-in for `dotnet` writes a line to `runs` for each build. Each build waits for the seconds in the file `slow`.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from code_quality import TO_FIX
from pull_request import ROOT, PullRequest

DOTNET = """#!/usr/bin/env bash
if [ "$1" = sln ]; then exit; fi
for argument; do case $argument in
  -flp:LogFile=*)
    echo build >> "$RUNS/runs"
    if [ -n "${STS2_GAME_DIR:-}" ]; then touch "$STS2_GAME_DIR/mod"; fi
    if [ -f "$RUNS/slow" ]; then sleep "$(cat "$RUNS/slow")"; fi
    log=${argument#*=}
    : > "${log%;*}" ;;
  --output=*) echo '{"runs": [{"results": []}]}' > "${argument#*=}" ;;
  cleanupcode) sed -i 's/  */ /g' *.cs ;;
esac; done
"""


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
        self.assertEqual(os.listdir(self.temporary), [])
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

    def test_a_check_that_is_stopped_leaves_nothing_behind(self):
        (self.pull.repository / "New.cs").write_bytes(b"int b  = 1;\n")
        (self.folder / "slow").write_text("60")
        stopped = self.start(None, shutil.which("bash"), "-c", "timeout 10 \"$@\"", "-")
        stopped.communicate()
        self.assertEqual(stopped.returncode, 124)
        self.assertEqual(self.runs.read_text(), "build\n" * 2)
        self.assert_nothing_is_left()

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
        self.pull.git("update-ref", "-d", "refs/remotes/origin/HEAD")
        self.assertNotIn(self.check()[0], (0, TO_FIX))


if __name__ == "__main__":
    unittest.main()
