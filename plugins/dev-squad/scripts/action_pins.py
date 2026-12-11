#!/usr/bin/env python3
"""Fixa GitHub Actions por SHA de commit completo.

Os templates do kit continuam legíveis (`uses: actions/checkout@v7`). Na hora de gerar
os arquivos do projeto, `pin_uses()` troca a referência pelo SHA registrado em
`github/actions.lock.json` e mantém a versão como comentário (`@<sha> # v7.0.1`),
formato que o Dependabot atualiza (SHA e comentário juntos).

Uso (mantenedor do kit):
  action_pins.py --update            resolve as tags do lock via `git ls-remote` e regrava os SHAs
  action_pins.py --check [ARQ...]     falha se algum `uses:` remoto não estiver no lock (offline)
  action_pins.py --verify-pinned ARQ  falha se algum `uses:` remoto não estiver fixado por SHA (offline)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

PLUGIN_ROOT: Final = Path(__file__).resolve().parent.parent
LOCK_FILE: Final = PLUGIN_ROOT / "github" / "actions.lock.json"
SHA_RE: Final = re.compile(r"^[0-9a-f]{40}$")
# uses: owner/repo[/path]@ref [# comentário]
USES_RE: Final = re.compile(
    r"^(?P<pre>\s*(?:-\s+)?uses:\s*)(?P<action>[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_./-]+)?)"
    r"@(?P<ref>[^\s#]+)(?P<comment>\s*#.*)?$",
    re.MULTILINE,
)
SEMVER_TAG_RE: Final = re.compile(r"^v?\d+(?:\.\d+){0,2}$")


class PinError(RuntimeError):
    """Lock inválido, ação desconhecida ou falha ao resolver tag."""


@dataclass(frozen=True, slots=True)
class Pin:
    repo: str  # owner/repo
    track: str  # tag acompanhada (ex.: v7)
    version: str  # tag mais específica no mesmo commit (ex.: v7.0.1)
    sha: str


def repo_of(action: str) -> str:
    """`oasdiff/oasdiff-action/breaking` -> `oasdiff/oasdiff-action`."""
    owner, name, *_ = action.split("/")
    return f"{owner}/{name}"


def load_lock(path: Path = LOCK_FILE) -> dict[str, Pin]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PinError(f"não consegui ler {path}: {exc}") from exc
    pins: dict[str, Pin] = {}
    for repo, entry in raw.get("actions", {}).items():
        sha = str(entry.get("sha", ""))
        if not SHA_RE.fullmatch(sha):
            raise PinError(f"{path}: SHA inválido para {repo}: {sha!r}")
        pins[repo] = Pin(repo, str(entry["track"]), str(entry.get("version") or entry["track"]), sha)
    return pins


def pin_uses(text: str, pins: dict[str, Pin] | None = None) -> str:
    """Troca `uses: owner/repo@tag` pelo SHA do lock. Ações locais (`./`) e `docker://` ficam intactas.

    Ação remota fora do lock é erro: preferimos falhar a gerar workflow sem pin.
    """
    pins = load_lock() if pins is None else pins

    def sub(match: re.Match[str]) -> str:
        action = match.group("action")
        pin = pins.get(repo_of(action))
        if pin is None:
            raise PinError(f"ação sem pin no lock: {action} (rode action_pins.py --update após incluí-la)")
        return f"{match.group('pre')}{action}@{pin.sha} # {pin.version}"

    return USES_RE.sub(sub, text)


def unpinned(text: str) -> list[str]:
    """`uses:` remotos que não apontam para um SHA completo."""
    return [
        f"{m.group('action')}@{m.group('ref')}"
        for m in USES_RE.finditer(text)
        if not SHA_RE.fullmatch(m.group("ref"))
    ]


def referenced_repos(texts: Iterable[str]) -> set[str]:
    return {repo_of(m.group("action")) for text in texts for m in USES_RE.finditer(text)}


# ----------------------------------------------------------------------------- update (rede)
def _ls_remote(repo: str) -> dict[str, str]:
    """tag -> sha do commit (tags anotadas resolvidas por ^{})."""
    proc = subprocess.run(
        ["git", "ls-remote", "--tags", f"https://github.com/{repo}"],  # noqa: S607
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise PinError(f"git ls-remote {repo} falhou: {proc.stderr.strip()}")
    tags: dict[str, str] = {}
    peeled: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        sha, ref = line.split("\t", 1)
        name = ref.removeprefix("refs/tags/")
        if name.endswith("^{}"):
            peeled[name[:-3]] = sha
        else:
            tags[name] = sha
    tags.update(peeled)
    return tags


def _specificity(tag: str) -> int:
    return tag.count(".")


def resolve(repo: str, track: str) -> Pin:
    tags = _ls_remote(repo)
    if track not in tags:
        raise PinError(f"{repo}: tag {track} não existe")
    sha = tags[track]
    same = [t for t, s in tags.items() if s == sha and SEMVER_TAG_RE.fullmatch(t)]
    version = max(same, key=_specificity, default=track)
    return Pin(repo, track, version, sha)


def update_lock(path: Path = LOCK_FILE) -> list[str]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    changes: list[str] = []
    for repo, entry in raw["actions"].items():
        pin = resolve(repo, entry["track"])
        if entry.get("sha") != pin.sha:
            changes.append(f"{repo}: {entry.get('version')} -> {pin.version} ({pin.sha[:12]})")
        entry.update(version=pin.version, sha=pin.sha)
    path.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return changes


def template_files() -> list[Path]:
    roots = [PLUGIN_ROOT / "github", PLUGIN_ROOT / "stacks"]
    return sorted(p for r in roots for p in r.rglob("*.yml"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--update", action="store_true")
    mode.add_argument("--check", nargs="*", metavar="ARQ")
    mode.add_argument("--verify-pinned", nargs="+", metavar="ARQ")
    args = ap.parse_args(argv)
    try:
        if args.update:
            for line in update_lock() or ["lock já atualizado"]:
                print(line)
            return 0
        if args.verify_pinned:
            bad = [
                f"{f}: {u}" for f in args.verify_pinned for u in unpinned(Path(f).read_text(encoding="utf-8"))
            ]
            for line in bad:
                print(f"sem pin por SHA: {line}", file=sys.stderr)
            return 1 if bad else 0
        files = [Path(f) for f in args.check] if args.check else template_files()
        pins = load_lock()
        missing = sorted(referenced_repos(f.read_text(encoding="utf-8") for f in files) - set(pins))
        for repo in missing:
            print(f"ação sem entrada no lock: {repo}", file=sys.stderr)
        return 1 if missing else 0
    except PinError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
