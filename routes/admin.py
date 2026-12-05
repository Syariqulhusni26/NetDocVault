from flask import Blueprint, render_template, redirect, url_for, request, flash, abort, jsonify
from flask_login import login_required, current_user
from flask_babel import gettext as _
from models import db, User, Category, Document, Permission, RolePermission, UserPermission, CategoryAccess
from services.audit import log_action, get_filtered_logs, get_audit_summary_stats
from services.permissions import (
    permission_required,
    get_permission_matrix,
    get_grouped_permission_matrix,
    get_user_access_summary,
)

admin_bp = Blueprint('admin', __name__)


# ── Riwayat (Audit Log Global) ──────────────────────────────────────────

@admin_bp.route('/riwayat')
@login_required
@permission_required('view_audit_log')
def audit_log():
    page = request.args.get('page', 1, type=int)
    user_id = request.args.get('user_id', '')
    action = request.args.get('action', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    pagination = get_filtered_logs(
        user_id=user_id if user_id else None,
        action=action if action else None,
        date_from=date_from if date_from else None,
        date_to=date_to if date_to else None,
        page=page,
        per_page=20,
    )

    all_users = User.query.order_by(User.username).all()
    stats = get_audit_summary_stats()

    return render_template('admin/audit_log.html',
                           logs=pagination.items,
                           pagination=pagination,
                           users=all_users,
                           stats=stats,
                           filter_user_id=user_id,
                           filter_action=action,
                           filter_date_from=date_from,
                           filter_date_to=date_to)


# ── User Management ──────────────────────────────────────────────────────

@admin_bp.route('/pengguna')
@login_required
@permission_required('manage_users')
def users():
    all_users = User.query.order_by(User.created_at.desc()).all()
    return render_template('admin/users.html', users=all_users)


@admin_bp.route('/pengguna/add', methods=['POST'])
@login_required
@permission_required('manage_users')
def add_user():
    username = request.form.get('username', '').strip()
    full_name = request.form.get('full_name', '').strip()
    password = request.form.get('password', '')
    role = request.form.get('role', 'user')

    if not username or not full_name or not password:
        flash(_('Semua kolom wajib diisi.'), 'error')
        return redirect(url_for('admin.users'))

    if User.query.filter_by(username=username).first():
        flash(_('Username sudah digunakan. Pilih username lain.'), 'error')
        return redirect(url_for('admin.users'))

    if role not in ('admin', 'user'):
        role = 'user'

    clearance_default = 3 if role == 'admin' else 1
    try:
        clearance_level = int(request.form.get('clearance_level', clearance_default))
        clearance_level = max(0, min(3, clearance_level))
    except (TypeError, ValueError):
        clearance_level = clearance_default

    user = User(
        username=username,
        full_name=full_name,
        role=role,
        is_active=True,
        must_change_password=True,
        clearance_level=clearance_level,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    log_action(current_user.id, 'user_change',
               detail=f'Tambah pengguna baru: {username} ({role})',
               ip_address=request.remote_addr)

    flash(_('Pengguna "%(username)s" berhasil didaftarkan.', username=username), 'success')
    return redirect(url_for('admin.users'))


@admin_bp.route('/pengguna/<public_id>/toggle', methods=['POST'])
@login_required
@permission_required('manage_users')
def toggle_user(public_id):
    user = User.query.filter_by(public_id=public_id).first()
    if not user and public_id.isdigit():
        user = db.session.get(User, int(public_id))

    if not user:
        abort(404)

    if user.id == current_user.id:
        flash(_('Anda tidak dapat menonaktifkan akun yang sedang aktif digunakan.'), 'error')
        return redirect(url_for('admin.users'))

    user.is_active = not user.is_active
    db.session.commit()

    status_str = _('diaktifkan') if user.is_active else _('dinonaktifkan')
    log_action(current_user.id, 'user_change',
               detail=f'User {user.username} {status_str}',
               ip_address=request.remote_addr)

    flash(_('Pengguna "%(username)s" berhasil %(status)s.', username=user.username, status=status_str), 'success')
    return redirect(url_for('admin.users'))


@admin_bp.route('/pengguna/<public_id>/reset-password', methods=['POST'])
@login_required
@permission_required('manage_users')
def reset_password(public_id):
    user = User.query.filter_by(public_id=public_id).first()
    if not user and public_id.isdigit():
        user = db.session.get(User, int(public_id))

    if not user:
        abort(404)

    user.set_password('password123')
    user.must_change_password = True
    db.session.commit()

    log_action(current_user.id, 'user_change',
               detail=f'Reset password pengguna: {user.username}',
               ip_address=request.remote_addr)

    flash(_('Password "%(username)s" berhasil direset ke "password123" dan wajib diganti saat login berikutnya.', username=user.username), 'success')
    return redirect(url_for('admin.users'))


# ── Category Management ──────────────────────────────────────────────────

@admin_bp.route('/kategori')
@login_required
@permission_required('manage_categories')
def categories():
    all_categories = Category.query.order_by(Category.name).all()
    return render_template('admin/categories.html', categories=all_categories)


@admin_bp.route('/kategori/add', methods=['POST'])
@login_required
@permission_required('manage_categories')
def add_category():
    name = request.form.get('name', '').strip()

    if not name:
        flash(_('Nama kategori wajib diisi.'), 'error')
        return redirect(url_for('admin.categories'))

    if Category.query.filter_by(name=name).first():
        flash(_('Kategori tersebut sudah terdaftar.'), 'error')
        return redirect(url_for('admin.categories'))

    category = Category(name=name)
    db.session.add(category)
    db.session.commit()

    log_action(current_user.id, 'category_change',
               detail=f'Tambah kategori dokumen: {name}',
               ip_address=request.remote_addr)

    flash(_('Kategori "%(name)s" berhasil ditambahkan.', name=name), 'success')
    return redirect(url_for('admin.categories'))


@admin_bp.route('/kategori/<int:id>/delete', methods=['POST'])
@login_required
@permission_required('manage_categories')
def delete_category(id):
    category = db.session.get(Category, id)
    if not category:
        abort(404)

    doc_count = Document.query.filter_by(category_id=category.id, is_deleted=False).count()
    if doc_count > 0:
        flash(_('Kategori "%(name)s" tidak dapat dihapus karena masih menampung %(count)d dokumen aktif.', name=category.name, count=doc_count), 'error')
        return redirect(url_for('admin.categories'))

    name = category.name
    db.session.delete(category)
    db.session.commit()

    log_action(current_user.id, 'category_change',
               detail=f'Hapus kategori dokumen: {name}',
               ip_address=request.remote_addr)

    flash(_('Kategori "%(name)s" berhasil dihapus.', name=name), 'success')
    return redirect(url_for('admin.categories'))


# ── Permissions Matrix Management ────────────────────────────────────────

@admin_bp.route('/hak-akses')
@login_required
@permission_required('manage_permissions')
def permissions():
    matrix, roles = get_permission_matrix()
    grouped_matrix = get_grouped_permission_matrix()
    all_users = User.query.order_by(User.is_active.desc(), User.full_name.asc()).all()
    user_rows = get_user_access_summary(all_users)
    all_categories = Category.query.order_by(Category.name).all()

    # User overrides
    overrides = UserPermission.query.all()

    return render_template('admin/permissions.html',
                           matrix=matrix,
                           grouped_matrix=grouped_matrix,
                           roles=roles,
                           users=all_users,
                           user_rows=user_rows,
                           categories=all_categories,
                           overrides=overrides)
