r"""
AliExpress search-results scrape through the running camofox server.
Usage: python aliexpress_search.py "search query" [domain]
  domain defaults to de.aliexpress.com for EUR pricing / Germany relevance

Prints the rendered search-results text (prices, seller/shipping info as shown
on the results page) followed by the distinct product links found on the page.
Remember: a search-result price can differ from a specific variant's real
price — see aliexpress_variants.py before trusting any one listing's price.
"""
import sys
import urllib.parse

from camofox_client import evaluate, temp_tab

sys.stdout.reconfigure(encoding="utf-8")
query = sys.argv[1]
domain = sys.argv[2] if len(sys.argv) > 2 else "de.aliexpress.com"
url = f"https://{domain}/wholesale?SearchText=" + urllib.parse.quote_plus(query)

READ_PAGE = """
({text: document.body.innerText,
  links: Array.from(document.querySelectorAll("a[href*='/item/']"))
              .map(e => ({href: e.href, text: e.innerText}))})
"""

with temp_tab(url, 4000) as tab:
    page = evaluate(tab, READ_PAGE)
    print("=== rendered search results text ===")
    print(page["text"][:8000])

    links = page["links"]
    seen = set()
    print("")
    print("=== distinct product links ===")
    for l in links:
        href = l["href"].split("?")[0]
        if href in seen or not l["text"].strip():
            continue
        seen.add(href)
        print(f"{href} | {l['text'][:100]}")
