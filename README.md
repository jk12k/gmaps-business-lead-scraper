# Google Maps Business Lead Scraper

Script Python untuk mengambil data bisnis publik dari Google Maps lalu mengubahnya menjadi lead yang lebih siap dipakai untuk outreach website, operational dashboard, atau riset bisnis.

Project ini fokus ke:
- nama bisnis
- kategori
- alamat
- nomor telepon
- website / social / link-in-bio
- rating dan jumlah review
- competitor gap
- lead score
- business contact summary
- draft outreach

Script ini **tidak** ditujukan untuk mengambil data pribadi pegawai atau identitas personal yang tidak dipublikasikan.

## Cara kerja

1. Buka hasil pencarian Google Maps berdasarkan kategori dan lokasi.
2. Scroll feed untuk memuat lebih banyak tempat.
3. Klik satu per satu tempat dan ambil data bisnis publik.
4. Klasifikasikan website:
   - `no_website`
   - `social_only`
   - `link_in_bio`
   - `free_site`
   - `official_domain`
5. Analisis pesaing di kategori dan area yang sama.
6. Hitung lead score.
7. Simpan hasil ke CSV dan JSON.

## Prasyarat

- Python 3.11 atau lebih baru
- Playwright
- Browser Chromium untuk Playwright

## Install

### 1. Buat virtual environment

```bash
python -m venv .venv
source .venv/bin/activate
```

### 2. Install dependency

```bash
pip install -r requirements.txt
playwright install chromium
```

## Menjalankan script

### Mode default

Kategori default:
- `Cafe`
- `Coffee Shop`

Lokasi default:
- `Bogor Tengah`
- `Bogor Timur`

Jalankan:

```bash
python gmaps_bot.py
```

### Menentukan kategori dan lokasi sendiri

```bash
python gmaps_bot.py \
  --categories "Cafe,Coffee Shop,Toko Baju" \
  --locations "Bogor Tengah,Bogor Timur" \
  --export-dir "./gmaps_exports"
```

### Headless mode

```bash
python gmaps_bot.py --headless
```

## Output

Hasil akan disimpan ke folder:

```text
./gmaps_exports
```

Format file:

```text
crm_prospek_bogor_YYYYMMDD_HHMMSS.csv
crm_prospek_bogor_YYYYMMDD_HHMMSS.json
```

Kolom utama:
- `Business Name`
- `Category`
- `Address`
- `City`
- `Phone`
- `Website Type`
- `Website URL`
- `Official Website URL`
- `Social URL`
- `Google Maps URL`
- `Rating`
- `Review Count`
- `Lead Score`
- `Lead Status`
- `Lead Segment`
- `Recommended Offer`
- `Primary Outreach Channel`
- `Negotiation Notes`
- `Draft Outreach`

## Contoh workflow

### 1. Cari UMKM yang belum punya website

```bash
python gmaps_bot.py --categories "Cafe,Toko Roti" --locations "Bogor Tengah"
```

### 2. Ambil hasil terbaik

- buka file CSV/JSON di `gmaps_exports`
- urutkan berdasarkan `Lead Score`
- fokus ke `Hot Lead` dan `Warm Lead`

### 3. Pakai untuk outreach

Kolom yang paling berguna:
- `Primary Outreach Channel`
- `Primary Outreach Value`
- `Business Contact Summary`
- `Competitive Gap`
- `Draft Outreach`

## Struktur file

```text
.
├── gmaps_bot.py
├── requirements.txt
├── .gitignore
└── README.md
```

## Catatan

- Google Maps bisa berubah sewaktu-waktu. Selector mungkin perlu disesuaikan kalau UI Google berubah.
- Headless mode lebih ringan, tapi untuk debugging biasanya lebih enak mode biasa.
- Hasil scraping tetap perlu review manual sebelum dipakai untuk outreach.
