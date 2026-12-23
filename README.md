# CloudOps

企业级云原生 DevOps 自动化运维平台

## 运行应用管理台

在 Windows 工作区构建后，双击本仓库的 `Start-CloudOps.cmd`。使用工作区已有的 Zulu JDK 21，其他环境请设置 `JAVA_HOME` 或将 Java 21 加入 PATH。看到 `Started Application` 后打开 [服务概览](http://127.0.0.1:18081/console/)，在启动窗口按 Ctrl+C 停止。启动器只监听回环地址。默认应用端口仍为 8081。

管理台是 Spring Boot JAR 内的静态页面，无需 Node 运行时。根路径保持原有文本响应。直接访问 `/console/` 会转到管理台。页面不提供登录，适用于本机和受控演练环境，不要向外网开放应用或 Actuator。

- **服务概览**读取 `GET /api/v1/overview`。存活和就绪来自当前 Spring Boot 实例的可用状态，点击探针查看 Actuator 实际响应。显示构建版本、运行时间、JVM 堆和线程数。开发环境未标记提交时如实显示。时间采用北京时间。
- **流量统计**仅包含当前进程最近 30 个自然分钟内完成的报价 POST 请求。成功为 2xx，拒绝为 4xx，其他响应归入异常。平均耗时包括拒绝和异常。重启清零，不记录报价正文。多副本环境请在 Prometheus 中聚合，直接访问 Service 时不同请求可能由不同副本处理。
- **报价工作台**支持增删商品行、输入校验和按分计算。点击“填入示例”再“计算报价”，预期 2 种商品共 5 件、26.01 元。修改明细会清除旧结果。网页金额上限为 JavaScript 安全整数分，服务端仍按 long 检查总金额。

## GitHub Actions 备用发布流程

工作流位于 [.github/workflows/cloudops.yml](.github/workflows/cloudops.yml)，保留原 Jenkins 入口。PR 和 main 推送仅运行 `candidate`。手动运行默认也只验收。GitHub 托管的 Ubuntu 24.04 节点使用 JDK 21、Maven、Python 3、系统 PyYAML、Docker、gh 和 kubectl。无需连接演练集群。

1. 运行 Python 和 Maven 测试，要求有 Java 测试结果且没有跳过或失败。启动 JAR 验证构建号、探针、报价、页面与指标。
2. 校验 Trivy 0.77.0 下载包和程序，更新两个数据库。沿用现有 HIGH 和 CRITICAL 有修复版本即拦截的规则，分别扫描 JAR 和完整镜像。数据库过期、缺少包清单或 SBOM 不完整均阻断。检查容器内 JAR 和已测 JAR 字节一致，在回环地址再跑验收。公开的 evidence 制品保留 7 天，请勿在测试输出中打印敏感信息。
3. 仅在明确批准发布后，从受保护的 main 手动运行并勾选 publish。先检查下列配置。通过后，候选镜像归档作为工作流制品保留 1 天。公开仓库的制品也可能被下载，镜像内不得包含私密信息。
4. 审核 release 后，复核提交、归档 SHA-256 和镜像 ID。使用唯一标签 `gha-运行编号-尝试编号` 推送到 `ghcr.io/lilace121/cloudops-demo`，按摘要拉回并核对 ID。Cosign 3.1.7 使用 GitHub OIDC 签名，签名保存在同一 GHCR 仓库。签名会向公共透明日志提交信息。验签限定发行者、当前工作流 main 身份和本次提交。
5. 审核 gitops-review 后，用已验签的摘要渲染 cloudops-lab，通过后仅为 `Lilace121/cloudops-gitops` 的 `apps/cloudops/deployment.yaml` 创建评审分支和 PR。不会自动合并、创建 Application 或同步集群。

### 启用发布前的配置

- 应用 main 启用分支保护，要求 PR 和 candidate 成功。GitOps main 也要求 PR，专用 App 不允许绕过保护。
- 在应用仓库建 `release`、`gitops-review` 两个 Environment，各配必需审核人并限制为唯一的自定义 **branch** 规则 `main`。建议禁止自审和管理员跳过。先确认有可执行审批的独立审核人。保护规则查不到时流程停止。
- release 使用当次运行的 `GITHUB_TOKEN` 登录 GHCR，无需配置阿里云账号或长期发布令牌。只有 publish 任务获授 `packages: write` 和 `id-token: write`。确认组织策略允许写包，已有同名包需授权本仓库的 Actions 写入。核对包的归属和可见性，按私有包准备拉取权限。详见 [GitHub 容器仓库说明](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)。运行节点需能访问 GHCR、Sigstore 和 Trivy 数据源。OIDC 签名无需保存 Cosign 私钥。
- 仅在 gitops-review 设置环境变量 GITOPS_CLIENT_ID 和环境密钥 GITOPS_PRIVATE_KEY。专用 GitHub App 只安装在 cloudops-gitops，授予 Contents 和 Pull requests 读写权限。App 私钥仅用于签发临时 GitHub 令牌。
- 准备就绪后再将应用仓库变量 CLOUDOPS_RELEASE_ENABLED 设为 `true`。保持未设置即可关闭发布。密钥不得放入代码或明文变量。
- 失败后先核对 Actions 日志、GHCR 镜像摘要、同仓库签名及 GitOps 分支。可能已写入前序产物，不会自动删除。重新发布需重新审批并完整运行，单独重跑发布任务无法复用上一尝试的归档。

### 首次迁移和验收

- 两条流水线共用 `ci/promote.py`。首次迁移仅接受 GitOps 提交 `81364733e61599a5ccb1b8c3c7ec9fb4f1e58b30` 中的原始 Deployment 内容（按 LF 计算 SHA-256）。将旧的 `:39` 镜像换成已验签的 GHCR 摘要，同时把拉取凭据引用改为 `ghcr-pull-secret`。旧文件有其他改动时需先评审新基线。后续迁移只更新同一 GHCR 仓库的摘要。
- GitOps PR 合并前，核对差异仅涉及预期字段。集群部署前另行确认节点能访问 GHCR，并在 `cloudops-lab` 准备同名的只读拉取凭据。私有包要求具备该包读取权限，凭据仅用于拉取。流水线不会创建 Secret 或开启同步。本仓库的历史 `k8s/deployment.yaml` 仍指向旧镜像，不用于本流程。
- 本地可用以下命令在 **GitOps 临时副本** 检查迁移。先将验签输出的完整 `ghcr.io/lilace121/cloudops-demo@sha256:…` 单独保存为 `verified-image.txt`。从应用仓库根目录执行，要求 Python 3.10+、PyYAML、kubectl 和 Git。命令只修改临时副本。

```bash
set -eu
git clone --branch main --single-branch https://github.com/Lilace121/cloudops-gitops.git ../gitops-review-copy
python3 -B ci/promote.py ../gitops-review-copy/apps/cloudops/deployment.yaml verified-image.txt ghcr.io/lilace121/cloudops-demo
python3 -B ci/gitops.py ../gitops-review-copy verified-image.txt
git -C ../gitops-review-copy diff --check
git -C ../gitops-review-copy diff -- apps/cloudops/deployment.yaml
```

### 只读验收

从仓库根目录可运行 `python -B -m unittest discover -s ci` 和 `python -B -m unittest discover -s .github/tests`（后者需要 PyYAML）。配置好 gh 并登录后，可通过下列命令在已合并工作流的 main 上仅运行验收。

```sh
gh workflow run cloudops.yml --ref main -f publish=false
gh run list --workflow cloudops.yml --limit 3
```

## 技术栈

- JDK 21 构建，Spring Boot 4.2.1，Spring MVC 与 Jackson 3。由 Boot 管理 Tomcat 和 Jackson 版本。扫描校验器要求 Boot 4 包含 tools.jackson.core 的 databind，复查历史 Boot 3 产物时仍要求 Jackson 2。
- 容器使用固定摘要的 Eclipse Temurin 21 JRE Alpine（linux/amd64）。构建时从镜像自带的 Alpine 仓库更新 BusyBox、OpenSSL、SQLite 相关的 7 个包，需联网。基础镜像摘要固定，系统补丁版本随仓库变化。每次发布前应重新构建、复扫并验收实际镜像。

- Linux
- GitHub
- Jenkins
- Docker
- Docker Compose
- Kubernetes(k3s)
- Nginx Ingress
- Prometheus
- Grafana
- MySQL
- Redis
- Shell

## 本地构建与接口

在本仓库根目录执行，要求 JDK 21、Maven 3.9、Python 3.10+。应用默认监听 8081，本地验证只绑定回环地址。

```powershell
python -B -m unittest discover -s ci -v
Set-Location app/cloudops-demo
mvn -B -ntp clean verify -DfailIfNoTests=true
java -jar target/cloudops-demo-1.0.jar --server.address=127.0.0.1
```

在另一终端验证报价服务。

```powershell
$body = '{"items":[{"sku":"A","unitPriceFen":1299,"quantity":2},{"sku":"B","unitPriceFen":1,"quantity":3}]}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8081/api/v1/orders/quote -ContentType application/json -Body $body
```

预期 totalFen 为 2601，totalQuantity 为 5。当前是内部报价计算接口，按输入单价计算，不保存订单、扣减库存或授权支付。每次接受 1 至 100 行，SKU 是非空、无首尾空白且不重复的字符串，单价按非负整数分计，数量为正整数。数字编码、带引号的单价或数量、溢出等均返回 400。正式交易应从受信价格来源读取单价。

对以上未指定构建号的本机测试实例执行 `python -B ci/check_running.py 127.0.0.1:8081 --revision local --build local`。若用启动器，请把端口换成 18081。脚本只接受 127.0.0.1，会发起一次有效报价和一次无效报价，影响当次测试实例的计数。成功标志为 `CANDIDATE_OK`。

探针为 /actuator/health/liveness 和 /actuator/health/readiness。/actuator/prometheus 提供 HTTP 请求计数与耗时。Prometheus 暴露范围应限制在受控网络。

## Windows 本机 Jenkins 验收

在 Windows 项目目录双击 `Run-CloudOps-CI.cmd`，或在 PowerShell 执行以下命令。

```powershell
Set-Location D:\linux\cloudops-devops-platform
python -B ci\run_jenkins.py
```

运行前需要 Windows、Python 3.10+、仓库同级 `.tools` 目录中的一个 `zulu21*` JDK、`apache-maven-3.9.11` 和已缓存项目依赖的 `m2`。本机已准备这些依赖。Jenkins 的固定版本及摘要在 `ci/jenkins-local.lock`，每行依次为 SHA-256、相对文件名、版本。缓存根目录为 `..\.tools\jenkins-local`，包括 `jenkins.war` 和 `plugins\*.jpi`。如需在其他机器准备相同环境，按锁文件版本从 [Jenkins LTS](https://get.jenkins.io/war-stable/) 取 WAR，从 [插件归档](https://updates.jenkins.io/download/plugins/) 取对应插件的 hpi 文件并保存为锁文件指定的 jpi 文件名。版本和摘要不符时停止。依赖文件不进 Git。

1. 只在可信工作区运行。启动器复制源码、脚本和依赖到一次性目录，核对 Jenkins 运行文件的摘要，以当前 Windows 用户运行一个仅监听 127.0.0.1 随机端口的 Jenkins。无需登录，无常驻服务，不读取发布凭据。临时目录不会隔离恶意构建脚本。
2. Windows 任务运行 `ci/Jenkinsfile.windows`，用 Jenkins 校验根目录的声明式 Jenkinsfile，然后执行 Python 测试、离线 Maven clean verify、JUnit 结果收集、JAR 运行验收和 Trivy 检查。测试会启动一次回环地址上的 Spring Boot 服务，检查版本、探针、静态资源、报价、错误响应和指标，结束后停止。当前工作区的 target 保持原样，`Start-CloudOps.cmd` 仍使用该目录的原有文件。
3. 到输出行指向的 `..\output\cloudops-jenkins-年月日-时分秒\` 查看 `report.json` 和 `security\` 下的报告。每次新建 Jenkins 实例，构建号均为 1。用 `revision` 的源码快照摘要区分不同输入，用 `jar_sha256` 校验产物。关闭前等待执行结束。仅 `JENKINS_OK` 归档本次 JAR。`JENKINS_BLOCKED` 对应退出码 10，保留检查证据，停止归档 JAR。工具错误和证据缺失同样会中止任务。

该任务不运行根目录 Jenkinsfile 的 Linux 发布阶段，不启动 Docker，不推送镜像或分支，不连接 Kubernetes。临时控制器仅适合本机自测。

### 本机安全检查

使用 [Trivy 0.77.0 Windows x64](https://github.com/aquasecurity/trivy/releases/tag/v0.77.0)。本机已将 `trivy.exe` 放在 `..\.tools\trivy`，脚本会校验程序摘要。离线检查要求漏洞库与 Java 索引均未超过各自的 NextUpdate。到期后，在本仓库根目录执行以下 PowerShell 命令更新两套缓存。更新需要网络，不会上传应用文件。

```powershell
$trivy = '..\.tools\trivy\trivy.exe'
$cache = '..\.tools\trivy\cache'
& $trivy image --cache-dir $cache --disable-telemetry --download-db-only
if ($LASTEXITCODE -ne 0) { throw 'Trivy DB update failed' }
& $trivy image --cache-dir $cache --disable-telemetry --download-java-db-only
if ($LASTEXITCODE -ne 0) { throw 'Trivy Java DB update failed' }
& $trivy --cache-dir $cache --version
```

从仓库根目录执行。先完成上面的 Maven 构建，或将已核验的 Jenkins JAR 放到启动器使用的 target 路径。需要 Docker 的 Linux 容器引擎和有效的 Trivy 离线缓存。以下命令使用独立标签和输出路径，避免复用旧系统补丁层。复查已有镜像包时可直接设置 $tar 并从扫描步骤开始。

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$tag = "cloudops-demo:check-$stamp"
$out = "..\output\cloudops-scan-$stamp"
$tar = "$out.tar"
docker build --no-cache --platform linux/amd64 -f docker/Dockerfile -t $tag .
if ($LASTEXITCODE) { throw 'Image build failed' }
docker image save -o $tar $tag
if ($LASTEXITCODE) { throw 'Image export failed' }
python -B ci\scan_candidate.py $tar $out
$code = $LASTEXITCODE
if ($code -in 0,10) { Get-Content -LiteralPath "$out\summary.json" }
if ($code -ne 0) { throw "Scan stopped with exit code $code" }
```

`gate.json` 包含完整的包清单和筛选后的漏洞记录。`sbom.cdx.json` 为 CycloneDX 清单，`summary.json` 记录输入与两份报告的哈希、数据库更新时间和拦截项。沿用 Linux 流水线的 HIGH、CRITICAL 与 `--ignore-unfixed` 策略，按组件与漏洞的匹配记录计数，同一漏洞可能命中多个包。镜像扫描检查系统包和 Java 包，源码构建只检查生成的 JAR。JAR 采用单独临时目录和 rootfs 模式，逐一核对嵌套依赖；空结果、缺包或清单不一致会报错。

## 发布流程

使用根目录 Jenkinsfile。其他历史流水线文件不在本次验收范围。Jenkins 节点需提供 Maven、Java、Python 3、Docker、Trivy、Cosign、Git、kubectl、JUnit 插件及已核验的 GitHub SSH 主机公钥。发布时使用 Jenkins 的 `ghcr-credentials` 用户名和令牌绑定，需能读写目标包。镜像标签为 `jenkins-构建号`，继续使用原 Cosign 密钥路径签名和验签。需要代理时由构建节点提供，仓库不再设置个人代理地址。

1. 默认关闭 `PUBLISH_IMAGE` 和 `PUSH_PROMOTION_BRANCH`。本地校验阶段将 Git 提交号与 Jenkins 构建号写入 JAR，执行单元测试、镜像构建和 Trivy 检查，仍排除暂无修复的漏洞。启动临时容器，仅映射构建机随机回环端口。核对构建身份、探针、静态资源、报价响应与指标后清理该容器，生成并归档 SBOM。Jenkins agent 必须能访问 Docker 主机的同一回环网络。远程 Docker 和独立网络中的 agent 需先调整执行环境。
2. 仅在授权发布且 `PUBLISH_IMAGE=true` 时登录镜像仓库，从 docker push 成功输出提取唯一 sha256 摘要。无法识别时停止，不用标签回退。签名与验签使用相同引用，验签通过后才生成 verified-image.txt。
3. 发布模式下，在临时检出的 GitOps main 上按上述迁移规则更新目标 Deployment。渲染基础清单和 `overlays/cloudops-lab`，使用 `ci/gitops.py` 核对 Argo CD 权限、目标、探针、服务与已验签镜像摘要，并归档 promotion.patch。该步骤要求 Linux 节点具备 Python 3.10+ 和 PyYAML，GitOps main 已包含实验环境清单。只有两个参数均开启才推评审分支，需独立创建和审核 PR。单独开启分支推送会在预检时停止。流水线不直接推 GitOps main。
4. 发布前确认目标集群健康并检查评审差异。失败回滚应使用上一份已验证的镜像摘要，配合上一个兼容的探针配置。

测试夹具中的摘要只用于离线检查，禁止用于实际发布。Windows 本机 Jenkins 已执行构建和应用验收，Linux 发布流水线与 GHCR、Cosign 和 Argo CD 的端到端发布尚未验证。

同级工作区的 [Argo CD 演练和回退说明](../cloudops-gitops/argocd/README.md)提供离线复测、锁定 GitOps 提交和生成评审文件的步骤。
