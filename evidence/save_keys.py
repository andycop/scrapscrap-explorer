"""Decode the destroyed-piece keys of SCRAPSCRAP save files and compare a finished game with the map's scrap total.

Backs: F-060, F-061, F-062, F-024.
Read only: the save files are opened for reading and nothing is written anywhere.

Run (from the repository root):
  .venv/bin/python -I evidence/save_keys.py <save file> [<save file> ...]
A save file is a scrap-save-N.json in the player's save folder (the game's own save folder; pass the files you want
checked). A full-game save and a short one make the checks below meaningful.

Prints, per file: the number of destroyed keys, the first raw value, the largest decoded key, whether the decoded keys
are distinct and sorted (F-060, F-062), and `towerNext` and `lostScrap` (F-024). When the file holds as many keys as
the shipped map has pieces, it also prints the map's piece total (F-006, from the editor's exported base data) for
the F-061 comparison, and the check of F-024: (towerNext cubes + lostScrap / 10) against total scrap / 10.
"""
import gzip
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor")]
import paths  # noqa: E402


def read_save(p):
    raw = Path(p).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return json.loads(raw)


def decode(keys):
    """Delta decoding as found: the first entry's low 32 bits start the running sum, the rest are increments."""
    acc = keys[0] & 0xFFFFFFFF
    out = [acc]
    for x in keys[1:]:
        acc += x
        out.append(acc)
    return out


def main(files):
    economy = None
    try:
        meta = json.loads((paths.base_dir() / "meta.json").read_text(encoding="utf-8"))
        economy = meta["economy"]
    except Exception as e:  # noqa: BLE001
        print("note: the editor's base data was not found, map totals are skipped:", type(e).__name__)
    for f in files:
        d = read_save(f)
        k = d["destroyedKeys"]
        out = decode(k) if k else []
        print(f"{Path(f).name}: destroyedKeys {len(k)}, first raw {k[0] if k else None}")
        if out:
            print(f"  decoded: max {max(out)}, distinct {len(set(out))}, sorted {out == sorted(out)}")
        print(f"  towerNext {d.get('towerNext')}, lostScrap {d.get('lostScrap')}, questComplete {d.get('questComplete')}")
        if economy:
            tp = economy["total_pieces"]
            print(f"  map pieces {tp}: key count equals piece count: {len(k) == tp}; largest key above piece count: {bool(out) and max(out) > tp}")
            if len(k) == tp:
                made = d["towerNext"] + d["lostScrap"] / 10
                want = economy["total_scrap"] / 10
                print(f"  F-024: towerNext + lostScrap/10 = {made:.1f} cubes; total scrap {economy['total_scrap']} / 10 = {want:.1f}; "
                      f"difference {abs(made - want) / want:.3%}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
