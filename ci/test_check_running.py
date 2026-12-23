from unittest import TestCase
from unittest.mock import patch

import check_running


class RunningCheckTest(TestCase):
    def test_requires_local_port(self):
        self.assertEqual(check_running.port_number("127.0.0.1:18081"), 18081)
        for bad in ["0.0.0.0:8081", "localhost:8081", "127.0.0.1:0", "127.0.0.1:65536",
                    "127.0.0.1:8081\n127.0.0.1:8082"]:
            with self.assertRaises(ValueError):
                check_running.port_number(bad)

    def test_wrong_revision_stops_before_quote(self):
        health = (200, b'{"status":"UP"}')
        with patch.object(check_running, "request", side_effect=[
                health, health, (200, b"CloudOps"), (200, b"/api/v1/overview"), (200, b".diagram"),
                (200, b'{"service":"cloudops-demo","revision":"stale","buildNumber":"123"}')]) as http:
            with self.assertRaisesRegex(RuntimeError, "build"):
                check_running.check("127.0.0.1:8081", "current", "123")
            self.assertTrue(all(len(call.args) == 2 for call in http.call_args_list))
