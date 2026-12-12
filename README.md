# 塾配布シフト管理システム

塾スタッフのシフト希望を収集・管理するWebアプリです。

## 機能

- **シフト提出**：スタッフが希望日・時間帯を選択して一括提出
- **カレンダー表示**：FullCalendarで提出済みシフトを月表示
- **シフト確定**：管理者・オーナーがカレンダー上でクリックして確定
- **募集期間設定**：管理者が開始日〜終了日を指定（土日・祝日を自動除外）
- **ユーザー管理**：オーナーがスタッフのID・権限・名前を管理
- **パスワード再設定**：登録メールアドレスに届く確認コードで再設定
- **セッションタイムアウト**：30分操作なしで自動ログアウト

## 権限

| 権限 | できること |
|------|-----------|
| 👑 オーナー | 全操作 + ユーザー登録・削除・ID変更 |
| 🛡️ 管理者 | シフト確定 + 募集期間設定 |
| 👤 一般ユーザー | シフト提出・取り消し |

## 技術スタック

- **バックエンド**：Python / Flask
- **データベース**：Supabase（PostgreSQL、REST API経由）
- **フロントエンド**：HTML / CSS / JavaScript
- **ライブラリ**：FullCalendar v6、SweetAlert2、jpholiday
- **ホスティング**：Vercel

## セットアップ

```bash
pip install -r requirements.txt
cp .env.example .env     # 値を編集する
python app.py            # ブラウザが自動で開きます（デバッグモードは FLASK_DEBUG=1）
```

## 環境変数

| 変数 | 必須 | 説明 |
|------|------|------|
| `SECRET_KEY` | ✅ | セッション署名用の秘密鍵。未設定だと起動ごとにランダム値になり、再起動で全員ログアウトされる |
| `SUPABASE_URL` | ✅ | SupabaseプロジェクトのURL |
| `SUPABASE_KEY` | ✅ | Supabaseのキー |
| `SMTP_HOST` / `SMTP_PORT` | | 確認コード送信用SMTP（既定: smtp.gmail.com:587） |
| `SMTP_USER` / `SMTP_PASSWORD` | | 未設定の場合、確認コードはメールではなくログに出力される |
| `FLASK_DEBUG` | | `1` でローカルのデバッグモード（Vercel上では常に無効） |
| `VERCEL` | | Vercelが自動で設定。ブラウザ自動起動の抑止とCookieのSecure属性に使う |

## テスト

```bash
pip install -r requirements-dev.txt
pytest
```

DBはメモリ上の偽物に差し替えて動くので、Supabaseへの接続は不要です。

## ファイル構成

```
app.py                    # エントリポイント（Vercelはここの `app` を起動する）
shiftapp/
├── __init__.py           # create_app()：Blueprint登録・セッションタイムアウト・エラー処理
├── config.py             # 環境変数の読み込み
├── constants.py          # 権限・ステータス・時間帯などの定数
├── db.py                 # Supabase(PostgREST)クライアント。値は必ず params で渡す
├── store.py              # テーブルごとのクエリ（users / settings / shifts）
├── security.py           # パスワード検証、権限デコレータ、確認コード(OTP)
├── mail.py               # 確認コードのメール送信
└── routes/
    ├── auth.py           # ログイン・セットアップ・パスワード再設定・メール登録
    ├── shifts.py         # シフト入力・カレンダー・確定
    └── admin.py          # 募集設定・ユーザー管理
templates/                # HTMLテンプレート
tests/                    # pytest
```
