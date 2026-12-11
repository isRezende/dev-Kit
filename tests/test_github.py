"""Testes da integração GitHub (setup_github, sync_github, render_review) com um GitHub falso."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "dev-squad"
sys.path.insert(0, str(PLUGIN / "scripts"))

import bootstrap_stack as bs  # noqa: E402
import setup_github as sg  # noqa: E402
import sync_github as sy  # noqa: E402
from gh_client import GhError, RepoInfo  # noqa: E402

yaml = pytest.importorskip("yaml")
URL = "https://github.com/acme/dev-workspace.git"


class FakeGh:
    """GitHub em memória: registra chamadas e simula issues, milestones, labels e rulesets."""

    def __init__(self, *, sub_issues_ok: bool = True, env_reviewers_ok: bool = True) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.issues: dict[int, dict[str, Any]] = {}
        self.milestones: list[dict[str, Any]] = []
        self.labels: set[str] = set()
        self.rulesets: list[dict[str, Any]] = []
        self.sub_issues_ok = sub_issues_ok
        self.env_reviewers_ok = env_reviewers_ok
        self.dependabot_secrets: list[str] = ["CLAUDE_CODE_OAUTH_TOKEN"]

    def repo(self) -> RepoInfo:
        return RepoInfo("acme", "conciliapay", "main", private=False)

    def api(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        self.calls.append((method, path, payload))
        base = "/repos/acme/conciliapay"
        if path == "/user":
            return {"login": "ana", "id": 42}
        if method == "POST" and path == f"{base}/labels":
            if payload["name"] in self.labels:
                raise GhError("already_exists", 422)
            self.labels.add(payload["name"])
            return payload
        reviewers_put = (
            method == "PUT" and path == f"{base}/environments/production" and "reviewers" in payload
        )
        if reviewers_put and not self.env_reviewers_ok:
            raise GhError("HTTP 422 reviewers not available", 422)
        if method == "GET" and path == f"{base}/rulesets":
            return self.rulesets
        if method == "POST" and path == f"{base}/rulesets":
            self.rulesets.append({"id": 7, **payload})
            return self.rulesets[-1]
        if method == "GET" and path.endswith("/actions/secrets"):
            return {"secrets": [{"name": "CLAUDE_CODE_OAUTH_TOKEN"}]}
        if method == "GET" and path.endswith("/dependabot/secrets"):
            return {"secrets": [{"name": n} for n in self.dependabot_secrets]}
        if method == "GET" and path.endswith("/actions/variables"):
            return {"variables": []}
        if method == "POST" and path == f"{base}/milestones":
            number = len(self.milestones) + 1
            self.milestones.append({"number": number, "title": payload["title"]})
            return {"number": number, "html_url": f"https://x/m/{number}"}
        if method == "POST" and path == f"{base}/issues":
            number = 100 + len(self.issues)
            self.issues[number] = {"id": 9000 + number, "number": number, **payload}
            return {"number": number, "id": 9000 + number, "html_url": f"https://x/i/{number}"}
        if method == "GET" and path.startswith("/search/issues"):
            return {"items": []}
        if method == "POST" and path.endswith("/sub_issues"):
            if not self.sub_issues_ok:
                raise GhError("HTTP 404 Not Found", 404)
            return {}
        if method == "GET" and "/issues/" in path:
            return self.issues[int(path.rsplit("/", 1)[1])]
        if method == "PATCH" and "/issues/" in path:
            self.issues[int(path.rsplit("/", 1)[1])].update(payload)
            return {}
        return {}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    catalog = bs.load_catalog()
    specs = [bs.parse_spec(s, catalog) for s in ("go@services/conciliador", "python@ml")]
    bs.bootstrap(tmp_path, specs, catalog)
    return tmp_path


def setup_args(project: Path, **kw: Any) -> argparse.Namespace:
    base = {
        "dir": project, "marketplace_url": URL, "auth": "oauth", "reviewer": None,
        "files_only": False, "default_branch": "main", "dry_run": False, "json": True, "no_ruleset": False,
    }  # fmt: skip
    base.update(kw)
    return argparse.Namespace(**base)


# ------------------------------------------------------------------ setup_github
def test_setup_generates_valid_workflows(project: Path) -> None:
    gh = FakeGh()
    report = sg.run(setup_args(project), gh)
    wf = project / ".github" / "workflows"
    for name in ("claude", "squad-implement", "squad-review", "pr-title", "delivery"):
        doc = yaml.safe_load((wf / f"{name}.yml").read_text())
        assert "jobs" in doc, name
        assert "{{" not in (wf / f"{name}.yml").read_text().replace("${{", "").replace("'{{json", ""), name

    implement = yaml.safe_load((wf / "squad-implement.yml").read_text())
    steps = implement["jobs"]["implement"]["steps"]
    claude = next(s for s in steps if s.get("uses", "").startswith("anthropics/claude-code-action"))
    assert claude["with"]["prompt"].startswith("/dev-squad:implement-issue")
    assert URL in claude["with"]["plugin_marketplaces"]
    assert "claude_code_oauth_token" in claude["with"]
    assert any(s.get("uses", "").startswith("actions/setup-go") for s in steps)
    assert any(s.get("uses", "").startswith("astral-sh/setup-uv") for s in steps)

    delivery = yaml.safe_load((wf / "delivery.yml").read_text())
    matrix = delivery["jobs"]["build"]["strategy"]["matrix"]["include"]
    assert {m["slug"] for m in matrix} == {"go-services-conciliador", "python-ml"}
    assert delivery["jobs"]["production"]["environment"] == "production"

    ruleset = gh.rulesets[0]
    checks = next(r for r in ruleset["rules"] if r["type"] == "required_status_checks")
    contexts = {c["context"] for c in checks["parameters"]["required_status_checks"]}
    assert {"ci / go-services-conciliador", "ci / python-ml", "squad-review", "pr-title"} <= contexts
    pr_rule = next(r for r in ruleset["rules"] if r["type"] == "pull_request")
    assert pr_rule["parameters"]["require_last_push_approval"] is True
    assert report.missing_secrets == ["SQUAD_APP_PRIVATE_KEY"]
    assert set(report.missing_variables) == {"SQUAD_APP_CLIENT_ID", "DEPLOY_TARGET", "STAGING_URL"}
    assert ".squad/" in (project / ".gitignore").read_text()


def test_required_check_names_match_generated_jobs(project: Path) -> None:
    report = sg.run(setup_args(project), FakeGh())
    names: set[str] = set()
    for path in (project / ".github" / "workflows").glob("*.yml"):
        for job in yaml.safe_load(path.read_text())["jobs"].values():
            name = job.get("name", "")
            names.add(name.replace("{{SLUG}}", ""))
    for check in report.required_checks:
        assert check in names, f"check obrigatório sem job correspondente: {check}"


def test_ci_settings_least_privilege(project: Path) -> None:
    sg.run(setup_args(project, files_only=True, reviewer="ana"))
    impl = json.loads((project / ".github/squad/ci-implement-settings.json").read_text())["permissions"]
    review = json.loads((project / ".github/squad/ci-review-settings.json").read_text())["permissions"]
    for perms in (impl, review):
        assert "Bash(git push *)" in perms["deny"] and "Bash(gh *)" in perms["deny"]
    assert "Bash(git commit *)" in impl["allow"] and "Bash(go test *)" in impl["allow"]
    assert "Edit" in review["deny"] and "Bash(git commit *)" in review["deny"]


def test_setup_is_idempotent_and_respects_owned_files(project: Path) -> None:
    sg.run(setup_args(project), FakeGh())
    owned = project / ".github/workflows/pr-title.yml"
    owned.write_text("name: meu\n")
    gh = FakeGh()
    gh.rulesets = [{"id": 7, "name": sg.RULESET_NAME}]
    report = sg.run(setup_args(project), gh)
    assert owned.read_text() == "name: meu\n"
    assert report.created == []
    assert any(m == "PUT" and p.endswith("/rulesets/7") for m, p, _ in gh.calls)
    manifest = json.loads((project / ".release-please-manifest.json").read_text())
    assert manifest == {"services/conciliador": "0.0.0", "ml": "0.0.0"}


def test_setup_falls_back_when_env_reviewers_unavailable(project: Path) -> None:
    report = sg.run(setup_args(project), FakeGh(env_reviewers_ok=False))
    assert any("revisor obrigatório em produção indisponível" in n for n in report.notes)
    assert "ok: environment production (sem revisor)" in report.remote


def test_no_ruleset_and_dry_run(project: Path) -> None:
    gh = FakeGh()
    report = sg.run(setup_args(project, no_ruleset=True), gh)
    assert gh.rulesets == []
    assert any("--no-ruleset" in n for n in report.notes)
    other = project.parent / "other"
    other.mkdir()
    catalog = bs.load_catalog()
    bs.bootstrap(other, [bs.parse_spec("rust", catalog)], catalog)
    gh2 = FakeGh()
    sg.run(setup_args(other, dry_run=True), gh2)
    assert not (other / ".github/workflows/squad-implement.yml").exists()
    assert all(method == "GET" for method, _, _ in gh2.calls)


def test_setup_requires_stack_and_valid_url(tmp_path: Path, project: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(sg.SetupError):
        sg.run(setup_args(empty, files_only=True, reviewer="ana"))
    with pytest.raises(sg.SetupError):
        sg.run(setup_args(project, marketplace_url="git@github.com:x/y.git", files_only=True, reviewer="ana"))


# ------------------------------------------------------------------ sync_github
BACKLOG = {
    "version": 1,
    "milestones": [
        {
            "key": "M1",
            "title": "Walking skeleton",
            "due_on": "2027-01-31",
            "epics": [
                {
                    "key": "E1",
                    "title": "Ingestão ponta a ponta",
                    "tasks": [
                        {
                            "key": "T2",
                            "title": "Webhook HMAC",
                            "acceptance": ["Dado assinatura inválida, então 401"],
                            "role": "senior-engineer",
                            "size": "M",
                            "depends_on": ["T1"],
                        },
                        {
                            "key": "T1",
                            "title": "Esqueleto api-ingest",
                            "acceptance": ["Dado GET /health, então 200"],
                            "role": "sre-platform",
                            "size": "P",
                            "depends_on": [],
                        },
                    ],
                }
            ],
        }
    ],
}


def test_backlog_validation_reports_all_errors() -> None:
    bad = json.loads(json.dumps(BACKLOG))
    task = bad["milestones"][0]["epics"][0]["tasks"][0]
    task.update(role="dev", size="XL", acceptance=[], depends_on=["T9"])
    with pytest.raises(sy.BacklogError) as exc:
        sy.parse_backlog(bad)
    message = str(exc.value)
    for fragment in ("role inválido", "size deve ser", "critério de aceite", "inexistente 'T9'"):
        assert fragment in message


def test_backlog_detects_cycle() -> None:
    cyc = json.loads(json.dumps(BACKLOG))
    cyc["milestones"][0]["epics"][0]["tasks"][1]["depends_on"] = ["T2"]
    with pytest.raises(sy.BacklogError, match="circular"):
        sy.parse_backlog(cyc)


def test_sync_creates_in_dependency_order_and_links(tmp_path: Path) -> None:
    gh = FakeGh()
    syncer = sy.Syncer(gh, "acme/conciliapay", tmp_path, sy.Report(), dry_run=False)
    report = sy.sync(sy.parse_backlog(BACKLOG), syncer)

    created = [p["title"] for m, path, p in gh.calls if m == "POST" and path.endswith("/issues")]
    assert created == ["Ingestão ponta a ponta", "Esqueleto api-ingest", "Webhook HMAC"]
    webhook = next(i for i in gh.issues.values() if i["title"] == "Webhook HMAC")
    t1_number = next(n for n, i in gh.issues.items() if i["title"] == "Esqueleto api-ingest")
    assert f"- [ ] #{t1_number}" in webhook["body"]
    assert set(webhook["labels"]) == {"type:task", "role:senior-engineer", "size:M"}
    assert "<!-- dev-squad:key=T2 -->" in webhook["body"]
    assert report.linked == 2
    sub_calls = [p for m, path, p in gh.calls if path.endswith("/sub_issues")]
    assert all(isinstance(p["sub_issue_id"], int) and p["sub_issue_id"] > 9000 for p in sub_calls)

    again = sy.sync(
        sy.parse_backlog(BACKLOG), sy.Syncer(gh, "acme/conciliapay", tmp_path, sy.Report(), False)
    )
    assert again.created == [] and len(again.existing) == 4


def test_sync_falls_back_to_tasklist(tmp_path: Path) -> None:
    gh = FakeGh(sub_issues_ok=False)
    report = sy.sync(
        sy.parse_backlog(BACKLOG), sy.Syncer(gh, "acme/conciliapay", tmp_path, sy.Report(), False)
    )
    assert report.fallback_tasklists == ["E1"]
    epic = next(i for i in gh.issues.values() if i["title"] == "Ingestão ponta a ponta")
    assert "## Tarefas" in epic["body"]


def test_sync_dry_run_offline_via_cli(tmp_path: Path) -> None:
    (tmp_path / "docs/plan").mkdir(parents=True)
    (tmp_path / "docs/plan/backlog.json").write_text(json.dumps(BACKLOG))
    proc = subprocess.run(
        [sys.executable, str(PLUGIN / "scripts/sync_github.py"), "--dir", str(tmp_path), "--dry-run"],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin"},
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "[dry-run] criado: T2" in proc.stdout
    assert not (tmp_path / "docs/plan/github-map.json").exists()


# ------------------------------------------------------------------ render_review
RENDER = PLUGIN / "github" / "squad" / "render_review.py"


def _render(tmp_path: Path, payload: Any) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "r.json"
    path.write_text(payload if isinstance(payload, str) else json.dumps(payload))
    return subprocess.run(
        [sys.executable, str(RENDER), str(path)], capture_output=True, text=True, check=False
    )


def test_render_review_blocks_on_blocking_finding(tmp_path: Path) -> None:
    proc = _render(
        tmp_path,
        {
            "verdict": "approved_with_notes",
            "summary": "ok",
            "checks": [{"name": "test", "status": "pass"}],
            "findings": [
                {"severity": "suggestion", "roles": ["tech-lead"], "file": "a.go", "title": "x", "fix": "y"},
                {
                    "severity": "blocking",
                    "roles": ["security-engineer"],
                    "file": "w.go",
                    "line": 48,
                    "title": "HMAC não constant-time | risco",
                    "fix": "hmac.Equal",
                },
            ],
        },
    )
    assert proc.returncode == 1
    assert proc.stdout.index("Bloqueante") < proc.stdout.index("Sugestão")
    assert "`w.go:48`" in proc.stdout and "\\|" in proc.stdout


@pytest.mark.parametrize(
    ("payload", "rc"),
    [
        ({"verdict": "approved", "summary": "ok", "checks": [], "findings": []}, 0),
        (
            {
                "verdict": "approved",
                "summary": "ok",
                "checks": [{"name": "lint", "status": "fail"}],
                "findings": [],
            },
            1,
        ),
        ("", 1),
        ("{not json", 1),
    ],
)
def test_render_review_exit_codes(tmp_path: Path, payload: Any, rc: int) -> None:
    proc = _render(tmp_path, payload)
    assert proc.returncode == rc
    assert "<!-- dev-squad:squad-review -->" in proc.stdout


def test_review_schema_matches_renderer() -> None:
    schema = json.loads((PLUGIN / "github/squad/review-schema.json").read_text())
    assert set(schema["properties"]["verdict"]["enum"]) == {
        "approved",
        "approved_with_notes",
        "changes_requested",
    }
    sev = schema["properties"]["findings"]["items"]["properties"]["severity"]["enum"]
    assert set(sev) == {"blocking", "important", "suggestion"}


def test_deploy_script_rejects_mutable_tags(tmp_path: Path) -> None:
    proc = subprocess.run(
        ["bash", str(PLUGIN / "github/deploy/deploy.sh"), "staging", "ghcr.io/a/b:latest", "svc"],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "DEPLOY_TARGET": "kubernetes"},
        check=False,
    )
    assert proc.returncode == 2 and "digest" in proc.stdout
