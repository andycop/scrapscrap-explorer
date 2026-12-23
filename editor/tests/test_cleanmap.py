# SPDX-License-Identifier: GPL-3.0-or-later
"""The clean map (GitHub issue 1): objects a level leaves out of the game (level.json objects[id].unplaced) and
levels with less scrap than the map ships.

  1. the level contents numbers (editor/economy.py) use the page's constants (static/js/state.js), and the
     buy-everything figures are the register's (docs/game-facts.md F-126, GitHub issue 27)
  2. world files: format 1 for every level that does not use the clean map, format 2 when it does; both read back;
     format 1 cannot carry unplaced objects or sink_all_cliffs
  3. the removal of baked pieces on its own (tools/unplace.py), on the shipped baked world: kept pieces unchanged and
     in order, links between kept pieces kept and re-indexed, the rest gone, the object table updated, nothing else
     in the file changed, read back with the game's own class layouts; nothing to remove gives identical bytes
  4. builds, physics and pictures off; independent edits share a level:
       unedited    the shipped level and scrap: byte-identical to the shipped files
       fewer       one unplaced object of each kind, their pieces parked; scrap taken out of the middle of the deepest
                   pile: left out, nothing left hanging or floating
       more        one unplaced object of each kind, their pieces removed; another building placed back bare with
                   everything poured; 50,001 pieces more than the game ships, added to the baked world
       blank       the server's clear_document and an empty grid: nothing left, reads back
       placedback  a blank level with three buildings placed back: in place with its scrap, moved with its scrap, and
                   with its scrap missing from the grid

Reads the game files from the pristine backup (read only); writes only to a temporary folder. Five builds,
about five minutes.

Run: python -I editor/tests/test_cleanmap.py
"""
import io
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


print("level contents use the page's constants")
import economy  # noqa: E402
js = (EDITOR / "static" / "js" / "state.js").read_text(encoding="utf-8")
m = re.search(r"export const ECON = (\{[^}]*\})", js)
js_econ = json.loads(re.sub(r"(\w+):", r'"\1":', m.group(1))) if m else None
check("ECON matches state.js", js_econ == economy.ECON, (js_econ, economy.ECON))
m = re.search(r"export const CRANE_COST = (\{[^}]*\})", js)
js_cc = json.loads(re.sub(r"(\w+):", r'"\1":', m.group(1))) if m else None
check("CRANE_COST matches state.js", js_cc == economy.CRANE_COST, js_cc)
m = re.search(r"\| F-126 \| Buying everything costs ([\d,]+) power cells \(([\d,]+) of them mega unlocks\), (\d+) RAM and "
              r"(\d+) floppies", (REPO / "docs" / "game-facts.md").read_text(encoding="utf-8"))
reg = tuple(int(g.replace(",", "")) for g in m.groups()) if m else None
ours = tuple(economy.ECON[k] for k in ("upgradeCells", "megaCells", "upgradeRam", "upgradeFloppies"))
check("buying everything is the register's F-126 (cells, of them megas, RAM, floppies)", reg == ours, (reg, ours))

require("test_cleanmap", base=True, pristine=True)
import compose as C  # noqa: E402
import worldfile as W  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
needs.ignore_real_game()                         # the real game may be running on this machine
print("summary passes the clean map keys through")
check("build_summary keeps unplaced, level_contents, removed_pieces", all(k in server.build_summary({"unplaced": 1, "level_contents": 2, "removed_pieces": 3})
      for k in ("unplaced", "level_contents", "removed_pieces")))
ROOT = needs.temp_root("scrapedit-cleanmap-test-")
b = C.load_base()
N = C.N
e = b.meta["economy"]

lc = economy.level_contents(server.shipped_document("x"), b, e["loose_pieces"])
check("the shipped map: every object placed", all(v["placed"] == v["shipped"] and v["unplaced"] == 0 for v in lc["objects"].values()), lc["objects"])
check("the shipped map: RAM and floppies as shipped", lc["resources"]["ram"]["present"] == economy.ECON["ramSupply"]
      and lc["resources"]["floppies"]["present"] == economy.ECON["floppySupply"], lc["resources"])
check("the shipped map: power cells as shipped", abs(lc["resources"]["power_cells"]["present"] - lc["resources"]["power_cells"]["shipped"]) < 0.5,
      lc["resources"]["power_cells"])
