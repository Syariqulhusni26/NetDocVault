# ANALISIS PROYEK NETDOCVAULT UNTUK USULAN PROYEK MAGANG IT BNCT 2026 – SLIDE 8

Dokumen ini memuat analisis menyeluruh sistem **NetDocVault** berdasarkan inspeksi kode sumber aktual, basis data, dan arsitektur sistem di lingkungan PT Belawan New Container Terminal (BNCT). Dokumen ini dirancang sebagai referensi lengkap untuk penyusunan materi presentasi PowerPoint Program Magang IT 2026, khususnya **Slide 8: Usulan Proyek Magang**.

---

# BAGIAN I: HASIL INSPEKSI TEKNIS PROYEK NETDOCVAULT (FAKTA KODE)

Berdasarkan pemeriksaan langsung pada berkas proyek (`models.py`, `app.py`, `routes/`, `services/`, dan `config.py`):

### 1. Arsitektur & Teknologi
- **Backend Framework:** Python 3.13+, Flask 3.1.1, Flask-SQLAlchemy 3.1.1, Flask-Login 0.6.3, Flask-WTF 1.2.2 (CSRF Protection), Flask-Migrate 4.1.0 (Alembic), Flask-Limiter 4.1.1 (*Rate Limiting* login 5x/menit), Flask-Babel 4.0.0 (*Dwibahasa ID/EN*).
- **Frontend Architecture:** Arsitektur *Server-Side Rendered* (SSR) murni tanpa React/Node.js build step. Menggunakan Jinja2 Macros terstandarisasi, Pure CSS modern (palet resmi korporat BNCT: Navy `#0A1A8C`, Merah `#E8283C`, latar `#EEF0F6`), dan Vanilla JavaScript murni.
- **Kemampuan Offline Penuh (Air-Gapped Ready):** 100% aset disimpan secara lokal di `static/` (Chart.js lokal, 24+ ikon Lucide SVG lokal, font Outfit lokal format WOFF2). Tidak ada ketergantungan CDN internet, sehingga aman dijalankan di jaringan internal/VM offline pelabuhan.
- **Basis Data:** SQLite (`netdocvault.db`) dengan skema 10 tabel relasional:
  1. `users`: data akun, role (`admin`/`user`), hash password, preferensi tema & bahasa, status `must_change_password`.
  2. `categories`: kategori dokumen (*Policy, Runbook, Config Network, SOP, Lainnya*).
  3. `documents`: data induk dokumen, UUID `public_id`, relasi versi aktif `current_version_id`, status *soft delete*.
  4. `document_versions`: riwayat versi dokumen, nomor versi ($v_1, v_2, \dots$), nama berkas acak UUID, nama asli, ukuran, hash SHA-256, catatan perubahan (*change note*), pengunggah, dan waktu unggah.
  5. `audit_logs`: jejak audit lengkap (*action, document_id, version_id, user_id, ip_address, detail, timestamp*).
  6. `permissions`: 28 kode hak akses teknis granular.
  7. `role_permissions`: pemetaan izin default untuk role Admin dan User.
  8. `user_permissions`: *override* izin per individu pengguna (`allow` atau `deny`).
  9. `category_access`: pembatasan akses kategori dokumen per pengguna atau peran.
  10. `login_attempts`: rekaman percobaan login untuk audit keamanan dan mitigasi *brute-force*.

