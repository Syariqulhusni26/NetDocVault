"""
WSGI Entrypoint for Gunicorn and Flask CLI (`FLASK_APP=wsgi.py`).
"""
from app import create_app

app = create_app()
