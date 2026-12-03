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

    if os.environ.get("VERCEL"):
        # За прокси Vercel: правильные https-адреса в url_for(_external=True).
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from app.routes.auth import bp as auth_bp
    from app.routes.budget import bp as budget_bp
    from app.routes.categories import bp as categories_bp
    from app.routes.main import bp as main_bp
    from app.routes.mcp import bp as mcp_bp
    from app.routes.operations import bp as operations_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(operations_bp, url_prefix="/operations")
    app.register_blueprint(categories_bp, url_prefix="/categories")
    app.register_blueprint(budget_bp, url_prefix="/budget")
    app.register_blueprint(mcp_bp)

    from app import models  # noqa: F401  регистрирует модели в SQLAlchemy

    return app
