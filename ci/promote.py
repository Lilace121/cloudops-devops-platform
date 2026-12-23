"""Replace exactly one matching image with its verified immutable digest."""
import hashlib
from pathlib import Path
import re
import sys


IMAGE = "ghcr.io/lilace121/cloudops-demo"
PULL_SECRET = "ghcr-pull-secret"
# apps/cloudops/deployment.yaml from cloudops-gitops main at 8136473.
BASELINE_SHA256 = "35403e0de66b17434a77d8fba85a0cfae350249a08870e28c61f523b90e2cb1e"


def update(path, reference, repository):
    if not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]+)?/[a-z0-9._/-]+/cloudops-demo", repository):
        raise ValueError("Unexpected image repository")
    if not re.fullmatch(re.escape(repository) + r"@sha256:[0-9a-f]{64}", reference):
        raise ValueError("Expected a verified digest for the configured repository")
    if path.is_symlink():
        raise ValueError("Refusing to edit a symlink")
    content = path.read_bytes().decode("utf-8")
    original = content
    # Change the pull secret only when migrating the exact reviewed deployment.
    source_hash = hashlib.sha256(content.replace("\r\n", "\n").encode()).hexdigest()
    if repository == IMAGE and source_hash == BASELINE_SHA256:
        content = content.replace("aliyun-acr-secret", PULL_SECRET)
        target = r"\S+/cloudops-demo:39"
    elif repository == IMAGE:
        target = re.escape(IMAGE) + r"@sha256:[0-9a-f]{64}"
    else:
        target = re.escape(repository) + r"(?::[\w.-]+|@sha256:[0-9a-f]{64})"
    pattern = re.compile(r"^( +image:[ ]+)" + target + r"(?=[ ]*\r?$)", re.M)
    result, count = pattern.subn(lambda m: m[1] + reference, content)
    if count != 1:
        raise ValueError(f"Expected one target image, got {count}")
    if result != original:
        path.write_bytes(result.encode("utf-8"))


if __name__ == "__main__":
    if sys.argv[3] != IMAGE:
        raise SystemExit("Unexpected release repository")
    update(Path(sys.argv[1]), Path(sys.argv[2]).read_text().strip(), IMAGE)
