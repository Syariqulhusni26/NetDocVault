from flask import Blueprint, render_template, redirect, url_for, request, flash, current_app, jsonify, abort, make_response
from flask_login import login_user, logout_user, login_required, current_user
from flask_babel import gettext as _
from models import db, User, LoginAttempt
from services.audit import log_action
from services.versioning import process_avatar

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('documents.dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        client_ip = request.remote_addr or '127.0.0.1'

        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            if not user.is_active:
                # Record login attempt
                db.session.add(LoginAttempt(username=username, ip_address=client_ip, success=False))
                db.session.commit()
                flash(_('Akun Anda telah dinonaktifkan. Hubungi administrator.'), 'error')
                return render_template('auth/login.html')

            # Record success
            db.session.add(LoginAttempt(username=username, ip_address=client_ip, success=True))
            db.session.commit()

            login_user(user, remember=True)
            log_action(user.id, 'login', ip_address=client_ip)

            if user.must_change_password:
                flash(_('Anda harus mengganti password default sebelum melanjutkan.'), 'warning')
                return redirect(url_for('auth.change_password'))

            next_page = request.args.get('next')
            # Validate next_page to prevent open redirect
            if next_page and not next_page.startswith('/'):
                next_page = None

            resp = make_response(redirect(next_page or url_for('documents.dashboard')))
            if hasattr(user, 'language') and user.language:
                resp.set_cookie('netdocvault_lang', user.language, max_age=365 * 24 * 3600, samesite='Lax')
            return resp
        else:
            # Record failed login attempt
            db.session.add(LoginAttempt(username=username, ip_address=client_ip, success=False))
            db.session.commit()
            flash(_('Username atau password tidak sesuai.'), 'error')

    return render_template('auth/login.html')


@auth_bp.route('/logout', methods=['GET', 'POST'])
@login_required
def logout():
    log_action(current_user.id, 'logout', ip_address=request.remote_addr)
    logout_user()
    flash(_('Anda telah berhasil keluar dari sistem.'), 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')

        if not current_user.check_password(current_password):
            flash(_('Password saat ini salah.'), 'error')
        elif len(new_password) < 6:
            flash(_('Password baru minimal 6 karakter.'), 'error')
        elif new_password != confirm_password:
            flash(_('Konfirmasi password tidak cocok.'), 'error')
        else:
            current_user.set_password(new_password)
            current_user.must_change_password = False
            db.session.commit()
            log_action(current_user.id, 'password_change',
                       detail='Password diperbarui oleh pengguna',
                       ip_address=request.remote_addr)
            flash(_('Password Anda berhasil diganti.'), 'success')
            return redirect(url_for('documents.dashboard'))

    return render_template('auth/change_password.html')


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        theme_preference = request.form.get('theme_preference', current_user.theme_preference)
        language = request.form.get('language', getattr(current_user, 'language', 'id'))
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')

        if full_name:
            current_user.full_name = full_name

        if theme_preference in ('system', 'light', 'dark'):
            current_user.theme_preference = theme_preference

        if language in ('id', 'en'):
            current_user.language = language

        # Handle password change if filled
        if new_password:
            current_password = request.form.get('current_password', '')
            if not current_user.check_password(current_password):
                flash(_('Password saat ini salah untuk melakukan pergantian password.'), 'error')
                return render_template('profile.html')
            if len(new_password) < 6:
                flash(_('Password baru minimal 6 karakter.'), 'error')
                return render_template('profile.html')
            if new_password != confirm_password:
                flash(_('Konfirmasi password baru tidak cocok.'), 'error')
                return render_template('profile.html')
            current_user.set_password(new_password)
            log_action(current_user.id, 'password_change',
                       detail='Password diganti melalui profil',
                       ip_address=request.remote_addr)

        db.session.commit()
        flash(_('Profil berhasil diperbarui.'), 'success')
        resp = make_response(redirect(url_for('auth.profile')))
        if language in ('id', 'en'):
            resp.set_cookie('netdocvault_lang', language, max_age=365 * 24 * 3600, samesite='Lax')
        return resp

    return render_template('profile.html')


@auth_bp.route('/profile/avatar', methods=['POST'])
@auth_bp.route('/upload-avatar', methods=['POST'])
@login_required
def upload_avatar():
    """Upload and crop user avatar photo."""
    file = request.files.get('avatar')
    if not file or file.filename == '':
        flash(_('Silakan pilih berkas gambar foto profil.'), 'error')
        return redirect(url_for('auth.profile'))

    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in current_app.config['ALLOWED_AVATAR_EXTENSIONS']:
        flash(_('Format foto profil harus JPG, PNG, atau WEBP.'), 'error')
        return redirect(url_for('auth.profile'))

    try:
        avatar_file = process_avatar(file, current_user)
        log_action(current_user.id, 'user_change',
                   detail='Foto profil diperbarui',
                   ip_address=request.remote_addr)
        flash(_('Foto profil berhasil diperbarui.'), 'success')
    except Exception as e:
        flash(_('Gagal memproses foto: %(error)s', error=str(e)), 'error')

    return redirect(url_for('auth.profile'))
