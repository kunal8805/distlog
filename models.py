from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from slugify import slugify
import random

# Create db here - this is the ONLY place db is created
db = SQLAlchemy()

# ──────────────────────────────────────────────
# ADMIN MODEL
# ──────────────────────────────────────────────
class Admin(UserMixin, db.Model):
    __tablename__ = 'admins'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def get_id(self):
        return f'admin_{self.id}'
    
    def __repr__(self):
        return f'<Admin {self.email}>'


# ──────────────────────────────────────────────
# CUSTOMER MODEL
# ──────────────────────────────────────────────
class Customer(UserMixin, db.Model):
    __tablename__ = 'customers'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(15), nullable=True)
    city = db.Column(db.String(100), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=True)
    
    # Verification & OAuth
    is_verified = db.Column(db.Boolean, default=False, index=True)
    google_id = db.Column(db.String(120), nullable=True, unique=True)
    auth_provider = db.Column(db.String(20), default='email')  # 'email' / 'google' / 'both'
    verification_sent_at = db.Column(db.DateTime, nullable=True)
    
    # Relationships
    orders = db.relationship('Order', backref='customer', lazy=True)
    reviews = db.relationship('Review', backref='customer', lazy=True)
    favorites = db.relationship('Favorite', backref='customer', lazy=True, cascade='all, delete-orphan')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def get_id(self):
        return f'customer_{self.id}'
    
    def __repr__(self):
        return f'<Customer {self.name} - {self.email}>'


