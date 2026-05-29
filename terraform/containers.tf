resource "azurerm_container_registry" "main" {
  name                = substr(replace("acr${var.prefix}${random_string.suffix.result}", "-", ""), 0, 50)
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "Basic"
  admin_enabled       = true
  tags                = var.tags
}

resource "null_resource" "backend_image" {
  triggers = {
    dockerfile   = filesha256("${path.module}/../apps/backend/Dockerfile")
    requirements = filesha256("${path.module}/../apps/backend/requirements.txt")
    source       = filesha256("${path.module}/../apps/backend/main.py")
    registry     = azurerm_container_registry.main.login_server
  }

  provisioner "local-exec" {
    interpreter = ["powershell", "-Command"]
    command     = "az acr build --no-logs --registry ${azurerm_container_registry.main.name} --image reminder-backend:latest ${path.module}/../apps/backend"
  }

  depends_on = [azurerm_container_registry.main]
}

resource "null_resource" "frontend_image" {
  triggers = {
    dockerfile = filesha256("${path.module}/../apps/frontend/Dockerfile")
    html       = filesha256("${path.module}/../apps/frontend/index.html")
    nginx      = filesha256("${path.module}/../apps/frontend/nginx.conf")
    registry   = azurerm_container_registry.main.login_server
  }

  provisioner "local-exec" {
    interpreter = ["powershell", "-Command"]
    command     = "az acr build --no-logs --registry ${azurerm_container_registry.main.name} --image reminder-frontend:latest ${path.module}/../apps/frontend"
  }

  depends_on = [azurerm_container_registry.main]
}

resource "azurerm_log_analytics_workspace" "containers" {
  name                = "log-${local.base_name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = var.tags
}

resource "azurerm_container_app_environment" "main" {
  name                       = "cae-${local.base_name}"
  location                   = azurerm_resource_group.main.location
  resource_group_name        = azurerm_resource_group.main.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.containers.id
  tags                       = var.tags
}

resource "azurerm_container_app" "backend" {
  name                         = "ca-${var.prefix}-backend"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  tags                         = var.tags

  identity {
    type = "SystemAssigned"
  }

  registry {
    server               = azurerm_container_registry.main.login_server
    username             = azurerm_container_registry.main.admin_username
    password_secret_name = "acr-password"
  }

  secret {
    name  = "acr-password"
    value = azurerm_container_registry.main.admin_password
  }

  template {
    min_replicas = 1
    max_replicas = 2
    revision_suffix = substr(null_resource.backend_image.id, 0, 10)

    container {
      name   = "backend"
      image  = "${azurerm_container_registry.main.login_server}/reminder-backend:latest"
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "PROJECT_ENDPOINT"
        value = "https://${local.foundry_account_name}.services.ai.azure.com/api/projects/${local.foundry_project_name}"
      }

      env {
        name  = "AGENT_ID"
        value = var.agent_id
      }
    }
  }

  ingress {
    external_enabled = true
    target_port      = 8000
    transport        = "http"

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  depends_on = [null_resource.backend_image]
}

resource "azurerm_container_app" "frontend" {
  name                         = "ca-${var.prefix}-frontend"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  tags                         = var.tags

  registry {
    server               = azurerm_container_registry.main.login_server
    username             = azurerm_container_registry.main.admin_username
    password_secret_name = "acr-password"
  }

  secret {
    name  = "acr-password"
    value = azurerm_container_registry.main.admin_password
  }

  template {
    min_replicas = 1
    max_replicas = 2
    revision_suffix = substr(null_resource.frontend_image.id, 0, 10)

    container {
      name   = "frontend"
      image  = "${azurerm_container_registry.main.login_server}/reminder-frontend:latest"
      cpu    = 0.25
      memory = "0.5Gi"

      env {
        name  = "BACKEND_URL_RUNTIME"
        value = "https://${azurerm_container_app.backend.ingress[0].fqdn}"
      }

      env {
        name  = "BACKEND_HOST"
        value = azurerm_container_app.backend.ingress[0].fqdn
      }
    }
  }

  ingress {
    external_enabled = true
    target_port      = 80
    transport        = "http"

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  depends_on = [null_resource.frontend_image]
}

# Grant backend managed identity access to the Foundry project (data plane)
resource "azurerm_role_assignment" "backend_foundry_user" {
  scope                = azapi_resource.foundry_account.id
  role_definition_name = "Cognitive Services User"
  principal_id         = azurerm_container_app.backend.identity[0].principal_id
}
