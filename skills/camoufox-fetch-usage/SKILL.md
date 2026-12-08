---
name: camoufox-fetch-usage
description: >
  Default web browser on every machine: a persistent, locally running Camoufox
  (stealth Firefox) controlled through the camofox-browser server and its MCP
  tools (camofox_create_tab, camofox_snapshot, camofox_click, camofox_type,
  camofox_scroll, camofox_navigate, camofox_list_tabs, ...). Use it whenever a
  task needs to read or interact with web pages: shop/price lookups, spec pages,
  docs, logins, multi-step navigation, bot-blocked or JS-only pages. Start the
  server on the first web need of a session and keep it running until the user
  says the browser is no longer needed. One-off page fetch scripts and the
  former /scrape scrapers remain available for single reads.
  Installation and checks: skill camoufox-fetch-setup.
license: internal
---

# Camoufox: stealth browser for bot-blocked and JS-only pages

Camoufox is a stealth-hardened Firefox fork that renders real JavaScript and evades
the bot checks that make WebFetch return a 500, a captcha/"hold the button" page, or
an empty SPA shell. Installing it on a machine: skill `camoufox-fetch-setup`.

If the start script for this OS or `~/.claude/camofox-browser` is missing, the
machine is not set up yet: use the interim tool named in `machines/<name>.md` and
see `camoufox-fetch-setup`.

## Persistent browser (the default way to browse)

camofox-browser (github.com/jo-inc/camofox-browser, MIT) is a Node REST server that
keeps one Camoufox instance running and exposes it as MCP tools. The MCP adapter is
registered at user scope as `camofox-browser` with `CAMOFOX_USER_ID=claude`, so
cookies and logins persist across Claude sessions (`~/.camofox/profiles/`). The MCP
adapter only talks to the REST server; the server itself must be running.

Lifecycle:
- **Start** on the first web need of a session, as a background task (never wait on it):
  - Windows:
    `powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.claude\skills\camoufox-fetch-usage\camofox-start.ps1"`
  - Linux/macOS: `~/.claude/skills/camoufox-fetch-usage/camofox-start.sh`

  It exits at once if a server already answers on `127.0.0.1:9377`. Telemetry is off,
  the API listens on loopback only, idle and tab timeouts are disabled.
- **Keep it running** until the user says the browser is no longer needed. Then run
  `camofox-stop.ps1` (Linux/macOS: `camofox-stop.sh`, same folder): it closes the
  sessions through `POST /stop` (this saves cookies/localStorage) and then ends the
  recorded node process.
- **Stop or restart only on the user's word.** A login/captcha switch the user has
  confirmed counts; never stop or restart on own initiative (global rule: no ending of
  processes without explicit approval). A hard kill instead of `camofox-stop.ps1` loses
  all session state since the server started, because with session timeouts disabled
  storage is only saved on `/stop`. Claude Code refuses to exit while the server runs
  as a background task, so before a Claude Code restart the server has to be stopped
  cleanly with `camofox-stop.ps1` (after the user agreed).
- **Access key:** the server requires `~/.camofox/access.key` as bearer token on every
  call except `/health`. `camofox_client.py` and the MCP adapter (key in its env in
  `~/.claude.json`) send it automatically; for manual REST calls add
  `Authorization: Bearer <content of access.key>`.
- **Visible window for logins/captchas** (only on machines with a desktop; on a
  headless server such as computer5 import cookies instead, see the setup skill): stop
  the server, start it again with `-Visible` (opens a real Camoufox window on the
  desktop), tell the user what to do,
  wait for their "done", then stop and restart without `-Visible`. Cookies survive the
  restarts; open tabs do not, so reopen them afterwards. Announce the window before
  it opens: it can take focus.

Working with tabs:
- Open one tab per topic and keep it; reuse it instead of opening duplicates. Pass a
  meaningful `sessionKey` per topic when creating tabs.
- `camofox_snapshot` always attaches a screenshot image (hard-coded in the MCP adapter):
  useless to the blind user and a fixed cost per call. It is also the only source of
  refs: `camofox_actionables` returns an empty list until a snapshot was taken.
- Without snapshot: read text with `camofox_evaluate`, always capped
  (`document.body.innerText.slice(0, 8000)`) or with a targeted `querySelector`, since an
  uncapped shop page can cost far more than the image. Click with `camofox_click` and a
  CSS `selector` found via `evaluate` (verified: works without any snapshot).
- With snapshot: click/type by ref (`e1`, `e2`, ...); refs reset after navigation.
- `camofox_scroll` can no-op on lazy-load pages; use `camofox_evaluate` with
  `window.scrollBy(...)` there.
- Cookie banners: click the accept button by ref, or remove the overlay via
  `camofox_evaluate` if it blocks clicks.

If the MCP tools are not loaded (e.g. right after installation, before a Claude Code
restart), the same actions are available over REST on `http://127.0.0.1:9377`
(`POST /tabs`, `GET /tabs/:id/snapshot?userId=claude`, `POST /tabs/:id/click`, ...;
see `README.md` in the install folder). Always send `userId=claude`.

## One-off page reads (scripts against the running server)

### Where it lives

- All scripts run with the system Python (`python` on Windows, `python3` on Linux/macOS;
  standard library only) and talk to the
  running camofox server through `camofox_client.py` in this folder. Each run opens a
  throwaway tab in the session group `oneoff`, reads it and closes it. If the server is
  not running they stop with a hint to start it.
