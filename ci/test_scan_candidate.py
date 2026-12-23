import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import run_jenkins
from scan_candidate import BLOCKED, databases, validate


class CandidateTest(unittest.TestCase):
    def setUp(self):
        names = ["com.cloudops:cloudops-demo", "org.springframework.boot:spring-boot",
                 "org.springframework:spring-webmvc", "org.apache.tomcat.embed:tomcat-embed-core",
                 "com.fasterxml.jackson.core:jackson-databind"]
        rows = [{"Name": name, "Identifier": {"PURL": name}, "FilePath": name} for name in names]
        rows[1]["Version"] = "3.5.16"
        self.java = {"Type": "jar", "Packages": rows}
        self.report = {"Results": [self.java]}
        self.sbom = {"bomFormat": "CycloneDX", "components": [{"purl": x} for x in names],
                     "dependencies": [{"ref": names[0]}]}

    def test_empty_report_partial_jar_or_missing_os_never_passes(self):
        self.assertEqual(validate(self.report, self.sbom, 0)["status"], "PASS")
        with self.assertRaises(ValueError):
            validate({"Results": []}, self.sbom, 0)
        with self.assertRaises(ValueError):
            validate(self.report, self.sbom, 0, jars=["unseen.jar"])
        with self.assertRaises(ValueError):
            validate(self.report, self.sbom, 0, image=True)
        self.sbom["components"].pop()
        with self.assertRaises(ValueError):
            validate(self.report, self.sbom, 0)

    def test_boot4_requires_jackson3_in_inventory_and_sbom(self):
        packages = self.java["Packages"]
        packages[1]["Version"] = "4.2.1"
        with self.assertRaisesRegex(ValueError, "Missing application"):
            validate(self.report, self.sbom, 0)
        name = "tools.jackson.core:jackson-databind"
        packages[-1] = {"Name": name, "Identifier": {"PURL": name}, "FilePath": name}
        with self.assertRaisesRegex(ValueError, "Missing Java component"):
            validate(self.report, self.sbom, 0)
        self.sbom["components"][-1]["purl"] = name
        self.assertEqual(validate(self.report, self.sbom, 0)["status"], "PASS")
        packages.append(dict(packages[1], Version="3.5.16"))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            validate(self.report, self.sbom, 0)

    def test_gate_exit_must_agree_with_report(self):
        with self.assertRaises(ValueError):
            validate(self.report, self.sbom, BLOCKED)
        self.java["Vulnerabilities"] = [dict(Severity="HIGH", VulnerabilityID="test-id",
                                             PkgName="test", InstalledVersion="1", FixedVersion="2")]
        self.assertEqual(validate(self.report, self.sbom, BLOCKED)["status"], "BLOCKED")
        for rc in (0, 1):
            with self.assertRaises(ValueError):
                validate(self.report, self.sbom, rc)

    def test_expired_database_is_rejected(self):
        with TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "db").mkdir()
            (cache / "db/metadata.json").write_text('{"NextUpdate":"2020-01-01T00:00:00Z"}')
            with self.assertRaisesRegex(RuntimeError, "Expired"):
                databases(cache)

    def test_changed_artifact_invalidates_archived_evidence(self):
        with TemporaryDirectory() as tmp:
            build = Path(tmp)
            folder = build / "archive/security"
            folder.mkdir(parents=True)
            jar = build / "test.jar"
            jar.write_bytes(b"first")
            files = {"sha256": jar, "gate_sha256": folder / "gate.json",
                     "sbom_sha256": folder / "sbom.cdx.json"}
            for file in files.values():
                file.touch()
            summary = {k: run_jenkins.digest(v) for k, v in files.items()}
            (folder / "summary.json").write_text(json.dumps(summary))
            self.assertEqual(run_jenkins.security_report(build, jar), summary)
            for file in files.values():
                original = file.read_bytes()
                file.write_bytes(b"modified")
                with self.assertRaises(ValueError):
                    run_jenkins.security_report(build, jar)
                file.write_bytes(original)
