package main

test_deny_public_storage_container {
  plan := {"resource_changes": [{
    "address": "azurerm_storage_container.dossiers",
    "type": "azurerm_storage_container",
    "change": {"after": {"container_access_type": "blob"}}
  }]}
  count(deny) > 0 with input as plan
}

test_allow_private_storage_container {
  plan := {"resource_changes": [{
    "address": "azurerm_storage_container.dossiers",
    "type": "azurerm_storage_container",
    "change": {"after": {"container_access_type": "private"}}
  }]}
  count(deny) == 0 with input as plan
}

test_deny_insecure_container_app {
  plan := {"resource_changes": [{
    "address": "azurerm_container_app.portelune",
    "type": "azurerm_container_app",
    "change": {"after": {"ingress": [{"allow_insecure_connections": true}]}}
  }]}
  count(deny) > 0 with input as plan
}

test_deny_key_vault_without_purge_protection {
  plan := {"resource_changes": [{
    "address": "azurerm_key_vault.portelune",
    "type": "azurerm_key_vault",
    "change": {"after": {"purge_protection_enabled": false}}
  }]}
  count(deny) > 0 with input as plan
}

test_allow_compliant_portelune_plan {
  plan := {"resource_changes": [
    {
      "address": "azurerm_storage_container.dossiers",
      "type": "azurerm_storage_container",
      "change": {"after": {"container_access_type": "private"}}
    },
    {
      "address": "azurerm_storage_account.portelune",
      "type": "azurerm_storage_account",
      "change": {"after": {"allow_nested_items_to_be_public": false, "min_tls_version": "TLS1_2", "https_traffic_only_enabled": true}}
    },
    {
      "address": "azurerm_container_app.portelune",
      "type": "azurerm_container_app",
      "change": {"after": {"ingress": [{"allow_insecure_connections": false}]}}
    },
    {
      "address": "azurerm_key_vault.portelune",
      "type": "azurerm_key_vault",
      "change": {"after": {"purge_protection_enabled": true}}
    }
  ]}
  count(deny) == 0 with input as plan
}
