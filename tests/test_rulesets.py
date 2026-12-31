"""Tests the ruleset script against a stand-in for GitHub. It uses made-up repository names."""

import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from subprocess import CompletedProcess
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

import rulesets

OWNER, ACTIONS = "HaydenReeve", 15368
ADMINS = {"actor_id": 5, "actor_type": "RepositoryRole"}
VERSIONS = "refs/tags/v[0-9]*.[0-9]*.[0-9]*"


def ruleset(name, target, include, exclude, rules):
    return {
        "name": name,
        "target": target,
        "source_type": "Repository",
        "enforcement": "active",
        "conditions": {"ref_name": {"exclude": exclude, "include": include}},
        "bypass_actors": [],
        "rules": rules,
    }


def main_ruleset(*checks):
    return ruleset(
        "Main",
        "branch",
        ["~DEFAULT_BRANCH"],
        [],
        [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 0,
                    "dismiss_stale_reviews_on_push": False,
                    "required_reviewers": [],
                    "require_code_owner_review": False,
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": True,
                    "require_extra_approval_for_unattributed_changes": True,
                    "allowed_merge_methods": ["squash"],
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "do_not_enforce_on_create": False,
                    "required_status_checks": [{"context": name, "integration_id": ACTIONS} for name in checks],
                },
            },
        ],
    )


def good_repository(*checks):
    """A repository in GitHub's own words, with every approved rule."""
    return {
        "visibility": "PUBLIC",
        "isArchived": False,
        "isFork": False,
        "rulesets": [
            ruleset(
                "Conventional Names",
                "branch",
                ["~ALL"],
                [f"refs/heads/{OWNER.lower()}/**/*", "refs/heads/release/*", "refs/heads/dependabot/**/*"],
                [{"type": "creation"}],
            ),
            ruleset("Conventional Tag Names", "tag", ["~ALL"], [VERSIONS], [{"type": "creation"}]),
            main_ruleset(*(checks or ["Unit tests", "Leak guard"])),
            ruleset("Version Tags", "tag", [VERSIONS], [], [{"type": "deletion"}, {"type": "update"}]),
        ],
        "settings": {
            "": {
                "has_wiki": True,
                "allow_squash_merge": True,
                "allow_merge_commit": False,
                "allow_rebase_merge": False,
                "allow_auto_merge": True,
                "allow_update_branch": True,
                "delete_branch_on_merge": True,
                "squash_merge_commit_title": "PR_TITLE",
                "squash_merge_commit_message": "PR_BODY",
                "security_and_analysis": {
                    "secret_scanning": {"status": "enabled"},
                    "secret_scanning_push_protection": {"status": "enabled"},
                },
            },
            "actions/permissions/workflow": {
                "default_workflow_permissions": "read",
                "can_approve_pull_request_reviews": False,
            },
            "vulnerability-alerts": {"enabled": True},
            "automated-security-fixes": {"enabled": True, "paused": False},
            "private-vulnerability-reporting": {"enabled": True},
        },
    }


class GitHub:
    """Answers the calls that the script makes to `gh`, and keeps what it writes."""

    def __init__(self, repositories):
        self.repositories, self.writes = repositories, 0
        self.ignores_writes, self.fails, self.refuses = False, None, None

    def __call__(self, command, input=None, **_):
        if command[1:3] == ["repo", "list"]:
            shown = "visibility", "isArchived", "isFork"
            return self.answer(
                [
                    {"name": name, **{key: repository[key] for key in shown}}
                    for name, repository in self.repositories.items()
                ]
            )
        _, _, address, _, method, *_ = command
        name, _, path = address.removeprefix(f"repos/{OWNER}/").partition("/")
        repository, path = self.repositories[name], path.partition("?")[0]
        if name == self.fails:
            return CompletedProcess(command, 1, "", "gh: Server Error (HTTP 502)")
        if repository["visibility"] == "PRIVATE":
            return CompletedProcess(command, 1, "", "gh: Upgrade to GitHub Pro (HTTP 403)")
        if method != "GET":
            self.writes += 1
            if path == self.refuses:
                return CompletedProcess(command, 1, "", "gh: Validation Failed (HTTP 422)")
            if not self.ignores_writes:
                self.write(repository, path, json.loads(input) if input else {"enabled": True})
            return self.answer(None)
        kind, _, number = path.partition("/")
        if path == "vulnerability-alerts":
            on = repository["settings"][path]["enabled"]
            return self.answer(None) if on else CompletedProcess(command, 1, "", "gh: Not Found (HTTP 404)")
        if kind != "rulesets":
            return self.answer(repository["settings"][path])
        return self.answer(
            repository["rulesets"][int(number)]
            if number
            else [{"id": place, "name": found["name"]} for place, found in enumerate(repository["rulesets"])]
        )

    def write(self, repository, path, body):
        kind, _, number = path.partition("/")
        if kind != "rulesets":
            repository["settings"][path] |= body
        elif number:
            repository["rulesets"][int(number)] = body
        else:
            repository["rulesets"].append(body)

    @staticmethod
    def answer(content):
        return CompletedProcess([], 0, "" if content is None else json.dumps(content), "")


