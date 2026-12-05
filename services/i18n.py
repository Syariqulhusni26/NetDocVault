import math
from datetime import datetime, timezone
from flask import request, current_app, session
from flask_login import current_user
from flask_babel import get_locale, gettext as _, ngettext

SUPPORTED_LANGUAGES = ['id', 'en']
DEFAULT_LANGUAGE = 'id'

CATEGORY_TRANSLATIONS = {
    'Policy': {
        'id': 'Kebijakan (Policy)',
        'en': 'Policy'
    },
    'SOP': {
        'id': 'Prosedur Operasional (SOP)',
        'en': 'SOP (Standard Operating Procedure)'
    },
    'Runbook': {
        'id': 'Runbook',
        'en': 'Runbook'
    },
    'Config Network': {
        'id': 'Konfigurasi Jaringan',
        'en': 'Network Configuration'
    },
    'Lainnya': {
        'id': 'Lainnya',
        'en': 'Other'
    }
}

ACTION_TRANSLATIONS = {
    'login': {
        'id': 'Login',
        'en': 'Sign In'
    },
    'logout': {
        'id': 'Logout',
        'en': 'Sign Out'
    },
    'upload': {
        'id': 'Upload Dokumen',
        'en': 'Upload Document'
    },
    'update': {
        'id': 'Update Versi',
        'en': 'Update Version'
    },
    'download': {
        'id': 'Unduh Dokumen',
        'en': 'Download Document'
    },
    'delete': {
        'id': 'Hapus Dokumen',
        'en': 'Delete Document'
    },
    'rollback': {
        'id': 'Rollback Versi',
        'en': 'Rollback Version'
    },
    'user_change': {
        'id': 'Perubahan Pengguna',
        'en': 'User Modification'
    },
    'password_change': {
        'id': 'Ganti Kata Sandi',
        'en': 'Password Change'
    },
    'permission_change': {
        'id': 'Perubahan Hak Akses',
        'en': 'Permission Change'
    },
    'category_change': {
        'id': 'Perubahan Kategori',
        'en': 'Category Modification'
    },
    'ai.query': {
        'id': 'Pertanyaan Asisten AI',
        'en': 'AI Assistant Query'
    },
    'ai.refused': {
        'id': 'Penolakan Asisten AI',
        'en': 'AI Assistant Refusal'
    },
    'ai.error': {
        'id': 'Error Asisten AI',
        'en': 'AI Assistant Error'
    },
    'ai.feedback': {
        'id': 'Umpan Balik AI',
        'en': 'AI Feedback'
    },
    'ai.reindex': {
        'id': 'Reindex Dokumen AI',
        'en': 'AI Document Reindex'
    },
    'ai.settings_changed': {
        'id': 'Perubahan Pengaturan AI',
        'en': 'AI Settings Change'
    }
}

