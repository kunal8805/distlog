from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, Response
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from sqlalchemy import or_, and_, func
import csv
import io

# Import from app.py
from models import db

# Import models
from models import Customer, Shop, Category, Product, Order, OrderItem, Review, Favorite, Subscription, Offer, User, SearchSynonym, SearchQuery

# Import decorator from auth.py
from auth import admin_required

# Create blueprint
admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

# ──────────────────────────────────────────────
# ADMIN DASHBOARD
# ──────────────────────────────────────────────
@admin_bp.route('/dashboard')
@admin_required
def dashboard():
    """
    Admin dashboard with platform overview
    """
    # Platform stats
    total_shops = Shop.query.count()
    approved_shops = Shop.query.filter_by(is_approved=True).count()
    pending_shops = Shop.query.filter_by(is_approved=False).count()
    
    total_customers = Customer.query.count()
    active_customers = Customer.query.filter_by(is_active=True).count()
    
    total_products = Product.query.count()
    approved_products = Product.query.filter_by(is_approved=True).count()
    pending_products = Product.query.filter_by(is_approved=False).count()
    
    total_orders = Order.query.count()
    pending_orders = Order.query.filter_by(status='pending').count()
    completed_orders = Order.query.filter_by(status='completed').count()
    
    total_reviews = Review.query.count()
    
    # Revenue calculation
    total_revenue = db.session.query(func.sum(Subscription.amount)).filter(
        Subscription.payment_status == 'success'
    ).scalar() or 0
    
    # Monthly revenue
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_revenue = db.session.query(func.sum(Subscription.amount)).filter(
        Subscription.payment_status == 'success',
        Subscription.created_at >= month_start
    ).scalar() or 0
    
    # Recent shops
    recent_shops = Shop.query.order_by(Shop.created_at.desc()).limit(5).all()
    
    # Recent customers
    recent_customers = Customer.query.order_by(Customer.created_at.desc()).limit(5).all()
    
    # Recent orders
    recent_orders = Order.query.order_by(Order.created_at.desc()).limit(5).all()
    
    # Recent orders with shop names
    recent_orders_with_shops = []
    for order in recent_orders:
        shop = Shop.query.get(order.shop_id)
        recent_orders_with_shops.append({
            'order': order,
            'shop': shop
        })
    
    # Sales data for last 30 days
    sales_data = []
    for i in range(29, -1, -1):
        day = datetime.utcnow().date() - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time())
        day_end = datetime.combine(day, datetime.max.time())
        
        day_orders = Order.query.filter(
            Order.created_at >= day_start,
            Order.created_at <= day_end,
            Order.status != 'cancelled'
        ).count()
        
        day_revenue = db.session.query(func.sum(Subscription.amount)).filter(
            Subscription.payment_status == 'success',
            Subscription.created_at >= day_start,
            Subscription.created_at <= day_end
        ).scalar() or 0
        
        sales_data.append({
            'date': day.strftime('%d %b'),
            'orders': day_orders,
            'revenue': day_revenue
        })
    
    # Shops growth data (last 7 days)
    shops_growth = []
    for i in range(6, -1, -1):
        day = datetime.utcnow().date() - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time())
        day_end = datetime.combine(day, datetime.max.time())
        
        day_shops = Shop.query.filter(
            Shop.created_at >= day_start,
            Shop.created_at <= day_end
        ).count()
        
        shops_growth.append({
            'date': day.strftime('%d %b'),
            'shops': day_shops
        })
    
    return render_template('admin/dashboard.html',
                           total_shops=total_shops,
                           approved_shops=approved_shops,
                           pending_shops=pending_shops,
                           total_customers=total_customers,
                           active_customers=active_customers,
                           total_products=total_products,
                           approved_products=approved_products,
                           pending_products=pending_products,
                           total_orders=total_orders,
                           pending_orders=pending_orders,
                           completed_orders=completed_orders,
                           total_reviews=total_reviews,
                           total_revenue=total_revenue,
                           monthly_revenue=monthly_revenue,
                           recent_shops=recent_shops,
                           recent_customers=recent_customers,
                           recent_orders_with_shops=recent_orders_with_shops,
                           sales_data=sales_data,
                           shops_growth=shops_growth)


# ──────────────────────────────────────────────
# MANAGE SHOPS
# ──────────────────────────────────────────────
@admin_bp.route('/shops')
@admin_required
def shops():
    """
    List all shops with filters
    """
    # Get filter parameters
    status = request.args.get('status', '').strip()
    search = request.args.get('search', '').strip()
    city = request.args.get('city', '').strip()
    
    # Base query
    shops_query = Shop.query
    
    # Apply status filter
    if status == 'approved':
        shops_query = shops_query.filter(Shop.is_approved == True)
    elif status == 'pending':
        shops_query = shops_query.filter(Shop.is_approved == False)
    elif status == 'suspended':
        shops_query = shops_query.filter(Shop.is_suspended == True)
    elif status == 'active':
        shops_query = shops_query.filter(Shop.is_active == True)
    
    # Apply search (only shop_name since owner_name/phone moved to User)
    if search:
        shops_query = shops_query.filter(
            Shop.shop_name.ilike(f'%{search}%')
        )
    
    # Apply city filter
    if city:
        shops_query = shops_query.filter(Shop.city.ilike(f'%{city}%'))
    
    # Order by newest
    all_shops = shops_query.order_by(Shop.created_at.desc()).all()
    
    # Enrich with owner info
    shops_with_owners = []
    for shop in all_shops:
        shops_with_owners.append({
            'shop': shop,
            'owner': shop.owner
        })
    
    # Get cities for filter
    cities = db.session.query(Shop.city).distinct().order_by(Shop.city).all()
    
    return render_template('admin/shops.html',
                           shops=shops_with_owners,
                           cities=cities,
                           current_status=status,
                           search=search,
                           current_city=city)


# ──────────────────────────────────────────────
# SHOP DETAIL
# ──────────────────────────────────────────────
@admin_bp.route('/shops/<int:shop_id>')
@admin_required
def shop_detail(shop_id):
    """
    View single shop detail
    """
    shop = Shop.query.get_or_404(shop_id)
    
    # Get shop products
    products = Product.query.filter_by(shop_id=shop.id).order_by(Product.created_at.desc()).all()
    
    # Get shop orders
    orders = Order.query.filter_by(shop_id=shop.id).order_by(Order.created_at.desc()).all()
    
    # Get shop reviews (only shop type)
    shop_reviews = Review.query.filter_by(
        shop_id=shop.id, 
        review_type='shop'
    ).order_by(Review.created_at.desc()).all()
    
    # Get product reviews for this shop
    product_reviews = Review.query.filter_by(
        shop_id=shop.id, 
        review_type='product'
    ).order_by(Review.created_at.desc()).all()
    
    # Get subscription history
    subscriptions = Subscription.query.filter_by(shop_id=shop.id).order_by(Subscription.created_at.desc()).all()
    
    return render_template('admin/shop_detail.html',
                           shop=shop,
                           products=products,
                           orders=orders,
                           shop_reviews=shop_reviews,
                           product_reviews=product_reviews,
                           subscriptions=subscriptions)


# ──────────────────────────────────────────────
# APPROVE SHOP
# ──────────────────────────────────────────────
@admin_bp.route('/shops/<int:shop_id>/approve')
@admin_required
def approve_shop(shop_id):
    """
    Approve shop
    """
    shop = Shop.query.get_or_404(shop_id)
    
    shop.is_approved = True
    shop.is_active = True
    shop.is_suspended = False
    shop.updated_at = datetime.utcnow()
    
    db.session.commit()
    
    flash(f'Shop "{shop.shop_name}" approved successfully!', 'success')
    return redirect(url_for('admin.shops'))


# ──────────────────────────────────────────────
# REJECT SHOP
# ──────────────────────────────────────────────
@admin_bp.route('/shops/<int:shop_id>/reject')
@admin_required
def reject_shop(shop_id):
    """
    Reject shop
    """
    shop = Shop.query.get_or_404(shop_id)
    
    shop.is_approved = False
    shop.is_active = False
    shop.updated_at = datetime.utcnow()
    
    db.session.commit()
    
    flash(f'Shop "{shop.shop_name}" rejected.', 'success')
    return redirect(url_for('admin.shops'))


# ──────────────────────────────────────────────
# SUSPEND SHOP
# ──────────────────────────────────────────────
@admin_bp.route('/shops/<int:shop_id>/suspend')
@admin_required
def suspend_shop(shop_id):
    """
    Suspend shop
    """
    shop = Shop.query.get_or_404(shop_id)
    
    shop.is_suspended = True
    shop.is_active = False
    shop.updated_at = datetime.utcnow()
    
    db.session.commit()
    
    flash(f'Shop "{shop.shop_name}" suspended.', 'success')
    return redirect(url_for('admin.shop_detail', shop_id=shop_id))


# ──────────────────────────────────────────────
# UNSUSPEND SHOP
# ──────────────────────────────────────────────
@admin_bp.route('/shops/<int:shop_id>/unsuspend')
@admin_required
def unsuspend_shop(shop_id):
    """
    Unsuspend shop
    """
    shop = Shop.query.get_or_404(shop_id)
    
    shop.is_suspended = False
    shop.is_active = True
    shop.updated_at = datetime.utcnow()
    
    db.session.commit()
    
    flash(f'Shop "{shop.shop_name}" unsuspended.', 'success')
    return redirect(url_for('admin.shop_detail', shop_id=shop_id))


# ──────────────────────────────────────────────
# DELETE SHOP
# ──────────────────────────────────────────────
@admin_bp.route('/shops/<int:shop_id>/delete')
@admin_required
def delete_shop(shop_id):
    """
    Delete shop
    """
    shop = Shop.query.get_or_404(shop_id)
    
    db.session.delete(shop)
    db.session.commit()
    
    flash(f'Shop "{shop.shop_name}" deleted.', 'success')
    return redirect(url_for('admin.shops'))


