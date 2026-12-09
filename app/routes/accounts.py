from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models import Account, Operation, Recurring, Transfer
from app.utils import get_owned, parse_amount, parse_date, parse_number, user_accounts

bp = Blueprint("accounts", __name__)

KINDS = {"cash": "Наличные", "card": "Карта", "bank": "Банковский счёт"}


def read_form(acc, form):
    name = form.get("name", "").strip()
    if not name:
        return "Введите название счёта."
    kind = form.get("kind")
    if kind not in KINDS:
        return "Выберите тип счёта."
    initial = parse_number(form.get("initial_balance"))
    if initial is None:
        return "Начальный остаток должен быть числом."
    acc.name, acc.kind, acc.initial_balance = name[:64], kind, initial
    return None


@bp.route("/")
@login_required
def index():
    accounts = user_accounts(current_user.id)
    balances = {a.id: a.balance() for a in accounts}
    transfers = (
        Transfer.query.filter_by(user_id=current_user.id)
        .order_by(Transfer.date.desc(), Transfer.id.desc())
        .limit(15)
        .all()
    )
    return render_template(
        "accounts/index.html",
        title="Счета",
        accounts=accounts,
        balances=balances,
        total=sum(balances.values()),
        transfers=transfers,
        kinds=KINDS,
        today=date.today().isoformat(),
    )


@bp.route("/new", methods=["POST"])
@login_required
def create():
    acc = Account(user_id=current_user.id)
    error = read_form(acc, request.form)
    if error:
        flash(error, "error")
    else:
        db.session.add(acc)
        db.session.commit()
        flash(f"Счёт «{acc.name}» создан.", "success")
    return redirect(url_for("accounts.index"))


@bp.route("/<int:acc_id>/edit", methods=["GET", "POST"])
@login_required
def edit(acc_id):
    acc = get_owned(Account, acc_id)
    if request.method == "POST":
        error = read_form(acc, request.form)
        if error:
            flash(error, "error")
            db.session.rollback()
        else:
            db.session.commit()
            flash("Счёт сохранён.", "success")
            return redirect(url_for("accounts.index"))
    return render_template("accounts/edit.html", title="Изменить счёт", acc=acc, kinds=KINDS)


@bp.route("/<int:acc_id>/delete", methods=["POST"])
@login_required
def delete(acc_id):
    acc = get_owned(Account, acc_id)
    if Transfer.query.filter(
        (Transfer.from_account_id == acc.id) | (Transfer.to_account_id == acc.id)
    ).first():
        flash("У счёта есть переводы. Сначала удалите их.", "error")
        return redirect(url_for("accounts.index"))
    Operation.query.filter_by(account_id=acc.id).update({"account_id": None})
    Recurring.query.filter_by(account_id=acc.id).update({"account_id": None})
    db.session.delete(acc)
    db.session.commit()
    flash(f"Счёт «{acc.name}» удалён. Операции сохранились без счёта.", "success")
    return redirect(url_for("accounts.index"))


@bp.route("/transfer", methods=["POST"])
@login_required
def transfer():
    src_id = request.form.get("from_account_id", type=int)
    dst_id = request.form.get("to_account_id", type=int)
    amount = parse_amount(request.form.get("amount"))
    when = parse_date(request.form.get("date"), date.today())
    if not src_id or not dst_id or src_id == dst_id:
        flash("Выберите два разных счёта.", "error")
    elif amount is None:
        flash("Сумма должна быть числом больше нуля.", "error")
    else:
        src, dst = get_owned(Account, src_id), get_owned(Account, dst_id)
        db.session.add(Transfer(
            amount=amount, date=when, comment=request.form.get("comment", "").strip()[:255],
            from_account_id=src.id, to_account_id=dst.id, user_id=current_user.id,
        ))
        db.session.commit()
        flash(f"Переведено {amount} со счёта «{src.name}» на «{dst.name}».", "success")
    return redirect(url_for("accounts.index"))


@bp.route("/transfer/<int:t_id>/delete", methods=["POST"])
@login_required
def delete_transfer(t_id):
    t = get_owned(Transfer, t_id)
    db.session.delete(t)
    db.session.commit()
    flash("Перевод отменён.", "success")
    return redirect(url_for("accounts.index"))
