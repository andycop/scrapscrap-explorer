# SPDX-License-Identifier: GPL-3.0-or-later
"""When the editor contacts the level site by itself at start, and what its texts say about it.

- Real starts of the editor's server (temporary settings and pairing folder, a port chosen here, never 8765) against a
  stand-in site on this computer, under the network guard:
  a set-up editor asks the site once (GET info, with the first-check headers and nothing else of its own), answers
  its own page meanwhile, and asks nothing more however long it runs; a stored "off" makes no call; a site that does
  not answer neither delays the start nor stops the editor; an editor that still needs its first start asks nothing.
- The order on a first start: the server asks only when the first-start work has ended well, never before.
- Nothing periodic: sitelink.py sets no timer and has no loop, and the pages that show the site's state set none.
- The shipped texts no longer make the old promises ("sends nothing over the internet", "only when a button ..."),
  and the first-start page says when the site is contacted before its set-up button.

Never the live site: every address here is 127.0.0.1, and the guard fails the run on anything else.

Run: python -I editor/tests/test_start_check.py
"""
import ast
import json
import os
import re
import socket
import subprocess
import threading
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
import fakesite  # noqa: E402
from fakesite import FakeSite  # noqa: E402

fakesite.guard_network()
EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-start-check-test-")
FS = FakeSite()
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        p = s.getsockname()[1]
    assert not 8765 <= p <= 8769
    return p


def site_calls():
    return [r for r in FS.history if r.path.startswith(fakesite.PREFIX)]


