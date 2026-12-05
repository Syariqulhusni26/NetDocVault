import os
import json
from datetime import datetime, timedelta
from flask import (Blueprint, render_template, redirect, url_for, request,
                   flash, send_from_directory, abort, current_app, jsonify)
from flask_login import login_required, current_user
from flask_babel import gettext as _
from models import db, Document, DocumentVersion, Category, User, DocChunk, IngestionJob
from services.versioning import allowed_file, validate_magic_bytes, save_new_version, rollback_to_version
from services.diff import can_diff, generate_diff
from services.audit import (log_action, get_recent_activities,
                             get_weekly_update_count, get_daily_update_counts,
                             get_top_contributors, get_heatmap_data,
                             get_weekly_hourly_matrix, get_admin_security_stats,
                             utc_now)
from services.permissions import permission_required, get_accessible_document_ids
from app.ai.config import CLASSIFICATION_LEVELS
from app.ai.security import user_can_access_classification

documents_bp = Blueprint('documents', __name__, url_prefix='/dokumen')


@documents_bp.route('/dashboard')
@login_required
@permission_required('view_dashboard')
def dashboard():
    total_docs = Document.query.filter_by(is_deleted=False).count()
    weekly_updates = get_weekly_update_count()
    total_versions = DocumentVersion.query.count()
    active_users = User.query.filter_by(is_active=True).count()
    recent_activities = get_recent_activities(8)
    chart_data = get_daily_update_counts(7)
    top_contributors = get_top_contributors(5)
    heatmap_grid = get_heatmap_data(weeks=12)

    # Weekly percentage change calculation
    now = utc_now()
    fourteen_days_ago = now - timedelta(days=14)
    seven_days_ago = now - timedelta(days=7)
    prev_weekly_updates = DocumentVersion.query.filter(
        DocumentVersion.uploaded_at >= fourteen_days_ago,
        DocumentVersion.uploaded_at < seven_days_ago
    ).count()
    if prev_weekly_updates > 0:
        weekly_diff = round(((weekly_updates - prev_weekly_updates) / prev_weekly_updates) * 100)
        weekly_change_text = f"{'+' if weekly_diff >= 0 else ''}{weekly_diff}% " + _('vs minggu lalu')
    else:
        weekly_change_text = _("+100% vs minggu lalu") if weekly_updates > 0 else _("Stabil vs minggu lalu")

    # Calculate document health % (docs updated in last 90 days)
    ninety_days_ago = now - timedelta(days=90)
    updated_recently = Document.query.filter_by(is_deleted=False).join(
        DocumentVersion, Document.current_version_id == DocumentVersion.id
    ).filter(DocumentVersion.uploaded_at >= ninety_days_ago).count()
    health_percentage = 100
    if total_docs > 0:
        health_percentage = min(100, max(10, round((updated_recently / total_docs) * 100)))

    # Weekly Hourly Matrix (7 days x 24 hours)
    hourly_matrix = get_weekly_hourly_matrix()

    # Admin Security Widgets (7-day logins & stale documents)
    admin_security = get_admin_security_stats() if current_user.role == 'admin' else None

    # Recent change notes preview
    recent_versions = (DocumentVersion.query
                      .filter(DocumentVersion.change_note != '')
                      .order_by(DocumentVersion.uploaded_at.desc())
                      .limit(5)
                      .all())

    categories = Category.query.order_by(Category.name).all()

    return render_template('dashboard.html',
                           total_docs=total_docs,
                           weekly_updates=weekly_updates,
                           weekly_change_text=weekly_change_text,
                           total_versions=total_versions,
                           active_users=active_users,
                           health_percentage=health_percentage,
                           recent_activities=recent_activities,
                           recent_versions=recent_versions,
                           top_contributors=top_contributors,
                           categories=categories,
                           heatmap_grid=heatmap_grid,
                           hourly_matrix=hourly_matrix,
                           admin_security=admin_security,
                           chart_data=json.dumps(chart_data))


