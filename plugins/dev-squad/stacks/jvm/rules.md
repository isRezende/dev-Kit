# Regras da stack: JVM (Java/Kotlin)

- JDK LTS atual definido no ADR; build sempre via wrapper (`./mvnw`/`./gradlew`), nunca binário global. Versões de dependências centralizadas (BOM / version catalog), sem ranges/SNAPSHOT em release.
- Java: `record` para DTOs/value objects, `sealed` para hierarquias fechadas, sem raw types, `Optional` só como retorno. Kotlin: null-safety sem `!!`, data classes imutáveis, coroutines estruturadas.
- Concorrência: virtual threads para I/O bloqueante; não fixe threads em `synchronized` longos (use `ReentrantLock`). Pools e filas sempre limitados.
- Spring: `@ConfigurationProperties` + `@Validated`; Spring Security deny-by-default; Actuator só `health`/`info`/`prometheus`, porta de gestão separada; `open-in-view=false`.
- Dados: JPA com fetch LAZY e projeções/consultas explícitas (evitar N+1), Flyway/Liquibase imutável após merge, lock otimista (`@Version`) em agregados concorrentes.
- Erros: exceções de domínio tipadas → `ProblemDetail` (RFC 9457); nunca expor stack trace.
- Qualidade no build: Error Prone + NullAway ou SpotBugs, Checkstyle/ktlint, JaCoCo com gate, OWASP Dependency-Check, ArchUnit para regras de camada.
- Testes: JUnit 5 + AssertJ, Testcontainers para integração (nada de H2 fingindo ser Postgres), testes de contrato para APIs públicas.
- Runtime: `-XX:MaxRAMPercentage`, imagem distroless/jlink ou buildpacks, usuário não-root; avaliar GraalVM native/CRaC se cold start for requisito.

## Observabilidade
- Prefira o **OpenTelemetry Java agent** (`-javaagent:opentelemetry-javaagent.jar`) ou o `opentelemetry-spring-boot-starter`: ambos emitem `http.server.request.duration` (semconv).
- Atenção: o Micrometer padrão do Spring Boot publica `http_server_requests_seconds`, outra métrica. Se usar só ele, ajuste `metrics.duration`, `status_label` (`status`) e `route_label` (`uri`) em `slos.json`, e confira os buckets (`management.metrics.distribution.slo`).
- Em todo serviço: `OTEL_SERVICE_NAME=<slug da stack>` (o mesmo nome do Deployment e de `docs/ops/slos.json`) e `OTEL_EXPORTER_OTLP_ENDPOINT` apontando para o OpenTelemetry Collector do cluster.
- O SLO depende do histograma `http.server.request.duration` (segundos, labels `http.route` e `http.response.status_code`), que chega ao Prometheus como `http_server_request_duration_seconds`. Não troque a unidade nem os buckets sem atualizar `metrics.buckets`.
- Logs em JSON com `trace_id`/`span_id` para correlacionar com traces; nunca registre PII ou segredos.

## Gate de cobertura (JaCoCo)
O CI roda o comando `coverage` da variante e falha abaixo do mínimo. Configure o JaCoCo no build no bootstrap; sem isso, o passo de cobertura do CI quebra (Gradle) ou não mede nada (Maven).

Gradle (Kotlin DSL):
```kotlin
plugins { jacoco }
jacoco { toolVersion = "0.8.16" }
tasks.jacocoTestReport { dependsOn(tasks.test) }
tasks.jacocoTestCoverageVerification {
    violationRules { rule { limit { counter = "LINE"; minimum = "0.80".toBigDecimal() } } }
}
tasks.check { dependsOn(tasks.jacocoTestCoverageVerification) }
```

Maven (`verify` passa a falhar abaixo do mínimo):
```xml
<plugin>
  <groupId>org.jacoco</groupId><artifactId>jacoco-maven-plugin</artifactId><version>0.8.16</version>
  <executions>
    <execution><id>prepare</id><goals><goal>prepare-agent</goal></goals></execution>
    <execution><id>check</id><goals><goal>check</goal></goals>
      <configuration><rules><rule><element>BUNDLE</element><limits><limit>
        <counter>LINE</counter><value>COVEREDRATIO</value><minimum>0.80</minimum>
      </limit></limits></rule></rules></configuration>
    </execution>
  </executions>
</plugin>
```
Use o mesmo valor de `--coverage-min` do bootstrap. Exclua da medição apenas código gerado (DTOs do OpenAPI, `*Application`), nunca regra de negócio.

## Health e deploy no Kubernetes
Spring Boot: ative os probes do Actuator (`management.endpoint.health.probes.enabled=true`): `/actuator/health/liveness` e `/actuator/health/readiness`. Porta padrão do chart: 8080 (`containerPort`). O container roda com UID numérico, filesystem read-only e `/tmp` gravável; não escreva fora de `/tmp`.

## Migrações
Flyway ou Liquibase. Prefira rodar como hook (`migrations.command`, imagem/entrypoint dedicado) a migrar no boot: com várias réplicas no boot, todas disputam o lock. Toda migração é compatível com a versão anterior (expand/contract): o chart roda a migração como hook antes do canary, e durante o canary e no rollback a versão antiga convive com o schema novo.
