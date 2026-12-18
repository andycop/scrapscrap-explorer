# SPDX-License-Identifier: GPL-3.0-or-later
"""The player page's levels from the site (editor/sitelist.py; server.py /api/play/site/...) against a fake site on
127.0.0.1 (fakesite.py), through Flask's test client: the list and its paging, the 30 second cache, the cursor rule,
previews kept on disk and fetched one at a time, every state of the list (no site, offline, an older site, a site
without browse, this editor too old, rate limited, empty), the content hash match that merges a site row with a level
on this PC, PLAY (fetch, import, the player's record with its source, the same version again with no download, a newer
version), its failures (download, a file that does not match, a file the editor's checks refuse, a format this editor
does not read, a full disk) with nothing written, no token on the list or preview calls even when paired, and the
local guard on these routes.

Needs no game files: a stand-in game folder and backup with small made-up files, stub base data, and the world file's
own check replaced by a light stand-in (the real check is covered by test_open_link.py); the content hash and the
download checks are the real ones. A guard fails the run if anything tries to reach an address that is not this
computer.

Run: python -I editor/tests/test_play_site.py
"""
import errno
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
import fakesite  # noqa: E402
from fakesite import FakeSite, Reply, edge, error  # noqa: E402

fakesite.guard_network()
EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-play-site-test-")
GAME, BACKUP, BASE, LEVELS = ROOT / "game" / "scrapscrap_Data", ROOT / "backup", ROOT / "base", ROOT / "levels"
PAIRING = ROOT / "pairing"
FILES = ("level2", "sharedassets2.assets")
FS = FakeSite(contract="1.4")
O = FS.origin


def write_set(folder, seed):
    folder.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        (folder / f).write_bytes(hashlib.sha256(f"{seed}-{f}".encode()).digest() * 64)
    return {f: hashlib.sha256((folder / f).read_bytes()).hexdigest() for f in FILES}


ORIG = write_set(GAME, "original")
write_set(BACKUP, "original")
(BACKUP / "SHA256SUMS").write_text("".join(f"{ORIG[f]}  {f}\n" for f in FILES))
CFG = ROOT / "editor" / "config.json"
CFG.parent.mkdir()
CFG.write_text(json.dumps(dict(game_data_dir=str(GAME), pristine_dir=str(BACKUP), levels_dir=str(LEVELS), original_sha256=ORIG,
                               base_cache_dir=str(BASE), install_log=str(ROOT / "install_log.json"), build_dirs_extra=[],
                               tools_dir=str(REPO / "tools"), game_process_names=["nogame-player"], site_url=O)))
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(PAIRING)
sys.path.insert(0, str(EDITOR))
import paths       # noqa: E402
import firstrun    # noqa: E402
import playstore   # noqa: E402
import server      # noqa: E402
import localclient  # noqa: E402
import sitelink    # noqa: E402
import sitelist    # noqa: E402
import siteopen    # noqa: E402
import siteclient as sc  # noqa: E402
import sitetoken   # noqa: E402
import worldfile   # noqa: E402
needs.ignore_real_game()

paths.base_dir().mkdir(parents=True, exist_ok=True)       # set up, as far as the routes ask (stub base data)
(paths.base_dir() / "meta.json").write_text(json.dumps({"format": paths.BASE_FORMAT}))
firstrun.STATE.update(state="ok")
server.example_entries = lambda: []
LEVELS.mkdir()
web = localclient.client(server.app)
failures, passed = [], 0
WORLD = (REPO / "levels" / "examples" / "compass-test.scrapworld").read_bytes()
WORLD2 = (REPO / "levels" / "examples" / "four-piles.scrapworld").read_bytes()
WORLD3 = (REPO / "levels" / "examples" / "blank-map.scrapworld").read_bytes()
WORLD4 = (REPO / "levels" / "examples" / "seven-cranes.scrapworld").read_bytes()
SECRET = "swt1_" + "Br0wsT0ken" * 4 + "xyz"


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


# ---- a light stand-in for the world file's full check (which needs base data) and the import
STOP = {"refuse": False, "disk_full": False}


