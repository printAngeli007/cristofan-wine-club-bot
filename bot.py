
import asyncio
import calendar
import getpass
import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    import gspread
    from google.oauth2.service_account import Credentials
except ImportError:
    gspread = None
    Credentials = None

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaVideo,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "payments.sqlite3"

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

try:
    ADMIN_USER_ID = int(os.getenv("ADMIN_USER_ID", "0") or "0")
except ValueError:
    ADMIN_USER_ID = 0

PRIVATE_CHANNEL_ID = "-1004405466551"  # Paid members only; never use as a posting destination.

GOOGLE_SHEET_ID = os.getenv(
    "GOOGLE_SHEET_ID",
    "1fz-poUuSqutYcR5SKslR9qcCY_4lZJ0FZjptFE1CAKw",
).strip()

GOOGLE_SERVICE_ACCOUNT_FILE = os.getenv(
    "GOOGLE_SERVICE_ACCOUNT_FILE",
    str(BASE_DIR / "google-service-account.json"),
).strip()

WELCOME_VIDEO_PATH = BASE_DIR / "andre_welcome_mobile.mp4"
CASTLE_VIDEO_PATH = BASE_DIR / "ostroh_castle_wine_experience.mp4"
PRIVATE_JOIN_VIDEO_PATH = BASE_DIR / "Private_channel_video_Telegram.mp4"

PRIVATE_JOIN_VIDEO_CAPTION = (
    "🍷 Ласкаво просимо до закритої групи CRISTOFAN WINE CLUB\n\n"
    "Приватний винний клуб для тих, хто прагне відкрити для себе "
    "щось більше, ніж просто звичні пляшки.\n\n"
    "🌍 Добірні вина з-за кордону, зокрема й такі, що рідко зустрічаються в Україні\n"
    "🚚 Доставка прямо до вашого дому\n"
    "🍷 «Вино місяця» та приватні дегустації\n"
    "🍽 Підбір гастрономічних пар до вин\n"
    "🎓 Винна освіта\n\n"
    "🔐 Приватний канал із прямим доступом до нашої команди та персональним винним асистентом 24/7.\n\n"
    "Невелика спільнота. Цікаві вина. Гарні розмови."
)

try:
    TIME_ZONE = ZoneInfo("Europe/Kyiv")
except Exception:
    TIME_ZONE = datetime.now().astimezone().tzinfo or timezone.utc


FREE_CHANNEL_URL = "https://t.me/+pwGiMCEueOU0ZDFk"
FREE_CHANNEL_ID = "-1003781719697"  # The ONLY channel where the bot publishes the welcome video.
FREE_CHANNEL_WELCOME_STATE_PATH = BASE_DIR / "free_channel_welcome_video_state.json"

INSTAGRAM_URL = (
    "https://www.instagram.com/andreicristofan/"
    "?obrf=OWFncjd6ZDZ5Ym9x"
)

MONOBANK_JAR_URL = "https://send.monobank.ua/jar/H84WXZJdD"

PLANS = {
    "monthly": {
        "months": 1,
        "total": 2000,
        "monthly_price": 2000,
        "name": {"uk": "1 місяць", "en": "1 month"},
    },
    "quarterly": {
        "months": 3,
        "total": 5700,
        "monthly_price": 1900,
        "name": {"uk": "3 місяці", "en": "3 months"},
    },
    "annual": {
        "months": 12,
        "total": 21600,
        "monthly_price": 1800,
        "name": {"uk": "12 місяців", "en": "12 months"},
    },
}

SHEET_HEADERS = [
    "Payment ID",
    "Date Created",
    "Telegram User ID",
    "Username",
    "Customer Name",
    "Language",
    "Amount UAH",
    "Status",
    "Receipt File ID",
    "Reviewed By",
    "Review Date",
    "Invite Link",
    "Plan",
    "Duration Months",
    "Membership Start",
    "Membership End",
]

