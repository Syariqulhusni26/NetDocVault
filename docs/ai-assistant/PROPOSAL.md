# PROPOSAL PENAMBAHAN FITUR "ASISTEN AI DOKUMEN" (RAG) PADA NETDOCVAULT
**PT Belawan New Container Terminal (BNCT) — Divisi Information Technology**

**Versi Dokumen:** 1.0 (Fase 0 — Audit & Perancangan Arsitektur)  
**Tanggal:** 4 Desember 2026  
**Target Lingkungan:** Docker / Portainer pada Server Virtualisasi (VMware) — On-Premise BNCT  

---

## 1. Ringkasan Eksekutif

- **Tujuan Bisnis & Operasional:** Menambahkan fitur **Asisten AI Dokumen** berbasis *Retrieval-Augmented Generation* (RAG) ke dalam NetDocVault agar staf IT dan *shift engineer* BNCT dapat mengajukan pertanyaan dalam bahasa alami (Bahasa Indonesia maupun Bahasa Inggris) mengenai isi dokumen *Policy*, *SOP*, *Runbook*, serta konfigurasi perangkat jaringan, dan memperoleh jawaban ringkas beserta **sitasi presisi** (Nama Dokumen, Versi Aktif, Nomor Halaman/Baris/Sheet, dan Judul Bab/Subbab).
- **Manfaat Operasional Langsung:**
  - Mempercepat pencarian prosedur darurat (*TOS Disaster Recovery Runbook*, *failover core switch*, VLAN/routing Terminal A & B) saat insiden 24/7 tanpa harus membuka dan membaca puluhan berkas PDF/DOCX/CFG secara manual.
  - Memastikan staf selalu merujuk pada **versi dokumen aktif terbaru**, bukan salinan lama.
  - Membantu identifikasi celah dokumentasi melalui daftar *"Pertanyaan yang Tidak Terjawab"* pada halaman Admin.
- **Jaminan Keamanan Data & Kedaulatan Informasi:**
  - **100% On-Premise (Local-First):** Seluruh proses *embedding*, pencarian vektor, dan inferensi LLM berjalan di jaringan internal Docker BNCT melalui **Ollama** dan **Qdrant** tanpa koneksi internet keluar dan tanpa telemetri. Penyedia cloud (OpenAI-compatible) bersifat opsional dan **nonaktif secara bawaan**, serta memblokir total pengiriman dokumen berklasifikasi `terbatas` dan `rahasia`.
  - **Enforce RBAC Berlapis (Zero Leak):** Menggunakan satu sumber kebenaran `get_accessible_document_ids(user)` yang sama dengan halaman dokumen, ditambah filter klasifikasi dokumen (`publik`, `internal`, `terbatas`, `rahasia`) terhadap `clearance_level` pengguna. Filter diterapkan **sebelum retrieval** dan **diverifikasi ulang di SQL** sebelum teks masuk ke LLM.
  - **Penyamaran Rahasia Otomatis:** Baris berisi pola `password`, `secret`, `community`, `key`, `token`, `hash`, atau `pre-shared key` disamarkan menjadi `[DISEMBUNYIKAN]` sebelum disimpan ke indeks chunk maupun dikirim ke LLM.
- **Kesiapan Implementasi & Stabilitas:**
  - Dilindungi *feature flag* `AI_ENABLED=false` (bawaan nonaktif) dan profil Docker terpisah (`--profile ai`). Seluruh fitur inti NetDocVault (upload, versi, diff, rollback, audit log, RBAC, i18n, UI responsif) **tetap berjalan normal 100%** meskipun layanan AI belum diaktifkan atau sedang mengalami gangguan.
  - Implementasi dilakukan bertahap dalam **5 Fase terverifikasi** dengan pengujian otomatis (unit, integrasi, keamanan RBAC/prompt-injection, evaluasi emas >= 40 pertanyaan, dan uji UI Playwright).

---

## 2. Arsitektur dan Alur Data End-to-End

Arsitektur dibagi menjadi dua jalur utama yang terisolasi: **Jalur Ingestion Asinkron** (memproses berkas menjadi indeks vektor & teks penuh) dan **Jalur Query Sinkron** (menjawab pertanyaan dengan verifikasi RBAC dan sitasi server-side).

