import os, re, ssl, smtplib, secrets
from email.message import EmailMessage
from functools import wraps
from flask import Blueprint, render_template, request, redirect, session, url_for, flash, g, current_app, abort
from itsdangerous import URLSafeTimedSerializer, BadSignature
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db, csrf, limiter, oauth
from models import User, now
import httpx
auth = Blueprint("auth", __name__)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{2,29}$")
RESERVED = {"admin", "api", "auth", "account", "portfolio", "static", "login", "logout", "register",
            "dashboard", "settings", "root", "support", "www", "help", "billing", "pricing"}
DUMMY = generate_password_hash("not-a-real-password")
DISPOSABLE = {"mailinator.com", "10minutemail.com", "guerrillamail.com", "tempmail.com", "yopmail.com", "trashmail.com",
              "throwawaymail.com", "sharklasers.com", "getnada.com", "dispostable.com", "maildrop.cc", "temp-mail.org"}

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
    social = title in ("Sign in", "Create your account") and google_enabled()
    return render_template("auth.html", title=title, forms=forms, links=links, social=social), status

def form(action, title, fields, button, values=None):
    values = values or {}
    return {"action": action, "title": title, "button": button,
            "fields": [dict(f, value=values.get(f["name"], "")) for f in fields]}

def field(name, label, kind="text", auto=""):
    return {"name": name, "label": label, "type": kind, "auto": auto}

def password_error(password):
    return None if 10 <= len(password) <= 128 else "Use a password of 10 to 128 characters."

def serializer(salt="password-reset"):
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=salt)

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




def send_mail(to, subject, body, html=None):
    brevo_key = os.getenv("BREVO_API_KEY")

    # Production: Brevo API
    if brevo_key:
        content = {
            "sender": {
                "name": "Framefolio",
                "email": os.environ["MAIL_FROM"]
            },
            "to": [{"email": to}],
            "subject": subject,
        }

        if html:
            content["htmlContent"] = html
        else:
            content["textContent"] = body

        response = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={
                "api-key": brevo_key,
                "Content-Type": "application/json",
                "accept": "application/json",
            },
            json=content,
            timeout=15,
        )

        response.raise_for_status()
        return

    # Local development: existing Gmail SMTP
    host = os.getenv("SMTP_HOST")

    if not host:
        print(f"\n[mail to {to}] {subject}\n{body}\n")
        return

    message = EmailMessage()
    message["From"] = os.environ["MAIL_FROM"]
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    if html:
        message.add_alternative(html, subtype="html")

    port = int(os.getenv("SMTP_PORT", "587"))
    context = ssl.create_default_context()

    if port == 465:
        smtp = smtplib.SMTP_SSL(
            host, port, context=context, timeout=15
        )
    else:
        smtp = smtplib.SMTP(host, port, timeout=15)
        smtp.starttls(context=context)

    with smtp:
        smtp.login(
            os.environ["SMTP_USER"],
            os.environ["SMTP_PASSWORD"]
        )
        smtp.send_message(message)



REGISTER = [field("full_name", "Full name", auto="name"), field("username", "Username (used in your portfolio link)", auto="username"),
            field("email", "Email", "email", "email"), field("password", "Password (10+ characters)", "password", "new-password")]

@auth.get("/test-brevo")
def test_brevo():
    if not current_app.config.get("TESTING") and not current_app.debug:
        abort(404)

    response = httpx.get(
        "https://api.brevo.com/v3/account",
        headers={
            "api-key": os.environ["BREVO_API_KEY"].strip(),
            "accept": "application/json",
        },
        timeout=15,
    )

    current_app.logger.info(
        "Brevo account test: %s - %s",
        response.status_code,
        response.text
    )

    return {"status": response.status_code}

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
        or ("Please use your real email address, not a temporary one." if values["email"].rsplit("@", 1)[-1] in DISPOSABLE else None) \
        or password_error(password)
    if not error:
        user = User(**values, password_hash=generate_password_hash(password))
        db.session.add(user)
        try:
            db.session.commit()
            send_verification(user)
            flash(f"Account created. We sent a verification link to {values['email']}. Open it to activate your account.")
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
    if not user.email_verified:
        flash("Please verify your email first. Check your inbox, or ask for a new link.")
        return page("Sign in", [form("/auth/login", "", LOGIN, "Sign in", {"email": email})], links + [("Resend verification email", "/auth/resend")], 403)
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
            user.email_verified = True  # following the emailed link proves the address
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

