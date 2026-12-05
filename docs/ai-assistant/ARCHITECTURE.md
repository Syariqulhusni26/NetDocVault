# ARSITEKTUR TEKNIS & AUDIT TITIK INTEGRASI — ASISTEN AI DOKUMEN (NETDOCVAULT)

Dokumen ini mendetailkan hasil audit kode sumber NetDocVault aktual per **Fase 0**, pemetaan titik integrasi terhadap sistem yang sudah berjalan, serta rancangan teknis implementasi fitur **Asisten AI Dokumen (RAG)** dari Fase 1 hingga Fase 5.

---

## 1. Hasil Audit Kode Eksisting & Titik Integrasi

Berdasarkan inspeksi langsung pada kode sumber (`app.py`, `config.py`, `models.py`, `routes/`, `services/`, `templates/`, `static/`, `migrations/`, `tests/`, dan `seed.py`):

### 1.1 Struktur Entry Point & Struktur Paket (`app.py` vs `app/ai/`)
- **Kondisi Saat Ini:** Entry point aplikasi berupa file `app.py` di root yang mendefinisikan `create_app(config_class=Config)`, sedangkan blueprint dan layanan berada di folder root `routes/`, `services/`, dan `models.py`. Selain itu, `Procfile` saat ini berisi `web: gunicorn app:app`, padahal `app.py` tidak mengekspos variabel global `app` di level modul (hanya di dalam `if __name__ == '__main__':`).
- **Temuan Kritis Python Packaging:** Spesifikasi mewajibkan modul terisolasi berada di `app/ai/` dan skrip evaluasi dapat dipanggil via `python -m app.ai.eval`. Di Python, keberadaan file `app.py` di root akan membayangi (*shadow*) direktori `app/` sehingga `import app.ai` akan gagal (`'app' is not a package`).
- **Rencana Integrasi (Fase 1):**
  - Mengubah `app.py` menjadi paket `app/__init__.py` (tetap mengekspor `create_app` dan menambahkan `app/__main__.py` untuk eksekusi langsung) serta menyediakan `wsgi.py` (mengekspor `app = create_app()` untuk Gunicorn) agar kompatibel 100% dengan `from app import create_app` di `tests/conftest.py`, `seed.py`, serta `Procfile` (`web: gunicorn wsgi:app`), `run.ps1`, `run.bat`, dan `FLASK_APP=wsgi.py`.

### 1.2 Autentikasi, RBAC, & Kontrol Akses Dokumen
- **Kondisi Saat Ini:**
  - `models.py`: `User.has_permission(perm_code)` mendukung `alias_map`, cek `UserPermission` (`allow`/`deny`) terlebih dahulu, lalu `RolePermission`, dengan fallback `True` untuk `role == 'admin'` (kecuali di-*deny* eksplisit).
  - `models.py`: `User.can_access_category(category_id)` memeriksa izin `bypass_category_restrictions` / `role == 'admin'`, lalu aturan pada tabel `category_access` (terbuka secara default bila tabel `category_access` kosong).
  - `services/permissions.py`: `permission_required(perm_code)` mengembalikan **HTTP 404** (*opaque 404*) saat akses ditolak agar tidak membocorkan keberadaan sumber daya.
  - `routes/documents.py`: Filter dokumen yang boleh diakses saat ini masih ditulis inline di `list_documents()` (baris 98–105), serta diperiksa per item di `detail()`, `update_version()`, `download()`, `diff_view()`. **Belum ada** fungsi tunggal `get_accessible_document_ids(user)`.
- **Rencana Integrasi:**
  - Membuat fungsi tunggal **`get_accessible_document_ids(user)`** di `services/permissions.py` (lalu dipakai ulang oleh `routes/documents.py` dan `app/ai/security.py`).
  - Menambahkan 4 kode izin baru ke `permissions`, `alias_map`, `seed.py`, dan `PERMISSION_TRANSLATIONS` (`services/i18n.py`):
    - `ai.gunakan` (akses chat & tanya AI)
    - `ai.lihat_riwayat_sendiri` (melihat riwayat percakapan milik sendiri)
    - `ai.kelola` (Admin: halaman Pengaturan AI, reindex, retry job, toggle `ai_indexable`, retensi)
    - `ai.lihat_semua_riwayat` (Admin: melihat pertanyaan tidak terjawab & audit/hapus riwayat)
  - Menambahkan `clearance_level` pada `users` (`0=publik`, `1=internal`, `2=terbatas`, `3=rahasia`; default `admin=3`, `user=1`) dan `classification` + `ai_indexable` pada `documents`.

