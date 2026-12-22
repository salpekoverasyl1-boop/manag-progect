"""Разбор выписок Kaspi: PDF (Kaspi Gold), Excel и 1С (Kaspi Pay).

parse_statement(bytes) -> Statement со строками, где уже определён доход или расход.
Модуль ничего не знает о базе и пользователях.
"""

import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MAX_PAGES = 300
MAX_ROWS = 20000


class StatementError(ValueError):
    """Файл не удалось разобрать; текст ошибки показываем пользователю."""


@dataclass
class Row:
    date: date
    kind: str  # income / expense
    amount: Decimal
    op_type: str = ""  # purchase / transfer / topup / withdrawal / other
    party: str = ""
    note: str = ""

    @property
    def text(self):
        return f"{self.party} {self.note}".lower()

    @property
    def is_own_transfer(self):
        """Деньги перешли между своими счетами: это не доход и не расход."""
        return bool(OWN_TRANSFER.search(self.text)) and not INTEREST.search(self.text)


@dataclass
class Statement:
    rows: list = field(default_factory=list)
    account: str = ""
    closing: Decimal | None = None
    # На сколько операции расходятся с остатками из выписки; None — проверить нечем
    mismatch: Decimal | None = None


OWN_TRANSFER = re.compile(r"между сво|(?:на|со?) сво\w+ сч[её]т|депозит|\bdeposit|өз шот")
INTEREST = re.compile(r"вознагражд|процент|\binterest|сыйақы")

TYPES = [
    ("purchase", r"Покупк[аи]|Зат сатып алу|Сатып алу|Purchases?", "Покупка"),
    ("transfer", r"Переводы?|Аударым(?:дар)?|Transfers?", "Перевод"),
    ("topup", r"Пополнени[ея]|Толықтыру(?:лар)?|Replenishments?|Top-?ups?", "Пополнение"),
    ("withdrawal", r"Сняти[ея]|Ақша алу|Withdrawals?", "Снятие наличных"),
    ("other", r"Разное|Әртүрлі|Others?|Miscellaneous", "Разное"),
]
TYPE_LABELS = {code: label for code, _, label in TYPES}

AMOUNT = r"\d{1,3}(?: \d{3})+(?:[.,]\d{2})?|\d+(?:[.,]\d{2})?"
PDF_ROW = re.compile(
    rf"^[ ]*(\d{{2}}\.\d{{2}}\.(?:\d{{4}}|\d{{2}}))\s+([+\-−–])?\s*({AMOUNT})(?!\d)[ ]*(?:₸|KZT|тг\.?|T\b)?",
    re.M,
)
PDF_HEADER = re.compile(r"Дата\s+Сумма\s+Операция\s+Детали", re.I)
PDF_BALANCE = re.compile(
    rf"Доступно на\s+(\d{{2}}\.\d{{2}}\.(?:\d{{4}}|\d{{2}}))[: ]*\s*([+\-−–])?\s*({AMOUNT})(?!\d)", re.I
)
PDF_ACCOUNT = re.compile(r"\bKZ[0-9A-Z]{18}\b")
# Строки, которые попадают между операциями при переходе на новую страницу
PDF_NOISE = re.compile(
    r"^\(|kaspi\.kz|АО «?Kaspi|БИК|CASPKZKA|Дата\s+Сумма|Сумма заблокирована|ожидает подтверждения|^\d+$|^Страница", re.I
)


def clean(value):
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def to_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4}|\d{2})(?!\d)", clean(value))
    iso = re.match(r"(\d{4})-(\d{2})-(\d{2})", clean(value))
    try:
        if m:
            d, mon, y = map(int, m.groups())
            return date(y + 2000 if y < 100 else y, mon, d)
        if iso:
            return date(*map(int, iso.groups()))
    except ValueError:
        pass
    return None


def to_amount(value):
    """Число со знаком или None."""
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        raw = str(value)
    else:
        raw = re.sub(r"[\s₸]|KZT", "", str(value or "")).replace("−", "-").replace("–", "-")
        if "," in raw and "." in raw:  # 1,234.50 или 1.234,50
            thousands = "," if raw.rfind(".") > raw.rfind(",") else "."
            raw = raw.replace(thousands, "")
        raw = raw.replace(",", ".")
    try:
        number = Decimal(raw)
        return number.quantize(Decimal("0.01")) if number.is_finite() else None
    except InvalidOperation:
        return None