check("the shipped map: all relics", lc["resources"]["relics"]["present"] == 18, lc["resources"]["relics"])
blank = server.clear_document(server.shipped_document("blank"), b)
lc = economy.level_contents(blank, b, 0.0)
check("a blank level: nothing placed, every object unplaced", all(v["placed"] == 0 and v["unplaced"] == v["shipped"] for v in lc["objects"].values()), lc["objects"])
check("a blank level: no RAM, floppies, power cells or relics, buying everything costs the same",
      all(lc["resources"][k]["present"] == 0 for k in ("ram", "floppies", "power_cells", "relics"))
      and lc["resources"]["ram"]["buy_everything"] == economy.ECON["upgradeRam"], lc["resources"])
check("a blank level: the whole budget remains", lc["scrap"]["loose_remaining"] == e["loose_pieces"], lc["scrap"])

print("world files: format 1 unless the level uses the clean map")
sculpt0 = np.zeros((N, N), np.float32)
pour0 = b.grid("scrap.f32").astype(np.float32)


def world_json(data):
    return json.loads(zipfile.ZipFile(io.BytesIO(data)).read("world.json"))


def rezip(data, edit):
    """The world file with world.json changed by edit(dict)."""
    zin = zipfile.ZipFile(io.BytesIO(data)); out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for info in zin.infolist():
            raw = zin.read(info.filename)
            if info.filename == "world.json":
                w = json.loads(raw); edit(w); raw = json.dumps(w).encode()
            z.writestr(info, raw)
    return out.getvalue()


doc = server.shipped_document("w1")
w1 = W.export_world(doc, sculpt0, pour0, b)
check("an ordinary level is written as format 1", world_json(w1)["format"] == 1, world_json(w1)["format"])
r1 = W.read_world(w1, b, {})
check("  reads back as format 1, no unplaced count", r1["format"] == 1 and "unplaced_objects" not in r1["counts"], r1["counts"])
xzy = lambda objs: {k: (p["x"], p["z"], p["yaw"], p.get("unplaced")) for k, p in objs.items()}
check("  objects read back at the same places, none unplaced", xzy(r1["level"]["objects"]) == xzy(W.check_level(doc, b, 1)["objects"])
      and not any(p.get("unplaced") for p in r1["level"]["objects"].values()))
doc2 = server.shipped_document("w2")
for oid in ("puzzle:Puzzle_CableMatch", "safe:352335", "building:L1:690"):
    doc2["objects"][oid]["unplaced"] = True
w2 = W.export_world(doc2, sculpt0, pour0, b)
check("a level with unplaced objects is written as format 2", world_json(w2)["format"] == 2, world_json(w2)["format"])
r2 = W.read_world(w2, b, {})
got = sorted(k for k, p in r2["level"]["objects"].items() if p.get("unplaced"))
check("  reads back as format 2 with the same unplaced objects", r2["format"] == 2 and got == ["building:L1:690", "puzzle:Puzzle_CableMatch", "safe:352335"], got)
check("  counts its unplaced objects", r2["counts"].get("unplaced_objects") == 3, r2["counts"])
w3 = W.export_world(blank, sculpt0, np.zeros((N, N), np.float32), b)
r3 = W.read_world(w3, b, {})
check("a blank level: format 2, sink_all_cliffs and the empty grid read back",
      r3["format"] == 2 and r3["level"]["settings"].get("sink_all_cliffs") is True and float(r3["pour"].sum()) == 0.0,
      (r3["format"], r3["level"]["settings"], float(r3["pour"].sum())))
doc4 = server.shipped_document("w4"); doc4["settings"]["sink_all_cliffs"] = True
check("sink_all_cliffs alone makes format 2", world_json(W.export_world(doc4, sculpt0, pour0, b))["format"] == 2)
doc6 = server.shipped_document("w6"); doc6["objects"]["building:L1:690"]["riders"] = "released"
w6 = W.export_world(doc6, sculpt0, pour0, b)
r6 = W.read_world(w6, b, {})
check("a bare building (riders released) makes format 2 and reads back", world_json(w6)["format"] == 2
      and r6["level"]["objects"]["building:L1:690"].get("riders") == "released", world_json(w6)["format"])
