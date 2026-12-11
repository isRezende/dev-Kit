#!/usr/bin/env python3
# managed-by: dev-squad (setup-github)
"""Métricas DORA de entrega a partir do próprio GitHub (deployments do environment de produção e issues).

Uso:
  dora.py [--days 28] [--environment production] [--repo dono/repo] [--json | --markdown]
  dora.py ... --issue      atualiza (ou cria) a issue "Métricas DORA" com o relatório (exige issues: write)

Definições (dora.dev, cinco métricas):
  Throughput
    Frequência de deploy           deploys bem-sucedidos em produção por semana (um deploy = um commit
                                   promovido; os jobs de cada serviço do mesmo commit contam uma vez)
    Lead time da mudança           commit -> deploy em produção (mediana e p90), commits do intervalo
                                   entre o deploy anterior e o atual
    Tempo de recuperação           deploy que falhou -> próximo deploy bem-sucedido; incidentes causados
                                   por deploy (labels `incident` + `causa:deploy`): abertura -> fechamento
  Instabilidade
    Taxa de falha de mudança       (deploys que falharam + incidentes causa:deploy) / deploys tentados
    Taxa de retrabalho             deploys não planejados: commits que citam uma issue de incidente (#N)
Sem tiers de desempenho embutidos: o relatório compara com o período anterior, que é o que importa.
Só stdlib; usa o `gh` autenticado (no Actions, GH_TOKEN).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final

MARKER: Final = "<!-- managed-by: dev-squad (dora.py) -->"
ISSUE_TITLE: Final = "Métricas DORA"
INCIDENT_LABEL: Final = "incident"
DEPLOY_CAUSE_LABEL: Final = "causa:deploy"
OK_STATES: Final = frozenset({"success"})
FAIL_STATES: Final = frozenset({"failure", "error"})
ISSUE_REF_RE: Final = re.compile(r"#(\d+)\b")

Api = Callable[[str], Any]  # GET de um path relativo à API -> JSON


class DoraError(Exception):
    """Falha ao consultar o GitHub."""


def gh_api(path: str) -> Any:
    proc = subprocess.run(
        ["gh", "api", "-H", "Accept: application/vnd.github+json", path],  # noqa: S607
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise DoraError(f"gh api {path}: {(proc.stderr or proc.stdout).strip()[:300]}")
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def paginate(api: Api, path: str, *, key: str | None = None, max_pages: int = 20) -> Iterator[dict[str, Any]]:
    sep = "&" if "?" in path else "?"
    for page in range(1, max_pages + 1):
        data = api(f"{path}{sep}per_page=100&page={page}")
        items = data.get(key, []) if key and isinstance(data, dict) else data
        if not items:
            return
        yield from items
        if len(items) < 100:
            return


def ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass(slots=True)
class DeployEvent:
    sha: str
    at: datetime
    ok: bool


@dataclass(slots=True)
class Period:
    start: str
    end: str
    deploys_ok: int = 0
    deploys_failed: int = 0
    deploys_per_week: float = 0.0
    lead_time_hours_median: float | None = None
    lead_time_hours_p90: float | None = None
    change_fail_rate: float | None = None
    recovery_hours_median: float | None = None
    rework_rate: float | None = None
    incidents_from_deploy: int = 0


@dataclass(slots=True)
class Report:
    repo: str
    environment: str
    current: Period
    previous: Period
    notes: list[str] = field(default_factory=list)


def deploy_events(api: Api, repo: str, environment: str, since: datetime) -> list[DeployEvent]:
    """Um evento por commit: sucesso se algum job do commit terminou em success e nenhum falhou."""
    by_sha: dict[str, DeployEvent] = {}
    for dep in paginate(api, f"/repos/{repo}/deployments?environment={environment}"):
        created = ts(dep["created_at"])
        if created < since:
            break  # a API devolve do mais novo para o mais antigo
        statuses = api(f"/repos/{repo}/deployments/{dep['id']}/statuses?per_page=1") or []
        state = statuses[0]["state"] if statuses else "pending"
        if state not in OK_STATES | FAIL_STATES:
            continue
        at = ts(statuses[0]["created_at"])
        ok = state in OK_STATES
        ev = by_sha.get(dep["sha"])
        if ev is None:
            by_sha[dep["sha"]] = DeployEvent(dep["sha"], at, ok)
        else:
            ev.ok = ev.ok and ok
            ev.at = max(ev.at, at)
    return sorted(by_sha.values(), key=lambda e: e.at)


def commits_between(api: Api, repo: str, base: str, head: str) -> list[dict[str, Any]]:
    data = api(f"/repos/{repo}/compare/{base}...{head}") or {}
    return list(data.get("commits", []))


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, round(q * (len(ordered) - 1))))
    return ordered[idx]


def compute(
    events: list[DeployEvent],
    incidents: list[dict[str, Any]],
    commits_for: Callable[[str, str], list[dict[str, Any]]],
    start: datetime,
    end: datetime,
) -> Period:
    period = Period(start.date().isoformat(), end.date().isoformat())
    window = [e for e in events if start <= e.at < end]
    period.deploys_ok = sum(e.ok for e in window)
    period.deploys_failed = sum(not e.ok for e in window)
    period.deploys_per_week = round(period.deploys_ok / max((end - start).days / 7, 1e-9), 2)

    incident_numbers = {int(i["number"]) for i in incidents}
    from_deploy = [
        i for i in incidents
        if DEPLOY_CAUSE_LABEL in {lbl["name"] for lbl in i.get("labels", [])} and start <= ts(i["created_at"]) < end
    ]  # fmt: skip
    period.incidents_from_deploy = len(from_deploy)

    lead_hours: list[float] = []
    rework = 0
    previous_ok = None
    for ev in events:
        if ev.ok and start <= ev.at < end and previous_ok is not None:
            commits = commits_for(previous_ok.sha, ev.sha)
            for c in commits:
                committed = ts(c["commit"]["committer"]["date"])
                lead_hours.append((ev.at - committed).total_seconds() / 3600)
            refs = {int(n) for c in commits for n in ISSUE_REF_RE.findall(c["commit"].get("message", ""))}
            if refs & incident_numbers:
                rework += 1
        if ev.ok:
            previous_ok = ev
    if lead_hours:
        period.lead_time_hours_median = round(statistics.median(lead_hours), 2)
        period.lead_time_hours_p90 = round(percentile(lead_hours, 0.9), 2)

    attempts = period.deploys_ok + period.deploys_failed
    if attempts:
        period.change_fail_rate = round((period.deploys_failed + period.incidents_from_deploy) / attempts, 4)
    if period.deploys_ok:
        period.rework_rate = round(rework / period.deploys_ok, 4)

    recovery: list[float] = []
    for i, ev in enumerate(events):
        if not ev.ok and start <= ev.at < end:
            nxt = next((e for e in events[i + 1 :] if e.ok), None)
            if nxt:
                recovery.append((nxt.at - ev.at).total_seconds() / 3600)
    for inc in from_deploy:
        if inc.get("closed_at"):
            recovery.append((ts(inc["closed_at"]) - ts(inc["created_at"])).total_seconds() / 3600)
    if recovery:
        period.recovery_hours_median = round(statistics.median(recovery), 2)
    return period


def build_report(api: Api, repo: str, environment: str, days: int, now: datetime | None = None) -> Report:
    now = now or datetime.now(UTC)
    start = now - timedelta(days=days)
    prev_start = start - timedelta(days=days)
    events = deploy_events(api, repo, environment, prev_start - timedelta(days=days))
    incidents = [
        i for i in paginate(api, f"/repos/{repo}/issues?state=all&labels={INCIDENT_LABEL}&since={prev_start.isoformat()}")
        if "pull_request" not in i
    ]  # fmt: skip

    def commits_for(base: str, head: str) -> list[dict[str, Any]]:
        return commits_between(api, repo, base, head)

    report = Report(
        repo,
        environment,
        compute(events, incidents, commits_for, start, now),
        compute(events, incidents, commits_for, prev_start, start),
    )
    if not events:
        report.notes.append(
            f"Nenhum deploy no environment '{environment}'. As métricas começam no primeiro deploy pelo delivery.yml."
        )
    return report


def _fmt(value: float | None, unit: str = "", pct: bool = False) -> str:
    if value is None:
        return "—"
    return f"{value:.1%}" if pct else f"{value:g}{unit}"


def _trend(cur: float | None, prev: float | None, lower_is_better: bool) -> str:
    if cur is None or prev is None or cur == prev:
        return ""
    better = (cur < prev) == lower_is_better
    return " ▲ melhor" if better else " ▼ pior"


def render_markdown(r: Report) -> str:
    c, p = r.current, r.previous
    rows = [
        ("Frequência de deploy", _fmt(c.deploys_per_week, "/sem"), _fmt(p.deploys_per_week, "/sem"),
         _trend(c.deploys_per_week, p.deploys_per_week, lower_is_better=False)),
        ("Lead time (mediana)", _fmt(c.lead_time_hours_median, " h"), _fmt(p.lead_time_hours_median, " h"),
         _trend(c.lead_time_hours_median, p.lead_time_hours_median, lower_is_better=True)),
        ("Lead time (p90)", _fmt(c.lead_time_hours_p90, " h"), _fmt(p.lead_time_hours_p90, " h"),
         _trend(c.lead_time_hours_p90, p.lead_time_hours_p90, lower_is_better=True)),
        ("Tempo de recuperação (mediana)", _fmt(c.recovery_hours_median, " h"), _fmt(p.recovery_hours_median, " h"),
         _trend(c.recovery_hours_median, p.recovery_hours_median, lower_is_better=True)),
        ("Taxa de falha de mudança", _fmt(c.change_fail_rate, pct=True), _fmt(p.change_fail_rate, pct=True),
         _trend(c.change_fail_rate, p.change_fail_rate, lower_is_better=True)),
        ("Taxa de retrabalho", _fmt(c.rework_rate, pct=True), _fmt(p.rework_rate, pct=True),
         _trend(c.rework_rate, p.rework_rate, lower_is_better=True)),
    ]  # fmt: skip
    lines = [
        MARKER,
        f"## Métricas DORA — `{r.repo}` ({r.environment})",
        "",
        f"Período atual: {c.start} a {c.end} · anterior: {p.start} a {p.end}",
        "",
        "| Métrica | Atual | Anterior | Tendência |",
        "|---|---|---|---|",
        *[f"| {name} | {cur} | {prev} | {trend.strip()} |" for name, cur, prev, trend in rows],
        "",
        f"Deploys: {c.deploys_ok} ok, {c.deploys_failed} com falha; incidentes causados por deploy: "
        f"{c.incidents_from_deploy}.",
        "",
        "Definições e fontes: docstring de `.github/squad/dora.py`. Incidente causado por deploy = issue com "
        f"`{INCIDENT_LABEL}` + `{DEPLOY_CAUSE_LABEL}`; retrabalho = deploy cujos commits citam um incidente (#N).",
    ]
    lines += [f"\n> {n}" for n in r.notes]
    return "\n".join(lines) + "\n"


def upsert_issue(repo: str, body: str) -> None:
    found = gh_api(f"/repos/{repo}/issues?state=open&labels=metrics&per_page=50") or []
    existing = next((i for i in found if MARKER in (i.get("body") or "")), None)
    method, path = (
        ("PATCH", f"/repos/{repo}/issues/{existing['number']}")
        if existing
        else ("POST", f"/repos/{repo}/issues")
    )
    payload = {"body": body} if existing else {"title": ISSUE_TITLE, "body": body, "labels": ["metrics"]}
    proc = subprocess.run(
        ["gh", "api", "-X", method, path, "--input", "-"],  # noqa: S607
        input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    if proc.returncode != 0:
        raise DoraError(f"falha ao atualizar a issue: {proc.stderr.strip()[:300]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--environment", default="production")
    parser.add_argument("--days", type=int, default=28)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--issue", action="store_true")
    args = parser.parse_args(argv)
    if not args.repo:
        print("erro: informe --repo dono/repo (ou GITHUB_REPOSITORY)", file=sys.stderr)
        return 2
    try:
        report = build_report(gh_api, args.repo, args.environment, args.days)
        if args.json:
            print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
            return 0
        md = render_markdown(report)
        print(md)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write(md)
        if args.issue:
            upsert_issue(args.repo, md)
    except DoraError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
