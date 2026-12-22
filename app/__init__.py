import os

from flask import Flask
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect

from config import BASE_DIR, Config

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()

login_manager.login_view = "auth.login"
login_manager.login_message = "Войдите, чтобы открыть эту страницу."


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        # Внешняя база (например, Postgres на Vercel). Указываем SQLAlchemy
        # драйвер psycopg 3, иначе он будет искать psycopg2.
        for prefix in ("postgres://", "postgresql://"):
            if database_url.startswith(prefix):
                database_url = "postgresql+psycopg://" + database_url[len(prefix):]
        app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    elif os.environ.get("VERCEL"):
        # На Vercel файловая система только для чтения, писать можно лишь в /tmp.
        # Такая база временная: данные пропадают при перезапуске функции.
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:////tmp/expense_management.db"
    else:
        (BASE_DIR / "instance").mkdir(exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from app.routes.accounts import bp as accounts_bp
    from app.routes.auth import bp as auth_bp
    from app.routes.budget import bp as budget_bp
    from app.routes.categories import bp as categories_bp
    from app.routes.goals import bp as goals_bp
    from app.routes.kaspi import bp as kaspi_bp
    from app.routes.main import bp as main_bp
    from app.routes.operations import bp as operations_bp
    from app.routes.profile import bp as profile_bp
    from app.routes.recurring import bp as recurring_bp
    from app.routes.reports import bp as reports_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(operations_bp, url_prefix="/operations")
    app.register_blueprint(kaspi_bp, url_prefix="/operations/kaspi")
    app.register_blueprint(categories_bp, url_prefix="/categories")
    app.register_blueprint(budget_bp, url_prefix="/budget")
    app.register_blueprint(accounts_bp, url_prefix="/accounts")
    app.register_blueprint(recurring_bp, url_prefix="/recurring")
    app.register_blueprint(goals_bp, url_prefix="/goals")
    app.register_blueprint(reports_bp, url_prefix="/reports")
    app.register_blueprint(profile_bp, url_prefix="/profile")

    from app import models  # noqa: F401  регистрирует модели в SQLAlchemy
    from app.utils import add_missing_columns, format_money

    @app.template_filter("money")
    def money_filter(value, currency=None):
        from flask_login import current_user

        if currency is None:
            currency = current_user.cur if current_user.is_authenticated else ""
        return format_money(value, currency)

    with app.app_context():
        if db.engine.dialect.name == "sqlite":
            from sqlalchemy import event

            # встроенный lower() в SQLite не понимает кириллицу — поиск «ромашка» не нашёл бы «Ромашка»
            @event.listens_for(db.engine, "connect")
            def _unicode_lower(dbapi_conn, _record):
                dbapi_conn.create_function("lower", 1, lambda s: s.lower() if isinstance(s, str) else s)

            db.engine.dispose()
        db.create_all()
        add_missing_columns()

    return app