@documents_bp.route('/')
@login_required
@permission_required('view_documents')
def list_documents():
    page = request.args.get('page', 1, type=int)
    q = request.args.get('q', '').strip()
    category_id = request.args.get('category_id', '', type=str)
    view_mode = request.args.get('view', 'cards').lower()  # 'cards' or 'table'

    accessible_ids = get_accessible_document_ids(current_user)
    if not accessible_ids:
        query = Document.query.filter(db.false())
    else:
        query = Document.query.filter(Document.id.in_(accessible_ids))

    if q:
        search = f'%{q}%'
        query = query.filter(
            db.or_(Document.title.ilike(search), Document.description.ilike(search))
        )

    if category_id:
        try:
            query = query.filter(Document.category_id == int(category_id))
        except ValueError:
            pass

    # Order by latest version upload date
    query = query.outerjoin(DocumentVersion,
                            Document.current_version_id == DocumentVersion.id) \
                 .order_by(DocumentVersion.uploaded_at.desc().nullslast(),
                           Document.created_at.desc())

    pagination = query.paginate(page=page, per_page=12, error_out=False)
    categories = Category.query.order_by(Category.name).all()

    return render_template('documents/list.html',
                           documents=pagination.items,
                           pagination=pagination,
                           categories=categories,
                           q=q,
                           category_id=category_id,
                           view_mode=view_mode)


@documents_bp.route('/upload', methods=['GET', 'POST'])
@login_required
@permission_required('upload_document')
def upload():
    # Only show categories user is allowed to access
    all_categories = Category.query.order_by(Category.name).all()
    categories = [c for c in all_categories if current_user.can_access_category(c.id)]

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        category_id = request.form.get('category_id', type=int)
        description = request.form.get('description', '').strip()
        file = request.files.get('file')

        if not title:
            flash(_('Judul dokumen wajib diisi.'), 'error')
            return render_template('documents/upload.html', categories=categories)

        if not category_id or not current_user.can_access_category(category_id):
            flash(_('Kategori tidak valid atau Anda tidak memiliki akses.'), 'error')
            return render_template('documents/upload.html', categories=categories)

        if not file or file.filename == '':
            flash(_('Berkas dokumen wajib dipilih.'), 'error')
            return render_template('documents/upload.html', categories=categories)

        if not allowed_file(file.filename):
            flash(_('Tipe file tidak diizinkan. Periksa ekstensi file.'), 'error')
            return render_template('documents/upload.html', categories=categories)

        if not validate_magic_bytes(file, file.filename):
            flash(_('Konten file tidak sesuai dengan ekstensinya (verifikasi signature gagal).'), 'error')
            return render_template('documents/upload.html', categories=categories)

        classification = request.form.get('classification', 'internal').strip().lower()
        if classification not in CLASSIFICATION_LEVELS:
            classification = 'internal'
        ai_indexable_raw = request.form.get('ai_indexable')
        if ai_indexable_raw is not None:
            ai_indexable = ai_indexable_raw.lower() in ('1', 'true', 'on', 'yes')
        else:
            ai_indexable = (classification != 'rahasia')

        # Create document with UUID public_id
        doc = Document(
            title=title,
            description=description,
            category_id=category_id,
            created_by=current_user.id,
            classification=classification,
            ai_indexable=ai_indexable,
        )
        db.session.add(doc)
        db.session.flush()

        # Save initial version 1
        version = save_new_version(doc, file, 'Versi awal', current_user)

        log_action(current_user.id, 'upload',
                   document_id=doc.id, version_id=version.id,
                   detail=f'Upload dokumen baru: {title}',
                   ip_address=request.remote_addr)

        flash(_('Dokumen "%(title)s" berhasil diunggah.', title=title), 'success')
        return redirect(url_for('documents.detail', public_id=doc.public_id))

    return render_template('documents/upload.html', categories=categories)