def run_editor(name, site_url, set_up=True, state=None, linger=4.0):
    """One real start of the editor's server in its own process, under the network guard. set_up: base data is there
    (no first start). state: the content of site-check.json before the start, or None for no file. Returns what the
    process reported, how long its own page took to answer, and the stand-in site's calls during the run."""
    import paths
    root = ROOT / name
    pairing = root / "pairing"
    root.mkdir(parents=True)
    port = free_port()
    if set_up:                                           # the editor's base data: all the first start looks for
        (root / "base").mkdir()
        (root / "base" / "meta.json").write_text(json.dumps({"format": paths.BASE_FORMAT}), encoding="utf-8")
    if state is not None:
        pairing.mkdir()
        (pairing / "site-check.json").write_text(json.dumps(state), encoding="utf-8")
    cfg = root / "config.json"
    cfg.write_text(json.dumps(dict(game_data_dir=str(root / "no-game"), pristine_dir=str(root / "backup"),
                                   levels_dir=str(root / "levels"), build_dirs_extra=[],
                                   install_log=str(root / "log.json"), base_cache_dir=str(root / "base"),
                                   tools_dir=str(REPO / "tools"), port=port, site_url=site_url)), encoding="utf-8")
    report, stop = root / "report.json", root / "stop"
    code = f"""
import json, os, sys, threading, time
sys.path.insert(0, {str(EDITOR / "tests")!r}); sys.path.insert(0, {str(EDITOR)!r})
import fakesite
fakesite.guard_network()
sys.argv = ["server.py", "--no-browser", "--port", "{port}"]
import server
threading.Thread(target=server.main, daemon=True).start()
t0 = time.time()
while not os.path.exists({str(stop)!r}) and time.time() - t0 < 90:
    time.sleep(0.1)
open({str(report)!r}, "w").write(json.dumps(dict(
    blocked=fakesite.BLOCKED, site_loaded="siteclient" in sys.modules,
    timers=[t.name for t in threading.enumerate() if isinstance(t, threading.Timer)],
    checking=[t.name for t in threading.enumerate() if t.name == "site-start-check"])))
os._exit(0)
"""
    env = dict(os.environ, SCRAPEDIT_CONFIG=str(cfg), SCRAPEDIT_PAIRING_DIR=str(pairing))
    env.pop("SCRAPEDIT_NO_START_CHECK", None)            # needs.py sets it for every test; this one tests the check
    before = len(site_calls())
    t0 = time.time()
    proc = subprocess.Popen([sys.executable, "-I", "-c", code], env=env, cwd=str(root), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    answered = None
    while time.time() - t0 < 40 and answered is None:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/setup", timeout=5) as r:
                answered = (r.status, json.loads(r.read()))
        except OSError:
            time.sleep(0.2)
    took = time.time() - t0
    time.sleep(linger)                                   # the check at start runs beside the server; nothing follows it
    during = site_calls()[before:]
    stop.write_text("")
    try:
        out, _ = proc.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
    rep = json.loads(report.read_text()) if report.exists() else None
    f = pairing / "site-check.json"
    stored = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    return dict(rep=rep, answered=answered, took=took, calls=during, stored=stored, out=out[-600:], pairing=pairing)


sys.path.insert(0, str(EDITOR))

print("a set-up editor, nothing stored: one check at start")
r = run_editor("fresh", FS.origin, linger=6.0)
usual = r["took"]                                        # how long a start takes on this machine when the site answers
check("the editor started and answered its own page", r["answered"] and r["answered"][0] == 200
      and r["answered"][1]["needed"] is False, (r["answered"], r["out"]))
check("it asked the site once, GET info, and nothing else", len(r["calls"]) == 1 and r["calls"][0].method == "GET"
      and r["calls"][0].path == fakesite.PREFIX + "info", [(c.method, c.path) for c in r["calls"]])
if r["calls"]:
    h = r["calls"][0].headers
    own = sorted(k for k in h if k.startswith("scrapworld-"))
    check("  with the editor's version, the contract and the first-check headers, and no other header of its own",
          own == ["scrapworld-contract", "scrapworld-editor", "scrapworld-first", "scrapworld-kind", "scrapworld-system"]
          and h["scrapworld-first"] == "day, week, month" and h["scrapworld-kind"] == "source"
          and h.get("user-agent") == "scrapedit" and "authorization" not in h and "cookie" not in h, dict(h))
    check("  the question names only the system", re.fullmatch(r"/scrapworld-api/v1/info\?platform=(linux|windows|macos)",
                                                             r["calls"][0].target) is not None and not r["calls"][0].body,
          r["calls"][0].target)
check("no later call in the same run, no timer left and no check still running",
      r["rep"] is not None and r["rep"]["timers"] == [] and r["rep"]["checking"] == [], r["rep"])
check("nothing was looked up or reached off this computer", r["rep"] is not None and r["rep"]["blocked"] == [], r["rep"])
check("the answer is stored as a start check, and the setting is not written (it was never chosen)",
      r["stored"] is not None and r["stored"]["last_check"]["auto"] is True
      and r["stored"]["last_check"]["result"] == "ok" and "check_for_updates" not in r["stored"], r["stored"])

print("stored off: respected")
r = run_editor("off", FS.origin, state={"format": 1, "check_for_updates": False, "last_check": None, "version": None})
check("the editor started", r["answered"] and r["answered"][0] == 200, (r["answered"], r["out"]))
check("no call to the site, and the site client was not loaded", r["calls"] == [] and r["rep"] is not None
      and r["rep"]["site_loaded"] is False, ([(c.method, c.path) for c in r["calls"]], r["rep"]))
check("the stored choice is untouched", r["stored"] == {"format": 1, "check_for_updates": False, "last_check": None,
                                                         "version": None}, r["stored"])

print("stored on: one check")
r = run_editor("on", FS.origin, state={"format": 1, "check_for_updates": True, "last_check": None, "version": None})
check("one call to the site", len(r["calls"]) == 1, [(c.method, c.path) for c in r["calls"]])
check("the choice stays in the file", r["stored"] is not None and r["stored"].get("check_for_updates") is True, r["stored"])

print("offline: the site does not answer")
dead = free_port()                                       # nothing listens there: the connection is refused
r = run_editor("offline", f"http://127.0.0.1:{dead}")
check("the editor started and answered its own page as soon as with a site that answers", r["answered"]
      and r["answered"][0] == 200 and r["took"] < usual + 8, (r["took"], usual, r["answered"], r["out"]))
check("the failed check is only noted", r["stored"] is not None and r["stored"]["last_check"]["auto"] is True
      and r["stored"]["last_check"]["result"] == "not_answering" and r["stored"]["version"] is None, r["stored"])
check("nothing was reached off this computer", r["rep"] is not None and r["rep"]["blocked"] == [], r["rep"])
check("no traceback in the editor's output", "Traceback" not in r["out"], r["out"])

print("an editor that still needs its first start")
r = run_editor("first", FS.origin, set_up=False)
check("the first-start page is up (the set-up has not been done)", r["answered"] and r["answered"][0] == 200
      and r["answered"][1]["needed"] is True, (r["answered"], r["out"]))
check("no call to the site, and the site client was not loaded", r["calls"] == [] and r["rep"] is not None
      and r["rep"]["site_loaded"] is False, ([(c.method, c.path) for c in r["calls"]], r["rep"]))
check("no pairing folder was made", not r["pairing"].exists())

# ---- the order on a first start, in this process (no server started; the site client is never reached)
print("the order on a first start")
os.environ["SCRAPEDIT_CONFIG"] = str(ROOT / "first" / "config.json")
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(ROOT / "order-pairing")
import firstrun  # noqa: E402
import server  # noqa: E402
import sitelink  # noqa: E402

asked = []
real_at_start, real_run, real_ready = sitelink.at_start, firstrun.run, server.say_ready
sitelink.at_start = lambda: asked.append("check")
server.say_ready = lambda: asked.append("ready")
server.physics_check = lambda *a, **k: {}
try:
    firstrun.run = lambda *a, **k: {"state": "ok"}
    server._first_start()
    check("a test that drives the routes without launching the editor asks no site", asked == ["ready"], asked)
    del asked[:]
    server.LAUNCHED = True
    firstrun.run = lambda *a, **k: {"state": "problem", "title": "t", "message": "m"}
    began = server.launch_first_start("http://x/")       # waits for the page's button, or runs beside the server
    if isinstance(began, threading.Thread):
        began.join(30)
    check("at launch, while the first start is needed: nothing is asked", began is not None and asked == [], asked)
    firstrun.STATE.update(state="idle")
    server._first_start()
    check("a first start that stopped with a problem: nothing is asked", asked == [], asked)
    firstrun.run = lambda *a, **k: (asked.append("set-up"), {"state": "ok"})[1]
    server._first_start()
    check("a first start that ended well: the site is asked then, after the set-up", asked == ["set-up", "ready", "check"],
          asked)
finally:
    sitelink.at_start, firstrun.run, server.say_ready, server.LAUNCHED = real_at_start, real_run, real_ready, False
src = (EDITOR / "server.py").read_text(encoding="utf-8")
main_src = src[src.index("\ndef main():"):]
check("main() asks at launch only when no first start is needed",
      "    if not launch_first_start(url):\n        say_ready()\n        start_check()" in main_src
      and main_src.count("start_check()") == 1 and "at_start" not in main_src, main_src[:200])
check("the server asks through start_check() only, at launch and at the end of a first start",
      src.count("sitelink.at_start()") == 1 and len(re.findall(r"^\s+start_check\(\)", src, re.M)) == 2)

# ---- nothing periodic
print("nothing periodic")
tree = ast.parse((EDITOR / "sitelink.py").read_text(encoding="utf-8"))
names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
check("sitelink.py sets no timer, sleeps nowhere and has no loop that waits",
      not names & {"Timer", "sleep", "sched", "wait", "Event"} and not any(isinstance(n, ast.While) for n in ast.walk(tree)),
      sorted(names & {"Timer", "sleep", "sched", "wait", "Event"}))
threads = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "Thread"]
check("  its one thread is the check at start", len(threads) == 1)
os.environ.pop("SCRAPEDIT_NO_START_CHECK", None)
sitelink.forget()
ran = []
real_check = sitelink.check
sitelink.check = lambda **k: ran.append(k)
try:
    got = [sitelink.at_start() for _ in range(5)]
    for t in got:
        if t:
            t.join(10)