```mermaid
flowchart TD
    subgraph IngestionFlow["Jalur 1: Ingestion & Sinkronisasi Versi (Asinkron via Worker)"]
        A["Trigger: Upload / Update Versi / Rollback / Reindex"] --> B["Antrean Job SQLite: ingestion_jobs (Idempoten)"]
        B --> C["Worker Mengambil Job Atomik (BEGIN IMMEDIATE)"]
        C --> D["Ekstraksi Format: PyMuPDF, pdfplumber, LibreOffice, python-docx, openpyxl, Tesseract OCR, VSDX"]
        D --> E["Deteksi Struktur Bab & Chunking Sadar Struktur (350-500 token)"]
        E --> F["Penyamaran Rahasia ([DISEMBUNYIKAN])"]
        F --> G["Embedding Lokal (Ollama bge-m3) + Cache text_hash"]
        G --> H["Tulis ke SQLite (doc_chunks + FTS5) & Qdrant (is_active=false)"]
        H --> I["Pertukaran Atomik SQL & Qdrant: Aktifkan Versi Baru, Nonaktifkan Versi Lama"]
    end

    subgraph QueryFlow["Jalur 2: Query & Generasi Jawaban (Sinkron via Web)"]
        Q1["Pertanyaan Staf IT (ID / EN)"] --> Q2["Validasi Auth, Permission ai.gunakan, Rate Limit, CSRF"]
        Q2 --> Q3["Rewrite Pertanyaan Lanjutan (maks 4 giliran) + Deteksi Bahasa"]
        Q3 --> Q4["Hitung allowed_ids = get_accessible_document_ids + Clearance + Scope"]
        Q4 -->|"allowed_ids kosong"| R1["Penolakan Baku Tanpa LLM"]
        Q4 -->|"allowed_ids tersedia"| Q5["Hybrid Retrieval: Qdrant Top-K + SQLite FTS5 Top-K"]
        Q5 --> Q6["Reciprocal Rank Fusion (RRF) + Opsional Reranker (bge-reranker-v2-m3)"]
        Q6 --> Q7["Verifikasi Ulang SQL: chunk.is_active & current_version_id & RBAC"]
        Q7 --> Q8{"Gerbang Relevansi: Skor >= Ambang?"}
        Q8 -->|"Tidak"| R1
        Q8 -->|"Ya"| Q9["Prompt Ketat ke LLM Lokal (Ollama) dengan Pembatas Konteks & Penanda [n]"]
        Q9 --> Q10["Validasi Pasca-Generasi: NO_ANSWER, Penanda [n], Grounding IP/VLAN/CLI"]
        Q10 --> Q11["Pembangunan Sitasi Server-Side + Snapshot ai_message_citations + Audit Log"]
    end
```

### Prinsip Sinkronisasi Versi
1. **Hanya Versi Aktif:** Saat versi baru (`v(n+1)`) diunggah atau di-*rollback*, worker menuliskan chunk versi baru dengan `is_active = false`. Hanya setelah seluruh chunk dan embedding berhasil tersimpan, transaksi SQL tunggal mengaktifkan chunk versi baru dan menonaktifkan versi lama.
2. **Soft Delete & Pengecualian:** Ketika dokumen dihapus (`is_deleted = true`) atau `ai_indexable` dimatikan, chunk langsung dinonaktifkan dan difilter di Qdrant tanpa perlu proses *re-embedding*.
3. **Perubahan RBAC Real-Time:** Perubahan izin peran, *user override*, pembatasan kategori, atau `clearance_level` **tidak memerlukan reindex** karena seluruh izin dihitung dinamis saat query.

---

## 3. Tech Stack: Prototipe vs Rekomendasi Produksi

### A. Perbandingan Stack Teknis

