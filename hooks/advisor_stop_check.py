"""Stop hook: once per response turn, if code OR doc files were edited (Edit/Write/
NotebookEdit) and the advisor tool was NOT yet called since the last such edit,
block the stop and ask Claude to call advisor() now -- once for the whole
batch, not per edit. Global rule (all projects), reworked 2026-07-25 after the
per-edit PostToolUse version proved too chatty (fired on every scratchpad
script too). User's words: "Erst den Advisor fragen, wenn alle Edits durch
sind, dann kannst ihn zu allen Edits fragen."

2026-07-25 widened to cover .md/.txt: a long research write-up session edited
ENGINE-RE-FINDINGS.md many times without ever tripping this hook, because docs
weren't in the "code" extension set -- the assistant self-narrated "I'll keep
going" and then stopped mid-task with no mechanical check catching it. Docs
now count as qualifying edits too, so any substantive write gets an advisor
pass before the turn is allowed to end.

2026-07-25 (later same day) user rule, not mechanically enforced by this hook
but documented here per their request: when calling advisor(), state before
or after the call what you actually hope to get out of it -- which concrete
question it should answer. Keeps the call from being a rubber-stamp habit.

2026-07-27: briefly softened from a hard block to a non-blocking nudge (systemMessage
only), then reverted the same day after the softened version demonstrably failed:
with no block, the assistant edited files, the hook fired its nudge, and the
assistant never acknowledged or acted on it -- the user only saw an orphaned
"nice text" with no decision attached to it. Their words afterward: "der
advisor-hook siehst du grade nicht, der muss blockierend sein. Statt aber den
advisor aufzurufen, solltest du auch die Moeglichkeit haben, sagen zu koennen:
'noe, brauch ich nicht.' nicht blockend sehe nur ich den schoenen Text, bringt
mir aber nix." Landed on a middle design instead: **block stays**, but the two
valid responses are (1) call advisor(), or (2) explicitly decline in visible
text ("advisor hier nicht noetig, weil ...") and continue. Blocking still forces
*some* visible response -- that's what a non-blocking hint structurally cannot
guarantee -- while not forcing the tool call itself. `stop_hook_active` still
caps this at one block per turn, so declining doesn't loop.

2026-07-27 (later same day): fixed a re-arm gap. The plain `if stop_hook_active:
return` suppressed the hook for the *rest of the turn* after the first block --
including if the assistant went on to make MORE qualifying edits afterward and
then tried to stop again. User's words: "sobald ein toolaufruf nach frage
'willst du weiter machen' kommt, muss der hook wieder greifen ... erst wenn du
echt beendet hast, ohne weitere toolaufrufe nach erinnerung, dann auch als
cleanes ende ansehen." Fix: persist which edit-index we last blocked on in a
small sidecar state file keyed by transcript_path. `stop_hook_active` now only
suppresses the case where nothing changed since that recorded index (the
harness's own retry-of-an-unresolved-block); if a new qualifying edit landed
since then, the hook blocks again regardless of the flag.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

# A visible decline written after the last qualifying edit counts like an advisor() call: the hook
# does not block for those edits. Only a line starting with "Advisor hier nicht noetig, weil" counts,
# so quotes or explanations of the rule inside a sentence do not silence the hook.
DECLINE_RE = re.compile(r"(?m)^\s*(?:\*\*)?Advisor\s+hier\s+nicht\s+n(?:ö|oe)tig,?\s+weil\b",
                        re.IGNORECASE)

TEMP_DIR = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
STATE_DIR = os.path.join(TEMP_DIR, "claude_advisor_stop_hook_state")


def state_file_for(transcript_path):
    key = hashlib.sha1(os.path.abspath(transcript_path).encode("utf-8", "replace")).hexdigest()
    return os.path.join(STATE_DIR, key + ".json")


def load_last_blocked_idx(state_path):
    try:
        with open(state_path, encoding="utf-8") as f:
            return json.load(f).get("last_blocked_edit_idx")
    except Exception:
        return None


def save_last_blocked_idx(state_path, idx):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"last_blocked_edit_idx": idx}, f)
    except Exception:
        pass


def clear_state(state_path):
    try:
        os.remove(state_path)
    except Exception:
        pass


def is_scratchpad(path):
    if not path:
        return False
    norm = os.path.normcase(os.path.abspath(path))
    if norm.startswith(TEMP_DIR + os.sep):
        return True
    parts = {p.lower() for p in norm.split(os.sep)}
    return "scratchpad" in parts


def is_qualifying_edit(tool_name, tool_input):
    # Deliberately no extension whitelist: an earlier version only counted "code" extensions
    # and missed .md entirely, so a whole research-writeup session edited ENGINE-RE-FINDINGS.md
    # repeatedly without ever tripping this hook. Catch every real file edit outside the
    # scratchpad; whether the batch actually warranted a serious advisor look (vs. "just docs,
    # nothing to check") is Claude's judgment call at the advisor() call itself, not this hook's.
    if tool_name not in ("Edit", "Write", "NotebookEdit"):
        return False
    file_path = (tool_input or {}).get("file_path") or (tool_input or {}).get("notebook_path") or ""
    if not file_path:
        return False
    if is_scratchpad(file_path):
        return False
    return True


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


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return

    transcript_path = data.get("transcript_path")
    if not transcript_path or not os.path.isfile(transcript_path):
        return

    entries = []
    try:
        with open(transcript_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        return

    # Find the start of the current turn: the last real (human-typed) user prompt.
    turn_start = 0
    for i in range(len(entries) - 1, -1, -1):
        e = entries[i]
        if is_real_user_turn(e) and e.get("origin", {}).get("kind") == "human":
            turn_start = i
            break

    # Positions are (entry index, block index) so an edit and a decline inside the same message
    # are ordered correctly.
    last_edit_pos = None
    last_advisor_pos = None
    last_decline_pos = None

    for i in range(turn_start, len(entries)):
        e = entries[i]
        if e.get("type") != "assistant":
            continue
        content = e.get("message", {}).get("content")
        if not isinstance(content, list):
            continue
        for j, block in enumerate(content):
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "tool_use" and is_qualifying_edit(block.get("name"), block.get("input")):
                last_edit_pos = (i, j)
            elif btype == "server_tool_use" and block.get("name") == "advisor":
                last_advisor_pos = (i, j)
            elif btype == "text" and DECLINE_RE.search(block.get("text") or ""):
                last_decline_pos = (i, j)

    last_edit_idx = last_edit_pos[0] if last_edit_pos else None

    state_path = state_file_for(transcript_path)

    if last_edit_idx is None:
        clear_state(state_path)
        return  # no qualifying code edits this turn -- nothing to remind about

    if last_advisor_pos is not None and last_advisor_pos > last_edit_pos:
        clear_state(state_path)
        return  # already reviewed after the last qualifying edit

    if last_decline_pos is not None and last_decline_pos > last_edit_pos:
        clear_state(state_path)
        return  # visibly declined after the last qualifying edit

    # Something unresolved to remind about. stop_hook_active only suppresses the
    # harness's own retry of THIS EXACT unresolved block (same edit index we
    # already blocked on) -- if a new qualifying edit landed since then, block
    # again regardless of the flag, so re-arming works within a single turn.
    if data.get("stop_hook_active") and load_last_blocked_idx(state_path) == last_edit_idx:
        return  # identical unresolved condition retried -- avoid infinite loop

    save_last_blocked_idx(state_path, last_edit_idx)

    print(json.dumps({
        "decision": "block",
        "reason": (
            "Erinnerung (globale Nutzerregel): In diesem Turn wurden Dateien geaendert, "
            "ohne dass advisor() seither lief. Du hast zwei gueltige Antworten -- beide "
            "muessen sichtbar im Chat stehen, nicht nur stillschweigend gedacht: (1) "
            "advisor() aufrufen, wenn es hier Mehrwert haette, oder (2) explizit sagen "
            "'Advisor hier nicht nötig, weil ...' und dann normal weitermachen. Steht dieser "
            "Satz schon nach der letzten Aenderung, fragt der Hook nicht nach. Danach "
            "geht die naechste Stop-Anfrage durch -- ausser es kommen weitere Edits ohne "
            "erneuten advisor()-Call, dann blockt der Hook wieder."
        ),
    }))


if __name__ == "__main__":
    main()
