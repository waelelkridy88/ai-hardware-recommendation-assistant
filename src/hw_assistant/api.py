"""HTTP API for the chat widget (Phase 6, step A).

Run locally (binds to this machine only):

    uv run uvicorn hw_assistant.api:app --host 127.0.0.1 --port 8000

Endpoints:
    POST /api/chat/new   -> {"session_id": "..."}             start a conversation ("New chat")
    POST /api/chat       {"session_id", "message"} -> text/event-stream of events (see service.py)
    GET  /api/health     -> {"status": "ok"}
    GET  /api/products   -> the store catalog, for the store page (step B)
    GET  /               -> the mock store page with the chat widget (src/hw_assistant/web/)

Server-sent events (SSE): one HTTP response that stays open and carries several events,
each written as "event: <type>" and "data: <json>" lines. The browser reads them as they arrive.
"""

import json
import logging
import re
import threading
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from hw_assistant.catalog import Product
from hw_assistant.chatlog import ChatLogger
from hw_assistant.service import (MAX_MESSAGE_CHARS, Busy, Event, Pipeline, SessionStore, default_pipeline,
                                  store_card)

WEB_DIR = Path(__file__).parent / "web"
ProductLister = Callable[[], list[Product]]

# The catalog's image paths are placeholders (db/migrations): no product photos exist. Until
# they do, every product image is this neutral drawing, so the page never shows a broken image.
_IMAGE_NAME = re.compile(r"^[a-z0-9-]{1,120}\.(jpg|jpeg|png|webp)$")
_PLACEHOLDER_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 100">'
    '<rect width="160" height="100" fill="#eef1f5"/>'
    '<rect x="40" y="22" width="80" height="48" rx="4" fill="none" stroke="#8a94a6" stroke-width="4"/>'
    '<path d="M28 78h104" stroke="#8a94a6" stroke-width="6" stroke-linecap="round"/></svg>'
)
# Only this server's own files; nothing loaded from other sites. Not applied to /docs, which
# loads its scripts from a CDN.
_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def default_lister() -> list[Product]:
    from hw_assistant.catalog import connect, find_products
    with connect() as conn:
        return find_products(conn, in_stock_only=False, limit=1000)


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


def create_app(pipeline: Pipeline | None = None, lister: ProductLister | None = None,
               chat_logger: ChatLogger | None = None) -> FastAPI:
    pipeline = pipeline or default_pipeline()
    lister = lister or default_lister
    chat_logger = chat_logger or ChatLogger.from_env()   # ADR-0006

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # In the background, so the server answers at once; a message sent during warm-up waits for it.
        if pipeline.warm_up:
            threading.Thread(target=_warm_up, args=(pipeline,), daemon=True).start()
        chat_logger.purge()
        log.info("chat log: %s", f"{chat_logger.directory} (kept {chat_logger.retention_days} days)"
                 if chat_logger.enabled else "off")
        yield

    app = FastAPI(title="Hardware Recommendation Assistant", version="0.6.0", lifespan=lifespan)
    store = SessionStore(pipeline, chat_logger=chat_logger)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers["Content-Security-Policy"] = _CSP
        return response

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/products")
    def products() -> list[dict]:
        return [store_card(p) for p in lister()]

    @app.get("/images/products/{name}")
    def product_image(name: str) -> Response:
        if not _IMAGE_NAME.match(name):
            raise HTTPException(404)
        return Response(_PLACEHOLDER_SVG, media_type="image/svg+xml",
                        headers={"Cache-Control": "max-age=3600"})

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

    # Last, so the API routes above take precedence: "/" serves web/index.html.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


def __getattr__(name: str):
    """`hw_assistant.api:app` for uvicorn, created on first use so importing this module in
    tests does not need Ollama or the database."""
    if name == "app":
        logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
