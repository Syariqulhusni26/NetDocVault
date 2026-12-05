from functools import wraps
from flask import abort, redirect, url_for, flash
from flask_login import current_user
from flask_babel import gettext as _, lazy_gettext as _l
from models import db, User, Permission, RolePermission, UserPermission, CategoryAccess, Category, Document
from services.audit import log_action


# Canonical permission grouping for tidy UI display (legacy paired aliases are synced transparently)
PERMISSION_UI_GROUPS = [
    (
        'dokumen',
        _l('Dokumen & Konfigurasi'),
        [
            'view_documents',
            'upload_document',
            'update_version',
            'download_document',
            'diff_view',
            'dokumen.lihat_riwayat',
            'rollback_version',
            'delete_document',
            'bypass_category_restrictions',
        ],
    ),
    (
        'monitoring',
        _l('Dashboard & Audit'),
        [
            'view_dashboard',
            'dashboard.lihat_statistik_lengkap',
            'view_audit_log',
            'export_audit_log',
        ],
    ),
    (
        'ai',
        _l('Asisten AI Dokumen'),
        [
            'ai.gunakan',
            'ai.lihat_riwayat_sendiri',
            'ai.kelola',
            'ai.lihat_semua_riwayat',
        ],
    ),
    (
        'admin',
        _l('Administrasi Sistem'),
        [
            'manage_users',
            'manage_categories',
            'manage_permissions',
            'profil.ubah',
        ],
    ),
]

# Paired legacy/granular codes kept synchronized when edited via Access Control UI
PERMISSION_ALIAS_PAIRS = {
    'view_dashboard': ['dashboard.lihat'],
    'dashboard.lihat': ['view_dashboard'],
    'view_documents': ['dokumen.lihat'],
    'dokumen.lihat': ['view_documents'],
    'upload_document': ['dokumen.upload'],
    'dokumen.upload': ['upload_document'],
    'update_version': ['dokumen.update_versi'],
    'dokumen.update_versi': ['update_version'],
    'download_document': ['dokumen.download'],
    'dokumen.download': ['download_document'],
    'diff_view': ['dokumen.lihat_diff'],
    'dokumen.lihat_diff': ['diff_view'],
    'rollback_version': ['dokumen.rollback'],
    'dokumen.rollback': ['rollback_version'],
    'delete_document': ['dokumen.hapus'],
    'dokumen.hapus': ['delete_document'],
    'view_audit_log': ['audit.lihat'],
    'audit.lihat': ['view_audit_log'],
    'manage_users': ['user.kelola'],
    'user.kelola': ['manage_users'],
    'manage_categories': ['kategori.kelola'],
    'kategori.kelola': ['manage_categories'],
}


def get_accessible_document_ids(user, category_id=None, document_id=None):
    """Single source of truth for document IDs accessible to a user.

    Enforces:
    - authenticated & active user
    - document not soft-deleted (is_deleted == False)
    - category access restrictions (unless user has bypass_category_restrictions)
    - optional UI/scope filters (category_id, document_id)
    """
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'is_active', False):
        return []

    query = Document.query.with_entities(Document.id).filter(Document.is_deleted.is_(False))

    if not user.has_permission('bypass_category_restrictions'):
        all_cats = Category.query.all()
        allowed_cat_ids = [c.id for c in all_cats if user.can_access_category(c.id)]
        if not allowed_cat_ids:
            return []
        query = query.filter(Document.category_id.in_(allowed_cat_ids))

    if category_id is not None:
        query = query.filter(Document.category_id == category_id)

    if document_id is not None:
        query = query.filter(Document.id == document_id)

    return [row[0] for row in query.all()]


def has_permission(user, perm_code):
    """Check if a user instance has a specific permission code."""
    if not user or not user.is_authenticated:
        return False
    return user.has_permission(perm_code)


