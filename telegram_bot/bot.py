# ============================================================
# WISATAKP TELEGRAM BOT
# Menu: Event (Akan Datang / Lampau), Notifikasi, Bantuan
# ============================================================

import csv
import json
import logging
import os
import re
import unicodedata
import html
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.error import Forbidden, BadRequest, NetworkError, TimedOut
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters


# BAGIAN KONFIGURASI: mengatur lokasi proyek, token, zona waktu, dan batas data event.
BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent if BASE_DIR.name == "telegram_bot" else BASE_DIR
try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

# Token bot diambil dari environment variable agar tidak ditulis langsung di source code.
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
# Zona waktu yang digunakan untuk menentukan tanggal event di Indonesia (WIB).
WIB = timezone(timedelta(hours=7))
# Batas maksimum event yang ditampilkan dalam satu kategori.
MAX_EVENT = 30


logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("WisataKP")


EVENT_CANDIDATES = [
    PROJECT_ROOT / "data" / "events" / "event_valid.csv",
    PROJECT_ROOT / "data" / "event_valid.csv",
    PROJECT_ROOT / "event_valid.csv",
    BASE_DIR / "event_valid.csv",
]
# File JSON untuk menyimpan ID pengguna yang berlangganan notifikasi.
SUBSCRIBER_FILE = PROJECT_ROOT / "data" / "telegram_subscribers.json"


MENU_EVENT = "📅 Event"
MENU_NOTIFICATION = "🔔 Notifikasi"
MENU_HELP = "ℹ️ Bantuan"
MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [[MENU_EVENT], [MENU_NOTIFICATION], [MENU_HELP]],
    resize_keyboard=True,
    input_field_placeholder="Pilih menu WisataKP",
)


WELCOME_TEXT = (
    "👋 <b>Selamat datang di WisataKP!</b>\n\n"
    "Temukan informasi event wisata di Kulon Progo.\n\n"
    "Silakan pilih menu yang tersedia."
)
HELP_TEXT = (
    "ℹ️ <b>Bantuan WisataKP</b>\n\n"
    "📅 <b>Event</b> — melihat event yang akan datang dan event lampau.\n\n"
    "🔔 <b>Notifikasi</b> — aktifkan atau nonaktifkan pengingat event.\n"
    "Pengingat dikirim kepada pengguna yang berlangganan pada H-1 sebelum event berlangsung.\n\n"
    "Gunakan tombol menu di bawah chat untuk kembali ke menu utama."
)
MSG_EVENT_ERROR = "⚠️ Data event belum dapat dibaca."
EMPTY_VALUES = {"", "-", "nan", "none", "null", "n/a", "na"}
MONTHS = {
    "januari": 1, "jan": 1, "februari": 2, "feb": 2, "maret": 3, "mar": 3,
    "april": 4, "apr": 4, "mei": 5, "juni": 6, "jun": 6, "juli": 7, "jul": 7,
    "agustus": 8, "agu": 8, "ags": 8, "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "okt": 10, "november": 11, "nov": 11, "desember": 12, "des": 12,
}
MONTH_NAMES = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"]


# BAGIAN UTILITAS: fungsi kecil yang dipakai berulang untuk membersihkan dan menyiapkan data.
# Mengambil tanggal saat ini berdasarkan zona waktu WIB.
def current_date():
    return datetime.now(WIB).date()



