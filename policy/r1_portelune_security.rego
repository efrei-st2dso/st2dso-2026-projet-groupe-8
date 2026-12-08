package main

# Règle 1 : Aucun conteneur Blob ne peut être public
deny[msg] {
  resource := input.resource_changes[_]
  resource.type == "azurerm_storage_container"
  after := resource.change.after
  after.container_access_type != "private"
  msg := sprintf("E5 - Violation : le conteneur '%s' doit être 'private' (trouvé : '%s')", [resource.address, after.container_access_type])
}

# Règle 2 : Le compte de stockage doit imposer HTTPS, TLS 1.2 et interdire les blobs publics imbriqués
deny[msg] {
  resource := input.resource_changes[_]
  resource.type == "azurerm_storage_account"
  after := resource.change.after
  after.allow_nested_items_to_be_public != false
  msg := sprintf("E5 - Violation : '%s' autorise l'accès public imbriqué", [resource.address])
}

deny[msg] {
  resource := input.resource_changes[_]
  resource.type == "azurerm_storage_account"
  after := resource.change.after
  after.min_tls_version != "TLS1_2"
  msg := sprintf("E5 - Violation : '%s' doit imposer TLS1_2", [resource.address])
}

deny[msg] {
  resource := input.resource_changes[_]
  resource.type == "azurerm_storage_account"
  after := resource.change.after
  after.https_traffic_only_enabled != true
  msg := sprintf("E5 - Violation : '%s' doit exiger HTTPS", [resource.address])
}

# Règle 3 : La Container App Portelune doit refuser les connexions HTTP non chiffrées
deny[msg] {
  resource := input.resource_changes[_]
  resource.type == "azurerm_container_app"
  ingress := resource.change.after.ingress[_]
  ingress.allow_insecure_connections != false
  msg := sprintf("E5 - Violation : '%s' autorise les connexions HTTP non chiffrées", [resource.address])
}

# Règle 4 : Le Key Vault doit activer la protection contre la purge définitive
deny[msg] {
  resource := input.resource_changes[_]
  resource.type == "azurerm_key_vault"
  after := resource.change.after
  after.purge_protection_enabled != true
  msg := sprintf("E5 - Violation : '%s' doit activer purge_protection_enabled", [resource.address])
}
