# SPDX-License-Identifier: GPL-3.0-or-later
"""Record a build for test_estimate_replay.py: build a level through the editor's own build route (in this process,
with the editor's settings) and write what the Build window's figures are made from, each with its time: when the
build started, the plan (server.progress_plan) and every progress event the builder sends (server.progress_event).
Nothing else is kept: no paths, no game data.

  python -I editor/tests/recorded_builds/record.py <level> <out.json>

Record on a computer that does nothing else meanwhile: the replay takes the times as this computer's normal speed.
"""
import datetime
import json
import sys
import time
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(EDITOR), str(EDITOR / "tests")]
import server as S  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)

name, out = sys.argv[1], Path(sys.argv[2])
rec = {"level": name, "recorded": datetime.date.today().isoformat(), "workers": S.physics_workers(), "events": []}
begin0, plan0, event0 = S.progress_begin, S.progress_plan, S.progress_event


def plain(x):
    return x if isinstance(x, (int, float, str, bool, type(None))) else str(x)


def begin(n):
    begin0(n)
    rec["started"] = S.PROGRESS["started"]


def plan(p):
    rec["events"].append(["plan", time.time(), json.loads(json.dumps(p))])
    plan0(p)


def event(kind, *a):
    rec["events"].append(["event", time.time(), kind, [plain(x) for x in a]])
    event0(kind, *a)


S.progress_begin, S.progress_plan, S.progress_event = begin, plan, event
r = localclient.client(S.app).post(f"/api/levels/{name}/build", json={})
rec["ended"] = time.time()
j = r.get_json(silent=True) or {}
ph = (j.get("summary") or {}).get("physics") or {}
rec["result"] = dict(status=r.status_code, built=j.get("built"), seconds=round(rec["ended"] - rec["started"], 1),
                     physics={k: ph.get(k) for k in ("pieces", "tiles", "tiles_reused", "seconds", "engine")})
head = {k: v for k, v in rec.items() if k != "events"}       # one event a line
out.write_text(json.dumps(head)[:-1] + ',\n "events": [\n' + ",\n".join(json.dumps(e) for e in rec["events"]) + "\n]}\n",
               encoding="utf-8")
print(json.dumps(rec["result"]))
