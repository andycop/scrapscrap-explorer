# SPDX-License-Identifier: GPL-3.0-or-later
"""SCRAPSCRAP level editor server. Serves the browser editor and stores level documents in the levels folder.

Start: python -I editor/server.py [--port 8765] [--allow-host 127.0.0.1:9000]
Folders come from editor/config.json (see paths.py). Binds to 127.0.0.1 only, and answers only requests addressed to
127.0.0.1 or localhost with its port that the editor's own page sends (local_guard). The game install and the pristine
backup are only written by installer.py, on an explicit install or restore from the UI.
"""
import argparse, datetime, functools, hashlib, json, math, os, re, shutil, sys, threading, time, traceback
from pathlib import Path

import numpy as np
from flask import Flask, Response, abort, jsonify, request, send_from_directory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
import compose  # noqa: E402
import installer  # noqa: E402
import firstrun  # noqa: E402
import sitelink  # noqa: E402  (loads the site client only when a site route or the start check needs it)
import sitepair  # noqa: E402  (the same: the pairing's poll thread starts only when the player pairs)
import worldfile  # noqa: E402

NAME_RE = worldfile.NAME_RE                              # the pattern only; the rule is worldfile.valid_name
GRIDS = ("sculpt", "pour", "physics")    # physics: the physics area, painted with the Physics brush (compose.physics_area)
N = compose.N
GRID_BYTES = N * N * 4

app = Flask(__name__, static_folder=None)
lock = threading.Lock()
build_lock = threading.Lock()                          # one build at a time; edits and saves go on meanwhile
building_level = None                                   # the level being built while build_lock is held
build_stop = None                                       # its Cancel (threading.Event, cancel_build), meanwhile
last_build = None                                       # how the last build request of this run ended: level, cancelled
no_new_builds = None                                    # why no build is started any more (refuse_builds), or None
INTERRUPTED = "the build was interrupted (the editor was closed or restarted); build the level again"


def recover_interrupted_builds():
    """At start: builds run inside this process, so a record still saying "building" belongs to a build that was cut
    off when the editor closed or restarted. Mark it interrupted (not installable), remove its work folder, and put
    the previous build back if the cut came in the middle of the final swap. A work folder without such a record is
    removed only when it has not changed for 2 hours (a build run from the command line may be using it)."""
    import time
    root = paths.path("levels_dir")
    if not root.is_dir():
        return
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        bf, build, work, old = d / "build_input" / "built_from.json", d / "build", d / "build.partial", d / "build.old"
        stale = False
        try:
            meta = read_json(bf) if bf.exists() else {}
            stale = meta.get("state") == "building"
        except Exception:
            meta = {}
        newest = max((f.stat().st_mtime for f in work.rglob("*")), default=work.stat().st_mtime) if work.exists() else 0
        if not stale and not (work.exists() and time.time() - newest > 7200):
            continue
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)
        if old.exists():
            if build.exists():
                shutil.rmtree(old, ignore_errors=True)
            else:
                old.replace(build)
        if stale:
            write_atomic(bf, interrupted_record(meta))
        print(f"level {d.name}: cleaned up after an interrupted build", flush=True)


def interrupted_record(meta, why=INTERRUPTED):
    """The build record (built_from.json) of a build that was cut off: not built, not installable, to be built again.
    meta: the record it replaces."""
    return json.dumps(dict(source=meta.get("source"), built=False, interrupted=True, fails=[why], warnings=[],
                           time=meta.get("time")), indent=1)


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def base():
    if firstrun.needed():
        abort(503, "The editor is not set up yet (first start). Open the editor page for details.")
    return compose.load_base()


def export():
    """Re-read the pristine game files into the base cache, in this process (no shelling out)."""
    import export_base
    import foundations
    log = export_base.main([])
    compose.load_base.cache_clear()
    foundations.make_cache(paths.base_dir())         # building bodies for the foundations (else made on first use)
    import gc
    gc.collect()                                     # free the game file readers: on Windows an open file blocks Steam updates
    return log


NAME_RULE = "level names use letters, digits, - and _ (max 64)"
DEVICE_RULE = ("the editor does not use the names Windows keeps for devices (CON, PRN, AUX, NUL, COM0 to COM9, "
               "LPT0 to LPT9) as level names")


def level_dir(name):
    """The folder of the level called name: the only place a level name becomes a path. The name must pass the
    editor's name rule (worldfile.valid_name; anything else, text or not, is a 400) and the folder must be inside the
    levels folder once links are followed (paths.safe_join). A device name is refused unless a level saved under it
    is already there, so such a level can still be opened and copied to another name, and no new one is made."""
    if not worldfile.valid_name(name, existing=True):
        abort(400, NAME_RULE)
    try:
        d = paths.safe_join(paths.levels_dir(), name)
    except ValueError:
        abort(400, DEVICE_RULE if not worldfile.valid_name(name) else
              f"the folder of level {name} is a link that leads outside the levels folder; the editor does not open it")
    if not worldfile.valid_name(name) and not (d / "level.json").exists():
        abort(400, DEVICE_RULE)
    return d


def level_taken(name):
    """True if the levels folder already holds something called name (for worldfile.free_name), or name cannot be
    used there (paths.safe_join refuses it)."""
    try:
        return paths.safe_join(paths.levels_dir(), name).exists()
    except ValueError:
        return True


def listed_level(d):
    """True if the folder d in the levels folder is a level the editor lists: a level name (one already there may be
    a device name), and inside the levels folder once links are followed."""
    if not worldfile.valid_name(d.name, existing=True):
        return False
    try:
        paths.safe_join(d.parent, d.name)
    except ValueError:
        return False
    return True


def unlisted_levels():
    """The folders in the levels folder that hold a level.json but are not listed (listed_level)."""
    out, root = [], paths.levels_dir()
    for d in (sorted(root.iterdir()) if root.is_dir() else []):
        try:
            if (d / "level.json").exists() and not listed_level(d):
                out.append(d.name)
        except OSError:
            continue
    return out


write_atomic = paths.write_atomic                        # a temporary file and a rename (one helper, in paths.py)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# Levels record the game version they were made for (level.json "game": {"steam_build", "migrated_from"}) once the
# builder's worldfile accepts the field (worldfile.LEVEL_GAME_KEYS); until then nothing is written, no question is
# asked, and every level builds as before.
LEVEL_GAME_FIELD = hasattr(worldfile, "LEVEL_GAME_KEYS")


def current_game():
    """{"steam_build"} of the game version the editor builds for now (its original files), or None."""
    sb = paths.pristine_steam_build()
    return dict(steam_build=str(sb)) if sb and sb != "config" else None


def migration(d):
    """The builder's report on moving the level in folder d to the current game version (editor/migrate.py), as
    {level, current, same, report: {ok, clean, items}}: clean (nothing lost) allows Continue; ok False means not even
    a copy can be made (no base data for the new version)."""
    import migrate
    if not current_game():                              # originals named in the settings, not a known Steam build
        return dict(level=None, current=None, same=True, report=None)
    r = migrate.report(d)
    items = [dict(level="warning", what=c[0].upper() + c[1:] + ".", why="It cannot be carried over to the new version.", todo="")
             for c in r["cannot"]]
    items += [dict(level="info", what=c[0].upper() + c[1:] + ".", why="", todo="") for c in r["changed"]]
    items += [dict(level="info", what="Carries over: " + c + ".", why="", todo="") for c in r["carries"]]
    ok = not any("no base data for game version" in c and r["to_build"] in c for c in r["cannot"])
    return dict(level=dict(steam_build=r["from_build"], how=r["from_how"]), current=dict(steam_build=r["to_build"]),
                same=bool(r["same"]), report=None if r["same"] else dict(ok=ok, clean=ok and not r["cannot"], items=items))


def new_document(name):
    """A new level as the New level window starts it, before a blank one is cleared (clear_document): every object
    where the game has it, the original scrap, and the foundation the editor gives new levels, its own choice
    (compose.NEW_LEVEL_FOUNDATION, "rest"). So a new level from the game's map is not the shipped map to the bit: each
    placed crane has a pad under its foot (shipped_document is the map with nothing changed). The foundation is always
    written here: a level that stores none is built as "original" (foundations.UNSET), as it was before."""
    doc = shipped_document(name)
    doc["settings"]["foundation"] = compose.NEW_LEVEL_FOUNDATION
    return doc


def shipped_document(name):
    """A level that is exactly the shipped map: every object where the game has it, the original scrap, and the
    foundation "original" (what every new level was given before "rest"; the tests build it as the map with nothing
    changed)."""
    b = base()
    objects = {}
    for o in b.meta["objects"]:
        place = dict(x=o["x"], z=o["z"], yaw=o["yaw"])
        if o["kind"] == "building":
            place["pad"] = dict(compose.PAD_DEFAULTS)
        objects[o["id"]] = place
    e = b.meta["economy"]
    return dict(
        format=1, name=name, created=now(), modified=now(),
        grid=dict(b.meta["grid"], sidecars="sculpt.f32 (delta, m), pour.f32 (pieces per cell)"),
        settings=dict(notes="", foundation="original", cubes_per_cell=e["cubes_per_cell"], max_walk_slope=45.0, cover_min=1.0,
                      pile_volume_per_piece=b.meta["calibration"]["pile_volume_per_piece_m3"], pile_blur=1.5),
        terrain=dict(compose.TERRAIN_DEFAULTS),
        sculpt=dict(file="sculpt.f32"),
        roads=[],
        objects=objects,
        pour=dict(file="pour.f32", height_cap=8.0, budget=e["loose_pieces"], strokes=[]),
    )


def plateau_height(b, lift=0.0):
    """The base plateau's ground height (median of the shipped ground within its inner radius) raised by the level's
    base lift, to 0.1 m."""
    bb = b.meta["base"]
    X, Z = np.meshgrid(b.xc, b.zc)
    return round(float(np.median(b.H0[np.hypot(X - bb["x"], Z - bb["z"]) <= bb["plateau_inner"]])) + lift, 1)


def blank_terrain(b, lift=0.0):
    """Plain ground at the base plateau's height (+ the level's base lift, so the plateau sits flush wherever the base
    is): the generated terrain with every hill at zero (the tile edge and the base plateau blend back to the shipped
    ground as for any generated terrain)."""
    return dict(compose.TERRAIN_DEFAULTS, mode="generated", mean=plateau_height(b, lift),
                broad=0.0, rolling=0.0, detail=0.0, micro=0.0, ridge=0.0)


def set_base(doc, b):
    """Check a level document's base (level.json "base") and store it normalised: left out when it is where the game
    ships it. A base that cannot be built is a 400 with the plain reason (compose.base_problem)."""
    msg = compose.base_problem(doc, b)
    if msg:
        abort(400, msg)
    v = compose.base_place(doc, b).doc()
    if v is None:
        doc.pop("base", None)
    else:
        doc["base"] = v
    return doc


def base_lift(doc, b):
    """The lift of a level's base (0 when it has none or it cannot be read)."""
    try:
        return compose.base_place(doc, b).lift
    except ValueError:
        return 0.0


def clear_document(doc, b):
    """The clean map, applied to a level document in place: plain ground, no roads, every object of the map left out
    (unplaced, where it was, so placing it again puts it back there), added cranes removed, no scrap poured (all of it
    back in the budget), every cliff removed. Settings and notes stay. The sidecars are zeroed by the caller."""
    e = b.meta["economy"]
    objs = doc.get("objects") or {}
    out = {}
    for o in b.meta["objects"]:
        p = dict(objs.get(o["id"]) or dict(x=o["x"], z=o["z"], yaw=o["yaw"]))
        if o["kind"] == "building" and "pad" not in p:
            p["pad"] = dict(compose.PAD_DEFAULTS)
        p["unplaced"] = True
        out[o["id"]] = p
    doc["objects"] = out
    doc["terrain"] = blank_terrain(b, base_lift(doc, b))         # the level's base stays where it is
    doc["roads"] = []
    doc.setdefault("settings", {})["sink_all_cliffs"] = True
    pour = doc.setdefault("pour", {})
    pour.update(file="pour.f32", budget=e["loose_pieces"], strokes=[], pieces="mix")
    pour.setdefault("height_cap", 8.0)
    doc.setdefault("sculpt", {})["file"] = "sculpt.f32"
    return doc


UNDO_CLEAR = "undo-clear"                               # levels/<name>/undo-clear/: the level before Clear the map
LEVEL_FILES = ("level.json", "sculpt.f32", "pour.f32", compose.PHYSICS_AREA_FILE)


# ---------------------------------------------------------------- local guard

PORT = 8765                                             # the port the server listens on; main() sets it
EXTRA_HOSTS = set()                                     # --allow-host values ("127.0.0.1:9000"), none by default
LOOPBACK_NAMES = ("127.0.0.1", "localhost", "[::1]")
CHANGING = ("POST", "PUT", "PATCH", "DELETE")
BYTES_BODY = {"level_grid_put", "compose_live", "world_inspect", "world_import"}   # routes whose body is bytes; all
#                                                         other routes that change something take JSON


def allowed_hosts():
    """The Host values the editor answers: its own address on this computer, plus any --allow-host."""
    hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
    if PORT == 80:                                       # a browser leaves the default port out of Host
        hosts |= {"127.0.0.1", "localhost"}
    return hosts | EXTRA_HOSTS


def allow_host_arg(s):
    """An --allow-host value: a loopback name with a port, e.g. 127.0.0.1:9000 (an ssh port forward)."""
    s = s.strip().lower()
    name, _, port = s.rpartition(":")
    if name not in LOOPBACK_NAMES or not port.isdigit() or not 0 < int(port) < 65536:
        raise argparse.ArgumentTypeError(f"not a loopback address with a port: {s!r} (for example 127.0.0.1:9000)")
    return f"{name}:{int(port)}"


def _origin_of(url):
    """scheme://host[:port] of a URL, lower case, or None."""
    m = re.match(r"^([a-z][a-z0-9+.-]*://[^/?#]+)", url.strip().lower())
    return m.group(1) if m else None


def _refuse(code, why):
    method = re.sub(r"[^A-Z]", "?", request.method[:10])
    print(f"refused a request ({code}, {method} {request.endpoint or 'unknown route'}): {why}", file=sys.stderr,
          flush=True)                                   # no header value or path is echoed
    return jsonify(ok=False, error=f"Refused by the editor: {why}."), code


@app.before_request
def local_guard():
    """Every request, on every route: the Host must be the editor's own address (127.0.0.1 or localhost with its
    port). A request that changes something (POST, PUT, PATCH, DELETE) must also come from the editor's own page
    (Origin, else Referer, equal to that address; Sec-Fetch-Site same-origin when the browser sends it) and carry the
    route's body type (application/json, or application/octet-stream on the routes in BYTES_BODY). API reads that a
    browser marks as sent from another site are refused too.
    By design this stops web pages, not other programs on this computer: a local program can send any Origin and
    Host it likes, and is trusted as much as the person running it."""
    host = request.headers.get("Host", "").strip().lower()
    if host not in allowed_hosts():
        return _refuse(421, "the address is not this editor's own (open it at 127.0.0.1 or localhost with its port, "
                             "or start the editor with --allow-host for a forwarded port)")
    fetch_site = request.headers.get("Sec-Fetch-Site", "").lower()
    if request.method not in CHANGING:
        if fetch_site in ("cross-site", "same-site") and request.path.startswith("/api/"):
            return _refuse(403, "the request came from another web site")
        return None
    origin = request.headers.get("Origin")
    if origin is None and request.headers.get("Referer"):
        origin = _origin_of(request.headers["Referer"])
    if origin is None:
        return _refuse(403, "the request does not say which page sent it")
    if origin.strip().lower() != f"http://{host}" or (fetch_site and fetch_site != "same-origin"):
        return _refuse(403, "the request did not come from the editor's own page")
    want = "application/octet-stream" if request.endpoint in BYTES_BODY else "application/json"
    empty = not request.content_length and "Transfer-Encoding" not in request.headers
    if request.mimetype != want and not (empty and not request.mimetype):
        return _refuse(415, f"the body must be sent as {want}")
    return None


@app.after_request
def no_framing(r):
    """No other page may show the editor inside a frame of its own (where a click there would land on the editor)."""
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return r


# ---------------------------------------------------------------- static

def setting_up():
    """True until the editor has its base data, and while a first start is still running (it finishes the base data
    after writing meta.json, so the page waits for the job, not for the file)."""
    return firstrun.needed() or firstrun.STATE["state"] == "running"


def page(name):
    """A page of the editor, or the first-start page while the editor is not set up yet."""
    r = send_from_directory(paths.static_dir(), "setup.html" if setting_up() else name)
    r.headers["Cache-Control"] = "no-cache"
    return r


def start_page():
    """Which page the editor's own address ("/") opens: "play" (the player page, the default) or "editor" (config.json
    "start_page": "editor", for a maker who wants to start in the editor). Never written by the editor."""
    return "editor" if paths.config().get("start_page") == "editor" else "play"


@app.get("/")
def home():
    """The start page: the player page (play.html), or the editor with "start_page": "editor" in the settings. The
    editor itself is always at /editor and the player page at /play."""
    return page("index.html" if start_page() == "editor" else "play.html")


@app.get("/editor")
def index():
    """The editor's page."""
    return page("index.html")


@app.get("/play")
def play_page():
    """The player page: pick a level on this PC and put it in the game (static/play.html, static/js/play/)."""
    return page("play.html")


@app.get("/welcome")
def welcome_page():
    """The first-start page again, for its "Try a level now" steps: the page moves its address here when they start,
    so a reload while the welcome level is built or installed comes back to them (setup.html picks the state up
    from /api/welcome, /api/build/progress and /api/install/job)."""
    r = send_from_directory(paths.static_dir(), "setup.html")
    r.headers["Cache-Control"] = "no-cache"
    return r