# ──────────────────────────────────────────────
# USER MODEL (Unified login for shopkeepers)
# ──────────────────────────────────────────────
class User(UserMixin, db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    phone = db.Column(db.String(15), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    city = db.Column(db.String(100), nullable=True)
    user_type = db.Column(db.String(20), default='shopkeeper')  # shopkeeper only for now
    shop_limit = db.Column(db.Integer, default=1)  # 1 for free, higher for paid
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=True)
    
    # Verification & OAuth
    is_verified = db.Column(db.Boolean, default=False, index=True)
    google_id = db.Column(db.String(120), nullable=True, unique=True)
    auth_provider = db.Column(db.String(20), default='email')  # 'email' / 'google' / 'both'
    verification_sent_at = db.Column(db.DateTime, nullable=True)
    
    # Relationships
    shops = db.relationship('Shop', backref='owner', lazy=True, cascade='all, delete-orphan')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def get_id(self):
        return f'user_{self.id}'
    
    def __repr__(self):
        return f'<User {self.username}>'


# ──────────────────────────────────────────────
# SHOP MODEL (Shopkeeper + Shop combined)
# ──────────────────────────────────────────────
class Shop(db.Model):
    __tablename__ = 'shops'
    
    id = db.Column(db.Integer, primary_key=True)
    
    # Linked to User (shopkeeper account)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    
    # Shop details
    shop_name = db.Column(db.String(200), nullable=False)
    slug = db.Column(db.String(200), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    address = db.Column(db.String(500), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    state = db.Column(db.String(100), nullable=True)
    pincode = db.Column(db.String(10), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    # Contact
    whatsapp_number = db.Column(db.String(15), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    
    # Opening hours
    opening_time = db.Column(db.String(10), default='10:00 AM')
    closing_time = db.Column(db.String(10), default='09:00 PM')
    working_days = db.Column(db.String(100), default='Mon-Sun')
    
    # Images
    logo = db.Column(db.String(255), nullable=True)
    cover_photo = db.Column(db.String(255), nullable=True)
    shop_photo_1 = db.Column(db.String(255), nullable=True)
    shop_photo_2 = db.Column(db.String(255), nullable=True)
    shop_photo_3 = db.Column(db.String(255), nullable=True)
    
    # Status
    is_approved = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)
    is_suspended = db.Column(db.Boolean, default=False)
    
    # Subscription
    subscription_plan = db.Column(db.String(50), default='trial')
    subscription_start = db.Column(db.DateTime, nullable=True)
    subscription_end = db.Column(db.DateTime, nullable=True)
    trial_start = db.Column(db.DateTime, default=datetime.utcnow)
    trial_end = db.Column(db.DateTime, nullable=True)
    
    # Analytics
    total_views = db.Column(db.Integer, default=0)
    total_calls = db.Column(db.Integer, default=0)
    total_whatsapp_clicks = db.Column(db.Integer, default=0)
    total_orders = db.Column(db.Integer, default=0)
    
    # Freshness Tracking
    last_verified_activity = db.Column(db.DateTime, default=datetime.utcnow)
    freshness_score = db.Column(db.Float, default=100.0)
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    products = db.relationship('Product', backref='shop', lazy=True, cascade='all, delete-orphan')
    orders = db.relationship('Order', backref='shop', lazy=True)
    reviews = db.relationship('Review', backref='shop', lazy=True, cascade='all, delete-orphan')
    subscriptions = db.relationship('Subscription', backref='shop', lazy=True)
    offers = db.relationship('Offer', backref='shop', lazy=True, cascade='all, delete-orphan')
    
    def generate_slug(self):
        base_slug = slugify(self.shop_name)
        slug = base_slug
        counter = 1
        while Shop.query.filter_by(slug=slug).first():
            slug = f'{base_slug}-{counter}'
            counter += 1
        self.slug = slug
    
    @property
    def average_rating(self):
        shop_reviews = [r for r in self.reviews if r.review_type == 'shop']
        if not shop_reviews:
            return 0
        total = sum(review.rating for review in shop_reviews)
        return round(total / len(shop_reviews), 1)
    
    @property
    def review_count(self):
        return len([r for r in self.reviews if r.review_type == 'shop'])
    
    @property
    def product_count(self):
        return len(self.products)
    
    @property
    def active_product_count(self):
        return len([p for p in self.products if p.is_active and p.is_approved])
    
    @property
    def is_subscription_active(self):
        if self.subscription_plan == 'trial':
            return datetime.utcnow() < self.trial_end if self.trial_end else True
        return datetime.utcnow() < self.subscription_end if self.subscription_end else False
    
    @property
    def freshness_stats(self):
        """Returns freshness stats for this shop"""
        products = self.products
        if not products:
            return {'total': 0, 'fresh': 0, 'recent': 0, 'old': 0, 'stale': 0,
                    'fresh_percent': 0, 'needs_verification': 0, 'avg_days': 0}
        
        fresh = recent = old = stale = total_days = 0
        for p in products:
            f = p.freshness
            total_days += f['days']
            if f['status'] == 'fresh':
                fresh += 1
            elif f['status'] == 'recent':
                recent += 1
            elif f['status'] == 'old':
                old += 1
            else:
                stale += 1
        
        total = len(products)
        return {
            'total': total,
            'fresh': fresh,
            'recent': recent,
            'old': old,
            'stale': stale,
            'fresh_percent': round((fresh / total * 100), 1) if total > 0 else 0,
            'needs_verification': old + stale,
            'avg_days': round(total_days / total, 1) if total > 0 else 0
        }
    
    @property
    def needs_verification_count(self):
        """Products needing verification (>5 days)"""
        return len([p for p in self.products if p.freshness['needs_verification']])
    
    def __repr__(self):
        return f'<Shop {self.shop_name}>'


# ──────────────────────────────────────────────
# CATEGORY MODEL
# ──────────────────────────────────────────────
class Category(db.Model):
    __tablename__ = 'categories'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False)
    search_keywords = db.Column(db.Text, nullable=True)
    icon = db.Column(db.String(255), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    products = db.relationship('Product', backref='category', lazy=True)
    
    def generate_slug(self):
        self.slug = slugify(self.name)
    
    def __repr__(self):
        return f'<Category {self.name}>'


# ──────────────────────────────────────────────
# PRODUCT MODEL
# ──────────────────────────────────────────────
class Product(db.Model):
    __tablename__ = 'products'
    
    id = db.Column(db.Integer, primary_key=True)
    
    # Basic info
    name = db.Column(db.String(200), nullable=False)
    slug = db.Column(db.String(200), unique=True, nullable=False)
    brand = db.Column(db.String(100), nullable=True)
    description = db.Column(db.Text, nullable=True)
    search_tags = db.Column(db.Text, nullable=True)
    
    # Pricing
    price = db.Column(db.Float, nullable=False)
    discount_price = db.Column(db.Float, nullable=True)
    is_on_sale = db.Column(db.Boolean, default=False)
    
    # Stock
    stock_status = db.Column(db.String(20), default='in_stock')
    stock_quantity = db.Column(db.Integer, default=1)
    
    # Specifications
    color = db.Column(db.String(50), nullable=True)
    size = db.Column(db.String(50), nullable=True)
    material = db.Column(db.String(100), nullable=True)
    model = db.Column(db.String(100), nullable=True)
    specifications = db.Column(db.Text, nullable=True)
    
    # Images
    main_image = db.Column(db.String(255), nullable=True)
    image_2 = db.Column(db.String(255), nullable=True)
    image_3 = db.Column(db.String(255), nullable=True)
    image_4 = db.Column(db.String(255), nullable=True)
    
    # Status
    is_active = db.Column(db.Boolean, default=True)
    is_approved = db.Column(db.Boolean, default=False)
    is_featured = db.Column(db.Boolean, default=False)
    rejection_reason = db.Column(db.String(500), nullable=True)
    
    # Freshness Tracking
    last_verified_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    verified_by = db.Column(db.String(20), default='system')
    verification_count = db.Column(db.Integer, default=0)
    
    # Analytics
    views = db.Column(db.Integer, default=0)
    search_appearances = db.Column(db.Integer, default=0)
    calls = db.Column(db.Integer, default=0)
    whatsapp_clicks = db.Column(db.Integer, default=0)
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Foreign keys
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('categories.id'), nullable=False)
    
    # Relationships
    order_items = db.relationship('OrderItem', backref='product', lazy=True)
    favorites = db.relationship('Favorite', backref='product', lazy=True, cascade='all, delete-orphan')
    offers = db.relationship('Offer', backref='product', lazy=True)
    reviews = db.relationship('Review', backref='product', lazy=True, cascade='all, delete-orphan')
    
    def generate_slug(self):
        base_slug = slugify(f'{self.brand} {self.name}') if self.brand else slugify(self.name)
        slug = base_slug
        counter = 1
        while Product.query.filter_by(slug=slug).first():
            slug = f'{base_slug}-{counter}'
            counter += 1
        self.slug = slug
    
    @property
    def current_price(self):
        return self.discount_price if self.discount_price and self.is_on_sale else self.price
    
    @property
    def discount_percentage(self):
        if self.discount_price and self.discount_price < self.price:
            return round(((self.price - self.discount_price) / self.price) * 100)
        return 0
    
    @property
    def is_available(self):
        return self.stock_status == 'in_stock' and self.is_active and self.is_approved
    
    @property
    def average_rating(self):
        product_reviews = [r for r in self.reviews if r.review_type == 'product']
        if not product_reviews:
            return 0
        total = sum(review.rating for review in product_reviews)
        return round(total / len(product_reviews), 1)
    
    @property
    def review_count(self):
        return len([r for r in self.reviews if r.review_type == 'product'])
    
    @property
    def freshness(self):
        """Returns freshness status for this product"""
        if not self.last_verified_at:
            return {'status': 'unknown', 'emoji': '⚪', 'color': 'gray',
                    'label': 'Never verified', 'days': 999,
                    'is_stale': True, 'needs_verification': True}
        
        days = (datetime.utcnow() - self.last_verified_at).days
        
        if days <= 2:
            return {'status': 'fresh', 'emoji': '🟢', 'color': 'green',
                    'label': 'Updated today' if days == 0 else f'Updated {days}d ago',
                    'days': days, 'is_stale': False, 'needs_verification': False}
        elif days <= 5:
            return {'status': 'recent', 'emoji': '🟡', 'color': 'yellow',
                    'label': f'Updated {days}d ago',
                    'days': days, 'is_stale': False, 'needs_verification': False}
        elif days <= 7:
            return {'status': 'old', 'emoji': '🟠', 'color': 'orange',
                    'label': f'Updated {days}d ago',
                    'days': days, 'is_stale': False, 'needs_verification': True}
        else:
            return {'status': 'stale', 'emoji': '🔴', 'color': 'red',
                    'label': f'Not verified in {days}d',
                    'days': days, 'is_stale': True, 'needs_verification': True}
    
    def __repr__(self):
        return f'<Product {self.name}>'


# ──────────────────────────────────────────────
# ORDER MODEL
# ──────────────────────────────────────────────
class Order(db.Model):
    __tablename__ = 'orders'
    
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(20), unique=True, nullable=False, default=lambda: f'LS{datetime.utcnow().strftime("%Y%m%d%H%M%S")}{random.randint(1000, 9999)}')
    
    # Customer details (snapshot at time of order)
    customer_name = db.Column(db.String(100), nullable=False)
    customer_phone = db.Column(db.String(15), nullable=False)
    customer_email = db.Column(db.String(120), nullable=True)
    
    # Order details
    total_amount = db.Column(db.Float, nullable=False)
    notes = db.Column(db.Text, nullable=True)
    
    # Status
    status = db.Column(db.String(20), default='pending')
    payment_status = db.Column(db.String(20), default='pending')
    pickup_type = db.Column(db.String(20), default='pickup')
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    accepted_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    
    # Foreign keys
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False)
    
    # Relationships
    items = db.relationship('OrderItem', backref='order', lazy=True, cascade='all, delete-orphan')
    
    def generate_order_number(self):
        timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S')
        random_suffix = random.randint(1000, 9999)
        self.order_number = f'LS{timestamp}{random_suffix}'
    
    @property
    def item_count(self):
        return sum(item.quantity for item in self.items)
    
    def __repr__(self):
        return f'<Order {self.order_number}>'


# ──────────────────────────────────────────────
# ORDER ITEM MODEL
# ──────────────────────────────────────────────
class OrderItem(db.Model):
    __tablename__ = 'order_items'
    
    id = db.Column(db.Integer, primary_key=True)
    quantity = db.Column(db.Integer, default=1, nullable=False)
    price = db.Column(db.Float, nullable=False)
    
    # Product snapshot
    product_name = db.Column(db.String(200), nullable=False)
    product_brand = db.Column(db.String(100), nullable=True)
    product_image = db.Column(db.String(255), nullable=True)
    
    # Foreign keys
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False)
    
    @property
    def subtotal(self):
        return self.price * self.quantity
    
    def __repr__(self):
        return f'<OrderItem {self.product_name} x {self.quantity}>'


