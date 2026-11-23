from functools import wraps
from flask import abort, redirect, url_for, flash
from flask_login import current_user
from models import db, User, Permission, RolePermission, UserPermission, CategoryAccess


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


def set_role_permission(role, perm_code, enabled):
    """Enable or disable a permission for a role with safeguard for admin."""
    perm = Permission.query.filter_by(code=perm_code).first()
    if not perm:
        return False

    # Protection: Admin role must always retain manage_permissions, user.kelola
    if role == 'admin' and not enabled and perm_code in ('manage_permissions', 'user.kelola'):
        return False

    rp = RolePermission.query.filter_by(role=role, permission_id=perm.id).first()
    if enabled:
        if not rp:
            rp = RolePermission(role=role, permission_id=perm.id)
            db.session.add(rp)
    else:
        if rp:
            db.session.delete(rp)

    db.session.commit()
    return True


def set_user_permission_override(user_id, perm_code, override):
    """Set or remove user-level permission override ('allow', 'deny', or None).
    Safeguards: Admin cannot lock themselves out if they are the only admin.
    """
    target_user = db.session.get(User, user_id)
    if not target_user:
        return False

    # Check if target is admin and override is deny for critical permissions
    if target_user.is_admin and override == 'deny' and perm_code in ('manage_permissions', 'user.kelola'):
        # Count other active admins
        other_admins = User.query.filter_by(role='admin', is_active=True).filter(User.id != target_user.id).count()
        if other_admins == 0:
            return False  # Prevent locking out the sole admin

    perm = Permission.query.filter_by(code=perm_code).first()
    if not perm:
        return False

    up = UserPermission.query.filter_by(user_id=user_id, permission_id=perm.id).first()
    if override in ('allow', 'deny'):
        if up:
            up.override = override
        else:
            up = UserPermission(user_id=user_id, permission_id=perm.id, override=override)
            db.session.add(up)
    else:
        if up:
            db.session.delete(up)

    db.session.commit()
    return True