# ──────────────────────────────────────────────
# MANAGE PRODUCTS
# ──────────────────────────────────────────────
@admin_bp.route('/products')
@admin_required
def products():
    """
    List all products with filters
    """
    # Get filter parameters
    status = request.args.get('status', '').strip()
    search = request.args.get('search', '').strip()
    shop_id = request.args.get('shop_id', '').strip()
    category_id = request.args.get('category_id', '').strip()
    
    # Base query
    products_query = Product.query
    
    # Apply status filter
    if status == 'approved':
        products_query = products_query.filter(Product.is_approved == True)
    elif status == 'pending':
        products_query = products_query.filter(Product.is_approved == False)
    elif status == 'active':
        products_query = products_query.filter(Product.is_active == True)
    elif status == 'inactive':
        products_query = products_query.filter(Product.is_active == False)
    
    # Apply search
    if search:
        products_query = products_query.filter(
            or_(
                Product.name.ilike(f'%{search}%'),
                Product.brand.ilike(f'%{search}%'),
                Product.model.ilike(f'%{search}%')
            )
        )
    
    # Apply shop filter
    if shop_id:
        products_query = products_query.filter(Product.shop_id == int(shop_id))
    
    # Apply category filter
    if category_id:
        products_query = products_query.filter(Product.category_id == int(category_id))
    
    # Order by newest
    all_products = products_query.order_by(Product.created_at.desc()).all()
    
    # Get shops and categories for filters
    shops = Shop.query.all()
    categories = Category.query.filter_by(is_active=True).all()
    
    return render_template('admin/products.html',
                           products=all_products,
                           shops=shops,
                           categories=categories,
                           current_status=status,
                           search=search,
                           current_shop_id=shop_id,
                           current_category_id=category_id)


# ──────────────────────────────────────────────
# APPROVE PRODUCT
# ──────────────────────────────────────────────
@admin_bp.route('/products/<int:product_id>/approve')
@admin_required
def approve_product(product_id):
    """
    Approve product
    """
    product = Product.query.get_or_404(product_id)
    
    product.is_approved = True
    product.is_active = True
    product.rejection_reason = None
    product.updated_at = datetime.utcnow()
    
    db.session.commit()
    
    flash(f'Product "{product.name}" approved!', 'success')
    return redirect(request.referrer or url_for('admin.products'))


# ──────────────────────────────────────────────
# BULK APPROVE PRODUCTS
# ──────────────────────────────────────────────
@admin_bp.route('/products/bulk-approve', methods=['POST'])
@admin_required
def bulk_approve_products():
    """
    Bulk approve multiple products
    """
    product_ids = request.form.getlist('product_ids')
    
    if not product_ids:
        flash('No products selected.', 'warning')
        return redirect(url_for('admin.products'))
    
    products = Product.query.filter(Product.id.in_(product_ids)).all()
    for product in products:
        product.is_approved = True
        product.is_active = True
        product.rejection_reason = None
        product.updated_at = datetime.utcnow()
    
    db.session.commit()
    flash(f'{len(products)} products approved!', 'success')
    return redirect(url_for('admin.products'))


# ──────────────────────────────────────────────
# BULK REJECT PRODUCTS
# ──────────────────────────────────────────────
@admin_bp.route('/products/bulk-reject', methods=['POST'])
@admin_required
def bulk_reject_products():
    """
    Bulk reject multiple products
    """
    product_ids = request.form.getlist('product_ids')
    reason = request.form.get('rejection_reason', 'Other')
    comment = request.form.get('rejection_comment', '')
    
    if not product_ids:
        flash('No products selected.', 'warning')
        return redirect(url_for('admin.products'))
    
    full_reason = reason
    if comment:
        full_reason = f'{reason}: {comment}'
    
    products = Product.query.filter(Product.id.in_(product_ids)).all()
    for product in products:
        product.is_approved = False
        product.is_active = False
        product.rejection_reason = full_reason
        product.updated_at = datetime.utcnow()
    
    db.session.commit()
    flash(f'{len(products)} products rejected.', 'warning')
    return redirect(url_for('admin.products'))


# ──────────────────────────────────────────────
# REJECT PRODUCT
# ──────────────────────────────────────────────
@admin_bp.route('/products/<int:product_id>/reject', methods=['GET', 'POST'])
@admin_required
def reject_product(product_id):
    """
    Reject product with reason
    """
    product = Product.query.get_or_404(product_id)
    
    if request.method == 'POST':
        reason = request.form.get('rejection_reason', 'Other')
        comment = request.form.get('rejection_comment', '')
        
        full_reason = reason
        if comment:
            full_reason = f'{reason}: {comment}'
        
        product.is_approved = False
        product.is_active = False
        product.rejection_reason = full_reason
        product.updated_at = datetime.utcnow()
        
        db.session.commit()
        flash(f'Product "{product.name}" rejected.', 'warning')
        return redirect(url_for('admin.products'))
    
    return render_template('admin/reject_product.html', product=product)


# ──────────────────────────────────────────────
# TOGGLE PRODUCT FEATURED
# ──────────────────────────────────────────────
@admin_bp.route('/products/<int:product_id>/feature')
@admin_required
def toggle_featured(product_id):
    """
    Toggle product featured status
    """
    product = Product.query.get_or_404(product_id)
    
    product.is_featured = not product.is_featured
    db.session.commit()
    
    status = 'featured' if product.is_featured else 'unfeatured'
    flash(f'Product "{product.name}" {status}.', 'success')
    return redirect(request.referrer or url_for('admin.products'))


# ──────────────────────────────────────────────
# DELETE PRODUCT
# ──────────────────────────────────────────────
@admin_bp.route('/products/<int:product_id>/delete')
@admin_required
def delete_product(product_id):
    """
    Delete product
    """
    product = Product.query.get_or_404(product_id)
    
    db.session.delete(product)
    db.session.commit()
    
    flash(f'Product "{product.name}" deleted.', 'success')
    return redirect(request.referrer or url_for('admin.products'))


# ──────────────────────────────────────────────
# MANAGE CUSTOMERS
# ──────────────────────────────────────────────
@admin_bp.route('/customers')
@admin_required
def customers():
    """
    List all customers
    """
    # Get filter parameters
    search = request.args.get('search', '').strip()
    status = request.args.get('status', '').strip()
    
    # Base query
    customers_query = Customer.query
    
    # Apply search
    if search:
        customers_query = customers_query.filter(
            or_(
                Customer.name.ilike(f'%{search}%'),
                Customer.email.ilike(f'%{search}%'),
                Customer.phone.ilike(f'%{search}%')
            )
        )
    
    # Apply status filter
    if status == 'active':
        customers_query = customers_query.filter(Customer.is_active == True)
    elif status == 'inactive':
        customers_query = customers_query.filter(Customer.is_active == False)
    
    # Order by newest
    all_customers = customers_query.order_by(Customer.created_at.desc()).all()
    
    # Get order counts for each customer
    customers_with_stats = []
    for customer in all_customers:
        order_count = Order.query.filter_by(customer_id=customer.id).count()
        review_count = Review.query.filter_by(customer_id=customer.id).count()
        favorite_count = Favorite.query.filter_by(customer_id=customer.id).count()
        
        customers_with_stats.append({
            'customer': customer,
            'order_count': order_count,
            'review_count': review_count,
            'favorite_count': favorite_count
        })
    
    return render_template('admin/customers.html',
                           customers_with_stats=customers_with_stats,
                           search=search,
                           current_status=status)


# ──────────────────────────────────────────────
# CUSTOMER DETAIL
# ──────────────────────────────────────────────
@admin_bp.route('/customers/<int:customer_id>')
@admin_required
def customer_detail(customer_id):
    """
    View single customer detail
    """
    customer = Customer.query.get_or_404(customer_id)
    
    # Get customer orders
    orders = Order.query.filter_by(customer_id=customer.id).order_by(Order.created_at.desc()).all()
    
    # Get customer reviews
    reviews = Review.query.filter_by(customer_id=customer.id).order_by(Review.created_at.desc()).all()
    
    # Get customer favorites
    favorites = Favorite.query.filter_by(customer_id=customer.id).order_by(Favorite.created_at.desc()).all()
    
    return render_template('admin/customer_detail.html',
                           customer=customer,
                           orders=orders,
                           reviews=reviews,
                           favorites=favorites)


# ──────────────────────────────────────────────
# SUSPEND CUSTOMER
# ──────────────────────────────────────────────
@admin_bp.route('/customers/<int:customer_id>/suspend')
@admin_required
def suspend_customer(customer_id):
    """
    Suspend customer
    """
    customer = Customer.query.get_or_404(customer_id)
    
    customer.is_active = False
    db.session.commit()
    
    flash(f'Customer "{customer.name}" suspended.', 'success')
    return redirect(request.referrer or url_for('admin.customers'))


# ──────────────────────────────────────────────
# UNSUSPEND CUSTOMER
# ──────────────────────────────────────────────
@admin_bp.route('/customers/<int:customer_id>/unsuspend')
@admin_required
def unsuspend_customer(customer_id):
    """
    Unsuspend customer
    """
    customer = Customer.query.get_or_404(customer_id)
    
    customer.is_active = True
    db.session.commit()
    
    flash(f'Customer "{customer.name}" unsuspended.', 'success')
    return redirect(request.referrer or url_for('admin.customers'))


# ──────────────────────────────────────────────
# DELETE CUSTOMER
# ──────────────────────────────────────────────
@admin_bp.route('/customers/<int:customer_id>/delete')
@admin_required
def delete_customer(customer_id):
    """
    Delete customer
    """
    customer = Customer.query.get_or_404(customer_id)
    
    db.session.delete(customer)
    db.session.commit()
    
    flash(f'Customer "{customer.name}" deleted.', 'success')
    return redirect(url_for('admin.customers'))


# ──────────────────────────────────────────────
# MANAGE CATEGORIES
# ──────────────────────────────────────────────
@admin_bp.route('/categories')
@admin_required
def categories():
    """
    List all categories
    """
    all_categories = Category.query.order_by(Category.name).all()
    
    # Get product count for each category
    categories_with_counts = []
    for category in all_categories:
        product_count = Product.query.filter_by(category_id=category.id).count()
        categories_with_counts.append({
            'category': category,
            'product_count': product_count
        })
    
    return render_template('admin/categories.html',
                           categories_with_counts=categories_with_counts)


# ──────────────────────────────────────────────
# ADD CATEGORY
# ──────────────────────────────────────────────
@admin_bp.route('/categories/add', methods=['POST'])
@admin_required
def add_category():
    """
    Add new category
    """
    name = request.form.get('name', '').strip()
    icon = request.form.get('icon', '').strip()
    
    if not name:
        flash('Please enter category name.', 'danger')
        return redirect(url_for('admin.categories'))
    
    # Check if category already exists
    existing = Category.query.filter_by(name=name).first()
    if existing:
        flash('Category already exists.', 'warning')
        return redirect(url_for('admin.categories'))
    
    # Create category
    category = Category(
        name=name,
        icon=icon if icon else None,
        is_active=True,
        created_at=datetime.utcnow()
    )
    category.generate_slug()
    
    try:
        db.session.add(category)
        db.session.commit()
        flash(f'Category "{name}" added successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Failed to add category.', 'danger')
        print(f'Error: {e}')
    
    return redirect(url_for('admin.categories'))


