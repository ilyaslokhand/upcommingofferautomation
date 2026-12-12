import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

import requests
from dotenv import load_dotenv

from earnkaro_resolver import resolve_earnkaro
from link_store import save_link

load_dotenv()

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "")
if not TOKEN or not CHANNEL_ID:
    raise SystemExit("TELEGRAM_BOT_TOKEN or TELEGRAM_CHANNEL_ID missing in .env")

COPY_FROM = os.getenv("TELEGRAM_COPY_FROM", "").strip().lstrip("@").lower()
COPY_TO = [c.strip() for c in os.getenv("TELEGRAM_COPY_TO", "").split(",") if c.strip()]

SEND = "--send" in sys.argv
OFFSET_FILE = "telegram_offset.txt"
LOG_FOLDER = "logs"
LINK_PATTERN = re.compile(r"https?://(?:www\.)?fkrt\.site/[A-Za-z0-9]+")
EARNKARO_PATTERN = re.compile(r"https?://(?:www\.)?bitli\.in/[A-Za-z0-9]+")
MAX_LINKS_PER_POST = 3
SECONDS_BETWEEN_LINKS = 5
SECONDS_AFTER_ERROR = 15


def read_offset():
    try:
        with open(OFFSET_FILE, encoding="utf-8") as file:
            return int(file.read().strip())
    except (OSError, ValueError):
        return 0


def save_offset(offset):
    with open(OFFSET_FILE, "w", encoding="utf-8") as file:
        file.write(str(offset))


def get_updates(offset):
    try:
        reply = requests.get(
            f"https://api.telegram.org/bot{TOKEN}/getUpdates",
            params={
                "offset": offset,
                "timeout": 50,
                "allowed_updates": json.dumps(["channel_post"]),
            },
            timeout=60,
        )
    except requests.RequestException as error:
        print("Telegram not reachable:", type(error).__name__)
        time.sleep(SECONDS_AFTER_ERROR)
        return []

    if reply.status_code != 200:
        print("Telegram returned status", reply.status_code)
        time.sleep(SECONDS_AFTER_ERROR)
        return []

    try:
        data = reply.json()
    except ValueError:
        return []
    return data.get("result", []) if data.get("ok") else []


def links_in(post, pattern=LINK_PATTERN):
    text = post.get("text") or post.get("caption") or ""
    links = pattern.findall(text)
    for entity in post.get("entities", []) + post.get("caption_entities", []):
        url = entity.get("url", "")
        if entity.get("type") == "text_link" and pattern.fullmatch(url):
            links.append(url)

    unique = []
    for link in links:
        if link not in unique:
            unique.append(link)
    return unique


def summary_of(result):
    if result.returncode != 0:
        lines = [line for line in result.stderr.strip().splitlines() if line.strip()]
        return lines[-1] if lines else f"stopped with code {result.returncode}"
    match = re.search(r'"status": "(\w+)"', result.stdout.split("WordPress status:")[-1])
    if SEND and match:
        return f"WordPress: {match.group(1)}"
    return "checked OK (not sent)"


def process_link(link, message_id):
    command = [sys.executable, "-X", "utf8", "test_flipkart.py", link]
    if SEND:
        command.append("--send")

    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=300)
    except subprocess.TimeoutExpired:
        print(f"   {link} -> took too long, skipped")
        return

    os.makedirs(LOG_FOLDER, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    link_code = link.rstrip("/").rsplit("/", 1)[-1]
    with open(os.path.join(LOG_FOLDER, f"{stamp}-msg{message_id}-{link_code}.txt"), "w", encoding="utf-8") as file:
        file.write(result.stdout)
        file.write("\n----- errors -----\n")
        file.write(result.stderr)

    print(f"   {link} -> {summary_of(result)}")


def save_earnkaro_links(post):
    links = links_in(post, EARNKARO_PATTERN)
    for link in links[:MAX_LINKS_PER_POST]:
        try:
            asin = resolve_earnkaro(link)
        except ValueError as error:
            print(f"   {link} -> not saved: {error}")
            continue
        save_link("amazon", asin, link)
        print(f"   {link} -> saved for Amazon {asin}")
    return bool(links)


def process_post(post):
    message_id = post.get("message_id")
    if str(post.get("chat", {}).get("id")) != CHANNEL_ID:
        return

    text = post.get("text") or post.get("caption") or ""
    print(f"[{datetime.now():%H:%M:%S}] Message {message_id}: {text.splitlines()[0][:60] if text else '(no text)'}")

    if "#skip" in text.lower():
        print("   skipped: #skip")
        return

    found_earnkaro = save_earnkaro_links(post)

    links = links_in(post)
    if not links:
        if not found_earnkaro:
            print("   skipped: no supported link")
        return

    for number, link in enumerate(links[:MAX_LINKS_PER_POST]):
        if number:
            time.sleep(SECONDS_BETWEEN_LINKS)
        process_link(link, message_id)


def telegram(method, payload):
    try:
        reply = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", json=payload, timeout=30)
        data = reply.json()
    except (requests.RequestException, ValueError) as error:
        return False, type(error).__name__
    return bool(data.get("ok")), data.get("description", "")


def is_copy_source(post):
    username = (post.get("chat", {}).get("username") or "").lower()
    return bool(COPY_FROM) and username == COPY_FROM


def copy_post(post):
    text = post.get("text") or post.get("caption") or ""
    print(f"[{datetime.now():%H:%M:%S}] @{COPY_FROM} message {post.get('message_id')}: {text.splitlines()[0][:60] if text else '(no text)'}")

    save_earnkaro_links(post)

    for channel in COPY_TO:
        ok, error = telegram("copyMessage", {
            "chat_id": channel,
            "from_chat_id": post["chat"]["id"],
            "message_id": post["message_id"],
        })
        print(f"   copied to {channel}: {'OK' if ok else 'FAILED - ' + error}")


def main():
    offset = read_offset()
    print("Listening to channel", CHANNEL_ID, "| send to WordPress:", SEND)
    print("Copying @" + COPY_FROM, "->", ", ".join(COPY_TO) if COPY_FROM and COPY_TO else "(copying off)")
    print("Press Ctrl + C to stop.")

    while True:
        for update in get_updates(offset):
            offset = update["update_id"] + 1
            post = update.get("channel_post")
            try:
                if post and is_copy_source(post):
                    copy_post(post)
                elif post:
                    process_post(post)
            except Exception as error:
                print("   error while processing:", type(error).__name__, error)
            save_offset(offset)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")