import json
import os
import re
import time
from html import escape

import requests
from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

GEMINI_RULES = """You write short product text for an Indian deals website.
Use ONLY the facts given. Never invent features, numbers, offers or claims.
Never mention price, MRP, discount, the rupee sign, ratings, reviews, stars, bestseller status, stock or delivery.
Write simple, clear English. Write numbers as digits, exactly as they appear in the facts.
description: one paragraph of 30 to 45 words.
points: 3 to 5 short points, each under 12 words, each based on one fact.
short_title: brand + product type + one key detail, under 60 characters.
focus_keyword: 2 to 4 words a shopper would type into Google."""

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "description": {"type": "STRING"},
        "points": {"type": "ARRAY", "items": {"type": "STRING"}},
        "short_title": {"type": "STRING"},
        "focus_keyword": {"type": "STRING"},
    },
    "required": ["description", "points", "short_title", "focus_keyword"],
}

BANNED_WORDS = re.compile(
    r"\b(best|lowest|cheapest|guarantee\w*|hurry|limited|rating\w*|reviews?|stars?|bestseller|"
    r"discount\w*|offer\w*|deal|sale|price\w*|mrp|rs|inr|free|stock)\b|₹|%",
    re.IGNORECASE,
)

NUMBER_WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11",
    "twelve": "12", "dozen": "12", "single": "1", "double": "2", "twin": "2",
}


def clean_number(number):
    number = number.replace(",", "")
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    return number


