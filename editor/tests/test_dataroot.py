# SPDX-License-Identifier: GPL-3.0-or-later
"""The packaged app's per-user data folder (editor/dataroot.py, editor/paths.py, packaging/windows/app.py) and its
single-copy guard (editor/onecopy.py), on temporary folders only (never the checkout's settings, never a game):

- which folder: Windows, macOS and Linux locations; the packaged app sets it; a source run keeps the checkout unless
  SCRAPEDIT_DATA_ROOT is set ("user" or a folder); SCRAPEDIT_CONFIG wins over both;
- a second, separate copy of the code with the same data folder finds the same settings, backup, base data and levels,
  and needs no first start;
- adoption of an earlier copy's data beside the program: into a fresh data folder; not when the data folder is set up
  or holds a target already; a move interrupted while copying, and after the copy but before the old folder was
  removed; another drive (rename refused); unreadable old settings;
- the single-copy guard: a second holder is refused and learns where the first answers; a crashed holder's leftover
  lock file does not block;
- the app's log files stay within their limit.

Run: python -I editor/tests/test_dataroot.py
"""
import inspect
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path.insert(0, str(EDITOR))
import dataroot  # noqa: E402
import onecopy  # noqa: E402

ROOT = needs.temp_root("scrapedit-dataroot-test-")
fails = 0


def check(msg, ok, extra=None):
    global fails
    print(("PASS " if ok else "FAIL ") + msg + (f"  ({extra})" if extra is not None and not ok else ""))
    fails += 0 if ok else 1


def clean_env(**kw):
    env = {k: v for k, v in os.environ.items() if not k.startswith("SCRAPEDIT_")}
    env.update(kw)
    return env


def ask(code_dir, snippet, **env):
    """Run snippet with code_dir (an editor folder) first on the path, in its own process; return its JSON output."""
    r = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(code_dir)!r}); " + snippet],
                       env=clean_env(**env), capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-2000:])
    return json.loads(r.stdout.strip().splitlines()[-1])


def tree(d):
    d = Path(d)
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(d.rglob("*")) if p.is_file()} if d.exists() else {}


# ---------------------------------------------------------------- which folder

home = ROOT / "home"
check("Windows: %LOCALAPPDATA%\\SCRAPSCRAP Levels",
      dataroot.default_root({"LOCALAPPDATA": str(ROOT / "lad")}, "win32", home) == ROOT / "lad" / "SCRAPSCRAP Levels")
check("Windows without LOCALAPPDATA: the usual place under the home folder",
      dataroot.default_root({}, "win32", home) == home / "AppData" / "Local" / "SCRAPSCRAP Levels")
check("macOS: ~/Library/Application Support/SCRAPSCRAP Levels",
      dataroot.default_root({}, "darwin", home) == home / "Library" / "Application Support" / "SCRAPSCRAP Levels")
check("Linux: ~/.local/share/scrapscrap-levels", dataroot.default_root({}, "linux", home) == home / ".local" / "share" / "scrapscrap-levels")
check("Linux: $XDG_DATA_HOME/scrapscrap-levels",
      dataroot.default_root({"XDG_DATA_HOME": str(ROOT / "xdg")}, "linux", home) == ROOT / "xdg" / "scrapscrap-levels")
check("Linux: a relative XDG_DATA_HOME is ignored", dataroot.default_root({"XDG_DATA_HOME": "rel"}, "linux", home) == home / ".local" / "share" / "scrapscrap-levels")

env = {"LOCALAPPDATA": str(ROOT / "lad")}
got = dataroot.launcher_env(True, env)
check("packaged: the launcher sets SCRAPEDIT_DATA_ROOT to the per-user folder",
      env.get("SCRAPEDIT_DATA_ROOT") == str(dataroot.default_root(env)) and got == dataroot.default_root(env).resolve(), env)
env = {"SCRAPEDIT_DATA_ROOT": str(ROOT / "mine")}
check("packaged: a data folder given in the environment is kept", dataroot.launcher_env(True, env) == (ROOT / "mine").resolve()
      and env["SCRAPEDIT_DATA_ROOT"] == str(ROOT / "mine"))
