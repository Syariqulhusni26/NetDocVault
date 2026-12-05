# ASUMSI RANCANGAN & PERTANYAAN KLARIFIKASI (FASE 0)
**Proyek:** Penambahan Fitur Asisten AI Dokumen (RAG) pada NetDocVault — PT Belawan New Container Terminal (BNCT)

---

## A. Daftar Asumsi Teknis (Dapat Diubah Jika Ada Masukan Mentor / Admin)

1. **Refaktor `app.py` Menjadi Paket `app/`:**
   - Saat ini kode root memiliki file `app.py`, sementara spesifikasi meminta modul terisolasi di `app/ai/` dan pemanggilan `python -m app.ai.eval`.
   - Diasumsikan di **Fase 1** diperbolehkan mengubah `app.py` menjadi paket `app/__init__.py` + `app/__main__.py` + `wsgi.py` (dan memperbarui `Procfile`, `run.ps1`, `run.bat`, `.env.example`), sehingga `from app import create_app` tetap kompatibel 100% dengan seluruh test dan skrip yang ada sekaligus memungkinkan `import app.ai`.

2. **Pemetaan Default `classification` dan `clearance_level`:**
   - Seluruh dokumen yang sudah ada di `netdocvault.db` sebelum migrasi otomatis mendapat `classification = 'internal'` dan `ai_indexable = true`.
   - Pengguna eksisting dan pengguna baru dengan peran `admin` otomatis mendapat `clearance_level = 3` (dapat mengakses hingga `rahasia`), sedangkan peran `user` mendapat `clearance_level = 1` (dapat mengakses `publik` dan `internal`). Admin dapat menaikkan/menurunkan `clearance_level` tiap pengguna lewat halaman manajemen pengguna/hak akses.
   - Dokumen yang diubah ke klasifikasi `rahasia` otomatis diset `ai_indexable = false` secara default (tetap bisa di-override eksplisit oleh Admin jika memang diinginkan, namun tetap diblokir jika penyedia cloud aktif).

3. **Pemetaan Permission Baru pada Matriks RBAC:**
   - `ai.gunakan` dan `ai.lihat_riwayat_sendiri`: diberikan default `enabled = true` pada peran `admin` dan `user` (namun fitur baru muncul bila `AI_ENABLED=true`, atau menampilkan status nonaktif yang ramah).
   - `ai.kelola` dan `ai.lihat_semua_riwayat`: diberikan **hanya** kepada peran `admin` secara default, dengan proteksi anti-lockout serupa `manage_permissions`.

4. **Strategi Backup Volume Qdrant (`backup.sh` / `backup.ps1`):**
   - Sumber kebenaran teks, metadata, dan file asli tetap berada di SQLite (`netdocvault.db`) dan direktori `storage/`.
   - Skrip `backup.sh` dan `backup.ps1` akan diperbarui untuk mendukung pembuatan *snapshot* Qdrant (jika container/layanan Qdrant aktif) atau cadangan direktori data, **namun** dalam skenario pemulihan bencana (*disaster recovery*), seluruh indeks Qdrant juga dapat direkonstruksi 100% dari `netdocvault.db` + `storage/` melalui tombol *Reindex All* oleh Admin.

5. **Kebijakan Restore Dokumen Soft-Delete:**
   - Hasil audit menunjukkan `routes/documents.py` saat ini baru memiliki `delete` (`is_deleted = True`) dan belum memiliki fitur UI *Restore*. Hook sinkronisasi untuk *restore* akan disediakan di lapisan service (`services/versioning.py` / `app/ai/ingestion/`) agar siap dipakai jika endpoint *restore* ditambahkan.

6. **Penggunaan Model Lokal Default & Keterbatasan Hardware Uji:**
   - Lingkungan pengembangan Windows lokal saat ini mungkin belum menjalankan daemon Docker/Ollama/Qdrant secara aktif. Oleh karena itu, pada Fase 1–3 unit & integrasi test akan menguji logika nyata parser, chunker, FTS5, RBAC, sitasi, validasi grounding, serta adapter provider dengan test HTTP server lokal / stub terkontrol di suite `tests/`, sementara benchmark end-to-end dengan Ollama + Qdrant dijalankan via Docker profil `ai`.
   - Default model embedding adalah `bge-m3` dan model LLM default adalah `qwen2.5:7b-instruct` (atau varian kuantisasi Q4 tersedia pada registry Ollama saat Fase 1/5). Jika server BNCT hanya memiliki CPU dengan RAM <= 8 GB, model LLM dapat diturunkan lewat env `AI_LLM_MODEL` (misal ke kelas 3B) tanpa mengubah kode.

7. **Penamaan Blueprint & Prefix URL:**
   - Blueprint `ai` didaftarkan dengan `url_prefix='/ai'` untuk halaman chat & endpoint interaksi chat, serta endpoint manajemen AI di bawah prefix Admin (`/management/ai`) atau terlindungi `@permission_required('ai.kelola')` dengan respons *opaque 404* bila diakses oleh pengguna tanpa izin.

8. **File Hasil Konversi PDF Sementara (`render_pdf_path`):**
   - Berkas PDF turunan hasil konversi LibreOffice untuk `.docx` dan `.xlsx` disimpan di subdirektori terisolasi di dalam `storage/rendered/` (tetap terlindungi oleh `.gitignore` dan ikut ter-backup bersama `storage/`), serta hanya dapat diakses melalui route view terotorisasi.

---

## B. Daftar Pertanyaan / Blocker untuk Konfirmasi Sebelum Melanjutkan

Tidak ada *blocker* teknis yang menghalangi dimulainya **Fase 1**, namun terdapat **3 pertanyaan singkat** untuk memastikan kesesuaian dengan infrastruktur server VMware / Portainer BNCT:

1. **Spesifikasi VM Server Portainer BNCT:** Berapa jumlah **vCPU, total RAM**, dan apakah tersedia **GPU NVIDIA** pada server VMware tempat NetDocVault di-deploy? *(Informasi ini menentukan apakah profil default `docker-compose` di BNCT cukup memakai CPU-only 7B, butuh model lebih ringan, atau langsung memakai `docker-compose.gpu.yml`).*
2. **Koneksi Internet saat Initial Setup di Server BNCT:** Apakah VM Portainer BNCT memiliki akses internet sementara untuk menarik (*pull*) image Docker + model Ollama (`bge-m3`, `qwen2.5:7b-instruct`), atau sepenuhnya *air-gapped* sehingga perlu paket bundle offline dari mesin staging?
3. **Konfirmasi Refaktor Paket `app/`:** Apakah disetujui pada Fase 1 kita mengubah `app.py` menjadi paket `app/__init__.py` + `wsgi.py` agar `app/ai/` dan perintah `python -m app.ai.eval` sesuai standar Python tanpa konflik nama modul?
