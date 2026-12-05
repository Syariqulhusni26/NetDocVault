import os
from datetime import timedelta
from dotenv import load_dotenv
from app.ai.config import AIConfig

basedir = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(basedir, '.env'))


class Config(AIConfig):
    """Configuration class for NetDocVault Flask Application."""

    # Secret key for session management and CSRF protection
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-key-bnct-netdocvault-2026')

    # Database configuration
    _db_url = os.environ.get(
        'DATABASE_URL',
        'sqlite:///' + os.path.join(basedir, 'netdocvault.db')
    )
    if _db_url and _db_url.startswith('postgres://'):
        _db_url = _db_url.replace('postgres://', 'postgresql://', 1)
    SQLALCHEMY_DATABASE_URI = _db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Configurable admin prefix to obscure administrative routes
    ADMIN_URL_PREFIX = os.environ.get('ADMIN_URL_PREFIX', '/management')

    # Upload limitations and paths
    MAX_CONTENT_LENGTH = 25 * 1024 * 1024  # 25 MB
    UPLOAD_FOLDER = os.path.join(basedir, 'storage')
    AVATAR_FOLDER = os.path.join(basedir, 'storage', 'avatars')

    # Allowed document and configuration extensions
    ALLOWED_EXTENSIONS = {
        'pdf', 'docx', 'xlsx', 'txt', 'cfg', 'conf',
        'yaml', 'yml', 'json', 'log', 'ini', 'vsdx', 'png', 'jpg'
    }

    ALLOWED_AVATAR_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}

    # Session & Cookie Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = False  # Set to True when HTTPS is enabled on VM
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_DURATION = timedelta(days=7)
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # Rate Limiting
    RATELIMIT_DEFAULT = '200 per hour; 20 per minute'
    RATELIMIT_STORAGE_URI = 'memory://'
    RATELIMIT_STRATEGY = 'fixed-window'

    # Logging
    LOG_FILE = os.path.join(basedir, 'logs', 'app.log')

    # Internationalization (i18n)
    BABEL_DEFAULT_LOCALE = 'id'
    BABEL_DEFAULT_TIMEZONE = 'Asia/Jakarta'
    BABEL_TRANSLATION_DIRECTORIES = 'translations'
    LANGUAGES = ['id', 'en']
    DEFAULT_LANGUAGE = 'id'

    @classmethod
    def init_app(cls, app):
        """Initialize application configuration and ensure required directories exist."""
        os.makedirs(cls.UPLOAD_FOLDER, exist_ok=True)
        os.makedirs(cls.AVATAR_FOLDER, exist_ok=True)
        os.makedirs(os.path.dirname(cls.LOG_FILE), exist_ok=True)
