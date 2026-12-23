pipeline {

    agent any

    options { disableConcurrentBuilds() }

    parameters {
        booleanParam(name: 'PUBLISH_IMAGE', defaultValue: false,
                     description: 'Push and sign the candidate only for an approved release.')
        booleanParam(name: 'PUSH_PROMOTION_BRANCH', defaultValue: false,
                     description: 'Push a review branch only. Merge via a reviewed PR.')
    }

    environment {

        IMAGE_NAME = "cloudops-demo"

        IMAGE_TAG = "${BUILD_NUMBER}"

        ACR_REGISTRY = "crpi-38urml8fe00gm6pl.cn-shenzhen.personal.cr.aliyuncs.com"

        ACR_NAMESPACE = "cloudopsczq"

        IMAGE_FULL_NAME = "${ACR_REGISTRY}/${ACR_NAMESPACE}/${IMAGE_NAME}:${IMAGE_TAG}"

        GITOPS_REPO = "git@github.com:Lilace121/cloudops-gitops.git"

    }

    stages {

        stage('Disk Preflight') {
            steps {
                sh '''
                set -e

                echo "===== Disk Preflight ====="
                if [ "$PUSH_PROMOTION_BRANCH" = true ] && [ "$PUBLISH_IMAGE" != true ]; then
                    echo "A promotion branch requires an approved image push."
                    exit 1
                fi

                DISK_USAGE=$(df -P / | awk 'NR==2 {gsub("%","",$5); print $5}')
                DISK_FREE_KB=$(df -Pk / | awk 'NR==2 {print $4}')
                DISK_FREE_GB=$((DISK_FREE_KB / 1024 / 1024))

                echo "Root disk usage: ${DISK_USAGE}%"
                echo "Root disk free:  ${DISK_FREE_GB} GiB"

                if [ "$DISK_USAGE" -ge 80 ]; then
                    echo "ERROR: root filesystem usage is ${DISK_USAGE}%"
                    echo "K3s image GC high threshold is 85%."
                    echo "Please free disk space before building."
                    exit 1
                fi

                echo "===== Disk Preflight PASSED ====="
                '''
            }
        }

        stage('Build') {

            steps {

                sh '''
                set -eu
                python3 -B -m unittest discover -s ci
                cd app/cloudops-demo
                REVISION=$(git rev-parse --verify HEAD)
                mvn -B -ntp clean verify -DfailIfNoTests=true "-Dcloudops.revision=$REVISION" "-Dcloudops.build=$BUILD_NUMBER"
                '''

            }

        }

        stage('Docker Build') {

            steps {

                sh '''
                set -eu
                docker build \
                  -f docker/Dockerfile \
                  -t ${IMAGE_NAME}:${IMAGE_TAG} .
                '''

            }

        }

        stage('Trivy Security Scan') {

        steps {

            sh '''
            set -e

            echo "===== Trivy Security Gate ====="
            echo "Scanning image: ${IMAGE_NAME}:${IMAGE_TAG}"

            trivy image \
              --timeout 20m \
              --scanners vuln \
              --severity HIGH,CRITICAL \
              --ignore-unfixed \
              --exit-code 1 \
              ${IMAGE_NAME}:${IMAGE_TAG}

            echo "===== Trivy Security Gate PASSED ====="
            '''

        }

    }

        stage('Verify running image') {
            steps {
                sh '''
                set -eu
                REVISION=$(git rev-parse --verify HEAD)
                CONTAINER=$(docker run --detach --pull=never --publish 127.0.0.1::8081 "$IMAGE_NAME:$IMAGE_TAG")
                trap 'docker rm -f "$CONTAINER" >/dev/null' EXIT
                ADDRESS=$(docker port "$CONTAINER" 8081/tcp)
                python3 -B ci/check_running.py "$ADDRESS" --revision "$REVISION" --build "$BUILD_NUMBER"
                '''
            }
        }

    stage('Generate SBOM') {

        steps {

            sh '''
            set -e

            echo "===== Generate CycloneDX SBOM ====="
            echo "Image: ${IMAGE_NAME}:${IMAGE_TAG}"

            rm -rf sbom
            mkdir -p sbom

            trivy image \
              --skip-db-update \
              --skip-java-db-update \
              --format cyclonedx \
              --output "sbom/${IMAGE_NAME}-${IMAGE_TAG}.cdx.json" \
              ${IMAGE_NAME}:${IMAGE_TAG}

            echo "===== SBOM Generated ====="
            ls -lh "sbom/${IMAGE_NAME}-${IMAGE_TAG}.cdx.json"
            '''

            archiveArtifacts(
                artifacts: 'sbom/*.cdx.json',
                fingerprint: true
            )

        }

    }

        stage('Docker Push') {
            when { expression { params.PUBLISH_IMAGE == true } }

            steps {

                withCredentials([usernamePassword(
                    credentialsId: 'aliyun-acr',
                    usernameVariable: 'ACR_USER',
                    passwordVariable: 'ACR_PASS'
                )]) {

                    sh '''

                    set -eu
                    set +x
                    AUTH_DIR="$(mktemp -d)"
                    trap 'rm -rf "$AUTH_DIR"' EXIT
                    export DOCKER_CONFIG="$AUTH_DIR"
                    printf '%s' "$ACR_PASS" | docker login \
                      --username "$ACR_USER" \
                      --password-stdin ${ACR_REGISTRY}

                    docker tag \
                      ${IMAGE_NAME}:${IMAGE_TAG} \
                      ${IMAGE_FULL_NAME}

                    docker push "$IMAGE_FULL_NAME" > "$AUTH_DIR/push.log"
                    DIGEST=$(awk '/digest: sha256:/ {print $3}' "$AUTH_DIR/push.log")
                    test "$(printf '%s' "$DIGEST" | wc -c)" -eq 71
                    printf '%s' "$DIGEST" | grep -Eq '^sha256:[a-f0-9]{64}$'
                    printf '%s' "$ACR_REGISTRY/$ACR_NAMESPACE/$IMAGE_NAME@$DIGEST" > pushed-image.txt

                    '''

                }

            }

        }

        stage('Cosign Sign & Verify') {
            when { expression { params.PUBLISH_IMAGE == true } }

            steps {

                withCredentials([
                    usernamePassword(
                        credentialsId: 'aliyun-acr',
                        usernameVariable: 'ACR_USER',
                        passwordVariable: 'ACR_PASS'
                    ),
                    usernamePassword(
                        credentialsId: 'ghcr-credentials',
                        usernameVariable: 'GHCR_USER',
                        passwordVariable: 'GHCR_PAT'
                    ),
                    string(
                        credentialsId: 'cosign-key-password',
                        variable: 'COSIGN_KEY_PASSWORD'
                    )
                ]) {

                    sh '''
                    set -e
                    set +x

                    echo "===== Cosign Sign & Verify ====="

                    SIGNATURE_REPO="ghcr.io/lilace121/cloudops-demo-signatures"
                    COSIGN_KEY="/var/lib/jenkins/.cosign/cosign.key"
                    COSIGN_PUB="/var/lib/jenkins/.cosign/cosign.pub"

                    AUTH_DIR="$(mktemp -d)"

                    cleanup() {
                        rm -rf "$AUTH_DIR"
                    }

                    trap cleanup EXIT

                    export DOCKER_CONFIG="$AUTH_DIR"

                    printf '%s' "$ACR_PASS" | docker login \
                      "$ACR_REGISTRY" \
                      --username "$ACR_USER" \
                      --password-stdin >/dev/null

                    printf '%s' "$GHCR_PAT" | docker login \
                      ghcr.io \
                      --username "$GHCR_USER" \
                      --password-stdin >/dev/null

                    IMAGE_REF="$(cat pushed-image.txt)"
                    test -n "$IMAGE_REF"
                    echo "Signing pushed image digest: $IMAGE_REF"

                    export COSIGN_REPOSITORY="$SIGNATURE_REPO"
                    export COSIGN_PASSWORD="$COSIGN_KEY_PASSWORD"

                    echo "===== Cosign Sign ====="

                    cosign sign \
                      --yes \
                      --key "$COSIGN_KEY" \
                      "$IMAGE_REF"

                    echo "===== Cosign Verify ====="

                    cosign verify \
                      --key "$COSIGN_PUB" \
                      "$IMAGE_REF"

                    printf '%s' "$IMAGE_REF" > verified-image.txt
                    echo "===== Cosign Sign & Verify PASSED ====="
                    '''

                }

            }

        }

        stage('Prepare GitOps promotion') {
            when { expression { params.PUBLISH_IMAGE == true } }
            steps {
                sh '''
                set -eu
                GITOPS_DIR=$(mktemp -d)
                trap 'rm -rf "$GITOPS_DIR"' EXIT
                export GIT_SSH_COMMAND="ssh -o BatchMode=yes -o StrictHostKeyChecking=yes"
                git clone --branch main --single-branch "$GITOPS_REPO" "$GITOPS_DIR"
                python3 ci/promote.py "$GITOPS_DIR/apps/cloudops/deployment.yaml" verified-image.txt \
                  "$ACR_REGISTRY/$ACR_NAMESPACE/$IMAGE_NAME"
                kubectl kustomize "$GITOPS_DIR/apps/cloudops" >/dev/null
                python3 -B ci/gitops.py "$GITOPS_DIR" verified-image.txt
                git -C "$GITOPS_DIR" diff --check
                git -C "$GITOPS_DIR" diff -- apps/cloudops/deployment.yaml > promotion.patch
                if [ -s promotion.patch ] && [ "$PUSH_PROMOTION_BRANCH" = true ]; then
                    cd "$GITOPS_DIR"
                    git config user.name "Jenkins"
                    git config user.email "jenkins@localhost"
                    git add apps/cloudops/deployment.yaml
                    git commit -m "Promote verified cloudops-demo build $IMAGE_TAG"
                    git push origin "HEAD:refs/heads/promote/cloudops-demo-$BUILD_NUMBER"
                fi
                '''
                archiveArtifacts artifacts: 'verified-image.txt,promotion.patch', fingerprint: true
            }
        }

    }

    post {
        always {
            junit testResults: 'app/cloudops-demo/target/surefire-reports/TEST-*.xml', allowEmptyResults: true
        }

        success {
            echo "SUCCESS"
        }

        failure {
            echo "FAILED"
        }

    }

}
