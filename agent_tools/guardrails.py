from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TrustedToolContext:
    """Server-injected identity context; never writable by LLM arguments."""

    platform: str
    chat_id: str
    buyer_id: str
    item_id: str
    item_price: float = 0.0
    bargain_count: int = 0


@dataclass(frozen=True)
class PriceDecision:
    action: str  # "AUTO_APPROVE" | "REQUIRE_APPROVAL" | "REJECT"
    reason: str
    discount_rate: float = 0.0
    floor_price: float = 0.0
    auto_min_price: float = 0.0


def verify_order_ownership(order: dict[str, Any] | None, ctx: TrustedToolContext) -> tuple[bool, str]:
    if order is None:
        return False, "未找到对应的订单记录"
    if order["platform"] != ctx.platform or order["buyer_id"] != ctx.buyer_id:
        return False, "权限校验失败：仅允许查询或操作当前买家本人订单"
    return True, "ok"


def evaluate_price_adjustment(
    order: dict[str, Any] | None,
    target_price: float,
    policy: dict[str, Any],
    ctx: TrustedToolContext,
) -> PriceDecision:
    """Deterministic code-level guardrail for order price adjustments."""
    ok, err = verify_order_ownership(order, ctx)
    if not ok or order is None:
        return PriceDecision(action="REJECT", reason=err)

    if order["status"] != "UNPAID":
        return PriceDecision(
            action="REJECT",
            reason=f"订单当前状态为 {order['status']}，仅待付款（UNPAID）订单支持改价",
        )

    if target_price <= 0:
        return PriceDecision(action="REJECT", reason="目标价格必须大于 0")

    current_price = float(order["current_price"])
    original_price = float(order["original_price"])
    floor_price = float(policy["floor_price"])
    auto_rate = float(policy["auto_max_discount_rate"])
    auto_min_price = max(floor_price, round(original_price * (1.0 - auto_rate), 2))

    if target_price >= current_price:
        return PriceDecision(
            action="REJECT",
            reason=f"目标价格 {target_price:.2f} 元不低于当前订单价 {current_price:.2f} 元，无需降价",
            floor_price=floor_price,
            auto_min_price=auto_min_price,
        )

    discount_rate = round((original_price - target_price) / original_price, 4) if original_price > 0 else 0.0

    if target_price < floor_price:
        return PriceDecision(
            action="REJECT",
            reason=(
                f"目标价 {target_price:.2f} 元低于商品底价红线（{floor_price:.2f} 元），"
                "系统风控已拦截，无法改价"
            ),
            discount_rate=discount_rate,
            floor_price=floor_price,
            auto_min_price=auto_min_price,
        )

    if discount_rate <= auto_rate + 1e-9:
        return PriceDecision(
            action="AUTO_APPROVE",
            reason=(
                f"降幅 {discount_rate * 100:.1f}% 在自动授权额度（≤{auto_rate * 100:.0f}%）内"
                f"且不低于底价 {floor_price:.2f} 元，允许自动改价"
            ),
            discount_rate=discount_rate,
            floor_price=floor_price,
            auto_min_price=auto_min_price,
        )

    return PriceDecision(
        action="REQUIRE_APPROVAL",
        reason=(
            f"目标价 {target_price:.2f} 元不低于底价（{floor_price:.2f} 元），"
            f"但降幅 {discount_rate * 100:.1f}% 超过自动上限（{auto_rate * 100:.0f}%），需转人工审批"
        ),
        discount_rate=discount_rate,
        floor_price=floor_price,
        auto_min_price=auto_min_price,
    )
