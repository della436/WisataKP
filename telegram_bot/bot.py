# ============================================================
# WISATAKP TELEGRAM BOT
# File: telegram_bot/bot.py
# ============================================================

import csv
import io
import json
import logging
import os
import re
import unicodedata

from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from urllib.parse import quote

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
)
from telegram.error import Forbidden, BadRequest, NetworkError, TimedOut
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

# ============================================================
# KONFIGURASI
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent if BASE_DIR.name == "telegram_bot" else BASE_DIR

try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

WIB = timezone(timedelta(hours=7))

MAX_EVENT = 5
MAX_DESTINATION = 5
MAX_RELATED_EVENT = 3

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

log = logging.getLogger("WisataKP")

# ============================================================
# PATH DATA
# ============================================================

EVENT_CANDIDATES = [
    PROJECT_ROOT / "data" / "events" / "event_valid.csv",
    PROJECT_ROOT / "data" / "event_valid.csv",
    PROJECT_ROOT / "event_valid.csv",
    BASE_DIR / "event_valid.csv",
]

DESTINATION_CANDIDATES = [
    PROJECT_ROOT / "data" / "processed" / "destinasi" / "destinasi_clean.csv",
    PROJECT_ROOT / "data" / "processed" / "destinasi_clean.csv",
    PROJECT_ROOT / "data" / "destinasi_clean.csv",
]

SUBSCRIBER_FILE = PROJECT_ROOT / "data" / "telegram_subscribers.json"

# ============================================================
# MENU
# ============================================================

MENU_EVENT = "📅 Daftar Event"
MENU_SEARCH = "🔎 Cari Event"
MENU_TOURISM = "🏞️ Wisata"
MENU_NOTIFICATION = "🔔 Notifikasi"
MENU_HELP = "ℹ️ Bantuan"

MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        [MENU_EVENT, MENU_SEARCH],
        [MENU_TOURISM, MENU_NOTIFICATION],
        [MENU_HELP],
    ],
    resize_keyboard=True,
    input_field_placeholder="Pilih menu WisataKP",
)

TOURISM_CATEGORIES = [
    "🏖️ Pantai",
    "🌿 Wisata Alam",
    "🏡 Desa Wisata",
    "💦 Wisata Air",
    "⛰️ Panorama",
]

MODE_SEARCH_EVENT = "search_event"
MODE_SEARCH_DESTINATION = "search_destination"
MODE_SELECT_CATEGORY = "select_category"

# ============================================================
# WELCOME
# ============================================================

WELCOME_TEXT = (
    "👋 <b>Selamat datang di WisataKP!</b>\n\n"
    "Temukan destinasi wisata dan event menarik di Kulon Progo. "
    "Mulai jelajahi tempat wisata, cari event seru, atau dapatkan "
    "informasi kegiatan terbaru di Kulon Progo."
)

HELP_TEXT = (
    "ℹ️ <b>Bantuan WisataKP</b>\n\n"
    "📅 <b>Daftar Event</b>\n"
    "Lihat event mendatang, event hari ini, dan event lampau.\n\n"
    "🔎 <b>Cari Event</b>\n"
    "Cari event hari ini dan event lampau berdasarkan kata kunci, "
    "nama event, atau destinasi wisata tempat event berlangsung.\n\n"
    "🏞️ <b>Wisata</b>\n"
    "Pilih kategori wisata, lalu ketik nama destinasi untuk melihat "
    "alamat, Google Maps, dan event di destinasi tersebut.\n\n"
    "🔔 <b>Notifikasi</b>\n"
    "Aktifkan notifikasi untuk menerima pengingat otomatis "
    "H-1 sebelum event dilaksanakan.\n\n"
    "Kamu bisa langsung memilih menu lain kapan saja melalui "
    "tombol menu di bawah chat."
)

SEARCH_TEXT = (
    "🔎 <b>Cari Event</b>\n\n"
    "Jelajahi berbagai event di Kulon Progo.\n\n"
    "Ketik kata kunci event yang ingin dicari. Kamu juga bisa "
    "menambahkan nama destinasi wisata tempat event berlangsung.\n\n"
    "Coba cari: Festival, Pantai, atau Olahraga"
)

MSG_EVENT_ERROR = "⚠️ Data event belum dapat dibaca."
MSG_DESTINATION_ERROR = "⚠️ Data destinasi belum dapat dibaca."

# ============================================================
# UTILITAS
# ============================================================

EMPTY_VALUES = {"", "-", "nan", "none", "null", "n/a", "na"}

