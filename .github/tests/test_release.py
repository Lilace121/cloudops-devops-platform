"""Check the workflow and its fail-closed policy without release credentials."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ci"))
import gitops
import release_guard
import scan_candidate


class ReleaseGuardTest(unittest.TestCase):
    def setUp(self):
        self.env = {
            "protection_rules": [{"type": "required_reviewers", "reviewers": [{"id": 1}]}],
            "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True},
        }
        self.branches = {"total_count": 1, "branch_policies": [{"name": "main", "type": "branch"}]}

    def check(self, env, rules):
        with patch.object(release_guard, "api", side_effect=[env, rules]):
            release_guard.check_environment("release")

    def test_only_reviewed_main_can_publish(self):
        self.check(self.env, self.branches)
        for rules in ([], [{"type": "required_reviewers", "reviewers": []}]):
            with self.assertRaises(ValueError):
                self.check(dict(self.env, protection_rules=rules), self.branches)
        with self.assertRaises(ValueError):
            self.check(dict(self.env, deployment_branch_policy=None), self.branches)
        for name, kind in (("main", "tag"), ("*", "branch"), ("review", "branch")):
            bad = deepcopy(self.branches)
            bad["branch_policies"] = [{"name": name, "type": kind}]
            with self.assertRaises(ValueError):
                self.check(self.env, bad)
        with self.assertRaises(ValueError):
            self.check(self.env, dict(self.branches, total_count=2))

    def test_stale_commit_is_rejected(self):
        with patch.object(release_guard, "api", return_value={"commit": {"sha": "a" * 40}}):
            release_guard.check_main("a" * 40)
            for invalid in ("a" * 7, "b" * 40, "main"):
                with self.assertRaises(ValueError):
                    release_guard.check_main(invalid)

    def test_substituted_linux_scanner_is_rejected(self):
        with patch.object(sys, "platform", "linux"), patch.object(scan_candidate, "digest", return_value="0" * 64):
            with self.assertRaisesRegex(ValueError, "Unexpected Trivy"):
                scan_candidate.scan(Path("app.jar"), Path("output"), ROOT)


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.workflow = yaml.load((ROOT / ".github/workflows/cloudops.yml").read_text(), Loader=yaml.BaseLoader)
        self.jobs = self.workflow["jobs"]

    def test_read_only_default_and_pinned_actions(self):
        self.assertEqual(self.workflow["permissions"], {"actions": "read", "contents": "read"})
        events = self.workflow["on"]
        self.assertEqual(set(events), {"pull_request", "push", "workflow_dispatch"})
        self.assertEqual(events["workflow_dispatch"]["inputs"]["publish"]["default"], "false")
        ci = self.jobs["candidate"]
        self.assertNotIn("permissions", ci)
        self.assertNotIn("environment", ci)
        self.assertNotIn("secrets.", str(ci))
        for job in self.jobs.values():
            for step in job["steps"]:
                if "uses" in step:
                    self.assertRegex(step["uses"], r"^actions/[\w-]+@[a-f0-9]{40}$")
                    if "checkout@" in step["uses"]:
                        self.assertEqual(step["with"]["persist-credentials"], "false")

    def test_two_separate_approvals(self):
        for job, parent, environment in (("publish", "candidate", "release"),
                                         ("promotion", "publish", "gitops-review")):
            spec = self.jobs[job]
            self.assertEqual((spec["needs"], spec["environment"]), (parent, environment))
            self.assertNotIn("||", spec["if"])
            for guard in ("github.event_name == 'workflow_dispatch'", "inputs.publish",
                          "github.ref == 'refs/heads/main'", "github.ref_protected",
                          "vars.CLOUDOPS_RELEASE_ENABLED == 'true'"):
                self.assertIn(guard, spec["if"])
        self.assertNotIn("permissions", self.jobs["promotion"])
        self.assertIn("needs.publish.outputs.verified != ''", self.jobs["promotion"]["if"])
        self.assertNotIn("GITOPS_PRIVATE_KEY", str(self.jobs["publish"]))
        self.assertNotIn("ACR_PASSWORD", str(self.jobs["promotion"]))

    def test_ghcr_publisher_and_promotion_use_same_package(self):
        job = self.jobs["publish"]
        self.assertEqual(job["permissions"]["packages"], "write")
        self.assertEqual(job["permissions"]["id-token"], "write")
        self.assertNotIn("secrets.", str(job))
        self.assertNotIn("ACR_", str(self.workflow))
        script = (ROOT / "ci/publish.sh").read_text()
        self.assertEqual(script.count("docker login"), 1)
        self.assertIn('docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin', script)
        self.assertIn("repository=" + gitops.IMAGE + "\n", script)
        self.assertIn(gitops.IMAGE, str(self.jobs["promotion"]))
        self.assertIn("unset COSIGN_REPOSITORY", script)
        self.assertNotIn("ACR_", script)
        self.assertEqual(gitops.IMAGE, "ghcr.io/lilace121/cloudops-demo")
        self.assertEqual(gitops.PULL_SECRET, "ghcr-pull-secret")
        self.assertNotIn("aliyun-acr", (ROOT / "Jenkinsfile").read_text())

    def test_verify_before_output(self):
        script = (ROOT / "ci/publish.sh").read_text()
        sequence = ["sha256sum -c", "docker load", "test \"$id\"", "release_guard.py", "docker push",
                    "docker pull", "sign --yes", "--certificate-identity", "--certificate-oidc-issuer",
                    "--certificate-github-workflow-sha", "verified=%s"]
        positions = [script.index(s) for s in sequence]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("docker build", script)
        self.assertNotRegex(script, r"--insecure|--tlog-upload=false")
