#!/usr/bin/env python3
"""SLOs como código: gera alertas, dashboards e runbooks a partir de docs/ops/slos.json.

Uso:
  observability.py --dir . --check            # valida slos.json (buckets, objetivos, nomes)
  observability.py --dir . [--dry-run] [--json]

Gera (arquivos gerenciados, com a linha `managed-by: dev-squad`):
  deploy/observability/<serviço>-slo-rules.yaml   PrometheusRule (Prometheus Operator): recording rules
                                                  do SLI + alertas multi-janela por burn rate (SRE Workbook)
                                                  + alerta de métrica ausente
  deploy/observability/<serviço>-dashboard.yaml   ConfigMap com dashboard Grafana (sidecar do kube-prometheus-stack)
  docs/ops/runbooks/<serviço>.md                  runbook por alerta (linkado nos alertas)

Métricas: OpenTelemetry `http.server.request.duration` exportado ao Prometheus como
`http_server_request_duration_seconds` (histograma, labels `http_response_status_code`, `http_route`).
O limite de um SLO de latência precisa ser um limite de bucket do histograma; caso contrário o SLI
seria calculado errado em silêncio, e a validação falha.

Schema de slos.json:
{
  "version": 1,
  "runbook_base_url": "https://github.com/<org>/<repo>/blob/main/docs/ops/runbooks",   (opcional)
  "prometheus_rule_labels": {"release": "kube-prometheus-stack"},                     (opcional)
  "metrics": {"duration": "http_server_request_duration_seconds", "status_label": "http_response_status_code",
              "route_label": "http_route", "buckets": [0.005, ..., 10]},              (opcional; padrão OTel)
  "services": [{
    "name": "go-services-conciliador", "selector": "job=\\"go-services-conciliador\\"", "owner": "@ana",
    "slos": [
      {"name": "disponibilidade", "type": "availability", "objective": 99.9},
      {"name": "latencia-webhook", "type": "latency", "objective": 99.0, "threshold_seconds": 0.25,
       "route": "/webhooks/adquirente"}
    ]
  }]
}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from merge_settings import atomic_write

MARKER: Final = "managed-by: dev-squad"
SLOS_FILE: Final = Path("docs/ops/slos.json")
OTEL_BUCKETS: Final = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1, 2.5, 5, 7.5, 10)
DEFAULT_METRICS: Final = {
    "duration": "http_server_request_duration_seconds",
    "status_label": "http_response_status_code",
    "route_label": "http_route",
}
WINDOWS: Final = ("5m", "30m", "1h", "2h", "6h", "1d", "3d", "30d")
# SRE Workbook, cap. 5 (janela de 30 dias): (fator, janela longa, janela curta, severidade, for)
BURN_RULES: Final = (
    (14.4, "1h", "5m", "page", "2m"),
    (6.0, "6h", "30m", "page", "2m"),
    (3.0, "1d", "2h", "ticket", "15m"),
    (1.0, "3d", "6h", "ticket", "15m"),
)
NAME_RE: Final = re.compile(r"^[a-z0-9]([a-z0-9-]{0,50}[a-z0-9])?$")


class SloError(Exception):
    """slos.json inválido; a mensagem lista todos os problemas."""


@dataclass(frozen=True, slots=True)
class Slo:
    name: str
    type: str
    objective: float
    threshold_seconds: float | None = None
    route: str | None = None

    @property
    def budget(self) -> float:
        return round(1 - self.objective / 100, 10)


@dataclass(frozen=True, slots=True)
class Service:
    name: str
    selector: str
    owner: str
    slos: tuple[Slo, ...]


@dataclass(frozen=True, slots=True)
class Spec:
    services: tuple[Service, ...]
    metrics: dict[str, Any]
    buckets: tuple[float, ...]
    rule_labels: dict[str, str]
    runbook_base_url: str | None


@dataclass(slots=True)
class Report:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    alerts: int = 0
    recording_rules: int = 0


# ----------------------------------------------------------------------------- validação
def parse_spec(data: dict[str, Any]) -> Spec:
    errors: list[str] = []
    if data.get("version") != 1:
        errors.append("version deve ser 1")
    metrics = {**DEFAULT_METRICS, **{k: v for k, v in data.get("metrics", {}).items() if k != "buckets"}}
    buckets = tuple(float(b) for b in data.get("metrics", {}).get("buckets", OTEL_BUCKETS))
    services: list[Service] = []
    seen: set[str] = set()
    for i, raw in enumerate(data.get("services", [])):
        name = raw.get("name", "")
        where = f"services[{i}] ({name or '?'})"
        if not NAME_RE.match(name):
            errors.append(f"{where}: name deve ser minúsculo com hífens (igual ao Deployment)")
        if name in seen:
            errors.append(f"{where}: serviço duplicado")
        seen.add(name)
        selector = raw.get("selector") or f'job="{name}"'
        if not re.fullmatch(
            r'[a-zA-Z_]\w*(=|!=|=~|!~)"[^"]*"(\s*,\s*[a-zA-Z_]\w*(=|!=|=~|!~)"[^"]*")*', selector
        ):
            errors.append(f'{where}: selector inválido {selector!r} (ex.: job="api", namespace="prod")')
        slos: list[Slo] = []
        slo_names: set[str] = set()
        for j, s in enumerate(raw.get("slos", [])):
            sw = f"{where}.slos[{j}] ({s.get('name', '?')})"
            sname, stype, obj = s.get("name", ""), s.get("type"), s.get("objective")
            if not NAME_RE.match(sname):
                errors.append(f"{sw}: name inválido")
            if sname in slo_names:
                errors.append(f"{sw}: SLO duplicado")
            slo_names.add(sname)
            if stype not in ("availability", "latency"):
                errors.append(f"{sw}: type deve ser availability ou latency")
            if not isinstance(obj, (int, float)) or not 90 <= obj < 100:
                errors.append(f"{sw}: objective deve estar em [90, 100) — 100% não deixa error budget")
            threshold = s.get("threshold_seconds")
            if stype == "latency":
                if not isinstance(threshold, (int, float)):
                    errors.append(f"{sw}: threshold_seconds é obrigatório em SLO de latência")
                elif not any(abs(threshold - b) < 1e-9 for b in buckets):
                    lower = max((b for b in buckets if b < threshold), default=None)
                    upper = min((b for b in buckets if b > threshold), default=None)
                    errors.append(
                        f"{sw}: threshold_seconds={threshold} não é limite de bucket do histograma; "
                        f"use {lower} ou {upper}, ou configure buckets próprios (View do OTel) e "
                        "liste-os em metrics.buckets"
                    )
            elif threshold is not None:
                errors.append(f"{sw}: threshold_seconds só se aplica a latency")
            route = s.get("route")
            if route is not None and ('"' in route or "\\" in route):
                errors.append(f"{sw}: route não pode conter aspas ou barra invertida")
            slos.append(Slo(sname, str(stype), float(obj or 0), threshold, route))
        if not slos:
            errors.append(f"{where}: ao menos um SLO é obrigatório")
        services.append(Service(name, selector, raw.get("owner", ""), tuple(slos)))
    if not services:
        errors.append("services vazio")
    if errors:
        raise SloError("slos.json inválido:\n  - " + "\n  - ".join(errors))
    labels = {
        str(k): str(v)
        for k, v in data.get("prometheus_rule_labels", {"release": "kube-prometheus-stack"}).items()
    }
    base = data.get("runbook_base_url")
    return Spec(tuple(services), metrics, buckets, labels, base.rstrip("/") if base else None)


# ----------------------------------------------------------------------------- PromQL
def le_matcher(threshold: float) -> str:
    """Casa o label `le` independentemente da formatação (0.25, 0.250, 1, 1.0)."""
    text = f"{threshold:g}"
    if "." in text:
        return 'le=~"' + text.replace(".", "\\\\.") + '0*"'
    return 'le=~"' + text + '(\\\\.0+)?"'


def selector(service: Service, slo: Slo, metrics: dict[str, Any], *extra: str) -> str:
    parts = [service.selector]
    if slo.route:
        parts.append(f'{metrics["route_label"]}="{slo.route}"')
    parts.extend(extra)
    return "{" + ", ".join(parts) + "}"


def sli_error_expr(service: Service, slo: Slo, metrics: dict[str, Any], window: str) -> str:
    m = metrics["duration"]
    total = f"sum(rate({m}_count{selector(service, slo, metrics)}[{window}]))"
    if slo.type == "availability":
        bad = f"sum(rate({m}_count{selector(service, slo, metrics, metrics['status_label'] + '=~' + chr(34) + '5..' + chr(34))}[{window}]))"
        return f"({bad} or vector(0)) / {total}"
    good = f"sum(rate({m}_bucket{selector(service, slo, metrics, le_matcher(slo.threshold_seconds or 0))}[{window}]))"
    return f"1 - ({good} / {total})"


def record_name(window: str) -> str:
    return f"slo:sli_error:ratio_rate{window}"


def camel(*parts: str) -> str:
    return "".join(p.capitalize() for part in parts for p in re.split(r"[-_]", part) if p)


def build_rules(service: Service, spec: Spec) -> tuple[dict[str, Any], int, int]:
    recording: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    for slo in service.slos:
        labels = {"service": service.name, "slo": slo.name}
        for window in WINDOWS:
            recording.append(
                {
                    "record": record_name(window),
                    "expr": sli_error_expr(service, slo, spec.metrics, window),
                    "labels": labels,
                }
            )
        sel = f'{{service="{service.name}", slo="{slo.name}"}}'
        runbook = _runbook_url(spec, service, slo)
        for severity in ("page", "ticket"):
            clauses = [
                f"({record_name(long_w)}{sel} > {factor} * {slo.budget:g} and {record_name(short_w)}{sel} > {factor} * {slo.budget:g})"
                for factor, long_w, short_w, sev, _ in BURN_RULES
                if sev == severity
            ]
            for_ = next(f for _, _, _, sev, f in BURN_RULES if sev == severity)
            alerts.append(
                {
                    "alert": f"SLO{camel(service.name, slo.name)}BurnRate{'Critical' if severity == 'page' else 'Warning'}",
                    "expr": " or ".join(clauses),
                    "for": for_,
                    "labels": {
                        "severity": "critical" if severity == "page" else "warning",
                        **labels,
                        "routing": severity,
                    },
                    "annotations": {
                        "summary": f"{service.name}: SLO {slo.name} consumindo error budget "
                        + ("rápido (página)" if severity == "page" else "acima do previsto (ticket)"),
                        "description": f"Objetivo {slo.objective:g}% em 30 dias (budget {slo.budget * 100:g}%). "
                        "Veja o painel de burn rate no dashboard do serviço.",
                        "runbook_url": runbook,
                    },
                }
            )
    m = spec.metrics["duration"]
    alerts.append(
        {
            "alert": f"SLO{camel(service.name)}MetricAbsent",
            "expr": f"absent({m}_count{{{service.selector}}})",
            "for": "15m",
            "labels": {"severity": "warning", "service": service.name, "routing": "ticket"},
            "annotations": {
                "summary": f"{service.name}: métrica de SLI ausente; os alertas de SLO estão cegos",
                "description": f"Nenhuma série {m}_count{{{service.selector}}} há 15 minutos. Verifique a "
                "instrumentação OpenTelemetry e o coletor.",
                "runbook_url": _runbook_url(spec, service, None),
            },
        }
    )
    manifest = {
        "apiVersion": "monitoring.coreos.com/v1",
        "kind": "PrometheusRule",
        "metadata": {
            "name": f"{service.name}-slo",
            "labels": {**spec.rule_labels, "app.kubernetes.io/managed-by": "dev-squad"},
        },
        "spec": {
            "groups": [
                {"name": f"{service.name}-slo-sli", "interval": "30s", "rules": recording},
                {"name": f"{service.name}-slo-alerts", "rules": alerts},
            ]
        },
    }
    return manifest, len(recording), len(alerts)


def _runbook_url(spec: Spec, service: Service, slo: Slo | None) -> str:
    anchor = f"#{slo.name}" if slo else "#metrica-ausente"
    base = spec.runbook_base_url or "docs/ops/runbooks"
    return f"{base}/{service.name}.md{anchor}"


# ----------------------------------------------------------------------------- dashboard
def build_dashboard(service: Service, spec: Spec) -> dict[str, Any]:
    m = spec.metrics["duration"]
    sel = "{" + service.selector + "}"
    ds = {"type": "prometheus", "uid": "${datasource}"}
    panels: list[dict[str, Any]] = []

    def panel(
        title: str,
        ptype: str,
        targets: list[tuple[str, str]],
        x: int,
        y: int,
        w: int,
        unit: str,
        **extra: Any,
    ) -> None:
        panels.append(
            {
                "id": len(panels) + 1,
                "type": ptype,
                "title": title,
                "datasource": ds,
                "gridPos": {"x": x, "y": y, "w": w, "h": 6 if ptype == "stat" else 8},
                "fieldConfig": {"defaults": {"unit": unit, **extra.get("defaults", {})}, "overrides": []},
                "targets": [
                    {"refId": chr(65 + i), "expr": e, "legendFormat": legend, "datasource": ds}
                    for i, (e, legend) in enumerate(targets)
                ],
                "options": extra.get("options", {}),
            }
        )

    width = max(4, 24 // max(1, len(service.slos)))
    for i, slo in enumerate(service.slos):
        s = f'{{service="{service.name}", slo="{slo.name}"}}'
        panel(
            f"Error budget restante · {slo.name} ({slo.objective:g}%)",
            "stat",
            [(f"1 - ({record_name('30d')}{s} / {slo.budget:g})", slo.name)],
            (i * width) % 24,
            0,
            width,
            "percentunit",
            defaults={
                "min": 0,
                "max": 1,
                "thresholds": {
                    "mode": "absolute",
                    "steps": [
                        {"color": "red", "value": None},
                        {"color": "orange", "value": 0.25},
                        {"color": "green", "value": 0.5},
                    ],
                },
            },
        )
    panel(
        "Requisições por segundo",
        "timeseries",
        [(f"sum(rate({m}_count{sel}[5m]))", "rps")],
        0,
        6,
        12,
        "reqps",
    )
    status = spec.metrics["status_label"]
    sel_5xx = "{" + service.selector + f', {status}=~"5.."' + "}"
    panel(
        "Taxa de erro 5xx",
        "timeseries",
        [(f"(sum(rate({m}_count{sel_5xx}[5m])) or vector(0)) / sum(rate({m}_count{sel}[5m]))", "5xx")],
        12,
        6,
        12,
        "percentunit",
    )
    panel(
        "Latência (p50 / p95 / p99)",
        "timeseries",
        [
            (f"histogram_quantile({q}, sum by (le) (rate({m}_bucket{sel}[5m])))", f"p{int(q * 100)}")
            for q in (0.5, 0.95, 0.99)
        ],
        0,
        14,
        12,
        "s",
    )
    panel(
        "Burn rate 1h (1 = consumo exato do budget em 30d)",
        "timeseries",
        [
            (f'{record_name("1h")}{{service="{service.name}", slo="{slo.name}"}} / {slo.budget:g}', slo.name)
            for slo in service.slos
        ],
        12,
        14,
        12,
        "none",
    )
    return {
        "title": f"SLO · {service.name}",
        "uid": f"slo-{service.name}"[:40],
        "tags": ["slo", "dev-squad"],
        "timezone": "browser",
        "schemaVersion": 39,
        "time": {"from": "now-24h", "to": "now"},
        "refresh": "1m",
        "templating": {
            "list": [
                {
                    "name": "datasource",
                    "type": "datasource",
                    "query": "prometheus",
                    "label": "Prometheus",
                    "current": {},
                }
            ]
        },
        "panels": panels,
    }


def dashboard_configmap(service: Service, spec: Spec) -> dict[str, Any]:
    return {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {
            "name": f"{service.name}-slo-dashboard",
            "labels": {"grafana_dashboard": "1", "app.kubernetes.io/managed-by": "dev-squad"},
        },
        "data": {f"{service.name}-slo.json": json.dumps(build_dashboard(service, spec), ensure_ascii=False)},
    }


# ----------------------------------------------------------------------------- runbook
def build_runbook(service: Service, spec: Spec) -> str:
    lines = [
        f"<!-- {MARKER} (observability.py). Edite slos.json e regenere; remova esta linha para assumir o arquivo. -->",
        f"# Runbook · {service.name}",
        "",
        f"Dono: {service.owner or '(definir)'} · Dashboard: Grafana → **SLO · {service.name}** · "
        f"Seletor das métricas: `{service.selector}`",
        "",
        "## Primeiros 5 minutos (qualquer alerta)",
        "1. Abra o dashboard e confirme o impacto: taxa de erro, latência e quanto do error budget resta.",
        f"2. Houve deploy recente? `gh run list --workflow delivery --limit 5` e "
        f"`kubectl -n <ns> rollout history deployment/{service.name}`.",
        f"3. Se coincidiu com um deploy: **reverta primeiro, investigue depois**: "
        f"`kubectl -n <ns> rollout undo deployment/{service.name}` (ou `kubectl argo rollouts abort` em canary).",
        "4. Abra o incidente no Claude Code: `/dev-squad:incident` (cria a issue, timeline e comunicação).",
        "5. Não ficou claro? Procure traces com erro no período e dependências degradadas (DB, filas, terceiros).",
        "",
    ]
    for slo in service.slos:
        kind = (
            f"respostas 5xx acima de {slo.budget * 100:g}% das requisições"
            if slo.type == "availability"
            else f"mais de {slo.budget * 100:g}% das requisições acima de {slo.threshold_seconds:g}s"
        )
        lines += [
            f'<a id="{slo.name}"></a>',
            f"## SLO `{slo.name}`: {slo.objective:g}% em 30 dias",
            f"**O que significa:** o serviço está com {kind}"
            + (f" na rota `{slo.route}`" if slo.route else "")
            + ", "
            "num ritmo que esgota o error budget antes do fim da janela.",
            "",
            "| Alerta | Severidade | Ação |",
            "|---|---|---|",
            f"| `SLO{camel(service.name, slo.name)}BurnRateCritical` | página | Budget de 30 dias acaba em horas a 2 dias. Mitigue agora |",
            f"| `SLO{camel(service.name, slo.name)}BurnRateWarning` | ticket | Consumo acima do previsto. Investigue no horário comercial |",
            "",
            "**Diagnóstico:**",
        ]
        if slo.type == "availability":
            lines += [
                "- Quais rotas/códigos concentram os 5xx? Painel *Taxa de erro 5xx*; quebre por `http_route`.",
                "- Erros vêm de uma dependência (timeouts, pool esgotado, circuit breaker aberto)?",
                "- Pods reiniciando ou sem readiness? `kubectl -n <ns> get pods` / `describe`.",
            ]
        else:
            lines += [
                "- A latência subiu em todas as rotas ou numa só? Painel *Latência*; compare p50 e p99.",
                "- Saturação: CPU throttling, GC, pool de conexões, filas internas, banco lento (`EXPLAIN`).",
                "- Aumento de tráfego? Compare *Requisições por segundo* com o normal e confira o HPA.",
            ]
        lines += [
            "",
            "**Mitigação:** rollback se houver deploy recente; escale horizontalmente se for saturação; "
            "ative degradação (feature flag, cache, rate limit) se a causa for dependência.",
            "",
        ]
    lines += [
        '<a id="metrica-ausente"></a>',
        "## Métrica de SLI ausente",
        "Os alertas acima estão cegos. Verifique: o serviço está no ar? A instrumentação OpenTelemetry exporta "
        f"`{spec.metrics['duration']}`? O coletor e o scrape do Prometheus estão saudáveis?",
        "",
        "## Depois do incidente",
        "Postmortem sem culpados com `/dev-squad:incident` (fase de postmortem): ações viram issues; "
        "se o SLO estiver errado, ajuste `docs/ops/slos.json` num PR com justificativa.",
    ]
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------- YAML
def to_yaml(value: Any, indent: int = 0) -> str:
    """Emissor YAML mínimo e seguro: strings sempre entre aspas (JSON é YAML válido)."""
    pad = "  " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        out = []
        for k, v in value.items():
            key = json.dumps(str(k), ensure_ascii=False)
            if isinstance(v, (dict, list)) and v:
                out.append(f"{pad}{key}:\n{to_yaml(v, indent + 1)}")
            else:
                out.append(f"{pad}{key}: {to_yaml(v, 0)}")
        return "\n".join(out)
    if isinstance(value, list):
        if not value:
            return "[]"
        out = []
        for item in value:
            if isinstance(item, (dict, list)) and item:
                body = to_yaml(item, indent + 1)
                out.append(f"{pad}- {body.lstrip()}")
            else:
                out.append(f"{pad}- {to_yaml(item, 0)}")
        return "\n".join(out)
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return json.dumps(value)
    return json.dumps(str(value), ensure_ascii=False)


def manifest_yaml(doc: dict[str, Any]) -> str:
    return f"# {MARKER} (observability.py) — gerado de docs/ops/slos.json; não edite à mão.\n{to_yaml(doc)}\n"


# ----------------------------------------------------------------------------- escrita
def write_managed(project: Path, rel: str, content: str, report: Report, dry_run: bool) -> None:
    path = project / rel
    if path.exists():
        current = path.read_text(encoding="utf-8")
        if MARKER not in current:
            report.kept.append(f"{rel} (sem marcador: mantido)")
            return
        if current == content:
            return
        report.updated.append(rel)
    else:
        report.created.append(rel)
    if not dry_run:
        atomic_write(path, content)


def generate(project: Path, spec: Spec, *, dry_run: bool = False) -> Report:
    report = Report()
    for service in spec.services:
        rules, n_rec, n_alerts = build_rules(service, spec)
        report.recording_rules += n_rec
        report.alerts += n_alerts
        write_managed(
            project,
            f"deploy/observability/{service.name}-slo-rules.yaml",
            manifest_yaml(rules),
            report,
            dry_run,
        )
        write_managed(
            project,
            f"deploy/observability/{service.name}-dashboard.yaml",
            manifest_yaml(dashboard_configmap(service, spec)),
            report,
            dry_run,
        )
        write_managed(
            project, f"docs/ops/runbooks/{service.name}.md", build_runbook(service, spec), report, dry_run
        )
    return report


def load(project: Path) -> Spec:
    path = project / SLOS_FILE
    if not path.is_file():
        raise SloError(f"{SLOS_FILE} não encontrado: rode /dev-squad:setup-observability para defini-lo.")
    try:
        return parse_spec(json.loads(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError as exc:
        raise SloError(f"{SLOS_FILE} não é JSON válido: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dir", type=Path, default=Path.cwd())
    parser.add_argument("--check", action="store_true", help="só valida slos.json")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        spec = load(args.dir.resolve())
    except SloError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    if args.check:
        total = sum(len(s.slos) for s in spec.services)
        print(f"ok: {len(spec.services)} serviço(s), {total} SLO(s) válidos")
        return 0
    report = generate(args.dir.resolve(), spec, dry_run=args.dry_run)
    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
    else:
        prefix = "[dry-run] " if args.dry_run else ""
        for label, items in (
            ("criado", report.created),
            ("atualizado", report.updated),
            ("mantido", report.kept),
        ):
            for item in items:
                print(f"{prefix}{label}: {item}")
        print(f"{report.recording_rules} recording rules, {report.alerts} alertas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
