"""Инструменты MCP: что ИИ-клиент может делать с деньгами пользователя.

Каждый инструмент — обычная функция (user, **аргументы) -> dict.
Ошибку ввода сообщаем через ToolError: клиент получит её текст
как результат с isError, а не как сбой протокола.
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func

from app import db
from app.models import Budget, Category, Operation

KINDS = {"income": "доход", "expense": "расход"}
MAX_LIMIT = 500


class ToolError(Exception):
    pass


# ---------- вспомогательное ----------

def _money(value):
    return float(Decimal(value or 0).quantize(Decimal("0.01")))


def _parse_date(value, field):
    if value in (None, ""):
        return None
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except ValueError:
        raise ToolError(f"Поле {field}: ожидается дата в формате ГГГГ-ММ-ДД, получено «{value}».")


def _parse_kind(value, required=False):
    if value in (None, ""):
        if required:
            raise ToolError("Укажите kind: income (доход) или expense (расход).")
        return None
    if value not in KINDS:
        raise ToolError("kind должен быть income (доход) или expense (расход).")
    return value


def _period(args):
    date_from = _parse_date(args.get("date_from"), "date_from")
    date_to = _parse_date(args.get("date_to"), "date_to")
    if date_from and date_to and date_from > date_to:
        raise ToolError("date_from позже date_to.")
    return date_from, date_to


def _filtered(user, date_from=None, date_to=None, kind=None):
    query = Operation.query.filter(Operation.user_id == user.id)
    if date_from:
        query = query.filter(Operation.date >= date_from)
    if date_to:
        query = query.filter(Operation.date <= date_to)
    if kind:
        query = query.filter(Operation.kind == kind)
    return query


def _sum(user, kind, date_from=None, date_to=None):
    query = db.session.query(func.coalesce(func.sum(Operation.amount), 0)).filter(
        Operation.user_id == user.id, Operation.kind == kind
    )
    if date_from:
        query = query.filter(Operation.date >= date_from)
    if date_to:
        query = query.filter(Operation.date <= date_to)
    return Decimal(query.scalar())


def _find_category(user, ref, kind=None):
    """Категория по id или по имени (без учёта регистра)."""
    query = Category.query.filter_by(user_id=user.id)
    if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
        return query.filter_by(id=int(ref)).first()
    if kind:
        query = query.filter_by(kind=kind)
    name = str(ref).strip().lower()
    return next((c for c in query.all() if c.name.lower() == name), None)


def _operation_dict(op):
    return {
        "id": op.id,
        "date": op.date.isoformat(),
        "kind": op.kind,
        "amount": _money(op.amount),
        "category": op.category.name if op.category else None,
        "category_id": op.category_id,
        "comment": op.comment or "",
    }


def _category_dict(c):
    return {"id": c.id, "name": c.name, "kind": c.kind}


# ---------- инструменты ----------

def get_balance(user, args):
    date_from, date_to = _period(args)
    income = _sum(user, "income", date_from, date_to)
    expense = _sum(user, "expense", date_from, date_to)
    count = _filtered(user, date_from, date_to).count()
    return {
        "currency": "KZT",
        "period": {"from": date_from and date_from.isoformat(), "to": date_to and date_to.isoformat()},
        "income": _money(income),
        "expense": _money(expense),
        "balance": _money(income - expense),
        "operations_count": count,
    }


def list_operations(user, args):
    date_from, date_to = _period(args)
    kind = _parse_kind(args.get("kind"))
    query = _filtered(user, date_from, date_to, kind)

    if args.get("category") not in (None, ""):
        category = _find_category(user, args["category"])
        if not category:
            raise ToolError(f"Категория «{args['category']}» не найдена. Список: list_categories.")
        query = query.filter(Operation.category_id == category.id)

    try:
        limit = int(args.get("limit") or 50)
    except (TypeError, ValueError):
        raise ToolError("limit должен быть числом.")
    limit = max(1, min(limit, MAX_LIMIT))

    query = query.order_by(Operation.date.desc(), Operation.id.desc())
    search = (args.get("search") or "").strip()
    if search and db.engine.dialect.name == "sqlite":
        # SQLite не умеет сравнивать кириллицу без учёта регистра — ищем в Python.
        needle = search.casefold()
        found = [op for op in query.all() if needle in (op.comment or "").casefold()]
        total, rows = len(found), found[:limit]
    else:
        if search:
            query = query.filter(Operation.comment.ilike(f"%{search}%"))
        total = query.count()
        rows = query.limit(limit).all()
    return {
        "currency": "KZT",
        "total_found": total,
        "returned": len(rows),
        "operations": [_operation_dict(op) for op in rows],
    }


def list_categories(user, args):
    kind = _parse_kind(args.get("kind"))
    query = Category.query.filter_by(user_id=user.id)
    if kind:
        query = query.filter_by(kind=kind)
    return {"categories": [_category_dict(c) for c in query.order_by(Category.kind, Category.name).all()]}


def get_report(user, args):
    date_from, date_to = _period(args)
    group_by = args.get("group_by") or "category"
    if group_by not in ("category", "month"):
        raise ToolError("group_by должен быть category или month.")

    income = _sum(user, "income", date_from, date_to)
    expense = _sum(user, "expense", date_from, date_to)
    groups = {}
    for op in _filtered(user, date_from, date_to).all():
        if group_by == "category":
            key = op.category.name if op.category else "Без категории"
        else:
            key = op.date.strftime("%Y-%m")
        row = groups.setdefault(key, {"name": key, "income": Decimal(0), "expense": Decimal(0)})
        row[op.kind] += Decimal(op.amount)

    result = []
    for row in groups.values():
        item = {
            "name": row["name"],
            "income": _money(row["income"]),
            "expense": _money(row["expense"]),
            "net": _money(row["income"] - row["expense"]),
        }
        if group_by == "category" and expense:
            item["share_of_expense_pct"] = round(float(row["expense"] / expense * 100), 1)
        result.append(item)

    if group_by == "month":
        result.sort(key=lambda r: r["name"])
    else:
        result.sort(key=lambda r: (-r["expense"], -r["income"], r["name"]))

    return {
        "currency": "KZT",
        "period": {"from": date_from and date_from.isoformat(), "to": date_to and date_to.isoformat()},
        "group_by": group_by,
        "income": _money(income),
        "expense": _money(expense),
        "balance": _money(income - expense),
        "groups": result,
    }


def list_budgets(user, args):
    month = args.get("month") or date.today().strftime("%Y-%m")
    try:
        start = datetime.strptime(month, "%Y-%m").date()
    except ValueError:
        raise ToolError("month: ожидается формат ГГГГ-ММ.")
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)

    items = []
    for budget in Budget.query.filter_by(user_id=user.id, month=month).all():
        query = db.session.query(func.coalesce(func.sum(Operation.amount), 0)).filter(
            Operation.user_id == user.id,
            Operation.kind == "expense",
            Operation.date >= start,
            Operation.date < end,
        )
        if budget.category_id:
            query = query.filter(Operation.category_id == budget.category_id)
        spent = Decimal(query.scalar())
        limit = Decimal(budget.limit_amount)
        items.append({
            "category": budget.category.name if budget.category else "Все расходы",
            "limit": _money(limit),
            "spent": _money(spent),
            "left": _money(limit - spent),
            "exceeded": spent > limit,
        })
    return {"currency": "KZT", "month": month, "budgets": items}


def add_operation(user, args):
    kind = _parse_kind(args.get("kind"), required=True)
    try:
        amount = Decimal(str(args.get("amount"))).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ToolError("amount должен быть числом, например 15000 или 2499.90.")
    if amount <= 0:
        raise ToolError("amount должен быть больше нуля.")
    if amount >= Decimal("10000000000"):
        raise ToolError("Слишком большая сумма.")

    op_date = _parse_date(args.get("date"), "date") or date.today()
    comment = (args.get("comment") or "").strip()[:255]

    category = None
    created_category = False
    ref = args.get("category")
    if ref not in (None, ""):
        category = _find_category(user, ref, kind)
        if category and category.kind != kind:
            raise ToolError(f"Категория «{category.name}» для типа {category.kind}, а операция — {kind}.")
        if not category:
            if isinstance(ref, int) or str(ref).isdigit():
                raise ToolError(f"Категория с id {ref} не найдена.")
            category = Category(name=str(ref).strip()[:64], kind=kind, user_id=user.id)
            db.session.add(category)
            created_category = True

    op = Operation(kind=kind, amount=amount, date=op_date, comment=comment, category=category, user_id=user.id)
    db.session.add(op)
    db.session.commit()
    result = {"created": _operation_dict(op), "new_balance": get_balance(user, {})["balance"]}
    if created_category:
        result["note"] = f"Создана новая категория «{category.name}»."
    return result


def add_category(user, args):
    name = (args.get("name") or "").strip()
    if not name:
        raise ToolError("Укажите name — название категории.")
    kind = _parse_kind(args.get("kind"), required=True)
    existing = _find_category(user, name, kind) if not name.isdigit() else None
    if existing:
        return {"category": _category_dict(existing), "note": "Такая категория уже есть."}
    category = Category(name=name[:64], kind=kind, user_id=user.id)
    db.session.add(category)
    db.session.commit()
    return {"category": _category_dict(category)}


def delete_operation(user, args):
    try:
        op_id = int(args.get("id"))
    except (TypeError, ValueError):
        raise ToolError("Укажите id операции числом.")
    op = Operation.query.filter_by(id=op_id, user_id=user.id).first()
    if not op:
        raise ToolError(f"Операция {op_id} не найдена.")
    data = _operation_dict(op)
    db.session.delete(op)
    db.session.commit()
    return {"deleted": data, "new_balance": get_balance(user, {})["balance"]}


# ---------- описание для tools/list ----------

_PERIOD = {
    "date_from": {"type": "string", "format": "date", "description": "Начало периода, ГГГГ-ММ-ДД (включительно)."},
    "date_to": {"type": "string", "format": "date", "description": "Конец периода, ГГГГ-ММ-ДД (включительно)."},
}
_KIND = {"type": "string", "enum": ["income", "expense"], "description": "income — доход, expense — расход."}
_READ = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}


TOOLS = [
    {
        "name": "get_balance",
        "title": "Баланс",
        "description": "Доходы, расходы и остаток пользователя в тенге. Без дат — за всё время.",
        "inputSchema": {"type": "object", "properties": dict(_PERIOD)},
        "annotations": _READ,
        "handler": get_balance,
    },
    {
        "name": "list_operations",
        "title": "Список операций",
        "description": "Операции (доходы и расходы), новые сверху. Можно фильтровать по периоду, типу, категории и тексту комментария.",
        "inputSchema": {
            "type": "object",
            "properties": {
                **_PERIOD,
                "kind": _KIND,
                "category": {"type": ["string", "integer"], "description": "Название или id категории."},
                "search": {"type": "string", "description": "Искать текст в комментарии."},
                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT, "default": 50},
            },
        },
        "annotations": _READ,
        "handler": list_operations,
    },
    {
        "name": "list_categories",
        "title": "Категории",
        "description": "Категории доходов и расходов пользователя.",
        "inputSchema": {"type": "object", "properties": {"kind": _KIND}},
        "annotations": _READ,
        "handler": list_categories,
    },
    {
        "name": "get_report",
        "title": "Отчёт",
        "description": "Отчёт за период: итоги и разбивка по категориям (с долей в расходах) или по месяцам.",
        "inputSchema": {
            "type": "object",
            "properties": {
                **_PERIOD,
                "group_by": {"type": "string", "enum": ["category", "month"], "default": "category"},
            },
        },
        "annotations": _READ,
        "handler": get_report,
    },
    {
        "name": "list_budgets",
        "title": "Бюджеты",
        "description": "Лимиты расходов на месяц: сколько потрачено и сколько осталось.",
        "inputSchema": {
            "type": "object",
            "properties": {"month": {"type": "string", "pattern": "^\\d{4}-\\d{2}$", "description": "ГГГГ-ММ, по умолчанию текущий месяц."}},
        },
        "annotations": _READ,
        "handler": list_budgets,
    },
    {
        "name": "add_operation",
        "title": "Добавить операцию",
        "description": "Записать доход или расход в тенге. Если категории с таким названием нет, она будет создана.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": _KIND,
                "amount": {"type": "number", "exclusiveMinimum": 0, "description": "Сумма в тенге, например 15000 или 2499.90."},
                "date": {"type": "string", "format": "date", "description": "ГГГГ-ММ-ДД, по умолчанию сегодня."},
                "category": {"type": ["string", "integer"], "description": "Название или id категории."},
                "comment": {"type": "string", "maxLength": 255},
            },
            "required": ["kind", "amount"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
        "handler": add_operation,
    },
    {
        "name": "add_category",
        "title": "Добавить категорию",
        "description": "Создать категорию дохода или расхода. Если такая уже есть, вернёт существующую.",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string", "maxLength": 64}, "kind": _KIND},
            "required": ["name", "kind"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "handler": add_category,
    },
    {
        "name": "delete_operation",
        "title": "Удалить операцию",
        "description": "Удалить операцию по id. Действие необратимо, перед вызовом уточните у пользователя.",
        "inputSchema": {"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]},
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
        "handler": delete_operation,
    },
]

TOOLS_BY_NAME = {tool["name"]: tool for tool in TOOLS}


def public_tools():
    return [{k: v for k, v in tool.items() if k != "handler"} for tool in TOOLS]
