# SPDX-License-Identifier: GPL-3.0-or-later
"""Indexed builds (tools/gamefile_index.py) give the same files as builds that hold sharedassets2 in memory.

On the pristine backup: the index is made the first time, read the next time, and made again when it no longer
describes the file; its named objects and terrain ranges are the ones found the slow way. The baked world rewritten
in place and grown (removing and adding pieces, as tools/unplace.py does for a build) gives the same file bytes from
the copy-on-write mapping, streamed, as from a bytearray; the streamed comparison passes both, and the typetree read
of the one changed object, streamed, agrees. Then the compass test example is built both ways (no physics, no
settle, no preview) and both game files must be byte-identical; and once more with the streamed comparison forced
to fail, which must give the build made without the index, with a warning.

Reads the base data, the pristine backup and the game's code (read only). Run: python -I editor/tests/test_indexed_build.py
"""
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_indexed_build", base=True, pristine=True, examples=("compass-test.scrapworld",))

import numpy as np  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
for p_ in (str(EDITOR), str(REPO / "tools")):
    sys.path.insert(0, p_)
import paths  # noqa: E402
os.environ.pop("SCRAPEDIT_INDEXED_BUILD", None)
from ss import Game, ASSETS, SCENE  # noqa: E402
import gamefile_index as GI  # noqa: E402
import foundations as FN  # noqa: E402
import unplace as U  # noqa: E402

ROOT = needs.temp_root("scrapedit-indexed-test-")
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 24), b""):
            h.update(c)
    return h.hexdigest()


data, src = paths.game_data_dir(), paths.pristine_dir()
ixdir = ROOT / "index"

print("the index: made once, then read, made again when it does not fit")
g = Game(str(data), str(src), indexed=True, index_dir=ixdir)
f_ix = GI.index_file(ixdir, GI.sums_entry(src))
check("made the first time, and saved under the file's fingerprint", g.index_how == "made" and f_ix.is_file(), g.index_how)
mm, sf = g.raw[ASSETS], g.files[ASSETS]
for n in GI.NAMES:
    o = GI.scan_named(mm, sf, n)
    check(f"{n}: the object found the slow way", o is not None and g.index["named"][n] == [o.path_id, o.byte_start, o.byte_size])
core = g.core()
blob = bytes(mm[core.obj.byte_start:core.obj.byte_start + core.obj.byte_size])
key = np.int32(core.res * core.res).tobytes() + core.raw_heights.astype("<i2").tobytes()[:64]
check("terrain heights where a search of the object finds them",
      g.index["terrain"]["heights"][0] == core.obj.byte_start + blob.find(key) + 4)
g2 = Game(str(data), str(src), indexed=True, index_dir=ixdir)
check("read the second time", g2.index_how == "read" and g2.index == g.index, g2.index_how)
g2.close()
bad = dict(g.index, metadata_sha256="0" * 64)
f_ix.write_text(json.dumps(bad), encoding="utf-8")
g2 = Game(str(data), str(src), indexed=True, index_dir=ixdir)
check("an index that does not describe the file is made again", g2.index_how == "made" and
      json.loads(f_ix.read_text(encoding="utf-8")) == g.index, g2.index_how)
g2.close()

