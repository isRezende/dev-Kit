#!/usr/bin/env python3
"""Gates de qualidade em staging: roteiro k6 (smoke E2E + carga) e regras do ZAP, como código.

Uso:
  quality_gates.py --dir . --check            # valida docs/quality/load.json contra docs/ops/slos.json
  quality_gates.py --dir . [--dry-run] [--json]

Gera:
  tests/load/<slug>.js   (gerenciado, linha `managed-by: dev-squad`) roteiro k6 com dois perfis:
                         K6_PROFILE=smoke  cada requisição uma vez; qualquer checagem falha = job falha
                         K6_PROFILE=load   taxa de chegada até target_rps; thresholds derivados dos SLOs
  .zap/rules.tsv         (criado uma vez; é seu) regras do ZAP baseline: o que falha o deploy

Os thresholds de carga vêm dos SLOs de docs/ops/slos.json (mesma fonte dos alertas):
  availability objetivo X%  ->  http_req_failed rate < (1 - X/100)
  latency objetivo P%, T s  ->  http_req_duration{route:R} p(P) < T*1000 ms   (sem rota: todas as respostas esperadas)
Um teste de minutos não mede o SLO de 30 dias; ele barra regressão antes da produção.

Schema de docs/quality/load.json:
{
  "version": 1,
  "services": [{
    "slug": "api",                         # slug da stack (.claude/stack.json); nomeia tests/load/<slug>.js
    "slo_service": "api",                  # opcional; serviço em slos.json (padrão: slug)
    "target_rps": 50, "duration": "5m", "ramp": "1m", "max_vus": 200,   # ramp/max_vus opcionais
    "requests": [
      {"name": "criar-pagamento", "method": "POST", "path": "/v1/pagamentos", "route": "/v1/pagamentos",
       "body": {"valor": 1000}, "expect": 201, "weight": 3, "headers": {"Idempotency-Key": "k6"}}
    ]
  }]
}
Autenticação: se K6_AUTH_TOKEN estiver no ambiente, vai como `Authorization: Bearer <token>`.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from merge_settings import atomic_write
from observability import SloError
from observability import load as load_slos

MARKER: Final = "managed-by: dev-squad"
LOAD_FILE: Final = Path("docs/quality/load.json")
ZAP_RULES: Final = Path(".zap/rules.tsv")
NAME_RE: Final = re.compile(r"^[a-z0-9]([a-z0-9-]{0,50}[a-z0-9])?$")
DURATION_RE: Final = re.compile(r"^[1-9]\d*(s|m|h)$")
TAG_UNSAFE: Final = re.compile(r"[^A-Za-z0-9/_.-]")
METHODS: Final = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})

# Regras passivas do ZAP (IDs em zaproxy.org/docs/alerts). FAIL bloqueia o deploy; o resto fica WARN no relatório.
ZAP_FAIL: Final = (
    ("10010", "Cookie No HttpOnly Flag"),
    ("10011", "Cookie Without Secure Flag"),
    ("10054", "Cookie without SameSite Attribute"),
    ("10021", "X-Content-Type-Options Header Missing"),
    ("10035", "Strict-Transport-Security Header"),
    ("10037", "Server Leaks Information via X-Powered-By"),
    ("10062", "PII Disclosure"),
    ("10098", "Cross-Domain Misconfiguration"),
    ("90022", "Application Error Disclosure"),
)
ZAP_IGNORE: Final = (("10096", "Timestamp Disclosure - Unix"),)


class GateError(Exception):
    """load.json inválido; a mensagem lista todos os problemas."""


@dataclass(frozen=True, slots=True)
class Request:
    name: str
    method: str
    path: str
    route: str
    expect: int
    weight: int
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LoadService:
    slug: str
    slo_service: str
    target_rps: float
    duration: str
    ramp: str
    max_vus: int
    requests: tuple[Request, ...]


@dataclass(slots=True)
class Report:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    thresholds: dict[str, dict[str, list[str]]] = field(default_factory=dict)


# ----------------------------------------------------------------------------- validação
def _req(raw: Any, where: str, errors: list[str]) -> Request | None:
    if not isinstance(raw, dict):
        errors.append(f"{where}: requisição precisa ser objeto")
        return None
    name, method, path = raw.get("name", ""), str(raw.get("method", "GET")).upper(), raw.get("path", "")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        errors.append(f"{where}: name {name!r} inválido (minúsculas, dígitos e hífen)")
    if method not in METHODS:
        errors.append(f"{where}: method {method!r} não suportado")
    if not isinstance(path, str) or not path.startswith("/"):
        errors.append(f"{where}: path precisa começar com '/'")
    expect, weight = raw.get("expect", 200), raw.get("weight", 1)
    if not isinstance(expect, int) or not 100 <= expect <= 599:
        errors.append(f"{where}: expect precisa ser status HTTP")
    if not isinstance(weight, int) or weight < 1:
        errors.append(f"{where}: weight precisa ser inteiro >= 1")
    headers = raw.get("headers", {})
    if not isinstance(headers, dict) or not all(isinstance(v, str) for v in headers.values()):
        errors.append(f"{where}: headers precisa ser objeto de strings")
    route = raw.get("route", path)
    if not isinstance(route, str) or not route.startswith("/"):
        errors.append(f"{where}: route precisa começar com '/'")
    if errors:
        return None
    return Request(name, method, path, route, expect, weight, raw.get("body"), dict(headers))


def parse_load(
    data: dict[str, Any], slo_services: dict[str, Any], slugs: set[str] | None
) -> list[LoadService]:
    errors: list[str] = []
    if data.get("version") != 1:
        errors.append("version precisa ser 1")
    services_raw = data.get("services")
    if not isinstance(services_raw, list) or not services_raw:
        raise GateError("services precisa ser lista não vazia")
    out: list[LoadService] = []
    seen: set[str] = set()
    for i, raw in enumerate(services_raw):
        where = f"services[{i}]"
        local: list[str] = []
        slug = raw.get("slug", "")
        if not isinstance(slug, str) or not NAME_RE.fullmatch(slug):
            local.append(f"{where}: slug {slug!r} inválido")
        elif slug in seen:
            local.append(f"{where}: slug {slug} duplicado")
        elif slugs is not None and slug not in slugs:
            local.append(f"{where}: slug {slug} não está em .claude/stack.json ({', '.join(sorted(slugs))})")
        seen.add(slug)
        slo_name = raw.get("slo_service", slug)
        if slo_name not in slo_services:
            local.append(
                f"{where}: serviço {slo_name!r} sem SLO em docs/ops/slos.json (sem SLO não há threshold)"
            )
        rps = raw.get("target_rps")
        if not isinstance(rps, (int, float)) or isinstance(rps, bool) or rps <= 0:
            local.append(f"{where}: target_rps precisa ser número > 0 (vem do brief: pico esperado)")
        duration, ramp = raw.get("duration", "5m"), raw.get("ramp", "1m")
        for key, val in (("duration", duration), ("ramp", ramp)):
            if not isinstance(val, str) or not DURATION_RE.fullmatch(val):
                local.append(f"{where}: {key} {val!r} inválido (ex.: 30s, 5m)")
        reqs_raw = raw.get("requests")
        requests: list[Request] = []
        if not isinstance(reqs_raw, list) or not reqs_raw:
            local.append(f"{where}: requests precisa ser lista não vazia")
        else:
            for j, rr in enumerate(reqs_raw):
                req_errors: list[str] = []
                req = _req(rr, f"{where}.requests[{j}]", req_errors)
                local += req_errors
                if req:
                    requests.append(req)
            names = [r.name for r in requests]
            if len(names) != len(set(names)):
                local.append(f"{where}: nomes de requisição repetidos")
        if not local:
            routes = {r.route for r in requests}
            for slo in slo_services[slo_name].slos:
                if slo.type == "latency" and slo.route and slo.route not in routes:
                    local.append(
                        f"{where}: SLO {slo.name} é da rota {slo.route}, que nenhuma requisição exercita "
                        "(o threshold passaria sem medir nada)"
                    )
        default_vus = max(50, math.ceil(float(rps) * 2)) if isinstance(rps, (int, float)) else 50
        max_vus = raw.get("max_vus", default_vus)
        if not isinstance(max_vus, int) or max_vus < 1:
            local.append(f"{where}: max_vus precisa ser inteiro >= 1")
        errors += local
        if not local:
            out.append(LoadService(slug, slo_name, float(rps), duration, ramp, max_vus, tuple(requests)))
    if errors:
        raise GateError("\n".join(f"- {e}" for e in errors))
    return out


# ----------------------------------------------------------------------------- thresholds
def route_tag(route: str) -> str:
    """Valor de tag seguro para o filtro de threshold do k6 (`{id}`, `:` e `,` quebram o parser)."""
    return TAG_UNSAFE.sub("_", route)


def _pct(objective: float) -> str:
    return f"{objective:g}"


def load_thresholds(svc: LoadService, slo_service: Any) -> dict[str, list[str]]:
    th: dict[str, list[str]] = {"checks": ["rate>0.99"]}
    for slo in slo_service.slos:
        if slo.type == "availability":
            th["http_req_failed"] = [f"rate<{slo.budget:g}"]
        elif slo.type == "latency" and slo.threshold_seconds is not None:  # parse_spec garante o limite
            key = (
                f"http_req_duration{{route:{route_tag(slo.route)}}}"
                if slo.route
                else "http_req_duration{expected_response:true}"
            )
            th.setdefault(key, []).append(f"p({_pct(slo.objective)})<{slo.threshold_seconds * 1000:g}")
    return th


SMOKE_THRESHOLDS: Final = {"checks": ["rate==1"], "http_req_failed": ["rate==0"]}


def render_script(svc: LoadService, thresholds: dict[str, list[str]]) -> str:
    plan = {
        "requests": [
            {k: v for k, v in {**asdict(r), "route": route_tag(r.route)}.items() if v is not None and v != {}}
            for r in svc.requests
        ],
        "load": {
            "target_rps": svc.target_rps,
            "duration": svc.duration,
            "ramp": svc.ramp,
            "max_vus": svc.max_vus,
            "pre_vus": min(svc.max_vus, max(10, math.ceil(svc.target_rps))),
        },
        "thresholds": {"smoke": SMOKE_THRESHOLDS, "load": thresholds},
    }
    plan_json = json.dumps(plan, indent=2, ensure_ascii=False)
    return f"""// {MARKER} (quality_gates.py) — gerado de docs/quality/load.json + docs/ops/slos.json; não edite à mão.
