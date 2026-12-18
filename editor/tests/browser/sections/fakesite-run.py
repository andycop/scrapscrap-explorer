# SPDX-License-Identifier: GPL-3.0-or-later
"""Helper of the merge section (t15) and of the top bar and pairing window section (fb102): pairs an editor with a
level site and, for "site", runs the editor tests' fake site (editor/tests/fakesite.py) on a free 127.0.0.1 port with
seven-cranes version 2 made by the paired member, so a level whose source.json names it is offered "New version of
<title>". For "code" the fake site runs with no pairing: it gives a pairing code and then answers every poll with
"not allowed yet", so the pairing window shows the code and counts down. Never reaches any other address.

usage: python -I fakesite-run.py REPO PAIRING_DIR site            prints the fake site's origin, then serves until killed
       python -I fakesite-run.py REPO PAIRING_DIR pair ORIGIN     pairs with ORIGIN (an address nothing answers) and exits
       python -I fakesite-run.py REPO PAIRING_DIR code            prints the fake site's origin, then serves until killed
"""
import sys
import time
from pathlib import Path

REPO, PAIRING, MODE = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, str(REPO / "editor" / "tests"))
sys.path.insert(0, str(REPO / "editor"))
import fakesite  # noqa: E402
import sitetoken  # noqa: E402

fakesite.guard_network()
ME = "m_me000001"


def pair(origin):
    sitetoken.TokenStore(PAIRING).save(sitetoken.Pairing(
        site_url=origin, token=sitetoken.Token("swt1_" + "Sh4reT0ken" * 4 + "xyz"), token_id="tk_share001",
        member_id=ME, display_name="Suite maker", scopes=("share", "play"), paired_at="2026-12-15T10:00:00Z"))


if MODE == "pair":
    pair(sys.argv[4])
    sys.exit(0)
FS = fakesite.FakeSite()
if MODE == "code":
    start = dict(fakesite.example("device-start.response"), verification_uri=FS.origin + "/pair", interval=1, expires_in=600)
    start["verification_uri_complete"] = FS.origin + "/pair?code=" + start["user_code"]
    wait = fakesite.error(400, "authorization_pending", "Waiting for you to allow the editor on the site.")
    FS.push("POST", "device/start", *[fakesite.Reply(200, start) for _ in range(20)])
    FS.push("POST", "device/token", *[wait for _ in range(20000)])
    print(FS.origin, flush=True)
    while True:
        time.sleep(3600)
mine = fakesite.example("level-version.response")
mine["maker"] = {"member_id": ME, "display_name": "Suite maker"}
mine["title"] = "Seven cranes on the site"
FS.push("GET", "levels/seven-cranes/versions/2", *[fakesite.Reply(200, mine) for _ in range(50)])
pair(FS.origin)
print(FS.origin, flush=True)
while True:
    time.sleep(3600)
