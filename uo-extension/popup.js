const output = document.getElementById("output");

function readAmazonPage() {
  const clean = (value) => (value || "").replace(/\s+/g, " ").trim();
  const visibleText = (element) => {
    if (!element) return "";
    const copy = element.cloneNode(true);
    copy.querySelectorAll("script, style, noscript").forEach((part) => part.remove());
    return clean(copy.textContent);
  };
  const text = (selector) => visibleText(document.querySelector(selector));
  const toNumber = (value) => {
    const digits = (value || "").replace(/[^0-9.]/g, "").replace(/\.$/, "");
    return digits ? Number(digits) : null;
  };

  const asinFromUrl = location.pathname.match(/\/(?:dp|gp\/product|gp\/aw\/d)\/([A-Z0-9]{10})/i);
  const asin = (document.querySelector("#ASIN")?.value || (asinFromUrl ? asinFromUrl[1] : "")).toUpperCase();

  const PRICE_AREAS = ["#corePriceDisplay_desktop_feature_div", "#corePrice_desktop", "#corePrice_feature_div", "#apex_desktop", "#centerCol"];
  const PRICE_PARTS = [".priceToPay .a-offscreen", ".apexPriceToPay .a-offscreen", ".a-price.aok-align-center .a-offscreen", ".priceToPay .a-price-whole", ".a-price.aok-align-center .a-price-whole"];
  const MRP_PARTS = [".basisPrice .a-offscreen", ".a-price.a-text-price[data-a-strike='true'] .a-offscreen", ".a-text-price .a-offscreen"];

  const findFirst = (parts) => {
    for (const area of PRICE_AREAS) {
      for (const part of parts) {
        const found = clean(document.querySelector(`${area} ${part}`)?.textContent);
        if (/[0-9]/.test(found)) return { text: found, source: `${area} ${part}` };
      }
    }
    return { text: "", source: "" };
  };

  const price = findFirst(PRICE_PARTS);
  let mrp = findFirst(MRP_PARTS);
  if (!mrp.text) {
    for (const area of PRICE_AREAS) {
      const match = visibleText(document.querySelector(area)).match(/M\.R\.P\.?\s*:?\s*₹?\s*([0-9][0-9,]*(?:\.[0-9]+)?)/);
      if (match) {
        mrp = { text: match[1], source: `${area} "M.R.P." text` };
        break;
      }
    }
  }

  const image = document.querySelector("#landingImage, #imgBlkFront");
  let imageUrl = image?.getAttribute("data-old-hires") || "";
  if (!imageUrl && image?.dataset.aDynamicImage) {
    try {
      const sizes = JSON.parse(image.dataset.aDynamicImage);
      imageUrl = Object.keys(sizes).sort((a, b) => sizes[b][0] - sizes[a][0])[0] || "";
    } catch (error) {
      imageUrl = "";
    }
  }
  if (!imageUrl) imageUrl = image?.src || "";

  const category = [...document.querySelectorAll("#wayfinding-breadcrumbs_feature_div li a")]
    .map((link) => clean(link.textContent))
    .filter(Boolean);

  const about = [...document.querySelectorAll("#feature-bullets ul li span.a-list-item, #productFactsDesktopExpander ul li span.a-list-item")]
    .map((point) => visibleText(point))
    .filter((point) => point.length > 3);

  const SKIP_LABELS = ["customer reviews", "best sellers rank", "asin", "date first available", "packer", "importer", "manufacturer", "country of origin", "generic name", "item part number"];
  const specs = [];
  const addSpec = (label, value) => {
    label = clean(label).replace(/[\u200e\u200f:]/g, "").trim();
    value = clean(value).replace(/[\u200e\u200f]/g, "").trim();
    if (!label || !value || label.length > 40 || value.length > 150) return;
    if (SKIP_LABELS.includes(label.toLowerCase())) return;
    if (specs.some((spec) => spec.label.toLowerCase() === label.toLowerCase())) return;
    specs.push({ label, value });
  };

  document.querySelectorAll("#productOverview_feature_div tr").forEach((row) => {
    const cells = row.querySelectorAll("td");
    if (cells.length >= 2) addSpec(visibleText(cells[0]), visibleText(cells[cells.length - 1]));
  });
  document.querySelectorAll("#productDetails_techSpec_section_1 tr, #productDetails_detailBullets_sections1 tr").forEach((row) => {
    addSpec(visibleText(row.querySelector("th")), visibleText(row.querySelector("td")));
  });
  document.querySelectorAll("#detailBullets_feature_div li span.a-list-item").forEach((item) => {
    const parts = item.querySelectorAll(":scope > span");
    if (parts.length >= 2) addSpec(visibleText(parts[0]), visibleText(parts[1]));
  });
  document.querySelectorAll("#productFactsDesktopExpander .a-fixed-left-grid").forEach((row) => {
    addSpec(visibleText(row.querySelector(".a-col-left")), visibleText(row.querySelector(".a-col-right")));
  });

  const OFFER_TITLES = ["Bank Offer", "Cashback", "No Cost EMI", "Partner Offers"];
  const offers = [];
  const addOffer = (title, card) => {
    const full = card.querySelector(".a-truncate-full");
    let offerText = visibleText(full) || visibleText(card);
    offerText = offerText.replace(title, "").replace(/\b\d+\s+offers?\s*›?/i, "").replace(/›/g, "").trim();
    if (offerText && !offers.some((offer) => offer.title === title && !offer.detailed)) offers.push({ title, text: offerText.slice(0, 300), detailed: false });
  };

  document.querySelectorAll('#centerCol [id^="itembox-"], #ppd [id^="itembox-"]').forEach((card) => {
    const title = OFFER_TITLES.find((name) => visibleText(card).startsWith(name));
    if (title) addOffer(title, card);
  });

  if (!offers.length) {
    document.querySelectorAll("#centerCol h6, #centerCol span, #centerCol div").forEach((label) => {
      const title = OFFER_TITLES.find((name) => visibleText(label) === name);
      if (!title) return;
      let card = label.parentElement;
      for (let step = 0; step < 4 && card && visibleText(card).length <= title.length + 10; step += 1) card = card.parentElement;
      if (card) addOffer(title, card);
    });
  }

  // Full offer list: only on the page after you click "15 offers ›" etc.
  const isOfferItem = (element) => /^Offer \d+(?=\D)/.test(visibleText(element)) && visibleText(element).length < 600;
  document.querySelectorAll("div, li, section").forEach((item) => {
    if (!isOfferItem(item) || [...item.children].some(isOfferItem)) return;
    let panel = item.parentElement;
    let title = "";
    while (panel && !title) {
      title = OFFER_TITLES.find((name) => visibleText(panel).startsWith(name)) || "";
      panel = panel.parentElement;
    }
    const heading = [...item.querySelectorAll("*")].find((part) => /^Offer \d+$/.test(visibleText(part)));
    const fullText = visibleText(item);
    const offerText = (heading ? fullText.slice(visibleText(heading).length) : fullText.replace(/^Offer \d+\s*/, ""))
      .replace(/See details\s*›?/gi, "")
      .trim();
    if (offerText && !offers.some((offer) => offer.detailed && offer.text === offerText)) {
      offers.push({ title: title || "Bank Offer", text: offerText.slice(0, 300), detailed: true });
    }
  });

  return {
    store: "amazon",
    offers,
    asin,
    name: text("#productTitle"),
    price: toNumber(price.text),
    price_text: price.text,
    price_source: price.source,
    mrp: toNumber(mrp.text),
    mrp_text: mrp.text,
    mrp_source: mrp.source,
    image_url: imageUrl,
    category,
    about: about.slice(0, 10),
    specs: specs.slice(0, 15),
    availability: text("#availability"),
    page_url: location.origin + location.pathname,
  };
}

