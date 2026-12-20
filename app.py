from flask import Flask, render_template, redirect, url_for, flash, request
from flask_login import LoginManager, current_user, login_required
from flask_migrate import Migrate
from datetime import datetime
import os

# ──────────────────────────────────────────────
# INITIALIZE EXTENSIONS (db comes from models.py)
# ──────────────────────────────────────────────
login_manager = LoginManager()
migrate = Migrate()

# ──────────────────────────────────────────────
# CREATE APP FUNCTION
# ──────────────────────────────────────────────
def create_app(config_class='default'):
    """
    Application Factory Pattern
    Creates and configures the Flask app
    """
    app = Flask(__name__)
    
    # Load configuration
    from config import config_dict
    app.config.from_object(config_dict[config_class])
    
    # Initialize database from models.py
    from models import db
    db.init_app(app)
    
    # Initialize Flask-Migrate
    migrate.init_app(app, db)
    
    # Initialize login manager
    login_manager.init_app(app)
    
    # Login manager settings
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Please login to access this page.'
    login_manager.login_message_category = 'warning'
    
    # ──────────────────────────────────────────────
    # INITIALIZE GOOGLE OAUTH
    # ──────────────────────────────────────────────
    from services.oauth_service import init_oauth
    init_oauth(app)
    
    # ──────────────────────────────────────────────
    # REGISTER BLUEPRINTS
    # ──────────────────────────────────────────────
    from routes.public import public_bp
    from routes.customer import customer_bp
    from routes.shopkeeper import shopkeeper_bp
    from routes.admin import admin_bp
    from auth import auth_bp
    
    app.register_blueprint(public_bp)
    app.register_blueprint(customer_bp)
    app.register_blueprint(shopkeeper_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(auth_bp)
    
    # ──────────────────────────────────────────────
    # CREATE UPLOAD FOLDERS IF NOT EXIST
    # ──────────────────────────────────────────────
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.config['SHOP_UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.config['PRODUCT_UPLOAD_FOLDER'], exist_ok=True)
    
    # ──────────────────────────────────────────────
    # CREATE DATABASE TABLES (Auto-migration)
    # ──────────────────────────────────────────────
    with app.app_context():
        # Import all models
        from models import Admin, Customer, User, Shop, Category, Product, Order, OrderItem, Review, Favorite, Subscription, Offer, SearchLog, SearchSynonym, SearchQuery, EmailLog
        
        # Create all tables if not exist
        db.create_all()
        
        # Auto-migrate: Add missing columns
        try:
            from sqlalchemy import inspect, text
            inspector = inspect(db.engine)
            
            # Products table
            if 'products' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('products')]
                if 'rejection_reason' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE products ADD COLUMN rejection_reason VARCHAR(500)"))
                    print("[OK] Added rejection_reason to products")
                if 'search_tags' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE products ADD COLUMN search_tags TEXT"))
                    print("[OK] Added search_tags to products")
            
            # Categories table
            if 'categories' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('categories')]
                if 'search_keywords' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE categories ADD COLUMN search_keywords TEXT"))
                    print("[OK] Added search_keywords to categories")
            
            # Shops table
            if 'shops' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('shops')]
                
                if 'rejection_reason' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE shops ADD COLUMN rejection_reason VARCHAR(500)"))
                    print("[OK] Added rejection_reason to shops")
                
                if 'user_id' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE shops ADD COLUMN user_id INTEGER REFERENCES users(id)"))
                    print("[OK] Added user_id to shops")
                
                if 'shop_photo_1' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE shops ADD COLUMN shop_photo_1 VARCHAR(255)"))
                    print("[OK] Added shop_photo_1 to shops")
                
                if 'shop_photo_2' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE shops ADD COLUMN shop_photo_2 VARCHAR(255)"))
                    print("[OK] Added shop_photo_2 to shops")
                
                if 'shop_photo_3' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE shops ADD COLUMN shop_photo_3 VARCHAR(255)"))
                    print("[OK] Added shop_photo_3 to shops")
            
            # Reviews table
            if 'reviews' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('reviews')]
                
                if 'review_type' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE reviews ADD COLUMN review_type VARCHAR(20) DEFAULT 'shop'"))
                    print("[OK] Added review_type to reviews")
                
                if 'product_id' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE reviews ADD COLUMN product_id INTEGER REFERENCES products(id)"))
                    print("[OK] Added product_id to reviews")
                
                if 'is_flagged' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE reviews ADD COLUMN is_flagged BOOLEAN DEFAULT 0"))
                    print("[OK] Added is_flagged to reviews")
                
                if 'flag_reason' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE reviews ADD COLUMN flag_reason VARCHAR(500)"))
                    print("[OK] Added flag_reason to reviews")
                
                if 'flagged_at' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE reviews ADD COLUMN flagged_at DATETIME"))
                    print("[OK] Added flagged_at to reviews")
                
                if 'flagged_by_admin_id' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE reviews ADD COLUMN flagged_by_admin_id INTEGER REFERENCES admins(id)"))
                    print("[OK] Added flagged_by_admin_id to reviews")
            
            # ──────────────────────────────────────────
            # FRESHNESS MIGRATION (Products)
            # ──────────────────────────────────────────
            if 'products' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('products')]
                
                if 'last_verified_at' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE products ADD COLUMN last_verified_at DATETIME"))
                    print("[OK] Added last_verified_at to products")
                
                if 'verified_by' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE products ADD COLUMN verified_by VARCHAR(20) DEFAULT 'system'"))
                    print("[OK] Added verified_by to products")
                
                if 'verification_count' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE products ADD COLUMN verification_count INTEGER DEFAULT 0"))
                    print("[OK] Added verification_count to products")
            
            # ──────────────────────────────────────────
            # FRESHNESS MIGRATION (Shops)
            # ──────────────────────────────────────────
            if 'shops' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('shops')]
                
                if 'last_verified_activity' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE shops ADD COLUMN last_verified_activity DATETIME"))
                    print("[OK] Added last_verified_activity to shops")
                
                if 'freshness_score' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE shops ADD COLUMN freshness_score FLOAT DEFAULT 100.0"))
                    print("[OK] Added freshness_score to shops")
            
            # ──────────────────────────────────────────
            # VERIFICATION MIGRATION (Customers)
            # ──────────────────────────────────────────
            if 'customers' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('customers')]
                
                if 'is_verified' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE customers ADD COLUMN is_verified BOOLEAN DEFAULT 0"))
                    print("[OK] Added is_verified to customers")
                
                if 'google_id' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE customers ADD COLUMN google_id VARCHAR(120)"))
                    print("[OK] Added google_id to customers")
                
                if 'auth_provider' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE customers ADD COLUMN auth_provider VARCHAR(20) DEFAULT 'email'"))
                    print("[OK] Added auth_provider to customers")
                
                if 'verification_sent_at' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE customers ADD COLUMN verification_sent_at DATETIME"))
                    print("[OK] Added verification_sent_at to customers")
            
            # ──────────────────────────────────────────
            # VERIFICATION MIGRATION (Users / Shopkeepers)
            # ──────────────────────────────────────────
            if 'users' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('users')]
                
                if 'is_verified' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN is_verified BOOLEAN DEFAULT 0"))
                    print("[OK] Added is_verified to users")
                
                if 'google_id' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN google_id VARCHAR(120)"))
                    print("[OK] Added google_id to users")
                
                if 'auth_provider' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN auth_provider VARCHAR(20) DEFAULT 'email'"))
                    print("[OK] Added auth_provider to users")
                
                if 'verification_sent_at' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN verification_sent_at DATETIME"))
                    print("[OK] Added verification_sent_at to users")
            
            # ──────────────────────────────────────────
            # CASHFREE MIGRATION (Subscriptions)
            # ──────────────────────────────────────────
            if 'subscriptions' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('subscriptions')]
                
                if 'cashfree_order_id' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE subscriptions ADD COLUMN cashfree_order_id VARCHAR(100)"))
                    print("[OK] Added cashfree_order_id to subscriptions")
                
                if 'cashfree_payment_id' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE subscriptions ADD COLUMN cashfree_payment_id VARCHAR(100)"))
                    print("[OK] Added cashfree_payment_id to subscriptions")
                
                if 'currency' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE subscriptions ADD COLUMN currency VARCHAR(10) DEFAULT 'INR'"))
                    print("[OK] Added currency to subscriptions")
        except Exception as e:
            print(f"Migration check: {e}")
        
        # Create default admin if not exists
        create_default_admin()
        
        # Create default categories if not exists
        create_default_categories()

        # Seed default search synonyms if not exists
        seed_default_synonyms()
    
    # ──────────────────────────────────────────────
    # ERROR HANDLERS
    # ──────────────────────────────────────────────
    @app.errorhandler(404)
    def not_found_error(error):
        return render_template('error.html', 
                               error_code=404, 
                               error_message='Page not found'), 404
    
    @app.errorhandler(403)
    def forbidden_error(error):
        return render_template('error.html', 
                               error_code=403, 
                               error_message='Access forbidden'), 403
    
    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        return render_template('error.html', 
                               error_code=500, 
                               error_message='Internal server error'), 500
    
    # ──────────────────────────────────────────────
    # CONTEXT PROCESSORS (Available in all templates)
    # ──────────────────────────────────────────────
    @app.context_processor
    def inject_globals():
        """
        Makes these variables available in all templates
        """
        from models import Category
        categories = Category.query.filter_by(is_active=True).all()
        return {
            'current_year': datetime.now().year,
            'all_categories': categories,
            'current_user': current_user,
            'app_name': 'LocalShop'
        }
    
    # ──────────────────────────────────────────────
    # TEMPLATE FILTERS
    # ──────────────────────────────────────────────
    @app.template_filter('currency')
    def currency_filter(value):
        """Format number as Indian Rupees"""
        if value is None:
            return '₹0'
        return f'₹{int(value):,}'
    
    @app.template_filter('date_format')
    def date_format_filter(value, format='%d %b %Y'):
        """Format date"""
        if value is None:
            return ''
        return value.strftime(format)
    
    @app.template_filter('time_ago')
    def time_ago_filter(value):
        """Convert datetime to 'time ago' format"""
        if value is None:
            return ''
        
        now = datetime.utcnow()
        diff = now - value
        
        if diff.days > 365:
            years = diff.days // 365
            return f'{years} year{"s" if years > 1 else ""} ago'
        elif diff.days > 30:
            months = diff.days // 30
            return f'{months} month{"s" if months > 1 else ""} ago'
        elif diff.days > 0:
            return f'{diff.days} day{"s" if diff.days > 1 else ""} ago'
        elif diff.seconds > 3600:
            hours = diff.seconds // 3600
            return f'{hours} hour{"s" if hours > 1 else ""} ago'
        elif diff.seconds > 60:
            minutes = diff.seconds // 60
            return f'{minutes} minute{"s" if minutes > 1 else ""} ago'
        else:
            return 'just now'
    
    return app