# ---------------------------------------------------------------- first start

def setup_state():
    """firstrun.STATE plus the folders, and the setup job's steps and log (job) while a game version is set up."""
    import gamesetup
    st = dict(firstrun.STATE, needed=setting_up(), game_data_dir=paths.display(paths.game_data_dir()),
              config_file=paths.display(paths.CONFIG_FILE), backup_dir=paths.display(paths.pristine_dir()))
    st["job"] = gamesetup.job() if st["setup_build"] or st["kind"] in ("unsupported", "setup", "game_running") else None
    return st


@app.get("/api/setup")
def setup_get():
    return jsonify(setup_state())


@app.post("/api/setup")
def setup_post():
    """Start (or retry) the first-start work, optionally with a new game folder (written to config.json). {"set_up":
    true} runs the offered setup for an updated game (firstrun.STATE["offer"]). {"start": false} (the page's folder
    choice and Try again) starts nothing that would copy files: when the first start would make the backup, the state
    becomes "waiting" with what it is about to do (firstrun.plan) and the page's start button sends {}. Poll GET
    /api/setup."""
    body = request.get_json(force=True, silent=True) or {}
    if firstrun.STATE["state"] == "running":
        return jsonify(setup_state())
    if body.get("game_data_dir") is not None:
        msg = firstrun.set_game_dir(body["game_data_dir"])
        if msg:
            abort(400, msg)
    set_up = bool(body.get("set_up"))
    if body.get("start", True) is False and not set_up:
        p = firstrun.plan()
        if p:
            firstrun.wait(p)
            return jsonify(setup_state())
    if set_up:
        reason = _setup_busy()
        if reason:
            abort(409, reason)
    firstrun.STATE.update(state="running", phase="Starting", done=0, total=0, title="", message="", kind=None, offer=None,
                          plan=None)
    threading.Thread(target=_first_start, args=(set_up,), daemon=True).start()
    return jsonify(setup_state())


def _first_start(set_up=False):
    st = firstrun.run(_game_setup_export, set_up=set_up, busy=_setup_busy)
    if st["state"] == "ok":
        try:                                            # for the log; the page asks again itself (GET /api/physics)
            print(f"[first start] {firstrun.physics_line(physics_check())}", flush=True)
        except Exception:                               # noqa: BLE001 (the set-up is done either way)
            traceback.print_exc()
            print("[first start] Physics: could not be checked", flush=True)
        say_ready()
        start_check()                                   # a first start: the site is asked only now, after the page said so
    return st


LAUNCHED = False                                         # True once main() runs: only a launched editor checks at start


def start_check():
    """The version check at start (sitelink.at_start: once in a run, not when switched off). Called at launch when
    the editor is already set up, and at the end of a first start that succeeded: the first-start page says what the
    editor sends before its set-up button is pressed, and nothing is sent before that set-up is done. Does nothing
    unless the editor was launched (main()), so a test that drives the routes never asks a site by this path."""
    if LAUNCHED:
        sitelink.at_start()


URL = None                                               # set at launch; None under tests, which start no server


def say_ready():
    where = (f"Visit {URL} to edit your levels ({URL}play to play them)." if start_page() == "editor"
             else f"Visit {URL} to play levels, or {URL}editor to make them.")
    print("\nThe editor is ready." + (f"\n{where}\n" if URL else ""), flush=True)


def desktop_here():
    """True when the editor was started by a person at this computer's own desktop: from a terminal (not a script,
    a test or a service), not over a remote connection, and on Linux with a display to open a window on."""
    try:
        if not sys.stdout.isatty() or os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
            return False
    except Exception:                                    # noqa: BLE001
        return False
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    return True


def open_browser(url):
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:                                    # noqa: BLE001 (the address is printed either way)
        pass


def launch_first_start(url):
    """At launch: when the first start would copy the game's files (firstrun.plan), start nothing and wait for the
    page's start button (or POST /api/setup); when it would only check, read or report, run it beside the server.
    Returns "waiting", the started thread, or None when no first start is needed."""
    if not firstrun.needed():
        return None
    p = firstrun.plan()
    if p:
        firstrun.wait(p)
        print(f"First start: the editor needs a copy of the game's original files before its first use. Nothing is "
              f"copied yet: open {url} and press the start button there (or POST /api/setup).", flush=True)
        return "waiting"
    print(f"First start: checking the game files and preparing the editor. Open {url} to follow it.", flush=True)
    firstrun.STATE.update(state="running", phase="Starting", done=0, total=0, title="", message="", kind=None,
                          offer=None, plan=None)
    t = threading.Thread(target=_first_start_at_launch, args=(url,), daemon=True)
    t.start()
    return t


def _first_start_at_launch(url):
    """The first start, run beside the server (which already answers, so the page can show its progress)."""
    st = _first_start()
    if st["state"] != "ok":
        bar = "=" * 78
        todo = (f"Open {url} to set the editor up for the new game version." if st.get("offer")
                else f"Open {url} for details and to retry.")
        print(f"\n{bar}\nThe editor could not finish its first start: {st['title']}.\n{st['message']}\n"
              f"{todo}\n{bar}\n", flush=True)


@app.get("/static/<path:p>")
def static_files(p):
    r = send_from_directory(paths.static_dir(), p)
    r.headers["Cache-Control"] = "no-cache"
    return r


# ---------------------------------------------------------------- base data

@app.get("/api/base/meta")
def base_meta():
    """The base data (meta.json), with what a level's base may be (compose.base_limits) added to meta.base:
    footprint_r, x_range, z_range, lift_range, spawn_offset."""
    b = base()
    L = compose.base_limits(b)
    return jsonify(dict(b.meta, base=dict(b.meta["base"], **{k: L[k] for k in ("footprint_r", "x_range", "z_range",
                                                                                "lift_range", "spawn_offset")})))


@app.get("/api/base/riders")
def base_riders():
    """The loose scrap riding on each building (it moves with the building and its ground is held with it): per
    building, the 1 m cells it covers in the building's own frame (the frame of its outline in meta.json).
    With ?counts=1, per building {"cells": (the same list), "count": pieces, "grid": [cell index, pieces, ...]}: the
    shipped pour grid cells (index j * 600 + i, j along z) its riders lie in, and how many in each. The shipped scrap
    grid counts them there, so the page takes exactly these out of the pour grid when it puts the building away, and
    puts them back when it places it back with its scrap."""
    import foundations as FN
    b = base()
    with_counts = request.args.get("counts") in ("1", "true")
    B = FN.bodies(b.dir)
    out = {}
    for k, bid in enumerate(B.ids):
        bid = str(bid); bo = b.objects.get(bid)
        if not bo:
            continue
        sel = np.asarray(B.body_sel[k])                  # piece indices of the body; riders are the non-structure ones
        sel = sel[~np.asarray(B.piece_struct, bool)[sel]]
        if not len(sel):
            continue
        P = B.pos[sel]
        a = np.radians(bo["yaw"]); c, s = np.cos(a), np.sin(a)
        dx, dz = P[:, 0] - bo["x"], P[:, 2] - bo["z"]
        cells = np.unique(np.round(np.stack([c * dx - s * dz, s * dx + c * dz], 1)).astype(int), axis=0)
        if not with_counts:
            out[bid] = cells.ravel().tolist()
            continue
        gi = np.clip(np.floor(P[:, 0] - b.x0).astype(int), 0, N - 1) + N * np.clip(np.floor(P[:, 2] - b.z0).astype(int), 0, N - 1)
        u, n = np.unique(gi, return_counts=True)
        out[bid] = {"cells": cells.ravel().tolist(), "count": int(len(sel)),
                    "grid": np.stack([u, n], 1).ravel().astype(int).tolist()}
    return jsonify(out)


@functools.lru_cache(maxsize=2)
def _pieces_blob(base_dir, mtime):
    import foundations as FN
    b = base()
    B = FN.bodies(b.dir)
    index, ctr, ax, off = {}, [], [], 0
    for k, bid in enumerate(B.ids):
        bid = str(bid); bo = b.objects.get(bid)
        sel = np.asarray(B.struct_sel[k])
        if not bo or not len(sel):
            continue
        g = float(FN.bilinear(B.tile, *B.tile_geo, np.array([bo["x"]]), np.array([bo["z"]]))[0])
        ctr.append(B.pos[sel] - np.array([bo["x"], g, bo["z"]]))
        ax.append((B.R[sel] * B.half[sel][:, None, :]).reshape(-1, 9))
        index[bid] = [off, int(len(sel))]; off += len(sel)
    head = json.dumps({"n": off, "buildings": index}, separators=(",", ":")).encode()
    head += b" " * (-(4 + len(head)) % 4)
    body = b""
    if off:
        body = (np.concatenate(ctr).astype("<f4").tobytes()
                + np.clip(np.rint(np.concatenate(ax) * 1000), -32767, 32767).astype("<i2").tobytes())
    return len(head).to_bytes(4, "little") + head + body


@app.get("/api/base/pieces.bin")
def base_pieces():
    """The structure pieces of every building of the base, as boxes, for the 3D preview's close view (read only).
    One binary answer: a uint32 (little endian) length, that many bytes of JSON {"n": pieces, "buildings": {id:
    [first piece, pieces]}} padded with spaces to a multiple of four bytes, then float32 x 3 per piece (the box's
    centre: metres east, up and north of the building's place in meta.json, up counted from the shipped ground at
    that place), then int16 x 9 per piece (its three half axes in millimetres, row by row: the east
    parts of the three, their up parts, their north parts). The boxes are the game files' record boxes of the
    pieces (foundations.Bodies), not their meshes; the loose scrap riding on a building is left out."""
    import foundations as FN
    b = base()
    p = Path(b.dir) / FN.CACHE
    FN.bodies(b.dir)
    return Response(_pieces_blob(str(b.dir), p.stat().st_mtime if p.exists() else 0), mimetype="application/octet-stream")


def rider_counts():
    """Loose scrap pieces riding on each building of the shipped map (the builder's riders), {building id: count}."""
    import foundations as FN
    B = FN.bodies(base().dir)
    ps = np.asarray(B.piece_struct, bool)
    return {str(bid): int((~ps[np.asarray(B.body_sel[k])]).sum()) for k, bid in enumerate(B.ids)}


@app.get("/api/base/rider_counts")
def base_rider_counts():
    """{building id: number of loose pieces riding on it} (buildings with none are listed with 0)."""
    out = {o["id"]: 0 for o in base().meta["objects"] if o["kind"] == "building"}
    out.update(rider_counts())
    return jsonify(out)


@app.get("/api/base/<name>.f32")
def base_grid(name):
    if name not in ("height", "scrap", "pileh"):
        abort(404)
    base()
    return send_from_directory(paths.base_dir(), f"{name}.f32", mimetype="application/octet-stream")


@app.post("/api/base/reexport")
def base_reexport():
    with lock:
        problem = firstrun.ensure_backup()
        if problem:
            abort(409, f"{problem[1]}. {problem[2]}")
        out = export()
    return jsonify(ok=True, log=out)


# ---------------------------------------------------------------- terrain

@app.post("/api/terrain/generate")
def terrain_generate():
    params = request.get_json(force=True) or {}
    p = dict(compose.TERRAIN_DEFAULTS)
    for k, v in params.items():
        if k in p:
            p[k] = v if k == "mode" else float(v)
    p["seed"] = int(p["seed"])
    G = compose.generated_terrain(p, base())
    return Response(G.astype("<f4").tobytes(), mimetype="application/octet-stream")


# ---------------------------------------------------------------- levels

@app.get("/api/levels")
def levels_list():
    out = []
    root = paths.levels_dir()
    if root.is_dir():
        for d in sorted(root.iterdir()):
            p = d / "level.json"
            if listed_level(d) and p.exists():
                try:
                    doc = read_json(p)
                except Exception:
                    continue
                out.append(dict(name=d.name, modified=doc.get("modified"), notes=(doc.get("settings") or {}).get("notes", "")[:120]))
    out.sort(key=lambda d: d.get("modified") or "", reverse=True)
    return jsonify(out)


@app.post("/api/levels")
def levels_new():
    body = request.get_json(force=True) or {}
    name = body.get("name", "")
    d = level_dir(name)
    if (d / "level.json").exists() and not body.get("overwrite"):
        abort(409, f"level {name} already exists")
    doc = new_document(name)
    if LEVEL_GAME_FIELD and current_game():
        doc["game"] = current_game()
    b = base()
    if body.get("base") is not None:                     # where the level puts the base (optional)
        doc["base"] = body["base"]
        set_base(doc, b)
    blank = body.get("blank") is True                    # the clean map: start from plain ground with nothing on it
    if blank:
        clear_document(doc, b)
    d.mkdir(parents=True, exist_ok=True)
    write_atomic(d / "sculpt.f32", np.zeros((N, N), "<f4").tobytes())
    write_atomic(d / "pour.f32", (np.zeros((N, N), "<f4") if blank else b.grid("scrap.f32").astype("<f4")).tobytes())
    write_atomic(d / "level.json", json.dumps(doc, indent=1))
    (d / PROMPTS_FILE).unlink(missing_ok=True)           # (a level made over an old one of the same name)
    return jsonify(doc)


# What the page has asked the user about a level and need not ask again: levels/<name>/prompts.json, beside the level
# and copied with it. It is not part of level.json, so it changes neither what a build is made from
# (source_fingerprint) nor a world file, and no other reader of a level ever sees it.
#   rest_offer   "declined": the user answered "Keep as it is" to the offer to switch a level on the foundation
#                "original" (stored, or none stored) to "rest". Absent: not asked yet.
PROMPTS_FILE = "prompts.json"
REST_OFFER_STATES = ("declined",)


def read_prompts(d):
    """The level folder's prompts.json as {"rest_offer": state or None}; a missing or damaged file is nothing asked."""
    try:
        p = read_json(Path(d) / PROMPTS_FILE)
    except (OSError, ValueError):
        p = {}
    v = p.get("rest_offer") if isinstance(p, dict) else None
    return dict(rest_offer=v if v in REST_OFFER_STATES else None)


def write_prompts(d, p):
    write_atomic(Path(d) / PROMPTS_FILE, json.dumps(p, indent=1))


@app.get("/api/levels/<name>/prompts")
def level_prompts(name):
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    return jsonify(read_prompts(d))


@app.post("/api/levels/<name>/prompts")
def level_prompts_set(name):
    """{"rest_offer": "declined"}: remember that the user keeps this level's foundation as it is. Changes nothing else."""
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    if (request.get_json(silent=True) or {}).get("rest_offer") != "declined":
        abort(400, 'Give {"rest_offer": "declined"}.')
    with lock:
        write_prompts(d, dict(rest_offer="declined"))
    return jsonify(read_prompts(d))


@app.get("/api/levels/<name>")
def level_get(name):
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    return send_from_directory(d, "level.json", mimetype="application/json", max_age=0)


@app.put("/api/levels/<name>")
def level_put(name):
    d = level_dir(name)
    doc = request.get_json(force=True)
    if not isinstance(doc, dict) or doc.get("format") != 1:
        abort(400, "not a level document")
    if "base" in doc:                                   # a base that cannot be built is not saved
        set_base(doc, base())
    d.mkdir(parents=True, exist_ok=True)
    doc["name"] = name
    doc["modified"] = now()
    with lock:
        if LEVEL_GAME_FIELD:                            # the game record changes only to the current version (Continue)
            old = {}
            if (d / "level.json").exists():
                try:
                    old = json.loads((d / "level.json").read_text(encoding="utf-8")).get("game") or {}
                except (OSError, ValueError):
                    old = {}
            new = doc.get("game") or {}
            cur = current_game() or {}
            if new.get("steam_build") != old.get("steam_build") and new.get("steam_build") != cur.get("steam_build"):
                if old:
                    doc["game"] = old
                else:
                    doc.pop("game", None)
        write_atomic(d / "level.json", json.dumps(doc, indent=1))
    return jsonify(ok=True, modified=doc["modified"])


@app.get("/api/levels/<name>/grid/<g>")
def level_grid_get(name, g):
    if g not in GRIDS:
        abort(404)
    d = level_dir(name)
    if not (d / f"{g}.f32").exists():
        if g == "physics" and (d / "level.json").exists():
            # nothing painted: the level keeps no file (level_grid_put) and the page starts the area empty. No content,
            # not a 404, which the browser's console shows as an error every time such a level is opened
            return Response(status=204)
        abort(404)
    return send_from_directory(d, f"{g}.f32", mimetype="application/octet-stream", max_age=0)


@app.put("/api/levels/<name>/grid/<g>")
def level_grid_put(name, g):
    if g not in GRIDS:
        abort(404)
    d = level_dir(name)
    data = request.get_data()
    if len(data) != GRID_BYTES:
        abort(400, f"grid must be {GRID_BYTES} bytes, got {len(data)}")
    if not np.isfinite(np.frombuffer(data, "<f4")).all():
        abort(400, "grid has non-finite values")
    d.mkdir(parents=True, exist_ok=True)
    with lock:
        if g == "physics" and not (np.frombuffer(data, "<f4") >= compose.PHYSICS_PAINTED).any():
            (d / f"{g}.f32").unlink(missing_ok=True)    # nothing painted: no file (a level without one builds the same)
        else:
            write_atomic(d / f"{g}.f32", data)
    return jsonify(ok=True)


