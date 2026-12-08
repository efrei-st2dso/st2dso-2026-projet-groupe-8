data "azurerm_resource_group" "rg" {
  name = var.resource_group_name
}

data "azurerm_client_config" "current" {}

data "azurerm_container_app_environment" "env" {
  name                = var.container_app_environment_name
  resource_group_name = var.container_app_environment_resource_group
}

locals {
  groupe = trimprefix(var.resource_group_name, "rg-st2dso-")
}

resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}

# --- 1. Identité managée dédiée (zéro secret connu des développeurs - E2) ---

resource "azurerm_user_assigned_identity" "portelune" {
  name                = "id-portelune-${local.groupe}"
  location            = data.azurerm_resource_group.rg.location
  resource_group_name = data.azurerm_resource_group.rg.name
}

# --- 2. Stockage chiffré et privé des pièces justificatives (rétention 30j) ---

resource "azurerm_storage_account" "portelune" {
  name                            = "stportelune${random_string.suffix.result}"
  resource_group_name             = data.azurerm_resource_group.rg.name
  location                        = data.azurerm_resource_group.rg.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
}

resource "azurerm_storage_container" "dossiers" {
  name                  = "dossiers"
  storage_account_id    = azurerm_storage_account.portelune.id
  container_access_type = "private"
}

resource "azurerm_storage_management_policy" "retention_30j" {
  storage_account_id = azurerm_storage_account.portelune.id

  rule {
    name    = "purge-pieces-30-jours"
    enabled = true
    filters {
      prefix_match = ["dossiers/files/"]
      blob_types   = ["blockBlob"]
    }
    actions {
      base_blob {
        delete_after_days_since_modification_greater_than = 30
      }
    }
  }
}

resource "azurerm_role_assignment" "portelune_storage" {
  scope                = azurerm_storage_account.portelune.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.portelune.principal_id
}

# --- 3. Azure Key Vault : génération et injection sécurisée du secret (E2) ---

resource "random_password" "agent_auth_secret" {
  length  = 48
  special = false
}

resource "azurerm_key_vault" "portelune" {
  name                       = "kv-portelune-${random_string.suffix.result}"
  location                   = data.azurerm_resource_group.rg.location
  resource_group_name        = data.azurerm_resource_group.rg.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  soft_delete_retention_days = 7
  purge_protection_enabled   = true
}

resource "azurerm_key_vault_access_policy" "terraform_ci" {
  key_vault_id = azurerm_key_vault.portelune.id
  tenant_id    = data.azurerm_client_config.current.tenant_id
  object_id    = data.azurerm_client_config.current.object_id

  secret_permissions = ["Get", "List", "Set", "Delete", "Purge", "Recover"]
}

resource "azurerm_key_vault_access_policy" "app_read" {
  key_vault_id = azurerm_key_vault.portelune.id
  tenant_id    = data.azurerm_client_config.current.tenant_id
  object_id    = azurerm_user_assigned_identity.portelune.principal_id

  secret_permissions = ["Get", "List"]
}

resource "azurerm_key_vault_secret" "agent_auth" {
  name         = "agent-auth-secret"
  value        = random_password.agent_auth_secret.result
  key_vault_id = azurerm_key_vault.portelune.id

  depends_on = [azurerm_key_vault_access_policy.terraform_ci]
}

# --- 4. API Coffre Portelune et Job quotidien de purge (Container Apps) ---

resource "azurerm_container_app" "portelune" {
  name                         = "ca-portelune-${local.groupe}"
  container_app_environment_id = data.azurerm_container_app_environment.env.id
  resource_group_name          = data.azurerm_resource_group.rg.name
  revision_mode                = "Single"

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.portelune.id]
  }

  secret {
    name                = "agent-auth-secret"
    key_vault_secret_id = azurerm_key_vault_secret.agent_auth.versionless_id
    identity            = azurerm_user_assigned_identity.portelune.id
  }

  template {
    min_replicas = 0
    max_replicas = 2

    container {
      name   = "portelune-api"
      image  = var.image
      cpu    = 0.25
      memory = "0.5Gi"

      env {
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.portelune.client_id
      }

      env {
        name  = "STORAGE_ACCOUNT_URL"
        value = azurerm_storage_account.portelune.primary_blob_endpoint
      }

      env {
        name  = "STORAGE_CONTAINER_NAME"
        value = azurerm_storage_container.dossiers.name
      }

      env {
        name        = "AGENT_AUTH_SECRET"
        secret_name = "agent-auth-secret"
      }
    }
  }

  ingress {
    external_enabled           = true
    target_port                = 8000
    allow_insecure_connections = false

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  depends_on = [
    azurerm_key_vault_access_policy.app_read,
    azurerm_role_assignment.portelune_storage
  ]
}

resource "azurerm_container_app_job" "purge" {
  name                         = "caj-portelune-purge-${local.groupe}"
  location                     = data.azurerm_container_app_environment.env.location
  resource_group_name          = data.azurerm_resource_group.rg.name
  container_app_environment_id = data.azurerm_container_app_environment.env.id
  replica_timeout_in_seconds   = 300

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.portelune.id]
  }

  schedule_trigger_config {
    cron_expression          = "0 3 * * *"
    parallelism              = 1
    replica_completion_count = 1
  }

  template {
    container {
      name    = "purge-worker"
      image   = var.image
      cpu     = 0.25
      memory  = "0.5Gi"
      command = ["python", "-m", "portelune.worker"]

      env {
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.portelune.client_id
      }

      env {
        name  = "STORAGE_ACCOUNT_URL"
        value = azurerm_storage_account.portelune.primary_blob_endpoint
      }

      env {
        name  = "STORAGE_CONTAINER_NAME"
        value = azurerm_storage_container.dossiers.name
      }
    }
  }

  depends_on = [azurerm_role_assignment.portelune_storage]
}

# --- 5. Supervision, Journalisation et Alerte Sécurité (E6) ---

resource "azurerm_log_analytics_workspace" "portelune" {
  name                = "law-portelune-${local.groupe}"
  location            = data.azurerm_resource_group.rg.location
  resource_group_name = data.azurerm_resource_group.rg.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

resource "azurerm_monitor_diagnostic_setting" "kv_audit" {
  name                       = "diag-kv-portelune"
  target_resource_id         = azurerm_key_vault.portelune.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.portelune.id

  enabled_log {
    category = "AuditEvent"
  }
}

resource "azurerm_monitor_action_group" "secops" {
  name                = "ag-portelune-secops"
  resource_group_name = data.azurerm_resource_group.rg.name
  short_name          = "PorteluneSec"

  email_receiver {
    name                    = "EquipeSecOpsPortelune"
    email_address           = var.security_alert_email
    use_common_alert_schema = true
  }
}

resource "azurerm_monitor_metric_alert" "brute_force_requests" {
  name                = "alerte-pic-requetes-portelune"
  resource_group_name = data.azurerm_resource_group.rg.name
  scopes              = [azurerm_container_app.portelune.id]
  description         = "Détection d'une rafale anormale de requêtes (brute-force lien candidat / IDOR) sur Portelune (E6)"
  severity            = 1
  frequency           = "PT1M"
  window_size         = "PT5M"

  criteria {
    metric_namespace = "Microsoft.App/containerApps"
    metric_name      = "Requests"
    aggregation      = "Total"
    operator         = "GreaterThan"
    threshold        = 100
  }

  action {
    action_group_id = azurerm_monitor_action_group.secops.id
  }
}
