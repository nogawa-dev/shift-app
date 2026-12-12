"""ログイン・ログアウト・初回セットアップ・パスワード再設定・メール登録。"""
import logging

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

from .. import db, security, store
from ..mail import PURPOSE_EMAIL_REGISTER, PURPOSE_PASSWORD_RESET, send_otp_email

bp = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)

SESSION_RESET_OTP = 'reset_otp'
SESSION_EMAIL_OTP = 'email_otp'

OTP_ERROR_MESSAGES = {
    security.OTP_MISSING: 'セッションが切れました。もう一度やり直してください。',
    security.OTP_EXPIRED: '確認コードの有効期限が切れました。再度お試しください。',
    security.OTP_LOCKED: '確認コードの入力回数が上限に達しました。最初からやり直してください。',
}


@bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '')
        password = request.form.get('password', '')
        user = store.get_user(username) if username else None
        if user and security.verify_password(user['password'], password):
            if not security.is_hashed(user['password']):
                _upgrade_plaintext_password(username, password)
            session.clear()
            session['user_name'] = username
            session['role'] = user['role']
            session['last_name'] = user.get('last_name') or ''
            return redirect(url_for('shifts.index') if session['last_name'] else url_for('auth.setup'))
        return render_template('login.html', error='IDかパスワードが違います')
    return render_template('login.html')


def _upgrade_plaintext_password(username, password):
    """移行前の平文パスワードは、ログインに成功した時点でハッシュに置き換える。"""
    try:
        store.update_user(username, {'password': generate_password_hash(password)})
    except db.DBError:
        logger.exception('平文パスワードのハッシュ化に失敗: %s', username)


@bp.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('auth.login'))


@bp.route('/setup', methods=['GET', 'POST'])
@security.login_required
def setup():
    if request.method == 'POST':
        last_name = request.form.get('last_name', '').strip()
        new_password = request.form.get('password')
        new_email = request.form.get('email', '').strip()
        if not last_name:
            return redirect(url_for('auth.setup'))
        update_data = {'last_name': last_name}
        if new_password:
            update_data['password'] = generate_password_hash(new_password)
        if new_email:
            update_data['email'] = new_email
        store.update_user(session['user_name'], update_data)
        session['last_name'] = last_name
        return redirect(url_for('shifts.index'))
    return render_template('setup.html')


@bp.route('/change_password', methods=['POST'])
def change_password():
    if 'user_name' not in session:
        return jsonify({'status': 'error'}), 401
    new_password = (request.get_json(silent=True) or {}).get('new_password')
    if not new_password:
        return jsonify({'status': 'error'}), 400
    store.update_user(session['user_name'], {'password': generate_password_hash(new_password)})
    return jsonify({'status': 'success'})


@bp.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    stage = request.form.get('stage', '1') if request.method == 'POST' else '1'

    if request.method == 'POST' and stage == '1':
        email = request.form.get('email', '').strip()
        # 登録の有無で画面の挙動が変わらないよう、常に同じ応答を返す。
        # 未登録のアドレスにはメールを送らない（第三者へのメール送信に使われないように）。
        code = security.issue_otp(SESSION_RESET_OTP, email)
        if store.get_user_by_email(email):
            send_otp_email(email, code, PURPOSE_PASSWORD_RESET)
        return render_template('forgot.html', stage='2',
                               info=f'確認コードを {security.mask_email(email)} に送信しました。')

    if request.method == 'POST' and stage == '2':
        otp_input = request.form.get('otp', '').strip()
        new_password = request.form.get('new_password', '').strip()
        result, email = security.check_otp(SESSION_RESET_OTP, otp_input)
        if result == security.OTP_WRONG:
            return render_template('forgot.html', stage='2', error='確認コードが間違っています。')
        if result != security.OTP_OK:
            return render_template('forgot.html', stage='1', error=OTP_ERROR_MESSAGES[result])
        user = store.get_user_by_email(email)
        if not user:
            return render_template('forgot.html', stage='1', error='このメールアドレスは登録されていません。')
        if not new_password:
            return render_template('forgot.html', stage='1', error='新しいパスワードを入力してください。')
        store.update_user(user['username'], {'password': generate_password_hash(new_password)})
        return render_template('forgot.html', stage='1',
                               success='パスワードをリセットしました！新しいパスワードでログインしてください。')

    return render_template('forgot.html', stage='1')


@bp.route('/update_email', methods=['GET', 'POST'])
@security.login_required
def update_email():
    stage = request.form.get('stage', '1') if request.method == 'POST' else '1'

    if request.method == 'POST' and stage == '1':
        new_email = request.form.get('email', '').strip()
        if not new_email:
            return render_template('update_email.html', stage='1', error='メールアドレスを入力してください。')
        code = security.issue_otp(SESSION_EMAIL_OTP, new_email)
        if not send_otp_email(new_email, code, PURPOSE_EMAIL_REGISTER):
            session.pop(SESSION_EMAIL_OTP, None)
            return render_template('update_email.html', stage='1',
                                   error='確認メールの送信に失敗しました。時間をおいて再度お試しください。')
        return render_template('update_email.html', stage='2',
                               info=f'確認コードを {security.mask_email(new_email)} に送信しました。')

    if request.method == 'POST' and stage == '2':
        result, new_email = security.check_otp(SESSION_EMAIL_OTP, request.form.get('otp', '').strip())
        if result == security.OTP_WRONG:
            return render_template('update_email.html', stage='2', error='確認コードが間違っています。')
        if result != security.OTP_OK:
            return render_template('update_email.html', stage='1', error=OTP_ERROR_MESSAGES[result])
        store.update_user(session['user_name'], {'email': new_email})
        return render_template('update_email.html', stage='1', success='メールアドレスを登録しました！')

    user = store.get_user(session['user_name'])
    return render_template('update_email.html', stage='1', current_email=(user or {}).get('email') or '')