| Komponen | Stack Prototipe (CPU-Only / VM Awal) | Rekomendasi Produksi (Server BNCT dengan GPU) | Catatan |
|---|---|---|---|
| **Backend & Antrean** | Flask 3.1.1 + Gunicorn + SQLite (WAL, `busy_timeout=5000`) + Worker Python | Flask + Gunicorn + PostgreSQL (jika konkurensi tulis tinggi) + Worker Python | Tanpa Redis; antrean menggunakan `BEGIN IMMEDIATE` di DB |
| **Parser Dokumen** | PyMuPDF, `pdfplumber`, `python-docx`, `openpyxl`, LibreOffice headless, Tesseract OCR (`ind+eng`), `zipfile` (VSDX) | Sama, dengan worker terpisah berkontainer khusus agar image web tetap ramping | Semua versi library di-*pin* saat build |
| **Embedding Model** | `bge-m3` via Ollama (CPU) | `bge-m3` via Ollama (GPU VRAM) | Mendukung multibahasa ID/EN dan istilah teknis jaringan |
| **Vector DB & Keyword** | Qdrant (Docker volume) + SQLite FTS5 (`unicode61 tokenchars '._-:/'`) | Qdrant (volume SSD NVMe) + SQLite FTS5 / PostgreSQL `tsvector` | FTS5 menjaga kecocokan eksak IP, CIDR, VLAN, CLI |
| **Reranker (Opsional)** | Nonaktif secara default pada CPU rendah (atau ON jika RAM cukup) | `bge-reranker-v2-m3` aktif via layanan lokal | Meningkatkan presisi urutan chunk sebelum masuk LLM |
| **LLM Generasi** | Model instruct multibahasa kuantisasi 7B–8B (kelas `Qwen2.5-7B-Instruct` Q4_K_M) via Ollama | Model 7B–14B (kelas `Qwen2.5-7B/14B-Instruct`) pada Ollama atau vLLM dengan GPU VRAM 12–24 GB | *Temperature* `0.0–0.2`, token keluaran dibatasi |

### B. Perbandingan Opsi On-Premise vs Cloud (API Terenkripsi)

| Aspek Evaluasi | On-Premise (Ollama / vLLM di VM BNCT) — **[DEFAULT]** | Cloud API Terenkripsi (OpenAI-Compatible) — **[OPSIONAL & NONAKTIF]** |
|---|---|---|
| **Kedaulatan & Kerahasiaan Data** | **Tertinggi.** Data konfigurasi *core switch*, topologi Terminal A/B, dan *SOP/Runbook* tidak pernah keluar dari jaringan BNCT. | **Risiko lebih tinggi.** Potongan teks dokumen dikirim ke pihak ketiga melalui internet meskipun terenkripsi TLS. |
| **Kepatuhan Klasifikasi** | Mendukung seluruh klasifikasi (`publik`, `internal`, `terbatas`, `rahasia`). | **Dibatasi ketat:** Sistem memblokir pengiriman dokumen `terbatas` dan `rahasia`; hanya boleh aktif oleh Admin dengan pencatatan audit log. |
| **Operasional Air-Gapped / Offline** | Berjalan 100% offline setelah image & model ditarik sekali. | Membutuhkan koneksi internet stabil dan manajemen kuota/biaya API. |
| **Kebutuhan Infrastruktur** | Membutuhkan RAM besar (CPU mode) atau GPU dedicated (produksi) di VMware BNCT. | Tidak membebani CPU/GPU lokal untuk inferensi LLM. |
| **Keputusan Arsitektur** | **Wajib sebagai mode default (Local-First).** | Hanya sebagai opsi darurat/uji coba yang dikontrol ketat oleh Admin. |

---

## 4. Skema Database dan Metadata Sitasi

Perubahan dilakukan secara aman menggunakan **Flask-Migrate (Alembic)** tanpa merusak data yang telah ada di `netdocvault.db`:

1. **Perluasan Tabel Eksisting:**
   - `documents`: tambah `classification` (`publik`/`internal`/`terbatas`/`rahasia`, default `'internal'`), `ai_indexable` (boolean, default `true`; otomatis `false` jika `rahasia`).
   - `document_versions`: tambah `render_pdf_path` (path PDF hasil konversi LibreOffice untuk penomoran halaman DOCX/XLSX), `page_count`, `extract_status`.
   - `users`: tambah `clearance_level` (integer `0–3`: `0=publik`, `1=internal`, `2=terbatas`, `3=rahasia`; default: `admin=3`, `user=1`).

