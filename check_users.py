from app import app
from models import User
with app.app_context():
    for u in User.query.order_by(User.id):
        print(u.id, u.email, u.role, "verified" if u.email_verified else "NOT verified")
