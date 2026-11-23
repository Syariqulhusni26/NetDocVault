# NetDocVault Database & Storage Backup Script (PowerShell)
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backupDir = Join-Path $PSScriptRoot "backup\backup_$timestamp"
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

Write-Host "Membuat backup NetDocVault ke: $backupDir ..." -ForegroundColor Cyan

# 1. Salin database SQLite
$dbSource = Join-Path $PSScriptRoot "netdocvault.db"
if (Test-Path $dbSource) {
    Copy-Item -Path $dbSource -Destination (Join-Path $backupDir "netdocvault.db")
    Write-Host "✓ Database netdocvault.db berhasil disalin" -ForegroundColor Green
}

# 2. Salin folder storage dokumen dan avatar
$storageSource = Join-Path $PSScriptRoot "storage"
if (Test-Path $storageSource) {
    Copy-Item -Path $storageSource -Destination (Join-Path $backupDir "storage") -Recurse
    Write-Host "✓ Folder storage/ berhasil disalin" -ForegroundColor Green
}

Write-Host "Backup selesai dengan sukses!" -ForegroundColor Green
