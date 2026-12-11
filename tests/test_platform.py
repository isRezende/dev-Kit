"""Onda 3: Helm chart por serviço (canary + migrações), deploy.sh com Helm, Terraform e devcontainer."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "dev-squad"
sys.path.insert(0, str(PLUGIN / "scripts"))

import action_pins as ap  # noqa: E402
import bootstrap_stack as bs  # noqa: E402
import platform_iac as pi  # noqa: E402
import setup_github as sg  # noqa: E402
from test_github import URL, FakeGh  # noqa: E402

yaml = pytest.importorskip("yaml")
jsonschema = pytest.importorskip("jsonschema")
hcl2 = pytest.importorskip("hcl2")

SLOS = {
    "version": 1,
    "services": [
        {
            "name": "go-services-conciliador",
            "owner": "@ana",
            "slos": [
                {"name": "disponibilidade", "type": "availability", "objective": 99.9},
                {
                    "name": "latencia-webhook", "type": "latency", "objective": 99.0,
                    "threshold_seconds": 0.25, "route": "/webhooks/adquirente",
                },
            ],
        }
    ],
}  # fmt: skip


@pytest.fixture
def project(tmp_path: Path) -> Path:
    catalog = bs.load_catalog()
    specs = [bs.parse_spec(s, catalog) for s in ("go@services/conciliador", "python@ml")]
    bs.bootstrap(tmp_path, specs, catalog)
    (tmp_path / "docs" / "ops").mkdir(parents=True)
    (tmp_path / "docs" / "ops" / "slos.json").write_text(json.dumps(SLOS))
    return tmp_path


# ------------------------------------------------------------------ charts
def test_charts_generated_for_shipped_services(project: Path) -> None:
    report = pi.generate(project, charts=True, terraform=False)
    for slug in ("go-services-conciliador", "python-ml"):
        base = project / "deploy" / "helm" / slug
        chart = yaml.safe_load((base / "Chart.yaml").read_text())
        assert chart["name"] == slug and chart["apiVersion"] == "v2"
        for tpl in (
            "rollout.yaml",
            "deployment.yaml",
            "migrations-job.yaml",
            "analysis.yaml",
            "networkpolicy.yaml",
        ):
            assert (base / "templates" / tpl).is_file()
    assert (project / "deploy" / "rbac" / "ci-deployer.yaml").is_file()
    assert [i["name"] for i in report.analysis["go-services-conciliador"]] == [
        "disponibilidade",
        "latencia-webhook",
    ]
    assert report.analysis["python-ml"] == []
    assert any("python-ml" in n and "sem SLO" in n for n in report.notes)


def test_values_validate_against_schema(project: Path) -> None:
    pi.generate(project, charts=True, terraform=False)
    for slug, uid, enabled in (("go-services-conciliador", 65532, True), ("python-ml", 10001, False)):
        base = project / "deploy" / "helm" / slug
        schema = json.loads((base / "values.schema.json").read_text())
        values = yaml.safe_load((base / "values.yaml").read_text())
        jsonschema.validate(values, schema)
        assert values["securityContext"]["runAsUser"] == uid
        assert values["rollout"]["analysis"]["enabled"] is enabled
        assert values["rollout"]["analysis"]["prometheusAddress"] == pi.PROMETHEUS_ADDRESS
        merged = {**values, "image": {**values["image"], "digest": "sha256:" + "a" * 64}}
        jsonschema.validate(merged, schema)
        bad = {**values, "image": {**values["image"], "digest": "latest"}}
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, schema)
        for env in ("staging", "production"):
            assert (
                yaml.safe_load((base / f"values-{env}.yaml").read_text())["autoscaling"]["minReplicas"] >= 2
            )


@pytest.mark.parametrize("stack", sorted(pi.STACK_DEFAULTS))
def test_dockerfile_uid_matches_chart_default(stack: str) -> None:
    """runAsNonRoot só é verificável com UID numérico; o values do chart usa o mesmo UID do Dockerfile."""
    dockerfile = (PLUGIN / "stacks" / stack / "files" / "Dockerfile").read_text()
    user = re.findall(r"^USER (\d+):(\d+)$", dockerfile, re.M)
    assert user, f"{stack}: USER precisa ser numérico (uid:gid)"
    assert int(user[-1][0]) == pi.STACK_DEFAULTS[stack]["uid"]


BLOCK_OPEN = re.compile(r"\{\{-?\s*(if|with|range|define)\b")
BLOCK_END = re.compile(r"\{\{-?\s*end\s*-?\}\}")


def test_chart_templates_are_balanced(project: Path) -> None:
    pi.generate(project, charts=True, terraform=False)
    for path in (project / "deploy" / "helm" / "go-services-conciliador" / "templates").iterdir():
        text = path.read_text()
        assert text.count("{{") == text.count("}}"), path.name
        assert len(BLOCK_OPEN.findall(text)) == len(BLOCK_END.findall(text)), path.name
        assert pi.MARKER in text.splitlines()[0], path.name


def test_security_defaults_in_pod_template() -> None:
    helpers = (pi.CHART_TEMPLATE / "templates" / "_helpers.tpl").read_text()
    for needle in (
        "runAsNonRoot: true",
        "readOnlyRootFilesystem: true",
        "allowPrivilegeEscalation: false",
        'drop: ["ALL"]',
        "type: RuntimeDefault",
        "image.digest é obrigatório",
    ):
        assert needle in helpers
    job = (pi.CHART_TEMPLATE / "templates" / "migrations-job.yaml").read_text()
    assert '"helm.sh/hook": pre-install,pre-upgrade' in job
    assert "backoffLimit: 0" in job
    assert "automountServiceAccountToken: false" in job


def test_analysis_queries_and_limits(project: Path) -> None:
    pi.generate(project, charts=True, terraform=False)
    text = (
        project / "deploy" / "helm" / "go-services-conciliador" / "templates" / "analysis.yaml"
    ).read_text()
    assert "kind: AnalysisTemplate" in text
    assert "successCondition: result[0] <= 0.01" in text  # 10 x budget de 99,9%
    assert "successCondition: result[0] <= 0.1" in text  # 10 x budget de 99%
    assert 'http_route="/webhooks/adquirente"' in text
    assert "clamp_min(" in text and "or vector(0)" in text
    no_slo = (project / "deploy" / "helm" / "python-ml" / "templates" / "analysis.yaml").read_text()
    assert "fail" in no_slo and "kind: AnalysisTemplate" not in no_slo
    rollout = (pi.CHART_TEMPLATE / "templates" / "rollout.yaml").read_text()
    assert 'templateName: {{ include "svc.name" . }}-slo' in rollout


def test_generate_is_idempotent_and_respects_ownership(project: Path) -> None:
    pi.generate(project, charts=True, terraform=True)
    again = pi.generate(project, charts=True, terraform=True)
    assert again.created == [] and again.updated == []
    values = project / "deploy" / "helm" / "go-services-conciliador" / "values.yaml"
    values.write_text(values.read_text().replace("replicaCount: 3", "replicaCount: 5"))
    rollout = project / "deploy" / "helm" / "go-services-conciliador" / "templates" / "rollout.yaml"
    rollout.write_text("# assumido pelo time\n")
    third = pi.generate(project, charts=True, terraform=False)
    assert "replicaCount: 5" in values.read_text()
    assert rollout.read_text() == "# assumido pelo time\n"
    assert any("rollout.yaml" in k for k in third.kept)


def test_requires_stack_json(tmp_path: Path) -> None:
    with pytest.raises(pi.PlatformError):
        pi.generate(tmp_path, charts=True, terraform=False)
    assert pi.main(["--dir", str(tmp_path), "--charts"]) == 2


# ------------------------------------------------------------------ terraform
def unquote(value: Any) -> Any:
    """python-hcl2 7.x preserva aspas em rótulos e strings; normaliza para comparar."""
    if isinstance(value, dict):
        return {k.strip('"'): unquote(v) for k, v in value.items()}
    if isinstance(value, list):
        return [unquote(v) for v in value]
    return value.strip('"') if isinstance(value, str) else value


def test_terraform_parses_and_pins_versions(project: Path) -> None:
    pi.generate(project, charts=False, terraform=True)
    tf = project / "infra" / "terraform" / "platform"
    parsed: dict[str, Any] = {}
    for f in sorted(tf.glob("*.tf")):
        with f.open() as fh:
            parsed[f.name] = unquote(hcl2.load(fh))
    text = "".join(p.read_text() for p in tf.glob("*.tf"))
    assert "__" not in text  # placeholders substituídos
    assert pi.CHART_VERSIONS["__KPS_VERSION__"] in text
    providers = parsed["versions.tf"]["terraform"][0]["required_providers"][0]
    assert providers["helm"]["version"] == "~> 3.3"
    helm_provider = next(p["helm"] for p in parsed["providers.tf"]["provider"] if "helm" in p)
    assert "__is_block__" not in helm_provider["kubernetes"]  # v3: atributo (objeto), não bloco
    releases = {
        name: body
        for r in parsed["main.tf"]["resource"]
        if "helm_release" in r
        for name, body in r["helm_release"].items()
    }
    assert releases["kube_prometheus_stack"]["name"] == "kube-prometheus-stack"
    assert (tf / "backend-staging.hcl").is_file()
    assert "platform-staging" in (tf / "backend-staging.hcl").read_text()
    ns_labels = next(
        r["kubernetes_namespace_v1"]["app"]
        for r in parsed["main.tf"]["resource"]
        if "kubernetes_namespace_v1" in r
    )
    assert "restricted" in json.dumps(ns_labels)


# ------------------------------------------------------------------ setup_github: infra.yml
def _args(project: Path) -> argparse.Namespace:
    return argparse.Namespace(
        dir=project, marketplace_url=URL, auth="oauth", reviewer=None, files_only=False,
        default_branch="main", dry_run=False, json=True, no_ruleset=False,
    )  # fmt: skip


def test_infra_workflow_and_platform_environments(project: Path) -> None:
    report = sg.run(_args(project), FakeGh())
    assert not (project / ".github" / "workflows" / "infra.yml").exists()
    assert "infra / validate" not in report.required_checks

    pi.generate(project, charts=True, terraform=True)
    gh = FakeGh()
    report = sg.run(_args(project), gh)
    text = (project / ".github" / "workflows" / "infra.yml").read_text()
    doc = yaml.safe_load(text)
    assert "infra / validate" in report.required_checks
    assert doc["jobs"]["apply"]["environment"] == "platform-${{ inputs.environment }}-apply"
    assert doc["jobs"]["apply"]["needs"] == "plan"
    assert any("terraform apply platform.tfplan" in s.get("run", "") for s in doc["jobs"]["apply"]["steps"])
    assert ap.unpinned(text) == []
    envs = {path.rsplit("/", 1)[1]: body for method, path, body in gh.calls if "/environments/" in path}
    assert "reviewers" in envs["platform-production-apply"]
    assert "reviewers" not in envs["platform-production-plan"]
    delivery = (project / ".github" / "workflows" / "delivery.yml").read_text()
    assert f'version: "{sg.HELM_VERSION}"' in delivery
    assert "checksum-policy: required" in delivery


# ------------------------------------------------------------------ devcontainer
def test_devcontainer_has_stack_toolchains(project: Path) -> None:
    doc = json.loads((project / ".devcontainer" / "devcontainer.json").read_text())
    features = doc["features"]
    assert "ghcr.io/devcontainers/features/go:1" in features
    assert "ghcr.io/anthropics/devcontainer-features/claude-code:1" in features
    assert features["ghcr.io/devcontainers/features/kubectl-helm-minikube:1"][
        "helm"
    ] == sg.HELM_VERSION.lstrip("v")
    assert features["ghcr.io/devcontainers/features/terraform:1"]["version"] == sg.TERRAFORM_VERSION
    assert not any("java" in f for f in features)


# ------------------------------------------------------------------ deploy.sh com helm/kubectl falsos
FAKE_HELM = r"""#!/usr/bin/env bash
echo "helm $*" >> "$FAKE_LOG"
case "$1" in
  template) [ "$FAKE_CANARY" = true ] && printf 'kind: Service\n---\nkind: Rollout\n' || printf 'kind: Deployment\n' ;;
  upgrade) exit "${FAKE_UPGRADE_RC:-0}" ;;
  rollback) exit 0 ;;
