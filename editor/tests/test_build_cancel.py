# SPDX-License-Identifier: GPL-3.0-or-later
"""Cancelling a build (GitHub issue 103): POST /api/build/cancel, server.cancel_build and run_build,
tools/build_level.py build(cancel=...), tools/physics.py settle(stop=...).

Through the editor's API (Flask test client) on a temporary levels folder, with the four-piles example built with
the physics:

  1. a cancel with no build running changes nothing
  2. cancelled during the physics, after its first area: a cancel naming another level does nothing; the build's
     request answers cancelled within seconds; the level's last build (build/), its record (build_input/) and its
     state (installable, up to date) are as they were; nothing half-written is left; the areas finished before the
     cancel are saved
  3. cancelled at the end of the first stage: the same
  4. a level never built, cancelled: still no build, and nothing left
  5. built again, not cancelled: it takes the areas saved before the cancel, and its game files are the same, to the
     byte, as a build with nothing saved

Reads the base data, the pristine backup and the game's code (read only); writes only to a temporary folder. The
physics needs an engine (the game's Box3D or MuJoCo): without one, part 2 and part 5's reuse are skipped. About two
minutes.

Run: python -I editor/tests/test_build_cancel.py
"""
import hashlib
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require, config_file  # noqa: E402
import needs  # noqa: E402
require("test_build_cancel", base=True, pristine=True, examples=("four-piles.scrapworld",))

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-cancel-test-")
REAL = config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
import paths  # noqa: E402
game_dir = str(paths.game_data_dir())      # the real config's game folder, read only (the builder reads its code)
CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": game_dir, "pristine_dir": absol(real.get("pristine_dir", "../backup")), "levels_dir": str(ROOT / "levels"),
    "base_cache_dir": absol(real.get("base_cache_dir", paths.DEFAULTS["base_cache_dir"])), "tools_dir": str(REPO / "tools"),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),
    "build_dirs_extra": [], "install_log": str(ROOT / "install_log.json"),
}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
paths.CONFIG_FILE, paths._cfg = CFG, None
import installer  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
import box3d as B3  # noqa: E402
import compose as C  # noqa: E402
import physics as PH  # noqa: E402
import worldfile  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine
installer.start = lambda *a, **k: (_ for _ in ()).throw(AssertionError("installer called"))
engine = PH.available(B3.usable(needs.game_dir())[0])

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


c = localclient.client(server.app)
b = C.load_base()
ex = needs.on_current_game(worldfile.read_world((REPO / "levels" / "examples" / "four-piles.scrapworld").read_bytes(), b, {}))
name = "piles"
d = paths.levels_dir() / name
worldfile.write_level(d, ex, name)
cache = d / "physics-cache"


def hashes(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir()) if p.is_file()} \
        if folder.is_dir() else None


def state(level=name):
    i = server.build_info(level)
    return {k: i.get(k) for k in ("exists", "installable", "up_to_date", "built", "built_at", "crashed", "state")}


def build_in_thread(level=name):
    out = {}

    def go():
        r = c.post(f"/api/levels/{level}/build", json={})
        out.update(r=r, json=r.get_json(silent=True) or {}, t=time.time())
    th = threading.Thread(target=go)
    th.start()
    return th, out


def wait_for(cond, limit=300):
    t = time.time()
    while time.time() - t < limit:
        with server.progress_lock:
            rec = dict(server.PROGRESS)
        if rec and cond(rec):
            return rec
        time.sleep(0.02)
    return None


def leftovers(folder=d):
    out = [p.name for p in folder.iterdir() if p.name in ("build.partial", "build.old")] if folder.is_dir() else []
    if (folder / "build_input").is_dir():
        out += [p.name for p in (folder / "build_input").iterdir() if p.name.endswith(".tmp")]
    if (folder / "physics-cache").is_dir():
        out += [p.name for p in (folder / "physics-cache").iterdir() if p.name.endswith(".tmp.npz")]
    return out


def saved():
    return sorted(f.name for f in cache.glob("*" + PH.CACHE_SUFFIX)) if cache.is_dir() else []


print("the level's first build")
r = c.post(f"/api/levels/{name}/build", json={})
j = r.get_json() or {}
check("built, installable and up to date", r.status_code == 200 and j.get("built") is True and state()["installable"]
      and state()["up_to_date"], (r.status_code, j.get("fails"), state()))
