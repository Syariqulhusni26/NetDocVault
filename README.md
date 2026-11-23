# NetDocVault v2: Sistem Rekap Dokumen & Konfigurasi Jaringan dengan Riwayat Versi

**PT Belawan New Container Terminal (BNCT) — Divisi Information Technology**

NetDocVault adalah aplikasi web enterprise internal untuk merekapitulasi, mengelola, dan mengamankan seluruh dokumen kebijakan (*policy*), prosedur operasional standar (*SOP*), *runbook*, serta berkas konfigurasi perangkat jaringan (*core switch, firewall, router, AP, server*) di lingkungan PT Belawan New Container Terminal.

---

## 🌟 Fitur Utama (Upgrade Versi 2)

### 1. Desain Baru Bersih Premium (Palet Identitas Resmi BNCT)
- **Desain Premium & Minimalis**: Mengadopsi palet korporat resmi PT Belawan New Container Terminal: Navy Utama (`#0A1A8C`), Aksen Merah (`#E8283C`), latar abu kebiruan sangat lembut (`#EEF0F6`), wadah shell putih bersudut 28px, dan pill menu aktif ink (`#0B1340`).
- **Dark Mode & Light Mode**: Dilengkapi toggle tema dengan animasi melingkar *View Transitions API*, sinkronisasi preferensi profil pengguna, dan anti-flicker saat dimuat.
- **Tipografi Lokal Outfit**: Menggunakan font modern Outfit yang disimpan secara offline lokal di `static/fonts/` (tanpa ketergantungan CDN internet).
- **Desain Responsif 100% (HP, Tablet, Desktop)**:
  - **Arsitektur App Bar & Page Header Terpisah**: Mencegah tumpang tindih judul dengan tombol aksi di layar HP/tablet. App Bar sticky di atas hanya berisi navigasi dan aksi global (maksimal 3 tombol di HP); Page Header mengalir normal di bawahnya dengan makro terstandarisasi `page_header` dan tipografi responsif `clamp()`.
  - **Floating Action Button (FAB) Mobile**: Tombol upload dokumen di layar smartphone dialihkan menjadi FAB bulat merah BNCT (`#E8283C`, 56x56px) di pojok kanan bawah yang ramah jempol.
  - **Drawer Sidebar Off-Canvas**: Di smartphone & tablet portrait (`<=1024px`), sidebar menjadi drawer sentuh halus dengan backdrop overlay gelap dan penguncian scroll latar.
  - **Tabel Responsif Berbasis Kartu**: Tabel daftar dokumen, riwayat versi, pengguna, dan audit log bertransformasi menjadi kartu bertumpuk di HP/tablet tanpa scroll horizontal.
  - **Matriks Hak Akses Tab/Accordion**: Di perangkat layar sentuh, matriks perizinan bertransformasi menjadi tab per peran (Admin vs User) dengan kartu toggle saklar yang lapang.
  - **Heatmap Mingguan Adaptif**: Matriks jam x hari 24x7 otomatis berganti menjadi daftar harian ringkas dengan progress bar di smartphone (`<640px`).
  - **Diff Viewer Fleksibel**: Pemilih versi acuan & pembanding otomatis tersusun vertikal penuh di layar kecil.
  - **Sentuhan Nyaman (Touch Target >= 44x44px)**: Semua tombol, ikon aksi, dan input memenuhi rekomendasi WCAG 44x44px serta font input 16px untuk mencegah auto-zoom di iOS.

### 2. Manajemen Dokumen & Riwayat Versi Otomatis
- **Pembaruan Versi (n+1)**: Pengguna dengan hak akses dapat langsung memperbarui dokumen dengan catatan perubahan (*change note*) wajib tanpa hambatan persetujuan manual, menjaga kecepatan operasional IT.
- **Diff Viewer Side-by-Side & Inline**: Membandingkan perbedaan baris teks konfigurasi jaringan (`.txt`, `.cfg`, `.conf`, `.yaml`, `.json`, `.ini`) dan file Microsoft Word (`.docx`) dengan highlight baris tambah (hijau) dan hapus (merah).
- **Rollback Aman (Admin)**: Kemampuan memulihkan konfigurasi lama ke versi aktif tanpa menghapus riwayat sebelumnya.
- **Verifikasi Checksum SHA-256**: Setiap versi berkas dihitung nilai hash SHA-256 untuk memastikan integritas dan anti-tampering.