env = {"SCRAPEDIT_CONFIG": str(ROOT / "c" / "config.json")}
check("packaged with SCRAPEDIT_CONFIG: no data folder", dataroot.launcher_env(True, env) is None and "SCRAPEDIT_DATA_ROOT" not in env)
env = {}
check("source run: nothing set", dataroot.launcher_env(False, env) is None and env == {})
check("source run with the variable: that folder", dataroot.launcher_env(False, {"SCRAPEDIT_DATA_ROOT": str(ROOT / "d")}) == (ROOT / "d").resolve())
check("SCRAPEDIT_DATA_ROOT=user: this system's per-user folder",
      dataroot.from_env({"SCRAPEDIT_DATA_ROOT": "user"}) == dataroot.default_root({}).resolve())

SHOW = ("import json, paths; print(json.dumps(dict(config=str(paths.CONFIG_FILE), root=str(paths.DATA_ROOT), "
        "pristine=paths.DEFAULTS['pristine_dir'], levels=paths.DEFAULTS['levels_dir'])))")
r = ask(EDITOR, SHOW)
check("source run, default: editor/config.json and the folders beside the checkout as before",
      r["config"] == str((EDITOR / "config.json").resolve()) and r["root"] == "None" and r["pristine"] == "../backup"
      and r["levels"] == "../levels", r)
D = ROOT / "root-src"
r = ask(EDITOR, SHOW, SCRAPEDIT_DATA_ROOT=str(D))
check("source run with SCRAPEDIT_DATA_ROOT: config.json in that folder, every folder inside it",
      r["config"] == str(D.resolve() / "config.json") and r["pristine"] == "backup" and r["levels"] == "levels", r)
r = ask(EDITOR, SHOW, SCRAPEDIT_DATA_ROOT=str(D), SCRAPEDIT_CONFIG=str(ROOT / "cfg" / "config.json"))
check("SCRAPEDIT_CONFIG wins over SCRAPEDIT_DATA_ROOT", r["config"] == str((ROOT / "cfg" / "config.json").resolve())
      and r["root"] == "None" and r["pristine"] == "../backup", r)
check("nothing was written into the data folder by importing paths", not D.exists())

# ---------------------------------------------------------------- a second copy finds the set-up

copies = []
for name in ("copyA", "copyB"):                          # two separate copies of the program
    c = ROOT / name / "editor"
    c.mkdir(parents=True)
    for f in EDITOR.glob("*.py"):
        shutil.copy2(f, c / f.name)
    copies.append(c)
SHARED = ROOT / "shared"
WHERE = ("import json, paths, firstrun; paths.config(); "
         "print(json.dumps(dict(pristine=str(paths.pristine_dir()), levels=str(paths.levels_dir()), base=str(paths.base_dir()), "
         "log=str(paths.path('install_log')), needed=firstrun.needed(), cfg=paths.read_config_file())))")
a = ask(copies[0], WHERE, SCRAPEDIT_DATA_ROOT=str(SHARED))
s = SHARED.resolve()
check("copy A: settings written in the data folder with every folder inside it",
      a["pristine"] == str(s / "backup") and a["levels"] == str(s / "levels") and a["base"] == str(s / "data" / "base-unknown")
      and a["log"] == str(s / "data" / "install_log.json"), a)
check("copy A: the settings name nothing outside the data folder (no tools_dir, no ../)",
      "tools_dir" not in a["cfg"] and ".." not in json.dumps(a["cfg"]) and a["cfg"]["build_dirs_extra"] == [], a["cfg"])
check("copy A: a first start is needed", a["needed"] is True)
(s / "backup").mkdir()                                   # what copy A's first start leaves behind
(s / "backup" / "level2").write_bytes(b"l2")
(s / "data" / "base-unknown").mkdir(parents=True)
sys.path.insert(0, str(EDITOR))
import paths  # noqa: E402  (BASE_FORMAT only)
(s / "data" / "base-unknown" / "meta.json").write_text(json.dumps({"format": paths.BASE_FORMAT}))
(s / "levels" / "mine").mkdir(parents=True)
cfg_before = (s / "config.json").read_bytes()
b = ask(copies[1], WHERE, SCRAPEDIT_DATA_ROOT=str(SHARED))
check("copy B: the same backup, levels, base data and install log as copy A",
      all(b[k] == a[k] for k in ("pristine", "levels", "base", "log")), (a, b))
