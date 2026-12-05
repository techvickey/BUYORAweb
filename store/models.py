from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.db.models import Avg, Sum, Count, Q
from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver
from decimal import Decimal
import uuid


ROLE_CUSTOMER = 'customer'
ROLE_SELLER = 'seller'
ROLE_ADMIN = 'website_admin'

ROLE_CHOICES = [
    (ROLE_CUSTOMER, 'Customer'),
    (ROLE_SELLER, 'Seller / Company Admin'),
    (ROLE_ADMIN, 'Website Owner Admin'),
]


class UserProfile(models.Model):
    """Extended profile for user with role, contact, shipping address, and Google OAuth details."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=30, choices=ROLE_CHOICES, default=ROLE_CUSTOMER)
    seller_id = models.CharField(max_length=50, blank=True, default='')
    google_id = models.CharField(max_length=120, blank=True, default='')
    auth_provider = models.CharField(max_length=20, default='email')  # 'email' or 'google'
    avatar_url = models.URLField(max_length=500, blank=True, default='')
    phone = models.CharField(max_length=20, blank=True, default='')
    address = models.TextField(blank=True, default='')
    city = models.CharField(max_length=100, blank=True, default='')
    state = models.CharField(max_length=100, blank=True, default='')
    pincode = models.CharField(max_length=20, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.email or self.user.username} ({self.get_role_display()})"

    @property
    def is_seller(self):
        return self.role == ROLE_SELLER

    @property
    def is_website_admin(self):
        return self.role == ROLE_ADMIN or self.user.is_superuser


class Company(models.Model):
    """
    Company / Seller Profile Model.
    Seller is the Company Owner / Company Admin on this multi-company platform.
    """
    STATUS_PENDING = 'Pending'
    STATUS_ACTIVE = 'Active'
    STATUS_INACTIVE = 'Inactive'
    STATUS_SUSPENDED = 'Suspended'
    STATUS_REJECTED = 'Rejected'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending Approval'),
        (STATUS_ACTIVE, 'Active'),
        (STATUS_INACTIVE, 'Inactive'),
        (STATUS_SUSPENDED, 'Suspended'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    name = models.CharField(max_length=200, unique=True)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    seller_user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='company')
    seller_id = models.CharField(max_length=50, unique=True, blank=True)
    owner_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True, default='')
    address = models.TextField(blank=True, default='')
    description = models.TextField(blank=True, default='')
    logo_url = models.CharField(max_length=500, blank=True, default='/static/images/company-placeholder.svg')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    rejection_reason = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'Companies'
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.slug:
            from django.utils.text import slugify
            base_slug = slugify(self.name) or 'company'
            slug = base_slug
            idx = 1
            while Company.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{idx}"
                idx += 1
            self.slug = slug
        if not self.seller_id:
            count = Company.objects.count() + 1
            self.seller_id = f"SELLER{count:03d}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.status}) - Owner: {self.owner_name}"

    @property
    def is_active(self):
        return self.status == self.STATUS_ACTIVE

    @property
    def total_products_count(self):
        return self.products.count()

    @property
    def active_products_count(self):
        return self.products.filter(is_active=True).count()

    @property
    def out_of_stock_count(self):
        return self.products.filter(stock_quantity__lte=0).count()

    @property
    def total_orders_count(self):
        return OrderItem.objects.filter(company=self).values('order').distinct().count()

    @property
    def pending_orders_count(self):
        return OrderItem.objects.filter(
            company=self,
            order__order_status__in=['Pending', 'Confirmed', 'Processing']
        ).values('order').distinct().count()

    @property
    def completed_orders_count(self):
        return OrderItem.objects.filter(
            company=self,
            order__order_status='Delivered'
        ).values('order').distinct().count()

    @property
    def total_sales_amount(self):
        val = OrderItem.objects.filter(
            company=self,
            order__order_status__in=['Confirmed', 'Processing', 'Shipped', 'Delivered']
        ).aggregate(total=Sum('subtotal'))['total']
        return val or Decimal('0.00')



class EmailOTP(models.Model):
    """Temporary storage for 6-digit OTP verification."""
    email = models.EmailField(db_index=True)
    otp = models.CharField(max_length=6)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveIntegerField(default=0)
    is_verified = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at']

    def is_expired(self):
        return timezone.now() > self.expires_at

    def can_resend(self, cooldown_seconds=60):
        seconds_passed = (timezone.now() - self.created_at).total_seconds()
        return seconds_passed >= cooldown_seconds

    def has_exceeded_attempts(self, max_attempts=5):
        return self.attempts >= max_attempts

    def __str__(self):
        return f"OTP for {self.email} ({'Verified' if self.is_verified else 'Pending'})"


class Category(models.Model):
    """Product Category model."""
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True)
    description = models.TextField(blank=True, default='')
    image_url = models.CharField(max_length=500, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Categories'
        ordering = ['name']

    @property
    def product_count(self):
        return self.products.filter(is_active=True).count()

    @property
    def get_image_url(self):
        # 1. Preserve explicitly configured category cover image
        if self.image_url and self.image_url != '/static/images/placeholder.svg':
            return self.image_url

        # 2. Use the cover image of the latest active product in this category if available
        for prod in self.products.filter(is_active=True).order_by('-created_at')[:5]:
            p_url = prod.get_image_url
            if p_url and p_url != '/static/images/placeholder.svg':
                return p_url

        # 3. Fallback to matching category cover image based on category name
        name_l = (self.name or '').lower()
        keyword_covers = [
            (('laptop', 'computer', 'pc', 'gaming', 'electronic', 'mobile', 'phone', 'tablet', 'audio', 'headphone', 'camera', 'tv', 'tech'), '/static/images/cat_electronics.jpg'),
            (('watch', 'accessor', 'jewel', 'bag', 'sunglass'), '/static/images/cat_accessories.jpg'),
            (('shoe', 'footwear', 'sneaker', 'boot', 'sandal'), '/static/images/cat_footwear.jpg'),
            (('women', 'saree', 'kurti', 'dress', 'lingerie', 'bra', 'lehenga'), '/static/images/cat_women.jpg'),
            (('men', 'shirt', 'trouser', 'suit', 'blazer'), '/static/images/cat_men.jpg'),
            (('kid', 'baby', 'boy', 'girl', 'toy'), '/static/images/cat_kids.jpg'),
            (('fashion', 'apparel', 'cloth', 'wear'), '/static/images/hero_luxury_fashion.jpg'),
            (('home', 'living', 'furniture', 'kitchen', 'decor'), '/static/images/cat_home.jpg'),
            (('sport', 'fitness', 'gym', 'cricket', 'jersey'), '/static/images/cat_sports.jpg'),
            (('beauty', 'skin', 'care', 'cosmetic', 'perfume', 'makeup'), '/static/images/cat_beauty.jpg'),
        ]
        for keywords, cover_path in keyword_covers:
            if any(kw in name_l for kw in keywords):
                return cover_path

        return '/static/images/cat_electronics.jpg'

    def __str__(self):
        return self.name


class Product(models.Model):
    """Core product model."""
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    description = models.TextField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    discount_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='products')
    company = models.ForeignKey(Company, on_delete=models.SET_NULL, null=True, blank=True, related_name='products')
    brand = models.CharField(max_length=100)
    sku = models.CharField(max_length=100, blank=True, default='')
    material = models.CharField(max_length=150, blank=True, default='')
    stock_quantity = models.IntegerField(default=10)
    status = models.CharField(max_length=20, default='Active')  # Active or Inactive
    tags = models.CharField(max_length=255, blank=True, default='')
    meta_title = models.CharField(max_length=255, blank=True, default='')
    meta_description = models.TextField(blank=True, default='')
    specifications = models.TextField(blank=True, default='')
    image_url = models.CharField(max_length=500, default='/static/images/placeholder.svg')
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    # AI-Based Interactive 3D Product Viewer (GLB)
    MODEL_3D_STATUS_CHOICES = [
        ('idle', 'Not Generated'),
        ('processing', 'Processing'),
        ('succeeded', 'Ready'),
        ('failed', 'Failed'),
    ]
    enable_3d_model = models.BooleanField(default=False)
    model_3d_file = models.FileField(upload_to='products/models_3d/', null=True, blank=True)
    model_3d_url = models.CharField(max_length=500, blank=True, default='')
    model_3d_status = models.CharField(max_length=20, choices=MODEL_3D_STATUS_CHOICES, default='idle')
    model_3d_approved = models.BooleanField(default=False)
    model_3d_provider = models.CharField(max_length=40, blank=True, default='')
    model_3d_task_id = models.CharField(max_length=150, blank=True, default='')
    model_3d_error = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.sku:
            cat_prefix = self.category.slug[:3].upper() if (self.category and self.category.slug) else 'GEN'
            self.sku = f"NX-{cat_prefix}-{uuid.uuid4().hex[:4].upper()}"
        if self.status:
            self.is_active = (self.status.lower() == 'active')
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    @property
    def get_specifications(self):
        """Return ordered list of {'key': ..., 'value': ...} product specifications."""
        if not self.specifications:
            return []
        import json
        try:
            parsed = json.loads(self.specifications)
            result = []
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, dict):
                        k = str(item.get('key', '')).strip()
                        v = str(item.get('value', '')).strip()
                        if k and v:
                            result.append({'key': k, 'value': v})
            elif isinstance(parsed, dict):
                for k, v in parsed.items():
                    ks = str(k).strip()
                    vs = str(v).strip()
                    if ks and vs:
                        result.append({'key': ks, 'value': vs})
            return result
        except Exception:
            return []

    @property
    def specifications_json(self):
        """JSON string of current specifications for pre-populating edit forms."""
        import json
        return json.dumps(self.get_specifications).replace('</', '<\\/')

    @property
    def mrp(self):
        return self.price

    @property
    def short_description(self):
        if self.description:
            first_sentence = self.description.split('.')[0]
            return first_sentence[:120] + ('.' if not first_sentence.endswith('.') else '')
        return ''

    @property
    def effective_price(self):
        if self.discount_price and self.discount_price < self.price:
            return self.discount_price
        return self.price

    @property
    def discount_percent(self):
        if self.discount_price and self.discount_price < self.price:
            diff = self.price - self.discount_price
            return int(round((diff / self.price) * 100))
        return 0

    @property
    def average_rating(self):
        avg = self.reviews.aggregate(avg_val=Avg('rating'))['avg_val']
        return round(avg, 1) if avg else 0.0

    @property
    def review_count(self):
        return self.reviews.count()

    @property
    def is_in_stock(self):
        return self.stock_quantity > 0

    @property
    def is_low_stock(self):
        return 0 < self.stock_quantity < 5

    @property
    def get_image_url(self):
        primary_img = self.images.filter(is_primary=True).first()
        if primary_img:
            return primary_img.get_url
        first_img = self.images.first()
        if first_img:
            return first_img.get_url
        if self.image_url and self.image_url != '/static/images/placeholder.svg':
            return self.image_url
        # Fallback to default colour variant's uploaded image if no general product image was uploaded
        default_cv = self.variants.filter(is_default=True).exclude(color='').first() or self.variants.exclude(color='').first()
        if default_cv:
            cv_url = default_cv.get_primary_image_url
            if cv_url:
                return cv_url
        if self.image_url:
            return self.image_url
        return '/static/images/placeholder.svg'

    @property
    def get_3d_model_url(self):
        if self.model_3d_file:
            try:
                return self.model_3d_file.url
            except Exception:
                pass
        return (self.model_3d_url or '').strip()

    @property
    def is_3d_view_available(self):
        return bool(
            self.enable_3d_model
            and self.model_3d_approved
            and self.model_3d_status == 'succeeded'
            and self.get_3d_model_url
        )

    def get_color_variant(self, color_name):
        """Return matching ProductVariant for a given colour name, if present."""
        if not color_name:
            return None
        return self.variants.filter(color__iexact=color_name.strip()).first()

    def get_rating_breakdown(self):
        """Returns distribution of 1 to 5 star ratings."""
        total = self.reviews.count()
        breakdown = {i: 0 for i in range(1, 6)}
        percentages = {i: 0 for i in range(1, 6)}
        if total > 0:
            for r in self.reviews.all():
                breakdown[r.rating] = breakdown.get(r.rating, 0) + 1
            for star, count in breakdown.items():
                percentages[star] = int(round((count / total) * 100))
        return {
            'counts': breakdown,
            'percentages': percentages,
            'total': total,
        }


class ProductVariant(models.Model):
    """Product variant containing Size, Color, Color Hex, Image URL, and optional Colour Variant SKU, Stock, Price, and Default flag."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='variants')
    size = models.CharField(max_length=50, blank=True, default='')
    color = models.CharField(max_length=50, blank=True, default='')
    color_code = models.CharField(max_length=50, blank=True, default='')
    image_url = models.CharField(max_length=500, blank=True, default='')
    sku = models.CharField(max_length=100, blank=True, default='')
    stock_quantity = models.IntegerField(null=True, blank=True, default=None)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, default=None)
    is_default = models.BooleanField(default=False)

    def __str__(self):
        parts = [p for p in [self.size, self.color] if p]
        return f"{self.product.name} ({' / '.join(parts) if parts else 'Standard'})"

    @property
    def get_color_hex(self):
        if self.color_code:
            return self.color_code
        color_lower = self.color.lower().strip()
        color_map = {
            'matte black': '#18181b',
            'midnight black': '#09090b',
            'obsidian black': '#111827',
            'jet black': '#0a0a0a',
            'carbon black': '#1c1917',
            'black': '#111827',
            'platinum silver': '#d1d5db',
            'titanium silver': '#cbd5e1',
            'natural titanium': '#a8a29e',
            'titanium': '#94a3b8',
            'silver': '#c0c7d0',
            'pearl white': '#f8fafc',
            'off white': '#f5f5f4',
            'ivory': '#fefce8',
            'cream': '#fef3c7',
            'white': '#f3f4f6',
            'space gray': '#6b7280',
            'space grey': '#6b7280',
            'eclipse gray': '#52525b',
            'eclipse grey': '#52525b',
            'dark gray': '#4b5563',
            'dark grey': '#4b5563',
            'light gray': '#9ca3af',
            'light grey': '#9ca3af',
            'stone gray': '#64748b',
            'stone grey': '#64748b',
            'heather gray': '#94a3b8',
            'heather grey': '#94a3b8',
            'graphite': '#4b5563',
            'charcoal': '#374151',
            'slate': '#64748b',
            'gray': '#808080',
            'grey': '#808080',
            'deep indigo': '#1e3a8a',
            'classic navy': '#1e293b',
            'midnight navy': '#0f172a',
            'navy blue': '#1e3a8a',
            'navy': '#172554',
            'ocean blue': '#0284c7',
            'sky blue': '#38bdf8',
            'royal blue': '#2563eb',
            'vintage indigo': '#3b82f6',
            'blue': '#2563eb',
            'rose gold': '#e0a899',
            'rose': '#f43f5e',
            'coral': '#fb7185',
            'peach': '#fdba74',
            'champagne': '#d6c19e',
            'gold': '#d97706',
            'bronze': '#92400e',
            'copper': '#b45309',
            'champagne pink': '#f472b6',
            'magenta': '#d946ef',
            'pink': '#ec4899',
            'crimson red': '#dc2626',
            'maroon': '#7f1d1d',
            'burgundy': '#881337',
            'red': '#dc2626',
            'forest green': '#166534',
            'emerald green': '#059669',
            'alpine green': '#15803d',
            'olive': '#4d7c0f',
            'mint': '#34d399',
            'green': '#10b981',
            'turquoise': '#14b8a6',
            'teal': '#0d9488',
            'cyan': '#06b6d4',
            'lavender': '#a855f7',
            'purple': '#7c3aed',
            'violet': '#6d28d9',
            'orange': '#ea580c',
            'yellow': '#eab308',
            'brown': '#78350f',
            'khaki': '#bdb76b',
            'beige': '#d6c7ae',
        }
        for k, v in color_map.items():
            if k in color_lower:
                return v
        return '#6b7280'

    @property
    def get_all_image_urls(self):
        """Return ONLY this colour variant's own uploaded images (never another colour's)."""
        urls = []
        seen = set()
        for vimg in self.images.all():
            u = vimg.get_url
            if u and u != '/static/images/placeholder.svg' and u not in seen:
                seen.add(u)
                urls.append(u)
        if not urls and self.image_url and self.image_url != '/static/images/placeholder.svg':
            urls.append(self.image_url)
        return urls

    @property
    def get_primary_image_url(self):
        urls = self.get_all_image_urls
        return urls[0] if urls else ''

    @property
    def get_variant_image(self):
        own_url = self.get_primary_image_url
        if own_url:
            return own_url
        return self.product.get_image_url

    @property
    def effective_stock(self):
        if self.stock_quantity is not None:
            return max(0, int(self.stock_quantity))
        return max(0, int(self.product.stock_quantity))

    @property
    def effective_price(self):
        if self.price is not None and self.price > 0:
            return self.price
        return self.product.effective_price