### 3. Matriks Hak Akses & RBAC (Role-Based Access Control)
- **14 Kode Hak Akses Granular**: Meliputi hak dashboard, lihat dokumen, upload, update versi, download, diff, rollback, hapus, audit log, kelola user, kelola kategori, dan izin khusus.
- **Toggle Switch Real-Time**: Administrator dapat mengaktifkan atau menonaktifkan hak akses per peran (*Admin* vs *User*) langsung melalui antarmuka web.
- **Override Izin Per Pengguna**: Fleksibilitas memberikan izin khusus (*allow*) atau pemblokiran (*deny*) untuk pengguna tertentu.
- **Pembatasan Kategori**: Kemampuan membatasi akses kategori dokumen tertentu bagi staf tertentu.

### 4. Hardening Keamanan Enterprise
- **UUID Public ID**: Seluruh tautan URL dokumen, versi, dan pengguna menggunakan UUID 128-bit (`public_id`) untuk mencegah *ID enumeration*.
- **Opaque 404 Restriction**: Permintaan terhadap resource yang tidak memiliki hak akses mengembalikan status `404 Not Found` (bukan 403) agar keberadaan data sensitif tidak bocor.
- **Validasi Magic Bytes**: Memeriksa signature biner berkas saat diunggah guna mencegah *file spoofing* atau *polyglot payload*.
- **Rate Limiting (Flask-Limiter)**: Membatasi percobaan login (maksimal 5 percobaan/menit/IP) untuk mencegah serangan *brute force*.
- **Security Headers & Cookie Hardening**: Dilengkapi CSP (*Content Security Policy*), `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `HttpOnly`, `SameSite=Lax`.
- **Configurable Admin URL**: Prefix rute administrasi dapat diubah via environment variable (`ADMIN_URL_PREFIX`).

### 5. Dasbor Analitik & Heatmap Aktivitas
- **Chart.js Lokal Offline**: Grafik bar aktivitas pembaruan dokumen harian dengan pilihan rentang waktu (7 hari, 30 hari, 90 hari) dan ekspor CSV.
- **Weekly Heatmap Matrix**: Visualisasi matriks aktivitas 12 minggu bergaya GitHub commit tracker.
- **Kesehatan Dokumen (Health Gauge)**: Menghitung persentase dokumen jaringan yang rutin diperbarui dalam 90 hari terakhir.
- **Top Kontributor**: Daftar pengguna yang paling aktif memelihara dokumentasi jaringan.

### 6. Dukungan Dwibahasa Penuh (Bilingual i18n: ID & EN)
- **Bahasa Indonesia (ID) & English (EN)**: Seluruh antarmuka, flash message, tabel, modal, drawer, halaman login, profil, dan audit log mendukung dua bahasa.
- **100% Offline Static Catalogs**: Menggunakan `Flask-Babel` (gettext) tanpa ketergantungan API terjemahan eksternal atau internet.
- **Prioritas Locale Selector Otomatis**:
  1. Preferensi pengguna yang tersimpan di database (`users.language`).
  2. Cookie bahasa browser (`netdocvault_lang`).
  3. Header `Accept-Language` browser (whitelist `id` atau `en`).
  4. Default konfigurasi sistem (`BABEL_DEFAULT_LOCALE = 'id'`).
- **Pill Switcher Elegan**: Tombol pengalih cepat `ID | EN` tersedia di header desktop (sebelah toggle tema), drawer sentuh mobile, dan form login.
- **Lokalisasi Format**: Tanggal/waktu, waktu relatif (*"2 jam lalu"* vs *"2 hours ago"*), pemisah ribuan (*1.000* vs *1,000*), dan ukuran file (*1,5 MB* vs *1.5 MB*).
- **Integritas Data Teknis**: Judul dokumen, deskripsi dokumen, catatan perubahan, dan nama kategori kustom buatan administrator tetap dipertahankan asli tanpa diubah.
- **Bentuk Jamak (ngettext)**: Mendukung aturan jamak gettext (*"1 dokumen" / "5 dokumen"* vs *"1 document" / "5 documents"*).

---

## 🛠️ Stack Teknologi

- **Backend**: Python 3.13+, Flask, Flask-SQLAlchemy, Flask-Login, Flask-WTF, Flask-Migrate (Alembic), Flask-Limiter
- **Keamanan & Utilitas**: Pillow (Crop & strip EXIF avatar), python-docx (Ekstraksi teks Word), difflib (Side-by-side Diff engine), Werkzeug
- **Database**: SQLite (dapat dipindah langsung ke PostgreSQL via `DATABASE_URL`)
- **Frontend**: HTML5, Jinja2 Macro Components, Pure CSS (Ember Dashboard Theme), Pure Vanilla JavaScript (No React / No Node.js build step)
- **Aset Lokal**: Font Outfit lokal (WOFF2), Chart.js lokal (`static/vendor/chart.min.js`), 24+ Ikon SVG Lucide lokal

---

## 🚀 Panduan Menjalankan Aplikasi

### Di Lingkungan Windows / VM Lokal

1. **Buka Terminal di folder proyek:**
   ```powershell
   cd NetDocVault
   ```

2. **Masuk ke Virtual Environment:**
   ```powershell
   .\venv\Scripts\Activate.ps1
   ```

3. **Jalankan Aplikasi:**
   ```powershell
   python app.py
   ```
   *Atau langsung jalankan skrip runner:*
   ```powershell
   .\run.ps1
   # atau klik run.bat
   ```

4. **Akses melalui Browser:**
   - Akses lokal: `http://127.0.0.1:5000`
   - Akses jaringan / VM: `http://<IP_SERVER_ANDA>:5000`

