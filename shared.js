// =====================================================
//  RSU LINK — shared.js  v2
//  Auth  : token stored in sessionStorage (no Firebase)
//  Events: localStorage cache + async API sync
// =====================================================

// ── Toast ──────────────────────────────────────────────
window.showToast = function (msg, type = 'info') {
  const t = document.getElementById('toast');
  if (!t) return;
  t.textContent = msg;
  t.className   = 'toast show ' + type;
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.classList.remove('show'), 3000);
};

// ── Modal helpers ──────────────────────────────────────
window.openModal = function (id) {
  const el = document.getElementById(id);
  if (el) el.classList.add('active');
};
window.closeModal = function (id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove('active');
};
document.addEventListener('click', function (e) {
  if (e.target.classList.contains('modal-overlay')) {
    e.target.classList.remove('active');
  }
});

// ── Auth ───────────────────────────────────────────────
window.Auth = {

  /** Return the cached session user (or null) */
  get() {
    try {
      const raw = sessionStorage.getItem('rsu_user');
      return raw ? JSON.parse(raw) : null;
    } catch { return null; }
  },

  /** Return the stored Bearer token (or null) */
  getToken() {
    return sessionStorage.getItem('rsu_token') || null;
  },

  /** Redirect to login if not authenticated */
  requireAuth() {
    const user = this.get();
    if (!user || !user.uid) {
      this.clear();
      window.location.href = '/login.html';
      return null;
    }
    return user;
  },

  /** Redirect to login if not admin */
  requireAdmin() {
    const user = this.get();
    if (!user || user.role !== 'admin') {
      this.clear();
      window.location.href = '/login.html';
      return null;
    }
    return user;
  },

  /**
   * Save user object and optional token to sessionStorage.
   * @param {object} user
   * @param {string} [token]
   */
  save(user, token) {
    sessionStorage.setItem('rsu_user', JSON.stringify(user));
    if (token) sessionStorage.setItem('rsu_token', token);
  },

  clear() {
    sessionStorage.removeItem('rsu_user');
    sessionStorage.removeItem('rsu_token');
  },

  isAdmin(u)       { return u && u.role === 'admin'; },
  isValidEmail(em) {
    return typeof em === 'string' &&
           (em.endsWith('@rsu.ac.th') || em.endsWith('@rsu.admin'));
  },

  /** Sign out — invalidates server session then clears local storage */
  async logout() {
    const token = this.getToken();
    this.clear();
    if (token && window.RSUAuth) {
      await window.RSUAuth.logout(token);
    }
    window.location.href = '/login.html';
  }
};

// ── Date / Time helpers ────────────────────────────────
window.formatDate = function (dateStr) {
  if (!dateStr) return '';
  try {
    return new Date(dateStr).toLocaleDateString('en-US',
      { month: 'short', day: 'numeric', year: 'numeric' });
  } catch { return dateStr; }
};

window.formatTime = function (timeStr) {
  if (!timeStr) return '';
  try {
    const [h, m] = timeStr.split(':');
    const hr = parseInt(h, 10);
    return `${hr % 12 || 12}:${m} ${hr < 12 ? 'AM' : 'PM'}`;
  } catch { return timeStr; }
};

// ── EventStore ─────────────────────────────────────────
//  • Reads/writes localStorage synchronously (existing pages work unchanged)
//  • Silently syncs with the API in the background
//  • On page load the store auto-fetches from API so local cache is fresh
// ──────────────────────────────────────────────────────
const _DEFAULT_EVENTS = [
  {
    id: 'default-1',
    title: 'RSU Link Launch Day',
    category: 'Social',
    date: '2026-04-20',
    time: '14:00',
    location: 'Main Auditorium, RSU',
    description: 'The first official event on RSU Link! Celebrate the launch, meet fellow students, and explore what\'s coming next.',
    emoji: '🎉',
    poster: null,
    attending: 0,
    interested: 0,
    capacity: 300,
    organizer: 'RSU Student Union',
    tags: ['social', 'launch', 'networking'],
    price: 'Free'
  }
];

window.EventStore = {
  _key: 'rsu_events',

  _apiBase() {
    return (window.API_BASE || 'http://127.0.0.1:5000') + '/api/events';
  },

  _token() {
    return window.Auth ? window.Auth.getToken() : null;
  },

  _authHeader() {
    const t = this._token();
    return t ? { 'Authorization': 'Bearer ' + t } : {};
  },

  // Fetch events from API and refresh localStorage cache
  async sync() {
    try {
      const res = await fetch(this._apiBase());
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data.events) && data.events.length > 0) {
        localStorage.setItem(this._key, JSON.stringify(data.events));
        this._dispatchUpdate();
      }
    } catch (_) {
      // API unreachable — seed defaults if cache is empty
      if (!localStorage.getItem(this._key)) {
        localStorage.setItem(this._key, JSON.stringify(_DEFAULT_EVENTS));
      }
    }
  },

  // ── Sync reads (from localStorage cache) ──────────────
  getAll() {
    const stored = localStorage.getItem(this._key);
    if (stored) {
      try { return JSON.parse(stored); } catch {}
    }
    return _DEFAULT_EVENTS.slice();
  },

  get(id) {
    return this.getAll().find(e => String(e.id) === String(id)) || null;
  },

  _dispatchUpdate() {
    window.dispatchEvent(new CustomEvent('rsu:eventstore-updated',
      { detail: { events: this.getAll() } }));
  },

  // ── Write operations — sync localStorage, async API ───
  add(event) {
    const events  = this.getAll();
    event.id      = event.id || String(Date.now());
    events.unshift(event);
    localStorage.setItem(this._key, JSON.stringify(events));
    this._dispatchUpdate();

    // Background POST to API
    fetch(this._apiBase(), {
      method:  'POST',
      headers: { 'Content-Type': 'application/json', ...this._authHeader() },
      body:    JSON.stringify(event)
    })
    .then(r => r.json())
    .then(data => {
      if (data.event) {
        // Replace temp id with server-assigned id
        const cur = this.getAll();
        const idx = cur.findIndex(e => String(e.id) === String(event.id));
        if (idx >= 0) {
          cur[idx] = data.event;
          localStorage.setItem(this._key, JSON.stringify(cur));
        }
      }
    })
    .catch(() => {});

    return event;
  },

  update(id, changes) {
    const events = this.getAll().map(e =>
      String(e.id) === String(id) ? { ...e, ...changes } : e
    );
    localStorage.setItem(this._key, JSON.stringify(events));
    this._dispatchUpdate();

    fetch(this._apiBase() + '/' + id, {
      method:  'PUT',
      headers: { 'Content-Type': 'application/json', ...this._authHeader() },
      body:    JSON.stringify(changes)
    }).catch(() => {});
  },

  delete(id) {
    const events = this.getAll().filter(e => String(e.id) !== String(id));
    localStorage.setItem(this._key, JSON.stringify(events));
    this._dispatchUpdate();

    fetch(this._apiBase() + '/' + id, {
      method:  'DELETE',
      headers: this._authHeader()
    }).catch(() => {});
  }
};

// Auto-sync events when any page loads
document.addEventListener('DOMContentLoaded', () => {
  window.EventStore.sync();
});
