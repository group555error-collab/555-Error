// =====================================================
//  RSU LINK — nav.js
//  renderBottomNav(activeKey)
//  renderTopBar(title, showSearch, showNotif)
// =====================================================

function renderBottomNav(activePage) {
  const isInPages = window.location.href.includes('/pages/') || window.location.href.includes('\\pages\\');
  const prefix = isInPages ? '' : 'pages/';
  const homeHref = isInPages ? '../home.html' : 'home.html';
  const items = [
    { key: 'home',     icon: 'home',       label: 'Home',     href: homeHref     },
    { key: 'events',   icon: 'event',      label: 'Events',   href: prefix + 'events.html'   },
    { key: 'messages', icon: 'forum',      label: 'Messages', href: prefix + 'messages.html' },
    { key: 'ai',       icon: 'smart_toy',  label: 'AI',       href: prefix + 'ai.html'       },
    { key: 'profile',  icon: 'person',     label: 'Profile',  href: prefix + 'profile.html'  },
  ];

  const html = `
    <nav class="bottom-nav">
      ${items.map(item => `
        <a href="${item.href}" class="nav-item${activePage === item.key ? ' active' : ''}" style="position:relative;">
          <span class="material-symbols-outlined">${item.icon}</span>
          ${item.label}
        </a>
      `).join('')}
    </nav>`;

  const slot = document.getElementById('bottom-nav-slot');
  if (slot) slot.innerHTML = html;
  else document.body.insertAdjacentHTML('beforeend', html);
}

// ── Top bar ───────────────────────────────────────────────
function renderTopBar(title, showSearch = true, showNotif = true) {
  const isInPages = window.location.href.includes('/pages/') || window.location.href.includes('\\pages\\');
  const searchHref = isInPages ? 'search.html' : 'pages/search.html';
  const html = `
    <div class="top-bar">
      <h1 class="font-head" style="font-size:1.2rem;font-weight:800;letter-spacing:-0.02em;flex:1;">${title}</h1>
      <div style="display:flex;align-items:center;gap:4px;">
        ${showSearch ? `
          <a href="${searchHref}" class="btn-ghost" style="color:var(--on-surface-muted);">
            <span class="material-symbols-outlined">search</span>
          </a>` : ''}
        ${showNotif ? `
          <button class="btn-ghost" onclick="openModal('notif-modal')" style="position:relative;">
            <span class="material-symbols-outlined">notifications</span>
            <div class="notif-dot"></div>
          </button>` : ''}
      </div>
    </div>`;

  document.body.insertAdjacentHTML('afterbegin', html);
}
