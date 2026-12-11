"""Utilitários compartilhados pelos hooks do Claude Code.

Contrato (https://code.claude.com/docs/en/hooks):
  * O payload chega em JSON via stdin.
  * exit 0  -> segue; stdout JSON é interpretado (ex.: permissionDecision).
  * exit 2  -> bloqueio; stderr é devolvido ao Claude como motivo.
  * outros  -> erro não bloqueante.

Política de falha: um hook com bug NUNCA deve travar a sessão. Erros internos
são registrados em stderr e o hook sai com 1 (não bloqueante), exceto quando a
variável CLAUDE_HOOKS_FAIL_CLOSED=1 está definida (então sai com 2).
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from typing import Any, Final, NoReturn

EXIT_OK: Final = 0
EXIT_NON_BLOCKING: Final = 1
EXIT_BLOCK: Final = 2

MAX_STDIN_BYTES: Final = 5 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class HookInput:
    event: str
    tool_name: str
    tool_input: dict[str, Any]
    cwd: str
    raw: dict[str, Any]

    @property
    def file_path(self) -> str | None:
        value = self.tool_input.get("file_path") or self.tool_input.get("notebook_path")
        return value if isinstance(value, str) and value else None

    @property
    def command(self) -> str | None:
        value = self.tool_input.get("command")
        return value if isinstance(value, str) and value else None


class HookInputError(ValueError):
    """Payload ausente ou malformado."""


def read_input(stream: Any = None) -> HookInput:
    src = stream if stream is not None else sys.stdin
    data = src.read(MAX_STDIN_BYTES + 1)
    if len(data) > MAX_STDIN_BYTES:
        raise HookInputError("payload excede o limite de 5 MiB")
    if not data.strip():
        raise HookInputError("payload vazio")
    try:
        payload = json.loads(data)
    except json.JSONDecodeError as exc:
        raise HookInputError(f"JSON inválido: {exc}") from exc
    if not isinstance(payload, dict):
        raise HookInputError("payload não é um objeto JSON")
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    return HookInput(
        event=str(payload.get("hook_event_name", "")),
        tool_name=str(payload.get("tool_name", "")),
        tool_input=tool_input,
        cwd=str(payload.get("cwd") or os.getcwd()),
        raw=payload,
    )


def block(reason: str) -> NoReturn:
    print(reason, file=sys.stderr)
    sys.exit(EXIT_BLOCK)


def ask(reason: str, event: str = "PreToolUse") -> NoReturn:
    """Força confirmação humana mesmo que exista regra de allow."""
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": event,
                "permissionDecision": "ask",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )
    sys.exit(EXIT_OK)


def allow() -> NoReturn:
    sys.exit(EXIT_OK)


def internal_error(hook: str, exc: BaseException) -> NoReturn:
    print(f"[{hook}] erro interno no hook: {type(exc).__name__}: {exc}", file=sys.stderr)
    fail_closed = os.environ.get("CLAUDE_HOOKS_FAIL_CLOSED", "0") == "1"
    sys.exit(EXIT_BLOCK if fail_closed else EXIT_NON_BLOCKING)
