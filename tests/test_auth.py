def test_login_success(client):
    res = client.post('/auth/login', data={'username': 'admin', 'password': 'AdminBNCT!2026'}, follow_redirects=True)
    assert res.status_code == 200
    assert b'Dashboard' in res.data or b'Dokumen' in res.data


def test_login_invalid_password(client):
    res = client.post('/auth/login', data={'username': 'admin', 'password': 'wrongpassword'}, follow_redirects=True)
    assert res.status_code == 200
    assert b'Username atau password tidak sesuai' in res.data


def test_logout(user_client):
    res = user_client.post('/auth/logout', follow_redirects=True)
    assert res.status_code == 200
    assert b'Masuk ke Vault' in res.data


def test_change_password(user_client):
    res = user_client.post('/auth/change-password', data={
        'current_password': 'StafBNCT!2026',
        'new_password': 'NewPassword!2026',
        'confirm_password': 'NewPassword!2026'
    }, follow_redirects=True)
    assert res.status_code == 200
    assert b'Password Anda berhasil diganti' in res.data


def test_avatar_upload(user_client):
    from PIL import Image
    import io
    img = Image.new('RGB', (120, 120), color='navy')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)

    res = user_client.post('/auth/upload-avatar', data={
        'avatar': (buf, 'profile.png')
    }, content_type='multipart/form-data', follow_redirects=True)
    assert res.status_code == 200
    assert b'Foto profil berhasil diperbarui' in res.data
    assert b'avatarCropPreview' in res.data
