from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from sqlalchemy import or_, and_, func

# Import from app.py
from models import db

# Import models
from models import Customer, User, Shop, Category, Product, Order, OrderItem, Review, Favorite, Subscription

# Import decorators from auth.py
from auth import customer_required, verified_required

# Create blueprint
customer_bp = Blueprint('customer', __name__, url_prefix='/user')

# ──────────────────────────────────────────────
# CUSTOMER DASHBOARD
# ──────────────────────────────────────────────
@customer_bp.route('/dashboard')
@customer_required
def dashboard():
    customer = current_user
    
    # Featured products
    featured_products = Product.query.filter_by(
        is_approved=True,
        is_active=True,
        is_featured=True
    ).order_by(Product.views.desc()).limit(8).all()
    
    # New arrivals (last 7 days)
    week_ago = datetime.utcnow() - timedelta(days=7)
    new_products = Product.query.filter(
        Product.is_approved == True,
        Product.is_active == True,
        Product.created_at >= week_ago
    ).order_by(Product.created_at.desc()).limit(8).all()
    
    # Discounted products
    discounted_products = Product.query.filter(
        Product.is_approved == True,
        Product.is_active == True,
        Product.discount_price.isnot(None),
        Product.discount_price < Product.price
    ).order_by(Product.views.desc()).limit(8).all()
    
    # Popular shops
    popular_shops = Shop.query.filter_by(
        is_approved=True,
        is_active=True
    ).order_by(Shop.total_views.desc()).limit(6).all()
    
    # Categories
    categories = Category.query.filter_by(is_active=True).all()
    
    # Recent orders (for sidebar)
    recent_orders = Order.query.filter_by(
        customer_id=customer.id
    ).order_by(Order.created_at.desc()).limit(3).all()
    
    return render_template('user/dashboard.html',
                           customer=customer,
                           featured_products=featured_products,
                           new_products=new_products,
                           discounted_products=discounted_products,
                           popular_shops=popular_shops,
                           categories=categories,
                           recent_orders=recent_orders)


# ──────────────────────────────────────────────
# ADD TO CART
# ──────────────────────────────────────────────
@customer_bp.route('/cart/add/<int:product_id>', methods=['POST'])
@customer_required
def add_to_cart(product_id):
    """
    Add product to cart
    """
    product = Product.query.get_or_404(product_id)
    
    # Check if product is available
    if not product.is_active or not product.is_approved:
        flash('This product is not available.', 'danger')
        return redirect(request.referrer or url_for('public.index'))
    
    if product.stock_status == 'out_of_stock':
        flash('This product is out of stock.', 'danger')
        return redirect(request.referrer or url_for('public.index'))
    
    # Get quantity
    quantity = int(request.form.get('quantity', 1))
    
    if quantity < 1:
        quantity = 1
    
    # Get cart from session
    cart = session.get('cart', {}) or {} or {}
    
    # Cart structure: {product_id: {'quantity': int, 'shop_id': int}}
    product_id_str = str(product_id)
    
    # Check if product already in cart
    if product_id_str in cart:
        cart[product_id_str]['quantity'] += quantity
    else:
        cart[product_id_str] = {
            'quantity': quantity,
            'shop_id': product.shop_id
        }
    
    # Save cart to session
    session['cart'] = cart
    
    # Get cart count
    cart_count = sum(item['quantity'] for item in cart.values())
    
    flash(f'{product.name} added to cart!', 'success')
    
    # If AJAX request, return JSON
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({
            'success': True,
            'cart_count': cart_count,
            'message': f'{product.name} added to cart!'
        })
    
    return redirect(request.referrer or url_for('public.index'))


