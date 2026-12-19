# SPDX-License-Identifier: GPL-3.0-or-later
"""Levels and game versions: which game version (Steam build) a level was made for, what carries over to another
version, and an explicit migration to a new copy of the level. Nothing is ever changed in place.

    python -I editor/migrate.py <level folder>                      report only
    python -I editor/migrate.py <level folder> --to-copy <new name>  make a migrated copy in the levels folder

A level made for one game version means the same on another when the objects it names still exist and the shipped
ground and scrap it edits are the same. The report says, in plain words, what carries over, what changed under the
level, and what cannot carry over.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

EDITOR = Path(__file__).resolve().parent
sys.path[:0] = [str(EDITOR), str(EDITOR.parent / "tools")]
import numpy as np  # noqa: E402
import paths  # noqa: E402

BEFORE_RECORDS = "27212244"          # the only game version the editor supported before levels recorded theirs
LEVEL_FILES = ("level.json", "sculpt.f32", "pour.f32", "physics.f32")   # physics.f32: the physics area (compose.physics_area)


def base_dir_for(steam_build):
    """The base data folder of a game version (base_cache_dir with {build} filled in), or None if the setting has no
    {build} (one base folder for every version)."""
    raw = str(paths.config()["base_cache_dir"])
    if "{build}" not in raw:
        return None
    p = Path(raw.replace("{build}", str(steam_build))).expanduser()
    return (p if p.is_absolute() else paths.CONFIG_FILE.parent / p).resolve()


def made_for(level_dir, doc=None):
    """(steam build, how it is known) of the game version a level was made for."""
    level_dir = Path(level_dir)
    doc = doc if doc is not None else json.loads((level_dir / "level.json").read_text(encoding="utf-8"))
    g = doc.get("game") if isinstance(doc, dict) else None
    if isinstance(g, dict) and str(g.get("steam_build") or "").isdigit():
        return str(g["steam_build"]), "recorded in the level"
    for rec in (level_dir / "build_input" / "built_from.json", level_dir / "build" / "stats.json"):
        try:
            r = json.loads(rec.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        key = (r.get("stats") or r).get("game_build") if isinstance(r, dict) else None
        if key in paths.KNOWN_BUILDS:
            return paths.KNOWN_BUILDS[key]["steam_build"], "from the level's last build"
    return BEFORE_RECORDS, "assumed: the level predates game version records"


def _meta(d):
    return json.loads((Path(d) / "meta.json").read_text(encoding="utf-8"))


def _objects(meta):
    o = meta["objects"]
    return o if isinstance(o, dict) else {x["id"]: x for x in o}


PAD_DEFAULTS = dict(enabled=False, margin=2.0, feather=6.0, height=None)       # editor/compose.py PAD_DEFAULTS


def _edited(p, bo):
    """Whether a level's entry for a map object changes it (the editor also keeps untouched objects at the game's place)."""
    p = p or {}
    for k, v in p.items():
        if k in ("x", "z", "yaw"):
            if bo is None or v != bo.get(k):
                return True
        elif k == "pad":
            if v is not None and not (bo is not None and bo.get("kind") == "building" and isinstance(v, dict)
                                      and all(PAD_DEFAULTS.get(a, object()) == b for a, b in v.items())):
                return True
        else:
            return True
    return False


def report(level_dir, to_build=None):
    """What happens to the level in level_dir on game version to_build (default: the configured one). Returns dict(
    from_build, from_how, to_build, same, carries=[...], changed=[...], cannot=[...]) with plain sentences."""
    level_dir = Path(level_dir)
    doc = json.loads((level_dir / "level.json").read_text(encoding="utf-8"))
    frm, how = made_for(level_dir, doc)
    return report_doc(doc, frm, to_build, how, name=level_dir.name)


def doc_build(doc):
    """The game version a level document records, else the version before records (27212244)."""
    g = doc.get("game") if isinstance(doc, dict) else None
    if isinstance(g, dict) and str(g.get("steam_build") or "").isdigit():
        return str(g["steam_build"])
    return BEFORE_RECORDS


def report_doc(doc, frm, to_build=None, how="", name=""):
    """report() for a level document made for game version frm."""
    frm = str(frm or doc_build(doc))
    to = str(to_build or paths.pristine_steam_build() or "")
    out = dict(level=name or str(doc.get("name") or ""), from_build=frm, from_how=how, to_build=to, same=frm == to,
               carries=[], changed=[], cannot=[])
    if frm == to:
        out["carries"].append("the level was made for this game version; nothing to migrate")
        return out
    bo_dir, bn_dir = base_dir_for(frm), base_dir_for(to)
    if not (bo_dir and (bo_dir / "meta.json").is_file()):
        out["changed"].append(f"the editor has no base data for game version {frm}, so changes the game update made under "
                              "the level cannot be listed; the level's own edits are kept as they are")
        bo = None
    else:
        bo = _meta(bo_dir)
    if not (bn_dir and (bn_dir / "meta.json").is_file()):
        out["cannot"].append(f"the editor has no base data for game version {to} yet; re-export the base data first")
        return out
    bn = _meta(bn_dir)
    on = _objects(bn)
    objs = doc.get("objects") or {}
    # objects the level names
    missing, added_bad, n_moved, n_added = [], [], 0, 0
    for oid, p in objs.items():
        if oid.startswith("crane:added:"):
            n_added += 1
            if (p or {}).get("source", "crane:Machine_Crane") not in on:
                added_bad.append(oid)
        elif not _edited(p, (bo and _objects(bo).get(oid)) or on.get(oid)):
            continue
        elif oid not in on:
            missing.append(oid)
        else:
            n_moved += 1
    if missing:
        out["cannot"].append(f"{len(missing)} objects the level moves are not in game version {to}: {', '.join(missing[:6])}"
                             f"{' ...' if len(missing) > 6 else ''}; their edits are dropped")
    if added_bad:
        out["cannot"].append(f"{len(added_bad)} added cranes copy a crane that is not in game version {to}; they are dropped")
    out["carries"].append(f"{n_moved} moved or edited objects (found by the same names in both versions)")
    if n_added:
        out["carries"].append(f"{n_added - len(added_bad)} added cranes, with their pads and prices")
    if bo is not None:
        oo = _objects(bo)
        shipped = [k for k in set(oo) & set(on) if any(abs(float(oo[k][c]) - float(on[k][c])) > 1e-3 for c in ("x", "z", "yaw"))]
        gone, new = sorted(set(oo) - set(on)), sorted(set(on) - set(oo))
        if shipped:
            out["changed"].append(f"the game update moved {len(shipped)} objects; those the level does not move take their new "
                                  f"places: {', '.join(sorted(shipped)[:6])}")
        if new:
            out["changed"].append(f"{len(new)} objects are new in game version {to} and stay where the game puts them")
        if gone:
            out["changed"].append(f"{len(gone)} objects of game version {frm} are gone in {to}")
        ho = np.fromfile(bo_dir / "height.f32", "<f4")
        hn = np.fromfile(bn_dir / "height.f32", "<f4")
        if ho.shape == hn.shape:
            d = np.abs(hn - ho)
            nch = int((d > 1e-3).sum())
            if nch:
                out["changed"].append(f"the game update changed the shipped ground in {nch} places by up to {float(d.max()):.2f} m; "
                                      "the level's sculpting is kept as a change on top of the new ground")
        so = np.fromfile(bo_dir / "scrap.f32", "<f4")
        sn = np.fromfile(bn_dir / "scrap.f32", "<f4")
        eo, en = bo.get("economy", {}), bn.get("economy", {})
        if so.shape == sn.shape and np.array_equal(so, sn) and eo.get("loose_pieces") == en.get("loose_pieces"):
            out["carries"].append(f"the scrap (pour) grid: the budget is unchanged ({en.get('loose_pieces')} loose pieces)")
        else:
            out["changed"].append(f"the shipped scrap changed ({eo.get('loose_pieces')} to {en.get('loose_pieces')} loose pieces); "
                                  "the level's pour is kept and checked against the new budget at build time")
    out["carries"].append("sculpting, roads, terrain settings and foundation settings (stored as the level's own edits)")
    out["changed"].append("the level must be built again for the new game version; its old build cannot be installed")
    return out


def items(r):
    """The report as {ok, clean, items: [{level, what, why, todo}]}: ok False means not even a copy can be made (no base
    data for the new version); clean means nothing is lost, so the level can simply continue on the new version."""
    ok = not any("no base data for game version" in c and r["to_build"] in c for c in r["cannot"])
    out = [dict(level="warning", what=c[0].upper() + c[1:] + ".", why="It cannot be carried over to the new version.",
                todo="Make a copy for the new version; the original level is kept.") for c in r["cannot"]
           if "no base data" not in c]
    out += [dict(level="error", what=c[0].upper() + c[1:] + ".", why="The editor cannot compare the two versions.",
                 todo="Set up the editor for the new game version first.") for c in r["cannot"] if "no base data" in c]
    out += [dict(level="info", what=c[0].upper() + c[1:] + ".", why="", todo="") for c in r["changed"]]
    out += [dict(level="info", what="Carries over: " + c + ".", why="", todo="") for c in r["carries"]]
    return dict(ok=ok, clean=ok and not r["cannot"], items=out)


def migrate_doc(doc, sculpt, pour, from_build, to_build):
    """(doc, sculpt, pour) for game version to_build: objects that do not exist there are dropped (the report lists
    them), the sculpt and pour grids are kept as they are, and the document records the new version."""
    import copy
    doc = copy.deepcopy(doc)
    bn = base_dir_for(to_build)
    if not (bn and (bn / "meta.json").is_file()):
        raise ValueError(f"the editor has no base data for game version {to_build} yet")
    on = _objects(_meta(bn))
    objs = doc.get("objects") or {}
    doc["objects"] = {oid: p for oid, p in objs.items()
                      if (oid.startswith("crane:added:") and (p or {}).get("source", "crane:Machine_Crane") in on) or oid in on}
    g = dict(doc.get("game") or {})
    g.update(steam_build=str(to_build), migrated_from=str(from_build))
    doc["game"] = g
    return doc, sculpt, pour


def text(r):
    """The report as plain lines."""
    if r["same"]:
        return [f"{r['level']}: made for game version {r['to_build']}; nothing to migrate."]
    lines = [f"{r['level']}: made for game version {r['from_build']} ({r['from_how']}); the game is now {r['to_build']}."]
    lines += ["Carries over:"] + [f"  - {s}" for s in r["carries"]]
    if r["changed"]:
        lines += ["Changed under the level:"] + [f"  - {s}" for s in r["changed"]]
    lines += ["Cannot carry over:"] + ([f"  - {s}" for s in r["cannot"]] or ["  - nothing"])
    return lines


def migrate(level_dir, new_name, to_build=None):
    """Make a migrated copy of the level in the levels folder under new_name: the level's files are copied (never its
    build), objects that do not exist in the new version are dropped, and the copy records the new game version and
    the report (MIGRATION.txt). The original folder is not touched. Returns (new folder, report)."""
    import worldfile                                    # (here: worldfile imports this module's functions lazily too)
    if not worldfile.valid_name(new_name):              # the name first, before any file is looked at
        raise ValueError("the new level name is not valid: level names use letters, digits, - and _ (max 64), and "
                         "not a name Windows keeps for devices (CON, NUL, COM1 ...)")
    try:
        dst = paths.safe_join(paths.levels_dir(), new_name)
    except ValueError:
        raise ValueError("the new level name is not valid: it leads outside the levels folder") from None
    level_dir = Path(level_dir)
    r = report(level_dir, to_build)
    if r["same"]:
        raise ValueError(f"{level_dir.name} was made for this game version; there is nothing to migrate")
    if any("no base data for game version" in c and r["to_build"] in c for c in r["cannot"]):
        raise ValueError(r["cannot"][-1])
    if dst.exists():
        raise ValueError(f"{paths.display(dst)} exists already; choose another name")
    doc = json.loads((level_dir / "level.json").read_text(encoding="utf-8"))
    on = _objects(_meta(base_dir_for(r["to_build"])))
    objs = doc.get("objects") or {}
    keep = {oid: p for oid, p in objs.items()
            if (oid.startswith("crane:added:") and (p or {}).get("source", "crane:Machine_Crane") in on) or oid in on}
    doc["objects"] = keep
    doc["game"] = {"steam_build": r["to_build"], "migrated_from": r["from_build"]}
    tmp = dst.with_name(dst.name + ".partial")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for f in LEVEL_FILES[1:]:
        if (level_dir / f).exists():
            shutil.copy2(level_dir / f, tmp / f)
    (tmp / "level.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    (tmp / "MIGRATION.txt").write_text("\n".join(text(r)) + "\n", encoding="utf-8")
    tmp.rename(dst)
    return dst, r


def main(argv=None):
    ap = argparse.ArgumentParser(description="Report on, or migrate to a new copy, a level made for another game version.")
    ap.add_argument("level")
    ap.add_argument("--to-copy", metavar="NEW_NAME")
    a = ap.parse_args(argv)
    lv = Path(a.level)
    if not (lv / "level.json").exists():                # not a folder with a level: the name of one in the levels folder
        import worldfile
        if not worldfile.valid_name(a.level, existing=True):
            ap.error(f"{a.level!r} is not a level folder, and not the name of a level (letters, digits, - and _)")
        try:
            lv = paths.safe_join(paths.levels_dir(), a.level)
        except ValueError:
            ap.error(f"the folder of level {a.level} is a link that leads outside the levels folder")
    if a.to_copy:
        dst, r = migrate(lv, a.to_copy)
        print("\n".join(text(r)))
        print(f"migrated copy: {paths.display(dst)}")
    else:
        print("\n".join(text(report(lv))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
