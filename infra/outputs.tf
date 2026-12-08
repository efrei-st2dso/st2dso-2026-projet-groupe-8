output "portelune_api_url" {
  description = "URL publique HTTPS du coffre de documents Portelune"
  value       = "https://${azurerm_container_app.portelune.ingress[0].fqdn}"
}

output "storage_account_name" {
  description = "Nom du compte de stockage privé Portelune"
  value       = azurerm_storage_account.portelune.name
}

output "key_vault_name" {
  description = "Nom du Key Vault hébergeant le secret applicatif"
  value       = azurerm_key_vault.portelune.name
}
