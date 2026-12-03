"""Минимальный MCP-сервер (только инструменты) поверх JSON-RPC.

Работает без состояния: каждый HTTP-запрос самодостаточен, сессий нет.
Поддерживает обе «эпохи» протокола:
  * 2026-07-28 — без initialize, версия приходит в params._meta;
  * 2025-03-26 … 2025-11-25 — со старым рукопожатием initialize.
"""

import json
import logging

from app import db
from app.mcp_server.tools import TOOLS_BY_NAME, ToolError, public_tools

log = logging.getLogger(__name__)

MODERN_VERSIONS = ["2026-07-28"]
LEGACY_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
SUPPORTED_VERSIONS = MODERN_VERSIONS + LEGACY_VERSIONS
LATEST_LEGACY = LEGACY_VERSIONS[0]

META_VERSION = "io.modelcontextprotocol/protocolVersion"

SERVER_INFO = {"name": "moi-dengi", "title": "Мои деньги", "version": "1.0.0"}
INSTRUCTIONS = (
    "Сервер приложения «Мои деньги»: учёт доходов и расходов малого бизнеса, суммы в тенге (KZT). "
    "Даты передавайте в формате ГГГГ-ММ-ДД. Перед delete_operation уточняйте у пользователя."
)

# Коды ошибок JSON-RPC / MCP
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
HEADER_MISMATCH = -32020
UNSUPPORTED_VERSION = -32022


class RpcError(Exception):
    def __init__(self, code, message, data=None, http_status=200):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data
        self.http_status = http_status


def error_body(msg_id, code, message, data=None):
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    body = {"jsonrpc": "2.0", "error": error}
    if msg_id is not None:
        body["id"] = msg_id
    return body


def _check_version(params, header_version):
    """Сверяет версию из _meta с заголовком MCP-Protocol-Version."""
    meta = params.get("_meta") if isinstance(params, dict) else None
    body_version = meta.get(META_VERSION) if isinstance(meta, dict) else None
    if body_version and header_version and body_version != header_version:
        raise RpcError(HEADER_MISMATCH, "MCP-Protocol-Version не совпадает с _meta", http_status=400)
    version = body_version or header_version
    if version and version not in SUPPORTED_VERSIONS:
        raise RpcError(
            UNSUPPORTED_VERSION,
            "Unsupported protocol version",
            {"supported": SUPPORTED_VERSIONS, "requested": version},
            http_status=400,
        )
    return version


def _complete(result):
    # resultType обязателен в 2026-07-28; старые клиенты лишнее поле игнорируют.
    return {"resultType": "complete", **result}


def _call_tool(user, params):
    name = params.get("name")
    tool = TOOLS_BY_NAME.get(name)
    if not tool:
        raise RpcError(INVALID_PARAMS, f"Неизвестный инструмент: {name}")
    args = params.get("arguments") or {}
    if not isinstance(args, dict):
        raise RpcError(INVALID_PARAMS, "arguments должен быть объектом")
    try:
        data = tool["handler"](user, args)
    except ToolError as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    return {
        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
        "structuredContent": data,
        "isError": False,
    }


def _capabilities():
    return {"tools": {"listChanged": False}}


def dispatch(message, user, headers):
    """Обрабатывает одно JSON-RPC сообщение.

    Возвращает (http_status, тело ответа или None для уведомлений).
    """
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return 400, error_body(None, INVALID_REQUEST, "Ожидается объект JSON-RPC 2.0")

    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}

    if not isinstance(method, str):
        # Клиент не должен присылать ответы на этот адрес.
        return 400, error_body(msg_id, INVALID_REQUEST, "Ожидается запрос или уведомление")

    header_method = headers.get("Mcp-Method")
    if header_method and header_method != method:
        return 400, error_body(msg_id, HEADER_MISMATCH, "Mcp-Method не совпадает с method")
    header_name = headers.get("Mcp-Name")
    if method == "tools/call" and header_name and isinstance(params, dict) and header_name != params.get("name"):
        return 400, error_body(msg_id, HEADER_MISMATCH, "Mcp-Name не совпадает с именем инструмента")

    if "id" not in message:
        return 202, None  # уведомления (initialized, cancelled и т. п.) просто принимаем

    try:
        if not isinstance(params, dict):
            raise RpcError(INVALID_PARAMS, "params должен быть объектом")

        if method == "initialize":
            requested = params.get("protocolVersion")
            version = requested if requested in LEGACY_VERSIONS else LATEST_LEGACY
            result = {
                "protocolVersion": version,
                "capabilities": _capabilities(),
                "serverInfo": SERVER_INFO,
                "instructions": INSTRUCTIONS,
            }
        else:
            _check_version(params, headers.get("MCP-Protocol-Version"))
            if method == "server/discover":
                result = _complete({
                    "supportedVersions": SUPPORTED_VERSIONS,
                    "ttlMs": 3600000,
                    "cacheScope": "public",
                    "capabilities": _capabilities(),
                    "serverInfo": SERVER_INFO,
                    "instructions": INSTRUCTIONS,
                })
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = _complete({"tools": public_tools(), "ttlMs": 3600000, "cacheScope": "public"})
            elif method == "tools/call":
                result = _complete(_call_tool(user, params))
            else:
                raise RpcError(METHOD_NOT_FOUND, f"Метод не поддерживается: {method}")
    except RpcError as exc:
        return exc.http_status, error_body(msg_id, exc.code, exc.message, exc.data)
    except Exception:  # noqa: BLE001 — клиенту не показываем детали
        db.session.rollback()
        log.exception("MCP: ошибка в %s", method)
        return 200, error_body(msg_id, INTERNAL_ERROR, "Внутренняя ошибка сервера")

    return 200, {"jsonrpc": "2.0", "id": msg_id, "result": result}
