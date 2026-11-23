# Script Menjalankan NetDocVault Server
Set-Location -Path $PSScriptRoot

Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host "  NetDocVault - PT Belawan New Container Terminal (BNCT)" -ForegroundColor Yellow
Write-Host "  Sistem Rekap Dokumen & Konfigurasi Jaringan dengan Riwayat Versi" -ForegroundColor Cyan
Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Menjalankan aplikasi web di port 5000..." -ForegroundColor White
Write-Host "Akses lokal    : http://localhost:5000" -ForegroundColor Green
Write-Host "Akses jaringan : http://0.0.0.0:5000 (atau IP Address VM)" -ForegroundColor Green
Write-Host ""
Write-Host "[INFO] Tekan tombol CTRL + C untuk mematikan server kapan saja." -ForegroundColor Gray
Write-Host "---------------------------------------------------------------------" -ForegroundColor DarkGray
Write-Host ""

& "$PSScriptRoot\venv\Scripts\python.exe" "$PSScriptRoot\app.py"
