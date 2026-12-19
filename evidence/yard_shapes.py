"""The collision shape each scrap piece template carries, and what the baked world stores per layer and per piece.

Backs: F-199 (shape kinds per template and per piece), F-200 (material and sleep values), F-202 (the baked world's
layers, hash and `Site`), F-203 (`bakeHash` in a save equals `_sourceHash`), the asset part of F-198, and the save
keys quoted in F-208, in docs/game-facts.md.
Read only. Reads the pristine `sharedassets2.assets` (`paths.pristine_dir()`) with type information from the game's
data folder (`paths.game_data_dir()`). Save files given as arguments are opened for reading only. Nothing is written.

Run (from the repository root; about half a minute, the asset file is large):
  .venv/bin/python -I evidence/yard_shapes.py [scrap-save-N.json ...]

Prints:
  - the `BakedWorldAsset`: `_sourceSeed`, `_sourceHash`, `_format`, and per layer its `LayerId`, `Name`, `Owner`,
    `Source`, `NextKey`, `SpawnSourceHash`, piece and link counts, link kinds, and the stored link thresholds
  - per layer the values of `Site` with piece counts, how `Site != 0` compares with "the piece is an end of a link",
    where the safes fall, and the values of `Tint` and the number of distinct `VariationId`
  - over the `SpawnableDefinition` assets and their `BodyTemplate`: how many templates of each `primitive` kind
    (Box 0, Sphere 1, Capsule 2, Cylinder 3, Compound 4), counted three ways: all definitions, definitions the baked
    records use, and pieces; the same split by `collideAsAuthored`; `scalableInstances`, `randomizeBoxSize`,
    `shapeInset`, `enableSleep`; the parts of compound templates by kind and count; the range of `density`, `friction`,
    `restitution` and `sleepThreshold`
  - for each save file given: its `bakeHash` and whether it equals the asset's `_sourceHash`; and its `destroyedKeys`
    taken as a running sum of every value (the first one whole), each key split into its high and low 32 bits: per
    high part the number of keys, the range of the low part, and how many are a `Key` of the layer whose `LayerId`
    is the high part (measured against the pristine asset, so it means something only for a save of the shipped map)
"""
import collections
import gzip
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import UnityPy  # noqa: E402
import paths  # noqa: E402
import crane_place  # noqa: E402
from crane_rules import cls_of  # noqa: E402
from ss import Game, ASSETS  # noqa: E402
from baked_layers import BakedLayers  # noqa: E402

KIND = {0: "Box", 1: "Sphere", 2: "Capsule", 3: "Cylinder", 4: "Compound"}
OWNER = {0: "Hand", 1: "Generated", 2: "Authored"}
LINK = {0: "Weld", 1: "Touch"}