def normalize(text):
    text = str(text or "").lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def clean_text(text):
    text = str(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def escape_html(text):
    from html import escape
    return escape(str(text or ""), quote=True)


def shorten(text, limit=180):
    text = clean_text(text)

    if len(text) <= limit:
        return text

    shortened = text[:limit].rsplit(" ", 1)[0].strip()
    return shortened.rstrip(".,:;") + "..."


def get_value(row, aliases, default="-"):
    for key in aliases:
        value = str(row.get(key, "") or "").strip()

        if value.lower() not in EMPTY_VALUES:
            return value

    return default


def current_date():
    return datetime.now(WIB).date()


# ============================================================
# PEMBACA CSV
# ============================================================

def read_csv_file(path):
    raw = path.read_bytes()
    text = None

    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if text is None:
        raise ValueError("Encoding file CSV tidak dikenali.")

    first_line = text.splitlines()[0] if text.strip() else ""

    delimiter = max(
        [",", ";", "\t"],
        key=first_line.count,
    )

    reader = csv.DictReader(
        io.StringIO(text),
        delimiter=delimiter,
    )

    rows = []

    for row in reader:
        clean_row = {
            str(key).strip().lower(): str(value or "").strip()
            for key, value in row.items()
            if key
        }

        if any(clean_row.values()):
            rows.append(clean_row)

    return rows


def find_existing_file(candidates, env_name=None):
    if env_name:
        custom_path = os.getenv(env_name)

        if custom_path:
            path = Path(custom_path).expanduser()

            if path.exists() and path.is_file():
                return path

    for path in candidates:
        if path.exists() and path.is_file():
            return path

    return None


# ============================================================
# FIELD EVENT
# ============================================================

def event_name(row):
    return get_value(row, [
        "nama_event",
        "judul_event",
        "judul",
        "title",
        "nama",
    ])


def event_date_text(row):
    return get_value(row, [
        "tanggal_event_ekstrak",
        "tanggal_event",
        "tanggal",
        "date",
    ])


def event_location(row):
    return get_value(row, [
        "lokasi_event_ekstrak",
        "lokasi_event",
        "lokasi",
        "location",
    ])


def event_category(row):
    return get_value(row, [
        "kategori_event_ekstrak",
        "kategori_event",
        "kategori",
        "category",
    ])


def event_description(row):
    return get_value(row, [
        "deskripsi_event",
        "deskripsi",
        "description",
        "ringkasan",
        "summary",
    ])


def event_url(row):
    url = get_value(row, [
        "url",
        "link",
        "link_artikel",
        "source_url",
    ])

    if url.startswith("http"):
        return url

    return "-"


# ============================================================
# FILTER EVENT TIDAK RELEVAN
# ============================================================

ADMIN_PATTERN = re.compile(
    r"\b("
    r"rapat koordinasi|"
    r"rapat persiapan|"
    r"rapat dinas|"
    r"rapat kerja|"
    r"evaluasi kegiatan|"
    r"koordinasi persiapan|"
    r"persiapan penyelenggaraan|"
    r"kunjungan kerja|"
    r"agenda internal|"
    r"briefing internal|"
    r"rapat internal"
    r")\b",
    re.IGNORECASE,
)


def is_admin_event(row):
    title = event_name(row)
    description = event_description(row)

    # Rapat atau kegiatan internal bukan event wisata untuk pengguna.
    return bool(
        ADMIN_PATTERN.search(title)
        or ADMIN_PATTERN.search(description)
    )


def load_events():
    path = find_existing_file(
        EVENT_CANDIDATES,
        "EVENT_CSV_PATH",
    )

    if not path:
        log.warning("File event_valid.csv tidak ditemukan.")
        return None

    try:
        rows = read_csv_file(path)
    except Exception:
        log.exception("Gagal membaca file event.")
        return None

    result = []

    for row in rows:
        title = event_name(row)

        if title == "-":
            continue

        # Jika kolom validasi tersedia, gunakan hanya yang valid.
        status = row.get("status_validasi", "").strip().lower()

        if status and not (
            status == "valid"
            or status.startswith("valid ")
        ):
            continue

        if is_admin_event(row):
            continue

        result.append(row)

    log.info("Event valid dan relevan: %s", len(result))
    return result


# ============================================================
# FIELD DESTINASI
# ============================================================

def destination_name(row):
    return get_value(row, [
        "nama_destinasi",
        "nama_wisata",
        "nama",
        "destinasi",
        "destination_name",
        "title",
    ])


def destination_location(row):
    return get_value(row, [
        "alamat_lengkap",
        "alamat_destinasi",
        "alamat",
        "lokasi",
        "location",
        "kabupaten",
        "address",
    ])


def destination_category(row):
    return get_value(row, [
        "kategori_destinasi",
        "kategori",
        "jenis_wisata",
        "category",
        "tipe",
    ])


def destination_description(row):
    return get_value(row, [
        "deskripsi_destinasi",
        "deskripsi",
        "description",
        "ringkasan",
        "detail",
    ])


def destination_rating(row):
    return get_value(row, [
        "rating",
        "rating_destinasi",
        "nilai_rating",
    ])


def load_destinations():
    path = find_existing_file(
        DESTINATION_CANDIDATES,
        "DESTINATION_CSV_PATH",
    )

    if not path:
        log.warning("File destinasi tidak ditemukan.")
        return None

    try:
        rows = read_csv_file(path)
    except Exception:
        log.exception("Gagal membaca file destinasi.")
        return None

    result = []
    seen = set()

    for row in rows:
        name = destination_name(row)

        if name == "-":
            continue

        key = normalize(name)

        if key in seen:
            continue

        seen.add(key)
        result.append(row)

    log.info("Destinasi dimuat: %s", len(result))
    return result


# ============================================================
# TANGGAL EVENT
# ============================================================

MONTHS = {
    "januari": 1, "jan": 1,
    "februari": 2, "feb": 2,
    "maret": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5,
    "juni": 6, "jun": 6,
    "juli": 7, "jul": 7,
    "agustus": 8, "agu": 8, "ags": 8,
    "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "okt": 10,
    "november": 11, "nov": 11,
    "desember": 12, "des": 12,
}

MONTH_NAMES = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember"
]


def parse_event_dates(text):
    text = str(text or "").lower()

    # ISO
    iso_dates = re.findall(r"\d{4}-\d{2}-\d{2}", text)

    if iso_dates:
        parsed = []

        for item in iso_dates:
            try:
                parsed.append(datetime.strptime(item, "%Y-%m-%d").date())
            except ValueError:
                pass

        if parsed:
            return min(parsed), max(parsed)

    # 27-29 November 2026
    range_match = re.search(
        r"(\d{1,2})\s*[-–]\s*(\d{1,2})\s+"
        r"([a-z]+)\s+(\d{4})",
        text,
    )

    if range_match:
        d1, d2, month, year = range_match.groups()
        month_num = MONTHS.get(month)

        if month_num:
            try:
                return (
                    date(int(year), month_num, int(d1)),
                    date(int(year), month_num, int(d2)),
                )
            except ValueError:
                pass

    # 29 November 2026
    matches = re.findall(
        r"(\d{1,2})\s+([a-z]+)\s+(\d{4})",
        text,
    )

    parsed = []

    for day, month, year in matches:
        month_num = MONTHS.get(month)

        if month_num:
            try:
                parsed.append(
                    date(int(year), month_num, int(day))
                )
            except ValueError:
                pass

    if parsed:
        return min(parsed), max(parsed)

    # 29-11-2026 atau 29/11/2026
    for fmt in ("%d-%m-%Y", "%d/%m/%Y"):
        try:
            parsed_date = datetime.strptime(text.strip(), fmt).date()
            return parsed_date, parsed_date
        except ValueError:
            pass

    return None, None


def get_event_range(row):
    return parse_event_dates(event_date_text(row))


def format_event_date(start, end=None):
    if not start:
        return "Tanggal belum tersedia"

    if not end or start == end:
        return f"{start.day} {MONTH_NAMES[start.month - 1]} {start.year}"

    if start.month == end.month and start.year == end.year:
        return (
            f"{start.day}–{end.day} "
            f"{MONTH_NAMES[start.month - 1]} {end.year}"
        )

    return (
        f"{start.day} {MONTH_NAMES[start.month - 1]} "
        f"– {end.day} {MONTH_NAMES[end.month - 1]} {end.year}"
    )