### 1.3 Manajemen Versi Dokumen & Siklus Hidup File
- **Kondisi Saat Ini:**
  - `services/versioning.py`: `save_new_version()` dan `rollback_to_version()` menyimpan berkas ke `storage/` dengan nama UUID acak, menghitung `sha256`, memperbarui `document.current_version_id`, dan memanggil `db.session.commit()`.
  - `routes/documents.py`:
    - `upload()` -> `save_new_version()`
    - `update_version()` -> `save_new_version()`
    - `rollback()` -> `rollback_to_version()`
    - `delete()` -> `doc.is_deleted = True` + `db.session.commit()`
    - **Temuan:** Saat ini belum ada route/UI untuk *restore* dokumen yang sudah di-soft-delete, serta belum ada route penampil inline PDF (hanya `download()` dengan `as_attachment=True`).
  - `config.py`: `ALLOWED_EXTENSIONS` mencakup `{'pdf', 'docx', 'xlsx', 'txt', 'cfg', 'conf', 'yaml', 'yml', 'json', 'log', 'ini', 'vsdx', 'png', 'jpg'}` dengan batas `MAX_CONTENT_LENGTH = 25 MB`.
- **Rencana Integrasi:**
  - Setiap titik perubahan (`upload`, `update_version`, `rollback`, perubahan `ai_indexable`/`classification`, dan reindex manual Admin) akan memanggil hook aman (`enqueue_ingestion_job_safe(...)`) yang **tidak pernah melempar exception** ke alur utama upload jika `AI_ENABLED=false` atau worker sedang mati.
  - Pada `delete()` (soft delete), chunk terkait langsung ditandai `is_active = false` di SQL dan Qdrant.
  - Menambahkan route terotorisasi untuk melihat PDF/render PDF secara inline (`/dokumen/<public_id>/view/<version_public_id>`) guna mendukung tautan sitasi `#page=N` pada Fase 4.

### 1.4 Audit Log & Analitik
- **Kondisi Saat Ini:**
  - `models.py`: Tabel `audit_logs` (`user_id`, `action`, `document_id`, `version_id`, `detail`, `ip_address`, `created_at`) dengan properti `action_label`.
  - `services/audit.py`: Fungsi `log_action()`, `get_filtered_logs()`, `export_logs_csv()`.
  - `templates/admin/audit_log.html`: Dropdown filter aksi (`<select name="action">`) berisi daftar opsi statis.
  - `routes/api.py` (`/api/notifications`): Memfilter `AuditLog.action.in_(['upload', 'update', 'rollback'])`, sehingga penambahan aksi `ai.*` tidak akan mengotori lonceng notifikasi dokumen.
- **Rencana Integrasi:**
  - Menambahkan aksi `ai.query`, `ai.refused`, `ai.error`, `ai.feedback`, `ai.reindex`, `ai.settings_changed` ke `AuditLog.action_label`, `ACTION_TRANSLATIONS` (`services/i18n.py`), dan dropdown filter `templates/admin/audit_log.html`.
  - Log audit AI mencatat metadata (`request_id`, `conversation_public_id`, daftar ID dokumen yang dikutip, status) **tanpa menyimpan isi konteks dokumen atau rahasia**. Penyimpanan teks pertanyaan mengikuti retensi `AI_QUERY_LOG_RETENTION_DAYS` (default `90` hari) dan dapat dinonaktifkan oleh Admin.

### 1.5 Internasionalisasi (i18n ID/EN)
- **Kondisi Saat Ini:**
  - Menggunakan `Flask-Babel 4.0.0`, `babel.cfg`, `translations/{id,en}/LC_MESSAGES/messages.po`, `i18n.sh` / `i18n.bat`, dan `tools/populate_catalogs.py`.
  - `services/i18n.py`: `select_locale()` memilih bahasa sesuai prioritas `users.language` -> cookie `netdocvault_lang` -> `Accept-Language` -> `'id'`. Menyediakan `get_js_translations()` untuk teks JS di frontend via `<script type="application/json" id="i18n-data">`.
- **Rencana Integrasi:**
  - Seluruh label template baru, pesan error, penolakan baku, status indeks, dan JS strings (`get_js_translations()`) dibungkus gettext (`_()`) dan ditambahkan ke glosarium `docs/i18n-glossary.md` serta katalog `.po`/`.mo`.

