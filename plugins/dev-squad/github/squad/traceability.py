#!/usr/bin/env python3
# managed-by: dev-squad (setup-github)
"""Rastreabilidade requisito -> tarefa/issue -> evidência (teste, SLO, carga, verificação manual).

Uso:
  traceability.py [--dir .] --check        valida; exit 1 se houver erro (é o check "traceability" do PR)
  traceability.py [--dir .] --write        valida e grava docs/plan/traceability.md
  traceability.py [--dir .] --json         relatório em JSON

Fontes (só stdlib, sem rede):
  docs/product/requirements.json   requisitos com ID (RF-001 funcional, RNF-001 não funcional)
  docs/plan/backlog.json           tarefas com "requirements": ["RF-001"]
  docs/plan/github-map.json        tarefa -> issue (opcional)
  arquivos de teste                qualquer menção ao ID (nome do teste, comentário, tag)
  docs/ops/slos.json, docs/quality/load.json   evidência de RNF (verified_by.slo / verified_by.load)

Schema de requirements.json:
{
  "version": 1,
  "enforce_tests": false,          # true: requisito "must" sem evidência é erro (ligue antes do release)
  "requirements": [
    {"id": "RF-001", "type": "functional", "priority": "must", "title": "...", "acceptance": ["Dado ..."]},
    {"id": "RNF-001", "type": "nonfunctional", "priority": "must", "title": "p99 do webhook < 250 ms",
     "verified_by": {"slo": "latencia-webhook"}},
    {"id": "RNF-002", "type": "nonfunctional", "priority": "should", "title": "...",
     "verified_by": {"load": "go-services-conciliador"}},
    {"id": "RNF-003", "type": "nonfunctional", "priority": "must", "title": "...",
     "verified_by": {"manual": "docs/security/pentest-2027-01.md"}}
  ]
}

Sempre erro: JSON inválido, ID duplicado ou fora do formato, tarefa/teste citando ID inexistente,
requisito "must" sem tarefa no backlog, verified_by apontando para SLO/serviço inexistente.
Com enforce_tests: requisito "must" sem evidência (teste, SLO, carga ou arquivo manual existente).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

MARKER: Final = "managed-by: dev-squad"
REQ_FILE: Final = Path("docs/product/requirements.json")
BACKLOG_FILE: Final = Path("docs/plan/backlog.json")
MAP_FILE: Final = Path("docs/plan/github-map.json")
SLO_FILE: Final = Path("docs/ops/slos.json")
LOAD_FILE: Final = Path("docs/quality/load.json")
OUT_FILE: Final = Path("docs/plan/traceability.md")
ID_RE: Final = re.compile(r"^(RF|RNF)-\d{3,4}$")
REF_RE: Final = re.compile(r"(?<![A-Za-z0-9])(RF|RNF)[-_](\d{3,4})(?![0-9])", re.IGNORECASE)
TYPES: Final = {"RF": "functional", "RNF": "nonfunctional"}
PRIORITIES: Final = ("must", "should", "could")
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
TEST_FILE_RE: Final = re.compile(
    r"(^test_.*\.py$|.*_test\.py$|.*_test\.go$|.*\.(test|spec)\.[cm]?[jt]sx?$|.*(Test|Tests|IT)\.(java|kt)$|.*\.rs$)"
)
TEST_DIR_PARTS: Final = frozenset({"tests", "test", "__tests__", "e2e"})
MAX_FILE_BYTES: Final = 2_000_000


class TraceError(Exception):
    """Arquivo de entrada ilegível; aborta antes de validar."""


@dataclass(slots=True)
class Row:
    id: str
    type: str
    priority: str
    title: str
    tasks: list[str] = field(default_factory=list)
    issues: dict[str, int] = field(default_factory=dict)
    tests: list[str] = field(default_factory=list)
    other: list[str] = field(default_factory=list)
    status: str = ""


@dataclass(slots=True)
class Report:
    rows: list[Row] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    enforce_tests: bool = False


def _load(path: Path, *, required: bool) -> Any:
    if not path.is_file():
        if required:
            raise TraceError(f"{path} não encontrado")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TraceError(f"{path}: JSON inválido ({exc})") from exc


def normalize(ref: re.Match[str]) -> str:
    return f"{ref.group(1).upper()}-{ref.group(2)}"


def is_test_file(rel: Path) -> bool:
    if (
        rel.suffix == ".rs"
    ):  # Rust: testes de integração em tests/ ou módulos com #[cfg(test)] (checado no conteúdo)
        return True
    return bool(TEST_FILE_RE.match(rel.name)) or any(p in TEST_DIR_PARTS for p in rel.parts[:-1])


def scan_tests(project: Path) -> dict[str, list[str]]:
    """ID -> ['caminho:linha', ...] para menções em arquivos de teste."""
    found: dict[str, list[str]] = {}
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for name in files:
            path = Path(root) / name
            rel = path.relative_to(project)
            if not is_test_file(rel) or path.stat().st_size > MAX_FILE_BYTES:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if rel.suffix == ".rs" and "tests" not in rel.parts and "#[test]" not in text:
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                for ref in REF_RE.finditer(line):
                    found.setdefault(normalize(ref), []).append(f"{rel.as_posix()}:{lineno}")
    return found


def analyze(project: Path) -> Report:
    report = Report()
    data = _load(project / REQ_FILE, required=True)
    if (
        not isinstance(data, dict)
        or data.get("version") != 1
        or not isinstance(data.get("requirements"), list)
    ):
        raise TraceError(f"{REQ_FILE}: esperado objeto com version 1 e lista requirements")
    report.enforce_tests = bool(data.get("enforce_tests", False))

    slo_names: set[str] = set()
    slos = _load(project / SLO_FILE, required=False) or {}
    for svc in slos.get("services", []):
        slo_names |= {s.get("name") for s in svc.get("slos", [])}
    load = _load(project / LOAD_FILE, required=False) or {}
    load_slugs = {s.get("slug") for s in load.get("services", [])}

    rows: dict[str, Row] = {}
    for i, raw in enumerate(data["requirements"]):
        rid = raw.get("id") if isinstance(raw, dict) else None
        where = f"requirements[{i}]"
        if not isinstance(rid, str) or not ID_RE.fullmatch(rid):
            report.errors.append(f"{where}: id {rid!r} inválido (RF-001 ou RNF-001)")
            continue
        if rid in rows:
            report.errors.append(f"{rid}: ID duplicado")
            continue
        rtype, prio = raw.get("type"), raw.get("priority")
        if rtype != TYPES[rid.split("-")[0]]:
            report.errors.append(
                f"{rid}: type deve ser {TYPES[rid.split('-')[0]]!r} para o prefixo {rid.split('-')[0]}"
            )
        if prio not in PRIORITIES:
            report.errors.append(f"{rid}: priority deve ser must, should ou could")
        if not raw.get("title"):
            report.errors.append(f"{rid}: title obrigatório")
        if rtype == "functional" and not raw.get("acceptance"):
            report.errors.append(f"{rid}: requisito funcional precisa de critérios de aceite")
        row = Row(rid, str(rtype), str(prio), str(raw.get("title", "")))
        for kind, target in (raw.get("verified_by") or {}).items():
            if kind == "slo":
                if target not in slo_names:
                    report.errors.append(f"{rid}: verified_by.slo {target!r} não existe em {SLO_FILE}")
                else:
                    row.other.append(f"SLO `{target}`")
            elif kind == "load":
                if target not in load_slugs:
                    report.errors.append(f"{rid}: verified_by.load {target!r} não existe em {LOAD_FILE}")
                else:
                    row.other.append(f"carga `{target}`")
            elif kind == "manual":
                if (project / str(target)).is_file():
                    row.other.append(f"manual `{target}`")
                elif report.enforce_tests:
                    report.errors.append(f"{rid}: evidência manual {target!r} não existe")
                else:
                    report.warnings.append(f"{rid}: evidência manual {target!r} ainda não existe")
            else:
                report.errors.append(f"{rid}: verified_by.{kind} desconhecido (use slo, load ou manual)")
        rows[rid] = row

    backlog = _load(project / BACKLOG_FILE, required=False) or {}
    mapping = (_load(project / MAP_FILE, required=False) or {}).get("issues", {})
    for m in backlog.get("milestones", []):
        for e in m.get("epics", []):
            for t in e.get("tasks", []):
                for rid in t.get("requirements", []):
                    if rid not in rows:
                        report.errors.append(
                            f"tarefa {t.get('key')}: cita {rid}, que não existe em {REQ_FILE}"
                        )
                        continue
                    rows[rid].tasks.append(str(t.get("key")))
                    if t.get("key") in mapping:
                        rows[rid].issues[str(t["key"])] = int(mapping[t["key"]]["number"])

    for rid, places in sorted(scan_tests(project).items()):
        if rid not in rows:
            report.errors.append(f"{places[0]}: teste cita {rid}, que não existe em {REQ_FILE}")
            continue
        rows[rid].tests.extend(places)

    for row in rows.values():
        evidence = bool(row.tests or row.other)
        if row.priority == "must" and not row.tasks and backlog:
            report.errors.append(f"{row.id}: requisito must sem tarefa no backlog")
        if evidence:
            row.status = "coberto"
        elif row.priority == "must" and report.enforce_tests:
            row.status = "sem evidência"
            report.errors.append(
                f"{row.id}: requisito must sem teste/SLO/carga/evidência (enforce_tests ligado)"
            )
        else:
            row.status = "pendente"
            if row.priority == "must":
                report.warnings.append(f"{row.id}: ainda sem evidência (vira erro com enforce_tests)")
    report.rows = sorted(rows.values(), key=lambda r: (r.id.split("-")[0] != "RF", r.id))
    return report


def render_markdown(report: Report) -> str:
    icon = {"coberto": "✅", "pendente": "⏳", "sem evidência": "❌"}
    lines = [
        f"<!-- {MARKER} (traceability.py): gerado; não edite à mão. -->",
        "# Rastreabilidade de requisitos",
        "",
        f"Gate de evidência para requisitos *must*: **{'ligado' if report.enforce_tests else 'desligado'}** "
        "(`enforce_tests` em `docs/product/requirements.json`).",
        "",
        "| Requisito | Prioridade | Título | Tarefas | Evidência | Status |",
        "|---|---|---|---|---|---|",
    ]
    for r in report.rows:
        tasks = ", ".join(f"{t} (#{r.issues[t]})" if t in r.issues else t for t in r.tasks) or "—"
        tests = [f"`{t}`" for t in r.tests[:3]] + ([f"+{len(r.tests) - 3}"] if len(r.tests) > 3 else [])
        evidence = ", ".join(tests + r.other) or "—"
        title = r.title.replace("|", "\\|")
        lines.append(
            f"| {r.id} | {r.priority} | {title} | {tasks} | {evidence} | {icon.get(r.status, '')} {r.status} |"
        )
    total = len(report.rows)
    covered = sum(r.status == "coberto" for r in report.rows)
    lines += ["", f"Cobertos: {covered}/{total}."]
    if report.warnings:
        lines += ["", "## Avisos", *[f"- {w}" for w in report.warnings]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dir", type=Path, default=Path.cwd())
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    project = args.dir.resolve()
    try:
        report = analyze(project)
    except TraceError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
        return 1 if report.errors else 0
    if args.write:
        out = project / OUT_FILE
        current = out.read_text(encoding="utf-8") if out.exists() else None
        if current is not None and MARKER not in current:
            print(f"{OUT_FILE} sem marcador: mantido", file=sys.stderr)
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(render_markdown(report), encoding="utf-8")
            print(f"gravado: {OUT_FILE}")
    for w in report.warnings:
        print(f"aviso: {w}")
    for e in report.errors:
        print(f"::error::{e}" if os.environ.get("GITHUB_ACTIONS") == "true" else f"erro: {e}")
    covered = sum(r.status == "coberto" for r in report.rows)
    print(
        f"rastreabilidade: {covered}/{len(report.rows)} requisito(s) com evidência; {len(report.errors)} erro(s)"
    )
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
