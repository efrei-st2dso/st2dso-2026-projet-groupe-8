variable "resource_group_name" {
  description = "Resource group dédié au projet (rg-st2dso-projet-groupe-8)"
  type        = string
}

variable "location" {
  description = "Région Azure du projet (francecentral)"
  type        = string
  default     = "francecentral"
}

variable "container_app_environment_id" {
  description = "Identifiant complet de l'environnement Container Apps partagé"
  type        = string
}

variable "image" {
  description = "Image signée de Portelune (digest @sha256:...)"
  type        = string
}

variable "security_alert_email" {
  description = "Adresse e-mail recevant les alertes de sécurité Azure Monitor (E6)"
  type        = string
  default     = "secops-portelune@efrei.net"
}