check("copy B: no first start", b["needed"] is False, b)
check("copy B: the settings file is left as it was", (s / "config.json").read_bytes() == cfg_before)

# ---------------------------------------------------------------- adoption of an earlier copy's data


def earlier_copy(where, backup="backup-27323992"):
    """A trial copy's layout: settings, data, logs and window storage in the app folder, levels and backup above it."""
    app = where / "SCRAPSCRAP Levels"
    (app / "data" / "base-27323992").mkdir(parents=True)
    (app / "data" / "base-27323992" / "meta.json").write_text('{"format": 4}')
    (app / "data" / "builds.json").write_text('{"windows-27323992": {}}')
    (app / "data" / "install_log.json").write_text('[{"kind": "build", "label": "compass-test"}]')
    (app / "logs").mkdir()
    (app / "logs" / "app.log").write_text("old log\n")
    (app / "webview").mkdir()
    (app / "webview" / "x").write_text("storage")
    (app / "config.json").write_text(json.dumps({
        "game_data_dir": "", "pristine_dir": f"../{backup}", "levels_dir": "../levels", "base_cache_dir": "data/base-{build}",
        "tools_dir": "../tools", "port": 8765, "build_dirs_extra": ["../out"], "install_log": "data/install_log.json",
        "author": "kept"}, indent=2))
    (where / "levels" / "compass-test" / "build").mkdir(parents=True)
    (where / "levels" / "compass-test" / "level.json").write_text('{"name": "compass-test"}')
    (where / "levels" / "compass-test" / "build" / "level2").write_bytes(os.urandom(300_000))
    (where / backup).mkdir()
    for f in ("level2", "sharedassets2.assets"):
        (where / backup / f).write_bytes(os.urandom(500_000))
    (where / backup / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256((where / backup / f).read_bytes()).hexdigest()}  {f}\n" for f in ("level2", "sharedassets2.assets")))
    return app


def expect_moved(label, before, app, root, backup="backup-27323992"):
    check(f"{label}: levels, backup and data are in the data folder, unchanged",
          tree(root / "levels") == before["levels"] and tree(root / backup) == before["backup"]
          and tree(root / "data") == before["data"], sorted(tree(root)))
    check(f"{label}: nothing of them is left at the old places",
          not (app.parent / "levels").exists() and not (app.parent / backup).exists() and not (app / "data").exists())
    cfg = json.loads((root / "config.json").read_text())
    check(f"{label}: settings moved, with the folders inside the data folder and the rest kept",
          cfg["pristine_dir"] == backup and cfg["levels_dir"] == "levels" and cfg["author"] == "kept"
          and "tools_dir" not in cfg and cfg["build_dirs_extra"] == [] and not (app / "config.json").exists(), cfg)
    check(f"{label}: the move's journal and partial copies are gone",
          not (root / dataroot.JOURNAL).exists() and not any(p.name.endswith(".partial") for p in root.iterdir()))
    check(f"{label}: logs and window storage stay beside the old program", (app / "logs" / "app.log").exists() and (app / "webview" / "x").exists())


def snapshot(app, backup="backup-27323992"):
    return dict(levels=tree(app.parent / "levels"), backup=tree(app.parent / backup), data=tree(app / "data"))


# fresh data folder, same drive
w = ROOT / "adopt1"
app = earlier_copy(w)
root = ROOT / "lad1" / "SCRAPSCRAP Levels"
before = snapshot(app)
plan = dataroot.adoption_plan(app, root)
check("fresh: a plan with data, levels and backup", plan and not plan.get("refused") and
      sorted(i["what"] for i in plan["items"]) == ["backup", "data", "levels"] and plan["size"] > 1_000_000, plan)
check("fresh: making the plan touched nothing", not root.exists() and snapshot(app) == before)
q = dataroot.question(plan)
check("fresh: the question names both folders and the two answers",
      str(root.resolve()) in q and str(app.resolve()) in q and "OK" in q and "Cancel" in q, q)
check("the question says it is asked only once and not offered again", "asked only once" in q and "not be offered again" in q, q)
check("no em-dash or en-dash in the question", all(chr(c) not in q for c in (0x2013, 0x2014)))
notes = dataroot.adopt(plan)
expect_moved("fresh", before, app, root.resolve())
check("fresh: no notes", notes == [], notes)
r = ask(EDITOR, "import json, paths; print(json.dumps(dict(p=str(paths.pristine_dir()), l=str(paths.levels_dir()), "
        "b=str(paths.path('install_log')))))", SCRAPEDIT_DATA_ROOT=str(root))
