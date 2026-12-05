/**
 * BUYORA / NEXORA - Real-time Live Search & Autocomplete Module
 * Handles live input suggestion dropdown, product preview, brand suggestions,
 * and keyboard navigation for the search bar.
 */

(function () {
  'use strict';

  let debounceTimer = null;
  let activeIndex = -1;

  function initLiveSearch() {
    const searchForms = document.querySelectorAll('#searchForm, .search-form');

    searchForms.forEach(form => {
      const input = form.querySelector('#headerSearchInput, .search-input, input[type="search"]');
      if (!input) return;

      // Ensure form has relative position for dropdown
      form.style.position = 'relative';

      // Check or create dropdown container
      let dropdown = form.querySelector('.search-suggestions-dropdown');
      if (!dropdown) {
        dropdown = document.createElement('div');
        dropdown.className = 'search-suggestions-dropdown';
        dropdown.id = 'searchSuggestionsDropdown';
        form.appendChild(dropdown);
      }

      // Input event: debounced live search
      input.addEventListener('input', function () {
        const query = this.value.trim();
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(() => {
          fetchSuggestions(query, dropdown, form, input);
        }, 160);
      });

      // Focus event: show suggestions or trending
      input.addEventListener('focus', function () {
        const query = this.value.trim();
        fetchSuggestions(query, dropdown, form, input);
      });

      // Keyboard navigation
      input.addEventListener('keydown', function (e) {
        const items = dropdown.querySelectorAll('.suggest-nav-item');
        if (!items || items.length === 0 || dropdown.style.display === 'none') {
          if (e.key === 'Enter' && input.value.trim().length === 0) {
            e.preventDefault();
          }
          return;
        }

        if (e.key === 'ArrowDown') {
          e.preventDefault();
          activeIndex = (activeIndex + 1) % items.length;
          updateActiveItem(items);
        } else if (e.key === 'ArrowUp') {
          e.preventDefault();
          activeIndex = (activeIndex - 1 + items.length) % items.length;
          updateActiveItem(items);
        } else if (e.key === 'Enter') {
          if (activeIndex >= 0 && items[activeIndex]) {
            e.preventDefault();
            items[activeIndex].click();
          }
        } else if (e.key === 'Escape') {
          closeDropdown(dropdown);
        }
      });
    });

    // Close when clicking outside
    document.addEventListener('click', function (e) {
      if (!e.target.closest('.search-form') && !e.target.closest('.search-suggestions-dropdown')) {
        document.querySelectorAll('.search-suggestions-dropdown').forEach(d => {
          closeDropdown(d);
        });
      }
    });
  }

  function updateActiveItem(items) {
    items.forEach((item, idx) => {
      if (idx === activeIndex) {
        item.classList.add('suggest-item-active');
        item.scrollIntoView({ block: 'nearest' });
      } else {
        item.classList.remove('suggest-item-active');
      }
    });
  }

  function closeDropdown(dropdown) {
    if (dropdown) {
      dropdown.style.display = 'none';
      dropdown.innerHTML = '';
      activeIndex = -1;
    }
  }

  function escapeHTML(str) {
    if (!str) return '';
    return str
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function highlightMatch(text, query) {
    if (!query || !text) return escapeHTML(text);
    const escapedText = escapeHTML(text);
    const escapedQuery = escapeHTML(query);
    const regex = new RegExp(`(${escapedQuery.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi');
    return escapedText.replace(regex, '<strong style="color: #2563EB; font-weight: 700;">$1</strong>');
  }

  function fetchSuggestions(query, dropdown, form, input) {
    const url = `/api/search-suggest/?q=${encodeURIComponent(query)}`;

    fetch(url)
      .then(res => {
        if (!res.ok) throw new Error('Network error');
        return res.json();
      })
      .then(data => {
        renderDropdown(data, dropdown, form, input, query);
      })
      .catch(err => {
        console.error('Search suggest error:', err);
      });
  }

  function renderDropdown(data, dropdown, form, input, query) {
    const products = data.products || [];
    const brands = data.brands || [];
    const categories = data.categories || [];
    const totalMatches = data.total_matches || 0;
    const isTrending = data.is_trending || false;

    if (products.length === 0 && brands.length === 0 && categories.length === 0 && !isTrending) {
      dropdown.innerHTML = `
        <div style="padding: 1rem; text-align: center; color: #64748B; font-size: 0.875rem;">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#94A3B8" stroke-width="2" style="margin: 0 auto 0.5rem auto; display: block;">
            <circle cx="11" cy="11" r="8"></circle>
            <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
          </svg>
          No products found for "<strong>${escapeHTML(query)}</strong>"
          <div style="font-size: 0.75rem; color: #94A3B8; margin-top: 0.25rem;">
            Try checking for typos or searching popular brands like boAt, Sony, SoundCore...
          </div>
        </div>
      `;
      dropdown.style.display = 'block';
      activeIndex = -1;
      return;
    }

    let html = '';

    // Trending / Popular Searches section
    if (isTrending) {
      html += `
        <div style="padding: 0.6rem 0.85rem 0.35rem 0.85rem; font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #94A3B8;">
          Popular Brands &amp; Searches
        </div>
        <div style="display: flex; flex-wrap: wrap; gap: 0.4rem; padding: 0.35rem 0.85rem 0.75rem 0.85rem;">
      `;
      brands.forEach(b => {
        html += `
          <button type="button" class="trending-brand-chip" data-search="${escapeHTML(b)}" style="display: inline-flex; align-items: center; gap: 0.3rem; padding: 0.3rem 0.65rem; background: #F1F5F9; border: 1px solid #E2E8F0; border-radius: 9999px; font-size: 0.8125rem; color: #334155; cursor: pointer; transition: all 0.15s ease;">
            <span style="color: #2563EB;">&#9733;</span> ${escapeHTML(b)}
          </button>
        `;
      });
      html += `</div>`;

      if (products.length > 0) {
        html += `
          <div style="border-top: 1px solid #F1F5F9; padding: 0.6rem 0.85rem 0.35rem 0.85rem; font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #94A3B8;">
            Trending Products
          </div>
        `;
      }
    } else {
      // Live matching search header
      html += `
        <div style="display: flex; justify-content: space-between; align-items: center; padding: 0.6rem 0.85rem 0.35rem 0.85rem; font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #94A3B8; border-bottom: 1px solid #F1F5F9;">
          <span>Products matching "${escapeHTML(query)}"</span>
          <span>${totalMatches} found</span>
        </div>
      `;
    }

    // Products List
    if (products.length > 0) {
      html += `<div class="suggest-products-group" style="padding: 0.25rem 0;">`;
      products.forEach(p => {
        const titleHighlighted = highlightMatch(p.name, query);
        const priceFormatted = Number(p.price).toLocaleString('en-IN');
        html += `
          <a href="${p.url}" class="suggest-nav-item suggest-product-row" style="display: flex; align-items: center; gap: 0.75rem; padding: 0.5rem 0.85rem; text-decoration: none; color: #1E293B; transition: background-color 0.15s ease; border-left: 3px solid transparent;">
            <div style="width: 44px; height: 44px; min-width: 44px; border-radius: 6px; overflow: hidden; background: #F8FAFC; border: 1px solid #E2E8F0; display: flex; align-items: center; justify-content: center;">
              <img src="${p.image_url}" alt="${escapeHTML(p.name)}" style="width: 100%; height: 100%; object-fit: contain;">
            </div>
            <div style="flex: 1; min-width: 0;">
              <div style="font-size: 0.84375rem; font-weight: 500; color: #0F172A; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; line-height: 1.3;">
                ${titleHighlighted}
              </div>
              <div style="display: flex; align-items: center; gap: 0.4rem; margin-top: 0.2rem; font-size: 0.75rem; color: #64748B;">
                ${p.brand ? `<span style="background: #F1F5F9; color: #334155; padding: 1px 6px; border-radius: 4px; font-weight: 600;">${escapeHTML(p.brand)}</span>` : ''}
                ${p.category ? `<span>in ${escapeHTML(p.category)}</span>` : ''}
              </div>
            </div>
            <div style="text-align: right; min-width: max-content;">
              <div style="font-size: 0.875rem; font-weight: 700; color: #0F172A;">&#8377;${priceFormatted}</div>
              ${p.discount_percent && p.discount_percent > 0 ? `<span style="font-size: 0.6875rem; color: #DC2626; font-weight: 600;">${p.discount_percent}% OFF</span>` : ''}
            </div>
          </a>
        `;
      });
      html += `</div>`;
    }

    // Matching Brands section
    if (brands.length > 0 && !isTrending) {
      html += `
        <div style="border-top: 1px solid #F1F5F9; padding: 0.5rem 0.85rem 0.35rem 0.85rem; font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #94A3B8;">
          Matching Brands
        </div>
        <div style="display: flex; flex-wrap: wrap; gap: 0.35rem; padding: 0.35rem 0.85rem 0.6rem 0.85rem;">
      `;
      brands.forEach(b => {
        html += `
          <a href="/products/?brand=${encodeURIComponent(b)}" class="suggest-nav-item" style="display: inline-flex; align-items: center; gap: 0.3rem; padding: 0.25rem 0.6rem; background: #EFF6FF; border: 1px solid #BFDBFE; border-radius: 9999px; font-size: 0.8125rem; color: #1D4ED8; font-weight: 600; text-decoration: none;">
            <span>Brand: ${escapeHTML(b)}</span>
          </a>
        `;
      });
      html += `</div>`;
    }

    // Full search button footer
    if (query) {
      html += `
        <div style="border-top: 1px solid #E2E8F0; padding: 0.5rem 0.85rem; background: #F8FAFC; border-radius: 0 0 12px 12px; display: flex; align-items: center; justify-content: space-between;">
          <a href="/products/?q=${encodeURIComponent(query)}" class="suggest-nav-item" style="font-size: 0.8125rem; color: #2563EB; font-weight: 600; text-decoration: none; display: flex; align-items: center; gap: 0.35rem;">
            <span>See all results for "<strong>${escapeHTML(query)}</strong>"</span>
            <span style="font-size: 0.75rem;">&rarr;</span>
          </a>
          <span style="font-size: 0.6875rem; color: #94A3B8; background: #FFFFFF; border: 1px solid #CBD5E1; padding: 1px 5px; border-radius: 4px;">
            Press Enter &#9166;
          </span>
        </div>
      `;
    }

    dropdown.innerHTML = html;
    dropdown.style.display = 'block';
    activeIndex = -1;

    // Attach click events for trending chips
    dropdown.querySelectorAll('.trending-brand-chip').forEach(chip => {
      chip.addEventListener('click', function (e) {
        e.preventDefault();
        e.stopPropagation();
        const brandName = this.getAttribute('data-search');
        if (input) {
          input.value = brandName;
        }
        window.location.href = `/products/?brand=${encodeURIComponent(brandName)}`;
      });
    });
  }

  // Self-initialization
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initLiveSearch);
  } else {
    initLiveSearch();
  }
})();
