from __future__ import annotations

import time
from typing import Any, Awaitable, Callable

from .guardrails import TrustedToolContext, evaluate_price_adjustment, verify_order_ownership
from .order_service import OrderAndAuditService

AdjustPriceCallback = Callable[[str, str, float], Awaitable[dict[str, Any]]]


OPENAI_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "query_order_logistics",
            "description": "查询当前买家本人在当前平台的订单状态和快递物流轨迹。不传 order_id 时自动查询该买家最新订单。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "可选的订单号，如 ORD-XY-1001；留空则查询最新订单。",
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_price_policy",
            "description": "查询当前商品的标价、允许自动改价的最低区间及议价政策（不会向买家泄露底价）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_id": {
                        "type": "string",
                        "description": "可选商品ID；留空则使用当前会话商品。",
                    },
                    "offer_price": {
                        "type": "number",
                        "description": "买家提出的心理价位（元），可选。",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_price_adjustment",
            "description": "为当前买家的待付款订单发起改价。系统会自动执行底价与风控校验：安全范围内自动改价，超幅降价自动转人工审批，低于底价或已付款则拒绝。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "待付款订单号；留空则自动匹配当前买家最新的待付款订单。",
                    },
                    "target_price": {
                        "type": "number",
                        "description": "希望调整后的订单目标价格（元）。",
                    },
                    "reason": {
                        "type": "string",
                        "description": "改价原因说明，如买家议价、老客优惠等。",
                    },
                },
                "required": ["target_price"],
            },
        },
    },
]


