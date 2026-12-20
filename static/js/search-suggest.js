/**
 * Search Suggest Autocomplete - LocalShop
 * Provides real-time debounced suggestions, keyboard navigation, and did-you-mean.
 */
document.addEventListener('DOMContentLoaded', function () {
    // Inject dropdown styles dynamically if not already present
    if (!document.getElementById('search-suggest-styles')) {
        const style = document.createElement('style');
        style.id = 'search-suggest-styles';
        style.textContent = `
            .search-input-wrapper {
                position: relative;
                flex: 1;
                display: flex;
                width: 100%;
            }
            
            .search-dropdown {
                position: absolute;
                top: calc(100% + 8px);
                left: 0;
                right: 0;
                background: #ffffff;
                border-radius: 16px;
                box-shadow: 0 15px 35px rgba(0, 0, 0, 0.15), 0 5px 15px rgba(0, 0, 0, 0.08);
                border: 1px solid rgba(226, 232, 240, 0.8);
                z-index: 9999;
                max-height: 420px;
                overflow-y: auto;
                padding: 10px;
                display: none;
                animation: suggestFadeIn 0.2s cubic-bezier(0.16, 1, 0.3, 1);
            }
            
            @keyframes suggestFadeIn {
                from { opacity: 0; transform: translateY(-8px); }
                to { opacity: 1; transform: translateY(0); }
            }
            
            .search-dropdown.active {
                display: block;
            }
            
            .dropdown-did-you-mean {
                background: #f0fdf4;
                color: #166534;
                padding: 10px 14px;
                border-radius: 10px;
                font-size: 13px;
                margin-bottom: 8px;
                cursor: pointer;
                border: 1px solid #bbf7d0;
                transition: background 0.2s;
            }
            .dropdown-did-you-mean:hover, .dropdown-did-you-mean.selected {
                background: #dcfce7;
            }
            
            .dropdown-section {
                margin-bottom: 8px;
            }
            .dropdown-section:last-child {
                margin-bottom: 0;
            }
            
            .dropdown-section-title {
                font-size: 11px;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.8px;
                color: #94a3b8;
                padding: 6px 12px 4px;
            }
            
            .dropdown-item {
                display: flex;
                align-items: center;
                gap: 12px;
                padding: 10px 12px;
                border-radius: 10px;
                cursor: pointer;
                transition: all 0.2s ease;
                text-decoration: none;
                color: #1e293b;
            }
            
            .dropdown-item:hover, .dropdown-item.selected {
                background: #f1f5f9;
                color: #2563eb;
            }
            
            .suggestion-image {
                width: 44px;
                height: 44px;
                border-radius: 8px;
                object-fit: cover;
                background: #e2e8f0;
                flex-shrink: 0;
            }
            
            .suggestion-image-fallback {
                width: 44px;
                height: 44px;
                border-radius: 8px;
                background: #e0e7ff;
                color: #2563eb;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 20px;
                flex-shrink: 0;
            }
            
            .suggestion-icon {
                width: 36px;
                height: 36px;
                border-radius: 50%;
                background: #f1f5f9;
                color: #2563eb;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 18px;
                flex-shrink: 0;
            }
            
            .suggestion-info {
                flex: 1;
                min-width: 0;
            }
            
            .suggestion-name {
                font-weight: 600;
                font-size: 14px;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
            }
            
            .suggestion-meta {
                font-size: 12px;
                color: #64748b;
                margin-top: 2px;
            }
            
            .dropdown-footer {
                padding: 10px 12px;
                border-top: 1px solid #f1f5f9;
                margin-top: 6px;
                font-size: 13px;
                font-weight: 600;
                color: #2563eb;
                cursor: pointer;
                border-radius: 8px;
                display: flex;
                align-items: center;
                gap: 8px;
                transition: background 0.2s;
            }
            .dropdown-footer:hover, .dropdown-footer.selected {
                background: #eff6ff;
            }

            @media (max-width: 768px) {
                .search-dropdown {
                    position: fixed;
                    top: 65px;
                    left: 10px;
                    right: 10px;
                    width: calc(100% - 20px);
                    max-height: 70vh;
                    z-index: 10000;
                }
            }
        `;
        document.head.appendChild(style);
    }

    // Attach autocomplete to all search inputs with name="q"
    const searchInputs = document.querySelectorAll('input[name="q"]');

    searchInputs.forEach(input => {
        setupSearchInput(input);
    });

    function setupSearchInput(input) {
        // Ensure input has parent wrapper for positioning
        let wrapper = input.closest('.search-input-wrapper');
        if (!wrapper) {
            wrapper = document.createElement('div');
            wrapper.className = 'search-input-wrapper';
            input.parentNode.insertBefore(wrapper, input);
            wrapper.appendChild(input);
        }

        // Create dropdown container
        let dropdown = wrapper.querySelector('.search-dropdown');
        if (!dropdown) {
            dropdown = document.createElement('div');
            dropdown.className = 'search-dropdown';
            wrapper.appendChild(dropdown);
        }

        let debounceTimer = null;
        let selectedIndex = -1;

        // Input event handler
        input.addEventListener('input', function () {
            const query = input.value.trim();
            clearTimeout(debounceTimer);

            debounceTimer = setTimeout(() => {
                fetchSuggestions(query, dropdown, input);
            }, 200);
        });

        // Focus event handler
        input.addEventListener('focus', function () {
            const query = input.value.trim();
            fetchSuggestions(query, dropdown, input);
        });

        // Keyboard navigation
        input.addEventListener('keydown', function (e) {
            if (!dropdown.classList.contains('active')) return;

            const items = dropdown.querySelectorAll('.dropdown-item, .dropdown-did-you-mean, .dropdown-footer');
            if (!items.length) return;

            if (e.key === 'ArrowDown') {
                e.preventDefault();
                selectedIndex = (selectedIndex + 1) % items.length;
                updateSelection(items);
            } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                selectedIndex = (selectedIndex - 1 + items.length) % items.length;
                updateSelection(items);
            } else if (e.key === 'Enter') {
                if (selectedIndex >= 0 && selectedIndex < items.length) {
                    e.preventDefault();
                    const selectedElem = items[selectedIndex];
                    const url = selectedElem.getAttribute('data-url');
                    const didQuery = selectedElem.getAttribute('data-query');

                    if (url) {
                        window.location.href = url;
                    } else if (didQuery) {
                        input.value = didQuery;
                        fetchSuggestions(didQuery, dropdown, input);
                    }
                }
            } else if (e.key === 'Escape') {
                dropdown.classList.remove('active');
                selectedIndex = -1;
            }
        });

        function updateSelection(items) {
            items.forEach((item, idx) => {
                if (idx === selectedIndex) {
                    item.classList.add('selected');
                    item.scrollIntoView({ block: 'nearest' });
                } else {
                    item.classList.remove('selected');
                }
            });
        }
    }

    function fetchSuggestions(query, dropdown, input) {
        fetch(`/api/search/suggest?q=${encodeURIComponent(query)}`)
            .then(res => res.json())
            .then(data => {
                renderDropdown(data, query, dropdown, input);
            })
            .catch(err => {
                console.error('Suggest API error:', err);
                dropdown.classList.remove('active');
            });
    }

    function renderDropdown(data, query, dropdown, input) {
        const suggestions = data.suggestions || [];
        const didYouMean = data.did_you_mean;

        if (!suggestions.length && !didYouMean) {
            dropdown.classList.remove('active');
            dropdown.innerHTML = '';
            return;
        }

        let html = '';

        // Did you mean
        if (didYouMean) {
            html += `
                <div class="dropdown-did-you-mean" data-query="${escapeHtml(didYouMean)}">
                    <i class="bi bi-magic me-1"></i> Did you mean: <strong>${escapeHtml(didYouMean)}</strong>?
                </div>
            `;
        }

        // Group suggestions by type
        const products = suggestions.filter(s => s.type === 'product');
        const brands = suggestions.filter(s => s.type === 'brand');
        const categories = suggestions.filter(s => s.type === 'category');
        const trending = suggestions.filter(s => s.type === 'trending');

        if (trending.length) {
            html += `<div class="dropdown-section"><div class="dropdown-section-title">Popular Searches</div>`;
            trending.forEach(item => {
                html += `
                    <div class="dropdown-item" data-url="${item.url}">
                        <div class="suggestion-icon"><i class="bi bi-graph-up-arrow"></i></div>
                        <div class="suggestion-info">
                            <div class="suggestion-name">${escapeHtml(item.name)}</div>
                        </div>
                    </div>
                `;
            });
            html += `</div>`;
        }

        if (products.length) {
            html += `<div class="dropdown-section"><div class="dropdown-section-title">Products</div>`;
            products.forEach(item => {
                const imgHtml = item.image 
                    ? `<img src="/static/uploads/products/${item.image}" class="suggestion-image" alt="">`
                    : `<div class="suggestion-image-fallback"><i class="bi bi-box-seam"></i></div>`;

                html += `
                    <div class="dropdown-item" data-url="${item.url}">
                        ${imgHtml}
                        <div class="suggestion-info">
                            <div class="suggestion-name">${escapeHtml(item.name)}</div>
                            <div class="suggestion-meta">${item.shop_count} shop${item.shop_count > 1 ? 's' : ''} • From ₹${item.min_price.toLocaleString('en-IN')}</div>
                        </div>
                    </div>
                `;
            });
            html += `</div>`;
        }

        if (brands.length) {
            html += `<div class="dropdown-section"><div class="dropdown-section-title">Brands</div>`;
            brands.forEach(item => {
                html += `
                    <div class="dropdown-item" data-url="${item.url}">
                        <div class="suggestion-icon"><i class="bi bi-tag"></i></div>
                        <div class="suggestion-info">
                            <div class="suggestion-name">${escapeHtml(item.name)}</div>
                            <div class="suggestion-meta">${item.product_count} products</div>
                        </div>
                    </div>
                `;
            });
            html += `</div>`;
        }

        if (categories.length) {
            html += `<div class="dropdown-section"><div class="dropdown-section-title">Categories</div>`;
            categories.forEach(item => {
                html += `
                    <div class="dropdown-item" data-url="${item.url}">
                        <div class="suggestion-icon"><i class="bi bi-grid"></i></div>
                        <div class="suggestion-info">
                            <div class="suggestion-name">${escapeHtml(item.name)}</div>
                            <div class="suggestion-meta">${item.product_count} products</div>
                        </div>
                    </div>
                `;
            });
            html += `</div>`;
        }

        if (query) {
            html += `
                <div class="dropdown-footer" data-url="/search?q=${encodeURIComponent(query)}">
                    <i class="bi bi-search"></i> Search "${escapeHtml(query)}" in all products &rarr;
                </div>
            `;
        }

        dropdown.innerHTML = html;
        dropdown.classList.add('active');

        // Click handlers on dropdown items
        dropdown.querySelectorAll('.dropdown-item, .dropdown-footer').forEach(item => {
            item.addEventListener('click', function () {
                const url = this.getAttribute('data-url');
                if (url) window.location.href = url;
            });
        });

        const dym = dropdown.querySelector('.dropdown-did-you-mean');
        if (dym) {
            dym.addEventListener('click', function () {
                const q = this.getAttribute('data-query');
                input.value = q;
                window.location.href = `/search?q=${encodeURIComponent(q)}`;
            });
        }
    }

    // Close dropdowns on outside click
    document.addEventListener('click', function (e) {
        if (!e.target.closest('.search-input-wrapper')) {
            document.querySelectorAll('.search-dropdown').forEach(d => d.classList.remove('active'));
        }
    });

    function escapeHtml(str) {
        if (!str) return '';
        return str.replace(/&/g, '&amp;')
                  .replace(/</g, '&lt;')
                  .replace(/>/g, '&gt;')
                  .replace(/"/g, '&quot;')
                  .replace(/'/g, '&#039;');
    }
});
