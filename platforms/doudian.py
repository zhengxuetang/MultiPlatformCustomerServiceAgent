from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from loguru import logger

from .base import BasePlatformAdapter, PlatformStatus, PlatformType


class DoudianAdapter(BasePlatformAdapter):
    """Doudian (Feige) merchant customer service adapter skeleton."""

    platform = PlatformType.DOUDIAN
    display_name = "抖店 / 飞鸽"

    def __init__(self):
        self.app_key = os.getenv("DOUDIAN_APP_KEY", "")
        self.access_token = os.getenv("DOUDIAN_ACCESS_TOKEN", "")
        self._connected = False
        self._last_heartbeat = ""
        self._note = "适配器骨架已就绪（可对接抖店飞鸽开放平台或网页版）"

    async def connect(self) -> PlatformStatus:
        self._connected = True
        self._last_heartbeat = datetime.now().isoformat(timespec="seconds")
        if self.app_key and self.access_token:
            self._note = "已检测到 DOUDIAN_APP_KEY 与 DOUDIAN_ACCESS_TOKEN（骨架模式）"
        else:
            self._note = "适配器骨架在线（模拟联调模式，未绑定真实店铺凭证）"
        return self.get_status()

    async def disconnect(self) -> None:
        self._connected = False

    async def send_reply(self, chat_id: str, buyer_id: str, text: str) -> dict[str, Any]:
        # TODO: Replace with Doudian Feige Open API or Playwright DOM send.
        logger.info(f"[DoudianAdapter:skeleton] -> chat={chat_id}, buyer={buyer_id}: {text}")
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
