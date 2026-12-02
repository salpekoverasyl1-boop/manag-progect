from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models import Account, Category, Recurring
from app.utils import apply_recurring, get_owned, parse_amount, parse_date, user_accounts, user_categories

bp = Blueprint("recurring", __name__)

PERIODS = {"weekly": "Раз в неделю", "monthly": "Раз в месяц"}


@bp.route("/")
@login_required
def index():
    items = Recurring.query.filter_by(user_id=current_user.id).order_by(Recurring.active.desc(), Recurring.next_date).all()
    return render_template(
        "recurring/index.html",
        title="Регулярные платежи",
        items=items,
        periods=PERIODS,
        categories=user_categories(current_user.id),
        accounts=user_accounts(current_user.id),
        today=date.today().isoformat(),
    )


@bp.route("/new", methods=["POST"])
@login_required
def create():
    f = request.form
    name = f.get("name", "").strip()
    kind = f.get("kind")
    amount = parse_amount(f.get("amount"))
    period = f.get("period")
    start = parse_date(f.get("next_date"), date.today())
    if not name or kind not in ("income", "expense") or period not in PERIODS:
        flash("Заполните название, тип и период.", "error")
        return redirect(url_for("recurring.index"))
    if amount is None:
        flash("Сумма должна быть числом больше нуля.", "error")
        return redirect(url_for("recurring.index"))
    cat_id = f.get("category_id", type=int)
    if cat_id:
        cat = get_owned(Category, cat_id)
        if cat.kind != kind:
            flash("Категория не подходит к типу платежа.", "error")
            return redirect(url_for("recurring.index"))
    acc_id = f.get("account_id", type=int)
    if acc_id:
        get_owned(Account, acc_id)
    db.session.add(Recurring(
        name=name[:64], kind=kind, amount=amount, period=period, next_date=start,
        category_id=cat_id or None, account_id=acc_id or None, user_id=current_user.id,
    ))
    db.session.commit()
    created = apply_recurring(current_user.id)
    msg = f"Шаблон «{name}» создан."
    if created:
        msg += f" Создано операций за прошедшие даты: {created}."
    flash(msg, "success")
    return redirect(url_for("recurring.index"))


@bp.route("/<int:rec_id>/toggle", methods=["POST"])
@login_required
def toggle(rec_id):
    rec = get_owned(Recurring, rec_id)
    rec.active = not rec.active
    if rec.active and rec.next_date < date.today():
        rec.next_date = date.today()  # не создаём платежи за время паузы
    db.session.commit()
    flash(f"«{rec.name}» {'возобновлён' if rec.active else 'на паузе'}.", "success")
    return redirect(url_for("recurring.index"))


@bp.route("/<int:rec_id>/delete", methods=["POST"])
@login_required
def delete(rec_id):
    rec = get_owned(Recurring, rec_id)
    db.session.delete(rec)
    db.session.commit()
    flash(f"Шаблон «{rec.name}» удалён. Созданные операции остались.", "success")
    return redirect(url_for("recurring.index"))
