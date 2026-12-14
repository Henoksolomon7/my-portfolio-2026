# Video editor portfolio

Flask + PostgreSQL. Public site at `/`, admin dashboard at `/admin`.

## Setup (Python 3.10+ and PostgreSQL installed)

1. `python -m venv venv`, then activate it: `venv\Scripts\activate` (Windows) or `source venv/bin/activate`
2. `pip install -r requirements.txt`
3. `createdb -U postgres portfolio` (or create the database in pgAdmin)
4. Copy `.env.example` to `.env` and fill it in. Generate values with:
   - `python -c "import secrets; print(secrets.token_hex(32))"`
   - `python -c "from werkzeug.security import generate_password_hash as g; print(g(input('Password: ')))"`
   Put the hash in single quotes in `.env`.
5. `flask --app app init-db`
6. `flask --app app run`

## Before going live
- Run behind a production server (for example gunicorn) with HTTPS, and set `HTTPS=1`.
- Add rate limiting to `/api/login` and `/api/inquiries`.
- Back up the database and `static/uploads`.

# my-portfolio-2026