"""
AliExpress scraper running through the local camofox server (persistent profile of
user "claude", so an AliExpress login survives restarts).

--login opens the AliExpress login page in a tab that stays open; it is only useful
while the server runs visibly (camofox-start.ps1 -Visible). Normal runs reuse the
logged-in session.

Usage:
    python ali_search.py "water dispenser compressor"
    python ali_search.py --login
    python ali_search.py --item 1005009118685916
"""
import sys, re, json, time, os
sys.path.insert(0, os.path.join(os.path.expanduser("~"), ".claude", "skills", "camoufox-fetch-usage"))
from camofox_client import USER_ID, evaluate, request, temp_tab

READ_PAGE = "({title: document.title, html: document.documentElement.outerHTML})"

def search(query: str, max_results: int = 20, sort: str = "price_asc") -> list[dict]:
    """Suche auf AliExpress, gib Produktliste zurück."""
    encoded = query.replace(" ", "+")
    url = (
        f"https://www.aliexpress.com/w/wholesale-{encoded.replace('+','-')}.html"
        f"?SearchText={encoded}&SortType={sort}"
    )

    results = []
    with temp_tab(url, 4000) as tab:
        page = evaluate(tab, READ_PAGE)

        if "captcha" in page["title"].lower():
            print("CAPTCHA erkannt — starte mit --login um Session zu erneuern.")
            return []

        html = page["html"]

        # Item-IDs → Produkt-URLs
        item_ids = list(dict.fromkeys(re.findall(r'/item/(\d{10,})', html)))

        # Preise (USD oder EUR)
        raw_prices = re.findall(r'(?:US\s*\$|€)\s*([\d,\.]+)', html)

        # Titel aus JSON-Daten
        raw_titles = re.findall(r'"title"\s*:\s*"([^"]{20,200})"', html)

        print(f"Gefunden: {len(item_ids)} Items, {len(raw_prices)} Preise")

        for i, item_id in enumerate(item_ids[:max_results]):
            results.append({
                "item_id": item_id,
                "url": f"https://www.aliexpress.com/item/{item_id}.html",
                "price_raw": raw_prices[i] if i < len(raw_prices) else "",
                "title_raw": raw_titles[i] if i < len(raw_titles) else "",
            })

    return results


def get_product(item_id: str) -> dict:
    """Lade eine einzelne Produktseite und extrahiere Details."""
    url = f"https://www.aliexpress.com/item/{item_id}.html"
    with temp_tab(url, 4000) as tab:
        html = evaluate(tab, READ_PAGE)["html"]

        # Structured data (JSON-LD oder eingebettetes JSON)
        price  = re.search(r'"price"\s*:\s*"?([\d\.]+)"?', html)
        title  = re.search(r'"subject"\s*:\s*"([^"]{10,200})"', html)
        rating = re.search(r'"averageStar"\s*:\s*"?([\d\.]+)"?', html)
        orders = re.search(r'"tradeCount"\s*:\s*"?(\d+)"?', html)
        desc   = re.search(r'"description"\s*:\s*"([^"]{20,500})"', html)

        specs = {}
        for m in re.finditer(r'"attrName"\s*:\s*"([^"]+)"\s*,\s*"attrValue"\s*:\s*"([^"]+)"', html):
            specs[m.group(1)] = m.group(2)

        return {
            "item_id": item_id,
            "url": url,
            "title": title.group(1) if title else "",
            "price_usd": price.group(1) if price else "",
            "rating": rating.group(1) if rating else "",
            "orders": orders.group(1) if orders else "",
            "description": desc.group(1)[:300] if desc else "",
            "specs": specs,
        }


def do_login():
    """Opens the login page in a persistent tab (session group "aliexpress-login")."""
    tab = request("POST", "/tabs", {"userId": USER_ID, "sessionKey": "aliexpress-login",
                                    "url": "https://login.aliexpress.com/"})
    print(f"Login-Tab geöffnet: {tab['tabId']}")
    print("Nur sichtbar, wenn der Server mit -Visible läuft. Nach dem Einloggen den Server")
    print("mit camofox-stop.ps1 beenden: erst dann wird die Sitzung gespeichert.")


if __name__ == "__main__":
    args = sys.argv[1:]

    if not args or "--help" in args:
        print(__doc__)
        sys.exit(0)

    if "--login" in args:
        do_login()
        sys.exit(0)

    if "--asin" in args or "--item" in args:
        idx = args.index("--asin") if "--asin" in args else args.index("--item")
        item_id = args[idx + 1]
        result = get_product(item_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0)

    # Suche
    query = " ".join(args)
    print(f"Suche: '{query}'")
    results = search(query)
    if results:
        print(f"\n{len(results)} Ergebnisse:\n")
        for r in results:
            print(f"  [{r['item_id']}] {r['price_raw']:>10}  {r['title_raw'][:80]}")
            print(f"    {r['url']}")
    else:
        print("Keine Ergebnisse. Ggf. --login nötig.")
