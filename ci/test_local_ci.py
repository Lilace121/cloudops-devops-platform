from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import check_jar
import run_jenkins as ci


class LocalCITest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_modified_runtime_is_rejected_before_boot(self):
        (self.root / "ci").mkdir()
        (self.root / "jenkins.war").write_bytes(b"bad")
        (self.root / "ci/jenkins-local.lock").write_text("0" * 64 + " jenkins.war test\n")
        home = self.root / "home"
        home.mkdir()
        with patch.object(ci, "ROOT", self.root), patch.object(ci, "JENKINS", self.root):
            with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
                ci.prepare_runtime(home)
        self.assertFalse((home / "cloudops-local-only").exists())

    def test_missing_or_incomplete_results_are_rejected(self):
        with self.assertRaises(ValueError):
            ci.test_counts(self.root)
        xml = self.root / "TEST-example.xml"
        for field in ("errors", "failures", "skipped"):
            counts = dict(tests=2, errors=0, failures=0, skipped=0)
            counts[field] = 1
            xml.write_text("<testsuite " + " ".join(f'{k}="{v}"' for k, v in counts.items()) + "/>")
            with self.assertRaises(ValueError):
                ci.test_counts(self.root)

    def test_port_belongs_to_started_server(self):
        log = self.root / "tomcat.log"
        log.write_text("Tomcat initialized with port 0 (http)\nTomcat started on port 49123 (http)")
        proc = Mock()
        proc.poll.return_value = None
        self.assertEqual(check_jar.wait_for_port(proc, log), "49123")
        proc.poll.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "exited"):
            check_jar.wait_for_port(proc, log)

    def test_failed_smoke_test_stops_only_started_process(self):
        with patch.dict("os.environ", CLOUDOPS_SNAPSHOT="test", BUILD_NUMBER="1"), \
                patch("check_jar.subprocess.Popen") as popen, \
                patch("check_jar.wait_for_port", return_value="49123"), \
                patch("check_jar.check", side_effect=RuntimeError("unhealthy")):
            popen.return_value.poll.return_value = None
            with self.assertRaisesRegex(RuntimeError, "unhealthy"):
                check_jar.main()
            popen.return_value.terminate.assert_called_once()
            popen.return_value.wait.assert_called_once_with(timeout=10)
