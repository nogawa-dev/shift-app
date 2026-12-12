from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template_string, request, session, url_for

from .config import Config
from .constants import SESSION_TIMEOUT_SECONDS
from .db import DBError

ROOT = Path(__file__).resolve().parent.parent

# セッションタイムアウトの対象外にするページ
PUBLIC_ENDPOINTS = {'auth.login', 'auth.forgot_password', 'static'}

DB_ERROR_PAGE = (
    '<!DOCTYPE html><html lang="ja"><meta charset="UTF-8">'
    '<body style="font-family: sans-serif; padding: 40px; text-align: center;">'
    '<h2>データベースに接続できませんでした</h2>'
    '<p>しばらくしてからもう一度お試しください。</p>'
    '<p><a href="/">トップへ戻る</a></p></body></html>'
)


def create_app(settings=None):
    cfg = settings or Config()

    app = Flask(__name__, template_folder=str(ROOT / 'templates'), static_folder=str(ROOT / 'static'))
    app.config['APP_SETTINGS'] = cfg
    app.config['SECRET_KEY'] = cfg.SECRET_KEY
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    # 他サイトからの POST にセッションCookieが付かないようにする（CSRF対策の最低限）
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['SESSION_COOKIE_SECURE'] = cfg.IS_VERCEL

    from .routes import admin, auth, shifts
    app.register_blueprint(auth.bp)
    app.register_blueprint(shifts.bp)
    app.register_blueprint(admin.bp)

    @app.before_request
    def check_session_timeout():
        if request.endpoint in PUBLIC_ENDPOINTS or 'user_name' not in session:
            return None
        now = datetime.now().timestamp()
        last_activity = session.get('last_activity')
        if last_activity and now - last_activity > SESSION_TIMEOUT_SECONDS:
            session.clear()
            return redirect(url_for('auth.login'))
        session['last_activity'] = now
        return None

    @app.context_processor
    def inject_user():
        # 全テンプレートで使う「ログイン中の表示名」と権限
        return {'user_name': session.get('last_name') or 'ゲスト', 'role': session.get('role')}

    @app.errorhandler(DBError)
    def handle_db_error(e):
        app.logger.error('DB error: %s', e)
        wants_json = request.is_json or request.path.startswith(('/api/', '/admin/'))
        if wants_json:
            return jsonify({'status': 'error', 'message': 'データベースに接続できませんでした'}), 502
        return render_template_string(DB_ERROR_PAGE), 502

    return app