def main():
    GDIR, PD = paths.game_data_dir(), paths.pristine_dir()
    env = UnityPy.Environment()
    env.load_file((GDIR / "globalgamemanagers.assets").read_bytes(), name=str(GDIR / "globalgamemanagers.assets"))
    env.load_file((PD / ASSETS).read_bytes(), name=ASSETS)
    sf = next(f for n, f in env.files.items() if n.endswith(ASSETS))
    env.typetree_generator = crane_place._generator(str(paths.game_binary(GDIR)), str(GDIR / "il2cpp_data" / "Metadata" / "global-metadata.dat"), sf.unity_version)
    g = Game(str(GDIR), str(PD))
    ba = next(o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour" and cls_of(o) == "BakedWorldAsset")
    bl = BakedLayers(g, ba)
    defs, tmpl, yard_assets = {}, {}, collections.Counter()
    for pid, o in sf.objects.items():
        if o.type.name != "MonoBehaviour":
            continue
        c = cls_of(o) or ""
        if c == "SpawnableDefinition":
            defs[pid] = o.read_typetree()
        elif c == "BodyTemplate":
            tmpl[pid] = o.read_typetree()
        elif c.startswith("Yard") or c == "BakedHeapAsset":
            yard_assets[c] += 1

    print(f"BakedWorldAsset: _sourceSeed {bl.seed}, _sourceHash {bl.source_hash}, _format {bl.format}, {len(bl.layers)} layers")
    print(f"assets of a class named Yard... or BakedHeapAsset in {ASSETS}: {dict(yard_assets) or 'none'}")
    recs = []
    for i, L in enumerate(bl.layers):
        r, lk = np.array(L.rec), L.link_rows
        recs.append(r)
        print(f"\nlayer {i}: LayerId {L.layer_id}, Name {L.name!r}, Owner {int(L.owner)} ({OWNER.get(int(L.owner))}), Source {L.source!r}, "
              f"NextKey {L.next_key}, SpawnSourceHash {L.spawn_hash}, {L.count} pieces, {len(lk)} links")
        print(f"  links by Kind: {({LINK.get(k, k): v for k, v in collections.Counter(lk['kind'].tolist()).items()})}; "
              f"ForceThreshold values {np.unique(lk['force']).tolist()[:4]}, TorqueThreshold values {np.unique(lk['torque']).tolist()[:4]}")
        print(f"  Key: smallest {int(r['key'].min())}, largest {int(r['key'].max())}, distinct {len(np.unique(r['key']))}")
        site = r["z"] != 0
        print(f"  Site values (pieces): {dict(collections.Counter(r['z'].tolist()))}")
        linked = np.zeros(len(r), bool)
        ok = (lk["a"] >= 0) & (lk["a"] < len(r)) & (lk["b"] >= 0) & (lk["b"] < len(r))
        linked[lk["a"][ok]] = True
        linked[lk["b"][ok]] = True
        print(f"  pieces that are an end of a link (A and B as piece indexes): {int(linked.sum())}; Site != 0 and linked "
              f"{int((site & linked).sum())}; Site != 0 and not linked {int((site & ~linked).sum())} "
              f"({[defs[int(t)]['m_Name'] for t in r['tmpl'][site & ~linked]][:4]}); linked with Site 0: {int((~site & linked).sum())}")
        safe = np.array([defs[int(t)]["m_Name"].startswith("SD_DiskSafe") for t in r["tmpl"]])
        print(f"  safes (SD_DiskSafe...): {int(safe.sum())}, their Site values {dict(collections.Counter(r['z'][safe].tolist()))}")
        print(f"  Tint values (pieces): {dict(collections.Counter(r['n'].tolist()))}; distinct VariationId: {len(np.unique(r['hash']))}")
    rec = np.concatenate(recs)
    used = collections.Counter(rec["tmpl"].tolist())
    print(f"\nall layers: {len(rec)} pieces, Site != 0: {int((rec['z'] != 0).sum())}, Site 0: {int((rec['z'] == 0).sum())}")

    T = lambda d: tmpl.get(defs[d]["Template"]["m_PathID"])   # noqa: E731
    print(f"\n{len(defs)} SpawnableDefinition assets, {len(tmpl)} BodyTemplate assets; the baked records use {len(used)} definitions")
    for label, ids, weight in (("all definitions", list(defs), None), ("definitions the records use", list(used), None),
                               ("pieces", list(used), used)):
        kinds, authored = collections.Counter(), collections.Counter()
        for d in ids:
            t, n = T(d), (weight[d] if weight else 1)
            kinds[KIND[t["primitive"]] if t else "no template"] += n
            if t:
                authored[(KIND[t["primitive"]], "collideAsAuthored" if t["collideAsAuthored"] else "not")] += n
        print(f"  {label}: {dict(kinds)}")
        print(f"      by collideAsAuthored: {({' '.join(k): v for k, v in sorted(authored.items())})}")
    ts = {d: T(d) for d in used}
    for key in ("collideAsAuthored", "scalableInstances", "randomizeBoxSize", "randomizeSphereSize", "enableSleep"):
        on = [d for d in used if ts[d][key]]
        print(f"  {key}: {len(on)} of {len(used)} used definitions, {sum(used[d] for d in on)} pieces")
    scal = {d for d in used if ts[d]["scalableInstances"]}
    print(f"  pieces of scalableInstances templates with Site != 0: {int(sum((rec['z'][rec['tmpl'] == d] != 0).sum() for d in scal))}; "
          f"pieces with Site != 0 of other templates: {int(sum((rec['z'][rec['tmpl'] == d] != 0).sum() for d in used if d not in scal))}")
    comp = [d for d in used if ts[d]["primitive"] == 4]
    print(f"  compound templates: parts by kind {dict(collections.Counter(KIND[q['Primitive']] for d in comp for q in ts[d]['parts']))}; "
          f"templates by number of parts {dict(sorted(collections.Counter(len(ts[d]['parts']) for d in comp).items()))}")
    print(f"  non-compound templates with parts: {sum(1 for d in used if ts[d]['primitive'] != 4 and ts[d]['parts'])}; "
          f"with a shapeLocalOffset: {sum(1 for d in used if any(abs(ts[d]['shapeLocalOffset'][a]) > 1e-6 for a in 'xyz'))}; "
          f"with a shapeLocalEuler: {sum(1 for d in used if any(abs(ts[d]['shapeLocalEuler'][a]) > 1e-6 for a in 'xyz'))}")
    for key in ("density", "friction", "restitution", "sleepThreshold", "shapeInset"):
        v = np.array([ts[d][key] for d in used], float)
        common = ", ".join(f"{a:g} ({n})" for a, n in collections.Counter(np.round(v, 4).tolist()).most_common(4))
        print(f"  {key}: {v.min():g} to {v.max():g} over the used templates; most common {common}")
    print(f"  ContinuousCollision on: {sum(1 for d in used if defs[d]['ContinuousCollision'])} of {len(used)} used definitions")
    inset = collections.Counter((round(float(ts[d]["shapeInset"]), 4), "scalableInstances" if d in scal else "not") for d in used)
    print(f"  shapeInset by scalableInstances (templates): {({f'{v:g} {k}': n for (v, k), n in sorted(inset.items())})}")
    g.close()

    for p in sys.argv[1:]:
        raw = Path(p).read_bytes()
        d = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        h = d.get("bakeHash")
        print(f"save {Path(p).name}: bakeHash {h}: {'equals' if h == bl.source_hash else 'differs from'} _sourceHash {bl.source_hash}")
        keys = np.cumsum(np.array(d.get("destroyedKeys") or [], np.int64))
        parts = []
        for hi in np.unique(keys >> 32).tolist():
            low = keys[keys >> 32 == hi] & 0xFFFFFFFF
            layer = next((L for L in bl.layers if L.layer_id == hi), None)
            known = int(np.isin(low, np.array(layer.rec)["key"]).sum()) if layer else 0
            parts.append(f"high part {hi}: {len(low)} keys, low part {int(low.min())} to {int(low.max())}, "
                         f"{known} of them a Key of the layer with LayerId {hi}" + ("" if layer else " (no such layer)"))
        print(f"  destroyedKeys as a running sum of all {len(keys)} values, split at 32 bits: {'; '.join(parts) or 'none'}")


if __name__ == "__main__":
    main()
