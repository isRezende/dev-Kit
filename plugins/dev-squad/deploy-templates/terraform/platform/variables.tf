# managed-by: dev-squad (platform_iac.py). Remova esta linha para assumir o arquivo.
variable "environment" {
  description = "Ambiente do cluster (staging ou production)."
  type        = string
  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment precisa ser staging ou production."
  }
}

variable "kubeconfig_path" {
  description = "Kubeconfig com permissão de administrador do cluster (só para este Terraform; o deploy usa outra credencial)."
  type        = string
  default     = "~/.kube/config"
}

variable "kube_context" {
  description = "Contexto do kubeconfig. null usa o contexto atual."
  type        = string
  default     = null
}

variable "app_namespace" {
  description = "Namespace dos serviços. Padrão: o nome do ambiente (igual ao K8S_NAMESPACE do deploy)."
  type        = string
  default     = null
}

variable "chart_versions" {
  description = "Versões fixas dos charts de plataforma. Atualize por PR, lendo o changelog."
  type = object({
    kube_prometheus_stack = string
    argo_rollouts         = string
    opencost              = string
  })
  default = {
    kube_prometheus_stack = "__KPS_VERSION__"
    argo_rollouts         = "__ARGO_ROLLOUTS_VERSION__"
    opencost              = "__OPENCOST_VERSION__"
  }
}

variable "cluster_id" {
  description = "Identificador do cluster nos relatórios de custo do OpenCost."
  type        = string
  default     = null
}
