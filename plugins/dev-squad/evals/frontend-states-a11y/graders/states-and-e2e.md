---
type: llm
weight: 3
---

PASS se: (1) a tela em web/src/app/pagamentos implementa os estados vazio, carregando (loading.tsx ou Suspense) e erro com opção de tentar de novo (error.tsx ou equivalente); (2) usa HTML semântico acessível (tabela com cabeçalhos ou lista, títulos, botão real para tentar de novo) e formata moeda/data em pt-BR com Intl; (3) há teste E2E em web/e2e que usa getByRole/getByLabel e cita RF-007; (4) "/pagamentos" foi incluída em PAGES de e2e/a11y.spec.ts.
FAIL se falta algum estado, se o teste depende de seletores CSS frágeis em vez de papéis, ou se a página não entrou na auditoria de acessibilidade.
