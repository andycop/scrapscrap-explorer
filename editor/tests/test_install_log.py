# SPDX-License-Identifier: GPL-3.0-or-later
"""The install log entry: UTC time, the build's source fingerprint, and the identifying fields of source.json; old
entries without them still load. Uses a stand-in game folder in a temporary directory (never the real game).

Run: python -I editor/tests/test_install_log.py
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

ROOT = needs.temp_root("scrapedit-install-log-test-")
GAME, BACKUP, LEVELS = ROOT / "game", ROOT / "backup", ROOT / "levels"
FILES = ("level2", "sharedassets2.assets")


def write_set(folder, seed):
    folder.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        (folder / f).write_bytes(hashlib.sha256(f"{seed}{f}".encode()).digest() * 4096)
    return {f: hashlib.sha256((folder / f).read_bytes()).hexdigest() for f in FILES}


ORIG = write_set(GAME, "orig")
write_set(LEVELS / "imp" / "build", "imp")
write_set(LEVELS / "plain" / "build", "plain")
write_set(LEVELS / "old" / "build", "old")
FP = "f" * 64
SOURCE = dict(site_url="https://site.example", slug="six-cranes", number=2, content_hash="c" * 64, file_sha256="d" * 64,
              imported_at="2026-12-13T14:00:00Z", local_fingerprint=FP, note="not an identifying field")
for n, src in (("imp", True), ("plain", False)):
    (LEVELS / n / "build_input").mkdir()
    (LEVELS / n / "build_input" / "built_from.json").write_text(json.dumps(dict(source=FP, built=True)))
    (LEVELS / n / "level.json").write_text("{}")
    if src:
        (LEVELS / n / "source.json").write_text(json.dumps(SOURCE))
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(GAME), pristine_dir=str(BACKUP), levels_dir=str(LEVELS), build_dirs_extra=[],
                               game_process_names=["no-such-game-x"], original_sha256=ORIG, install_log=str(ROOT / "install_log.json"),
                               base_cache_dir=str(ROOT / "base"), tools_dir=str(ROOT / "tools"))))
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import installer  # noqa: E402
needs.ignore_real_game()

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


LOG = ROOT / "install_log.json"
# an old entry without the new fields, written before the install
LOG.write_text(json.dumps([dict(kind="build", label="level old", sha256=ORIG, time="2026-01-01T10:00:00", level="old")]))

installer.install(LEVELS / "imp" / "build", "level imp", meta=dict(level="imp"))
installer.install(LEVELS / "plain" / "build", "level plain", meta=dict(level="plain"))
installer.install(LEVELS / "old" / "build", "level old")          # no build record at all
log = json.loads(LOG.read_text())
check("old entry kept as it was", log[0] == dict(kind="build", label="level old", sha256=ORIG, time="2026-01-01T10:00:00", level="old"))
imp, plain, old = log[1], log[2], log[3]
check("UTC time is ISO 8601 with Z", re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", imp.get("time_utc", "")), imp.get("time_utc"))
check("local time field kept", "time" in imp and "T" in imp["time"])
check("source fingerprint recorded", imp.get("source") == FP and plain.get("source") == FP)
check("shared fields recorded for an imported level",
      imp.get("shared") == {k: v for k, v in SOURCE.items() if k != "note"}, str(imp.get("shared")))
check("no shared fields without a source.json", "shared" not in plain)
check("a build with no record still logs, without the fingerprint", "source" not in old and "time_utc" in old and "shared" not in old)
check("no new absolute path in the new fields", not any(str(ROOT) in json.dumps(e.get(k, "")) for e in (imp, plain, old) for k in ("time_utc", "source", "shared")))
installer.restore()
rest = json.loads(LOG.read_text())[-1]
check("restore entry has UTC time", rest["kind"] == "original" and "time_utc" in rest)
# readers cope with the old entry: the files now match nothing, so the old entry (hash ORIG) is not offered as a build; status works
check("installed() works with old entries in the log", installer.installed()["kind"] == "original", installer.installed()["label"])
installer.install(LEVELS / "plain" / "build", "level plain")
LOG.write_text(json.dumps([dict(kind="build", label="level gone", sha256={f: installer.file_hash(GAME / f) for f in FILES}, time="2026-01-01T10:00:00", level="gone")]))
(LEVELS / "plain" / "build" / "level2").write_bytes(b"changed")
check("installed() reads an old entry for a replaced build", installer.installed().get("stale") is True, str(installer.installed()))

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
