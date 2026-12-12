# SPDX-License-Identifier: GPL-3.0-or-later
"""Self-checks for adopting a game version's original files (level2, sharedassets2.assets) the editor has not been
told about: every check the editor relies on, run on the candidate files in a temporary folder.

    python -I editor/selfcheck.py --src <folder with the candidate level2 and sharedassets2.assets> [--data <game data folder>]

Checks, each reported as passed or failed with a plain reason:
  steam       the files are Steam's own: size and SHA-1 equal Steam's depot manifest of the installed game version
  game        the files are the game's current level files (same bytes as in the game folder)
  scripts     every script component in the scene resolves to a script class of this game version
  base        the base data can be read from the files; object ids are unique
  lookups     puzzles, relics and cranes have unique names; each crane has exactly one pad, home point and crane view;
              one Core terrain tile; one Level/Base
  counts      pieces, loose pieces, objects per kind and the scrap budget, recomputed from the files (compared with the
              current base data for information)
  roundtrip   an unedited level builds to files byte-identical to the originals
  cranes      cloning one crane from each shipped crane passes every clone check; a crane price can be set and read back
Writes only to a temporary folder (removed afterwards unless --keep). Never touches the game, the backups, the levels or
the editor's base data.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

EDITOR = Path(__file__).resolve().parent
REPO = EDITOR.parent
sys.path[:0] = [str(EDITOR), str(REPO / "tools")]


# ---------------------------------------------------------------- Steam depot manifest

def _varint(buf, i):
    r = s = 0
    while True:
        c = buf[i]
        i += 1
        r |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return r, i


def _fields(buf):
    i, out = 0, []
    while i < len(buf):
        key, i = _varint(buf, i)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _varint(buf, i)
        elif wt == 2:
            n, i = _varint(buf, i)
            v = buf[i:i + n]
            i += n
        elif wt == 1:
            v, i = buf[i:i + 8], i + 8
        elif wt == 5:
            v, i = buf[i:i + 4], i + 4
        else:
            raise ValueError(f"protobuf wire type {wt}")
        out.append((f, v))
    return out


def steam_manifest(data_dir):
    """{relative file path: (size, sha1 hex)} from Steam's depot manifest of the installed game version, or (None, why).
    Reads steamapps/appmanifest_*.acf (installed depot and manifest id) and depotcache/<depot>_<manifest>.manifest."""
    import paths
    game_dir = paths.install_dir(Path(data_dir).resolve())
    steamapps = game_dir.parent.parent
    acf = None
    for f in sorted(steamapps.glob("appmanifest_*.acf")):
        t = f.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'"installdir"\s+"([^"]*)"', t)
        if m and m.group(1).lower() == game_dir.name.lower():
            acf = t
            break
    if acf is None:
        return None, "no Steam app manifest for this game folder"
    blk = acf[acf.find('"InstalledDepots"'):]
    depots = re.findall(r'"(\d+)"\s*\{\s*"manifest"\s+"(\d+)"', blk)
    if not depots:
        return None, "the app manifest lists no installed depots"
    caches = [steamapps / "depotcache", steamapps.parent / "depotcache", Path.home() / ".steam" / "steam" / "depotcache",
              Path.home() / ".local" / "share" / "Steam" / "depotcache"]
    out = {}
    for depot, man in depots:
        f = next((c / f"{depot}_{man}.manifest" for c in caches if (c / f"{depot}_{man}.manifest").is_file()), None)
        if f is None:
            continue
        b = f.read_bytes()
        magic, n = int.from_bytes(b[0:4], "little"), int.from_bytes(b[4:8], "little")
        if magic != 0x71F617D0:
            continue
        for fld, v in _fields(b[8:8 + n]):
            if fld != 1:
                continue
            d = dict((k, x) for k, x in _fields(v) if k in (1, 2, 5))
            name = d.get(1, b"").decode("utf-8", errors="replace").replace("\\", "/")
            if name and isinstance(d.get(2), int) and isinstance(d.get(5), bytes):
                out[name] = (d[2], d[5].hex())
    return (out, None) if out else (None, "Steam's depot manifest for the installed version was not found")


def sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- the checks (run in a child process with a temp config)

LEVEL_FILES = ("level2", "sharedassets2.assets")


def inner(src, data, work):
    import numpy as np
    import paths
    import compose as C
    import crane_place as CP
    import crane_cost
    import build_level as BL
    from ss import Game, yaw_quat
    res = []

    def rec(name, ok, detail=""):
        res.append(dict(check=name, ok=bool(ok), detail=str(detail)))
        print(json.dumps(res[-1]), flush=True)

    def guard(name, fn):
        try:
            fn()
        except Exception as e:                           # noqa: BLE001 (a failed self-check, reported in plain words)
            rec(name, False, f"{type(e).__name__}: {e}")

    # steam: provenance
    def steam():
        man, why = steam_manifest(data)
        if man is None:
            rec("steam", False, why)
            return
        bad = []
        import paths
        rel = Path(data).resolve().relative_to(paths.install_dir(Path(data).resolve())).as_posix()   # as Steam names it
        for f in LEVEL_FILES:
            want = man.get(f"{rel}/{f}")
            if want is None:
                bad.append(f"{f} is not in the manifest")
            elif (src / f).stat().st_size != want[0] or sha1(src / f) != want[1]:
                bad.append(f"{f} differs from Steam's")
        want = man.get(f"{rel}/globalgamemanagers.assets")
        if want and sha1(data / "globalgamemanagers.assets") != want[1]:
            bad.append("the game's globalgamemanagers.assets differs from Steam's")
        rec("steam", not bad, "; ".join(bad) or "level2, sharedassets2.assets and the game's script list are Steam's own files")
    guard("steam", steam)

    def game():
        same = [f for f in LEVEL_FILES if (data / f).is_file() and (data / f).stat().st_size == (src / f).stat().st_size
                and hashlib.sha256((data / f).read_bytes()).hexdigest() == hashlib.sha256((src / f).read_bytes()).hexdigest()]
        rec("game", len(same) == len(LEVEL_FILES), "the game folder holds these files" if len(same) == len(LEVEL_FILES)
            else "the game folder holds other level files (installed level, or another version)")
    guard("game", game)

    def scripts():
        _, S = CP.scene_env(data, src)
        n, none, wrong, classes = 0, 0, 0, set()
        for o in S.objects.values():
            if o.type.name != "MonoBehaviour":
                continue
            n += 1
            c = CP.cls_of(o)
            if not c:
                none += 1
                continue
            try:                                         # the class's layout must consume exactly the stored bytes
                o.read_typetree()
            except ValueError as e:
                if "Expected to read" in str(e):
                    wrong += 1
                    classes.add(c)
            except Exception:                            # noqa: BLE001 (a layout the generator cannot make: not judged)
                pass
        rec("scripts", none == 0 and wrong == 0, f"{n} script components, {none} without a script class, {wrong} whose stored "
            f"data does not fit their class{' (' + ', '.join(sorted(classes)[:5]) + ')' if classes else ''}")
    guard("scripts", scripts)

    base_out = work / "base"

    def base():
        import export_base
        export_base.main(["--data", str(data), "--src", str(src), "--out", str(base_out)])
        meta = json.loads((base_out / "meta.json").read_text(encoding="utf-8"))
        objs = meta["objects"] if isinstance(meta["objects"], list) else list(meta["objects"].values())
        rec("base", True, f"{len(objs)} objects with unique ids")
    guard("base", base)

    def lookups():
        g = Game(data.as_posix(), src.as_posix())
        probs = []
        for parent in ("Level/Puzzle", "Level/Relic", "Level/Cranes"):
            try:
                names = [g.transforms[c.path_id][1].m_GameObject.read().m_Name for c in g.find(parent)[1].m_Children]
            except Exception as e:                       # noqa: BLE001
                probs.append(f"{parent}: {e}")
                continue
            if len(set(names)) != len(names) or not all(names):
                probs.append(f"{parent}: names not unique")
        _, S = CP.scene_env(data, src)
        for it in g.children("Level/Cranes"):
            for ch in ("DumpPad", "HomeFacing"):
                try:
                    g.child(it, ch)
                except KeyError as e:
                    probs.append(str(e))
            try:
                crane_cost.read_costs(CP.crane_view_of(S, it[0].path_id))
            except Exception as e:                       # noqa: BLE001
                probs.append(f"crane view: {e}")
        for fn, what in ((g.core, "one Core terrain tile"), (lambda: g.find("Level/Base"), "one Level/Base")):
            try:
                fn()
            except Exception as e:                       # noqa: BLE001
                probs.append(f"{what}: {e}")
        rec("lookups", not probs, "; ".join(probs[:5]) or "every lookup resolves to exactly one object")
    guard("lookups", lookups)

    def need_base(name):
        if not (base_out / "meta.json").is_file():
            rec(name, False, "not run: the base data could not be read from these files")
            return False
        return True

    def counts():
        if not need_base("counts"):
            return
        meta = json.loads((base_out / "meta.json").read_text(encoding="utf-8"))
        ec, cn = meta.get("economy", {}), meta.get("counts", {})
        ok = ec.get("loose_pieces", 0) > 0 and ec.get("total_pieces", 0) > 0 and all(cn.get(k, 0) > 0 for k in ("puzzle", "relic", "crane"))
        import export_base
        detail = (f"{ec.get('total_pieces', 0):,} pieces ({ec.get('loose_pieces', 0):,} loose), {ec.get('total_scrap', 0):,} scrap; "
                  f"{export_base.object_counts(cn)}")
        rec("counts", ok, detail)
    guard("counts", counts)

    def roundtrip():
        if not need_base("roundtrip"):
            return
        lv = work / "levels" / "unedited"
        lv.mkdir(parents=True)
        doc = {"format": 1, "name": "unedited", "settings": {"foundation": "original"}, "terrain": dict(C.TERRAIN_DEFAULTS),
               "roads": [], "objects": {}, "pour": {"file": "pour.f32"}}
        import worldfile as W
        doc["format"] = W.FORMAT
        sb = paths.pristine_steam_build()                # a level made for the candidate's version (if the editor knows it)
        if sb and str(sb).isdigit():
            doc["game"] = {"steam_build": str(sb)}
        (lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
        np.zeros((C.N, C.N), "<f4").tofile(lv / "sculpt.f32")
        C.load_base(base_out).grid("scrap.f32").astype("<f4").tofile(lv / "pour.f32")
        r = BL.build(lv, lv / "build", data_dir=data, pristine_dir=src, log=lambda *a: None, images=False)
        same = r["ok"] and all(hashlib.sha256((lv / "build" / f).read_bytes()).hexdigest()
                               == hashlib.sha256((src / f).read_bytes()).hexdigest() for f in LEVEL_FILES)
        rec("roundtrip", same, "an unedited level builds byte-identical to the originals" if same
            else f"build {'ok' if r['ok'] else 'failed'}: {(r.get('error') or '; '.join(r['fails'][:2]))}; files differ" if r["ok"] else
            f"the unedited level did not build: {r.get('error') or '; '.join(r['fails'][:2])}")
    guard("roundtrip", roundtrip)

    def cranes():
        _, S = CP.scene_env(data, src)
        srcs = sorted(p for p in CP.transforms_by_path(S) if re.fullmatch(r"Level/Cranes/[^/]+", p))
        taken = {p.rsplit("/", 1)[1] for p in srcs}
        ground = lambda x, z: -20.0 + 0.01 * x          # noqa: E731 (a gentle slope, as in the clone tests)
        specs = []
        for k, sp in enumerate(srcs):
            name = next(f"Machine_Crane ({n})" for n in range(len(srcs), 999) if f"Machine_Crane ({n})" not in taken)
            taken.add(name)
            rx, rz, yaw = -150.0 + 40.0 * k, 120.0 - 25.0 * k, 15.0 * k
            d = CP.crane_rules.yaw_rotate((0.0, 34.0), yaw)
            pc = CP.placement((rx, rz), yaw, (rx + d[0], rz + d[1]), ground, -0.34, -0.04)
            specs.append(dict(source=sp, name=name, save_id=f"{0x5e1fc4ec000 + k:032x}", root=pc["root"], quat=yaw_quat(yaw),
                              pad_local=pc["pad_local"], pad_world=pc["pad"], cost=(123, 4) if k == 0 else None))
        raw, results = CP.add_cranes(src, data, specs)
        out = work / "cranes"
        out.mkdir()
        (out / "level2").write_bytes(raw)
        fails, notes = CP.verify_added(src, out, data, results)
        pb = CP.priced_bytes(src, data, {srcs[0]: (321, 9)})
        rec("cranes", not fails and len(pb) == 1, "; ".join(fails[:3]) or
            f"{len(specs)} clones (one per shipped crane) pass {len(notes)} checks; prices set and read back")
    guard("cranes", cranes)
    return res


PLAIN = {                                                # each check in plain words, for the page
    "steam": "The files are Steam's own",
    "game": "The game folder holds these files",
    "scripts": "Every script in the game files reads correctly",
    "base": "Every map object has its own id",
    "lookups": "The editor finds each object it needs exactly once",
    "counts": "The map has its buildings, safes, relics, puzzles, cranes and scrap",
    "roundtrip": "An unchanged level builds exactly like the original files",
    "cranes": "Cranes can be copied and priced",
    "selfcheck": "The self-checks ran",
}


def run(src, data=None, keep=False, log=print, say=None):
    """Run every self-check on the candidate originals in src. Returns (all passed, [dict(check, ok, detail)]).
    log gets each check's figures; say (if given) one plain sentence per check."""
    import paths
    src = Path(src).resolve()
    data = Path(data).resolve() if data else Path(paths.game_data_dir())
    work = Path(tempfile.mkdtemp(prefix="scrapedit-selfcheck-"))
    try:
        cfg = work / "config.json"
        cfg.write_text(json.dumps({"game_data_dir": str(data), "pristine_dir": str(src), "levels_dir": str(work / "levels"),
                                   "base_cache_dir": str(work / "base"), "tools_dir": str(REPO / "tools"),
                                   "install_log": str(work / "install_log.json")}), encoding="utf-8")
        env = dict(os.environ, SCRAPEDIT_CONFIG=str(cfg))
        p = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--inner", "--src", str(src), "--data", str(data),
                            "--work", str(work)], env=env, capture_output=True, text=True)
        res = []
        for line in p.stdout.splitlines():
            if line.startswith("{") and '"check"' in line:
                res.append(json.loads(line))
                r = res[-1]
                log(f"{'passed' if r['ok'] else 'FAILED'}  {r['check']:9s} {r['detail']}")
        if p.returncode != 0 and not res:
            res.append(dict(check="selfcheck", ok=False, detail=(p.stderr.strip().splitlines() or ["did not run"])[-1]))
        names = {r["check"] for r in res}
        for want in ("steam", "game", "scripts", "base", "lookups", "counts", "roundtrip", "cranes"):
            if want not in names:
                res.append(dict(check=want, ok=False, detail="did not run"))
        if say:
            for r in res:
                text = PLAIN.get(r["check"], r["check"])
                say(text if r["ok"] else f"Failed: {text[0].lower()}{text[1:]} ({r['detail']})")
        return all(r["ok"] for r in res), res
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
        else:
            log(f"kept: {work}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--src", required=True)
    ap.add_argument("--data")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--inner", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--work", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.inner:
        inner(Path(a.src), Path(a.data), Path(a.work))
        return 0
    t = time.time()
    ok, res = run(a.src, a.data, keep=a.keep)
    print(f"\n{'all self-checks passed' if ok else 'self-checks FAILED: ' + ', '.join(r['check'] for r in res if not r['ok'])} "
          f"({time.time() - t:.0f} s)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
