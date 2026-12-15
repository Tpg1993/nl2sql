output "namespace" {
  value = kubernetes_namespace.nl2sql.metadata[0].name
}

output "helm_release_name" {
  value = helm_release.nl2sql.name
}

output "ingress_url" {
  value = "https://${var.ingress_host}"
}
