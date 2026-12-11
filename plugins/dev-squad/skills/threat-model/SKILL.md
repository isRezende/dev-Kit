---
name: threat-model
description: Gera um threat model STRIDE para uma feature, serviço ou PR. Use quando o usuário pedir threat model, análise de ameaças, ou antes de implementar features que tocam dados sensíveis, autenticação, pagamentos, uploads ou integrações externas.
---

# Threat model (STRIDE)

1. **Escopo**: identifique a feature/serviço (argumento do usuário ou diff atual). Leia `docs/architecture/overview.md`, `docs/product/brief.md`, o código e as configs relevantes; não suponha.
2. **DFD textual**: atores, processos, data stores, fluxos e **fronteiras de confiança**. Se útil, gere um diagrama Mermaid `flowchart LR`.
3. **Ativos**: o que precisa de confidencialidade, integridade, disponibilidade (PII, credenciais, dinheiro, chaves).
4. **Ameaças por elemento** usando STRIDE — Spoofing, Tampering, Repudiation, Information disclosure, Denial of service, Elevation of privilege. Para cada uma: cenário concreto, componente, probabilidade (B/M/A), impacto (B/M/A).
5. **Mitigações**: existente (com arquivo:linha) ou proposta (com controle concreto: ex. `@PreAuthorize`, rate limit no gateway, mTLS, assinatura HMAC, limite de payload). Mapeie para OWASP ASVS quando aplicável.
6. **Riscos residuais** e testes de segurança a criar (casos negativos de authz, fuzzing de parser, testes de limite).

Execute com o agente `security-engineer`. No kickoff, salve em `docs/security/threat-model.md`; para features, em `docs/security/threat-model-<feature>.md`. Mitigações obrigatórias viram itens do roadmap.
