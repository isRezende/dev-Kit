# managed-by: dev-squad (platform_iac.py). Remova esta linha para assumir o arquivo.
output "app_namespace" {
  description = "Namespace dos serviços (use como K8S_NAMESPACE)."
  value       = kubernetes_namespace_v1.app.metadata[0].name
}

output "prometheus_address" {
  description = "Endereço do Prometheus para rollout.analysis.prometheusAddress nos values dos charts."
  value       = "http://kube-prometheus-stack-prometheus.${kubernetes_namespace_v1.monitoring.metadata[0].name}.svc:9090"
}
