# SPDX-License-Identifier: GPL-3.0-or-later
"""The foundation a new level is given, and that levels which already exist keep theirs (editor/server.py new_document,
shipped_document, the prompts.json routes; editor/compose.py NEW_LEVEL_FOUNDATION; editor/foundations.py UNSET). All of
it is the editor's own choice, not a rule of the game.

  new levels      a new level, from the game's map or blank, is written with the foundation "rest"; from the game's
                  map it differs from the shipped document in that alone
  old levels      a saved level keeps the foundation it stores; one that stores none is read as "original" by the
                  editor, the build and the page; its level.json is not rewritten by opening it or by any route here
  the offer       prompts.json beside the level remembers "Keep as it is": it is not part of level.json, leaves what
                  a build is made from (source_fingerprint) as it was, is copied with the level, and is no member of
                  a world file
  the page        Level settings lists "rest" first (shown as the Improved foundation, marked as recommended), with
                  the other three; no text calls it experimental; the page reads a level with no foundation as
                  "original"

On a made-up base, in a temporary levels folder. Needs nothing from the game. Run: python -I editor/tests/test_new_level_default.py
"""
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-new-level-default-test-")
LEVELS = ROOT / "levels"
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"), levels_dir=str(LEVELS),
                               build_dirs_extra=[], install_log=str(ROOT / "install_log.json"), base_cache_dir=str(ROOT / "base"),
                               tools_dir=str(REPO / "tools"))), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
import compose as C  # noqa: E402
import foundations as FN  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


N, X0, Z0 = C.N, -300.0, -280.0
xc, zc = X0 + np.arange(N) + 0.5, Z0 + np.arange(N) + 0.5
OBJS = [{"id": "crane:A", "kind": "crane", "name": "Crane", "x": 60.0, "z": 20.0, "yaw": 25.0},
        {"id": "building:L1:1", "kind": "building", "name": "Hut", "x": 70.0, "z": 26.0, "yaw": 10.0, "hx": 4.0, "hz": 3.0}]
META = {"grid": {"x0": X0, "z0": Z0, "nx": N, "nz": N, "cell": 1.0}, "objects": OBJS, "height_storable": [-140.0, 559.0],
        "base": {"x": -200.0, "z": -200.0, "y": 0.0, "radius": 20.0, "plateau_inner": 26.0, "plateau_outer": 44.0},
        "economy": {"cubes_per_cell": 3, "loose_pieces": 1000}, "calibration": {"pile_volume_per_piece_m3": 0.8}}
SCRAP = np.zeros((N, N), "<f4"); SCRAP[100, 100] = 5
BASE = SimpleNamespace(meta=META, objects={o["id"]: o for o in OBJS}, x0=X0, z0=Z0, xc=xc, zc=zc, H0=np.full((N, N), 3.0),
                       grid=lambda name: SCRAP)
server.base = lambda: BASE                               # the routes' base data: made up, no game files
client = localclient.client(server.app)
doc_of = lambda n: json.loads((LEVELS / n / "level.json").read_text(encoding="utf-8"))
prompts = lambda n: client.get(f"/api/levels/{n}/prompts").get_json()

print("what a new level is given")
check("the editor's choice for a new level is \"rest\", one of the foundations", C.NEW_LEVEL_FOUNDATION == "rest" == FN.REST and "rest" in FN.FOUNDATIONS)
check("a level that stores none is \"original\"", FN.UNSET == "original")
check("the build takes the same word for a level that stores none",
      "DEFAULT_FOUNDATION = FN.UNSET" in (REPO / "tools" / "build_level.py").read_text(encoding="utf-8")
      and 'settings.get("foundation") or DEFAULT_FOUNDATION' in (REPO / "tools" / "build_level.py").read_text(encoding="utf-8"))
