from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import current_user
from datetime import datetime
from sqlalchemy import or_, and_, func
from rapidfuzz import fuzz, process

# Import from app.py
from models import db

# Import models
from models import Customer, Shop, Category, Product, Order, OrderItem, Review, Favorite, Subscription, Offer, SearchLog, SearchSynonym, SearchQuery

# Create blueprint
public_bp = Blueprint('public', __name__)


def expand_query_tokens(query_str):
    """
    Expand query tokens using SearchSynonym mappings
    """
    if not query_str:
        return {}
    tokens = [t.lower().strip() for t in query_str.split() if t.strip()]
    token_map = {}
    
    try:
        all_synonyms = SearchSynonym.query.all()
    except Exception:
        all_synonyms = []
    
    for token in tokens:
        terms = {token}
        for syn in all_synonyms:
            p_word = syn.primary_word.lower().strip()
            s_list = [s.strip().lower() for s in syn.synonyms.split(',') if s.strip()]
            
            if token == p_word or token in s_list:
                terms.add(p_word)
                terms.update(s_list)
        token_map[token] = list(terms)
    
    return token_map


# ──────────────────────────────────────────────
# LANDING PAGE
# ──────────────────────────────────────────────
@public_bp.route('/')
def index():
    """
    Landing page - hero search, categories, featured shops
    """
    # Get all active categories
    categories = Category.query.filter_by(is_active=True).all()
    
    # Get featured shops (approved + active)
    featured_shops = Shop.query.filter_by(
        is_approved=True,
        is_active=True,
        is_suspended=False
    ).order_by(Shop.total_views.desc()).limit(6).all()
    
    # Get featured products (approved + active + featured)
    featured_products = Product.query.filter_by(
        is_approved=True,
        is_active=True,
        is_featured=True
    ).order_by(Product.views.desc()).limit(8).all()
    
    # Get recently added products
    recent_products = Product.query.filter_by(
        is_approved=True,
        is_active=True
    ).order_by(Product.created_at.desc()).limit(8).all()
    
    # Count stats
    total_shops = Shop.query.filter_by(is_approved=True, is_active=True).count()
    total_products = Product.query.filter_by(is_approved=True, is_active=True).count()
    total_customers = Customer.query.filter_by(is_active=True).count()
    
    return render_template('index.html',
                           categories=categories,
                           featured_shops=featured_shops,
                           featured_products=featured_products,
                           recent_products=recent_products,
                           total_shops=total_shops,
                           total_products=total_products,
                           total_customers=total_customers)


