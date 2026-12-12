"""エントリポイント。Vercel はこのファイルの `app` を起動する。

ローカル起動: python app.py（デバッグモードにしたいときは FLASK_DEBUG=1）
"""
import webbrowser
from threading import Timer

from shiftapp import create_app

app = create_app()


def open_browser():
    webbrowser.open_new('http://127.0.0.1:5000')


if __name__ == '__main__':
    cfg = app.config['APP_SETTINGS']
    if not cfg.IS_VERCEL:
        Timer(1, open_browser).start()
    app.run(debug=cfg.DEBUG, use_reloader=False)
