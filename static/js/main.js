/**
 * NEXORA - Main Application Orchestrator (Vanilla JavaScript)
 * Handles modals, alerts, interactive components and global events
 */

(function () {
  'use strict';

  function initModals() {
    // Open modal triggers
    document.querySelectorAll('[data-modal-target]').forEach(trigger => {
      trigger.addEventListener('click', function (e) {
        e.preventDefault();
        const targetId = this.getAttribute('data-modal-target');
        const modal = document.getElementById(targetId);
        if (modal) {
          modal.classList.add('active');
          document.body.style.overflow = 'hidden';
        }
      });
    });

    // Close modal triggers
    document.querySelectorAll('[data-modal-close]').forEach(btn => {
      btn.addEventListener('click', function (e) {
        e.preventDefault();
        const modal = this.closest('.modal-backdrop');
        if (modal) {
          modal.classList.remove('active');
          document.body.style.overflow = '';
        }
      });
    });

    // Backdrop click to close
    document.querySelectorAll('.modal-backdrop').forEach(modal => {
      modal.addEventListener('click', function (e) {
        if (e.target === this) {
          this.classList.remove('active');
          document.body.style.overflow = '';
        }
      });
    });

    // Keyboard ESC to close
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        const activeModal = document.querySelector('.modal-backdrop.active');
        if (activeModal) {
          activeModal.classList.remove('active');
          document.body.style.overflow = '';
        }
      }
    });

    // Star rating interactive selector inside Feedback Modal
    const starContainer = document.getElementById('feedbackStars');
    if (starContainer) {
      const stars = starContainer.querySelectorAll('.star');
      let currentRating = 5;

      stars.forEach(star => {
        star.addEventListener('mouseenter', function () {
          const val = parseInt(this.getAttribute('data-value'), 10);
          stars.forEach(s => {
            const sVal = parseInt(s.getAttribute('data-value'), 10);
            s.classList.toggle('hovered', sVal <= val);
          });
        });

        star.addEventListener('mouseleave', function () {
          stars.forEach(s => s.classList.remove('hovered'));
        });

        star.addEventListener('click', function () {
          currentRating = parseInt(this.getAttribute('data-value'), 10);
          const ratingInput = document.getElementById('feedbackRatingInput');
          if (ratingInput) ratingInput.value = currentRating;
          stars.forEach(s => {
            const sVal = parseInt(s.getAttribute('data-value'), 10);
            s.classList.toggle('selected', sVal <= currentRating);
          });
        });
      });
    }

    // Feedback Form submission
    const feedbackForm = document.getElementById('feedbackForm');
    if (feedbackForm) {
      feedbackForm.addEventListener('submit', function (e) {
        e.preventDefault();
        const modal = document.getElementById('feedbackModal');
        if (modal) {
          modal.classList.remove('active');
          document.body.style.overflow = '';
        }
        if (window.NexoraCart && window.NexoraCart.showToast) {
          window.NexoraCart.showToast('Thank you for your valuable feedback! We appreciate you.', 'success');
        }
        feedbackForm.reset();
      });
    }

    // Contact Form submission
    const contactForm = document.getElementById('contactForm');
    if (contactForm) {
      contactForm.addEventListener('submit', function (e) {
        e.preventDefault();
        const modal = document.getElementById('contactModal');
        if (modal) {
          modal.classList.remove('active');
          document.body.style.overflow = '';
        }
        if (window.NexoraCart && window.NexoraCart.showToast) {
          window.NexoraCart.showToast('Thank you! Our concierge team will reply within 2 hours.', 'success');
        }
        contactForm.reset();
      });
    }

    // Settings Form submission
    const settingsForm = document.getElementById('settingsForm');
    if (settingsForm) {
      // Load saved settings
      const savedCurrency = localStorage.getItem('nexora_currency');
      if (savedCurrency) {
        const sel = settingsForm.querySelector('#settingCurrency');
        if (sel) sel.value = savedCurrency;
      }

      settingsForm.addEventListener('submit', function (e) {
        e.preventDefault();
        const sel = settingsForm.querySelector('#settingCurrency');
        if (sel) {
          localStorage.setItem('nexora_currency', sel.value);
        }
        const modal = document.getElementById('settingsModal');
        if (modal) {
          modal.classList.remove('active');
          document.body.style.overflow = '';
        }
        if (window.NexoraCart && window.NexoraCart.showToast) {
          window.NexoraCart.showToast('Preferences updated successfully!', 'success');
        }
      });
    }
  }

  function initAlertDismiss() {
    const alerts = document.querySelectorAll('.alert-toast');
    alerts.forEach(toast => {
      setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(20px)';
        toast.style.transition = 'all 0.3s ease';
        setTimeout(() => toast.remove(), 300);
      }, 4000);
    });
  }

  function init() {
    initModals();
    initAlertDismiss();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
