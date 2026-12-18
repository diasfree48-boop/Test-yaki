"""
Кілт сататын дүкен-бот v34: қазақша + орысша.
Админ функциялары дүкеннің өз батырмаларында (ең төменде, тек сізге көрінеді).
Папкалар: iPhone, Android, PC (бірінші іске қосқанда өзі жасалады). Папканың ішіне папка қосуға болады.

Орнату:   pip install pyTelegramBotAPI flask requests
Іске қосу:
    export BOT_TOKEN="токен"
    export ADMIN_ID="айди"
    python shop_bot_v34.py
"""
# shop bot v34
import html
import os
import json
import re
import sqlite3
import string
import threading
import time
import traceback
from types import SimpleNamespace

from flask import Flask
import requests
import telebot
from telebot.types import (InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb,
                           KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])  # негізгі иесі
ADMIN_EXTRA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "marsmodz_admins.json")
DEFAULT_EXTRA_ADMINS = {8687763362}


def is_admin(uid):
    """Негізгі иесі және файлда сақталған қосымша админдер."""
    if uid == ADMIN_ID:
        return True
    ids = set(DEFAULT_EXTRA_ADMINS)
    try:
        with open(ADMIN_EXTRA_FILE, "r", encoding="utf-8") as f:
            ids.update(int(x) for x in json.load(f))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    return int(uid) in ids


SUPPORT = "@your_username"          # қолдау қызметі
PAY_INFO = "Kaspi: +7 7XX XXX XX XX (Аты-жөні / Имя Фамилия)"   # бастапқы мәтін, кейін ботта өзгертесіз
TOPUP_AMOUNTS = [1000, 3000, 5000, 10000]
MIN_TOPUP = 500
MAX_TOPUP = 1_000_000
# Базаны әрдайым осы .py файл тұрған папкадан ашамыз.
# Осылайша Termux-та қай папкадан іске қоссаң да басқа бос shop.db ашылып кетпейді.
DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shop.db")
DEFAULT_FOLDERS = ["📱 iPhone", "🤖 Android", "💻 PC"]

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
states = {}  # user_id -> {"state": ..., ...}

# ---------- Flask keep-alive (Render) ----------
app = Flask(__name__)


@app.route("/")
@app.route("/health")
def health():
    return "OK", 200


def start_keepalive_server():
    port = int(os.environ.get("PORT", "10000"))

    def _run():
        app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)

    th = threading.Thread(target=_run, daemon=True)
    th.start()


class AdminErrorHandler:
    """Боттағы кез келген қате админге хабарланады (5 секундта бір реттен жиі емес)."""
    last = 0.0

    # интернеттің уақытша үзілуі және маңызсыз Telegram жауаптары: хабарламаймыз
    IGNORE_TEXT = ("query is too old", "message is not modified", "message to delete not found",
                   "message to edit not found")

    def handle(self, exception):
        if isinstance(exception, requests.exceptions.RequestException):
            print("Желі қатесі (бот өзі қайта қосылады):", type(exception).__name__)
            return True
        if any(x in str(exception) for x in self.IGNORE_TEXT):
            return True
        tb = "".join(traceback.format_exception(type(exception), exception, exception.__traceback__))
        print(tb)
        if time.time() - AdminErrorHandler.last > 5:
            AdminErrorHandler.last = time.time()
            try:
                bot.send_message(ADMIN_ID, "⚠️ Ботта қате болды:\n<pre>" + html.escape(tb[-1200:]) + "</pre>")
            except Exception:
                pass
        return True


bot.exception_handler = AdminErrorHandler()

T = {
    "kk": {
        "main": "🏪 <b>Кілт дүкені</b>\n\n⚡ Кілт бірден беріледі 24/7\n🔒 Қауіпсіз төлем\n\n💳 Балансыңыз: <b>{bal} ₸</b>",
        "b_shop": "🛍 Дүкен", "b_topup": "💰 Баланс толтыру", "b_profile": "👤 Профиль",
        "b_keys": "🔑 Менің кілттерім", "b_support": "🆘 Қолдау", "b_lang": "🌐 Тіл", "b_back": "⬅️ Артқа",
        "choose_cat": "🛒 <b>Санатты таңдаңыз:</b>", "no_cats": "Әзірге санат жоқ.",
        "no_prods": "Бұл санатта тауар жоқ.", "choose_prod": "Тауарды таңдаңыз:", "not_found": "Тауар табылмады",
        "card": "📦 <b>{name}</b>\n{descr}\n💵 Бағасы: <b>{price} ₸</b>\n📊 Қоймада: {n} кілт",
        "b_buy": "✅ Сатып алу", "b_buy_many": "🛒 Бірнеше кілт сатып алу",
        "ask_qty": "Қанша кілт сатып алғыңыз келеді? Санын жазыңыз (1–50):",
        "qty_err": "1 мен 50 аралығындағы санды жазыңыз.",
        "multi_confirm": "<b>{name}</b>\nСаны: <b>{qty}</b>\nЖалпы баға: <b>{total} ₸</b>\nСатып алуды растайсыз ба?",
        "b_multi_yes": "✅ Сатып алу", "b_multi_no": "❌ Бас тарту",
        "multi_success": "🎉 <b>{qty} кілт сатып алынды!</b>\n\n{keys}",
        "confirm": "<b>{name}</b> — {price} ₸\nБалансыңыздан шегеріледі. Растайсыз ба?",
        "b_yes": "✅ Иә, сатып алу", "b_no": "❌ Жоқ",
        "success": "🎉 Сатып алу сәтті!\n\nСіздің кілтіңіз:\n<code>{key}</code>",
        "nobal": "Балансыңыз жеткіліксіз.", "nostock": "Кешіріңіз, кілт таусылды.",
        "err": "Қате шықты, қайталап көріңіз.",
        "profile": "👤 <b>Профиль</b>\n\n🆔 ID: <code>{id}</code>\n📅 Тіркелген: {joined}\n💳 Баланс: {bal} ₸\n🛒 Тапсырыс: {orders}\n💸 Жұмсалған: {spent} ₸",
        "no_orders": "Сіз әлі ештеңе сатып алған жоқсыз.", "last_keys": "🔑 <b>Соңғы 10 кілт:</b>\n\n",
        "support": "🆘 Сұрақ болса жазыңыз: {sup}",
        "topup_title": "💰 <b>Баланс толтыру</b>\nКемі {min} ₸. Соманы таңдаңыз:", "b_custom": "✏️ Басқа сома",
        "enter_amount": "Соманы жазыңыз (кемі {min} ₸, көбі {max} ₸):", "min_err": "Соманы {min}–{max} ₸ аралығында, тек санмен жазыңыз.",
        "pay": "Төлейтін сома: <b>{amount} ₸</b>\n\n{pay}\n\nТөлегеннен кейін чектің скриншотын жіберіңіз 📸",
        "got_receipt": "Чек қабылданды. Тексерілген соң баланс толады ⏳",
        "need_flow": "Алдымен /start басып, «Баланс толтыру» бөлімін таңдаңыз.",
        "rejected": "Төлем расталмады. Сұрақ болса қолдауға жазыңыз.",
        "approved": "✅ Балансыңыз {amount} ₸ толықтырылды!", "bal_changed": "Балансыңыз {amount} ₸ өзгертілді.",
        "lang_set": "Тіл таңдалды: Қазақша 🇰🇿",
        "bal_line": "💳 Балансыңыз: <b>{bal} ₸</b>",
        "maint": "🛠 Техникалық жұмыстар жүріп жатыр. Біраз уақыттан кейін қайта кіріңіз.",
    },
    "ru": {
        "main": "🏪 <b>Магазин ключей</b>\n\n⚡ Ключ выдаётся сразу, 24/7\n🔒 Безопасная оплата\n\n💳 Ваш баланс: <b>{bal} ₸</b>",
        "b_shop": "🛍 Магазин", "b_topup": "💰 Пополнить баланс", "b_profile": "👤 Профиль",
        "b_keys": "🔑 Мои ключи", "b_support": "🆘 Поддержка", "b_lang": "🌐 Язык", "b_back": "⬅️ Назад",
        "choose_cat": "🛒 <b>Выберите категорию:</b>", "no_cats": "Пока нет категорий.",
        "no_prods": "В этой категории нет товаров.", "choose_prod": "Выберите товар:", "not_found": "Товар не найден",
        "card": "📦 <b>{name}</b>\n{descr}\n💵 Цена: <b>{price} ₸</b>\n📊 В наличии: {n} ключей",
        "b_buy": "✅ Купить", "b_buy_many": "🛒 Купить несколько ключей",
        "ask_qty": "Сколько ключей хотите купить? Напишите количество (1–50):",
        "qty_err": "Введите число от 1 до 50.",
        "multi_confirm": "<b>{name}</b>\nКоличество: <b>{qty}</b>\nИтого: <b>{total} ₸</b>\nПодтверждаете покупку?",
        "b_multi_yes": "✅ Купить", "b_multi_no": "❌ Отмена",
        "multi_success": "🎉 <b>Куплено ключей: {qty}</b>\n\n{keys}",
        "confirm": "<b>{name}</b> — {price} ₸\nСумма спишется с вашего баланса. Подтверждаете?",
        "b_yes": "✅ Да, купить", "b_no": "❌ Нет",
        "success": "🎉 Покупка успешна!\n\nВаш ключ:\n<code>{key}</code>",
        "nobal": "Недостаточно средств на балансе.", "nostock": "Извините, ключи закончились.",
        "err": "Произошла ошибка, попробуйте ещё раз.",
        "profile": "👤 <b>Профиль</b>\n\n🆔 ID: <code>{id}</code>\n📅 Регистрация: {joined}\n💳 Баланс: {bal} ₸\n🛒 Заказов: {orders}\n💸 Потрачено: {spent} ₸",
        "no_orders": "Вы пока ничего не покупали.", "last_keys": "🔑 <b>Последние 10 ключей:</b>\n\n",
        "support": "🆘 Если есть вопросы, пишите: {sup}",
        "topup_title": "💰 <b>Пополнение баланса</b>\nМинимум {min} ₸. Выберите сумму:", "b_custom": "✏️ Другая сумма",
        "enter_amount": "Напишите сумму (от {min} до {max} ₸):", "min_err": "Напишите сумму числом от {min} до {max} ₸.",
        "pay": "Сумма к оплате: <b>{amount} ₸</b>\n\n{pay}\n\nПосле оплаты отправьте скриншот чека 📸",
        "got_receipt": "Чек получен. Баланс пополнится после проверки ⏳",
        "need_flow": "Сначала нажмите /start и выберите «Пополнить баланс».",
        "rejected": "Оплата не подтверждена. Если есть вопросы, напишите в поддержку.",
        "approved": "✅ Ваш баланс пополнен на {amount} ₸!", "bal_changed": "Ваш баланс изменён на {amount} ₸.",
        "lang_set": "Язык выбран: Русский 🇷🇺",
        "bal_line": "💳 Ваш баланс: <b>{bal} ₸</b>",
        "maint": "🛠 Ведутся технические работы. Зайдите чуть позже.",
    },
}