### 2. Alur Kerja (Workflow) Change Management Aktual
- **Mekanisme Pembaruan:** Pembaruan versi dokumen/konfigurasi mengadopsi prinsip *High-Velocity Operational Change Tracking* (tanpa alur persetujuan bertingkat formal/approval gate). Pengguna yang memiliki hak `update_version` dapat langsung mengunggah file revisi menjadi versi terbaru ($n+1$).
- **Kewajiban Catatan Perubahan (*Mandatory Change Note*):** Setiap kenaikan versi mewajibkan pengisian catatan perubahan; formulir akan menolak pembaruan jika catatan kosong.
- **Integritas Berkas (Anti-Tampering):** Setiap berkas yang masuk divalidasi *magic bytes/binary signature* (mencegah *file spoofing*), disimpan dengan nama UUID acak di folder `storage/`, dan dihitung nilai **SHA-256 Checksum**.
- **Mesin Komparasi (Diff Viewer):** Modul `services/diff.py` mampu membandingkan teks konfigurasi jaringan (`.txt`, `.cfg`, `.conf`, `.yaml`, `.json`, `.ini`) serta dokumen Word (`.docx`) baik secara *side-by-side* maupun *inline unified diff*.
- **Rollback Non-Destruktif:** Rollback (dibatasi hanya untuk Admin) tidak menghapus data, melainkan menyalin kembali konten versi lama menjadi versi baru yang lebih tinggi ($n+1$), memastikan integritas riwayat tidak pernah terputus (*immutable history*).
- **Data Nyata yang Sudah Tersimpan di Database:**
  - Konfigurasi Core Switch: `SW-BNCT-CORE(Configuration)` pada kategori *Config Network* dengan 3 versi tercatat: *v1 (Versi awal)*, *v2 (Adding OSPF to Interconnection Switch Area 60)*, dan *v3 (Adding Vlan 204 Terminal and OSPF to 204)*.
  - Prosedur Darurat: `DR RunBook` pada kategori *Policy* berupa dokumen draft *Disaster Recovery TOS (Terminal Operating System)* BNCT.
  - Akun Pengguna Nyata: Terdaftar akun pembimbing BNCT `muhammad.fachri` (Admin), pembuat `husni` (Admin), akun shift `itshift` (User), dan `indahzahrani`.

---

# BAGIAN II: ANALISIS KEBUTUHAN BNCT & PERMASALAHAN (PROBLEM)

### A. Masalah Umum Change Management Infrastruktur IT
1. **Pencatatan Konfigurasi Tersebar (*Configuration Sprawl*):** Perubahan konfigurasi switch/router/firewall sering dilakukan secara cepat saat insiden lapangan dan hanya tersimpan di laptop teknisi atau catatan pribadi tanpa repositori terpusat.
2. **Ketiadaan Visibilitas Riwayat Perubahan (*Blind Spot Troubleshooting*):** Ketika jaringan terminal mengalami gangguan (misal: *looping*, VLAN terputus, atau *routing issue*), tim IT membutuhkan waktu lama untuk mengidentifikasi: *siapa yang mengubah konfigurasi, kapan diubah, dan baris konfigurasi mana yang berubah*.
3. **Risiko Modifikasi Tanpa Jejak (*Untracked Drift*):** Tidak adanya pencatatan hash integritas (SHA-256) membuka risiko berkas konfigurasi acuan rusak, hilang, atau dimodifikasi tanpa otorisasi.
4. **Dokumen Kebijakan & SOP Ketinggalan Versi (*Stale Documentation*):** Dokumen tata kelola (*Governance*) dan SOP operasional sering kali tidak tersinkronisasi antar-shift kerja di pelabuhan yang beroperasi 24/7.

