#!/usr/bin/env python3
"""Integra o projeto ao GitHub como pipeline: workflows do time, governança e entrega contínua.

Uso:
  setup_github.py --marketplace-url https://github.com/<você>/dev-workspace.git            # arquivos + repositório
  setup_github.py --marketplace-url ... --files-only --default-branch main                  # só arquivos
  setup_github.py --marketplace-url ... --dry-run --json

Arquivos (gerenciados: regenerados enquanto tiverem a linha `managed-by: dev-squad`):
  .github/workflows/{claude,squad-implement,squad-review,pr-title,delivery,contract}.yml (contract só com spec OpenAPI)
  .github/squad/{review-schema.json,render_review.py,ci-implement-settings.json,ci-review-settings.json}
  .github/ISSUE_TEMPLATE/*, .github/pull_request_template.md, deploy/deploy.sh
Criados só se ausentes: .github/CODEOWNERS, release-please-config.json, .release-please-manifest.json
Repositório (via gh, exige admin): labels, squash-only + delete branch, permissões padrão do GITHUB_TOKEN
como read, environments staging/production (produção com revisor obrigatório), ruleset na branch padrão
com checks obrigatórios e aprovação humana do último push. Segredos nunca são lidos nem gravados:
o relatório lista apenas os nomes que faltam.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final
from urllib.parse import quote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from action_pins import pin_uses
from api_contracts import Contract, find_contracts
from bootstrap_stack import BootstrapError, load_catalog
from gh_client import GhCli, GhError, GitHub, RepoInfo
from merge_settings import atomic_write

PLUGIN_ROOT: Final = Path(__file__).resolve().parents[1]
TEMPLATES: Final = PLUGIN_ROOT / "github"
MARKER: Final = "managed-by: dev-squad"
OFFICIAL_MARKETPLACE: Final = "https://github.com/anthropics/claude-plugins-official.git"
PLUGINS: Final = ("dev-squad@dev-workspace",)
TRIVY_VERSION: Final = "0.76.1"
K6_VERSION: Final = "2.4.0"
HELM_VERSION: Final = "v4.3.3"
SPECTRAL_VERSION: Final = "6.17.1"
ASYNCAPI_CLI_VERSION: Final = "6.3.1"
SCHEMATHESIS_VERSION: Final = "4.35.3"
TERRAFORM_VERSION: Final = "1.17.3"
TFLINT_VERSION: Final = "v0.66.0"
RULESET_NAME: Final = "dev-squad: branch padrão"

AUTH_LINES: Final = {
    "oauth": "claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}",
    "api-key": "anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}",
}
AUTH_SECRET: Final = {"oauth": "CLAUDE_CODE_OAUTH_TOKEN", "api-key": "ANTHROPIC_API_KEY"}

RELEASE_TYPES: Final = {"go": "go", "rust": "rust", "node-ts": "node", "python": "python", "jvm": "maven"}

LABELS: Final[tuple[tuple[str, str, str], ...]] = (
    ("squad:implement", "5319e7", "Dispara a implementação pelo dev-squad"),
    ("squad:in-progress", "c5def5", "dev-squad implementando"),
    ("squad:in-review", "0e8a16", "PR aberto pelo dev-squad aguardando revisão"),
    ("squad:blocked", "d93f0b", "dev-squad não conseguiu concluir; ver comentário"),
    ("squad:generated", "bfdadc", "PR gerado pelo dev-squad"),
    ("type:epic", "3e4b9e", "Épico"),
    ("type:task", "c2e0c6", "Tarefa"),
    ("type:bug", "d73a4a", "Bug"),
    ("size:P", "ededed", "Pequena"),
    ("size:M", "d4c5f9", "Média"),
    ("size:G", "f9d0c4", "Grande: quebrar antes de implementar"),
    ("incident", "b60205", "Incidente em produção (skill incident)"),
    ("sev1", "b60205", "Severidade 1"),
    ("sev2", "d93f0b", "Severidade 2"),
    ("sev3", "fbca04", "Severidade 3"),
    ("causa:deploy", "d93f0b", "Incidente causado por um deploy (entra na taxa de falha de mudança)"),
    ("contrato-revisado", "0e8a16", "Mudança de schema de evento conferida com os consumidores"),
    ("dependencies", "0366d6", "Atualização de dependência"),
    *((f"deps:{lvl}", "c5def5", f"Atualização {lvl}") for lvl in ("patch", "minor", "major", "outro")),
    *((f"deps:{s}", "bfd4f2", f"Dependência {s}") for s in ("prod", "dev", "indireta")),
    ("debt", "fef2c0", "Pagamento de dívida técnica"),
    ("deprecation", "e99695", "Descontinuação (API, evento, feature)"),
    ("metrics", "ededed", "Relatórios de métricas (DORA)"),
    *(
        (f"role:{r}", "fbca04", f"Papel responsável: {r}")
        for r in (
            "product-analyst", "solutions-architect", "tech-lead", "senior-engineer",
            "qa-engineer", "security-engineer", "sre-platform", "data-engineer", "ux-designer",
        )
    ),
)  # fmt: skip

GIT_READ: Final = ("Bash(git status *)", "Bash(git diff *)", "Bash(git log *)", "Bash(git show *)")
DENY_COMMON: Final = (
    "Bash(git push *)", "Bash(gh *)", "Bash(curl *)", "Bash(wget *)", "WebFetch",
    "Read(./.env)", "Read(./.env.*)", "Read(**/*.pem)", "Read(**/*.key)",
)  # fmt: skip


class SetupError(Exception):
    """Erro de uso/estado; a mensagem vai para o usuário."""


@dataclass(slots=True)
class Report:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    remote: list[str] = field(default_factory=list)
    missing_secrets: list[str] = field(default_factory=list)
    missing_variables: list[str] = field(default_factory=list)
    required_checks: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------- render
def render(template: str, values: dict[str, str]) -> str:
    """Substitui {{NOME}}. Placeholder sozinho na linha recebe valor multilinha indentado."""
    out: list[str] = []
    for line in template.splitlines():
        match = re.fullmatch(r"(\s*)\{\{([A-Z0-9_]+)\}\}\s*", line)
        if match and match.group(2) in values:
            indent, value = match.group(1), values[match.group(2)]
            if value:
                out.extend(indent + v if v else v for v in value.splitlines())
            continue
        out.append(re.sub(r"\{\{([A-Z0-9_]+)\}\}", lambda m: values.get(m.group(1), m.group(0)), line))
    return "\n".join(out) + "\n"


def toolchain_steps(stacks: list[dict[str, Any]]) -> str:
    steps: dict[str, str] = {}
    for stack in stacks:
        sid, path = stack["id"], stack["path"]
        if sid in steps:
            continue
        if sid == "go":
            gomod = "go.mod" if path == "." else f"{path}/go.mod"
            steps[sid] = f'- uses: actions/setup-go@v7\n  with:\n    go-version-file: "{gomod}"'
        elif sid == "rust":
            steps[sid] = (
                "- name: Toolchain Rust\n"
                "  run: rustup toolchain install stable --profile minimal --component clippy,rustfmt"
                " && rustup default stable"
            )
        elif sid == "node-ts":
            steps[sid] = (
                "- uses: actions/setup-node@v7\n  with:\n    node-version: lts/*\n- run: corepack enable"
            )
        elif sid == "python":
            steps[sid] = "- uses: astral-sh/setup-uv@v10.4.2"
        elif sid == "jvm":
            steps[sid] = (
                "- uses: actions/setup-java@v6\n  with:\n    distribution: temurin\n"
                f'    java-version: "21"\n    cache: {stack.get("variant", "maven")}'
            )
    return "\n".join(steps.values())


SECURITY_CHECKS: Final = (
    "security / secrets",
    "security / sast",
    "security / iac",
    "security / licenses",
    "security / pins",
)


def spec_check_name(contract: Contract) -> str:
    """Nome estável do check: diretório do contrato ('api' na raiz); AsyncAPI ganha o sufixo ' (asyncapi)'."""
    parent = Path(contract.path).parent.as_posix()
    name = "api" if parent == "." else parent
    return name if contract.kind == "openapi" else f"{name} (asyncapi)"


SERVER_URL_RE: Final = re.compile(r"""["']?\burl["']?\s*:\s*["']?([^"'\s,}]+)""")


def api_base_path(spec: Path) -> str:
    """Path do primeiro `servers[].url` (ex.: https://api.x.com/v1 -> /v1), para o Schemathesis montar a URL."""
    try:
        text = spec.read_text(encoding="utf-8")
    except OSError:
        return ""
    _, sep, after = text.partition("servers")
    match = SERVER_URL_RE.search(after) if sep else None
    return urlparse(match.group(1)).path.rstrip("/") if match else ""


def has_platform_iac(project: Path) -> bool:
    return (project / "infra" / "terraform" / "platform" / "versions.tf").is_file()


GITHUB_APP_STEP: Final = """- name: Token da GitHub App (recomendado; permite que o CI rode nos PRs do agente)
  id: app-token
  if: vars.SQUAD_APP_CLIENT_ID != ''
  uses: actions/create-github-app-token@v3
  with:
    client-id: ${{ vars.SQUAD_APP_CLIENT_ID }}
    private-key: ${{ secrets.SQUAD_APP_PRIVATE_KEY }}"""


# Revisão de PR de dependência: changelogs e notas de versão só nestes domínios (sem WebFetch livre no CI).
REVIEW_WEBFETCH: Final = tuple(
    f"WebFetch(domain:{d})"
    for d in (
        "github.com", "raw.githubusercontent.com", "pypi.org", "www.npmjs.com", "registry.npmjs.org",
        "pkg.go.dev", "crates.io", "docs.rs", "central.sonatype.com", "repo1.maven.org",
    )
)  # fmt: skip


def ci_settings(stacks: list[dict[str, Any]], catalog: dict[str, Any], *, review: bool) -> dict[str, Any]:
    allow: list[str] = []
    for stack_id in dict.fromkeys(s["id"] for s in stacks):
        profile = catalog.get(stack_id)
        if profile is not None:
            allow += profile.raw.get("permissions", {}).get("allow", [])
    allow += GIT_READ
    deny = list(DENY_COMMON)
    if review:
        allow += ["Agent", "mcp__github_inline_comment__create_inline_comment", *REVIEW_WEBFETCH]
        deny += ["Edit", "Write", "MultiEdit", "NotebookEdit", "Bash(git commit *)", "Bash(git add *)"]
    else:
        allow += [
            "Agent",
            "Bash(git add *)",
            "Bash(git commit *)",
            "Bash(git restore *)",
            "Bash(mkdir -p .squad)",
        ]
    return {"permissions": {"allow": list(dict.fromkeys(allow)), "deny": deny}}


def release_please(stacks: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, str]]:
    multi = len(stacks) > 1
    packages = {}
    for stack in stacks:
        rtype = RELEASE_TYPES.get(stack["id"], "simple")
        if stack["id"] == "jvm" and stack.get("variant") == "gradle":
            rtype = "simple"
        packages[stack["path"]] = {
            "release-type": rtype,
            "component": stack["slug"],
            "include-component-in-tag": multi,
            "bump-minor-pre-major": True,
        }
    config = {
        "$schema": "https://raw.githubusercontent.com/googleapis/release-please/main/schemas/config.json",
        "packages": packages,
    }
    return config, {s["path"]: "0.0.0" for s in stacks}


