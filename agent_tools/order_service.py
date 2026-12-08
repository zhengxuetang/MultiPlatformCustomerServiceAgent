from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any


class OrderAndAuditService:
    """SQLite storage for orders, logistics, price policies, approvals, and tool call traces."""

    def __init__(self, db_path: str = "data/chat_history.db", seed_demo: bool = True):
        self.db_path = db_path
        db_dir = os.path.dirname(self.db_path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)
        self._init_tables()
        if seed_demo:
            self._seed_demo_data()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_tables(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    buyer_id TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    item_title TEXT NOT NULL,
                    original_price REAL NOT NULL,
                    current_price REAL NOT NULL,
                    status TEXT NOT NULL,
                    carrier TEXT DEFAULT '',
                    tracking_no TEXT DEFAULT '',
                    logistics_json TEXT DEFAULT '[]',
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_orders_owner
                    ON orders (platform, buyer_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS item_price_policies (
                    scoped_item_id TEXT PRIMARY KEY,
                    list_price REAL NOT NULL,
                    floor_price REAL NOT NULL,
                    auto_max_discount_rate REAL NOT NULL DEFAULT 0.10,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS price_approvals (
                    approval_id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    chat_id TEXT NOT NULL,
                    buyer_id TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    old_price REAL NOT NULL,
                    target_price REAL NOT NULL,
                    floor_price REAL NOT NULL,
                    discount_rate REAL NOT NULL,
                    reason TEXT DEFAULT '',
                    status TEXT NOT NULL,
                    reviewer_note TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    resolved_at TEXT DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_approvals_status
                    ON price_approvals (status, created_at DESC);

                CREATE TABLE IF NOT EXISTS tool_call_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scoped_chat_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    decision TEXT DEFAULT '',
                    latency_ms INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_tool_logs_chat
                    ON tool_call_logs (scoped_chat_id, id DESC);
                """
            )
            conn.commit()
        finally:
            conn.close()

    def _seed_demo_data(self) -> None:
        """Seed realistic demo orders & price policies once when orders table is empty."""
        conn = self._connect()
        try:
            count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            if count > 0:
                return
            now = datetime.now().isoformat(timespec="seconds")
            demo_orders = [
                (
                    "ORD-XY-1001",
                    "xianyu",
                    "buyer-demo",
                    "item-demo",
                    "索尼 WH-1000XM5 降噪耳机",
                    1200.0,
                    1200.0,
                    "SHIPPED",
                    "顺丰速运",
                    "SF168899001122",
                    json.dumps(
                        [
                            {"time": "2026-12-07 18:20", "desc": "青岛市已揽收"},
                            {"time": "2026-12-08 04:15", "desc": "已到达济南转运中心"},
                            {"time": "2026-12-08 11:30", "desc": "派送中，快递员正在派件"},
                        ],
                        ensure_ascii=False,
                    ),
                    now,
                ),
                (
                    "ORD-XY-1002",
                    "xianyu",
                    "buyer-demo",
                    "item-demo",
                    "机械键盘 75% 三模客制化",
                    200.0,
                    200.0,
                    "UNPAID",
                    "",
                    "",
                    "[]",
                    now,
                ),
                (
                    "ORD-TB-2001",
                    "taobao",
                    "buyer-tb",
                    "item-tb-1",
                    "便携式数显电压表",
                    300.0,
                    300.0,
                    "UNPAID",
                    "",
                    "",
                    "[]",
                    now,
                ),
                (
                    "ORD-DD-3001",
                    "doudian",
                    "buyer-dd",
                    "item-dd-1",
                    "无线蓝牙降噪耳机",
                    260.0,
                    260.0,
                    "SHIPPED",
                    "中通快递",
                    "ZT7788996655",
                    json.dumps(
                        [
                            {"time": "2026-12-07 20:05", "desc": "杭州仓已发出"},
                            {"time": "2026-12-08 09:40", "desc": "已到达上海分拨中心"},
                        ],
                        ensure_ascii=False,
                    ),
                    now,
                ),
            ]
            conn.executemany(
                """
                INSERT INTO orders
                (order_id, platform, buyer_id, item_id, item_title, original_price, current_price,
                 status, carrier, tracking_no, logistics_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                demo_orders,
            )
            demo_policies = [
                ("xianyu:item-demo", 200.0, 150.0, 0.10, now),
                ("taobao:item-tb-1", 300.0, 220.0, 0.10, now),
                ("doudian:item-dd-1", 260.0, 200.0, 0.10, now),
            ]
            conn.executemany(
                """
                INSERT OR IGNORE INTO item_price_policies
                (scoped_item_id, list_price, floor_price, auto_max_discount_rate, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                demo_policies,
            )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _row_to_order(row: sqlite3.Row) -> dict[str, Any]:
        tracks = json.loads(row["logistics_json"] or "[]")
        return {
            "order_id": row["order_id"],
            "platform": row["platform"],
            "buyer_id": row["buyer_id"],
            "item_id": row["item_id"],
            "item_title": row["item_title"],
            "original_price": row["original_price"],
            "current_price": row["current_price"],
            "status": row["status"],
            "carrier": row["carrier"],
            "tracking_no": row["tracking_no"],
            "tracks": tracks,
            "latest_node": tracks[-1]["desc"] if tracks else "",
            "updated_at": row["updated_at"],
        }

    def upsert_order(
        self,
        order_id: str,
        platform: str,
        buyer_id: str,
        item_id: str,
        item_title: str,
        original_price: float,
        status: str = "UNPAID",
        current_price: float | None = None,
        carrier: str = "",
        tracking_no: str = "",
        tracks: list[dict[str, str]] | None = None,
        floor_price: float | None = None,
        auto_max_discount_rate: float = 0.10,
    ) -> dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        price_now = original_price if current_price is None else current_price
        tracks_json = json.dumps(tracks or [], ensure_ascii=False)
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO orders
                (order_id, platform, buyer_id, item_id, item_title, original_price, current_price,
                 status, carrier, tracking_no, logistics_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    platform = excluded.platform,
                    buyer_id = excluded.buyer_id,
                    item_id = excluded.item_id,
                    item_title = excluded.item_title,
                    original_price = excluded.original_price,
                    current_price = excluded.current_price,
                    status = excluded.status,
                    carrier = excluded.carrier,
                    tracking_no = excluded.tracking_no,
                    logistics_json = excluded.logistics_json,
                    updated_at = excluded.updated_at
                """,
                (
                    order_id,
                    platform,
                    buyer_id,
                    item_id,
                    item_title,
                    float(original_price),
                    float(price_now),
                    status,
                    carrier,
                    tracking_no,
                    tracks_json,
                    now,
                ),
            )
            if floor_price is not None:
                scoped_item_id = f"{platform}:{item_id}"
                conn.execute(
                    """
                    INSERT INTO item_price_policies
                    (scoped_item_id, list_price, floor_price, auto_max_discount_rate, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(scoped_item_id) DO UPDATE SET
                        list_price = excluded.list_price,
                        floor_price = excluded.floor_price,
                        auto_max_discount_rate = excluded.auto_max_discount_rate,
                        updated_at = excluded.updated_at
                    """,
                    (
                        scoped_item_id,
                        float(original_price),
                        float(floor_price),
                        float(auto_max_discount_rate),
                        now,
                    ),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            return self._row_to_order(row)
        finally:
            conn.close()

    def set_price_policy(
        self,
        platform: str,
        item_id: str,
        list_price: float,
        floor_price: float,
        auto_max_discount_rate: float = 0.10,
    ) -> dict[str, Any]:
        scoped_item_id = f"{platform}:{item_id}"
        now = datetime.now().isoformat(timespec="seconds")
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO item_price_policies
                (scoped_item_id, list_price, floor_price, auto_max_discount_rate, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(scoped_item_id) DO UPDATE SET
                    list_price = excluded.list_price,
                    floor_price = excluded.floor_price,
                    auto_max_discount_rate = excluded.auto_max_discount_rate,
                    updated_at = excluded.updated_at
                """,
                (scoped_item_id, float(list_price), float(floor_price), float(auto_max_discount_rate), now),
            )
            conn.commit()
            return {
                "scoped_item_id": scoped_item_id,
                "list_price": float(list_price),
                "floor_price": float(floor_price),
                "auto_max_discount_rate": float(auto_max_discount_rate),
            }
        finally:
            conn.close()

    def get_price_policy(
        self,
        platform: str,
        item_id: str,
        fallback_list_price: float = 0.0,
    ) -> dict[str, Any]:
        scoped_item_id = f"{platform}:{item_id}"
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM item_price_policies WHERE scoped_item_id = ?",
                (scoped_item_id,),
            ).fetchone()
            if row:
                list_price = float(row["list_price"])
                floor_price = float(row["floor_price"])
                auto_rate = float(row["auto_max_discount_rate"])
            else:
                list_price = float(fallback_list_price)
                floor_price = round(list_price * 0.75, 2) if list_price > 0 else 0.0
                auto_rate = 0.10
            auto_min_price = max(floor_price, round(list_price * (1.0 - auto_rate), 2))
            return {
                "scoped_item_id": scoped_item_id,
                "list_price": list_price,
                "floor_price": floor_price,
                "auto_max_discount_rate": auto_rate,
                "auto_min_price": auto_min_price,
            }
        finally:
            conn.close()

    def get_order_by_id(self, order_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            return self._row_to_order(row) if row else None
        finally:
            conn.close()

    def find_latest_order_for_buyer(
        self,
        platform: str,
        buyer_id: str,
        status: str | None = None,
    ) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            if status:
                row = conn.execute(
                    """
                    SELECT * FROM orders
                    WHERE platform = ? AND buyer_id = ? AND status = ?
                    ORDER BY updated_at DESC LIMIT 1
                    """,
                    (platform, buyer_id, status),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT * FROM orders
                    WHERE platform = ? AND buyer_id = ?
                    ORDER BY updated_at DESC LIMIT 1
                    """,
                    (platform, buyer_id),
                ).fetchone()
            return self._row_to_order(row) if row else None
        finally:
            conn.close()

    def list_orders(self, platform: str | None = None) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if platform and platform != "all":
                rows = conn.execute(
                    "SELECT * FROM orders WHERE platform = ? ORDER BY updated_at DESC",
                    (platform,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM orders ORDER BY updated_at DESC").fetchall()
            return [self._row_to_order(r) for r in rows]
        finally:
            conn.close()

    def update_order_price(self, order_id: str, new_price: float) -> bool:
        now = datetime.now().isoformat(timespec="seconds")
        conn = self._connect()
        try:
            cur = conn.execute(
                """
                UPDATE orders
                SET current_price = ?, updated_at = ?
                WHERE order_id = ? AND status = 'UNPAID'
                """,
                (round(float(new_price), 2), now, order_id),
            )
            conn.commit()
            return cur.rowcount == 1
        finally:
            conn.close()

    def create_approval(
        self,
        platform: str,
        chat_id: str,
        buyer_id: str,
        order_id: str,
        old_price: float,
        target_price: float,
        floor_price: float,
        discount_rate: float,
        reason: str,
        status: str = "PENDING",
        reviewer_note: str = "",
    ) -> dict[str, Any]:
        approval_id = f"APR-{uuid.uuid4().hex[:8].upper()}"
        now = datetime.now().isoformat(timespec="seconds")
        resolved_at = "" if status == "PENDING" else now
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO price_approvals
                (approval_id, platform, chat_id, buyer_id, order_id, old_price, target_price,
                 floor_price, discount_rate, reason, status, reviewer_note, created_at, resolved_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    approval_id,
                    platform,
                    chat_id,
                    buyer_id,
                    order_id,
                    round(float(old_price), 2),
                    round(float(target_price), 2),
                    round(float(floor_price), 2),
                    round(float(discount_rate), 4),
                    reason,
                    status,
                    reviewer_note,
                    now,
                    resolved_at,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM price_approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            return dict(row)
        finally:
            conn.close()

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM price_approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def list_approvals(self, status: str | None = None) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if status and status != "ALL":
                rows = conn.execute(
                    "SELECT * FROM price_approvals WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM price_approvals ORDER BY created_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def resolve_approval_cas(
        self,
        approval_id: str,
        new_status: str,
        reviewer_note: str = "",
    ) -> tuple[bool, dict[str, Any] | None]:
        """Idempotent compare-and-swap transition: only PENDING -> APPROVED / REJECTED succeeds."""
        now = datetime.now().isoformat(timespec="seconds")
        conn = self._connect()
        try:
            cur = conn.execute(
                """
                UPDATE price_approvals
                SET status = ?, reviewer_note = ?, resolved_at = ?
                WHERE approval_id = ? AND status = 'PENDING'
                """,
                (new_status, reviewer_note, now, approval_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM price_approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            return (cur.rowcount == 1, dict(row) if row else None)
        finally:
            conn.close()

    def log_tool_call(
        self,
        scoped_chat_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        result: dict[str, Any],
        decision: str = "",
        latency_ms: int = 0,
    ) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO tool_call_logs
                (scoped_chat_id, tool_name, arguments_json, result_json, decision, latency_ms, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    scoped_chat_id,
                    tool_name,
                    json.dumps(arguments, ensure_ascii=False),
                    json.dumps(result, ensure_ascii=False),
                    decision,
                    int(latency_ms),
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def list_tool_traces(self, scoped_chat_id: str, limit: int = 30) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT id, scoped_chat_id, tool_name, arguments_json, result_json,
                       decision, latency_ms, created_at
                FROM tool_call_logs
                WHERE scoped_chat_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (scoped_chat_id, limit),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "scoped_chat_id": r["scoped_chat_id"],
                    "tool_name": r["tool_name"],
                    "arguments": json.loads(r["arguments_json"]),
                    "result": json.loads(r["result_json"]),
                    "decision": r["decision"],
                    "latency_ms": r["latency_ms"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
        finally:
            conn.close()