- Scripts in this skill folder: `fetch.py` (generic page fetch), `amazon_search.py`
  (Amazon search-results scraper with prices), `aliexpress_search.py` (AliExpress
  search-results text + product links), `aliexpress_variants.py` (checks a product's
  SKU/variant dropdown — see the AliExpress pitfall section below, always run this
  before quoting an AliExpress price), `extract_links.py` (generic "find /item/-style
  product links on any already-loaded page" — useful for carousel/"customers also
  viewed" links on a product detail page, not just search results)
- Paths below are written as `~/.claude/skills/camoufox-fetch-usage/...`; on Windows
  that is `$env:USERPROFILE\.claude\skills\camoufox-fetch-usage\...`.

### How to use it

Generic page fetch:
```
python ~/.claude/skills/camoufox-fetch-usage/fetch.py "<url>" [wait_ms] [char_limit]
```
Prints the page title and up to `char_limit` (default 6000) chars of rendered
body text. Read the **whole** printed output, not just the tail — cookie banners
and nav chrome often sit before the actual product content, so a `tail -N`-style
truncation can cut off exactly the part you need.

Amazon price search:
```
python ~/.claude/skills/camoufox-fetch-usage/amazon_search.py "search query" [amazon_domain]
```
Defaults to `amazon.de`; pass `amazon.com` (or another domain) for a different
storefront. Prints up to 15 results as `price | title | product-URL`. Uses
`data-asin` for the link (the `h2 a`-selector's `href` comes back empty on
amazon.de's search-result markup — don't rely on it). On 29.11.2026 amazon.de answered
search URLs with HTTP 503 ("Tut uns Leid!") even to a plain request without browser,
while the homepage loaded: an IP/rate block, not a camofox problem. Retry later.

### Writing a custom script for something these two don't cover

Prefer the MCP tools in a topic tab for anything interactive. For a scripted read,
put a one-off script next to `camofox_client.py` (or add this folder to `sys.path`):
```python
from camofox_client import evaluate, temp_tab

with temp_tab(url, wait_ms=3000) as tab:
    data = evaluate(tab, "({title: document.title, text: document.body.innerText})")
```
`evaluate` runs any JavaScript expression in the page and returns its JSON result.

### AliExpress-specific pitfall: check the SKU/variant dropdown, not just the headline price

**Real error, caught by the user, 22.08.2026:** A product titled "...mit 32GB EMMC..." at
9,69 € turned out to be priced for its *default-selected variant only* — plain "adapter, no
module" — while the actual "module+adapter" and "module-only" variants were both sold out.
Reading only the page's scraped body text (title + headline price) missed this completely;
the variant dropdown state only shows up in the DOM's `[data-sku-col]` elements, not in
`inner_text()` of the body.

**Rule: for any AliExpress listing with more than one buying option (colour/size/bundle
dropdown), always check `aliexpress_variants.py <url>` before quoting a price or
recommending a purchase.** It reports which variant is currently selected and which are
sold out. A price is only meaningful for the variant marked "AKTUELL AUSGEWÄHLT" — a low
headline price is worthless if it belongs to a stripped-down variant, and a variant that
actually matches what's needed may be marked "AUSVERKAUFT" (sold out) and unbuyable even
though its price still displays.
```
python ~/.claude/skills/camoufox-fetch-usage/aliexpress_variants.py "<product url>"
```
For the exact price of a *non-default* variant, this script alone isn't enough (prices
update via JS on click, not present in static markup) — open the product in a topic tab
of the persistent browser, click each `[data-sku-col]` option by ref and re-read the
price after every click.

## Former /scrape and /amazon-scrape scrapers

These came from the retired `/scrape` and `/amazon-scrape` commands and still work for
single runs:

- AliExpress search / single item through the camofox server (via `camofox_client.py`),
  using the persistent profile of user `claude`:
  ```powershell
  python "$env:USERPROFILE\.claude\scrapers\ali_search.py" "search terms"
  python "$env:USERPROFILE\.claude\scrapers\ali_search.py" --item 1005009118685916
  python "$env:USERPROFILE\.claude\scrapers\ali_search.py" --login
  ```
  A captcha means the session expired. `--login` opens the login page in a tab that
  stays open; it only helps while the server runs with `-Visible`. After the user has
  logged in, stop the server with `camofox-stop.ps1` (that saves the session) and start
  it headless again. The old Playwright profile `~\.claude\browser_profiles\aliexpress\`
  is no longer used.
- Amazon product by ASIN without a browser: `Invoke-WebRequest` on
  `https://www.amazon.de/dp/<ASIN>` with a Firefox User-Agent and
  `Accept-Language: de-DE`, then read price (`a-offscreen`), title (`productTitle`),
  rating ("x,x von 5") and review count from the HTML. Works for several ASINs in a row;
  wait 30–60 s between requests against captchas. Prices rendered by JavaScript are not
  in this HTML: use the persistent browser for those.

## Known limits

- Confirmed working against: Amazon.com/.de bot-blocking (HTTP 500 from WebFetch)
  and JS-rendered content generally.
- **Not yet specifically re-confirmed** against an active Walmart "press and hold"
  captcha (the one page tested had gone 404 for unrelated reasons before the
  captcha could be exercised) — treat Walmart as "probably fine, not proven" until
  it's actually been seen passing a live captcha.
- Headless mode is used throughout; if a site specifically detects headless
  Chrome/Firefox fingerprints as well as bot-network IPs, this may still not be
  enough — Camoufox hardens the browser fingerprint, not the network path (no
  residential-proxy layer here).
