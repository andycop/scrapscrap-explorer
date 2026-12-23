# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the first start (firstrun.py and the server's setup routes) against stand-in folders in a temporary
directory (never the real game). The base data export is replaced by a stub that writes an empty meta.json.
Sections 13 to 16 use a fake Steam library (app manifest, depot manifest in Steam's format, game code stand-in) for a
game version the editor does not know and for a game updated past the backup; the self-checks are stubbed there
(editor/tests/test_gamesetup.py runs them on the real files). Plain files only: no links, so it runs on Windows too.

Run: python -I editor/tests/test_firstrun.py
"""
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

ROOT = needs.temp_root("scrapedit-firstrun-test-")
GAME, BACKUP, BASE = ROOT / "game" / "scrapscrap_Data", ROOT / "backup", ROOT / "base"
FILES = ("level2", "sharedassets2.assets")


def blob(seed, size):
    h, out, n = hashlib.sha256(str(seed).encode()).digest(), bytearray(), 0
    while len(out) < size:
        out += hashlib.sha256(h + n.to_bytes(8, "little")).digest() * 64
        n += 1
    return bytes(out[:size])


def write_set(folder, seed):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "level2").write_bytes(blob(f"{seed}-l2", 1 << 20))
    (folder / "sharedassets2.assets").write_bytes(blob(f"{seed}-sa", 6 << 20))
    return {f: hashlib.sha256((folder / f).read_bytes()).hexdigest() for f in FILES}


ORIG = write_set(GAME, "original")
CFG = ROOT / "editor" / "config.json"
CFG.parent.mkdir()
# game_process_names: a name no process has (not test_installer.py's stand-in, which may run at the same time under
# run.py -j; Linux cuts names to 15 characters, so the first 15 must differ)
BASECFG = dict(game_data_dir=str(GAME), pristine_dir=str(BACKUP), levels_dir=str(ROOT / "levels"), original_sha256=ORIG,
               base_cache_dir=str(BASE), install_log=str(ROOT / "install_log.json"), game_process_names=["nogame-firstrun"])
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths      # noqa: E402
import firstrun   # noqa: E402
import server     # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
needs.ignore_real_game()                         # the real game may be running on this machine

exports = []


def fake_export():
    exports.append(1)
    b = paths.base_dir()                          # BASE, or the per-version folder after a setup switched to it
    b.mkdir(parents=True, exist_ok=True)
    (b / "meta.json").write_text(json.dumps({"format": server.paths.BASE_FORMAT}))


server.export = fake_export
client = localclient.client(server.app)
fails = 0


def check(ok, msg, extra=None):
    global fails
    print(("PASS " if ok else "FAIL ") + msg + (f"  ({extra})" if extra is not None and not ok else ""))
    fails += 0 if ok else 1


def chk(msg, ok, extra=None):
    check(ok, msg, extra)


def reset(**cfg):
    """Fresh state: config written, no base data, firstrun idle."""
    CFG.write_text(json.dumps(dict(BASECFG, **cfg)))
    paths._cfg = None
    needs.remove(BASE)
    firstrun.STATE.update(state="idle", kind=None, title="", message="", phase="", done=0, total=0)
    exports.clear()


def first_start_over(timeout=20):
    """Wait until a first start the setup route began in a thread (server._first_start) has ended, all of it: after
    its state turns "ok" the thread still checks the physics and says the editor is ready, which reads the settings.
    The next section rewrites config.json and must not overlap it (#122)."""
    import threading
    import time
    end = time.monotonic() + timeout
    while firstrun.STATE["state"] == "running" and time.monotonic() < end:
        time.sleep(0.05)
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.name.endswith("(_first_start)"):
            t.join(max(0.0, end - time.monotonic()))


def tree(folder):
    return {p.name: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(Path(folder).iterdir())} if Path(folder).exists() else {}


# 1. fresh checkout, the game has its shipped files: backup made, base data exported, editor page served
reset()
st = firstrun.run(server.export)
sums = (BACKUP / "SHA256SUMS").read_text() if (BACKUP / "SHA256SUMS").exists() else ""
check(st["state"] == "ok" and len(exports) == 1, "fresh: first start succeeds and exports once", st)
check(all(f"{ORIG[f]}  {f}" in sums for f in FILES), "fresh: backup has SHA256SUMS of both files", sums)
check(all((BACKUP / f).read_bytes() == (GAME / f).read_bytes() for f in FILES), "fresh: backup files equal the game files")
r = client.get("/")
check(b"first start" not in r.data and r.status_code == 200 and b"/static/js/play/main.js" in r.data,
      "fresh: / serves the player page afterwards (the start page)")
r = client.get("/editor")
check(r.status_code == 200 and b"/static/js/main.js" in r.data, "fresh: /editor serves the editor")
r = client.get("/play")
check(r.status_code == 200 and b"/static/js/play/main.js" in r.data, "fresh: /play serves the player page")
CFG.write_text(json.dumps(dict(json.loads(CFG.read_text()), start_page="editor")))
paths._cfg = None
r = client.get("/")
check(b"/static/js/main.js" in r.data and b"play/main.js" not in r.data, "start_page editor: / serves the editor")
check(b"play/main.js" in client.get("/play").data, "start_page editor: /play still serves the player page")
CFG.write_text(json.dumps({k: v for k, v in json.loads(CFG.read_text()).items() if k != "start_page"}))
paths._cfg = None
import gamesetup  # noqa: E402
check(gamesetup.job() is None and not (CFG.parent / "data" / "builds.json").exists()
      and json.loads(CFG.read_text())["pristine_dir"] == str(BACKUP), "fresh, known version: no setup job, no record, same backup folder")

# 2. existing verified backup, game files now modified (a level installed): backup kept untouched, export runs
before = tree(BACKUP)
write_set(GAME, "installed-level")
reset()
st = firstrun.run(server.export)
check(st["state"] == "ok" and len(exports) == 1, "existing backup: first start succeeds from the backup", st)
check(tree(BACKUP) == before, "existing backup: backup folder unchanged (never overwritten)")

# 3. existing backup that is damaged: problem reported, backup untouched, no export
(BACKUP / "level2").write_bytes(b"damaged")
before = tree(BACKUP)
reset()
st = firstrun.run(server.export)
check(st["state"] == "problem" and st["kind"] == "backup" and not exports, "damaged backup: reported as a problem", st)
check(tree(BACKUP) == before, "damaged backup: backup folder unchanged")
shutil.rmtree(BACKUP)

# 4. modified game files and no backup: refused, nothing written, setup page and 503 for base data
write_set(GAME, "modified")
reset()
st = firstrun.run(server.export)
check(st["state"] == "problem" and st["kind"] == "modified" and not exports, "modified: refused", st)
check("27212244" in st["message"] and "Windows" in st["message"] and "Verify" in st["message"], "modified: message names the known build and the fix", st["message"])
check("Restore original" in st["message"] and "another copy of the editor" in st["message"] and paths.display(BACKUP) in st["message"],
      "modified, no backup: the message names the missing saved copy and both ways forward", st["message"])
_page = (paths.static_dir() / "setup.html").read_text(encoding="utf-8")
_m = next((ln for ln in _page.splitlines() if 'case "modified"' in ln), "")
check("Two ways forward" in _m and "Restore original" in _m and "${VERIFY}" in _m and chr(0x2014) not in _m,
      "modified, no backup: the first-start page says it in plain words, keeping the Steam steps", _m)
check(not BACKUP.exists() or not any(BACKUP.iterdir()), "modified: no backup written")
r = client.get("/")
check(b"first start" in r.data, "modified: / serves the setup page")
check(all(b"first start" in client.get(a).data for a in ("/editor", "/play")), "modified: /editor and /play serve the setup page too")
r = client.get("/api/base/meta")
check(r.status_code == 503 and "not set up" in r.get_json()["error"], "modified: base data API answers 503 with a message")
j = client.get("/api/setup").get_json()
check(j["needed"] and j["kind"] == "modified" and j["title"], "modified: /api/setup reports the problem", j)

# 5. missing game folder: problem with the path, then the user enters the right path in the page
ORIG = write_set(GAME, "original")
reset(game_data_dir=str(ROOT / "nowhere" / "scrapscrap_Data"))
st = firstrun.run(server.export)
check(st["state"] == "problem" and st["kind"] == "game_dir" and "editor page" in st["message"] and "config.json" not in st["message"],
      "missing folder: the editor page asks for it (no settings file advice)", st)
r = client.post("/api/setup", json={"game_data_dir": str(ROOT / "nowhere")})
check(r.status_code == 400, "missing folder: a wrong path is rejected", r.get_json())
r = client.post("/api/setup", json={"game_data_dir": str(GAME.parent)})      # the install folder, not scrapscrap_Data
first_start_over()
cfg = json.loads(CFG.read_text())
check(r.status_code == 200 and cfg["game_data_dir"] == str(GAME.resolve()), "setup path: saved to config.json (scrapscrap_Data found inside)", cfg.get("game_data_dir"))
check(cfg["original_sha256"] == ORIG and cfg["pristine_dir"] == str(BACKUP), "setup path: other settings kept")
check(firstrun.STATE["state"] == "ok" and len(exports) == 1 and (BACKUP / "SHA256SUMS").exists(), "setup path: retry makes the backup and the base data", firstrun.STATE)
check(not client.get("/api/setup").get_json()["needed"], "setup path: setup no longer needed")

# 6. the backup folder holds files without checksums: refused, files untouched
shutil.rmtree(BACKUP); BACKUP.mkdir(); (BACKUP / "level2").write_bytes(b"x")
before = tree(BACKUP)
reset()
st = firstrun.run(server.export)
check(st["state"] == "problem" and st["kind"] == "backup" and tree(BACKUP) == before and not exports, "unverified backup folder: refused, untouched", st)

# 7. no config.json at all and no game in the Steam installs searched: a generic config is written, the page asks.
# The Steam installs are injected (paths.steam_roots), so the real registry, Program Files and home are never used.
needs.remove(BACKUP)
real_roots = paths.steam_roots
STEAM = ROOT / "Steam root"                     # a space, like "Program Files (x86)\Steam"
paths.steam_roots = lambda: [ROOT / "no-steam-here", STEAM]
CFG.unlink()
paths._cfg = None
paths._found.clear()
firstrun.STATE.update(state="idle"); needs.remove(BASE); exports.clear()
renames, real_replace = [], paths.replace_retry


def watch_replace(src, dst, *a, **kw):
    """At each rename onto config.json: was there a file already, and is the one renamed in whole JSON."""
    if Path(dst).resolve() == CFG.resolve():
        try:
            whole = isinstance(json.loads(Path(src).read_text(encoding="utf-8")), dict)
        except ValueError:
            whole = False
        renames.append((CFG.exists(), whole))
    return real_replace(src, dst, *a, **kw)


paths.replace_retry = watch_replace
try:
    st = firstrun.run(server.export)
finally:
    paths.replace_retry = real_replace
written = json.loads(CFG.read_text()) if CFG.exists() else {}
check(renames == [(False, True)], "no config: config.json is written whole beside it and renamed into place, never in place "
      "(a reader at that moment would get a part of it, #122)", renames)
check(written.get("game_data_dir") == "" and "SteamLibrary" not in CFG.read_text(), "no config: generic config.json written", written.get("game_data_dir"))
check(st["state"] == "problem" and st["kind"] == "game_dir" and "usual Steam folders" in st["message"], "no config, no Steam: page asks for the folder", st)


# 8. the game is in a second Steam library on another path, listed in the Steam install's libraryfolders.vdf with
# escaped paths as Steam writes them (on Windows: "D:\\Games\\SteamLibrary"); the first library has no game.
def vdf_str(path):
    return str(path).replace("\\", "\\\\").replace('"', '\\"')


lib = ROOT / "other drive" / "Steam Library"
(STEAM / "steamapps").mkdir(parents=True)
(STEAM / "steamapps" / "libraryfolders.vdf").write_text(
    '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"' + vdf_str(STEAM) + '"\n\t\t"label"\t\t""\n\t\t"contentid"\t\t"123"\n'
    '\t\t"totalsize"\t\t"0"\n\t\t"apps"\n\t\t{\n\t\t\t"228980"\t\t"1024"\n\t\t}\n\t}\n'
    '\t"1"\n\t{\n\t\t"path"\t\t"' + vdf_str(lib) + '"\n\t\t"label"\t\t""\n\t}\n}\n', encoding="utf-8")
want = lib / "steamapps" / "common" / "SCRAPSCRAP" / "scrapscrap_Data"
shutil.copytree(GAME, want)
chk("vdf: both libraries parsed, escapes undone", paths.parse_libraryfolders((STEAM / "steamapps" / "libraryfolders.vdf").read_text())
      == [str(STEAM), str(lib)], paths.parse_libraryfolders((STEAM / "steamapps" / "libraryfolders.vdf").read_text()))
CFG.write_text(json.dumps(dict(BASECFG, game_data_dir="")))
paths._cfg = None
paths._found.clear()
firstrun.STATE.update(state="idle"); exports.clear()
st = firstrun.run(server.export)
check(paths.game_data_dir() == want.resolve(), "Steam library: game found", paths.game_data_dir())
check(st["state"] == "ok" and (BACKUP / "SHA256SUMS").exists() and len(exports) == 1, "Steam library: backup and base data made", st)
paths.steam_roots = real_roots

# 9. vdf parsing on literal text: Windows paths with escaped backslashes and quotes, and the pre-2021 format
WIN_VDF = ('"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"C:\\\\Program Files (x86)\\\\Steam"\n\t\t"apps"\n\t\t{\n'
           '\t\t\t"228980"\t\t"123"\n\t\t}\n\t}\n\t"1"\n\t{\n\t\t"path"\t\t"D:\\\\Games\\\\My \\"Steam\\""\n\t}\n}\n')
chk("vdf: Windows paths unescaped", paths.parse_libraryfolders(WIN_VDF) == ["C:\\Program Files (x86)\\Steam", 'D:\\Games\\My "Steam"'],
      paths.parse_libraryfolders(WIN_VDF))
OLD_VDF = '"LibraryFolders"\n{\n\t"TimeNextStatsReport"\t\t"1234"\n\t"ContentStatsID"\t\t"-5"\n\t"1"\t\t"E:\\\\SteamLibrary"\n}\n'
chk("vdf: old format", paths.parse_libraryfolders(OLD_VDF) == ["E:\\SteamLibrary"], paths.parse_libraryfolders(OLD_VDF))

# 10. the standard Steam installs searched on this system (no registry or disk access needed to list them)
if sys.platform == "win32":
    os.environ["ProgramFiles(x86)"] = str(ROOT / "PF86")
    roots = [str(r) for r in paths.steam_roots()]
    chk("Windows: Program Files (x86)\\Steam searched", str(ROOT / "PF86" / "Steam") in roots, roots)
elif sys.platform == "darwin":
    os.environ["HOME"] = str(ROOT / "home")
    roots = [str(r) for r in paths.steam_roots()]
    chk("macOS: ~/Library/Application Support/Steam searched",
        str(ROOT / "home" / "Library" / "Application Support" / "Steam") in roots, roots)
else:
    os.environ["HOME"] = str(ROOT / "home")
    roots = [str(r) for r in paths.steam_roots()]
    chk("Linux: ~/.local/share/Steam and ~/.steam/steam searched",
          str(ROOT / "home" / ".local" / "share" / "Steam") in roots and str(ROOT / "home" / ".steam" / "steam") in roots, roots)

# 11. config.json written by a Windows editor: a byte order mark is accepted, single backslashes get a clear message
CFG.write_bytes(b"\xef\xbb\xbf" + json.dumps(dict(BASECFG, port=8790)).encode())
paths._cfg = None
chk("config with a UTF-8 byte order mark is read", paths.config().get("port") == 8790)
CFG.write_text('{"game_data_dir": "C:\\Games\\SCRAPSCRAP"}', encoding="utf-8")
paths._cfg = None
try:
    paths.config()
    chk("single backslashes: clear error", False, "accepted")
except paths.ConfigError as e:
    chk("single backslashes: clear error", "doubled" in str(e) and "forward slashes" in str(e), str(e))
CFG.write_text(json.dumps(BASECFG))
paths._cfg = None

# 12. base data of an older version is exported again at the next start
BASE.mkdir(parents=True, exist_ok=True)
(BASE / "meta.json").write_text(json.dumps({"format": paths.BASE_FORMAT}))
firstrun._fmt.clear()
chk("current base data: no first-start work", not firstrun.needed())
(BASE / "meta.json").write_text(json.dumps({"format": paths.BASE_FORMAT - 1}))
firstrun._fmt.clear()
chk("older base data: exported again", firstrun.needed())
(BASE / "meta.json").write_text("{}")
firstrun._fmt.clear()
chk("base data without a version (the first one): exported again", firstrun.needed())
(BASE / "meta.json").write_text("not json")
firstrun._fmt.clear()
chk("unreadable base data: exported again", firstrun.needed())


# 13. a game version the editor does not know, no backup, its files are Steam's own: set up automatically
import selfcheck  # noqa: E402


def pb(field, wt, v):
    """One protobuf field (wire type 0 varint or 2 bytes), as in Steam's depot manifests."""
    def varint(n):
        out = bytearray()
        while True:
            out.append((n & 0x7F) | (0x80 if n > 0x7F else 0))
            n >>= 7
            if not n:
                return bytes(out)
    return varint(field << 3 | wt) + (varint(v) if wt == 0 else varint(len(v)) + v)


LIB = ROOT / "Steam Library" / "steamapps"
SGAME = LIB / "common" / "SCRAPSCRAP" / "scrapscrap_Data"
NEWB, DEPOT, MAN = "99999999", "2289801", "5550001"


def fake_library(seed, build=NEWB, manifest=True):
    """A Steam library with the game at Steam build `build`; its depot manifest lists the files as they are now."""
    needs.remove(ROOT / "Steam Library")
    h = write_set(SGAME, seed)
    (SGAME / "globalgamemanagers.assets").write_bytes(blob(f"{seed}-ggm", 1 << 16))
    (SGAME.parent / "GameAssembly.so").write_bytes(b"stand-in for the game's code")
    (LIB / "appmanifest_2289800.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"2289800"\n\t"installdir"\t\t"SCRAPSCRAP"\n\t"buildid"\t\t"' + build + '"\n'
        '\t"InstalledDepots"\n\t{\n\t\t"' + DEPOT + '"\n\t\t{\n\t\t\t"manifest"\t\t"' + MAN + '"\n\t\t\t"size"\t\t"1"\n'
        '\t\t}\n\t}\n}\n', encoding="utf-8")
    if manifest:
        body = b"".join(pb(1, 2, pb(1, 2, f"scrapscrap_Data\\{n}".encode()) + pb(2, 0, (SGAME / n).stat().st_size)
                               + pb(5, 2, hashlib.sha1((SGAME / n).read_bytes()).digest()))
                        for n in ("level2", "sharedassets2.assets", "globalgamemanagers.assets"))
        (LIB / "depotcache").mkdir(parents=True, exist_ok=True)
        (LIB / "depotcache" / f"{DEPOT}_{MAN}.manifest").write_bytes((0x71F617D0).to_bytes(4, "little")
                                                                  + len(body).to_bytes(4, "little") + body)
    return h


selfcheck_ok = [True]
real_selfcheck = selfcheck.run
selfcheck.run = lambda src, gdir, log=print, say=None: ((True, [dict(ok=True, check="stub", detail="stubbed here")]) if selfcheck_ok[0] else
                                              (False, [dict(ok=False, check="scripts", detail="12 script components without a class")]))
NEWBACKUP, NEWBASE = ROOT / f"backup-{NEWB}", CFG.parent / "data" / f"base-{NEWB}"
RECORD, RESULT = CFG.parent / "data" / "builds.json", CFG.parent / "data" / "first_start.json"


def fresh_unknown(**cfg):
    """Settings for the fake library, no backup (BACKUP is the configured folder), no per-version folders yet."""
    for d in (BACKUP, NEWBACKUP, NEWBASE):
        needs.remove(d)
    RECORD.unlink(missing_ok=True)
    paths.KNOWN_BUILDS.pop(f"linux-{NEWB}", None)
    reset(game_data_dir=str(SGAME), **cfg)
    gamesetup._job = None


NEWH = fake_library("steam-new")
fresh_unknown()
st = firstrun.run(server.export)
cfg = json.loads(CFG.read_text())
chk("unknown version: first start sets the editor up", st["state"] == "ok" and len(exports) == 1, st)
chk("unknown version: the backup is backup-<build>, beside the configured folder, with checksums",
    all((NEWBACKUP / f).read_bytes() == (SGAME / f).read_bytes() for f in FILES) and (NEWBACKUP / "SHA256SUMS").is_file()
    and not BACKUP.exists(), sorted(p.name for p in ROOT.iterdir()))
rec = json.loads(RECORD.read_text()) if RECORD.exists() else {}
chk("unknown version: recorded as checked on this computer, with the three hashes",
    list(rec) == [f"linux-{NEWB}"] and len(rec[f"linux-{NEWB}"]["sha256"]) == 3
    and paths.KNOWN_BUILDS[f"linux-{NEWB}"]["verified"] == "self-check", rec)
chk("unknown version: the settings name the new backup and per-version base data",
    Path(cfg["pristine_dir"]).name == NEWBACKUP.name and "{build}" in cfg["base_cache_dir"] and cfg["game_data_dir"] == str(SGAME), cfg)
chk("unknown version: base data read, no first-start work left, no problem recorded",
    (NEWBASE / "meta.json").is_file() and not firstrun.needed() and not RESULT.exists())
chk("unknown version: the setup job's steps are kept for the page", (gamesetup.job() or {}).get("state") == "done", gamesetup.job())

# 14. the same, but the files are not Steam's own, or Steam's record is missing, or a self-check fails
fake_library("steam-new")
(SGAME / "level2").write_bytes(blob("an editor level", 1 << 20))
fresh_unknown()
before = json.loads(CFG.read_text())
st = firstrun.run(server.export)
chk("not Steam's own: refused, says which file and to verify in Steam",
    st["state"] == "problem" and st["kind"] == "modified" and "level2" in st["message"] and "not Steam's own" in st["message"]
    and "Verify" in st["message"] and not exports, st)
chk("not Steam's own: nothing written (no backup, no record, settings unchanged)",
    not NEWBACKUP.exists() and not BACKUP.exists() and not RECORD.exists() and json.loads(CFG.read_text()) == before)
chk("not Steam's own: the reason is kept for the tests' SKIP message",
    RESULT.is_file() and json.loads(RESULT.read_text())["kind"] == "modified")

fake_library("steam-new", manifest=False)
fresh_unknown()
st = firstrun.run(server.export)
chk("no Steam record: refused, says Steam's record was not found and names the known builds",
    st["kind"] == "modified" and "Steam's" in st["message"] and "not found" in st["message"] and "27212244" in st["message"]
    and "Verify" in st["message"] and not NEWBACKUP.exists(), st["message"])

fake_library("steam-new")
fresh_unknown()
selfcheck_ok[0] = False
st = firstrun.run(server.export)
selfcheck_ok[0] = True
chk("a self-check fails: not supported yet, names the failed check",
    st["kind"] == "unsupported" and st["title"] == "This game version is not supported yet" and "scripts" in st["message"]
    and not exports, st)
chk("a self-check fails: settings and record unchanged (the new backup folder is kept)",
    json.loads(CFG.read_text())["pristine_dir"] == str(BACKUP) and not RECORD.exists() and NEWBACKUP.is_dir())
j = client.get("/api/setup").get_json()
chk("a self-check fails: /api/setup gives the job's log to the page",
    j["kind"] == "unsupported" and j["job"] and any("scripts" in ln for ln in j["job"]["log"]), j)

# 15. a backup of an older version, the game was updated: the page offers the setup and runs it on request
OLDB = "11111111"
OLDH = write_set(ROOT / "old-originals", "steam-old")
fake_library("steam-new")
fresh_unknown()
paths.KNOWN_BUILDS[f"linux-{OLDB}"] = dict(label="Linux", platform="linux", steam_build=OLDB, binary="GameAssembly.so",
                                          verified="author", sha256=dict(OLDH, **{"globalgamemanagers.assets": "0" * 64}))
shutil.copytree(ROOT / "old-originals", BACKUP)
(BACKUP / "SHA256SUMS").write_text("".join(f"{OLDH[f]}  {f}\n" for f in FILES))
old = tree(BACKUP)
reset(game_data_dir=str(SGAME), base_cache_dir="data/base-{build}")
st = firstrun.run(server.export)
chk("updated game: the first start offers the setup for the new version",
    st["state"] == "problem" and st["kind"] == "update" and st["offer"] == {"build": NEWB} and NEWB in st["title"]
    and OLDB in st["message"] and "move" not in st["message"].lower() and not exports, st)
chk("updated game: nothing written until asked", not NEWBACKUP.exists() and not RECORD.exists() and tree(BACKUP) == old)
r = client.post("/api/setup", json={"set_up": True})
first_start_over()
cfg = json.loads(CFG.read_text())
chk("updated game: the setup runs from the page and finishes", r.status_code == 200 and firstrun.STATE["state"] == "ok"
    and len(exports) == 1 and not client.get("/api/setup").get_json()["needed"], firstrun.STATE)
chk("updated game: new backup beside the old one, settings switched", (NEWBACKUP / "SHA256SUMS").is_file()
    and Path(cfg["pristine_dir"]).name == NEWBACKUP.name and (CFG.parent / "data" / f"base-{NEWB}" / "meta.json").is_file(), cfg)
chk("updated game: the old backup is untouched", tree(BACKUP) == old)

# 16. updated game whose new files are not Steam's own: no offer, the reason instead
fake_library("steam-new")
(SGAME / "sharedassets2.assets").write_bytes(blob("an editor level", 6 << 20))
NEWBASE = CFG.parent / "data" / f"base-{NEWB}"
fresh_unknown(base_cache_dir="data/base-{build}")
shutil.copytree(ROOT / "old-originals", BACKUP)
(BACKUP / "SHA256SUMS").write_text("".join(f"{OLDH[f]}  {f}\n" for f in FILES))
reset(game_data_dir=str(SGAME), base_cache_dir="data/base-{build}")
st = firstrun.run(server.export)
chk("updated game, files not Steam's own: no offer, says which file and to verify in Steam",
    st["kind"] == "update" and not st["offer"] and "sharedassets2.assets" in st["message"] and "Verify" in st["message"], st)
r = client.post("/api/setup", json={"set_up": True})
first_start_over()
chk("updated game, files not Steam's own: set_up anyway stops before writing",
    firstrun.STATE["state"] == "problem" and not NEWBACKUP.exists(), firstrun.STATE)
paths.KNOWN_BUILDS.pop(f"linux-{OLDB}", None)
paths.KNOWN_BUILDS.pop(f"linux-{NEWB}", None)

# 18. macOS: the game is an app bundle (data in scrapscrap.app/Contents/Resources/Data, code a universal binary in
# Contents/Frameworks); found in a Steam library, checked against Steam's record by the bundle's paths, set up
import struct  # noqa: E402
MLIB = ROOT / "Mac Steam" / "steamapps"
MAPP = MLIB / "common" / "SCRAPSCRAP" / "scrapscrap.app"
MDATA = MAPP / "Contents" / "Resources" / "Data"
MACB = "88888888"


def fat(slices):
    """A universal Mach-O: fat header, then each (cpu type, bytes) slice at a 4096 aligned offset."""
    head, body, off = struct.pack(">II", 0xCAFEBABE, len(slices)), b"", 4096
    for cpu, data in slices:
        head += struct.pack(">iiIII", cpu, 0, off + len(body), len(data), 12)
        body += data + b"\0" * (-len(data) % 4096)
    return head + b"\0" * (4096 - len(head)) + body


def mac_library(seed):
    needs.remove(ROOT / "Mac Steam")
    write_set(MDATA, seed)
    (MDATA / "globalgamemanagers.assets").write_bytes(blob(f"{seed}-ggm", 1 << 16))
    (MAPP / "Contents" / "Frameworks").mkdir(parents=True)
    (MAPP / "Contents" / "Frameworks" / "GameAssembly.dylib").write_bytes(fat([(0x01000007, b"x86_64 code"), (0x0100000C, b"arm64 code")]))
    (MLIB / "appmanifest_5279840.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"5279840"\n\t"installdir"\t\t"SCRAPSCRAP"\n\t"buildid"\t\t"' + MACB + '"\n'
        '\t"InstalledDepots"\n\t{\n\t\t"5279843"\n\t\t{\n\t\t\t"manifest"\t\t"777"\n\t\t}\n\t}\n}\n', encoding="utf-8")
    body = b"".join(pb(1, 2, pb(1, 2, f"scrapscrap.app/Contents/Resources/Data/{n}".encode()) + pb(2, 0, (MDATA / n).stat().st_size)
                           + pb(5, 2, hashlib.sha1((MDATA / n).read_bytes()).digest()))
                    for n in ("level2", "sharedassets2.assets", "globalgamemanagers.assets"))
    (MLIB.parent / "depotcache").mkdir(parents=True, exist_ok=True)          # macOS: Steam/depotcache
    (MLIB.parent / "depotcache" / "5279843_777.manifest").write_bytes((0x71F617D0).to_bytes(4, "little")
                                                                      + len(body).to_bytes(4, "little") + body)


mac_library("steam-mac")
chk("mac: the app bundle's data folder is found in the Steam library", paths.find_game_data_dir([ROOT / "Mac Steam"]) == MDATA.resolve(),
    paths.find_game_data_dir([ROOT / "Mac Steam"]))
chk("mac: platform, install folder and code found from the data folder",
    paths.game_platform(MDATA) == "mac" and paths.install_dir(MDATA) == MAPP.parent
    and paths.game_binary(MDATA) == MAPP / "Contents" / "Frameworks" / "GameAssembly.dylib",
    (paths.game_platform(MDATA), paths.install_dir(MDATA), paths.game_binary(MDATA)))
import platform as _pf  # noqa: E402
want = b"arm64 code" if _pf.machine().lower() in ("arm64", "aarch64") else b"x86_64 code"
chk("mac: one processor's copy is cut out of the universal binary", paths.game_code(paths.game_binary(MDATA)) == want,
    paths.game_code(paths.game_binary(MDATA))[:20])
plain = ROOT / "plain.so"
plain.write_bytes(b"\x7fELF not universal")
chk("mac: other binaries are read unchanged", paths.game_code(plain) == b"\x7fELF not universal")
import gamefiles  # noqa: E402
chk("mac: Steam's build number and record are found for the bundle",
    gamefiles.steam_build_of(MDATA) == MACB and gamesetup.steam_verified(MDATA) == (True, None), gamesetup.steam_verified(MDATA))
for given in (MAPP.parent, MAPP):
    reset(game_data_dir="")
    err = firstrun.set_game_dir(str(given))
    chk(f"mac: choosing {given.name} on the page finds the data folder",
        err is None and json.loads(CFG.read_text())["game_data_dir"] == str(MDATA.resolve()), err)
MACBACKUP = ROOT / f"backup-{MACB}"
needs.remove(MACBACKUP)
fresh_unknown()
reset(game_data_dir=str(MDATA))
st = firstrun.run(server.export)
rec = json.loads(RECORD.read_text()) if RECORD.exists() else {}
chk("mac: a game version the editor does not know is set up on first start", st["state"] == "ok" and f"mac-{MACB}" in rec, (st, rec))
chk("mac: the backup is made outside the app bundle", (MACBACKUP / "SHA256SUMS").is_file()
    and not any(p.name.startswith("backup") for p in MAPP.rglob("*")), sorted(p.name for p in ROOT.iterdir()))
chk("mac: the game's process name is known", "scrapscrap" in [n.lower() for n in paths.DEFAULTS["game_process_names"]])
paths.KNOWN_BUILDS.pop(f"mac-{MACB}", None)
selfcheck.run = real_selfcheck

# 17. the server's start-up lines: no development server warning, request logging kept
import logging  # noqa: E402
seen = []
h = logging.Handler()
h.emit = lambda rec: seen.append(rec.getMessage())
wl = logging.getLogger("werkzeug")
wl.addHandler(h)
wl.setLevel(logging.INFO)
server.quiet_server_banner()
wl.info("\x1b[31mWARNING: This is a development server. Do not use it in a production deployment.\x1b[0m\n * Running on http://127.0.0.1:8765")
wl.info("\x1b[33mPress CTRL+C to quit\x1b[0m")
wl.info('127.0.0.1 - - [11/Dec/2026 09:00:00] "GET /api/setup HTTP/1.1" 200 -')
wl.info('127.0.0.1 - - [11/Dec/2026 09:00:01] "GET /api/install/job HTTP/1.1" 200 -')
wl.info('127.0.0.1 - - [11/Dec/2026 09:00:02] "POST /api/setup HTTP/1.1" 200 -')
wl.info('127.0.0.1 - - [11/Dec/2026 09:00:03] "GET /api/setup HTTP/1.1" 500 -')
wl.info('127.0.0.1 - - [11/Dec/2026 09:00:04] "GET /api/levels HTTP/1.1" 200 -')
wl.removeHandler(h)
chk("server start: Flask's warning and banner dropped, answered progress polls dropped, other requests logged",
    len(seen) == 3 and "POST /api/setup" in seen[0] and '/api/setup HTTP/1.1" 500' in seen[1] and "GET /api/levels" in seen[2], seen)


# 19. nothing is copied before the user agrees: at launch a first start that would make the backup waits for the
# page's button (state "waiting", with what it is about to do); one that copies nothing runs at once
def settle():
    first_start_over()


needs.remove(BACKUP)
reset()
r = server.launch_first_start("http://127.0.0.1:1/")
p = firstrun.STATE.get("plan") or {}
chk("launch, no backup yet: the first start waits, nothing copied or read into base data",
    r == "waiting" and firstrun.STATE["state"] == "waiting" and not BACKUP.exists() and not exports, (r, firstrun.STATE))
chk("launch, no backup yet: the plan names the game's install folder, where the copy goes and its size",
    p.get("game_dir") == str(GAME.parent.resolve()) and p.get("copy_dir") == str(BACKUP.resolve().parent)
    and p.get("size") == 7 << 20 and (p.get("free") is None or p["free"] > 0), p)
j = client.get("/api/setup").get_json()
chk("waiting: /api/setup reports it, / serves the setup page",
    j["needed"] and j["state"] == "waiting" and j["plan"] == p and b"Before we start" in client.get("/").data, j)
r = client.post("/api/setup", json={"start": False})
chk("waiting: Try again ({start: false}) still starts nothing",
    r.status_code == 200 and r.get_json()["state"] == "waiting" and not BACKUP.exists() and not exports, r.get_json())
r = client.post("/api/setup", json={"game_data_dir": str(GAME.parent), "start": False})
chk("waiting: choosing a folder saves it and starts nothing",
    r.status_code == 200 and r.get_json()["state"] == "waiting" and json.loads(CFG.read_text())["game_data_dir"] == str(GAME.resolve())
    and not BACKUP.exists() and not exports, r.get_json())
r = client.post("/api/setup", json={})
settle()
chk("waiting: the start button (POST {}) runs the first start: backup and base data",
    r.status_code == 200 and firstrun.STATE["state"] == "ok" and (BACKUP / "SHA256SUMS").exists() and len(exports) == 1, firstrun.STATE)
chk("done: setup no longer needed, plan cleared", not client.get("/api/setup").get_json()["needed"] and firstrun.STATE["plan"] is None)
chk("launch, set up already: nothing to do", server.launch_first_start("http://127.0.0.1:1/") is None)
reset()                                          # the backup is there, the base data is not: only checks and reads
t = server.launch_first_start("http://127.0.0.1:1/")
t.join(20) if hasattr(t, "join") else None
chk("launch with a backup: runs at once (copies nothing)", hasattr(t, "join") and firstrun.STATE["state"] == "ok" and len(exports) == 1,
    (t, firstrun.STATE))
needs.remove(BACKUP)
reset(game_data_dir=str(ROOT / "nowhere"))
t = server.launch_first_start("http://127.0.0.1:1/")
t.join(20) if hasattr(t, "join") else None
chk("launch, game not found: runs at once and asks for the folder",
    hasattr(t, "join") and firstrun.STATE["kind"] == "game_dir" and not BACKUP.exists(), firstrun.STATE)
page = (Path(server.paths.static_dir()) / "setup.html").read_text(encoding="utf-8")
chk("the setup page has the before, running and ready screens and a More detail section",
    all(s in page for s in ('id="before"', 'id="running"', 'id="ready"', "<summary>More detail</summary>", "Set up the editor")))

# 20. Try a level now: the Ready screen's welcome level (server.WELCOME_EXAMPLE, GET /api/welcome, the /welcome page)
chk("welcome: the named example is shipped in levels/examples",
    (server.examples_dir() / server.WELCOME_EXAMPLE).is_file(), server.WELCOME_EXAMPLE)
reset()                                          # not set up: nothing offered, no error
j = client.get("/api/welcome")
chk("welcome: while the editor is not set up, nothing is offered (no error)",
    j.status_code == 200 and j.get_json()["available"] is False, j.get_json())
fake_export()                                    # set up now (stub base data)
firstrun.STATE.update(state="ok")
real_entries, real_info = server.example_entries, server.build_info
entry = dict(file=server.WELCOME_EXAMPLE, name="welcome-test", description="", already=None)
server.example_entries = lambda: [entry]
j = client.get("/api/welcome").get_json()
chk("welcome: offered with its file and level name, not imported yet",
    j["available"] and j["file"] == server.WELCOME_EXAMPLE and j["name"] == "welcome-test" and j["level"] is None and j["build"] is None, j)
entry["already"] = "welcome-test"
server.build_info = lambda n: dict(level=n, installable=True, up_to_date=True)
j = client.get("/api/welcome").get_json()
chk("welcome: an imported level is named with its build state (the page skips the build when it is up to date)",
    j["available"] and j["level"] == "welcome-test" and j["build"] == dict(level="welcome-test", installable=True, up_to_date=True), j)
was = server.WELCOME_EXAMPLE
server.WELCOME_EXAMPLE = "not-shipped.scrapworld"
j = client.get("/api/welcome")
chk("welcome: a setting that names a file that is not there offers nothing, without an error",
    j.status_code == 200 and j.get_json()["available"] is False, j.get_json())
server.WELCOME_EXAMPLE = was


def broken():
    raise OSError("unreadable")


entry["already"] = None
real_pic = server.welcome_preview_bytes
server.welcome_preview_bytes = lambda: None
j = client.get("/api/welcome").get_json()
r = client.get("/api/welcome/preview.png")
chk("welcome picture: none when the example has none (the page then shows only the text)",
    j["available"] and j["preview"] is None and r.status_code == 404, (j, r.status_code))
PNG = b"\x89PNG\r\n\x1a\n" + b"stand-in"
server.welcome_preview_bytes = lambda: PNG
j = client.get("/api/welcome").get_json()
r = client.get("/api/welcome/preview.png")
chk("welcome picture: the example's own preview is served and named in /api/welcome",
    j["preview"] == "/api/welcome/preview.png" and r.status_code == 200 and r.data == PNG and r.mimetype == "image/png", (j, r.status_code))
server.welcome_preview_bytes = real_pic
chk("welcome picture: the real lookup gives nothing (no error) when the example cannot be read",
    client.get("/api/welcome/preview.png").status_code == 404)
server.example_entries = broken
j = client.get("/api/welcome")
chk("welcome: examples that cannot be read offer nothing, without an error",
    j.status_code == 200 and j.get_json()["available"] is False, j.get_json())
server.example_entries, server.build_info = real_entries, real_info
r = client.get("/welcome")
chk("welcome: /welcome serves the first-start page (a reload during Try a level now comes back to it)",
    r.status_code == 200 and b"Try a level now" in r.data and b"api.welcome()" in r.data, r.status_code)
JS = Path(server.paths.static_dir()) / "js"
flowjs, apijs = (JS / "playflow.js").read_text(encoding="utf-8"), (JS / "api.js").read_text(encoding="utf-8")
chk("welcome: the page runs the shared build-and-install steps (playflow.js, as the player page does) and imports for playing",
    'import { playFlow } from "/static/js/playflow.js"' in page and "flow.run(prepare)" in page and "flow.resume(level, prepare)" in page
    and "api.playImport(w.file)" in page and '"/api/play/import"' in apijs and "/api/welcome?t=" in apijs)
chk("welcome: Cancel while the level is being built, and no question; cancelled said in place, not as an error, with "
    "Try again; a build that had finished first is not put in the game",
    'id="tcancel"' in page and '<span>Cancel</span><span>Cancelling...</span>' in page and "await flow.cancel()" in page and 'problem("The build was cancelled"' in page
    and 'cancelled(retry, finished, note = "")' in page and '$("tptitle").classList.toggle("err", !cancelled);' in page
    and 'problem("The build had finished before it could be cancelled"' in page and "confirm(" not in page)
chk("welcome: the shared steps cancel the build they follow, and stop after it on a Cancel even when it had finished",
    "async function cancel()" in flowjs and "api.buildCancel(following)" in flowjs and 'ev.cancelled(again, true, "")' in flowjs
    and 'ev.cancelled(again, false, "")' in flowjs and '"/api/build/cancel"' in apijs)
chk("welcome: after a reload the shared steps take the server's word that the build was cancelled (the progress answer's "
    "last), and pass on what the server adds to a cancelled build",
    "if (end.cancelled === true) ev.cancelled(again, false, \"\");" in flowjs and "p.last.level === name" in flowjs
    and "ev.cancelled(again, false, cancelNote(settled.r));" in flowjs and "r.restore_problem" in flowjs and "r.leftover" in flowjs)
chk("welcome: the shared steps use the editor's build, progress and install routes",
    all(s in flowjs for s in ("api.build(name)", "api.buildProgress()", "api.installStatus(name)", "api.install(name)", "api.installJob()"))
    and all(s in apijs for s in ("/api/levels/${enc(name)}/build", "/api/build/progress", '"/api/install"', '"/api/install/job"', "/api/install/status")))
chk("welcome: the done screen says how to play and offers Try more levels and Edit this level, and names the restore controls",
    all(s in page for s in ('<div id="tnext"></div>', 'nextSteps({ what: "The welcome level" })', 'id="tmore">Try more levels', 'id="tedit">Edit this level',
                            "you can change it and build it again", "PUT THE ORIGINAL GAME", "Restore original", 'id="tryoffer"',
                            "Open the editor", 'id="levels">See all levels', 'location.href = "/play#/levels"', "/editor?level=")))
chk("welcome picture: on the Ready, progress and done screens, with an alt text, above the text in a narrow window",
    page.count('<img class="pic hidden" alt="Map of the welcome level, seen from above">') == 3
    and "@media (max-width: 560px) { .setup .withpic { flex-direction: column;" in page and "onerror" in page)

# ---- the physics check at the end of the set-up (server.physics_check, tools/physics_check.py; its causes are in
# editor/tests/test_physics_check.py): it never keeps the set-up from completing
print("the physics check at the end of the set-up")
OK_AV = dict(available=True, engine="Box3D 0.1.0", cause=None, user_fixable=False, why="", step="", detail="")
FIX_AV = dict(available=False, engine=None, cause="library-missing", user_fixable=True, why="Why.", step="Step.", detail="Box3D: none; MuJoCo is not installed")
AUTHOR_AV = dict(FIX_AV, cause="library-unknown", user_fixable=False)
chk("set-up log line: ready, with the engine", firstrun.physics_line(OK_AV) == "Physics: ready (Box3D 0.1.0)")
chk("set-up log line: not available, with the cause and the technical reasons",
    firstrun.physics_line(FIX_AV) == "Physics: not available (library-missing). Box3D: none; MuJoCo is not installed")
chk("set-up log line: an answer it cannot read is could not be checked, not an error",
    firstrun.physics_line(None) == "Physics: could not be checked")
real_pc, said, lines = server.physics_check, [], []
real_ready, real_print = server.say_ready, print
server.say_ready = lambda: said.append(1)
try:
    for what, answer, want in (("the physics ready", lambda: OK_AV, "Physics: ready (Box3D 0.1.0)"),
                               ("a cause the user can fix", lambda: FIX_AV, "Physics: not available (library-missing)"),
                               ("a cause only the author can fix", lambda: AUTHOR_AV, "Physics: not available (library-unknown)"),
                               ("the check crashing", lambda: 1 / 0, "Physics: could not be checked")):
        needs.remove(BACKUP)
        reset()
        server.physics_check = answer
        del said[:], lines[:]
        server.print = lambda *a, **k: lines.append(" ".join(str(x) for x in a))
        try:
            st = server._first_start()
        finally:
            del server.print
        chk(f"set-up with {what}: it completes all the same (state ok, the editor says it is ready)",
            st["state"] == "ok" and said == [1] and not firstrun.needed(), (st["state"], said))
        chk("  and the log has the line", any(want in x for x in lines), lines)
        chk("  the set-up's state holds nothing of it (the page and every build ask again)",
            not any("physics" in str(k).lower() or "physics" in str(v).lower() for k, v in server.setup_state().items()))
finally:
    server.physics_check, server.say_ready = real_pc, real_ready
page = (Path(server.paths.static_dir()) / "setup.html").read_text(encoding="utf-8")
chk("set-up page: before the start button, one plain bullet says the physics is checked too",
    '<li id="bphys"><b>The editor checks it can use physics,</b>' in page
    and page.index('id="bphys"') < page.index('id="begin"'))
chk("set-up page: it asks the server at the end of a set-up it followed, and shows only a cause the user can fix",
    "else if (seen) physicsThenReady(); else readyScreen();" in page and "fetch(`/api/physics?t=" in page
    and "if (p && !p.available && p.user_fixable) {" in page)
chk("set-up page: that screen stays in the page, with the next step, Try again and Continue without physics",
    all(x in page for x in ('<div id="physics" class="hidden">', "The editor is set up, but it cannot use physics yet",
                            '`${p.step} Then press Try again.`', 'id="phretry">Try again</button>',
                            'id="phskip">Continue without physics</button>', '"physics", "ready"',
                            '$("phskip").addEventListener("click", () => { $("perr").textContent = ""; readyScreen(); });')))
chk("set-up page: success, a cause only the author can fix and a check that did not answer are a More detail line only",
    all(x in page for x in ("physLine = `Physics: ready (${p.engine})`", 'physLine = "Physics: could not be checked.',
                            "physLine = `Physics: not available. ${p.why} ${p.step}", "detail(physLine);")))
chk("set-up page: no pip advice of its own", "pip" not in page)

print(f"{'all passed' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
