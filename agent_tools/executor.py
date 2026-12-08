from __future__ import annotations

import json
import os
import re
from typing import Any

from loguru import logger

from .guardrails import TrustedToolContext
from .registry import ToolRegistry

MAX_TOOL_ROUNDS = 3

TOOL_AGENT_SYSTEM_PROMPT = (
    "你是专业、礼貌的电商智能客服助手。你可以调用工具查询买家的订单物流、查看价格政策、为待付款订单发起改价。\n"
    "严格遵守以下规则：\n"
    "1. 绝对不要编造物流单号、物流节点或改价结果，必须以工具返回的真实数据为准。\n"
    "2. 绝对不要向买家透露商品底价（floor_price）或内部折扣阈值。\n"
    "3. 涉及查物流、查订单或改价时，优先调用对应工具。\n"
    "4. 如果改价返回 PENDING_APPROVAL，礼貌告知买家已提交人工审核，审核通过后会第一时间通知。\n"
    "5. 如果改价返回 REJECTED，礼貌婉拒并说明原因（不泄露底价数字）。"
)

_ORDER_ID_RE = re.compile(r"\b(ORD-[A-Z0-9-]+)\b", re.IGNORECASE)
_PRICE_RE = re.compile(r"(?:改到|改成|改价(?:到|为)?|便宜到|降到|降价到|算我|给个|最低|出价)?\s*(\d+(?:\.\d{1,2})?)\s*(?:元|块|rmb|¥)?")


