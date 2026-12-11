"""Onda 5: dependências, dívida técnica, descontinuações, métricas DORA e custo (OpenCost)."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "dev-squad"
SQUAD = PLUGIN / "github" / "squad"
sys.path.insert(0, str(PLUGIN / "scripts"))
sys.path.insert(0, str(SQUAD))

import action_pins as ap  # noqa: E402
import bootstrap_stack as bs  # noqa: E402
import dora  # noqa: E402
import evolution as ev  # noqa: E402
import platform_iac as pi  # noqa: E402
import setup_github as sg  # noqa: E402
from test_github import URL, FakeGh  # noqa: E402

yaml = pytest.importorskip("yaml")
hcl2 = pytest.importorskip("hcl2")
jsonschema = pytest.importorskip("jsonschema")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    catalog = bs.load_catalog()
    bs.bootstrap(tmp_path, [bs.parse_spec(s, catalog) for s in ("go@services/api", "node-ts@web")], catalog)
    return tmp_path


def _args(project: Path) -> argparse.Namespace:
    return argparse.Namespace(
        dir=project, marketplace_url=URL, auth="oauth", reviewer=None, files_only=False,
        default_branch="main", dry_run=False, json=True, no_ruleset=False,
    )  # fmt: skip


# ------------------------------------------------------------------ dependabot + workflows
def test_dependabot_conventional_titles_and_cooldown(project: Path) -> None:
    doc = yaml.safe_load((project / ".github/dependabot.yml").read_text())
    by_eco = {u["package-ecosystem"]: u for u in doc["updates"]}
    for upd in doc["updates"]:
        assert upd["commit-message"] == {
            "prefix": "chore",
            "include": "scope",
        }  # "chore(deps): ..." passa no pr-title
        assert upd["labels"] == ["dependencies"]
        for group in upd["groups"]:
            assert group[0].isalpha() and group[-1].isalpha()  # regra do identificador de grupo
    assert by_eco["npm"]["cooldown"] == {"default-days": 7}
    assert by_eco["github-actions"]["cooldown"] == {"default-days": 7}
    assert "cooldown" not in by_eco["gomod"]


def test_setup_generates_evolution_workflows(project: Path) -> None:
    gh = FakeGh()
    report = sg.run(_args(project), gh)
    wf = project / ".github/workflows"
    for name in ("deps", "evolution", "dora"):
        text = (wf / f"{name}.yml").read_text()
        assert ap.unpinned(text) == [], name
    assert "evolution" in report.required_checks
    assert "deps / triage" not in report.required_checks  # só roda em PR do Dependabot
    deps = yaml.safe_load((wf / "deps.yml").read_text())
    job = deps["jobs"]["triage"]
    assert job["if"] == "github.event.pull_request.user.login == 'dependabot[bot]'"
    automerge = next(s for s in job["steps"] if "merge" in s.get("run", ""))
    assert "vars.DEPS_AUTOMERGE" in automerge["if"] and "--auto --squash" in automerge["run"]
    dora_wf = yaml.safe_load((wf / "dora.yml").read_text())
    assert dora_wf["permissions"] == {"contents": "read", "deployments": "read", "issues": "write"}
    for script in ("evolution.py", "dora.py"):
        assert (project / ".github/squad" / script).read_text() == (SQUAD / script).read_text()
    created = {p["name"] for m, path, p in gh.calls if m == "POST" and path.endswith("/labels")}
    assert {
        "incident",
        "causa:deploy",
        "deps:major",
        "deps:prod",
        "contrato-revisado",
        "role:ux-designer",
    } <= created
    review = json.loads((project / ".github/squad/ci-review-settings.json").read_text())
    allow = review["permissions"]["allow"]
    assert "WebFetch(domain:pypi.org)" in allow
    assert "WebFetch" not in allow  # nunca WebFetch livre


def test_missing_dependabot_secret_is_reported(project: Path) -> None:
    gh = FakeGh()
    gh.dependabot_secrets = []
    report = sg.run(_args(project), gh)
    assert "CLAUDE_CODE_OAUTH_TOKEN (Dependabot secret)" in report.missing_secrets
    assert any("--app dependabot" in n for n in report.notes)


# ------------------------------------------------------------------ dívida técnica
TODAY = date(2027, 3, 1)
DEBT = {
    "version": 1,
    "items": [
        {"id": "DEBT-001", "title": "Retry manual no cliente da adquirente", "kind": "code", "interest": 4,
         "principal": 2, "owner": "@pag", "created": "2027-01-10", "status": "open"},
        {"id": "DEBT-002", "title": "Monólito de relatórios", "kind": "architecture", "interest": 3,
         "principal": 5, "owner": "@pag", "status": "planned", "issue": 88},
        {"id": "DEBT-003", "title": "Mock global no teste", "kind": "test", "interest": 2, "principal": 1,
         "owner": "@qa", "status": "paid"},
    ],
}  # fmt: skip


def _evo(tmp_path: Path, debt: dict[str, Any] | None = None, deps: dict[str, Any] | None = None) -> Path:
    (tmp_path / "docs/evolution").mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs/evolution/debt.json").write_text(json.dumps(debt or DEBT))
    if deps is not None:
        (tmp_path / "docs/evolution/deprecations.json").write_text(json.dumps(deps))
    (tmp_path / "svc").mkdir(exist_ok=True)
    (tmp_path / "svc/client.go").write_text(
        "package svc\n// TODO(DEBT-001): trocar por política de retry\n// FIXME sem registro\n"
    )
    return tmp_path


def test_debt_ranking_and_markers(tmp_path: Path) -> None:
    report = ev.analyze(_evo(tmp_path), TODAY)
    assert report.errors == []
    assert [d["id"] for d in report.debt] == ["DEBT-001", "DEBT-002", "DEBT-003"]  # 4/2 > 3/5; pago no fim
    assert report.debt[0]["score"] == 2 and report.debt[0]["markers"] == ["svc/client.go:2"]
    assert report.untracked_markers == 1
    md = ev.render_markdown(report)
    assert "DEBT-002 (#88)" in md and "DEBT-003" not in md


def test_debt_marker_errors(tmp_path: Path) -> None:
    project = _evo(tmp_path)
    (project / "svc/old.py").write_text("# TODO(DEBT-003): já pago\n# HACK(DEBT-404): fantasma\n")
    errors = ev.analyze(project, TODAY).errors
    assert any("DEBT-003 está pago" in e for e in errors)
    assert any("DEBT-404" in e and "não existe" in e for e in errors)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d["items"][0].update(interest=9), "interest"),
        (lambda d: d["items"][0].update(kind="vibes"), "kind"),
        (lambda d: d["items"][1].update(id="DEBT-001"), "duplicado"),
        (lambda d: d["items"][0].update(owner=""), "owner"),
        (lambda d: d["items"][0].update(created="ontem"), "data inválida"),
    ],
)
def test_debt_validation(tmp_path: Path, mutate: Any, message: str) -> None:
    debt = json.loads(json.dumps(DEBT))
    mutate(debt)
    assert any(message in e for e in ev.analyze(_evo(tmp_path, debt), TODAY).errors)


# ------------------------------------------------------------------ descontinuações
OPENAPI = """openapi: 3.1.0
info: {title: x, version: 1.0.0}
paths:
  /relatorios:
    get:
      operationId: listarRelatorios
      deprecated: true
      x-sunset: "2027-07-15"
      responses: {"200": {description: ok}}
  /relatorios/{id}:
    get:
      operationId: obterRelatorio
      responses: {"200": {description: ok}}
