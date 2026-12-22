"""Загрузка выписки Kaspi. Все данные вымышленные."""
import io
import os
from datetime import date
from decimal import Decimal

import pytest

os.environ.setdefault("SECRET_KEY", "test-secret")

from app import db
from app.kaspi import StatementError, parse_1c, parse_pdf_text, parse_statement
from app.models import Account, Category, Operation
from test_features import acc, cat, client  # noqa: F401  общая фикстура

GOLD = """ВЫПИСКА
по Kaspi Gold за период с 01.11.26 по 30.11.26
Номер счета: KZ000000000000000000
Доступно на 30.11.26: + 187 999,50 ₸ Валюта счета: теңге
Краткое содержание операций по карте:
Доступно на 01.11.26 + 10 000,00 ₸
  Пополнения + 252 000,00 ₸    Другие пополнения 252 000,00 ₸  
Переводы - 60 000,00 ₸
Покупки - 9 000,50 ₸
Снятия - 5 000,00 ₸
Доступно на 30.11.26 + 187 999,50 ₸
Дата Сумма Операция Детали
30.11.26 + 250 000,00 ₸ Пополнение Асель К.
29.11.26 - 1 500,00 ₸ Покупка Кофейня
29.11.26 - 1 500,00 ₸ Покупка Кофейня
28.11.26 - 6 000,50 ₸ Покупка BEELINE
(- 12,00 USD)
АО «Kaspi Bank», БИК CASPKZKA, www.kaspi.kz
Дата Сумма Операция Детали
27.11.26 - 10 000,00 ₸ Перевод Марат С.
26.11.26 - 50 000,00 ₸ Перевод На Kaspi Депозит
25.11.26 - 5 000,00 ₸ Снятие Банкомат
24.11.26 + 2 000,00 ₸ Покупка Магазин одежды
"""

ONE_C = """1CClientBankExchange
РасчСчет=KZ111
СекцияДокумент=ПлатежноеПоручение
Номер=1
Дата=03.11.2026
Сумма=150000.00
ПлательщикНаименование=ТОО Ромашка
ПлательщикИИК=KZ222
ПолучательНаименование=ИП Тест
ПолучательИИК=KZ111
НазначениеПлатежа=Оплата за услуги
КонецДокумента
СекцияДокумент=ПлатежноеПоручение
Дата=04.11.2026
Сумма=20000.00
ПлательщикИИК=KZ111
ПолучательНаименование=КГД
ПолучательИИК=KZ333
НазначениеПлатежа=Налог 910
КонецДокумента
КонецФайла
"""


def xlsx(rows):
    from openpyxl import Workbook

    book = Workbook()
    for row in rows:
        book.active.append(row)
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


PAY = [
    ["Выписка по счету KZ000000000000000001"],
    [],
    ["№ документа", "Дата операции", "Дебет", "Кредит", "Наименование получателя/отправителя", "ИИК", "Назначение платежа"],
    ["1", "05.11.2026 10:00:00", None, 40000, "Kaspi Pay", "KZ9", "Продажи с Kaspi QR"],
    ["2", "05.11.2026 23:00:00", "380,00", None, "Kaspi Bank", "KZ9", "Комиссия"],
    ["", "Итого", 380, 40000],
]


def send(c, data, **form):
    form = {"account_id": "new", "skip_own": "1", **form, "file": (io.BytesIO(data), "statement")}
    return c.post("/operations/kaspi/", data=form, content_type="multipart/form-data")


@pytest.fixture
def gold(monkeypatch):
    """Подменяет извлечение текста: содержимое PDF задаёт сам тест."""
    monkeypatch.setattr("app.kaspi.parse_pdf", lambda data: parse_pdf_text(data.decode()[5:]))
    return b"%PDF-" + GOLD.encode()


def test_gold_text():
    st = parse_pdf_text(GOLD)
    assert len(st.rows) == 8 and st.account == "KZ000000000000000000"
    assert st.rows[0].kind == "income" and st.rows[0].amount == 250000 and st.rows[0].party == "Асель К."
    assert st.rows[3].party == "BEELINE" and st.rows[3].amount == Decimal("6000.50") and st.rows[3].kind == "expense"
    assert st.rows[3].date == date(2026, 11, 28)
    assert [r.party for r in st.rows if r.is_own_transfer] == ["На Kaspi Депозит"]
    assert st.mismatch == 0


