import hashlib
import secrets
from datetime import date, datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app import db, login_manager


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    categories = db.relationship("Category", backref="user", lazy=True)
    operations = db.relationship("Operation", backref="user", lazy=True)
    budgets = db.relationship("Budget", backref="user", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False)
    kind = db.Column(db.String(10), nullable=False, default="expense")  # income / expense
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


class Operation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False)  # income / expense
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    comment = db.Column(db.String(255), default="")
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"))
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    category = db.relationship("Category")


class Budget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    month = db.Column(db.String(7), nullable=False)  # ГГГГ-ММ
    limit_amount = db.Column(db.Numeric(12, 2), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"))
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    category = db.relationship("Category")


class ApiToken(db.Model):
    """Личный токен доступа для ИИ-клиентов (MCP).

    Сам токен хранится только в виде SHA-256, поэтому показать его
    второй раз нельзя: при утере его просто отзывают и выпускают новый.
    """

    PREFIX = "mm_"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    hint = db.Column(db.String(16), nullable=False)  # первые символы, чтобы узнать токен в списке
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_used_at = db.Column(db.DateTime)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    user = db.relationship("User", backref=db.backref("api_tokens", lazy=True))

    @staticmethod
    def hash(raw):
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @classmethod
    def issue(cls, user, name):
        """Создаёт токен и возвращает пару (запись, токен открытым текстом)."""
        raw = cls.PREFIX + secrets.token_urlsafe(32)
        token = cls(name=name, token_hash=cls.hash(raw), hint=raw[:10], user_id=user.id)
        db.session.add(token)
        return token, raw

    @classmethod
    def find(cls, raw):
        if not raw or not raw.startswith(cls.PREFIX):
            return None
        return cls.query.filter_by(token_hash=cls.hash(raw)).first()


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))
