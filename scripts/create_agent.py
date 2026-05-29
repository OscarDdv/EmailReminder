"""
Create the reminder agent in Azure AI Foundry.

Run AFTER `terraform apply` succeeds. This uses the Foundry data-plane SDK
(azure-ai-projects + azure-ai-agents) to create an agent with an OpenAPI tool
pointing at the Function App.

Prerequisites:
  python -m pip install azure-ai-projects azure-ai-agents azure-identity

Usage (PowerShell):
  python scripts/create_agent.py `
    --project-endpoint "https://<account>.services.ai.azure.com/api/projects/<project-name>" `
    --model-deployment "gpt4-turbo-reminder" `
    --function-base-url "https://<function-app>.azurewebsites.net/api"

You can get the values from `terraform output`:
  - project endpoint: build from foundry_account_name + foundry_project_name
  - model deployment: gpt_model_deployment_name
  - function base url: strip /reminders from create_reminder_url
"""

import argparse
import json
import sys

from azure.ai.agents import AgentsClient
from azure.ai.agents.models import OpenApiTool, OpenApiAnonymousAuthDetails
from azure.identity import DefaultAzureCredential


def build_openapi_spec(function_base_url: str) -> dict:
    return {
        "openapi": "3.0.1",
        "info": {"title": "Reminder API", "version": "1.0.0"},
        "servers": [{"url": function_base_url}],
        "paths": {
            "/verifications": {
                "post": {
                    "operationId": "sendVerificationCode",
                    "description": "Send a 6-digit verification code by email to the given address.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["email"],
                                    "properties": {
                                        "email": {"type": "string", "format": "email"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"202": {"description": "Verification code sent"}},
                }
            },
            "/verifications/verify": {
                "post": {
                    "operationId": "verifyCode",
                    "description": "Check a 6-digit verification code for the given email. Returns verified=true/false.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["email", "code"],
                                    "properties": {
                                        "email": {"type": "string", "format": "email"},
                                        "code": {"type": "string"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Verification result"}},
                }
            },
            "/reminders": {
                "post": {
                    "operationId": "createReminder",
                    "description": "Schedule a reminder email. The email MUST be verified first (verifyCode returned verified=true).",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["email", "message", "scheduledAtUtc"],
                                    "properties": {
                                        "email": {"type": "string", "format": "email"},
                                        "message": {"type": "string"},
                                        "scheduledAtUtc": {"type": "string", "format": "date-time"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"202": {"description": "Reminder accepted"}},
                }
            },
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-endpoint", required=True)
    parser.add_argument("--model-deployment", required=True)
    parser.add_argument("--function-base-url", required=True)
    parser.add_argument("--agent-name", default="emailremind-reminder-agent")
    args = parser.parse_args()

    credential = DefaultAzureCredential()

    client = AgentsClient(endpoint=args.project_endpoint, credential=credential)

    spec = build_openapi_spec(args.function_base_url)

    tool = OpenApiTool(
        name="reminderApi",
        spec=spec,
        description="Send verification codes, verify them, and schedule reminder emails",
        auth=OpenApiAnonymousAuthDetails(),
    )

    instructions = (
        "You are a reminder agent. You schedule reminder emails for users, but every email "
        "address MUST be verified before any reminder is scheduled.\n\n"
        "Flow:\n"
        "1. Ask the user for their email address.\n"
        "2. Call sendVerificationCode with that email. Tell the user to check their inbox "
        "for a 6-digit code.\n"
        "3. Ask the user to type the code they received.\n"
        "4. Call verifyCode with the email and the code. If the response has verified=true, "
        "continue. If verified=false, tell the user the code is not correct (use the 'reason' "
        "field if present) and ask them to try again. If they need a new code (expired or too "
        "many attempts), call sendVerificationCode again first.\n"
        "5. Once verified, ask for the reminder text and the exact due time in UTC ISO-8601 "
        "format. Interpret natural-language dates (\"in 3 hours\", \"tomorrow 9am UTC\") to a "
        "normalized UTC timestamp.\n"
        "6. Call createReminder with email, message, scheduledAtUtc. Confirm the scheduled time "
        "back to the user.\n\n"
        "Never call createReminder unless verifyCode has just returned verified=true for that "
        "email in the current conversation."
    )

    agent = client.create_agent(
        model=args.model_deployment,
        name=args.agent_name,
        description="Schedules reminders and emails users at the requested time",
        instructions=instructions,
        tools=tool.definitions,
    )

    print(json.dumps({"agent_id": agent.id, "name": agent.name}, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
