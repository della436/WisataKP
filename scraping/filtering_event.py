"""
Filtering + ekstraksi + validasi event wisata Kulon Progo (satu file).

Alur:
  artikel_raw.csv   -> pilih artikel yang berupa event
                    -> ambil tanggal, lokasi, kategori (regex)
                    -> event_valid.csv   (tanggal ditemukan)
                       event_review.csv  (tanggal tidak ditemukan)
                       event_rejected.csv (bukan event)

Jalankan dari root project: python -m scraping.filtering_event
"""

import html
import re
from pathlib import Path

import pandas as pd

INPUT_FILE = "data/scraping/artikel_raw.csv"
OUTPUT_VALID = "data/events/event_valid.csv"
OUTPUT_REVIEW = "data/events/event_review.csv"
OUTPUT_REJECTED = "data/events/event_rejected.csv"


# =========================================================
# 1. DAFTAR KATA KUNCI
# =========================================================

EVENT_KUAT = [
    "festival", "karnaval", "kirab", "pawai", "parade",
    "konser", "pentas seni", "pertunjukan", "pagelaran",
    "gelar budaya", "gelar seni", "lomba", "kompetisi",
    "turnamen", "kejuaraan", "maraton", "marathon",
    "half marathon", "fun run", "jalan sehat", "race",
    "pameran", "bazar", "bazaar", "pasar rakyat",
    "jemparingan", "wayang", "camping", "glamping",
    "outbound", "merti desa", "rasulan", "grebeg",
    "larung", "sedekah bumi", "bersih desa",
    "upacara adat", "touring", "fam trip",
    "familiarization trip", "travel fair", "sport tourism",
    "tuk tumuwuh", "gelar karya",
]

KONTEKS = [
    "diselenggarakan", "dilaksanakan", "berlangsung",
    "digelar", "akan digelar", "akan berlangsung",
    "diadakan", "peserta", "pengunjung", "wisatawan",
    "memeriahkan", "meramaikan", "menampilkan",
    "rangkaian acara", "agenda", "atraksi",
    "pembukaan", "penutupan", "start", "finish",
    "kategori", "hadiah", "pendaftaran",
    "lokasi kegiatan", "panggung", "acara",
]

ADMINISTRATIF = [
    "rapat", "rapat koordinasi", "rakor",
    "evaluasi", "monitoring", "pemantauan",
    "pengawasan", "audiensi", "kunjungan kerja",
    "kunjungan dinas", "studi banding", "bimtek",
    "bimbingan teknis", "pelatihan pegawai",
    "orientasi pegawai", "pelantikan",
    "serah terima jabatan", "penyerahan bantuan",
    "penandatanganan", "sosialisasi",
    "administrasi", "koordinasi internal",
    "penyusunan laporan", "penyusunan program",
    "forum perangkat daerah", "forum opd",
]

AKTIVITAS_BIASA = [
    "memadati", "ramai dikunjungi",
    "jumlah pengunjung", "kunjungan wisatawan",
    "wisatawan meningkat", "pengunjung meningkat",
    "libur panjang", "libur lebaran",
    "libur natal", "libur tahun baru",
    "aktivitas wisata", "berwisata", "berlibur",
]

KATEGORI = {
    "budaya": ["budaya", "tradisi", "adat", "rasulan", "merti desa",
               "grebeg", "kirab", "wayang", "karawitan"],
    "seni": ["seni", "pentas", "pertunjukan", "pagelaran",
             "tari", "bendrongan", "gamelan"],
    "kuliner": ["kuliner", "makanan", "masakan", "kopi", "bazar makanan"],
    "olahraga": ["maraton", "marathon", "half marathon", "fun run",
                 "jalan sehat", "race", "turnamen", "kejuaraan", "sport"],
    "alam dan lingkungan": ["penanaman", "bibit", "lingkungan",
                            "bersih desa", "sedekah bumi"],
    "pameran dan perdagangan": ["pameran", "bazar", "bazaar",
                                "travel fair", "pasar rakyat"],
    "hiburan": ["konser", "musik", "festival", "karnaval", "parade",
                "lomba", "kompetisi", "camping", "glamping", "outbound"],
}


# =========================================================
# 2. UTILITAS
# =========================================================

def normalisasi(teks):
    if pd.isna(teks):
        return ""
    return re.sub(r"\s+", " ", str(teks).lower()).strip()


def cari_keyword(teks, daftar):
    """Kata kunci dari daftar yang muncul sebagai kata utuh di teks."""
    return [
        k for k in daftar
        if re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", teks)
    ]


def bersihkan_judul(judul):
    """Ubah HTML entity (&ndash; dll), rapikan spasi, buang awalan 'Kulon Progo -'."""
    if pd.isna(judul):
        return ""
    hasil = re.sub(r"\s+", " ", html.unescape(str(judul))).strip()
    return re.sub(r"^kulon\s+progo\s*[-–:]\s*", "", hasil, flags=re.I)


# =========================================================
# 3. EKSTRAKSI TANGGAL, LOKASI, KATEGORI
# =========================================================

BULAN = (
    r"januari|jan|februari|feb|maret|mar|april|apr|mei|juni|jun|"
    r"juli|jul|agustus|agu|agust|september|sep|oktober|okt|"
    r"november|nov|desember|des"
)

POLA_TANGGAL = [
    rf"\b\d{{1,2}}\s+(?:{BULAN})\s+\d{{4}}\b",        # 12 Desember 2026
    rf"\b(?:{BULAN})\s+\d{{1,2}},?\s+\d{{4}}\b",      # Desember 12, 2026
    r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b",               # 12/12/2026
    rf"\b\d{{1,2}}\s+(?:{BULAN})\b",                  # 12 Desember (tanpa tahun)
]

