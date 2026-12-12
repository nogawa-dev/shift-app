"""テーブルごとのクエリ。ルート側にSupabaseの細部（テーブル名・列名）を漏らさない。"""
import json
import logging

from . import db
from .constants import DEFAULT_TIME_SLOTS, STATUS_PENDING

logger = logging.getLogger(__name__)

SETTINGS_ROW = {'id': 1}


# ---- users ----------------------------------------------------------------

def get_user(username):
    rows = db.select('users', filters={'username': username}, limit=1)
    return rows[0] if rows else None


def get_user_by_email(email):
    rows = db.select('users', filters={'email': email}, limit=1)
    return rows[0] if rows else None


def list_users():
    """画面表示用。パスワードのハッシュはテンプレートに渡さない。"""
    rows = db.select('users', columns='username,role,last_name,email')
    return {
        u['username']: {
            'role': u['role'],
            'last_name': u.get('last_name') or '',
            'email': u.get('email') or '',
        }
        for u in rows
    }


def create_user(username, password_hash, role, email=''):
    return db.insert('users', {
        'username': username,
        'password': password_hash,
        'role': role,
        'last_name': '',
        'email': email,
    })


def update_user(username, values):
    return db.update('users', values, {'username': username})


def delete_user(username):
    # shifts は username で紐付いているので先に消す
    db.delete('shifts', {'username': username})
    db.delete('users', {'username': username})


# ---- settings -------------------------------------------------------------

def _decode_json_column(value, default):
    if value is None or value == '':
        return default
    if isinstance(value, str):
        return json.loads(value)
    return value  # jsonb 列に移行した場合


def load_settings():
    """(valid_dates, time_slots) を1回のクエリで返す。失敗時は安全な既定値。"""
    try:
        rows = db.select('settings', columns='valid_dates,time_slots', filters=SETTINGS_ROW, limit=1)
        if rows:
            return (
                _decode_json_column(rows[0].get('valid_dates'), []),
                _decode_json_column(rows[0].get('time_slots'), list(DEFAULT_TIME_SLOTS)),
            )
    except (db.DBError, ValueError) as e:
        logger.warning('settings の読み込みに失敗: %s', e)
    return [], list(DEFAULT_TIME_SLOTS)


def save_valid_dates(valid_dates):
    db.update('settings', {'valid_dates': json.dumps(valid_dates)}, SETTINGS_ROW)


def save_time_slots(time_slots):
    db.update('settings', {'time_slots': json.dumps(time_slots)}, SETTINGS_ROW)


# ---- shifts ---------------------------------------------------------------

def list_shifts():
    """全シフト（提出者の last_name 付き）。"""
    return db.select('shifts', columns='*,users(last_name)')


def list_shift_keys(username):
    rows = db.select('shifts', columns='shift_date,time_slot', filters={'username': username})
    return {(r['shift_date'], r['time_slot']) for r in rows}


def insert_shifts(rows):
    return db.insert('shifts', rows)


def set_shift_status(shift_id, status):
    db.update('shifts', {'status': status}, {'id': shift_id})


def delete_own_pending_shift(shift_id, username):
    """本人の未確定シフトだけ削除できる。"""
    db.delete('shifts', {'id': shift_id, 'username': username, 'status': STATUS_PENDING})
