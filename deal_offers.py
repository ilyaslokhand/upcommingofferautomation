import re

BANKS = [
    "Amazon Pay ICICI", "Amazon Pay UPI", "Amazon Pay Later", "Flipkart Axis", "HDFC", "ICICI", "SBI", "Axis", "Kotak", "IDFC FIRST",
    "IndusInd", "Yes Bank", "RBL", "AU", "Federal", "Bank of Baroda", "BOBCARD", "OneCard",
    "HSBC", "Standard Chartered", "American Express", "Amex", "Citi", "DBS", "Canara", "PNB",
]
SKIP_TITLES = {"Partner Offers", "No Cost EMI"}
MONEY = r"(?:₹|Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]+)?)"


def money(text):
    return round(float(text.replace(",", "")))


def find_bank(text):
    for bank in BANKS:
        if re.search(r"\b" + re.escape(bank) + r"\b", text, re.IGNORECASE):
            return bank
    return ""


def minimum_purchase(text):
    spend = re.search(r"(?:shop|purchase|spend|order|buy)\w*\s+(?:for|of|worth)\s+" + MONEY + r"\s*(?:or more|and above|or above)", text, re.IGNORECASE)
    if spend:
        return money(spend.group(1))
    match = re.search(
        r"(?:min(?:imum)?\.?\s*(?:purchase|order|transaction)?(?:\s*value)?\s*(?:of)?|orders?\s*(?:of|above|over)|above|over)\s*" + MONEY,
        text,
        re.IGNORECASE,
    )
    return money(match.group(1)) if match else ""


def read_offer(title, text, price):
    if title in SKIP_TITLES:
        return None, f"{title}: not a direct discount"

    text = " ".join(text.replace("…", " ").split())
    bank = find_bank(text)
    if not bank:
        return None, f"{title}: no bank or card named"

    emi_free = re.sub(r"non[- ]?EMI|not (?:applicable|valid) on EMI", "", text, flags=re.IGNORECASE)
    if re.search(r"(?<![-\w])EMI\b", emi_free):
        return None, f"{bank} {title}: only on EMI"

    min_purchase = minimum_purchase(text)
    if min_purchase and min_purchase > price:
        return None, f"{bank} {title}: needs a purchase of ₹{min_purchase:,}"

    percent = re.search(r"([0-9]{1,2}(?:\.[0-9]+)?)\s*%", text)
    upto = re.search(r"up\s*to\s*" + MONEY, text, re.IGNORECASE)
    flat = re.search(MONEY, text)

    if percent:
        all_percents = [float(p) for p in re.findall(r"([0-9]{1,2}(?:\.[0-9]+)?)\s*%", text)]
        lowest = min(all_percents) if re.search(r"prime|for others", text, re.IGNORECASE) else all_percents[0]
        discount_value = f"{lowest:g}%"
        max_discount = money(upto.group(1)) if upto else ""
    elif upto:
        discount_value = f"Up to ₹{money(upto.group(1)):,}"
        max_discount = money(upto.group(1))
    elif flat:
        discount_value = f"₹{money(flat.group(1)):,}"
        max_discount = money(flat.group(1))
    else:
        return None, f"{title}: no amount found"

    if isinstance(max_discount, int) and max_discount >= price:
        return None, f"{title}: discount is not smaller than the price"

    offer_type = "Cashback" if re.search(r"cashback", title + " " + text, re.IGNORECASE) else "Instant Discount"
    return {
        "bank_name": bank,
        "offer_type": offer_type,
        "discount_value": discount_value,
        "min_purchase": min_purchase,
        "max_discount": max_discount,
        "offer_text": text[:250],
    }, None


def add_offers(deal, page_offers):
    offers, skipped = [], []
    items = [i for i in page_offers[:60] if isinstance(i, dict)]
    detailed = [i for i in items if i.get("detailed") is True]

    for item in items:
        if item.get("detailed") is not True and str(item.get("title")) not in SKIP_TITLES:
            if not detailed:
                skipped.append(f"{item.get('title')}: open its offer list to check the minimum purchase")

    reasons = set()
    for item in detailed:
        offer, reason = read_offer(str(item.get("title", "")), str(item.get("text", "")), deal["final_price"])
        if reason:
            reasons.add(reason)
        elif not any(o["bank_name"] == offer["bank_name"] and o["offer_type"] == offer["offer_type"]
                     and o["discount_value"] == offer["discount_value"] for o in offers):
            offers.append(offer)

    offers.sort(key=lambda o: o["max_discount"] if isinstance(o["max_discount"], int) else 0, reverse=True)
    deal["bank_offers"] = offers[:5]
    deal["offers_skipped"] = skipped + sorted(reasons)


# ---------------------------------------------------------------
# PART 1 – Settings
# BANKS is the list of bank and card names we recognise.
# SKIP_TITLES are Amazon boxes that are not a real price drop for the
# buyer: "Partner Offers" (GST invoice for businesses) and "No Cost EMI"
# (it only spreads the payment, the price stays the same).
# MONEY finds amounts like ₹1,000.00, Rs. 500 or INR 250.
#
# PART 2 – Small helpers
# money turns "1,000.00" into 1000. find_bank finds which bank or card
# the offer is for (including Amazon Pay UPI / ICICI / Later).
# minimum_purchase finds rules like "on orders above ₹5,000",
# "min purchase value INR 2490" or "when you shop for Rs. 750 or more".
#
# PART 3 – read_offer: your rule, only offers the buyer gets directly
# An offer is SKIPPED when:
#   - it is a Partner Offer or No Cost EMI
#   - no bank or card is named (we never guess)
#   - it only works on EMI ("6month and above EMI Trxn").
#     "Non-EMI Trxn" and "Not applicable on EMI orders" are fine.
#   - it needs a minimum purchase bigger than this product's price
#   - no amount is found
#   - the discount is as big as the price (something is wrong)
# Otherwise it becomes one bank offer, the same shape as Flipkart's:
#   "10% ... up to ₹1,500"  -> discount_value "10%", max_discount 1500
#   "Upto ₹1,000 discount"  -> discount_value "Up to ₹1,000", max 1000
#   "Flat ₹500 off"         -> discount_value "₹500", max 500
# "5% for Prime members, 3% for others" -> we show 3%, the amount
# EVERY buyer gets, never the Prime-only number.
# offer_type is "Cashback" when the offer says cashback, otherwise
# "Instant Discount".
#
# PART 4 – add_offers
# The small Offers boxes ("Upto ₹1,000 on HDFC") are Amazon's best-case
# summary and hide the minimum purchase, so they are NEVER used.
# Only the FULL list counts (the one that opens when you click
# "15 offers ›"; the button marks those offers as detailed).
# No full list open -> no bank offers, and the popup tells you why.
# From the full list we keep the offers that pass read_offer, drop
# duplicates, and keep the 5 biggest. Reasons for skipped offers are
# shown in the popup.
# ---------------------------------------------------------------