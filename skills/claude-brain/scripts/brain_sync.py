"""Sync ~/.claude (branch claude-local-brain) with GitHub.

Usage:
  brain_sync.py start   SessionStart hook: print open conflict notes; sync if no
                        other Claude Code session runs on this machine
  brain_sync.py end     SessionEnd hook: spawn a detached worker and return
  brain_sync.py worker <session_id>
                        wait until that session's process has exited, then sync
                        if no other session runs
  brain_sync.py now     sync immediately, ignoring running sessions
  brain_sync.py join [remote] [branch] [--machine NAME]
                        join this machine's ~/.claude to the shared branch,
                        keeping and contributing its own state (see mode_join)

The hooks pass their JSON payload (with session_id) on stdin.

A sync commits all changes allowed by .gitignore, fetches, merges the remote
branch and pushes. brain_build.py runs before the commit (so local settings
edits are folded into the layers and pushed) and after the merge (so merged
layer changes reach settings.json); on failure a note is written. Merge strategy comes from .gitattributes (history.jsonl:
union, *.json: the claude-json driver registered here). If the merge still
fails, it is aborted, the local commit is kept and brain-sync-conflict.md is
written; `start` prints that note so the next session resolves it.

Running sessions are read from sessions/<pid>.json (untracked, so every entry
belongs to this machine). An entry counts as running if the process is alive
with the recorded start time (Windows: creation FILETIME; Linux: /proc starttime if it matches,
else liveness only).

Environment: CLAUDE_BRAIN_DIR overrides the ~/.claude directory.
Files (all untracked): brain-sync.log, brain-sync-conflict.md, .brain-sync.lock
"""
import json
import os
import socket
import subprocess
import sys
import time

DEFAULT_REMOTE = "https://github.com/<github-user>/<private-brain-repo>.git"
DEFAULT_BRANCH = "claude-local-brain"
WAIT_FOR_EXIT_S = 600
LOCK_STALE_S = 1800
LARGE_FILE_BYTES = 95 * 1024 * 1024


