from datetime import datetime

from werkzeug.security import check_password_hash


def post_login(client, username, password):
    return client.post('/login', data={'username': username, 'password': password})


def test_login_success_redirects_to_top(client):
    res = post_login(client, 'user1', 'userpw')
    assert res.status_code == 302 and res.headers['Location'] == '/'


def test_login_without_display_name_goes_to_setup(client, fake_db):
    fake_db.user('user2')['last_name'] = ''
    res = post_login(client, 'user2', 'userpw')
    assert res.headers['Location'] == '/setup'


def test_login_wrong_password_or_unknown_user(client):
    for username, password in [('user1', 'bad'), ('nobody', 'x'), ('', '')]:
        res = post_login(client, username, password)
        assert res.status_code == 200
        assert 'IDかパスワードが違います' in res.get_data(as_text=True)


def test_plaintext_password_is_hashed_after_login(client, fake_db):
    res = post_login(client, 'legacy', 'plainpw')
    assert res.status_code == 302
    stored = fake_db.user('legacy')['password']
    assert stored != 'plainpw' and check_password_hash(stored, 'plainpw')


def test_pages_require_login(client):
    for path in ['/', '/calendar', '/update_email', '/setup']:
        res = client.get(path)
        assert res.status_code == 302 and res.headers['Location'] == '/login', path


def test_session_expires_after_30_minutes(client, login):
    login('user1')
    with client.session_transaction() as s:
        s['last_activity'] = datetime.now().timestamp() - 31 * 60
    res = client.get('/')
    assert res.status_code == 302 and res.headers['Location'] == '/login'
    with client.session_transaction() as s:
        assert 'user_name' not in s


def test_session_is_kept_while_active(client, login):
    login('user1')
    assert client.get('/').status_code == 200
    assert client.get('/').status_code == 200


# ---- パスワード再設定 --------------------------------------------------------

def request_reset(client, email):
    return client.post('/forgot_password', data={'stage': '1', 'email': email})


def submit_reset(client, otp, password='newpw'):
    return client.post('/forgot_password', data={'stage': '2', 'otp': otp, 'new_password': password})


def test_reset_code_is_not_readable_from_session_cookie(client, sent_mail):
    request_reset(client, 'user1@example.com')
    code = sent_mail[0][1]
    with client.session_transaction() as s:
        assert code not in repr(dict(s))
    raw_cookie = client.get_cookie('session').value
    assert code not in raw_cookie


def test_password_reset_flow(client, fake_db, sent_mail):
    request_reset(client, 'user1@example.com')
    assert sent_mail[0][0] == 'user1@example.com'
    res = submit_reset(client, sent_mail[0][1], 'brandnew')
    assert 'パスワードをリセットしました' in res.get_data(as_text=True)
    assert check_password_hash(fake_db.user('user1')['password'], 'brandnew')
    assert post_login(client, 'user1', 'brandnew').status_code == 302


def test_wrong_code_does_not_reset_password(client, fake_db, sent_mail):
    request_reset(client, 'user1@example.com')
    wrong = '000000' if sent_mail[0][1] != '000000' else '111111'
    res = submit_reset(client, wrong)
    assert '確認コードが間違っています' in res.get_data(as_text=True)
    assert check_password_hash(fake_db.user('user1')['password'], 'userpw')


def test_unregistered_email_gets_no_mail_and_same_response(client, sent_mail):
    res = request_reset(client, 'stranger@example.com')
    assert sent_mail == []
    assert '確認コードを st***@example.com に送信しました' in res.get_data(as_text=True)
    res = submit_reset(client, '123456')
    assert '確認コードが間違っています' in res.get_data(as_text=True)


def test_code_is_locked_after_too_many_attempts(client, fake_db, sent_mail):
    request_reset(client, 'user1@example.com')
    real = sent_mail[0][1]
    wrong = '000000' if real != '000000' else '111111'
    for _ in range(4):
        assert '確認コードが間違っています' in submit_reset(client, wrong).get_data(as_text=True)
    assert '上限' in submit_reset(client, wrong).get_data(as_text=True)
    # ロック後は正しいコードでも通らない
    res = submit_reset(client, real)
    assert 'セッションが切れました' in res.get_data(as_text=True)
    assert check_password_hash(fake_db.user('user1')['password'], 'userpw')


def test_expired_code_is_rejected(client, fake_db, sent_mail):
    request_reset(client, 'user1@example.com')
    with client.session_transaction() as s:
        s['reset_otp'] = {**s['reset_otp'], 'expires': datetime.now().timestamp() - 1}
    res = submit_reset(client, sent_mail[0][1])
    assert '有効期限が切れました' in res.get_data(as_text=True)
    assert check_password_hash(fake_db.user('user1')['password'], 'userpw')


def test_email_registration_flow(client, login, fake_db, sent_mail):
    login('user2')
    client.post('/update_email', data={'stage': '1', 'email': 'new@example.com'})
    assert sent_mail == [('new@example.com', sent_mail[0][1])]
    res = client.post('/update_email', data={'stage': '2', 'otp': sent_mail[0][1]})
    assert 'メールアドレスを登録しました' in res.get_data(as_text=True)
    assert fake_db.user('user2')['email'] == 'new@example.com'


def test_every_page_renders_for_the_owner(client, login, fake_db):
    login('owner1')
    for path in ['/', '/calendar', '/settings', '/register_users', '/shifts', '/update_email', '/setup', '/api/shifts']:
        assert client.get(path).status_code == 200, path
    client.get('/logout')
    for path in ['/login', '/forgot_password']:
        assert client.get(path).status_code == 200, path
