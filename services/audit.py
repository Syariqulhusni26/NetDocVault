import csv
import io
from datetime import datetime, timedelta, timezone
from sqlalchemy import desc, func
from models import db, AuditLog, User, Document, DocumentVersion, LoginAttempt
from services.i18n import get_current_lang, translate_action


def utc_now():
    return datetime.now(timezone.utc)


def log_action(user_id, action, document_id=None, version_id=None, detail='', ip_address=''):
    """Record an audit log entry in the database."""
    entry = AuditLog(
        user_id=user_id,
        action=action,
        document_id=document_id,
        version_id=version_id,
        detail=detail,
        ip_address=ip_address,
        created_at=utc_now(),
    )
    db.session.add(entry)
    db.session.commit()


def get_recent_activities(limit=10):
    """Get the most recent audit log entries with user info."""
    return (AuditLog.query
            .join(User, AuditLog.user_id == User.id, isouter=True)
            .order_by(desc(AuditLog.created_at))
            .limit(limit)
            .all())


def get_filtered_logs(user_id=None, action=None, date_from=None, date_to=None,
                      page=1, per_page=20):
    """Get filtered and paginated audit logs."""
    query = AuditLog.query.order_by(desc(AuditLog.created_at))

    if user_id:
        try:
            query = query.filter(AuditLog.user_id == int(user_id))
        except (ValueError, TypeError):
            pass

    if action:
        query = query.filter(AuditLog.action == action)

    if date_from:
        if isinstance(date_from, str):
            try:
                date_from = datetime.strptime(date_from, '%Y-%m-%d')
            except ValueError:
                date_from = None
        if date_from:
            query = query.filter(AuditLog.created_at >= date_from)

    if date_to:
        if isinstance(date_to, str):
            try:
                date_to = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
            except ValueError:
                date_to = None
        if date_to:
            query = query.filter(AuditLog.created_at < date_to)

    return query.paginate(page=page, per_page=per_page, error_out=False)


def get_weekly_update_count():
    """Get count of document updates in the last 7 days."""
    week_ago = utc_now() - timedelta(days=7)
    return AuditLog.query.filter(
        AuditLog.action.in_(['upload', 'update', 'rollback']),
        AuditLog.created_at >= week_ago
    ).count()


def get_daily_update_counts(days=7):
    """Get update counts per day for the last N days."""
    result = []
    today = utc_now().date()
    for i in range(days - 1, -1, -1):
        day = today - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
        day_end = day_start + timedelta(days=1)
        count = AuditLog.query.filter(
            AuditLog.action.in_(['upload', 'update', 'rollback']),
            AuditLog.created_at >= day_start,
            AuditLog.created_at < day_end
        ).count()
        result.append({
            'date': day.strftime('%d/%m'),
            'iso_date': day.isoformat(),
            'count': count
        })
    return result


def get_audit_summary_stats():
    """Summary stats for the Riwayat (Audit Log) page."""
    total_activities = AuditLog.query.count()

    # Updates this month
    start_of_month = utc_now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_updates = AuditLog.query.filter(
        AuditLog.action.in_(['upload', 'update', 'rollback']),
        AuditLog.created_at >= start_of_month
    ).count()

    # Documents needing review (> 90 days not updated)
    ninety_days_ago = utc_now() - timedelta(days=90)
    stale_docs_count = (Document.query.filter_by(is_deleted=False)
                        .outerjoin(DocumentVersion, Document.current_version_id == DocumentVersion.id)
                        .filter(
                            db.or_(
                                DocumentVersion.uploaded_at < ninety_days_ago,
                                DocumentVersion.uploaded_at.is_(None)
                            )
                        ).count())

    # Most active user
    top_user_row = (db.session.query(
        AuditLog.user_id, func.count(AuditLog.id).label('cnt')
    ).filter(AuditLog.user_id.isnot(None))
     .group_by(AuditLog.user_id)
     .order_by(desc('cnt'))
     .first())

    top_user = None
    if top_user_row:
        user_obj = db.session.get(User, top_user_row[0])
        if user_obj:
            top_user = {
                'name': user_obj.full_name,
                'count': top_user_row[1]
            }

    # Most frequent action
    top_action_row = (db.session.query(
        AuditLog.action, func.count(AuditLog.id).label('cnt')
    ).group_by(AuditLog.action)
     .order_by(desc('cnt'))
     .first())

    top_action = None
    if top_action_row:
        dummy = AuditLog(action=top_action_row[0])
        top_action = {
            'action': dummy.action_label,
            'count': top_action_row[1]
        }

    return {
        'total_activities': total_activities,
        'month_updates': month_updates,
        'stale_docs_count': stale_docs_count,
        'top_user': top_user,
        'top_action': top_action
    }


def get_top_contributors(limit=5):
    """Get top contributors by document uploads/updates."""
    rows = (db.session.query(
        AuditLog.user_id, func.count(AuditLog.id).label('cnt')
    ).filter(
        AuditLog.user_id.isnot(None),
        AuditLog.action.in_(['upload', 'update', 'rollback'])
    ).group_by(AuditLog.user_id)
     .order_by(desc('cnt'))
     .limit(limit)
     .all())

    contributors = []
    for user_id, count in rows:
        user = db.session.get(User, user_id)
        if user:
            contributors.append({
                'user': user,
                'count': count
            })
    return contributors


