"""シフトの入力・表示・確定。"""
from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from .. import security, store
from ..constants import MANAGER_ROLES, ROLE_USER, ROLES, STATUS_CONFIRMED, STATUS_PENDING

bp = Blueprint('shifts', __name__)


def split_time_slot(time_slot):
    """'1. 7:30-8:30' -> ('1', '7:30-8:30')。番号が無ければ ('99', time_slot)。"""
    order, sep, display = time_slot.partition('. ')
    if sep:
        return order, display
    return '99', time_slot


def build_events(shifts, role, current_user):
    """DBのシフト行を FullCalendar のイベントに変換する。表示してよいものだけを返す。"""
    events = []
    seen = set()
    for shift in shifts:
        # 同じ (ユーザー, 日付, 時間帯) は同一シフトとして1件だけ表示する
        key = (shift['username'], shift['shift_date'], shift['time_slot'])
        if key in seen:
            continue
        seen.add(key)

        status = shift.get('status') or STATUS_PENDING
        # users の紐付けが無い場合は username を表示名の代わりにする
        last_name = (shift.get('users') or {}).get('last_name') or shift['username']
        order_key, display_time = split_time_slot(shift['time_slot'])
        title = f'{last_name} ({display_time})'
        props = {'id': shift.get('id'), 'orderId': order_key, 'memo': shift.get('memo') or ''}

        if status == STATUS_CONFIRMED:
            events.append({
                'title': title, 'start': shift['shift_date'],
                'backgroundColor': '#28a745', 'borderColor': '#28a745',
                'extendedProps': {**props, 'status': 'confirmed'},
            })
        elif role in MANAGER_ROLES and status == STATUS_PENDING:
            events.append({
                'title': '【未】' + title, 'start': shift['shift_date'],
                'backgroundColor': '#ffc107', 'borderColor': '#ffc107', 'textColor': '#212529',
                'extendedProps': {**props, 'status': 'pending'},
            })
        elif role == ROLE_USER and shift['username'] == current_user and status == STATUS_PENDING:
            events.append({
                'title': '【提出中】' + display_time, 'start': shift['shift_date'],
                'backgroundColor': '#e7f1ff', 'borderColor': '#007bff', 'textColor': '#007bff',
                'extendedProps': {**props, 'status': 'my_pending'},
            })
    return events


@bp.route('/')
@security.profile_required
def index():
    valid_dates, time_slots = store.load_settings()
    return render_template('index.html', valid_dates=valid_dates, time_slots=time_slots)


@bp.route('/calendar')
@security.profile_required
def calendar():
    return render_template('calendar.html')


@bp.route('/api/shifts')
def api_shifts():
    if 'user_name' not in session:
        return jsonify([])
    return jsonify(build_events(store.list_shifts(), session.get('role'), session['user_name']))


@bp.route('/shifts')
@security.roles_required(*MANAGER_ROLES)
def shifts_list():
    shifts = sorted(store.list_shifts(), key=lambda s: (s['shift_date'], s['time_slot']))
    return render_template('shifts.html', shifts=shifts)


def _clean_submission(shifts_data):
    """{日付: [時間帯, ...]} の形かを検証する。不正なら None。"""
    if not isinstance(shifts_data, dict):
        return None
    cleaned = {}
    for date, slots in shifts_data.items():
        if not isinstance(date, str) or not isinstance(slots, list):
            return None
        if not all(isinstance(slot, str) for slot in slots):
            return None
        cleaned[date] = slots
    return cleaned


@bp.route('/submit_bulk', methods=['POST'])
@security.roles_required(*ROLES, api=True)
def submit_bulk():
    data = request.get_json(silent=True) or {}
    shifts_data = _clean_submission(data.get('shifts', {}))
    if shifts_data is None:
        return jsonify({'status': 'error', 'message': '送信内容が不正です'}), 400
    memos = data.get('memos') or {}
    username = session['user_name']

    # すでに提出済みの (日付, 時間帯) は二重に登録しない
    already = store.list_shift_keys(username)
    payload = [
        {'username': username, 'shift_date': date, 'time_slot': slot,
         'memo': memos.get(date, ''), 'status': STATUS_PENDING}
        for date, slots in shifts_data.items()
        for slot in slots
        if (date, slot) not in already
    ]
    if payload:
        store.insert_shifts(payload)
    return jsonify({'status': 'success', 'added': len(payload)})


@bp.route('/delete_shift', methods=['POST'])
@security.roles_required(*ROLES, api=True)
def delete_shift():
    shift_id = (request.get_json(silent=True) or {}).get('shift_id')
    if shift_id:
        store.delete_own_pending_shift(shift_id, session['user_name'])
    return jsonify({'status': 'success'})


@bp.route('/approve', methods=['POST'])
@security.roles_required(*MANAGER_ROLES, fallback='shifts.calendar')
def approve_shift():
    shift_id = request.form.get('shift_id')
    if shift_id:
        store.set_shift_status(shift_id, STATUS_CONFIRMED)
    return redirect(url_for('shifts.calendar'))


@bp.route('/cancel_shift', methods=['POST'])
@security.roles_required(*MANAGER_ROLES, api=True)
def cancel_shift():
    shift_id = (request.get_json(silent=True) or {}).get('shift_id')
    if shift_id:
        store.set_shift_status(shift_id, STATUS_PENDING)
    return jsonify({'status': 'success'})
