"""募集期間・時間帯の設定とユーザー管理。"""
import logging
from datetime import datetime, timedelta

import jpholiday
from flask import Blueprint, jsonify, render_template, request, session
from werkzeug.security import generate_password_hash

from .. import db, security, store
from ..constants import MANAGER_ROLES, ROLE_OWNER, ROLES

bp = Blueprint('admin', __name__)
logger = logging.getLogger(__name__)

MAX_PERIOD_DAYS = 366


def collect_valid_dates(start, end):
    """start〜end のうち、土日と祝日を除いた日付（YYYY-MM-DD）を返す。"""
    dates = []
    current = start
    while current <= end:
        if current.weekday() < 5 and not jpholiday.is_holiday(current.date()):
            dates.append(current.strftime('%Y-%m-%d'))
        current += timedelta(days=1)
    return dates


@bp.route('/settings', methods=['GET', 'POST'])
@security.roles_required(*MANAGER_ROLES)
def shift_settings():
    success = error = None
    if request.method == 'POST':
        action = request.form.get('action', 'update_period')
        if action == 'update_period':
            success, error = _update_period(request.form.get('start_date'), request.form.get('end_date'))
        elif action == 'add_slot':
            success, error = _add_slot(request.form.get('new_slot', '').strip())
        elif action == 'remove_slot':
            success, error = _remove_slot(request.form.get('slot_index', ''))
    valid_dates, time_slots = store.load_settings()
    return render_template('settings.html', success=success, error=error,
                           valid_dates=valid_dates, time_slots=time_slots)


def _update_period(start_str, end_str):
    if not (start_str and end_str):
        return None, None
    try:
        start = datetime.strptime(start_str, '%Y-%m-%d')
        end = datetime.strptime(end_str, '%Y-%m-%d')
    except ValueError:
        return None, '日付の形式が正しくありません。'
    if end < start:
        return None, '終了日は開始日より後の日付にしてください。'
    if (end - start).days > MAX_PERIOD_DAYS:
        return None, f'募集期間は最長{MAX_PERIOD_DAYS}日までです。'
    store.save_valid_dates(collect_valid_dates(start, end))
    return '募集期間を更新しました！', None


def _add_slot(new_slot):
    if not new_slot:
        return None, None
    _, slots = store.load_settings()
    if new_slot in slots:
        return None, 'その時間帯はすでに登録されています。'
    slots.append(new_slot)
    store.save_time_slots(slots)
    return '時間帯を追加しました！', None


def _remove_slot(raw_index):
    try:
        index = int(raw_index)
    except ValueError:
        return None, None
    _, slots = store.load_settings()
    if not 0 <= index < len(slots):
        return None, None
    slots.pop(index)
    store.save_time_slots(slots)
    return '時間帯を削除しました！', None


@bp.route('/register_users', methods=['GET', 'POST'])
@security.roles_required(ROLE_OWNER)
def register_users():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        role = request.form.get('role')
        email = request.form.get('email', '').strip()

        error = success = None
        if not username or not password or role not in ROLES:
            error = 'ID・パスワード・権限を正しく入力してください。'
        elif store.get_user(username):
            error = f'ID「{username}」は既に登録されています。'
        else:
            try:
                store.create_user(username, generate_password_hash(password), role, email)
                success = f'ユーザー「{username}」を登録しました！'
            except db.DBError:
                logger.exception('ユーザー登録に失敗: %s', username)
                error = '登録に失敗しました。'
        return render_template('register.html', error=error, success=success, users=store.list_users())
    return render_template('register.html', users=store.list_users())


@bp.route('/admin/update_role', methods=['POST'])
@security.roles_required(ROLE_OWNER, api=True)
def update_role():
    data = request.get_json(silent=True) or {}
    target, new_role = data.get('username'), data.get('role')
    if not target or new_role not in ROLES:
        return jsonify({'status': 'error'}), 400
    if target == session.get('user_name'):
        return jsonify({'status': 'error', 'message': '自分自身の権限は変更できません！'}), 400
    store.update_user(target, {'role': new_role})
    return jsonify({'status': 'success'})


@bp.route('/admin/change_userid', methods=['POST'])
@security.roles_required(ROLE_OWNER, api=True)
def change_userid():
    data = request.get_json(silent=True) or {}
    old_username = data.get('old_username')
    new_username = (data.get('new_username') or '').strip()
    if not old_username or not new_username:
        return jsonify({'status': 'error', 'message': 'IDを入力してください。'}), 400
    if store.get_user(new_username):
        return jsonify({'status': 'error', 'message': 'そのIDはすでに使われています！別のIDにしてください。'}), 400
    try:
        store.update_user(old_username, {'username': new_username})
    except db.DBError:
        logger.exception('ID変更に失敗: %s -> %s', old_username, new_username)
        return jsonify({'status': 'error', 'message': '変更に失敗しました。（シフトが紐づいている可能性があります）'}), 500
    return jsonify({'status': 'success'})


@bp.route('/admin/delete_user', methods=['POST'])
@security.roles_required(ROLE_OWNER, api=True)
def delete_user():
    target = (request.get_json(silent=True) or {}).get('username')
    if not target:
        return jsonify({'status': 'error', 'message': '削除に失敗しました。'}), 400
    if target == session.get('user_name'):
        return jsonify({'status': 'error', 'message': '自分自身は削除できません！'}), 400
    try:
        store.delete_user(target)
    except db.DBError:
        logger.exception('ユーザー削除に失敗: %s', target)
        return jsonify({'status': 'error', 'message': '削除に失敗しました。'}), 500
    return jsonify({'status': 'success'})
