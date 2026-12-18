# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a level from the site (siteopen.py; server.py /site/open, /api/site/open, /api/site/import,
/api/levels/<name>/source, /api/site/lookup) against a fake site on 127.0.0.1 (fakesite.py), through Flask's test
client: every accepted and refused link form; /site/open only shows the page; a foreign page cannot fetch; a format
this editor does not read and a level that is too large are refused without a download; a file whose SHA-256 differs,
an HTML page in place of the file, a body longer than the stated size and a broken world file each end in an error
with nothing written; site text comes back as plain text; source.json is exact, and Copy keeps it; Look this level up
on the site writes source.json only on a match.

The parts that read a world file need the editor's base data (made from the game files); without it they are skipped
and said so. The rest needs no game files. Temporary levels and pairing folders; a guard fails the run if anything
tries to reach an address that is not this computer.

Run: python -I editor/tests/test_open_link.py
"""
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
import fakesite  # noqa: E402
from fakesite import FakeSite, Reply, edge, error  # noqa: E402

fakesite.guard_network()
EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-open-link-test-")
LEVELS = ROOT / "levels"
LEVELS.mkdir()
PAIRING = ROOT / "pairing"
FS = FakeSite()
REAL = needs.config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": absol(real.get("game_data_dir") or ROOT / "no-game"),      # read only
    "pristine_dir": absol(real.get("pristine_dir", "../backup")),              # read only: names the base data folder
    "levels_dir": str(LEVELS),
    "base_cache_dir": absol(real.get("base_cache_dir", "data/base-{build}")),  # read only
    "tools_dir": absol(real.get("tools_dir", "../tools")),
    "install_log": str(ROOT / "install_log.json"),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),  # game versions recorded here (read)
    "site_url": FS.origin}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(PAIRING)
sys.path.insert(0, str(EDITOR))
import server  # noqa: E402
import firstrun  # noqa: E402
import sitelink  # noqa: E402
import siteopen  # noqa: E402
import siteclient as sc  # noqa: E402
import sitetoken  # noqa: E402

PORT = 8858
server.PORT = PORT
OWN = f"http://127.0.0.1:{PORT}"
failures, passed, skipped = [], 0, []
WORLD = (REPO / "levels" / "examples" / "four-piles.scrapworld").read_bytes()


def _keeping_cliffs(data):
    """The same world file with the map's cliffs kept (no sink_all_cliffs): a level that keeps some of the shipped map,
    so its import warns about the game build. A blank map such as four-piles does not (GitHub issue 18)."""
    import zipfile
    src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i in src.infolist():
            b = src.read(i)
            if i.filename == "level.json":
                d = json.loads(b)
                d["settings"].pop("sink_all_cliffs", None)
                b = json.dumps(d).encode()
            z.writestr(i, b)
    return out.getvalue()


KEEPS = _keeping_cliffs(WORLD)
SAMPLES = REPO / "scrapworld" / "tests" / "samples"


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


web = server.app.test_client()


def post(path, body, origin=OWN):
    h = {"Content-Type": "application/json"}
    if origin:
        h["Origin"] = origin
    with contextlib.redirect_stderr(io.StringIO()):
        r = web.post(path, base_url=OWN, data=json.dumps(body), headers=h)
    return r.status_code, r.get_json(silent=True)


def get(path, **kw):
    r = web.get(path, base_url=OWN, **kw)
    return r.status_code, r


def restart():
    sitelink.forget()
    sitelink._mem["client"] = sc.Client(site_url=FS.origin, store=sitetoken.TokenStore(PAIRING),
                                        pacer=sc.Pacer(gap=0), sleep=lambda s: None)
    siteopen.PENDING.clear()


def calls():
    return [r for r in FS.history if r.path.startswith(fakesite.PREFIX)]


def calls_to(part):
    return [r for r in calls() if part in r.path]


def level_folders():
    return sorted(p.name for p in LEVELS.iterdir()) if LEVELS.exists() else []


def describe(slug_, number_, data, **over):
    """A LevelVersion for these bytes, served by the fake site at its file_url."""
    slug, number = slug_, number_
    m = fakesite.example("level-version.response")
    m.update(slug=slug, number=number, current_number=number, content_hash=_content_hash(data),
             file_sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data), world_format=2,
             page_url=f"{FS.origin}/levels/{slug}/versions/{number}",
             file_url=f"/scrapworld-api/v1/levels/{slug}/versions/{number}/file")
    m.update(over)
    return m


def _content_hash(data):
    try:
        return server.worldfile.content_hash(data)
    except Exception:                                    # noqa: BLE001 (a broken sample: any hash will do)
        return hashlib.sha256(b"x" + data).hexdigest()


def serve(slug, number, data, meta=None, file_body=None, version=None):
    meta = meta or describe(slug, number, data)
    FS.push("GET", f"levels/{slug}/versions/{version if version is not None else number}", Reply(200, meta))
    FS.put_file(meta["file_url"], data if file_body is None else file_body)
    return meta


restart()
try:
    print("links")
    O = FS.origin
    ok_forms = [
        (f"{O}/levels/seven-cranes", ("seven-cranes", "current")),
        (f"{O}/levels/seven-cranes/", ("seven-cranes", "current")),
        (f"{O}/levels/seven-cranes/versions/2", ("seven-cranes", 2)),
        (f"{O}/levels/seven-cranes/versions/2/", ("seven-cranes", 2)),
        (f"{O}/scrapworld-api/v1/levels/seven-cranes", ("seven-cranes", "current")),
        (f"{O}/scrapworld-api/v1/levels/seven-cranes/versions/12", ("seven-cranes", 12)),
        (f"  {O}/levels/a/versions/1  ", ("a", 1)),
        (f"{O}/levels/x9/versions/3?from=list#top", ("x9", 3)),
        (f"{O.replace('127.0.0.1', '127.0.0.1')}/levels/seven-cranes", ("seven-cranes", "current")),
    ]
    for text, want in ok_forms:
        try:
            got = siteopen.parse_link(text, O)
        except siteopen.Refusal as e:
            got = e.message
        check(f"accepted: {text.strip()[len(O):]!r}", got == want, got)
    bad_forms = [
        "", "   ", "seven-cranes", "/levels/seven-cranes", f"{O}/", f"{O}/levels", f"{O}/levels/",
        f"{O}/levels/Seven-Cranes", f"{O}/levels/seven_cranes", f"{O}/levels/-seven", f"{O}/levels/seven-",
        f"{O}/levels/" + "a" * 65, f"{O}/levels/seven-cranes/versions", f"{O}/levels/seven-cranes/versions/0",
        f"{O}/levels/seven-cranes/versions/02", f"{O}/levels/seven-cranes/versions/-1",
        f"{O}/levels/seven-cranes/versions/current", f"{O}/levels/seven-cranes/versions/1.5",
        f"{O}/levels/seven-cranes/versions/1234567890", f"{O}/levels/seven-cranes/versions/2/file",
        f"{O}/levels/seven-cranes/edit", f"{O}/scrapworld-api/v1/levels/seven-cranes/versions/2/file",
        f"{O}/scrapworld-api/v2/levels/seven-cranes", f"{O}/x/levels/seven-cranes",
        f"{O}/levels/seven%2Dcranes", f"{O}/levels/seven-cranes%2Fversions%2F2", f"{O}/levels/../levels/seven-cranes",
        f"{O}//levels/seven-cranes", f"{O}/levels/seven cranes", f"{O}\\levels\\seven-cranes",
        f"http://user@127.0.0.1:{FS.port}/levels/seven-cranes", "javascript:alert(1)", "file:///levels/seven-cranes",
        f"{O}/levels/seven\n-cranes", f"{O}/levels/<script>", "x" * 600,
    ]
    for text in bad_forms:
        try:
            got = siteopen.parse_link(text, O)
        except siteopen.Refusal as e:
            got = e.message
        check(f"refused: {text[:70]!r}", got == siteopen.BAD_LINK, got)
    other = siteopen.OTHER_SITE.format(site=O)
    check("a link for another site has its own message, naming the configured site",
          other != siteopen.BAD_LINK and O in other and "different site" in other, other)
    other_forms = [
        O.replace("http://", "https://") + "/levels/seven-cranes",
        O.replace("127.0.0.1", "localhost") + "/levels/seven-cranes",
        O.replace(f":{FS.port}", f":{FS.port + 1}") + "/levels/seven-cranes",
        "http://127.0.0.1/levels/seven-cranes",
        "https://scrapscrap-explorer.com/levels/seven-cranes", "https://evil.example/levels/seven-cranes",
        f"https://evil.example/?u={O}/levels/seven-cranes", "HTTPS://Evil.Example/levels/x",
    ]
    for text in other_forms:
        try:
            got = siteopen.parse_link(text, O)
        except siteopen.Refusal as e:
            got = e.message
        check(f"refused as another site's: {text[:70]!r}", got == other, got)
    try:
        siteopen.parse_link(f"{O}/levels/a", None)
        check("no site configured: refused", False)
    except siteopen.Refusal as e:
        check("no site configured: refused", e.message == siteopen.BAD_LINK)
    for v, want in ((1, 1), ("1", 1), ("current", "current"), (999999999, 999999999)):
        check(f"version {v!r} accepted", siteopen.parse_version(v) == want)
    for v in (0, -1, "0", "01", "1.0", 1.0, True, None, "CURRENT", "", 10**9, [1], "1 "):
        check(f"version {v!r} refused", siteopen.parse_version(v) is None)

    print("refused links make no site call")
    n = len(calls())
    for text in (f"{O}/levels/Bad", 42, None):
        code, r = post("/api/site/open", {"link": text})
        check(f"POST /api/site/open with link {text!r}: the message, in the reply", code == 400
              and r["ok"] is False and r["error"] == siteopen.BAD_LINK, (code, r))
    code, r = post("/api/site/open", {"link": "https://evil.example/levels/x"})
    check("POST /api/site/open with another site's link: refused, saying it is for a different site", code == 400
          and r["ok"] is False and r["error"] == siteopen.OTHER_SITE.format(site=O), (code, r))
    for body in ({"slug": "<script>", "version": 1}, {"slug": "a", "version": 0}, {"slug": "a", "version": "x"},
                 {"slug": "a"}, {}, {"slug": ["a"], "version": 1}):
        code, r = post("/api/site/open", body)
        check(f"POST /api/site/open {body}: refused", code == 400 and r["error"] == siteopen.BAD_LINK, (code, r))
    check("  none of them called the site", len(calls()) == n, calls()[n:])

    print("/site/open")
    for q in ("slug=seven-cranes&version=2", "slug=seven-cranes&version=current", "slug=%3Cscript%3Ealert(1)%3C/script%3E&version=2",
              "slug=a&version=0", "", "slug=a&slug=b&version=1", "version=1"):
        code, r = get(f"/site/open?{q}", headers={"Sec-Fetch-Site": "cross-site"})
        text = r.get_data(as_text=True)
        check(f"GET /site/open?{q}: the editor's page, followed from another site", code == 200 and "<html" in text.lower(),
              code)
        check("  echoes no parameter", "seven-cranes" not in text and "alert(1)" not in text and "script%3E" not in text)
    check("  /site/open made no site call", len(calls()) == n, calls()[n:])
    check("  and wrote nothing", level_folders() == [] and not (PAIRING / sitelink.STATE_FILE).exists(), level_folders())
    js = (EDITOR / "static" / "js" / "siteopen.js").read_text(encoding="utf-8")
    check("the page says the link does not name a level (siteopen.js)", f'"{siteopen.BAD_LINK}"' in js)
    check("the page checks slug and version with the same patterns",
          "/^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$/" in js and "/^[1-9][0-9]{0,8}$/" in js
          and siteopen.SLUG_RE.pattern == "^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$" and siteopen.NUMBER_RE.pattern == "^[1-9][0-9]{0,8}$")
    check("site text is never written as HTML in the page code", "html:" not in js and "innerHTML" not in js)

    print("a foreign page cannot fetch, import or look up")
    for path, body in (("/api/site/open", {"slug": "seven-cranes", "version": 2}),
                       ("/api/site/open", {"link": f"{O}/levels/seven-cranes"}),
                       ("/api/site/import", {"id": "x", "name": "x"}), ("/api/site/lookup", {"level": "x"})):
        code, r = post(path, body, origin="https://evil.example")
        check(f"POST {path} from a foreign Origin refused", code == 403 and "Refused by the editor" in r["error"], (code, r))
        code, r = post(path, body, origin=None)
        check(f"POST {path} without Origin refused", code == 403, (code, r))
    check("  no site call", len(calls()) == n, calls()[n:])

    print("refused before downloading")
    FS.clear()
    serve("format-four", 1, WORLD, meta=describe("format-four", 1, WORLD, world_format=4))
    code, r = post("/api/site/open", {"link": f"{O}/levels/format-four/versions/1"})
    check("world format 4: refused with a message", code == 400 and "newer editor" in r["error"], (code, r))
    check("  info and the description asked, the file not", [c.path.rsplit("/", 1)[-1] for c in FS.requests] == ["info", "1"],
          FS.requests)
    FS.clear()
    serve("huge", 1, WORLD, meta=describe("huge", 1, WORLD, size_bytes=server.worldfile.MAX_FILE + 1))
    code, r = post("/api/site/open", {"slug": "huge", "version": 1})
    check("a size above worldfile.MAX_FILE: refused", code == 400 and "too large" in r["error"], (code, r))
    check("  without a download", not any(c.path.endswith("/file") for c in FS.requests), FS.requests)
    FS.clear()
    serve("big", 1, WORLD, meta=describe("big", 1, WORLD, size_bytes=4194304 + 1))
    code, r = post("/api/site/open", {"slug": "big", "version": 1})
    check("a size above the site's own upload limit: refused without a download", code == 400 and "too large" in r["error"]
          and not any(c.path.endswith("/file") for c in FS.requests), (code, r))
    for name, over in (("another slug", {"slug": "other"}), ("another number", {"number": 3}),
                       ("no hash", {"file_sha256": "nope"}), ("a size that is text", {"size_bytes": "100"}),
                       ("a format that is text", {"world_format": "2"}),
                       ("a file_url on another site", {"file_url": "https://evil.example/x.scrapworld"}),
                       ("a file_url outside the API", {"file_url": "/levels/x/file"}),
                       ("a file_url climbing out", {"file_url": "/scrapworld-api/v1/../../x"})):
        FS.clear()
        serve("odd", 2, WORLD, meta=describe("odd", 2, WORLD, **over), version=2)
        code, r = post("/api/site/open", {"slug": "odd", "version": 2})
        check(f"a description with {name}: refused", code in (400, 502) and r["ok"] is False
              and "not usable" in r["error"], (code, r))
        check("  without a download", not any("file" in c.path or "x.scrapworld" in c.path for c in FS.requests[2:]), FS.requests)
    FS.clear()
    FS.push("GET", "levels/gone/versions/current", error(404, "level_not_found", "There is no level with this address."))
    code, r = post("/api/site/open", {"link": f"{O}/levels/gone"})
    check("404 level_not_found: the site's message", code == 404 and r["error"] == "There is no level with this address.",
          (code, r))
    FS.clear()
    FS.push("GET", "levels/edge/versions/1", edge(200), edge(403), edge(200))
    code, r = post("/api/site/open", {"slug": "edge", "version": 1})
    check("the edge in place of the description: not answering", code == 502 and r["error"] == sc.NOT_ANSWERING, (code, r))

    print("download checks: nothing written")
    folders = level_folders()
    FS.clear()
    serve("wrong-hash", 1, WORLD, meta=describe("wrong-hash", 1, WORLD, file_sha256="0" * 64))
    code, r = post("/api/site/open", {"slug": "wrong-hash", "version": 1})
    check("a file whose SHA-256 differs: an error", code == 502 and "does not match what the site says" in r["error"], (code, r))
    check("  the file was downloaded once", sum(c.path.endswith("/file") for c in FS.requests) == 1, FS.requests)
    FS.clear()
    meta = serve("html-file", 1, WORLD)
    FS.push("GET", meta["file_url"], edge(200), edge(200), edge(200))
    code, r = post("/api/site/open", {"slug": "html-file", "version": 1})
    check("an HTML 200 page in place of the file: an error", code == 502 and r["error"] == sc.NOT_ANSWERING, (code, r))
    FS.clear()
    meta = serve("html-ok", 1, WORLD)
    FS.push("GET", meta["file_url"], *[Reply(200, "<html>hello</html>", ctype="text/html")] * 3)
    code, r = post("/api/site/open", {"slug": "html-ok", "version": 1})
    check("an HTML 200 page with the contract header: an error", code == 502 and r["error"] == sc.NOT_ANSWERING, (code, r))
    FS.clear()
    short = describe("long-body", 1, WORLD, size_bytes=len(WORLD) - 100)
    serve("long-body", 1, WORLD, meta=short)
    code, r = post("/api/site/open", {"slug": "long-body", "version": 1})
    check("a body longer than size_bytes: an error", code == 502 and r["error"] == sc.NOT_ANSWERING, (code, r))
    FS.clear()
    meta = serve("long-stream", 1, WORLD, meta=describe("long-stream", 1, WORLD, size_bytes=len(WORLD) - 100))
    FS.push("GET", meta["file_url"], Reply(200, WORLD, ctype="application/zip", length=False))
    code, r = post("/api/site/open", {"slug": "long-stream", "version": 1})
    check("  also without a Content-Length (read stops at the cap)", code == 502 and r["error"] == sc.NOT_ANSWERING,
          (code, r))
    check("none of them wrote a level or kept a file", level_folders() == folders and siteopen.PENDING == {},
          (level_folders(), list(siteopen.PENDING)))

    print("a slow site: one time budget, one download try, one fetch at a time")
    FS.clear()
    meta = serve("edge-file", 1, WORLD)
    FS.push("GET", meta["file_url"], edge(503), edge(503), edge(503))
    code, r = post("/api/site/open", {"slug": "edge-file", "version": 1})
    check("an edge reply in place of the file: an error after one download try", code == 502
          and sum(c.path.endswith("/file") for c in FS.requests) == 1, (code, r, FS.requests))
    FS.clear()
    FS.push("GET", "levels/slow/versions/1", Reply(200, describe("slow", 1, WORLD), delay=1.5))
    budget = siteopen.ASK_BUDGET
    siteopen.ASK_BUDGET = 0.4
    got = {}
    try:
        t0 = time.monotonic()
        t = threading.Thread(target=lambda: got.update(first=post("/api/site/open", {"slug": "slow", "version": 1})))
        t.start()
        tt = time.monotonic() + 3
        while not any("slow" in c.path for c in FS.requests) and time.monotonic() < tt:
            time.sleep(0.005)
        code2, r2 = post("/api/site/open", {"slug": "slow", "version": 1})
        check("a second fetch while one waits for the site: refused at once", code2 == 409
              and r2["error"] == siteopen.FETCHING and time.monotonic() - t0 < 0.4, (code2, r2))
        t.join(5)
        code, r = got["first"]
        check("a site slower than the time budget: the window says the site is not answering", code == 504
              and r["error"] == siteopen.SLOW and time.monotonic() - t0 < 1.2, (code, r, time.monotonic() - t0))
    finally:
        siteopen.ASK_BUDGET = budget
    time.sleep(1.3)                                      # the late answer arrives in the background and is dropped
    check("  nothing kept or written from the late answer", siteopen.PENDING == {} and level_folders() == folders,
          (list(siteopen.PENDING), level_folders()))

    print("/site/open needs a click (page code)")
    ui = (EDITOR / "static" / "js" / "ui.js").read_text(encoding="utf-8")
    mainjs = (EDITOR / "static" / "js" / "main.js").read_text(encoding="utf-8")
    ask = re.search(r'modal\("Open a level from the site", body, (\[\[.*?\]\]), \{([^}]*?)check:', js)
    check("the question on arrival has no primary button", ask is not None
          and ask.group(1) == '[["Cancel", null], ["Fetch and open", "fetch"]]', ask and ask.group(1))
    check("  ignores Enter and can be left while the site is asked", ask is not None
          and "noEnter: true" in ask.group(2) and "leaveWhileBusy: true" in ask.group(2), ask and ask.group(2))
    check("  the import window it leads to ignores Enter for a moment and held keys",
          re.search(r"importWindow\(got, .*\{ enterAfter: \d{3,} \}\)", js) is not None
          and "{ ...keys, input: nameIn" in mainjs)
    check("ui.js: noEnter and enterAfter stop the primary, e.repeat counted",
          "if (opts.noEnter || (opts.enterAfter && (e.repeat || performance.now() - opened < opts.enterAfter))) return;" in ui)
    check("  the question says what will happen: downloaded from the site's host, checked, opened as a new level",
          "`Fetch and open this level from ${host}?`" in js
          and "`The editor will download it from ${host}, check it and open it as a new level." in js)
    page = js[js.index("export async function siteOpenPage"):js.index("async function finish(msg)")]
    check("  the fetch happens only inside the button's check (after the press)",
          page.count("api.siteOpen(") == 1 and page.index("check: async") < page.index("api.siteOpen("))
    check("  it imports at once only when the server names no reason for attention, under the site's title",
          'if ((got.attention || ["unknown"]).length) return null;' in page
          and "importing = api.siteImport(got.id, got.site_name);" in page
          and page.index("got.attention") < page.index("api.siteImport(got.id, got.site_name)"))
    check("  any other level goes to the import window, which imports only on Import",
          "importWindow(got, (n) => api.siteImport(got.id, n), false, got.site, { enterAfter: 1500 })" in page)
    check("  a failure stays in the question (the check returns the message) and the next press fetches again",
          "catch (e) { got = null; return e.message; }" in page and "got = null;" in page.split("api.siteOpen(")[0])
    check("  Cancel while the site is asked imports nothing", "if (left) return null;" in page)
    check("  the note names the level, its maker, the site and the new name",
          'return `Opened "${site.title}"${by}, version ${site.number}, from ${host} as the new level ${r.name}.${more}`;' in js)
    check("main.js shows the note without blocking (a toast) and opens the level",
          "toast(opened.note ||" in mainjs and "if (name) await loadLevel(name);" in mainjs)
    check("the paste route still shows the import window every time",
          "if (r && fetched) await importWindow(fetched, (n) => api.siteImport(fetched.id, n), true, fetched.site);" in mainjs
          and "attention" not in js[js.index("export function siteSection"):js.index("async function lookupPart")])

    print("what Fetch and open imports at once (siteopen.attention)")
    plain = {"warnings": [], "counts": {"pieces": 200, "added_cranes": 0, "moved_objects": 0, "roads": 0,
                                         "unplaced_objects": 138}}
    st = {"number": 2, "current_number": 2, "title": "Four piles",
          "stated_counts": {"pieces": 200, "added_cranes": 0, "unplaced_objects": 138}}
    check("a level with no warning, stated counts that match, the newest version and a usable title: at once",
          siteopen.attention(st, plain) == [], siteopen.attention(st, plain))
    check("  counts of 0 are not stated (the site gives 0 for an unstated count)",
          siteopen.attention(dict(st, stated_counts={"pieces": 0, "roads": 0}), plain) == [])
    check("  no current_number given: at once", siteopen.attention(dict(st, current_number=None), plain) == [])
    for label, s2, r2, want in (
            ("a warning of the file", st, dict(plain, warnings=["The world file does not say which game build it was made for."]), ["warnings"]),
            ("a different game build", st, dict(plain, warnings=["This world was made for a different build of the game than the one installed here."]), ["warnings"]),
            ("stated pieces not the file's", dict(st, stated_counts={"pieces": 199}), plain, ["stated_counts"]),
            ("stated roads the file does not have", dict(st, stated_counts={"roads": 3}), plain, ["stated_counts"]),
            ("stated unplaced objects, a format 1 file", dict(st, stated_counts={"unplaced_objects": 5}),
             dict(plain, counts={k: v for k, v in plain["counts"].items() if k != "unplaced_objects"}), ["stated_counts"]),
            ("a newer version on the site", dict(st, current_number=3), plain, ["newer_version"]),
            ("a title that gives no level name", dict(st, title="\u00e9\u00e9\u00e9"), plain, ["title_not_a_name"]),
            ("all of them", dict(st, current_number=5, stated_counts={"pieces": 1}, title="!!!"),
             dict(plain, warnings=["x"]), ["warnings", "stated_counts", "newer_version", "title_not_a_name"])):
        got_why = siteopen.attention(s2, r2)
        check(f"  {label}: the import window ({want})", got_why == want, got_why)
    taken = {"Four-piles", "Four-piles-2"}
    check("site_name: the title as a free level name, numbered like the import window's",
          siteopen.site_name({"title": "Four piles"}, lambda n: n in taken) == "Four-piles-3"
          and siteopen.site_name({"title": "<b>A</b> b"}, lambda n: False) == "b-A-b-b")

    print("too old")
    FS.clear()
    restart()
    FS.push("GET", "info", Reply(200, fakesite.example("info.too-old.response")))
    code, r = post("/api/site/open", {"slug": "seven-cranes", "version": 2})
    check("an editor the site calls too old: refused after GET info", code == 409 and "too old" in r["error"]
          and [c.path.rsplit("/", 1)[-1] for c in FS.requests] == ["info"], (code, r, FS.requests))
    restart()
    FS.clear()
    no_open = fakesite.example("info.response")
    no_open["features"] = ["pairing", "share"]
    FS.push("GET", "info", Reply(200, no_open))
    code, r = post("/api/site/open", {"slug": "seven-cranes", "version": 2})
    check("a site without the open_link feature: refused, nothing fetched", code == 409
          and r["error"] == siteopen.NOT_OFFERED and len(FS.requests) == 1, (code, r))
    restart()

    print("site text is plain text")
    nasty = describe("nasty", 1, WORLD, title="<script>alert(1)</script> Seven", notes="<img src=x onerror=alert(1)>\nline two",
                     maker={"member_id": "m_x", "display_name": "<b>Bold</b>\u202eevil"})
    s = siteopen.check_version(nasty, "nasty", 1)
    check("a title with <script> is kept as the same text (the page sets it as text)",
          s["title"] == "<script>alert(1)</script> Seven", s["title"])
    check("  notes keep their lines, as text", s["notes"] == "<img src=x onerror=alert(1)>\nline two", s["notes"])
    check("  direction override characters are removed from the maker", s["maker"] == "<b>Bold</b>evil", s["maker"])
    check("unknown stated counts are dropped", "evil" not in siteopen.check_version(
        describe("c", 1, WORLD, stated_counts={"pieces": 5, "evil": 1, "roads": -1}))["stated_counts"])

    print("source.json values are checked")
    good = dict(site_url=FS.origin, slug="seven-cranes", number=2, content_hash="a" * 64, file_sha256="b" * 64,
                imported_at="2026-12-15T10:00:00Z", local_fingerprint="c" * 64)
    check("a good record", siteopen.source_record(**good) == good)
    for k, v in (("site_url", "https://evil.example"), ("site_url", FS.origin + "/"), ("slug", "Bad"), ("number", 0),
                 ("number", "2"), ("number", True), ("content_hash", "A" * 64), ("file_sha256", "b" * 63),
                 ("local_fingerprint", None), ("imported_at", "yesterday")):
        try:
            siteopen.source_record(**dict(good, **{k: v}))
            check(f"{k}={v!r} refused", False)
        except siteopen.Refusal:
            check(f"{k}={v!r} refused", True)

    print("import (needs base data)")
    if firstrun.needed():
        skipped.append("import, broken file, source.json, Copy, look-up")
        print("  SKIP  the import parts: no base data for this game version here (made from the game files on the "
              "editor's first start); CI runs them")
    else:
        FS.clear()
        for sample in ("broken-encrypted", "broken-level-unknown-field", "broken-nested-name"):
            data = (SAMPLES / f"{sample}.scrapworld").read_bytes()
            serve(sample, 1, data)
            code, r = post("/api/site/open", {"slug": sample, "version": 1})
            check(f"the broken sample {sample} (right hash): an error saying why", code == 400
                  and r["error"].startswith("Not imported: "), (code, r))
        check("  nothing written, nothing kept", level_folders() == [] and siteopen.PENDING == {}, level_folders())
        FS.clear()
        other = (REPO / "levels" / "examples" / "blank-map.scrapworld").read_bytes()
        serve("lying", 1, WORLD, meta=describe("lying", 1, WORLD, content_hash=_content_hash(other)))
        code, r = post("/api/site/open", {"slug": "lying", "version": 1})
        check("a file whose content hash is not the stated one: an error", code == 502 and "not the level" in r["error"],
              (code, r))

        FS.clear()
        meta = serve("four-piles", 2, WORLD, meta=describe("four-piles", 2, WORLD, title="<script>alert(1)</script>",
                                                             stated_counts={"pieces": 200, "added_cranes": 0}))
        code, r = post("/api/site/open", {"link": f"{O}/levels/four-piles/versions/2"})
        check("a good level: fetched and checked", code == 200 and r["ok"] is True and isinstance(r["id"], str), (code, r))
        check("  the import window's fields, as Import world gives them",
              set(r) >= {"world", "counts", "warnings", "name", "preview", "site"} and r["preview"].startswith("data:image/png;base64,")
              and r["name"] == "four-piles", sorted(r))
        check("  the site's description as plain values", r["site"]["title"] == "<script>alert(1)</script>"
              and r["site"]["maker"] == "ExampleMaker" and r["site"]["number"] == 2 and r["site"]["licence"] == "CC-BY-4.0"
              and r["site"]["stated_counts"] == {"pieces": 200, "added_cranes": 0}
              and r["site"]["page_url"] == f"{O}/levels/four-piles/versions/2", r["site"])
        check("  nothing written before Import", level_folders() == [], level_folders())
        pid = r["id"]
        code, r2 = post("/api/site/import", {"id": "nope", "name": "x"})
        check("Import with an unknown id: refused", code == 410 and r2["error"] == siteopen.GONE, (code, r2))
        code, r2 = post("/api/site/import", {"id": pid, "name": "from-site"})
        check("Import writes the level", code == 200 and r2["name"] == "from-site"
              and (LEVELS / "from-site" / "level.json").exists(), (code, r2))
        d = LEVELS / "from-site"
        sj = json.loads((d / "source.json").read_text(encoding="utf-8"))
        want = {"site_url": FS.origin, "slug": "four-piles", "number": 2, "content_hash": meta["content_hash"],
                "file_sha256": meta["file_sha256"], "imported_at": sj.get("imported_at"),
                "local_fingerprint": server.source_fingerprint(d)}
        check("  source.json exact", sj == want and list(sj) == list(siteopen.SOURCE_FIELDS), sj)
        check("  imported_at is a UTC time", bool(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", sj["imported_at"])), sj)
        check("  the reply names the same record", r2["source"] == sj, r2)
        code, r3 = post("/api/site/import", {"id": pid, "name": "again"})
        check("  the same id cannot import twice", code == 410 and not (LEVELS / "again").exists(), (code, r3))
        code, r3 = get("/api/levels/from-site/source")
        check("GET /api/levels/<name>/source gives it", code == 200 and r3.get_json()["source"] == sj, r3.get_json())
        code, r3 = post("/api/levels/from-site/copy", {"to": "from-site-copy"})
        check("Copy keeps source.json", code == 200 and (LEVELS / "from-site-copy" / "source.json").read_bytes()
              == (d / "source.json").read_bytes(), (code, r3))

        FS.clear()
        serve("four-piles", 2, WORLD)
        code, r = post("/api/site/open", {"slug": "four-piles", "version": 2})
        code, r2 = post("/api/site/import", {"id": r["id"], "name": "from-site"})
        check("a second import of the same name gets a free name, never replaces", code == 200
              and r2["name"] == "from-site-2" and json.loads((d / "source.json").read_text()) == sj, r2)

        print("a format 3 level (a painted physics area) through the player page: PLAY, then Edit this level")
        FS.clear()
        C3 = (REPO / "levels" / "examples" / "compass-test.scrapworld").read_bytes()
        area_file = server.compose.PHYSICS_AREA_FILE

        def painted(p):
            a = np.fromfile(p, "<f4") if p.exists() else np.zeros(0, "<f4")
            return int((a >= 0.5).sum())
        m3 = serve("compass-three", 1, C3, meta=describe("compass-three", 1, C3, world_format=3))
        code, r = post("/api/play/site/play", {"slug": "compass-three", "number": 1})
        p3 = LEVELS / (r.get("name") or "-")
        check("PLAY on a format 3 level: imported with its painted area (456 m2, as the file holds)",
              code == 200 and r["ok"] and painted(p3 / area_file) == 456, (code, r))
        check("  the level on this PC is the site's version (its export has the site's content hash)",
              siteopen.level_hash(server.site_host(), p3) == m3["content_hash"])
        code, r = post("/api/play/edit", {"level": p3.name})
        e3 = LEVELS / (r.get("name") or "-")
        check("  Edit this level: a copy with the same painted area, byte for byte", code == 200 and r["copied"]
              and (e3 / area_file).read_bytes() == (p3 / area_file).read_bytes(), (code, r))
        check("  and its export is still the site's version (the area is not dropped or doubled)",
              siteopen.level_hash(server.site_host(), e3) == m3["content_hash"])

        print("Fetch and open: the page's two calls (fetch, then import under site_name)")
        gb = json.loads(__import__("zipfile").ZipFile(io.BytesIO(WORLD)).read("world.json"))["game_build"]
        real_lb = server.local_build
        server.local_build = lambda: dict(gb)            # the installed game is the file's: no build warning
        try:
            FS.clear()
            fits = {"pieces": 200, "unplaced_objects": 138}             # the file's own counts
            calm = serve("calm", 1, WORLD, meta=describe("calm", 1, WORLD, title="Four Piles Calm", stated_counts=fits))
            code, r = post("/api/site/open", {"slug": "calm", "version": 1})
            check("a clean level: no reason for attention, imported under the site's title", code == 200
                  and r["warnings"] == [] and r["attention"] == [] and r["site_name"] == "Four-Piles-Calm", (code, r.get("attention"), r.get("warnings")))
            check("  nothing written by the fetch", not (LEVELS / "Four-Piles-Calm").exists())
            code, r2 = post("/api/site/import", {"id": r["id"], "name": r["site_name"]})
            d2 = LEVELS / "Four-Piles-Calm"
            sj2 = json.loads((d2 / "source.json").read_text(encoding="utf-8")) if (d2 / "source.json").exists() else None
            check("  the import writes it with its source record", code == 200 and r2["name"] == "Four-Piles-Calm"
                  and r2["warnings"] == [] and sj2 == r2["source"] and sj2["slug"] == "calm" and sj2["number"] == 1
                  and sj2["content_hash"] == calm["content_hash"] and sj2["site_url"] == FS.origin, (code, r2, sj2))
            FS.clear()
            serve("calm", 1, WORLD, meta=describe("calm", 1, WORLD, title="Four Piles Calm", stated_counts=fits))
            code, r = post("/api/site/open", {"slug": "calm", "version": 1})
            check("  the same title again: a free name, as the import window's suggestion", r["site_name"] == "Four-Piles-Calm-2"
                  and r["attention"] == [], r.get("site_name"))
            for label, over, lb, want, data in (
                    ("stated counts that differ from the file", {"stated_counts": {"pieces": 201}}, gb, ["stated_counts"], WORLD),
                    ("a newer version on the site", {"current_number": 4}, gb, ["newer_version"], WORLD),
                    ("a different game build", {}, {k: "0" * 64 for k in gb}, ["warnings"], KEEPS),
                    ("the local game build unknown", {}, {}, ["warnings"], KEEPS),
                    ("a blank map on a different game build (issue 18)", {}, {k: "0" * 64 for k in gb}, [], WORLD),
                    ("a blank map, the local game build unknown (issue 18)", {}, {}, [], WORLD)):
                server.local_build = lambda lb=lb: dict(lb)
                FS.clear()
                serve("busy", 1, data, meta=describe("busy", 1, data, **dict({"stated_counts": fits}, **over)))
                code, r = post("/api/site/open", {"slug": "busy", "version": 1})
                check(f"{label}: " + (f"the import window (attention {want})" if want else "no reason for attention"),
                      code == 200 and r["attention"] == want, (code, r.get("attention")))
            check("  none of these fetches wrote a level", not (LEVELS / "busy").exists() and not (LEVELS / "Four-Piles-Calm-2").exists())
        finally:
            server.local_build = real_lb

        print("import: the record failing, and one import per fetched id")
        FS.clear()
        serve("four-piles", 2, WORLD)
        code, r = post("/api/site/open", {"slug": "four-piles", "version": 2})
        real_fp = server.source_fingerprint

        def no_fp(_d):
            raise PermissionError(13, "Permission denied")
        server.source_fingerprint = no_fp
        try:
            code, r2 = post("/api/site/import", {"id": r["id"], "name": "no-record"})
        finally:
            server.source_fingerprint = real_fp
        check("the level imported but source.json not written: success, with a warning", code == 200
              and r2["name"] == "no-record" and r2["source"] is None and (LEVELS / "no-record" / "level.json").exists()
              and not (LEVELS / "no-record" / "source.json").exists()
              and any("could not record where it came from" in w for w in r2["warnings"]), (code, r2))
        code, r3 = post("/api/site/import", {"id": r["id"], "name": "no-record-again"})
        check("  and it is not imported a second time", code == 410 and not (LEVELS / "no-record-again").exists(), r3)

        FS.clear()
        serve("four-piles", 2, WORLD)
        code, r = post("/api/site/open", {"slug": "four-piles", "version": 2})
        h0 = server.site_host()
        gate, inside, results = threading.Event(), threading.Event(), {}

        def slow_import(res, wanted):
            inside.set()
            gate.wait(5)
            return h0.import_level(res, wanted)
        slow = siteopen.Host(h0.read, slow_import, h0.level_dir, h0.fingerprint, h0.base, h0.local_build)

        def first():
            with server.app.app_context():
                results["first"] = siteopen.import_fetched(slow, r["id"], "twice-a")
        t = threading.Thread(target=first)
        t.start()
        inside.wait(5)
        try:
            with server.app.app_context():
                siteopen.import_fetched(h0, r["id"], "twice-b")
            results["second"] = "imported"
        except siteopen.Refusal as e:
            results["second"] = e.status
        gate.set()
        t.join(10)
        check("two imports of one fetched id at once: one imports, the other is told it is gone",
              results.get("second") == 410 and results.get("first", ("",))[0] == "twice-a"
              and not (LEVELS / "twice-b").exists(), results)

        FS.clear()
        serve("four-piles", 2, WORLD)
        code, r = post("/api/site/open", {"slug": "four-piles", "version": 2})

        def failing(res, wanted):
            raise RuntimeError("disk full")
        try:
            with server.app.app_context():
                siteopen.import_fetched(siteopen.Host(h0.read, failing, h0.level_dir, h0.fingerprint, h0.base,
                                                      h0.local_build), r["id"], "fails")
        except RuntimeError:
            pass
        code, r2 = post("/api/site/import", {"id": r["id"], "name": "after-fail"})
        check("an import that failed before writing can be tried again", code == 200 and r2["name"] == "after-fail",
              (code, r2))

        print("look this level up on the site")
        with contextlib.redirect_stderr(io.StringIO()):
            rr = web.post("/api/world/import?name=dl", base_url=OWN, data=WORLD,
                          headers={"Origin": OWN, "Content-Type": "application/octet-stream"})
        check("a downloaded file imported with Import world", rr.status_code == 200 and not (LEVELS / "dl" / "source.json").exists(),
              rr.get_json())
        code, r = get("/api/levels/dl/source")
        check("  has no source.json", r.get_json()["source"] is None)
        h = siteopen.level_hash(server.site_host(), LEVELS / "dl")
        check("  its content hash is the file's", h == _content_hash(WORLD), h)
        FS.clear()
        FS.push("GET", f"versions/by-hash/{h}", error(404, "version_not_found", "No version has this content."))
        code, r = post("/api/site/lookup", {"level": "dl"})
        check("no match: said, nothing written", code == 200 and r["found"] is False
              and not (LEVELS / "dl" / "source.json").exists(), (code, r))
        FS.clear()
        found = describe("four-piles", 1, WORLD)
        FS.push("GET", f"versions/by-hash/{h}", Reply(200, found))
        code, r = post("/api/site/lookup", {"level": "dl"})
        sj = json.loads((LEVELS / "dl" / "source.json").read_text())
        check("a match writes source.json", code == 200 and r["found"] is True and sj == {
            "site_url": FS.origin, "slug": "four-piles", "number": 1, "content_hash": h,
            "file_sha256": found["file_sha256"], "imported_at": sj["imported_at"],
            "local_fingerprint": server.source_fingerprint(LEVELS / "dl")}, (code, r, sj))
        check("  the call was GET versions/by-hash with the level's hash", [c.path for c in FS.requests if "by-hash" in c.path]
              == [fakesite.PREFIX + f"versions/by-hash/{h}"], FS.requests)
        code, r = post("/api/site/lookup", {"level": "dl"})
        check("a level with source.json is not looked up again", code == 409, (code, r))
        with contextlib.redirect_stderr(io.StringIO()):
            web.post("/api/world/import?name=dl2", base_url=OWN, data=WORLD,
                     headers={"Origin": OWN, "Content-Type": "application/octet-stream"})
        FS.clear()
        FS.push("GET", f"versions/by-hash/{h}", Reply(200, describe("four-piles", 1, WORLD, content_hash="d" * 64)))
        code, r = post("/api/site/lookup", {"level": "dl2"})
        check("an answer for another hash: refused, nothing written", code == 502
              and not (LEVELS / "dl2" / "source.json").exists(), (code, r))
finally:
    FS.stop()

check("nothing tried to reach another computer", fakesite.BLOCKED == [], fakesite.BLOCKED)
print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else "")
      + (f"; skipped: {', '.join(skipped)}" if skipped else ""))
sys.exit(1 if failures else 0)
