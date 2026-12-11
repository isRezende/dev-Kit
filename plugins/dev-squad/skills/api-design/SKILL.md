---
name: api-design
description: Desenho API-first — escreve o contrato OpenAPI (HTTP) e/ou AsyncAPI (eventos) antes do código, aplica os padrões do squad (versão no path, paginação por cursor, idempotência, Problem Details, eventos versionados com envelope) e valida com Spectral; o CI barra quebra de contrato (oasdiff, asyncapi diff) e o staging testa a implementação contra o contrato (Schemathesis). Use ao criar ou mudar uma API ou evento, ou quando pedirem OpenAPI, AsyncAPI, contrato, Swagger ou design de API.
argument-hint: "<slug> [--asyncapi]"
---

# API-first

Script: `${CLAUDE_PLUGIN_ROOT}/scripts/api_contracts.py`. Conduza com `solutions-architect`; `security-engineer` revisa autenticação/autorização; `data-engineer` revisa formatos de dados e eventos.

## 1. Do requisito ao contrato
Leia `docs/product/requirements.json`, `docs/architecture/overview.md` e `docs/ux/flows.md` (se houver). Para cada requisito funcional que expõe comportamento, liste operações (recurso, método, quem chama) ou eventos (fato, produtor, consumidores). Mostre a tabela operação/evento → requisito e espere aprovação.

## 2. Crie ou atualize o contrato
Contrato novo: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/api_contracts.py" --dir . --init <slug> [--asyncapi] --owner <time>` (cria `<path>/api/openapi.yaml`, `asyncapi.yaml` e `.spectral.yaml`; o recurso "exemplos" é ilustrativo e sai antes do primeiro PR).
Padrões que o contrato precisa seguir (as regras `squad-*` do `.spectral.yaml` checam parte deles):
- **HTTP**: versão maior no path do servidor (`/v1`); recursos no plural em kebab-case; `operationId` único; paginação por cursor (`cursor`, `limit` ≤ 100, `proximo_cursor`); `Idempotency-Key` em criação; erros 4xx/5xx em `application/problem+json` (RFC 9457); `security` em tudo que não for público; schemas com `additionalProperties: false` na entrada; datas RFC 3339; dinheiro em inteiro de centavos ou string decimal, nunca float.
- **Eventos**: nome `<entidade>.<fato no passado>`, canal com versão (`.v1`), envelope com `event_id` (deduplicação), `correlation_id` e `occurred_at`; publicação via outbox; consumidores idempotentes; payload só cresce com campos opcionais.
- **Compatibilidade**: adicionar é ok; remover, renomear, mudar tipo ou tornar obrigatório quebra. Quebra intencional = nova versão em paralelo (`/v2`, canal `.v2`) + ADR + plano de descontinuação da anterior.
Cite os requisitos na descrição das operações (ex.: "Atende RF-003").

## 3. Valide localmente
```
npx --yes @stoplight/spectral-cli@6.17.1 lint <path>/api/*.yaml --ruleset .spectral.yaml --fail-severity error
```
Com o serviço rodando: `uvx --from schemathesis==4.35.3 st run <path>/api/openapi.yaml --url http://localhost:8080/v1 --checks all --include-method-regex '^(GET|HEAD)$'`.

## 4. Código a partir do contrato
O contrato é a fonte da verdade: gere tipos/stubs com a ferramenta da stack quando fizer sentido (Go: oapi-codegen; JVM: openapi-generator; TS: openapi-typescript; Python: datamodel-code-generator) ou valide a implementação contra ele nos testes de integração. Nunca gere o contrato a partir do código depois do fato.

## 5. No pipeline
`setup-github` gera o workflow `contract` (checks `contract / lint` e `contract / <dir>`) e passa o OpenAPI de cada serviço para o `verify-staging` rodar o Schemathesis (só GET/HEAD; `vars.CONTRACT_FUZZ_WRITES=true` libera escrita em staging com dados descartáveis). Mudança de schema de evento que o `asyncapi diff` não classifica bloqueia até alguém confirmar a compatibilidade com o label `contrato-revisado`.
