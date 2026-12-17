import json, re, uuid
from functools import wraps
from pathlib import Path
from flask import Blueprint, render_template, request, jsonify, abort
from sqlalchemy import func
from extensions import db, limiter
from models import User, Portfolio, Media, Inquiry
from auth import current_user, login_required

pf = Blueprint("pf", __name__)
ROOT = Path(__file__).parent
UPLOADS = ROOT / "static" / "uploads"
SEED = json.loads((ROOT / "seed.json").read_text())
STORAGE_MB = 200  # Free plan allowance; real plans arrive in Phase 7
MAX_MB = {".jpg": 10, ".jpeg": 10, ".png": 10, ".webp": 10, ".pdf": 10, ".mp4": 100, ".webm": 100}
MAGIC = {".jpg": (0, b"\xff\xd8"), ".jpeg": (0, b"\xff\xd8"), ".png": (0, b"\x89PNG"), ".webp": (8, b"WEBP"),
         ".pdf": (0, b"%PDF"), ".mp4": (4, b"ftyp"), ".webm": (0, b"\x1a\x45\xdf\xa3")}
URL_OK = re.compile(r"^(https?://|mailto:|tel:|/static/uploads/|#|$)", re.I)
COLOR_OK = re.compile(r"^(#[0-9a-fA-F]{6})?$")
URL_KEYS = {"url", "photo", "cvUrl", "reelUrl", "thumbnail", "video"}

DRIVE_HOST = re.compile(r"^https?://(?:drive|docs)\.google\.com/", re.I)
DRIVE_ID = re.compile(r"/file/d/([\w-]{10,})|[?&]id=([\w-]{10,})", re.I)
YT_HOST = re.compile(r"^https?://(?:(?:www|m|music)\.)?(?:youtube(?:-nocookie)?\.com|youtu\.be)/", re.I)
YT_ID = re.compile(r"(?:youtu\.be/|/(?:shorts|embed|live)/|[?&]v=)([\w-]{11})(?![\w-])", re.I)
MEDIA_KEYS = {"video", "reelUrl", "thumbnail", "photo"}

def normalize(value, key=None):
    """Store Google Drive and YouTube video links in one canonical form. Folder, playlist and channel links are rejected."""
    if isinstance(value, dict):
        return {k: normalize(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v, key) for v in value]
    if isinstance(value, str) and key in MEDIA_KEYS and DRIVE_HOST.match(value):
        found = DRIVE_ID.search(value)
        if not found:
            abort(400)
        return f"https://drive.google.com/file/d/{found.group(1) or found.group(2)}/view"
    if isinstance(value, str) and key in MEDIA_KEYS and YT_HOST.match(value):
        found = YT_ID.search(value)  # playlist and channel links have no video ID and are rejected
        if not found:
            abort(400)
        return f"https://www.youtube.com/watch?v={found.group(1)}"
    return value

