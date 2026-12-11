# managed-by: dev-squad (platform_iac.py). Remova esta linha para assumir o arquivo.
# Plataforma mínima que os serviços do dev-squad esperam no cluster:
#   - namespace dos serviços com Pod Security "restricted" (os charts gerados cumprem);
#   - kube-prometheus-stack (Prometheus Operator, Alertmanager, Grafana com sidecar de dashboards);
#   - Argo Rollouts (canary com análise pelos SLOs);
#   - OpenCost (custo por namespace/serviço/time a partir dos requests e do uso, no mesmo Prometheus).
# Fora do escopo (dependem do seu provedor): o cluster em si, DNS/TLS/ingress, banco de dados, OTel Collector.

locals {
  app_namespace = coalesce(var.app_namespace, var.environment)
  common_labels = {
    "app.kubernetes.io/managed-by" = "terraform"
    "dev-squad/environment"        = var.environment
  }
}

resource "kubernetes_namespace_v1" "app" {
  metadata {
    name = local.app_namespace
    labels = merge(local.common_labels, {
      "pod-security.kubernetes.io/enforce" = "restricted"
      "pod-security.kubernetes.io/audit"   = "restricted"
      "pod-security.kubernetes.io/warn"    = "restricted"
    })
  }
}

resource "kubernetes_namespace_v1" "monitoring" {
  metadata {
    name = "monitoring"
    # node-exporter precisa de hostNetwork/hostPID: este namespace não pode ser "restricted".
    labels = merge(local.common_labels, {
      "pod-security.kubernetes.io/enforce" = "privileged"
    })
  }
}

resource "kubernetes_namespace_v1" "argo_rollouts" {
  metadata {
    name = "argo-rollouts"
    labels = merge(local.common_labels, {
      "pod-security.kubernetes.io/enforce" = "baseline"
    })
  }
}

resource "helm_release" "kube_prometheus_stack" {
  # O nome do release precisa ser "kube-prometheus-stack": os PrometheusRule gerados usam o label
  # release=kube-prometheus-stack, que é o que o ruleSelector padrão do chart seleciona.
  name             = "kube-prometheus-stack"
  repository       = "https://prometheus-community.github.io/helm-charts"
  chart            = "kube-prometheus-stack"
  version          = var.chart_versions.kube_prometheus_stack
  namespace        = kubernetes_namespace_v1.monitoring.metadata[0].name
  create_namespace = false
  atomic           = true
  timeout          = 900

  values = [yamlencode({
    grafana = {
      sidecar = { dashboards = { enabled = true, searchNamespace = "ALL" } }
    }
  })]
}

resource "kubernetes_namespace_v1" "opencost" {
  metadata {
    name = "opencost"
    labels = merge(local.common_labels, {
      "pod-security.kubernetes.io/enforce" = "baseline"
    })
  }
}

resource "helm_release" "opencost" {
  name             = "opencost"
  repository       = "https://opencost.github.io/opencost-helm-chart"
  chart            = "opencost"
  version          = var.chart_versions.opencost
  namespace        = kubernetes_namespace_v1.opencost.metadata[0].name
  create_namespace = false
  atomic           = true
  timeout          = 600

  values = [yamlencode({
    opencost = {
      exporter = { defaultClusterId = coalesce(var.cluster_id, var.environment) }
      prometheus = {
        internal = {
          enabled       = true
          serviceName   = "kube-prometheus-stack-prometheus"
          namespaceName = kubernetes_namespace_v1.monitoring.metadata[0].name
          port          = 9090
        }
      }
      # Métricas de custo no Prometheus (o label release faz o kube-prometheus-stack selecionar o ServiceMonitor).
      metrics = {
        serviceMonitor = {
          enabled          = true
          additionalLabels = { release = "kube-prometheus-stack" }
        }
      }
    }
  })]

  depends_on = [helm_release.kube_prometheus_stack]
}

resource "helm_release" "argo_rollouts" {
  name             = "argo-rollouts"
  repository       = "https://argoproj.github.io/argo-helm"
  chart            = "argo-rollouts"
  version          = var.chart_versions.argo_rollouts
  namespace        = kubernetes_namespace_v1.argo_rollouts.metadata[0].name
  create_namespace = false
  atomic           = true
  timeout          = 600
}
