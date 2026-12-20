from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadSignature
from datetime import datetime, timedelta
from functools import wraps
import re

# Import from app.py
from models import db

# Import models
from models import Admin, Customer, User, Shop

# Import email service
from services.email_service import send_verification_email, send_password_reset_email

# Import Google OAuth service
from services.oauth_service import oauth, get_google_user_info

# Create blueprint
auth_bp = Blueprint('auth', __name__)


# ──────────────────────────────────────────────
# HELPER: Validate Username
# ──────────────────────────────────────────────
def is_valid_username(username):
    """Only lowercase letters, numbers, underscore. 3-30 chars."""
    if not username or len(username) < 3 or len(username) > 30:
        return False
    return bool(re.match(r'^[a-z0-9_]+$', username))


# ──────────────────────────────────────────────
# HELPER: Validate Phone
# ──────────────────────────────────────────────
def is_valid_phone(phone):
    """10-15 digits only."""
    if not phone:
        return False
    clean = re.sub(r'\D', '', phone)
    return len(clean) >= 10 and len(clean) <= 15


# ──────────────────────────────────────────────
# HELPER: Get serializer for signed tokens
# ──────────────────────────────────────────────
def _get_serializer(salt):
    """Returns a URLSafeTimedSerializer with the app secret key."""
    from flask import current_app
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt=salt)


# ──────────────────────────────────────────────
# HELPER: Generate verification token
# ──────────────────────────────────────────────
def generate_verification_token(user, user_type):
    """
    Creates a signed token for email verification.
    Contains: user_id, user_type, email
    Expires in 24 hours.
    """
    s = _get_serializer('email-verify')
    return s.dumps({
        'user_id': user.id,
        'user_type': user_type,
        'email': user.email
    })


# ──────────────────────────────────────────────
# HELPER: Verify verification token
# ──────────────────────────────────────────────
def verify_verification_token(token):
    """
    Validates a verification token.
    Returns (user_id, user_type) or (None, None) if invalid/expired.
    """
    from flask import current_app
    s = _get_serializer('email-verify')
    max_age = current_app.config.get('VERIFY_TOKEN_MAX_AGE', 24 * 60 * 60)
    try:
        data = s.loads(token, max_age=max_age)
        return data['user_id'], data['user_type']
    except (SignatureExpired, BadSignature):
        return None, None
    except Exception:
        return None, None


# ──────────────────────────────────────────────
# HELPER: Generate password reset token
# ──────────────────────────────────────────────
def generate_reset_token(user, user_type):
    """
    Creates a signed token for password reset.
    Expires in 1 hour.
    """
    s = _get_serializer('password-reset')
    return s.dumps({
        'user_id': user.id,
        'user_type': user_type,
        'email': user.email
    })


# ──────────────────────────────────────────────
# HELPER: Verify password reset token
# ──────────────────────────────────────────────
def verify_reset_token(token):
    """
    Validates a reset token.
    Returns (user_id, user_type) or (None, None) if invalid/expired.
    """
    from flask import current_app
    s = _get_serializer('password-reset')
    max_age = current_app.config.get('RESET_TOKEN_MAX_AGE', 60 * 60)
    try:
        data = s.loads(token, max_age=max_age)
        return data['user_id'], data['user_type']
    except (SignatureExpired, BadSignature):
        return None, None
    except Exception:
        return None, None


# ──────────────────────────────────────────────
# HELPER DECORATORS
# ──────────────────────────────────────────────
def customer_required(f):
    """Decorator to require customer login"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('Please login to continue.', 'warning')
            return redirect(url_for('auth.login', next=request.url))
        if not isinstance(current_user, Customer):
            flash('Please login as customer to access this page.', 'warning')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function


def shopkeeper_required(f):
    """Decorator to require shopkeeper login (User table)"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('Please login to continue.', 'warning')
            return redirect(url_for('auth.login', next=request.url))
        if not isinstance(current_user, User):
            flash('Please login as shopkeeper to access this page.', 'warning')
            return redirect(url_for('auth.login'))
        if not current_user.is_active:
            flash('Your account is inactive. Contact support.', 'danger')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function