r = client.post("/api/levels", json={"name": "blank", "blank": True})
check("New level, Blank map: made", r.status_code == 200, r.get_data(as_text=True)[:200])
check("  its level.json stores the foundation \"rest\"", doc_of("blank")["settings"].get("foundation") == "rest" and r.get_json()["settings"]["foundation"] == "rest")
check("  every object waits unplaced, so it has no pad of any kind yet", all(p.get("unplaced") for p in doc_of("blank")["objects"].values()))
check("  it is not marked: with \"rest\" there is nothing to offer", not (LEVELS / "blank" / "prompts.json").exists() and prompts("blank") == {"rest_offer": None})
r = client.post("/api/levels", json={"name": "map"})
check("New level, The game's map: made", r.status_code == 200, r.get_data(as_text=True)[:200])
check("  its level.json stores the foundation \"rest\"", doc_of("map")["settings"].get("foundation") == "rest")
strip = lambda d: {k: v for k, v in d.items() if k not in ("created", "modified")}
ship = strip(server.shipped_document("map"))
check("  it is the shipped document but for that", strip(doc_of("map")) == dict(ship, settings=dict(ship["settings"], foundation="rest")) and ship["settings"]["foundation"] == "original")
check("  it is not marked either", not (LEVELS / "map" / "prompts.json").exists() and prompts("map") == {"rest_offer": None})
check("  its crane has a pad in the composed ground, and the shipped document's has none",
      len(C.compose_heightmap(doc_of("map"), sculpt=np.zeros((N, N), "<f4"), base=BASE, stages=True, foundations=False)[1]["crane_pads"]) == 1
      and not C.compose_heightmap(server.shipped_document("map"), sculpt=np.zeros((N, N), "<f4"), base=BASE, stages=True, foundations=False)[1].get("crane_pads"))

print("levels that already exist")
OLD = {"format": 1, "name": "old", "settings": {"notes": "made before"}, "objects": {"building:L1:1": {"x": 90.0, "z": 30.0, "yaw": 0.0}}}
for n, st in (("old", {"notes": "made before"}), ("old-original", {"foundation": "original"}), ("old-surface", {"foundation": "surface"}),
              ("old-conform", {"foundation": "conform"}), ("old-rest", {"foundation": "rest"})):
    d = LEVELS / n; d.mkdir(parents=True)
    (d / "level.json").write_text(json.dumps(dict(OLD, name=n, settings=st), indent=1), encoding="utf-8")
    (d / "sculpt.f32").write_bytes(np.zeros((N, N), "<f4").tobytes()); (d / "pour.f32").write_bytes(SCRAP.tobytes())
raw = {n: (LEVELS / n / "level.json").read_bytes() for n in ("old", "old-original", "old-surface", "old-conform", "old-rest")}
fp = {n: server.source_fingerprint(LEVELS / n) for n in raw}
check("the page is sent a level with no foundation as it is saved, byte for byte", client.get("/api/levels/old").data == raw["old"])
for n, st in (("old", None), ("old-original", "original"), ("old-surface", "surface"), ("old-conform", "conform"), ("old-rest", "rest")):
    doc, _, _ = C.load_level(LEVELS / n)
    stored = (doc.get("settings") or {}).get("foundation")
    check(f"{n}: loaded with the foundation it stores ({st or 'none'}), read as {st or 'original'}",
          stored == st and ((stored or FN.UNSET) == (st or "original")) and C.is_rest(doc) == (st == "rest"))
check("none of them has been asked about \"rest\"", all(prompts(n) == {"rest_offer": None} for n in raw))

print("the offer's answer, kept beside the level")
r = client.post("/api/levels/old/prompts", json={"rest_offer": "declined"})
check("Keep as it is: noted", r.status_code == 200 and r.get_json() == {"rest_offer": "declined"} and prompts("old") == {"rest_offer": "declined"})
check("  in prompts.json in the level's folder", json.loads((LEVELS / "old" / "prompts.json").read_text(encoding="utf-8")) == {"rest_offer": "declined"})
check("  level.json is not touched", (LEVELS / "old" / "level.json").read_bytes() == raw["old"])
check("  what a build is made from is the same", server.source_fingerprint(LEVELS / "old") == fp["old"])
for bad in ({}, {"rest_offer": "yes"}, {"rest_offer": None}):
    r = client.post("/api/levels/old-original/prompts", json=bad)
    check(f"an answer other than declined is refused ({json.dumps(bad)})", r.status_code == 400 and prompts("old-original") == {"rest_offer": None})