finally:
    sitelink.check = real_check
check("  at_start() asked for five times in one run checks once", ran == [{"force": True, "auto": True}]
      and [t is not None for t in got] == [True, False, False, False, False], (ran, got))
js = EDITOR / "static" / "js"
for f in ("site.js", "siteopen.js", "versionline.js"):
    t = (js / f).read_text(encoding="utf-8")
    check(f"{f} sets no repeating timer", "setInterval" not in t)
play = (js / "play" / "main.js").read_text(encoding="utf-8")
vl = (js / "versionline.js").read_text(encoding="utf-8")
tries = re.search(r"const TRIES = \[([0-9, ]+)\];", vl)
check("the version line asks the editor's server again only a few times while the check at start runs (at most 8 "
      "single timeouts, about a minute in all), from one place", tries is not None
      and len(tries.group(1).split(",")) <= 8 and sum(int(x) for x in tries.group(1).split(",")) <= 90000
      and vl.count("setTimeout(") == 1 and "TRIES.length" in vl, tries and tries.group(1))
check("the player page sets no repeating timer and asks the site's list only from loadSite",
      "setInterval" not in play and play.count("api.playSiteLevels(") == 1)
calls_check = [f.name for f in js.rglob("*.js") if "siteCheck(" in f.read_text(encoding="utf-8") and f.name != "api.js"]
check("only the Site window's Check now asks for the version check from a page", calls_check == ["site.js"], calls_check)

