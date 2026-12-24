# SPDX-License-Identifier: GPL-3.0-or-later
"""Pairing and unpairing (server.py /api/site/pair and /api/site/unpair; sitepair.py) against a fake site on 127.0.0.1
(fakesite.py), through Flask's test client: the code screen, the poll thread run by the local server (pending, then
the token stored and only the name shown; refused, expired and unknown codes; slow_down; edge replies and a site that
is not answering while polling; the code's expiry), cancelling it (closing the window, a new start, the server
stopping), the race between a finishing poll and a cancel or an unpair, and unpair with the site answering or not.
The device code and the token never reach the page or a log line. All waits are made short (sitepair.SCALE and a fake
site that asks for short intervals). Temporary settings and pairing folder; a guard fails the run if anything tries
to reach an address that is not this computer.

Run: python -I editor/tests/test_pairing.py
"""
import contextlib
import io
import json
import logging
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
ROOT = needs.temp_root("scrapedit-pairing-test-")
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
import sitepair  # noqa: E402
import siteclient as sc  # noqa: E402
import sitetoken  # noqa: E402

PORT = 8858
server.PORT = PORT
OWN = f"http://127.0.0.1:{PORT}"
sitepair.SCALE = 0.01                    # 1 s of the site's intervals and expiry is 10 ms here
START = fakesite.example("device-start.response")
DEVICE_CODE = START["device_code"]
SITE_TOKEN = fakesite.example("device-token.response")["access_token"]
OLD_SECRET = "swt1_" + "Pa1r1ng" * 6 + "x"
failures, passed = [], 0
REPLIES = []                             # every reply text, for the search at the end

LOGS = io.StringIO()
_h = logging.StreamHandler(LOGS)
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.DEBUG)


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


def post(path, body, origin=OWN):
    r = web.post(path, base_url=OWN, data=json.dumps(body), headers={"Origin": origin, "Content-Type": "application/json"})
    REPLIES.append(r.get_data(as_text=True))
    return r.status_code, r.get_json(silent=True)


def restart():
    """What a restart of the editor leaves: nothing in memory. The client calls without spacing or backoff sleeps."""
    sitepair.reset()
    sitetoken.TokenStore(PAIRING).delete()
    sitelink.forget()
    sitelink._mem["client"] = sc.Client(site_url=FS.origin, store=sitetoken.TokenStore(PAIRING),
                                        pacer=sc.Pacer(gap=0), sleep=lambda s: None)
    FS.clear()


def start_reply(**over):
    """A device/start answer on the fake site's own address, with a short interval and expiry."""
    d = dict(START, verification_uri=FS.origin + "/pair",
             verification_uri_complete=FS.origin + "/pair?code=" + START["user_code"], interval=1, expires_in=600)
    d.update(over)
    return Reply(200, d)


def pending(n):
    return [error(400, "authorization_pending", "Waiting for you to allow the editor on the site.")] * n


def settle(timeout=10.0):
    """Wait until the pairing in progress has ended; its view."""
    t = time.monotonic() + timeout
    while time.monotonic() < t:
        code, v = get("/api/site/pair")
        if v["state"] != "waiting":
            return v
        time.sleep(0.01)
    return v


def thread():
    s = sitepair._cur["s"]
    return s.thread if s is not None else None


def polls():
    return [r for r in FS.requests if r.path == fakesite.PREFIX + "device/token"]


def stored():
    return sitetoken.TokenStore(PAIRING).load()


def save_old(origin=None):
    sitetoken.TokenStore(PAIRING).save(sitetoken.Pairing(
        site_url=origin or FS.origin, token=sitetoken.Token(OLD_SECRET), token_id="tk_oldpair01", member_id="m_old",
        display_name="Old", scopes=("share", "play"), paired_at="2026-12-15T10:00:00Z"))


