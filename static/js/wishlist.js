/**
   BUYORA - Wishlist Module (Vanilla JavaScript)
   Handles wishlist heart icon toggling, live count badges, and Wishlist Page 'X' removal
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
    const badges = document.querySelectorAll('.wishlist-count-badge, .nav-wishlist-badge');
    badges.forEach(badge => {
      badge.textContent = count;
      badge.style.display = count > 0 ? 'inline-flex' : 'none';
      badge.style.transform = 'scale(1.25)';
      setTimeout(() => {
        badge.style.transform = 'scale(1)';
        badge.style.transition = 'transform 0.2s ease';
      }, 150);
    });

    const headerCount = document.getElementById('wishlistHeaderCount');
    if (headerCount) {
      headerCount.textContent = `(${count})`;
    }
  }

  function removeCardFromDOM(btn, productId) {
    const card = btn.closest('.product-card, [id^="wishlist-item-"], .wishlist-card-item');
    if (card) {
      card.style.transition = 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)';
      card.style.opacity = '0';
      card.style.transform = 'scale(0.85)';
      setTimeout(() => {
        card.remove();
        const remaining = document.querySelectorAll('.wishlist-grid .product-card, .wishlist-grid [id^="wishlist-item-"], .wishlist-grid .wishlist-card-item');
        updateWishlistBadges(remaining.length);

        if (remaining.length === 0) {
          const grid = document.querySelector('.wishlist-grid');
          if (grid) grid.style.display = 'none';
          const emptyState = document.getElementById('wishlistEmptyState');
          if (emptyState) emptyState.style.display = 'block';
        }
      }, 300);
    }
  }

  function initWishlist() {
    document.addEventListener('click', function (e) {
      const btn = e.target.closest('[data-action="toggle-wishlist"], [data-action="remove-wishlist"], .ajax-wishlist-toggle, .wishlist-toggle-btn, .btn-card-wishlist, .wishlist-remove-btn');
      if (!btn) return;

      let productId = btn.getAttribute('data-product-id');
      if (!productId) {
        const form = btn.closest('form');
        if (form && form.action) {
          const match = form.action.match(/\/wishlist\/toggle\/(\d+)\//);
          if (match) productId = match[1];
        }
      }

      // If no product ID could be resolved, allow natural form submission
      if (!productId) return;

      // Prevent link or form navigation for seamless AJAX execution
      e.preventDefault();
      e.stopPropagation();

      const toggleUrl = btn.getAttribute('data-url') || (btn.closest('form') ? btn.closest('form').action : null) || `/wishlist/toggle/${productId}/`;
      const isWishlistPage = Boolean(window.location.pathname.includes('/wishlist') || document.querySelector('.wishlist-grid'));
      const isRemoveBtn = btn.getAttribute('data-action') === 'remove-wishlist' || btn.classList.contains('wishlist-remove-btn');

      // Optimistic visual feedback for heart buttons
      const matchingBtns = document.querySelectorAll(`[data-product-id="${productId}"]`);
      const wasActive = btn.classList.contains('active');
      const willBeActive = isRemoveBtn ? false : !wasActive;

      matchingBtns.forEach(b => {
        b.classList.toggle('active', willBeActive);
        b.setAttribute('title', willBeActive ? 'Remove from Wishlist' : 'Save to Wishlist');
        const heartSvg = b.querySelector('svg');
        if (heartSvg && !b.classList.contains('wishlist-remove-btn')) {
          heartSvg.setAttribute('fill', willBeActive ? '#EF4444' : 'none');
          heartSvg.setAttribute('stroke', willBeActive ? '#EF4444' : 'currentColor');
          heartSvg.style.color = willBeActive ? '#EF4444' : '';
        }
      });

      // If on the wishlist page and removing, animate card immediately
      if (isWishlistPage && (isRemoveBtn || wasActive)) {
        removeCardFromDOM(btn, productId);
      }

      fetch(toggleUrl, {
        method: 'POST',
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'X-CSRFToken': getCsrfToken()
        }
      })
      .then(response => {
        if (!response.ok && response.redirected && response.url.includes('/login/')) {
          window.location.href = `/login/?next=${encodeURIComponent(window.location.pathname)}`;
          return null;
        }
        return response.json();
      })
      .then(data => {
        if (!data) return;
        if (data.success) {
          const isWish = data.is_wishlisted;
          matchingBtns.forEach(b => {
            b.classList.toggle('active', isWish);
            b.setAttribute('title', isWish ? 'Remove from Wishlist' : 'Save to Wishlist');
            const heartSvg = b.querySelector('svg');
            if (heartSvg && !b.classList.contains('wishlist-remove-btn')) {
              heartSvg.setAttribute('fill', isWish ? '#EF4444' : 'none');
              heartSvg.setAttribute('stroke', isWish ? '#EF4444' : 'currentColor');
              heartSvg.style.color = isWish ? '#EF4444' : '';
            }
          });

          if (data.wishlist_count !== undefined) {
            updateWishlistBadges(data.wishlist_count);
          }

          // If item was removed on wishlist page, ensure card is gone
          if (isWishlistPage && !isWish) {
            removeCardFromDOM(btn, productId);
          }

          if (window.NexoraCart && window.NexoraCart.showToast) {
            window.NexoraCart.showToast(data.message || (isWish ? 'Added to wishlist!' : 'Removed from wishlist.'), 'success');
          }
        } else {
          // Revert optimistic state
          matchingBtns.forEach(b => {
            b.classList.toggle('active', wasActive);
            b.setAttribute('title', wasActive ? 'Remove from Wishlist' : 'Save to Wishlist');
            const heartSvg = b.querySelector('svg');
            if (heartSvg && !b.classList.contains('wishlist-remove-btn')) {
              heartSvg.setAttribute('fill', wasActive ? '#EF4444' : 'none');
              heartSvg.setAttribute('stroke', wasActive ? '#EF4444' : 'currentColor');
              heartSvg.style.color = wasActive ? '#EF4444' : '';
            }
          });
          if (window.NexoraCart && window.NexoraCart.showToast) {
            window.NexoraCart.showToast(data.message || 'Could not update wishlist', 'error');
          }
        }
      })
      .catch((err) => {
        console.error('Wishlist error:', err);
        matchingBtns.forEach(b => {
          b.classList.toggle('active', wasActive);
        });
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initWishlist);
  } else {
    initWishlist();
  }

  window.NexoraWishlist = {
    updateWishlistBadges: updateWishlistBadges,
    removeCardFromDOM: removeCardFromDOM
  };
})();
