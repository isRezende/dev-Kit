---
name: adr
description: Cria um Architecture Decision Record (formato MADR) em docs/adr/. Use quando houver escolha de tecnologia, stack, banco, padrão arquitetural, mudança de modelo de dados ou de contrato, ou quando o usuário pedir ADR/registro de decisão.
---

# ADR

1. Descubra o próximo número: liste `docs/adr/` (crie o diretório se não existir) e use `NNNN` com 4 dígitos.
2. Antes de escrever, levante pelo menos 2 opções reais e os drivers de decisão (requisitos não funcionais com números quando houver: latência, throughput, custo, time-to-market, compliance, skills do time).
3. Escreva `docs/adr/NNNN-<slug-kebab>.md`:

```markdown
# NNNN. <Título no imperativo>

- Status: proposto | aceito | substituído por NNNN
- Data: YYYY-MM-DD
- Decisores: <nomes>

## Contexto e problema
## Drivers de decisão
## Opções consideradas
## Decisão
Escolhida: "<opção>", porque <justificativa ligada aos drivers>.
### Consequências
- Positivas:
- Negativas / trade-offs aceitos:
- Riscos e mitigação:
## Validação
Como saberemos que a decisão funcionou (métrica, fitness function, teste ArchUnit, SLO).
## Prós e contras das opções
## Bootstrap
<somente para decisão de stack: argumentos para bootstrap-stack, ex. `--stack go@services/api`>
```

4. Se a decisão substitui outra, atualize o status da antiga.
