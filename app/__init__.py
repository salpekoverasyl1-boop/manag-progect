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

    (BASE_DIR / "instance").mkdir(exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from app.routes.auth import bp as auth_bp
    from app.routes.budget import bp as budget_bp
    from app.routes.categories import bp as categories_bp
    from app.routes.main import bp as main_bp
    from app.routes.operations import bp as operations_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(operations_bp, url_prefix="/operations")
    app.register_blueprint(categories_bp, url_prefix="/categories")
    app.register_blueprint(budget_bp, url_prefix="/budget")

    from app import models  # noqa: F401  регистрирует модели в SQLAlchemy

    return app
