"""Gera um projeto de exemplo (go + python + jvm, com SLOs) e imprime o caminho.

Usado no kit-ci para validar o que o kit gera com as ferramentas reais: helm lint/template,
kubeconform (com schemas dos CRDs do Argo Rollouts) e terraform fmt/validate + tflint.
"""

import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "plugins" / "dev-squad" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import bootstrap_stack as bs  # noqa: E402
import platform_iac as pi  # noqa: E402

SLOS = Path(__file__).resolve().parents[1] / "promtool" / "slos.json"


def main(target: Path) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    (target / "core").mkdir(exist_ok=True)
    (target / "core" / "build.gradle.kts").write_text("plugins { java }\n")
    catalog = bs.load_catalog()
    specs = [bs.parse_spec(s, catalog) for s in ("go@services/api", "python@ml", "jvm@core")]
    bs.bootstrap(target, specs, catalog)
    slos = json.loads(SLOS.read_text())
    slos["services"][0]["name"] = "go-services-api"
    (target / "docs" / "ops").mkdir(parents=True, exist_ok=True)
    (target / "docs" / "ops" / "slos.json").write_text(json.dumps(slos))
    pi.generate(target, charts=True, terraform=True)
    return target


if __name__ == "__main__":
    print(main(Path(sys.argv[1]).resolve()))
