import json
import os
from datetime import datetime

LINKS_FILE = "affiliate_links.json"


def load_links():
    try:
        with open(LINKS_FILE, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return {}


def save_link(store, product_id, link):
    links = load_links()
    links[f"{store}:{product_id}"] = {
        "link": link,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
    }
    temporary = LINKS_FILE + ".tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(links, file, indent=2)
    os.replace(temporary, LINKS_FILE)


def find_link(store, product_id):
    return load_links().get(f"{store}:{product_id}", {}).get("link")


# ---------------------------------------------------------------
# PART 1 – The notebook file
# All saved links live in one small file, affiliate_links.json, in your
# project folder. It looks like this:
#   {
#     "amazon:B08437DZDP": {"link": "https://bitli.in/8ehpRU2",
#                           "saved_at": "2026-11-05T11:54:00"}
#   }
# The key is "store:product id", so later AJIO and Myntra can be saved
# in the same file without mixing up with Amazon.
#
# PART 2 – load_links
# Opens the file and reads it. If the file doesn't exist yet (first
# run) or is broken, it simply returns an empty notebook.
#
# PART 3 – save_link
# Adds or replaces one product's link, with the time it was saved.
# If you post the same product again with a new link, the new link
# wins. We first write to a ".tmp" file and then swap it in with
# os.replace, so the file is never half-written if two programs
# (the bot and, later, the button server) touch it at the same time.
#
# PART 4 – find_link
# Given a store and product id, returns the saved link, or None if
# you never posted that product in the channel.
# ---------------------------------------------------------------