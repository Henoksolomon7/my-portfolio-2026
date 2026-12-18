from datetime import timedelta
from functools import wraps
from pathlib import Path
from flask import Blueprint, render_template, request, abort, redirect, url_for
from sqlalchemy import func, or_
from extensions import db
from models import User, Portfolio, Media, Inquiry, now
from auth import current_user

sa = Blueprint("sa", __name__)
UPLOADS = Path(__file__).parent / "static" / "uploads"
PER_PAGE = 25

def superadmin_api(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            abort(401)
        if user.role != "super_admin":
            abort(404)
        if request.method != "GET" and request.headers.get("X-Admin") != "1":
            abort(403)
        return view(*args, **kwargs)
    return wrapped

@sa.get("/superadmin")
def page():
    user = current_user()
    if not user:
        return redirect(url_for("auth.login"))
    if user.role != "super_admin":
        abort(404)
    return render_template("superadmin.html", email=user.email)

@sa.get("/api/sa/stats")
@superadmin_api
def stats():
    count = lambda *conditions: db.session.query(func.count(User.id)).filter(*conditions).scalar()
    total_bytes = db.session.query(func.coalesce(func.sum(Media.size), 0)).scalar()
    return {"creators": count(User.role == "creator"), "active": count(User.role == "creator", User.is_active),
            "suspended": count(User.is_active.is_(False)), "new7": count(User.created_at >= now() - timedelta(days=7)),
            "published": db.session.query(func.count(Portfolio.user_id)).filter_by(published=True).scalar(),
            "storageMB": round(total_bytes / 1048576, 1), "inquiries": db.session.query(func.count(Inquiry.id)).scalar()}

@sa.get("/api/sa/users")
@superadmin_api
def users():
    usage = db.session.query(Media.user_id, func.sum(Media.size).label("bytes")).group_by(Media.user_id).subquery()
    query = (db.session.query(User, Portfolio.published, func.coalesce(usage.c.bytes, 0))
             .outerjoin(Portfolio, Portfolio.user_id == User.id).outerjoin(usage, usage.c.user_id == User.id))
    term = request.args.get("q", "").strip()[:100]
    if term:
        query = query.filter(or_(*(col.icontains(term, autoescape=True) for col in (User.email, User.username, User.full_name))))
    status = request.args.get("status", "")
    conditions = {"active": User.is_active.is_(True), "suspended": User.is_active.is_(False),
                  "published": Portfolio.published.is_(True), "admins": User.role == "super_admin"}
    if status in conditions:
        query = query.filter(conditions[status])
    total = query.count()
    page = max(1, request.args.get("page", 1, type=int))
    rows = query.order_by(User.created_at.desc()).limit(PER_PAGE).offset((page - 1) * PER_PAGE).all()
    return {"total": total, "perPage": PER_PAGE, "users": [
        {"id": u.id, "name": u.full_name, "email": u.email, "username": u.username, "role": u.role, "active": u.is_active, "verified": u.email_verified,
         "hasPortfolio": published is not None, "published": bool(published), "storageMB": round(size / 1048576, 1),
         "joined": u.created_at.isoformat(), "lastLogin": u.last_login_at.isoformat() if u.last_login_at else None}
        for u, published, size in rows]}

def target(user_id):
    user = db.get_or_404(User, user_id)
    if user.role == "super_admin":
        abort(400)  # Super Admin accounts can't be suspended or deleted from here
    return user

@sa.post("/api/sa/users/<int:user_id>/status")
@superadmin_api
def set_status(user_id):
    flag = (request.get_json(silent=True) or {}).get("active")
    if not isinstance(flag, bool):
        abort(400)
    target(user_id).is_active = flag
    db.session.commit()
    return {"active": flag}

@sa.delete("/api/sa/users/<int:user_id>")
@superadmin_api
def delete_user(user_id):
    user = target(user_id)
    if (request.get_json(silent=True) or {}).get("confirm") != user.username:
        abort(400)
    for media in Media.query.filter_by(user_id=user.id):
        try:
            (UPLOADS / media.filename).unlink(missing_ok=True)
        except OSError:
            pass
    for model in (Media, Inquiry, Portfolio):
        model.query.filter_by(user_id=user.id).delete()
    db.session.delete(user)
    db.session.commit()
    return {"ok": True}