PERMISSION_TRANSLATIONS = {
    'view_dashboard': {
        'name': {'id': 'Lihat Dashboard', 'en': 'View Dashboard'},
        'desc': {'id': 'Akses melihat halaman ringkasan dan statistik dashboard',
                 'en': 'Access to view dashboard overview and system statistics'}
    },
    'view_documents': {
        'name': {'id': 'Lihat Dokumen', 'en': 'View Documents'},
        'desc': {'id': 'Akses melihat daftar dan detail seluruh dokumen jaringan',
                 'en': 'Access to view list and details of network documents'}
    },
    'upload_document': {
        'name': {'id': 'Upload Dokumen', 'en': 'Upload Document'},
        'desc': {'id': 'Dapat mengunggah dokumen baru (versi 1)',
                 'en': 'Ability to upload new documents (version 1)'}
    },
    'update_version': {
        'name': {'id': 'Update Versi', 'en': 'Update Version'},
        'desc': {'id': 'Dapat memperbarui versi dokumen yang sudah ada',
                 'en': 'Ability to update versions of existing documents'}
    },
    'download_document': {
        'name': {'id': 'Download Dokumen', 'en': 'Download Document'},
        'desc': {'id': 'Dapat mengunduh file dokumen pada setiap iterasi versi',
                 'en': 'Ability to download document files for each version iteration'}
    },
    'diff_view': {
        'name': {'id': 'Lihat Diff', 'en': 'View Diff'},
        'desc': {'id': 'Dapat membandingkan perbedaan baris antar versi dokumen/konfigurasi',
                 'en': 'Ability to compare line differences between versions of documents/configs'}
    },
    'rollback_version': {
        'name': {'id': 'Rollback Versi', 'en': 'Rollback Version'},
        'desc': {'id': 'Dapat memulihkan dokumen ke versi terdahulu sebagai versi aktif baru',
                 'en': 'Ability to restore previous document versions as a new active version'}
    },
    'delete_document': {
        'name': {'id': 'Hapus Dokumen', 'en': 'Delete Document'},
        'desc': {'id': 'Dapat menghapus dokumen secara soft-delete dari vault',
                 'en': 'Ability to soft-delete documents from the vault'}
    },
    'view_audit_log': {
        'name': {'id': 'Lihat Audit Log', 'en': 'View Audit Log'},
        'desc': {'id': 'Akses melihat rekap log aktivitas seluruh pengguna sistem',
                 'en': 'Access to view system-wide activity and audit log'}
    },
    'manage_users': {
        'name': {'id': 'Kelola Pengguna', 'en': 'Manage Users'},
        'desc': {'id': 'Dapat menambah, mengubah status, dan mereset password staf IT',
                 'en': 'Ability to add, modify status, and reset passwords for IT staff'}
    },
    'manage_categories': {
        'name': {'id': 'Kelola Kategori', 'en': 'Manage Categories'},
        'desc': {'id': 'Dapat mengelola kategori pengarsipan dokumen',
                 'en': 'Ability to manage document archive categories'}
    },
    'manage_permissions': {
        'name': {'id': 'Kelola Hak Akses', 'en': 'Manage Access Control'},
        'desc': {'id': 'Dapat mengubah matriks izin per peran dan hak akses khusus per user',
                 'en': 'Ability to modify role permission matrix and custom user permissions'}
    },
    'export_audit_log': {
        'name': {'id': 'Ekspor Audit Log', 'en': 'Export Audit Log'},
        'desc': {'id': 'Dapat mengekspor data audit log ke file format CSV',
                 'en': 'Ability to export audit log records to CSV files'}
    },
    'bypass_category_restrictions': {
        'name': {'id': 'Akses Seluruh Kategori', 'en': 'Bypass Category Restrictions'},
        'desc': {'id': 'Dapat mengakses seluruh dokumen tanpa batasan kategori khusus',
                 'en': 'Ability to access all documents without category restrictions'}
    },
    'ai.gunakan': {
        'name': {'id': 'Gunakan Asisten AI', 'en': 'Use AI Assistant'},
        'desc': {'id': 'Dapat mengajukan pertanyaan dan berkonsultasi ke Asisten AI Dokumen sesuai hak akses dokumen',
                 'en': 'Ability to ask questions to the AI Document Assistant within authorized documents'}
    },
    'ai.lihat_riwayat_sendiri': {
        'name': {'id': 'Lihat Riwayat AI Sendiri', 'en': 'View Own AI History'},
        'desc': {'id': 'Dapat melihat dan mengelola riwayat percakapan Asisten AI milik sendiri',
                 'en': 'Ability to view and manage own AI Assistant conversation history'}
    },
    'ai.kelola': {
        'name': {'id': 'Kelola Asisten AI', 'en': 'Manage AI Assistant'},
        'desc': {'id': 'Dapat mengakses halaman status, pengaturan, reindex, dan pemantauan antrean AI',
                 'en': 'Ability to access AI status, settings, reindex controls, and queue monitoring'}
    },
    'ai.lihat_semua_riwayat': {
        'name': {'id': 'Lihat Semua Riwayat AI', 'en': 'View All AI History'},
        'desc': {'id': 'Dapat meninjau daftar pertanyaan tidak terjawab dan menghapus riwayat percakapan AI',
                 'en': 'Ability to review unanswered questions and delete AI conversation logs'}
    }
}


def select_locale():
    """
    Select active locale according to priority:
    1) Logged-in user preference (users.language)
    2) Language cookie (netdocvault_lang)
    3) Accept-Language browser header
    4) DEFAULT_LANGUAGE config ('id')
    """
    valid_langs = current_app.config.get('LANGUAGES', SUPPORTED_LANGUAGES) if current_app else SUPPORTED_LANGUAGES

    # 1) Logged-in user
    try:
        if current_user and current_user.is_authenticated and hasattr(current_user, 'language') and current_user.language:
            if current_user.language in valid_langs:
                return current_user.language
    except Exception:
        pass

    # 2) Cookie
    cookie_lang = request.cookies.get('netdocvault_lang') or request.cookies.get('language')
    if cookie_lang and cookie_lang in valid_langs:
        return cookie_lang

    # 3) Accept-Language header
    try:
        best_match = request.accept_languages.best_match(valid_langs)
        if best_match and best_match in valid_langs:
            return best_match
    except Exception:
        pass

    # 4) Default
    return current_app.config.get('DEFAULT_LANGUAGE', DEFAULT_LANGUAGE) if current_app else DEFAULT_LANGUAGE