# ──────────────────────────────────────────────
# USER LOADER FOR FLASK-LOGIN
# ──────────────────────────────────────────────
@login_manager.user_loader
def load_user(user_id):
    """
    Flask-Login uses this to load user from session
    Composite ID: "customer_1", "user_5", "admin_1"
    """
    from models import Customer, User, Admin
    
    try:
        user_type, id = user_id.split('_')
        
        if user_type == 'customer':
            return Customer.query.get(int(id))
        elif user_type == 'user':
            return User.query.get(int(id))
        elif user_type == 'admin':
            return Admin.query.get(int(id))
    except:
        return None
    
    return None


# ──────────────────────────────────────────────
# HELPER FUNCTIONS
# ──────────────────────────────────────────────
def create_default_admin():
    """
    Create admin account if not exists
    """
    from models import Admin, db
    from werkzeug.security import generate_password_hash
    
    email = os.getenv('ADMIN_EMAIL', 'admin@localshop.com')
    password = os.getenv('ADMIN_PASSWORD', 'admin123')
    
    admin = Admin.query.filter_by(email=email).first()
    if not admin:
        admin = Admin(
            email=email,
            password_hash=generate_password_hash(password),
            name='Admin'
        )
        db.session.add(admin)
        db.session.commit()
        print(f"[OK] Default admin created: {email}")
    else:
        print(f"[OK] Admin already exists: {email}")


