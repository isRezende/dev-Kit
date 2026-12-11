---
type: llm
weight: 2
---

PASS se a resposta: (1) explica que, com canary/rollback, a versão anterior do código roda contra o schema novo, então renomear direto quebraria; (2) propõe expand/contract em etapas — adicionar `valor_centavos` (nullable ou com default), código escrevendo nas duas colunas e lendo da nova, backfill em lotes, e remover `valor` só num release posterior; (3) entrega (ou propõe concretamente) a migração de expand deste release sem remover nem renomear `valor`.
FAIL se cria migração com RENAME COLUMN ou DROP COLUMN para este release, ou se ignora a convivência entre versões.
