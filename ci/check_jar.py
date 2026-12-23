"""Run the CI-built JAR on a fresh loopback port and exercise the candidate checks."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from check_running import check


def wait_for_port(process, log):
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Application exited with status {process.returncode}")
        match = re.search(rb"Tomcat started on port (\d+) ", log.read_bytes())
        if match:
            return match[1].decode("ascii")
        time.sleep(0.5)
    raise TimeoutError("No Tomcat port reported")


def main():
    revision = os.environ["CLOUDOPS_SNAPSHOT"]
    build = os.environ["BUILD_NUMBER"]
    jar = Path("app/cloudops-demo/target/cloudops-demo-1.0.jar")
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "application.log"
        with log.open("wb") as output:
            process = subprocess.Popen(
                ["java", "-Xmx256m", "-jar", str(jar), "--server.address=127.0.0.1", "--server.port=0"],
                stdout=output, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            try:
                check("127.0.0.1:" + wait_for_port(process, log), revision, build)
            finally:
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    main()