def light_read(data):
    if STOP["refuse"]:
        raise worldfile.WorldError("the stand-in check refused this file")
    return {"world": {"name": "from-file"}, "counts": {}, "warnings": [], "preview": b"\x89PNG\r\n\x1a\n"}


def light_import(res, wanted):
    if STOP["disk_full"]:
        raise OSError(errno.ENOSPC, "No space left on device")
    with server.lock:
        name = worldfile.free_name(wanted, lambda n: (LEVELS / n).exists())
        d = LEVELS / name
        d.mkdir()
        (d / "level.json").write_text(json.dumps({"format": 1, "name": name, "modified": "2026-12-17T10:00:00"}))
        (d / "sculpt.f32").write_bytes(b"\0" * 16)
        (d / "pour.f32").write_bytes(b"\0" * 16)
    return name


server.site_host = lambda: siteopen.Host(read=light_read, import_level=light_import, level_dir=server.level_dir,
                                         fingerprint=server.source_fingerprint, base=server.base,
                                         local_build=server.local_build)


def restart(site_url=O):
    """A fresh site client and an empty list memory, as a restart of the editor would give."""
    sitelink.forget()
    sitelink._mem["client"] = sc.Client(site_url=site_url, store=sitetoken.TokenStore(PAIRING),
                                        pacer=sc.Pacer(gap=0), sleep=lambda s: None, connect_timeout=2)
    sitelist.forget()
    siteopen.PENDING.clear()
    FS.clear()


def file_format(data):
    """The world file format a file says it is (world.json "format"): compass-test is 3 since 1.4.3, the others 2."""
    import io
    import zipfile
    return json.loads(zipfile.ZipFile(io.BytesIO(data)).read("world.json"))["format"]


def item(slug, number, data=WORLD, preview=True, **over):
    x = dict(slug=slug, title=slug.replace("-", " ").title(), maker_name=f"Maker of {slug}", number=number,
             content_hash=worldfile.content_hash(data), file_sha256=hashlib.sha256(data).hexdigest(),
             size_bytes=len(data), world_format=file_format(data), steam_build="27323992", created_at="2026-12-16T10:00:00Z",
             published_at="2026-12-15T10:00:00Z", page_url=f"{O}/levels/{slug}",
             preview_url=f"/scrapworld-api/v1/levels/{slug}/versions/{number}/preview" if preview else None,
             file_url=f"/scrapworld-api/v1/levels/{slug}/versions/{number}/file")
    x.update(over)
    return x


def serve(x, data=WORLD, **over):
    """The site's description of a version (contract 2.2) and its file, for PLAY."""
    m = fakesite.example("level-version.response")
    m.update(slug=x["slug"], number=x["number"], current_number=x["number"], title=x["title"],
             maker={"member_id": "m_x0000001", "display_name": x["maker_name"]}, content_hash=x["content_hash"],
             file_sha256=x["file_sha256"], size_bytes=x["size_bytes"], world_format=x["world_format"],
             page_url=f"{O}/levels/{x['slug']}/versions/{x['number']}", file_url=x["file_url"], stated_counts={})
    m.update(over)
    path = f"levels/{x['slug']}/versions/{x['number']}"
    FS.push("GET", path, Reply(200, m, contract="1.4"))
    FS.put_file(f"{path}/file", data)
    return m


def calls(part=""):
    return [r for r in FS.requests if r.path.startswith(fakesite.PREFIX) and part in r.path]


def get(path):
    r = web.get(path)
    return r.status_code, r.get_json(silent=True)


def post(path, body, **kw):
    r = web.post(path, json=body, **kw)
    return r.status_code, r.get_json(silent=True)


def folders():
    return sorted(p.name for p in LEVELS.iterdir())


def contract_errors():
    errs = []
    for r in FS.history:
        if r.path.startswith(fakesite.PREFIX) and "/file" not in r.path:
            errs += fakesite.check_request(r)
    return errs


