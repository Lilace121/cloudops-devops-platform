from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from promote import update


class PromotionTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "deployment.yaml"
        self.repo = "registry.example/team/cloudops-demo"
        self.ref = self.repo + "@sha256:" + "a" * 64
        self.line = f"  image: {self.repo}:39\r\n"
        self.file.write_bytes(self.line.encode())

    def test_idempotent_and_preserves_sidecar(self):
        other = "  image: other:39\r\n"
        self.file.write_bytes((other + self.line).encode())
        for _ in range(2):
            update(self.file, self.ref, self.repo)
            self.assertEqual(self.file.read_bytes(), (other + "  image: " + self.ref + "\r\n").encode())

    def test_fails_closed(self):
        for ref in (self.repo + ":39", self.ref[:-1], "x" + self.ref, self.ref + "\nextra"):
            with self.assertRaises(ValueError):
                update(self.file, ref, self.repo)
            self.assertEqual(self.file.read_bytes(), self.line.encode())

    def test_ambiguous_or_missing_target(self):
        for count in (0, 2):
            content = (count * self.line).encode()
            self.file.write_bytes(content)
            with self.assertRaises(ValueError):
                update(self.file, self.ref, self.repo)
            self.assertEqual(self.file.read_bytes(), content)
