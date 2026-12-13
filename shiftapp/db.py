"""Supabase(PostgREST)への薄いクライアント。

URLを文字列連結で組み立てると、ユーザー入力に含まれる `&` や `.` でクエリを書き換えられてしまう。
値は必ず `params` 経由で渡し、requests にエンコードさせる。
"""
import requests

from flask import current_app

TIMEOUT_SECONDS = 10

_session = requests.Session()


class DBError(Exception):
    """DBへのアクセスに失敗した。"""


def _request(method, table, *, params=None, json=None, returning=False):
    cfg = current_app.config['APP_SETTINGS']
    if not cfg.SUPABASE_URL or not cfg.SUPABASE_KEY:
        raise DBError('SUPABASE_URL / SUPABASE_KEY が設定されていません')

    headers = {
        'apikey': cfg.SUPABASE_KEY,
        'Authorization': f'Bearer {cfg.SUPABASE_KEY}',
        'Content-Type': 'application/json',
    }
    if returning:
        headers['Prefer'] = 'return=representation'

    try:
        res = _session.request(
            method,
            f'{cfg.SUPABASE_URL}/rest/v1/{table}',
            headers=headers,
            params=params,
            json=json,
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException as e:
        raise DBError(f'{method} {table}: {e}') from e

    if not res.ok:
        raise DBError(f'{method} {table}: HTTP {res.status_code} {res.text[:200]}')
    return res.json() if res.content else []


def _eq_params(filters):
    return {column: f'eq.{value}' for column, value in filters.items()}


def select(table, columns='*', filters=None, order=None, limit=None):
    params = {'select': columns}
    if filters:
        params.update(_eq_params(filters))
    if order:
        params['order'] = order
    if limit is not None:
        params['limit'] = limit
    return _request('GET', table, params=params)


def insert(table, rows):
    return _request('POST', table, json=rows, returning=True)


def update(table, values, filters):
    if not filters:
        raise ValueError('update には filters が必須です（全件更新の事故防止）')
    return _request('PATCH', table, params=_eq_params(filters), json=values, returning=True)


def delete(table, filters):
    if not filters:
        raise ValueError('delete には filters が必須です（全件削除の事故防止）')
    return _request('DELETE', table, params=_eq_params(filters), returning=True)