def detect_type(text):
    """('Покупка Magnum') -> ('purchase', 'Magnum')"""
    for code, pattern, _ in TYPES:
        m = re.match(rf"(?:{pattern})(?!\w)", text, re.I)
        if m:
            return code, text[m.end():].strip()
    return "", text


# ---------- PDF ----------

def parse_pdf(data):
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise StatementError("PDF защищён паролем. Скачайте выписку из приложения Kaspi без пароля.")
        if len(reader.pages) > MAX_PAGES:
            raise StatementError("Слишком длинная выписка. Выберите период покороче.")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except StatementError:
        raise
    except Exception as exc:  # повреждённые PDF дают самые разные исключения pypdf
        raise StatementError("Не получилось открыть PDF. Скачайте выписку заново.") from exc
    if not text.strip():
        raise StatementError("В PDF нет текста, похоже на скан или фото. Нужна выписка, скачанная из приложения Kaspi.")
    return parse_pdf_text(text)


def parse_pdf_text(text):
    text = re.sub(r"[\u00a0\u202f\u2009\t]", " ", text)
    st = Statement()
    if m := PDF_ACCOUNT.search(text):
        st.account = m.group()
    header = PDF_HEADER.search(text)
    body = text[header.end():] if header else text

    matches = list(PDF_ROW.finditer(body))
    for m, nxt in zip(matches, matches[1:] + [None]):
        lines = [clean(x) for x in body[m.end(): nxt.start() if nxt else len(body)].split("\n")]
        lines = [x for x in lines if x]
        op_type, first = detect_type(lines[0]) if lines else ("", "")
        # Без заголовка таблицы доверяем только строкам с известным типом операции
        if not op_type and not header:
            continue
        if not op_type and len(lines) == 0:
            continue
        details = [first] if first else []
        for extra in lines[1:3]:
            if PDF_NOISE.search(extra):
                break
            details.append(extra)
        when, amount = to_date(m.group(1)), to_amount(m.group(3))
        if not when or not amount:
            continue
        if m.group(2):
            kind = "income" if m.group(2) == "+" else "expense"
        elif op_type:
            kind = "income" if op_type == "topup" else "expense"
        else:
            continue
        st.rows.append(Row(when, kind, amount, op_type, clean(" ".join(details))))

    balances = [
        (to_date(d), to_amount(a) * (1 if sign in (None, "+") else -1)) for d, sign, a in
        (m.groups() for m in PDF_BALANCE.finditer(text[: header.start()] if header else text))
    ]
    if len(balances) >= 2:
        st.closing = balances[-1][1]
        net = sum((r.amount if r.kind == "income" else -r.amount for r in st.rows), Decimal(0))
        # Остаток на конец бывает и в шапке, поэтому берём последнюю пару: начало и конец периода
        st.mismatch = st.closing - balances[-2][1] - net
    return st


# ---------- Excel ----------

COLUMNS = {
    "date": r"^дата",
    "debit": r"дебет|расход|списан",
    "credit": r"кредит|приход|поступлен|зачислен",
    "amount": r"^сумма",
    "note": r"назначение|детали|описание",
    "type": r"^операция|тип операции|вид операции",
    "party": r"контрагент|корреспондент|бенефициар|отправител|получател|плательщик|наименование",
}
NOT_PARTY = re.compile(r"иик|бин|иин|бик|банк|сч[её]т|кбе|код|назначение")


def match_columns(cells):
    cols = {}
    for i, cell in enumerate(cells):
        name = clean(cell).lower()
        for key, pattern in COLUMNS.items():
            if key in cols or not re.search(pattern, name):
                continue
            if key == "party" and NOT_PARTY.search(name):
                continue
            cols[key] = i
            break
    has_money = ("debit" in cols and "credit" in cols) or "amount" in cols
    return cols if "date" in cols and has_money else None


