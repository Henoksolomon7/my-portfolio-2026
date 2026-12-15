from app import app, db
from sqlalchemy import text, inspect
with app.app_context():
    db.create_all()
    db.session.execute(text("ALTER TABLE inquiry ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE CASCADE"))
    db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_inquiry_user_id ON inquiry (user_id)"))
    db.session.commit()
    print(sorted(inspect(db.engine).get_table_names()))
