r"""
One-off page fetch through the running camofox server.
Usage: python fetch.py <url> [wait_ms] [char_limit]

Prints the page title and the visible body text (JS-rendered), bypassing
JS-only content and common bot-detection (Amazon/Walmart-style) that plain
WebFetch cannot get past.
"""
import sys

from camofox_client import evaluate, temp_tab

sys.stdout.reconfigure(encoding="utf-8")
url = sys.argv[1]
wait_ms = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
char_limit = int(sys.argv[3]) if len(sys.argv) > 3 else 6000

with temp_tab(url, wait_ms) as tab:
    page = evaluate(tab, "({title: document.title, text: document.body.innerText})")
    print("=== TITLE ===")
    print(page["title"])
    print(f"=== BODY TEXT (first {char_limit} chars) ===")
    print(page["text"][:char_limit])
