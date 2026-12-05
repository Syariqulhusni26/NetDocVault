import os
import logging
from urllib.parse import urlparse
from logging.handlers import RotatingFileHandler
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from flask import Flask, redirect, url_for, send_from_directory, render_template, request, flash, make_response, jsonify
from flask_wtf.csrf import CSRFProtect
from flask_migrate import Migrate
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_babel import Babel, lazy_gettext as _l
from flask_login import current_user
from config import Config
from models import db, login_manager, User
from services.i18n import (
    select_locale, get_current_lang, time_ago, format_filesize,
    format_number, translate_action, translate_category,
    translate_permission_name, translate_permission_desc,
    get_js_translations
)

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

csrf = CSRFProtect()
migrate = Migrate()
babel = Babel()
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[Config.RATELIMIT_DEFAULT],
    storage_uri=Config.RATELIMIT_STORAGE_URI,
    strategy=Config.RATELIMIT_STRATEGY
)


@event.listens_for(Engine, 'connect')
def _configure_sqlite_pragma(dbapi_connection, connection_record):
    """Enable SQLite WAL mode, busy timeout 5000ms, and foreign keys for web+worker concurrency."""
    module_name = type(dbapi_connection).__module__
    if 'sqlite' not in module_name:
        return
    try:
        cursor = dbapi_connection.cursor()
        cursor.execute('PRAGMA busy_timeout=5000;')
        cursor.execute('PRAGMA foreign_keys=ON;')
        cursor.execute('PRAGMA journal_mode=WAL;')
        cursor.close()
    except Exception:
        pass


