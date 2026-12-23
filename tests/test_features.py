"""Сквозные проверки основных функций. Запуск: python -m pytest tests"""
import io
import os
from datetime import date, timedelta

import pytest

os.environ.setdefault("SECRET_KEY", "test-secret")

from app import create_app, db
from app.models import Account, Budget, Category, Goal, Operation, Recurring, Transfer, User
from config import Config


class TestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite://"


@pytest.fixture
def client():
    app = create_app(TestConfig)
    with app.app_context():
        c = app.test_client()
        c.post("/auth/register", data=dict(username="era", email="Era@Example.com", password="secret1", password2="secret1"))
        r = c.post("/auth/login", data=dict(username="era@example.com", password="secret1", remember="y"))
        assert r.status_code == 302
        yield c
        db.session.remove()
        db.drop_all()


def user():
    return User.query.filter_by(username="era").one()


def cat(name):
    return Category.query.filter_by(name=name).one()


def acc(name):
    return Account.query.filter_by(name=name).one()


def add_op(c, **kw):
    data = dict(kind="expense", amount="1000", date=date.today().isoformat())
    data.update(kw)
    return c.post("/operations/new", data=data)


def test_register_seeds_categories_and_accounts(client):
    from app.utils import DEFAULT_CATEGORIES
    assert Category.query.count() == len(DEFAULT_CATEGORIES) >= 40
    assert Category.query.filter_by(kind="income").count() >= 10
    assert {a.name for a in Account.query} == {"Наличные", "Карта"}


def test_all_pages_open(client):
    for url in ["/", "/operations/", "/operations/new", "/operations/import", "/categories/", "/budget/",
                "/accounts/", "/recurring/", "/goals/", "/reports/", "/reports/?preset=year",
                "/reports/?preset=quarter", "/reports/?preset=last_month", "/reports/year",
                "/reports/calendar", "/profile/", "/budget/?month=2025-02"]:
        r = client.get(url)
        assert r.status_code == 200, url


def test_operation_crud_and_filters(client):
    rent = cat("Аренда помещения")
    sales = cat("Продажи товаров")
    assert add_op(client, amount="150 000,50", category_id=rent.id, account_id=acc("Карта").id,
                  comment="Офис", counterparty="ТОО Ромашка").status_code == 302
    add_op(client, kind="income", amount="500000", category_id=sales.id)
    # категория не того типа отклоняется
    add_op(client, kind="income", amount="1", category_id=rent.id)
    assert Operation.query.count() == 2
    op = Operation.query.filter_by(kind="expense").one()
    assert str(op.amount) == "150000.50"

    page = client.get("/operations/?q=ромаш").get_data(as_text=True)
    assert "Ромашка" in page and "500\u202f000" not in page
    page = client.get("/operations/?kind=income").get_data(as_text=True)
    assert "500" in page and "Офис" not in page
    page = client.get("/operations/?min=200000").get_data(as_text=True)
    assert "Офис" not in page

    client.post(f"/operations/{op.id}/edit", data=dict(kind="expense", amount="10", date="2024-01-05", category_id=rent.id))
    assert db.session.get(Operation, op.id).date == date(2024, 1, 5)
    client.post(f"/operations/{op.id}/duplicate")
    assert Operation.query.count() == 3
    ids = [str(o.id) for o in Operation.query]
    client.post("/operations/bulk-delete", data={"ids": ids[:2]})
    assert Operation.query.count() == 1
    client.post(f"/operations/{ids[2]}/delete")
    assert Operation.query.count() == 0


def test_csv_export_import_roundtrip(client):
    add_op(client, amount="1234,5", category_id=cat("Налоги").id, comment="НДС")
    csv_text = client.get("/operations/export.csv").get_data(as_text=True)
    assert "НДС" in csv_text and "1234,50" in csv_text
    data = csv_text.encode("utf-8") + "2025-03-01;доход;700;Новая категория;Наличные;;\nмусор;;;\n".encode()
    client.post("/operations/import", data={"file": (io.BytesIO(data), "ops.csv")}, content_type="multipart/form-data")
    assert Operation.query.count() == 3
    assert Category.query.filter_by(name="Новая категория", kind="income").count() == 1