def parse_xlsx(data):
    from openpyxl import load_workbook

    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheets = []
        for sheet in book.worksheets:
            sheet.reset_dimensions()  # у выгрузок банков размер листа бывает указан неверно
            rows = []
            for row in sheet.iter_rows(values_only=True):
                rows.append(row)
                if len(rows) > MAX_ROWS:
                    raise StatementError("Слишком длинная выписка. Выберите период покороче.")
            sheets.append(rows)
    except StatementError:
        raise
    except Exception as exc:
        raise StatementError("Не получилось открыть Excel-файл. Скачайте выписку заново.") from exc

    st = Statement()
    found = False
    for rows in sheets:
        cols = None
        for cells in rows:
            if cols is None:
                cols = match_columns(cells)
                found = found or cols is not None
                if cols is None and not st.account:
                    if m := PDF_ACCOUNT.search(" ".join(clean(c) for c in cells)):
                        st.account = m.group()
                continue
            if row := excel_row(cells, cols):
                st.rows.append(row)
    if not found:
        raise StatementError("В Excel-файле не нашлось таблицы с датой и суммами. Нужна выписка из Kaspi Pay.")
    return st


def excel_row(cells, cols):
    def get(key):
        i = cols.get(key)
        return cells[i] if i is not None and i < len(cells) else None

    when = to_date(get("date"))
    if not when:
        return None  # итоги, пустые строки, вторая строка шапки
    op_type, _ = detect_type(clean(get("type")))
    if "debit" in cols and "credit" in cols:
        debit, credit = to_amount(get("debit")) or 0, to_amount(get("credit")) or 0
        net = abs(credit) - abs(debit)
    else:
        net = to_amount(get("amount")) or 0
        explicit = str(get("amount")).strip()[:1] in "+-−–"
        if net > 0 and not explicit:
            if not op_type:
                return None  # по одной сумме без знака не понять, доход это или расход
            net = net if op_type == "topup" else -net
    if not net:
        return None
    return Row(when, "income" if net > 0 else "expense", abs(net), op_type, clean(get("party")), clean(get("note")))


# ---------- 1С ----------

def parse_1c(text):
    st = Statement()
    doc = None
    docs = []
    accounts = set()
    for line in text.splitlines():
        key, _, value = line.strip().partition("=")
        key, value = key.strip().lower(), value.strip()
        if key == "секциядокумент":
            doc = {}
        elif key == "конецдокумента" and doc is not None:
            docs.append(doc)
            doc = None
            if len(docs) > MAX_ROWS:
                raise StatementError("Слишком длинная выписка. Выберите период покороче.")
        elif doc is not None:
            doc[key] = value
        elif key in ("расчсчет", "иик") and value:
            accounts.add(value)
    st.account = min(accounts, default="")

    def first(d, *keys):
        return next((d[k] for k in keys if d.get(k)), "")

    for d in docs:
        payer = first(d, "плательщикиик", "плательщиксчет", "плательщикрасчсчет")
        payee = first(d, "получательиик", "получательсчет", "получательрасчсчет")
        own_payer, own_payee = payer in accounts, payee in accounts
        if own_payer and own_payee:
            continue  # между своими счетами из одной выписки
        if own_payer or own_payee:
            expense = own_payer
        elif bool(d.get("датасписано")) != bool(d.get("датапоступило")):
            expense = bool(d.get("датасписано"))
        else:
            continue
        when = to_date(first(d, *(("датасписано",) if expense else ("датапоступило",)), "датаоперации", "дата"))
        amount = to_amount(first(d, "сумма", "суммарасход" if expense else "суммаприход"))
        if not when or not amount:
            continue
        side = "получатель" if expense else "плательщик"
        party = first(d, f"{side}наименование", f"{side}1", side)
        st.rows.append(Row(when, "expense" if expense else "income", abs(amount), "", clean(party),
                           clean(d.get("назначениеплатежа"))))
    return st


# ---------- общий вход ----------

