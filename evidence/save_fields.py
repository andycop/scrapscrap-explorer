"""Report what a SCRAPSCRAP save file (and its progression log) records about a run.

Backs: F-169 to F-176 (the save fields facts in docs/game-facts.md).
Read only: files are opened for reading and nothing is written anywhere. Values are summarised as shapes and counts,
never dumped.

Run (from the repository root):
  .venv/bin/python -I evidence/save_fields.py <file> [<file> ...]
A file is a scrap-save-N.json (gzip JSON) or a scrap-progression-N.json (plain JSON) from the game's save folder.
Pass several files to also get the comparisons across them (bakeHash, and whether a save and a progression log agree
on play seconds).

Prints, per file: the kind of container (gzip or plain), the top-level field names with their types and sizes, and one
level down (the keys of dicts, the keys of the first element of lists of dicts). Then the report on: the format
version, play time fields, the new-game (all-upgrades) marker, creation or start time fields, level identity fields,
any field whose name suggests an ending, and any checksum or signature field.
"""
import gzip
import json
import re
import sys
from pathlib import Path


def read(p):
    raw = Path(p).read_bytes()
    gz = raw[:2] == b"\x1f\x8b"
    if gz:
        raw = gzip.decompress(raw)
    return json.loads(raw), gz


def shape(v):
    if isinstance(v, list):
        return f"list[{len(v)}]"
    if isinstance(v, dict):
        return f"dict[{len(v)}]"
    return type(v).__name__


def describe(d):
    for k, v in d.items():
        print(f"  {k}: {shape(v)}")
        if isinstance(v, dict):
            print("      keys:", ", ".join(f"{a}:{shape(b)}" for a, b in v.items()))
        elif isinstance(v, list) and v and isinstance(v[0], dict):
            print("      element keys:", ", ".join(f"{a}:{shape(b)}" for a, b in v[0].items()))


def report(name, d, gz):
    is_prog = "events" in d
    print(f"\n== {name}: {'progression log' if is_prog else 'save'}, container {'gzip' if gz else 'plain JSON'}")
    describe(d)
    print("  -- report")
    print("  format version:", d.get("version"))
    for k, v in d.items():
        if re.search(r"second|time|clock|elapsed|utc", k, re.I) and not isinstance(v, (list, dict)):
            print(f"  time-like field {k}: {type(v).__name__} = {v if not isinstance(v, float) else round(v, 2)}")
    if "upkeep" in d:
        u = d["upkeep"]
        print("  upkeep block: non-zero values:", sorted(k for k, v in u.items() if v not in (0, 0.0, False)) or "none")
    if "newGamePlus" in d:
        print("  new-game / all-upgrades marker newGamePlus:", d["newGamePlus"],
              "| signalDownloads", d.get("signalDownloads"), "| pcLevel", d.get("pcLevel"))
    started = {k: v for k, v in d.items() if re.search(r"start|creat|saved|date", k, re.I) and isinstance(v, str)}
    print("  start or creation time fields (strings):", sorted(started) or "none",
          "(shape only: " + ", ".join(f"{k} {len(v)} chars" for k, v in started.items()) + ")" if started else "")
    if "bakeHash" in d:
        print("  level identity field bakeHash:", d["bakeHash"], "| destroyedKeys:", len(d.get("destroyedKeys", [])))
    ident = [k for k in d if re.search(r"hash|seed|level|map|name|piece", k, re.I)]
    print("  identity-like top-level fields:", ident or "none")
    ending = [k for k in d if re.search(r"end|finish|credit|victory|complete|forced", k, re.I)]
    print("  ending-like top-level fields:", {k: d[k] for k in ending if not isinstance(d[k], (list, dict))} or "none")
    if "upkeep" in d and "ended" in d["upkeep"]:
        print("  upkeep.ended:", d["upkeep"]["ended"])
    cks = [k for k in d if re.search(r"crc|checksum|signature|hmac|digest|sha\d*|md5|\bsig\b", k, re.I)]
    print("  checksum or signature fields:", cks or "none", "| gzip trailer (CRC32 of the data only): ", gz)
    if is_prog:
        ev = d["events"]
        kinds = {}
        for e in ev:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        print("  events:", len(ev), "kinds:", kinds)
        print("  event keys:", sorted(ev[0]) if ev else "none")
        print("  events sorted by t:", all(a["t"] <= b["t"] for a, b in zip(ev, ev[1:])),
              "| last t:", round(ev[-1]["t"], 1) if ev else None, "| header playSeconds:", round(d["playSeconds"], 1))
        wall = [k for k in (ev[0] if ev else {}) if re.search(r"utc|date|wall|stamp", k, re.I)]
        print("  per-event wall-clock fields:", wall or "none")
        cl = [e for e in ev if e["kind"] == "cleanup"]
        if cl:
            print("  cleanup events:", len(cl), "| amount range", cl[0]["amount"], "to", cl[-1]["amount"],
                  "| held range", cl[0]["held"], "to", cl[-1]["held"])
            full = [e for e in cl if e["amount"] >= 1000]
            print("  first cleanup event at 1000 per mille:", round(full[0]["t"], 1) if full else "none")
            h = next((e for e in cl if e["held"] >= 80), None)
            print("  first cleanup event with held >= 80:", (round(h["t"], 1), h["held"]) if h else "none")
    else:
        print("  cleanup:", round(d.get("cleanup", 0), 4), "| cleanupForced:", d.get("cleanupForced"),
              "| towerNext:", d.get("towerNext"), "| questComplete:", d.get("questComplete"))
        print("  counters entries:", len(d.get("counters", [])))


def main(files):
    loaded = []
    for f in files:
        d, gz = read(f)
        label = Path(f).name
        report(label, d, gz)
        loaded.append((label, d))
    saves = [(n, d) for n, d in loaded if "bakeHash" in d]
    if len(saves) > 1:
        vals = {d["bakeHash"] for _, d in saves}
        print(f"\n== bakeHash across {len(saves)} saves: {len(vals)} distinct value(s)")
        for n, d in saves:
            print(f"  {n}: destroyedKeys {len(d['destroyedKeys'])}, newGamePlus {d.get('newGamePlus')}")
    progs = {re.sub(r"\D", "", n): d for n, d in loaded if "events" in d}
    for n, d in saves:
        num = re.sub(r"\D", "", n.replace(".json", ""))
        if num in progs:
            print(f"  {n} and its progression log: playSeconds equal = {d['playSeconds'] == progs[num]['playSeconds']}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
