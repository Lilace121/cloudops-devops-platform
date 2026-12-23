"""Run one trusted workspace snapshot in a temporary, loopback-only Windows Jenkins."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import xml.etree.ElementTree as ET

from scan_candidate import databases


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT.parent / ".tools"
JENKINS = TOOLS / "jenkins-local"
APP = Path("app/cloudops-demo")
JAR = APP / "target/cloudops-demo-1.0.jar"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare_runtime(home):
    lock = ROOT / "ci/jenkins-local.lock"
    (home / "plugins").mkdir()
    core = None
    for line in lock.read_text("ascii").splitlines():
        sha, name, version = line.split()
        if not re.fullmatch(r"jenkins\.war|plugins/[a-z0-9-]+\.jpi", name):
            raise ValueError("Invalid artifact name")
        path = home / name
        if path.exists():
            raise ValueError("Duplicate artifact " + name)
        shutil.copyfile(JENKINS / name, path)
        if digest(path) != sha:
            raise ValueError("Checksum mismatch for " + name)
        if name == "jenkins.war":
            core = version
    if not core:
        raise ValueError("Missing Jenkins core")
    (home / "cloudops-local-only").touch()
    return core


def snapshot(workspace):
    inputs = [ROOT / "Jenkinsfile", ROOT / APP / "pom.xml", ROOT / "ci/Jenkinsfile.windows",
              ROOT / "ci/local_job.groovy", ROOT / "ci/jenkins-local.lock",
              *sorted((ROOT / "ci").glob("*.py")), *sorted((ROOT / APP / "src").rglob("*"))]
    hash_ = hashlib.sha256()
    for src in inputs:
        if src.is_dir():
            continue
        relative = src.relative_to(ROOT)
        src.resolve().relative_to(ROOT)
        dest = workspace / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        hash_.update(relative.as_posix().encode() + b"\0" + digest(dest).encode())
    return "snapshot-" + hash_.hexdigest()


def environment(home, revision):
    java, = TOOLS.glob("zulu21*")
    maven = TOOLS / "apache-maven-3.9.11"
    if not (maven / "bin/mvn.cmd").is_file() or not (TOOLS / "m2").is_dir():
        raise FileNotFoundError("Expected local Maven and populated offline cache")
    env = {k: os.environ[k] for k in ("SystemRoot", "ComSpec", "TEMP", "TMP", "PATHEXT", "WINDIR",
                                     "USERPROFILE", "LOCALAPPDATA", "APPDATA", "USERNAME", "COMPUTERNAME")}
    env.update(JAVA_HOME=str(java), JENKINS_HOME=str(home), CLOUDOPS_SNAPSHOT=revision,
               CLOUDOPS_TRIVY=str(TOOLS / "trivy"),
               CLOUDOPS_M2=str(TOOLS / "m2"), PATH=os.pathsep.join(map(str, (
                   java / "bin", maven / "bin", Path(sys.executable).parent,
                   Path(env["SystemRoot"]) / "System32", env["SystemRoot"]))))
    return env


def controller(home, env):
    cmd = [str(Path(env["JAVA_HOME"]) / "bin/java.exe"), "-Xmx512m", "-XX:ActiveProcessorCount=2",
           "-Dhudson.model.UpdateCenter.never=true", "-jar", str(home / "jenkins.war"),
           "--httpListenAddress=127.0.0.1", "--httpPort=0", "--webroot=" + str(home / "war")]
    result = home / "result.txt"
    log = home / "controller.log"
    with log.open("wb") as stream:
        proc = subprocess.Popen(cmd, env=env, cwd=home, stdout=stream, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            deadline = time.monotonic() + 750
            while not result.exists():
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Controller stopped or timed out")
                if b"Failed to run script" in log.read_bytes():
                    raise RuntimeError("Jenkins initialization failed")
                time.sleep(1)
            return result.read_text().strip()
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=30)


def test_counts(folder):
    reports = list(folder.glob("TEST-*.xml"))
    counts = dict.fromkeys(("tests", "errors", "failures", "skipped"), 0)
    for report in reports:
        suite = ET.parse(report).getroot()
        for field in counts:
            counts[field] += int(suite.attrib[field])
    if not counts["tests"] or any(counts[k] for k in ("errors", "failures", "skipped")):
        raise ValueError("Missing, skipped or failed Java tests")
    return counts


def security_report(build, jar):
    folder = build / "archive/security"
    summary = json.loads((folder / "summary.json").read_bytes())
    if (summary["sha256"] != digest(jar)
            or summary["gate_sha256"] != digest(folder / "gate.json")
            or summary["sbom_sha256"] != digest(folder / "sbom.cdx.json")):
        raise ValueError("Security archive mismatch")
    return summary


def main():
    if sys.platform != "win32":
        raise SystemExit("Windows only")
    databases(TOOLS / "trivy/cache")
    with TemporaryDirectory(prefix="ci-") as tmp:
        home = Path(tmp).resolve()
        core = prepare_runtime(home)
        work = home / "workspace/cloudops-local"
        revision = snapshot(work)
        shutil.copyfile(work / "ci/local_job.groovy", home / "init.groovy")
        build = home / "jobs/cloudops-local/builds/1"
        start = time.monotonic()
        print("Starting temporary Jenkins", core, revision, flush=True)
        try:
            status = controller(home, environment(home, revision))
            if status not in ("SUCCESS", "FAILURE") or not (build / "archive/security/summary.json").exists():
                raise RuntimeError("Jenkins result " + status)
        except Exception:
            if (build / "log").exists():
                log = (build / "log").read_text("utf-8", errors="replace")
                for event in re.findall(r"\[Pipeline\] \{ \([\w .-]+\)|^Finished: [A-Z]+", log, re.M):
                    print(event)
            raise
        archived = build / "archive" / JAR
        security = security_report(build, work / JAR)
        blocked = security["status"] == "BLOCKED"
        if blocked:
            if status != "FAILURE" or archived.exists():
                raise RuntimeError("Blocked candidate did not stop the pipeline")
        elif status != "SUCCESS" or security["status"] != "PASS" or digest(archived) != digest(work / JAR):
            raise ValueError("Archive differs from tested JAR")
        counts = test_counts(work / APP / "target/surefire-reports")
        log = (build / "log").read_text("utf-8", errors="replace")
        tests = re.search(r"Ran (\d+) tests? in ", log)
        candidate = "CANDIDATE_OK build=matched probes=up console=ok quote=2601 rejected=400 metrics=ok"
        if not tests or not int(tests[1]) or candidate not in log or "RELEASE_SYNTAX_OK" not in log:
            raise ValueError("Missing validation, Python test or candidate evidence")
        report = dict(jenkins=core, build=1, status=status, revision=revision, java=counts,
                      pipeline="ci/Jenkinsfile.windows", release_jenkinsfile="validated_only",
                      runtime_check=candidate, duration_seconds=round(time.monotonic() - start, 1),
                      python_tests=int(tests[1]), jar_sha256=security["sha256"],
                      security=security["status"], jar_archived=not blocked)
        out = ROOT.parent / "output" / datetime.now().strftime("cloudops-jenkins-%Y%m%d-%H%M%S")
        out.mkdir(parents=True)
        shutil.copytree(build / "archive/security", out / "security")
        if not blocked:
            shutil.copyfile(archived, out / JAR.name)
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if blocked:
        print("JENKINS_BLOCKED", security["severity"], out, flush=True)
        raise SystemExit(10)
    print("JENKINS_OK", out, flush=True)


if __name__ == "__main__":
    main()