### 1.6 Desain UI, Keamanan HTTP (CSP, CSRF, Rate Limit)
- **Kondisi Saat Ini:**
  - `templates/base.html`: Menggunakan *Capsule Sidebar*, sticky `.app-bar`, macro `page_header` di `templates/_macros.html`, CSS variables BNCT (`--primary: #0A1A8C`, `--accent: #E8283C`, `--ink: #0B1340`), dark mode `[data-theme="dark"]`, aset lokal 100% (`static/fonts/`, `static/icons/`, `static/vendor/chart.min.js`).
  - `app.py` CSP: `"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self';"`
  - `CSRFProtect` aktif secara global; JS mengambil token dari `<meta name="csrf-token">`.
  - `Flask-Limiter` aktif dengan default `'200 per hour; 20 per minute'` berdasarkan IP.
- **Rencana Integrasi:**
  - Menambahkan menu **"Asisten AI"** di sidebar `base.html` bagi pemilik `ai.gunakan` dan menu **"Pengaturan AI"** di bagian `PENGATURAN` untuk pemilik `ai.kelola` (saat `AI_ENABLED=false`, halaman menampilkan pesan ramah *"Asisten AI sedang tidak tersedia"* tanpa membuat halaman lain error).
  - Rate limit khusus endpoint query AI (`@limiter.limit("20 per minute", key_func=lambda: f"user:{current_user.id}")`) agar kuota dihitung per pengguna, bukan per IP kantor bersama.
  - CSP **tidak dilonggarkan**: SSE/fetch ke `/ai/...` memakai origin `'self'`, markdown answer dirender oleh parser whitelist aman tanpa HTML mentah maupun gambar/tautan eksternal, dan penampil PDF menggunakan `<iframe>`/`<embed>` origin `'self'` (atau tab baru di perangkat mobile).

---

## 2. Rancangan Struktur Paket `app/ai/`

```text
app/
├── __init__.py                 # create_app(), register blueprints termasuk ai_bp
├── __main__.py                 # Entry point `python -m app`
└── ai/
    ├── __init__.py
    ├── config.py               # Konfigurasi AI (env vars, defaults, pattern masking)
    ├── routes.py               # Blueprint `ai` (UI chat, API query/SSE, feedback, admin AI)
    ├── security.py             # get_ai_accessible_document_ids(), RBAC & clearance check, secret masking
    ├── providers/
    │   ├── __init__.py
    │   ├── base.py             # Abstraksi LLMProvider, EmbeddingProvider, RerankerProvider
    │   ├── ollama.py           # OllamaProvider (default on-premise, no telemetry, retry/timeout)
    │   ├── reranker.py         # Local/Ollama/HTTP Reranker opsional
    │   └── openai_compat.py    # Cloud provider opsional (default disabled, block Terbatas/Rahasia)
    ├── ingestion/
    │   ├── __init__.py
    │   ├── parsers.py          # PyMuPDF, pdfplumber, LibreOffice, python-docx, openpyxl, Tesseract, VSDX
    │   ├── chunker.py          # Structure-aware chunker (350-500 tok, 50 tok overlap intra-bab)
    │   ├── indexer.py          # Hash caching, Qdrant upsert, FTS5 sync, atomic swap SQL+Qdrant
    │   └── worker.py           # Worker loop standalone, BEGIN IMMEDIATE lock, stale lock cleaner, retry
    ├── retrieval/
    │   ├── __init__.py
    │   ├── qdrant_store.py     # Qdrant client wrapper (telemetry off, pre-filter payload)
    │   ├── fts5_store.py       # SQLite FTS5 query helper (sanitized query, join allowed_ids)
    │   └── hybrid.py           # Dense + FTS5 + RRF + optional rerank + SQL re-verification
    ├── generation/
    │   ├── __init__.py
    │   ├── rewriter.py         # Follow-up question rewriter (maks 4 giliran terakhir)
    │   ├── prompts.py          # System prompt ketat anti-injection & penanda [n]
    │   ├── validator.py        # Cek NO_ANSWER, filter [n], regenerasi 1x, grounding IP/VLAN/CLI
    │   └── pipeline.py         # Orchestrator query end-to-end + gerbang relevansi deterministik
    ├── citations/
    │   ├── __init__.py
    │   └── builder.py          # Pembangun sitasi server-side + snapshot komparasi versi aktif
    └── eval/
        ├── __init__.py
        ├── __main__.py         # `python -m app.ai.eval`
        ├── dataset.json        # >= 40 pertanyaan emas terhadap tests/fixtures/
        └── benchmark.py        # Benchmark latensi embed, retrieval, generasi
```