### B. Korelasi Nyata terhadap Lingkungan Operasional IT BNCT
| Aktivitas Tim IT BNCT | Kebutuhan Riil di Lapangan | Kondisi Saat Ini (As-Is) | Peran NetDocVault yang Diusulkan |
|---|---|---|---|
| **1. Pengelolaan Aset & Inventaris** | Pendataan perangkat switch, AP, server, CCTV, PC terminal yang baru masuk. | Menggunakan **Snipe-IT** untuk pencatatan nomor seri, status aset, dan lokasi rak/ruang. | **Bukan pengganti Snipe-IT**, melainkan komplementer: NetDocVault menyimpan *file backup running-config* dari aset switch/router yang tercatat di Snipe-IT. |
| **2. Dokumentasi Topologi Layer 2** | Pembuatan dan pemeliharaan topologi jaringan L2 untuk **Terminal A** dan **Terminal B**. | Topologi dibuat dalam format Visio (`.vsdx`), PDF, atau gambar teknis. Rawan usang jika ada perubahan link/VLAN. | Menjadi **repositori terpusat berkas topologi L2** dengan riwayat versi lengkap setiap kali ada penambahan trunk/access port. |
| **3. Pemeliharaan & Troubleshooting Jaringan** | Pemeliharaan berkala switch/AP serta investigasi cepat saat jaringan Terminal A & B *down*. | Teknisi harus memeriksa switch satu per satu atau mencari berkas config lama secara manual. | Menyediakan **Diff Viewer visual** untuk membandingkan baris config sebelum dan sesudah perubahan, serta fitur **Rollback** cepat ke *golden config*. |
| **4. Pengelolaan Dokumen Kebijakan & Governance** | Kolaborasi penyusunan dokumen kebijakan, SOP, dan *runbook* bersama staf Governance. | Dokumen dibagikan via folder bersama atau pesan instan; rawan salah pakai versi lama. | Repositori formal dokumen **Policy, SOP, dan Runbook** (seperti *TOS Disaster Recovery*) dengan pembatasan hak akses berbasis kategori. |
| **5. Operasional Terminal 24/7** | Sistem IT pelabuhan (TOS, Gate System, Crane) menuntut *uptime* tinggi tanpa toleransi jeda. | Koordinasi antar-shift (Shift Pagi, Sore, Malam) memerlukan transparansi riwayat kerja tim sebelumnya. | **Audit Trail & Dasbor Analitik** yang menampilkan linimasa aktivitas update konfigurasi secara *real-time*. |

> **Pembedaan Objektif:** NetDocVault **tidak diusulkan** sebagai sistem monitoring jaringan *real-time* (seperti Zabbix/PRTG yang melakukan ping/SNMP) ataupun sistem inventaris fisik (seperti Snipe-IT). NetDocVault diusulkan spesifik sebagai **Sistem Dokumentasi, Manajemen Konfigurasi Jaringan, dan Audit Trail Perubahan Teknis (Technical Change Management Vault)**.

---

# BAGIAN III: ANALISIS SOLUSI & ALUR KERJA (SOLUTION)

### 1. Tujuan Utama Sistem
Menyediakan wadah repositori terpusat (*centralized vault*) yang aman, terlacak, dan berintegritas tinggi untuk mengelola riwayat versi konfigurasi perangkat jaringan (Terminal A & B) serta dokumen operasional/tata kelola IT BNCT.

```
+-------------------------------------------------------------------+
|                     TEKNISI / STAF IT BNCT                        |
+-------------------------------------------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|                       NETDOCVAULT SYSTEM                          |
|  1. Validasi Magic Bytes & Format Ekstensi                        |
|  2. Kalkulasi Hash SHA-256 (Integritas Data)                      |
|  3. Simpan File dengan UUID Acak di storage/                      |
|  4. Buat Versi Baru (v n+1) & Wajib Catatan Perubahan             |
|  5. Rekam Log Audit Otomatis (User, Timestamp, IP Address, Aksi)  |
+-------------------------------------------------------------------+
             |                                    |
             v                                    v
+-----------------------------+      +------------------------------+
|     DIFF VIEWER VISUAL      |      |     AUDIT TRAIL & DASBOR     |
| - Side-by-Side Comparison   |      | - Linimasa Aktivitas Shift   |
| - Inline Unified Diff       |      | - Health Gauge Dokumen (90d) |
| - Deteksi Tambah/Hapus Baris|      | - Weekly Hourly Matrix 24x7  |
+-----------------------------+      +------------------------------+
             |
             v
+-----------------------------+
|    ROLLBACK AMAN (ADMIN)    |
| - Mengembalikan config lama |
| - Non-destruktif (v n+1)    |
+-----------------------------+
```

