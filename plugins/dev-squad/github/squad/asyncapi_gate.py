#!/usr/bin/env python3
# managed-by: dev-squad (setup-github)
"""Gate de compatibilidade de eventos a partir de `asyncapi diff -t all -f json --no-error`.

O `asyncapi diff` classifica como "breaking" mudanças estruturais (ex.: endereço do canal), mas deixa
como "unclassified" alterações de schema do payload/headers (ex.: tipo de campo trocado). Para eventos,
essas são justamente as que quebram consumidores. Regra:
  - qualquer mudança "breaking"                                       -> falha
  - "unclassified" com action edit/remove dentro de payload ou headers -> falha, a menos que o PR tenha o
    label `contrato-revisado` (CONTRACT_REVIEWED=true), registrando que alguém conferiu a compatibilidade
  - adições (action add) e o resto                                     -> aviso no resumo

Uso: asyncapi_gate.py <diff.json>   (exit 0 ok, 1 incompatível, 2 entrada inválida)
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

SCHEMA_PARTS = ("/payload/", "/headers/", "/payload", "/headers")


def touches_schema(path: str) -> bool:
    return any(part in path for part in SCHEMA_PARTS)


def evaluate(diff: dict[str, Any], *, reviewed: bool) -> tuple[list[str], list[str]]:
    """Devolve (bloqueios, avisos)."""
    blocking: list[str] = []
    notes: list[str] = []
    seen: set[tuple[str, str]] = set()
    for change in diff.get("changes", []):
        ctype, action, path = change.get("type"), change.get("action"), str(change.get("path", ""))
        # a mesma mudança aparece repetida em cada referência resolvida (channel/operation/message): deduplica pelo fim do path
        key = (action or "", path.rsplit("/properties/", 1)[-1] + str(change.get("after")))
        line = f"{ctype}: {action} {path} ({change.get('before')!r} -> {change.get('after')!r})"
        if ctype == "breaking":
            blocking.append(line)
        elif ctype == "unclassified" and action in {"edit", "remove"} and touches_schema(path):
            if key in seen:
                continue
            seen.add(key)
            (notes if reviewed else blocking).append(line)
        else:
            notes.append(line)
    return blocking, notes


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        diff = json.loads(Path(argv[1]).read_text(encoding="utf-8") or "{}")
    except (OSError, json.JSONDecodeError) as exc:
        print(f"::error::saída do asyncapi diff ilegível: {exc}")
        return 2
    reviewed = os.environ.get("CONTRACT_REVIEWED") == "true"
    blocking, notes = evaluate(diff, reviewed=reviewed)
    for line in notes:
        print(f"::notice::{line}")
    for line in blocking:
        print(f"::error::{line}")
    if blocking:
        print(
            "Mudança incompatível (ou não classificada no schema do evento). Publique num canal novo (.v2) em paralelo, "
            "ou, se conferiu que todo consumidor aceita, aplique o label `contrato-revisado` no PR."
        )
        return 1
    print("ok: sem mudança incompatível nos eventos")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
