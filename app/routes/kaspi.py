"""Загрузка выписки Kaspi: файл -> операции, разбор категорий, отмена."""

import uuid
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from app import db
from app.kaspi import TYPE_LABELS, StatementError, guess_category, parse_statement, row_keys
from app.models import Account, Category, Operation
from app.utils import user_accounts, user_categories

bp = Blueprint("kaspi", __name__)

MAX_FILE_BYTES = 4 * 1024 * 1024  # Vercel не принимает запросы больше 4,5 МБ


def remembered_categories():
    """{(тип, контрагент): category_id} по прошлым операциям; последняя побеждает."""
    rows = (
        Operation.query.filter(
            Operation.user_id == current_user.id,
            Operation.category_id.isnot(None),
            Operation.counterparty != "",
        )
        .order_by(Operation.id)
        .with_entities(Operation.kind, Operation.counterparty, Operation.category_id)
    )
    return {(kind, party.lower()): cid for kind, party, cid in rows}


def resolve_account(raw):
    """Возвращает (счёт, создан ли он сейчас). Чужой или неизвестный счёт — 404."""
    if raw == "new":
        account = Account(name="Kaspi", kind="card", initial_balance=0, user_id=current_user.id)
        db.session.add(account)
        db.session.flush()
        return account, True
    if raw.isdigit():
        account = db.session.get(Account, int(raw))
        if account and account.user_id == current_user.id:
            return account, False
    abort(404)


@bp.route("/", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        file = request.files.get("file")
        data = file.read(MAX_FILE_BYTES + 1) if file and file.filename else b""
        try:
            if not data:
                raise StatementError("Выберите файл выписки.")
            if len(data) > MAX_FILE_BYTES:
                raise StatementError("Файл больше 4 МБ. Выберите период покороче.")
            statement = parse_statement(data)
        except StatementError as error:
            flash(str(error), "error")
            return redirect(url_for("kaspi.upload"))
        return save_statement(statement)
    accounts = user_accounts(current_user.id)
    kaspi_account = next((a for a in accounts if "kaspi" in a.name.lower() or "каспи" in a.name.lower()), None)
    return render_template("kaspi/upload.html", accounts=accounts, kaspi_account=kaspi_account)


def save_statement(statement):
    skip_own = bool(request.form.get("skip_own"))
    keys = row_keys(statement)
    dates = [r.date for r in statement.rows]
    known = {
        key for (key,) in Operation.query.filter(
            Operation.user_id == current_user.id,
            Operation.import_key.isnot(None),
        ).with_entities(Operation.import_key)
    }
    fresh, duplicates, own = [], 0, 0
    for row, key in zip(statement.rows, keys):
        if skip_own and row.is_own_transfer:
            own += 1
        elif key in known:
            duplicates += 1
        else:
            fresh.append((row, key))
    if not fresh:
        flash("Новых операций нет: эта выписка уже загружена." if duplicates
              else "В выписке только переводы между своими счетами, добавлять нечего.", "error")
        return redirect(url_for("kaspi.upload"))

    account, created = resolve_account(request.form.get("account_id", ""))
    remembered = remembered_categories()
    by_name = {(c.kind, c.name.lower()): c.id for c in user_categories(current_user.id)}
    batch = uuid.uuid4().hex
    net = Decimal(0)
    for row, key in fresh:
        party = row.party[:120]
        category_id = remembered.get((row.kind, party.lower())) if party else None
        if category_id is None:
            category_id = by_name.get((row.kind, (guess_category(row) or "").lower()))
        db.session.add(Operation(
            kind=row.kind, amount=row.amount, date=row.date,
            category_id=category_id, account_id=account.id, counterparty=party,
            comment=(row.note or f"Kaspi: {TYPE_LABELS.get(row.op_type, 'операция')}")[:255],
            user_id=current_user.id, import_batch=batch, import_key=key,
        ))
        net += row.amount if row.kind == "income" else -row.amount
    if created and statement.closing is not None and not statement.mismatch:
        # Новый счёт сразу показывает тот же остаток, что и выписка
        account.initial_balance = statement.closing - net
    db.session.commit()
    session["kaspi_import"] = {
        "batch": batch, "duplicates": duplicates, "own": own,
        "mismatch": str(statement.mismatch) if statement.mismatch else "",
        "date_from": min(dates).strftime("%d.%m.%Y"), "date_to": max(dates).strftime("%d.%m.%Y"),
    }
    return redirect(url_for("kaspi.result", batch=batch))


def batch_query(batch):
    return Operation.query.filter_by(user_id=current_user.id, import_batch=batch)


@bp.route("/<batch>", methods=["GET", "POST"])
@login_required
def result(batch):
    """Итог загрузки и быстрый разбор операций без категории."""
    ops = batch_query(batch).all()
    if not ops:
        abort(404)
    groups = {}
    for op in ops:
        if op.category_id is None:
            groups.setdefault((op.kind, op.counterparty or ""), []).append(op)
    categories = user_categories(current_user.id)

    if request.method == "POST":
        kinds = {c.id: c.kind for c in categories}
        updated = 0
        fields = zip(request.form.getlist("kind"), request.form.getlist("party"), request.form.getlist("category_id"))
        for kind, party, raw in fields:
            if raw.isdigit() and kinds.get(int(raw)) == kind:
                for op in groups.get((kind, party), []):
                    op.category_id = int(raw)
                    updated += 1
        db.session.commit()
        flash(f"Категория указана для операций: {updated}." if updated else "Выберите хотя бы одну категорию.",
              "success" if updated else "error")
        return redirect(url_for("kaspi.result", batch=batch))

    info = session.get("kaspi_import") or {}
    pending = [
        {"kind": kind, "party": party, "count": len(items), "total": sum(o.amount for o in items)}
        for (kind, party), items in groups.items()
    ]
    pending.sort(key=lambda g: g["total"], reverse=True)
    return render_template(
        "kaspi/result.html",
        batch=batch,
        info=info if info.get("batch") == batch else {},
        count=len(ops),
        income=sum((o.amount for o in ops if o.kind == "income"), Decimal(0)),
        expense=sum((o.amount for o in ops if o.kind == "expense"), Decimal(0)),
        pending=pending,
        categories=categories,
    )


@bp.route("/<batch>/undo", methods=["POST"])
@login_required
def undo(batch):
    count = batch_query(batch).delete(synchronize_session=False)
    db.session.commit()
    if not count:
        abort(404)
    flash(f"Загрузка отменена, удалено операций: {count}.", "success")
    return redirect(url_for("operations.index"))
