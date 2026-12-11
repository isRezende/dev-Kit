#!/usr/bin/env python3
# managed-by: dev-squad (setup-github)
"""Renderiza o resultado estruturado do squad-review em Markdown e define o status do check.

Exit 0: aprovado. Exit 1: mudanças necessárias, achado bloqueante, check falho ou resultado ausente.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

MARKER = "<!-- dev-squad:squad-review -->"
SEVERITY = {"blocking": ("Bloqueante", 0), "important": ("Importante", 1), "suggestion": ("Sugestão", 2)}
VERDICT = {
    "approved": "Aprovado",
    "approved_with_notes": "Aprovado com ressalvas",
    "changes_requested": "Mudanças necessárias",
}


def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def load(path: Path) -> dict[str, Any] | None:
    raw = path.read_text(encoding="utf-8").strip() if path.is_file() else ""
    if not raw:
        return None
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("verdict") not in VERDICT:
        raise ValueError("resultado fora do schema: campo 'verdict' inválido")
    return data


def render(result: dict[str, Any]) -> tuple[str, bool]:
    findings = sorted(result.get("findings", []), key=lambda f: SEVERITY.get(f.get("severity"), ("", 9))[1])
    checks = result.get("checks", [])
    blocking = any(f.get("severity") == "blocking" for f in findings)
    failed_checks = [c for c in checks if c.get("status") == "fail"]
    failed = result["verdict"] == "changes_requested" or blocking or bool(failed_checks)

    lines = [MARKER, f"## squad-review: {VERDICT[result['verdict']]}", "", _cell(result.get("summary", ""))]
    if checks:
        lines += ["", "| Check | Status |", "|---|---|"]
        icon = {"pass": "✅", "fail": "❌", "skipped": "⏭️"}
        lines += [
            f"| {_cell(c['name'])} | {icon.get(c['status'], c['status'])} {_cell(c.get('detail', ''))} |"
            for c in checks
        ]
    if findings:
        lines += ["", "| Severidade | Papel | Local | Problema | Correção |", "|---|---|---|---|---|"]
        for f in findings:
            where = f"`{_cell(f['file'])}" + (f":{f['line']}`" if f.get("line") else "`")
            lines.append(
                f"| {SEVERITY.get(f['severity'], (f['severity'],))[0]} | {_cell(', '.join(f['roles']))} "
                f"| {where} | {_cell(f['title'])} | {_cell(f['fix'])} |"
            )
    else:
        lines += ["", "Nenhum achado."]
    lines += [
        "",
        "<sub>Gerado pelo dev-squad. Para corrigir, comente `@claude corrija os bloqueantes`.</sub>",
    ]
    return "\n".join(lines) + "\n", failed


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("uso: render_review.py <resultado.json>", file=sys.stderr)
        return 2
    try:
        result = load(Path(argv[1]))
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"{MARKER}\n## squad-review: erro\n\nResultado inválido: {exc}")
        return 1
    if result is None:
        print(
            f"{MARKER}\n## squad-review: sem resultado\n\nA revisão não produziu saída estruturada (veja o log do job)."
        )
        return 1
    body, failed = render(result)
    print(body, end="")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
