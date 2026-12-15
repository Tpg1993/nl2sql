variable "namespace" {
  description = "Kubernetes namespace for NL2SQL deployment"
  type        = string
  default     = "nl2sql-prod"
}

variable "backend_replicas" {
  description = "Number of backend FastAPI replicas"
  type        = number
  default     = 2
}

variable "ingress_host" {
  description = "Ingress hostname for NL2SQL"
  type        = string
  default     = "nl2sql.example.com"
}

variable "jwt_secret_key" {
  description = "JWT signing secret"
  type        = string
  sensitive   = true
}

variable "oidc_issuer" {
  description = "OIDC Issuer URL for enterprise SSO"
  type        = string
  default     = ""
}

variable "alert_webhook_url" {
  description = "Webhook URL for KPI and Schema Drift alerts"
  type        = string
  default     = ""
}