print("the baked world rewritten: streamed from the mapping, the same bytes as from a bytearray")
H0 = core.world_heights().astype(np.float64)
bd = FN.building_bodies(g, H0, float(core.origin[0]), float(core.origin[2]), float(core.scale[0]))
obj, bl = bd["bw_obj"], bd["bl"]
check("the build finds the baked world through the index", obj.path_id == g.index["named"]["BakedWorld_ScrapCanyon_250k_Safes"][0])
counts = [L.count for L in bl.layers]
n = sum(counts)
rng = np.random.default_rng(11)
L0 = bl.layers[0]
add = L0.rec[np.flatnonzero(rng.random(counts[0]) < 0.004)[:1000]].copy()
add["key"] = np.arange(len(add)) + L0.next_key
add["pos"][:, 1] += 50
cases = {"in place": (rng.choice(n, 20000, replace=False), None), "grown": (rng.choice(n, 500, replace=False), add)}
for name, (pick, add_) in cases.items():
    drop = np.zeros(n, bool); drop[pick] = True
    dl = U.layer_drop(bl, drop)
    ref = bytearray((src / ASSETS).read_bytes())
    ref, size_r, _, how_r = U.apply_removal(ref, sf, obj, dl, add_)
    want = hashlib.sha256(ref).hexdigest()
    del ref
    m2 = GI.open_copy(src / ASSETS)
    out, size_i, _, how_i = U.apply_removal(m2, sf, obj, dl, add_, defer=True)
    f_out = ROOT / f"{name.replace(' ', '-')}.assets"
    GI.write_file(f_out, out, keep=[(0, g.index["data_offset"]), (obj.byte_start, obj.byte_start + obj.byte_size)])
    check(f"{name}: stored the same way, the same size", (how_i, size_i) == (how_r, size_r) == (name, size_r), (how_i, how_r))
    check(f"{name}: the same file bytes", sha(f_out) == want)
    delta = out.delta if how_i == "grown" else 0
    slot = out.slot_end if how_i == "grown" else obj.byte_start + obj.byte_size
    probs = GI.verify(g.index, src / ASSETS, f_out, sf, (obj.path_id, size_i, delta), slot)
    check(f"{name}: the streamed comparison passes", probs == [], probs)
    tt = U.typetree_pieces(f_out, data, obj.path_id, stream=True)
    bl2 = U.check_layers(bytearray(open(f_out, "rb").read()[obj.byte_start:obj.byte_start + size_i]), 0, size_i)
    check(f"{name}: the changed object read back on its own with the game's layouts",
          tt == ([L.count for L in bl2.layers], [len(L.link_rows) for L in bl2.layers], size_i), tt)
    del out, m2
    f_out.unlink()
del bd, bl, L0, mm, sf, core
g.close()

print("the compass test example, built both ways")
import worldfile  # noqa: E402
import compose as C  # noqa: E402
import build_level as BL  # noqa: E402
w = needs.on_current_game(worldfile.read_world((REPO / "levels" / "examples" / "compass-test.scrapworld").read_bytes(), C.load_base()))
lv = ROOT / "levels" / "compass"
worldfile.write_level(lv, w, "compass", "2026-12-16")
res = {}
for mode in (False, True):
    out_dir = ROOT / f"build-{int(mode)}"
    r = BL.build(lv, out_dir, data_dir=data, pristine_dir=src, log=lambda *a: None, images=False, physics=False,
                 settle=False, indexed=mode)
    res[mode] = (r["ok"], r["fails"], {f: sha(out_dir / f) for f in (SCENE, ASSETS)}, r["stats"].get("indexed"),
                 (r["stats"].get("removed_pieces") or {}).get("stored"))
check("built with the switch off", res[False][0], res[False][1])
check("built with the switch on, its streamed comparison passed", res[True][0] and (res[True][3] or {}).get("compare") == "ok",
      (res[True][1], res[True][3]))
check("both game files byte-identical", res[False][2] == res[True][2], res)
print(f"  baked world stored: {res[True][4]}; {SCENE} {res[True][2][SCENE][:16]}, {ASSETS} {res[True][2][ASSETS][:16]}")

print("a forced comparison failure: the build is made again without the index")
real_verify = GI.verify
GI.verify = lambda *a, **k: ["forced: byte 1 of the original changed or moved"]
out_dir = ROOT / "build-fallback"
r = BL.build(lv, out_dir, data_dir=data, pristine_dir=src, log=lambda *a: None, images=False, physics=False, settle=False)
GI.verify = real_verify
ix_ = r["stats"].get("indexed") or {}
check("the build passes, made without the index", r["ok"] and ix_.get("on") is False and "forced" in str(ix_.get("fallback")),
      (r["fails"], ix_))
check("its warning says why", any(w.startswith("This build did not use the game file index") and "forced" in w for w in r["warnings"]),
      r["warnings"])
check("its game files are the ones built without the index", {f: sha(out_dir / f) for f in (SCENE, ASSETS)} == res[False][2])
check("no work folder left", not (ROOT / "build-fallback.partial").exists())

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
