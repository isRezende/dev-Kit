"""Testes do dev-squad: format_lint multi-linguagem, session_context, bootstrap e migração v1."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "dev-squad"
HOOKS = PLUGIN / "hooks"
sys.path.insert(0, str(PLUGIN / "scripts"))
sys.path.insert(0, str(ROOT / "scripts"))

import bootstrap_stack as bs  # noqa: E402
import migrate_v1  # noqa: E402


def run_hook(name: str, payload: dict, env: dict | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOKS / name)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        check=False,
    )


def post_edit(path: Path) -> dict:
    return {
        "hook_event_name": "PostToolUse",
        "tool_name": "Write",
        "cwd": str(path.parent),
        "tool_input": {"file_path": str(path)},
    }


# ------------------------------------------------------------------ format_lint
@pytest.mark.parametrize(
    ("binary", "name", "messy", "expected"),
    [
        ("gofmt", "main.go", "package main\nfunc  main( ) {\n}\n", "func main() {\n}"),
        ("rustfmt", "lib.rs", "fn  f( )->i32{1}\n", "fn f() -> i32 {"),
        ("prettier", "app.ts", "const  x:number=1\n", "const x: number = 1;"),
        ("ruff", "m.py", "x=1\n", "x = 1"),
    ],
)
def test_format_lint_formats_each_language(
    tmp_path: Path, binary: str, name: str, messy: str, expected: str
) -> None:
    if not shutil.which(binary):
        pytest.skip(f"{binary} ausente")
    target = tmp_path / name
    target.write_text(messy)
    proc = run_hook("format_lint.py", post_edit(target))
    assert proc.returncode in (0, 2), proc.stderr
    assert expected in target.read_text()


def test_format_lint_reports_ruff_leftovers(tmp_path: Path) -> None:
    if not shutil.which("ruff"):
        pytest.skip("ruff ausente")
    target = tmp_path / "bad.py"
    target.write_text("def f():\n    return undefined_name\n")
    proc = run_hook("format_lint.py", post_edit(target))
    assert proc.returncode == 2
    assert "F821" in proc.stderr


def test_format_lint_prefers_project_local_binary(tmp_path: Path) -> None:
    fake_bin = tmp_path / "node_modules" / ".bin"
    fake_bin.mkdir(parents=True)
    marker = tmp_path / "called"
    script = fake_bin / "biome"
    script.write_text(f'#!/bin/sh\necho "$@" >> {marker}\nexit 0\n')
    script.chmod(0o755)
    target = tmp_path / "a.ts"
    target.write_text("const a = 1;\n")
    proc = run_hook(
        "format_lint.py",
        post_edit(target),
        env={"PATH": "/usr/bin:/bin", "CLAUDE_PROJECT_DIR": str(tmp_path)},
    )
    assert proc.returncode == 0, proc.stderr
    assert "check --write" in marker.read_text()


def test_format_lint_ignores_unknown_extension(tmp_path: Path) -> None:
    target = tmp_path / "notes.md"
    target.write_text("#  x\n")
    assert run_hook("format_lint.py", post_edit(target)).returncode == 0


# ------------------------------------------------------------------ session_context
def _session(project: Path) -> subprocess.CompletedProcess[str]:
    return run_hook(
        "session_context.py",
        {"hook_event_name": "SessionStart", "cwd": str(project)},
        env={"PATH": "/usr/bin:/bin", "CLAUDE_PROJECT_DIR": str(project)},
    )


def test_session_context_suggests_kickoff_in_empty_project(tmp_path: Path) -> None:
    proc = _session(tmp_path)
    assert proc.returncode == 0
    assert "/dev-squad:kickoff" in proc.stdout


def test_session_context_silent_in_unbootstrapped_code(tmp_path: Path) -> None:
    (tmp_path / "main.go").write_text("package main\n")
    proc = _session(tmp_path)
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_session_context_reports_active_stack(tmp_path: Path) -> None:
    catalog = bs.load_catalog()
    bs.bootstrap(tmp_path, [bs.parse_spec("go@svc", catalog)], catalog)
    proc = _session(tmp_path)
    assert proc.returncode == 0
    assert "Go em `svc`" in proc.stdout
    assert "go test -race" in proc.stdout


# ------------------------------------------------------------------ catálogo
def test_catalog_profiles_are_valid() -> None:
    catalog = bs.load_catalog()
    assert set(catalog) == {"jvm", "go", "rust", "node-ts", "python", "nextjs"}
    for profile in catalog.values():
        for variant in profile.variants:
            assert set(bs.COMMAND_KEYS) <= set(variant.commands), (profile.id, variant.id)
        assert profile.lsp_plugins, profile.id


def test_lsp_plugins_exist_in_official_marketplace() -> None:
    raw = os.environ.get("OFFICIAL_MARKETPLACE_JSON")
    if not raw or not Path(raw).is_file():
        pytest.skip("defina OFFICIAL_MARKETPLACE_JSON com o marketplace.json oficial")
    cache = Path(raw)
    official = {p["name"] for p in json.loads(cache.read_text())["plugins"]}
    for profile in bs.load_catalog().values():
        assert set(profile.lsp_plugins) <= official, profile.id


# ------------------------------------------------------------------ bootstrap
@pytest.fixture
def catalog() -> dict[str, bs.Profile]:
    return bs.load_catalog()


def test_bootstrap_polyglot_monorepo(tmp_path: Path, catalog: dict[str, bs.Profile]) -> None:
    specs = [bs.parse_spec(s, catalog) for s in ("go@services/api", "node-ts@web", "python")]
    report = bs.bootstrap(tmp_path, specs, catalog)

    state = json.loads((tmp_path / ".claude/stack.json").read_text())
    assert [s["slug"] for s in state["stacks"]] == ["go-services-api", "node-ts-web", "python"]
    assert (tmp_path / "services/api/.golangci.yml").is_file()
    assert (tmp_path / "web/biome.json").is_file()
    ci = (tmp_path / ".github/workflows/ci-go-services-api.yml").read_text()
    assert 'working-directory: "services/api"' in ci and "{{" not in ci.replace("${{", "")
    claude_md = (tmp_path / "CLAUDE.md").read_text()
    for stack_id in ("go", "node-ts", "python"):
        assert f"@.claude/stacks/{stack_id}.md" in claude_md
    dependabot = (tmp_path / ".github/dependabot.yml").read_text()
    assert 'package-ecosystem: gomod\n    directory: "/services/api"' in dependabot
    perms = json.loads((tmp_path / ".claude/settings.json").read_text())["permissions"]
    assert "Bash(go test *)" in perms["allow"] and "Bash(uv add *)" in perms["ask"]
    assert len(report.lsp_commands) == 3


def test_bootstrap_is_idempotent_and_preserves_user_files(
    tmp_path: Path, catalog: dict[str, bs.Profile]
) -> None:
    (tmp_path / "ruff.toml").write_text("# meu\n")
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude/settings.json").write_text(json.dumps({"permissions": {"allow": ["Bash(make *)"]}}))
    spec = [bs.parse_spec("python", catalog)]
    bs.bootstrap(tmp_path, spec, catalog)
    snapshot = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and p.name != "stack.json"}
    second = bs.bootstrap(tmp_path, spec, catalog)

    assert (tmp_path / "ruff.toml").read_text() == "# meu\n"
    assert second.created == []
    for path, content in snapshot.items():
        assert path.read_bytes() == content, path
    allow = json.loads((tmp_path / ".claude/settings.json").read_text())["permissions"]["allow"]
    assert allow[0] == "Bash(make *)" and allow.count("Bash(uv sync *)") == 1


@pytest.mark.parametrize("stack_id", ["jvm", "go", "rust", "node-ts", "python"])
def test_generated_yaml_is_valid(tmp_path: Path, catalog: dict[str, bs.Profile], stack_id: str) -> None:
    yaml = pytest.importorskip("yaml")
    bs.bootstrap(tmp_path, [bs.parse_spec(f"{stack_id}@svc/a b", catalog)], catalog)
    for path in (tmp_path / ".github").rglob("*.yml"):
        doc = yaml.safe_load(path.read_text())
        assert isinstance(doc, dict), path
    ci = yaml.safe_load((tmp_path / f".github/workflows/ci-{stack_id}-svc-a-b.yml").read_text())
    assert ci["jobs"]["build"]["defaults"]["run"]["working-directory"] == "svc/a b"
    assert ci["permissions"] == {"contents": "read"}


def test_bootstrap_dry_run_writes_nothing(tmp_path: Path, catalog: dict[str, bs.Profile]) -> None:
    report = bs.bootstrap(tmp_path, [bs.parse_spec("rust", catalog)], catalog, dry_run=True)
    assert report.created
    assert list(tmp_path.iterdir()) == []


def test_bootstrap_selects_variant_by_files(tmp_path: Path, catalog: dict[str, bs.Profile]) -> None:
    (tmp_path / "build.gradle.kts").write_text("")
    report = bs.bootstrap(tmp_path, [bs.parse_spec("jvm", catalog)], catalog)
    assert report.stacks[0]["variant"] == "gradle"
    ci = (tmp_path / ".github/workflows/ci-jvm.yml").read_text()
    assert "./gradlew build" in ci and 'cache: "gradle"' in ci


def test_bootstrap_records_adr(tmp_path: Path, catalog: dict[str, bs.Profile]) -> None:
    (tmp_path / "docs/adr").mkdir(parents=True)
    (tmp_path / "docs/adr/0001-escolha-de-stack.md").write_text("# 0001\n")
    bs.bootstrap(tmp_path, [bs.parse_spec("go", catalog)], catalog)
    assert (
        json.loads((tmp_path / ".claude/stack.json").read_text())["adr"]
        == "docs/adr/0001-escolha-de-stack.md"
    )


@pytest.mark.parametrize("raw", ["cobol", "go@../escape", "go@/abs"])
def test_parse_spec_rejects_invalid(raw: str, catalog: dict[str, bs.Profile]) -> None:
    with pytest.raises(bs.BootstrapError):
        bs.parse_spec(raw, catalog)


def test_cli_exit_codes(tmp_path: Path) -> None:
    script = PLUGIN / "scripts" / "bootstrap_stack.py"
    ok = subprocess.run(
        [sys.executable, str(script), "--stack", "go", "--dir", str(tmp_path), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok.returncode == 0, ok.stderr
    assert json.loads(ok.stdout)["stacks"][0]["id"] == "go"
    bad = subprocess.run(
        [sys.executable, str(script), "--stack", "go", "--stack", "go", "--dir", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 2 and "duplicada" in bad.stderr


# ------------------------------------------------------------------ migração v1
def test_migrate_v1_removes_only_old_hooks(tmp_path: Path) -> None:
    settings = {
        "theme": "dark",
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [{"type": "command", "command": 'python3 -B "$HOME/.claude/hooks/guard_bash.py"'}]},
                {"matcher": "Bash", "hooks": [{"type": "command", "command": "my-own.sh"}]},
            ],
            "PostToolUse": [
                {"matcher": "Edit", "hooks": [{"type": "command", "command": 'python3 "$HOME/.claude/hooks/secret_scan.py"'}]}
            ],
        },
    }  # fmt: skip
    (tmp_path / "settings.json").write_text(json.dumps(settings))
    (tmp_path / "CLAUDE.md").write_text("# eu\n@engineering-standards.md\n")
    assert migrate_v1.main([str(tmp_path)]) == 0
    out = json.loads((tmp_path / "settings.json").read_text())
    assert out["theme"] == "dark"
    assert out["hooks"] == {
        "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "my-own.sh"}]}]
    }
    assert "desativado" in (tmp_path / "CLAUDE.md").read_text()
    assert migrate_v1.main([str(tmp_path)]) == 0  # idempotente
