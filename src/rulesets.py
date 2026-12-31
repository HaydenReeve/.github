"""Reports whether each repository has the rules in `rulesets/`, and applies them only with `--apply`. It works through
the GitHub CLI, with the login of the person who runs it.
"""

import argparse
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

OWNER = "HaydenReeve"
DATA = Path(__file__).parents[1] / "rulesets"
REPOSITORIES = json.loads((DATA / "repositories.json").read_text(encoding="utf-8"))
# GitHub matches a branch name's letter case, and the owner's branches are lowercase.
RULES = json.loads((DATA / "rules.json").read_text(encoding="utf-8").replace("{owner}", OWNER.lower()))
# Naming the GitHub Actions app stops a personal token or another app from reporting a required check. A workflow's own
# token still can.
GITHUB_ACTIONS = 15368


class Failed(Exception):
    """The script can't tell what a repository has."""


def gh(*arguments: str, body: dict | None = None):
    run = subprocess.run(
        ["gh", *arguments], check=False, input=json.dumps(body) if body else None, capture_output=True, encoding="utf-8"
    )
    if run.returncode:
        raise Failed(f"{run.stderr.strip()} {run.stdout.strip()}".strip())
    return json.loads(run.stdout) if run.stdout.strip() else None


def api(repository: str, path: str, method: str = "GET", body: dict | None = None):
    return gh(
        "api",
        f"repos/{OWNER}/{repository}/{path}".rstrip("/"),
        "--method",
        method,
        *(["--input", "-"] if body else []),
        body=body,
    )


def checks_rule(ruleset: dict) -> dict | None:
    return next((rule for rule in ruleset["rules"] if rule["type"] == "required_status_checks"), None)


def required_checks(ruleset: dict) -> list[dict]:
    """Gives the ruleset's own list, so adding to it changes the ruleset."""
    rule = checks_rule(ruleset)
    return rule["parameters"]["required_status_checks"] if rule else []


def wanted_rulesets(repository: str) -> list[dict]:
    """Gives the shared rulesets with the repository's own required checks, and the extra ones it asks for."""
    main, *others = deepcopy(RULES["rulesets"])
    asked = REPOSITORIES[repository]

    def checks(names: list[str]) -> list[dict]:
        return [{"context": name, "integration_id": GITHUB_ACTIONS} for name in names]

    required_checks(main).extend(checks(asked["required_checks"]))
    if asked.get("release_branches"):
        release = {
            **deepcopy(main),
            "name": "Release Branches",
            "conditions": {"ref_name": {"include": ["refs/heads/release/*"], "exclude": []}},
        }
        # `Leak guard` runs only on a pull request, so no commit has every check when the branch is created.
        checks_rule(release)["parameters"]["do_not_enforce_on_create"] = True
        others.append(release)
    if asked.get("tested_tags"):
        tested = deepcopy(RULES["tested_tags"])
        required_checks(tested).extend(checks(asked["tested_tags"]))
        others.append(tested)
    if asked.get("bare_version_tags"):
        others = json.loads(json.dumps(others).replace("refs/tags/v", "refs/tags/"))
    return [main, *others]


def ruleset_facts(ruleset: dict) -> dict:
    """Gives one entry for each part of a ruleset that the report can name."""
    facts = {part: ruleset[part] for part in ("target", "enforcement")}
    for part, patterns in ruleset["conditions"]["ref_name"].items():
        facts[f"the list of names to {part}"] = sorted(patterns)
    if "bypass_actors" not in ruleset:
        raise Failed(f"Only an admin's login can see who bypasses `{ruleset['name']}`.")
    for actor in ruleset["bypass_actors"]:
        who = (
            "admins"
            if (actor["actor_type"], actor["actor_id"]) == ("RepositoryRole", 5)
            else (f"{actor['actor_type']} {actor['actor_id']}")
        )
        facts[f"a bypass for {who}"] = actor["bypass_mode"]
    for rule in ruleset["rules"]:
        facts[f"the rule `{rule['type']}`"] = True
        facts |= {name: value for name, value in rule.get("parameters", {}).items() if name != "required_status_checks"}
    sources = {None: "from anyone", GITHUB_ACTIONS: "from GitHub Actions"}
    return facts | {
        f"the required check `{check['context']}`": sources.get(check.get("integration_id"), "from an app")
        for check in required_checks(ruleset)
    }


def setting_facts(settings: dict) -> dict:
    facts = {}
    for name, value in settings.items():
        facts |= (
            {f"{name}.{inner}": deep for inner, deep in setting_facts(value).items()}
            if (isinstance(value, dict))
            else {name: value}
        )
    return facts


def compare(live: dict, wanted: dict) -> list[str]:
    lines = []
    for name in {**wanted, **live}:
        if name not in live:
            lines.append(f"lacks {name}")
        elif name not in wanted:
            lines.append(f"has {name}, and shouldn't")
        elif live[name] != wanted[name]:
            lines.append(f"{name} is {json.dumps(live[name])}, and should be {json.dumps(wanted[name])}")
    return lines


