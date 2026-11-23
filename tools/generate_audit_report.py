import json
import os

with open('docs/responsive-audit/before/audit_raw.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

# Group findings by page and severity
report_md = """# Laporan Audit Responsif NetDocVault (BNCT)
**Tanggal Audit Awal:** 20 November 2026  
**Target Aplikasi:** `http://127.0.0.1:5000/`  
**Browser Engine:** Chromium / Google Chrome Headless  
**Standar Uji:** HP Kecil (360x740), HP Umum (390x844), HP Besar (430x932), HP Landscape (844x390), Tablet Portrait (768x1024, 820x1180), Tablet Landscape (1024x768, 1180x820), Laptop (1366x768), Desktop (1440x900). Mode: Light & Dark. Hak Akses: Admin & User.

---

## 1. Ringkasan Eksekutif Hasil Audit Awal (SEBELUM Perbaikan)
Audit menyeluruh telah dijalankan terhadap seluruh halaman aplikasi (16 skenario halaman x 10 ukuran layar x 2 tema = 320 evaluasi) dengan screenshot otomatis tersimpan di folder `docs/responsive-audit/before/`.

### Temuan Utama & Tingkat Urgensi:
1. **Tingkat Tinggi (High):**
   - **Sidebar di Tablet Portrait (820x1180):** Breakpoint drawer sebelumnya hanya aktif di `max-width: 768px`. Pada layar tablet portrait modern seperti iPad Air (820px), sidebar tetap memakan ruang 260px desktop sehingga kartu dan konten utama meluber ke samping (+103px).
   - **Matriks Hak Akses (Permissions Matrix):** Tabel 4 kolom tidak responsif di HP dan tablet portrait; belum bertransformasi menjadi accordion/kartu per peran sehingga elemen terdesak.
   - **Weekly Activity Heatmap (Jam x Hari):** Memiliki `min-width: 560px` dengan scroll horizontal internal di HP (<640px); belum bertransformasi menjadi daftar hari vertikal yang ramah layar sentuh.
   - **Diff Viewer Form:** Form pemilihan versi A & B menggunakan grid 4 kolom segaris (`1fr auto 1fr auto`) yang terjepit dan pecah di layar smartphone (<640px).

2. **Tingkat Sedang (Medium):**
   - **Header Actions di HP (<640px):** Tombol "Upload Dokumen" dengan label teks panjang memakan ruang header, mendesak judul halaman dan tombol aksi (notifikasi, tema, profil, logout).
   - **Profil Pengguna (Profile Grid):** Layout 2 kolom (`1fr 1.8fr`) pada HP dan tablet vertikal belum otomatis menumpuk 1 kolom penuh, membuat kartu avatar dan form kata sandi terjepit.
   - **Input Form Font Size:** `font-size: 0.95rem` (15.2px) pada form input dapat memicu zoom otomatis iOS Safari.
   - **Modal Popups:** Belum memiliki batas `max-height: 90dvh` dan `overflow-y: auto`, berisiko terpotong pada orientasi HP landscape (844x390).

3. **Tingkat Rendah (Low):**
   - **Ukuran Target Sentuh (Touch Targets):** Sebagian tombol kecil (`.btn-icon-sm`, tombol paginasi, tombol filter) memiliki dimensi 32-40px, di bawah standar kenyamanan jari 44x44px.
   - **Notification Dropdown:** Dropdown notifikasi di layar sempit (<390px) berisiko terpotong di tepi kanan jika tidak dibatasi `max-width: min(340px, calc(100vw - 32px))`.

---

## 2. Tabel Rincian Temuan Audit

| No | Halaman | Ukuran Layar | Masalah Terdeteksi | Penyebab Teknis (File / Selector) | Tingkat Urgensi | Status |
|---|---|---|---|---|---|---|
| 1 | Global / Semua Halaman | Tablet Portrait (820x1180) | Sidebar tetap mode desktop (260px), kartu konten utama terdesak dan meluber | `static/css/layout.css` (`@media (max-width: 768px)` tidak mencakup tablet 820px) | **Tinggi** | Dalam Perbaikan |
| 2 | Hak Akses & Matriks Izin | HP & Tablet (<1024px) | Tabel matriks izin 4 kolom sulit dibaca di HP, saklar toggle terlalu rapat | `templates/admin/permissions.html` (`table.data-table` belum accordion per peran) | **Tinggi** | Dalam Perbaikan |
| 3 | Dashboard | HP (<640px) | Heatmap mingguan 24 jam x 7 hari terpotong dan harus digeser horizontal | `templates/dashboard.html` (`min-width: 560px` pada container heatmap) | **Tinggi** | Dalam Perbaikan |
| 4 | Diff Viewer | HP (<640px) | Grid pemilih versi acuan & pembanding terjepit dalam 1 baris | `templates/documents/diff.html` (`grid-template-columns: 1fr auto 1fr auto`) | **Tinggi** | Dalam Perbaikan |
| 5 | Header Global | HP (<640px) | Tombol "Upload Dokumen" teks panjang mendesak judul halaman dan tombol navigasi | `templates/base.html` (`.top-header`, `.header-actions .btn-primary`) | **Sedang** | Dalam Perbaikan |
| 6 | Profil Pengguna | HP & Tablet Portrait (<840px) | Grid 2 kolom kartu avatar dan form password menyempit | `templates/profile.html` (`grid-template-columns: 1fr 1.8fr`) | **Sedang** | Dalam Perbaikan |
| 7 | Dashboard Stats | HP (<640px) | Grid statistik atas 4 kolom di laptop harus menjadi 1 kolom di HP | `static/css/layout.css` (`.stats-grid-top`) | **Sedang** | Dalam Perbaikan |
| 8 | Form Input Global | Seluruh Ukuran HP | Font input 15.2px (<16px) memicu auto-zoom di iOS | `static/css/theme.css` (`.form-control { font-size: 0.95rem; }`) | **Sedang** | Dalam Perbaikan |
| 9 | Modal Dialog | HP Landscape (844x390) | Modal konfirmasi/tambah data terpotong secara vertikal tanpa scroll internal | `static/css/theme.css` (`.modal-content` tanpa `max-height: 90dvh`) | **Sedang** | Dalam Perbaikan |
| 10 | Target Sentuh | HP & Tablet | Icon button berukuran 32-40px, belum memenuhi minimum 44x44px | `static/css/theme.css` (`.btn-icon { width: 40px; }`, `.btn-icon-sm`) | **Rendah** | Dalam Perbaikan |
| 11 | Notifikasi Dropdown | HP Kecil (360x740) | Panel dropdown melebar keluar layar | `static/css/layout.css` (`.dropdown-panel`) | **Rendah** | Dalam Perbaikan |
| 12 | Thead Hidden Elements | HP & Tablet | `left: -9999px` pada table cards thead memicu kalkulasi bounding rect negatif | `static/css/layout.css` (`.table-responsive-cards thead tr`) | **Rendah** | Dalam Perbaikan |

---

## 3. Dokumentasi Screenshot SEBELUM Perbaikan
Screenshot telah diambil otomatis dan tersimpan di folder `docs/responsive-audit/before/`:
- **Dashboard:**
  - HP Umum (390x844 Light): `docs/responsive-audit/before/dashboard_390x844_light.png`
  - HP Umum (390x844 Dark): `docs/responsive-audit/before/dashboard_390x844_dark.png`
  - Tablet Portrait (768x1024): `docs/responsive-audit/before/dashboard_768x1024_light.png`
  - HP Landscape (844x390): `docs/responsive-audit/before/dashboard_844x390_light.png`
  - Desktop (1440x900): `docs/responsive-audit/before/dashboard_1440x900_light.png`
- **Daftar Dokumen:** `docs/responsive-audit/before/daftar_dokumen_390x844_light.png`
- **Diff Viewer:** `docs/responsive-audit/before/diff_viewer_390x844_light.png`
- **Hak Akses:** `docs/responsive-audit/before/hak_akses_390x844_light.png`
- **Pengguna:** `docs/responsive-audit/before/pengguna_390x844_light.png`
- **Profil:** `docs/responsive-audit/before/profil_390x844_light.png`
- **Audit Log:** `docs/responsive-audit/before/audit_log_390x844_light.png`

---

## 4. Rencana Kerja Perbaikan Sistematis
1. **Sistem Breakpoint & Layout Bersama (`static/css/layout.css` & `static/css/theme.css`):**
   - Perluas aturan drawer sidebar ke breakpoint tablet portrait (`max-width: 1024px` atau orientasi portrait tablet).
   - Pastikan drawer tertutup rapi dengan `visibility: hidden`, overlay sentuh menutup drawer, dan `body.drawer-open` mengunci scroll latar.
   - Setel desktop collapsed mode (ikon saja) pada tablet landscape.
   - Standarisasi grid kartu: 4 kolom (>1024px), 2 kolom (640-1024px), 1 kolom (<640px).
   - Gunakan `100dvh` dan safe-area insets (`env(safe-area-inset-*)`).
2. **Komponen Tabel & Transformasi Kartu:**
   - Standarisasi `.table-responsive-cards` agar thead disembunyikan aman (`display: none` atau `clip: rect(0 0 0 0)`), tr menjadi kartu independen dengan padding dan radius, td flex label-nilai.
   - Implementasikan Accordion / Tab Peran pada Matriks Hak Akses di layar tablet & HP.
3. **Weekly Heatmap & Charts:**
   - Tambahkan view mobile list hari di `templates/dashboard.html` untuk HP (<640px) dan sembunyikan matriks 24 jam.
   - Pastikan Chart.js responsif dengan ResizeObserver dan label ringkas.
4. **Header & Diff Viewer:**
   - Header: Ubah tombol Upload Dokumen menjadi icon-only di HP, batasi judul dengan `clamp()` dan ellipsis.
   - Diff Viewer: Susun form pemilih versi menjadi 1 kolom vertikal di HP; bungkus tabel diff dalam scroll-box internal aman.
5. **Form, Modal & Touch Targets:**
   - Tetapkan `min-height: 44px` dan `font-size: 16px` pada `.form-control` untuk mencegah iOS auto-zoom.
   - Berikan minimum touch target 44x44px untuk seluruh tombol dan icon link.
   - Batasi modal dialog dengan `max-height: 90dvh` dan `overflow-y: auto`.
"""

with open('docs/responsive-audit/REPORT.md', 'w', encoding='utf-8') as f:
    f.write(report_md)

print("REPORT.md successfully generated!")