@app.post("/api/levels/<name>/copy")
def level_copy(name):
    """Copy a saved level to a new name: {"to": name}. With the level's own files go what the editor keeps beside
    them: source.json (the level on the site this one came from or was shared as, so a copy is offered "New version
    of" it as the original is: siteshare) and prompts.json. Refused (409) when a level of that name exists, unless
    {"overwrite": true}: then the copy takes that level's place, and of these files it is left with exactly the ones
    the copied level has (so nothing of the replaced level's link to the site stays). The page's Save as asks for
    this copy first and then saves the open level, as it is in the page, under the new name."""
    src = level_dir(name)
    body = request.get_json(force=True) or {}
    to = body.get("to", "")
    dst = level_dir(to)
    if not (src / "level.json").exists():
        abort(404)
    over = (dst / "level.json").exists()
    if over and body.get("overwrite") is not True:
        abort(409, f"level {to} already exists")
    if src == dst:
        return jsonify(ok=True)
    if over:
        level_not_building(to)
    dst.mkdir(parents=True, exist_ok=True)
    with lock:
        for f in LEVEL_FILES + ("source.json", PROMPTS_FILE):   # source.json: the level's link to the site
            if (src / f).exists():
                shutil.copyfile(src / f, dst / f)
            else:
                (dst / f).unlink(missing_ok=True)
    return jsonify(ok=True)


def level_not_building(name):
    if build_lock.locked() and building_level == name:
        abort(409, "this level is being built; wait for the build to finish")


@app.post("/api/levels/<name>/clear")
def level_clear(name):
    """Clear the map: the saved level becomes the clean map (clear_document) as one saved change. The level as it was
    (level.json and its two grids) is kept in levels/<name>/undo-clear/ until the next Clear; POST .../clear/undo puts
    it back. Returns the new document and the grids are zero (the page reloads them)."""
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    level_not_building(name)
    with lock:
        doc = read_json(d / "level.json")
        u = d / UNDO_CLEAR
        if u.exists():
            shutil.rmtree(u)
        u.mkdir()
        for f in LEVEL_FILES:
            if (d / f).exists():
                shutil.copyfile(d / f, u / f)
        clear_document(doc, base())
        doc["modified"] = now()
        zero = np.zeros((N, N), "<f4").tobytes()
        write_atomic(d / "sculpt.f32", zero)
        write_atomic(d / "pour.f32", zero)
        (d / compose.PHYSICS_AREA_FILE).unlink(missing_ok=True)
        write_atomic(d / "level.json", json.dumps(doc, indent=1))
    return jsonify(ok=True, doc=doc, undo=True)


@app.get("/api/levels/<name>/clear/undo")
def level_clear_undo_info(name):
    """Whether Clear the map can be undone, and when the kept copy was made."""
    u = level_dir(name) / UNDO_CLEAR / "level.json"
    return jsonify(available=u.exists(), cleared=(read_json(u).get("modified") if u.exists() else None))


@app.post("/api/levels/<name>/clear/undo")
def level_clear_undo(name):
    """Undo Clear the map: the kept level.json and grids go back in place (any edit since the clear is replaced)."""
    d = level_dir(name)
    u = d / UNDO_CLEAR
    if not (u / "level.json").exists():
        abort(404, "there is no cleared level to put back")
    level_not_building(name)
    with lock:
        for f in LEVEL_FILES:
            if (u / f).exists():
                write_atomic(d / f, (u / f).read_bytes())
            elif f == compose.PHYSICS_AREA_FILE:         # none painted before the clear: none after the undo
                (d / f).unlink(missing_ok=True)
        shutil.rmtree(u)
        doc = read_json(d / "level.json")
    return jsonify(ok=True, doc=doc)


@app.get("/api/levels/<name>/contents")
def level_contents(name):
    """The saved level in numbers: objects per kind (placed, unplaced) and resources against the shipped map and
    against what buying everything costs (editor/economy.py)."""
    import economy
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    doc = read_json(d / "level.json")
    poured = float(np.fromfile(d / "pour.f32", "<f4").astype(np.float64).sum()) if (d / "pour.f32").exists() else 0.0
    return jsonify(economy.level_contents(doc, base(), poured, rider_counts()))


@app.get("/api/levels/<name>/migration")
def level_migration(name):
    """Which game version a saved level was made for, the one the editor builds for now, and what moving it over
    means (the builder's report)."""
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    return jsonify(migration(d))


@app.post("/api/levels/<name>/migrate")
def level_migrate(name):
    """Copy a level to a new name for the game version the editor builds for now (editor/migrate.py: objects the new
    version lacks are dropped, MIGRATION.txt records the report). The original stays as it is."""
    import migrate
    src = level_dir(name)
    to = (request.get_json(force=True) or {}).get("to", "")
    dst = level_dir(to)                                  # checks the name
    if not (src / "level.json").exists():
        abort(404)
    if (dst / "level.json").exists():
        abort(409, f"level {to} already exists")
    with lock:
        try:
            out, _ = migrate.migrate(src, to)
        except ValueError as e:
            abort(409, str(e))
        doc = json.loads((out / "level.json").read_text(encoding="utf-8"))
        doc.update(name=to, modified=now())
        write_atomic(out / "level.json", json.dumps(doc, indent=1))
    return jsonify(ok=True, name=to, game=doc.get("game"))


@app.get("/api/levels/<name>/composed.f32")
def level_composed(name):
    """The Python composition of the saved level (the reference the browser preview mirrors)."""
    doc, sculpt, _ = compose.load_level(level_dir(name))
    try:
        H = compose.compose_heightmap(doc, sculpt=sculpt, base=base())
    except ValueError as e:                             # the level's base is not numbers
        abort(400, str(e))
    return Response(H.astype("<f4").tobytes(), mimetype="application/octet-stream")


