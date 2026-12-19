# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the editor's network calls can come from: only siteclient.py may import network modules, only sitelink.py,
sitepair.py and siteshare.py (the site window's and the Share window's local side) import siteclient or sitetoken, and
a real start of the editor's server that still needs its first start (temporary settings, no game, port chosen here,
never 8765) under the network guard makes no lookup or connection off this computer and does not load the site
client: the check at start (on by default, and not switched off for this start) waits for the first-start set-up to
finish. test_start_check.py has the starts of a set-up editor.

Run: python -I editor/tests/test_site_offline.py
"""
import ast
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-site-offline-test-")
failures, passed = [], 0
NET = {"socket", "ssl", "http.client", "urllib.request", "requests", "httpx", "aiohttp", "websocket", "ftplib",
       "smtplib", "xmlrpc.client"}
SITE = {"siteclient", "sitetoken", "firstcheck"}


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def imports(f):
    out = set()
    for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            out.add(n.module)
            out |= {f"{n.module}.{a.name}" for a in n.names}
    return out


srcs = [f for d in ("editor", "tools", "scrapworld/src") for f in (REPO / d).rglob("*.py")
        if "tests" not in f.relative_to(REPO).parts]
# paths as posix text ("editor/siteclient.py") on every system, so the lists below compare the same on Windows
net_users = sorted(f.relative_to(REPO).as_posix() for f in srcs if imports(f) & NET)
check("only editor/siteclient.py imports network modules", net_users == ["editor/siteclient.py"], net_users)
site_users = sorted(f.relative_to(REPO).as_posix() for f in srcs if imports(f) & SITE and f.stem not in SITE)
check("only editor/sitelink.py, editor/sitepair.py and editor/siteshare.py use the site client",
      site_users == ["editor/sitelink.py", "editor/sitepair.py", "editor/siteshare.py"], site_users)

# ---- a real start, under the guard
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
assert PORT != 8765
cfg = ROOT / "config.json"
cfg.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"),
                               levels_dir=str(ROOT / "levels"), build_dirs_extra=[], install_log=str(ROOT / "log.json"),
                               base_cache_dir=str(ROOT / "base"), tools_dir=str(REPO / "tools"), port=PORT)),
               encoding="utf-8")
report, stop = ROOT / "report.json", ROOT / "stop"
code = f"""
import json, os, sys, threading, time
sys.path.insert(0, {str(EDITOR / "tests")!r}); sys.path.insert(0, {str(EDITOR)!r})
import fakesite
fakesite.guard_network()
sys.argv = ["server.py", "--no-browser", "--port", "{PORT}"]
import server
threading.Thread(target=server.main, daemon=True).start()
t0 = time.time()
while not os.path.exists({str(stop)!r}) and time.time() - t0 < 60:
    time.sleep(0.1)
open({str(report)!r}, "w").write(json.dumps(dict(blocked=fakesite.BLOCKED,
                                                site_loaded=sorted(m for m in ("siteclient",) if m in sys.modules))))
os._exit(0)
"""
env = dict(os.environ, SCRAPEDIT_CONFIG=str(cfg), SCRAPEDIT_PAIRING_DIR=str(ROOT / "pairing"))
env.pop("SCRAPEDIT_NO_START_CHECK", None)                # needs.py sets it for every test: here the check is not off
proc = subprocess.Popen([sys.executable, "-I", "-c", code], env=env, cwd=str(ROOT), stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True)
answered = []
t0 = time.time()
while time.time() - t0 < 30 and len(answered) < 2:
    try:
        for p in ("/", "/api/setup"):
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{p}", timeout=5) as r:
                answered.append((p, r.status))
    except OSError:
        answered.clear()
        time.sleep(0.3)
time.sleep(3)                                            # let the first start run on (it finds no game and stops)
stop.write_text("")
try:
    out, _ = proc.communicate(timeout=30)
except subprocess.TimeoutExpired:
    proc.kill()
    out, _ = proc.communicate()
check("the editor's server started and answered its own page", [s for _, s in answered] == [200, 200],
      (answered, out[-800:]))
rep = json.loads(report.read_text()) if report.exists() else None
check("its start made no lookup and no connection off this computer", rep is not None and rep["blocked"] == [],
      (rep, out[-800:]))
check("and did not load the site client (the check at start waits for the first start)",
      rep is not None and rep["site_loaded"] == [], rep)
check("no pairing folder was made", not (ROOT / "pairing").exists())

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
