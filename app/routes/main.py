import calendar
from datetime import date

from flask import Blueprint, render_template
from flask_login import current_user, login_required

from app.models import Goal, Operation
from app.routes.budget import budget_rows
from app.utils import (
    apply_recurring,
    by_category,
    current_month,
    month_bounds,
    month_title,
    percent_change,
    shift_month,
    totals,
    user_accounts,
    user_categories,
)

bp = Blueprint("main", __name__)


def month_forecast(expense, today, start, end):
    """Средний расход в день и прогноз расходов на конец месяца."""
    days_passed = (min(today, end) - start).days + 1
    days_total = (end - start).days + 1
    per_day = expense / days_passed if days_passed > 0 else 0
    return per_day, per_day * days_total


@bp.route("/")
@login_required
def dashboard():
    created = apply_recurring(current_user.id)
    today = date.today()
    month = current_month()
    start, end = month_bounds(month)
    income, expense = totals(current_user.id, start, end)
    prev_start, prev_end = month_bounds(shift_month(month, -1))
    # сравниваем с тем же числом дней прошлого месяца
    same_day = prev_start.replace(day=min(today.day, calendar.monthrange(prev_start.year, prev_start.month)[1]))
    prev_income, prev_expense = totals(current_user.id, prev_start, same_day)
    per_day, forecast = month_forecast(expense, today, start, end)

    accounts = user_accounts(current_user.id)
    balances = [(a, a.balance()) for a in accounts]
    expenses_by_cat = by_category(current_user.id, start, end, "expense")

    operations = (
        Operation.query.filter_by(user_id=current_user.id)
        .order_by(Operation.date.desc(), Operation.id.desc())
        .limit(10)
        .all()
    )
    alerts = [r for r in budget_rows(current_user.id, month) if r["status"] != "ok"]
    goals = Goal.query.filter_by(user_id=current_user.id).order_by(Goal.id).limit(3).all()

    return render_template(
        "main/dashboard.html",
        month_name=month_title(month),
        income=income,
        expense=expense,
        profit=income - expense,
        income_change=percent_change(income, prev_income),
        expense_change=percent_change(expense, prev_expense),
        per_day=per_day,
        forecast=forecast,
        balances=balances,
        total_balance=sum(b for _, b in balances),
        pie_labels=[c.label if c else "Без категории" for c, _ in expenses_by_cat],
        pie_values=[float(v) for _, v in expenses_by_cat],
        pie_colors=[c.color if c else "#b0b8c4" for c, _ in expenses_by_cat],
        operations=operations,
        alerts=alerts,
        goals=goals,
        recurring_created=created,
        categories=user_categories(current_user.id),
        accounts=accounts,
        today=today.isoformat(),
    )
