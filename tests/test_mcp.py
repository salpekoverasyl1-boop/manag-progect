"""Проверки MCP-сервера: авторизация, протокол и инструменты."""

import os

os.environ.setdefault("SECRET_KEY", "test-secret")

import pytest  # noqa: E402

from app import create_app, db  # noqa: E402
from app.models import ApiToken, Category, Operation, User  # noqa: E402
from config import Config  # noqa: E402


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    WTF_CSRF_ENABLED = False


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        user = User(username="era", email="era@example.com")
        user.set_password("secret123")
        other = User(username="other", email="other@example.com")
        other.set_password("secret123")
        db.session.add_all([user, other])
        db.session.commit()
        _, raw = ApiToken.issue(user, "test")
        _, other_raw = ApiToken.issue(other, "other")
        db.session.commit()
        yield app, app.test_client(), raw, other_raw, user
        db.session.remove()
        db.drop_all()


def rpc(client, token, method, params=None, msg_id=1, headers=None, path="/mcp"):
    body = {"jsonrpc": "2.0", "method": method}
    if msg_id is not None:
        body["id"] = msg_id
    if params is not None:
        body["params"] = params
    h = {"Authorization": f"Bearer {token}"} if token else {}
    h.update(headers or {})
    return client.post(path, json=body, headers=h)


def call(client, token, name, **arguments):
    res = rpc(client, token, "tools/call", {"name": name, "arguments": arguments})
    assert res.status_code == 200, res.get_data(as_text=True)
    return res.get_json()["result"]


def test_requires_token(ctx):
    _, client, *_ = ctx
    assert rpc(client, None, "tools/list").status_code == 401
    assert rpc(client, "mm_wrong", "tools/list").status_code == 401
    assert "WWW-Authenticate" in rpc(client, None, "tools/list").headers


def test_get_is_not_allowed(ctx):
    _, client, raw, *_ = ctx
    assert client.get("/mcp", headers={"Authorization": f"Bearer {raw}"}).status_code == 405


def test_foreign_origin_rejected(ctx):
    _, client, raw, *_ = ctx
    res = rpc(client, raw, "tools/list", headers={"Origin": "https://evil.example"})
    assert res.status_code == 403


def test_legacy_initialize_and_notification(ctx):
    _, client, raw, *_ = ctx
    res = rpc(client, raw, "initialize", {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"},
    })
    result = res.get_json()["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert "tools" in result["capabilities"]
    assert rpc(client, raw, "notifications/initialized", msg_id=None).status_code == 202


def test_modern_request_and_version_checks(ctx):
    _, client, raw, *_ = ctx
    meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
    res = rpc(client, raw, "tools/list", {"_meta": meta},
              headers={"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/list"})
    result = res.get_json()["result"]
    assert result["resultType"] == "complete"
    names = {t["name"] for t in result["tools"]}
    assert {"get_balance", "add_operation", "list_operations", "get_report"} <= names
    assert all("handler" not in t for t in result["tools"])

    bad = rpc(client, raw, "tools/list", {"_meta": {**meta, "io.modelcontextprotocol/protocolVersion": "1900-01-01"}})
    assert bad.status_code == 400
    assert bad.get_json()["error"]["code"] == -32022

    mismatch = rpc(client, raw, "tools/list", {"_meta": meta}, headers={"MCP-Protocol-Version": "2025-11-25"})
    assert mismatch.get_json()["error"]["code"] == -32020


def test_add_and_read_operations(ctx):
    _, client, raw, *_ = ctx
    res = call(client, raw, "add_operation", kind="income", amount=150000, date="2026-11-05", category="Продажи", comment="Заказ №1")
    assert res["isError"] is False
    assert res["structuredContent"]["note"].startswith("Создана")
    call(client, raw, "add_operation", kind="expense", amount=40000, date="2026-11-10", category="Аренда")
    call(client, raw, "add_operation", kind="expense", amount=10000.5, date="2026-12-01", category="аренда")

    assert len(call(client, raw, "list_categories")["structuredContent"]["categories"]) == 2

    bal = call(client, raw, "get_balance")["structuredContent"]
    assert bal == {**bal, "income": 150000.0, "expense": 50000.5, "balance": 99999.5, "operations_count": 3}

    nov = call(client, raw, "get_balance", date_from="2026-11-01", date_to="2026-11-30")["structuredContent"]
    assert nov["balance"] == 110000.0

    ops = call(client, raw, "list_operations", category="Аренда")["structuredContent"]
    assert ops["total_found"] == 2 and ops["operations"][0]["date"] == "2026-12-01"
    assert call(client, raw, "list_operations", search="заказ")["structuredContent"]["total_found"] == 1

    report = call(client, raw, "get_report", group_by="category")["structuredContent"]
    assert report["groups"][0]["name"] == "Аренда"
    assert report["groups"][0]["share_of_expense_pct"] == 100.0
    months = call(client, raw, "get_report", group_by="month")["structuredContent"]["groups"]
    assert [m["name"] for m in months] == ["2026-11", "2026-12"]


def test_tool_errors_are_reported(ctx):
    _, client, raw, *_ = ctx
    res = call(client, raw, "add_operation", kind="expense", amount=-5)
    assert res["isError"] is True
    assert call(client, raw, "get_balance", date_from="05.11.2026")["isError"] is True
    unknown = rpc(client, raw, "tools/call", {"name": "nope", "arguments": {}})
    assert unknown.get_json()["error"]["code"] == -32602


def test_users_are_isolated(ctx):
    _, client, raw, other_raw, user = ctx
    created = call(client, raw, "add_operation", kind="income", amount=100)["structuredContent"]["created"]
    assert call(client, other_raw, "get_balance")["structuredContent"]["balance"] == 0
    assert call(client, other_raw, "delete_operation", id=created["id"])["isError"] is True
    assert call(client, raw, "delete_operation", id=created["id"])["isError"] is False
    assert Operation.query.count() == 0


def test_token_in_path(ctx):
    _, client, raw, *_ = ctx
    res = rpc(client, None, "tools/call", {"name": "get_balance", "arguments": {}}, path=f"/mcp/{raw}")
    assert res.status_code == 200
    assert rpc(client, None, "tools/list", path="/mcp/mm_wrong").status_code == 401


def test_settings_page_issues_and_revokes_tokens(ctx):
    _, client, *_ = ctx
    client.post("/auth/login", data={"username": "era", "password": "secret123"})
    page = client.get("/ai")
    assert page.status_code == 200 and "Подключение ИИ" in page.get_data(as_text=True)

    res = client.post("/ai/tokens", data={"name": "Ноутбук"})
    html = res.get_data(as_text=True)
    assert "Ваш новый токен" in html
    token = ApiToken.query.filter_by(name="Ноутбук").one()
    assert token.hint in html
    assert rpc(client, html.split('id="new-token">')[1].split("<")[0], "tools/list").status_code == 200

    client.post(f"/ai/tokens/{token.id}/delete")
    assert db.session.get(ApiToken, token.id) is None
