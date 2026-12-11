# syntax=docker/dockerfile:1
# managed-by: dev-squad (bootstrap-stack). Multi-stage, imagem mínima, usuário não-root.
# Dependabot (ecossistema docker) atualiza as tags; fixe por digest se sua política exigir.
ARG RUST_VERSION=1
FROM rust:${RUST_VERSION}-bookworm AS build
WORKDIR /src
COPY . .
ARG BIN_NAME=app
RUN --mount=type=cache,target=/usr/local/cargo/registry --mount=type=cache,target=/src/target \
    cargo build --release --locked --bin ${BIN_NAME} && cp target/release/${BIN_NAME} /out-app

FROM gcr.io/distroless/cc-debian12:nonroot
COPY --from=build /out-app /app
USER 65532:65532
ENTRYPOINT ["/app"]