# ──────────────────────────────────────────────
# API: REAL-TIME SEARCH SUGGESTIONS
# ──────────────────────────────────────────────
@public_bp.route('/api/search/suggest')
def search_suggest():
    """
    Real-time search suggestions API
    GET /api/search/suggest?q=<query>
    """
    query = request.args.get('q', '').strip().lower()
    suggestions = []
    did_you_mean = None
    
    # 1. Short query (< 2 chars): Return popular / trending searches
    if len(query) < 2:
        try:
            top_queries = db.session.query(
                SearchQuery.search_term,
                func.count(SearchQuery.id).label('search_count')
            ).filter(
                SearchQuery.results_count > 0
            ).group_by(SearchQuery.search_term).order_by(
                func.count(SearchQuery.id).desc()
            ).limit(5).all()
            
            for q_row in top_queries:
                q_text = q_row[0]
                suggestions.append({
                    'type': 'trending',
                    'name': q_text,
                    'url': f'/search?q={q_text}'
                })
        except Exception:
            pass
        
        # Fallback to active categories if empty
        if not suggestions:
            top_cats = Category.query.filter_by(is_active=True).limit(5).all()
            for cat in top_cats:
                p_cnt = len([p for p in cat.products if p.is_active and p.is_approved])
                suggestions.append({
                    'type': 'category',
                    'name': cat.name,
                    'slug': cat.slug,
                    'product_count': p_cnt,
                    'url': f'/category/{cat.slug}'
                })
        
        return jsonify({
            'suggestions': suggestions[:10],
            'did_you_mean': None,
            'total_results': len(suggestions)
        })
    
    # Base approved + active product query
    base_prod_query = Product.query.filter_by(
        is_approved=True,
        is_active=True
    ).join(Shop).filter(
        Shop.is_approved == True,
        Shop.is_active == True,
        Shop.is_suspended == False
    )
    
    added_prod_ids = set()
    added_brands = set()
    added_categories = set()
    
    # Priority 1: Exact prefix match on Product.name (LIMIT 5)
    prefix_products = base_prod_query.filter(
        Product.name.ilike(f'{query}%')
    ).order_by(Product.views.desc()).limit(5).all()
    
    for prod in prefix_products:
        if prod.id not in added_prod_ids:
            added_prod_ids.add(prod.id)
            shop_count = Product.query.filter(
                Product.name.ilike(prod.name),
                Product.is_approved == True,
                Product.is_active == True
            ).count()
            suggestions.append({
                'type': 'product',
                'id': prod.id,
                'name': prod.name,
                'slug': prod.slug,
                'brand': prod.brand or 'Generic',
                'image': prod.main_image or '',
                'shop_count': max(1, shop_count),
                'min_price': int(prod.current_price),
                'url': f'/product/{prod.slug}'
            })
    
    # Priority 2: Match in Product.search_tags (LIMIT 3)
    if len(suggestions) < 10:
        tag_products = base_prod_query.filter(
            Product.search_tags.ilike(f'%{query}%')
        ).order_by(Product.views.desc()).limit(3).all()
        
        for prod in tag_products:
            if prod.id not in added_prod_ids and len(suggestions) < 10:
                added_prod_ids.add(prod.id)
                shop_count = Product.query.filter(
                    Product.name.ilike(prod.name),
                    Product.is_approved == True,
                    Product.is_active == True
                ).count()
                suggestions.append({
                    'type': 'product',
                    'id': prod.id,
                    'name': prod.name,
                    'slug': prod.slug,
                    'brand': prod.brand or 'Generic',
                    'image': prod.main_image or '',
                    'shop_count': max(1, shop_count),
                    'min_price': int(prod.current_price),
                    'url': f'/product/{prod.slug}'
                })

    # Priority 3: Match in Product.brand (LIMIT 2)
    if len(suggestions) < 10:
        matching_brands = db.session.query(
            Product.brand,
            func.count(Product.id).label('p_count')
        ).filter(
            Product.brand.ilike(f'%{query}%'),
            Product.is_approved == True,
            Product.is_active == True
        ).group_by(Product.brand).order_by(func.count(Product.id).desc()).limit(2).all()
        
        for b_name, b_count in matching_brands:
            if b_name and b_name.lower() not in added_brands and len(suggestions) < 10:
                added_brands.add(b_name.lower())
                suggestions.append({
                    'type': 'brand',
                    'name': b_name,
                    'product_count': b_count,
                    'url': f'/search?q={b_name}'
                })

    # Priority 4: Match in Category.name or Category.search_keywords (LIMIT 2)
    if len(suggestions) < 10:
        matching_cats = Category.query.filter(
            or_(
                Category.name.ilike(f'%{query}%'),
                Category.search_keywords.ilike(f'%{query}%')
            ),
            Category.is_active == True
        ).limit(2).all()
        
        for cat in matching_cats:
            if cat.id not in added_categories and len(suggestions) < 10:
                added_categories.add(cat.id)
                p_count = len([p for p in cat.products if p.is_active and p.is_approved])
                suggestions.append({
                    'type': 'category',
                    'name': cat.name,
                    'slug': cat.slug,
                    'product_count': p_count,
                    'url': f'/category/{cat.slug}'
                })

    # Priority 5: If total suggestions < 5, do fuzzy match using rapidfuzz (LIMIT 3)
    if len(suggestions) < 5:
        all_active_products = base_prod_query.all()
        prod_names = {p.id: f"{p.brand or ''} {p.name}".strip() for p in all_active_products}
        
        matches = process.extract(
            query,
            prod_names,
            scorer=fuzz.WRatio,
            score_cutoff=75,
            limit=3
        )
        
        for name_text, score, prod_id in matches:
            if prod_id not in added_prod_ids and len(suggestions) < 10:
                prod = Product.query.get(prod_id)
                if prod:
                    added_prod_ids.add(prod.id)
                    suggestions.append({
                        'type': 'product',
                        'id': prod.id,
                        'name': prod.name,
                        'slug': prod.slug,
                        'brand': prod.brand or 'Generic',
                        'image': prod.main_image or '',
                        'shop_count': 1,
                        'min_price': int(prod.current_price),
                        'url': f'/product/{prod.slug}'
                    })

    # Calculate "did_you_mean" if fuzzy match score is 70-90% or top match differs from exact query
    all_prods_list = base_prod_query.all()
    if all_prods_list:
        p_dict = {p.id: p.name for p in all_prods_list}
        top_match = process.extractOne(query, p_dict, scorer=fuzz.WRatio)
        if top_match:
            matched_name, score, p_id = top_match
            if (70 <= score <= 90) or (score > 70 and query not in matched_name.lower()):
                did_you_mean = matched_name

    total_results = base_prod_query.count()
    
    return jsonify({
        'suggestions': suggestions[:10],
        'did_you_mean': did_you_mean,
        'total_results': total_results
    })


