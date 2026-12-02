import calendar as cal
from collections import defaultdict
from datetime import date
from decimal import Decimal

from flask import Blueprint, render_template, request
from flask_login import current_user, login_required

from app import db
from app.models import Operation
from app.utils import (
    MONTHS_RU,
    by_category,
    current_month,
    month_bounds,
    month_title,
    parse_date,
    parse_month,
    shift_month,
    totals,
)

bp = Blueprint("reports", __name__)


def monthly_series(user_id, year):
    """Доходы и расходы по месяцам года: [(месяц, доход, расход)]."""
    rows = (
        db.session.query(Operation.date, Operation.kind, Operation.amount)
        .filter(
            Operation.user_id == user_id,
            Operation.date >= date(year, 1, 1),
            Operation.date <= date(year, 12, 31),
        )
        .all()
    )
    inc, exp = defaultdict(Decimal), defaultdict(Decimal)
    for d, kind, amount in rows:
        (inc if kind == "income" else exp)[d.month] += Decimal(amount)
    return [(m, inc[m], exp[m]) for m in range(1, 13)]


def last_12_months(user_id):
    labels, incomes, expenses = [], [], []
    month = shift_month(current_month(), -11)
    for _ in range(12):
        start, end = month_bounds(month)
        i, e = totals(user_id, start, end)
        y, m = parse_month(month)
        labels.append(f"{MONTHS_RU[m - 1][:3]} {str(y)[2:]}")
        incomes.append(float(i))
        expenses.append(float(e))
        month = shift_month(month, 1)
    return labels, incomes, expenses


@bp.route("/")
@login_required
def index():
    today = date.today()
    preset = request.args.get("preset", "")
    if preset == "last_month":
        start, end = month_bounds(shift_month(current_month(), -1))
    elif preset == "year":
        start, end = date(today.year, 1, 1), date(today.year, 12, 31)
    elif preset == "quarter":
        q_start = (today.month - 1) // 3 * 3 + 1
        start = date(today.year, q_start, 1)
        end = month_bounds(f"{today.year}-{q_start + 2:02d}")[1]
    else:
        start, end = month_bounds(current_month())
    start = parse_date(request.args.get("date_from"), start)
    end = parse_date(request.args.get("date_to"), end)
    if start > end:
        start, end = end, start

    income, expense = totals(current_user.id, start, end)
    exp_cats = by_category(current_user.id, start, end, "expense")
    inc_cats = by_category(current_user.id, start, end, "income")
    days = (min(end, today) - start).days + 1 if start <= today else 0
    labels, incomes, expenses = last_12_months(current_user.id)

    return render_template(
        "reports/index.html",
        title="Отчёты",
        start=start,
        end=end,
        preset=preset,
        income=income,
        expense=expense,
        profit=income - expense,
        margin=round(float((income - expense) * 100 / income), 1) if income else None,
        per_day=(expense / days) if days > 0 else Decimal(0),
        exp_cats=exp_cats,
        inc_cats=inc_cats,
        top5=exp_cats[:5],
        bar_labels=labels,
        bar_income=incomes,
        bar_expense=expenses,
        count=Operation.query.filter(
            Operation.user_id == current_user.id, Operation.date >= start, Operation.date <= end
        ).count(),
    )


@bp.route("/year")
@login_required
def year():
    y = request.args.get("year", date.today().year, type=int)
    series = monthly_series(current_user.id, y)
    total_inc = sum(i for _, i, _ in series)
    total_exp = sum(e for _, _, e in series)
    return render_template(
        "reports/year.html",
        title=f"Итоги {y} года",
        year=y,
        series=series,
        bounds={m: month_bounds(f"{y:04d}-{m:02d}") for m in range(1, 13)},
        months=MONTHS_RU,
        total_inc=total_inc,
        total_exp=total_exp,
    )


@bp.route("/calendar")
@login_required
def calendar():
    y, m = parse_month(request.args.get("month") or current_month())
    month = f"{y:04d}-{m:02d}"
    start, end = month_bounds(month)
    daily = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for d, kind, amount in db.session.query(Operation.date, Operation.kind, Operation.amount).filter(
        Operation.user_id == current_user.id, Operation.date >= start, Operation.date <= end
    ):
        daily[d.day][0 if kind == "income" else 1] += Decimal(amount)
    weeks = cal.Calendar(firstweekday=0).monthdayscalendar(y, m)
    return render_template(
        "reports/calendar.html",
        title="Календарь",
        month=month,
        month_name=month_title(month),
        prev_month=shift_month(month, -1),
        next_month=shift_month(month, 1),
        weeks=weeks,
        daily=daily,
        today=date.today(),
        year=y,
        mon=m,
    )