# ──────────────────────────────────────────────
# EDIT CATEGORY
# ──────────────────────────────────────────────
@admin_bp.route('/categories/<int:category_id>/edit', methods=['POST'])
@admin_required
def edit_category(category_id):
    """
    Edit category
    """
    category = Category.query.get_or_404(category_id)
    
    name = request.form.get('name', '').strip()
    icon = request.form.get('icon', '').strip()
    
    if not name:
        flash('Please enter category name.', 'danger')
        return redirect(url_for('admin.categories'))
    
    category.name = name
    category.icon = icon if icon else None
    category.generate_slug()
    
    db.session.commit()
    
    flash(f'Category updated successfully!', 'success')
    return redirect(url_for('admin.categories'))


# ──────────────────────────────────────────────
# DELETE CATEGORY
# ──────────────────────────────────────────────
@admin_bp.route('/categories/<int:category_id>/delete')
@admin_required
def delete_category(category_id):
    """
    Delete category
    """
    category = Category.query.get_or_404(category_id)
    
    # Check if category has products
    product_count = Product.query.filter_by(category_id=category_id).count()
    
    if product_count > 0:
        flash(f'Cannot delete category with {product_count} products. Move products first.', 'warning')
        return redirect(url_for('admin.categories'))
    
    db.session.delete(category)
    db.session.commit()
    
    flash(f'Category "{category.name}" deleted.', 'success')
    return redirect(url_for('admin.categories'))


# ──────────────────────────────────────────────
# TOGGLE CATEGORY STATUS
# ──────────────────────────────────────────────
@admin_bp.route('/categories/<int:category_id>/toggle')
@admin_required
def toggle_category(category_id):
    """
    Toggle category active/inactive
    """
    category = Category.query.get_or_404(category_id)
    
    category.is_active = not category.is_active
    db.session.commit()
    
    status = 'activated' if category.is_active else 'deactivated'
    flash(f'Category "{category.name}" {status}.', 'success')
    return redirect(url_for('admin.categories'))


# ──────────────────────────────────────────────
# MANAGE SUBSCRIPTIONS
# ──────────────────────────────────────────────
@admin_bp.route('/subscriptions')
@admin_required
def subscriptions():
    """
    List all subscriptions
    """
    # Get filter parameters
    status = request.args.get('status', '').strip()
    plan = request.args.get('plan', '').strip()
    
    # Base query
    subs_query = Subscription.query
    
    # Apply filters
    if status:
        subs_query = subs_query.filter(Subscription.payment_status == status)
    
    if plan:
        subs_query = subs_query.filter(Subscription.plan == plan)
    
    # Order by newest
    all_subscriptions = subs_query.order_by(Subscription.created_at.desc()).all()
    
    # Get shop names
    subs_with_shops = []
    for sub in all_subscriptions:
        shop = Shop.query.get(sub.shop_id)
        subs_with_shops.append({
            'subscription': sub,
            'shop': shop
        })
    
    return render_template('admin/subscriptions.html',
                           subscriptions_with_shops=subs_with_shops,
                           current_status=status,
                           current_plan=plan)


# ──────────────────────────────────────────────
# ACTIVATE SUBSCRIPTION
# ──────────────────────────────────────────────
@admin_bp.route('/subscriptions/<int:sub_id>/activate')
@admin_required
def activate_subscription(sub_id):
    """
    Activate subscription
    """
    subscription = Subscription.query.get_or_404(sub_id)
    
    subscription.payment_status = 'success'
    subscription.is_active = True
    
    # Update shop subscription
    shop = Shop.query.get(subscription.shop_id)
    shop.subscription_plan = subscription.plan
    shop.subscription_start = subscription.start_date
    shop.subscription_end = subscription.end_date
    
    db.session.commit()
    
    flash('Subscription activated successfully!', 'success')
    return redirect(url_for('admin.subscriptions'))


# ──────────────────────────────────────────────
# CANCEL SUBSCRIPTION
# ──────────────────────────────────────────────
@admin_bp.route('/subscriptions/<int:sub_id>/cancel')
@admin_required
def cancel_subscription(sub_id):
    """
    Cancel subscription
    """
    subscription = Subscription.query.get_or_404(sub_id)
    
    subscription.is_active = False
    subscription.payment_status = 'cancelled'
    
    db.session.commit()
    
    flash('Subscription cancelled.', 'success')
    return redirect(url_for('admin.subscriptions'))


# ──────────────────────────────────────────────
# REPORTS
# ──────────────────────────────────────────────
@admin_bp.route('/reports')
@admin_required
def reports():
    """
    Platform reports
    """
    # Get date range
    period = request.args.get('period', '30')  # days
    
    try:
        days = int(period)
    except:
        days = 30
    
    start_date = datetime.utcnow() - timedelta(days=days)
    
    # Revenue report
    revenue_data = db.session.query(
        func.date(Subscription.created_at).label('date'),
        func.sum(Subscription.amount).label('revenue'),
        func.count(Subscription.id).label('count')
    ).filter(
        Subscription.payment_status == 'success',
        Subscription.created_at >= start_date
    ).group_by(func.date(Subscription.created_at)).all()
    
    # Orders report
    orders_data = db.session.query(
        func.date(Order.created_at).label('date'),
        func.count(Order.id).label('count'),
        func.sum(Order.total_amount).label('total')
    ).filter(
        Order.created_at >= start_date
    ).group_by(func.date(Order.created_at)).all()
    
    # Shops report
    shops_data = db.session.query(
        func.date(Shop.created_at).label('date'),
        func.count(Shop.id).label('count')
    ).filter(
        Shop.created_at >= start_date
    ).group_by(func.date(Shop.created_at)).all()
    
    # Customers report
    customers_data = db.session.query(
        func.date(Customer.created_at).label('date'),
        func.count(Customer.id).label('count')
    ).filter(
        Customer.created_at >= start_date
    ).group_by(func.date(Customer.created_at)).all()
    
    # Top shops by revenue
    top_shops = db.session.query(
        Shop.shop_name,
        func.count(Order.id).label('order_count'),
        func.sum(Order.total_amount).label('revenue')
    ).join(Order).filter(
        Order.status != 'cancelled'
    ).group_by(Shop.id).order_by(func.sum(Order.total_amount).desc()).limit(10).all()
    
    # Top products by views
    top_products = Product.query.order_by(Product.views.desc()).limit(10).all()
    
    return render_template('admin/reports.html',
                           period=days,
                           revenue_data=revenue_data,
                           orders_data=orders_data,
                           shops_data=shops_data,
                           customers_data=customers_data,
                           top_shops=top_shops,
                           top_products=top_products)


# ──────────────────────────────────────────────
# ALL REVIEWS
# ──────────────────────────────────────────────
@admin_bp.route('/reviews')
@admin_required
def reviews():
    """
    List all reviews with filters
    """
    # Get filter parameters
    review_type = request.args.get('type', '').strip()
    flagged = request.args.get('flagged', '').strip()
    rating = request.args.get('rating', '').strip()
    shop_id = request.args.get('shop_id', '').strip()
    search = request.args.get('search', '').strip()
    page = request.args.get('page', 1, type=int)
    
    # Base query
    reviews_query = Review.query
    
    # Apply review type filter
    if review_type == 'shop':
        reviews_query = reviews_query.filter(Review.review_type == 'shop')
    elif review_type == 'product':
        reviews_query = reviews_query.filter(Review.review_type == 'product')
    
    # Apply flagged filter
    if flagged == 'yes':
        reviews_query = reviews_query.filter(Review.is_flagged == True)
    elif flagged == 'no':
        reviews_query = reviews_query.filter(Review.is_flagged == False)
    
    # Apply rating filter
    if rating:
        reviews_query = reviews_query.filter(Review.rating == int(rating))
    
    # Apply shop filter
    if shop_id:
        reviews_query = reviews_query.filter(Review.shop_id == int(shop_id))
    
    # Apply search
    if search:
        reviews_query = reviews_query.filter(Review.comment.ilike(f'%{search}%'))
    
    # Order by newest
    paginated = reviews_query.order_by(Review.created_at.desc()).paginate(page=page, per_page=30, error_out=False)
    
    # Enrich with shop, product, customer data
    reviews_with_details = []
    for review in paginated.items:
        shop = Shop.query.get(review.shop_id)
        product = Product.query.get(review.product_id) if review.product_id else None
        customer = Customer.query.get(review.customer_id)
        reviews_with_details.append({
            'review': review,
            'shop': shop,
            'product': product,
            'customer': customer
        })
    
    # Get shops for filter
    shops = Shop.query.all()
    
    # Stats
    total_reviews = Review.query.count()
    shop_reviews_count = Review.query.filter_by(review_type='shop').count()
    product_reviews_count = Review.query.filter_by(review_type='product').count()
    flagged_count = Review.query.filter_by(is_flagged=True).count()
    
    return render_template('admin/reviews/all_reviews.html',
                           reviews_with_details=reviews_with_details,
                           paginated=paginated,
                           shops=shops,
                           current_type=review_type,
                           current_flagged=flagged,
                           current_rating=rating,
                           current_shop_id=shop_id,
                           search=search,
                           total_reviews=total_reviews,
                           shop_reviews_count=shop_reviews_count,
                           product_reviews_count=product_reviews_count,
                           flagged_count=flagged_count)


# ──────────────────────────────────────────────
# REVIEW ANALYTICS
# ──────────────────────────────────────────────
@admin_bp.route('/reviews/analytics')
@admin_required
def review_analytics():
    """
    Review analytics dashboard
    """
    from sqlalchemy import desc
    
    # Overall stats
    total_reviews = Review.query.count()
    shop_reviews_count = Review.query.filter_by(review_type='shop').count()
    product_reviews_count = Review.query.filter_by(review_type='product').count()
    flagged_count = Review.query.filter_by(is_flagged=True).count()
    
    # Unique reviewers
    unique_reviewers = db.session.query(Review.customer_id).distinct().count()
    
    # Average rating
    avg_rating = db.session.query(func.avg(Review.rating)).scalar() or 0
    avg_rating = round(float(avg_rating), 1)
    
    # Reviews today
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    reviews_today = Review.query.filter(Review.created_at >= today_start).count()
    
    # Top rated shops
    top_shops = db.session.query(
        Shop.id,
        Shop.shop_name,
        Shop.city,
        func.avg(Review.rating).label('avg_rating'),
        func.count(Review.id).label('review_count')
    ).join(Review, Review.shop_id == Shop.id).filter(
        Review.review_type == 'shop'
    ).group_by(Shop.id).having(
        func.count(Review.id) >= 1
    ).order_by(desc('avg_rating')).limit(10).all()
    
    # Worst rated shops
    worst_shops = db.session.query(
        Shop.id,
        Shop.shop_name,
        Shop.city,
        func.avg(Review.rating).label('avg_rating'),
        func.count(Review.id).label('review_count')
    ).join(Review, Review.shop_id == Shop.id).filter(
        Review.review_type == 'shop'
    ).group_by(Shop.id).having(
        func.count(Review.id) >= 1
    ).order_by('avg_rating').limit(10).all()
    
    # Most reviewed products
    top_products = db.session.query(
        Product.id,
        Product.name,
        Product.brand,
        func.avg(Review.rating).label('avg_rating'),
        func.count(Review.id).label('review_count')
    ).join(Review, Review.product_id == Product.id).filter(
        Review.review_type == 'product'
    ).group_by(Product.id).order_by(desc('review_count')).limit(10).all()
    
    # Suspicious users (many reviews)
    suspicious_users = db.session.query(
        Customer.id,
        Customer.name,
        Customer.email,
        func.count(Review.id).label('review_count'),
        func.avg(Review.rating).label('avg_rating')
    ).join(Review, Review.customer_id == Customer.id).group_by(Customer.id).having(
        func.count(Review.id) >= 5
    ).order_by(desc('review_count')).limit(10).all()
    
    # Recent reviews
    recent_reviews = Review.query.order_by(Review.created_at.desc()).limit(10).all()
    
    return render_template('admin/reviews/analytics.html',
                           total_reviews=total_reviews,
                           shop_reviews_count=shop_reviews_count,
                           product_reviews_count=product_reviews_count,
                           flagged_count=flagged_count,
                           unique_reviewers=unique_reviewers,
                           avg_rating=avg_rating,
                           reviews_today=reviews_today,
                           top_shops=top_shops,
                           worst_shops=worst_shops,
                           top_products=top_products,
                           suspicious_users=suspicious_users,
                           recent_reviews=recent_reviews)


