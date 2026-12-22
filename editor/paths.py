# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the editor finds things. No absolute paths in code: everything comes from config.json, and relative paths in
it resolve against the folder holding config.json. The environment variable SCRAPEDIT_CONFIG can point to another
config file (used by the tests to aim the installer at a stand-in game folder).

Which config.json: SCRAPEDIT_CONFIG if set; else, with a data root (editor/dataroot.py: SCRAPEDIT_DATA_ROOT, which the
packaged app sets to a per-user folder), config.json in the data root, whose defaults keep every folder inside it
(DEFAULTS_ROOT); else editor/config.json in a source checkout, or beside the exe when frozen without a data root.
Read-only assets (static/) come from the bundle when frozen. A missing config.json is written with the defaults on
first use.

game_data_dir may be empty: then the standard Steam locations are searched (find_game_data_dir), and if the game is
not found there the first-start page asks for the folder.
"""
import json
import os
import re
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
SRC_DIR = Path(__file__).resolve().parent
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else SRC_DIR          # config.json, writable data
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", SRC_DIR.parent)) / "editor" if FROZEN else SRC_DIR   # static assets
import dataroot  # noqa: E402  (no imports of its own beyond the standard library)

DATA_ROOT = None if os.environ.get("SCRAPEDIT_CONFIG") else dataroot.from_env()
CONFIG_FILE = (Path(os.environ["SCRAPEDIT_CONFIG"]).resolve() if os.environ.get("SCRAPEDIT_CONFIG")
               else DATA_ROOT / "config.json" if DATA_ROOT else APP_DIR / "config.json")

# Version of the editor's base data (editor/export_base.py). Base data of an older version is exported again from
# the backup at the next start (firstrun.needed). 2: the map's cliffs as plan outlines ("cliffs"). 3: the collision
# box of each piece template (shapes.npz, tools/shapes.py). 4: pile heights (pileh.f32, puzzle and relic cover) and the
# pile volume calibration measured on the boxes builds use (tools/shapes.py EXPORT = ACTIVE).
BASE_FORMAT = 4

DEFAULTS = {
    "game_data_dir": "",          # empty: look in the standard Steam locations
    "pristine_dir": "../backup",
    "levels_dir": "../levels",
    "base_cache_dir": "data/base-{build}",     # {build}: Steam build of the original files, one folder per game version
    "tools_dir": "../tools",
    "port": 8765,
    # installer: other folders holding builds (each subfolder with level2 + sharedassets2.assets), the game's process
    # names, the hashes of the shipped files (a first backup is only taken from files that match), the install log
    "build_dirs_extra": ["../out"],
    "game_process_names": ["scrapscrap.x86_64", "scrapscrap.exe", "ScrapScrap"],
    # "original_sha256": {"level2": ..., "sharedassets2.assets": ...} may add one more accepted set of shipped files
    "install_log": "data/install_log.json",
    # Not written here on purpose: "indexed_build_off": true makes builds read sharedassets2 whole instead of through
    # its index (tools/gamefile_index.py enabled). The 1.4.1 key "indexed_build" is ignored: 1.4.1 wrote it as false
    # into every new config.json, so a saved false says nothing about what the user chose.
}
# A data root's own config.json: every folder inside the data root and nothing that depends on where the program is,
# so every copy and version of the app reads it the same way (no tools_dir: the program's own tools folder is used).
DEFAULTS_ROOT = dict({k: v for k, v in DEFAULTS.items() if k != "tools_dir"}, **dataroot.ROOT_LAYOUT)
if DATA_ROOT:
    DEFAULTS = DEFAULTS_ROOT

# The shipped game files the editor knows, per platform. Both platforms of one Steam build hold the same level: the
# same object ids, names, scene paths, positions, scrap pieces, links and terrain heights. They differ only in the
# script pointers (m_Script path ids into each platform's own globalgamemanagers.assets), shader code, and float noise
# in a few skinned mesh bind poses and bone rotations. A level authored against one means the same on the other, but
# each build must be made from the pristine files of the platform it is installed into.
KNOWN_BUILDS = {
    # key: build key stored in stats and base meta ("linux" and "windows" are Steam build 27212244, kept for old records)
    "linux": dict(label="Linux", platform="linux", steam_build="27212244", binary="GameAssembly.so", sha256={
        "level2": "beafc57e43ad3f5b6e213cc5badb856e43f0f6173e159e6ebdefc754bfdceadf",
        "sharedassets2.assets": "ce3ae49196184692e27c9c1b29831e11b877b6e15aab729a0deb02b73360e12f",
        "globalgamemanagers.assets": "ffd398ebcc86fe5c6c7834f4610383e6267cae46db1ca268e662ad58e951f8a9"}),
    "windows": dict(label="Windows", platform="windows", steam_build="27212244", binary="GameAssembly.dll", sha256={
        "level2": "bc7be323914309b97de7129d2bc4644dec3bdcadaf0848d932ab01ebb24957af",
        "sharedassets2.assets": "7a150b1b9e0558fd95345b7c0920b9a54c33bc1f5d8c944c3c352cb44d1aa13f",
        "globalgamemanagers.assets": "47b2c2b4f427640057ee7d9bdf98eb2866667753eaec20b07063e89ef12d3ef8"}),
    "linux-27292262": dict(label="Linux", platform="linux", steam_build="27292262", binary="GameAssembly.so", sha256={
        "level2": "8b54f9e20237bece98f79d8f06bce8108d2f0e7d8667deff62e05467f44380a7",
        "sharedassets2.assets": "7345f7bce554f0cc1785b2f7ac290365e75bc20b0f7130ca83d6260132c6a383",
        "globalgamemanagers.assets": "eea05e635f3b1f96eb0e502f0503cd31a0d9182c01b06aeec9bb1d276d38d376"}),
}
for _b in KNOWN_BUILDS.values():
    _b["verified"] = "author"                            # checked by the editor's author on that version
AUTHOR_BUILDS = frozenset(KNOWN_BUILDS)
PLATFORM_BINARY = {"linux": "GameAssembly.so", "windows": "GameAssembly.dll", "mac": "GameAssembly.dylib"}
# On macOS the game is an app bundle: its data folder is scrapscrap.app/Contents/Resources/Data and its code is
# scrapscrap.app/Contents/Frameworks/GameAssembly.dylib, a universal (x86_64 + arm64) library.
MAC_DATA = ("Contents", "Resources", "Data")
_HEX64 = frozenset("0123456789abcdef")


def local_builds_file():
    """Game versions this editor adopted itself after its self-checks (editor/selfcheck.py), next to the base data
    (setting builds_file, default data/builds.json beside the settings file)."""
    raw = None
    try:
        if CONFIG_FILE.exists():
            raw = read_config_file().get("builds_file")
    except Exception:                                    # noqa: BLE001 (a broken settings file is reported elsewhere)
        raw = None
    p = Path(raw or "data/builds.json").expanduser()
    return (p if p.is_absolute() else CONFIG_FILE.parent / p).resolve()


def load_local_builds():
    """Add the self-checked game versions from local_builds_file() to KNOWN_BUILDS (author entries are never replaced;
    malformed entries are ignored)."""
    f = local_builds_file()
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for k, v in (d.items() if isinstance(d, dict) else ()):
        try:
            ok = (k not in AUTHOR_BUILDS and v["platform"] in PLATFORM_BINARY and str(v["steam_build"]).isdigit()
                  and all(isinstance(v["sha256"][n], str) and len(v["sha256"][n]) == 64 and set(v["sha256"][n]) <= _HEX64
                          for n in ("level2", "sharedassets2.assets", "globalgamemanagers.assets")))
        except (KeyError, TypeError):
            ok = False
        if ok:
            KNOWN_BUILDS[k] = dict(label=PLATFORM_LABEL[v["platform"]], platform=v["platform"],
                                   steam_build=str(v["steam_build"]), binary=PLATFORM_BINARY[v["platform"]],
                                   sha256={n: v["sha256"][n] for n in ("level2", "sharedassets2.assets", "globalgamemanagers.assets")},
                                   verified="self-check", adopted=str(v.get("adopted", "")))


def add_local_build(platform, steam_build, sha256, adopted=""):
    """Record a game version adopted after the self-checks. Returns its key ("linux-27292262")."""
    key = f"{platform}-{steam_build}"
    if key in AUTHOR_BUILDS:
        return key
    f = local_builds_file()
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    d[key] = dict(platform=platform, steam_build=str(steam_build), sha256=dict(sha256), adopted=adopted)
    f.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(f, json.dumps(d, indent=1) + "\n")
    load_local_builds()
    _pb_cache.clear()
    return key
PLATFORM_LABEL = {"linux": "Linux", "windows": "Windows", "mac": "macOS"}


def replace_retry(src, dst, tries=20, wait=0.25):
    """os.replace(src, dst), retried for a few seconds on PermissionError: on Windows a file or folder cannot be
    replaced or renamed while another program (often the virus scanner, just after the file was written) has it open."""
    import time
    for i in range(tries):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(wait)


def write_atomic(path, data):
    """Write a file whole or not at all: into a temporary file of its own in the same folder (a random name, so two
    writers at once never share one), then renamed over the file (replace_retry). A reader at any moment gets the old
    file or the new one, never a part of it. data: str (written as UTF-8) or bytes."""
    import secrets
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    try:
        if isinstance(data, str):
            tmp.write_text(data, encoding="utf-8")
        else:
            tmp.write_bytes(data)
        replace_retry(tmp, path)
    finally:
        try:
            tmp.unlink()                                 # gone after the rename; left only when it failed
        except OSError:
            pass


def platform_of(key):
    """"linux" or "windows" for a known build key, else None."""
    return KNOWN_BUILDS.get(key, {}).get("platform")


def builds_text():
    """Plain list of the known game versions, e.g. "Steam build 27212244 (Linux, Windows), 27292262 (Linux)"."""
    by = {}
    for b in KNOWN_BUILDS.values():
        by.setdefault(b["steam_build"], []).append(b["label"])
    return "Steam build " + ", ".join(f"{sb} ({', '.join(ls)})" for sb, ls in sorted(by.items()))
LEVEL_FILES = ("level2", "sharedassets2.assets")


def original_sets():
    """[(build key, {file: sha256})] of the shipped level files accepted as originals: the known builds, plus the
    config's original_sha256 (key "config") if it names both files."""
    out = [(k, {f: v["sha256"][f] for f in LEVEL_FILES}) for k, v in KNOWN_BUILDS.items()]
    extra = config().get("original_sha256")
    if isinstance(extra, dict) and all(isinstance(extra.get(f), str) for f in LEVEL_FILES):
        out.append(("config", {f: extra[f].lower() for f in LEVEL_FILES}))
    return out


