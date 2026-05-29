import datetime
import json
import os
import uuid

import azure.functions as func
from azure.cosmos import CosmosClient, exceptions


COSMOS_ENDPOINT = os.environ["COSMOS_ENDPOINT"]
COSMOS_KEY = os.environ["COSMOS_KEY"]
COSMOS_DATABASE_NAME = os.environ["COSMOS_DATABASE_NAME"]
COSMOS_CONTAINER_NAME = os.environ["COSMOS_CONTAINER_NAME"]
COSMOS_VERIFICATIONS_CONTAINER_NAME = os.environ["COSMOS_VERIFICATIONS_CONTAINER_NAME"]

client = CosmosClient(COSMOS_ENDPOINT, COSMOS_KEY)
_db = client.get_database_client(COSMOS_DATABASE_NAME)
container = _db.get_container_client(COSMOS_CONTAINER_NAME)
verifications = _db.get_container_client(COSMOS_VERIFICATIONS_CONTAINER_NAME)


def _parse_utc_timestamp(value: str) -> str:
    dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("scheduledAtUtc must include timezone info")
    return dt.astimezone(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _is_email_verified(email: str) -> bool:
    try:
        doc = verifications.read_item(item=email, partition_key=email)
    except exceptions.CosmosResourceNotFoundError:
        return False
    return bool(doc.get("verified"))


def main(req: func.HttpRequest) -> func.HttpResponse:
    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse(
            json.dumps({"error": "Body must be valid JSON"}),
            status_code=400,
            mimetype="application/json",
        )

    email = (body.get("email") or "").strip().lower()
    message = body.get("message")
    scheduled_at_utc = body.get("scheduledAtUtc")

    if not email or not message or not scheduled_at_utc:
        return func.HttpResponse(
            json.dumps({"error": "email, message, scheduledAtUtc are required"}),
            status_code=400,
            mimetype="application/json",
        )

    if not _is_email_verified(email):
        return func.HttpResponse(
            json.dumps({"error": "Email is not verified. Call sendVerificationCode and verifyCode first."}),
            status_code=403,
            mimetype="application/json",
        )

    try:
        normalized_schedule = _parse_utc_timestamp(scheduled_at_utc)
    except ValueError as exc:
        return func.HttpResponse(
            json.dumps({"error": str(exc)}),
            status_code=400,
            mimetype="application/json",
        )

    reminder = {
        "id": str(uuid.uuid4()),
        "email": email,
        "message": message,
        "scheduledAtUtc": normalized_schedule,
        "status": "scheduled",
        "createdAtUtc": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }

    container.create_item(body=reminder)

    return func.HttpResponse(
        json.dumps({"status": "scheduled", "id": reminder["id"], "scheduledAtUtc": normalized_schedule}),
        status_code=202,
        mimetype="application/json",
    )
