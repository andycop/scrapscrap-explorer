# SPDX-License-Identifier: GPL-3.0-or-later
"""The local guard (server.local_guard) against a running editor server: requests addressed to another host name are
refused, requests that change something are refused unless they come from the editor's own page with the route's
body type, and every route of the server is covered (the routes are listed from the app, so a new route is checked
too). The server runs on a free port from 8799 up with a stand-in config: temporary levels folder, no game folder,
no base data (its first start fails at once). Never touches the game or the backup.

Run: python -I editor/tests/test_localguard.py
"""
import http.client
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
ROOT = needs.temp_root("scrapedit-localguard-test-")
LEVELS = ROOT / "levels"
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"), levels_dir=str(LEVELS),
                               install_log=str(ROOT / "install_log.json"), base_cache_dir=str(ROOT / "base"),
                               tools_dir=str(ROOT / "tools"), site_url="http://127.0.0.1:9")), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(ROOT / "pairing")      # the site routes never read the real per-user folder
os.environ["SCRAPEDIT_NO_GAME_START"] = "1"                      # this server never asks Steam to start the game
sys.path.insert(0, str(EDITOR))
import server  # noqa: E402  (only to list its routes; the requests go to the running server)

# GET routes read and checked to change no file. A new GET route fails the last check until it has been read the same
# way and added here; one that changes something must be a POST instead.
READS = {"base_grid", "base_meta", "base_pieces", "base_rider_counts", "base_riders", "build_progress", "physics_get", "examples_list",
         "game_setup_job", "index", "install_job", "install_status", "level_build_cliffs", "level_build_preview",
         "level_clear_undo_info", "level_composed", "level_contents", "level_get", "level_grid_get", "level_migration",
         "levels_list", "setup_get", "site_status", "static_files", "site_pair_status", "site_open_page",
         "site_source", "level_prompts", "welcome", "welcome_page", "welcome_preview", "home", "play_page", "play_levels", "play_level",
         "play_example", "play_example_picture", "play_level_picture", "play_site_levels", "play_site_level",
         "play_site_picture"}
MARK = "evil-marker-7f3a"                                # must never appear in the server's log
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def free_port(start=8799):
    for p in range(start, start + 200):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise SystemExit("no free port from 8799 up")


PORT = free_port()
FWD = free_port(PORT + 1)                                # stands for a forwarded port named with --allow-host
OWN = f"http://127.0.0.1:{PORT}"
log = open(ROOT / "server.log", "w")
proc = subprocess.Popen([sys.executable, "-I", str(EDITOR / "server.py"), "--port", str(PORT), "--no-browser",
                         "--allow-host", f"127.0.0.1:{FWD}"], stdout=log, stderr=subprocess.STDOUT, env=os.environ)


def send(method, path, headers=None, body=None, host=None):
    """One request with exactly these headers (Host as given, no others added); (status, headers, body text)."""
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    try:
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        c.putheader("Host", host if host is not None else f"127.0.0.1:{PORT}")
        for k, v in (headers or {}).items():
            c.putheader(k, v)
        data = body.encode() if isinstance(body, str) else body
        if data is not None:
            c.putheader("Content-Length", str(len(data)))
        c.endheaders(data)
        r = c.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode("utf-8", "replace")
    finally:
        c.close()


def own(extra=None, ctype="application/json"):
    """The headers the editor's own page sends (Origin, and the body type unless ctype is None)."""
    h = {"Origin": OWN}
    if ctype:
        h["Content-Type"] = ctype
    h.update(extra or {})
    return h


def refused(r, code):
    return r[0] == code and "Refused by the editor" in r[2]