def event_status(row, today=None):
    today = today or current_date()

    start, end = get_event_range(row)

    if not start:
        return "unknown"

    end = end or start

    if end < today:
        return "past"

    if start <= today <= end:
        return "today"

    if start > today:
        return "upcoming"

    return "unknown"


# ============================================================
# JUDUL EVENT
# ============================================================

# Singkatan yang harus tetap huruf besar saat judul diambil dari URL
UPPER_WORDS = {"muri", "mff", "hpn", "smp", "coe", "wwi", "yrki", "sd"}

# Kata sambung yang tetap huruf kecil di tengah judul
SMALL_WORDS = {"di", "dan", "ke", "dari", "untuk", "yang", "dengan", "atau", "pada", "ing"}


def title_from_url(row):
    url = event_url(row)

    if url == "-":
        return ""

    # Ambil bagian terakhir URL, contoh: "festival-paralayang-2026"
    slug = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
    words = [w for w in re.split(r"[-_]+", slug) if w]

    result = []

    for index, word in enumerate(words):
        if word.lower() in UPPER_WORDS:
            result.append(word.upper())

        elif index > 0 and word.lower() in SMALL_WORDS:
            result.append(word.lower())

        else:
            result.append(word.capitalize())

    return " ".join(result)


def short_event_title(row):
    title = clean_text(event_name(row))

    if title == "-":
        return "Event Kulon Progo"

    # Judul hasil scraping sering terpotong ("..."),
    # maka judul lengkap diambil dari URL artikel.
    if re.search(r"\.\.\.|…", title[:90]):
        title = title_from_url(row) or title

    # Normalisasi spasi
    title = re.sub(r"\s+", " ", title).strip()

    # Hapus prefix wilayah
    title = re.sub(
        r"^(?:KULON PROGO|KABUPATEN KULON PROGO)\s*(?:–|—|-|:)\s*",
        "",
        title,
        flags=re.IGNORECASE,
    )

    # Hapus prefix instansi
    title = re.sub(
        r"^(?:Pemkab Kulon Progo|Dinas Pariwisata Kulon Progo)\s*(?:–|—|-|:)\s*",
        "",
        title,
        flags=re.IGNORECASE,
    )

    # Ambil nama event setelah kata "meriahkan"
    # Hanya jika "meriahkan" muncul di awal judul (maksimal 3 kata sebelumnya),
    # contoh: "Ribuan Pelari Meriahkan Half Marathon"
    match = re.search(
        r"^(?:\S+\s+){0,3}?meriahkan\s+(.+)",
        title,
        flags=re.IGNORECASE,
    )

    if match:
        title = match.group(1).strip()

    # Hapus informasi berita setelah separator wilayah
    title = re.split(
        r"\s+(?:KULON PROGO|Kabupaten Kulon Progo)\s*(?:–|—|-|:)\s*",
        title,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]

    # Hapus frasa berita yang sering muncul
    news_patterns = [
        r"\s*[–—-]\s*(?:Menjelang|Dalam rangka|Sebagai bagian dari|"
        r"Untuk memeriahkan|Kesenian tradisional|Ribuan|Pemerintah).*",
        r"\s+(?:turut memeriahkan|menjelang pelaksanaan|dalam rangka).*",
    ]

    for pattern in news_patterns:
        title = re.sub(
            pattern,
            "",
            title,
            flags=re.IGNORECASE,
        )

    # Hilangkan tanda baca di ujung
    title = title.strip(" –—-:.")

    # Rapikan spasi
    title = re.sub(r"\s+", " ", title).strip()

    # Batas panjang judul
    if len(title) > 70:
        title = shorten(title, 67)

    return title or "Event Kulon Progo"

# ============================================================
# DESKRIPSI EVENT
# ============================================================

def short_event_description(row):
    description = clean_text(event_description(row))

    if description == "-":
        return "Informasi event belum tersedia."

    # Hilangkan awalan berita berupa wilayah
    description = re.sub(
        r"^(?:KULON PROGO|KABUPATEN KULON PROGO)\s*(?:–|—|-|:)\s*",
        "",
        description,
        flags=re.IGNORECASE,
    )

    # Hilangkan nama instansi di awal deskripsi
    description = re.sub(
        r"^(?:Dinas Pariwisata Kabupaten Kulon Progo|"
        r"Dinas Pariwisata Kulon Progo|"
        r"Pemerintah Kabupaten Kulon Progo|"
        r"Pemkab Kulon Progo)\s*(?:–|—|-|:)\s*",
        "",
        description,
        flags=re.IGNORECASE,
    )

    # Bersihkan jika prefix wilayah muncul kembali di awal
    description = re.sub(
        r"^Kulon Progo\s*(?:–|—|-|:)\s*",
        "",
        description,
        flags=re.IGNORECASE,
    )

    # Rapikan spasi
    description = re.sub(r"\s+", " ", description).strip()

    # Pisahkan deskripsi menjadi kalimat
    sentences = re.split(r"(?<=[.!?])\s+", description)

    result = ""

    # Ambil kalimat yang informatif, maksimal 220 karakter
    for sentence in sentences:
        sentence = sentence.strip()

        if not sentence:
            continue

        if len(result) + len(sentence) > 220:
            break

        result = (result + " " + sentence).strip()

        if len(result) >= 120:
            break

    # Jika tidak ada kalimat yang berhasil diambil
    if not result:
        result = shorten(description, 220)

    return shorten(result, 220)
# ============================================================
# FORMAT EVENT
# ============================================================

def event_emoji(row):
    text = normalize(
        event_category(row) + " " + event_name(row)
    )

    if any(x in text for x in ["musik", "konser", "festival"]):
        return "🎶"

    if any(x in text for x in ["lari", "marathon", "olahraga"]):
        return "🏃"

    if any(x in text for x in ["budaya", "seni", "tradisi"]):
        return "🎭"

    return "🎉"


