"""Validate the lab overlay and render a pinned Argo CD proposal. Never sync."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

import yaml


REPO = "https://github.com/Lilace121/cloudops-gitops.git"
IMAGE = "crpi-38urml8fe00gm6pl.cn-shenzhen.personal.cr.aliyuncs.com/cloudopsczq/cloudops-demo"
LAB = "cloudops-lab"
OVERLAY = "overlays/" + LAB
DESTINATION = {"server": "https://kubernetes.default.svc", "namespace": LAB}
PROJECT = "argocd/project.yaml"
TEMPLATE = "argocd/application.yaml.in"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def argo_objects(tree, commit=None):
    require((tree / PROJECT).is_file() and (tree / TEMPLATE).is_file(),
            "Argo CD definitions missing from GitOps revision")
    project = yaml.safe_load((tree / PROJECT).read_bytes())
    app = yaml.safe_load((tree / TEMPLATE).read_bytes())
    for obj, kind, name in ((project, "AppProject", LAB), (app, "Application", "cloudops-demo-lab")):
        require(obj.keys() == {"apiVersion", "kind", "metadata", "spec"}
                and obj["apiVersion"] == "argoproj.io/v1alpha1" and obj["kind"] == kind
                and obj["metadata"] == {"namespace": "argocd", "name": name}, "Unexpected " + kind)
    require(project["spec"] == {
        "sourceRepos": [REPO], "destinations": [DESTINATION], "clusterResourceWhitelist": [],
        "namespaceResourceWhitelist": [{"group": "apps", "kind": "Deployment"},
                                       {"group": "", "kind": "Service"}],
    }, "Unexpected Argo CD project permissions")
    require(app["spec"] == {
        "project": LAB, "destination": DESTINATION,
        "source": {"repoURL": REPO, "path": OVERLAY, "targetRevision": "<reviewed-git-commit>"},
    }, "Unexpected Argo CD source, destination or sync policy")
    if commit is not None:
        require(re.fullmatch(r"[0-9a-f]{40}", commit), "Expected a full Git commit")
        app["spec"]["source"]["targetRevision"] = commit
    return project, app


def check_workload(objects, reference):
    require(re.fullmatch(re.escape(IMAGE) + r"@sha256:[0-9a-f]{64}", reference),
            "Expected a verified CloudOps image digest")
    by_kind = {obj["kind"]: obj for obj in objects}
    require(len(objects) == 2 and set(by_kind) == {"Service", "Deployment"}, "Unexpected resources")
    for kind, api, name in (("Service", "v1", "cloudops-demo-service"),
                            ("Deployment", "apps/v1", "cloudops-demo")):
        obj = by_kind[kind]
        require(obj["apiVersion"] == api and obj["metadata"]["name"] == name
                and obj["metadata"]["namespace"] == LAB, "Unexpected " + kind + " identity")
    service = by_kind["Service"]["spec"]
    deployment = by_kind["Deployment"]["spec"]
    template = deployment["template"]
    labels = template["metadata"]["labels"]
    require(service["type"] == "ClusterIP" and not service.get("externalIPs")
            and service["ports"] == [{"protocol": "TCP", "port": 8081, "targetPort": 8081}],
            "Service must remain internal on port 8081")
    require(service["selector"] == deployment["selector"]["matchLabels"] == labels
            == {"app": "cloudops-demo"}, "Service does not select the intended pods")
    require(deployment["replicas"] == 2 and deployment["strategy"] == {
        "type": "RollingUpdate", "rollingUpdate": {"maxUnavailable": 0, "maxSurge": 1}},
        "Unexpected rolling strategy")
    pod = template["spec"]
    require(pod["automountServiceAccountToken"] is False and not pod.get("hostNetwork")
            and not pod.get("initContainers") and len(pod["containers"]) == 1
            and pod["imagePullSecrets"] == [{"name": "aliyun-acr-secret"}], "Unexpected pod settings")
    container = pod["containers"][0]
    require(container["name"] == "cloudops-demo" and container["image"] == reference,
            "Rendered image differs from verified digest")
    require(container["ports"] == [{"containerPort": 8081}], "Unexpected container port")
    for probe, path in (("startup", "liveness"), ("liveness", "liveness"), ("readiness", "readiness")):
        require(container[probe + "Probe"]["httpGet"] == {
            "path": "/actuator/health/" + path, "port": 8081}, "Invalid " + probe + " probe")


def render(tree, reference):
    require((tree / OVERLAY / "kustomization.yaml").is_file(), "Missing CloudOps lab overlay")
    raw = subprocess.check_output(["kubectl", "kustomize", str(tree / OVERLAY)], timeout=30)
    objects = list(yaml.safe_load_all(raw))
    check_workload(objects, reference)
    return objects


def prepare(tree, reference, commit, output):
    # Read the reviewed commit, never uncommitted files or a moving branch.
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "Expected a full Git commit")
    git = ["git", "-C", str(tree)]
    origin = subprocess.check_output(git + ["remote", "get-url", "origin"]).decode().strip()
    require(origin in (REPO, REPO.replace("https://github.com/", "git@github.com:")),
            "Unexpected GitOps repository")
    resolved = subprocess.check_output(git + ["rev-parse", "--verify", commit + "^{commit}"])
    require(resolved.decode().strip() == commit, "Commit mismatch")
    paths = subprocess.check_output(git + ["ls-tree", "-rz", commit, "--",
                                           PROJECT, TEMPLATE, "apps/cloudops", "overlays/kubeadm", OVERLAY])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for entry in paths.split(b"\0"):
            if not entry:
                continue
            mode, kind, blob_path = entry.split(b" ", 2)
            blob, path = blob_path.split(b"\t", 1)
            require(mode == b"100644" and kind == b"blob", "Unexpected Git entry")
            dest = (root / path.decode()).resolve()
            dest.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(git + ["cat-file", "blob", blob.decode()]))
        objects = argo_objects(root, commit)
        render(root, reference)
        with output.open("x", encoding="utf-8") as stream:
            yaml.safe_dump_all(objects, stream, sort_keys=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path)
    parser.add_argument("verified_image", type=Path, help="Cosign stage verified-image.txt")
    parser.add_argument("--commit", help="Reviewed GitOps commit, with --output")
    parser.add_argument("--output", type=Path, help="New file for AppProject and Application")
    args = parser.parse_args()
    ref = args.verified_image.read_text(encoding="utf-8").strip()
    if args.commit is not None and args.output is not None:
        prepare(args.tree, ref, args.commit, args.output)
        print("ARGO_PROPOSAL_OK", args.commit, "sync=manual")
    elif args.commit is None and args.output is None:
        argo_objects(args.tree)
        render(args.tree, ref)
        print("GITOPS_OVERLAY_OK", LAB)
    else:
        parser.error("--commit and --output must be used together")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, yaml.YAMLError) as error:
        raise SystemExit(f"GITOPS_STOP {error}") from error