# Membersihkan teks dari tag HTML, baris baru, tab, dan spasi berlebih.
def clean_text(text):
    text = str(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[\r\n\t]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()



# Menormalkan teks menjadi huruf kecil, menghapus aksen dan karakter non-alfanumerik.
def normalize(text):
    text = str(text or "").lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", text)).strip()



# Memendekkan teks agar pesan Telegram tidak terlalu panjang.
def shorten(text, limit=220):
    text = clean_text(text)
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(".,:;") + "..."



# Mengambil nilai kolom CSV berdasarkan beberapa kemungkinan nama kolom (alias).
def get_value(row, aliases, default="-"):
    for key in aliases:
        value = str(row.get(key, "") or "").strip()
        if value.lower() not in EMPTY_VALUES:
            return value
    return default



# Membaca file CSV, mencoba beberapa encoding, mendeteksi pemisah kolom, lalu menyiapkan baris data.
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
        raise ValueError("Encoding CSV tidak dikenali")
    first_line = text.splitlines()[0] if text.strip() else ""
    delimiter = max([",", ";", "\t"], key=first_line.count)
    rows = []
    for row in csv.DictReader(text.splitlines(), delimiter=delimiter):
        clean_row = {str(k).strip().lower(): str(v or "").strip() for k, v in row.items() if k}
        if any(clean_row.values()):
            rows.append(clean_row)
    return rows


# Menentukan file CSV event yang akan digunakan, termasuk jika path diatur melalui environment variable.
def find_event_file():
    custom = os.getenv("EVENT_CSV_PATH")
    if custom:
        p = Path(custom).expanduser()
        if p.is_file():
            return p
    return next((p for p in EVENT_CANDIDATES if p.is_file()), None)


# Helper untuk mengambil nama/judul event dari kolom CSV yang mungkin berbeda penamaannya.
def event_name(row):
    return get_value(row, ["nama_event", "judul_event", "judul", "title", "nama"])

# Helper untuk mengambil informasi tanggal event.
def event_date_text(row):
    return get_value(row, ["tanggal_event_ekstrak", "tanggal_event", "tanggal", "date"])

# Helper untuk mengambil lokasi pelaksanaan event.
def event_location(row):
    return get_value(row, ["lokasi_event_ekstrak", "lokasi_event", "lokasi", "location"])

# Helper untuk mengambil deskripsi event.
def event_description(row):
    return get_value(row, ["deskripsi_event", "deskripsi", "description", "ringkasan", "summary"])

# Helper untuk mengambil URL sumber informasi event jika berupa tautan HTTP/HTTPS.
def event_url(row):
    url = get_value(row, ["url", "link", "link_artikel", "source_url"])
    return url if url.startswith("http") else "-"



# Mengubah teks tanggal event menjadi objek date. Mendukung beberapa format dan rentang tanggal.
def parse_event_dates(text):
    text = str(text or "").lower()
    iso_dates = re.findall(r"\d{4}-\d{2}-\d{2}", text)
    if iso_dates:
        parsed = []
        for value in iso_dates:
            try:
                parsed.append(datetime.strptime(value, "%Y-%m-%d").date())
            except ValueError:
                pass
        if parsed:
            return min(parsed), max(parsed)

    range_match = re.search(r"(\d{1,2})\s*[-–]\s*(\d{1,2})\s+([a-z]+)\s+(\d{4})", text)
    if range_match:
        d1, d2, month, year = range_match.groups()
        month_num = MONTHS.get(month)
        if month_num:
            try:
                return date(int(year), month_num, int(d1)), date(int(year), month_num, int(d2))
            except ValueError:
                pass

    matches = re.findall(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})", text)
    parsed = []
    for day, month, year in matches:
        month_num = MONTHS.get(month)
        if month_num:
            try:
                parsed.append(date(int(year), month_num, int(day)))
            except ValueError:
                pass
    if parsed:
        return min(parsed), max(parsed)

    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(text.strip(), fmt).date()
            return d, d
        except ValueError:
            continue
    return None, None



# Mengambil tanggal mulai dan selesai event dari data satu baris CSV.
def get_event_range(row):
    return parse_event_dates(event_date_text(row))


# Menampilkan tanggal event dalam format Indonesia yang lebih mudah dibaca.
def format_event_date(start, end=None):
    if not start:
        return "Tanggal belum tersedia"
    if not end or start == end:
        return f"{start.day} {MONTH_NAMES[start.month - 1]} {start.year}"
    if start.month == end.month and start.year == end.year:
        return f"{start.day}–{end.day} {MONTH_NAMES[start.month - 1]} {end.year}"
    return f"{start.day} {MONTH_NAMES[start.month - 1]} – {end.day} {MONTH_NAMES[end.month - 1]} {end.year}"


# Memuat data event dari CSV dan menyaring data yang tidak valid atau tidak memiliki nama event.
def load_events():
    path = find_event_file()
    if not path:
        log.warning("event_valid.csv tidak ditemukan")
        return None
    try:
        rows = read_csv_file(path)
    except Exception:
        log.exception("Gagal membaca CSV event")
        return None
    valid_rows = []
    for row in rows:
        if event_name(row) == "-":
            continue
        validation = row.get("status_validasi", "").strip().lower()
        if validation and not (validation == "valid" or validation.startswith("valid ")):
            continue
        valid_rows.append(row)
    log.info("Event dimuat: %d", len(valid_rows))
    return valid_rows



