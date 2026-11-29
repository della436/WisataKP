
# scheduler.py
# Mengatur scraping otomatis dan reminder event H-1 WisataKP

import time
import logging
import schedule
import asyncio
import csv
import json
import os
import html

from pathlib import Path
from datetime import datetime, timedelta, date

from telegram import Bot
from telegram.error import Forbidden, TelegramError

from scraping import scraper_event
from scraping import filtering_event
from scraping import validation_event


# =========================================================
# KONFIGURASI
# =========================================================

BASE_DIR = Path(__file__).resolve().parent.parent

EVENT_FILE = BASE_DIR / "data" / "events" / "event_valid.csv"
SUBSCRIBER_FILE = BASE_DIR / "data" / "telegram_subscribers.json"
REMINDER_FILE = BASE_DIR / "data" / "events" / "reminder_sent.json"
# Zona waktu WIB
WIB = timedelta(hours=7)

# Token Telegram dari environment variable
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
    BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
except ImportError:
    pass


# =========================================================
# LOGGING
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%d-%m-%Y %H:%M:%S"
)


# =========================================================
# UTILITAS
# =========================================================

def nilai(row, *kolom):
    """Mengambil nilai kolom pertama yang tersedia."""

    for nama in kolom:
        value = row.get(nama)

        if value is not None:
            value = str(value).strip()

            if value and value.lower() not in {
                "nan", "none", "null", "nat"
            }:
                return value

    return ""


def parse_tanggal(value):
    """Mengambil tanggal mulai event, termasuk tanggal berbentuk rentang."""

    if not value:
        return None

    import re
    import pandas as pd

    teks = str(value).strip().lower()

    # Normalisasi nama bulan Indonesia
    bulan = {
        "januari": 1, "jan": 1,
        "februari": 2, "feb": 2,
        "maret": 3, "mar": 3,
        "april": 4, "apr": 4,
        "mei": 5,
        "juni": 6, "jun": 6,
        "juli": 7, "jul": 7,
        "agustus": 8, "agu": 8, "ags": 8,
        "september": 9, "sep": 9,
        "oktober": 10, "okt": 10,
        "november": 11, "nov": 11,
        "desember": 12, "des": 12
    }

    # Format: 2026-11-30 atau 30/11/2026
    try:
        hasil = pd.to_datetime(
            teks,
            dayfirst=True,
            errors="coerce"
        )

        if not pd.isna(hasil):
            return hasil.date()

    except Exception:
        pass

    # Cari tahun
    tahun_match = re.search(r"\b(20\d{2})\b", teks)

    if not tahun_match:
        return None

    tahun = int(tahun_match.group(1))

    # Cari bulan
    bulan_event = None

    for nama_bulan, angka_bulan in bulan.items():
        if re.search(r"\b" + nama_bulan + r"\b", teks):
            bulan_event = angka_bulan
            break

    if bulan_event is None:
        return None

    # Cari angka tanggal
    angka = re.findall(r"\b\d{1,2}\b", teks)

    # Hilangkan tahun dari daftar angka
    angka = [
        int(x) for x in angka
        if int(x) != tahun
    ]

    if not angka:
        return None

    # Mengambil tanggal pertama sebagai tanggal mulai event
    tanggal_mulai = angka[0]

    try:
        return date(tahun, bulan_event, tanggal_mulai)

    except ValueError:
        return None


def baca_csv(path):
    """Membaca file CSV."""

    if not path.exists():
        logging.warning("File tidak ditemukan: %s", path)
        return []

    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))

    except Exception as error:
        logging.error("Gagal membaca CSV: %s", error)
        return []


# =========================================================
# SUBSCRIBER
# =========================================================

def baca_subscribers():
    """Mengambil daftar subscriber Telegram."""

    if not SUBSCRIBER_FILE.exists():
        return set()

    try:
        data = json.loads(
            SUBSCRIBER_FILE.read_text(encoding="utf-8")
        )

        return set(str(user_id) for user_id in data)

    except Exception as error:
        logging.error("Gagal membaca subscriber: %s", error)
        return set()


