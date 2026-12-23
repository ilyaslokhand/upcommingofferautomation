
import requests
import json
from urllib.parse import urlparse, parse_qs
from bs4 import BeautifulSoup

affiliate_url = "https://myntra.bitiy.in/tWY8PkF"

try:
    # Step 1: Resolve affiliate link
    response = requests.get(affiliate_url, timeout=30)
    response.raise_for_status()

    print("HTTP status:", response.status_code)
    print("Redirected URL:", response.url)

    parsed = urlparse(response.url)
    query = parse_qs(parsed.query)

    product_url = query.get("dl", [""])[0]

    print("Tracking host:", parsed.hostname)
    print("Product URL:", product_url)

    # Step 2: Validate product URL
    parsed_product = urlparse(product_url)

    if parsed_product.hostname != "www.myntra.com":
        raise SystemExit("Unexpected product host")

    product_id = parsed_product.path.strip("/")

    if not product_id.isdigit():
        raise SystemExit("Invalid product ID")

    clean_url = f"https://www.myntra.com/{product_id}"

    print("Product ID:", product_id)
    print("Clean URL:", clean_url)

    # Step 3: Fetch product page
    print("\nOpening Myntra product page...")

    page_response = requests.get(
        clean_url,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30
    )

    print("Page status:", page_response.status_code)
    print("Final URL:", page_response.url)
    print("Content-Type:", page_response.headers.get("Content-Type"))
    print("Page size:", len(page_response.text))

    page_response.raise_for_status()

    # Step 4: Extract JSON-LD
    soup = BeautifulSoup(page_response.text, "html.parser")

    scripts = soup.find_all(
        "script",
        type="application/ld+json"
    )

    print("\nJSON-LD blocks found:", len(scripts))

    for index, script in enumerate(scripts):
        print(f"\nJSON-LD Block {index + 1}:")

        try:
            data = json.loads(
                script.get_text(),
                strict=False
            )

            print(json.dumps(
                data,
                indent=2,
                ensure_ascii=False
            ))

        except json.JSONDecodeError as error:
            print("Invalid JSON:", error)
            print("Raw content:")
            print(script.get_text()[:10000])

except requests.RequestException as error:
    print("Request failed:", error)
