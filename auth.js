// =====================================================
//  RSU LINK — auth.js  v2  (Face-Only / Local Backend)
//  No Firebase. All calls go to Flask on :5000.
//  Exposes:  window.RSUAuth
// =====================================================

(function () {
  const BASE = window.API_BASE || 'http://127.0.0.1:5000';

  window.RSUAuth = {

    // ── Register a new user with a face descriptor ──────
    /**
     * @param {string}   name
     * @param {string}   email
     * @param {string}   faculty
     * @param {number}   year
     * @param {Float32Array|number[]} faceDescriptor  — 128 floats from face-api.js
     * @returns {Promise<{token:string, user:object}>}
     */
    async signupWithFace(name, email, faculty, year, faceDescriptor) {
      const res = await fetch(BASE + '/api/auth/signup', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body:    JSON.stringify({
          name,
          email,
          faculty,
          year,
          face_descriptor: Array.from(faceDescriptor)
        })
      });
      const data = await res.json();
      if (!res.ok) {
        const err = new Error(data.error || 'Signup failed');
        err.code  = res.status;
        throw err;
      }
      return data; // { token, user }
    },

    // ── Identify user by face descriptor ────────────────
    /**
     * @param {Float32Array|number[]} faceDescriptor
     * @returns {Promise<{token:string, user:object, confidence:number}>}
     */
    async loginWithFace(faceDescriptor) {
      const res = await fetch(BASE + '/api/auth/login-face', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body:    JSON.stringify({ face_descriptor: Array.from(faceDescriptor) })
      });
      const data = await res.json();
      if (!res.ok) {
        const err = new Error(data.error || 'Face not recognised');
        err.code       = res.status;
        err.confidence = data.confidence || 0;
        throw err;
      }
      return data; // { token, user, confidence }
    },

    // ── Invalidate session on server ────────────────────
    async logout(token) {
      try {
        await fetch(BASE + '/api/auth/logout', {
          method:  'POST',
          headers: { 'Authorization': 'Bearer ' + token }
        });
      } catch (_) {}
    },

    // ── Get current user from stored token ──────────────
    async getMe(token) {
      try {
        const res = await fetch(BASE + '/api/auth/me', {
          headers: { 'Authorization': 'Bearer ' + token }
        });
        if (!res.ok) return null;
        const data = await res.json();
        return data.user;
      } catch (_) {
        return null;
      }
    },

    // ── Update profile fields ────────────────────────────
    async updateProfile(uid, token, updates) {
      const res = await fetch(BASE + '/api/users/' + uid, {
        method:  'PUT',
        headers: {
          'Content-Type':  'application/json',
          'Authorization': 'Bearer ' + token
        },
        body: JSON.stringify(updates)
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Update failed');
      return data.user;
    }
  };
})();