doc7 = server.shipped_document("w7"); doc7["objects"]["building:L1:690"]["riders"] = "with"
check('riders "with" is the same as absent: format 1', world_json(W.export_world(doc7, sculpt0, pour0, b))["format"] == 1)
doc8 = server.shipped_document("w8"); bo8 = b.objects["building:L1:690"]
doc8["objects"]["building:L1:690"].update(x=bo8["x"] + 30, riders_at={"x": bo8["x"] + 30, "z": bo8["z"], "yaw": bo8["yaw"]})
w8 = W.export_world(doc8, sculpt0, pour0, b)
r8 = W.read_world(w8, b, {})
check("riders_at (where a building's rider counts sit) makes format 2 and reads back", world_json(w8)["format"] == 2
      and r8["level"]["objects"]["building:L1:690"].get("riders_at") == doc8["objects"]["building:L1:690"]["riders_at"],
      r8["level"]["objects"]["building:L1:690"])
try:
    W.check_level(doc8, b, 1); x8 = ""
except W.WorldError as x:
    x8 = str(x)
check("riders_at in a format 1 file is refused", "format 2" in x8, x8)
doc8["objects"]["building:L1:690"]["riders_at"] = {"x": 1.0, "z": 2.0}
try:
    W.check_level(doc8, b, 2); x8 = ""
except W.WorldError as x:
    x8 = str(x)
check("riders_at without a yaw is refused", "missing" in x8, x8)
doc5 = server.shipped_document("w5"); doc5["objects"]["relic:ActorRelic_StaminaBar"]["unplaced"] = False; doc5["settings"]["sink_all_cliffs"] = False
w5 = W.export_world(doc5, sculpt0, pour0, b)
check("unplaced false and sink_all_cliffs false are the same as absent: format 1", world_json(w5)["format"] == 1
      and "unplaced" not in W.read_world(w5, b, {})["level"]["objects"]["relic:ActorRelic_StaminaBar"])


def refused(data):
    try:
        W.read_world(data, b, {})
    except W.WorldError as x:
        return str(x)
    return None


msg = refused(rezip(w2, lambda w: (w.update(format=1), w["counts"].pop("unplaced_objects", None))))
check("a format 1 file cannot hold unplaced objects", msg is not None and "format 2" in msg, msg)
msg = refused(rezip(w2, lambda w: w.update(format=4)))
check("a newer format is refused as before", msg == "unsupported world file format (made by a newer editor?)", msg)
try:
    W.check_level(dict(server.shipped_document("x"), objects={"crane:added:" + "0" * 32: {"x": 0, "z": 0, "yaw": 0, "added": True,
                  "source": "crane:Machine_Crane", "save_id": 1, "name": "c", "unplaced": True}}), b, 2)
    msg = None
except W.WorldError as x:
    msg = str(x)
check("an added crane cannot be unplaced (it is removed instead)", msg is not None, msg)

print("removing baked pieces on its own (tools/unplace.py)")
import paths  # noqa: E402
from ss import Game, ASSETS  # noqa: E402
import foundations as FN  # noqa: E402
import unplace as U  # noqa: E402
g = Game(str(paths.game_data_dir()), str(paths.pristine_dir()))
core = g.core()
bd = FN.building_bodies(g, core.world_heights().astype(np.float64), float(core.origin[0]), float(core.origin[2]), float(core.scale[0]))
obj, bl, sf = bd["bw_obj"], bd["bl"], g.files[ASSETS]
orig = bytes(g.raw[ASSETS])
counts = [L.count for L in bl.layers]
n = sum(counts)
recs = np.concatenate([L.rec for L in bl.layers]).copy()
links = [L.link_rows.copy() for L in bl.layers]
raw = bytearray(orig)
raw, size, info, how = U.apply_removal(raw, sf, obj, {})
check("nothing to remove: bytes identical", raw == bytearray(orig) and size == obj.byte_size and info is None)
raw, size, info, how = U.apply_removal(raw, sf, obj, U.layer_drop(bl, np.zeros(n, bool)))
check("an all-false mask: bytes identical", raw == bytearray(orig) and size == obj.byte_size)
rng = np.random.default_rng(5)
drop = np.zeros(n, bool); drop[rng.choice(n, 30000, replace=False)] = True
for li, L in enumerate(bl.layers):                 # make sure linked pieces are among the removed ones in both layers
    off = sum(counts[:li])
    drop[off + links[li]["a"][:50]] = True
