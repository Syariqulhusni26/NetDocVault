# RUNBOOK OPERASIONAL — ASISTEN AI DOKUMEN (RAG) NETDOCVAULT
**PT Belawan New Container Terminal (BNCT) — Divisi Information Technology**

Dokumen ini menjadi panduan praktis bagi tim IT Operations / Administrator Portainer BNCT untuk men-deploy, memuat model secara offline, memantau, mencadangkan, memulihkan, dan melakukan *troubleshooting* subsistem Asisten AI Dokumen di NetDocVault.

---

## 1. Mode Deployment (Docker Compose / Portainer Stack)

| Mode | Perintah | Layanan Aktif | Kegunaan |
|---|---|---|---|
| **Inti (Tanpa AI)** | `docker compose up -d` | `web` | Aplikasi NetDocVault standar (`AI_ENABLED=false`). Hemat RAM, halaman inti berjalan normal. |
| **AI CPU-Only (<= 16GB RAM)** | `docker compose -f docker-compose.yml -f docker-compose.cpu.yml --profile ai up -d` | `web`, `worker`, `qdrant`, `ollama`, `ollama-init` | Stack AI on-premise terkalibrasi CPU (`qwen2.5:3b-instruct`, `bge-m3`, `OLLAMA_MAX_LOADED_MODELS=1`, timeout 180s). |
| **AI + NVIDIA GPU** | `docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile ai up -d` | Sama + passthrough GPU pada `ollama` | Lingkungan produksi dengan GPU (`qwen2.5:7b-instruct`+) untuk latensi inferensi cepat. |

### Checklist Environment (`.env` / Portainer Environment)
- `SECRET_KEY`: String acak minimal 32 karakter (wajib diganti di produksi).
- `AI_ENABLED`: `false` (default aman) atau `true` bila layanan AI siap digunakan.
- `AI_EMBEDDING_MODEL`: Default `bge-m3`.
- `AI_LLM_MODEL`: Default `qwen2.5:7b-instruct`.
- `AI_RERANKER_ENABLED`: `false` secara default di CPU; aktifkan `true` jika memori & CPU/GPU mencukupi untuk `bge-reranker-v2-m3`.
- `AI_RELEVANCE_THRESHOLD`: Default `0.35` (dikalibrasi lewat evaluasi live).
- `AI_CLOUD_PROVIDER_ENABLED`: Wajib `false` untuk kepatuhan data internal (jika terpaksa aktif oleh Admin, dokumen berklasifikasi `terbatas` dan `rahasia` tetap diblokir otomatis).
- `QDRANT__TELEMETRY_DISABLED`: `true` (telemetri dimatikan permanen).

---

## 2. Memuat Image Docker & Model Ollama Secara Offline (Air-Gapped VM)

Server operasional BNCT yang terisolasi dari internet dapat dijalankan **100% offline** setelah image & model disiapkan sekali di mesin staging:

### A. Ekspor & Impor Image Docker
Di mesin staging yang memiliki koneksi internet:
```bash
docker compose --profile ai build
docker pull qdrant/qdrant:v1.16.3
docker pull ollama/ollama:0.40.21

docker save -o netdocvault_images.tar \
  netdocvault-web:2.1.0 \
  netdocvault-worker:2.1.0 \
  qdrant/qdrant:v1.16.3 \
  ollama/ollama:0.40.21
```
Salin `netdocvault_images.tar` ke server VMware BNCT, lalu muat:
```bash
docker load -i netdocvault_images.tar
```

### B. Memuat Model Ollama Secara Offline (`bge-m3` & `qwen2.5:7b-instruct`)
1. Di mesin staging berinternet, jalankan container Ollama sementara pada volume terarah atau salin direktori `/root/.ollama`:
   ```bash
   docker run --rm -d --name ollama-stage -v ollama_models_stage:/root/.ollama ollama/ollama:0.40.21
   docker exec ollama-stage ollama pull bge-m3
   docker exec ollama-stage ollama pull qwen2.5:7b-instruct
   docker stop ollama-stage
   ```
