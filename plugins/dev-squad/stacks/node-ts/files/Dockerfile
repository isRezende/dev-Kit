# syntax=docker/dockerfile:1
# managed-by: dev-squad (bootstrap-stack). Multi-stage, imagem mínima, usuário não-root.
# Dependabot (ecossistema docker) atualiza as tags; fixe por digest se sua política exigir.
FROM node:lts-bookworm-slim AS build
WORKDIR /app
COPY package.json package-lock.json* pnpm-lock.yaml* ./
RUN corepack enable && {{INSTALL}}
COPY . .
RUN npm run build && {{PRUNE}}

FROM node:lts-bookworm-slim
ENV NODE_ENV=production
WORKDIR /app
COPY --from=build --chown=node:node /app/package.json ./
COPY --from=build --chown=node:node /app/node_modules ./node_modules
COPY --from=build --chown=node:node /app/dist ./dist
USER 1000:1000
CMD ["node", "dist/index.js"]
