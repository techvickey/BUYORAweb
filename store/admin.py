from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from .models import (
    UserProfile, EmailOTP, Category, Product, ProductImage,
    Cart, CartItem, Wishlist, Order, OrderItem, Review
)


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = 'Profile'


class UserAdmin(BaseUserAdmin):
    inlines = (UserProfileInline,)
    list_display = ('username', 'email', 'is_staff', 'is_active', 'date_joined')


admin.site.unregister(User)
admin.site.register(User, UserAdmin)


@admin.register(EmailOTP)
class EmailOTPAdmin(admin.ModelAdmin):
    list_display = ('email', 'otp', 'created_at', 'expires_at', 'attempts', 'is_verified')
    list_filter = ('is_verified', 'created_at')
    search_fields = ('email',)
    readonly_fields = ('created_at',)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'product_count', 'created_at')
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ('name', 'description')


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'category', 'brand', 'price', 'discount_price',
        'stock_quantity', 'is_featured', 'is_active', 'updated_at'
    )
    list_filter = ('category', 'brand', 'is_active', 'is_featured', 'created_at')
    search_fields = ('name', 'brand', 'description')
    prepopulated_fields = {'slug': ('name',)}
    list_editable = ('price', 'discount_price', 'stock_quantity', 'is_featured', 'is_active')
    inlines = [ProductImageInline]
    actions = ['make_active', 'make_inactive', 'restock_items']

    def make_active(self, request, queryset):
        queryset.update(is_active=True)
    make_active.short_description = "Mark selected products as Active"

    def make_inactive(self, request, queryset):
        queryset.update(is_active=False)
    make_inactive.short_description = "Mark selected products as Inactive"

    def restock_items(self, request, queryset):
        queryset.update(stock_quantity=50)
    restock_items.short_description = "Restock selected items to 50"


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product_name', 'price', 'quantity', 'subtotal')


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'order_id', 'customer_name', 'email', 'phone',
        'total_amount', 'order_status', 'payment_method', 'created_at'
    )
    list_filter = ('order_status', 'payment_method', 'created_at')
    search_fields = ('order_id', 'customer_name', 'email', 'phone')
    list_editable = ('order_status',)
    inlines = [OrderItemInline]
    readonly_fields = ('order_id', 'created_at', 'updated_at')


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ('product', 'user', 'rating', 'created_at')
    list_filter = ('rating', 'created_at')
    search_fields = ('product__name', 'user__username', 'comment')


from .models import Product3DJob


@admin.register(Product3DJob)
class Product3DJobAdmin(admin.ModelAdmin):
    list_display = ('job_id', 'product', 'provider', 'status', 'progress', 'created_at')
    list_filter = ('provider', 'status', 'created_at')
    search_fields = ('job_id', 'external_task_id', 'product__name')
    readonly_fields = ('job_id', 'created_at', 'updated_at')