class ToolRegistry:
    """Registers OpenAI tool schemas and dispatches tool calls with server-enforced guardrails."""

    def __init__(
        self,
        order_service: OrderAndAuditService,
        adjust_price_callback: AdjustPriceCallback | None = None,
    ):
        self.order_service = order_service
        self.adjust_price_callback = adjust_price_callback

    @property
    def schemas(self) -> list[dict[str, Any]]:
        return OPENAI_TOOL_SCHEMAS

    async def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        ctx: TrustedToolContext,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        scoped_chat_id = f"{ctx.platform}:{ctx.chat_id}"

        if tool_name == "query_order_logistics":
            result = self._handle_query_logistics(arguments, ctx)
        elif tool_name == "check_price_policy":
            result = self._handle_check_price_policy(arguments, ctx)
        elif tool_name == "request_price_adjustment":
            result = await self._handle_request_price_adjustment(arguments, ctx)
        else:
            result = {
                "ok": False,
                "decision": "UNKNOWN_TOOL",
                "message": f"未知工具: {tool_name}",
            }

        latency_ms = int((time.perf_counter() - started) * 1000)
        self.order_service.log_tool_call(
            scoped_chat_id=scoped_chat_id,
            tool_name=tool_name,
            arguments=arguments,
            result=result,
            decision=str(result.get("decision", "")),
            latency_ms=latency_ms,
        )
        return {**result, "tool_name": tool_name, "latency_ms": latency_ms}

    def _handle_query_logistics(
        self,
        arguments: dict[str, Any],
        ctx: TrustedToolContext,
    ) -> dict[str, Any]:
        order_id = str(arguments.get("order_id") or "").strip()
        if order_id:
            order = self.order_service.get_order_by_id(order_id)
            ok, err = verify_order_ownership(order, ctx)
            if not ok or order is None:
                return {"ok": False, "decision": "DENIED", "message": err}
        else:
            order = self.order_service.find_latest_order_for_buyer(ctx.platform, ctx.buyer_id)
            if order is None:
                return {
                    "ok": False,
                    "decision": "NOT_FOUND",
                    "message": "当前账号暂无可查询的订单记录",
                }

        return {
            "ok": True,
            "decision": "ALLOWED",
            "order_id": order["order_id"],
            "item_title": order["item_title"],
            "status": order["status"],
            "current_price": order["current_price"],
            "carrier": order["carrier"],
            "tracking_no": order["tracking_no"],
            "latest_node": order["latest_node"],
            "tracks": order["tracks"],
        }

    def _handle_check_price_policy(
        self,
        arguments: dict[str, Any],
        ctx: TrustedToolContext,
    ) -> dict[str, Any]:
        item_id = str(arguments.get("item_id") or ctx.item_id).strip()
        policy = self.order_service.get_price_policy(
            ctx.platform,
            item_id,
            fallback_list_price=ctx.item_price,
        )
        offer_price = arguments.get("offer_price")
        hint = "NORMAL"
        if offer_price is not None:
            try:
                offer = float(offer_price)
                if offer < policy["floor_price"]:
                    hint = "BELOW_FLOOR_REJECT"
                elif offer < policy["auto_min_price"]:
                    hint = "NEED_MANUAL_APPROVAL"
                else:
                    hint = "WITHIN_AUTO_LIMIT"
            except (TypeError, ValueError):
                hint = "INVALID_OFFER"

        return {
            "ok": True,
            "decision": hint,
            "list_price": policy["list_price"],
            "floor_price": policy["floor_price"],
            "auto_min_price": policy["auto_min_price"],
            "auto_max_discount_rate": policy["auto_max_discount_rate"],
            "bargain_count": ctx.bargain_count,
        }

    async def _handle_request_price_adjustment(
        self,
        arguments: dict[str, Any],
        ctx: TrustedToolContext,
    ) -> dict[str, Any]:
        try:
            target_price = float(arguments["target_price"])
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "decision": "REJECT", "message": "缺少合法的目标价格 target_price"}

        reason = str(arguments.get("reason") or "买家议价申请改价").strip()
        order_id = str(arguments.get("order_id") or "").strip()

        if order_id:
            order = self.order_service.get_order_by_id(order_id)
        else:
            order = self.order_service.find_latest_order_for_buyer(
                ctx.platform, ctx.buyer_id, status="UNPAID"
            )
            if order is None:
                order = self.order_service.find_latest_order_for_buyer(ctx.platform, ctx.buyer_id)

        item_id = order["item_id"] if order else ctx.item_id
        fallback_price = order["original_price"] if order else ctx.item_price
        policy = self.order_service.get_price_policy(
            ctx.platform, item_id, fallback_list_price=fallback_price
        )
        decision = evaluate_price_adjustment(order, target_price, policy, ctx)

        if decision.action == "REJECT" or order is None:
            return {
                "ok": False,
                "decision": "REJECTED",
                "order_id": order["order_id"] if order else order_id,
                "message": decision.reason,
            }

        if decision.action == "AUTO_APPROVE":
            old_price = float(order["current_price"])
            updated = self.order_service.update_order_price(order["order_id"], target_price)
            if not updated:
                return {
                    "ok": False,
                    "decision": "REJECTED",
                    "order_id": order["order_id"],
                    "message": "订单状态已变更，改价未生效",
                }
            adapter_receipt: dict[str, Any] = {}
            if self.adjust_price_callback is not None:
                adapter_receipt = await self.adjust_price_callback(
                    ctx.platform, order["order_id"], target_price
                )
            approval = self.order_service.create_approval(
                platform=ctx.platform,
                chat_id=ctx.chat_id,
                buyer_id=ctx.buyer_id,
                order_id=order["order_id"],
                old_price=old_price,
                target_price=target_price,
                floor_price=decision.floor_price,
                discount_rate=decision.discount_rate,
                reason=reason,
                status="AUTO_EXECUTED",
                reviewer_note="风控护栏自动放行",
            )
            return {
                "ok": True,
                "decision": "AUTO_EXECUTED",
                "approval_id": approval["approval_id"],
                "order_id": order["order_id"],
                "old_price": old_price,
                "new_price": round(target_price, 2),
                "adapter_receipt": adapter_receipt,
                "message": decision.reason,
            }

        # REQUIRE_APPROVAL -> create PENDING HITL approval record
        approval = self.order_service.create_approval(
            platform=ctx.platform,
            chat_id=ctx.chat_id,
            buyer_id=ctx.buyer_id,
            order_id=order["order_id"],
            old_price=float(order["current_price"]),
            target_price=target_price,
            floor_price=decision.floor_price,
            discount_rate=decision.discount_rate,
            reason=reason,
            status="PENDING",
        )
        return {
            "ok": True,
            "decision": "PENDING_APPROVAL",
            "approval_id": approval["approval_id"],
            "order_id": order["order_id"],
            "old_price": float(order["current_price"]),
            "target_price": round(target_price, 2),
            "discount_rate": decision.discount_rate,
            "message": decision.reason,
        }