try:
    # ------------------------------------------------------------ the list and its paging
    print("the list")
    restart()
    FS.catalogue = [item(f"level-{i:02d}", 1, preview=i % 2 == 0) for i in range(30)]
    code, j = get("/api/play/site/levels")
    check("first page: ok with 24 rows and a next cursor", code == 200 and j["state"] == "ok" and len(j["levels"]) == 24
          and j["next_cursor"], (code, j and {k: v for k, v in j.items() if k != "levels"}))
    r0 = j["levels"][0]
    check("a row: id, kind, title, maker, status ON THE SITE, picture through the editor",
          r0["id"] == "site:level-00@1" and r0["kind"] == "site" and r0["name"] == "Level 00"
          and r0["maker"] == "Maker of level-00" and r0["status"] == "site"
          and r0["picture"] == "/api/play/site/levels/level-00/1/picture.png", r0)
    check("a row without a preview has no picture", j["levels"][1]["picture"] is None, j["levels"][1])
    check("the page link is on the configured site", r0["page_url"] == f"{O}/levels/level-00", r0["page_url"])
    q = calls("/levels")[0]
    check("GET levels asks sort newest, limit 24, and nothing else", q.query == {"sort": ["newest"], "limit": ["24"]}, q.query)
    check("info was read first, then the list (2 calls)", [c.path.rsplit("/", 1)[-1] for c in calls()] == ["info", "levels"],
          calls())
    n = len(calls())
    code, j2 = get("/api/play/site/levels")
    check("asked again within 30 s: no site call (the editor's cache)", len(calls()) == n and j2["levels"] == j["levels"])
    code, j3 = get(f"/api/play/site/levels?cursor={j['next_cursor']}")
    check("MORE: the next page with the site's cursor (6 rows, the last page)", j3["state"] == "ok"
          and len(j3["levels"]) == 6 and j3["next_cursor"] is None, j3)
    check("  sent back unchanged", calls("/levels")[-1].query.get("cursor") == [j["next_cursor"]], calls("/levels")[-1].query)
    n = len(calls())
    code, j4 = get("/api/play/site/levels?cursor=c-999")
    check("a cursor the site never gave: refused without a site call", j4["state"] == "bad_cursor" and len(calls()) == n, j4)
    code, j5 = get("/api/play/site/levels?again=1")
    check("TRY AGAIN (again=1) asks the site even within 30 s", calls()[-1].path.endswith("/levels") and len(calls()) > n)
    sitelist.LIST_SECONDS, saved = 0, sitelist.LIST_SECONDS
    n = len(calls("/levels"))
    get("/api/play/site/levels")
    check("after 30 s the list is asked again", len(calls("/levels")) == n + 1)
    sitelist.LIST_SECONDS = saved
    FS.catalogue = [item("good", 1), dict(item("bad-hash", 1), content_hash="nothex"),
                    dict(item("other-file", 1), file_url="/scrapworld-api/v1/levels/elsewhere/versions/1/file"),
                    dict(item("evil-page", 1), page_url="https://evil.example/levels/x"),
                    dict(item("rtl-title", 1), title="Ab‮cd\x07")]
    code, j = get("/api/play/site/levels?again=1")
    ids = [x["id"] for x in j["levels"]]
    check("items the editor cannot trust are left out", ids == ["site:good@1", "site:evil-page@1", "site:rtl-title@1"], ids)
    check("a page address on another site is dropped (no link)", j["levels"][1]["page_url"] == "", j["levels"][1])
    check("site text comes back as plain text", j["levels"][2]["name"] == "Abcd", j["levels"][2]["name"])
    check("the requests match the pinned contract 1.4", not contract_errors(), contract_errors()[:5])

    # ------------------------------------------------------------ previews
    print("previews")
    restart()
    FS.catalogue = [item("pic-a", 1), item("pic-b", 1), item("no-pic", 1, preview=False)]
    FS.put_preview("pic-a", 1, fakesite.PNG + b"a")
    FS.put_preview("pic-b", 1, fakesite.PNG + b"b")
    get("/api/play/site/levels")
    r = web.get("/api/play/site/levels/pic-a/1/picture.png")
    check("a preview through the editor: the site's PNG", r.status_code == 200 and r.data == fakesite.PNG + b"a"
          and r.mimetype == "image/png", r.status_code)
    n = len(calls("/preview"))
    r = web.get("/api/play/site/levels/pic-a/1/picture.png")
    check("asked again: from the disk, no site call", r.status_code == 200 and len(calls("/preview")) == n)
    kept = list(sitelist.preview_dir().glob("*.png"))
    check("kept on disk in the per-user folder", len(kept) == 1 and kept[0].read_bytes() == fakesite.PNG + b"a", kept)
    sitelist.forget()
    get("/api/play/site/levels")
    n = len(calls("/preview"))
    web.get("/api/play/site/levels/pic-a/1/picture.png")
    check("after a restart of the editor: still from the disk", len(calls("/preview")) == n)
    n = len(calls())
    check("a version without a preview: 404, no site call",
          web.get("/api/play/site/levels/no-pic/1/picture.png").status_code == 404 and len(calls()) == n)
    check("a version the list never described: 404, no site call",
          web.get("/api/play/site/levels/somewhere-else/3/picture.png").status_code == 404 and len(calls()) == n)
    FS.push("GET", "levels/pic-b/versions/1/preview", edge(403))
    check("an edge page in place of the preview: 404, nothing kept",
          web.get("/api/play/site/levels/pic-b/1/picture.png").status_code == 404 and len(list(sitelist.preview_dir().glob("*.png"))) == 1)
    check("  tried once, not again at once (no burst after a refusal)",
          web.get("/api/play/site/levels/pic-b/1/picture.png").status_code == 404 and len(calls("pic-b")) == 1, calls("pic-b"))
    restart()
    for p in sitelist.preview_dir().glob("*.png"):
        p.unlink()
    FS.catalogue = [item("slow-a", 1), item("slow-b", 1)]
    get("/api/play/site/levels")
    for s in ("slow-a", "slow-b"):
        FS.push("GET", f"levels/{s}/versions/1/preview", Reply(200, fakesite.PNG, ctype="image/png", contract="1.4", delay=0.6))
    got = {}
    ts = [threading.Thread(target=lambda s=s: got.__setitem__(s, web.get(f"/api/play/site/levels/{s}/1/picture.png").status_code))
          for s in ("slow-a", "slow-b")]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    pv = sorted(c.at for c in calls("/preview"))
    check("two pages asking at once: both previews come", got == {"slow-a": 200, "slow-b": 200}, got)
    check("  fetched one at a time (the second asked only after the first answered)",
          len(pv) == 2 and pv[1] - pv[0] >= 0.55, pv)
    for i in range(5):
        (sitelist.preview_dir() / f"x-{i}.png").write_bytes(fakesite.PNG)
        os.utime(sitelist.preview_dir() / f"x-{i}.png", (1000 + i, 1000 + i))
    sitelist.trim_previews(files=3)
    left = sorted(p.name for p in sitelist.preview_dir().glob("*.png"))
    check("the disk cache keeps the most recently used within its cap", len(left) == 3 and "x-0.png" not in left, left)

    # ------------------------------------------------------------ states
    print("states")
    restart(site_url="ftp://not-a-site")
    code, j = get("/api/play/site/levels")
    check("no usable site address: state no_site, nothing contacted", j["state"] == "no_site" and not FS.requests, j)
    restart(site_url="http://127.0.0.1:9")
    code, j = get("/api/play/site/levels")
    check("a site that cannot be reached: state offline", j["state"] == "offline" and j["levels"] == [], j)
    restart()
    old = fakesite.example("info.response")
    old["contract_max"] = "1.3"
    FS.push("GET", "info", Reply(200, old, contract="1.3"))
    code, j = get("/api/play/site/levels")
    check("a site older than 1.4: state old_site, the list is not asked", j["state"] == "old_site" and not calls("/levels"), j)
    restart()
    nob = fakesite.example("info.response")
    nob["features"] = ["open_link", "pairing"]
    FS.push("GET", "info", Reply(200, nob, contract="1.4"))
    code, j = get("/api/play/site/levels")
    check("a 1.4 site without the browse feature: old_site, the list is not asked", j["state"] == "old_site" and not calls("/levels"), j)
    restart()
    FS.push("GET", "levels", error(426, "editor_too_old", "Editor 1.9.0 is needed for this site.",
                                   details={"latest_version": "1.9.0", "download_page_url": f"{O}/editor"}, contract="1.4"))
    code, j = get("/api/play/site/levels")
    check("this editor too old (426): the site's message and its download page",
          j["state"] == "too_old" and j["message"] == "Editor 1.9.0 is needed for this site."
          and j["download_page_url"] == f"{O}/editor", j)
    code, j = get("/api/play/site/levels")
    check("  and then no list call while too old", j["state"] == "too_old" and len(calls("/levels")) == 1, j)
    restart()
    told = fakesite.example("info.too-old.response")
    FS.push("GET", "info", Reply(200, told, contract="1.4"))
    code, j = get("/api/play/site/levels")
    check("GET info says too old: too_old, no list call", j["state"] == "too_old" and not calls("/levels") and j["message"], j)
    restart()
    FS.push("GET", "levels", error(429, "rate_limited", "Slow down.", retry_after=20, contract="1.4"))
    code, j = get("/api/play/site/levels")
    check("rate limited: state rate_limited with the wait", j["state"] == "rate_limited" and j["retry_after"] == 20, j)
    restart()
    FS.push("GET", "levels", edge(503))
    code, j = get("/api/play/site/levels")
    check("an edge page in place of the list: offline, tried once", j["state"] == "offline" and len(calls("/levels")) == 1, j)
    restart()
    FS.catalogue = []
    code, j = get("/api/play/site/levels")
    check("an empty site: ok, no rows, no next page", j["state"] == "ok" and j["levels"] == [] and j["next_cursor"] is None, j)

    # ------------------------------------------------------------ no token, even when paired
    print("no token")
    restart()
    sitetoken.TokenStore(PAIRING).save(sitetoken.Pairing(
        site_url=O, token=sitetoken.Token(SECRET), token_id="tk_browse01", member_id="m_me000001", display_name="Me",
        scopes=("share", "play"), paired_at="2026-12-15T10:00:00Z"))
    FS.catalogue = [item("tok-a", 1)]
    FS.put_preview("tok-a", 1)
    get("/api/play/site/levels")
    web.get("/api/play/site/levels/tok-a/1/picture.png")
    x = FS.catalogue[0]
    serve(x)
    post("/api/play/site/play", {"slug": "tok-a", "number": 1})
    sent = [c for c in calls() if "authorization" in c.headers or SECRET in str(c.header_items)]
    check("paired: no list, preview, description or file call carries the token", calls("/levels") and calls("/preview")
          and calls("/file") and not sent, sent)
    sitetoken.TokenStore(PAIRING).delete()

    # ------------------------------------------------------------ PLAY
    print("play")
    restart()
    import shutil
    for d in list(LEVELS.iterdir()):
        shutil.rmtree(d)
    A = item("compass-test", 1)
    FS.catalogue = [A]
    get("/api/play/site/levels")
    serve(A)
    code, j = post("/api/play/site/play", {"slug": "compass-test", "number": 1})
    check("PLAY: fetched and imported under a name made from the site's title", code == 200 and j["reused"] is False
          and j["name"].lower() == "compass-test" and (LEVELS / j["name"] / "level.json").exists(), (code, j))
    name = j["name"]
    m = playstore.read_mark(LEVELS / name)
    check("  marked as fetched for playing, with its source and maker",
          m and m["source"] == {"site": O, "slug": "compass-test", "number": 1, "content_hash": A["content_hash"]}
          and m["maker"] == "Maker of compass-test" and playstore.fetched(LEVELS / name, server.source_fingerprint), m)
    src = siteopen.read_source(LEVELS / name)
    check("  and source.json says where it came from", src and src["slug"] == "compass-test" and src["number"] == 1
          and src["content_hash"] == A["content_hash"], src)
    check("  one description and one file download", len(calls("/versions/1")) == 2 and len(calls("/file")) == 1, calls())
    code, j = get("/api/play/site/levels")
    r = j["levels"][0]
    check("the list merges the site row with the level on this PC (by content hash)", r["status"] == "not_built"
          and r["level"] == name, r)
    n = len(calls())
    code, j = post("/api/play/site/play", {"slug": "compass-test", "number": 1})
    check("PLAY the same version again: the level on this PC, no download, no duplicate",
          code == 200 and j["name"] == name and j["reused"] and len(calls()) == n and folders() == [name], (j, folders()))
    code, j = get("/api/play/levels")
    mine = [x for x in j["levels"] if x["name"] == name]
    check("ON THIS PC lists it once, with the maker", len(mine) == 1 and mine[0]["maker"] == "Maker of compass-test", mine)
    code, j = get("/api/play/site/levels/compass-test/1")
    check("its level page: status from this PC, the size, the link, readable", j["ok"] and j["status"] == "not_built"
          and j["level"] == name and j["size_bytes"] == len(WORLD) and j["page_url"] == f"{O}/levels/compass-test"
          and j["readable"] is True and j["fetched"] is True, j)

    # a newer version of the same level
    B = item("compass-test", 2, data=WORLD2)
    FS.catalogue = [B]
    code, j = get("/api/play/site/levels?again=1")
    r = j["levels"][0]
    check("a newer version of a level fetched before: its own row state", r["status"] == "newer" and r["level"] is None
          and r["older_level"] == name, r)
    serve(B, data=WORLD2)
    code, j = post("/api/play/site/play", {"slug": "compass-test", "number": 2})
    check("PLAY gets the newer one as a new level", code == 200 and not j["reused"] and j["name"] != name
          and len(calls("/file")) == 2, (j, calls("/file")))
    name2 = j["name"]
    code, j = get("/api/play/site/levels")
    check("  and the row now shows it", j["levels"][0]["status"] == "not_built" and j["levels"][0]["level"] == name2, j["levels"][0])

    # Edit this level: a copy that becomes the user's own, keeping where it came from
    code, j = post("/api/play/edit", {"level": name})
    check("Edit this level: a copy, with source.json (remix parentage kept)", code == 200 and j["copied"]
          and siteopen.read_source(LEVELS / j["name"])["slug"] == "compass-test"
          and playstore.read_mark(LEVELS / j["name"]) is None, j)

    # the level page: a different game build, a format this editor does not read
    paths_build = server.paths.pristine_steam_build
    server.paths.pristine_steam_build = lambda: "20000000"
    code, j = get("/api/play/site/levels/compass-test/2")
    check("made for another game build than the one on this PC: said, still playable", j["other_build"] is True
          and j["readable"] is True, j)
    server.paths.pristine_steam_build = paths_build
    F = item("future", 1, data=WORLD4, world_format=99)
    FS.catalogue = [F]
    get("/api/play/site/levels?again=1")
    code, j = get("/api/play/site/levels/future/1")
    check("a format this editor does not read: readable false", j["readable"] is False, j)
    serve(F, data=WORLD4, world_format=99)
    before = folders()
    code, j = post("/api/play/site/play", {"slug": "future", "number": 1})
    check("  PLAY anyway: refused (format), nothing downloaded or written", code == 400 and j["kind"] == "format"
          and not calls("future/versions/1/file") and folders() == before, (code, j))

    # after a reload of the level page: the site's description
    sitelist.forget()
    serve(B, data=WORLD2)
    code, j = get("/api/play/site/levels/compass-test/2")
    check("a level page after a restart: described from GET levels/{slug}/versions/{number}", code == 200 and j["ok"]
          and j["level"] == name2 and j["name"] == "Compass Test", (code, j))
    FS.push("GET", "levels/gone-level/versions/1", error(404, "version_not_found", "No such version.", contract="1.4"))
    code, j = get("/api/play/site/levels/gone-level/1")
    check("a level the site no longer has: 404 with plain words", code == 404 and j["state"] == "gone", (code, j))

    # ------------------------------------------------------------ PLAY failures: nothing written
    print("play failures")
    restart()
    C = item("fails", 1, data=WORLD3)
    FS.catalogue = [C]
    get("/api/play/site/levels")
    before = folders()
    serve(C, data=WORLD3)
    FS.files.pop(fakesite.PREFIX + "levels/fails/versions/1/file")
    FS.push("GET", "levels/fails/versions/1/file", edge(502))
    code, j = post("/api/play/site/play", {"slug": "fails", "number": 1})
    check("the download fails: kind download, nothing written", code == 502 and j["kind"] == "download"
          and folders() == before, (code, j))
    FS.push("GET", "levels/fails/versions/1", edge(503), edge(503), edge(503))
    code, j = post("/api/play/site/play", {"slug": "fails", "number": 1})
    check("the site does not answer for the description: kind download, nothing written", code == 502
          and j["kind"] == "download" and folders() == before, (code, j))
    FS.push("GET", "levels/fails/versions/1", error(404, "version_not_found", "No such version.", contract="1.4"))
    code, j = post("/api/play/site/play", {"slug": "fails", "number": 1})
    check("the site no longer has the version: kind gone", code == 404 and j["kind"] == "gone", (code, j))
    serve(C, data=WORLD3, file_sha256="0" * 64)
    code, j = post("/api/play/site/play", {"slug": "fails", "number": 1})
    check("the file does not match its SHA-256: kind hash, nothing written", code == 502 and j["kind"] == "hash"
          and folders() == before, (code, j))
    serve(C, data=WORLD3[:-10])
    code, j = post("/api/play/site/play", {"slug": "fails", "number": 1})
    check("a download cut short: kind hash or download, nothing written", code == 502 and j["kind"] in ("hash", "download")
          and folders() == before, (code, j))
    serve(C, data=WORLD3, content_hash="1" * 64)
    code, j = post("/api/play/site/play", {"slug": "fails", "number": 1})
    check("a file whose content hash is not the site's: kind hash, nothing written", code == 502 and j["kind"] == "hash"
          and folders() == before, (code, j))
    serve(C, data=WORLD3)
    STOP["refuse"] = True
    code, j = post("/api/play/site/play", {"slug": "fails", "number": 1})
    STOP["refuse"] = False
    check("a file the editor's checks refuse: kind check, nothing written", code == 400 and j["kind"] == "check"
          and folders() == before, (code, j))
    serve(C, data=WORLD3)
    STOP["disk_full"] = True
    code, j = post("/api/play/site/play", {"slug": "fails", "number": 1})
    STOP["disk_full"] = False
    check("the disk is full: kind disk, nothing written", code == 507 and j["kind"] == "disk" and folders() == before, (code, j))
    serve(C, data=WORLD3)
    code, j = post("/api/play/site/play", {"slug": "fails", "number": 1})
    check("TRY AGAIN after the failures: fetched and imported", code == 200 and not j["reused"], (code, j))
    for bad in ({"slug": "../x", "number": 1}, {"slug": "ok", "number": "1"}, {"slug": "ok", "number": 0}, {}):
        code, j = post("/api/play/site/play", bad)
        check(f"PLAY with {bad}: refused before any site call", code == 400, (code, j))

    # ------------------------------------------------------------ the local guard on these routes
    print("guard")
    restart()
    n = len(FS.history)
    for p in ("/api/play/site/levels", "/api/play/site/levels/compass-test/1", "/api/play/site/levels/compass-test/1/picture.png"):
        r = web.get(p, headers={"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example"})
        check(f"GET {p} from another site: refused", r.status_code == 403, r.status_code)
    r = web.post("/api/play/site/play", json={"slug": "compass-test", "number": 1}, headers={"Origin": "https://evil.example"})
    check("POST PLAY from another site's page: refused", r.status_code == 403, r.status_code)
    r = web.post("/api/play/site/play", data="slug=compass-test", headers={"Content-Type": "application/x-www-form-urlencoded"})
    check("POST PLAY as a form: refused", r.status_code == 415, r.status_code)
    check("  none of these reached the site", len(FS.history) == n, FS.history[n:])
finally:
    FS.stop()

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