class RulesetTests(unittest.TestCase):
    def setUp(self):
        self.example = good_repository()
        self.github = GitHub({"example": self.example})
        self.listed = {"example": {"required_checks": ["Unit tests"]}}
        self.enterContext(mock.patch.object(rulesets, "REPOSITORIES", self.listed))
        self.enterContext(mock.patch.object(rulesets.subprocess, "run", self.github))

    def run_script(self, *arguments):
        with redirect_stdout(StringIO()) as out:
            code = rulesets.main(list(arguments))
        return code, out.getvalue()

    def ruleset(self, name):
        return next(found for found in self.example["rulesets"] if found["name"] == name)

    def required(self, name="Main"):
        return [check["context"] for check in self.ruleset(name)["rules"][-1]["parameters"]["required_status_checks"]]

    def test_a_repository_that_matches(self):
        code, report = self.run_script("--apply")
        self.assertEqual((code, self.github.writes), (0, 0), report)
        self.assertIn("example: matches", report)

    def test_drift_is_named_and_only_apply_settles_it(self):
        def bypass_main(example):
            example["rulesets"][2]["bypass_actors"] = [{**ADMINS, "bypass_mode": "pull_request"}]

        def dismiss_approvals(example):
            example["rulesets"][2]["rules"][2]["parameters"]["dismiss_stale_reviews_on_push"] = True

        def allow_force_push(example):
            del example["rulesets"][2]["rules"][1]

        def accept_a_faked_check(example):
            example["rulesets"][2]["rules"][-1]["parameters"]["required_status_checks"][0]["integration_id"] = None

        def turn_off_main(example):
            example["rulesets"][2]["enforcement"] = "disabled"

        def delete_version_tags(example):
            del example["rulesets"][3]

        def allow_any_branch_name(example):
            example["rulesets"][0]["conditions"]["ref_name"]["exclude"].append("refs/heads/*")

        def allow_merge_commits(example):
            example["settings"][""]["allow_merge_commit"] = True

        def stop_push_protection(example):
            example["settings"][""]["security_and_analysis"]["secret_scanning_push_protection"]["status"] = "disabled"

        def let_workflows_write(example):
            example["settings"]["actions/permissions/workflow"]["default_workflow_permissions"] = "write"

        def stop_alerts(example):
            example["settings"]["vulnerability-alerts"]["enabled"] = False

        for drift, line in (
            (bypass_main, "Main: has a bypass for admins, and shouldn't"),
            (dismiss_approvals, "Main: dismiss_stale_reviews_on_push is true, and should be false"),
            (allow_force_push, "Main: lacks the rule `non_fast_forward`"),
            (accept_a_faked_check, 'Main: the required check `Unit tests` is "from anyone"'),
            (turn_off_main, 'Main: enforcement is "disabled", and should be "active"'),
            (delete_version_tags, "Version Tags: the whole ruleset is missing"),
            (allow_any_branch_name, "Conventional Names: the list of names to exclude is"),
            (allow_merge_commits, "settings: allow_merge_commit is true, and should be false"),
            (stop_push_protection, 'secret_scanning_push_protection.status is "disabled", and should be "enabled"'),
            (let_workflows_write, 'default_workflow_permissions is "write", and should be "read"'),
            (stop_alerts, "vulnerability-alerts: enabled is false, and should be true"),
        ):
            with self.subTest(drift.__name__):
                self.setUp()
                drift(self.example)
                drifted = deepcopy(self.example)
                code, report = self.run_script()
                self.assertEqual((code, self.example), (1, drifted))
                self.assertIn(line, report)
                self.assertEqual(report.count("\n  - "), 1, report)

                code, report = self.run_script("--apply")
                self.assertEqual(code, 0, report)
                self.assertLess(report.index(line), report.index("now matches"))
                self.assertEqual(self.example["settings"], good_repository()["settings"])
                self.assertEqual(self.run_script()[0], 0)

    def test_a_lost_required_check_comes_back(self):
        self.example["rulesets"][2] = main_ruleset("Unit tests")
        self.assertIn("Main: lacks the required check `Leak guard`", self.run_script()[1])
        self.assertEqual(self.run_script("--apply")[0], 0)
        self.assertCountEqual(self.required(), ["Unit tests", "Leak guard"])

    def test_a_required_check_goes_only_when_told(self):
        self.example["rulesets"][2] = main_ruleset("Docs lint", "Leak guard")
        code, report = self.run_script("--apply")
        self.assertEqual(code, 1)
        self.assertIn("requires `Docs lint`, which the rules here don't list", report)
        self.assertCountEqual(self.required(), ["Docs lint", "Leak guard", "Unit tests"])

        # Without a repository's name, this would remove the check from every repository.
        with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
            self.run_script("--apply", "--remove-check", "Docs lint")
        code, report = self.run_script(
            "example", "--apply", "--remove-check", "Docs lint", "--remove-check", "Leak guard"
        )
        self.assertEqual(code, 0, report)
        self.assertIn("has the required check `Docs lint`, and shouldn't", report)
        self.assertCountEqual(self.required(), ["Leak guard", "Unit tests"])

    def test_a_check_on_a_ruleset_that_should_have_none_goes_only_when_told(self):
        self.example["settings"][""]["allow_merge_commit"] = True
        versions, gate = self.ruleset("Version Tags"), main_ruleset("Tag gate")["rules"][-1]
        versions["rules"] = [*versions["rules"], gate]
        code, report = self.run_script("--apply")
        self.assertEqual((code, self.required("Version Tags")), (1, ["Tag gate"]), report)
        self.assertIn("Version Tags: requires `Tag gate`", report)

        code, report = self.run_script("example", "--apply", "--remove-check", "Tag gate")
        self.assertEqual((code, len(self.ruleset("Version Tags")["rules"])), (0, 2), report)

    def test_private_and_archived_repositories_are_explained(self):
        self.github.repositories |= {
            "secret": {**good_repository(), "visibility": "PRIVATE"},
            "old": {**good_repository(), "isArchived": True},
            "fork": {**good_repository(), "isFork": True},
        }
        code, report = self.run_script("--apply")
        self.assertEqual((code, self.github.writes), (0, 0), report)
        self.assertIn("secret: private, so GitHub's free plan gives it no rulesets and no automatic merge", report)
        self.assertIn("old: archived", report)
        self.assertNotIn("fork", report)

    def test_a_repository_that_nobody_listed_is_not_a_match(self):
        self.github.repositories["new"] = good_repository()
        self.listed["renamed"] = {"required_checks": []}
        code, report = self.run_script("--apply")
        self.assertEqual((code, self.github.writes), (1, 0), report)
        self.assertIn("new: public, but not in `rulesets/repositories.json`", report)
        self.assertIn("renamed: not found on GitHub", report)
        self.assertEqual(self.run_script("example")[0], 0)

    def test_release_branches_hold_to_the_rules_of_main(self):
        self.listed["example"]["release_branches"] = True
        self.assertIn("Release Branches: the whole ruleset is missing", self.run_script()[1])
        self.assertEqual(self.run_script("--apply")[0], 0)
        release, main = self.ruleset("Release Branches"), self.ruleset("Main")
        self.assertEqual(release["conditions"]["ref_name"]["include"], ["refs/heads/release/*"])
        self.assertCountEqual(self.required("Release Branches"), ["Unit tests", "Leak guard"])
        self.assertEqual((release["rules"][:-1], release["bypass_actors"]), (main["rules"][:-1], []))
        # A new branch starts at a commit that has no `Leak guard` result, and nobody can bypass the ruleset.
        self.assertIs(release["rules"][-1]["parameters"]["do_not_enforce_on_create"], True)

        del self.listed["example"]["release_branches"]
        self.assertIn("Release Branches: an extra ruleset, which `--apply` leaves alone", self.run_script("--apply")[1])
        self.assertIn(release, self.example["rulesets"])

    def test_a_version_tag_needs_passed_tests_where_a_repository_asks(self):
        # A pull request also needs a check that never runs on `main`, so a tag can't need it.
        self.listed["example"] = {"required_checks": ["Unit tests", "Prose quality"], "tested_tags": ["Unit tests"]}
        self.assertIn("Tested Tags: the whole ruleset is missing", self.run_script()[1])
        self.assertEqual(self.run_script("--apply")[0], 0)
        tested = self.ruleset("Tested Tags")
        self.assertEqual((tested["target"], tested["conditions"]["ref_name"]["include"]), ("tag", [VERSIONS]))
        self.assertEqual((tested["enforcement"], tested["bypass_actors"]), ("active", []))
        self.assertCountEqual(self.required("Main"), ["Leak guard", "Unit tests", "Prose quality"])
        self.assertEqual(self.required("Tested Tags"), ["Unit tests"])
        self.assertIs(tested["rules"][-1]["parameters"]["do_not_enforce_on_create"], False)

    def test_version_tags_lose_the_v_only_in_the_repository_that_asks(self):
        self.github.repositories["other"] = good_repository()
        self.listed["other"] = {"required_checks": ["Unit tests"]}
        self.listed["example"] |= {"tested_tags": ["Unit tests"], "bare_version_tags": True}
        code, report = self.run_script("--apply")
        self.assertEqual(code, 0, report)
        self.assertIn("other: matches", report)
        tags = "Conventional Tag Names", "Version Tags", "Tested Tags"
        allowed, protected, tested = (self.ruleset(name)["conditions"]["ref_name"] for name in tags)
        self.assertEqual(
            (allowed["exclude"], protected["include"], tested["include"]), (["refs/tags/[0-9]*.[0-9]*.[0-9]*"],) * 3
        )

    def test_a_refused_change_is_named_and_the_rest_still_happens(self):
        self.ruleset("Main")["bypass_actors"] = [{**ADMINS, "bypass_mode": "always"}]
        self.example["settings"][""]["allow_merge_commit"] = True
        self.github.refuses = "rulesets/2"
        code, report = self.run_script("--apply")
        self.assertEqual(code, 1)
        self.assertIn("example: couldn't change Main. gh: Validation Failed (HTTP 422)", report)
        again = report.partition("example: read again, and still differs")[2]
        self.assertIn("Main: has a bypass for admins", again)
        self.assertNotIn("allow_merge_commit", again)
        self.assertFalse(self.example["settings"][""]["allow_merge_commit"])

    def test_a_change_that_github_ignores_is_not_a_match(self):
        self.example["settings"][""]["allow_merge_commit"] = True
        self.github.ignores_writes = True
        code, report = self.run_script("--apply")
        self.assertEqual(code, 1)
        self.assertIn("example: read again, and still differs", report)

    def test_a_bypass_list_that_the_login_cannot_see_is_not_a_match(self):
        del self.ruleset("Main")["bypass_actors"]
        code, report = self.run_script()
        self.assertEqual(code, 1)
        self.assertIn("example: the script stopped here. Only an admin's login can see who bypasses `Main`.", report)

    def test_a_repository_that_cannot_be_read_is_not_a_match(self):
        self.github.repositories["second"], self.listed["second"] = good_repository(), self.listed["example"]
        self.github.fails = "example"
        code, report = self.run_script()
        self.assertEqual(code, 1)
        self.assertIn("example: the script stopped here. gh: Server Error (HTTP 502)", report)
        self.assertIn("second: matches", report)


if __name__ == "__main__":
    unittest.main()
