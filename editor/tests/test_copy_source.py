# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy of a level carries source.json (the record of an imported level) across unchanged, and still works without one.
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

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
