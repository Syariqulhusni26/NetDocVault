import io


def test_upload_and_detail(user_client):
    file_content = b"hostname Switch-Core-BNCT\ninterface GigabitEthernet0/1\n switchport mode trunk\n"
    data = {
        'title': 'Core Switch Config',
        'category_id': '1',
        'description': 'Main Core Switch BNCT',
        'file': (io.BytesIO(file_content), 'switch-core.cfg')
    }
    res = user_client.post('/dokumen/upload', data=data, content_type='multipart/form-data', follow_redirects=True)
    assert res.status_code == 200
    assert b'Core Switch Config' in res.data
    assert b'v1' in res.data


def test_magic_byte_reject_bad_file(user_client):
    # Extension .pdf but content is not valid PDF (no %PDF- header)
    data = {
        'title': 'Fake PDF',
        'category_id': '1',
        'description': 'Malicious file',
        'file': (io.BytesIO(b'NOT A REAL PDF CONTENT'), 'exploit.pdf')
    }
    res = user_client.post('/dokumen/upload', data=data, content_type='multipart/form-data', follow_redirects=True)
    assert res.status_code == 200
    assert b'verifikasi signature gagal' in res.data or b'tidak sesuai' in res.data


def test_dashboard_rendering_and_no_orange(admin_client):
    res = admin_client.get('/dokumen/dashboard')
    assert res.status_code == 200
    assert b'Kesehatan Dokumen' in res.data
    assert b'Matriks Aktivitas' in res.data
    # Ensure no leftover orange colors
    assert b'#F2711C' not in res.data
    assert b'#DD5F0F' not in res.data
    assert b'--orange' not in res.data


def test_app_aliases(admin_client):
    res = admin_client.get('/app/dashboard', follow_redirects=True)
    assert res.status_code == 200
    assert b'Dashboard' in res.data

    res2 = admin_client.get('/app/dokumen', follow_redirects=True)
    assert res2.status_code == 200
    assert b'Daftar Dokumen' in res2.data

    res3 = admin_client.get('/app/upload', follow_redirects=True)
    assert res3.status_code == 200
    assert b'Unggah Dokumen' in res3.data
