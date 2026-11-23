#!/bin/bash
# NetDocVault Database & Storage Backup Script (Linux / VM)

set -e

TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR="$SCRIPT_DIR/backup/backup_$TIMESTAMP"

mkdir -p "$BACKUP_DIR"

echo "Membuat backup NetDocVault ke: $BACKUP_DIR ..."

# 1. Salin database SQLite
if [ -f "$SCRIPT_DIR/netdocvault.db" ]; then
    cp "$SCRIPT_DIR/netdocvault.db" "$BACKUP_DIR/netdocvault.db"
    echo "✓ Database netdocvault.db berhasil disalin"
fi

# 2. Salin folder storage
if [ -d "$SCRIPT_DIR/storage" ]; then
    cp -r "$SCRIPT_DIR/storage" "$BACKUP_DIR/storage"
    echo "✓ Folder storage/ berhasil disalin"
fi

echo "Backup selesai dengan sukses!"