# ----------------------------------------------------------------------------- arquivos
class FileWriter:
    def __init__(self, project: Path, report: Report, dry_run: bool) -> None:
        self.project, self.report, self.dry_run = project, report, dry_run

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.project).as_posix()

    def managed(self, rel: str, content: str, mode: int | None = None) -> None:
        path = self.project / rel
        if path.exists():
            current = path.read_text(encoding="utf-8")
            if MARKER not in current:
                self.report.kept.append(f"{rel} (sem marcador managed-by: mantido)")
                return
            if current == content:
                return
            self.report.updated.append(rel)
        else:
            self.report.created.append(rel)
        if not self.dry_run:
            atomic_write(path, content)
            if mode is not None:
                path.chmod(mode)

    def once(self, rel: str, content: str) -> None:
        path = self.project / rel
        if path.exists():
            self.report.kept.append(rel)
            return
        self.report.created.append(rel)
        if not self.dry_run:
            atomic_write(path, content)

    def ensure_line(self, rel: str, line: str) -> None:
        path = self.project / rel
        current = path.read_text(encoding="utf-8") if path.exists() else ""
        if line in current.splitlines():
            return
        self.report.updated.append(rel)
        if not self.dry_run:
            sep = "" if not current or current.endswith("\n") else "\n"
            atomic_write(path, f"{current}{sep}{line}\n")


