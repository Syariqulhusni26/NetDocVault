#!/bin/bash
# NetDocVault Database, Storage & AI Vector Backup Script (Linux / VM / Docker)

set -e

TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR="$SCRIPT_DIR/backup/backup_$TIMESTAMP"
QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:6333}"
QDRANT_COLLECTION="${QDRANT_COLLECTION:-netdocvault_chunks}"
AI_ENABLED_VAL="${AI_ENABLED:-false}"

mkdir -p "$BACKUP_DIR"

echo "Membuat backup NetDocVault ke: $BACKUP_DIR ..."

# 1. Backup database SQLite (konsisten untuk WAL mode)
DB_SRC="$SCRIPT_DIR/netdocvault.db"
DB_DST="$BACKUP_DIR/netdocvault.db"
if [ -f "$DB_SRC" ]; then
    if command -v sqlite3 >/dev/null 2>&1; then
        sqlite3 "$DB_SRC" ".backup '$DB_DST'"
        echo "✓ Database netdocvault.db berhasil dibackup konsisten (sqlite3 .backup)"
    else
        cp "$DB_SRC" "$DB_DST"
        [ -f "${DB_SRC}-wal" ] && cp "${DB_SRC}-wal" "${DB_DST}-wal"
        [ -f "${DB_SRC}-shm" ] && cp "${DB_SRC}-shm" "${DB_DST}-shm"
        echo "✓ Database netdocvault.db (+WAL/SHM) berhasil disalin"
    fi
fi

# 2. Salin folder storage
if [ -d "$SCRIPT_DIR/storage" ]; then
    cp -r "$SCRIPT_DIR/storage" "$BACKUP_DIR/storage"
    echo "✓ Folder storage/ berhasil disalin"
fi

# 3. Backup Snapshot Qdrant jika AI aktif atau dipaksa dengan --with-qdrant
FORCE_QDRANT=false
if [ "${1:-}" = "--with-qdrant" ]; then
    FORCE_QDRANT=true
fi

if [ "$FORCE_QDRANT" = true ] || [ "$AI_ENABLED_VAL" = "true" ] || [ "$AI_ENABLED_VAL" = "1" ]; then
    if command -v curl >/dev/null 2>&1; then
        SNAP_ENDPOINT="${QDRANT_URL%/}/collections/${QDRANT_COLLECTION}/snapshots"
        if SNAP_JSON=$(curl -fsS -X POST "$SNAP_ENDPOINT" 2>/dev/null); then
            SNAP_NAME=$(echo "$SNAP_JSON" | python3 -c "import sys,json; print((json.load(sys.stdin).get('result') or {}).get('name',''))" 2>/dev/null || true)
            if [ -n "$SNAP_NAME" ]; then
                curl -fsS -o "$BACKUP_DIR/qdrant_${QDRANT_COLLECTION}.snapshot" "${SNAP_ENDPOINT}/${SNAP_NAME}"
                echo "✓ Qdrant snapshot ($SNAP_NAME) berhasil diunduh"
            fi
        else
            echo "[INFO] Qdrant snapshot dilewati (layanan Qdrant tidak aktif/terjangkau)"
        fi
    fi
else
    echo "[INFO] Snapshot Qdrant dilewati karena AI_ENABLED=false (gunakan --with-qdrant jika Qdrant aktif)"
fi

echo "Backup selesai dengan sukses!"
