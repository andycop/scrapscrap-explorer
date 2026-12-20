# SPDX-License-Identifier: GPL-3.0-or-later
"""The site window's local routes (server.py /api/site/status, /api/site/check, /api/site/settings; sitelink.py)
against a fake site on 127.0.0.1 (fakesite.py), through Flask's test client: the status never holds the token, a too
old editor has its site actions off and keeps its pairing, the editor asks the site once at each start unless
check_for_updates was switched off (on by default, a stored choice respected, nothing repeated by a timer), and the
Check now button works. Temporary settings and pairing folder; a guard fails the run if anything tries to reach an address that is not this computer.

Run: python -I editor/tests/test_site_routes.py
"""
import contextlib
import io
import json
import os
import sys
import threading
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
os.environ.pop("SCRAPEDIT_NO_START_CHECK", None)      # needs.py sets it for every test; this one tests the check at
#                                                       start, against the stand-in site on this computer only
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
    print("the setting by default")
    st0 = sitelink.load_state()
    check("check_for_updates is on by default, and not marked as chosen",
          st0["check_for_updates"] is True and st0["check_chosen"] is False, st0)
    check("  reading it writes nothing", not PAIRING.exists())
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
    def stored():
        return json.loads((PAIRING / "site-check.json").read_text(encoding="utf-8"))

    def start():
        """A restart and its check at start: (thread or None, site calls made by it)."""
        restart()
        k = len(calls())
        th = sitelink.at_start()
        if th:
            th.join(30)
        return th, calls()[k:]

    check("a check stored before the setting was ever chosen leaves the setting out of the file",
          "check_for_updates" not in stored() and sitelink.load_state()["check_for_updates"] is True, stored())
    print("the check at start")
    FS.push("GET", "info", Reply(200, cur))
    th, made = start()
    check("never chosen (the default): one call at start, GET info", th is not None and len(made) == 1
          and made[0].method == "GET" and made[0].path.startswith(fakesite.PREFIX + "info"), made)
    check("  stored as a start check, the setting still not written",
          sitelink.load_state()["last_check"]["auto"] is True and "check_for_updates" not in stored(), stored())
    k = len(calls())
    check("  asked again in the same run: no second check", sitelink.at_start() is None and sitelink.at_start() is None
          and len(calls()) == k)
    sitelink.now = lambda: REAL_NOW + 100 * 3600
    time.sleep(1.5)
    check("  nothing left running and no timer set: no call later in the run, however long it lasts",
          len(calls()) == k and not any(isinstance(t, threading.Timer) or t.name == "site-start-check"
                                        for t in threading.enumerate()), threading.enumerate())
    sitelink.now = lambda: REAL_NOW
    for i in range(3):
        th, made = start()
        check(f"  restart {i + 1} the same day: one call each start", th is not None and len(made) == 1, made)
    os.environ["SCRAPEDIT_NO_START_CHECK"] = "1"
    th, made = start()
    check("with SCRAPEDIT_NO_START_CHECK set: no call at start", th is None and made == [], made)
    del os.environ["SCRAPEDIT_NO_START_CHECK"]
    FS.push("GET", "info", edge(503), edge(503), edge(503))
    th, made = start()
    check("a start check the site does not answer is noted, and nothing is raised", th is not None and made
          and sitelink.load_state()["last_check"]["result"] == "not_answering", sitelink.load_state())
    th, made = start()
    check("  the next start asks again", th is not None and len(made) == 1, made)

    print("switching it off and on")
    n = len(calls())
    code, st = post("/api/site/settings", {"check_for_updates": False})
    check("switching it off is stored as the choice and makes no site call", code == 200
          and st["check_for_updates"] is False and len(calls()) == n and stored()["check_for_updates"] is False,
          (code, st, stored()))
    th, made = start()
    check("switched off: no call at start", th is None and made == [], made)
    sitelink.now = lambda: REAL_NOW + 100 * 3600
    th, made = start()
    check("  nor days later", th is None and made == [], made)
    sitelink.now = lambda: REAL_NOW
    FS.push("GET", "info", Reply(200, cur))
    code, st = post("/api/site/check", {"force": True})
    check("  Check now still works, and leaves the choice as it was", code == 200 and st["check"]["result"] == "ok"
          and st["check_for_updates"] is False and stored()["check_for_updates"] is False, (code, st))
    code, st = post("/api/site/settings", {"check_for_updates": True})
    check("switching it on is stored and makes no site call", code == 200 and st["check_for_updates"] is True
          and stored()["check_for_updates"] is True and sitelink.load_state()["check_chosen"] is True, (code, st))
    th, made = start()
    check("  one call at the next start", th is not None and len(made) == 1, made)

    print("a settings file of an earlier version")
    f = PAIRING / "site-check.json"
    kept = f.read_text(encoding="utf-8")
    old = dict(stored(), check_for_updates=False)        # those versions wrote false whenever they stored a check
    f.write_text(json.dumps(old), encoding="utf-8")
    th, made = start()
    check("stored off: respected, no call at start", th is None and made == []
          and sitelink.load_state()["check_for_updates"] is False, made)
    code, st = post("/api/site/check", {"force": False})
    check("  and a later write keeps it off", stored()["check_for_updates"] is False, stored())
    f.write_text(json.dumps(dict(old, check_for_updates=True)), encoding="utf-8")
    th, made = start()
    check("stored on: one call at start", th is not None and len(made) == 1, made)
    f.write_text("not json {", encoding="utf-8")
    check("a file that cannot be read: the default, on", sitelink.load_state()["check_for_updates"] is True
          and sitelink.load_state()["check_chosen"] is False)
    f.unlink()
    check("no file: the default, on", sitelink.load_state()["check_for_updates"] is True)
    f.write_text(kept, encoding="utf-8")
    m = len(calls())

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
    check("the Site menu's item for the site window reads Pair to the level site, and The level site once paired",
          'data-cmd="site" title="Pair this editor to the level site; also its address, the version check and a link to the site">Pair to the level site</button>' in page
          and 'const text = st.paired ? "The level site" : "Pair to the level site";' in js and "finally { pair.close(); siteMenuItem(); }" in js)

    print("the version line (what the player page, the SITE menu and the site window show)")
    import release

    def line():
        return get("/api/site/status")[1]["version_line"]

    f.unlink()
    restart()
    n = len(calls())
    vl = line()
    check("an editor that was not launched and has nothing stored: not checked, and no claim of a check",
          vl == {"state": "not_checked", "editor_version": release.RELEASE, "latest_version": "", "message": "",
                 "download_page_url": "", "retry_at_start": True}, vl)
    post("/api/site/settings", {"check_for_updates": False})
    th, made = start()
    vl = line()
    check("the check at start switched off: off, nothing sent", th is None and made == [] and vl["state"] == "off"
          and vl["retry_at_start"] is False, vl)
    post("/api/site/settings", {"check_for_updates": True})
    vl = line()
    check("  switched on after that start: not checked (the line does not say off any more, nor that a check ran)",
          vl["state"] == "not_checked" and vl["retry_at_start"] is True, vl)
    os.environ["SCRAPEDIT_NO_START_CHECK"] = "1"
    th, made = start()
    vl = line()
    check("SCRAPEDIT_NO_START_CHECK set: not checked, not off (the window's setting is on), no retry promised",
          th is None and vl["state"] == "not_checked" and vl["retry_at_start"] is False, vl)
    del os.environ["SCRAPEDIT_NO_START_CHECK"]
    FS.push("GET", "info", Reply(200, cur, delay=1.5))
    restart()
    th = sitelink.at_start()
    vl = line()
    check("while the check at start is asking: checking", th is not None and vl["state"] == "checking", vl)
    th.join(30)
    vl = line()
    check("  its answer, the latest editor: current", vl["state"] == "current"
          and vl["editor_version"] == release.RELEASE and vl["latest_version"] == "", vl)
    th, made = start()                                   # the fake site's own answer: 1.3.0 is available
    vl = line()
    check("a newer editor: update, with its version and the download page on the configured site",
          len(made) == 1 and vl["state"] == "update" and vl["latest_version"] == "1.3.0"
          and vl["download_page_url"] == FS.origin + "/", vl)
    FS.push("GET", "info", edge(503), edge(503), edge(503))
    th, made = start()
    vl = line()
    check("  the next start's check not answered: the newer editor the site named earlier is still offered",
          sitelink.load_state()["last_check"]["result"] == "not_answering" and vl["state"] == "update"
          and vl["latest_version"] == "1.3.0", vl)
    real_release = release.RELEASE
    release.RELEASE = "1.3.0"
    try:
        restart()
        vl = line()
        check("  an editor updated since then to the version the site named does not offer itself",
              vl["state"] == "not_checked" and vl["editor_version"] == "1.3.0", vl)
    finally:
        release.RELEASE = real_release
    FS.push("GET", "info", Reply(200, cur))
    th, made = start()
    FS.push("GET", "info", edge(503), edge(503), edge(503))
    th, made = start()
    vl = line()
    check("a check at start the site did not answer, after an earlier 'current': no answer, tried again at the next "
          "start, and no claim to be up to date", vl["state"] == "no_answer" and vl["retry_at_start"] is True
          and vl["latest_version"] == "", vl)
    restart()
    vl = line()
    check("  an earlier run's answer is never passed off as this run's check", vl["state"] == "not_checked", vl)
    code, st = post("/api/site/check", {"force": True})  # Check now (the fake site's own answer again)
    FS.push("GET", "info", Reply(200, cur))
    code, st = post("/api/site/check", {"force": True})
    check("Check now answered: current, in the reply itself", st["version_line"]["state"] == "current", st["version_line"])
    FS.push("GET", "info", Reply(200, fakesite.example("info.too-old.response")))
    th, made = start()
    vl = line()
    check("too old for the site: too_old with the site's message and the download page", vl["state"] == "too_old"
          and vl["message"] == sitelink.load_state()["version"]["message"] and vl["message"]
          and vl["download_page_url"].startswith(FS.origin + "/"), vl)
    restart()
    check("  also after a restart (the site's features stay off)", line()["state"] == "too_old")
    FS.push("GET", "info", Reply(200, cur))
    th, made = start()
    check("  a later current answer: current", line()["state"] == "current", line())
    restart()
    sitelink._mem["client"] = sc.Client(site_url="http://example.org", store=sitetoken.TokenStore(PAIRING),
                                        pacer=sc.Pacer(gap=0), sleep=lambda s: None)
    code, st = post("/api/site/check", {"force": True})
    vl = st["version_line"]
    check("a check this editor refused to send (a site address it does not accept): not sent, with the reason",
          st["check"]["result"] == "refused" and vl["state"] == "not_sent" and vl["message"] == st["check"]["message"]
          and vl["message"], (st["check"], vl))
    check("none of these reads asked the site: only the checks did", fakesite.BLOCKED == [], fakesite.BLOCKED)
    vjs = (EDITOR / "static" / "js" / "versionline.js").read_text(encoding="utf-8")
    check("the page's words cover every state the server gives, in one module",
          all(f'case "{k}"' in vjs for k in ("too_old", "update", "current", "checking", "no_answer", "not_sent", "off"))
          and "not_checked" in vjs and "setInterval" not in vjs)
    users = sorted(p.name for p in (EDITOR / "static" / "js").rglob("*.js")
                   if "versionline.js" in p.read_text(encoding="utf-8") and p.name != "versionline.js")
    check("  used by the player page and the editor's site window and menu", users == ["main.js", "site.js"]
          and "versionline.js" in (EDITOR / "static" / "js" / "play" / "main.js").read_text(encoding="utf-8"), users)
    restart()
    f.write_text(kept, encoding="utf-8")
    m = len(calls())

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