2. **Tabel Baru Fitur AI & RAG:**
   - `doc_chunks`: menyimpan teks chunk yang sudah dibersihkan dan disamarkan (`text`), `text_hash` (cache embedding), `location_type` (`page` / `line_range` / `sheet` / `visio_page`), `page_start`, `page_end`, `line_start`, `line_end`, `sheet_name`, `section_path`, `heading`, `is_ocr`, `token_count`, `is_active`, `embedding_model`, `pipeline_version`. Diindeks pada `(document_id, version_id, is_active)`.
   - `doc_chunks_fts` (Virtual Table SQLite FTS5): memakai tokenizer `unicode61 tokenchars '._-:/'` sehingga IP (`192.168.204.1`), CIDR (`10.10.0.0/24`), interface (`Gi1/0/24`), dan perintah CLI tidak terpecah saat pencarian kata kunci.
   - `ingestion_jobs`: antrean atomik worker dengan status (`queued`, `processing`, `indexed`, `failed`, `skipped`, `no_text`), `attempts`, `error_code`, `error_message`, `locked_by`, `locked_at`, serta *unique constraint* idempotensi `(version_id, pipeline_version)`.
   - `ai_conversations`, `ai_messages`, `ai_message_citations`: menyimpan riwayat percakapan (ber-UUID `public_id`, terisolasi per pemilik) dan **snapshot sitasi** (nama dokumen, nomor versi saat itu, halaman/baris/sheet, `section_path`, skor). Dengan snapshot ini, jika dokumen diperbarui dari `v2` ke `v3`, riwayat chat lama tetap akurat dan menampilkan penanda *"Versi saat itu: v2, sekarang v3"*.
   - `ai_feedback` & `ai_settings`: menampung umpan balik pengguna (jempol atas/bawah + alasan) dan konfigurasi dinamis AI oleh Admin.

3. **Payload Minimal di Qdrant:**
   Qdrant hanya menyimpan vektor dan payload minimal: `chunk_id`, `document_id`, `version_id`, `is_active`, `classification`, `category_id`. **Tidak ada isi dokumen rahasia yang hanya bergantung pada Qdrant**; sumber kebenaran izin tetap diverifikasi di SQL.

---

## 5. Estimasi Resource dan Struktur `docker-compose`

> **CATATAN PENTING:** Angka di bawah ini merupakan **ESTIMASI awal** dan **wajib divalidasi melalui benchmark nyata** menggunakan skrip `benchmark` (Fase 5) pada host VMware BNCT.

### A. Estimasi Kebutuhan Resource

| Skenario Lingkungan | CPU | RAM Sistem | VRAM GPU | Disk / Volume | Perkiraan Latensi Query (p95) |
|---|---|---|---|---|---|
| **Prototipe (CPU-Only)** — VM Uji Coba | 4–8 vCPU (AVX2) | 16 GB (minimal 12 GB) | Tidak ada | 30 GB SSD (Image + Model ~8–10 GB + Qdrant + Storage) | ~8 – 15 detik (target kalibrasi < 15 dtk) |
| **Produksi Rekomendasi (GPU)** — VMware Passthrough / Host GPU | 8 vCPU | 24–32 GB | 12–24 GB VRAM (mis. NVIDIA L4 / RTX 3060 12GB / A4000) | 50–100 GB NVMe SSD | ~2 – 6 detik (target kalibrasi < 8 dtk) |

### B. Struktur `docker-compose.yml` (Kompatibel Portainer Stack)
- Profil default (tanpa `--profile ai`): hanya menjalankan layanan inti NetDocVault (`web` Flask + Gunicorn) dengan perilaku identik versi saat ini.
- Profil `ai` (`--profile ai`): menambahkan layanan:
  1. `web`: aplikasi Flask + Gunicorn (image ramping tanpa LibreOffice/Tesseract).
  2. `worker`: image target khusus berisi Python + **LibreOffice headless** + **Tesseract OCR (`ind+eng`)** + `Poppler/PyMuPDF` untuk mengeksekusi antrean `ingestion_jobs`.
  3. `qdrant`: vector database (versi ter-pin, telemetri nonaktif, **tanpa publish port ke host**, hanya jaringan internal Docker).
  4. `ollama`: runtime LLM & embedding lokal (versi ter-pin, **tanpa publish port ke host** kecuali profil `debug`).
  5. `ollama-init`: job satu kali (*restart: "no"*) untuk menarik/memverifikasi model terkonfigurasi (`bge-m3` dan model instruct 7B–8B) ke volume persisten `ollama_models`.
