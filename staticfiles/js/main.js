/**
 * NEXORA - Master Vanilla JavaScript Engine
 * Pure Vanilla JavaScript (No jQuery, No external UI libraries)
 */

document.addEventListener('DOMContentLoaded', () => {
  initToasts();
  initAjaxCart();
  initAjaxWishlist();
  initImageGallery();
  initOtpInputs();
  initOtpTimer();
  initAdminCharts();
});

/* ----------------------------------------------------
 * 1. Flash Message / Toast Notifications
 * ---------------------------------------------------- */
function initToasts() {
  const toasts = document.querySelectorAll('.alert-toast');
  toasts.forEach(toast => {
    // Auto remove after 6 seconds
    const timer = setTimeout(() => {
      dismissToast(toast);
    }, 6000);

    const closeBtn = toast.querySelector('.alert-close');
    if (closeBtn) {
      closeBtn.addEventListener('click', () => {
        clearTimeout(timer);
        dismissToast(toast);
      });
    }
  });
}

function dismissToast(toast) {
  toast.style.transition = 'opacity 0.3s ease, transform 0.3s ease';
  toast.style.opacity = '0';
  toast.style.transform = 'translateX(50px)';
  setTimeout(() => toast.remove(), 300);
}

function showToast(message, type = 'success') {
  let container = document.querySelector('.messages-container');
  if (!container) {
    container = document.createElement('div');
    container.className = 'messages-container';
    document.body.appendChild(container);
  }

  const toast = document.createElement('div');
  toast.className = `alert-toast ${type}`;
  toast.innerHTML = `
    <div class="alert-content">${escapeHtml(message)}</div>
    <span class="alert-close">&times;</span>
  `;

  container.appendChild(toast);
  initToasts();
}

function escapeHtml(text) {
  const div = document.createElement('div');
  div.innerText = text;
  return div.innerHTML;
}

/* ----------------------------------------------------
 * 2. AJAX Add to Cart & Badge Updates
 * ---------------------------------------------------- */
function initAjaxCart() {
  document.querySelectorAll('.ajax-add-to-cart').forEach(form => {
    form.addEventListener('submit', async (e) => {
      // If Buy Now button was clicked, let standard POST navigate directly to checkout
      if (e.submitter && e.submitter.classList.contains('buy-now-btn')) {
        return;
      }
      e.preventDefault();

      const submitBtn = form.querySelector('button[type="submit"]');
      const originalText = submitBtn ? submitBtn.innerHTML : '';
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = 'Adding...';
      }

      const formData = new FormData(form);
      const url = form.getAttribute('action');

      try {
        const response = await fetch(url, {
          method: 'POST',
          body: formData,
          headers: {
            'X-Requested-With': 'XMLHttpRequest',
          }
        });

        const data = await response.json();
        if (response.ok && data.success) {
          showToast(data.message, 'success');
          updateCartBadge(data.cart_count);
        } else {
          showToast(data.message || 'Unable to add to cart.', 'error');
        }
      } catch (err) {
        console.error('Add to cart error:', err);
        showToast('An unexpected network error occurred.', 'error');
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.innerHTML = originalText;
        }
      }
    });
  });

  // Cart page quantity controls
  document.querySelectorAll('.cart-qty-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const itemId = btn.dataset.itemId;
      const action = btn.dataset.action;
      const csrfToken = getCookie('csrftoken');

      btn.disabled = true;

      const formData = new FormData();
      formData.append('action', action);
      formData.append('csrfmiddlewaretoken', csrfToken);

      try {
        const response = await fetch(`/cart/update/${itemId}/`, {
          method: 'POST',
          body: formData,
          headers: { 'X-Requested-With': 'XMLHttpRequest' }
        });
        const data = await response.json();
        if (data.success) {
          updateCartBadge(data.cart_count);
          if (data.item_quantity <= 0) {
            const itemRow = document.getElementById(`cart-item-${itemId}`);
            if (itemRow) itemRow.remove();
          } else {
            const qtyInput = document.getElementById(`qty-input-${itemId}`);
            if (qtyInput) qtyInput.value = data.item_quantity;
            const subtotalEl = document.getElementById(`subtotal-${itemId}`);
            if (subtotalEl) subtotalEl.innerText = `$${data.item_subtotal.toFixed(2)}`;
          }

          // Update summary totals
          const summarySubtotal = document.getElementById('cart-summary-subtotal');
          if (summarySubtotal) summarySubtotal.innerText = `$${data.subtotal.toFixed(2)}`;
          const summarySavings = document.getElementById('cart-summary-savings');
          if (summarySavings) summarySavings.innerText = `-$${data.savings.toFixed(2)}`;
          const summaryTotal = document.getElementById('cart-summary-total');
          if (summaryTotal) summaryTotal.innerText = `$${data.total.toFixed(2)}`;

          // If cart empty, reload to show empty state
          if (data.cart_count === 0) {
            window.location.reload();
          }
        } else {
          showToast(data.message, 'warning');
        }
      } catch (err) {
        console.error('Cart update error:', err);
      } finally {
        btn.disabled = false;
      }
    });
  });
}

