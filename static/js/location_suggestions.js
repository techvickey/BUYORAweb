/**
 * NEXORA Haute Location Auto-Suggestions (AI-Powered)
 * Features Google Gemini AI suggestions for Indian Cities and States
 * Triggers upon typing 2 or more characters.
 * Selecting a City automatically infers and populates the matching State/Province.
 */
(function() {
  'use strict';

  // Fallback local curated dataset for 0ms instant display
  const INDIAN_STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh",
    "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka",
    "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram",
    "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
    "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
    "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry"
  ];

  const INDIAN_CITIES = [
    // Tamil Nadu
    { city: "Chennai", state: "Tamil Nadu", note: "Capital of Tamil Nadu" },
    { city: "Coimbatore", state: "Tamil Nadu", note: "Kovai" },
    { city: "Madurai", state: "Tamil Nadu", note: "Temple City" },
    { city: "Tiruchirappalli", state: "Tamil Nadu", note: "Trichy" },
    { city: "Salem", state: "Tamil Nadu" },
    { city: "Tirunelveli", state: "Tamil Nadu", note: "Nellai" },
    { city: "Tiruppur", state: "Tamil Nadu" },
    { city: "Erode", state: "Tamil Nadu" },
    { city: "Vellore", state: "Tamil Nadu" },
    { city: "Thoothukudi", state: "Tamil Nadu", note: "Tuticorin" },
    { city: "Dindigul", state: "Tamil Nadu" },
    { city: "Thanjavur", state: "Tamil Nadu", note: "Tanjore" },
    { city: "Udhagamandalam", state: "Tamil Nadu", note: "Ooty" },
    { city: "Hosur", state: "Tamil Nadu" },
    { city: "Nagercoil", state: "Tamil Nadu" },
    { city: "Kanchipuram", state: "Tamil Nadu" },
    { city: "Karaikkudi", state: "Tamil Nadu", note: "Chettinad" },
    { city: "Neyveli", state: "Tamil Nadu" },
    { city: "Cuddalore", state: "Tamil Nadu" },
    { city: "Kumbakonam", state: "Tamil Nadu" },
    { city: "Tiruvannamalai", state: "Tamil Nadu" },
    { city: "Pollachi", state: "Tamil Nadu" },
    { city: "Rajapalayam", state: "Tamil Nadu" },
    { city: "Pudukkottai", state: "Tamil Nadu" },
    { city: "Namakkal", state: "Tamil Nadu" },
    { city: "Karur", state: "Tamil Nadu" },

    // Karnataka
    { city: "Bengaluru", state: "Karnataka", note: "Bangalore" },
    { city: "Mysuru", state: "Karnataka", note: "Mysore" },
    { city: "Hubballi-Dharwad", state: "Karnataka", note: "Hubli" },
    { city: "Mangaluru", state: "Karnataka", note: "Mangalore" },
    { city: "Belagavi", state: "Karnataka", note: "Belgaum" },
    { city: "Kalaburagi", state: "Karnataka" },
    { city: "Davanagere", state: "Karnataka" },
    { city: "Ballari", state: "Karnataka", note: "Bellary" },
    { city: "Shivamogga", state: "Karnataka", note: "Shimoga" },
    { city: "Udupi", state: "Karnataka" },

    // Maharashtra
    { city: "Mumbai", state: "Maharashtra", note: "Bombay" },
    { city: "Pune", state: "Maharashtra", note: "Poona" },
    { city: "Nagpur", state: "Maharashtra" },
    { city: "Thane", state: "Maharashtra" },
    { city: "Nashik", state: "Maharashtra" },
    { city: "Kalyan-Dombivli", state: "Maharashtra" },
    { city: "Chhatrapati Sambhajinagar", state: "Maharashtra", note: "Aurangabad" },
    { city: "Navi Mumbai", state: "Maharashtra" },
    { city: "Solapur", state: "Maharashtra" },
    { city: "Kolhapur", state: "Maharashtra" },

    // Kerala
    { city: "Thiruvananthapuram", state: "Kerala", note: "Trivandrum" },
    { city: "Kochi", state: "Kerala", note: "Cochin / Ernakulam" },
    { city: "Kozhikode", state: "Kerala", note: "Calicut" },
    { city: "Kollam", state: "Kerala", note: "Quilon" },
    { city: "Thrissur", state: "Kerala", note: "Trichur" },
    { city: "Kannur", state: "Kerala" },
    { city: "Alappuzha", state: "Kerala", note: "Alleppey" },
    { city: "Kottayam", state: "Kerala" },
    { city: "Palakkad", state: "Kerala" },

    // Delhi & NCR
    { city: "Delhi", state: "Delhi" },
    { city: "New Delhi", state: "Delhi" },
    { city: "Noida", state: "Uttar Pradesh" },
    { city: "Greater Noida", state: "Uttar Pradesh" },
    { city: "Gurugram", state: "Haryana", note: "Gurgaon" },
    { city: "Faridabad", state: "Haryana" },
    { city: "Ghaziabad", state: "Uttar Pradesh" },

    // Telangana & Andhra Pradesh
    { city: "Hyderabad", state: "Telangana" },
    { city: "Warangal", state: "Telangana" },
    { city: "Nizamabad", state: "Telangana" },
    { city: "Visakhapatnam", state: "Andhra Pradesh", note: "Vizag" },
    { city: "Vijayawada", state: "Andhra Pradesh" },
    { city: "Guntur", state: "Andhra Pradesh" },
    { city: "Nellore", state: "Andhra Pradesh" },
    { city: "Kurnool", state: "Andhra Pradesh" },
    { city: "Tirupati", state: "Andhra Pradesh" },

    // Gujarat
    { city: "Ahmedabad", state: "Gujarat" },
    { city: "Surat", state: "Gujarat" },
    { city: "Vadodara", state: "Gujarat", note: "Baroda" },
    { city: "Rajkot", state: "Gujarat" },
    { city: "Gandhinagar", state: "Gujarat" },

    // Rajasthan
    { city: "Jaipur", state: "Rajasthan", note: "Pink City" },
    { city: "Jodhpur", state: "Rajasthan" },
    { city: "Kota", state: "Rajasthan" },
    { city: "Udaipur", state: "Rajasthan" },
    { city: "Bikaner", state: "Rajasthan" },

    // Uttar Pradesh
    { city: "Lucknow", state: "Uttar Pradesh" },
    { city: "Kanpur", state: "Uttar Pradesh" },
    { city: "Agra", state: "Uttar Pradesh" },
    { city: "Varanasi", state: "Uttar Pradesh", note: "Banaras / Kashi" },
    { city: "Prayagraj", state: "Uttar Pradesh", note: "Allahabad" },
    { city: "Meerut", state: "Uttar Pradesh" },

    // West Bengal & Others
    { city: "Kolkata", state: "West Bengal", note: "Calcutta" },
    { city: "Howrah", state: "West Bengal" },
    { city: "Chandigarh", state: "Chandigarh" },
    { city: "Ludhiana", state: "Punjab" },
    { city: "Amritsar", state: "Punjab" },
    { city: "Indore", state: "Madhya Pradesh" },
    { city: "Bhopal", state: "Madhya Pradesh" },
    { city: "Patna", state: "Bihar" },
    { city: "Ranchi", state: "Jharkhand" },
    { city: "Bhubaneswar", state: "Odisha" },
    { city: "Raipur", state: "Chhattisgarh" },
    { city: "Guwahati", state: "Assam" },
    { city: "Dehradun", state: "Uttarakhand" },
    { city: "Shimla", state: "Himachal Pradesh" },
    { city: "Srinagar", state: "Jammu and Kashmir" },
    { city: "Panaji", state: "Goa" },
    { city: "Puducherry", state: "Puducherry", note: "Pondicherry" }
  ];

  function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/&/g, '&amp;')
              .replace(/</g, '&lt;')
              .replace(/>/g, '&gt;')
              .replace(/"/g, '&quot;')
              .replace(/'/g, '&#039;');
  }

  function highlightMatch(text, query) {
    if (!query || !text) return escapeHtml(text || '');
    const escapedText = escapeHtml(text);
    const regex = new RegExp(`(${query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi');
    return escapedText.replace(regex, '<span class="autocomplete-match-highlight">$1</span>');
  }

  // Client-side instant matcher (0ms)
  function getLocalMatches(query, type) {
    const qLower = query.toLowerCase().trim();
    if (qLower.length < 2) return [];

    if (type === 'city') {
      const starts = [];
      const contains = [];

      INDIAN_CITIES.forEach(item => {
        const cLow = item.city.toLowerCase();
        const noteLow = (item.note || '').toLowerCase();
        if (cLow.startsWith(qLower) || noteLow.startsWith(qLower)) {
          starts.push({ city: item.city, state: item.state, note: item.note || '', isAi: false });
        } else if (cLow.includes(qLower) || noteLow.includes(qLower) || item.state.toLowerCase().includes(qLower)) {
          contains.push({ city: item.city, state: item.state, note: item.note || '', isAi: false });
        }
      });
      return [...starts, ...contains].slice(0, 6);
    } else {
      const starts = [];
      const contains = [];
      INDIAN_STATES.forEach(st => {
        const sLow = st.toLowerCase();
        if (sLow.startsWith(qLower)) {
          starts.push({ state: st, city: '', isAi: false });
        } else if (sLow.includes(qLower)) {
          contains.push({ state: st, city: '', isAi: false });
        }
      });
      return [...starts, ...contains].slice(0, 6);
    }
  }

  function setupAutocomplete(inputEl, options) {
    if (!inputEl || inputEl.dataset.autocompleteAttached) return;
    inputEl.dataset.autocompleteAttached = "true";

    let wrapper = inputEl.closest('.autocomplete-wrapper');
    if (!wrapper) {
      wrapper = document.createElement('div');
      wrapper.className = 'autocomplete-wrapper';
      inputEl.parentNode.insertBefore(wrapper, inputEl);
      wrapper.appendChild(inputEl);
    }

    const dropdown = document.createElement('div');
    dropdown.className = 'autocomplete-dropdown';
    dropdown.setAttribute('role', 'listbox');
    wrapper.appendChild(dropdown);

    let activeIndex = -1;
    let currentMatches = [];
    let debounceTimer = null;
    let activeFetchController = null;

    function closeDropdown() {
      dropdown.classList.remove('show');
      dropdown.innerHTML = '';
      activeIndex = -1;
      currentMatches = [];
    }

    function renderMatches(matches, query, isAiLoaded) {
      dropdown.innerHTML = '';
      currentMatches = matches;
      activeIndex = -1;

      if (!matches || matches.length === 0) {
        closeDropdown();
        return;
      }

      // Ultra-neat Header row
      const headerRow = document.createElement('div');
      headerRow.className = 'ac-header-bar';
      headerRow.innerHTML = `
        <div class="ac-header-left">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor">
            <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon>
          </svg>
          <span>Suggested Locations</span>
        </div>
        <span class="ac-header-hint">${options.type === 'city' ? 'Selects City &amp; Auto-fills State' : 'Select State'}</span>
      `;
      dropdown.appendChild(headerRow);

      matches.forEach((item, index) => {
        const itemEl = document.createElement('div');
        itemEl.className = 'autocomplete-item';
        itemEl.setAttribute('role', 'option');
        itemEl.setAttribute('tabindex', '-1');

        if (options.type === 'city') {
          const noteHtml = item.note ? `<span class="ac-alias">(${escapeHtml(item.note)})</span>` : '';
          const aiTagHtml = item.isAi ? `<span class="ac-ai-pill">AI Suggested</span>` : '';
          itemEl.innerHTML = `
            <div class="ac-item-left">
              <div class="ac-pin-icon" aria-hidden="true">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path>
                  <circle cx="12" cy="10" r="3"></circle>
                </svg>
              </div>
              <div class="ac-text-col">
                <div class="ac-item-title">
                  ${highlightMatch(item.city, query)} ${noteHtml}
                </div>
                <div class="ac-item-subtitle">
                  ${escapeHtml(item.state)} &bull; India
                </div>
              </div>
            </div>
            <div class="ac-item-right">
              ${aiTagHtml}
              <svg class="ac-select-arrow" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="9 18 15 12 9 6"></polyline>
              </svg>
            </div>
          `;
        } else {
          itemEl.innerHTML = `
            <div class="ac-item-left">
              <div class="ac-pin-icon" aria-hidden="true">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <polygon points="1 6 1 22 8 18 16 22 23 18 23 2 16 6 8 2 1 6"></polygon>
                </svg>
              </div>
              <div class="ac-text-col">
                <div class="ac-item-title">
                  ${highlightMatch(item.state || item, query)}
                </div>
                <div class="ac-item-subtitle">
                  State / Union Territory &bull; India
                </div>
              </div>
            </div>
            <div class="ac-item-right">
              <svg class="ac-select-arrow" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="9 18 15 12 9 6"></polyline>
              </svg>
            </div>
          `;
        }

        itemEl.addEventListener('mousedown', function(e) {
          e.preventDefault();
          selectItem(item);
        });

        dropdown.appendChild(itemEl);
      });

      // Ultra-neat Footer row
      const footerRow = document.createElement('div');
      footerRow.className = 'ac-footer-bar';
      footerRow.innerHTML = `
        <span>Use &uarr; &darr; to navigate &bull; Enter to select</span>
        <span>Esc to close</span>
      `;
      dropdown.appendChild(footerRow);

      dropdown.classList.add('show');
    }

    function selectItem(item) {
      const form = inputEl.closest('form') || document;

      if (options.type === 'city') {
        const cityName = item.city || '';
        inputEl.value = cityName;

        // Auto-fill state in the same form
        const stateInput = form.querySelector('[name="state"], #id_state');
        if (stateInput && item.state) {
          stateInput.value = item.state;
          stateInput.classList.remove('auto-filled-success');
          void stateInput.offsetWidth;
          stateInput.classList.add('auto-filled-success');
          setTimeout(() => stateInput.classList.remove('auto-filled-success'), 1400);

          stateInput.dispatchEvent(new Event('input', { bubbles: true }));
          stateInput.dispatchEvent(new Event('change', { bubbles: true }));
          
          const stateErr = form.querySelector('#error_state, .field-error-state');
          if (stateErr) {
            stateErr.style.display = 'none';
            stateErr.textContent = '';
          }
          stateInput.style.borderColor = '';

          // Display sleek auto-fill notification
          const noticeEl = form.querySelector('#notice_state, .auto-fill-notice');
          if (noticeEl) {
            noticeEl.innerHTML = `
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="20 6 9 17 4 12"></polyline>
              </svg>
              <span>Auto-filled state: <strong>${escapeHtml(item.state)}</strong></span>
            `;
            noticeEl.style.display = 'flex';
            if (noticeEl._hideTimer) clearTimeout(noticeEl._hideTimer);
            noticeEl._hideTimer = setTimeout(() => {
              noticeEl.style.display = 'none';
            }, 3500);
          }
        }

        const cityErr = form.querySelector('#error_city, .field-error-city');
        if (cityErr) {
          cityErr.style.display = 'none';
          cityErr.textContent = '';
        }
        inputEl.style.borderColor = '';

      } else {
        const stateName = item.state || item;
        inputEl.value = stateName;
        const stateErr = form.querySelector('#error_state, .field-error-state');
        if (stateErr) {
          stateErr.style.display = 'none';
          stateErr.textContent = '';
        }
        inputEl.style.borderColor = '';
      }

      inputEl.dispatchEvent(new Event('input', { bubbles: true }));
      inputEl.dispatchEvent(new Event('change', { bubbles: true }));
      closeDropdown();
    }

    function updateActiveItem() {
      const items = dropdown.querySelectorAll('.autocomplete-item');
      items.forEach((el, idx) => {
        if (idx === activeIndex) {
          el.classList.add('active');
          el.scrollIntoView({ block: 'nearest' });
        } else {
          el.classList.remove('active');
        }
      });
    }

    // Input listener: Immediate 0ms local match + Debounced AI query
    inputEl.addEventListener('input', function() {
      const query = (inputEl.value || '').trim();

      if (query.length < 2) {
        closeDropdown();
        if (activeFetchController) {
          activeFetchController.abort();
          activeFetchController = null;
        }
        return;
      }

      // Step 1: Render instant local matches immediately (0ms latency)
      const localMatches = getLocalMatches(query, options.type);
      renderMatches(localMatches, query, false);

      // Step 2: Query AI endpoint to enrich suggestions (phonetic, colloquial, typos)
      if (debounceTimer) clearTimeout(debounceTimer);
      if (activeFetchController) activeFetchController.abort();

      debounceTimer = setTimeout(() => {
        activeFetchController = new AbortController();
        const url = `/api/ai-location-suggest/?q=${encodeURIComponent(query)}&field=${encodeURIComponent(options.type)}`;

        fetch(url, { signal: activeFetchController.signal })
          .then(res => res.json())
          .then(data => {
            if (data && data.success && Array.isArray(data.suggestions) && data.suggestions.length > 0) {
              const currentVal = (inputEl.value || '').trim();
              if (currentVal.length >= 2) {
                const aiItems = data.suggestions.map(s => ({
                  city: s.city || '',
                  state: s.state || '',
                  note: s.note || '',
                  isAi: true
                }));

                // Merge unique items prioritizing AI matches
                const merged = [];
                const seenKeys = new Set();

                aiItems.forEach(item => {
                  const key = `${(item.city || '').toLowerCase()}::${(item.state || '').toLowerCase()}`;
                  if (!seenKeys.has(key)) {
                    seenKeys.add(key);
                    merged.push(item);
                  }
                });

                localMatches.forEach(item => {
                  const key = `${(item.city || '').toLowerCase()}::${(item.state || '').toLowerCase()}`;
                  if (!seenKeys.has(key)) {
                    seenKeys.add(key);
                    merged.push(item);
                  }
                });

                renderMatches(merged.slice(0, 7), query, true);
              }
            }
          })
          .catch(err => {
            // Ignore abort errors
            if (err.name !== 'AbortError') {
              console.warn('[NEXORA Location Auto-Suggest]', err);
            }
          });
      }, 140);
    });

    // Keyboard navigation
    inputEl.addEventListener('keydown', function(e) {
      if (!dropdown.classList.contains('show')) return;
      const items = dropdown.querySelectorAll('.autocomplete-item');
      if (items.length === 0) return;

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        activeIndex = (activeIndex + 1) % items.length;
        updateActiveItem();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        activeIndex = (activeIndex - 1 + items.length) % items.length;
        updateActiveItem();
      } else if (e.key === 'Enter') {
        if (activeIndex >= 0 && activeIndex < currentMatches.length) {
          e.preventDefault();
          selectItem(currentMatches[activeIndex]);
        }
      } else if (e.key === 'Escape') {
        closeDropdown();
      }
    });

    // Click outside to dismiss
    document.addEventListener('click', function(e) {
      if (!wrapper.contains(e.target)) {
        closeDropdown();
      }
    });
  }

  function initLocationAutocomplete() {
    const cityInputs = document.querySelectorAll('input[name="city"], #id_city, .input-city');
    cityInputs.forEach(input => {
      setupAutocomplete(input, { type: 'city' });
    });

    const stateInputs = document.querySelectorAll('input[name="state"], #id_state, .input-state');
    stateInputs.forEach(input => {
      setupAutocomplete(input, { type: 'state' });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initLocationAutocomplete);
  } else {
    initLocationAutocomplete();
  }

  window.NexoraLocation = {
    init: initLocationAutocomplete,
    states: INDIAN_STATES,
    cities: INDIAN_CITIES
  };

})();