def identify(hashes):
    """The build key ("linux", "windows", "config") whose shipped level files have these hashes, or None."""
    hashes = {k: str(v).lower() for k, v in (hashes or {}).items()}
    return next((k for k, s in original_sets() if all(hashes.get(f) == s[f] for f in LEVEL_FILES)), None)


def build_info(key):
    """{"key", "label", "steam_build"} for a build key; a readable stand-in for unknown keys."""
    b = KNOWN_BUILDS.get(key)
    if b:
        return dict(key=key, label=b["label"], steam_build=b["steam_build"], platform=b["platform"])
    return dict(key=key, label="as set in the settings" if key == "config" else "unknown", steam_build=None)


def build_label(key):
    """Plain name of a build key: "Steam build 27292262 (Linux)"."""
    b = KNOWN_BUILDS.get(key)
    return f"Steam build {b['steam_build']} ({b['label']})" if b else ("the build set in the settings" if key == "config" else f"an unknown build ({key})")


def same_game(a, b):
    """True if two sets of level file hashes are the same level: identical, or shipped files of the same Steam build
    (on either platform)."""
    if a and b and all(str(a.get(f, "")).lower() == str(b.get(f, "")).lower() for f in LEVEL_FILES):
        return True
    ka, kb = identify(a), identify(b)
    sa, sb = KNOWN_BUILDS.get(ka, {}).get("steam_build"), KNOWN_BUILDS.get(kb, {}).get("steam_build")
    return bool(sa and sa == sb)