### 2. Cara Kerja Solusi di Lingkungan IT BNCT
1. **Penyimpanan Terstruktur Per Kategori:** Berkas dikelompokkan ke dalam kategori khusus seperti `Config Network` (untuk switch Core, Distribution, Access Terminal A & B), `Runbook` (prosedur penanganan TOS & Gate), `Policy` (kebijakan keamanan siber), dan `SOP` (standar kerja IT).
2. **Komparasi Cepat Perubahan Konfigurasi:** Ketika engineer menambahkan VLAN operasional terminal (seperti data riil `VLAN 204 Terminal` pada database), tim IT dapat langsung membuka menu **Diff Viewer** untuk melihat perbedaan sintaks konfigurasi lama vs baru secara presisi (baris hijau untuk penambahan, baris merah untuk penghapusan).
3. **Mitigasi Insiden Melalui Non-Destructive Rollback:** Jika konfigurasi switch baru menyebabkan gangguan koneksi crane atau gate terminal, Administrator dapat mengeksekusi *Rollback* dengan satu klik. Sistem akan mengambil berkas konfigurasi stabil sebelumnya dan menjadikannya versi aktif baru, mempercepat pemulihan layanan tanpa kehilangan jejak kesalahan.
4. **Keamanan & Otorisasi Bertingkat (RBAC):** Staf shift hanya diberikan hak melihat dan mengunduh konfigurasi, engineer jaringan memiliki hak memperbarui versi, sementara hak rollback dan manajemen hak akses dipegang penuh oleh Supervisor/Admin IT.

---

# BAGIAN IV: IDENTIFIKASI OUTPUT (HASIL PROYEK)

### A. Output yang Sudah Tersedia (Faktual di Workspace)
1. **Aplikasi NetDocVault v2 Siap Pakai:** Berjalan penuh di lingkungan VM lokal/server intranet dengan dukungan dwibahasa (ID/EN) dan antarmuka responsif ramah layar HP/tablet.
2. **Modul Versioning & Checksum SHA-256:** Otomasi penomoran versi ($n+1$), penyimpanan aman dengan nama berkas acak UUID, dan kalkulasi hash integritas data.
3. **Modul Diff Viewer Dua Mode:** Penampil komparasi visual berkas teks konfigurasi jaringan dan dokumen Word (`.docx`) dalam mode *Side-by-Side* dan *Inline Unified Diff*.
4. **Modul Audit Trail Komprehensif & Ekspor CSV:** Pencatatan otomatis setiap tindakan sistem dengan filter multi-parameter (pengguna, aksi, rentang tanggal) serta fitur ekspor data riwayat ke berkas `.csv`.
5. **Modul Matriks Hak Akses Dinamis (RBAC):** Pengaturan saklar perizinan 28 kode akses peran Admin vs User serta fitur *user-level permission override*.
6. **Dasbor Analitik Interaktif:** Visualisasi grafik pembaruan Chart.js, *Weekly Heatmap Matrix* 12 minggu, matriks 24x7 jam aktivitas, dan indikator kesehatan dokumen (*Health Gauge* 90 hari).
7. **Suite Pengujian Otomatis:** 32 unit test Pytest backend (100% lolos) dan 458 automated responsive/touch checks Playwright (100% lolos).

### B. Output yang Dapat Dikembangkan Selama Periode Magang
1. **Katalogisasi Konfigurasi Jaringan Terminal A & Terminal B:** Mengumpulkan, merapikan, dan mengunggah konfigurasi acuan (*baseline running-config*) switch core, distribusi, dan akses di Terminal A & B ke dalam sistem.
2. **Integrasi Repositori Topologi Layer 2:** Mengunggah dan memelihara versi berkas diagram topologi L2 Terminal A & B (format Visio/PDF) secara terstruktur.
3. **Penyesuaian Kategori Spesifik BNCT:** Menyesuaikan kategori sistem menjadi lebih spesifik sesuai kebutuhan tim IT BNCT (misal: `Config-Terminal-A`, `Config-Terminal-B`, `Network-Topology`, `TOS-Runbook`, `IT-Governance`).
4. **Fitur Pengait Metadata Inventaris (Cross-Reference ke Snipe-IT):** Menambahkan kolom input opsional *Asset Tag / ID Snipe-IT* pada dokumen konfigurasi agar konfigurasi di NetDocVault dapat langsung ditautkan dengan aset fisik di Snipe-IT.
5. **Penyusunan Buku Panduan Operasional (*User Manual & SOP*):** Dokumen petunjuk teknis penggunaan NetDocVault bagi staf IT shift dan engineer jaringan BNCT.

