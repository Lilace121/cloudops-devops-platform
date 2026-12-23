#!/usr/bin/env bash
# GitHub-hosted Linux x86_64 runner. Keep all registry credentials out of this job.
set -euo pipefail
export JAVA_HOME="$JAVA_HOME_21_X64"
export PATH="$JAVA_HOME/bin:$PATH"
export CLOUDOPS_SNAPSHOT="$GITHUB_SHA" BUILD_NUMBER="$GITHUB_RUN_NUMBER"
export CLOUDOPS_TRIVY="$RUNNER_TEMP/trivy-tools"
mkdir "$CLOUDOPS_TRIVY" evidence
python3 -B -m unittest discover -s ci
/usr/bin/python3 -B -m unittest discover -s .github/tests
mvn -B -ntp -f app/cloudops-demo/pom.xml clean verify -DfailIfNoTests=true \
  "-Dcloudops.revision=$GITHUB_SHA" "-Dcloudops.build=$BUILD_NUMBER"
python3 -B -c 'from pathlib import Path; import sys; sys.path.insert(0,"ci"); from run_jenkins import test_counts; print(test_counts(Path("app/cloudops-demo/target/surefire-reports")))'
python3 -B ci/check_jar.py

(
  cd "$CLOUDOPS_TRIVY"
  curl -fsSL --retry 2 --max-time 180 -o trivy.tgz \
    https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz
  echo "c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6  trivy.tgz" | sha256sum -c -
  tar -xzf trivy.tgz trivy
  for db in --download-db-only --download-java-db-only; do
    ./trivy image --cache-dir "$CLOUDOPS_TRIVY/cache" --disable-telemetry --no-progress "$db"
  done
)
jar=app/cloudops-demo/target/cloudops-demo-1.0.jar
python3 -B ci/scan_candidate.py "$jar" evidence/jar
tag="cloudops-candidate:$GITHUB_SHA"
docker build --platform linux/amd64 --no-cache -f docker/Dockerfile -t "$tag" .
id=$(docker image inspect --format '{{.Id}}' "$tag")
docker save -o candidate.tar "$tag"
python3 -B ci/scan_candidate.py candidate.tar evidence/image
container=$(docker run -d --memory=512m --cpus=1 -p 127.0.0.1::8081 "$id")
trap 'docker rm -f "$container" >/dev/null' EXIT
docker cp "$container:/app/app.jar" "$RUNNER_TEMP/inside.jar"
cmp "$jar" "$RUNNER_TEMP/inside.jar"
python3 -B ci/check_running.py "$(docker port "$container" 8081/tcp)" \
  --revision "$GITHUB_SHA" --build "$GITHUB_RUN_NUMBER"
sha=$(python3 -c 'import json; print(json.load(open("evidence/image/summary.json"))["sha256"])')
printf '%s  candidate.tar\n' "$sha" | sha256sum -c -
printf 'sha=%s\nimage=%s\n' "$sha" "$id" >> "$GITHUB_OUTPUT"
