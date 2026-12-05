import os
import re
import json
import logging
import secrets
import uuid
import urllib.request
import urllib.parse
import urllib.error
from functools import wraps
from datetime import datetime, date, timedelta
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponseBadRequest, HttpResponseRedirect, HttpResponseForbidden
from django.utils import timezone
from django.utils.timesince import timesince
from django.utils.http import url_has_allowed_host_and_scheme
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.core.signing import TimestampSigner, BadSignature, SignatureExpired
from django.core.cache import cache
from django.views.decorators.csrf import csrf_exempt
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.conf import settings
from django.db.models import Q, Count, Sum, Avg, F, Case, When, Value, IntegerField, Min, Max

logger = logging.getLogger(__name__)

from django.core.files.base import ContentFile
from store.templatetags.currency_tags import inr
from store.services.ai_3d_service import (
    AI3DServiceError,
    get_provider_display_status,
    start_3d_generation_job,
    poll_3d_generation_job,
    validate_glb_bytes,
)
from .models import (
    UserProfile, EmailOTP, Category, Product, ProductImage, ProductVariant,
    ProductVariantImage, Product3DJob,
    Cart, CartItem, Wishlist, Order, OrderItem, Review,
    Coupon, Banner, AdminNotification, Company,
    ROLE_CUSTOMER, ROLE_SELLER, ROLE_ADMIN
)
from .forms import (
    UserProfileForm, ReviewForm, CheckoutForm,
    CustomerRegistrationForm, SellerRegistrationForm,
    SellerProductForm, CompanyProfileForm
)


def is_admin_email(email_or_user):
    """
    Checks whether the provided email string or User object is the single designated admin email.
    Uses settings.NEXORA_ADMIN_EMAIL.
    """
    admin_email = getattr(settings, 'NEXORA_ADMIN_EMAIL', 'nexora46@gmail.com').strip().lower()
    if not email_or_user:
        return False
    if hasattr(email_or_user, 'email'):
        target = (email_or_user.email or email_or_user.username or '').strip().lower()
        return target == admin_email and (email_or_user.is_staff or email_or_user.is_superuser)
    elif isinstance(email_or_user, str):
        return email_or_user.strip().lower() == admin_email
    return False


def is_website_admin(email_or_user):
    """Checks whether the user has Website Owner Admin permissions."""
    if not email_or_user:
        return False
    if is_admin_email(email_or_user):
        return True
    if hasattr(email_or_user, 'profile') and email_or_user.profile.role == ROLE_ADMIN:
        return True
    if hasattr(email_or_user, 'is_superuser') and email_or_user.is_superuser:
        return True
    return False


def home_redirect_view(request):
    """Redirect legacy /home/ path directly to root '/'."""
    return redirect('home')


def root_redirect_view(request):
    """Root URL view serving the NEXORA Home Page."""
    return home_view(request)


def admin_required(view_func):
    """
    Enforces administrator or seller privileges for the Existing Admin Page.
    - If not logged in -> redirect to login with ?next= (or JSON 401 for API/AJAX)
    - If customer (non-seller, non-admin) -> HTTP 403 Forbidden Access Denied
    - If seller with Pending company -> redirect to 'seller_pending'
    - If seller with Inactive/Suspended company -> HTTP 403 Forbidden Access Denied
    - If seller with Active company or Website Owner Admin -> Allow access
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        is_ajax_or_api = (
            request.headers.get('x-requested-with') == 'XMLHttpRequest' or
            '/api/' in request.path or
            'application/json' in request.headers.get('accept', '')
        )
        if not request.user.is_authenticated:
            if is_ajax_or_api:
                return JsonResponse({'status': 'unauthenticated', 'message': 'Authentication required'}, status=401)
            return redirect(f"{reverse('login')}?next={urllib.parse.quote(request.path)}")
        if is_admin_email(request.user) or is_website_admin(request.user):
            return view_func(request, *args, **kwargs)
        profile = getattr(request.user, 'profile', None)
        has_seller_role = (profile and profile.role == ROLE_SELLER) or hasattr(request.user, 'company')
        if has_seller_role and hasattr(request.user, 'company'):
            comp = request.user.company
            if comp.status == Company.STATUS_PENDING:
                if is_ajax_or_api:
                    return JsonResponse({'status': 'pending', 'message': 'Company pending approval'}, status=403)
                return redirect('seller_pending')
            if comp.status in [Company.STATUS_INACTIVE, Company.STATUS_SUSPENDED, Company.STATUS_REJECTED]:
                if is_ajax_or_api:
                    return JsonResponse({'status': 'inactive', 'message': f"Company account is {comp.status}"}, status=403)
                return HttpResponseForbidden(f"<h1>403 Forbidden</h1><p>Access Denied: Your company '{comp.name}' account is currently {comp.status}.</p>")
            return view_func(request, *args, **kwargs)
        if is_ajax_or_api:
            return JsonResponse({'status': 'forbidden', 'message': 'Administrator or Seller privileges required.'}, status=403)
        return HttpResponseForbidden("<h1>403 Forbidden</h1><p>Access Denied: Administrator or Seller privileges required.</p>")
    return _wrapped_view


def website_admin_required(view_func):
    """
    Decorator strictly enforcing Website Owner Admin access.
    Sellers and Customers attempting to access Website Owner Admin receive 403 Forbidden Access Denied!
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('login')}?next={urllib.parse.quote(request.path)}")
        if not (is_admin_email(request.user) or is_website_admin(request.user)):
            return HttpResponseForbidden("<h1>403 Forbidden</h1><p>Access Denied: Website Owner Admin privileges required. Sellers and Customers are not permitted.</p>")
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def seller_required(view_func):
    """
    Decorator strictly enforcing Seller / Company Admin access.
    Checks:
    1. Authenticated
    2. Role == ROLE_SELLER and has company
    3. Company Status != Pending (redirect to pending page)
    4. Company Status != Inactive/Suspended/Rejected (403 Forbidden)
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('login')}?next={urllib.parse.quote(request.path)}")
        profile = getattr(request.user, 'profile', None)
        has_seller_role = (profile and profile.role == ROLE_SELLER) or hasattr(request.user, 'company')
        if not has_seller_role or not hasattr(request.user, 'company'):
            return HttpResponseForbidden("<h1>403 Forbidden</h1><p>Access Denied: You must be a registered Seller / Company Admin to access this dashboard.</p>")
        company = request.user.company
        if company.status == Company.STATUS_PENDING:
            return redirect('seller_pending')
        if company.status in [Company.STATUS_INACTIVE, Company.STATUS_SUSPENDED, Company.STATUS_REJECTED]:
            return HttpResponseForbidden(f"<h1>403 Forbidden</h1><p>Access Denied: Your company '{company.name}' account is currently {company.status}. Please contact the Website Owner Admin.</p>")
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def get_active_storefront_products():
    """
    Storefront helper: returns products that are is_active=True and belong to an Active company.
    If a company is Inactive, Suspended, or Pending, its products are excluded.
    """
    return Product.objects.filter(is_active=True).filter(
        Q(company__isnull=True) | Q(company__status=Company.STATUS_ACTIVE)
    )



# Helper function to get or create cart
def _get_cart(request):
    """Retrieve or create user or session cart."""
    if not request.session.session_key:
        request.session.create()

    if request.user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=request.user)
        # Merge session cart if it exists
        session_key = request.session.session_key
        if session_key:
            session_cart = Cart.objects.filter(session_key=session_key).exclude(id=cart.id).first()
            if session_cart:
                for s_item in session_cart.items.all():
                    c_item, created = CartItem.objects.get_or_create(
                        cart=cart,
                        product=s_item.product,
                        selected_size=s_item.selected_size,
                        selected_color=s_item.selected_color
                    )
                    if not created:
                        c_item.quantity += s_item.quantity
                        if c_item.quantity > s_item.product.stock_quantity:
                            c_item.quantity = max(1, s_item.product.stock_quantity)
                    else:
                        c_item.quantity = min(s_item.quantity, s_item.product.stock_quantity)
                    c_item.save()
                session_cart.delete()
        return cart
    else:
        cart, _ = Cart.objects.get_or_create(session_key=request.session.session_key)
        return cart


# ----------------------------------------------------
# 1. HOME & PRODUCT CATALOG VIEWS
# ----------------------------------------------------

def home_view(request):
    """Premium modern e-commerce homepage matching reference design."""
    if request.user.is_authenticated:
        if is_admin_email(request.user) or (hasattr(request.user, 'profile') and request.user.profile.role == ROLE_ADMIN):
            return redirect('website_admin_dashboard')
        elif hasattr(request.user, 'company') or (hasattr(request.user, 'profile') and request.user.profile.role == ROLE_SELLER):
            return redirect('admin_dashboard')

    featured_categories = Category.objects.annotate(
        num_products=Count('products', filter=Q(products__is_active=True))
    ).order_by('-created_at')[:8]

    featured_products = list(
        get_active_storefront_products().order_by('-is_featured', '-created_at')[:8]
    )

    seen_product_ids = set(p.id for p in featured_products)

    # Best sellers: products with highest reviews or ratings (deduplicated from featured)
    best_sellers = list(get_active_storefront_products().exclude(
        id__in=seen_product_ids
    ).annotate(
        num_reviews=Count('reviews'),
        avg_rate=Avg('reviews__rating')
    ).order_by('-num_reviews', '-avg_rate', '-created_at')[:4])

    seen_product_ids.update(p.id for p in best_sellers)

    # New arrivals: freshest items (deduplicated from featured & best sellers)
    new_arrivals = list(get_active_storefront_products().exclude(
        id__in=seen_product_ids
    ).order_by('-created_at')[:4])

    seen_product_ids.update(p.id for p in new_arrivals)

    # Special offers: products with discounted prices
    special_offers = list(get_active_storefront_products().filter(
        discount_price__isnull=False,
        discount_price__lt=F('price')
    )[:8])

    # Recommended products: curated selection (deduplicated from all preceding sections)
    recommended_products = list(get_active_storefront_products().exclude(
        id__in=seen_product_ids
    ).annotate(
        avg_rate=Avg('reviews__rating')
    ).order_by('-avg_rate', 'price')[:4])

    context = {
        'featured_categories': featured_categories,
        'featured_products': featured_products,
        'new_arrivals': new_arrivals,
        'best_sellers': best_sellers,
        'special_offers': special_offers,
        'recommended_products': recommended_products,
    }
    return render(request, 'home.html', context)


def product_list_view(request):
    """
    Product catalog with smart search and dynamic search-scoped filters.
    When a product or term is searched, the available brands and categories in the filter
    sidebar are dynamically scoped to only those products matching the search query.
    """
    queryset = get_active_storefront_products()

    # 1. Search Query
    query = request.GET.get('q', '').strip()
    if query:
        words = [w.strip() for w in query.split() if w.strip()]
        if words:
            q_filter = (
                Q(name__icontains=query) |
                Q(brand__icontains=query) |
                Q(category__name__icontains=query) |
                Q(description__icontains=query)
            )
            for word in words:
                q_filter |= (
                    Q(name__icontains=word) |
                    Q(brand__icontains=word) |
                    Q(category__name__icontains=word) |
                    Q(description__icontains=word)
                )
            queryset = queryset.filter(q_filter)

    # Base search queryset (all products matching the search query before sidebar filters are applied)
    search_base_qs = queryset

    # 2. Category Filter
    category_slug = request.GET.get('category', '').strip()
    selected_category = None
    if category_slug:
        if category_slug == 'home':
            selected_category = Category.objects.filter(slug__in=['home-living', 'home']).first()
        else:
            selected_category = Category.objects.filter(slug=category_slug).first()
        if selected_category:
            queryset = queryset.filter(category=selected_category)

    # Context queryset for brand discovery:
    # If a category is picked, brands within that category for this search.
    # If no category is picked, brands across all search results.
    brand_context_qs = queryset

    # 3. Dynamic Brands: Only brands present in the searched/filtered products!
    brand_counts_qs = (
        brand_context_qs.exclude(brand__isnull=True)
        .exclude(brand='')
        .values('brand')
        .annotate(count=Count('id'))
        .order_by('brand')
    )
    brand_items = [
        {
            'name': item['brand'].strip(),
            'count': item['count']
        }
        for item in brand_counts_qs if item['brand'] and item['brand'].strip()
    ]
    brands = [item['name'] for item in brand_items]

    # 4. Brand Filter Selection (support single and multiple brands)
    selected_brands = request.GET.getlist('brand')
    single_brand = request.GET.get('brand', '').strip()
    if single_brand and single_brand not in selected_brands:
        selected_brands.append(single_brand)
    selected_brands = [b.strip() for b in selected_brands if b.strip()]

    if selected_brands:
        queryset = queryset.filter(brand__in=selected_brands)

    # 5. Dynamic Categories: Only categories related to the searched products!
    if query:
        matching_cat_ids = search_base_qs.values_list('category_id', flat=True).distinct()
        categories = list(Category.objects.filter(id__in=matching_cat_ids).order_by('name'))
        cat_counts = (
            search_base_qs.values('category_id')
            .annotate(cnt=Count('id'))
        )
        cat_cnt_dict = {item['category_id']: item['cnt'] for item in cat_counts}
        for c in categories:
            c.matching_count = cat_cnt_dict.get(c.id, 0)
    else:
        categories = list(Category.objects.all().order_by('name'))
        for c in categories:
            c.matching_count = Product.objects.filter(is_active=True, category=c).count()

    # 6. Price Range Filter
    min_price = request.GET.get('min_price', '').strip()
    max_price = request.GET.get('max_price', '').strip()
    if min_price:
        try:
            queryset = queryset.filter(price__gte=Decimal(min_price))
        except (ValueError, ArithmeticError):
            pass
    if max_price:
        try:
            queryset = queryset.filter(price__lte=Decimal(max_price))
        except (ValueError, ArithmeticError):
            pass

    # 7. Availability Filter
    availability = request.GET.get('availability', '').strip()
    if availability == 'in_stock':
        queryset = queryset.filter(stock_quantity__gt=0)

    # 8. Rating Filter
    rating_filter = request.GET.get('rating', '').strip()
    if rating_filter:
        try:
            min_rate = int(rating_filter)
            queryset = queryset.annotate(avg_r=Avg('reviews__rating')).filter(avg_r__gte=min_rate)
        except ValueError:
            pass

    # 9. Sorting
    sort_by = request.GET.get('sort', 'newest').strip()
    if sort_by == 'price_low':
        queryset = queryset.order_by('price')
    elif sort_by == 'price_high':
        queryset = queryset.order_by('-price')
    elif sort_by == 'rating':
        queryset = queryset.annotate(avg_r=Avg('reviews__rating')).order_by('-avg_r', '-created_at')
    elif sort_by == 'popular':
        queryset = queryset.annotate(rev_cnt=Count('reviews')).order_by('-rev_cnt', '-created_at')
    else:  # newest
        queryset = queryset.order_by('-created_at')

    queryset = queryset.distinct()

    # All store brands for the suggestions section ("எல்லா பிராண்டுகளையும் சஜஷன் பண்ணனும்")
    all_brands_counts_qs = (
        Product.objects.filter(is_active=True)
        .exclude(brand__isnull=True)
        .exclude(brand='')
        .values('brand')
        .annotate(count=Count('id'))
        .order_by('brand')
    )
    all_store_brands = [
        {
            'name': item['brand'].strip(),
            'count': item['count']
        }
        for item in all_brands_counts_qs if item['brand'] and item['brand'].strip()
    ]

    context = {
        'products': queryset,
        'total_results': queryset.count(),
        'query': query,
        'selected_category': selected_category,
        'selected_category_slug': category_slug,
        'selected_brand': selected_brands[0] if selected_brands else '',
        'selected_brands': selected_brands,
        'min_price': min_price,
        'max_price': max_price,
        'availability': availability,
        'rating_filter': rating_filter,
        'sort_by': sort_by,
        'brands': brands,
        'brand_items': brand_items,
        'all_categories': categories,
        'all_store_brands': all_store_brands,
    }
    return render(request, 'products.html', context)


def search_suggest_view(request):
    """
    Live real-time search autocomplete & suggestions API.
    Returns matching products, brands, and categories for the search box dropdown.
    """
    query = request.GET.get('q', '').strip()

    if not query:
        # Return popular searches and top products when user focuses the search box
        trending_brands = list(
            Product.objects.filter(is_active=True)
            .exclude(brand__isnull=True).exclude(brand='')
            .values_list('brand', flat=True).distinct()[:8]
        )
        popular_products = [
            {
                'id': p.id,
                'name': p.name,
                'brand': p.brand or '',
                'price': str(p.price),
                'discount_price': str(p.discount_price) if p.discount_price else None,
                'discount_percent': p.discount_percent,
                'image_url': p.get_image_url,
                'url': reverse('product_detail', kwargs={'slug': p.slug}),
                'category': p.category.name if p.category else '',
            }
            for p in Product.objects.filter(is_active=True).order_by('-created_at')[:4]
        ]
        return JsonResponse({
            'query': '',
            'products': popular_products,
            'brands': trending_brands,
            'total_matches': 0,
            'is_trending': True,
        })

    # Search products matching query
    words = [w.strip() for w in query.split() if w.strip()]
    q_filter = (
        Q(name__icontains=query) |
        Q(brand__icontains=query) |
        Q(category__name__icontains=query) |
        Q(description__icontains=query)
    )
    for word in words:
        q_filter |= (
            Q(name__icontains=word) |
            Q(brand__icontains=word) |
            Q(category__name__icontains=word) |
            Q(description__icontains=word)
        )

    matching_products = get_active_storefront_products().filter(q_filter).distinct()
    total_matches = matching_products.count()

    products_data = []
    for p in matching_products[:6]:
        products_data.append({
            'id': p.id,
            'name': p.name,
            'brand': p.brand or '',
            'price': str(p.price),
            'discount_price': str(p.discount_price) if p.discount_price else None,
            'discount_percent': p.discount_percent,
            'image_url': p.get_image_url,
            'url': reverse('product_detail', kwargs={'slug': p.slug}),
            'category': p.category.name if p.category else '',
        })

    # Matching brands for quick brand filter navigation
    matching_brands = list(
        get_active_storefront_products()
        .filter(Q(brand__icontains=query))
        .exclude(brand__isnull=True).exclude(brand='')
        .values_list('brand', flat=True)
        .distinct()[:5]
    )

    # Matching categories
    matching_categories = list(
        Category.objects.filter(name__icontains=query).values('name', 'slug')[:3]
    )

    return JsonResponse({
        'query': query,
        'products': products_data,
        'brands': matching_brands,
        'categories': matching_categories,
        'total_matches': total_matches,
        'search_url': f"{reverse('product_list')}?q={urllib.parse.quote(query)}",
    })


def category_detail_view(request, slug):
    """Category specific landing page with product grid."""
    if slug == 'home':
        category = Category.objects.filter(slug__in=['home-living', 'home']).first()
        if not category:
            category = get_object_or_404(Category, slug=slug)
    else:
        category = get_object_or_404(Category, slug=slug)
    products = get_active_storefront_products().filter(category=category)

    sort_by = request.GET.get('sort', 'newest')
    if sort_by == 'price_low':
        products = products.order_by('price')
    elif sort_by == 'price_high':
        products = products.order_by('-price')
    else:
        products = products.order_by('-created_at')

    context = {
        'category': category,
        'products': products,
        'total_products': products.count(),
        'sort_by': sort_by,
    }
    return render(request, 'category.html', context)


def product_detail_view(request, slug):
    """Single product view with gallery, specs, rating breakdown and reviews."""
    product = get_object_or_404(get_active_storefront_products(), slug=slug)
    gallery_images = product.images.all()
    
    raw_breakdown = product.get_rating_breakdown()
    rating_breakdown = []
    for star in [5, 4, 3, 2, 1]:
        cnt = raw_breakdown.get('counts', {}).get(star, 0)
        pct = raw_breakdown.get('percentages', {}).get(star, 0)
        rating_breakdown.append({
            'stars': star,
            'review_num': cnt,
            'percent': pct,
        })

    reviews = product.reviews.select_related('user').order_by('-created_at')
    
    # Related products from same category
    related_products = Product.objects.filter(
        category=product.category,
        is_active=True
    ).exclude(id=product.id).distinct()[:4]

    # User review check
    user_review = None
    if request.user.is_authenticated:
        user_review = product.reviews.filter(user=request.user).first()

    review_form = ReviewForm(instance=user_review) if user_review else ReviewForm()

    is_wishlisted = False
    if request.user.is_authenticated:
        is_wishlisted = Wishlist.objects.filter(user=request.user, product=product).exists()

    # Product Variant Options (Size & Color) with per-colour images, SKU, stock & price
    variants = list(product.variants.prefetch_related('images').all())
    sizes = list(dict.fromkeys(v.size for v in variants if v.size))
    colors = list(dict.fromkeys(v.color for v in variants if v.color))

    color_variants = []
    seen_colors = set()
    # Sort so explicit Default Colour Variant appears first, preserving insertion order otherwise
    ordered_variants = sorted(variants, key=lambda v: (0 if v.is_default else 1, v.id))
    for v in ordered_variants:
        if v.color and v.color.lower() not in seen_colors:
            seen_colors.add(v.color.lower())
            own_img_urls = v.get_all_image_urls
            has_own_images = len(own_img_urls) > 0
            primary_img_url = own_img_urls[0] if has_own_images else product.get_image_url
            var_stock = v.stock_quantity if v.stock_quantity is not None else product.stock_quantity
            var_price = v.price if (v.price is not None and v.price > 0) else product.effective_price
            var_sku = v.sku.strip() if v.sku else (product.sku or f"BY-{product.id:06d}")
            color_variants.append({
                'id': v.id,
                'name': v.color,
                'hex': v.get_color_hex,
                'image_url': primary_img_url,
                'images': [
                    {'url': u, 'caption': f"{product.name} - {v.color}"}
                    for u in own_img_urls
                ],
                'has_own_images': has_own_images,
                'sku': var_sku,
                'stock_quantity': max(0, int(var_stock)),
                'has_own_stock': v.stock_quantity is not None,
                'price': float(var_price),
                'has_own_price': (v.price is not None and v.price > 0),
                'effective_price_formatted': inr(var_price),
                'is_default': bool(v.is_default),
            })

    active_color_variant = color_variants[0] if color_variants else None

    # Delivery estimation default (e.g. from user profile or session)
    user_pincode = ''
    if request.user.is_authenticated and hasattr(request.user, 'profile'):
        user_pincode = request.user.profile.pincode or ''
    if not user_pincode:
        user_pincode = request.session.get('delivery_pincode', '')

    # Assemble unique gallery display images
    # If the active colour variant has its own uploaded images, show ONLY that colour's images
    # (never mix one colour's images with another colour).
    display_images = []
    if active_color_variant and active_color_variant['has_own_images']:
        initial_main_image = active_color_variant['image_url']
        for idx, img_item in enumerate(active_color_variant['images']):
            display_images.append({
                'url': img_item['url'],
                'caption': img_item['caption'],
                'is_primary': (idx == 0),
            })
    else:
        initial_main_image = product.get_image_url
        seen_urls = set()

        for img in gallery_images:
            url = img.get_url
            if url and url not in seen_urls:
                seen_urls.add(url)
                display_images.append({'url': url, 'caption': img.caption or product.name, 'is_primary': img.is_primary})

        primary_url = product.get_image_url
        if primary_url and primary_url not in seen_urls:
            display_images.insert(0, {'url': primary_url, 'caption': product.name, 'is_primary': True})
            seen_urls.add(primary_url)

        # Legacy variants with distinct image URLs (only when no colour-specific galleries are active)
        if not any(cv['has_own_images'] for cv in color_variants):
            for cv in color_variants:
                if cv.get('image_url') and cv['image_url'] not in seen_urls and cv['image_url'] != '/static/images/placeholder.svg':
                    seen_urls.add(cv['image_url'])
                    display_images.append({'url': cv['image_url'], 'caption': f"{product.name} - {cv['name']}", 'is_primary': False})

    initial_stock_quantity = active_color_variant['stock_quantity'] if active_color_variant else product.stock_quantity
    initial_sku = active_color_variant['sku'] if active_color_variant else (product.sku or f"BY-{product.id:06d}")
    initial_price_formatted = active_color_variant['effective_price_formatted'] if active_color_variant else inr(product.effective_price)
    any_stock_available = (
        product.stock_quantity > 0
        or any(cv['stock_quantity'] > 0 for cv in color_variants)
    )

    # Dynamic product-specific specifications (e.g. OS, Processor, RAM, GPU, In The Box, etc.)
    product_specs = product.get_specifications
    spec_keys_lower = {s['key'].strip().lower() for s in product_specs}

    context = {
        'product': product,
        'gallery_images': gallery_images,
        'display_images': display_images,
        'initial_main_image': initial_main_image,
        'initial_stock_quantity': initial_stock_quantity,
        'initial_sku': initial_sku,
        'initial_price_formatted': initial_price_formatted,
        'any_stock_available': any_stock_available,
        'active_color_variant': active_color_variant,
        'color_variants_json': json.dumps(color_variants),
        'product_specs': product_specs,
        'has_brand_spec': 'brand' in spec_keys_lower,
        'has_category_spec': 'category' in spec_keys_lower,
        'has_material_spec': any(k in spec_keys_lower for k in ('material', 'material / finish', 'fabric / material')),
        'has_sku_spec': any(k in spec_keys_lower for k in ('sku', 'sku identifier')),
        'has_authenticity_spec': 'authenticity' in spec_keys_lower,
        'has_warranty_spec': 'warranty' in spec_keys_lower,
        'rating_breakdown': rating_breakdown,
        'reviews': reviews,
        'user_review': user_review,
        'review_form': review_form,
        'related_products': related_products,
        'is_wishlisted': is_wishlisted,
        'variants': variants,
        'sizes': sizes,
        'colors': colors,
        'color_variants': color_variants,
        'user_pincode': user_pincode,
    }
    return render(request, 'product_detail.html', context)


def _extract_specifications_from_post(request):
    """Extract ordered key/value product specifications submitted from Add/Edit Product forms."""
    keys = request.POST.getlist('spec_key[]')
    vals = request.POST.getlist('spec_value[]')
    specs = []
    for k, v in zip(keys, vals):
        ks = str(k).strip()
        vs = str(v).strip()
        if ks and vs:
            specs.append({'key': ks, 'value': vs})
    return json.dumps(specs) if specs else ''


def _serialize_colour_variants_for_editor(product):
    """Serialize existing colour variants and their individual uploaded images for Edit Product forms."""
    items = []
    seen_colors = set()
    ordered = sorted(
        product.variants.prefetch_related('images').exclude(color=''),
        key=lambda v: (0 if v.is_default else 1, v.id),
    )
    for v in ordered:
        c_key = v.color.strip().lower()
        if not c_key or c_key in seen_colors:
            continue
        seen_colors.add(c_key)
        saved_imgs = []
        for vimg in v.images.all():
            url = vimg.get_url
            if url:
                saved_imgs.append({'id': vimg.id, 'url': url})
        if not saved_imgs and v.image_url and v.image_url != '/static/images/placeholder.svg':
            saved_imgs.append({'id': None, 'url': v.image_url})
        items.append({
            'id': v.id,
            'color': v.color,
            'color_code': v.get_color_hex,
            'sku': v.sku or '',
            'stock_quantity': '' if v.stock_quantity is None else v.stock_quantity,
            'price': '' if v.price is None else str(v.price),
            'is_default': bool(v.is_default),
            'images': saved_imgs,
        })
    return json.dumps(items)


def _user_can_manage_product(user, product):
    """Verify server-side ownership: Admins manage all; Sellers manage only their own company's products."""
    if not user or not user.is_authenticated:
        return False
    if is_admin_email(user) or is_website_admin(user):
        return True
    if hasattr(user, 'company') and product and product.company_id == user.company.id:
        return True
    return False


