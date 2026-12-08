r"""
Lists the distinct /item/ product links (with link text) of a page.
Usage: python extract_links.py "<url>"
"""
import sys

from camofox_client import evaluate, temp_tab

sys.stdout.reconfigure(encoding="utf-8")
url = sys.argv[1]

READ_LINKS = """
Array.from(document.querySelectorAll("a[href*='/item/']"))
     .map(e => ({href: e.href, text: e.innerText}))
"""

with temp_tab(url, 4000) as tab:
    links = evaluate(tab, READ_LINKS)
    seen = set()
    for l in links:
        href = l["href"].split("?")[0]
        if href in seen or not l["text"].strip():
            continue
        seen.add(href)
        print(f"{href} | {l['text'][:120]}")
