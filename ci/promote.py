"""Replace exactly one matching image with its verified immutable digest."""
from pathlib import Path
import re
import sys


def update(path, reference, repository):
    if not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]+)?/[a-z0-9._/-]+/cloudops-demo", repository):
        raise ValueError("Unexpected image repository")
    if not re.fullmatch(re.escape(repository) + r"@sha256:[0-9a-f]{64}", reference):
        raise ValueError("Expected a verified digest for the configured repository")
    content = path.read_bytes().decode("utf-8")
    pattern = re.compile(r"^( +image:[ ]+)" + re.escape(repository) +
                         r"(?::[\w.-]+|@sha256:[0-9a-f]{64})(?=[ ]*\r?$)", re.M)
    result, count = pattern.subn(lambda m: m[1] + reference, content)
    if count != 1:
        raise ValueError(f"Expected one target image, got {count}")
    if result != content:
        path.write_bytes(result.encode("utf-8"))


if __name__ == "__main__":
    update(Path(sys.argv[1]), Path(sys.argv[2]).read_text().strip(), sys.argv[3])