def brain_dir():
    return os.environ.get("CLAUDE_BRAIN_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def log(msg):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(os.path.join(brain_dir(), "brain-sync.log"), "a", encoding="utf-8") as f:
            f.write(f"{stamp} [{os.getpid()}] {msg}\n")
    except OSError:
        pass


def note_path():
    return os.path.join(brain_dir(), "brain-sync-conflict.md")


def write_note(text):
    with open(note_path(), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read_stdin_json():
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return {}
        data = sys.stdin.read()
        return json.loads(data) if data.strip() else {}
    except (ValueError, OSError):
        return {}


# ---------------------------------------------------------------- sessions

def _windows_creation_time(pid):
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        code = wintypes.DWORD()
        if not k32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:
            return None  # not STILL_ACTIVE
        ft = [wintypes.FILETIME() for _ in range(4)]
        if not k32.GetProcessTimes(handle, *[ctypes.byref(x) for x in ft]):
            return None
        return str((ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime)
    finally:
        k32.CloseHandle(handle)


def process_alive(pid, proc_start):
    if sys.platform.startswith("win"):
        created = _windows_creation_time(pid)
        if created is None:
            return False
        return not proc_start or created == str(proc_start)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            starttime = f.read().rsplit(")", 1)[1].split()[19]
        if proc_start and str(proc_start).isdigit() and len(str(proc_start)) == len(starttime):
            return starttime == str(proc_start)
    except (OSError, IndexError):
        pass
    return True


def read_sessions():
    sessions = []
    sdir = os.path.join(brain_dir(), "sessions")
    try:
        names = os.listdir(sdir)
    except OSError:
        return sessions
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(sdir, name), encoding="utf-8") as f:
                data = json.load(f)
            data.setdefault("pid", int(name[:-5]))
            sessions.append(data)
        except (OSError, ValueError):
            continue
    return sessions


def other_sessions_running(own_session_id):
    for s in read_sessions():
        if own_session_id and s.get("sessionId") == own_session_id:
            continue
        if process_alive(int(s["pid"]), s.get("procStart")):
            return True
    return False


# ---------------------------------------------------------------- git

def git(*args, check=False):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    proc = subprocess.run(["git", "-C", brain_dir(), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env)
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc


def register_merge_driver():
    """Point the claude-json driver at the skill copy inside the brain dir."""
    py = sys.executable.replace("\\", "/")
    script = os.path.join(brain_dir(), "skills", "claude-brain", "scripts",
                          "jsonmerge.py").replace("\\", "/")
    git("config", "merge.claude-json.name", "claude-brain JSON three-way merge")
    git("config", "merge.claude-json.driver", f'"{py}" "{script}" driver %O %A %B')


def acquire_lock():
    path = os.path.join(brain_dir(), ".brain-sync.lock")
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return path
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(path) > LOCK_STALE_S:
                    os.remove(path)
                    continue
            except OSError:
                pass
            return None
    return None


def large_files():
    out = git("ls-files", "-z").stdout
    big = []
    for rel in filter(None, out.split("\0")):
        try:
            if os.path.getsize(os.path.join(brain_dir(), rel)) > LARGE_FILE_BYTES:
                big.append(rel)
        except OSError:
            pass
    return big


def rebuild_settings(stage):
    """Run brain_build.py (folds local edits, rebuilds settings.json); note on failure."""
    script = os.path.join(brain_dir(), "skills", "claude-brain", "scripts", "brain_build.py")
    proc = subprocess.run([sys.executable, script], capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          env=dict(os.environ, CLAUDE_BRAIN_DIR=brain_dir()))
    if proc.returncode == 0:
        log(f"settings build {stage}: ok")
        return True
    write_note("# claude-brain settings build needs attention\n\n"
               f"During a sync ({stage}) `brain_build.py` did not rebuild "
               f"settings.json (exit {proc.returncode}):\n\n```\n{proc.stdout.strip()}\n"
               f"{proc.stderr.strip()}\n```\n\nResolve with the claude-brain skill, then run "
               "the build again.\n")
    log(f"settings build {stage} failed (exit {proc.returncode}); note written")
    return False


def run_sync():
    lock = acquire_lock()
    if not lock:
        log("another sync holds the lock; skipped")
        return 0
    try:
        unmerged = git("diff", "--name-only", "--diff-filter=U").stdout.split()
        if os.path.exists(os.path.join(brain_dir(), ".git", "MERGE_HEAD")) or unmerged:
            if not os.path.exists(note_path()):
                write_note("# Unresolved claude-brain merge\n\n"
                           "The repo is in the middle of a merge; sync refuses to commit until it is "
                           "resolved.\n\nConflicting files:\n"
                           + "".join(f"- {f}\n" for f in unmerged or ["(none listed)"]))
            log(f"repo is mid-merge ({unmerged}); sync skipped")
            return 1
        branch = git("rev-parse", "--abbrev-ref", "HEAD", check=True).stdout.strip()
        register_merge_driver()

        build_ok = rebuild_settings("before commit")
        git("add", "-A", check=True)
        if git("diff", "--cached", "--quiet").returncode != 0:
            git("commit", "--quiet", "-m", f"Sync from {socket.gethostname()}", check=True)
            log("committed local changes")

        if git("fetch", "--quiet", "origin", branch).returncode != 0:
            log("fetch failed (offline?); local commit kept")
            return 0

        merge = git("merge", "--no-edit", f"origin/{branch}")
        if merge.returncode != 0:
            files = git("diff", "--name-only", "--diff-filter=U").stdout.split()
            git("merge", "--abort")
            write_note(
                "# Unresolved claude-brain sync conflict\n\n"
                f"Merging origin/{branch} into the local branch failed on "
                f"{time.strftime('%Y-%m-%d %H:%M')} ({socket.gethostname()}).\n"
                "The merge was aborted; local commits are kept, nothing was pushed.\n\n"
                "Conflicting files:\n" + "".join(f"- {f}\n" for f in files or ["(unknown)"]) +
                "\nResolve with the claude-brain skill (maintenance: resolve conflict).\n")
            log(f"merge conflict in {files}; aborted, note written")
            return 1

        build_ok = rebuild_settings("after merge") and build_ok

        big = large_files()
        if big:
            log(f"files close to GitHub's 100 MB limit: {big}")

        push = git("push", "--quiet", "origin", f"HEAD:{branch}")
        if push.returncode != 0:
            write_note("# claude-brain push failed\n\n"
                       f"`git push` failed on {time.strftime('%Y-%m-%d %H:%M')}:\n\n"
                       f"```\n{push.stderr.strip()}\n```\n"
                       + ("\nFiles over 95 MB:\n" + "".join(f"- {f}\n" for f in big) if big else ""))
            log(f"push failed: {push.stderr.strip()}")
            return 1

        if build_ok and os.path.exists(note_path()):
            os.remove(note_path())
        log("sync complete")
        return 0
    except RuntimeError as exc:
        log(str(exc))
        return 1
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


# ---------------------------------------------------------------- modes

def mode_start(payload):
    if other_sessions_running(payload.get("session_id")):
        log("start: other sessions running; skipped")
    else:
        log("start: syncing")
        run_sync()
    if os.path.exists(note_path()):
        with open(note_path(), encoding="utf-8") as f:
            print(f.read())
    return 0


def spawn_worker(session_id):
    args = [sys.executable, os.path.abspath(__file__), "worker", session_id or ""]
    kwargs = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL, close_fds=True)
    if sys.platform.startswith("win"):
        base_flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(args, creationflags=base_flags | 0x01000000, **kwargs)  # + BREAKAWAY_FROM_JOB
            return "detached, breakaway from job"
        except OSError:
            subprocess.Popen(args, creationflags=base_flags, **kwargs)
            return "detached, breakaway refused"
    subprocess.Popen(args, start_new_session=True, **kwargs)
    return "new session"


def mode_end(payload):
    variant = spawn_worker(payload.get("session_id"))
    log(f"end: worker spawned ({variant}) for session {payload.get('session_id')}")
    return 0


def mode_worker(session_id):
    own = next((s for s in read_sessions() if s.get("sessionId") == session_id), None)
    if own:
        started = time.time()
        deadline = started + WAIT_FOR_EXIT_S
        while process_alive(int(own["pid"]), own.get("procStart")):
            if time.time() > deadline:
                log(f"worker: session {session_id} still alive after {WAIT_FOR_EXIT_S}s; skipped")
                return 0
            time.sleep(1)
        log(f"worker: waited {time.time() - started:.0f}s for pid {own['pid']} to exit")
    else:
        log(f"worker: own session file not found for {session_id}; did not wait")
    if other_sessions_running(session_id):
        log("worker: other sessions running; skipped")
        return 0
    log("worker: last session ended; syncing")
    return run_sync()


JOIN_BOOTSTRAP = [".gitignore", ".gitattributes", "skills/claude-brain"]
PUSH_LIMIT_BYTES = 100 * 1024 * 1024


def mode_join(remote, branch, machine):
    """Join this machine's ~/.claude to the shared branch, keeping its own state.

    Steps: init (Windows: autocrlf off before any checkout), fetch, check out
    the allowlist, attributes and this skill from the remote, register the
    merge driver, refuse files over 100 MB, commit the local state, merge the
    remote branch with --allow-unrelated-histories, push. On merge conflicts
    the repo is left mid-merge and brain-sync-conflict.md lists the files for
    Claude to resolve. Exit 0 joined, 1 conflict or error.
    """
    d = brain_dir()
    os.makedirs(d, exist_ok=True)
    if machine:
        os.makedirs(os.path.join(d, "local"), exist_ok=True)
        with open(os.path.join(d, "local", "machine-name"), "w", encoding="utf-8", newline="\n") as f:
            f.write(machine.strip().lower() + "\n")
    try:
        if not os.path.isdir(os.path.join(d, ".git")):
            git("init", "--quiet", check=True)  # no -b: git < 2.28 on Klipper hosts
        if git("rev-parse", "--verify", "--quiet", "HEAD").returncode != 0:
            git("symbolic-ref", "HEAD", f"refs/heads/{branch}", check=True)
        if sys.platform.startswith("win"):
            git("config", "core.autocrlf", "false", check=True)
        if git("remote", "get-url", "origin").returncode != 0:
            git("remote", "add", "origin", remote, check=True)
        git("fetch", "--quiet", "origin", branch, check=True)
        git("checkout", f"origin/{branch}", "--", *JOIN_BOOTSTRAP, check=True)
        git("reset", "--quiet", check=False)
        register_merge_driver()

        git("add", "-A", check=True)
        staged = git("diff", "--cached", "--name-only", "-z").stdout
        too_big = [p for p in filter(None, staged.split("\0"))
                   if os.path.isfile(os.path.join(d, p))
                   and os.path.getsize(os.path.join(d, p)) > PUSH_LIMIT_BYTES]
        if too_big:
            git("reset", "--quiet", check=False)
            log(f"join: files over 100 MB, nothing committed: {too_big}")
            print("Files over 100 MB (GitHub limit); move them out or set up Git LFS:")
            print("".join(f"  {p}\n" for p in too_big), end="")
            return 1
        if staged:
            git("commit", "--quiet", "-m", f"Join from {socket.gethostname()}", check=True)

        merge = git("merge", "--no-edit", "--allow-unrelated-histories", f"origin/{branch}")
        if merge.returncode != 0:
            files = git("diff", "--name-only", "--diff-filter=U").stdout.split()
            write_note(
                "# Unresolved claude-brain join conflict\n\n"
                f"Joining origin/{branch} stopped mid-merge on {time.strftime('%Y-%m-%d %H:%M')} "
                f"({socket.gethostname()}).\nResolve the files below so both sides are kept, "
                "then `git commit`, `git push -u origin HEAD`, delete this note and run the build.\n\n"
                "Conflicting files:\n" + "".join(f"- {f}\n" for f in files or ["(unknown)"]))
            log(f"join: merge conflict in {files}")
            print(f"Merge conflicts, see {note_path()}")
            return 1
        if git("push", "--quiet", "-u", "origin", f"HEAD:{branch}").returncode != 0:
            log("join: push failed")
            print("Joined locally, but the push failed; run `brain_sync.py now` later.")
            return 1
        log("join: complete")
        print("Joined. Next: run brain_build.py.")
        return 0
    except RuntimeError as exc:
        log(f"join: {exc}")
        print(exc)
        return 1


def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    mode = argv[0]
    if mode == "start":
        return mode_start(read_stdin_json())
    if mode == "end":
        return mode_end(read_stdin_json())
    if mode == "worker":
        return mode_worker(argv[1] if len(argv) > 1 else "")
    if mode == "now":
        return run_sync()
    if mode == "join":
        args = argv[1:]
        machine = None
        if "--machine" in args:
            i = args.index("--machine")
            machine = args[i + 1] if i + 1 < len(args) else None
            args = args[:i] + args[i + 2:]
        remote = args[0] if args else DEFAULT_REMOTE
        branch = args[1] if len(args) > 1 else DEFAULT_BRANCH
        return mode_join(remote, branch, machine)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:  # hooks must never break a session
        log(f"unexpected error: {exc!r}")
        sys.exit(0)
