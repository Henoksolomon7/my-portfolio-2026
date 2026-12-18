import os
import httpx
from dotenv import load_dotenv

load_dotenv()

api_key = (os.getenv("BREVO_API_KEY") or "").strip()
sender = os.getenv("MAIL_FROM")

if not api_key or not sender:
    raise SystemExit("Missing BREVO_API_KEY or MAIL_FROM")

response = httpx.post(
    "https://api.brevo.com/v3/smtp/email",
    headers={
        "api-key": api_key,
        "accept": "application/json",
        "Content-Type": "application/json",
    },
    json={
        "sender": {
            "name": "Framefolio",
            "email": sender,
        },
        "to": [
            {"email": sender}
        ],
        "subject": "Framefolio email test",
        "textContent": "Your Brevo email integration is working!",
    },
    timeout=15,
)

print("HTTP status:", response.status_code)
print("Brevo response:", response.text)