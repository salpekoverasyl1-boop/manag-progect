from flask import Blueprint, render_template
from flask_login import login_required

bp = Blueprint("categories", __name__)


@bp.route("/")
@login_required
def index():
    # Раздел будет реализован на следующих неделях
    return render_template("categories/index.html", title="Категории")
