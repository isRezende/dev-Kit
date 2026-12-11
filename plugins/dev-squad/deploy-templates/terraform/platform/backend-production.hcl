# Backend do estado de production (sem segredos: a credencial vem do kubeconfig, -backend-config="config_path=...").
# Usa o contexto atual do kubeconfig; para fixar um, acrescente config_context = "<contexto>".
secret_suffix = "platform-production"
namespace     = "kube-system"
