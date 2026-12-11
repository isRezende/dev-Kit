#!/usr/bin/env python3
"""PostToolUse(Edit|Write|MultiEdit): detecta segredos hardcoded no arquivo recém-escrito.

Exit 2 em PostToolUse não desfaz a escrita, mas devolve o achado ao Claude,
que corrige na mesma volta. Para suprimir falso positivo, adicione na linha:
`pragma: allowlist secret` ou `gitleaks:allow`.
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _hooklib import HookInputError, allow, block, internal_error, read_input

HOOK_NAME = "secret_scan"
MAX_FILE_BYTES: Final = 1 * 1024 * 1024
ALLOW_MARKERS: Final = ("pragma: allowlist secret", "gitleaks:allow", "nosec")
SKIP_SUFFIXES: Final = frozenset({".lock", ".sum", ".min.js", ".map", ".svg", ".snap"})


@dataclass(frozen=True, slots=True)
class Detector:
    name: str
    pattern: re.Pattern[str]
    min_entropy: float = 0.0


DETECTORS: Final[tuple[Detector, ...]] = (
    Detector(
        "private-key",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----"),
    ),
    Detector("aws-access-key-id", re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[A-Z0-9]{16}\b")),
    Detector("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b")),
    Detector("gitlab-token", re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}\b")),
    Detector("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    Detector("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}\b")),
    Detector("slack-token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    Detector("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    Detector("stripe-live-key", re.compile(r"\b(?:sk|rk)_live_[0-9a-zA-Z]{24,}\b")),
    Detector("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    Detector(
        "url-credentials",
        re.compile(
            r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:(?!\$\{|\{\{|<|%s|\*+@)[^\s:/@]{6,}@[^\s/]+", re.IGNORECASE
        ),
    ),
    Detector(
        "generic-assignment",
        re.compile(
            r"""(?ix)
            \b[\w.-]*(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token|client[_-]?secret|private[_-]?key)[\w.-]*
            \s*(?:=|:|:=|=>)\s*
            (?P<q>["'])(?P<value>(?!\$\{|\{\{|%\(|<)[^"'\s]{12,})(?P=q)
            """
        ),
        min_entropy=3.5,
    ),
)

PLACEHOLDER_RE: Final = re.compile(
    r"(?i)(?:change.?me|example|dummy|placeholder|your[_-]|xxx+|\*{3,}|test|fake|sample|redacted)"
)


@dataclass(frozen=True, slots=True)
class Finding:
    line: int
    detector: str
    preview: str


def shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = Counter(value)
    total = len(value)
    return -sum((c / total) * math.log2(c / total) for c in counts.values())


def _mask(secret: str) -> str:
    return secret[:4] + "…" + f"({len(secret)} chars)" if len(secret) > 8 else "****"


def scan_text(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if any(marker in line for marker in ALLOW_MARKERS):
            continue
        for det in DETECTORS:
            match = det.pattern.search(line)
            if not match:
                continue
            value = match.groupdict().get("value") or match.group(0)
            if det.min_entropy and (shannon_entropy(value) < det.min_entropy or PLACEHOLDER_RE.search(value)):
                continue
            findings.append(Finding(lineno, det.name, _mask(value)))
            break
    return findings


def scan_file(path: Path) -> list[Finding]:
    if not path.is_file() or path.suffix.lower() in SKIP_SUFFIXES:
        return []
    if path.stat().st_size > MAX_FILE_BYTES:
        return []
    raw = path.read_bytes()
    if b"\x00" in raw[:8192]:
        return []
    return scan_text(raw.decode("utf-8", errors="replace"))


def main() -> None:
    try:
        hook_input = read_input()
    except HookInputError as exc:
        internal_error(HOOK_NAME, exc)
    file_path = hook_input.file_path
    if not file_path:
        allow()
    path = Path(file_path)
    if not path.is_absolute():
        path = Path(hook_input.cwd) / path
    findings = scan_file(path)
    if not findings:
        allow()
    lines = "\n".join(f"  - linha {f.line}: {f.detector} [{f.preview}]" for f in findings[:20])
    block(
        f"[{HOOK_NAME}] Possível segredo hardcoded em {file_path}:\n{lines}\n"
        "Remova o valor, leia de variável de ambiente/secret manager (Vault, AWS SM, "
        "Spring Cloud Config, pydantic-settings) e, se for falso positivo, marque a linha "
        "com 'pragma: allowlist secret'."
    )


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        internal_error(HOOK_NAME, exc)