// Perfis: K6_PROFILE=smoke (E2E: cada requisição uma vez) | K6_PROFILE=load (carga com thresholds dos SLOs).
// Uso local: k6 run -e BASE_URL=http://localhost:8080 -e K6_PROFILE=smoke tests/load/{svc.slug}.js
import http from "k6/http";
import {{ check, fail }} from "k6";

const PLAN = {plan_json};

const PROFILE = __ENV.K6_PROFILE || "smoke";
const BASE_URL = (__ENV.BASE_URL || "").replace(/\\/+$/, "");
if (!BASE_URL) fail("defina BASE_URL (ex.: -e BASE_URL=https://staging.exemplo.com)");
if (!PLAN.thresholds[PROFILE]) fail(`K6_PROFILE inválido: ${{PROFILE}} (use smoke ou load)`);

const L = PLAN.load;
const SCENARIOS = {{
  smoke: {{ executor: "per-vu-iterations", vus: 1, iterations: 1, maxDuration: "2m" }},
  load: {{
    executor: "ramping-arrival-rate",
    startRate: 1,
    timeUnit: "1s",
    preAllocatedVUs: L.pre_vus,
    maxVUs: L.max_vus,
    stages: [
      {{ target: L.target_rps, duration: L.ramp }},
      {{ target: L.target_rps, duration: L.duration }},
      {{ target: 0, duration: "30s" }},
    ],
  }},
}};