# ──────────────────────────────────────────────
# REVIEW MODEL
# ──────────────────────────────────────────────
class Review(db.Model):
    __tablename__ = 'reviews'
    
    id = db.Column(db.Integer, primary_key=True)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=True)
    is_approved = db.Column(db.Boolean, default=True)
    is_visible = db.Column(db.Boolean, default=True)
    
    # Review type: 'shop' or 'product'
    review_type = db.Column(db.String(20), default='shop')
    
    # Reply from shopkeeper
    reply = db.Column(db.Text, nullable=True)
    replied_at = db.Column(db.DateTime, nullable=True)
    
    # Admin flagging
    is_flagged = db.Column(db.Boolean, default=False)
    flag_reason = db.Column(db.String(500), nullable=True)
    flagged_at = db.Column(db.DateTime, nullable=True)
    flagged_by_admin_id = db.Column(db.Integer, db.ForeignKey('admins.id'), nullable=True)
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Foreign keys
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=True)
    
    def __repr__(self):
        return f'<Review {self.rating} stars - {self.review_type}>'


# ──────────────────────────────────────────────
# FAVORITE MODEL
# ──────────────────────────────────────────────
class Favorite(db.Model):
    __tablename__ = 'favorites'
    
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Foreign keys
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False)
    
    def __repr__(self):
        return f'<Favorite Customer {self.customer_id} - Product {self.product_id}>'