def choose_folder_hint():
    """How to name the game folder to the user on this computer."""
    if sys.platform == "darwin":
        return "the game's folder (SCRAPSCRAP, or scrapscrap.app inside it)"
    return "the game's folder (SCRAPSCRAP, or scrapscrap_Data inside it)"


def _is_mac_data(data_dir):
    p = Path(data_dir)
    return tuple(x.name for x in (p.parent.parent, p.parent, p)) == MAC_DATA and p.parent.parent.parent.suffix == ".app"


def install_dir(data_dir):
    """The game's install folder (steamapps/common/SCRAPSCRAP) for its data folder: the folder holding scrapscrap_Data,
    or on macOS the folder holding scrapscrap.app (the data is in scrapscrap.app/Contents/Resources/Data)."""
    p = Path(data_dir)
    return p.parents[3] if _is_mac_data(p) else p.parent


def game_binary(data_dir):
    """The game's code (GameAssembly) for its data folder, or None."""
    p = Path(data_dir)
    cands = [p.parents[1] / "Frameworks" / PLATFORM_BINARY["mac"]] if _is_mac_data(p) else \
        [p.parent / PLATFORM_BINARY[k] for k in ("linux", "windows")]
    return next((c for c in cands if c.exists()), None)


def game_platform(data_dir):
    """"windows", "linux" or "mac" by the game's code beside its data folder, else None."""
    b = game_binary(data_dir)
    return next((k for k, n in PLATFORM_BINARY.items() if b and b.name == n), None)