---

# BAGIAN V: UKURAN KEBERHASILAN (SUCCESS METRICS)

| No | Indikator Keberhasilan | Cara Mengukur | Target Realistis Magang | Metode Pengujian / Bukti |
|:---:|---|---|---|---|
| 1 | **Tingkat Kelengkapan Riwayat Perubahan** | Persentase berkas konfigurasi/dokumen yang memiliki catatan perubahan wajib dan hash SHA-256 yang valid. | **100%** dari seluruh dokumen yang diunggah tercatat lengkap. | Pemeriksaan tabel `document_versions` dan verifikasi hash via perintah `sha256sum`. |
| 2 | **Akurasi & Ketersediaan Diff Viewer** | Keberhasilan sistem menampilkan komparasi baris teks konfigurasi jaringan saat terjadi pembaruan versi. | **100%** berkas konfigurasi teks (`.cfg`, `.txt`, `.conf`) dapat dibandingkan secara visual. | Pengujian fungsi `generate_diff()` dengan skenario penambahan/penghapusan VLAN dan OSPF. |
| 3 | **Kecepatan Penelusuran Insiden (Audit Trail)** | Waktu yang dibutuhkan staf IT untuk menemukan riwayat perubahan terakhir pada perangkat tertentu saat simulasi troubleshooting. | Waktu pencarian **< 1 menit** menggunakan fitur pencarian dan filter Audit Log. | Simulasi skenario pencarian log perubahan switch Terminal A/B di hadapan mentor. |
| 4 | **Keandalan Fungsional Sistem (System Robustness)** | Seluruh fitur utama (login, upload, diff, rollback, RBAC, export) berjalan tanpa galat pada server VM lokal. | **100% Passed** pada unit test dan zero crash saat diuji pengguna. | Eksekusi test suite `pytest` (32 tes lolos) dan audit responsif peramban. |
| 5 | **Validasi & Penerimaan Pengguna (User Acceptance)** | Evaluasi kesesuaian alur kerja oleh mentor IT dan staf operasional IT BNCT. | Mendapatkan persetujuan fungsional (*Sign-off/Feedback Positif*) dari Mentor IT BNCT. | Formulir pengujian UAT (*User Acceptance Testing*) atau lembar evaluasi berkala magang. |

---

# BAGIAN VI: ANALISIS DAMPAK BAGI BNCT (IMPACT)

### 1. Aspek Operasional IT Terminal
- **Meminimalisir *Downtime* Jaringan Pelabuhan:** Ketika terjadi perubahan konfigurasi yang bermasalah pada switch di area operasional peti kemas, teknisi tidak perlu meraba-raba perubahan manual; perbedaan dapat langsung dideteksi via Diff Viewer dan dipulihkan via Rollback dalam hitungan detik.
- **Transparansi Pergantian Shift (Handover):** Staf IT shift malam dapat langsung melihat log perubahan yang dilakukan shift siang melalui dasbor analitik dan audit trail tanpa ada informasi pemeliharaan yang terputus.

### 2. Aspek Dokumentasi & Infrastruktur Jaringan
- **Sentralisasi Dokumentasi Topologi & Konfigurasi:** Mengakhiri kebiasaan menyimpan berkas konfigurasi di folder lokal masing-masing teknisi. Seluruh diagram topologi L2 Terminal A & B dan backup switch tersimpan di satu repositori terstandarisasi.
- **Integritas Konfigurasi Emas (*Golden Configuration Assurance*):** Verifikasi SHA-256 memastikan berkas konfigurasi yang diunduh untuk penggantian perangkat rusak adalah berkas asli yang belum terkorupsi atau termodifikasi.