"""
DEPS = {
    "version": 1,
    "items": [
        {"id": "DEP-001", "what": "GET /v1/relatorios", "kind": "api-operation", "replacement": "GET /v2/relatorios",
         "owner": "@pag", "deprecated_on": "2027-01-15", "sunset_on": "2027-07-15", "status": "deprecated",
         "operation_ids": ["listarRelatorios"]},
    ],
}  # fmt: skip


def _with_api(tmp_path: Path, deps: dict[str, Any], openapi: str = OPENAPI) -> Path:
    project = _evo(tmp_path, deps=deps)
    (project / "svc/api").mkdir(parents=True, exist_ok=True)
    (project / "svc/api/openapi.yaml").write_text(openapi)
    return project


def test_deprecation_consistent_with_openapi(tmp_path: Path) -> None:
    report = ev.analyze(_with_api(tmp_path, DEPS), TODAY)
    assert report.errors == []
    assert report.deprecations[0]["days_left"] == (date(2027, 7, 15) - TODAY).days
    assert "GET /v1/relatorios" in ev.render_markdown(report)


def test_sunset_overdue_and_warning_window(tmp_path: Path) -> None:
    project = _with_api(tmp_path, DEPS)
    assert any("sunset vencido" in e for e in ev.analyze(project, date(2027, 7, 16)).errors)
    assert any("sunset em 10 dia" in w for w in ev.analyze(project, date(2027, 7, 5)).warnings)


def test_openapi_and_register_must_agree(tmp_path: Path) -> None:
    project = _with_api(tmp_path, {"version": 1, "items": []})
    assert any(
        "listarRelatorios está deprecated sem registro" in e for e in ev.analyze(project, TODAY).errors
    )
    wrong = json.loads(json.dumps(DEPS))
    wrong["items"][0]["sunset_on"] = "2027-08-01"
    project = _with_api(tmp_path, wrong)
    assert any("x-sunset: 2027-08-01" in e for e in ev.analyze(project, TODAY).errors)
    removed = json.loads(json.dumps(DEPS))
    removed["items"][0]["status"] = "removed"
    assert any("ainda está em" in e for e in ev.analyze(_with_api(tmp_path, removed), TODAY).errors)


def test_deprecation_validation(tmp_path: Path) -> None:
    bad = json.loads(json.dumps(DEPS))
    bad["items"][0].update(sunset_on="2026-01-01", replacement="", kind="endpoint")
    errors = ev.analyze(_with_api(tmp_path, bad), TODAY).errors
    assert any("antes de deprecated_on" in e for e in errors)
    assert any("replacement é obrigatório" in e for e in errors)
    assert any("kind deve ser" in e for e in errors)


def test_evolution_cli(tmp_path: Path) -> None:
    project = _with_api(tmp_path, DEPS)
    assert ev.main(["--dir", str(project), "--write", "--today", "2027-03-01"]) == 0
    assert ev.MARKER in (project / ev.OUT_FILE).read_text()
    assert ev.main(["--dir", str(project), "--check", "--today", "2027-08-01"]) == 1
    assert ev.main(["--dir", str(tmp_path / "vazio"), "--check"]) == 0  # sem registros: nada a validar


SPECTRAL = shutil.which("spectral")


@pytest.mark.skipif(SPECTRAL is None, reason="spectral ausente")
def test_spectral_requires_sunset_on_deprecated(tmp_path: Path) -> None:
    ruleset = PLUGIN / "api-templates" / "spectral.yaml"
    spec = yaml.safe_load((PLUGIN / "api-templates" / "openapi.yaml").read_text().replace("__", "x"))
    spec["paths"]["/exemplos"]["get"]["deprecated"] = True
    (tmp_path / "o.yaml").write_text(yaml.safe_dump(spec))
    cmd = [SPECTRAL, "lint", str(tmp_path / "o.yaml"), "--ruleset", str(ruleset), "-f", "json", "--quiet"]
    out = subprocess.run(cmd, capture_output=True, text=True)
    assert "squad-deprecacao-com-sunset" in {r["code"] for r in json.loads(out.stdout)}
    spec["paths"]["/exemplos"]["get"]["x-sunset"] = "2027-07-15"
    (tmp_path / "o.yaml").write_text(yaml.safe_dump(spec))
    out = subprocess.run(cmd, capture_output=True, text=True)
    assert "squad-deprecacao-com-sunset" not in {r["code"] for r in json.loads(out.stdout or "[]")}


# ------------------------------------------------------------------ DORA
NOW = datetime(2027, 3, 29, 12, tzinfo=UTC)


def iso(d: datetime) -> str:
    return d.isoformat().replace("+00:00", "Z")


class FakeApi:
    """Deployments (do mais novo para o mais antigo), statuses, compare e issues."""

    def __init__(self) -> None:
        self.deploys: list[dict[str, Any]] = []
        self.statuses: dict[int, dict[str, Any]] = {}
        self.commits: dict[str, datetime] = {}
        self.messages: dict[str, str] = {}
        self.order: list[str] = []
        self.issues: list[dict[str, Any]] = []

    def deploy(
        self, sha: str, at: datetime, state: str, committed: datetime, message: str = "feat: x"
    ) -> None:
        did = len(self.deploys) + 1
        self.deploys.insert(0, {"id": did, "sha": sha, "created_at": iso(at - timedelta(minutes=10))})
        self.statuses[did] = {"state": state, "created_at": iso(at)}
        if sha not in self.commits:
            self.commits[sha] = committed
            self.messages[sha] = message
            self.order.append(sha)

    def __call__(self, path: str) -> Any:
        if "/deployments?" in path:
            return self.deploys if "page=1" in path else []
        if "/statuses" in path:
            return [self.statuses[int(path.split("/deployments/")[1].split("/")[0])]]
        if "/compare/" in path:
            base, head = path.split("/compare/")[1].split("...")
            idx = self.order.index
            shas = self.order[idx(base) + 1 : idx(head) + 1]
            return {"commits": [{"sha": s, "commit": {"committer": {"date": iso(self.commits[s])},
                                                      "message": self.messages[s]}} for s in shas]}  # fmt: skip
        if "/issues?" in path:
            return self.issues if "page=1" in path else []
        raise AssertionError(path)


def test_dora_metrics() -> None:
    api = FakeApi()
    d = NOW - timedelta(days=40)
    api.deploy("s0", d, "success", d - timedelta(hours=5))  # período anterior
    d1 = NOW - timedelta(days=20)
    api.deploy("s1", d1, "success", d1 - timedelta(hours=10))
    api.deploy("s1", d1 + timedelta(minutes=1), "success", d1)  # 2º serviço do mesmo commit: conta uma vez
    d2 = NOW - timedelta(days=10)
    api.deploy("s2", d2, "failure", d2 - timedelta(hours=2))
    d3 = NOW - timedelta(days=9)
    api.deploy("s3", d3, "success", d3 - timedelta(hours=4), message="fix: corrige webhook (#7)")
    api.issues = [
        {"number": 7, "labels": [{"name": "incident"}, {"name": "causa:deploy"}],
         "created_at": iso(d2 + timedelta(minutes=5)), "closed_at": iso(d2 + timedelta(hours=6))},
    ]  # fmt: skip
    report = dora.build_report(api, "acme/x", "production", 28, now=NOW)
    cur = report.current
    assert cur.deploys_ok == 2 and cur.deploys_failed == 1
    assert cur.deploys_per_week == 0.5
    # lead time: s1 ~10 h (o evento do commit vale no último job, 1 min depois); no deploy de s3 entram s2
    # (falhou antes; commitado 26 h antes) e s3 (4 h) -> mediana de [10.02, 26, 4]
    assert cur.lead_time_hours_median == 10.02
    assert cur.lead_time_hours_p90 == 26.0
    assert cur.change_fail_rate == round((1 + 1) / 3, 4)  # 1 deploy falhou + 1 incidente causa:deploy
    assert cur.recovery_hours_median == 14.96  # mediana de [24 h (falha -> próximo ok), 5,92 h (incidente)]
    assert cur.rework_rate == 0.5  # s3 cita o incidente #7
    md = dora.render_markdown(report)
    assert dora.MARKER in md and "Taxa de falha de mudança" in md


def test_dora_without_deploys_has_note() -> None:
    api = FakeApi()
    report = dora.build_report(api, "acme/x", "production", 28, now=NOW)
    assert report.current.deploys_ok == 0 and report.current.change_fail_rate is None
    assert report.notes


# ------------------------------------------------------------------ custo
def test_opencost_in_platform_terraform(project: Path) -> None:
    pi.generate(project, charts=True, terraform=True)
    main_tf = (project / "infra/terraform/platform/main.tf").read_text()
    assert 'chart            = "opencost"' in main_tf
    assert '"kube-prometheus-stack-prometheus"' in main_tf
    assert (
        pi.CHART_VERSIONS["__OPENCOST_VERSION__"]
        in (project / "infra/terraform/platform/variables.tf").read_text()
    )
    with (project / "infra/terraform/platform/main.tf").open() as fh:
        hcl2.load(fh)


def test_chart_cost_labels_are_optional_and_validated(project: Path) -> None:
    pi.generate(project, charts=True, terraform=False)
    base = project / "deploy/helm/go-services-api"
    schema = json.loads((base / "values.schema.json").read_text())
    values = yaml.safe_load((base / "values.yaml").read_text())
    jsonschema.validate(values, schema)  # team/costCenter vazios são válidos
    jsonschema.validate({**values, "team": "pagamentos", "costCenter": "CC-1020"}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**values, "team": "Time Pagamentos"}, schema)
    helpers = (base / "templates/_helpers.tpl").read_text()
    assert "dev-squad/team" in helpers and "dev-squad/cost-center" in helpers
