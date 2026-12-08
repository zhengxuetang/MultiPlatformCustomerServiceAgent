from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class PlatformType(str, Enum):
    XIANYU = "xianyu"
    TAOBAO = "taobao"
    PINDUODUO = "pinduoduo"
    DOUDIAN = "doudian"


@dataclass
class IncomingMessage:
    platform: PlatformType
    chat_id: str
    buyer_id: str
    item_id: str
    text: str
    item_title: str = ""
    item_price: float = 0.0
    item_desc: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["platform"] = self.platform.value
        return data


@dataclass
class PlatformStatus:
    platform: PlatformType
    display_name: str
    connected: bool
    mode: str  # "live" | "skeleton" | "mock"
    last_heartbeat: str = ""
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["platform"] = self.platform.value
        return data


class BasePlatformAdapter(ABC):
    """Unified interface for all e-commerce platform adapters."""

    platform: PlatformType
    display_name: str

    @abstractmethod
    async def connect(self) -> PlatformStatus:
        """Initialize connection or verify credentials."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Close underlying connections cleanly."""

    @abstractmethod
    async def send_reply(self, chat_id: str, buyer_id: str, text: str) -> dict[str, Any]:
        """Send a reply back to the buyer on this platform."""

    async def adjust_order_price(self, order_id: str, new_price: float) -> dict[str, Any]:
        """Adjust an unpaid order price on this platform (override for live platform API)."""
        return {
            "platform": self.platform.value,
            "order_id": order_id,
            "new_price": round(float(new_price), 2),
            "adjusted": True,
            "mode": self.get_status().mode,
        }

    @abstractmethod
    def get_status(self) -> PlatformStatus:
        """Return current connection status."""

    def normalize_message(
        self,
        chat_id: str,
        buyer_id: str,
        item_id: str,
        text: str,
        item_title: str = "",
        item_price: float = 0.0,
        item_desc: str = "",
    ) -> IncomingMessage:
        """Build a standardized IncomingMessage for the unified engine."""
        return IncomingMessage(
            platform=self.platform,
            chat_id=chat_id,
            buyer_id=buyer_id,
            item_id=item_id,
            text=text,
            item_title=item_title,
            item_price=item_price,
            item_desc=item_desc,
        )