# ──────────────────────────────────────────────
# SEARCH PAGE
# ──────────────────────────────────────────────
@public_bp.route('/search')
def search():
    """
    Search products with filters, fuzzy tolerance, synonym expansion & ranking
    """
    # Get search query
    raw_query = request.args.get('q', '').strip()
    category = request.args.get('category', '').strip()
    brand = request.args.get('brand', '').strip()
    city = request.args.get('city', '').strip()
    
    # Filters
    min_price = request.args.get('min_price', '').strip()
    max_price = request.args.get('max_price', '').strip()
    color = request.args.get('color', '').strip()
    size = request.args.get('size', '').strip()
    distance = request.args.get('distance', '').strip()
    availability = request.args.get('availability', '').strip()
    
    # Sort options
    sort = request.args.get('sort', 'relevance')
    page = request.args.get('page', 1, type=int)
    
    # Base query - only approved and active products from approved/active shops
    products_query = Product.query.filter_by(
        is_approved=True,
        is_active=True
    ).join(Shop).filter(
        Shop.is_approved == True,
        Shop.is_active == True,
        Shop.is_suspended == False
    ).outerjoin(Category)
    
    matched_products = []
    
    if raw_query:
        query_norm = raw_query.lower()
        token_map = expand_query_tokens(query_norm)
        
        # Phase 1: ALL tokens match (AND logic across fields)
        and_conditions = []
        for token, terms in token_map.items():
            token_or_conditions = []
            for term in terms:
                pattern = f'%{term}%'
                token_or_conditions.append(or_(
                    Product.name.ilike(pattern),
                    Product.brand.ilike(pattern),
                    Product.search_tags.ilike(pattern),
                    Product.description.ilike(pattern),
                    Product.model.ilike(pattern),
                    Shop.shop_name.ilike(pattern),
                    Category.name.ilike(pattern),
                    Category.search_keywords.ilike(pattern)
                ))
            and_conditions.append(or_(*token_or_conditions))
            
        phase1_query = products_query.filter(and_(*and_conditions)) if and_conditions else products_query
        results_phase1 = phase1_query.all()
        
        if results_phase1:
            matched_products = results_phase1
        else:
            # Phase 2: ANY token matches (OR logic)
            or_conditions = []
            for token, terms in token_map.items():
                for term in terms:
                    pattern = f'%{term}%'
                    or_conditions.append(or_(
                        Product.name.ilike(pattern),
                        Product.brand.ilike(pattern),
                        Product.search_tags.ilike(pattern),
                        Product.description.ilike(pattern),
                        Product.model.ilike(pattern),
                        Shop.shop_name.ilike(pattern),
                        Category.name.ilike(pattern),
                        Category.search_keywords.ilike(pattern)
                    ))
            phase2_query = products_query.filter(or_(*or_conditions)) if or_conditions else products_query
            results_phase2 = phase2_query.all()
            
            if results_phase2:
                matched_products = results_phase2
            else:
                # Phase 3: Fuzzy matching using rapidfuzz (threshold 70%)
                all_candidates = products_query.all()
                fuzzy_ids = []
                for p in all_candidates:
                    target_text = f"{p.name} {p.brand or ''} {p.search_tags or ''} {p.description or ''}"
                    score = fuzz.partial_ratio(query_norm, target_text.lower())
                    if score >= 70:
                        fuzzy_ids.append(p.id)
                
                matched_products = [p for p in all_candidates if p.id in fuzzy_ids]

        # Log search into SearchQuery table
        try:
            user_id = current_user.id if current_user.is_authenticated and isinstance(current_user, Customer) else None
            sq = SearchQuery(
                search_term=raw_query,
                results_count=len(matched_products),
                user_id=user_id,
                city=city if city else None,
                ip_address=request.remote_addr,
                created_at=datetime.utcnow()
            )
            db.session.add(sq)
            
            sl = SearchLog(
                query=raw_query,
                city=city if city else None,
                results_count=len(matched_products),
                customer_id=user_id,
                ip_address=request.remote_addr,
                created_at=datetime.utcnow()
            )
            db.session.add(sl)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"Search log error: {e}")
    else:
        matched_products = products_query.all()

    # Filter in memory for precise criteria
    filtered_list = []
    for product in matched_products:
        if category:
            if not product.category or product.category.slug != category:
                continue
        if brand:
            if not product.brand or brand.lower() not in product.brand.lower():
                continue
        if city:
            if not product.shop or city.lower() not in product.shop.city.lower():
                continue
        p_price = product.current_price
        if min_price:
            try:
                if p_price < float(min_price):
                    continue
            except Exception:
                pass
        if max_price:
            try:
                if p_price > float(max_price):
                    continue
            except Exception:
                pass
        if color:
            if not product.color or color.lower() not in product.color.lower():
                continue
        if size:
            if not product.size or size.lower() not in product.size.lower():
                continue
        if availability == 'in_stock':
            if product.stock_status != 'in_stock':
                continue
        
        filtered_list.append(product)

    # Sorting & Relevance Ranking
    if sort == 'relevance' and raw_query:
        query_norm = raw_query.lower()
        def calc_score(p):
            score = 0
            p_name = (p.name or '').lower()
            p_brand = (p.brand or '').lower()
            p_tags = (p.search_tags or '').lower()
            p_cat = (p.category.name if p.category else '').lower()
            
            if query_norm == p_name:
                score += 100
            elif query_norm in p_name:
                score += 90
            
            if p_tags and query_norm in p_tags:
                score += 80
            if p_brand and query_norm in p_brand:
                score += 60
            if p_cat and query_norm in p_cat:
                score += 40
                
            fuzzy_ratio = fuzz.WRatio(query_norm, p_name)
            score += (fuzzy_ratio * 0.5)
            return score
            
        filtered_list.sort(key=calc_score, reverse=True)
    elif sort == 'price_low':
        filtered_list.sort(key=lambda p: p.current_price)
    elif sort == 'price_high':
        filtered_list.sort(key=lambda p: p.current_price, reverse=True)
    elif sort == 'rating':
        filtered_list.sort(key=lambda p: p.average_rating, reverse=True)
    elif sort == 'newest':
        filtered_list.sort(key=lambda p: p.created_at or datetime.min, reverse=True)

    # Pagination wrapper
    total_results = len(filtered_list)
    per_page = 20
    total_pages = max(1, (total_results + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    
    start_idx = (page - 1) * per_page
    end_idx = start_idx + per_page
    paginated_items = filtered_list[start_idx:end_idx]
    
    class PaginationWrapper:
        def __init__(self, items, page, per_page, total, pages):
            self.items = items
            self.page = page
            self.per_page = per_page
            self.total = total
            self.pages = pages
            self.has_prev = page > 1
            self.has_next = page < pages
            self.prev_num = page - 1
            self.next_num = page + 1
            
        def iter_pages(self, left_edge=1, right_edge=1, left_current=2, right_current=2):
            last = 0
            for num in range(1, self.pages + 1):
                if num <= left_edge or \
                   (num >= self.page - left_current and num <= self.page + right_current) or \
                   num > self.pages - right_edge:
                    if last + 1 != num:
                        yield None
                    yield num
                    last = num

    products = PaginationWrapper(paginated_items, page, per_page, total_results, total_pages)
    
    # Get all categories, brands, cities for filter sidebar
    categories = Category.query.filter_by(is_active=True).all()
    brands = db.session.query(Product.brand).filter(
        Product.brand.isnot(None),
        Product.brand != '',
        Product.is_approved == True,
        Product.is_active == True
    ).distinct().order_by(Product.brand).all()
    cities = db.session.query(Shop.city).filter(
        Shop.is_approved == True,
        Shop.is_active == True
    ).distinct().order_by(Shop.city).all()
    
    return render_template('search.html',
                           query=raw_query,
                           products=products,
                           categories=categories,
                           brands=brands,
                           cities=cities,
                           total_results=total_results,
                           sort=sort,
                           page=page,
                           filters={
                               'category': category,
                               'brand': brand,
                               'city': city,
                               'min_price': min_price,
                               'max_price': max_price,
                               'color': color,
                               'size': size,
                               'distance': distance,
                               'availability': availability
                           },
                           view_mode='public')


# ──────────────────────────────────────────────
# PRODUCT DETAIL PAGE
# ──────────────────────────────────────────────
@public_bp.route('/product/<slug>')
def product_detail(slug):
    """
    Single product view - public
    """
    # Get product by slug
    product = Product.query.filter_by(slug=slug, is_active=True, is_approved=True).first_or_404()
    
    # Get shop
    shop = Shop.query.get(product.shop_id)
    
    # Check if shop is active and approved
    if not shop or not shop.is_approved or shop.is_suspended:
        flash('This shop is not available.', 'warning')
        return redirect(url_for('public.index'))
    
    # Increment product views
    product.views += 1
    shop.total_views += 1
    db.session.commit()
    
    # Check if product is in user's favorites
    is_favorite = False
    if current_user.is_authenticated and isinstance(current_user, Customer):
        favorite = Favorite.query.filter_by(
            customer_id=current_user.id,
            product_id=product.id
        ).first()
        is_favorite = True if favorite else False
    
    # Get similar products (same category)
    similar_products = Product.query.filter_by(
        category_id=product.category_id,
        is_approved=True,
        is_active=True
    ).filter(
        Product.id != product.id
    ).limit(4).all()
    
    # Get product reviews (product_type='product')
    product_reviews = Review.query.filter_by(
        product_id=product.id,
        review_type='product',
        is_approved=True,
        is_visible=True
    ).order_by(Review.created_at.desc()).all()
    
    # Calculate product rating distribution
    product_rating_distribution = {
        5: len([r for r in product_reviews if r.rating == 5]),
        4: len([r for r in product_reviews if r.rating == 4]),
        3: len([r for r in product_reviews if r.rating == 3]),
        2: len([r for r in product_reviews if r.rating == 2]),
        1: len([r for r in product_reviews if r.rating == 1])
    }
    
    # Check if current user has already reviewed this product
    user_review = None
    if current_user.is_authenticated and isinstance(current_user, Customer):
        user_review = Review.query.filter_by(
            customer_id=current_user.id,
            product_id=product.id,
            review_type='product'
        ).first()
    
    # Get shop reviews (only shop type)
    shop_reviews = Review.query.filter_by(
        shop_id=shop.id,
        review_type='shop',
        is_approved=True,
        is_visible=True
    ).order_by(Review.created_at.desc()).limit(5).all()
    
    # Get shop's other products
    shop_products = Product.query.filter_by(
        shop_id=shop.id,
        is_approved=True,
        is_active=True
    ).filter(
        Product.id != product.id
    ).limit(6).all()
    
    # Check if product is on offer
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
                           view_mode='public')


# ──────────────────────────────────────────────
# SHOP PROFILE PAGE
# ──────────────────────────────────────────────
@public_bp.route('/shop/<slug>')
def shop_detail(slug):
    """
    Single shop view - public
    """
    # Get shop by slug
    shop = Shop.query.filter_by(slug=slug, is_active=True, is_approved=True).first_or_404()
    
    # Check if shop is suspended
    if shop.is_suspended:
        flash('This shop has been suspended.', 'warning')
        return redirect(url_for('public.index'))
    
    # Increment shop views
    shop.total_views += 1
    db.session.commit()
    
    # Get shop products
    products = Product.query.filter_by(
        shop_id=shop.id,
        is_approved=True,
        is_active=True
    ).order_by(Product.created_at.desc()).all()
    
    # Get shop reviews ONLY (review_type='shop')
    reviews = Review.query.filter_by(
        shop_id=shop.id,
        review_type='shop',
        is_approved=True,
        is_visible=True
    ).order_by(Review.created_at.desc()).all()
    
    # Get product reviews for this shop (to show count)
    product_reviews = Review.query.filter_by(
        shop_id=shop.id,
        review_type='product',
        is_approved=True,
        is_visible=True
    ).count()
    
    # Get active offers
    offers = Offer.query.filter_by(
        shop_id=shop.id,
        is_active=True
    ).filter(
        Offer.start_date <= datetime.utcnow(),
        Offer.end_date >= datetime.utcnow()
    ).all()
    
    # Calculate rating distribution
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
                           product_reviews_count=product_reviews,
                           view_mode='public')


