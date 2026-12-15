import os, re, ssl, smtplib
from email.message import EmailMessage
from functools import wraps
from flask import Blueprint, render_template, request, redirect, session, url_for, flash, g, current_app
from itsdangerous import URLSafeTimedSerializer, BadSignature
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db, csrf, limiter
from models import User, now

auth = Blueprint("auth", __name__)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{2,29}$")
RESERVED = {"admin", "api", "auth", "account", "portfolio", "static", "login", "logout", "register",
            "dashboard", "settings", "root", "support", "www", "help", "billing", "pricing"}
DUMMY = generate_password_hash("not-a-real-password")

@auth.before_request
def protect():
    if request.method == "POST":
        csrf.protect()

def current_user():
    if "user" not in g:
        user = db.session.get(User, session["uid"]) if "uid" in session else None
        g.user = user if user and user.is_active else None
    return g.user

def is_super_admin():
    user = current_user()
    return bool(user and user.role == "super_admin")

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped

def page(title, forms, links=(), status=200):
    return render_template("auth.html", title=title, forms=forms, links=links), status

def form(action, title, fields, button, values=None):
    values = values or {}
    return {"action": action, "title": title, "button": button,
            "fields": [dict(f, value=values.get(f["name"], "")) for f in fields]}

def field(name, label, kind="text", auto=""):
    return {"name": name, "label": label, "type": kind, "auto": auto}

def password_error(password):
    return None if 10 <= len(password) <= 128 else "Use a password of 10 to 128 characters."

def serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="password-reset")

def make_token(user):
    # The fingerprint changes with the password, so a used link stops working.
    return serializer().dumps({"id": user.id, "f": user.password_hash[-12:]})

def read_token(token):
    try:
        data = serializer().loads(token, max_age=3600)
    except BadSignature:
        return None
    user = db.session.get(User, data["id"])
    return user if user and user.is_active and user.password_hash[-12:] == data["f"] else None

def send_mail(to, subject, body):
    host = os.getenv("SMTP_HOST")
    if not host:  # development: no mail server configured
        print(f"\n[mail to {to}] {subject}\n{body}\n")
        return
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = os.environ["MAIL_FROM"], to, subject
    message.set_content(body)
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587"))) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)

REGISTER = [field("full_name", "Full name", auto="name"), field("username", "Username (used in your portfolio link)", auto="username"),
            field("email", "Email", "email", "email"), field("password", "Password (10+ characters)", "password", "new-password")]