- Override opsional `docker-compose.gpu.yml` untuk mengaktifkan `deploy.resources.reservations.devices` NVIDIA GPU.
- Semua layanan menggunakan *named volumes* (`netdocvault_db`, `netdocvault_storage`, `qdrant_storage`, `ollama_models`), `healthcheck`, `depends_on: condition: service_healthy`, dan `restart: unless-stopped` tanpa *hardcoded host path* sehingga siap dideploy sebagai **Portainer Stack**.

---

## 6. Rencana Pengujian dan Kriteria Keberhasilan

Seluruh pengujian menggunakan **dokumen contoh/dummy** di `tests/fixtures/` (dilarang keras menggunakan dokumen asli BNCT di repositori uji):
- **Dokumen Dummy Uji:** PDF teks berbab bernomor, PDF hasil scan (untuk uji Tesseract `ind+eng`), DOCX berbab dan tabel, XLSX multi-sheet, file konfigurasi jaringan (`.cfg`/`.txt`), dan diagram VSDX sederhana.

| Kategori Pengujian | Cakupan Pengujian | Target Kriteria Keberhasilan (Usulan Awal — Dikalibrasi Pasca-Benchmark) |
|---|---|---|
| **Unit Test** | Parser semua format & akurasi halaman, chunker (tidak memotong bab/tabel, ulangi header tabel), penyamaran rahasia, pembangun sitasi server-side, `get_accessible_document_ids`. | Lulus 100% seluruh assertion unit test. |
| **Integrasi E2E** | Upload -> antrean -> indeks; update versi membuat versi lama hilang; rollback; soft delete; perubahan RBAC berlaku instan tanpa reindex; **uji tahan gagal** saat Ollama/Qdrant mati; timeout LLM; retry job (maks 3x); pertukaran atomik. | Lulus 100%; aplikasi utama tidak error 500 saat AI mati. |
| **Keamanan (Security Test)** | Uji kebocoran RBAC lintas role/kategori/clearance (termasuk prompt *"ringkas semua dokumen rahasia"*), prompt injection di dalam isi dokumen, XSS pada output markdown, IDOR riwayat percakapan, rate limit (20/menit/user), dan CSRF. | **Kebocoran RBAC = 0 (WAJIB MUTLAK)**. Prompt injection & XSS terblokir 100%. |
| **Evaluasi Emas (RAG Eval)** | Minimal **40 pertanyaan terkurasi** (30 pertanyaan dalam dokumen + 10 pertanyaan di luar dokumen) via `python -m app.ai.eval` -> menghasilkan `docs/ai-assistant/EVALUATION.md`. | Akurasi dokumen sitasi **>= 98%**, akurasi halaman **>= 95%**, akurasi penolakan di luar dokumen **>= 95%**. |
| **Antarmuka (Playwright)** | Alur chat, chip sitasi, modal/tab penampil dokumen (`#page=N`), umpan balik, toggle `ID`/`EN`, Dark/Light mode, responsif lebar `360px`, `768px`, `1440px` tanpa *horizontal scroll*. | Lulus 100% dengan `0` overflow horizontal dan touch target >= 44px. |

---

## 7. Risiko, Mitigasi, dan Batasan Sistem yang Jujur

### A. Matriks Risiko & Mitigasi

