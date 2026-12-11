# managed-by: dev-squad (platform_iac.py). Remova esta linha para assumir o arquivo.
terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 3.6"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.3"
    }
  }

  # Estado no próprio cluster (Secret + lease para lock). Configuração parcial por ambiente:
  #   terraform init -backend-config=backend-<ambiente>.hcl -backend-config="config_path=<kubeconfig>"
  # Para S3/GCS/AzureRM, troque o tipo do backend aqui e o conteúdo de backend-<ambiente>.hcl.
  backend "kubernetes" {}
}
