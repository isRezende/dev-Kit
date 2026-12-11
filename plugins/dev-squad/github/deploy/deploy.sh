#!/usr/bin/env bash
# managed-by: dev-squad (setup-github). Remova esta linha para assumir o arquivo.
# Deploy de uma imagem imutável (referência por digest) em um ambiente, com rollback automático.
#   deploy/deploy.sh <environment> <image@sha256:...> <service>
# Alvos: DEPLOY_TARGET=kubernetes (pronto) | custom (executa deploy/deploy-custom.sh com os mesmos argumentos).
# Kubernetes: com deploy/helm/<service>/Chart.yaml, usa Helm 4 (migrações como hook, canary com Argo Rollouts
# e análise pelos SLOs); sem chart, atualiza a imagem do Deployment <service> (modo legado).
set -Eeuo pipefail

ENVIRONMENT="${1:?uso: deploy.sh <environment> <image-ref> <service>}"
IMAGE="${2:?image-ref ausente}"
SERVICE="${3:?service ausente}"
TARGET="${DEPLOY_TARGET:?defina a variável de repositório DEPLOY_TARGET (kubernetes|custom)}"

[[ "$IMAGE" == *@sha256:* ]] || { echo "::error::use referência por digest (imutável): $IMAGE"; exit 2; }

smoke() {
  [[ -n "${SMOKE_URL:-}" ]] || return 0
  echo "smoke test: ${SMOKE_URL}"
  curl -fsS --retry 10 --retry-delay 6 --retry-all-errors --max-time 10 "$SMOKE_URL" >/dev/null
}

setup_kubeconfig() {
  : "${KUBE_CONFIG:?secret KUBE_CONFIG (kubeconfig em base64) ausente no environment ${ENVIRONMENT}}"
  KUBECONFIG_FILE="$(mktemp)"
  trap 'rm -f "$KUBECONFIG_FILE"' EXIT
  chmod 600 "$KUBECONFIG_FILE"
  printf '%s' "$KUBE_CONFIG" | base64 -d > "$KUBECONFIG_FILE"
  export KUBECONFIG="$KUBECONFIG_FILE"
}

apply_observability() {
  local ns="$1"
  if compgen -G "deploy/observability/${SERVICE}-*.yaml" >/dev/null; then
    echo "observabilidade: aplicando SLOs, alertas e dashboard de ${SERVICE}"
    kubectl -n "$ns" apply -f "deploy/observability/" --selector=app.kubernetes.io/managed-by=dev-squad \
      || echo "::warning::falha ao aplicar deploy/observability (o CRD PrometheusRule existe no cluster?)"
  fi
}

# Espera o Rollout do Argo convergir para a geração atual: Healthy = ok; Degraded = canary abortado.
wait_rollout() {
  local ns="$1" deadline=$((SECONDS + ${ROLLOUT_TIMEOUT_SECONDS:-1800})) gen observed phase
  while (( SECONDS < deadline )); do
    gen="$(kubectl -n "$ns" get "rollout/${SERVICE}" -o jsonpath='{.metadata.generation}')"
    observed="$(kubectl -n "$ns" get "rollout/${SERVICE}" -o jsonpath='{.status.observedGeneration}')"
    phase="$(kubectl -n "$ns" get "rollout/${SERVICE}" -o jsonpath='{.status.phase}')"
    if [[ "$observed" == "$gen" ]]; then
      case "$phase" in
        Healthy) echo "rollout ${SERVICE}: Healthy"; return 0 ;;
        Degraded) echo "::error::rollout ${SERVICE} Degraded (análise do canary reprovou ou pods não ficaram prontos)"; return 1 ;;
      esac
    fi
    echo "rollout ${SERVICE}: ${phase:-?} (geração ${observed:-?}/${gen})"
    sleep "${ROLLOUT_POLL_SECONDS:-15}"
  done
  echo "::error::rollout ${SERVICE} não concluiu em ${ROLLOUT_TIMEOUT_SECONDS:-1800}s"
  return 1
}

