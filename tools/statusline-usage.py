#!/usr/bin/env python3
"""Status line that doubles as a token-budget probe.

Claude Code pipes session JSON to this script on stdin, and for Claude.ai
subscribers that JSON carries `rate_limits`: how much of the 5-hour and 7-day
window is spent, and the epoch second each window resets at. The model itself
cannot read that JSON - but it can read a file. So besides printing the status
line, this writes the numbers to ~/.claude/usage.json, where Claude can look
them up and know exactly when its quota returns instead of guessing with timers.

(Python rather than bash+jq: jq is not installed and choco needs admin, while
Python 3.12 is already on PATH.)
"""
import json
import os
import sys
import time
from datetime import datetime


def local(epoch):
    if not epoch:
        return None
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S")


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        print("Claude")
        return

    limits = data.get("rate_limits") or {}
    five = limits.get("five_hour") or {}
    week = limits.get("seven_day") or {}
    ctx = data.get("context_window") or {}

    # Only write when the session actually reported limits - an empty file would
    # look like "no quota info" and is worse than a slightly stale one.
    if five or week:
        now = int(time.time())
        payload = {
            "checked_at": now,
            "checked_at_local": local(now),
            "five_hour": {
                "used_percentage": five.get("used_percentage"),
                "resets_at": five.get("resets_at"),
                "resets_at_local": local(five.get("resets_at")),
            },
            "seven_day": {
                "used_percentage": week.get("used_percentage"),
                "resets_at": week.get("resets_at"),
                "resets_at_local": local(week.get("resets_at")),
            },
            "context_window": {
                "total_input_tokens": ctx.get("total_input_tokens"),
                "total_output_tokens": ctx.get("total_output_tokens"),
                "context_window_size": ctx.get("context_window_size"),
            },
        }
        path = os.path.join(os.path.expanduser("~"), ".claude", "usage.json")
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
        except OSError:
            pass  # a status line must never fail the session

    model = (data.get("model") or {}).get("display_name") or "Claude"
    cwd = (data.get("workspace") or {}).get("current_dir") or ""
    project = os.path.basename(cwd.rstrip("\\/"))

    parts = [f"modell: {model}"]

    # Everything below reads epoch timestamps that could in principle be malformed
    # (fromtimestamp raises OSError on Windows for out-of-range values) -- guard each
    # optional segment individually so one bad field degrades the line instead of
    # killing it. A status line must never fail the session, matching the file-write's
    # own exception guard above.
    try:
        if project:
            parts.append(f"projekt: {project}")
    except Exception:
        pass

    try:
        if five.get("used_percentage") is not None:
            seg = f"5h {five['used_percentage']:.0f}%"
            if five.get("resets_at"):
                seg += ", reset " + datetime.fromtimestamp(five["resets_at"]).strftime("%H:%M")
            parts.append(seg)
    except Exception:
        pass

    try:
        WEEKDAYS_DE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
        if week.get("used_percentage") is not None:
            seg = f"7d {week['used_percentage']:.0f}%"
            if week.get("resets_at"):
                # a week out can land on a different day, so show date+time, not just HH:MM
                dt = datetime.fromtimestamp(week["resets_at"])
                seg += f", reset {WEEKDAYS_DE[dt.weekday()]} {dt.strftime('%d.%m. %H:%M')}"
            parts.append(seg)
    except Exception:
        pass

    try:
        total_in = ctx.get("total_input_tokens")
        total_out = ctx.get("total_output_tokens")
        window_size = ctx.get("context_window_size")
        if total_in is not None and window_size:
            used_tokens = total_in + (total_out or 0)
            pct = used_tokens / window_size * 100
            parts.append(f"kontext: {used_tokens:,} von {window_size:,} Token ({pct:.0f}%)".replace(",", "."))
    except Exception:
        pass

    print(" | ".join(p for p in parts if p))


if __name__ == "__main__":
    main()
