# Piloto do dev-squad v3

O kit passou nos testes automatizados, na validação oficial do plugin e no lint dos workflows, mas **nunca rodou numa sessão real com o modelo**. O piloto existe para descobrir onde o fluxo quebra antes de ele virar o padrão do time. Duração sugerida: **2 semanas**, um projeto pequeno e real.

## 1. Escolha do projeto
Critérios: um serviço novo e pequeno (2 a 4 semanas de trabalho humano), sem dados de produção sensíveis, num repositório GitHub em que você é admin, com uma única stack do catálogo. Bons candidatos: um worker interno, uma API de backoffice ou uma ferramenta de plataforma.
Evite no piloto: monorepo poliglota, sistema legado, prazo de negócio apertado.

## 2. Preparação (dia 0, ~1 h)
1. `./install.sh` na sua máquina; publique este diretório num repositório Git (para as Actions instalarem o plugin).
2. Crie a GitHub App do squad (Contents, Issues e Pull requests em read/write), instale no repositório do piloto e grave `SQUAD_APP_CLIENT_ID` (variável) e `SQUAD_APP_PRIVATE_KEY` (secret).
3. `/install-github-app` no repositório do piloto, para o secret do Claude.
4. Baseline dos evals: `cd plugins/dev-squad && claude plugin eval . --trust-plugin --scaffold --allow-tools Bash Write Edit --runs 3 --max-cost-usd 15`. Guarde o `aggregate-result.json`.

## 3. Roteiro
| Dia | Etapa | O que observar |
|---|---|---|
| 1 | `/dev-squad:kickoff` até a Fase 3 | As perguntas do intake mudaram algo? A matriz de stack bate com o seu julgamento? |
| 2 | Fases 4–6: bootstrap, setup-github (`--no-ruleset`), PR dos workflows, ruleset, sync-github | Algum passo exigiu correção manual? Os checks ficaram verdes de primeira? |
| 3–9 | 6 a 10 issues via `squad:implement`, alternando com 2 a 3 tarefas feitas localmente com `/dev-squad:implement-issue` | Registre cada PR na planilha da seção 4 |
| 10 | Primeiro release: merge do PR do release-please, staging, aprovação de produção | Tempo do merge até produção; rollback testado de propósito uma vez |
| 11–14 | Correções no kit a partir do que foi registrado; rodar os evals de novo | Os evals pegaram as falhas observadas? Se não, escreva um caso novo para cada uma |

## 4. O que medir (por PR do agente)
| Métrica | Como medir | Meta do piloto |
|---|---|---|
| PR aceito sem reescrita humana | merge com no máximo 1 rodada de `@claude` | ≥ 60% |
| Precisão do squad-review | achados bloqueantes que eram problemas reais ÷ total de bloqueantes | ≥ 80% |
| Escapes | bugs ou vulnerabilidades encontrados depois do merge que o review deveria ter pego | 0 críticos |
| Bloqueios corretos | issues marcadas `squad:blocked` que de fato estavam mal especificadas | ≥ 80% |
| Lead time | label `squad:implement` → PR aberto; PR aberto → merge | registrar, sem meta |
| Custo | tokens/US$ por issue (log da Action e `/usage`) e minutos de Actions | registrar, sem meta |
| Intervenções de segurança | vezes que hook/permissão bloqueou algo (corretamente ou não) | registrar cada falso positivo |

Planilha mínima: `issue · tamanho · caminho (action/local) · rodadas @claude · aceito? · achados review (reais/falsos) · custo · observação`.

## 5. Critérios de saída
- **Adotar**: metas da seção 4 atingidas, nenhum escape crítico e evals com threshold ≥ 0,8.
- **Ajustar e repetir**: aceite abaixo de 60% ou precisão do review abaixo de 80%. Corrija prompts e skills, adicione um eval para cada falha e repita com outro projeto.
- **Parar**: qualquer incidente de segurança causado pelo agente (segredo exposto, push indevido, alteração de CI não revisada).

## 6. Riscos conhecidos a vigiar
- A permissão automática da Action em modo automação e o sandbox dos evals podem negar comandos de build que o skill precisa. Ajuste `.github/squad/ci-*-settings.json` com regras específicas, nunca amplas.
- Prompt injection por conteúdo de issue: o workflow só dispara por label aplicada por quem tem write. Revise a issue antes de aplicar a label.
- Repositório privado no plano Free: rulesets e revisores de environment podem não estar disponíveis. O setup avisa, e a proteção precisa ser compensada manualmente.
- O custo cresce com `squad-review` em todo push. Se pesar, reduza para `opened` e `ready_for_review`, ou use o Code Review gerenciado (Team/Enterprise).
