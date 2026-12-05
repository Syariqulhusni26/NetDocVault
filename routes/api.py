import json
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request, Response, abort
from flask_login import login_required, current_user
from models import db, Document, DocumentVersion, User, AuditLog, Category, LoginAttempt
from services.audit import (
    get_daily_update_counts, get_weekly_update_count,
    get_heatmap_data, export_logs_csv, utc_now
)
from services.permissions import (
    permission_required,
    set_role_permission,
    set_user_permission_override,
    get_user_access_profile,
    save_user_access_profile,
    get_user_access_summary,
)

api_bp = Blueprint('api', __name__, url_prefix='/api')


@api_bp.route('/chart-data')
@login_required
def chart_data():
    """Return daily update counts for specified period (7d, 30d, 90d)."""
    period = request.args.get('period', '7d').lower()
    days_map = {'7d': 7, '30d': 30, '90d': 90}
    days = days_map.get(period, 7)

    data = get_daily_update_counts(days=days)
    return jsonify({
        'status': 'success',
        'period': period,
        'data': data
    })


@api_bp.route('/heatmap-data')
@login_required
def heatmap():
    """Return weekly activity matrix for heatmap."""
    weeks = request.args.get('weeks', 12, type=int)
    grid = get_heatmap_data(weeks=min(weeks, 24))
    return jsonify({
        'status': 'success',
        'grid': grid
    })


@api_bp.route('/dashboard-stats')
@login_required
def dashboard_stats():
    """Return live dashboard statistics."""
    total_docs = Document.query.filter_by(is_deleted=False).count()
    total_versions = DocumentVersion.query.count()
    weekly_updates = get_weekly_update_count()
    active_users = User.query.filter_by(is_active=True).count()

    # Health gauge calculation: percentage of documents updated in the last 90 days
    ninety_days_ago = utc_now() - timedelta(days=90)
    updated_recently = Document.query.filter_by(is_deleted=False).join(
        DocumentVersion, Document.current_version_id == DocumentVersion.id
    ).filter(DocumentVersion.uploaded_at >= ninety_days_ago).count()

    health_percentage = 100
    if total_docs > 0:
        health_percentage = min(100, max(10, round((updated_recently / total_docs) * 100)))

    return jsonify({
        'status': 'success',
        'total_docs': total_docs,
        'total_versions': total_versions,
        'weekly_updates': weekly_updates,
        'active_users': active_users,
        'health_percentage': health_percentage
    })


@api_bp.route('/notifications')
@login_required
def notifications():
    """Return recent notifications for notification bell."""
    # Recent document updates
    recent_logs = (AuditLog.query
                   .filter(AuditLog.action.in_(['upload', 'update', 'rollback']))
                   .order_by(AuditLog.created_at.desc())
                   .limit(8)
                   .all())

    items = []
    for log in recent_logs:
        items.append({
            'type': 'document',
            'action': log.action_label,
            'detail': log.detail or f'{log.action_label} pada dokumen',
            'time': log.created_at.strftime('%d/%m/%Y %H:%M'),
            'iso_time': log.created_at.isoformat(),
            'user': log.user.full_name if log.user else 'System'
        })

    # For admin: check recent failed login attempts (last 24 hours)
    if current_user.is_admin:
        one_day_ago = datetime.utcnow() - timedelta(hours=24)
        failed_attempts = (LoginAttempt.query
                          .filter_by(success=False)
                          .filter(LoginAttempt.created_at >= one_day_ago)
                          .order_by(LoginAttempt.created_at.desc())
                          .limit(5)
                          .all())
        for att in failed_attempts:
            items.append({
                'type': 'security',
                'action': 'Login Gagal',
                'detail': f'Percobaan login gagal: user "{att.username}" dari IP {att.ip_address}',
                'time': att.created_at.strftime('%d/%m/%Y %H:%M'),
                'iso_time': att.created_at.isoformat(),
                'user': 'Security Alert'
            })

    # Sort combined by time descending
    items.sort(key=lambda x: x['iso_time'], reverse=True)

    return jsonify({
        'status': 'success',
        'count': len(items),
        'items': items[:10]
    })


