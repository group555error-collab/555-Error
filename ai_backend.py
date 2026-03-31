"""
RSU Link — AI Backend  (FastAPI + SQLite)
==========================================
Run:   uvicorn ai_backend:app --port 5001 --reload
       — OR —
       python ai_backend.py

Endpoints:
  GET  /              — health check
  POST /chat/         — AI chat (FAQ → Gemini fallback)
  GET  /chat/history  — recent chat history
  GET  /chat/suggestions — suggested questions
  POST /vision/scan   — document scan (image/PDF/docx/txt)
"""

import io
import os
import re
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone
from typing import Optional

# ── FastAPI + Uvicorn ──────────────────────────────────────
from fastapi import FastAPI, File, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

# ── Gemini ─────────────────────────────────────────────────
import google.generativeai as genai

# ─────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────
GEMINI_API_KEY = os.environ.get(
    "GEMINI_API_KEY", "AIzaSyCUFAV94J1pr91HRj4_xhtXLfReGYtOH0M"
)
SECRET_KEY = os.environ.get(
    "SECRET_KEY", "c3ae71fb6b211453e73d76615bfa15786"
)

# SQLite db lives next to this file — survives restarts
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rsu_ai.db")

# Gemini model
genai.configure(api_key=GEMINI_API_KEY)
_gemini_model = genai.GenerativeModel("gemini-1.5-flash")

