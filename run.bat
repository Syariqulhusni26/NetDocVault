@echo off
title NetDocVault Server - BNCT IT Division
cd /d "%~dp0"
echo =====================================================================
echo   NetDocVault - PT Belawan New Container Terminal (BNCT)
echo   Sistem Rekap Dokumen & Konfigurasi Jaringan dengan Riwayat Versi
echo =====================================================================
echo.
echo Menjalankan aplikasi web di port 5000...
echo Akses lokal    : http://localhost:5000
echo Akses jaringan : http://0.0.0.0:5000 (Gunakan IP VM ini)
echo.
echo [INFO] Tekan tombol CTRL + C untuk mematikan server.
echo ---------------------------------------------------------------------
echo.

call venv\Scripts\activate.bat
python -m app

pause
