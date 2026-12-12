import json
from datetime import datetime

from werkzeug.security import check_password_hash

from shiftapp.routes.admin import collect_valid_dates


def test_collect_valid_dates_skips_weekends_and_holidays():
    # 2026-04-29 昭和の日、5/2-5/3 土日、5/4 みどりの日、5/5 こどもの日、5/6 振替休日
    dates = collect_valid_dates(datetime(2026, 4, 27), datetime(2026, 5, 6))
    assert dates == ['2026-04-27', '2026-04-28', '2026-04-30', '2026-05-01']


def test_user_role_cannot_use_admin_pages(client, login):
    login('user1')
    assert client.get('/settings').headers['Location'] == '/'
    assert client.get('/register_users').headers['Location'] == '/'
    for path in ('/admin/update_role', '/admin/change_userid', '/admin/delete_user'):
        assert client.post(path, json={}).status_code == 403, path


def test_admin_cannot_manage_users_but_can_open_settings(client, login):
    login('admin1')
    assert client.get('/settings').status_code == 200
    assert client.get('/register_users').status_code == 302
    assert client.post('/admin/delete_user', json={'username': 'user1'}).status_code == 403


def test_update_period_saves_weekdays(client, login, fake_db):
    login('admin1')
    res = client.post('/settings', data={'action': 'update_period',
                                         'start_date': '2026-04-27', 'end_date': '2026-05-01'})
    assert '募集期間を更新しました' in res.get_data(as_text=True)
    assert json.loads(fake_db.tables['settings'][0]['valid_dates']) == [
        '2026-04-27', '2026-04-28', '2026-04-30', '2026-05-01']


def test_update_period_rejects_bad_input(client, login, fake_db):
    login('admin1')
    before = fake_db.tables['settings'][0]['valid_dates']
    for start, end, message in [('2026-05-01', '2026-04-01', '開始日より後'),
                                ('abc', '2026-04-01', '形式'),
                                ('2020-01-01', '2026-01-01', '最長')]:
        res = client.post('/settings', data={'action': 'update_period', 'start_date': start, 'end_date': end})
        assert res.status_code == 200 and message in res.get_data(as_text=True)
    assert fake_db.tables['settings'][0]['valid_dates'] == before


def test_add_and_remove_time_slot(client, login, fake_db):
    login('admin1')
    client.post('/settings', data={'action': 'add_slot', 'new_slot': '9:00-10:00'})
    assert json.loads(fake_db.tables['settings'][0]['time_slots']) == ['7:30-8:30', '8:00-9:00', '9:00-10:00']
    res = client.post('/settings', data={'action': 'add_slot', 'new_slot': '9:00-10:00'})
    assert 'すでに登録' in res.get_data(as_text=True)
    client.post('/settings', data={'action': 'remove_slot', 'slot_index': '0'})
    assert json.loads(fake_db.tables['settings'][0]['time_slots']) == ['8:00-9:00', '9:00-10:00']
    # 不正なインデックスでも落ちない
    assert client.post('/settings', data={'action': 'remove_slot', 'slot_index': 'x'}).status_code == 200
    assert client.post('/settings', data={'action': 'remove_slot', 'slot_index': '99'}).status_code == 200


def test_register_user(client, login, fake_db):
    login('owner1')
    res = client.post('/register_users', data={'username': 'newbie', 'password': 'pw12345', 'role': 'user'})
    assert '登録しました' in res.get_data(as_text=True)
    created = fake_db.user('newbie')
    assert created['password'] != 'pw12345' and check_password_hash(created['password'], 'pw12345')


def test_register_user_validation(client, login, fake_db):
    login('owner1')
    count = len(fake_db.tables['users'])
    cases = [({'username': 'user1', 'password': 'x', 'role': 'user'}, '既に登録'),
             ({'username': 'a', 'password': 'x', 'role': 'superuser'}, '正しく入力'),
             ({'username': '', 'password': 'x', 'role': 'user'}, '正しく入力'),
             ({'username': 'a', 'password': '', 'role': 'user'}, '正しく入力')]
    for data, message in cases:
        assert message in client.post('/register_users', data=data).get_data(as_text=True)
    assert len(fake_db.tables['users']) == count


def test_register_page_does_not_leak_password_hashes(client, login, fake_db):
    login('owner1')
    page = client.get('/register_users').get_data(as_text=True)
    assert 'scrypt:' not in page and 'pbkdf2:' not in page


def test_update_role(client, login, fake_db):
    login('owner1')
    assert client.post('/admin/update_role', json={'username': 'user1', 'role': 'admin'}).status_code == 200
    assert fake_db.user('user1')['role'] == 'admin'
    assert client.post('/admin/update_role', json={'username': 'user1', 'role': 'root'}).status_code == 400
    assert client.post('/admin/update_role', json={'username': 'owner1', 'role': 'user'}).status_code == 400
    assert fake_db.user('owner1')['role'] == 'owner'


def test_change_userid(client, login, fake_db):
    login('owner1')
    assert client.post('/admin/change_userid', json={'old_username': 'user1', 'new_username': 'user2'}).status_code == 400
    assert client.post('/admin/change_userid', json={'old_username': 'user1', 'new_username': ''}).status_code == 400
    assert client.post('/admin/change_userid', json={'old_username': 'user1', 'new_username': 'renamed'}).status_code == 200
    assert fake_db.user('renamed')


def test_delete_user_removes_their_shifts(client, login, fake_db):
    fake_db.tables['shifts'] = [{'id': 1, 'username': 'user1'}, {'id': 2, 'username': 'user2'}]
    login('owner1')
    assert client.post('/admin/delete_user', json={'username': 'owner1'}).status_code == 400
    assert client.post('/admin/delete_user', json={'username': 'user1'}).status_code == 200
    assert [u['username'] for u in fake_db.tables['users']].count('user1') == 0
    assert [s['id'] for s in fake_db.tables['shifts']] == [2]
