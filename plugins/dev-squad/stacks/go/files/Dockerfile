# syntax=docker/dockerfile:1
# managed-by: dev-squad (bootstrap-stack). Multi-stage, imagem mínima, usuário não-root.
# Dependabot (ecossistema docker) atualiza as tags; fixe por digest se sua política exigir.
ARG GO_VERSION=1
FROM golang:${GO_VERSION}-bookworm AS build
WORKDIR /src
COPY go.mod go.sum* ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download
COPY . .
ARG APP_CMD=./cmd/server
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/app ${APP_CMD}

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/app /app
USER 65532:65532
ENTRYPOINT ["/app"]
