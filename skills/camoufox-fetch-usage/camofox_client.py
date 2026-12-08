r"""
Minimal client for the local camofox-browser REST server (standard library only).

Used by the one-off scripts in this folder. Each one-off read opens its own tab in
the session group "oneoff" for user "claude", reads it, and closes it again, so it
never touches the topic tabs of the persistent browser.

If ~/.camofox/access.key exists, its content is sent as a bearer token.
Raises SystemExit with a hint when the server is not running.
"""
import json
import os
import time
import urllib.error
import urllib.request
from contextlib import contextmanager

BASE_URL = os.environ.get("CAMOFOX_BASE_URL", "http://127.0.0.1:9377")
USER_ID = "claude"
SESSION_KEY = "oneoff"
_KEY_FILE = os.path.join(os.path.expanduser("~"), ".camofox", "access.key")
_SKILL_DIR = os.path.dirname(os.path.abspath(__file__))
_START_HINT = "camofox server is not running. Start it as a background task:\n" + (
    "powershell -NoProfile -ExecutionPolicy Bypass -File "
    + os.path.join(_SKILL_DIR, "camofox-start.ps1")
    if os.name == "nt"
    else os.path.join(_SKILL_DIR, "camofox-start.sh")
)


def _headers():
    headers = {"Content-Type": "application/json"}
    if os.path.exists(_KEY_FILE):
        with open(_KEY_FILE, encoding="utf-8") as fh:
            headers["Authorization"] = "Bearer " + fh.read().strip()
    return headers


def request(method, path, body=None, timeout=120):
    """Sends one request and returns the decoded JSON response."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE_URL + path, data=data, method=method, headers=_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.URLError as err:
        if isinstance(err, urllib.error.HTTPError):
            detail = err.read().decode("utf-8", "replace")
            raise SystemExit(f"camofox {method} {path} failed: HTTP {err.code} {detail}")
        raise SystemExit(_START_HINT)


def evaluate(tab_id, expression, timeout_ms=60000):
    """Runs a JavaScript expression in the tab and returns its (JSON-serializable) result."""
    body = {"userId": USER_ID, "expression": expression, "timeoutMs": timeout_ms}
    return request("POST", f"/tabs/{tab_id}/evaluate", body)["result"]


@contextmanager
def temp_tab(url, wait_ms=3000):
    """Opens url in a throwaway tab, waits wait_ms for scripts to render, yields the tab id, closes it."""
    tab = request("POST", "/tabs", {"userId": USER_ID, "sessionKey": SESSION_KEY, "url": url})
    tab_id = tab["tabId"]
    try:
        time.sleep(wait_ms / 1000)
        yield tab_id
    finally:
        request("DELETE", f"/tabs/{tab_id}?userId={USER_ID}")
