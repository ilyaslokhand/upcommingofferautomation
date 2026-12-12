import re
import sys
from urllib.parse import urlparse, parse_qs, urljoin

import requests

EARNKARO_HOSTS = {"bitli.in", "trackingv3.linkredirect.in", "linkredirect.in"}
AMAZON_HOSTS = {"www.amazon.in", "amazon.in"}
ASIN_PATTERN = re.compile(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})(?:[/?]|$)", re.IGNORECASE)
MAX_STEPS = 5


def asin_from_amazon_url(url):
    parts = urlparse(url)
    if parts.scheme != "https" or parts.hostname not in AMAZON_HOSTS:
        raise ValueError(f"not an amazon.in link: {parts.hostname}")
    match = ASIN_PATTERN.search(parts.path + "/")
    if not match:
        raise ValueError("not a single Amazon product (no ASIN in the link)")
    return match.group(1).upper()


def resolve_earnkaro(link):
    url = link.strip()
    for _ in range(MAX_STEPS):
        parts = urlparse(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("link must be http(s) with a domain")

        if parts.hostname in AMAZON_HOSTS:
            return asin_from_amazon_url(url)

        if parts.hostname not in EARNKARO_HOSTS:
            raise ValueError(f"unexpected site in the link: {parts.hostname}")

        destination = parse_qs(parts.query).get("dl", [""])[0]
        if destination:
            return asin_from_amazon_url(destination)

        try:
            response = requests.get(url, allow_redirects=False, timeout=30)
        except requests.RequestException as error:
            raise ValueError(f"could not open the link ({type(error).__name__})")

        next_url = response.headers.get("Location")
        if response.status_code not in (301, 302, 303, 307, 308) or not next_url:
            raise ValueError(f"no redirect and no dl link (status {response.status_code})")
        url = urljoin(url, next_url)

    raise ValueError("too many redirects")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python earnkaro_resolver.py <bitli.in link>")

    try:
        asin = resolve_earnkaro(sys.argv[1])
    except ValueError as error:
        raise SystemExit(f"Rejected: {error}")

    print("ASIN:", asin)
    print("EarnKaro link:", sys.argv[1].strip())


# ---------------------------------------------------------------
# PART 1 – The settings
# We only trust EarnKaro's own sites (bitli.in and linkredirect.in)
# and amazon.in. ASIN_PATTERN finds the 10-character product code in
# an Amazon address like /dp/B08437DZDP.
#
# PART 2 – Reading the ASIN from an Amazon address
# asin_from_amazon_url checks the address is https amazon.in and
# pulls out the ASIN. A search or category page has no ASIN, so it
# is rejected, the same as Flipkart category links.
#
# PART 3 – Following the EarnKaro link step by step
# resolve_earnkaro opens the link WITHOUT following it automatically
# (allow_redirects=False) and reads where it points (Location).
# It repeats up to 5 times. Two ways to finish:
#   - the link has "dl=<amazon address>" inside it: read the ASIN
#     from that and stop, without ever opening Amazon
#   - the next address IS amazon.in: read the ASIN from the address
#     itself, and again never open the Amazon page
# If the chain goes to any other site, we stop.
#
# PART 4 – Errors
# Problems are raised as ValueError, not SystemExit, so the Telegram
# bot can later catch them and reply to you instead of crashing.
# When you run this file directly, they are printed as "Rejected: ...".
#
# PART 5 – The result
# We print the ASIN and your EarnKaro link. The EarnKaro link is the
# one that will go on your website (no more upcomingoffer-21 tag).
# ---------------------------------------------------------------