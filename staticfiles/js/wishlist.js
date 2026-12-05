/**
 * NEXORA - Wishlist Module (Vanilla JavaScript)
 * Handles wishlist heart icon toggling and live wishlist count updating
 */

(function () {
  'use strict';

  function getCsrfToken() {
    if (window.NexoraCart && window.NexoraCart.getCsrfToken) {
      return window.NexoraCart.getCsrfToken();
    }
    const metaToken = document.querySelector('meta[name="csrf-token"]');
    if (metaToken) return metaToken.getAttribute('content');
    const cookieMatch = document.cookie.match(/csrftoken=([^;]+)/);
    return cookieMatch ? cookieMatch[1] : '';
  }

  function updateWishlistBadges(count) {
    const badges = document.querySelectorAll('.wishlist-count-badge');
    badges.forEach(badge => {
      badge.textContent = count;
      badge.style.display = count > 0 ? 'inline-flex' : 'none';
      badge.style.transform = 'scale(1.25)';
      setTimeout(() => {
        badge.style.transform = 'scale(1)';
        badge.style.transition = 'transform 0.2s ease';
      }, 150);
    });
  }

  function initWishlist() {
    document.addEventListener('click', function (e) {
      const btn = e.target.closest('[data-action="toggle-wishlist"]');
      if (!btn) return;

      e.preventDefault();
      const productId = btn.getAttribute('data-product-id');
      const toggleUrl = btn.getAttribute('data-url') || `/wishlist/toggle/${productId}/`;

      // Optimistic UI toggle
      const wasActive = btn.classList.contains('active');
      btn.classList.toggle('active', !wasActive);

      fetch(toggleUrl, {
        method: 'POST',
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'X-CSRFToken': getCsrfToken()
        }
      })
      .then(response => {
        if (response.redirected && response.url.includes('/login/')) {
          // User needs to log in
          window.location.href = `/login/?next=${encodeURIComponent(window.location.pathname)}`;
          return null;
        }
        return response.json();
      })
      .then(data => {
        if (!data) return;
        if (data.success) {
          btn.classList.toggle('active', data.is_wishlisted);
          if (data.wishlist_count !== undefined) {
            updateWishlistBadges(data.wishlist_count);
          }
          if (window.NexoraCart && window.NexoraCart.showToast) {
            window.NexoraCart.showToast(data.message, 'success');
          }
        } else {
          // Revert optimistic state
          btn.classList.toggle('active', wasActive);
          if (window.NexoraCart && window.NexoraCart.showToast) {
            window.NexoraCart.showToast(data.message || 'Could not update wishlist', 'error');
          }
        }
      })
      .catch(() => {
        // Revert on error
        btn.classList.toggle('active', wasActive);
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initWishlist);
  } else {
    initWishlist();
  }

  window.NexoraWishlist = {
    updateWishlistBadges: updateWishlistBadges
  };
})();
