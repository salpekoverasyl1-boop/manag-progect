from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db
from app.models import Budget, Category, Operation
from app.utils import (
    current_month,
    get_owned,
    month_bounds,
    month_title,
    parse_amount,
    parse_month,
    shift_month,
    user_categories,
)

bp = Blueprint("budget", __name__)

WARN_PERCENT = 80


def budget_rows(user_id, month):
    """Строки бюджета на месяц: лимит, потрачено, процент и статус."""
    start, end = month_bounds(month)
    spent_by_cat = dict(
        db.session.query(Operation.category_id, func.sum(Operation.amount))
        .filter(
            Operation.user_id == user_id,
            Operation.kind == "expense",
            Operation.date >= start,
            Operation.date <= end,
        )
        .group_by(Operation.category_id)
        .all()
    )
    total_spent = sum((Decimal(str(v)) for v in spent_by_cat.values()), Decimal(0))
    rows = []
    budgets = Budget.query.filter_by(user_id=user_id, month=month).all()
    budgets.sort(key=lambda b: (b.category_id is not None, b.category.name if b.category else ""))
    for b in budgets:
        spent = total_spent if b.category_id is None else Decimal(str(spent_by_cat.get(b.category_id, 0)))
        limit = Decimal(b.limit_amount)
        percent = int(spent * 100 / limit) if limit else 0
        status = "over" if spent > limit else "warn" if percent >= WARN_PERCENT else "ok"
        rows.append(dict(budget=b, spent=spent, limit=limit, left=limit - spent, percent=percent, status=status))
    return rows


@bp.route("/")
@login_required
def index():
    y, m = parse_month(request.args.get("month") or current_month())
    month = f"{y:04d}-{m:02d}"
    rows = budget_rows(current_user.id, month)
    return render_template(
        "budget/index.html",
        title="Бюджет",
        month=month,
        month_name=month_title(month),
        prev_month=shift_month(month, -1),
        prev_month_name=month_title(shift_month(month, -1)),
        next_month=shift_month(month, 1),
        rows=rows,
        categories=user_categories(current_user.id, "expense"),
    )


@bp.route("/save", methods=["POST"])
@login_required
def save():
    month = request.form.get("month") or current_month()
    y, m = parse_month(month)
    month = f"{y:04d}-{m:02d}"
    limit = parse_amount(request.form.get("limit_amount"))
    category_id = request.form.get("category_id", type=int)
    if limit is None:
        flash("Лимит должен быть числом больше нуля.", "error")
        return redirect(url_for("budget.index", month=month))
    if category_id:
        cat = get_owned(Category, category_id)
        if cat.kind != "expense":
            flash("Лимит ставится только на категории расходов.", "error")
            return redirect(url_for("budget.index", month=month))
    budget = Budget.query.filter_by(
        user_id=current_user.id, month=month, category_id=category_id or None
    ).first()
    if budget:
        budget.limit_amount = limit
        flash("Лимит обновлён.", "success")
    else:
        db.session.add(Budget(user_id=current_user.id, month=month, category_id=category_id or None, limit_amount=limit))
        flash("Лимит добавлен.", "success")
    db.session.commit()
    return redirect(url_for("budget.index", month=month))


@bp.route("/<int:budget_id>/delete", methods=["POST"])
@login_required
def delete(budget_id):
    budget = get_owned(Budget, budget_id)
    month = budget.month
    db.session.delete(budget)
    db.session.commit()
    flash("Лимит удалён.", "success")
    return redirect(url_for("budget.index", month=month))


@bp.route("/copy", methods=["POST"])
@login_required
def copy_previous():
    month = request.form.get("month") or current_month()
    prev = shift_month(month, -1)
    existing = {b.category_id for b in Budget.query.filter_by(user_id=current_user.id, month=month)}
    copied = 0
    for b in Budget.query.filter_by(user_id=current_user.id, month=prev).all():
        if b.category_id not in existing:
            db.session.add(Budget(user_id=current_user.id, month=month, category_id=b.category_id, limit_amount=b.limit_amount))
            copied += 1
    db.session.commit()
    flash(f"Скопировано лимитов с прошлого месяца: {copied}." if copied else "В прошлом месяце нет новых лимитов для копирования.", "success" if copied else "error")
    return redirect(url_for("budget.index", month=month))
