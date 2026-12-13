"""認証・認可・ワンタイムコード(OTP)まわり。"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import current_app, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash

from .constants import OTP_MAX_ATTEMPTS, OTP_TTL_SECONDS

_HASH_PREFIXES = ('pbkdf2:', 'scrypt:')


# ---- パスワード -------------------------------------------------------------

def is_hashed(stored):
    return stored.startswith(_HASH_PREFIXES)


def verify_password(stored, provided):
    """ハッシュ済みなら check_password_hash、移行前の平文なら定数時間で比較する。"""
    if not stored or provided is None:
        return False
    if is_hashed(stored):
        return check_password_hash(stored, provided)
    return hmac.compare_digest(stored.encode(), provided.encode())


# ---- ログイン・権限チェック ---------------------------------------------------

def login_required(view):
    """未ログインなら /login へ。"""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if 'user_name' not in session:
            return redirect(url_for('auth.login'))
        return view(*args, **kwargs)
    return wrapped


def profile_required(view):
    """ログイン済みで、初回セットアップ（表示名の登録）も済んでいること。"""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if 'user_name' not in session:
            return redirect(url_for('auth.login'))
        if not session.get('last_name'):
            return redirect(url_for('auth.setup'))
        return view(*args, **kwargs)
    return wrapped


def roles_required(*roles, api=False, fallback='shifts.index'):
    """指定ロールのみ許可。

    api=True なら JSON で 401/403 を返す。
    api=False なら未ログインは /login、権限不足は fallback のエンドポイントへリダイレクト。
    """
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if 'user_name' not in session:
                if api:
                    return jsonify({'status': 'error', 'message': '未ログイン'}), 401
                return redirect(url_for('auth.login'))
            if session.get('role') not in roles:
                if api:
                    return jsonify({'status': 'error', 'message': '権限がありません'}), 403
                return redirect(url_for(fallback))
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ---- OTP --------------------------------------------------------------------
#
# Flask の session は「署名」されるだけで暗号化されないため、コードそのものを入れると
# ブラウザのCookieをデコードするだけで読めてしまう（メールを受け取らずに突破できる）。
# そのため session にはコードのHMACだけを入れる。

def generate_otp():
    return f'{secrets.randbelow(1_000_000):06d}'


def _otp_digest(purpose, email, code):
    key = current_app.config['SECRET_KEY'].encode()
    message = f'{purpose}|{email}|{code}'.encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def issue_otp(session_key, email):
    """OTPを発行して session に控え（ハッシュ）を保存し、平文コードを返す。"""
    code = generate_otp()
    session[session_key] = {
        'digest': _otp_digest(session_key, email, code),
        'email': email,
        'expires': (datetime.now() + timedelta(seconds=OTP_TTL_SECONDS)).timestamp(),
        'attempts': 0,
    }
    return code


OTP_OK = 'ok'
OTP_MISSING = 'missing'
OTP_EXPIRED = 'expired'
OTP_WRONG = 'wrong'
OTP_LOCKED = 'locked'


def check_otp(session_key, code_input):
    """(結果, 発行時のメールアドレス) を返す。成功・期限切れ・ロック時は控えを破棄する。"""
    data = session.get(session_key)
    if not data:
        return OTP_MISSING, None
    if datetime.now().timestamp() > data['expires']:
        session.pop(session_key, None)
        return OTP_EXPIRED, None
    expected = _otp_digest(session_key, data['email'], code_input)
    if hmac.compare_digest(data['digest'], expected):
        session.pop(session_key, None)
        return OTP_OK, data['email']
    data['attempts'] += 1
    if data['attempts'] >= OTP_MAX_ATTEMPTS:
        session.pop(session_key, None)
        return OTP_LOCKED, None
    session[session_key] = data  # attempts の更新を反映
    return OTP_WRONG, None


def mask_email(email):
    if '@' not in email:
        return email
    return email[:2] + '***@' + email.split('@')[-1]