check("a level that is not there: 404", client.get("/api/levels/nope/prompts").status_code == 404 and client.post("/api/levels/nope/prompts", json={"rest_offer": "declined"}).status_code == 404)
(LEVELS / "old-surface" / "prompts.json").write_text("{not json", encoding="utf-8")
check("a damaged prompts.json reads as not asked", prompts("old-surface") == {"rest_offer": None})
(LEVELS / "old-surface" / "prompts.json").write_text('{"rest_offer": "something else", "x": 1}', encoding="utf-8")
check("  and so does a value the editor does not know", prompts("old-surface") == {"rest_offer": None})
r = client.post("/api/levels/old/copy", json={"to": "old-copy"})
check("a copy of the level carries the answer", r.status_code == 200 and prompts("old-copy") == {"rest_offer": "declined"}
      and (LEVELS / "old-copy" / "level.json").read_bytes() == raw["old"])
r = client.post("/api/levels/old-original/copy", json={"to": "orig-copy"})
check("a copy of a level not asked yet has no answer", r.status_code == 200 and not (LEVELS / "orig-copy" / "prompts.json").exists())
r = client.post("/api/levels", json={"name": "old", "blank": True, "overwrite": True})
check("a new blank map made over a level of the same name has no answer left", r.status_code == 200 and not (LEVELS / "old" / "prompts.json").exists()
      and doc_of("old")["settings"]["foundation"] == "rest")
check("the other saved levels are as they were, byte for byte", all((LEVELS / n / "level.json").read_bytes() == raw[n] for n in raw if n != "old")
      and all(server.source_fingerprint(LEVELS / n) == fp[n] for n in raw if n != "old"))

print("sharing")
sys.path.insert(0, str(REPO / "scrapworld" / "src"))
import scrapworld.core as F  # noqa: E402
check("the world file format knows \"rest\"", "rest" in F.FOUNDATIONS and tuple(F.FOUNDATIONS) == tuple(FN.FOUNDATIONS))
check("prompts.json is no member of a world file", "prompts.json" not in F.MEMBERS + F.MEMBERS_ABS and server.PROMPTS_FILE not in server.LEVEL_FILES)

print("the page")
JS = EDITOR / "static" / "js"
panels, main = (JS / "panels.js").read_text(encoding="utf-8"), (JS / "main.js").read_text(encoding="utf-8")
names = (JS / "foundationnames.js").read_text(encoding="utf-8")
order = re.search(r"export const FOUNDATION_ORDER = \[([^\]]+)\]", names)
order = re.findall(r'"(\w+)"', order.group(1)) if order else []
table = {m.group(1): (m.group(2), m.group(3)) for m in re.finditer(r'^  (\w+): \{ name: "([^"]+)", tag: "([^"]*)"', names, re.M)}
opts = [(v, table[v][0] + (f" ({table[v][1]})" if table[v][1] else "")) for v in order if v in table]
check("Level settings lists rest first, then original, surface and conform", order == ["rest", "original", "surface", "conform"] and len(opts) == 4
      and "FOUNDATION_ORDER" in panels[panels.index("const fsel"):panels.index("fsel.addEventListener")], order)
check("  rest is the one marked as recommended, and no choice shows its stored word", "(recommended)" in opts[0][1] and not any("(recommended)" in t for _, t in opts[1:])
      and not any(re.search(r"\b(rest|surface|conform)\b", t, re.I) for _, t in opts), opts)
check("  no choice is longer than the longest one was (the control keeps its size)", max(len(t) for _, t in opts) <= len("rest: on the level's own ground, no lift (experimental)"), opts)
texts = panels + main + names + (EDITOR.parent / "docs" / "manual.md").read_text(encoding="utf-8")
hits = [m.group(0) for m in re.finditer(r"[^.\n]*(\brest\b|Improved foundation)[^.\n]*experimental[^.\n]*|[^.\n]*experimental[^.\n]*(\"rest\"|improved foundation)[^.\n]*", texts, re.I)]
check("no text of the page or the manual calls rest (the Improved foundation) experimental", not hits and table.get("rest", ("", "x"))[1] == "recommended", hits[:3])
check("the page reads a level with no foundation as \"original\"", re.search(r'doc\.settings = Object\.assign\(\{ notes: "", foundation: "original"', main) is not None)
check("the offer is made for \"original\" only, by the setting's own change", 'S.level.settings.foundation === "original"' in main and 'setFoundation("rest")' in main
      and "export const setFoundation = (v) => setSetting(foundationStep(v), \"foundation\", v, recompose);" in panels
      and "fsel.addEventListener(\"change\", () => setFoundation(fsel.value));" in panels)

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