# ──────────────────────────────────────────────
# DELETE REVIEW
# ──────────────────────────────────────────────
@admin_bp.route('/reviews/<int:review_id>/delete')
@admin_required
def delete_review(review_id):
    """
    Delete a review
    """
    review = Review.query.get_or_404(review_id)
    
    db.session.delete(review)
    db.session.commit()
    
    flash('Review deleted successfully.', 'success')
    return redirect(request.referrer or url_for('admin.reviews'))


# ──────────────────────────────────────────────
# FLAG REVIEW
# ──────────────────────────────────────────────
@admin_bp.route('/reviews/<int:review_id>/flag', methods=['POST'])
@admin_required
def flag_review(review_id):
    """
    Flag a review as inappropriate
    """
    review = Review.query.get_or_404(review_id)
    
    reason = request.form.get('flag_reason', 'Inappropriate content')
    
    review.is_flagged = True
    review.flag_reason = reason
    review.flagged_at = datetime.utcnow()
    review.flagged_by_admin_id = current_user.id
    
    db.session.commit()
    
    flash('Review flagged.', 'success')
    return redirect(request.referrer or url_for('admin.reviews'))


# ──────────────────────────────────────────────
# UNFLAG REVIEW
# ──────────────────────────────────────────────
@admin_bp.route('/reviews/<int:review_id>/unflag')
@admin_required
def unflag_review(review_id):
    """
    Remove flag from a review
    """
    review = Review.query.get_or_404(review_id)
    
    review.is_flagged = False
    review.flag_reason = None
    review.flagged_at = None
    review.flagged_by_admin_id = None
    
    db.session.commit()
    
    flash('Review unflagged.', 'success')
    return redirect(request.referrer or url_for('admin.reviews'))


# ──────────────────────────────────────────────
# SHOP REVIEWS (Specific Shop)
# ──────────────────────────────────────────────
@admin_bp.route('/reviews/shop/<int:shop_id>')
@admin_required
def shop_reviews(shop_id):
    """
    View all reviews for a specific shop
    """
    shop = Shop.query.get_or_404(shop_id)
    
    shop_reviews = Review.query.filter_by(
        shop_id=shop_id,
        review_type='shop'
    ).order_by(Review.created_at.desc()).all()
    
    product_reviews = Review.query.filter_by(
        shop_id=shop_id,
        review_type='product'
    ).order_by(Review.created_at.desc()).all()
    
    # Rating distribution for shop
    shop_rating_dist = {
        5: len([r for r in shop_reviews if r.rating == 5]),
        4: len([r for r in shop_reviews if r.rating == 4]),
        3: len([r for r in shop_reviews if r.rating == 3]),
        2: len([r for r in shop_reviews if r.rating == 2]),
        1: len([r for r in shop_reviews if r.rating == 1])
    }
    
    return render_template('admin/reviews/shop_reviews.html',
                           shop=shop,
                           shop_reviews=shop_reviews,
                           product_reviews=product_reviews,
                           shop_rating_dist=shop_rating_dist)


# ──────────────────────────────────────────────
# PRODUCT REVIEWS (Specific Product)
# ──────────────────────────────────────────────
@admin_bp.route('/reviews/product/<int:product_id>')
@admin_required
def product_reviews(product_id):
    """
    View all reviews for a specific product
    """
    product = Product.query.get_or_404(product_id)
    
    reviews = Review.query.filter_by(
        product_id=product_id,
        review_type='product'
    ).order_by(Review.created_at.desc()).all()
    
    # Rating distribution
    rating_dist = {
        5: len([r for r in reviews if r.rating == 5]),
        4: len([r for r in reviews if r.rating == 4]),
        3: len([r for r in reviews if r.rating == 3]),
        2: len([r for r in reviews if r.rating == 2]),
        1: len([r for r in reviews if r.rating == 1])
    }
    
    return render_template('admin/reviews/product_reviews.html',
                           product=product,
                           reviews=reviews,
                           rating_dist=rating_dist)


# ──────────────────────────────────────────────
# EXPORT SHOPS CSV
# ──────────────────────────────────────────────
@admin_bp.route('/export/shops')
@admin_required
def export_shops():
    """
    Export shops to CSV
    """
    shops = Shop.query.all()
    
    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header row
    writer.writerow(['ID', 'Shop Name', 'Username', 'Phone', 'City', 'Status', 'Created'])
    
    # Data rows
    for shop in shops:
        status = 'Approved' if shop.is_approved else 'Pending'
        owner = shop.owner  # User relationship
        writer.writerow([
            shop.id,
            shop.shop_name,
            owner.username if owner else 'N/A',
            owner.phone if owner else 'N/A',
            shop.city,
            status,
            shop.created_at.strftime('%Y-%m-%d')
        ])
    
    # Return CSV
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=shops.csv'}
    )


# ──────────────────────────────────────────────
# EXPORT PRODUCTS CSV
# ──────────────────────────────────────────────
@admin_bp.route('/export/products')
@admin_required
def export_products():
    """
    Export products to CSV
    """
    products = Product.query.all()
    
    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header row
    writer.writerow(['ID', 'Name', 'Brand', 'Price', 'Shop', 'Category', 'Status'])
    
    # Data rows
    for product in products:
        shop = Shop.query.get(product.shop_id)
        category = Category.query.get(product.category_id)
        status = 'Approved' if product.is_approved else 'Pending'
        
        writer.writerow([
            product.id,
            product.name,
            product.brand,
            product.price,
            shop.shop_name if shop else 'N/A',
            category.name if category else 'N/A',
            status
        ])
    
    # Return CSV
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=products.csv'}
    )


# ──────────────────────────────────────────────
# EXPORT ORDERS CSV
# ──────────────────────────────────────────────
@admin_bp.route('/export/orders')
@admin_required
def export_orders():
    """
    Export orders to CSV
    """
    orders = Order.query.all()
    
    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header row
    writer.writerow(['Order Number', 'Customer', 'Phone', 'Shop', 'Total', 'Status', 'Date'])
    
    # Data rows
    for order in orders:
        shop = Shop.query.get(order.shop_id)
        
        writer.writerow([
            order.order_number,
            order.customer_name,
            order.customer_phone,
            shop.shop_name if shop else 'N/A',
            order.total_amount,
            order.status,
            order.created_at.strftime('%Y-%m-%d %H:%M')
        ])
    
    # Return CSV
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=orders.csv'}
    )


# ──────────────────────────────────────────────
# EXPORT REVIEWS CSV
# ──────────────────────────────────────────────
@admin_bp.route('/export/reviews')
@admin_required
def export_reviews():
    """
    Export all reviews to CSV
    """
    reviews = Review.query.order_by(Review.created_at.desc()).all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    
    writer.writerow(['ID', 'Type', 'Rating', 'Comment', 'Customer', 'Shop', 'Product', 'Flagged', 'Date'])
    
    for review in reviews:
        customer = Customer.query.get(review.customer_id)
        shop = Shop.query.get(review.shop_id)
        product = Product.query.get(review.product_id) if review.product_id else None
        
        writer.writerow([
            review.id,
            review.review_type,
            review.rating,
            review.comment or '',
            customer.name if customer else 'N/A',
            shop.shop_name if shop else 'N/A',
            product.name if product else 'N/A',
            'Yes' if review.is_flagged else 'No',
            review.created_at.strftime('%Y-%m-%d %H:%M')
        ])
    
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=reviews.csv'}
    )


# ──────────────────────────────────────────────
# PRODUCT SEARCH TAGS EDITOR
# ──────────────────────────────────────────────
@admin_bp.route('/products/<int:product_id>/tags', methods=['GET', 'POST'])
@admin_required
def product_tags(product_id):
    """
    Manage search tags for a product
    """
    product = Product.query.get_or_404(product_id)
    
    if request.method == 'POST':
        action = request.form.get('action', 'save')
        
        if action == 'autogenerate':
            parts = [
                product.name,
                product.brand or '',
                product.category.name if product.category else '',
                product.category.search_keywords if product.category and product.category.search_keywords else '',
                product.model or ''
            ]
            raw_text = ' '.join([p for p in parts if p]).lower()
            words = set(raw_text.replace(',', ' ').replace('-', ' ').split())
            
            extra = set()
            for w in list(words):
                if len(w) > 3:
                    stripped = []
                    prev = ''
                    for char in w:
                        if char != prev:
                            stripped.append(char)
                        prev = char
                    extra.add(''.join(stripped))
            
            combined_tags = ' '.join(sorted(list(words.union(extra))))
            product.search_tags = combined_tags
            flash('Search tags auto-generated! Verify and save if satisfied.', 'info')
            return render_template('admin/product_tags.html', product=product)
            
        else:
            tags = request.form.get('search_tags', '').strip()
            product.search_tags = tags
            product.updated_at = datetime.utcnow()
            db.session.commit()
            flash(f'Search tags updated for "{product.name}".', 'success')
            return redirect(url_for('admin.product_tags', product_id=product.id))
            
    return render_template('admin/product_tags.html', product=product)