export const options = {{
  scenarios: {{ [PROFILE]: SCENARIOS[PROFILE] }},
  thresholds: PLAN.thresholds[PROFILE],
  discardResponseBodies: PROFILE === "load",
}};

const TOTAL_WEIGHT = PLAN.requests.reduce((acc, r) => acc + (r.weight || 1), 0);

function pick() {{
  let n = Math.random() * TOTAL_WEIGHT;
  for (const r of PLAN.requests) {{
    n -= r.weight || 1;
    if (n < 0) return r;
  }}
  return PLAN.requests[PLAN.requests.length - 1];
}}

function send(r) {{
  const headers = Object.assign({{}}, r.headers || {{}});
  if (__ENV.K6_AUTH_TOKEN) headers.Authorization = `Bearer ${{__ENV.K6_AUTH_TOKEN}}`;
  let body = null;
  if (r.body !== undefined) {{
    body = typeof r.body === "string" ? r.body : JSON.stringify(r.body);
    if (typeof r.body !== "string" && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  }}
  const res = http.request(r.method, BASE_URL + r.path, body, {{
    headers,
    tags: {{ name: r.name, route: r.route }},
    responseCallback: http.expectedStatuses(r.expect),
  }});
  check(res, {{ [`${{r.name}}: status ${{r.expect}}`]: (x) => x.status === r.expect }});
}}

export default function () {{
  if (PROFILE === "smoke") {{
    for (const r of PLAN.requests) send(r);
  }} else {{
    send(pick());
  }}
}}
"""


def render_zap_rules() -> str:
    lines = [
        "# Regras do ZAP baseline (zaproxy.org/docs/docker/baseline-scan). Formato: id<TAB>nível<TAB>(nome).",
        "# FAIL bloqueia o deploy (o workflow roda com -I: WARN não bloqueia). Este arquivo é seu: ajuste e versione.",
        "# 10035 (HSTS) só faz sentido se o staging responder em HTTPS; se não, troque para WARN e registre o motivo.",
    ]
    lines += [f"{rid}\tFAIL\t({name})" for rid, name in ZAP_FAIL]
    lines += [f"{rid}\tIGNORE\t({name})" for rid, name in ZAP_IGNORE]
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------- escrita
def _write_managed(project: Path, rel: str, content: str, report: Report, dry_run: bool) -> None:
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


def generate(project: Path, *, dry_run: bool = False) -> Report:
    spec = load_slos(project)
    slo_services = {s.name: s for s in spec.services}
    state_file = project / ".claude" / "stack.json"
    slugs = None
    if state_file.is_file():
        slugs = {s["slug"] for s in json.loads(state_file.read_text(encoding="utf-8")).get("stacks", [])}
    path = project / LOAD_FILE
    if not path.is_file():
        raise GateError(f"{LOAD_FILE} não encontrado: rode /dev-squad:quality-gates para defini-lo.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GateError(f"{LOAD_FILE} não é JSON válido: {exc}") from exc
    services = parse_load(data, slo_services, slugs)

    report = Report()
    for svc in services:
        th = load_thresholds(svc, slo_services[svc.slo_service])
        report.thresholds[svc.slug] = th
        _write_managed(project, f"tests/load/{svc.slug}.js", render_script(svc, th), report, dry_run)
    zap = project / ZAP_RULES
    if zap.exists():
        report.kept.append(ZAP_RULES.as_posix())
    else:
        report.created.append(ZAP_RULES.as_posix())
        if not dry_run:
            atomic_write(zap, render_zap_rules())
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dir", type=Path, default=Path.cwd())
    parser.add_argument("--check", action="store_true", help="só valida (não escreve)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = generate(args.dir.resolve(), dry_run=args.dry_run or args.check)
    except (GateError, SloError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
        return 0
    if args.check:
        print(f"ok: {len(report.thresholds)} serviço(s) com roteiro de carga válido")
        return 0
    prefix = "[dry-run] " if args.dry_run else ""
    for label, items in (
        ("criado", report.created),
        ("atualizado", report.updated),
        ("mantido", report.kept),
    ):
        for item in items:
            print(f"{prefix}{label}: {item}")
    for slug, th in report.thresholds.items():
        print(f"thresholds de carga ({slug}):")
        for metric, rules in th.items():
            print(f"  {metric}: {', '.join(rules)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
