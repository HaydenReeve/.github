"""Runs the code quality action on a seeded pull request, with `dotnet` and `jb`. It takes a few minutes."""

import tempfile
import unittest
from pathlib import Path

from code_quality import BASE, CLEAN, FAULTY, INSPECT_BASE, INSPECT_HEAD, REPORT, SCOPE, pull_request
from pull_request import expected


class RealToolTests(unittest.TestCase):
    maxDiff = None

    def test_the_shared_rules_judge_a_real_pull_request(self):
        pull = pull_request(Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))))
        pull.merge(BASE, CLEAN)
        code, log = pull.run(SCOPE, INSPECT_HEAD, INSPECT_BASE, REPORT)
        self.assertEqual(pull.comment, expected("passes"), log)
        self.assertEqual(code, 0)

        # The results of the base commit stay, because each run of the tools takes about a minute.
        (pull.out / "head").rename(pull.out / "clean")
        pull.git("worktree", "prune")
        pull.merge(BASE, FAULTY)
        code, log = pull.run(SCOPE, INSPECT_HEAD, REPORT)
        self.assertEqual(pull.comment, expected("fails"), log)
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
