# WisataKP — Tourism Event Monitoring System

**WisataKP** merupakan proyek sistem informasi untuk memantau informasi pariwisata dan event di wilayah Kulon Progo, Yogyakarta. Sistem ini dikembangkan dengan memanfaatkan web scraping, pengolahan data, aplikasi web, dan otomatisasi notifikasi untuk membantu pengguna memperoleh informasi event wisata secara lebih praktis.

## Fitur Utama

### 1. Web Application
- Dashboard untuk menampilkan informasi event wisata.
- Menampilkan data event yang telah dikumpulkan.
- Penyajian informasi event secara terstruktur.
- Menampilkan informasi destinasi dan event wisata melalui antarmuka web.

### 2. Web Scraping
- Mengumpulkan informasi event wisata dari sumber website.
- Mengotomatisasi pengambilan data event.
- Menggunakan Python untuk proses scraping.
- Menyimpan data hasil scraping untuk proses selanjutnya.

### 3. Data Processing
- Cleaning data event.
- Filtering data berdasarkan kriteria tertentu.
- Validasi data hasil scraping.
- Pengolahan data agar lebih terstruktur dan siap digunakan.

### 4. Automation & Scheduler
- Scraping otomatis setiap 6 jam.
- Pemeriksaan notifikasi event setiap 1 jam.
- Pemrosesan otomatis tanpa harus menjalankan scraping secara manual setiap kali.

### 5. Telegram Notification
- Integrasi Telegram Bot.
- Fitur subscribe dan unsubscribe notifikasi.
- Pengiriman informasi event kepada subscriber.
- Pengingat event H-1 sebelum acara berlangsung.
- Pencegahan pengiriman notifikasi berulang melalui pencatatan riwayat reminder.

---

## Project Structure

```text
WisataKP/
│
├── data/
│   ├── events/
│   ├── processed/
│   ├── raw/
│   └── scraping/
│
├── scraping/
│   ├── __init__.py
│   ├── cleaning_event.py
│   ├── filtering_event.py
│   ├── scheduler.py
│   ├── scraper_event.py
│   └── validation_event.py
│
├── telegram_bot/
│   └── bot.py
│
├── app.py
├── .env
└── README.md
```

## Technologies Used

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| Flask | Web application framework |
| BeautifulSoup | HTML parsing and web scraping |
| Requests | HTTP requests |
| Schedule | Automated task scheduling |
| Telegram Bot API | Notification integration |

---

## System Workflow

```text
Website Sources
      │
      ▼
 Web Scraping
      │
      ▼
 Raw Data
      │
      ▼
 Data Cleaning
      │
      ▼
 Data Filtering
      │
      ▼
 Data Validation
      │
      ▼
 Processed Event Data
      │
      ├──────────────► Web Application
      │
      ▼
 Scheduler
      │
      ▼
 Event Monitoring
      │
      ▼
 Telegram Notification
      │
      ▼
 H-1 Event Reminder
```

## Installation

Clone repository:

```bash
git clone https://github.com/USERNAME/WisataKP.git
cd WisataKP
```

Create virtual environment:

```bash
python -m venv .venv
```

Activate virtual environment.

**macOS / Linux:**

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## Configuration

Create a `.env` file in the project root and configure the Telegram Bot token sesuai konfigurasi yang digunakan.

```env
BOT_TOKEN=your_telegram_bot_token
```

Jangan mengunggah file `.env` yang berisi token atau kredensial pribadi ke repository publik.

## Running the Application

### Web Application

```bash
python app.py
```

### Telegram Bot

```bash
python -m telegram_bot.bot
```

### Scheduler

```bash
python -m scraping.scheduler
```

### Scheduler Options

Check scheduler configuration:

```bash
python -m scraping.scheduler --check
```

Run simulation:

```bash
python -m scraping.scheduler --dry-run
```

---

## Automated Scheduling

| Task | Interval |
|---|---|
| Event scraping | Every 6 hours |
| Event reminder checking | Every 1 hour |
| Event reminder | H-1 before event |

Scheduler menjalankan proses scraping secara berkala serta memeriksa event yang akan berlangsung. Apabila terdapat event yang memenuhi kondisi reminder, sistem akan mengirimkan notifikasi kepada pengguna Telegram yang telah berlangganan.

## Data & Privacy

File konfigurasi, token, data subscriber, dan riwayat notifikasi merupakan data yang bersifat pribadi atau internal dan tidak disertakan dalam repository publik.

## Project Purpose

WisataKP dikembangkan sebagai implementasi pemanfaatan web scraping, data processing, web application development, dan automation dalam pengelolaan informasi pariwisata, khususnya event wisata di Kulon Progo.

---

*Developed for learning and project development purposes.*