DB_FIELDS = [
    "payment_id",
    "date_created",
    "telegram_user_id",
    "username",
    "customer_name",
    "language",
    "amount_uah",
    "status",
    "receipt_file_id",
    "reviewed_by",
    "review_date",
    "invite_link",
    "plan",
    "duration_months",
    "membership_start",
    "membership_end",
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger("cristofan_bot")
PAYMENT_LOCKS = {}


# ============================================================
# TEXTS: UKRAINIAN AND ENGLISH
# ============================================================

TEXTS = {
    "uk": {
        "welcome": (
            "🍷 Вітаємо у Cristofan Wine Club!\n\n"
            "Вино — це культура, відкриття та люди, з якими "
            "хочеться розділити особливі моменти.\n\n"
            "Дізнавайтеся більше про вино, відкривайте нові смаки "
            "та знайомтеся з нашими Wine Experiences."
        ),
        "menu": "Оберіть, що вас цікавить:",
        "about_button": "🍷 Про клуб",
        "membership_button": "🔐 Членство та оплата",
        "free_button": "🥂 Безкоштовний канал",
        "instagram_button": "📸 Instagram",
        "language_button": "🌐 Змінити мову",
        "plans_intro": (
            "🍷 Приватний винний клуб CRISTOFAN WINE CLUB\n\n"
            "Для тих, хто прагне відкрити для себе щось більше, ніж звичні пляшки.\n\n"
            "🌍 Добірні вина з-за кордону, зокрема й такі, що рідко зустрічаються в Україні\n"
            "🚚 Доставка прямо до вашого дому\n"
            "🍷 «Вино місяця» та приватні дегустації\n"
            "🍽️ Гастрономічні пари до вина\n"
            "🎓 Винна освіта\n\n"
            "🔐 Приватний канал із прямим доступом до нашої команди та "
            "<b>персональним винним асистентом 24/7</b>.\n\n"
            "Невелика спільнота.\n"
            "Цікаві вина.\n"
            "Гарні розмови.\n\n"
            "Оберіть тривалість членства. Оплата здійснюється одним платежем за весь період.\n"
            "Після оплати надішліть квитанцію для ручної перевірки."
        ),
        "pay_button": "💳 Оплатити через Monobank",
        "receipt_button": "📤 Я оплатив(-ла) — надіслати квитанцію",
        "choose_language": "Оберіть мову / Choose your language:",
        "receipt_prompt": (
            "Надішліть фото квитанції або PDF-підтвердження оплати.\n\n"
            "Адміністратор перевірить платіж вручну. Не надсилайте "
            "реквізити картки або паролі.\n\n"
            "Щоб скасувати, введіть /cancel."
        ),
        "receipt_received": (
            "✅ Квитанцію отримано та передано адміністратору "
            "на перевірку.\n\n"
            "Доступ до приватного каналу буде надано після "
            "підтвердження платежу."
        ),
        "receipt_rejected": (
            "Надішліть фото квитанції або PDF-файл. "
            "Інші типи файлів не приймаються."
        ),
        "approved": (
            "✅ Ваш платіж підтверджено!\n\n"
            "Дякуємо, що приєднуєтеся до Cristofan Wine Club.\n\n"
            "Ваше запрошення до приватного каналу:\n{invite}\n\n"
            "Посилання діє 24 години та розраховане на одне "
            "приєднання. Не передавайте його іншим."
        ),
        "rejected": (
            "Платіж поки не підтверджено. Перевірте квитанцію "
            "та зв'яжіться з адміністратором, якщо вважаєте, "
            "що сталася помилка."
        ),
        "admin_not_configured": (
            "Не задано ADMIN_USER_ID. Зверніться до адміністратора бота."
        ),
        "unknown": "Скористайтеся кнопками меню, будь ласка.",
        "cancelled": "Надсилання квитанції скасовано.",
    },
    "en": {
        "welcome": (
            "🍷 Welcome to Cristofan Wine Club!\n\n"
            "Wine is culture, discovery, and people with whom "
            "we want to share special moments.\n\n"
            "Discover new flavours, learn about wine, and explore "
            "our Wine Experiences."
        ),
        "menu": "Choose an option:",
        "about_button": "🍷 About the club",
        "membership_button": "🔐 Membership & payment",
        "free_button": "🥂 Free channel",
        "instagram_button": "📸 Instagram",
        "language_button": "🌐 Change language",
        "plans_intro": (
            "🍷 CRISTOFAN WINE CLUB — PRIVATE MEMBERSHIP\n\n"
            "A private wine club for those who want to discover something beyond the usual bottles.\n\n"
            "🌍 Selected wines from abroad, including labels rarely available in Ukraine\n"
            "🚚 Delivery directly to your home\n"
            "🍷 Wine of the Month &amp; private tastings\n"
            "🍽️ Food &amp; wine pairing\n"
            "🎓 Wine education\n\n"
            "🔐 Private channel with direct access to our team and a "
            "<b>personal wine assistant 24/7</b>.\n\n"
            "A small community.\n"
            "Interesting wines.\n"
            "Good conversations.\n\n"
            "Choose your membership duration. Payment is made upfront in one payment for the full period.\n"
            "After paying, send your receipt for manual review."
        ),
        "pay_button": "💳 Pay via Monobank",
        "receipt_button": "📤 I have paid — send receipt",
        "choose_language": "Choose your language / Оберіть мову:",
        "receipt_prompt": (
            "Please send a photo of your receipt or a PDF payment "
            "confirmation.\n\n"
            "An administrator will review the payment manually. "
            "Never send card details or passwords.\n\n"
            "To cancel, type /cancel."
        ),
        "receipt_received": (
            "✅ Your receipt has been received and sent to the "
            "administrator for review.\n\n"
            "Access to the private channel will be provided "
            "after the payment is approved."
        ),
        "receipt_rejected": (
            "Please send a receipt photo or PDF document. "
            "Other file types are not accepted."
        ),
        "approved": (
            "✅ Your payment has been approved!\n\n"
            "Thank you for joining Cristofan Wine Club.\n\n"
            "Your invitation to the private channel:\n{invite}\n\n"
            "The link expires in 24 hours and allows one person "
            "to join. Please do not share it."
        ),
        "rejected": (
            "Your payment has not been approved yet. Please check "
            "your receipt and contact the administrator if you "
            "believe there has been a mistake."
        ),
        "admin_not_configured": (
            "ADMIN_USER_ID is not configured. Please contact "
            "the bot administrator."
        ),
        "unknown": "Please use the menu buttons.",
        "cancelled": "Receipt submission cancelled.",
    },
}


ABOUT_TEXT = {
    "en": (
        "🍷 CRISTOFAN WINE CLUB\n\n"
        "I'm the founder of Cristofan Wine Club, a project born "
        "from my love for wine and my passion for bringing "
        "amazing people together.\n\n"
        "🥂 WHAT DO I DO?\n\n"
        "I organize exclusive events and unique Wine Experiences, "
        "where wine becomes the heart of unforgettable evenings "
        "filled with tastings, culture, elegance, connections, "
        "and extraordinary atmospheres.\n\n"
        "🏰 OUR LATEST WINE EXPERIENCE\n\n"
        "Our latest Wine Experience took place at the magnificent "
        "Ostroh Castle — and what an incredible experience it was!\n\n"
        "A historic location, a magical atmosphere, wonderful wines, "
        "and amazing people came together to create something special.\n\n"
        "🥂 Discover wine. Share experiences. Bring people together."
    ),
    "uk": (
        "🍷 CRISTOFAN WINE CLUB\n\n"
        "Я — засновник Cristofan Wine Club — проєкту, що народився "
        "з моєї любові до вина та бажання об'єднувати неймовірних людей.\n\n"
        "🥂 ЧИМ Я ЗАЙМАЮСЯ?\n\n"
        "Я організовую ексклюзивні події та унікальні Wine Experiences, "
        "де вино стає серцем незабутніх вечорів, сповнених дегустацій, "
        "культури, елегантності, нових знайомств і особливої атмосфери.\n\n"
        "🏰 НАШ ОСТАННІЙ WINE EXPERIENCE\n\n"
        "Наша остання винна подія відбулася у величному Острозькому "
        "замку — і це був неймовірний досвід!\n\n"
        "Історична локація, магічна атмосфера, чудові вина та "
        "неймовірні люди об'єдналися, щоб створити щось особливе.\n\n"
        "🥂 Відкривай вино. Розділяй враження. Об'єднуй людей."
    ),
}


# ============================================================
# LOCAL DATABASE
# ============================================================

def db_connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def db_init():
    with db_connect() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS payments (
                payment_id TEXT PRIMARY KEY,
                date_created TEXT NOT NULL,
                telegram_user_id TEXT NOT NULL,
                username TEXT,
                customer_name TEXT,
                language TEXT,
                amount_uah INTEGER NOT NULL,
                status TEXT NOT NULL,
                receipt_file_id TEXT,
                reviewed_by TEXT,
                review_date TEXT,
                invite_link TEXT,
                plan TEXT,
                duration_months INTEGER,
                membership_start TEXT,
                membership_end TEXT
            )"""
        )

        # Add fields introduced in later versions without deleting old payments.
        existing_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(payments)")
        }
        column_types = {
            "payment_id": "TEXT",
            "date_created": "TEXT",
            "telegram_user_id": "TEXT",
            "username": "TEXT",
            "customer_name": "TEXT",
            "language": "TEXT",
            "amount_uah": "INTEGER",
            "status": "TEXT",
            "receipt_file_id": "TEXT",
            "reviewed_by": "TEXT",
            "review_date": "TEXT",
            "invite_link": "TEXT",
            "plan": "TEXT",
            "duration_months": "INTEGER",
            "membership_start": "TEXT",
            "membership_end": "TEXT",
        }
        for column in DB_FIELDS:
            if column not in existing_columns:
                conn.execute(
                    f"ALTER TABLE payments ADD COLUMN {column} {column_types[column]}"
                )
                logger.info("Added missing database column: %s", column)


def db_add_payment(record):
    columns = ", ".join(DB_FIELDS)
    placeholders = ", ".join("?" for _ in DB_FIELDS)

    with db_connect() as conn:
        conn.execute(
            f"INSERT INTO payments ({columns}) VALUES ({placeholders})",
            [record.get(key, "") for key in DB_FIELDS],
        )


def db_get_payment(payment_id):
    with db_connect() as conn:
        row = conn.execute(
            "SELECT * FROM payments WHERE payment_id = ?",
            (payment_id,),
        ).fetchone()

    return dict(row) if row else None


def db_all_payments():
    with db_connect() as conn:
        rows = conn.execute(
            "SELECT * FROM payments ORDER BY date_created"
        ).fetchall()

    return [dict(row) for row in rows]


def db_update_payment(payment_id, updates):
    allowed = set(DB_FIELDS) - {"payment_id"}

    if not updates or not set(updates).issubset(allowed):
        raise ValueError("Invalid payment update fields")

    assignments = ", ".join(f"{key} = ?" for key in updates)
    values = list(updates.values()) + [payment_id]

    with db_connect() as conn:
        result = conn.execute(
            f"UPDATE payments SET {assignments} WHERE payment_id = ?",
            values,
        )

    return result.rowcount > 0


def db_reserve_payment(payment_id, new_status):
    with db_connect() as conn:
        result = conn.execute(
            "UPDATE payments SET status = ? "
            "WHERE payment_id = ? AND status = 'PENDING'",
            (new_status, payment_id),
        )

    return result.rowcount == 1


# ============================================================
# OPTIONAL GOOGLE SHEETS INTEGRATION
# ============================================================

def sheet_upsert_payment(record):
    if gspread is None or Credentials is None:
        return False, "gspread/google-auth are not installed"

    if not GOOGLE_SHEET_ID:
        return False, "GOOGLE_SHEET_ID is not configured"

    credentials_path = Path(GOOGLE_SERVICE_ACCOUNT_FILE)

    if not credentials_path.is_file():
        return False, f"Missing {credentials_path.name}"

    credentials = Credentials.from_service_account_file(
        str(credentials_path),
        scopes=[
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive",
        ],
    )

    client = gspread.authorize(credentials)
    spreadsheet = client.open_by_key(GOOGLE_SHEET_ID)

    try:
        worksheet = spreadsheet.worksheet("Payments")
    except gspread.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(
            title="Payments",
            rows=1000,
            cols=len(SHEET_HEADERS),
        )

    headers = worksheet.row_values(1)

    if not headers:
        worksheet.update(
            range_name="A1",
            values=[SHEET_HEADERS],
        )
        headers = SHEET_HEADERS.copy()
    else:
        for header in SHEET_HEADERS:
            if header not in headers:
                headers.append(header)
                worksheet.update_cell(1, len(headers), header)

    data = {
        "Payment ID": record.get("payment_id", ""),
        "Date Created": record.get("date_created", ""),
        "Telegram User ID": record.get("telegram_user_id", ""),
        "Username": record.get("username", ""),
        "Customer Name": record.get("customer_name", ""),
        "Language": record.get("language", ""),
        "Amount UAH": record.get("amount_uah", ""),
        "Status": record.get("status", ""),
        "Receipt File ID": record.get("receipt_file_id", ""),
        "Reviewed By": record.get("reviewed_by", ""),
        "Review Date": record.get("review_date", ""),
        "Invite Link": record.get("invite_link", ""),
        "Plan": record.get("plan", ""),
        "Duration Months": record.get("duration_months", ""),
        "Membership Start": record.get("membership_start", ""),
        "Membership End": record.get("membership_end", ""),
    }

    ids = worksheet.col_values(1)

    try:
        row_number = ids.index(data["Payment ID"]) + 1
    except ValueError:
        row_number = None

    if row_number:
        for key, value in data.items():
            worksheet.update_cell(
                row_number,
                headers.index(key) + 1,
                value,
            )
    else:
        worksheet.append_row(
            [data.get(header, "") for header in headers],
            value_input_option="USER_ENTERED",
        )

    return True, ""


def sync_payment_to_sheet(payment_id):
    record = db_get_payment(payment_id)

    if not record:
        return False, "Local payment not found"

    try:
        return sheet_upsert_payment(record)
    except Exception as exc:
        logger.warning(
            "Google Sheets sync failed for %s: %s",
            payment_id,
            exc,
        )
        return False, str(exc)


def sync_all_to_sheet():
    records = db_all_payments()
    synced = 0

    for record in records:
        ok, reason = sheet_upsert_payment(record)

        if ok:
            synced += 1
        else:
            logger.warning(
                "Could not sync %s: %s",
                record["payment_id"],
                reason,
            )

    return synced, len(records)


# ============================================================
# HELPERS AND KEYBOARDS
# ============================================================

def now_local():
    return datetime.now(TIME_ZONE)


def add_months(dt, months):
    month_index = dt.month - 1 + months
    year = dt.year + month_index // 12
    month = month_index % 12 + 1
    day = min(
        dt.day,
        calendar.monthrange(year, month)[1],
    )

    return dt.replace(year=year, month=month, day=day)


def get_lang(context):
    return context.user_data.get("lang", "uk")


def main_keyboard(lang):
    t = TEXTS[lang]

    return ReplyKeyboardMarkup(
        [
            [KeyboardButton(t["about_button"])],
            [KeyboardButton(t["membership_button"])],
            [
                KeyboardButton(t["free_button"]),
                KeyboardButton(t["instagram_button"]),
            ],
            [KeyboardButton(t["language_button"])],
        ],
        resize_keyboard=True,
    )


def language_keyboard():
    return InlineKeyboardMarkup(
        [[
            InlineKeyboardButton(
                "🇺🇦 Українська",
                callback_data="lang:uk",
            ),
            InlineKeyboardButton(
                "🇬🇧 English",
                callback_data="lang:en",
            ),
        ]]
    )


def welcome_keyboard(lang):
    if lang == "uk":
        labels = [
            ("🔐 Приватний клуб та оплата", "join_club"),
            ("🍷 Про клуб та Wine Experience", "about_club"),
            ("🥂 Безкоштовний канал", FREE_CHANNEL_URL),
            ("📸 Наш Instagram", INSTAGRAM_URL),
            ("🌐 English / Змінити мову", "choose_language"),
        ]
    else:
        labels = [
            ("🔐 Private club & payment", "join_club"),
            ("🍷 About the club & Wine Experience", "about_club"),
            ("🥂 Free channel", FREE_CHANNEL_URL),
            ("📸 Our Instagram", INSTAGRAM_URL),
            ("🌐 Українська / Change language", "choose_language"),
        ]

    keyboard = []

    for label, destination in labels:
        if destination in (FREE_CHANNEL_URL, INSTAGRAM_URL):
            button = InlineKeyboardButton(
                label,
                url=destination,
            )
        else:
            button = InlineKeyboardButton(
                label,
                callback_data=destination,
            )

        keyboard.append([button])

    return InlineKeyboardMarkup(keyboard)


def free_channel_menu_keyboard(bot_username):
    """Buttons for the single welcome-video post in the FREE channel only."""
    bot_url = f"https://t.me/{bot_username}"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "🔐 Приватний клуб: переваги й членство / Private club benefits",
            url=f"{bot_url}?start=join",
        )],
        [InlineKeyboardButton(
            "🍷 Про клуб / About the club & Wine Experience",
            url=f"{bot_url}?start=about",
        )],
        [InlineKeyboardButton("📸 Instagram", url=INSTAGRAM_URL)],
    ])


FREE_CHANNEL_MENU_CAPTION = (
    "🍷 CRISTOFAN WINE CLUB\n\n"
    "Відкривай вино. Розділяй враження. Об'єднуй людей.\n\n"
    "Discover wine. Share experiences. Bring people together."
)


async def setup_free_channel_menu(application: Application):
    """Maintain exactly one welcome-video post in FREE_CHANNEL_ID; never post to PRIVATE_CHANNEL_ID."""
    try:
        channel_id = int(FREE_CHANNEL_ID)
        private_id = int(PRIVATE_CHANNEL_ID)
    except (TypeError, ValueError):
        logger.error("Configured channel IDs are invalid; no channel post was sent.")
        return

    # Hard safety gate: the two destinations must be known and distinct.
    if channel_id != -1003781719697 or private_id != -1004405466551 or channel_id == private_id:
        logger.critical("Channel ID safety check failed. No channel post was sent.")
        return

    if not WELCOME_VIDEO_PATH.is_file():
        logger.error("Free-channel welcome video is missing: %s. No post was sent.", WELCOME_VIDEO_PATH)
        return

    try:
        bot_user = await application.bot.get_me()
        if not bot_user.username:
            logger.error("Bot has no public username; cannot build free-channel buttons.")
            return

        keyboard = free_channel_menu_keyboard(bot_user.username)
        state = None
        if FREE_CHANNEL_WELCOME_STATE_PATH.is_file():
            try:
                state = json.loads(FREE_CHANNEL_WELCOME_STATE_PATH.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                logger.error("Welcome-video state file is unreadable; refusing to risk editing any other post.")
                return

        message_id = None
        video_file_id = None
        if isinstance(state, dict) and state.get("chat_id") == channel_id:
            try:
                message_id = int(state.get("message_id"))
                video_file_id = state.get("video_file_id") or None
            except (TypeError, ValueError):
                logger.error("Welcome-video state has an invalid message ID; refusing to guess which post to edit.")
                return
        elif state is not None:
            # Never use an ID saved for another chat; message IDs are chat-specific.
            logger.error("Saved welcome-video state belongs to a different chat. No post was edited or created.")
            return

        if message_id is not None:
            try:
                if video_file_id:
                    media = InputMediaVideo(media=video_file_id, caption=FREE_CHANNEL_MENU_CAPTION)
                    await application.bot.edit_message_media(
                        chat_id=channel_id,
                        message_id=message_id,
                        media=media,
                        reply_markup=keyboard,
                    )
                else:
                    with WELCOME_VIDEO_PATH.open("rb") as video:
                        media = InputMediaVideo(media=video, caption=FREE_CHANNEL_MENU_CAPTION)
                        edited = await application.bot.edit_message_media(
                            chat_id=channel_id,
                            message_id=message_id,
                            media=media,
                            reply_markup=keyboard,
                        )
                        video_file_id = edited.video.file_id if edited.video else None
                logger.info("Updated existing free-channel welcome-video post: %s", message_id)
            except BadRequest as exc:
                error_text = str(exc).lower()
                if "message is not modified" in error_text:
                    logger.info("Free-channel welcome-video post is already up to date.")
                elif "message to edit not found" in error_text:
                    message_id = None
                    video_file_id = None
                else:
                    # Do not create another post on an unknown edit failure.
                    logger.error("Could not safely update the saved free-channel post: %s", exc)
                    return
            except TelegramError:
                logger.exception("Failed to update the free-channel post; no duplicate was created.")
                return

        if message_id is None:
            # This is the ONLY channel-posting call in the bot. It always targets the free channel.
            with WELCOME_VIDEO_PATH.open("rb") as video:
                message = await application.bot.send_video(
                    chat_id=channel_id,
                    video=video,
                    caption=FREE_CHANNEL_MENU_CAPTION,
                    reply_markup=keyboard,
                    supports_streaming=True,
                )
            message_id = message.message_id
            video_file_id = message.video.file_id if message.video else None
            state = {
                "chat_id": channel_id,
                "message_id": message_id,
                "video_file_id": video_file_id,
            }
            temporary_path = FREE_CHANNEL_WELCOME_STATE_PATH.with_suffix(".tmp")
            temporary_path.write_text(json.dumps(state), encoding="utf-8")
            temporary_path.replace(FREE_CHANNEL_WELCOME_STATE_PATH)
            logger.info("Created the single free-channel welcome-video post: message_id=%s", message_id)

        try:
            await application.bot.pin_chat_message(
                chat_id=channel_id,
                message_id=message_id,
                disable_notification=True,
            )
        except TelegramError as exc:
            logger.warning("Could not pin the free-channel post; the post and buttons still work: %s", exc)

    except (OSError, TelegramError):
        logger.exception("Could not set up the free-channel welcome-video post. No private-channel post was attempted.")


async def send_plans_intro(message, lang):
    """Send subscription benefits and plan buttons in a private bot chat."""
    await message.reply_text(
        TEXTS[lang]["plans_intro"],
        reply_markup=plans_keyboard(lang),
        parse_mode=ParseMode.HTML,
    )


def plans_keyboard(lang):
    if lang == "uk":
        buttons = [
            ("1 місяць — 2 000 грн", "plan:monthly"),
            ("3 місяці — 5 700 грн (1 900 грн/міс.)", "plan:quarterly"),
            ("12 місяців — 21 600 грн (1 800 грн/міс.)", "plan:annual"),
        ]
    else:
        buttons = [
            ("1 month — UAH 2,000", "plan:monthly"),
            ("3 months — UAH 5,700 (UAH 1,900/mo)", "plan:quarterly"),
            ("12 months — UAH 21,600 (UAH 1,800/mo)", "plan:annual"),
        ]

    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data=data)]
        for label, data in buttons
    ])


def plan_payment_keyboard(lang):
    t = TEXTS[lang]
    back = "↩️ До тарифів" if lang == "uk" else "↩️ Back to plans"

    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["pay_button"], url=MONOBANK_JAR_URL)],
        [InlineKeyboardButton(t["receipt_button"], callback_data="send_receipt")],
        [InlineKeyboardButton(back, callback_data="plans")],
    ])


def format_plan_details(lang, plan_key):
    plan = PLANS[plan_key]
    duration = plan["name"][lang]
    total = f'{plan["total"]:,}'.replace(",", " ")
    monthly = f'{plan["monthly_price"]:,}'.replace(",", " ")

    if lang == "uk":
        return (
            f"🍷 Cristofan Wine Club — {duration}\n\n"
            f"Загальна вартість: {total} грн\n"
            f"У перерахунку на місяць: {monthly} грн\n\n"
            "Оплата здійснюється одним платежем за весь період.\n"
            "Після оплати надішліть квитанцію боту. Доступ буде "
            "надано після ручної перевірки платежу."
        )

    return (
        f"🍷 Cristofan Wine Club — {duration}\n\n"
        f"Total price: UAH {total}\n"
        f"Monthly equivalent: UAH {monthly}\n\n"
        "Payment is made upfront for the entire period.\n"
        "After paying, send your receipt to the bot. Access will "
        "be provided after manual payment verification."
    )


# ============================================================
# COMMANDS
# ============================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.setdefault("lang", "uk")
    lang = get_lang(context)
    message = update.effective_message

    if not message or message.chat.type != "private":
        logger.warning("Ignored /start outside the bot's private chat.")
        return

    # Deep links from the FREE channel open this code in a user's private chat.
    payload = context.args[0].lower().strip() if context.args else ""
    if payload == "join":
        await send_plans_intro(message, lang)
        return

    if payload == "about":
        if CASTLE_VIDEO_PATH.is_file():
            try:
                with CASTLE_VIDEO_PATH.open("rb") as video:
                    await message.reply_video(
                        video=video,
                        caption=ABOUT_TEXT[lang],
                        reply_markup=welcome_keyboard(lang),
                    )
                return
            except TelegramError:
                logger.exception("Could not send castle video from the free-channel menu link")
        await message.reply_text(
            ABOUT_TEXT[lang],
            reply_markup=welcome_keyboard(lang),
        )
        return

    await message.reply_text(
    TEXTS[lang]["welcome"],
    reply_markup=ReplyKeyboardRemove(),
)

    if WELCOME_VIDEO_PATH.is_file():
        try:
            with WELCOME_VIDEO_PATH.open("rb") as video:
                await message.reply_video(
                    video=video,
                    reply_markup=welcome_keyboard(lang),
                )
        except TelegramError:
            logger.exception("Could not send welcome video")
            await message.reply_text(
                "⬇️ Оберіть наступний крок:"
                if lang == "uk"
                else "⬇️ Choose your next step:",
                reply_markup=welcome_keyboard(lang),
            )
    else:
        logger.warning(
            "Welcome video not found: %s",
            WELCOME_VIDEO_PATH,
        )
        await message.reply_text(
            "⬇️ Оберіть наступний крок:"
            if lang == "uk"
            else "⬇️ Choose your next step:",
            reply_markup=welcome_keyboard(lang),
        )


async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if (update.effective_message and update.effective_user
            and update.effective_message.chat.type == "private"):
        await update.effective_message.reply_text(
            f"Your Telegram user ID: {update.effective_user.id}"
        )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    context.user_data["awaiting_receipt"] = False
    context.user_data.pop("selected_plan", None)

    if update.effective_message and update.effective_message.chat.type == "private":
        await update.effective_message.reply_text(
            TEXTS[lang]["cancelled"],
            reply_markup=main_keyboard(lang),
        )


async def language_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    lang = get_lang(context)

    if update.effective_message and update.effective_message.chat.type == "private":
        await update.effective_message.reply_text(
            TEXTS[lang]["choose_language"],
            reply_markup=language_keyboard(),
        )


# ============================================================
# MAIN MENU
# ============================================================

async def handle_menu(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    message = update.effective_message

    if not message or not message.text or message.chat.type != "private":
        return

    lang = get_lang(context)
    text = message.text.strip()
    t = TEXTS[lang]

    if context.user_data.get("awaiting_receipt"):
        await message.reply_text(t["receipt_prompt"])

    elif text in (
        TEXTS["uk"]["about_button"],
        TEXTS["en"]["about_button"],
    ):
        if CASTLE_VIDEO_PATH.is_file():
            try:
                with CASTLE_VIDEO_PATH.open("rb") as video:
                    await message.reply_video(
                        video=video,
                        caption=ABOUT_TEXT[lang],
                        reply_markup=welcome_keyboard(lang),
                    )
            except TelegramError:
                logger.exception("Could not send castle video")
                await message.reply_text(
                    ABOUT_TEXT[lang],
                    reply_markup=welcome_keyboard(lang),
                )
        else:
            await message.reply_text(
                ABOUT_TEXT[lang],
                reply_markup=welcome_keyboard(lang),
            )

    elif text in (
        TEXTS["uk"]["membership_button"],
        TEXTS["en"]["membership_button"],
    ):
        await send_plans_intro(message, lang)

    elif text in (
        TEXTS["uk"]["free_button"],
        TEXTS["en"]["free_button"],
    ):
        await message.reply_text(
            FREE_CHANNEL_URL,
            reply_markup=main_keyboard(lang),
        )

    elif text in (
        TEXTS["uk"]["instagram_button"],
        TEXTS["en"]["instagram_button"],
    ):
        await message.reply_text(
            INSTAGRAM_URL,
            reply_markup=main_keyboard(lang),
        )

    elif text in (
        TEXTS["uk"]["language_button"],
        TEXTS["en"]["language_button"],
    ):
        await message.reply_text(
            t["choose_language"],
            reply_markup=language_keyboard(),
        )

    else:
        await message.reply_text(
            t["unknown"],
            reply_markup=main_keyboard(lang),
        )


# ============================================================
# CALLBACKS
# ============================================================

async def callbacks(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query

    if not query:
        return

    if not query.message or query.message.chat.type != "private":
        await query.answer(
            "Відкрийте особистий чат із ботом, щоб продовжити.",
            show_alert=True,
        )
        logger.warning("Ignored callback outside a private chat to prevent channel posts.")
        return

    data = query.data or ""
    user_id = update.effective_user.id if update.effective_user else 0

    # Change language.
    if data in ("lang:uk", "lang:en"):
        lang = data.split(":", 1)[1]
        context.user_data["lang"] = lang
        context.user_data["awaiting_receipt"] = False
        context.user_data.pop("selected_plan", None)

        await query.answer()
        await query.message.reply_text(TEXTS[lang]["welcome"])

        if WELCOME_VIDEO_PATH.is_file():
            try:
                with WELCOME_VIDEO_PATH.open("rb") as video:
                    await query.message.reply_video(
                        video=video,
                        reply_markup=welcome_keyboard(lang),
                    )
            except TelegramError:
                logger.exception("Could not send welcome video")
                await query.message.reply_text(
                    "⬇️ Оберіть наступний крок:"
                    if lang == "uk"
                    else "⬇️ Choose your next step:",
                    reply_markup=welcome_keyboard(lang),
                )
        else:
            await query.message.reply_text(
                "⬇️ Оберіть наступний крок:"
                if lang == "uk"
                else "⬇️ Choose your next step:",
                reply_markup=welcome_keyboard(lang),
            )

        return

    # Language selector on the welcome video.
    if data == "choose_language":
        await query.answer()
        lang = get_lang(context)

        await query.message.reply_text(
            TEXTS[lang]["choose_language"],
            reply_markup=language_keyboard(),
        )
        return

    # Membership and payment button below the welcome video.
    if data == "join_club":
        await query.answer()
        lang = get_lang(context)

        await send_plans_intro(query.message, lang)
        return

    # About the club: send the castle Wine Experience video.
    if data == "about_club":
        await query.answer()
        lang = get_lang(context)

        if CASTLE_VIDEO_PATH.is_file():
            try:
                with CASTLE_VIDEO_PATH.open("rb") as video:
                    await query.message.reply_video(
                        video=video,
                        caption=ABOUT_TEXT[lang],
                        reply_markup=welcome_keyboard(lang),
                    )
            except TelegramError:
                logger.exception("Could not send castle video")
                await query.message.reply_text(
                    ABOUT_TEXT[lang],
                    reply_markup=welcome_keyboard(lang),
                )
        else:
            await query.message.reply_text(
                ABOUT_TEXT[lang],
                reply_markup=welcome_keyboard(lang),
            )

        return

    # Return to membership plans.
    if data == "plans":
        await query.answer()
        lang = get_lang(context)

        await send_plans_intro(query.message, lang)
        return

    # Customer selects a plan.
    if data.startswith("plan:"):
        plan_key = data.split(":", 1)[1]

        if plan_key not in PLANS:
            await query.answer()
            return

        context.user_data["selected_plan"] = plan_key
        context.user_data["awaiting_receipt"] = False

        await query.answer()
        lang = get_lang(context)

        await query.message.reply_text(
            format_plan_details(lang, plan_key),
            reply_markup=plan_payment_keyboard(lang),
        )
        return

    # Customer has paid and wants to send a receipt.
    if data == "send_receipt":
        await query.answer()
        lang = get_lang(context)

        if not context.user_data.get("selected_plan"):
            await send_plans_intro(query.message, lang)
            return

        context.user_data["awaiting_receipt"] = True
        await query.message.reply_text(TEXTS[lang]["receipt_prompt"])
        return

    # Admin approves or rejects a payment.
    if data.startswith(("approve:", "reject:")):
        if not ADMIN_USER_ID or user_id != ADMIN_USER_ID:
            await query.answer("Not authorized.", show_alert=True)
            return

        await query.answer()
        action, payment_id = data.split(":", 1)
        lock = PAYMENT_LOCKS.setdefault(payment_id, asyncio.Lock())

        async with lock:
            record = await asyncio.to_thread(
                db_get_payment,
                payment_id,
            )

            if not record:
                await query.message.reply_text(
                    f"Payment {payment_id} not found."
                )
                return

            if record["status"] != "PENDING":
                await query.message.reply_text(
                    "This payment was already processed or reserved: "
                    f"{record['status']}"
                )
                return

            try:
                customer_id = int(record["telegram_user_id"])
            except (TypeError, ValueError):
                await query.message.reply_text(
                    "Invalid customer Telegram ID in local database."
                )
                return

            customer_lang = record.get("language", "uk")
            if customer_lang not in TEXTS:
                customer_lang = "uk"

            reserved_status = (
                "APPROVING" if action == "approve" else "REJECTING"
            )

            reserved = await asyncio.to_thread(
                db_reserve_payment,
                payment_id,
                reserved_status,
            )

            if not reserved:
                await query.message.reply_text(
                    "This payment is already being processed."
                )
                return

            await asyncio.to_thread(
                sync_payment_to_sheet,
                payment_id,
            )

            if action == "approve":
                invite_sent = False

                try:
                    if not PRIVATE_CHANNEL_ID:
                        raise RuntimeError(
                            "PRIVATE_CHANNEL_ID is not configured."
                        )

                    invite = await context.bot.create_chat_invite_link(
                        chat_id=int(PRIVATE_CHANNEL_ID),
                        member_limit=1,
                        expire_date=int(
                            datetime.now(timezone.utc).timestamp()
                        ) + 86400,
                        name=f"Cristofan {payment_id}",
                    )

                    start_date = now_local()
                    months = int(record.get("duration_months") or 1)
                    end_date = add_months(start_date, months)

                    await context.bot.send_message(
                        chat_id=customer_id,
                        text=TEXTS[customer_lang]["approved"].format(
                            invite=invite.invite_link
                        ),
                    )
                    invite_sent = True

                    await asyncio.to_thread(
                        db_update_payment,
                        payment_id,
                        {
                            "status": "APPROVED",
                            "reviewed_by": str(user_id),
                            "review_date": now_local().isoformat(),
                            "invite_link": invite.invite_link,
                            "membership_start": start_date.isoformat(),
                            "membership_end": end_date.isoformat(),
                        },
                    )

                    sheet_ok, _ = await asyncio.to_thread(
                        sync_payment_to_sheet,
                        payment_id,
                    )

                    sheet_note = (
                        "Google Sheets synced."
                        if sheet_ok
                        else "Saved locally; Google Sheets not synced."
                    )

                    await query.message.reply_text(
                        f"✅ Approved {payment_id}. "
                        f"Membership ends {end_date:%Y-%m-%d}.\n"
                        f"{sheet_note}"
                    )

                except Exception:
                    logger.exception(
                        "Approval failed for %s",
                        payment_id,
                    )

                    if not invite_sent:
                        await asyncio.to_thread(
                            db_update_payment,
                            payment_id,
                            {"status": "PENDING"},
                        )
                        await asyncio.to_thread(
                            sync_payment_to_sheet,
                            payment_id,
                        )

                    await query.message.reply_text(
                        "Approval failed. Check the bot log and channel "
                        "admin permissions. If an invitation was already "
                        "sent, do not approve again."
                    )
                    return

            else:
                message_sent = False

                try:
                    await context.bot.send_message(
                        chat_id=customer_id,
                        text=TEXTS[customer_lang]["rejected"],
                    )
                    message_sent = True

                    await asyncio.to_thread(
                        db_update_payment,
                        payment_id,
                        {
                            "status": "REJECTED",
                            "reviewed_by": str(user_id),
                            "review_date": now_local().isoformat(),
                        },
                    )

                    sheet_ok, _ = await asyncio.to_thread(
                        sync_payment_to_sheet,
                        payment_id,
                    )

                    sheet_note = (
                        "Google Sheets synced."
                        if sheet_ok
                        else "Saved locally; Google Sheets not synced."
                    )

                    await query.message.reply_text(
                        f"❌ Rejected {payment_id}.\n{sheet_note}"
                    )

                except Exception:
                    logger.exception(
                        "Rejection failed for %s",
                        payment_id,
                    )

                    if not message_sent:
                        await asyncio.to_thread(
                            db_update_payment,
                            payment_id,
                            {"status": "PENDING"},
                        )
                        await asyncio.to_thread(
                            sync_payment_to_sheet,
                            payment_id,
                        )

                    await query.message.reply_text(
                        "Rejection failed. Check the bot log and local database."
                    )
                    return

        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except TelegramError:
            pass


# ============================================================
# PRIVATE CHANNEL JOIN WELCOME (DM ONLY)
# ============================================================

async def private_channel_member_update(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    """Send the welcome video by private DM to a newly joined member only."""
    chat_member_update = update.chat_member
    if not chat_member_update:
        return

    try:
        target_channel_id = int(PRIVATE_CHANNEL_ID)
    except (TypeError, ValueError):
        logger.error("PRIVATE_CHANNEL_ID is invalid; welcome video was not sent.")
        return

    if chat_member_update.chat.id != target_channel_id:
        return

    old_member = chat_member_update.old_chat_member
    new_member = chat_member_update.new_chat_member
    old_status = old_member.status
    new_status = new_member.status

    old_was_member = old_status in {"member", "administrator", "creator"}
    if old_status == "restricted" and getattr(old_member, "is_member", False):
        old_was_member = True

    new_is_member = new_status in {"member", "administrator", "creator"}
    if new_status == "restricted" and getattr(new_member, "is_member", False):
        new_is_member = True

    # Trigger only on a transition from non-member to member.
    if old_was_member or not new_is_member:
        return

    user = new_member.user
    if user.is_bot:
        return

    if not PRIVATE_JOIN_VIDEO_PATH.is_file():
        logger.error(
            "Private-channel welcome video not found: %s",
            PRIVATE_JOIN_VIDEO_PATH,
        )
        return

    try:
        with PRIVATE_JOIN_VIDEO_PATH.open("rb") as video:
            await context.bot.send_video(
                chat_id=user.id,
                video=video,
                caption=PRIVATE_JOIN_VIDEO_CAPTION,
                supports_streaming=True,
            )
        logger.info(
            "Sent private-channel welcome video by DM to user %s",
            user.id,
        )
    except TelegramError:
        logger.exception(
            "Could not DM welcome video to new member %s. "
            "The user may need to open the bot and press Start first.",
            user.id,
        )


# ============================================================
# RECEIPT HANDLING
# ============================================================

async def receive_receipt(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    message = update.effective_message

    if (not message or message.chat.type != "private"
            or not context.user_data.get("awaiting_receipt")):
        return

    lang = get_lang(context)

    if not ADMIN_USER_ID:
        await message.reply_text(
            TEXTS[lang]["admin_not_configured"]
        )
        return

    plan_key = context.user_data.get("selected_plan")

    if plan_key not in PLANS:
        context.user_data["awaiting_receipt"] = False
        await send_plans_intro(message, lang)
        return

    if message.photo:
        receipt_id = message.photo[-1].file_id
        receipt_type = "photo"

    elif (
        message.document
        and message.document.mime_type == "application/pdf"
    ):
        receipt_id = message.document.file_id
        receipt_type = "PDF"

    else:
        await message.reply_text(
            TEXTS[lang]["receipt_rejected"]
        )
        return

    user = update.effective_user
    if not user:
        return

    plan = PLANS[plan_key]
    payment_id = uuid.uuid4().hex[:12].upper()

    record = {
        "payment_id": payment_id,
        "date_created": now_local().isoformat(),
        "telegram_user_id": str(user.id),
        "username": f"@{user.username}" if user.username else "",
        "customer_name": user.full_name,
        "language": lang,
        "amount_uah": plan["total"],
        "status": "PENDING",
        "receipt_file_id": receipt_id,
        "reviewed_by": "",
        "review_date": "",
        "invite_link": "",
        "plan": plan["name"][lang],
        "duration_months": plan["months"],
        "membership_start": "",
        "membership_end": "",
    }

    try:
        await asyncio.to_thread(db_add_payment, record)
    except Exception:
        logger.exception("Could not save payment locally")
        await message.reply_text(
            "Не вдалося зберегти заявку. Спробуйте пізніше."
            if lang == "uk"
            else "Could not save your request. Please try again later."
        )
        return

    sheet_ok, _ = await asyncio.to_thread(
        sync_payment_to_sheet,
        payment_id,
    )

    context.user_data["awaiting_receipt"] = False

    username = f"@{user.username}" if user.username else "not set"

    admin_text = (
        "🍷 CRISTOFAN WINE CLUB — PAYMENT REVIEW\n\n"
        f"Payment ID: {payment_id}\n"
        f"Plan: {plan['name']['en']}\n"
        f"Amount: UAH {plan['total']:,}\n"
        f"Duration: {plan['months']} month(s)\n"
        f"Customer: {user.full_name}\n"
        f"Username: {username}\n"
        f"Telegram ID: {user.id}\n"
        f"Language: {lang}\n"
        f"Receipt: {receipt_type}\n"
        f"Google Sheets: "
        f"{'synced' if sheet_ok else 'not synced; saved locally'}\n\n"
        "Verify that the payment arrived in Monobank before approving."
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ Approve",
                callback_data=f"approve:{payment_id}",
            ),
            InlineKeyboardButton(
                "❌ Reject",
                callback_data=f"reject:{payment_id}",
            ),
        ]
    ])

    try:
        await context.bot.copy_message(
            chat_id=ADMIN_USER_ID,
            from_chat_id=message.chat_id,
            message_id=message.message_id,
        )

        await context.bot.send_message(
            chat_id=ADMIN_USER_ID,
            text=admin_text,
            reply_markup=keyboard,
        )

    except TelegramError:
        logger.exception("Could not send receipt to admin")

        await message.reply_text(
            "Заявку збережено, але не вдалося надіслати її адміністратору. "
            "Перевірте ADMIN_USER_ID і натисніть Start у чаті з ботом."
            if lang == "uk"
            else "Your request was saved but could not be sent to the admin. "
                 "Check ADMIN_USER_ID and press Start in the bot chat."
        )
        return

    response = TEXTS[lang]["receipt_received"]

    if not sheet_ok:
        response += (
            "\n\nЗаявку збережено локально; Google Sheets ще не підключено."
            if lang == "uk"
            else "\n\nYour request is saved locally; Google Sheets is not synced yet."
        )

    await message.reply_text(response)


# ============================================================
# STARTUP
# ============================================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logger.error(
        "Unhandled exception while processing update",
        exc_info=context.error,
    )


def collect_runtime_config():
    global BOT_TOKEN, ADMIN_USER_ID

    if not BOT_TOKEN:
        print(
            "\nPaste your bot token once. Input will be hidden "
            "and will not appear on screen."
        )
        BOT_TOKEN = getpass.getpass("Bot token: ").strip()

    if not BOT_TOKEN:
        raise RuntimeError("No bot token entered; cannot start.")

    if not ADMIN_USER_ID:
        raw = input(
            "Enter your numeric Telegram user ID from @userinfobot "
            "(leave blank for menu-only testing): "
        ).strip()

        if raw:
            try:
                ADMIN_USER_ID = int(raw)
            except ValueError as exc:
                raise RuntimeError(
                    "Admin ID must be numeric."
                ) from exc


def main():
    collect_runtime_config()
    db_init()

    if gspread is None or Credentials is None:
        logger.warning(
            "gspread/google-auth not installed; "
            "using local SQLite for payments."
        )

    elif not Path(GOOGLE_SERVICE_ACCOUNT_FILE).is_file():
        logger.warning(
            "google-service-account.json not found; "
            "using local database until Google Sheets is configured."
        )

    else:
        try:
            synced, total = sync_all_to_sheet()
            logger.info(
                "Google Sheets sync: %s/%s local payment records",
                synced,
                total,
            )
        except Exception:
            logger.exception(
                "Google Sheets sync failed; local database remains available."
            )

    if not ADMIN_USER_ID:
        logger.warning(
            "ADMIN_USER_ID not set; receipt approval is disabled."
        )

    if not WELCOME_VIDEO_PATH.is_file():
        logger.warning("Welcome video not found: %s", WELCOME_VIDEO_PATH)

    if not CASTLE_VIDEO_PATH.is_file():
        logger.warning("Castle video not found: %s", CASTLE_VIDEO_PATH)

    if not PRIVATE_JOIN_VIDEO_PATH.is_file():
        logger.warning(
            "Private-channel welcome video not found: %s",
            PRIVATE_JOIN_VIDEO_PATH,
        )

    app = Application.builder().token(BOT_TOKEN).post_init(setup_free_channel_menu).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("myid", myid))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("language", language_command))

    # Telegram sends channel membership updates to bots that are channel admins.
    app.add_handler(
        ChatMemberHandler(
            private_channel_member_update,
            ChatMemberHandler.CHAT_MEMBER,
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            callbacks,
            pattern=(
                r"^(lang:(uk|en)|choose_language|join_club|about_club|"
                r"plans|plan:(monthly|quarterly|annual)|send_receipt|"
                r"approve:[A-F0-9]+|reject:[A-F0-9]+)$"
            ),
        )
    )

    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & (filters.PHOTO | filters.Document.ALL),
            receive_receipt,
        )
    )

    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND,
            handle_menu,
        )
    )

    app.add_error_handler(error_handler)

    logger.info("Cristofan Wine Club bot is starting.")
    # chat_member is excluded from Telegram's default updates unless requested.
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
