terraform {
  required_version = ">= 1.5.0"
  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.25"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.12"
    }
  }
}

resource "kubernetes_namespace" "nl2sql" {
  metadata {
    name = var.namespace
  }
}

resource "kubernetes_secret" "nl2sql_secrets" {
  metadata {
    name      = "nl2sql-app-secrets"
    namespace = kubernetes_namespace.nl2sql.metadata[0].name
  }

  data = {
    JWT_SECRET_KEY    = var.jwt_secret_key
    OIDC_ISSUER       = var.oidc_issuer
    ALERT_WEBHOOK_URL = var.alert_webhook_url
  }
}

resource "helm_release" "nl2sql" {
  name       = "nl2sql"
  namespace  = kubernetes_namespace.nl2sql.metadata[0].name
  chart      = "${path.module}/../helm/nl2sql"

  set {
    name  = "backend.replicaCount"
    value = var.backend_replicas
  }

  set {
    name  = "ingress.host"
    value = var.ingress_host
  }
}