# Mengambil judul event yang bersih dari hasil scraping.
def short_event_title(row):
    title = clean_text(event_name(row))

    if title == "-":
        return "Event Wisata Kulon Progo"

    # Jika judul merupakan gabungan judul dan snippet,
    # ambil bagian sebelum tanda elipsis.
    title = re.split(r"\.\.\.|…", title, maxsplit=1)[0]

    # Menghapus awalan nama wilayah dan instansi.
    title = re.sub(
        r"^(?:KULON PROGO|KABUPATEN KULON PROGO|PEMKAB KULON PROGO|"
        r"PEMERINTAH KABUPATEN KULON PROGO|DINAS PARIWISATA KULON PROGO)"
        r"\s*(?:[-–—:]\s*)?",
        "",
        title,
        flags=re.I
    )

    # Menghapus embel-embel wilayah di akhir judul.
    title = re.sub(
        r"\s*[-–—,:]\s*(?:KABUPATEN\s+)?KULON PROGO\s*$",
        "",
        title,
        flags=re.I
    )

    # Merapikan spasi dan tanda baca.
    title = re.sub(r"\s+", " ", title).strip(" –—-:.,")

    if not title:
        return "Event Wisata Kulon Progo"

    return title

# Memilih dan merapikan deskripsi event agar ringkas untuk ditampilkan di Telegram.
def short_event_description(row):
    description = clean_text(event_description(row))
    if description == "-":
        return "Informasi event belum tersedia."
    description = re.sub(r"^(?:KULON PROGO|KABUPATEN KULON PROGO)\s*(?:–|—|-|:)\s*", "", description, flags=re.I)
    description = re.sub(r"^(?:Dinas Pariwisata Kabupaten Kulon Progo|Dinas Pariwisata Kulon Progo|Pemerintah Kabupaten Kulon Progo|Pemkab Kulon Progo)\s*(?:–|—|-|:)\s*", "", description, flags=re.I)
    sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", description).strip())
    selected = []
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if sum(len(x) for x in selected) + len(sentence) > 300:
            break
        selected.append(sentence)
        if len(selected) >= 4:
            break
    return shorten(" ".join(selected) if selected else description, 300)


# Menyusun detail event menjadi pesan Telegram dengan judul, tanggal, lokasi, deskripsi, dan tautan.
def format_event(row):
    start, end = get_event_range(row)
    title = short_event_title(row)
    date_text = format_event_date(start, end)
    location = clean_text(event_location(row))
    if location == "-":
        location = "Lokasi belum tersedia"
    description = short_event_description(row)
    url = event_url(row)
    message = (
        f"🎉 <b>{html.escape(title)}</b>\n\n"
        f"📅 {html.escape(date_text)}\n"
        f"📍 {html.escape(location)}\n\n"
        f"{html.escape(description)}"
    )
    if url != "-":
        message += f'\n\n🔗 <a href="{html.escape(url, quote=True)}">Informasi selengkapnya</a>'
    return message



# Memisahkan event menjadi event akan datang dan event lampau berdasarkan tanggal. Event hari ini masuk kategori akan datang.
def categorize_events(events):
    today = current_date()
    upcoming, past = [], []
    for row in events:
        start, end = get_event_range(row)
        if not start:
            continue
        end = end or start

        # Event hari ini tetap masuk Upcoming karena belum berlalu.
        if end >= today:
            upcoming.append(row)
        else:
            past.append(row)

    # Upcoming diurutkan dari event terdekat.
    upcoming.sort(key=lambda row: get_event_range(row)[0] or date.max)

    # Past diurutkan dari event terbaru, lalu hanya mengambil 5.
    past.sort(
        key=lambda row: get_event_range(row)[1] or date.min,
        reverse=True
    )
    past = past[:5]

    return upcoming, past

# Membuat tombol inline untuk membuka kategori event akan datang, event lampau, atau kembali ke menu utama.
def event_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔜 Event Akan Datang", callback_data="events_upcoming")],
        [InlineKeyboardButton("📜 Event Lampau", callback_data="events_past")],
        [InlineKeyboardButton("🏠 Menu Utama", callback_data="home")],
    ])


# Membuat tombol notifikasi sesuai status langganan pengguna.
def notification_keyboard(active):
    if active:
        rows = [[InlineKeyboardButton("🔕 Nonaktifkan Notifikasi", callback_data="notif_off")]]
    else:
        rows = [[InlineKeyboardButton("🔔 Aktifkan Notifikasi", callback_data="notif_on")]]
    rows.append([InlineKeyboardButton("🏠 Menu Utama", callback_data="home")])
    return InlineKeyboardMarkup(rows)