# ──────────────────────────────────────────────
# CATEGORY PAGE
# ──────────────────────────────────────────────
@public_bp.route('/category/<slug>')
def category_page(slug):
    """
    Products by category - public
    """
    # Get category
    category = Category.query.filter_by(slug=slug, is_active=True).first_or_404()
    
    # Get products in this category
    page = request.args.get('page', 1, type=int)
    products = Product.query.filter_by(
        category_id=category.id,
        is_approved=True,
        is_active=True
    ).join(Shop).filter(
        Shop.is_approved == True,
        Shop.is_active == True
    ).order_by(Product.views.desc()).paginate(page=page, per_page=20, error_out=False)
    
    # Get sub-categories or related categories
    all_categories = Category.query.filter_by(is_active=True).all()
    
    return render_template('category.html',
                           category=category,
                           products=products,
                           all_categories=all_categories,
                           view_mode='public')


# ──────────────────────────────────────────────
# SHOPS DIRECTORY
# ──────────────────────────────────────────────
@public_bp.route('/shops')
def shops_directory():
    """
    All shops directory - public
    """
    page = request.args.get('page', 1, type=int)
    city = request.args.get('city', '').strip()
    category = request.args.get('category', '').strip()
    
    shops_query = Shop.query.filter_by(
        is_approved=True,
        is_active=True,
        is_suspended=False
    )
    
    # Apply filters
    if city:
        shops_query = shops_query.filter(Shop.city.ilike(f'%{city}%'))
    
    if category:
        cat_obj = Category.query.filter_by(slug=category).first()
        if cat_obj:
            shops_query = shops_query.join(Product).filter(Product.category_id == cat_obj.id).distinct()
    
    # Sort by rating or views
    shops = shops_query.order_by(Shop.total_views.desc()).paginate(page=page, per_page=12, error_out=False)
    
    cities = db.session.query(Shop.city).filter(
        Shop.is_approved == True,
        Shop.is_active == True
    ).distinct().order_by(Shop.city).all()
    
    return render_template('shops.html',
                           shops=shops,
                           cities=cities,
                           current_city=city,
                           current_category=category,
                           view_mode='public')


