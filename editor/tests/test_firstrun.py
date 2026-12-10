# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the first start (firstrun.py and the server's setup routes) against stand-in folders in a temporary
directory (never the real game). The base data export is replaced by a stub that writes an empty meta.json.

Run: python -I editor/tests/test_firstrun.py
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="scrapedit-firstrun-test-"))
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
BASECFG = dict(game_data_dir=str(GAME), pristine_dir=str(BACKUP), levels_dir=str(ROOT / "levels"), original_sha256=ORIG,
               base_cache_dir=str(BASE), install_log=str(ROOT / "install_log.json"), game_process_names=["fake-scrapgame-x"])
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths      # noqa: E402
import firstrun   # noqa: E402
import server     # noqa: E402

exports = []


def fake_export():
    exports.append(1)
    BASE.mkdir(parents=True, exist_ok=True)
    (BASE / "meta.json").write_text(json.dumps({"format": server.paths.BASE_FORMAT}))


server.export = fake_export
client = server.app.test_client()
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
    shutil.rmtree(BASE, ignore_errors=True)
    firstrun.STATE.update(state="idle", kind=None, title="", message="", phase="", done=0, total=0)
    exports.clear()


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
check(b"first start" not in r.data and r.status_code == 200, "fresh: / serves the editor afterwards")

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
check(not BACKUP.exists() or not any(BACKUP.iterdir()), "modified: no backup written")
r = client.get("/")
check(b"first start" in r.data, "modified: / serves the setup page")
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
for _ in range(200):
    if firstrun.STATE["state"] != "running":
        break
    import time; time.sleep(0.05)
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
shutil.rmtree(BACKUP, ignore_errors=True)
real_roots = paths.steam_roots
STEAM = ROOT / "Steam root"                     # a space, like "Program Files (x86)\Steam"
paths.steam_roots = lambda: [ROOT / "no-steam-here", STEAM]
CFG.unlink()
paths._cfg = None
paths._found.clear()
firstrun.STATE.update(state="idle"); shutil.rmtree(BASE, ignore_errors=True); exports.clear()
st = firstrun.run(server.export)
written = json.loads(CFG.read_text()) if CFG.exists() else {}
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

shutil.rmtree(ROOT, ignore_errors=True)
print(f"{'all passed' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
