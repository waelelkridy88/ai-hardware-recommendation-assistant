"""HTTP API for the chat widget (Phase 6, step A).

Run locally (binds to this machine only):

    uv run uvicorn hw_assistant.api:app --host 127.0.0.1 --port 8000

Endpoints:
    POST /api/chat/new   -> {"session_id": "..."}             start a conversation ("New chat")
    POST /api/chat       {"session_id", "message"} -> text/event-stream of events (see service.py)
    GET  /api/health     -> {"status": "ok"}

Server-sent events (SSE): one HTTP response that stays open and carries several events,
each written as "event: <type>" and "data: <json>" lines. The browser reads them as they arrive.
"""

import json
import logging
import threading
from collections.abc import Iterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from hw_assistant.service import MAX_MESSAGE_CHARS, Busy, Event, Pipeline, SessionStore, default_pipeline


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class NewChat(BaseModel):
    session_id: str


def sse(events: Iterator[Event]) -> Iterator[str]:
    for event in events:
        # ensure_ascii=False keeps Arabic readable in the stream; JSON escaping keeps it one line.
        yield f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


log = logging.getLogger(__name__)


def _warm_up(pipeline: Pipeline) -> None:
    try:
        log.info("model loaded in %.1f s", pipeline.warm_up())
    except Exception as exc:   # Ollama not running yet: the first message will load the model
        log.warning("model warm-up failed: %s", type(exc).__name__)


def create_app(pipeline: Pipeline | None = None) -> FastAPI:
    pipeline = pipeline or default_pipeline()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # In the background, so the server answers at once; a message sent during warm-up waits for it.
        if pipeline.warm_up:
            threading.Thread(target=_warm_up, args=(pipeline,), daemon=True).start()
        yield

    app = FastAPI(title="Hardware Recommendation Assistant", version="0.6.0", lifespan=lifespan)
    store = SessionStore(pipeline)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/api/chat/new")
    def new_chat() -> NewChat:
        try:
            return NewChat(session_id=store.new())
        except Busy:
            raise HTTPException(503, "Too many active conversations. Please try again later.")

    @app.post("/api/chat")
    def chat(request: ChatRequest) -> StreamingResponse:
        message = request.message.strip()
        if not message:
            raise HTTPException(422, "The message is empty.")
        try:
            events = store.chat(request.session_id, message)
        except KeyError:
            # Unknown or expired session (for example after a server restart): the widget starts a new one.
            raise HTTPException(404, "Unknown conversation. Start a new chat.")
        except Busy:
            raise HTTPException(409, "Still answering the previous message.")
        return StreamingResponse(sse(events), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


def __getattr__(name: str):
    """`hw_assistant.api:app` for uvicorn, created on first use so importing this module in
    tests does not need Ollama or the database."""
    if name == "app":
        logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