def compare_rulesets(repository: str, removable: list[str]) -> tuple[list[str], list[tuple]]:
    """Gives a line for each difference, and the writes that would settle them."""
    live = {summary["name"]: summary["id"] for summary in api(repository, "rulesets?per_page=100")}
    lines, writes = [], []
    for wanted in wanted_rulesets(repository):
        name = wanted["name"]
        if name not in live:
            lines.append(f"{name}: the whole ruleset is missing")
            writes.append(("rulesets", "POST", wanted))
            continue
        path = f"rulesets/{live.pop(name)}"
        found = api(repository, path)
        decided = {*removable, *(check["context"] for check in required_checks(wanted))}
        kept = [check for check in required_checks(found) if check["context"] not in decided]
        # A write replaces the whole ruleset, so it must repeat each check to keep it.
        if kept and not checks_rule(wanted):
            wanted["rules"].append(deepcopy(checks_rule(found)))
            required_checks(wanted).clear()
        required_checks(wanted).extend(kept)
        lines += [
            f"{name}: requires `{check['context']}`, which the rules here don't list. `--apply` keeps it, "
            f'unless you add `--remove-check "{check["context"]}"`'
            for check in kept
        ]
        differences = compare(ruleset_facts(found), ruleset_facts(wanted))
        if differences:
            lines += [f"{name}: {line}" for line in differences]
            writes.append((path, "PUT", wanted))
    return lines + [f"{name}: an extra ruleset, which `--apply` leaves alone" for name in live], writes


def read_settings(repository: str, path: str) -> dict:
    if path != "vulnerability-alerts":
        return api(repository, path)
    # GitHub answers for this one with a status code and no body.
    try:
        api(repository, path)
        return {"enabled": True}
    except Failed as failure:
        if "HTTP 404" not in str(failure):
            raise
        return {"enabled": False}


def compare_settings(repository: str) -> tuple[list[str], list[tuple]]:
    lines, writes = [], []
    for path, settings in RULES["settings"].items():
        wanted, found = setting_facts(settings), setting_facts(read_settings(repository, path))
        differences = compare({name: value for name, value in found.items() if name in wanted}, wanted)
        if differences:
            lines += [f"{path or 'settings'}: {line}" for line in differences]
            # GitHub turns on a feature from the address alone.
            writes.append((path, "PUT" if path else "PATCH", None if settings == {"enabled": True} else settings))
    return lines, writes


def check_repository(repository: str, apply: bool, removable: list[str]) -> bool:
    """Prints how the repository differs, and settles it when told to. Gives whether the repository matches."""

    def read() -> tuple[list[str], list[tuple]]:
        rulesets, settings = compare_rulesets(repository, removable), compare_settings(repository)
        return rulesets[0] + settings[0], rulesets[1] + settings[1]

    lines, writes = read()
    print(f"{repository}: {'differs' if lines else 'matches'}", *lines, sep="\n  - ")
    if not apply or not writes:
        return not lines
    for path, method, body in writes:
        try:
            api(repository, path, method, body)
        except Failed as failure:
            print(f"{repository}: couldn't change {(body or {}).get('name') or path or 'settings'}. {failure}")
    lines, _ = read()
    print(f"{repository}: read again, and {'still differs' if lines else 'now matches'}", *lines, sep="\n  - ")
    return not lines


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Reports whether each repository has the rules in `rulesets/`.")
    parser.add_argument("repositories", nargs="*", help="the repositories to read, or all of them when you name none")
    parser.add_argument("--apply", action="store_true", help="change each repository that differs")
    parser.add_argument(
        "--remove-check",
        action="append",
        default=[],
        metavar="NAME",
        help="with --apply and a repository, stop requiring a check that the rules don't list",
    )
    options = parser.parse_args(arguments)
    if options.remove_check and not (options.apply and options.repositories):
        parser.error("--remove-check needs --apply and the name of a repository")

    owned = {
        repository["name"]: repository
        for repository in gh("repo", "list", OWNER, "--limit", "1000", "--json", "name,visibility,isArchived,isFork")
    }
    names = options.repositories or sorted(
        {name for name, repository in owned.items() if not repository["isFork"]} | set(REPOSITORIES), key=str.lower
    )
    differ = []
    for name in names:
        if name not in owned:
            print(f"{name}: not found on GitHub")
        elif owned[name]["isArchived"]:
            print(f"{name}: archived, so nobody can change it")
            continue
        elif owned[name]["visibility"] != "PUBLIC":
            print(f"{name}: private, so GitHub's free plan gives it no rulesets and no automatic merge")
            continue
        elif name not in REPOSITORIES:
            print(f"{name}: public, but not in `rulesets/repositories.json`. Add it with its required checks")
        else:
            try:
                if check_repository(name, options.apply, options.remove_check):
                    continue
            except Failed as failure:
                print(f"{name}: the script stopped here. {failure}")
        differ.append(name)
    print(f"\n{len(differ)} to fix: {', '.join(differ)}" if differ else "\nNothing to fix.")
    return 1 if differ else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main(sys.argv[1:]))
    except (Failed, FileNotFoundError) as failure:
        sys.exit(f"The GitHub CLI didn't work: {failure}")
