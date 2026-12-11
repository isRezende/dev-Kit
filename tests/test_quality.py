"""Onda 2: pins por SHA, gates de qualidade (k6/ZAP), cobertura por stack, contrato OpenAPI."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "dev-squad"
sys.path.insert(0, str(PLUGIN / "scripts"))

import action_pins as ap  # noqa: E402
import bootstrap_stack as bs  # noqa: E402
import quality_gates as qg  # noqa: E402
import setup_github as sg  # noqa: E402
from test_github import URL, FakeGh  # noqa: E402

yaml = pytest.importorskip("yaml")
SHA = "a" * 40


# ------------------------------------------------------------------ action_pins
def test_pin_uses_rewrites_remote_and_keeps_local() -> None:
    pins = {
        "actions/checkout": ap.Pin("actions/checkout", "v7", "v7.0.1", SHA),
        "oasdiff/oasdiff-action": ap.Pin("oasdiff/oasdiff-action", "v0", "v0.2.4", "b" * 40),
    }
    text = (
        "steps:\n"
        "      - uses: actions/checkout@v7\n"
        "        uses: oasdiff/oasdiff-action/breaking@v0  # comentário antigo\n"
        "      - uses: ./.github/actions/local\n"
        "      - uses: docker://alpine:3\n"
    )
    out = ap.pin_uses(text, pins)
    assert f"actions/checkout@{SHA} # v7.0.1" in out
    assert f"oasdiff/oasdiff-action/breaking@{'b' * 40} # v0.2.4" in out
    assert "uses: ./.github/actions/local" in out
    assert "uses: docker://alpine:3" in out
    assert ap.unpinned(out) == []


def test_pin_uses_refuses_unknown_action() -> None:
    with pytest.raises(ap.PinError, match="sem pin"):
        ap.pin_uses("- uses: evil/action@main\n", {})


def test_lock_is_valid_and_covers_every_template() -> None:
    pins = ap.load_lock()
    assert all(ap.SHA_RE.fullmatch(p.sha) for p in pins.values())
    used = ap.referenced_repos(p.read_text(encoding="utf-8") for p in ap.template_files())
    assert used <= set(pins), used - set(pins)
    assert ap.main(["--check"]) == 0


def test_no_mutable_refs_or_latest_in_ci_templates() -> None:
    for path in ap.template_files():
        text = path.read_text(encoding="utf-8")
        assert "@latest" not in text, path
        assert "@stable" not in text, path
        assert "@main" not in text, path


# ------------------------------------------------------------------ bootstrap: cobertura + pins
@pytest.mark.parametrize(
    ("stack", "needle"),
    [
        ("go", "awk -v min=73"),
        ("python", "--cov-fail-under=73"),
        ("node-ts", "--coverage.thresholds.lines=73"),
        ("rust", "--fail-under-lines 73"),
        ("jvm", "jacoco"),
    ],
)
def test_bootstrap_ci_has_coverage_gate_and_pins(tmp_path: Path, stack: str, needle: str) -> None:
    catalog = bs.load_catalog()
    if stack == "jvm":
        (tmp_path / "build.gradle.kts").write_text("plugins { java }\n")
    bs.bootstrap(tmp_path, [bs.parse_spec(stack, catalog)], catalog, coverage_min=73)
    ci = next((tmp_path / ".github" / "workflows").glob("ci-*.yml")).read_text()
    assert "{{" not in ci.replace("${{", "")
    assert needle in ci
    assert "(73%" in ci
    yaml.safe_load(ci)
    for wf in (tmp_path / ".github" / "workflows").glob("*.yml"):
        assert ap.unpinned(wf.read_text()) == [], wf


def test_bootstrap_rejects_invalid_coverage(tmp_path: Path) -> None:
    catalog = bs.load_catalog()
    with pytest.raises(bs.BootstrapError, match="coverage-min"):
        bs.bootstrap(tmp_path, [bs.parse_spec("go", catalog)], catalog, coverage_min=120)


def test_security_workflow_has_all_gates(tmp_path: Path) -> None:
    catalog = bs.load_catalog()
    bs.bootstrap(tmp_path, [bs.parse_spec("go", catalog)], catalog)
    doc = yaml.safe_load((tmp_path / ".github" / "workflows" / "security.yml").read_text())
    names = {job["name"] for job in doc["jobs"].values()}
    assert set(sg.SECURITY_CHECKS) == names
    text = (tmp_path / ".github" / "workflows" / "security.yml").read_text()
    assert f"aquasec/trivy:{sg.TRIVY_VERSION}" in text
    assert " detect " not in text  # gitleaks detect foi descontinuado (v8.19+)


def test_pins_job_script_detects_unpinned(tmp_path: Path) -> None:
    catalog = bs.load_catalog()
    bs.bootstrap(tmp_path, [bs.parse_spec("go", catalog)], catalog)
    doc = yaml.safe_load((tmp_path / ".github" / "workflows" / "security.yml").read_text())
    script = doc["jobs"]["pins"]["steps"][-1]["run"]
    ok = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path, capture_output=True, text=True, check=False
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr
    (tmp_path / ".github" / "workflows" / "x.yml").write_text(
        "jobs:\n  a:\n    steps:\n      - uses: foo/bar@v1\n"
    )
    bad = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path, capture_output=True, text=True, check=False
    )
    assert bad.returncode == 1
    assert "foo/bar@v1" in bad.stdout


# ------------------------------------------------------------------ setup_github: contrato + verify-staging
def _args(project: Path) -> argparse.Namespace:
    return argparse.Namespace(
        dir=project, marketplace_url=URL, auth="oauth", reviewer=None, files_only=False,
        default_branch="main", dry_run=False, json=True, no_ruleset=False,
    )  # fmt: skip


@pytest.fixture
def gh_project(tmp_path: Path) -> Path:
    catalog = bs.load_catalog()
    specs = [bs.parse_spec(s, catalog) for s in ("go@services/conciliador", "python@ml")]
    bs.bootstrap(tmp_path, specs, catalog)
    return tmp_path


def test_contract_workflow_only_with_specs(gh_project: Path) -> None:
    report = sg.run(_args(gh_project), FakeGh())
    assert not (gh_project / ".github" / "workflows" / "contract.yml").exists()
    assert not any(c.startswith("contract /") for c in report.required_checks)

    (gh_project / "services" / "conciliador" / "api").mkdir(parents=True)
    (gh_project / "services" / "conciliador" / "api" / "openapi.yaml").write_text("openapi: 3.1.0\n")
    (gh_project / "node_modules" / "x").mkdir(parents=True)
    (gh_project / "node_modules" / "x" / "openapi.yaml").write_text("openapi: 3.0.0\n")
    gh = FakeGh()
    report = sg.run(_args(gh_project), gh)
    wf = (gh_project / ".github" / "workflows" / "contract.yml").read_text()
    doc = yaml.safe_load(wf)
    include = doc["jobs"]["breaking"]["strategy"]["matrix"]["include"]
    assert include == [
        {
            "name": "services/conciliador/api",
            "spec": "services/conciliador/api/openapi.yaml",
            "kind": "openapi",
        }
    ]
    assert "contract / services/conciliador/api" in report.required_checks
    assert "contract / lint" in report.required_checks
    step = next(s for s in doc["jobs"]["breaking"]["steps"] if "oasdiff" in s.get("uses", ""))
    assert step["with"]["fail-on"] == "ERR"
    assert ap.unpinned(wf) == []


def test_required_security_checks_follow_project_workflow(gh_project: Path) -> None:
    report = sg.run(_args(gh_project), FakeGh())
    assert set(sg.SECURITY_CHECKS) <= set(report.required_checks)
    legacy = gh_project / ".github" / "workflows" / "security.yml"
    legacy.write_text("name: security\njobs:\n  secrets:\n    name: security / secrets\n")
    report = sg.run(_args(gh_project), FakeGh())
    assert "security / secrets" in report.required_checks
    assert "security / iac" not in report.required_checks


def test_delivery_gates_production_on_staging_verification(gh_project: Path) -> None:
    sg.run(_args(gh_project), FakeGh())
    text = (gh_project / ".github" / "workflows" / "delivery.yml").read_text()
    doc = yaml.safe_load(text)
    verify = doc["jobs"]["verify-staging"]
    assert "verify-staging" in doc["jobs"]["production"]["needs"]
    assert verify["if"] == doc["jobs"]["staging"]["if"]
    run_lines = " ".join(s.get("run", "") for s in verify["steps"])
    assert "K6_PROFILE=smoke" in run_lines
    assert "K6_PROFILE=load" in run_lines
    zap = next(s for s in verify["steps"] if "zaproxy/action-baseline" in s.get("uses", ""))
    assert zap["with"]["cmd_options"] == "-I"
    assert zap["with"]["fail_action"] is True
    assert zap["with"]["allow_issue_writing"] is False
    setup_k6 = next(s for s in verify["steps"] if "setup-k6-action" in s.get("uses", ""))
    assert setup_k6["with"]["k6-version"] == sg.K6_VERSION
    assert "--scanners vuln,license" in text
    assert ap.unpinned(text) == []
    assert "client-id: ${{ vars.SQUAD_APP_CLIENT_ID }}" in text


# ------------------------------------------------------------------ quality_gates
SLOS = {
    "version": 1,
    "services": [
        {
            "name": "conciliador",
            "owner": "@ana",
            "slos": [
                {"name": "disponibilidade", "type": "availability", "objective": 99.9},
                {
                    "name": "latencia-webhook", "type": "latency", "objective": 99.0,
                    "threshold_seconds": 0.25, "route": "/webhooks/adquirente/{id}",
                },
                {"name": "latencia-geral", "type": "latency", "objective": 95, "threshold_seconds": 0.1},
            ],
        }
    ],
}  # fmt: skip
LOAD = {
    "version": 1,
    "services": [
        {
            "slug": "conciliador",
            "target_rps": 120,
            "duration": "5m",
            "requests": [
                {
                    "name": "webhook", "method": "POST", "path": "/webhooks/adquirente/abc",
                    "route": "/webhooks/adquirente/{id}", "body": {"valor": 1000}, "expect": 202, "weight": 4,
                },
                {"name": "health", "method": "GET", "path": "/healthz"},
            ],
        }
    ],
}  # fmt: skip


def _qg_project(tmp_path: Path, load: dict[str, Any] | None = None) -> Path:
    (tmp_path / "docs" / "ops").mkdir(parents=True)
    (tmp_path / "docs" / "quality").mkdir(parents=True)
    (tmp_path / ".claude").mkdir()
    (tmp_path / "docs" / "ops" / "slos.json").write_text(json.dumps(SLOS))
    (tmp_path / "docs" / "quality" / "load.json").write_text(json.dumps(load or LOAD))
    (tmp_path / ".claude" / "stack.json").write_text(json.dumps({"stacks": [{"slug": "conciliador"}]}))
    return tmp_path


def test_thresholds_derived_from_slos(tmp_path: Path) -> None:
    report = qg.generate(_qg_project(tmp_path))
    th = report.thresholds["conciliador"]
    assert th["http_req_failed"] == ["rate<0.001"]
    assert th["http_req_duration{route:/webhooks/adquirente/_id_}"] == ["p(99)<250"]
    assert th["http_req_duration{expected_response:true}"] == ["p(95)<100"]
    script = (tmp_path / "tests" / "load" / "conciliador.js").read_text()
    assert qg.MARKER in script
    rules = (tmp_path / ".zap" / "rules.tsv").read_text().splitlines()
    fail_ids = {line.split("\t")[0] for line in rules if "\tFAIL\t" in line}
    assert {"10010", "10011", "90022"} <= fail_ids
    assert all(len(line.split("\t")) == 3 for line in rules if not line.startswith("#"))


def test_generate_is_idempotent_and_respects_ownership(tmp_path: Path) -> None:
    project = _qg_project(tmp_path)
    qg.generate(project)
    second = qg.generate(project)
    assert second.created == [] and second.updated == []
    (project / ".zap" / "rules.tsv").write_text("10010\tWARN\t(ajustado)\n")
    script = project / "tests" / "load" / "conciliador.js"
    script.write_text("// assumido pelo time\n")
    third = qg.generate(project)
    assert (project / ".zap" / "rules.tsv").read_text() == "10010\tWARN\t(ajustado)\n"
    assert script.read_text() == "// assumido pelo time\n"
    assert any("conciliador.js" in k for k in third.kept)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d["services"][0].update(slug="outro"), "stack.json"),
        (lambda d: d["services"][0].update(slo_service="fantasma"), "sem SLO"),
        (lambda d: d["services"][0].update(target_rps=0), "target_rps"),
        (lambda d: d["services"][0].update(duration="5 minutos"), "duration"),
        (lambda d: d["services"][0]["requests"].pop(0), "nenhuma requisição exercita"),
        (lambda d: d["services"][0]["requests"][1].update(method="TRACE"), "method"),
        (lambda d: d["services"][0]["requests"][1].update(name="health", expect=999), "expect"),
    ],
)
def test_validation_errors(tmp_path: Path, mutate: Any, message: str) -> None:
    load = json.loads(json.dumps(LOAD))
    mutate(load)
    with pytest.raises(qg.GateError, match=message):
        qg.generate(_qg_project(tmp_path, load))


def test_cli_check_does_not_write(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _qg_project(tmp_path)
    assert qg.main(["--dir", str(project), "--check"]) == 0
    assert not (project / "tests").exists()
    assert "ok: 1 serviço" in capsys.readouterr().out
    (project / "docs" / "quality" / "load.json").unlink()
    assert qg.main(["--dir", str(project)]) == 2


HARNESS = r"""
const calls = [];
const checks = [];
globalThis.__ENV = { BASE_URL: "http://stg.example/", K6_PROFILE: process.argv[2], K6_AUTH_TOKEN: "t0k" };
const http = {
  request: (method, url, body, params) => {
    calls.push({ method, url, body, params });
    const r = PLAN.requests.find((x) => x.name === params.tags.name);
    return { status: r.expect };
  },
  expectedStatuses: (...s) => ({ expected: s }),
};
const check = (res, sets) => { for (const [k, fn] of Object.entries(sets)) checks.push([k, fn(res)]); return true; };
const fail = (m) => { throw new Error(m); };
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node ausente")
@pytest.mark.parametrize("profile", ["smoke", "load"])
def test_k6_script_runs_in_harness(tmp_path: Path, profile: str) -> None:
    """Executa o roteiro gerado com stubs dos módulos do k6 (o binário do k6 não roda aqui)."""
    project = _qg_project(tmp_path / "p")
    qg.generate(project)
    src = (project / "tests" / "load" / "conciliador.js").read_text()
    src = re.sub(r'^import .*? from "k6(/http)?";\n', "", src, flags=re.M)
    src = src.replace("export const options", "const options").replace(
        "export default function", "function main"
    )
    body = HARNESS + src.replace("const PLAN", "var PLAN", 1)
    body += "\nfor (let i = 0; i < 200; i++) { main(); if (process.argv[2] === 'smoke') break; }\n"
    body += "console.log(JSON.stringify({ options, calls, checks }));\n"
    runner = tmp_path / "run.cjs"
    runner.write_text(body)
    proc = subprocess.run(
        ["node", str(runner), profile], capture_output=True, text=True, check=False, timeout=60
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert list(out["options"]["scenarios"]) == [profile]
    first = out["calls"][0]
    assert first["url"].startswith("http://stg.example/")
    assert "//" not in first["url"].removeprefix("http://")
    assert first["params"]["headers"]["Authorization"] == "Bearer t0k"
    assert all(ok for _, ok in out["checks"])
    if profile == "smoke":
        assert [c["params"]["tags"]["name"] for c in out["calls"]] == ["webhook", "health"]
        post = out["calls"][0]
        assert json.loads(post["body"]) == {"valor": 1000}
        assert post["params"]["headers"]["Content-Type"] == "application/json"
        assert out["options"]["thresholds"]["checks"] == ["rate==1"]
    else:
        names = [c["params"]["tags"]["name"] for c in out["calls"]]
        assert names.count("webhook") > names.count("health")  # peso 4:1
        assert out["options"]["scenarios"]["load"]["stages"][1]["target"] == 120
        assert "http_req_duration{route:/webhooks/adquirente/_id_}" in out["options"]["thresholds"]
