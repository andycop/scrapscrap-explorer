# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy of a level carries source.json (the record of an imported level) across unchanged, and still works without one.
Save as, as the page does it (the copy, then its own saves under the new name), keeps it too; over a level that exists
the copy is left with the copied level's file or none, never the replaced level's.
Everything goes to a temporary levels folder (config override). Never touches the game or the backup.

Run: python -I editor/tests/test_copy_source.py
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
ROOT = needs.temp_root("scrapedit-copy-source-test-")
LEVELS = ROOT / "levels"
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"), levels_dir=str(LEVELS),
                               build_dirs_extra=[], install_log=str(ROOT / "install_log.json"), base_cache_dir=str(ROOT / "base"),
                               tools_dir=str(ROOT / "tools"))), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)

client = localclient.client(server.app)
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


SRC = b'{"site_url": "https://site.example", "slug": "six-cranes", "number": 2, "content_hash": "ab", "local_fingerprint": "cd"}'
for n, with_source in (("imp", True), ("mine", False)):
    d = LEVELS / n
    d.mkdir(parents=True)
    (d / "level.json").write_text("{}")
    (d / "sculpt.f32").write_bytes(b"\0\0\0\0")
    if with_source:
        (d / "source.json").write_bytes(SRC)

r = client.post("/api/levels/imp/copy", json={"to": "imp2"})
check("copy of an imported level succeeds", r.status_code == 200, r.get_data(as_text=True))
check("source.json copied byte for byte", (LEVELS / "imp2" / "source.json").exists() and (LEVELS / "imp2" / "source.json").read_bytes() == SRC)
check("level files copied too", (LEVELS / "imp2" / "level.json").exists() and (LEVELS / "imp2" / "sculpt.f32").exists())
check("original keeps its source.json", (LEVELS / "imp" / "source.json").read_bytes() == SRC)
r = client.post("/api/levels/mine/copy", json={"to": "mine2"})
check("copy of a level without source.json succeeds", r.status_code == 200)
check("  and gets none", not (LEVELS / "mine2" / "source.json").exists())

# ---------------------------------------------------------------- Save as (the page: the copy, then its own saves)
# The page's Save as sends POST .../copy and then saves the open level under the new name with the PUT routes
# (editor/static/js/main.js save). The PUT routes alone, as the page sent them before, leave the copy without the file.
import numpy as np  # noqa: E402
import compose  # noqa: E402

GRID = np.zeros((compose.N, compose.N), "<f4").tobytes()
DOC = {"format": 1, "name": "imp", "created": "2026-01-01T00:00:00", "settings": {}}


def page_saves(name):
    out = [client.put(f"/api/levels/{name}/grid/{g}", data=GRID, content_type="application/octet-stream").status_code
           for g in ("sculpt", "pour", "physics")]
    return out + [client.put(f"/api/levels/{name}", json=dict(DOC, name=name)).status_code]


check("the page's saves alone under a new name (Save as before this fix): a level, but without source.json",
      page_saves("puts-only") == [200] * 4 and (LEVELS / "puts-only" / "level.json").exists()
      and not (LEVELS / "puts-only" / "source.json").exists())
r = client.post("/api/levels/imp/copy", json={"to": "saved-as"})
check("Save as: the copy, then the page's saves: the new level has the open level's content and its source.json, byte for byte",
      r.status_code == 200 and page_saves("saved-as") == [200] * 4
      and json.loads((LEVELS / "saved-as" / "level.json").read_text())["name"] == "saved-as"
      and (LEVELS / "saved-as" / "source.json").read_bytes() == SRC and (LEVELS / "imp" / "source.json").read_bytes() == SRC)
# over a level that exists
OTHER = b'{"site_url": "https://site.example", "slug": "another-level", "number": 7, "content_hash": "ef", "local_fingerprint": "01"}'
for n in ("old-linked", "old-linked-2"):
    (LEVELS / n).mkdir()
    (LEVELS / n / "level.json").write_text('{"format": 1}')
    (LEVELS / n / "source.json").write_bytes(OTHER)
    (LEVELS / n / "prompts.json").write_text('{"rest_offer": "declined"}')
r = client.post("/api/levels/imp/copy", json={"to": "old-linked"})
check("a copy over a level that exists is refused unless it says overwrite, and changes nothing",
      r.status_code == 409 and (LEVELS / "old-linked" / "source.json").read_bytes() == OTHER, r.get_data(as_text=True))
r = client.post("/api/levels/imp/copy", json={"to": "old-linked", "overwrite": True})
check("Save as over a level that exists (Replace): the copy has the copied level's source.json, not the replaced level's",
      r.status_code == 200 and (LEVELS / "old-linked" / "source.json").read_bytes() == SRC
      and not (LEVELS / "old-linked" / "prompts.json").exists(), r.get_data(as_text=True))
r = client.post("/api/levels/mine/copy", json={"to": "old-linked-2", "overwrite": True})
check("  and a level without one, saved over a level that has one: the copy has none",
      r.status_code == 200 and not (LEVELS / "old-linked-2" / "source.json").exists()
      and not (LEVELS / "old-linked-2" / "prompts.json").exists(), r.get_data(as_text=True))
r = client.post("/api/levels/imp/copy", json={"to": "imp", "overwrite": True})
check("a copy onto itself changes nothing", r.status_code == 200 and (LEVELS / "imp" / "source.json").read_bytes() == SRC
      and (LEVELS / "imp" / "level.json").read_text() == "{}")
r = client.post("/api/levels/no-such-level/copy", json={"to": "from-nothing"})
check("a copy of a level that does not exist is refused and makes no folder", r.status_code == 404 and not (LEVELS / "from-nothing").exists(), r.status_code)

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