esac
"""
FAKE_KUBECTL = r"""#!/usr/bin/env bash
echo "kubectl $*" >> "$FAKE_LOG"
case "$*" in
  *"jsonpath={.metadata.generation}"*) echo 2 ;;
  *"jsonpath={.status.observedGeneration}"*) echo 2 ;;
  *"jsonpath={.status.phase}"*) echo "$FAKE_PHASE" ;;
esac
"""


def run_deploy(tmp_path: Path, *, canary: bool, phase: str = "Healthy", upgrade_rc: int = 0, chart: bool = True,
               image: str = "ghcr.io/acme/api@sha256:" + "a" * 64) -> tuple[int, str, str]:  # fmt: skip
    work = tmp_path / "repo"
    (work / "deploy").mkdir(parents=True)
    (work / "deploy" / "deploy.sh").write_text((PLUGIN / "github" / "deploy" / "deploy.sh").read_text())
    if chart:
        (work / "deploy" / "helm" / "api").mkdir(parents=True)
        (work / "deploy" / "helm" / "api" / "Chart.yaml").write_text("name: api\n")
        (work / "deploy" / "helm" / "api" / "values.yaml").write_text("{}\n")
        (work / "deploy" / "helm" / "api" / "values-staging.yaml").write_text("{}\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in (("helm", FAKE_HELM), ("kubectl", FAKE_KUBECTL)):
        (bindir / name).write_text(body)
        (bindir / name).chmod(stat.S_IRWXU)
    log = tmp_path / "calls.log"
    env = {
        **os.environ,
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "FAKE_LOG": str(log), "FAKE_CANARY": str(canary).lower(), "FAKE_PHASE": phase,
        "FAKE_UPGRADE_RC": str(upgrade_rc), "DEPLOY_TARGET": "kubernetes", "KUBE_CONFIG": "ZmFrZQ==",
        "ROLLOUT_TIMEOUT_SECONDS": "5", "ROLLOUT_POLL_SECONDS": "1",
    }  # fmt: skip
    proc = subprocess.run(
        ["bash", "deploy/deploy.sh", "staging", image, "api"],
        cwd=work, env=env, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    return proc.returncode, log.read_text() if log.exists() else "", proc.stdout + proc.stderr


def test_deploy_canary_healthy(tmp_path: Path) -> None:
    rc, calls, out = run_deploy(tmp_path, canary=True)
    assert rc == 0, out
    upgrade = next(line for line in calls.splitlines() if line.startswith("helm upgrade"))
    assert "--wait=hookOnly" in upgrade and "--rollback-on-failure" in upgrade
    assert "image.digest=sha256:" + "a" * 64 in upgrade
    assert "-f deploy/helm/api/values-staging.yaml" in upgrade
    assert "--namespace staging" in upgrade
    assert "helm rollback" not in calls


def test_deploy_canary_degraded_rolls_back(tmp_path: Path) -> None:
    rc, calls, out = run_deploy(tmp_path, canary=True, phase="Degraded")
    assert rc == 1
    assert "helm rollback api 0 --namespace staging" in calls
    assert "Degraded" in out


def test_deploy_canary_timeout_rolls_back(tmp_path: Path) -> None:
    rc, calls, _ = run_deploy(tmp_path, canary=True, phase="Paused")
    assert rc == 1
    assert "helm rollback" in calls


def test_deploy_without_canary_uses_watcher(tmp_path: Path) -> None:
    rc, calls, out = run_deploy(tmp_path, canary=False)
    assert rc == 0, out
    assert "--wait=watcher" in calls
    assert "rollout/api" not in calls


def test_deploy_failed_upgrade_does_not_double_rollback(tmp_path: Path) -> None:
    rc, calls, out = run_deploy(tmp_path, canary=True, upgrade_rc=1)
    assert rc == 1
    assert "helm rollback" not in calls  # --rollback-on-failure já reverteu
    assert "helm upgrade falhou" in out


def test_deploy_legacy_without_chart(tmp_path: Path) -> None:
    rc, calls, _ = run_deploy(tmp_path, canary=False, chart=False)
    assert rc == 0
    assert "kubectl -n staging set image deployment/api api=ghcr.io/acme/api@sha256:" in calls
    assert "helm" not in calls


def test_deploy_rejects_mutable_tag(tmp_path: Path) -> None:
    rc, calls, out = run_deploy(tmp_path, canary=True, image="ghcr.io/acme/api:latest")
    assert rc == 2
    assert "digest" in out
    assert calls == ""
