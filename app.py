import os, json, uuid, secrets, click
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from flask import Flask, request, session, jsonify, render_template, abort, Response
from werkzeug.security import check_password_hash
from xml.sax.saxutils import escape
from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).parent
UPLOADS = ROOT / "static" / "uploads"
ALLOWED = {".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm", ".pdf"}

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    SQLALCHEMY_DATABASE_URI=os.environ["DATABASE_URL"],
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("HTTPS") == "1",
    MAX_CONTENT_LENGTH=200 * 1024 * 1024,
    PERMANENT_SESSION_LIFETIME=timedelta(days=14),
    WTF_CSRF_CHECK_DEFAULT=False,
    RATELIMIT_STORAGE_URI=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 280},
)
from extensions import db, migrate, csrf, limiter, oauth
for extension in (db, csrf, limiter, oauth):
    extension.init_app(app)
migrate.init_app(app, db)
if os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"):
    oauth.register("google", client_id=os.environ["GOOGLE_CLIENT_ID"], client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
                   server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
                   client_kwargs={"scope": "openid email profile"})
from models import User, Content, Inquiry, Portfolio
from auth import auth, is_super_admin, current_user
app.register_blueprint(auth)
from portfolios import pf, public, normalize
app.register_blueprint(pf)
from superadmin import sa
app.register_blueprint(sa)
BRAND = os.getenv("BRAND_NAME", "FrameFolio")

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
        if not (session.get("admin") or is_super_admin()):
            abort(401)
        # A custom header blocks cross-site form posts.
        if request.method != "GET" and request.headers.get("X-Admin") != "1":
            abort(403)
        return view(*args, **kwargs)
    return wrapped

@app.get("/")
def home():
    return render_template("landing.html", user=current_user(), brand=BRAND)

@app.get("/sitemap.xml")
def sitemap():
    base_url = "https://framefolio.kz.ci"

    # Include the public homepage.
    urls = [
        f"""<url>
            <loc>{base_url}/</loc>
        </url>"""
    ]

    # Find published portfolios belonging to active users.
    portfolios = (
        db.session.query(User.username, Portfolio.updated_at)
        .join(Portfolio, Portfolio.user_id == User.id)
        .filter(
            Portfolio.published.is_(True),
            User.is_active.is_(True)
        )
        .all()
    )

    for username, updated_at in portfolios:
        portfolio_url = escape(
            f"{base_url}/portfolio/{username}"
        )

        lastmod = ""
        if updated_at:
            lastmod = f"<lastmod>{updated_at.date().isoformat()}</lastmod>"

        urls.append(f"""
        <url>
            <loc>{portfolio_url}</loc>
            {lastmod}
        </url>
        """)

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        {''.join(urls)}
    </urlset>"""

    return Response(xml, mimetype="application/xml")

@app.get("/robots.txt")
def robots():
    content = """User-agent: *
Allow: /

Disallow: /admin
Disallow: /superadmin
Disallow: /dashboard
Disallow: /account
Disallow: /auth/
Disallow: /api/

Sitemap: https://framefolio.kz.ci/sitemap.xml
"""
    return Response(content, mimetype="text/plain")

@app.get("/original")
def original():
    return render_template("index.html")

@app.get("/admin")
def admin():
    return render_template("admin.html")

@app.get("/api/portfolio")
def portfolio():
    return jsonify(content())

@app.post("/api/inquiries")
@limiter.limit("20 per hour")
def create_inquiry():
    data = request.get_json(silent=True) or {}
    limits = {"name": 100, "email": 200, "projectType": 100, "budget": 50, "message": 5000}
    clean = {k: str(data.get(k, "")).strip()[:n] for k, n in limits.items()}
    if not clean["name"] or "@" not in clean["email"] or not clean["message"]:
        abort(400)
    clean["project_type"] = clean.pop("projectType")
    slug = str(data.get("slug", "")).strip().lower()
    owner = public(slug)[0] if slug else None  # 404 unless that portfolio is available
    db.session.add(Inquiry(**clean, user_id=owner.id if owner else None))
    db.session.commit()
    return {"ok": True}, 201

@app.post("/api/login")
@limiter.limit("10 per minute")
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
    data = normalize(data)
    for key in shape:
        db.session.merge(Content(key=key, value=data[key]))
    db.session.commit()
    return {"ok": True}

@app.post("/api/admin/upload")
@admin_only
def upload():
    file = request.files.get("file")
    ext = Path(file.filename).suffix.lower() if file else ""
    if ext not in ALLOWED:
        abort(400)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + ext
    file.save(UPLOADS / name)
    return {"url": f"/static/uploads/{name}"}

@app.delete("/api/admin/inquiries/<int:item_id>")
@admin_only
def delete_inquiry(item_id):
    db.session.delete(db.get_or_404(Inquiry, item_id))
    db.session.commit()
    return {"ok": True}

@app.cli.command("migrate-admin")
@click.option("--email", prompt=True)
@click.option("--username", default="admin")
def migrate_admin(email, username):
    """Turn the existing single admin into the Super Admin user (same password)."""
    email = email.strip().lower()
    if User.query.filter_by(role="super_admin").first():
        print("A Super Admin already exists. Nothing changed.")
        return
    db.session.add(User(email=email, username=username, full_name="Administrator",
                        role="super_admin", email_verified=True,
                        password_hash=os.environ["ADMIN_PASSWORD_HASH"]))
    db.session.commit()
    print(f"Super Admin created: {email} (sign in with your existing admin password).")

@app.cli.command("migrate-content")
def migrate_content():
    """Copy the original single-owner portfolio into the Super Admin's own portfolio."""
    admin = User.query.filter_by(role="super_admin").first()
    if not admin:
        print("Run migrate-admin first.")
    elif db.session.get(Portfolio, admin.id):
        print("The Super Admin already has a portfolio. Nothing changed.")
    else:
        old = {row.key: row.value for row in Content.query.all()}
        db.session.add(Portfolio(user_id=admin.id, data={**seed(), **old}, published=True))
        db.session.commit()
        print(f"Copied your current portfolio to /portfolio/{admin.username}")