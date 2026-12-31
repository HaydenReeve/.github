"""Runs the code quality action on a seeded pull request, with `dotnet` and `jb`. It takes a few minutes."""

import tempfile
import unittest
from pathlib import Path

from code_quality import BASE, CHECK, CLEAN, FAULTY, TO_FIX, pull_request
from pull_request import expected


class RealToolTests(unittest.TestCase):
    maxDiff = None

    def test_the_shared_rules_judge_a_real_pull_request(self):
        for head, comment, result in ((CLEAN, "passes", 0), (FAULTY, "fails", TO_FIX)):
            with self.subTest(comment):
                pull = pull_request(Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))))
                pull.merge(BASE, head)
                code, log = pull.run(CHECK)
                checked = expected(comment).replace("App.sln at", "App.sln, comments at")
                self.assertEqual(pull.comment, checked, log)
                self.assertEqual(code, result)


if __name__ == "__main__":
    unittest.main()
