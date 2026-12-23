import csv
import io
from datetime import date

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.models import Account, Category, Operation
from app.utils import (
    get_owned,
    has_extra_decimals,
    parse_amount,
    parse_date,
    user_accounts,
    user_categories,
)

bp = Blueprint("operations", __name__)

PER_PAGE = 20
SORTS = {
    "date_desc": (Operation.date.desc(), Operation.id.desc()),
    "date_asc": (Operation.date.asc(), Operation.id.asc()),
    "amount_desc": (Operation.amount.desc(),),
    "amount_asc": (Operation.amount.asc(),),
}
FILTER_KEYS = ["kind", "category", "account", "date_from", "date_to", "q", "min", "max", "sort", "batch"]


def filtered_query(args):
    """Операции пользователя с учётом фильтров из строки запроса."""
    q = Operation.query.filter(Operation.user_id == current_user.id)
    if args.get("kind") in ("income", "expense"):
        q = q.filter(Operation.kind == args["kind"])
    if args.get("category") == "none":
        q = q.filter(Operation.category_id.is_(None))
    elif args.get("category", "").isdigit():
        q = q.filter(Operation.category_id == int(args["category"]))
    if args.get("account", "").isdigit():
        q = q.filter(Operation.account_id == int(args["account"]))
    if d := parse_date(args.get("date_from")):
        q = q.filter(Operation.date >= d)
    if d := parse_date(args.get("date_to")):
        q = q.filter(Operation.date <= d)
    if batch := args.get("batch"):
        q = q.filter(Operation.import_batch == batch)
    if text := args.get("q", "").strip():
        like = f"%{text}%"
        q = q.filter(or_(Operation.comment.ilike(like), Operation.counterparty.ilike(like)))
    if (v := parse_amount(args.get("min"))) is not None:
        q = q.filter(Operation.amount >= v)
    if (v := parse_amount(args.get("max"))) is not None:
        q = q.filter(Operation.amount <= v)
    return q.order_by(*SORTS.get(args.get("sort"), SORTS["date_desc"]))


def fill_operation(op, form):
    """Заполняет операцию из формы. Возвращает текст ошибки или None."""
    kind = form.get("kind")
    if kind not in ("income", "expense"):
        return "Выберите тип операции."
    amount = parse_amount(form.get("amount"))
    if amount is None:
        return "Сумма должна быть числом больше нуля и меньше 10 миллиардов."
    if has_extra_decimals(form.get("amount")):
        return "В сумме может быть не больше двух знаков после запятой."
    op_date = parse_date(form.get("date"))
    if op_date is None:
        return "Укажите дату."
    category_id = form.get("category_id", type=int)
    if category_id:
        cat = db.session.get(Category, category_id)
        if not cat or cat.user_id != current_user.id:
            return "Категория не найдена."
        if cat.kind != kind:
            return "Категория не подходит к типу операции."
    account_id = form.get("account_id", type=int)
    if account_id:
        acc = db.session.get(Account, account_id)
        if not acc or acc.user_id != current_user.id:
            return "Счёт не найден."
    op.kind, op.amount, op.date = kind, amount, op_date
    op.category_id = category_id or None
    op.account_id = account_id or None
    op.comment = form.get("comment", "").strip()[:255]
    op.counterparty = form.get("counterparty", "").strip()[:120]
    return None


def form_context(op, title):
    # После ошибки показываем то, что человек уже ввёл, а не пустую форму
    values = request.form if request.method == "POST" else {
        "kind": op.kind,
        "amount": op.amount or "",
        "date": op.date.isoformat() if op.date else "",
        "category_id": op.category_id or "",
        "account_id": op.account_id or "",
        "counterparty": op.counterparty or "",
        "comment": op.comment or "",
    }
    return dict(
        values=values,
        title=title,
        categories=user_categories(current_user.id),
        accounts=user_accounts(current_user.id),
    )