@auth.route("/auth/register", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def register():
    links = [("I already have an account", "/auth/login")]
    if request.method == "GET":
        return page("Create your account", [form("/auth/register", "", REGISTER, "Create account")], links)
    values = {k: request.form.get(k, "").strip() for k in ("full_name", "username", "email")}
    values["email"], values["username"] = values["email"].lower(), values["username"].lower()
    password = request.form.get("password", "")
    error = (None if values["full_name"] and len(values["full_name"]) <= 100 else "Enter your full name.") \
        or (None if SLUG.match(values["username"]) and values["username"] not in RESERVED else "Username must be 3 to 30 letters, numbers or hyphens, and not reserved.") \
        or (None if EMAIL.match(values["email"]) and len(values["email"]) <= 254 else "Enter a valid email.") \
        or password_error(password)
    if not error:
        db.session.add(User(**values, password_hash=generate_password_hash(password)))
        try:
            db.session.commit()
            flash("Account created. Please sign in.")
            return redirect(url_for("auth.login"))
        except IntegrityError:
            db.session.rollback()
            error = "That email or username is already taken."
    flash(error)
    return page("Create your account", [form("/auth/register", "", REGISTER, "Create account", values)], links, 400)

LOGIN = [field("email", "Email", "email", "email"), field("password", "Password", "password", "current-password")]

@auth.route("/auth/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    links = [("Create an account", "/auth/register"), ("Forgot password?", "/auth/forgot")]
    if request.method == "GET":
        return page("Sign in", [form("/auth/login", "", LOGIN, "Sign in")], links)
    email = request.form.get("email", "").strip().lower()
    user = User.query.filter_by(email=email).first()
    ok = check_password_hash(user.password_hash if user else DUMMY, request.form.get("password", ""))
    if not (user and ok and user.is_active):
        flash("Wrong email or password, or the account is suspended.")
        return page("Sign in", [form("/auth/login", "", LOGIN, "Sign in", {"email": email})], links, 401)
    session.clear()
    session["uid"], session.permanent = user.id, True
    user.last_login_at = now()
    db.session.commit()
    return redirect("/superadmin" if user.role == "super_admin" else "/dashboard")

@auth.post("/auth/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))

@auth.route("/auth/forgot", methods=["GET", "POST"])
@limiter.limit("3 per hour", methods=["POST"])
def forgot():
    fields = [field("email", "Email", "email", "email")]
    if request.method == "POST":
        user = User.query.filter_by(email=request.form.get("email", "").strip().lower()).first()
        if user and user.is_active:
            link = url_for("auth.reset", token=make_token(user), _external=True)
            try:
                send_mail(user.email, "Reset your password", f"Open this link within one hour:\n{link}\n\nIgnore this email if you did not ask for it.")
            except Exception:
                current_app.logger.exception("Reset email failed")
        flash("If that email has an account, a reset link is on its way.")
    return page("Reset your password", [form("/auth/forgot", "", fields, "Send reset link")], [("Back to sign in", "/auth/login")])

@auth.route("/auth/reset/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def reset(token):
    user = read_token(token)
    if not user:
        flash("This reset link is invalid or has expired.")
        return page("Reset your password", [], [("Request a new link", "/auth/forgot")], 400)
    fields = [field("password", "New password (10+ characters)", "password", "new-password")]
    action = f"/auth/reset/{token}"
    if request.method == "POST":
        password = request.form.get("password", "")
        error = password_error(password)
        if not error:
            user.password_hash = generate_password_hash(password)
            db.session.commit()
            flash("Password changed. Please sign in.")
            return redirect(url_for("auth.login"))
        flash(error)
    return page("Choose a new password", [form(action, "", fields, "Change password")])

@auth.get("/account")
@login_required
def account():
    user = current_user()
    values = {"full_name": user.full_name, "username": user.username, "email": user.email}
    forms = [
        form("/account/profile", "Profile", REGISTER[:2], "Save profile", values),
        form("/account/password", "Change password", [field("current", "Current password", "password", "current-password"),
             field("password", "New password (10+ characters)", "password", "new-password")], "Change password"),
        form("/auth/logout", "", [], "Sign out")]
    links = [("My dashboard", "/dashboard")] + ([("Super Admin", "/superadmin"), ("Original site editor", "/admin")] if user.role == "super_admin" else [])
    return page(f"Account: {user.email}", forms, links)

@auth.post("/account/profile")
@login_required
def update_profile():
    user = current_user()
    name = request.form.get("full_name", "").strip()
    slug = request.form.get("username", "").strip().lower()
    if not name or len(name) > 100 or not SLUG.match(slug) or (slug in RESERVED and slug != user.username):
        flash("Enter your name and a valid, unreserved username.")
    else:
        user.full_name, user.username = name, slug
        try:
            db.session.commit()
            flash("Profile saved.")
        except IntegrityError:
            db.session.rollback()
            flash("That username is already taken.")
    return redirect(url_for("auth.account"))

@auth.post("/account/password")
@login_required
def update_password():
    user = current_user()
    password = request.form.get("password", "")
    error = password_error(password) or (None if check_password_hash(user.password_hash, request.form.get("current", "")) else "Current password is wrong.")
    if error:
        flash(error)
    else:
        user.password_hash = generate_password_hash(password)
        db.session.commit()
        flash("Password changed.")
    return redirect(url_for("auth.account"))
