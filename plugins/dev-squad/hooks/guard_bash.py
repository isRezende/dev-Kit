#!/usr/bin/env python3
"""PreToolUse(Bash): bloqueia comandos destrutivos e exige confirmação para os sensíveis.

Complementa as regras `permissions.deny/ask` do settings.json: regras de
permissão casam por prefixo, este hook analisa o comando inteiro (pipes,
`&&`, subshells), que é onde os casos perigosos costumam se esconder.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _hooklib import HookInputError, allow, ask, block, internal_error, read_input

HOOK_NAME = "guard_bash"


class Action(Enum):
    BLOCK = "block"
    ASK = "ask"


@dataclass(frozen=True, slots=True)
class Rule:
    name: str
    pattern: re.Pattern[str]
    action: Action
    reason: str


def _r(expr: str) -> re.Pattern[str]:
    return re.compile(expr, re.IGNORECASE)


# Alvos "raiz" que nunca devem receber rm recursivo forçado.
_ROOTISH = r"(?:/|/\*|~|~/|~/\*|\$HOME/?|\$\{HOME\}/?|\*|\.|\./|\.\./?|/(?:etc|usr|var|home|opt|bin|lib|boot|root)/?)"

RULES: tuple[Rule, ...] = (
    Rule(
        "rm-rf-root",
        _r(
            rf"\brm\s+(?:-[a-z]*(?:rf|fr)[a-z]*|-[a-z]*r[a-z]*\s+-[a-z]*f[a-z]*|-[a-z]*f[a-z]*\s+-[a-z]*r[a-z]*|--recursive\s+--force|--force\s+--recursive)\s+(?:--\s+)?{_ROOTISH}(?=\s|$|;|&|\|)"
        ),
        Action.BLOCK,
        "rm recursivo forçado em diretório raiz/home/cwd inteiro.",
    ),
    Rule(
        "pipe-to-shell",
        _r(r"\b(?:curl|wget|iwr|invoke-webrequest)\b[^|;&]*\|\s*(?:sudo\s+)?(?:ba|z|k|da)?sh\b"),
        Action.BLOCK,
        "Download piped direto para shell (supply chain). Baixe, verifique checksum/assinatura e execute explicitamente.",
    ),
    Rule(
        "disk-wipe",
        _r(r"\b(?:mkfs(?:\.\w+)?|wipefs|shred)\b|\bdd\b[^;&|]*\bof=/dev/(?!null\b)"),
        Action.BLOCK,
        "Operação de baixo nível em disco/dispositivo.",
    ),
    Rule(
        "chmod-777",
        _r(r"\bchmod\s+(?:-[a-z]+\s+)*0?777\b|\bchmod\s+(?:-[a-z]+\s+)*a\+rwx\b"),
        Action.BLOCK,
        "Permissão 777 viola least privilege. Use o mínimo necessário (ex.: 750/640).",
    ),
    Rule(
        "git-force-push",
        _r(
            r"\bgit\s+push\b(?=[^;&|]*(?:\s--force(?!-with-lease|-if-includes)\b|\s-[a-z]*f[a-z]*\b|\s\+\S+))"
        ),
        Action.BLOCK,
        "git push --force reescreve histórico remoto. Use --force-with-lease em branch própria, se realmente necessário.",
    ),
    Rule(
        "secret-file-read",
        _r(
            r"\b(?:cat|less|more|head|tail|bat|xxd|strings|base64|cp|scp|rsync|curl\s+[^|;&]*-T|nc)\b[^|;&]*(?:\.env(?![.\w-]*(?:example|sample|template|dist))\b|id_(?:rsa|dsa|ecdsa|ed25519)\b|\.pem\b|\.p12\b|\.pfx\b|\.jks\b|\.keystore\b|\.aws/credentials|\.kube/config|\.netrc\b|\.pgpass\b|\.docker/config\.json)"
        ),
        Action.BLOCK,
        "Leitura/cópia de arquivo de segredo via shell. Peça ao usuário o valor necessário ou use um secret manager.",
    ),
    Rule(
        "iac-auto-approve",
        _r(
            r"\b(?:terraform|tofu|terragrunt)\s+(?:destroy\b|apply\b[^;&|]*-auto-approve\b)|\bpulumi\s+(?:destroy|up\b[^;&|]*--yes)\b|\bcdk\s+destroy\b"
        ),
        Action.BLOCK,
        "Mudança de infraestrutura sem revisão de plano. Rode plan/preview e deixe o apply com o humano.",
    ),
    Rule(
        "k8s-mass-delete",
        _r(r"\bkubectl\s+delete\b[^;&|]*(?:\s--all\b|\s-A\b|\bnamespace\b|\bns\b|\bpv\b|\bpvc\b|\bcrd\b)"),
        Action.BLOCK,
        "Delete em massa/recursos críticos de Kubernetes.",
    ),
    Rule(
        "sql-destructive",
        _r(r"\b(?:drop\s+(?:database|schema|table)|truncate\s+table|delete\s+from\s+\w+\s*(?:;|$|\"|'))"),
        Action.ASK,
        "SQL destrutivo (DROP/TRUNCATE/DELETE sem WHERE). Confirme o alvo (nunca produção).",
    ),
    Rule(
        "git-history-rewrite",
        _r(
            r"\bgit\s+(?:reset\s+--hard|clean\s+-[a-z]*f|checkout\s+--\s+\.|restore\s+(?:--staged\s+)?\.|filter-branch|filter-repo|rebase\b|branch\s+-D|stash\s+(?:drop|clear))"
        ),
        Action.ASK,
        "Operação git que descarta trabalho/reescreve histórico local.",
    ),
    Rule(
        "privilege-escalation",
        _r(r"(?:^|[;&|(]\s*)(?:sudo|doas|su\s+-?)\b"),
        Action.ASK,
        "Elevação de privilégio.",
    ),
    Rule(
        "env-dump",
        _r(r"(?:^|[;&|(]\s*)(?:printenv|env|set|export\s+-p)\s*(?:$|[;&|)])"),
        Action.ASK,
        "Dump de variáveis de ambiente pode expor segredos no transcript.",
    ),
    Rule(
        "publish-deploy",
        _r(
            r"\b(?:mvnw?\b[^;&|]*\bdeploy\b|gradlew?\b[^;&|]*\bpublish\w*|twine\s+upload|uv\s+publish|poetry\s+publish|npm\s+publish|docker\s+push|helm\s+(?:install|upgrade)|kubectl\s+(?:apply|replace|patch|scale|rollout\s+restart))"
        ),
        Action.ASK,
        "Publicação de artefato ou deploy.",
    ),
    Rule(
        "docker-privileged",
        _r(r"\bdocker\s+run\b[^;&|]*(?:--privileged|--pid=host|--network=host|-v\s+/var/run/docker\.sock)"),
        Action.ASK,
        "Container com privilégios de host.",
    ),
)


def evaluate(command: str) -> Rule | None:
    """Retorna a regra mais restritiva que casa (BLOCK vence ASK)."""
    normalized = " ".join(command.split())
    matched_ask: Rule | None = None
    for rule in RULES:
        if rule.pattern.search(normalized):
            if rule.action is Action.BLOCK:
                return rule
            matched_ask = matched_ask or rule
    return matched_ask


def main() -> None:
    try:
        hook_input = read_input()
    except HookInputError as exc:
        internal_error(HOOK_NAME, exc)
    command = hook_input.command
    if not command:
        allow()
    rule = evaluate(command)
    if rule is None:
        allow()
    message = f"[{HOOK_NAME}:{rule.name}] {rule.reason}"
    if rule.action is Action.BLOCK:
        block(f"BLOQUEADO {message}")
    ask(message)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - hook nunca pode derrubar a sessão
        internal_error(HOOK_NAME, exc)
