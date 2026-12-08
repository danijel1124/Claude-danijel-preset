r"""
Amazon search-results price scrape through the running camofox server
(bypasses bot-blocking that breaks plain WebFetch on amazon.com/.de).
Usage: python amazon_search.py "search query" [amazon_domain]
  amazon_domain defaults to amazon.de (use amazon.com for US pricing/availability)

Prints up to 15 results as: price | title | https://<domain>/dp/<ASIN>
"""
import sys
import urllib.parse

from camofox_client import evaluate, temp_tab

sys.stdout.reconfigure(encoding="utf-8")
query = sys.argv[1]
domain = sys.argv[2] if len(sys.argv) > 2 else "amazon.de"
url = f"https://www.{domain}/s?k=" + urllib.parse.quote_plus(query)

READ_RESULTS = """
Array.from(document.querySelectorAll('div[data-component-type="s-search-result"]')).map(r => {
  const t = r.querySelector('h2 span');
  const p = r.querySelector('span.a-price > span.a-offscreen');
  return {title: t ? t.innerText : '(no title)',
          price: p ? p.textContent : '(no price)',
          asin: r.getAttribute('data-asin') || ''};
})
"""

with temp_tab(url, 3000) as tab:
    results = evaluate(tab, READ_RESULTS)
    print(f"=== {len(results)} results found ===")
    for r in results[:15]:
        print(f"- {r['price']} | {r['title'][:90]} | https://www.{domain}/dp/{r['asin']}")
