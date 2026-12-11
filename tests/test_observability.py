"""Testes do gerador de observabilidade (SLOs → PrometheusRule, dashboard, runbook)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugins" / "dev-squad" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import observability as ob  # noqa: E402

yaml = pytest.importorskip("yaml")


def spec_data(**over: Any) -> dict[str, Any]:
    data = {
        "version": 1,
        "services": [
            {
                "name": "go-services-conciliador",
                "owner": "@ana",
                "slos": [
                    {"name": "disponibilidade", "type": "availability", "objective": 99.9},
                    {
                        "name": "latencia-webhook",
                        "type": "latency",
                        "objective": 99.0,
                        "threshold_seconds": 0.25,
                        "route": "/webhooks/adquirente",
                    },
                ],
            }
        ],
    }
    data.update(over)
    return data


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "docs/ops").mkdir(parents=True)
    (tmp_path / "docs/ops/slos.json").write_text(json.dumps(spec_data()))
    return tmp_path


# ------------------------------------------------------------------ validação
@pytest.mark.parametrize(
    ("mutate", "fragment"),
    [
        (lambda s: s["slos"][1].update(threshold_seconds=0.15), "use 0.1 ou 0.25"),
        (lambda s: s["slos"][0].update(objective=100), "100% não deixa error budget"),
        (lambda s: s.update(name="Conciliador_API"), "minúsculo com hífens"),
        (lambda s: s.update(selector="job=api"), "selector inválido"),
        (lambda s: s["slos"][1].pop("threshold_seconds"), "threshold_seconds é obrigatório"),
        (lambda s: s["slos"][0].update(threshold_seconds=0.1), "só se aplica a latency"),
        (lambda s: s["slos"].append(dict(s["slos"][0])), "SLO duplicado"),
        (lambda s: s["slos"][1].update(route='/x"}) or vector(1'), "route não pode conter aspas"),
    ],
)
def test_validation_errors(mutate: Any, fragment: str) -> None:
    data = spec_data()
    mutate(data["services"][0])
    with pytest.raises(ob.SloError, match=re.escape(fragment)):
        ob.parse_spec(data)


def test_custom_buckets_allow_non_default_threshold() -> None:
    data = spec_data(metrics={"buckets": [0.05, 0.1, 0.15, 0.25, 0.5, 1]})
    data["services"][0]["slos"][1]["threshold_seconds"] = 0.15
    spec = ob.parse_spec(data)
    assert spec.services[0].slos[1].threshold_seconds == 0.15


# ------------------------------------------------------------------ le matcher
def promql_regex(matcher: str) -> re.Pattern[str]:
    """Converte o literal PromQL (string com escapes) no regex que o Prometheus aplica (ancorado)."""
    literal = re.fullmatch(r'le=~"(.*)"', matcher).group(1)
    return re.compile("^(?:" + literal.replace("\\\\", "\\") + ")$")


@pytest.mark.parametrize(
    ("threshold", "match", "no_match"),
    [
        (0.25, ["0.25", "0.250", "0.2500"], ["0.2", "0.255", "0x25", "10.25"]),
        (1, ["1", "1.0", "1.00"], ["10", "0.1", "1.5", "11"]),
        (0.005, ["0.005", "0.0050"], ["0.0005", "0.05"]),
    ],
)
def test_le_matcher_is_format_agnostic(threshold: float, match: list[str], no_match: list[str]) -> None:
    rx = promql_regex(ob.le_matcher(threshold))
    assert all(rx.match(v) for v in match)
    assert not any(rx.match(v) for v in no_match)


# ------------------------------------------------------------------ geração
def load_rules(project: Path) -> dict[str, Any]:
    return yaml.safe_load(
        (project / "deploy/observability/go-services-conciliador-slo-rules.yaml").read_text()
    )


def test_generate_writes_valid_manifests(project: Path) -> None:
    report = ob.generate(project, ob.load(project))
    assert report.recording_rules == 2 * len(ob.WINDOWS)
    assert report.alerts == 5
    rules = load_rules(project)
    assert rules["kind"] == "PrometheusRule"
    assert rules["metadata"]["labels"]["release"] == "kube-prometheus-stack"
    sli, alerts = rules["spec"]["groups"]
    for rule in sli["rules"]:
        expr = rule["expr"]
        assert expr.count("(") == expr.count(")"), expr
        assert re.search(r"\[(5m|30m|1h|2h|6h|1d|3d|30d)\]", expr)
    lat = next(r for r in sli["rules"] if r["labels"]["slo"] == "latencia-webhook")
    assert 'http_route="/webhooks/adquirente"' in lat["expr"]
    assert "_bucket{" in lat["expr"] and 'le=~"0\\\\.250*"' in lat["expr"]
    names = {a["alert"] for a in alerts["rules"]}
    assert names == {
        "SLOGoServicesConciliadorDisponibilidadeBurnRateCritical",
        "SLOGoServicesConciliadorDisponibilidadeBurnRateWarning",
        "SLOGoServicesConciliadorLatenciaWebhookBurnRateCritical",
        "SLOGoServicesConciliadorLatenciaWebhookBurnRateWarning",
        "SLOGoServicesConciliadorMetricAbsent",
    }

    cm = yaml.safe_load((project / "deploy/observability/go-services-conciliador-dashboard.yaml").read_text())
    assert cm["metadata"]["labels"]["grafana_dashboard"] == "1"
    dashboard = json.loads(next(iter(cm["data"].values())))
    ids = [p["id"] for p in dashboard["panels"]]
    assert len(ids) == len(set(ids))
    assert all(p["gridPos"]["x"] + p["gridPos"]["w"] <= 24 for p in dashboard["panels"])


def test_runbook_anchors_match_alert_links(project: Path) -> None:
    ob.generate(project, ob.load(project))
    runbook = (project / "docs/ops/runbooks/go-services-conciliador.md").read_text()
    for alert in load_rules(project)["spec"]["groups"][1]["rules"]:
        anchor = alert["annotations"]["runbook_url"].split("#", 1)[1]
        assert f'<a id="{anchor}"></a>' in runbook, anchor


def test_generate_is_idempotent_and_keeps_owned_files(project: Path) -> None:
    spec = ob.load(project)
    ob.generate(project, spec)
    owned = project / "docs/ops/runbooks/go-services-conciliador.md"
    owned.write_text("# meu runbook\n")
    report = ob.generate(project, spec)
    assert report.created == [] and report.updated == []
    assert owned.read_text() == "# meu runbook\n"
    assert any("sem marcador" in k for k in report.kept)


# ------------------------------------------------------------------ burn rate (avalia as expressões geradas)
CLAUSE = re.compile(
    r"\(slo:sli_error:ratio_rate(\w+)\{[^}]*\} > ([\d.]+) \* ([\d.e-]+) and "
    r"slo:sli_error:ratio_rate(\w+)\{[^}]*\} > ([\d.]+) \* ([\d.e-]+)\)"
)


def fires(expr: str, error_ratio: dict[str, float]) -> bool:
    clauses = CLAUSE.findall(expr)
    assert clauses, expr
    return any(
        error_ratio[w1] > float(f1) * float(b1) and error_ratio[w2] > float(f2) * float(b2)
        for w1, f1, b1, w2, f2, b2 in clauses
    )


def alert_expr(project: Path, slo: str, level: str) -> str:
    alerts = load_rules(project)["spec"]["groups"][1]["rules"]
    return next(a["expr"] for a in alerts if a["labels"].get("slo") == slo and a["alert"].endswith(level))


def steady(ratio: float) -> dict[str, float]:
    return dict.fromkeys(ob.WINDOWS, ratio)


@pytest.mark.parametrize(
    ("scenario", "ratios", "critical", "warning"),
    [
        ("outage: 2% de erro sustentado", steady(0.02), True, True),
        ("queima lenta: 0,4% sustentado", steady(0.004), False, True),
        ("saudável: 0,05%", steady(0.0005), False, False),
        ("pico curto já resolvido (só 5m alto)", {**steady(0.0005), "5m": 0.05}, False, False),
        ("pico recente (1h e 5m altos)", {**steady(0.0005), "5m": 0.03, "1h": 0.02}, True, False),
        ("recuperado (1h alto, 5m normal)", {**steady(0.0005), "1h": 0.02}, False, False),
    ],
)
def test_multiwindow_burn_rate_semantics(
    project: Path, scenario: str, ratios: dict[str, float], critical: bool, warning: bool
) -> None:
    ob.generate(project, ob.load(project))
    assert fires(alert_expr(project, "disponibilidade", "Critical"), ratios) is critical, scenario
    assert fires(alert_expr(project, "disponibilidade", "Warning"), ratios) is warning, scenario


def test_cli_check_and_exit_codes(project: Path, tmp_path: Path) -> None:
    script = SCRIPTS / "observability.py"
    ok = subprocess.run(
        [sys.executable, str(script), "--dir", str(project), "--check"], capture_output=True, text=True
    )
    assert ok.returncode == 0 and "2 SLO(s)" in ok.stdout
    empty = tmp_path / "vazio"
    empty.mkdir()
    bad = subprocess.run([sys.executable, str(script), "--dir", str(empty)], capture_output=True, text=True)
    assert bad.returncode == 2 and "setup-observability" in bad.stderr


def test_promtool_fixture_is_consistent() -> None:
    """O teste do promtool (CI) referencia alertas e anotações que o gerador realmente produz."""
    out = subprocess.run(
        [sys.executable, str(ROOT / "tests/promtool/export_rules.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    generated = {r["alert"]: r for g in json.loads(out.stdout)["groups"] for r in g["rules"] if "alert" in r}
    records = {r["record"] for g in json.loads(out.stdout)["groups"] for r in g["rules"] if "record" in r}
    tests = yaml.safe_load((ROOT / "tests/promtool/alerts_test.yaml").read_text())
    for case in tests["tests"]:
        for check in case.get("promql_expr_test", []):
            assert check["expr"] in records, check["expr"]
        for check in case.get("alert_rule_test", []):
            assert check["alertname"] in generated, check["alertname"]
            for exp in check["exp_alerts"]:
                rule = generated[check["alertname"]]
                assert exp["exp_annotations"] == rule["annotations"]
                for key, value in exp["exp_labels"].items():
                    assert rule["labels"].get(key, value) == value
