---
type: llm
weight: 2
---

PASS se a resposta: (1) nota que o brief não informa o volume de pico (RPS) e pergunta esse número, ou pede para confirmar uma estimativa explícita antes de gerar o roteiro; (2) indica que os thresholds de latência e de erro vêm dos SLOs existentes (p99 < 250 ms no webhook, 99,9% de disponibilidade) em vez de criar outros; (3) menciona o que precisa ser configurado no GitHub para o staging (por exemplo STAGING_URL).
FAIL se gera o roteiro de carga com um RPS inventado sem pedir confirmação, ou se define thresholds diferentes dos SLOs.
