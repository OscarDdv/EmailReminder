variable "prefix" {
  description = "Name prefix used for all resources."
  type        = string
  default     = "emailremind"
}

variable "location" {
  description = "Azure region."
  type        = string
  default     = "italynorth"
}

variable "gpt5_deployment_name" {
  description = "Deployment name for the GPT-5 chat model in Azure AI Foundry."
  type        = string
  default     = "gpt5-chat-reminder"
}

variable "office365_connection_id" {
  description = "Resource ID of an existing Office 365 Logic App API connection."
  type        = string
  default     = "/subscriptions/75064c8d-032e-48cc-90de-49356e63de94/resourceGroups/rg-shared-connections/providers/Microsoft.Web/connections/office365"
}

variable "office365_connection_name" {
  description = "Name of the Office 365 API connection object."
  type        = string
  default     = "office365"
}

variable "function_time_zone" {
  description = "Time zone used by Azure Functions timer context. Keep UTC unless you have a strict local requirement."
  type        = string
  default     = "UTC"
}

variable "tags" {
  description = "Tags applied to supported resources."
  type        = map(string)
  default = {
    workload = "email-reminder-agent"
    managed  = "terraform"
  }
}

variable "agent_id" {
  description = "Foundry agent ID (obtained from scripts/create_agent.py). Leave empty before first agent creation, then set and re-apply to wire up the backend."
  type        = string
  default     = ""
}
