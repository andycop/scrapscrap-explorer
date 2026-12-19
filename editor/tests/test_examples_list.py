# SPDX-License-Identifier: GPL-3.0-or-later
"""The Examples list of the Open and welcome windows: GET /api/examples lists the example levels in levels/examples
with their name and description, and POST /api/examples/import imports one by file name through the same code as an
uploaded world file (POST /api/world/import).

Reads the base data and levels/examples (read only). Everything it writes goes to a temporary levels folder, chosen
with a config override (SCRAPEDIT_CONFIG). Never touches the game or the backup.

Run: python -I editor/tests/test_examples_list.py
"""
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402

SHIPPED = ("blank-map.scrapworld", "four-piles.scrapworld", "seven-cranes.scrapworld", "compass-test.scrapworld",
           "scrap-scrap-welcome.scrapworld")
require("test_examples_list", base=True, examples=SHIPPED)

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-examples-list-test-")
LEVELS = ROOT / "levels"
LEVELS.mkdir()
REAL = needs.config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": str(ROOT / "no-game"),               # never used here
    "pristine_dir": absol(real.get("pristine_dir", "../backup")),   # read: SHA256SUMS only
    "levels_dir": str(LEVELS),
    "base_cache_dir": absol(real.get("base_cache_dir", "data/base-{build}")),
    "tools_dir": absol(real.get("tools_dir", "../tools")),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),
    "build_dirs_extra": [], "install_log": str(ROOT / "install_log.json"),
}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
needs.ignore_real_game()

client = localclient.client(server.app)
EXAMPLES = REPO / "levels" / "examples"
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def listing():
    r = client.get("/api/examples")
    return r.status_code, r.get_json()


def import_example(body):
    r = client.post("/api/examples/import", json=body)
    return r.status_code, r.get_json()


def upload(data, name=""):
    r = client.post(f"/api/world/import?name={name}", data=data, content_type="application/octet-stream")
    return r.status_code, r.get_json()


def level_files(name):
    d = LEVELS / name
    doc = json.loads((d / "level.json").read_text(encoding="utf-8"))
    for k in ("name", "created", "modified"):           # the file holds no times: an import dates the level itself
        doc.pop(k, None)
    return doc, (d / "sculpt.f32").read_bytes(), (d / "pour.f32").read_bytes()


# ---------------------------------------------------------------- the list
print("list")
check("examples are read from levels/examples", server.examples_dir().resolve() == EXAMPLES.resolve(), server.examples_dir())
code, items = listing()
check("GET /api/examples answers 200", code == 200, code)
files = [e.get("file") for e in items or []]
check("the five shipped examples, blank map first, then four piles, seven cranes, the compass test and the welcome level", files == list(SHIPPED), files)
by_file = {e["file"]: e for e in items or []}
check("each has exactly file, name, description, already",
      all(sorted(e) == ["already", "description", "file", "name"] for e in items or []), items)
check("names come from the world files: blank-map, four-piles, seven-cranes, compass-test, scrap-scrap-welcome",
      [by_file[f]["name"] for f in SHIPPED] == ["blank-map", "four-piles", "seven-cranes", "compass-test", "scrap-scrap-welcome"],
      [e.get("name") for e in items or []])
check("each listed name is its file name without .scrapworld (the name its level gets)",
      all(e["name"] + ".scrapworld" == e["file"] for e in items or []), items)
check("blank map description is its notes", by_file["blank-map.scrapworld"]["description"].startswith("A blank map: flat ground"),
      by_file["blank-map.scrapworld"]["description"])
check("four piles description is its notes", by_file["four-piles.scrapworld"]["description"].startswith("Four piles of 50 scrap pieces"),
      by_file["four-piles.scrapworld"]["description"])
check("seven cranes description is its notes", by_file["seven-cranes.scrapworld"]["description"].startswith("Seven cranes pass the scrap from crane to crane"),
      by_file["seven-cranes.scrapworld"]["description"])
check("compass test description is its notes", by_file["compass-test.scrapworld"]["description"].startswith("A test yard on a blank map"),
      by_file["compass-test.scrapworld"]["description"])
check("the welcome level's description is its notes", by_file["scrap-scrap-welcome.scrapworld"]["description"].startswith("The welcome level: SCRAP SCRAP"),
      by_file["scrap-scrap-welcome.scrapworld"]["description"])
check("the welcome level of the first-start page is a shipped example with a creation time (so its imported level is found again)",
      server.WELCOME_EXAMPLE == "scrap-scrap-welcome.scrapworld" and server.WELCOME_EXAMPLE in SHIPPED
      and "scrap-scrap-welcome" in server.EXAMPLE_CREATED, server.WELCOME_EXAMPLE)