function updateCartBadge(count) {
  const badges = document.querySelectorAll('.cart-count-badge');
  badges.forEach(badge => {
    badge.innerText = count;
    badge.style.display = count > 0 ? 'inline-flex' : 'none';
  });
}

/* ----------------------------------------------------
 * 3. AJAX Wishlist Toggle
 * ---------------------------------------------------- */
function initAjaxWishlist() {
  document.querySelectorAll('.ajax-wishlist-toggle').forEach(btn => {
    btn.addEventListener('click', async (e) => {
      e.preventDefault();
      const productId = btn.dataset.productId;
      const csrfToken = getCookie('csrftoken');

      if (!productId) return;

      const formData = new FormData();
      formData.append('csrfmiddlewaretoken', csrfToken);

      try {
        const response = await fetch(`/wishlist/toggle/${productId}/`, {
          method: 'POST',
          body: formData,
          headers: { 'X-Requested-With': 'XMLHttpRequest' }
        });

        if (response.status === 403 || response.redirected) {
          window.location.href = '/login/?next=' + encodeURIComponent(window.location.pathname);
          return;
        }

        const data = await response.json();
        if (data.success) {
          showToast(data.message, 'info');
          if (data.is_wishlisted) {
            btn.classList.add('active');
            btn.setAttribute('aria-label', 'Remove from wishlist');
          } else {
            btn.classList.remove('active');
            btn.setAttribute('aria-label', 'Add to wishlist');
          }

          // Update header wishlist badge
          const badges = document.querySelectorAll('.wishlist-count-badge');
          badges.forEach(badge => {
            badge.innerText = data.wishlist_count;
            badge.style.display = data.wishlist_count > 0 ? 'inline-flex' : 'none';
          });
        }
      } catch (err) {
        console.error('Wishlist error:', err);
      }
    });
  });
}

/* ----------------------------------------------------
 * 4. Product Gallery Image Switcher
 * ---------------------------------------------------- */
function initImageGallery() {
  const mainImage = document.getElementById('main-product-img');
  const thumbs = document.querySelectorAll('.gallery-thumb');

  if (!mainImage || thumbs.length === 0) return;

  thumbs.forEach(thumb => {
    thumb.addEventListener('click', () => {
      thumbs.forEach(t => t.classList.remove('active'));
      thumb.classList.add('active');
      const targetSrc = thumb.dataset.fullImg;
      if (targetSrc) {
        mainImage.src = targetSrc;
      }
    });
  });
}

/* ----------------------------------------------------
 * 5. OTP 6-Box Input Auto-jump
 * ---------------------------------------------------- */
function initOtpInputs() {
  const otpBoxes = document.querySelectorAll('.otp-digit-input');
  if (otpBoxes.length === 0) return;

  otpBoxes.forEach((box, index) => {
    box.addEventListener('input', (e) => {
      const val = box.value;
      if (val.length === 1 && index < otpBoxes.length - 1) {
        otpBoxes[index + 1].focus();
      }
    });

    box.addEventListener('keydown', (e) => {
      if (e.key === 'Backspace' && !box.value && index > 0) {
        otpBoxes[index - 1].focus();
      }
    });

    // Handle paste event
    box.addEventListener('paste', (e) => {
      e.preventDefault();
      const pasteData = (e.clipboardData || window.clipboardData).getData('text').trim();
      if (/^\d{6}$/.test(pasteData)) {
        pasteData.split('').forEach((char, i) => {
          if (otpBoxes[i]) otpBoxes[i].value = char;
        });
        otpBoxes[otpBoxes.length - 1].focus();
      }
    });
  });
}

/* ----------------------------------------------------
 * 6. OTP Resend Countdown Timer
 * ---------------------------------------------------- */