def format_event(row, show_url=True):
    start, end = get_event_range(row)

    title = short_event_title(row)
    date_text = format_event_date(start, end)
    location = clean_text(event_location(row))
    description = short_event_description(row)

    if location == "-":
        location = "Lokasi belum tersedia"

    text = (
        f"{event_emoji(row)} <b>{escape_html(title)}</b>\n\n"
        f"📅 {escape_html(date_text)}\n"
        f"📍 {escape_html(location)}\n\n"
        f"{escape_html(description)}"
    )

    url = event_url(row)

    if show_url and url != "-":
        text += (
            f"\n\n🔗 <a href=\"{escape_html(url)}\">"
            "Informasi selengkapnya</a>"
        )

    return text



# ============================================================
# DAFTAR EVENT
# ============================================================

def categorize_events(events):
    today = current_date()

    upcoming = []
    today_events = []
    past = []

    for row in events:
        status = event_status(row, today)

        if status == "upcoming":
            upcoming.append(row)

        elif status == "today":
            today_events.append(row)

        elif status == "past":
            past.append(row)

    # Event akan datang: urut dari tanggal terdekat
    upcoming.sort(
        key=lambda row: get_event_range(row)[0] or date.max
    )

    # Event hari ini
    today_events.sort(
        key=lambda row: get_event_range(row)[0] or date.max
    )

    # Event lampau: urut dari yang terbaru
    past.sort(
        key=lambda row: get_event_range(row)[1] or date.min,
        reverse=True,
    )

    return upcoming, today_events, past


def event_menu_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🔜 Event Akan Datang",
                callback_data="upcoming"
            )
        ],
        [
            InlineKeyboardButton(
                "✨ Event Hari Ini",
                callback_data="today"
            )
        ],
        [
            InlineKeyboardButton(
                "📜 Event Lampau",
                callback_data="past"
            )
        ],
        [
            InlineKeyboardButton(
                "🔎 Cari Event",
                callback_data="search_event"
            )
        ],
    ])


def navigation_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📅 Event",
                callback_data="events"
            ),
            InlineKeyboardButton(
                "🏞️ Wisata",
                callback_data="tourism"
            ),
        ],
        [
            InlineKeyboardButton(
                "🔎 Cari",
                callback_data="search_event"
            ),
            InlineKeyboardButton(
                "🔔 Notifikasi",
                callback_data="notifications"
            ),
        ],
        [
            InlineKeyboardButton(
                "ℹ️ Bantuan",
                callback_data="help"
            ),
        ],
    ])


async def show_event_category(query, category):
    events = load_events()

    # --------------------------------------------------------
    # 1. CEK DATA EVENT
    # --------------------------------------------------------

    if events is None:
        await query.message.reply_text(
            MSG_EVENT_ERROR,
            reply_markup=event_menu_keyboard(),
        )
        return

    # --------------------------------------------------------
    # 2. KELOMPOKKAN EVENT
    # --------------------------------------------------------

    upcoming, today_events, past = categorize_events(events)

    if category == "upcoming":
        rows = upcoming
        heading = "🔜 <b>Event Akan Datang</b>"

    elif category == "today":
        rows = today_events
        heading = "✨ <b>Event Hari Ini</b>"

    elif category == "past":
        rows = past
        heading = "📜 <b>Event Lampau</b>"

    else:
        rows = []
        heading = "📅 <b>Daftar Event</b>"

    # --------------------------------------------------------
    # 3. CEK EVENT KOSONG
    # --------------------------------------------------------

    if not rows:
        await query.message.reply_text(
            heading
            + "\n\nBelum ada event yang tersedia "
            "pada kategori ini.",
            reply_markup=event_menu_keyboard(),
            parse_mode="HTML",
        )
        return

    # --------------------------------------------------------
    # 4. BATASI JUMLAH EVENT
    # --------------------------------------------------------

    rows = rows[:MAX_EVENT]

    # --------------------------------------------------------
    # 5. FORMAT DAFTAR EVENT
    # --------------------------------------------------------

    event_separator = "\n\n━━━━━━━━━━━━━━━━━━\n\n"

    event_blocks = [
        format_event(row)
        for row in rows
    ]

    # --------------------------------------------------------
    # 6. BUAT PESAN BERDASARKAN BATAS TELEGRAM
    # --------------------------------------------------------

    max_message_length = 3800

    messages = []
    current_message = heading + "\n\n"

    for event_text in event_blocks:

        # Jika pesan terlalu panjang, kirim sebagai pesan terpisah
        if (
            len(current_message) + len(event_text)
            > max_message_length
            and current_message.strip()
        ):
            messages.append(current_message)
            current_message = ""

        # Tambahkan pemisah antar event
        if current_message:
            current_message += event_separator

        current_message += event_text

    if current_message.strip():
        messages.append(current_message)

    # --------------------------------------------------------
    # 7. KIRIM PESAN BARU
    #    Tidak mengedit / menghapus pesan sebelumnya
    # --------------------------------------------------------

    for index, message in enumerate(messages):

        is_last_message = index == len(messages) - 1

        await query.message.reply_text(
            text=message,
            parse_mode="HTML",
            disable_web_page_preview=True,
            reply_markup=(
                event_menu_keyboard()
                if is_last_message
                else None
            ),
        )

# ============================================================
# PENCARIAN EVENT
# ============================================================

def search_events(events, keyword):
    keyword_norm = normalize(keyword)

    if not keyword_norm:
        return []

    results = []

    keyword_words = set(keyword_norm.split())

    # Kata yang dipakai untuk pencarian gabungan (kata umum diabaikan)
    ignored_words = {"yang", "dan", "di", "ke", "dari", "event", "acara", "untuk"}

    search_words = [
        word for word in keyword_norm.split()
        if word not in ignored_words
    ]

    for row in events:
        title = normalize(event_name(row))
        location = normalize(event_location(row))
        category = normalize(event_category(row))
        description = normalize(event_description(row))
        event_date = normalize(event_date_text(row))

        score = 0

        # --------------------------------------------
        # 1. JUDUL EVENT (prioritas tertinggi)
        # --------------------------------------------
        if keyword_norm == title:
            score += 100

        elif keyword_norm in title:
            score += 80

        # --------------------------------------------
        # 2. KATEGORI EVENT
        # --------------------------------------------
        if keyword_norm == category:
            score += 70

        elif keyword_norm in category:
            score += 60

        # --------------------------------------------
        # 3. LOKASI
        # --------------------------------------------
        if keyword_norm == location:
            score += 70

        elif keyword_norm in location:
            score += 60

        # --------------------------------------------
        # 4. DESKRIPSI
        # --------------------------------------------
        if keyword_norm in description:
            score += 30

        # Pencarian multi-kata
        elif len(keyword_words) > 1:
            description_words = set(description.split())

            matched_words = keyword_words & description_words

            if len(matched_words) == len(keyword_words):
                score += 20

        # --------------------------------------------
        # 5. TANGGAL / TAHUN
        # --------------------------------------------
        if keyword_norm in event_date:
            score += 50

        # --------------------------------------------
        # 6. KATA KUNCI GABUNGAN
        #    Contoh: "festival pantai glagah"
        #    Dipakai hanya jika pencocokan di atas belum ada hasil
        # --------------------------------------------
        if score == 0 and search_words and len(keyword_words) > 1:
            haystack = (
                f"{title} {location} {category} "
                f"{description} {event_date}"
            )

            if all(word in haystack for word in search_words):
                score += 40

        # --------------------------------------------
        # SIMPAN EVENT YANG RELEVAN
        # --------------------------------------------
        if score > 0:
            results.append((score, row))

    # --------------------------------------------
    # URUTKAN BERDASARKAN RELEVANSI
    # --------------------------------------------
    results.sort(
        key=lambda item: item[0],
        reverse=True,
    )

    return [
        row
        for score, row in results[:MAX_EVENT]
    ]
