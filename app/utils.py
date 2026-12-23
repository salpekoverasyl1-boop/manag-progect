"""Общие помощники: деньги, месяцы, регулярные платежи, стартовые данные."""

import calendar
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, inspect, text

from app import db

MONTHS_RU = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]

DEFAULT_CATEGORIES = [
    # ----- доходы -----
    ("Продажи товаров", "income", "#1f8a4c", "💰"),
    ("Оказание услуг", "income", "#2e9e6a", "🛠"),
    ("Предоплата и авансы", "income", "#3fae7a", "📥"),
    ("Оптовые продажи", "income", "#178048", "🏬"),
    ("Онлайн-продажи", "income", "#27a35f", "🛒"),
    ("Сдача имущества в аренду", "income", "#4bbf88", "🔑"),
    ("Проценты по депозитам", "income", "#5bb98c", "🏦"),
    ("Возврат от поставщиков", "income", "#69c49a", "↩"),
    ("Кредиты и займы полученные", "income", "#7acba7", "💳"),
    ("Вложения владельца", "income", "#8dd3b3", "👤"),
    ("Субсидии и гранты", "income", "#9fdbbf", "🎁"),
    ("Прочие доходы", "income", "#b2e3cc", "➕"),
    # ----- расходы -----
    ("Закупка товара", "expense", "#e0a030", "📦"),
    ("Сырьё и материалы", "expense", "#d4932a", "🧱"),
    ("Аренда помещения", "expense", "#c2352b", "🏢"),
    ("Коммунальные услуги", "expense", "#b8462f", "💡"),
    ("Зарплата сотрудникам", "expense", "#d9622b", "👥"),
    ("Премии и бонусы", "expense", "#e07a3f", "🏆"),
    ("Налоги", "expense", "#8a4fbf", "🧾"),
    ("Социальные отчисления и взносы", "expense", "#9b62c9", "🛡"),
    ("Банковские комиссии", "expense", "#7a5ab5", "🏦"),
    ("Эквайринг и кассы", "expense", "#6c5fb0", "💳"),
    ("Погашение кредитов и проценты", "expense", "#5d4aa0", "📉"),
    ("Реклама и маркетинг", "expense", "#2f5bd3", "📣"),
    ("Сайт и онлайн-сервисы", "expense", "#3a6ee0", "🌐"),
    ("Программы и подписки", "expense", "#4a7fe6", "💻"),
    ("Связь и интернет", "expense", "#5a6fd8", "📶"),
    ("Транспорт и доставка", "expense", "#3a8fb7", "🚚"),
    ("Топливо", "expense", "#2f7fa6", "⛽"),
    ("Обслуживание авто", "expense", "#2a6f91", "🔧"),
    ("Командировки", "expense", "#4aa3c7", "✈"),
    ("Оборудование и техника", "expense", "#4f6b7a", "🖥"),
    ("Ремонт и обслуживание", "expense", "#5f7b8a", "🛠"),
    ("Канцелярия и хозтовары", "expense", "#7a8b99", "📎"),
    ("Бухгалтерия и юристы", "expense", "#6a5a4a", "⚖"),
    ("Обучение персонала", "expense", "#8a6d4a", "🎓"),
    ("Страхование", "expense", "#9a7d5a", "☂"),
    ("Лицензии и госпошлины", "expense", "#7b6b5b", "📜"),
    ("Упаковка", "expense", "#c9a04a", "🎀"),
    ("Возвраты покупателям", "expense", "#d0675f", "↪"),
    ("Представительские расходы", "expense", "#b85a7a", "🤝"),
    ("Благотворительность", "expense", "#c46a8f", "❤"),
    ("Вывод денег владельцем", "expense", "#a04a6a", "👤"),
    ("Прочие расходы", "expense", "#6b7a8f", "➖"),
]


# ---------- деньги ----------

# Больше не помещается в столбцы Numeric(12, 2)
MAX_AMOUNT = Decimal("9999999999.99")


def _to_decimal(raw):
    """Строка -> Decimal без округления; None если не конечное число."""
    cleaned = str(raw).replace(" ", "").replace("\u00a0", "").replace(",", ".").replace("−", "-")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    # Decimal понимает и "nan" с "inf", но хранить и сравнивать их нельзя
    return value if value.is_finite() and abs(value) <= MAX_AMOUNT else None


def parse_amount(raw):
    """'12 500,50' -> Decimal('12500.50'); None если не число, <= 0 или слишком много."""
    value = parse_number(raw) if raw else None
    return value if value is not None and value > 0 else None


def parse_number(raw):
    """Любое число, в том числе 0 и отрицательное; None если не число."""
    value = _to_decimal(raw or "0")
    return None if value is None else value.quantize(Decimal("0.01"))


def has_extra_decimals(raw):
    """True, если после запятой больше двух значащих знаков: '10,555'."""
    value = _to_decimal(raw)
    return value is not None and value != value.quantize(Decimal("0.01"))


def format_money(value, currency=""):
    """12500.5 -> '12 500,50 ₸' (разделители тысяч)."""
    value = Decimal(value or 0)
    sign = "−" if value < 0 else ""
    whole, frac = f"{abs(value):,.2f}".split(".")
    whole = whole.replace(",", " ")
    result = f"{sign}{whole},{frac}"
    return f"{result} {currency}".strip()


