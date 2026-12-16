# SPDX-License-Identifier: GPL-3.0-or-later
"""Linux and Windows game builds: both sets of shipped files are known, a level made against one means the same on the
other (world files import without a warning), and builds refuse to mix one platform's originals with the other
platform's game folder.

Reads the configured base data, the pristine backup (read only) and levels/examples; writes only to a temporary folder.
Run: python -I editor/tests/test_platforms.py
"""
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require, config_file  # noqa: E402
import needs  # noqa: E402
require("test_platforms", base=True, pristine=True, examples=("seven-cranes.scrapworld",))

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path[:0] = [str(EDITOR), str(REPO / "tools")]
import paths  # noqa: E402
import gamefiles  # noqa: E402
import installer  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine
import compose  # noqa: E402
import worldfile as W  # noqa: E402
import build_level as BL  # noqa: E402

ROOT = needs.temp_root("scrapedit-platform-test-")
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


LIN, WIN = (paths.KNOWN_BUILDS[k]["sha256"] for k in ("linux", "windows"))
lin = {f: LIN[f] for f in paths.LEVEL_FILES}
win = {f: WIN[f] for f in paths.LEVEL_FILES}
other = {f: "0" * 64 for f in paths.LEVEL_FILES}

print("known builds")
check("Linux originals recognised", paths.identify(lin) == "linux")
check("Windows originals recognised", paths.identify(win) == "windows")
check("upper case hashes recognised", paths.identify({k: v.upper() for k, v in win.items()}) == "windows")
check("modified files not recognised", paths.identify(other) is None)
check("mixed files (Linux level2, Windows sharedassets2) not recognised",
      paths.identify({"level2": LIN["level2"], "sharedassets2.assets": WIN["sharedassets2.assets"]}) is None)
check("same Steam build on both platforms", paths.KNOWN_BUILDS["linux"]["steam_build"] == paths.KNOWN_BUILDS["windows"]["steam_build"])
check("Linux and Windows originals are the same game", paths.same_game(lin, win) and paths.same_game(win, lin))
check("identical unknown hashes are the same game", paths.same_game(other, dict(other)))
check("unknown build is not the same game as a known one", not paths.same_game(other, lin) and not paths.same_game(lin, other))
check("no hashes is not the same game", not paths.same_game({}, lin))

def fake_game(name, platform):
    """An empty game folder in the platform's own layout (macOS: an app bundle). Returns its data folder."""
    if platform == "mac":
        d = ROOT / name / "scrapscrap.app" / "Contents" / "Resources" / "Data"
        code = d.parents[1] / "Frameworks" / paths.PLATFORM_BINARY["mac"]
    else:
        d = ROOT / name / "scrapscrap_Data"
        code = d.parent / paths.PLATFORM_BINARY[platform]
    d.mkdir(parents=True, exist_ok=True)
    code.parent.mkdir(parents=True, exist_ok=True)
    code.write_bytes(b"")
    return d


print("game folder platform")
for key in ("windows", "linux", "mac"):
    g = fake_game(f"game-{key}", key)
    check(f"{paths.PLATFORM_BINARY[key]} means {key}", paths.game_platform(g) == key)
check("macOS: the data folder is inside the app, the install folder holds the app",
      paths.install_dir(ROOT / "game-mac" / "scrapscrap.app" / "Contents" / "Resources" / "Data") == ROOT / "game-mac")
check("no game binary: platform unknown", paths.game_platform(ROOT / "nowhere" / "scrapscrap_Data") is None)

print("pristine folder platform")
own = gamefiles.pristine_build(paths.pristine_dir())
check("the configured backup is a known build", own in paths.KNOWN_BUILDS, own)
for key, sums in (("linux", LIN), ("windows", WIN)):
    d = ROOT / f"sums-{key}"
    d.mkdir()
    (d / "SHA256SUMS").write_text("".join(f"{sums[f]}  {f}\n" for f in paths.LEVEL_FILES), encoding="utf-8")
    check(f"SHA256SUMS of the {key} originals identifies {key}", gamefiles.pristine_build(d) == key)
    for game in ("linux", "windows"):
        gd = ROOT / f"game-{game}" / "scrapscrap_Data"
        try:
            gamefiles.check_platform(gd, d)
            ok = game == key
        except ValueError as e:                         # same platform: only the version check may object (no game file here)
            ok = "separate backup folder" in str(e) if game != key else "separate backup folder" not in str(e)
        check(f"{key} originals with a {game} game folder: {'accepted by the platform check' if game == key else 'refused'}", ok)

