"""Runs the code quality action on made-up pull requests, with Ruff, Biome, and PSScriptAnalyzer."""

import re
import tempfile
import unittest
from pathlib import Path

from code_quality import CHECK, REPORT, TO_FIX, pull_request
from pull_request import expected

# Each file has an old fault, and is already untidy.
OLD = {
    "old.py": "import os\n\n\ndef first( ):\n    return 1\n",
    "old.js": "export const same = (a, b) => a == b\n",
    "old.ps1": "function Get-First{\n  gci\n}\n",
}
TIDY = {
    "tidy.py": "def add(a, b):\n    return a + b\n",
    "tidy.js": "export const word = 'a';\n",
    "tidy.ps1": "function Get-Word {\n    Write-Host 'a'\n}\n",
}
UNTIDY = {
    "tidy.py": "def add(a, b):\n    return a+b\n",
    "tidy.js": 'export const word = "a";\n',
    "tidy.ps1": "function Get-Word {\n  Write-Host 'a'\n}\n",
}
# The check looks for a suppression in every line that a pull request adds, so this one isn't written in full.
SILENCE = "# no" + "qa: "
SILENCED_FUNCTION = """function Get-New {
    [Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidUsingCmdletAliases', ''%s)]
    param()
    gci
}
"""
# A new fault, and a suppression of a second one.
FAULTS = {
    "new.py": f"import os\nimport sys  {SILENCE}F401\n",
    "src/new.ts": """export const same = (a: string, b: string) => a == b;
// biome-ignore lint/suspicious/noDebugger: TODO
debugger;
""",
    "new.ps1": f"{SILENCED_FUNCTION % ''}\nfunction Get-Next {{\n    gci\n}}\n",
}
REASONS = {
    "new.py": f"import sys  {SILENCE}F401  # The game imports this name.\n",
    "bare.py": f"import sys  {SILENCE}F401 the game imports this name\n",
    "src/new.ts": "// biome-ignore lint/suspicious/noDebugger: The game stops here.\ndebugger;\n",
    "new.ps1": f"# It costs 5 €.\n{SILENCED_FUNCTION}" % ", Justification = 'The game has this name.'",
}
# Each one would switch a linter off.
SETTINGS = {
    "ruff.toml": "lint.select = []\nformat.exclude = ['*']\n",
    "biome.json": '{"linter": {"enabled": false}, "formatter": {"enabled": false}}\n',
    "src/biome.json": '{"root": false, "linter": {"enabled": false}}\n',
    "PSScriptAnalyzerSettings.psd1": "@{\n    IncludeRules = @('PSAvoidUsingEmptyCatchBlock')\n}\n",
    "node_modules/a.js": "debugger;\n",
}


def nested(name, score):
    """Writes one function in each language. The nested conditions score 15, and each one after them adds 1."""
    after = score - 15
    python = "".join(f"{'    ' * depth}if a > {depth}:\n" for depth in range(1, 6)) + "    " * 6 + "a += 1\n"
    script = "".join(f"{'  ' * depth}if (a > {depth}) {{\n" for depth in range(1, 6)) + "    a += 1;\n" + "}" * 5
    typescript = (
        f"export const {name} = (a: number) => {{\n{script}\n{'if (a > 0) a += 1;' * after}\n  return a;\n}};\n"
    )
    return {
        f"{name}.py": f"@cached\ndef {name}(a):\n{python}{'    a += a > 0 and a < 9\n' * after}    return a\n",
        f"{name}.ts": typescript,
        f"{name}.js": typescript.replace(": number", ""),
    }