# ============================================================
# DESTINASI WISATA
# ============================================================

CATEGORY_KEYWORDS = {
    "pantai": ["pantai", "beach"],
    "desa wisata": ["desa wisata", "kampung wisata"],
    "wisata air": [
        "waterpark", "kolam", "pemandian", "waduk",
        "sungai", "taman air",
    ],
    "panorama": [
        "panorama", "pemandangan", "view", "sunset",
        "sunrise", "spot foto",
    ],
    "wisata alam": [
        "hutan", "bukit", "gunung", "air terjun",
        "goa", "alam", "puncak",
    ],
}


def classify_destination(row):
    name = normalize(destination_name(row))
    category = normalize(destination_category(row))
    description = normalize(destination_description(row))

    text = f"{name} {category} {description}"

    # Kategori spesifik diprioritaskan.
    if any(k in text for k in CATEGORY_KEYWORDS["pantai"]):
        return "pantai"

    if any(k in text for k in CATEGORY_KEYWORDS["desa wisata"]):
        return "desa wisata"

    if any(k in text for k in CATEGORY_KEYWORDS["wisata air"]):
        return "wisata air"

    if any(k in text for k in CATEGORY_KEYWORDS["panorama"]):
        return "panorama"

    if any(k in text for k in CATEGORY_KEYWORDS["wisata alam"]):
        return "wisata alam"

    return "lainnya"


def category_key(category):
    n = normalize(category)

    if "pantai" in n:
        return "pantai"

    if "desa" in n:
        return "desa wisata"

    if "air" in n:
        return "wisata air"

    if "panorama" in n:
        return "panorama"

    return "wisata alam"


def get_destinations_by_category(destinations, category):
    key = category_key(category)

    return [
        row for row in destinations
        if classify_destination(row) == key
    ]


def search_destinations(keyword, destinations, category=None):
    results = []

    for row in destinations:
        name = normalize(destination_name(row))

        if category and classify_destination(row) != category:
            continue

        q = normalize(keyword)

        if not q or not name:
            continue

        if q == name:
            score = 1.0

        elif q in name or name in q:
            score = 0.95

        else:
            score = SequenceMatcher(None, q, name).ratio()

        if score >= 0.68:
            results.append((score, row))

    results.sort(key=lambda item: item[0], reverse=True)

    return [row for _, row in results[:MAX_DESTINATION]]


# ============================================================
# EVENT TERKAIT DESTINASI
# ============================================================

def related_events(destination, events):
    destination_name_norm = normalize(destination_name(destination))

    if not destination_name_norm:
        return []

    matches = []

    for row in events:
        title = normalize(event_name(row))
        location = normalize(event_location(row))

        # Pencocokan nama destinasi pada judul atau lokasi event
        if (
            destination_name_norm in title
            or destination_name_norm in location
        ):
            matches.append(row)

    # Urutkan berdasarkan tanggal event (tanggal kosong paling akhir)
    matches.sort(
        key=lambda row: get_event_range(row)[0] or date.max
    )

    # Batas jumlah event ditentukan di format_destination
    return matches


# ============================================================
# LINK GOOGLE MAPS
# ============================================================

def google_maps_link(destination):
    # Pakai link dari dataset jika tersedia
    link = get_value(destination, [
        "google_maps",
        "link_google_maps",
        "maps_url",
        "link_maps",
        "gmaps",
    ])

    if link.startswith("http"):
        return link

    # Jika tidak ada, buat link pencarian Google Maps dari nama dan alamat
    name = destination_name(destination)
    location = destination_location(destination)

    search_text = f"{name} {location}"

    if "kulon progo" not in normalize(search_text):
        search_text += " Kulon Progo"

    return (
        "https://www.google.com/maps/search/?api=1&query="
        + quote(search_text)
    )


# ============================================================
# DETAIL DESTINASI
# ============================================================

def format_destination(destination, events):
    name = destination_name(destination)
    location = destination_location(destination)
    category = destination_category(destination)
    description = destination_description(destination)
    rating = destination_rating(destination)

    if location == "-":
        location = "Kulon Progo"

    text = (
        f"🏞️ <b>{escape_html(name)}</b>\n\n"
        f"📍 {escape_html(location)}\n"
        f"🏷️ {escape_html(category)}"
    )

    if rating != "-":
        text += f"\n⭐ {escape_html(rating)}"

    if description != "-":
        text += f"\n\nℹ️ {escape_html(shorten(description, 350))}"

    text += (
        f"\n\n🗺️ <a href=\"{escape_html(google_maps_link(destination))}\">"
        "Lihat lokasi di Google Maps</a>"
    )

    # Ambil event yang berkaitan dengan destinasi
    related = related_events(destination, events)

    upcoming_events = []
    past_events = []

    for row in related:
        status = event_status(row)

        if status in ("upcoming", "today"):
            upcoming_events.append(row)

        elif status == "past":
            past_events.append(row)

    # Event mendatang: tanggal terdekat lebih dulu, maksimal 3
    upcoming_events = upcoming_events[:MAX_RELATED_EVENT]

    # Event lampau: tanggal terbaru lebih dulu, maksimal 3
    past_events = list(reversed(past_events))[:MAX_RELATED_EVENT]

    # Batas aman panjang pesan Telegram
    max_message_length = 3800

    # EVENT MENDATANG
    # Bagian ini hanya muncul jika destinasi punya event (lengkap dengan URL)
    if upcoming_events:
        text += "\n\n🔜 <b>Event Mendatang</b>"

        for row in upcoming_events:
            block = "\n\n" + format_event(row)

            if len(text) + len(block) > max_message_length:
                break

            text += block

    # EVENT LAMPAU
    # Hanya sebagai referensi, tanpa URL, dan hanya muncul jika ada
    if past_events:
        text += "\n\n📜 <b>Event Lampau</b>"

        for row in past_events:
            block = "\n\n" + format_event(row, show_url=False)

            if len(text) + len(block) > max_message_length:
                break

            text += block

    return text