try:
    restart()
    print("nothing in progress")
    code, v = get("/api/site/pair")
    check("GET /api/site/pair with nothing started: idle, no site call", code == 200 and v == {"ok": True, "state": "idle"}
          and FS.requests == [], (code, v))

    print("pending, then allowed")
    FS.push("POST", "device/start", start_reply())
    FS.push("POST", "device/token", *pending(3))
    code, v = post("/api/site/pair", {})
    check("start answers the code screen", code == 200 and v["state"] == "waiting" and v["user_code"] == "WDJB-MJHT"
          and v["address"] == FS.origin + "/pair" and v["open_url"] == FS.origin + "/pair?code=WDJB-MJHT"
          and 0 < v["seconds_left"] <= 600, v)
    check("  without the device code", DEVICE_CODE not in json.dumps(v) and "device_code" not in v, v)
    check("  POST device/start was sent once, with no token", [r.path for r in FS.requests] == [fakesite.PREFIX + "device/start"]
          and "authorization" not in FS.requests[0].headers, FS.requests)
    code, again = post("/api/site/pair", {})
    check("  a second start while waiting gives the same pairing (one at a time)", again["user_code"] == v["user_code"]
          and len([r for r in FS.requests if r.path.endswith("device/start")]) == 1, again)
    v = settle()
    check("after three pending answers the site allows: paired as the member", v["state"] == "paired"
          and v["display_name"] == "AnotherMember", v)
    check("  four polls, each with the device code and no token", len(polls()) == 4 and all(
        json.loads(r.body) == {"device_code": DEVICE_CODE} and "authorization" not in r.headers for r in polls()), polls())
    check("  every call matched the contract", all(not fakesite.check_request(r) for r in FS.requests),
          [fakesite.check_request(r) for r in FS.requests])
    p = stored()
    check("  the token is stored", p is not None and p.token.reveal() == SITE_TOKEN and p.site_url == FS.origin, p)
    code, st = get("/api/site/status")
    check("  the site window's status says paired as the member", st["paired"] is True
          and st["display_name"] == "AnotherMember", st)
    check("  the thread has ended", thread() is not None and not thread().is_alive())
    FS.clear()
    code, v = post("/api/site/pair", {})
    check("starting again while paired is refused in the window, no site call", v["state"] == "error"
          and "already paired" in v["message"] and FS.requests == [], v)

    print("unpair")
    code, u = post("/api/site/unpair", {})
    dels = [r for r in FS.requests if r.method == "DELETE"]
    check("unpair sends DELETE token with the token", len(dels) == 1 and dels[0].path == fakesite.PREFIX + "token"
          and dels[0].headers.get("authorization") == "Bearer " + SITE_TOKEN, dels)
    check("  and deletes the stored pairing", stored() is None and not (PAIRING / sitetoken.FILE_NAME).exists())
    check("  and says so", code == 200 and u["ok"] is True and u["revoked_on_site"] is True
          and u["message"] == "This editor is no longer paired with the site.", u)
    code, v = get("/api/site/pair")
    check("  nothing in progress afterwards", v["state"] == "idle", v)

    print("unpair while the site does not answer")
    restart()
    save_old()
    FS.push("DELETE", "token", edge(503), edge(403), edge(200))
    code, u = post("/api/site/unpair", {})
    check("edge replies: the stored pairing is deleted all the same", stored() is None and u["ok"] is True
          and u["deleted_locally"] is True and u["revoked_on_site"] is False, u)
    check("  and the window says the pairing may stay listed on the site", "could not be told" in u["message"]
          and "Paired editors" in u["message"], u)
    down = FakeSite()
    down_origin = down.origin
    down.stop()
    save_old(down_origin)
    sitelink._mem["client"] = sc.Client(site_url=down_origin, store=sitetoken.TokenStore(PAIRING),
                                        pacer=sc.Pacer(gap=0), sleep=lambda s: None)
    code, u = post("/api/site/unpair", {})
    check("a site that is down (connection refused): deleted all the same", stored() is None and u["ok"] is True
          and u["revoked_on_site"] is False and "could not be told" in u["message"], u)
    restart()
    code, u = post("/api/site/unpair", {})
    check("unpair when not paired says so and calls nothing", u["was_paired"] is False and FS.requests == [], u)

    print("refused, expired, unknown code")
    for name, code_, state, words in (("access_denied", "access_denied", "refused", "refused on the site"),
                                      ("expired_token", "expired_token", "expired", "Get a new code"),
                                      ("invalid_device_code", "invalid_device_code", "expired", "no longer knows")):
        restart()
        FS.push("POST", "device/start", start_reply())
        FS.push("POST", "device/token", *pending(2), error(400, code_, "From the site."))
        post("/api/site/pair", {})
        v = settle()
        check(f"{name} ends the pairing: {state}", v["state"] == state and words in v["message"], v)
        check("  nothing stored, no more polls", stored() is None and len(polls()) == 3
              and not thread().is_alive(), polls())

    print("slow_down")
    restart()
    FS.push("POST", "device/start", start_reply(interval=2))
    FS.push("POST", "device/token", error(400, "slow_down", "Slow down."), error(400, "slow_down", "Slow down."))
    post("/api/site/pair", {})
    v = settle()
    check("each slow_down adds 5 s to the interval (2, then 7, then 12)", v["state"] == "paired" and sitepair._cur["s"].interval == 12,
          sitepair._cur["s"].interval)

    print("edge replies and a site that is not answering while polling")
    restart()
    FS.push("POST", "device/start", start_reply())
    FS.push("POST", "device/token", edge(200), edge(403), error(503, "site_busy", "Busy."),
            Reply(502, b"bad gateway", ctype="text/plain", contract=None), *pending(1))
    post("/api/site/pair", {})
    t = time.monotonic() + 10                            # the first poll's answer takes longer on a slow machine
    while True:
        code, mid = get("/api/site/pair")
        if mid["state"] != "waiting" or mid["note"] or time.monotonic() > t:
            break
        time.sleep(0.005)
    v = settle()
    check("the loop keeps going through edge pages, 503 and 502, then pairs", v["state"] == "paired"
          and len(polls()) == 6, (v, len(polls())))
    check("  while it backs off the window says the site is not answering",
          mid["state"] == "waiting" and "not answering" in mid["note"], mid)
    check("  the edge replies dropped nothing: the token is stored", stored() is not None)
    restart()
    FS.push("POST", "device/start", start_reply(interval=1, expires_in=60))
    FS.push("POST", "device/token", *[edge(200)] * 200)
    post("/api/site/pair", {})
    v = settle()
    check("a site that never answers: the pairing ends when the code expires", v["state"] == "expired"
          and "expired" in v["message"], v)
    check("  having backed off (5 s doubling: a handful of polls in 60 s, not 60)", 3 <= len(polls()) <= 6, len(polls()))

    print("expiry while pending")
    restart()
    FS.push("POST", "device/start", start_reply(interval=1, expires_in=60))
    FS.push("POST", "device/token", *pending(500))
    post("/api/site/pair", {})
    v = settle()
    n = len(polls())
    check("pending until the code expires: expired, with a new code offered", v["state"] == "expired"
          and "Get a new code" in v["message"] and 10 <= n <= 61, (v, n))
    time.sleep(0.1)
    check("  and the polling stops", len(polls()) == n and not thread().is_alive())
    FS.push("POST", "device/start", start_reply(user_code="BCDF-GHJK"))
    code, v = post("/api/site/pair", {})
    check("  a new start gives a new code", v["state"] == "waiting" and v["user_code"] == "BCDF-GHJK", v)
    post("/api/site/pair", {"cancel": True})

    print("cancel")
    restart()
    FS.push("POST", "device/start", start_reply())
    FS.push("POST", "device/token", *pending(1000))
    post("/api/site/pair", {})
    time.sleep(0.05)
    th = thread()
    code, v = post("/api/site/pair", {"cancel": True})
    th.join(2)
    n = len(polls())
    time.sleep(0.1)
    check("closing the window cancels: the thread ends", code == 200 and v["state"] == "cancelled" and not th.is_alive(), v)
    check("  and polls no more", n >= 1 and len(polls()) == n, (n, len(polls())))
    check("  nothing stored", stored() is None)
    code, v = post("/api/site/pair", {"cancel": True})
    check("  cancelling again is harmless", code == 200 and v["state"] == "cancelled", v)

    restart()
    FS.push("POST", "device/start", start_reply())
    FS.push("POST", "device/token", *pending(1000))
    post("/api/site/pair", {})
    th = thread()
    sitepair.stop_all()
    check("the server stopping ends the thread", not th.is_alive())
    FS.clear()
    code, v = post("/api/site/pair", {})
    check("  and no pairing starts after that", v["state"] == "error" and FS.requests == [], v)

    restart()
    FS.push("POST", "device/start", start_reply())
    FS.push("POST", "device/token", Reply(200, fakesite.example("device-token.response"), delay=1.5))
    post("/api/site/pair", {})
    th = thread()
    t0 = time.monotonic()
    sitepair.stop_all(timeout=0.2)
    check("stopping does not wait long for a call in flight", time.monotonic() - t0 < 1.0)
    th.join(5)
    check("  and the thread ends when that call returns, taking its pairing back", not th.is_alive() and stored() is None)

    print("a poll finishing while the window closes or the player unpairs")
    for how in ("cancel", "unpair"):
        restart()
        FS.push("POST", "device/start", start_reply())
        FS.push("POST", "device/token", Reply(200, fakesite.example("device-token.response"), delay=0.4))
        post("/api/site/pair", {})
        th = thread()
        t = time.monotonic() + 3
        while not polls() and time.monotonic() < t:
            time.sleep(0.005)
        if how == "cancel":
            code, v = post("/api/site/pair", {"cancel": True})
        else:
            code, v = post("/api/site/unpair", {})
        th.join(5)
        dels = [r for r in FS.requests if r.method == "DELETE"]
        check(f"{how} during the poll that brings the token: nothing stays stored", not th.is_alive() and stored() is None)
        check("  and the site is told to revoke that token", len(dels) >= 1
              and all(r.headers.get("authorization") == "Bearer " + SITE_TOKEN for r in dels), dels)
        code, v = get("/api/site/pair")
        check("  the window does not say paired", v["state"] in ("cancelled", "idle"), v)

    restart()
    FS.push("POST", "device/start", start_reply())
    FS.push("POST", "device/token", Reply(200, fakesite.example("device-token.response"), delay=0.3))
    post("/api/site/pair", {})
    th = thread()
    th.join(5)
    code, u = post("/api/site/unpair", {})
    check("an unpair after the poll finished revokes the new pairing as usual", stored() is None
          and u["revoked_on_site"] is True, u)

    restart()
    save_old()                                            # a pairing saved meanwhile is never taken back
    store = sitetoken.TokenStore(PAIRING)
    s = sitepair.Session(dict(START, verification_uri=FS.origin + "/pair", verification_uri_complete=FS.origin + "/x"),
                         FS.origin)
    s.saved_token = sitetoken.Token(SITE_TOKEN)
    s.cancel.set()
    c = sitepair._client_for(s, sitelink.client())
    sitepair._finish_paired(s, c, sc.Ok(data={"display_name": "AnotherMember"}))
    check("a cancelled poll leaves alone a pairing that is not the one it saved", stored() is not None
          and stored().token.reveal() == OLD_SECRET and not [r for r in FS.requests if r.method == "DELETE"])
    store.delete()

    print("start refused")
    restart()
    FS.push("POST", "device/start", edge(200), edge(403), edge(503))
    code, v = post("/api/site/pair", {})
    check("a site that is not answering at start: the message in the window", code == 200 and v["state"] == "error"
          and v["message"] == sc.NOT_ANSWERING, v)
    code, v = get("/api/site/pair")
    check("  and nothing in progress", v["state"] == "idle", v)
    FS.push("POST", "device/start", Reply(200, dict(START, device_code="short")))
    code, v = post("/api/site/pair", {})
    check("an unusable start answer is refused", v["state"] == "error" and FS.requests[-1].path.endswith("start"), v)
    FS.push("POST", "device/start", Reply(200, START))
    code, v = post("/api/site/pair", {})
    check("a verification address on another site: no button to open it, the site's own address shown instead",
          v["state"] == "waiting" and v["open_url"] == "" and v["address"] == FS.origin + "/", v)
    post("/api/site/pair", {"cancel": True})
    restart()
    sitelink.client().too_old = True
    code, v = post("/api/site/pair", {})
    check("a too old editor does not start pairing", v["state"] == "error" and "too old" in v["message"]
          and FS.requests == [], v)

    print("the window closed while the start call is in flight")
    restart()
    FS.push("POST", "device/start", Reply(200, start_reply().body, delay=0.5))
    FS.push("POST", "device/token", *pending(1000))
    got = {}
    t = threading.Thread(target=lambda: got.update(start=post("/api/site/pair", {})))
    t.start()
    tt = time.monotonic() + 3
    while not FS.requests and time.monotonic() < tt:
        time.sleep(0.005)
    code, busy_start = post("/api/site/pair", {})
    check("a second start while the first is asking the site: refused at once", busy_start["state"] == "error"
          and "already asking" in busy_start["message"], busy_start)
    code, v = post("/api/site/pair", {"cancel": True})
    t.join(5)
    time.sleep(0.1)
    check("a cancel during start: the start answers cancelled", got["start"][1]["state"] == "cancelled", got)
    check("  no pairing in progress, no thread, no poll", sitepair._cur["s"] is None and polls() == []
          and get("/api/site/pair")[1]["state"] == "idle", (sitepair._cur["s"], polls()))

    print("the window stops looking (tab closed or reloaded)")
    restart()
    sitepair.UNWATCHED = 0.3
    try:
        FS.push("POST", "device/start", start_reply())
        FS.push("POST", "device/token", *pending(1000))
        post("/api/site/pair", {})
        th = thread()
        th.join(3)
        n = len(polls())
        time.sleep(0.1)
        check("a waiting pairing nobody asks about ends by itself", not th.is_alive()
              and sitepair._cur["s"].state == "cancelled" and len(polls()) == n, sitepair._cur["s"].state)
        restart()
        FS.push("POST", "device/start", start_reply())
        FS.push("POST", "device/token", *pending(1000))
        post("/api/site/pair", {})
        for _ in range(60):                                # 0.6 s, twice the limit, while the window keeps asking
            get("/api/site/pair")
            time.sleep(0.01)
        check("  while the window keeps asking it goes on", thread().is_alive()
              and get("/api/site/pair")[1]["state"] == "waiting")
        post("/api/site/pair", {"cancel": True})
    finally:
        sitepair.UNWATCHED = 30.0

    print("a cancelled pairing whose revoke cannot reach the site")
    restart()
    FS.push("POST", "device/start", start_reply())
    FS.push("POST", "device/token", Reply(200, fakesite.example("device-token.response"), delay=0.4))
    FS.push("DELETE", "token", edge(503), edge(503), edge(503))
    post("/api/site/pair", {})
    th = thread()
    tt = time.monotonic() + 3
    while not polls() and time.monotonic() < tt:
        time.sleep(0.005)
    t0 = time.monotonic()
    post("/api/site/pair", {"cancel": True})
    check("cancel does not wait for the site", time.monotonic() - t0 < 0.3, time.monotonic() - t0)
    th.join(5)
    dels = [r for r in FS.requests if r.method == "DELETE"]
    code, v = get("/api/site/pair")
    check("  nothing stays stored; one DELETE token was tried", stored() is None and len(dels) == 1, dels)
    check("  and the window is told the pairing may still be listed on the site", "may still be listed" in
          v.get("notice", "") and "revoke it there" in v["notice"], v)
    js = (EDITOR / "static" / "js" / "sitepair.js").read_text(encoding="utf-8")
    check("the window always cancels when it closes, and shows the notice",
          "close() { stopTimer(); api.sitePairCancel()" in js and "view.notice" in js)
    css = (EDITOR / "static" / "css" / "editor.css").read_text(encoding="utf-8")
    waiting = js[js.index('if (view.state === "waiting") {'): js.index('const again = view.state === "expired"')]
    check("while a code shows, a tick sets the time left and never makes the code's element again (a selection stays)",
          "shown.left.textContent = left(view.seconds_left || 0);" in waiting and "if (!shown || shown.key !== key) shown = codePart(key);" in waiting
          and "site-code" not in waiting and js.count('class: "site-code"') == 1)
    check("the code is selected whole by one click, and Copy beside it has a name, a clipboard fallback and a place for Copied",
          "user-select: all" in css[css.index(".site-box .site-code {"):].split("}")[0]
          and '"aria-label": "Copy the pairing code"' in js and "navigator.clipboard.writeText(text)" in js
          and 'document.execCommand("copy")' in js and 'class: "site-copied ok", role: "status"' in js
          and '"The code was not copied. It is selected: press Ctrl+C to copy it."' in js)

    print("a pairing stored for another site address")
    other = FakeSite()
    try:
        restart()
        save_old(other.origin)
        other.push("DELETE", "token", Reply(204, b""))
        FS.push("POST", "device/start", start_reply())
        FS.push("POST", "device/token", *pending(1000))
        code, v = post("/api/site/pair", {})
        od = [r for r in other.requests if r.method == "DELETE"]
        check("pairing with this site revokes the old pairing on its own site first", len(od) == 1
              and od[0].headers.get("authorization") == "Bearer " + OLD_SECRET and v["state"] == "waiting"
              and "notice" not in v, (od, v))
        check("  the old token never went to this site", all(OLD_SECRET not in str(r.headers) for r in FS.requests))
        post("/api/site/pair", {"cancel": True})
        restart()
        save_old(other.origin)
        other.push("DELETE", "token", edge(503))
        FS.push("POST", "device/start", start_reply())
        FS.push("POST", "device/token", *pending(1000))
        code, v = post("/api/site/pair", {})
        check("  when that site cannot be told: the old pairing is removed here and the window says so",
              v["state"] == "waiting" and "could not be told" in v.get("notice", "") and other.origin in v["notice"]
              and (stored() is None or stored().site_url == FS.origin), v)
        post("/api/site/pair", {"cancel": True})
        restart()
        save_old(other.origin)
        other.push("DELETE", "token", Reply(204, b""))
        real_delete = sitetoken.TokenStore._delete

        def refuse_delete(self):
            raise sitetoken.StoreError(f"The pairing in {self.folder} could not be deleted: Simulated refusal 4711.")
        sitetoken.TokenStore._delete = refuse_delete
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said):
                code, v = post("/api/site/pair", {})
        finally:
            sitetoken.TokenStore._delete = real_delete
        want = sitepair.MSG["old_kept"].format(folder=sitetoken.TokenStore(PAIRING).folder)
        check("  when the old pairing cannot be removed here: no pairing starts, and the window gets the editor's own line",
              v["state"] == "error" and v["message"] == want and "user_code" not in v
              and not any(r.path.endswith("device/start") for r in FS.requests), v)
        check("  the system's reason is in the log, not in the reply",
              "Simulated refusal 4711" in said.getvalue() and "Simulated refusal" not in json.dumps(v), (said.getvalue(), v))
    finally:
        other.stop()

    print("local guard")
    restart()
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        r1 = post("/api/site/pair", {}, origin="https://evil.example")
        r2 = post("/api/site/unpair", {}, origin="https://evil.example")
    check("start and unpair from another site's page are refused, with no site call",
          r1[0] == 403 and r2[0] == 403 and FS.requests == [], (r1, r2))
finally:
    sitepair.reset()
    FS.stop()

text = "\n".join(REPLIES)
logs = LOGS.getvalue()
check("no reply ever held a token or the device code", "swt1_" not in text and DEVICE_CODE not in text)
check("no log line ever held a token or the device code", "swt1_" not in logs and DEVICE_CODE not in logs,
      [ln for ln in logs.splitlines() if "swt1_" in ln or DEVICE_CODE in ln][:3])
check("nothing tried to reach another computer", fakesite.BLOCKED == [], fakesite.BLOCKED)

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
