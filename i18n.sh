#!/usr/bin/env bash
# NetDocVault i18n Management Script (Linux/VM)
# Usage: ./i18n.sh [extract|update|compile|populate|all]

set -e

CMD=${1:-all}
PYTHON=${PYTHON:-./venv/bin/python}
PYBABEL=${PYBABEL:-./venv/bin/pybabel}

# Fallback to system pybabel if venv binary path differs
if [ ! -f "$PYBABEL" ]; then
    PYBABEL=pybabel
fi
if [ ! -f "$PYTHON" ]; then
    PYTHON=python3
fi

case "$CMD" in
    extract)
        echo "[i18n] Extracting messages to translations/messages.pot..."
        $PYBABEL extract -F babel.cfg -k _ -k gettext -k ngettext:1,2 -k lazy_gettext -k _l -o translations/messages.pot .
        ;;
    update)
        echo "[i18n] Updating catalogs in translations/..."
        $PYBABEL update -i translations/messages.pot -d translations
        ;;
    populate)
        echo "[i18n] Populating translations..."
        $PYTHON tools/populate_catalogs.py
        ;;
    compile)
        echo "[i18n] Compiling .mo catalogs..."
        $PYBABEL compile -d translations
        ;;
    all)
        echo "[i18n] Running full i18n pipeline: extract -> update -> populate -> compile..."
        $PYBABEL extract -F babel.cfg -k _ -k gettext -k ngettext:1,2 -k lazy_gettext -k _l -o translations/messages.pot .
        $PYBABEL update -i translations/messages.pot -d translations
        $PYTHON tools/populate_catalogs.py
        $PYBABEL compile -d translations
        echo "[i18n] Done!"
        ;;
    *)
        echo "Unknown command: $CMD"
        echo "Usage: ./i18n.sh [extract|update|compile|populate|all]"
        exit 1
        ;;
esac
