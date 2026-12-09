from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db
from app.models import Budget, Category, Operation, Recurring
from app.utils import DEFAULT_CATEGORIES, add_default_categories, get_owned, user_categories

bp = Blueprint("categories", __name__)


def read_form(cat, form):
    name = form.get("name", "").strip()
    if not name:
        return "Введите название категории."
    kind = form.get("kind", cat.kind or "expense")
    if kind not in ("income", "expense"):
        return "Неверный тип категории."
    duplicate = Category.query.filter(
        Category.user_id == current_user.id,
        func.lower(Category.name) == name.lower(),
        Category.kind == kind,
        Category.id != (cat.id or 0),
    ).first()
    if duplicate:
        return "Категория с таким названием уже есть."
    color = form.get("color", "#6b7a8f")
    cat.name = name[:64]
    cat.kind = kind
    cat.color = color if len(color) == 7 and color.startswith("#") else "#6b7a8f"
    cat.icon = form.get("icon", "").strip()[:8]
    return None


@bp.route("/")
@login_required
def index():
    stats = dict(
        (cid, (cnt, total))
        for cid, cnt, total in db.session.query(
            Operation.category_id, func.count(Operation.id), func.coalesce(func.sum(Operation.amount), 0)
        )
        .filter(Operation.user_id == current_user.id)
        .group_by(Operation.category_id)
        .all()
    )
    cats = user_categories(current_user.id)
    return render_template(
        "categories/index.html",
        title="Категории",
        income_cats=[c for c in cats if c.kind == "income"],
        expense_cats=[c for c in cats if c.kind == "expense"],
        stats=stats,
        categories=cats,
        defaults_count=len(DEFAULT_CATEGORIES),
    )


@bp.route("/new", methods=["POST"])
@login_required
def create():
    cat = Category(user_id=current_user.id)
    error = read_form(cat, request.form)
    if error:
        flash(error, "error")
    else:
        db.session.add(cat)
        db.session.commit()
        flash(f"Категория «{cat.name}» создана.", "success")
    return redirect(url_for("categories.index"))


@bp.route("/defaults", methods=["POST"])
@login_required
def add_defaults():
    added = add_default_categories(current_user.id)
    if added:
        flash(f"Добавлено стандартных категорий: {added}.", "success")
    else:
        flash("Все стандартные категории уже есть.", "success")
    return redirect(url_for("categories.index"))


@bp.route("/<int:cat_id>/edit", methods=["GET", "POST"])
@login_required
def edit(cat_id):
    cat = get_owned(Category, cat_id)
    if request.method == "POST":
        form = request.form.copy()
        form["kind"] = cat.kind  # тип не меняем, чтобы не испортить операции
        error = read_form(cat, form)
        if error:
            flash(error, "error")
            db.session.rollback()
        else:
            db.session.commit()
            flash("Категория сохранена.", "success")
            return redirect(url_for("categories.index"))
    return render_template("categories/edit.html", title="Изменить категорию", cat=cat)


@bp.route("/<int:cat_id>/delete", methods=["POST"])
@login_required
def delete(cat_id):
    cat = get_owned(Category, cat_id)
    Operation.query.filter_by(category_id=cat.id).update({"category_id": None})
    Recurring.query.filter_by(category_id=cat.id).update({"category_id": None})
    Budget.query.filter_by(category_id=cat.id).delete()
    db.session.delete(cat)
    db.session.commit()
    flash(f"Категория «{cat.name}» удалена. Её операции остались без категории.", "success")
    return redirect(url_for("categories.index"))


@bp.route("/merge", methods=["POST"])
@login_required
def merge():
    src_id = request.form.get("source", type=int)
    dst_id = request.form.get("target", type=int)
    if not src_id or not dst_id or src_id == dst_id:
        flash("Выберите две разные категории.", "error")
        return redirect(url_for("categories.index"))
    src, dst = get_owned(Category, src_id), get_owned(Category, dst_id)
    if src.kind != dst.kind:
        flash("Объединять можно только категории одного типа.", "error")
        return redirect(url_for("categories.index"))
    moved = Operation.query.filter_by(category_id=src.id).update({"category_id": dst.id})
    Recurring.query.filter_by(category_id=src.id).update({"category_id": dst.id})
    Budget.query.filter_by(category_id=src.id).delete()
    db.session.delete(src)
    db.session.commit()
    flash(f"«{src.name}» объединена с «{dst.name}». Перенесено операций: {moved}.", "success")
    return redirect(url_for("categories.index"))