def test_add_default_categories_to_existing_user(client):
    from app.utils import DEFAULT_CATEGORIES
    c = cat("Налоги")
    client.post(f"/categories/{c.id}/delete")
    client.post("/categories/defaults")
    assert Category.query.count() == len(DEFAULT_CATEGORIES)
    client.post("/categories/defaults")
    assert Category.query.count() == len(DEFAULT_CATEGORIES)


def test_categories(client):
    client.post("/categories/new", data=dict(name="Кофе", kind="expense", color="#123456", icon="☕"))
    coffee = cat("Кофе")
    assert coffee.label == "☕ Кофе"
    client.post("/categories/new", data=dict(name="КОФЕ", kind="expense"))
    assert Category.query.filter(Category.kind == "expense", Category.name.ilike("кофе")).count() == 1
    client.post(f"/categories/{coffee.id}/edit", data=dict(name="Кофе и чай", color="#000000"))
    assert db.session.get(Category, coffee.id).name == "Кофе и чай"
    add_op(client, category_id=coffee.id)
    other = cat("Прочие расходы")
    client.post("/categories/merge", data=dict(source=coffee.id, target=other.id))
    assert db.session.get(Category, coffee.id) is None
    assert Operation.query.one().category_id == other.id
    client.post(f"/categories/{other.id}/delete")
    assert Operation.query.one().category_id is None


def test_budget(client):
    month = date.today().strftime("%Y-%m")
    rent = cat("Аренда помещения")
    client.post("/budget/save", data=dict(month=month, category_id=rent.id, limit_amount="1000"))
    client.post("/budget/save", data=dict(month=month, limit_amount="5000"))
    add_op(client, amount="900", category_id=rent.id)
    page = client.get(f"/budget/?month={month}").get_data(as_text=True)
    assert "status-warn" in page
    add_op(client, amount="200", category_id=rent.id)
    assert "status-over" in client.get(f"/budget/?month={month}").get_data(as_text=True)
    assert "лимит превышен" in client.get("/").get_data(as_text=True)
    from app.utils import shift_month
    client.post("/budget/copy", data=dict(month=shift_month(month, 1)))
    assert Budget.query.filter_by(month=shift_month(month, 1)).count() == 2


def test_accounts_and_transfers(client):
    client.post("/accounts/new", data=dict(name="Kaspi", kind="bank", initial_balance="10 000"))
    kaspi, cash = acc("Kaspi"), acc("Наличные")
    client.post("/accounts/transfer", data=dict(from_account_id=kaspi.id, to_account_id=cash.id, amount="2500"))
    add_op(client, amount="500", account_id=cash.id)
    assert kaspi.balance() == 7500
    assert cash.balance() == 2000
    client.post(f"/accounts/{kaspi.id}/delete")
    assert db.session.get(Account, kaspi.id) is not None  # есть переводы
    client.post(f"/accounts/transfer/{Transfer.query.one().id}/delete")
    client.post(f"/accounts/{kaspi.id}/delete")
    assert db.session.get(Account, kaspi.id) is None


def test_recurring(client):
    start = date.today() - timedelta(days=14)
    client.post("/recurring/new", data=dict(name="Подписка", kind="expense", amount="700", period="weekly", next_date=start.isoformat()))
    assert Operation.query.count() == 3  # 14 дней назад, 7 дней назад, сегодня
    rec = Recurring.query.one()
    assert rec.next_date == date.today() + timedelta(days=7)
    client.post(f"/recurring/{rec.id}/toggle")
    assert not db.session.get(Recurring, rec.id).active


def test_goals(client):
    client.post("/goals/new", data=dict(name="Станок", target_amount="1000"))
    g = Goal.query.one()
    client.post(f"/goals/{g.id}/contribute", data=dict(amount="400"))
    assert g.percent == 40
    assert g.forecast() is not None
    client.post(f"/goals/{g.id}/contribute", data=dict(amount="-1000"))
    assert g.saved_amount == 0