# ──────────────────────────────────────────────
# VIEW CART
# ──────────────────────────────────────────────
@customer_bp.route('/cart')
@customer_required
def view_cart():
    """
    View shopping cart
    """
    # Get cart from session
    cart = session.get('cart', {}) or {} or {}
    
    # Group cart items by shop
    cart_items = []
    shops_in_cart = {}
    total_amount = 0
    
    for product_id_str, item_data in cart.items():
        product_id = int(product_id_str)
        product = Product.query.get(product_id)
        
        if product and product.is_active and product.is_approved:
            quantity = item_data['quantity']
            price = product.current_price
            subtotal = price * quantity
            
            # Get shop
            shop = Shop.query.get(item_data['shop_id'])
            
            cart_items.append({
                'product': product,
                'shop': shop,
                'quantity': quantity,
                'price': price,
                'subtotal': subtotal
            })
            
            # Group by shop
            if item_data['shop_id'] not in shops_in_cart:
                shops_in_cart[item_data['shop_id']] = {
                    'shop': shop,
                    'items': [],
                    'total': 0
                }
            
            shops_in_cart[item_data['shop_id']]['items'].append({
                'product': product,
                'quantity': quantity,
                'price': price,
                'subtotal': subtotal
            })
            shops_in_cart[item_data['shop_id']]['total'] += subtotal
            
            total_amount += subtotal
    
    return render_template('user/cart.html',
                           cart_items=cart_items,
                           shops_in_cart=shops_in_cart,
                           total_amount=total_amount,
                           cart_count=len(cart_items))


# ──────────────────────────────────────────────
# UPDATE CART QUANTITY
# ──────────────────────────────────────────────
@customer_bp.route('/cart/update/<int:product_id>', methods=['POST'])
@customer_required
def update_cart(product_id):
    """
    Update product quantity in cart
    """
    quantity = int(request.form.get('quantity', 1))
    action = request.form.get('action', '')  # increase, decrease, set
    
    if quantity < 1:
        quantity = 1
    
    cart = session.get('cart', {}) or {} or {}
    product_id_str = str(product_id)
    
    if product_id_str in cart:
        if action == 'increase':
            cart[product_id_str]['quantity'] += 1
        elif action == 'decrease':
            cart[product_id_str]['quantity'] -= 1
            if cart[product_id_str]['quantity'] < 1:
                del cart[product_id_str]
        else:
            cart[product_id_str]['quantity'] = quantity
    
    session['cart'] = cart
    
    return redirect(url_for('customer.view_cart'))


# ──────────────────────────────────────────────
# REMOVE FROM CART
# ──────────────────────────────────────────────
@customer_bp.route('/cart/remove/<int:product_id>')
@customer_required
def remove_from_cart(product_id):
    """
    Remove product from cart
    """
    cart = session.get('cart', {}) or {} or {}
    product_id_str = str(product_id)
    
    if product_id_str in cart:
        del cart[product_id_str]
        session['cart'] = cart
        flash('Product removed from cart.', 'success')
    
    return redirect(url_for('customer.view_cart'))


# ──────────────────────────────────────────────
# CLEAR CART
# ──────────────────────────────────────────────
@customer_bp.route('/cart/clear')
@customer_required
def clear_cart():
    """
    Clear entire cart
    """
    session.pop('cart', None)
    flash('Cart cleared.', 'success')
    return redirect(url_for('customer.view_cart'))