dl = U.layer_drop(bl, drop)
raw, size, info, how = U.apply_removal(raw, sf, obj, dl)
check("removal is stored in place", how == "in place", how)
bl2 = U.check_layers(raw, obj.byte_start, size)
check("pieces per layer", [L.count for L in bl2.layers] == [int((~drop[sum(counts[:i]):sum(counts[:i + 1])]).sum()) for i in range(len(counts))],
      [L.count for L in bl2.layers])
check("kept pieces unchanged and in order", np.array_equal(np.concatenate([L.rec for L in bl2.layers]), recs[~drop]))
ok_links = True
for li, L2 in enumerate(bl2.layers):
    off = sum(counts[:li]); keep_l = ~drop[off:off + counts[li]]
    old = links[li]; ka = recs["key"][off:off + counts[li]]
    stay = keep_l[old["a"]] & keep_l[old["b"]]
    want = sorted(zip(ka[old["a"][stay]], ka[old["b"][stay]]))
    kb = L2.rec["key"]; new = L2.link_rows
    have = sorted(zip(kb[new["a"]], kb[new["b"]]))
    other_same = all(np.array_equal(new[f], old[stay][f]) for f in new.dtype.names if f not in ("a", "b"))
    ok_links &= want == have and other_same and len(new) == info[li][3] and int(stay.sum()) == info[li][3]
check("links between kept pieces kept (by key), re-indexed, the rest gone", ok_links, info)
check("object table: the new size", struct.unpack_from("<I", raw, U.object_table_entry(raw, sf, type("O", (), {"path_id": obj.path_id,
      "byte_start": obj.byte_start, "byte_size": size})()))[0] == size, size)
check("the bytes after the new end are zero", not any(raw[obj.byte_start + size:obj.byte_start + obj.byte_size]))
diff = np.flatnonzero(np.frombuffer(bytes(raw), np.uint8) != np.frombuffer(orig, np.uint8))
outside = diff[(diff < obj.byte_start) | (diff >= obj.byte_start + obj.byte_size)]
check("outside the object only the 4 size bytes of its table entry changed", len(outside) <= 4 and (len(outside) == 0 or outside.max() < sf.header.data_offset),
      outside[:8])
check("the file keeps its size", len(raw) == len(orig))
out = ROOT / "removal"; out.mkdir()
(out / ASSETS).write_bytes(raw)
tt = U.typetree_pieces(out / ASSETS, paths.game_data_dir(), obj.path_id)
check("read back with the game's own class layouts", tt == ([L.count for L in bl2.layers], [len(L.link_rows) for L in bl2.layers], size), tt)
all_drop = U.layer_drop(bl, np.ones(n, bool))
raw_e = bytearray(orig)
raw_e, size_e, _, _ = U.apply_removal(raw_e, sf, obj, all_drop)
check("every piece removed: empty layers that parse", [L.count for L in U.check_layers(raw_e, obj.byte_start, size_e).layers] == [0] * len(counts))
(out / ASSETS).write_bytes(raw_e)
tt = U.typetree_pieces(out / ASSETS, paths.game_data_dir(), obj.path_id)
check("  and read back with the game's layouts", tt == ([0] * len(counts), [0] * len(counts), size_e), tt)

print("adding pieces on its own (clones appended to layer 0, the object grown)")
L0 = bl.layers[0]
src_ = np.flatnonzero(rng.random(counts[0]) < 0.004)[:1000]
add = L0.rec[src_].copy(); add["key"] = np.arange(len(add)) + L0.next_key; add["pos"][:, 1] += 50
drop2 = np.zeros(n, bool); drop2[rng.choice(n, 500, replace=False)] = True
raw_g, size_g, info_g, how_g = U.apply_removal(bytearray(orig), sf, obj, U.layer_drop(bl, drop2), add)
check("500 removed and 1,000 added: the object grows", how_g == "grown" and size_g > obj.byte_size, (how_g, size_g))
blg = U.check_layers(raw_g, obj.byte_start, size_g)
check("  kept pieces in order, then the added ones", np.array_equal(np.concatenate([blg.layers[0].rec[:-len(add)], blg.layers[1].rec]), recs[~drop2])
      and np.array_equal(blg.layers[0].rec[-len(add):], add))
check("  NextKey moved past the added keys", blg.layers[0].next_key == int(add["key"].max()) + 1 and blg.layers[1].next_key == bl.layers[1].next_key,
      (blg.layers[0].next_key, int(add["key"].max())))