# ──────────────────────────────────────────────
# TRACK ORDER (Public - no login needed)
# ──────────────────────────────────────────────
@public_bp.route('/track-order', methods=['GET', 'POST'])
def track_order():
    """
    Track order by order number
    """
    order = None
    order_number = ''
    
    if request.method == 'POST':
        order_number = request.form.get('order_number', '').strip()
        
        if order_number:
            order = Order.query.filter_by(order_number=order_number).first()
            
            if not order:
                flash('No order found with this number.', 'danger')
            else:
                # Get order items
                items = OrderItem.query.filter_by(order_id=order.id).all()
                shop = Shop.query.get(order.shop_id)
                
                return render_template('track_order.html',
                                       order=order,
                                       items=items,
                                       shop=shop)
    
    return render_template('track_order.html', order=order)


# ──────────────────────────────────────────────
# ABOUT PAGE
# ──────────────────────────────────────────────
@public_bp.route('/about')
def about():
    """
    About page - public
    """
    return render_template('about.html')


# ──────────────────────────────────────────────
# CONTACT PAGE
# ──────────────────────────────────────────────
@public_bp.route('/contact', methods=['GET', 'POST'])
def contact():
    """
    Contact page - public
    """
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip()
        message = request.form.get('message', '').strip()
        
        if name and email and message:
            # Here you would send email or save to database
            flash('Thank you for your message! We will get back to you soon.', 'success')
            return redirect(url_for('public.contact'))
        else:
            flash('Please fill all fields.', 'danger')
    
    return render_template('contact.html')


