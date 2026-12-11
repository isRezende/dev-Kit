#!/usr/bin/env python3
"""Migra uma instalação do kit v1 (claude-dev-env) para o dev-squad.

O v1 registrava hooks em ~/.claude/settings.json apontando para ~/.claude/hooks/*.py e
importava padrões específicos de Java/Python no CLAUDE.md global. No v2 os hooks vêm do
plugin e os padrões são agnósticos, então:
  * remove do settings.json os hooks do v1 (mantém hooks de terceiros);
  * comenta a linha `@engineering-standards.md` do CLAUDE.md global.
Os arquivos antigos ficam no disco (o install.sh já fez backup). Idempotente.

Uso: migrate_v1.py <claude_home> [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Final

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "dev-squad" / "scripts"))

from merge_settings import atomic_write

V1_HOOKS: Final = ("guard_bash.py", "protect_files.py", "secret_scan.py", "format_lint.py")
V1_IMPORT: Final = "@engineering-standards.md"


def _is_v1(command: str) -> bool:
    return "/.claude/hooks/" in command and any(name in command for name in V1_HOOKS)


def strip_v1_hooks(settings: dict[str, Any]) -> tuple[dict[str, Any], int]:
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return settings, 0
    removed = 0
    new_hooks: dict[str, Any] = {}
    for event, groups in hooks.items():
        kept_groups = []
        for group in groups:
            handlers = group.get("hooks", [])
            kept = [h for h in handlers if not _is_v1(str(h.get("command", "")))]
            removed += len(handlers) - len(kept)
            if kept:
                kept_groups.append({**group, "hooks": kept})
        if kept_groups:
            new_hooks[event] = kept_groups
    out = {k: v for k, v in settings.items() if k != "hooks"}
    if new_hooks:
        out["hooks"] = new_hooks
    return out, removed


def comment_v1_import(text: str) -> tuple[str, bool]:
    lines = text.splitlines(keepends=True)
    changed = False
    for i, line in enumerate(lines):
        if line.strip() == V1_IMPORT:
            lines[i] = f"<!-- desativado pelo dev-squad (padrões agnósticos): {V1_IMPORT} -->\n"
            changed = True
    return "".join(lines), changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("claude_home", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    settings_file = args.claude_home / "settings.json"
    if settings_file.is_file():
        try:
            settings = json.loads(settings_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"erro: {settings_file} inválido: {exc}", file=sys.stderr)
            return 2
        new_settings, removed = strip_v1_hooks(settings)
        if removed:
            print(f"v1: {removed} hook(s) antigos removidos do settings.json (agora vêm do plugin)")
            if not args.dry_run:
                atomic_write(settings_file, json.dumps(new_settings, indent=2, ensure_ascii=False) + "\n")

    claude_md = args.claude_home / "CLAUDE.md"
    if claude_md.is_file():
        new_text, changed = comment_v1_import(claude_md.read_text(encoding="utf-8"))
        if changed:
            print("v1: import de engineering-standards.md desativado no CLAUDE.md global")
            if not args.dry_run:
                atomic_write(claude_md, new_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