def parse_date(raw, default=None):
    try:
        return date.fromisoformat(raw) if raw else default
    except ValueError:
        return default


# ---------- месяцы ----------

def current_month():
    return date.today().strftime("%Y-%m")


def parse_month(ym):
    try:
        y, m = map(int, (ym or "").split("-"))
        date(y, m, 1)
        return y, m
    except ValueError:
        t = date.today()
        return t.year, t.month


def month_bounds(ym):
    y, m = parse_month(ym)
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def shift_month(ym, delta):
    y, m = parse_month(ym)
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def month_title(ym):
    y, m = parse_month(ym)
    return f"{MONTHS_RU[m - 1]} {y}"


def add_months(d, n):
    idx = d.year * 12 + (d.month - 1) + n
    y, m = idx // 12, idx % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


# ---------- суммы ----------

def totals(user_id, start, end, account_id=None):
    """Доходы и расходы пользователя за период [start, end]."""
    from app.models import Operation

    q = db.session.query(Operation.kind, func.coalesce(func.sum(Operation.amount), 0)).filter(
        Operation.user_id == user_id, Operation.date >= start, Operation.date <= end
    )
    if account_id:
        q = q.filter(Operation.account_id == account_id)
    sums = {kind: Decimal(str(total)) for kind, total in q.group_by(Operation.kind).all()}
    return sums.get("income", Decimal(0)), sums.get("expense", Decimal(0))


def by_category(user_id, start, end, kind="expense"):
    """[(Category|None, сумма)] по убыванию суммы."""
    from app.models import Category, Operation

    rows = (
        db.session.query(Operation.category_id, func.sum(Operation.amount))
        .filter(
            Operation.user_id == user_id,
            Operation.kind == kind,
            Operation.date >= start,
            Operation.date <= end,
        )
        .group_by(Operation.category_id)
        .all()
    )
    result = [(db.session.get(Category, cid) if cid else None, Decimal(str(s))) for cid, s in rows]
    return sorted(result, key=lambda r: r[1], reverse=True)


def percent_change(now, before):
    if not before:
        return None
    return round(float((Decimal(now) - Decimal(before)) * 100 / Decimal(before)), 1)


# ---------- регулярные платежи ----------

def next_run(d, period):
    return d + timedelta(days=7) if period == "weekly" else add_months(d, 1)


def apply_recurring(user_id, today=None):
    """Создаёт операции по всем шаблонам, срок которых наступил. Возвращает их число."""
    from app.models import Operation, Recurring

    today = today or date.today()
    created = 0
    for rec in Recurring.query.filter_by(user_id=user_id, active=True).all():
        guard = 0
        while rec.next_date <= today and guard < 60:
            db.session.add(
                Operation(
                    kind=rec.kind,
                    amount=rec.amount,
                    date=rec.next_date,
                    comment=f"Регулярный платёж: {rec.name}",
                    category_id=rec.category_id,
                    account_id=rec.account_id,
                    user_id=user_id,
                )
            )
            rec.next_date = next_run(rec.next_date, rec.period)
            created += 1
            guard += 1
    if created:
        db.session.commit()
    return created


# ---------- стартовые данные ----------

def add_default_categories(user_id):
    """Добавляет стандартные категории, которых у пользователя ещё нет. Возвращает их число."""
    from app.models import Category

    have = {(c.name.lower(), c.kind) for c in Category.query.filter_by(user_id=user_id)}
    added = 0
    for name, kind, color, icon in DEFAULT_CATEGORIES:
        if (name.lower(), kind) not in have:
            db.session.add(Category(name=name, kind=kind, color=color, icon=icon, user_id=user_id))
            added += 1
    db.session.commit()
    return added


def seed_user(user):
    from app.models import Account

    add_default_categories(user.id)
    db.session.add(Account(name="Наличные", kind="cash", initial_balance=0, user_id=user.id))
    db.session.add(Account(name="Карта", kind="card", initial_balance=0, user_id=user.id))
    db.session.commit()


# ---------- простая миграция SQLite ----------

def add_missing_columns():
    """create_all() не добавляет новые колонки в старые таблицы — добавляем сами."""
    engine = db.engine
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in db.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                coltype = col.type.compile(dialect=engine.dialect)
                default = ""
                if col.default is not None and getattr(col.default, "is_scalar", False):
                    val = col.default.arg
                    if isinstance(val, bool):
                        # PostgreSQL не принимает 1/0 для BOOLEAN, SQLite — понимает
                        val = ("TRUE" if val else "FALSE") if engine.dialect.name == "postgresql" else int(val)
                    default = f" DEFAULT '{val}'" if isinstance(val, str) else f" DEFAULT {val}"
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {coltype}{default}'))


def get_owned(model, obj_id):
    """Объект текущего пользователя или 404."""
    from flask import abort
    from flask_login import current_user

    obj = db.session.get(model, obj_id)
    if obj is None or obj.user_id != current_user.id:
        abort(404)
    return obj


def user_categories(user_id, kind=None):
    from app.models import Category

    q = Category.query.filter_by(user_id=user_id)
    if kind:
        q = q.filter_by(kind=kind)
    return q.order_by(Category.kind.desc(), Category.name).all()


def user_accounts(user_id):
    from app.models import Account

    return Account.query.filter_by(user_id=user_id).order_by(Account.id).all()
