# NetDocVault Database, Storage & AI Vector Backup Script (PowerShell)
param(
    [string]$QdrantUrl = $(if ($env:QDRANT_URL) { $env:QDRANT_URL } else { "http://127.0.0.1:6333" }),
    [string]$QdrantCollection = $(if ($env:QDRANT_COLLECTION) { $env:QDRANT_COLLECTION } else { "netdocvault_chunks" }),
    [switch]$IncludeQdrantSnapshot
)

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backupDir = Join-Path $PSScriptRoot "backup\backup_$timestamp"
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

Write-Host "Membuat backup NetDocVault ke: $backupDir ..." -ForegroundColor Cyan

# 1. Backup database SQLite (termasuk WAL/SHM atau via python sqlite3 backup API agar konsisten)
$dbSource = Join-Path $PSScriptRoot "netdocvault.db"
$dbDest = Join-Path $backupDir "netdocvault.db"
if (Test-Path $dbSource) {
    $venvPython = Join-Path $PSScriptRoot "venv\Scripts\python.exe"
    if (Test-Path $venvPython) {
        & $venvPython -c "import sqlite3; src=sqlite3.connect(r'$dbSource'); dst=sqlite3.connect(r'$dbDest'); src.backup(dst); dst.close(); src.close()" 2>$null
        if ($LASTEXITCODE -eq 0 -and (Test-Path $dbDest)) {
            Write-Host "✓ Database netdocvault.db berhasil dibackup konsisten (SQLite backup API)" -ForegroundColor Green
        } else {
            Copy-Item -Path $dbSource -Destination $dbDest
            foreach ($suffix in @("-wal", "-shm")) {
                if (Test-Path "$dbSource$suffix") { Copy-Item -Path "$dbSource$suffix" -Destination "$dbDest$suffix" }
            }
            Write-Host "✓ Database netdocvault.db (+WAL/SHM) berhasil disalin" -ForegroundColor Green
        }
    } else {
        Copy-Item -Path $dbSource -Destination $dbDest
        foreach ($suffix in @("-wal", "-shm")) {
            if (Test-Path "$dbSource$suffix") { Copy-Item -Path "$dbSource$suffix" -Destination "$dbDest$suffix" }
        }
        Write-Host "✓ Database netdocvault.db berhasil disalin" -ForegroundColor Green
    }
}

# 2. Salin folder storage dokumen dan avatar
$storageSource = Join-Path $PSScriptRoot "storage"
if (Test-Path $storageSource) {
    Copy-Item -Path $storageSource -Destination (Join-Path $backupDir "storage") -Recurse
    Write-Host "✓ Folder storage/ berhasil disalin" -ForegroundColor Green
}

# 3. Backup Snapshot Qdrant (opsional/otomatis jika AI aktif atau Qdrant dapat dijangkau)
$aiEnabled = ($env:AI_ENABLED -eq "true") -or ($env:AI_ENABLED -eq "1")
if ($IncludeQdrantSnapshot -or $aiEnabled) {
    try {
        $snapUri = "$($QdrantUrl.TrimEnd('/'))/collections/$QdrantCollection/snapshots"
        $resp = Invoke-RestMethod -Method Post -Uri $snapUri -TimeoutSec 15 -ErrorAction Stop
        $snapName = $resp.result.name
        if ($snapName) {
            $snapOut = Join-Path $backupDir "qdrant_${QdrantCollection}.snapshot"
            Invoke-WebRequest -Uri "$snapUri/$snapName" -OutFile $snapOut -TimeoutSec 60 -ErrorAction Stop
            Write-Host "✓ Qdrant snapshot ($snapName) berhasil diunduh" -ForegroundColor Green
        }
    } catch {
        Write-Host "[INFO] Qdrant snapshot dilewati (layanan Qdrant tidak aktif/terjangkau): $($_.Exception.Message)" -ForegroundColor Yellow
    }
} else {
    Write-Host "[INFO] Snapshot Qdrant dilewati karena AI_ENABLED tidak aktif (gunakan -IncludeQdrantSnapshot untuk memaksa)." -ForegroundColor DarkGray
}

Write-Host "Backup selesai dengan sukses!" -ForegroundColor Green
