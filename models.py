from datetime import datetime, timezone
from extensions import db

def now():
    return datetime.now(timezone.utc)

class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    username = db.Column(db.String(30), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(100), nullable=False, default="")
    password_hash = db.Column(db.String(255), nullable=False)
    email_verified = db.Column(db.Boolean, nullable=False, default=False,
                               server_default=db.text("true"))  # the server default only backfills accounts that existed before verification
    google_sub = db.Column(db.String(64), unique=True, index=True)
    role = db.Column(db.String(20), nullable=False, default="creator")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=now)
    last_login_at = db.Column(db.DateTime(timezone=True))
    __table_args__ = (db.CheckConstraint("role in ('super_admin','creator')", name="ck_users_role"),)

class Content(db.Model):
    key = db.Column(db.String(40), primary_key=True)
    value = db.Column(db.JSON, nullable=False)

class Inquiry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), index=True)  # null = original site
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(200), nullable=False)
    project_type = db.Column(db.String(100))
    budget = db.Column(db.String(50))
    message = db.Column(db.Text, nullable=False)
    created = db.Column(db.DateTime(timezone=True), default=now)

class Portfolio(db.Model):
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    data = db.Column(db.JSON, nullable=False)
    published = db.Column(db.Boolean, nullable=False, default=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=now, onupdate=now)

class Media(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = db.Column(db.String(80), unique=True, nullable=False)
    size = db.Column(db.BigInteger, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=now)