# ──────────────────────────────────────────────
# PRIVACY POLICY
# ──────────────────────────────────────────────
@public_bp.route('/privacy')
def privacy():
    """
    Privacy policy - public
    """
    return render_template('privacy.html')


# ──────────────────────────────────────────────
# TERMS & CONDITIONS
# ──────────────────────────────────────────────
@public_bp.route('/terms')
def terms():
    """
    Terms and conditions - public
    """
    return render_template('terms.html')


# ──────────────────────────────────────────────
# API: GET SHOP PHONE NUMBER (For call button)
# ──────────────────────────────────────────────
@public_bp.route('/api/shop/<int:shop_id>/phone')
def get_shop_phone(shop_id):
    """
    API to get shop phone number
    Returns JSON
    """
    shop = Shop.query.get_or_404(shop_id)
    
    # Increment call count
    shop.total_calls += 1
    db.session.commit()
    
    # Use owner's phone via User relationship, fallback to whatsapp
    phone = None
    if shop.owner:
        phone = shop.owner.phone
    elif shop.whatsapp_number:
        phone = shop.whatsapp_number
    
    return jsonify({
        'phone': phone,
        'shop_name': shop.shop_name
    })


# ──────────────────────────────────────────────
# API: GET SHOP WHATSAPP NUMBER
# ──────────────────────────────────────────────
@public_bp.route('/api/shop/<int:shop_id>/whatsapp')
def get_shop_whatsapp(shop_id):
    """
    API to get shop WhatsApp number
    Returns JSON
    """
    shop = Shop.query.get_or_404(shop_id)
    
    # Increment WhatsApp click count
    shop.total_whatsapp_clicks += 1
    db.session.commit()
    
    whatsapp_number = shop.whatsapp_number
    if not whatsapp_number and shop.owner:
        whatsapp_number = shop.owner.phone
    
    return jsonify({
        'whatsapp': whatsapp_number,
        'shop_name': shop.shop_name
    })


