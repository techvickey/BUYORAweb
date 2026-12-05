/**
 * NEXORA - Search Module (Vanilla JavaScript)
 * Handles search bar input, focus states, and search submission
 */

(function () {
  'use strict';

  function initSearch() {
    const searchForms = document.querySelectorAll('.header-search-form');

    searchForms.forEach(form => {
      const input = form.querySelector('.header-search-input');
      if (!input) return;

      input.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') {
          if (input.value.trim().length > 0) {
            form.submit();
          } else {
            e.preventDefault();
          }
        }
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initSearch);
  } else {
    initSearch();
  }
})();
