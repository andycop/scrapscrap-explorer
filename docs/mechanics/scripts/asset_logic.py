"""Print the serialized fields of game-logic assets (ScriptableObjects) in sharedassets2.assets (pristine) and
resources.assets (installed game): relic definitions, pickups, robots, level settings, quests, machines, crane,
selected piece templates. References are shown as file:path_id (file 0 = the same file).

Read only. Run from an editor checkout (release/1.5), about a minute:
  SCRAPEDIT_CONFIG=<editor>/editor/config.json <editor>/.venv/bin/python -I asset_logic.py <editor checkout> [Class ...]
"""
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import paths  # noqa: E402
import gamefiles  # noqa: E402
from crane_rules import cls_of  # noqa: E402

CLASSES = sys.argv[2:] or None
DEFAULT_PREFIX = ("ActorRelic", "ActorScrap", "Robot", "LevelScrap", "Quest", "ActorRecipeMachine", "ActorMagnetMachine",
                  "ActorCrane", "SkillScrapPress", "SkillAutoCrane", "SkillScrapBot", "SkillHaulBot", "SkillPowerHaulBot",
                  "SkillTrashCompactBot", "SkillMagnetMachine", "SkillLevelTrack", "SkillPlayerDamage")
TEMPLATES = ("SD_DiskSafe_Small", "SD_DiskSafe_Large", "SD_FloppyDisk", "SD_FloppyPickup", "SD_PowerCell", "SD_Ram",
             "SD_TrashCube")
SKIP_KEYS = {"m_GameObject", "m_Enabled", "m_Script", "m_EditorHideFlags", "m_EditorClassIdentifier", "_icon", "_color",
             "_uiColor", "icon", "color"}

env = gamefiles.environment(paths.game_data_dir(), paths.pristine_dir(), ("level2", "sharedassets2.assets",
                                                                           "resources.assets", "globalgamemanagers.assets"))


def short(v):
    if isinstance(v, dict):
        if set(v) == {"m_FileID", "m_PathID"}:
            return f"{v['m_FileID']}:{v['m_PathID']}" if v["m_PathID"] else "null"
        return "{" + ", ".join(f"{k}: {short(x)}" for k, x in v.items() if k not in SKIP_KEYS) + "}"
    if isinstance(v, list):
        if len(v) > 16:
            return "[" + ", ".join(short(x) for x in v[:16]) + f", ... {len(v)} items]"
        return "[" + ", ".join(short(x) for x in v) + "]"
    if isinstance(v, float):
        return f"{v:.4g}"
    return repr(v)


for fname in ("sharedassets2.assets", "resources.assets"):
    f = next(fl for n, fl in env.files.items() if n.endswith(fname))
    for pid, o in f.objects.items():
        if o.type.name != "MonoBehaviour":
            continue
        c = cls_of(o) or "?"
        want = (c in CLASSES) if CLASSES else c.startswith(DEFAULT_PREFIX)
        if not want and c != "SpawnableDefinition":
            continue
        try:
            t = o.read_typetree()
        except Exception as e:
            print(f"\n## {fname} {pid} {c}: cannot read ({e})")
            continue
        if t.get("m_GameObject", {}).get("m_PathID"):
            continue  # a component on a prefab, not an asset
        if c == "SpawnableDefinition" and t.get("m_Name") not in TEMPLATES:
            continue
        print(f"\n## {fname} {pid} {c} '{t.get('m_Name')}'")
        for k, v in t.items():
            if k in SKIP_KEYS or k == "m_Name":
                continue
            s = short(v)
            print(f"   {k} = {s[:600]}" + (" ..." if len(s) > 600 else ""))
