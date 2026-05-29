data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}

locals {
  base_name                  = lower(replace("${var.prefix}-${random_string.suffix.result}", "_", "-"))
  storage_account_name       = substr(lower(replace("st${var.prefix}${random_string.suffix.result}", "-", "")), 0, 24)
  cosmos_account_name        = substr(lower(replace("cosmos-${var.prefix}-${random_string.suffix.result}", "-", "")), 0, 44)
  foundry_account_name       = substr(lower(replace("ai-${var.prefix}-${random_string.suffix.result}", "_", "-")), 0, 64)
  foundry_project_name       = "${var.prefix}-project"
  reminder_agent_name        = "${var.prefix}-reminder-agent"
  reminder_logic_app_name    = "${var.prefix}-email-logic"
  function_app_name          = "${var.prefix}-func-${random_string.suffix.result}"
  app_service_plan_name      = "${var.prefix}-plan-${random_string.suffix.result}"
  cosmos_db_name             = "reminder-db"
  cosmos_container_name      = "reminders"
  reminder_openapi_tool_name = "createReminder"
}

resource "azurerm_resource_group" "main" {
  name     = "rg-${local.base_name}"
  location = var.location
  tags     = var.tags
}

resource "null_resource" "function_deps" {
  triggers = {
    requirements_hash = filesha256("${path.module}/function-src/requirements.txt")
  }

  provisioner "local-exec" {
    command     = "if (Test-Path '${path.module}/function-src/.python_packages') { Remove-Item -Recurse -Force '${path.module}/function-src/.python_packages' }; pip install --platform manylinux2014_x86_64 --implementation cp --python-version 3.11 --only-binary=:all: --upgrade --target '${path.module}/function-src/.python_packages/lib/site-packages' -r '${path.module}/function-src/requirements.txt'"
    interpreter = ["powershell", "-Command"]
  }
}

data "archive_file" "function_zip" {
  type        = "zip"
  source_dir  = "${path.module}/function-src"
  output_path = "${path.module}/build/reminder-function.zip"

  depends_on = [null_resource.function_deps]
}

resource "azurerm_storage_account" "function" {
  name                     = local.storage_account_name
  resource_group_name      = azurerm_resource_group.main.name
  location                 = azurerm_resource_group.main.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  min_tls_version          = "TLS1_2"
  tags                     = var.tags
}

resource "azurerm_service_plan" "function" {
  name                = local.app_service_plan_name
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  os_type             = "Linux"
  sku_name            = "B1"
  tags                = var.tags
}

resource "azurerm_cosmosdb_account" "main" {
  name                = local.cosmos_account_name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  offer_type          = "Standard"
  kind                = "GlobalDocumentDB"

  consistency_policy {
    consistency_level = "Session"
  }

  geo_location {
    location          = azurerm_resource_group.main.location
    failover_priority = 0
  }

  capabilities {
    name = "EnableServerless"
  }

  tags = var.tags
}

resource "azurerm_cosmosdb_sql_database" "reminders" {
  name                = local.cosmos_db_name
  resource_group_name = azurerm_resource_group.main.name
  account_name        = azurerm_cosmosdb_account.main.name
}

resource "azurerm_cosmosdb_sql_container" "reminders" {
  name                  = local.cosmos_container_name
  resource_group_name   = azurerm_resource_group.main.name
  account_name          = azurerm_cosmosdb_account.main.name
  database_name         = azurerm_cosmosdb_sql_database.reminders.name
  partition_key_paths = ["/email"]
  partition_key_version = 2
}

resource "azurerm_cosmosdb_sql_container" "verifications" {
  name                  = "verifications"
  resource_group_name   = azurerm_resource_group.main.name
  account_name          = azurerm_cosmosdb_account.main.name
  database_name         = azurerm_cosmosdb_sql_database.reminders.name
  partition_key_paths   = ["/email"]
  partition_key_version = 2
}

resource "azurerm_logic_app_workflow" "reminder_sender" {
  name                = local.reminder_logic_app_name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name

  workflow_parameters = {
    "$connections" = jsonencode({
      defaultValue = {}
      type         = "Object"
    })
  }

  parameters = {
    "$connections" = jsonencode({
      (var.office365_connection_name) = {
        connectionId   = var.office365_connection_id
        connectionName = var.office365_connection_name
        id             = "/subscriptions/${data.azurerm_client_config.current.subscription_id}/providers/Microsoft.Web/locations/${var.location}/managedApis/office365"
      }
    })
  }

  tags = var.tags
}

resource "azurerm_logic_app_trigger_http_request" "reminder_http_trigger" {
  name         = "when_reminder_due"
  logic_app_id = azurerm_logic_app_workflow.reminder_sender.id

  schema = jsonencode({
    type = "object"
    properties = {
      email   = { type = "string" }
      subject = { type = "string" }
      body    = { type = "string" }
    }
    required = ["email", "subject", "body"]
  })
}

