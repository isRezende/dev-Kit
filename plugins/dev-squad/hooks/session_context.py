#!/usr/bin/env python3
"""SessionStart: injeta no contexto a stack ativa do projeto (ou orienta o kickoff).

Lê `.claude/stack.json`, gerado por scripts/bootstrap_stack.py. Saída em texto puro
no stdout é adicionada ao contexto da sessão. Nunca bloqueia.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Final

HOOK_NAME = "session_context"
SOURCE_EXTS: Final = frozenset({".py", ".go", ".rs", ".ts", ".tsx", ".js", ".java", ".kt", ".cs", ".rb"})
SCAN_LIMIT: Final = 2000


def _project_dir() -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        return Path(payload.get("cwd") or os.getcwd())
    except (json.JSONDecodeError, OSError):
        return Path.cwd()


def _has_source(root: Path) -> bool:
    skip = {".git", "node_modules", ".venv", "target", "build", "dist", "vendor"}
    for count, path in enumerate(root.rglob("*")):
        if count > SCAN_LIMIT:
            return True
        if any(part in skip for part in path.parts):
            continue
        if path.suffix in SOURCE_EXTS:
            return True
    return False


def render(state: dict[str, Any]) -> str:
    lines = ["[dev-squad] Stack(s) ativa(s) neste projeto:"]
    for stack in state.get("stacks", []):
        where = stack.get("path") or "."
        lines.append(f"- {stack['name']} em `{where}`")
        for key in ("build", "test", "lint", "audit"):
            cmd = stack.get("commands", {}).get(key)
            if cmd:
                lines.append(f"    {key}: `{cmd}`")
    if state.get("adr"):
        lines.append(f"Decisão de stack: {state['adr']} — não troque de stack/framework sem um novo ADR.")
    lines.append(
        "Use os agentes do dev-squad por papel; antes de concluir uma entrega rode /dev-squad:squad-review."
    )
    return "\n".join(lines)


def main() -> int:
    root = _project_dir()
    state_file = root / ".claude" / "stack.json"
    if state_file.is_file():
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            print(f"[{HOOK_NAME}] .claude/stack.json ilegível: {exc}", file=sys.stderr)
            return 1
        print(render(state))
        return 0
    if not _has_source(root):
        print(
            "[dev-squad] Projeto sem stack definida. Para começar algo novo use /dev-squad:kickoff "
            "(intake → /dev-squad:stack-advisor → ADR → bootstrap). Não escreva código de produto antes disso."
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"[{HOOK_NAME}] erro interno: {exc}", file=sys.stderr)
        sys.exit(1)