def write_files(
    project: Path,
    state: dict[str, Any],
    *,
    marketplace_url: str,
    auth: str,
    default_branch: str,
    codeowner: str,
    report: Report,
    dry_run: bool,
) -> None:
    stacks = state["stacks"]
    catalog = load_catalog()
    shipped = [s for s in stacks if (project / s["path"] / "Dockerfile").is_file()]
    contracts = find_contracts(project)
    openapi_of = {c.slug: c.path for c in reversed(contracts) if c.kind == "openapi" and c.slug}
    matrix = json.dumps(
        [
            {
                "slug": s["slug"],
                "path": s["path"],
                "openapi": openapi_of.get(s["slug"], ""),
                "api_base": api_base_path(project / openapi_of[s["slug"]]) if s["slug"] in openapi_of else "",
            }
            for s in shipped
        ]
    )
    values = {
        "TOOLCHAIN_STEPS": toolchain_steps(stacks),
        "CLAUDE_AUTH": AUTH_LINES[auth],
        "MARKETPLACES": f"{OFFICIAL_MARKETPLACE}\n{marketplace_url}",
        "PLUGINS": "\n".join(PLUGINS),
        "APP_TOKEN_STEP": GITHUB_APP_STEP,
        "DEFAULT_BRANCH": default_branch,
        "MATRIX": matrix,
        "TRIVY_VERSION": TRIVY_VERSION,
        "K6_VERSION": K6_VERSION,
        "HELM_VERSION": HELM_VERSION,
        "SPECTRAL_VERSION": SPECTRAL_VERSION,
        "ASYNCAPI_CLI_VERSION": ASYNCAPI_CLI_VERSION,
        "SCHEMATHESIS_VERSION": SCHEMATHESIS_VERSION,
        "TERRAFORM_VERSION": TERRAFORM_VERSION,
        "TFLINT_VERSION": TFLINT_VERSION,
    }
    writer = FileWriter(project, report, dry_run)
    workflows = ["claude", "squad-implement", "squad-review", "pr-title", "deps", "evolution", "dora"]
    if shipped:
        workflows.append("delivery")
    else:
        report.notes.append(
            "Nenhum Dockerfile nas stacks: delivery.yml não foi gerado (rode bootstrap-stack)."
        )
    if contracts:
        values["SPECS"] = json.dumps(
            [{"name": spec_check_name(c), "spec": c.path, "kind": c.kind} for c in contracts]
        )
        values["SPEC_FILES"] = " ".join(c.path for c in contracts)
        workflows.append("contract")
    else:
        report.notes.append(
            "Nenhum contrato (openapi.* / asyncapi.*) encontrado: contract.yml não foi gerado. "
            "Use /dev-squad:api-design para criar o contrato antes do código."
        )
    if (project / "docs" / "product" / "requirements.json").is_file():
        workflows.append("traceability")
    if has_platform_iac(project):
        workflows.append("infra")
    for name in workflows:
        tpl = (TEMPLATES / "workflows" / f"{name}.yml").read_text(encoding="utf-8")
        writer.managed(f".github/workflows/{name}.yml", pin_uses(render(tpl, values)))

    for src in (
        "review-schema.json",
        "render_review.py",
        "traceability.py",
        "asyncapi_gate.py",
        "evolution.py",
        "dora.py",
    ):
        content = (TEMPLATES / "squad" / src).read_text(encoding="utf-8")
        if src.endswith(".json"):
            data = json.loads(content)
            data["$comment"] = f"{MARKER} (setup-github)"
            content = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        writer.managed(f".github/squad/{src}", content, 0o755 if src.endswith(".py") else None)
    for name, review in (("ci-implement-settings.json", False), ("ci-review-settings.json", True)):
        data = {"$comment": f"{MARKER} (setup-github)", **ci_settings(stacks, catalog, review=review)}
        writer.managed(f".github/squad/{name}", json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    for src in sorted((TEMPLATES / "ISSUE_TEMPLATE").glob("*.yml")):
        writer.managed(f".github/ISSUE_TEMPLATE/{src.name}", src.read_text(encoding="utf-8"))
    writer.managed(
        ".github/pull_request_template.md",
        (TEMPLATES / "pull_request_template.md").read_text(encoding="utf-8"),
    )
    writer.managed(
        "deploy/deploy.sh", (TEMPLATES / "deploy" / "deploy.sh").read_text(encoding="utf-8"), 0o755
    )

    writer.once(".github/CODEOWNERS", f"# Revisores obrigatórios por caminho.\n* @{codeowner}\n")
    if shipped:
        config, manifest = release_please(shipped)
        writer.once("release-please-config.json", json.dumps(config, indent=2) + "\n")
        writer.once(".release-please-manifest.json", json.dumps(manifest, indent=2) + "\n")
    writer.ensure_line(".gitignore", ".squad/")

    security_wf = project / ".github" / "workflows" / "security.yml"
    security_text = security_wf.read_text(encoding="utf-8") if security_wf.is_file() else ""
    # Só exige checks que o security.yml do projeto realmente produz (projetos antigos não têm os novos jobs).
    security_checks = [c for c in SECURITY_CHECKS if f"name: {c}" in security_text]
    report.required_checks = (
        [f"ci / {s['slug']}" for s in stacks]
        + security_checks
        + ([("contract / lint")] if contracts else [])
        + [f"contract / {spec_check_name(c)}" for c in contracts]
        + (["traceability"] if (project / "docs" / "product" / "requirements.json").is_file() else [])
        + (["infra / validate"] if has_platform_iac(project) else [])
        + ["evolution", "squad-review", "pr-title"]
    )


# ----------------------------------------------------------------------------- repositório
def _try(report: Report, label: str, fn: Any) -> Any:
    try:
        result = fn()
        report.remote.append(f"ok: {label}")
        return result
    except GhError as exc:
        report.notes.append(f"falhou: {label}: {exc}")
        return None


def configure_remote(
    gh: GitHub,
    repo: RepoInfo,
    report: Report,
    reviewer_id: int | None,
    auth: str,
    *,
    ruleset_on: bool = True,
    platform_iac: bool = False,
) -> None:
    base = f"/repos/{repo.full_name}"

    def upsert_label(name: str, color: str, desc: str) -> None:
        body = {"name": name, "color": color, "description": desc}
        try:
            gh.api("POST", f"{base}/labels", body)
        except GhError as exc:
            if exc.status != 422:
                raise
            gh.api("PATCH", f"{base}/labels/{quote(name, safe='')}", body)

    _try(report, f"{len(LABELS)} labels", lambda: [upsert_label(*label) for label in LABELS])
    _try(
        report,
        "merge: só squash (título do PR = commit), apagar branch após merge",
        lambda: gh.api(
            "PATCH",
            base,
            {
                "allow_squash_merge": True,
                "allow_merge_commit": False,
                "allow_rebase_merge": False,
                "delete_branch_on_merge": True,
                "squash_merge_commit_title": "PR_TITLE",
                "squash_merge_commit_message": "PR_BODY",
            },
        ),
    )
    _try(
        report,
        "GITHUB_TOKEN com permissão padrão read",
        lambda: gh.api(
            "PUT",
            f"{base}/actions/permissions/workflow",
            {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": False},
        ),
    )

    branch_policy = {"protected_branches": True, "custom_branch_policies": False}
    _try(
        report,
        "environment staging",
        lambda: gh.api("PUT", f"{base}/environments/staging", {"deployment_branch_policy": branch_policy}),
    )
    prod: dict[str, Any] = {"deployment_branch_policy": branch_policy}
    if reviewer_id is not None:
        prod["reviewers"] = [{"type": "User", "id": reviewer_id}]
    try:
        gh.api("PUT", f"{base}/environments/production", prod)
        report.remote.append(
            "ok: environment production" + (" com revisor obrigatório" if reviewer_id else "")
        )
    except GhError as exc:
        if reviewer_id is None:
            report.notes.append(f"falhou: environment production: {exc}")
        else:
            report.notes.append(
                "revisor obrigatório em produção indisponível neste plano/repositório "
                f"({exc}); produção criada sem aprovação: proteja manualmente."
            )
            _try(
                report,
                "environment production (sem revisor)",
                lambda: gh.api(
                    "PUT", f"{base}/environments/production", {"deployment_branch_policy": branch_policy}
                ),
            )

    if platform_iac:
        for env in ("staging", "production"):
            _try(
                report,
                f"environment platform-{env}-plan",
                lambda env=env: gh.api(
                    "PUT",
                    f"{base}/environments/platform-{env}-plan",
                    {"deployment_branch_policy": branch_policy},
                ),
            )
            apply_env: dict[str, Any] = {"deployment_branch_policy": branch_policy}
            if reviewer_id is not None:
                apply_env["reviewers"] = [{"type": "User", "id": reviewer_id}]
            _try(
                report,
                f"environment platform-{env}-apply" + (" com revisor obrigatório" if reviewer_id else ""),
                lambda env=env, body=apply_env: gh.api(
                    "PUT", f"{base}/environments/platform-{env}-apply", body
                ),
            )
        report.notes.append(
            "Terraform da plataforma: grave PLATFORM_KUBE_CONFIG (kubeconfig de admin em base64) nos environments "
            "platform-<amb>-plan e platform-<amb>-apply. Nunca reutilize o KUBE_CONFIG do deploy."
        )

    ruleset = {
        "name": RULESET_NAME,
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {"type": "required_linear_history"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 1,
                    "dismiss_stale_reviews_on_push": True,
                    "require_code_owner_review": False,
                    "require_last_push_approval": True,
                    "required_review_thread_resolution": True,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": True,
                    "required_status_checks": [{"context": c} for c in report.required_checks],
                },
            },
        ],
    }

    def apply_ruleset() -> None:
        existing = gh.api("GET", f"{base}/rulesets") or []
        current = next((r for r in existing if r.get("name") == RULESET_NAME), None)
        if current:
            gh.api("PUT", f"{base}/rulesets/{current['id']}", ruleset)
        else:
            gh.api("POST", f"{base}/rulesets", ruleset)

    if ruleset_on:
        _try(
            report,
            f"ruleset '{RULESET_NAME}' ({len(report.required_checks)} checks obrigatórios)",
            apply_ruleset,
        )
    else:
        report.notes.append(
            "ruleset não aplicado (--no-ruleset): rode de novo sem a flag após o merge dos workflows."
        )

    secrets = (
        _try(report, "leitura dos nomes de secrets", lambda: gh.api("GET", f"{base}/actions/secrets")) or {}
    )
    variables = (
        _try(report, "leitura dos nomes de variáveis", lambda: gh.api("GET", f"{base}/actions/variables"))
        or {}
    )
    secret_names = {s["name"] for s in secrets.get("secrets", [])}
    var_names = {v["name"] for v in variables.get("variables", [])}
    for name in (AUTH_SECRET[auth], "SQUAD_APP_PRIVATE_KEY"):
        if name not in secret_names:
            report.missing_secrets.append(name)
    for name in ("SQUAD_APP_CLIENT_ID", "DEPLOY_TARGET", "STAGING_URL"):
        if name not in var_names:
            report.missing_variables.append(name)
    # PRs do Dependabot só enxergam Dependabot secrets: sem a credencial lá, o squad-review (obrigatório) falha.
    dependabot = (
        _try(report, "leitura dos Dependabot secrets", lambda: gh.api("GET", f"{base}/dependabot/secrets"))
        or {}
    )
    if AUTH_SECRET[auth] not in {s["name"] for s in dependabot.get("secrets", [])}:
        report.missing_secrets.append(f"{AUTH_SECRET[auth]} (Dependabot secret)")
        report.notes.append(
            f"PRs do Dependabot não recebem Actions secrets: grave também `gh secret set {AUTH_SECRET[auth]} --app "
            "dependabot`, ou o squad-review desses PRs falha."
        )


