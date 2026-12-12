import logging
import os
import secrets

from dotenv import load_dotenv

logger = logging.getLogger(__name__)


def _resolve_secret_key():
    key = os.environ.get('SECRET_KEY')
    if key:
        return key
    # 以前はソースに書かれた固定値にフォールバックしていたが、リポジトリが公開されているため
    # セッションを偽造できてしまう。未設定ならプロセスごとのランダム値を使う
    # （この場合はインスタンスの再起動ごとに全員ログアウトされる）。
    logger.warning('SECRET_KEY が未設定です。ランダムな鍵で起動します。本番では必ず設定してください。')
    return secrets.token_hex(32)


class Config:
    def __init__(self):
        load_dotenv()
        self.SECRET_KEY = _resolve_secret_key()

        self.SUPABASE_URL = os.environ.get('SUPABASE_URL')
        self.SUPABASE_KEY = os.environ.get('SUPABASE_KEY')

        self.SMTP_HOST = os.environ.get('SMTP_HOST', 'smtp.gmail.com')
        self.SMTP_PORT = int(os.environ.get('SMTP_PORT', 587))
        self.SMTP_USER = os.environ.get('SMTP_USER', '')
        self.SMTP_PASSWORD = os.environ.get('SMTP_PASSWORD', '')

        self.IS_VERCEL = bool(os.environ.get('VERCEL'))
        self.DEBUG = os.environ.get('FLASK_DEBUG') == '1' and not self.IS_VERCEL