print("game version (Steam updates)")
import hashlib, shutil as _sh  # noqa: E401,E402
real_ggm = paths.game_data_dir() / "globalgamemanagers.assets"
now_h = hashlib.sha256(real_ggm.read_bytes()).hexdigest()
now_key = next((k for k, b in paths.KNOWN_BUILDS.items() if b["sha256"]["globalgamemanagers.assets"] == now_h), None)
check("the installed game is a known version", now_key is not None, now_h[:12])
gv = fake_game("game-version", paths.KNOWN_BUILDS[now_key or "linux"]["platform"])
_sh.copyfile(real_ggm, gv / "globalgamemanagers.assets")
for k, b in paths.KNOWN_BUILDS.items():
    if b["platform"] != paths.game_platform(gv):
        continue
    d = ROOT / f"sums-version-{k}"
    d.mkdir()
    (d / "SHA256SUMS").write_text("".join(f"{b['sha256'][f]}  {f}\n" for f in paths.LEVEL_FILES), encoding="utf-8")
    try:
        gamefiles.check_platform(gv, d)
        check(f"originals of {k} with the game's version: {'accepted' if k == now_key else 'refused'}", k == now_key)
    except ValueError as e:
        m = str(e)
        check(f"originals of {k} with the game's version: {'accepted' if k == now_key else 'refused'}",
              k != now_key and m.startswith("SCRAPSCRAP has been updated") and "nothing was built, installed or restored" in m, m)
        if now_key:
            check(f"  the message for {k} names the new build and the fix",
                  f"Steam build {paths.KNOWN_BUILDS[now_key]['steam_build']}" in m and "Set up for the new game version" in m, m)
(gv / "globalgamemanagers.assets").write_bytes(b"not the game")
k0 = next(k for k, b in paths.KNOWN_BUILDS.items() if b["platform"] == paths.game_platform(gv))
try:
    gamefiles.check_game_version(gv, k0)
    check("an unknown game version is refused", False)
except ValueError as e:
    check("an unknown game version is refused, the setup offered", "Set up for the new game version" in str(e), str(e))
check("config originals are not version-checked", gamefiles.check_game_version(gv, "config") is None)

print("installer: backup of the other platform")
otherp = next(k for k, b in paths.KNOWN_BUILDS.items() if b["platform"] != paths.platform_of(own))   # the other platform's folder
otherp = paths.platform_of(otherp)                    # fake game folders are named game-linux, game-windows
cfg = json.loads(config_file().read_text(encoding="utf-8-sig")) if config_file().exists() else {}
test_cfg = ROOT / "config.json"
test_cfg.write_text(json.dumps(dict(cfg, game_data_dir=str(ROOT / f"game-{otherp}" / "scrapscrap_Data"),
                                    pristine_dir=str(paths.pristine_dir()), base_cache_dir=str(paths.base_dir()),
                                    install_log=str(ROOT / "install_log.json"))), encoding="utf-8")
saved = paths.CONFIG_FILE, paths._cfg
paths.CONFIG_FILE, paths._cfg = test_cfg, None
try:
    installer.check_backup(create=False)
    check("backup of the other platform refused", False, "accepted")
except installer.InstallError as e:
    check("backup of the other platform refused", "separate backup folder" in str(e), str(e))
paths.CONFIG_FILE, paths._cfg = saved

print("builder: originals of the other platform")
lv = ROOT / "lv"
base = compose.load_base()
ex = W.read_world((REPO / "levels" / "examples" / "seven-cranes.scrapworld").read_bytes(), base, {})
W.write_level(lv, ex, "lv")
# no physics: test_physics and test_floating test it
r = BL.build(lv, ROOT / "out", data_dir=ROOT / f"game-{otherp}" / "scrapscrap_Data", pristine_dir=paths.pristine_dir(), log=lambda *a: None, physics=False)
check("build refused before reading anything", not r["ok"] and any("separate backup folder" in f for f in r["fails"]), r["fails"])
check("build wrote no game files", not (ROOT / "out" / "level2").exists())

print("world files across platforms")
data = (REPO / "levels" / "examples" / "seven-cranes.scrapworld").read_bytes()
with zipfile.ZipFile(io.BytesIO(data)) as z:
    made_for = json.loads(z.read("world.json"))["game_build"]