def google_enabled():
    return bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"))

def make_verify_token(user):
    return serializer("verify-email").dumps({"id": user.id, "e": user.email})



def send_verification(user):
    link = url_for(
        "auth.verify",
        token=make_verify_token(user),
        _external=True,
        _scheme="https"
    )

    username = user.full_name or user.username

    body = (
        f"Hello {username},\n\n"
        "Welcome to Framefolio!\n"
        "Please verify your email address using this link:\n\n"
        f"{link}\n\n"
        "This link expires in 24 hours.\n"
        "If you did not create an account, ignore this email."
    )

    try:
        html = render_template(
            "emails/verify_email.html",
            username=username,
            verify_url=link
        )

        send_mail(
            user.email,
            "Verify your email address - Framefolio",
            body,
            html=html
        )

    except Exception:
        current_app.logger.exception(
            "Verification email failed"
        )

@auth.get("/auth/verify/<token>")
def verify(token):
    try:
        data = serializer("verify-email").loads(token, max_age=86400)
    except BadSignature:
        data = None
    user = db.session.get(User, data["id"]) if data else None
    if not user or not user.is_active or user.email != data["e"]:
        flash("This verification link is invalid or has expired.")
        return page("Verify your email", [], [("Send me a new link", "/auth/resend")], 400)
    user.email_verified = True
    db.session.commit()
    flash("Email verified. You can sign in now.")
    return redirect(url_for("auth.login"))

@auth.route("/auth/resend", methods=["GET", "POST"])
@limiter.limit("3 per hour", methods=["POST"])
def resend():
    fields = [field("email", "Email", "email", "email")]
    if request.method == "POST":
        user = User.query.filter_by(email=request.form.get("email", "").strip().lower()).first()
        if user and user.is_active and not user.email_verified:
            send_verification(user)
        flash("If that account needs verification, a new link is on its way.")
    return page("Resend verification email", [form("/auth/resend", "", fields, "Send link")], [("Back to sign in", "/auth/login")])

def sign_in(user):
    user.last_login_at = now()
    db.session.commit()  # new accounts get their ID here
    session.clear()
    session["uid"], session.permanent = user.id, True
    return redirect("/superadmin" if user.role == "super_admin" else "/dashboard")

def unique_username(email):
    base = re.sub(r"[^a-z0-9-]", "", email.split("@")[0].lower().replace(".", "-").replace("_", "-"))[:24].strip("-")
    base = base if len(base) >= 3 else (base + "creator")[:24]
    name = base
    while name in RESERVED or User.query.filter_by(username=name).first():
        name = f"{base}-{secrets.randbelow(9000) + 1000}"
    return name

@auth.get("/auth/google")
@limiter.limit("20 per hour")
def google_start():
    if not google_enabled():
        abort(404)
    return oauth.google.authorize_redirect(url_for("auth.google_callback", _external=True))

@auth.get("/auth/google/callback")
def google_callback():
    if not google_enabled():
        abort(404)
    try:
        info = oauth.google.authorize_access_token().get("userinfo") or {}
    except Exception:
        current_app.logger.exception("Google sign-in failed")
        info = {}
    sub, email = info.get("sub"), str(info.get("email") or "").lower()
    if not sub or not email or info.get("email_verified") is not True:
        flash("Google sign-in did not work, or Google has not confirmed your email. Please try again.")
        return redirect(url_for("auth.login"))
    user = User.query.filter_by(google_sub=sub).first() or User.query.filter_by(email=email).first()
    if user is None:
        user = User(email=email, username=unique_username(email), full_name=str(info.get("name") or "")[:100],
                    password_hash=generate_password_hash(secrets.token_urlsafe(32)), email_verified=True, google_sub=sub, is_active=True)
        db.session.add(user)
    elif user.google_sub and user.google_sub != sub:
        flash("This email is already linked to a different Google account.")
        return redirect(url_for("auth.login"))
    else:
        user.google_sub = sub
        if not user.email_verified:
            # Anyone could have registered this address without owning it, so drop any password set before verification.
            user.email_verified = True
            user.password_hash = generate_password_hash(secrets.token_urlsafe(32))
    if not user.is_active:
        flash("This account is suspended.")
        return redirect(url_for("auth.login"))
    return sign_in(user)


