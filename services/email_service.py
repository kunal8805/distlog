"""
email_service.py — Handles all outbound emails via Resend.
"""

import os
from datetime import datetime
from flask import current_app, render_template
import resend


def log_email(email, user_type, user_id, event_type, status='sent', error_message=None):
    """Records every email attempt to EmailLog table."""
    try:
        from models import db, EmailLog
        log = EmailLog(
            email=email,
            user_type=user_type,
            user_id=user_id,
            event_type=event_type,
            status=status,
            error_message=error_message,
            sent_at=datetime.utcnow()
        )
        db.session.add(log)
        db.session.commit()
    except Exception as e:
        print(f"[EmailLog ERROR] Could not write log: {e}")
        try:
            from models import db
            db.session.rollback()
        except Exception:
            pass


def _init_resend():
    api_key = current_app.config.get('RESEND_API_KEY', '')
    if not api_key:
        raise ValueError("RESEND_API_KEY is not set. Check your .env file.")
    resend.api_key = api_key


def send_verification_email(user, user_type, verification_url):
    try:
        _init_resend()
        if user_type == 'customer':
            display_name = user.name
        else:
            display_name = user.username

        html_body = render_template(
            'emails/verify.html',
            user_name=display_name,
            user_type=user_type,
            verification_url=verification_url,
            expiry_hours=24
        )

        params = {
            "from": current_app.config.get('MAIL_FROM', 'LocalShop <onboarding@resend.dev>'),
            "to": [user.email],
            "subject": "Verify your email - LocalShop",
            "html": html_body
        }

        result = resend.Emails.send(params)
        print(f"[Email] Verification sent to {user.email} -> {result}")

        log_email(
            email=user.email,
            user_type=user_type,
            user_id=user.id,
            event_type='signup_verify',
            status='sent'
        )
        return True

    except Exception as e:
        print(f"[Email ERROR] Verification failed for {user.email}: {e}")
        log_email(
            email=getattr(user, 'email', 'unknown'),
            user_type=user_type,
            user_id=getattr(user, 'id', None),
            event_type='signup_verify',
            status='failed',
            error_message=str(e)[:500]
        )
        return False


def send_password_reset_email(user, user_type, reset_url):
    try:
        _init_resend()
        if user_type == 'customer':
            display_name = user.name
        else:
            display_name = user.username

        html_body = render_template(
            'emails/reset.html',
            user_name=display_name,
            user_type=user_type,
            reset_url=reset_url,
            expiry_minutes=60
        )

        params = {
            "from": current_app.config.get('MAIL_FROM', 'LocalShop <onboarding@resend.dev>'),
            "to": [user.email],
            "subject": "Reset your password - LocalShop",
            "html": html_body
        }

        result = resend.Emails.send(params)
        print(f"[Email] Password reset sent to {user.email} -> {result}")

        log_email(
            email=user.email,
            user_type=user_type,
            user_id=user.id,
            event_type='reset',
            status='sent'
        )
        return True

    except Exception as e:
        print(f"[Email ERROR] Password reset failed for {user.email}: {e}")
        log_email(
            email=getattr(user, 'email', 'unknown'),
            user_type=user_type,
            user_id=getattr(user, 'id', None),
            event_type='reset',
            status='failed',
            error_message=str(e)[:500]
        )
        return False


def send_test_email(to_email):
    try:
        _init_resend()
        html_body = """
        <div style="font-family: Arial, sans-serif; max-width: 500px; margin: 0 auto; padding: 30px;
                    background: #f8fafc; border-radius: 12px; text-align: center;">
            <h1 style="color: #2563eb; margin: 0 0 15px;">LocalShop</h1>
            <div style="background: white; padding: 30px; border-radius: 10px;">
                <h2 style="color: #10b981; margin-top: 0;">Resend Works!</h2>
                <p style="color: #475569; font-size: 15px; line-height: 1.6;">
                    If you received this email, your Resend integration is set up correctly.
                </p>
                <p style="color: #94a3b8; font-size: 13px; margin-top: 20px;">
                    Sent at: """ + datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC') + """
                </p>
            </div>
        </div>
        """
        params = {
            "from": current_app.config.get('MAIL_FROM', 'LocalShop <onboarding@resend.dev>'),
            "to": [to_email],
            "subject": "LocalShop - Resend Test Email",
            "html": html_body
        }
        result = resend.Emails.send(params)
        print(f"[Email] Test email sent to {to_email} -> {result}")
        return result
    except Exception as e:
        print(f"[Email ERROR] Test email failed: {e}")
        return None