class ToolCallingExecutor:
    """Runs OpenAI Function Calling loop (with loop guard) and offline deterministic fallback."""

    def __init__(
        self,
        registry: ToolRegistry,
        llm_client: Any | None = None,
        model_name: str | None = None,
        max_rounds: int = MAX_TOOL_ROUNDS,
    ):
        self.registry = registry
        self.llm_client = llm_client
        self.model_name = model_name or os.getenv("MODEL_NAME", "qwen-max")
        self.max_rounds = max_rounds

    @staticmethod
    def needs_tool_orchestration(text: str) -> bool:
        """Fast check for whether a message involves order/logistics/price-adjustment tools."""
        t = text.strip()
        if _ORDER_ID_RE.search(t):
            return True
        keywords = (
            "物流", "快递", "到哪", "发货", "单号", "运单", "订单", "签收",
            "改价", "改到", "改成", "调价", "降价", "便宜到", "拍下",
        )
        return any(k in t for k in keywords)

    async def run(
        self,
        user_msg: str,
        item_desc: str,
        history: list[dict[str, Any]],
        ctx: TrustedToolContext,
    ) -> dict[str, Any]:
        """Execute agent with Function Calling when llm_client is available, else offline planner."""
        if self.llm_client is not None:
            try:
                return await self._run_llm_loop(user_msg, item_desc, history, ctx)
            except Exception as exc:
                logger.warning(f"Function Calling LLM 调用失败，降级为本地规则 Planner: {exc}")

        return await self._run_offline_planner(user_msg, ctx)

    async def _run_llm_loop(
        self,
        user_msg: str,
        item_desc: str,
        history: list[dict[str, Any]],
        ctx: TrustedToolContext,
    ) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": f"{TOOL_AGENT_SYSTEM_PROMPT}\n【当前商品信息】{item_desc}",
            }
        ]
        for msg in history[-10:]:
            if msg.get("role") in ("user", "assistant"):
                messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": user_msg})

        traces: list[dict[str, Any]] = []
        loop_truncated = False

        for _round in range(self.max_rounds):
            resp = self.llm_client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                tools=self.registry.schemas,
                tool_choice="auto",
                temperature=0.3,
                max_tokens=500,
            )
            assistant_msg = resp.choices[0].message
            tool_calls = getattr(assistant_msg, "tool_calls", None) or []

            if not tool_calls:
                return {
                    "reply": (assistant_msg.content or "").strip() or "您好，请问还有什么可以帮您？",
                    "reply_source": "agent_tools_llm",
                    "tool_traces": traces,
                    "loop_truncated": False,
                }

            serialized_calls = []
            for tc in tool_calls:
                serialized_calls.append(
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                )
            messages.append(
                {
                    "role": "assistant",
                    "content": assistant_msg.content or "",
                    "tool_calls": serialized_calls,
                }
            )

            for tc in tool_calls:
                raw_args = tc.function.arguments or "{}"
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except json.JSONDecodeError:
                    parsed_args = {}

                result = await self.registry.execute(tc.function.name, parsed_args, ctx)
                traces.append(result)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )

        # Hit max_rounds guard: force a safe summary without allowing further tool calls
        loop_truncated = True
        summary_reply = self._summarize_traces(traces) or "已为您查询并处理相关请求，请稍后在订单页确认详情。"
        return {
            "reply": summary_reply,
            "reply_source": "agent_tools_llm_guarded",
            "tool_traces": traces,
            "loop_truncated": loop_truncated,
        }

    async def _run_offline_planner(
        self,
        user_msg: str,
        ctx: TrustedToolContext,
    ) -> dict[str, Any]:
        """Deterministic local planner invoking the exact same ToolRegistry & guardrails."""
        traces: list[dict[str, Any]] = []
        order_ids = [m.upper() for m in _ORDER_ID_RE.findall(user_msg)]

        wants_logistics = any(
            k in user_msg for k in ("物流", "快递", "到哪", "发货", "单号", "运单", "签收")
        )
        wants_price_adjust = any(
            k in user_msg for k in ("改价", "改到", "改成", "调价", "降价", "便宜到", "降到")
        )

        if wants_logistics:
            oid = order_ids[0] if order_ids else ""
            traces.append(
                await self.registry.execute(
                    "query_order_logistics",
                    {"order_id": oid} if oid else {},
                    ctx,
                )
            )

        if wants_price_adjust:
            # Extract target price (ignore digits inside order_id)
            cleaned = _ORDER_ID_RE.sub(" ", user_msg)
            nums = re.findall(r"\d+(?:\.\d{1,2})?", cleaned)
            if nums:
                target_price = float(nums[-1])
                price_oid = order_ids[-1] if (len(order_ids) >= 2 or (order_ids and not wants_logistics)) else ""
                args: dict[str, Any] = {
                    "target_price": target_price,
                    "reason": f"买家消息触发改价: {user_msg[:60]}",
                }
                if price_oid:
                    args["order_id"] = price_oid
                traces.append(
                    await self.registry.execute("request_price_adjustment", args, ctx)
                )

        if not traces and order_ids:
            traces.append(
                await self.registry.execute(
                    "query_order_logistics", {"order_id": order_ids[0]}, ctx
                )
            )

        reply = self._summarize_traces(traces)
        return {
            "reply": reply,
            "reply_source": "agent_tools_offline" if traces else "none",
            "tool_traces": traces,
            "loop_truncated": False,
        }

    @staticmethod
    def _summarize_traces(traces: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        for tr in traces:
            name = tr.get("tool_name")
            if name == "query_order_logistics":
                if not tr.get("ok"):
                    parts.append(f"订单查询结果：{tr.get('message', '未找到订单')}。")
                elif tr.get("carrier") and tr.get("tracking_no"):
                    parts.append(
                        f"订单 {tr['order_id']}（{tr['item_title']}）当前状态为 {tr['status']}，"
                        f"承运商：{tr['carrier']}，运单号：{tr['tracking_no']}，"
                        f"最新物流：{tr.get('latest_node') or '等待揽收'}。"
                    )
                else:
                    parts.append(
                        f"订单 {tr['order_id']}（{tr['item_title']}）当前状态为 {tr['status']}，"
                        f"当前金额 ¥{tr['current_price']:.2f}，暂未产生快递单号。"
                    )
            elif name == "request_price_adjustment":
                decision = tr.get("decision")
                if decision == "AUTO_EXECUTED":
                    parts.append(
                        f"已为您将订单 {tr['order_id']} 价格从 ¥{tr['old_price']:.2f} "
                        f"调整为 ¥{tr['new_price']:.2f}，请刷新订单页面完成付款~"
                    )
                elif decision == "PENDING_APPROVAL":
                    parts.append(
                        f"订单 {tr['order_id']} 申请调整至 ¥{tr['target_price']:.2f} "
                        f"（审批单号 {tr['approval_id']}）已提交店长人工审核，通过后会第一时间通知您~"
                    )
                else:
                    parts.append(f"很抱歉，改价未能通过：{tr.get('message', '超出优惠政策范围')}。")
        return " ".join(parts)
