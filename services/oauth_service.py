"""
oauth_service.py
─────────────────────────────────────────────────────────────
Google OAuth integration via Authlib.

Usage:
    In app.py:
        from oauth_service import init_oauth
        init_oauth(app)

    In routes:
        from oauth_service import oauth, get_google_user_info
        google = oauth.create_client('google')
        token = google.authorize_access_token()
        user_info = get_google_user_info(token)
"""

from authlib.integrations.flask_client import OAuth


# ──────────────────────────────────────────────
# OAuth instance — initialized once, shared
# ──────────────────────────────────────────────
oauth = OAuth()


def init_oauth(app):
    """
    Register the Google OAuth provider with the Flask app.
    Call this from create_app() in app.py.
    """
    oauth.init_app(app)

    oauth.register(
        name='google',
        client_id=app.config.get('GOOGLE_CLIENT_ID', ''),
        client_secret=app.config.get('GOOGLE_CLIENT_SECRET', ''),
        server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
        client_kwargs={
            'scope': 'openid email profile',
            'prompt': 'select_account'
        }
    )

    return oauth


def get_google_user_info(token):
    """
    Extracts user info from the Google token response.

    Args:
        token: dict returned by authorize_access_token()

    Returns:
        dict with keys:
            google_id      (str)  — Google's unique user ID ("sub")
            email          (str)  — lowercase
            name           (str)  — full name
            picture        (str)  — profile picture URL
            email_verified (bool) — whether Google verified the email
        or None on failure.
    """
    try:
        # Authlib puts userinfo directly in the token dict (OIDC flow)
        userinfo = token.get('userinfo') or {}

        # Fallback: parse ID token if userinfo is not present
        if not userinfo:
            id_token = token.get('id_token')
            if id_token:
                # Authlib can parse the ID token
                try:
                    userinfo = oauth.google.parse_id_token(token)
                except Exception:
                    userinfo = {}

        if not userinfo:
            print("[OAuth ERROR] No userinfo found in token")
            return None

        email = (userinfo.get('email') or '').strip().lower()
        if not email:
            print("[OAuth ERROR] No email in userinfo")
            return None

        return {
            'google_id': userinfo.get('sub', ''),
            'email': email,
            'name': userinfo.get('name') or email.split('@')[0],
            'picture': userinfo.get('picture', ''),
            'email_verified': bool(userinfo.get('email_verified', False))
        }

    except Exception as e:
        print(f"[OAuth ERROR] Failed to extract user info: {e}")
        return None