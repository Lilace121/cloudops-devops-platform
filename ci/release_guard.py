"""Require approved environments for this main commit before publishing or promoting."""
import json
import os
import re
import subprocess


def api(path):
    return json.loads(subprocess.check_output(
        ["gh", "api", "repos/Lilace121/cloudops-devops-platform/" + path], timeout=30))


def check_environment(name):
    env = api("environments/" + name)
    if not any(rule["type"] == "required_reviewers" and rule.get("reviewers")
               for rule in env["protection_rules"]):
        raise ValueError(f"Missing reviewers for {name}")
    policy = env["deployment_branch_policy"]
    if not policy or not policy["custom_branch_policies"] or policy["protected_branches"]:
        raise ValueError(f"Set a custom main branch restriction for {name}")
    rules = api("environments/" + name + "/deployment-branch-policies")
    if rules["total_count"] != 1 or [(r["name"], r["type"]) for r in rules["branch_policies"]] != [
            ("main", "branch")]:
        raise ValueError(f"Only the main branch may enter {name}")


def check_main(sha):
    if not re.fullmatch("[0-9a-f]{40}", sha) or api("branches/main")["commit"]["sha"] != sha:
        raise ValueError("The release commit must still be the tip of main")


if __name__ == "__main__":
    for environment in ("release", "gitops-review"):
        check_environment(environment)
    check_main(os.environ["GITHUB_SHA"])