### 3. Aspek Tata Kelola (Governance) & Keberlanjutan
- **Kesiapan Audit TI (*Audit-Readiness*):** Memenuhi standar tata kelola perubahan (Change Management) dengan bukti audit digital yang mencatat *siapa, apa, kapan, dan dari IP mana* suatu perubahan dokumen/konfigurasi dilakukan.
- **Transfer Pengetahuan Berkelanjutan (*Knowledge Continuity*):** Ketika ada staf baru atau mahasiswa magang berikutnya, seluruh dokumentasi, prosedur darurat (*DR Runbook*), dan riwayat jaringan terminal sudah terdokumentasi rapi dan mudah dipelajari.

---

# BAGIAN VII: EVALUASI KELAYAKAN PROYEK MAGANG

1. **Relevansi:** **Sangat Tinggi**. Aplikasi menjawab langsung kebutuhan pemeliharaan perangkat jaringan Terminal A & B, sentralisasi diagram topologi L2, serta pengelolaan dokumen kebijakan bersama staf Governance.
2. **Kesiapan Demonstrasi:** **100% Siap**. Aplikasi sudah berjalan stabil di server lokal VM (`http://127.0.0.1:5000` / IP LAN VM), memiliki data konfigurasi riil switch BNCT (`SW-BNCT-CORE.txt`) dan dokumen *DR Runbook*, serta telah lolos uji responsif dan keamanan.
3. **Keterbatasan yang Harus Disampaikan Terbuka kepada Mentor:**
   - Aplikasi ini **bukan Network Monitoring System (NMS)** aktif yang mendeteksi status link up/down (bukan pengganti Zabbix/PRTG).
   - Aplikasi ini **bukan sistem inventaris fisik**, melainkan pendukung manajemen konfigurasi (berdampingan secara harmonis dengan Snipe-IT).
   - Pencadangan konfigurasi switch saat ini masih bersifat *manual upload* oleh teknisi (belum otomatis menarik config via SSH/expect script).
4. **Kelayakan Ruang Lingkup (Scope):** **Sangat Realistis**. Karena fondasi aplikasi sudah selesai 100%, fokus selama masa magang adalah **kustomisasi data riil BNCT, katalogisasi konfigurasi Terminal A & B, pendampingan uji coba tim IT, dan penambahan integrasi penomoran aset Snipe-IT**.

---

# BAGIAN VIII: FORMAT HASIL AKHIR UNTUK SLIDE 8 POWERPOINT

Berikut adalah teks ringkas, padat, formal, dan siap pakai untuk disalin langsung ke lembar presentasi **Slide 8**:

```markdown
================================================================================
SLIDE 8: USULAN PROYEK MAGANG
================================================================================

A. JUDUL PROYEK:
Implementasi NetDocVault: Sistem Sentralisasi Dokumentasi Konfigurasi Jaringan & Audit Perubahan Berbasis Web di PT Belawan New Container Terminal (BNCT)

B. PROBLEM (Latar Belakang Permasalahan):
1. Dokumentasi konfigurasi perangkat jaringan (switch/router) dan topologi L2 Terminal A & B masih berpotensi tersebar di penyimpanan lokal teknisi, menyulitkan standarisasi aset.
2. Proses troubleshooting saat insiden jaringan terkendala akibat sulitnya melacak riwayat teknis: siapa yang mengubah, kapan dilakukan, dan baris parameter apa yang dimodifikasi.
3. Belum tersedianya repositori terpusat yang memverifikasi integritas berkas konfigurasi serta dokumen kebijakan (Governance/SOP) secara otomatis dan akuntabel.

C. SOLUTION (Solusi yang Diterapkan):
1. Menyediakan repositori terpusat berbasis web lokal (offline-ready) dengan penomoran versi otomatis (v1, v2, dst.) dan kewajiban pengisian catatan perubahan teknis.
2. Menghadirkan fitur Diff Viewer visual untuk membandingkan perbedaan baris konfigurasi switch secara presisi, didukung fitur Rollback cepat jika terjadi anomali sistem.
3. Menerapkan kontrol integritas data berbasis SHA-256 checksum, otorisasi peran bertingkat (RBAC), serta pencatatan jejak audit (Audit Trail) digital yang komprehensif.

D. OUTPUT (Hasil Konkret Proyek):
1. Aplikasi web NetDocVault v2 yang beroperasi mandiri di VM lokal BNCT, mendukung dwibahasa (ID/EN) dan tampilan responsif (HP, tablet, desktop).
2. Repositori digital terstruktur untuk backup konfigurasi perangkat jaringan Terminal A & Terminal B serta berkas topologi Layer 2.
3. Repositori dokumen tata kelola (SOP, Runbook TOS Disaster Recovery, Kebijakan IT) dengan pembatasan hak akses berbasis kategori.
4. Buku Panduan Pengguna (User Manual & SOP Operasional Aplikasi) untuk tim operasional dan teknisi IT BNCT.

E. SUCCESS METRICS (Ukuran Keberhasilan Terukur):
1. Kelengkapan Data: 100% berkas konfigurasi yang terdaftar memiliki catatan perubahan, waktu unggah, dan hash SHA-256 yang terverifikasi.
2. Efektivitas Troubleshooting: Komparasi perbedaan baris konfigurasi switch dapat ditampilkan instan via Diff Viewer (< 5 detik).
3. Efisiensi Pencarian: Waktu temu-kembali berkas konfigurasi dan penelusuran log perubahan < 1 menit menggunakan filter sistem.
4. Keandalan Sistem: 100% lolos pengujian fungsional (unit test & security checks) dan disetujui melalui evaluasi mentor IT BNCT.

F. IMPACT (Manfaat Utama bagi BNCT):
1. Operasional: Mempercepat resolusi gangguan jaringan di Terminal A & B melalui riwayat perubahan yang transparan dan fitur rollback instan.
2. Infrastruktur: Menjamin ketersediaan "Golden Configuration" yang aman dan teruji untuk pemulihan cepat perangkat jaringan kritis.
3. Governance: Mendukung kepatuhan tata kelola IT melalui bukti audit digital (siapa, kapan, dan apa yang diubah) yang siap diaudit setiap saat.
4. Keberlanjutan: Menjaga kesinambungan dokumentasi teknis antar-shift kerja pelabuhan 24/7 dan referensi pekerjaan tim IT di masa depan.
================================================================================
```

---

# BAGIAN IX: HASIL ANALISIS TAMBAHAN UNTUK PERSIAPAN PRESENTASI

### 1. Deskripsi Singkat untuk Pengenalan Lisan
> *"Bapak/Ibu dan Mentor, NetDocVault adalah platform web internal yang dirancang khusus sebagai brankas dokumentasi teknis dan manajemen perubahan (Change Management Vault). Sistem ini mengamankan seluruh berkas konfigurasi perangkat jaringan vital—seperti Core Switch di Terminal A dan B—serta dokumen SOP dan kebijakan IT. Setiap kali ada perubahan konfigurasi di lapangan, sistem mencatat versi baru, mengunci integritasnya dengan SHA-256, menyediakan pembanding baris visual (Diff Viewer), dan mencatat jejak audit digital. Aplikasi ini berjalan 100% lokal di VM intranet pelabuhan tanpa ketergantungan internet."*

### 2. Hubungan Harmonis dengan Snipe-IT
Jika mentor menanyakan: *"Bukankah kita sudah punya Snipe-IT untuk aset?"*
- **Jawaban Tepat:**
  > *"Snipe-IT sangat hebat untuk mengelola **identitas fisik aset**—misalnya di mana switch ditaruh, nomor seri perangkat, vendor, dan kapan tanggal pembelian. Namun, Snipe-IT tidak dirancang untuk menyimpan **riwayat isi konfigurasi teknis** (seperti baris perintah VLAN, routing OSPF, ACL) ataupun membandingkan perbedaan baris kode config saat terjadi insiden. NetDocVault hadir melengkapi Snipe-IT: Snipe-IT mencatat fisiknya, sedangkan NetDocVault mengamankan logika konfigurasi dan dokumen panduan operasionalnya."*