---

## 3. Rancangan Skema Database & FTS5

### 3.1 Perubahan Tabel Eksisting (Alembic Migration)
- `documents`:
  - `classification`: `VARCHAR(20) NOT NULL DEFAULT 'internal'` (`publik`, `internal`, `terbatas`, `rahasia`)
  - `ai_indexable`: `BOOLEAN NOT NULL DEFAULT 1`
- `document_versions`:
  - `render_pdf_path`: `VARCHAR(255) NULL`
  - `page_count`: `INTEGER NULL`
  - `extract_status`: `VARCHAR(30) NULL` (`pending`, `ok`, `no_text`, `failed`, `skipped`)
- `users`:
  - `clearance_level`: `INTEGER NOT NULL DEFAULT 1` (`0=publik`, `1=internal`, `2=terbatas`, `3=rahasia`)

### 3.2 Tabel Baru
1. **`doc_chunks`**:
   - `id` (PK), `public_id` (`VARCHAR(36)` unique), `document_id` (FK), `version_id` (FK), `chunk_index` (`INTEGER`)
   - `text` (`TEXT` — bersih & tersamar), `text_hash` (`VARCHAR(64)` indeks)
   - `location_type` (`VARCHAR(20)` — `page` / `line_range` / `sheet` / `visio_page`)
   - `page_start`, `page_end`, `line_start`, `line_end` (`INTEGER NULL`), `sheet_name` (`VARCHAR(120) NULL`)
   - `section_path` (`VARCHAR(512)`), `heading` (`VARCHAR(255)`), `is_ocr` (`BOOLEAN`), `token_count` (`INTEGER`)
   - `is_active` (`BOOLEAN` default `false`), `embedding_model` (`VARCHAR(100)`), `pipeline_version` (`VARCHAR(32)`), `created_at` (`DATETIME`)
   - Indeks komposit: `ix_doc_chunks_doc_ver_active (document_id, version_id, is_active)`
2. **`doc_chunks_fts` (Virtual Table FTS5 di SQLite 3.50.4 — Terverifikasi):**
   ```sql
   CREATE VIRTUAL TABLE IF NOT EXISTS doc_chunks_fts USING fts5(
       text,
       heading,
       section_path,
       content='doc_chunks',
       content_rowid='id',
       tokenize='unicode61 tokenchars ''._-:/'''
   );
   ```
   *(Menjaga keutuhan IP `192.168.204.1`, CIDR `/24`, interface `Gi0/1`, dan perintah CLI).*
3. **`ingestion_jobs`**:
   - `id`, `document_id`, `version_id`, `status` (`queued`/`processing`/`indexed`/`failed`/`skipped`/`no_text`), `attempts`, `error_code`, `error_message`, `pipeline_version`, `locked_by`, `locked_at`, `created_at`, `started_at`, `finished_at`.
   - `UNIQUE (version_id, pipeline_version)`.
4. **`ai_conversations`**: `id`, `public_id` (UUID), `user_id` (FK), `title`, `created_at`, `updated_at`.
5. **`ai_messages`**: `id`, `public_id`, `conversation_id` (FK), `role` (`user`/`assistant`), `content`, `status` (`answered`/`refused`/`error`), `language`, `model`, `latency_ms`, `request_id`, `created_at`.
6. **`ai_message_citations`**: `id`, `message_id` (FK), `chunk_id` (FK nullable on delete set null), `document_id` (FK), `version_id` (FK), `doc_title_snapshot`, `version_number_snapshot`, `location_label_snapshot`, `section_path_snapshot`, `rank`, `score`.
7. **`ai_feedback`**: `id`, `message_id` (FK), `user_id` (FK), `rating` (`up`/`down`), `reason`, `comment`, `created_at`.
8. **`ai_settings`**: `key` (PK), `value` (TEXT/JSON), `updated_by` (FK), `updated_at`.

### 3.3 Konkurensi SQLite & Jalur Migrasi PostgreSQL
- Pada setiap koneksi engine SQLite, dijalankan pragma:
  - `PRAGMA journal_mode=WAL;`
  - `PRAGMA busy_timeout=5000;`
  - `PRAGMA foreign_keys=ON;`