# ──────────────────────────────────────────────
# CATEGORY KEYWORDS EDITOR
# ──────────────────────────────────────────────
@admin_bp.route('/categories/<int:category_id>/keywords', methods=['GET', 'POST'])
@admin_required
def category_keywords(category_id):
    """
    Manage search keywords for a category
    """
    category = Category.query.get_or_404(category_id)
    
    if request.method == 'POST':
        action = request.form.get('action', 'save')
        
        if action == 'autosuggest':
            name_norm = category.name.lower().strip()
            presets = {
                'electronics': 'electronics, gadget, appliance, tech, device, digital, electric',
                'footwear': 'footwear, shoes, sneakers, chappal, sandals, boots, heels, loafers, footwear shop',
                'clothing': 'clothing, clothes, wear, apparel, dress, fashion, garments, outfit, shirt, pants',
                'accessories': 'accessories, jewellery, belt, wallet, sunglasses, hat, scarf, jewelry',
                'mobile phones': 'mobile, phone, smartphone, cellphone, iphone, android, cell, 5g phone',
                'tv & appliances': 'tv, television, smart tv, led tv, fridge, refrigerator, washing machine, ac, appliance',
                'watches': 'watches, watch, wristwatch, timepiece, smart watch, smartwatch, analog, digital watch',
                'bags': 'bags, bag, backpack, luggage, purse, handbag, travel bag, duffle, briefcase'
            }
            suggested = presets.get(name_norm, f"{name_norm}, buy {name_norm}, best {name_norm}, local {name_norm}")
            category.search_keywords = suggested
            flash('Category keywords suggested! Save to confirm.', 'info')
            return render_template('admin/category_keywords.html', category=category)
        else:
            keywords = request.form.get('search_keywords', '').strip()
            category.search_keywords = keywords
            db.session.commit()
            flash(f'Search keywords updated for category "{category.name}".', 'success')
            return redirect(url_for('admin.categories'))
            
    return render_template('admin/category_keywords.html', category=category)


# ──────────────────────────────────────────────
# SYNONYM MANAGER
# ──────────────────────────────────────────────
@admin_bp.route('/synonyms')
@admin_required
def synonyms():
    """
    List and manage synonyms
    """
    all_synonyms = SearchSynonym.query.order_by(SearchSynonym.primary_word.asc()).all()
    test_query = request.args.get('test_query', '').strip()
    expanded_terms = []
    
    if test_query:
        tokens = [t.lower().strip() for t in test_query.split() if t.strip()]
        for token in tokens:
            terms = {token}
            for syn in all_synonyms:
                p_word = syn.primary_word.lower().strip()
                s_list = [s.strip().lower() for s in syn.synonyms.split(',') if s.strip()]
                if token == p_word or token in s_list:
                    terms.add(p_word)
                    terms.update(s_list)
            expanded_terms.append({'token': token, 'terms': sorted(list(terms))})
            
    return render_template('admin/synonyms.html',
                           synonyms=all_synonyms,
                           test_query=test_query,
                           expanded_terms=expanded_terms)


@admin_bp.route('/synonyms/add', methods=['POST'])
@admin_required
def add_synonym():
    """
    Add new synonym mapping
    """
    primary_word = request.form.get('primary_word', '').strip().lower()
    synonyms_str = request.form.get('synonyms', '').strip().lower()
    
    if not primary_word or not synonyms_str:
        flash('Please enter primary word and synonyms.', 'danger')
        return redirect(url_for('admin.synonyms'))
        
    existing = SearchSynonym.query.filter_by(primary_word=primary_word).first()
    if existing:
        flash(f'Synonym for "{primary_word}" already exists. Edit existing entry.', 'warning')
        return redirect(url_for('admin.synonyms'))
        
    syn_obj = SearchSynonym(
        primary_word=primary_word,
        synonyms=synonyms_str,
        created_at=datetime.utcnow()
    )
    db.session.add(syn_obj)
    db.session.commit()
    
    flash(f'Synonym for "{primary_word}" added successfully!', 'success')
    return redirect(url_for('admin.synonyms'))


@admin_bp.route('/synonyms/<int:synonym_id>/edit', methods=['POST'])
@admin_required
def edit_synonym(synonym_id):
    """
    Edit synonym mapping
    """
    syn_obj = SearchSynonym.query.get_or_404(synonym_id)
    
    primary_word = request.form.get('primary_word', '').strip().lower()
    synonyms_str = request.form.get('synonyms', '').strip().lower()
    
    if not primary_word or not synonyms_str:
        flash('Please enter primary word and synonyms.', 'danger')
        return redirect(url_for('admin.synonyms'))
        
    syn_obj.primary_word = primary_word
    syn_obj.synonyms = synonyms_str
    db.session.commit()
    
    flash(f'Synonym "{primary_word}" updated!', 'success')
    return redirect(url_for('admin.synonyms'))


@admin_bp.route('/synonyms/<int:synonym_id>/delete', methods=['POST', 'GET'])
@admin_required
def delete_synonym(synonym_id):
    """
    Delete synonym mapping
    """
    syn_obj = SearchSynonym.query.get_or_404(synonym_id)
    word = syn_obj.primary_word
    
    db.session.delete(syn_obj)
    db.session.commit()
    
    flash(f'Synonym "{word}" deleted.', 'success')
    return redirect(url_for('admin.synonyms'))


# ──────────────────────────────────────────────
# SEARCH ANALYTICS DASHBOARD
# ──────────────────────────────────────────────
@admin_bp.route('/search-analytics')
@admin_required
def search_analytics():
    """
    Search analytics overview & zero-result queries
    """
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    twenty_four_hours_ago = datetime.utcnow() - timedelta(hours=24)
    
    # Summary stats
    total_searches = SearchQuery.query.count()
    unique_queries = db.session.query(SearchQuery.search_term).distinct().count()
    zero_results_count = SearchQuery.query.filter(SearchQuery.results_count == 0).count()
    zero_result_rate = round((zero_results_count / total_searches * 100), 1) if total_searches > 0 else 0
    avg_results = db.session.query(func.avg(SearchQuery.results_count)).scalar() or 0
    avg_results = round(float(avg_results), 1)
    
    # Top searches (last 30 days)
    top_searches = db.session.query(
        SearchQuery.search_term,
        func.count(SearchQuery.id).label('search_count'),
        func.avg(SearchQuery.results_count).label('avg_results')
    ).filter(
        SearchQuery.created_at >= thirty_days_ago
    ).group_by(SearchQuery.search_term).order_by(func.count(SearchQuery.id).desc()).limit(20).all()
    
    # Zero-result searches
    zero_result_searches = db.session.query(
        SearchQuery.search_term,
        func.count(SearchQuery.id).label('search_count'),
        func.max(SearchQuery.created_at).label('last_searched')
    ).filter(
        SearchQuery.results_count == 0
    ).group_by(SearchQuery.search_term).order_by(func.count(SearchQuery.id).desc()).limit(20).all()
    
    # Trending today (last 24 hours)
    trending_today = db.session.query(
        SearchQuery.search_term,
        func.count(SearchQuery.id).label('search_count')
    ).filter(
        SearchQuery.created_at >= twenty_four_hours_ago
    ).group_by(SearchQuery.search_term).order_by(func.count(SearchQuery.id).desc()).limit(10).all()
    
    # Daily search volume (last 30 days)
    daily_volume = []
    for i in range(29, -1, -1):
        day = datetime.utcnow().date() - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time())
        day_end = datetime.combine(day, datetime.max.time())
        
        count = SearchQuery.query.filter(
            SearchQuery.created_at >= day_start,
            SearchQuery.created_at <= day_end
        ).count()
        
        daily_volume.append({
            'date': day.strftime('%b %d'),
            'count': count
        })
        
    return render_template('admin/search_analytics.html',
                           total_searches=total_searches,
                           unique_queries=unique_queries,
                           zero_results_count=zero_results_count,
                           zero_result_rate=zero_result_rate,
                           avg_results=avg_results,
                           top_searches=top_searches,
                           zero_result_searches=zero_result_searches,
                           trending_today=trending_today,
                           daily_volume=daily_volume)


# ──────────────────────────────────────────────
# BULK MOVE PRODUCT CATEGORY
# ──────────────────────────────────────────────
@admin_bp.route('/products/bulk-move-category', methods=['POST'])
@admin_required
def bulk_move_category():
    """
    Bulk move selected products to a new category
    """
    product_ids_raw = request.form.get('product_ids', '')
    new_category_id = request.form.get('new_category_id', type=int)
    
    if not product_ids_raw or not new_category_id:
        flash('Please select products and a target category.', 'warning')
        return redirect(url_for('admin.products'))
        
    category_obj = Category.query.get_or_404(new_category_id)
    
    if isinstance(product_ids_raw, str):
        ids = [int(p.strip()) for p in product_ids_raw.split(',') if p.strip().isdigit()]
    else:
        ids = [int(i) for i in product_ids_raw if str(i).isdigit()]
        
    products = Product.query.filter(Product.id.in_(ids)).all()
    count = 0
    for p in products:
        p.category_id = category_obj.id
        p.updated_at = datetime.utcnow()
        count += 1
        
    db.session.commit()
    flash(f'Moved {count} product(s) to category "{category_obj.name}".', 'success')
    return redirect(url_for('admin.products'))