### 3. Simulasi Tanya Jawab (Q&A) dengan Mentor / Penguji

**Q1: Mengapa aplikasi ini tidak memerlukan approval bertingkat yang rumit saat user mengunggah versi baru?**
- **Jawaban:**
  > *"Operasional pelabuhan peti kemas BNCT bergerak 24/7 dengan ritme cepat. Dalam kondisi darurat pemeliharaan jaringan terminal (misal penambahan jalur VLAN crane atau switch bypass), teknisi lapangan membutuhkan pencatatan instan tanpa terhambat birokrasi persetujuan sistem yang lambat. NetDocVault menerapkan prinsip **High-Velocity Operational Tracking**: update langsung aktif ke versi terbaru, namun **catatan perubahan wajib diisi**, hash SHA-256 langsung dikunci, dan log audit otomatis merekam identitas teknisi beserta IP-nya. Keamanan tetap terjamin karena hanya Admin yang berhak melakukan rollback atau menghapus dokumen."*

**Q2: Bagaimana sistem ini membantu pembuatan dokumentasi Topologi L2 Terminal A & Terminal B?**
- **Jawaban:**
  > *"Dokumentasi topologi L2 biasanya dibuat dalam bentuk file Microsoft Visio (`.vsdx`), PDF, atau gambar beresolusi tinggi. Di NetDocVault, berkas topologi ini disimpan dalam kategori terdedikasi. Setiap kali tim IT melakukan re-cabling, penambahan access switch, atau perubahan trunk VLAN di Terminal A atau B, file topologi yang diperbarui diunggah sebagai versi baru dengan catatan perubahan spesifik. Riwayat topologi lama tetap tersimpan utuh sehingga tim IT selalu memiliki acuan historis perkembangan arsitektur jaringan pelabuhan."*

**Q3: Mengapa tidak memakai Git saja untuk konfigurasi jaringan?**
- **Jawaban:**
  > *"Git adalah tool yang sangat baik bagi programmer, namun memiliki *learning curve* yang tinggi bagi teknisi lapangan atau staf non-developer (seperti staf Governance yang mengelola dokumen SOP Word). NetDocVault membungkus keunggulan versioning dan diff viewer dalam antarmuka web modern yang sangat ramah pengguna, mendukung berkas Word (`.docx`), PDF, Visio, serta dapat diakses mudah melalui browser laptop maupun tablet di lapangan tanpa perlu instalasi git client atau baris perintah CLI."*

### 4. Skenario Rekomendasi Demonstrasi Fitur (Live Demo Flow)
Saat presentasi di hadapan mentor, jalankan alur demonstrasi praktis selama 3–5 menit berikut:
1. **Buka Dasbor Utama (`/dokumen/dashboard`):** Perlihatkan tampilan bernuansa warna resmi BNCT, widget total dokumen, status kesehatan dokumen (*Health Gauge* 90 hari), dan grafik aktivitas.
2. **Buka Dokumen Konfigurasi Switch (`SW-BNCT-CORE`):** Tunjukkan bahwa sudah ada riwayat versi 1, 2, dan 3 yang mencatat penambahan OSPF dan VLAN 204 Terminal.
3. **Demokan Fitur Diff Viewer (`/dokumen/.../diff`):** Bandingkan Versi 2 vs Versi 3. Tunjukkan kepada mentor bagaimana sistem menyoroti penambahan baris `vlan 204` dan `network 192.168.204.0` dengan warna hijau yang sangat jelas.
4. **Demokan Audit Log (`/management/riwayat`):** Tunjukkan bahwa aksi pengunggahan dan pembaruan tadi tercatat secara otomatis lengkap dengan waktu UTC, nama teknisi, detail aksi, dan IP address.
5. **Tunjukkan Fleksibilitas Mobile/Tablet:** Perkecil jendela browser untuk mendemonstrasikan bahwa sistem tetap rapi, nyaman digunakan teknisi di lapangan melalui ponsel cerdas/tablet dengan tombol aksi ramah sentuhan (FAB merah).