check("fresh: the editor then finds the moved backup, levels and install log there",
      r == dict(p=str(root.resolve() / "backup-27323992"), l=str(root.resolve() / "levels"),
                b=str(root.resolve() / "data" / "install_log.json")), r)
check("after the move: nothing more to adopt", dataroot.adoption_plan(app, root) is None)

# a data folder that is set up already: nothing adopted, nothing touched
w = ROOT / "adopt2"
app = earlier_copy(w)
root = ROOT / "lad2" / "SCRAPSCRAP Levels"
root.mkdir(parents=True)
(root / "config.json").write_text("{}")
before = snapshot(app)
check("set up already: no plan", dataroot.adoption_plan(app, root) is None)
(root / "config.json").unlink()
(root / "levels").mkdir()
(root / "levels" / "theirs").mkdir()
plan = dataroot.adoption_plan(app, root)
check("a target folder exists already: refused, saying which", plan and "levels" in (plan.get("refused") or ""), plan)
check("refused: nothing moved or written", snapshot(app) == before and sorted(p.name for p in root.iterdir()) == ["levels"])
try:
    dataroot.adopt(plan)
    check("refused plan: adopt() refuses too", False)
except dataroot.AdoptError:
    check("refused plan: adopt() refuses too", True)

# the app's own move (packaging/windows/app.py adopt_earlier), in one process with paths imported before the move as
# main() does: the editor then knows the game versions the earlier copy checked (data/builds.json)
w = ROOT / "adopt-app"
app = earlier_copy(w)
sums = dict(l.split()[::-1] for l in (w / "backup-27323992" / "SHA256SUMS").read_text().split("\n") if l)
(app / "data" / "builds.json").write_text(json.dumps({"windows-27323992": dict(
    platform="windows", steam_build="27323992", sha256=dict(sums, **{"globalgamemanagers.assets": "0" * 64}))}))
root = ROOT / "lad-app" / "SCRAPSCRAP Levels"
APP_PY = REPO / "packaging" / "windows" / "app.py"
r = ask(EDITOR, "import json, importlib.util, paths, dataroot; "
        f"spec = importlib.util.spec_from_file_location('app', {str(APP_PY)!r}); a = importlib.util.module_from_spec(spec); "
        "spec.loader.exec_module(a); "
        "W = type('W', (), dict(load_html=lambda s, h: None, create_confirmation_dialog=lambda s, t, q: True)); "
        f"ok = a.adopt_earlier(W(), dataroot.adoption_plan({str(app)!r}, {str(root)!r})); "
        "print(json.dumps(dict(ok=ok, key=paths.pristine_key(), p=str(paths.pristine_dir()))))",
        SCRAPEDIT_DATA_ROOT=str(root))
check("the app's move: the editor knows the moved backup's game version at once (no second first start)",
      r == dict(ok=True, key="windows-27323992", p=str(root.resolve() / "backup-27323992")), r)

# unreadable settings of the earlier copy
w = ROOT / "adopt3"
app = earlier_copy(w)
(app / "config.json").write_text("{not json")
plan = dataroot.adoption_plan(app, ROOT / "lad3" / "x")
check("unreadable old settings: refused, nothing moved", plan and plan.get("refused") and not (ROOT / "lad3").exists(), plan)
check("no earlier copy: no plan", dataroot.adoption_plan(ROOT / "nothing-here", ROOT / "lad3" / "x") is None)

# another drive: rename refused, so copy, check and remove
w = ROOT / "adopt4"
app = earlier_copy(w)
root = ROOT / "lad4" / "SCRAPSCRAP Levels"
before = snapshot(app)


def no_rename(a, b):
    raise OSError(18, "Invalid cross-device link")


notes = dataroot.adopt(dataroot.adoption_plan(app, root), rename=no_rename)
expect_moved("other drive", before, app, root.resolve())

# interrupted while copying the backup (a copy that stops half way), then the next start finishes the move
w = ROOT / "adopt5"
app = earlier_copy(w)
root = ROOT / "lad5" / "SCRAPSCRAP Levels"
before = snapshot(app)
plan = dataroot.adoption_plan(app, root)
real_copytree = shutil.copytree