# ──────────────────────────────────────────────
# CHECKOUT (requires verified email)
# ──────────────────────────────────────────────
@customer_bp.route('/checkout', methods=['GET', 'POST'])
@customer_required
@verified_required
def checkout():
    """
    Checkout page - place order
    """
    cart = session.get('cart', {})
    if not isinstance(cart, dict):
        cart = {}
    
    if not cart:
        flash('Your cart is empty.', 'warning')
        return redirect(url_for('public.index'))
    
    customer = current_user
    
    if request.method == 'POST':
        customer_name = request.form.get('customer_name', customer.name).strip()
        customer_phone = request.form.get('customer_phone', customer.phone).strip()
        customer_email = request.form.get('customer_email', customer.email).strip()
        notes = request.form.get('notes', '').strip()
        pickup_type = request.form.get('pickup_type', 'pickup')
        
        if not customer_name:
            flash('Please enter your name.', 'danger')
            return redirect(url_for('customer.checkout'))
        
        if not customer_phone:
            flash('Please enter your phone number.', 'danger')
            return redirect(url_for('customer.checkout'))
        
        # Group cart by shop
        shops_in_cart = {}
        
        for product_id_str, item_data in cart.items():
            product_id = int(product_id_str)
            product = Product.query.get(product_id)
            
            if product and product.is_active and product.is_approved:
                shop_id = item_data['shop_id']
                quantity = item_data['quantity']
                price = product.current_price
                
                if shop_id not in shops_in_cart:
                    shops_in_cart[shop_id] = {
                        'items_list': [],
                        'total': 0
                    }
                
                shops_in_cart[shop_id]['items_list'].append({
                    'product': product,
                    'quantity': quantity,
                    'price': price
                })
                shops_in_cart[shop_id]['total'] += price * quantity
        
        try:
            for shop_id, shop_data in shops_in_cart.items():
                # Generate order number BEFORE creating order
                import random
                timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S')
                random_suffix = random.randint(1000, 9999)
                order_number = f'LS{timestamp}{random_suffix}'
                
                order = Order(
                    order_number=order_number,
                    customer_name=customer_name,
                    customer_phone=customer_phone,
                    customer_email=customer_email if customer_email else None,
                    total_amount=shop_data['total'],
                    notes=notes if notes else None,
                    status='pending',
                    payment_status='pending',
                    pickup_type=pickup_type,
                    customer_id=customer.id,
                    shop_id=shop_id,
                    created_at=datetime.utcnow()
                )
                
                db.session.add(order)
                db.session.flush()
                
                for item in shop_data['items_list']:
                    order_item = OrderItem(
                        quantity=item['quantity'],
                        price=item['price'],
                        product_name=item['product'].name,
                        product_brand=item['product'].brand,
                        product_image=item['product'].main_image,
                        order_id=order.id,
                        product_id=item['product'].id
                    )
                    db.session.add(order_item)
                
                shop = Shop.query.get(shop_id)
                shop.total_orders += 1
            
            db.session.commit()
            session.pop('cart', None)
            
            flash('Order placed successfully!', 'success')
            return redirect(url_for('customer.orders'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Failed to place order: {str(e)}', 'danger')
            print(f'Error: {e}')
            return redirect(url_for('customer.checkout'))
    
    total_amount = 0
    cart_count = 0
    
    for product_id_str, item_data in cart.items():
        product = Product.query.get(int(product_id_str))
        if product:
            total_amount += product.current_price * item_data['quantity']
            cart_count += item_data['quantity']
    
    return render_template('user/checkout.html',
                           customer=customer,
                           total_amount=total_amount,
                           cart_count=cart_count)


# ──────────────────────────────────────────────
# MY ORDERS
# ──────────────────────────────────────────────
@customer_bp.route('/orders')
@customer_required
def orders():
    """
    View all customer orders
    """
    customer = current_user
    
    # Get all orders
    all_orders = Order.query.filter_by(
        customer_id=customer.id
    ).order_by(Order.created_at.desc()).all()
    
    # Get order items for each order
    orders_with_items = []
    
    for order in all_orders:
        items = OrderItem.query.filter_by(order_id=order.id).all()
        shop = Shop.query.get(order.shop_id)
        
        orders_with_items.append({
            'order': order,
            'items': items,
            'shop': shop
        })
    
    return render_template('user/orders.html',
                           orders_with_items=orders_with_items)


# ──────────────────────────────────────────────
# ORDER DETAIL
# ──────────────────────────────────────────────
@customer_bp.route('/orders/<int:order_id>')
@customer_required
def order_detail(order_id):
    """
    View single order detail
    """
    customer = current_user
    
    order = Order.query.filter_by(
        id=order_id,
        customer_id=customer.id
    ).first_or_404()
    
    items = OrderItem.query.filter_by(order_id=order.id).all()
    shop = Shop.query.get(order.shop_id)
    
    return render_template('user/order_detail.html',
                           order=order,
                           items=items,
                           shop=shop)


# ──────────────────────────────────────────────
# CANCEL ORDER
# ──────────────────────────────────────────────
@customer_bp.route('/orders/<int:order_id>/cancel')
@customer_required
def cancel_order(order_id):
    """
    Cancel order (only if pending)
    """
    customer = current_user
    
    order = Order.query.filter_by(
        id=order_id,
        customer_id=customer.id
    ).first_or_404()
    
    if order.status == 'pending':
        order.status = 'cancelled'
        order.updated_at = datetime.utcnow()
        db.session.commit()
        flash('Order cancelled successfully.', 'success')
    else:
        flash('Order cannot be cancelled at this stage.', 'warning')
    
    return redirect(url_for('customer.orders'))


# ──────────────────────────────────────────────
# ADD TO FAVORITES
# ──────────────────────────────────────────────
@customer_bp.route('/favorites/add/<int:product_id>', methods=['POST'])
@customer_required
def add_to_favorites(product_id):
    """
    Add product to favorites
    """
    product = Product.query.get_or_404(product_id)
    customer = current_user
    
    # Check if already in favorites
    existing = Favorite.query.filter_by(
        customer_id=customer.id,
        product_id=product_id
    ).first()
    
    if existing:
        # Remove from favorites
        db.session.delete(existing)
        db.session.commit()
        message = f'{product.name} removed from favorites.'
        is_favorite = False
    else:
        # Add to favorites
        favorite = Favorite(
            customer_id=customer.id,
            product_id=product_id,
            created_at=datetime.utcnow()
        )
        db.session.add(favorite)
        db.session.commit()
        message = f'{product.name} added to favorites!'
        is_favorite = True
    
    # If AJAX request, return JSON
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({
            'success': True,
            'is_favorite': is_favorite,
            'message': message
        })
    
    flash(message, 'success' if is_favorite else 'info')
    return redirect(request.referrer or url_for('public.index'))


# ──────────────────────────────────────────────
# VIEW FAVORITES
# ──────────────────────────────────────────────
@customer_bp.route('/favorites')
@customer_required
def favorites():
    """
    View all favorite products
    """
    customer = current_user
    
    favorites = Favorite.query.filter_by(
        customer_id=customer.id
    ).order_by(Favorite.created_at.desc()).all()
    
    # Get only active products
    favorite_products = []
    for fav in favorites:
        product = fav.product
        if product and product.is_active and product.is_approved:
            shop = Shop.query.get(product.shop_id)
            favorite_products.append({
                'favorite': fav,
                'product': product,
                'shop': shop
            })
    
    return render_template('user/favorites.html',
                           favorite_products=favorite_products)


# ──────────────────────────────────────────────
# REMOVE FROM FAVORITES
# ──────────────────────────────────────────────
@customer_bp.route('/favorites/remove/<int:favorite_id>')
@customer_required
def remove_favorite(favorite_id):
    """
    Remove product from favorites
    """
    customer = current_user
    
    favorite = Favorite.query.filter_by(
        id=favorite_id,
        customer_id=customer.id
    ).first_or_404()
    
    db.session.delete(favorite)
    db.session.commit()
    
    flash('Removed from favorites.', 'success')
    return redirect(url_for('customer.favorites'))


# ──────────────────────────────────────────────
# WRITE REVIEW (SHOP) — requires verified email
# ──────────────────────────────────────────────
@customer_bp.route('/review/shop/<int:shop_id>', methods=['GET', 'POST'])
@customer_required
@verified_required
def write_review(shop_id):
    """
    Write review for shop
    """
    shop = Shop.query.get_or_404(shop_id)
    customer = current_user
    
    # Check if customer has already reviewed this shop
    existing_review = Review.query.filter_by(
        customer_id=customer.id,
        shop_id=shop_id,
        review_type='shop'
    ).first()
    
    if request.method == 'POST':
        rating = int(request.form.get('rating', 5))
        comment = request.form.get('comment', '').strip()
        
        if rating < 1 or rating > 5:
            rating = 5
        
        if existing_review:
            existing_review.rating = rating
            existing_review.comment = comment if comment else None
            existing_review.updated_at = datetime.utcnow()
            db.session.commit()
            flash('Review updated successfully!', 'success')
        else:
            review = Review(
                rating=rating,
                comment=comment if comment else None,
                review_type='shop',
                is_approved=True,
                is_visible=True,
                customer_id=customer.id,
                shop_id=shop_id,
                created_at=datetime.utcnow()
            )
            db.session.add(review)
            db.session.commit()
            flash('Review submitted successfully!', 'success')
        
        return redirect(url_for('public.shop_detail', slug=shop.slug))
    
    return render_template('user/write_review.html',
                           shop=shop,
                           review_type='shop',
                           existing_review=existing_review)


# ──────────────────────────────────────────────
# WRITE PRODUCT REVIEW — requires verified email
# ──────────────────────────────────────────────
@customer_bp.route('/review/product/<int:product_id>', methods=['GET', 'POST'])
@customer_required
@verified_required
def write_product_review(product_id):
    """
    Write review for product
    """
    product = Product.query.get_or_404(product_id)
    customer = current_user
    
    # Check if customer has already reviewed this product
    existing_review = Review.query.filter_by(
        customer_id=customer.id,
        product_id=product_id,
        review_type='product'
    ).first()
    
    if request.method == 'POST':
        rating = int(request.form.get('rating', 5))
        comment = request.form.get('comment', '').strip()
        
        if rating < 1 or rating > 5:
            rating = 5
        
        if existing_review:
            existing_review.rating = rating
            existing_review.comment = comment if comment else None
            existing_review.updated_at = datetime.utcnow()
            db.session.commit()
            flash('Review updated successfully!', 'success')
        else:
            review = Review(
                rating=rating,
                comment=comment if comment else None,
                review_type='product',
                is_approved=True,
                is_visible=True,
                customer_id=customer.id,
                shop_id=product.shop_id,
                product_id=product_id,
                created_at=datetime.utcnow()
            )
            db.session.add(review)
            db.session.commit()
            flash('Review submitted successfully!', 'success')
        
        return redirect(url_for('public.product_detail', slug=product.slug))
    
    return render_template('user/write_review.html',
                           product=product,
                           shop=product.shop,
                           review_type='product',
                           existing_review=existing_review)


# ──────────────────────────────────────────────
# MY REVIEWS
# ──────────────────────────────────────────────
@customer_bp.route('/reviews')
@customer_required
def my_reviews():
    """
    View all customer reviews (shop + product)
    """
    customer = current_user
    
    reviews = Review.query.filter_by(
        customer_id=customer.id
    ).order_by(Review.created_at.desc()).all()
    
    reviews_with_details = []
    for review in reviews:
        shop = Shop.query.get(review.shop_id)
        product = Product.query.get(review.product_id) if review.product_id else None
        reviews_with_details.append({
            'review': review,
            'shop': shop,
            'product': product,
            'review_type': review.review_type
        })
    
    return render_template('user/my_reviews.html',
                           reviews_with_details=reviews_with_details)


# ──────────────────────────────────────────────
# DELETE REVIEW
# ──────────────────────────────────────────────
@customer_bp.route('/review/delete/<int:review_id>')
@customer_required
def delete_review(review_id):
    """
    Delete customer review
    """
    customer = current_user
    
    review = Review.query.filter_by(
        id=review_id,
        customer_id=customer.id
    ).first_or_404()
    
    db.session.delete(review)
    db.session.commit()
    
    flash('Review deleted.', 'success')
    return redirect(url_for('customer.my_reviews'))


# ──────────────────────────────────────────────
# PROFILE
# ──────────────────────────────────────────────
@customer_bp.route('/profile')
@customer_required
def profile():
    """
    View customer profile
    """
    return render_template('user/profile.html', customer=current_user)


# ──────────────────────────────────────────────
# EDIT PROFILE
# ──────────────────────────────────────────────
@customer_bp.route('/profile/edit', methods=['GET', 'POST'])
@customer_required
def edit_profile():
    """
    Edit customer profile
    """
    customer = current_user
    
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        phone = request.form.get('phone', '').strip()
        city = request.form.get('city', '').strip()
        email = request.form.get('email', '').strip().lower()
        
        # Validate
        if not name:
            flash('Please enter your name.', 'danger')
            return redirect(url_for('customer.edit_profile'))
        
        # Update profile
        customer.name = name
        customer.phone = phone if phone else None
        customer.city = city if city else None
        
        if email and email != customer.email:
            # Check if email already exists
            existing = Customer.query.filter_by(email=email).first()
            if existing:
                flash('Email already in use.', 'danger')
                return redirect(url_for('customer.edit_profile'))
            customer.email = email
        
        try:
            db.session.commit()
            flash('Profile updated successfully!', 'success')
        except Exception as e:
            db.session.rollback()
            flash('Failed to update profile.', 'danger')
            print(f'Error: {e}')
        
        return redirect(url_for('customer.profile'))
    
    return render_template('user/edit_profile.html', customer=customer)


# ──────────────────────────────────────────────
# CHANGE PASSWORD
# ──────────────────────────────────────────────
@customer_bp.route('/change-password', methods=['POST'])
@customer_required
def change_password():
    """
    Change customer password
    """
    current_password = request.form.get('current_password', '')
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')
    
    if not current_user.check_password(current_password):
        flash('Current password is incorrect.', 'danger')
        return redirect(url_for('customer.profile'))
    
    if len(new_password) < 6:
        flash('New password must be at least 6 characters.', 'danger')
        return redirect(url_for('customer.profile'))
    
    if new_password != confirm_password:
        flash('New passwords do not match.', 'danger')
        return redirect(url_for('customer.profile'))
    
    current_user.set_password(new_password)
    db.session.commit()
    
    flash('Password changed successfully!', 'success')
    return redirect(url_for('customer.profile'))


# ──────────────────────────────────────────────
# USER SHELL — PRODUCT DETAIL
# ──────────────────────────────────────────────
@customer_bp.route('/product/<slug>')
@customer_required
def product_view(slug):
    """
    Product detail inside user shell.
    Same logic as public.product_detail but with view_mode='user'.
    """
    from models import Review, Favorite, Offer
    from datetime import datetime
    
    product = Product.query.filter_by(slug=slug, is_active=True, is_approved=True).first_or_404()
    shop = Shop.query.get(product.shop_id)
    
    if not shop or not shop.is_approved or shop.is_suspended:
        flash('This shop is not available.', 'warning')
        return redirect(url_for('customer.dashboard'))
    
    # Increment views
    product.views += 1
    shop.total_views += 1
    db.session.commit()
    
    # Check favorite
    is_favorite = False
    if current_user.is_authenticated:
        favorite = Favorite.query.filter_by(
            customer_id=current_user.id,
            product_id=product.id
        ).first()
        is_favorite = True if favorite else False
    
    # Similar products
    similar_products = Product.query.filter_by(
        category_id=product.category_id,
        is_approved=True,
        is_active=True
    ).filter(Product.id != product.id).limit(4).all()
    
    # Product reviews
    product_reviews = Review.query.filter_by(
        product_id=product.id,
        review_type='product',
        is_approved=True,
        is_visible=True
    ).order_by(Review.created_at.desc()).all()
    
    product_rating_distribution = {
        5: len([r for r in product_reviews if r.rating == 5]),
        4: len([r for r in product_reviews if r.rating == 4]),
        3: len([r for r in product_reviews if r.rating == 3]),
        2: len([r for r in product_reviews if r.rating == 2]),
        1: len([r for r in product_reviews if r.rating == 1])
    }
    
    user_review = Review.query.filter_by(
        customer_id=current_user.id,
        product_id=product.id,
        review_type='product'
    ).first()
    
    # Shop reviews
    shop_reviews = Review.query.filter_by(
        shop_id=shop.id,
        review_type='shop',
        is_approved=True,
        is_visible=True
    ).order_by(Review.created_at.desc()).limit(5).all()
    
    # Shop other products
    shop_products = Product.query.filter_by(
        shop_id=shop.id,
        is_approved=True,
        is_active=True
    ).filter(Product.id != product.id).limit(6).all()
    
    # Product offer
    product_offer = Offer.query.filter_by(
        product_id=product.id,
        is_active=True
    ).filter(
        Offer.start_date <= datetime.utcnow(),
        Offer.end_date >= datetime.utcnow()
    ).first()
    
    return render_template('product.html',
                           product=product,
                           shop=shop,
                           is_favorite=is_favorite,
                           similar_products=similar_products,
                           shop_reviews=shop_reviews,
                           shop_products=shop_products,
                           product_offer=product_offer,
                           product_reviews=product_reviews,
                           product_rating_distribution=product_rating_distribution,
                           user_review=user_review,
                           view_mode='user')


# ──────────────────────────────────────────────
# USER SHELL — SHOP DETAIL
# ──────────────────────────────────────────────
@customer_bp.route('/shop/<slug>')
@customer_required
def shop_view(slug):
    """Shop detail inside user shell."""
    from models import Review, Offer
    
    shop = Shop.query.filter_by(slug=slug, is_active=True, is_approved=True).first_or_404()
    
    if shop.is_suspended:
        flash('This shop has been suspended.', 'warning')
        return redirect(url_for('customer.dashboard'))
    
    shop.total_views += 1
    db.session.commit()
    
    products = Product.query.filter_by(
        shop_id=shop.id,
        is_approved=True,
        is_active=True
    ).order_by(Product.created_at.desc()).all()
    
    reviews = Review.query.filter_by(
        shop_id=shop.id,
        review_type='shop',
        is_approved=True,
        is_visible=True
    ).order_by(Review.created_at.desc()).all()
    
    offers = Offer.query.filter_by(shop_id=shop.id, is_active=True).filter(
        Offer.start_date <= datetime.utcnow(),
        Offer.end_date >= datetime.utcnow()
    ).all()
    
    rating_distribution = {
        5: len([r for r in reviews if r.rating == 5]),
        4: len([r for r in reviews if r.rating == 4]),
        3: len([r for r in reviews if r.rating == 3]),
        2: len([r for r in reviews if r.rating == 2]),
        1: len([r for r in reviews if r.rating == 1])
    }
    
    return render_template('shop.html',
                           shop=shop,
                           products=products,
                           reviews=reviews,
                           offers=offers,
                           rating_distribution=rating_distribution,
                           view_mode='user')


# ──────────────────────────────────────────────
# USER SHELL — SEARCH
# ──────────────────────────────────────────────
@customer_bp.route('/search')
@customer_required
def search_view():
    """Search results inside user shell."""
    from models import SearchLog
    from sqlalchemy import or_, and_, func
    
    query = request.args.get('q', '').strip()
    category = request.args.get('category', '').strip()
    city = request.args.get('city', '').strip()
    min_price = request.args.get('min_price', '').strip()
    max_price = request.args.get('max_price', '').strip()
    color = request.args.get('color', '').strip()
    size = request.args.get('size', '').strip()
    availability = request.args.get('availability', '').strip()
    sort = request.args.get('sort', 'relevance')
    page = request.args.get('page', 1, type=int)
    
    products_query = Product.query.filter_by(
        is_approved=True,
        is_active=True
    ).join(Shop).filter(
        Shop.is_approved == True,
        Shop.is_active == True,
        Shop.is_suspended == False
    )
    
    if query:
        products_query = products_query.filter(
            or_(
                Product.name.ilike(f'%{query}%'),
                Product.brand.ilike(f'%{query}%'),
                Product.description.ilike(f'%{query}%'),
                Product.model.ilike(f'%{query}%'),
                Product.search_tags.ilike(f'%{query}%'),
                Shop.shop_name.ilike(f'%{query}%')
            )
        )
        search_log = SearchLog(
            query=query,
            city=city if city else None,
            customer_id=current_user.id,
            ip_address=request.remote_addr,
            created_at=datetime.utcnow()
        )
        db.session.add(search_log)
        db.session.commit()
    
    if category:
        category_obj = Category.query.filter_by(slug=category).first()
        if category_obj:
            products_query = products_query.filter(Product.category_id == category_obj.id)
    
    if min_price:
        try:
            products_query = products_query.filter(Product.price >= float(min_price))
        except Exception:
            pass
    if max_price:
        try:
            products_query = products_query.filter(Product.price <= float(max_price))
        except Exception:
            pass
    if color:
        products_query = products_query.filter(Product.color.ilike(f'%{color}%'))
    if size:
        products_query = products_query.filter(Product.size.ilike(f'%{size}%'))
    if availability == 'in_stock':
        products_query = products_query.filter(Product.stock_status == 'in_stock')
    
    if sort == 'price_low':
        products_query = products_query.order_by(Product.price.asc())
    elif sort == 'price_high':
        products_query = products_query.order_by(Product.price.desc())
    elif sort == 'rating':
        products_query = products_query.order_by(Product.views.desc())
    elif sort == 'newest':
        products_query = products_query.order_by(Product.created_at.desc())
    else:
        products_query = products_query.order_by(Product.views.desc())
    
    products = products_query.paginate(page=page, per_page=20, error_out=False)
    
    categories = Category.query.filter_by(is_active=True).all()
    brands = db.session.query(Product.brand).filter(
        Product.brand.isnot(None), Product.brand != ''
    ).distinct().order_by(Product.brand).all()
    cities = db.session.query(Shop.city).filter(
        Shop.is_approved == True
    ).distinct().order_by(Shop.city).all()
    
    return render_template('search.html',
                           query=query,
                           products=products,
                           categories=categories,
                           brands=brands,
                           cities=cities,
                           total_results=products.total,
                           sort=sort,
                           page=page,
                           filters={
                               'category': category, 'city': city,
                               'min_price': min_price, 'max_price': max_price,
                               'color': color, 'size': size,
                               'availability': availability
                           },
                           view_mode='user')


# ──────────────────────────────────────────────
# USER SHELL — CATEGORY
# ──────────────────────────────────────────────
@customer_bp.route('/category/<slug>')
@customer_required
def category_view(slug):
    """Category page inside user shell."""
    category = Category.query.filter_by(slug=slug, is_active=True).first_or_404()
    page = request.args.get('page', 1, type=int)
    
    products = Product.query.filter_by(
        category_id=category.id,
        is_approved=True,
        is_active=True
    ).join(Shop).filter(
        Shop.is_approved == True,
        Shop.is_active == True
    ).order_by(Product.views.desc()).paginate(page=page, per_page=20, error_out=False)
    
    all_categories = Category.query.filter_by(is_active=True).all()
    
    return render_template('category.html',
                           category=category,
                           products=products,
                           all_categories=all_categories,
                           view_mode='user')


# ──────────────────────────────────────────────
# USER SHELL — SHOPS DIRECTORY
# ──────────────────────────────────────────────
@customer_bp.route('/shops')
@customer_required
def shops_view():
    """Shops directory inside user shell."""
    page = request.args.get('page', 1, type=int)
    city = request.args.get('city', '').strip()
    
    shops_query = Shop.query.filter_by(
        is_approved=True,
        is_active=True,
        is_suspended=False
    )
    
    if city:
        shops_query = shops_query.filter(Shop.city.ilike(f'%{city}%'))
    
    shops = shops_query.order_by(Shop.total_views.desc()).paginate(page=page, per_page=12, error_out=False)
    
    cities = db.session.query(Shop.city).filter(
        Shop.is_approved == True
    ).distinct().order_by(Shop.city).all()
    
    return render_template('shops.html',
                           shops=shops,
                           cities=cities,
                           current_city=city,
                           view_mode='user')


# ──────────────────────────────────────────────
# GET CART COUNT (AJAX)
# ──────────────────────────────────────────────
@customer_bp.route('/api/cart-count')
@customer_required
def cart_count():
    """
    Get cart count for navbar
    """
    cart = session.get('cart', {}) or {} or {}
    count = sum(item['quantity'] for item in cart.values())
    
    return jsonify({'count': count})