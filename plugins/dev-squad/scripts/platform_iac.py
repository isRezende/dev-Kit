#!/usr/bin/env python3
"""Release e infraestrutura como código: Helm chart por serviço (canary com Argo Rollouts e migrações
no deploy) e Terraform da plataforma do cluster.

Uso:
  platform_iac.py --dir . [--charts] [--terraform] [--dry-run] [--json]    (sem flags: os dois)

Gera, para cada stack com Dockerfile em .claude/stack.json:
  deploy/helm/<slug>/Chart.yaml, templates/*, values.schema.json   gerenciados (linha `managed-by: dev-squad`)
  deploy/helm/<slug>/templates/analysis.yaml                       gerenciado; AnalysisTemplate a partir de
                                                                   docs/ops/slos.json (mesmos SLIs dos alertas)
  deploy/helm/<slug>/values.yaml, values-{staging,production}.yaml criados uma vez; são do time
  deploy/rbac/ci-deployer.yaml                                     criado uma vez; Role mínima do pipeline
E com --terraform:
  infra/terraform/platform/*.tf                                    gerenciados; namespaces (Pod Security),
                                                                   kube-prometheus-stack e Argo Rollouts
  infra/terraform/platform/{staging,production}.tfvars, backend-*.hcl          criados uma vez

Análise do canary: o Argo Rollouts consulta o Prometheus durante o rollout e aborta (volta ao estável)
se a fração de erro do SLO passar de min(0,5; 10 x budget). Ex.: disponibilidade 99,9% -> aborta acima
de 1% de 5xx. Sem tráfego, a fração é 0 (não aborta por falta de dado).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from merge_settings import atomic_write
from observability import SloError, le_matcher, selector
from observability import load as load_slos

PLUGIN_ROOT: Final = Path(__file__).resolve().parent.parent
CHART_TEMPLATE: Final = PLUGIN_ROOT / "deploy-templates" / "helm-service"
TF_TEMPLATE: Final = PLUGIN_ROOT / "deploy-templates" / "terraform" / "platform"
MARKER: Final = "managed-by: dev-squad"
CHART_VERSIONS: Final = {
    "__KPS_VERSION__": "94.6.0",
    "__ARGO_ROLLOUTS_VERSION__": "2.43.12",
    "__OPENCOST_VERSION__": "2.5.36",
}
PROMETHEUS_ADDRESS: Final = "http://kube-prometheus-stack-prometheus.monitoring.svc:9090"
ANALYSIS_WINDOW: Final = "2m"
TF_ONCE: Final = frozenset(
    {"staging.tfvars", "production.tfvars", "backend-staging.hcl", "backend-production.hcl"}
)

# Padrões por stack: UID numérico do Dockerfile do kit (o kubelet só verifica runAsNonRoot com UID
# numérico), caminhos de health e dica de comando de migração.
STACK_DEFAULTS: Final[dict[str, dict[str, Any]]] = {
    "jvm": {
        "uid": 65532,
        "probes": ("/actuator/health/liveness", "/actuator/health/readiness"),
        "memory": ("512Mi", "768Mi"),
        "migrate": "Flyway/Liquibase no boot (spring.flyway.enabled) ou imagem dedicada: [\"flyway\", \"migrate\"]",
    },
    "go": {"uid": 65532, "probes": ("/livez", "/readyz"), "memory": ("64Mi", "128Mi"),
           "migrate": 'binário com subcomando: ["/app", "migrate", "up"] (golang-migrate/atlas embutidos)'},
    "rust": {"uid": 65532, "probes": ("/livez", "/readyz"), "memory": ("64Mi", "128Mi"),
             "migrate": 'binário com subcomando: ["/app", "migrate"] (sqlx::migrate!/refinery embutidos)'},
    "python": {"uid": 10001, "probes": ("/livez", "/readyz"), "memory": ("192Mi", "384Mi"),
               "migrate": '["python", "-m", "alembic", "upgrade", "head"]'},
    "node-ts": {"uid": 1000, "probes": ("/livez", "/readyz"), "memory": ("192Mi", "384Mi"),
                "migrate": '["node", "dist/migrate.js"] (node-pg-migrate/drizzle/prisma migrate deploy)'},
    "nextjs": {"uid": 1000, "probes": ("/livez", "/readyz"), "memory": ("256Mi", "512Mi"),
               "migrate": "o front não migra banco: dados vêm do backend (deixe desligado)",
               "writable": ["/app/.next/cache"]},
}  # fmt: skip


class PlatformError(Exception):
    """Pré-condição ausente (stack.json, Dockerfile)."""


@dataclass(slots=True)
class Report:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    analysis: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


class Writer:
    def __init__(self, project: Path, report: Report, dry_run: bool) -> None:
        self.project, self.report, self.dry_run = project, report, dry_run

    def managed(self, rel: str, content: str) -> None:
        path = self.project / rel
        if path.exists():
            current = path.read_text(encoding="utf-8")
            if MARKER not in current:
                self.report.kept.append(f"{rel} (sem marcador: mantido)")
                return
            if current == content:
                return
            self.report.updated.append(rel)
        else:
            self.report.created.append(rel)
        if not self.dry_run:
            atomic_write(path, content)

    def once(self, rel: str, content: str) -> None:
        path = self.project / rel
        if path.exists():
            self.report.kept.append(rel)
            return
        self.report.created.append(rel)
        if not self.dry_run:
            atomic_write(path, content)


# ----------------------------------------------------------------------------- análise (SLO -> canary)
def analysis_metrics(service: Any, metrics: dict[str, Any]) -> list[dict[str, Any]]:
    """Uma métrica de análise por SLO: fração de requisições ruins na janela curta do canary."""
    m, w = metrics["duration"], ANALYSIS_WINDOW
    out: list[dict[str, Any]] = []
    for slo in service.slos:
        total = f"(sum(rate({m}_count{selector(service, slo, metrics)}[{w}])) or vector(0))"
        if slo.type == "availability":
            bad_sel = selector(service, slo, metrics, f'{metrics["status_label"]}=~"5.."')
            bad = f"(sum(rate({m}_count{bad_sel}[{w}])) or vector(0))"
        else:
            good_sel = selector(service, slo, metrics, le_matcher(slo.threshold_seconds or 0))
            bad = f"({total} - (sum(rate({m}_bucket{good_sel}[{w}])) or vector(0)))"
        out.append(
            {
                "name": slo.name,
                "max_ratio": round(min(0.5, slo.budget * 10), 6),
                "query": f"{bad} / clamp_min({total}, 1e-9)",
            }
        )
    return out


def render_analysis(slug: str, items: list[dict[str, Any]]) -> str:
    head = (
        f"{{{{/* {MARKER} (platform_iac.py) — gerado de docs/ops/slos.json; não edite à mão. */}}}}\n"
        "{{- if and .Values.rollout.enabled .Values.rollout.analysis.enabled }}\n"
    )
    if not items:
        return (
            f"{{{{/* {MARKER} (platform_iac.py) — serviço sem SLO em docs/ops/slos.json. */}}}}\n"
            "{{- if and .Values.rollout.enabled .Values.rollout.analysis.enabled }}\n"
            '{{- fail "rollout.analysis.enabled=true, mas o serviço não tem SLO: rode setup-observability '
            'e depois platform_iac.py" }}\n'
            "{{- end }}\n"
        )
    lines = [
        head.rstrip("\n"),
        "# Fração de requisições ruins por SLO na janela do canary; acima do limite, o rollout é abortado.",
        "apiVersion: argoproj.io/v1alpha1",
        "kind: AnalysisTemplate",
        "metadata:",
        f"  name: {slug}-slo",
        "  labels:",
        '    {{- include "svc.labels" . | nindent 4 }}',
        "spec:",
        "  metrics:",
    ]
    for item in items:
        lines += [
            f"    - name: {item['name']}",
            "      interval: {{ .Values.rollout.analysis.interval }}",
            "      failureLimit: {{ .Values.rollout.analysis.failureLimit }}",
            f"      successCondition: result[0] <= {item['max_ratio']:g}",
            "      provider:",
            "        prometheus:",
            "          address: {{ .Values.rollout.analysis.prometheusAddress | quote }}",
            "          query: |",
            f"            {item['query']}",
        ]
    lines.append("{{- end }}")
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------- values
def _yaml_list(items: list[str], indent: int) -> str:
    pad = " " * indent
    return "\n".join(f"{pad}- {json.dumps(i)}" for i in items)


def render_values(slug: str, stack_id: str, *, has_slo: bool) -> str:
    d = STACK_DEFAULTS.get(stack_id, STACK_DEFAULTS["go"])
    live, ready = d["probes"]
    writable = json.dumps(d.get("writable", []))
    mem_req, mem_lim = d["memory"]
    return f"""# Values de {slug}. Este arquivo é do time: o platform_iac.py não o sobrescreve.
