@echo off
REM NetDocVault i18n Management Script (Windows)
REM Usage: i18n.bat [extract|update|compile|populate|all]

set CMD=%1
if "%CMD%"=="" set CMD=all

set PYTHON=.\venv\Scripts\python.exe
set PYBABEL=.\venv\Scripts\pybabel.exe

if not exist %PYBABEL% (
    echo Error: PyBabel not found in .\venv\Scripts\pybabel.exe
    exit /b 1
)

if "%CMD%"=="extract" goto do_extract
if "%CMD%"=="update" goto do_update
if "%CMD%"=="compile" goto do_compile
if "%CMD%"=="populate" goto do_populate
if "%CMD%"=="all" goto do_all

echo Unknown command: %CMD%
echo Usage: i18n.bat [extract^|update^|compile^|populate^|all]
exit /b 1

:do_extract
echo [i18n] Extracting messages to translations/messages.pot...
%PYBABEL% extract -F babel.cfg -k _ -k gettext -k ngettext:1,2 -k lazy_gettext -k _l -o translations/messages.pot .
goto done

:do_update
echo [i18n] Updating catalogs in translations/...
%PYBABEL% update -i translations/messages.pot -d translations
goto done

:do_populate
echo [i18n] Populating translations...
%PYTHON% tools/populate_catalogs.py
goto done

:do_compile
echo [i18n] Compiling .mo catalogs...
%PYBABEL% compile -d translations
goto done

:do_all
echo [i18n] Running full i18n pipeline: extract -> update -> populate -> compile...
%PYBABEL% extract -F babel.cfg -k _ -k gettext -k ngettext:1,2 -k lazy_gettext -k _l -o translations/messages.pot .
%PYBABEL% update -i translations/messages.pot -d translations
%PYTHON% tools/populate_catalogs.py
%PYBABEL% compile -d translations
echo [i18n] Done!
goto done

:done
