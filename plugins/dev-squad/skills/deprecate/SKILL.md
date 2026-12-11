---
name: deprecate
description: Conduz a descontinuação segura de uma operação de API, versão de API, evento, feature ou serviço — anúncio, headers Deprecation/Sunset, marcação no contrato, medição do uso residual, comunicação, remoção e limpeza (alertas, dashboards, dados, docs). Use quando pedirem para remover, aposentar, descontinuar, "matar" ou substituir um endpoint, evento, versão ou serviço.
argument-hint: "<o que descontinuar>"
---

# Descontinuação

Registro: `docs/evolution/deprecations.json` (schema no docstring de `${CLAUDE_PLUGIN_ROOT}/github/squad/evolution.py`). Conduza com `solutions-architect`; `sre-platform` mede o uso; `data-engineer` cuida de dados e eventos; `product-analyst` cuida da comunicação.

**Nunca remova direto.** Remover algo que ainda tem consumidor é um incidente agendado.

## 1. Entender o impacto
- Quem usa: tráfego por rota/operação nos últimos 30 dias (`sum by (http_route) (rate(http_server_request_duration_seconds_count{job="<svc>", http_route="<rota>"}[1d]))`), consumidores do evento (grupos de consumo), clientes conhecidos.
- Existe substituto? Se não, registre `replacement: "nenhum"` e justifique no ADR.
- Prazo: o mínimo é o que os consumidores precisam para migrar. Para API pública, meses; interna com consumidores conhecidos, semanas. Proponha datas e espere aprovação.

## 2. Anunciar (status `announced` → `deprecated`)
1. ADR com motivo, substituto, datas e plano de migração (skill `adr`).
2. Registro em `deprecations.json` com `deprecated_on`, `sunset_on`, `owner`, `operation_ids` e `usage_query`.
3. Contrato: `deprecated: true` e `x-sunset: "AAAA-MM-DD"` na operação OpenAPI (a regra `squad-deprecacao-com-sunset` do Spectral exige); no AsyncAPI, `deprecated: true` na operação/mensagem e o canal `.v2` publicado em paralelo.
4. Em tempo de execução, nas respostas da operação (RFC 9745 e RFC 8594):
   `Deprecation: @<epoch da data de descontinuação>`, `Sunset: <data HTTP, ex.: Thu, 15 Jul 2027 23:59:59 GMT>` e `Link: <url do guia de migração>; rel="deprecation"`. Faça por middleware, com teste.
5. Comunicação: changelog, nota aos consumidores conhecidos, issue com label `deprecation`.

## 3. Acompanhar
O check `evolution` avisa a 30 dias do sunset e **falha** quando o sunset vence sem remoção: remova ou adie (nova data + atualização do ADR, nunca silencioso). Antes de remover, confirme com a `usage_query` que o tráfego está zerado há pelo menos 7 dias; se não, contate quem ainda chama.

## 4. Remover (status `removed`)
No mesmo PR: código e testes da operação, a operação no contrato (o oasdiff vai acusar quebra; é esperada aqui: referencie o ADR e o registro no PR), flags de feature, alertas/SLOs/painéis que só existiam para ela (`docs/ops/slos.json`), runbooks, rotas de gateway/DNS. Dados: política de retenção (LGPD: o que apagar, o que manter e por quanto tempo) com `data-engineer`; migração de limpeza segue expand/contract.
