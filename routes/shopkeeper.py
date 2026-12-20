from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app, session
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from sqlalchemy import or_, and_, func
from functools import wraps
import os
import json
from PIL import Image

# Import from app.py
from models import db

# Import models
from models import Customer, Shop, Category, Product, Order, OrderItem, Review, Favorite, Subscription, Offer, User

# Import decorators from auth.py
from auth import shopkeeper_required, verified_required

# Import payment service
from services.payment_service import (
    create_payment_order,
    verify_payment_on_return,
    verify_webhook_signature,
)

# Create blueprint
shopkeeper_bp = Blueprint('shopkeeper', __name__, url_prefix='/shopkeeper')


# ──────────────────────────────────────────────
# CONSTANT: 8-hour cooldown between verifies
# ──────────────────────────────────────────────
VERIFY_COOLDOWN_HOURS = 8


# ──────────────────────────────────────────────
# HELPER: Check if product can be verified
# Returns (can_verify, seconds_left)
# ──────────────────────────────────────────────
def can_verify_product(product):
    """
    Returns (True, 0) if product can be verified now.
    Returns (False, seconds_left) if still in cooldown.
    New products (never verified) are always verifiable.
    """
    if not product.last_verified_at:
        return (True, 0)

    cooldown = timedelta(hours=VERIFY_COOLDOWN_HOURS)
    next_allowed = product.last_verified_at + cooldown
    now = datetime.utcnow()

    if now >= next_allowed:
        return (True, 0)

    seconds_left = int((next_allowed - now).total_seconds())
    return (False, seconds_left)


# ──────────────────────────────────────────────
# HELPER: Check if shop subscription is active
# ──────────────────────────────────────────────
def check_subscription(shop):
    """
    Check if shop subscription is active
    Returns True if active, False if expired
    """
    if shop.subscription_plan == 'trial':
        if shop.trial_end:
            return datetime.utcnow() < shop.trial_end
        return True
    else:
        if shop.subscription_end:
            return datetime.utcnow() < shop.subscription_end
        return False


# ──────────────────────────────────────────────
# HELPER: Get current shop for shopkeeper
# ──────────────────────────────────────────────
def get_current_shop():
    """
    Get current shop from session.
    Returns Shop object or None.
    """
    if not current_user.is_authenticated or not isinstance(current_user, User):
        return None

    shop_id = session.get('current_shop_id')

    # If no shop in session, get first shop
    if not shop_id and current_user.shops:
        shop_id = current_user.shops[0].id
        session['current_shop_id'] = shop_id

    if not shop_id:
        return None

    # Verify shop belongs to this user
    shop = Shop.query.filter_by(id=shop_id, user_id=current_user.id).first()
    return shop


