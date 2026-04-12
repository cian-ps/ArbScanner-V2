import logging

import resend

from backend import config


logger = logging.getLogger(__name__)


def _get_client():
    resend.api_key = config.SENDGRID_API_KEY
    return resend


async def send_verification_email(to_email: str, token: str):
    verify_url = f"{config.APP_BASE_URL}/api/auth/verify?token={token}"
    try:
        client = _get_client()
        client.Emails.send(
            {
                "from": config.SENDGRID_FROM_EMAIL,
                "to": [to_email],
                "subject": "Verify your ArbScanner Pro account",
                "html": f"""
                <div style="font-family:system-ui,sans-serif;max-width:480px;margin:0 auto;padding:32px">
                    <h1 style="color:#10b981;margin-bottom:8px">ArbScanner Pro</h1>
                    <h2 style="color:#1f2937;margin-bottom:16px">Verify your email address</h2>
                    <p style="color:#4b5563;line-height:1.6;margin-bottom:24px">
                        Click below to verify your email and activate your account.
                        This link expires in 24 hours.
                    </p>
                    <a href="{verify_url}"
                       style="background:#10b981;color:white;padding:14px 28px;border-radius:8px;
                              text-decoration:none;font-weight:700;display:inline-block">
                        Verify Email Address
                    </a>
                    <p style="color:#9ca3af;font-size:12px;margin-top:24px">
                        If you did not create an account, ignore this email.
                    </p>
                </div>
                """,
            }
        )
        logger.info(f"Verification email sent to {to_email}")
    except Exception as e:
        logger.error(f"Failed to send verification email to {to_email}: {e}")


async def send_welcome_email(to_email: str, name: str):
    try:
        client = _get_client()
        client.Emails.send(
            {
                "from": config.SENDGRID_FROM_EMAIL,
                "to": [to_email],
                "subject": "Welcome to ArbScanner Pro!",
                "html": f"""
                <div style="font-family:system-ui,sans-serif;max-width:480px;margin:0 auto;padding:32px">
                    <h1 style="color:#10b981">Welcome, {name}!</h1>
                    <p style="color:#4b5563;line-height:1.6">
                        Your account is now active on the <strong>Free plan</strong>
                        — 10 live arbitrage alerts per day.
                    </p>
                    <p style="color:#4b5563;line-height:1.6">
                        Upgrade to <strong>Pro ($29/month)</strong> for unlimited alerts,
                        full AI analysis, and P&amp;L tracking.
                    </p>
                    <a href="{config.APP_BASE_URL}"
                       style="background:#10b981;color:#000;padding:12px 24px;border-radius:8px;
                              text-decoration:none;font-weight:700;display:inline-block;margin-top:16px">
                        Open ArbScanner Pro
                    </a>
                </div>
                """,
            }
        )
        logger.info(f"Welcome email sent to {to_email}")
    except Exception as e:
        logger.error(f"Failed to send welcome email to {to_email}: {e}")