def parse_statement(data):
    if data.lstrip()[:5] == b"%PDF-":
        st = parse_pdf(data)
    elif data[:4] == b"PK\x03\x04":
        st = parse_xlsx(data)
    elif data[:4] == b"\xd0\xcf\x11\xe0":
        raise StatementError("Это старый формат Excel (.xls). Сохраните файл как .xlsx или скачайте выписку в PDF.")
    else:
        for encoding in ("utf-8-sig", "cp1251"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                text = ""
        if not text.lstrip().startswith("1CClientBankExchange"):
            raise StatementError("Неизвестный формат. Подходят PDF, Excel (.xlsx) и 1С (.txt) из приложения Kaspi.")
        st = parse_1c(text)
    if not st.rows:
        raise StatementError("В файле не нашлось операций. Проверьте, что это выписка Kaspi и что в периоде были операции.")
    return st


def row_keys(st):
    """Ключ для каждой строки, чтобы повторная загрузка не создала дублей.

    В выписке нет времени и номера операции, поэтому одинаковые строки одного дня
    различаем порядковым номером: два одинаковых кофе останутся двумя операциями.
    """
    seen = Counter()
    keys = []
    for r in st.rows:
        base = "|".join([st.account, r.date.isoformat(), r.kind, str(r.amount), r.op_type, r.party, r.note])
        keys.append(hashlib.sha256(f"{base}|{seen[base]}".encode()).hexdigest())
        seen[base] += 1
    return keys


# ---------- категории ----------

# Порядок важен: срабатывает первое совпадение. Названия — из DEFAULT_CATEGORIES.
RULES = {
    "expense": [
        ("Социальные отчисления и взносы", r"пенсион|\bопв|\bосмс|\bво?смс|соц\w* отчисл|соцотчисл|медстрах"),
        ("Налоги", r"налог|\bкгд\b|\bугд\b|салық|\bипн\b|\bндс\b"),
        ("Банковские комиссии", r"комисси|commission"),
        ("Погашение кредитов и проценты", r"кредит|рассрочк|погашени|\bзайм|\bloan"),
        ("Зарплата сотрудникам", r"зарплат|заработн|оклад|жалақы"),
        ("Аренда помещения", r"аренд"),
        ("Коммунальные услуги", r"коммунал|алсеко|энергосбыт|водоканал|\bерц\b|теплосет|электроэнерг"),
        ("Связь и интернет", r"beeline|билайн|kcell|\bactiv\b|tele2|теле2|\baltel|алтел|казахтелеком|kazakhtelecom|интернет"),
        ("Топливо", r"\bазс\b|\bазк\b|qazaq ?oil|helios|гелиос|sinooil|gas ?energy|газпромнефть|бензин|топлив"),
        ("Реклама и маркетинг", r"google ?\*? ?ads|facebk|facebook|\bmeta\b|instagram|tiktok|реклам"),
        ("Сайт и онлайн-сервисы", r"\bps\.kz|hoster|vercel|tilda|хостинг|домен"),
        ("Программы и подписки", r"openai|anthropic|adobe|microsoft|google|apple\.com|icloud|canva|figma|подписк"),
        ("Транспорт и доставка", r"yandex\.?go|яндекс\.? ?(?:go|такси|доставк)|indrive|такси|\btaxi|казпочта|kazpost|cdek|сдэк|доставк"),
        ("Страхование", r"страхов"),
        ("Лицензии и госпошлины", r"госпошлин|\begov|лицензи"),
        ("Канцелярия и хозтовары", r"канцеляр|хозтовар"),
    ],
    "income": [
        ("Проценты по депозитам", INTEREST.pattern),
        ("Возврат от поставщиков", r"возврат|refund"),
        ("Субсидии и гранты", r"субсид|грант"),
        ("Кредиты и займы полученные", r"кредит|\bзайм|\bloan"),
        ("Сдача имущества в аренду", r"аренд"),
        ("Оказание услуг", r"за услуг|оказан\w+ услуг"),
        ("Продажи товаров", r"продаж|kaspi ?qr|kaspi ?pay|за товар|kaspi магазин"),
    ],
}


def guess_category(row):
    """Название стандартной категории или None, если уверенности нет."""
    if row.op_type == "withdrawal" and row.kind == "expense":
        return "Вывод денег владельцем"
    if row.op_type == "purchase" and row.kind == "income":
        return "Возврат от поставщиков"
    for name, pattern in RULES[row.kind]:
        if re.search(pattern, row.text):
            return name
    return None
