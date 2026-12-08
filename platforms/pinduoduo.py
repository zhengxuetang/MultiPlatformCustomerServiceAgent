from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from loguru import logger

from .base import BasePlatformAdapter, PlatformStatus, PlatformType


class PinduoduoAdapter(BasePlatformAdapter):
    """Pinduoduo merchant customer service adapter skeleton."""

    platform = PlatformType.PINDUODUO
    display_name = "拼多多"

    def __init__(self):
        self.client_id = os.getenv("PDD_CLIENT_ID", "")
        self.access_token = os.getenv("PDD_ACCESS_TOKEN", "")
        self._connected = False
        self._last_heartbeat = ""
        self._note = "适配器骨架已就绪（可对接拼多多开放平台或商家网页版）"

    async def connect(self) -> PlatformStatus:
        self._connected = True
        self._last_heartbeat = datetime.now().isoformat(timespec="seconds")
        if self.client_id and self.access_token:
            self._note = "已检测到 PDD_CLIENT_ID 与 PDD_ACCESS_TOKEN（骨架模式）"
        else:
            self._note = "适配器骨架在线（模拟联调模式，未绑定真实店铺凭证）"
        return self.get_status()

    async def disconnect(self) -> None:
        self._connected = False

    async def send_reply(self, chat_id: str, buyer_id: str, text: str) -> dict[str, Any]:
        # TODO: Replace with Pinduoduo pdd.servicer.* API or Playwright DOM send.
        logger.info(f"[PinduoduoAdapter:skeleton] -> chat={chat_id}, buyer={buyer_id}: {text}")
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
