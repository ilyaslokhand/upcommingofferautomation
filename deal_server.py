import json
import os
import re
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

from deal_category import add_category
from deal_offers import add_offers
from deal_text import write_text
from link_store import find_link

load_dotenv()

SERVER_KEY = os.getenv("DEAL_SERVER_KEY", "")
if len(SERVER_KEY) < 20:
    raise SystemExit("DEAL_SERVER_KEY missing in .env (use at least 20 characters)")

SEND = "--send" in sys.argv
WP_URL = os.getenv("WP_URL", "").rstrip("/")
WP_USER = os.getenv("WP_USER", "")
WP_APP_PASSWORD = os.getenv("WP_APP_PASSWORD", "")
if SEND and not (WP_URL and WP_USER and WP_APP_PASSWORD):
    raise SystemExit("WP_URL, WP_USER or WP_APP_PASSWORD missing in .env")

HOST = "127.0.0.1"
PORT = 8765
MAX_BODY = 100_000
ASIN_PATTERN = re.compile(r"^[A-Z0-9]{10}$")
IMAGE_HOSTS = {"m.media-amazon.com", "images-eu.ssl-images-amazon.com", "images-na.ssl-images-amazon.com"}


def check_amazon_deal(data):
    problems = []

    asin = str(data.get("asin", "")).upper()
    if not ASIN_PATTERN.match(asin):
        problems.append("ASIN is missing or wrong")

    name = " ".join(str(data.get("name", "")).split())
    if not 5 <= len(name) <= 300:
        problems.append("product name is missing or too long")

    price = data.get("price")
    mrp = data.get("mrp")
    if not isinstance(price, (int, float)) or price <= 0:
        problems.append("price is missing")
    if not isinstance(mrp, (int, float)) or mrp <= 0:
        problems.append("MRP is missing")
    elif isinstance(price, (int, float)) and mrp < price:
        problems.append("MRP is lower than price")

    image = urlparse(str(data.get("image_url", "")))
    if image.scheme != "https" or image.hostname not in IMAGE_HOSTS:
        problems.append("image is not an Amazon image")

    category = [" ".join(str(c).split()) for c in data.get("category", []) if str(c).strip()]
    if not category:
        problems.append("category is missing")

    link = find_link("amazon", asin) if not problems else None
    if not problems and not link:
        problems.append(f"no EarnKaro link saved for {asin}. Post its bitli.in link in your channel first")

    deal = {
        "store": "amazon",
        "product_id": asin,
        "product_name": name,
        "final_price": round(price) if isinstance(price, (int, float)) else None,
        "original_price": round(mrp) if isinstance(mrp, (int, float)) else None,
        "affiliate_link": link,
        "original_url": f"https://www.amazon.in/dp/{asin}",
        "image_url": data.get("image_url", ""),
        "category_trail": category,
        "about": [" ".join(str(p).split()) for p in data.get("about", [])][:10],
        "specifications": [
            {"label": str(s.get("label", "")).strip(), "value": str(s.get("value", "")).strip()}
            for s in data.get("specs", []) if isinstance(s, dict)
        ][:15],
        "availability": " ".join(str(data.get("availability", "")).split()),
        "price_checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    return deal, problems


def add_text(deal):
    deal.update(write_text(deal))
    title = deal["short_title"]
    checked = datetime.fromisoformat(deal["price_checked_at"]).strftime("%d %b %Y, %I:%M %p")
    deal["rank_math_title"] = f"{title} Deal on Amazon"
    deal["rank_math_description"] = (
        f"Buy {title} at ₹{deal['final_price']:,} (MRP ₹{deal['original_price']:,}) on Amazon. "
        f"Price as of {checked}, may change."
    )
    deal["rank_math_focus_keyword"] = deal["focus_keyword"]


def send_to_wordpress(deal):
    payload = {k: v for k, v in deal.items() if k not in ("text_problems", "gemini_rejected", "about", "availability", "category_names", "category_problem", "offers_skipped")}
    try:
        reply = requests.post(
            f"{WP_URL}/wp-json/upcomingoffer/v1/import-deal",
            json=payload,
            auth=(WP_USER, WP_APP_PASSWORD),
            timeout=90,
        )
        body = reply.json()
    except (requests.RequestException, ValueError) as error:
        return False, f"WordPress not reachable ({type(error).__name__})"

    print("   WordPress status:", reply.status_code)
    print(json.dumps(body, indent=2, ensure_ascii=False))
    if reply.status_code not in (200, 201):
        return False, f"WordPress refused: {body.get('message', reply.status_code)}"
    notes = "; ".join(body.get("notes", []))
    return True, f"WordPress: {body.get('status')} #{body.get('id')} ({body.get('post_status')})" + (f". {notes}" if notes else "")


class DealHandler(BaseHTTPRequestHandler):
    def allow_extension(self):
        origin = self.headers.get("Origin", "")
        if origin.startswith("chrome-extension://"):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-UO-Key")
            self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(204)
        self.allow_extension()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def reply(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.allow_extension()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != "/amazon":
            return self.reply(404, {"ok": False, "message": "unknown address"})
        if self.headers.get("X-UO-Key", "") != SERVER_KEY:
            return self.reply(403, {"ok": False, "message": "wrong key"})

        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            return self.reply(400, {"ok": False, "message": "empty or too large"})
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self.reply(400, {"ok": False, "message": "not valid JSON"})
        if not isinstance(data, dict):
            return self.reply(400, {"ok": False, "message": "not valid data"})

        deal, problems = check_amazon_deal(data)
        print(f"\n[{datetime.now():%H:%M:%S}] Amazon {deal['product_id']}: {deal['product_name'][:60]}")
        if problems:
            print("   rejected:", "; ".join(problems))
            return self.reply(422, {"ok": False, "message": "; ".join(problems)})

        print("   writing text...")
        add_text(deal)
        print("   choosing category...")
        add_category(deal)
        add_offers(deal, data.get("offers") if isinstance(data.get("offers"), list) else [])
        print(json.dumps(deal, indent=2, ensure_ascii=False))
        note = "Gemini text OK" if deal["content_source"] == "gemini" else "plain text used: " + "; ".join(deal["text_problems"])
        note += ". Category: " + (" > ".join(deal["category_names"]) or f"none ({deal['category_problem']})")
        note += f". Bank offers: {len(deal['bank_offers'])}"
        if deal["offers_skipped"]:
            note += " (skipped: " + "; ".join(deal["offers_skipped"]) + ")"
        if not SEND:
            return self.reply(200, {"ok": True, "message": f"checked OK (not sent). {note}"})

        ok, message = send_to_wordpress(deal)
        return self.reply(200 if ok else 502, {"ok": ok, "message": f"{note}. {message}"})

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    print(f"Deal server running on http://{HOST}:{PORT}  (only this laptop can reach it)")
    print("Send to WordPress:", SEND)
    print("Press Ctrl + C to stop.")
    try:
        ThreadingHTTPServer((HOST, PORT), DealHandler).serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


# ---------------------------------------------------------------
# PART 1 – Settings
# DEAL_SERVER_KEY comes from .env. The button must send this same key,
# otherwise the server refuses. HOST 127.0.0.1 means the server only
# listens on your own laptop: no other computer or phone can reach it.
# IMAGE_HOSTS are Amazon's own image websites.
#
# PART 2 – check_amazon_deal
# Python checks every fact the button sent, the same idea as Flipkart:
#   - ASIN must be 10 letters/numbers
#   - name must exist and not be crazy long
#   - price and MRP must be numbers, MRP not lower than price
#   - image must be on Amazon's image site
#   - category must exist
# Then it looks in affiliate_links.json (link_store) for the EarnKaro
# link of this ASIN. No saved link = rejected, so a deal can never go
# out without YOUR EarnKaro link.
# It also builds the "deal" dictionary with the same field names as
# Flipkart (product_id, final_price, original_price ...), plus
# price_checked_at, because Amazon prices must show when they were checked.
#
# PART 2b – add_text
# Asks deal_text.py for the description, points, short title and focus
# keyword (Gemini, or the plain fallback). Then Python itself builds
# the SEO title and meta description from its OWN checked numbers,
# with "Price as of <time>, may change", which Amazon requires.
#
# PART 3 – DealHandler
# This is what happens when the button sends data:
#   - only the address /amazon is accepted
#   - the X-UO-Key header must match your key
#   - the data must be real JSON and not too large
#   - then check_amazon_deal runs
# Problems -> the button shows ❌ with the reason.
# All good  -> the deal is printed in this window and the button
# shows ✅. Nothing is sent to WordPress yet.
# log_message is emptied so the window only shows our own lines.
#
# allow_extension / do_OPTIONS: before sending a deal, Chrome first
# asks the server "may a Chrome extension talk to you?" (an OPTIONS
# request). We answer yes ONLY for chrome-extension:// origins. A
# normal website gets no permission, and the key is still required.
#
# PART 3b – send_to_wordpress (only with --send)
# Sends the checked deal to your WordPress plugin, with your
# Application Password from .env, exactly like test_flipkart.py does.
# Helper fields (problems, the raw "About" points, availability) are
# left out. WordPress answers created/updated, the post id and status,
# and that answer is shown in the popup.
# Without --send, nothing ever goes to WordPress.
#
# PART 4 – Starting the server
# ThreadingHTTPServer keeps running and waits for the button,
# until you press Ctrl + C.
# ---------------------------------------------------------------