# SPDX-License-Identifier: GPL-3.0-or-later
"""The Start SCRAPSCRAP button's server side (editor/gamestart.py, POST /api/game/start): the one fixed Steam address,
the command per system, that nothing a request sends can reach the opener, and what is answered when the game runs,
an install runs, Steam is not found or the start fails. Nothing is ever opened or started here: the opener is a
stand-in that records what it was given, and SCRAPEDIT_NO_GAME_START is set for the whole run as a second lock.

Run: python -I editor/tests/test_gamestart.py
"""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

ROOT = needs.temp_root("scrapedit-gamestart-test-")
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"), levels_dir=str(ROOT / "levels"),
                               install_log=str(ROOT / "install_log.json"), base_cache_dir=str(ROOT / "base"),
                               tools_dir=str(ROOT / "tools"), game_process_names=["nogame-gamestart"])), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(ROOT / "pairing")
os.environ["SCRAPEDIT_NO_GAME_START"] = "1"               # the real opener can never run in this process
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gamestart  # noqa: E402
import installer  # noqa: E402
import server     # noqa: E402
import localclient  # noqa: E402
needs.ignore_real_game()

URL = "steam://rungameid/5279840"
fails = 0


def chk(msg, ok, extra=None):
    global fails
    print(("PASS " if ok else "FAIL ") + msg + (f"  ({extra})" if extra is not None and not ok else ""))
    fails += 0 if ok else 1


def which(found):
    return lambda name: found.get(name)


print("the address")
chk("the app id is SCRAPSCRAP's (the Steam manifest is appmanifest_5279840.acf)", gamestart.STEAM_APP_ID == "5279840")
chk("the address is steam://rungameid/5279840", gamestart.STEAM_URL == URL)
chk("the player page's store link names the same app",
    f"/app/{gamestart.STEAM_APP_ID}/" in (Path(server.__file__).parent / "static" / "js" / "play" / "main.js").read_text(encoding="utf-8"))

print("the command per system")
chk("Windows: os.startfile with the address", gamestart.command("win32", windows_handler=lambda: True) == ("startfile", URL))
chk("Windows, handler cannot be told: still os.startfile", gamestart.command("win32", windows_handler=lambda: None) == ("startfile", URL))
k, why = gamestart.command("win32", windows_handler=lambda: False)
chk("Windows without a steam: handler: Steam not found, nothing to run", k is None and "steam:" in why, (k, why))
chk("macOS: /usr/bin/open with the address", gamestart.command("darwin") == ("run", ["/usr/bin/open", URL]))
both = which({"xdg-open": "/usr/bin/xdg-open", "steam": "/usr/bin/steam", "xdg-mime": "/usr/bin/xdg-mime"})
chk("Linux with a registered handler: xdg-open with the address",
    gamestart.command("linux", which=both, linux_handler=lambda: True) == ("run", ["/usr/bin/xdg-open", URL]))
chk("Linux without a handler but with the steam program: steam with the address, left running",
    gamestart.command("linux", which=both, linux_handler=lambda: False) == ("spawn", ["/usr/bin/steam", URL]))
chk("Linux without a handler and without steam: Steam not found (xdg-open is not given the address)",
    gamestart.command("linux", which=which({"xdg-open": "/usr/bin/xdg-open"}), linux_handler=lambda: False)[0] is None)
chk("Linux where the handler cannot be told: xdg-open decides",
    gamestart.command("linux", which=which({"xdg-open": "/usr/bin/xdg-open"}), linux_handler=lambda: None) == ("run", ["/usr/bin/xdg-open", URL]))
chk("Linux with nothing at all: Steam not found", gamestart.command("linux", which=which({}), linux_handler=lambda: None)[0] is None)
asked = []
r = gamestart._linux_handler(which({"xdg-mime": "/usr/bin/xdg-mime"}),
                             lambda argv, **kw: asked.append(argv) or subprocess.CompletedProcess(argv, 0, "steam.desktop\n", ""))
chk("Linux: the handler is asked of xdg-mime for x-scheme-handler/steam",
    r is True and asked == [["/usr/bin/xdg-mime", "query", "default", "x-scheme-handler/steam"]], asked)
chk("Linux: an empty answer means no handler",
    gamestart._linux_handler(which({"xdg-mime": "/x"}), lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "\n", "")) is False)
chk("Linux: no xdg-mime means it cannot be told", gamestart._linux_handler(which({})) is None)
for system in ("win32", "darwin", "linux"):
    kind, what = gamestart.command(system, which=both, windows_handler=lambda: True, linux_handler=lambda: True)
    args = [what] if isinstance(what, str) else what[1:]
    chk(f"{system}: the only argument is the fixed address", args == [URL], what)

print("start()")
got = []


def opener(kind, what):
    got.append((kind, what))
    return None


ON = {}                                                  # an environment without the off switch
plan = lambda: ("run", ["/usr/bin/open", URL])           # noqa: E731
chk("asked: the opener gets the plan and the answer is asked",
    gamestart.start(opener=opener, env=ON, plan=plan) == dict(state="asked", detail="") and got == [("run", ["/usr/bin/open", URL])], got)
got.clear()
chk("the game runs: running, and the opener is not called",
    gamestart.start(running=lambda: True, opener=opener, env=ON, plan=plan)["state"] == "running" and not got)
chk("an install or restore runs: busy, and the opener is not called",
    gamestart.start(busy=lambda: True, opener=opener, env=ON, plan=plan)["state"] == "busy" and not got)