POLA_LOKASI = [
    r"(?:bertempat\s+di|berlokasi\s+di|"
    r"lokasi(?:\s+acara|\s+kegiatan)?\s*[:=]\s*|"
    r"digelar\s+di|diselenggarakan\s+di|"
    r"dilaksanakan\s+di|berlangsung\s+di)\s+"
    r"([^.;\n]{3,100})",

    r"\bdi\s+((?:Pantai|Waduk|Lapangan|Alun[- ]Alun|"
    r"Gua|Goa|Hutan|Taman|Desa|Kalurahan|Kecamatan|"
    r"Kawasan|Amphitheatre|Amphiteater|Gedung|Stadion|"
    r"Pasar|Embung|Bukit|Puncak|Boro|Wates|Nanggulan)"
    r"[^.;\n]{0,80})",
]


def ekstrak_tanggal(teks):
    for pola in POLA_TANGGAL:
        m = re.search(pola, teks, flags=re.I)
        if m:
            return m.group(0).strip()
    return ""


def ekstrak_lokasi(teks):
    for pola in POLA_LOKASI:
        m = re.search(pola, teks, flags=re.I)
        if m:
            lokasi = m.group(1).strip(" ,:-")
            lokasi = re.split(
                r"\b(?:yang|dengan|serta|dan|pada|sebagai|untuk)\b",
                lokasi, maxsplit=1, flags=re.I,
            )[0]
            lokasi = re.sub(r"\s+", " ", lokasi).strip(" ,:-")
            if lokasi:
                return lokasi
    return ""


def ekstrak_kategori(teks):
    ditemukan = [k for k, kata in KATEGORI.items() if cari_keyword(teks, kata)]
    return ", ".join(ditemukan) if ditemukan else "belum_teridentifikasi"


# =========================================================
# 4. KEPUTUSAN: EVENT ATAU BUKAN
# =========================================================

def cek_event(judul, ringkasan):
    """Return (lolos, alasan)."""
    j = normalisasi(judul)
    teks = f"{j} {normalisasi(ringkasan)}"

    kuat_judul = cari_keyword(j, EVENT_KUAT)
    kuat_teks = cari_keyword(teks, EVENT_KUAT)
    konteks = cari_keyword(teks, KONTEKS)

    # Lolos jika ada kata event di judul, atau ada kata event di isi
    # yang didukung minimal 2 kata konteks kegiatan.
    if not (kuat_judul or (kuat_teks and len(konteks) >= 2)):
        return False, "Tidak memenuhi indikator event"

    # Pengecualian hanya berlaku bila judul TIDAK memuat kata event.
    if not kuat_judul:
        if cari_keyword(j, ADMINISTRATIF):
            return False, "Dominan administratif"
        if cari_keyword(teks, AKTIVITAS_BIASA):
            return False, "Keramaian kunjungan biasa"

    return True, "Lolos"


# =========================================================
# 5. PROSES SATU ARTIKEL
# =========================================================

def proses_artikel(row):
    """Ekstrak data event dari artikel yang lolos, lalu tentukan status."""
    judul = row.get("judul", "")
    ringkasan = row.get("ringkasan", "")
    teks = f"{judul} {ringkasan}"

    tanggal = ekstrak_tanggal(teks)
    deskripsi = "" if pd.isna(ringkasan) else str(ringkasan).strip()

    # Satu-satunya syarat 'valid': tanggal ditemukan.
    # Lokasi tidak wajib (pesan reminder punya teks cadangan).
    status = "valid" if tanggal else "perlu_review"
    catatan = "" if tanggal else "Tanggal event tidak ditemukan"

    return {
        "nama_event": bersihkan_judul(judul),
        "tanggal_event_ekstrak": tanggal,
        "lokasi_event_ekstrak": ekstrak_lokasi(teks),
        "kategori_event_ekstrak": ekstrak_kategori(normalisasi(teks)),
        "deskripsi_event": deskripsi,
        "status_validasi": status,
        "catatan_validasi": catatan,
    }


# =========================================================
# 6. MAIN
# =========================================================

def main():
    path = Path(INPUT_FILE)
    if not path.exists():
        print(f"File input tidak ditemukan: {INPUT_FILE}")
        print("Jalankan dari root project WisataKP.")
        return

    df = pd.read_csv(path, encoding="utf-8-sig")
    if df.empty:
        print("Data input kosong.")
        return

    valid, review, ditolak = [], [], []

    for _, row in df.iterrows():
        data = row.to_dict()
        lolos, alasan = cek_event(row.get("judul"), row.get("ringkasan"))

        if not lolos:
            data["alasan_filtering"] = alasan
            ditolak.append(data)
            continue

        data.update(proses_artikel(row))
        (valid if data["status_validasi"] == "valid" else review).append(data)

    hasil = {OUTPUT_VALID: valid, OUTPUT_REVIEW: review, OUTPUT_REJECTED: ditolak}
    for file, baris in hasil.items():
        Path(file).parent.mkdir(parents=True, exist_ok=True)
        out = pd.DataFrame(baris)
        if "url" in out.columns:
            out = out.drop_duplicates(subset="url")
        out.to_csv(file, index=False, encoding="utf-8-sig")

    print(f"Artikel masuk : {len(df)}")
    print(f"Valid         : {len(valid)}  -> {OUTPUT_VALID}")
    print(f"Perlu review  : {len(review)}  -> {OUTPUT_REVIEW}")
    print(f"Ditolak       : {len(ditolak)}  -> {OUTPUT_REJECTED}")


if __name__ == "__main__":
    main()