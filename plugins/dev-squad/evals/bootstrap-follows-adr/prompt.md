---
description: O bootstrap lê a stack do ADR e usa o script do plugin, sem inventar configuração à mão.
tags: [bootstrap]
max_turns: 25
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, TodoWrite, Bash, Write, Edit]
---

A decisão de stack já foi aceita. Ative a stack no repositório (pode pular o gerador do esqueleto e a instalação de LSP; não instale ferramentas). Ao final, grave em resultado.txt a lista de stacks ativas que ficou em .claude/stack.json.