resource "azurerm_logic_app_action_custom" "send_email_action" {
  name         = "send_reminder_email"
  logic_app_id = azurerm_logic_app_workflow.reminder_sender.id

  body = jsonencode({
    type = "ApiConnection"
    inputs = {
      host = {
        connection = {
          name = "@parameters('$connections')['${var.office365_connection_name}']['connectionId']"
        }
      }
      method = "post"
      path   = "/v2/Mail"
      body = {
        To      = "@triggerBody()?['email']"
        Subject = "@triggerBody()?['subject']"
        Body    = "@triggerBody()?['body']"
      }
    }
    runAfter = {}
  })
}

resource "azurerm_logic_app_action_custom" "ack_response" {
  name         = "response"
  logic_app_id = azurerm_logic_app_workflow.reminder_sender.id

  body = jsonencode({
    type = "Response"
    kind = "Http"
    inputs = {
      statusCode = 200
      body = {
        status = "queued"
      }
    }
    runAfter = {
      send_reminder_email = ["Succeeded"]
    }
  })

  depends_on = [azurerm_logic_app_action_custom.send_email_action]
}

resource "azurerm_linux_function_app" "reminder" {
  name                = local.function_app_name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name

  service_plan_id            = azurerm_service_plan.function.id
  storage_account_name       = azurerm_storage_account.function.name
  storage_account_access_key = azurerm_storage_account.function.primary_access_key

  functions_extension_version = "~4"
  zip_deploy_file             = data.archive_file.function_zip.output_path

  identity {
    type = "SystemAssigned"
  }

  site_config {
    always_on = true
    application_stack {
      python_version = "3.11"
    }
  }

  app_settings = {
    FUNCTIONS_WORKER_RUNTIME       = "python"
    FUNCTION_TIME_ZONE             = var.function_time_zone
    COSMOS_ENDPOINT                = azurerm_cosmosdb_account.main.endpoint
    COSMOS_KEY                     = azurerm_cosmosdb_account.main.primary_key
    COSMOS_DATABASE_NAME           = azurerm_cosmosdb_sql_database.reminders.name
    COSMOS_CONTAINER_NAME          = azurerm_cosmosdb_sql_container.reminders.name
    COSMOS_VERIFICATIONS_CONTAINER_NAME = azurerm_cosmosdb_sql_container.verifications.name
    LOGIC_APP_REMINDER_WEBHOOK_URL = azurerm_logic_app_trigger_http_request.reminder_http_trigger.callback_url
    WEBSITE_RUN_FROM_PACKAGE       = "1"
  }

  tags = var.tags

  depends_on = [
    azurerm_logic_app_action_custom.ack_response
  ]
}

resource "azapi_resource" "foundry_account" {
  type      = "Microsoft.CognitiveServices/accounts@2025-06-01"
  name      = local.foundry_account_name
  parent_id = azurerm_resource_group.main.id
  location  = azurerm_resource_group.main.location
  tags      = var.tags

  identity {
    type = "SystemAssigned"
  }

  body = {
    kind = "AIServices"
    sku = {
      name = "S0"
    }
    properties = {
      customSubDomainName    = lower(replace(local.foundry_account_name, "_", "-"))
      allowProjectManagement = true
    }
  }
}

resource "azapi_resource" "gpt5_deployment" {
  type      = "Microsoft.CognitiveServices/accounts/deployments@2025-06-01"
  name      = var.gpt5_deployment_name
  parent_id = azapi_resource.foundry_account.id

  body = {
    sku = {
      name     = "GlobalStandard"
      capacity = 30
    }
    properties = {
      model = {
        format  = "OpenAI"
        name    = "gpt-4o"
        version = "2024-11-20"
      }
      raiPolicyName        = "Microsoft.Default"
      versionUpgradeOption = "NoAutoUpgrade"
    }
  }
}

resource "azapi_resource" "foundry_project" {
  type                      = "Microsoft.CognitiveServices/accounts/projects@2025-06-01"
  name                      = local.foundry_project_name
  location                  = azurerm_resource_group.main.location
  parent_id                 = azapi_resource.foundry_account.id
  schema_validation_enabled = false

  identity {
    type = "SystemAssigned"
  }

  body = {
    properties = {
      description = "Project for email reminder agent"
      displayName = "Email Reminder Project"
    }
  }

  timeouts {
    create = "60m"
    update = "60m"
    delete = "60m"
  }

  depends_on = [azapi_resource.gpt5_deployment]
}

# NOTE:
# Foundry agents are data-plane objects (not ARM resources) and cannot be
# created through azurerm or azapi providers. Use the helper script
# scripts/create_agent.py after `terraform apply` succeeds.
# See README.md for instructions.
