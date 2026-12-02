from flask import Blueprint, render_template
from flask_login import login_required

bp = Blueprint("operations", __name__)


@bp.route("/")
@login_required
def index():
    # Раздел будет реализован на следующих неделях
    return render_template("operations/index.html", title="Операции")
