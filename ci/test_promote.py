import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from unittest.mock import patch

from promote import IMAGE, PULL_SECRET, update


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

    def test_ghcr_bootstrap_then_digest_only(self):
        old = "  - name: aliyun-acr-secret\n  image: old.example/team/cloudops-demo:39\n"
        baseline = hashlib.sha256(old.encode()).hexdigest()
        first = IMAGE + "@sha256:" + "1" * 64
        second = IMAGE + "@sha256:" + "2" * 64
        with patch("promote.BASELINE_SHA256", baseline):
            for eol in ("\n", "\r\n"):
                self.file.write_bytes(old.replace("\n", eol).encode())
                for ref in (first, first, second):
                    update(self.file, ref, IMAGE)
                    expected = f"  - name: {PULL_SECRET}{eol}  image: {ref}{eol}"
                    self.assertEqual(self.file.read_bytes(), expected.encode())

    def test_ghcr_rejects_unreviewed_sources_and_other_destinations(self):
        ref = IMAGE + "@sha256:" + "1" * 64
        for source, dest in (("other.example/team/cloudops-demo:39", ref), (IMAGE + ":latest", ref),
                             (ref, self.ref), (ref, IMAGE + ":latest"), (ref, ref[:-1])):
            original = f"  image: {source}\n".encode()
            self.file.write_bytes(original)
            with self.assertRaises(ValueError):
                update(self.file, dest, IMAGE)
            self.assertEqual(self.file.read_bytes(), original)