# ──────────────────────────────────────────────
# FRESHNESS MONITOR — PLATFORM DASHBOARD
# ──────────────────────────────────────────────
@admin_bp.route('/freshness')
@admin_required
def freshness_dashboard():
    """
    Platform-wide freshness monitor with rankings and alerts.
    Shows which shops keep products fresh and which don't.
    """
    # Time period filter (days)
    period = request.args.get('period', '7')
    try:
        days = int(period)
    except Exception:
        days = 7

    # Live search
    search = request.args.get('search', '').strip()
    filter_status = request.args.get('status', 'all').strip()  # all, fresh, stale, inactive

    # Date threshold (for "verified in last X days")
    threshold_date = datetime.utcnow() - timedelta(days=days)

    # ───────────────────────────────
    # PLATFORM-WIDE STATS
    # ───────────────────────────────
    all_products = Product.query.all()
    total_products = len(all_products)

    # Count by freshness status (across entire platform)
    total_fresh = 0
    total_recent = 0
    total_old = 0
    total_stale = 0
    total_days_sum = 0

    for p in all_products:
        f = p.freshness
        total_days_sum += f['days']
        if f['status'] == 'fresh':
            total_fresh += 1
        elif f['status'] == 'recent':
            total_recent += 1
        elif f['status'] == 'old':
            total_old += 1
        else:
            total_stale += 1

    fresh_percent = round((total_fresh / total_products * 100), 1) if total_products > 0 else 0
    stale_percent = round((total_stale / total_products * 100), 1) if total_products > 0 else 0
    avg_days = round(total_days_sum / total_products, 1) if total_products > 0 else 0

    # ───────────────────────────────
    # SHOP-BY-SHOP RANKING
    # ───────────────────────────────
    shops_query = Shop.query.filter(Shop.is_approved == True)

    # Live search filter
    if search:
        shops_query = shops_query.filter(
            or_(
                Shop.shop_name.ilike(f'%{search}%'),
                Shop.city.ilike(f'%{search}%')
            )
        )

    all_shops = shops_query.all()

    # Build shop ranking data
    shops_with_stats = []
    for shop in all_shops:
        stats = shop.freshness_stats

        # Skip shops with 0 products
        if stats['total'] == 0:
            continue

        # Get shop owner (User)
        owner = shop.owner

        # Last activity from shop
        last_active = shop.last_verified_activity

        shops_with_stats.append({
            'shop': shop,
            'owner': owner,
            'total': stats['total'],
            'fresh': stats['fresh'],
            'recent': stats['recent'],
            'old': stats['old'],
            'stale': stats['stale'],
            'fresh_percent': stats['fresh_percent'],
            'needs_verification': stats['needs_verification'],
            'avg_days': stats['avg_days'],
            'last_active': last_active,
        })

    # Sort by fresh_percent descending (best first)
    shops_with_stats.sort(key=lambda x: x['fresh_percent'], reverse=True)

    # Add rank number
    for idx, item in enumerate(shops_with_stats, start=1):
        item['rank'] = idx

    # ───────────────────────────────
    # FILTER: Apply status filter to shops list
    # ───────────────────────────────
    if filter_status == 'fresh':
        # Shops with 80%+ fresh
        shops_with_stats = [s for s in shops_with_stats if s['fresh_percent'] >= 80]
    elif filter_status == 'stale':
        # Shops with <50% fresh
        shops_with_stats = [s for s in shops_with_stats if s['fresh_percent'] < 50]
    elif filter_status == 'inactive':
        # Shops that haven't verified anything in >3 days
        inactive_threshold = datetime.utcnow() - timedelta(days=3)
        shops_with_stats = [
            s for s in shops_with_stats
            if s['last_active'] is None or s['last_active'] < inactive_threshold
        ]

    # ───────────────────────────────
    # ALERTS SECTION
    # ───────────────────────────────
    # Alert 1: Shops with <50% fresh (need attention)
    low_freshness_shops = [s for s in shops_with_stats if s['fresh_percent'] < 50]

    # Alert 2: Inactive shops (>7 days no verification)
    inactive_threshold = datetime.utcnow() - timedelta(days=7)
    inactive_shops = []
    for s in shops_with_stats:
        if s['last_active'] is None or s['last_active'] < inactive_threshold:
            inactive_shops.append(s)

    # Alert 3: Top performers (95%+ fresh)
    top_performers = [s for s in shops_with_stats if s['fresh_percent'] >= 95][:5]

    # ───────────────────────────────
    # FRESHNESS TREND (last N days)
    # ───────────────────────────────
    trend_data = []
    for i in range(days - 1, -1, -1):
        day = datetime.utcnow().date() - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time())
        day_end = datetime.combine(day, datetime.max.time())

        # Products verified on this day
        count = Product.query.filter(
            Product.last_verified_at >= day_start,
            Product.last_verified_at <= day_end
        ).count()

        trend_data.append({
            'date': day.strftime('%d %b'),
            'count': count
        })

    return render_template('admin/freshness/dashboard.html',
                           # Platform stats
                           total_products=total_products,
                           total_fresh=total_fresh,
                           total_recent=total_recent,
                           total_old=total_old,
                           total_stale=total_stale,
                           fresh_percent=fresh_percent,
                           stale_percent=stale_percent,
                           avg_days=avg_days,
                           # Shop ranking
                           shops_with_stats=shops_with_stats,
                           # Alerts
                           low_freshness_shops=low_freshness_shops,
                           inactive_shops=inactive_shops,
                           top_performers=top_performers,
                           # Trend
                           trend_data=trend_data,
                           # Filters
                           period=days,
                           search=search,
                           filter_status=filter_status)


# ──────────────────────────────────────────────
# FRESHNESS MONITOR — SHOP DETAIL DRILL-DOWN
# ──────────────────────────────────────────────
@admin_bp.route('/freshness/shop/<int:shop_id>')
@admin_required
def freshness_shop_detail(shop_id):
    """
    Detailed freshness view for a single shop.
    Shows all products, verification timeline, and contact info.
    """
    shop = Shop.query.get_or_404(shop_id)
    owner = shop.owner

    # Get all products of this shop
    products = Product.query.filter_by(shop_id=shop.id).order_by(
        Product.last_verified_at.asc()
    ).all()

    # Compute freshness stats
    stats = shop.freshness_stats

    # Products needing verification
    needs_verification = [p for p in products if p.freshness['needs_verification']]

    # Stale products only
    stale_products = [p for p in products if p.freshness['is_stale']]

    # Verification timeline (last 30 days - how many products verified each day)
    timeline = []
    for i in range(29, -1, -1):
        day = datetime.utcnow().date() - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time())
        day_end = datetime.combine(day, datetime.max.time())

        count = Product.query.filter(
            Product.shop_id == shop.id,
            Product.last_verified_at >= day_start,
            Product.last_verified_at <= day_end
        ).count()

        timeline.append({
            'date': day.strftime('%d %b'),
            'count': count
        })

    # Platform average for comparison
    all_products = Product.query.all()
    platform_fresh = 0
    platform_total = len(all_products)
    for p in all_products:
        if p.freshness['status'] == 'fresh':
            platform_fresh += 1
    platform_avg_fresh_pct = round((platform_fresh / platform_total * 100), 1) if platform_total > 0 else 0

    return render_template('admin/freshness/shop_detail.html',
                           shop=shop,
                           owner=owner,
                           products=products,
                           stats=stats,
                           needs_verification=needs_verification,
                           stale_products=stale_products,
                           timeline=timeline,
                           platform_avg_fresh_pct=platform_avg_fresh_pct)


# ════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════
# EMAIL MANAGEMENT PANEL
# ════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════

# ──────────────────────────────────────────────
# EMAIL MANAGEMENT — MAIN DASHBOARD
# ──────────────────────────────────────────────
@admin_bp.route('/email-management')
@admin_required
def email_management():
    """
    Email Management Dashboard
    Shows all users (customers + shopkeepers), their verification status,
    auth provider, and lets admin take bulk actions.
    """
    # Filters
    role_filter = request.args.get('role', 'all').strip()          # all / customer / shopkeeper
    verify_filter = request.args.get('verified', 'all').strip()    # all / yes / no
    auth_filter = request.args.get('auth', 'all').strip()          # all / email / google / both
    search = request.args.get('search', '').strip()

    # ─────────────────────────────────
    # BUILD USER LIST
    # ─────────────────────────────────
    all_users = []

    # Customers
    if role_filter in ('all', 'customer'):
        customers = Customer.query.all()
        for c in customers:
            all_users.append({
                'id': c.id,
                'user_type': 'customer',
                'name': c.name,
                'email': c.email or '',
                'phone': c.phone or '',
                'is_verified': bool(c.is_verified),
                'auth_provider': c.auth_provider or 'email',
                'google_id': c.google_id,
                'is_active': c.is_active,
                'created_at': c.created_at,
                'last_login': c.last_login,
                'user_obj': c,
            })

    # Shopkeepers
    if role_filter in ('all', 'shopkeeper'):
        users = User.query.all()
        for u in users:
            all_users.append({
                'id': u.id,
                'user_type': 'shopkeeper',
                'name': u.username,
                'email': u.email or '',
                'phone': u.phone or '',
                'is_verified': bool(u.is_verified),
                'auth_provider': u.auth_provider or 'email',
                'google_id': u.google_id,
                'is_active': u.is_active,
                'created_at': u.created_at,
                'last_login': u.last_login,
                'user_obj': u,
            })

    # Apply verification filter
    if verify_filter == 'yes':
        all_users = [u for u in all_users if u['is_verified']]
    elif verify_filter == 'no':
        all_users = [u for u in all_users if not u['is_verified']]

    # Apply auth provider filter
    if auth_filter != 'all':
        all_users = [u for u in all_users if u['auth_provider'] == auth_filter]

    # Apply search
    if search:
        search_lower = search.lower()
        all_users = [
            u for u in all_users
            if (search_lower in u['name'].lower()
                or search_lower in u['email'].lower()
                or search_lower in u['phone'].lower())
        ]

    # Sort: unverified first, then newest
    all_users.sort(key=lambda u: (u['is_verified'], -(u['created_at'].timestamp() if u['created_at'] else 0)))

    # ─────────────────────────────────
    # STATS (across all users, not filtered)
    # ─────────────────────────────────
    total_customers = Customer.query.count()
    total_shopkeepers = User.query.count()
    total_users = total_customers + total_shopkeepers

    verified_customers = Customer.query.filter_by(is_verified=True).count()
    verified_shopkeepers = User.query.filter_by(is_verified=True).count()
    total_verified = verified_customers + verified_shopkeepers
    total_unverified = total_users - total_verified

    google_customers = Customer.query.filter_by(auth_provider='google').count()
    google_shopkeepers = User.query.filter_by(auth_provider='google').count()
    both_customers = Customer.query.filter_by(auth_provider='both').count()
    both_shopkeepers = User.query.filter_by(auth_provider='both').count()

    total_google = google_customers + google_shopkeepers
    total_both = both_customers + both_shopkeepers
    total_email_only = total_users - total_google - total_both

    verified_percent = round((total_verified / total_users * 100), 1) if total_users > 0 else 0
    unverified_percent = round((total_unverified / total_users * 100), 1) if total_users > 0 else 0
    google_percent = round(((total_google + total_both) / total_users * 100), 1) if total_users > 0 else 0

    # ─────────────────────────────────
    # SIGNUP TREND (last 14 days)
    # ─────────────────────────────────
    signup_trend = []
    for i in range(13, -1, -1):
        day = datetime.utcnow().date() - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time())
        day_end = datetime.combine(day, datetime.max.time())

        c_count = Customer.query.filter(
            Customer.created_at >= day_start,
            Customer.created_at <= day_end
        ).count()

        s_count = User.query.filter(
            User.created_at >= day_start,
            User.created_at <= day_end
        ).count()

        signup_trend.append({
            'date': day.strftime('%d %b'),
            'customers': c_count,
            'shopkeepers': s_count,
            'total': c_count + s_count
        })

    # ─────────────────────────────────
    # RECENT EMAIL LOGS
    # ─────────────────────────────────
    from models import EmailLog
    recent_logs = EmailLog.query.order_by(EmailLog.sent_at.desc()).limit(20).all()

    return render_template('admin/email/management.html',
                           # Filter values
                           role_filter=role_filter,
                           verify_filter=verify_filter,
                           auth_filter=auth_filter,
                           search=search,
                           # User list
                           all_users=all_users,
                           total_filtered=len(all_users),
                           # Stats
                           total_customers=total_customers,
                           total_shopkeepers=total_shopkeepers,
                           total_users=total_users,
                           total_verified=total_verified,
                           total_unverified=total_unverified,
                           verified_percent=verified_percent,
                           unverified_percent=unverified_percent,
                           google_percent=google_percent,
                           total_google=total_google,
                           total_both=total_both,
                           total_email_only=total_email_only,
                           # Charts
                           signup_trend=signup_trend,
                           # Logs
                           recent_logs=recent_logs)