deploy_helm() {
  local ns="$1" chart="deploy/helm/${SERVICE}"
  local -a values=(-f "${chart}/values.yaml")
  [[ -f "${chart}/values-${ENVIRONMENT}.yaml" ]] && values+=(-f "${chart}/values-${ENVIRONMENT}.yaml")
  local -a image=(--set "image.repository=${IMAGE%@*}" --set "image.digest=${IMAGE#*@}")
  # Com canary (Rollout), o Helm espera só os hooks (migrações) e a prontidão é acompanhada pelo Argo
  # Rollouts (wait_rollout). Sem canary, o Helm espera os recursos (watcher).
  local canary=false wait=watcher rendered
  rendered="$(helm template "$SERVICE" "$chart" --namespace "$ns" "${values[@]}" "${image[@]}")"
  if grep -q '^kind: Rollout$' <<<"$rendered"; then
    canary=true wait=hookOnly
  fi

  echo "deploy ${SERVICE} -> ${ENVIRONMENT} (${ns}) via Helm: ${IMAGE} (canary: ${canary})"
  # Migrações rodam como hook pre-upgrade: se falharem, nada novo sobe e o Helm volta ao release anterior.
  if ! helm upgrade --install "$SERVICE" "$chart" --namespace "$ns" "${values[@]}" "${image[@]}" \
      --rollback-on-failure --wait="$wait" --timeout "${HELM_TIMEOUT:-10m}"; then
    echo "::error::helm upgrade falhou (migração, validação do chart ou pods); o Helm reverteu o release"
    exit 1
  fi
  if [[ "$canary" == "true" ]] && ! wait_rollout "$ns"; then
    rollback_helm "$ns"; exit 1
  fi
  if ! smoke; then
    echo "::error::smoke test falhou em ${ENVIRONMENT}"
    rollback_helm "$ns"; exit 1
  fi
}

rollback_helm() {
  local ns="$1"
  echo "revertendo ${SERVICE} para o release anterior"
  helm rollback "$SERVICE" 0 --namespace "$ns" --wait=watcher --timeout "${HELM_TIMEOUT:-10m}" \
    || echo "::error::helm rollback falhou: intervenção manual (helm history ${SERVICE} -n ${ns})"
}

deploy_kubernetes() {
  local ns="${K8S_NAMESPACE:-$ENVIRONMENT}"
  setup_kubeconfig
  apply_observability "$ns"
  if [[ -f "deploy/helm/${SERVICE}/Chart.yaml" ]]; then
    deploy_helm "$ns"
    return
  fi
  echo "deploy ${SERVICE} -> ${ENVIRONMENT} (${ns}): ${IMAGE} (modo legado, sem chart)"
  kubectl -n "$ns" set image "deployment/${SERVICE}" "${SERVICE}=${IMAGE}"
  if ! kubectl -n "$ns" rollout status "deployment/${SERVICE}" --timeout="${ROLLOUT_TIMEOUT:-300s}" || ! smoke; then
    echo "::error::rollout ou smoke test falhou em ${ENVIRONMENT}; revertendo ${SERVICE}"
    kubectl -n "$ns" rollout undo "deployment/${SERVICE}"
    kubectl -n "$ns" rollout status "deployment/${SERVICE}" --timeout="${ROLLOUT_TIMEOUT:-300s}" || true
    exit 1
  fi
}

case "$TARGET" in
  kubernetes) deploy_kubernetes ;;
  custom)
    custom="$(dirname "$0")/deploy-custom.sh"
    [[ -x "$custom" ]] || { echo "::error::crie ${custom} (executável) para DEPLOY_TARGET=custom"; exit 2; }
    "$custom" "$ENVIRONMENT" "$IMAGE" "$SERVICE"
    smoke
    ;;
  *) echo "::error::DEPLOY_TARGET desconhecido: ${TARGET} (kubernetes|custom)"; exit 2 ;;
esac
echo "ok: ${SERVICE} em ${ENVIRONMENT}"
