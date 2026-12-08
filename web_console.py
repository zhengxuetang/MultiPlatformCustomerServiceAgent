from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from platforms import MultiPlatformEngine, PlatformType

CONSOLE_HTML_PATH = Path(__file__).resolve().with_name("web_console.html")
ENV_PATH = Path(__file__).resolve().with_name(".env")


class ReplyRequest(BaseModel):
    text: str


class SimulateRequest(BaseModel):
    platform: PlatformType
    chat_id: str
    buyer_id: str = "buyer-demo"
    item_id: str = "item-demo"
    item_title: str = "演示商品"
    item_price: float = 99.0
    item_desc: str = ""
    text: str


def create_console_app(db_path: str | None = None) -> FastAPI:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)
    resolved_db = db_path or os.getenv("MULTI_PLATFORM_DB", "data/chat_history.db")
    engine = MultiPlatformEngine(db_path=resolved_db)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await engine.connect_all()
        yield

    application = FastAPI(
        title="Multi-Platform Customer Service Console",
        description="Unified console for Xianyu, Taobao, Pinduoduo, and Doudian",
        lifespan=lifespan,
    )
    application.state.engine = engine

    @application.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(CONSOLE_HTML_PATH.read_text(encoding="utf-8"))

    @application.get("/api/status")
    def get_status() -> list[dict[str, Any]]:
        return engine.get_statuses()

    @application.get("/api/conversations")
    def get_conversations(platform: str | None = Query(default=None)) -> list[dict[str, Any]]:
        return engine.list_conversations(platform=platform)

    @application.get("/api/conversations/{platform}/{chat_id}")
    def get_conversation_detail(platform: PlatformType, chat_id: str) -> dict[str, Any]:
        return engine.get_conversation_messages(platform, chat_id)

    @application.post("/api/conversations/{platform}/{chat_id}/toggle")
    def toggle_conversation(platform: PlatformType, chat_id: str) -> dict[str, Any]:
        manual = engine.toggle_manual_mode(platform, chat_id)
        return {"platform": platform.value, "chat_id": chat_id, "manual_mode": manual}

    @application.post("/api/conversations/{platform}/{chat_id}/reply")
    async def manual_reply(platform: PlatformType, chat_id: str, req: ReplyRequest) -> dict[str, Any]:
        return await engine.send_manual_reply(platform, chat_id, req.text)

    @application.post("/api/simulate")
    async def simulate_incoming(req: SimulateRequest) -> dict[str, Any]:
        adapter = engine.adapters[req.platform]
        msg = adapter.normalize_message(
            chat_id=req.chat_id,
            buyer_id=req.buyer_id,
            item_id=req.item_id,
            text=req.text,
            item_title=req.item_title,
            item_price=req.item_price,
            item_desc=req.item_desc,
        )
        return await engine.handle_incoming_message(msg)

    return application


app = create_console_app()