# Por ambiente: values-staging.yaml / values-production.yaml (aplicados depois deste).
# image.repository e image.digest são preenchidos pelo deploy/deploy.sh (sempre por digest).
team: ""                      # vira label dev-squad/team (custo por time no OpenCost)
costCenter: ""                # vira label dev-squad/cost-center
image:
  repository: ""
  digest: ""
  pullPolicy: IfNotPresent
imagePullSecrets: []          # ex.: [{{name: ghcr-pull}}] se o pacote do GHCR for privado

replicaCount: 3               # usado só com autoscaling.enabled=false
containerPort: 8080
args: []
service:
  type: ClusterIP
  port: 80

probes:                       # contrato de health da stack: veja .claude/stacks/{stack_id}.md
  startup: {{path: "{live}", periodSeconds: 5, failureThreshold: 30}}
  liveness: {{path: "{live}", periodSeconds: 10, failureThreshold: 3}}
  readiness: {{path: "{ready}", periodSeconds: 5, failureThreshold: 3}}

resources:                    # sem limit de CPU (evita throttling); memória com limit
  requests: {{cpu: 100m, memory: {mem_req}}}
  limits: {{memory: {mem_lim}}}

securityContext:
  runAsUser: {d["uid"]}           # UID numérico do Dockerfile (USER)

