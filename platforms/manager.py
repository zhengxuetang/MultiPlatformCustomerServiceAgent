from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from typing import Any

from loguru import logger

from context_manager import ChatContextManager
from XianyuAgent import XianyuReplyBot

from .base import BasePlatformAdapter, IncomingMessage, PlatformStatus, PlatformType
from .doudian import DoudianAdapter
from .pinduoduo import PinduoduoAdapter
from .taobao import TaobaoAdapter
from .xianyu import XianyuAdapter


class MultiPlatformEngine:
    """Unified multi-platform customer service engine.

    Routes incoming messages from Xianyu, Taobao, Pinduoduo, and Doudian
    through a single ChatContextManager + XianyuReplyBot core.
    """

    def __init__(
        self,
        db_path: str = "data/chat_history.db",
        bot: XianyuReplyBot | None = None,
        adapters: dict[PlatformType, BasePlatformAdapter] | None = None,
    ):
        self.db_path = db_path
        self.context_manager = ChatContextManager(db_path=db_path)
        self._init_meta_tables()

        if bot is not None:
            self.bot = bot
        else:
            api_key = os.getenv("API_KEY", "")
            if api_key and "百炼" not in api_key and "your_" not in api_key:
                try:
                    self.bot = XianyuReplyBot()
                except Exception as exc:
                    logger.warning(f"XianyuReplyBot 初始化失败，将使用离线模拟回复: {exc}")
                    self.bot = None
            else:
                self.bot = None

        self.adapters: dict[PlatformType, BasePlatformAdapter] = adapters or {
            PlatformType.XIANYU: XianyuAdapter(),
            PlatformType.TAOBAO: TaobaoAdapter(),
            PlatformType.PINDUODUO: PinduoduoAdapter(),
            PlatformType.DOUDIAN: DoudianAdapter(),
        }

    def _init_meta_tables(self) -> None:
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS multi_platform_conversations (
                    scoped_chat_id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    raw_chat_id TEXT NOT NULL,
                    buyer_id TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    item_title TEXT DEFAULT '',
                    manual_mode INTEGER DEFAULT 0,
                    last_message TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def scope_chat_id(platform: PlatformType | str, raw_chat_id: str) -> str:
        p = platform.value if isinstance(platform, PlatformType) else str(platform)
        return f"{p}:{raw_chat_id}"

    async def connect_all(self) -> list[PlatformStatus]:
        statuses: list[PlatformStatus] = []
        for adapter in self.adapters.values():
            statuses.append(await adapter.connect())
        return statuses

    def get_statuses(self) -> list[dict[str, Any]]:
        return [adapter.get_status().to_dict() for adapter in self.adapters.values()]

    def is_manual_mode(self, platform: PlatformType | str, raw_chat_id: str) -> bool:
        scoped_id = self.scope_chat_id(platform, raw_chat_id)
        conn = sqlite3.connect(self.db_path)
        try:
            row = conn.execute(
                "SELECT manual_mode FROM multi_platform_conversations WHERE scoped_chat_id = ?",
                (scoped_id,),
            ).fetchone()
            return bool(row[0]) if row else False
        finally:
            conn.close()

    def set_manual_mode(
        self,
        platform: PlatformType | str,
        raw_chat_id: str,
        manual: bool,
        buyer_id: str = "buyer",
        item_id: str = "item",
        item_title: str = "",
    ) -> bool:
        p = platform.value if isinstance(platform, PlatformType) else str(platform)
        scoped_id = self.scope_chat_id(p, raw_chat_id)
        now = datetime.now().isoformat(timespec="seconds")
        conn = sqlite3.connect(self.db_path)
        try:
            existing = conn.execute(
                "SELECT scoped_chat_id FROM multi_platform_conversations WHERE scoped_chat_id = ?",
                (scoped_id,),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE multi_platform_conversations SET manual_mode = ?, updated_at = ? WHERE scoped_chat_id = ?",
                    (1 if manual else 0, now, scoped_id),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO multi_platform_conversations
                    (scoped_chat_id, platform, raw_chat_id, buyer_id, item_id, item_title, manual_mode, last_message, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, '', ?)
                    """,
                    (scoped_id, p, raw_chat_id, buyer_id, item_id, item_title, 1 if manual else 0, now),
                )
            conn.commit()
            return manual
        finally:
            conn.close()

    def toggle_manual_mode(self, platform: PlatformType | str, raw_chat_id: str) -> bool:
        current = self.is_manual_mode(platform, raw_chat_id)
        return self.set_manual_mode(platform, raw_chat_id, not current)

    def _upsert_conversation_meta(
        self,
        platform: PlatformType,
        raw_chat_id: str,
        buyer_id: str,
        item_id: str,
        item_title: str,
        last_message: str,
    ) -> None:
        scoped_id = self.scope_chat_id(platform, raw_chat_id)
        now = datetime.now().isoformat(timespec="seconds")
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                """
                INSERT INTO multi_platform_conversations
                (scoped_chat_id, platform, raw_chat_id, buyer_id, item_id, item_title, manual_mode, last_message, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(scoped_chat_id) DO UPDATE SET
                    buyer_id = excluded.buyer_id,
                    item_id = excluded.item_id,
                    item_title = CASE WHEN excluded.item_title != '' THEN excluded.item_title ELSE multi_platform_conversations.item_title END,
                    last_message = excluded.last_message,
                    updated_at = excluded.updated_at
                """,
                (scoped_id, platform.value, raw_chat_id, buyer_id, item_id, item_title, last_message, now),
            )
            conn.commit()
        finally:
            conn.close()

    def _generate_fallback_reply(self, msg: IncomingMessage) -> str:
        text = msg.text.strip()
        if any(k in text for k in ("便宜", "最低", "少点", "优惠", "包邮", "刀")):
            return f"您好！{msg.item_title or '这款宝贝'}目前已经是诚意价啦，支持拍下后尽快安排发货~"
        if any(k in text for k in ("参数", "尺寸", "怎么用", "支持", "兼容", "保修")):
            return f"您好！关于{msg.item_title or '该商品'}的规格和售后问题，这边支持原装发货并提供基础使用指导。"
        return f"您好！{msg.item_title or '商品'}目前有货，拍下后我们会按订单顺序尽快为您发出。"

    async def handle_incoming_message(self, msg: IncomingMessage) -> dict[str, Any]:
        adapter = self.adapters[msg.platform]
        scoped_chat_id = self.scope_chat_id(msg.platform, msg.chat_id)
        scoped_item_id = self.scope_chat_id(msg.platform, msg.item_id)

        if msg.item_title or msg.item_desc or msg.item_price:
            self.context_manager.save_item_info(
                scoped_item_id,
                {
                    "title": msg.item_title,
                    "soldPrice": msg.item_price,
                    "desc": msg.item_desc or msg.item_title,
                },
            )

        self.context_manager.add_message_by_chat(
            chat_id=scoped_chat_id,
            user_id=msg.buyer_id,
            item_id=scoped_item_id,
            role="user",
            content=msg.text,
        )
        self._upsert_conversation_meta(
            msg.platform,
            msg.chat_id,
            msg.buyer_id,
            msg.item_id,
            msg.item_title,
            msg.text,
        )

        if self.is_manual_mode(msg.platform, msg.chat_id):
            return {
                "platform": msg.platform.value,
                "chat_id": msg.chat_id,
                "manual_mode": True,
                "replied": False,
                "reply": "",
                "reason": "当前会话处于人工接管模式，AI 已暂停自动回复",
            }

        context = self.context_manager.get_context_by_chat(scoped_chat_id)
        item_desc = f"{msg.item_title} | 当前价格: {msg.item_price} | {msg.item_desc}".strip(" |")

        reply_source = "llm"
        if self.bot is not None:
            try:
                reply_text = self.bot.generate_reply(msg.text, item_desc, context)
            except Exception as exc:
                logger.warning(f"LLM 调用失败，降级为本地规则回复: {exc}")
                reply_text = self._generate_fallback_reply(msg)
                reply_source = "fallback"
        else:
            reply_text = self._generate_fallback_reply(msg)
            reply_source = "fallback"

        if reply_text == "-":
            return {
                "platform": msg.platform.value,
                "chat_id": msg.chat_id,
                "manual_mode": False,
                "replied": False,
                "reply": "",
                "reason": "意图识别为无需回复",
            }

        send_receipt = await adapter.send_reply(msg.chat_id, msg.buyer_id, reply_text)
        self.context_manager.add_message_by_chat(
            chat_id=scoped_chat_id,
            user_id="assistant",
            item_id=scoped_item_id,
            role="assistant",
            content=reply_text,
        )
        self._upsert_conversation_meta(
            msg.platform,
            msg.chat_id,
            msg.buyer_id,
            msg.item_id,
            msg.item_title,
            reply_text,
        )
        return {
            "platform": msg.platform.value,
            "chat_id": msg.chat_id,
            "manual_mode": False,
            "replied": True,
            "reply": reply_text,
            "reply_source": reply_source,
            "receipt": send_receipt,
        }

    async def send_manual_reply(
        self,
        platform: PlatformType | str,
        raw_chat_id: str,
        text: str,
    ) -> dict[str, Any]:
        p = platform if isinstance(platform, PlatformType) else PlatformType(platform)
        adapter = self.adapters[p]
        scoped_chat_id = self.scope_chat_id(p, raw_chat_id)

        conn = sqlite3.connect(self.db_path)
        try:
            row = conn.execute(
                "SELECT buyer_id, item_id, item_title FROM multi_platform_conversations WHERE scoped_chat_id = ?",
                (scoped_chat_id,),
            ).fetchone()
        finally:
            conn.close()

        buyer_id = row[0] if row else "buyer"
        item_id = row[1] if row else "item"
        item_title = row[2] if row else ""

        receipt = await adapter.send_reply(raw_chat_id, buyer_id, text)
        self.context_manager.add_message_by_chat(
            chat_id=scoped_chat_id,
            user_id="manual_agent",
            item_id=self.scope_chat_id(p, item_id),
            role="assistant",
            content=text,
        )
        self._upsert_conversation_meta(p, raw_chat_id, buyer_id, item_id, item_title, text)
        return {"sent": True, "receipt": receipt}

    def list_conversations(self, platform: str | None = None) -> list[dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        try:
            if platform and platform != "all":
                rows = conn.execute(
                    """
                    SELECT platform, raw_chat_id, buyer_id, item_id, item_title, manual_mode, last_message, updated_at
                    FROM multi_platform_conversations
                    WHERE platform = ?
                    ORDER BY updated_at DESC
                    """,
                    (platform,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT platform, raw_chat_id, buyer_id, item_id, item_title, manual_mode, last_message, updated_at
                    FROM multi_platform_conversations
                    ORDER BY updated_at DESC
                    """
                ).fetchall()
            return [
                {
                    "platform": r[0],
                    "chat_id": r[1],
                    "buyer_id": r[2],
                    "item_id": r[3],
                    "item_title": r[4],
                    "manual_mode": bool(r[5]),
                    "last_message": r[6],
                    "updated_at": r[7],
                }
                for r in rows
            ]
        finally:
            conn.close()

    def get_conversation_messages(
        self,
        platform: PlatformType | str,
        raw_chat_id: str,
    ) -> dict[str, Any]:
        p = platform.value if isinstance(platform, PlatformType) else str(platform)
        scoped_chat_id = self.scope_chat_id(p, raw_chat_id)
        messages = self.context_manager.get_context_by_chat(scoped_chat_id)
        return {
            "platform": p,
            "chat_id": raw_chat_id,
            "manual_mode": self.is_manual_mode(p, raw_chat_id),
            "messages": messages,
        }
