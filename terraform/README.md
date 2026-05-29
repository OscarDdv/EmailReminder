# Email Reminder Agent on Azure AI Foundry (Terraform)

This Terraform project deploys:
- Azure AI Foundry account + project
- GPT-5 model deployment (`gpt-5`)
- Foundry agent configured with an OpenAPI tool (`createReminder`)
- Cosmos DB (serverless) with `reminder-db/reminders`
- Azure Function App (Python):
  - `POST /api/reminders` to create reminder records
  - Timer trigger every minute to dispatch due reminders
- Logic App workflow endpoint that sends reminder emails using Office 365 connector

## Architecture

1. User talks to the Foundry agent (example: "My email is abc@outlook.com, remind me to wash dishes in 3 hours").
2. Agent resolves the date/time and calls `createReminder` tool.
3. `createReminder` function writes `{email, message, scheduledAtUtc}` to Cosmos DB.
4. Timer function runs every minute, picks due reminders, and calls Logic App webhook.
5. Logic App sends email and returns 200.
6. Function marks reminder as `sent` in Cosmos DB.

## Prerequisites

- Terraform >= 1.7
- Azure CLI authenticated (`az login`)
- Azure subscription with:
  - Azure AI Foundry / Azure OpenAI access for `gpt-5`
  - Rights to create Logic Apps, Functions, Cosmos DB
- Existing Office 365 API connection for Logic App (authorized)

## Configure

Create `terraform.tfvars`:

```hcl
prefix                   = "emailremind"
location                 = "swedencentral"
gpt5_deployment_name     = "gpt5-reminder"
office365_connection_id  = "/subscriptions/<subId>/resourceGroups/<rg>/providers/Microsoft.Web/connections/<office365-connection-name>"
office365_connection_name = "office365"
```

## Deploy

```powershell
cd terraform
terraform init
terraform plan
terraform apply
```

## Important Notes

- The Logic App uses your existing Office 365 connection. Make sure it is authenticated, otherwise email actions fail.
- `gpt-5` availability depends on your region and subscription approvals.
- Agent and project resources are deployed with `azapi` preview APIs. If an API version is unavailable in your tenant, update API versions in `main.tf`.
- HTTP trigger for `CreateReminder` is set to anonymous for easier agent tool invocation. For production, secure this endpoint (keys, APIM, auth).

## Test End-to-End

1. Use `create_reminder_url` output to submit a reminder manually:

```powershell
$body = @{
  email = "abc@outlook.com"
  message = "wash the dishes"
  scheduledAtUtc = "2026-05-27T23:00:00Z"
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri "<create_reminder_url>" -Body $body -ContentType "application/json"
```

2. Wait for timer cycle (up to 1 minute).
3. Check email inbox.
4. Check Cosmos item status (`scheduled` -> `sent` or `failed`).

## Agent Behavior (prompt/instructions)

The agent is configured to:
- Collect `email`, `message`, and `scheduledAtUtc` in UTC
- Call `createReminder` tool
- Confirm scheduled reminder time back to the user

For natural language dates ("in 3 hours", "11 AM tomorrow"), the LLM performs interpretation and submits normalized UTC timestamp.

## Chat Frontend + Backend (Azure Container Apps)

A simple two-container chat UI is also deployed:

- `apps/backend` — FastAPI app exposing `POST /chat`. Wraps the Foundry Agents SDK and reuses a `thread_id` per conversation so the agent has memory.
- `apps/frontend` — Static HTML + nginx. Stores `thread_id` in `localStorage` and posts user messages to the backend.

Infra (in `terraform/containers.tf`): Azure Container Registry, Log Analytics workspace, Container App Environment, two Container Apps, and a `Cognitive Services User` role assignment so the backend's managed identity can call the Foundry data-plane.

### Deploy order

The backend needs the `AGENT_ID` of the Foundry agent. So:

1. First apply (creates infra + builds images; backend starts without a usable `AGENT_ID`):

   ```powershell
   terraform apply
   ```

2. Create the agent and capture its ID:

   ```powershell
   python scripts/create_agent.py `
     --project-endpoint "https://$(terraform output -raw foundry_account_name).services.ai.azure.com/api/projects/$(terraform output -raw foundry_project_name)" `
     --model-deployment (terraform output -raw gpt_model_deployment_name) `
     --function-base-url "$(terraform output -raw create_reminder_url -replace '/reminders$','')"
   ```

3. Re-apply with the agent ID so the backend container picks it up:

   ```powershell
   terraform apply -var "agent_id=<agent_id_from_step_2>"
   ```

4. Open the frontend:

   ```powershell
   terraform output frontend_url
   ```

### Iterating on the apps

Any change to `apps/backend/**` or `apps/frontend/**` retriggers `az acr build` via the `null_resource` hashes. The container apps pull `:latest` on next revision; bump them with `terraform apply` (or `az containerapp update`).

