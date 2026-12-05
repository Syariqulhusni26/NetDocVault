# Glosarium Terminologi Dwibahasa (i18n Glossary) — NetDocVault (BNCT)

Dokumen ini menjadi acuan baku penerjemahan istilah teknis, navigasi, dan operasional antara **Bahasa Indonesia (ID)** dan **Bahasa Inggris (EN)** di lingkungan PT Belawan New Container Terminal (BNCT).

---

## 1. Navigasi & Modul Inti

| Bahasa Indonesia (ID) | Bahasa Inggris (EN) | Catatan / Konteks Penggunaan |
|---|---|---|
| Dashboard | Dashboard | Dasbor ringkasan aktivitas sistem |
| Dokumen | Documents | Modul daftar dan berkas arsip |
| Daftar Dokumen | Document List | Halaman katalog dokumen |
| Upload Dokumen | Upload Document | Tombol aksi & form unggah dokumen baru |
| Update Versi | Update Version | Tombol aksi pembaruan iterasi dokumen |
| Riwayat Versi | Version History | Rekap seluruh versi dokumen (v1, v2, dst.) |
| Bandingkan Versi (Diff) | Compare Versions (Diff) | Alat pembanding baris konfigurasi / naskah |
| Rollback Versi | Rollback Version | Pemulihan versi terdahulu menjadi versi aktif |
| Riwayat Aktivitas (Audit Log) | Activity Log (Audit Log) | Catatan jejak audit sistem |
| Hak Akses | Access Control | Modul matriks izin per peran & user |
| Manajemen Pengguna | User Management | Pengelolaan akun pengguna |
| Manajemen Kategori | Category Management | Pengelolaan kategori dokumen |
| Profil Pengguna | User Profile | Halaman setelan akun & avatar |
| Keluar / Logout | Sign Out / Logout | Tindakan keluar dari sesi vault |
| Masuk / Login | Sign In / Login | Halaman otentikasi pengguna |

---

## 2. Kategori Dokumen Jaringan & Keamanan

| Bahasa Indonesia (ID) | Bahasa Inggris (EN) | Catatan |
|---|---|---|
| Kebijakan (Policy) | Policy | Aturan & regulasi IT internal |
| Prosedur Operasional (SOP) | SOP (Standard Operating Procedure) | Tata cara operasional baku |
| Runbook | Runbook | Panduan penanganan insiden & maintenance |
| Konfigurasi Jaringan | Network Configuration | File backup switch, router, firewall, AP |
| Lainnya | Other | Kategori dokumen umum |

---

## 3. Tindakan & Jejak Audit (Audit Log Action Codes)

| Kode Aksi (Database) | Label Indonesia (ID) | Label Inggris (EN) |
|---|---|---|
| `login` | Login | Sign In |
| `logout` | Logout | Sign Out |
| `upload` | Upload Dokumen | Document Upload |
| `update` | Update Versi | Version Update |
| `download` | Unduh Dokumen | Document Download |
| `delete` | Hapus Dokumen | Document Deletion |
| `rollback` | Rollback Versi | Version Rollback |
| `user_change` | Perubahan Pengguna | User Modification |
| `password_change` | Ganti Kata Sandi | Password Change |
| `permission_change` | Perubahan Hak Akses | Permission Change |
| `category_change` | Perubahan Kategori | Category Modification |

---

## 4. Status, Metrik & Label Antarmuka

| Bahasa Indonesia (ID) | Bahasa Inggris (EN) |
|---|---|
| Total Dokumen | Total Documents |
| Total Versi | Total Versions |
| Update 7 Hari Terakhir | Updates (Last 7 Days) |
| Kesehatan Dokumen | Document Freshness |
| Diperbarui < 90 hari | Updated < 90 days ago |
| Kontributor Teratas | Top Contributors |
| Aktivitas Pembaruan | Update Activity |
| Matriks Aktivitas Mingguan | Weekly Activity Matrix |
| Catatan Perubahan | Change Note |
| Wajib diisi | Required |
| Terkini | Current / Latest |
| Ukuran Berkas | File Size |
| Checksum SHA-256 | SHA-256 Checksum |
| Simpan Perubahan | Save Changes |
| Batal | Cancel |
| Hapus | Delete |
| Konfirmasi | Confirmation |
| Bahasa diubah ke Indonesia | Language changed to Indonesian |
| Bahasa diubah ke Inggris | Language changed to English |

---

## 5. Asisten AI Dokumen (RAG)

| Bahasa Indonesia (ID) | Bahasa Inggris (EN) | Catatan / Konteks |
|---|---|---|
| Asisten AI | AI Assistant | Item navigasi utama |
| Asisten AI Dokumen | AI Document Assistant | Judul halaman chat |
| Pengaturan AI | AI Settings | Navigasi & halaman admin AI |
| Status & Pengaturan AI | AI Status & Settings | Judul header administrasi AI |
| Percakapan Baru | New Conversation | Tombol reset/percakapan baru |
| Riwayat Percakapan | Conversation History | Daftar sesi percakapan pengguna |
| Asisten AI sedang tidak tersedia | AI Assistant is currently unavailable | Status fail-closed saat AI nonaktif atau layanan down |
| Bersumber dari dokumen | Sourced from documents | Badge jawaban yang tervalidasi dari dokumen aktif |
| Tidak ditemukan di dokumen | Not found in documents | Badge penolakan deterministik |
| Buka dokumen | Open document | Aksi kartu sitasi untuk membuka viewer/detail |
| Salin sitasi | Copy citation | Aksi menyalin teks sitasi ke clipboard |
| Versi saat itu: vX, sekarang vY | Version then: vX, now vY | Penanda snapshot sitasi jika dokumen telah diperbarui |
| Halaman mengacu PDF hasil konversi | Pages refer to converted PDF | Keterangan halaman turunan LibreOffice untuk DOCX/XLSX |
| Pertanyaan yang Tidak Terjawab | Unanswered Questions | Daftar pertanyaan yang ditolak pada panel Admin AI |
| Bersihkan Riwayat Kedaluwarsa | Purge Expired History | Tombol pembersihan riwayat sesuai kebijakan retensi |
| Klasifikasi Dokumen | Document Classification | `Publik`, `Internal`, `Terbatas`, `Rahasia` |
| Izinkan Pengindeksan AI | Allow AI Indexing | Flag `ai_indexable` per dokumen |
| Reindex Dokumen Ini | Reindex This Document | Memicu antrean ulang `ingestion_jobs` |

