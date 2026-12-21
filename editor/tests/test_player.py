# SPDX-License-Identifier: GPL-3.0-or-later
"""The player page's routes (/play, /api/play/...) and the editor's disk rule for builds of levels fetched for playing
(editor/playstore.py, server.play_start): what is removed, and what never is. Stand-in folders in a temporary
directory: a stand-in game folder with small made-up files, a backup of them, levels with small made-up builds, stub
base data. Never touches the real game, its files or the real levels folder.

Run: python -I editor/tests/test_player.py
"""
import hashlib
import json
import os
import shutil
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

ROOT = needs.temp_root("scrapedit-player-test-")
GAME, BACKUP, BASE, LEVELS = ROOT / "game" / "scrapscrap_Data", ROOT / "backup", ROOT / "base", ROOT / "levels"
FILES = ("level2", "sharedassets2.assets")


def blob(seed, size=4096):
    out, n = bytearray(), 0
    while len(out) < size:
        out += hashlib.sha256(f"{seed}-{n}".encode()).digest()
        n += 1
    return bytes(out[:size])


def write_set(folder, seed):
    folder.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        (folder / f).write_bytes(blob(f"{seed}-{f}"))
    return {f: hashlib.sha256((folder / f).read_bytes()).hexdigest() for f in FILES}