def require_shop(f):
    """
    Decorator: ensures user has a shop selected.
    Redirects to my_shops if not.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        shop = get_current_shop()
        if not shop:
            flash('Please list your shop first.', 'warning')
            return redirect(url_for('shopkeeper.my_shops'))
        return f(*args, **kwargs)
    return decorated


# ──────────────────────────────────────────────
# HELPER: Save uploaded image
# ──────────────────────────────────────────────
def save_image(file, folder, prefix='img'):
    """
    Save uploaded image with compression
    Returns filename
    """
    if not file:
        return None

    # Add timestamp to make unique
    timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S%f')
    new_filename = f'{prefix}_{timestamp}.jpg'

    try:
        # Open image
        file.seek(0)
        img = Image.open(file)

        # Convert to RGB
        if img.mode != 'RGB':
            img = img.convert('RGB')

        # Resize to max 800x800
        img.thumbnail((800, 800), Image.LANCZOS)

        # Save with compression
        file_path = os.path.join(folder, new_filename)
        img.save(file_path, 'JPEG', quality=70, optimize=True)

        return new_filename
    except Exception as e:
        print(f"Error saving image: {e}")
        return None


# ──────────────────────────────────────────────
# SHOPKEEPER DASHBOARD
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/dashboard')
@shopkeeper_required
def dashboard():
    """
    Shopkeeper dashboard with analytics
    """
    shop = get_current_shop()

    if not shop:
        # Show "no shop" dashboard
        return render_template('shopkeeper/dashboard.html',
                               shop=None,
                               user=current_user,
                               shops=current_user.shops)

    # Check subscription status
    subscription_active = check_subscription(shop)

    # Today's stats
    today = datetime.utcnow().date()
    today_start = datetime.combine(today, datetime.min.time())
    today_end = datetime.combine(today, datetime.max.time())

    # Today's orders
    today_orders = Order.query.filter(
        Order.shop_id == shop.id,
        Order.created_at >= today_start,
        Order.created_at <= today_end
    ).all()

    # Today's revenue
    today_revenue = sum(order.total_amount for order in today_orders if order.status != 'cancelled')

    # Product views today (simplified - would need tracking)
    total_product_views = sum(product.views for product in shop.products)

    # Stats
    total_products = Product.query.filter_by(shop_id=shop.id).count()
    active_products = Product.query.filter_by(shop_id=shop.id, is_active=True, is_approved=True).count()
    total_orders = Order.query.filter_by(shop_id=shop.id).count()
    pending_orders = Order.query.filter_by(shop_id=shop.id, status='pending').count()
    completed_orders = Order.query.filter_by(shop_id=shop.id, status='completed').count()

    # Recent orders
    recent_orders = Order.query.filter_by(
        shop_id=shop.id
    ).order_by(Order.created_at.desc()).limit(5).all()

    # Recent orders with items
    recent_orders_with_items = []
    for order in recent_orders:
        items = OrderItem.query.filter_by(order_id=order.id).all()
        recent_orders_with_items.append({
            'order': order,
            'items': items,
            'item_count': sum(item.quantity for item in items)
        })

    # Top products by views
    top_products = Product.query.filter_by(
        shop_id=shop.id
    ).order_by(Product.views.desc()).limit(5).all()

    # Recent reviews (both types)
    recent_reviews = Review.query.filter_by(
        shop_id=shop.id
    ).order_by(Review.created_at.desc()).limit(3).all()

    # Review stats
    total_reviews = Review.query.filter_by(shop_id=shop.id).count()
    shop_reviews_count = Review.query.filter_by(shop_id=shop.id, review_type='shop').count()
    product_reviews_count = Review.query.filter_by(shop_id=shop.id, review_type='product').count()

    # Sales data for last 7 days (simplified)
    sales_data = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time())
        day_end = datetime.combine(day, datetime.max.time())

        day_orders = Order.query.filter(
            Order.shop_id == shop.id,
            Order.created_at >= day_start,
            Order.created_at <= day_end,
            Order.status != 'cancelled'
        ).all()

        sales_data.append({
            'date': day.strftime('%d %b'),
            'orders': len(day_orders),
            'revenue': sum(order.total_amount for order in day_orders)
        })

    return render_template('shopkeeper/dashboard.html',
                           shop=shop,
                           user=current_user,
                           subscription_active=subscription_active,
                           today_orders=len(today_orders),
                           today_revenue=today_revenue,
                           total_product_views=total_product_views,
                           total_products=total_products,
                           active_products=active_products,
                           total_orders=total_orders,
                           pending_orders=pending_orders,
                           completed_orders=completed_orders,
                           recent_orders_with_items=recent_orders_with_items,
                           top_products=top_products,
                           recent_reviews=recent_reviews,
                           sales_data=sales_data,
                           total_reviews=total_reviews,
                           shop_reviews_count=shop_reviews_count,
                           product_reviews_count=product_reviews_count)


# ──────────────────────────────────────────────
# MY SHOPS
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/shops')
@shopkeeper_required
def my_shops():
    """List all shops owned by this user"""
    user = current_user
    shops = Shop.query.filter_by(user_id=user.id).order_by(Shop.created_at.desc()).all()

    return render_template('shopkeeper/shops/list.html',
                           user=user,
                           shops=shops)


# ──────────────────────────────────────────────
# ADD SHOP (requires verified email)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/shops/add', methods=['GET', 'POST'])
@shopkeeper_required
@verified_required
def add_shop():
    """Add new shop"""
    user = current_user

    # Check shop limit (1 for free/None plan, higher for paid)
    current_shop_count = Shop.query.filter_by(user_id=user.id).count()

    shop_limit = 1  # default free
    if user.shop_limit:
        shop_limit = user.shop_limit

    if current_shop_count >= shop_limit:
        flash(f'You have reached your shop limit ({shop_limit}). Upgrade to add more.', 'warning')
        return redirect(url_for('shopkeeper.subscription'))

    if request.method == 'POST':
        # Get form data
        shop_name = request.form.get('shop_name', '').strip()
        address = request.form.get('address', '').strip()
        city = request.form.get('city', '').strip()
        state = request.form.get('state', '').strip()
        pincode = request.form.get('pincode', '').strip()
        description = request.form.get('description', '').strip()
        whatsapp_number = request.form.get('whatsapp_number', '').strip()
        email = request.form.get('email', '').strip()
        opening_time = request.form.get('opening_time', '10:00 AM')
        closing_time = request.form.get('closing_time', '09:00 PM')
        working_days = request.form.get('working_days', 'Mon-Sun')

        # Validate
        if not shop_name:
            flash('Please enter shop name.', 'danger')
            return redirect(url_for('shopkeeper.add_shop'))

        if not address:
            flash('Please enter address.', 'danger')
            return redirect(url_for('shopkeeper.add_shop'))

        if not city:
            flash('Please enter city.', 'danger')
            return redirect(url_for('shopkeeper.add_shop'))

        # Handle images
        logo = None
        cover_photo = None
        shop_photo_1 = None
        shop_photo_2 = None
        shop_photo_3 = None

        if 'logo' in request.files:
            file = request.files['logo']
            if file and file.filename:
                logo = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'logo')

        if 'cover_photo' in request.files:
            file = request.files['cover_photo']
            if file and file.filename:
                cover_photo = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'cover')

        if 'shop_photo_1' in request.files:
            file = request.files['shop_photo_1']
            if file and file.filename:
                shop_photo_1 = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'shop1')

        if 'shop_photo_2' in request.files:
            file = request.files['shop_photo_2']
            if file and file.filename:
                shop_photo_2 = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'shop2')

        if 'shop_photo_3' in request.files:
            file = request.files['shop_photo_3']
            if file and file.filename:
                shop_photo_3 = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'shop3')

        # Create shop
        shop = Shop(
            user_id=user.id,
            shop_name=shop_name,
            address=address,
            city=city,
            state=state if state else None,
            pincode=pincode if pincode else None,
            description=description if description else None,
            whatsapp_number=whatsapp_number if whatsapp_number else user.phone,
            email=email if email else None,
            opening_time=opening_time,
            closing_time=closing_time,
            working_days=working_days,
            logo=logo,
            cover_photo=cover_photo,
            shop_photo_1=shop_photo_1,
            shop_photo_2=shop_photo_2,
            shop_photo_3=shop_photo_3,
            is_approved=False,
            is_active=True,
            is_suspended=False,
            subscription_plan='trial',
            trial_start=datetime.utcnow(),
            trial_end=datetime.utcnow() + timedelta(days=60),
            created_at=datetime.utcnow()
        )
        shop.generate_slug()

        try:
            db.session.add(shop)
            db.session.commit()
            flash('Shop submitted for approval!', 'success')
            return redirect(url_for('shopkeeper.my_shops'))
        except Exception as e:
            db.session.rollback()
            flash('Failed to add shop. Please try again.', 'danger')
            print(f'Error: {e}')

    return render_template('shopkeeper/shops/add.html', user=user)


# ──────────────────────────────────────────────
# EDIT SHOP
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/shops/<int:shop_id>/edit', methods=['GET', 'POST'])
@shopkeeper_required
def edit_shop(shop_id):
    """Edit shop"""
    user = current_user

    shop = Shop.query.filter_by(id=shop_id, user_id=user.id).first_or_404()

    if request.method == 'POST':
        shop.shop_name = request.form.get('shop_name', shop.shop_name).strip()
        shop.address = request.form.get('address', shop.address).strip()
        shop.city = request.form.get('city', shop.city).strip()
        shop.state = request.form.get('state', '').strip() if request.form.get('state') else None
        shop.pincode = request.form.get('pincode', '').strip() if request.form.get('pincode') else None
        shop.description = request.form.get('description', '').strip() if request.form.get('description') else None
        shop.whatsapp_number = request.form.get('whatsapp_number', '').strip() if request.form.get('whatsapp_number') else None
        shop.email = request.form.get('email', '').strip() if request.form.get('email') else None
        shop.opening_time = request.form.get('opening_time', shop.opening_time)
        shop.closing_time = request.form.get('closing_time', shop.closing_time)
        shop.working_days = request.form.get('working_days', shop.working_days)

        # Handle images
        if 'logo' in request.files:
            file = request.files['logo']
            if file and file.filename:
                shop.logo = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'logo')

        if 'cover_photo' in request.files:
            file = request.files['cover_photo']
            if file and file.filename:
                shop.cover_photo = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'cover')

        if 'shop_photo_1' in request.files:
            file = request.files['shop_photo_1']
            if file and file.filename:
                shop.shop_photo_1 = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'shop1')

        if 'shop_photo_2' in request.files:
            file = request.files['shop_photo_2']
            if file and file.filename:
                shop.shop_photo_2 = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'shop2')

        if 'shop_photo_3' in request.files:
            file = request.files['shop_photo_3']
            if file and file.filename:
                shop.shop_photo_3 = save_image(file, current_app.config['SHOP_UPLOAD_FOLDER'], 'shop3')

        shop.updated_at = datetime.utcnow()

        try:
            db.session.commit()
            flash('Shop updated successfully!', 'success')
            return redirect(url_for('shopkeeper.my_shops'))
        except Exception as e:
            db.session.rollback()
            flash('Failed to update shop.', 'danger')
            print(f'Error: {e}')

    return render_template('shopkeeper/shops/edit.html', user=user, shop=shop)


# ──────────────────────────────────────────────
# SWITCH SHOP
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/switch-shop/<int:shop_id>', methods=['POST'])
@shopkeeper_required
def switch_shop(shop_id):
    """Switch current shop in session"""
    shop = Shop.query.filter_by(id=shop_id, user_id=current_user.id).first()

    if not shop:
        return jsonify({'success': False, 'error': 'Shop not found'}), 404

    session['current_shop_id'] = shop.id
    return jsonify({'success': True, 'shop_id': shop.id})


# ──────────────────────────────────────────────
# DELETE SHOP
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/shops/<int:shop_id>/delete')
@shopkeeper_required
def delete_shop(shop_id):
    """Delete shop"""
    shop = Shop.query.filter_by(id=shop_id, user_id=current_user.id).first_or_404()

    # Clear session if this was current shop
    if session.get('current_shop_id') == shop.id:
        session.pop('current_shop_id', None)

    db.session.delete(shop)
    db.session.commit()

    flash(f'Shop "{shop.shop_name}" deleted.', 'success')
    return redirect(url_for('shopkeeper.my_shops'))


# ──────────────────────────────────────────────
# PRODUCTS LIST
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products')
@shopkeeper_required
@require_shop
def products():
    """
    List all shop products
    """
    shop = get_current_shop()

    # Get filter parameters
    search = request.args.get('search', '').strip()
    category = request.args.get('category', '').strip()
    status = request.args.get('status', '').strip()

    # Base query
    products_query = Product.query.filter_by(shop_id=shop.id)

    # Apply search
    if search:
        products_query = products_query.filter(
            or_(
                Product.name.ilike(f'%{search}%'),
                Product.brand.ilike(f'%{search}%'),
                Product.model.ilike(f'%{search}%')
            )
        )

    # Apply category filter
    if category:
        category_obj = Category.query.filter_by(slug=category).first()
        if category_obj:
            products_query = products_query.filter(Product.category_id == category_obj.id)

    # Apply status filter
    if status == 'active':
        products_query = products_query.filter(Product.is_active == True)
    elif status == 'inactive':
        products_query = products_query.filter(Product.is_active == False)
    elif status == 'out_of_stock':
        products_query = products_query.filter(Product.stock_status == 'out_of_stock')

    # Order by newest
    products_list = products_query.order_by(Product.created_at.desc()).all()

    # Get categories for filter
    categories = Category.query.filter_by(is_active=True).all()

    return render_template('shopkeeper/products.html',
                           shop=shop,
                           user=current_user,
                           products=products_list,
                           categories=categories,
                           search=search,
                           current_category=category,
                           current_status=status)


# ──────────────────────────────────────────────
# ADD PRODUCT (requires verified email)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products/add', methods=['GET', 'POST'])
@shopkeeper_required
@require_shop
@verified_required
def add_product():
    """
    Add new product
    """
    shop = get_current_shop()

    # Check subscription active
    if not check_subscription(shop):
        flash('Your subscription has expired. Please renew to add products.', 'warning')
        return redirect(url_for('shopkeeper.subscription'))

    # Check product limit
    product_limit = 100  # Default for trial/starter
    if shop.subscription_plan == 'business':
        product_limit = 500
    elif shop.subscription_plan == 'pro':
        product_limit = 2000
    elif shop.subscription_plan == 'enterprise':
        product_limit = 10000

    current_product_count = Product.query.filter_by(shop_id=shop.id).count()

    if current_product_count >= product_limit:
        flash(f'You have reached your product limit ({product_limit}). Upgrade your plan to add more.', 'warning')
        return redirect(url_for('shopkeeper.subscription'))

    if request.method == 'POST':
        print('DEBUG: Files:', list(request.files.keys()))
        print('DEBUG: Form fields:', list(request.form.keys()))
        # Get form data
        name = request.form.get('name', '').strip()
        category_id = request.form.get('category_id', '').strip()
        brand = request.form.get('brand', '').strip()
        price = request.form.get('price', '').strip()
        discount_price = request.form.get('discount_price', '').strip()
        description = request.form.get('description', '').strip()
        stock_status = request.form.get('stock_status', 'in_stock')
        stock_quantity = request.form.get('stock_quantity', '1').strip()

        # Specifications
        color = request.form.get('color', '').strip()
        size = request.form.get('size', '').strip()
        material = request.form.get('material', '').strip()
        model = request.form.get('model', '').strip()
        specifications = request.form.get('specifications', '').strip()

        # Validate
        if not name:
            flash('Please enter product name.', 'danger')
            return render_template('shopkeeper/add_product.html', shop=shop, categories=Category.query.filter_by(is_active=True).all())

        if not category_id:
            flash('Please select a category.', 'danger')
            return render_template('shopkeeper/add_product.html', shop=shop, categories=Category.query.filter_by(is_active=True).all())

        if not price or float(price) <= 0:
            flash('Please enter a valid price.', 'danger')
            return render_template('shopkeeper/add_product.html', shop=shop, categories=Category.query.filter_by(is_active=True).all())

        # Handle image uploads
        main_image = None
        image_2 = None
        image_3 = None
        image_4 = None

        # Main image
        if 'main_image' in request.files:
            file = request.files['main_image']
            if file and file.filename:
                main_image = save_image(file, current_app.config['PRODUCT_UPLOAD_FOLDER'], 'product')

        # Additional images
        if 'image_2' in request.files:
            file = request.files['image_2']
            if file and file.filename:
                image_2 = save_image(file, current_app.config['PRODUCT_UPLOAD_FOLDER'], 'product2')

        if 'image_3' in request.files:
            file = request.files['image_3']
            if file and file.filename:
                image_3 = save_image(file, current_app.config['PRODUCT_UPLOAD_FOLDER'], 'product3')

        if 'image_4' in request.files:
            file = request.files['image_4']
            if file and file.filename:
                image_4 = save_image(file, current_app.config['PRODUCT_UPLOAD_FOLDER'], 'product4')

        # Create product
        product = Product(
            name=name,
            brand=brand if brand else None,
            price=float(price),
            discount_price=float(discount_price) if discount_price else None,
            is_on_sale=True if discount_price and float(discount_price) < float(price) else False,
            description=description if description else None,
            stock_status=stock_status,
            stock_quantity=int(stock_quantity) if stock_quantity else 1,
            color=color if color else None,
            size=size if size else None,
            material=material if material else None,
            model=model if model else None,
            specifications=specifications if specifications else None,
            main_image=main_image,
            image_2=image_2,
            image_3=image_3,
            image_4=image_4,
            is_active=True,
            is_approved=False,  # Needs admin approval
            is_featured=False,
            shop_id=shop.id,
            category_id=int(category_id),
            created_at=datetime.utcnow()
        )
        product.generate_slug()

        try:
            db.session.add(product)
            db.session.commit()
            flash('Product added successfully! It will be visible after admin approval.', 'success')
            return redirect(url_for('shopkeeper.add_product'))
        except Exception as e:
            db.session.rollback()
            flash('Failed to add product. Please try again.', 'danger')
            print(f'Error: {e}')

    # GET request - show form
    categories = Category.query.filter_by(is_active=True).all()
    return render_template('shopkeeper/add_product.html', shop=shop, categories=categories)


# ──────────────────────────────────────────────
# EDIT PRODUCT
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products/<int:product_id>/edit', methods=['GET', 'POST'])
@shopkeeper_required
@require_shop
def edit_product(product_id):
    """
    Edit existing product
    """
    shop = get_current_shop()

    product = Product.query.filter_by(
        id=product_id,
        shop_id=shop.id
    ).first_or_404()

    if request.method == 'POST':
        print('DEBUG: Files:', list(request.files.keys()))
        print('DEBUG: Form fields:', list(request.form.keys()))
        # Get form data
        name = request.form.get('name', '').strip()
        category_id = request.form.get('category_id', '').strip()
        brand = request.form.get('brand', '').strip()
        price = request.form.get('price', '').strip()
        discount_price = request.form.get('discount_price', '').strip()
        description = request.form.get('description', '').strip()
        stock_status = request.form.get('stock_status', 'in_stock')
        stock_quantity = request.form.get('stock_quantity', '1').strip()

        # Specifications
        color = request.form.get('color', '').strip()
        size = request.form.get('size', '').strip()
        material = request.form.get('material', '').strip()
        model = request.form.get('model', '').strip()
        specifications = request.form.get('specifications', '').strip()

        # Validate
        if not name:
            flash('Please enter product name.', 'danger')
            return redirect(url_for('shopkeeper.edit_product', product_id=product_id))

        if not category_id:
            flash('Please select a category.', 'danger')
            return redirect(url_for('shopkeeper.edit_product', product_id=product_id))

        if not price or float(price) <= 0:
            flash('Please enter a valid price.', 'danger')
            return redirect(url_for('shopkeeper.edit_product', product_id=product_id))

        # Update product
        product.name = name
        product.brand = brand if brand else None
        product.price = float(price)
        product.discount_price = float(discount_price) if discount_price else None
        product.is_on_sale = True if discount_price and float(discount_price) < float(price) else False
        product.description = description if description else None
        product.stock_status = stock_status
        product.stock_quantity = int(stock_quantity) if stock_quantity else 1
        product.color = color if color else None
        product.size = size if size else None
        product.material = material if material else None
        product.model = model if model else None
        product.specifications = specifications if specifications else None
        product.category_id = int(category_id)
        product.updated_at = datetime.utcnow()

        # Handle image uploads (optional - only if new image provided)
        if 'main_image' in request.files:
            file = request.files['main_image']
            if file and file.filename:
                product.main_image = save_image(file, current_app.config['PRODUCT_UPLOAD_FOLDER'], 'product')

        if 'image_2' in request.files:
            file = request.files['image_2']
            if file and file.filename:
                product.image_2 = save_image(file, current_app.config['PRODUCT_UPLOAD_FOLDER'], 'product2')

        if 'image_3' in request.files:
            file = request.files['image_3']
            if file and file.filename:
                product.image_3 = save_image(file, current_app.config['PRODUCT_UPLOAD_FOLDER'], 'product3')

        if 'image_4' in request.files:
            file = request.files['image_4']
            if file and file.filename:
                product.image_4 = save_image(file, current_app.config['PRODUCT_UPLOAD_FOLDER'], 'product4')

        try:
            db.session.commit()
            flash('Product updated successfully!', 'success')
            return redirect(url_for('shopkeeper.products'))
        except Exception as e:
            db.session.rollback()
            flash('Failed to update product.', 'danger')
            print(f'Error: {e}')

    # GET request - show form with product data
    categories = Category.query.filter_by(is_active=True).all()
    return render_template('shopkeeper/edit_product.html',
                           shop=shop,
                           product=product,
                           categories=categories)


# ──────────────────────────────────────────────
# DELETE PRODUCT
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products/<int:product_id>/delete')
@shopkeeper_required
@require_shop
def delete_product(product_id):
    """
    Delete product
    """
    shop = get_current_shop()

    product = Product.query.filter_by(
        id=product_id,
        shop_id=shop.id
    ).first_or_404()

    # Delete product
    db.session.delete(product)
    db.session.commit()

    flash('Product deleted successfully.', 'success')
    return redirect(url_for('shopkeeper.products'))


# ──────────────────────────────────────────────
# TOGGLE PRODUCT STATUS
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products/<int:product_id>/toggle')
@shopkeeper_required
@require_shop
def toggle_product(product_id):
    """
    Toggle product active/inactive
    """
    shop = get_current_shop()

    product = Product.query.filter_by(
        id=product_id,
        shop_id=shop.id
    ).first_or_404()

    product.is_active = not product.is_active
    db.session.commit()

    status = 'activated' if product.is_active else 'deactivated'
    flash(f'Product {status} successfully.', 'success')
    return redirect(url_for('shopkeeper.products'))


# ──────────────────────────────────────────────
# UPDATE STOCK STATUS
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products/<int:product_id>/stock', methods=['POST'])
@shopkeeper_required
@require_shop
def update_stock(product_id):
    """
    Update product stock status
    """
    shop = get_current_shop()

    product = Product.query.filter_by(
        id=product_id,
        shop_id=shop.id
    ).first_or_404()

    stock_status = request.form.get('stock_status', 'in_stock')
    stock_quantity = request.form.get('stock_quantity', '1')

    product.stock_status = stock_status
    product.stock_quantity = int(stock_quantity) if stock_quantity else 1

    db.session.commit()

    flash('Stock updated successfully.', 'success')
    return redirect(url_for('shopkeeper.products'))


# ──────────────────────────────────────────────
# ORDERS MANAGEMENT
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/orders')
@shopkeeper_required
@require_shop
def orders():
    """
    View all shop orders
    """
    shop = get_current_shop()

    # Get filter
    status = request.args.get('status', '').strip()

    orders_query = Order.query.filter_by(shop_id=shop.id)

    if status and status != 'all':
        orders_query = orders_query.filter(Order.status == status)

    # Get all orders
    all_orders = orders_query.order_by(Order.created_at.desc()).all()

    # Get items for each order
    orders_with_items = []
    for order in all_orders:
        items = OrderItem.query.filter_by(order_id=order.id).all()
        orders_with_items.append({
            'order': order,
            'items': items,
            'item_count': sum(item.quantity for item in items)
        })

    # Count by status
    status_counts = {
        'all': Order.query.filter_by(shop_id=shop.id).count(),
        'pending': Order.query.filter_by(shop_id=shop.id, status='pending').count(),
        'accepted': Order.query.filter_by(shop_id=shop.id, status='accepted').count(),
        'ready': Order.query.filter_by(shop_id=shop.id, status='ready').count(),
        'completed': Order.query.filter_by(shop_id=shop.id, status='completed').count(),
        'cancelled': Order.query.filter_by(shop_id=shop.id, status='cancelled').count(),
        'rejected': Order.query.filter_by(shop_id=shop.id, status='rejected').count()
    }

    return render_template('shopkeeper/orders.html',
                           shop=shop,
                           orders_with_items=orders_with_items,
                           status_counts=status_counts,
                           current_status=status)


# ──────────────────────────────────────────────
# ORDER DETAIL
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/orders/<int:order_id>')
@shopkeeper_required
@require_shop
def order_detail(order_id):
    """
    View single order detail
    """
    shop = get_current_shop()

    order = Order.query.filter_by(
        id=order_id,
        shop_id=shop.id
    ).first_or_404()

    items = OrderItem.query.filter_by(order_id=order.id).all()

    return render_template('shopkeeper/order_detail.html',
                           shop=shop,
                           order=order,
                           items=items)


# ──────────────────────────────────────────────
# UPDATE ORDER STATUS
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/orders/<int:order_id>/status', methods=['POST'])
@shopkeeper_required
@require_shop
def update_order_status(order_id):
    """
    Update order status
    """
    shop = get_current_shop()

    order = Order.query.filter_by(
        id=order_id,
        shop_id=shop.id
    ).first_or_404()

    new_status = request.form.get('status', '').strip()

    valid_statuses = ['pending', 'accepted', 'rejected', 'ready', 'completed', 'cancelled']

    if new_status not in valid_statuses:
        flash('Invalid status.', 'danger')
        return redirect(url_for('shopkeeper.order_detail', order_id=order_id))

    order.status = new_status
    order.updated_at = datetime.utcnow()

    # Set timestamps
    if new_status == 'accepted':
        order.accepted_at = datetime.utcnow()
    elif new_status == 'completed':
        order.completed_at = datetime.utcnow()

    db.session.commit()

    flash(f'Order status updated to {new_status}.', 'success')
    return redirect(url_for('shopkeeper.order_detail', order_id=order_id))


# ──────────────────────────────────────────────
# REVIEWS
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/reviews')
@shopkeeper_required
@require_shop
def reviews():
    """
    View all shop reviews + product reviews
    """
    shop = get_current_shop()

    # Get review type filter
    review_type = request.args.get('type', 'shop')  # shop or product

    if review_type == 'product':
        # Product reviews for this shop
        all_reviews = Review.query.filter_by(
            shop_id=shop.id,
            review_type='product'
        ).order_by(Review.created_at.desc()).all()
    else:
        # Shop reviews only
        all_reviews = Review.query.filter_by(
            shop_id=shop.id,
            review_type='shop'
        ).order_by(Review.created_at.desc()).all()

    reviews_with_customers = []
    for review in all_reviews:
        customer = Customer.query.get(review.customer_id)
        product = Product.query.get(review.product_id) if review.product_id else None
        reviews_with_customers.append({
            'review': review,
            'customer': customer,
            'product': product
        })

    # Calculate average rating based on type
    if review_type == 'product':
        product_reviews = [r for r in shop.reviews if r.review_type == 'product']
        average_rating = round(sum(r.rating for r in product_reviews) / len(product_reviews), 1) if product_reviews else 0
        total_count = len(product_reviews)
    else:
        shop_reviews = [r for r in shop.reviews if r.review_type == 'shop']
        average_rating = round(sum(r.rating for r in shop_reviews) / len(shop_reviews), 1) if shop_reviews else 0
        total_count = len(shop_reviews)

    # Get products for filter
    products = Product.query.filter_by(shop_id=shop.id).all()

    # Count reviews by type
    shop_review_count = Review.query.filter_by(shop_id=shop.id, review_type='shop').count()
    product_review_count = Review.query.filter_by(shop_id=shop.id, review_type='product').count()

    return render_template('shopkeeper/reviews.html',
                           shop=shop,
                           reviews_with_customers=reviews_with_customers,
                           average_rating=average_rating,
                           review_count=total_count,
                           review_type=review_type,
                           products=products,
                           shop_review_count=shop_review_count,
                           product_review_count=product_review_count)


# ──────────────────────────────────────────────
# REPLY TO REVIEW
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/reviews/<int:review_id>/reply', methods=['POST'])
@shopkeeper_required
@require_shop
def reply_to_review(review_id):
    """
    Reply to customer review
    """
    shop = get_current_shop()

    review = Review.query.filter_by(
        id=review_id,
        shop_id=shop.id
    ).first_or_404()

    reply = request.form.get('reply', '').strip()

    if not reply:
        flash('Please enter a reply.', 'danger')
        return redirect(url_for('shopkeeper.reviews'))

    review.reply = reply
    review.replied_at = datetime.utcnow()
    db.session.commit()

    flash('Reply posted successfully.', 'success')
    return redirect(url_for('shopkeeper.reviews'))


# ──────────────────────────────────────────────
# OFFERS
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/offers')
@shopkeeper_required
@require_shop
def offers():
    """
    View all shop offers
    """
    shop = get_current_shop()

    all_offers = Offer.query.filter_by(shop_id=shop.id).order_by(Offer.created_at.desc()).all()

    offers_with_products = []
    for offer in all_offers:
        product = Product.query.get(offer.product_id) if offer.product_id else None
        offers_with_products.append({
            'offer': offer,
            'product': product
        })

    # Get products for offer form
    products = Product.query.filter_by(shop_id=shop.id, is_active=True).all()

    return render_template('shopkeeper/offers.html',
                           shop=shop,
                           offers_with_products=offers_with_products,
                           products=products)


# ──────────────────────────────────────────────
# CREATE OFFER
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/offers/create', methods=['POST'])
@shopkeeper_required
@require_shop
def create_offer():
    """
    Create new offer
    """
    shop = get_current_shop()

    title = request.form.get('title', '').strip()
    description = request.form.get('description', '').strip()
    discount_type = request.form.get('discount_type', 'flat')
    discount_value = request.form.get('discount_value', '').strip()
    product_id = request.form.get('product_id', '').strip()
    start_date = request.form.get('start_date', '').strip()
    end_date = request.form.get('end_date', '').strip()

    # Validate
    if not title:
        flash('Please enter offer title.', 'danger')
        return redirect(url_for('shopkeeper.offers'))

    if not discount_value or float(discount_value) <= 0:
        flash('Please enter a valid discount value.', 'danger')
        return redirect(url_for('shopkeeper.offers'))

    if not start_date or not end_date:
        flash('Please select start and end dates.', 'danger')
        return redirect(url_for('shopkeeper.offers'))

    # Parse dates
    try:
        start_date = datetime.strptime(start_date, '%Y-%m-%d')
        end_date = datetime.strptime(end_date, '%Y-%m-%d')
    except:
        flash('Invalid date format.', 'danger')
        return redirect(url_for('shopkeeper.offers'))

    if end_date < start_date:
        flash('End date must be after start date.', 'danger')
        return redirect(url_for('shopkeeper.offers'))

    # Create offer
    offer = Offer(
        title=title,
        description=description if description else None,
        discount_type=discount_type,
        discount_value=float(discount_value),
        product_id=int(product_id) if product_id else None,
        start_date=start_date,
        end_date=end_date,
        is_active=True,
        shop_id=shop.id,
        created_at=datetime.utcnow()
    )

    try:
        db.session.add(offer)
        db.session.commit()
        flash('Offer created successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Failed to create offer.', 'danger')
        print(f'Error: {e}')

    return redirect(url_for('shopkeeper.offers'))


# ──────────────────────────────────────────────
# TOGGLE OFFER STATUS
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/offers/<int:offer_id>/toggle')
@shopkeeper_required
@require_shop
def toggle_offer(offer_id):
    """
    Toggle offer active/inactive
    """
    shop = get_current_shop()

    offer = Offer.query.filter_by(
        id=offer_id,
        shop_id=shop.id
    ).first_or_404()

    offer.is_active = not offer.is_active
    db.session.commit()

    status = 'activated' if offer.is_active else 'deactivated'
    flash(f'Offer {status} successfully.', 'success')
    return redirect(url_for('shopkeeper.offers'))


# ──────────────────────────────────────────────
# DELETE OFFER
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/offers/<int:offer_id>/delete')
@shopkeeper_required
@require_shop
def delete_offer(offer_id):
    """
    Delete offer
    """
    shop = get_current_shop()

    offer = Offer.query.filter_by(
        id=offer_id,
        shop_id=shop.id
    ).first_or_404()

    db.session.delete(offer)
    db.session.commit()

    flash('Offer deleted successfully.', 'success')
    return redirect(url_for('shopkeeper.offers'))


# ──────────────────────────────────────────────
# SUBSCRIPTION
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/subscription')
@shopkeeper_required
def subscription():
    """
    View subscription plans and payment history
    """
    shop = get_current_shop()
    user = current_user

    # Get all subscription plans from config
    from flask import current_app
    plans = current_app.config.get('SUBSCRIPTION_PLANS', {})

    # Get payment history (if shop exists)
    payment_history = []
    subscription_active = False
    if shop:
        payment_history = Subscription.query.filter_by(
            shop_id=shop.id
        ).order_by(Subscription.created_at.desc()).all()
        subscription_active = check_subscription(shop)

    return render_template('shopkeeper/subscription.html',
                           shop=shop,
                           user=user,
                           plans=plans,
                           payment_history=payment_history,
                           subscription_active=subscription_active)


# ════════════════════════════════════════════════
# PAYMENT — Cashfree Integration
# ════════════════════════════════════════════════

# ──────────────────────────────────────────────
# CREATE CASHFREE ORDER (Step 1 of payment)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/subscription/create-order', methods=['POST'])
@shopkeeper_required
@require_shop
@verified_required
def create_subscription_order():
    """
    Creates a Cashfree order for a subscription purchase.
    Returns JSON with payment_session_id to open the Cashfree Checkout.
    """
    shop = get_current_shop()

    plan_key = request.form.get('plan', '').strip()
    plans = current_app.config.get('SUBSCRIPTION_PLANS', {})

    if plan_key not in plans:
        return jsonify({'success': False, 'error': 'Invalid plan selected.'}), 400

    plan_details = plans[plan_key]

    # Build return & webhook URLs
    return_url = url_for('shopkeeper.verify_subscription', _external=True)
    notify_url = url_for('shopkeeper.subscription_webhook', _external=True)

    try:
        order_data = create_payment_order(
            shop=shop,
            plan_key=plan_key,
            plan_details=plan_details,
            return_url=return_url,
            notify_url=notify_url
        )
    except Exception as e:
        print(f'[PAYMENT ERROR] create_subscription_order failed: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500

    # Create a pending Subscription record
    subscription = Subscription(
        plan=plan_key,
        amount=plan_details['price'],
        payment_status='pending',
        start_date=datetime.utcnow(),
        end_date=datetime.utcnow() + timedelta(days=30),
        is_active=False,
        shop_id=shop.id,
        cashfree_order_id=order_data['order_id'],
        currency=order_data.get('currency', 'INR'),
        created_at=datetime.utcnow()
    )

    try:
        db.session.add(subscription)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f'[PAYMENT ERROR] could not save pending subscription: {e}')
        return jsonify({'success': False, 'error': 'Database error.'}), 500

    return jsonify({
        'success': True,
        'payment_session_id': order_data['payment_session_id'],
        'order_id': order_data['order_id'],
        'amount': order_data['amount'],
        'currency': order_data.get('currency', 'INR'),
        'plan_name': plan_details['name']
    })


# ──────────────────────────────────────────────
# VERIFY PAYMENT (Step 2 — user returns from Cashfree)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/subscription/verify', methods=['GET'])
@shopkeeper_required
@require_shop
def verify_subscription():
    """
    Cashfree redirects the user back here after payment.
    We check the real order status from Cashfree (server-side) and
    activate the subscription if successful.
    """
    shop = get_current_shop()

    # Cashfree sends order_id in query string
    order_id = request.args.get('order_id', '').strip()

    if not order_id:
        flash('No order ID received from payment gateway.', 'danger')
        return redirect(url_for('shopkeeper.subscription'))

    # Find the pending subscription by Cashfree order ID
    subscription = Subscription.query.filter_by(
        cashfree_order_id=order_id,
        shop_id=shop.id
    ).order_by(Subscription.created_at.desc()).first()

    if not subscription:
        flash('Could not find your order. Contact support.', 'danger')
        return redirect(url_for('shopkeeper.subscription'))

    # Already processed?
    if subscription.payment_status == 'success':
        return render_template('shopkeeper/payment/success.html',
                               subscription=subscription,
                               shop=shop)

    # Verify with Cashfree
    try:
        result = verify_payment_on_return(order_id)
    except Exception as e:
        print(f'[PAYMENT ERROR] verify_subscription failed: {e}')
        flash('Could not verify payment. Please try again.', 'danger')
        return redirect(url_for('shopkeeper.subscription'))

    if result['success']:
        # ✅ Payment successful — activate subscription
        try:
            subscription.payment_status = 'success'
            subscription.is_active = True
            subscription.cashfree_payment_id = result.get('payment_id')
            subscription.payment_method = result.get('payment_method')
            subscription.payment_id = result.get('payment_id')
            subscription.start_date = datetime.utcnow()
            subscription.end_date = datetime.utcnow() + timedelta(days=30)

            # Update the shop's plan
            shop.subscription_plan = subscription.plan
            shop.subscription_start = subscription.start_date
            shop.subscription_end = subscription.end_date

            db.session.commit()

            return render_template('shopkeeper/payment/success.html',
                                   subscription=subscription,
                                   shop=shop)

        except Exception as e:
            db.session.rollback()
            print(f'[PAYMENT ERROR] activation failed: {e}')
            flash('Payment succeeded but activation failed. Contact support.', 'danger')
            return redirect(url_for('shopkeeper.subscription'))

    elif result['order_status'] == 'ACTIVE':
        # Payment still pending (netbanking delay)
        return render_template('shopkeeper/payment/pending.html',
                               subscription=subscription,
                               shop=shop)

    else:
        # Payment failed or dropped
        try:
            subscription.payment_status = 'failed'
            db.session.commit()
        except Exception:
            db.session.rollback()

        return render_template('shopkeeper/payment/failed.html',
                               subscription=subscription,
                               shop=shop,
                               reason=result.get('message', 'Payment failed'))


# ──────────────────────────────────────────────
# CASHFREE WEBHOOK (Step 3 — server-to-server)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/subscription/webhook', methods=['POST'])
def subscription_webhook():
    """
    Cashfree POSTs payment events here.
    This is the source of truth for subscription activation.
    Verifies webhook signature, then activates/fails the subscription.
    """
    import json as _json

    # Read raw body + headers (needed for signature verification)
    raw_body = request.get_data(as_text=True)
    signature = request.headers.get('x-webhook-signature', '')
    timestamp = request.headers.get('x-webhook-timestamp', '')

    # Verify signature
    if not verify_webhook_signature(raw_body, signature, timestamp):
        print('[WEBHOOK ERROR] Invalid signature')
        return jsonify({'status': 'error', 'message': 'Invalid signature'}), 401

    # Parse body
    try:
        data = _json.loads(raw_body)
    except Exception as e:
        print(f'[WEBHOOK ERROR] Could not parse JSON: {e}')
        return jsonify({'status': 'error', 'message': 'Invalid JSON'}), 400

    event_type = data.get('type', '')
    event_data = data.get('data', {})
    order_data = event_data.get('order', {})
    payment_data = event_data.get('payment', {})

    order_id = order_data.get('order_id') or payment_data.get('order_id')
    payment_status = payment_data.get('payment_status', '')
    cf_payment_id = payment_data.get('cf_payment_id')
    payment_group = payment_data.get('payment_group') or payment_data.get('payment_method')

    if not order_id:
        print('[WEBHOOK ERROR] No order_id in payload')
        return jsonify({'status': 'error', 'message': 'No order_id'}), 400

    # Find subscription
    subscription = Subscription.query.filter_by(cashfree_order_id=order_id).first()
    if not subscription:
        print(f'[WEBHOOK ERROR] Subscription not found for order {order_id}')
        return jsonify({'status': 'ignored', 'message': 'Unknown order'}), 200

    # Handle the event
    if event_type == 'PAYMENT_SUCCESS_WEBHOOK' and payment_status == 'SUCCESS':
        # Activate — idempotent: only if not already success
        if subscription.payment_status != 'success':
            try:
                subscription.payment_status = 'success'
                subscription.is_active = True
                subscription.cashfree_payment_id = cf_payment_id
                subscription.payment_method = payment_group
                subscription.payment_id = cf_payment_id
                subscription.start_date = datetime.utcnow()
                subscription.end_date = datetime.utcnow() + timedelta(days=30)

                shop = Shop.query.get(subscription.shop_id)
                if shop:
                    shop.subscription_plan = subscription.plan
                    shop.subscription_start = subscription.start_date
                    shop.subscription_end = subscription.end_date

                db.session.commit()
                print(f'[WEBHOOK OK] Activated subscription {subscription.id} for order {order_id}')
            except Exception as e:
                db.session.rollback()
                print(f'[WEBHOOK ERROR] activation failed: {e}')
                return jsonify({'status': 'error', 'message': 'DB error'}), 500

    elif event_type in ('PAYMENT_FAILED_WEBHOOK', 'PAYMENT_USER_DROPPED_WEBHOOK'):
        if subscription.payment_status == 'pending':
            try:
                subscription.payment_status = 'failed'
                db.session.commit()
                print(f'[WEBHOOK OK] Marked subscription {subscription.id} as failed')
            except Exception as e:
                db.session.rollback()
                print(f'[WEBHOOK ERROR] marking failed: {e}')

    # Always return 200 to prevent retries
    return jsonify({'status': 'ok'}), 200


# ──────────────────────────────────────────────
# PAYMENT HISTORY (Shopkeeper view)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/payment-history')
@shopkeeper_required
@require_shop
def payment_history():
    """
    Full payment history for the shop with filters, live search, and analytics.
    """
    shop = get_current_shop()

    # Get filter parameters
    search = request.args.get('search', '').strip().lower()
    status_filter = request.args.get('status', 'all').strip()
    period = request.args.get('period', '30').strip()

    # Determine time window
    try:
        days = int(period)
    except ValueError:
        days = 30

    now = datetime.utcnow()
    start_date = now - timedelta(days=days)

    # Base query: all subscriptions for this shop
    subs_query = Subscription.query.filter_by(shop_id=shop.id)

    # Apply period filter
    subs_query = subs_query.filter(Subscription.created_at >= start_date)

    # Get all
    all_subs = subs_query.order_by(Subscription.created_at.desc()).all()

    # Apply search + status filter in Python (small dataset per shop)
    filtered_subs = []
    for sub in all_subs:
        # Search filter
        if search:
            haystack = f"{sub.plan} {sub.payment_status} {sub.cashfree_order_id or ''} {sub.payment_method or ''} {sub.amount}".lower()
            if search not in haystack:
                continue

        # Status filter
        if status_filter == 'success' and sub.payment_status != 'success':
            continue
        if status_filter == 'pending' and sub.payment_status != 'pending':
            continue
        if status_filter == 'failed' and sub.payment_status != 'failed':
            continue

        filtered_subs.append(sub)

    # ─────────────────────────────────
    # ANALYTICS
    # ─────────────────────────────────
    total_paid = 0
    success_count = 0
    failed_count = 0
    pending_count = 0

    for sub in all_subs:
        if sub.payment_status == 'success':
            total_paid += sub.amount or 0
            success_count += 1
        elif sub.payment_status == 'failed':
            failed_count += 1
        elif sub.payment_status == 'pending':
            pending_count += 1

    # Monthly trend (last 6 months)
    monthly_trend = []
    for i in range(5, -1, -1):
        month_start = (now.replace(day=1) - timedelta(days=i * 30)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        # Month end = first of next month
        if month_start.month == 12:
            month_end = month_start.replace(year=month_start.year + 1, month=1)
        else:
            month_end = month_start.replace(month=month_start.month + 1)

        month_subs = Subscription.query.filter(
            Subscription.shop_id == shop.id,
            Subscription.payment_status == 'success',
            Subscription.created_at >= month_start,
            Subscription.created_at < month_end
        ).all()

        monthly_trend.append({
            'label': month_start.strftime('%b %Y'),
            'amount': sum(s.amount or 0 for s in month_subs)
        })

    # Current subscription status
    current_plan = shop.subscription_plan or 'trial'
    subscription_active = check_subscription(shop)

    # Days left in current cycle
    days_left = None
    if current_plan == 'trial' and shop.trial_end:
        days_left = max(0, (shop.trial_end - now).days)
    elif shop.subscription_end:
        days_left = max(0, (shop.subscription_end - now).days)

    # Plan name display
    plans_config = current_app.config.get('SUBSCRIPTION_PLANS', {})
    current_plan_display = plans_config.get(current_plan, {}).get('name', current_plan.title())

    return render_template('shopkeeper/payment_history.html',
                           shop=shop,
                           subscriptions=filtered_subs,
                           all_count=len(all_subs),
                           total_paid=total_paid,
                           success_count=success_count,
                           failed_count=failed_count,
                           pending_count=pending_count,
                           monthly_trend=monthly_trend,
                           current_plan=current_plan,
                           current_plan_display=current_plan_display,
                           subscription_active=subscription_active,
                           days_left=days_left,
                           search=search,
                           status_filter=status_filter,
                           period=period)


# ──────────────────────────────────────────────
# FRESHNESS DASHBOARD
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/freshness')
@shopkeeper_required
@require_shop
def freshness():
    """
    Freshness dashboard — verify products, see stale ones, analytics
    """
    shop = get_current_shop()

    # Get filter parameters
    status_filter = request.args.get('status', 'all').strip()
    category_filter = request.args.get('category', '').strip()
    search = request.args.get('search', '').strip()
    sort_by = request.args.get('sort', 'oldest').strip()

    # Base query - all products of this shop
    products_query = Product.query.filter_by(shop_id=shop.id)

    # Apply search
    if search:
        products_query = products_query.filter(
            or_(
                Product.name.ilike(f'%{search}%'),
                Product.brand.ilike(f'%{search}%'),
                Product.model.ilike(f'%{search}%')
            )
        )

    # Apply category filter
    if category_filter:
        category_obj = Category.query.filter_by(slug=category_filter).first()
        if category_obj:
            products_query = products_query.filter(Product.category_id == category_obj.id)

    # Get all products
    all_products = products_query.all()

    # Calculate stats BEFORE status filter
    fresh_count = 0
    recent_count = 0
    old_count = 0
    stale_count = 0

    for p in all_products:
        s = p.freshness['status']
        if s == 'fresh':
            fresh_count += 1
        elif s == 'recent':
            recent_count += 1
        elif s == 'old':
            old_count += 1
        else:
            stale_count += 1

    # Apply status filter
    if status_filter == 'fresh':
        filtered_products = [p for p in all_products if p.freshness['status'] == 'fresh']
    elif status_filter == 'recent':
        filtered_products = [p for p in all_products if p.freshness['status'] == 'recent']
    elif status_filter == 'old':
        filtered_products = [p for p in all_products if p.freshness['status'] == 'old']
    elif status_filter == 'stale':
        filtered_products = [p for p in all_products if p.freshness['status'] == 'stale']
    elif status_filter == 'needs_verification':
        filtered_products = [p for p in all_products if p.freshness['needs_verification']]
    else:
        filtered_products = all_products

    # Sort
    if sort_by == 'oldest':
        filtered_products.sort(key=lambda p: p.last_verified_at or datetime.min)
    elif sort_by == 'newest':
        filtered_products.sort(key=lambda p: p.last_verified_at or datetime.min, reverse=True)
    elif sort_by == 'views':
        filtered_products.sort(key=lambda p: p.views or 0, reverse=True)
    elif sort_by == 'name':
        filtered_products.sort(key=lambda p: (p.name or '').lower())

    # Analytics: top stale products with most views (stale + popular = damage)
    stale_products = [p for p in all_products if p.freshness['is_stale']]
    stale_products.sort(key=lambda p: p.views or 0, reverse=True)
    top_stale_products = stale_products[:5]

    # Analytics: verification trend (last 7 days)
    # Count products verified each day
    today = datetime.utcnow().date()
    verification_trend = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time())
        day_end = datetime.combine(day, datetime.max.time())

        count = 0
        for p in all_products:
            if p.last_verified_at and day_start <= p.last_verified_at <= day_end:
                count += 1

        verification_trend.append({
            'date': day.strftime('%d %b'),
            'count': count
        })

    # Categories for filter
    categories = Category.query.filter_by(is_active=True).all()

    # Shop freshness summary
    shop_stats = shop.freshness_stats

    return render_template('shopkeeper/freshness.html',
                           shop=shop,
                           products=filtered_products,
                           all_products=all_products,
                           total_count=len(all_products),
                           fresh_count=fresh_count,
                           recent_count=recent_count,
                           old_count=old_count,
                           stale_count=stale_count,
                           categories=categories,
                           status_filter=status_filter,
                           category_filter=category_filter,
                           search=search,
                           sort_by=sort_by,
                           top_stale_products=top_stale_products,
                           verification_trend=verification_trend,
                           shop_stats=shop_stats,
                           cooldown_hours=VERIFY_COOLDOWN_HOURS,
                           now=datetime.utcnow())


# ──────────────────────────────────────────────
# VERIFY SINGLE PRODUCT (with 8-hour cooldown)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products/<int:product_id>/verify', methods=['POST'])
@shopkeeper_required
@require_shop
def verify_product(product_id):
    """
    Mark a single product as verified.
    Enforces 8-hour cooldown between verifies.
    """
    shop = get_current_shop()

    product = Product.query.filter_by(
        id=product_id,
        shop_id=shop.id
    ).first_or_404()

    # Check 8-hour cooldown
    can_verify, seconds_left = can_verify_product(product)

    if not can_verify:
        hours_left = seconds_left // 3600
        minutes_left = (seconds_left % 3600) // 60
        flash(
            f'⏳ "{product.name}" was recently verified. '
            f'You can verify it again in {hours_left}h {minutes_left}m.',
            'warning'
        )
        return redirect(request.referrer or url_for('shopkeeper.freshness'))

    # Update freshness timestamp
    now = datetime.utcnow()
    product.last_verified_at = now
    product.verified_by = 'shopkeeper'
    product.verification_count = (product.verification_count or 0) + 1

    # Update shop's last activity
    shop.last_verified_activity = now

    try:
        db.session.commit()
        flash(f'✅ "{product.name}" marked as available now.', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Failed to verify product.', 'danger')
        print(f'Error: {e}')

    return redirect(request.referrer or url_for('shopkeeper.freshness'))


# ──────────────────────────────────────────────
# VERIFY ALL AVAILABLE PRODUCTS (Bulk with cooldown skip)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products/verify-all', methods=['POST'])
@shopkeeper_required
@require_shop
def verify_all_products():
    """
    Verify ALL in_stock products that are NOT in cooldown.
    Skips products still within 8-hour cooldown.
    """
    shop = get_current_shop()

    # Get only in_stock products
    in_stock_products = Product.query.filter_by(
        shop_id=shop.id,
        stock_status='in_stock'
    ).all()

    if not in_stock_products:
        flash('No in-stock products to verify.', 'warning')
        return redirect(url_for('shopkeeper.freshness'))

    now = datetime.utcnow()
    verified_count = 0
    skipped_count = 0

    for product in in_stock_products:
        can_verify, _ = can_verify_product(product)
        if not can_verify:
            skipped_count += 1
            continue

        product.last_verified_at = now
        product.verified_by = 'shopkeeper'
        product.verification_count = (product.verification_count or 0) + 1
        verified_count += 1

    # Update shop's last activity (only if something was verified)
    if verified_count > 0:
        shop.last_verified_activity = now

    try:
        db.session.commit()

        if verified_count > 0 and skipped_count > 0:
            flash(
                f'✅ {verified_count} product{"s" if verified_count != 1 else ""} verified. '
                f'{skipped_count} skipped (still in 8-hour cooldown).',
                'success'
            )
        elif verified_count > 0:
            flash(
                f'✅ {verified_count} product{"s" if verified_count != 1 else ""} verified as available!',
                'success'
            )
        else:
            flash(
                f'All {skipped_count} product{"s" if skipped_count != 1 else ""} are still in 8-hour cooldown. '
                'Nothing to verify yet.',
                'warning'
            )
    except Exception as e:
        db.session.rollback()
        flash('Failed to verify products.', 'danger')
        print(f'Error: {e}')

    return redirect(url_for('shopkeeper.freshness'))


# ──────────────────────────────────────────────
# VERIFY BATCH (Option A + 8-hour cooldown)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products/verify-batch', methods=['POST'])
@shopkeeper_required
@require_shop
def verify_batch():
    """
    Batch-verify multiple products in one request.
    Enforces 8-hour cooldown per product.
    Accepts JSON: { "product_ids": [1, 2, 3, ...] }
    Returns JSON with verified_ids + skipped_ids (cooldown).
    """
    shop = get_current_shop()

    # Parse payload
    data = request.get_json(silent=True) or {}
    product_ids = data.get('product_ids', [])

    if not product_ids:
        return jsonify({
            'success': False,
            'error': 'No product IDs provided.',
            'verified_count': 0,
            'failed_ids': [],
            'skipped_ids': []
        }), 400

    # Cap at 100 per request for safety
    if len(product_ids) > 100:
        product_ids = product_ids[:100]

    # Sanitize — only integers
    try:
        product_ids = [int(pid) for pid in product_ids]
    except (ValueError, TypeError):
        return jsonify({
            'success': False,
            'error': 'Invalid product IDs.',
            'verified_count': 0,
            'failed_ids': [],
            'skipped_ids': []
        }), 400

    # Fetch only products that belong to this shop
    products = Product.query.filter(
        Product.id.in_(product_ids),
        Product.shop_id == shop.id
    ).all()

    found_ids = {p.id for p in products}
    failed_ids = [pid for pid in product_ids if pid not in found_ids]

    if not products:
        return jsonify({
            'success': False,
            'error': 'None of the products belong to this shop.',
            'verified_count': 0,
            'failed_ids': failed_ids,
            'skipped_ids': []
        }), 404

    now = datetime.utcnow()
    verified_ids = []
    skipped_ids = []

    try:
        for product in products:
            # Check 8-hour cooldown
            can_verify, _ = can_verify_product(product)

            if not can_verify:
                skipped_ids.append(product.id)
                continue

            product.last_verified_at = now
            product.verified_by = 'shopkeeper'
            product.verification_count = (product.verification_count or 0) + 1
            verified_ids.append(product.id)

        # Update shop's last activity (only if something was verified)
        if verified_ids:
            shop.last_verified_activity = now

        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f'Batch verify error: {e}')
        return jsonify({
            'success': False,
            'error': 'Database error while verifying.',
            'verified_count': 0,
            'failed_ids': product_ids,
            'skipped_ids': []
        }), 500

    return jsonify({
        'success': True,
        'verified_count': len(verified_ids),
        'verified_ids': verified_ids,
        'skipped_ids': skipped_ids,
        'failed_ids': failed_ids
    })


# ──────────────────────────────────────────────
# TOGGLE STOCK STATUS (Quick action — bypasses cooldown)
# ──────────────────────────────────────────────
@shopkeeper_bp.route('/products/<int:product_id>/toggle-stock', methods=['POST'])
@shopkeeper_required
@require_shop
def toggle_stock(product_id):
    """
    Quick toggle stock status.
    Marking 'in_stock' bypasses cooldown (freshness reflects real state).
    """
    shop = get_current_shop()

    product = Product.query.filter_by(
        id=product_id,
        shop_id=shop.id
    ).first_or_404()

    # Toggle
    if product.stock_status == 'in_stock':
        product.stock_status = 'out_of_stock'
        msg = f'"{product.name}" marked as out of stock.'
    else:
        product.stock_status = 'in_stock'
        # When marking back as in_stock, refresh freshness (bypass cooldown
        # because stock state changed — this is a legitimate freshness update)
        product.last_verified_at = datetime.utcnow()
        product.verified_by = 'shopkeeper'
        product.verification_count = (product.verification_count or 0) + 1
        msg = f'"{product.name}" marked as in stock.'

    try:
        db.session.commit()
        flash(msg, 'success')
    except Exception as e:
        db.session.rollback()
        flash('Failed to update stock status.', 'danger')
        print(f'Error: {e}')

    return redirect(request.referrer or url_for('shopkeeper.freshness'))