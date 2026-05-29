output "resource_group_name" {
  description = "Resource group containing the deployment."
  value       = azurerm_resource_group.main.name
}

output "function_app_name" {
  description = "Function App hosting reminder endpoints and timer dispatcher."
  value       = azurerm_linux_function_app.reminder.name
}

output "create_reminder_url" {
  description = "HTTP endpoint used by the Foundry agent tool to create reminders."
  value       = "https://${azurerm_linux_function_app.reminder.default_hostname}/api/reminders"
}

output "logic_app_trigger_callback_url" {
  description = "Callback URL that the timer function uses to trigger email sends."
  value       = azurerm_logic_app_trigger_http_request.reminder_http_trigger.callback_url
  sensitive   = true
}

output "cosmos_reminder_container" {
  description = "Cosmos DB SQL container that stores scheduled reminders."
  value       = azurerm_cosmosdb_sql_container.reminders.name
}

output "foundry_project_id" {
  description = "Azure AI Foundry project resource ID."
  value       = azapi_resource.foundry_project.id
}

output "foundry_project_name" {
  description = "Azure AI Foundry project name (used by the agent helper script)."
  value       = local.foundry_project_name
}

output "foundry_account_name" {
  description = "Azure AI Foundry account name (used by the agent helper script)."
  value       = local.foundry_account_name
}

output "gpt_model_deployment_name" {
  description = "Model deployment name to be used by the agent."
  value       = var.gpt5_deployment_name
}

output "container_registry_name" {
  description = "Azure Container Registry hosting frontend and backend images."
  value       = azurerm_container_registry.main.name
}

output "frontend_url" {
  description = "Public URL of the chat frontend."
  value       = "https://${azurerm_container_app.frontend.ingress[0].fqdn}"
}

output "backend_url" {
  description = "Public URL of the chat backend API."
  value       = "https://${azurerm_container_app.backend.ingress[0].fqdn}"
}
