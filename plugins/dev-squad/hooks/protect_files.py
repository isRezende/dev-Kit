#!/usr/bin/env python3
"""PreToolUse(Edit|Write|MultiEdit|NotebookEdit): protege arquivos sensíveis.

* BLOCK: segredos, chaves, keystores, internals do .git.
* ASK:   arquivos de supply chain/CI e migrations já aplicadas.
"""

from __future__ import annotations

import fnmatch
import sys
from pathlib import Path, PurePath

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _hooklib import HookInputError, allow, ask, block, internal_error, read_input

HOOK_NAME = "protect_files"

SAFE_SUFFIXES: tuple[str, ...] = (".example", ".sample", ".template", ".dist", ".tpl")

BLOCK_NAME_GLOBS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.env",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "*.truststore",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "credentials",
    "credentials.json",
    "service-account*.json",
    ".netrc",
    ".pgpass",
    ".npmrc",
    ".pypirc",
    "secrets.y*ml",
    "secrets.json",
    "*.tfstate",
    "*.tfstate.*",
    "*.tfvars",
)

BLOCK_DIR_PARTS: frozenset[str] = frozenset({".git", ".ssh", ".gnupg", ".aws"})

ASK_PATH_GLOBS: tuple[str, ...] = (
    ".github/workflows/*",
    ".gitlab-ci.yml",
    "Jenkinsfile",
    ".circleci/*",
    "Dockerfile",
    "*.dockerfile",
    "docker-compose*.y*ml",
    "**/db/migration/V*__*.sql",  # Flyway: migration versionada é imutável
    "**/alembic/versions/*.py",  # Alembic
    "**/liquibase/**/changelog*",
    ".claude/settings.json",
    ".claude/hooks/*",
    "gradle/wrapper/*",
    ".mvn/wrapper/*",
)


def _is_safe_template(name: str) -> bool:
    return name.lower().endswith(SAFE_SUFFIXES)


def _match_any(path: PurePath, globs: tuple[str, ...]) -> bool:
    posix = path.as_posix()
    return any(
        fnmatch.fnmatch(posix, g) or fnmatch.fnmatch(posix, f"*/{g}") or fnmatch.fnmatch(path.name, g)
        for g in globs
    )


def classify(file_path: str, cwd: str) -> tuple[str, str] | None:
    """Retorna ("block"|"ask", motivo) ou None."""
    path = PurePath(file_path)
    try:
        rel = PurePath(Path(file_path).resolve().relative_to(Path(cwd).resolve()))
    except (ValueError, OSError):
        rel = path

    if BLOCK_DIR_PARTS.intersection(path.parts):
        return "block", f"escrita em diretório protegido ({path})"
    if not _is_safe_template(path.name) and _match_any(PurePath(path.name), BLOCK_NAME_GLOBS):
        return "block", (
            f"{path.name} é arquivo de segredo/credencial. Crie um '{path.name}.example' "
            "com placeholders e leia valores reais de variáveis de ambiente/secret manager."
        )
    if _match_any(rel, ASK_PATH_GLOBS):
        return "ask", f"{rel} afeta CI/CD, imagem, migração aplicada ou config do agente."
    return None


def main() -> None:
    try:
        hook_input = read_input()
    except HookInputError as exc:
        internal_error(HOOK_NAME, exc)
    file_path = hook_input.file_path
    if not file_path:
        allow()
    verdict = classify(file_path, hook_input.cwd)
    if verdict is None:
        allow()
    action, reason = verdict
    if action == "block":
        block(f"BLOQUEADO [{HOOK_NAME}] {reason}")
    ask(f"[{HOOK_NAME}] {reason}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        internal_error(HOOK_NAME, exc)