check("  keys unique", len(np.unique(blg.layers[0].rec["key"])) == blg.layers[0].count)
check("  header file size", struct.unpack_from(">Q", raw_g, 24)[0] == len(raw_g) and len(raw_g) - len(orig) == U.a16(size_g) - U.a16(obj.byte_size),
      (len(raw_g) - len(orig)))
import UnityPy  # noqa: E402
env_g = UnityPy.Environment(); env_g.load_file(bytes(raw_g), name=ASSETS)
sf_g = next(iter(env_g.files.values()))
later_ok = all(bytes(raw_g[sf_g.objects[p].byte_start:sf_g.objects[p].byte_start + sf_g.objects[p].byte_size]) == orig[o.byte_start:o.byte_start + o.byte_size]
               for p, o in sf.objects.items() if p != obj.path_id)
check("  UnityPy loads the whole file; every other object byte-identical", len(sf_g.objects) == len(sf.objects) and later_ok)
(out / ASSETS).write_bytes(raw_g)
tt = U.typetree_pieces(out / ASSETS, paths.game_data_dir(), obj.path_id)
check("  read back with the game's own class layouts", tt == ([L.count for L in blg.layers], [len(L.link_rows) for L in blg.layers], size_g), tt)
try:
    U.apply_removal(bytearray(orig), sf, obj, {}, np.r_[add[:1], add[:1]])
    msg = None
except ValueError as x:
    msg = str(x)
check("  duplicate keys are refused", msg is not None, msg)
(out / ASSETS).unlink()
del raw, raw_e, raw_g, orig, g, bd, bl, bl2, blg, recs, env_g, sf_g
import gc  # noqa: E402
gc.collect()

print("builds")
import build_level as BL  # noqa: E402