@documents_bp.route('/<public_id>')
@login_required
@permission_required('view_documents')
def detail(public_id):
    # Lookup by public_id or integer fallback
    doc = Document.query.filter_by(public_id=public_id).first()
    if not doc and public_id.isdigit():
        doc = db.session.get(Document, int(public_id))
        if doc:
            return redirect(url_for('documents.detail', public_id=doc.public_id), code=301)

    if not doc or (doc.is_deleted and not current_user.is_admin):
        abort(404)

    if not current_user.can_access_category(doc.category_id):
        abort(404)

    versions = doc.versions.order_by(DocumentVersion.version_number.desc()).all()

    ai_index_status = 'not_indexed'
    ai_latest_job = None
    if not doc.ai_indexable or doc.is_deleted:
        ai_index_status = 'excluded'
    elif doc.current_version_id:
        active_chunk_cnt = DocChunk.query.filter_by(
            document_id=doc.id,
            version_id=doc.current_version_id,
            is_active=True,
        ).count()
        ai_latest_job = (
            IngestionJob.query.filter_by(version_id=doc.current_version_id)
            .order_by(IngestionJob.id.desc())
            .first()
        )
        if active_chunk_cnt > 0:
            ai_index_status = 'indexed'
        elif ai_latest_job:
            ai_index_status = ai_latest_job.status  # queued / processing / failed / no_text / skipped

    return render_template('documents/detail.html',
                           document=doc,
                           versions=versions,
                           ai_index_status=ai_index_status,
                           ai_latest_job=ai_latest_job)


@documents_bp.route('/<public_id>/update-version', methods=['GET', 'POST'])
@login_required
@permission_required('update_version')
def update_version(public_id):
    doc = Document.query.filter_by(public_id=public_id).first()
    if not doc and public_id.isdigit():
        doc = db.session.get(Document, int(public_id))

    if not doc or doc.is_deleted:
        abort(404)

    if not current_user.can_access_category(doc.category_id):
        abort(404)

    if request.method == 'POST':
        file = request.files.get('file')
        change_note = request.form.get('change_note', '').strip()

        if not file or file.filename == '':
            flash(_('Berkas file baru wajib dipilih.'), 'error')
            return render_template('documents/update_version.html', document=doc)

        if not allowed_file(file.filename):
            flash(_('Tipe file tidak diizinkan.'), 'error')
            return render_template('documents/update_version.html', document=doc)

        if not validate_magic_bytes(file, file.filename):
            flash(_('Konten file tidak valid atau rusak.'), 'error')
            return render_template('documents/update_version.html', document=doc)

        if not change_note:
            flash(_('Catatan perubahan wajib diisi untuk setiap pembaruan versi.'), 'error')
            return render_template('documents/update_version.html', document=doc)

        # Direct update without admin approval per spec section A
        version = save_new_version(doc, file, change_note, current_user)

        log_action(current_user.id, 'update',
                   document_id=doc.id, version_id=version.id,
                   detail=f'Update ke v{version.version_number}: {change_note}',
                   ip_address=request.remote_addr)

        flash(_('Dokumen berhasil diperbarui ke versi %(ver)s.', ver=version.version_number), 'success')
        return redirect(url_for('documents.detail', public_id=doc.public_id))

    return render_template('documents/update_version.html', document=doc)


@documents_bp.route('/download/<version_public_id>')
@login_required
@permission_required('download_document')
def download(version_public_id):
    version = DocumentVersion.query.filter_by(public_id=version_public_id).first()
    if not version and version_public_id.isdigit():
        version = db.session.get(DocumentVersion, int(version_public_id))

    if not version:
        abort(404)

    doc = version.document
    if doc.is_deleted and not current_user.is_admin:
        abort(404)

    if not current_user.can_access_category(doc.category_id):
        abort(404)

    log_action(current_user.id, 'download',
               document_id=doc.id, version_id=version.id,
               detail=f'Download {doc.title} v{version.version_number}',
               ip_address=request.remote_addr)

    upload_folder = current_app.config['UPLOAD_FOLDER']
    return send_from_directory(upload_folder, version.file_path,
                               as_attachment=True,
                               download_name=version.original_filename)


