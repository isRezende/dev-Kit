#!/usr/bin/env python3
"""Merge não destrutivo de settings.json do Claude Code.

Regras:
  * dicts: merge recursivo; valor escalar existente do usuário é PRESERVADO.
  * listas de strings (permissions.allow/ask/deny): união estável, sem duplicatas.
  * hooks.<Evento>: grupos novos são adicionados se o mesmo `command` ainda não existir.
O arquivo de destino é escrito de forma atômica.

Uso: merge_settings.py <base_existente> <overlay> [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any


def _hook_commands(groups: list[dict[str, Any]]) -> set[str]:
    return {h.get("command", "") for g in groups for h in g.get("hooks", []) if isinstance(h, dict)}


def merge_hooks(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    result = {k: list(v) for k, v in base.items()}
    for event, groups in overlay.items():
        existing = result.setdefault(event, [])
        known = _hook_commands(existing)
        for group in groups:
            cmds = {h.get("command", "") for h in group.get("hooks", [])}
            if not cmds & known:
                existing.append(group)
                known |= cmds
    return result


def merge(base: Any, overlay: Any, path: str = "") -> Any:
    if path == "hooks" and isinstance(base, dict) and isinstance(overlay, dict):
        return merge_hooks(base, overlay)
    if isinstance(base, dict) and isinstance(overlay, dict):
        out = dict(base)
        for key, value in overlay.items():
            child = f"{path}.{key}" if path else key
            out[key] = merge(base[key], value, child) if key in base else value
        return out
    if isinstance(base, list) and isinstance(overlay, list):
        out_list = list(base)
        for item in overlay:
            if item not in out_list:
                out_list.append(item)
        return out_list
    return base  # escalar: preferência do usuário vence


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"erro: {path} não é JSON válido ({exc}). Corrija antes de instalar.") from exc
    if not isinstance(data, dict):
        raise SystemExit(f"erro: {path} deve conter um objeto JSON.")
    return data


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("overlay", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    merged = merge(load_json(args.base), load_json(args.overlay))
    rendered = json.dumps(merged, indent=2, ensure_ascii=False) + "\n"
    if args.dry_run:
        sys.stdout.write(rendered)
    else:
        atomic_write(args.base, rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
