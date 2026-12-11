# syntax=docker/dockerfile:1
# managed-by: dev-squad (bootstrap-stack). Multi-stage com output standalone do Next.js: só o servidor
# mínimo (server.js) e os arquivos rastreados vão para a imagem; usuário não-root numérico.
FROM node:lts-bookworm-slim AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json* pnpm-lock.yaml* ./
RUN corepack enable && {{INSTALL}}
COPY . .
RUN npm run build \
 && rm -f .next/standalone/.env .next/standalone/.env.production

FROM node:lts-bookworm-slim
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=8080 \
    HOSTNAME=0.0.0.0
WORKDIR /app
COPY --from=build --chown=1000:1000 /app/.next/standalone ./
COPY --from=build --chown=1000:1000 /app/.next/static ./.next/static
COPY --from=build --chown=1000:1000 /app/public ./public
USER 1000:1000
EXPOSE 8080
CMD ["node", "server.js"]