@documents_bp.route('/<public_id>/view/<version_public_id>')
@login_required
@permission_required('view_documents')
def view_version(public_id, version_public_id):
    """Authorized inline document/PDF viewer endpoint (supports citation #page=N)."""
    doc = Document.query.filter_by(public_id=public_id).first()
    if not doc:
        abort(404)
    if doc.is_deleted and not current_user.is_admin:
        abort(404)
    if not current_user.can_access_category(doc.category_id):
        abort(404)
    if not user_can_access_classification(current_user, doc.classification):
        abort(404)

    version = DocumentVersion.query.filter_by(public_id=version_public_id, document_id=doc.id).first()
    if not version:
        abort(404)

    upload_folder = current_app.config['UPLOAD_FOLDER']
    if version.render_pdf_path:
        rendered_abs = os.path.join(upload_folder, version.render_pdf_path)
        if os.path.exists(rendered_abs):
            return send_from_directory(
                upload_folder,
                version.render_pdf_path,
                as_attachment=False,
                mimetype='application/pdf',
            )

    ext = version.original_filename.rsplit('.', 1)[-1].lower() if '.' in version.original_filename else ''
    mime = 'application/pdf' if ext == 'pdf' else ('text/plain; charset=utf-8' if ext in ('txt', 'cfg', 'conf', 'yaml', 'yml', 'json', 'log', 'ini') else None)
    return send_from_directory(
        upload_folder,
        version.file_path,
        as_attachment=False,
        mimetype=mime,
    )


@documents_bp.route('/<public_id>/delete', methods=['POST'])
@login_required
@permission_required('delete_document')
def delete(public_id):
    doc = Document.query.filter_by(public_id=public_id).first()
    if not doc and public_id.isdigit():
        doc = db.session.get(Document, int(public_id))

    if not doc:
        abort(404)

    doc.is_deleted = True
    db.session.commit()

    try:
        from app.ai.ingestion.triggers import deactivate_document_index_safe
        deactivate_document_index_safe(doc)
    except Exception:
        pass

    log_action(current_user.id, 'delete',
               document_id=doc.id,
               detail=f'Soft delete dokumen: {doc.title}',
               ip_address=request.remote_addr)

    flash(_('Dokumen "%(title)s" berhasil dihapus.', title=doc.title), 'success')
    return redirect(url_for('documents.list_documents'))


@documents_bp.route('/<public_id>/diff')
@login_required
@permission_required('diff_view')
def diff_view(public_id):
    doc = Document.query.filter_by(public_id=public_id).first()
    if not doc and public_id.isdigit():
        doc = db.session.get(Document, int(public_id))

    if not doc or (doc.is_deleted and not current_user.is_admin):
        abort(404)

    if not current_user.can_access_category(doc.category_id):
        abort(404)

    versions = doc.versions.order_by(DocumentVersion.version_number.desc()).all()

    version_a_pid = request.args.get('version_a', '')
    version_b_pid = request.args.get('version_b', '')
    diff_mode = request.args.get('mode', 'side_by_side')

    diff_html = None
    diff_available = True
    version_a = None
    version_b = None

    if version_a_pid and version_b_pid:
        version_a = DocumentVersion.query.filter_by(public_id=version_a_pid, document_id=doc.id).first()
        if not version_a and version_a_pid.isdigit():
            version_a = db.session.get(DocumentVersion, int(version_a_pid))

        version_b = DocumentVersion.query.filter_by(public_id=version_b_pid, document_id=doc.id).first()
        if not version_b and version_b_pid.isdigit():
            version_b = db.session.get(DocumentVersion, int(version_b_pid))

        if version_a and version_b:
            if can_diff(version_a.original_filename) and can_diff(version_b.original_filename):
                upload_folder = current_app.config['UPLOAD_FOLDER']
                path_a = os.path.join(upload_folder, version_a.file_path)
                path_b = os.path.join(upload_folder, version_b.file_path)

                diff_html = generate_diff(path_a, version_a.original_filename,
                                          path_b, version_b.original_filename,
                                          mode=diff_mode)
                if diff_html is None:
                    diff_available = False
            else:
                diff_available = False

    return render_template('documents/diff.html',
                           document=doc,
                           versions=versions,
                           diff_html=diff_html,
                           diff_available=diff_available,
                           version_a=version_a,
                           version_b=version_b,
                           selected_a=version_a.public_id if version_a else '',
                           selected_b=version_b.public_id if version_b else '',
                           diff_mode=diff_mode)