- Transaksi worker dan web dibuat singkat (proses parsing, OCR, LibreOffice, dan pemanggilan embedding Ollama dilakukan **di luar transaksi DB**; transaksi DB hanya untuk *claim job* atomik `BEGIN IMMEDIATE` dan *atomic swap* chunk).
- **Jalur Migrasi PostgreSQL:** Apabila jumlah pengguna konkuren atau volume chunk melampaui kapasitas tulis SQLite, `DATABASE_URL` diarahkan ke PostgreSQL (`config.py` sudah menormalisasi `postgres://` -> `postgresql://`), sementara FTS5 di abstraksi `fts5_store.py` dapat dialihkan ke `PostgreSQL tsvector/GIN` + `FOR UPDATE SKIP LOCKED` untuk `ingestion_jobs` tanpa mengubah pipeline retrieval maupun UI.

---

## 4. Keamanan Berlapis & Guardrail RAG

1. **RBAC + Clearance Dua Tahap:**
   - Tahap 1 (Pre-filter): `allowed_ids = get_ai_accessible_document_ids(user, scope_category_id, scope_document_id)` menggabungkan `is_deleted=False`, `can_access_category`, `ai_indexable=True`, dan `classification <= user.clearance_level`. Nilai `allowed_ids` dikirim sebagai filter Qdrant `FieldCondition(key="document_id", match=MatchAny(any=allowed_ids))` dan klausa `WHERE document_id IN (...)` pada FTS5.
   - Tahap 2 (Post-retrieval SQL Re-check): Sebelum chunk masuk ke prompt LLM, SQL melakukan `JOIN` ke `documents` dan `document_versions` memverifikasi bahwa `chunk.is_active == True`, `chunk.version_id == document.current_version_id`, `document.is_deleted == False`, `document.ai_indexable == True`, dan `document.id in allowed_ids`.
2. **Gerbang Penolakan Deterministik:**
   - Jika `allowed_ids` kosong atau skor retrieval RRF/reranker tertinggi berada di bawah ambang konfigurasi (`AI_RELEVANCE_THRESHOLD`), pipeline langsung mengembalikan pesan penolakan baku **tanpa memanggil LLM**.
3. **Anti Prompt Injection & XSS:**
   - Konteks dibungkus delimiter `<CONTEXT_CHUNK id="1"> ... </CONTEXT_CHUNK>` dengan instruksi sistem eksplisit bahwa isi konteks adalah **data tidak tepercaya**.
   - Jawaban LLM di-render di frontend menggunakan parser markdown whitelist ketat (hanya teks, bold, italic, list, code/pre, tabel sederhana, tautan internal `/dokumen/...`) dan seluruh karakter HTML mentah di-escape terlebih dahulu.
4. **Grounding Verification (IP, CIDR, VLAN, CLI):**
   - Ekstraktor regex memeriksa angka teknis kritis (alamat IPv4, CIDR, nomor VLAN `vlan \d+`, dan blok perintah kode) pada jawaban LLM terhadap gabungan teks chunk yang dikutip `[n]`. Jika ditemukan nilai yang tidak ada pada sumber, dilakukan regenerasi satu kali dengan peringatan; jika masih tidak cocok, UI menambahkan banner peringatan *"Sebagian nilai teknis tidak dapat diverifikasi secara otomatis, harap periksa dokumen sumber."*

---

## 5. Rencana Deployment Docker / Portainer

- Layanan dipisahkan lewat `profiles: ["ai"]` di `docker-compose.yml`:
  - `web` (selalu aktif)
  - `worker` (profil `ai`, membawa LibreOffice headless & Tesseract `ind+eng`)
  - `qdrant` (profil `ai`, volume `qdrant_storage`, `QDRANT__TELEMETRY_DISABLED=true`, tanpa expose port ke host)
  - `ollama` (profil `ai`, volume `ollama_models`, tanpa expose port ke host)
  - `ollama-init` (profil `ai`, menarik model sekali saat startup awal)
- Untuk lingkungan air-gapped tanpa internet di server BNCT, `RUNBOOK.md` (Fase 5) akan mendokumentasikan cara mengekspor/mengimpor volume/blob model Ollama (`ollama pull` di mesin staging -> salin direktori models atau `docker save`/`load` image).
