#!/usr/bin/env python3
"""API-first: cria o contrato (OpenAPI/AsyncAPI) antes do código e lista os contratos do repositório.

Uso:
  api_contracts.py --dir . --init <slug> [--openapi] [--asyncapi] [--owner TIME]   cria <path da stack>/api/*.yaml
  api_contracts.py --dir . --list [--json]                                         contratos e a stack dona

Arquivos criados uma vez (são do time): <path>/api/openapi.yaml, <path>/api/asyncapi.yaml, .spectral.yaml.
No PR, o workflow `contract` roda Spectral (.spectral.yaml), oasdiff (OpenAPI) e asyncapi diff (AsyncAPI);
em staging, o `verify-staging` roda Schemathesis contra o OpenAPI do serviço.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from merge_settings import atomic_write

PLUGIN_ROOT: Final = Path(__file__).resolve().parent.parent
TEMPLATES: Final = PLUGIN_ROOT / "api-templates"
KINDS: Final = {"openapi": ("openapi.yaml", "openapi.yml", "openapi.json"),
                "asyncapi": ("asyncapi.yaml", "asyncapi.yml", "asyncapi.json")}  # fmt: skip
SKIP_DIRS: Final = frozenset({".git", "node_modules", ".venv", "target", "build", "dist", "vendor"})


class ApiError(Exception):
    """Pré-condição ausente (stack.json, slug desconhecido)."""


@dataclass(frozen=True, slots=True)
class Contract:
    kind: str  # openapi | asyncapi
    path: str  # relativo ao projeto, POSIX
    slug: str | None  # stack dona (contrato dentro do path da stack), se houver


@dataclass(slots=True)
class Report:
    created: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)


def _stacks(project: Path) -> list[dict[str, str]]:
    state = project / ".claude" / "stack.json"
    if not state.is_file():
        return []
    return list(json.loads(state.read_text(encoding="utf-8")).get("stacks", []))


def owner_slug(rel: Path, stacks: list[dict[str, str]]) -> str | None:
    """Stack de path mais específico que contém o arquivo (raiz '.' só se nenhuma outra contiver)."""
    best: tuple[int, str] | None = None
    for s in stacks:
        base = Path(s["path"])
        parts = () if base.as_posix() == "." else base.parts
        if rel.parts[: len(parts)] == parts and (best is None or len(parts) > best[0]):
            best = (len(parts), s["slug"])
    return best[1] if best else None


def find_contracts(project: Path) -> list[Contract]:
    stacks = _stacks(project)
    found: list[Contract] = []
    for kind, names in KINDS.items():
        for name in names:
            for path in project.rglob(name):
                rel = path.relative_to(project)
                if path.is_file() and not SKIP_DIRS.intersection(rel.parts):
                    found.append(Contract(kind, rel.as_posix(), owner_slug(rel, stacks)))
    return sorted(found, key=lambda c: (c.path, c.kind))


def init(project: Path, slug: str, kinds: list[str], owner: str) -> Report:
    stacks = {s["slug"]: s for s in _stacks(project)}
    if not stacks:
        raise ApiError("`.claude/stack.json` não encontrado: rode /dev-squad:bootstrap-stack antes.")
    if slug not in stacks:
        raise ApiError(f"slug {slug!r} desconhecido; disponíveis: {', '.join(sorted(stacks))}")
    base = Path(stacks[slug]["path"]) / "api"
    title = slug.replace("-", " ").title()
    report = Report()
    targets = [(f"{k}.yaml", (base / f"{k}.yaml").as_posix()) for k in kinds] + [
        ("spectral.yaml", ".spectral.yaml")
    ]
    for template, rel in targets:
        dest = project / rel
        if dest.exists():
            report.kept.append(rel)
            continue
        content = (TEMPLATES / template).read_text(encoding="utf-8")
        content = content.replace("__TITLE__", title).replace("__SLUG__", slug).replace("__OWNER__", owner)
        atomic_write(dest, content)
        report.created.append(rel)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dir", type=Path, default=Path.cwd())
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--init", metavar="SLUG")
    mode.add_argument("--list", action="store_true")
    parser.add_argument("--openapi", action="store_true")
    parser.add_argument("--asyncapi", action="store_true")
    parser.add_argument("--owner", default="time-responsavel")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    project = args.dir.resolve()
    if args.list:
        contracts = find_contracts(project)
        if args.json:
            print(json.dumps([asdict(c) for c in contracts], ensure_ascii=False, indent=2))
        else:
            for c in contracts or []:
                print(f"{c.kind:8} {c.path}  ({c.slug or 'sem stack'})")
            if not contracts:
                print("nenhum contrato (openapi.* / asyncapi.*) no repositório")
        return 0
    kinds = [k for k in ("openapi", "asyncapi") if getattr(args, k)] or ["openapi"]
    try:
        report = init(project, args.init, kinds, args.owner)
    except ApiError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
    else:
        for item in report.created:
            print(f"criado: {item}")
        for item in report.kept:
            print(f"mantido: {item}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
