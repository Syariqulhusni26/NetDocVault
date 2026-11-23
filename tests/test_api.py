def test_api_chart_data(user_client):
    res = user_client.get('/api/chart-data?period=7d')
    assert res.status_code == 200
    json_data = res.get_json()
    assert json_data['status'] == 'success'
    assert len(json_data['data']) == 7


def test_api_dashboard_stats(user_client):
    res = user_client.get('/api/dashboard-stats')
    assert res.status_code == 200
    json_data = res.get_json()
    assert json_data['status'] == 'success'
    assert 'total_docs' in json_data
    assert 'health_percentage' in json_data


def test_api_notifications(user_client):
    res = user_client.get('/api/notifications')
    assert res.status_code == 200
    json_data = res.get_json()
    assert json_data['status'] == 'success'


def test_api_theme_update(user_client):
    res = user_client.post('/api/theme', json={'theme': 'dark'})
    assert res.status_code == 200
    assert res.get_json()['theme'] == 'dark'