# ──────────────────────────────────────────────
# API: GET DIRECTIONS LINK
# ──────────────────────────────────────────────
@public_bp.route('/api/shop/<int:shop_id>/directions')
def get_shop_directions(shop_id):
    """
    API to get Google Maps directions link
    Returns JSON
    """
    shop = Shop.query.get_or_404(shop_id)
    
    if shop.latitude and shop.longitude:
        maps_url = f"https://www.google.com/maps/dir/?api=1&destination={shop.latitude},{shop.longitude}"
    else:
        # Use address instead
        address_query = f"{shop.address}, {shop.city}".replace(' ', '+')
        maps_url = f"https://www.google.com/maps/search/?api=1&query={address_query}"
    
    return jsonify({
        'maps_url': maps_url,
        'shop_name': shop.shop_name
    })


# ──────────────────────────────────────────────
# SITEMAP (For SEO)
# ──────────────────────────────────────────────
@public_bp.route('/sitemap.xml')
def sitemap():
    """
    Generate sitemap for SEO
    """
    from flask import Response
    
    # Get all public URLs
    shops = Shop.query.filter_by(is_approved=True, is_active=True).all()
    products = Product.query.filter_by(is_approved=True, is_active=True).all()
    categories = Category.query.filter_by(is_active=True).all()
    
    base_url = request.url_root.rstrip('/')
    
    sitemap_xml = ['<?xml version="1.0" encoding="UTF-8"?>']
    sitemap_xml.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
    
    # Homepage
    sitemap_xml.append(f'<url><loc>{base_url}/</loc><priority>1.0</priority></url>')
    
    # Categories
    for category in categories:
        sitemap_xml.append(f'<url><loc>{base_url}/category/{category.slug}</loc><priority>0.8</priority></url>')
    
    # Shops
    for shop in shops:
        sitemap_xml.append(f'<url><loc>{base_url}/shop/{shop.slug}</loc><priority>0.7</priority></url>')
    
    # Products
    for product in products:
        sitemap_xml.append(f'<url><loc>{base_url}/product/{product.slug}</loc><priority>0.6</priority></url>')
    
    sitemap_xml.append('</urlset>')
    
    xml_content = '\n'.join(sitemap_xml)
    
    return Response(xml_content, mimetype='application/xml')