"""Onda 6: stack React + Next.js (bootstrap, patches no que o create-next-app gera, CI com E2E/a11y/Lighthouse).

A validação com as ferramentas reais (create-next-app, ESLint, tsc, Vitest, build standalone, Playwright + axe,
Lighthouse CI) roda no job `nextjs-stack` do kit-ci.yml.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "dev-squad"
STACK = PLUGIN / "stacks" / "nextjs"
sys.path.insert(0, str(PLUGIN / "scripts"))

import action_pins as ap  # noqa: E402
import bootstrap_stack as bs  # noqa: E402
import platform_iac as pi  # noqa: E402

yaml = pytest.importorskip("yaml")
jsonschema = pytest.importorskip("jsonschema")

# Trechos exatamente como o create-next-app@16.5.1 gera (verificado ao vivo).
NEXT_CONFIG = """import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
};

export default nextConfig;
"""
LAYOUT = """export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className="h-full antialiased"
    >
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
"""


@pytest.fixture
def web(tmp_path: Path) -> Path:
    app = tmp_path / "web"
    (app / "src" / "app").mkdir(parents=True)
    (app / "package.json").write_text('{"name": "web"}')
    (app / "next.config.ts").write_text(NEXT_CONFIG)
    (app / "src" / "app" / "layout.tsx").write_text(LAYOUT)
    catalog = bs.load_catalog()
    bs.bootstrap(tmp_path, [bs.parse_spec("nextjs@web", catalog)], catalog, coverage_min=85)
    return tmp_path


def test_patches_next_config_and_layout_idempotently(web: Path) -> None:
    config = (web / "web" / "next.config.ts").read_text()
    assert 'output: "standalone"' in config and "poweredByHeader: false" in config
    assert "cacheComponents: true" in config  # o que o create-next-app gerou continua lá
    assert config.index('output: "standalone"') < config.index("cacheComponents")
    assert 'lang="pt-BR"' in (web / "web" / "src/app/layout.tsx").read_text()
    catalog = bs.load_catalog()
    report = bs.bootstrap(web, [bs.parse_spec("nextjs@web", catalog)], catalog, coverage_min=85)
    assert "web/next.config.ts" not in report.updated
    assert (web / "web" / "next.config.ts").read_text().count("output:") == 1


def test_missing_anchor_leaves_file_and_notes(tmp_path: Path) -> None:
    app = tmp_path / "web"
    app.mkdir()
    (app / "next.config.ts").write_text("export default { reactStrictMode: true };\n")
    catalog = bs.load_catalog()
    report = bs.bootstrap(tmp_path, [bs.parse_spec("nextjs@web", catalog)], catalog)
    assert (app / "next.config.ts").read_text() == "export default { reactStrictMode: true };\n"
    assert any("standalone" in n for n in report.notes)


def test_files_and_ci_workflow(web: Path) -> None:
    app = web / "web"
    for rel in (
        "Dockerfile", "playwright.config.ts", "lighthouserc.json", "vitest.config.mts", "e2e/a11y.spec.ts",
        "src/instrumentation.ts", "src/lib/telemetry/request-metrics.ts", "src/app/livez/route.ts",
        "src/app/readyz/route.ts",
    ):  # fmt: skip
        assert (app / rel).is_file(), rel
    ci = (web / ".github/workflows/ci-nextjs-web.yml").read_text()
    assert "{{" not in ci.replace("${{", "")
    doc = yaml.safe_load(ci)
    runs = " ".join(s.get("run", "") for s in doc["jobs"]["build"]["steps"])
    for needle in (
        "npx eslint . && npx tsc --noEmit", "--coverage.thresholds.lines=85", "npx playwright test",
        "npx lhci autorun", "playwright install --with-deps chromium", ".next/standalone",
    ):  # fmt: skip
        assert needle in runs, needle
    assert ap.unpinned(ci) == []
    gi = (web / ".gitignore").read_text()
    assert ".next/" in gi and "playwright-report/" in gi and ".lighthouseci/" in gi
    devcontainer = json.loads((web / ".devcontainer/devcontainer.json").read_text())
    assert "ghcr.io/devcontainers/features/node:2" in devcontainer["features"]


def test_dockerfile_runs_standalone_as_uid_1000() -> None:
    dockerfile = (STACK / "files" / "Dockerfile").read_text()
    assert 'CMD ["node", "server.js"]' in dockerfile
    assert "USER 1000:1000" in dockerfile
    assert "PORT=8080" in dockerfile and "HOSTNAME=0.0.0.0" in dockerfile
    assert "rm -f .next/standalone/.env" in dockerfile  # .env copiado pelo standalone não vai para a imagem


def test_lighthouse_budget_and_a11y_tags() -> None:
    lhci = json.loads((STACK / "files" / "lighthouserc.json").read_text())
    assertions = lhci["ci"]["assert"]["assertions"]
    assert assertions["categories:accessibility"] == ["error", {"minScore": 1}]
    assert assertions["largest-contentful-paint"][1]["maxNumericValue"] == 2500
    assert (
        lhci["ci"]["upload"]["target"] == "filesystem"
    )  # nunca temporary-public-storage (relatório público)
    spec = (STACK / "files" / "e2e" / "a11y.spec.ts").read_text()
    assert re.search(r'"wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"', spec)


def test_route_files_only_export_http_handlers() -> None:
    """Next.js recusa exports que não sejam métodos HTTP ou config de segmento em route.ts."""
    for route in (STACK / "files" / "src" / "app").rglob("route.ts"):
        exports = re.findall(r"^export (?:async )?(?:function|const|let) (\w+)", route.read_text(), re.M)
        assert set(exports) <= {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}, (route, exports)


def test_slo_metric_contract_matches_observability() -> None:
    src = (STACK / "files" / "src/lib/telemetry/request-metrics.ts").read_text()
    buckets = json.loads(re.search(r"SLO_BUCKETS = (\[[^\]]+\])", src).group(1))
    sys.path.insert(0, str(PLUGIN / "scripts"))
    import observability

    assert buckets == list(observability.OTEL_BUCKETS)
    assert '"http.server.request.duration"' in src and 'unit: "s"' in src


def test_chart_mounts_next_cache_writable(web: Path) -> None:
    (web / "web" / "Dockerfile").write_text("FROM x\n")
    pi.generate(web, charts=True, terraform=False)
    base = web / "deploy/helm/nextjs-web"
    values = yaml.safe_load((base / "values.yaml").read_text())
    assert values["writableDirs"] == ["/app/.next/cache"]
    assert values["securityContext"]["runAsUser"] == 1000
    jsonschema.validate(values, json.loads((base / "values.schema.json").read_text()))
    helpers = (base / "templates/_helpers.tpl").read_text()
    assert "range $i, $dir := .Values.writableDirs" in helpers