function problemsIn(deal) {
  const problems = [];
  if (!/^[A-Z0-9]{10}$/.test(deal.asin)) problems.push("No ASIN found");
  if (!deal.name) problems.push("No product name found");
  if (!deal.price) problems.push("No price found");
  if (!deal.mrp) problems.push("No MRP found (product may have no discount)");
  if (deal.price && deal.mrp && deal.mrp < deal.price) problems.push("MRP is lower than price");
  if (!deal.image_url.startsWith("https://")) problems.push("No product image found");
  if (!deal.category.length) problems.push("No category found");
  return problems;
}

function addRow(label, value) {
  const row = document.createElement("div");
  row.className = "row";
  const name = document.createElement("b");
  name.textContent = label + ": ";
  row.append(name, document.createTextNode(value || "(empty)"));
  output.append(row);
}

function show(deal) {
  output.textContent = "";

  if (deal.image_url) {
    const picture = document.createElement("img");
    picture.src = deal.image_url;
    output.append(picture);
  }

  addRow("ASIN", deal.asin);
  addRow("Name", deal.name);
  addRow("Price", deal.price ? `${deal.price} (${deal.price_text})` : "");
  addRow("MRP", deal.mrp ? `${deal.mrp} (${deal.mrp_text})` : "");
  addRow("Category", deal.category.join(" > "));
  addRow("Availability", deal.availability);
  addRow("Page", deal.page_url);
  addRow("About this item", `${deal.about.length} points`);
  deal.about.slice(0, 3).forEach((point) => addRow("•", point.slice(0, 120)));
  addRow("Specifications", `${deal.specs.length} found`);
  deal.specs.forEach((spec) => addRow(spec.label, spec.value));
  const fullOffers = deal.offers.filter((offer) => offer.detailed);
  addRow("Offer boxes", `${deal.offers.length - fullOffers.length} found`);
  addRow("Full offer list", fullOffers.length ? `${fullOffers.length} offers read` : "not open (click \"15 offers ›\" first to include bank offers)");
  fullOffers.slice(0, 5).forEach((offer) => addRow(offer.title, offer.text.slice(0, 120)));
  addRow("Price found by", deal.price_source);
  addRow("MRP found by", deal.mrp_source);

  const problems = problemsIn(deal);
  const status = document.createElement("p");
  status.className = problems.length ? "bad" : "good";
  status.textContent = problems.length ? "❌ " + problems.join(" | ") : "✅ Everything found";
  output.append(status);

  if (!problems.length) {
    const button = document.createElement("button");
    button.textContent = "Send to UpcomingOffer";
    button.addEventListener("click", () => sendDeal(deal, button));
    output.append(button);
  }
}

async function sendDeal(deal, button) {
  button.disabled = true;
  button.textContent = "Sending…";
  const answer = document.createElement("p");
  output.append(answer);

  try {
    const response = await fetch(`${SERVER_URL}/amazon`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-UO-Key": SERVER_KEY },
      body: JSON.stringify(deal),
    });
    const reply = await response.json();
    answer.className = reply.ok ? "good" : "bad";
    answer.textContent = (reply.ok ? "✅ " : "❌ ") + reply.message;
  } catch (error) {
    answer.className = "bad";
    answer.textContent = "❌ Deal server is not running on your laptop.";
  }
  button.textContent = "Send to UpcomingOffer";
  button.disabled = false;
}

async function main() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const host = tab?.url ? new URL(tab.url).hostname : "";
  if (host !== "www.amazon.in" && host !== "amazon.in") {
    output.textContent = "Open an Amazon.in product page first.";
    return;
  }

  try {
    const [result] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: readAmazonPage });
    show(result.result);
  } catch (error) {
    output.textContent = "Could not read this page: " + error.message;
  }
}

main();