def test_gold_cells_on_separate_lines_and_missing_row():
    head, table = GOLD.split("Дата Сумма Операция Детали\n", 1)
    split = table.replace(" ₸ ", " ₸\n").replace(".26 ", ".26\n").replace("Покупка ", "Покупка\n")
    assert [(r.kind, r.amount, r.party) for r in parse_pdf_text(head + "Дата\nСумма\nОперация\nДетали\n" + split).rows] == \
        [(r.kind, r.amount, r.party) for r in parse_pdf_text(GOLD).rows]
    assert parse_pdf_text(GOLD.replace("25.11.26 - 5 000,00 ₸ Снятие Банкомат\n", "")).mismatch == -5000


def test_1c_and_excel():
    rows = parse_statement(ONE_C.encode("cp1251")).rows
    assert [(r.kind, r.amount, r.party) for r in rows] == [("income", 150000, "ТОО Ромашка"), ("expense", 20000, "КГД")]
    st = parse_statement(xlsx(PAY))
    assert [(r.kind, r.amount, r.party, r.note) for r in st.rows] == [
        ("income", 40000, "Kaspi Pay", "Продажи с Kaspi QR"), ("expense", 380, "Kaspi Bank", "Комиссия")]


@pytest.mark.parametrize("data", [b"hello", b"%PDF-broken", b"PK\x03\x04broken", b"\xd0\xcf\x11\xe0xls", xlsx([["a", "b"]])])
def test_bad_files(client, data):
    with pytest.raises(StatementError):
        parse_statement(data)
    assert send(client, data).status_code == 302
    assert Operation.query.count() == 0 and Account.query.count() == 2


def test_import_categories_duplicates_and_undo(client, gold):
    r = send(client, gold)
    page = client.get(r.location).get_data(as_text=True)
    assert "Выписка загружена" in page and "между своими счетами: 1" in page and "не сходятся" not in page
    assert Operation.query.count() == 7
    assert Operation.query.filter_by(counterparty="BEELINE").one().category.name == "Связь и интернет"
    assert Operation.query.filter_by(counterparty="Банкомат").one().category.name == "Вывод денег владельцем"
    assert Operation.query.filter_by(counterparty="Магазин одежды").one().category.name == "Возврат от поставщиков"
    kaspi = acc("Kaspi")
    assert kaspi.balance() == Decimal("187999.50")  # как в выписке

    # одинаковые покупки одного дня сохраняются обе и разбираются одним выбором
    other = cat("Прочие расходы")
    client.post(r.location, data={"kind": ["expense", "income"], "party": ["Кофейня", "Асель К."],
                                  "category_id": [other.id, other.id]})
    assert [o.category_id for o in Operation.query.filter_by(counterparty="Кофейня")] == [other.id] * 2
    assert Operation.query.filter_by(counterparty="Асель К.").one().category_id is None  # категория не того типа

    # повторная загрузка с одной новой строкой добавляет только её и помнит категорию
    more = gold + "23.11.26 - 900,00 ₸ Покупка Кофейня\n".encode()
    r2 = send(client, more, account_id=str(kaspi.id))
    assert "загружены раньше: 7" in client.get(r2.location).get_data(as_text=True)
    assert Operation.query.count() == 8
    assert Operation.query.filter_by(amount=900).one().category_id == other.id
    assert "Асель" not in client.get(f"/operations/?batch={r2.location.rsplit('/', 1)[1]}").get_data(as_text=True)

    client.post(r2.location + "/undo")
    assert Operation.query.count() == 7
    assert client.post(r2.location + "/undo").status_code == 404


def test_other_user_cannot_see_import(client, gold):
    location = send(client, gold).location
    account_id = acc("Kaspi").id
    client.get("/auth/logout")
    client.post("/auth/register", data=dict(username="bob", email="bob@example.com", password="secret1", password2="secret1"))
    client.post("/auth/login", data=dict(username="bob", password="secret1"))
    assert client.get(location).status_code == 404
    assert client.post(location + "/undo").status_code == 404
    assert send(client, gold, account_id=str(account_id)).status_code == 404
    assert Operation.query.count() == 7
