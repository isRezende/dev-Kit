#!/usr/bin/env python3
"""PostToolUse(Edit|Write|MultiEdit): formata/linta o arquivo editado, por extensão.

Agnóstico de stack: cada linguagem tem uma cadeia de ferramentas; só roda o que estiver
instalado (binário local do projeto tem prioridade: node_modules/.bin, .venv/bin).
Lint de arquivo único só onde faz sentido (ruff, biome); análises que precisam do
módulo inteiro (clippy, go vet, SpotBugs, tsc) ficam no build/CI.

Erros remanescentes voltam ao Claude (exit 2). Desligue com CLAUDE_HOOK_LINT_FEEDBACK=0.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _hooklib import HookInputError, allow, block, internal_error, read_input

HOOK_NAME = "format_lint"
TIMEOUT_S: Final = 45
MAX_REPORT_CHARS: Final = 4000
FILE = "{file}"


@dataclass(frozen=True, slots=True)
class Tool:
    """Uma ferramenta: `fix` reescreve o arquivo; `check` reporta o que sobrou (rc != 0)."""

    binary: str
    fix: Sequence[str] = ()
    check: Sequence[str] = ()


@dataclass(frozen=True, slots=True)
class Chain:
    """Primeira ferramenta disponível vence (ex.: biome, senão prettier)."""

    alternatives: Sequence[Tool] = field(default_factory=tuple)


_RUFF = Chain((Tool("ruff", fix=("format", "--quiet", FILE)),))
_RUFF_LINT = Chain(
    (
        Tool(
            "ruff",
            fix=("check", "--fix", "--quiet", FILE),
            check=("check", "--output-format=concise", "--quiet", FILE),
        ),
    )
)
_GO = Chain((Tool("goimports", fix=("-w", FILE)), Tool("gofmt", fix=("-w", FILE))))
_RUST = Chain((Tool("rustfmt", fix=(FILE,)),))  # edition vem do rustfmt.toml do projeto
_WEB = Chain(
    (
        Tool(
            "biome",
            fix=("check", "--write", FILE),
            check=("check", "--reporter=summary", "--colors=off", FILE),
        ),
        Tool("prettier", fix=("--write", "--log-level", "warn", FILE)),
    )
)
_JAVA = Chain((Tool("google-java-format", fix=("--replace", FILE)),))
_KOTLIN = Chain((Tool("ktlint", fix=("--format", FILE), check=(FILE,)),))
_TF = Chain((Tool("terraform", fix=("fmt", FILE)),))
_SHELL = Chain((Tool("shellcheck", check=("-f", "gcc", FILE)),))

REGISTRY: Final[dict[str, tuple[Chain, ...]]] = {
    ".py": (_RUFF, _RUFF_LINT),
    ".pyi": (_RUFF, _RUFF_LINT),
    ".go": (_GO,),
    ".rs": (_RUST,),
    ".ts": (_WEB,),
    ".tsx": (_WEB,),
    ".js": (_WEB,),
    ".jsx": (_WEB,),
    ".mjs": (_WEB,),
    ".cjs": (_WEB,),
    ".java": (_JAVA,),
    ".kt": (_KOTLIN,),
    ".kts": (_KOTLIN,),
    ".tf": (_TF,),
    ".sh": (_SHELL,),
}


def resolve_binary(name: str, project_dir: Path) -> str | None:
    for local in (project_dir / "node_modules" / ".bin" / name, project_dir / ".venv" / "bin" / name):
        if local.is_file() and os.access(local, os.X_OK):
            return str(local)
    return shutil.which(name)


def _run(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT_S, check=False)
    except (subprocess.TimeoutExpired, OSError) as exc:
        print(f"[{HOOK_NAME}] {argv[0]} falhou: {exc}", file=sys.stderr)
        return None


def _argv(binary: str, template: Sequence[str], path: Path) -> list[str]:
    return [binary, *(str(path) if part == FILE else part for part in template)]


def process(path: Path, project_dir: Path) -> list[str]:
    """Aplica as cadeias da extensão e devolve relatórios de problemas remanescentes."""
    reports: list[str] = []
    for chain in REGISTRY.get(path.suffix.lower(), ()):
        for tool in chain.alternatives:
            binary = resolve_binary(tool.binary, project_dir)
            if binary is None:
                continue
            if tool.fix:
                _run(_argv(binary, tool.fix, path), project_dir)
            if tool.check:
                result = _run(_argv(binary, tool.check, path), project_dir)
                output = (result.stdout or result.stderr).strip() if result else ""
                if result and result.returncode != 0 and output:
                    reports.append(f"{tool.binary}:\n{output}")
            break  # primeira alternativa disponível vence
    return reports


def main() -> None:
    try:
        hook_input = read_input()
    except HookInputError as exc:
        internal_error(HOOK_NAME, exc)
    file_path = hook_input.file_path
    if not file_path:
        allow()
    project_dir = Path(os.environ.get("CLAUDE_PROJECT_DIR") or hook_input.cwd)
    path = Path(file_path)
    if not path.is_absolute():
        path = Path(hook_input.cwd) / path
    if path.suffix.lower() not in REGISTRY or not path.is_file():
        allow()
    reports = process(path, project_dir)
    if reports and os.environ.get("CLAUDE_HOOK_LINT_FEEDBACK", "1") != "0":
        joined = "\n\n".join(reports)[:MAX_REPORT_CHARS]
        block(f"[{HOOK_NAME}] Problemas restantes em {file_path}:\n{joined}")
    allow()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        internal_error(HOOK_NAME, exc)
