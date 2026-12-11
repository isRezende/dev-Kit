#!/usr/bin/env python3
"""Ativa um ou mais perfis de stack em um projeto (bootstrap dinâmico).

Uso:
  bootstrap_stack.py --list
  bootstrap_stack.py --stack go --dir .
  bootstrap_stack.py --stack go@services/api --stack node-ts@web --dir . --dry-run
  bootstrap_stack.py --stack python --install-lsp --json

O que faz (idempotente, nunca sobrescreve arquivo do usuário):
  * .claude/stack.json            estado: stacks ativas, variante, comandos, ADR
  * .claude/stacks/<id>.md        regras da stack (arquivo gerenciado: atualizado)
  * CLAUDE.md                     criado se ausente; recebe @import das regras
  * .claude/settings.json         permissões da stack mescladas (allow/ask)
  * arquivos de scaffold          configs de lint, CI por stack, security.yml, pre-commit, editorconfig
  * .github/dependabot.yml        criado se ausente (actions + ecossistemas das stacks)
  * .gitignore                    padrões de segredo e de build
  * --install-lsp                 instala o plugin LSP da stack no escopo do projeto
Código de saída: 0 ok, 2 erro de uso/validação, 3 ferramenta obrigatória ausente (com --strict-tools).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from action_pins import pin_uses
from merge_settings import atomic_write, merge

PLUGIN_ROOT: Final = Path(__file__).resolve().parents[1]
STACKS_DIR: Final = PLUGIN_ROOT / "stacks"
COMMON_DIR: Final = STACKS_DIR / "_common" / "files"
DEFAULT_COVERAGE_MIN: Final = 80
MARKETPLACE: Final = "claude-plugins-official"
MANAGED_HEADER: Final = (
    "<!-- gerenciado por dev-squad: será atualizado pelo bootstrap; customize no CLAUDE.md -->\n"
)
STATE_VERSION: Final = 1
REQUIRED_KEYS: Final = ("id", "name", "summary", "extensions", "variants", "tools", "permissions", "files")
COMMAND_KEYS: Final = ("build", "test", "lint", "format", "audit")

GITIGNORE_COMMON: Final = (
    ".claude/settings.local.json", ".env", ".env.*", "!.env.example",
    "*.pem", "*.key", "*.p12", "*.jks", "*.tfstate", "*.tfstate.*", "*.tfvars", ".DS_Store",
)  # fmt: skip
GITIGNORE_STACK: Final[dict[str, tuple[str, ...]]] = {
    "jvm": ("target/", "build/", ".gradle/", "*.class", ".idea/"),
    "go": ("/bin/", "*.test", "coverage.out"),
    "rust": ("target/",),
    "node-ts": ("node_modules/", "dist/", "coverage/", ".turbo/"),
    "nextjs": (
        "node_modules/",
        ".next/",
        "out/",
        "coverage/",
        "playwright-report/",
        "test-results/",
        ".lighthouseci/",
    ),
    "python": (".venv/", "__pycache__/", "*.pyc", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", "dist/"),
}


class BootstrapError(Exception):
    """Erro de uso ou de catálogo; mensagem é mostrada ao usuário."""


# ----------------------------------------------------------------------------- catálogo
@dataclass(frozen=True, slots=True)
class Variant:
    id: str
    commands: dict[str, str]
    dependabot: str | None
    if_files: tuple[str, ...] = ()
    default: bool = False


@dataclass(frozen=True, slots=True)
class Profile:
    id: str
    name: str
    root: Path
    raw: dict[str, Any]
    variants: tuple[Variant, ...]

    @property
    def tools(self) -> list[dict[str, Any]]:
        return list(self.raw.get("tools", []))

    @property
    def lsp_plugins(self) -> list[str]:
        return list(self.raw.get("lsp_plugins", []))

    def select_variant(self, target: Path) -> Variant:
        for variant in self.variants:
            if variant.if_files and any((target / f).exists() for f in variant.if_files):
                return variant
        return next(v for v in self.variants if v.default)


def _load_profile(path: Path) -> Profile:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BootstrapError(f"perfil inválido {path}: {exc}") from exc
    missing = [k for k in REQUIRED_KEYS if k not in raw]
    if missing:
        raise BootstrapError(f"perfil {path.parent.name} sem chaves obrigatórias: {missing}")
    if raw["id"] != path.parent.name:
        raise BootstrapError(f"perfil {path.parent.name}: id '{raw['id']}' difere do diretório")
    variants = tuple(
        Variant(
            id=v["id"],
            commands=dict(v.get("commands", {})),
            dependabot=v.get("dependabot"),
            if_files=tuple(v.get("if_files", ())),
            default=bool(v.get("default", False)),
        )
        for v in raw["variants"]
    )
    if sum(v.default for v in variants) != 1:
        raise BootstrapError(f"perfil {raw['id']}: exatamente uma variante deve ter default=true")
    for item in [
        *raw["files"],
        *({"src": p["insert_from"]} for p in raw.get("patches", []) if "insert_from" in p),
    ]:
        if not (path.parent / item["src"]).is_file():
            raise BootstrapError(f"perfil {raw['id']}: arquivo de template ausente {item['src']}")
    if not (path.parent / "rules.md").is_file():
        raise BootstrapError(f"perfil {raw['id']}: rules.md ausente")
    return Profile(id=raw["id"], name=raw["name"], root=path.parent, raw=raw, variants=variants)


def load_catalog(stacks_dir: Path = STACKS_DIR) -> dict[str, Profile]:
    profiles = {}
    for profile_file in sorted(stacks_dir.glob("*/profile.json")):
        profile = _load_profile(profile_file)
        profiles[profile.id] = profile
    if not profiles:
        raise BootstrapError(f"nenhum perfil encontrado em {stacks_dir}")
    return profiles


# ----------------------------------------------------------------------------- spec
@dataclass(frozen=True, slots=True)
class StackSpec:
    id: str
    path: str  # relativo ao projeto, POSIX, "." para raiz

    @property
    def slug(self) -> str:
        if self.path == ".":
            return self.id
        return f"{self.id}-{re.sub(r'[^a-zA-Z0-9]+', '-', self.path).strip('-').lower()}"


def parse_spec(raw: str, catalog: dict[str, Profile]) -> StackSpec:
    stack_id, _, sub = raw.partition("@")
    if stack_id not in catalog:
        raise BootstrapError(f"stack desconhecida '{stack_id}'. Disponíveis: {', '.join(sorted(catalog))}")
    sub = sub.strip() or "."
    pure = PurePosixPath(sub)
    if pure.is_absolute() or ".." in pure.parts:
        raise BootstrapError(f"caminho inválido '{sub}': use um subdiretório relativo ao projeto")
    return StackSpec(stack_id, str(pure) if str(pure) not in ("", ".") else ".")


# ----------------------------------------------------------------------------- plano
@dataclass(slots=True)
class Report:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    missing_tools: list[dict[str, Any]] = field(default_factory=list)
    lsp_commands: list[str] = field(default_factory=list)
    lsp_installed: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    stacks: list[dict[str, Any]] = field(default_factory=list)


class Writer:
    """Aplica escritas respeitando dry-run e a regra de nunca sobrescrever arquivos do usuário."""

    def __init__(self, project: Path, report: Report, dry_run: bool) -> None:
        self.project = project
        self.report = report
        self.dry_run = dry_run

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.project).as_posix()

    def create_if_absent(self, dst: Path, content: str) -> None:
        if dst.suffix in {".yml", ".yaml"} and ".github" in dst.parts:
            content = pin_uses(content)  # workflows saem fixados por SHA
        if dst.exists():
            self.report.kept.append(self._rel(dst))
            return
        if not self.dry_run:
            atomic_write(dst, content)
        self.report.created.append(self._rel(dst))

    def write_managed(self, dst: Path, content: str) -> None:
        if dst.exists() and dst.read_text(encoding="utf-8") == content:
            return
        existed = dst.exists()
        if not self.dry_run:
            atomic_write(dst, content)
        (self.report.updated if existed else self.report.created).append(self._rel(dst))

    def ensure_lines(self, dst: Path, lines: list[str], header: str | None = None) -> None:
        current = dst.read_text(encoding="utf-8") if dst.exists() else ""
        present = set(current.splitlines())
        new = [line for line in lines if line not in present]
        if not new:
            return
        block = ("\n" if current and not current.endswith("\n") else "") + (f"{header}\n" if header else "")
        block += "\n".join(new) + "\n"
        if not self.dry_run:
            atomic_write(dst, current + block)
        (self.report.updated if current else self.report.created).append(self._rel(dst))


def apply_patch(path: Path, patch: dict[str, Any], root: Path, writer: Any, report: Report) -> None:
    """Ajusta um arquivo gerado pelo `init` da stack (ex.: next.config.ts do create-next-app): insere um trecho
    depois de uma âncora (`after` + `insert_from`) ou troca um texto (`replace` + `with`). Idempotente
    (`unless`); sem a âncora, não mexe e deixa uma nota."""
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    if patch["unless"] in text:
        return
    anchor = patch.get("after") or patch["replace"]
    if anchor not in text:
        report.notes.append(patch["note"])
        return
    if "replace" in patch:
        writer.write_managed(path, text.replace(anchor, patch["with"], 1))
        return
    snippet = (root / patch["insert_from"]).read_text(encoding="utf-8")
    writer.write_managed(path, text.replace(anchor, anchor + "\n" + snippet.rstrip("\n"), 1))


def render(template: str, variables: dict[str, str]) -> str:
    def sub(match: re.Match[str]) -> str:
        return variables.get(match.group(1), match.group(0))

    return re.sub(r"\{\{([A-Z0-9_]+)\}\}", sub, template)


# Ecossistemas com `cooldown` documentado pelo GitHub (gomod fica de fora até constar da tabela).
COOLDOWN_ECOSYSTEMS: Final = frozenset(
    {"npm", "pip", "uv", "cargo", "maven", "gradle", "docker", "github-actions"}
)


def _dependabot_yaml(entries: list[tuple[str, str]]) -> str:
    """Semanal, minor+patch agrupados por ecossistema, título Conventional (`chore(deps): ...`, exigido pelo
    check pr-title) e cooldown de 7 dias: versão recém-publicada (e possivelmente comprometida) não entra
    no primeiro dia. Atualizações de segurança ignoram o cooldown."""
    lines = [
        "# Gerado por dev-squad. Atualizações semanais agrupadas; o squad-review analisa o risco de cada PR.",
        "version: 2",
        "updates:",
    ]
    for ecosystem, directory in entries:
        lines += [
            f"  - package-ecosystem: {ecosystem}",
            f'    directory: "{directory}"',
            "    schedule:",
            "      interval: weekly",
            "    open-pull-requests-limit: 10",
            "    labels: [dependencies]",
            "    commit-message:",
            "      prefix: chore",
            "      include: scope",
        ]
        if ecosystem in COOLDOWN_ECOSYSTEMS:
            lines += ["    cooldown:", "      default-days: 7"]
        lines += [
            "    groups:",
            f"      {ecosystem}-minor-patch:",
            '        update-types: ["minor", "patch"]',
        ]
    return "\n".join(lines) + "\n"


def _find_adr(project: Path) -> str | None:
    adr_dir = project / "docs" / "adr"
    if not adr_dir.is_dir():
        return None
    for candidate in sorted(adr_dir.glob("0001-*.md")):
        return candidate.relative_to(project).as_posix()
    return None


def bootstrap(
    project: Path,
    specs: list[StackSpec],
    catalog: dict[str, Profile],
    *,
    dry_run: bool = False,
    install_lsp: bool = False,
    coverage_min: int = DEFAULT_COVERAGE_MIN,
) -> Report:
    if not specs:
        raise BootstrapError("informe ao menos uma --stack")
    if not 0 <= coverage_min <= 100:
        raise BootstrapError(f"--coverage-min fora de 0..100: {coverage_min}")
    if not project.is_dir():
        raise BootstrapError(f"diretório do projeto não existe: {project}")
    report = Report()
    writer = Writer(project, report, dry_run)

    # 1. arquivos comuns
    for src in sorted(p for p in COMMON_DIR.rglob("*") if p.is_file()):
        rel = src.relative_to(COMMON_DIR)
        content = render(src.read_text(encoding="utf-8"), {"PROJECT_NAME": project.name})
        writer.create_if_absent(project / rel, content)

    # 2. stacks
    state_file = project / ".claude" / "stack.json"
    state: dict[str, Any] = {}
    if state_file.is_file():
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise BootstrapError(f"{state_file} corrompido: {exc}") from exc
    stacks_by_slug: dict[str, dict[str, Any]] = {s["slug"]: s for s in state.get("stacks", [])}

    settings_overlay: dict[str, Any] = {"permissions": {"allow": [], "ask": []}}
    dependabot_entries: list[tuple[str, str]] = [("github-actions", "/")]
    imports: list[str] = []
    gitignore = list(GITIGNORE_COMMON)
    seen_ids: set[str] = set()

    for spec in specs:
        profile = catalog[spec.id]
        target = project / spec.path
        if not target.exists() and not dry_run:
            target.mkdir(parents=True)
        variant = profile.select_variant(target)
        variables = {
            "SLUG": spec.slug,
            "DIR": spec.path,
            "PATHS_GLOB": "**" if spec.path == "." else f"{spec.path}/**",
            "VARIANT": variant.id,
            "COVERAGE_MIN": str(coverage_min),
            **{
                k.upper(): v.replace("{{COVERAGE_MIN}}", str(coverage_min))
                for k, v in variant.commands.items()
            },
        }
        for item in profile.raw["files"]:
            content = (profile.root / item["src"]).read_text(encoding="utf-8")
            if item.get("template"):
                content = render(content, variables)
            dst_rel = render(item["dst"], variables)
            base = project if dst_rel.startswith(".github/") else target
            writer.create_if_absent(base / dst_rel, content)
        for patch in profile.raw.get("patches", []):
            apply_patch(target / patch["file"], patch, profile.root, writer, report)

        if profile.id not in seen_ids:
            seen_ids.add(profile.id)
            rules = MANAGED_HEADER + (profile.root / "rules.md").read_text(encoding="utf-8")
            writer.write_managed(project / ".claude" / "stacks" / f"{profile.id}.md", rules)
            imports.append(f"@.claude/stacks/{profile.id}.md")
            perms = profile.raw.get("permissions", {})
            settings_overlay["permissions"]["allow"] += perms.get("allow", [])
            settings_overlay["permissions"]["ask"] += perms.get("ask", [])
            gitignore += GITIGNORE_STACK.get(profile.id, ())
            for tool in profile.tools:
                if shutil.which(tool["bin"]) is None:
                    report.missing_tools.append({"stack": profile.id, **tool})
            for plugin in profile.lsp_plugins:
                report.lsp_commands.append(f"claude plugin install {plugin}@{MARKETPLACE} --scope project")

        directory = "/" if spec.path == "." else f"/{spec.path}"
        if variant.dependabot:
            dependabot_entries.append((variant.dependabot, directory))
        dependabot_entries.append(("docker", directory))

        entry = {
            "slug": spec.slug,
            "id": profile.id,
            "name": profile.name,
            "path": spec.path,
            "variant": variant.id,
            "commands": variant.commands,
        }
        stacks_by_slug[spec.slug] = entry
        report.stacks.append(entry)

    # 3. CLAUDE.md imports, .gitignore, settings, dependabot, estado
    writer.ensure_lines(project / "CLAUDE.md", imports)
    writer.ensure_lines(project / ".gitignore", gitignore, header="# dev-squad")

    settings_file = project / ".claude" / "settings.json"
    current_settings: dict[str, Any] = {}
    if settings_file.is_file():
        try:
            current_settings = json.loads(settings_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise BootstrapError(f"{settings_file} não é JSON válido: {exc}") from exc
    if not settings_overlay["permissions"]["ask"]:
        del settings_overlay["permissions"]["ask"]
    merged = merge(current_settings, settings_overlay)
    if merged != current_settings:
        writer.write_managed(settings_file, json.dumps(merged, indent=2, ensure_ascii=False) + "\n")

    dependabot = project / ".github" / "dependabot.yml"
    if dependabot.exists():
        report.notes.append(
            "dependabot.yml já existe; confirme entradas para: "
            + ", ".join(f"{eco} em {d}" for eco, d in dependabot_entries)
        )
    writer.create_if_absent(dependabot, _dependabot_yaml(list(dict.fromkeys(dependabot_entries))))

    devcontainer = project / ".devcontainer" / "devcontainer.json"
    all_ids = sorted({s["id"] for s in stacks_by_slug.values()} | seen_ids)
    if devcontainer.exists():
        report.notes.append(f"devcontainer.json já existe; confira as features para: {', '.join(all_ids)}")
    writer.create_if_absent(devcontainer, devcontainer_json(project.name, all_ids))

    new_state = {
        "version": STATE_VERSION,
        "adr": _find_adr(project) or state.get("adr"),
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "stacks": sorted(stacks_by_slug.values(), key=lambda s: s["slug"]),
    }
    if new_state["adr"] is None:
        report.notes.append(
            "Nenhuma ADR 0001 encontrada em docs/adr/: registre a decisão com /dev-squad:stack-advisor."
        )
    writer.write_managed(state_file, json.dumps(new_state, indent=2, ensure_ascii=False) + "\n")

    # 4. LSP
    if install_lsp and not dry_run:
        _install_lsp(project, report)
    return report


# Features oficiais (ghcr.io/devcontainers/features, major atual de cada uma) por stack.
DEVCONTAINER_FEATURES: Final[dict[str, dict[str, dict[str, Any]]]] = {
    "go": {"ghcr.io/devcontainers/features/go:1": {"version": "latest"}},
    "node-ts": {"ghcr.io/devcontainers/features/node:2": {"version": "lts", "pnpmVersion": "latest"}},
    "nextjs": {"ghcr.io/devcontainers/features/node:2": {"version": "lts", "pnpmVersion": "latest"}},
    "python": {},  # a feature de Python é comum a todas as stacks (pre-commit, scripts do kit)
    "jvm": {
        "ghcr.io/devcontainers/features/java:1": {
            "version": "21",
            "jdkDistro": "tem",
            "installGradle": "true",
            "installMaven": "true",
        }
    },
    "rust": {"ghcr.io/devcontainers/features/rust:1": {"version": "latest", "profile": "minimal"}},
}
DEVCONTAINER_COMMON: Final[dict[str, dict[str, Any]]] = {
    "ghcr.io/devcontainers/features/python:1": {"version": "3.12"},
    "ghcr.io/devcontainers/features/docker-in-docker:4": {},
    "ghcr.io/devcontainers/features/kubectl-helm-minikube:1": {
        "version": "latest",
        "helm": "4.3.3",
        "minikube": "none",
    },
    "ghcr.io/devcontainers/features/terraform:1": {"version": "1.17.3", "tflint": "0.66.0"},
    "ghcr.io/anthropics/devcontainer-features/claude-code:1": {},
}


def devcontainer_json(name: str, stack_ids: list[str]) -> str:
    """Ambiente idêntico para todo o time e para o agente: toolchains das stacks + Docker (Testcontainers),
    kubectl/Helm, Terraform e Claude Code. Versões de ferramentas de plataforma iguais às do CI."""
    features: dict[str, dict[str, Any]] = {}
    for sid in stack_ids:
        features.update(DEVCONTAINER_FEATURES.get(sid, {}))
    features.update(DEVCONTAINER_COMMON)
    doc = {
        "name": name,
        "image": "mcr.microsoft.com/devcontainers/base:noble",
        "features": features,
        "postCreateCommand": "pipx install pre-commit && pre-commit install --install-hooks",
        "remoteEnv": {"CLAUDE_CONFIG_DIR": "/home/vscode/.claude"},
        "mounts": ["source=claude-code-config-${devcontainerId},target=/home/vscode/.claude,type=volume"],
        "customizations": {"vscode": {"extensions": ["anthropic.claude-code", "EditorConfig.EditorConfig"]}},
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def _install_lsp(project: Path, report: Report) -> None:
    claude = shutil.which("claude")
    if claude is None:
        report.notes.append("CLI 'claude' não encontrada: instale os plugins LSP manualmente.")
        return
    for command in report.lsp_commands:
        plugin = command.split()[3]
        result = subprocess.run(
            [claude, "plugin", "install", plugin, "--scope", "project"],
            cwd=project,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if result.returncode == 0:
            report.lsp_installed.append(plugin)
        else:
            report.notes.append(
                f"falha ao instalar {plugin}: {(result.stderr or result.stdout).strip()[:300]}"
            )


# ----------------------------------------------------------------------------- CLI
def _print_human(report: Report, dry_run: bool) -> None:
    prefix = "[dry-run] " if dry_run else ""
    for stack in report.stacks:
        print(f"{prefix}stack {stack['name']} em '{stack['path']}' (variante {stack['variant']})")
        for key, cmd in stack["commands"].items():
            print(f"    {key:<7} {cmd}")
    for label, items in (
        ("criado", report.created),
        ("atualizado", report.updated),
        ("mantido", report.kept),
    ):
        for item in dict.fromkeys(items):
            print(f"{prefix}{label}: {item}")
    for tool in report.missing_tools:
        flag = "OBRIGATÓRIA" if tool.get("required") else "opcional"
        print(f"ferramenta ausente ({flag}) [{tool['stack']}] {tool['bin']}: {tool.get('install', '')}")
    if report.lsp_installed:
        print("plugins LSP instalados (projeto): " + ", ".join(report.lsp_installed))
    elif report.lsp_commands:
        print("LSP (rode para habilitar):\n  " + "\n  ".join(report.lsp_commands))
    for note in report.notes:
        print(f"nota: {note}")


def _print_catalog(catalog: dict[str, Profile]) -> None:
    for profile in catalog.values():
        print(f"{profile.id:<8} {profile.name} — {profile.raw['summary']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--stack", action="append", default=[], help="id[@subdir]; repetível (poliglota)")
    parser.add_argument("--dir", type=Path, default=Path.cwd(), help="raiz do projeto (padrão: cwd)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--install-lsp", action="store_true", help="instala plugins LSP no escopo do projeto")
    parser.add_argument(
        "--strict-tools", action="store_true", help="falha (3) se ferramenta obrigatória faltar"
    )
    parser.add_argument(
        "--coverage-min",
        type=int,
        default=DEFAULT_COVERAGE_MIN,
        help=f"gate de cobertura de linhas no CI, em %% (padrão: {DEFAULT_COVERAGE_MIN})",
    )
    parser.add_argument("--json", action="store_true", help="saída JSON para consumo por agentes")
    parser.add_argument("--list", action="store_true", help="lista o catálogo de stacks")
    args = parser.parse_args(argv)

    try:
        catalog = load_catalog()
        if args.list:
            if args.json:
                print(json.dumps({pid: p.raw for pid, p in catalog.items()}, ensure_ascii=False, indent=2))
            else:
                _print_catalog(catalog)
            return 0
        specs = [parse_spec(raw, catalog) for raw in args.stack]
        if len({s.slug for s in specs}) != len(specs):
            raise BootstrapError("stack duplicada para o mesmo caminho")
        report = bootstrap(
            args.dir.resolve(),
            specs,
            catalog,
            dry_run=args.dry_run,
            install_lsp=args.install_lsp,
            coverage_min=args.coverage_min,
        )
    except BootstrapError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
    else:
        _print_human(report, args.dry_run)
    if args.strict_tools and any(t.get("required") for t in report.missing_tools):
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