b0, i0, s0 = hashes(d / "build"), hashes(d / "build_input"), state()

print("1. a cancel with no build running")
r = c.post("/api/build/cancel", json={"level": name})
check("answers that nothing is being cancelled", r.status_code == 200 and r.get_json() == {"cancelling": False, "level": None},
      r.get_json())
check("  a level that is not a name is refused", c.post("/api/build/cancel", json={"level": 7}).status_code == 400)

if engine:
    print("2. cancelled during the physics, after its first area")
    shutil.rmtree(cache, ignore_errors=True)             # every area simulated
    th, out = build_in_thread()
    rec = wait_for(lambda q: (q.get("phys") or {}).get("done", 0) >= 1)
    check("the physics got going", rec is not None)
    r = c.post("/api/build/cancel", json={"level": "another-level"})
    check("a cancel naming another level does nothing", r.get_json() == {"cancelling": False, "level": name}, r.get_json())
    t_cancel = time.time()
    r = c.post("/api/build/cancel", json={"level": name})
    check("the cancel is taken", r.get_json() == {"cancelling": True, "level": name}, r.get_json())
    p = c.get("/api/build/progress").get_json()
    if p["running"]:
        check("  the progress says so, in its step too", p["cancelling"] is True and p["step"] == server.CANCELLING, p)
    th.join()
    check("the build's request answers cancelled, not built", out["r"].status_code == 200 and out["json"].get("cancelled") is True
          and out["json"].get("built") is False and out["json"].get("ok") is False, out["json"])
    check("  within seconds of the cancel", out["t"] - t_cancel < 5.0, f"{out['t'] - t_cancel:.2f} s")
    check("the last build, its record and its state are as they were",
          hashes(d / "build") == b0 and hashes(d / "build_input") == i0 and state() == s0, state())
    check("nothing half-written is left", leftovers() == [], leftovers())
    kept = saved()
    check("the areas finished before the cancel are saved", len(kept) >= 1, len(kept))
    p = c.get("/api/build/progress").get_json()
    check("no build running afterwards", p["running"] is False and p["cancelling"] is False, p)
else:
    print("2. skip  cancelled during the physics: no physics engine (the game's Box3D, or pip install mujoco-core)")
    kept = []

print("3. cancelled at the end of the first stage")
th, out = build_in_thread()
wait_for(lambda q: len(q.get("stages") or []) >= 1)
c.post("/api/build/cancel", json={})
th.join()
check("the build's request answers cancelled", out["json"].get("cancelled") is True, out["json"])
check("the last build, its record and its state are as they were",
      hashes(d / "build") == b0 and hashes(d / "build_input") == i0 and state() == s0, state())
check("nothing half-written is left", leftovers() == [], leftovers())

print("4. a level never built, cancelled")
fresh = paths.levels_dir() / "fresh"
worldfile.write_level(fresh, ex, "fresh")
th, out = build_in_thread("fresh")
wait_for(lambda q: q.get("level") == "fresh" and len(q.get("stages") or []) >= 1)
c.post("/api/build/cancel", json={"level": "fresh"})
th.join()
check("the build's request answers cancelled", out["json"].get("cancelled") is True, out["json"])
check("still no build, not installable", not (fresh / "build").exists() and not state("fresh")["installable"], state("fresh"))
check("nothing left of the build", not (fresh / "build_input").exists() and leftovers(fresh) == [],
      (sorted(x.name for x in fresh.iterdir()), leftovers(fresh)))

print("5. built again, not cancelled")
r = c.post(f"/api/levels/{name}/build", json={})
j = r.get_json() or {}
check("built, installable and up to date", j.get("built") is True and state()["installable"] and state()["up_to_date"], j.get("fails"))
ph = (j.get("summary") or {}).get("physics") or {}
if engine:
    check("it took the areas saved before the cancel", (ph.get("tiles_reused") or 0) >= len(kept) >= 1,
          f"{ph.get('tiles_reused')} of {ph.get('tiles')}")
after = hashes(d / "build")
shutil.rmtree(cache, ignore_errors=True)
r = c.post(f"/api/levels/{name}/build", json={})
fresh_files = hashes(d / "build")
same = {f: after.get(f) == fresh_files.get(f) for f in ("level2", "sharedassets2.assets")}
check("its game files are the same, to the byte, as a build with nothing saved", all(same.values()), same)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
