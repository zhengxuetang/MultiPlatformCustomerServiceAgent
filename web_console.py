from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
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


class OrderCreateRequest(BaseModel):
    order_id: str
    platform: PlatformType
    buyer_id: str
    item_id: str
    item_title: str
    original_price: float
    status: str = "UNPAID"
    current_price: float | None = None
    carrier: str = ""
    tracking_no: str = ""
    tracks: list[dict[str, str]] = []
    floor_price: float | None = None
    auto_max_discount_rate: float = 0.10


class ApprovalDecisionRequest(BaseModel):
    reviewer_note: str = ""


def create_console_app(
    db_path: str | None = None,
    tool_llm_client: Any | None = None,
    use_live_llm: bool = True,
) -> FastAPI:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)
    resolved_db = db_path or os.getenv("MULTI_PLATFORM_DB", "data/chat_history.db")
    engine = MultiPlatformEngine(
        db_path=resolved_db,
        tool_llm_client=tool_llm_client,
        use_live_llm=use_live_llm,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await engine.connect_all()
        yield

    application = FastAPI(
        title="Multi-Platform Customer Service Agent Console",
        description="Unified console for Xianyu, Taobao, Pinduoduo, and Doudian with Tool Calling & HITL Approvals",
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

    @application.get("/api/conversations/{platform}/{chat_id}/traces")
    def get_conversation_traces(platform: PlatformType, chat_id: str) -> list[dict[str, Any]]:
        return engine.get_tool_traces(platform, chat_id)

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

    @application.get("/api/orders")
    def list_orders(platform: str | None = Query(default=None)) -> list[dict[str, Any]]:
        return engine.order_service.list_orders(platform=platform)

    @application.post("/api/orders")
    def create_or_update_order(req: OrderCreateRequest) -> dict[str, Any]:
        return engine.order_service.upsert_order(
            order_id=req.order_id,
            platform=req.platform.value,
            buyer_id=req.buyer_id,
            item_id=req.item_id,
            item_title=req.item_title,
            original_price=req.original_price,
            status=req.status,
            current_price=req.current_price,
            carrier=req.carrier,
            tracking_no=req.tracking_no,
            tracks=req.tracks,
            floor_price=req.floor_price,
            auto_max_discount_rate=req.auto_max_discount_rate,
        )

    @application.get("/api/approvals")
    def list_approvals(status: str | None = Query(default="PENDING")) -> list[dict[str, Any]]:
        return engine.order_service.list_approvals(status=status)

    @application.post("/api/approvals/{approval_id}/approve")
    async def approve_price(
        approval_id: str,
        req: ApprovalDecisionRequest | None = None,
    ) -> dict[str, Any]:
        note = (req.reviewer_note if req and req.reviewer_note else "客服已人工批准")
        result = await engine.approve_price_adjustment(approval_id, reviewer_note=note)
        if not result.get("ok"):
            code = 404 if result.get("error") == "APPROVAL_NOT_FOUND" else 409
            raise HTTPException(status_code=code, detail=result.get("message", "审批失败"))
        return result

    @application.post("/api/approvals/{approval_id}/reject")
    async def reject_price(
        approval_id: str,
        req: ApprovalDecisionRequest | None = None,
    ) -> dict[str, Any]:
        note = (req.reviewer_note if req and req.reviewer_note else "超出优惠权限，人工驳回")
        result = await engine.reject_price_adjustment(approval_id, reviewer_note=note)
        if not result.get("ok"):
            code = 404 if result.get("error") == "APPROVAL_NOT_FOUND" else 409
            raise HTTPException(status_code=code, detail=result.get("message", "驳回失败"))
        return result

    return application


app = create_console_app()
