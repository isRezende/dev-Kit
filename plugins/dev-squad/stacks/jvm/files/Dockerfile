# syntax=docker/dockerfile:1
# managed-by: dev-squad (bootstrap-stack). Multi-stage, imagem mínima, usuário não-root.
# Dependabot (ecossistema docker) atualiza as tags; fixe por digest se sua política exigir.
FROM eclipse-temurin:21-jdk AS build
WORKDIR /src
COPY . .
RUN {{PACKAGE}} && mkdir -p /out && cp "$(ls {{ARTIFACT}} | grep -v -e plain -e sources | head -n1)" /out/app.jar

FROM gcr.io/distroless/java21-debian12:nonroot
COPY --from=build /out/app.jar /app/app.jar
USER 65532:65532
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=75", "-jar", "/app/app.jar"]