def get_current_lang():
    """Returns the two-letter active language code ('id' or 'en')."""
    try:
        loc = str(get_locale())
        return 'en' if loc.startswith('en') else 'id'
    except Exception:
        return 'id'


def time_ago(dt, lang=None):
    """Returns localized relative time string (e.g. '2 jam lalu' or '2 hours ago')."""
    if not dt:
        return '-'

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    now = datetime.now(timezone.utc)
    diff = now - dt
    seconds = int(diff.total_seconds())
    if not lang:
        lang = get_current_lang()

    if seconds < 0:
        seconds = 0

    if seconds < 60:
        return 'baru saja' if lang == 'id' else 'just now'

    minutes = seconds // 60
    if minutes < 60:
        if lang == 'id':
            return f'{minutes} menit lalu'
        return '1 minute ago' if minutes == 1 else f'{minutes} minutes ago'

    hours = minutes // 60
    if hours < 24:
        if lang == 'id':
            return f'{hours} jam lalu'
        return '1 hour ago' if hours == 1 else f'{hours} hours ago'

    days = hours // 24
    if days == 1:
        return 'kemarin' if lang == 'id' else 'yesterday'
    if days < 30:
        if lang == 'id':
            return f'{days} hari lalu'
        return f'{days} days ago'

    months = days // 30
    if months < 12:
        if lang == 'id':
            return f'{months} bulan lalu'
        return '1 month ago' if months == 1 else f'{months} months ago'

    years = days // 365
    if lang == 'id':
        return f'{years} tahun lalu'
    return '1 year ago' if years == 1 else f'{years} years ago'


def format_filesize(bytes_count, lang=None):
    """Format file size with localized decimal separator."""
    if not bytes_count or bytes_count <= 0:
        return '0 B'

    units = ['B', 'KB', 'MB', 'GB', 'TB']
    i = int(math.floor(math.log(bytes_count, 1024)))
    p = math.pow(1024, i)
    s = round(bytes_count / p, 1)

    if not lang:
        lang = get_current_lang()
    # Format decimal: ID uses comma, EN uses dot
    formatted_num = f'{s:.1f}'
    if i == 0:
        formatted_num = f'{int(bytes_count)}'
    elif lang == 'id':
        formatted_num = formatted_num.replace('.', ',')

    return f'{formatted_num} {units[i]}'


def format_number(num, lang=None):
    """Format numbers with localized thousand separators (ID: 1.000, EN: 1,000)."""
    if num is None:
        return '0'
    try:
        val = int(num)
        if not lang:
            lang = get_current_lang()
        if lang == 'id':
            return f'{val:,}'.replace(',', '.')
        return f'{val:,}'
    except (ValueError, TypeError):
        return str(num)


def translate_action(action_code, lang=None):
    """Translates audit log action code into human-readable label."""
    if not lang:
        lang = get_current_lang()
    entry = ACTION_TRANSLATIONS.get(action_code)
    if entry:
        return entry.get(lang, entry.get('id', action_code))
    return action_code.replace('_', ' ').title()


def translate_category(cat_name, lang=None):
    """Translates system category name or returns admin category as is."""
    if not lang:
        lang = get_current_lang()
    entry = CATEGORY_TRANSLATIONS.get(cat_name)
    if entry:
        return entry.get(lang, cat_name)
    return cat_name


def translate_permission_name(code, default_name='', lang=None):
    """Translates permission name by code."""
    if not lang:
        lang = get_current_lang()
    entry = PERMISSION_TRANSLATIONS.get(code)
    if entry and 'name' in entry:
        return entry['name'].get(lang, default_name or code)
    return default_name or code


def translate_permission_desc(code, default_desc='', lang=None):
    """Translates permission description by code."""
    if not lang:
        lang = get_current_lang()
    entry = PERMISSION_TRANSLATIONS.get(code)
    if entry and 'desc' in entry:
        return entry['desc'].get(lang, default_desc)
    return default_desc