def creator_api(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            abort(401)
        if request.method != "GET" and request.headers.get("X-Admin") != "1":
            abort(403)
        return view(*args, **kwargs)
    return wrapped

def check(value, key=None):
    """Reject unsafe links and colours: creators' content is shown to the public."""
    if isinstance(value, dict):
        for k, v in value.items(): check(v, k)
    elif isinstance(value, list):
        for v in value: check(v, key)
    elif isinstance(value, str):
        if len(value) > 5000 or (key in URL_KEYS and not URL_OK.match(value)) or (key in ("c1", "c2") and not COLOR_OK.match(value)):
            abort(400)

def mine():
    user = current_user()
    portfolio = db.session.get(Portfolio, user.id)
    if not portfolio:
        data = json.loads(json.dumps(SEED))
        data["profile"].update(name=user.full_name or user.username, fullName=user.full_name or user.username)
        portfolio = Portfolio(user_id=user.id, data=data, published=False)
        db.session.add(portfolio)
        db.session.commit()
    return user, portfolio

def used_bytes(user_id):
    return db.session.query(func.coalesce(func.sum(Media.size), 0)).filter_by(user_id=user_id).scalar()

def public(slug):
    """Returns (owner, portfolio). Unpublished portfolios are visible only to their owner and the Super Admin."""
    owner = User.query.filter_by(username=slug.lower()).first()
    portfolio = db.session.get(Portfolio, owner.id) if owner and owner.is_active else None
    viewer = current_user()
    if not portfolio or not (portfolio.published or (viewer and (viewer.id == owner.id or viewer.role == "super_admin"))):
        abort(404)
    return owner, portfolio

@pf.get("/dashboard")
@login_required
def dashboard():
    return render_template("admin.html", creator=True)

@pf.get("/api/me")
@creator_api
def me():
    user, portfolio = mine()
    rows = Inquiry.query.filter_by(user_id=user.id).order_by(Inquiry.created.desc()).all()
    return {"content": portfolio.data, "template": SEED,
            "inquiries": [{"id": r.id, "name": r.name, "email": r.email, "type": r.project_type, "budget": r.budget,
                           "message": r.message, "date": r.created.isoformat()} for r in rows],
            "me": {"slug": user.username, "published": portfolio.published,
                   "usedMB": round(used_bytes(user.id) / 1048576, 1), "limitMB": STORAGE_MB}}

@pf.put("/api/me/content")
@creator_api
def save():
    _, portfolio = mine()
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or any(type(data.get(k)) is not type(v) for k, v in SEED.items()) or len(json.dumps(data)) > 1_000_000:
        abort(400)
    data = normalize(data)
    check(data)
    portfolio.data = data
    db.session.commit()
    return {"ok": True}

@pf.put("/api/me/publish")
@creator_api
def publish():
    _, portfolio = mine()
    flag = (request.get_json(silent=True) or {}).get("published")
    if not isinstance(flag, bool):
        abort(400)
    portfolio.published = flag
    db.session.commit()
    return {"published": flag}

@pf.post("/api/me/upload")
@creator_api
@limiter.limit("60 per hour")
def upload():
    user, _ = mine()
    file = request.files.get("file")
    ext = Path(file.filename).suffix.lower() if file else ""
    if ext not in MAX_MB:
        abort(400)
    head = file.stream.read(16)
    offset, signature = MAGIC[ext]
    if head[offset:offset + len(signature)] != signature:
        abort(400)
    file.stream.seek(0, 2)
    size = file.stream.tell()
    file.stream.seek(0)
    if size > MAX_MB[ext] * 1048576 or used_bytes(user.id) + size > STORAGE_MB * 1048576:
        abort(413)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + ext
    file.save(UPLOADS / name)
    db.session.add(Media(user_id=user.id, filename=name, size=size))
    db.session.commit()
    return {"url": f"/static/uploads/{name}"}

@pf.delete("/api/me/inquiries/<int:item_id>")
@creator_api
def delete_inquiry(item_id):
    item = Inquiry.query.filter_by(id=item_id, user_id=current_user().id).first_or_404()
    db.session.delete(item)
    db.session.commit()
    return {"ok": True}


@pf.get("/portfolio/<slug>")
def page(slug):
    owner, portfolio = public(slug)

    # Get the creator's profile information
    profile = (portfolio.data or {}).get("profile", {})
    profile_photo = profile.get("photo", "")
    full_name = (
        profile.get("fullName")
        or owner.full_name
        or owner.username
    )

    job_title = (
        profile.get("title")
        or "Video Editor and Motion Designer"
    )

    # Generate a description from the creator's content
    description = (
        profile.get("bio")
        or profile.get("subtitle")
        or f"{full_name} is a {job_title}. Explore their creative portfolio on FrameFolio."
    )

    description = " ".join(str(description).split())[:160]

    seo_title = f"{full_name} | {job_title}"

    canonical_url = (
        f"https://framefolio.kz.ci/portfolio/{owner.username}"
    )

    return render_template(
    "index.html",
    slug=owner.username,
    seo_title=seo_title,
    seo_description=description,
    canonical_url=canonical_url,
    profile_photo=profile_photo,
)

@pf.get("/api/portfolio/<slug>")
def data(slug):
    return jsonify(public(slug)[1].data)