# ---------- база ----------
def db():
    c = sqlite3.connect(DB_FILE, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def q(sql, args=(), one=False):
    c = db()
    try:
        rows = c.execute(sql, args).fetchall()
        c.commit()
        return (rows[0] if rows else None) if one else rows
    finally:
        c.close()


def ins(sql, args=()):
    c = db()
    try:
        rid = c.execute(sql, args).lastrowid
        c.commit()
        return rid
    finally:
        c.close()


def init_db():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, balance INTEGER DEFAULT 0,
        spent INTEGER DEFAULT 0, orders INTEGER DEFAULT 0, joined TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, parent_id INTEGER DEFAULT 0, update_mode INTEGER DEFAULT 0, color_mode INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY AUTOINCREMENT, cat_id INTEGER,
        name TEXT, price INTEGER, descr TEXT);
    CREATE TABLE IF NOT EXISTS keys(id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER,
        key TEXT, used INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
        product_id INTEGER, key TEXT, price INTEGER, ts TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS topups(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
        amount INTEGER, status TEXT DEFAULT 'pending');
    CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS texts(k TEXT PRIMARY KEY, v TEXT);
    """)
    cols = [r["name"] for r in c.execute("PRAGMA table_info(users)").fetchall()]
    if "lang" not in cols:
        c.execute("ALTER TABLE users ADD COLUMN lang TEXT")
    if "kb" not in cols:
        c.execute("ALTER TABLE users ADD COLUMN kb INTEGER DEFAULT 0")
    ccols = [r["name"] for r in c.execute("PRAGMA table_info(categories)").fetchall()]
    if "parent_id" not in ccols:
        c.execute("ALTER TABLE categories ADD COLUMN parent_id INTEGER DEFAULT 0")
    if "update_mode" not in ccols:
        c.execute("ALTER TABLE categories ADD COLUMN update_mode INTEGER DEFAULT 0")
    if "color_mode" not in ccols:
        c.execute("ALTER TABLE categories ADD COLUMN color_mode INTEGER DEFAULT 0")
        c.execute("UPDATE categories SET color_mode=CASE WHEN update_mode=1 THEN 1 ELSE 0 END")
    if not c.execute("SELECT 1 FROM categories LIMIT 1").fetchone():
        c.executemany("INSERT INTO categories(name) VALUES(?)", [(n,) for n in DEFAULT_FOLDERS])
    c.execute("""UPDATE keys SET used=1
                 WHERE EXISTS (SELECT 1 FROM orders o
                               WHERE o.product_id=keys.product_id AND o.key=keys.key)""")
    c.commit()
    c.close()
    load_overrides()


OV = {}


def load_overrides():
    OV.clear()
    OV.update({r["k"]: r["v"] for r in q("SELECT k, v FROM texts")})


def ensure_user(u):
    q("INSERT OR IGNORE INTO users(id, name) VALUES(?,?)", (u.id, u.full_name))


def get_lang(uid):
    r = q("SELECT lang FROM users WHERE id=?", (uid,), one=True)
    return r["lang"] if r and r["lang"] in T else None


def tmpl(lang, key):
    return OV.get(f"{lang}:{key}") or T[lang][key]


def t(uid, _key, /, **kw):
    lang = get_lang(uid) or "kk"
    try:
        return tmpl(lang, _key).format(**kw)
    except (KeyError, IndexError, ValueError):
        return T[lang][_key].format(**kw)


def maint_on():
    r = q("SELECT v FROM settings WHERE k='maint'", one=True)
    return bool(r and r["v"] == "1")


def set_maint(on):
    q("INSERT OR REPLACE INTO settings(k, v) VALUES('maint', ?)", ("1" if on else "0",))


def maint_text(uid):
    if get_lang(uid):
        return t(uid, "maint")
    return tmpl("kk", "maint") + "\n\n" + tmpl("ru", "maint")


def get_pay_info():
    r = q("SELECT v FROM settings WHERE k='pay_info'", one=True)
    return r["v"] if r and r["v"] else PAY_INFO


def stock(pid):
    return q("""SELECT COUNT(DISTINCT k.key) n FROM keys k
              WHERE k.product_id=? AND k.used=0
              AND NOT EXISTS (
                  SELECT 1 FROM orders o
                  WHERE o.product_id=k.product_id AND o.key=k.key
              )""", (pid,), one=True)["n"]


def cat_path(cid):
    names, guard = [], 0
    while cid and guard < 10:
        c = q("SELECT name, parent_id FROM categories WHERE id=?", (cid,), one=True)
        if not c:
            break
        names.append(c["name"])
        cid = c["parent_id"]
        guard += 1
    return " — ".join(reversed(names))


def category_color(cid):
    row = q("SELECT color_mode FROM categories WHERE id=?", (cid,), one=True)
    return int(row["color_mode"] or 0) if row else 0


def category_style(cid):
    return ("success", "danger", "primary")[category_color(cid)]


def category_updating(cid):
    return category_color(cid) == 1


def color_label(color):
    return ("🟢 Жасыл", "🔴 Қызыл", "🔵 Көк")[color]


def full_name(p):
    path = cat_path(p["cat_id"])
    return f"{path} — {p['name']}" if path else p["name"]


def purchase_many(uid, pid, qty):
    c = db()
    try:
        c.execute("BEGIN IMMEDIATE")
        p = c.execute("SELECT name, price FROM products WHERE id=?", (pid,)).fetchone()
        u = c.execute("SELECT balance FROM users WHERE id=?", (uid,)).fetchone()
        if not p or not u or qty < 1 or qty > 50:
            c.rollback()
            return "error", None
        total = p["price"] * qty
        if u["balance"] < total:
            c.rollback()
            return "nobalance", None
        keys = c.execute(
            """SELECT k.id, k.key FROM keys k
               WHERE k.product_id=? AND k.used=0
               AND NOT EXISTS (SELECT 1 FROM orders o
                               WHERE o.product_id=k.product_id AND o.key=k.key)
               AND NOT EXISTS (SELECT 1 FROM keys k2
                               WHERE k2.product_id=k.product_id AND k2.key=k.key AND k2.id<k.id)
               ORDER BY k.id LIMIT ?""",
            (pid, qty)
        ).fetchall()
        if len(keys) < qty:
            c.rollback()
            return "nostock", None
        c.executemany("UPDATE keys SET used=1 WHERE id=?", [(k["id"],) for k in keys])
        c.execute(
            "UPDATE users SET balance=balance-?, spent=spent+?, orders=orders+? WHERE id=?",
            (total, total, qty, uid)
        )
        c.executemany(
            "INSERT INTO orders(user_id, product_id, key, price) VALUES(?,?,?,?)",
            [(uid, pid, k["key"], p["price"]) for k in keys]
        )
        c.commit()
        return "ok", [k["key"] for k in keys]
    except Exception:
        c.rollback()
        return "error", None
    finally:
        c.close()


def purchase(uid, pid):
    c = db()
    try:
        c.execute("BEGIN IMMEDIATE")
        p = c.execute("SELECT name, price FROM products WHERE id=?", (pid,)).fetchone()
        u = c.execute("SELECT balance FROM users WHERE id=?", (uid,)).fetchone()
        if not p or not u:
            c.rollback()
            return "error", None
        if u["balance"] < p["price"]:
            c.rollback()
            return "nobalance", None
        k = c.execute("""SELECT k.id, k.key FROM keys k
                        WHERE k.product_id=? AND k.used=0
                        AND NOT EXISTS (SELECT 1 FROM orders o
                                        WHERE o.product_id=k.product_id AND o.key=k.key)
                        AND NOT EXISTS (SELECT 1 FROM keys k2
                                        WHERE k2.product_id=k.product_id AND k2.key=k.key AND k2.id<k.id)
                        ORDER BY k.id LIMIT 1""", (pid,)).fetchone()
        if not k:
            c.rollback()
            return "nostock", None
        c.execute("UPDATE keys SET used=1 WHERE id=?", (k["id"],))
        c.execute("UPDATE users SET balance=balance-?, spent=spent+?, orders=orders+1 WHERE id=?",
                  (p["price"], p["price"], uid))
        c.execute("INSERT INTO orders(user_id, product_id, key, price) VALUES(?,?,?,?)",
                  (uid, pid, k["key"], p["price"]))
        c.commit()
        return "ok", k["key"]
    except Exception:
        c.rollback()
        return "error", None
    finally:
        c.close()


# ---------- UI ----------
def kb(*rows):
    m = Kb()
    for r in rows:
        m.row(*r)
    return m


def lang_kb():
    return kb([Btn("🇰🇿 Қазақша", callback_data="lang:kk"), Btn("🇷🇺 Русский", callback_data="lang:ru")])


EDITABLE = [
    ("main", "🏪 Басты мәзір мәтіні"),
    ("b_shop", "Батырма: Дүкен"), ("b_topup", "Батырма: Баланс толтыру"), ("b_profile", "Батырма: Профиль"),
    ("b_keys", "Батырма: Менің кілттерім"), ("b_support", "Батырма: Қолдау"), ("b_lang", "Батырма: Тіл"),
    ("b_back", "Батырма: Артқа"), ("b_buy", "Батырма: Сатып алу"), ("b_custom", "Батырма: Басқа сома"),
    ("choose_cat", "Санат таңдау мәтіні"), ("choose_prod", "Тауар таңдау мәтіні"), ("no_prods", "Бос папка мәтіні"),
    ("card", "Тауар карточкасы"), ("confirm", "Сатып алуды растау мәтіні"), ("success", "Сәтті сатып алу хабары"),
    ("nobal", "Баланс жетпеді хабары"), ("nostock", "Кілт таусылды хабары"),
    ("bal_line", "Баланс жолы (толтыру бетінде)"), ("topup_title", "Баланс толтыру мәтіні"), ("pay", "Төлем нұсқауы мәтіні"),
    ("got_receipt", "Чек қабылданды хабары"), ("approved", "Төлем расталды хабары"),
    ("rejected", "Төлем расталмады хабары"), ("support", "Қолдау мәтіні"),
    ("profile", "Профиль мәтіні"), ("maint", "Техжұмыс хабары"),
]


def to_edit_form(text):
    text = re.sub(r"<b>(.*?)</b>", r"**\1**", text, flags=re.S)
    return re.sub(r"<code>(.*?)</code>", r"`\1`", text, flags=re.S)


def from_edit_form(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text, flags=re.S)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", text, flags=re.S)


def fields_of(template):
    return {f for _, f, _, _ in string.Formatter().parse(template) if f}


def edit_btn(uid, key):
    lang = get_lang(uid) or "kk"
    idx = [k for k, _ in EDITABLE].index(key)
    return Btn("✏️ Осы мәтінді өзгерту", callback_data=f"a:te:{lang}:{idx}")


START_BTN = "🏠 Старт"
SHOP_BTN = "🛍 Дүкен / Магазин"
BAL_BTN = "💰 Баланс"
PROFILE_BTN = "👤 Профиль"
SUPPORT_BTN = "🔔 Қолдау / Поддержка"
LANG_BTN = "🌐 Тіл / Язык"
ADMIN_BTN = "⚙️ Админ панель"
KB_VERSION = 6
MENU_BTNS = {SHOP_BTN: "shop", BAL_BTN: "topup", PROFILE_BTN: "profile",
             SUPPORT_BTN: "support", LANG_BTN: "langmenu", ADMIN_BTN: "a:home"}


def menu_color(key):
    row = q("SELECT v FROM settings WHERE k=?", (f"menu_color:{key}",), one=True)
    try:
        return max(0, min(2, int(row["v"]))) if row else 0
    except (TypeError, ValueError):
        return 0


def menu_style(key):
    return ("success", "danger", "primary")[menu_color(key)]


def start_reply_kb(uid):
    rows = []
    items = [
        ("shop", SHOP_BTN, "shop"),
        ("mykeys", t(uid, "b_keys"), "mykeys"),
        ("profile", PROFILE_BTN, "profile"),
        ("topup", BAL_BTN, "topup"),
        ("support", SUPPORT_BTN, "support"),
        ("langmenu", LANG_BTN, "langmenu"),
    ]
    if is_admin(uid):
        items.append(("admin", ADMIN_BTN, "a:home"))
    for key, label, callback in items:
        row = [Btn(label, callback_data=callback, style=menu_style(key))]
        if is_admin(uid):
            row.append(Btn("🔴🟢🔵", callback_data=f"a:menupalette:{key}"))
        rows.append(row)
    return kb(*rows)


welcome_msg = {}
last_msg = {}


def send_home(chat_id, uid, delete_ids=()):
    remove_msg = bot.send_message(chat_id, "Мәзір жаңартылды.", reply_markup=ReplyKeyboardRemove())
    try:
        bot.delete_message(chat_id, remove_msg.message_id)
    except Exception:
        pass
    home_text = main_text(uid)
    if not isinstance(home_text, str) or not home_text.strip():
        home_text = "🏪 <b>Басты мәзір</b>"
    new = bot.send_message(chat_id, home_text, reply_markup=start_reply_kb(uid))
    for mid in {welcome_msg.get(chat_id), last_msg.get(chat_id), *delete_ids}:
        if mid and mid != new.message_id:
            try:
                bot.delete_message(chat_id, mid)
            except Exception:
                pass
    welcome_msg[chat_id] = new.message_id
    last_msg.pop(chat_id, None)
    q("UPDATE users SET kb=? WHERE id=?", (KB_VERSION, uid))
    return new


def ensure_home(chat_id, uid):
    r = q("SELECT kb FROM users WHERE id=?", (uid,), one=True)
    if r and (r["kb"] or 0) < KB_VERSION and get_lang(uid):
        send_home(chat_id, uid)


def go_home(c, uid):
    chat = c.message.chat.id
    send_home(chat, uid, delete_ids=(c.message.message_id,))
    answer_cb(c.id)


def admin_text():
    status = "🔴 <b>Техжұмыс ҚОСУЛЫ:</b> клиенттер дүкенді көрмейді." if maint_on() else "🟢 <b>Дүкен ашық</b>"
    return f"⚙️ <b>Админ панель</b>\n\n{status}"


def admin_kb(uid):
    return kb([Btn("🟢 Дүкенді ашу (қазір ЖАБЫҚ)" if maint_on() else "🔴 Техжұмыс қосу (дүкенді жабу)",
                   callback_data="a:maint")],
              [Btn("📦 Қалған қорды көру", callback_data="a:stock:0")],
              [Btn("🧾 Сатылған кілттер", callback_data="a:sold:0")],
              [Btn("📜 Клиент тарихы", callback_data="a:history")],
              [Btn("💰 Клиентке баланс қосу", callback_data="a:bal")],
              [Btn("📢 Барлық клиентке хабарлама жіберу", callback_data="a:bcast")],
              [edit_btn(uid, "main"), Btn("📝 Барлық мәтін", callback_data="a:txt")],
              [Btn("💳 Төлем деректерін өзгерту", callback_data="a:pay")],
              *([[Btn("👥 Админ қосу", callback_data="a:addadmin")]] if uid == ADMIN_ID else []),
              [Btn("❌ Жабу", callback_data="menu")])


def back_kb(uid, to="menu"):
    return kb([Btn(t(uid, "b_back"), callback_data=to),
               Btn("🏠 Меню / Мәзір", callback_data="menu")])


def main_text(uid):
    u = q("SELECT balance FROM users WHERE id=?", (uid,), one=True)
    bal = u["balance"] if u else 0
    text = t(uid, "main", bal=bal)
    if is_admin(uid) and maint_on():
        text += "\n\n🔴 <b>Техжұмыс режимі қосулы:</b> клиенттер дүкенді көрмейді."
    return text


def answer_cb(cid, text=None, show_alert=False):
    if cid is None:
        return
    bot.answer_callback_query(cid, text, show_alert=show_alert)


def send_ui(chat_id, text, markup=None, delete_ids=()):
    new = bot.send_message(chat_id, text, reply_markup=markup)
    for mid in {last_msg.get(chat_id), *delete_ids}:
        if mid and mid != new.message_id:
            try:
                bot.delete_message(chat_id, mid)
            except Exception:
                pass
    last_msg[chat_id] = new.message_id
    return new


def show(c, text, markup=None):
    send_ui(c.message.chat.id, text, markup, delete_ids=(c.message.message_id,))
    answer_cb(c.id)


def ui_reply(m, text, reply_markup=None):
    return send_ui(m.chat.id, text, reply_markup)


def ask_receipt(chat_id, uid, amount, delete_id=None):
    states[uid] = {"state": "receipt", "amount": amount}
    send_ui(chat_id, t(uid, "pay", amount=amount, pay=html.escape(get_pay_info())),
            back_kb(uid, "topup"), delete_ids=(delete_id,) if delete_id else ())


def cancel_kb(to):
    return kb([Btn("❌ Бас тарту", callback_data=to)])


# ---------- АДМИН ----------
def parse_line(line):
    parts = line.replace("₸", "").strip().rsplit(None, 1)
    if len(parts) == 2 and parts[1].isdigit() and parts[0].strip():
        return parts[0].strip(), int(parts[1])
    return None


def format_client_history(target_id):
    u = q("SELECT * FROM users WHERE id=?", (target_id,), one=True)
    if not u:
        return None

    topups = q("""SELECT id, amount, status FROM topups
                WHERE user_id=? ORDER BY id DESC LIMIT 10""", (target_id,))
    approved_sum = q("""SELECT COALESCE(SUM(amount), 0) s FROM topups
                      WHERE user_id=? AND status='approved'""", (target_id,), one=True)["s"]

    orders = q("""SELECT o.id, o.key, o.price, o.ts, p.name AS pname, c.name AS cname
                FROM orders o
                LEFT JOIN products p ON p.id=o.product_id
                LEFT JOIN categories c ON c.id=p.cat_id
                WHERE o.user_id=? ORDER BY o.id DESC LIMIT 10""", (target_id,))

    status_map = {
        "approved": "✅ Расталды",
        "rejected": "❌ Бас тартылды",
        "pending": "⏳ Күтуде",
    }

    lines = [
        f"📜 <b>Клиент тарихы</b>",
        f"👤 Аты: <b>{html.escape(u['name'] or 'Белгісіз')}</b>",
        f"🆔 ID: <code>{u['id']}</code>",
        f"📅 Тіркелген: {html.escape(str(u['joined'] or '')[:10])}",
        f"💳 Қазіргі баланс: <b>{u['balance']} ₸</b>",
        f"💰 Расталған толтыру: <b>{approved_sum} ₸</b>",
        f"🛒 Тапсырыс саны: <b>{u['orders']}</b> · Жұмсалған: <b>{u['spent']} ₸</b>",
        "",
        "💳 <b>Соңғы 10 пополнение:</b>",
    ]
    if topups:
        for tp in topups:
            st_lbl = status_map.get(tp["status"], tp["status"])
            lines.append(f"• #{tp['id']} — <b>{tp['amount']} ₸</b> ({st_lbl})")
    else:
        lines.append("• Толтыру жоқ")

    lines.append("")
    lines.append("🔑 <b>Соңғы 10 сатып алу:</b>")
    if orders:
        for o in orders:
            cat_part = f"{o['cname']} — " if o["cname"] else ""
            prod_name = o["pname"] or "Тауар"
            ts_short = html.escape(str(o["ts"] or "")[:16])
            lines.append(
                f"• #{o['id']} {html.escape(cat_part + prod_name)} · <b>{o['price']} ₸</b> ({ts_short})\n"
                f"  <code>{html.escape(o['key'] or '')}</code>"
            )
    else:
        lines.append("• Сатып алу жоқ")

    return "\n".join(lines)


def admin_cb(c, d):
    uid = c.from_user.id
    parts = d.split(":")
    act = parts[1]
    arg = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None
    rest = parts[2:]

    if act == "home":
        states.pop(uid, None)
        show(c, admin_text(), admin_kb(uid))

    elif act == "history":
        states[uid] = {"state": "a_hist"}
        show(
            c,
            "📜 <b>Клиент тарихы</b>\n\nКлиенттің Telegram ID-ін жазыңыз немесе соңғы клиенттер тізімінен таңдаңыз:",
            kb([Btn("👥 Соңғы клиенттер", callback_data="a:users:0")],
               [Btn("❌ Бас тарту", callback_data="a:home")]),
        )

    elif act == "users":
        page = max(0, arg or 0)
        page_size = 8
        total = q("SELECT COUNT(*) n FROM users", one=True)["n"]
        pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, pages - 1)
        users = q("SELECT id, name, balance, spent FROM users ORDER BY id DESC LIMIT ? OFFSET ?",
                  (page_size, page * page_size))
        rows = []
        for u in users:
            nm = (u["name"] or "User").replace("\n", " ")[:22]
            rows.append([Btn(f"{nm} · {u['id']} ({u['balance']}₸)", callback_data=f"a:uhist:{u['id']}:{page}")])
        nav = []
        if page > 0:
            nav.append(Btn("⬅️", callback_data=f"a:users:{page - 1}"))
        if page + 1 < pages:
            nav.append(Btn("➡️", callback_data=f"a:users:{page + 1}"))
        if nav:
            rows.append(nav)
        rows.append([Btn("⬅️ Админ панель", callback_data="a:home")])
        show(c, f"👥 <b>Клиенттер</b> (бет {page + 1}/{pages}, барлығы {total}):", kb(*rows))

    elif act == "uhist":
        target_id = arg
        back_page = int(rest[1]) if len(rest) > 1 and rest[1].isdigit() else 0
        text = format_client_history(target_id)
        if not text:
            return answer_cb(c.id, "Клиент табылмады", show_alert=True)
        show(c, text, kb([Btn("🔄 Жаңарту", callback_data=f"a:uhist:{target_id}:{back_page}")],
                           [Btn("👥 Тізімге оралу", callback_data=f"a:users:{back_page}")],
                           [Btn("⬅️ Админ панель", callback_data="a:home")]))

    elif act == "addadmin":
        if uid != ADMIN_ID:
            return answer_cb(c.id, "Бұл функция тек негізгі иесіне қолжетімді", show_alert=True)
        states[uid] = {"state": "a_addadmin"}
        show(c, "👥 Қосылатын адамның Telegram ID-сін жіберіңіз:", cancel_kb("a:home"))

    elif act == "stock":
        try:
            page = max(0, int(rest[0])) if rest else 0
        except ValueError:
            page = 0
        page_size = 12
        products = q("SELECT * FROM products ORDER BY cat_id, id")
        total_products = len(products)
        total_stock = sum(stock(p["id"]) for p in products)
        start = page * page_size
        selected = products[start:start + page_size]
        if not selected and page > 0:
            page = max(0, (total_products - 1) // page_size)
            start = page * page_size
            selected = products[start:start + page_size]
        lines = [f"📦 <b>Қоймадағы қалған қор</b>",
                 f"Тауар саны: <b>{total_products}</b>",
                 f"Барлық қолжетімді кілт: <b>{total_stock}</b>", ""]
        if selected:
            for p in selected:
                count = stock(p["id"])
                lines.append(f"• {html.escape(full_name(p))} — <b>{count} дана</b>")
        else:
            lines.append("Қоймада тауар жоқ.")
        lines.append(f"\nБет: {page + 1}/{max(1, (total_products + page_size - 1) // page_size)}")
        nav = []
        if page > 0:
            nav.append(Btn("⬅️ Алдыңғы", callback_data=f"a:stock:{page - 1}"))
        if start + page_size < total_products:
            nav.append(Btn("Келесі ➡️", callback_data=f"a:stock:{page + 1}"))
        rows = [nav] if nav else []
        rows.append([Btn("🔄 Жаңарту", callback_data=f"a:stock:{page}")])
        rows.append([Btn("⬅️ Админ панель", callback_data="a:home")])
        show(c, "\n".join(lines), kb(*rows))

    elif act == "sold":
        try:
            page = max(0, int(rest[0])) if rest else 0
        except ValueError:
            page = 0
        page_size = 5
        total = q("SELECT COUNT(*) n FROM orders", one=True)["n"]
        pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, pages - 1)
        rows_data = q("""SELECT o.id, o.user_id, o.product_id, o.key, o.price, o.ts,
                              p.name AS product_name, u.name AS buyer_name
                       FROM orders o
                       LEFT JOIN products p ON p.id=o.product_id
                       LEFT JOIN users u ON u.id=o.user_id
                       ORDER BY o.id ASC LIMIT ? OFFSET ?""",
                     (page_size, page * page_size))
        lines = ["🧾 <b>Сатылған кілттер</b>",
                 f"Барлық сатылған жазба: <b>{total}</b>", ""]
        if rows_data:
            for r in rows_data:
                product_name = html.escape(r["product_name"] or f"Тауар #{r['product_id']}")
                buyer_name = html.escape(r["buyer_name"] or "Аты белгісіз")
                key_value = html.escape(r["key"] or "(кілт бос)")
                lines.append(
                    f"<b>#{r['id']} · {product_name}</b>\n"
                    f"👤 {buyer_name} · ID: <code>{r['user_id']}</code>\n"
                    f"📅 {html.escape(str(r['ts'] or ''))} · 💰 {r['price']} ₸\n"
                    f"🔑 <code>{key_value}</code>"
                )
        else:
            lines.append("Әзірге сатылған кілт жоқ.")
        lines.append(f"\nБет: {page + 1}/{pages}")
        nav = []
        if page > 0:
            nav.append(Btn("⬅️ Алдыңғы", callback_data=f"a:sold:{page - 1}"))
        if (page + 1) < pages:
            nav.append(Btn("Келесі ➡️", callback_data=f"a:sold:{page + 1}"))
        rows = [nav] if nav else []
        page_buttons = [
            Btn((f"[{i + 1}]" if i == page else str(i + 1)), callback_data=f"a:sold:{i}")
            for i in range(pages)
        ]
        for i in range(0, len(page_buttons), 5):
            rows.append(page_buttons[i:i + 5])
        rows.append([Btn("🔄 Жаңарту", callback_data=f"a:sold:{page}")])
        rows.append([Btn("⬅️ Админ панель", callback_data="a:home")])
        show(c, "\n\n".join(lines), kb(*rows))

    elif act == "delkeys":
        pid = arg
        p = q("SELECT * FROM products WHERE id=?", (pid,), one=True)
        if not p:
            return answer_cb(c.id, "Тауар табылмады", show_alert=True)
        keys = q("""SELECT k.id, k.key FROM keys k
                   WHERE k.product_id=? AND k.used=0
                   AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.product_id=k.product_id AND o.key=k.key)
                   ORDER BY k.id ASC LIMIT 50""", (pid,))
        if not keys:
            return show(c, "Қоймада өшіруге болатын кілт жоқ.",
                        kb([Btn("⬅️ Тауарға оралу", callback_data=f"prod:{pid}")]))
        rows = []
        for k in keys:
            label = (k["key"] or "(бос кілт)").replace("\n", " ")
            if len(label) > 32:
                label = label[:29] + "..."
            rows.append([Btn("🗑 " + label, callback_data=f"a:delkeyask:{pid}:{k['id']}")])
        rows.append([Btn("⬅️ Тауарға оралу", callback_data=f"prod:{pid}")])
        show(c, f"🗑 <b>{html.escape(full_name(p))}</b>\nӨшіретін кілтті таңдаңыз (алғашқы 50 кілт):", kb(*rows))

    elif act == "delkeyask":
        if len(rest) < 2 or not rest[1].isdigit():
            return answer_cb(c.id, "Кілт табылмады", show_alert=True)
        pid, kid = int(rest[0]), int(rest[1])
        k = q("""SELECT k.id, k.key FROM keys k WHERE k.id=? AND k.product_id=?
                 AND k.used=0 AND NOT EXISTS
                 (SELECT 1 FROM orders o WHERE o.product_id=k.product_id AND o.key=k.key)""", (kid, pid), one=True)
        if not k:
            return answer_cb(c.id, "Бұл кілт сатылған немесе табылмады", show_alert=True)
        show(c, f"⚠️ Осы кілтті өшіресіз бе?\n<code>{html.escape(k['key'] or '')}</code>",
             kb([Btn("🗑 Иә, өшіру", callback_data=f"a:delkeyyes:{pid}:{kid}"),
                 Btn("❌ Болдырмау", callback_data=f"a:delkeys:{pid}")]))

    elif act == "delkeyyes":
        if len(rest) < 2 or not rest[1].isdigit():
            return answer_cb(c.id, "Кілт табылмады", show_alert=True)
        pid, kid = int(rest[0]), int(rest[1])
        cdb = db()
        cur = cdb.execute("""DELETE FROM keys WHERE id=? AND product_id=? AND used=0
                            AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.product_id=keys.product_id AND o.key=keys.key)""", (kid, pid))
        cdb.commit()
        deleted = cur.rowcount
        cdb.close()
        if not deleted:
            return answer_cb(c.id, "Кілт сатылған немесе табылмады", show_alert=True)
        show(c, f"✅ Кілт өшірілді. Қалған қор: {stock(pid)}",
             kb([Btn("🗑 Тағы кілт өшіру", callback_data=f"a:delkeys:{pid}")],
                [Btn("⬅️ Тауарға оралу", callback_data=f"prod:{pid}")]))

    elif act == "maint":
        set_maint(not maint_on())
        show(c, admin_text(), admin_kb(uid))

    elif act == "folderpalette":
        cid = arg
        cat = q("SELECT * FROM categories WHERE id=?", (cid,), one=True)
        if not cat:
            return answer_cb(c.id, "Папка табылмады", show_alert=True)
        show(c, f"📁 <b>{html.escape(cat['name'])}</b>\nПапка түсін таңдаңыз:",
             kb([Btn("🔴 Қызыл", callback_data=f"a:setfoldercolor:{cid}:1", style="danger"),
                 Btn("🟢 Жасыл", callback_data=f"a:setfoldercolor:{cid}:0", style="success"),
                 Btn("🔵 Көк", callback_data=f"a:setfoldercolor:{cid}:2", style="primary")],
                [Btn("⬅️ Папкаға оралу", callback_data=f"cat:{cid}")]))

    elif act == "setfoldercolor":
        if len(parts) < 4 or not parts[2].isdigit() or parts[3] not in {"0", "1", "2"}:
            return answer_cb(c.id, "Түс таңдалмады", show_alert=True)
        cid, color = int(parts[2]), int(parts[3])
        cat = q("SELECT * FROM categories WHERE id=?", (cid,), one=True)
        if not cat:
            return answer_cb(c.id, "Папка табылмады", show_alert=True)
        q("UPDATE categories SET color_mode=?, update_mode=? WHERE id=?", (color, 1 if color == 1 else 0, cid))
        answer_cb(c.id, f"Түс: {color_label(color)}")
        parent = int(cat["parent_id"] or 0)
        target = "shop" if parent == 0 else f"cat:{parent}"
        return on_cb(SimpleNamespace(from_user=c.from_user, data=target, id=None, message=c.message))

    elif act == "menupalette":
        key = parts[2] if len(parts) > 2 else ""
        allowed = {"shop", "mykeys", "profile", "topup", "support", "langmenu", "admin"}
        if key not in allowed:
            return answer_cb(c.id, "Мәзір батырмасы табылмады", show_alert=True)
        show(c, "Басты мәзір батырмасының түсін таңдаңыз:",
             kb([Btn("🔴 Қызыл", callback_data=f"a:setmenucolor:{key}:1", style="danger"),
                 Btn("🟢 Жасыл", callback_data=f"a:setmenucolor:{key}:0", style="success"),
                 Btn("🔵 Көк", callback_data=f"a:setmenucolor:{key}:2", style="primary")],
                [Btn("⬅️ Басты мәзірге оралу", callback_data="menu")]))

    elif act == "setmenucolor":
        key = parts[2] if len(parts) > 2 else ""
        allowed = {"shop", "mykeys", "profile", "topup", "support", "langmenu", "admin"}
        if key not in allowed or len(parts) < 4 or parts[3] not in {"0", "1", "2"}:
            return answer_cb(c.id, "Мәзір батырмасы табылмады", show_alert=True)
        color = int(parts[3])
        q("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (f"menu_color:{key}", str(color)))
        answer_cb(c.id, f"Түс: {color_label(color)}")
        return send_home(c.message.chat.id, uid, delete_ids=(c.message.message_id,))

    elif act == "delcat":
        cat = q("SELECT * FROM categories WHERE id=?", (arg,), one=True)
        if not cat:
            return answer_cb(c.id, "Папка табылмады / Папка не найдена", show_alert=True)
        back = f"cat:{cat['parent_id']}" if cat["parent_id"] else "shop"
        show(c, f"⚠️ <b>{html.escape(cat['name'])}</b> папкасын жоясыз ба?\n\n"
                "Тек бос папканы жоюға болады. Ішінде тауар немесе ішкі папка болса, алдымен оларды алып тастаңыз.",
             kb([Btn("🗑 Иә, жою", callback_data=f"a:delcat_yes:{arg}"),
                 Btn("❌ Болдырмау", callback_data=back)]))

    elif act == "delcat_yes":
        cat = q("SELECT * FROM categories WHERE id=?", (arg,), one=True)
        if not cat:
            return answer_cb(c.id, "Папка табылмады / Папка не найдена", show_alert=True)
        children = q("SELECT COUNT(*) n FROM categories WHERE parent_id=?", (arg,), one=True)["n"]
        products = q("SELECT COUNT(*) n FROM products WHERE cat_id=?", (arg,), one=True)["n"]
        if children or products:
            return show(c, "❌ Папка бос емес. Алдымен ішіндегі тауарлар мен ішкі папкаларды алып тастаңыз.",
                        kb([Btn("⬅️ Папкаға оралу", callback_data=f"cat:{arg}")]))
        parent = cat["parent_id"] or 0
        q("DELETE FROM categories WHERE id=?", (arg,))
        dest = f"cat:{parent}" if parent else "shop"
        return show(c, "✅ Папка жойылды.", kb([Btn("⬅️ Артқа", callback_data=dest)]))

    elif act == "addcat":
        parent = arg or 0
        states[uid] = {"state": "a_cat", "parent": parent}
        where = f"📁 <b>{html.escape(cat_path(parent))}</b> ішіне\n" if parent else ""
        show(c, f"{where}Жаңа папканың атын жазыңыз:", cancel_kb(f"cat:{parent}" if parent else "shop"))

    elif act == "ap":
        states[uid] = {"state": "a_prods", "cat": arg}
        show(c, f"📁 <b>{html.escape(cat_path(arg))}</b>\n\nУақытын және бағасын жазыңыз:\n\n"
                "<code>1 күн 1500</code>\n\n"
                "Бірнешеу болса, әр жолға біреу:\n"
                "<code>1 күн 1500\n7 күн 5000\n30 күн 12000</code>", cancel_kb(f"cat:{arg}"))

    elif act == "price":
        p = q("SELECT * FROM products WHERE id=?", (arg,), one=True)
        if not p:
            return answer_cb(c.id, "Тауар табылмады")
        states[uid] = {"state": "a_price", "pid": arg}
        show(c, f"<b>{html.escape(full_name(p))}</b>\nҚазіргі баға: {p['price']} ₸\n\n"
                "Жаңа бағасын жазыңыз (тек сан):", cancel_kb(f"prod:{arg}"))

    elif act == "key":
        p = q("SELECT * FROM products WHERE id=?", (arg,), one=True)
        if not p:
            return answer_cb(c.id, "Тауар табылмады")
        states[uid] = {"state": "a_keys", "pid": arg}
        show(c, f"<b>{html.escape(full_name(p))}</b>\nКілттерді жіберіңіз, <b>әр жолға біреу</b>.\n"
                "Көп кілтті бірден қойып жіберуге болады.", cancel_kb(f"prod:{arg}"))

    elif act == "pay":
        states[uid] = {"state": "a_pay"}
        show(c, f"💳 Қазіргі төлем деректері:\n<code>{html.escape(get_pay_info())}</code>\n\n"
                "Жаңасын жазыңыз, клиенттер баланс толтырғанда дәл осыны көреді.\n"
                "Мысалы: <code>Kaspi: +7 777 123 45 67 (Аты-жөні)</code>", cancel_kb("topup"))

    elif act == "rename":
        p = q("SELECT * FROM products WHERE id=?", (arg,), one=True)
        if not p:
            return answer_cb(c.id, "Тауар табылмады")
        states[uid] = {"state": "a_rename", "pid": arg}
        show(c, f"<b>{html.escape(full_name(p))}</b>\nҚазіргі аты: <code>{html.escape(p['name'])}</code>\n\n"
                "Жаңа атын жазыңыз (мысалы: <code>3 сағат</code>):", cancel_kb(f"prod:{arg}"))

    elif act == "bcast":
        states[uid] = {"state": "a_bc"}
        show(c, "📢 Клиенттерге жіберетін хабарды жазыңыз.\n"
                "Мәтін немесе сурет (жазуымен бірге) жіберуге болады.\n\n"
                "Алдымен сізге көрсетемін, сосын растайсыз.", cancel_kb("a:home"))

    elif act == "bccancel":
        states.pop(uid, None)
        show(c, admin_text(), admin_kb(uid))

    elif act == "bcgo":
        st = states.get(uid)
        if not st or st.get("state") != "a_bc_confirm":
            return answer_cb(c.id, "Хабарлама табылмады, қайтадан бастаңыз", show_alert=True)
        states.pop(uid, None)
        answer_cb(c.id)
        send_ui(c.message.chat.id, "⏳ Жіберіліп жатыр...", delete_ids=(c.message.message_id,))
        ok, bad = broadcast(st["chat"], st["mid"])
        send_ui(c.message.chat.id, f"✅ Жіберілді: <b>{ok}</b>\n⚠️ Жетпеді: {bad} (ботты бұғаттағандар)",
                kb([Btn("⚙️ Панель", callback_data="a:home")]))

    elif act == "txt":
        if not rest:
            return show(c, "✏️ Қай тілдегі мәтінді өзгертесіз?",
                        kb([Btn("🇰🇿 Қазақша", callback_data="a:txt:kk"), Btn("🇷🇺 Русский", callback_data="a:txt:ru")],
                           [Btn("⬅️ Артқа", callback_data="a:home")]))
        lang = rest[0]
        rows = [[Btn(label, callback_data=f"a:te:{lang}:{i}")] for i, (_, label) in enumerate(EDITABLE)]
        rows.append([Btn("⬅️ Артқа", callback_data="a:txt")])
        show(c, f"✏️ <b>Мәтіндер ({'Қазақша' if lang == 'kk' else 'Русский'})</b>\nӨзгерткіңіз келетінін таңдаңыз:",
             kb(*rows))

    elif act in ("te", "tr"):
        lang, idx = rest[0], int(rest[1])
        key, label = EDITABLE[idx]
        if act == "tr":
            q("DELETE FROM texts WHERE k=?", (f"{lang}:{key}",))
            load_overrides()
        states[uid] = {"state": "a_te", "lang": lang, "key": key, "idx": idx}
        hint = ""
        if not key.startswith("b_"):
            hint = ("\n\n• <code>**мәтін**</code> — қалың әріп\n• <code>`мәтін`</code> — көшіруге ыңғайлы әріп")
        fields = sorted(fields_of(T[lang][key]))
        if fields:
            hint += "\n• Мына белгілерді өзгертпей қалдырыңыз: " + ", ".join("{" + f + "}" for f in fields)
        show(c, f"✏️ <b>{label}</b> ({'Қазақша' if lang == 'kk' else 'Русский'})\n\nҚазіргі мәтін:\n"
                f"<code>{html.escape(to_edit_form(tmpl(lang, key)), quote=False)}</code>{hint}\n\nЖаңасын жазыңыз:",
             kb([Btn("↩️ Бастапқыға қайтару", callback_data=f"a:tr:{lang}:{idx}")],
                [Btn("❌ Бас тарту", callback_data=f"a:txt:{lang}")]))

    elif act == "rncat":
        cat = q("SELECT * FROM categories WHERE id=?", (arg,), one=True)
        if not cat:
            return answer_cb(c.id, "Папка табылмады")
        states[uid] = {"state": "a_rncat", "cid": arg}
        show(c, f"📁 <b>{html.escape(cat['name'])}</b>\n\nЖаңа атын жазыңыз:", cancel_kb(f"cat:{arg}"))

    elif act == "bal":
        states[uid] = {"state": "a_bal1"}
        show(c, "Клиенттің Telegram ID-ін жазыңыз (сан):", cancel_kb("a:home"))

    else:
        answer_cb(c.id)


def broadcast(chat, mid):
    ok = bad = 0
    for r in q("SELECT id FROM users WHERE id<>?", (ADMIN_ID,)):
        uid = r["id"]
        markup = kb([Btn(t(uid, "b_shop"), callback_data="shop")])
        for attempt in range(2):
            try:
                bot.copy_message(uid, chat, mid, reply_markup=markup)
                ok += 1
                break
            except Exception as e:
                if "429" in str(e) and attempt == 0:
                    time.sleep(3)
                    continue
                bad += 1
                break
        time.sleep(0.05)
    return ok, bad


def admin_flow(m):
    return is_admin(m.from_user.id) and states.get(m.from_user.id, {}).get("state", "").startswith("a_")


def admin_text_step(m):
    uid = m.from_user.id
    st = states[uid]
    s = st["state"]
    text = (m.text or "").strip()

    if s == "a_hist":
        if not text.isdigit() or len(text) > 20:
            return ui_reply(m, "ID тек сандардан тұруы керек. Қайта жазыңыз:", cancel_kb("a:home"))
        target_id = int(text)
        hist = format_client_history(target_id)
        if not hist:
            return ui_reply(
                m,
                "Мұндай клиент табылмады (ол ботқа әлі кірмеген).",
                kb([Btn("👥 Соңғы клиенттер", callback_data="a:users:0")],
                   [Btn("⬅️ Админ панель", callback_data="a:home")]),
            )
        states.pop(uid, None)
        return ui_reply(
            m,
            hist,
            kb([Btn("🔄 Жаңарту", callback_data=f"a:uhist:{target_id}:0")],
               [Btn("📜 Басқа клиентті қарау", callback_data="a:history")],
               [Btn("⬅️ Админ панель", callback_data="a:home")]),
        )

    elif s == "a_addadmin":
        if uid != ADMIN_ID:
            states.pop(uid, None)
            return ui_reply(m, "Бұл әрекетке рұқсат жоқ.")
        if not text.isdigit() or len(text) > 20:
            return ui_reply(m, "ID тек сандардан тұруы керек. Қайта жіберіңіз:", cancel_kb("a:home"))
        new_id = int(text)
        if new_id == ADMIN_ID:
            states.pop(uid, None)
            return ui_reply(m, "Бұл адам негізгі админ болып тұр.", kb([Btn("⚙️ Панель", callback_data="a:home")]))
        try:
            with open(ADMIN_EXTRA_FILE, "r", encoding="utf-8") as f:
                ids = {int(x) for x in json.load(f)}
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            ids = set()
        ids.add(new_id)
        with open(ADMIN_EXTRA_FILE, "w", encoding="utf-8") as f:
            json.dump(sorted(ids), f)
        states.pop(uid, None)
        return ui_reply(m, f"✅ Админ қосылды. ID: <code>{new_id}</code>",
                        kb([Btn("⚙️ Админ панель", callback_data="a:home")]))

    elif s == "a_cat":
        parent = st.get("parent", 0)
        new_id = ins("INSERT INTO categories(name, parent_id) VALUES(?,?)", (text, parent))
        states.pop(uid, None)
        ui_reply(m, f"✅ Папка қосылды: <b>{html.escape(text)}</b>\n\n"
                        "Тауар қосу үшін папканы ашыңыз.",
                     reply_markup=kb([Btn("📂 Жаңа папканы ашу", callback_data=f"cat:{new_id}")],
                                     [Btn("⬅️ Артқа", callback_data=f"cat:{parent}" if parent else "shop")]))

    elif s == "a_prods":
        ok = bad = 0
        for line in text.split("\n"):
            if not line.strip():
                continue
            parsed = parse_line(line)
            if parsed:
                ins("INSERT INTO products(cat_id, name, price, descr) VALUES(?,?,?,?)",
                    (st["cat"], parsed[0], parsed[1], ""))
                ok += 1
            else:
                bad += 1
        if not ok:
            return ui_reply(m, "Түсінбедім 🤔 Былай жазыңыз:\n<code>1 күн 1500</code>",
                                reply_markup=cancel_kb(f"cat:{st['cat']}"))
        states.pop(uid, None)
        msg = f"✅ {ok} тауар қосылды."
        if bad:
            msg += f"\n⚠️ {bad} жол түсініксіз болды, өткізіп жіберілді."
        msg += "\n\nКілт қосу үшін папканы ашып, тауарды басыңыз."
        ui_reply(m, msg, reply_markup=kb([Btn("➕ Тағы тауар", callback_data=f"a:ap:{st['cat']}")],
                                             [Btn("📁 Папкаға өту", callback_data=f"cat:{st['cat']}")]))

    elif s == "a_price":
        if not text.replace("₸", "").strip().isdigit():
            return ui_reply(m, "Тек сан жазыңыз. Мысал: 5000", cancel_kb(f"prod:{st['pid']}"))
        price = int(text.replace("₸", "").strip())
        q("UPDATE products SET price=? WHERE id=?", (price, st["pid"]))
        states.pop(uid, None)
        ui_reply(m, f"✅ Баға өзгертілді: <b>{price} ₸</b>",
                     reply_markup=kb([Btn("⬅️ Тауарға оралу", callback_data=f"prod:{st['pid']}")]))

    elif s == "a_keys":
        keys = [k.strip() for k in text.split("\n") if k.strip()]
        c = db()
        c.executemany("INSERT INTO keys(product_id, key) VALUES(?,?)", [(st["pid"], k) for k in keys])
        c.commit()
        c.close()
        states.pop(uid, None)
        ui_reply(m, f"✅ {len(keys)} кілт қосылды. Қалдық: {stock(st['pid'])}",
                     reply_markup=kb([Btn("➕ Тағы кілт", callback_data=f"a:key:{st['pid']}")],
                                     [Btn("⬅️ Тауарға оралу", callback_data=f"prod:{st['pid']}")]))

    elif s == "a_pay":
        q("INSERT OR REPLACE INTO settings(k, v) VALUES('pay_info', ?)", (text,))
        states.pop(uid, None)
        ui_reply(m, f"✅ Төлем деректері өзгертілді:\n<code>{html.escape(text)}</code>",
                     reply_markup=kb([Btn("⬅️ Баланс толтыру", callback_data="topup")]))

    elif s == "a_rename":
        q("UPDATE products SET name=? WHERE id=?", (text, st["pid"]))
        states.pop(uid, None)
        ui_reply(m, f"✅ Аты өзгертілді: <b>{html.escape(text)}</b>",
                 kb([Btn("⬅️ Тауарға оралу", callback_data=f"prod:{st['pid']}")]))

    elif s == "a_te":
        key, lang = st["key"], st["lang"]
        new = text[:40] if key.startswith("b_") else from_edit_form(text)
        back = cancel_kb(f"a:txt:{lang}")
        allowed = fields_of(T[lang][key])
        try:
            used = fields_of(new)
        except ValueError:
            return ui_reply(m, "❌ { } жақшалары дұрыс емес. Жақшаны тек {bal} сияқты белгілер үшін қолданыңыз.", back)
        if used - allowed:
            return ui_reply(m, "❌ Бұл мәтінде мына белгілер болмауы керек: "
                            + ", ".join("{" + f + "}" for f in sorted(used - allowed)), back)
        try:
            new.format(**{f: "x" for f in allowed})
        except (ValueError, KeyError, IndexError):
            return ui_reply(m, "❌ { } жақшалары дұрыс емес. Жақшаны тек {bal} сияқты белгілер үшін қолданыңыз.", back)
        q("INSERT OR REPLACE INTO texts(k, v) VALUES(?, ?)", (f"{lang}:{key}", new))
        load_overrides()
        states.pop(uid, None)
        ui_reply(m, "✅ Мәтін өзгертілді.", kb([Btn("✏️ Тағы өзгерту", callback_data=f"a:txt:{lang}")],
                                              [Btn("⚙️ Панель", callback_data="a:home")]))

    elif s == "a_rncat":
        q("UPDATE categories SET name=? WHERE id=?", (text, st["cid"]))
        states.pop(uid, None)
        ui_reply(m, f"✅ Папка аты өзгертілді: <b>{html.escape(text)}</b>",
                 kb([Btn("⬅️ Папкаға оралу", callback_data=f"cat:{st['cid']}")]))

    elif s == "a_bal1":
        if not (text.isdigit() and len(text) <= 15):
            return ui_reply(m, "ID сан болуы керек.", cancel_kb("a:home"))
        st.update(state="a_bal2", target=int(text))
        ui_reply(m, "Қанша ₸ қосасыз? (алу үшін минус жазыңыз, мысалы -500)", reply_markup=cancel_kb("a:home"))

    elif s == "a_bal2":
        if not (text.lstrip("-").isdigit() and len(text.lstrip("-")) <= 9):
            return ui_reply(m, "Санмен жазыңыз (ең көбі 9 таңбалы сан).", cancel_kb("a:home"))
        target = st["target"]
        states.pop(uid, None)
        if not q("SELECT 1 FROM users WHERE id=?", (target,)):
            return ui_reply(m, "Мұндай клиент табылмады (ол ботқа әлі кірмеген).",
                                reply_markup=kb([Btn("⚙️ Панель", callback_data="a:home")]))
        q("UPDATE users SET balance=balance+? WHERE id=?", (int(text), target))
        ui_reply(m, "✅ Баланс өзгертілді.", reply_markup=kb([Btn("⚙️ Панель", callback_data="a:home")]))
        try:
            send_ui(target, t(target, "bal_changed", amount=text), back_kb(target))
        except Exception:
            pass


# ---------- техжұмыс қақпасы ----------
ALL_TYPES = ["text", "photo", "document", "video", "audio", "voice", "sticker", "contact", "location"]


@bot.message_handler(content_types=ALL_TYPES, func=lambda m: maint_on() and not is_admin(m.from_user.id))
def maint_msg(m):
    ui_reply(m, maint_text(m.from_user.id))


@bot.callback_query_handler(func=lambda c: maint_on() and not is_admin(c.from_user.id))
def maint_cb(c):
    answer_cb(c.id, maint_text(c.from_user.id), show_alert=True)


# ---------- командалар ----------
@bot.message_handler(commands=["start", "admin"])
@bot.message_handler(func=lambda m: m.text == START_BTN)
def start(m):
    uid = m.from_user.id
    states.pop(uid, None)
    ensure_user(m.from_user)
    try:
        bot.delete_message(m.chat.id, m.message_id)
    except Exception:
        pass
    if not get_lang(uid):
        return send_ui(m.chat.id, "🌐 Тілді таңдаңыз / Выберите язык:", lang_kb())
    send_home(m.chat.id, uid)


@bot.message_handler(func=lambda m: m.text in MENU_BTNS)
def menu_button(m):
    uid = m.from_user.id
    if m.text == ADMIN_BTN and not is_admin(uid):
        return
    states.pop(uid, None)
    ensure_user(m.from_user)
    on_cb(SimpleNamespace(from_user=m.from_user, data=MENU_BTNS[m.text], id=None,
                          message=SimpleNamespace(chat=m.chat, message_id=None)))


# ---------- мәтін ағындары ----------
def bc_flow(m):
    return is_admin(m.from_user.id) and states.get(m.from_user.id, {}).get("state") in ("a_bc", "a_bc_confirm")


@bot.message_handler(content_types=["text", "photo", "video", "document"], func=bc_flow)
def bc_draft(m):
    uid = m.from_user.id
    n = q("SELECT COUNT(*) n FROM users WHERE id<>?", (ADMIN_ID,), one=True)["n"]
    states[uid] = {"state": "a_bc_confirm", "mid": m.message_id, "chat": m.chat.id}
    send_ui(m.chat.id, f"👆 Осы хабарлама <b>{n}</b> клиентке жіберіледі. Жібересіз бе?",
            kb([Btn("✅ Жіберу", callback_data="a:bcgo")],
               [Btn("❌ Бас тарту", callback_data="a:bccancel")]))


@bot.message_handler(content_types=["text"],
                     func=lambda m: states.get(m.from_user.id, {}).get("state") == "buy_qty")
def buy_qty_text(m):
    uid = m.from_user.id
    st = states.get(uid, {})
    raw = (m.text or "").strip()
    if not raw.isdigit() or not 1 <= int(raw) <= 50:
        return ui_reply(m, t(uid, "qty_err"), cancel_kb(f"prod:{st.get('pid', 0)}"))
    pid, qty = st["pid"], int(raw)
    p = q("SELECT * FROM products WHERE id=?", (pid,), one=True)
    if not p:
        states.pop(uid, None)
        return ui_reply(m, t(uid, "not_found"), back_kb(uid, "shop"))
    available = stock(pid)
    if qty > available:
        return ui_reply(m, t(uid, "nostock") + f"\nҚолжетімді саны / В наличии: <b>{available}</b>",
                        cancel_kb(f"prod:{pid}"))
    states[uid] = {"state": "buy_qty_confirm", "pid": pid, "qty": qty}
    ui_reply(m, t(uid, "multi_confirm", name=html.escape(full_name(p)), qty=qty,
                  total=p["price"] * qty),
             kb([Btn(t(uid, "b_multi_yes"), callback_data=f"okmulti:{pid}:{qty}")],
                [Btn(t(uid, "b_multi_no"), callback_data=f"prod:{pid}")]))


@bot.message_handler(content_types=["text"], func=admin_flow)
def admin_text_handler(m):
    admin_text_step(m)


@bot.message_handler(content_types=["text"],
                     func=lambda m: states.get(m.from_user.id, {}).get("state") == "amount")
def amount_custom(m):
    uid = m.from_user.id
    txt = m.text.strip()
    if not (txt.isdigit() and len(txt) <= 9 and MIN_TOPUP <= int(txt) <= MAX_TOPUP):
        return ui_reply(m, t(uid, "min_err", min=MIN_TOPUP, max=MAX_TOPUP), back_kb(uid, "topup"))
    ask_receipt(m.chat.id, uid, int(txt))


@bot.message_handler(content_types=["photo"])
def got_photo(m):
    uid = m.from_user.id
    st = states.get(uid)
    if not st or st.get("state") != "receipt":
        return send_ui(m.chat.id, t(uid, "need_flow"), back_kb(uid))
    amount = st["amount"]
    states.pop(uid, None)
    tid = ins("INSERT INTO topups(user_id, amount) VALUES(?,?)", (uid, amount))
    bot.send_photo(
        ADMIN_ID, m.photo[-1].file_id,
        caption=f"💰 Толтыру #{tid}\n👤 {html.escape(m.from_user.full_name)} "
                f"(id <code>{uid}</code>)\nСома: <b>{amount} ₸</b>",
        reply_markup=kb([Btn("✅ Растау", callback_data=f"tok:{tid}"),
                         Btn("❌ Бас тарту", callback_data=f"tno:{tid}")]))
    send_ui(m.chat.id, t(uid, "got_receipt"), back_kb(uid))


# ---------- батырмалар ----------
@bot.callback_query_handler(func=lambda c: True)
def on_cb(c):
    uid, d = c.from_user.id, c.data
    ensure_user(c.from_user)
    ensure_home(c.message.chat.id, uid)
    is_admin_user = is_admin(uid)

    if d.startswith("a:"):
        if not is_admin_user:
            return answer_cb(c.id, "Рұқсат жоқ")
        return admin_cb(c, d)

    if states.get(uid, {}).get("state", "").startswith("a_"):
        states.pop(uid, None)

    if d.startswith("lang:"):
        q("UPDATE users SET lang=? WHERE id=?", (d.split(":")[1], uid))
        answer_cb(c.id, t(uid, "lang_set"))
        return send_home(c.message.chat.id, uid, delete_ids=(c.message.message_id,))

    if d == "langmenu":
        return show(c, "🌐 Тілді таңдаңыз / Выберите язык:", lang_kb())

    if d == "menu":
        states.pop(uid, None)
        go_home(c, uid)

    elif d == "shop":
        cats = q("SELECT * FROM categories WHERE COALESCE(parent_id,0)=0 ORDER BY id")
        if not cats and not is_admin_user:
            return show(c, t(uid, "no_cats"), back_kb(uid))
        rows = []
        for x in cats:
            row = [Btn(x["name"], callback_data=f"cat:{x['id']}", style=category_style(x["id"]))]
            if is_admin_user:
                row.append(Btn("🔴🟢🔵", callback_data=f"a:folderpalette:{x['id']}"))
            rows.append(row)
            if is_admin_user:
                rows.append([Btn("🗑 Папканы жою", callback_data=f"a:delcat:{x['id']}")])
        if is_admin_user:
            rows.append([Btn("➕ Папка қосу", callback_data="a:addcat:0")])
            rows.append([edit_btn(uid, "choose_cat")])
        rows.append([Btn(t(uid, "b_back"), callback_data="menu"),
                     Btn("🏠 Меню / Мәзір", callback_data="menu")])
        show(c, t(uid, "choose_cat"), kb(*rows))

    elif d.startswith("cat:"):
        cid = int(d.split(":")[1])
        cat = q("SELECT * FROM categories WHERE id=?", (cid,), one=True)
        if not cat:
            return show(c, t(uid, "no_prods"), back_kb(uid, "shop"))
        subs = q("SELECT * FROM categories WHERE parent_id=? ORDER BY id", (cid,))
        prods = q("SELECT * FROM products WHERE cat_id=? ORDER BY id", (cid,))
        back = f"cat:{cat['parent_id']}" if cat["parent_id"] else "shop"
        if not subs and not prods and not is_admin_user:
            return show(c, t(uid, "no_prods"), back_kb(uid, back))
        rows = []
        for sub in subs:
            row = [Btn(sub["name"], callback_data=f"cat:{sub['id']}", style=category_style(sub["id"]))]
            if is_admin_user:
                row.append(Btn("🔴🟢🔵", callback_data=f"a:folderpalette:{sub['id']}"))
            rows.append(row)
            if is_admin_user:
                rows.append([Btn("🗑 Папканы жою", callback_data=f"a:delcat:{sub['id']}")])
        for p in prods:
            n = stock(p["id"])
            label = f"{p['name']} — {p['price']} ₸"
            label += f" · 🔑{n}" if is_admin_user else ("" if n else " ❌")
            button_style = category_style(p["cat_id"])
            rows.append([Btn(label, callback_data=f"prod:{p['id']}", style=button_style)])
        if is_admin_user:
            rows.append([Btn("➕ Папка қосу", callback_data=f"a:addcat:{cid}"),
                         Btn("➕ Тауар қосу", callback_data=f"a:ap:{cid}")])
            rows.append([Btn("✏️ Папка атын өзгерту", callback_data=f"a:rncat:{cid}")])
            rows.append([edit_btn(uid, "choose_prod")])
        rows.append([Btn(t(uid, "b_back"), callback_data=back),
                     Btn("🏠 Меню / Мәзір", callback_data="menu")])
        head = f"📁 <b>{html.escape(cat_path(cid))}</b>\n"
        show(c, head + (t(uid, "choose_prod") if (subs or prods) else t(uid, "no_prods")), kb(*rows))

    elif d.startswith("prod:"):
        pid = int(d.split(":")[1])
        p = q("SELECT * FROM products WHERE id=?", (pid,), one=True)
        if not p:
            return answer_cb(c.id, t(uid, "not_found"))
        n = stock(pid)
        descr = f"\n{html.escape(p['descr'])}\n" if p["descr"] else ""
        updating = category_updating(p["cat_id"])
        text = t(uid, "card", name=html.escape(full_name(p)), descr=descr, price=p["price"], n=n)
        if updating and not is_admin_user:
            text += "\n\n🔴 <b>Бұл тауарға жаңарту жүріп жатыр.</b> Жаңарту аяқталғанша сатып алу уақытша қолжетімсіз."
        rows = []
        if n and not updating:
            rows.append([Btn(t(uid, "b_buy"), callback_data=f"buy:{pid}")])
            rows.append([Btn(t(uid, "b_buy_many"), callback_data=f"buyqty:{pid}")])
        if is_admin_user:
            rows.append([Btn("💲 Бағасын өзгерту", callback_data=f"a:price:{pid}"),
                         Btn("✏️ Атын өзгерту", callback_data=f"a:rename:{pid}")])
            rows.append([Btn("🔑 Кілт қосу", callback_data=f"a:key:{pid}"),
                         Btn("🗑 Кілт өшіру", callback_data=f"a:delkeys:{pid}")])
        rows.append([Btn(t(uid, "b_back"), callback_data=f"cat:{p['cat_id']}"),
                     Btn("🏠 Меню / Мәзір", callback_data="menu")])
        show(c, text, kb(*rows))

    elif d.startswith("buyqty:"):
        pid = int(d.split(":")[1])
        p = q("SELECT * FROM products WHERE id=?", (pid,), one=True)
        if not p:
            return answer_cb(c.id, t(uid, "not_found"), show_alert=True)
        if category_updating(p["cat_id"]):
            return show(c, "🔴 Бұл тауарға жаңарту жүріп жатыр. Жаңарту аяқталғанша сатып алу уақытша қолжетімсіз.", back_kb(uid, f"prod:{pid}"))
        available = stock(pid)
        if available < 1:
            return show(c, t(uid, "nostock"), back_kb(uid, f"prod:{pid}"))
        states[uid] = {"state": "buy_qty", "pid": pid}
        return show(c, t(uid, "ask_qty") + f"\n📦 Қоймада / В наличии: <b>{available}</b>",
                    cancel_kb(f"prod:{pid}"))

    elif d.startswith("okmulti:"):
        parts = d.split(":")
        if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            return answer_cb(c.id, t(uid, "err"), show_alert=True)
        pid, qty = int(parts[1]), int(parts[2])
        p = q("SELECT * FROM products WHERE id=?", (pid,), one=True)
        if not p:
            return answer_cb(c.id, t(uid, "not_found"), show_alert=True)
        if category_updating(p["cat_id"]):
            return show(c, "🔴 Бұл тауарға жаңарту жүріп жатыр. Жаңарту аяқталғанша сатып алу уақытша қолжетімсіз.", back_kb(uid, f"prod:{pid}"))
        st = states.get(uid, {})
        if st.get("state") != "buy_qty_confirm" or st.get("pid") != pid or st.get("qty") != qty:
            return answer_cb(c.id, t(uid, "err"), show_alert=True)
        states.pop(uid, None)
        status, keys = purchase_many(uid, pid, qty)
        if status == "ok":
            keys_text = "\n\n".join(f"{i}. <code>{html.escape(k)}</code>" for i, k in enumerate(keys, 1))
            return show(c, t(uid, "multi_success", qty=len(keys), keys=keys_text),
                        back_kb(uid, f"prod:{pid}"))
        if status == "nobalance":
            return show(c, t(uid, "nobal"),
                        kb([Btn(t(uid, "b_topup"), callback_data="topup")],
                           [Btn(t(uid, "b_back"), callback_data=f"prod:{pid}")]))
        if status == "nostock":
            return show(c, t(uid, "nostock"), back_kb(uid, f"prod:{pid}"))
        return show(c, t(uid, "err"), back_kb(uid, f"prod:{pid}"))

    elif d.startswith("buy:"):
        pid = int(d.split(":")[1])
        p = q("SELECT * FROM products WHERE id=?", (pid,), one=True)
        if not p:
            return answer_cb(c.id, t(uid, "not_found"), show_alert=True)
        if category_updating(p["cat_id"]):
            return show(c, "🔴 Бұл тауарға жаңарту жүріп жатыр. Жаңарту аяқталғанша сатып алу уақытша қолжетімсіз.", back_kb(uid, f"prod:{pid}"))
        show(c, t(uid, "confirm", name=html.escape(full_name(p)), price=p["price"]),
             kb([Btn(t(uid, "b_yes"), callback_data=f"ok:{pid}"), Btn(t(uid, "b_no"), callback_data=f"prod:{pid}")]))

    elif d.startswith("ok:"):
        pid = int(d.split(":")[1])
        p = q("SELECT * FROM products WHERE id=?", (pid,), one=True)
        if not p:
            return answer_cb(c.id, t(uid, "not_found"), show_alert=True)
        if category_updating(p["cat_id"]):
            return show(c, "🔴 Бұл тауарға жаңарту жүріп жатыр. Жаңарту аяқталғанша сатып алу уақытша қолжетімсіз.", back_kb(uid, f"prod:{pid}"))
        status, key = purchase(uid, pid)
        if status == "ok":
            show(c, t(uid, "success", key=html.escape(key)), back_kb(uid, f"prod:{pid}"))
        elif status == "nobalance":
            show(c, t(uid, "nobal"),
                 kb([Btn(t(uid, "b_topup"), callback_data="topup")],
                    [Btn(t(uid, "b_back"), callback_data=f"prod:{pid}")]))
        elif status == "nostock":
            show(c, t(uid, "nostock"), back_kb(uid, "shop"))
        else:
            show(c, t(uid, "err"), back_kb(uid))

    elif d == "profile":
        u = q("SELECT * FROM users WHERE id=?", (uid,), one=True)
        show(c, t(uid, "profile", id=u["id"], joined=u["joined"][:10], bal=u["balance"],
                  orders=u["orders"], spent=u["spent"]),
             kb([Btn(t(uid, "b_back"), callback_data="menu")]))

    elif d == "mykeys":
        rows = q("""SELECT o.key, o.ts, p.name, c.name AS cat FROM orders o
                    JOIN products p ON p.id=o.product_id LEFT JOIN categories c ON c.id=p.cat_id
                    WHERE o.user_id=? ORDER BY o.id DESC LIMIT 10""", (uid,))
        if not rows:
            return show(c, t(uid, "no_orders"), back_kb(uid))
        show(c, t(uid, "last_keys") + "\n\n".join(
            f"{html.escape((r['cat'] + ' — ') if r['cat'] else '')}{html.escape(r['name'])} ({r['ts'][:10]})\n"
            f"<code>{html.escape(r['key'])}</code>" for r in rows), back_kb(uid))

    elif d == "support":
        mk = back_kb(uid)
        if is_admin_user:
            mk = kb([edit_btn(uid, "support")], [Btn(t(uid, "b_back"), callback_data="menu")])
        show(c, t(uid, "support", sup=SUPPORT), mk)

    elif d == "topup":
        states.pop(uid, None)
        rows = [[Btn(f"{a} ₸", callback_data=f"amt:{a}") for a in TOPUP_AMOUNTS[i:i + 2]]
                for i in range(0, len(TOPUP_AMOUNTS), 2)]
        rows.append([Btn(t(uid, "b_custom"), callback_data="amt:custom")])
        bal = q("SELECT balance FROM users WHERE id=?", (uid,), one=True)["balance"]
        text = t(uid, "bal_line", bal=bal) + "\n\n" + t(uid, "topup_title", min=MIN_TOPUP)
        if is_admin_user:
            text += f"\n\n💳 Клиентке көрінетін төлем деректері:\n<code>{html.escape(get_pay_info())}</code>"
            rows.append([Btn("✏️ Төлем деректерін өзгерту", callback_data="a:pay")])
            rows.append([edit_btn(uid, "topup_title")])
        rows.append([Btn(t(uid, "b_back"), callback_data="menu")])
        show(c, text, kb(*rows))

    elif d.startswith("amt:"):
        val = d.split(":")[1]
        answer_cb(c.id)
        if val == "custom":
            states[uid] = {"state": "amount"}
            send_ui(c.message.chat.id, t(uid, "enter_amount", min=MIN_TOPUP, max=MAX_TOPUP), back_kb(uid, "topup"),
                    delete_ids=(c.message.message_id,))
        else:
            ask_receipt(c.message.chat.id, uid, int(val), c.message.message_id)

    elif d.startswith(("tok:", "tno:")):
        if not is_admin_user:
            return answer_cb(c.id, "Рұқсат жоқ")
        act, tid = d.split(":")
        tp = q("SELECT * FROM topups WHERE id=?", (int(tid),), one=True)
        if not tp or tp["status"] != "pending":
            return answer_cb(c.id, "Өңделіп қойған")
        if act == "tno":
            q("UPDATE topups SET status='rejected' WHERE id=?", (tp["id"],))
            send_ui(tp["user_id"], t(tp["user_id"], "rejected"), back_kb(tp["user_id"]))
            note = "\n\n❌ Бас тартылды"
        else:
            q("UPDATE topups SET status='approved' WHERE id=?", (tp["id"],))
            q("UPDATE users SET balance=balance+? WHERE id=?", (tp["amount"], tp["user_id"]))
            send_ui(tp["user_id"], t(tp["user_id"], "approved", amount=tp["amount"]),
                    back_kb(tp["user_id"]))
            note = "\n\n✅ Расталды"
        bot.edit_message_caption(c.message.caption + note, c.message.chat.id, c.message.message_id)
        answer_cb(c.id)

    else:
        answer_cb(c.id)


if __name__ == "__main__":
    init_db()
    start_keepalive_server()
    try:
        bot.set_my_commands([telebot.types.BotCommand("start", "🏠 Басты мәзір / Главное меню")])
    except Exception:
        pass
    print("Бот іске қосылды...")
    bot.infinity_polling()