# ----------------------------------------------------------------------------- CLI
def load_state(project: Path) -> dict[str, Any]:
    state_file = project / ".claude" / "stack.json"
    if not state_file.is_file():
        raise SetupError("`.claude/stack.json` não encontrado: rode /dev-squad:bootstrap-stack antes.")
    state = json.loads(state_file.read_text(encoding="utf-8"))
    if not state.get("stacks"):
        raise SetupError("Nenhuma stack ativa em .claude/stack.json.")
    return state


def run(args: argparse.Namespace, gh: GitHub | None = None) -> Report:
    project: Path = args.dir.resolve()
    if not re.fullmatch(r"https://[\w.-]+/[\w.-]+/[\w.-]+(\.git)?", args.marketplace_url):
        raise SetupError(
            "--marketplace-url deve ser a URL HTTPS do repositório do marketplace dev-workspace."
        )
    state = load_state(project)
    report = Report()

    repo: RepoInfo | None = None
    reviewer_login, reviewer_id = args.reviewer, None
    if not args.files_only:
        gh = gh or GhCli(str(project))
        repo = gh.repo()
        if reviewer_login is None:
            me = gh.api("GET", "/user")
            reviewer_login, reviewer_id = me["login"], int(me["id"])
        else:
            reviewer_id = int(gh.api("GET", f"/users/{quote(reviewer_login, safe='')}")["id"])
    default_branch = repo.default_branch if repo else args.default_branch
    if reviewer_login is None:
        raise SetupError("Com --files-only informe --reviewer <login> (usado no CODEOWNERS).")

    write_files(
        project,
        state,
        marketplace_url=args.marketplace_url,
        auth=args.auth,
        default_branch=default_branch,
        codeowner=reviewer_login,
        report=report,
        dry_run=args.dry_run,
    )
    if repo is not None and gh is not None:
        if args.dry_run:
            report.notes.append(f"dry-run: configuração remota de {repo.full_name} não aplicada")
        else:
            configure_remote(
                gh,
                repo,
                report,
                reviewer_id,
                args.auth,
                ruleset_on=not args.no_ruleset,
                platform_iac=has_platform_iac(project),
            )
            if repo.private:
                report.notes.append(
                    "Repositório privado: rulesets e revisores de environment dependem do plano do GitHub; "
                    "confira os itens 'falhou' acima."
                )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dir", type=Path, default=Path.cwd())
    parser.add_argument("--marketplace-url", required=True)
    parser.add_argument("--auth", choices=sorted(AUTH_LINES), default="oauth")
    parser.add_argument("--reviewer", help="login aprovador de produção/CODEOWNERS (padrão: usuário do gh)")
    parser.add_argument("--files-only", action="store_true", help="não chama a API do GitHub")
    parser.add_argument("--default-branch", default="main", help="usado com --files-only")
    parser.add_argument(
        "--no-ruleset", action="store_true", help="não aplica a proteção de branch (1ª etapa)"
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = run(args)
    except (SetupError, BootstrapError, GhError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
    else:
        for label, items in (
            ("criado", report.created),
            ("atualizado", report.updated),
            ("mantido", report.kept),
        ):
            for item in dict.fromkeys(items):
                print(f"{label}: {item}")
        for item in report.remote:
            print(f"github: {item}")
        if report.missing_secrets:
            print("secrets ausentes: " + ", ".join(report.missing_secrets))
        if report.missing_variables:
            print("variáveis ausentes: " + ", ".join(report.missing_variables))
        for note in report.notes:
            print(f"nota: {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