def simpan_subscribers(subscribers):
    """Menyimpan subscriber yang masih aktif."""

    SUBSCRIBER_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    SUBSCRIBER_FILE.write_text(
        json.dumps(
            sorted(subscribers),
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )


# =========================================================
# RIWAYAT NOTIFIKASI
# =========================================================

def baca_reminder_sent():
    """Membaca riwayat reminder yang telah dikirim."""

    if not REMINDER_FILE.exists():
        return {}

    try:
        return json.loads(
            REMINDER_FILE.read_text(encoding="utf-8")
        )

    except Exception as error:
        logging.warning(
            "Riwayat reminder gagal dibaca: %s",
            error
        )
        return {}


def simpan_reminder_sent(data):
    """Menyimpan riwayat reminder."""

    REMINDER_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    REMINDER_FILE.write_text(
        json.dumps(
            data,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )


# =========================================================
# FORMAT PESAN REMINDER
# =========================================================

def format_pesan_event(row):
    """Membentuk pesan reminder event."""

    nama = nilai(
        row,
        "nama_event",
        "judul_event",
        "judul",
        "title"
    )

    tanggal = nilai(
        row,
        "tanggal_event_ekstrak",
        "tanggal_event",
        "tanggal",
        "date"
    )

    lokasi = nilai(
        row,
        "lokasi_event_ekstrak",
        "lokasi_event",
        "lokasi"
    )

    deskripsi = nilai(
        row,
        "deskripsi_event",
        "ringkasan",
        "summary"
    )

    url = nilai(
        row,
        "url",
        "link",
        "link_artikel",
        "source_url"
    )

    pesan = (
        "🔔 <b>REMINDER EVENT WISATAKP</b>\n\n"
        "⏰ <b>Besok ada event!</b>\n\n"
        f"🎉 <b>{html.escape(nama or 'Event Wisata')}</b>\n"
        f"📅 {html.escape(tanggal or '-')}\n"
        f"📍 {html.escape(lokasi or 'Lokasi belum tersedia')}\n\n"
    )

    if deskripsi:
        pesan += (
            f"{html.escape(deskripsi[:700])}\n\n"
        )

    if url.startswith("http"):
        pesan += (
            f'🔗 <a href="{html.escape(url, quote=True)}">'
            "Informasi selengkapnya</a>\n\n"
        )

    pesan += (
        "Jangan sampai terlewat! "
        "Selamat menikmati event di Kulon Progo 🌿"
    )

    return pesan


# =========================================================
# KIRIM REMINDER TELEGRAM
# =========================================================

async def kirim_reminder_telegram(
    subscribers,
    event,
    event_id,
    reminder_history
):
    """Mengirim reminder kepada subscriber."""

    if not BOT_TOKEN:
        logging.error(
            "TELEGRAM_BOT_TOKEN belum tersedia."
        )
        return

    pesan = format_pesan_event(event)

    berhasil = 0
    gagal = 0

    subscriber_terkirim = set(
        reminder_history.get(event_id, [])
    )

    async with Bot(token=BOT_TOKEN) as bot:

        for user_id in subscribers:

            # Subscriber yang sudah menerima reminder dilewati
            if user_id in subscriber_terkirim:
                continue

            try:
                await bot.send_message(
                    chat_id=int(user_id),
                    text=pesan,
                    parse_mode="HTML",
                    disable_web_page_preview=True
                )

                subscriber_terkirim.add(user_id)
                reminder_history[event_id] = sorted(
                    subscriber_terkirim
                )

                # Simpan setiap kali pengiriman berhasil
                simpan_reminder_sent(reminder_history)

                berhasil += 1

                logging.info(
                    "Reminder terkirim ke subscriber %s",
                    user_id
                )

            except Forbidden:
                logging.warning(
                    "Subscriber %s tidak dapat menerima pesan. "
                    "Subscriber dihapus.",
                    user_id
                )

                subscribers.discard(user_id)
                gagal += 1

            except TelegramError as error:
                logging.error(
                    "Gagal mengirim reminder ke %s: %s",
                    user_id,
                    error
                )

                gagal += 1

    simpan_subscribers(subscribers)

    logging.info(
        "Pengiriman reminder selesai | Berhasil: %s | Gagal: %s",
        berhasil,
        gagal
    )


# =========================================================
# CEK EVENT H-1
# =========================================================

def cek_notifikasi():
    """Memeriksa event yang berlangsung besok."""

    logging.info("Memeriksa event untuk reminder H-1...")

    try:

        # -------------------------------------------------
        # 1. Ambil data event valid
        # -------------------------------------------------

        events = baca_csv(EVENT_FILE)

        if not events:
            logging.info("Tidak ada data event valid.")
            return

        # -------------------------------------------------
        # 2. Ambil subscriber
        # -------------------------------------------------

        subscribers = baca_subscribers()

        if not subscribers:
            logging.info("Belum ada subscriber Telegram.")
            return

        # -------------------------------------------------
        # 3. Tentukan tanggal besok
        # -------------------------------------------------

        besok = datetime.now().date() + timedelta(days=1)

        logging.info(
            "Mencari event untuk tanggal: %s",
            besok
        )

        # -------------------------------------------------
        # 4. Ambil riwayat reminder
        # -------------------------------------------------

        reminder_history = baca_reminder_sent()

        jumlah_event = 0

        # -------------------------------------------------
        # 5. Periksa setiap event
        # -------------------------------------------------

        for event in events:

            tanggal_text = nilai(
                event,
                "tanggal_event_ekstrak",
                "tanggal_event",
                "tanggal",
                "date"
            )

            tanggal_event = parse_tanggal(tanggal_text)

            # Tanggal tidak dapat dibaca
            if tanggal_event is None:
                continue

            # Event bukan besok
            if tanggal_event != besok:
                continue

            nama_event = nilai(
                event,
                "nama_event",
                "judul_event",
                "judul",
                "title"
            )

            url = nilai(
                event,
                "url",
                "link",
                "source_url"
            )

            # ID unik event
            event_id = (
                f"{url}|{tanggal_event}"
                if url
                else f"{nama_event}|{tanggal_event}"
            )

            # -------------------------------------------------
            # 6. Cek apakah reminder sudah dikirim ke semua subscriber
            # -------------------------------------------------

            subscriber_terkirim = set(
                reminder_history.get(event_id, [])
            )

            subscriber_belum = (
                subscribers - subscriber_terkirim
            )

            if not subscriber_belum:
                logging.info(
                    "Reminder event sudah terkirim: %s",
                    nama_event
                )
                continue

            logging.info(
                "Event H-1 ditemukan: %s",
                nama_event
            )

            # -------------------------------------------------
            # 7. Kirim reminder
            # -------------------------------------------------

            asyncio.run(
                kirim_reminder_telegram(
                    subscriber_belum,
                    event,
                    event_id,
                    reminder_history
                )
            )

            jumlah_event += 1

        logging.info(
            "Pengecekan notifikasi selesai. "
            "Event yang diproses: %s",
            jumlah_event
        )

    except Exception as error:

        logging.exception(
            "Pengecekan notifikasi gagal: %s",
            error
        )
def simulasi_notifikasi():
    """Simulasi reminder H-1 tanpa mengirim pesan Telegram."""

    logging.info("=" * 50)
    logging.info("SIMULASI NOTIFIKASI (DRY-RUN)")
    logging.info("=" * 50)

    events = baca_csv(EVENT_FILE)
    subscribers = baca_subscribers()
    reminder_history = baca_reminder_sent()

    besok = datetime.now().date() + timedelta(days=1)

    logging.info("Tanggal simulasi: %s", besok)
    logging.info("Jumlah subscriber: %s", len(subscribers))

    event_ditemukan = []

    for event in events:
        tanggal_text = nilai(
            event,
            "tanggal_event_ekstrak",
            "tanggal_event",
            "tanggal",
            "date"
        )

        tanggal_event = parse_tanggal(tanggal_text)

        if tanggal_event == besok:
            nama_event = nilai(
                event,
                "nama_event",
                "judul_event",
                "nama",
                "judul",
                "title"
            )

            lokasi = nilai(
                event,
                "lokasi",
                "tempat",
                "location"
            )

            url = nilai(
                event,
                "url",
                "link",
                "source_url"
            )

            event_id = url or f"{nama_event}_{tanggal_event}"

            sudah_dikirim = reminder_history.get(event_id, [])

            if isinstance(sudah_dikirim, dict):
                sudah_dikirim = list(sudah_dikirim.keys())

            sudah_dikirim = set(map(str, sudah_dikirim))

            subscriber_belum_dikirim = (
                subscribers - sudah_dikirim
            )

            event_ditemukan.append({
                "nama": nama_event,
                "tanggal": tanggal_event,
                "lokasi": lokasi,
                "url": url,
                "total_subscriber": len(subscribers),
                "sudah_dikirim": len(sudah_dikirim),
                "belum_dikirim": len(subscriber_belum_dikirim)
            })

    if not event_ditemukan:
        logging.info("Tidak ada event untuk reminder besok.")
        return

    logging.info("Jumlah event untuk reminder: %s", len(event_ditemukan))

    for nomor, event in enumerate(event_ditemukan, start=1):
        logging.info("-" * 40)
        logging.info("EVENT %s", nomor)
        logging.info("Nama      : %s", event["nama"])
        logging.info("Tanggal    : %s", event["tanggal"])
        logging.info("Lokasi    : %s", event["lokasi"])
        logging.info("URL       : %s", event["url"])
        logging.info("Subscriber : %s", event["total_subscriber"])
        logging.info("Terkirim  : %s", event["sudah_dikirim"])
        logging.info("Sisa      : %s", event["belum_dikirim"])

    logging.info("=" * 50)
    logging.info("SIMULASI SELESAI")
    logging.info("Tidak ada pesan Telegram yang dikirim.")
    logging.info("=" * 50)
    # =========================================================
# CEK KESIAPAN DATA NOTIFIKASI
# =========================================================

def cek_kesiapan_notifikasi():
    """Memeriksa file pendukung sistem reminder."""

    logging.info("=" * 50)
    logging.info("CEK KESIAPAN SISTEM NOTIFIKASI")
    logging.info("=" * 50)

    # -------------------------------------------------
    # 1. Cek file event valid
    # -------------------------------------------------

    logging.info("\n[1] FILE EVENT VALID")

    events = baca_csv(EVENT_FILE)

    if not events:
        logging.warning("Event valid kosong atau file tidak tersedia.")
    else:
        logging.info("Jumlah event valid: %s", len(events))

        logging.info(
            "Kolom event: %s",
            list(events[0].keys())
        )

        logging.info("Contoh data event:")

        for event in events[:3]:
            logging.info("%s", event)

    # -------------------------------------------------
    # 2. Cek subscriber
    # -------------------------------------------------

    logging.info("\n[2] DATA SUBSCRIBER")

    subscribers = baca_subscribers()

    logging.info(
        "Jumlah subscriber: %s",
        len(subscribers)
    )

    if subscribers:
        logging.info("Data subscriber tersedia.")
    else:
        logging.warning("Subscriber belum tersedia.")

    # -------------------------------------------------
    # 3. Cek riwayat reminder
    # -------------------------------------------------

    logging.info("\n[3] RIWAYAT REMINDER")

    reminder_history = baca_reminder_sent()

    logging.info(
        "Jumlah event dalam riwayat: %s",
        len(reminder_history)
    )

    if reminder_history:
        for event_id, subscriber_ids in reminder_history.items():
            logging.info(
                "Event ID: %s | Subscriber tercatat: %s",
                event_id,
                len(subscriber_ids)
                if isinstance(subscriber_ids, (list, dict, set))
                else 0
            )
    else:
        logging.info("Riwayat reminder masih kosong.")

    # -------------------------------------------------
    # 4. Cek token bot
    # -------------------------------------------------

    logging.info("\n[4] TOKEN TELEGRAM")

    if BOT_TOKEN:
        logging.info("Token Telegram tersedia.")
    else:
        logging.warning("Token Telegram belum tersedia.")

    # -------------------------------------------------
    # 5. Kesimpulan
    # -------------------------------------------------

    logging.info("\n[5] KESIMPULAN")

    if events and subscribers and BOT_TOKEN:
        logging.info(
            "File event, subscriber, dan token tersedia."
        )
    else:
        logging.warning(
            "Masih terdapat komponen yang perlu diperiksa."
        )

    logging.info("=" * 50)
    logging.info("PEMERIKSAAN SELESAI")
    logging.info("=" * 50)

# =========================================================
# FUNGSI SCRAPING
# =========================================================

def jalankan_scraping():
    """Menjalankan seluruh pipeline pembaruan data event."""

    logging.info("=" * 50)
    logging.info("Memulai pipeline scraping event WisataKP")
    logging.info("=" * 50)

    try:

        # 1. Scraping artikel
        logging.info("[1/4] Scraping artikel...")
        scraper_event.scrape_incremental()

        # 2. Ekstraksi kandidat event
        logging.info("[2/4] Ekstraksi kandidat event...")
        scraper_event.extract_event_candidates()

        # 3. Filtering
        logging.info("[3/4] Filtering event...")
        filtering_event.main()

        # 4. Validasi
        logging.info("[4/4] Validasi event...")
        validation_event.main()

        logging.info("Pipeline scraping berhasil.")

    except Exception as error:

        logging.exception(
            "Pipeline scraping gagal: %s",
            error
        )


# =========================================================
# PENGATURAN JADWAL
# =========================================================

def atur_jadwal():
    """Mendaftarkan tugas otomatis."""

    schedule.clear()

    # Scraping setiap 6 jam
    schedule.every(6).hours.do(jalankan_scraping)

    # Pemeriksaan reminder setiap 1 jam
    schedule.every(1).hours.do(cek_notifikasi)

    logging.info("Jadwal scraping: setiap 6 jam")
    logging.info("Jadwal reminder: setiap 1 jam")


# =========================================================
# MENJALANKAN SCHEDULER
# =========================================================

def mulai_scheduler():
    """Menjalankan scraping langsung saat startup dan scheduler otomatis."""

    atur_jadwal()

    logging.info("=" * 50)
    logging.info("SCHEDULER WISATAKP AKTIF")
    logging.info("=" * 50)

    # Scraping langsung saat program pertama kali dijalankan
    logging.info("Menjalankan scraping awal...")
    jalankan_scraping()

    # Pemeriksaan reminder langsung saat startup
    logging.info("Menjalankan pemeriksaan reminder awal...")
    cek_notifikasi()

    logging.info("Scraping berikutnya dijadwalkan setiap 6 jam.")
    logging.info("Pengecekan reminder dijadwalkan setiap 1 jam.")

    try:
        while True:
            schedule.run_pending()
            time.sleep(60)

    except KeyboardInterrupt:
        logging.info("Scheduler dihentikan.")


# =========================================================
# MAIN PROGRAM
# =========================================================

if __name__ == "__main__":
    import sys

    if "--check" in sys.argv:
        cek_kesiapan_notifikasi()

    elif "--dry-run" in sys.argv:
        simulasi_notifikasi()

    else:
        mulai_scheduler()