# ---- the texts
print("the texts")
OLD = ("sends nothing over the internet", "only when a button", "only when you press a button",
       "contacts the level site only when", "contacts the site only when", "at most once a day",
       "never sends anything without the player pressing a button", "makes no network calls",
       "version check you can switch on", "off by default")
texts = [REPO / "README.md", REPO / "SECURITY.md", REPO / "CONTRIBUTING.md", REPO / "docs" / "manual.md",
         REPO / "docs" / "testing.md", REPO / "docs" / "website-plan.md", REPO / "packaging" / "windows" / "README.md"]
texts += sorted(p for p in (EDITOR / "static").rglob("*") if p.suffix in (".html", ".js", ".css"))
texts += sorted((REPO / "packaging").rglob("*.py"))
check("the texts to read are there", len(texts) > 40 and all(p.is_file() for p in texts), len(texts))
for p in texts:
    flat = " ".join(p.read_text(encoding="utf-8").split()).lower()
    hit = [o for o in OLD if o in flat]
    if hit:
        check(f"{p.relative_to(REPO).as_posix()} does not make an old promise", False, hit)
check("none of the shipped texts makes an old promise about contacting the site", not failures or
      not any("old promise" in f for f in failures))
setup = " ".join((EDITOR / "static" / "setup.html").read_text(encoding="utf-8").split())
b0, b1 = setup.index('<div id="before"'), setup.index('<div id="running"')
before = setup[b0:b1]
sub = before[before.index('id="bsite"'):]
sub = sub[:sub.index("</ul>")]
check("the first-start page says, before its set-up button, in short bullets when the editor contacts the site and what it says",
      "<b>The editor talks to the level site</b>" in sub and "each time it starts, to ask if there is a newer editor" in sub
      and "when you look at levels from the site, or use a site feature" in sub
      and "It says which editor version it is and what kind of computer it runs on." in sub
      and "It never says who you are." in sub and "turn the check at start off later, in the Site menu" in sub
      and before.index('id="bsite"') < before.index("It never says who you are.") < before.index('id="begin"'), before[:300])
check("  and the bullets do not pass for the whole of what is sent: they point to More detail",
      "More detail, below, says exactly what is sent." in sub and "only its version" not in sub.lower())
m0 = setup.index('<details id="more">')
more = setup[m0:setup.index("</details>", m0)]
check("the first-start page's More detail holds the full statement: when, what is sent, why, what is not, the switch",
      all(t in more for t in (
          "once when this set-up is done, and once each time it starts after that",
          "when the player page lists the site's levels, and when you use a site feature",
          "it sends its version, the kind of system it runs on (Windows, macOS or Linux), whether it is the packaged app, "
          "and whether this is its first check of the day, the week and the month",
          "which editor versions are still in use: how far back it must keep working with older editors, and when the "
          "format of shared levels can change without breaking the editors people have",
          "It sends nothing that identifies your computer or you.", "Your levels are sent only when you share them.",
          "switch the question at start off in the editor, in the Site menu's window for the level site")), more[:400])
check("  it is in the page from the start, closed, and shown with the Before we start screen",
      '<details id="more"> <summary>More detail</summary> <div id="msite" class="hidden">' in setup
      and '$("msite").classList.toggle("hidden", id !== "before");' in setup)
site_js = " ".join((js / "site.js").read_text(encoding="utf-8").split())
check("the Site window names the setting and the other times the site is contacted",
      "Check for a new editor version each time the editor starts" in site_js
      and "when the player page lists the site's levels" in site_js)
manual = " ".join((REPO / "docs" / "manual.md").read_text(encoding="utf-8").split())
check("the manual lists the three times, the setting and what is sent",
      all(t in manual for t in ("**Once at each start**", "**When the player page lists the site's levels.**",
                                "**When you use a site feature**", "A running editor does not ask again by the clock",
                                "**Check for a new editor version each time the editor starts** is ticked unless you untick it",
                                "It sends nothing that identifies your computer or you", "SCRAPEDIT_NO_START_CHECK")))

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
