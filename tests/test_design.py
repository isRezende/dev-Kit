"""Onda 4: API-first (contratos, Spectral, asyncapi gate, Schemathesis no staging) e rastreabilidade."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "dev-squad"
SQUAD = PLUGIN / "github" / "squad"
FIXTURES = Path(__file__).parent / "fixtures" / "asyncapi"
sys.path.insert(0, str(PLUGIN / "scripts"))
sys.path.insert(0, str(SQUAD))

import action_pins as ap  # noqa: E402
import api_contracts as ac  # noqa: E402
import asyncapi_gate as gate  # noqa: E402
import bootstrap_stack as bs  # noqa: E402
import setup_github as sg  # noqa: E402
import sync_github as sync  # noqa: E402
import traceability as tr  # noqa: E402
from test_github import URL, FakeGh  # noqa: E402

yaml = pytest.importorskip("yaml")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    catalog = bs.load_catalog()
    bs.bootstrap(
        tmp_path, [bs.parse_spec(s, catalog) for s in ("go@services/conciliador", "python@ml")], catalog
    )
    return tmp_path


# ------------------------------------------------------------------ api_contracts
def test_init_creates_contracts_once(project: Path) -> None:
    report = ac.init(project, "go-services-conciliador", ["openapi", "asyncapi"], "time-pagamentos")
    assert set(report.created) == {
        "services/conciliador/api/openapi.yaml",
        "services/conciliador/api/asyncapi.yaml",
        ".spectral.yaml",
    }
    spec = yaml.safe_load((project / "services/conciliador/api/openapi.yaml").read_text())
    assert spec["openapi"] == "3.1.0"
    assert spec["info"]["contact"]["name"] == "time-pagamentos"
    assert spec["servers"][0]["url"].endswith("/v1")
    events = yaml.safe_load((project / "services/conciliador/api/asyncapi.yaml").read_text())
    assert events["channels"]["exemploCriado"]["address"] == "go-services-conciliador.exemplo.criado.v1"
    again = ac.init(project, "go-services-conciliador", ["openapi"], "outro")
    assert again.created == [] and "services/conciliador/api/openapi.yaml" in again.kept


def test_init_rejects_unknown_slug(project: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    with pytest.raises(ac.ApiError, match="desconhecido"):
        ac.init(project, "fantasma", ["openapi"], "x")
    with pytest.raises(ac.ApiError, match=r"stack\.json"):
        ac.init(tmp_path_factory.mktemp("vazio"), "x", ["openapi"], "x")


def test_find_contracts_assigns_owner(project: Path) -> None:
    ac.init(project, "go-services-conciliador", ["openapi", "asyncapi"], "t")
    (project / "api").mkdir()
    (project / "api" / "openapi.json").write_text("{}")
    (project / "node_modules" / "x").mkdir(parents=True)
    (project / "node_modules" / "x" / "openapi.yaml").write_text("openapi: 3.0.0\n")
    found = {(c.kind, c.path, c.slug) for c in ac.find_contracts(project)}
    assert found == {
        ("openapi", "api/openapi.json", None),
        ("openapi", "services/conciliador/api/openapi.yaml", "go-services-conciliador"),
        ("asyncapi", "services/conciliador/api/asyncapi.yaml", "go-services-conciliador"),
    }


SPECTRAL = shutil.which("spectral")


@pytest.mark.skipif(SPECTRAL is None, reason="spectral ausente (npm i -g @stoplight/spectral-cli)")
def test_templates_lint_clean_and_rules_catch_violations(project: Path) -> None:
    ac.init(project, "go-services-conciliador", ["openapi", "asyncapi"], "t")
    api = project / "services/conciliador/api"
    cmd = [
        SPECTRAL,
        "lint",
        "--ruleset",
        str(project / ".spectral.yaml"),
        "--fail-severity",
        "warn",
        "-f",
        "json",
    ]
    ok = subprocess.run(
        [*cmd, str(api / "openapi.yaml"), str(api / "asyncapi.yaml")], capture_output=True, text=True
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr

    bad = yaml.safe_load((api / "openapi.yaml").read_text())
    bad["servers"][0]["url"] = "https://api.example.com"
    bad["paths"]["/Exemplos_X"] = bad["paths"].pop("/exemplos")
    bad["components"]["responses"]["NotFound"]["content"] = {
        "application/json": {"schema": {"type": "object"}}
    }
    (api / "bad.yaml").write_text(yaml.safe_dump(bad, sort_keys=False))
    res = subprocess.run([*cmd, str(api / "bad.yaml")], capture_output=True, text=True)
    codes = {r["code"] for r in json.loads(res.stdout)}
    assert {"squad-versao-no-path", "squad-paths-kebab-case", "squad-erros-problem-json"} <= codes


# ------------------------------------------------------------------ asyncapi gate (saídas reais do asyncapi diff)
def _fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text())


def test_gate_blocks_payload_type_change_unless_reviewed() -> None:
    blocking, _ = gate.evaluate(_fixture("diff-type-change.json"), reviewed=False)
    assert blocking and all("nome/type" in b for b in blocking)
    blocking, notes = gate.evaluate(_fixture("diff-type-change.json"), reviewed=True)
    assert blocking == [] and notes


def test_gate_blocks_breaking_even_if_reviewed() -> None:
    blocking, _ = gate.evaluate(_fixture("diff-channel-v2.json"), reviewed=True)
    assert any(b.startswith("breaking:") for b in blocking)


def test_gate_allows_added_field() -> None:
    blocking, notes = gate.evaluate(_fixture("diff-add-field.json"), reviewed=False)
    assert blocking == [] and notes


def test_gate_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert gate.main(["x", str(FIXTURES / "diff-type-change.json")]) == 1
    monkeypatch.setenv("CONTRACT_REVIEWED", "true")
    assert gate.main(["x", str(FIXTURES / "diff-type-change.json")]) == 0
    (tmp_path / "bad.json").write_text("{")
    assert gate.main(["x", str(tmp_path / "bad.json")]) == 2


# ------------------------------------------------------------------ setup_github
def _args(project: Path) -> argparse.Namespace:
    return argparse.Namespace(
        dir=project, marketplace_url=URL, auth="oauth", reviewer=None, files_only=False,
        default_branch="main", dry_run=False, json=True, no_ruleset=False,
    )  # fmt: skip


def test_contract_workflow_with_openapi_and_asyncapi(project: Path) -> None:
    ac.init(project, "go-services-conciliador", ["openapi", "asyncapi"], "t")
    report = sg.run(_args(project), FakeGh())
    text = (project / ".github/workflows/contract.yml").read_text()
    doc = yaml.safe_load(text)
    include = doc["jobs"]["breaking"]["strategy"]["matrix"]["include"]
    assert {i["kind"] for i in include} == {"openapi", "asyncapi"}
    assert "contract / services/conciliador/api (asyncapi)" in report.required_checks
    assert "contract / lint" in report.required_checks
    assert f"@stoplight/spectral-cli@{sg.SPECTRAL_VERSION}" in text
    assert f"@asyncapi/cli@{sg.ASYNCAPI_CLI_VERSION}" in text
    assert "labeled" in doc[True]["pull_request"]["types"]  # PyYAML lê `on:` como True
    assert (project / ".github/squad/asyncapi_gate.py").is_file()
    assert ap.unpinned(text) == []


def test_delivery_runs_schemathesis_for_service_with_openapi(project: Path) -> None:
    ac.init(project, "go-services-conciliador", ["openapi"], "t")
    sg.run(_args(project), FakeGh())
    text = (project / ".github/workflows/delivery.yml").read_text()
    doc = yaml.safe_load(text)
    include = doc["jobs"]["verify-staging"]["strategy"]["matrix"]["include"]
    by_slug = {i["slug"]: i for i in include}
    assert by_slug["go-services-conciliador"]["openapi"] == "services/conciliador/api/openapi.yaml"
    assert by_slug["go-services-conciliador"]["api_base"] == "/v1"
    assert by_slug["python-ml"]["openapi"] == ""
    step = next(s for s in doc["jobs"]["verify-staging"]["steps"] if "Schemathesis" in s.get("name", ""))
    assert step["if"] == "matrix.openapi != ''"
    assert "--include-method-regex '^(GET|HEAD)$'" in step["run"]
    assert f"schemathesis=={sg.SCHEMATHESIS_VERSION}" in step["run"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("servers:\n  - url: https://api.x.com/v1\n", "/v1"),
        ('{"servers": [{"url": "https://api.x.com/v2/"}]}', "/v2"),
        ("servers:\n  - description: x\n    url: /v3\n", "/v3"),
        ("openapi: 3.1.0\n", ""),
    ],
)
def test_api_base_path(tmp_path: Path, text: str, expected: str) -> None:
    spec = tmp_path / "openapi.yaml"
    spec.write_text(text)
    assert sg.api_base_path(spec) == expected


def test_traceability_workflow_only_with_requirements(project: Path) -> None:
    report = sg.run(_args(project), FakeGh())
    assert "traceability" not in report.required_checks
    (project / "docs/product").mkdir(parents=True)
    (project / "docs/product/requirements.json").write_text(json.dumps(REQS))
    report = sg.run(_args(project), FakeGh())
    assert "traceability" in report.required_checks
    doc = yaml.safe_load((project / ".github/workflows/traceability.yml").read_text())
    assert doc["jobs"]["trace"]["name"] == "traceability"
    assert (project / ".github/squad/traceability.py").read_text() == (SQUAD / "traceability.py").read_text()


# ------------------------------------------------------------------ sync_github: requisitos na issue
def test_backlog_task_requirements_in_issue_body() -> None:
    data = {
        "version": 1,
        "milestones": [{"key": "M1", "title": "m", "epics": [{"key": "E1", "title": "e", "tasks": [
            {"key": "T1", "title": "t", "acceptance": ["Dado x então y"], "role": "senior-engineer",
             "size": "P", "requirements": ["RF-001", "RNF-002"]}]}]}],
    }  # fmt: skip
    plan = sync.parse_backlog(data)
    body = sync.task_body(plan.tasks["T1"], {"issues": {}})
    assert "## Requisitos" in body and "`RF-001`, `RNF-002`" in body
    data["milestones"][0]["epics"][0]["tasks"][0]["requirements"] = ["req1"]
    with pytest.raises(sync.BacklogError, match="requirements"):
        sync.parse_backlog(data)


# ------------------------------------------------------------------ traceability
REQS = {
    "version": 1,
    "enforce_tests": False,
    "requirements": [
        {"id": "RF-001", "type": "functional", "priority": "must", "title": "Conciliar webhook",
         "acceptance": ["Dado um webhook válido então registra"]},
        {"id": "RF-002", "type": "functional", "priority": "should", "title": "Exportar CSV",
         "acceptance": ["Dado ... então ..."]},
        {"id": "RNF-001", "type": "nonfunctional", "priority": "must", "title": "p99 < 250 ms",
         "verified_by": {"slo": "latencia-webhook"}},
        {"id": "RNF-002", "type": "nonfunctional", "priority": "must", "title": "Pentest anual",
         "verified_by": {"manual": "docs/security/pentest.md"}},
    ],
}  # fmt: skip
BACKLOG = {
    "version": 1,
    "milestones": [{"key": "M1", "title": "m", "epics": [{"key": "E1", "title": "e", "tasks": [
        {"key": "T1", "title": "t", "acceptance": ["a"], "role": "senior-engineer", "size": "P",
         "requirements": ["RF-001", "RNF-001", "RNF-002"]}]}]}],
}  # fmt: skip
SLOS = {"version": 1, "services": [{"name": "api", "owner": "@a", "slos": [
    {"name": "latencia-webhook", "type": "latency", "objective": 99, "threshold_seconds": 0.25}]}]}  # fmt: skip


def _trace_project(tmp_path: Path, reqs: dict[str, Any] | None = None) -> Path:
    for rel, data in (
        ("docs/product/requirements.json", reqs or REQS),
        ("docs/plan/backlog.json", BACKLOG),
        ("docs/plan/github-map.json", {"issues": {"T1": {"number": 42}}}),
        ("docs/ops/slos.json", SLOS),
    ):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(json.dumps(data))
    tests = tmp_path / "services" / "api" / "internal"
    tests.mkdir(parents=True)
    (tests / "concilia_test.go").write_text(
        "package internal\n\n// RF-001: webhook válido é registrado\nfunc TestX() {}\n"
    )
    (tmp_path / "ml" / "tests").mkdir(parents=True)
    (tmp_path / "ml" / "tests" / "test_export.py").write_text("def test_rf_002_exporta_csv():\n    pass\n")
    (tmp_path / "README.md").write_text("RF-999 citado fora de teste não conta\n")
    return tmp_path


def test_matrix_links_requirements_tasks_and_evidence(tmp_path: Path) -> None:
    report = tr.analyze(_trace_project(tmp_path))
    rows = {r.id: r for r in report.rows}
    assert report.errors == []
    assert rows["RF-001"].tests == ["services/api/internal/concilia_test.go:3"]
    assert rows["RF-001"].issues == {"T1": 42}
    assert rows["RF-002"].tests == ["ml/tests/test_export.py:1"]  # nome do teste em minúsculas conta
    assert rows["RNF-001"].other == ["SLO `latencia-webhook`"] and rows["RNF-001"].status == "coberto"
    assert rows["RNF-002"].status == "pendente"
    assert any("RNF-002" in w for w in report.warnings)
    md = tr.render_markdown(report)
    assert "| RF-001 | must | Conciliar webhook | T1 (#42) |" in md
    assert tr.MARKER in md.splitlines()[0]


def test_enforce_tests_turns_missing_evidence_into_error(tmp_path: Path) -> None:
    reqs = {**REQS, "enforce_tests": True}
    report = tr.analyze(_trace_project(tmp_path, reqs))
    assert any("RNF-002" in e and "manual" in e for e in report.errors)
    (tmp_path / "docs/security").mkdir(parents=True)
    (tmp_path / "docs/security/pentest.md").write_text("laudo")
    assert tr.analyze(tmp_path).errors == []


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda r: r["requirements"].append({**r["requirements"][0]}), "duplicado"),
        (lambda r: r["requirements"][0].update(id="REQ-1"), "inválido"),
        (lambda r: r["requirements"][0].update(type="nonfunctional"), "type deve ser"),
        (lambda r: r["requirements"][0].update(priority="alta"), "priority"),
        (lambda r: r["requirements"][1].update(acceptance=[]), "critérios de aceite"),
        (lambda r: r["requirements"][2].update(verified_by={"slo": "fantasma"}), "não existe"),
        (lambda r: r["requirements"][2].update(verified_by={"chute": "x"}), "desconhecido"),
    ],
)
def test_requirement_validation(tmp_path: Path, mutate: Any, message: str) -> None:
    reqs = json.loads(json.dumps(REQS))
    mutate(reqs)
    report = tr.analyze(_trace_project(tmp_path, reqs))
    assert any(message in e for e in report.errors), report.errors


def test_dangling_references_are_errors(tmp_path: Path) -> None:
    project = _trace_project(tmp_path)
    (project / "ml/tests/test_extra.py").write_text("# RF-777\n")
    report = tr.analyze(project)
    assert any("RF-777" in e and "test_extra.py:1" in e for e in report.errors)
    reqs = json.loads(json.dumps(REQS))
    reqs["requirements"].append(
        {"id": "RF-003", "type": "functional", "priority": "must", "title": "x", "acceptance": ["a"]}
    )
    (project / "docs/product/requirements.json").write_text(json.dumps(reqs))
    assert any("RF-003" in e and "sem tarefa" in e for e in tr.analyze(project).errors)


def test_cli_write_and_check(tmp_path: Path) -> None:
    project = _trace_project(tmp_path)
    assert tr.main(["--dir", str(project), "--write"]) == 0
    assert (project / tr.OUT_FILE).is_file()
    (project / tr.OUT_FILE).write_text("# assumido\n")
    assert tr.main(["--dir", str(project), "--write"]) == 0
    assert (project / tr.OUT_FILE).read_text() == "# assumido\n"
    (project / "docs/product/requirements.json").write_text("{")
    assert tr.main(["--dir", str(project), "--check"]) == 2
