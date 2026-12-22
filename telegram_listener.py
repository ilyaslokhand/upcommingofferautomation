import os
import re
import subprocess
import sys
import time
import hmac
import threading
from datetime import datetime

from flask import Flask, request, jsonify
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "")
WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")

if not TOKEN or not CHANNEL_ID or not WEBHOOK_SECRET:
    raise SystemExit("Required Telegram environment variables missing")

SEND = (
    "--send" in sys.argv
    or os.getenv("PUBLISH_TO_WORDPRESS", "").lower() == "true"
)
LOG_FOLDER = "logs"

LINK_PATTERN = re.compile(
    r"https?://(?:www\.)?fkrt\.site/[A-Za-z0-9]+"
)

MAX_LINKS_PER_POST = 3
SECONDS_BETWEEN_LINKS = 5

app = Flask(__name__)
process_lock = threading.Lock()


def links_in(post):
    text = post.get("text") or post.get("caption") or ""
    links = LINK_PATTERN.findall(text)

    entities = (
        post.get("entities", [])
        + post.get("caption_entities", [])
    )

    for entity in entities:
        url = entity.get("url", "")

        if (
            entity.get("type") == "text_link"
            and LINK_PATTERN.fullmatch(url)
        ):
            links.append(url)

    return list(dict.fromkeys(links))


def summary_of(result):
    if result.returncode != 0:
        lines = [
            line
            for line in result.stderr.strip().splitlines()
            if line.strip()
        ]

        return (
            lines[-1]
            if lines
            else f"stopped with code {result.returncode}"
        )

    match = re.search(
        r'"status": "(\w+)"',
        result.stdout.split("WordPress status:")[-1],
    )

    if SEND:
        return (
            f"WordPress: {match.group(1)}"
            if match
            else "WordPress status not confirmed"
        )

    return "checked OK (not sent)"


def process_link(link, message_id):
    command = [
        sys.executable,
        "-X",
        "utf8",
        "test_flipkart.py",
        link,
    ]

    if SEND:
        command.append("--send")

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
        )
    except subprocess.TimeoutExpired:
        print(f"   {link} -> took too long, skipped", flush=True)
        return

    os.makedirs(LOG_FOLDER, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    link_code = link.rstrip("/").rsplit("/", 1)[-1]

    log_file = os.path.join(
        LOG_FOLDER,
        f"{stamp}-msg{message_id}-{link_code}.txt",
    )

    with open(log_file, "w", encoding="utf-8") as file:
        file.write(result.stdout)
        file.write("\n----- errors -----\n")
        file.write(result.stderr)

    print(f"   {link} -> {summary_of(result)}", flush=True)


def process_post(post):
    with process_lock:
        try:
            message_id = post.get("message_id")
            text = post.get("text") or post.get("caption") or ""

            first_line = (
                text.splitlines()[0][:60]
                if text
                else "(no text)"
            )

            print(
                f"[{datetime.now():%H:%M:%S}] "
                f"Message {message_id}: {first_line}",
                flush=True,
            )

            if "#skip" in text.lower():
                print("   skipped: #skip", flush=True)
                return

            links = links_in(post)

            if not links:
                print("   skipped: no supported Flipkart link", flush=True)
                return

            for number, link in enumerate(
                links[:MAX_LINKS_PER_POST]
            ):
                if number:
                    time.sleep(SECONDS_BETWEEN_LINKS)

                process_link(link, message_id)

        except Exception as error:
            print(
                "Error while processing:",
                type(error).__name__,
                error,
                flush=True,
            )


@app.get("/")
def health():
    return jsonify({
        "status": "online",
        "service": "UpcomingOffer Flipkart",
        "publish": SEND,
    })


@app.post("/webhook")
def webhook():
    secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if not hmac.compare_digest(secret, WEBHOOK_SECRET):
        return jsonify({"error": "Unauthorized"}), 403

    update = request.get_json(silent=True) or {}
    post = update.get("channel_post")

    if not post:
        return jsonify({"ok": True})

    if str(post.get("chat", {}).get("id")) != CHANNEL_ID:
        return jsonify({"ok": True})

    threading.Thread(
        target=process_post,
        args=(post,),
        daemon=True,
    ).start()

    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))

    print("Webhook server started", flush=True)
    print("Channel:", CHANNEL_ID, flush=True)
    print("Send to WordPress:", SEND, flush=True)

    app.run(host="0.0.0.0", port=port)