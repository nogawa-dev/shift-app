from shiftapp.routes.shifts import build_events, split_time_slot


def shift(username, date='2026-04-15', slot='1. 7:30-8:30', status='未確定', **extra):
    return {'id': extra.pop('id', 1), 'username': username, 'shift_date': date, 'time_slot': slot,
            'status': status, 'memo': extra.pop('memo', ''), 'users': {'last_name': username.upper()}, **extra}


def titles(events):
    return [e['title'] for e in events]


def test_split_time_slot():
    assert split_time_slot('2. 8:00-9:00') == ('2', '8:00-9:00')
    assert split_time_slot('8:00-9:00') == ('99', '8:00-9:00')


def test_manager_sees_pending_and_confirmed():
    shifts = [shift('a', id=1), shift('b', status='確定', id=2)]
    events = build_events(shifts, 'admin', 'admin1')
    assert titles(events) == ['【未】A (7:30-8:30)', 'B (7:30-8:30)']
    assert [e['extendedProps']['status'] for e in events] == ['pending', 'confirmed']


def test_user_sees_only_own_pending_but_all_confirmed():
    shifts = [shift('me', id=1), shift('other', id=2), shift('other', status='確定', id=3, slot='2. 8:00-9:00')]
    events = build_events(shifts, 'user', 'me')
    assert titles(events) == ['【提出中】7:30-8:30', 'OTHER (8:00-9:00)']
    assert events[0]['extendedProps']['status'] == 'my_pending'


def test_duplicate_rows_are_shown_once():
    shifts = [shift('a', id=1), shift('a', id=2)]
    assert len(build_events(shifts, 'owner', 'owner1')) == 1


def test_missing_user_join_falls_back_to_username():
    row = shift('a')
    row['users'] = None
    assert titles(build_events([row], 'owner', 'x')) == ['【未】a (7:30-8:30)']


def test_api_shifts_requires_login_and_returns_events(client, login, fake_db):
    assert client.get('/api/shifts').get_json() == []
    fake_db.tables['shifts'].append(shift('user1'))
    login('user1')
    assert len(client.get('/api/shifts').get_json()) == 1


def test_submit_bulk_inserts_and_skips_already_submitted(client, login, fake_db):
    login('user1')
    body = {'shifts': {'2026-04-15': ['1. 7:30-8:30', '2. 8:00-9:00']}, 'memos': {'2026-04-15': 'メモ'}}
    res = client.post('/submit_bulk', json=body)
    assert res.get_json() == {'status': 'success', 'added': 2}
    assert len(fake_db.tables['shifts']) == 2
    assert fake_db.tables['shifts'][0]['memo'] == 'メモ'

    res = client.post('/submit_bulk', json=body)
    assert res.get_json()['added'] == 0
    assert len(fake_db.tables['shifts']) == 2


def test_submit_bulk_rejects_malformed_payload(client, login, fake_db):
    login('user1')
    for bad in [{'shifts': 'x'}, {'shifts': {'2026-04-15': 'x'}}, {'shifts': {'2026-04-15': [1]}}]:
        assert client.post('/submit_bulk', json=bad).status_code == 400
    assert fake_db.tables['shifts'] == []


def test_submit_bulk_requires_login(client):
    assert client.post('/submit_bulk', json={'shifts': {}}).status_code == 401


def test_user_can_delete_only_own_pending_shift(client, login, fake_db):
    fake_db.tables['shifts'] = [
        shift('user1', id=1), shift('user2', id=2), shift('user1', status='確定', id=3, slot='2. 8:00-9:00'),
    ]
    login('user1')
    for shift_id in (1, 2, 3):
        assert client.post('/delete_shift', json={'shift_id': shift_id}).get_json()['status'] == 'success'
    assert sorted(s['id'] for s in fake_db.tables['shifts']) == [2, 3]


def test_manager_can_approve_and_cancel(client, login, fake_db):
    fake_db.tables['shifts'] = [shift('user1', id=1)]
    login('admin1')
    res = client.post('/approve', data={'shift_id': '1'})
    assert res.status_code == 302 and fake_db.tables['shifts'][0]['status'] == '確定'
    client.post('/cancel_shift', json={'shift_id': 1})
    assert fake_db.tables['shifts'][0]['status'] == '未確定'


def test_user_cannot_approve_or_cancel(client, login, fake_db):
    fake_db.tables['shifts'] = [shift('user1', id=1)]
    login('user1')
    assert client.post('/approve', data={'shift_id': '1'}).status_code == 302
    assert client.post('/cancel_shift', json={'shift_id': 1}).status_code == 403
    assert fake_db.tables['shifts'][0]['status'] == '未確定'


def test_shift_list_page_renders_for_manager_only(client, login, fake_db):
    fake_db.tables['shifts'] = [shift('user1', id=1, memo='早め希望')]
    login('user1')
    assert client.get('/shifts').status_code == 302
    login('admin1')
    page = client.get('/shifts').get_data(as_text=True)
    assert '山田' in page and '早め希望' in page  # 表示名は users テーブルの last_name


def test_index_shows_open_dates(client, login):
    login('user1')
    page = client.get('/').get_data(as_text=True)
    assert '2026-04-15' in page and '7:30-8:30' in page


def test_db_outage_returns_502_instead_of_crashing(client, login, fake_db):
    login('user1')
    fake_db.fail = True
    res = client.get('/api/shifts')
    assert res.status_code == 502 and res.get_json()['status'] == 'error'
