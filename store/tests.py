from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from store.models import UserProfile

class ProfileViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='nexora_test_user@example.com',
            email='nexora_test_user@example.com'
        )
        self.profile, _ = UserProfile.objects.get_or_create(user=self.user)
        self.profile_url = reverse('profile')

    def test_first_time_user_has_saved_info_false(self):
        self.client.force_login(self.user)
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['has_saved_info'])
        self.assertContains(response, 'No personal information added yet.')
        self.assertContains(response, 'Add Personal Information')

    def test_save_personal_info_ajax_and_persistence(self):
        self.client.force_login(self.user)
        post_data = {
            'first_name': 'Aarav',
            'last_name': 'Sharma',
            'phone': '+91 9876543210',
            'address': '402 Skyline Towers, MG Road',
            'city': 'Bengaluru',
            'state': 'Karnataka',
            'pincode': '560001',
        }
        response = self.client.post(
            self.profile_url,
            data=post_data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 200)
        json_data = response.json()
        self.assertTrue(json_data['success'])
        self.assertEqual(json_data['data']['full_name'], 'Aarav Sharma')
        self.assertEqual(json_data['data']['phone'], '+91 9876543210')
        self.assertEqual(json_data['data']['city_state_pin'], 'Bengaluru, Karnataka - 560001')

        # Verify database persistence
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Aarav')
        self.assertEqual(self.user.last_name, 'Sharma')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.phone, '+91 9876543210')
        self.assertEqual(self.profile.address, '402 Skyline Towers, MG Road')
        self.assertEqual(self.profile.city, 'Bengaluru')
        self.assertEqual(self.profile.pincode, '560001')

        # Test subsequent GET request reflects saved info state
        get_response = self.client.get(self.profile_url)
        self.assertEqual(get_response.status_code, 200)
        self.assertTrue(get_response.context['has_saved_info'])
        self.assertContains(get_response, 'Aarav Sharma')
        self.assertContains(get_response, '402 Skyline Towers, MG Road')
        self.assertContains(get_response, '560001')

    def test_unauthenticated_redirect(self):
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, 302)

    def test_standard_post_redirects_and_saves(self):
        self.client.force_login(self.user)
        post_data = {
            'first_name': 'Riya',
            'last_name': 'Patel',
            'phone': '+91 9123456780',
            'address': 'Flat 101, Palm Grove, Koramangala',
            'city': 'Bengaluru',
            'state': 'Karnataka',
            'pincode': '560034',
        }
        response = self.client.post(self.profile_url, data=post_data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, self.profile_url)

        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Riya')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.phone, '+91 9123456780')


