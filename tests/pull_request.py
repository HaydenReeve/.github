"""Runs an action's own steps on a made-up pull request, as a runner would."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


class PullRequest:
    def __init__(self, folder, action, tools=None, **env):
        """`tools` is a folder that goes first on the path, such as one with a stand-in for `dotnet`."""
        self.repository, self.out, self.output = folder / "repository", folder / action, folder / "output"
        action = ROOT / "actions" / action
        # Each step's script, by the step's name.
        self.steps = {
            name: re.sub("^ {8}", "", script, flags=re.MULTILINE)
            for name, script in re.findall(
                r"^    - name: (.+)\n(?:(?!    - name: ).*\n)*?      run: (?:\|\n)?((?: {8}.*\n|\n)+|.+\n)",
                (action / "action.yml").read_text(encoding="utf-8"),
                re.MULTILINE,
            )
        }
        self.repository.mkdir()
        self.out.mkdir()
        path = os.pathsep.join(filter(None, (str(tools or ""), os.environ["PATH"])))
        self.env = {
            **os.environ,
            "PATH": path,
            "RUNNER_TEMP": folder.as_posix(),
            "GITHUB_ACTION_PATH": action.as_posix(),
            "GITHUB_OUTPUT": self.output.as_posix(),
            "GITHUB_STEP_SUMMARY": (folder / "summary.md").as_posix(),
            "GITHUB_SHA": "abcdef1234567",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "o/r",
            "GITHUB_RUN_ID": "1",
            **env,
        }

    def git(self, *command):
        options = "-c", "user.name=a", "-c", "user.email=a", "-c", "core.autocrlf=false", "-c", "core.longpaths=true"
        return subprocess.run(
            ["git", *options, *command], cwd=self.repository, check=True, capture_output=True, encoding="utf-8"
        ).stdout.strip()

    def merge(self, base, head):
        """Leaves the repository on a merge commit that turns one set of files into the other."""
        self.git("init", "-q")
        commits = []
        for files in (base, head):
            self.git("rm", "-rq", "--ignore-unmatch", ".")
            for path, source in files.items():
                (self.repository / path).parent.mkdir(parents=True, exist_ok=True)
                (self.repository / path).write_bytes(source if isinstance(source, bytes) else source.encode())
            self.git("add", "--all")
            self.git("commit", "-qm", "A commit", "--allow-empty")
            commits.append(self.git("rev-parse", "HEAD"))
        self.git("switch", "-q", "--detach", commits[0])
        self.git("merge", "-q", "--no-ff", "-m", "A merge", commits[1])

    def run(self, *steps):
        """Runs the named steps. Gives the last one's exit code, and the log of them all."""
        log = ""
        for step in steps:
            # A Windows PC can have no `python3`.
            script = self.steps[step].replace("python3 ", f'"{Path(sys.executable).as_posix()}" ')
            done = subprocess.run(
                [shutil.which("bash"), "-e", "-o", "pipefail", "-c", script],
                check=False,
                cwd=self.repository,
                env=self.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
            )
            log += done.stdout
        return done.returncode, log

    @property
    def comment(self):
        return (self.out / "comment.md").read_text(encoding="utf-8")


def expected(name):
    """Reads a whole comment. A change to the wording of a comment changes these files."""
    return (ROOT / "tests" / "comments" / f"{name}.md").read_text(encoding="utf-8")