@app.post("/api/compose")
def compose_live():
    """The exact composed terrain of an unsaved level, as the build writes it (including the foundations under
    placed buildings). Body: the sculpt grid (600 x 600 float32) followed by the level document as JSON. The browser
    shows its own quick composition while editing and swaps this in when the edit settles."""
    data = request.get_data()
    if len(data) <= GRID_BYTES or len(data) > GRID_BYTES + (8 << 20):
        abort(400, "expected the sculpt grid followed by the level document")
    sculpt = np.frombuffer(data[:GRID_BYTES], "<f4").reshape(N, N)
    if not np.isfinite(sculpt).all():
        abort(400, "sculpt grid has non-finite values")
    try:
        doc = json.loads(data[GRID_BYTES:].decode("utf-8"))
    except ValueError:
        abort(400, "level document is not valid JSON")
    if not isinstance(doc, dict) or doc.get("format") != 1:
        abort(400, "not a level document")
    try:
        compose.base_place(doc, base())                 # a base off the map still composes; not numbers cannot
    except ValueError as e:
        abort(400, str(e))
    if request.args.get("follow"):                    # also how much the ground follows the sculpting (foundations)
        F = np.ones((N, N), np.float32)
        H = compose.compose_heightmap(doc, sculpt=sculpt, base=base(), follow=F)
        body = H.astype("<f4").tobytes() + F.astype("<f4").tobytes()
    else:
        body = compose.compose_heightmap(doc, sculpt=sculpt, base=base()).astype("<f4").tobytes()
    return Response(body, mimetype="application/octet-stream", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- build progress
# How far the running build is and how long it has left, for the Build window (GET /api/build/progress). The builder
# reports each stage it finishes (stats.json "timings"), how many pieces it moves once it knows, and each physics tile
# (build_level.build progress=...). The estimate starts from the level's previous build (its timings), else from the
# number of pieces the level pours; it is made again for the pieces the build moves (replan), and follows the physics
# as its tiles finish.

progress_lock = threading.Lock()
PROGRESS = {}                                           # the running build's record; empty when no build runs
POST_STAGES = ("writing_files", "read_back_and_checks", "preview_image")
ORDER = ("reading_originals", "terrain_and_foundations", "buildings", "objects", "scrap_matching", "scrap_pour",
         "the_rest", "settle", "physics", "writing_files", "read_back_and_checks", "preview_image")
EARLY = "Reading the game files and shaping the ground"  # (they take turns until the buildings are placed)
STEP_AFTER = {                                          # what the build does next, once a stage has ended
    None: EARLY,
    "reading_originals": EARLY,
    "terrain_and_foundations": EARLY,
    "buildings": "Placing puzzle terminals, relics, safes and cranes",
    "objects": "Matching the scrap to the map",
    "scrap_matching": "Pouring the scrap",
    "scrap_pour": "Moving decorations and cliffs with the ground",
    "the_rest": "Letting the scrap come to rest",
    "settle": "Writing the game files",
    "physics": "Lowering the scrap onto what is under it",
    "writing_files": "Checking the build",
    "read_back_and_checks": "Drawing the preview",
    "preview_image": "Finishing",
}
# Without a previous build to go by (measured on two builds on 16 processes: a whole-map pour of 225,100 pieces and a
# small one of 200): reading the game files and shaping the ground take about 10 s, matching and pouring the scrap
# 0.15 ms a piece; the physics about 2 s to start, then processor time per moved piece by its engine (PHYS_ENGINES);
# the settle after it about 2 s and 0.17 ms a piece; writing the files, the checks and the preview about 5 s.
PRE_FIXED, PRE_PER_PIECE = 10.0, 0.00015
PHYS_FIXED = 2.0
# The physics' processor seconds per moved piece and how busy it keeps its processes, per engine (engine_key), from
# builds of the seven-cranes example with the same builder code (241,749 moved pieces, 16 processes): MuJoCo 7,478 s
# of processor time in 898 s, the game's Box3D 0.1.0 3,308 s in 469 s, a Box3D 0.2 built from its source 2,343 s in
# 306 s.
PHYS_ENGINES = {"MuJoCo": (0.031, 0.52), "Box3D 0.1": (0.0137, 0.44), "Box3D 0.2": (0.0097, 0.48)}
SETTLE_FIXED, SETTLE_PER_PIECE = 2.0, 0.00017
AFTER_DEFAULT = (("writing_files", 1.0), ("read_back_and_checks", 4.0), ("preview_image", 0.5))
# The stages before the physics, in the order they end, and how a plan from the pieces splits its time over them: the
# fixed part mostly to reading the game files and shaping the ground, the part per piece to matching and pouring.
PRE_STAGES = ORDER[:7]
PRE_FIXED_SPLIT = {"reading_originals": 0.7, "terrain_and_foundations": 0.2, "buildings": 0.03, "objects": 0.03,
                   "the_rest": 0.04}
PRE_PIECE_SPLIT = {"scrap_matching": 0.5, "scrap_pour": 0.5}


def physics_workers():
    """The number of processes the physics uses (tools/physics.py settle picks the same)."""
    return min(16, max(1, (os.cpu_count() or 2) // 2))


def engine_key(engine):
    """A physics engine as the estimate tells them apart, from its name as stats.json "physics" "engine" gives it:
    "Box3D 0.1" for Box3D 0.1.x ("Box3D 0.1.0"), "MuJoCo" for MuJoCo of any version and for a build made before the
    builder named its engine (those ran on MuJoCo)."""
    s = engine.strip() if isinstance(engine, str) else ""
    m = re.match(r"Box3D (\d+)\.(\d+)", s)
    if m:
        return f"Box3D {int(m[1])}.{int(m[2])}"
    return "Box3D" if s.startswith("Box3D") else "MuJoCo" if not s or s.startswith("MuJoCo") else s


def physics_speed(engine):
    """(processor seconds per moved piece, how busy the physics keeps its processes) on the engine (PHYS_ENGINES): a
    Box3D version not measured goes by the game's 0.1, anything else by MuJoCo."""
    k = engine_key(engine)
    return PHYS_ENGINES.get(k) or PHYS_ENGINES["Box3D 0.1" if k.startswith("Box3D") else "MuJoCo"]


def build_plan(prior, pour_pieces, physics_on=True, workers=None, engine=None, physics_share=1.0):
    """Expected seconds of a build before the physics ("pre"), in it ("physics") and after it ("post", in the order
    they come: "post_parts", [(stage, seconds)] for the settle, writing the files, the checks and the preview), the
    physics' seconds to start and per moved piece ("phys_fixed", "rate"), each stage before the physics ("pre_parts",
    [(stage, seconds)] in PRE_STAGES order, adding up to "pre"), and what this is based on ("basis": "last build" when
    the previous build's times are used, else "pieces"; "phys_basis", the physics' own: "last build" when its time or
    speed is the previous build's, else "engine"). prior: stats.json of the level's previous build, or None;
    pour_pieces: the pieces the level's pour grid holds now; physics_on: whether the physics will run (the level's
    Physics setting, and an engine to run it); engine: the engine it will run on (physics_engine: "Box3D 0.1.0",
    "MuJoCo"; None: MuJoCo); physics_share: the share of the poured scrap the physics takes (the painted physics
    area's, 1 with none painted).
    The previous build's times count when its pour grid held about as many pieces (half to twice), scaled to them;
    otherwise they come from the pieces. Its physics' time counts only when its physics ran on the same engine
    (engine_key) and simulated every tile: one that took tiles from the build before it (tools/physics.py saved
    results, "tiles_reused") spent its time on the others only, and says nothing of how long simulating them takes.
    The physics' speed per moved piece is the previous build's when its time counts and it moved enough pieces to
    measure it (10,000; a small run is mostly starting up, and a level made from the game's map pours the whole map's
    scrap but moves only what its changes reach), else the engine's speed measured above."""
    n = max(float(pour_pieces or 0.0), 0.0)
    pr = prior if isinstance(prior, dict) else {}

    def num(x):                                          # a time or count stats.json holds; 0 for anything else
        try:
            v = float(x or 0.0)
        except (TypeError, ValueError):
            return 0.0
        return v if 0.0 < v < 1e7 else 0.0

    def sub(k):
        v = pr.get(k)
        return v if isinstance(v, dict) else {}
    tm, ph, sc = sub("timings"), sub("physics"), sub("scrap")
    f = lambda k: num(tm.get(k))                         # noqa: E731
    then = num(sc.get("grid_total")) or num(ph.get("pieces")) or num(sc.get("poured"))
    k = n / then if then else -1.0
    like = bool(f("total")) and 0.5 <= k <= 2.0          # a previous build with about as many pieces
    # a previous build whose physics ran on the engine this one will use (not one Box3D failed mid-build: its physics
    # time holds both runs), simulating every tile (not one that took saved results: its physics time is short for
    # them, down to the second or so of reading them when it took all, which would make this build's look as short)
    same = (engine_key(ph.get("engine")) == engine_key(engine)
            and not str(ph.get("engine_note") or "").startswith("Box3D failed")
            and not num(ph.get("tiles_reused")))
    cpu, busy = physics_speed(engine)
    fixed, rate = PHYS_FIXED, cpu / (workers or physics_workers()) / busy
    measured = bool(same and f("total") and num(ph.get("seconds")) and num(ph.get("pieces")) >= 10000)
    if measured:
        rate = max(num(ph.get("seconds")) - PHYS_FIXED, 0.0) / num(ph.get("pieces"))
    after = [(s, f(s)) for s in POST_STAGES] if f("total") else list(AFTER_DEFAULT)
    if like:
        pre = max(f("total") - f("physics") - f("settle") - sum(x for _, x in after), 0.0)
        raw = [(s, f(s)) for s in PRE_STAGES]
    else:
        pre = PRE_FIXED + n * PRE_PER_PIECE
        raw = [(s, PRE_FIXED * PRE_FIXED_SPLIT.get(s, 0.0) + n * PRE_PER_PIECE * PRE_PIECE_SPLIT.get(s, 0.0))
               for s in PRE_STAGES]
    whole = sum(x for _, x in raw)                       # each stage before the physics, adding up to pre
    pre_parts = [(s, x * pre / whole if whole else pre / len(raw)) for s, x in raw]
    physics = f("physics") * k if like and same and f("physics") else (fixed + n * rate if n else 0.0)
    # a painted physics area: the physics for its share of the scrap only (the last build's physics time may have been
    # for another area)
    share = min(max(float(physics_share), 0.0), 1.0)
    if share < 1.0:
        physics = fixed + n * share * rate if n * share >= 1.0 else 0.0
    settle = f("settle") * k if like else (SETTLE_FIXED + n * SETTLE_PER_PIECE if n else 0.5)
    moved_then = num(sub("settle").get("moved_pieces"))
    settle_rate = f("settle") / moved_then if f("total") and f("settle") and moved_then >= 10000 else SETTLE_PER_PIECE
    parts = [("settle", settle)] + after
    # "last build" only when its times are the plan's (about as many pieces): a previous build of a very different size
    # leaves the time before the physics to the pieces, a first guess
    return dict(pre=pre, pre_parts=pre_parts, physics=physics if physics_on else 0.0, post=sum(x for _, x in parts),
                post_parts=parts, phys_fixed=fixed, rate=rate, settle_rate=settle_rate, physics_on=bool(physics_on),
                basis="last build" if like else "pieces",
                phys_basis="last build" if measured or (like and same and f("physics")) else "engine")


def replan(plan, moved, physics_pieces=None):
    """The plan (build_plan) once the builder knows how many pieces it moves: the physics and the settle for those
    pieces, not for the pieces in the pour grid (a level made from the game's map pours the whole map's scrap, of which
    a build moves only what its changes reach). physics_pieces: of those, the ones the physics takes (the painted
    physics area's; None: all). No physics when it takes none."""
    moved = max(int(moved), 0)
    phys_n = moved if physics_pieces is None else min(max(int(physics_pieces), 0), moved)
    physics = plan["phys_fixed"] + phys_n * plan["rate"] if plan.get("physics_on") and phys_n else 0.0
    settle = SETTLE_FIXED + moved * plan.get("settle_rate", SETTLE_PER_PIECE) if moved else 0.5
    parts = [("settle", settle)] + [x for x in plan["post_parts"] if x[0] != "settle"]
    return dict(plan, physics=physics, post=sum(x for _, x in parts), post_parts=parts, moved=moved,
                basis="last build" if plan.get("basis") == "last build" else "moved")


# A stage that runs past its expected time is not taken as about to end: it is given OVERRUN of the time it has run past
# it as still to come, so the time left stops going down and then grows slowly, instead of standing at "a few seconds"
# while the stage goes on. The stages after the physics take as much longer (or shorter) than planned as the physics
# does: PACE_DAMP seconds on both sides of that pace keep a short physics from saying much, and the pace stays within
# PACE_LIMITS. (All the editor's choices, from recorded builds replayed on a computer as busy and 2.5 times busier.)
OVERRUN = 0.25
PACE_DAMP = 30.0
PACE_LIMITS = (0.5, 3.0)


def stage_left(planned, t_in):
    """Seconds a stage planned to take planned seconds still takes after t_in seconds (OVERRUN past its time)."""
    return max(planned - t_in, OVERRUN * (t_in - planned), 0.0)


def pace(took, planned):
    """How much longer than planned the stages still to come take, from a stage that took took seconds of planned."""
    lo, hi = PACE_LIMITS
    return min(max((took + PACE_DAMP) / (planned + PACE_DAMP), lo), hi) if planned >= 0 and took >= 0 else 1.0


def physics_planned(ph):
    """The physics' expected seconds for the tiles it simulates (a progress record's phys): its estimate for its moved
    pieces, less the share of them taken from the last build's saved results so far (those take no time)."""
    reused = min(ph.get("reused") or 0, ph.get("pieces") or 0)
    return ph["est"] * (1.0 - reused / ph["pieces"]) if ph.get("pieces") else ph["est"]


def ease(x):
    """How much of a stage the bar shows, x: its time so far over its planned time. In step with the plan up to nine
    tenths at the planned end, then ever slower, never all of it: only the next stage starting fills it."""
    if x <= 1.0:
        return 0.9 * max(x, 0.0)
    return 1.0 - 0.1 * math.exp(-(x - 1.0))


def progress_view(rec, t):
    """The Build window's figures for a progress record at time t (time.time()): elapsed seconds, the estimate of the
    whole build and the time left (seconds), the share done (0..1, for a bar), what the build does now, whether it is
    still before the end of the pour ("early"), what the estimate is based on, and the estimate made at the start
    ("planned"). rec: started (time.time()), plan (build_plan, None while the level is read), stages [(stage that
    ended, time)], phys (None, or t0, done, total, pieces and est, the physics' expected seconds for its moved pieces;
    reused and tiles_reused, the pieces and tiles taken from the last build's saved results so far, which take no time:
    the estimate goes by the others).
    The share done goes by the build's stages in their order, each given its planned part of the whole: within a stage
    it follows the time (ease) but never passes the stage's end, so a plan that is far off (a first guess from the
    pieces) holds the bar back at the stage that runs instead of filling it while early stages still run. It stays
    under 1 until the build is done (the route also keeps it from going back)."""
    el = max(t - rec["started"], 0.0)
    out = dict(elapsed=round(el, 1), estimate=None, remaining=None, fraction=None, basis=None, planned=None,
               step="Reading the level", early=True)
    plan = rec.get("plan")
    if not plan:
        return out
    stages = rec.get("stages") or []
    ph = rec.get("phys")
    pre_parts = plan.get("pre_parts") or [(s, plan["pre"] / len(PRE_STAGES)) for s in PRE_STAGES]
    whole = plan["pre"] + plan["physics"] + plan["post"]
    # the furthest stage reached (some stages end more than once, and every build ends with "the_rest")
    reached = max((ORDER.index(st) for st, _ in stages if st in ORDER), default=-1)
    last = ORDER[reached] if reached >= 0 else None

    def first(names, after=-1.0):
        return next((ts for st, ts in stages if st in names and ts >= after), None)
    t_phys_end = first(("physics",))
    t_post = t_phys_end                                  # after the physics: the settle, writing, checks, preview
    if t_post is None:
        t_post = first(POST_STAGES)                      # writing the files: no physics ran (or it stopped)
    if t_post is None and ph is None and not plan["physics"]:
        t_post = first(("settle",))                      # no physics planned: the settle came straight after the pour
    if t_post is not None:                               # the stages after it in turn, each as long as planned
        t_from = -1.0 if t_phys_end is None else t_phys_end  # (the settle also ends once just before the physics)
        done = {st for st, ts in stages if ts >= t_from}
        pending = [x for st, x in plan["post_parts"] if st not in done]
        t_in = max(t - stages[-1][1], 0.0)
        k = pace(t_phys_end - ph["t0"], physics_planned(ph)) if ph is not None and t_phys_end is not None else 1.0
        rem = stage_left(k * pending[0], t_in) + k * sum(pending[1:]) if pending else 0.0
        rem = max(rem, 2.0)                              # until the build says it is done
        at = plan["pre"] + plan["physics"] + plan["post"] - sum(pending)
        if pending and pending[0] > 0:
            at += pending[0] * ease(t_in / pending[0])
    elif ph is not None:
        t_in = max(t - ph["t0"], 0.0)
        reused = min(ph.get("reused") or 0, ph.get("pieces") or 0)
        est = est0 = physics_planned(ph)
        # the share done by pieces (tiles differ a lot in size), as of the last tile that finished: between two tiles
        # the time left counts down instead of growing with the time since then. Reused tiles count for neither.
        if ph.get("pieces") and ph.get("pieces_done") is not None:
            left = ph["pieces"] - reused
            f = min((ph["pieces_done"] - reused) / left, 1.0) if left > 0 else 1.0
        else:
            n = ph["total"] - ph.get("tiles_reused", 0)
            f = (ph["done"] - ph.get("tiles_reused", 0)) / n if n > 0 else 1.0
        t_last = max(ph.get("t_last", ph["t0"]) - ph["t0"], 0.0)
        if f >= 0.05 and t_last > 0:                     # going by how fast its tiles finish, more so as more finish:
            if plan.get("phys_basis") == "last build":
                # the rest at a pace between the last build's and the one so far, which counts in step with the share
                # done: the tiles of its passes finish in bursts, so their pace swings, while the same level took that
                # time before (a computer busier than then still shows, more and more as the tiles finish)
                k = 1.0 + f * (t_last / f / est0 - 1.0) if est0 > 0 else 1.0
                est = t_last + (1.0 - f) * est0 * k
            else:                                        # after a first guess: from 30% done on only
                w = min(1.0, f / 0.3)
                est = w * (t_last / f) + (1.0 - w) * est
        phys_left = stage_left(est, t_in)
        rem = phys_left + pace(t_in + phys_left, est0) * plan["post"]
        # (the pieces of the tiles done are measured, so they count too)
        at = plan["pre"] + plan["physics"] * min(max(ease(t_in / est if est > 0 else 1.0), f), 0.99)
    else:                                                # before the physics: the stage after the furthest reached
        # reading the game files and shaping the ground take turns, each ending many times: one stage here, running
        # until the buildings are placed (parts[1], whose own short time is passed over: it cannot be told apart)
        parts = [(PRE_STAGES[0], pre_parts[0][1] + pre_parts[1][1])] + list(pre_parts[2:])
        k = 0 if reached < 2 else reached                # parts[k]: the stage that runs now
        if k < len(parts):
            d = parts[k][1]
            t_k = rec["started"] if k == 0 else min(ts for st, ts in stages if st == ORDER[reached])
            t_in = max(t - t_k, 0.0)
            rem = max(stage_left(d, t_in), 1.0) + sum(x for _, x in parts[k + 1:]) + plan["physics"] + plan["post"]
            at = sum(x for _, x in parts[:k]) + (d * ease(t_in / d) if d > 0 else 0.0)
        else:                                            # the pour is done; the physics starts next
            rem = max(plan["physics"] + plan["post"], 1.0)
            at = plan["pre"]
    # what it does now: after the furthest stage reached; the settle after the physics ends before the files are written
    if ph is not None and t_phys_end is None:
        step = (f"Physics: scrap coming to rest ({ph['done']:,} of {ph['total']:,} areas"
                + (f", {ph['tiles_reused']:,} reused from the last build)" if ph.get("tiles_reused") else ")"))
    elif last == "physics" and first(("settle",), t_phys_end) is not None:
        step = "Writing the game files"
    elif last == "settle" and ph is None and plan["physics"] and t_post is None:
        step = "Letting the scrap come to rest"          # the physics starts next
    else:
        step = STEP_AFTER.get(last, "Building")
    out.update(estimate=round(el + rem, 1), remaining=round(rem, 1),
               fraction=round(min(max(at / whole, 0.0), 0.99), 3) if whole > 0 else 0.0, basis=plan["basis"],
               planned=round(whole, 1), step=step,
               early=reached < ORDER.index("scrap_pour") and ph is None and t_post is None)
    return out


def progress_begin(name):
    with progress_lock:
        PROGRESS.clear()
        t = time.time()                                 # alive: when the build last gave a sign of life (an event or
        PROGRESS.update(level=name, started=t, plan=None, stages=[], phys=None, line="", alive=t)   # a log line)


def progress_plan(plan):
    with progress_lock:
        if PROGRESS:
            PROGRESS["plan"] = plan


def progress_end():
    with progress_lock:
        PROGRESS.clear()


def progress_event(kind, *a):
    """The builder's progress (build_level.build progress=...), into the running build's record."""
    t = time.time()
    with progress_lock:
        if not PROGRESS:
            return
        PROGRESS["alive"] = t
        if kind == "stage" and a:
            PROGRESS["stages"].append((str(a[0]), t))
        elif kind == "moved" and a:                     # the pieces the build moves (before the physics and settle),
            try:                                        # and of those the ones the physics takes
                moved = int(a[0])
                phys_n = int(a[1]) if len(a) > 1 else None
            except (TypeError, ValueError):
                return
            if PROGRESS.get("plan"):
                PROGRESS["plan"] = replan(PROGRESS["plan"], moved, phys_n)
        elif kind == "physics_again":                  # Box3D failed mid-build: the physics starts again, on MuJoCo
            plan = PROGRESS.get("plan")
            if plan:
                cpu, busy = physics_speed(a[0] if a else "MuJoCo")
                PROGRESS["plan"] = dict(plan, rate=cpu / physics_workers() / busy, phys_basis="engine")
            PROGRESS["phys"] = None                     # its next tick starts the count and the clock again
        elif kind == "physics" and len(a) >= 3:
            try:
                done, total, pieces = (int(x) for x in a[:3])
                pieces_done = int(a[3]) if len(a) >= 4 else None
                reused, tiles_reused = (int(a[4]), int(a[5])) if len(a) >= 6 else (0, 0)
            except (TypeError, ValueError):
                return
            ph = PROGRESS.get("phys")
            if ph is None:
                plan = PROGRESS.get("plan") or {}
                est = float(plan.get("phys_fixed") or 0.0) + pieces * float(plan.get("rate") or 0.0)
                PROGRESS["phys"] = ph = dict(t0=t, done=0, total=total, pieces=pieces, est=est, t_last=t,
                                             pieces_done=pieces_done)
            if done - tiles_reused > ph["done"] - ph.get("tiles_reused", 0):
                ph["t_last"] = t                         # when the last tile simulated finished
            ph["done"], ph["total"], ph["pieces_done"] = done, total, pieces_done
            ph["reused"], ph["tiles_reused"] = reused, tiles_reused   # tiles taken from the last build's saved results


def progress_line(m):
    """The builder's last log line, for the Build window."""
    try:
        text = str(m)
        text = text.splitlines()[0][:200] if text else ""
    except Exception:                                   # noqa: BLE001 (a display never stops the build)
        return
    with progress_lock:
        if PROGRESS:
            PROGRESS["line"] = text
            PROGRESS["alive"] = time.time()


def physics_check():
    """Whether a build can run the physics here and now, on which engine, and if not why and what to do about it:
    tools/physics_check.py check's answer for the game folder the build reads. The one answer for the build's time
    estimate (physics_engine), the Build window's note and the first set-up's check (GET /api/physics); the builder
    asks the same function. Asked again every time, never kept: a game update or a moved folder can change it. Cheap
    (it loads the game's physics library to look at it; it writes nothing). Never raises: a check that stops with an
    error is logged and answers cause "check-failed"."""
    try:
        paths.tools_on_path()
        import physics_check as PC
        return PC.check(paths.game_data_dir(), frozen=paths.FROZEN)
    except Exception as e:                              # noqa: BLE001 (a check never stops a build or the set-up)
        traceback.print_exc()
        print(f"[physics check] could not check: {type(e).__name__}: {e}", flush=True)
        return dict(available=False, engine=None, cause="check-failed", user_fixable=False,
                    why="The editor could not check whether it can use physics.",
                    step="Report it to the author with the editor's log.", detail=f"{type(e).__name__}: {e}")


def physics_engine(doc):
    """The engine a build of this level document will run the physics on, named as the build's stats.json names it
    ("Box3D 0.1.0", "MuJoCo"), or None when it won't run the physics: its Physics setting is off, or neither Box3D
    nor MuJoCo can be used (physics_check). Box3D's check failing counts as no Box3D here: the estimate then goes by
    MuJoCo."""
    if (doc.get("settings") or {}).get("physics") is False:
        return None
    return physics_check().get("engine")


PHYSICS_KEYS = ("available", "engine", "cause", "user_fixable", "why", "step", "detail")


@app.get("/api/physics")
def physics_get():
    """physics_check() for the pages (the Build window before a build, the first set-up page), worked out again on
    every request. Changes nothing."""
    av = physics_check()
    r = jsonify({k: av.get(k) for k in PHYSICS_KEYS})
    r.headers["Cache-Control"] = "no-store"
    return r


def without_physics(warnings):
    """For a build's warnings: None, or what the pages show for a build that ran without physics (its cause, whether
    the user can fix it, why, the next step and the technical detail: tools/physics_check.py without_physics). The
    build's answer and the Install window's build state both carry it, so the two agree."""
    try:
        paths.tools_on_path()
        import physics_check as PC
        return PC.without_physics(warnings, frozen=paths.FROZEN)
    except Exception:                                   # noqa: BLE001 (then the page shows the warning as it is)
        traceback.print_exc()
        return None


def prior_stats(d):
    """stats.json of the level's previous build (read before the builder replaces it), or None."""
    try:
        st = read_json(d / "build" / "stats.json")
        return st if isinstance(st, dict) else None
    except Exception:                                   # noqa: BLE001 (no build yet, or one the estimate cannot read)
        return None


@app.get("/api/build/progress")
def build_progress():
    """How far the running build is (progress_view), or running false when no build runs; cancelling true once it has
    been cancelled (cancel_build), with the step CANCELLING. quiet: the seconds since the running build last gave a
    sign of life (an event or a log line of the builder; null when no build runs), so the page can tell a build in a
    long step, which the server knows is running, from a server that does not answer. This answer never waits on the
    build: it takes progress_lock only, which the builder's events hold for moments (the builder's long compiled
    steps let other threads run: tools/pour.py and tools/settle.py, nogil). With no build running, last says how the last build
    request since the editor started ended: its level and whether it was cancelled (null when there was none), so a
    page that followed a build without having sent its request (the player page after a reload) can tell a cancelled
    build from a finished one. Changes nothing but the record's highest share done so far, so the share shown never
    goes back."""
    with progress_lock:
        rec = None
        if PROGRESS:
            rec = dict(PROGRESS, stages=list(PROGRESS["stages"]),
                       phys=dict(PROGRESS["phys"]) if PROGRESS.get("phys") else None)
    if rec is None:                                     # last: how the last build request ended (level_build)
        r = jsonify(running=False, level=None, elapsed=0.0, estimate=None, remaining=None, fraction=None, basis=None,
                    planned=None, step="", line="", early=False, cancelling=False, quiet=None, last=last_build)
    else:
        t = time.time()
        v = progress_view(rec, t)
        v["quiet"] = round(max(0.0, t - float(rec.get("alive") or rec["started"])), 1)
        if v["fraction"] is not None:                   # the share done never goes back (a plan made again, a slow
            with progress_lock:                         # physics tile): the most shown so far for this build
                if PROGRESS.get("started") == rec["started"]:
                    PROGRESS["shown"] = v["fraction"] = max(PROGRESS.get("shown") or 0.0, v["fraction"])
        if rec.get("cancelling"):                       # cancelled (cancel_build): it stops at its next safe point
            v["step"] = CANCELLING
        r = jsonify(running=True, level=rec["level"], line=rec.get("line", ""), cancelling=bool(rec.get("cancelling")), **v)
    r.headers["Cache-Control"] = "no-store"
    return r


@app.post("/api/levels/<name>/build")
def level_build(name):
    """Build the level into levels/<name>/build/ with tools/build_level.py, in this process. Also writes the builder's
    inputs to build_input/ for reference. Returns the build summary, failed checks and warnings. One build at a time:
    the lock is taken before anything of the level is written, so a second request cannot touch a running build."""
    global building_level, build_stop, last_build
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    if no_new_builds:                                   # the app's window is closing (refuse_builds)
        abort(503, no_new_builds)
    if not build_lock.acquire(blocking=False):
        abort(409, f"this level is already being built" if building_level == name else f"a build is already running (level {building_level})")
    if no_new_builds:                                   # (asked again with the lock: refuse_builds came meanwhile)
        build_lock.release()
        abort(503, no_new_builds)
    building_level, build_stop = name, threading.Event()
    progress_begin(name)
    ended = dict(level=name, cancelled=False)
    try:
        return run_build(name, d, build_stop, ended)
    finally:
        last_build = ended                              # before the progress says that no build runs
        progress_end()
        building_level = build_stop = None
        build_lock.release()


CLOSING = "The app is closing, so no build was started."


def refuse_builds(why=CLOSING):
    """From now on no build is started: a build request answers 503 with why. For the app while its window closes
    (packaging/windows/app.py stop_build_then_close), so that no build starts in the moment between the cancelled
    build stopping and the window closing. A build that runs is not touched (cancel_build stops it). why None lets
    builds start again."""
    global no_new_builds
    no_new_builds = why


CANCELLING = "Cancelling the build"


def cancel_build(level=None):
    """Cancel the running build, or only level's: the builder stops at its next safe point (between the steps of each
    stage, seconds apart at most, and every quarter of a second while the physics' areas run, whose processes then end
    at once; tools/build_level.py build cancel), leaves the level's previous build and its record as they were
    (run_build), and its build request answers cancelled. Returns the name of the level whose build is being
    cancelled, or None when no such build runs. The Build window's and the player page's Cancel (POST
    /api/build/cancel), and the app (Windows or Mac) when its window is closed during a build."""
    stop, name = build_stop, building_level
    if stop is None or name is None or (level is not None and level != name):
        return None
    stop.set()
    with progress_lock:
        if PROGRESS.get("level") == name:
            PROGRESS["cancelling"] = True
    print(f"[build {name}] cancelled; it stops at its next safe point", flush=True)
    return name


@app.post("/api/build/cancel")
def build_cancel():
    """Cancel the running build (cancel_build). Body {"level": name}, optional: only that level's build, so a page that
    shows an old build cannot cancel a newer one. Answers cancelling true and the level, or cancelling false when no
    such build runs (it may just have finished: its own request then answers as usual). Nothing to confirm: Build again
    brings back all a cancelled build had done, and the physics' saved results stay."""
    want = (request.get_json(silent=True) or {}).get("level")
    if want is not None and not isinstance(want, str):
        abort(400, "level: the name of the level whose build to cancel")
    name = cancel_build(want)
    return jsonify(cancelling=name is not None, level=name if name is not None else building_level)


def run_build(name, d, stop=None, ended=None):
    """The build of level name in folder d (level_build holds the lock). stop: a threading.Event that cancels it
    (cancel_build): the level's build/ is then left as it was by the builder, and build_input/ (the record that says
    whether that build is installable, and the inputs it was built from) is put back as it was before this build
    (restore_after_cancel, which never leaves the record saying that a build runs). ended, optional: a dict whose
    "cancelled" is set when the build was cancelled (level_build's last_build)."""
    b = base()
    doc, sculpt, pour = compose.load_level(d)
    try:                                                # the Build window's estimate (GET /api/build/progress)
        engine = physics_engine(doc)
        area = compose.physics_area(d) if engine is not None else None
        share = float(pour[area].sum() / pour.sum()) if area is not None and pour is not None and pour.sum() > 0 else 1.0
        progress_plan(build_plan(prior_stats(d), float(pour.sum()) if pour is not None else 0.0, engine is not None,
                                 engine=engine, physics_share=share))
    except Exception:                                   # noqa: BLE001 (an estimate never stops a build)
        pass
    if compose.base_problem(doc, b):                    # the builder refuses it with the reason; nothing to compose
        bp = None
        H, st = b.H0.astype(np.float32), {"pads": {}}
    else:
        bp = compose.base_place(doc, b)
        H, st = compose.compose_heightmap(doc, sculpt=sculpt, base=b, stages=True)
    if pour is None:
        pour = np.zeros((N, N), np.float32)
    out = d / "build_input"
    before = {f.name: f.read_bytes() for f in out.iterdir() if f.is_file()} if out.is_dir() else None   # (cancel)
    out.mkdir(parents=True, exist_ok=True)
    write_atomic(out / "level.json", json.dumps(doc, indent=1))
    write_atomic(out / "height.f32", H.astype("<f4").tobytes())
    write_atomic(out / "pour.f32", pour.astype("<f4").tobytes())
    e = b.meta["economy"]
    report = dict(
        level=name, written=now(), grid=b.meta["grid"],
        files=dict(height="height.f32 (final composed ground, m)", pour="pour.f32 (loose pieces per cell)", level="level.json"),
        height_range=[float(H.min()), float(H.max())],
        max_change_from_original=float(np.abs(H - b.H0).max()),
        pour_pieces=float(pour.sum()), loose_budget=e["loose_pieces"],
        pad_heights=dict(st["pads"]),
        moved=[oid for oid, p in (doc.get("objects") or {}).items() if oid in b.objects and (
            abs(p.get("x", 0) - b.objects[oid]["x"]) > 1e-3 or abs(p.get("z", 0) - b.objects[oid]["z"]) > 1e-3
            or abs(p.get("yaw", 0) - b.objects[oid]["yaw"]) > 1e-3)],
        base=None if bp is None else dict(x=bp.x, z=bp.z, lift=bp.lift, moved=bp.moved, changed=bp.changed),
    )
    write_atomic(out / "report.json", json.dumps(report, indent=1))
    build_dir = d / "build"
    fingerprint = source_fingerprint(d)
    # The record of the last build attempt. It says "not built" while the build runs (and stays so if the process
    # dies), and is rewritten last, after the builder has swapped a complete build into build/ (or left the
    # previous build untouched after a crash). Only a record with built=True makes a build installable.
    import foundations as FN
    record = lambda **kw: write_atomic(out / "built_from.json", json.dumps(dict(dict(source=fingerprint, built=False, fails=[], warnings=[],
                                                                                    time=now(), footing_rule=FN.FOOTING_RULE,
                                                                                    terrain_rule=compose.TERRAIN_RULE,
                                                                                    scrap_rule=FN.SCRAP_RULE), **kw), indent=1))
    record(state="building")
    try:
        paths.tools_on_path()
        import build_level
        def log(m):
            print(f"[build {name}] {m}", flush=True)
            progress_line(m)
        r = build_level.build(d, build_dir, data_dir=paths.game_data_dir(), pristine_dir=paths.pristine_dir(),
                              log=log, progress=progress_event, cancel=stop.is_set if stop is not None else None)
    except Exception as ex:                             # noqa: BLE001 (the builder returns its own crashes; this is a fault around it)
        traceback.print_exc()                           # the detail is in the log (and the record), never in the reply
        record(crashed=True, fails=[build_fault()], error=f"the builder could not start: {type(ex).__name__}: {ex}")
        return build_fault_reply()
    if r.get("cancelled"):                              # build/ untouched: build_input/ as it was, its record last
        if ended is not None:
            ended["cancelled"] = True
        trouble = restore_after_cancel(name, out, before)
        left = r.get("leftover")
        if left:
            left = paths.display(Path(left))
        # leftover: the builder's work folder that could not be removed (where it is); restore_problem: build_input/
        # could not be put back as it was (what the page says about it). Neither makes the cancel an error.
        return jsonify(ok=False, built=False, cancelled=True, fails=[], warnings=[], leftover=left or None,
                       restore_problem=trouble,
                       message=cancelled_message(trouble, left))
    if r.get("crashed") and r.get("unexpected"):        # an exception the builder has no plain words for (it logged it)
        record(crashed=True, fails=[build_fault()], error=r.get("error"))
        return build_fault_reply()
    if r.get("crashed"):                                # previous build files untouched; this record says it failed
        record(crashed=True, fails=list(r["fails"]), error=r.get("error"))
        return jsonify(ok=False, built=False, crashed=True, error=f"builder crashed: {r.get('error')}",
                       message=r["fails"][0], fails=r["fails"], warnings=[]), 500
    record(built=bool(r["ok"]), fails=list(r["fails"]), warnings=list(r["warnings"]))
    st = r["stats"]
    return jsonify(ok=True, connected=True, built=r["ok"], fails=r["fails"], warnings=r["warnings"],
                   without_physics=without_physics(r["warnings"]),
                   written=paths.display(build_dir), files=sorted(p.name for p in build_dir.iterdir()) if build_dir.exists() else [],
                   preview=(build_dir / "preview.png").exists(), summary=build_summary(st), report=report)


def log_place():
    """Where the user can read what the editor printed: the packaged apps send it to logs/app.log in their data folder
    (packaging/windows/app.py LogFile, also the Mac app's); run from source, it goes to the terminal the editor runs in."""
    folder = getattr(sys.stdout, "folder", None)
    if type(sys.stdout).__name__ == "LogFile" and folder is not None:
        return f"the editor's log, {paths.display(Path(folder) / 'app.log')}"
    return "the terminal window the editor runs in"


def build_fault():
    """The line a build that stopped on an unexpected error shows (the reply, the Build window and the build record):
    the editor's own words and where the details are, never the exception's text."""
    return ("The build stopped on an unexpected error in the editor. Nothing was written, and the previous build is "
            f"unchanged. Build again; if it happens again, report it with the details in {log_place()}.")


BUILD_FAULT_ERROR = "builder crashed: an unexpected error (the details are in the editor's log)"


def build_fault_reply():
    msg = build_fault()
    return jsonify(ok=False, built=False, crashed=True, error=BUILD_FAULT_ERROR, message=msg, fails=[msg], warnings=[]), 500


RESTORE_KEPT = ("The editor could not put back all of the files it keeps about the level's last build "
                "(another program may hold one open, or the disk is full). The last build itself is as it was.")
RESTORE_AGAIN = ("The editor could not put back the files it keeps about the level's last build "
                 "(another program may hold one open, or the disk is full), so it no longer knows whether that build "
                 "can be installed. Build the level again before installing it.")
NOT_RESTORED = "a build was cancelled and the record of the build before it could not be put back; build the level again"


def cancelled_message(trouble, leftover):
    """The cancelled build's message for the pages: what came of it, in plain words."""
    m = "The build was cancelled. " + (trouble or "The level's last build is as it was.")
    if leftover:
        m += f" The build's work folder could not be removed and is still there: {leftover}. The next build of this level removes it."
    return m


def restore_after_cancel(name, out, before):
    """After a cancelled build: build_input/ (folder out) as it was before the build (restore_folder). Returns None
    when it is, else what the page says about it. It never raises and never leaves the record (built_from.json)
    saying that a build runs: when the folder cannot be put back whole (a file held open, a full disk), the record
    alone is put back as it was, since it is what decides whether the level's last build can be installed
    (RESTORE_KEPT); when that cannot be done either, or there was no record, the record is marked interrupted, as at
    a start after a build that was cut off (interrupted_record), or removed (RESTORE_AGAIN). The cancelled build is in
    no case shown as built: its files were never moved into build/."""
    try:
        restore_folder(out, before)
        return None
    except Exception as ex:                             # noqa: BLE001 (said to the page; the cancel stays a cancel)
        traceback.print_exc()
        print(f"[build {name}] cancelled, but build_input could not be put back as it was: {type(ex).__name__}: {ex}", flush=True)
    bf = out / "built_from.json"
    prev = (before or {}).get("built_from.json")
    if prev is not None:
        try:
            write_atomic(bf, prev)
            return RESTORE_KEPT
        except Exception as ex:                         # noqa: BLE001
            print(f"[build {name}] the previous build record could not be written back: {type(ex).__name__}: {ex}", flush=True)
    for put in (lambda: write_atomic(bf, interrupted_record(record_of(prev), NOT_RESTORED)), lambda: bf.unlink(missing_ok=True)):
        try:
            put()
            break
        except Exception as ex:                         # noqa: BLE001
            print(f"[build {name}] the build record could not be changed: {type(ex).__name__}: {ex}", flush=True)
    else:                                               # nothing can be written there: the next start marks it
        print(f"[build {name}] the build record still says a build runs; the editor marks it interrupted at its next start", flush=True)
    return RESTORE_AGAIN


def record_of(raw):
    """A build record's bytes as a dict ({} when there are none or they cannot be read)."""
    try:
        meta = json.loads(raw) if raw is not None else {}
        return meta if isinstance(meta, dict) else {}
    except Exception:                                   # noqa: BLE001
        return {}


def restore_folder(folder, before):
    """Put a folder's files back as they were (before: {name: bytes}, None: there was no folder), each whole, the
    build record (built_from.json) last: a cancelled build's inputs and record go, the previous build's come back."""
    if before is None:
        shutil.rmtree(folder, ignore_errors=True)
        return
    for f in folder.iterdir():
        if f.is_file() and f.name not in before:
            f.unlink(missing_ok=True)
    for n in sorted(before, key=lambda n: n == "built_from.json"):
        write_atomic(folder / n, before[n])


def build_summary(st):
    """The numbers the build panel shows, from build_level's stats."""
    pick = ("foundation", "unchanged", "identical_to_pristine", "seconds", "terrain", "terrain_old_relief", "cliffs_removed", "buildings", "scrap", "pour", "grid_fidelity",
            "pieces", "under_terrain", "floating_replay", "physics", "physics_area", "settle", "obstacle_overlap_max_m", "keepout_violations", "outside_region",
            "ground_contact_placed_buildings", "buried_buildings", "no_contact_buildings", "stay_put", "conform", "cranes", "added_cranes", "parity",
            "game_build", "unplaced", "level_contents", "removed_pieces", "switched_off", "riders", "unsupported_in_changed_area",
            "base")
    out = {k: st[k] for k in pick if k in st}
    if "objects" in st:
        out["objects"] = st["objects"]
    return out


def source_fingerprint(d):
    """Hash of what a build is made from: the saved level document (without its timestamps), its two grids, and its
    physics area when one is painted (an unpainted one builds as none, so it leaves the hash as it was)."""
    h = hashlib.sha256()
    doc = read_json(d / "level.json")
    for k in ("modified", "created", "name"):
        doc.pop(k, None)
    h.update(json.dumps(doc, sort_keys=True).encode())
    for f in ("sculpt.f32", "pour.f32"):
        h.update(b"|" + ((d / f).read_bytes() if (d / f).exists() else b""))
    p = d / compose.PHYSICS_AREA_FILE
    if p.exists():
        raw = p.read_bytes()
        a = np.frombuffer(raw[:len(raw) // 4 * 4], "<f4")
        if len(raw) != GRID_BYTES or not np.isfinite(a).all() or (a >= compose.PHYSICS_PAINTED).any():
            h.update(b"|physics|" + raw)
    return h.hexdigest()


def no_foundations(stats):
    """A build's stats say it put no building on a foundation (so no footing rule could have changed it)."""
    n = (stats.get("buildings") or {}).get("placed_with_foundation") if isinstance(stats, dict) else None
    return isinstance(n, int) and n == 0


def scrap_rule_matters(st):
    """Whether the scrap rule can have changed a build: its stats say it poured scrap, a relic or a safe, carried loose
    scrap on a moved building (riders_travelling: rule 4 brings those to rest too), placed a safe on a building or a
    crane (an object row "on ...": rule 4 brings it to rest too), or seated a puzzle terminal on the ground (an object
    row that says so: "seated", or "ground" as older editors wrote it). A build whose stats say none of that, or that
    the level was unchanged, placed nothing the rule decides. Unknown counts as mattering (the safe side: the note
    shows)."""
    if not isinstance(st, dict) or not st:
        return True
    if st.get("unchanged") is True:
        return False
    try:
        poured = int(st["scrap"]["poured"]) + int(st["pour"]["relics_poured"]) + int(st["pour"]["safes_poured"])
        poured += int(st["scrap"].get("riders_travelling") or 0)
    except (KeyError, TypeError, ValueError, AttributeError):
        return True
    rows = [r for r in (st.get("objects") or {}).get("rows") or [] if isinstance(r, dict)]
    placed = [str(r.get("placed", "")) for r in rows]
    seated = any(t.startswith(("ground", "poured with the scrap")) or "seated" in t for t in placed)   # (editors
    # 1.1.0 and 1.0.1 wrote a terminal on the ground as "ground (left its building)")
    on_host = any(str(r.get("id", "")).startswith("safe:") and str(r.get("placed", "")).startswith("on ") for r in rows)
    return poured > 0 or seated or on_host


def terrain_rule_matters(b, st):
    """Whether a build's ground depends on the terrain rule: made from generated terrain that smooths the old relief
    (its stats say so; older builds: the level it was built from, level_used.json). The original terrain and
    old_relief "keep" are the same under every rule. Unknown counts as mattering (the safe side: build again)."""
    if isinstance(st, dict) and "terrain_generated" in st:
        return bool(st["terrain_generated"]) and st.get("terrain_old_relief", "smooth") != "keep"
    try:
        p = compose.terrain_params(read_json(b / "level_used.json"))
        return p["mode"] == "generated" and p["old_relief"] != "keep"
    except Exception:
        return True


def older_note(same_ground, same_scrap):
    """The Install window's note on a build made under an older footing or terrain rule (same_ground False) or an
    older scrap rule (same_scrap False): what the editor has changed since, and that building again uses it."""
    uses = ([] if same_ground else ["the current foundation and ground rules"]) + ([] if same_scrap else ["the current scrap placement"])
    return ("This build was made by an older version of the editor" + ("" if same_scrap else ", which placed loose scrap and objects in the build differently")
            + ". Building it again would use " + " and ".join(uses) + ".")


def build_info(name):
    """Whether a level has a build, and whether it is up to date with the saved level. A build made under an older
    footing rule (foundations.FOOTING_RULE; records without one are rule 1) stays up to date and installable;
    older_rule says so and older_note gives the page a sentence to show, unless the rule could not change it: its stats say it put no building on a foundation (buildings
    placed_with_foundation 0), so every building and its ground stayed as shipped under either rule. The same for
    the terrain rule (compose.TERRAIN_RULE; records without one are rule 1): only builds of generated terrain that
    smooths the old relief can differ, so builds of the original terrain, or with old_relief "keep", are never
    marked for it. The same for the scrap rule (foundations.SCRAP_RULE; records without one are rule 1), for builds
    that poured scrap, a relic or a safe or seated a puzzle terminal (scrap_rule_matters): the note then says that
    building again uses the current scrap placement. A build made for another game
    version (its stats game_build differs from the original files the editor uses now) is not installable:
    other_game_version and other_game_reason say why."""
    import foundations as FN
    d = level_dir(name)
    b, bf = d / "build", d / "build_input" / "built_from.json"
    info = dict(level=name, exists=all((b / f).exists() for f in installer.FILES), up_to_date=False, built_at=None,
                built=None, fails=[], warnings=[], folder=paths.display(b), installable=False, crashed=False, state=None,
                older_rule=False, older_note=None, other_game_version=False, other_game_reason=None,
                without_physics=None)
    if bf.exists() and (d / "level.json").exists():
        try:
            meta = read_json(bf)
            try:
                st = read_json(b / "stats.json") if (b / "stats.json").exists() else {}
            except Exception:
                st = {}
            same_ground = ((meta.get("footing_rule", 1) == FN.FOOTING_RULE or no_foundations(st))
                           and (meta.get("terrain_rule", 1) == compose.TERRAIN_RULE or not terrain_rule_matters(b, st)))
            same_scrap = meta.get("scrap_rule", 1) == FN.SCRAP_RULE or not scrap_rule_matters(st)
            same_rule = same_ground and same_scrap
            info.update(built_at=meta.get("time"), built=meta.get("built"), fails=meta.get("fails", []), warnings=meta.get("warnings", []),
                        crashed=bool(meta.get("crashed")), interrupted=bool(meta.get("interrupted")), state=meta.get("state"),
                        older_rule=not same_rule, without_physics=without_physics(meta.get("warnings", [])),
                        up_to_date=meta.get("source") == source_fingerprint(d) and not meta.get("crashed")
                        and not meta.get("interrupted") and meta.get("state") != "building")
            info["installable"] = info["exists"] and meta.get("built") is True and not info["crashed"]
            made_for = (st.get("stats") or st).get("game_build") if isinstance(st, dict) else None
            now = paths.pristine_key()                     # the game version of the originals (installer.install's check)
            if made_for and now and made_for != now:
                info.update(installable=False, other_game_version=True, other_game_reason=(
                    f"This build was made for {paths.build_label(made_for)}, but the game is now {paths.build_label(now)}. "
                    "Carry the level over to this version of the game and build it again."))
            if not same_rule:
                info["older_note"] = older_note(same_ground, same_scrap)
            if st:                                         # crane rows and object rows, to explain the checks in plain words
                info["summary"] = {k: st[k] for k in ("cranes", "objects", "buried_buildings", "no_contact_buildings", "base") if k in st}
        except Exception:
            pass
    elif info["exists"]:                                # no record of how it was built (old editor, or interrupted)
        info["built_at"] = datetime.datetime.fromtimestamp((b / "level2").stat().st_mtime).isoformat(timespec="seconds")
        info["fails"] = ["there is no record that this build finished and passed its checks; build the level again"]
    if info["exists"] and not info["installable"] and not info["fails"] and not info["other_game_version"]:
        info["fails"] = ["the last build did not finish; build the level again"]
    return info


# ---------------------------------------------------------------- install into the game

_game_update_seen = {}


def game_update(gdir, pdir):
    """The builder's "SCRAPSCRAP has been updated ..." message when Steam has updated the game past the editor's
    original files (gamefiles.check_game_version), else None. Read again only when the game file changes."""
    import gamefiles
    try:
        st = (Path(gdir) / "globalgamemanagers.assets").stat()
        key = (str(gdir), st.st_mtime_ns, st.st_size, gamefiles.pristine_build(pdir))
    except OSError:
        key = (str(gdir), None, None, None)
    if key not in _game_update_seen:
        try:
            gamefiles.check_game_version(gdir, key[3])
            _game_update_seen[key] = None
        except ValueError as e:
            _game_update_seen[key] = str(e)
        except Exception:                                  # unreadable: the build and install checks report it
            _game_update_seen[key] = None
    return _game_update_seen[key]


@app.get("/api/install/status")
def install_status():
    """What the game holds now, whether the game runs, the backup state, the given level's build and a running job."""
    gdir = paths.game_data_dir()
    out = dict(game_dir=paths.display(gdir), game_dir_ok=gdir.is_dir(), job=installer.job())
    try:
        out["running"] = installer.game_running()
    except Exception as e:
        out["running"] = None
        out["running_error"] = str(e)
    pdir = paths.pristine_dir()
    out["backup"] = dict(folder=paths.display(pdir), exists=(pdir / installer.SUMS).exists())
    if out["backup"]["exists"]:                         # which shipped build the backup holds (from its SHA256SUMS)
        import gamefiles
        info = paths.build_info(gamefiles.pristine_build(pdir))
        out["backup"]["build"] = f"{info['label']} build {info['steam_build']}" if info["steam_build"] else info["label"]
    out["game_platform"] = paths.game_platform(gdir)
    out["game_build"] = current_game()
    out["level_game_field"] = LEVEL_GAME_FIELD
    out["game_update"] = game_update(gdir, pdir) if out["backup"]["exists"] and out["game_dir_ok"] else None
    import gamesetup                                    # can the editor set itself up for the installed game version?
    out.update(gamesetup.status(gdir, pdir) if out["game_update"] else dict(update_ready=False, update_build=None, update_problem=None))
    busy = out["job"] and out["job"]["state"] == "running"
    out["installed"] = dict(kind="busy", label="an install or restore is running") if busy else installer.installed()
    name = request.args.get("level")
    if name:
        out["build"] = build_info(name)
    return jsonify(out)


@app.post("/api/install")
def install_start():
    name = (request.get_json(force=True) or {}).get("level", "")
    info = build_info(name)
    if not info["exists"]:
        abort(409, f"level {name} has no build yet")
    if info["other_game_version"]:                      # made for another game version: refused before anything runs
        abort(409, info["other_game_reason"])
    if not info["installable"]:                         # failed checks, a crash, or no record of a finished build
        abort(409, f"the build of level {name} cannot be installed: {'; '.join(info['fails'][:2]) or 'it did not pass its checks'}. "
                   "Build the level again and fix the problems it reports.")
    if not info["up_to_date"]:                          # only a build made from the level as it is saved now
        abort(409, f"the build of level {name} is older than the saved level; build it again")
    try:
        job = installer.start("install", level_dir(name) / "build", label=f"level {name}",
                              meta=dict(level=name, up_to_date=info["up_to_date"], built_at=info["built_at"]))
    except installer.InstallError as e:
        abort(409, str(e))
    return jsonify(ok=True, job=job)


@app.post("/api/restore")
def restore_start():
    try:
        job = installer.start("restore")
    except installer.InstallError as e:
        abort(409, str(e))
    return jsonify(ok=True, job=job)


def _setup_busy():
    if build_lock.locked():
        return "a level is being built; wait until it has finished"
    j = installer.job()
    if j and j.get("state") == "running":
        return "an install or restore is running; wait until it has finished"
    return None


@app.post("/api/game/setup")
def game_setup_start():
    """Set the editor up for the installed game version (editor/gamesetup.py): back up its files, self-check them,
    switch to them and read the base data. Poll GET /api/game/setup/job."""
    import gamesetup
    try:
        return jsonify(ok=True, job=gamesetup.start(_game_setup_export, busy=_setup_busy))
    except ValueError as e:
        abort(409, str(e))


def _game_setup_export():
    export()
    _game_update_seen.clear()


@app.post("/api/game/start")
def game_start():
    """Ask Steam to start the game (editor/gamestart.py), for the Start SCRAPSCRAP button shown once a level is in the
    game. Takes no input: the one address it opens is fixed in gamestart.py, and a request that sends anything is
    refused. Not started while the game runs or an install or restore runs. Replies {"state", "detail"}."""
    import gamestart
    if request.args or request.get_json(silent=True) or (request.get_data() or b"").strip() not in (b"", b"{}"):
        abort(400, "this request takes no input")

    def busy():
        j = installer.job()
        return bool(j and j.get("state") == "running")
    out = gamestart.start(running=installer.game_running, busy=busy)
    print(f"start the game: {out['state']}" + (f" ({out['detail']})" if out["detail"] else ""), flush=True)
    return jsonify(ok=out["state"] == "asked", **out)


@app.get("/api/game/setup/job")
def game_setup_job():
    import gamesetup
    return jsonify(job=gamesetup.job())


@app.get("/api/install/job")
def install_job():
    return jsonify(job=installer.job())


@app.get("/api/levels/<name>/build/preview.png")
def level_build_preview(name):
    d = level_dir(name) / "build"
    if not (d / "preview.png").exists():
        abort(404)
    return send_from_directory(d, "preview.png", max_age=0)


@app.get("/api/levels/<name>/build/cliffs")
def level_build_cliffs(name):
    """What the level's last build did with each original cliff (stats.json "cliffs"), for the Cliffs layer.
    cliffs is null when there is no build, or the build is older than the per-cliff record."""
    info, cliffs = build_info(name), None
    st = level_dir(name) / "build" / "stats.json"
    if info["exists"] and st.exists():
        try:
            rows = read_json(st).get("cliffs")
            if isinstance(rows, list):
                cliffs = [{k: c.get(k) for k in ("name", "action", "dy")} for c in rows if isinstance(c, dict)]
        except Exception:
            pass
    return jsonify(built_at=info["built_at"], up_to_date=info["up_to_date"], cliffs=cliffs)


# ---------------------------------------------------------------- world files (.scrapworld, level source only)

def local_build():
    return worldfile.pristine_hashes(paths.pristine_dir())


def world_upload():
    n = request.content_length
    if n is None or n <= 0:
        abort(400, "no world file received")
    if n > worldfile.MAX_FILE:
        abort(400, f"world file is larger than {worldfile.MAX_FILE >> 20} MB")
    data = request.stream.read(worldfile.MAX_FILE + 1)
    if len(data) > worldfile.MAX_FILE:
        abort(400, "world file is too large")
    return read_world_bytes(data)


def read_world_bytes(data):
    """A world file's bytes checked and read (worldfile.read_world), or a 400 that says why it is not imported."""
    try:
        return worldfile.read_world(data, base(), local_build())
    except worldfile.WorldError as e:
        abort(400, f"Not imported: {e}")


@app.post("/api/levels/<name>/world")
def level_world_export(name):
    """The saved level as a .scrapworld file (source only), sent as a download."""
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    author = (request.get_json(silent=True) or {}).get("author", "")
    doc, sculpt, pour = compose.load_level(d)
    if pour is None:
        abort(400, "level has no scrap grid (pour.f32)")
    try:
        data = worldfile.export_world(doc, sculpt, pour, base(), author=author if isinstance(author, str) else "",
                                      game_build=local_build(), area=worldfile.level_area(d))
    except worldfile.WorldError as e:
        abort(400, f"Cannot export: {e}")
    return Response(data, mimetype="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}{worldfile.EXT}"', "Cache-Control": "no-store"})


@app.post("/api/world/inspect")
def world_inspect():
    """Check a world file and describe it for the confirmation dialog. Writes nothing."""
    import base64
    r = world_upload()
    exists = level_taken
    return jsonify(ok=True, world=r["world"], counts=r["counts"], warnings=r["warnings"],
                   name=worldfile.free_name(r["world"]["name"], exists),
                   preview="data:image/png;base64," + base64.b64encode(r["preview"]).decode("ascii"))


@app.post("/api/world/import")
def world_import():
    """Check a world file again and write it as a new level. An existing level is never replaced: the name gets
    a -2, -3 ... suffix instead."""
    r = world_upload()
    return import_world(r, request.args.get("name") or r["world"]["name"])


def import_world(r, wanted, created=None):
    """Write a world file read by read_world_bytes as a new level named wanted, or wanted-2, -3 ... if that exists.
    created: the new level's creation time when the file holds none (default: now)."""
    if created and not r["level"].get("created"):
        r = dict(r, level=dict(r["level"], created=created))
    with lock:
        exists = level_taken
        name = worldfile.free_name(wanted, exists)
        worldfile.write_level(level_dir(name), r, name, stamp=now())
    return jsonify(ok=True, name=name, warnings=r["warnings"])


# ---------------------------------------------------------------- example levels (levels/examples/*.scrapworld)

EXAMPLE_ORDER = ("blank-map", "four-piles", "seven-cranes", "compass-test", "scrap-scrap-welcome")     # listed first, in this order; any other example after, by name
# Examples an earlier release shipped and this one does not, by file name and the SHA-256 of the file as shipped. A user
# who unpacks a new release over an old folder keeps them; a file that is still byte for byte the old example is left
# out of the list (never deleted). A file of that name with any other content is listed as usual.
RETIRED_EXAMPLES = {
    "demo.scrapworld": "b882bf0ecef484247734bbf37be5d53cbcd288272d86a53c4fe2a8fb9ce6cbb8",        # 1.0.0
    "six-cranes.scrapworld": "95d85a5fe2c61918f92e3d27baaebaac38792a8a6c009581096d2f3713a8a975",  # 1.0.1 and 1.1.0
}
# The creation time each example's level.json held up to 1.2.0. A level imported from an example keeps the example's
# creation time, which is how the Examples window knows it (example_level). Exported files hold no times since 1.3.0, so
# an example's time comes from here, and an example imported now gets the same time as one imported before.
EXAMPLE_CREATED = {"blank-map": "2026-12-11T20:51:24", "four-piles": "2026-12-11T20:51:58",
                   "seven-cranes": "2026-12-09T20:40:08", "compass-test": "2026-12-14T16:30:00",
                   "scrap-scrap-welcome": "2026-12-19T14:31:13"}
_example_cache = {}
_retired_cache = {}


def examples_dir():
    """The example levels shipped with the editor: levels/examples next to the editor folder (beside the static files
    when packaged), whatever levels folder the settings name."""
    return paths.BUNDLE_DIR.parent / "levels" / "examples"


def example_info(f, b):
    """{name, description, created, preview, pieces, maker} of one example world file, read through worldfile.read_world (it has no
    cheaper header read); preview: the file's own preview picture (its preview.png, checked and re-encoded by
    read_world, as the import window shows it), PNG bytes; pieces: its scrap grid's total; maker: its author, or "". created: the file's own (files up to 1.2.0), else EXAMPLE_CREATED's, else None. Cached on the
    file's size and time and the base data folder. Raises if the file cannot be read."""
    st = f.stat()
    key = (f.name, st.st_size, st.st_mtime_ns, str(paths.base_dir()))
    if key not in _example_cache:
        if st.st_size > worldfile.MAX_FILE:
            raise worldfile.WorldError("file is too large")
        r = worldfile.read_world(f.read_bytes(), b, {})
        notes = " ".join(r["world"]["notes"].split())
        if not notes:                                   # no notes in the file: say what it holds
            c = r["counts"]
            notes = (f"Has {c['added_cranes']} added cranes, {c['moved_objects']} moved objects, {c['roads']} roads and "
                     f"{c['pieces']:,} pieces of scrap.")
        name = worldfile.safe_name(r["world"]["name"])
        _example_cache[key] = dict(name=name, description=notes, preview=r.get("preview"),
                                   pieces=int(round(float(r["pour"].sum()))), maker=str(r["world"].get("author") or ""),
                                   created=r["level"].get("created") or EXAMPLE_CREATED.get(name))
    return _example_cache[key]


def example_retired(f):
    """True if f is a retired example exactly as an earlier release shipped it (RETIRED_EXAMPLES). Cached on the file's
    size and time."""
    want = RETIRED_EXAMPLES.get(f.name)
    if want is None:
        return False
    st = f.stat()
    key = (f.name, st.st_size, st.st_mtime_ns)
    if key not in _retired_cache:
        _retired_cache[key] = st.st_size <= worldfile.MAX_FILE and hashlib.sha256(f.read_bytes()).hexdigest() == want
    return _retired_cache[key]


def example_level(info):
    """The existing level made from an example, or None: a level named like the example (or with the -2, -3 ... an
    import adds) whose document keeps the example's creation time. The plain name first, else the latest changed."""
    if not info["created"]:
        return None
    root, name, found = paths.levels_dir(), info["name"], []
    if not root.is_dir():
        return None
    for d in root.iterdir():
        if d.name != name and not re.fullmatch(re.escape(name) + r"-[0-9]+", d.name):
            continue
        try:
            doc = read_json(d / "level.json")
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and doc.get("created") == info["created"]:
            found.append((d.name != name, "" if d.name == name else str(doc.get("modified") or ""), d.name))
    if not found:
        return None
    plain = [f for f in found if not f[0]]
    return plain[0][2] if plain else max(found, key=lambda f: f[1])[2]


def example_entries():
    """The readable example world files as [{file, name, description, already}], in EXAMPLE_ORDER. A file that cannot
    be read is left out, and so is a retired example left over from an earlier release (example_retired)."""
    folder, b, out = examples_dir(), base(), []
    files = sorted(folder.glob("*" + worldfile.EXT)) if folder.is_dir() else []
    for f in files:
        try:
            if example_retired(f):
                continue
            info = example_info(f, b)
        except Exception:
            continue
        out.append(dict(file=f.name, name=info["name"], description=info["description"], already=example_level(info)))
    rank = {n: i for i, n in enumerate(EXAMPLE_ORDER)}
    out.sort(key=lambda e: (rank.get(e["name"], len(rank)), e["name"], e["file"]))
    return out


@app.get("/api/examples")
def examples_list():
    return jsonify(example_entries())


@app.post("/api/examples/import")
def examples_import():
    """Import one of the example levels by its file name, exactly as an uploaded world file is imported."""
    f = (request.get_json(silent=True) or {}).get("file")
    if not isinstance(f, str) or not f or "/" in f or "\\" in f or ".." in f:
        abort(400, "Give the file name of an example level, without a folder.")
    listed = next((e["file"] for e in example_entries() if e["file"] == f), None)
    if listed is None:
        abort(400, f"There is no example level called {f[:80]}.")
    path = examples_dir() / listed                      # from the list of shipped examples, never from the request
    try:
        data = path.read_bytes()
    except OSError as e:
        abort(400, f"Not imported: the example cannot be read ({e.strerror or e}).")
    r = read_world_bytes(data)
    return import_world(r, r["world"]["name"], created=example_info(path, base())["created"])


# The welcome level: the shipped example the first-start page offers under "Try a level now" (setup.html), by its file
# name in levels/examples. To offer another level, put its .scrapworld file in levels/examples and name it here. When
# the file is missing or cannot be read, the page offers only "Open the editor".
WELCOME_EXAMPLE = "scrap-scrap-welcome.scrapworld"


@app.get("/api/welcome")
def welcome():
    """The welcome level for the first-start page: available (WELCOME_EXAMPLE is a readable shipped example and the
    editor is set up), file, name (the example's level name), level (the level already imported from it, as the
    Examples window finds it, or None), build (that level's build_info, or None) and preview (the address of its
    picture, GET /api/welcome/preview.png, or None). Reads only; the page imports, builds and installs it with the
    usual routes."""
    out = dict(available=False, file=WELCOME_EXAMPLE, name=None, level=None, build=None, preview=None)
    if setting_up():
        return jsonify(out)
    try:
        e = next((e for e in example_entries() if e["file"] == WELCOME_EXAMPLE), None)
    except Exception:                                   # noqa: BLE001 (no welcome level then, never an error page)
        e = None
    if e:
        out.update(available=True, name=e["name"], level=e["already"], build=build_info(e["already"]) if e["already"] else None,
                   preview="/api/welcome/preview.png" if welcome_preview_bytes() else None)
    r = jsonify(out)
    r.headers["Cache-Control"] = "no-store"
    return r


def welcome_preview_bytes():
    """The welcome example's own preview picture (example_info's, read from the file), or None."""
    f = examples_dir() / WELCOME_EXAMPLE
    try:
        return example_info(f, base()).get("preview") if f.is_file() and not setting_up() else None
    except Exception:                                   # noqa: BLE001 (no picture then)
        return None


@app.get("/api/welcome/preview.png")
def welcome_preview():
    """The welcome level's picture for the first-start page (the example file's preview.png). 404 without one."""
    data = welcome_preview_bytes()
    if not data:
        abort(404)
    return Response(data, mimetype="image/png", headers={"Cache-Control": "no-cache"})


# ---------------------------------------------------------------- the player page (static/play.html, playstore.py)
import playstore  # noqa: E402


def in_game_now():
    """What the game holds now, for the player page: {kind, level (a level of this editor, or None), label}. kind
    "busy" while an install or restore runs; "unknown" when it cannot be told."""
    j = installer.job()
    if j and j.get("state") == "running":
        return dict(kind="busy", level=None, label="an install or restore is running")
    try:
        got = installer.installed()
    except Exception:                                   # noqa: BLE001 (unreadable game folder: the page says nothing)
        return dict(kind="unknown", level=None, label="")
    level = got.get("level") if got.get("kind") == "build" and not got.get("stale") else None
    return dict(kind=got.get("kind"), level=level, label=got.get("label", ""))


def play_status(info, name, in_game):
    """The status the player page shows for a level: "in_game", "ready" (an installable build made from the level as
    it is saved) or "not_built"."""
    if in_game and in_game == name:
        return "in_game"
    return "ready" if info["installable"] and info["up_to_date"] else "not_built"


def example_of_level(name, entries):
    """The shipped example a level was imported from (example_entries' "already"), or None."""
    return next((e for e in entries if e["already"] == name), None)


def safe_entries():
    try:
        return example_entries()
    except Exception:                                   # noqa: BLE001 (no examples then, never an error page)
        return []


def example_counts(file):
    """{pieces, maker, notes} of a shipped example (its world file, read once and cached by example_info)."""
    f = examples_dir() / file
    info = example_info(f, base())
    return dict(pieces=info.get("pieces"), maker=info.get("maker") or "", notes=info["description"])


@app.get("/api/play/levels")
def play_levels():
    """The player page's list "ON THIS PC": every level in the levels folder, then each shipped example not imported
    yet. Each row: id ("level:<name>" or "example:<file>"), kind, name, maker, status (play_status; "not_built" for
    an example), picture (an address, or None), fetched (playstore.fetched), played. Also in_game (in_game_now).
    Reads only."""
    if setting_up():
        abort(503, "The editor is not set up yet.")
    entries, now_in = safe_entries(), in_game_now()
    rows, root = [], paths.levels_dir()
    for d in (sorted(root.iterdir()) if root.is_dir() else []):
        if not listed_level(d) or not (d / "level.json").exists():
            continue
        try:
            info = build_info(d.name)
        except Exception:                               # noqa: BLE001 (a level it cannot read is left out)
            continue
        mark = playstore.read_mark(d)
        ex = example_of_level(d.name, entries)
        has_pic = (d / "build" / "preview.png").exists() or ex is not None
        rows.append(dict(id=f"level:{d.name}", kind="level", name=d.name, maker=(mark or {}).get("maker") or "",
                         status=play_status(info, d.name, now_in["level"]), fetched=playstore.fetched(d, source_fingerprint),
                         played=(mark or {}).get("played"), built_at=info["built_at"] if info["exists"] else None,
                         picture=f"/api/play/levels/{d.name}/picture.png" if has_pic else None))
    rows.sort(key=lambda r: r["name"])                  # in the game first, then the last played, then by name
    rows.sort(key=lambda r: r["played"] or "", reverse=True)
    rows.sort(key=lambda r: r["status"] != "in_game")
    for e in entries:
        if e["already"]:
            continue
        maker = ""
        try:
            maker = example_counts(e["file"])["maker"]
        except Exception:                               # noqa: BLE001
            pass
        rows.append(dict(id=f"example:{e['file']}", kind="example", name=e["name"], maker=maker, status="not_built",
                         fetched=False, played=None, built_at=None, file=e["file"],
                         picture=f"/api/play/examples/{e['file']}/picture.png"))
    r = jsonify(levels=rows, in_game=now_in, keep=playstore.KEEP)
    r.headers["Cache-Control"] = "no-store"
    return r


def build_bytes(d):
    try:
        return sum((d / "build" / f).stat().st_size for f in installer.FILES)
    except OSError:
        return None


@app.get("/api/play/levels/<name>")
def play_level(name):
    """One level for the player page's level page: maker, notes, pieces (its scrap grid's sum), build (exists,
    installable, up_to_date, built_at, bytes on disk), build_seconds (playstore.build_seconds), fetched, status, in_game,
    picture. Reads only; nothing slow (no build estimate is computed)."""
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    doc = read_json(d / "level.json")
    try:
        pieces = int(round(float(np.fromfile(d / "pour.f32", "<f4").sum()))) if (d / "pour.f32").exists() else 0
    except (OSError, ValueError):
        pieces = None
    info, now_in, mark = build_info(name), in_game_now(), playstore.read_mark(d)
    ex = example_of_level(name, safe_entries())
    notes = ((doc.get("settings") or {}).get("notes") or "").strip() or (ex["description"] if ex else "")
    r = jsonify(id=f"level:{name}", kind="level", name=name, maker=(mark or {}).get("maker") or "", notes=notes[:600],
                pieces=pieces, fetched=playstore.fetched(d, source_fingerprint), keep=playstore.KEEP,
                status=play_status(info, name, now_in["level"]), in_game=now_in,
                build=dict(exists=info["exists"], installable=info["installable"], up_to_date=info["up_to_date"],
                           built_at=info["built_at"] if info["exists"] else None, bytes=build_bytes(d) if info["exists"] else None,
                           other_game_version=info["other_game_version"]),
                build_seconds=playstore.build_seconds(d),
                picture=f"/api/play/levels/{name}/picture.png" if (d / "build" / "preview.png").exists() or ex else None)
    r.headers["Cache-Control"] = "no-store"
    return r


def example_entry(file):
    """The listed shipped example whose file name is file (404 without one). Paths are built from its "file", which
    comes from listing the examples folder, never from the request's value."""
    e = next((e for e in safe_entries() if e["file"] == file), None)
    if e is None:
        abort(404)
    return e


@app.get("/api/play/examples/<file>")
def play_example(file):
    """A shipped example for the player page's level page (one not imported yet): name, maker, notes, pieces, and
    "level" when it has been imported meanwhile. Reads only."""
    e = example_entry(file)
    c = example_counts(e["file"])
    r = jsonify(id=f"example:{file}", kind="example", file=file, name=e["name"], level=e["already"], maker=c["maker"],
                notes=c["notes"][:600], pieces=c["pieces"], fetched=False, status="not_built", build=None,
                build_seconds=None, keep=playstore.KEEP, in_game=in_game_now(),
                picture=f"/api/play/examples/{file}/picture.png")
    r.headers["Cache-Control"] = "no-store"
    return r


def png(data):
    if not data:
        abort(404)
    return Response(data, mimetype="image/png", headers={"Cache-Control": "no-cache"})


@app.get("/api/play/examples/<file>/picture.png")
def play_example_picture(file):
    """A shipped example's own picture (its world file's preview.png). 404 without one."""
    e = example_entry(file)
    try:
        return png(example_info(examples_dir() / e["file"], base()).get("preview"))
    except worldfile.WorldError:
        abort(404)


@app.get("/api/play/levels/<name>/picture.png")
def play_level_picture(name):
    """A level's picture: its build's preview.png, else the picture of the shipped example it was imported from. 404
    without one."""
    d = level_dir(name)
    if (d / "build" / "preview.png").exists():
        return send_from_directory(d / "build", "preview.png", max_age=0)
    ex = example_of_level(name, safe_entries()) if (d / "level.json").exists() else None
    return png(example_info(examples_dir() / ex["file"], base()).get("preview") if ex else None)


@app.post("/api/play/import")
def play_import():
    """{"file": example file}: import a shipped example exactly as the Examples window does (examples_import), then
    mark the new level as fetched for playing (playstore.mark_fetched), so the disk rule may remove its build later."""
    r = examples_import()
    name = r.get_json()["name"]
    f = example_entry(request.get_json(silent=True)["file"])["file"]     # listed: examples_import took it
    try:
        maker = example_counts(f)["maker"]
    except Exception:                                   # noqa: BLE001
        maker = ""
    d = level_dir(name)
    playstore.mark_fetched(d, source_fingerprint(d), dict(example=f), maker)
    return jsonify(ok=True, name=name, fetched=True)


@app.post("/api/play/start")
def play_start():
    """{"level": name, "build": bool}: the player page is about to play a level (build it if "build", then put it in
    the game). Stamps the level as played (fetched levels only), and when it builds, applies the editor's disk rule
    (playstore.plan): removes the builds of fetched levels beyond the most recently played ones. Removes nothing while
    a build, an install or a restore runs, or when what the game holds cannot be told. Replies removed, kept and,
    when nothing was removed on purpose, skipped (why)."""
    body = request.get_json(silent=True) or {}
    name = body.get("level")
    if not worldfile.valid_name(name, existing=True) or not (level_dir(name) / "level.json").exists():
        abort(400, "Give the name of a saved level.")
    d = level_dir(name)
    played = playstore.stamp_played(d, source_fingerprint)
    out = dict(ok=True, played=played, removed=[], kept=[], skipped=None)
    if body.get("build") is not True:
        return jsonify(out)
    out.update(prune_builds(name))
    return jsonify(out)


def prune_builds(playing):
    """The disk rule, with the locks: no build may start while builds are removed (build_lock is held), and no install
    or restore may start while they are moved aside (installer's job lock is held for the renames only). What the game
    holds is read first; if an install or restore ran meanwhile, nothing is removed."""
    root = paths.levels_dir()
    before = installer.job()
    if before and before.get("state") == "running":
        return dict(skipped="an install or restore is running")
    now_in = in_game_now()
    if now_in["kind"] in ("busy", "unknown", None):
        return dict(skipped="what the game holds could not be told")
    if not build_lock.acquire(blocking=False):
        return dict(skipped="a build is running")
    aside = []
    try:
        p = playstore.plan(root, playing, now_in["level"], source_fingerprint)
        same = lambda j: tuple((j or {}).get(k) for k in ("started", "label", "kind"))   # noqa: E731
        with installer._job_lock:                      # (private to installer; held only for the renames)
            j = installer._job
            if (j and j.get("state") == "running") or same(j) != same(before):
                return dict(skipped="an install or restore ran meanwhile", kept=p["kept"])
            for n in p["remove"]:
                try:
                    aside.append(playstore.set_aside(level_dir(n)))
                except OSError as e:
                    print(f"player: could not remove the build of {n} ({e.strerror or e})", flush=True)
    finally:
        build_lock.release()
    playstore.remove_aside(aside)
    playstore.clean_leftovers(root)
    removed = [f.parent.name for f in aside]
    if removed:
        print(f"player: removed the builds of {', '.join(removed)} (only the {playstore.KEEP} levels fetched for "
              f"playing that were played last keep theirs)", flush=True)
    return dict(removed=removed, kept=p["kept"], skipped=None)


@app.post("/api/play/edit")
def play_edit():
    """{"level": name}: the level to open in the editor for "Edit this level". A level the player page fetched (and that
    is still as imported) is not changed: a copy is made under a free name (as the editor's copy does: the level files
    and source.json, never the player's record), which is the user's own. Any other level is opened as it is."""
    name = (request.get_json(silent=True) or {}).get("level")
    if not worldfile.valid_name(name, existing=True) or not (level_dir(name) / "level.json").exists():
        abort(400, "Give the name of a saved level.")
    src = level_dir(name)
    if not playstore.fetched(src, source_fingerprint):
        return jsonify(ok=True, name=name, copied=False)
    with lock:
        to = worldfile.free_name(name, level_taken)
        dst = level_dir(to)
        dst.mkdir(parents=True)
        for f in LEVEL_FILES + ("source.json", PROMPTS_FILE):   # as level_copy: the painted physics area too
            if (src / f).exists():
                shutil.copyfile(src / f, dst / f)
    return jsonify(ok=True, name=to, copied=True)


# ---------------------------------------------------------------- open a level from the site (siteopen.py)
import siteopen  # noqa: E402


def site_host():
    """What siteopen needs from this server: the usual world file check and import, and the level folders."""
    def read(data):
        return worldfile.read_world(data, base(), local_build())
    return siteopen.Host(read=read, import_level=lambda r, wanted: import_world(r, wanted).get_json()["name"],
                         level_dir=level_dir, fingerprint=source_fingerprint, base=base, local_build=local_build)


def site_refusal(e):
    return jsonify(ok=False, error=e.message), e.status


def site_body():
    """The JSON body of a site route as an object (none is an empty one); an array or a string is a 400."""
    body = request.get_json(silent=True)
    if body is not None and not isinstance(body, dict):
        abort(400, "The request body must be a JSON object.")
    return body or {}


@app.get("/site/open")
def site_open_page():
    """The target of a level page's Open in editor link (contract 5.1): the editor's page, which checks slug and
    version itself and asks before fetching. No site call, nothing written, no parameter echoed."""
    return index()


@app.post("/api/site/open")
def site_open():
    """{"link": "<pasted level link>"} or {"slug", "version"}: fetch the version from the site and check it in full
    (siteopen.fetch). Replies the import window's fields, "site" (title, maker, ... as plain text) and "id" for
    /api/site/import. Also "attention" (siteopen.attention: why the /site/open page must show the import window; empty
    when Fetch and open may import at once) and "site_name" (the free level name from the site's title it imports
    under). Writes nothing."""
    body = site_body()
    try:
        if "link" in body:
            slug, version = siteopen.parse_link(body.get("link"), sitelink.client().origin)
        else:
            slug, version = body.get("slug"), body.get("version")
        got = siteopen.fetch(site_host(), slug, version)
    except siteopen.Refusal as e:
        return site_refusal(e)
    exists = level_taken
    return jsonify(ok=True, id=got["id"], site=got["site"], attention=siteopen.attention(got["site"], got["result"]),
                   site_name=siteopen.site_name(got["site"], exists), **siteopen.describe(got["result"], exists))


@app.post("/api/site/import")
def site_import():
    """{"id", "name"}: Import in the import window of a fetched level. Writes the level and its source.json."""
    body = site_body()
    name = body.get("name")
    try:
        name, warnings, source = siteopen.import_fetched(site_host(), body.get("id"), name if isinstance(name, str) else "")
    except siteopen.Refusal as e:
        return site_refusal(e)
    return jsonify(ok=True, name=name, warnings=warnings, source=source)


@app.get("/api/levels/<name>/source")
def site_source(name):
    """The level's source.json (where on the site it came from), or null. No site call."""
    d = level_dir(name)
    if not (d / "level.json").exists():
        abort(404)
    return jsonify(ok=True, source=siteopen.read_source(d))


@app.post("/api/site/lookup")
def site_lookup():
    """{"level": name}: Look this level up on the site (GET versions/by-hash); writes source.json on a match."""
    name = site_body().get("level")
    try:
        r = siteopen.lookup(site_host(), name if isinstance(name, str) else "")
    except siteopen.Refusal as e:
        return site_refusal(e)
    return jsonify(ok=True, **r)


# ---------------------------------------------------------------- the player page: levels from the site (sitelist.py)
import sitelist  # noqa: E402  (calls the site only from these routes, through the one site client)


def site_matches(origin):
    """The levels on this PC that are a version from the site, as the player page matches them to the site's list:
    {"hash": {content_hash: name}, "slug": {slug: [(number, name), ...]}}. A level counts when the player page fetched
    it and it is still as fetched (its record names the site, slug, number and content hash), or when it was imported
    from the site in the editor and is unchanged since (source.json, with the same local fingerprint). A level fetched
    for playing wins over another copy of the same version. "slug" lists only levels fetched for playing (for "a newer
    version is on the site"). Reads only."""
    by_hash, by_slug, editor_hash = {}, {}, {}
    root = paths.levels_dir()
    for d in (sorted(root.iterdir()) if root.is_dir() else []):
        if not listed_level(d) or not (d / "level.json").exists():
            continue
        m = playstore.read_mark(d)
        src = (m or {}).get("source") if isinstance((m or {}).get("source"), dict) else None
        if src and src.get("site") == origin and playstore.fetched(d, source_fingerprint):
            h, slug, n = src.get("content_hash"), src.get("slug"), src.get("number")
            if isinstance(h, str):
                by_hash.setdefault(h, d.name)
            if isinstance(slug, str) and isinstance(n, int):
                by_slug.setdefault(slug, []).append((n, d.name))
            continue
        s = siteopen.read_source(d)
        if s and s.get("site_url") == origin and isinstance(s.get("content_hash"), str):
            try:
                if source_fingerprint(d) == s.get("local_fingerprint"):
                    editor_hash.setdefault(s["content_hash"], d.name)
            except Exception:                           # noqa: BLE001 (an unreadable level is not a match)
                pass
    for h, n in editor_hash.items():
        by_hash.setdefault(h, n)
    return {"hash": by_hash, "slug": by_slug}


def site_row(x, matches, now_in):
    """One site version as the player page shows it: id "site:<slug>@<number>", kind "site", name (the site's title),
    maker, status ("site", "newer", or the status of the level on this PC that is this exact version), level (that
    level's name, or None), picture (an address, or None), and what the level page needs."""
    name = matches["hash"].get(x["content_hash"])
    older = sorted(n for n in matches["slug"].get(x["slug"], []) if n[0] < x["number"])
    status, info = "site", None
    if name:
        try:
            info = build_info(name)
            status = play_status(info, name, now_in["level"])
        except Exception:                               # noqa: BLE001 (unreadable: shown as on the site)
            name = None
    elif older:
        status = "newer"
    local = paths.pristine_steam_build()
    return dict(id=f"site:{x['slug']}@{x['number']}", kind="site", slug=x["slug"], number=x["number"],
                name=x["title"], maker=x["maker"], status=status, level=name,
                older_level=older[-1][1] if older and not name else None,
                picture=f"/api/play/site/levels/{x['slug']}/{x['number']}/picture.png" if x["has_preview"] else None,
                size_bytes=x["size_bytes"], world_format=x["world_format"], steam_build=x["steam_build"],
                created_at=x["created_at"], published_at=x["published_at"], page_url=x["page_url"],
                content_hash=x["content_hash"],
                readable=x["world_format"] in worldfile.FORMATS and x["size_bytes"] <= worldfile.MAX_FILE,
                other_build=bool(x["steam_build"] and local and str(local).isdigit() and x["steam_build"] != str(local)),
                info=info)


@app.get("/api/play/site/levels")
def play_site_levels():
    """The player page's list "FROM THE SITE": one page of the site's list (GET levels, contract 2.11), each row merged
    with the level on this PC that is the same version (site_row). ?cursor=<next_cursor> for the next page (only one
    the site gave); ?again=1 asks the site even if the page was fetched less than 30 seconds ago (TRY AGAIN). Replies
    state ("ok", "no_site", "offline", "error", "too_old", "old_site", "rate_limited", "bad_cursor"), message,
    download_page_url (too_old), retry_after (rate_limited), levels, next_cursor, visit_url. Reads only: the site's
    public list, never with the token."""
    cursor = request.args.get("cursor") or None
    got = sitelist.page(cursor, force=request.args.get("again") == "1")
    rows = []
    if got["state"] == "ok" and got["levels"]:
        origin, now_in = sitelink.client().origin, in_game_now()
        matches = site_matches(origin)
        rows = [dict(site_row(x, matches, now_in), info=None) for x in got["levels"]]
    st = sitelink.status(editor_address())
    r = jsonify(state=got["state"], message=got.get("message", ""), download_page_url=got.get("download_page_url", ""),
                retry_after=got.get("retry_after"), levels=rows, next_cursor=got.get("next_cursor"),
                visit_url=st["visit_url"], site_url=st["site_url"])
    r.headers["Cache-Control"] = "no-store"
    return r


def site_version_args(slug, number):
    if not siteopen.SLUG_RE.match(slug or "") or not (1 <= number <= 999_999_999):
        abort(404)


@app.get("/api/play/site/levels/<slug>/<int:number>")
def play_site_level(slug, number):
    """One site version for the player page's level page: the row of play_site_levels, plus, when this exact version is
    on this PC, its build (as /api/play/levels/<name>), and newer_on_site when the site's current version is newer than
    this one (known from the site's description after a reload). From the list kept in memory; after a reload, from the
    site's description of the version (GET levels/{slug}/versions/{number}). Reads only."""
    site_version_args(slug, number)
    x, st, extra = sitelist.describe(slug, number)
    if x is None:
        code = 404 if st == "gone" else 200
        return jsonify(ok=False, state=st, message=extra.get("message", ""),
                       download_page_url=extra.get("download_page_url", "")), code
    origin, now_in = sitelink.client().origin, in_game_now()
    row = site_row(x, site_matches(origin), now_in)
    info = row.pop("info")
    build = build_seconds = None
    if row["level"] and info:
        d = level_dir(row["level"])
        build = dict(exists=info["exists"], installable=info["installable"], up_to_date=info["up_to_date"],
                     built_at=info["built_at"] if info["exists"] else None,
                     bytes=build_bytes(d) if info["exists"] else None)
        build_seconds = playstore.build_seconds(d)
        if not row["picture"] and (d / "build" / "preview.png").exists():
            row["picture"] = f"/api/play/levels/{row['level']}/picture.png"
    r = jsonify(ok=True, state="ok", **row, build=build, build_seconds=build_seconds, keep=playstore.KEEP,
                in_game=now_in, fetched=bool(row["level"]),
                newer_on_site=bool(x.get("current_number") and x["current_number"] > number))
    r.headers["Cache-Control"] = "no-store"
    return r


@app.get("/api/play/site/levels/<slug>/<int:number>/picture.png")
def play_site_picture(slug, number):
    """A site version's preview image (contract 2.12): kept on disk once fetched; fetched one at a time, and only for a
    version the list described. 404 when there is none to show."""
    site_version_args(slug, number)
    data = sitelist.preview(slug, number)
    if not data:
        abort(404)
    return Response(data, mimetype="image/png", headers={"Cache-Control": "private, max-age=300"})


PLAY_SITE_WORDS = {"FETCHING": "busy", "TOO_OLD": "too_old"}


@app.post("/api/play/site/play")
def play_site_play():
    """{"slug", "number"}: PLAY on a site level. When this exact version is on this PC already (site_matches), replies
    its name and fetches nothing. Else fetches the version with the verified path of Open from link (siteopen.fetch:
    the site's description, the file within its stated size, its SHA-256, the editor's full check, its content hash),
    imports it under a free name made from the site's title with its source.json (siteopen.import_fetched), and marks it
    as fetched for playing (playstore.mark_fetched, source {site, slug, number, content_hash} and the maker). Replies
    {ok, name, reused}; a refusal replies {ok: false, error, kind} where kind is "download", "gone", "hash", "check",
    "format", "too_large", "busy", "too_old", "disk" or "" for the page's words. Never sends the token."""
    body = site_body()
    slug, number = body.get("slug"), body.get("number")
    if not (isinstance(slug, str) and siteopen.SLUG_RE.match(slug) and isinstance(number, int)
            and not isinstance(number, bool) and 1 <= number <= 999_999_999):
        abort(400, "Give the slug and number of a version on the site.")
    origin = sitelink.client().origin
    if not origin:
        return jsonify(ok=False, error=sitelist.NO_SITE, kind=""), 409
    x = sitelist.known(slug, number)
    if x:
        name = site_matches(origin)["hash"].get(x["content_hash"])
        if name:
            return jsonify(ok=True, name=name, reused=True)
    try:
        got = siteopen.fetch(site_host(), slug, number)
        name = site_matches(origin)["hash"].get(got["site"]["content_hash"])
        if name:                                         # the same version came in meanwhile, or the list was not known
            siteopen.PENDING.pop(got["id"], None)
            return jsonify(ok=True, name=name, reused=True)
        exists = level_taken
        name, _, _ = siteopen.import_fetched(site_host(), got["id"], siteopen.site_name(got["site"], exists))
    except siteopen.Refusal as e:
        kind = e.kind or next((k for m, k in PLAY_SITE_WORDS.items() if e.message == getattr(siteopen, m)), "")
        return jsonify(ok=False, error=e.message, kind=kind), e.status
    except OSError as e:
        import errno
        disk = e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1))
        return jsonify(ok=False, error=f"The level could not be written on this PC ({e.strerror or type(e).__name__}).",
                       kind="disk" if disk else ""), 507 if disk else 500
    s = got["site"]
    d = level_dir(name)
    try:
        playstore.mark_fetched(d, source_fingerprint(d), dict(site=origin, slug=s["slug"], number=s["number"],
                                                              content_hash=s["content_hash"]), s.get("maker") or "")
    except OSError as e:                                 # imported, but not marked: it stays the user's own level
        print(f"player: could not mark {name} as fetched ({e.strerror or e})", flush=True)
    return jsonify(ok=True, name=name, reused=False)


# ---------------------------------------------------------------- the level site (sitelink.py)

def editor_address():
    """The editor's own address as the page reached it (the guard has already checked the Host)."""
    return f"http://{request.host.lower()}"


@app.get("/api/site/status")
def site_status():
    """The site window: site address, pairing (never the token), the last version check and its setting. No site
    call."""
    return jsonify(sitelink.status(editor_address()))


@app.post("/api/site/check")
def site_check():
    """The version check (GET info on the site). {"force": true} asks the site now (the window's Check now button);
    without it, an answer less than 24 hours old is given again without a call. Replies the status, with "check": the
    attempt (result, message, cached)."""
    body = site_body()
    result, _ = sitelink.check(force=body.get("force") is True)
    return jsonify(dict(sitelink.status(editor_address()), check=result))


@app.post("/api/site/settings")
def site_settings():
    """{"check_for_updates": true or false}: store the setting (no site call). Replies the status."""
    body = site_body()
    on = body.get("check_for_updates")
    if not isinstance(on, bool):
        abort(400, "check_for_updates must be true or false.")
    try:
        sitelink.set_check_for_updates(on)
    except OSError as e:
        abort(503, f"The setting could not be stored in {paths.display(sitelink.state_dir())} "
                   f"({e.strerror or type(e).__name__}).")
    return jsonify(sitelink.status(editor_address()))


@app.get("/api/site/pair")
def site_pair_status():
    """The pairing in progress, as the page may see it (sitepair.py): state, user code, the address to enter it at,
    the time left, and the name once paired. Never the device code or the token. No site call."""
    return jsonify(sitepair.view())


@app.post("/api/site/pair")
def site_pair():
    """{} starts pairing (POST device/start on the site; the editor then polls the site itself); {"cancel": true}
    cancels it (the site window was closed). Replies what GET /api/site/pair replies."""
    body = site_body()
    return jsonify(sitepair.cancel() if body.get("cancel") is True else sitepair.start())


@app.post("/api/site/unpair")
def site_unpair():
    """Unpair: DELETE token on the site, then delete the stored pairing whatever the site answered. Replies ok,
    message, and whether the site confirmed it (revoked_on_site)."""
    return jsonify(sitepair.unpair())


# ---------------------------------------------------------------- share a level on the site (siteshare.py)
import siteshare  # noqa: E402  (loads the site client only when a share route needs it)


def share_host():
    """What siteshare needs from this server: the saved level exported as Export world does it, author left empty."""
    def export(name):
        d = level_dir(name)
        if not (d / "level.json").exists():
            raise siteshare.Refusal(f"There is no saved level called {name}.", 404)
        doc, sculpt, pour = compose.load_level(d)
        if pour is None:
            raise siteshare.Refusal("This level has no scrap grid yet. Save it first.")
        try:
            return worldfile.export_world(doc, sculpt, pour, base(), author="", game_build=local_build(),
                                          area=worldfile.level_area(d))
        except worldfile.WorldError as e:
            raise siteshare.Refusal(f"This level cannot be shared: {e}") from None
    return siteshare.Host(export=export, level_dir=level_dir, fingerprint=lambda name: source_fingerprint(level_dir(name)))


def share_refusal(e):
    return jsonify(ok=False, error=e.message, **e.extra), e.status


@app.post("/api/site/share/prepare")
def site_share_prepare():
    """{"level": name}: what the Share window shows for the saved level (nothing is uploaded), or the unfinished share
    of it to resume. Replies {"draft": ...} or {"pending": ...}."""
    name = site_body().get("level")
    try:
        return jsonify(ok=True, **siteshare.prepare(share_host(), name if isinstance(name, str) else ""))
    except siteshare.Refusal as e:
        return share_refusal(e)


@app.post("/api/site/share/confirm")
def site_share_confirm():
    """{"id", "categories": [slug, ...], "update": bool}: Confirm in the Share window. Writes the pending share record,
    then uploads. Replies the share's state (checking, ready, refused, failed, not_answering)."""
    body = site_body()
    try:
        return jsonify(siteshare.confirm(body.get("id"), body.get("categories"), body.get("update") is True,
                                         share_host()))
    except siteshare.Refusal as e:
        return share_refusal(e)


@app.post("/api/site/share/check")
def site_share_check():
    """{"level": name, "resend": bool}: resume the unfinished share of a level (the same file and key again if it
    never arrived, only with resend true from Send it again; else one look at its state on the site, never an
    upload). Replies as confirm, or {"state": "none"}."""
    body = site_body()
    name = body.get("level")
    try:
        return jsonify(siteshare.check(name if isinstance(name, str) else "", body.get("resend") is True, share_host()))
    except siteshare.Refusal as e:
        return share_refusal(e)


@app.post("/api/site/share/discard")
def site_share_discard():
    """{"level": name}: forget the unfinished share of a level. No site call. Refused while it is being sent."""
    name = site_body().get("level")
    try:
        return jsonify(siteshare.discard(name if isinstance(name, str) else ""))
    except siteshare.Refusal as e:
        return share_refusal(e)


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(409)
@app.errorhandler(503)
def err(e):
    return jsonify(ok=False, error=getattr(e, "description", str(e))), e.code


def local_server(port):
    """The editor's HTTP server on 127.0.0.1: werkzeug's, a thread for each request (as make_server(threaded=True)
    gives), bound without asking the system for the host name of 127.0.0.1. Python's HTTPServer.server_bind asks for
    it (socket.getfqdn) and nothing here uses it; on some Macs that lookup waits about 35 seconds in the system's mDNS
    search before the editor answers (packaging/macos/mac_app.py, "Start time", whose local_names() covers the Mac
    app). The name is set to "localhost", what that lookup usually answers."""
    import socketserver
    from werkzeug.serving import ThreadedWSGIServer

    class Server(ThreadedWSGIServer):
        def server_bind(self):
            socketserver.TCPServer.server_bind(self)
            self.server_name, self.server_port = "localhost", self.server_address[1]

    return Server("127.0.0.1", port, app)


def main():
    try:
        paths.config()
    except paths.ConfigError as e:
        print(f"The editor cannot start: {e}", file=sys.stderr)
        sys.exit(2)
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(paths.config().get("port", 8765)))
    ap.add_argument("--no-browser", action="store_true", help="do not open the editor's page in the browser at start")
    ap.add_argument("--allow-host", action="append", default=[], type=allow_host_arg, metavar="HOST:PORT",
                    help="also answer the page at this loopback address, for example 127.0.0.1:9000 when an ssh "
                         "port forward brings the editor to another port (may be given more than once)")
    a = ap.parse_args()
    print(f"config: {paths.CONFIG_FILE}")
    global URL, PORT, LAUNCHED
    LAUNCHED = True
    PORT = a.port
    EXTRA_HOSTS.update(a.allow_host)
    url = URL = f"http://127.0.0.1:{a.port}/"
    recover_interrupted_builds()
    odd = unlisted_levels()
    if odd:
        print(f"levels folder: {len(odd)} folder(s) hold a level but are not listed, because the name is not a level "
              f"name ({NAME_RULE}) or the folder is a link that leads outside the levels folder: "
              + ", ".join(repr(n) for n in odd[:20]) + (" ..." if len(odd) > 20 else "")
              + ". Rename the folder to list it.", flush=True)
    quiet_server_banner()
    srv = local_server(a.port)                           # holds the port first: if it is in use, only that is said
    print(f"level editor on {url} (running on this computer only; stop it with Ctrl+C)", flush=True)
    if not launch_first_start(url):
        say_ready()
        start_check()                                     # set up already; else _first_start asks when it is done
    if not a.no_browser and desktop_here():
        threading.Timer(0.5, open_browser, args=(url,)).start()    # the port is already held, so the page answers
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        sitepair.stop_all()                               # no pairing thread outlives the server
        srv.server_close()


POLL_LINE = re.compile(r'"GET /api/(setup|build/progress|[\w/.-]*/job|site/pair)(\?[^ "]*)? HTTP/[\d.]+" 200 ')


def quiet_server_banner():
    """Drop Flask's and Werkzeug's start-up lines (the development server warning, "Running on", "Press CTRL+C"): the
    editor serves only this computer (127.0.0.1) and prints its own line. Also drop the answered progress polls (GET
    /api/setup, /api/build/progress and the .../job routes, about one a second while a page waits), which would bury
    the first start's and the build's own lines, and the site window's pairing poll (GET /api/site/pair). Other
    requests and errors are logged as before."""
    import logging
    import flask.cli

    class NoBanner(logging.Filter):
        def filter(self, record):
            m = record.getMessage()
            return not ("development server" in m or "Press CTRL+C" in m or m.lstrip().startswith("* Running on")
                        or POLL_LINE.search(m))

    flask.cli.show_server_banner = lambda *a, **k: None
    logging.getLogger("werkzeug").addFilter(NoBanner())


if __name__ == "__main__":
    main()