# ──────────────────────────────────────────────
# SUBSCRIPTION MODEL
# ──────────────────────────────────────────────
class Subscription(db.Model):
    __tablename__ = 'subscriptions'
    
    id = db.Column(db.Integer, primary_key=True)
    plan = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    
    # Payment details
    payment_id = db.Column(db.String(100), nullable=True)
    payment_status = db.Column(db.String(20), default='pending')
    payment_method = db.Column(db.String(50), nullable=True)
    
    # Cashfree payment tracking
    cashfree_order_id = db.Column(db.String(100), nullable=True, index=True)
    cashfree_payment_id = db.Column(db.String(100), nullable=True, index=True)
    currency = db.Column(db.String(10), default='INR')
    
    # Subscription period
    start_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime, nullable=False)
    
    # Status
    is_active = db.Column(db.Boolean, default=True)
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Foreign keys
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False)
    
    def __repr__(self):
        return f'<Subscription {self.plan} - Shop {self.shop_id}>'


# ──────────────────────────────────────────────
# OFFER MODEL
# ──────────────────────────────────────────────
class Offer(db.Model):
    __tablename__ = 'offers'
    
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    
    # Discount
    discount_type = db.Column(db.String(20), nullable=False)
    discount_value = db.Column(db.Float, nullable=False)
    
    # Validity
    start_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime, nullable=False)
    
    # Status
    is_active = db.Column(db.Boolean, default=True)
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Foreign keys
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=True)
    
    def __repr__(self):
        return f'<Offer {self.title}>'


