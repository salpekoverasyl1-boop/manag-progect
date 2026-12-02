from flask import Blueprint, render_template
from flask_login import current_user, login_required

from app.models import Operation

bp = Blueprint("main", __name__)


@bp.route("/")
@login_required
def dashboard():
    operations = (
        Operation.query.filter_by(user_id=current_user.id)
        .order_by(Operation.date.desc())
        .limit(10)
        .all()
    )
    income = sum(op.amount for op in operations if op.kind == "income")
    expense = sum(op.amount for op in operations if op.kind == "expense")
    return render_template(
        "main/dashboard.html",
        operations=operations,
        income=income,
        expense=expense,
        balance=income - expense,
    )
