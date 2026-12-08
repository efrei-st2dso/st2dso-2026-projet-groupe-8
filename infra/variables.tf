variable "resource_group_name" {
  description = "Resource group du groupe, créé par le formateur"
  type        = string
}

variable "image" {
  description = "Image signée de Portelune (digest @sha256:...)"
  type        = string
}

variable "container_app_environment_name" {
  description = "Environnement Container Apps partagé"
  type        = string
  default     = "cae-st2dso-partage"
}

variable "container_app_environment_resource_group" {
  description = "Resource group de l'environnement partagé"
  type        = string
  default     = "rg-st2dso-partage"
}

variable "security_alert_email" {
  description = "Adresse e-mail recevant les alertes de sécurité Azure Monitor (E6)"
  type        = string
  default     = "secops-portelune@efrei.net"
}