# ──────────────────────────────────────────────
# EMAIL MANAGEMENT — STATS API (for live refresh)
# ──────────────────────────────────────────────
@admin_bp.route('/email-management/api/stats')
@admin_required
def email_stats_api():
    """
    Returns current stats as JSON — used by the dashboard to auto-refresh.
    """
    total_customers = Customer.query.count()
    total_shopkeepers = User.query.count()
    total_users = total_customers + total_shopkeepers

    verified_customers = Customer.query.filter_by(is_verified=True).count()
    verified_shopkeepers = User.query.filter_by(is_verified=True).count()
    total_verified = verified_customers + verified_shopkeepers

    return jsonify({
        'total_users': total_users,
        'total_customers': total_customers,
        'total_shopkeepers': total_shopkeepers,
        'total_verified': total_verified,
        'total_unverified': total_users - total_verified,
        'verified_percent': round((total_verified / total_users * 100), 1) if total_users else 0,
    })


# ──────────────────────────────────────────────
# EMAIL MANAGEMENT — LIVE SEARCH API (JSON)
# ──────────────────────────────────────────────
@admin_bp.route('/email-management/api/users')
@admin_required
def email_users_api():
    """
    Live search — returns users matching ?q= as JSON.
    Used by the dashboard's live-search box (debounced).
    """
    q = request.args.get('q', '').strip().lower()

    if not q or len(q) < 2:
        return jsonify({'users': [], 'total': 0})

    results = []

    # Search customers
    customers = Customer.query.filter(
        or_(
            Customer.name.ilike(f'%{q}%'),
            Customer.email.ilike(f'%{q}%'),
            Customer.phone.ilike(f'%{q}%')
        )
    ).limit(20).all()

    for c in customers:
        results.append({
            'id': c.id,
            'user_type': 'customer',
            'name': c.name,
            'email': c.email or '',
            'phone': c.phone or '',
            'is_verified': bool(c.is_verified),
            'auth_provider': c.auth_provider or 'email',
            'created_at': c.created_at.strftime('%d %b %Y') if c.created_at else '',
        })

    # Search shopkeepers
    users = User.query.filter(
        or_(
            User.username.ilike(f'%{q}%'),
            User.email.ilike(f'%{q}%'),
            User.phone.ilike(f'%{q}%')
        )
    ).limit(20).all()

    for u in users:
        results.append({
            'id': u.id,
            'user_type': 'shopkeeper',
            'name': u.username,
            'email': u.email or '',
            'phone': u.phone or '',
            'is_verified': bool(u.is_verified),
            'auth_provider': u.auth_provider or 'email',
            'created_at': u.created_at.strftime('%d %b %Y') if u.created_at else '',
        })

    return jsonify({
        'users': results,
        'total': len(results)
    })


# ──────────────────────────────────────────────
# EMAIL MANAGEMENT — BULK SEND VERIFICATION
# ──────────────────────────────────────────────
@admin_bp.route('/email-management/send-verification', methods=['POST'])
@admin_required
def email_send_verification():
    """
    Bulk-send verification emails to selected unverified users.
    Accepts form: user_ids[] (JSON string like "customer_5,shopkeeper_3")
    """
    from services.email_service import send_verification_email
    from auth import generate_verification_token

    user_refs = request.form.getlist('user_refs')
    if not user_refs and request.is_json:
        data = request.get_json() or {}
        user_refs = data.get('user_refs', [])

    if not user_refs:
        flash('No users selected.', 'warning')
        return redirect(url_for('admin.email_management'))

    sent_count = 0
    failed_count = 0

    for ref in user_refs:
        try:
            user_type, user_id_str = ref.split('_', 1)
            user_id = int(user_id_str)

            target = None
            if user_type == 'customer':
                target = Customer.query.get(user_id)
            elif user_type == 'shopkeeper':
                target = User.query.get(user_id)

            if not target or not target.email:
                failed_count += 1
                continue

            if target.is_verified:
                continue  # Skip already-verified

            token = generate_verification_token(target, user_type)
            verify_url = url_for('auth.verify_email', token=token, _external=True)

            ok = send_verification_email(target, user_type, verify_url)
            if ok:
                target.verification_sent_at = datetime.utcnow()
                sent_count += 1
            else:
                failed_count += 1

        except Exception as e:
            failed_count += 1
            print(f'[admin bulk send] failed for {ref}: {e}')

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()

    if sent_count and not failed_count:
        flash(f'✅ Sent {sent_count} verification email(s).', 'success')
    elif sent_count and failed_count:
        flash(f'Sent {sent_count}, failed {failed_count}.', 'warning')
    else:
        flash(f'Failed to send {failed_count} email(s).', 'danger')

    return redirect(url_for('admin.email_management'))


# ──────────────────────────────────────────────
# EMAIL MANAGEMENT — FORCE VERIFY SINGLE USER
# ──────────────────────────────────────────────
@admin_bp.route('/email-management/force-verify/<user_type>/<int:user_id>', methods=['POST'])
@admin_required
def email_force_verify(user_type, user_id):
    """
    Manually mark a user as verified (admin override).
    """
    target = None
    if user_type == 'customer':
        target = Customer.query.get_or_404(user_id)
    elif user_type == 'shopkeeper':
        target = User.query.get_or_404(user_id)
    else:
        flash('Invalid user type.', 'danger')
        return redirect(url_for('admin.email_management'))

    if target.is_verified:
        flash('User is already verified.', 'info')
        return redirect(request.referrer or url_for('admin.email_management'))

    target.is_verified = True
    target.verification_sent_at = None
    db.session.commit()

    display_name = target.name if user_type == 'customer' else target.username
    flash(f'✅ Manually verified "{display_name}".', 'success')
    return redirect(request.referrer or url_for('admin.email_management'))


# ──────────────────────────────────────────────
# EMAIL MANAGEMENT — EXPORT CSV
# ──────────────────────────────────────────────
@admin_bp.route('/email-management/export')
@admin_required
def email_export():
    """
    Export all users (with verification + auth info) to CSV.
    """
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        'User Type', 'ID', 'Name', 'Email', 'Phone',
        'Verified', 'Auth Provider', 'Google Linked',
        'Active', 'Registered', 'Last Login'
    ])

    # Customers
    for c in Customer.query.all():
        writer.writerow([
            'Customer', c.id, c.name, c.email or '', c.phone or '',
            'Yes' if c.is_verified else 'No',
            c.auth_provider or 'email',
            'Yes' if c.google_id else 'No',
            'Yes' if c.is_active else 'No',
            c.created_at.strftime('%Y-%m-%d') if c.created_at else '',
            c.last_login.strftime('%Y-%m-%d %H:%M') if c.last_login else 'Never'
        ])

    # Shopkeepers
    for u in User.query.all():
        writer.writerow([
            'Shopkeeper', u.id, u.username, u.email or '', u.phone or '',
            'Yes' if u.is_verified else 'No',
            u.auth_provider or 'email',
            'Yes' if u.google_id else 'No',
            'Yes' if u.is_active else 'No',
            u.created_at.strftime('%Y-%m-%d') if u.created_at else '',
            u.last_login.strftime('%Y-%m-%d %H:%M') if u.last_login else 'Never'
        ])

    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=users_verification.csv'}
    )


# ──────────────────────────────────────────────
# EMAIL MANAGEMENT — USER DETAIL (drill-down)
# ──────────────────────────────────────────────
@admin_bp.route('/email-management/user/<user_type>/<int:user_id>')
@admin_required
def email_user_detail(user_type, user_id):
    """
    Detailed view for a single user — verification status, email log, actions.
    """
    from models import EmailLog

    target = None
    if user_type == 'customer':
        target = Customer.query.get_or_404(user_id)
    elif user_type == 'shopkeeper':
        target = User.query.get_or_404(user_id)
    else:
        flash('Invalid user type.', 'danger')
        return redirect(url_for('admin.email_management'))

    # Get all email logs for this user
    logs = []
    if target.email:
        logs = EmailLog.query.filter_by(
            email=target.email
        ).order_by(EmailLog.sent_at.desc()).all()

    # Get related activity
    related_shops = []
    related_orders = []
    if user_type == 'shopkeeper':
        related_shops = Shop.query.filter_by(user_id=target.id).all()
    else:
        related_orders = Order.query.filter_by(
            customer_id=target.id
        ).order_by(Order.created_at.desc()).limit(10).all()

    return render_template('admin/email/user_detail.html',
                           target=target,
                           user_type=user_type,
                           logs=logs,
                           related_shops=related_shops,
                           related_orders=related_orders)


# ════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════
# PAYMENT MANAGEMENT PANEL
# ════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════

