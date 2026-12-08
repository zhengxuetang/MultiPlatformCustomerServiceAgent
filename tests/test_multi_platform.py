from fastapi.testclient import TestClient

from web_console import create_console_app


def _make_client(tmp_path):
    db_file = tmp_path / "multi_test.db"
    app = create_console_app(db_path=str(db_file))
    return TestClient(app)


def test_four_platforms_status_and_html_console(tmp_path):
    with _make_client(tmp_path) as client:
        html_resp = client.get("/")
        assert html_resp.status_code == 200
        assert "多平台智能客服控制台" in html_resp.text

        status_resp = client.get("/api/status")
        assert status_resp.status_code == 200
        platforms = {item["platform"]: item for item in status_resp.json()}
        assert set(platforms.keys()) == {"xianyu", "taobao", "pinduoduo", "doudian"}
        assert platforms["taobao"]["connected"] is True
        assert platforms["pinduoduo"]["connected"] is True
        assert platforms["doudian"]["connected"] is True


def test_simulate_four_platforms_and_isolate_context(tmp_path):
    with _make_client(tmp_path) as client:
        for plat in ("xianyu", "taobao", "pinduoduo", "doudian"):
            resp = client.post(
                "/api/simulate",
                json={
                    "platform": plat,
                    "chat_id": "same-chat-id",
                    "buyer_id": f"buyer-{plat}",
                    "item_id": "item-1",
                    "item_title": f"{plat}商品",
                    "item_price": 199,
                    "text": "能便宜点吗？",
                },
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["platform"] == plat
            assert data["replied"] is True
            assert data["reply"]

        all_convs = client.get("/api/conversations").json()
        assert len(all_convs) == 4

        tb_convs = client.get("/api/conversations?platform=taobao").json()
        assert len(tb_convs) == 1
        assert tb_convs[0]["platform"] == "taobao"


def test_manual_takeover_blocks_ai_and_allows_manual_reply(tmp_path):
    with _make_client(tmp_path) as client:
        toggle = client.post("/api/conversations/doudian/chat-99/toggle")
        assert toggle.status_code == 200
        assert toggle.json()["manual_mode"] is True

        sim = client.post(
            "/api/simulate",
            json={
                "platform": "doudian",
                "chat_id": "chat-99",
                "item_title": "蓝牙耳机",
                "text": "什么时候发货？",
            },
        )
        assert sim.status_code == 200
        assert sim.json()["manual_mode"] is True
        assert sim.json()["replied"] is False

        manual = client.post(
            "/api/conversations/doudian/chat-99/reply",
            json={"text": "今天下午五点前发出，请放心。"},
        )
        assert manual.status_code == 200
        assert manual.json()["sent"] is True

        detail = client.get("/api/conversations/doudian/chat-99").json()
        contents = [m["content"] for m in detail["messages"]]
        assert "什么时候发货？" in contents
        assert "今天下午五点前发出，请放心。" in contents
