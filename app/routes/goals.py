from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models import Goal
from app.utils import get_owned, parse_amount, parse_date, parse_number

bp = Blueprint("goals", __name__)


@bp.route("/")
@login_required
def index():
    goals = Goal.query.filter_by(user_id=current_user.id).order_by(Goal.id).all()
    return render_template("goals/index.html", title="Цели", goals=goals)


@bp.route("/new", methods=["POST"])
@login_required
def create():
    name = request.form.get("name", "").strip()
    target = parse_amount(request.form.get("target_amount"))
    if not name or target is None:
        flash("Укажите название и сумму цели.", "error")
    else:
        db.session.add(Goal(
            name=name[:64], target_amount=target,
            deadline=parse_date(request.form.get("deadline")), user_id=current_user.id,
        ))
        db.session.commit()
        flash(f"Цель «{name}» создана.", "success")
    return redirect(url_for("goals.index"))


@bp.route("/<int:goal_id>/contribute", methods=["POST"])
@login_required
def contribute(goal_id):
    goal = get_owned(Goal, goal_id)
    amount = parse_number(request.form.get("amount"))
    if not amount:
        flash("Введите сумму пополнения (для снятия — со знаком минус).", "error")
    else:
        goal.saved_amount = max(Decimal(0), Decimal(goal.saved_amount or 0) + amount)
        db.session.commit()
        if goal.saved_amount >= goal.target_amount:
            flash(f"🎉 Цель «{goal.name}» достигнута!", "success")
        else:
            flash(f"Цель «{goal.name}»: накоплено {goal.percent}%.", "success")
    return redirect(url_for("goals.index"))


@bp.route("/<int:goal_id>/delete", methods=["POST"])
@login_required
def delete(goal_id):
    goal = get_owned(Goal, goal_id)
    db.session.delete(goal)
    db.session.commit()
    flash(f"Цель «{goal.name}» удалена.", "success")
    return redirect(url_for("goals.index"))
