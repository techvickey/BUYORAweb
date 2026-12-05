/**
 * NEXORA - Cart Module (Vanilla JavaScript)
 * Handles AJAX Add-to-Cart and live cart badge updates
 */

(function () {
  'use strict';

  function getCsrfToken() {
    const metaToken = document.querySelector('meta[name="csrf-token"]');
    if (metaToken) return metaToken.getAttribute('content');
    const inputToken = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (inputToken) return inputToken.value;
    const cookieMatch = document.cookie.match(/csrftoken=([^;]+)/);
    return cookieMatch ? cookieMatch[1] : '';
  }

  function showToast(message, type = 'success') {
    let container = document.getElementById('messagesContainer');
    if (!container) {
      container = document.createElement('div');
      container.id = 'messagesContainer';
      container.className = 'messages-container';
      document.body.appendChild(container);
    }

    const toast = document.createElement('div');
    toast.className = `alert-toast ${type}`;
    toast.innerHTML = `
      <span>${message}</span>
      <span class="alert-close" onclick="this.parentElement.remove()">&times;</span>
    `;
    container.appendChild(toast);

    setTimeout(() => {
      if (toast.parentElement) {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(20px)';
        toast.style.transition = 'all 0.3s ease';
        setTimeout(() => toast.remove(), 300);
      }
    }, 3500);
  }

  function updateCartBadges(count) {
    const badges = document.querySelectorAll('.cart-count-badge');
    badges.forEach(badge => {
      badge.textContent = count;
      badge.style.display = count > 0 ? 'inline-flex' : 'none';
      // Subtle bounce animation
      badge.style.transform = 'scale(1.25)';
      setTimeout(() => {
        badge.style.transform = 'scale(1)';
        badge.style.transition = 'transform 0.2s ease';
      }, 150);
    });
  }

  function initCart() {
    // 1. Add to Cart form submissions or buttons
    document.addEventListener('submit', function (e) {
      const form = e.target.closest('.add-to-cart-form');
      if (!form) return;

      e.preventDefault();
      const submitBtn = form.querySelector('button[type="submit"]');
      const originalText = submitBtn ? submitBtn.innerHTML : '';

      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = `
          <svg class="animate-spin" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 12a9 9 0 1 1-6.219-8.56"/>
          </svg> Adding...
        `;
      }

      const formData = new FormData(form);

      fetch(form.action, {
        method: 'POST',
        body: formData,
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'X-CSRFToken': getCsrfToken()
        }
      })
      .then(response => response.json())
      .then(data => {
        if (data.success) {
          showToast(data.message || 'Product added to cart!', 'success');
          if (data.cart_count !== undefined) {
            updateCartBadges(data.cart_count);
          }
        } else {
          showToast(data.message || 'Could not add to cart', 'error');
        }
      })
      .catch(() => {
        // Fallback to normal form submission if fetch fails
        form.submit();
      })
      .finally(() => {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.innerHTML = originalText;
        }
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initCart);
  } else {
    initCart();
  }

  window.NexoraCart = {
    showToast: showToast,
    updateCartBadges: updateCartBadges,
    getCsrfToken: getCsrfToken
  };
})();