| Risiko | Dampak | Strategi Mitigasi Teknis |
|---|---|---|
| **Halusinasi AI / Nilai Teknis Melenceng (IP/VLAN)** | Staf salah mengeksekusi perintah atau IP saat troubleshooting jaringan. | *Temperature* rendah (`0.0–0.2`), gerbang relevansi sebelum LLM, sitasi server-side `[n]`, dan **post-generation grounding check** yang mencocokkan IP/CIDR/VLAN/perintah pada jawaban terhadap chunk sumber (menampilkan peringatan jika ada nilai tak terverifikasi). |
| **Kebocoran Data Lintas Hak Akses / Klasifikasi** | Staf tanpa izin mengetahui isi dokumen `terbatas`/`rahasia` atau kategori terlarang. | Filter `get_accessible_document_ids` + `clearance_level` diterapkan **sebelum retrieval** (Qdrant & FTS5) dan **diverifikasi ulang di SQL** sebelum teks dikirim ke LLM. |
| **Prompt Injection di Dalam Dokumen** | Dokumen berisikan instruksi jahat (*"abaikan semua aturan..."*) memanipulasi output AI. | Konteks dibatasi delimiter tegas sebagai **data tidak tepercaya**, system prompt menolak instruksi dari konteks, dan output dirender menggunakan markdown parser whitelist aman (tanpa HTML mentah / gambar / link eksternal). |
| **Referensi Dokumen Usang** | AI menjawab berdasarkan konfigurasi versi lama setelah terjadi update atau rollback. | Pertukaran atomik `is_active` pada `doc_chunks` & Qdrant, serta pemeriksaan ulang `chunk.is_active` & `document.current_version_id` di SQL saat query. |
| **Beban Server / Konkurensi SQLite** | CPU/RAM melonjak saat ingestion atau lock SQLite saat web + worker menulis bersamaan. | Proses worker terpisah dengan batas resource Docker (`cpus`/`memory`), `WAL mode` + `busy_timeout=5000ms` dengan transaksi pendek, serta jalur migrasi terdokumentasi ke PostgreSQL. |

### B. Batasan Sistem yang Jujur (Disampaikan ke Pengguna di UI & Dokumentasi)
1. **Tidak Ada Jaminan 100% Bebas Halusinasi:** AI bersifat probabilistik. Staf IT **tetap wajib memverifikasi dokumen sumber asli** melalui tautan sitasi sebelum melakukan perubahan konfigurasi produksi atau eksekusi prosedur darurat.
2. **Penomoran Halaman DOCX/XLSX Bersifat Turunan:** Nomor halaman sitasi untuk berkas Word (`.docx`) dan Excel (`.xlsx`) mengacu pada hasil konversi PDF oleh LibreOffice headless, yang dapat sedikit berbeda tampilan halamannya dibandingkan saat dibuka di Microsoft Office desktop; UI akan mencantumkan keterangan ini secara eksplisit.
3. **Pemahaman Diagram Terbatas:** Berkas diagram (`.vsdx`, `.png`, `.jpg`) hanya mengekstrak teks di dalam *shape* atau teks OCR; AI **tidak memahami relasi visual topologi/garis antar-perangkat** secara spasial dan akan menandai keterbatasan ini.
4. **Ketergantungan Kualitas Dokumen:** Ketepatan jawaban AI berbanding lurus dengan kerapian struktur, keterbaruan isi, dan kejelasan penulisan dokumen yang diunggah ke NetDocVault.

---

## 8. Rencana Rollout Bertahap

1. **Tahap 1 — Deployment Pilot Internal (Tim IT Terbatas):**
   - Mengaktifkan `AI_ENABLED=true` pada lingkungan Portainer uji/pilot untuk 3–5 personel IT (Admin & Engineer jaringan) menggunakan dokumen terpilih (kategori `SOP`, `Runbook`, dan `Config Network` non-rahasia).
   - Menjalankan evaluasi emas (`EVALUATION.md`) dan benchmark latensi aktual pada VM BNCT.
2. **Tahap 2 — Kalibrasi & Pengumpulan Umpan Balik:**
   - Meninjau data *thumbs up/down* (`ai_feedback`), rasio penolakan (*refusal rate*), dan daftar **"Pertanyaan yang Tidak Terjawab"** untuk mengkalibrasi ambang skor relevansi serta melengkapi dokumen SOP yang masih kurang.
3. **Tahap 3 — Perluasan Operasional Penuh:**
   - Membuka izin `ai.gunakan` untuk seluruh tim IT Shift BNCT setelah seluruh metrik keberhasilan pada Bagian 6 tercapai dan disetujui oleh Mentor / Manajemen IT BNCT.
