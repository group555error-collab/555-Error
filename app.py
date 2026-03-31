"""
RSU Link — Flask Backend
Handles: Object Detection, Data Visualization API, NLP Chatbot
Run:  python app.py
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import base64, io, os, time, random
from datetime import datetime, timedelta

app = Flask(__name__)
CORS(app)  # Allow your HTML frontend to call this backend

# ─────────────────────────────────────────────────────────────
# ROOT
# ─────────────────────────────────────────────────────────────
@app.route('/')
def home():
    return jsonify({"status": "RSU Link backend is running!", "time": str(datetime.now())})


# ═════════════════════════════════════════════════════════════
# 1.  OBJECT DETECTION  (YOLO via ultralytics)
# ═════════════════════════════════════════════════════════════
@app.route('/api/detect', methods=['POST'])
def detect():
    """
    Accepts: JSON { "image": "<base64 string>" }
    Returns: JSON { "detections": [...], "count": N, "inference_ms": N }
    """
    try:
        from ultralytics import YOLO
        import numpy as np
        from PIL import Image

        data = request.get_json()
        if not data or 'image' not in data:
            return jsonify({"error": "No image provided"}), 400

        # Decode base64 → PIL image
        img_bytes = base64.b64decode(data['image'].split(',')[-1])
        image = Image.open(io.BytesIO(img_bytes)).convert('RGB')

        # Load model (cached after first load)
        if not hasattr(app, '_yolo'):
            app._yolo = YOLO('yolov8n.pt')   # downloads ~6 MB on first run

        t0 = time.time()
        results = app._yolo(image, conf=0.40)[0]
        ms = round((time.time() - t0) * 1000)

        detections = []
        for box in results.boxes:
            label = results.names[int(box.cls)]
            conf  = round(float(box.conf), 2)
            x1, y1, x2, y2 = [round(float(v)) for v in box.xyxy[0]]
            detections.append({
                "label": label,
                "confidence": conf,
                "box": {"x1": x1, "y1": y1, "x2": x2, "y2": y2}
            })

        return jsonify({
            "detections":    detections,
            "count":         len(detections),
            "inference_ms":  ms
        })

    except ImportError:
        return jsonify({"error": "ultralytics not installed. Run: pip install ultralytics"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ═════════════════════════════════════════════════════════════
# 2.  DATA VISUALIZATION  API
# ═════════════════════════════════════════════════════════════

@app.route('/api/stats/events', methods=['GET'])
def stats_events():
    """Event attendance stats — replace with real Firestore data later."""
    categories = ['Academic', 'Social', 'Sports', 'Arts', 'Career', 'Wellness']
    data = [
        {
            "category":  cat,
            "events":    random.randint(3, 20),
            "attending": random.randint(20, 300),
            "interested": random.randint(50, 500),
        }
        for cat in categories
    ]
    return jsonify({"stats": data, "generated": str(datetime.now())})


@app.route('/api/stats/users', methods=['GET'])
def stats_users():
    """User growth over the last 7 days."""
    today = datetime.now()
    data = [
        {
            "date":     (today - timedelta(days=6 - i)).strftime('%b %d'),
            "signups":  random.randint(5, 40),
            "active":   random.randint(30, 200),
        }
        for i in range(7)
    ]
    return jsonify({"growth": data})


@app.route('/api/stats/detections', methods=['GET'])
def stats_detections():
    """Object detection summary — shows what the camera has spotted."""
    labels = ['person', 'chair', 'laptop', 'bottle', 'cup', 'book', 'phone', 'bag']
    data = [
        {"label": lbl, "count": random.randint(1, 80)}
        for lbl in labels
    ]
    data.sort(key=lambda x: x['count'], reverse=True)
    return jsonify({"detections": data})


@app.route('/api/stats/summary', methods=['GET'])
def stats_summary():
    """Dashboard summary numbers."""
    return jsonify({
        "total_users":    random.randint(800, 1200),
        "active_today":   random.randint(100, 400),
        "total_events":   random.randint(30, 80),
        "upcoming_events": random.randint(5, 15),
        "messages_today": random.randint(200, 800),
    })


# ═════════════════════════════════════════════════════════════
# 3.  NLP CHATBOT  (Claude API)
# ═════════════════════════════════════════════════════════════
@app.route('/api/chat', methods=['POST'])
def chat():
    """
    Accepts: JSON { "message": "...", "history": [...] }
    Returns: JSON { "reply": "..." }
    Uses Claude API via anthropic SDK.
    """
    try:
        import anthropic

        data    = request.get_json()
        message = data.get('message', '').strip()
        history = data.get('history', [])  # [{"role":"user","content":"..."}, ...]

        if not message:
            return jsonify({"error": "No message provided"}), 400

        api_key = os.environ.get('ANTHROPIC_API_KEY')
        if not api_key:
            return jsonify({"error": "ANTHROPIC_API_KEY not set in environment"}), 500

        client = anthropic.Anthropic(api_key=api_key)

        # Build messages (keep last 10 turns for context)
        messages = history[-10:] + [{"role": "user", "content": message}]

        response = client.messages.create(
            model      = "claude-opus-4-5",
            max_tokens = 512,
            system     = (
                "You are RSU Assistant, a friendly AI for Rangsit University students. "
                "Help with campus events, study questions, food info, schedules, and general chat. "
                "Keep replies concise and friendly. Use emojis occasionally."
            ),
            messages   = messages
        )

        reply = response.content[0].text
        return jsonify({"reply": reply})

    except ImportError:
        return jsonify({"error": "anthropic not installed. Run: pip install anthropic"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ═════════════════════════════════════════════════════════════
# RUN
# ═════════════════════════════════════════════════════════════
if __name__ == '__main__':
    print("\n✅ RSU Link backend starting...")
    print("   Object Detection → POST /api/detect")
    print("   Event Stats      → GET  /api/stats/events")
    print("   User Stats       → GET  /api/stats/users")
    print("   Detection Stats  → GET  /api/stats/detections")
    print("   Dashboard Summary→ GET  /api/stats/summary")
    print("   NLP Chatbot      → POST /api/chat")
    print("\n   Running on http://127.0.0.1:5000\n")
    app.run(debug=True, port=5000)
