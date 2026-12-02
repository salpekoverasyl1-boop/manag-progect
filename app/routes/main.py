from decimal import Decimal

from flask import Blueprint, render_template
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db
from app.models import Operation

bp = Blueprint("main", __name__)


def _total(kind):
    """Сумма всех операций пользователя данного типа (income / expense)."""
    total = (
        db.session.query(func.coalesce(func.sum(Operation.amount), 0))
        .filter(Operation.user_id == current_user.id, Operation.kind == kind)
        .scalar()
    )
    return Decimal(total)


@bp.route("/")
@login_required
def dashboard():
    # Список на главной — только последние 10 операций.
    operations = (
        Operation.query.filter_by(user_id=current_user.id)
        .order_by(Operation.date.desc(), Operation.id.desc())
        .limit(10)
        .all()
    )
    # Итоги считаются по всем операциям пользователя, а не только по показанным.
    income = _total("income")
    expense = _total("expense")
    return render_template(
        "main/dashboard.html",
        operations=operations,
        income=income,
        expense=expense,
        balance=income - expense,
    )