check("nothing imported yet: already is null for all", all(e["already"] is None for e in items or []), items)

# an unreadable file in the folder is skipped, never an error for the whole list
ALT = ROOT / "examples-alt"
ALT.mkdir()
for f in SHIPPED:
    shutil.copyfile(EXAMPLES / f, ALT / f)
(ALT / "broken.scrapworld").write_bytes(b"this is not a world file")
(ALT / "empty.scrapworld").write_bytes(b"")
data = (EXAMPLES / "four-piles.scrapworld").read_bytes()
(ALT / "cut-short.scrapworld").write_bytes(data[: len(data) // 2])
(ALT / "a-folder.scrapworld").mkdir()
(ALT / "notes.txt").write_text("not a world file", encoding="utf-8")
real_dir = server.examples_dir
server.examples_dir = lambda: ALT
code, items2 = listing()
check("unreadable files: the list still answers 200", code == 200, code)
check("unreadable files are left out, the readable ones stay", [e["file"] for e in items2 or []] == list(SHIPPED), items2)
code, j = import_example({"file": "broken.scrapworld"})
check("an unreadable file cannot be imported (400)", code == 400 and j and not j.get("ok"), (code, j))
server.examples_dir = lambda: ROOT / "no-such-folder"
code, items3 = listing()
check("no examples folder: an empty list", code == 200 and items3 == [], (code, items3))
server.examples_dir = real_dir

# ---------------------------------------------------------------- import by name
print("import")
code, j = import_example({"file": "four-piles.scrapworld"})
check("import four-piles answers 200", code == 200, (code, j))
check("same response shape as the upload import (ok, name, warnings)", j and sorted(j) == ["name", "ok", "warnings"], j)
check("imported as four-piles", j and j.get("name") == "four-piles", j)
code_u, ju = upload(data, "fp-upload")
check("upload import of the same file answers 200", code_u == 200, (code_u, ju))
check("both answers have the same keys and warnings", ju and j and sorted(ju) == sorted(j) and ju["warnings"] == j["warnings"], (j, ju))
a, b = level_files("four-piles"), level_files("fp-upload")
check("level.json equals the upload import's (apart from the name and times)", a[0] == b[0])
created = json.loads((LEVELS / "four-piles" / "level.json").read_text(encoding="utf-8")).get("created")
check("the example's level gets the example's creation time (the file holds none)",
      created == server.EXAMPLE_CREATED["four-piles"], created)
check("every shipped example has a creation time to be known by", all(e["name"] in server.EXAMPLE_CREATED for e in listing()[1]))
check("sculpt grid equals the upload import's", a[1] == b[1])
check("scrap grid equals the upload import's", a[2] == b[2])

code, items = listing()
fp = next((e for e in items if e["file"] == "four-piles.scrapworld"), {})
check("after the import, four piles lists its level", fp.get("already") == "four-piles", fp)
check("the others still have no level", all(e["already"] is None for e in items if e["file"] != "four-piles.scrapworld"), items)

# importing twice behaves as the upload import: a free name, an existing level is never replaced
before = (LEVELS / "four-piles" / "level.json").read_bytes()
code, j2 = import_example({"file": "four-piles.scrapworld"})
check("a second import gets the next free name (four-piles-2)", code == 200 and j2.get("name") == "four-piles-2", (code, j2))
check("the first level is not replaced", (LEVELS / "four-piles" / "level.json").read_bytes() == before)
code, j3 = upload(data, "four-piles")
check("the upload import of the same name gets four-piles-3", code == 200 and j3.get("name") == "four-piles-3", (code, j3))
code, items = listing()
fp = next((e for e in items if e["file"] == "four-piles.scrapworld"), {})
check("with copies, already still names the plain level", fp.get("already") == "four-piles", fp)
shutil.rmtree(LEVELS / "four-piles")
code, items = listing()
fp = next((e for e in items if e["file"] == "four-piles.scrapworld"), {})
check("without the plain level, already names one of the copies", fp.get("already") in ("four-piles-2", "four-piles-3"), fp)

# a level of the same name made some other way is not taken for the example
code = client.post("/api/levels", json={"name": "seven-cranes", "blank": True}).status_code
check("a new level named seven-cranes can be made", code == 200, code)
code, items = listing()
dm = next((e for e in items if e["file"] == "seven-cranes.scrapworld"), {})
check("a level named seven-cranes not made from the example is not listed as it", dm.get("already") is None, dm)
shutil.rmtree(LEVELS / "seven-cranes")

# a level imported from the 1.2.0 example kept the time the example's file held: it is still known
code, j = upload((EXAMPLES / "seven-cranes.scrapworld").read_bytes(), "seven-cranes")
lj = LEVELS / "seven-cranes" / "level.json"
lj.write_text(json.dumps(dict(json.loads(lj.read_text(encoding="utf-8")), created=server.EXAMPLE_CREATED["seven-cranes"])),
              encoding="utf-8")
code, items = listing()
dm = next((e for e in items if e["file"] == "seven-cranes.scrapworld"), {})
check("a level holding the 1.2.0 example's creation time is listed as the example", dm.get("already") == "seven-cranes", dm)
shutil.rmtree(LEVELS / "seven-cranes")

# a level opened from the six-cranes example of 1.1.0 keeps its name and the same creation time as seven-cranes; it is
# not taken for the new example, which is listed as not opened yet
code, j = upload((EXAMPLES / "seven-cranes.scrapworld").read_bytes(), "six-cranes")
check("a level named six-cranes from the same source is made", code == 200 and j.get("name") == "six-cranes", (code, j))
code, items = listing()
dm = next((e for e in items if e["file"] == "seven-cranes.scrapworld"), {})
check("a level named six-cranes is not listed as the seven-cranes example", dm.get("already") is None, dm)
check("no example is listed as six-cranes", all(e["name"] != "six-cranes" for e in items), [e["name"] for e in items])
code, j = import_example({"file": "seven-cranes.scrapworld"})
check("opening seven-cranes adds it as seven-cranes beside six-cranes", code == 200 and j.get("name") == "seven-cranes"
      and (LEVELS / "six-cranes" / "level.json").exists(), (code, j))

# ---------------------------------------------------------------- refused names
print("refused")
for label, body in [("a path separator", {"file": "x/four-piles.scrapworld"}),
                    ("a backslash", {"file": "x\\four-piles.scrapworld"}),
                    ("a parent folder", {"file": "../examples/four-piles.scrapworld"}),
                    ("..", {"file": ".."}),
                    ("an absolute path", {"file": str(EXAMPLES / "four-piles.scrapworld")}),
                    ("a file not in the list", {"file": "nothing.scrapworld"}),
                    ("a file in the folder that is not a world file", {"file": "README"}),
                    ("an empty name", {"file": ""}),
                    ("not a string", {"file": 3}),
                    ("no file given", {})]:
    code, j = import_example(body)
    check(f"refused with 400: {label}", code == 400 and j and not j.get("ok") and isinstance(j.get("error"), str) and j["error"], (code, j))
r = client.post("/api/examples/import", data="not json", content_type="application/json")
check("refused with 400: a body that is not JSON", r.status_code == 400, r.status_code)

# ---------------------------------------------------------------- retired examples left over from an earlier release
print("retired")
import hashlib  # noqa: E402
check("no shipped example is on the retired list", not set(SHIPPED) & set(server.RETIRED_EXAMPLES), server.RETIRED_EXAMPLES)
shipped_sums = {hashlib.sha256((EXAMPLES / f).read_bytes()).hexdigest() for f in SHIPPED}
check("no retired hash is that of a shipped example", not shipped_sums & set(server.RETIRED_EXAMPLES.values()))

# A folder unpacked over an older release: the shipped examples plus an old example file. The real old bytes are not in
# this tree, so a stand-in file takes the retired name and its hash for this check.
OLD = ROOT / "examples-over-old"
OLD.mkdir()
for f in SHIPPED:
    shutil.copyfile(EXAMPLES / f, OLD / f)
stand_in = (EXAMPLES / "four-piles.scrapworld").read_bytes()
(OLD / "six-cranes.scrapworld").write_bytes(stand_in)
real_dir, real_retired = server.examples_dir, dict(server.RETIRED_EXAMPLES)
server.examples_dir = lambda: OLD
server.RETIRED_EXAMPLES["six-cranes.scrapworld"] = hashlib.sha256(stand_in).hexdigest()
try:
    code, items = listing()
    check("a retired example exactly as shipped is not listed", [e["file"] for e in items] == list(SHIPPED), items)
    code, j = import_example({"file": "six-cranes.scrapworld"})
    check("a retired example cannot be opened from the list", code == 400, (code, j))
    check("the retired example's file is left in place", (OLD / "six-cranes.scrapworld").read_bytes() == stand_in)
    (OLD / "six-cranes.scrapworld").write_bytes(stand_in + b"\0")       # changed by the user: no longer the old example
    code, items = listing()
    check("a file of a retired name with other content is listed", "six-cranes.scrapworld" in [e["file"] for e in items],
          [e["file"] for e in items])
finally:
    server.examples_dir = real_dir
    server.RETIRED_EXAMPLES.clear()
    server.RETIRED_EXAMPLES.update(real_retired)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
