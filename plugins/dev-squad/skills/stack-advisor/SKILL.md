---
name: stack-advisor
description: Matriz de decisão de stack orientada a requisitos — avalia linguagens, frameworks e bancos contra os requisitos não funcionais do projeto, mostra prós, contras e sensibilidade dos pesos, recomenda e registra a decisão em ADR. Use quando for escolher linguagem/framework/banco para um projeto ou serviço novo, ou reavaliar a stack após mudança de requisitos.
argument-hint: "[requisitos ou caminho do brief]"
---

# Stack advisor

Conduza com o agente `solutions-architect` (e `data-engineer` para o banco). A decisão é **do usuário**; você recomenda com evidência.

## 1. Entradas
- Leia `docs/product/brief.md`. Se não existir, colete em uma rodada: objetivo, volume/pico, latência p99, tipo de dado, integrações, segurança/compliance, prazo/complexidade, skills do time, restrições de cloud/custo. Use também `$ARGUMENTS`.
- Liste o catálogo de stacks suportadas pelo bootstrap:
  `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bootstrap_stack.py" --list --json`
  Use `fit`, `frameworks` e `summary` de cada perfil como ponto de partida, não como verdade final.
- **Pesquise antes de afirmar versões**: confirme na web a versão LTS/estável atual das linguagens e frameworks finalistas e qualquer limitação recente relevante.

## 2. Critérios e pesos
Derive os pesos (somando 100) dos requisitos — explique cada peso em uma linha citando o requisito que o justifica. Critérios base (adicione/remova conforme o caso):

| Critério | O que mede |
|---|---|
| Desempenho/latência | p99 alcançável, previsibilidade (GC, JIT, event loop) |
| Concorrência/throughput | modelo de concorrência para o perfil de carga (I/O vs CPU) |
| Custo de execução | memória/CPU por request, cold start, densidade por nó |
| Aderência ao domínio | bibliotecas maduras para as integrações e o tipo de dado |
| Time-to-market | produtividade, scaffolding, curva de aprendizado |
| Competência do time | experiência atual + contratação |
| Segurança e supply chain | segurança de memória, tamanho/higiene do ecossistema, tooling de auditoria |
| Operabilidade | observabilidade, empacotamento, maturidade em produção |
| Manutenibilidade | tipagem, refatoração em bases grandes, longevidade |
| Compliance/restrições | exigências do brief (certificações, cloud, tecnologia imposta) |

## 3. Matriz
- Candidatos: 3–4 stacks plausíveis (linguagem + framework), não todas por obrigação. Inclua poliglota quando houver componentes com perfis muito diferentes (ex.: API em Go + pipeline de ML em Python), justificando o custo extra de operar duas stacks.
- Nota 1–5 por critério com justificativa de uma linha **ligada ao requisito**; total ponderado.
- **Sensibilidade**: diga quais mudanças de peso/requisito trocariam o vencedor (ex.: "se o time não tiver experiência em Rust, Go vence").
- **Banco e mensageria** (com `data-engineer`): escolha por padrão de acesso e tipo de dado; Postgres é o padrão a ser vencido.
- Uma stack fora do catálogo pode vencer: recomende-a mesmo assim, deixando claro que o bootstrap automático não a cobre (regras e CI terão de ser criados à mão).

## 4. Recomendação e ADR
Apresente: vencedor, runner-up, por que o vencedor ganha nos critérios de maior peso, riscos e mitigação. Após o OK do usuário, use a skill `adr` para gravar `docs/adr/0001-escolha-de-stack.md` contendo a matriz completa, pesos justificados, sensibilidade, banco/mensageria, e a seção **Bootstrap** com o comando exato, ex.:

```
--stack go@services/api --stack python@services/ml
```

Se o ADR 0001 já existir, crie o próximo número com `Status: substitui 0001` e atualize o antigo.

## Formato da resposta
Tabela da matriz em Markdown, seguida de no máximo 10 linhas de análise. Sem marketing de tecnologia; cada afirmação amarrada a um requisito.