def test_reports_numbers(client):
    add_op(client, kind="income", amount="1000", category_id=cat("Продажи товаров").id)
    add_op(client, amount="250", category_id=cat("Аренда помещения").id)
    page = client.get("/reports/").get_data(as_text=True)
    assert "75.0%" in page  # рентабельность
    assert "Аренда" in page
    assert client.get("/reports/calendar").status_code == 200


def test_profile(client):
    client.post("/profile/currency", data=dict(currency="$"))
    assert user().currency == "$"
    add_op(client, amount="1234567")
    assert "1 234 567,00 $" in client.get("/operations/").get_data(as_text=True)
    client.post("/profile/password", data=dict(old_password="secret1", new_password="secret2", new_password2="secret2"))
    assert user().check_password("secret2")
    client.post("/profile/email", data=dict(email="new@example.com", password="secret2"))
    assert user().email == "new@example.com"
    backup = client.get("/profile/backup.json").get_json()
    assert len(backup["operation"]) == 1
    client.post("/profile/clear", data=dict(confirm="удалить"))
    assert Operation.query.count() == 0 and Category.query.count() > 0


def test_other_user_cannot_touch_data(client):
    add_op(client)
    op_id = Operation.query.one().id
    client.get("/auth/logout")
    client.post("/auth/register", data=dict(username="bob", email="bob@example.com", password="secret1", password2="secret1"))
    client.post("/auth/login", data=dict(username="bob", password="secret1"))
    assert client.post(f"/operations/{op_id}/delete").status_code == 404
    assert client.get(f"/operations/{op_id}/edit").status_code == 404
    assert Operation.query.count() == 1


def test_old_database_gets_new_columns(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE category (id INTEGER PRIMARY KEY, name VARCHAR(64) NOT NULL, kind VARCHAR(10) NOT NULL, user_id INTEGER NOT NULL)")
    con.commit()
    con.close()

    class OldDb(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{path}"

    app = create_app(OldDb)
    with app.app_context():
        cols = {c["name"] for c in db.inspect(db.engine).get_columns("category")}
        assert {"color", "icon"} <= cols
        db.session.remove()


def test_register_rejects_taken_login_and_email(client):
    client.get("/auth/logout")
    for login, email in [("other", "ERA@example.com"), ("other", " era@example.com "), ("era ", "new@example.com")]:
        r = client.post("/auth/register", data=dict(username=login, email=email, password="secret1", password2="secret1"))
        assert r.status_code == 200
        assert "уже заняты" in r.get_data(as_text=True)
    assert User.query.count() == 1


def test_register_errors_in_russian(client):
    client.get("/auth/logout")
    html = client.post("/auth/register", data={}).get_data(as_text=True)
    assert html.count("Заполните это поле.") == 4
    html = client.post("/auth/register", data=dict(username="ab", email="abc", password="123", password2="123")).get_data(as_text=True)
    assert "Проверьте адрес почты." in html and "не короче 6 символов" in html and "от 3 до 64" in html


@pytest.mark.parametrize("amount", ["", "0", "-5", "abc", "nan", "inf", "10,555", "10000000000", "9" * 40])
def test_bad_amount_is_rejected_and_form_keeps_input(client, amount):
    rent = cat("Аренда помещения")
    r = add_op(client, amount=amount, comment="Хлеб", category_id=rent.id)
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and Operation.query.count() == 0
    assert "Хлеб" in html and f'value="{rent.id}" data-kind="expense" selected' in html


def test_amount_formats_accepted(client):
    for amount in ["12 500,50", "0.01", "10.500", "9999999999.99"]:
        assert add_op(client, amount=amount).status_code == 302
    assert Operation.query.count() == 4


def test_nan_is_rejected_everywhere(client):
    assert client.post("/accounts/new", data=dict(name="Сейф", kind="cash", initial_balance="nan")).status_code < 500
    assert client.post("/budget/save", data=dict(month="2026-12", limit_amount="nan")).status_code < 500
    assert client.post("/goals/new", data=dict(name="Печь", target_amount="nan")).status_code < 500
    assert client.get("/operations/?min=nan&max=inf").status_code == 200
    assert client.get("/").status_code == 200