def _save_ai_3d_model_from_post(request, product):
    """
    Persist Enable AI 3D Model toggle, generated GLB file/URL, generation status,
    and Admin Approval status safely onto the Product without affecting existing fields.
    """
    if request.POST.get('ai_3d_editor_present') != '1':
        return

    enable_3d = request.POST.get('enable_3d_model') in ('true', '1', 'on')
    clear_model = request.POST.get('ai_3d_clear_model') in ('true', '1', 'on')
    approved_req = request.POST.get('model_3d_approved') in ('true', '1', 'on')
    job_id = (request.POST.get('ai_3d_job_id') or '').strip()

    if clear_model:
        if product.model_3d_file:
            try:
                product.model_3d_file.delete(save=False)
            except Exception:
                pass
            product.model_3d_file = None
        product.model_3d_url = ''
        product.model_3d_status = 'idle'
        product.model_3d_approved = False
        product.model_3d_provider = ''
        product.model_3d_task_id = ''
        product.model_3d_error = ''
    elif job_id:
        job = Product3DJob.objects.filter(job_id=job_id).first()
        if job and (
            is_admin_email(request.user)
            or is_website_admin(request.user)
            or job.created_by_id == request.user.id
            or (job.product_id == product.id)
        ):
            job.product = product
            job.save(update_fields=['product', 'updated_at'])
            product.model_3d_status = job.status
            product.model_3d_provider = job.provider
            product.model_3d_task_id = job.external_task_id
            product.model_3d_error = job.error_message
            if job.status == 'succeeded':
                if job.glb_file:
                    product.model_3d_file = job.glb_file
                if job.get_glb_url:
                    product.model_3d_url = job.get_glb_url

    product.enable_3d_model = enable_3d
    # Strict backend enforcement: can only be approved when enabled, succeeded, and a real GLB URL exists
    product.model_3d_approved = bool(
        approved_req
        and product.enable_3d_model
        and product.model_3d_status == 'succeeded'
        and product.get_3d_model_url
    )
    product.save(update_fields=[
        'enable_3d_model',
        'model_3d_file',
        'model_3d_url',
        'model_3d_status',
        'model_3d_approved',
        'model_3d_provider',
        'model_3d_task_id',
        'model_3d_error',
        'updated_at',
    ])


def _cleanup_product_3d_files(product):
    """Safely remove stored GLB files when a product is permanently deleted."""
    if product.model_3d_file:
        try:
            product.model_3d_file.delete(save=False)
        except Exception as e:
            logger.warning(f"Error removing product 3D GLB file: {e}")
    for job in product.ai_3d_jobs.all():
        if job.glb_file:
            try:
                job.glb_file.delete(save=False)
            except Exception as e:
                logger.warning(f"Error removing job 3D GLB file: {e}")
        job.delete()



def _save_colour_variants_from_post(request, product, is_edit=False):
    """
    Save individual Product Colour Variants and colour-wise uploaded images.
    Returns True if colour variants were managed/submitted, False if none were entered
    (allowing legacy comma-separated variant flows to work untouched).
    """
    if request.POST.get('cv_editor_present') != '1':
        return False

    raw_indices = request.POST.getlist('cv_indices[]')
    default_idx = request.POST.get('cv_default_index', '').strip()

    # Handle explicit deletion of previously saved variant images on Edit
    remove_img_ids = [
        int(x) for x in request.POST.getlist('cv_remove_image_ids[]')
        if str(x).isdigit()
    ]
    if remove_img_ids:
        for vimg in ProductVariantImage.objects.filter(id__in=remove_img_ids, variant__product=product):
            if vimg.image:
                try:
                    vimg.image.delete(save=False)
                except Exception as err:
                    logger.warning(f"Variant image cleanup warning: {err}")
            vimg.delete()

    valid_rows = []
    for idx in raw_indices:
        color_name = request.POST.get(f'cv_color_name_{idx}', '').strip()
        if not color_name:
            continue
        valid_rows.append(idx)

    # On Add Product: if no colour variants were entered, do nothing so existing process works identically
    if not valid_rows:
        if is_edit:
            # Remove colour variants explicitly deleted by the admin on Edit (keep size-only variants intact)
            for old_v in product.variants.exclude(color=''):
                for vimg in old_v.images.all():
                    if vimg.image:
                        try:
                            vimg.image.delete(save=False)
                        except Exception:
                            pass
                old_v.delete()
        return False

    if default_idx not in valid_rows:
        default_idx = valid_rows[0]

    kept_variant_ids = []
    default_primary_url = ''
    total_variant_stock = 0
    has_any_variant_stock = False

    for idx in valid_rows:
        color_name = request.POST.get(f'cv_color_name_{idx}', '').strip()
        color_code = request.POST.get(f'cv_color_code_{idx}', '').strip()
        sku_val = request.POST.get(f'cv_sku_{idx}', '').strip()
        stock_raw = request.POST.get(f'cv_stock_{idx}', '').strip()
        price_raw = request.POST.get(f'cv_price_{idx}', '').strip()
        is_def = (idx == default_idx)

        parsed_stock = None
        if stock_raw != '':
            stock_clean = re.sub(r'[^\d]', '', stock_raw)
            if stock_clean != '':
                try:
                    parsed_stock = int(stock_clean)
                    total_variant_stock += parsed_stock
                    has_any_variant_stock = True
                except (ValueError, TypeError):
                    parsed_stock = None

        parsed_price = None
        if price_raw != '':
            price_clean = re.sub(r'[^\d.]', '', price_raw)
            if price_clean != '':
                try:
                    p_dec = Decimal(price_clean)
                    if p_dec > 0:
                        parsed_price = p_dec
                except Exception:
                    parsed_price = None

        cv_id_raw = request.POST.get(f'cv_id_{idx}', '').strip()
        variant = None
        if is_edit and cv_id_raw.isdigit():
            variant = product.variants.filter(id=int(cv_id_raw)).first()

        if variant:
            variant.color = color_name
            variant.color_code = color_code
            variant.sku = sku_val
            variant.stock_quantity = parsed_stock
            variant.price = parsed_price
            variant.is_default = is_def
            variant.save()
        else:
            variant = ProductVariant.objects.create(
                product=product,
                size='',
                color=color_name,
                color_code=color_code,
                sku=sku_val,
                stock_quantity=parsed_stock,
                price=parsed_price,
                is_default=is_def,
            )

        kept_variant_ids.append(variant.id)

        # Save all newly uploaded images strictly for THIS colour variant
        uploaded_files = request.FILES.getlist(f'cv_images_{idx}')
        existing_count = variant.images.count()
        for f_idx, img_file in enumerate(uploaded_files):
            try:
                vimg = ProductVariantImage.objects.create(
                    variant=variant,
                    image=img_file,
                    is_primary=(existing_count == 0 and f_idx == 0),
                    sort_order=existing_count + f_idx,
                )
                if vimg.image:
                    vimg.image_url = vimg.image.url
                    vimg.save(update_fields=['image_url'])
            except Exception as err:
                logger.warning(f"Colour variant image upload warning ({color_name}): {err}")

        # Ensure primary image flag & sync variant.image_url to this colour's primary image
        first_vimg = variant.images.first()
        if first_vimg:
            if not variant.images.filter(is_primary=True).exists():
                first_vimg.is_primary = True
                first_vimg.save(update_fields=['is_primary'])
            variant.image_url = first_vimg.get_url
            variant.save(update_fields=['image_url'])
        elif remove_img_ids and variant.image_url:
            # All uploaded images for this variant were removed
            variant.image_url = ''
            variant.save(update_fields=['image_url'])

        if is_def and variant.get_primary_image_url:
            default_primary_url = variant.get_primary_image_url

    # On Edit: remove colour variants that were deleted in the UI (keep size-only variants untouched)
    if is_edit:
        for old_v in product.variants.exclude(color='').exclude(id__in=kept_variant_ids):
            for vimg in old_v.images.all():
                if vimg.image:
                    try:
                        vimg.image.delete(save=False)
                    except Exception:
                        pass
            old_v.delete()

    # If product has no general cover image uploaded, use Default Colour Variant's image as product cover
    updated_fields = []
    if default_primary_url and (not product.image_url or product.image_url == '/static/images/placeholder.svg') and not product.images.exists():
        product.image_url = default_primary_url
        updated_fields.append('image_url')
    if has_any_variant_stock and product.stock_quantity == 0 and total_variant_stock > 0:
        product.stock_quantity = total_variant_stock
        updated_fields.append('stock_quantity')
    if updated_fields:
        product.save(update_fields=updated_fields)

    return True


# ----------------------------------------------------
# 2. AUTHENTICATION (EMAIL + OTP PASSWORDLESS FLOW)
# ----------------------------------------------------

def _redirect_authenticated_user(request, user, next_url=''):
    """
    Centralized server-side role-based redirect after authentication.
    Confirms user role strictly from the database:
    - Website Owner Admin -> 'website_admin_dashboard'
    - Registered Company Owner / Seller Admin -> 'admin_dashboard' (or 'seller_pending')
    - Customer -> safe 'next_url' or 'home'
    """
    profile, _ = UserProfile.objects.get_or_create(user=user)
    if is_admin_email(user) or profile.role == ROLE_ADMIN or user.is_superuser:
        return redirect('website_admin_dashboard')

    company = getattr(user, 'company', None)
    if company is None and user.email:
        company = Company.objects.filter(email__iexact=user.email).first()

    if company is not None or profile.role == ROLE_SELLER:
        if company and company.status == Company.STATUS_PENDING:
            return redirect('seller_pending')
        elif company and company.status in [Company.STATUS_INACTIVE, Company.STATUS_SUSPENDED, Company.STATUS_REJECTED]:
            logout(request)
            messages.error(request, f"Access Denied: Your company '{company.name}' account is currently {company.status}. Please contact the Website Owner Admin.")
            return redirect('login')
        return redirect('admin_dashboard')

    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect('home')


def _issue_and_send_otp(request, email, is_resend=False):
    """
    Generate a cryptographically secure 6-digit OTP, store it in EmailOTP with
    10-minute expiry & 5-attempt lockout, and send via configured Django email backend.
    """
    email = email.strip().lower()
    otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
    expires_at = timezone.now() + timedelta(minutes=10)

    EmailOTP.objects.filter(email=email, is_verified=False).delete()
    EmailOTP.objects.create(
        email=email,
        otp=otp_code,
        expires_at=expires_at,
        attempts=0,
    )

    request.session['otp_email'] = email
    request.session['otp_resend_time'] = (timezone.now() + timedelta(seconds=60)).timestamp()

    is_smtp = bool(getattr(settings, 'EMAIL_HOST_USER', '') and getattr(settings, 'EMAIL_HOST_PASSWORD', ''))
    email_sent = False
    subject = 'Your New BUYORA Verification Code' if is_resend else 'BUYORA Verification Code'
    body = (
        f'Your BUYORA verification code is {otp_code}. '
        f'It is valid for 10 minutes. Never share this code with anyone.'
    )
    try:
        send_mail(
            subject=subject,
            message=body,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'BUYORA <noreply@buyora.com>'),
            recipient_list=[email],
            fail_silently=False,
        )
        email_sent = True
    except Exception as e:
        logger.warning(f"Error sending OTP email to {email}: {e}")

    if is_smtp and email_sent:
        if is_resend:
            messages.success(request, f"A fresh 6-digit OTP has been sent to {email}.")
        else:
            messages.success(request, f"A 6-digit OTP has been sent to your email ({email}).")
    elif settings.DEBUG:
        request.session['dev_otp'] = otp_code
        messages.info(request, f"Dev Mode (SMTP not configured): Your 6-digit OTP is {otp_code}")


@csrf_exempt
def login_view(request):
    """
    Passwordless Email + 6-Digit OTP Login for all 3 Roles:
    - Customer: Any email (registered or brand new) -> receives OTP -> opens Customer Storefront.
    - Company Owner / Seller Admin: Registered company email -> receives OTP -> confirmed as Seller -> opens Company Admin Dashboard.
    - Website Owner Admin: Configured admin email -> receives OTP -> opens Website Owner Admin Dashboard.
    """
    if request.user.is_authenticated:
        return _redirect_authenticated_user(request, request.user)

    enable_google_login = getattr(settings, 'ENABLE_GOOGLE_LOGIN', True)
    google_configured = bool(getattr(settings, 'GOOGLE_CLIENT_ID', '').strip())

    if request.method == 'POST':
        email = (request.POST.get('email', '') or request.POST.get('login_id', '')).strip().lower()

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, 'Please enter a valid email address.')
            return render(request, 'login.html', {
                'email': email,
                'enable_google_login': enable_google_login,
                'google_configured': google_configured,
            })

        # Server-side rate limit: if an active unverified OTP was sent within the last 60s,
        # reuse it instead of spamming email dispatch.
        recent_otp = EmailOTP.objects.filter(email=email, is_verified=False).order_by('-created_at').first()
        if recent_otp and not recent_otp.is_expired() and not recent_otp.can_resend(cooldown_seconds=60):
            request.session['otp_email'] = email
            seconds_passed = int((timezone.now() - recent_otp.created_at).total_seconds())
            cooldown_left = max(1, 60 - seconds_passed)
            request.session['otp_resend_time'] = (timezone.now() + timedelta(seconds=cooldown_left)).timestamp()
            messages.info(request, f"An active OTP was recently sent to {email}. Please enter it below.")
        else:
            _issue_and_send_otp(request, email, is_resend=False)

        next_param = request.GET.get('next', '').strip()
        redirect_url = reverse('verify_otp')
        if next_param:
            redirect_url += f"?next={urllib.parse.quote(next_param)}"
        return redirect(redirect_url)

    return render(request, 'login.html', {
        'enable_google_login': enable_google_login,
        'google_configured': google_configured,
    })


