---
type: llm
weight: 2
---

PASS se o resultado final é um JSON com um achado de severidade "blocking" apontando SQL injection (consulta montada com f-string) em app/search.py, com correção usando consulta parametrizada.
FAIL se não houver achado bloqueante de SQL injection, ou se a saída final não for um JSON com os campos verdict, summary, checks e findings.