def build(name, doc, pour, sculpt=None, **switches):
    keep = {k: getattr(BL, k) for k in switches}
    for k, v in switches.items():
        setattr(BL, k, v)
    import shutil
    for old_ in ROOT.glob("*-out"):                      # one build at a time on disk (each is about 1 GB)
        shutil.rmtree(old_)
    try:
        lv = ROOT / name; lv.mkdir()
        (lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
        (lv / "sculpt.f32").write_bytes((sculpt if sculpt is not None else sculpt0).astype("<f4").tobytes())
        (lv / "pour.f32").write_bytes(pour.astype("<f4").tobytes())
        # no physics: test_physics and test_floating test it
        r_ = BL.build(lv, ROOT / f"{name}-out", log=lambda *a: None, images=False, physics=False)
        try:                                             # the server sends the whole result as JSON
            json.dumps(r_); json.dumps(server.build_summary(r_.get("stats") or {}))
            js_ok = True
        except TypeError as x:
            js_ok = str(x)
        check(f"{name}: the build result and its summary are JSON", js_ok is True, js_ok)
        return r_
    finally:
        for k, v in keep.items():
            setattr(BL, k, v)


print("  1. unedited: the shipped level, exactly the shipped scrap")
r = build("unedited", server.shipped_document("unedited"), pour0)
st = r["stats"]
check("an unedited level passes and is byte-identical to the shipped files", r["ok"] and st.get("unchanged") is True
      and all((st.get("identical_to_pristine") or {}).values()), (r["fails"][:2], st.get("identical_to_pristine")))
check("  and removes nothing", not (st.get("removed_pieces") or {}).get("total"), st.get("removed_pieces"))

import foundations as FN2  # noqa: E402
from baked_layers import BakedLayers  # noqa: E402
counts_ = server.rider_counts()
Bb = FN2.bodies(b.dir)
struct_ = np.asarray(Bb.piece_struct, bool)


def rider_pieces(oid):
    """The loose pieces riding on a building of the shipped map (indices into the arrays of Bb)."""
    s_ = np.asarray(Bb.body_sel[Bb.ids.index(oid)])
    return s_[~struct_[s_]]


ship = (paths.pristine_dir() / ASSETS).read_bytes()
env0 = UnityPy.Environment(); env0.load_file(ship, name=ASSETS)
sf0 = next(iter(env0.files.values()))
bw_id = obj.path_id
layers0 = BakedLayers(type("G", (), {"raw": {ASSETS: ship}})(), sf0.objects[bw_id]).layers
shipped_at = [{p.tobytes(): int(k) for p, k in zip(L.rec["pos"], L.rec["key"])} for L in layers0]


def shipped_keys(sel, layer):
    """The keys of the pieces sel (indices into the arrays of Bb) that are in this layer of the shipped file, found by
    their exact position."""
    return [shipped_at[layer][p.tobytes()] for p in Bb.pos[sel].astype("<f4") if p.tobytes() in shipped_at[layer]]


# one object of each kind is left out in builds 2 and 3
one = {"puzzle": "puzzle:Puzzle_CableMatch", "relic": "relic:ActorRelic_StaminaBar", "crane": "crane:Machine_Crane",
       "building": "building:L1:690", "safe": "safe:352335"}
bpieces = b.objects[one["building"]]["pieces"]


def one_unplaced(name):
    d_ = server.shipped_document(name)
    for oid in one.values():
        d_["objects"][oid]["unplaced"] = True
    return d_


def check_one_unplaced(tag, r, pour):
    """What holds for a level with one unplaced object of each kind, whatever becomes of its pieces."""
    st = r["stats"]
    check(f"{tag}: passes its checks", r["ok"], r["fails"][:3])
    check(f"{tag}: counts per kind", all(st["unplaced"][k] == 1 for k in one), st["unplaced"])
    check(f"{tag}: the puzzle, relic and crane are switched off",
          st.get("switched_off") == ["ActorRelic_StaminaBar", "Machine_Crane", "Puzzle_CableMatch"], st.get("switched_off"))
    sc, rp = st["scrap"], st["removed_pieces"]
    check(f"{tag}: scrap placed as the grid asks", sc["placed"] == sc["grid_total"] == int(round(float(pour.astype(np.float64).sum()))), sc)
    tt = rp.get("typetree_read_back")
    check(f"{tag}: the baked world reads back with the game's layouts", tt is not None and sum(tt["pieces"]) == st["pieces"]["in_build"], tt)
    lc = st["level_contents"]
    check(f"{tag}: level contents in the report", lc["objects"]["puzzle"]["unplaced"] == 1 and lc["resources"]["ram"]["present"] == 26
          and lc["resources"]["floppies"]["present"] == 102, lc["resources"])


print("  2. fewer: one unplaced object of each kind with its pieces parked, scrap taken out of the middle of the deepest pile")
j_, i_ = np.unravel_index(np.argmax(pour0), pour0.shape)
g_ = pour0.copy(); g_[j_ - 4:j_ + 5, i_ - 4:i_ + 5] = 0
r = build("fewer", one_unplaced("fewer"), g_, UNPLACED_PIECES="park")
st = r["stats"]; sc, rp = st["scrap"], st["removed_pieces"]
check_one_unplaced("fewer", r, g_)
check("fewer: the building and the safe are parked", rp["parked"] == bpieces + 1 and rp["buildings"] == 0 and rp["safes"] == 0, rp)
check("fewer: the pieces taken out are left out", sc["left_out"] == int(round(float(pour0[j_ - 4:j_ + 5, i_ - 4:i_ + 5].sum())))
      and sc["left_out"] == sc["available"] - sc["placed"] and rp["loose_left_out"] == sc["left_out"], sc)
us = st.get("unsupported_in_changed_area") or {}
# One piece more than the shipped map is allowed. Measured 2026-12-16 on this pile: the one extra piece stays put
# while the piece under it is lowered by the settle; it is buried inside the pile (14 pieces lie over it) and cannot
# be seen. The build itself only warns above the shipped count plus 5. Accepted by the project owner, 2026-12-16.
check("fewer: no piece left hanging (unsupported at most one more than in the shipped map there)",
      us and us["build"] <= us["shipped"] + 1, us)
check("fewer: no poured piece floating", st.get("floating_replay") == 0, st.get("floating_replay"))

print("  3. more: one unplaced object of each kind with its pieces removed, another building put away and placed back bare")
print("     with everything poured, and 50,001 pieces more than the game ships")
bid = "building:L1:2403"
sel_ = rider_pieces(bid)
check("rider counts from the server match the builder's riders", counts_[bid] == len(sel_) > 0, (counts_[bid], len(sel_)))
EXTRA = 50001                                            # an odd number, so the padding after the grown object is tested
cnt_ = np.zeros((N, N)); np.add.at(cnt_, (np.floor(Bb.pos[sel_, 2] - b.z0).astype(int), np.floor(Bb.pos[sel_, 0] - b.x0).astype(int)), 1)
g_ = pour0.astype(np.float64) - cnt_                     # put away: its riders leave the grid (the budget goes up)
side = int(np.ceil(np.sqrt(EXTRA / 20)))
j0, i0 = N // 2 + 60, N // 2 + 60                        # a block beside the base: those riders and the added pieces
g_[j0:j0 + side, i0:i0 + side] += (len(sel_) + EXTRA) / side ** 2
g_ = g_.astype(np.float32)
docb = one_unplaced("more"); docb["objects"][bid]["riders"] = "released"
r = build("more", docb, g_)
st = r["stats"]; sc, rp = st["scrap"], st["removed_pieces"]
check_one_unplaced("more", r, g_)
check("more: the building and the safe are removed", rp["buildings"] == bpieces and rp["safes"] == 1 and rp["parked"] == 0, rp)
check("more: the bare building's riders are loose scrap, and so are the unplaced one's", st["riders"]["of_bare_buildings"] == len(sel_)
      and st["riders"]["bare_buildings"] == 1 and st["riders"]["of_unplaced_buildings"] == counts_[one["building"]], st["riders"])
lc = economy.level_contents(docb, b, float(g_.astype(np.float64).sum()), counts_)
check("more: contents give the bare building's riders as released", lc["buildings"][bid] == {"riders": len(sel_), "state": "released"}, lc["buildings"][bid])
check("more: the numbers", sc["in_level"] == e["loose_pieces"] + EXTRA and sc["difference_from_shipped"] == EXTRA and sc["added"] == EXTRA
      and sc["left_out"] == 0 and rp["loose_left_out"] == 0, {k: sc[k] for k in ("in_level", "added", "left_out")})
check("more: removed and added add up", st["pieces"]["in_build"] == e["total_pieces"] - bpieces - 1 + EXTRA, st["pieces"])
check("more: one neutral note, no failure", sum("more than the game was made with" in w for w in r["warnings"]) == 1, r["warnings"][:2])
raw1 = (ROOT / "more-out" / ASSETS).read_bytes()
env1 = UnityPy.Environment(); env1.load_file(raw1, name=ASSETS)
sf1 = next(iter(env1.files.values()))
o1 = sf1.objects[bw_id]
check("more: the baked world has grown, to a size that needs padding", rp["stored"] == "grown" and o1.byte_size > sf0.objects[bw_id].byte_size
      and o1.byte_size % 16 != 0, (rp["stored"], o1.byte_size, o1.byte_size % 16))
bl1 = BakedLayers(type("G", (), {"raw": {ASSETS: raw1}})(), o1)
ks = bl1.layers[0].rec["key"]
check("more: keys unique, NextKey advanced past the added ones", len(np.unique(ks)) == len(ks) and bl1.layers[0].next_key == int(ks.max()) + 1
      and bl1.layers[0].next_key >= 352354 + EXTRA, (bl1.layers[0].next_key, int(ks.max())))
same = all(raw1[sf1.objects[p].byte_start:sf1.objects[p].byte_start + sf1.objects[p].byte_size] == ship[o.byte_start:o.byte_start + o.byte_size]
           for p, o in sf0.objects.items() if p != bw_id)
check("more: every other object in the file byte-identical, the header size right", same and sf1.header.file_size == len(raw1))
gone_ = np.asarray(Bb.struct_sel[Bb.ids.index(one["building"])])                  # the removed building's structure
gone0, gone1 = (len(shipped_keys(gone_, li)) for li in (0, 1))
check("the unplaced building's pieces are found in the shipped file", gone0 + gone1 == len(gone_) == bpieces, (gone0, gone1, bpieces))
tt = (rp.get("typetree_read_back") or {}).get("pieces")
check("more: read back with the game's layouts, layer by layer (the safe is in the first)", tt == [244580 + EXTRA - gone0 - 1, 1526 - gone1],
      (tt, gone0, gone1))
del raw1, env1, sf1, o1, bl1, ks

print("  4. blank: Clear the map")
r = build("blank", blank, np.zeros((N, N), np.float32))
st = r["stats"]
check("blank: passes its checks", r["ok"], r["fails"][:3])
check("blank: every object unplaced", all(st["unplaced"][k] == v for k, v in (("building", 83), ("puzzle", 14), ("relic", 18), ("safe", 20), ("crane", 3))), st["unplaced"])
check("blank: 35 scene objects switched off", len(st.get("switched_off") or []) == 35, len(st.get("switched_off") or []))
check("blank: every baked piece removed", st["removed_pieces"]["total"] == e["total_pieces"] and st["pieces"]["in_build"] == 0, st["removed_pieces"])
check("blank: the empty baked world reads back with the game's layouts", (st["removed_pieces"].get("typetree_read_back") or {}).get("pieces") == [0, 0],
      st["removed_pieces"].get("typetree_read_back"))
check("blank: every cliff removed", st["cliffs"] and all(c["action"] == "removed" for c in st["cliffs"]), len(st["cliffs"]))
check("blank: no scrap, nothing beyond the grid", st["scrap"]["placed"] == 0 and st["scrap"]["beyond_grid"] == 0, st["scrap"])
check("blank: shortages are numbers, not failures", r["ok"] and st["level_contents"]["resources"]["power_cells"]["present"] == 0)

print("  5. placed back: a blank map with three buildings placed back (the page's put away / place back): one in place with")
print("     its scrap in the grid, one 25 m away with its scrap in the grid, one in place with its scrap not in the grid")
riders_c = localclient.client(server.app).get("/api/base/riders?counts=1").get_json()
IN_PLACE, MOVED, NO_GRID = "building:L1:690", "building:L1:1623", "building:L1:2403"
back_ = (IN_PLACE, MOVED, NO_GRID)
docp = server.clear_document(server.shipped_document("placedback"), b)
for oid in back_:
    docp["objects"][oid].pop("unplaced")
docp["objects"][MOVED]["x"] += 25.0
gp = np.zeros(N * N, np.float32)
for oid in (IN_PLACE, MOVED):                            # placed back with its scrap: its rider counts back in the grid
    rg = np.array(riders_c[oid]["grid"]).reshape(-1, 2)
    np.add.at(gp, rg[:, 0], rg[:, 1])
    check(f"rider grid counts add up to the building's riders ({oid})", int(rg[:, 1].sum()) == riders_c[oid]["count"] == counts_[oid]
          == len(rider_pieces(oid)) > 0, riders_c[oid]["count"])
r = build("placedback", docp, gp.reshape(N, N))
st = r["stats"]; sc, gf, rp = st["scrap"], st["grid_fidelity"], st["removed_pieces"]
n_back, n_riders = sum(b.objects[oid]["pieces"] for oid in back_), sum(counts_[oid] for oid in back_)
check("placed back: passes its checks", r["ok"], r["fails"][:3])
check("placed back: only the riders the grid has no room for are beyond it", sc["beyond_grid"] == counts_[NO_GRID],
      (sc["beyond_grid"], counts_[NO_GRID]))
check("placed back: every rider is on its building, and no other scrap in the level", sc["riders_travelling"] == n_riders == sc["placed"], sc)
check("placed back: the three buildings and their riders are all that is left", st["pieces"]["in_build"] == n_back + n_riders
      and rp["buildings"] == sum(o["pieces"] for o in b.meta["objects"] if o["kind"] == "building") - n_back and rp["safes"] == 20,
      (st["pieces"], rp))
check("placed back: riders on a building are not counted against the grid match (no 0%)",
      gf["misplaced_share_5m"] < 0.05 and gf["riders_travelling_not_measured"] == sc["riders_travelling"], gf)
raw1 = (ROOT / "placedback-out" / ASSETS).read_bytes()
env1 = UnityPy.Environment(); env1.load_file(raw1, name=ASSETS)
bl1 = BakedLayers(type("G", (), {"raw": {ASSETS: raw1}})(), next(iter(env1.files.values())).objects[bw_id])
was_ = {int(k): p for k, p in zip(layers0[0].rec["key"], layers0[0].rec["pos"])}
now_ = {int(k): p for k, p in zip(bl1.layers[0].rec["key"], bl1.layers[0].rec["pos"])}
for oid, dx in ((IN_PLACE, 0.0), (MOVED, 25.0), (NO_GRID, 0.0)):
    ks = shipped_keys(rider_pieces(oid), 0)
    d_ = np.array([(now_[k] - was_[k])[[0, 2]] if k in now_ else [np.nan] * 2 for k in ks])
    check(f"placed back: in the file, the riders of {oid} are {f'{dx:.0f} m east with it' if dx else 'where they were'}",
          len(ks) == counts_[oid] and bool((np.abs(d_ - [dx, 0.0]) < 0.01).all()), (len(ks), d_.min(0), d_.max(0)))
del raw1, env1, bl1, was_, now_

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
