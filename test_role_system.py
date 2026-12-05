import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexora.settings')
django.setup()

from django.test import Client
from django.contrib.auth.models import User
from decimal import Decimal
from store.models import (
    Company, UserProfile, Product, Category, Order, OrderItem,
    ROLE_CUSTOMER, ROLE_SELLER, ROLE_ADMIN
)


def run_tests():
    print("=" * 70)
    print("VERIFYING 3-LEVEL ROLE-BASED E-COMMERCE SYSTEM")
    print("=" * 70)

    client = Client()

    # Clean test users, companies & products if any leftover
    Product.objects.filter(name__in=['CSK Official Match Jersey Test', 'Football Pro Jersey Test']).delete()
    User.objects.filter(email__in=[
        'csk_owner@example.com', 'ipl_owner@example.com',
        'new_buyer@example.com', 'site_owner@example.com'
    ]).delete()
    Company.objects.filter(email__in=['csk_owner@example.com', 'ipl_owner@example.com']).delete()

    # 1. SETUP WEBSITE OWNER ADMIN
    admin_user, _ = User.objects.get_or_create(
        username='nexora46@gmail.com',
        defaults={'email': 'nexora46@gmail.com', 'first_name': 'Owner Admin', 'is_staff': True, 'is_superuser': True}
    )
    admin_user.set_password('AdminPass123!')
    admin_user.is_staff = True
    admin_user.is_superuser = True
    admin_user.save()
    admin_profile, _ = UserProfile.objects.get_or_create(user=admin_user)
    admin_profile.role = ROLE_ADMIN
    admin_profile.save()

    print("[TEST 1] Testing Customer Registration & Storefront...")
    # Customer registration
    res = client.post('/register/customer/', {
        'full_name': 'Ravi Customer',
        'email': 'new_buyer@example.com',
        'phone': '9876543210',
        'password': 'BuyerPassword123!',
        'confirm_password': 'BuyerPassword123!',
    }, follow=True)
    assert res.status_code == 200, f"Customer register failed: {res.status_code}"
    cust_user = User.objects.get(email='new_buyer@example.com')
    assert cust_user.profile.role == ROLE_CUSTOMER, "Role should be customer"
    print("  ✓ Customer registration successful and role assigned as Customer")

    # Customer browsing storefront
    res = client.get('/products/')
    assert res.status_code == 200
    assert 'BUYORA' in res.content.decode() or 'NEXORA' in res.content.decode()
    print("  ✓ Customer can access product catalog")
    client.logout()

    print("[TEST 2] Testing Seller / Company Registration Flow...")
    # Seller registers Company A (ABC Fashion)
    res = client.post('/register/seller/', {
        'company_name': 'ABC Fashion Pvt Ltd Test',
        'owner_name': 'Ramesh Seller',
        'email': 'csk_owner@example.com',
        'phone': '9123456780',
        'password': 'SellerPassword123!',
        'confirm_password': 'SellerPassword123!',
        'address': '124 Textile Park, Chennai',
        'description': 'Leading manufacturer of cricket and sports apparel.',
        'logo_url': '',
    }, follow=True)
    assert res.status_code == 200
    seller_a_user = User.objects.get(email='csk_owner@example.com')
    comp_a = Company.objects.get(seller_user=seller_a_user)
    assert comp_a.status == Company.STATUS_PENDING, "Newly registered company must be Pending"
    assert seller_a_user.profile.role == ROLE_SELLER, "Role must be Seller"
    assert comp_a.seller_id.startswith('SELLER'), "Seller ID must be auto-generated"
    print(f"  ✓ Company registered with Status=Pending and Seller ID={comp_a.seller_id}")

    # Pending seller attempts to access seller dashboard -> should be redirected to /seller/pending/
    res = client.get('/seller-dashboard/')
    assert res.status_code == 302 and '/seller/pending/' in res.url, "Pending seller must be redirected to pending screen"
    print("  ✓ Pending seller blocked from seller dashboard and routed to pending screen")
    client.logout()

    print("[TEST 3] Website Owner Admin Approves Company...")
    # Admin logs in via common login page
    res = client.post('/login/', {
        'email': 'nexora46@gmail.com',
        'password': 'AdminPass123!',
    }, follow=True)
    assert res.status_code == 200
    print("  ✓ Website Owner Admin signed in via common login")

    # Admin visits Registered Companies page
    res = client.get('/website-admin/companies/')
    assert res.status_code == 200
    content = res.content.decode()
    assert comp_a.name in content, "ABC Fashion must appear in registered companies list"
    assert comp_a.seller_id in content, "Seller ID must appear in companies list"
    print("  ✓ Registered Companies page lists company dynamically with Seller ID and status")

    # Admin approves Company A
    res = client.post(f'/website-admin/companies/{comp_a.id}/update-status/', {
        'action': 'Approve'
    }, follow=True)
    assert res.status_code == 200
    comp_a.refresh_from_db()
    assert comp_a.status == Company.STATUS_ACTIVE, "Company status should now be Active"
    print(f"  ✓ Website Owner Admin approved company: now Status={comp_a.status}")
    client.logout()

    print("[TEST 4] Active Seller / Company Admin Dashboard & Product Management...")
    # Seller A logs in via common login page
    res = client.post('/login/', {
        'email': 'csk_owner@example.com',
        'password': 'SellerPassword123!',
    }, follow=True)
    assert res.status_code == 200
    assert any(x in res.redirect_chain[-1][0] for x in ['/admin-dashboard/', '/seller-dashboard/']), "Seller must be redirected to Existing Admin Page / Seller Dashboard"
    print("  ✓ Seller redirected to Existing Admin Page / Seller Dashboard upon login")

    # Seller adds a product to Company A
    cat = Category.objects.first()
    res = client.post('/seller-dashboard/products/add/', {
        'name': 'CSK Official Match Jersey Test',
        'category_id': cat.id,
        'brand': 'ABC Fashion',
        'price': '1499.00',
        'discount_price': '1299.00',
        'stock_quantity': 50,
        'status': 'Active',
        'material': 'Dry-Fit Poly',
        'image_url': 'https://images.unsplash.com/photo-1577219491135-ce391730fb2c?w=500&q=80',
        'description': 'Official Chennai Super Kings authentic jersey.'
    }, follow=True)
    assert res.status_code == 200
    prod_a = Product.objects.get(name='CSK Official Match Jersey Test')
    assert prod_a.company == comp_a, "Product company must be Company A"
    print(f"  ✓ Seller added product '{prod_a.name}' to their company catalog")
    client.logout()

    print("[TEST 5] Registering Company B & Strict Multi-Company Security Isolation...")
    # Register Company B (XYZ Sports)
    res = client.post('/register/seller/', {
        'company_name': 'XYZ Sports Pvt Ltd Test',
        'owner_name': 'Kumar Sports',
        'email': 'ipl_owner@example.com',
        'phone': '9876500000',
        'password': 'SellerBPassword123!',
        'confirm_password': 'SellerBPassword123!',
        'address': '50 Stadium Road, Bengaluru',
        'description': 'Sports equipment and team jerseys.',
        'logo_url': '',
    }, follow=True)
    assert res.status_code == 200
    seller_b_user = User.objects.get(email='ipl_owner@example.com')
    comp_b = Company.objects.get(seller_user=seller_b_user)
    comp_b.status = Company.STATUS_ACTIVE  # activate for test
    comp_b.save()

    # Seller B adds Product B
    prod_b = Product.objects.create(
        name='Football Pro Jersey Test',
        slug='football-pro-jersey-test',
        category=cat,
        company=comp_b,
        brand='XYZ Sports',
        price=Decimal('999.00'),
        stock_quantity=30,
        status='Active',
        is_active=True
    )

    # Log in as Seller B
    client.post('/login/', {
        'email': 'ipl_owner@example.com',
        'password': 'SellerBPassword123!',
    })

    # Check Seller B products view -> must NOT contain Company A's product!
    res = client.get('/seller-dashboard/products/')
    content = res.content.decode()
    assert 'Football Pro Jersey Test' in content, "Company B must see Football Jersey"
    assert 'CSK Official Match Jersey Test' not in content, "Company B MUST NOT see Company A's product!"
    print("  ✓ Isolation verified: Seller B sees only Company B products, not Company A products")

    # SECURITY CHECK 1: Seller B tries to edit Company A's product
    res = client.get(f'/seller-dashboard/products/{prod_a.id}/edit/')
    assert res.status_code == 403, f"Expected 403 Forbidden when Seller B accesses Company A product, got {res.status_code}"
    print("  ✓ Security Guard 1: Seller B cannot edit Company A product (HTTP 403 Forbidden)")

    # SECURITY CHECK 2: Seller B tries to delete Company A's product
    res = client.post(f'/seller-dashboard/products/{prod_a.id}/delete/')
    assert res.status_code == 403, f"Expected 403 Forbidden when Seller B tries to delete Company A product, got {res.status_code}"
    assert Product.objects.filter(id=prod_a.id).exists(), "Product A must not be deleted!"
    print("  ✓ Security Guard 2: Seller B cannot delete Company A product (HTTP 403 Forbidden)")

    # SECURITY CHECK 3: Seller B tries to update stock of Company A's product
    res = client.post(f'/seller-dashboard/products/{prod_a.id}/stock/', {
        'stock_quantity': '999'
    })
    assert res.status_code == 403, f"Expected 403 Forbidden on stock update for another company, got {res.status_code}"
    prod_a.refresh_from_db()
    assert prod_a.stock_quantity == 50, "Stock quantity must remain unchanged"
    print("  ✓ Security Guard 3: Seller B cannot modify stock for Company A product (HTTP 403 Forbidden)")
    client.logout()

    print("[TEST 6] Website Owner Admin Deactivation / Suspension Effects...")
    # Admin logs in
    client.post('/login/', {'email': 'nexora46@gmail.com', 'password': 'AdminPass123!'})

    # Admin suspends Company B
    res = client.post(f'/website-admin/companies/{comp_b.id}/update-status/', {
        'action': 'Suspend'
    }, follow=True)
    comp_b.refresh_from_db()
    assert comp_b.status == Company.STATUS_SUSPENDED, "Status should be Suspended"
    print("  ✓ Website Owner Admin suspended Company B")
    client.logout()

    # Seller B tries to log in -> should be denied access with error message
    res = client.post('/login/', {
        'email': 'ipl_owner@example.com',
        'password': 'SellerBPassword123!',
    }, follow=True)
    assert not res.wsgi_request.user.is_authenticated, "Suspended seller must not remain authenticated"
    assert 'Access Denied' in res.content.decode() or 'suspended' in res.content.decode().lower(), "Must show suspension notice"
    print("  ✓ Suspended seller blocked from signing in with explicit access denial")

    # Storefront check: Customer visits storefront -> Company B products MUST NOT appear!
    res = client.get('/products/')
    content = res.content.decode()
    assert 'CSK Official Match Jersey Test' in content, "Active Company A product should appear"
    assert 'Football Pro Jersey Test' not in content, "Suspended Company B product MUST NOT appear on customer storefront"
    print("  ✓ Suspended company's products automatically hidden from customer storefront")

    # Product detail page for suspended company product -> returns 404
    res = client.get(f'/product/{prod_b.slug}/')
    assert res.status_code == 404, f"Suspended company product detail should be 404, got {res.status_code}"
    print("  ✓ Direct URL to suspended company product correctly returns 404")

    # Clean up test records
    cust_user.delete()
    seller_a_user.delete()
    seller_b_user.delete()
    comp_a.delete()
    comp_b.delete()

    print("=" * 70)
    print("ALL 3-LEVEL ROLE SYSTEM & SECURITY TESTS PASSED WITH 100% ACCURACY!")
    print("=" * 70)


if __name__ == '__main__':
    run_tests()
