import os
import requests
from dotenv import load_dotenv

load_dotenv()

response = requests.post(
    "https://feisty-luck-production-f4fc2f44.up.railway.app/webhook",
    headers={
        "X-Telegram-Bot-Api-Secret-Token":
            os.getenv("TELEGRAM_WEBHOOK_SECRET")
    },
    json={
        "update_id": 123456789,
        "channel_post": {
            "message_id": 999,
            "chat": {
                "id": int(os.getenv("TELEGRAM_CHANNEL_ID"))
            },
            "text": "https://fkrt.site/hK7sRyf"
        }
    },
    timeout=60
)

print(response.status_code)
print(response.json())