# ──────────────────────────────────────────────
# SEARCH LOG MODEL
# ──────────────────────────────────────────────
class SearchLog(db.Model):
    __tablename__ = 'search_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    query = db.Column(db.String(200), nullable=False)
    city = db.Column(db.String(100), nullable=True)
    results_count = db.Column(db.Integer, default=0)
    
    # User info
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=True)
    ip_address = db.Column(db.String(50), nullable=True)
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<SearchLog {self.query}>'


# ──────────────────────────────────────────────
# SEARCH SYNONYM MODEL
# ──────────────────────────────────────────────
class SearchSynonym(db.Model):
    __tablename__ = 'search_synonyms'
    
    id = db.Column(db.Integer, primary_key=True)
    primary_word = db.Column(db.String(100), nullable=False, index=True)
    synonyms = db.Column(db.Text, nullable=False)  # comma-separated
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<SearchSynonym {self.primary_word} -> {self.synonyms}>'


# ──────────────────────────────────────────────
# SEARCH QUERY MODEL (Analytics)
# ──────────────────────────────────────────────
class SearchQuery(db.Model):
    __tablename__ = 'search_queries'
    
    id = db.Column(db.Integer, primary_key=True)
    search_term = db.Column(db.String(200), nullable=False, index=True)
    results_count = db.Column(db.Integer, default=0)
    user_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=True)
    city = db.Column(db.String(100), nullable=True)
    ip_address = db.Column(db.String(50), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    
    def __repr__(self):
        return f'<SearchQuery {self.search_term} ({self.results_count} results)>'


# ──────────────────────────────────────────────
# EMAIL LOG MODEL (for admin analytics)
# ──────────────────────────────────────────────
class EmailLog(db.Model):
    __tablename__ = 'email_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), nullable=False, index=True)
    user_type = db.Column(db.String(20), nullable=False)  # 'customer' / 'shopkeeper'
    user_id = db.Column(db.Integer, nullable=True)
    event_type = db.Column(db.String(30), nullable=False)  # 'signup_verify' / 'resend' / 'reset'
    status = db.Column(db.String(20), default='sent')  # 'sent' / 'failed'
    sent_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    error_message = db.Column(db.String(500), nullable=True)
    
    def __repr__(self):
        return f'<EmailLog {self.email} - {self.event_type}>'