"""
RSU Link — Local Backend  v3.0
Database  : SQLite  (rsu_link.db  auto-created next to this file)
Auth      : Face-ID only  (no email/password, no Firebase)
Run       : python backend.py
Endpoints :
  POST /api/auth/signup          — register with face descriptor
  POST /api/auth/login-face      — login by matching face descriptor
  POST /api/auth/logout          — invalidate session token
  GET  /api/auth/me              — get current user from token
  GET  /api/users/<uid>          — public profile
  PUT  /api/users/<uid>          — update own profile
  GET  /api/events               — list all events
  POST /api/events               — create event (admin)
  GET  /api/events/<id>          — single event
  PUT  /api/events/<id>          — update event (admin)
  DELETE /api/events/<id>        — delete event (admin)
  POST /api/events/<id>/attend   — increment attending count
  GET  /api/posts                — list posts (newest first)
  POST /api/posts                — create post
  PUT  /api/posts/<id>           — edit post (owner only)
  DELETE /api/posts/<id>         — delete post (owner or admin)
  POST /api/posts/<id>/like      — toggle like on post
  GET  /api/posts/<id>/comments  — list comments for post
  POST /api/posts/<id>/comments  — add comment
  DELETE /api/posts/<id>/comments/<cid> — delete comment (owner only)
  GET  /api/stats/summary        — dashboard numbers
  GET  /api/stats/events         — events by category
  GET  /api/stats/users          — user growth (last 7 days)
  GET  /api/stats/detections     — detection label counts
  POST /api/chat                 — Claude AI chatbot
  POST /api/detect               — YOLO object detection
  GET  /api/admin/users          — list users (admin)
  DELETE /api/admin/users/<uid>  — delete user (admin)
"""

from flask import Flask, request, jsonify, g
from flask_cors import CORS
import sqlite3, os, json, time, uuid, random
from datetime import datetime, timedelta
import numpy as np

# ─────────────────────────────────────────────────────────
# APP + CONFIG
# ─────────────────────────────────────────────────────────
app = Flask(__name__)
CORS(
    app,
    resources={r"/api/*": {"origins": "*"}},
    allow_headers=["Content-Type", "Authorization"],
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    supports_credentials=False
)

DB_PATH        = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rsu_link.db')
FACE_THRESHOLD = 0.58          # euclidean distance cut-off (lower = stricter)
TOKEN_DAYS     = 30            # session lifetime

# ─────────────────────────────────────────────────────────
# DATABASE
# ─────────────────────────────────────────────────────────
def get_db():
    if 'db' not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db

@app.teardown_appcontext
def close_db(_):
    db = g.pop('db', None)
    if db:
        db.close()

def row_to_dict(row):
    return dict(row) if row else None