# ============================================================
# SUBSCRIBER NOTIFIKASI
# ============================================================

def read_subscribers():
    try:
        if not SUBSCRIBER_FILE.exists():
            return set()

        data = json.loads(
            SUBSCRIBER_FILE.read_text(encoding="utf-8")
        )

        return set(str(user_id) for user_id in data)

    except Exception as e:
        log.warning("Subscriber tidak dapat dibaca: %s", e)
        return set()


def save_subscribers(subscribers):
    SUBSCRIBER_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    SUBSCRIBER_FILE.write_text(
        json.dumps(sorted(subscribers), indent=2),
        encoding="utf-8",
    )


def subscribe(user_id):
    subscribers = read_subscribers()
    subscribers.add(str(user_id))
    save_subscribers(subscribers)


def unsubscribe(user_id):
    subscribers = read_subscribers()
    subscribers.discard(str(user_id))
    save_subscribers(subscribers)


# ============================================================
# KIRIM PESAN
# ============================================================

async def send_message(
    update,
    text,
    reply_markup=None,
):
    if update.message:
        await update.message.reply_text(
            text,
            reply_markup=reply_markup,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )


async def safe_edit(query, text, reply_markup=None):
    # Edit pesan lama. Jika gagal, kirim sebagai pesan baru.
    try:
        await query.edit_message_text(
            text,
            reply_markup=reply_markup,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )

    except BadRequest as e:
        # Isi pesan sama persis: tidak perlu dikirim ulang
        if "message is not modified" in str(e).lower():
            return

        log.warning("Gagal mengedit pesan, kirim pesan baru: %s", e)

        await query.message.reply_text(
            text,
            reply_markup=reply_markup,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )


# ============================================================
# MENU EVENT
# ============================================================

async def show_events_menu(update, context):
    context.user_data["mode"] = None

    await send_message(
        update,
        "📅 <b>Daftar Event</b>\n\n"
        "Pilih kategori event yang ingin kamu lihat.",
        event_menu_keyboard(),
    )


# ============================================================
# MENU PENCARIAN
# ============================================================

async def ask_event_search(update, context):
    context.user_data["mode"] = MODE_SEARCH_EVENT

    await update.message.reply_text(
        SEARCH_TEXT,
        parse_mode="HTML",
    )


async def handle_event_search(update, context, keyword):
    events = load_events()

    if events is None:
        await send_message(
            update,
            MSG_EVENT_ERROR,
            navigation_keyboard(),
        )
        return

    keyword = clean_text(keyword)

    if not keyword:
        await update.message.reply_text(
            "Kata kunci pencarian tidak boleh kosong.\n\n"
            "Silakan ketik nama event, lokasi, "
            "jenis kegiatan, atau kata kunci lainnya."
        )
        return

    results = search_events(events, keyword)

    if not results:
        await send_message(
            update,
            "🔎 Event tidak ditemukan.\n\n"
            "Coba gunakan kata kunci lain, seperti nama lokasi, "
            "jenis kegiatan, atau tahun event.",
            navigation_keyboard(),
        )
        return

    # Batasi jumlah hasil pencarian
    results = results[:MAX_EVENT]

    # Format hasil mengikuti format Daftar Event
    heading = (
        f"🔎 <b>Hasil: {escape_html(keyword)}</b>\n\n"
    )

    separator = "\n\n━━━━━━━━━━━━━━━━━━\n\n"

    event_texts = [
        format_event(row)
        for row in results
    ]

    # Pecah menjadi beberapa pesan jika melebihi batas Telegram
    max_message_length = 3800

    messages = []
    blocks = []
    length = len(heading)

    for event_text in event_texts:
        if blocks and length + len(event_text) > max_message_length:
            messages.append(blocks)
            blocks = []
            length = 0

        blocks.append(event_text)
        length += len(event_text) + len(separator)

    messages.append(blocks)

    for index, blocks in enumerate(messages):
        text = separator.join(blocks)

        # Judul hasil hanya ada di pesan pertama
        if index == 0:
            text = heading + text

        is_last_message = index == len(messages) - 1

        await send_message(
            update,
            text,
            navigation_keyboard() if is_last_message else None,
        )

# ============================================================
# MENU WISATA
# ============================================================

def tourism_keyboard():
    buttons = []

    for i, category in enumerate(TOURISM_CATEGORIES):
        buttons.append([
            InlineKeyboardButton(
                category,
                callback_data=f"tourism_cat_{i}",
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            "🏠 Menu Utama",
            callback_data="home",
        )
    ])

    return InlineKeyboardMarkup(buttons)


async def show_tourism_menu(update, context):
    context.user_data["mode"] = MODE_SELECT_CATEGORY
    context.user_data["selected_category"] = None

    await send_message(
        update,
        "🏞️ <b>Wisata Kulon Progo</b>\n\n"
        "Pilih kategori wisata yang ingin kamu jelajahi.",
        tourism_keyboard(),
    )


def destination_choice_keyboard(results):
    # Tombol pilihan jika hasil pencarian destinasi lebih dari satu
    buttons = []

    for i, row in enumerate(results):
        buttons.append([
            InlineKeyboardButton(
                destination_name(row),
                callback_data=f"destination_select_{i}",
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            "🏠 Menu Utama",
            callback_data="home",
        )
    ])

    return InlineKeyboardMarkup(buttons)


