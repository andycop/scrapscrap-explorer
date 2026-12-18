# SPDX-License-Identifier: GPL-3.0-or-later
"""The site window's local routes (server.py /api/site/status, /api/site/check, /api/site/settings; sitelink.py)
against a fake site on 127.0.0.1 (fakesite.py), through Flask's test client: the status never holds the token, a too
old editor has its site actions off and keeps its pairing, the editor calls the site at start only when
check_for_updates is on and then at most once per 24 hours across restarts, and the Check now button works. Temporary
settings and pairing folder; a guard fails the run if anything tries to reach an address that is not this computer.

Run: python -I editor/tests/test_site_routes.py
"""
import contextlib
import io
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
import fakesite  # noqa: E402
from fakesite import FakeSite, Reply, edge  # noqa: E402

fakesite.guard_network()
EDITOR = Path(__file__).resolve().parents[1]
ROOT = needs.temp_root("scrapedit-site-routes-test-")
FS = FakeSite()
PAIRING = ROOT / "pairing"
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"),
                               levels_dir=str(ROOT / "levels"), install_log=str(ROOT / "install_log.json"),
                               base_cache_dir=str(ROOT / "base"), tools_dir=str(ROOT / "tools"),
                               site_url=FS.origin)), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(PAIRING)
sys.path.insert(0, str(EDITOR))
import server  # noqa: E402
import sitelink  # noqa: E402
import siteclient as sc  # noqa: E402
import sitetoken  # noqa: E402

PORT = 8857
server.PORT = PORT
OWN = f"http://127.0.0.1:{PORT}"
SECRET = "swt1_" + "R0ut3s" * 7 + "q"
TOKEN_ID = "tok_routes_0001"
failures, passed = [], 0
REPLIES = []          # every reply text, for the token search at the end


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


web = server.app.test_client()


def get(path):
    r = web.get(path, base_url=OWN)
    REPLIES.append(r.get_data(as_text=True))
    return r.status_code, r.get_json(silent=True)


def post(path, body):
    r = web.post(path, base_url=OWN, data=json.dumps(body), headers={"Origin": OWN, "Content-Type": "application/json"})
    REPLIES.append(r.get_data(as_text=True))
    return r.status_code, r.get_json(silent=True)


def restart():
    """What a restart of the editor leaves: nothing in memory, only the stored files. The new client calls without
    waits (no spacing, no backoff sleeps), so the test runs fast."""
    sitelink.forget()
    sitelink._mem["client"] = sc.Client(site_url=FS.origin, store=sitetoken.TokenStore(PAIRING),
                                        pacer=sc.Pacer(gap=0), sleep=lambda s: None)


def calls():
    return [r for r in FS.history if r.path.startswith(fakesite.PREFIX)]


REAL_NOW = time.time()
sitelink.now = lambda: REAL_NOW
restart()