# ─────────────────────────────────────────────────────────
# DATABASE — SQLite helpers
# ─────────────────────────────────────────────────────────
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """Create tables and seed initial data if empty."""
    conn = get_conn()
    cur  = conn.cursor()

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS faqs (
        id       INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT NOT NULL,
        answer   TEXT NOT NULL,
        category TEXT
    );

    CREATE TABLE IF NOT EXISTS visa_info (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        title      TEXT NOT NULL,
        content    TEXT NOT NULL,
        category   TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS knowledge_base (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        title      TEXT NOT NULL,
        content    TEXT NOT NULL,
        category   TEXT NOT NULL,
        tags       TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS events (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        title       TEXT NOT NULL,
        description TEXT NOT NULL,
        date        TEXT NOT NULL,
        location    TEXT NOT NULL,
        created_at  TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS chat_history (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        user_message TEXT NOT NULL,
        bot_response TEXT NOT NULL,
        source       TEXT NOT NULL,
        category     TEXT,
        created_at   TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)
    conn.commit()

    # Only seed if tables are empty
    if cur.execute("SELECT COUNT(*) FROM faqs").fetchone()[0] == 0:
        _seed_faqs(cur)
    if cur.execute("SELECT COUNT(*) FROM visa_info").fetchone()[0] == 0:
        _seed_visa_info(cur)
    if cur.execute("SELECT COUNT(*) FROM knowledge_base").fetchone()[0] == 0:
        _seed_knowledge_base(cur)
    if cur.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0:
        _seed_events(cur)

    conn.commit()
    conn.close()
    print(f"✅ AI database ready → {DB_PATH}")


def _seed_faqs(cur):
    data = [
        ("What type of visa do I need to study at University?",
         "You will need a Non-Immigrant ED (Education) visa to study in Thailand. This visa is issued by a Royal Thai Embassy or Consulate in your home country before you arrive, or you may enter on a tourist visa and convert it at an Immigration Office. The International Affairs Office will provide support documents.", "visa"),
        ("How long is a Non-Immigrant ED visa valid?",
         "A Non-Immigrant ED visa is typically issued for 90 days initially. Once enrolled, you can extend it for 1 year at a time at the Thai Immigration Bureau.", "visa"),
        ("Can I work part-time in Thailand on a student visa?",
         "No. A Non-Immigrant ED visa does not permit you to work in Thailand. Working without a work permit is a serious legal offense and can result in deportation, fines, and a re-entry ban.", "visa"),
        ("What happens if my visa expires while I am still studying?",
         "You must never let your visa expire. Overstaying carries daily fines of 500 THB per day (up to 20,000 THB) and can result in a blacklist entry. Contact the International Affairs Office at least 30 days before expiry.", "visa"),
        ("What is the 90-Day Reporting requirement?",
         "Any foreigner staying in Thailand continuously for 90 days or more is legally required to report their address to the Immigration Bureau. This is called the 90-Day Report (TM47).", "visa"),
        ("How do I submit my 90-Day Report?",
         "You can submit in person at the nearest Immigration Office, by post, or online through the Thai Immigration Bureau portal.", "visa"),
        ("When exactly is my 90-Day Report due?",
         "Your first 90-day count starts from your most recent entry into Thailand. Your report is due within 7 days before or 7 days after the 90th day.", "visa"),
        ("How do I extend my Non-Immigrant ED visa while in Thailand?",
         "Visit the Thai Immigration Bureau before your visa expires with: passport, TM7 form, passport photos, enrollment certificate, university recommendation letter, student ID copy, and extension fee.", "visa"),
        ("What is a Re-Entry Permit and do I need one?",
         "If you have a valid visa extension and plan to travel outside Thailand, you must obtain a Re-Entry Permit before leaving. Without it, your visa extension will be cancelled upon departure.", "visa"),
        ("Where is the International Affairs Office located?",
         "The International Affairs Office is in Building 6, 1st Floor, Room 101. Office hours: Monday–Friday, 8:30 AM–4:30 PM.", "campus"),
        ("Where do I go to register for classes?",
         "Academic registration is handled by the Registrar's Office, in Building 1, Ground Floor. Students can also register online through the RSU Student Portal during registration periods.", "registration"),
        ("What are the English language requirements for admission?",
         "IELTS 5.5+ (undergraduate) or 6.0+ (postgraduate); TOEFL iBT 61+ (undergraduate) or 79+ (postgraduate); Duolingo 95+.", "admission"),
        ("How do I apply for on-campus housing?",
         "Housing applications are submitted through the RSU Student Services portal after receiving your official admission letter.", "housing"),
        ("Is there a library on campus?",
         "Yes. The RSU Library is a modern multi-story facility with study rooms, computer workstations, and digital resources. Hours: Mon–Fri 8:00 AM–9:00 PM, Sat–Sun 9:00 AM–5:00 PM.", "campus"),
        ("Is there an IT Help Desk on campus?",
         "Yes. The IT Help Desk is in the RSU Library Building, Ground Floor. They assist with campus Wi-Fi, student email, portal login, and technical support.", "campus"),
        ("What is the attendance policy for students?",
         "Students must attend at least 80% of classes per subject each semester. Below 80% may result in being barred from final exams.", "academics"),
        ("What academic support services are available?",
         "The university offers tutoring centers, a Writing Center, an English Language Resource Center, peer tutoring, and faculty office hours.", "academics"),
        ("How do I apply to University as an international student?",
         "Apply online through the international admissions portal with: application form, transcripts, English test scores, passport copy, and statement of purpose.", "admission"),
    ]
    cur.executemany(
        "INSERT INTO faqs (question, answer, category) VALUES (?,?,?)", data
    )


def _seed_visa_info(cur):
    data = [
        ("Visa type for study",
         "International students need a Non-Immigrant ED visa to study in Thailand. The International Affairs Office provides supporting documents.", "visa"),
        ("ED visa validity",
         "A Non-Immigrant ED visa is usually issued for 90 days and can be extended for 1 year at a time at the Thai Immigration Bureau.", "visa"),
        ("Visa overstay consequences",
         "Overstaying leads to fines of 500 THB/day and possible blacklisting. Contact International Affairs at least 30 days before expiry.", "visa"),
        ("90-Day Reporting overview",
         "Foreigners staying in Thailand continuously for 90+ days must submit a TM47 report to the Immigration Bureau.", "visa"),
        ("90-Day Report deadline",
         "The report is due within 7 days before or after the 90th day since the most recent entry into Thailand.", "visa"),
        ("Documents for 90-Day Report",
         "Original passport, completed TM47 form, copies of photo page, visa page, latest entry/departure stamp, and current Thai address.", "visa"),
        ("Visa extension documents",
         "Passport, TM7 form, passport photos, enrollment certificate, university recommendation letter, student ID copy, and extension fee.", "visa"),
        ("Re-Entry Permit",
         "Students leaving Thailand with a valid visa extension must obtain a Re-Entry Permit before departure, or the extension is cancelled.", "visa"),
        ("University visa support",
         "The International Affairs Office provides enrollment certificates, recommendation letters, reminders, and TM47 form assistance.", "visa"),
        ("Can University file 90-Day Report?",
         "No. The 90-Day Report is a personal legal obligation, but the International Affairs Office can help complete the TM47 form.", "visa"),
    ]
    cur.executemany(
        "INSERT INTO visa_info (title, content, category) VALUES (?,?,?)", data
    )


def _seed_knowledge_base(cur):
    data = [
        ("International student application process",
         "Students apply through the international admissions portal with academic transcripts, passport copy, English proficiency results, and supporting documents.",
         "admission", "admission, application, international student"),
        ("Application deadlines",
         "Two major intakes: Semester 1 starts August (deadline ~May 31), Semester 2 starts January (deadline ~October 31).",
         "admission", "deadline, intake, semester"),
        ("Scholarships for international students",
         "The university offers the RSU International Excellence Scholarship, ASEAN Scholarship, and some program-specific scholarships.",
         "admission", "scholarship, financial support, admission"),
        ("Credit transfer policy",
         "Credit transfers are considered case by case. Submit official transcripts and course syllabi for evaluation by the academic department.",
         "admission", "credit transfer, transcripts, courses"),
        ("On-campus housing overview",
         "The university provides on-campus dormitories for international students with furnished rooms, Wi-Fi, laundry, and 24-hour security.",
         "housing", "housing, dormitory, on-campus"),
        ("Housing costs",
         "Approximate room rates: 4,500–5,500 THB/month for double rooms; 6,000–7,500 THB/month for single rooms.",
         "housing", "housing, dormitory, price"),
        ("Off-campus housing",
         "Students may rent apartments or condos near Rangsit. The International Affairs Office maintains a list of recommended off-campus options.",
         "housing", "off-campus, apartment, condo"),
        ("Student clubs and organizations",
         "Over 100 student clubs including the International Student Club, cultural clubs, sports clubs, academic clubs, and volunteer clubs.",
         "campus", "clubs, student life, activities"),
        ("Sports facilities",
         "Campus includes a swimming pool, fitness center, football/futsal fields, tennis/badminton courts, basketball courts, and running track.",
         "campus", "sports, facilities, gym"),
        ("Healthcare on campus",
         "The campus Health Center provides basic medical services and referrals to the nearby hospital for advanced care.",
         "campus", "health, medical, hospital"),
        ("Campus dining",
         "Dining options include a central food court, international cafe, faculty canteens, convenience stores, coffee shops, and bubble tea outlets.",
         "campus", "food, cafeteria, dining"),
        ("Library services",
         "The RSU Library includes study rooms, digital resources, computer workstations, and access to physical and online academic materials.",
         "campus", "library, study, resources"),
        ("Campus transportation",
         "Students can use shuttle buses, bicycle rentals, golf cart taxis, or walk between buildings.",
         "campus", "transport, shuttle, bicycle"),
        ("International Affairs Office services",
         "Provides visa/immigration support, 90-Day Report reminders, orientation programs, academic referrals, cultural support, and social event coordination.",
         "campus", "international office, services, support"),
        ("Registrar Office",
         "The Registrar's Office handles class registration and student ID card support. Located in Building 1, Ground Floor.",
         "registration", "registrar, registration, student id"),
        ("Subject registration help",
         "Students register classes through the RSU Student Portal during registration periods. In-person help available at the Registrar's Office.",
         "registration", "subjects, registration, portal"),
        ("Attendance policy",
         "Students must attend at least 80% of classes per subject each semester or risk being barred from final exams.",
         "academics", "attendance, class, policy"),
        ("Academic support services",
         "Tutoring centers, Writing Center, English Language Resource Center, peer tutoring, and faculty office hours are available.",
         "academics", "academic support, tutoring, writing"),
        ("Major guidance",
         "Students unsure about their major should speak with an academic advisor and review the course structure provided by their faculty.",
         "academics", "major, advisor, faculty"),
        ("IT Help Desk",
         "Supports campus Wi-Fi, student email, and RSU portal login issues. Located in the Library Building, Ground Floor.",
         "campus", "IT help desk, wifi, portal"),
        ("Medical emergency contacts",
         "For emergencies: Campus Emergency Line, Campus Health Center, nearby hospital, or Thai emergency services (191).",
         "campus", "emergency, hospital, health"),
    ]
    cur.executemany(
        "INSERT INTO knowledge_base (title, content, category, tags) VALUES (?,?,?,?)", data
    )


def _seed_events(cur):
    data = [
        ("International Student Orientation Week",
         "Orientation for new international students including campus tours, immigration/visa briefing, Thai culture introduction, registration support, and social mixer.",
         "2026-08-01", "Main Campus"),
        ("RSU International Cultural Festival",
         "A celebration of global cultures with food, performances, and exhibitions.",
         "2026-03-15", "Campus Event Grounds"),
        ("Loy Krathong Night",
         "Traditional Thai festival with lanterns and krathong floating activities.",
         "2026-11-20", "University Lake Area"),
        ("RSU Sports Day",
         "Inter-faculty sports competitions open to all students.",
         "2026-02-10", "RSU Sports Complex"),
        ("International Food Fair",
         "Student-organized food stalls representing countries from around the world.",
         "2026-09-12", "Central Plaza"),
        ("New Year Countdown Party",
         "Campus-wide New Year celebration with performances and social activities.",
         "2026-12-28", "RSU Sports Complex"),
        ("Songkran Water Festival",
         "Traditional Thai New Year celebration with cultural activities.",
         "2026-04-13", "Main Campus"),
        ("Bangkok City Tour",
         "A city exploration trip organized for new international students each semester.",
         "2026-08-20", "Bangkok"),
        ("Ayutthaya Day Trip",
         "Cultural excursion for students interested in Thai history and heritage.",
         "2026-10-05", "Ayutthaya"),
        ("Thai Culture Workshop",
         "Workshop introducing Thai customs, culture, and student life in Thailand.",
         "2026-08-03", "Building 6 Seminar Room"),
    ]
    cur.executemany(
        "INSERT INTO events (title, description, date, location) VALUES (?,?,?,?)", data
    )


# ─────────────────────────────────────────────────────────
# PYDANTIC SCHEMAS
# ─────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    message: str
    scan_context: Optional[str] = None


class ChatResponse(BaseModel):
    response: str
    source: str
    category: str


class ChatHistoryItem(BaseModel):
    id: int
    user_message: str
    bot_response: str
    source: str
    category: Optional[str]
    created_at: str


class DocumentScanResponse(BaseModel):
    message: str
    document_context: Optional[str] = None


# ─────────────────────────────────────────────────────────
# INTENT DETECTION
# ─────────────────────────────────────────────────────────
INTENT_KEYWORDS = {
    "visa": ["visa", "passport", "immigration", "90-day", "90 day",
             "tm47", "tm7", "re-entry", "reentry", "overstay",
             "renew", "renewal", "extension"],
    "registration": ["register", "registration", "subject", "subjects",
                     "course", "courses", "enroll", "enrollment",
                     "registrar", "student id"],
    "event": ["event", "events", "workshop", "festival", "orientation",
              "activity", "activities", "sports day", "food fair",
              "today", "tomorrow", "this week", "upcoming", "happening"],
    "housing": ["housing", "dorm", "dormitory", "room", "accommodation",
                "rent", "apartment", "condo", "off-campus", "on-campus"],
    "admission": ["admission", "apply", "application", "deadline",
                  "ielts", "toefl", "duolingo", "scholarship", "credit transfer"],
    "academics": ["major", "faculty", "advisor", "attendance", "grade",
                  "gpa", "academic", "exam", "class", "classes", "policy"],
    "campus": ["where", "location", "building", "office", "campus",
               "library", "it help desk", "health center", "transport",
               "international office"],
    "finance": ["tuition", "payment", "installment", "cost",
                "living cost", "expenses", "financial"],
}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower().strip())


def detect_intent(message: str, scan_context: Optional[str] = None) -> str:
    msg = _normalize(message)
    scores = {intent: sum(1 for kw in kws if kw in msg)
              for intent, kws in INTENT_KEYWORDS.items()}
    best   = max(scores, key=scores.get)
    score  = scores[best]
    if score == 0:
        return scan_context if scan_context in {"visa", "registration"} else "general"
    return best


# ─────────────────────────────────────────────────────────
# RETRIEVAL HELPERS
# ─────────────────────────────────────────────────────────
STOPWORDS = {
    "what", "how", "is", "are", "the", "a", "an", "do", "i", "to", "for",
    "in", "on", "at", "of", "my", "this", "that", "can", "where", "when",
    "me", "about", "tell", "please", "help", "with", "and",
}
SYNONYMS = {
    "dorm": ["housing", "dormitory", "room", "accommodation"],
    "housing": ["dorm", "dormitory", "room", "accommodation"],
    "visa": ["immigration", "renewal", "passport", "re-entry"],
    "register": ["registration", "subjects", "course", "registrar", "enrollment"],
    "registration": ["register", "subjects", "course", "registrar", "enrollment"],
    "cost": ["price", "fee", "fees", "expenses", "payment"],
    "apply": ["application", "admission"],
    "tuition": ["payment", "fees", "finance"],
    "event": ["events", "activity", "activities", "festival", "orientation"],
    "events": ["event", "activity", "activities", "festival", "orientation"],
}


def _keywords(message: str) -> list[str]:
    words = [w.strip(".,?!:;()[]{}\"'")
             for w in _normalize(message).split()
             if len(w) > 1 and w not in STOPWORDS]
    expanded = set(words)
    for w in list(expanded):
        if w in SYNONYMS:
            expanded.update(SYNONYMS[w])
    return list(expanded)


def _score_text(text: str, keywords: list[str]) -> int:
    t = _normalize(text)
    return sum(1 for kw in keywords if kw in t)


def _score_faq(row: sqlite3.Row, keywords: list[str], category: str) -> int:
    q = _normalize(row["question"] or "")
    a = _normalize(row["answer"] or "")
    c = _normalize(row["category"] or "")
    score = sum(3 for kw in keywords if kw in q) + \
            sum(2 for kw in keywords if kw in a) + \
            sum(2 for kw in keywords if kw in c)
    if category and c == _normalize(category):
        score += 4
    return score


def find_faq_answer(message: str, category: str) -> Optional[dict]:
    keywords = _keywords(message)
    if not keywords:
        return None
    conn  = get_conn()
    query = "SELECT * FROM faqs"
    args  = []
    if category in {"visa", "event", "registration", "academics",
                    "campus", "housing", "admission", "finance"}:
        query += " WHERE category=?"
        args.append(category)
    faqs = conn.execute(query, args).fetchall()
    conn.close()
    if not faqs:
        return None
    best, best_score = None, 0
    for faq in faqs:
        s = _score_faq(faq, keywords, category)
        if s > best_score:
            best_score, best = s, faq
    return dict(best) if best and best_score >= 2 else None


def search_faqs(message: str, category: Optional[str] = None, limit: int = 3) -> list[dict]:
    keywords = _keywords(message)
    conn     = get_conn()
    faqs     = conn.execute("SELECT * FROM faqs").fetchall()
    conn.close()
    ranked = sorted(
        [{"question": f["question"], "answer": f["answer"],
          "category": f["category"],
          "score": _score_faq(f, keywords, category or "")}
         for f in faqs if _score_faq(f, keywords, category or "") > 0],
        key=lambda x: x["score"], reverse=True
    )
    return ranked[:limit]


def get_visa_context(message: str = "") -> str:
    keywords = _keywords(message)
    conn     = get_conn()
    items    = conn.execute("SELECT * FROM visa_info").fetchall()
    conn.close()
    if not items:
        return ""
    scored = sorted(
        [(max(0, _score_text(f"{i['title']} {i['content']}", keywords) +
              (2 if "visa" in _normalize(f"{i['title']} {i['content']}") else 0)), i)
         for i in items],
        key=lambda x: x[0], reverse=True
    )
    top = [i for s, i in scored[:5] if s > 0] or [i for _, i in scored[:5]]
    return "\n".join(f"{i['title']}: {i['content']}" for i in top)


def get_event_context(message: str = "") -> str:
    keywords = _keywords(message)
    conn     = get_conn()
    items    = conn.execute("SELECT * FROM events").fetchall()
    conn.close()
    if not items:
        return ""
    scored = sorted(
        [(_score_text(f"{i['title']} {i['description']} {i['location']} {i['date']}", keywords), i)
         for i in items],
        key=lambda x: x[0], reverse=True
    )
    top = [i for s, i in scored[:5] if s > 0] or [i for _, i in scored[:5]]
    return "\n".join(
        f"Event: {i['title']} | Date: {i['date']} | Location: {i['location']} | {i['description']}"
        for i in top
    )


def get_knowledge_context(category: str, message: str = "") -> str:
    keywords = _keywords(message)
    cat_map  = {
        "registration": ["registration"],
        "academics":    ["academics", "admission"],
        "campus":       ["campus"],
        "housing":      ["housing"],
        "admission":    ["admission"],
        "finance":      ["finance"],
    }
    cats = cat_map.get(category, [category])
    conn = get_conn()
    placeholders = ",".join("?" * len(cats))
    items = conn.execute(
        f"SELECT * FROM knowledge_base WHERE category IN ({placeholders})", cats
    ).fetchall()
    conn.close()
    if not items:
        return ""
    scored = sorted(
        [(_score_text(f"{i['title']} {i['content']} {i['tags'] or ''} {i['category']}", keywords) +
          (3 if _normalize(i["category"]) == _normalize(category) else 0), i)
         for i in items],
        key=lambda x: x[0], reverse=True
    )
    top = [i for s, i in scored[:5] if s > 0] or [i for _, i in scored[:5]]
    return "\n".join(f"{i['title']}: {i['content']}" for i in top)


def get_recent_chat_context(limit: int = 3) -> str:
    conn  = get_conn()
    rows  = conn.execute(
        "SELECT user_message, bot_response FROM chat_history ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    if not rows:
        return ""
    lines = []
    for r in reversed(rows):
        lines.append(f"User: {r['user_message']}")
        lines.append(f"Assistant: {r['bot_response']}")
    return "\n".join(lines)


def save_chat(user_message: str, bot_response: str, source: str, category: str):
    conn = get_conn()
    conn.execute(
        "INSERT INTO chat_history (user_message, bot_response, source, category) VALUES (?,?,?,?)",
        (user_message, bot_response, source, category)
    )
    conn.commit()
    conn.close()


# ─────────────────────────────────────────────────────────
# GEMINI
# ─────────────────────────────────────────────────────────
def _build_prompt(user_message: str, category: str, context: str) -> str:
    return f"""You are a university student assistant for Rangsit University (RSU), Thailand.

Your role is to help students with: visa, registration, admission, housing, campus services, events, academics, and finance.

IMPORTANT RULES:
1. Use the provided context FIRST.
2. Do NOT make up information that is not in the context.
3. If context is incomplete, say: "You may need to confirm this with the university office."
4. Stay within student support topics.
5. Keep answers clear, simple, and helpful (3–5 sentences).
6. Be polite and practical. Add one helpful next step if useful.

Detected category: {category}

Context:
{context if context else "No reliable context available."}

Student question: {user_message}
"""


def call_gemini(user_message: str, category: str, context: str) -> str:
    try:
        prompt   = _build_prompt(user_message, category, context[:3000])
        response = _gemini_model.generate_content(prompt)
        text     = (getattr(response, "text", "") or "").strip()
        return text if text else ""
    except Exception as e:
        print("Gemini error:", e)
        return ""


def fallback_message(category: str) -> str:
    msgs = {
        "visa":         "I could not fully confirm the visa details right now. Please check with the International Affairs Office.",
        "registration": "I could not confirm the registration details right now. Please contact the Registrar's Office.",
        "housing":      "I could not find exact housing details right now. Please check with the university housing office.",
        "event":        "I could not confirm event details right now. Please check the university event announcements.",
    }
    return msgs.get(category,
        "I could not find a reliable answer right now. Please check with the university support office.")


def add_tip(response: str, category: str) -> str:
    tips = {
        "visa":         "Tip: Contact the International Affairs Office early to avoid visa problems.",
        "registration": "Tip: Check deadlines carefully on the registrar system.",
        "event":        "Tip: Join early — popular events fill quickly.",
        "housing":      "Tip: Apply early — housing space can be limited.",
    }
    tip = tips.get(category)
    if not tip or tip.lower() in response.lower():
        return response
    return f"{response}\n\n{tip}"


# ─────────────────────────────────────────────────────────
# DOCUMENT SCAN HELPERS
# ─────────────────────────────────────────────────────────
VISA_KW = {
    "visa": 4, "passport": 3, "immigration": 3, "permit": 2,
    "student visa": 5, "non-immigrant": 4, "embassy": 2, "entry": 2,
    "re-entry": 3, "reentry": 3, "renewal": 2, "extension": 2,
    "tm47": 5, "tm7": 5, "expiry date": 2, "date of birth": 2,
    "nationality": 2, "passport no": 3,
}
REG_KW = {
    "registration": 4, "register": 3, "registrar": 4, "enrollment": 4,
    "student id": 3, "student number": 3, "semester": 3, "academic year": 3,
    "course": 2, "course code": 3, "subject": 2, "subjects": 2,
    "faculty": 2, "department": 2, "credits": 2, "tuition": 2, "university": 2,
}


def _kw_score(text: str, kw_dict: dict) -> int:
    t = _normalize(text)
    return sum(w for phrase, w in kw_dict.items() if phrase in t)


def _classify_doc_text(text: str):
    t = _normalize(text)
    vs = _kw_score(t, VISA_KW)
    rs = _kw_score(t, REG_KW)
    if "passport" in t and "visa" in t:     vs += 3
    if "student id" in t and "semester" in t: rs += 3
    if "registrar" in t and "registration" in t: rs += 3
    if vs >= rs and vs >= 5:  return "visa",         vs, rs
    if rs > vs  and rs >= 5:  return "registration", vs, rs
    return "unclear", vs, rs


def _parse_gemini_label(raw: str) -> str:
    r = (raw or "").strip().lower()
    if "visa" in r:         return "visa"
    if "registration" in r: return "registration"
    return "unclear"


def _gemini_classify_text(text: str) -> str:
    try:
        prompt = f"""You are a university student assistant.
Identify whether this document is mainly: visa-related, registration-related, or unclear.
Reply with ONE word only: visa / registration / unclear

Document text:
{text[:4000]}"""
        resp = _gemini_model.generate_content(prompt)
        return _parse_gemini_label(getattr(resp, "text", "") or "")
    except Exception:
        return "unclear"


def _gemini_classify_image(image) -> str:
    try:
        prompt = """You are a university student assistant.
Identify whether this uploaded document image is mainly: visa-related, registration-related, or unclear.
Reply with ONE word only: visa / registration / unclear"""
        resp = _gemini_model.generate_content([prompt, image])
        return _parse_gemini_label(getattr(resp, "text", "") or "")
    except Exception:
        return "unclear"


def _build_scan_message(doc_type: str, has_text: bool) -> str:
    if doc_type == "visa":
        return "The document looks like a visa-related document. I can see passport, immigration, or visa details."
    if doc_type == "registration":
        return "The document looks like a registration-related document. I can see academic or enrollment information."
    if has_text:
        return "I found some readable text but could not clearly determine whether it is a visa or registration document."
    return "I could not read enough information from the file. Please upload a clearer image or document."


def _extract_pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join(
            (p.extract_text() or "") for p in reader.pages[:10]
        ).strip()
    except Exception:
        return ""


def _extract_docx_text(data: bytes) -> str:
    try:
        from docx import Document
        doc = Document(io.BytesIO(data))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip()).strip()
    except Exception:
        return ""


def _extract_txt_text(data: bytes) -> str:
    for enc in ["utf-8", "utf-8-sig", "latin-1"]:
        try:
            return data.decode(enc).strip()
        except Exception:
            pass
    return ""


def _try_ocr(data: bytes) -> str:
    tmp = None
    try:
        from rapidocr_onnxruntime import RapidOCR
        from PIL import Image, ImageOps
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
        max_side = 1600
        w, h = img.size
        if max(w, h) > max_side:
            scale = max_side / max(w, h)
            img   = img.resize((int(w * scale), int(h * scale)))
        with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as f:
            tmp = f.name
            img.save(tmp, "JPEG")
        engine = RapidOCR()
        result, _ = engine(tmp)
        return "\n".join(str(item[1]) for item in (result or []) if len(item) > 1 and item[1]).strip()
    except Exception as e:
        print("OCR error:", e)
        return ""
    finally:
        if tmp and os.path.exists(tmp):
            try: os.remove(tmp)
            except: pass


def analyze_uploaded_document(file_bytes: bytes, filename: str, content_type: Optional[str]) -> dict:
    lower   = (filename or "").lower()
    ctype   = content_type or ""
    is_img  = ctype in {"image/jpeg","image/png","image/webp"} or \
              lower.endswith((".jpg",".jpeg",".png",".webp"))
    is_pdf  = ctype == "application/pdf"  or lower.endswith(".pdf")
    is_docx = "wordprocessingml" in ctype or lower.endswith(".docx")
    is_txt  = ctype == "text/plain"       or lower.endswith(".txt")

    if is_img:
        text = _try_ocr(file_bytes)
        if text:
            doc_type, vs, rs = _classify_doc_text(text)
            if max(vs, rs) < 5 or abs(vs - rs) <= 1:
                lbl = _gemini_classify_text(text)
                if lbl in {"visa","registration"}: doc_type = lbl
        else:
            try:
                from PIL import Image, ImageOps
                img = Image.open(io.BytesIO(file_bytes))
                img = ImageOps.exif_transpose(img).convert("RGB")
                doc_type = _gemini_classify_image(img)
            except Exception:
                doc_type = "unclear"
        return {"message": _build_scan_message(doc_type, bool(text)),
                "document_context": doc_type if doc_type in {"visa","registration"} else None}

    text = ""
    if is_pdf:   text = _extract_pdf_text(file_bytes)
    elif is_docx: text = _extract_docx_text(file_bytes)
    elif is_txt:  text = _extract_txt_text(file_bytes)

    if not text.strip():
        return {"message": "I could not read any useful text from this file. Please upload a clearer document.",
                "document_context": None}

    doc_type, vs, rs = _classify_doc_text(text)
    if max(vs, rs) < 5 or abs(vs - rs) <= 1:
        lbl = _gemini_classify_text(text)
        if lbl in {"visa","registration"}: doc_type = lbl

    return {"message": _build_scan_message(doc_type, True),
            "document_context": doc_type if doc_type in {"visa","registration"} else None}


# ─────────────────────────────────────────────────────────
# FASTAPI APP
# ─────────────────────────────────────────────────────────
app = FastAPI(
    title="RSU Link AI Backend",
    description="AI chat + document scan for RSU Link",
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    init_db()
    print("\n" + "="*55)
    print("  RSU Link AI Backend  (FastAPI + SQLite)")
    print("="*55)
    print("  POST /chat/            — AI chat")
    print("  GET  /chat/history     — chat history")
    print("  GET  /chat/suggestions — suggested questions")
    print("  POST /vision/scan      — document scan")
    print("="*55)
    print("  Running at  http://127.0.0.1:5001")
    print("="*55 + "\n")


@app.get("/")
def root():
    return {"status": "RSU Link AI Backend running",
            "time": datetime.now(timezone.utc).isoformat()}


# ── CHAT ──────────────────────────────────────────────────
@app.post("/chat/", response_model=ChatResponse)
def chat(req: ChatRequest):
    category = detect_intent(req.message, req.scan_context)

    # 1) Strong FAQ match
    faq = find_faq_answer(req.message, category)
    if faq:
        answer = add_tip(faq["answer"], category)
        save_chat(req.message, answer, "faq", category)
        return ChatResponse(response=answer, source="faq", category=category)

    # 2) Build context for Gemini
    parts       = []
    ranked_faqs = search_faqs(req.message, category=category, limit=3)
    if ranked_faqs:
        parts.append("Relevant FAQs:\n" +
                     "\n".join(f"Q: {f['question']}\nA: {f['answer']}" for f in ranked_faqs))
    if category == "visa":
        ctx = get_visa_context(req.message)
        if ctx: parts.append("Visa Information:\n" + ctx)
    elif category == "event":
        ctx = get_event_context(req.message)
        if ctx: parts.append("Event Information:\n" + ctx)
    elif category in {"registration","academics","campus","housing","admission","finance"}:
        ctx = get_knowledge_context(category, req.message)
        if ctx: parts.append("Knowledge Base:\n" + ctx)

    recent = get_recent_chat_context()
    if recent: parts.append("Recent Conversation:\n" + recent)

    full_context = "\n\n".join(parts).strip()

    # 3) Gemini if context exists
    if full_context:
        gemini_answer = call_gemini(req.message, category, full_context)
        if gemini_answer:
            answer = add_tip(gemini_answer, category)
            save_chat(req.message, answer, "gemini", category)
            return ChatResponse(response=answer, source="gemini", category=category)

    # 4) Safe fallback
    answer = add_tip(fallback_message(category), category)
    save_chat(req.message, answer, "fallback", category)
    return ChatResponse(response=answer, source="fallback", category=category)


@app.get("/chat/history", response_model=list[ChatHistoryItem])
def get_history():
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM chat_history ORDER BY id DESC LIMIT 50"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/chat/suggestions")
def suggestions():
    return {"suggestions": [
        "How do I renew my visa?",
        "What is 90-day reporting?",
        "How do I register my subjects?",
        "How do I apply for on-campus housing?",
        "Where is the international office?",
        "What events are happening this week?",
        "What are the English language requirements?",
        "How do I apply for a scholarship?",
    ]}


# ── DOCUMENT SCAN ─────────────────────────────────────────
ALLOWED_TYPES = {
    "image/jpeg", "image/png", "image/webp",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
}
ALLOWED_EXTS = {".jpg",".jpeg",".png",".webp",".pdf",".docx",".txt"}


@app.post("/vision/scan", response_model=DocumentScanResponse)
async def scan_document(file: UploadFile = File(...)):
    fname  = file.filename or ""
    ctype  = file.content_type or ""
    allowed = ctype in ALLOWED_TYPES or any(fname.lower().endswith(e) for e in ALLOWED_EXTS)
    if not allowed:
        raise HTTPException(400, "Supported types: JPG, PNG, WEBP, PDF, DOCX, TXT")

    data = await file.read()
    if not data:
        raise HTTPException(400, "Uploaded file is empty")

    try:
        result = analyze_uploaded_document(data, fname, ctype)
        return DocumentScanResponse(**result)
    except Exception as e:
        raise HTTPException(500, f"Document scanning failed: {e}")


# ─────────────────────────────────────────────────────────
# RUN DIRECTLY
# ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("ai_backend:app", host="0.0.0.0", port=5001, reload=True)
