from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from loguru import logger

from .base import BasePlatformAdapter, PlatformStatus, PlatformType


class TaobaoAdapter(BasePlatformAdapter):
    """Taobao / Qianniu customer service adapter skeleton (API or Playwright ready)."""

    platform = PlatformType.TAOBAO
    display_name = "淘宝 / 千牛"

    def __init__(self):
        self.app_key = os.getenv("TAOBAO_APP_KEY", "")
        self.session_key = os.getenv("TAOBAO_SESSION", "")
        self._connected = False
        self._last_heartbeat = ""
        self._note = "适配器骨架已就绪（可对接千牛开放平台 API 或 Playwright）"

    async def connect(self) -> PlatformStatus:
        if self.app_key and self.session_key:
            self._connected = True
            self._last_heartbeat = datetime.now().isoformat(timespec="seconds")
            self._note = "已检测到 TAOBAO_APP_KEY 与 TAOBAO_SESSION（骨架模式）"
        else:
            self._connected = True
            self._last_heartbeat = datetime.now().isoformat(timespec="seconds")
            self._note = "适配器骨架在线（模拟联调模式，未绑定真实店铺凭证）"
        return self.get_status()

    async def disconnect(self) -> None:
        self._connected = False

    async def send_reply(self, chat_id: str, buyer_id: str, text: str) -> dict[str, Any]:
        # TODO: Replace with Taobao Open Platform top.qianniu.* API or Playwright DOM send.
        logger.info(f"[TaobaoAdapter:skeleton] -> chat={chat_id}, buyer={buyer_id}: {text}")
        return {
            "platform": self.platform.value,
            "chat_id": chat_id,
            "buyer_id": buyer_id,
            "sent": True,
            "mode": "skeleton",
            "text": text,
        }

    def get_status(self) -> PlatformStatus:
        return PlatformStatus(
            platform=self.platform,
            display_name=self.display_name,
            connected=self._connected,
            mode="skeleton",
            last_heartbeat=self._last_heartbeat,
            note=self._note,
        )