# Menyediakan tombol kembali ke menu utama.
def navigation_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu Utama", callback_data="home")]])


# BAGIAN SUBSCRIBER: mengelola daftar pengguna yang berlangganan notifikasi.
# Membaca daftar ID pengguna yang telah berlangganan dari file JSON.
def read_subscribers():
    if not SUBSCRIBER_FILE.exists():
        return set()
    try:
        data = json.loads(SUBSCRIBER_FILE.read_text(encoding="utf-8"))
        return set(str(user_id) for user_id in data)
    except Exception as exc:
        log.warning("Gagal membaca subscriber: %s", exc)
        return set()


# Menyimpan daftar subscriber ke file JSON agar status langganan tetap tersimpan.
def save_subscribers(subscribers):
    SUBSCRIBER_FILE.parent.mkdir(parents=True, exist_ok=True)
    SUBSCRIBER_FILE.write_text(json.dumps(sorted(subscribers), indent=2), encoding="utf-8")


# Menambahkan ID pengguna ke daftar subscriber.
def subscribe(user_id):
    users = read_subscribers()
    users.add(str(user_id))
    save_subscribers(users)


# Menghapus ID pengguna dari daftar subscriber.
def unsubscribe(user_id):
    users = read_subscribers()
    users.discard(str(user_id))
    save_subscribers(users)


# BAGIAN MESSAGE HELPERS: menyederhanakan pengiriman dan pengeditan pesan Telegram.
# Mengirim pesan teks kepada pengguna, sekaligus menampilkan keyboard jika disediakan.
async def send_message(update, text, reply_markup=None):
    if update.message:
        await update.message.reply_text(text, reply_markup=reply_markup, parse_mode="HTML", disable_web_page_preview=True)



# Mengedit pesan Telegram yang sudah ada. Jika gagal karena pesan tidak dapat diedit, bot mengirim pesan baru.
async def safe_edit(query, text, reply_markup=None):
    try:
        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode="HTML", disable_web_page_preview=True)
    except BadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return
        log.warning("Gagal edit pesan, kirim pesan baru: %s", exc)
        await query.message.reply_text(text, reply_markup=reply_markup, parse_mode="HTML", disable_web_page_preview=True)



# Menampilkan daftar event sesuai kategori, membatasi jumlah dan panjang pesan agar sesuai batas Telegram.
async def show_event_category(query, category):
    events = load_events()
    if events is None:
        await query.message.reply_text(MSG_EVENT_ERROR, reply_markup=event_menu_keyboard())
        return
    upcoming, past = categorize_events(events)
    if category == "upcoming":
        rows = upcoming
        heading = "🔜 <b>Event Akan Datang</b>"
    else:
        rows = past
        heading = "📜 <b>Event Lampau</b>"
    if not rows:
        await query.message.reply_text(heading + "\n\nBelum ada event dalam kategori ini.", parse_mode="HTML", reply_markup=event_menu_keyboard())
        return
    rows = rows[:MAX_EVENT]
    divider = "\n\n━━━━━━━━━━━━━━━━━━\n\n"
    blocks = [format_event(row) for row in rows]
    limit = 3800
    messages = []
    current = heading + "\n\n"
    for block in blocks:
        if len(current) + len(block) > limit and current.strip():
            messages.append(current)
            current = ""
        if current:
            current += divider
        current += block
    if current.strip():
        messages.append(current)
    for idx, message in enumerate(messages):
        await query.message.reply_text(
            message,
            parse_mode="HTML",
            disable_web_page_preview=True,
            reply_markup=event_menu_keyboard() if idx == len(messages) - 1 else None,
        )



# Menampilkan status langganan notifikasi dan tombol untuk mengaktifkan atau menonaktifkannya.
async def show_notification_menu(update, context):
    user_id = str(update.effective_user.id)
    active = user_id in read_subscribers()
    context.user_data["notification_active"] = active
    status = "🟢 <b>Aktif</b>" if active else "⚪ <b>Belum aktif</b>"
    text = (
        "🔔 <b>Notifikasi WisataKP</b>\n\n"
        "Notifikasi berisi pengingat event wisata Kulon Progo yang dikirim H-1 sebelum event berlangsung.\n\n"
        f"Status langganan: {status}"
    )
    await send_message(update, text, notification_keyboard(active))


