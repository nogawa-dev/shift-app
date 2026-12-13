import json
import re

import pytest
from werkzeug.security import generate_password_hash

from shiftapp import create_app, db


FAST_HASH = 'pbkdf2:sha256:1000'  # テストを速くするため軽いハッシュを使う


class FakeDB:
    """Supabase の代わりに使う、メモリ上の簡易DB（db.select/insert/update/delete と同じ引数）。"""

    def __init__(self):
        self.fail = False
        self._next_id = 1
        self.tables = {
            'users': [
                {'username': 'owner1', 'password': generate_password_hash('ownerpw', method=FAST_HASH), 'role': 'owner',
                 'last_name': 'オーナー', 'email': 'owner@example.com'},
                {'username': 'admin1', 'password': generate_password_hash('adminpw', method=FAST_HASH), 'role': 'admin',
                 'last_name': '管理', 'email': ''},
                {'username': 'user1', 'password': generate_password_hash('userpw', method=FAST_HASH), 'role': 'user',
                 'last_name': '山田', 'email': 'user1@example.com'},
                {'username': 'user2', 'password': generate_password_hash('userpw', method=FAST_HASH), 'role': 'user',
                 'last_name': '佐藤', 'email': ''},
                {'username': 'legacy', 'password': 'plainpw', 'role': 'user',
                 'last_name': '旧', 'email': ''},
            ],
            'shifts': [],
            'settings': [{
                'id': 1,
                'valid_dates': json.dumps(['2026-04-15', '2026-04-16']),
                'time_slots': json.dumps(['7:30-8:30', '8:00-9:00']),
            }],
        }

    def _check(self):
        if self.fail:
            raise db.DBError('simulated outage')

    @staticmethod
    def _match(row, filters):
        return all(str(row.get(k)) == str(v) for k, v in (filters or {}).items())

    def _project(self, row, columns):
        out = dict(row)
        if 'users(' in columns:
            owner = next((u for u in self.tables['users'] if u['username'] == row['username']), None)
            out['users'] = {'last_name': owner['last_name']} if owner else None
        if not columns.startswith('*'):
            wanted = [c for c in re.split(r',(?![^(]*\))', columns) if '(' not in c]
            out = {c: out.get(c) for c in wanted}
        return out

    def select(self, table, columns='*', filters=None, order=None, limit=None):
        self._check()
        rows = [self._project(r, columns) for r in self.tables[table] if self._match(r, filters)]
        return rows[:limit] if limit is not None else rows

    def insert(self, table, rows):
        self._check()
        rows = rows if isinstance(rows, list) else [rows]
        for row in rows:
            row = dict(row)
            if table == 'shifts':
                row['id'] = self._next_id
                self._next_id += 1
            self.tables[table].append(row)
        return rows

    def update(self, table, values, filters):
        self._check()
        assert filters, 'update には filters が必要'
        hit = [r for r in self.tables[table] if self._match(r, filters)]
        for r in hit:
            r.update(values)
        return hit

    def delete(self, table, filters):
        self._check()
        assert filters, 'delete には filters が必要'
        hit = [r for r in self.tables[table] if self._match(r, filters)]
        self.tables[table] = [r for r in self.tables[table] if r not in hit]
        return hit

    def user(self, username):
        return next(u for u in self.tables['users'] if u['username'] == username)


class TestConfig:
    SECRET_KEY = 'test-secret'
    SUPABASE_URL = 'https://example.supabase.co'
    SUPABASE_KEY = 'test-key'
    SMTP_HOST = 'localhost'
    SMTP_PORT = 25
    SMTP_USER = ''
    SMTP_PASSWORD = ''
    IS_VERCEL = False
    DEBUG = False


@pytest.fixture
def fake_db(monkeypatch):
    fake = FakeDB()
    for name in ('select', 'insert', 'update', 'delete'):
        monkeypatch.setattr(db, name, getattr(fake, name))
    return fake


@pytest.fixture
def app(fake_db):
    app = create_app(TestConfig())
    app.config['TESTING'] = True
    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def login(client):
    """login('user1') でそのユーザーとしてログイン済みにする（セッションを直接作る）。"""
    def _login(username, role=None, last_name='名前'):
        roles = {'owner1': 'owner', 'admin1': 'admin'}
        with client.session_transaction() as s:
            s['user_name'] = username
            s['role'] = role or roles.get(username, 'user')
            s['last_name'] = last_name
        return client
    return _login


@pytest.fixture
def sent_mail(monkeypatch):
    """送信されたメールの (宛先, コード) を記録する。"""
    sent = []
    monkeypatch.setattr('shiftapp.routes.auth.send_otp_email',
                        lambda to, code, purpose=None: sent.append((to, code)) or True)
    return sent
