from django.urls import path
from . import views

urlpatterns = [
    path('', views.home_view, name='home'),
    path('home/', views.home_view, name='home_alias'),
    path('products/', views.product_list_view, name='product_list'),
    path('search/', views.product_list_view, name='search'),
    path('category/<slug:slug>/', views.category_detail_view, name='category_detail'),
    path('product/<slug:slug>/', views.product_detail_view, name='product_detail'),
    path('products/<slug:slug>/', views.product_detail_view, name='product_detail_plural'),

    # Authentication & Password Recovery
    path('login/', views.login_view, name='login'),
    path('verify-otp/', views.verify_otp_view, name='verify_otp'),
    path('resend-otp/', views.resend_otp_view, name='resend_otp'),
    path('forgot-password/', views.forgot_password_view, name='forgot_password'),
    path('reset-password/', views.reset_password_view, name='reset_password'),
    path('google-login/', views.google_login_view, name='google_login'),
    path('api/auth/google/url/', views.google_auth_url_view, name='google_auth_url'),
    path('google-callback/', views.google_callback_view, name='google_callback'),
    path('google-callback', views.google_callback_view, name='google_callback_noslash'),
    path('google-complete/', views.google_complete_view, name='google_complete'),
    path('logout/', views.logout_view, name='logout'),
    path('profile/', views.profile_view, name='profile'),

    # Shopping Cart
    path('cart/', views.cart_detail_view, name='cart'),
    path('cart/add/<int:product_id>/', views.add_to_cart_view, name='add_to_cart'),
    path('cart/update/<int:item_id>/', views.update_cart_item_view, name='update_cart_item'),
    path('cart/remove/<int:item_id>/', views.remove_cart_item_view, name='remove_cart_item'),
    path('cart/clear/', views.clear_cart_view, name='clear_cart'),
    path('api/check-delivery/', views.check_delivery_view, name='check_delivery'),
    path('api/ai-location-suggest/', views.ai_location_suggest_view, name='ai_location_suggest'),
    path('api/search-suggest/', views.search_suggest_view, name='search_suggest'),

    # Wishlist
    path('wishlist/', views.wishlist_view, name='wishlist'),
    path('wishlist/toggle/<int:product_id>/', views.toggle_wishlist_view, name='toggle_wishlist'),
    path('wishlist/move-to-cart/<int:product_id>/', views.move_to_cart_view, name='move_to_cart'),

    # Checkout & Orders
    path('checkout/', views.checkout_view, name='checkout'),
    path('order/success/<str:order_id>/', views.order_success_view, name='order_success'),
    path('orders/', views.orders_list_view, name='orders_list'),
    path('order/<str:order_id>/', views.order_detail_view, name='order_detail'),

    # Reviews
    path('review/add/<int:product_id>/', views.add_review_view, name='add_review'),
    path('review/delete/<int:review_id>/', views.delete_review_view, name='delete_review'),

    # Custom Admin Dashboard Suite
    path('admin-panel/', views.admin_dashboard_view, name='admin_panel'),
    path('admin-panel/orders/', views.admin_orders_view, name='admin_panel_orders'),
    path('admin-panel/order/<str:order_id>/', views.admin_order_detail_view, name='admin_panel_order_detail'),
    path('admin-panel/order/<str:order_id>/update-status/', views.admin_update_order_status, name='admin_panel_update_order_status'),
    path('admin-dashboard/', views.admin_dashboard_view, name='admin_dashboard'),
    path('admin-dashboard/products/', views.admin_products_view, name='admin_products'),
    path('admin-dashboard/products/add/', views.admin_add_product_view, name='admin_add_product'),
    path('admin-dashboard/products/<int:product_id>/edit/', views.admin_edit_product_view, name='admin_edit_product'),
    path('admin-dashboard/products/<int:product_id>/delete/', views.admin_delete_product_view, name='admin_delete_product'),
    path('admin-dashboard/categories/', views.admin_categories_view, name='admin_categories'),
    path('api/categories/create/', views.api_create_category, name='api_create_category'),
    path('api/ai-3d/generate/', views.api_ai_3d_generate_view, name='api_ai_3d_generate'),
    path('api/ai-3d/status/<str:job_id>/', views.api_ai_3d_status_view, name='api_ai_3d_status'),
    path('api/ai-3d/upload-glb/', views.api_ai_3d_upload_glb_view, name='api_ai_3d_upload_glb'),
    path('admin-dashboard/orders/', views.admin_orders_view, name='admin_orders'),
    path('admin-dashboard/order/<str:order_id>/update-status/', views.admin_update_order_status, name='admin_update_order_status'),
    path('admin-dashboard/customers/', views.admin_customers_view, name='admin_customers'),
    path('admin-dashboard/reviews/', views.admin_reviews_view, name='admin_reviews'),
    path('admin-dashboard/review/<int:review_id>/toggle/', views.admin_toggle_review_view, name='admin_toggle_review'),
    path('admin-dashboard/coupons/', views.admin_coupons_view, name='admin_coupons'),
    path('admin-dashboard/coupon/<int:coupon_id>/toggle/', views.admin_toggle_coupon_view, name='admin_toggle_coupon'),
    path('admin-dashboard/banners/', views.admin_banners_view, name='admin_banners'),
    path('admin-dashboard/banner/<int:banner_id>/toggle/', views.admin_toggle_banner_view, name='admin_toggle_banner'),
    path('admin-dashboard/payments/', views.admin_payments_view, name='admin_payments'),
    path('admin-dashboard/reports/', views.admin_reports_view, name='admin_reports'),
    path('admin-dashboard/settings/', views.admin_settings_view, name='admin_settings'),
    path('admin-dashboard/profile/', views.admin_profile_view, name='admin_profile'),
    path('admin-panel/profile/', views.admin_profile_view, name='admin_panel_profile'),
    path('admin-dashboard/notifications/api/', views.admin_notifications_api, name='admin_notifications_api'),
    path('admin-dashboard/notifications/<int:notification_id>/mark-read/', views.admin_mark_notification_read, name='admin_mark_notification_read'),
    path('admin-dashboard/notifications/mark-all-read/', views.admin_mark_all_notifications_read, name='admin_mark_all_notifications_read'),

    # Role 1 & 2: Registration Routes
    path('register/', views.customer_register_view, name='register'),
    path('register/customer/', views.customer_register_view, name='customer_register'),
    path('register/seller/', views.seller_register_view, name='seller_register'),
    path('seller/register/', views.seller_register_view, name='seller_register_alias'),
    path('seller/pending/', views.seller_pending_view, name='seller_pending'),
    path('seller/instant-approve/', views.seller_instant_approve_view, name='seller_instant_approve'),

    # Role 3: Website Owner Admin Suite (/website-admin/)
    path('website-admin/', views.website_admin_dashboard_view, name='website_admin_dashboard'),
    path('platform-admin/', views.website_admin_dashboard_view, name='platform_admin_alias'),
    path('website-admin/companies/', views.website_admin_companies_view, name='website_admin_companies'),
    path('admin-dashboard/companies/', views.website_admin_companies_view, name='admin_dashboard_companies'),
    path('website-admin/companies/<int:company_id>/', views.website_admin_company_detail_view, name='website_admin_company_detail'),
    path('website-admin/companies/<int:company_id>/update-status/', views.website_admin_company_update_status_view, name='website_admin_company_update_status'),

    # Role 2: Seller / Company Admin Suite (/seller-dashboard/)
    path('seller-dashboard/', views.seller_dashboard_view, name='seller_dashboard'),
    path('seller-dashboard/products/', views.seller_products_view, name='seller_products'),
    path('seller-dashboard/products/add/', views.seller_add_product_view, name='seller_add_product'),
    path('seller-dashboard/products/<int:product_id>/edit/', views.seller_edit_product_view, name='seller_edit_product'),
    path('seller-dashboard/products/<int:product_id>/delete/', views.seller_delete_product_view, name='seller_delete_product'),
    path('seller-dashboard/products/<int:product_id>/stock/', views.seller_stock_update_view, name='seller_stock_update'),
    path('seller-dashboard/orders/', views.seller_orders_view, name='seller_orders'),
    path('seller-dashboard/orders/<str:order_id>/', views.seller_order_detail_view, name='seller_order_detail'),
    path('seller-dashboard/orders/<str:order_id>/update-status/', views.seller_update_order_status_view, name='seller_update_order_status'),
    path('seller-dashboard/profile/', views.seller_company_profile_view, name='seller_company_profile'),
    path('seller-dashboard/account/', views.seller_account_view, name='seller_account'),
]