def half_copy(src, dst, **kw):
    if Path(src).name.startswith("backup"):
        Path(dst).mkdir(parents=True)
        shutil.copy2(Path(src) / "level2", Path(dst) / "level2")
        raise KeyboardInterrupt("the app was closed")
    return real_copytree(src, dst, **kw)


shutil.copytree = half_copy
try:
    dataroot.adopt(plan, rename=lambda a, b: no_rename(a, b) if Path(a).name.startswith("backup") else os.rename(a, b))
    check("interrupted copy: stopped", False)
except KeyboardInterrupt:
    check("interrupted copy: stopped", True)
finally:
    shutil.copytree = real_copytree
check("interrupted copy: the backup is untouched at its old place", tree(app.parent / "backup-27323992") == before["backup"])
check("interrupted copy: no settings in the data folder yet, the journal is there",
      not (root / "config.json").exists() and (root / dataroot.JOURNAL).exists())
check("interrupted copy: a partial copy, never under the final name",
      (root / "backup-27323992.partial").exists() and not (root / "backup-27323992").exists())
again = dataroot.adoption_plan(app, root)
check("next start: the journal's move is resumed", again and again.get("resume") is True, again)
dataroot.adopt(again, rename=no_rename)
expect_moved("interrupted copy, resumed", before, app, root.resolve())

# interrupted after the copy was checked and named, before the old folder was removed
w = ROOT / "adopt6"
app = earlier_copy(w)
root = ROOT / "lad6" / "SCRAPSCRAP Levels"
before = snapshot(app)
plan = dataroot.adoption_plan(app, root)
real_rmtree = shutil.rmtree


def stop_rmtree(p, *a, **kw):
    if Path(p).name.startswith("backup") and not str(p).endswith(".partial"):
        raise KeyboardInterrupt("the app was closed")
    return real_rmtree(p, *a, **kw)


shutil.rmtree = stop_rmtree
try:
    dataroot.adopt(plan, rename=no_rename)
except KeyboardInterrupt:
    pass
finally:
    shutil.rmtree = real_rmtree
check("interrupted removal: both the checked copy and the old backup exist",
      tree(root / "backup-27323992") == before["backup"] and tree(app.parent / "backup-27323992") == before["backup"])
dataroot.adopt(dataroot.adoption_plan(app, root), rename=no_rename)
expect_moved("interrupted removal, resumed", before, app, root.resolve())

# the same, but the old folder changed meanwhile: it is left in place, with a note
w = ROOT / "adopt7"
app = earlier_copy(w)
root = ROOT / "lad7" / "SCRAPSCRAP Levels"
plan = dataroot.adoption_plan(app, root)
shutil.rmtree = lambda p, *a, **kw: (_ for _ in ()).throw(KeyboardInterrupt()) if Path(p).name == "levels" else real_rmtree(p, *a, **kw)
try:
    dataroot.adopt(plan, rename=no_rename)
except KeyboardInterrupt:
    pass
finally:
    shutil.rmtree = real_rmtree
(app.parent / "levels" / "new-level").mkdir()
(app.parent / "levels" / "new-level" / "level.json").write_text("{}")
notes = dataroot.adopt(dataroot.adoption_plan(app, root), rename=no_rename)
check("changed old folder: left in place, with a note", (app.parent / "levels" / "new-level" / "level.json").exists()
      and any("left in place" in n for n in notes), notes)

# ---------------------------------------------------------------- the single-copy guard

G = ROOT / "guard"
HOLD = (f"import sys, time; sys.path.insert(0, {str(EDITOR)!r}); import onecopy; g = onecopy.Guard({str(G)!r}); "
        "ok = g.acquire(); g.announce('http://127.0.0.1:8899/') if ok else None; print('held' if ok else 'no', flush=True); "
        "time.sleep(60)")
