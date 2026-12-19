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
# Before the server starts: a folder that holds a level under a name that is not a level name, and (where the system
# lets a test make links) a level folder that is a link to a place outside the levels folder.
OUTSIDE = ROOT / "outside"
(OUTSIDE / "target").mkdir(parents=True)
(LEVELS / "odd name").mkdir(parents=True)
(LEVELS / "odd name" / "level.json").write_text("{}", encoding="utf-8")
(OUTSIDE / "target" / "level.json").write_text(json.dumps({"format": 1, "modified": "2026-01-01T00:00:00"}), encoding="utf-8")
try:
    os.symlink(OUTSIDE / "target", LEVELS / "linkout", target_is_directory=True)
    LINKS = True
except (OSError, NotImplementedError, AttributeError):
    LINKS = False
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
               ("POST", "/api/levels/g1/build", "{}"), ("POST", "/api/build/cancel", json.dumps({"level": "g1"})),
               ("POST", "/api/world/import?name=x", "PK"),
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

    print("level names")
    # Every route that takes a level name. In the address: each route with <name> under /api/levels and
    # /api/play/levels (listed from the app, so a new one is checked too). In the body or the query: NAMED.
    urls = server.app.url_map.bind(f"127.0.0.1:{PORT}")
    in_path = [r for r in server.app.url_map.iter_rules()
               if "name" in r.arguments and r.rule.startswith(("/api/levels/<name>", "/api/play/levels/<name>"))]
    check("the app has routes with a level name in the address", len(in_path) >= 15, len(in_path))
    DEVICES = ["CON", "con", "Nul", "PRN", "aux", "COM1", "com9", "LPT1", "lpt9", "COM0"]
    bad_seg = ["esc%0A", "esc%0D", "esc%0D%0A", "a%00b", "%0A", "..", "%2e%2e", ".", "C:", "C:%5Cx", "%5C%5Chost%5Cshare",
               "a%5Cb", "a%20", "a.", ".a", "-a", "a" * 65, "CON.txt", "nul.", "aux%20", "NUL.tar.gz"] + DEVICES
    if LINKS:
        bad_seg.append("linkout")
    before = sorted(p.name for p in LEVELS.iterdir())
    wrong = []
    for rule in in_path:
        for m in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            ctype = "application/octet-stream" if rule.endpoint in server.BYTES_BODY else "application/json"
            for seg in bad_seg:
                path = urls.build(rule.endpoint, {a: "pour" if a == "g" else "NAMEHERE" for a in rule.arguments}).replace("NAMEHERE", seg)
                r = send(m, path, own(ctype=ctype) if m != "GET" else {"Sec-Fetch-Site": "same-origin"}, "{}" if m != "GET" else None)
                if r[0] != 400:
                    wrong.append((m, path, r[0], r[2][:80]))
    check(f"{len(in_path)} routes with a level name in the address refuse {len(bad_seg)} bad names each with 400", not wrong, wrong[:8])
    bad_val = ["esc\n", "esc\r", "esc\r\n", "a\0b", "\n", "", "..", ".", "../esc", "/tmp/esc", str(ROOT / "abs"), "C:\\esc", "C:",
               "C:esc", "\\\\host\\share\\x", "//host/share/x", "a\\b", "a/b", "a b", "a.", ".a", "-a", "a" * 65, "CON.txt", "nul.",
               "aux ", 5, 0, 1.5, True, None, ["a"], {"a": 1}, [], {}] + DEVICES + (["linkout"] if LINKS else [])
    NAMED = [("POST", "/api/levels", "name", 400), ("POST", "/api/levels/g1/copy", "to", 400),
             ("POST", "/api/levels/g1/migrate", "to", 400), ("POST", "/api/install", "level", 400),
             ("POST", "/api/play/start", "level", 400), ("POST", "/api/play/edit", "level", 400),
             ("POST", "/api/site/lookup", "level", 400),
             # the share routes: prepare stops earlier here (this editor is not paired: 409); check and discard find
             # their record by a hash of the name and never make a path from it. None may fail (500) or make a folder.
             ("POST", "/api/site/share/prepare", "level", (400, 409)),
             ("POST", "/api/site/share/check", "level", (200, 400)), ("POST", "/api/site/share/discard", "level", (200, 400))]
    for m, path, key, code in NAMED:
        wrong = []
        for v in bad_val:
            r = send(m, path, own(), json.dumps({key: v, "overwrite": True}))
            if r[0] not in (code if isinstance(code, tuple) else (code,)):
                wrong.append((v, r[0], r[2][:80]))
        check(f"{m} {path}: {len(bad_val)} bad values of {key!r} " + (f"refused with {code}" if code == 400 else
              f"answered {' or '.join(map(str, code))}, never an error of the server"), not wrong, wrong[:6])
    wrong = []
    for v in bad_val:
        if isinstance(v, str) and v:                     # (without a level the route gives the game's state only)
            from urllib.parse import quote
            r = send("GET", "/api/install/status?level=" + quote(v, safe=""), {"Sec-Fetch-Site": "same-origin"})
            if r[0] != 400:
                wrong.append((v, r[0], r[2][:80]))
    check("GET /api/install/status: bad values of level refused with 400", not wrong, wrong[:6])
    r = send("POST", "/api/levels/g1/copy", own(), json.dumps({"to": "CON"}))
    check("  the refusal of a device name says the editor's rule", r[0] == 400 and ("devices" in r[2] or os.name == "nt"), r)
    r = send("POST", "/api/levels/g1/copy", own(), json.dumps({"to": ["a"]}))
    check("  the refusal of a value that is not text says the name rule", r[0] == 400 and "level names use letters, digits" in r[2], r)
    for f in ("../config.json", "..\\config.json", str(CFG), "x.scrapworld/../../config.json", "nul", "CON.scrapworld", 5, ["a"], None, "a\n"):
        for path in ("/api/examples/import", "/api/play/import"):
            r = send("POST", path, own(), json.dumps({"file": f}))
            # (a plain file name reaches the list of shipped examples, which this server without base data cannot read: 503)
            check(f"POST {path}: file {f!r} refused", r[0] == 400 or (r[0] == 503 and "not set up" in r[2]), r)
    for seg in ("..%5Cx", "%2e%2e", "nul", "x%0A", "CON.scrapworld"):
        for tail in ("", "/picture.png"):
            r = send("GET", f"/api/play/examples/{seg}{tail}", {"Sec-Fetch-Site": "same-origin"})
            check(f"GET /api/play/examples/{seg}{tail}: not a listed example, 404", r[0] == 404, r)
    check("none of the refused names made, changed or removed a folder in the levels folder",
          sorted(p.name for p in LEVELS.iterdir()) == before, (before, sorted(p.name for p in LEVELS.iterdir())))
    check("nothing was written outside the levels folder", sorted(p.name for p in OUTSIDE.iterdir()) == ["target"]
          and sorted(p.name for p in (OUTSIDE / "target").iterdir()) == ["level.json"] and not (ROOT / "abs").exists()
          and not (ROOT / "esc").exists())
    r = send("GET", "/api/levels", {"Sec-Fetch-Site": "same-origin"})
    listed = [e["name"] for e in json.loads(r[2])]
    check("the list leaves out the folder that is not a level name and the link that leads outside",
          "g1" in listed and "odd name" not in listed and "linkout" not in listed, listed)
    if LINKS:
        r = send("GET", "/api/levels/linkout", {"Sec-Fetch-Site": "same-origin"})
        check("  opening the link says why", r[0] == 400 and "outside the levels folder" in r[2], r)
        os.symlink(LEVELS / "g1", LEVELS / "alias", target_is_directory=True)
        r = send("GET", "/api/levels/alias", {"Sec-Fetch-Site": "same-origin"})
        check("a link inside the levels folder to another level still opens", r[0] == 200, r)
        os.unlink(LEVELS / "alias")
    if os.name != "nt":                                  # (Windows cannot hold such a folder)
        # A level saved under a device name before the rule (made here by hand) stays usable; no new one is made.
        (LEVELS / "NUL").mkdir()
        (LEVELS / "NUL" / "level.json").write_text((LEVELS / "g1" / "level.json").read_text(encoding="utf-8"), encoding="utf-8")
        r = send("GET", "/api/levels", {"Sec-Fetch-Site": "same-origin"})
        check("a level already saved under a device name is still listed", "NUL" in [e["name"] for e in json.loads(r[2])], r)
        check("  and opens", send("GET", "/api/levels/NUL", {"Sec-Fetch-Site": "same-origin"})[0] == 200)
        check("  and can be saved", send("PUT", "/api/levels/NUL", own(), doc)[0] == 200)
        r = send("POST", "/api/levels/NUL/copy", own(), json.dumps({"to": "was-nul"}))
        check("  and can be copied to a level name", r[0] == 200 and (LEVELS / "was-nul" / "level.json").exists(), r)
        check("  while another device name still makes no level", send("PUT", "/api/levels/aux", own(), doc)[0] == 400
              and send("PUT", "/api/levels/PRN/grid/pour", own(ctype="application/octet-stream"), "\0" * 16)[0] == 400
              and not (LEVELS / "PRN").exists() and not (LEVELS / "aux").exists())

    print("the name rule and the safe join (the helpers themselves)")
    V, J = server.worldfile.valid_name, server.paths.safe_join
    for n in ("a", "A1", "level-2026-12-16", "Desolate-Spiral", "a_b", "0", "a" * 64, "CONSOLE", "COM10", "nul-2", "LPT", "aux_1"):
        check(f"{n[:20]!r} is a level name", V(n) and V(n, existing=True))
    for n in ("", "a\n", "a\r", "\n", "a\0", "a b", "a.", " a", "-a", "_a", ".a", "a/b", "a\\b", "..", "C:", "a" * 65, "\u00e9", "a\u2028",
              "\uff11", 5, None, True, b"a", ["a"], {"a": 1}, ("a",)):
        check(f"{ascii(n)[:30]} is not a level name", not V(n) and not V(n, existing=True))
    for n in DEVICES + ["Con", "nUL", "LPT0"]:
        check(f"{n!r} is a device name: no new level, an existing one may be named", not V(n) and V(n, existing=True))
    for n in ("CON.txt", "nul.", "aux ", "COM1.tar.gz", "prn .txt"):
        check(f"{n!r} is a device name to Windows", server.worldfile.F.device_name(n) and not V(n, existing=True))
    for n in ("CON", "con", "nul", "../x", "a\nb", "C:\\x", "COM1"):
        got = server.worldfile.safe_name(n)
        check(f"safe_name({n!r}) is a level name", V(got), got)
    check("free_name never gives a device name", V(server.worldfile.free_name("AUX", lambda n: False)))
    base = ROOT / "join"
    (base / "in").mkdir(parents=True)
    (ROOT / "join-other").mkdir()
    check("safe_join gives the folder inside", J(base, "in") == (base / "in").resolve() and J(str(base), "new") == base.resolve() / "new")
    for n in ("", ".", "..", "a/b", "a\\b", "/abs", "C:", "C:x", "a\0b", "../join-other", 5, None, b"in", ["in"]):
        try:
            J(base, n)
            check(f"safe_join refuses {n!r}", False)
        except ValueError:
            check(f"safe_join refuses {n!r}", True)
    try:                                                 # a folder whose name only starts like the base is not inside
        J(base, "x")
        ok = str(J(ROOT / "join", "x")).startswith(str((ROOT / "join").resolve()) + os.sep)
    except ValueError:
        ok = False
    check("safe_join's result is under the base and a separator", ok)
    if LINKS:
        os.symlink(ROOT / "join-other", base / "out", target_is_directory=True)
        os.symlink(base / "in", base / "alias", target_is_directory=True)
        os.symlink(ROOT / "nowhere", base / "dangling")
        os.symlink(base, ROOT / "join-link", target_is_directory=True)
        for n in ("out", "dangling"):
            try:
                J(base, n)
                check(f"safe_join refuses the link {n} that leads outside", False)
            except ValueError:
                check(f"safe_join refuses the link {n} that leads outside", True)
        check("safe_join follows a link that stays inside", J(base, "alias") == (base / "in").resolve())
        check("safe_join works when the base itself is a link", J(ROOT / "join-link", "in") == (base / "in").resolve())
        for f in (base / "out", base / "alias", base / "dangling", ROOT / "join-link"):
            os.unlink(f)

    # migrate.migrate (the command-line tool's way in) checks the new name before it looks at any file: the level
    # folder given here does not exist, so anything but the name's refusal would be another error.
    import migrate
    wrong = []
    for v in bad_val:
        try:
            migrate.migrate(ROOT / "no-such-level", v)
            wrong.append((v, "no refusal"))
        except ValueError as e:
            if "not valid" not in str(e):
                wrong.append((v, str(e)))
        except Exception as e:                           # noqa: BLE001
            wrong.append((v, repr(e)))
    check(f"migrate.migrate refuses {len(bad_val)} bad new names before touching a file", not wrong, wrong[:6])
    r = subprocess.run([sys.executable, "-I", str(EDITOR / "migrate.py"), "../outside/target"], capture_output=True, text=True,
                       env=os.environ, timeout=120, cwd=str(LEVELS / "g1"))
    check("migrate.py refuses a level argument that is neither a level folder nor a level name",
          r.returncode == 2 and "not the name of a level" in r.stderr, (r.returncode, r.stderr[-300:]))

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
    if LINKS and (LEVELS / "linkout").is_symlink():
        os.unlink(LEVELS / "linkout")
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()

text = (ROOT / "server.log").read_text(encoding="utf-8", errors="replace")
check("the start says which folders hold a level but are not listed",
      "'odd name'" in text and "are not listed" in text and (not LINKS or "'linkout'" in text), text[:600])
check("refusals are logged", "refused a request (421" in text and "refused a request (403" in text)
check("the log never echoes a header value sent to it", MARK not in text, [ln for ln in text.splitlines() if MARK in ln][:3])

r = subprocess.run([sys.executable, "-I", str(EDITOR / "server.py"), "--port", str(PORT), "--no-browser",
                    "--allow-host", "example.com:80"], capture_output=True, text=True, env=os.environ, timeout=60)
check("--allow-host with a name that is not loopback is refused at start", r.returncode == 2 and "loopback" in r.stderr,
      r.stderr[-300:])

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
