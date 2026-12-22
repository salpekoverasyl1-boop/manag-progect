from datetime import date, datetime
from decimal import Decimal

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app import db, login_manager

CURRENCIES = ["₸", "$", "€", "₽"]


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    currency = db.Column(db.String(4), default="₸")

    categories = db.relationship("Category", backref="user", lazy=True)
    operations = db.relationship("Operation", backref="user", lazy=True)
    budgets = db.relationship("Budget", backref="user", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def cur(self):
        return self.currency or "₸"


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False)
    kind = db.Column(db.String(10), nullable=False, default="expense")  # income / expense
    color = db.Column(db.String(7), default="#6b7a8f")
    icon = db.Column(db.String(8), default="")
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    @property
    def label(self):
        return f"{self.icon} {self.name}".strip() if self.icon else self.name


class Account(db.Model):
    """Счёт: наличные, карта, банковский счёт."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False)
    kind = db.Column(db.String(10), nullable=False, default="cash")  # cash / card / bank
    initial_balance = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    def balance(self):
        total = Decimal(self.initial_balance or 0)
        for op in Operation.query.filter_by(account_id=self.id).all():
            total += op.amount if op.kind == "income" else -op.amount
        for t in Transfer.query.filter_by(from_account_id=self.id).all():
            total -= t.amount
        for t in Transfer.query.filter_by(to_account_id=self.id).all():
            total += t.amount
        return total


class Operation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False)  # income / expense
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    comment = db.Column(db.String(255), default="")
    counterparty = db.Column(db.String(120), default="")
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"))
    account_id = db.Column(db.Integer, db.ForeignKey("account.id"))
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    import_batch = db.Column(db.String(32))  # загрузка выписки, из которой пришла операция
    import_key = db.Column(db.String(64))  # отпечаток строки выписки, защищает от дублей

    category = db.relationship("Category")
    account = db.relationship("Account")


class Transfer(db.Model):
    """Перевод между своими счетами — не считается ни доходом, ни расходом."""

    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    comment = db.Column(db.String(255), default="")
    from_account_id = db.Column(db.Integer, db.ForeignKey("account.id"), nullable=False)
    to_account_id = db.Column(db.Integer, db.ForeignKey("account.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    from_account = db.relationship("Account", foreign_keys=[from_account_id])
    to_account = db.relationship("Account", foreign_keys=[to_account_id])


class Budget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    month = db.Column(db.String(7), nullable=False)  # ГГГГ-ММ
    limit_amount = db.Column(db.Numeric(12, 2), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"))  # пусто = общий лимит
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    category = db.relationship("Category")


class Recurring(db.Model):
    """Шаблон регулярной операции: аренда, зарплата, подписки."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False)
    kind = db.Column(db.String(10), nullable=False, default="expense")
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    period = db.Column(db.String(10), nullable=False, default="monthly")  # weekly / monthly
    next_date = db.Column(db.Date, nullable=False, default=date.today)
    active = db.Column(db.Boolean, nullable=False, default=True)
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"))
    account_id = db.Column(db.Integer, db.ForeignKey("account.id"))
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    category = db.relationship("Category")
    account = db.relationship("Account")


class Goal(db.Model):
    """Цель накоплений."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False)
    target_amount = db.Column(db.Numeric(12, 2), nullable=False)
    saved_amount = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    deadline = db.Column(db.Date)
    created_at = db.Column(db.Date, nullable=False, default=date.today)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    @property
    def percent(self):
        if not self.target_amount:
            return 0
        return min(100, int(Decimal(self.saved_amount or 0) * 100 / Decimal(self.target_amount)))

    def forecast(self, today=None):
        """Прогноз даты достижения цели по текущему темпу пополнений."""
        today = today or date.today()
        saved = Decimal(self.saved_amount or 0)
        if saved >= self.target_amount:
            return today
        days = (today - self.created_at).days or 1
        if saved <= 0:
            return None
        per_day = saved / days
        left = Decimal(self.target_amount) - saved
        from datetime import timedelta

        return today + timedelta(days=int(left / per_day) + 1)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))
