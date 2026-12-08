"""Behaviour tests for the claude-brain scripts.

Run: python -m unittest discover -s <skill>/tests -v
Every test builds its own temporary git repos (a bare "GitHub" remote plus one
clone per simulated machine) and drives the scripts as separate processes.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(SKILL, "scripts")
BRAIN_ROOT = os.path.dirname(os.path.dirname(SKILL))
SYNC = os.path.join(SCRIPTS, "brain_sync.py")
BUILD = os.path.join(SCRIPTS, "brain_build.py")
BRANCH = "claude-local-brain"
IS_WIN = sys.platform.startswith("win")
OS_FILE = "settings.windows.json" if IS_WIN else "settings.posix.json"
OS_NAME = "windows" if IS_WIN else ("macos" if sys.platform == "darwin" else "linux")
GITATTRIBUTES = "history.jsonl merge=union\n*.json merge=claude-json\n*.png binary\n"
NOTE = os.path.join("projects", "p", "memory", "note.md")
GIT_ID = {"GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
          "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.invalid"}


def run(cmd, cwd=None, env=None, stdin_text=None):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True,
                          input=stdin_text, encoding="utf-8")


def git(repo, *args):
    p = run(["git", "-C", repo, *args])
    if p.returncode != 0:
        raise AssertionError(f"git {args} failed: {p.stderr}")
    return p.stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class Machines(unittest.TestCase):
    """A bare remote and two clones A and B on the same branch."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-brain-test-")
        self.remote = os.path.join(self.tmp, "remote.git")
        run(["git", "init", "--bare", "-q", self.remote])
        seed = os.path.join(self.tmp, "seed")
        run(["git", "init", "-q", "-b", BRANCH, seed])
        self._identity(seed)
        write(os.path.join(seed, ".gitattributes"), GITATTRIBUTES)
        shutil.copy(os.path.join(BRAIN_ROOT, ".gitignore"), os.path.join(seed, ".gitignore"))
        shutil.copytree(SCRIPTS, os.path.join(seed, "skills", "claude-brain", "scripts"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        write(os.path.join(seed, "settings.base.json"), json.dumps({"theme": "dark", "model": "x"}, indent=2) + "\n")
        write(os.path.join(seed, "history.jsonl"), '{"display":"seed"}\n')
        write(os.path.join(seed, NOTE), "line one\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-q", "-m", "seed")
        git(seed, "remote", "add", "origin", self.remote)
        git(seed, "push", "-q", "origin", BRANCH)
        self.a = self._clone("a")
        self.b = self._clone("b")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _identity(self, repo):
        git(repo, "config", "user.name", "test")
        git(repo, "config", "user.email", "test@example.invalid")
        git(repo, "config", "core.autocrlf", "false")

    def _clone(self, name):
        path = os.path.join(self.tmp, name)
        run(["git", "-c", "core.autocrlf=false", "clone", "-q", "-b", BRANCH, self.remote, path])
        self._identity(path)
        return path

    def env(self, repo):
        return dict(os.environ, CLAUDE_BRAIN_DIR=repo)

    def sync_now(self, repo):
        return run([sys.executable, SYNC, "now"], env=self.env(repo))

    def remote_head(self):
        return git(self.remote, "rev-parse", BRANCH)

    def append(self, repo, rel, text):
        with open(os.path.join(repo, rel), "a", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def set_json(self, repo, rel, **changes):
        path = os.path.join(repo, rel)
        data = json.loads(read(path))
        data.update(changes)
        write(path, json.dumps(data, indent=2) + "\n")


class SyncMerging(Machines):

    def test_edits_on_both_machines_end_up_everywhere(self):
        self.set_json(self.a, "settings.base.json", theme="light")
        self.append(self.a, "history.jsonl", '{"display":"typed on A"}\n')
        self.set_json(self.b, "settings.base.json", newKey=1)
        self.append(self.b, "history.jsonl", '{"display":"typed on B"}\n')

        self.assertEqual(self.sync_now(self.a).returncode, 0)
        self.assertEqual(self.sync_now(self.b).returncode, 0)
        self.assertEqual(self.sync_now(self.a).returncode, 0)

        expected = {"theme": "light", "model": "x", "newKey": 1}
        for repo in (self.a, self.b):
            self.assertEqual(json.loads(read(os.path.join(repo, "settings.base.json"))), expected)
            lines = read(os.path.join(repo, "history.jsonl")).splitlines()
            self.assertEqual(sorted(lines), sorted(['{"display":"seed"}', '{"display":"typed on A"}',
                                                    '{"display":"typed on B"}']))
            self.assertEqual(git(repo, "rev-parse", "HEAD"), self.remote_head())
        self.assertFalse(os.path.exists(os.path.join(self.b, "brain-sync-conflict.md")))

    def test_same_line_changed_on_both_machines_leaves_note_and_keeps_local_work(self):
        write(os.path.join(self.a, NOTE), "changed on A\n")
        write(os.path.join(self.b, NOTE), "changed on B\n")
        self.assertEqual(self.sync_now(self.a).returncode, 0)
        remote_after_a = self.remote_head()

        self.assertEqual(self.sync_now(self.b).returncode, 1)

        note = read(os.path.join(self.b, "brain-sync-conflict.md"))
        self.assertIn("projects/p/memory/note.md", note)
        self.assertEqual(self.remote_head(), remote_after_a)
        self.assertEqual(read(os.path.join(self.b, NOTE)), "changed on B\n")
        self.assertIn("changed on B", git(self.b, "show", "HEAD:projects/p/memory/note.md"))
        self.assertFalse(os.path.exists(os.path.join(self.b, ".git", "MERGE_HEAD")))

    def test_same_json_key_changed_differently_is_reported(self):
        self.set_json(self.a, "settings.base.json", theme="light")
        self.set_json(self.b, "settings.base.json", theme="blue")
        self.assertEqual(self.sync_now(self.a).returncode, 0)
        self.assertEqual(self.sync_now(self.b).returncode, 1)
        self.assertIn("settings.base.json", read(os.path.join(self.b, "brain-sync-conflict.md")))

    def test_settings_change_from_other_machine_is_built_after_sync(self):
        p = run([sys.executable, BUILD, "--force"], env=self.env(self.b))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(json.loads(read(os.path.join(self.b, "settings.json")))["theme"], "dark")

        self.set_json(self.a, "settings.base.json", theme="light")
        self.assertEqual(self.sync_now(self.a).returncode, 0)
        self.assertEqual(self.sync_now(self.b).returncode, 0)

        self.assertEqual(json.loads(read(os.path.join(self.b, "settings.json")))["theme"], "light")
        self.assertFalse(os.path.exists(os.path.join(self.b, "brain-sync-conflict.md")))

    def test_stale_settings_are_rebuilt_by_a_sync_that_merges_nothing_settings_related(self):
        run([sys.executable, BUILD, "--force"], env=self.env(self.b))
        git(self.b, "add", "-A")
        git(self.b, "commit", "-q", "-m", "b local state")
        self.set_json(self.a, "settings.base.json", theme="light")
        self.assertEqual(self.sync_now(self.a).returncode, 0)
        git(self.b, "pull", "-q", "--no-edit", "origin", BRANCH)  # layer change arrives without a build
        self.assertEqual(json.loads(read(os.path.join(self.b, "settings.json")))["theme"], "dark")
        self.append(self.a, "history.jsonl", '{"display":"only history"}\n')
        self.assertEqual(self.sync_now(self.a).returncode, 0)

        self.assertEqual(self.sync_now(self.b).returncode, 0)

        self.assertEqual(json.loads(read(os.path.join(self.b, "settings.json")))["theme"], "light")

    def test_config_change_on_one_machine_reaches_the_other(self):
        run([sys.executable, BUILD, "--force"], env=self.env(self.b))
        path = os.path.join(self.b, "settings.json")
        s = json.loads(read(path))
        s["theme"] = "blue"
        write(path, json.dumps(s, indent=2) + "\n")

        self.assertEqual(self.sync_now(self.b).returncode, 0)
        self.assertEqual(self.sync_now(self.a).returncode, 0)

        self.assertEqual(json.loads(read(os.path.join(self.a, "settings.json")))["theme"], "blue")

    def test_sync_during_unresolved_merge_commits_and_pushes_nothing(self):
        write(os.path.join(self.a, NOTE), "changed on A\n")
        write(os.path.join(self.b, NOTE), "changed on B\n")
        self.sync_now(self.a)
        git(self.b, "add", "-A")
        git(self.b, "commit", "-q", "-m", "B local")
        git(self.b, "fetch", "-q", "origin")
        run(["git", "-C", self.b, "merge", f"origin/{BRANCH}"])  # leaves conflict markers
        self.assertIn("<<<<<<<", read(os.path.join(self.b, NOTE)))
        remote_before = self.remote_head()
        head_before = git(self.b, "rev-parse", "HEAD")

        self.assertEqual(self.sync_now(self.b).returncode, 1)

        self.assertEqual(self.remote_head(), remote_before)
        self.assertEqual(git(self.b, "rev-parse", "HEAD"), head_before)
        self.assertNotIn("<<<<<<<", git(self.remote, "show", f"{BRANCH}:projects/p/memory/note.md"))
        self.assertTrue(os.path.exists(os.path.join(self.b, "brain-sync-conflict.md")))

    def test_start_hook_prints_open_note_and_never_fails(self):
        write(os.path.join(self.a, NOTE), "changed on A\n")
        write(os.path.join(self.b, NOTE), "changed on B\n")
        self.sync_now(self.a)
        p = run([sys.executable, SYNC, "start"], env=self.env(self.b),
                stdin_text=json.dumps({"session_id": "test-session"}))
        self.assertEqual(p.returncode, 0)
        self.assertIn("projects/p/memory/note.md", p.stdout)


class Join(Machines):
    """A machine with its own ~/.claude joins and contributes its state."""

    def make_machine(self, claude_md=None):
        j = os.path.join(self.tmp, "newbox", ".claude")
        write(os.path.join(j, "history.jsonl"), '{"display":"typed on newbox"}\n')
        write(os.path.join(j, "projects", "-home-x", "memory", "own.md"), "newbox fact\n")
        write(os.path.join(j, ".credentials.json"), '{"token":"secret"}\n')
        if claude_md:
            write(os.path.join(j, "CLAUDE.md"), claude_md)
        return j

    def join(self, j):
        env = dict(os.environ, CLAUDE_BRAIN_DIR=j, **GIT_ID)
        return run([sys.executable, SYNC, "join", self.remote, BRANCH, "--machine", "NewBox"], env=env)

    def test_join_contributes_own_state_and_never_commits_credentials(self):
        j = self.make_machine()
        p = self.join(j)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

        tree = git(self.remote, "ls-tree", "-r", "--name-only", BRANCH).splitlines()
        self.assertIn("projects/-home-x/memory/own.md", tree)
        self.assertIn("projects/p/memory/note.md", tree)
        self.assertNotIn(".credentials.json", tree)
        self.assertEqual(git(self.remote, "log", "--all", "--format=%H", "--", ".credentials.json"), "")
        history = git(self.remote, "show", f"{BRANCH}:history.jsonl").splitlines()
        self.assertEqual(sorted(history), sorted(['{"display":"seed"}', '{"display":"typed on newbox"}']))
        self.assertEqual(read(os.path.join(j, "local", "machine-name")).strip(), "newbox")
        self.assertTrue(os.path.exists(os.path.join(j, ".credentials.json")))

    def test_join_after_documented_git_bootstrap_ends_on_shared_branch(self):
        j = self.make_machine()
        for args in (["init", "-q"], ["config", "core.autocrlf", "false"],
                     ["remote", "add", "origin", self.remote], ["fetch", "-q", "origin", BRANCH],
                     ["checkout", f"origin/{BRANCH}", "--", "skills/claude-brain", ".gitignore", ".gitattributes"]):
            git(j, *args)

        self.assertEqual(self.join(j).returncode, 0)

        self.assertEqual(git(j, "rev-parse", "--abbrev-ref", "HEAD"), BRANCH)
        self.append(j, "history.jsonl", '{"display":"after join"}\n')
        self.assertEqual(run([sys.executable, SYNC, "now"],
                             env=dict(os.environ, CLAUDE_BRAIN_DIR=j, **GIT_ID)).returncode, 0)
        self.assertIn("after join", git(self.remote, "show", f"{BRANCH}:history.jsonl"))

    def test_join_with_conflicting_claude_md_stops_mid_merge_for_claude(self):
        write(os.path.join(self.a, "CLAUDE.md"), "# Rules\nshared rule\n")
        self.sync_now(self.a)
        before = self.remote_head()
        j = self.make_machine(claude_md="# Rules\nnewbox rule\n")

        p = self.join(j)

        self.assertEqual(p.returncode, 1)
        self.assertIn("CLAUDE.md", read(os.path.join(j, "brain-sync-conflict.md")))
        self.assertTrue(os.path.exists(os.path.join(j, ".git", "MERGE_HEAD")))
        self.assertEqual(self.remote_head(), before)
        self.assertEqual(git(j, "log", "--all", "--format=%H", "--", ".credentials.json"), "")


class SessionGate(Machines):
    """Sync only runs when no other Claude Code session is alive."""

    def setUp(self):
        super().setUp()
        self.children = []
        self.sessions = os.path.join(self.a, "sessions")
        os.makedirs(self.sessions)

    def tearDown(self):
        for c in self.children:
            c.kill()
            c.wait()
        super().tearDown()

    def spawn_sleeper(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.children.append(child)
        return child

    def start_time(self, pid):
        if not sys.platform.startswith("win"):
            return None
        out = run(["powershell", "-NoProfile", "-Command",
                   f"(Get-Process -Id {pid}).StartTime.ToFileTimeUtc()"]).stdout.strip()
        return out

    def register(self, pid, session_id, proc_start=None):
        entry = {"pid": pid, "sessionId": session_id}
        if proc_start:
            entry["procStart"] = proc_start
        write(os.path.join(self.sessions, f"{pid}.json"), json.dumps(entry))

    def start_hook(self, session_id):
        return run([sys.executable, SYNC, "start"], env=self.env(self.a),
                   stdin_text=json.dumps({"session_id": session_id}))

    def test_other_live_session_blocks_sync(self):
        other = self.spawn_sleeper()
        self.register(other.pid, "other", self.start_time(other.pid))
        self.append(self.a, "history.jsonl", '{"display":"x"}\n')
        before = self.remote_head()
        self.start_hook("own")
        self.assertEqual(self.remote_head(), before)

    def test_only_own_session_alive_syncs(self):
        own = self.spawn_sleeper()
        self.register(own.pid, "own", self.start_time(own.pid))
        self.append(self.a, "history.jsonl", '{"display":"x"}\n')
        before = self.remote_head()
        self.start_hook("own")
        self.assertNotEqual(self.remote_head(), before)

    def test_stale_entries_do_not_block(self):
        dead = self.spawn_sleeper()
        dead_pid = dead.pid
        dead.kill()
        dead.wait()
        self.register(dead_pid, "crashed")
        if sys.platform.startswith("win"):
            reused = self.spawn_sleeper()
            self.register(reused.pid, "pid-reused", proc_start="116444736000000000")
        self.append(self.a, "history.jsonl", '{"display":"x"}\n')
        before = self.remote_head()
        self.start_hook("own")
        self.assertNotEqual(self.remote_head(), before)

    def test_end_hook_syncs_only_after_session_process_exits(self):
        own = self.spawn_sleeper()
        self.register(own.pid, "own", self.start_time(own.pid))
        self.append(self.a, "history.jsonl", '{"display":"x"}\n')
        before = self.remote_head()

        p = run([sys.executable, SYNC, "end"], env=self.env(self.a),
                stdin_text=json.dumps({"session_id": "own"}))
        self.assertEqual(p.returncode, 0)
        time.sleep(3)
        self.assertEqual(self.remote_head(), before)

        own.kill()
        own.wait()
        deadline = time.time() + 30
        while time.time() < deadline and self.remote_head() == before:
            time.sleep(0.5)
        self.assertNotEqual(self.remote_head(), before)


class SettingsBuild(unittest.TestCase):

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="claude-brain-settings-")
        self.env = dict(os.environ, CLAUDE_BRAIN_DIR=self.d)
        self.base = {"theme": "dark", "permissions": {"allow": ["WebSearch"]}}
        self.osd = {"statusLine": {"type": "command", "command": "old"},
                    "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "stop"}]}]}}
        self.save("settings.base.json", self.base)
        self.save(OS_FILE, self.osd)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def save(self, name, data):
        write(os.path.join(self.d, name), json.dumps(data, indent=2) + "\n")

    def load(self, name):
        return json.loads(read(os.path.join(self.d, name)))

    def build(self, *args):
        return run([sys.executable, BUILD, *args], env=self.env)

    def test_build_combines_base_and_os_file(self):
        self.assertEqual(self.build().returncode, 0)
        self.assertEqual(self.load("settings.json"), {
            "theme": "dark", "permissions": {"allow": ["WebSearch"]},
            "statusLine": {"type": "command", "command": "old"},
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "stop"}]}]}})

    def test_edits_in_settings_json_flow_back_to_their_source(self):
        self.build()
        s = self.load("settings.json")
        s["theme"] = "light"
        s["statusLine"]["command"] = "new"
        s["tui"] = "fullscreen"
        s["env"] = {"X": "1"}
        s["autoMode"] = {"environment": ["machine specific"]}
        self.save("settings.json", s)

        self.assertEqual(self.build().returncode, 0)

        base, osd = self.load("settings.base.json"), self.load(OS_FILE)
        self.assertEqual(base["theme"], "light")
        self.assertEqual(base["tui"], "fullscreen")
        self.assertEqual(osd["statusLine"]["command"], "new")
        self.assertEqual(osd["env"], {"X": "1"})
        self.assertNotIn("autoMode", base)
        self.assertNotIn("autoMode", osd)
        self.assertEqual(self.load("settings.json")["autoMode"], {"environment": ["machine specific"]})
        self.assertNotIn("theme", osd)
        self.assertNotIn("statusLine", base)

    def test_removed_key_is_removed_from_its_source(self):
        self.build()
        s = self.load("settings.json")
        del s["statusLine"]
        self.save("settings.json", s)
        self.assertEqual(self.build().returncode, 0)
        self.assertNotIn("statusLine", self.load(OS_FILE))

    def test_new_env_key_goes_to_os_part_and_new_permission_key_to_base(self):
        self.base["env"] = {"SHARED": "1"}
        self.osd["env"] = {"OS_ONLY": "1"}
        self.save("settings.base.json", self.base)
        self.save(OS_FILE, self.osd)
        write(os.path.join(self.d, "local", "machine-name"), "box-a\n")
        self.save(os.path.join("machines", "box-a.settings.json"), {"permissions": {"allow": ["Bash(box*)"]}})
        self.build()
        s = self.load("settings.json")
        s["env"]["NEW_VAR"] = "1"
        s["permissions"]["deny"] = ["Bash(rm -rf*)"]
        self.save("settings.json", s)

        self.assertEqual(self.build().returncode, 0)

        self.assertEqual(self.load(OS_FILE)["env"], {"OS_ONLY": "1", "NEW_VAR": "1"})
        self.assertEqual(self.load("settings.base.json")["permissions"]["deny"], ["Bash(rm -rf*)"])
        self.assertNotIn("deny", self.load(os.path.join("machines", "box-a.settings.json"))["permissions"])

    def test_list_split_across_layers_removes_where_held_and_adds_to_base(self):
        write(os.path.join(self.d, "local", "machine-name"), "box-a\n")
        self.save(os.path.join("machines", "box-a.settings.json"), {"permissions": {"allow": ["Bash(box*)"]}})
        self.build()
        s = self.load("settings.json")
        s["permissions"]["allow"] = ["WebSearch", "WebFetch"]
        self.save("settings.json", s)

        self.assertEqual(self.build().returncode, 0)

        self.assertEqual(self.load("settings.base.json")["permissions"]["allow"], ["WebSearch", "WebFetch"])
        self.assertEqual(self.load(os.path.join("machines", "box-a.settings.json"))["permissions"]["allow"], [])

    def test_scalar_held_by_two_layers_is_ambiguous_and_nothing_is_written(self):
        self.base["theme"] = "dark"
        self.osd["theme"] = "light"
        self.save("settings.base.json", self.base)
        self.save(OS_FILE, self.osd)
        self.build()
        s = self.load("settings.json")
        s["theme"] = "blue"
        self.save("settings.json", s)
        before = {n: read(os.path.join(self.d, n)) for n in ("settings.base.json", OS_FILE, "settings.json")}

        p = self.build()

        self.assertEqual(p.returncode, 2)
        self.assertIn("theme", p.stdout)
        for name, text in before.items():
            self.assertEqual(read(os.path.join(self.d, name)), text)

    def test_real_paths_written_by_claude_code_fold_back_as_placeholders(self):
        self.osd["statusLine"]["command"] = '{python} "{home}/.claude/statusline-usage.py"'
        self.save(OS_FILE, self.osd)
        self.build()
        s = self.load("settings.json")
        home = os.path.dirname(self.d).replace("\\", "/")
        python = sys.executable.replace("\\", "/")
        self.assertEqual(s["statusLine"]["command"], f'{python} "{home}/.claude/statusline-usage.py"')
        s["statusLine"]["command"] = f'{python} "{home}/.claude/other-status.py"'
        s["permissions"]["allow"] = ["WebSearch", f"Read({home}/notes/**)"]
        self.save("settings.json", s)

        self.assertEqual(self.build().returncode, 0)

        self.assertEqual(self.load(OS_FILE)["statusLine"]["command"],
                         '{python} "{home}/.claude/other-status.py"')
        self.assertEqual(self.load("settings.base.json")["permissions"]["allow"],
                         ["WebSearch", "Read({home}/notes/**)"])
        for name in ("settings.base.json", OS_FILE):
            text = read(os.path.join(self.d, name))
            self.assertNotIn(home, text)
            self.assertNotIn(python, text)

    def test_machine_layer_applies_last_and_keeps_its_own_edits(self):
        write(os.path.join(self.d, "local", "machine-name"), "box-a\n")
        self.save(os.path.join("machines", "box-a.settings.json"),
                  {"permissions": {"allow": ["Bash(box-tool*)"]}, "preferredNotifChannel": "bell"})
        self.assertEqual(self.build().returncode, 0)
        s = self.load("settings.json")
        self.assertEqual(s["permissions"]["allow"], ["WebSearch", "Bash(box-tool*)"])
        self.assertEqual(s["preferredNotifChannel"], "bell")

        s["preferredNotifChannel"] = "terminal"
        s["theme"] = "light"
        self.save("settings.json", s)
        self.assertEqual(self.build().returncode, 0)

        machine = self.load(os.path.join("machines", "box-a.settings.json"))
        self.assertEqual(machine["preferredNotifChannel"], "terminal")
        self.assertNotIn("preferredNotifChannel", self.load("settings.base.json"))
        self.assertEqual(self.load("settings.base.json")["theme"], "light")
        self.assertNotIn("theme", machine)

    def test_build_selects_os_and_machine_files_by_name(self):
        write(os.path.join(self.d, "local", "machine-name"), "Box-A\n")
        write(os.path.join(self.d, "os", f"{OS_NAME}.md"), "# existing os rules\n")
        self.assertEqual(self.build().returncode, 0)
        self.assertEqual(read(os.path.join(self.d, "local", "os.md")), f"@../os/{OS_NAME}.md\n")
        self.assertEqual(read(os.path.join(self.d, "local", "machine.md")), "@../machines/box-a.md\n")
        self.assertEqual(read(os.path.join(self.d, "os", f"{OS_NAME}.md")), "# existing os rules\n")
        self.assertTrue(os.path.exists(os.path.join(self.d, "machines", "box-a.md")))

    def test_unknown_settings_json_is_not_overwritten_without_force(self):
        self.save("settings.json", {"theme": "something else"})
        p = self.build()
        self.assertEqual(p.returncode, 2)
        self.assertEqual(self.load("settings.json"), {"theme": "something else"})
        self.assertEqual(self.build("--force").returncode, 0)
        self.assertEqual(self.load("settings.json")["theme"], "dark")