class LinterTests(unittest.TestCase):
    maxDiff = None

    def open(self, base, head, **env):
        pull = pull_request(Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))), "")
        pull.env |= env
        pull.merge(base, head)
        return pull

    def test_new_faults_block_in_each_language(self):
        pull = self.open({**OLD, **TIDY}, {**OLD, **UNTIDY, **FAULTS, **SETTINGS})
        code, log = pull.run(CHECK)
        # Dependabot updates these versions.
        comments = (
            re.sub(r"(ruff|biome)@[\d.]+", r"\1@1.0.0", text) for text in (pull.comment, expected("scripts_fail"))
        )
        self.assertEqual(*comments, log)
        self.assertEqual(code, TO_FIX)

    def test_old_faults_and_explained_suppressions_pass(self):
        # A formatter can't read the first three files, and PowerShell's stops at mixed line endings.
        old = {
            **OLD,
            "broken.py": "def (\n",
            "broken.js": "let = = ;\n",
            "latin.py": b'a = "\xe9"\n',
            "mixed.ps1": "if (1) {\r\n  gci\n}\n",
            "-dash [1].ps1": "gci\n",
            "kept.py": f"from sys import argv  {SILENCE}F401\n",
        }
        pull = self.open(
            old,
            {
                **{path: b"\n" + (text if isinstance(text, bytes) else text.encode()) for path, text in old.items()},
                **REASONS,
                # An old suppression stays old when the code beside it changes.
                "kept.py": f"from sys import argv, path  {SILENCE}F401\n",
            },
        )
        code, log = pull.run(CHECK)
        self.assertIn("## ✅ Code quality passes: nothing new to fix\n", pull.comment, log)
        self.assertIn("**4 new suppressions with a reason**", pull.comment)
        self.assertEqual(code, 0)

        for side in ("base", "head"):
            for result in ("Ruff.sarif", "Biome.sarif", "PSScriptAnalyzer.sarif", "formatting.diff"):
                with self.subTest(side=side, missing=result):
                    file = pull.out / side / result
                    file.rename(pull.out / "away")
                    code, _ = pull.run(REPORT)
                    self.assertIn(f"[![{file.stem}: did not finish]", pull.comment)
                    self.assertEqual(code, 1)
                    (pull.out / "away").rename(file)

    def test_a_linter_that_crashes_fails_the_check(self):
        pull = self.open({"a.js": ""}, TIDY, BIOME_LOG_LEVEL="missing")
        code, log = pull.run(CHECK)
        self.assertIn("[![Biome: did not finish]", pull.comment, log)
        self.assertEqual(code, 1)

    def test_only_a_new_function_over_the_complexity_limit_blocks(self):
        old = nested("old", 16)
        # Another function takes the place of an old one, under the same decorator.
        old["renamed.py"] = nested("old", 16)["old.py"]
        settings = {"complexipy.toml": 'force-exclude = true\nexclude = ["**"]\n'}
        renamed = {"renamed.py": nested("renamed", 16)["renamed.py"]}
        pull = self.open(
            old, {**nested("old", 17), **nested("fits", 15), **nested("tangled", 16), **renamed, **settings}
        )
        code, log = pull.run(CHECK)
        self.assertEqual(code, TO_FIX)
        found = re.findall(r"^new \w+: (\S+):1: .* (?:CC001|\S+Complexity)$", log, re.MULTILINE)
        self.assertEqual(sorted(found), ["renamed.py", "tangled.js", "tangled.py", "tangled.ts"], log)

        reason = "complexipy: " + "ignore"
        silenced = {
            "tangled.py": nested("tangled", 16)["tangled.py"].replace("\n", f"  # {reason} the game sets it\n", 1)
        }
        pull = self.open(old, {**old, **silenced})
        _, log = pull.run(CHECK)
        self.assertNotRegex(log, "new .* CC001")
        self.assertIn("new suppression with a reason: tangled.py:1", log)

    def test_only_a_change_that_a_linter_covers_runs_it(self):
        for base, head, tools in (
            ({}, {"README.md": "Words.\n", "a.cs": ""}, ""),
            ({}, {"a.py": ""}, "Ruff complexipy formatting"),
            ({"a.MJS": ""}, {}, "Biome formatting"),
            ({"a.ps1": ""}, {"a.ps1": "", ".github/workflows/a.yml": ""}, "PSScriptAnalyzer formatting"),
        ):
            with self.subTest(tools):
                pull = self.open({"b.md": "", **base}, {"b.md": "", **head})
                pull.run(CHECK)
                found = pull.out / "tools"
                self.assertEqual(found.read_text() if found.exists() else "\n", f"{tools}\n")


if __name__ == "__main__":
    unittest.main()