@api_bp.route('/theme', methods=['POST'])
@login_required
def update_theme():
    """Update current user's theme preference."""
    data = request.get_json() or {}
    theme = data.get('theme', 'system')
    if theme in ('system', 'light', 'dark'):
        current_user.theme_preference = theme
        db.session.commit()
        return jsonify({'status': 'success', 'theme': theme})
    return jsonify({'status': 'error', 'message': 'Tema tidak valid'}), 400


@api_bp.route('/permissions/role', methods=['POST'])
@login_required
@permission_required('manage_permissions')
def update_role_permission():
    """Toggle a permission for a role (Admin only)."""
    data = request.get_json() or {}
    role = data.get('role')
    perm_code = data.get('perm_code')
    enabled = bool(data.get('enabled'))

    if role not in ('admin', 'user') or not perm_code:
        return jsonify({'status': 'error', 'message': 'Parameter tidak lengkap'}), 400

    # Prevent disabling manage_permissions for admin role to avoid lock-out
    if role == 'admin' and perm_code == 'manage_permissions' and not enabled:
        return jsonify({'status': 'error', 'message': 'Tidak dapat menonaktifkan izin kelola hak akses untuk Admin'}), 400

    success = set_role_permission(role, perm_code, enabled)
    if success:
        return jsonify({'status': 'success', 'role': role, 'perm_code': perm_code, 'enabled': enabled})
    return jsonify({'status': 'error', 'message': 'Izin tidak ditemukan'}), 404


@api_bp.route('/permissions/user', methods=['POST'])
@login_required
@permission_required('manage_permissions')
def update_user_permission():
    """Set user-level permission override ('allow', 'deny', or None to reset)."""
    data = request.get_json() or {}
    user_id = data.get('user_id')
    perm_code = data.get('perm_code')
    override = data.get('override')  # 'allow', 'deny', or None

    if not user_id or not perm_code:
        return jsonify({'status': 'error', 'message': 'Parameter tidak lengkap'}), 400

    success = set_user_permission_override(user_id, perm_code, override)
    if success:
        return jsonify({'status': 'success', 'user_id': user_id, 'perm_code': perm_code, 'override': override})
    return jsonify({'status': 'error', 'message': 'Gagal memperbarui izin pengguna'}), 404


@api_bp.route('/permissions/user/<int:user_id>', methods=['GET'])
@login_required
@permission_required('manage_permissions')
def get_user_permissions_detail(user_id):
    """Return grouped permission overrides and clearance details for a user."""
    profile = get_user_access_profile(user_id)
    if not profile:
        return jsonify({'status': 'error', 'message': 'Pengguna tidak ditemukan'}), 404
    return jsonify({'status': 'success', **profile})


@api_bp.route('/permissions/user/bulk', methods=['POST'])
@login_required
@permission_required('manage_permissions')
def save_user_permissions_bulk():
    """Atomically save per-user permission overrides and AI clearance level from modal."""
    data = request.get_json(silent=True) or {}
    user_id = data.get('user_id')
    overrides = data.get('overrides') or {}
    clearance_level = data.get('clearance_level')

    if not user_id or not isinstance(overrides, dict):
        return jsonify({'status': 'error', 'message': 'Parameter tidak valid'}), 400

    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return jsonify({'status': 'error', 'message': 'ID pengguna tidak valid'}), 400

    ok, msg = save_user_access_profile(
        uid,
        overrides,
        clearance_level=clearance_level,
        actor_user=current_user,
        ip_address=request.remote_addr or '',
    )
    if not ok:
        return jsonify({'status': 'error', 'message': msg}), 400

    target_user = db.session.get(User, uid)
    summary_rows = get_user_access_summary([target_user])
    row = summary_rows[0] if summary_rows else {'allow_count': 0, 'deny_count': 0, 'clearance_level': 1}

    return jsonify({
        'status': 'success',
        'user_id': uid,
        'summary': {
            'allow_count': row['allow_count'],
            'deny_count': row['deny_count'],
            'clearance_level': row['clearance_level'],
        },
    })


@api_bp.route('/export/audit-log')
@login_required
@permission_required('export_audit_log')
def export_audit():
    """Export audit log as CSV download."""
    user_id = request.args.get('user_id')
    action = request.args.get('action')
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')

    csv_data = export_logs_csv(user_id=user_id, action=action, date_from=date_from, date_to=date_to)
    filename = f"audit_log_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"

    return Response(
        csv_data,
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename={filename}'}
    )
