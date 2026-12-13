# SPDX-License-Identifier: GPL-3.0-or-later
"""Load game files with full field names for the game's own script classes (generated from its IL2CPP code).

The folders are passed in and the game binary is found beside the data folder (paths.game_binary), so it works for the
Windows build (GameAssembly.dll), the Linux one (GameAssembly.so) and the macOS one (GameAssembly.dylib in the app bundle,
a universal binary of which paths.game_code reads one processor's copy).
"""
import struct
from pathlib import Path

import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator

PRISTINE = ("level2", "sharedassets2.assets")


def environment(data_dir, pristine_dir, files=("sharedassets2.assets", "globalgamemanagers.assets")):
    data_dir, pristine_dir = Path(data_dir), Path(pristine_dir)
    env = UnityPy.Environment(path=data_dir.as_posix())  # referenced files are looked up here, not in the current folder
    for f in files:
        d = pristine_dir if f in PRISTINE else data_dir
        env.load_file((d / f).as_posix())
    import paths
    binary = paths.game_binary(data_dir)
    if binary is None:
        raise FileNotFoundError(f"the game's code (GameAssembly) was not found beside {data_dir}")
    metadata = data_dir / "il2cpp_data" / "Metadata" / "global-metadata.dat"
    version = next((f.unity_version for f in env.files.values() if getattr(f, "unity_version", None)), "6000.0.58f2")
    gen = TypeTreeGenerator(version)
    gen.load_il2cpp(paths.game_code(binary), metadata.read_bytes())
    raw_get = gen.get_nodes
    gen.get_nodes = lambda assembly, fullname: raw_get(assembly.removesuffix(".dll"), fullname)
    env.typetree_generator = gen
    return env


def pristine_build(pristine_dir):
    """Build key ("linux", "windows", ...) of the pristine level files, from the folder's SHA256SUMS if present, else by
    hashing level2 (a few MB) and matching it against the known builds. None if not recognised."""
    import hashlib
    import paths
    pristine_dir = Path(pristine_dir)
    sums = pristine_dir / "SHA256SUMS"
    if sums.is_file():
        h = {}
        for line in sums.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) == 2:
                h[parts[1].lstrip("*")] = parts[0].lower()
        key = paths.identify(h)
        if key:
            return key
    if not (pristine_dir / "level2").is_file():
        return None
    l2 = hashlib.sha256((pristine_dir / "level2").read_bytes()).hexdigest()
    return next((k for k, s in paths.original_sets() if s["level2"] == l2), None)


def steam_build_of(data_dir):
    """Steam's build id of the game install holding data_dir (from steamapps/appmanifest_*.acf), or None."""
    import re
    try:
        import paths
        game_dir = paths.install_dir(Path(data_dir).resolve())
        for acf in sorted(game_dir.parent.parent.glob("appmanifest_*.acf")):
            t = acf.read_text(encoding="utf-8", errors="replace")
            m, b = re.search(r'"installdir"\s+"([^"]*)"', t), re.search(r'"buildid"\s+"(\d+)"', t)
            if m and b and m.group(1).lower() == game_dir.name.lower():
                return b.group(1)
    except OSError:
        pass
    return None


def check_game_version(data_dir, key):
    """Raise ValueError unless the game in data_dir is the same game version as the known build `key` of the original
    files (its globalgamemanagers.assets, which holds the script list the level files point into, is that build's).
    Unknown keys (config) are not checked. A Steam update changes this file; installed levels never do."""
    import hashlib
    import paths
    kb = paths.KNOWN_BUILDS.get(key)
    if not kb or "globalgamemanagers.assets" not in kb["sha256"]:
        return
    ggm = Path(data_dir) / "globalgamemanagers.assets"
    if not ggm.is_file():
        raise ValueError(f"{ggm} is missing. Verify the game files in Steam, then try again.")
    got = hashlib.sha256(ggm.read_bytes()).hexdigest()
    if got == kb["sha256"]["globalgamemanagers.assets"]:
        return
    known = next((b for b in paths.KNOWN_BUILDS.values()
                  if b["platform"] == kb["platform"] and b["sha256"].get("globalgamemanagers.assets") == got), None)
    now = steam_build_of(data_dir) or (known or {}).get("steam_build")
    head = (f"SCRAPSCRAP has been updated{f' to Steam build {now}' if now else ''}: the editor's original files are from build "
            f"{kb['steam_build']}, and the new game version no longer matches them. Levels built from them would break the "
            "updated game, so nothing was built, installed or restored. ")
    raise ValueError(head + "Use Set up for the new game version in the editor: it backs up and checks the new game files, "
                     "then switches over.")


def check_platform(data_dir, pristine_dir):
    """Raise ValueError if the pristine level files are the shipped files of another platform than the game in
    data_dir. The game's own globalgamemanagers.assets (script classes) and code are read with them, and the script
    pointers differ between platforms, so a build must be made from the same platform's originals. Also raises if the
    game has been updated since those originals were shipped (check_game_version)."""
    import paths
    game, src = paths.game_platform(data_dir), pristine_build(pristine_dir)
    if game and src in paths.KNOWN_BUILDS and paths.platform_of(src) != game:
        gl, sl = paths.PLATFORM_LABEL[game], paths.KNOWN_BUILDS[src]["label"]
        raise ValueError(f"The original files in {pristine_dir} are from the {sl} build of the game, but the game folder "
                         f"{data_dir} is the {gl} build. Use a separate backup folder for each game folder.")
    check_game_version(data_dir, src)                  # same platform, but also the same game version (Steam updates)
    return src


def script_class(o):
    """Script class name of a MonoBehaviour object, read without its full layout."""
    from UnityPy.classes import PPtr
    file_id, path_id = struct.unpack_from("<iq", o.get_raw_data(), 16)
    try:
        return PPtr(m_FileID=file_id, m_PathID=path_id, assetsfile=o.assets_file).read().m_ClassName
    except Exception:
        return None
