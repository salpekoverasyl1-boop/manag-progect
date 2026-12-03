"""MCP: HTTP-адрес для ИИ-клиентов и страница управления токенами."""

import os
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app import csrf, db
from app.mcp_server.protocol import INVALID_REQUEST, PARSE_ERROR, dispatch, error_body
from app.mcp_server.tools import public_tools
from app.models import ApiToken

bp = Blueprint("mcp", __name__)

MAX_TOKENS = 10


# ---------- сам MCP-адрес ----------

def _origin_allowed():
    """Защита от DNS rebinding: браузерные запросы — только со своего сайта."""
    origin = request.headers.get("Origin")
    if not origin:
        return True  # MCP-клиенты (Claude Code, Desktop, claude.ai) Origin не шлют
    allowed = {o.strip().rstrip("/") for o in os.environ.get("MCP_ALLOWED_ORIGINS", "").split(",") if o.strip()}
    if origin.rstrip("/") in allowed:
        return True
    return urlsplit(origin).netloc == request.host


def _unauthorized(message):
    response = make_response(jsonify(error_body(None, INVALID_REQUEST, message)), 401)
    response.headers["WWW-Authenticate"] = 'Bearer realm="moi-dengi", error="invalid_token"'
    return response


def _touch(token):
    now = datetime.utcnow()
    if not token.last_used_at or now - token.last_used_at > timedelta(minutes=5):
        token.last_used_at = now
        db.session.commit()


def _handle(raw_token):
    if request.method != "POST":
        response = make_response("", 405)
        response.headers["Allow"] = "POST"
        return response

    if not _origin_allowed():
        return jsonify(error_body(None, INVALID_REQUEST, "Origin не разрешён")), 403

    token = ApiToken.find(raw_token)
    if not token:
        return _unauthorized("Нужен действующий токен доступа. Выпустите его на странице «Подключение ИИ».")

    message = request.get_json(silent=True)
    if message is None:
        return jsonify(error_body(None, PARSE_ERROR, "Тело запроса должно быть JSON")), 400
    if isinstance(message, list):
        # Пакетные запросы убраны из протокола с версии 2025-06-18.
        return jsonify(error_body(None, INVALID_REQUEST, "Пакетные запросы не поддерживаются")), 400

    _touch(token)
    status, body = dispatch(message, token.user, request.headers)
    if body is None:
        return "", status
    return jsonify(body), status


@bp.route("/mcp", methods=["GET", "POST", "DELETE"])
@csrf.exempt
def endpoint():
    """Токен в заголовке Authorization: Bearer mm_…"""
    auth = request.headers.get("Authorization", "")
    raw = auth[7:].strip() if auth.lower().startswith("bearer ") else None
    return _handle(raw)


@bp.route("/mcp/<raw_token>", methods=["GET", "POST", "DELETE"])
@csrf.exempt
def endpoint_with_token(raw_token):
    """Токен прямо в адресе — для клиентов, где нельзя задать заголовок (коннекторы claude.ai)."""
    return _handle(raw_token)


# ---------- страница «Подключение ИИ» ----------

def _render(new_token=None):
    tokens = (
        ApiToken.query.filter_by(user_id=current_user.id)
        .order_by(ApiToken.created_at.desc())
        .all()
    )
    return render_template(
        "mcp/index.html",
        title="Подключение ИИ",
        tokens=tokens,
        new_token=new_token,
        endpoint=url_for("mcp.endpoint", _external=True),
        tools=public_tools(),
        max_tokens=MAX_TOKENS,
    )


@bp.route("/ai")
@login_required
def settings():
    return _render()


@bp.route("/ai/tokens", methods=["POST"])
@login_required
def create_token():
    name = (request.form.get("name") or "").strip()[:64] or "Мой ИИ-помощник"
    if ApiToken.query.filter_by(user_id=current_user.id).count() >= MAX_TOKENS:
        flash(f"Можно держать не больше {MAX_TOKENS} токенов. Отзовите ненужные.", "error")
        return redirect(url_for("mcp.settings"))
    _, raw = ApiToken.issue(current_user, name)
    db.session.commit()
    # Показываем токен сразу в ответе: в базе хранится только хэш, второй раз его не увидеть.
    return _render(new_token=raw)


@bp.route("/ai/tokens/<int:token_id>/delete", methods=["POST"])
@login_required
def delete_token(token_id):
    token = ApiToken.query.filter_by(id=token_id, user_id=current_user.id).first()
    if not token:
        abort(404)
    db.session.delete(token)
    db.session.commit()
    flash(f"Токен «{token.name}» отозван. Клиенты с ним больше не подключатся.", "success")
    return redirect(url_for("mcp.settings"))