def create_app(config_class=Config):
    app = Flask(__name__, root_path=BASE_DIR)
    app.config.from_object(config_class)
    config_class.init_app(app)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    babel.init_app(app, locale_selector=select_locale)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = _l('Silakan login terlebih dahulu untuk mengakses sistem.')
    login_manager.login_message_category = 'info'
    csrf.init_app(app)
    limiter.init_app(app)

    @app.before_request
    def ensure_fresh_locale():
        try:
            from flask_babel import refresh
            refresh()
        except Exception:
            pass

    # Context Processors for i18n & feature flags
    @app.context_processor
    def inject_i18n():
        current_lang = get_current_lang()
        return {
            'current_locale': current_lang,
            'available_languages': app.config.get('LANGUAGES', ['id', 'en']),
            'i18n_json': get_js_translations(),
            'ai_enabled': bool(app.config.get('AI_ENABLED', False)),
            'time_ago': time_ago,
            'format_filesize': format_filesize,
            'format_number': format_number,
            'translate_action': translate_action,
            'translate_category': translate_category,
            'translate_permission_name': translate_permission_name,
            'translate_permission_desc': translate_permission_desc,
        }

    # Jinja Filters
    app.jinja_env.filters['time_ago'] = time_ago
    app.jinja_env.filters['format_filesize'] = format_filesize
    app.jinja_env.filters['format_number'] = format_number
    app.jinja_env.filters['translate_action'] = translate_action
    app.jinja_env.filters['translate_category'] = translate_category
    app.jinja_env.filters['translate_permission_name'] = translate_permission_name
    app.jinja_env.filters['translate_permission_desc'] = translate_permission_desc

    # Setup Logging
    if not app.debug and not app.testing:
        handler = RotatingFileHandler(app.config['LOG_FILE'], maxBytes=10 * 1024 * 1024, backupCount=5)
        handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
        ))
        handler.setLevel(logging.INFO)
        app.logger.addHandler(handler)
        app.logger.setLevel(logging.INFO)
        app.logger.info('NetDocVault startup')

    # Security Headers
    @app.after_request
    def set_security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "font-src 'self'; "
            "connect-src 'self';"
        )
        return response

    # Register blueprints
    from routes.auth import auth_bp
    from routes.documents import documents_bp
    from routes.admin import admin_bp
    from routes.api import api_bp
    from app.ai.routes import ai_bp

    # Rate limit on login POST
    if app.config.get('RATELIMIT_ENABLED', True):
        limiter.limit("5 per minute")(auth_bp)

    app.register_blueprint(auth_bp)
    app.register_blueprint(documents_bp)
    app.register_blueprint(admin_bp, url_prefix=app.config.get('ADMIN_URL_PREFIX', '/management'))
    app.register_blueprint(api_bp)
    app.register_blueprint(ai_bp)

    # Container / Load-Balancer Healthcheck (never depends on Ollama/Qdrant)
    @app.route('/health')
    def healthcheck():
        try:
            db.session.execute(text('SELECT 1'))
            db_ok = True
        except Exception:
            db_ok = False
        status_code = 200 if db_ok else 503
        return jsonify({
            'status': 'ok' if db_ok else 'error',
            'database': 'ok' if db_ok else 'error',
            'ai_enabled': bool(app.config.get('AI_ENABLED', False)),
        }), status_code

    # Avatar serving route
    @app.route('/storage/avatars/<filename>')
    def serve_avatar(filename):
        return send_from_directory(app.config['AVATAR_FOLDER'], filename)

    # Root and Dashboard redirects
    @app.route('/')
    def index():
        return redirect(url_for('documents.dashboard'))

    @app.route('/dashboard')
    def legacy_dashboard():
        return redirect(url_for('documents.dashboard'))

    # /app/ prefix aliases
    @app.route('/app/dashboard')
    def app_dashboard():
        return redirect(url_for('documents.dashboard'))

    @app.route('/app/dokumen')
    def app_dokumen():
        return redirect(url_for('documents.list_documents'))

    @app.route('/app/dokumen/<path:subpath>')
    def app_dokumen_subpath(subpath):
        return redirect(f'/dokumen/{subpath}')

    @app.route('/app/upload')
    def app_upload():
        return redirect(url_for('documents.upload'))

    # Language Switcher Route
    @app.route('/set-language', methods=['POST'])
    @app.route('/api/set-language', methods=['POST'])
    def set_language():
        lang = None
        if request.is_json:
            data = request.get_json(silent=True) or {}
            lang = data.get('language') or data.get('lang')
        if not lang:
            lang = request.form.get('language') or request.form.get('lang')

        valid_langs = app.config.get('LANGUAGES', ['id', 'en'])
        if not lang or lang not in valid_langs:
            if request.is_json or request.headers.get('Accept') == 'application/json':
                return jsonify({'error': 'Invalid language code'}), 400
            return "Invalid language code", 400

        # If user is authenticated, persist to user profile
        if current_user and current_user.is_authenticated:
            try:
                current_user.language = lang
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                app.logger.error(f'Error updating user language preference: {e}')

        msg = 'Bahasa berhasil diubah ke Bahasa Indonesia.' if lang == 'id' else 'Language successfully changed to English.'

        if request.is_json or request.headers.get('Accept') == 'application/json':
            resp = make_response(jsonify({'success': True, 'language': lang, 'message': msg}))
            resp.set_cookie('netdocvault_lang', lang, max_age=365 * 24 * 3600, samesite='Lax')
            return resp

        flash(msg, 'success')

        # Open-redirect safe redirection
        next_url = request.form.get('next') or request.args.get('next')
        if not next_url or not (next_url.startswith('/') and not next_url.startswith('//')):
            ref = request.referrer
            if ref:
                ref_parsed = urlparse(ref)
                if not ref_parsed.netloc or ref_parsed.netloc == request.host:
                    next_url = ref_parsed.path
                    if ref_parsed.query:
                        next_url += f'?{ref_parsed.query}'
            if not next_url or not (next_url.startswith('/') and not next_url.startswith('//')):
                next_url = url_for('documents.dashboard')

        resp = make_response(redirect(next_url))
        resp.set_cookie('netdocvault_lang', lang, max_age=365 * 24 * 3600, samesite='Lax')
        return resp

    # Backward compatibility redirects for old URLs
    @app.route('/documents/<path:subpath>')
    def legacy_documents_redirect(subpath):
        return redirect(f'/dokumen/{subpath}', code=301)

    @app.route('/admin/<path:subpath>')
    def legacy_admin_redirect(subpath):
        prefix = app.config.get('ADMIN_URL_PREFIX', '/management')
        return redirect(f'{prefix}/{subpath}', code=301)

    # Error handlers
    @app.errorhandler(403)
    def forbidden(e):
        return render_template('errors/403.html'), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def internal_error(e):
        db.session.rollback()
        return render_template('errors/500.html'), 500

    # Ensure tables and seed data exist ONLY for brand-new empty databases (outside test suite)
    if not app.testing:
        with app.app_context():
            try:
                from sqlalchemy import inspect
                inspector = inspect(db.engine)
                if not inspector.has_table('users'):
                    db.create_all()
                    from seed import seed_initial_data
                    seed_initial_data()
                    if not inspector.has_table('alembic_version'):
                        from flask_migrate import stamp
                        stamp()
            except Exception as e:
                app.logger.warning(f"Initial DB bootstrap check skipped or failed: {e}")

    return app