---

## 🔐 Akun Default Sistem

| Username | Peran | Catatan |
|---|---|---|
| `admin` | Administrator | Akses penuh seluruh modul dan hak akses (Password dikonfigurasi via `INITIAL_ADMIN_PASSWORD` di `.env`) |
| `staf.it` | User | Akses operasional upload, update & diff (Password dikonfigurasi via `INITIAL_USER_PASSWORD` di `.env`) |

> **Catatan:** Pengguna baru atau akun dengan status `must_change_password` akan otomatis diarahkan ke halaman ganti password saat login pertama kali.

---

## ⚙️ Konfigurasi Environment (`.env`)

Salin template file konfigurasi `.env.example` menjadi `.env` di direktori utama:

```bash
# Di Linux / macOS:
cp .env.example .env

# Di Windows PowerShell:
Copy-Item .env.example .env
```

Sesuaikan parameter di file `.env` (file ini dilindungi oleh `.gitignore` sehingga tidak akan terunggah ke repositori):

```env
# Kunci Rahasia Session & CSRF (Gunakan string acak panjang untuk lingkungan produksi)
SECRET_KEY=your-super-secret-random-key-change-in-production

# Koneksi Database (SQLite lokal atau PostgreSQL)
DATABASE_URL=sqlite:///netdocvault.db

# Kustomisasi URL Administrasi (Menyembunyikan rute admin standar)
ADMIN_URL_PREFIX=/management

# Batas Maksimal Upload Berkas (25 MB)
MAX_CONTENT_LENGTH=26214400

# Kredensial Akun Awal Saat First Run
INITIAL_ADMIN_PASSWORD=GantiDenganPasswordKuatAdmin
INITIAL_USER_PASSWORD=GantiDenganPasswordKuatUser
```

> ⚠️ **PENTING:** Jangan pernah meng-commit file `.env` asli ke GitHub. Selalu simpan kredensial dan kunci rahasia secara aman di server produksi.

---

## 💾 Panduan Backup & Pemeliharaan Database

### Menjalankan Backup Manual

**Pada Windows:**
```powershell
.\backup.ps1
```

**Pada Linux / VM:**
```bash
chmod +x backup.sh
./backup.sh
```

Salinan database `netdocvault.db` dan seluruh isi folder dokumen `storage/` akan disimpan rapi di dalam folder `backup/backup_YYYYMMDD_HHMMSS/`.

### Migrasi Database (Flask-Migrate)

Jika terdapat penambahan skema di kemudian hari:
```powershell
$env:FLASK_APP="app.py"
flask db migrate -m "deskripsi perubahan"
flask db upgrade
```

### Pemeliharaan Katalog Terjemahan Dwibahasa (i18n)

Jika ada penambahan teks antarmuka atau bahasa baru di masa mendatang, gunakan skrip otomasi yang telah disediakan:

**Pada Windows:**
```powershell
# Ekstrak, update, terjemahkan, dan compile seluruh katalog:
.\i18n.bat all

# Perintah per tahapan:
.\i18n.bat extract    # Ekstrak string translatable ke messages.pot
.\i18n.bat update     # Update katalog id dan en dengan string baru
.\i18n.bat populate   # Jalankan generator kamus terjemahan otomatis
.\i18n.bat compile    # Kompilasi file .po menjadi binary .mo
```