async def handle_destination_search(update, context, keyword):
    destinations = load_destinations()

    if destinations is None:
        await send_message(
            update,
            MSG_DESTINATION_ERROR,
            navigation_keyboard(),
        )
        return

    keyword = clean_text(keyword)

    if not keyword:
        await send_message(
            update,
            "Nama destinasi tidak boleh kosong.\n\n"
            "Silakan ketik nama destinasi yang ingin kamu cari.",
        )
        return

    # Cari hanya pada kategori yang dipilih pengguna
    category = context.user_data.get("selected_category")
    category_filter = category_key(category) if category else None

    results = search_destinations(
        keyword,
        destinations,
        category_filter,
    )

    if not results:
        await send_message(
            update,
            "🏞️ Destinasi tidak ditemukan.\n\n"
            "Coba ketik nama destinasi lain, atau pilih kategori wisata lain.",
            tourism_keyboard(),
        )
        return

    # Jika hasil hanya satu atau namanya sama persis, langsung tampilkan detail
    exact = normalize(destination_name(results[0])) == normalize(keyword)

    if len(results) == 1 or exact:
        events = load_events() or []

        await send_message(
            update,
            format_destination(results[0], events),
            navigation_keyboard(),
        )
        return

    # Jika ada beberapa hasil, pengguna memilih salah satu
    context.user_data["destination_results"] = results

    await send_message(
        update,
        "🏞️ <b>Hasil Pencarian Destinasi</b>\n\n"
        "Pilih destinasi yang kamu maksud.",
        destination_choice_keyboard(results),
    )


async def show_tourism_category(query, context, category):
    destinations = load_destinations()

    if destinations is None:
        try:
            await query.message.delete()
        except Exception as e:
            log.warning("Gagal menghapus menu wisata: %s", e)

        await query.message.reply_text(
            MSG_DESTINATION_ERROR,
            parse_mode="HTML",
        )
        return

    results = get_destinations_by_category(
        destinations,
        category,
    )

    if not results:
        try:
            await query.message.delete()
        except Exception as e:
            log.warning("Gagal menghapus menu kategori: %s", e)

        await query.message.reply_text(
            f"🏞️ <b>{escape_html(category)}</b>\n\n"
            "Belum ada destinasi yang tersedia pada kategori ini.\n\n"
            "Silakan pilih kategori wisata lainnya melalui menu Wisata.",
            parse_mode="HTML",
        )
        return

    context.user_data["selected_category"] = category
    context.user_data["mode"] = MODE_SEARCH_DESTINATION

    # Hapus menu kategori setelah kategori dipilih
    try:
        await query.message.delete()
    except Exception as e:
        log.warning("Gagal menghapus menu kategori wisata: %s", e)

    # Kirim prompt pencarian sebagai pesan baru
    await query.message.reply_text(
        f"🏞️ <b>{escape_html(category)}</b>\n\n"
        "Destinasi apa yang ingin kamu cari?\n\n"
        "Ketik nama destinasi yang ingin kamu lihat. "
        "Bot akan mencari destinasi sesuai kategori yang kamu pilih.",
        parse_mode="HTML",
    )

# ============================================================
# MENU NOTIFIKASI
# ============================================================

async def show_notification_menu(update, context):
    user_id = str(update.effective_user.id)
    subscribers = read_subscribers()
    active = user_id in subscribers

    context.user_data["notification_active"] = active

    if active:
        status = "🟢 Status langganan: <b>Aktif</b>"

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔕 Nonaktifkan Notifikasi", callback_data="notif_off")],
            [InlineKeyboardButton("🏠 Menu Utama", callback_data="home")],
        ])

    else:
        status = "⚪ Status langganan: <b>Belum aktif</b>"

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔔 Aktifkan Notifikasi", callback_data="notif_on")],
            [InlineKeyboardButton("🏠 Menu Utama", callback_data="home")],
        ])

    text = (
        "🔔 <b>Notifikasi WisataKP</b>\n\n"
        "Jangan lewatkan event menarik di Kulon Progo!\n"
        "Aktifkan notifikasi untuk mendapatkan pengingat otomatis "
        "H-1 sebelum event dilaksanakan melalui Telegram.\n\n"
        + status
    )

    await send_message(
        update,
        text,
        keyboard,
    )


# ============================================================
# CALLBACK BUTTON
# ============================================================

async def callback_router(update, context):
    query = update.callback_query

    await query.answer()

    data = query.data

    # MENU UTAMA
    if data == "home":
        context.user_data["mode"] = None

        await safe_edit(
            query,
            WELCOME_TEXT,
            navigation_keyboard(),
        )
        return

    # EVENT
    if data == "events":
        await safe_edit(
            query,
            "📅 <b>Daftar Event</b>\n\n"
            "Pilih kategori event yang ingin kamu lihat.",
            event_menu_keyboard(),
        )
        return

    if data == "upcoming":
        await show_event_category(query, "upcoming")
        return

    if data == "today":
        await show_event_category(query, "today")
        return

    if data == "past":
        await show_event_category(query, "past")
        return

    if data == "search_event":
        context.user_data["mode"] = MODE_SEARCH_EVENT

        await safe_edit(
            query,
            SEARCH_TEXT,
            navigation_keyboard(),
        )
        return

    # WISATA
    if data == "tourism":
        context.user_data["mode"] = MODE_SELECT_CATEGORY

        await safe_edit(
            query,
            "🏞️ <b>Wisata Kulon Progo</b>\n\n"
            "Pilih kategori wisata yang ingin kamu jelajahi.",
            tourism_keyboard(),
        )
        return

    if data.startswith("tourism_cat_"):
        try:
            index = int(data.rsplit("_", 1)[1])
            category = TOURISM_CATEGORIES[index]
        except (ValueError, IndexError):
            await query.answer(
                "Kategori tidak ditemukan.",
                show_alert=True,
            )
            return

        await show_tourism_category(
            query,
            context,
            category,
        )
        return

    # DETAIL DESTINASI
    if data.startswith("destination_select_"):
        try:
            index = int(data.rsplit("_", 1)[1])
            destinations = context.user_data.get(
                "destination_results", []
            )
            destination = destinations[index]
        except (ValueError, IndexError):
            await query.answer(
                "Destinasi tidak ditemukan.",
                show_alert=True,
            )
            return

        events = load_events() or []

        await safe_edit(
            query,
            format_destination(destination, events),
            navigation_keyboard(),
        )
        return

    # NOTIFIKASI
    if data == "notifications":
        user_id = str(query.from_user.id)
        active = user_id in read_subscribers()

        context.user_data["notification_active"] = active

        if active:
            text = (
                "🔔 <b>Notifikasi WisataKP</b>\n\n"
                "Status: 🟢 <b>Aktif</b>\n\n"
                "Kamu akan menerima pengingat otomatis H-1 sebelum event dilaksanakan."
            )

            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔕 Nonaktifkan", callback_data="notif_off")],
                [InlineKeyboardButton("🏠 Menu Utama", callback_data="home")],
            ])

        else:
            text = (
                "🔔 <b>Notifikasi WisataKP</b>\n\n"
                "Jangan lewatkan event menarik di Kulon Progo!\n\n"
                "Aktifkan notifikasi untuk menerima pengingat otomatis H-1 sebelum event dilaksanakan."
            )

            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔔 Aktifkan", callback_data="notif_on")],
                [InlineKeyboardButton("🏠 Menu Utama", callback_data="home")],
            ])

        await safe_edit(query, text, keyboard)
        return

    if data == "notif_on":
        user_id = query.from_user.id

        subscribe(user_id)

        context.user_data["notification_active"] = True

        await safe_edit(
            query,
            "✅ <b>Notifikasi berhasil diaktifkan!</b>\n\n"
            "Akun Telegram telah terdaftar sebagai subscriber WisataKP.\n"
            "Pengingat event akan dikirim otomatis melalui Telegram "
            "pada H-1 sebelum event dilaksanakan.",
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔕 Nonaktifkan", callback_data="notif_off")],
                [InlineKeyboardButton("🏠 Menu Utama", callback_data="home")],
            ]),
        )
        return

    if data == "notif_off":
        user_id = query.from_user.id

        unsubscribe(user_id)

        context.user_data["notification_active"] = False

        await safe_edit(
            query,
            "🔕 <b>Notifikasi berhasil dinonaktifkan.</b>\n\n"
            "Akun Telegram sudah dihapus dari daftar subscriber.",
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔔 Aktifkan", callback_data="notif_on")],
                [InlineKeyboardButton("🏠 Menu Utama", callback_data="home")],
            ]),
        )
        return

    # BANTUAN
    if data == "help":
        await safe_edit(
            query,
            HELP_TEXT,
            navigation_keyboard(),
        )
        return