ORIG = write_set(GAME, "original")
write_set(BACKUP, "original")
(BACKUP / "SHA256SUMS").write_text("".join(f"{ORIG[f]}  {f}\n" for f in FILES))
CFG = ROOT / "editor" / "config.json"
CFG.parent.mkdir()
CFG.write_text(json.dumps(dict(game_data_dir=str(GAME), pristine_dir=str(BACKUP), levels_dir=str(LEVELS), original_sha256=ORIG,
                               base_cache_dir=str(BASE), install_log=str(ROOT / "install_log.json"), build_dirs_extra=[],
                               tools_dir=str(Path(__file__).resolve().parents[2] / "tools"), game_process_names=["nogame-player"])))
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(ROOT / "pairing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths      # noqa: E402
import firstrun   # noqa: E402
import installer  # noqa: E402
import playstore  # noqa: E402
import server     # noqa: E402
import localclient  # noqa: E402
needs.ignore_real_game()

paths.base_dir().mkdir(parents=True, exist_ok=True)       # set up, as far as the routes ask (stub base data)
(paths.base_dir() / "meta.json").write_text(json.dumps({"format": paths.BASE_FORMAT}))
firstrun.STATE.update(state="ok")
server.example_entries = lambda: []                       # no shipped examples unless a check gives some
client = localclient.client(server.app)
fails = 0


def chk(msg, ok, extra=None):
    global fails
    print(("PASS " if ok else "FAIL ") + msg + (f"  ({extra})" if extra is not None and not ok else ""))
    fails += 0 if ok else 1


def make_level(name, fetched=True, build=True, played=None, pour=7.0):
    """A level folder with a small made-up build (installable and up to date), optionally marked fetched."""
    d = LEVELS / name
    d.mkdir(parents=True)
    (d / "level.json").write_text(json.dumps({"format": 1, "name": name, "modified": "2026-12-01T10:00:00", "settings": {"notes": f"notes of {name}"}}))
    (d / "sculpt.f32").write_bytes(b"\0" * 16)
    import numpy as np
    np.full(4, pour / 4, "<f4").tofile(d / "pour.f32")
    if build:
        write_set(d / "build", f"build-{name}")
        (d / "build" / "stats.json").write_text(json.dumps({"timings": {"total": 95.0}}))
        (d / "build" / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\nstand-in")
        (d / "build_input").mkdir()
        (d / "build_input" / "built_from.json").write_text(json.dumps(dict(source=server.source_fingerprint(d), built=True, fails=[],
                                                                          warnings=[], time="2026-12-02T11:00:00")))
    if fetched:
        playstore.mark_fetched(d, server.source_fingerprint(d), {"example": f"{name}.scrapworld"}, "a maker")
        if played:
            m = json.loads((d / playstore.MARK).read_text())
            m["played"] = played
            (d / playstore.MARK).write_text(json.dumps(m))
    return d


def has_build(name):
    return (LEVELS / name / "build").is_dir()


# 1. the record: what counts as fetched
for i in range(1, 6):
    make_level(f"f{i}", played=f"2026-12-0{i}T12:00:00")
make_level("mine", fetched=False)                                   # made in the editor: no record
make_level("edited", played="2026-12-09T12:00:00")                  # fetched, then saved in the editor
r = client.put("/api/levels/edited", json={"format": 1, "settings": {"notes": "changed"}})
chk("edited: a save in the editor works", r.status_code == 200, r.get_json())
make_level("regrid", played="2026-12-09T12:00:00")                  # fetched, then its scrap grid changed (and saved)
import numpy as np  # noqa: E402
r = client.put("/api/levels/regrid/grid/pour", data=np.zeros((server.N, server.N), "<f4").tobytes(),
               headers={"Content-Type": "application/octet-stream"})
chk("regrid: the grid save works", r.status_code == 200, r.get_json())
make_level("copied", fetched=False)                                 # a folder copied by hand with another level's record
shutil.copyfile(LEVELS / "f1" / playstore.MARK, LEVELS / "copied" / playstore.MARK)
fp = server.source_fingerprint
chk("fetched: a level marked at import and unchanged counts as fetched", playstore.fetched(LEVELS / "f1", fp))
chk("fetched: a level with no record is the user's own", not playstore.fetched(LEVELS / "mine", fp))
chk("fetched: a fetched level saved in the editor is the user's own from then on", not playstore.fetched(LEVELS / "edited", fp))
chk("fetched: a fetched level whose scrap grid changed is the user's own", not playstore.fetched(LEVELS / "regrid", fp))
chk("fetched: a record of another folder (a copy) does not count", not playstore.fetched(LEVELS / "copied", fp))
(LEVELS / "f5" / "player.json.bad").write_text("x")
chk("fetched: an unreadable record counts as the user's own",
    playstore.read_mark(LEVELS / "nowhere") is None and not playstore.fetched(LEVELS / "nowhere", fp))

# 2. the plan, on its own
p = playstore.plan(LEVELS, "f1", None, fp)
chk("plan: keeps the 3 most recently played fetched levels, the one played now first",
    p["kept"] == ["f1", "f5", "f4"], p)
chk("plan: removes the builds of the other fetched levels only", sorted(p["remove"]) == ["f2", "f3"], p)
p = playstore.plan(LEVELS, "f1", "f2", fp)
chk("plan: never the level in the game", sorted(p["remove"]) == ["f3"], p)
p = playstore.plan(LEVELS, "f2", None, fp, keep=1)
chk("plan: never the level played now, even with keep 1", "f2" not in p["remove"] and p["kept"] == ["f2"], p)
chk("plan: never a level that is not fetched (made, edited, copied)",
    not {"mine", "edited", "regrid", "copied"} & set(playstore.plan(LEVELS, "f1", None, fp, keep=0)["remove"]))

# 3. the route: POST /api/play/start
before = {n: has_build(n) for n in ("mine", "edited", "regrid", "copied")}
(LEVELS / "f4" / f"{playstore.GONE}-1").mkdir()                     # a leftover of an earlier removal
r = client.post("/api/play/start", json={"level": "f1", "build": False})
j = r.get_json()
chk("start without a build: stamps played, removes nothing", r.status_code == 200 and j["played"] and j["removed"] == []
    and all(has_build(f"f{i}") for i in range(1, 6)), j)
r = client.post("/api/play/start", json={"level": "f1", "build": True})
j = r.get_json()
chk("start with a build: removes the builds beyond the 3 most recently played", r.status_code == 200
    and sorted(j["removed"]) == ["f2", "f3"] and j["kept"] == ["f1", "f5", "f4"] and j["skipped"] is None, j)
chk("  their build folders are gone", not has_build("f2") and not has_build("f3"))
chk("  the levels themselves stay (level.json, grids, record, build record)",
    all((LEVELS / n / f).exists() for n in ("f2", "f3") for f in ("level.json", "pour.f32", "sculpt.f32", "player.json", "build_input/built_from.json")))
chk("  the record keeps how long the build took", json.loads((LEVELS / "f2" / "player.json").read_text()).get("last_build_seconds") == 95.0
    and playstore.build_seconds(LEVELS / "f2") == 95.0)
chk("  the kept builds and every build that is not fetched stay",
    all(has_build(n) for n in ("f1", "f4", "f5")) and {n: has_build(n) for n in before} == before)
chk("  nothing is left of the removed builds, and the earlier leftover is gone too",
    not list(LEVELS.glob(f"*/{playstore.GONE}-*")))
info = server.build_info("f2")
chk("  the editor sees no build for a removed one (not installable)", not info["exists"] and not info["installable"], info)
j = client.get("/api/play/levels").get_json()
st = {x["name"]: x["status"] for x in j["levels"]}
chk("  the list shows it NOT BUILT YET and the kept ones READY TO PLAY",
    st["f2"] == "not_built" and st["f3"] == "not_built" and st["f1"] == "ready" and st["mine"] == "ready", st)

# 4. never while something runs, and never when the game's state is unknown
make_level("f6", played="2026-12-06T12:00:00")
make_level("f7", played="2026-12-07T12:00:00")
server.build_lock.acquire()
try:
    j = client.post("/api/play/start", json={"level": "f7", "build": True}).get_json()
finally:
    server.build_lock.release()
chk("busy: nothing removed while a build runs", j["removed"] == [] and j["skipped"] == "a build is running" and has_build("f4"), j)
installer._job = dict(kind="install", state="running", phase="x", done=0, total=1, label="level mine", started="2026-12-17T10:00:00")
j = client.post("/api/play/start", json={"level": "f7", "build": True}).get_json()
chk("busy: nothing removed while an install or restore runs", j["removed"] == [] and j["skipped"] and has_build("f4"), j)
installer._job = None
write_set(GAME, "something-else")                                   # game files the editor does not know
j = client.post("/api/play/start", json={"level": "f7", "build": True}).get_json()
chk("unknown game state: nothing removed", j["removed"] == [] and j["skipped"] and has_build("f4"), j)

# 5. the level in the game keeps its build
for f in FILES:
    shutil.copyfile(LEVELS / "f4" / "build" / f, GAME / f)              # f4's build is in the game
j = client.get("/api/play/levels").get_json()
chk("in the game: the list says which level is in the game, listed first",
    j["in_game"]["level"] == "f4" and j["levels"][0]["name"] == "f4" and j["levels"][0]["status"] == "in_game", j["in_game"])
j = client.post("/api/play/start", json={"level": "f7", "build": True}).get_json()
chk("in the game: its build is never removed, though it is not among the last played",
    has_build("f4") and "f4" not in j["removed"] and j["removed"] == ["f5"] and j["kept"] == ["f7", "f1", "f6"], j)
chk("  the user's levels and the edited ones still keep their builds", all(has_build(n) for n in ("mine", "edited", "regrid", "copied")))

# 6. a race: an install that ran while the game was read
real_installed = installer.installed


def installed_while_reading():
    installer._job = dict(kind="install", state="done", phase="Done", done=1, total=1, label="level f6", started="2026-12-17T11:00:00")
    return real_installed()


make_level("f8", played="2026-12-08T12:00:00")
make_level("f9", played=None)
installer.installed = installed_while_reading
j = client.post("/api/play/start", json={"level": "f9", "build": True}).get_json()
installer.installed, installer._job = real_installed, None
chk("race: an install that ran while the game was read: nothing removed", j["removed"] == [] and j["skipped"] and has_build("f6"), j)
j = client.post("/api/play/start", json={"level": "mine", "build": True}).get_json()
chk("a level of the user's own played: not stamped, the rule still applies to fetched ones",
    j["played"] is False and "mine" not in j["removed"] and has_build("mine"), j)
chk("bad level names are refused", client.post("/api/play/start", json={"level": "../x"}).status_code == 400
    and client.post("/api/play/start", json={"level": "nope"}).status_code == 400)

# 7. details and pictures
j = client.get("/api/play/levels/f9").get_json()
chk("details: pieces from the scrap grid, maker, notes, build size and time, fetched",
    j["pieces"] == 7 and j["maker"] == "a maker" and j["notes"] == "notes of f9" and j["build"]["bytes"] == 2 * 4096
    and j["build_seconds"] == 95.0 and j["fetched"] is True and j["status"] == "ready" and j["keep"] == 3, j)
j = client.get("/api/play/levels/f2").get_json()
chk("details: a removed build: not built, the time of the last build is still known",
    j["status"] == "not_built" and not j["build"]["exists"] and j["build_seconds"] == 95.0, j)
chk("details: unknown level 404", client.get("/api/play/levels/nope").status_code == 404)
r = client.get("/api/play/levels/f9/picture.png")
chk("picture: the build's preview", r.status_code == 200 and r.data.startswith(b"\x89PNG"))
chk("picture: none without a build or an example", client.get("/api/play/levels/f2/picture.png").status_code == 404)

# 8. shipped examples: listed until imported, imported for playing with the record
EX_PNG = b"\x89PNG\r\n\x1a\nexample"
server.example_entries = lambda: [dict(file="ex.scrapworld", name="ex", description="An example.", already=None)]
server.example_info = lambda f, b: dict(name="ex", description="An example.", preview=EX_PNG, pieces=66, maker="", created=None)
server.base = lambda: None
j = client.get("/api/play/levels").get_json()
row = next((x for x in j["levels"] if x["kind"] == "example"), None)
chk("examples: a shipped example not imported yet is listed, NOT BUILT YET, after the levels",
    row and row["id"] == "example:ex.scrapworld" and row["status"] == "not_built" and j["levels"][-1] is row, row)
j = client.get("/api/play/examples/ex.scrapworld").get_json()
chk("examples: its page has pieces and notes", j["pieces"] == 66 and j["notes"] == "An example." and j["level"] is None, j)
r = client.get("/api/play/examples/ex.scrapworld/picture.png")
chk("examples: its picture is the file's own", r.status_code == 200 and r.data == EX_PNG)
chk("examples: an unknown file 404", client.get("/api/play/examples/no.scrapworld").status_code == 404)


def fake_import():
    d = make_level("ex", fetched=False, build=False)
    return server.jsonify(ok=True, name=d.name, warnings=[])


server.examples_import = fake_import
r = client.post("/api/play/import", json={"file": "ex.scrapworld"})
chk("import for playing: the example's import, then the record", r.status_code == 200 and r.get_json()["name"] == "ex"
    and playstore.fetched(LEVELS / "ex", fp) and json.loads((LEVELS / "ex" / "player.json").read_text())["source"] == {"example": "ex.scrapworld"},
    r.get_json())
server.example_entries = lambda: [dict(file="ex.scrapworld", name="ex", description="An example.", already="ex")]
j = client.get("/api/play/levels").get_json()
chk("import for playing: the example is listed once, as the level, with the example's picture",
    [x["id"] for x in j["levels"]].count("level:ex") == 1 and not any(x["kind"] == "example" for x in j["levels"])
    and next(x for x in j["levels"] if x["name"] == "ex")["picture"] == "/api/play/levels/ex/picture.png")
chk("import for playing: the level's picture falls back to the example's", client.get("/api/play/levels/ex/picture.png").data == EX_PNG)

# 9. Edit this level: a fetched level is copied (the copy is the user's own); any other level opens as it is
r = client.post("/api/play/edit", json={"level": "f9"})
j = r.get_json()
chk("edit: a fetched level is copied under a free name", r.status_code == 200 and j["copied"] and j["name"] == "f9-2"
    and (LEVELS / "f9-2" / "level.json").exists(), j)
chk("  the copy has no record (the user's own, never removed by the rule) and no build",
    not (LEVELS / "f9-2" / "player.json").exists() and not playstore.fetched(LEVELS / "f9-2", fp) and not has_build("f9-2"))
chk("  the fetched level is unchanged and still fetched", playstore.fetched(LEVELS / "f9", fp) and has_build("f9"))
j = client.post("/api/play/edit", json={"level": "mine"}).get_json()
chk("edit: a level of the user's own opens as it is", j["name"] == "mine" and j["copied"] is False, j)
j = client.post("/api/play/edit", json={"level": "edited"}).get_json()
chk("edit: a fetched level already changed in the editor opens as it is", j["name"] == "edited" and j["copied"] is False, j)

# 10. the pages and their addresses
static = Path(server.paths.static_dir())
page = (static / "play.html").read_text(encoding="utf-8")
css = (static / "css" / "play.css").read_text(encoding="utf-8")
js = (static / "js" / "play" / "main.js").read_text(encoding="utf-8")
r = client.get("/play")
chk("/play serves the player page", r.status_code == 200 and b"/static/js/play/main.js" in r.data)
chk("the player page loads nothing from the network (no font or script from another site)",
    "http" not in page.replace("http://www.w3.org/2000/svg", "") and "@import" not in css and "url(" not in css
    and all(u.startswith(("https://store.steampowered.com/",)) for u in __import__("re").findall(r"https?://[^\"'`\s)]+", js)))
chk("the player page: a local monospace stack, reduced motion respected, visible focus",
    "Space Mono" in css and "monospace" in css and "prefers-reduced-motion: reduce" in css and ":focus-visible" in css)
chk("the player page: screens and wording of the mock-up (menu, list, level, wait and done)",
    all(s in js for s in ('"PLAY A LEVEL"', '"MAKE A LEVEL", "/editor"', '"OPTIONS"', '"QUIT"', "Unofficial. Not made by the game's developers.",
                          "Get SCRAPSCRAP on Steam", '"/ LEVELS:"', '"ON THIS PC"', '"FROM THE SITE"', "See the site in your browser", "IN THE GAME NOW", "ON THE SITE",
                          "READY TO PLAY", "NOT BUILT YET", '"/ LEVEL:"', '"/ BUILDING:"', "Do not start the game until then.",
                          "<summary>More detail" if False else '"More detail"', 'nextSteps({ what: "The level", button: startButton })', 'nextSteps({ what: "This level", button: startButton })',
                          '"TRY MORE LEVELS"', '"EDIT THIS LEVEL"', "you can change it and build it again", "PUT THE ORIGINAL GAME BACK",
                          "it will be built again when you play it")))
chk("the player page: QUIT only inside the app's window", "canQuit() ? big(\"QUIT\"" in js and "window.pywebview.api.quit" in js)
chk("the player page: QUIT asks nothing while a level is being built (the app cancels the build, closes once it stops)",
    "await window.pywebview.api.quit();" in js and "KEEP BUILDING" not in js and "QUIT ANYWAY" not in js)
chk("the player page uses the shared build-and-install steps, next steps, the PLAY | EDIT switch, the shared countdown, "
    "the shared version line, the shared tooltip of a closed list and the API helper only",
    'from "../playflow.js"' in js and 'from "../api.js"' in js and 'from "../startgame.js"' in js and 'from "../modeswitch.js"' in js
    and 'from "../countdown.js"' in js and 'from "../versionline.js"' in js and 'from "../listtitle.js"' in js
    and len(__import__("re").findall(r"^import ", js, __import__("re").M)) == 7)


def fn(name):
    """The body of a top-level function of main.js, up to the next top-level function."""
    a = js.index(f"function {name}(")
    b = js.find("\nfunction ", a + 1)
    c = js.find("\nasync function ", a + 1)
    return js[a:min(x for x in (b, c, len(js)) if x > 0)]


home_js, levels_js, wait_js = fn("home"), fn("levels"), fn("timeLeft")
chk("home: the page shows at once with a plain line where the game's state goes, filled in when the answer comes",
    'const CHECKING = "Checking what is in the game..."' in js and 'el("p", { class: "nowline loading", "aria-live": "polite" }, CHECKING)' in home_js
    and home_js.index("show(") < home_js.index("await api.installStatus()") and "if (!main.contains(now)) return;" in home_js)
chk("home: an answer that fails is said in the line's place, the menu stays",
    "Could not check what is in the game. Everything else here still works." in home_js and "failed(" not in home_js)
chk("list: the page shows at once with the plain line in the list's place, the rows follow",
    'el("p", { class: "empty loading" }, CHECKING)' in levels_js and levels_js.index("show(") < levels_js.index("api.playLevels()")
    and '"aria-busy": "true"' in levels_js and "if (!main.contains(list)) return;" in levels_js)
chk("list: a list that cannot be loaded is said in its place, BACK and the filters still work",
    "The levels on this PC could not be loaded." in levels_js and 'big("TRY AGAIN", () => render(), "small primary")' in levels_js
    and 'failed("The list of levels"' not in js and 'setBack("#/");' in levels_js)
chk("list: the last list is shown straight away while the new one is asked for",
    "if (state.lastLevels) fillPc(state.lastLevels, true);" in levels_js)
chk("wait: a time left only from a trusted estimate, and no \"less than a minute\" before the pour has ended",
    'p.basis === "pieces") return ""' in wait_js and 'p.early ? "ABOUT 1 MIN LEFT" : "LESS THAN A MINUTE LEFT"' in wait_js
    and 'v.left.textContent = stage === "build" ? timeLeft(p, wait.count.left) : "";' in js)
chk("wait: the time left counts down between answers as the Build window's does (a small rise does not show)",
    'if (stage === "build" && p) wait.count.take(p.remaining);' in js and "wait.count = countdown();" in js)
chk("wait: the bar never goes back on the wait screen", "v.shown = Math.max(v.shown || 0," in js)
cancel_js = fn("cancelBuild")
chk("wait: CANCEL while the level is being built, held in its place when not offered, and no question",
    'class: "big cancel twolabel", onclick: cancelBuild }, el("span", {}, "CANCEL"), el("span", {}, "CANCELLING..."))' in js
    and 'v.cancel.style.visibility = stage === "build" ? "visible" : "hidden";' in js
    and "await flow().cancel()" in cancel_js and "confirm(" not in cancel_js and '"CANCELLING THE BUILD"' in cancel_js)
chk("wait: a cancel from another page is shown too (the server says it is cancelling)",
    'if (stage === "build" && (wait.cancelling || (p && p.cancelling)))' in js)
chk("wait: after a reload the build is followed with PLAY's own first step, so TRY AGAIN (after a cancel or a failed "
    "build) starts the run again", "flow().resume(wait.name, prepare)" in js and "flow().run(prepare);" in js and "async function prepare()" in js)
cancelled_js = js.split('  cancelled(retry, finished, note = "") {', 1)[-1].split("\n  },", 1)[0]
chk("wait: cancelled said in the screen's place, with TRY AGAIN, and BACK in the bar going to the level again, as after "
    "a stopped build; a build that had finished first is said so, and not put in the game",
    all(s in cancelled_js for s in ('"/ CANCELLED:"', '"THE BUILD WAS CANCELLED"', '"THE BUILD HAD FINISHED"',
        'big("TRY AGAIN", () => { waitScreen(); retry(); }, "primary")', "it was not put in the game", "setBack(levelHash());")))
chk("wait: what the server adds to a cancelled build (a work folder left, files not put back) is shown on the cancelled screen",
    'note ? el("p", { class: "cancel-note"' in cancelled_js)
chk("wait: nothing on the wait screen moves as the build goes on (two lines for the step, More detail a fixed height, "
    "CANCEL one size for both its labels)",
    ".panel.waiting .step { line-height: 1.3; min-height: 2.6em;" in css and ".panel.waiting details.more pre { height: 6em;" in css
    and ".twolabel > span { grid-area: 1 / 1; }" in css and 'v.cancel.classList.add("busy")' in js
    and 'el("div", { class: "panel waiting" }' in js)
chk("the styles for a part being asked for and one that failed", ".loading {" in css and ".nowline.err" in css)
for f in ("play.html", "css/play.css", "js/play/main.js", "js/playflow.js", "setup.html"):
    t = (static / f).read_text(encoding="utf-8")
    chk(f"no em-dash or en-dash in {f}", "—" not in t and "–" not in t and "&mdash;" not in t and "&ndash;" not in t)
editor_page = (static / "index.html").read_text(encoding="utf-8")
ecss = (static / "css" / "editor.css").read_text(encoding="utf-8")
shared = ("--cream", "--sand", "--yellow", "--orange", "--green", "--ink", "--red", "--font")
tok = lambda t, k: (__import__("re").search(rf"{k}:\s*([^;]+);", t) or [None, None])[1]
chk("the editor's copy of the player page's colours and font matches play.css",
    all(tok(css, k) is not None and tok(css, k) == tok(ecss, k) for k in shared), [(k, tok(css, k), tok(ecss, k)) for k in shared])
# the build window's colour: the sky and dust colours are one file shared with the player page, the shapes are the
# player page's (the sky's cream flower dots left out: the build window's text sits over them)
scene = (static / "css" / "scene.css").read_text(encoding="utf-8")
chk("the player page's sky and dust colours are css/scene.css's, used by the player page and the build window",
    "--scene-sky: linear-gradient(" in scene and "--scene-dust: linear-gradient(" in scene
    and ".sky { background: var(--scene-sky); }" in css and ".dust { background: var(--scene-dust);" in css
    and '<link rel="stylesheet" href="/static/css/scene.css">' in page and '<link rel="stylesheet" href="/static/css/scene.css">' in editor_page
    and "var(--scene-sky)" in ecss and "var(--scene-dust)" in ecss and "linear-gradient(#3c6a9e" not in css + ecss)
paths = __import__("re").findall(r'<path d="([^"]+)"', page)
chk("the build window's scene has the player page's shapes", len(paths) >= 6 and all(f"d='{d}'" in ecss for d in paths), len(paths))
chk("the editor page and the player page both have the place of the PLAY | EDIT switch, and the editor has no second link",
    '<span id="mode-slot" class="mode-slot">' in editor_page and '<span id="mode-slot" class="mode-slot">' in page
    and "playlink" not in editor_page and "Play levels" not in editor_page)
sw = (static / "js" / "modeswitch.js").read_text(encoding="utf-8")
ejs = (static / "js" / "main.js").read_text(encoding="utf-8")
chk("the switch: two halves PLAY and EDIT to /play and /editor, the current one marked with aria-current",
    all(s in sw for s in ('half("play", "PLAY", "/play"', 'half("edit", "EDIT", "/editor"', 'a.setAttribute("aria-current", "page")')))
chk("the switch: greyed with the reason while a build or an install runs (asked with two reads), and a click then does nothing",
    all(s in sw for s in ("/api/build/progress", "/api/install/job", 'other.setAttribute("aria-disabled", "true")', "if (a !== other || why() || going) return;")))
chk("the switch: both pages mount the same module, and the slot has the same size in both style sheets",
    'modeSwitch("play")' in js and 'modeSwitch("edit", { leave:' in ejs
    and ".mode-slot { flex: none; width: 104px; height: 28px; margin-left: 8px; }" in css and "#menubar .mode-slot { flex: none; width: 104px; height: 28px; margin-left: 8px; }" in ecss)
chk("the switch from the editor saves unsaved changes first and stays when the save fails",
    "leave: async () => { if (S.dirty) await save(); return true; }" in ejs and "if (leave && !(await leave())) return;" in sw)
chk("BACK: one control in the top bar, no BACK or HOME among a screen's buttons, Escape does the same",
    '<a id="back" class="navback none"' in page and 'link("BACK"' not in js and '"BACK TO THE LEVEL"' not in js and 'big("HOME"' not in js
    and "goBack();" in js and "setBack(levelHash(), true);" in js)
chk("the level page: PLAY and EDIT THIS LEVEL in every status, each keeping its place, with the line for what EDIT does",
    'el("div", { class: "actions start" }, playBtn, editBtn), editNote, say, facts, small' in js and "unseen(playBtn)" in js
    and "downloads this level (" in js and "Nothing is put in the game." in js)
chk("EDIT THIS LEVEL on a site level uses the play route's fetch and the edit route, never the build or the install",
    all(s in fn("editFromPage") for s in ("api.playSitePlay(l.slug, l.number)", "api.playImport(", "api.playEdit(name)"))
    and not any(s in fn("editFromPage") for s in ("api.build", "api.install", "flow()")))

print(f"{'all passed' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
