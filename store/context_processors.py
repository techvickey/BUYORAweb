from .models import Category, Cart, Wishlist, AdminNotification
from django.conf import settings


def is_admin_email(user):
    """Check if the given user matches the configured strict admin email."""
    if not user or not user.is_authenticated:
        return False
    admin_email = getattr(settings, 'NEXORA_ADMIN_EMAIL', 'nexora46@gmail.com').lower().strip()
    return user.email.lower().strip() == admin_email


# Exact categories in required order for top category navigation matching reference design
NAV_CATEGORY_NAMES = [
    'Home & Living',
    'Fashion',
    'Electronics',
    'Accessories',
    'Beauty',
    'Books',
    'Grocery',
    'Sports',
]


def global_store_context(request):
    """Context processor providing global store metrics, categories, cart, wishlist, and admin notifications."""
    # Ensure only the requested categories are provided in the exact required order,
    # and strictly exclude "All Products" from category navigation data.
    all_categories = list(Category.objects.exclude(name__iexact='All Products').order_by('name'))
    cat_lookup = {
        cat.name: cat
        for cat in all_categories
    }
    categories = [cat_lookup[name] for name in NAV_CATEGORY_NAMES if name in cat_lookup]
    for cat in all_categories:
        if cat not in categories:
            categories.append(cat)
    categories = categories[:8]
    cart_count = 0
    wishlist_count = 0
    admin_unread_notifications_count = 0
    admin_recent_notifications = []

    # Cart & Wishlist count calculation
    user_wishlist_ids = set()
    if request.user.is_authenticated:
        cart = Cart.objects.filter(user=request.user).first()
        if cart:
            cart_count = cart.total_quantity
        wishlist_count = Wishlist.objects.filter(user=request.user).count()
        user_wishlist_ids = set(Wishlist.objects.filter(user=request.user).values_list('product_id', flat=True))

        if is_admin_email(request.user):
            admin_unread_notifications_count = AdminNotification.objects.filter(is_read=False).count()
            admin_recent_notifications = AdminNotification.objects.select_related('order').all().order_by('-created_at')[:15]
    else:
        session_key = request.session.session_key
        if session_key:
            cart = Cart.objects.filter(session_key=session_key).first()
            if cart:
                cart_count = cart.total_quantity
        session_wishlist = request.session.get('wishlist', [])
        wishlist_count = len(session_wishlist)
        user_wishlist_ids = set(session_wishlist)

    user_is_seller = False
    user_company = None
    user_is_website_admin = False
    if request.user.is_authenticated:
        if hasattr(request.user, 'profile'):
            user_is_seller = (request.user.profile.role == 'seller')
            user_is_website_admin = (
                request.user.profile.role == 'website_admin' or
                request.user.is_superuser or
                is_admin_email(request.user)
            )
        if hasattr(request.user, 'company'):
            user_company = request.user.company
            user_is_seller = True

    return {
        'global_categories': categories,
        'all_categories': all_categories,
        'cart_count': cart_count,
        'wishlist_count': wishlist_count,
        'user_wishlist_ids': user_wishlist_ids,
        'admin_unread_notifications_count': admin_unread_notifications_count,
        'admin_recent_notifications': admin_recent_notifications,
        'user_is_seller': user_is_seller,
        'user_company': user_company,
        'user_is_website_admin': user_is_website_admin,
        'BRAND_NAME': 'BUYORA',
    }