def get_heatmap_data(weeks=12):
    """Generate daily activity matrix for the last N weeks."""
    now = utc_now().date()
    total_days = weeks * 7
    start_date = now - timedelta(days=total_days - 1)
    start_dt = datetime.combine(start_date, datetime.min.time()).replace(tzinfo=timezone.utc)

    logs = AuditLog.query.filter(AuditLog.created_at >= start_dt).all()
    counts_by_date = {}
    for log in logs:
        d = log.created_at.date()
        counts_by_date[d] = counts_by_date.get(d, 0) + 1

    grid = []
    for day_offset in range(total_days):
        current = start_date + timedelta(days=day_offset)
        cnt = counts_by_date.get(current, 0)
        level = 0
        if cnt == 1:
            level = 1
        elif 2 <= cnt <= 3:
            level = 2
        elif 4 <= cnt <= 6:
            level = 3
        elif cnt > 6:
            level = 4
        grid.append({
            'date': current.isoformat(),
            'count': cnt,
            'level': level
        })
    return grid


def get_weekly_hourly_matrix(week_offset=0):
    """Generate day x hour activity matrix for current or offset week.
    Returns:
      days: list of 7 days with date, name, is_today, total_count, hours (0..23 counts)
      today_activities: list of recent activities for today
      max_count: peak hourly count
    """
    now = utc_now()
    # Monday of the target week
    start_of_week = (now - timedelta(days=now.weekday()) + timedelta(weeks=week_offset)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    end_of_week = start_of_week + timedelta(days=7)

    logs = (AuditLog.query
            .filter(AuditLog.created_at >= start_of_week, AuditLog.created_at < end_of_week)
            .all())

    lang = get_current_lang()
    if lang == 'en':
        day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        week_label = f"Week of {start_of_week.strftime('%d %b %Y')}"
    else:
        day_names = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']
        week_label = f"Minggu {start_of_week.strftime('%d %b %Y')}"

    days = []
    max_count = 0

    for i in range(7):
        current_day = start_of_week + timedelta(days=i)
        is_today = (current_day.date() == now.date())
        hourly = [0] * 24

        for log in logs:
            if log.created_at.date() == current_day.date():
                hour = log.created_at.hour
                hourly[hour] += 1
                if hourly[hour] > max_count:
                    max_count = hourly[hour]

        days.append({
            'name': day_names[i],
            'date': current_day.strftime('%d/%m'),
            'iso_date': current_day.date().isoformat(),
            'is_today': is_today,
            'total': sum(hourly),
            'hours': hourly
        })

    # Activities for today
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_activities = (AuditLog.query
                        .filter(AuditLog.created_at >= today_start)
                        .order_by(desc(AuditLog.created_at))
                        .limit(5)
                        .all())

    return {
        'days': days,
        'today_activities': today_activities,
        'max_count': max_count or 1,
        'week_label': f"{start_of_week.strftime('%d %b')} - {(end_of_week - timedelta(days=1)).strftime('%d %b %Y')}"
    }


def get_admin_security_stats():
    """Stats for admin widgets: 7-day login attempts and stale documents (>90d)."""
    week_ago = utc_now() - timedelta(days=7)

    # 7-day logins
    success_logins = LoginAttempt.query.filter_by(success=True).filter(LoginAttempt.created_at >= week_ago).count()
    failed_logins = LoginAttempt.query.filter_by(success=False).filter(LoginAttempt.created_at >= week_ago).count()

    # Documents not updated in > 90 days
    ninety_days_ago = utc_now() - timedelta(days=90)
    stale_docs = (Document.query.filter_by(is_deleted=False)
                  .outerjoin(DocumentVersion, Document.current_version_id == DocumentVersion.id)
                  .filter(
                      db.or_(
                          DocumentVersion.uploaded_at < ninety_days_ago,
                          DocumentVersion.uploaded_at.is_(None)
                      )
                  )
                  .order_by(DocumentVersion.uploaded_at.asc().nullsfirst())
                  .limit(5)
                  .all())

    return {
        'success_logins': success_logins,
        'failed_logins': failed_logins,
        'stale_docs': stale_docs
    }


def export_logs_csv(user_id=None, action=None, date_from=None, date_to=None):
    """Export filtered audit logs to CSV string."""
    query = AuditLog.query.order_by(desc(AuditLog.created_at))
    if user_id:
        try:
            query = query.filter(AuditLog.user_id == int(user_id))
        except (ValueError, TypeError):
            pass
    if action:
        query = query.filter(AuditLog.action == action)
    if date_from:
        query = query.filter(AuditLog.created_at >= date_from)
    if date_to:
        query = query.filter(AuditLog.created_at < date_to)

    logs = query.all()

    lang = get_current_lang()
    output = io.StringIO()
    writer = csv.writer(output)

    if lang == 'en':
        writer.writerow(['ID', 'Time (UTC)', 'Username', 'Full Name', 'Action', 'Document ID', 'Detail', 'IP Address'])
    else:
        writer.writerow(['ID', 'Waktu (UTC)', 'Username', 'Nama Lengkap', 'Aksi', 'Dokumen ID', 'Detail', 'IP Address'])

    for log in logs:
        username = log.user.username if log.user else ('System' if lang == 'en' else 'Sistem')
        fullname = log.user.full_name if log.user else ('System' if lang == 'en' else 'Sistem')
        action_text = translate_action(log.action)
        writer.writerow([
            log.id,
            log.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            username,
            fullname,
            action_text,
            log.document_id or '',
            log.detail or '',
            log.ip_address or ''
        ])

    return output.getvalue()