# ──────────────────────────────────────────────
# PAYMENT MANAGEMENT — MAIN DASHBOARD
# ──────────────────────────────────────────────
@admin_bp.route('/payment/management')
@admin_required
def payment_management():
    """
    Full payment analytics dashboard.
    Shows revenue, churn, unique buyers, plan distribution, live search, filters.
    """
    # Filters
    period = request.args.get('period', '30').strip()          # 7 / 30 / 90 / 365 / all
    status_filter = request.args.get('status', 'all').strip()  # all / success / pending / failed
    plan_filter = request.args.get('plan', 'all').strip()      # all / starter / business / pro / enterprise
    method_filter = request.args.get('method', 'all').strip()  # all / upi / card / netbanking / etc
    search = request.args.get('search', '').strip().lower()

    now = datetime.utcnow()

    # ─────────────────────────────────
    # PERIOD BOUNDARY
    # ─────────────────────────────────
    if period == 'all':
        start_date = None
        days = 3650
    else:
        try:
            days = int(period)
        except ValueError:
            days = 30
        start_date = now - timedelta(days=days)

    # ─────────────────────────────────
    # BASE QUERY
    # ─────────────────────────────────
    subs_query = Subscription.query
    if start_date:
        subs_query = subs_query.filter(Subscription.created_at >= start_date)

    all_subs = subs_query.order_by(Subscription.created_at.desc()).all()

    # Apply status / plan / method / search filters
    filtered_subs = []
    for sub in all_subs:
        if status_filter != 'all' and sub.payment_status != status_filter:
            continue
        if plan_filter != 'all' and sub.plan != plan_filter:
            continue
        if method_filter != 'all':
            m = (sub.payment_method or '').lower()
            if method_filter.lower() not in m:
                continue

        if search:
            shop = Shop.query.get(sub.shop_id)
            haystack = ' '.join([
                sub.plan or '',
                sub.payment_status or '',
                sub.payment_method or '',
                sub.cashfree_order_id or '',
                sub.cashfree_payment_id or '',
                str(sub.amount),
                shop.shop_name if shop else '',
            ]).lower()
            if search not in haystack:
                continue

        filtered_subs.append(sub)

    # ─────────────────────────────────
    # STATS
    # ─────────────────────────────────
    total_revenue = 0
    success_count = 0
    failed_count = 0
    pending_count = 0
    unique_paying_shops = set()

    for sub in filtered_subs:
        if sub.payment_status == 'success':
            total_revenue += sub.amount or 0
            success_count += 1
            unique_paying_shops.add(sub.shop_id)
        elif sub.payment_status == 'failed':
            failed_count += 1
        elif sub.payment_status == 'pending':
            pending_count += 1

    total_txns = len(filtered_subs)
    avg_payment_value = round(total_revenue / success_count, 0) if success_count > 0 else 0
    success_rate = round((success_count / total_txns * 100), 1) if total_txns > 0 else 0

    # ─────────────────────────────────
    # REVENUE TREND (grouped per day or month)
    # ─────────────────────────────────
    trend_data = []
    if period == '7' or period == '30':
        # Daily
        for i in range(days - 1, -1, -1):
            day = now.date() - timedelta(days=i)
            day_start = datetime.combine(day, datetime.min.time())
            day_end = datetime.combine(day, datetime.max.time())
            day_subs = [s for s in filtered_subs if s.payment_status == 'success' and day_start <= s.created_at <= day_end]
            trend_data.append({
                'date': day.strftime('%d %b'),
                'revenue': sum(s.amount or 0 for s in day_subs),
            })
    else:
        # Monthly (last 12)
        for i in range(11, -1, -1):
            month_start = (now.replace(day=1) - timedelta(days=i * 30)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            if month_start.month == 12:
                month_end = month_start.replace(year=month_start.year + 1, month=1)
            else:
                month_end = month_start.replace(month=month_start.month + 1)
            m_subs = [s for s in filtered_subs if s.payment_status == 'success' and month_start <= s.created_at < month_end]
            trend_data.append({
                'date': month_start.strftime('%b %Y'),
                'revenue': sum(s.amount or 0 for s in m_subs),
            })

    # ─────────────────────────────────
    # PLAN DISTRIBUTION
    # ─────────────────────────────────
    plan_distribution = {}
    for sub in filtered_subs:
        if sub.payment_status == 'success':
            plan_distribution[sub.plan] = plan_distribution.get(sub.plan, 0) + 1

    # ─────────────────────────────────
    # METHOD DISTRIBUTION
    # ─────────────────────────────────
    method_distribution = {}
    for sub in filtered_subs:
        if sub.payment_status == 'success':
            m = (sub.payment_method or 'other').lower()
            method_distribution[m] = method_distribution.get(m, 0) + 1

    # ─────────────────────────────────
    # TOP PAYING SHOPS
    # ─────────────────────────────────
    shop_stats = {}
    for sub in filtered_subs:
        if sub.payment_status == 'success':
            sid = sub.shop_id
            if sid not in shop_stats:
                shop_stats[sid] = {'total': 0, 'count': 0, 'last': None}
            shop_stats[sid]['total'] += sub.amount or 0
            shop_stats[sid]['count'] += 1
            if not shop_stats[sid]['last'] or sub.created_at > shop_stats[sid]['last']:
                shop_stats[sid]['last'] = sub.created_at

    top_shops = []
    for sid, stats in sorted(shop_stats.items(), key=lambda x: -x[1]['total'])[:10]:
        shop = Shop.query.get(sid)
        if shop:
            top_shops.append({
                'shop': shop,
                'total': stats['total'],
                'count': stats['count'],
                'last': stats['last'],
            })

    # ─────────────────────────────────
    # CHURN ANALYTICS
    # ─────────────────────────────────
    # Shops that paid last calendar month but NOT this month
    this_month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if this_month_start.month == 1:
        last_month_start = this_month_start.replace(year=this_month_start.year - 1, month=12)
    else:
        last_month_start = this_month_start.replace(month=this_month_start.month - 1)
    last_month_end = this_month_start

    paid_last_month = set()
    paid_this_month = set()

    for sub in Subscription.query.filter(Subscription.payment_status == 'success').all():
        if last_month_start <= sub.created_at < last_month_end:
            paid_last_month.add(sub.shop_id)
        if sub.created_at >= this_month_start:
            paid_this_month.add(sub.shop_id)

    churned_shop_ids = paid_last_month - paid_this_month
    churned_shops = []
    for sid in churned_shop_ids:
        shop = Shop.query.get(sid)
        if shop:
            churned_shops.append(shop)

    # Loyal shops (paid 3+ times)
    loyal_shops = []
    for sid, stats in shop_stats.items():
        if stats['count'] >= 3:
            shop = Shop.query.get(sid)
            if shop:
                loyal_shops.append({
                    'shop': shop,
                    'count': stats['count'],
                    'total': stats['total'],
                })
    loyal_shops.sort(key=lambda x: -x['count'])

    # ─────────────────────────────────
    # ALL PAYMENTS TABLE (paginated in-memory, capped)
    # ─────────────────────────────────
    recent_payments = []
    for sub in filtered_subs[:100]:  # cap at 100 for performance
        shop = Shop.query.get(sub.shop_id)
        recent_payments.append({
            'sub': sub,
            'shop': shop,
        })

    return render_template('admin/payment/management.html',
                           # Filters
                           period=period,
                           status_filter=status_filter,
                           plan_filter=plan_filter,
                           method_filter=method_filter,
                           search=search,
                           # Stats
                           total_revenue=total_revenue,
                           success_count=success_count,
                           failed_count=failed_count,
                           pending_count=pending_count,
                           total_txns=total_txns,
                           unique_buyers=len(unique_paying_shops),
                           avg_payment_value=avg_payment_value,
                           success_rate=success_rate,
                           # Charts
                           trend_data=trend_data,
                           plan_distribution=plan_distribution,
                           method_distribution=method_distribution,
                           # Rankings
                           top_shops=top_shops,
                           # Churn
                           churned_shops=churned_shops,
                           loyal_shops=loyal_shops[:10],
                           # Payments table
                           recent_payments=recent_payments)


# ──────────────────────────────────────────────
# PAYMENT MANAGEMENT — STATS API
# ──────────────────────────────────────────────
@admin_bp.route('/payment/api/stats')
@admin_required
def payment_stats_api():
    """
    Returns current payment stats as JSON.
    """
    now = datetime.utcnow()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    total_revenue = db.session.query(func.sum(Subscription.amount)).filter(
        Subscription.payment_status == 'success'
    ).scalar() or 0

    monthly_revenue = db.session.query(func.sum(Subscription.amount)).filter(
        Subscription.payment_status == 'success',
        Subscription.created_at >= month_start
    ).scalar() or 0

    total_payments = Subscription.query.filter_by(payment_status='success').count()

    return jsonify({
        'total_revenue': float(total_revenue),
        'monthly_revenue': float(monthly_revenue),
        'total_payments': total_payments,
    })


# ──────────────────────────────────────────────
# PAYMENT MANAGEMENT — LIVE SEARCH API
# ──────────────────────────────────────────────
@admin_bp.route('/payment/api/search')
@admin_required
def payment_search_api():
    """
    Live search across subscriptions. Returns JSON.
    Query: ?q=<search>
    """
    q = request.args.get('q', '').strip().lower()
    if not q or len(q) < 2:
        return jsonify({'results': [], 'total': 0})

    # Get all subs and filter in Python (dataset is small)
    all_subs = Subscription.query.order_by(Subscription.created_at.desc()).limit(500).all()

    results = []
    for sub in all_subs:
        shop = Shop.query.get(sub.shop_id)
        haystack = ' '.join([
            sub.plan or '',
            sub.payment_status or '',
            sub.payment_method or '',
            sub.cashfree_order_id or '',
            sub.cashfree_payment_id or '',
            str(sub.amount),
            shop.shop_name if shop else '',
        ]).lower()

        if q in haystack:
            results.append({
                'sub_id': sub.id,
                'shop_id': sub.shop_id,
                'shop_name': shop.shop_name if shop else 'N/A',
                'plan': sub.plan,
                'amount': sub.amount,
                'status': sub.payment_status,
                'method': sub.payment_method or '—',
                'order_id': sub.cashfree_order_id or '',
                'created_at': sub.created_at.strftime('%d %b %Y') if sub.created_at else '',
            })

        if len(results) >= 25:
            break

    return jsonify({
        'results': results,
        'total': len(results),
    })


# ──────────────────────────────────────────────
# PAYMENT MANAGEMENT — SHOP DRILL-DOWN
# ──────────────────────────────────────────────
@admin_bp.route('/payment/shop/<int:shop_id>')
@admin_required
def payment_shop_detail(shop_id):
    """
    Detailed payment view for a single shop.
    Shows all transactions + lifetime value + payment streak.
    """
    shop = Shop.query.get_or_404(shop_id)
    owner = shop.owner

    # All subscriptions for this shop
    subscriptions = Subscription.query.filter_by(
        shop_id=shop.id
    ).order_by(Subscription.created_at.desc()).all()

    # Compute LTV (Lifetime Value)
    lifetime_value = sum(
        s.amount or 0 for s in subscriptions if s.payment_status == 'success'
    )

    # Payment streak: consecutive months with at least one success
    success_months = set()
    for s in subscriptions:
        if s.payment_status == 'success' and s.created_at:
            success_months.add((s.created_at.year, s.created_at.month))

    # Count current streak walking backwards from this month
    now = datetime.utcnow()
    streak = 0
    y, m = now.year, now.month
    for _ in range(24):  # check last 24 months max
        if (y, m) in success_months:
            streak += 1
            # go back one month
            if m == 1:
                m = 12
                y -= 1
            else:
                m -= 1
        else:
            break

    # Success / failed count
    success_count = sum(1 for s in subscriptions if s.payment_status == 'success')
    failed_count = sum(1 for s in subscriptions if s.payment_status == 'failed')

    # Last payment
    last_payment = subscriptions[0] if subscriptions else None

    # Next renewal date (from shop)
    next_renewal = shop.subscription_end

    return render_template('admin/payment/shop_detail.html',
                           shop=shop,
                           owner=owner,
                           subscriptions=subscriptions,
                           lifetime_value=lifetime_value,
                           streak=streak,
                           success_count=success_count,
                           failed_count=failed_count,
                           last_payment=last_payment,
                           next_renewal=next_renewal)