import os, json, uuid, secrets
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from flask import Flask, request, session, jsonify, render_template, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash
from dotenv import load_dotenv
import cloudinary
from cloudinary import uploader
import time
from cloudinary.utils import api_sign_request
load_dotenv()
cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True
)
ROOT = Path(__file__).parent
UPLOADS = ROOT / "static" / "uploads"
ALLOWED = {".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm", ".pdf"}

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    SQLALCHEMY_DATABASE_URI=os.environ["DATABASE_URL"],
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=os.getenv("HTTPS") == "1",
    MAX_CONTENT_LENGTH=200 * 1024 * 1024,
)
db = SQLAlchemy(app)

class Content(db.Model):
    key = db.Column(db.String(40), primary_key=True)
    value = db.Column(db.JSON, nullable=False)

class Inquiry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(200), nullable=False)
    project_type = db.Column(db.String(100))
    budget = db.Column(db.String(50))
    message = db.Column(db.Text, nullable=False)
    created = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

def seed():
    return json.loads((ROOT / "seed.json").read_text())

@app.cli.command("init-db")
def init_db():
    db.create_all()
    for key, value in seed().items():
        if not db.session.get(Content, key):
            db.session.add(Content(key=key, value=value))
    db.session.commit()
    print("Database ready.")

def content():
    return {row.key: row.value for row in Content.query.all()}

def admin_only(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            abort(401)
        # A custom header blocks cross-site form posts.
        if request.method != "GET" and request.headers.get("X-Admin") != "1":
            abort(403)
        return view(*args, **kwargs)
    return wrapped

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/admin")
def admin():
    return render_template("admin.html")

@app.get("/api/portfolio")
def portfolio():
    return jsonify(content())

@app.post("/api/inquiries")
def create_inquiry():
    data = request.get_json(silent=True) or {}
    limits = {"name": 100, "email": 200, "projectType": 100, "budget": 50, "message": 5000}
    clean = {k: str(data.get(k, "")).strip()[:n] for k, n in limits.items()}
    if not clean["name"] or "@" not in clean["email"] or not clean["message"]:
        abort(400)
    clean["project_type"] = clean.pop("projectType")
    db.session.add(Inquiry(**clean))
    db.session.commit()
    return {"ok": True}, 201

@app.post("/api/login")
def login():
    password = str((request.get_json(silent=True) or {}).get("password", ""))
    if not check_password_hash(os.environ["ADMIN_PASSWORD_HASH"], password):
        abort(401)
    session["admin"] = True
    return {"ok": True}

@app.post("/api/logout")
@admin_only
def logout():
    session.clear()
    return {"ok": True}

@app.get("/api/admin")
@admin_only
def admin_data():
    rows = Inquiry.query.order_by(Inquiry.created.desc()).all()
    return {"content": content(), "template": seed(), "inquiries": [
        {"id": r.id, "name": r.name, "email": r.email, "type": r.project_type,
         "budget": r.budget, "message": r.message, "date": r.created.isoformat()} for r in rows]}

@app.put("/api/admin/content")
@admin_only
def save_content():
    data, shape = request.get_json(silent=True), seed()
    if not isinstance(data, dict) or any(type(data.get(k)) is not type(v) for k, v in shape.items()):
        abort(400)
    for key in shape:
        db.session.merge(Content(key=key, value=data[key]))
    db.session.commit()
    return {"ok": True}
@app.post("/api/admin/video-signature")
@admin_only
def video_signature():
    timestamp = int(time.time())

    params = {
        "timestamp": timestamp,
        "folder": "portfolio"
    }

    signature = api_sign_request(
        params,
        os.getenv("CLOUDINARY_API_SECRET")
    )

    return jsonify({
        "signature": signature,
        "timestamp": timestamp,
        "folder": "portfolio",
        "api_key": os.getenv("CLOUDINARY_API_KEY"),
        "cloud_name": os.getenv("CLOUDINARY_CLOUD_NAME")
    })
@app.post("/api/admin/upload")
@admin_only
def upload():
    file = request.files.get("file")

    if not file or not file.filename:
        abort(400, "No file selected.")

    ext = Path(file.filename).suffix.lower()

    if ext not in ALLOWED:
        abort(400, "File type not allowed.")

    try:
        # Images and videos use different Cloudinary resource types.
        if ext in {".mp4", ".webm"}:
            result = uploader.upload_large(
                file.stream,
                resource_type="video",
                folder="portfolio",
                chunk_size=6_000_000
            )
        else:
            result = uploader.upload(
                file.stream,
                resource_type="image",
                folder="portfolio"
            )

        return jsonify({
            "url": result["secure_url"]
        })

    except Exception:
        app.logger.exception("Cloudinary upload failed")
        return jsonify({
            "error": "Upload failed. Please try again."
        }), 500

@app.delete("/api/admin/inquiries/<int:item_id>")
@admin_only
def delete_inquiry(item_id):
    db.session.delete(db.get_or_404(Inquiry, item_id))
    db.session.commit()
    return {"ok": True}