def numbers_in(text):
    text = re.sub(
        r"\b(" + "|".join(NUMBER_WORDS) + r")\b",
        lambda match: NUMBER_WORDS[match.group(1).lower()],
        text,
        flags=re.IGNORECASE,
    )
    return {clean_number(n) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def shorten(text, limit):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-|")


def facts_of(deal):
    lines = [f"Product name: {deal['product_name']}"]
    if deal.get("category_trail"):
        lines.append("Category: " + " > ".join(deal["category_trail"]))
    for spec in deal.get("specifications", []):
        lines.append(f"{spec['label']}: {spec['value']}")
    for point in deal.get("about", []):
        lines.append(f"About: {point}")
    return "\n".join(lines)


def check_gemini_text(content, facts):
    problems = []
    description = " ".join(str(content.get("description", "")).split())
    points = [" ".join(str(p).split()) for p in content.get("points", []) if str(p).strip()]
    short_title = " ".join(str(content.get("short_title", "")).split())
    focus_keyword = " ".join(str(content.get("focus_keyword", "")).split())

    words = len(description.split())
    if not 25 <= words <= 55:
        problems.append(f"description has {words} words")
    if not 3 <= len(points) <= 5:
        problems.append(f"{len(points)} points instead of 3 to 5")
    if any(len(p.split()) > 15 for p in points):
        problems.append("a point is too long")
    if not 10 <= len(short_title) <= 70:
        problems.append("short title has the wrong length")
    focus_keyword = " ".join(focus_keyword.split()[:5])
    if not focus_keyword:
        problems.append("focus keyword is empty")

    all_text = " ".join([description, short_title, focus_keyword] + points)
    banned = BANNED_WORDS.search(all_text)
    if banned:
        problems.append(f"banned word: {banned.group(0)!r}")

    invented = numbers_in(all_text) - numbers_in(facts)
    if invented:
        problems.append(f"numbers not in the facts: {', '.join(sorted(invented))}")

    cleaned = {
        "description": description,
        "points": points,
        "short_title": shorten(short_title, 60),
        "focus_keyword": focus_keyword.lower(),
    }
    return cleaned, problems


def ask_gemini(facts):
    for attempt in range(2):
        reply = call_gemini(facts)
        if reply.status_code in (429, 500, 503) and attempt == 0:
            time.sleep(5)
            continue
        break
    if reply.status_code != 200:
        try:
            reason = reply.json().get("error", {}).get("message", "")
        except ValueError:
            reason = ""
        raise ValueError(f"Gemini status {reply.status_code}: {reason[:150]}")
    text = reply.json()["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def call_gemini(facts):
    return requests.post(
        GEMINI_URL,
        headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
        json={
            "systemInstruction": {"parts": [{"text": GEMINI_RULES}]},
            "contents": [{"role": "user", "parts": [{"text": facts}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": SCHEMA,
                "temperature": 0.4,
            },
        },
        timeout=60,
    )


def template_text(deal):
    name = deal["product_name"]
    points = [f"{s['label']}: {s['value']}" for s in deal.get("specifications", [])][:4]
    return {
        "description": f"{shorten(name, 150)}.",
        "points": points,
        "short_title": shorten(name, 60),
        "focus_keyword": " ".join(name.lower().split()[:4]),
    }


def write_text(deal):
    facts = facts_of(deal)
    content, source, problems = None, "template", []

    rejected = None
    if GEMINI_API_KEY:
        try:
            content, problems = check_gemini_text(ask_gemini(facts), facts)
            source = "gemini"
            if problems:
                rejected = content
        except ValueError as error:
            problems = [f"Gemini failed: {error}"]
        except (requests.RequestException, KeyError, IndexError) as error:
            problems = [f"Gemini failed: {type(error).__name__}"]
    else:
        problems = ["GEMINI_API_KEY missing in .env"]

    if problems:
        content, source = template_text(deal), "template"

    return {
        "short_title": content["short_title"],
        "focus_keyword": content["focus_keyword"],
        "product_description": f"<p>{escape(content['description'])}</p>",
        "more_about": "<ul>" + "".join(f"<li>{escape(p)}</li>" for p in content["points"]) + "</ul>",
        "content_source": source,
        "text_problems": problems,
        "gemini_rejected": rejected,
    }


# ---------------------------------------------------------------
# PART 1 – Settings and rules
# The Gemini key and model come from .env, the same as Flipkart.
# GEMINI_RULES tells Gemini exactly what to write and what never to
# write: no prices, no ₹, no ratings or reviews (Amazon forbids those),
# no invented facts. SCHEMA forces Gemini to answer in a fixed shape:
# description, points, short_title, focus_keyword.
#
# PART 2 – The banned-word list
# Python, not Gemini, has the last word. If Gemini writes "best",
# "lowest", "offer", "rating", ₹, % and similar words, the text is
# thrown away. Prices and offers come only from Python's own checked
# numbers, never from Gemini.
#
# PART 3 – The number check
# numbers_in finds every number in a text. Number words like "two"
# or "dozen" are first turned into digits, so Gemini can't sneak a
# number past us in words. "14.0" and "14" count as the same number.
# Every number Gemini writes must also appear in the facts, otherwise
# Gemini invented it and the text is thrown away.
#
# PART 4 – facts_of
# Builds the list of facts we give Gemini: name, category,
# specifications and the "About this item" points from the page.
# Gemini rewrites these in its own words, so we never copy Amazon's
# text onto the website.
#
# PART 5 – check_gemini_text
# Checks length (30-45 words, with a little room either side),
# 3 to 5 points, title size, banned words and numbers.
# A focus keyword longer than 5 words is simply cut to 5 words
# instead of throwing the whole text away.
# It also tidies spaces and makes the keyword lowercase.
#
# PART 6 – ask_gemini / call_gemini
# call_gemini sends the facts and rules to Gemini. ask_gemini reads the
# JSON answer. If Google is busy (status 429, 500 or 503) it waits
# 5 seconds and tries ONE more time. Any other problem is reported
# with Google's own status number and reason, so we can see why.
#
# PART 7 – template_text (the safe fallback)
# If Gemini is down or its text fails any check, we don't guess: we
# use a plain text made only from the product name and specifications.
# content_source becomes "template", so WordPress keeps that deal as
# a draft for you to check (the same rule as Flipkart).
#
# PART 8 – write_text
# If Gemini's text was rejected, "gemini_rejected" keeps what Gemini
# wrote, so we can see in the window WHY it failed and tune the rules.
# Runs everything and returns ready HTML for the website:
# product_description as one <p>, more_about as a <ul> list.
# escape() makes sure no stray HTML from anywhere gets in.
# ---------------------------------------------------------------