def admin_required(f):
    """Decorator to require admin login"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('Please login as admin.', 'warning')
            return redirect(url_for('auth.admin_login'))
        if not isinstance(current_user, Admin):
            flash('Access denied. Admin only.', 'danger')
            return redirect(url_for('auth.admin_login'))
        return f(*args, **kwargs)
    return decorated_function


def verified_required(f):
    """
    Decorator: requires user to be logged in AND email-verified.
    If not verified, shows a warning and redirects to verify-pending page.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('Please login to continue.', 'warning')
            return redirect(url_for('auth.login', next=request.url))
        
        if isinstance(current_user, Admin):
            return f(*args, **kwargs)
        
        if not getattr(current_user, 'is_verified', False):
            flash('Please verify your email to continue.', 'warning')
            return redirect(url_for('auth.verify_pending'))
        
        return f(*args, **kwargs)
    return decorated_function


# ──────────────────────────────────────────────
# UNIFIED REGISTER (Customer + Shopkeeper)
# ──────────────────────────────────────────────
@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """
    Unified registration page
    Toggle: Customer OR Shopkeeper
    After email signup → sends verification email → redirects to verify-pending
    """
    if current_user.is_authenticated:
        if isinstance(current_user, Customer):
            return redirect(url_for('customer.dashboard'))
        elif isinstance(current_user, User):
            return redirect(url_for('shopkeeper.dashboard'))
        elif isinstance(current_user, Admin):
            return redirect(url_for('admin.dashboard'))
    
    if request.method == 'POST':
        account_type = request.form.get('account_type', 'customer')
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        city = request.form.get('city', '').strip()
        
        # Validate password
        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'danger')
            return render_template('register.html', account_type=account_type)
        
        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return render_template('register.html', account_type=account_type)
        
        # ─────────────────────────────────
        # CUSTOMER REGISTRATION
        # ─────────────────────────────────
        if account_type == 'customer':
            name = request.form.get('name', '').strip()
            email = request.form.get('email', '').strip().lower()
            phone = request.form.get('phone', '').strip()
            
            if not name:
                flash('Please enter your name.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            if not email:
                flash('Please enter your email.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            if '@' not in email or '.' not in email:
                flash('Please enter a valid email.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            # Check existing
            if Customer.query.filter_by(email=email).first():
                flash('Email already registered. Please login.', 'warning')
                return redirect(url_for('auth.login'))
            
            if phone and not is_valid_phone(phone):
                flash('Please enter a valid phone number.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            # Create customer (is_verified=False)
            customer = Customer(
                name=name,
                email=email,
                phone=phone if phone else None,
                city=city if city else None,
                is_active=True,
                is_verified=False,
                auth_provider='email',
                created_at=datetime.utcnow()
            )
            customer.set_password(password)
            
            try:
                db.session.add(customer)
                db.session.commit()
                
                login_user(customer)
                customer.last_login = datetime.utcnow()
                db.session.commit()
                
                # Send verification email
                token = generate_verification_token(customer, 'customer')
                verify_url = url_for('auth.verify_email', token=token, _external=True)
                send_verification_email(customer, 'customer', verify_url)
                
                flash(f'Welcome {name}! Please check your email to verify your account.', 'success')
                return redirect(url_for('auth.verify_pending'))
                
            except Exception as e:
                db.session.rollback()
                flash('Registration failed. Please try again.', 'danger')
                print(f'Error: {e}')
                return render_template('register.html', account_type=account_type)
        
        # ─────────────────────────────────
        # SHOPKEEPER REGISTRATION
        # ─────────────────────────────────
        elif account_type == 'shopkeeper':
            username = request.form.get('username', '').strip().lower()
            phone = request.form.get('phone', '').strip()
            email = request.form.get('email', '').strip().lower()
            
            # Validate
            if not username:
                flash('Please enter a username.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            if not is_valid_username(username):
                flash('Username must be 3-30 chars, lowercase letters, numbers, underscore only.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            if not phone:
                flash('Phone number is required.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            if not is_valid_phone(phone):
                flash('Please enter a valid phone number.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            if not email:
                flash('Email is required for shopkeepers. Please enter your email.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            if '@' not in email or '.' not in email:
                flash('Please enter a valid email.', 'danger')
                return render_template('register.html', account_type=account_type)
            
            # Check existing
            if User.query.filter_by(username=username).first():
                flash('Username already taken. Please choose another.', 'warning')
                return render_template('register.html', account_type=account_type)
            
            if User.query.filter_by(phone=phone).first():
                flash('This phone number is already registered. Please login.', 'warning')
                return redirect(url_for('auth.login'))
            
            if User.query.filter_by(email=email).first():
                flash('This email is already registered. Please login.', 'warning')
                return redirect(url_for('auth.login'))
            
            # Create user (shopkeeper) — is_verified=False
            user = User(
                username=username,
                phone=phone,
                email=email,
                city=city if city else None,
                user_type='shopkeeper',
                shop_limit=1,
                is_active=True,
                is_verified=False,
                auth_provider='email',
                created_at=datetime.utcnow()
            )
            user.set_password(password)
            
            try:
                db.session.add(user)
                db.session.commit()
                
                login_user(user)
                user.last_login = datetime.utcnow()
                db.session.commit()
                
                # Send verification email
                token = generate_verification_token(user, 'shopkeeper')
                verify_url = url_for('auth.verify_email', token=token, _external=True)
                send_verification_email(user, 'shopkeeper', verify_url)
                
                flash(f'Welcome {username}! Please verify your email to add your shop.', 'success')
                return redirect(url_for('auth.verify_pending'))
                
            except Exception as e:
                db.session.rollback()
                flash('Registration failed. Please try again.', 'danger')
                print(f'Error: {e}')
                return render_template('register.html', account_type=account_type)
    
    # GET request
    account_type = request.args.get('type', 'customer')
    return render_template('register.html', account_type=account_type)


# ──────────────────────────────────────────────
# UNIFIED LOGIN (Customer + Shopkeeper + Admin)
# ──────────────────────────────────────────────
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """
    Unified login page
    Login with: username / email / phone
    Auto-detects user type
    """
    if current_user.is_authenticated:
        if isinstance(current_user, Customer):
            return redirect(url_for('customer.dashboard'))
        elif isinstance(current_user, User):
            return redirect(url_for('shopkeeper.dashboard'))
        elif isinstance(current_user, Admin):
            return redirect(url_for('admin.dashboard'))
    
    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip().lower()
        password = request.form.get('password', '')
        remember = True if request.form.get('remember') else False
        
        if not identifier:
            flash('Please enter username, email, or phone.', 'danger')
            return render_template('login.html')
        
        if not password:
            flash('Please enter your password.', 'danger')
            return render_template('login.html')
        
        # ─────────────────────────────────
        # 1. Check Customer (email or phone)
        # ─────────────────────────────────
        customer = None
        if '@' in identifier:
            customer = Customer.query.filter_by(email=identifier).first()
        else:
            customer = Customer.query.filter_by(email=identifier).first()
            if not customer:
                customer = Customer.query.filter_by(phone=identifier).first()
        
        if customer:
            if not customer.is_active:
                flash('Your account is suspended. Contact support.', 'danger')
                return render_template('login.html')
            
            if not customer.check_password(password):
                flash('Incorrect password.', 'danger')
                return render_template('login.html')
            
            login_user(customer, remember=remember)
            customer.last_login = datetime.utcnow()
            db.session.commit()
            
            flash(f'Welcome back {customer.name}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('customer.dashboard'))
        
        # ─────────────────────────────────
        # 2. Check Shopkeeper (username, email, phone)
        # ─────────────────────────────────
        user = User.query.filter_by(username=identifier).first()
        
        if not user:
            user = User.query.filter_by(phone=identifier).first()
        
        if not user:
            user = User.query.filter_by(email=identifier).first()
        
        if user:
            if not user.is_active:
                flash('Your account is inactive. Contact support.', 'danger')
                return render_template('login.html')
            
            if not user.check_password(password):
                flash('Incorrect password.', 'danger')
                return render_template('login.html')
            
            login_user(user, remember=remember)
            user.last_login = datetime.utcnow()
            db.session.commit()
            
            flash(f'Welcome back {user.username}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('shopkeeper.dashboard'))
        
        # ─────────────────────────────────
        # 3. Check Admin (email)
        # ─────────────────────────────────
        admin = Admin.query.filter_by(email=identifier).first()
        
        if admin and admin.check_password(password):
            login_user(admin, remember=remember)
            flash('Welcome Admin!', 'success')
            return redirect(url_for('admin.dashboard'))
        
        # ─────────────────────────────────
        # No match found
        # ─────────────────────────────────
        flash('No account found with these credentials.', 'danger')
        return render_template('login.html')
    
    return render_template('login.html')


# ──────────────────────────────────────────────
# ADMIN LOGIN (Kept separate)
# ──────────────────────────────────────────────
@auth_bp.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    """
    Admin login - separate for security
    """
    if current_user.is_authenticated:
        if isinstance(current_user, Admin):
            return redirect(url_for('admin.dashboard'))
        elif isinstance(current_user, Customer):
            return redirect(url_for('customer.dashboard'))
        elif isinstance(current_user, User):
            return redirect(url_for('shopkeeper.dashboard'))
    
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        remember = True if request.form.get('remember') else False
        
        if not email:
            flash('Please enter your email.', 'danger')
            return render_template('admin_login.html')
        
        if not password:
            flash('Please enter your password.', 'danger')
            return render_template('admin_login.html')
        
        admin = Admin.query.filter_by(email=email).first()
        
        if not admin or not admin.check_password(password):
            flash('Invalid admin credentials.', 'danger')
            return render_template('admin_login.html')
        
        login_user(admin, remember=remember)
        flash('Welcome Admin!', 'success')
        return redirect(url_for('admin.dashboard'))
    
    return render_template('admin_login.html')


# ──────────────────────────────────────────────
# LOGOUT
# ──────────────────────────────────────────────
@auth_bp.route('/logout')
@login_required
def logout():
    """
    Logout for all user types
    """
    user_type = type(current_user).__name__
    
    logout_user()
    session.clear()
    
    flash('You have been logged out successfully.', 'success')
    
    if user_type == 'Admin':
        return redirect(url_for('auth.admin_login'))
    else:
        return redirect(url_for('public.index'))


# ════════════════════════════════════════════════
# ════════════════════════════════════════════════
# GOOGLE OAUTH ROUTES
# ════════════════════════════════════════════════
# ════════════════════════════════════════════════

# ──────────────────────────────────────────────
# GOOGLE LOGIN — Redirect to Google
# ──────────────────────────────────────────────
@auth_bp.route('/google/login')
def google_login():
    """
    Redirect the user to Google for authentication.
    Optional query param: ?type=shopkeeper to sign up as shopkeeper.
    """
    if current_user.is_authenticated:
        if isinstance(current_user, Customer):
            return redirect(url_for('customer.dashboard'))
        elif isinstance(current_user, User):
            return redirect(url_for('shopkeeper.dashboard'))
        elif isinstance(current_user, Admin):
            return redirect(url_for('admin.dashboard'))
    
    # Which role are they trying to log in as? Default: customer
    account_type = request.args.get('type', 'customer')
    
    # Store in session so we know after callback
    session['oauth_account_type'] = account_type
    
    # Where Google should send them back to
    redirect_uri = url_for('auth.google_callback', _external=True)
    
    # Trigger the redirect
    google = oauth.create_client('google')
    return google.authorize_redirect(redirect_uri)


# ──────────────────────────────────────────────
# GOOGLE CALLBACK — Handle Google's response
# ──────────────────────────────────────────────
@auth_bp.route('/google/callback')
def google_callback():
    """
    Google redirects here after the user authenticates.
    We:
      1. Exchange code for token
      2. Fetch user info
      3. Find or create the account
      4. Log them in
    """
    # Get which role they were signing up as
    account_type = session.pop('oauth_account_type', 'customer')
    
    try:
        google = oauth.create_client('google')
        token = google.authorize_access_token()
    except Exception as e:
        print(f'[OAuth ERROR] authorize_access_token failed: {e}')
        flash('Google login failed. Please try again.', 'danger')
        return redirect(url_for('auth.login'))
    
    user_info = get_google_user_info(token)
    
    if not user_info:
        flash('Could not retrieve your Google account info.', 'danger')
        return redirect(url_for('auth.login'))
    
    email = user_info['email']
    google_id = user_info['google_id']
    name = user_info['name']
    
    # ─────────────────────────────────
    # CASE 1: Customer signup/login
    # ─────────────────────────────────
    if account_type == 'customer':
        # Try to find existing customer by google_id
        customer = Customer.query.filter_by(google_id=google_id).first()
        
        # Or by email
        if not customer:
            customer = Customer.query.filter_by(email=email).first()
        
        if customer:
            # Existing account — link Google if not already linked
            if not customer.google_id:
                customer.google_id = google_id
            
            # Mark verified (Google verified the email)
            if not customer.is_verified:
                customer.is_verified = True
            
            # Update auth_provider
            if customer.auth_provider == 'email':
                customer.auth_provider = 'both'
            elif not customer.auth_provider:
                customer.auth_provider = 'google'
            
            customer.last_login = datetime.utcnow()
            db.session.commit()
            
            login_user(customer, remember=True)
            flash(f'Welcome back, {customer.name}!', 'success')
            return redirect(url_for('customer.dashboard'))
        
        # New customer — create account
        # Check if email is used by a shopkeeper (conflict)
        if User.query.filter_by(email=email).first():
            flash('This email is registered as a shopkeeper. Please use shopkeeper login.', 'warning')
            return redirect(url_for('auth.login'))
        
        customer = Customer(
            name=name,
            email=email,
            phone=None,
            city=None,
            is_active=True,
            is_verified=True,          # Google verified it
            google_id=google_id,
            auth_provider='google',
            created_at=datetime.utcnow(),
            last_login=datetime.utcnow()
        )
        # Set a random unusable password (they'll always use Google)
        import secrets
        customer.set_password(secrets.token_hex(32))
        
        try:
            db.session.add(customer)
            db.session.commit()
            login_user(customer, remember=True)
            flash(f'Welcome to LocalShop, {name}!', 'success')
            return redirect(url_for('customer.dashboard'))
        except Exception as e:
            db.session.rollback()
            print(f'[OAuth ERROR] Customer creation failed: {e}')
            flash('Could not create your account. Please try again.', 'danger')
            return redirect(url_for('auth.login'))
    
    # ─────────────────────────────────
    # CASE 2: Shopkeeper signup/login
    # ─────────────────────────────────
    elif account_type == 'shopkeeper':
        # Try by google_id
        user = User.query.filter_by(google_id=google_id).first()
        
        # Or by email
        if not user:
            user = User.query.filter_by(email=email).first()
        
        if user:
            # Existing shopkeeper — link Google
            if not user.google_id:
                user.google_id = google_id
            
            if not user.is_verified:
                user.is_verified = True
            
            if user.auth_provider == 'email':
                user.auth_provider = 'both'
            elif not user.auth_provider:
                user.auth_provider = 'google'
            
            user.last_login = datetime.utcnow()
            db.session.commit()
            
            login_user(user, remember=True)
            flash(f'Welcome back, {user.username}!', 'success')
            return redirect(url_for('shopkeeper.dashboard'))
        
        # New shopkeeper — must generate a unique username
        # Use the part of email before @ as base, sanitize it
        base_username = re.sub(r'[^a-z0-9_]', '', email.split('@')[0].lower())
        if not base_username or len(base_username) < 3:
            base_username = 'shop' + secrets.token_hex(3)
        base_username = base_username[:26]  # leave room for suffix
        
        username = base_username
        counter = 1
        while User.query.filter_by(username=username).first():
            username = f'{base_username}{counter}'
            counter += 1
            if counter > 999:
                username = 'shop' + secrets.token_hex(6)
                break
        
        # Username is now unique
        # Check if email conflicts with a customer
        if Customer.query.filter_by(email=email).first():
            flash('This email is registered as a customer. Please use customer login.', 'warning')
            return redirect(url_for('auth.login'))
        
        # Create the shopkeeper
        user = User(
            username=username,
            phone=None,              # Optional for Google users
            email=email,
            city=None,
            user_type='shopkeeper',
            shop_limit=1,
            is_active=True,
            is_verified=True,
            google_id=google_id,
            auth_provider='google',
            created_at=datetime.utcnow(),
            last_login=datetime.utcnow()
        )
        import secrets
        user.set_password(secrets.token_hex(32))
        
        try:
            db.session.add(user)
            db.session.commit()
            login_user(user, remember=True)
            flash(
                f'Welcome to LocalShop! Your username is "{username}". '
                f'Please add your shop to get started.',
                'success'
            )
            return redirect(url_for('shopkeeper.add_shop'))
        except Exception as e:
            db.session.rollback()
            print(f'[OAuth ERROR] Shopkeeper creation failed: {e}')
            flash('Could not create your account. Please try again.', 'danger')
            return redirect(url_for('auth.login'))
    
    # Fallback (shouldn't happen)
    flash('Unknown account type.', 'danger')
    return redirect(url_for('auth.login'))


# ──────────────────────────────────────────────
# LINK GOOGLE TO EXISTING ACCOUNT
# ──────────────────────────────────────────────
@auth_bp.route('/google/link')
@login_required
def link_google():
    """
    Logged-in user clicks "Link Google" to connect their account.
    Redirects to Google with a special marker in session.
    """
    # Mark that we're doing a link, not a login
    session['oauth_mode'] = 'link'
    
    # Remember who they are
    session['oauth_link_user_id'] = current_user.get_id()
    
    redirect_uri = url_for('auth.link_google_callback', _external=True)
    google = oauth.create_client('google')
    return google.authorize_redirect(redirect_uri)


@auth_bp.route('/google/link/callback')
@login_required
def link_google_callback():
    """
    Callback for linking Google to existing account.
    """
    mode = session.pop('oauth_mode', None)
    link_user_id = session.pop('oauth_link_user_id', None)
    
    if mode != 'link' or not link_user_id:
        flash('Invalid Google link request.', 'danger')
        return redirect(url_for('customer.dashboard' if isinstance(current_user, Customer) else 'shopkeeper.dashboard'))
    
    try:
        google = oauth.create_client('google')
        token = google.authorize_access_token()
    except Exception as e:
        print(f'[OAuth ERROR] link callback failed: {e}')
        flash('Could not link Google account.', 'danger')
        return redirect(request.referrer or url_for('public.index'))
    
    user_info = get_google_user_info(token)
    if not user_info:
        flash('Could not retrieve Google info.', 'danger')
        return redirect(request.referrer or url_for('public.index'))
    
    google_id = user_info['google_id']
    email = user_info['email']
    
    # Link based on current_user type
    if isinstance(current_user, Customer):
        # Make sure this Google ID isn't linked to someone else
        existing = Customer.query.filter_by(google_id=google_id).first()
        if existing and existing.id != current_user.id:
            flash('This Google account is already linked to another user.', 'danger')
            return redirect(url_for('auth.customer_profile'))
        
        current_user.google_id = google_id
        if current_user.auth_provider == 'email':
            current_user.auth_provider = 'both'
        if not current_user.is_verified:
            current_user.is_verified = True
        db.session.commit()
        
        flash('Google account linked successfully! You can now login with Google.', 'success')
        return render_template('auth/link_google_success.html', user_type='customer')
    
    elif isinstance(current_user, User):
        existing = User.query.filter_by(google_id=google_id).first()
        if existing and existing.id != current_user.id:
            flash('This Google account is already linked to another shopkeeper.', 'danger')
            return redirect(url_for('auth.shop_settings'))
        
        current_user.google_id = google_id
        if current_user.auth_provider == 'email':
            current_user.auth_provider = 'both'
        if not current_user.is_verified:
            current_user.is_verified = True
        db.session.commit()
        
        flash('Google account linked successfully! You can now login with Google.', 'success')
        return render_template('auth/link_google_success.html', user_type='shopkeeper')
    
    flash('Unknown account type.', 'danger')
    return redirect(url_for('public.index'))


# ════════════════════════════════════════════════
# ════════════════════════════════════════════════
# EMAIL VERIFICATION ROUTES
# ════════════════════════════════════════════════
# ════════════════════════════════════════════════

# ──────────────────────────────────────────────
# VERIFY PENDING PAGE
# ──────────────────────────────────────────────
@auth_bp.route('/verify-pending')
def verify_pending():
    """
    Shown after signup — "Check your email" page.
    Also shown when user hits a gated route but is unverified.
    """
    if not current_user.is_authenticated:
        flash('Please login first.', 'warning')
        return redirect(url_for('auth.login'))
    
    # If already verified, redirect to appropriate dashboard
    if getattr(current_user, 'is_verified', False):
        if isinstance(current_user, Customer):
            return redirect(url_for('customer.dashboard'))
        elif isinstance(current_user, User):
            return redirect(url_for('shopkeeper.dashboard'))
        elif isinstance(current_user, Admin):
            return redirect(url_for('admin.dashboard'))
    
    user_email = getattr(current_user, 'email', '')
    
    return render_template('auth/verify_pending.html',
                           user_email=user_email)


# ──────────────────────────────────────────────
# VERIFY EMAIL (click from email)
# ──────────────────────────────────────────────
@auth_bp.route('/verify-email/<token>')
def verify_email(token):
    """
    Handles the click from the verification email.
    Sets is_verified=True and redirects to success page.
    """
    user_id, user_type = verify_verification_token(token)
    
    if not user_id or not user_type:
        return render_template('auth/verify_email.html',
                               success=False,
                               message='This verification link is invalid or has expired.')
    
    user = None
    if user_type == 'customer':
        user = Customer.query.get(user_id)
    elif user_type == 'shopkeeper':
        user = User.query.get(user_id)
    
    if not user:
        return render_template('auth/verify_email.html',
                               success=False,
                               message='Account not found. Please register again.')
    
    if user.is_verified:
        return render_template('auth/verify_email.html',
                               success=True,
                               already_verified=True,
                               message='Your email is already verified. You can continue.')
    
    try:
        user.is_verified = True
        user.verification_sent_at = None
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f'Verify error: {e}')
        return render_template('auth/verify_email.html',
                               success=False,
                               message='Could not verify. Please try again.')
    
    return render_template('auth/verify_success.html',
                           user_type=user_type)


# ──────────────────────────────────────────────
# VERIFY SUCCESS PAGE
# ──────────────────────────────────────────────
@auth_bp.route('/verified')
def verify_success():
    """
    Standalone success page.
    """
    if current_user.is_authenticated:
        user_type = 'customer' if isinstance(current_user, Customer) else (
                    'shopkeeper' if isinstance(current_user, User) else 'admin')
    else:
        user_type = None
    
    return render_template('auth/verify_success.html',
                           user_type=user_type)


# ──────────────────────────────────────────────
# RESEND VERIFICATION EMAIL
# ──────────────────────────────────────────────
@auth_bp.route('/resend-verification', methods=['POST'])
def resend_verification():
    """
    Resends the verification email.
    Has a 60-second cooldown (configurable).
    """
    if not current_user.is_authenticated:
        flash('Please login first.', 'warning')
        return redirect(url_for('auth.login'))
    
    if getattr(current_user, 'is_verified', False):
        flash('Your email is already verified.', 'info')
        return redirect(url_for('auth.verify_pending'))
    
    if isinstance(current_user, Customer):
        user_type = 'customer'
    elif isinstance(current_user, User):
        user_type = 'shopkeeper'
    else:
        flash('Unknown account type.', 'danger')
        return redirect(url_for('auth.verify_pending'))
    
    from flask import current_app
    cooldown = current_app.config.get('RESEND_COOLDOWN_SECONDS', 60)
    now = datetime.utcnow()
    
    if current_user.verification_sent_at:
        elapsed = (now - current_user.verification_sent_at).total_seconds()
        if elapsed < cooldown:
            wait = int(cooldown - elapsed)
            flash(f'Please wait {wait} more seconds before requesting another email.', 'warning')
            return redirect(url_for('auth.verify_pending'))
    
    try:
        token = generate_verification_token(current_user, user_type)
        verify_url = url_for('auth.verify_email', token=token, _external=True)
        send_verification_email(current_user, user_type, verify_url)
        
        current_user.verification_sent_at = now
        db.session.commit()
        
        flash('Verification email sent! Check your inbox.', 'success')
    except Exception as e:
        db.session.rollback()
        print(f'Resend error: {e}')
        flash('Could not send email. Please try again later.', 'danger')
    
    return redirect(url_for('auth.verify_pending'))


# ════════════════════════════════════════════════
# ════════════════════════════════════════════════
# FORGOT PASSWORD / RESET PASSWORD ROUTES
# ════════════════════════════════════════════════
# ════════════════════════════════════════════════

# ──────────────────────────────────────────────
# FORGOT PASSWORD
# ──────────────────────────────────────────────
@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    """
    User enters their email → we send reset link.
    Never reveals whether the email exists (security).
    """
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        
        if not email:
            flash('Please enter your email.', 'danger')
            return render_template('auth/forgot_password.html')
        
        customer = Customer.query.filter_by(email=email).first()
        user = User.query.filter_by(email=email).first()
        
        target = None
        user_type = None
        
        if customer:
            target = customer
            user_type = 'customer'
        elif user:
            target = user
            user_type = 'shopkeeper'
        
        if target:
            try:
                token = generate_reset_token(target, user_type)
                reset_url = url_for('auth.reset_password', token=token, _external=True)
                send_password_reset_email(target, user_type, reset_url)
            except Exception as e:
                print(f'Forgot password error: {e}')
        
        flash('If an account exists with that email, we\'ve sent a password reset link.', 'success')
        return redirect(url_for('auth.forgot_password'))
    
    return render_template('auth/forgot_password.html')


# ──────────────────────────────────────────────
# RESET PASSWORD
# ──────────────────────────────────────────────
@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    """
    User clicks link in reset email → enters new password.
    """
    user_id, user_type = verify_reset_token(token)
    
    if not user_id or not user_type:
        flash('This password reset link is invalid or has expired.', 'danger')
        return redirect(url_for('auth.forgot_password'))
    
    user = None
    if user_type == 'customer':
        user = Customer.query.get(user_id)
    elif user_type == 'shopkeeper':
        user = User.query.get(user_id)
    
    if not user:
        flash('Account not found.', 'danger')
        return redirect(url_for('auth.forgot_password'))
    
    if request.method == 'POST':
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        if len(new_password) < 6:
            flash('Password must be at least 6 characters.', 'danger')
            return render_template('auth/reset_password.html', token=token)
        
        if new_password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return render_template('auth/reset_password.html', token=token)
        
        try:
            user.set_password(new_password)
            db.session.commit()
            flash('Password reset successfully! Please login with your new password.', 'success')
            return redirect(url_for('auth.login'))
        except Exception as e:
            db.session.rollback()
            print(f'Reset error: {e}')
            flash('Could not reset password. Please try again.', 'danger')
            return render_template('auth/reset_password.html', token=token)
    
    return render_template('auth/reset_password.html', token=token)


# ──────────────────────────────────────────────
# CUSTOMER PROFILE
# ──────────────────────────────────────────────
@auth_bp.route('/profile', methods=['GET', 'POST'])
@customer_required
def customer_profile():
    """
    Customer profile - view and edit
    """
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        phone = request.form.get('phone', '').strip()
        city = request.form.get('city', '').strip()
        
        current_user.name = name if name else current_user.name
        current_user.phone = phone if phone else current_user.phone
        current_user.city = city if city else current_user.city
        
        try:
            db.session.commit()
            flash('Profile updated successfully!', 'success')
        except Exception as e:
            db.session.rollback()
            flash('Failed to update profile.', 'danger')
            print(f'Error: {e}')
        
        return redirect(url_for('auth.customer_profile'))
    
    return render_template('user/profile.html')


# ──────────────────────────────────────────────
# CUSTOMER CHANGE PASSWORD
# ──────────────────────────────────────────────
@auth_bp.route('/change-password', methods=['POST'])
@customer_required
def change_password():
    """
    Customer change password
    """
    current_password = request.form.get('current_password', '')
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')
    
    if not current_user.check_password(current_password):
        flash('Current password is incorrect.', 'danger')
        return redirect(url_for('auth.customer_profile'))
    
    if len(new_password) < 6:
        flash('New password must be at least 6 characters.', 'danger')
        return redirect(url_for('auth.customer_profile'))
    
    if new_password != confirm_password:
        flash('New passwords do not match.', 'danger')
        return redirect(url_for('auth.customer_profile'))
    
    current_user.set_password(new_password)
    db.session.commit()
    
    flash('Password changed successfully!', 'success')
    return redirect(url_for('auth.customer_profile'))


# ──────────────────────────────────────────────
# SHOPKEEPER SETTINGS
# ──────────────────────────────────────────────
@auth_bp.route('/shop/settings', methods=['GET', 'POST'])
@shopkeeper_required
def shop_settings():
    """
    Shopkeeper account settings
    """
    if request.method == 'POST':
        current_user.city = request.form.get('city', current_user.city).strip() if request.form.get('city') else None
        
        new_email = request.form.get('email', '').strip().lower()
        if new_email and new_email != current_user.email:
            if User.query.filter_by(email=new_email).first():
                flash('Email already in use.', 'danger')
                return redirect(url_for('auth.shop_settings'))
            current_user.email = new_email
        elif not new_email:
            current_user.email = None
        
        try:
            db.session.commit()
            flash('Settings updated successfully!', 'success')
        except Exception as e:
            db.session.rollback()
            flash('Failed to update settings.', 'danger')
            print(f'Error: {e}')
        
        return redirect(url_for('auth.shop_settings'))
    
    return render_template('shopkeeper/settings.html')


# ──────────────────────────────────────────────
# SHOPKEEPER CHANGE PASSWORD
# ──────────────────────────────────────────────
@auth_bp.route('/shop/change-password', methods=['POST'])
@shopkeeper_required
def shop_change_password():
    """
    Shopkeeper change password
    """
    current_password = request.form.get('current_password', '')
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')
    
    if not current_user.check_password(current_password):
        flash('Current password is incorrect.', 'danger')
        return redirect(url_for('auth.shop_settings'))
    
    if len(new_password) < 6:
        flash('New password must be at least 6 characters.', 'danger')
        return redirect(url_for('auth.shop_settings'))
    
    if new_password != confirm_password:
        flash('New passwords do not match.', 'danger')
        return redirect(url_for('auth.shop_settings'))
    
    current_user.set_password(new_password)
    db.session.commit()
    
    flash('Password changed successfully!', 'success')
    return redirect(url_for('auth.shop_settings'))