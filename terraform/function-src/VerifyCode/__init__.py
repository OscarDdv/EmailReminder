import datetime
import json
import os

import azure.functions as func
from azure.cosmos import CosmosClient, exceptions


COSMOS_ENDPOINT = os.environ["COSMOS_ENDPOINT"]
COSMOS_KEY = os.environ["COSMOS_KEY"]
COSMOS_DATABASE_NAME = os.environ["COSMOS_DATABASE_NAME"]
COSMOS_VERIFICATIONS_CONTAINER_NAME = os.environ["COSMOS_VERIFICATIONS_CONTAINER_NAME"]

MAX_ATTEMPTS = 5

client = CosmosClient(COSMOS_ENDPOINT, COSMOS_KEY)
container = client.get_database_client(COSMOS_DATABASE_NAME).get_container_client(COSMOS_VERIFICATIONS_CONTAINER_NAME)


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def main(req: func.HttpRequest) -> func.HttpResponse:
    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse(json.dumps({"error": "Body must be valid JSON"}), status_code=400, mimetype="application/json")

    email = (body.get("email") or "").strip().lower()
    code = (body.get("code") or "").strip()
    if not email or not code:
        return func.HttpResponse(json.dumps({"error": "email and code are required"}), status_code=400, mimetype="application/json")

    try:
        doc = container.read_item(item=email, partition_key=email)
    except exceptions.CosmosResourceNotFoundError:
        return func.HttpResponse(
            json.dumps({"verified": False, "reason": "No verification code requested for this email"}),
            status_code=200, mimetype="application/json",
        )

    expires_at = datetime.datetime.fromisoformat(doc["expiresAtUtc"].replace("Z", "+00:00"))
    if _utc_now() > expires_at:
        return func.HttpResponse(
            json.dumps({"verified": False, "reason": "Code expired, request a new one"}),
            status_code=200, mimetype="application/json",
        )

    if doc.get("attempts", 0) >= MAX_ATTEMPTS:
        return func.HttpResponse(
            json.dumps({"verified": False, "reason": "Too many attempts, request a new code"}),
            status_code=200, mimetype="application/json",
        )

    if code != doc["code"]:
        doc["attempts"] = doc.get("attempts", 0) + 1
        container.replace_item(item=doc["id"], body=doc)
        return func.HttpResponse(
            json.dumps({"verified": False, "reason": "Incorrect code"}),
            status_code=200, mimetype="application/json",
        )

    doc["verified"] = True
    doc["verifiedAtUtc"] = _utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")
    container.replace_item(item=doc["id"], body=doc)
    return func.HttpResponse(json.dumps({"verified": True}), status_code=200, mimetype="application/json")