# BAGIAN ROUTERS: mengarahkan interaksi pengguna ke fitur yang sesuai.
# Menangani aksi dari tombol inline. callback_data digunakan untuk menentukan fitur yang dipanggil.
async def callback_router(update, context):
    query = update.callback_query
    await query.answer()
    data = query.data
    if data == "home":
        context.user_data["mode"] = None
        await safe_edit(query, WELCOME_TEXT, navigation_keyboard())
    elif data == "events":
        context.user_data["mode"] = None
        await safe_edit(query, "📅 <b>Event Wisata Kulon Progo</b>\n\nPilih kategori event:", event_menu_keyboard())
    elif data == "events_upcoming":
        await show_event_category(query, "upcoming")
    elif data == "events_past":
        await show_event_category(query, "past")
    elif data == "notifications":
        user_id = str(query.from_user.id)
        active = user_id in read_subscribers()
        context.user_data["notification_active"] = active
        await safe_edit(query, "🔔 <b>Notifikasi WisataKP</b>\n\n" + ("Status: 🟢 <b>Aktif</b>\n\nPengingat event dikirim H-1 sebelum acara." if active else "Status: ⚪ <b>Belum aktif</b>\n\nAktifkan notifikasi untuk menerima pengingat event H-1."), notification_keyboard(active))
    elif data == "notif_on":
        subscribe(query.from_user.id)
        await safe_edit(query, "✅ <b>Notifikasi berhasil diaktifkan.</b>\n\nPengingat event akan dikirim otomatis H-1 sebelum event berlangsung.", notification_keyboard(True))
    elif data == "notif_off":
        unsubscribe(query.from_user.id)
        await safe_edit(query, "🔕 <b>Notifikasi berhasil dinonaktifkan.</b>", notification_keyboard(False))
    elif data == "help":
        await safe_edit(query, HELP_TEXT, navigation_keyboard())



# Menangani pesan teks dan tombol keyboard utama yang dikirim pengguna.
async def text_router(update, context):
    if not update.message or not update.message.text:
        return
    text = update.message.text.strip()
    context.user_data["mode"] = None
    if text == MENU_EVENT:
        await send_message(update, "📅 <b>Event Wisata Kulon Progo</b>\n\nPilih kategori event:", event_menu_keyboard())
    elif text == MENU_NOTIFICATION:
        await show_notification_menu(update, context)
    elif text == MENU_HELP:
        await send_message(update, HELP_TEXT, navigation_keyboard())
    elif normalize(text) in {"menu", "menu utama", "kembali"}:
        await send_message(update, WELCOME_TEXT, MAIN_KEYBOARD)
    else:
        await send_message(update, "Silakan pilih menu WisataKP melalui tombol di bawah.", MAIN_KEYBOARD)



# Handler perintah /start: menampilkan pesan sambutan dan menu utama.
async def start(update, context):
    context.user_data["mode"] = None
    await update.message.reply_text(WELCOME_TEXT, reply_markup=MAIN_KEYBOARD, parse_mode="HTML")

# Handler /menu untuk menampilkan kembali menu utama.
async def menu_command(update, context):
    await start(update, context)

# Handler /stop untuk menonaktifkan notifikasi pengguna.
async def stop_command(update, context):
    unsubscribe(update.effective_user.id)
    context.user_data["mode"] = None
    await update.message.reply_text("🔕 Notifikasi berhasil dinonaktifkan.", reply_markup=MAIN_KEYBOARD)


# Menangani error dari proses bot dan mencatatnya ke log tanpa menghentikan aplikasi secara langsung.
async def error_handler(update, context):
    error = context.error
    if isinstance(error, Forbidden):
        log.warning("Bot tidak dapat mengirim pesan (Forbidden).")
    elif isinstance(error, BadRequest):
        log.warning("Telegram BadRequest: %s", error)
    elif isinstance(error, (NetworkError, TimedOut)):
        log.warning("Gangguan jaringan Telegram: %s", error)
    else:
        log.exception("Error saat memproses update", exc_info=error)



# Fungsi utama untuk memvalidasi token, membangun aplikasi Telegram, memasang handler, dan menjalankan polling.
def main():
    if not TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN belum ditemukan. Pastikan .env berada di root project.")
    app = Application.builder().token(TOKEN).build()
    # Mendaftarkan perintah Telegram dan handler untuk pesan, tombol, serta error.
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", menu_command))
    app.add_handler(CommandHandler("stop", stop_command))
    app.add_handler(CallbackQueryHandler(callback_router))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))
    app.add_error_handler(error_handler)
    log.info("WisataKP Telegram Bot berjalan. Root: %s", PROJECT_ROOT)
    app.run_polling()


if __name__ == "__main__":
    main()