2. Arsipkan isi volume model menjadi tarball:
   ```bash
   docker run --rm -v ollama_models_stage:/src:ro -v "$(pwd)":/out alpine:3.20 \
     tar czf /out/ollama_models.tar.gz -C /src .
   ```
3. Di server VMware BNCT, ekstrak ke volume `ollama_models`:
   ```bash
   docker volume create ollama_models
   docker run --rm -v ollama_models:/dst -v "$(pwd)":/in alpine:3.20 \
     tar xzf /in/ollama_models.tar.gz -C /dst
   ```
4. Jalankan stack tanpa perlu menarik ulang model (`ollama-init` akan menemukan model yang sudah ada secara lokal, atau nonaktifkan akses internet host sepenuhnya).

---

## 3. Verifikasi & Kalibrasi Setelah Deploy

Jalankan evaluasi emas dan benchmark langsung terhadap layanan `ollama` dan `qdrant` yang berjalan di server:
```bash
# 1. Jalankan 44 pertanyaan evaluasi emas pada mode live
docker compose --profile ai exec web python -m app.ai.eval --mode live

# 2. Jalankan benchmark latensi embedding, hybrid search, dan end-to-end
docker compose --profile ai exec web python -m app.ai.eval.benchmark --mode live --runs 5
```
Tinjau metrik pada `docs/ai-assistant/EVALUATION.md`:
- Jika penolakan pertanyaan di luar domain terlalu longgar (ada pertanyaan non-dokumen yang terjawab), naikkan `AI_RELEVANCE_THRESHOLD` di halaman **Pengaturan AI** (`/ai/admin`), mis. dari `0.35` ke `0.40`.
- Jika pertanyaan relevan banyak ditolak, turunkan sedikit ke `0.30` lalu uji ulang.
- Pastikan **`rbac_leak_count == 0`** setiap kali menjalankan evaluasi.

---

## 4. Pemantauan Operasional & Antrean Worker

1. **Halaman Admin AI (`/ai/admin`)**:
   - Memeriksa status kesehatan *real-time* (`Ollama`, `Qdrant`, `Reranker`), jumlah dokumen terindeks, jumlah chunk aktif, dan job antrean (`queued`, `processing`, `indexed`, `failed`, `no_text`).
   - Tombol **Coba Ulang** pada job berstatus `failed` dan **Reindex** per dokumen / seluruh dokumen.
   - Tabel **Pertanyaan yang Tidak Terjawab** membantu tim IT mendeteksi dokumen SOP/Runbook apa yang perlu dibuat atau diperjelas.
   - Tombol **Bersihkan Riwayat Kedaluwarsa** menghapus percakapan yang melewati batas retensi `AI_QUERY_LOG_RETENTION_DAYS` (default `90` hari).
2. **Log Worker**:
   ```bash
   docker compose --profile ai logs -f --tail=100 worker
   ```
   Worker secara otomatis melepaskan lock basi (> 15 menit) bila container sempat ter-restart mendadak saat memproses job.

---

## 5. Prosedur Backup & Restore

### A. Backup Rutin (Database WAL + `storage/` + Qdrant Snapshot)
- **Linux / VMware:**
  ```bash
  AI_ENABLED=true QDRANT_URL=http://127.0.0.1:6333 ./backup.sh --with-qdrant
  ```
- **Windows:**
  ```powershell
  .\backup.ps1 -IncludeQdrantSnapshot
  ```
> Jika Qdrant sedang tidak aktif atau `AI_ENABLED=false`, skrip backup tetap berhasil mengamankan `netdocvault.db` (menggunakan API/perintah konsisten SQLite `.backup` untuk mode WAL) dan direktori `storage/` tanpa error.

### B. Restore & Rebuild Indeks
1. Hentikan `web` dan `worker`:
   ```bash
   docker compose --profile ai stop web worker
   ```
