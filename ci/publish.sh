#!/usr/bin/env bash
set -euo pipefail
: "${ACR_USERNAME:?}" "${ACR_PASSWORD:?}" "${GH_TOKEN:?}"
registry=crpi-38urml8fe00gm6pl.cn-shenzhen.personal.cr.aliyuncs.com
repository="$registry/cloudopsczq/cloudops-demo"
export COSIGN_REPOSITORY=ghcr.io/lilace121/cloudops-demo-signatures
export DOCKER_CONFIG="$RUNNER_TEMP/docker-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
mkdir -m 700 "$DOCKER_CONFIG"
trap 'rm -f "$DOCKER_CONFIG/config.json"' EXIT
[[ "$EXPECTED_SHA" =~ ^[0-9a-f]{64}$ && "$EXPECTED_IMAGE" =~ ^sha256:[0-9a-f]{64}$ ]]
printf '%s  candidate.tar\n' "$EXPECTED_SHA" | sha256sum -c -
docker load -i candidate.tar
id=$(docker image inspect --format '{{.Id}}' "cloudops-candidate:$GITHUB_SHA")
test "$id" = "$EXPECTED_IMAGE"
cosign="$RUNNER_TEMP/cosign"
curl -fsSL --retry 2 --max-time 180 -o "$cosign" \
  https://github.com/sigstore/cosign/releases/download/v3.1.7/cosign-linux-amd64
printf '%s  %s\n' 51c91de4d1a42872db0067b48518175e8cb08f6c1d53c21bdc8cb1c552f53afe "$cosign" | sha256sum -c -
chmod 700 "$cosign"
printf '%s' "$GH_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
printf '%s' "$ACR_PASSWORD" | docker login "$registry" -u "$ACR_USERNAME" --password-stdin
unset ACR_USERNAME ACR_PASSWORD
tag="$repository:gha-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
docker tag "$id" "$tag"
python3 -B ci/release_guard.py
unset GH_TOKEN
docker push "$tag" | tee "$RUNNER_TEMP/push.log"
digest=$(sed -nE 's/^.*digest: (sha256:[a-f0-9]{64}) size: [0-9]+$/\1/p' "$RUNNER_TEMP/push.log")
[[ "$digest" =~ ^sha256:[a-f0-9]{64}$ ]]
ref="$repository@$digest"
docker pull --platform linux/amd64 "$ref"
test "$(docker image inspect --format '{{.Id}}' "$ref")" = "$EXPECTED_IMAGE"
"$cosign" sign --yes "$ref"
"$cosign" verify \
  --certificate-identity "https://github.com/Lilace121/cloudops-devops-platform/.github/workflows/cloudops.yml@refs/heads/main" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-github-workflow-sha "$GITHUB_SHA" "$ref"
printf 'verified=%s\n' "$ref" >> "$GITHUB_OUTPUT"
