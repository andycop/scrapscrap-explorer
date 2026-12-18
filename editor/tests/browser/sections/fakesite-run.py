# SPDX-License-Identifier: GPL-3.0-or-later
"""Helper of the merge section (t15): pairs an editor with a level site and, for "site", runs the editor tests' fake
site (editor/tests/fakesite.py) on a free 127.0.0.1 port with seven-cranes version 2 made by the paired member, so a
level whose source.json names it is offered "New version of <title>". Never reaches any other address.

usage: python -I fakesite-run.py REPO PAIRING_DIR site            prints the fake site's origin, then serves until killed
       python -I fakesite-run.py REPO PAIRING_DIR pair ORIGIN     pairs with ORIGIN (an address nothing answers) and exits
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
mine = fakesite.example("level-version.response")
mine["maker"] = {"member_id": ME, "display_name": "Suite maker"}
mine["title"] = "Seven cranes on the site"
FS.push("GET", "levels/seven-cranes/versions/2", *[fakesite.Reply(200, mine) for _ in range(50)])
pair(FS.origin)
print(FS.origin, flush=True)
while True:
    time.sleep(3600)