@documents_bp.route('/<public_id>/rollback/<version_public_id>', methods=['POST'])
@login_required
@permission_required('rollback_version')
def rollback(public_id, version_public_id):
    doc = Document.query.filter_by(public_id=public_id).first()
    if not doc and public_id.isdigit():
        doc = db.session.get(Document, int(public_id))

    if not doc:
        abort(404)

    target_version = DocumentVersion.query.filter_by(public_id=version_public_id, document_id=doc.id).first()
    if not target_version and version_public_id.isdigit():
        target_version = db.session.get(DocumentVersion, int(version_public_id))

    if not target_version or target_version.document_id != doc.id:
        abort(404)

    new_version = rollback_to_version(doc, target_version, current_user)

    log_action(current_user.id, 'rollback',
               document_id=doc.id, version_id=new_version.id,
               detail=f'Rollback ke v{target_version.version_number}, menjadi v{new_version.version_number}',
               ip_address=request.remote_addr)

    flash(_('Berhasil melakukan rollback ke versi %(target)s (tercatat sebagai versi %(new)s).', target=target_version.version_number, new=new_version.version_number), 'success')
    return redirect(url_for('documents.detail', public_id=doc.public_id))


@documents_bp.route('/<public_id>/ai-settings', methods=['POST'])
@login_required
@permission_required('ai.kelola')
def update_ai_settings(public_id):
    doc = Document.query.filter_by(public_id=public_id).first()
    if not doc and public_id.isdigit():
        doc = db.session.get(Document, int(public_id))
    if not doc or doc.is_deleted:
        abort(404)

    new_class = request.form.get('classification', doc.classification).strip().lower()
    if new_class not in CLASSIFICATION_LEVELS:
        new_class = doc.classification

    ai_indexable = request.form.get('ai_indexable') == 'on'
    doc.classification = new_class
    doc.ai_indexable = ai_indexable
    db.session.commit()

    try:
        from app.ai.ingestion.triggers import sync_document_metadata_change_safe
        sync_document_metadata_change_safe(doc)
    except Exception:
        pass

    log_action(
        current_user.id,
        'ai.settings_changed',
        document_id=doc.id,
        detail=f'Dokumen AI: classification={new_class}, ai_indexable={ai_indexable}',
        ip_address=request.remote_addr or '',
    )
    flash(_('Pengaturan AI & klasifikasi dokumen berhasil diperbarui.'), 'success')
    return redirect(url_for('documents.detail', public_id=doc.public_id))


@documents_bp.route('/<public_id>/ai-reindex', methods=['POST'])
@login_required
@permission_required('ai.kelola')
def reindex_document(public_id):
    doc = Document.query.filter_by(public_id=public_id).first()
    if not doc and public_id.isdigit():
        doc = db.session.get(Document, int(public_id))
    if not doc or doc.is_deleted or not doc.current_version:
        abort(404)

    from app.ai.ingestion.triggers import enqueue_ingestion_job_safe
    enqueue_ingestion_job_safe(doc, doc.current_version, force_requeue=True)
    log_action(
        current_user.id,
        'ai.reindex',
        document_id=doc.id,
        version_id=doc.current_version_id,
        detail=f'Reindex manual dokumen: {doc.title} v{doc.current_version.version_number}',
        ip_address=request.remote_addr or '',
    )
    flash(_('Dokumen "%(title)s" dimasukkan ke antrean reindex AI.', title=doc.title), 'success')
    return redirect(url_for('documents.detail', public_id=doc.public_id))