# ============================================================
# TEXT ROUTER
# ============================================================

async def text_router(update, context):
    if not update.message or not update.message.text:
        return

    text = update.message.text.strip()
    mode = context.user_data.get("mode")

    # Menu daftar event
    if text == MENU_EVENT:
        context.user_data["mode"] = None

        await send_message(
            update,
            "📅 <b>Daftar Event</b>\n\n"
            "Pilih kategori event yang ingin kamu lihat.",
            event_menu_keyboard(),
        )
        return

    # Menu pencarian
    if text == MENU_SEARCH:
        context.user_data["mode"] = MODE_SEARCH_EVENT

        await send_message(
            update,
            SEARCH_TEXT,
            navigation_keyboard(),
        )
        return

    # Menu wisata
    if text == MENU_TOURISM:
        context.user_data["mode"] = None

        await show_tourism_menu(
            update,
            context,
        )
        return

    # Menu notifikasi
    if text == MENU_NOTIFICATION:
        context.user_data["mode"] = None

        await show_notification_menu(
            update,
            context,
        )
        return

    # Menu bantuan
    if text == MENU_HELP:
        context.user_data["mode"] = None

        await send_message(
            update,
            HELP_TEXT,
            navigation_keyboard(),
        )
        return

    # Command teks untuk kembali ke menu
    if normalize(text) in {"menu", "menu utama", "kembali"}:
        context.user_data["mode"] = None

        await send_message(
            update,
            WELCOME_TEXT,
            navigation_keyboard(),
        )
        return

    # Pencarian event
    if mode == MODE_SEARCH_EVENT:
        await handle_event_search(
            update,
            context,
            text,
        )
        return

    # Pencarian destinasi
    if mode == MODE_SEARCH_DESTINATION:
        await handle_destination_search(
            update,
            context,
            text,
        )
        return

    # Belum memilih kategori
    if mode == MODE_SELECT_CATEGORY:
        await send_message(
            update,
            "Pilih kategori wisata terlebih dahulu melalui tombol yang tersedia.",
            tourism_keyboard(),
        )
        return

    # Pesan bebas di luar mode
    await send_message(
        update,
        "Silakan pilih menu WisataKP yang tersedia di bawah.",
        navigation_keyboard(),
    )


# ============================================================
# COMMAND
# ============================================================

async def start(update, context):
    context.user_data["mode"] = None

    await update.message.reply_text(
        WELCOME_TEXT,
        reply_markup=MAIN_KEYBOARD,
        parse_mode="HTML",
    )


async def menu_command(update, context):
    context.user_data["mode"] = None

    await update.message.reply_text(
        WELCOME_TEXT,
        reply_markup=MAIN_KEYBOARD,
        parse_mode="HTML",
    )


async def stop_command(update, context):
    unsubscribe(update.effective_user.id)

    context.user_data["mode"] = None

    await update.message.reply_text(
        "🔕 Notifikasi berhasil dinonaktifkan.",
        reply_markup=MAIN_KEYBOARD,
    )


# ============================================================
# ERROR HANDLER
# ============================================================

async def error_handler(update, context):
    error = context.error

    if isinstance(error, Forbidden):
        log.warning("Bot tidak dapat mengirim pesan: Forbidden")

    elif isinstance(error, BadRequest):
        log.warning("Telegram BadRequest: %s", error)

    elif isinstance(error, (NetworkError, TimedOut)):
        log.warning("Gangguan jaringan Telegram: %s", error)

    else:
        log.exception(
            "Terjadi error ketika memproses update:",
            exc_info=error,
        )


# ============================================================
# MAIN
# ============================================================

def main():
    if not TOKEN:
        raise ValueError(
            "TELEGRAM_BOT_TOKEN belum ditemukan.\n"
            "Pastikan file .env berada di root project WisataKP."
        )

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", menu_command))
    app.add_handler(CommandHandler("stop", stop_command))

    app.add_handler(
        CallbackQueryHandler(callback_router)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            text_router,
        )
    )

    app.add_error_handler(error_handler)

    log.info("=" * 50)
    log.info("WisataKP Telegram Bot aktif")
    log.info("Project root: %s", PROJECT_ROOT)
    log.info("=" * 50)

    app.run_polling()


if __name__ == "__main__":
    main()