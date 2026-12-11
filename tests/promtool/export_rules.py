"""Exporta as regras geradas como arquivo de regras puro (JSON é YAML válido) para o promtool:
os grupos da PrometheusRule (observability.py) e as consultas da análise de canary (platform_iac.py),
estas como recording rules `canary:analysis:<slo>` para serem testadas com as mesmas séries."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "dev-squad" / "scripts"))

from observability import build_rules, parse_spec
from platform_iac import analysis_metrics

spec = parse_spec(json.loads((Path(__file__).parent / "slos.json").read_text()))
groups = [g for service in spec.services for g in build_rules(service, spec)[0]["spec"]["groups"]]
for service in spec.services:
    groups.append(
        {
            "name": f"canary-analysis-{service.name}",
            "rules": [
                {"record": f"canary:analysis:{item['name'].replace('-', '_')}", "expr": item["query"]}
                for item in analysis_metrics(service, spec.metrics)
            ],
        }
    )
json.dump({"groups": groups}, sys.stdout, ensure_ascii=False, indent=1)