res = W.read_world(data, base, made_for)
check(f"made for {paths.identify(made_for)}, imported on the same build: no warning", res["warnings"] == [], res["warnings"])
if not paths.same_game(made_for, lin):
    res = W.read_world(data, base, lin)
    check(f"made for {paths.identify(made_for)}, imported on linux 27212244: warned",
          any("different build" in w for w in res["warnings"]), res["warnings"])


def relabel(data, gb):
    """The same world file, saying it was made for the level files gb."""
    src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i in src.infolist():
            b = src.read(i)
            if i.filename == "world.json":
                w = json.loads(b)
                w["game_build"] = gb
                b = json.dumps(w).encode()
            z.writestr(i, b)
    return out.getvalue()


for made, key, local in (("linux", "windows", win), ("windows", "linux", lin)):
    res = W.read_world(relabel(data, lin if made == "linux" else win), base, local)
    check(f"made for {made} 27212244, imported on {key}: no warning", res["warnings"] == [], res["warnings"])
res = W.read_world(data, base, other)
check("imported on an unknown build: warned", any("different build" in w for w in res["warnings"]), res["warnings"])
res = W.read_world(data, base, {})
check("no local backup: says the build cannot be compared", any("cannot be compared" in w for w in res["warnings"]), res["warnings"])

print("fresh base data without the foundations cache (first use after the first start)")
fresh = ROOT / "fresh-base"
fresh.mkdir()
for f in paths.base_dir().iterdir():
    if f.is_file() and f.name != "foundations.npz":
        shutil.copyfile(f, fresh / f.name)
import foundations  # noqa: E402
fb = compose.load_base(str(fresh))
try:
    H = compose.compose_heightmap(ex["level"], sculpt=ex["sculpt"], base=fb)
    check("composes with foundations, making the cache", (fresh / "foundations.npz").exists() and H.shape == (compose.N, compose.N))
except Exception as e:  # noqa: BLE001
    check("composes with foundations, making the cache", False, f"{type(e).__name__}: {e}")
(fresh / "foundations.npz").write_bytes(b"damaged")
try:
    B = foundations.bodies(fresh)
    check("a damaged cache is made again", B is not None and len(B.ids) > 0)
except Exception as e:  # noqa: BLE001
    check("a damaged cache is made again", False, f"{type(e).__name__}: {e}")

print("installer: a build made for another game version")
fg = fake_game("fakegame", paths.game_platform(paths.game_data_dir()))
shutil.copyfile(paths.game_data_dir() / "globalgamemanagers.assets", fg / "globalgamemanagers.assets")
fb = ROOT / "fakebuild"
fb.mkdir()
for f in paths.LEVEL_FILES:
    (fb / f).write_bytes(b"not a real build")
cur = gamefiles.pristine_build(paths.pristine_dir())
other = next(k for k in paths.KNOWN_BUILDS if k != cur)
cfg2 = ROOT / "config-install.json"
cfg2.write_text(json.dumps(dict(cfg, game_data_dir=str(fg), pristine_dir=str(paths.pristine_dir()), base_cache_dir=str(paths.base_dir()),
                               install_log=str(ROOT / "install_log2.json"))), encoding="utf-8")
saved2, saved_replace = (paths.CONFIG_FILE, paths._cfg), installer._replace_files
paths.CONFIG_FILE, paths._cfg = cfg2, None
installer._replace_files = lambda *a, **k: (_ for _ in ()).throw(AssertionError("would copy"))   # never copies anything
try:
    for made_for, want_refused in ((other, True), (cur, False)):
        (fb / "stats.json").write_text(json.dumps({"ok": True, "stats": {"game_build": made_for}}), encoding="utf-8")
        try:
            installer.install(fb, "test")
            check(f"build for {made_for}: {'refused' if want_refused else 'accepted'}", False, "returned")
        except installer.InstallError as e:
            check(f"build for {made_for}: refused with a plain message", want_refused and "Build the level again" in str(e), str(e))
        except AssertionError:
            check(f"build for {made_for}: accepted (reached the copy step, stubbed)", not want_refused)
finally:
    paths.CONFIG_FILE, paths._cfg = saved2
    installer._replace_files = saved_replace
check("nothing written to the fake game folder", sorted(x.name for x in fg.iterdir()) == ["globalgamemanagers.assets"])

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
