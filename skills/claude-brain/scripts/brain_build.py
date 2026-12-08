"""Build the machine-local files of ~/.claude from the versioned parts.

1. settings.json from settings.base.json, then settings.<part>.json (<part> is
   "windows" or "posix" for Linux and macOS), then the optional
   machines/<machine>.settings.json; later layers win. In string values the placeholders
   {python} (interpreter running this script) and {home} (parent directory of
   the brain dir) are replaced, both with forward slashes.
2. local/os.md and local/machine.md, each a single import line pointing at
   os/<windows|linux|macos>.md and machines/<machine>.md. Missing target files
   are created as stubs. <machine> is the content of local/machine-name if that
   file exists, else the lowercased hostname.

Usage:
  python brain_build.py            build; fold local edits back first
  python brain_build.py --force    overwrite settings.json without folding
  python brain_build.py --check    report whether a build would change anything

Claude Code itself writes to settings.json. Before rebuilding, every change
made there since the last build (remembered in .settings-build-state.json) is
written back to the source file that owns the changed key:
  - an existing key goes back to the one layer that holds it
  - a new key goes to the single layer holding its deepest parent; with no
    such layer (or a tie) to the OS file if its top-level key is in OS_KEYS,
    else to base
  - a list held by several layers: removed items leave the layer holding
    them, added items go to base
  - any other key held by several layers is ambiguous: nothing is written
    and the script exits with code 2 and a report
Keys in LOCAL_KEYS are machine-local: they are carried over from the current
settings.json and never written to a source file. Values folded back get the
real interpreter and home paths turned back into placeholders.

Environment: CLAUDE_BRAIN_DIR overrides the ~/.claude directory.
Exit codes: 0 ok, 1 error, 2 ambiguous change (see report), 3 --check: changes pending.
"""
import os
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jsonmerge import deep_merge, dump, load  # noqa: E402

OS_KEYS = {"env", "hooks", "defaultShell", "statusLine"}
LOCAL_KEYS = {"autoMode"}


