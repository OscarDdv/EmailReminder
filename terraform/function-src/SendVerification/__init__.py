import datetime
import json
import os
import random

import azure.functions as func
import requests
from azure.cosmos import CosmosClient


COSMOS_ENDPOINT = os.environ["COSMOS_ENDPOINT"]
COSMOS_KEY = os.environ["COSMOS_KEY"]
COSMOS_DATABASE_NAME = os.environ["COSMOS_DATABASE_NAME"]
COSMOS_VERIFICATIONS_CONTAINER_NAME = os.environ["COSMOS_VERIFICATIONS_CONTAINER_NAME"]
LOGIC_APP_REMINDER_WEBHOOK_URL = os.environ["LOGIC_APP_REMINDER_WEBHOOK_URL"]

CODE_TTL_MINUTES = 10

client = CosmosClient(COSMOS_ENDPOINT, COSMOS_KEY)
container = client.get_database_client(COSMOS_DATABASE_NAME).get_container_client(COSMOS_VERIFICATIONS_CONTAINER_NAME)


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(dt: datetime.datetime) -> str:
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def main(req: func.HttpRequest) -> func.HttpResponse:
    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse(json.dumps({"error": "Body must be valid JSON"}), status_code=400, mimetype="application/json")

    email = (body.get("email") or "").strip().lower()
    if not email:
        return func.HttpResponse(json.dumps({"error": "email is required"}), status_code=400, mimetype="application/json")

    code = f"{random.randint(0, 999999):06d}"
    now = _utc_now()
    doc = {
        "id": email,
        "email": email,
        "code": code,
        "verified": False,
        "attempts": 0,
        "createdAtUtc": _iso(now),
        "expiresAtUtc": _iso(now + datetime.timedelta(minutes=CODE_TTL_MINUTES)),
    }
    container.upsert_item(doc)

    payload = {
        "email": email,
        "subject": "Your verification code",
        "body": f"Your verification code is {code}. It expires in {CODE_TTL_MINUTES} minutes.",
    }
    try:
        r = requests.post(LOGIC_APP_REMINDER_WEBHOOK_URL, json=payload, timeout=20)
        r.raise_for_status()
    except Exception as exc:
        return func.HttpResponse(json.dumps({"error": f"Failed to send email: {exc}"}), status_code=502, mimetype="application/json")

    return func.HttpResponse(
        json.dumps({"status": "sent", "email": email, "expiresAtUtc": doc["expiresAtUtc"]}),
        status_code=202,
        mimetype="application/json",
    )
