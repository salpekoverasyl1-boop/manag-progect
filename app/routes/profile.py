import json
from datetime import date

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, logout_user

from app import db
from app.models import CURRENCIES, Account, Budget, Category, Goal, Operation, Recurring, Transfer, User

bp = Blueprint("profile", __name__)

USER_MODELS = [Transfer, Recurring, Budget, Operation, Goal, Account, Category]


@bp.route("/")
@login_required
def index():
    return render_template(
        "profile/index.html",
        title="Профиль",
        currencies=CURRENCIES,
        ops_count=Operation.query.filter_by(user_id=current_user.id).count(),
    )


@bp.route("/password", methods=["POST"])
@login_required
def password():
    f = request.form
    if not current_user.check_password(f.get("old_password", "")):
        flash("Текущий пароль указан неверно.", "error")
    elif len(f.get("new_password", "")) < 6:
        flash("Новый пароль должен быть не короче 6 символов.", "error")
    elif f.get("new_password") != f.get("new_password2"):
        flash("Новые пароли не совпадают.", "error")
    else:
        current_user.set_password(f["new_password"])
        db.session.commit()
        flash("Пароль изменён.", "success")
    return redirect(url_for("profile.index"))


@bp.route("/email", methods=["POST"])
@login_required
def email():
    new = request.form.get("email", "").strip().lower()
    if not current_user.check_password(request.form.get("password", "")):
        flash("Пароль указан неверно.", "error")
    elif "@" not in new or "." not in new.split("@")[-1]:
        flash("Введите корректную почту.", "error")
    elif User.query.filter(User.email == new, User.id != current_user.id).first():
        flash("Эта почта уже занята.", "error")
    else:
        current_user.email = new
        db.session.commit()
        flash("Почта изменена.", "success")
    return redirect(url_for("profile.index"))


@bp.route("/currency", methods=["POST"])
@login_required
def currency():
    cur = request.form.get("currency")
    if cur in CURRENCIES:
        current_user.currency = cur
        db.session.commit()
        flash(f"Валюта изменена на {cur}.", "success")
    return redirect(url_for("profile.index"))


def _row(obj):
    out = {}
    for col in obj.__table__.columns:
        val = getattr(obj, col.name)
        out[col.name] = val.isoformat() if hasattr(val, "isoformat") else str(val) if val is not None and not isinstance(val, (int, str, bool)) else val
    return out


@bp.route("/backup.json")
@login_required
def backup():
    data = {
        "exported_at": date.today().isoformat(),
        "user": {"username": current_user.username, "email": current_user.email, "currency": current_user.cur},
    }
    for model in reversed(USER_MODELS):
        data[model.__tablename__] = [_row(o) for o in model.query.filter_by(user_id=current_user.id).all()]
    filename = f"backup_{current_user.username}_{date.today().isoformat()}.json"
    return Response(
        json.dumps(data, ensure_ascii=False, indent=2),
        mimetype="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@bp.route("/clear", methods=["POST"])
@login_required
def clear():
    if request.form.get("confirm", "").strip().upper() != "УДАЛИТЬ":
        flash("Чтобы удалить данные, введите слово УДАЛИТЬ.", "error")
        return redirect(url_for("profile.index"))
    for model in USER_MODELS:
        model.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    if request.form.get("delete_account"):
        user = db.session.get(User, current_user.id)
        logout_user()
        db.session.delete(user)
        db.session.commit()
        flash("Аккаунт удалён.", "success")
        return redirect(url_for("auth.login"))
    from app.utils import seed_user

    seed_user(current_user)
    flash("Все данные удалены. Стандартные категории и счета созданы заново.", "success")
    return redirect(url_for("main.dashboard"))
