# managed-by: dev-squad (platform_iac.py). Remova esta linha para assumir o arquivo.
provider "kubernetes" {
  config_path    = var.kubeconfig_path
  config_context = var.kube_context
}

# helm provider v3: `kubernetes` é atributo (objeto), não bloco.
provider "helm" {
  kubernetes = {
    config_path    = var.kubeconfig_path
    config_context = var.kube_context
  }
}