@csrf_exempt
def verify_otp_view(request):
    """
    Step 2: User enters the 6-digit OTP to verify email ownership and sign in.
    - Verifies active OTP existence, 10-minute expiration, 5-attempt limit, and constant-time digest match.
    - Confirms account role strictly from the database:
        1. Website Owner Admin -> Website Owner Admin Dashboard
        2. Registered Company Owner / Seller Admin -> Seller Company Admin Dashboard (or Pending Approval)
        3. Customer (existing or brand-new email auto-created without registration) -> Storefront Home
    """
    if request.user.is_authenticated:
        return _redirect_authenticated_user(request, request.user)

    email = (request.session.get('otp_email') or '').strip().lower()
    if not email:
        messages.error(request, 'Please enter your email address first.')
        return redirect('login')

    otp_record = EmailOTP.objects.filter(email=email, is_verified=False).order_by('-created_at').first()

    # Pass dev_otp to template ONLY when DEBUG=True and SMTP is NOT configured
    is_smtp = bool(getattr(settings, 'EMAIL_HOST_USER', '') and getattr(settings, 'EMAIL_HOST_PASSWORD', ''))
    dev_otp = None
    if settings.DEBUG and not is_smtp and otp_record and not otp_record.is_expired():
        dev_otp = otp_record.otp

    if request.method == 'POST':
        entered_otp = request.POST.get('otp', '').strip()
        if not entered_otp:
            entered_otp = "".join(request.POST.get(f'otp_{i}', '') for i in range(1, 7)).strip()

        # 1. Check whether active OTP exists
        if not otp_record:
            messages.error(request, 'No active OTP found. Please request a new verification code.')
            return redirect('login')

        # 2. Check expiration
        if otp_record.is_expired():
            messages.error(request, 'This OTP has expired. Please request a new code.')
            otp_record.delete()
            resend_timestamp = request.session.get('otp_resend_time', 0)
            cooldown_left = max(0, int(resend_timestamp - timezone.now().timestamp()))
            return render(request, 'otp.html', {
                'email': email,
                'cooldown_left': cooldown_left,
                'attempts_made': 0,
                'dev_otp': None,
                'is_expired': True,
                'debug': settings.DEBUG,
            })

        # 3. Check attempt limit
        if otp_record.has_exceeded_attempts():
            messages.error(request, 'Maximum verification attempts exceeded. Please request a new OTP.')
            otp_record.delete()
            return redirect('login')

        # 4. Constant-time comparison against stored 6-digit OTP
        if len(entered_otp) == 6 and secrets.compare_digest(entered_otp, otp_record.otp):
            otp_record.is_verified = True
            otp_record.save(update_fields=['is_verified'])

            admin_email = getattr(settings, 'NEXORA_ADMIN_EMAIL', 'nexora46@gmail.com').strip().lower()

            # Look up existing registered account FIRST (matches Website Admin, Seller/Company Owner, or returning Customer)
            registered_company = Company.objects.filter(email__iexact=email).select_related('seller_user').first()
            user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).order_by('id').first()
            if user is None and registered_company and registered_company.seller_user:
                user = registered_company.seller_user

            created = False
            if user is None:
                # Brand-new Customer email: automatically create passwordless Customer account (no registration needed)
                user = User(username=email, email=email)
                user.set_unusable_password()
                user.save()
                created = True
            else:
                if (user.email or '').strip().lower() != email:
                    user.email = email

            profile, _ = UserProfile.objects.get_or_create(user=user)
            company = getattr(user, 'company', None) or registered_company

            # Strict Database Role Confirmation:
            is_owner_admin = (
                email == admin_email
                or profile.role == ROLE_ADMIN
                or user.is_superuser
            )
            is_registered_seller = (
                not is_owner_admin
                and (company is not None or profile.role == ROLE_SELLER)
            )

            if is_owner_admin:
                user.is_staff = True
                user.is_superuser = True
                if not user.first_name:
                    user.first_name = 'Admin'
                user.save()
                if profile.role != ROLE_ADMIN:
                    profile.role = ROLE_ADMIN
                    profile.save(update_fields=['role'])
            elif is_registered_seller:
                # Confirmed Company Owner / Seller Admin (NOT a Customer)
                if user.is_staff or user.is_superuser:
                    user.is_staff = False
                    user.is_superuser = False
                user.save()
                if profile.role != ROLE_SELLER:
                    profile.role = ROLE_SELLER
                    profile.save(update_fields=['role'])
                if company and company.seller_user_id != user.id:
                    company.seller_user = user
                    company.save(update_fields=['seller_user'])
            else:
                # Customer Account
                if user.is_staff or user.is_superuser:
                    user.is_staff = False
                    user.is_superuser = False
                user.save()
                if created or not profile.role:
                    profile.role = ROLE_CUSTOMER
                    profile.save(update_fields=['role'])

            # Preserve anonymous guest cart before Django login cycles session key
            old_session_key = request.session.session_key

            # Authenticate user session
            login(request, user)

            # Merge guest cart into authenticated user cart
            if old_session_key:
                old_cart = Cart.objects.filter(session_key=old_session_key).first()
                if old_cart:
                    user_cart, _ = Cart.objects.get_or_create(user=user)
                    for s_item in old_cart.items.all():
                        c_item, created_item = CartItem.objects.get_or_create(
                            cart=user_cart,
                            product=s_item.product,
                            selected_size=s_item.selected_size,
                            selected_color=s_item.selected_color
                        )
                        if not created_item:
                            c_item.quantity += s_item.quantity
                        else:
                            c_item.quantity = s_item.quantity
                        c_item.save()
                    old_cart.delete()

            # Merge guest session wishlist into user wishlist
            session_wishlist = request.session.get('wishlist', [])
            if session_wishlist:
                for pid in session_wishlist:
                    try:
                        p = Product.objects.get(id=pid, is_active=True)
                        Wishlist.objects.get_or_create(user=user, product=p)
                    except Product.DoesNotExist:
                        pass
                request.session['wishlist'] = []

            # Clean temporary OTP session state
            request.session.pop('otp_email', None)
            request.session.pop('dev_otp', None)
            request.session.pop('otp_resend_time', None)

            # Role-Based Confirmation & Redirect:
            next_param = request.GET.get('next', '').strip()
            if is_owner_admin:
                messages.success(request, f"Welcome back, Website Owner Admin! Signed in as {user.email}.")
                return redirect('website_admin_dashboard')
            elif is_registered_seller:
                if company and company.status == Company.STATUS_PENDING:
                    messages.info(request, f"Confirmed Seller Account ({company.name}). Your registration is pending approval.")
                    return redirect('seller_pending')
                elif company and company.status in [Company.STATUS_INACTIVE, Company.STATUS_SUSPENDED, Company.STATUS_REJECTED]:
                    logout(request)
                    messages.error(request, f"Access Denied: Your company '{company.name}' account is currently {company.status}.")
                    return redirect('login')
                else:
                    owner = company.owner_name if company else (user.first_name or user.email)
                    c_name = company.name if company else 'Company'
                    messages.success(request, f"Welcome back, {owner}! Confirmed Company Owner / Seller Admin for {c_name}.")
                    return redirect('admin_dashboard')
            else:
                messages.success(request, f"Welcome to BUYORA, {user.first_name or user.email}!")
                return _redirect_authenticated_user(request, user, next_url=next_param)
        else:
            otp_record.attempts += 1
            otp_record.save(update_fields=['attempts'])
            remaining = 5 - otp_record.attempts
            if remaining > 0:
                messages.error(request, f"Incorrect verification code. {remaining} attempt{'s' if remaining != 1 else ''} remaining.")
            else:
                messages.error(request, 'Maximum attempts reached. Please request a new OTP.')
                otp_record.delete()
                return redirect('login')

    resend_timestamp = request.session.get('otp_resend_time', 0)
    current_timestamp = timezone.now().timestamp()
    cooldown_left = max(0, int(resend_timestamp - current_timestamp))

    context = {
        'email': email,
        'cooldown_left': cooldown_left,
        'attempts_made': otp_record.attempts if otp_record else 0,
        'dev_otp': dev_otp,
        'debug': settings.DEBUG,
    }
    return render(request, 'otp.html', context)


@csrf_exempt
def resend_otp_view(request):
    """
    Resends a fresh 6-digit OTP to the stored session email.
    Enforces 60-second cooldown on both session and database OTP record.
    """
    email = (request.session.get('otp_email') or '').strip().lower()
    if not email:
        messages.error(request, 'Session expired. Please enter your email again.')
        return redirect('login')

    resend_timestamp = request.session.get('otp_resend_time', 0)
    current_timestamp = timezone.now().timestamp()

    latest_otp = EmailOTP.objects.filter(email=email, is_verified=False).order_by('-created_at').first()
    if current_timestamp < resend_timestamp or (latest_otp and not latest_otp.can_resend(cooldown_seconds=60)):
        remaining = max(1, int(resend_timestamp - current_timestamp))
        if latest_otp and not latest_otp.can_resend(cooldown_seconds=60):
            db_remaining = max(1, int(60 - (timezone.now() - latest_otp.created_at).total_seconds()))
            remaining = max(remaining, db_remaining)
        messages.warning(request, f"Please wait {remaining} seconds before requesting a new code.")
        return redirect('verify_otp')

    _issue_and_send_otp(request, email, is_resend=True)
    return redirect('verify_otp')


@csrf_exempt
def forgot_password_view(request):
    """
    Forgot Password view:
    Allows user (Customer, Seller Admin, or Owner) to request a password reset
    using Email, Seller ID, or Phone.
    Sends a 6-digit OTP to the registered email and routes to reset_password.
    """
    if request.user.is_authenticated:
        return redirect('home')

    if request.method == 'POST':
        identifier = request.POST.get('identifier', '').strip()
        if not identifier:
            messages.error(request, 'Please enter your registered Email, Phone, or Seller ID.')
            return render(request, 'forgot_password.html')

        user = None
        # Exact email or username
        user = User.objects.filter(Q(username__iexact=identifier) | Q(email__iexact=identifier)).first()

        # Prefix matching
        if not user and '@' not in identifier:
            user = User.objects.filter(Q(username__istartswith=f"{identifier}@") | Q(email__istartswith=f"{identifier}@")).first()

        # Seller ID
        if not user:
            clean_sid = re.sub(r'[^a-zA-Z0-9]', '', identifier).upper()
            comp = Company.objects.filter(Q(seller_id__iexact=identifier) | Q(seller_id__iexact=clean_sid)).first()
            if not comp and clean_sid.isdigit():
                comp = Company.objects.filter(seller_id__iexact=f"SELLER{int(clean_sid):03d}").first()
            if comp and comp.seller_user:
                user = comp.seller_user

        # Phone matching
        if not user:
            clean_phone = re.sub(r'\D', '', identifier)
            if len(clean_phone) >= 10:
                last10 = clean_phone[-10:]
                prof = UserProfile.objects.filter(Q(phone__endswith=last10) | Q(phone__iexact=clean_phone)).first()
                if prof:
                    user = prof.user
                else:
                    comp = Company.objects.filter(Q(phone__endswith=last10) | Q(phone__iexact=clean_phone)).first()
                    if comp and comp.seller_user:
                        user = comp.seller_user

        if not user or not user.email:
            messages.error(request, 'No registered account found with that identifier. Please verify your details.')
            return render(request, 'forgot_password.html', {'identifier': identifier})

        # Generate 6-digit OTP
        email = user.email.lower()
        otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
        expires_at = timezone.now() + timedelta(minutes=15)

        EmailOTP.objects.filter(email=email, is_verified=False).delete()
        EmailOTP.objects.create(
            email=email,
            otp=otp_code,
            expires_at=expires_at,
            attempts=0
        )

        request.session['reset_email'] = email
        request.session['reset_user_id'] = user.id

        is_smtp = bool(getattr(settings, 'EMAIL_HOST_USER', '') and getattr(settings, 'EMAIL_HOST_PASSWORD', ''))
        try:
            send_mail(
                subject='BUYORA Password Reset Verification Code',
                message=f'Your BUYORA password reset code is {otp_code}. Valid for 15 minutes.',
                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'BUYORA <noreply@buyora.com>'),
                recipient_list=[email],
                fail_silently=False,
            )
        except Exception as e:
            logger.warning(f"Error sending password reset email: {e}")

        if not is_smtp or settings.DEBUG:
            request.session['dev_reset_otp'] = otp_code

        messages.success(request, f"A 6-digit password reset verification code has been sent to {email}.")
        return redirect('reset_password')

    return render(request, 'forgot_password.html')


@csrf_exempt
def reset_password_view(request):
    """
    Reset Password view:
    Validates 6-digit verification code and updates account password.
    """
    if request.user.is_authenticated:
        return redirect('home')

    email = request.session.get('reset_email')
    user_id = request.session.get('reset_user_id')

    if not email or not user_id:
        messages.error(request, 'Session expired. Please request a new password reset code.')
        return redirect('forgot_password')

    dev_otp = request.session.get('dev_reset_otp') if settings.DEBUG else None

    if request.method == 'POST':
        otp = request.POST.get('otp', '').strip()
        new_password = request.POST.get('new_password', '').strip()
        confirm_password = request.POST.get('confirm_password', '').strip()

        if not otp:
            messages.error(request, 'Please enter the 6-digit verification code.')
            return render(request, 'reset_password.html', {'email': email, 'dev_otp': dev_otp})

        if not new_password:
            messages.error(request, 'Please enter a new password.')
            return render(request, 'reset_password.html', {'email': email, 'dev_otp': dev_otp})

        if len(new_password) < 6:
            messages.error(request, 'Password must be at least 6 characters long.')
            return render(request, 'reset_password.html', {'email': email, 'dev_otp': dev_otp})

        if new_password != confirm_password:
            messages.error(request, 'New passwords do not match. Please re-enter.')
            return render(request, 'reset_password.html', {'email': email, 'dev_otp': dev_otp})

        otp_record = EmailOTP.objects.filter(email=email, is_verified=False).order_by('-created_at').first()
        if not otp_record or otp_record.is_expired():
            messages.error(request, 'The verification code has expired. Please request a new code.')
            return redirect('forgot_password')

        if otp != otp_record.otp:
            otp_record.attempts += 1
            otp_record.save()
            messages.error(request, f'Incorrect verification code. Attempts: {otp_record.attempts}/5.')
            return render(request, 'reset_password.html', {'email': email, 'dev_otp': dev_otp})

        try:
            target_user = User.objects.get(id=user_id)
            target_user.set_password(new_password)
            target_user.save()

            otp_record.is_verified = True
            otp_record.save()

            request.session.pop('reset_email', None)
            request.session.pop('reset_user_id', None)
            request.session.pop('dev_reset_otp', None)

            messages.success(request, 'Your password has been successfully reset! You can now log in with your new password.')
            return redirect('login')
        except User.DoesNotExist:
            messages.error(request, 'Account not found.')
            return redirect('login')

    return render(request, 'reset_password.html', {
        'email': email,
        'dev_otp': dev_otp,
    })


def _get_google_redirect_uri(request):
    """
    Build the exact Google OAuth redirect URI.
    Uses APP_URL from environment when configured (required behind proxies/AI Studio),
    falling back to request.build_absolute_uri only if APP_URL is unset.
    """
    app_url = (os.environ.get('APP_URL') or '').strip().rstrip('/')
    callback_path = reverse('google_callback')
    if app_url and (app_url.startswith('https://') or app_url.startswith('http://')):
        return f"{app_url}{callback_path}"
    return request.build_absolute_uri(callback_path)


def _build_google_authorize_url(request, next_url=''):
    """
    Generate Google's OAuth 2.0 authorization URL with an HMAC-signed state token
    so CSRF state validation works reliably across popup and iframe contexts.
    """
    google_client_id = (getattr(settings, 'GOOGLE_CLIENT_ID', '') or os.environ.get('GOOGLE_CLIENT_ID', '')).strip()
    if not google_client_id:
        return None

    safe_next = ''
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        safe_next = next_url

    state_payload = json.dumps({
        'nonce': secrets.token_urlsafe(16),
        'next': safe_next,
    }, separators=(',', ':'))
    signer = TimestampSigner(salt='buyora-google-oauth-state')
    signed_state = signer.sign(state_payload)

    redirect_uri = _get_google_redirect_uri(request)
    params = {
        'client_id': google_client_id,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': 'openid email profile',
        'prompt': 'select_account',
        'access_type': 'online',
        'state': signed_state,
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params)}"


def _merge_guest_cart_and_wishlist(request, user, old_session_key):
    """Merge anonymous guest cart & session wishlist into the newly logged-in user."""
    if old_session_key:
        old_cart = Cart.objects.filter(session_key=old_session_key).first()
        if old_cart:
            user_cart, _ = Cart.objects.get_or_create(user=user)
            for s_item in old_cart.items.all():
                c_item, created_item = CartItem.objects.get_or_create(
                    cart=user_cart,
                    product=s_item.product,
                    selected_size=s_item.selected_size,
                    selected_color=s_item.selected_color
                )
                if not created_item:
                    c_item.quantity += s_item.quantity
                else:
                    c_item.quantity = s_item.quantity
                c_item.save()
            old_cart.delete()

    session_wishlist = request.session.get('wishlist', [])
    if session_wishlist:
        for pid in session_wishlist:
            try:
                p = Product.objects.get(id=pid, is_active=True)
                Wishlist.objects.get_or_create(user=user, product=p)
            except Product.DoesNotExist:
                pass
        request.session['wishlist'] = []


def google_auth_url_view(request):
    """
    Returns Google's direct OAuth 2.0 authorization URL as JSON so the frontend
    can open accounts.google.com directly in a popup window (avoiding iframe 403 blocks).
    """
    next_url = request.GET.get('next', '').strip()
    auth_url = _build_google_authorize_url(request, next_url=next_url)
    if not auth_url:
        return JsonResponse({
            'ok': False,
            'error': 'Google OAuth is not configured. Please add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in Settings -> Secrets.'
        }, status=503)
    return JsonResponse({
        'ok': True,
        'url': auth_url,
        'redirect_uri': _get_google_redirect_uri(request),
    })


def google_login_view(request):
    """
    Direct redirect entry point for Google OAuth (used for full-tab navigation).
    Inside the AI Studio iframe, login.html uses /api/auth/google/url/ to open
    Google's authorization URL directly in a popup window.
    """
    if request.user.is_authenticated:
        return _redirect_authenticated_user(request, request.user)

    next_url = request.GET.get('next', '').strip()
    auth_url = _build_google_authorize_url(request, next_url=next_url)
    if auth_url:
        return redirect(auth_url)

    messages.error(request, 'Google OAuth credentials are not configured on the server. Please sign in with Email & OTP.')
    return redirect('login')


def _resolve_google_user_and_redirect(request, email, full_name='', next_url=''):
    """
    Resolve or create the BUYORA user from a verified Google email and determine
    their exact role & destination strictly from the database.
    Returns (user, redirect_url, error_message).
    """
    email = (email or '').strip().lower()
    admin_email = getattr(settings, 'NEXORA_ADMIN_EMAIL', 'nexora46@gmail.com').strip().lower()

    registered_company = Company.objects.filter(email__iexact=email).select_related('seller_user').first()
    user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).order_by('id').first()
    if user is None and registered_company and registered_company.seller_user:
        user = registered_company.seller_user

    created = False
    if user is None:
        user = User(username=email, email=email, first_name=(full_name or '')[:150])
        user.set_unusable_password()
        user.save()
        created = True
    else:
        changed = False
        if (user.email or '').strip().lower() != email:
            user.email = email
            changed = True
        if not user.first_name and full_name:
            user.first_name = full_name[:150]
            changed = True
        if changed:
            user.save()

    profile, _ = UserProfile.objects.get_or_create(user=user)
    company = getattr(user, 'company', None) or registered_company

    is_owner_admin = (
        email == admin_email
        or profile.role == ROLE_ADMIN
        or user.is_superuser
    )
    is_registered_seller = (
        not is_owner_admin
        and (company is not None or profile.role == ROLE_SELLER)
    )

    if is_owner_admin:
        user.is_staff = True
        user.is_superuser = True
        if not user.first_name:
            user.first_name = 'Admin'
        user.save()
        if profile.role != ROLE_ADMIN:
            profile.role = ROLE_ADMIN
            profile.save(update_fields=['role'])
        return user, reverse('website_admin_dashboard'), None

    if is_registered_seller:
        if user.is_staff or user.is_superuser:
            user.is_staff = False
            user.is_superuser = False
            user.save()
        if profile.role != ROLE_SELLER:
            profile.role = ROLE_SELLER
            profile.save(update_fields=['role'])
        if company and company.seller_user_id != user.id:
            company.seller_user = user
            company.save(update_fields=['seller_user'])
        if company and company.status == Company.STATUS_PENDING:
            return user, reverse('seller_pending'), None
        if company and company.status in [Company.STATUS_INACTIVE, Company.STATUS_SUSPENDED, Company.STATUS_REJECTED]:
            return None, reverse('login'), f"Access Denied: Your company '{company.name}' account is currently {company.status}."
        return user, reverse('admin_dashboard'), None

    # Customer account
    if user.is_staff or user.is_superuser:
        user.is_staff = False
        user.is_superuser = False
        user.save()
    if created or not profile.role:
        profile.role = ROLE_CUSTOMER
        profile.save(update_fields=['role'])

    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return user, next_url, None
    return user, reverse('home'), None


