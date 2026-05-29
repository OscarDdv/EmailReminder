import datetime
import json
import logging
import os

import azure.functions as func
import requests
from azure.cosmos import CosmosClient


COSMOS_ENDPOINT = os.environ["COSMOS_ENDPOINT"]
COSMOS_KEY = os.environ["COSMOS_KEY"]
COSMOS_DATABASE_NAME = os.environ["COSMOS_DATABASE_NAME"]
COSMOS_CONTAINER_NAME = os.environ["COSMOS_CONTAINER_NAME"]
LOGIC_APP_REMINDER_WEBHOOK_URL = os.environ["LOGIC_APP_REMINDER_WEBHOOK_URL"]

client = CosmosClient(COSMOS_ENDPOINT, COSMOS_KEY)
container = client.get_database_client(COSMOS_DATABASE_NAME).get_container_client(COSMOS_CONTAINER_NAME)


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def main(mytimer: func.TimerRequest) -> None:
    now_utc = _utc_now_iso()

    query = "SELECT * FROM c WHERE c.status = @status AND c.scheduledAtUtc <= @now"
    params = [
        {"name": "@status", "value": "scheduled"},
        {"name": "@now", "value": now_utc},
    ]

    due_reminders = list(
        container.query_items(
            query=query,
            parameters=params,
            enable_cross_partition_query=True,
        )
    )

    if not due_reminders:
        logging.info("No reminders due at %s", now_utc)
        return

    logging.info("Found %d reminders due", len(due_reminders))

    for reminder in due_reminders:
        payload = {
            "email": reminder["email"],
            "subject": f"Reminder: {reminder['message']}",
            "body": f"This is your reminder: {reminder['message']}",
        }

        try:
            response = requests.post(
                LOGIC_APP_REMINDER_WEBHOOK_URL,
                headers={"Content-Type": "application/json"},
                data=json.dumps(payload),
                timeout=20,
            )
            response.raise_for_status()

            reminder["status"] = "sent"
            reminder["sentAtUtc"] = _utc_now_iso()
            container.replace_item(item=reminder["id"], body=reminder)
        except Exception as exc:
            logging.exception("Failed to send reminder id=%s: %s", reminder.get("id"), str(exc))
            reminder["status"] = "failed"
            reminder["lastError"] = str(exc)
            reminder["lastAttemptAtUtc"] = _utc_now_iso()
            container.replace_item(item=reminder["id"], body=reminder)
