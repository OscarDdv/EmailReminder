# EmailRemindProject

End-to-end Azure email reminder system: a chat UI talks to an Azure AI Foundry agent that schedules reminder emails through Cosmos DB, an Azure Function, and a Logic App. Email addresses are verified with a 6-digit code before any reminder is scheduled.

## Architecture

- **Frontend container** (`apps/frontend`) — nginx serving a vanilla-JS chat UI, proxying `/api/*` to the backend.
- **Backend container** (`apps/backend`) — FastAPI; relays chat to the Foundry agent and injects the current UTC time into every run.
- **Azure AI Foundry** — Project + agent (`gpt5-chat-reminder`) with three OpenAPI tools: `sendVerificationCode`, `verifyCode`, `createReminder`.
- **Azure Function App** (`terraform/function-src`) — `SendVerification`, `VerifyCode`, `CreateReminder` HTTP functions + `DispatchReminders` timer.
- **Cosmos DB** — `verifications` and `reminders` containers (partition `/email`).
- **Logic App** — generic `{email, subject, body}` mailer connected to Office 365.

All infra is in `italynorth` and provisioned by Terraform.

## Deploy

```powershell
cd terraform
terraform init
terraform apply -auto-approve
python ..\scripts\create_agent.py `
  --project-endpoint "<project endpoint>" `
  --model-deployment "gpt5-chat-reminder" `
  --function-base-url "https://<function-app>.azurewebsites.net/api"
terraform apply -auto-approve -var "agent_id=<asst_... id returned above>"
```

The frontend URL is in `terraform output frontend_url`.