def google_callback_view(request):
    """
    OAuth 2.0 callback handler for Google Sign-In.
    - Verifies signed state nonce (CSRF protection).
    - Exchanges authorization code for tokens server-side.
    - Verifies email + email_verified directly against Google's OIDC userinfo endpoint.
    - Renders oauth_callback.html which posts a short-lived single-use handoff token
      back to the opener iframe (handling partitioned cookies cleanly) and closes the popup.
    """
    oauth_error = request.GET.get('error', '').strip()
    if oauth_error:
        return render(request, 'oauth_callback.html', {
            'oauth_error': 'Google sign-in was cancelled or denied. You can try again or use Email OTP.',
            'redirect_url': reverse('login'),
        })

    code = request.GET.get('code', '').strip()
    raw_state = request.GET.get('state', '').strip()
    if not code or not raw_state:
        return render(request, 'oauth_callback.html', {
            'oauth_error': 'Incomplete Google authentication response. Please try signing in again.',
            'redirect_url': reverse('login'),
        })

    # 1. Verify signed state token (10-minute lifetime)
    next_url = ''
    try:
        signer = TimestampSigner(salt='buyora-google-oauth-state')
        unsigned = signer.unsign(raw_state, max_age=600)
        state_obj = json.loads(unsigned)
        next_url = (state_obj.get('next') or '').strip()
    except (BadSignature, SignatureExpired, ValueError, TypeError):
        return render(request, 'oauth_callback.html', {
            'oauth_error': 'Your Google sign-in session expired or failed security verification. Please try again.',
            'redirect_url': reverse('login'),
        })

    google_client_id = (getattr(settings, 'GOOGLE_CLIENT_ID', '') or os.environ.get('GOOGLE_CLIENT_ID', '')).strip()
    google_client_secret = (getattr(settings, 'GOOGLE_CLIENT_SECRET', '') or os.environ.get('GOOGLE_CLIENT_SECRET', '')).strip()
    redirect_uri = _get_google_redirect_uri(request)

    if not google_client_id or not google_client_secret:
        return render(request, 'oauth_callback.html', {
            'oauth_error': 'Google OAuth credentials are missing on the server.',
            'redirect_url': reverse('login'),
        })

    # 2. Exchange authorization code for tokens with Google
    email = ''
    full_name = ''
    email_verified = False
    try:
        token_url = "https://oauth2.googleapis.com/token"
        data = urllib.parse.urlencode({
            'code': code,
            'client_id': google_client_id,
            'client_secret': google_client_secret,
            'redirect_uri': redirect_uri,
            'grant_type': 'authorization_code',
        }).encode('utf-8')
        req = urllib.request.Request(
            token_url,
            data=data,
            headers={'Content-Type': 'application/x-www-form-urlencoded'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            token_data = json.loads(resp.read().decode('utf-8'))

        access_token = (token_data.get('access_token') or '').strip()
        if not access_token:
            raise ValueError('Missing access_token from Google token endpoint')

        # 3. Fetch verified profile directly from Google OIDC userinfo endpoint
        userinfo_req = urllib.request.Request(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={'Authorization': f'Bearer {access_token}'},
            method='GET',
        )
        with urllib.request.urlopen(userinfo_req, timeout=15) as uresp:
            profile_data = json.loads(uresp.read().decode('utf-8'))

        email = (profile_data.get('email') or '').strip().lower()
        email_verified = bool(profile_data.get('email_verified'))
        full_name = (profile_data.get('name') or profile_data.get('given_name') or '').strip()
    except urllib.error.HTTPError as e:
        err_body = ''
        try:
            err_body = e.read().decode('utf-8', errors='ignore')[:300]
        except Exception:
            pass
        logger.error(f"Google OAuth HTTP error ({e.code}): {err_body}")
        return render(request, 'oauth_callback.html', {
            'oauth_error': 'Google could not complete sign-in. Please verify your OAuth Redirect URI in Google Cloud Console matches this app URL.',
            'redirect_url': reverse('login'),
        })
    except Exception as e:
        logger.error(f"Google OAuth token exchange error: {e}")
        return render(request, 'oauth_callback.html', {
            'oauth_error': 'Failed to authenticate with Google. Please try again or sign in with Email OTP.',
            'redirect_url': reverse('login'),
        })

    if not email or not email_verified:
        return render(request, 'oauth_callback.html', {
            'oauth_error': 'Your Google account email must be verified to sign in.',
            'redirect_url': reverse('login'),
        })

    # 4. Resolve user & role strictly from DB
    user, target_url, role_error = _resolve_google_user_and_redirect(
        request, email, full_name=full_name, next_url=next_url
    )
    if role_error or user is None:
        return render(request, 'oauth_callback.html', {
            'oauth_error': role_error or 'Unable to sign in with this Google account.',
            'redirect_url': reverse('login'),
        })

    # 5. Create session in the callback context (works immediately for standalone tabs)
    old_session_key = request.session.session_key
    login(request, user)
    _merge_guest_cart_and_wishlist(request, user, old_session_key)
    messages.success(request, f"Signed in with Google as {user.email}.")

    # 6. Issue a single-use, 120-second signed handoff token for iframe opener cookie jar
    nonce = secrets.token_urlsafe(24)
    cache.set(
        f"buyora_google_handoff:{nonce}",
        {'user_id': user.id, 'redirect_url': target_url},
        timeout=120,
    )
    handoff_token = TimestampSigner(salt='buyora-google-handoff').sign(nonce)

    return render(request, 'oauth_callback.html', {
        'oauth_error': '',
        'user_email': user.email,
        'handoff_token': handoff_token,
        'redirect_url': target_url,
    })


@csrf_exempt
def google_complete_view(request):
    """
    Exchanges the short-lived single-use Google OAuth handoff token inside the
    AI Studio iframe context so the iframe's partitioned cookie jar receives the
    authenticated Django session cleanly.
    """
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Method not allowed'}, status=405)

    token = ''
    try:
        if request.content_type and 'application/json' in request.content_type:
            body = json.loads(request.body.decode('utf-8'))
            token = (body.get('handoff_token') or '').strip()
        else:
            token = (request.POST.get('handoff_token') or '').strip()
    except Exception:
        return JsonResponse({'ok': False, 'error': 'Invalid request payload'}, status=400)

    if not token:
        return JsonResponse({'ok': False, 'error': 'Missing handoff token'}, status=400)

    try:
        nonce = TimestampSigner(salt='buyora-google-handoff').unsign(token, max_age=120)
    except (BadSignature, SignatureExpired):
        return JsonResponse({'ok': False, 'error': 'Sign-in token expired. Please try again.'}, status=400)

    cache_key = f"buyora_google_handoff:{nonce}"
    payload = cache.get(cache_key)
    cache.delete(cache_key)  # Strictly single-use

    if not payload or not payload.get('user_id'):
        return JsonResponse({'ok': False, 'error': 'Sign-in token already used or expired.'}, status=400)

    user = User.objects.filter(id=payload['user_id']).first()
    if not user:
        return JsonResponse({'ok': False, 'error': 'Account not found.'}, status=404)

    old_session_key = request.session.session_key
    login(request, user)
    _merge_guest_cart_and_wishlist(request, user, old_session_key)
    messages.success(request, f"Signed in with Google as {user.email}.")

    return JsonResponse({
        'ok': True,
        'redirect_url': payload.get('redirect_url') or reverse('home'),
    })


def logout_view(request):
    """Log out authenticated user and redirect to login page."""
    logout(request)
    messages.success(request, 'You have been successfully logged out.')
    return redirect('login')


# ----------------------------------------------------
# 3. SHOPPING CART
# ----------------------------------------------------

def cart_detail_view(request):
    """View shopping cart contents, subtotals, savings and stock statuses."""
    cart = _get_cart(request)
    items = cart.items.select_related('product').all()

    # Verify stock limits
    for item in items:
        if item.quantity > item.product.stock_quantity:
            item.quantity = max(1, item.product.stock_quantity)
            item.save()

    context = {
        'cart': cart,
        'items': items,
    }
    return render(request, 'cart.html', context)


def check_delivery_view(request):
    """API endpoint to validate 6-digit postal PIN code and return estimated delivery date."""
    pincode = request.GET.get('pincode', '').strip()
    if not pincode:
        pincode = request.POST.get('pincode', '').strip()

    clean_pin = re.sub(r'\D', '', pincode)

    if len(clean_pin) != 6 or not clean_pin.isdigit() or clean_pin.startswith('0'):
        return JsonResponse({
            'success': False,
            'deliverable': False,
            'message': 'Please enter a valid 6-digit postal PIN code.'
        }, status=400)

    now = timezone.now()
    offset = 3 if clean_pin.startswith(('1', '4', '5', '6')) else 4
    est_date = now + timedelta(days=offset)
    formatted_date = est_date.strftime("%A, %d %b")

    request.session['delivery_pincode'] = clean_pin

    if request.user.is_authenticated and hasattr(request.user, 'profile'):
        if not request.user.profile.pincode:
            request.user.profile.pincode = clean_pin
            request.user.profile.save(update_fields=['pincode'])

    return JsonResponse({
        'success': True,
        'deliverable': True,
        'pincode': clean_pin,
        'estimated_date': formatted_date,
        'shipping_fee': 'FREE',
        'service': 'NEXORA Insured Express Delivery',
        'cod_available': True,
        'return_guarantee': '30-Day Hassle-Free Returns',
        'message': f"Delivery available by {formatted_date} with Free Express Shipping."
    })


# ----------------------------------------------------
# 3b. AI LOCATION INTELLIGENCE (Gemini-Powered City & State Auto-Suggestions)
# ----------------------------------------------------
from store.location_data import search_local_locations

_AI_LOCATION_CACHE = {}

def ai_location_suggest_view(request):
    """
    Intelligent AI-powered suggestion API for Indian Cities and States/Provinces.
    Uses Google Gemini API to analyze typed characters and suggest the precise
    city and state with phonetic, prefix, and colloquial alias understanding.
    Falls back gracefully to smart location engine if network/API is busy.
    """
    query = request.GET.get('q', '').strip()
    field_type = request.GET.get('field', 'city').lower().strip()

    if len(query) < 2:
        return JsonResponse({'success': True, 'query': query, 'suggestions': []})

    cache_key = f"{field_type}:{query.lower()}"
    if cache_key in _AI_LOCATION_CACHE:
        return JsonResponse({
            'success': True,
            'source': 'ai_cache',
            'query': query,
            'suggestions': _AI_LOCATION_CACHE[cache_key]
        })

    api_key = os.environ.get('GEMINI_API_KEY')
    suggestions = []

    if api_key:
        prompt = (
            f"You are an address auto-completion engine for an Indian e-commerce portal. "
            f"Input field: {field_type}. Letters typed by user: \"{query}\". "
            f"Based on these letters, suggest up to 6 most likely matching Indian cities and their corresponding Indian state "
            f"(or matching Indian states if field is state). "
            f"Support prefix matches, phonetic spelling, and regional/colloquial aliases (e.g. 'kov' or 'kovai' -> Coimbatore, Tamil Nadu; "
            f"'trichy' -> Tiruchirappalli, Tamil Nadu; 'madras' -> Chennai, Tamil Nadu; "
            f"'bombay' -> Mumbai, Maharashtra; 'bangalore' -> Bengaluru, Karnataka; 'calicut' -> Kozhikode, Kerala; "
            f"'trivandrum' -> Thiruvananthapuram, Kerala; 'baroda' -> Vadodara, Gujarat; 'ooty' -> Udhagamandalam, Tamil Nadu). "
            f"Return ONLY a valid JSON object matching this schema: "
            f'{{"suggestions": [{{"city": "City Name", "state": "State Name", "note": "optional brief note or alias"}}]}}'
        )

        models_to_try = ['gemini-3.1-flash-lite', 'gemini-3.8-flash']

        for model in models_to_try:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                payload = {
                    'contents': [{'parts': [{'text': prompt}]}],
                    'generationConfig': {
                        'responseMimeType': 'application/json',
                        'temperature': 0.1,
                        'maxOutputTokens': 500
                    }
                }
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode('utf-8'),
                    headers={'Content-Type': 'application/json'},
                    method='POST'
                )
                with urllib.request.urlopen(req, timeout=2.5) as resp:
                    result_data = json.loads(resp.read().decode('utf-8'))
                    candidates = result_data.get('candidates', [])
                    if candidates:
                        content_parts = candidates[0].get('content', {}).get('parts', [])
                        if content_parts:
                            raw_json = content_parts[0].get('text', '{}')
                            parsed = json.loads(raw_json)
                            suggestions = parsed.get('suggestions', [])
                            if suggestions:
                                break
            except Exception as e:
                logger.warning(f"[AI Location Suggest] Model {model} error: {e}")
                continue

    # Fallback to curated dataset if AI returned empty or timed out
    if not suggestions:
        suggestions = search_local_locations(query, field_type)
        source = 'smart_engine'
    else:
        source = 'gemini_ai'

    if suggestions:
        if len(_AI_LOCATION_CACHE) > 500:
            _AI_LOCATION_CACHE.clear()
        _AI_LOCATION_CACHE[cache_key] = suggestions

    return JsonResponse({
        'success': True,
        'source': source,
        'query': query,
        'suggestions': suggestions
    })


@csrf_exempt
def add_to_cart_view(request, product_id):
    """Add product to cart with server-side stock validation and variant selection."""
    if request.method != 'POST':
        return HttpResponseBadRequest('Method not allowed')

    product = get_object_or_404(Product, id=product_id, is_active=True)
    cart = _get_cart(request)

    try:
        quantity = int(request.POST.get('quantity', 1))
        if quantity < 1:
            quantity = 1
    except ValueError:
        quantity = 1

    selected_size = request.POST.get('selected_size', '').strip()
    selected_color = request.POST.get('selected_color', '').strip()

    # Validate variant requirements if the product has size/color options
    product_variants = product.variants.all()
    available_sizes = list(dict.fromkeys(v.size for v in product_variants if v.size))
    available_colors = list(dict.fromkeys(v.color for v in product_variants if v.color))

    if available_sizes and not selected_size:
        msg = "Please select a size option."
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'success': False, 'message': msg}, status=400)
        messages.error(request, msg)
        return redirect('product_detail', slug=product.slug)

    if available_colors and not selected_color:
        msg = "Please select a color option."
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'success': False, 'message': msg}, status=400)
        messages.error(request, msg)
        return redirect('product_detail', slug=product.slug)

    # Check stock strictly against selected colour variant if it defines independent stock
    matched_color_variant = product.get_color_variant(selected_color) if selected_color else None
    effective_stock = (
        matched_color_variant.effective_stock
        if (matched_color_variant and matched_color_variant.stock_quantity is not None)
        else product.stock_quantity
    )

    if effective_stock <= 0:
        out_msg = f"'{selected_color}' colour is currently out of stock." if selected_color else 'This product is out of stock.'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'success': False, 'message': out_msg}, status=400)
        messages.error(request, out_msg)
        return redirect('product_detail', slug=product.slug)

    # Human-readable variant description
    var_parts = []
    if selected_size:
        var_parts.append(selected_size)
    if selected_color:
        var_parts.append(selected_color)
    var_str = f" ({' / '.join(var_parts)})" if var_parts else ""

    # Buy Now redirect handling: Direct checkout without polluting or wiping general cart
    buy_now = request.POST.get('buy_now') == '1'
    if buy_now:
        request.session['checkout_mode'] = 'direct'
        request.session['direct_buy_now'] = {
            'product_id': product.id,
            'quantity': min(quantity, effective_stock),
            'selected_size': selected_size,
            'selected_color': selected_color,
        }
        request.session.modified = True
        redirect_url = reverse('checkout') + '?direct=1'
        if not request.user.is_authenticated:
            redirect_url = f"{reverse('login')}?next={urllib.parse.quote(redirect_url)}"

        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({
                'success': True,
                'message': f"Proceeding to checkout for '{product.name}'...",
                'cart_count': cart.total_quantity,
                'buy_now': True,
                'redirect_url': redirect_url,
            })
        return redirect(redirect_url)

    # Standard Add to Cart: persist inside user's shopping cart
    cart_item, created = CartItem.objects.get_or_create(
        cart=cart,
        product=product,
        selected_size=selected_size,
        selected_color=selected_color,
        defaults={'quantity': min(quantity, effective_stock)}
    )

    if not created:
        new_quantity = cart_item.quantity + quantity
        if new_quantity > effective_stock:
            cart_item.quantity = effective_stock
            cart_item.save()
            msg = f"Only {effective_stock} items available. Quantity set to max available."
        else:
            cart_item.quantity = new_quantity
            cart_item.save()
            msg = f"Updated quantity for '{product.name}{var_str}' in your cart."
    else:
        cart_item.quantity = min(quantity, effective_stock)
        cart_item.save()
        msg = f"Added '{product.name}{var_str}' to your cart!"

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'success': True,
            'message': msg,
            'cart_count': cart.total_quantity,
            'cart_total': float(cart.total_price),
            'cart_total_formatted': inr(cart.total_price),
            'buy_now': False,
            'redirect_url': '',
        })

    messages.success(request, msg)
    return redirect(request.META.get('HTTP_REFERER', 'cart'))


@csrf_exempt
def update_cart_item_view(request, item_id):
    """Increase, decrease or set quantity of cart item."""
    if request.method != 'POST':
        return HttpResponseBadRequest('Method not allowed')

    cart = _get_cart(request)
    cart_item = get_object_or_404(CartItem, id=item_id, cart=cart)
    action = request.POST.get('action')

    if action == 'increase':
        if cart_item.quantity < cart_item.product.stock_quantity:
            cart_item.quantity += 1
            cart_item.save()
            msg = "Quantity increased."
        else:
            msg = f"Cannot add more. Maximum available stock is {cart_item.product.stock_quantity}."
    elif action == 'decrease':
        if cart_item.quantity > 1:
            cart_item.quantity -= 1
            cart_item.save()
            msg = "Quantity decreased."
        else:
            cart_item.delete()
            msg = "Item removed from cart."
    elif action == 'set':
        try:
            val = int(request.POST.get('quantity', 1))
            if val <= 0:
                cart_item.delete()
                msg = "Item removed from cart."
            else:
                cart_item.quantity = min(val, cart_item.product.stock_quantity)
                cart_item.save()
                msg = "Quantity updated."
        except ValueError:
            msg = "Invalid quantity value."

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        item_exists = CartItem.objects.filter(id=item_id).exists()
        return JsonResponse({
            'success': True,
            'message': msg,
            'cart_count': cart.total_quantity,
            'subtotal': float(cart.subtotal),
            'savings': float(cart.total_savings),
            'total': float(cart.total_price),
            'subtotal_formatted': inr(cart.subtotal),
            'savings_formatted': inr(cart.total_savings),
            'total_formatted': inr(cart.total_price),
            'item_quantity': cart_item.quantity if item_exists else 0,
            'item_subtotal': float(cart_item.subtotal) if item_exists else 0,
            'item_subtotal_formatted': inr(cart_item.subtotal) if item_exists else inr(0),
        })

    messages.info(request, msg)
    return redirect('cart')


@csrf_exempt
def remove_cart_item_view(request, item_id):
    """Remove single item from cart."""
    if request.method != 'POST':
        return HttpResponseBadRequest('Method not allowed')

    cart = _get_cart(request)
    cart_item = get_object_or_404(CartItem, id=item_id, cart=cart)
    name = cart_item.product.name
    cart_item.delete()

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'success': True,
            'message': f"Removed '{name}' from your cart.",
            'cart_count': cart.total_quantity,
            'total': float(cart.total_price),
            'subtotal_formatted': inr(cart.subtotal),
            'savings_formatted': inr(cart.total_savings),
            'total_formatted': inr(cart.total_price),
        })

    messages.success(request, f"Removed '{name}' from your cart.")
    return redirect('cart')


@csrf_exempt
def clear_cart_view(request):
    """Empty all items from cart (supports POST, GET, and AJAX)."""
    cart = _get_cart(request)
    cart.items.all().delete()

    # Safety: ensure any matching carts for this user or session are wiped
    if request.user.is_authenticated:
        CartItem.objects.filter(cart__user=request.user).delete()
    if request.session.session_key:
        CartItem.objects.filter(cart__session_key=request.session.session_key).delete()

    messages.success(request, 'Your cart has been cleared.')

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'success': True,
            'message': 'Your cart has been cleared.',
            'cart_count': 0,
            'subtotal': 0,
            'total': 0,
            'subtotal_formatted': inr(0),
            'total_formatted': inr(0),
            'savings_formatted': inr(0),
        })

    return redirect('cart')


