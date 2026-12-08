"""PostToolUse hook (global, all projects): whenever Claude reads, writes, or edits a
file named todos.md or todo.md, remind it to keep the in-app Claude Code task list
(TaskList/TaskUpdate/TaskCreate) in sync with whatever changed in the file.

Non-blocking by design (user's request was "daran erinnert" -- remind, not force).
Uses PostToolUse additionalContext so the reminder actually lands back in the
model's context (a systemMessage alone only reaches the user's screen, not the
model).

Deduped to once per user turn (same sidecar-state pattern as advisor_stop_check.py
in this directory, keyed by transcript_path): a raw per-call version fired on
*every* Read/Write/Edit of the file, which in a project that touches todos.md
constantly (Rule 7: "todos.md proaktiv pflegen") meant 5-15 identical nudges per
session -- the same "too chatty" failure advisor_stop_check.py's own docstring
already documented and moved away from for the PostToolUse advisor variant.

Added 2026-07-27 per explicit user instruction: "wir brauchen einen globalen hook,
der dich beim lesen oder schreiben oder updaten der todos.md oder todo.md daran
erinnert, die todo-list, hier in claude code, nachzuziehen." Dedup added same day
after advisor() flagged the chattiness risk before the undeduped version shipped.
"""
import hashlib
import json
import os
import sys
import tempfile

TARGET_NAMES = {"todos.md", "todo.md"}

TEMP_DIR = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
STATE_DIR = os.path.join(TEMP_DIR, "claude_todos_sync_reminder_state")


def extract_path(data):
    tool_input = data.get("tool_input") or {}
    path = tool_input.get("file_path")
    if path:
        return path
    tool_response = data.get("tool_response") or {}
    return tool_response.get("filePath")


def state_file_for(transcript_path):
    key = hashlib.sha1(os.path.abspath(transcript_path).encode("utf-8", "replace")).hexdigest()
    return os.path.join(STATE_DIR, key + ".json")


def load_last_reminded_turn(state_path):
    try:
        with open(state_path, encoding="utf-8") as f:
            return json.load(f).get("last_reminded_turn_start")
    except Exception:
        return None


def save_last_reminded_turn(state_path, idx):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"last_reminded_turn_start": idx}, f)
    except Exception:
        pass


def is_real_user_turn(entry):
    if entry.get("type") != "user":
        return False
    message = entry.get("message", {})
    if not isinstance(message, dict):
        return False
    content = message.get("content")
    if isinstance(content, str):
        return True
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") not in ("tool_result",):
                return True
    return False


def find_turn_start(transcript_path):
    """Index of the last human-typed user prompt, so repeats within one turn dedupe."""
    try:
        with open(transcript_path, encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip()]
    except Exception:
        return None

    for i in range(len(lines) - 1, -1, -1):
        try:
            entry = json.loads(lines[i])
        except Exception:
            continue
        if is_real_user_turn(entry) and entry.get("origin", {}).get("kind") == "human":
            return i
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return

    if data.get("tool_name") not in ("Read", "Write", "Edit"):
        return

    path = extract_path(data)
    if not path:
        return

    if os.path.basename(path).lower() not in TARGET_NAMES:
        return

    transcript_path = data.get("transcript_path")
    turn_start = find_turn_start(transcript_path) if transcript_path else None

    if turn_start is not None:
        state_path = state_file_for(transcript_path)
        if load_last_reminded_turn(state_path) == turn_start:
            return  # already reminded once this turn
        save_last_reminded_turn(state_path, turn_start)

    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": (
                "Erinnerung (globale Nutzerregel): gerade wurde " + os.path.basename(path) +
                " gelesen/geschrieben/bearbeitet. todos.md/todo.md und die Claude-Code-"
                "Tasklist (TaskList/TaskUpdate/TaskCreate) sollen dieselbe Realitaet "
                "beschreiben -- pruefen, ob die Tasklist noch dazu passt, und bei Bedarf "
                "nachziehen."
            ),
        },
    }))


if __name__ == "__main__":
    main()