class ProductVariantImage(models.Model):
    """Multiple individual uploaded images belonging strictly to a specific ProductVariant (colour)."""
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='products/variants/', null=True, blank=True)
    image_url = models.CharField(max_length=500, blank=True, default='')
    is_primary = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-is_primary', 'sort_order', 'id']

    @property
    def get_url(self):
        if self.image:
            return self.image.url
        return self.image_url or ''

    def __str__(self):
        return f"Variant Image for {self.variant}"


class ProductImage(models.Model):
    """Multiple gallery images for a product."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='products/', null=True, blank=True)
    image_url = models.CharField(max_length=500, blank=True, default='')
    caption = models.CharField(max_length=150, blank=True, default='')
    is_primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-is_primary', 'id']

    @property
    def get_url(self):
        if self.image:
            return self.image.url
        return self.image_url or '/static/images/placeholder.svg'

    def __str__(self):
        return f"Image for {self.product.name} ({'Primary' if self.is_primary else 'Gallery'})"


class Product3DJob(models.Model):
    """Tracks real AI Image-to-3D GLB generation tasks and links generated GLB files to products."""
    STATUS_CHOICES = [
        ('processing', 'Processing'),
        ('succeeded', 'Ready'),
        ('failed', 'Failed'),
    ]
    job_id = models.CharField(max_length=64, unique=True, db_index=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True, related_name='ai_3d_jobs')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='ai_3d_jobs')
    provider = models.CharField(max_length=40, blank=True, default='')
    external_task_id = models.CharField(max_length=150, blank=True, default='')
    external_endpoint = models.CharField(max_length=80, blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='processing')
    progress = models.PositiveSmallIntegerField(default=0)
    glb_file = models.FileField(upload_to='products/models_3d/', null=True, blank=True)
    glb_url = models.CharField(max_length=500, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def get_glb_url(self):
        if self.glb_file:
            try:
                return self.glb_file.url
            except Exception:
                pass
        return (self.glb_url or '').strip()

    def __str__(self):
        return f"3D Job {self.job_id[:8]} ({self.provider or 'unknown'} - {self.status})"


class Cart(models.Model):
    """Shopping cart bound to authenticated user or session key."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='cart')
    session_key = models.CharField(max_length=40, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        owner = self.user.email if self.user else f"Session: {self.session_key}"
        return f"Cart ({owner})"

    @property
    def total_quantity(self):
        return sum(item.quantity for item in self.items.all())

    @property
    def subtotal(self):
        return sum(item.product.price * item.quantity for item in self.items.all())

    @property
    def total_price(self):
        return sum(item.subtotal for item in self.items.all())

    @property
    def total_savings(self):
        return self.subtotal - self.total_price


class CartItem(models.Model):
    """Item inside shopping cart with stock check helper."""
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    selected_size = models.CharField(max_length=50, blank=True, default='')
    selected_color = models.CharField(max_length=50, blank=True, default='')
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        unique_together = ('cart', 'product', 'selected_size', 'selected_color')

    def __str__(self):
        parts = []
        if self.selected_size:
            parts.append(f"Size: {self.selected_size}")
        if self.selected_color:
            parts.append(f"Color: {self.selected_color}")
        var_txt = f" ({', '.join(parts)})" if parts else ""
        return f"{self.quantity}x {self.product.name}{var_txt}"

    @property
    def color_variant(self):
        if self.selected_color:
            return self.product.get_color_variant(self.selected_color)
        return None

    @property
    def unit_price(self):
        cv = self.color_variant
        if cv and cv.price is not None and cv.price > 0:
            return cv.price
        return self.product.effective_price

    @property
    def subtotal(self):
        return self.unit_price * self.quantity

    @property
    def available_stock(self):
        cv = self.color_variant
        if cv and cv.stock_quantity is not None:
            return max(0, int(cv.stock_quantity))
        return max(0, int(self.product.stock_quantity))

    @property
    def is_available(self):
        return self.available_stock >= self.quantity


class Wishlist(models.Model):
    """User wishlist."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='wishlist_items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='wishlisted_by')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'product')
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} - {self.product.name}"


class Order(models.Model):
    """Customer order details."""
    STATUS_CHOICES = [
        ('Pending', 'Pending'),
        ('Confirmed', 'Confirmed'),
        ('Processing', 'Processing'),
        ('Shipped', 'Shipped'),
        ('Delivered', 'Delivered'),
        ('Cancelled', 'Cancelled'),
    ]

    order_id = models.CharField(max_length=32, unique=True, default='')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders')
    customer_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    address = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=20)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    order_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Confirmed')
    payment_method = models.CharField(max_length=50, default='Cash on Delivery')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.order_id:
            self.order_id = f"NEX-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Order #{self.order_id} ({self.order_status})"

    @property
    def total_items(self):
        return sum(item.quantity for item in self.items.all())

    @property
    def postal_code(self):
        return self.pincode

    @property
    def payment_status(self):
        if 'Cash' in self.payment_method:
            return 'Pending on Delivery' if self.order_status != 'Delivered' else 'Paid (Cash)'
        return 'Paid (Prepaid)'

    @property
    def customer_initial(self):
        if self.customer_name:
            return self.customer_name.strip()[:1].upper()
        return 'C'


class OrderItem(models.Model):
    """Line item within an order."""
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True)
    company = models.ForeignKey(Company, on_delete=models.SET_NULL, null=True, blank=True, related_name='order_items')
    product_name = models.CharField(max_length=255)
    selected_size = models.CharField(max_length=50, blank=True, default='')
    selected_color = models.CharField(max_length=50, blank=True, default='')
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)

    def save(self, *args, **kwargs):
        if not self.company and self.product and self.product.company:
            self.company = self.product.company
        super().save(*args, **kwargs)

    def __str__(self):
        parts = []
        if self.selected_size:
            parts.append(f"Size: {self.selected_size}")
        if self.selected_color:
            parts.append(f"Color: {self.selected_color}")
        var_txt = f" ({', '.join(parts)})" if parts else ""
        return f"{self.quantity}x {self.product_name}{var_txt}"


class Review(models.Model):
    """Product review with 1-5 rating."""
    RATING_CHOICES = [(i, str(i)) for i in range(1, 6)]

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='reviews')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reviews')
    rating = models.PositiveSmallIntegerField(choices=RATING_CHOICES, default=5)
    comment = models.TextField()
    is_approved = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('product', 'user')
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.rating}* by {self.user.username} on {self.product.name}"


class Coupon(models.Model):
    """Promotional discount coupons."""
    code = models.CharField(max_length=50, unique=True)
    discount_percent = models.PositiveIntegerField(default=10)
    min_order_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('500.00'))
    max_discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('2000.00'))
    usage_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    valid_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.code} ({self.discount_percent}% off)"


class Banner(models.Model):
    """Storefront promotional banners managed by admin."""
    title = models.CharField(max_length=200)
    subtitle = models.CharField(max_length=255, blank=True, default='')
    tag = models.CharField(max_length=50, blank=True, default='Limited Edition')
    image_url = models.CharField(max_length=500)
    link_url = models.CharField(max_length=500, blank=True, default='/products/')
    is_active = models.BooleanField(default=True)
    display_order = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['display_order', '-created_at']

    def __str__(self):
        return self.title


class AdminNotification(models.Model):
    """Real database notification for admin events like new orders."""
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='notifications', null=True, blank=True)
    admin_email = models.EmailField(default='nexora46@gmail.com')
    title = models.CharField(max_length=200, default='New Order Received')
    message = models.TextField(blank=True, default='')
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        order_num = self.order.order_id if self.order else 'N/A'
        return f"{self.title} - Order #{order_num}"


@receiver(post_save, sender=Order)
def create_order_admin_notification(sender, instance, created, **kwargs):
    """Automatically create exactly one AdminNotification when an Order is placed."""
    if created:
        admin_email = getattr(settings, 'NEXORA_ADMIN_EMAIL', 'nexora46@gmail.com')
        # Ensure no duplicates
        if not AdminNotification.objects.filter(order=instance).exists():
            AdminNotification.objects.create(
                order=instance,
                admin_email=admin_email,
                title='New Order Received',
                message=f"Order #{instance.order_id} has been placed by {instance.customer_name}."
            )