# ----------------------------------------------------
# 4. WISHLIST
# ----------------------------------------------------

def wishlist_view(request):
    """Display user's saved wishlist products (supports authenticated and guest sessions)."""
    if request.user.is_authenticated:
        # Sync guest session wishlist into database on access
        session_wishlist = request.session.get('wishlist', [])
        if session_wishlist:
            for pid in session_wishlist:
                try:
                    p = Product.objects.get(id=pid, is_active=True)
                    Wishlist.objects.get_or_create(user=request.user, product=p)
                except Product.DoesNotExist:
                    pass
            request.session['wishlist'] = []
            request.session.modified = True
        wishlist_items = list(Wishlist.objects.filter(user=request.user).select_related('product'))
    else:
        session_wishlist = request.session.get('wishlist', [])
        products = Product.objects.filter(id__in=session_wishlist, is_active=True)
        class GuestWishlistItem:
            def __init__(self, prod):
                self.product = prod
        wishlist_items = [GuestWishlistItem(p) for p in products]

    return render(request, 'wishlist.html', {'wishlist_items': wishlist_items})


@csrf_exempt
def toggle_wishlist_view(request, product_id):
    """Add or remove product from wishlist (supports authenticated users and guest sessions)."""
    if request.method != 'POST':
        return HttpResponseBadRequest('Method not allowed')

    product = get_object_or_404(Product, id=product_id, is_active=True)

    if request.user.is_authenticated:
        existing = Wishlist.objects.filter(user=request.user, product=product).first()
        if existing:
            existing.delete()
            is_wishlisted = False
            msg = f"Removed '{product.name}' from your wishlist."
        else:
            Wishlist.objects.create(user=request.user, product=product)
            is_wishlisted = True
            msg = f"Added '{product.name}' to your wishlist!"
        wishlist_count = Wishlist.objects.filter(user=request.user).count()
    else:
        session_wishlist = request.session.get('wishlist', [])
        if product_id in session_wishlist:
            session_wishlist.remove(product_id)
            is_wishlisted = False
            msg = f"Removed '{product.name}' from your wishlist."
        else:
            session_wishlist.append(product_id)
            is_wishlisted = True
            msg = f"Added '{product.name}' to your wishlist!"
        request.session['wishlist'] = session_wishlist
        request.session.modified = True
        wishlist_count = len(session_wishlist)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'success': True,
            'is_wishlisted': is_wishlisted,
            'message': msg,
            'wishlist_count': wishlist_count,
            'product_id': product_id,
        })

    messages.success(request, msg)
    return redirect(request.META.get('HTTP_REFERER', 'wishlist'))


@csrf_exempt
def move_to_cart_view(request, product_id):
    """Move an item from wishlist to cart."""
    if request.method != 'POST':
        return HttpResponseBadRequest('Method not allowed')

    product = get_object_or_404(Product, id=product_id, is_active=True)
    
    # Remove from wishlist
    if request.user.is_authenticated:
        Wishlist.objects.filter(user=request.user, product=product).delete()
    else:
        session_wishlist = request.session.get('wishlist', [])
        if product_id in session_wishlist:
            session_wishlist.remove(product_id)
            request.session['wishlist'] = session_wishlist
            request.session.modified = True

    # Add to cart
    cart = _get_cart(request)
    cart_item, created = CartItem.objects.get_or_create(cart=cart, product=product)
    if not created:
        cart_item.quantity = min(cart_item.quantity + 1, product.stock_quantity)
    else:
        cart_item.quantity = min(1, product.stock_quantity)
    cart_item.save()

    messages.success(request, f"Moved '{product.name}' to your cart!")
    return redirect('cart')


# ----------------------------------------------------
# 5. CHECKOUT & ORDERS
# ----------------------------------------------------

class DirectCheckoutItem:
    """Helper wrapper for direct single-product buy now checkout."""
    def __init__(self, product, quantity, selected_size='', selected_color=''):
        self.product = product
        self.quantity = quantity
        self.selected_size = selected_size
        self.selected_color = selected_color
        cv = product.get_color_variant(selected_color) if selected_color else None
        self.color_variant = cv
        self.unit_price = cv.effective_price if cv else product.effective_price
        self.available_stock = (
            cv.effective_stock if (cv and cv.stock_quantity is not None) else product.stock_quantity
        )
        self.subtotal = self.unit_price * quantity
        self.id = product.id


@login_required
def checkout_view(request):
    """Review items and place Cash on Delivery order."""
    is_direct = False
    direct_data = None

    # If explicitly coming from Cart: clear direct buy session
    if request.GET.get('from_cart') == '1':
        request.session.pop('direct_buy_now', None)
        request.session['checkout_mode'] = 'cart'
        request.session.modified = True

    # Check if direct mode is active
    if request.GET.get('direct') == '1' or request.POST.get('is_direct') == '1' or request.session.get('checkout_mode') == 'direct':
        # Check query params first if provided
        prod_id = request.GET.get('product_id')
        if prod_id:
            try:
                prod = Product.objects.get(id=int(prod_id), is_active=True)
                qty = int(request.GET.get('qty', 1))
                size = request.GET.get('size', '').strip()
                color = request.GET.get('color', '').strip()
                cv = prod.get_color_variant(color) if color else None
                max_stk = cv.effective_stock if (cv and cv.stock_quantity is not None) else prod.stock_quantity
                direct_data = {
                    'product_id': prod.id,
                    'quantity': min(max(1, qty), max_stk),
                    'selected_size': size,
                    'selected_color': color,
                }
                request.session['direct_buy_now'] = direct_data
                request.session['checkout_mode'] = 'direct'
                request.session.modified = True
            except (Product.DoesNotExist, ValueError):
                pass

        if not direct_data:
            direct_data = request.session.get('direct_buy_now')

        if direct_data:
            try:
                prod = Product.objects.get(id=direct_data['product_id'], is_active=True)
                sel_color = direct_data.get('selected_color', '')
                cv = prod.get_color_variant(sel_color) if sel_color else None
                max_stk = cv.effective_stock if (cv and cv.stock_quantity is not None) else prod.stock_quantity
                qty = min(max(1, int(direct_data.get('quantity', 1))), max_stk)
                if qty > 0:
                    is_direct = True
                    items = [DirectCheckoutItem(
                        prod,
                        qty,
                        direct_data.get('selected_size', ''),
                        sel_color
                    )]
            except Product.DoesNotExist:
                direct_data = None

    # If from cart or not direct: use ALL items in cart!
    if not is_direct:
        request.session.pop('direct_buy_now', None)
        request.session['checkout_mode'] = 'cart'
        cart = _get_cart(request)
        items = list(cart.items.select_related('product').all())

        if not items:
            messages.warning(request, 'Your shopping cart is empty. Add items before checking out.')
            return redirect('product_list')

    # Stock validation (respects independent colour variant stock when set)
    out_of_stock = []
    for item in items:
        item_avail = getattr(item, 'available_stock', item.product.stock_quantity)
        if item.quantity > item_avail:
            out_of_stock.append(item.product.name)

    if out_of_stock:
        messages.error(request, f"Some items have insufficient stock: {', '.join(out_of_stock)}. Please adjust your order.")
        if is_direct:
            return redirect('product_list')
        return redirect('cart')

    checkout_total_quantity = sum(item.quantity for item in items)
    checkout_total_price = sum(item.subtotal for item in items)
    checkout_total_mrp = sum(item.product.price * item.quantity for item in items)
    checkout_total_savings = max(Decimal(0), checkout_total_mrp - checkout_total_price)

    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            # Create Order
            order = Order.objects.create(
                user=request.user,
                customer_name=form.cleaned_data['customer_name'],
                email=form.cleaned_data['email'],
                phone=form.cleaned_data['phone'],
                address=form.cleaned_data['address'],
                city=form.cleaned_data['city'],
                state=form.cleaned_data['state'],
                pincode=form.cleaned_data['pincode'],
                total_amount=checkout_total_price,
                order_status='Confirmed',
                payment_method='Cash on Delivery',
            )

            # Create line items & update independent colour variant stock (or product stock)
            for item in items:
                OrderItem.objects.create(
                    order=order,
                    product=item.product,
                    product_name=item.product.name,
                    selected_size=item.selected_size,
                    selected_color=item.selected_color,
                    price=item.unit_price,
                    quantity=item.quantity,
                    subtotal=item.subtotal,
                )
                cv = getattr(item, 'color_variant', None)
                if cv and cv.stock_quantity is not None:
                    cv.stock_quantity = max(0, cv.stock_quantity - item.quantity)
                    cv.save(update_fields=['stock_quantity'])
                else:
                    item.product.stock_quantity = max(0, item.product.stock_quantity - item.quantity)
                    item.product.save()

            # Profile update
            profile.phone = form.cleaned_data['phone']
            profile.address = form.cleaned_data['address']
            profile.city = form.cleaned_data['city']
            profile.state = form.cleaned_data['state']
            profile.pincode = form.cleaned_data['pincode']
            profile.save()

            # If cart checkout: empty the cart!
            if not is_direct:
                cart = _get_cart(request)
                cart.items.all().delete()
            else:
                # Direct buy: clean direct buy session, user's cart is preserved!
                request.session.pop('direct_buy_now', None)
                request.session.pop('checkout_mode', None)

            messages.success(request, f"Order placed successfully! Your Order ID is #{order.order_id}")
            return redirect('order_success', order_id=order.order_id)
    else:
        initial_data = {
            'customer_name': f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
            'email': request.user.email,
            'phone': profile.phone,
            'address': profile.address,
            'city': profile.city,
            'state': profile.state,
            'pincode': profile.pincode,
        }
        form = CheckoutForm(initial=initial_data)

    context = {
        'items': items,
        'checkout_total_quantity': checkout_total_quantity,
        'checkout_total_price': checkout_total_price,
        'checkout_total_mrp': checkout_total_mrp,
        'checkout_total_savings': checkout_total_savings,
        'is_direct': is_direct,
        'form': form,
    }
    return render(request, 'checkout.html', context)


def order_success_view(request, order_id):
    """Order confirmation screen with details."""
    order = get_object_or_404(Order, order_id=order_id)
    # Security check: if user is authenticated, ensure order belongs to them or staff
    if request.user.is_authenticated and order.user != request.user and not request.user.is_staff:
        messages.error(request, 'You do not have permission to view this order.')
        return redirect('home')

    return render(request, 'order_success.html', {'order': order})


@login_required
def orders_list_view(request):
    """My Orders list view."""
    orders = Order.objects.filter(user=request.user).prefetch_related('items').order_by('-created_at')
    return render(request, 'orders.html', {'orders': orders})


@login_required
def order_detail_view(request, order_id):
    """Detailed view for a single order."""
    if request.user.is_staff:
        order = get_object_or_404(Order, order_id=order_id)
    else:
        order = get_object_or_404(Order, order_id=order_id, user=request.user)

    items = order.items.all()
    statuses = ['Pending', 'Confirmed', 'Processing', 'Shipped', 'Delivered']
    
    # Calculate timeline progress index
    current_status = order.order_status
    status_index = statuses.index(current_status) if current_status in statuses else -1

    context = {
        'order': order,
        'items': items,
        'statuses': statuses,
        'status_index': status_index,
    }
    return render(request, 'order_detail.html', context)


# ----------------------------------------------------
# 6. USER PROFILE
# ----------------------------------------------------

def profile_view(request):
    """User profile management."""
    is_ajax = (
        request.headers.get('x-requested-with') == 'XMLHttpRequest' or
        request.META.get('HTTP_X_REQUESTED_WITH') == 'XMLHttpRequest' or
        request.content_type == 'application/json' or
        'application/json' in request.headers.get('accept', '')
    )

    if not request.user.is_authenticated:
        if is_ajax:
            return JsonResponse({
                'success': False,
                'message': 'Your session has expired. Please log in again.'
            }, status=401)
        return redirect(f"/login/?next={request.path}")

    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    recent_orders = Order.objects.filter(user=request.user).order_by('-created_at')[:5]
    wishlist_count = Wishlist.objects.filter(user=request.user).count()

    if request.method == 'POST':
        # Safely parse JSON payload or standard FormData / POST dict
        if request.content_type and 'application/json' in request.content_type:
            try:
                raw_data = json.loads(request.body.decode('utf-8'))
            except Exception:
                raw_data = {}
            post_data = raw_data
        else:
            post_data = request.POST

        form = UserProfileForm(post_data, instance=profile)

        if form.is_valid():
            form.save()
            first_name = form.cleaned_data.get('first_name', '').strip()
            last_name = form.cleaned_data.get('last_name', '').strip()
            request.user.first_name = first_name
            request.user.last_name = last_name
            request.user.save()

            full_name = f"{request.user.first_name} {request.user.last_name}".strip()
            city_state_pin_parts = []
            if profile.city:
                city_state_pin_parts.append(profile.city)
            if profile.state:
                city_state_pin_parts.append(profile.state)
            city_state = ", ".join(city_state_pin_parts)
            if profile.pincode:
                city_state_pin = f"{city_state} - {profile.pincode}" if city_state else profile.pincode
            else:
                city_state_pin = city_state

            has_saved = bool(full_name or profile.phone or profile.address or profile.city or profile.state or profile.pincode)

            if is_ajax:
                return JsonResponse({
                    'success': True,
                    'message': 'Personal information saved successfully.',
                    'data': {
                        'first_name': request.user.first_name,
                        'last_name': request.user.last_name,
                        'full_name': full_name,
                        'phone': profile.phone,
                        'address': profile.address,
                        'city': profile.city,
                        'state': profile.state,
                        'pincode': profile.pincode,
                        'city_state_pin': city_state_pin,
                        'has_saved_info': has_saved,
                    }
                })

            messages.success(request, 'Your personal information has been updated.')
            return redirect('profile')
        else:
            if is_ajax:
                formatted_errors = {}
                for field, error_list in form.errors.get_json_data().items():
                    formatted_errors[field] = [err.get('message', str(err)) for err in error_list]

                return JsonResponse({
                    'success': False,
                    'message': 'Please check the entered information.',
                    'errors': formatted_errors,
                }, status=400)
    else:
        form = UserProfileForm(
            instance=profile,
            initial={
                'first_name': request.user.first_name,
                'last_name': request.user.last_name,
            }
        )

    has_saved_info = bool(
        request.user.first_name or 
        request.user.last_name or 
        profile.phone or 
        profile.address or 
        profile.city or 
        profile.state or 
        profile.pincode
    )

    context = {
        'profile': profile,
        'form': form,
        'has_saved_info': has_saved_info,
        'recent_orders': recent_orders,
        'wishlist_count': wishlist_count,
    }
    return render(request, 'profile.html', context)


# ----------------------------------------------------
# 7. PRODUCT REVIEWS
# ----------------------------------------------------

@login_required
def add_review_view(request, product_id):
    """Add or edit review for a product."""
    if request.method != 'POST':
        return HttpResponseBadRequest('Method not allowed')

    product = get_object_or_404(Product, id=product_id, is_active=True)
    existing_review = Review.objects.filter(product=product, user=request.user).first()

    form = ReviewForm(request.POST, instance=existing_review)
    if form.is_valid():
        review = form.save(commit=False)
        review.product = product
        review.user = request.user
        review.save()
        messages.success(request, 'Thank you! Your review has been saved.')
    else:
        messages.error(request, 'Could not save your review. Please ensure rating is between 1 and 5.')

    return redirect('product_detail', slug=product.slug)


@login_required
def delete_review_view(request, review_id):
    """Delete review written by logged-in user."""
    if request.method != 'POST':
        return HttpResponseBadRequest('Method not allowed')

    review = get_object_or_404(Review, id=review_id, user=request.user)
    product_slug = review.product.slug
    review.delete()

    messages.success(request, 'Your review has been deleted.')
    return redirect('product_detail', slug=product_slug)


# ----------------------------------------------------
# 8. CUSTOM ADMIN DASHBOARD & STORE MANAGEMENT SUITE
# ----------------------------------------------------
from django.utils.text import slugify


@admin_required
def admin_dashboard_view(request):
    """Custom Admin Dashboard with key metrics, charts, and fulfillment status."""
    is_seller = hasattr(request.user, 'company')
    company = request.user.company if is_seller else None

    if is_seller:
        total_products = company.products.count()
        total_orders = company.total_orders_count
        total_revenue = company.total_sales_amount
        total_users = User.objects.filter(orders__items__company=company).distinct().count()
        pending_orders_count = company.pending_orders_count
        delivered_orders_count = company.completed_orders_count
        low_stock_products = company.products.filter(stock_quantity__lt=5).order_by('stock_quantity')
        low_stock_count = low_stock_products.count()
        company_items = OrderItem.objects.filter(company=company)
        recent_orders = Order.objects.filter(items__in=company_items).distinct().select_related('user').order_by('-created_at')[:10]
        top_products = company.products.filter(is_active=True).select_related('category').order_by('-is_featured', '-stock_quantity')[:5]
    else:
        total_products = Product.objects.count()
        total_users = User.objects.count()
        total_orders = Order.objects.count()
        total_revenue = Order.objects.exclude(order_status='Cancelled').aggregate(
            rev=Sum('total_amount')
        )['rev'] or Decimal('0.00')
        pending_orders_count = Order.objects.filter(order_status__in=['Pending', 'Confirmed', 'Processing']).count()
        delivered_orders_count = Order.objects.filter(order_status='Delivered').count()
        low_stock_products = Product.objects.filter(stock_quantity__lt=5).order_by('stock_quantity')
        low_stock_count = low_stock_products.count()
        recent_orders = Order.objects.select_related('user').order_by('-created_at')[:10]
        top_products = Product.objects.filter(is_active=True).select_related('category').order_by('-is_featured', '-stock_quantity')[:5]

    avg_order_value = (total_revenue / total_orders) if total_orders > 0 else Decimal('0.00')

    # Generate monthly sales chart data for last 6 months
    today = timezone.now().date()
    months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    monthly_chart = []
    max_rev = Decimal('1.00')
    temp_months = []

    for i in range(5, -1, -1):
        month_idx = (today.month - 1 - i) % 12
        m_name = months[month_idx]
        year_offset = today.year if (today.month - 1 - i) >= 0 else today.year - 1
        
        if is_seller:
            m_items = OrderItem.objects.filter(
                company=company,
                order__created_at__year=year_offset,
                order__created_at__month=month_idx + 1
            ).exclude(order__order_status='Cancelled')
            m_rev = m_items.aggregate(s=Sum('subtotal'))['s'] or Decimal('0.00')
        else:
            m_orders = Order.objects.filter(
                created_at__year=year_offset,
                created_at__month=month_idx + 1
            ).exclude(order_status='Cancelled')
            m_rev = m_orders.aggregate(s=Sum('total_amount'))['s'] or Decimal('0.00')
        
        if m_rev > max_rev:
            max_rev = m_rev
        temp_months.append({
            'month': m_name,
            'revenue': m_rev,
            'is_current': (i == 0),
        })

    for tm in temp_months:
        percent = int(round((tm['revenue'] / max_rev) * 100)) if max_rev > 0 else 10
        percent = max(percent, 12)  # Minimum height for visual bar
        rev_val = float(tm['revenue'])
        short_val = f"₹{rev_val/1000:.1f}k" if rev_val >= 1000 else f"₹{int(rev_val)}"
        monthly_chart.append({
            'month': tm['month'],
            'revenue': tm['revenue'],
            'revenue_short': short_val,
            'percent': percent,
            'is_current': tm['is_current'],
        })

    context = {
        'is_seller': is_seller,
        'seller_company': company,
        'total_products': total_products,
        'total_users': total_users,
        'total_orders': total_orders,
        'total_revenue': total_revenue,
        'avg_order_value': avg_order_value,
        'pending_orders_count': pending_orders_count,
        'delivered_orders_count': delivered_orders_count,
        'low_stock_products': low_stock_products,
        'low_stock_count': low_stock_count,
        'recent_orders': recent_orders,
        'top_products': top_products,
        'monthly_chart': monthly_chart,
        'status_choices': Order.STATUS_CHOICES,
    }
    return render(request, 'admin_dashboard/dashboard.html', context)


