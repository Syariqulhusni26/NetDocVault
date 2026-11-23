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
