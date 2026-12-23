"""Check a local Spring Boot JAR or docker-save archive with the project's Trivy gate."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


TRIVY_SHA256 = "74620b113b62939febd6c6665a211edec41ad9692d5685ec19c474eef3c161a6"
LINUX_TRIVY_SHA256 = "ced1c210b96d6c27142c6d08b2abcd5a818cc3248c9d98deb23e8f93ed39ac37"
BLOCKED = 10


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def databases(cache):
    versions = {}
    for folder in ("db", "java-db"):
        meta = read_json(cache / folder / "metadata.json")
        expires = datetime.fromisoformat(meta["NextUpdate"].replace("Z", "+00:00"))
        if expires <= datetime.now(timezone.utc):
            raise RuntimeError(f"Expired {folder}. Refresh the Trivy cache before scanning.")
        versions[folder] = meta["UpdatedAt"]
    return versions


def validate(report, sbom, returncode, *, image=False, jars=()):
    results = report["Results"]
    packages = [p for r in results if r["Type"] == "jar" for p in r["Packages"]]
    boot_versions = {p.get("Version") for p in packages if p["Name"] == "org.springframework.boot:spring-boot"}
    if len(boot_versions) != 1:
        raise ValueError("Missing or ambiguous Spring Boot version")
    # Historical Boot 3 archives still use Jackson 2. Boot 4 must include Jackson 3.
    jackson = {"3": "com.fasterxml.jackson.core:jackson-databind",
               "4": "tools.jackson.core:jackson-databind"}.get(str(boot_versions.pop()).partition(".")[0])
    if jackson is None:
        raise ValueError("Unsupported Spring Boot version")
    required = {"com.cloudops:cloudops-demo", "org.springframework.boot:spring-boot",
                "org.springframework:spring-webmvc", "org.apache.tomcat.embed:tomcat-embed-core", jackson}
    if not required.issubset({p["Name"] for p in packages}):
        raise ValueError("Missing application or framework packages")
    if image and not any(r.get("Class") == "os-pkgs" and r.get("Packages") for r in results):
        raise ValueError("Missing OS inventory")
    detected = {p["FilePath"].split("/BOOT-INF/lib/")[-1] for p in packages}
    if set(jars) - detected:
        raise ValueError("Missing nested JARs")
    if sbom["bomFormat"] != "CycloneDX" or not sbom.get("dependencies"):
        raise ValueError("Incomplete CycloneDX document")
    purls = {p.get("purl") for p in sbom["components"]}
    if any(p["Identifier"]["PURL"] not in purls for p in packages):
        raise ValueError("Missing Java component in SBOM")
    findings = [v for r in results for v in r.get("Vulnerabilities", [])]
    if returncode not in (0, BLOCKED) or bool(findings) != (returncode == BLOCKED):
        raise ValueError("Inconsistent Trivy gate result")
    return dict(status="BLOCKED" if findings else "PASS", java_packages=len(packages),
                components=len(sbom["components"]), severity=dict(Counter(v["Severity"] for v in findings)),
                findings=[{k: v[k] for k in ("VulnerabilityID", "PkgName", "InstalledVersion",
                                             "FixedVersion", "Severity")} for v in findings])


def scan(artifact, output, tools):
    cache = tools / "cache"
    if sys.platform == "linux":
        exe, expected = tools / "trivy", LINUX_TRIVY_SHA256
    else:
        exe, expected = tools / "trivy.exe", TRIVY_SHA256
    if digest(exe) != expected:
        raise ValueError("Unexpected Trivy binary")
    db = databases(cache)
    output.mkdir(parents=True, exist_ok=False)
    raw, bom = output / "gate.json", output / "sbom.cdx.json"
    sha = digest(artifact)
    image = artifact.suffix == ".tar"
    jars = []
    with tempfile.TemporaryDirectory() as tmp:
        if image:
            target = ["--input", str(artifact.resolve())]
        elif artifact.suffix == ".jar":
            copy = Path(tmp) / artifact.name
            shutil.copyfile(artifact, copy)
            with zipfile.ZipFile(copy) as jar:
                jars = [n.removeprefix("BOOT-INF/lib/") for n in jar.namelist()
                        if n.startswith("BOOT-INF/lib/") and n.endswith(".jar")]
            if not jars or digest(copy) != sha:
                raise ValueError("Expected an intact Spring Boot JAR")
            target = [tmp]
        else:
            raise ValueError("Expected .jar or .tar")
        # Trivy fs may ignore packaged dependencies. rootfs visits the embedded JARs.
        cmd = [str(exe), "image" if image else "rootfs", "--cache-dir", str(cache),
               "--skip-db-update", "--skip-java-db-update", "--offline-scan", "--disable-telemetry",
               "--skip-version-check", "--no-progress", "--timeout", "6m", "--scanners", "vuln",
               "--severity", "HIGH,CRITICAL", "--ignore-unfixed", "--exit-code", str(BLOCKED),
               "--list-all-pkgs", "--format", "json", "--output", str(raw), *target]
        rc = subprocess.run(cmd).returncode
        if rc not in (0, BLOCKED):
            raise RuntimeError(f"Trivy failed with exit code {rc}")
    if digest(artifact) != sha:
        raise ValueError("Artifact changed during scan")
    subprocess.run([str(exe), "convert", "--format", "cyclonedx", "--output", str(bom), str(raw)],
                   check=True, timeout=90)
    report = read_json(raw)
    summary = validate(report, read_json(bom), rc, image=image, jars=jars)
    summary.update(artifact=artifact.name, sha256=sha, scanner=report["Trivy"]["Version"],
                   databases=db, sbom_sha256=digest(bom), gate_sha256=digest(raw))
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("TRIVY_" + summary["status"], summary["severity"], "components", summary["components"])
    return rc


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("artifact", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    tools = Path(os.environ.get("CLOUDOPS_TRIVY", Path(__file__).resolve().parents[2] / ".tools/trivy"))
    raise SystemExit(scan(args.artifact, args.output, tools))
