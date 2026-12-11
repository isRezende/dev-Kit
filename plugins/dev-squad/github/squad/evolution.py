#!/usr/bin/env python3
# managed-by: dev-squad (setup-github)
"""Evolução do sistema: registro de dívida técnica e de descontinuações, validados no PR.

Uso:
  evolution.py [--dir .] --check            valida; exit 1 com erro (check "evolution")
  evolution.py [--dir .] --write            valida e grava docs/evolution/README.md (ranking + calendário)
  evolution.py [--dir .] --json [--today AAAA-MM-DD]

docs/evolution/debt.json — dívida técnica com custo explícito:
{"version": 1, "items": [{
  "id": "DEBT-001", "title": "...", "kind": "code|architecture|test|infra|security|docs|dependency",
  "interest": 1-5,     # quanto custa carregar por mês (incidentes, lentidão, retrabalho)
  "principal": 1-5,    # esforço para pagar
  "owner": "@time", "created": "2026-12-10", "status": "open|planned|paid",
  "issue": 123 (opcional), "notes": "..." }]}
  Prioridade = interest / principal (juros altos e pagamento barato primeiro).
  No código: `TODO(DEBT-001): ...` (também FIXME/HACK/XXX). Marcador com ID inexistente ou de item pago = erro;
  marcador sem ID = aviso (dívida invisível).

docs/evolution/deprecations.json — descontinuações (APIs, eventos, features, serviços):
{"version": 1, "items": [{
  "id": "DEP-001", "what": "GET /v1/relatorios", "kind": "api-operation|api-version|event|feature|service",
  "replacement": "GET /v2/relatorios", "owner": "@time", "adr": "docs/adr/0007-....md",
  "deprecated_on": "2027-01-15", "sunset_on": "2027-07-15", "status": "announced|deprecated|removed",
  "operation_ids": ["listarRelatorios"] (opcional), "usage_query": "<PromQL do tráfego residual>" (opcional) }]}
  Erros: sunset antes de deprecated_on; status != removed com sunset vencido (remova ou adie com nova data
  e justificativa no ADR); operation_id que não está `deprecated: true` com `x-sunset` igual ao sunset_on
  no OpenAPI; operação `deprecated: true` no OpenAPI sem registro aqui.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Final

MARKER: Final = "<!-- managed-by: dev-squad (evolution.py) -->"
DEBT_FILE: Final = Path("docs/evolution/debt.json")
DEP_FILE: Final = Path("docs/evolution/deprecations.json")
OUT_FILE: Final = Path("docs/evolution/README.md")
DEBT_ID_RE: Final = re.compile(r"^DEBT-\d{3,4}$")
DEP_ID_RE: Final = re.compile(r"^DEP-\d{3,4}$")
MARKER_RE: Final = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b(?:\((DEBT-\d{3,4})\))?")
DEBT_KINDS: Final = frozenset({"code", "architecture", "test", "infra", "security", "docs", "dependency"})
DEP_KINDS: Final = frozenset({"api-operation", "api-version", "event", "feature", "service"})
SKIP_DIRS: Final = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "target",
        "build",
        "dist",
        "vendor",
        ".gradle",
        "__pycache__",
        ".next",
    }
)
CODE_SUFFIXES: Final = frozenset(
    {".py", ".go", ".rs", ".java", ".kt", ".kts", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".sql", ".sh", ".tf", ".yaml",
     ".yml", ".scala", ".cs", ".rb"}
)  # fmt: skip
OPENAPI_NAMES: Final = ("openapi.yaml", "openapi.yml", "openapi.json")


class EvolutionError(Exception):
    """Arquivo ilegível."""


@dataclass(slots=True)
class Report:
    debt: list[dict[str, Any]] = field(default_factory=list)
    deprecations: list[dict[str, Any]] = field(default_factory=list)
    untracked_markers: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _load(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvolutionError(f"{path}: JSON inválido ({exc})") from exc


def _date(value: Any, where: str, errors: list[str]) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        errors.append(f"{where}: data inválida {value!r} (use AAAA-MM-DD)")
        return None


def _walk(project: Path) -> list[Path]:
    out: list[Path] = []
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not (d.startswith(".") and d != ".github")]
        out += [Path(root) / f for f in files]
    return out


def _openapi_operations(project: Path) -> dict[str, dict[str, Any]]:
    """operationId -> {'deprecated': bool, 'sunset': str|None, 'file': str}. YAML lido por regex (stdlib):
    suficiente para os campos de primeiro nível da operação."""
    ops: dict[str, dict[str, Any]] = {}
    for path in _walk(project):
        if path.name not in OPENAPI_NAMES:
            continue
        rel = path.relative_to(project).as_posix()
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".json":
            try:
                doc = json.loads(text)
            except json.JSONDecodeError:
                continue
            for item in doc.get("paths", {}).values():
                for op in item.values() if isinstance(item, dict) else []:
                    if isinstance(op, dict) and "operationId" in op:
                        ops[op["operationId"]] = {
                            "deprecated": bool(op.get("deprecated")), "sunset": op.get("x-sunset"), "file": rel
                        }  # fmt: skip
            continue
        # YAML: blocos de operação delimitados pela indentação do método HTTP
        for m in re.finditer(r"^(\s+)(get|put|post|delete|patch|head|options):\s*$", text, re.M):
            indent = len(m.group(1))
            block_lines = []
            for line in text[m.end() :].splitlines()[1:]:
                if line.strip() and len(line) - len(line.lstrip()) <= indent:
                    break
                block_lines.append(line)
            block = "\n".join(block_lines)
            op_id = re.search(r"^\s+operationId:\s*['\"]?([\w.-]+)", block, re.M)
            if not op_id:
                continue
            dep = re.search(r"^\s+deprecated:\s*true\s*$", block, re.M)
            sunset = re.search(r"^\s+x-sunset:\s*['\"]?([0-9-]+)", block, re.M)
            ops[op_id.group(1)] = {
                "deprecated": bool(dep),
                "sunset": sunset.group(1) if sunset else None,
                "file": rel,
            }
    return ops


def analyze(project: Path, today: date) -> Report:
    report = Report()

    debt = _load(project / DEBT_FILE) or {"version": 1, "items": []}
    debt_ids: dict[str, str] = {}
    for i, item in enumerate(debt.get("items", [])):
        did = item.get("id")
        where = f"debt.items[{i}]"
        if not isinstance(did, str) or not DEBT_ID_RE.fullmatch(did):
            report.errors.append(f"{where}: id {did!r} inválido (DEBT-001)")
            continue
        if did in debt_ids:
            report.errors.append(f"{did}: ID duplicado")
            continue
        if item.get("kind") not in DEBT_KINDS:
            report.errors.append(f"{did}: kind deve ser um de {', '.join(sorted(DEBT_KINDS))}")
        for k in ("interest", "principal"):
            if not isinstance(item.get(k), int) or not 1 <= item[k] <= 5:
                report.errors.append(f"{did}: {k} deve ser inteiro de 1 a 5")
        status = item.get("status", "open")
        if status not in {"open", "planned", "paid"}:
            report.errors.append(f"{did}: status deve ser open, planned ou paid")
        if not item.get("title") or not item.get("owner"):
            report.errors.append(f"{did}: title e owner são obrigatórios")
        if item.get("created"):
            _date(item["created"], did, report.errors)
        debt_ids[did] = status
        score = item["interest"] / item["principal"] if isinstance(item.get("interest"), int) and isinstance(
            item.get("principal"), int
        ) and item["principal"] else 0  # fmt: skip
        report.debt.append({**item, "status": status, "score": round(score, 2), "markers": []})

    by_id = {d["id"]: d for d in report.debt}
    for path in _walk(project):
        if path.suffix not in CODE_SUFFIXES or path.stat().st_size > 2_000_000:
            continue
        rel = path.relative_to(project).as_posix()
        if rel.startswith((".github/squad/", "docs/")):
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(lines, 1):
            for m in MARKER_RE.finditer(line):
                ref = m.group(2)
                if ref is None:
                    report.untracked_markers += 1
                elif ref not in by_id:
                    report.errors.append(f"{rel}:{n}: {m.group(0)} cita {ref}, que não existe em {DEBT_FILE}")
                elif by_id[ref]["status"] == "paid":
                    report.errors.append(f"{rel}:{n}: {ref} está pago, mas o marcador continua no código")
                else:
                    by_id[ref]["markers"].append(f"{rel}:{n}")
    if report.untracked_markers:
        report.warnings.append(
            f"{report.untracked_markers} marcador(es) TODO/FIXME/HACK sem ID de dívida: registre ou resolva."
        )
    report.debt.sort(key=lambda d: (d["status"] == "paid", -d["score"], d["id"]))

    deps = _load(project / DEP_FILE) or {"version": 1, "items": []}
    ops = _openapi_operations(project)
    registered_ops: set[str] = set()
    seen: set[str] = set()
    for i, item in enumerate(deps.get("items", [])):
        did = item.get("id")
        where = f"deprecations.items[{i}]"
        if not isinstance(did, str) or not DEP_ID_RE.fullmatch(did) or did in seen:
            report.errors.append(f"{where}: id {did!r} inválido ou duplicado (DEP-001)")
            continue
        seen.add(did)
        if item.get("kind") not in DEP_KINDS:
            report.errors.append(f"{did}: kind deve ser um de {', '.join(sorted(DEP_KINDS))}")
        for k in ("what", "owner", "replacement"):
            if not item.get(k):
                report.errors.append(
                    f"{did}: {k} é obrigatório (sem substituto, escreva 'nenhum' e justifique no ADR)"
                )
        dep_on = _date(item.get("deprecated_on"), f"{did}.deprecated_on", report.errors)
        sunset = _date(item.get("sunset_on"), f"{did}.sunset_on", report.errors)
        status = item.get("status")
        if status not in {"announced", "deprecated", "removed"}:
            report.errors.append(f"{did}: status deve ser announced, deprecated ou removed")
        if dep_on and sunset and sunset < dep_on:
            report.errors.append(f"{did}: sunset_on antes de deprecated_on")
        days_left = (sunset - today).days if sunset else None
        if sunset and status != "removed" and days_left is not None and days_left < 0:
            report.errors.append(
                f"{did}: sunset vencido em {sunset.isoformat()} e status {status}: remova ou adie (nova data + ADR)"
            )
        elif days_left is not None and status != "removed" and days_left <= 30:
            report.warnings.append(
                f"{did}: sunset em {days_left} dia(s); confirme tráfego zero antes da remoção"
            )
        for op_id in item.get("operation_ids", []):
            registered_ops.add(op_id)
            op = ops.get(op_id)
            if status == "removed":
                if op:
                    report.errors.append(f"{did}: status removed, mas {op_id} ainda está em {op['file']}")
                continue
            if op is None:
                report.errors.append(f"{did}: operationId {op_id} não encontrado em nenhum openapi.*")
            elif not op["deprecated"] or op["sunset"] != (sunset.isoformat() if sunset else None):
                report.errors.append(
                    f"{did}: {op_id} em {op['file']} precisa de `deprecated: true` e `x-sunset: {item.get('sunset_on')}`"
                )
        report.deprecations.append({**item, "days_left": days_left})
    for op_id, op in sorted(ops.items()):
        if op["deprecated"] and op_id not in registered_ops:
            report.errors.append(f"{op['file']}: {op_id} está deprecated sem registro em {DEP_FILE}")
    report.deprecations.sort(key=lambda d: (d.get("status") == "removed", d.get("sunset_on") or ""))
    return report


def render_markdown(report: Report) -> str:
    lines = [
        MARKER,
        "# Evolução: dívida técnica e descontinuações",
        "",
        "## Dívida técnica (prioridade = juros / principal)",
        "",
    ]
    open_debt = [d for d in report.debt if d["status"] != "paid"]
    if open_debt:
        lines += [
            "| ID | Prioridade | Juros | Principal | Tipo | Título | Dono | Status | Marcadores |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for d in open_debt:
            issue = f" (#{d['issue']})" if d.get("issue") else ""
            title = str(d.get("title", "")).replace("|", "\\|")
            lines.append(
                f"| {d['id']}{issue} | {d['score']:g} | {d.get('interest')} | {d.get('principal')} | {d.get('kind')} "
                f"| {title} | {d.get('owner')} | {d['status']} | {len(d['markers'])} |"
            )
    else:
        lines.append("Nenhuma dívida registrada em aberto.")
    if report.untracked_markers:
        lines += ["", f"Marcadores TODO/FIXME/HACK sem ID: **{report.untracked_markers}**."]
    lines += ["", "## Descontinuações", ""]
    active = [d for d in report.deprecations if d.get("status") != "removed"]
    if active:
        lines += [
            "| ID | O quê | Substituto | Descontinuado em | Sunset | Faltam | Status | Dono |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for d in active:
            left = f"{d['days_left']} d" if d.get("days_left") is not None else "—"
            lines.append(
                f"| {d.get('id')} | {d.get('what')} | {d.get('replacement')} | {d.get('deprecated_on')} "
                f"| {d.get('sunset_on')} | {left} | {d.get('status')} | {d.get('owner')} |"
            )
    else:
        lines.append("Nenhuma descontinuação em andamento.")
    if report.warnings:
        lines += ["", "## Avisos", *[f"- {w}" for w in report.warnings]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dir", type=Path, default=Path.cwd())
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    project = args.dir.resolve()
    try:
        report = analyze(project, args.today)
    except EvolutionError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2, default=str))
        return 1 if report.errors else 0
    if args.write:
        out = project / OUT_FILE
        if out.exists() and MARKER not in out.read_text(encoding="utf-8"):
            print(f"{OUT_FILE} sem marcador: mantido", file=sys.stderr)
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(render_markdown(report), encoding="utf-8")
            print(f"gravado: {OUT_FILE}")
    gha = os.environ.get("GITHUB_ACTIONS") == "true"
    for w in report.warnings:
        print(f"::warning::{w}" if gha else f"aviso: {w}")
    for e in report.errors:
        print(f"::error::{e}" if gha else f"erro: {e}")
    print(
        f"evolução: {sum(d['status'] != 'paid' for d in report.debt)} dívida(s) aberta(s), "
        f"{sum(d.get('status') != 'removed' for d in report.deprecations)} descontinuação(ões) ativa(s); "
        f"{len(report.errors)} erro(s)"
    )
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