class RealHookCommands(unittest.TestCase):
    """Every command generated from the real settings parts runs in its shell."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-brain-hooks-")
        self.d = os.path.join(self.tmp, "home with space" if not IS_WIN else "home", ".claude")
        self.markers = os.path.join(self.tmp, "markers")
        os.makedirs(self.markers)
        os.makedirs(self.d)
        for name in ("settings.base.json", OS_FILE):
            shutil.copy(os.path.join(BRAIN_ROOT, name), os.path.join(self.d, name))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def stub_scripts(self, commands):
        """Create a stub for every .py path a command references; it writes a marker."""
        home = os.path.dirname(self.d).replace("\\", "/")
        for cmd in commands:
            for part in cmd.split('"'):
                if part.startswith(home) and part.endswith(".py"):
                    write(part, "import os, sys\n"
                                f"open(os.path.join({self.markers!r}, os.path.basename(__file__) + "
                                "'-' + '_'.join(sys.argv[1:])), 'w').close()\n")

    def shell_for(self, hook_shell):
        if hook_shell == "powershell":
            return ["powershell", "-NoProfile", "-Command"]
        sh = shutil.which("sh")
        if IS_WIN and sh and "system32" in sh.lower():
            sh = None
        return [sh, "-c"] if sh else None

    def test_generated_commands_execute_their_scripts(self):
        p = run([sys.executable, BUILD, "--force"], env=dict(os.environ, CLAUDE_BRAIN_DIR=self.d))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        s = json.loads(read(os.path.join(self.d, "settings.json")))
        default_shell = "powershell" if IS_WIN and not shutil.which("sh") else "bash"
        jobs = [(h["command"], h.get("shell", default_shell))
                for groups in s["hooks"].values() for g in groups for h in g["hooks"]]
        jobs.append((s["statusLine"]["command"], default_shell))
        self.assertGreaterEqual(len(jobs), 5)
        self.stub_scripts([c for c, _ in jobs])

        for cmd, hook_shell in jobs:
            shell = self.shell_for(hook_shell)
            if shell is None:
                self.skipTest(f"no shell for {hook_shell}")
            for f in os.listdir(self.markers):
                os.remove(os.path.join(self.markers, f))
            r = subprocess.run(shell + [cmd], capture_output=True, text=True, stdin=subprocess.DEVNULL)
            self.assertEqual(r.returncode, 0, f"{cmd}\n{r.stdout}{r.stderr}")
            self.assertEqual(len(os.listdir(self.markers)), 1, f"script did not run: {cmd}")


if __name__ == "__main__":
    unittest.main()