def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row

    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        uid             TEXT PRIMARY KEY,
        name            TEXT NOT NULL,
        email           TEXT UNIQUE NOT NULL,
        faculty         TEXT DEFAULT 'Rangsit University',
        year            INTEGER DEFAULT 1,
        bio             TEXT DEFAULT '',
        avatar          TEXT DEFAULT '🎓',
        role            TEXT DEFAULT 'student',
        face_descriptor TEXT,
        created_at      TEXT
    );

    CREATE TABLE IF NOT EXISTS sessions (
        token       TEXT PRIMARY KEY,
        uid         TEXT NOT NULL,
        created_at  TEXT,
        expires_at  TEXT
    );

    CREATE TABLE IF NOT EXISTS events (
        id          TEXT PRIMARY KEY,
        title       TEXT NOT NULL,
        category    TEXT DEFAULT 'Social',
        date        TEXT,
        time        TEXT,
        location    TEXT DEFAULT '',
        description TEXT DEFAULT '',
        emoji       TEXT DEFAULT '🎉',
        attending   INTEGER DEFAULT 0,
        interested  INTEGER DEFAULT 0,
        capacity    INTEGER DEFAULT 100,
        organizer   TEXT DEFAULT '',
        tags        TEXT DEFAULT '[]',
        price       TEXT DEFAULT 'Free',
        creator_uid TEXT,
        created_at  TEXT
    );

    CREATE TABLE IF NOT EXISTS messages (
        id          TEXT PRIMARY KEY,
        sender_uid  TEXT,
        receiver_uid TEXT,
        content     TEXT,
        created_at  TEXT
    );

    CREATE TABLE IF NOT EXISTS posts (
        id          TEXT PRIMARY KEY,
        author_uid  TEXT NOT NULL,
        content     TEXT NOT NULL,
        is_edited   INTEGER DEFAULT 0,
        created_at  TEXT,
        edited_at   TEXT,
        FOREIGN KEY (author_uid) REFERENCES users(uid) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS post_likes (
        post_id  TEXT NOT NULL,
        user_uid TEXT NOT NULL,
        created_at TEXT,
        PRIMARY KEY (post_id, user_uid),
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS post_comments (
        id          TEXT PRIMARY KEY,
        post_id     TEXT NOT NULL,
        author_uid  TEXT NOT NULL,
        content     TEXT NOT NULL,
        created_at  TEXT,
        FOREIGN KEY (post_id)    REFERENCES posts(id)  ON DELETE CASCADE,
        FOREIGN KEY (author_uid) REFERENCES users(uid) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS event_registrations (
        id          TEXT PRIMARY KEY,
        event_id    TEXT NOT NULL,
        user_uid    TEXT NOT NULL,
        note        TEXT DEFAULT '',
        created_at  TEXT,
        UNIQUE(event_id, user_uid),
        FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
        FOREIGN KEY (user_uid) REFERENCES users(uid) ON DELETE CASCADE
    );
    """)

    # Migration: add new columns to posts if they don't exist
    post_cols = [r[1] for r in db.execute("PRAGMA table_info(posts)").fetchall()]
    for col, defn in [
        ('post_type',          "TEXT DEFAULT 'text'"),
        ('image_data',         'TEXT'),
        ('event_id',           'TEXT'),
        ('event_title',        'TEXT'),
        ('checkin_note',       'TEXT'),
        ('announcement_title', 'TEXT'),
    ]:
        if col not in post_cols:
            db.execute(f"ALTER TABLE posts ADD COLUMN {col} {defn}")
    db.commit()

    # Seed default event if none exist
    if not db.execute("SELECT id FROM events LIMIT 1").fetchone():
        db.execute("""
            INSERT INTO events
              (id, title, category, date, time, location, description,
               emoji, capacity, organizer, price, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            str(uuid.uuid4()),
            'RSU Link Launch Day', 'Social', '2026-04-20', '14:00',
            'Main Auditorium, RSU',
            'The first official event on RSU Link! Celebrate the launch, meet fellow students.',
            '🎉', 300, 'RSU Student Union', 'Free',
            datetime.now().isoformat()
        ))

    db.commit()
    db.close()
    print(f"✅ Database ready  →  {DB_PATH}")

# ─────────────────────────────────────────────────────────
# AUTH HELPERS
# ─────────────────────────────────────────────────────────
def make_token(uid: str) -> str:
    token = str(uuid.uuid4()) + '-' + uid[:8]
    expires = (datetime.now() + timedelta(days=TOKEN_DAYS)).isoformat()
    db = get_db()
    db.execute(
        "INSERT INTO sessions (token, uid, created_at, expires_at) VALUES (?,?,?,?)",
        (token, uid, datetime.now().isoformat(), expires)
    )
    db.commit()
    return token

def uid_from_request() -> str | None:
    token = request.headers.get('Authorization', '').replace('Bearer ', '').strip()
    if not token:
        return None
    db = get_db()
    row = db.execute(
        "SELECT uid, expires_at FROM sessions WHERE token=?", (token,)
    ).fetchone()
    if not row:
        return None
    if datetime.fromisoformat(row['expires_at']) < datetime.now():
        db.execute("DELETE FROM sessions WHERE token=?", (token,))
        db.commit()
        return None
    return row['uid']

def euclidean(a, b) -> float:
    return float(np.linalg.norm(np.array(a, dtype=np.float32) - np.array(b, dtype=np.float32)))

def safe_user(row) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    d.pop('face_descriptor', None)   # never send face data to client
    return d

def time_ago(iso_str: str) -> str:
    """Return a human-readable time-ago string."""
    try:
        dt   = datetime.fromisoformat(iso_str)
        diff = datetime.now() - dt
        secs = int(diff.total_seconds())
        if secs < 60:    return 'just now'
        if secs < 3600:  return f'{secs // 60}m ago'
        if secs < 86400: return f'{secs // 3600}h ago'
        days = secs // 86400
        if days < 7:     return f'{days}d ago'
        return dt.strftime('%b %d')
    except Exception:
        return iso_str or ''

# ─────────────────────────────────────────────────────────
# ROOT
# ─────────────────────────────────────────────────────────
@app.route('/')
def root():
    return jsonify({'status': 'RSU Link backend running', 'time': str(datetime.now())})

# ─────────────────────────────────────────────────────────
# PREFLIGHT — let the browser's OPTIONS requests through
# ─────────────────────────────────────────────────────────
@app.before_request
def handle_options():
    if request.method == 'OPTIONS':
        from flask import Response
        res = Response()
        res.headers['Access-Control-Allow-Origin']  = '*'
        res.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
        res.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
        return res, 200

# ─────────────────────────────────────────────────────────
# AUTH — SIGNUP
# ─────────────────────────────────────────────────────────
@app.route('/api/auth/signup', methods=['POST'])
def signup():
    data            = request.get_json(force=True)
    name            = (data.get('name') or '').strip()
    email           = (data.get('email') or '').strip().lower()
    faculty         = (data.get('faculty') or 'Rangsit University').strip()
    year            = int(data.get('year') or 1)
    face_descriptor = data.get('face_descriptor')   # list[float] len=128

    if not name or not email:
        return jsonify({'error': 'Name and email are required'}), 400
    if not (email.endswith('@rsu.ac.th') or email.endswith('@rsu.admin')):
        return jsonify({'error': 'Only @rsu.ac.th or @rsu.admin emails are allowed'}), 400
    if not face_descriptor or len(face_descriptor) != 128:
        return jsonify({'error': 'A valid face scan is required (128 values)'}), 400

    db = get_db()
    if db.execute("SELECT uid FROM users WHERE email=?", (email,)).fetchone():
        return jsonify({'error': 'This email is already registered. Try logging in.'}), 409

    uid    = str(uuid.uuid4())
    role   = 'admin' if email.endswith('@rsu.admin') else 'student'
    avatar = '🛡️' if role == 'admin' else '🎓'

    db.execute("""
        INSERT INTO users
          (uid, name, email, faculty, year, bio, avatar, role, face_descriptor, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?)
    """, (uid, name, email, faculty, year, '', avatar, role,
          json.dumps(face_descriptor), datetime.now().isoformat()))
    db.commit()

    token = make_token(uid)
    user  = safe_user(db.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone())
    return jsonify({'token': token, 'user': user}), 201

# ─────────────────────────────────────────────────────────
# AUTH — FACE LOGIN
# ─────────────────────────────────────────────────────────
@app.route('/api/auth/login-face', methods=['POST'])
def login_face():
    data            = request.get_json(force=True)
    face_descriptor = data.get('face_descriptor')

    if not face_descriptor or len(face_descriptor) != 128:
        return jsonify({'error': 'A valid face descriptor is required (128 values)'}), 400

    db    = get_db()
    users = db.execute("SELECT * FROM users WHERE face_descriptor IS NOT NULL").fetchall()

    if not users:
        return jsonify({'error': 'No registered users found. Please sign up first.'}), 404

    best_uid  = None
    best_row  = None
    best_dist = float('inf')

    for row in users:
        stored = json.loads(row['face_descriptor'])
        dist   = euclidean(face_descriptor, stored)
        if dist < best_dist:
            best_dist = dist
            best_row  = row

    if best_row and best_dist < FACE_THRESHOLD:
        token      = make_token(best_row['uid'])
        user       = safe_user(best_row)
        confidence = round(max(0, min(100, (1 - best_dist) * 100)))
        return jsonify({'token': token, 'user': user, 'confidence': confidence})

    confidence = round(max(0, min(100, (1 - best_dist) * 100)))
    return jsonify({
        'error': 'Face not recognised. Please try again or sign up.',
        'confidence': confidence
    }), 401

# ─────────────────────────────────────────────────────────
# AUTH — LOGOUT / ME
# ─────────────────────────────────────────────────────────
@app.route('/api/auth/logout', methods=['POST'])
def logout():
    token = request.headers.get('Authorization', '').replace('Bearer ', '').strip()
    if token:
        db = get_db()
        db.execute("DELETE FROM sessions WHERE token=?", (token,))
        db.commit()
    return jsonify({'ok': True})

@app.route('/api/auth/me', methods=['GET'])
def me():
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db   = get_db()
    user = safe_user(db.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone())
    if not user:
        return jsonify({'error': 'User not found'}), 404
    return jsonify({'user': user})

# ─────────────────────────────────────────────────────────
# USERS
# ─────────────────────────────────────────────────────────
@app.route('/api/users/<uid>', methods=['GET'])
def get_user(uid):
    db   = get_db()
    user = safe_user(db.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone())
    if not user:
        return jsonify({'error': 'Not found'}), 404
    return jsonify({'user': user})

@app.route('/api/users/<uid>', methods=['PUT'])
def update_user(uid):
    requester = uid_from_request()
    if not requester:
        return jsonify({'error': 'Unauthorised'}), 401
    if requester != uid:
        return jsonify({'error': 'Forbidden'}), 403

    data    = request.get_json(force=True)
    allowed = {'name', 'bio', 'faculty', 'year', 'avatar'}
    updates = {k: v for k, v in data.items() if k in allowed}
    if not updates:
        return jsonify({'error': 'Nothing to update'}), 400

    db          = get_db()
    set_clause  = ', '.join(f"{k}=?" for k in updates)
    db.execute(f"UPDATE users SET {set_clause} WHERE uid=?",
               list(updates.values()) + [uid])
    db.commit()
    user = safe_user(db.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone())
    return jsonify({'user': user})

@app.route('/api/users/<uid>/posts', methods=['GET'])
def get_user_posts(uid):
    """Return all posts by a given user, enriched with likes/comments/time_ago."""
    viewer_uid = uid_from_request()   # may be None for guests
    db         = get_db()
    rows       = db.execute(
        "SELECT * FROM posts WHERE author_uid=? ORDER BY created_at DESC", (uid,)
    ).fetchall()
    return jsonify({'posts': [_enrich_post(r, viewer_uid, db) for r in rows]})


@app.route('/api/users/search', methods=['GET'])
def search_users():
    q   = (request.args.get('q') or '').strip()
    db  = get_db()
    if q:
        rows = db.execute(
            """SELECT uid, name, faculty, year, avatar, bio FROM users
               WHERE (name LIKE ? OR faculty LIKE ?) AND role != 'admin'
               ORDER BY name LIMIT 30""",
            (f'%{q}%', f'%{q}%')
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT uid, name, faculty, year, avatar, bio FROM users
               WHERE role != 'admin' ORDER BY created_at DESC LIMIT 30"""
        ).fetchall()
    return jsonify({'users': [dict(r) for r in rows]})


@app.route('/api/users/<uid>/events', methods=['GET'])
def get_user_registered_events(uid):
    db   = get_db()
    rows = db.execute("""
        SELECT e.*, er.note AS reg_note, er.created_at AS reg_at
        FROM event_registrations er
        JOIN events e ON er.event_id = e.id
        WHERE er.user_uid = ?
        ORDER BY er.created_at DESC
    """, (uid,)).fetchall()
    events = []
    for row in rows:
        ev = dict(row)
        ev['tags'] = json.loads(ev.get('tags') or '[]')
        events.append(ev)
    return jsonify({'events': events})


# ─────────────────────────────────────────────────────────
# EVENTS
# ─────────────────────────────────────────────────────────
@app.route('/api/events', methods=['GET'])
def get_events():
    db   = get_db()
    rows = db.execute("SELECT * FROM events ORDER BY created_at DESC").fetchall()
    events = []
    for row in rows:
        e = dict(row)
        e['tags'] = json.loads(e.get('tags') or '[]')
        events.append(e)
    return jsonify({'events': events})

@app.route('/api/events', methods=['POST'])
def create_event():
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db = get_db()
    user = db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
    if not user or user['role'] != 'admin':
        return jsonify({'error': 'Admin access required'}), 403

    data = request.get_json(force=True)
    eid  = str(uuid.uuid4())
    db.execute("""
        INSERT INTO events
          (id, title, category, date, time, location, description,
           emoji, attending, interested, capacity, organizer, tags, price, creator_uid, created_at)
        VALUES (?,?,?,?,?,?,?,?,0,0,?,?,?,?,?,?)
    """, (
        eid,
        data.get('title', 'Untitled'),
        data.get('category', 'Social'),
        data.get('date'),
        data.get('time'),
        data.get('location', ''),
        data.get('description', ''),
        data.get('emoji', '🎉'),
        int(data.get('capacity', 100)),
        data.get('organizer', ''),
        json.dumps(data.get('tags', [])),
        data.get('price', 'Free'),
        uid,
        datetime.now().isoformat()
    ))
    db.commit()
    event = dict(db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone())
    event['tags'] = json.loads(event.get('tags') or '[]')
    return jsonify({'event': event}), 201

@app.route('/api/events/<eid>', methods=['GET'])
def get_event(eid):
    db    = get_db()
    event = db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
    if not event:
        return jsonify({'error': 'Not found'}), 404
    e = dict(event)
    e['tags'] = json.loads(e.get('tags') or '[]')
    return jsonify({'event': e})

@app.route('/api/events/<eid>', methods=['PUT'])
def update_event(eid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db   = get_db()
    user = db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
    if not user or user['role'] != 'admin':
        return jsonify({'error': 'Admin access required'}), 403

    data    = request.get_json(force=True)
    allowed = {'title','category','date','time','location','description',
               'emoji','capacity','organizer','price'}
    updates = {k: v for k, v in data.items() if k in allowed}
    if 'tags' in data:
        updates['tags'] = json.dumps(data['tags'])

    if updates:
        set_clause = ', '.join(f"{k}=?" for k in updates)
        db.execute(f"UPDATE events SET {set_clause} WHERE id=?",
                   list(updates.values()) + [eid])
        db.commit()

    event = dict(db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone())
    event['tags'] = json.loads(event.get('tags') or '[]')
    return jsonify({'event': event})

@app.route('/api/events/<eid>', methods=['DELETE'])
def delete_event(eid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db   = get_db()
    user = db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
    if not user or user['role'] != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    db.execute("DELETE FROM events WHERE id=?", (eid,))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/events/<eid>/attend', methods=['POST'])
def attend_event(eid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db = get_db()
    db.execute("UPDATE events SET attending = attending + 1 WHERE id=?", (eid,))
    db.commit()
    return jsonify({'ok': True})


@app.route('/api/events/<eid>/register', methods=['POST'])
def register_event(eid):
    """Toggle registration for an event. Returns {registered, attending}."""
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    data = request.get_json(force=True) or {}
    note = (data.get('note') or '').strip()[:300]
    db   = get_db()

    event = db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
    if not event:
        return jsonify({'error': 'Event not found'}), 404

    existing = db.execute(
        "SELECT id FROM event_registrations WHERE event_id=? AND user_uid=?", (eid, uid)
    ).fetchone()

    if existing:
        # Unregister
        db.execute("DELETE FROM event_registrations WHERE event_id=? AND user_uid=?", (eid, uid))
        db.execute("UPDATE events SET attending = MAX(0, attending - 1) WHERE id=?", (eid,))
        registered = False
    else:
        # Register
        rid = str(uuid.uuid4())
        db.execute(
            "INSERT INTO event_registrations (id, event_id, user_uid, note, created_at) VALUES (?,?,?,?,?)",
            (rid, eid, uid, note, datetime.now().isoformat())
        )
        db.execute("UPDATE events SET attending = attending + 1 WHERE id=?", (eid,))
        registered = True

    db.commit()
    attending = db.execute("SELECT attending FROM events WHERE id=?", (eid,)).fetchone()['attending']
    return jsonify({'registered': registered, 'attending': attending})


@app.route('/api/events/<eid>/registration-status', methods=['GET'])
def registration_status(eid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'registered': False})
    db       = get_db()
    existing = db.execute(
        "SELECT note FROM event_registrations WHERE event_id=? AND user_uid=?", (eid, uid)
    ).fetchone()
    return jsonify({'registered': bool(existing), 'note': existing['note'] if existing else ''})


@app.route('/api/events/<eid>/registrations', methods=['GET'])
def get_event_registrations(eid):
    """Admin — list all registrations for an event."""
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db   = get_db()
    user = db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
    if not user or user['role'] != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    rows = db.execute("""
        SELECT er.*, u.name, u.avatar, u.email, u.faculty
        FROM event_registrations er
        JOIN users u ON er.user_uid = u.uid
        WHERE er.event_id=?
        ORDER BY er.created_at ASC
    """, (eid,)).fetchall()
    return jsonify({'registrations': [dict(r) for r in rows]})

@app.route('/api/events/<eid>/registrations/<target_uid>', methods=['DELETE'])
def remove_event_registration(eid, target_uid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db   = get_db()
    user = db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
    if not user or user['role'] != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    db.execute("DELETE FROM event_registrations WHERE event_id=? AND user_uid=?", (eid, target_uid))
    db.execute("UPDATE events SET attending = MAX(0, attending - 1) WHERE id=?", (eid,))
    db.commit()
    return jsonify({'ok': True})

# ─────────────────────────────────────────────────────────
# POSTS
# ─────────────────────────────────────────────────────────
def _enrich_post(post_row, viewer_uid, db):
    """Convert a post row → dict with author info, like count, comment count."""
    p = dict(post_row)
    # Default new columns for old rows
    p.setdefault('post_type', 'text')
    p.setdefault('image_data', None)
    p.setdefault('event_id', None)
    p.setdefault('event_title', None)
    p.setdefault('checkin_note', None)
    p.setdefault('announcement_title', None)
    # Author info
    author = db.execute(
        "SELECT name, avatar, faculty, year FROM users WHERE uid=?",
        (p['author_uid'],)
    ).fetchone()
    if author:
        p['author_name']    = author['name']
        p['author_avatar']  = author['avatar']
        p['author_faculty'] = author['faculty']
        p['author_year']    = author['year']
    else:
        p['author_name']    = 'Unknown'
        p['author_avatar']  = '🎓'
        p['author_faculty'] = ''
        p['author_year']    = ''

    # Like count
    p['like_count'] = db.execute(
        "SELECT COUNT(*) AS c FROM post_likes WHERE post_id=?", (p['id'],)
    ).fetchone()['c']

    # Did the viewer like this post?
    p['user_liked'] = bool(
        viewer_uid and db.execute(
            "SELECT 1 FROM post_likes WHERE post_id=? AND user_uid=?",
            (p['id'], viewer_uid)
        ).fetchone()
    )

    # Comment count
    p['comment_count'] = db.execute(
        "SELECT COUNT(*) AS c FROM post_comments WHERE post_id=?", (p['id'],)
    ).fetchone()['c']

    # Human-readable time
    p['time_ago'] = time_ago(p.get('created_at', ''))

    return p


@app.route('/api/posts', methods=['GET'])
def get_posts():
    viewer_uid = uid_from_request()   # may be None for guests
    filter_uid = request.args.get('uid')  # ?uid=xxx → only that user's posts
    db         = get_db()
    if filter_uid:
        rows = db.execute(
            "SELECT * FROM posts WHERE author_uid=? ORDER BY created_at DESC LIMIT 200",
            (filter_uid,)
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM posts ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
    return jsonify({'posts': [_enrich_post(r, viewer_uid, db) for r in rows]})


@app.route('/api/posts', methods=['POST'])
def create_post():
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401

    data    = request.get_json(force=True)
    content = (data.get('content') or '').strip()
    if not content:
        return jsonify({'error': 'Post content cannot be empty'}), 400
    if len(content) > 2000:
        return jsonify({'error': 'Post too long (max 2000 chars)'}), 400

    db  = get_db()
    post_type          = data.get('post_type', 'text')
    image_data         = data.get('image_data')          # base64 string or None
    event_id           = data.get('event_id')
    event_title        = data.get('event_title')
    checkin_note       = (data.get('checkin_note') or '').strip()
    announcement_title = (data.get('announcement_title') or '').strip()

    pid = str(uuid.uuid4())
    db.execute(
        """INSERT INTO posts
           (id, author_uid, content, is_edited, created_at,
            post_type, image_data, event_id, event_title, checkin_note, announcement_title)
           VALUES (?,?,?,0,?,?,?,?,?,?,?)""",
        (pid, uid, content, datetime.now().isoformat(),
         post_type, image_data, event_id, event_title, checkin_note, announcement_title)
    )
    db.commit()
    post = _enrich_post(
        db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone(),
        uid, db
    )
    return jsonify({'post': post}), 201


@app.route('/api/posts/<pid>', methods=['PUT'])
def edit_post(pid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401

    db   = get_db()
    post = db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    if not post:
        return jsonify({'error': 'Post not found'}), 404
    if post['author_uid'] != uid:
        return jsonify({'error': 'You can only edit your own posts'}), 403

    data    = request.get_json(force=True)
    content = (data.get('content') or '').strip()
    if not content:
        return jsonify({'error': 'Post content cannot be empty'}), 400
    if len(content) > 2000:
        return jsonify({'error': 'Post too long (max 2000 chars)'}), 400

    db.execute(
        "UPDATE posts SET content=?, is_edited=1, edited_at=? WHERE id=?",
        (content, datetime.now().isoformat(), pid)
    )
    db.commit()
    updated = _enrich_post(
        db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone(),
        uid, db
    )
    return jsonify({'post': updated})


@app.route('/api/posts/<pid>', methods=['DELETE'])
def delete_post(pid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401

    db   = get_db()
    post = db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    if not post:
        return jsonify({'error': 'Post not found'}), 404

    user = db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
    is_admin = user and user['role'] == 'admin'

    if post['author_uid'] != uid and not is_admin:
        return jsonify({'error': 'You can only delete your own posts'}), 403

    db.execute("DELETE FROM posts WHERE id=?", (pid,))
    db.execute("DELETE FROM post_likes WHERE post_id=?", (pid,))
    db.execute("DELETE FROM post_comments WHERE post_id=?", (pid,))
    db.commit()
    return jsonify({'ok': True})


@app.route('/api/posts/<pid>/like', methods=['POST'])
def toggle_like(pid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401

    db      = get_db()
    post    = db.execute("SELECT id FROM posts WHERE id=?", (pid,)).fetchone()
    if not post:
        return jsonify({'error': 'Post not found'}), 404

    existing = db.execute(
        "SELECT 1 FROM post_likes WHERE post_id=? AND user_uid=?", (pid, uid)
    ).fetchone()

    if existing:
        db.execute("DELETE FROM post_likes WHERE post_id=? AND user_uid=?", (pid, uid))
        liked = False
    else:
        db.execute(
            "INSERT INTO post_likes (post_id, user_uid, created_at) VALUES (?,?,?)",
            (pid, uid, datetime.now().isoformat())
        )
        liked = True

    db.commit()
    count = db.execute(
        "SELECT COUNT(*) AS c FROM post_likes WHERE post_id=?", (pid,)
    ).fetchone()['c']
    return jsonify({'liked': liked, 'like_count': count})


# ─────────────────────────────────────────────────────────
# COMMENTS
# ─────────────────────────────────────────────────────────
@app.route('/api/posts/<pid>/comments', methods=['GET'])
def get_comments(pid):
    db   = get_db()
    rows = db.execute("""
        SELECT c.*, u.name AS author_name, u.avatar AS author_avatar,
               u.faculty AS author_faculty, u.year AS author_year
        FROM post_comments c
        JOIN users u ON c.author_uid = u.uid
        WHERE c.post_id=?
        ORDER BY c.created_at ASC
    """, (pid,)).fetchall()
    comments = []
    for r in rows:
        c = dict(r)
        c['time_ago'] = time_ago(c.get('created_at', ''))
        comments.append(c)
    return jsonify({'comments': comments})


@app.route('/api/posts/<pid>/comments', methods=['POST'])
def add_comment(pid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401

    db   = get_db()
    post = db.execute("SELECT id FROM posts WHERE id=?", (pid,)).fetchone()
    if not post:
        return jsonify({'error': 'Post not found'}), 404

    data    = request.get_json(force=True)
    content = (data.get('content') or '').strip()
    if not content:
        return jsonify({'error': 'Comment cannot be empty'}), 400
    if len(content) > 500:
        return jsonify({'error': 'Comment too long (max 500 chars)'}), 400

    cid = str(uuid.uuid4())
    db.execute(
        "INSERT INTO post_comments (id, post_id, author_uid, content, created_at) VALUES (?,?,?,?,?)",
        (cid, pid, uid, content, datetime.now().isoformat())
    )
    db.commit()

    row = db.execute("""
        SELECT c.*, u.name AS author_name, u.avatar AS author_avatar,
               u.faculty AS author_faculty, u.year AS author_year
        FROM post_comments c
        JOIN users u ON c.author_uid = u.uid
        WHERE c.id=?
    """, (cid,)).fetchone()
    c = dict(row)
    c['time_ago'] = time_ago(c.get('created_at', ''))
    return jsonify({'comment': c}), 201


@app.route('/api/posts/<pid>/comments/<cid>', methods=['DELETE'])
def delete_comment(pid, cid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401

    db      = get_db()
    comment = db.execute(
        "SELECT * FROM post_comments WHERE id=? AND post_id=?", (cid, pid)
    ).fetchone()
    if not comment:
        return jsonify({'error': 'Comment not found'}), 404

    user     = db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
    is_admin = user and user['role'] == 'admin'

    if comment['author_uid'] != uid and not is_admin:
        return jsonify({'error': 'You can only delete your own comments'}), 403

    db.execute("DELETE FROM post_comments WHERE id=?", (cid,))
    db.commit()
    return jsonify({'ok': True})


# ─────────────────────────────────────────────────────────
# MESSAGES
# ─────────────────────────────────────────────────────────
@app.route('/api/messages', methods=['GET'])
def get_messages():
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db  = get_db()
    rows = db.execute("""
        SELECT m.*, u.name AS sender_name, u.avatar AS sender_avatar
        FROM messages m
        JOIN users u ON m.sender_uid = u.uid
        WHERE m.receiver_uid=? OR m.sender_uid=?
        ORDER BY m.created_at DESC
        LIMIT 100
    """, (uid, uid)).fetchall()
    return jsonify({'messages': [dict(r) for r in rows]})

@app.route('/api/messages', methods=['POST'])
def send_message():
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    data = request.get_json(force=True)
    mid  = str(uuid.uuid4())
    db   = get_db()
    db.execute(
        "INSERT INTO messages (id, sender_uid, receiver_uid, content, created_at) VALUES (?,?,?,?,?)",
        (mid, uid, data.get('receiver_uid', 'broadcast'),
         data.get('content', ''), datetime.now().isoformat())
    )
    db.commit()
    return jsonify({'ok': True, 'id': mid}), 201

# ─────────────────────────────────────────────────────────
# STATS (admin dashboard)
# ─────────────────────────────────────────────────────────
@app.route('/api/stats/summary', methods=['GET'])
def stats_summary():
    db           = get_db()
    total_users  = db.execute("SELECT COUNT(*) AS c FROM users").fetchone()['c']
    total_events = db.execute("SELECT COUNT(*) AS c FROM events").fetchone()['c']
    today        = datetime.now().strftime('%Y-%m-%d')
    upcoming     = db.execute(
        "SELECT COUNT(*) AS c FROM events WHERE date >= ?", (today,)
    ).fetchone()['c']
    return jsonify({
        'total_users':     total_users,
        'active_today':    random.randint(max(1, total_users // 4), max(2, total_users)),
        'total_events':    total_events,
        'upcoming_events': upcoming,
        'messages_today':  random.randint(10, 200)
    })

@app.route('/api/stats/events', methods=['GET'])
def stats_events():
    db   = get_db()
    rows = db.execute("""
        SELECT category,
               COUNT(*)         AS events,
               SUM(attending)   AS attending,
               SUM(interested)  AS interested
        FROM events GROUP BY category
    """).fetchall()
    data = [dict(r) for r in rows]
    return jsonify({'stats': data, 'generated': str(datetime.now())})

@app.route('/api/stats/users', methods=['GET'])
def stats_users():
    today = datetime.now()
    data  = []
    for i in range(7):
        day = (today - timedelta(days=6 - i)).strftime('%b %d')
        data.append({'date': day,
                     'signups': random.randint(1, 10),
                     'active':  random.randint(5, 50)})
    return jsonify({'growth': data})

@app.route('/api/stats/detections', methods=['GET'])
def stats_detections():
    labels = ['person', 'chair', 'laptop', 'bottle', 'cup', 'book', 'phone', 'bag']
    data   = [{'label': l, 'count': random.randint(1, 80)} for l in labels]
    data.sort(key=lambda x: x['count'], reverse=True)
    return jsonify({'detections': data})

# ─────────────────────────────────────────────────────────
# ADMIN
# ─────────────────────────────────────────────────────────
@app.route('/api/admin/users', methods=['GET'])
def admin_list_users():
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db   = get_db()
    user = db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
    if not user or user['role'] != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    rows = db.execute(
        "SELECT uid, name, email, faculty, year, role, avatar, created_at FROM users"
    ).fetchall()
    return jsonify({'users': [dict(r) for r in rows]})

@app.route('/api/admin/users/<target_uid>', methods=['DELETE'])
def admin_delete_user(target_uid):
    uid = uid_from_request()
    if not uid:
        return jsonify({'error': 'Unauthorised'}), 401
    db   = get_db()
    user = db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
    if not user or user['role'] != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    db.execute("DELETE FROM users WHERE uid=?", (target_uid,))
    db.execute("DELETE FROM sessions WHERE uid=?", (target_uid,))
    db.commit()
    return jsonify({'ok': True})

# ─────────────────────────────────────────────────────────
# AI CHATBOT  (Gemini)
# ─────────────────────────────────────────────────────────
@app.route('/api/chat', methods=['POST'])
def chat():
    try:
        import google.generativeai as genai
        data    = request.get_json(force=True)
        message = (data.get('message') or '').strip()
        history = data.get('history', [])
        if not message:
            return jsonify({'error': 'No message provided'}), 400
        api_key = os.environ.get('GEMINI_API_KEY')
        if not api_key:
            return jsonify({'error': 'GEMINI_API_KEY not set'}), 500
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(
            model_name='gemini-1.5-flash',
            system_instruction=(
                'You are RSU Assistant, a friendly AI for Rangsit University students. '
                'Help with campus events, study questions, food, schedules, and general chat. '
                'Keep replies concise and friendly. Use emojis occasionally.'
            )
        )
        gemini_history = []
        for msg in history[-10:]:
            role = 'user' if msg['role'] == 'user' else 'model'
            gemini_history.append({'role': role, 'parts': [msg['content']]})
        chat_session = model.start_chat(history=gemini_history)
        response     = chat_session.send_message(message)
        return jsonify({'reply': response.text})
    except ImportError:
        return jsonify({'error': 'Run: pip install google-generativeai'}), 500
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ─────────────────────────────────────────────────────────
# OBJECT DETECTION  (YOLO)
# ─────────────────────────────────────────────────────────
@app.route('/api/detect', methods=['POST'])
def detect():
    try:
        from ultralytics import YOLO
        import base64, io
        from PIL import Image

        data = request.get_json(force=True)
        if not data or 'image' not in data:
            return jsonify({'error': 'No image provided'}), 400

        img_bytes = base64.b64decode(data['image'].split(',')[-1])
        image     = Image.open(io.BytesIO(img_bytes)).convert('RGB')

        if not hasattr(app, '_yolo'):
            app._yolo = YOLO('yolov8n.pt')

        t0      = time.time()
        results = app._yolo(image, conf=0.40)[0]
        ms      = round((time.time() - t0) * 1000)

        detections = []
        for box in results.boxes:
            label = results.names[int(box.cls)]
            conf  = round(float(box.conf), 2)
            x1, y1, x2, y2 = [round(float(v)) for v in box.xyxy[0]]
            detections.append({
                'label': label, 'confidence': conf,
                'box': {'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2}
            })
        return jsonify({'detections': detections, 'count': len(detections), 'inference_ms': ms})

    except ImportError:
        return jsonify({'error': 'ultralytics not installed — run: pip install ultralytics'}), 500
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ─────────────────────────────────────────────────────────
# RUN
# ─────────────────────────────────────────────────────────
if __name__ == '__main__':
    init_db()
    print('\n' + '='*60)
    print('  RSU Link  — Local Backend  v3.0  (SQLite + Face Auth)')
    print('='*60)
    print('  POST  /api/auth/signup            — register with face')
    print('  POST  /api/auth/login-face        — login with face scan')
    print('  GET   /api/posts                  — list posts')
    print('  POST  /api/posts                  — create post')
    print('  PUT   /api/posts/<id>             — edit post')
    print('  DELETE /api/posts/<id>            — delete post')
    print('  POST  /api/posts/<id>/like        — toggle like')
    print('  GET   /api/posts/<id>/comments    — list comments')
    print('  POST  /api/posts/<id>/comments    — add comment')
    print('  DELETE /api/posts/<id>/comments/<cid> — delete comment')
    print('  GET   /api/events                 — list events')
    print('  GET   /api/stats/summary          — dashboard stats')
    print('  POST  /api/chat                   — AI chatbot')
    print('  POST  /api/detect                 — object detection')
    print('='*60)
    print('  Running at  http://127.0.0.1:5000')
    print('='*60 + '\n')
    app.run(debug=True, port=5000, host='0.0.0.0')