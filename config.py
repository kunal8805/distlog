import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

class Config:
    # ──────────────────────────────────────────────
    # SECURITY
    # ──────────────────────────────────────────────
    SECRET_KEY = os.getenv('SECRET_KEY', 'your-secret-key-here-change-in-production')
    WTF_CSRF_SECRET_KEY = os.getenv('WTF_CSRF_SECRET_KEY', 'csrf-secret-key-here')
    
    # ──────────────────────────────────────────────
    # DATABASE
    # ──────────────────────────────────────────────
    # Use PostgreSQL in production, SQLite for development
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', 'sqlite:///localshop.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_recycle': 300,
        'pool_pre_ping': True,
    }
    
    # ──────────────────────────────────────────────
    # FILE UPLOADS
    # ──────────────────────────────────────────────
    UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads')
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5MB max file size
    
    # Allowed image extensions
    ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
    
    # Separate folders for shops and products
    SHOP_UPLOAD_FOLDER = os.path.join(UPLOAD_FOLDER, 'shops')
    PRODUCT_UPLOAD_FOLDER = os.path.join(UPLOAD_FOLDER, 'products')
    
    # ──────────────────────────────────────────────
    # SESSION
    # ──────────────────────────────────────────────
    SESSION_COOKIE_NAME = 'localshop_session'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = False  # Set True in production (HTTPS)
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = 30 * 24 * 60 * 60  # 30 days
    
    # ──────────────────────────────────────────────
    # ADMIN CREDENTIALS
    # ──────────────────────────────────────────────
    ADMIN_EMAIL = os.getenv('ADMIN_EMAIL', 'admin@localshop.com')
    ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', 'admin123')
    
    # ──────────────────────────────────────────────
    # LOCATION & MAPS
    # ──────────────────────────────────────────────
    GOOGLE_MAPS_API_KEY = os.getenv('GOOGLE_MAPS_API_KEY', '')
    DEFAULT_CITY = os.getenv('DEFAULT_CITY', 'Your City')
    DEFAULT_LATITUDE = float(os.getenv('DEFAULT_LATITUDE', '0.0'))
    DEFAULT_LONGITUDE = float(os.getenv('DEFAULT_LONGITUDE', '0.0'))
    MAX_SEARCH_DISTANCE_KM = int(os.getenv('MAX_SEARCH_DISTANCE_KM', '50'))
    
    # ──────────────────────────────────────────────
    # PAYMENT — RAZORPAY (kept for future)
    # ──────────────────────────────────────────────
    RAZORPAY_KEY_ID = os.getenv('RAZORPAY_KEY_ID', '')
    RAZORPAY_KEY_SECRET = os.getenv('RAZORPAY_KEY_SECRET', '')
    RAZORPAY_WEBHOOK_SECRET = os.getenv('RAZORPAY_WEBHOOK_SECRET', '')

    # ──────────────────────────────────────────────
    # PAYMENT — CASHFREE
    # ──────────────────────────────────────────────
    CASHFREE_APP_ID = os.getenv('CASHFREE_APP_ID', '')
    CASHFREE_SECRET_KEY = os.getenv('CASHFREE_SECRET_KEY', '')
    CASHFREE_WEBHOOK_SECRET = os.getenv('CASHFREE_WEBHOOK_SECRET', '')
    CASHFREE_ENV = os.getenv('CASHFREE_ENV', 'sandbox')  # 'sandbox' or 'production'
    
    # ──────────────────────────────────────────────
    # SMS (For OTP if needed later)
    # ──────────────────────────────────────────────
    SMS_API_KEY = os.getenv('SMS_API_KEY', '')
    SMS_SENDER_ID = os.getenv('SMS_SENDER_ID', '')
    
    # ──────────────────────────────────────────────
    # SUBSCRIPTION PLANS
    # ──────────────────────────────────────────────
    SUBSCRIPTION_PLANS = {
        'starter': {
            'name': 'Starter',
            'price': 299,
            'product_limit': 100,
            'features': ['Basic profile', '100 products', 'Call/WhatsApp buttons']
        },
        'business': {
            'name': 'Business',
            'price': 699,
            'product_limit': 500,
            'features': ['Everything in Starter', '500 products', 'Offers', 'Basic analytics']
        },
        'pro': {
            'name': 'Pro',
            'price': 1499,
            'product_limit': 2000,
            'features': ['Everything in Business', '2000 products', 'Advanced analytics', 'Priority support']
        },
        'enterprise': {
            'name': 'Enterprise',
            'price': 2999,
            'product_limit': 10000,
            'features': ['Everything in Pro', 'Unlimited products', 'Dedicated manager', 'Custom integrations']
        }
    }
    
    # ──────────────────────────────────────────────
    # TRIAL PERIOD
    # ──────────────────────────────────────────────
    FREE_TRIAL_DAYS = 60  # 2 months free trial for shopkeepers
    
    # ──────────────────────────────────────────────
    # PAGINATION
    # ──────────────────────────────────────────────
    PRODUCTS_PER_PAGE = 20
    SHOPS_PER_PAGE = 10
    ORDERS_PER_PAGE = 10
    
    # ──────────────────────────────────────────────
    # IMAGE DIMENSIONS
    # ──────────────────────────────────────────────
    PRODUCT_IMAGE_SIZE = (800, 800)  # Width x Height
    SHOP_COVER_IMAGE_SIZE = (1200, 400)
    SHOP_LOGO_SIZE = (300, 300)
    
    # ──────────────────────────────────────────────
    # DEBUG
    # ──────────────────────────────────────────────
    DEBUG = os.getenv('DEBUG', 'True').lower() == 'true'
    TESTING = False
    
    # ──────────────────────────────────────────────
    # GOOGLE ADS (For monetization)
    # ──────────────────────────────────────────────
    GOOGLE_ADS_CLIENT_ID = os.getenv('GOOGLE_ADS_CLIENT_ID', '')
    GOOGLE_ADS_SLOT_ID = os.getenv('GOOGLE_ADS_SLOT_ID', '')
    
    # ──────────────────────────────────────────────
    # CONTACT INFO
    # ──────────────────────────────────────────────
    SUPPORT_EMAIL = os.getenv('SUPPORT_EMAIL', 'support@localshop.com')
    SUPPORT_PHONE = os.getenv('SUPPORT_PHONE', '')
    WHATSAPP_NUMBER = os.getenv('WHATSAPP_NUMBER', '')

    # ──────────────────────────────────────────────
    # RESEND EMAIL SERVICE
    # ──────────────────────────────────────────────
    RESEND_API_KEY = os.getenv('RESEND_API_KEY', '')
    MAIL_FROM = os.getenv('MAIL_FROM', 'LocalShop <onboarding@resend.dev>')

    # ──────────────────────────────────────────────
    # GOOGLE OAUTH
    # ──────────────────────────────────────────────
    GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID', '')
    GOOGLE_CLIENT_SECRET = os.getenv('GOOGLE_CLIENT_SECRET', '')

    # ──────────────────────────────────────────────
    # VERIFICATION / RESET TOKEN SETTINGS
    # ──────────────────────────────────────────────
    VERIFY_TOKEN_MAX_AGE = 24 * 60 * 60   # 24 hours in seconds
    RESET_TOKEN_MAX_AGE = 60 * 60         # 1 hour in seconds
    RESEND_COOLDOWN_SECONDS = 60          # min 60s between resends


class DevelopmentConfig(Config):
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///localshop.db'


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    # Set your production database URL in .env


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///test.db'
    WTF_CSRF_ENABLED = False


# Dictionary to easily select config
config_dict = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}