def permission_required(perm_code):
    """Decorator to enforce permission checks on view functions.
    Returns 404 on permission denial to prevent resource enumeration.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for('auth.login'))
            if not current_user.has_permission(perm_code):
                # Per security specification: return 404 to hide resource existence
                abort(404)
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def get_permission_matrix():
    """Get the full permission matrix for all permissions and roles."""
    permissions = Permission.query.order_by(Permission.category, Permission.id).all()
    roles = ['admin', 'user']

    # Get active role permissions
    role_perms = RolePermission.query.all()
    role_perm_map = {}
    for rp in role_perms:
        role_perm_map[(rp.role, rp.permission_id)] = True

    matrix = []
    for perm in permissions:
        matrix.append({
            'permission': perm,
            'roles': {
                role: role_perm_map.get((role, perm.id), False)
                for role in roles
            }
        })

    return matrix, roles


def _expand_alias_codes(perm_code):
    """Return [perm_code] plus any paired alias codes that exist in DB."""
    codes = [perm_code]
    for alias in PERMISSION_ALIAS_PAIRS.get(perm_code, []):
        if alias not in codes:
            codes.append(alias)
    return codes


def get_grouped_permission_matrix():
    """Return canonical permissions organized by UI module groups alongside role flags."""
    perm_by_code = {p.code: p for p in Permission.query.all()}
    role_perms = RolePermission.query.all()
    role_perm_map = {(rp.role, rp.permission_id): True for rp in role_perms}

    groups = []
    seen_codes = set()
    for group_key, group_label, code_list in PERMISSION_UI_GROUPS:
        items = []
        for code in code_list:
            perm = perm_by_code.get(code)
            if not perm:
                continue
            seen_codes.add(code)
            for al in PERMISSION_ALIAS_PAIRS.get(code, []):
                seen_codes.add(al)
            items.append({
                'permission': perm,
                'roles': {
                    'user': role_perm_map.get(('user', perm.id), False),
                    'admin': role_perm_map.get(('admin', perm.id), False) or True,
                },
            })
        if items:
            groups.append({'key': group_key, 'label': group_label, 'items': items})

    # Include any custom/extra permissions not listed in PERMISSION_UI_GROUPS
    extras = [p for code, p in sorted(perm_by_code.items()) if code not in seen_codes]
    if extras:
        groups.append({
            'key': 'other',
            'label': _l('Izin Lainnya'),
            'items': [
                {
                    'permission': p,
                    'roles': {
                        'user': role_perm_map.get(('user', p.id), False),
                        'admin': role_perm_map.get(('admin', p.id), False),
                    },
                }
                for p in extras
            ],
        })

    # Re-compute exact admin boolean from RolePermission (admin defaults active unless toggled off)
    for g in groups:
        for entry in g['items']:
            pid = entry['permission'].id
            entry['roles']['admin'] = role_perm_map.get(('admin', pid), False)

    return groups


def set_role_permission(role, perm_code, enabled, sync_aliases=True):
    """Enable or disable a permission for a role with safeguard for admin."""
    perm = Permission.query.filter_by(code=perm_code).first()
    if not perm:
        return False

    # Protection: Admin role must always retain manage_permissions, user.kelola
    if role == 'admin' and not enabled and perm_code in ('manage_permissions', 'user.kelola', 'manage_users'):
        return False

    codes = _expand_alias_codes(perm_code) if sync_aliases else [perm_code]
    for code in codes:
        target_perm = Permission.query.filter_by(code=code).first()
        if not target_perm:
            continue
        rp = RolePermission.query.filter_by(role=role, permission_id=target_perm.id).first()
        if enabled:
            if not rp:
                db.session.add(RolePermission(role=role, permission_id=target_perm.id))
        else:
            if rp:
                db.session.delete(rp)

    db.session.commit()
    return True


def set_user_permission_override(user_id, perm_code, override, sync_aliases=False):
    """Set or remove user-level permission override ('allow', 'deny', or None).
    Safeguards: Admin cannot lock themselves out if they are the only admin.
    """
    target_user = db.session.get(User, user_id)
    if not target_user:
        return False

    # Check if target is admin and override is deny for critical permissions
    if target_user.is_admin and override == 'deny' and perm_code in ('manage_permissions', 'user.kelola', 'manage_users'):
        other_admins = User.query.filter_by(role='admin', is_active=True).filter(User.id != target_user.id).count()
        if other_admins == 0:
            return False  # Prevent locking out the sole admin

    perm = Permission.query.filter_by(code=perm_code).first()
    if not perm:
        return False

    codes = _expand_alias_codes(perm_code) if sync_aliases else [perm_code]
    for code in codes:
        p_obj = Permission.query.filter_by(code=code).first()
        if not p_obj:
            continue
        up = UserPermission.query.filter_by(user_id=user_id, permission_id=p_obj.id).first()
        if override in ('allow', 'deny'):
            if up:
                up.override = override
            else:
                db.session.add(UserPermission(user_id=user_id, permission_id=p_obj.id, override=override))
        else:
            if up:
                db.session.delete(up)

    db.session.commit()
    return True


def get_user_access_summary(users_list):
    """Compute per-user override counts and deduplicated canonical override badges for the table."""
    all_overrides = UserPermission.query.all()
    by_user = {}
    for ov in all_overrides:
        by_user.setdefault(ov.user_id, {})[ov.permission.code] = ov

    rows = []
    for u in users_list:
        u_ovs = by_user.get(u.id, {})
        allow_codes = set()
        deny_codes = set()
        for code, ov in u_ovs.items():
            # Normalize paired aliases to canonical code so counts aren't doubled
            canonical = code
            for _, _, c_list in PERMISSION_UI_GROUPS:
                if code in c_list:
                    canonical = code
                    break
                for cand in c_list:
                    if code in PERMISSION_ALIAS_PAIRS.get(cand, []):
                        canonical = cand
                        break
            if ov.override == 'allow':
                allow_codes.add(canonical)
            elif ov.override == 'deny':
                deny_codes.add(canonical)
        rows.append({
            'user': u,
            'allow_count': len(allow_codes),
            'deny_count': len(deny_codes),
            'clearance_level': u.clearance_level if u.clearance_level is not None else (3 if u.role == 'admin' else 1),
        })
    return rows


def get_user_access_profile(user_id):
    """Return detailed grouped permission + clearance state for a single user (for popup modal)."""
    from services.i18n import translate_permission_name, translate_permission_desc

    target_user = db.session.get(User, user_id)
    if not target_user:
        return None

    groups = get_grouped_permission_matrix()
    user_ovs = {
        ov.permission.code: ov.override
        for ov in UserPermission.query.filter_by(user_id=target_user.id).all()
    }

    serialized_groups = []
    for grp in groups:
        grp_items = []
        for entry in grp['items']:
            p = entry['permission']
            # Role default: admin has all permissions by default unless explicitly unchecked (or implicit admin default)
            role_default = bool(entry['roles'].get(target_user.role, False))
            if target_user.role == 'admin' and not role_default:
                # Match User.has_permission behavior: admin has default True
                role_default = True

            # Check canonical or paired alias override
            ov_val = user_ovs.get(p.code)
            if ov_val is None:
                for alias in PERMISSION_ALIAS_PAIRS.get(p.code, []):
                    if alias in user_ovs:
                        ov_val = user_ovs[alias]
                        break

            effective = True if ov_val == 'allow' else (False if ov_val == 'deny' else role_default)
            grp_items.append({
                'code': p.code,
                'name': translate_permission_name(p.code, p.name),
                'description': translate_permission_desc(p.code, p.description),
                'role_default': role_default,
                'override': ov_val,  # 'allow' | 'deny' | None
                'effective': effective,
            })
        serialized_groups.append({
            'key': grp['key'],
            'label': str(grp['label']),
            'items': grp_items,
        })

    return {
        'user': {
            'id': target_user.id,
            'public_id': target_user.public_id,
            'username': target_user.username,
            'full_name': target_user.full_name,
            'role': target_user.role,
            'is_active': target_user.is_active,
            'clearance_level': target_user.clearance_level if target_user.clearance_level is not None else (3 if target_user.role == 'admin' else 1),
        },
        'groups': serialized_groups,
    }


def save_user_access_profile(user_id, overrides_map, clearance_level=None, actor_user=None, ip_address=''):
    """Atomically apply batch user permission overrides + optional clearance_level."""
    target_user = db.session.get(User, user_id)
    if not target_user:
        return False, 'Pengguna tidak ditemukan.'

    other_active_admins = (
        User.query.filter_by(role='admin', is_active=True)
        .filter(User.id != target_user.id)
        .count()
    )

    # Guard critical admin permissions against self/sole-admin lockout
    for perm_code, ov_val in (overrides_map or {}).items():
        if ov_val == 'deny' and perm_code in ('manage_permissions', 'user.kelola', 'manage_users'):
            if target_user.is_admin and (other_active_admins == 0 or (actor_user and actor_user.id == target_user.id)):
                return False, 'Tidak dapat memblokir izin manajemen hak akses/pengguna untuk admin ini.'

    valid_perms = {p.code: p for p in Permission.query.all()}
    for perm_code, ov_val in (overrides_map or {}).items():
        if perm_code not in valid_perms:
            continue
        norm_val = ov_val if ov_val in ('allow', 'deny') else None
        for code in _expand_alias_codes(perm_code):
            p_obj = valid_perms.get(code)
            if not p_obj:
                continue
            existing = UserPermission.query.filter_by(user_id=target_user.id, permission_id=p_obj.id).first()
            if norm_val in ('allow', 'deny'):
                if existing:
                    existing.override = norm_val
                else:
                    db.session.add(UserPermission(user_id=target_user.id, permission_id=p_obj.id, override=norm_val))
            else:
                if existing:
                    db.session.delete(existing)

    if clearance_level is not None:
        try:
            lvl = max(0, min(3, int(clearance_level)))
            target_user.clearance_level = lvl
        except (TypeError, ValueError):
            pass

    db.session.commit()

    if actor_user:
        log_action(
            actor_user.id,
            'permission_change',
            detail=f'Update hak akses pengguna @{target_user.username} (clearance={target_user.clearance_level})',
            ip_address=ip_address,
        )

    return True, 'OK'