2. Pulihkan `netdocvault.db` dan folder `storage/` dari folder `backup/backup_YYYYMMDD_HHMMSS/` ke volume `netdocvault_db` dan `netdocvault_storage`.
3. Untuk memulihkan vektor Qdrant dari snapshot (bila Qdrant internal diekspos sementara atau lewat container jaringan yang sama):
   ```bash
   curl -X POST "http://qdrant:6333/collections/netdocvault_chunks/snapshots/upload" \
     -H "Content-Type: multipart/form-data" \
     -F "snapshot=@qdrant_netdocvault_chunks.snapshot"
   ```
   **Alternatif paling mudah bila snapshot Qdrant tidak tersedia:** Karena seluruh teks sumber, `file_path`, dan `doc_chunks` tersimpan di SQLite + `storage/`, cukup jalankan kembali `web` + `worker` lalu klik **Reindex Semua Dokumen** pada `/ai/admin` untuk membangun ulang indeks Qdrant dari nol secara otomatis.

---

## 6. Jalur Migrasi SQLite ke PostgreSQL (Jika Konkurensi Meningkat)

Saat ini SQLite beroperasi dengan mode **WAL** (`journal_mode=WAL`, `busy_timeout=5000 ms`) serta transaksi pendek agar `web` dan `worker` aman mengakses database yang sama. Apabila jumlah pengguna bersamaan atau frekuensi unggah dokumen meningkat hingga sering muncul error `database is locked`:
1. Siapkan instance **PostgreSQL 16** pada jaringan Docker internal `netdocvault_internal`.
2. Migrasi skema melalui Flask-Migrate (`flask db upgrade`) dengan `DATABASE_URL=postgresql+psycopg://<user>:<pass>@postgres:5432/netdocvault`.
3. Transfer data tabel inti & AI menggunakan `pgloader` atau skrip Python SQLAlchemy antardialek (`sqlite` -> `postgresql`).
4. Sesuaikan modul pencocokan kata kunci di `app/ai/retrieval/fts5_store.py` untuk memakai `websearch_to_tsquery` / indeks `GIN` PostgreSQL `tsvector` + ekstensi `pg_trgm` (untuk token IP/CIDR/CLI) agar pencarian hybrid tetap setara dengan FTS5 `unicode61`.

---

## 7. Troubleshooting Umum

| Gejala | Kemungkinan Penyebab | Tindakan Perbaikan |
|---|---|---|
| Banner *"Asisten AI sedang tidak tersedia"* muncul, halaman dokumen normal | `AI_ENABLED=false` atau `ollama`/`qdrant` berhenti / belum sehat | Periksa `.env` dan status container `docker compose --profile ai ps`. Aplikasi utama tetap aman digunakan. |
| Job berstatus `failed` dengan error `PDF_ENCRYPTED` | Berkas PDF dilindungi kata sandi | Unggah versi PDF tanpa enkripsi agar dapat diekstrak. |
| Job berstatus `no_text` | PDF scan kosong / gambar tanpa teks terbaca | Periksa hasil OCR Tesseract (`ind+eng`); unggah berkas beresolusi minimal 200–300 DPI atau teks asli. |
| Konversi DOCX/XLSX timeout (`LIBREOFFICE_TIMEOUT`) | Dokumen sangat besar atau font rusak | Periksa ukuran file, naikkan batas timeout worker, atau konversi manual ke PDF sebelum diunggah. |
| Latensi query lambat (> 20 detik) pada mode CPU | Model `qwen2.5:7b-instruct` ter-unload dari RAM (`OLLAMA_KEEP_ALIVE`) atau RAM host swap | Pastikan RAM tersedia cukup (>= 16 GB), set `OLLAMA_KEEP_ALIVE=30m`, atau gunakan profil `docker-compose.gpu.yml`. |

---

## 8. Batasan Jujur Sistem (Wajib Diinformasikan ke Staf IT)

1. **Tidak Bebas Halusinasi 100%:** Jawaban AI bersifat probabilistik. Staf wajib membuka dokumen asli melalui tombol **Buka dokumen** pada kartu sitasi sebelum mengeksekusi perubahan jaringan/server produksi.
2. **Halaman Turunan DOCX/XLSX:** Nomor halaman sitasi dokumen Word/Excel mengacu pada PDF hasil konversi LibreOffice headless dan diberi penanda khusus di UI.
3. **Keterbatasan Diagram Visual (`.vsdx`, `.png`, `.jpg`):** Parser hanya membaca teks di dalam *shape* atau teks OCR; garis konektivitas visual topologi tidak dipahami secara spasial.