**Pada Linux / VM:**
```bash
chmod +x i18n.sh
./i18n.sh all
```

Glosarium istilah resmi BNCT dapat dilihat di [docs/i18n-glossary.md](file:///docs/i18n-glossary.md).

### Menjalankan Automated Test (Pytest)

Aplikasi dilengkapi suite pengujian otomatis mencakup autentikasi, matriks izin RBAC, validasi magic bytes, dan REST API:
```powershell
.\venv\Scripts\python.exe -m pytest tests
```

---

## 🌐 Panduan Deployment Produksi (Gunicorn + Nginx di Linux)

Jika aplikasi dipindahkan ke server Linux Ubuntu/Debian produksi:

1. **Install Gunicorn:**
   ```bash
   pip install gunicorn
   ```

2. **Jalankan via Systemd Service (`/etc/systemd/system/netdocvault.service`):**
   ```ini
   [Unit]
   Description=NetDocVault Flask Application - BNCT
   After=network.target

   [Service]
   User=www-data
   WorkingDirectory=/var/www/NetDocVault
   Environment="PATH=/var/www/NetDocVault/venv/bin"
   ExecStart=/var/www/NetDocVault/venv/bin/gunicorn --workers 3 --bind 127.0.0.1:5000 "app:create_app()"

   [Install]
   WantedBy=multi-user.target
   ```

3. **Konfigurasi Reverse Proxy Nginx:**
   ```nginx
   server {
       listen 80;
       server_name netdocvault.example.com;
       client_max_body_size 30M;

       location / {
           proxy_pass http://127.0.0.1:5000;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }

       location /static/ {
           alias /var/www/NetDocVault/static/;
           expires 30d;
       }
   }
   ```


---

## 📱 Pengujian & Audit Responsif Otomatis (Playwright Test Suite)

Aplikasi telah diaudit secara komprehensif pada **10 ukuran layar** berbeda:
- **HP Kecil**: 360 x 740 px
- **HP Umum**: 390 x 844 px
- **HP Besar**: 430 x 932 px
- **HP Landscape**: 844 x 390 px
- **Tablet Portrait**: 768 x 1024 px & 820 x 1180 px
- **Tablet Landscape**: 1024 x 768 px & 1180 x 820 px
- **Laptop**: 1366 x 768 px
- **Desktop**: 1440 x 900 px

### Menjalankan Test Suite Responsif:
Pastikan aplikasi NetDocVault sedang aktif di `http://127.0.0.1:5000/`. Jalankan perintah pengujian otomatis berikut:

```powershell
# Jalankan seluruh test suite responsif Playwright
.\venv\Scripts\python.exe -m pytest tests/test_responsive_playwright.py -v
```

Pengujian ini memverifikasi:
1. **Zero Horizontal Scroll**: Memastikan `document.documentElement.scrollWidth <= document.documentElement.clientWidth` di setiap halaman dan ukuran layar.
2. **Zero Overflow Elements**: Memastikan tidak ada card, input, atau elemen layout yang meluber ke kanan keluar layar.
3. **Off-Canvas Drawer Navigation**: Memastikan sidebar bertransformasi menjadi drawer terisolasi yang dapat dibuka/tutup dengan tombol hamburger dan backdrop overlay.
4. **Table-to-Card Transformation**: Memastikan tabel HTML bertransformasi menjadi kartu bertumpuk (`display: block`, `thead` disembunyikan) pada layar tablet & HP.
5. **Permissions Matrix Accordion**: Memastikan tabel hak akses matriks berganti menjadi tab interaktif per peran di layar sempit.
6. **Touch Target Dimensions**: Memastikan target sentuh navigasi, tombol tema, dan tombol aksi berukuran minimal 44x44 piksel.

### Menjalankan Ulang Audit Visual & Screenshot Lengkap:
```powershell
# Mengambil ulang screenshot seluruh halaman pada 10 viewport (Light & Dark Mode)
.\venv\Scripts\python.exe tools/audit_responsive.py after
```
Laporan lengkap hasil audit sebelum dan sesudah perbaikan tersimpan di file:  
`docs/responsive-audit/REPORT.md` dengan tangkapan layar di `docs/responsive-audit/before/` dan `docs/responsive-audit/after/`.