p = subprocess.Popen([sys.executable, "-I", "-c", HOLD], stdout=subprocess.PIPE, text=True, env=clean_env())
first = p.stdout.readline().strip()
check("first copy holds the lock", first == "held", first)
g2 = onecopy.Guard(G)
check("second copy: refused while the first runs", g2.acquire() is False)
info = g2.running()
check("second copy: learns where the first answers", info.get("pid") == p.pid and info.get("url") == "http://127.0.0.1:8899/", info)
p.kill()                                                 # a crash: no clean-up at all
p.wait()
p.stdout.close()
check("after a crash the lock file and the old note are still there", (G / onecopy.LOCK).exists() and (G / onecopy.INFO).exists())
check("after a crash: the next copy gets the lock (no stale lock)", g2.acquire() is True)
g2.announce("http://127.0.0.1:8900/")
check("it announces its own address", g2.running().get("pid") == os.getpid())
g2.release()
check("a clean end removes the note", not (G / onecopy.INFO).exists())
t = onecopy.second_start_text("SCRAPSCRAP Levels", G)
check("the second-start message says it is the editor's choice and names the folder",
      "already open" in t and str(G) in t and all(chr(c) not in t for c in (0x2013, 0x2014)), t)

# ---------------------------------------------------------------- the app's logs

sys.path.insert(0, str(REPO / "packaging" / "windows"))
import app as launcher  # noqa: E402
L = ROOT / "logs"
log = launcher.LogFile(L, limit=10_000, keep=3)
for i in range(2000):
    log.write(f"line {i} " + "x" * 40 + "\n")
log.flush()
files = sorted(p.name for p in L.iterdir())
check("logs: at most the current file and 3 older ones", files == ["app.1.log", "app.2.log", "app.3.log", "app.log"], files)
check("logs: each within the limit", all((L / f).stat().st_size <= 10_000 for f in files), {f: (L / f).stat().st_size for f in files})
check("logs: the newest lines are in app.log", "line 1999" in (L / "app.log").read_text())
check("logs: it looks like a text file to code that asks", log.encoding == "utf-8" and log.writable() and not log.isatty())
log.close()
# The limit counts the bytes written: with Windows line endings (two bytes each) and with characters of several bytes,
# on every system (LINE_END is what the log's line endings are written as; the system's own by default).
for label, end, text in (("Windows line endings", "\r\n", "x" * 40), ("Unix line endings", "\n", "x" * 40),
                         ("characters of several bytes, Windows line endings", "\r\n", "\u00e9\u20ac" * 20)):
    L2 = ROOT / f"logs-{len(end)}-{len(text.encode())}"
    was, launcher.LINE_END = launcher.LINE_END, end
    try:
        log = launcher.LogFile(L2, limit=10_000, keep=3)
        for i in range(2000):
            log.write(f"line {i} " + text + "\n")
        log.write("several\nlines in\none write\n")
        log.close()
    finally:
        launcher.LINE_END = was
    sizes = {f.name: f.stat().st_size for f in sorted(L2.iterdir())}
    raw = (L2 / "app.log").read_bytes()
    check(f"logs, {label}: each file within the limit, and nearly full before the next is started",
          sorted(sizes) == ["app.1.log", "app.2.log", "app.3.log", "app.log"] and all(v <= 10_000 for v in sizes.values())
          and all(sizes[f"app.{i}.log"] > 10_000 - 200 for i in (1, 2, 3)), sizes)
    check(f"logs, {label}: the file holds those line endings, and its newest lines",
          raw.endswith(b"several" + end.encode() + b"lines in" + end.encode() + b"one write" + end.encode())
          and (b"\r\n" in raw) == (end == "\r\n") and b"\r\r" not in raw, raw[-60:])
# a log from an earlier start is counted from its size on disk
L3 = ROOT / "logs-old"
L3.mkdir()
(L3 / "app.log").write_bytes(b"y" * 9_990)
log = launcher.LogFile(L3, limit=10_000, keep=3)
log.write("more than ten bytes\n")
log.close()
check("logs: a log left by an earlier start is counted from its size, and moved on when the next line would pass the limit",
      (L3 / "app.1.log").stat().st_size == 9_990 and (L3 / "app.log").read_text() == "more than ten bytes\n")

# ---------------------------------------------------------------- the macOS launcher (packaging/macos/mac_app.py)
# Its own parts, with stand-ins for pywebview's Cocoa delegate and for WebKit's objects (no window, any system).

sys.path.insert(0, str(REPO / "packaging" / "macos"))
import mac_app  # noqa: E402