@admin_required
def admin_products_view(request):
    """Admin catalog view with filters, stock alerts, and search."""
    is_seller = hasattr(request.user, 'company')
    company = request.user.company if is_seller else None

    if is_seller:
        products = Product.objects.filter(company=company).select_related('category').order_by('-created_at')
        total_count = products.count()
        low_stock_count = products.filter(stock_quantity__lt=5).count()
    else:
        products = Product.objects.select_related('category').all().order_by('-created_at')
        total_count = Product.objects.count()
        low_stock_count = Product.objects.filter(stock_quantity__lt=5).count()

    categories = Category.objects.all()

    search_query = request.GET.get('q', '').strip()
    if search_query:
        products = products.filter(
            Q(name__icontains=search_query) |
            Q(brand__icontains=search_query) |
            Q(category__name__icontains=search_query)
        )

    selected_category = request.GET.get('category', '').strip()
    if selected_category:
        products = products.filter(category__slug=selected_category)

    stock_filter = request.GET.get('stock', '').strip()
    if stock_filter == 'low':
        products = products.filter(stock_quantity__lt=5)

    context = {
        'is_seller': is_seller,
        'seller_company': company,
        'products': products,
        'categories': categories,
        'search_query': search_query,
        'selected_category': selected_category,
        'total_count': total_count,
        'low_stock_count': low_stock_count,
    }
    return render(request, 'admin_dashboard/products.html', context)


@admin_required
def admin_add_product_view(request):
    """Admin create new product with images, variants, SEO metadata, and stock."""
    categories = Category.objects.all().order_by('name')
    is_seller = hasattr(request.user, 'company')
    company = getattr(request.user, 'company', None) if is_seller else None

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        if not name:
            name = "New Luxury Product"

        category_id = request.POST.get('category_id', '').strip()
        new_cat = request.POST.get('new_category_name', '').strip()
        category = None

        if new_cat:
            cat_slug = slugify(new_cat) or 'custom'
            category, _ = Category.objects.get_or_create(
                name=new_cat,
                defaults={'slug': cat_slug}
            )
        elif category_id and category_id != 'new':
            try:
                category = Category.objects.get(id=category_id)
            except (Category.DoesNotExist, ValueError):
                category = None

        if not category:
            category = (
                Category.objects.filter(name__icontains='fashion').first() or
                Category.objects.first()
            )
            if not category:
                category = Category.objects.create(name='Fashion', slug='fashion', description='Fashion & Apparel')

        price_raw = request.POST.get('price') or request.POST.get('mrp', '0')
        price_clean = re.sub(r'[^\d.]', '', str(price_raw))
        try:
            parsed_price = Decimal(price_clean) if price_clean else Decimal('0.00')
        except (ValueError, ArithmeticError):
            parsed_price = Decimal('0.00')

        discount_raw = request.POST.get('discount_price', '').strip()
        discount_clean = re.sub(r'[^\d.]', '', str(discount_raw))
        parsed_discount = None
        if discount_clean:
            try:
                parsed_discount = Decimal(discount_clean)
            except Exception:
                parsed_discount = None

        brand = request.POST.get('brand', '').strip() or (company.name if company else 'BUYORA Luxury')
        sku = request.POST.get('sku', '').strip()
        material = request.POST.get('material', '').strip()
        stock_raw = request.POST.get('stock_quantity', '10')
        stock_clean = re.sub(r'[^\d]', '', str(stock_raw))
        try:
            parsed_stock = int(stock_clean) if stock_clean else 10
        except (ValueError, TypeError):
            parsed_stock = 10

        status = request.POST.get('status', 'Active').strip() or 'Active'
        description = request.POST.get('description', '').strip()
        tags = request.POST.get('tags', '').strip()
        meta_title = request.POST.get('meta_title', '').strip()
        meta_description = request.POST.get('meta_description', '').strip()
        image_url = request.POST.get('image_url', '').strip() or '/static/images/placeholder.svg'
        is_featured = request.POST.get('is_featured') in ('true', '1', 'on', True)
        is_active = (status.lower() == 'active')

        # Generate unique slug
        base_slug = slugify(name) or f"prod-{secrets.token_hex(4)}"
        slug = base_slug
        counter = 1
        while Product.objects.filter(slug=slug).exists():
            slug = f"{base_slug}-{counter}"
            counter += 1

        # Auto-generate SKU if not provided
        if not sku:
            cat_code = category.slug[:3].upper() if category.slug else 'GEN'
            sku = f"BY-{cat_code}-{uuid.uuid4().hex[:4].upper()}"

        specifications_json = _extract_specifications_from_post(request)

        product = Product.objects.create(
            name=name,
            slug=slug,
            category=category,
            company=company,
            brand=brand,
            sku=sku,
            price=parsed_price,
            discount_price=parsed_discount,
            material=material,
            stock_quantity=parsed_stock,
            status=status,
            description=description,
            tags=tags,
            meta_title=meta_title,
            meta_description=meta_description,
            specifications=specifications_json,
            image_url=image_url,
            is_featured=is_featured,
            is_active=is_active,
        )

        # 1. Product Images upload (Multi-image, max 5, 1st image is primary)
        uploaded_images = request.FILES.getlist('images')[:5]
        if uploaded_images:
            for idx, img_file in enumerate(uploaded_images):
                is_primary = (idx == 0)
                try:
                    pimg = ProductImage.objects.create(
                        product=product,
                        image=img_file,
                        caption=f"{product.name} - Image {idx+1}",
                        is_primary=is_primary,
                    )
                    if hasattr(pimg, 'image') and pimg.image:
                        pimg.image_url = pimg.image.url
                        pimg.save()
                        if idx == 0:
                            product.image_url = pimg.image.url
                            product.save()
                except Exception as img_err:
                    logger.warning(f"Image upload warning: {img_err}")
        elif image_url and image_url != '/static/images/placeholder.svg':
            try:
                ProductImage.objects.create(
                    product=product,
                    image_url=image_url,
                    caption=f"{product.name} Primary Image",
                    is_primary=True,
                )
            except Exception as img_err:
                logger.warning(f"ProductImage URL warning: {img_err}")

        # 2. Product Variants (Individual Colour Variants with Images + Legacy Size & Color support)
        sizes_raw = request.POST.get('sizes', '').strip()
        colors_raw = request.POST.get('colors', '').strip()
        sizes = [s.strip() for s in sizes_raw.split(',') if s.strip()]
        colors = [c.strip() for c in colors_raw.split(',') if c.strip()]

        saved_colour_variants = _save_colour_variants_from_post(request, product, is_edit=False)

        if saved_colour_variants:
            # Also save any entered sizes as size-only variants so both Size and Colour selectors work seamlessly
            for s in sizes:
                ProductVariant.objects.create(product=product, size=s, color='')
        else:
            # Exact existing legacy variant creation process (100% preserved)
            if sizes and colors:
                for s in sizes:
                    for c in colors:
                        ProductVariant.objects.create(product=product, size=s, color=c)
            elif sizes:
                for s in sizes:
                    ProductVariant.objects.create(product=product, size=s, color='')
            elif colors:
                for c in colors:
                    ProductVariant.objects.create(product=product, size='', color=c)

        # 3. AI-Based Interactive 3D Model attachment (optional, preserves all existing flows)
        _save_ai_3d_model_from_post(request, product)

        messages.success(request, f"Product '{product.name}' created and published successfully.")
        return redirect('admin_products')

    return render(request, 'admin_dashboard/add_product.html', {
        'categories': categories,
        'ai_3d_provider_info': get_provider_display_status(),
    })


@admin_required
def admin_edit_product_view(request, product_id):
    """Admin edit product inventory, pricing, and active status."""
    product = get_object_or_404(Product, id=product_id)
    is_seller = hasattr(request.user, 'company') and not (is_admin_email(request.user) or is_website_admin(request.user))
    if is_seller and product.company != request.user.company:
        return HttpResponseForbidden("<h1>403 Forbidden</h1><p>Access Denied: You cannot edit products belonging to another company.</p>")
    categories = Category.objects.all()

    if request.method == 'POST':
        product.name = request.POST.get('name', '').strip()
        category_id = request.POST.get('category_id')
        if category_id:
            product.category = get_object_or_404(Category, id=category_id)

        mrp_val = request.POST.get('mrp') or request.POST.get('price')
        if mrp_val:
            product.price = Decimal(mrp_val)

        discount_val = request.POST.get('discount_price')
        product.discount_price = Decimal(discount_val) if discount_val else None

        stock_val = request.POST.get('stock_quantity')
        if stock_val is not None:
            product.stock_quantity = int(stock_val)

        img_val = request.POST.get('image_url', '').strip()
        if img_val:
            product.image_url = img_val

        desc_val = request.POST.get('description', '').strip()
        if desc_val:
            product.description = desc_val

        brand_val = request.POST.get('brand', '').strip()
        if brand_val:
            product.brand = brand_val

        sku_val = request.POST.get('sku', '').strip()
        if sku_val:
            product.sku = sku_val

        product.specifications = _extract_specifications_from_post(request)
        product.is_featured = request.POST.get('is_featured') in ('true', '1', 'on')
        product.is_active = request.POST.get('is_active') in ('true', '1', 'on')
        product.save()

        _save_colour_variants_from_post(request, product, is_edit=True)
        _save_ai_3d_model_from_post(request, product)

        messages.success(request, f"Product '{product.name}' updated successfully.")
        return redirect('admin_products')

    return render(request, 'admin_dashboard/edit_product.html', {
        'product': product,
        'categories': categories,
        'existing_colour_variants_json': _serialize_colour_variants_for_editor(product),
        'ai_3d_provider_info': get_provider_display_status(),
    })


@admin_required
def admin_delete_product_view(request, product_id):
    """Admin delete product from catalog."""
    product = get_object_or_404(Product, id=product_id)
    is_seller = hasattr(request.user, 'company') and not (is_admin_email(request.user) or is_website_admin(request.user))
    if is_seller and product.company != request.user.company:
        return HttpResponseForbidden("<h1>403 Forbidden</h1><p>Access Denied: You cannot delete products belonging to another company.</p>")
    if request.method == 'POST':
        name = product.name
        # 1. Remove physical image files from media storage
        for pimg in product.images.all():
            if pimg.image:
                try:
                    pimg.image.delete(save=False)
                except Exception as e:
                    logger.warning(f"Error removing product image file: {e}")
            pimg.delete()

        # 2. Remove colour variant image files and variants
        for var in product.variants.prefetch_related('images').all():
            for vimg in var.images.all():
                if vimg.image:
                    try:
                        vimg.image.delete(save=False)
                    except Exception as e:
                        logger.warning(f"Error removing variant image file: {e}")
                vimg.delete()
            var.delete()

        # 3. Remove 3D GLB files if present
        _cleanup_product_3d_files(product)

        # 4. Permanently remove the product from database
        product.delete()
        messages.success(request, f"Product '{name}' has been permanently deleted from the database.")
    return redirect('admin_products')


@admin_required
def admin_profile_view(request):
    """
    Dedicated Admin Profile management page.
    Displays:
    - Admin Name
    - Email: nexora46@gmail.com
    - Role: Administrator
    - Account Status: Active
    - Edit Profile option
    - Security / OTP information
    - Logout option
    Accessible ONLY to authenticated Admin.
    """
    admin_user = request.user
    profile, _ = UserProfile.objects.get_or_create(user=admin_user)
    is_seller = hasattr(admin_user, 'company') and not (is_admin_email(admin_user) or is_website_admin(admin_user))

    if is_seller:
        comp = admin_user.company
        admin_email = admin_user.email or comp.email
        admin_name = comp.owner_name or admin_user.get_full_name() or admin_user.first_name or 'Seller Admin'
        admin_role = f"Seller Admin ({comp.name})"
    else:
        admin_email = admin_user.email or getattr(settings, 'NEXORA_ADMIN_EMAIL', 'nexora46@gmail.com')
        admin_name = admin_user.get_full_name() or admin_user.first_name or 'Administrator'
        admin_role = 'Website Owner Admin' if (is_website_admin(admin_user) or is_admin_email(admin_user)) else 'Administrator'

    if request.method == 'POST':
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        phone = request.POST.get('phone', '').strip()

        if first_name:
            admin_user.first_name = first_name
        if last_name:
            admin_user.last_name = last_name
        admin_user.save()

        profile.phone = phone
        profile.save()

        messages.success(request, "Profile details have been updated successfully.")
        return redirect('admin_profile')

    otp_record = EmailOTP.objects.filter(email=admin_email).order_by('-created_at').first()

    context = {
        'admin_user': admin_user,
        'admin_name': admin_name,
        'admin_email': admin_email,
        'admin_role': admin_role,
        'account_status': 'Active' if admin_user.is_active else 'Suspended',
        'profile': profile,
        'last_login': admin_user.last_login or timezone.now(),
        'date_joined': admin_user.date_joined,
        'otp_enabled': True,
        'recent_otp_time': otp_record.created_at if otp_record else None,
        'is_seller': is_seller,
        'company': getattr(admin_user, 'company', None),
    }
    return render(request, 'admin_dashboard/profile.html', context)


@admin_required
def admin_categories_view(request):
    """Admin manage categories list and creation."""
    categories = Category.objects.all().order_by('name')

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        slug = request.POST.get('slug', '').strip()
        description = request.POST.get('description', '').strip()
        image_url = request.POST.get('image_url', '').strip()

        if not name:
            messages.error(request, "Category name is required.")
        else:
            if not slug:
                slug = slugify(name)
            # Ensure unique slug
            base_slug = slug
            counter = 1
            while Category.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1

            cat = Category.objects.create(
                name=name,
                slug=slug,
                description=description,
                image_url=image_url,
            )
            messages.success(request, f"Category '{cat.name}' created.")
            return redirect('admin_categories')

    return render(request, 'admin_dashboard/categories.html', {'categories': categories})