try:
    print("nothing at start by default")
    check("check_for_updates is off by default", sitelink.load_state()["check_for_updates"] is False)
    check("a start makes no site call", sitelink.at_start() is None and calls() == [], calls())
    code, st = get("/api/site/status")
    check("GET /api/site/status answers", code == 200 and st["ok"] is True, (code, st))
    check("  and makes no site call", calls() == [], calls())
    check("  the site address is the configured one", st["site_url"] == FS.origin, st)
    check("  not paired, nothing checked yet", st["paired"] is False and st["version"] is None
          and st["last_check"] is None, st)
    check("  Visit the site carries the editor's own address",
          st["visit_url"] == f"{FS.origin}/?editor=http%3A%2F%2F127.0.0.1%3A{PORT}", st["visit_url"])
    check("  site actions on", st["site_actions"] is True and st["too_old"] is False, st)
    check("  no state file written by reading", not (PAIRING / sitelink.STATE_FILE).exists())

    print("the token never leaves")
    sitetoken.TokenStore(PAIRING).save(sitetoken.Pairing(
        site_url=FS.origin, token=sitetoken.Token(SECRET), token_id=TOKEN_ID, member_id="m_routes",
        display_name="Tester", scopes=("share", "play"), paired_at="2026-12-15T10:00:00Z"))
    code, st = get("/api/site/status")
    check("paired status shows the name, scopes and time", st["paired"] is True and st["display_name"] == "Tester"
          and st["scopes"] == ["share", "play"] and st["paired_at"] == "2026-12-15T10:00:00Z", st)
    check("  and never the token or its id", SECRET not in json.dumps(st) and "swt1_" not in json.dumps(st)
          and TOKEN_ID not in json.dumps(st), st)

    print("Check now")
    code, st = post("/api/site/check", {"force": True})
    c = calls()
    check("a pressed check calls GET info once", code == 200 and len(c) == 1 and c[0].method == "GET"
          and c[0].path == fakesite.PREFIX + "info", (code, c))
    check("  without the token", "authorization" not in c[0].headers, c[0].headers)
    check("  the answer is shown: an update is available", st["check"]["result"] == "ok"
          and st["check"]["cached"] is False and st["version"]["status"] == "update_available"
          and st["version"]["latest_version"] == "1.3.0", st)
    check("  the download page is on the configured site (the example names another address, so the site's own)",
          st["version"]["download_page_url"] == FS.origin + "/", st["version"])
    stored = json.loads((PAIRING / sitelink.STATE_FILE).read_text())
    check("  the result and its time are stored", stored["version"]["status"] == "update_available"
          and stored["last_check"]["result"] == "ok" and stored["last_check"]["auto"] is False, stored)
    code, st = post("/api/site/check", {})
    check("a check without force within 24 hours reuses the answer (no call)", len(calls()) == 1
          and st["check"]["cached"] is True and st["version"]["status"] == "update_available", (calls(), st))
    restart()
    code, st = post("/api/site/check", {})
    check("  also after a restart", len(calls()) == 1 and st["check"]["cached"] is True, (calls(), st))
    cur = fakesite.example("info.response")
    cur["editor"].update(status="current", message="You have the latest editor.",
                         download_page_url=FS.origin + "/editor")
    FS.push("GET", "info", Reply(200, cur))
    code, st = post("/api/site/check", {"force": True})
    check("a pressed check always asks the site", len(calls()) == 2 and st["version"]["status"] == "current", st)
    check("  a download page on the site is kept", st["version"]["download_page_url"] == FS.origin + "/editor", st)
    FS.push("GET", "info", edge(200), edge(403), edge(200))
    code, st = post("/api/site/check", {"force": True})
    check("a check the site does not answer says so in the reply", code == 200
          and st["check"]["result"] == "not_answering" and st["check"]["message"] == sc.NOT_ANSWERING, st)
    check("  and keeps the last answer", st["version"]["status"] == "current", st)
    check("  the pairing is kept", st["paired"] is True and sitetoken.TokenStore(PAIRING).load() is not None)

    print("too old")
    FS.push("GET", "info", Reply(200, fakesite.example("info.too-old.response")))
    code, st = post("/api/site/check", {"force": True})
    check("status too_old turns the site actions off", st["too_old"] is True and st["site_actions"] is False
          and st["version"]["status"] == "too_old", st)
    check("  and keeps the pairing", st["paired"] is True and sitetoken.TokenStore(PAIRING).load() is not None, st)
    restart()
    code, st = get("/api/site/status")
    check("  still off after a restart (stored), pairing kept", st["too_old"] is True and st["site_actions"] is False
          and st["paired"] is True, st)
    FS.push("GET", "info", Reply(426, fakesite.example("editor-too-old.error")))
    restart()
    code, st = post("/api/site/check", {"force": True})
    check("a 426 editor_too_old answer counts the same", st["check"]["result"] == "too_old"
          and st["too_old"] is True and st["site_actions"] is False and st["paired"] is True, st)
    FS.push("GET", "info", Reply(200, cur))
    code, st = post("/api/site/check", {"force": True})
    restart()
    code, st = get("/api/site/status")
    check("a later current answer turns them on again", st["too_old"] is False and st["site_actions"] is True, st)

    print("check_for_updates")
    code, st = post("/api/site/settings", {"check_for_updates": "yes"})
    check("a setting that is not true or false is refused with a message", code == 400 and "true or false" in st["error"],
          (code, st))
    n = len(calls())
    code, st = post("/api/site/settings", {"check_for_updates": True})
    check("switching it on is stored and makes no site call", code == 200 and st["check_for_updates"] is True
          and len(calls()) == n and sitelink.load_state()["check_for_updates"] is True, (code, st))
    restart()
    check("on, with an answer less than 24 hours old: no call at start", sitelink.at_start() is None
          and len(calls()) == n)
    sitelink.now = lambda: REAL_NOW + 25 * 3600
    restart()
    th = sitelink.at_start()
    if th:
        th.join(30)
    check("on, 25 hours later: one call at start", th is not None and len(calls()) == n + 1, calls()[n:])
    check("  stored as a start check", sitelink.load_state()["last_check"]["auto"] is True)
    for i in range(3):
        restart()
        check(f"  restart {i + 1} within the day: no call", sitelink.at_start() is None and len(calls()) == n + 1)
    sitelink.now = lambda: REAL_NOW + 50 * 3600
    FS.push("GET", "info", edge(503), edge(503), edge(503))
    restart()
    th = sitelink.at_start()
    if th:
        th.join(30)
    m = len(calls())
    check("a start check the site does not answer", th is not None and m > n + 1
          and sitelink.load_state()["last_check"]["result"] == "not_answering", sitelink.load_state())
    restart()
    check("  still counts: no call at the next start that day", sitelink.at_start() is None and len(calls()) == m)
    code, st = post("/api/site/settings", {"check_for_updates": False})
    sitelink.now = lambda: REAL_NOW + 100 * 3600
    restart()
    check("switched off again: no call at start even days later", sitelink.at_start() is None and len(calls()) == m)

    print("a check while another is asking the site")
    sitelink._check_lock.acquire()
    try:
        t0 = time.monotonic()
        code, st = post("/api/site/check", {"force": True})
    finally:
        sitelink._check_lock.release()
    check("Check now while a check is running: answered at once that the editor is already asking, no call",
          code == 200 and st["check"]["result"] == "busy" and "already asking" in st["check"]["message"]
          and time.monotonic() - t0 < 1 and len(calls()) == m, (code, st.get("check")))
    js = (EDITOR / "static" / "js" / "site.js").read_text(encoding="utf-8")
    check("  the window shows that message", 'st.check.result === "busy") showErr(st.check.message)' in js)
    page = (EDITOR / "static" / "index.html").read_text(encoding="utf-8")
    check("the Site menu's first item reads Pair to the level site, and The level site once paired",
          'data-cmd="site" title="Pair this editor to the level site; also its address, the version check and a link to the site">Pair to the level site</button>' in page
          and 'const text = paired ? "The level site" : "Pair to the level site";' in js and "finally { pair.close(); siteMenuItem(); }" in js)

    print("a body that is not a JSON object")
    for path in ("/api/site/open", "/api/site/import", "/api/site/lookup", "/api/site/check", "/api/site/settings",
                 "/api/site/pair", "/api/site/share/prepare", "/api/site/share/confirm", "/api/site/share/check",
                 "/api/site/share/discard"):
        for body in ([1, 2], "text", 3):
            code, r = post(path, body)
            check(f"POST {path} with {json.dumps(body)}: 400 with a message", code == 400 and r["ok"] is False
                  and "JSON object" in r["error"], (code, r))
    check("  none of them called the site", len(calls()) == m, calls()[m:])

    print("local guard")
    said = io.StringIO()
    with contextlib.redirect_stderr(said):              # the server logs each refusal on stderr
        r1 = web.post("/api/site/check", base_url=OWN, data="{}",
                      headers={"Content-Type": "application/json", "Origin": "https://evil.example"})
        r2 = web.get("/api/site/status", base_url=f"http://evil.example:{PORT}")
    check("a check from another site's page is refused and makes no call", r1.status_code == 403 and len(calls()) == m)
    check("the status at another host name is refused", r2.status_code == 421)
    check("  both refusals logged", said.getvalue().count("refused a request") == 2, said.getvalue())
finally:
    FS.stop()

text = "\n".join(REPLIES)
check("no reply ever held the token or its id", SECRET not in text and TOKEN_ID not in text)
check("nothing tried to reach another computer", fakesite.BLOCKED == [], fakesite.BLOCKED)

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