def get_js_translations(lang=None):
    """
    Returns client-side UI translations dictionary for the active language.
    Passed to frontend in a <script type="application/json" id="i18n-data"> block.
    """
    if not lang:
        lang = get_current_lang()

    catalog = {
        'id': {
            'common.cancel': 'Batal',
            'common.confirm': 'Konfirmasi',
            'common.save': 'Simpan',
            'common.delete': 'Hapus',
            'common.close': 'Tutup',
            'common.copied': 'Disalin!',
            'common.copy_failed': 'Gagal menyalin hash.',
            'common.search_placeholder': 'Cari...',
            'common.loading': 'Memuat...',
            'common.just_now': 'baru saja',
            'chart.updates': 'Pembaruan',
            'chart.uploads': 'Dokumen Baru',
            'chart.versions': 'Update Versi',
            'chart.total_activity': 'Total Aktivitas',
            'chart.day_mon': 'Sen',
            'chart.day_tue': 'Sel',
            'chart.day_wed': 'Rab',
            'chart.day_thu': 'Kam',
            'chart.day_fri': 'Jum',
            'chart.day_sat': 'Sab',
            'chart.day_sun': 'Min',
            'validation.required': 'Bagian ini wajib diisi.',
            'validation.password_too_short': 'Kata sandi minimal 8 karakter.',
            'validation.password_mismatch': 'Konfirmasi kata sandi tidak cocok.',
            'validation.file_too_large': 'Ukuran file melebihi batas 25 MB.',
            'validation.file_extension_invalid': 'Ekstensi file tidak didukung.',
            'validation.change_note_required': 'Catatan perubahan wajib diisi untuk setiap update.',
            'toast.lang_changed': 'Bahasa diubah ke Indonesia',
            'toast.theme_changed': 'Tema tampilan diperbarui',
            'toast.copied_hash': 'Hash SHA-256 berhasil disalin ke clipboard',
            'toast.upload_progress': 'Sedang mengunggah berkas...',
            'modal.delete_title': 'Konfirmasi Hapus Dokumen',
            'modal.delete_confirm': 'Apakah Anda yakin ingin menghapus dokumen ini?',
            'modal.rollback_title': 'Konfirmasi Rollback Versi',
            'modal.rollback_confirm': 'Apakah Anda yakin ingin memulihkan versi ini menjadi versi aktif baru?',
            'diff.additions': 'baris ditambah',
            'diff.deletions': 'baris dihapus',
            'diff.identical': 'Tidak ada perbedaan baris antara kedua versi ini.',
            'ai.new_chat': 'Percakapan Baru',
            'ai.empty_history': 'Belum ada riwayat percakapan.',
            'ai.status_answered': 'Bersumber dari dokumen',
            'ai.status_refused': 'Tidak ditemukan di dokumen',
            'ai.status_error': 'Asisten AI sedang tidak tersedia',
            'ai.retry': 'Coba Lagi',
            'ai.cancel': 'Batalkan',
            'ai.open_doc': 'Buka dokumen',
            'ai.copy_cite': 'Salin sitasi',
            'ai.cite_copied': 'Sitasi disalin ke clipboard',
            'ai.active_ver': 'Aktif',
            'ai.outdated_ver': 'Versi saat itu: v%(ver)s, sekarang v%(cur)s',
            'ai.rendered_pdf_note': 'Halaman mengacu PDF hasil konversi',
            'ai.feedback_thanks': 'Terima kasih atas umpan balik Anda.',
            'ai.feedback_reason_prompt': 'Pilih alasan umpan balik:',
            'ai.reason_wrong_answer': 'Jawaban salah',
            'ai.reason_wrong_citation': 'Sitasi salah',
            'ai.reason_incomplete': 'Tidak lengkap',
            'ai.reason_other': 'Lainnya',
            'ai.submit_feedback': 'Kirim Umpan Balik',
            'ai.delete_conv_confirm': 'Hapus percakapan ini secara permanen?',
            'ai.char_limit_err': 'Pertanyaan melebihi batas 1000 karakter.',
            'ai.download_fallback': 'Unduh Berkas Asli',
            'ai.open_detail': 'Buka Halaman Detail',
            'ai.loading_msg': 'Mencari dokumen dan menyusun jawaban...',
            'perm.role_updated': 'Izin %(code)s untuk %(role)s berhasil diperbarui.',
            'perm.save_failed': 'Gagal memperbarui izin.',
            'perm.load_failed': 'Gagal memuat detail hak akses pengguna.',
            'perm.network_error': 'Gagal terhubung ke server.',
            'perm.summary_inherit': 'Semua mengikuti default peran.',
            'perm.summary_counts': '%(allow)d izin diizinkan • %(deny)d izin ditolak',
            'perm.role_on': 'Role: Aktif',
            'perm.role_off': 'Role: Nonaktif',
            'perm.state_inherit': 'Ikuti Role',
            'perm.state_allow': 'Izinkan',
            'perm.state_deny': 'Tolak',
            'perm.self_lock_guard': 'Tidak dapat memblokir akses manajemen pada akun sendiri.',
            'perm.no_perm_match': 'Tidak ada izin yang cocok dengan pencarian.',
            'perm.row_inherit': 'Ikuti Default Peran',
            'perm.user_saved': 'Hak akses pengguna berhasil disimpan.',
        },
        'en': {
            'common.cancel': 'Cancel',
            'common.confirm': 'Confirm',
            'common.save': 'Save',
            'common.delete': 'Delete',
            'common.close': 'Close',
            'common.copied': 'Copied!',
            'common.copy_failed': 'Failed to copy hash.',
            'common.search_placeholder': 'Search...',
            'common.loading': 'Loading...',
            'common.just_now': 'just now',
            'chart.updates': 'Updates',
            'chart.uploads': 'New Documents',
            'chart.versions': 'Version Updates',
            'chart.total_activity': 'Total Activity',
            'chart.day_mon': 'Mon',
            'chart.day_tue': 'Tue',
            'chart.day_wed': 'Wed',
            'chart.day_thu': 'Thu',
            'chart.day_fri': 'Fri',
            'chart.day_sat': 'Sat',
            'chart.day_sun': 'Sun',
            'validation.required': 'This field is required.',
            'validation.password_too_short': 'Password must be at least 8 characters.',
            'validation.password_mismatch': 'Password confirmation does not match.',
            'validation.file_too_large': 'File size exceeds maximum limit of 25 MB.',
            'validation.file_extension_invalid': 'File extension is not supported.',
            'validation.change_note_required': 'Change note is required for every update.',
            'toast.lang_changed': 'Language changed to English',
            'toast.theme_changed': 'Display theme updated',
            'toast.copied_hash': 'SHA-256 hash copied to clipboard',
            'toast.upload_progress': 'Uploading file...',
            'modal.delete_title': 'Confirm Document Deletion',
            'modal.delete_confirm': 'Are you sure you want to delete this document?',
            'modal.rollback_title': 'Confirm Version Rollback',
            'modal.rollback_confirm': 'Are you sure you want to restore this version as a new active version?',
            'diff.additions': 'lines added',
            'diff.deletions': 'lines removed',
            'diff.identical': 'No line differences between these two versions.',
            'ai.new_chat': 'New Conversation',
            'ai.empty_history': 'No conversation history yet.',
            'ai.status_answered': 'Sourced from documents',
            'ai.status_refused': 'Not found in documents',
            'ai.status_error': 'AI Assistant is currently unavailable',
            'ai.retry': 'Retry',
            'ai.cancel': 'Cancel',
            'ai.open_doc': 'Open document',
            'ai.copy_cite': 'Copy citation',
            'ai.cite_copied': 'Citation copied to clipboard',
            'ai.active_ver': 'Active',
            'ai.outdated_ver': 'Version then: v%(ver)s, now v%(cur)s',
            'ai.rendered_pdf_note': 'Pages refer to converted PDF',
            'ai.feedback_thanks': 'Thank you for your feedback.',
            'ai.feedback_reason_prompt': 'Select feedback reason:',
            'ai.reason_wrong_answer': 'Incorrect answer',
            'ai.reason_wrong_citation': 'Wrong citation',
            'ai.reason_incomplete': 'Incomplete',
            'ai.reason_other': 'Other',
            'ai.submit_feedback': 'Submit Feedback',
            'ai.delete_conv_confirm': 'Permanently delete this conversation?',
            'ai.char_limit_err': 'Question exceeds 1000 character limit.',
            'ai.download_fallback': 'Download Original File',
            'ai.open_detail': 'Open Detail Page',
            'ai.loading_msg': 'Searching documents and composing answer...',
            'perm.role_updated': 'Permission %(code)s for %(role)s updated.',
            'perm.save_failed': 'Failed to update permission.',
            'perm.load_failed': 'Failed to load user access profile.',
            'perm.network_error': 'Failed to connect to server.',
            'perm.summary_inherit': 'All follow role defaults.',
            'perm.summary_counts': '%(allow)d allowed • %(deny)d denied',
            'perm.role_on': 'Role: Enabled',
            'perm.role_off': 'Role: Disabled',
            'perm.state_inherit': 'Inherit Role',
            'perm.state_allow': 'Allow',
            'perm.state_deny': 'Deny',
            'perm.self_lock_guard': 'Cannot block management access on your own account.',
            'perm.no_perm_match': 'No permissions match your search.',
            'perm.row_inherit': 'Inherit Role Default',
            'perm.user_saved': 'User access permissions saved successfully.',
        }
    }

    return catalog.get(lang, catalog['id'])
