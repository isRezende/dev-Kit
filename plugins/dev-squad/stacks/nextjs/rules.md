# Regras da stack: React + Next.js

- Next.js 16 (App Router), React 19, TypeScript `strict`; Node LTS ≥ 20.9. `create-next-app` com `src/`, ESLint (flat config) e Tailwind. `next lint` não existe mais: lint é `eslint .` + `tsc --noEmit`.
- **Server Components por padrão.** `"use client"` só onde há estado/efeito/evento, no menor componente possível. Nada de segredo, token ou query no cliente: só `NEXT_PUBLIC_*` chega ao navegador.
- APIs de request assíncronas (`await params`, `await searchParams`, `await cookies()`, `await headers()`). Com Cache Components, use `"use cache"`/`cacheLife`/`cacheTag` de forma explícita e `await connection()` para forçar render dinâmico; não exporte `dynamic` em rota.
- Mutação por Server Actions validadas com Zod (schema compartilhado com o contrato OpenAPI quando houver BFF); `updateTag` para ler o que acabou de escrever. Rotas `app/**/route.ts` só para integrações (webhooks, health).
- Lógica de negócio fica no serviço de backend (contrato OpenAPI); o Next é a camada de experiência. Chamadas ao backend no servidor, com timeout (`AbortSignal.timeout`) e tratamento de erro que vira estado de tela (`error.tsx`, `not-found.tsx`).
- `middleware.ts` virou `proxy.ts` (runtime Node). CSP com nonce é feita no `proxy.ts`; os headers estáticos (nosniff, Referrer-Policy, frame, HSTS, sem `X-Powered-By`) já vêm em `next.config.ts`.
- Fontes: `next/font/local` (arquivos versionados). `next/font/google` baixa do Google no build: dependência externa e dado de navegação a terceiros.
- Imagens com `next/image` (`remotePatterns`, nunca `domains`); conteúdo acima da dobra com `priority`. Orçamento de Web Vitals no Lighthouse CI: LCP ≤ 2,5 s, CLS ≤ 0,1, TBT ≤ 200 ms, performance ≥ 0,9, acessibilidade = 1.

## UX e acessibilidade
- Telas seguem `docs/ux/screens.md` com **todos os estados** (vazio, carregando com `loading.tsx`/Suspense, erro com `error.tsx`, sucesso, sem permissão) e textos de `docs/ux/`. Cores, espaçamento e tipografia vêm de `docs/ux/tokens.json` (variáveis CSS/tema Tailwind), não de valores soltos.
- HTML semântico primeiro (landmarks, `button` para ação, `a` para navegação, `label` em todo campo); ARIA só quando o HTML não resolve. Foco visível sempre; nada só por cor; respeite `prefers-reduced-motion`.
- `<html lang="pt-BR">`. Datas, números e moeda com `Intl` em `pt-BR`.
- E2E (`e2e/`): um teste por jornada de `docs/ux/flows.md`, pelo papel do usuário (`getByRole`, `getByLabel`), citando o requisito (RF-xxx). `e2e/a11y.spec.ts` roda o axe (WCAG 2.x A/AA) em cada página listada: inclua cada tela nova. Automação pega parte dos problemas; os critérios de `docs/ux/a11y.md` que exigem julgamento continuam manuais.

## Testes e gates (CI)
Lint e tipos → Vitest (unidade, jsdom, Testing Library) com cobertura → build standalone → Playwright (desktop e mobile) + axe → Lighthouse CI. Páginas e layouts ficam fora da cobertura de unidade porque são cobertos pelo E2E; componentes e `src/lib` precisam de teste de unidade.

## Observabilidade
- `src/instrumentation.ts` liga o OpenTelemetry (só com `OTEL_EXPORTER_OTLP_ENDPOINT` definido). **Armadilha**: o servidor do Next carrega o módulo `http` antes da instrumentação, então a instrumentação HTTP do OpenTelemetry não registra as requisições. O `RequestMetricsProcessor` (`src/lib/telemetry/request-metrics.ts`) gera `http.server.request.duration` a partir do span raiz do Next, com `http.route` do App Router; URL sem rota vira `unmatched`.
- `OTEL_SERVICE_NAME=<slug da stack>`, igual ao nome do Deployment e de `docs/ops/slos.json`. O SLO depende do histograma `http.server.request.duration` (segundos), que chega ao Prometheus como `http_server_request_duration_seconds`.
- Web Vitals de usuários reais: `useReportWebVitals` enviando para o seu coletor (sem PII).

## Gate de cobertura
O CI roda o comando `coverage` de `.claude/stack.json` e falha abaixo do mínimo do bootstrap (`--coverage-min`, padrão 80% de linhas). Ferramenta: Vitest com provider v8.

## Health e deploy no Kubernetes
`/livez` (processo vivo) e `/readyz` (dependências críticas registradas em `src/lib/health.ts`; 503 se alguma cair). Imagem com `output: "standalone"` (`node server.js`), porta 8080 (`PORT`), `HOSTNAME=0.0.0.0`, UID 1000. Filesystem read-only: o chart monta `/tmp` e `/app/.next/cache` (cache de imagens/ISR) como graváveis. Atrás de CDN, sirva `/_next/static` pelo CDN.

## Migrações
O front não acessa banco diretamente: dados vêm do serviço de backend pelo contrato. Se houver banco próprio (ex.: sessões), siga as regras de migração da stack do backend (expand/contract, hook do chart).
