import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

import requests
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "")

if not TOKEN or not CHANNEL_ID:
    raise SystemExit(
        "TELEGRAM_BOT_TOKEN or TELEGRAM_CHANNEL_ID missing in .env"
    )

SEND = "--send" in sys.argv
OFFSET_FILE = "telegram_offset.txt"
LOG_FOLDER = "logs"

LINK_PATTERN = re.compile(
    r"https?://(?:www\.)?fkrt\.site/[A-Za-z0-9]+"
)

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
        print(
    "Telegram not reachable:",
    type(error).__name__,
    str(error),
    flush=True,
)
        time.sleep(SECONDS_AFTER_ERROR)
        return []

    if reply.status_code != 200:
        print(
        "Telegram returned status",
        reply.status_code,
        reply.text,
        flush=True,
    )
        time.sleep(SECONDS_AFTER_ERROR)
        return []

    try:
        data = reply.json()
    except ValueError:
        return []

    return data.get("result", []) if data.get("ok") else []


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

    unique = []

    for link in links:
        if link not in unique:
            unique.append(link)

    return unique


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

    if SEND and match:
        return f"WordPress: {match.group(1)}"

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
        print(f"   {link} -> took too long, skipped")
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

    print(f"   {link} -> {summary_of(result)}")


def process_post(post):
    message_id = post.get("message_id")

    if str(post.get("chat", {}).get("id")) != CHANNEL_ID:
        return

    text = post.get("text") or post.get("caption") or ""

    first_line = (
        text.splitlines()[0][:60]
        if text
        else "(no text)"
    )

    print(
        f"[{datetime.now():%H:%M:%S}] "
        f"Message {message_id}: {first_line}"
    )

    if "#skip" in text.lower():
        print("   skipped: #skip")
        return

    links = links_in(post)

    if not links:
        print("   skipped: no supported Flipkart link")
        return

    for number, link in enumerate(
        links[:MAX_LINKS_PER_POST]
    ):
        if number:
            time.sleep(SECONDS_BETWEEN_LINKS)

        process_link(link, message_id)


def main():
    offset = read_offset()

    print(
        "Listening to channel",
        CHANNEL_ID,
        "| send to WordPress:",
        SEND,
    )

    print("Press Ctrl + C to stop.")

    while True:
        for update in get_updates(offset):
            offset = update["update_id"] + 1
            post = update.get("channel_post")

            try:
                if post:
                    process_post(post)
            except Exception as error:
                print(
                    "Error while processing:",
                    type(error).__name__,
                    error,
                )

            save_offset(offset)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")