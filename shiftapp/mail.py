import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from flask import current_app

from .constants import OTP_TTL_SECONDS

logger = logging.getLogger(__name__)

PURPOSE_PASSWORD_RESET = 'パスワード再設定'
PURPOSE_EMAIL_REGISTER = 'メールアドレス登録'


def send_otp_email(to_email, otp, purpose=PURPOSE_PASSWORD_RESET):
    """確認コードを送る。送信失敗なら False。

    SMTP未設定のときはコードをログに出して True を返す（開発用。従来の動作を維持）。
    """
    cfg = current_app.config['APP_SETTINGS']
    if not cfg.SMTP_USER or not cfg.SMTP_PASSWORD:
        logger.warning('[EMAIL DISABLED] OTP to %s: %s', to_email, otp)
        return True

    msg = MIMEMultipart()
    msg['From'] = cfg.SMTP_USER
    msg['To'] = to_email
    msg['Subject'] = f'【シフト管理】{purpose}コード'
    body = (
        f"{purpose}の確認コードをお送りします。\n\n"
        f"確認コード：{otp}\n\n"
        f"このコードの有効期限は{OTP_TTL_SECONDS // 60}分間です。\n"
        f"身に覚えのない場合は、このメールを無視してください。"
    )
    msg.attach(MIMEText(body, 'plain', 'utf-8'))
    try:
        with smtplib.SMTP(cfg.SMTP_HOST, cfg.SMTP_PORT, timeout=10) as smtp:
            smtp.starttls()
            smtp.login(cfg.SMTP_USER, cfg.SMTP_PASSWORD)
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        logger.error('Email send error: %s', e)
        return False
    return True