env: []                       # ex.: [{{name: OTEL_SERVICE_NAME, value: {slug}}}]
envFrom: []                   # ex.: [{{secretRef: {{name: {slug}-secrets}}}}] (segredo criado fora do chart)
podAnnotations: {{}}
lifecycle: {{}}
terminationGracePeriodSeconds: 30
tmpSizeLimit: 64Mi
writableDirs: {writable}      # além de /tmp: diretórios graváveis (emptyDir) com o filesystem read-only

autoscaling:
  enabled: true
  minReplicas: 3
  maxReplicas: 10
  targetCPUUtilizationPercentage: 70
podDisruptionBudget:
  enabled: true
  maxUnavailable: 1
serviceAccount:
  automountToken: false
  annotations: {{}}           # ex.: IRSA/Workload Identity
networkPolicy:
  enabled: true
  ingressFrom:                # quem pode chamar a porta http; acrescente o namespace do ingress controller
    - podSelector: {{}}       # mesmo namespace

rollout:
  enabled: true               # canary com Argo Rollouts (CRDs instalados pelo Terraform da plataforma)
  maxSurge: "25%"
  steps:
    - setWeight: 20
    - pause: {{duration: 2m}}
    - setWeight: 50
    - pause: {{duration: 3m}}
  analysis:
    enabled: {"true" if has_slo else "false"}{"" if has_slo else "              # sem SLO em docs/ops/slos.json"}
    startingStep: 1
    interval: 1m
    failureLimit: 1
    prometheusAddress: "{PROMETHEUS_ADDRESS}"

migrations:
  enabled: false              # true + command: roda como hook pre-install/pre-upgrade antes do rollout
  command: []                 # sugestão para {stack_id}: {d["migrate"]}
  activeDeadlineSeconds: 600
  resources:
    requests: {{cpu: 100m, memory: {mem_req}}}
    limits: {{memory: {mem_lim}}}
"""


ENV_VALUES: Final = {
    "staging": "autoscaling:\n  minReplicas: 2\n  maxReplicas: 4\n",
    "production": "autoscaling:\n  minReplicas: 3\n  maxReplicas: 10\n",
}


def render_chart_yaml(slug: str, stack_name: str) -> str:
    return (
        f"# {MARKER} (platform_iac.py). Remova esta linha para assumir o arquivo.\n"
        "apiVersion: v2\n"
        f"name: {slug}\n"
        f"description: Serviço {slug} ({stack_name}) — gerado pelo dev-squad.\n"
        "type: application\n"
        "version: 0.1.0\n"
        'appVersion: "0.0.0"  # a versão real é o digest da imagem, passado pelo deploy.sh\n'
    )


RBAC: Final = """# Criado uma vez por dev-squad (platform_iac.py); este arquivo é do time.
# Credencial mínima do pipeline de deploy, por namespace:
#   kubectl -n <namespace> apply -f deploy/rbac/ci-deployer.yaml
#   kubectl -n <namespace> create token ci-deployer --duration=8760h   # gere o kubeconfig com este token
# Secrets: o Helm guarda o estado do release em Secrets do namespace; não há como limitar por nome.
apiVersion: v1
kind: ServiceAccount
metadata:
  name: ci-deployer
automountServiceAccountToken: false
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: ci-deployer
rules:
  - apiGroups: [""]
    resources: [secrets, configmaps, services, serviceaccounts]
    verbs: [get, list, watch, create, update, patch, delete]
  - apiGroups: [""]
    resources: [pods, pods/log, events]
    verbs: [get, list, watch]
  - apiGroups: [apps]
    resources: [deployments]
    verbs: [get, list, watch, create, update, patch, delete]
  - apiGroups: [apps]
    resources: [replicasets]
    verbs: [get, list, watch]
  - apiGroups: [batch]
    resources: [jobs]
    verbs: [get, list, watch, create, update, patch, delete]
  - apiGroups: [autoscaling]
    resources: [horizontalpodautoscalers]
    verbs: [get, list, watch, create, update, patch, delete]
  - apiGroups: [policy]
    resources: [poddisruptionbudgets]
    verbs: [get, list, watch, create, update, patch, delete]
  - apiGroups: [networking.k8s.io]
    resources: [networkpolicies]
    verbs: [get, list, watch, create, update, patch, delete]
  - apiGroups: [argoproj.io]
    resources: [rollouts, analysistemplates]
    verbs: [get, list, watch, create, update, patch, delete]
  - apiGroups: [argoproj.io]
    resources: [analysisruns, experiments]
    verbs: [get, list, watch]
  - apiGroups: [monitoring.coreos.com]
    resources: [prometheusrules]
    verbs: [get, list, watch, create, update, patch, delete]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: ci-deployer
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: Role
  name: ci-deployer