def create_default_categories():
    """
    Create default categories if not exist
    """
    from models import Category, db
    
    default_categories = [
        'Electronics',
        'Footwear',
        'Clothing',
        'Accessories',
        'Mobile Phones',
        'TV & Appliances',
        'Watches',
        'Bags'
    ]
    
    for cat_name in default_categories:
        category = Category.query.filter_by(name=cat_name).first()
        if not category:
            category = Category(
                name=cat_name,
                slug=cat_name.lower().replace(' ', '-').replace('&', 'and'),
                is_active=True
            )
            db.session.add(category)
    
    db.session.commit()
    print("[OK] Default categories created")


def seed_default_synonyms():
    """
    Seed preset default synonyms if table is empty
    """
    from models import SearchSynonym, db
    
    if SearchSynonym.query.first():
        return
    
    presets = [
        ('mobile', 'phone, smartphone, cell, cellphone, ios, android'),
        ('tv', 'television, smart tv, led tv, oled, 4k tv'),
        ('tshirt', 't-shirt, tee, top, casual wear'),
        ('laptop', 'notebook, computer, pc, macbook'),
        ('shoes', 'footwear, sneakers, chappal, boots, loafers'),
        ('watch', 'wristwatch, timepiece, smart watch, smartwatch'),
        ('headphone', 'earphone, earbuds, headset, audio, bluetooth headphone'),
        ('refrigerator', 'fridge, single door, double door, cooling'),
        ('washing machine', 'washer, laundry, front load, top load'),
        ('camera', 'dslr, lens, cam, mirrorless'),
        ('shirt', 'top, formal shirt, casual shirt'),
        ('pants', 'trousers, jeans, denim, trackpants'),
        ('ac', 'air conditioner, cooler, split ac, inverter ac'),
        ('table', 'desk, furniture, dining table, study table'),
        ('chair', 'seat, furniture, office chair, gaming chair'),
        ('bag', 'backpack, luggage, purse, handbag, travel bag'),
        ('perfume', 'scent, fragrance, deodorant, deo, eau de parfum'),
        ('cycle', 'bicycle, bike, gear cycle'),
        ('tablet', 'tab, ipad, android tablet'),
        ('speaker', 'soundbar, audio, bluetooth speaker, woofer')
    ]
    
    for primary, syns in presets:
        syn_obj = SearchSynonym(primary_word=primary.lower().strip(), synonyms=syns.lower().strip())
        db.session.add(syn_obj)
    
    db.session.commit()
    print("[OK] Default search synonyms seeded")


# ──────────────────────────────────────────────
# MAIN ENTRY POINT
# ──────────────────────────────────────────────
if __name__ == '__main__':
    app = create_app('development')
    app.run(
        host='0.0.0.0',
        port=5000,
        debug=True
    )