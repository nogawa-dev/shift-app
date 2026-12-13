"""db.py 自体のテスト（HTTP層を差し替えて、組み立てたリクエストを確認する）。

conftest の fake_db は db の関数を丸ごと差し替えるので、ここでは使わず本物の db を検証する。
"""
import json

import pytest
import requests

from conftest import TestConfig
from shiftapp import create_app, db


class FakeResponse:
    def __init__(self, status=200, body=b'[]'):
        self.ok = status < 400
        self.status_code = status
        self.content = body
        self.text = body.decode()

    def json(self):
        return json.loads(self.content)


@pytest.fixture
def ctx():
    app = create_app(TestConfig())
    with app.app_context():
        yield app


@pytest.fixture
def captured(ctx, monkeypatch):
    calls = []
    monkeypatch.setattr(db._session, 'request',
                        lambda method, url, **kw: calls.append((method, url, kw)) or FakeResponse())
    return calls


def test_filter_values_go_through_params_not_the_url(captured):
    db.select('users', filters={'username': 'x&role=eq.owner'}, limit=1)
    method, url, kwargs = captured[-1]
    assert method == 'GET' and url.endswith('/rest/v1/users') and '&' not in url
    assert kwargs['params'] == {'select': '*', 'username': 'eq.x&role=eq.owner', 'limit': 1}
    assert kwargs['timeout'] == db.TIMEOUT_SECONDS


def test_writes_ask_for_the_representation_back(captured):
    db.update('users', {'role': 'admin'}, {'username': 'a'})
    method, _, kwargs = captured[-1]
    assert method == 'PATCH' and kwargs['headers']['Prefer'] == 'return=representation'
    assert kwargs['params'] == {'username': 'eq.a'} and kwargs['json'] == {'role': 'admin'}


def test_update_and_delete_refuse_to_run_without_filters(ctx):
    with pytest.raises(ValueError):
        db.update('users', {'role': 'owner'}, {})
    with pytest.raises(ValueError):
        db.delete('shifts', None)


def test_http_errors_become_dberror(ctx, monkeypatch):
    monkeypatch.setattr(db._session, 'request', lambda *a, **k: FakeResponse(500, b'oops'))
    with pytest.raises(db.DBError):
        db.select('users')


def test_network_errors_become_dberror(ctx, monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError('down')
    monkeypatch.setattr(db._session, 'request', boom)
    with pytest.raises(db.DBError):
        db.select('users')


def test_missing_credentials_raise_dberror(ctx):
    ctx.config['APP_SETTINGS'].SUPABASE_URL = None
    with pytest.raises(db.DBError):
        db.select('users')