FS = type("FS", (), dict(getfqdn=staticmethod(lambda name="": f"looked-up:{name}")))
fq = mac_app.local_names(FS)
check("mac: the host name of a loopback address is answered without a lookup",
      [fq("127.0.0.1"), fq("::1"), fq("LOCALHOST")] == ["localhost"] * 3 and FS.getfqdn is fq)
check("mac: any other name is looked up as before", fq("example.org") == "looked-up:example.org" and fq() == "looked-up:")

HOME_URL = "http://127.0.0.1:8765/"
passed, opened, verdicts = [], [], []


class Base:                                              # what pywebview's delegate does: allow
    def webView_decidePolicyForNavigationAction_decisionHandler_(self, webview, action, handler):
        passed.append(action.url)
        handler(1)


def action(url, nav_type=0, main=True, frame=True):
    u = type("U", (), dict(absoluteString=lambda s: url))()
    r = type("R", (), dict(URL=lambda s: u))()
    f = type("F", (), dict(isMainFrame=lambda s: main))() if frame else None
    return type("A", (), dict(url=url, request=lambda s: r, targetFrame=lambda s: f, navigationType=lambda s: nav_type))()


D = mac_app.guarded_delegate(Base, lambda: HOME_URL, opener=opened.append, objc_super=super)()
nav = lambda *a, **k: D.webView_decidePolicyForNavigationAction_decisionHandler_(None, action(*a, **k), verdicts.append)
new = lambda *a, **k: D.webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(None, None, action(*a, **k), None)
for u in (HOME_URL + "editor", "about:blank", "blob:" + HOME_URL + "1234"):
    nav(u)
check("mac: the editor's own page, the start page and its own export address go on to pywebview's delegate",
      verdicts == [1, 1, 1] and len(passed) == 3 and not opened, (verdicts, passed, opened))
del verdicts[:], passed[:]
nav("https://example.org/a")
check("mac: a clicked link to another site is cancelled in the window and opened in the browser",
      verdicts == [mac_app.CANCEL] and not passed and opened == ["https://example.org/a"], (verdicts, passed, opened))
del verdicts[:], opened[:]
nav("https://example.org/b", nav_type=-1)
nav("file:///etc/hosts")
nav("http://127.0.0.1:9999/")
check("mac: a navigation no click made and a file address are cancelled and not opened; a clicked link to another "
      "port of this computer is another site", verdicts == [mac_app.CANCEL] * 3 and not passed
      and opened == ["http://127.0.0.1:9999/"], (verdicts, passed, opened))
del verdicts[:], opened[:]
nav("https://example.org/frame", nav_type=-1, main=False)
check("mac: a frame inside the page is left to pywebview's delegate", verdicts == [1] and passed == ["https://example.org/frame"])
r1 = new("https://example.org/new", frame=False)
r2 = new("javascript:alert(1)", frame=False)
r3 = new("https://example.org/script", nav_type=-1, frame=False)
check("mac: a new-window request never opens a window; only a clicked http or https link reaches the browser",
      (r1, r2, r3) == (None, None, None) and opened == ["https://example.org/new"], opened)

# Tab and buttons: the window's WKPreferences.tabFocusesLinks is turned on, at pywebview's before_show
sets, hooked = [], []
prefs = type("P", (), dict(setTabFocusesLinks_=lambda s, v: sets.append(v)))()
conf = type("C", (), dict(preferences=lambda s: prefs))()
view = type("V", (), dict(configuration=lambda s: conf))()
check("mac: tab_to_buttons turns on the web view's tabFocusesLinks", mac_app.tab_to_buttons("w", lambda w: view) is True and sets == [True], sets)
check("mac: where the web view or the setting is missing it says so and nothing else happens",
      mac_app.tab_to_buttons("w", lambda w: object()) is False and sets == [True], sets)


class Ev:
    def __iadd__(self, f):
        hooked.append(f)
        return self


win = type("W", (), {})()
win.events = type("E", (), {})()
win.events.before_show = Ev()
mac_app.tab_to_buttons_cocoa(win)
check("mac: it is run at the window's before_show, by a function that takes nothing (pywebview then calls it on the "
      "thread that made the web view)", len(hooked) == 1 and callable(hooked[0])
      and len(inspect.signature(hooked[0]).parameters) == 0, hooked)

print(f"\n{'FAIL' if fails else 'PASS'}: {fails} failed")
sys.exit(1 if fails else 0)