try:
    for _ in range(300):
        try:
            send("GET", "/api/setup")
            break
        except OSError:
            if proc.poll() is not None:
                raise SystemExit(f"the server stopped: {(ROOT / 'server.log').read_text()}")
            time.sleep(0.1)
    else:
        raise SystemExit("the server did not answer in 30 s")

    print("host")
    check("GET / at 127.0.0.1:port answers", send("GET", "/")[0] == 200)
    check("GET / at localhost:port answers", send("GET", "/", host=f"localhost:{PORT}")[0] == 200)
    check("host names are not case sensitive", send("GET", "/", host=f"LocalHost:{PORT}")[0] == 200)
    for h in (f"{MARK}.example:{PORT}", f"{MARK}.example", "127.0.0.1", f"localhost:{PORT + 7}", f"[::1]:{PORT}",
              f"127.0.0.2:{PORT}", ""):
        check(f"Host {h or '(empty)'!r} refused with 421", refused(send("GET", "/api/levels", host=h), 421))
    for h in (f"localhost.:{PORT}", f"127.0.0.1.:{PORT}", f"user@127.0.0.1:{PORT}", f"127.0.0.1:{PORT}@{MARK}.example",
              f"127.0.0.1:{PORT}.{MARK}.example", f"127.0.0.1:{PORT}, {MARK}.example:{PORT}", f"127.0.0.1:0{PORT}"):
        check(f"Host {h!r} refused with 421", refused(send("GET", "/api/levels", host=h), 421))
    c = socket.create_connection(("127.0.0.1", PORT), timeout=30)
    try:
        c.sendall(b"GET /api/levels HTTP/1.0\r\n\r\n")
        raw = b""
        while chunk := c.recv(65536):
            raw += chunk
    finally:
        c.close()
    check("a request with no Host header at all refused with 421", raw.split(b" ", 2)[1:2] == [b"421"], raw[:80])
    r = send("GET", "/api/levels", host=f"127.0.0.1:{FWD}")
    check("an --allow-host address answers (forwarded port)", r[0] == 200, r)
    r = send("PUT", "/api/levels/fwd", own({"Origin": f"http://127.0.0.1:{FWD}"}), json.dumps({"format": 1}),
             host=f"127.0.0.1:{FWD}")
    check("  and the page there may save", r[0] == 200, r)
    check("  but not with the other address's Origin",
          refused(send("PUT", "/api/levels/fwd", own(), json.dumps({"format": 1}), host=f"127.0.0.1:{FWD}"), 403))

    print("same origin")
    doc = json.dumps({"format": 1, "settings": {"notes": "guard test"}})
    r = send("PUT", "/api/levels/g1", own(), doc)
    check("PUT a level from the editor's own page works", r[0] == 200, r)
    r = send("GET", "/api/levels", {"Sec-Fetch-Site": "same-origin"})
    check("GET /api/levels lists it", r[0] == 200 and any(e["name"] == "g1" for e in json.loads(r[2])), r)
    r = send("POST", "/api/levels/g1/copy", own(), json.dumps({"to": "g2"}))
    check("POST copy from the editor's own page works", r[0] == 200 and (LEVELS / "g2" / "level.json").exists(), r)
    r = send("PUT", "/api/levels/g3", own({"Origin": f"http://localhost:{PORT}"}), doc, host=f"localhost:{PORT}")
    check("the page opened at localhost:port may save", r[0] == 200, r)
    r = send("PUT", "/api/levels/g4", {"Referer": f"{OWN}/", "Content-Type": "application/json"}, doc)
    check("no Origin but the editor's own Referer: allowed", r[0] == 200, r)
    for ref in (f"{OWN}.{MARK}.example/", f"{OWN}@{MARK}.example/", f"http://x@127.0.0.1:{PORT}/", f"{OWN}\\@{MARK}.example/",
                f"https://127.0.0.1:{PORT}/", f"{OWN}0/", f"{OWN}.", "/", f"  {OWN}x/"):
        r = send("PUT", "/api/levels/g6", {"Referer": ref, "Content-Type": "application/json"}, doc)
        check(f"no Origin, Referer {ref!r} that only starts like the page's: refused", refused(r, 403), r)
    check("  and no level g6 made", not (LEVELS / "g6").exists())
    r = send("PUT", "/api/levels/g5", own({"Sec-Fetch-Site": "same-origin"}), doc)
    check("Sec-Fetch-Site same-origin: allowed", r[0] == 200, r)
    r = send("GET", "/api/site/status", {"Sec-Fetch-Site": "same-origin"})
    check("GET /api/site/status from the page answers", r[0] == 200 and json.loads(r[2])["ok"] is True, r)
    r = send("POST", "/api/site/settings", own(), json.dumps({"check_for_updates": False}))
    check("POST /api/site/settings from the page works", r[0] == 200 and json.loads(r[2])["check_for_updates"] is False, r)
    r = send("GET", "/api/site/pair", {"Sec-Fetch-Site": "same-origin"})
    check("GET /api/site/pair from the page answers", r[0] == 200 and json.loads(r[2])["state"] == "idle", r)
    r = send("POST", "/api/levels/g1/clear/undo", own(ctype=None))
    check("a POST with no body and no type from the page passes the guard", r[0] == 404 and "Refused" not in r[2], r)

    print("cross origin")
    targets = [("POST", "/api/install", json.dumps({"level": "g1"})), ("POST", "/api/restore", "{}"),
               ("POST", "/api/levels/g1/build", "{}"), ("POST", "/api/world/import?name=x", "PK"),
               ("POST", "/api/examples/import", json.dumps({"file": "x.scrapworld"})),
               ("POST", "/api/setup", json.dumps({"game_data_dir": "/x"})), ("PUT", "/api/levels/g1", doc),
               ("PUT", "/api/levels/g1/grid/pour", "\0" * 16), ("POST", "/api/levels", json.dumps({"name": "x"})),
               ("POST", "/api/levels/g1/clear", "{}"), ("POST", "/api/base/reexport", "{}"),
               ("POST", "/api/site/check", json.dumps({"force": True})),
               ("POST", "/api/site/settings", json.dumps({"check_for_updates": True})),
               ("POST", "/api/site/pair", "{}"), ("POST", "/api/site/unpair", "{}"),
               ("POST", "/api/site/open", json.dumps({"slug": "seven-cranes", "version": 2})),
               ("POST", "/api/site/import", json.dumps({"id": "x", "name": "x"})),
               ("POST", "/api/site/lookup", json.dumps({"level": "g1"})),
               ("POST", "/api/site/share/prepare", json.dumps({"level": "g1"})),
               ("POST", "/api/site/share/confirm", json.dumps({"id": "x", "categories": [], "update": False})),
               ("POST", "/api/site/share/check", json.dumps({"level": "g1"})),
               ("POST", "/api/site/share/discard", json.dumps({"level": "g1"})),
               ("POST", "/api/play/import", json.dumps({"file": "x.scrapworld"})),
               ("POST", "/api/play/start", json.dumps({"level": "g1", "build": True})),
               ("POST", "/api/play/edit", json.dumps({"level": "g1"})),
               ("POST", "/api/game/start", "{}"),
               ("POST", "/api/play/site/play", json.dumps({"slug": "seven-cranes", "number": 2}))]
    for m, p, b in targets:
        for name, h in (("foreign Origin", own({"Origin": f"https://{MARK}.example"})),
                        ("Origin null", own({"Origin": "null"})),
                        ("other port's Origin", own({"Origin": f"http://127.0.0.1:{PORT + 7}"})),
                        ("other loopback name's Origin", own({"Origin": f"http://localhost:{PORT}"})),
                        ("foreign Referer, no Origin", {"Referer": f"https://{MARK}.example/x", "Content-Type": "application/json"}),
                        ("no Origin, no Referer", {"Content-Type": "application/json"}),
                        ("right Origin, Sec-Fetch-Site cross-site", own({"Sec-Fetch-Site": "cross-site"})),
                        ("right Origin, Sec-Fetch-Site same-site", own({"Sec-Fetch-Site": "same-site"}))):
            check(f"{m} {p.split('?')[0]}: {name} refused with 403", refused(send(m, p, h, b), 403))

    print("body type")
    for m, p, b in targets:
        for ctype in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"):
            check(f"{m} {p.split('?')[0]}: {ctype.split(';')[0]} cross-site refused",
                  refused(send(m, p, {"Origin": f"https://{MARK}.example", "Content-Type": ctype}, b), 403))
            check(f"{m} {p.split('?')[0]}: {ctype.split(';')[0]} from the page refused with 415",
                  refused(send(m, p, own(ctype=ctype), b), 415))
    check("JSON route refuses an octet-stream body",
          refused(send("PUT", "/api/levels/g1", own(ctype="application/octet-stream"), doc), 415))
    check("bytes route refuses a JSON body", refused(send("PUT", "/api/levels/g1/grid/pour", own(), "{}"), 415))
    check("a body without a type is refused", refused(send("PUT", "/api/levels/g1", own(ctype=None), doc), 415))
    check("the refused requests changed nothing: level g1 still as saved",
          json.loads((LEVELS / "g1" / "level.json").read_text())["settings"]["notes"] == "guard test")
    check("no level x made", not (LEVELS / "x").exists())
    check("the refused site setting changed nothing", not (ROOT / "pairing" / "site-check.json").exists()
          or json.loads((ROOT / "pairing" / "site-check.json").read_text())["check_for_updates"] is False)

    print("reads and CORS")
    check("GET /api/levels marked cross-site refused",
          refused(send("GET", "/api/levels", {"Sec-Fetch-Site": "cross-site", "Origin": f"https://{MARK}.example"}), 403))
    check("GET /api/levels marked same-site (another local port) refused",
          refused(send("GET", "/api/levels", {"Sec-Fetch-Site": "same-site"}), 403))
    check("GET /api/levels typed in the address bar (Sec-Fetch-Site none) answers",
          send("GET", "/api/levels", {"Sec-Fetch-Site": "none"})[0] == 200)
    check("GET / followed from another site (a link) answers", send("GET", "/", {"Sec-Fetch-Site": "cross-site"})[0] == 200)
    for p in ("/editor", "/play"):
        check(f"GET {p} followed from another site (a link or bookmark) answers", send("GET", p, {"Sec-Fetch-Site": "cross-site"})[0] == 200)
    check("GET /site/open followed from another site (Open in editor) answers",
          send("GET", "/site/open?slug=seven-cranes&version=2", {"Sec-Fetch-Site": "cross-site"})[0] == 200)
    seen = []
    for m, p, h in (("GET", "/api/levels", {"Origin": f"https://{MARK}.example"}), ("GET", "/", {}),
                    ("OPTIONS", "/api/install", {"Origin": f"https://{MARK}.example", "Access-Control-Request-Method": "POST",
                                                 "Access-Control-Request-Headers": "content-type"}),
                    ("POST", "/api/install", {"Origin": f"https://{MARK}.example", "Content-Type": "text/plain"})):
        r = send(m, p, h, "" if m == "POST" else None)
        seen += [k for k in r[1] if k.startswith("access-control-")]
    check("no Access-Control-* header on any answer (preflight included)", not seen, seen)
    for p in ("/", "/static/js/api.js", "/api/levels"):
        h = send("GET", p)[1]
        check(f"GET {p} may not be shown in another page's frame",
              h.get("x-frame-options") == "DENY" and "frame-ancestors 'none'" in h.get("content-security-policy", ""), h)
    check("a refusal may not be framed either", send("GET", "/", host=f"{MARK}.example")[1].get("x-frame-options") == "DENY")

    print("every route")
    urls = server.app.url_map.bind(f"127.0.0.1:{PORT}")
    rules = list(server.app.url_map.iter_rules())
    check("the app has routes to check", len(rules) > 30, len(rules))
    for rule in rules:
        args = {a: "g1" for a in rule.arguments}
        if "g" in args:
            args["g"] = "pour"
        if "p" in args:
            args["p"] = "js/api.js"
        if "number" in args:
            args["number"] = 1
        if rule.endpoint == "base_grid":
            args["name"] = "height"
        path = urls.build(rule.endpoint, args)
        for m in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            check(f"{m} {rule.rule}: wrong Host refused",
                  refused(send(m, path, own(), "{}" if m != "GET" else None, host=f"{MARK}.example:{PORT}"), 421))
            if m in server.CHANGING:
                check(f"{m} {rule.rule}: foreign Origin refused",
                      refused(send(m, path, own({"Origin": f"https://{MARK}.example"}), "{}"), 403))
                check(f"{m} {rule.rule}: no Origin refused", refused(send(m, path, {"Content-Type": "application/json"}, "{}"), 403))
            elif path.startswith("/api/"):
                check(f"{m} {rule.rule}: cross-site read refused", refused(send(m, path, {"Sec-Fetch-Site": "cross-site"}), 403))
            else:
                check(f"{m} {rule.rule}: page and its files still open", send(m, path)[0] == 200)
    gets = {r.endpoint for r in rules if "GET" in r.methods}
    check("every GET route is a known read (a new one must be checked to change nothing, then added to READS)",
          gets <= READS, sorted(gets - READS))
finally:
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()

text = (ROOT / "server.log").read_text(encoding="utf-8", errors="replace")
check("refusals are logged", "refused a request (421" in text and "refused a request (403" in text)
check("the log never echoes a header value sent to it", MARK not in text, [ln for ln in text.splitlines() if MARK in ln][:3])

r = subprocess.run([sys.executable, "-I", str(EDITOR / "server.py"), "--port", str(PORT), "--no-browser",
                    "--allow-host", "example.com:80"], capture_output=True, text=True, env=os.environ, timeout=60)
check("--allow-host with a name that is not loopback is refused at start", r.returncode == 2 and "loopback" in r.stderr,
      r.stderr[-300:])

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
