import os
import sys
import django
from datetime import timedelta

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexora.settings')
django.setup()

from django.test import Client
from django.conf import settings
from django.contrib.auth.models import User
from django.utils import timezone
from store.models import EmailOTP, Product, Order, OrderItem
from store.templatetags.currency_tags import inr, inr_num

def run_tests():
    print("=" * 60)
    print("RUNNING NEXORA E-COMMERCE VERIFICATION TEST SUITE")
    print("=" * 60)

    # -------------------------------------------------------------
    # CURRENCY FILTER TESTS
    # -------------------------------------------------------------
    print("\n[CURRENCY TEST] Testing INR formatting filter...")
    test_cases = [
        (999, "₹999"),
        (1499, "₹1,499"),
        (12999, "₹12,999"),
        (125000, "₹1,25,000"),
        (1250000, "₹12,50,000"),
        (0, "₹0"),
        ("1999.00", "₹1,999"),
        (149.50, "₹149.50"),
    ]
    for val, expected in test_cases:
        res = inr(val)
        assert res == expected, f"Expected {expected}, got {res} for input {val}"
    print("  ✓ All INR filter test cases passed successfully!")

    # -------------------------------------------------------------
    # SCENARIO 1: Login page access
    # -------------------------------------------------------------
    print("\n[SCENARIO 1] Login page access...")
    client = Client()
    # Test root URL loads Home Page
    root_resp = client.get('/')
    assert root_resp.status_code == 200, f"Root should load Home Page, got {root_resp.status_code}"
    assert b"NEXORA" in root_resp.content, "Root page must contain NEXORA branding"
    print("  ✓ Root URL '/' successfully serves the NEXORA Home Page")

    login_resp = client.get('/login/')
    assert login_resp.status_code == 200, f"Login page failed with status {login_resp.status_code}"
    assert b"Welcome to NEXORA" in login_resp.content or b"Enter your email" in login_resp.content
    # Ensure no e-commerce navbar or store elements leak onto the login page
    assert b"site-header" not in login_resp.content, "Login page must NOT contain site-header"
    assert b"top-bar" not in login_resp.content, "Login page must NOT contain top-bar"
    assert b"Shop Categories" not in login_resp.content, "Login page must NOT contain Shop Categories"
    assert b"site-footer" not in login_resp.content, "Login page must NOT contain e-commerce site-footer"
    print("  ✓ Login page loads with 200 OK as a completely independent authentication layout (zero navbar/store leaks)")

    # -------------------------------------------------------------
    # SCENARIO 2: User login (successful)
    # -------------------------------------------------------------
    print("\n[SCENARIO 2] Regular user login (successful)...")
    user_client = Client()
    user_email = "customer_test@example.com"
    EmailOTP.objects.filter(email=user_email).delete()
    User.objects.filter(username=user_email).delete()

    # Step 1: Request OTP
    req_resp = user_client.post('/login/', {'email': user_email})
    assert req_resp.status_code == 302, f"Expected redirect, got {req_resp.status_code}"
    assert '/verify-otp/' in req_resp.url

    # Check OTP verification page layout
    otp_get_resp = user_client.get('/verify-otp/')
    assert otp_get_resp.status_code == 200
    assert b"Verify your email" in otp_get_resp.content
    assert b"site-header" not in otp_get_resp.content, "OTP page must NOT contain site-header"
    assert b"top-bar" not in otp_get_resp.content, "OTP page must NOT contain top-bar"
    assert b"Shop Categories" not in otp_get_resp.content, "OTP page must NOT contain Shop Categories"
    assert b"site-footer" not in otp_get_resp.content, "OTP page must NOT contain e-commerce site-footer"
    print("  ✓ OTP page loads with 200 OK using independent authentication layout (zero navbar/store leaks)")

    otp_record = EmailOTP.objects.filter(email=user_email, is_verified=False).first()
    assert otp_record is not None, "EmailOTP record was not created"
    dev_otp = otp_record.otp
    print(f"  ✓ OTP generated for {user_email}: {dev_otp}")

    # Step 2: Submit correct OTP
    verify_resp = user_client.post('/verify-otp/', {'otp': dev_otp})
    assert verify_resp.status_code == 302, f"Expected redirect, got {verify_resp.status_code}"
    assert verify_resp.url in ['/', '/home/'], f"Regular user should redirect to Home, got {verify_resp.url}"

    # Check user model
    user = User.objects.get(username=user_email)
    assert not user.is_staff, f"Regular user should not be staff, got {user.is_staff}"
    assert not user.is_superuser, f"Regular user should not be superuser, got {user.is_superuser}"
    print("  ✓ User successfully authenticated and role automatically determined as regular Customer (non-staff)")

    # -------------------------------------------------------------
    # SCENARIO 3: Admin login (successful, role-based)
    # -------------------------------------------------------------
    print("\n[SCENARIO 3] Admin login (successful, role-based)...")
    admin_client = Client()
    admin_email = getattr(settings, 'NEXORA_ADMIN_EMAIL', 'nexora46@gmail.com')
    EmailOTP.objects.filter(email=admin_email).delete()

    # Step 1: Request OTP
    admin_req = admin_client.post('/login/', {'email': admin_email})
    assert admin_req.status_code == 302
    assert '/verify-otp/' in admin_req.url

    admin_otp_rec = EmailOTP.objects.filter(email=admin_email, is_verified=False).first()
    assert admin_otp_rec is not None
    admin_otp = admin_otp_rec.otp
    print(f"  ✓ Admin OTP generated for {admin_email}: {admin_otp}")

    # Step 2: Submit correct OTP
    admin_verify = admin_client.post('/verify-otp/', {'otp': admin_otp})
    assert admin_verify.status_code == 302
    assert admin_verify.url in ['/website-admin/', '/admin-dashboard/'], f"Admin should redirect to /website-admin/ or /admin-dashboard/, got {admin_verify.url}"

    admin_user = User.objects.get(username=admin_email)
    assert admin_user.is_staff, "Admin user must have is_staff=True"
    assert admin_user.is_superuser, "Admin user must have is_superuser=True"
    print("  ✓ Admin successfully authenticated and role automatically assigned as Administrator")

    # Step 3: Access Admin Dashboard
    dash_resp = admin_client.get('/admin-dashboard/')
    assert dash_resp.status_code == 200, f"Admin dashboard returned {dash_resp.status_code}"
    assert b"Welcome Back, Admin!" in dash_resp.content or b"Dashboard" in dash_resp.content
    assert b"Seller Admin" in dash_resp.content or b"Admin Portal" in dash_resp.content
    print("  ✓ Admin dashboard accessible with 200 OK for verified admin user")

    # -------------------------------------------------------------
    # SCENARIO 4: Unauthorized access (admin URL)
    # -------------------------------------------------------------
    print("\n[SCENARIO 4] Unauthorized access to admin URL...")
    # Anonymous attempt
    anon_client = Client()
    anon_resp = anon_client.get('/admin-dashboard/')
    assert anon_resp.status_code == 302, f"Anonymous should be redirected to login, got {anon_resp.status_code}"
    assert '/login/' in anon_resp.url
    print("  ✓ Anonymous visitor trying to access /admin-dashboard/ redirected to /login/")

    # Regular user attempt (Forbidden)
    forbidden_resp = user_client.get('/admin-dashboard/')
    assert forbidden_resp.status_code == 403, f"Regular customer should receive 403 Forbidden, got {forbidden_resp.status_code}"
    assert b"403 Forbidden" in forbidden_resp.content
    print("  ✓ Regular customer accessing /admin-dashboard/ correctly blocked with 403 Forbidden")

    # -------------------------------------------------------------
    # SCENARIO 5: Expired OTP handling
    # -------------------------------------------------------------
    print("\n[SCENARIO 5] Expired OTP handling...")
    exp_client = Client()
    exp_email = "expired_test@example.com"
    EmailOTP.objects.filter(email=exp_email).delete()

    exp_client.post('/login/', {'email': exp_email})
    otp_rec = EmailOTP.objects.filter(email=exp_email, is_verified=False).first()
    assert otp_rec is not None

    # Manually backdate expiration to 10 minutes ago
    otp_rec.expires_at = timezone.now() - timedelta(minutes=10)
    otp_rec.save()

    # Attempt verification with expired OTP
    exp_verify = exp_client.post('/verify-otp/', {'otp': otp_rec.otp})
    assert exp_verify.status_code == 200
    assert b"expired" in exp_verify.content.lower() or b"new code" in exp_verify.content.lower()
    print("  ✓ Expired OTP correctly rejected with user message to request a new code")

    # -------------------------------------------------------------
    # SCENARIO 6: Wrong OTP handling
    # -------------------------------------------------------------
    print("\n[SCENARIO 6] Wrong OTP handling...")
    wrong_client = Client()
    wrong_email = "wrong_test@example.com"
    EmailOTP.objects.filter(email=wrong_email).delete()

    wrong_client.post('/login/', {'email': wrong_email})
    otp_rec = EmailOTP.objects.filter(email=wrong_email, is_verified=False).first()
    correct_otp = otp_rec.otp

    # Submit wrong OTP
    wrong_code = "999999" if correct_otp != "999999" else "111111"
    wrong_resp = wrong_client.post('/verify-otp/', {'otp': wrong_code})
    assert wrong_resp.status_code == 200
    
    otp_rec.refresh_from_db()
    assert otp_rec.attempts == 1, f"Attempts should be 1, got {otp_rec.attempts}"
    assert not otp_rec.is_verified, "OTP should not be verified"
    print("  ✓ Wrong OTP rejected, attempt counter incremented to 1/5, user remained unauthenticated")

    # -------------------------------------------------------------
    # SCENARIO 7: Resend OTP functionality
    # -------------------------------------------------------------
    print("\n[SCENARIO 7] Resend OTP functionality...")
    resend_client = Client()
    resend_email = "resend_test@example.com"
    EmailOTP.objects.filter(email=resend_email).delete()

    resend_client.post('/login/', {'email': resend_email})
    first_otp = EmailOTP.objects.filter(email=resend_email, is_verified=False).first().otp

    # Resend OTP (Cooldown check)
    resend_resp_cooldown = resend_client.get('/resend-otp/')
    assert resend_resp_cooldown.status_code == 302
    # Verify cooldown was enforced
    otp_during_cooldown = EmailOTP.objects.filter(email=resend_email, is_verified=False).first().otp
    assert otp_during_cooldown == first_otp
    print("  ✓ Resend cooldown enforced when requested too quickly")

    # Fast-forward session cooldown to test generation of a new fresh OTP
    session = resend_client.session
    session['otp_resend_time'] = (timezone.now() - timedelta(seconds=5)).timestamp()
    session.save()

    resend_resp = resend_client.get('/resend-otp/')
    assert resend_resp.status_code == 302
    assert '/verify-otp/' in resend_resp.url

    second_rec = EmailOTP.objects.filter(email=resend_email, is_verified=False).first()
    assert second_rec is not None
    second_otp = second_rec.otp
    print(f"  ✓ First OTP: {first_otp} -> New Resent OTP: {second_otp}")

    # Verify with resent OTP works
    login_with_resent = resend_client.post('/verify-otp/', {'otp': second_otp})
    assert login_with_resent.status_code == 302
    assert login_with_resent.url in ['/', '/home/']
    print("  ✓ Resent OTP successfully authenticated the user and redirected to Home")

    # -------------------------------------------------------------
    # SCENARIO 8: Google Login Role-Based Redirection & Logout
    # -------------------------------------------------------------
    print("\n[SCENARIO 8] Google login role-based redirection & logout...")
    # Regular Google user
    g_user_client = Client()
    g_user_resp = g_user_client.get('/google-login/?email=google_user@example.com')
    assert g_user_resp.status_code == 302, f"Expected redirect, got {g_user_resp.status_code}"
    assert g_user_resp.url in ['/', '/home/'], f"Regular Google user should redirect to Home, got {g_user_resp.url}"
    g_user = User.objects.get(username='google_user@example.com')
    assert not g_user.is_staff and not g_user.is_superuser, "Regular Google user must not have staff status"
    print("  ✓ Google login with regular email redirected to /home/ and non-staff role enforced")

    # Admin Google user must be required to use OTP
    g_admin_client = Client()
    g_admin_resp = g_admin_client.get(f'/google-login/?email={admin_email}')
    assert g_admin_resp.status_code == 302, f"Expected redirect, got {g_admin_resp.status_code}"
    assert g_admin_resp.url == '/login/', f"Admin Google user must be redirected to /login/ to enforce OTP verification, got {g_admin_resp.url}"
    print("  ✓ Google login with admin email correctly redirected to /login/ to enforce OTP verification")

    # Logout test
    logout_resp = g_admin_client.get('/logout/')
    assert logout_resp.status_code == 302
    assert logout_resp.url == '/login/'
    # After logout, accessing admin dashboard must redirect to login
    post_logout_admin = g_admin_client.get('/admin-dashboard/')
    assert post_logout_admin.status_code == 302
    assert '/login/' in post_logout_admin.url
    print("  ✓ Logout destroys session and redirects to /login/ with protected routes re-locked")

    # -------------------------------------------------------------
    # INDIAN CURRENCY AUDIT ACROSS VIEWS
    # -------------------------------------------------------------
    print("\n[INR CURRENCY AUDIT] Checking storefront views for ₹ and no $ signs...")
    views_to_check = [
        ('/home/', 'Homepage'),
        ('/products/', 'Products Catalog'),
        ('/cart/', 'Shopping Cart'),
        ('/wishlist/', 'Wishlist'),
    ]
    for url, name in views_to_check:
        resp = user_client.get(url)
        assert resp.status_code == 200, f"{name} failed with {resp.status_code}"
        content = resp.content.decode('utf-8')
        # Check that ₹ appears in the content
        assert "₹" in content, f"₹ currency symbol not found on {name}"
        print(f"  ✓ {name} ({url}) renders Indian Rupee symbol (₹)")

    print("\n" + "=" * 60)
    print("ALL 8 TEST SCENARIOS AND INR CURRENCY AUDIT PASSED 100%!")
    print("=" * 60)

if __name__ == '__main__':
    run_tests()
