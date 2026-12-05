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
    // 1. Add to Cart & Buy Now form submissions
    document.addEventListener('submit', function (e) {
      const form = e.target.closest('.add-to-cart-form, .ajax-add-to-cart');
      if (!form) return;

      const submitter = e.submitter || document.activeElement;
      const isBuyNow = (submitter && submitter.name === 'buy_now' && submitter.value === '1') || 
                       (submitter && submitter.classList.contains('buy-now-btn'));

      // Validate variants if this is a product detail form
      const sizeInputs = form.querySelectorAll('input[name="selected_size"]');
      if (sizeInputs.length > 0) {
        const checkedSize = form.querySelector('input[name="selected_size"]:checked');
        if (!checkedSize || !checkedSize.value) {
          e.preventDefault();
          showToast('Please select a size before proceeding.', 'error');
          return;
        }
      }

      const colorInputs = form.querySelectorAll('input[name="selected_color"]');
      if (colorInputs.length > 0) {
        const checkedColor = form.querySelector('input[name="selected_color"]:checked');
        if (!checkedColor || !checkedColor.value) {
          e.preventDefault();
          showToast('Please select a color before proceeding.', 'error');
          return;
        }
      }

      e.preventDefault();
      const submitBtn = (submitter && submitter.tagName === 'BUTTON') ? submitter : form.querySelector('button[type="submit"]');
      const originalText = submitBtn ? submitBtn.innerHTML : '';

      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = `
          <svg class="animate-spin" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="display:inline-block; vertical-align:middle; margin-right:4px;">
            <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" stroke-opacity="0.25"></circle>
            <path d="M12 2a10 10 0 0 1 10 10" stroke="currentColor" stroke-width="4"></path>
          </svg> ${isBuyNow ? 'Processing...' : 'Adding...'}
        `;
      }

      const formData = new FormData(form);
      if (isBuyNow) {
        formData.set('buy_now', '1');
      }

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
          if (data.cart_count !== undefined) {
            updateCartBadges(data.cart_count);
          }
          if (data.buy_now && data.redirect_url) {
            showToast('Redirecting to checkout...', 'success');
            setTimeout(() => {
              window.location.href = data.redirect_url;
            }, 250);
            return;
          }
          showToast(data.message || 'Product added to cart!', 'success');
        } else {
          showToast(data.message || 'Could not add to cart', 'error');
        }
      })
      .catch(() => {
        // Fallback to normal form submission if fetch fails
        if (isBuyNow) {
          const hiddenBuy = document.createElement('input');
          hiddenBuy.type = 'hidden';
          hiddenBuy.name = 'buy_now';
          hiddenBuy.value = '1';
          form.appendChild(hiddenBuy);
        }
        form.submit();
      })
      .finally(() => {
        if (submitBtn && !isBuyNow) {
          submitBtn.disabled = false;
          submitBtn.innerHTML = originalText;
        }
      });
    });

    // 2. Clear Cart submission handler (AJAX with fallback)
    document.addEventListener('submit', function (e) {
      const clearForm = e.target.closest('#clearCartForm, .clear-cart-form');
      if (!clearForm) return;

      e.preventDefault();
      const submitBtn = clearForm.querySelector('button[type="submit"]');
      const originalHtml = submitBtn ? submitBtn.innerHTML : '';
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = `
          <svg class="animate-spin" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="display:inline-block; vertical-align:middle; margin-right:4px;">
            <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" stroke-opacity="0.25"></circle>
            <path d="M12 2a10 10 0 0 1 10 10" stroke="currentColor" stroke-width="4"></path>
          </svg> Clearing...
        `;
      }

      fetch(clearForm.action, {
        method: 'POST',
        body: new FormData(clearForm),
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'X-CSRFToken': getCsrfToken()
        }
      })
      .then(response => {
        if (!response.ok && response.redirected) {
          window.location.reload();
          return null;
        }
        return response.json().catch(() => null);
      })
      .then(data => {
        updateCartBadges(0);
        showToast('Your cart has been cleared.', 'success');
        const layout = document.querySelector('.cart-layout');
        if (layout) {
          layout.style.opacity = '0';
          layout.style.transform = 'translateY(8px)';
          layout.style.transition = 'all 0.25s ease';
        }
        setTimeout(() => {
          window.location.reload();
        }, 300);
      })
      .catch(() => {
        // Fallback standard submit
        clearForm.submit();
      });
    });

    // 3. Cart item quantity controls (+ / -)
    document.addEventListener('click', function (e) {
      const qtyBtn = e.target.closest('.cart-qty-btn');
      if (!qtyBtn) return;

      const itemId = qtyBtn.getAttribute('data-item-id');
      const action = qtyBtn.getAttribute('data-action');
      if (!itemId || !action) return;

      qtyBtn.disabled = true;
      const formData = new FormData();
      formData.append('action', action);

      fetch(`/cart/update/${itemId}/`, {
        method: 'POST',
        body: formData,
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'X-CSRFToken': getCsrfToken()
        }
      })
      .then(r => r.json())
      .then(data => {
        if (data && data.success) {
          updateCartBadges(data.cart_count);
          if (data.item_quantity <= 0) {
            const row = document.getElementById(`cart-item-${itemId}`);
            if (row) {
              row.style.opacity = '0';
              row.style.transition = 'all 0.2s ease';
              setTimeout(() => {
                row.remove();
                if (data.cart_count === 0) window.location.reload();
              }, 200);
            }
          } else {
            const input = document.getElementById(`qty-input-${itemId}`);
            if (input) input.value = data.item_quantity;
            const subtotalEl = document.getElementById(`subtotal-${itemId}`);
            if (subtotalEl) subtotalEl.textContent = data.item_subtotal_formatted;
          }
          const summarySubtotal = document.getElementById('cart-summary-subtotal');
          if (summarySubtotal && data.subtotal_formatted) summarySubtotal.textContent = data.subtotal_formatted;
          const summaryTotal = document.getElementById('cart-summary-total');
          if (summaryTotal && data.total_formatted) summaryTotal.textContent = data.total_formatted;
          const summarySavings = document.getElementById('cart-summary-savings');
          if (summarySavings && data.savings_formatted) summarySavings.textContent = '-' + data.savings_formatted;
          showToast(data.message, 'success');
        } else {
          showToast((data && data.message) || 'Could not update quantity', 'error');
        }
      })
      .catch(() => {
        window.location.reload();
      })
      .finally(() => {
        qtyBtn.disabled = false;
      });
    });

    // 4. Cart item remove button (&times;)
    document.addEventListener('submit', function (e) {
      const removeForm = e.target.closest('form[action*="/cart/remove/"]');
      if (!removeForm) return;

      e.preventDefault();
      fetch(removeForm.action, {
        method: 'POST',
        body: new FormData(removeForm),
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'X-CSRFToken': getCsrfToken()
        }
      })
      .then(r => r.json().catch(() => null))
      .then(data => {
        if (data && data.success) {
          updateCartBadges(data.cart_count);
          showToast(data.message, 'success');
          const row = removeForm.closest('.cart-item-row');
          if (row) {
            row.style.opacity = '0';
            row.style.transform = 'scale(0.95)';
            row.style.transition = 'all 0.25s ease';
            setTimeout(() => {
              row.remove();
              if (data.cart_count === 0) {
                window.location.reload();
              } else {
                const summarySubtotal = document.getElementById('cart-summary-subtotal');
                if (summarySubtotal && data.subtotal_formatted) summarySubtotal.textContent = data.subtotal_formatted;
                const summaryTotal = document.getElementById('cart-summary-total');
                if (summaryTotal && data.total_formatted) summaryTotal.textContent = data.total_formatted;
              }
            }, 250);
          }
        } else {
          removeForm.submit();
        }
      })
      .catch(() => {
        removeForm.submit();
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