@bp.route("/")
@login_required
def index():
    query = filtered_query(request.args)
    page = query.paginate(page=request.args.get("page", 1, type=int), per_page=PER_PAGE, error_out=False)
    all_ops = query.order_by(None).with_entities(Operation.kind, Operation.amount).all()
    income = sum((a for k, a in all_ops if k == "income"), 0)
    expense = sum((a for k, a in all_ops if k == "expense"), 0)
    args = {k: request.args.get(k, "") for k in FILTER_KEYS}
    return render_template(
        "operations/index.html",
        title="Операции",
        page=page,
        args=args,
        income=income,
        expense=expense,
        categories=user_categories(current_user.id),
        accounts=user_accounts(current_user.id),
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    op = Operation(user_id=current_user.id, kind=request.args.get("kind", "expense"), date=date.today())
    if request.method == "POST":
        error = fill_operation(op, request.form)
        if error:
            flash(error, "error")
        else:
            db.session.add(op)
            db.session.commit()
            flash("Операция добавлена.", "success")
            return redirect(request.form.get("next") or url_for("operations.index"))
    return render_template("operations/form.html", **form_context(op, "Новая операция"))


@bp.route("/<int:op_id>/edit", methods=["GET", "POST"])
@login_required
def edit(op_id):
    op = get_owned(Operation, op_id)
    if request.method == "POST":
        error = fill_operation(op, request.form)
        if error:
            flash(error, "error")
            db.session.rollback()
        else:
            db.session.commit()
            flash("Операция сохранена.", "success")
            return redirect(url_for("operations.index"))
    return render_template("operations/form.html", **form_context(op, "Изменить операцию"))


@bp.route("/<int:op_id>/delete", methods=["POST"])
@login_required
def delete(op_id):
    op = get_owned(Operation, op_id)
    db.session.delete(op)
    db.session.commit()
    flash("Операция удалена.", "success")
    return redirect(request.referrer or url_for("operations.index"))


@bp.route("/<int:op_id>/duplicate", methods=["POST"])
@login_required
def duplicate(op_id):
    src = get_owned(Operation, op_id)
    copy = Operation(
        kind=src.kind,
        amount=src.amount,
        date=date.today(),
        comment=src.comment,
        counterparty=src.counterparty,
        category_id=src.category_id,
        account_id=src.account_id,
        user_id=current_user.id,
    )
    db.session.add(copy)
    db.session.commit()
    flash("Создана копия операции на сегодня. Проверьте и сохраните.", "success")
    return redirect(url_for("operations.edit", op_id=copy.id))


@bp.route("/bulk-delete", methods=["POST"])
@login_required
def bulk_delete():
    ids = [int(i) for i in request.form.getlist("ids") if i.isdigit()]
    if not ids:
        flash("Не выбрано ни одной операции.", "error")
    else:
        count = Operation.query.filter(
            Operation.user_id == current_user.id, Operation.id.in_(ids)
        ).delete(synchronize_session=False)
        db.session.commit()
        flash(f"Удалено операций: {count}.", "success")
    return redirect(request.referrer or url_for("operations.index"))


CSV_HEADER = ["Дата", "Тип", "Сумма", "Категория", "Счёт", "Контрагент", "Комментарий"]


@bp.route("/export.csv")
@login_required
def export_csv():
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(CSV_HEADER)
    for op in filtered_query(request.args).all():
        writer.writerow([
            op.date.isoformat(),
            "доход" if op.kind == "income" else "расход",
            f"{op.amount:.2f}".replace(".", ","),
            op.category.name if op.category else "",
            op.account.name if op.account else "",
            op.counterparty or "",
            op.comment or "",
        ])
    # BOM, чтобы Excel правильно открыл кириллицу
    data = "﻿" + buf.getvalue()
    filename = f"operations_{date.today().isoformat()}.csv"
    return Response(
        data,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@bp.route("/import", methods=["GET", "POST"])
@login_required
def import_csv():
    if request.method == "POST":
        file = request.files.get("file")
        if not file or not file.filename:
            flash("Выберите CSV-файл.", "error")
            return redirect(url_for("operations.import_csv"))
        raw = file.read().decode("utf-8-sig", errors="replace")
        delimiter = ";" if raw.count(";") >= raw.count(",") else ","
        reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
        cats = {(c.name.lower(), c.kind): c for c in user_categories(current_user.id)}
        accs = {a.name.lower(): a for a in user_accounts(current_user.id)}
        added, skipped = 0, 0
        for i, row in enumerate(reader):
            if i == 0 and row and row[0].strip().lower() in ("дата", "date"):
                continue
            row = (row + [""] * 7)[:7]
            d = parse_date(row[0].strip())
            kind_raw = row[1].strip().lower()
            kind = "income" if kind_raw in ("доход", "income", "+") else "expense" if kind_raw in ("расход", "expense", "-", "−") else None
            amount = parse_amount(row[2])
            if not d or not kind or amount is None:
                skipped += 1
                continue
            cat = None
            if name := row[3].strip():
                cat = cats.get((name.lower(), kind))
                if cat is None:
                    cat = Category(name=name[:64], kind=kind, user_id=current_user.id)
                    db.session.add(cat)
                    db.session.flush()
                    cats[(name.lower(), kind)] = cat
            acc = accs.get(row[4].strip().lower()) if row[4].strip() else None
            db.session.add(Operation(
                kind=kind, amount=amount, date=d,
                category_id=cat.id if cat else None,
                account_id=acc.id if acc else None,
                counterparty=row[5].strip()[:120], comment=row[6].strip()[:255],
                user_id=current_user.id,
            ))
            added += 1
        db.session.commit()
        flash(f"Импортировано операций: {added}. Пропущено строк: {skipped}.", "success" if added else "error")
        return redirect(url_for("operations.index"))
    return render_template("operations/import.html", title="Импорт операций", header=CSV_HEADER)