subjects:
  - kind: ServiceAccount
    name: ci-deployer
"""


# ----------------------------------------------------------------------------- geração
def shipped_stacks(project: Path) -> list[dict[str, Any]]:
    state_file = project / ".claude" / "stack.json"
    if not state_file.is_file():
        raise PlatformError("`.claude/stack.json` não encontrado: rode /dev-squad:bootstrap-stack antes.")
    stacks = json.loads(state_file.read_text(encoding="utf-8")).get("stacks", [])
    return [s for s in stacks if (project / s["path"] / "Dockerfile").is_file()]


def generate_charts(project: Path, writer: Writer) -> None:
    stacks = shipped_stacks(project)
    if not stacks:
        writer.report.notes.append("Nenhuma stack com Dockerfile: nenhum chart gerado.")
        return
    slo_services: dict[str, Any] = {}
    metrics: dict[str, Any] = {}
    try:
        spec = load_slos(project)
        slo_services, metrics = {s.name: s for s in spec.services}, spec.metrics
    except SloError as exc:
        writer.report.notes.append(f"Sem SLOs ({exc}): análise do canary desligada nos values novos.")

    for stack in stacks:
        slug = stack["slug"]
        base = f"deploy/helm/{slug}"
        writer.managed(f"{base}/Chart.yaml", render_chart_yaml(slug, stack.get("name", stack["id"])))
        for src in sorted(CHART_TEMPLATE.rglob("*")):
            if src.is_file():
                writer.managed(f"{base}/{src.relative_to(CHART_TEMPLATE).as_posix()}", src.read_text("utf-8"))
        service = slo_services.get(slug)
        items = analysis_metrics(service, metrics) if service else []
        writer.report.analysis[slug] = items
        if not service:
            writer.report.notes.append(
                f"{slug}: sem SLO em docs/ops/slos.json; canary sem análise automática."
            )
        writer.managed(f"{base}/templates/analysis.yaml", render_analysis(slug, items))
        writer.once(f"{base}/values.yaml", render_values(slug, stack["id"], has_slo=bool(service)))
        for env, content in ENV_VALUES.items():
            writer.once(f"{base}/values-{env}.yaml", f"# Sobrescritas de {slug} em {env}.\n{content}")
    writer.once("deploy/rbac/ci-deployer.yaml", RBAC)


def generate_terraform(writer: Writer) -> None:
    for src in sorted(TF_TEMPLATE.iterdir()):
        if not src.is_file():
            continue
        content = src.read_text(encoding="utf-8")
        for placeholder, version in CHART_VERSIONS.items():
            content = content.replace(placeholder, version)
        rel = f"infra/terraform/platform/{src.name}"
        if src.name in TF_ONCE:
            writer.once(rel, content)
        else:
            writer.managed(rel, content)
    gitignore = writer.project / "infra" / "terraform" / ".gitignore"
    writer.once(
        gitignore.relative_to(writer.project).as_posix(),
        ".terraform/\n*.tfstate\n*.tfstate.*\n*.tfplan\ncrash.log\n",
    )


def generate(project: Path, *, charts: bool, terraform: bool, dry_run: bool = False) -> Report:
    report = Report()
    writer = Writer(project, report, dry_run)
    if charts:
        generate_charts(project, writer)
    if terraform:
        generate_terraform(writer)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dir", type=Path, default=Path.cwd())
    parser.add_argument("--charts", action="store_true")
    parser.add_argument("--terraform", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    both = not (args.charts or args.terraform)
    try:
        report = generate(
            args.dir.resolve(),
            charts=args.charts or both,
            terraform=args.terraform or both,
            dry_run=args.dry_run,
        )
    except PlatformError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
        return 0
    prefix = "[dry-run] " if args.dry_run else ""
    for label, items in (
        ("criado", report.created),
        ("atualizado", report.updated),
        ("mantido", report.kept),
    ):
        for item in items:
            print(f"{prefix}{label}: {item}")
    for slug, items in report.analysis.items():
        for item in items:
            print(f"análise do canary ({slug}/{item['name']}): aborta acima de {item['max_ratio']:.4%} ruins")
    for note in report.notes:
        print(f"nota: {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