function initOtpTimer() {
  const timerEl = document.getElementById('otp-countdown');
  const resendBtn = document.getElementById('resend-otp-btn');
  if (!timerEl || !resendBtn) return;

  let seconds = parseInt(timerEl.dataset.seconds || 0, 10);
  if (seconds <= 0) {
    timerEl.parentElement.style.display = 'none';
    resendBtn.style.display = 'inline-block';
    return;
  }

  resendBtn.style.display = 'none';
  timerEl.parentElement.style.display = 'block';

  const interval = setInterval(() => {
    seconds -= 1;
    timerEl.innerText = seconds;
    if (seconds <= 0) {
      clearInterval(interval);
      timerEl.parentElement.style.display = 'none';
      resendBtn.style.display = 'inline-block';
    }
  }, 1000);
}

/* ----------------------------------------------------
 * 7. Custom Pure HTML5 Canvas Sales Chart for Admin
 * ---------------------------------------------------- */
function initAdminCharts() {
  const canvas = document.getElementById('salesCanvasChart');
  if (!canvas) return;

  const ctx = canvas.getContext('2d');
  const rawLabels = canvas.dataset.labels ? JSON.parse(canvas.dataset.labels) : [];
  const rawValues = canvas.dataset.values ? JSON.parse(canvas.dataset.values) : [];

  if (rawLabels.length === 0 || rawValues.length === 0) return;

  // Responsive DPI scaling
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  canvas.width = rect.width * dpr;
  canvas.height = rect.height * dpr;
  ctx.scale(dpr, dpr);

  const width = rect.width;
  const height = rect.height;
  const padding = { top: 30, right: 30, bottom: 40, left: 60 };

  const chartWidth = width - padding.left - padding.right;
  const chartHeight = height - padding.top - padding.bottom;

  const maxVal = Math.max(...rawValues, 100) * 1.2;

  // Clear canvas
  ctx.clearRect(0, 0, width, height);

  // Draw Horizontal Grid Lines
  const gridSteps = 4;
  ctx.strokeStyle = '#e2e8f0';
  ctx.lineWidth = 1;
  ctx.fillStyle = '#94a3b8';
  ctx.font = '11px sans-serif';
  ctx.textAlign = 'right';

  for (let i = 0; i <= gridSteps; i++) {
    const yVal = (maxVal / gridSteps) * i;
    const y = padding.top + chartHeight - (i / gridSteps) * chartHeight;

    ctx.beginPath();
    ctx.moveTo(padding.left, y);
    ctx.lineTo(width - padding.right, y);
    ctx.stroke();

    ctx.fillText(`₹${Math.round(yVal).toLocaleString('en-IN')}`, padding.left - 8, y + 4);
  }

  // Calculate coordinates
  const points = rawValues.map((val, idx) => {
    const x = padding.left + (idx / (rawValues.length - 1)) * chartWidth;
    const y = padding.top + chartHeight - (val / maxVal) * chartHeight;
    return { x, y, val, label: rawLabels[idx] };
  });

  // Gradient area fill
  const gradient = ctx.createLinearGradient(0, padding.top, 0, padding.top + chartHeight);
  gradient.addColorStop(0, 'rgba(37, 99, 235, 0.25)');
  gradient.addColorStop(1, 'rgba(37, 99, 235, 0.0)');

  ctx.beginPath();
  ctx.moveTo(points[0].x, padding.top + chartHeight);
  points.forEach(pt => ctx.lineTo(pt.x, pt.y));
  ctx.lineTo(points[points.length - 1].x, padding.top + chartHeight);
  ctx.closePath();
  ctx.fillStyle = gradient;
  ctx.fill();

  // Draw line
  ctx.beginPath();
  ctx.strokeStyle = '#2563eb';
  ctx.lineWidth = 3;
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  points.forEach((pt, idx) => {
    if (idx === 0) ctx.moveTo(pt.x, pt.y);
    else ctx.lineTo(pt.x, pt.y);
  });
  ctx.stroke();

  // Draw points & X labels
  ctx.textAlign = 'center';
  ctx.fillStyle = '#64748b';

  points.forEach(pt => {
    // Circle point
    ctx.beginPath();
    ctx.arc(pt.x, pt.y, 4, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.fill();
    ctx.strokeStyle = '#2563eb';
    ctx.lineWidth = 2;
    ctx.stroke();

    // X Axis Label
    ctx.fillStyle = '#64748b';
    ctx.fillText(pt.label, pt.x, height - 12);
  });
}

// Utility: get CSRF Token from cookie
function getCookie(name) {
  let cookieValue = null;
  if (document.cookie && document.cookie !== '') {
    const cookies = document.cookie.split(';');
    for (let i = 0; i < cookies.length; i++) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === (name + '=')) {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}
