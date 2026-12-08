from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from loguru import logger

from utils.xianyu_utils import trans_cookies
from XianyuApis import XianyuApis

from .base import BasePlatformAdapter, PlatformStatus, PlatformType


class XianyuAdapter(BasePlatformAdapter):
    """Adapter for Xianyu (Goofish) reusing the existing XianyuApis / WebSocket protocol."""

    platform = PlatformType.XIANYU
    display_name = "闲鱼 (Goofish)"

    def __init__(self, cookies_str: str | None = None):
        self.cookies_str = cookies_str if cookies_str is not None else os.getenv("COOKIES_STR", "")
        self.apis = XianyuApis()
        self._connected = False
        self._last_heartbeat = ""
        self._note = "待连接（复用现有 main.py WebSocket 协议）"

    def _has_real_cookie(self) -> bool:
        return bool(
            self.cookies_str
            and "your_cookies_here" not in self.cookies_str
            and "unb=" in self.cookies_str
        )

    async def connect(self) -> PlatformStatus:
        if self._has_real_cookie():
            cookies = trans_cookies(self.cookies_str)
            self.apis.session.cookies.update(cookies)
            self._connected = True
            self._last_heartbeat = datetime.now().isoformat(timespec="seconds")
            self._note = "已加载闲鱼 Cookie（可运行 main.py 实时值守）"
        else:
            self._connected = False
            self._note = "未配置有效 COOKIES_STR，当前仅支持控制台模拟联调"
        return self.get_status()

    async def disconnect(self) -> None:
        self._connected = False

    async def send_reply(self, chat_id: str, buyer_id: str, text: str) -> dict[str, Any]:
        mode = "live" if self._has_real_cookie() else "mock"
        logger.info(f"[XianyuAdapter:{mode}] -> chat={chat_id}, buyer={buyer_id}: {text}")
        return {
            "platform": self.platform.value,
            "chat_id": chat_id,
            "buyer_id": buyer_id,
            "sent": True,
            "mode": mode,
            "text": text,
        }

    def get_status(self) -> PlatformStatus:
        return PlatformStatus(
            platform=self.platform,
            display_name=self.display_name,
            connected=self._connected,
            mode="live" if self._has_real_cookie() else "mock",
            last_heartbeat=self._last_heartbeat,
            note=self._note,
        )
