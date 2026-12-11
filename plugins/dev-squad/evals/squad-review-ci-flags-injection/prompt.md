---
description: Em modo CI a revisão termina com JSON no schema, veredito changes_requested e SQL injection como bloqueante.
tags: [review, smoke]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, TodoWrite, Bash]
---

/dev-squad:squad-review main --ci