def brain_dir():
    return os.environ.get("CLAUDE_BRAIN_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def os_name():
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def settings_part():
    return "windows" if os_name() == "windows" else "posix"


def machine_name(d):
    try:
        with open(os.path.join(d, "local", "machine-name"), encoding="utf-8") as f:
            name = f.read().strip()
        if name:
            return name.lower()
    except OSError:
        pass
    return socket.gethostname().lower()


def placeholders(d):
    """Placeholder -> real value, in the order used for reverse substitution."""
    home = os.path.dirname(os.path.abspath(d)).replace("\\", "/")
    python = sys.executable.replace("\\", "/")
    return [("{python}", python), ("{home}", home)]


def substitute(data, pairs, reverse=False):
    if isinstance(data, dict):
        return {k: substitute(v, pairs, reverse) for k, v in data.items()}
    if isinstance(data, list):
        return [substitute(v, pairs, reverse) for v in data]
    if isinstance(data, str):
        for placeholder, real in pairs:
            data = data.replace(real, placeholder) if reverse else data.replace(placeholder, real)
    return data


def write_local_imports(d):
    """Create local/os.md and local/machine.md; create missing targets as stubs."""
    targets = {"os.md": ("os", os_name(), f"# {os_name()}\n"),
               "machine.md": ("machines", machine_name(d), f"# Machine {machine_name(d)}\n")}
    os.makedirs(os.path.join(d, "local"), exist_ok=True)
    for local_name, (folder, name, stub) in targets.items():
        target = os.path.join(d, folder, f"{name}.md")
        if not os.path.exists(target):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                f.write(stub)
        line = f"@../{folder}/{name}.md\n"
        path = os.path.join(d, "local", local_name)
        try:
            with open(path, encoding="utf-8") as f:
                current = f.read()
        except OSError:
            current = None
        if current != line:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(line)


def strip_local(data):
    return {k: v for k, v in (data or {}).items() if k not in LOCAL_KEYS}


def leaf_diff(old, new, path=()):
    """Yield (path, op, value) for every changed leaf; lists count as leaves."""
    if isinstance(old, dict) and isinstance(new, dict):
        for key in old:
            if key not in new:
                yield path + (key,), "del", None
        for key, value in new.items():
            if key not in old:
                yield path + (key,), "set", value
            else:
                yield from leaf_diff(old[key], value, path + (key,))
    elif old != new:
        yield path, "set", new


def prefix_len(data, path):
    depth = 0
    for key in path:
        if not isinstance(data, dict) or key not in data:
            break
        data = data[key]
        depth += 1
    return depth


def set_path(data, path, value):
    for key in path[:-1]:
        data = data.setdefault(key, {})
    data[path[-1]] = value


def del_path(data, path):
    for key in path[:-1]:
        data = data.get(key, {})
    data.pop(path[-1], None)


def get_path(data, path):
    for key in path:
        data = data[key]
    return data


def full_owners(path, sources):
    return [name for name, data in sources.items() if prefix_len(data, path) == len(path)]


def owner_of(path, sources):
    """Name of the source owning path; sources maps name -> dict. None if ambiguous.

    An existing path belongs to the one layer that holds it (ambiguous if several
    do). A new path belongs to the single layer holding its deepest parent; on a
    tie the default applies: OS part for OS_KEYS, else base.
    """
    full = full_owners(path, sources)
    if full:
        return full[0] if len(full) == 1 else None
    depth = {name: prefix_len(data, path) for name, data in sources.items()}
    deepest = max(depth.values())
    owners = [name for name, n in depth.items() if n == deepest]
    if deepest > 0 and len(owners) == 1:
        return owners[0]
    return "os" if path[0] in OS_KEYS else "base"


def is_split_list(path, sources):
    full = full_owners(path, sources)
    return len(full) > 1 and all(isinstance(get_path(sources[n], path), list) for n in full)


def fold_list(path, old_list, new_list, sources, pairs):
    """Removed items leave the layer holding them; added items go to base."""
    for item in old_list:
        if item in new_list:
            continue
        stored = substitute(item, pairs, reverse=True)
        for name in full_owners(path, sources):
            layer_list = get_path(sources[name], path)
            if stored in layer_list:
                layer_list.remove(stored)
                break
    added = [substitute(x, pairs, reverse=True) for x in new_list if x not in old_list]
    if added:
        if prefix_len(sources["base"], path) < len(path):
            set_path(sources["base"], path, [])
        get_path(sources["base"], path).extend(added)


def fold_back(old, new, sources, pairs):
    """Apply edits (old -> new) to the source dicts in place. Returns ambiguous paths.

    old/new contain real paths; values written to sources get placeholders back.
    """
    changes = list(leaf_diff(old, new))
    ambiguous = [p for p, op, v in changes if owner_of(p, sources) is None
                 and not (op == "set" and isinstance(v, list) and is_split_list(p, sources))]
    if ambiguous:
        return ambiguous
    for path, op, value in changes:
        if owner_of(path, sources) is None:
            fold_list(path, get_path(old, path), value, sources, pairs)
            continue
        target = sources[owner_of(path, sources)]
        if op == "set":
            set_path(target, path, substitute(value, pairs, reverse=True))
        else:
            del_path(target, path)
    return []


def main(argv):
    d = brain_dir()
    base_path = os.path.join(d, "settings.base.json")
    os_path = os.path.join(d, f"settings.{settings_part()}.json")
    mach_path = os.path.join(d, "machines", f"{machine_name(d)}.settings.json")
    out_path = os.path.join(d, "settings.json")
    state_path = os.path.join(d, ".settings-build-state.json")

    base = load(base_path, {})
    osd = load(os_path, {})
    mach = load(mach_path, {})
    current = load(out_path)
    state = load(state_path)
    force = "--force" in argv
    pairs = placeholders(d)

    if "--check" not in argv:
        write_local_imports(d)

    sources = {"base": base, "os": osd, "machine": mach}

    def combined():
        return substitute(deep_merge(deep_merge(base, osd), mach), pairs)

    if current is not None and not force:
        cur = strip_local(current)
        if state is None:
            if cur != combined():
                print("settings.json differs from the sources and there is no build state.\n"
                      "Move the differences into the source files, then run with --force.")
                return 2
        elif cur != state:
            ambiguous = fold_back(state, cur, sources, pairs)
            if ambiguous:
                print("Ambiguous changes in settings.json (key exists in more than one source):")
                for p in ambiguous:
                    print("  " + "/".join(str(k) for k in p))
                print("Nothing written. Edit the right source file, then run with --force.")
                return 2
            if "--check" in argv:
                print("Local edits in settings.json would be folded back.")
                return 3
            dump(base_path, base)
            dump(os_path, osd)
            if mach or os.path.exists(mach_path):
                dump(mach_path, mach)
            print("Folded local edits back into the source files.")

    generated = combined()
    output = dict(generated)
    for key in LOCAL_KEYS:
        if current and key in current:
            output[key] = current[key]

    if current == output and state == generated:
        print("settings.json is up to date.")
        return 0
    if "--check" in argv:
        print("settings.json would be rebuilt.")
        return 3
    dump(out_path, output)
    dump(state_path, generated)
    layers = f"settings.base.json + settings.{settings_part()}.json"
    if os.path.exists(mach_path):
        layers += f" + machines/{os.path.basename(mach_path)}"
    print(f"settings.json built from {layers}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
