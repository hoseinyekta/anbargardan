import inspect
import logging
import os
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime
from functools import wraps

from balethon import Client
from balethon.conditions import private
from balethon.objects import InlineKeyboard, ReplyKeyboard

# بارگذاری متغیرهای محیطی از فایل .env (در صورت وجود)
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# ───────────────────────────────────────────────
# تنظیمات
# ───────────────────────────────────────────────
# توکن نباید در کد هاردکد شود؛ آن را از متغیر محیطی BOT_TOKEN بخوانید
# (نمونه را در فایل .env.example ببینید).
TOKEN = os.environ.get("BOT_TOKEN")
if not TOKEN:
    raise SystemExit(
        "❌ متغیر محیطی BOT_TOKEN تنظیم نشده است. "
        "یک فایل .env بسازید و توکن ربات را در آن قرار دهید."
    )

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(BASE_DIR, "warehouse_v2.db")

DEFAULT_CATEGORY = "عمومی"
IN_STOCK = "داخل انبار"
OUT = "خارج شده"

NONE_WORDS = {"ندارد"}
CANCEL_WORDS = {"/cancel", "لغو", "انصراف"}
MAX_BUTTONS = 20
MAX_MESSAGE_LEN = 3800
MAX_INPUT_LEN = 200

MENU = "__main_menu__"          # نشانهٔ «منوی اصلی» برای تابع send
MENU_TITLE = "🏠 منوی اصلی:"
MENU_BUTTON = "📋 نمایش منو"     # دکمهٔ دائمی پایین صفحه

# (callback_data, متن دکمه) — هم برای ساخت منو و هم برای نمایش دکمهٔ انتخاب‌شده
MENU_ITEMS = [
    ("menu_out", "📤 ثبت خروج وسیله"),
    ("menu_in", "📥 ثبت ورود وسیله"),
    ("menu_search", "🔍 جستجو و وضعیت وسیله"),
    ("menu_list", "📋 لیست همه وسایل"),
    ("menu_categories", "📂 لیست بر اساس دسته"),
    ("menu_outside", "⚠️ وسایل خارج شده"),
    ("menu_add", "➕ افزودن وسیله جدید"),
]
MENU_LABELS = dict(MENU_ITEMS)

DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
# کتابخانه‌های شبکه آدرس کامل (شامل توکن) را در لاگ می‌نویسند؛ فقط هشدارها را نشان بده.
for _noisy in ("httpx", "httpcore", "balethon"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
log = logging.getLogger("warehouse")


# ───────────────────────────────────────────────
# لیست اموال پیش‌فرض (هر ردیف یک واحد است)
# ───────────────────────────────────────────────
DEFAULT_ITEMS = [
    ("پارچه گلبهی", "عمومی"),
    ("کوچک پارچه زرد", "عمومی"),
    ("پارچه سبز کم رنگ", "عمومی"),
    ("پارچه طلایی", "عمومی"),
    ("پارچه کالباسی", "عمومی"),
    ("پارچه بنفش", "عمومی"),
    ("پارچه زرد", "عمومی"),
    ("پارچه سبز", "عمومی"),
    ("پارچه سبز کم رنگ", "عمومی"),
    ("پارچه قرمز", "عمومی"),
    ("پارچه آبی کم رنگ", "عمومی"),
    ("تور سبز", "عمومی"),
    ("تور سفید", "عمومی"),
    ("تور رنگارنگ", "عمومی"),
    ("پارچه آبی", "عمومی"),
    ("پارچه زرشکی روشن", "عمومی"),
    ("پارچه صورتی", "عمومی"),
    ("پارچه بزرگ مشکی", "عمومی"),
    ("پارچه کوچک مشکی", "عمومی"),
    ("پارچه مخمل مشکی", "عمومی"),
    ("کتیبه با ارتفاع بلند و اکلیل های طلایی باز این چه شور است و...", "عمومی"),
    ("کتیبه ولادت پیامبر", "عمومی"),
    ("کتیبه دهه فجر", "عمومی"),
    ("کتیبه این عشق پربهاست به عالم نمی دهم و...", "عمومی"),
    ("کتیبه ولادت پیامبر", "عمومی"),
    ("کتیبه مناسب غدیر", "عمومی"),
    ("کتیبه اسلام علیک يا حسین شهید", "عمومی"),
    ("کتیبه به مجلس عزای امام حسین خوش آمدید", "عمومی"),
    ("کتیبه محرم خیلی بلند و بزرگ", "عمومی"),
    ("کتیبه يا ابوالفضل العباس کوچک", "عمومی"),
    ("کتیبه بزرگ يا ابوالفضل العباس", "عمومی"),
    ("کتیبه ولادت امام مهدی", "عمومی"),
    ("کتیبه اسلام علیک یا فاطمه الزهرا", "عمومی"),
    ("کتیبه ولادت امام علی", "عمومی"),
    ("کتیبه کوچک اسلام علیک یا فاطمه الزهرا", "عمومی"),
    ("کتیبه کوچک امام رضا", "عمومی"),
    ("کتیبه اسلام علیک یا رقیه", "عمومی"),
    ("کتیبه یا رقیه بنت الحسین", "عمومی"),
    ("کتیبه اسلام علیک یا ابوالفضل العباس", "عمومی"),
    ("کتیبه عکس امام مجتبی", "عمومی"),
    ("پرچم یاابوالفضل العباس", "عمومی"),
    ("پرچم یا حضرت علی اصغر با شکل", "عمومی"),
    ("پرچم اسلام علیک یا صاحب الزمان", "عمومی"),
    ("پرچم ما منتظر منتقم فاطمه هستیم", "عمومی"),
    ("پرچم ولادت امام علی", "عمومی"),
    ("پرچم یا حسین مظلوم", "عمومی"),
    ("پرچم یا فاطمه الزهرا", "عمومی"),
    ("پرچم اللهم عجل لولیک الفرج", "عمومی"),
    ("پرچم لبیک یا مهدی", "عمومی"),
    ("پرچم بزرگ ایران", "عمومی"),
    ("پرچم بزرگ دهه فاطمیه", "عمومی"),
    ("پرچم دهه فاطمیه", "عمومی"),
    ("پرچم این حسین کیست که عالم همه دیوانه اوست", "عمومی"),
    ("پارچه بزرگ ایران حسین تا ابد پیروز است", "عمومی"),
    ("پلاستیک سربند", "عمومی"),
    ("پر خادمی", "عمومی"),
    ("پرچم یازهرا", "عمومی"),
    ("پارچه آجرک الله", "عمومی"),
    ("توپ فوتبال دستی", "وسایل اردویی"),
    ("توپ پینگ‌پنگ", "وسایل اردویی"),
    ("توپ ابری", "وسایل اردویی"),
    ("توپ بسکتبال", "وسایل اردویی"),
    ("تلمبه", "وسایل اردویی"),
    ("توپ والیبال", "وسایل اردویی"),
    ("مانع فوتبالی", "وسایل اردویی"),
    ("تور والیبال", "وسایل اردویی"),
    ("چوب بستنی", "وسایل اردویی"),
    ("نخ نامرئی", "وسایل اردویی"),
    ("کش ماست", "وسایل اردویی"),
    ("شامپو سر", "وسایل اردویی"),
    ("چشم‌بند", "وسایل اردویی"),
    ("جا دستمال کاغذی", "وسایل اردویی"),
    ("نی", "وسایل اردویی"),
    ("لیوان طلقی کوچک", "وسایل اردویی"),
    ("لیوان طلقی کوچک", "وسایل اردویی"),
    ("سیخ کباب", "وسایل اردویی"),
    ("بنر استفاده شده", "وسایل اردویی"),
    ("بنر نوجوانان", "وسایل اردویی"),
    ("یه کیسه توپ پلاستیکی استخری پر از توپ", "وسایل اردویی"),
    ("قاب عکس", "وسایل هیئتی"),
    ("ساتن زرد", "وسایل هیئتی"),
    ("چند تا پارچه ساتن به رنگ‌های آبی، سبز لیمویی و صورتی سرخابی", "وسایل هیئتی"),
    ("سربند", "وسایل هیئتی"),
    ("سربند", "وسایل هیئتی"),
    ("پلاک شهدا + کارت ملی مربوطه", "وسایل هیئتی"),
    ("یه پلاستیک شرشره سبز و قرمز", "وسایل هیئتی"),
    ("میکرو ماکرو", "بازی فکری"),
    ("تبانی", "بازی فکری"),
    ("رکب", "بازی فکری"),
    ("جالیز", "بازی فکری"),
    ("سرجوخه", "بازی فکری"),
    ("استوژیت", "بازی فکری"),
    ("کودتا پلاس", "بازی فکری"),
    ("گربه‌های انفجاری", "بازی فکری"),
    ("زیرخاکی", "بازی فکری"),
    ("جاده ادویه", "بازی فکری"),
    ("کریو", "بازی فکری"),
    ("پیشروبات", "بازی فکری"),
]


# ───────────────────────────────────────────────
# ابزارهای کمکی
# ───────────────────────────────────────────────
class BusinessError(Exception):
    """خطایی که متن آن مستقیماً به کاربر نمایش داده می‌شود."""


def clean_name(text):
    """نام قابل ذخیره: حروف عربی به فارسی و فاصله‌های اضافی حذف می‌شود."""
    text = text.replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه")
    return " ".join(text.split())


def normalize(text):
    """کلید جستجو: علاوه بر clean_name، نیم‌فاصله و ارقام فارسی/عربی هم یکسان می‌شوند."""
    text = text.replace("\u200c", " ").replace("\u200f", "").replace("\u200e", "")
    return clean_name(text).translate(DIGITS)


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def who(username):
    return username or "نامشخص"


def split_text(text, limit=MAX_MESSAGE_LEN):
    """متن‌های طولانی را به چند پیام قابل ارسال تقسیم می‌کند."""
    if len(text) <= limit:
        return [text]
    chunks, current, current_len = [], [], 0
    for line in text.splitlines(True):
        if current and current_len + len(line) > limit:
            chunks.append("".join(current))
            current, current_len = [], 0
        if len(line) > limit:
            if current:
                chunks.append("".join(current))
                current, current_len = [], 0
            chunks.extend(line[i:i + limit] for i in range(0, len(line), limit))
        else:
            current.append(line)
            current_len += len(line)
    if current:
        chunks.append("".join(current))
    return chunks


async def reply_raw(target, text, markup=None):
    """ارسال پیام در همان چت، بدون نقل‌قول از پیام قبلی."""
    client = getattr(target, "client", None)
    chat = getattr(target, "chat", None)
    if client is not None and chat is not None:
        return await client.send_message(chat.id, text, markup)
    if markup is not None:
        return await target.reply(text, markup)
    return await target.reply(text)


async def send(target, text, markup=None):
    """ارسال متن (در صورت طولانی بودن در چند پیام)؛ کیبورد فقط روی پیام آخر.

    منوی اصلی همیشه در پیام جداگانه می‌آید تا با کلیک روی آن، متن گزارش‌ها پاک نشود.
    """
    if markup is MENU:
        if text != MENU_TITLE:
            await send(target, text)
        await reply_raw(target, MENU_TITLE, main_menu())
        return
    chunks = split_text(text)
    for index, chunk in enumerate(chunks):
        is_last = index == len(chunks) - 1
        await reply_raw(target, chunk, markup if (is_last and markup is not None) else None)


async def consume_click(target, label):
    """دکمه‌های پیام کلیک‌شده را حذف می‌کند و فقط گزینهٔ انتخاب‌شده را نشان می‌دهد."""
    try:
        await target.edit_text(label)
    except Exception:
        log.warning("ویرایش پیام انجام نشد؛ تلاش برای حذف پیام", exc_info=True)
        try:
            await target.delete()
        except Exception:
            log.warning("حذف پیام هم انجام نشد", exc_info=True)
        return
    try:
        await target.edit_reply_markup(InlineKeyboard())
    except Exception:
        pass  # اگر ویرایش متن دکمه‌ها را برداشته باشد، این مرحله لازم نیست


def guard(get_target):
    """هر خطای پیش‌بینی‌شده را به کاربر نشان می‌دهد و خطای غیرمنتظره را لاگ می‌کند."""
    def decorator(func):
        accepted = set(inspect.signature(func).parameters)

        @wraps(func)
        async def wrapper(*args, **kwargs):
            # فقط آرگومان‌هایی که هندلر تعریف کرده را عبور می‌دهیم (مثلاً client را نادیده می‌گیریم)
            kwargs = {k: v for k, v in kwargs.items() if k in accepted}
            event = args[0] if args else next(iter(kwargs.values()))
            target = get_target(event)
            try:
                await func(*args, **kwargs)
            except BusinessError as error:
                user_states.pop(_user_id_of(event), None)
                await send(target, f"❌ {error}", MENU)
            except Exception:
                log.exception("خطای غیرمنتظره")
                user_states.pop(_user_id_of(event), None)
                await send(target, "❌ خطایی رخ داد. لطفاً دوباره تلاش کنید.", MENU)
        return wrapper
    return decorator


def _user_id_of(event):
    author = getattr(event, "author", None)
    return getattr(author, "id", None)


# ───────────────────────────────────────────────
# دیتابیس SQLite
# ───────────────────────────────────────────────
def connect():
    conn = sqlite3.connect(DB_FILE, isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db_read():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def db_write():
    """تراکنش یکپارچه: یا همه تغییرات ذخیره می‌شوند، یا هیچ‌کدام."""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def init_db():
    with db_write() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                search_key TEXT UNIQUE NOT NULL,
                category_id INTEGER NOT NULL REFERENCES categories(id),
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'داخل انبار',
                holder TEXT,
                event TEXT,
                checkout_at TEXT,
                checkout_by TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL REFERENCES items(id),
                type TEXT NOT NULL CHECK (type IN ('out', 'in')),
                holder TEXT,
                event TEXT,
                note TEXT NOT NULL DEFAULT '',
                user_id INTEGER,
                username TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
    refresh_search_keys()
    load_default_items()


def refresh_search_keys():
    """کلید جستجوی ردیف‌های قدیمی را با قانون یکسان‌سازی فعلی هماهنگ می‌کند."""
    with db_write() as conn:
        for row in conn.execute("SELECT id, name, search_key FROM items").fetchall():
            key = normalize(row["name"])
            if key != row["search_key"]:
                conn.execute("UPDATE OR IGNORE items SET search_key = ? WHERE id = ?", (key, row["id"]))


def build_default_items():
    """نام‌های تکراری را شماره‌گذاری می‌کند تا هر واحد جدا ثبت شود."""
    counter = {}
    result = []
    for name, category in DEFAULT_ITEMS:
        counter[name] = counter.get(name, 0) + 1
        final_name = name if counter[name] == 1 else f"{name} ({counter[name]})"
        result.append((final_name, category))
    return result


def get_or_create_category(conn, name):
    conn.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (name,))
    row = conn.execute("SELECT id FROM categories WHERE name = ?", (name,)).fetchone()
    return row["id"]


def load_default_items():
    added = 0
    with db_write() as conn:
        for name, category in build_default_items():
            category_id = get_or_create_category(conn, category)
            cursor = conn.execute(
                "INSERT OR IGNORE INTO items (name, search_key, category_id) VALUES (?, ?, ?)",
                (name, normalize(name), category_id),
            )
            added += cursor.rowcount
    if added:
        log.info("%d وسیله جدید به انبار اضافه شد.", added)


def search_items(query, status=None):
    sql = (
        "SELECT i.id, i.name, i.status, i.holder, c.name AS category "
        "FROM items i JOIN categories c ON c.id = i.category_id "
        "WHERE instr(i.search_key, ?) > 0"
    )
    params = [normalize(query)]
    if status:
        sql += " AND i.status = ?"
        params.append(status)
    sql += f" ORDER BY i.name LIMIT {MAX_BUTTONS + 1}"
    with db_read() as conn:
        return conn.execute(sql, params).fetchall()


def get_item(item_id):
    with db_read() as conn:
        return conn.execute(
            "SELECT i.*, c.name AS category FROM items i "
            "JOIN categories c ON c.id = i.category_id WHERE i.id = ?",
            (item_id,),
        ).fetchone()


def get_history(item_id):
    with db_read() as conn:
        return conn.execute(
            "SELECT type, holder, event, note, username, created_at "
            "FROM transactions WHERE item_id = ? ORDER BY id DESC",
            (item_id,),
        ).fetchall()


def list_items(category_id=None, status=None):
    sql = (
        "SELECT i.id, i.name, i.status, i.holder, i.event, i.checkout_at, "
        "c.name AS category FROM items i JOIN categories c ON c.id = i.category_id "
        "WHERE 1 = 1"
    )
    params = []
    if category_id is not None:
        sql += " AND i.category_id = ?"
        params.append(category_id)
    if status is not None:
        sql += " AND i.status = ?"
        params.append(status)
    sql += " ORDER BY c.name, i.name"
    with db_read() as conn:
        return conn.execute(sql, params).fetchall()


def list_categories():
    with db_read() as conn:
        return conn.execute(
            "SELECT id, name FROM categories c "
            "WHERE EXISTS (SELECT 1 FROM items i WHERE i.category_id = c.id) "
            "ORDER BY name"
        ).fetchall()


def checkout_item(item_id, holder, event, note, user_id, username):
    with db_write() as conn:
        item = conn.execute(
            "SELECT name, status, holder FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if item is None:
            raise BusinessError("این وسیله پیدا نشد.")
        if item["status"] != IN_STOCK:
            raise BusinessError(
                f"«{item['name']}» هم‌اکنون خارج از انبار است"
                f" و به {item['holder'] or 'نامشخص'} تحویل داده شده است."
            )
        timestamp = now_str()
        cursor = conn.execute(
            "UPDATE items SET status = ?, holder = ?, event = ?, checkout_at = ?, checkout_by = ? "
            "WHERE id = ? AND status = ?",
            (OUT, holder, event, timestamp, who(username), item_id, IN_STOCK),
        )
        if cursor.rowcount == 0:
            raise BusinessError("وضعیت این وسیله هم‌زمان تغییر کرد. دوباره تلاش کنید.")
        conn.execute(
            "INSERT INTO transactions (item_id, type, holder, event, note, user_id, username, created_at) "
            "VALUES (?, 'out', ?, ?, ?, ?, ?, ?)",
            (item_id, holder, event, note, user_id, who(username), timestamp),
        )
    return item["name"]


def checkin_item(item_id, note, user_id, username):
    with db_write() as conn:
        item = conn.execute(
            "SELECT name, status, holder, event FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if item is None:
            raise BusinessError("این وسیله پیدا نشد.")
        if item["status"] != OUT:
            raise BusinessError(f"«{item['name']}» از قبل داخل انبار است.")
        timestamp = now_str()
        cursor = conn.execute(
            "UPDATE items SET status = ?, holder = NULL, event = NULL, "
            "checkout_at = NULL, checkout_by = NULL WHERE id = ? AND status = ?",
            (IN_STOCK, item_id, OUT),
        )
        if cursor.rowcount == 0:
            raise BusinessError("وضعیت این وسیله هم‌زمان تغییر کرد. دوباره تلاش کنید.")
        conn.execute(
            "INSERT INTO transactions (item_id, type, holder, event, note, user_id, username, created_at) "
            "VALUES (?, 'in', ?, ?, ?, ?, ?, ?)",
            (item_id, item["holder"], item["event"], note, user_id, who(username), timestamp),
        )
    return item["name"]


def item_name_exists(name):
    with db_read() as conn:
        return conn.execute(
            "SELECT 1 FROM items WHERE search_key = ?", (normalize(name),)
        ).fetchone() is not None


def add_item(name, category, description, user_id, username):
    name = clean_name(name)
    category = clean_name(category)
    with db_write() as conn:
        key = normalize(name)
        exists = conn.execute("SELECT 1 FROM items WHERE search_key = ?", (key,)).fetchone()
        if exists:
            raise BusinessError(
                "وسیله‌ای با این نام قبلاً ثبت شده است. "
                "اگر واحد دیگری از همین وسیله است، نام آن را با شماره متمایز کنید. مثلاً «سربند (۳)»."
            )
        category_id = get_or_create_category(conn, category)
        conn.execute(
            "INSERT INTO items (name, search_key, category_id, description) VALUES (?, ?, ?, ?)",
            (name, key, category_id, description),
        )
    return name


# ───────────────────────────────────────────────
# قالب‌بندی متن‌ها
# ───────────────────────────────────────────────
def status_icon(status):
    return "✅" if status == IN_STOCK else "⚠️"


def item_line(row):
    holder = f" | {row['holder']}" if row["status"] == OUT and row["holder"] else ""
    return f"{status_icon(row['status'])} {row['name']}{holder}"


def format_grouped_list(rows, title):
    if not rows:
        return "📭 هیچ وسیله‌ای برای نمایش وجود ندارد."
    lines = [title, "─" * 25]
    current_category = None
    for row in rows:
        if row["category"] != current_category:
            current_category = row["category"]
            lines.append(f"\n📂 {current_category}:")
        lines.append(f"  {item_line(row)}")
    return "\n".join(lines)


def format_outside(rows):
    if not rows:
        return "✅ همه وسایل داخل انبار هستند."
    lines = ["⚠️ وسایل خارج از انبار:", "─" * 25]
    for row in rows:
        lines.append(
            f"📤 {row['name']} [{row['category']}]\n"
            f"   👤 تحویل: {row['holder'] or 'نامشخص'}\n"
            f"   🎉 مراسم: {row['event'] or 'نامشخص'}\n"
            f"   📅 تاریخ خروج: {row['checkout_at'] or 'نامشخص'}\n"
        )
    return "\n".join(lines)


def format_history_line(index, row):
    kind = "📥 ورود به انبار" if row["type"] == "in" else "📤 خروج از انبار"
    parts = [kind]
    if row["holder"]:
        parts.append(f"تحویل: {row['holder']}")
    if row["event"]:
        parts.append(f"مراسم: {row['event']}")
    if row["note"]:
        parts.append(f"توضیح: {row['note']}")
    parts.append(f"توسط: {who(row['username'])}")
    return f"{index}. " + " | ".join(parts) + f"\n   📅 {row['created_at']}"


def format_details(item, history):
    lines = [
        f"{status_icon(item['status'])} وضعیت وسیله: {item['name']}",
        "─" * 25,
        f"🔹 نام: {item['name']}",
        f"🔹 دسته: {item['category']}",
        f"🔹 توضیحات: {item['description'] or 'ندارد'}",
        f"🔹 وضعیت فعلی: {item['status']}",
    ]
    if item["status"] == OUT:
        lines += [
            f"🔹 تحویل به: {item['holder'] or 'نامشخص'}",
            f"🔹 مراسم: {item['event'] or 'نامشخص'}",
            f"🔹 تاریخ خروج: {item['checkout_at'] or 'نامشخص'}",
            f"🔹 ثبت‌کننده خروج: {who(item['checkout_by'])}",
        ]
    lines += ["", "📜 تاریخچه تراکنش‌ها:", "─" * 25]
    if history:
        lines += [format_history_line(i, row) for i, row in enumerate(history, 1)]
    else:
        lines.append("تراکنشی ثبت نشده است.")
    return "\n".join(lines)


def short_label(text, limit=50):
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ───────────────────────────────────────────────
# منوها
# ───────────────────────────────────────────────
def main_menu():
    return InlineKeyboard(*[[(label, data)] for data, label in MENU_ITEMS])


def bottom_keyboard():
    """دکمهٔ دائمی پایین صفحه (کنار کادر تایپ)."""
    return ReplyKeyboard([MENU_BUTTON])


def results_keyboard(rows, prefix):
    buttons = [
        [(short_label(f"{status_icon(r['status'])} {r['name']}"), f"{prefix}:{r['id']}")]
        for r in rows
    ]
    buttons.append([("❌ انصراف", "menu_back")])
    return InlineKeyboard(*buttons)


def categories_keyboard():
    buttons = [[(short_label(f"📂 {c['name']}"), f"cat:{c['id']}")] for c in list_categories()]
    buttons.append([("🔙 بازگشت", "menu_back")])
    return InlineKeyboard(*buttons)


# ───────────────────────────────────────────────
# ربات
# ───────────────────────────────────────────────
bot = Client(TOKEN)

# وضعیت گفتگوی هر کاربر: {user_id: {"flow": ..., "step": ..., "data": {...}}}
user_states = {}

# تنظیمات مرحله جستجو برای هر جریان
SEARCH_CONFIG = {
    "out": (
        IN_STOCK,
        "out_pick",
        "📤 ثبت خروج وسیله از انبار\n\n🔹 نام وسیله‌ای که خارج می‌شود را وارد کنید:\n(بخشی از نام هم کافی است)",
    ),
    "in": (
        OUT,
        "in_pick",
        "📥 ثبت ورود وسیله به انبار\n\n🔹 نام وسیله‌ای که برگشته را وارد کنید:\n(فقط وسایل خارج‌شده نمایش داده می‌شوند)",
    ),
    "search": (
        None,
        "view",
        "🔍 جستجو و وضعیت وسیله\n\n🔹 نام وسیله را وارد کنید:\n(بخشی از نام هم کافی است)",
    ),
}


def set_state(user_id, flow, step, **data):
    user_states[user_id] = {"flow": flow, "step": step, "data": data}


# ───── مراحل متنی ─────
async def step_search(message, state, text):
    status_filter, prefix, _ = SEARCH_CONFIG[state["flow"]]
    if not text:
        await send(message, "❌ لطفاً نام یا بخشی از نام وسیله را وارد کنید.")
        return
    rows = search_items(text, status_filter)
    if not rows:
        await send(
            message,
            "🔍 هیچ وسیله‌ای با این عبارت پیدا نشد.\nعبارت دیگری وارد کنید یا با «/cancel» لغو کنید.",
        )
        return
    if len(rows) > MAX_BUTTONS:
        await send(
            message,
            f"🔍 بیش از {MAX_BUTTONS} نتیجه پیدا شد. لطفاً عبارت دقیق‌تری وارد کنید.",
        )
        return
    await send(message, f"🔍 {len(rows)} نتیجه پیدا شد. یکی را انتخاب کنید:", results_keyboard(rows, prefix))


async def step_out_holder(message, state, text):
    if not text:
        await send(message, "❌ نام تحویل‌گیرنده نمی‌تواند خالی باشد. دوباره وارد کنید:")
        return
    state["data"]["holder"] = text
    state["step"] = "event"
    await send(message, "🎉 نام مراسم یا رویداد را وارد کنید:\n(مثلاً: دوره ۱۸ مراسم ولادت امام رضا)")


async def step_out_event(message, state, text):
    if not text:
        await send(message, "❌ نام مراسم نمی‌تواند خالی باشد. دوباره وارد کنید:")
        return
    state["data"]["event"] = text
    state["step"] = "note"
    await send(message, "📝 توضیح اختیاری را وارد کنید (یا «ندارد» بنویسید):")


async def step_out_note(message, state, text):
    data = state["data"]
    note = "" if text in NONE_WORDS else text
    user_states.pop(message.author.id, None)
    name = checkout_item(
        data["item_id"], data["holder"], data["event"], note,
        message.author.id, message.author.username,
    )
    await send(
        message,
        f"📤 خروج وسیله با موفقیت ثبت شد!\n\n"
        f"🔹 نام: {name}\n"
        f"🔹 تحویل به: {data['holder']}\n"
        f"🔹 مراسم: {data['event']}\n"
        f"📝 توضیح: {note or 'ندارد'}\n\n"
        f"⚠️ وضعیت: خارج از انبار",
        MENU,
    )


async def step_in_note(message, state, text):
    data = state["data"]
    note = "" if text in NONE_WORDS else text
    user_states.pop(message.author.id, None)
    name = checkin_item(data["item_id"], note, message.author.id, message.author.username)
    await send(
        message,
        f"📥 ورود وسیله به انبار با موفقیت ثبت شد!\n\n"
        f"🔹 نام: {name}\n"
        f"✅ وضعیت: داخل انبار\n"
        f"📝 توضیح: {note or 'ندارد'}",
        MENU,
    )


async def step_add_name(message, state, text):
    if not text:
        await send(message, "❌ نام وسیله نمی‌تواند خالی باشد. دوباره وارد کنید:")
        return
    if item_name_exists(text):
        await send(
            message,
            "❌ وسیله‌ای با این نام قبلاً ثبت شده است.\n"
            "اگر واحد دیگری از همین وسیله است، نام را با شماره متمایز کنید (مثلاً «سربند 3») و دوباره بنویسید:",
        )
        return
    rows = list_categories()
    names = " | ".join(r["name"] for r in rows) or DEFAULT_CATEGORY
    state["data"]["name"] = clean_name(text)
    state["step"] = "category"
    await send(
        message,
        f"📝 دسته‌بندی وسیله را وارد کنید.\n(دسته‌های موجود: {names})\nیا یک دسته جدید بنویسید:",
    )


async def step_add_category(message, state, text):
    if not text:
        await send(message, "❌ دسته‌بندی نمی‌تواند خالی باشد. دوباره وارد کنید:")
        return
    state["data"]["category"] = text
    state["step"] = "description"
    await send(message, "📝 توضیحات وسیله را وارد کنید (یا «ندارد» بنویسید):")


async def step_add_description(message, state, text):
    data = state["data"]
    description = "" if text in NONE_WORDS else text
    user_states.pop(message.author.id, None)
    name = add_item(data["name"], data["category"], description, message.author.id, message.author.username)
    await send(
        message,
        f"✅ وسیله جدید با موفقیت ثبت شد!\n\n"
        f"🔹 نام: {name}\n"
        f"🔹 دسته: {data['category']}\n"
        f"🔹 وضعیت: داخل انبار",
        MENU,
    )


TEXT_STEPS = {
    ("out", "search"): step_search,
    ("in", "search"): step_search,
    ("search", "search"): step_search,
    ("out", "holder"): step_out_holder,
    ("out", "event"): step_out_event,
    ("out", "note"): step_out_note,
    ("in", "note"): step_in_note,
    ("add", "name"): step_add_name,
    ("add", "category"): step_add_category,
    ("add", "description"): step_add_description,
}


# ───── پیام‌های متنی ─────
@bot.on_message(private)
@guard(lambda message: message)
async def handle_message(message):
    user_id = message.author.id
    text = (message.text or "").strip()

    if text == "/start":
        user_states.pop(user_id, None)
        first_name = message.author.first_name or ""
        await reply_raw(
            message,
            f"👋 سلام {first_name}!\n\n"
            f"🤖 به ربات مدیریت انبار خوش آمدید.\n\n"
            f"از این ربات می‌توانید:\n"
            f"• وسایل را از انبار خارج کنید 📤\n"
            f"• وسایل را به انبار برگردانید 📥\n"
            f"• وضعیت و تاریخچه وسایل را ببینید 📊\n"
            f"• وسایل را جستجو کنید 🔍\n"
            f"• فهرست وسایل را بر اساس دسته ببینید 📂\n\n"
            f"هر زمان منو را نخواستید، دکمهٔ «{MENU_BUTTON}» پایین صفحه را بزنید.",
            bottom_keyboard(),
        )
        await send(message, MENU_TITLE, MENU)
        return

    if text.lower() in CANCEL_WORDS:
        user_states.pop(user_id, None)
        await send(message, "❌ عملیات لغو شد.", MENU)
        return

    if text in ("/menu", MENU_BUTTON):
        user_states.pop(user_id, None)
        await send(message, MENU_TITLE, MENU)
        return

    state = user_states.get(user_id)
    if state is None:
        await send(message, "❓ دستور نامشخص است.", MENU)
        return

    if not message.text:
        await send(message, "❌ فقط متن پذیرفته می‌شود. لطفاً پاسخ را به‌صورت نوشتاری بفرستید یا با «/cancel» لغو کنید.")
        return

    if len(text) > MAX_INPUT_LEN:
        await send(message, f"❌ متن خیلی طولانی است (حداکثر {MAX_INPUT_LEN} نویسه). کوتاه‌تر بنویسید:")
        return

    step = TEXT_STEPS.get((state["flow"], state["step"]))
    if step is None:
        user_states.pop(user_id, None)
        await send(message, "❓ دستور نامشخص است.", MENU)
        return
    await step(message, state, text)


def click_label(action, arg):
    """متنی که به‌جای لیست دکمه‌ها نمایش داده می‌شود."""
    if action in MENU_LABELS:
        return MENU_LABELS[action]
    try:
        if action in ("out_pick", "in_pick", "view"):
            item = get_item(int(arg))
            if item is not None:
                icon = {"out_pick": "📤", "in_pick": "📥", "view": "🔍"}[action]
                return f"{icon} {item['name']}"
        if action == "cat":
            with db_read() as conn:
                row = conn.execute("SELECT name FROM categories WHERE id = ?", (int(arg),)).fetchone()
            if row:
                return f"📂 {row['name']}"
    except Exception:
        log.warning("ساخت متن دکمه ناموفق بود", exc_info=True)
    if action in ("menu_back", "cancel"):
        return "❌ انصراف"
    return "…"


# ───── دکمه‌ها (callback) ─────
@bot.on_callback_query()
@guard(lambda callback_query: callback_query.message)
async def handle_callback(callback_query):
    try:
        await callback_query.answer("باشه")
    except Exception:
        log.warning("پاسخ به callback ارسال نشد", exc_info=True)
    user_id = callback_query.author.id
    target = callback_query.message
    data = callback_query.data or ""
    action, _, arg = data.partition(":")

    # دکمه‌های پیام کلیک‌شده حذف می‌شود و فقط گزینهٔ انتخاب‌شده می‌ماند
    await consume_click(target, click_label(action, arg))

    if action in ("menu_back", "cancel"):
        user_states.pop(user_id, None)
        await send(target, "🏠 منوی اصلی:", MENU)

    elif action == "menu_out":
        set_state(user_id, "out", "search")
        await send(target, SEARCH_CONFIG["out"][2])

    elif action == "menu_in":
        set_state(user_id, "in", "search")
        await send(target, SEARCH_CONFIG["in"][2])

    elif action == "menu_search":
        set_state(user_id, "search", "search")
        await send(target, SEARCH_CONFIG["search"][2])

    elif action == "menu_add":
        set_state(user_id, "add", "name")
        await send(target, "➕ افزودن وسیله جدید\n\n🔹 نام وسیله را وارد کنید:\n(مثلاً: سیستم صوت، میکروفن بی‌سیم)")

    elif action == "menu_list":
        user_states.pop(user_id, None)
        rows = list_items()
        await send(target, format_grouped_list(rows, "📋 لیست همه وسایل انبار:"), MENU)

    elif action == "menu_categories":
        user_states.pop(user_id, None)
        keyboard = categories_keyboard()
        if not list_categories():
            await send(target, "📭 هنوز وسیله‌ای ثبت نشده است.", MENU)
        else:
            await send(target, "📂 یک دسته را انتخاب کنید:", keyboard)

    elif action == "cat":
        user_states.pop(user_id, None)
        category_id = int(arg)
        rows = list_items(category_id=category_id)
        if not rows:
            await send(target, "📭 در این دسته وسیله‌ای وجود ندارد.", MENU)
        else:
            title = f"📂 وسایل دسته «{rows[0]['category']}»:"
            await send(target, format_grouped_list(rows, title), MENU)

    elif action == "menu_outside":
        user_states.pop(user_id, None)
        rows = list_items(status=OUT)
        await send(target, format_outside(rows), MENU)

    elif action == "out_pick":
        item = get_item(int(arg))
        if item is None:
            raise BusinessError("این وسیله پیدا نشد.")
        if item["status"] != IN_STOCK:
            raise BusinessError(f"«{item['name']}» هم‌اکنون خارج از انبار است.")
        set_state(user_id, "out", "holder", item_id=item["id"])
        await send(target, f"📤 خروج «{item['name']}»\n\n👤 نام تحویل‌گیرنده را وارد کنید:")

    elif action == "in_pick":
        item = get_item(int(arg))
        if item is None:
            raise BusinessError("این وسیله پیدا نشد.")
        if item["status"] != OUT:
            raise BusinessError(f"«{item['name']}» از قبل داخل انبار است.")
        set_state(user_id, "in", "note", item_id=item["id"])
        await send(target, f"📥 ورود «{item['name']}» به انبار\n\n📝 توضیح اختیاری را وارد کنید (یا «ندارد» بنویسید):")

    elif action == "view":
        user_states.pop(user_id, None)
        item = get_item(int(arg))
        if item is None:
            raise BusinessError("این وسیله پیدا نشد.")
        await send(target, format_details(item, get_history(item["id"])), MENU)

    else:
        user_states.pop(user_id, None)
        await send(target, "❓ این گزینه دیگر معتبر نیست.", MENU)


# ───────────────────────────────────────────────
# اجرا
# ───────────────────────────────────────────────
_lock_handle = None


def ensure_single_instance():
    """جلوگیری از اجرای هم‌زمان دو نسخه از ربات (باعث پاسخ‌های تکراری و خطا می‌شود)."""
    global _lock_handle
    try:
        import fcntl
    except ImportError:  # ویندوز
        return
    _lock_handle = open(os.path.join(BASE_DIR, "bot.lock"), "w")
    try:
        fcntl.flock(_lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("❌ نسخهٔ دیگری از ربات در حال اجراست. ابتدا آن را ببندید (مثلاً: pkill -f python).")
        sys.exit(1)


def main():
    ensure_single_instance()
    init_db()
    print("🤖 ربات انبارداری در حال اجرا...")
    print("📦 آماده مدیریت وسایل انبار!")
    bot.run()


if __name__ == "__main__":
    main()
