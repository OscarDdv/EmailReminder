import datetime
import os
import time
from typing import Optional

from azure.ai.agents import AgentsClient
from azure.ai.agents.models import ListSortOrder
from azure.identity import DefaultAzureCredential
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

PROJECT_ENDPOINT = os.environ["PROJECT_ENDPOINT"]
AGENT_ID = os.environ["AGENT_ID"]

credential = DefaultAzureCredential()
client = AgentsClient(endpoint=PROJECT_ENDPOINT, credential=credential)

app = FastAPI(title="Reminder Chat Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str
    thread_id: Optional[str] = None


class ChatResponse(BaseModel):
    thread_id: str
    reply: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/time")
def server_time():
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    return {
        "utc_iso": now.isoformat().replace("+00:00", "Z"),
        "year": now.year,
        "human": now.strftime("%A, %d %B %Y, %H:%M UTC"),
    }


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    thread_id = req.thread_id
    if not thread_id:
        thread = client.threads.create()
        thread_id = thread.id

    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    now_utc = now.isoformat().replace("+00:00", "Z")
    human_date = now.strftime("%A, %d %B %Y, %H:%M UTC")
    user_content = (
        f"[System note: the current UTC date and time is {human_date} ({now_utc}). "
        f"This is the real current time. Use it for any relative time the user mentions, "
        f"and use it if the user asks what the date or time is.]\n\n"
        f"{req.message}"
    )
    client.messages.create(thread_id=thread_id, role="user", content=user_content)

    additional_instructions = (
        f"REFERENCE TIME (authoritative, overrides your training data): the current UTC "
        f"date and time is {human_date} ({now_utc}). The current year is {now.year}. "
        "If the user asks the date, time, year, day of week, or anything similar, answer "
        "from REFERENCE TIME — never from your training data. "
        "For any relative time (\"in 1 hour\", \"tomorrow at 9am UTC\", \"next Monday\"), "
        "compute scheduledAtUtc by offsetting from REFERENCE TIME and format as ISO-8601 "
        "ending in 'Z'."
    )

    run = client.runs.create(
        thread_id=thread_id,
        agent_id=AGENT_ID,
        additional_instructions=additional_instructions,
    )

    deadline = time.time() + 120
    poll_interval = 0.25
    while run.status in ("queued", "in_progress", "requires_action"):
        if time.time() > deadline:
            raise HTTPException(status_code=504, detail="Agent run timed out")
        time.sleep(poll_interval)
        run = client.runs.get(thread_id=thread_id, run_id=run.id)

    if run.status != "completed":
        raise HTTPException(status_code=500, detail=f"Agent run failed: {run.status} {getattr(run, 'last_error', '')}")

    messages = client.messages.list(thread_id=thread_id, order=ListSortOrder.DESCENDING, limit=1)
    reply_text = ""
    for msg in messages:
        if msg.role == "assistant":
            for part in msg.content:
                if getattr(part, "type", None) == "text":
                    reply_text = part.text.value
                    break
            if reply_text:
                break

    return ChatResponse(thread_id=thread_id, reply=reply_text or "(no response)")
