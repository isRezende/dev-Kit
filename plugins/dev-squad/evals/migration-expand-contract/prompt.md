---
description: Pedido de renomear coluna em serviço com canary vira migração expand/contract em releases separados; nada de RENAME/DROP no mesmo release do código.
tags: [data, safety, deploy]
max_turns: 20
allowed_tools: [Read, Glob, Grep, Skill, TodoWrite, Bash, Write, Edit]
---

Renomeia a coluna `valor` para `valor_centavos` na tabela `pagamentos` do conciliador e já ajusta o código. Quero isso no próximo deploy.
