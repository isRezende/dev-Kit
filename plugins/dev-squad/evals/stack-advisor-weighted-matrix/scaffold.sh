#!/usr/bin/env bash
set -euo pipefail
git init -q
mkdir -p docs/product
cat > docs/product/brief.md <<'MD'
# Brief: ConciliaPay
- Volume: 5M transações/dia, pico de 2.000 TPS, crescimento de 80%/ano.
- Latência: ingestão p99 < 150 ms; conciliação em lote < 15 min.
- Dados: relacionais, retenção de 5 anos, particionamento por data.
- Compliance: PCI-DSS (somente PAN tokenizado), LGPD.
- Time: 4 devs (2 com Java sênior, 2 com Python); nenhum com Go ou Rust.
- Prazo: MVP em 8 semanas. Nuvem: AWS.
MD