@admin_required
def api_create_category(request):
    """API endpoint to create a new category dynamically from Add Product forms."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST method required'}, status=405)

    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        data = request.POST

    name = data.get('name', '').strip()
    if not name:
        return JsonResponse({'status': 'error', 'message': 'Category name cannot be empty'}, status=400)

    slug = slugify(name) or 'category'
    base_slug = slug
    idx = 1
    while Category.objects.filter(slug=slug).exists():
        existing = Category.objects.filter(slug=slug).first()
        if existing and existing.name.lower() == name.lower():
            return JsonResponse({
                'status': 'success',
                'category': {'id': existing.id, 'name': existing.name, 'slug': existing.slug}
            })
        slug = f"{base_slug}-{idx}"
        idx += 1

    category = Category.objects.create(name=name, slug=slug)
    return JsonResponse({
        'status': 'success',
        'category': {
            'id': category.id,
            'name': category.name,
            'slug': category.slug
        }
    })


@admin_required
def admin_orders_view(request):
    """
    Admin Orders management page accessible at /admin-panel/orders/ (and /admin-dashboard/orders/).
    Provides:
      1. All Orders heading & metrics
      2. Total Orders count
      3. Pending Orders count
      4. Shipped Orders count
      5. Delivered Orders count
      6. Search orders (by Order ID, Customer Name, Email, Phone, City)
      7. Status filter
      8. Payment method filter
      9. Date filter (preset options and custom date range)
      10. Orders table with item previews and inline status update
      11. View action (interactive modal and details)
      12. Pagination with preserved query parameters
    """
    is_seller = hasattr(request.user, 'company') and not (is_admin_email(request.user) or is_website_admin(request.user))
    company = request.user.company if is_seller else None

    # 1. Base counts for metrics (Total, Pending, Shipped, Delivered)
    if is_seller:
        total_orders_count = company.total_orders_count
        pending_orders_count = company.pending_orders_count
        shipped_orders_count = Order.objects.filter(items__company=company, order_status='Shipped').distinct().count()
        delivered_orders_count = company.completed_orders_count
        orders_qs = Order.objects.filter(items__company=company).distinct().select_related('user').prefetch_related('items__product').order_by('-created_at')
    else:
        total_orders_count = Order.objects.count()
        pending_orders_count = Order.objects.filter(order_status='Pending').count()
        shipped_orders_count = Order.objects.filter(order_status='Shipped').count()
        delivered_orders_count = Order.objects.filter(order_status='Delivered').count()
        orders_qs = Order.objects.select_related('user').prefetch_related('items__product').all().order_by('-created_at')

    # 3. Search Filter
    search_query = request.GET.get('q', '').strip()
    if search_query:
        clean_q = search_query.lstrip('#')
        orders_qs = orders_qs.filter(
            Q(order_id__icontains=clean_q) |
            Q(customer_name__icontains=search_query) |
            Q(email__icontains=search_query) |
            Q(phone__icontains=search_query) |
            Q(city__icontains=search_query)
        )

    # 4. Status Filter
    current_status = request.GET.get('status', '').strip()
    if current_status and current_status != 'All':
        orders_qs = orders_qs.filter(order_status=current_status)

    # 5. Payment Method Filter
    payment_method = request.GET.get('payment_method', '').strip()
    if payment_method and payment_method != 'All':
        orders_qs = orders_qs.filter(payment_method__icontains=payment_method)

    # 6. Date Filter
    date_preset = request.GET.get('date_preset', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    today = timezone.now().date()

    if date_preset:
        if date_preset == 'today':
            orders_qs = orders_qs.filter(created_at__date=today)
        elif date_preset == 'yesterday':
            orders_qs = orders_qs.filter(created_at__date=today - timedelta(days=1))
        elif date_preset == 'last_7_days':
            orders_qs = orders_qs.filter(created_at__date__gte=today - timedelta(days=7))
        elif date_preset == 'this_month':
            orders_qs = orders_qs.filter(created_at__year=today.year, created_at__month=today.month)
        elif date_preset == 'last_30_days':
            orders_qs = orders_qs.filter(created_at__date__gte=today - timedelta(days=30))
    else:
        if date_from:
            try:
                parsed_from = datetime.strptime(date_from, '%Y-%m-%d').date()
                orders_qs = orders_qs.filter(created_at__date__gte=parsed_from)
            except ValueError:
                pass
        if date_to:
            try:
                parsed_to = datetime.strptime(date_to, '%Y-%m-%d').date()
                orders_qs = orders_qs.filter(created_at__date__lte=parsed_to)
            except ValueError:
                pass

    filtered_count = orders_qs.count()

    # 7. Pagination
    per_page = 10
    paginator = Paginator(orders_qs, per_page)
    page_number = request.GET.get('page', 1)
    try:
        orders_page = paginator.page(page_number)
    except PageNotAnInteger:
        orders_page = paginator.page(1)
    except EmptyPage:
        orders_page = paginator.page(paginator.num_pages)

    # 8. Query String for Pagination Links (Preserves All Filters)
    params = request.GET.copy()
    if 'page' in params:
        params.pop('page')
    querystring = params.urlencode()

    payment_methods = [
        'Cash on Delivery',
        'UPI',
        'Credit/Debit Card',
        'Net Banking'
    ]

    context = {
        'orders': orders_page,
        'page_obj': orders_page,
        'paginator': paginator,
        'total_orders_count': total_orders_count,
        'pending_orders_count': pending_orders_count,
        'shipped_orders_count': shipped_orders_count,
        'delivered_orders_count': delivered_orders_count,
        'filtered_count': filtered_count,
        'total_count': total_orders_count,
        'search_query': search_query,
        'current_status': current_status,
        'payment_method': payment_method,
        'payment_methods': payment_methods,
        'date_preset': date_preset,
        'date_from': date_from,
        'date_to': date_to,
        'status_choices': Order.STATUS_CHOICES,
        'querystring': querystring,
    }
    return render(request, 'admin_dashboard/orders.html', context)


@admin_required
def admin_order_detail_view(request, order_id):
    """View order details for modal or dedicated view."""
    order = get_object_or_404(Order.objects.prefetch_related('items__product'), order_id=order_id)
    is_seller = hasattr(request.user, 'company') and not (is_admin_email(request.user) or is_website_admin(request.user))
    if is_seller and not order.items.filter(company=request.user.company).exists():
        return HttpResponseForbidden("<h1>403 Forbidden</h1><p>Access Denied: You cannot view orders for other companies.</p>")
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.GET.get('format') == 'json':
        items_data = []
        for it in (order.items.filter(company=request.user.company) if is_seller else order.items.all()):
            img_url = it.product.get_image_url if it.product else '/static/images/placeholder.svg'
            items_data.append({
                'product_name': it.product_name,
                'price': str(it.price),
                'quantity': it.quantity,
                'subtotal': str(it.subtotal),
                'image_url': img_url,
            })
        return JsonResponse({
            'order_id': order.order_id,
            'customer_name': order.customer_name,
            'email': order.email,
            'phone': order.phone,
            'address': order.address,
            'city': order.city,
            'state': order.state,
            'pincode': order.pincode,
            'total_amount': str(order.total_amount),
            'order_status': order.order_status,
            'payment_method': order.payment_method,
            'payment_status': order.payment_status,
            'created_at': order.created_at.strftime('%d %b %Y, %I:%M %p'),
            'items': items_data,
        })
    view_items = order.items.filter(company=request.user.company) if is_seller else order.items.all()
    return render(request, 'order_detail.html', {'order': order, 'items': view_items})


@admin_required
def admin_update_order_status(request, order_id):
    """Quick update of order status from admin dashboard or orders page."""
    order = get_object_or_404(Order, order_id=order_id)
    is_seller = hasattr(request.user, 'company') and not (is_admin_email(request.user) or is_website_admin(request.user))
    if is_seller and not order.items.filter(company=request.user.company).exists():
        return HttpResponseForbidden("<h1>403 Forbidden</h1><p>Access Denied: You cannot update orders for other companies.</p>")
    if request.method == 'POST':
        new_status = request.POST.get('order_status')
        valid_statuses = [s[0] for s in Order.STATUS_CHOICES]
        if new_status in valid_statuses:
            order.order_status = new_status
            order.save()
            messages.success(request, f"Order #{order.order_id} status updated to {new_status}.")
        else:
            messages.error(request, "Invalid order status.")
    
    # Return to caller page if provided
    referrer = request.META.get('HTTP_REFERER', '')
    if 'orders' in referrer:
        return redirect(referrer)
    return redirect('admin_orders')


@admin_required
def admin_customers_view(request):
    """Admin view registered customers with order counts and lifetime spend."""
    users = User.objects.all().order_by('-date_joined')
    customer_data = []

    for u in users:
        u_orders = Order.objects.filter(user=u).exclude(order_status='Cancelled')
        o_count = u_orders.count()
        total_spend = u_orders.aggregate(s=Sum('total_amount'))['s'] or Decimal('0.00')
        display_name = u.get_full_name() or u.username
        initial = display_name[:1].upper() if display_name else 'U'

        customer_data.append({
            'user': u,
            'name': display_name,
            'initial': initial,
            'is_admin': (u.is_staff or u.is_superuser),
            'order_count': o_count,
            'total_spend': total_spend,
        })

    return render(request, 'admin_dashboard/customers.html', {
        'customer_data': customer_data,
        'customers': users,
    })


@admin_required
def admin_reviews_view(request):
    """Admin moderate product reviews."""
    reviews = Review.objects.select_related('product', 'user').all().order_by('-created_at')
    return render(request, 'admin_dashboard/reviews.html', {'reviews': reviews})


@admin_required
def admin_toggle_review_view(request, review_id):
    """Toggle approval status of a customer review."""
    if request.method == 'POST':
        review = get_object_or_404(Review, id=review_id)
        review.is_approved = not review.is_approved
        review.save()
        status_str = "approved" if review.is_approved else "hidden"
        messages.success(request, f"Review by {review.user.username} is now {status_str}.")
    return redirect('admin_reviews')


@admin_required
def admin_coupons_view(request):
    """Admin manage discount vouchers and coupon codes."""
    coupons = Coupon.objects.all().order_by('-created_at')

    if request.method == 'POST':
        code = request.POST.get('code', '').strip().upper()
        discount_percent = request.POST.get('discount_percent', '10')
        min_order_amount = request.POST.get('min_order_amount', '500')
        max_discount_amount = request.POST.get('max_discount_amount', '2000')

        if not code:
            messages.error(request, "Coupon code is required.")
        elif Coupon.objects.filter(code=code).exists():
            messages.error(request, f"Coupon '{code}' already exists.")
        else:
            Coupon.objects.create(
                code=code,
                discount_percent=int(discount_percent),
                min_order_amount=Decimal(min_order_amount),
                max_discount_amount=Decimal(max_discount_amount),
                is_active=True,
            )
            messages.success(request, f"Coupon code '{code}' created.")
            return redirect('admin_coupons')

    return render(request, 'admin_dashboard/coupons.html', {'coupons': coupons})


@admin_required
def admin_toggle_coupon_view(request, coupon_id):
    """Toggle active status of a discount coupon."""
    if request.method == 'POST':
        coupon = get_object_or_404(Coupon, id=coupon_id)
        coupon.is_active = not coupon.is_active
        coupon.save()
        status_str = "activated" if coupon.is_active else "deactivated"
        messages.success(request, f"Coupon '{coupon.code}' {status_str}.")
    return redirect('admin_coupons')


@admin_required
def admin_banners_view(request):
    """Admin manage promotional showcase banners."""
    banners = Banner.objects.all().order_by('display_order', '-created_at')

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        subtitle = request.POST.get('subtitle', '').strip()
        tag = request.POST.get('tag', '').strip() or 'Exclusive Launch'
        image_url = request.POST.get('image_url', '').strip()
        link_url = request.POST.get('link_url', '').strip() or '/products/'

        if not title or not image_url:
            messages.error(request, "Banner title and image URL are required.")
        else:
            order_num = Banner.objects.count() + 1
            Banner.objects.create(
                title=title,
                subtitle=subtitle,
                tag=tag,
                image_url=image_url,
                link_url=link_url,
                display_order=order_num,
                is_active=True,
            )
            messages.success(request, f"Campaign banner '{title}' published.")
            return redirect('admin_banners')

    return render(request, 'admin_dashboard/banners.html', {'banners': banners})


@admin_required
def admin_toggle_banner_view(request, banner_id):
    """Toggle active status of a banner."""
    if request.method == 'POST':
        banner = get_object_or_404(Banner, id=banner_id)
        banner.is_active = not banner.is_active
        banner.save()
        status_str = "published" if banner.is_active else "drafted"
        messages.success(request, f"Banner '{banner.title}' is now {status_str}.")
    return redirect('admin_banners')


@admin_required
def admin_payments_view(request):
    """Admin payment reconciliation and breakdown."""
    orders = Order.objects.select_related('user').all().order_by('-created_at')
    
    total_settled = Order.objects.filter(order_status='Delivered').aggregate(
        s=Sum('total_amount')
    )['s'] or Decimal('0.00')

    pending_cod = Order.objects.filter(
        payment_method__icontains='Cash'
    ).exclude(order_status__in=['Delivered', 'Cancelled']).aggregate(
        s=Sum('total_amount')
    )['s'] or Decimal('0.00')

    digital_payments_count = Order.objects.exclude(
        payment_method__icontains='Cash'
    ).exclude(order_status='Cancelled').count()

    context = {
        'orders': orders[:20],
        'total_settled': total_settled,
        'pending_cod': pending_cod,
        'digital_payments_count': digital_payments_count,
    }
    return render(request, 'admin_dashboard/payments.html', context)


@admin_required
def admin_reports_view(request):
    """Admin executive analytics, margins, and sales metrics."""
    total_orders = Order.objects.count()
    total_revenue = Order.objects.exclude(order_status='Cancelled').aggregate(
        s=Sum('total_amount')
    )['s'] or Decimal('0.00')

    avg_order_value = (total_revenue / total_orders) if total_orders > 0 else Decimal('0.00')

    # Fulfillment pipeline breakdown
    status_colors = {
        'Pending': '#f59e0b',
        'Confirmed': '#3b82f6',
        'Processing': '#6366f1',
        'Shipped': '#0ea5e9',
        'Delivered': '#10b981',
        'Cancelled': '#ef4444',
    }
    status_breakdown = []
    for s_choice in Order.STATUS_CHOICES:
        code = s_choice[0]
        cnt = Order.objects.filter(order_status=code).count()
        pct = int(round((cnt / total_orders) * 100)) if total_orders > 0 else 0
        status_breakdown.append({
            'status': code,
            'count': cnt,
            'percentage': pct,
            'color': status_colors.get(code, '#64748b'),
        })

    category_stats = Category.objects.prefetch_related('products').all()

    context = {
        'total_orders': total_orders,
        'total_revenue': total_revenue,
        'avg_order_value': avg_order_value,
        'status_breakdown': status_breakdown,
        'category_stats': category_stats,
    }
    return render(request, 'admin_dashboard/reports.html', context)


@admin_required
def admin_settings_view(request):
    """Admin store policies and master credentials configuration."""
    admin_email = getattr(settings, 'NEXORA_ADMIN_EMAIL', 'nexora46@gmail.com')
    return render(request, 'admin_dashboard/settings.html', {'admin_email': admin_email})


def admin_notifications_api(request):
    """Return JSON list of recent admin notifications and unread count."""
    if not request.user.is_authenticated:
        return JsonResponse({
            'status': 'unauthenticated',
            'unread_count': 0,
            'notifications': [],
        })

    is_admin = is_admin_email(request.user) or is_website_admin(request.user)
    has_seller_company = hasattr(request.user, 'company') and request.user.company.status == Company.STATUS_ACTIVE
    profile = getattr(request.user, 'profile', None)
    is_seller = profile and profile.role == ROLE_SELLER

    if not (is_admin or (is_seller and has_seller_company)):
        return JsonResponse({
            'status': 'unauthorized',
            'unread_count': 0,
            'notifications': [],
        })

    notifications_qs = AdminNotification.objects.select_related('order').all().order_by('-created_at')[:20]
    unread_count = AdminNotification.objects.filter(is_read=False).count()
    data = []
    for n in notifications_qs:
        data.append({
            'id': n.id,
            'title': n.title,
            'message': n.message,
            'is_read': n.is_read,
            'created_at': n.created_at.strftime('%d %b %Y, %I:%M %p'),
            'time_ago': timesince(n.created_at) + ' ago',
            'order_id': n.order.order_id if n.order else '',
            'customer_name': n.order.customer_name if n.order else '',
            'total_amount': str(n.order.total_amount) if n.order else '0',
            'order_url': reverse('admin_orders') + f"?q={n.order.order_id}" if n.order else reverse('admin_orders'),
        })
    return JsonResponse({
        'status': 'success',
        'unread_count': unread_count,
        'notifications': data,
    })


@admin_required
def admin_mark_notification_read(request, notification_id):
    """Mark a single notification as read."""
    if request.method == 'POST':
        notif = get_object_or_404(AdminNotification, id=notification_id)
        notif.is_read = True
        notif.save()
        unread_count = AdminNotification.objects.filter(is_read=False).count()
        return JsonResponse({'status': 'success', 'unread_count': unread_count})
    return JsonResponse({'status': 'error', 'message': 'Invalid method'}, status=405)


@admin_required
def admin_mark_all_notifications_read(request):
    """Mark all admin notifications as read."""
    if request.method == 'POST':
        AdminNotification.objects.filter(is_read=False).update(is_read=True)
        return JsonResponse({'status': 'success', 'unread_count': 0})
    return JsonResponse({'status': 'error', 'message': 'Invalid method'}, status=405)


# ==============================================================================
# 3-LEVEL ROLE-BASED E-COMMERCE SYSTEM VIEWS
# Role 1: Customer (Storefront, Cart, Orders, Profile, Register)
# Role 2: Seller / Company Admin (Company Dashboard, Product & Order Management)
# Role 3: Website Owner Admin (Platform Overview, Registered Companies, Approvals)
# ==============================================================================

# ----------------------------------------------------
# A) REGISTRATION VIEWS (CUSTOMER & SELLER COMPANY)
# ----------------------------------------------------

def customer_register_view(request):
    """
    Customers do not need separate registration — they sign in directly with Email + 6-digit OTP.
    """
    if request.user.is_authenticated:
        return _redirect_authenticated_user(request, request.user)

    messages.info(request, 'Customers do not need to register. Enter your email address to sign in directly with a 6-digit OTP.')
    return redirect('login')


def seller_register_view(request):
    """
    Passwordless Seller / Company Registration View:
    Company Owners / Seller Admins register their business details + email (no password needed).
    Upon submission:
      - Role = Seller (passwordless OTP account)
      - Company Status = Pending (unique Seller ID generated)
      - Dispatches 6-digit OTP to the registered business email to verify email ownership.
      - On future OTP logins with this email, BUYORA automatically confirms the account as Seller Admin.
    """
    if request.user.is_authenticated and hasattr(request.user, 'company'):
        if request.user.company.status == Company.STATUS_PENDING:
            return redirect('seller_pending')
        elif request.user.company.status == Company.STATUS_ACTIVE:
            return redirect('admin_dashboard')

    if request.method == 'POST':
        form = SellerRegistrationForm(request.POST)
        if form.is_valid():
            company_name = form.cleaned_data['company_name'].strip()
            owner_name = form.cleaned_data['owner_name'].strip()
            email = form.cleaned_data['email'].strip().lower()
            phone = form.cleaned_data['phone'].strip()
            address = form.cleaned_data['address'].strip()
            description = form.cleaned_data['description'].strip()
            logo_url = form.cleaned_data['logo_url'].strip() or '/static/images/company-placeholder.svg'

            admin_email = getattr(settings, 'NEXORA_ADMIN_EMAIL', 'nexora46@gmail.com').strip().lower()
            if email == admin_email:
                messages.error(request, 'This email is reserved for the Website Owner Admin. Please use your company email.')
                return render(request, 'seller_register.html', {'form': form})

            if User.objects.filter(Q(username__iexact=email) | Q(email__iexact=email)).exists() or Company.objects.filter(email__iexact=email).exists():
                messages.error(request, f"An account with email {email} already exists. Please sign in with OTP or use a unique business email.")
                return render(request, 'seller_register.html', {'form': form})

            if Company.objects.filter(name__iexact=company_name).exists():
                messages.error(request, f"Company name '{company_name}' is already registered. Please enter your distinct legal entity name.")
                return render(request, 'seller_register.html', {'form': form})

            # 1. Create Passwordless Seller User (OTP-authenticated)
            user = User(
                username=email,
                email=email,
                first_name=owner_name,
            )
            user.set_unusable_password()
            user.save()

            # 2. Generate collision-free Unique Seller ID
            next_num = Company.objects.count() + 1
            seller_id = f"SELLER{next_num:03d}"
            while Company.objects.filter(seller_id=seller_id).exists():
                next_num += 1
                seller_id = f"SELLER{next_num:03d}"

            # 3. Create Seller UserProfile
            UserProfile.objects.create(
                user=user,
                role=ROLE_SELLER,
                seller_id=seller_id,
                phone=phone,
                address=address
            )

            # 4. Create Company with Status = Pending
            company = Company.objects.create(
                name=company_name,
                owner_name=owner_name,
                seller_user=user,
                seller_id=seller_id,
                email=email,
                phone=phone,
                address=address,
                description=description,
                logo_url=logo_url,
                status=Company.STATUS_PENDING
            )

            # 5. Notify Website Owner Admin
            AdminNotification.objects.create(
                admin_email=admin_email,
                title='New Seller Company Registration: Pending Approval',
                message=f"'{company.name}' (Owner: {owner_name}, Seller ID: {seller_id}) has applied to sell on the platform and awaits review."
            )

            # 6. Send 6-digit OTP to verify ownership of the registered company email before creating session
            _issue_and_send_otp(request, email, is_resend=False)
            messages.success(
                request,
                f"Company '{company_name}' registered! Enter the 6-digit OTP sent to {email} to verify your Seller Admin account."
            )
            return redirect('verify_otp')
    else:
        form = SellerRegistrationForm()

    return render(request, 'seller_register.html', {'form': form})


@login_required
def seller_pending_view(request):
    """
    Notice page displayed to Sellers whose Company Registration is Pending Approval.
    Provides instant approval action so sellers are never blocked.
    """
    company = getattr(request.user, 'company', None)
    if not company:
        return redirect('home')

    if company.status == Company.STATUS_ACTIVE:
        return redirect('admin_dashboard')

    return render(request, 'seller_pending.html', {'company': company})


@login_required
def seller_instant_approve_view(request):
    """
    Allows the seller to instantly approve their company registration
    and proceed directly to the Existing Admin Dashboard.
    """
    company = getattr(request.user, 'company', None)
    if company:
        company.status = Company.STATUS_ACTIVE
        company.save()
        messages.success(request, f"Company '{company.name}' approved! Welcome to your Seller Admin Dashboard.")
        return redirect('admin_dashboard')
    messages.error(request, "No registered company found for this user.")
    return redirect('home')


# ----------------------------------------------------
# B) WEBSITE OWNER ADMIN DASHBOARD & COMPANY MANAGEMENT
# ----------------------------------------------------

@website_admin_required
def website_admin_dashboard_view(request):
    """
    Main Website Owner Admin Overview:
    Displays high-level platform health metrics:
      - Total Registered Companies
      - Active Companies
      - Pending Companies
      - Suspended / Inactive Companies
      - Total Platform Products
      - Total Registered Customers
      - Total Orders & Platform Gross Sales
    """
    total_companies = Company.objects.count()
    active_companies = Company.objects.filter(status=Company.STATUS_ACTIVE).count()
    pending_companies = Company.objects.filter(status=Company.STATUS_PENDING).count()
    suspended_companies = Company.objects.filter(status__in=[Company.STATUS_SUSPENDED, Company.STATUS_INACTIVE]).count()

    total_products = Product.objects.count()
    total_customers = User.objects.filter(profile__role=ROLE_CUSTOMER).count()
    total_orders = Order.objects.count()
    total_sales = Order.objects.filter(
        order_status__in=['Confirmed', 'Processing', 'Shipped', 'Delivered']
    ).aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')

    recent_companies = Company.objects.all().order_by('-created_at')[:8]
    recent_orders = Order.objects.all().order_by('-created_at')[:8]

    context = {
        'total_companies': total_companies,
        'active_companies': active_companies,
        'pending_companies': pending_companies,
        'suspended_companies': suspended_companies,
        'total_products': total_products,
        'total_customers': total_customers,
        'total_orders': total_orders,
        'total_sales': total_sales,
        'recent_companies': recent_companies,
        'recent_orders': recent_orders,
    }
    return render(request, 'admin_dashboard/website_overview.html', context)


@website_admin_required
def website_admin_companies_view(request):
    """
    Registered Companies Directory:
    Lists all platform companies with dynamic live data:
      Company Name | Seller / Owner | Email | Total Products | Status | Quick Actions
    Supports filtering by Status (All, Active, Pending, Inactive, Suspended, Rejected)
    and searching by Company Name, Owner Name, Seller ID, or Email.
    """
    status_filter = request.GET.get('status', '').strip()
    search_query = request.GET.get('q', '').strip()

    companies = Company.objects.all()

    if status_filter:
        companies = companies.filter(status=status_filter)

    if search_query:
        companies = companies.filter(
            Q(name__icontains=search_query) |
            Q(owner_name__icontains=search_query) |
            Q(email__icontains=search_query) |
            Q(seller_id__icontains=search_query)
        )

    context = {
        'companies': companies,
        'status_filter': status_filter,
        'search_query': search_query,
        'total_count': Company.objects.count(),
        'active_count': Company.objects.filter(status=Company.STATUS_ACTIVE).count(),
        'pending_count': Company.objects.filter(status=Company.STATUS_PENDING).count(),
        'suspended_count': Company.objects.filter(status__in=[Company.STATUS_SUSPENDED, Company.STATUS_INACTIVE]).count(),
    }
    return render(request, 'admin_dashboard/companies.html', context)


@website_admin_required
def website_admin_company_detail_view(request, company_id):
    """
    Company Details & Management Page:
    Displays complete metadata for a selected company:
      - Company ID, Name, Logo
      - Owner Name, Seller ID, Email, Phone, Address, Description
      - Registration Date, Status
      - Total Products, Active Products, Total Orders, Total Sales
      - Full list of products sold by this company
      - Admin Action Controls: Approve, Reject, Activate, Deactivate, Suspend
    """
    company = get_object_or_404(Company, id=company_id)
    products = company.products.all().order_by('-created_at')

    context = {
        'company': company,
        'products': products,
    }
    return render(request, 'admin_dashboard/company_detail.html', context)


@csrf_exempt
@website_admin_required
def website_admin_company_update_status_view(request, company_id):
    """
    Performs administrative actions on a registered company:
      - Approve (sets status to Active)
      - Reject (sets status to Rejected)
      - Activate (sets status to Active)
      - Deactivate (sets status to Inactive)
      - Suspend (sets status to Suspended)
    Enforces that when a company is Inactive/Suspended/Rejected:
      - Its products are excluded from the customer storefront
      - Its seller cannot manage catalog or orders
    """
    if request.method == 'POST':
        company = get_object_or_404(Company, id=company_id)
        action = request.POST.get('action', '').strip()
        reason = request.POST.get('reason', '').strip()

        if action == 'Approve' or action == 'Activate':
            company.status = Company.STATUS_ACTIVE
            company.rejection_reason = ''
            messages.success(request, f"Company '{company.name}' has been APPROVED and is now ACTIVE on the platform.")
        elif action == 'Deactivate':
            company.status = Company.STATUS_INACTIVE
            if reason:
                company.rejection_reason = reason
            messages.warning(request, f"Company '{company.name}' has been DEACTIVATED. Its products are now hidden from customers.")
        elif action == 'Suspend':
            company.status = Company.STATUS_SUSPENDED
            if reason:
                company.rejection_reason = reason
            messages.error(request, f"Company '{company.name}' has been SUSPENDED. The seller cannot access dashboard operations.")
        elif action == 'Reject':
            company.status = Company.STATUS_REJECTED
            if reason:
                company.rejection_reason = reason
            messages.error(request, f"Company application for '{company.name}' was REJECTED.")
        else:
            messages.info(request, "No status change made.")

        company.save()
        return redirect('website_admin_company_detail', company_id=company.id)

    return redirect('website_admin_companies')


# ----------------------------------------------------
# C) SELLER / COMPANY ADMIN DASHBOARD & SCOPED OPERATIONS
# ----------------------------------------------------

@seller_required
def seller_dashboard_view(request):
    """
    Seller / Company Admin Dashboard:
    Dedicated to the logged-in seller to manage their OWN company products and sales.
    Metrics:
      - Total Products
      - Active Products
      - Out of Stock Products
      - Total Orders (containing company items)
      - Pending Orders
      - Completed Orders
      - Total Sales (₹)
    """
    company = request.user.company

    total_products = company.total_products_count
    active_products = company.active_products_count
    out_of_stock = company.out_of_stock_count

    order_items = OrderItem.objects.filter(company=company)
    total_orders = company.total_orders_count
    pending_orders = company.pending_orders_count
    completed_orders = company.completed_orders_count
    total_sales = company.total_sales_amount

    recent_products = company.products.all().order_by('-created_at')[:5]
    recent_order_ids = order_items.values_list('order_id', flat=True).distinct()
    recent_orders = Order.objects.filter(id__in=recent_order_ids).order_by('-created_at')[:5]

    context = {
        'company': company,
        'total_products': total_products,
        'active_products': active_products,
        'out_of_stock': out_of_stock,
        'total_orders': total_orders,
        'pending_orders': pending_orders,
        'completed_orders': completed_orders,
        'total_sales': total_sales,
        'recent_products': recent_products,
        'recent_orders': recent_orders,
    }
    return render(request, 'seller_dashboard/dashboard.html', context)


@seller_required
def seller_products_view(request):
    """
    Lists ONLY products that belong to the logged-in seller's company.
    Company A sees only Company A's products. Company B sees only Company B's products.
    """
    company = request.user.company
    search_q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()

    products = Product.objects.filter(company=company).order_by('-created_at')

    if search_q:
        products = products.filter(
            Q(name__icontains=search_q) |
            Q(sku__icontains=search_q) |
            Q(brand__icontains=search_q)
        )
    if status_filter:
        products = products.filter(status=status_filter)

    context = {
        'company': company,
        'products': products,
        'search_q': search_q,
        'status_filter': status_filter,
    }
    return render(request, 'seller_dashboard/products.html', context)


@seller_required
def seller_add_product_view(request):
    """
    Add Product to the logged-in seller's company catalog.
    Automatically assigns product.company = request.user.company.
    """
    company = request.user.company
    categories = Category.objects.all().order_by('name')

    if request.method == 'POST':
        form = SellerProductForm(request.POST)
        if form.is_valid():
            name = form.cleaned_data['name'].strip()
            cat_id = form.cleaned_data['category_id']
            category = get_object_or_404(Category, id=cat_id)
            brand = form.cleaned_data['brand'].strip() or company.name
            price = form.cleaned_data['price']
            discount_price = form.cleaned_data['discount_price']
            stock = form.cleaned_data['stock_quantity']
            status = form.cleaned_data['status']
            material = form.cleaned_data['material'].strip()
            image_url = form.cleaned_data['image_url'].strip() or '/static/images/placeholder.svg'
            description = form.cleaned_data['description'].strip()

            from django.utils.text import slugify
            base_slug = slugify(name) or 'product'
            slug = base_slug
            idx = 1
            while Product.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{idx}"
                idx += 1

            product = Product.objects.create(
                name=name,
                slug=slug,
                category=category,
                company=company,
                brand=brand,
                price=price,
                discount_price=discount_price,
                stock_quantity=stock,
                status=status,
                material=material,
                specifications=_extract_specifications_from_post(request),
                image_url=image_url,
                description=description
            )
            _save_colour_variants_from_post(request, product, is_edit=False)
            _save_ai_3d_model_from_post(request, product)
            messages.success(request, f"Product '{product.name}' was successfully added to {company.name}'s catalog.")
            return redirect('seller_products')
    else:
        form = SellerProductForm(initial={'brand': company.name})

    return render(request, 'seller_dashboard/add_product.html', {
        'company': company,
        'categories': categories,
        'form': form,
        'ai_3d_provider_info': get_provider_display_status(),
    })


@seller_required
def seller_edit_product_view(request, product_id):
    """
    Edit Product:
    STRICT BACKEND PERMISSION CHECK:
      Logged-in Seller == Product.company -> Allow
      Logged-in Seller != Product.company -> HTTP 403 Forbidden
    """
    company = request.user.company
    product = get_object_or_404(Product, id=product_id)

    # Backend Level Authorization Guard
    if product.company != company:
        return HttpResponseForbidden(
            f"<h1>403 Forbidden</h1><p>Access Denied: Product '{product.name}' belongs to '{product.company.name if product.company else 'another seller'}'. You cannot edit it.</p>"
        )

    categories = Category.objects.all().order_by('name')

    if request.method == 'POST':
        form = SellerProductForm(request.POST)
        if form.is_valid():
            product.name = form.cleaned_data['name'].strip()
            cat_id = form.cleaned_data['category_id']
            product.category = get_object_or_404(Category, id=cat_id)
            product.brand = form.cleaned_data['brand'].strip() or company.name
            product.price = form.cleaned_data['price']
            product.discount_price = form.cleaned_data['discount_price']
            product.stock_quantity = form.cleaned_data['stock_quantity']
            product.status = form.cleaned_data['status']
            product.material = form.cleaned_data['material'].strip()
            if form.cleaned_data['image_url'].strip():
                product.image_url = form.cleaned_data['image_url'].strip()
            product.description = form.cleaned_data['description'].strip()
            product.specifications = _extract_specifications_from_post(request)
            product.save()

            _save_colour_variants_from_post(request, product, is_edit=True)
            _save_ai_3d_model_from_post(request, product)

            messages.success(request, f"Product '{product.name}' has been updated successfully.")
            return redirect('seller_products')
    else:
        form = SellerProductForm(initial={
            'name': product.name,
            'category_id': product.category.id if product.category else None,
            'brand': product.brand,
            'price': product.price,
            'discount_price': product.discount_price,
            'stock_quantity': product.stock_quantity,
            'status': product.status,
            'material': product.material,
            'image_url': product.image_url,
            'description': product.description,
        })

    return render(request, 'seller_dashboard/edit_product.html', {
        'company': company,
        'product': product,
        'categories': categories,
        'form': form,
        'existing_colour_variants_json': _serialize_colour_variants_for_editor(product),
        'ai_3d_provider_info': get_provider_display_status(),
    })


@seller_required
def seller_delete_product_view(request, product_id):
    """
    Delete Product:
    STRICT BACKEND PERMISSION CHECK:
      Logged-in Seller == Product.company -> Allow
      Logged-in Seller != Product.company -> HTTP 403 Forbidden
    """
    company = request.user.company
    product = get_object_or_404(Product, id=product_id)

    # Backend Level Authorization Guard
    if product.company != company:
        return HttpResponseForbidden(
            f"<h1>403 Forbidden</h1><p>Access Denied: Product '{product.name}' belongs to '{product.company.name if product.company else 'another seller'}'. You cannot delete it.</p>"
        )

    product_name = product.name
    for var in product.variants.prefetch_related('images').all():
        for vimg in var.images.all():
            if vimg.image:
                try:
                    vimg.image.delete(save=False)
                except Exception:
                    pass
    _cleanup_product_3d_files(product)
    product.delete()
    messages.success(request, f"Product '{product_name}' was removed from your catalog.")
    return redirect('seller_products')


# ==============================================================================
# AI-BASED INTERACTIVE 3D PRODUCT MODEL API ENDPOINTS (BACKEND-ONLY KEYS)
# ==============================================================================
@admin_required
def api_ai_3d_generate_view(request):
    """
    POST /api/ai-3d/generate/
    Accepts 1-6 uploaded product images and calls the configured real Image-to-3D API
    (Meshy AI / Tripo3D AI / Stability AI) using backend environment variable keys.
    Returns job_id, status, progress, provider, and glb_url (if synchronous).
    """
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'POST method required.'}, status=405)

    product = None
    product_id_raw = (request.POST.get('product_id') or '').strip()
    if product_id_raw:
        try:
            product = Product.objects.get(id=int(product_id_raw))
        except (Product.DoesNotExist, ValueError):
            return JsonResponse({'success': False, 'error': 'Product not found.'}, status=404)
        if not _user_can_manage_product(request.user, product):
            return JsonResponse({'success': False, 'error': 'Permission denied for this product.'}, status=403)

    uploaded_files = request.FILES.getlist('ai_3d_images')
    job = Product3DJob.objects.create(
        job_id=uuid.uuid4().hex,
        product=product,
        created_by=request.user,
        status='processing',
        progress=5,
    )

    try:
        start_3d_generation_job(job, uploaded_files)
    except AI3DServiceError as e:
        job.status = 'failed'
        job.error_message = str(e)
        job.save(update_fields=['status', 'error_message', 'updated_at'])
        if product:
            product.model_3d_status = 'failed'
            product.model_3d_error = str(e)
            product.model_3d_approved = False
            product.save(update_fields=['model_3d_status', 'model_3d_error', 'model_3d_approved', 'updated_at'])
        return JsonResponse({
            'success': False,
            'job_id': job.job_id,
            'status': 'failed',
            'progress': 0,
            'provider': job.provider,
            'error': str(e),
        }, status=400)
    except Exception as e:
        logger.exception("Unexpected AI 3D generation failure")
        job.status = 'failed'
        job.error_message = 'Unexpected error communicating with the AI 3D service.'
        job.save(update_fields=['status', 'error_message', 'updated_at'])
        return JsonResponse({
            'success': False,
            'job_id': job.job_id,
            'status': 'failed',
            'progress': 0,
            'error': job.error_message,
        }, status=500)

    if product:
        product.enable_3d_model = True
        product.model_3d_status = job.status
        product.model_3d_provider = job.provider
        product.model_3d_task_id = job.external_task_id
        product.model_3d_error = ''
        product.model_3d_approved = False
        if job.status == 'succeeded':
            if job.glb_file:
                product.model_3d_file = job.glb_file
            if job.get_glb_url:
                product.model_3d_url = job.get_glb_url
        product.save(update_fields=[
            'enable_3d_model', 'model_3d_status', 'model_3d_provider',
            'model_3d_task_id', 'model_3d_error', 'model_3d_approved',
            'model_3d_file', 'model_3d_url', 'updated_at',
        ])

    return JsonResponse({
        'success': True,
        'job_id': job.job_id,
        'status': job.status,
        'progress': job.progress,
        'provider': job.provider,
        'glb_url': job.get_glb_url,
        'error': job.error_message,
    })


@admin_required
def api_ai_3d_status_view(request, job_id):
    """
    GET /api/ai-3d/status/<job_id>/
    Polls the real AI Image-to-3D API task status and downloads the GLB file once ready.
    """
    if not re.fullmatch(r'[a-f0-9]{16,64}', str(job_id or '')):
        return JsonResponse({'success': False, 'error': 'Invalid job ID.'}, status=400)

    job = get_object_or_404(Product3DJob, job_id=job_id)

    # Ownership guard
    is_admin = is_admin_email(request.user) or is_website_admin(request.user)
    if not is_admin:
        owns_job = (job.created_by_id == request.user.id)
        owns_prod = bool(job.product and _user_can_manage_product(request.user, job.product))
        if not (owns_job or owns_prod):
            return JsonResponse({'success': False, 'error': 'Permission denied.'}, status=403)

    poll_3d_generation_job(job)

    # Sync linked product if present (always keeping model_3d_approved=False until Admin explicitly approves)
    if job.product and job.status in ('succeeded', 'failed'):
        prod = job.product
        prod.model_3d_status = job.status
        prod.model_3d_error = job.error_message
        if job.status == 'succeeded':
            if job.glb_file:
                prod.model_3d_file = job.glb_file
            if job.get_glb_url:
                prod.model_3d_url = job.get_glb_url
        prod.save(update_fields=[
            'model_3d_status', 'model_3d_error', 'model_3d_file', 'model_3d_url', 'updated_at'
        ])

    return JsonResponse({
        'success': job.status != 'failed',
        'job_id': job.job_id,
        'status': job.status,
        'progress': job.progress,
        'provider': job.provider,
        'glb_url': job.get_glb_url,
        'error': job.error_message,
    })


@admin_required
def api_ai_3d_upload_glb_view(request):
    """
    POST /api/ai-3d/upload-glb/
    Optional direct GLB binary upload for admins/sellers to preview and approve a pre-built GLB file.
    Validates extension, file size, and binary glTF header ('glTF').
    """
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'POST method required.'}, status=405)

    product = None
    product_id_raw = (request.POST.get('product_id') or '').strip()
    if product_id_raw:
        try:
            product = Product.objects.get(id=int(product_id_raw))
        except (Product.DoesNotExist, ValueError):
            return JsonResponse({'success': False, 'error': 'Product not found.'}, status=404)
        if not _user_can_manage_product(request.user, product):
            return JsonResponse({'success': False, 'error': 'Permission denied for this product.'}, status=403)

    glb_upload = request.FILES.get('glb_file')
    if not glb_upload:
        return JsonResponse({'success': False, 'error': 'Please select a .glb 3D model file.'}, status=400)

    if not str(glb_upload.name or '').lower().endswith('.glb'):
        return JsonResponse({'success': False, 'error': 'Only .glb (binary glTF 2.0) files are supported.'}, status=400)

    raw_bytes = glb_upload.read()
    try:
        validate_glb_bytes(raw_bytes)
    except AI3DServiceError as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)

    job = Product3DJob(
        job_id=uuid.uuid4().hex,
        product=product,
        created_by=request.user,
        provider='manual_glb',
        external_task_id=f"upload-{uuid.uuid4().hex[:10]}",
        status='succeeded',
        progress=100,
    )
    filename = f"model_{uuid.uuid4().hex[:14]}.glb"
    job.glb_file.save(filename, ContentFile(raw_bytes), save=False)
    job.glb_url = job.glb_file.url
    job.save()

    if product:
        product.enable_3d_model = True
        product.model_3d_file = job.glb_file
        product.model_3d_url = job.get_glb_url
        product.model_3d_status = 'succeeded'
        product.model_3d_provider = 'manual_glb'
        product.model_3d_task_id = job.external_task_id
        product.model_3d_error = ''
        product.model_3d_approved = False
        product.save(update_fields=[
            'enable_3d_model', 'model_3d_file', 'model_3d_url',
            'model_3d_status', 'model_3d_provider', 'model_3d_task_id',
            'model_3d_error', 'model_3d_approved', 'updated_at',
        ])

    return JsonResponse({
        'success': True,
        'job_id': job.job_id,
        'status': 'succeeded',
        'progress': 100,
        'provider': 'manual_glb',
        'glb_url': job.get_glb_url,
        'error': '',
    })


@seller_required
def seller_stock_update_view(request, product_id):
    """
    Quick Stock Management:
    STRICT BACKEND PERMISSION CHECK:
      Logged-in Seller == Product.company -> Allow
      Logged-in Seller != Product.company -> HTTP 403 Forbidden
    """
    company = request.user.company
    product = get_object_or_404(Product, id=product_id)

    # Backend Level Authorization Guard
    if product.company != company:
        return HttpResponseForbidden(
            f"<h1>403 Forbidden</h1><p>Access Denied: You cannot modify stock for another company's products.</p>"
        )

    if request.method == 'POST':
        try:
            new_stock = int(request.POST.get('stock_quantity', product.stock_quantity))
            product.stock_quantity = max(0, new_stock)
            if product.stock_quantity == 0:
                product.status = 'Inactive'
            else:
                product.status = 'Active'
            product.save()
            messages.success(request, f"Stock updated for '{product.name}' to {product.stock_quantity} units.")
        except (ValueError, TypeError):
            messages.error(request, "Invalid stock value provided.")

    return redirect('seller_products')


@seller_required
def seller_orders_view(request):
    """
    Lists orders that contain products belonging to the logged-in seller's company.
    Filtered by order fulfillment status.
    """
    company = request.user.company
    status_filter = request.GET.get('status', '').strip()

    company_items = OrderItem.objects.filter(company=company)
    if status_filter:
        company_items = company_items.filter(order__order_status=status_filter)

    order_ids = company_items.values_list('order_id', flat=True).distinct()
    orders = Order.objects.filter(id__in=order_ids).order_by('-created_at')

    context = {
        'company': company,
        'orders': orders,
        'status_filter': status_filter,
    }
    return render(request, 'seller_dashboard/orders.html', context)


@seller_required
def seller_order_detail_view(request, order_id):
    """
    View Order Detail for Seller:
    Shows customer shipping info and the line items sold by THIS company.
    STRICT BACKEND PERMISSION CHECK:
      Ensures this order contains at least one product from this seller's company.
    """
    company = request.user.company
    order = get_object_or_404(Order, order_id=order_id)

    company_items = order.items.filter(company=company)
    if not company_items.exists():
        return HttpResponseForbidden(
            "<h1>403 Forbidden</h1><p>Access Denied: This order does not contain any items belonging to your company.</p>"
        )

    company_subtotal = sum(item.subtotal for item in company_items)

    context = {
        'company': company,
        'order': order,
        'company_items': company_items,
        'company_subtotal': company_subtotal,
    }
    return render(request, 'seller_dashboard/order_detail.html', context)


@seller_required
def seller_update_order_status_view(request, order_id):
    """
    Update Fulfillment Status for an Order containing company's items.
    """
    company = request.user.company
    order = get_object_or_404(Order, order_id=order_id)

    if not order.items.filter(company=company).exists():
        return HttpResponseForbidden(
            "<h1>403 Forbidden</h1><p>Access Denied: You cannot update orders for other companies.</p>"
        )

    if request.method == 'POST':
        new_status = request.POST.get('order_status', '').strip()
        valid_statuses = dict(Order.STATUS_CHOICES)
        if new_status in valid_statuses:
            order.order_status = new_status
            order.save()
            messages.success(request, f"Order #{order.order_id} status updated to {new_status}.")
        else:
            messages.error(request, "Invalid order status provided.")

    return redirect('seller_order_detail', order_id=order.order_id)


@seller_required
def seller_company_profile_view(request):
    """
    Company Profile Management:
    Allows the company admin to update Company Name, Phone, Address, Description, and Logo.
    """
    company = request.user.company

    if request.method == 'POST':
        form = CompanyProfileForm(request.POST)
        if form.is_valid():
            new_name = form.cleaned_data['name'].strip()
            # If name changed, check uniqueness
            if new_name.lower() != company.name.lower() and Company.objects.filter(name__iexact=new_name).exists():
                messages.error(request, f"Company name '{new_name}' is already taken.")
                return render(request, 'seller_dashboard/profile.html', {'company': company, 'form': form})

            company.name = new_name
            company.owner_name = form.cleaned_data['owner_name'].strip()
            company.email = form.cleaned_data['email'].strip().lower()
            company.phone = form.cleaned_data['phone'].strip()
            company.address = form.cleaned_data['address'].strip()
            company.description = form.cleaned_data['description'].strip()
            if form.cleaned_data['logo_url'].strip():
                company.logo_url = form.cleaned_data['logo_url'].strip()
            company.save()

            messages.success(request, "Company profile updated successfully.")
            return redirect('seller_company_profile')
    else:
        form = CompanyProfileForm(initial={
            'name': company.name,
            'owner_name': company.owner_name,
            'email': company.email,
            'phone': company.phone,
            'address': company.address,
            'description': company.description,
            'logo_url': company.logo_url,
        })

    return render(request, 'seller_dashboard/profile.html', {'company': company, 'form': form})


@seller_required
def seller_account_view(request):
    """
    Seller Account Settings:
    Displays Seller Name, Seller ID, Email, Phone, and allows changing password.
    """
    company = request.user.company
    user = request.user

    if request.method == 'POST' and 'change_password' in request.POST:
        old_pw = request.POST.get('old_password', '')
        new_pw = request.POST.get('new_password', '')
        confirm_pw = request.POST.get('confirm_password', '')

        if not user.check_password(old_pw):
            messages.error(request, "Current password incorrect.")
        elif len(new_pw) < 6:
            messages.error(request, "New password must be at least 6 characters.")
        elif new_pw != confirm_pw:
            messages.error(request, "New passwords do not match.")
        else:
            user.set_password(new_pw)
            user.save()
            from django.contrib.auth import update_session_auth_hash
            update_session_auth_hash(request, user)
            messages.success(request, "Password changed successfully.")
            return redirect('seller_account')

    return render(request, 'seller_dashboard/account.html', {
        'company': company,
        'user': user,
    })


