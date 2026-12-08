r"""
Check an AliExpress product's SKU/variant dropdown(s) — critical before trusting
the headline price. AliExpress shows one price for whichever variant happens to
be pre-selected/default; other variants (different price, different bundle
contents, or sold out) are easy to miss with a plain text scrape.

Usage: python aliexpress_variants.py "<product url>"

Prints each variant option found (name + sold-out status). Does NOT reliably
print the price per variant (that updates via JS on click, not present in the
static markup) — for exact per-variant pricing, open the page in a topic tab of
the persistent browser, click each option by ref and re-read the price.
"""
import sys

from camofox_client import evaluate, temp_tab

sys.stdout.reconfigure(encoding="utf-8")
url = sys.argv[1]

READ_VARIANTS = """
Array.from(document.querySelectorAll('[data-sku-col]')).map(c => {
  const img = c.querySelector('img');
  return {classes: c.getAttribute('class') || '',
          label: img ? (img.getAttribute('alt') || '') : (c.innerText || '').trim()};
})
"""

with temp_tab(url, 4000) as tab:
    cols = evaluate(tab, READ_VARIANTS)

    print("=== variant/SKU options found ===")
    if not cols:
        print("(none found — page may use a different markup, or has no variants)")
    for c in cols:
        classes = c["classes"]
        sold_out = "soldOut" in classes or "sold-out" in classes
        selected = "selected" in classes
        label = c["label"]
        flags = []
        if selected:
            flags.append("AKTUELL AUSGEWÄHLT")
        if sold_out:
            flags.append("AUSVERKAUFT")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        print(f"- {label}{flag_str}")

    print("")
    print("=== reminder ===")
    print("The headline price scraped from the page text corresponds ONLY to the")
    print("variant marked 'AKTUELL AUSGEWÄHLT' above. A cheaper-looking price can be")
    print("for an adapter-only / smaller-capacity / bundle-missing variant, while the")
    print("one you actually want may cost more or be sold out entirely.")
