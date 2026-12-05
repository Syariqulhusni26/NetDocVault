def test_admin_can_access_management(admin_client):
    res = admin_client.get('/management/pengguna')
    assert res.status_code == 200
    assert b'Daftar Pengguna Sistem' in res.data


def test_user_denied_management_returns_404(user_client):
    # Security requirement: denied access must return 404 to hide resource existence
    res = user_client.get('/management/pengguna')
    assert res.status_code == 404


def test_user_can_access_documents(user_client):
    res = user_client.get('/dokumen/')
    assert res.status_code == 200
    assert b'Dokumen &amp; Konfigurasi' in res.data or b'Dokumen' in res.data


def test_permission_override_denial(app, client):
    # Give user explicit denial override on upload_document
    with app.app_context():
        from models import User, Permission, UserPermission, db
        u = User.query.filter_by(username='staf.it').first()
        p = Permission.query.filter_by(code='upload_document').first()
        db.session.add(UserPermission(user_id=u.id, permission_id=p.id, override='deny'))
        db.session.commit()

    # Login as staf.it
    client.post('/auth/login', data={'username': 'staf.it', 'password': 'StafBNCT!2026'}, follow_redirects=True)
    res = client.get('/dokumen/upload')
    # Must be 404 because override denies upload
    assert res.status_code == 404


def test_permissions_page_and_user_modal_bulk_api(app, admin_client):
    """Test redesigned /management/hak-akses page, user detail JSON, bulk save + alias sync, and lockout guard."""
    from models import User, AuditLog

    page_res = admin_client.get('/management/hak-akses')
    assert page_res.status_code == 200
    assert b'Atur Hak Akses' in page_res.data
    assert b'userAccessModal' in page_res.data

    with app.app_context():
        staf = User.query.filter_by(username='staf.it').first()
        adm = User.query.filter_by(username='admin').first()
        staf_id = staf.id
        adm_id = adm.id

    detail_res = admin_client.get(f'/api/permissions/user/{staf_id}')
    assert detail_res.status_code == 200
    payload = detail_res.get_json()
    assert payload['status'] == 'success'
    assert payload['user']['username'] == 'staf.it'
    assert len(payload['groups']) >= 3

    save_res = admin_client.post('/api/permissions/user/bulk', json={
        'user_id': staf_id,
        'clearance_level': 2,
        'overrides': {
            'upload_document': 'deny',
            'ai.kelola': 'allow',
        },
    })
    assert save_res.status_code == 200
    sdata = save_res.get_json()
    assert sdata['summary']['allow_count'] == 1
    assert sdata['summary']['deny_count'] == 1
    assert sdata['summary']['clearance_level'] == 2

    with app.app_context():
        from models import db, User, AuditLog
        staf = db.session.get(User, staf_id)
        assert staf.clearance_level == 2
        assert staf.has_permission('ai.kelola') is True
        assert staf.has_permission('upload_document') is False
        assert staf.has_permission('dokumen.upload') is False
        assert AuditLog.query.filter_by(action='permission_change').count() >= 1

    # Sole active admin cannot lock themselves out
    lock_res = admin_client.post('/api/permissions/user/bulk', json={
        'user_id': adm_id,
        'overrides': {'manage_permissions': 'deny'},
    })
    assert lock_res.status_code == 400


def test_user_access_api_denied_for_non_admin(user_client):
    assert user_client.get('/management/hak-akses').status_code == 404
    assert user_client.get('/api/permissions/user/1').status_code == 404
    assert user_client.post('/api/permissions/user/bulk', json={'user_id': 1, 'overrides': {}}).status_code == 404