chk("switched off: off, and the opener is not called",
    gamestart.start(opener=opener, env={"SCRAPEDIT_NO_GAME_START": "1"}, plan=plan)["state"] == "off" and not got)
r = gamestart.start(opener=opener, env=ON, plan=lambda: (None, "no handler"))
chk("Steam not found: no_steam with why, and the opener is not called", r == dict(state="no_steam", detail="no handler") and not got, r)
r = gamestart.start(opener=lambda k, w: "open ended with status 1", env=ON, plan=plan)
chk("the opener says it failed: failed with why", r == dict(state="failed", detail="open ended with status 1"), r)


def boom(kind, what):
    raise OSError("no application is associated")


r = gamestart.start(opener=boom, env=ON, plan=plan)
chk("the opener raises (os.startfile without a handler): failed, not an error", r["state"] == "failed" and "OSError" in r["detail"], r)


def cannot_tell():
    raise RuntimeError("psutil")


chk("the running check fails: the start still goes ahead", gamestart.start(running=cannot_tell, opener=opener, env=ON, plan=plan)["state"] == "asked")
got.clear()

print("the opener's own handling of a command (a stand-in process, never the address)")
py = sys.executable
chk("a command that ends with 0 was taken", gamestart._open("run", [py, "-I", "-c", "pass"]) is None)
chk("a command that ends with another status failed", "status 3" in (gamestart._open("run", [py, "-I", "-c", "raise SystemExit(3)"]) or ""))
chk("a spawned command is not waited for", gamestart._open("spawn", [py, "-I", "-c", "pass"]) is None)

print("the route")
client = localclient.client(server.app)
seen = []
real_start = gamestart.start


def recorded(**kw):                                       # the route's own call, with a stand-in opener and plan
    seen.append(sorted(kw))
    return real_start(opener=opener, env=ON, plan=lambda: gamestart.command("linux", which=both, linux_handler=lambda: True), **kw)


gamestart.start = recorded
try:
    r = client.post("/api/game/start", json={})
    chk("POST {} from the page: asked", r.status_code == 200 and r.get_json()["state"] == "asked" and r.get_json()["ok"] is True, r.get_data(as_text=True))
    chk("  the opener got xdg-open with the fixed address", got == [("run", ["/usr/bin/xdg-open", URL])], got)
    chk("  the route passes only its own checks to start(), nothing from the request", seen == [["busy", "running"]], seen)
    got.clear()
    chk("POST with no body at all: asked", client.post("/api/game/start").get_json()["state"] == "asked" and len(got) == 1)
    got.clear()
    evil = "https://evil-marker.example/x"
    for name, kw in (("a url", dict(json={"url": evil})), ("an app id", dict(json={"app_id": "1"})), ("an address", dict(json={"address": "steam://run/1"})),
                     ("a command", dict(json={"command": ["rm", "-rf", "/"]})), ("a list", dict(json=[evil])), ("a string", dict(json=evil)),
                     ("a query", dict(json={}, query_string={"url": evil})), ("a body that is not JSON", dict(data=evil, content_type="application/json"))):
        r = client.post("/api/game/start", **kw)
        chk(f"POST with {name}: refused with 400 and the opener is not called", r.status_code == 400 and not got, (r.status_code, got))
        got.clear()
    r = client.post("/api/game/start", data="url=" + evil, content_type="application/x-www-form-urlencoded")
    chk("POST as a form: refused by the local guard (415)", r.status_code == 415 and not got, r.status_code)
    r = client.post("/api/game/start", json={}, headers={"Origin": "https://evil-marker.example"})
    chk("POST from another site: refused by the local guard (403)", r.status_code == 403 and not got, r.status_code)
    chk("GET is not a way to start the game", client.get("/api/game/start").status_code == 405 and not got)

    installer.game_running = lambda: True
    r = client.post("/api/game/start", json={})
    chk("the game runs: running, ok false, the opener is not called", r.get_json()["state"] == "running" and r.get_json()["ok"] is False and not got, r.get_json())
    installer.game_running = lambda: False
    saved = installer.job
    installer.job = lambda: dict(state="running", kind="install")
    r = client.post("/api/game/start", json={})
    chk("an install runs: busy, the opener is not called", r.get_json()["state"] == "busy" and not got, r.get_json())
    installer.job = saved
finally:
    gamestart.start = real_start

r = client.post("/api/game/start", json={})
chk("with SCRAPEDIT_NO_GAME_START the real route answers off and starts nothing", r.status_code == 200 and r.get_json()["state"] == "off", r.get_json())

print("the page never opens the address itself")
static = Path(server.__file__).parent / "static"
hits = [str(f.relative_to(static)) for f in static.rglob("*") if f.suffix in (".js", ".html") and "steam://" in f.read_text(encoding="utf-8", errors="replace")]
chk("no steam:// address in any page or script", not hits, hits)
js = (static / "js" / "startgame.js").read_text(encoding="utf-8")
chk("the shared block asks the server (api.startGame) and has no address of its own", "api.startGame()" in js and "rungameid" not in js)
chk("the request the page sends carries nothing", 'startGame() { return this.json("/api/game/start", post({})); }' in (static / "js" / "api.js").read_text(encoding="utf-8"))
for f in ("setup.html", "js/play/main.js", "js/main.js"):
    chk(f"{f} uses the shared block", "nextSteps(" in (static / f).read_text(encoding="utf-8"))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
