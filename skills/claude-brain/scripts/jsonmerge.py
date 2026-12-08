"""JSON helpers for the claude-brain skill.

Library functions:
  deep_merge(base, overlay)  -> combined dict (dicts recurse, lists concatenate,
                                scalars from overlay win)
  merge3(ancestor, ours, theirs) -> three-way merged value, raises Conflict

CLI (git merge driver):
  python jsonmerge.py driver <ancestor> <ours> <theirs>
  Writes the merged result into <ours>. Exit 0 on success, 1 on a real
  conflict or unreadable input (git then reports the file as conflicted).
"""
import json
import sys

MISSING = object()


class Conflict(Exception):
    """Both sides changed the same value in different ways."""

    def __init__(self, path):
        super().__init__("/".join(str(p) for p in path) or "<root>")
        self.path = path


def deep_merge(base, overlay):
    if isinstance(base, dict) and isinstance(overlay, dict):
        result = dict(base)
        for key, value in overlay.items():
            result[key] = deep_merge(base[key], value) if key in base else value
        return result
    if isinstance(base, list) and isinstance(overlay, list):
        return base + overlay
    return overlay


def _merge_lists(o, a, b):
    """Set-like three-way merge: keep items not removed by either side."""
    o = o if isinstance(o, list) else []
    result = [x for x in a if x in b or x not in o]
    result += [x for x in b if x not in result and x not in o]
    return result


def merge3(o, a, b, path=()):
    if a == b:
        return a
    if o == a:
        return b
    if o == b:
        return a
    if isinstance(a, dict) and isinstance(b, dict):
        o_dict = o if isinstance(o, dict) else {}
        result = {}
        for key in list(a.keys()) + [k for k in b.keys() if k not in a]:
            value = merge3(o_dict.get(key, MISSING), a.get(key, MISSING),
                           b.get(key, MISSING), path + (key,))
            if value is not MISSING:
                result[key] = value
        return result
    if isinstance(a, list) and isinstance(b, list):
        return _merge_lists(o, a, b)
    raise Conflict(path)


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return default
    if not text.strip():
        return default
    return json.loads(text)


def dump(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def _driver(ancestor, ours, theirs):
    try:
        o = load(ancestor, {})
        a = load(ours, {})
        b = load(theirs, {})
        merged = merge3(o, a, b)
    except (Conflict, ValueError) as exc:
        print(f"jsonmerge: cannot merge {ours}: {exc}", file=sys.stderr)
        return 1
    dump(ours, merged)
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "driver":
        sys.exit(_driver(*sys.argv[2:5]))
    print(__doc__, file=sys.stderr)
    sys.exit(2)
