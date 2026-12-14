import secrets
from getpass import getpass
from pathlib import Path
from urllib.parse import quote
from werkzeug.security import generate_password_hash

db = quote(getpass("PostgreSQL password: "), safe="")
admin = generate_password_hash(getpass("New admin password: "))
Path(__file__).with_name(".env").write_text(
    f"SECRET_KEY={secrets.token_hex(32)}\n"
    f"DATABASE_URL=postgresql://postgres:{db}@localhost:5432/portfolio\n"
    f"ADMIN_PASSWORD_HASH='{admin}'\n"
    "HTTPS=0\n", encoding="utf-8")
print(".env created")