def game_code(binary):
    """The bytes of the game's code for the type tree generator. A macOS universal binary holds one copy per processor;
    the generator reads one (the layouts are the same in both), so one is cut out of the fat header."""
    import platform
    import struct
    b = Path(binary).read_bytes()
    if b[:4] != b"\xca\xfe\xba\xbe":
        return b
    n = struct.unpack(">I", b[4:8])[0]
    slices = {}
    for i in range(n):
        cpu, _sub, off, size, _align = struct.unpack(">iiIII", b[8 + 20 * i: 28 + 20 * i])
        slices[cpu] = (off, size)
    want = 0x0100000C if platform.machine().lower() in ("arm64", "aarch64") else 0x01000007     # arm64, else x86_64
    off, size = slices.get(want) or next(iter(slices.values()))
    return b[off:off + size]

_cfg = None


class ConfigError(Exception):
    """config.json cannot be read; the message says what to fix."""


def read_config_file(f=None):
    """The settings in config.json as a dict. Accepts a UTF-8 byte order mark (Windows editors may add one)."""
    f = Path(f or CONFIG_FILE)
    try:
        cfg = json.loads(f.read_text(encoding="utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        hint = ""
        if isinstance(e, json.JSONDecodeError) and "escape" in e.msg:
            hint = (' Backslashes in paths must be doubled ("C:\\\\Games\\\\...") or written as forward slashes '
                    '("C:/Games/...").')
        raise ConfigError(f"The settings file {f} is not valid JSON: {e}.{hint}") from None
    if not isinstance(cfg, dict):
        raise ConfigError(f"The settings file {f} must hold one JSON object ({{ ... }}).")
    return cfg


def config():
    global _cfg
    if _cfg is None:
        cfg = dict(DEFAULTS)
        if CONFIG_FILE.exists():
            cfg.update(read_config_file())
        else:
            try:
                CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
                # never in place: another thread may read the file while it is written (#122)
                write_atomic(CONFIG_FILE, json.dumps(DEFAULTS, indent=2) + "\n")
            except OSError:
                pass
        _cfg = cfg
    return _cfg


def path(key):
    """A configured folder as an absolute Path (relative values are taken from the config file's folder)."""
    p = Path(config()[key]).expanduser()
    return (p if p.is_absolute() else CONFIG_FILE.parent / p).resolve()


def safe_join(base, name):
    """base/name as a Path, for one file or folder name (never a path) that has been checked already, and only when
    that place is inside base once every link is followed. Raises ValueError otherwise: name is not text, is empty, "."
    or "..", holds a folder separator, a drive colon or a NUL, or leads out of base (a link inside base that points
    outside it, or a name the system maps elsewhere). base itself may be a link: it is resolved first, so a levels
    folder that is a link to another disk works as before. The Path returned is the resolved one."""
    if not isinstance(name, str) or name in ("", ".", "..") or any(c in name for c in "/\\:\0"):
        raise ValueError("not a plain file or folder name")
    root = os.path.realpath(base)
    full = os.path.realpath(os.path.join(root, name))
    if not full.startswith(root.rstrip(os.sep) + os.sep):
        raise ValueError("it leads outside its folder")
    return Path(full)


GAME_SUBDIR = ("steamapps", "common", "SCRAPSCRAP", "scrapscrap_Data")
GAME_SUBDIR_MAC = ("steamapps", "common", "SCRAPSCRAP", "scrapscrap.app") + MAC_DATA
_found = {}


def steam_roots():
    """Standard Steam install folders for this system (they may not exist)."""
    home = Path.home()
    if sys.platform == "win32":
        roots = []
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                roots.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except OSError:
            pass
        for env in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(env):
                roots.append(Path(os.environ[env]) / "Steam")
        return roots
    if sys.platform == "darwin":
        return [home / "Library" / "Application Support" / "Steam"]
    return [home / ".steam" / "steam", home / ".local" / "share" / "Steam", home / ".steam" / "root",
            home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
            home / "snap" / "steam" / "common" / ".local" / "share" / "Steam"]


_VDF_PATH = re.compile(r'"(?:path|\d+)"[ \t]+"((?:[^"\\\n]|\\.)*)"')     # key and value on one line


def parse_libraryfolders(text):
    """Library folders listed in Steam's steamapps/libraryfolders.vdf. Values are escaped like C strings
    ("D:\\\\SteamLibrary" on Windows). Handles the current format ("path" keys) and the old one (numbered keys)."""
    out = []
    for m in _VDF_PATH.findall(text):
        v = re.sub(r"\\(.)", r"\1", m)
        if ("/" in v or "\\" in v) and v not in out:          # a folder, not an app id or a size
            out.append(v)
    return out


def find_game_data_dir(roots=None):
    """The game's scrapscrap_Data folder in the given Steam installs (default: steam_roots()) or in any Steam library
    they list, or None. The default search is done once per process."""
    if roots is None and "dir" in _found:
        return _found["dir"]
    libs = []
    for root in (steam_roots() if roots is None else roots):
        root = Path(root)
        libs.append(root)
        try:
            vdf = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
            libs += [Path(v) for v in parse_libraryfolders(vdf)]
        except OSError:
            pass
    hit = None
    for lib in libs:
        for sub in (GAME_SUBDIR, GAME_SUBDIR_MAC):
            d = lib.joinpath(*sub)
            try:
                if (d / "level2").is_file():
                    hit = d.resolve()
                    break
            except OSError:
                continue
        if hit:
            break
    if roots is None:
        _found["dir"] = hit
    return hit


def game_dir_set():
    """True when config.json names a game folder (else it is looked for in the standard Steam locations)."""
    return bool(str(config().get("game_data_dir") or "").strip())


def game_data_dir():
    if game_dir_set():
        return path("game_data_dir")
    found = find_game_data_dir()
    if found:
        return found
    roots = steam_roots()                       # not found: show where it was expected (does not exist)
    return (roots[0] if roots else Path.home() / "Steam").joinpath(*(GAME_SUBDIR_MAC if sys.platform == "darwin" else GAME_SUBDIR))
def pristine_dir(): return path("pristine_dir")
def levels_dir(): return path("levels_dir")
_pb_cache = {}


def pristine_key():
    """Build key of the configured original files (pristine_dir), from its SHA256SUMS, else by hashing level2; None if
    unknown. Cached on the files' size and time."""
    import hashlib
    d = pristine_dir()
    sums, l2 = d / "SHA256SUMS", d / "level2"
    try:
        st = (sums if sums.is_file() else l2).stat()
    except OSError:
        return None
    ck = (str(d), sums.is_file(), st.st_mtime_ns, st.st_size)
    if ck not in _pb_cache:
        key = None
        if sums.is_file():
            h = {}
            for line in sums.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split()
                if len(parts) == 2:
                    h[parts[1].lstrip("*")] = parts[0].lower()
            key = identify(h)
        if key is None and l2.is_file():
            hx = hashlib.sha256(l2.read_bytes()).hexdigest()
            key = next((k for k, s_ in original_sets() if s_["level2"] == hx), None)
        _pb_cache[ck] = key
    return _pb_cache[ck]


def pristine_steam_build():
    """Steam build id of the configured original files ("27292262"), "config" or None."""
    key = pristine_key()
    return KNOWN_BUILDS[key]["steam_build"] if key in KNOWN_BUILDS else key


def base_dir():
    """The base data folder. base_cache_dir may hold "{build}", the Steam build of the configured original files, so
    each game version has its own base data (an unknown build gives "unknown")."""
    raw = str(config()["base_cache_dir"])
    if "{build}" in raw:
        raw = raw.replace("{build}", pristine_steam_build() or "unknown")
    p = Path(raw).expanduser()
    return (p if p.is_absolute() else CONFIG_FILE.parent / p).resolve()
def static_dir(): return BUNDLE_DIR / "static"


def tools_on_path():
    """Make the shared game-file helpers (tools/ss.py, tools/scrap.py) importable. The folder: the environment
    variable SCRAPEDIT_TOOLS_DIR if set (to run one checkout's editor with its own tools on a config.json whose
    tools_dir names another checkout's), else the configured tools_dir, else the tools folder beside editor/."""
    env = os.environ.get("SCRAPEDIT_TOOLS_DIR")
    t = str(Path(env).resolve() if env else path("tools_dir") if config().get("tools_dir") else SRC_DIR.parent / "tools")
    if t not in sys.path:
        sys.path.insert(0, t)


def display(p):
    """A path for messages: relative to the app folder when it is inside it, else absolute (works across drives).
    With this system's separators (backslashes on Windows), as the player sees paths in Explorer."""
    p = Path(p).resolve()
    try:
        return str(p.relative_to(APP_DIR.parent))
    except ValueError:
        return str(p)


load_local_builds()
