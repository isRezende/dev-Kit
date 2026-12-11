#!/usr/bin/env python3
"""Sincroniza o backlog do roadmap (docs/plan/backlog.json) com o GitHub: milestones, épicos e sub-issues.

Uso:
  sync_github.py --dir . [--milestone M1] [--dry-run] [--json]

Idempotente: o mapa `docs/plan/github-map.json` é salvo após cada criação; se ele se perder, as issues
são reencontradas pelo marcador `<!-- dev-squad:key=... -->` no corpo. Itens já sincronizados não são
alterados (edite-os no GitHub). Tarefas são criadas em ordem topológica para que dependências citem #números.
Sub-issues usam a API nativa; se indisponível, o épico recebe uma task list como fallback.

Schema de backlog.json:
{
  "version": 1,
  "milestones": [{
    "key": "M1", "title": "...", "description": "...", "due_on": "2027-01-31",
    "epics": [{
      "key": "E1", "title": "...", "body": "...",
      "tasks": [{"key": "T1", "title": "...", "body": "...", "acceptance": ["Dado ... então ..."],
                 "role": "senior-engineer", "size": "M", "depends_on": ["T0"], "requirements": ["RF-001"]}]
    }]
  }]
}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any, Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gh_client import GhCli, GhError, GitHub
from merge_settings import atomic_write

ROLES: Final = frozenset(
    {
        "product-analyst", "solutions-architect", "tech-lead", "senior-engineer",
        "qa-engineer", "security-engineer", "sre-platform", "data-engineer",
    }
)  # fmt: skip
SIZES: Final = frozenset({"P", "M", "G"})
KEY_RE: Final = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,40}$")
BACKLOG: Final = Path("docs/plan/backlog.json")
MAPFILE: Final = Path("docs/plan/github-map.json")
REQ_ID_RE: Final = re.compile(r"^(RF|RNF)-\d{3,4}$")


class BacklogError(Exception):
    """Backlog inválido; a mensagem lista os problemas."""


@dataclass(frozen=True, slots=True)
class Task:
    key: str
    epic: str
    milestone: str
    title: str
    body: str
    acceptance: tuple[str, ...]
    role: str
    size: str
    depends_on: tuple[str, ...]
    requirements: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Epic:
    key: str
    milestone: str
    title: str
    body: str
    tasks: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Milestone:
    key: str
    title: str
    description: str
    due_on: str | None


@dataclass(frozen=True, slots=True)
class Backlog:
    milestones: tuple[Milestone, ...]
    epics: tuple[Epic, ...]
    tasks: dict[str, Task]

    def ordered_tasks(self) -> list[Task]:
        graph = {k: {d for d in t.depends_on if d in self.tasks} for k, t in self.tasks.items()}
        return [self.tasks[k] for k in TopologicalSorter(graph).static_order()]


@dataclass(slots=True)
class Report:
    created: list[str] = field(default_factory=list)
    existing: list[str] = field(default_factory=list)
    linked: int = 0
    fallback_tasklists: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------- parsing
def parse_backlog(data: dict[str, Any], only_milestone: str | None = None) -> Backlog:
    errors: list[str] = []
    milestones: list[Milestone] = []
    epics: list[Epic] = []
    tasks: dict[str, Task] = {}
    seen: set[str] = set()

    def check_key(key: Any, where: str) -> str:
        if not isinstance(key, str) or not KEY_RE.match(key):
            errors.append(f"{where}: key inválida {key!r}")
            return str(key)
        if key in seen:
            errors.append(f"{where}: key duplicada {key!r}")
        seen.add(key)
        return key

    if data.get("version") != 1:
        errors.append("version deve ser 1")
    for m in data.get("milestones", []):
        mkey = check_key(m.get("key"), "milestone")
        if only_milestone and mkey != only_milestone:
            continue
        due = m.get("due_on")
        if due is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(due)):
            errors.append(f"{mkey}: due_on deve ser AAAA-MM-DD")
        if not m.get("title"):
            errors.append(f"{mkey}: title obrigatório")
        milestones.append(Milestone(mkey, m.get("title", ""), m.get("description", ""), due))
        for e in m.get("epics", []):
            ekey = check_key(e.get("key"), f"{mkey}/epic")
            task_keys: list[str] = []
            for t in e.get("tasks", []):
                tkey = check_key(t.get("key"), f"{ekey}/task")
                role, size = t.get("role"), t.get("size")
                if role not in ROLES:
                    errors.append(f"{tkey}: role inválido {role!r} (use: {', '.join(sorted(ROLES))})")
                if size not in SIZES:
                    errors.append(f"{tkey}: size deve ser P, M ou G")
                if not t.get("title"):
                    errors.append(f"{tkey}: title obrigatório")
                if not t.get("acceptance"):
                    errors.append(f"{tkey}: ao menos um critério de aceite é obrigatório")
                reqs = t.get("requirements", [])
                if not isinstance(reqs, list) or not all(
                    isinstance(r, str) and REQ_ID_RE.fullmatch(r) for r in reqs
                ):
                    errors.append(f"{tkey}: requirements precisa ser lista de IDs (RF-001, RNF-002)")
                    reqs = []
                tasks[tkey] = Task(
                    tkey, ekey, mkey, t.get("title", ""), t.get("body", ""),
                    tuple(t.get("acceptance", [])), str(role), str(size), tuple(t.get("depends_on", [])),
                    tuple(reqs),
                )  # fmt: skip
                task_keys.append(tkey)
            epics.append(Epic(ekey, mkey, e.get("title", ""), e.get("body", ""), tuple(task_keys)))

    if only_milestone and not milestones:
        errors.append(f"milestone {only_milestone!r} não existe no backlog")
    all_task_keys = {
        t.get("key")
        for m in data.get("milestones", [])
        for e in m.get("epics", [])
        for t in e.get("tasks", [])
    }
    for task in tasks.values():
        for dep in task.depends_on:
            if dep not in all_task_keys:
                errors.append(f"{task.key}: depends_on referencia tarefa inexistente {dep!r}")
    if errors:
        raise BacklogError("backlog inválido:\n  - " + "\n  - ".join(errors))
    backlog = Backlog(tuple(milestones), tuple(epics), tasks)
    try:
        backlog_graph = {k: {d for d in t.depends_on if d in tasks} for k, t in tasks.items()}
        list(TopologicalSorter(backlog_graph).static_order())
    except CycleError as exc:
        raise BacklogError(f"dependência circular entre tarefas: {exc.args[1]}") from exc
    return backlog


def marker(key: str) -> str:
    return f"<!-- dev-squad:key={key} -->"


def task_body(task: Task, mapping: dict[str, Any]) -> str:
    deps = []
    for dep in task.depends_on:
        ref = mapping["issues"].get(dep)
        deps.append(f"- [ ] #{ref['number']}" if ref else f"- [ ] {dep} (fora deste sync)")
    parts = [task.body.strip()] if task.body.strip() else []
    parts.append("## Critérios de aceite\n" + "\n".join(f"- [ ] {a}" for a in task.acceptance))
    if deps:
        parts.append("## Depende de\n" + "\n".join(deps))
    if task.requirements:
        parts.append(
            "## Requisitos\n"
            + ", ".join(f"`{r}`" for r in task.requirements)
            + "\n\nCite o ID nos testes que comprovam o critério (ex.: nome ou comentário `RF-001`)."
        )
    parts.append(f"Papel: `{task.role}` · Tamanho: `{task.size}`")
    parts.append(marker(task.key))
    return "\n\n".join(parts)


# ----------------------------------------------------------------------------- sync
class Syncer:
    def __init__(self, gh: GitHub, repo: str, project: Path, report: Report, dry_run: bool) -> None:
        self.gh, self.repo, self.project, self.report, self.dry_run = gh, repo, project, report, dry_run
        self.map_path = project / MAPFILE
        self.mapping: dict[str, Any] = {"repo": repo, "milestones": {}, "issues": {}}
        if self.map_path.is_file():
            loaded = json.loads(self.map_path.read_text(encoding="utf-8"))
            if loaded.get("repo") not in (None, repo):
                raise BacklogError(f"{MAPFILE} pertence a {loaded['repo']}, não a {repo}")
            self.mapping.update({k: loaded.get(k, {}) for k in ("milestones", "issues")})
        self._fake = 0

    def _save(self) -> None:
        if not self.dry_run:
            atomic_write(self.map_path, json.dumps(self.mapping, indent=2, ensure_ascii=False) + "\n")

    def _find_by_marker(self, key: str) -> dict[str, Any] | None:
        if self.dry_run:
            return None
        query = f'repo:{self.repo} in:body "dev-squad:key={key}"'
        try:
            found = self.gh.api("GET", f"/search/issues?q={_q(query)}&per_page=5") or {}
        except GhError:
            return None
        for item in found.get("items", []):
            if marker(key) in (item.get("body") or ""):
                return {"number": item["number"], "id": item["id"], "url": item["html_url"]}
        return None

    def milestone(self, m: Milestone) -> int:
        if m.key in self.mapping["milestones"]:
            self.report.existing.append(f"milestone {m.key}")
            return int(self.mapping["milestones"][m.key]["number"])
        payload: dict[str, Any] = {
            "title": m.title,
            "description": f"{m.description}\n\n{marker(m.key)}".strip(),
        }
        if m.due_on:
            payload["due_on"] = f"{m.due_on}T23:59:59Z"
        if self.dry_run:
            self._fake += 1
            number, url = self._fake, "(dry-run)"
        else:
            try:
                created = self.gh.api("POST", f"/repos/{self.repo}/milestones", payload)
                number, url = created["number"], created["html_url"]
            except GhError as exc:
                if exc.status != 422:
                    raise
                existing = self.gh.api("GET", f"/repos/{self.repo}/milestones?state=all&per_page=100") or []
                match = next((x for x in existing if x["title"] == m.title), None)
                if match is None:
                    raise
                number, url = match["number"], match["html_url"]
        self.mapping["milestones"][m.key] = {"number": number, "url": url}
        self.report.created.append(f"milestone {m.key}: {m.title}")
        self._save()
        return int(number)

    def issue(self, key: str, title: str, body: str, labels: list[str], milestone: int) -> dict[str, Any]:
        if key in self.mapping["issues"]:
            self.report.existing.append(f"{key} #{self.mapping['issues'][key]['number']}")
            return self.mapping["issues"][key]
        found = self._find_by_marker(key)
        if found:
            self.mapping["issues"][key] = found
            self.report.existing.append(f"{key} #{found['number']} (recuperada pelo marcador)")
            self._save()
            return found
        if self.dry_run:
            self._fake += 1
            ref = {"number": 1000 + self._fake, "id": -self._fake, "url": "(dry-run)"}
        else:
            created = self.gh.api(
                "POST",
                f"/repos/{self.repo}/issues",
                {"title": title, "body": body, "labels": labels, "milestone": milestone},
            )
            ref = {"number": created["number"], "id": created["id"], "url": created["html_url"]}
        self.mapping["issues"][key] = ref
        self.report.created.append(f"{key} #{ref['number']}: {title}")
        self._save()
        return ref

    def link(self, epic: dict[str, Any], child: dict[str, Any]) -> bool:
        if self.dry_run:
            return True
        try:
            self.gh.api(
                "POST",
                f"/repos/{self.repo}/issues/{epic['number']}/sub_issues",
                {"sub_issue_id": int(child["id"])},
            )
            return True
        except GhError as exc:
            if exc.status == 422 and "already" in str(exc).lower():
                return True
            self.report.warnings.append(f"sub-issue #{child['number']} -> #{epic['number']}: {exc}")
            return False

    def tasklist_fallback(
        self, epic_key: str, epic: dict[str, Any], children: list[tuple[str, dict[str, Any]]]
    ) -> None:
        lines = "\n".join(f"- [ ] #{ref['number']}" for _, ref in children)
        if self.dry_run:
            return
        current = self.gh.api("GET", f"/repos/{self.repo}/issues/{epic['number']}") or {}
        body = current.get("body") or ""
        if "## Tarefas" in body:
            return
        self.gh.api(
            "PATCH", f"/repos/{self.repo}/issues/{epic['number']}", {"body": f"{body}\n\n## Tarefas\n{lines}"}
        )
        self.report.fallback_tasklists.append(epic_key)


class _Offline:
    """GitHub indisponível: só serve para dry-run, que não chama a API."""

    def api(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        raise GhError("offline")

    def repo(self) -> Any:
        raise GhError("offline")


def _q(text: str) -> str:
    from urllib.parse import quote

    return quote(text, safe="")


def sync(backlog: Backlog, syncer: Syncer) -> Report:
    milestone_numbers = {m.key: syncer.milestone(m) for m in backlog.milestones}
    epic_refs: dict[str, dict[str, Any]] = {}
    for epic in backlog.epics:
        body = (epic.body.strip() + "\n\n" if epic.body.strip() else "") + marker(epic.key)
        epic_refs[epic.key] = syncer.issue(
            epic.key, epic.title, body, ["type:epic"], milestone_numbers[epic.milestone]
        )
    task_refs: dict[str, dict[str, Any]] = {}
    for task in backlog.ordered_tasks():
        if task.size == "G":
            syncer.report.warnings.append(f"{task.key} é G: quebre antes de aplicar squad:implement")
        labels = ["type:task", f"role:{task.role}", f"size:{task.size}"]
        task_refs[task.key] = syncer.issue(
            task.key, task.title, task_body(task, syncer.mapping), labels, milestone_numbers[task.milestone]
        )
    for epic in backlog.epics:
        children = [(k, task_refs[k]) for k in epic.tasks]
        results = [syncer.link(epic_refs[epic.key], ref) for _, ref in children]
        syncer.report.linked += sum(results)
        if not all(results):
            syncer.tasklist_fallback(epic.key, epic_refs[epic.key], children)
    return syncer.report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dir", type=Path, default=Path.cwd())
    parser.add_argument("--milestone", help="sincroniza só este milestone (key)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    project = args.dir.resolve()
    try:
        raw = json.loads((project / BACKLOG).read_text(encoding="utf-8"))
        backlog = parse_backlog(raw, args.milestone)
        try:
            gh: GitHub = GhCli(str(project))
            repo = gh.repo().full_name
        except GhError:
            if not args.dry_run:
                raise
            gh, repo = _Offline(), "(offline)"
            print(
                "aviso: gh indisponível; dry-run offline (schema validado, sem consulta ao GitHub)",
                file=sys.stderr,
            )
        report = sync(backlog, Syncer(gh, repo, project, Report(), args.dry_run))
    except FileNotFoundError:
        print(
            f"erro: {BACKLOG} não encontrado: peça ao tech-lead para gerar o backlog do roadmap.",
            file=sys.stderr,
        )
        return 2
    except (BacklogError, GhError, json.JSONDecodeError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
    else:
        prefix = "[dry-run] " if args.dry_run else ""
        for item in report.created:
            print(f"{prefix}criado: {item}")
        for item in report.existing:
            print(f"já existia: {item}")
        print(f"sub-issues vinculadas: {report.linked}")
        for epic in report.fallback_tasklists:
            print(f"fallback task list no épico {epic}")
        for warning in report.warnings:
            print(f"aviso: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
