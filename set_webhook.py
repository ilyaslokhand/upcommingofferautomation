import os
import requests
from dotenv import load_dotenv

load_dotenv()

token = os.environ["TELEGRAM_BOT_TOKEN"]
secret = os.environ["TELEGRAM_WEBHOOK_SECRET"]

webhook_url = (
    "https://feisty-luck-production-f4fc2f44"
    ".up.railway.app/webhook"
)

response = requests.post(
    f"https://api.telegram.org/bot{token}/setWebhook",
    json={
        "url": webhook_url,
        "secret_token": secret,
        "allowed_updates": ["channel_post"],
        "drop_pending_updates": False,
        "max_connections": 1
    },
    timeout=30
)

print(response.json())