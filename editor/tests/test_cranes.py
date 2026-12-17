# SPDX-License-Identifier: GPL-3.0-or-later
"""Crane pad rules (tools/crane_rules.py, tools/crane_place.py): a pad may sit any depth below the tower foot (the
head stops at its lowest, the load is released there and falls); a pad more than +7 m above the foot fails.
Needs no game files. Run: python -I editor/tests/test_cranes.py
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
import crane_rules as CR  # noqa: E402
import crane_place as CP  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


lo, hi = CR.pad_height_window()
L = CR.limits()
check("window is -23..+7 m with the shipped settings", (round(lo, 3), round(hi, 3)) == (-23.0, 7.0), (lo, hi))

print("release height and fall")
r = CR.release(-8.6)                                   # Machine_Crane (2) as shipped
check("normal pad: released at pad + clearance + hang", abs(r["head"] - (-8.6 + L["clearance"] + CR.HANG_BUDGET)) < 1e-9, r)
check("normal pad: falls the clearance only", abs(r["fall"] - L["clearance"]) < 1e-9 and not r["clamped_low"], r)
r = CR.release(lo)
check("pad at the window's low end: head just reaches its lowest", abs(r["head"] - L["head_min"]) < 1e-9 and abs(r["fall"] - L["clearance"]) < 1e-9, r)
for pad in (-23.5, -30.0, -60.0):
    r = CR.release(pad)
    check(f"pad {pad:+.1f} m: head clamped at its lowest ({L['head_min']:+.0f} m)", r["clamped_low"] and abs(r["head"] - L["head_min"]) < 1e-9, r)
    check(f"pad {pad:+.1f} m: falls from the lowest release to the pad", abs(r["fall"] - (L["head_min"] - CR.HANG_BUDGET - pad)) < 1e-9, r)
r = CR.release(-30.0, pile_top=-25.0)
check("scrap already on a low pad shortens the fall", abs(r["fall"] - (L["head_min"] - CR.HANG_BUDGET + 25.0)) < 1e-9, r)
r = CR.release(10.0)
check("pad above the window: released below the pad surface (negative fall)", r["fall"] < 0, r)

print("placement checks")
def ground_for(pad_y):
    return lambda x, z: 0.0 if (x, z) == (0.0, 0.0) else pad_y
for pad_y, ok in ((-5.0, True), (-23.0, True), (-24.0, True), (-40.0, True), (-80.0, True), (7.0, True), (7.6, False), (12.0, False)):
    pc = CP.placement((0.0, 0.0), 0.0, (0.0, 34.0), ground_for(pad_y), 0.0, 0.0)
    check(f"pad {pad_y:+.1f} m: {'passes' if ok else 'fails'}, no height warning", (not pc["fails"]) == ok and not any("foot" in w for w in pc["warns"]), pc["fails"] + pc["warns"])
far = lambda pc: any("past the usual range" in w for w in pc["warns"])  # noqa: E731
pc = CP.placement((0.0, 0.0), 0.0, (0.0, 44.1), ground_for(0.0), 0.0, 0.0)
check("pad 44.1 m out: warned as past the usual range", far(pc), pc["warns"])
pc = CP.placement((0.0, 0.0), 0.0, (0.0, 44.1), ground_for(0.0), 0.0, 0.0, shipped_dist=44.1)
check("a crane moved with its pad at its shipped 44.1 m: no warning", not far(pc), pc["warns"])
pc = CP.placement((0.0, 0.0), 0.0, (0.0, 45.0), ground_for(0.0), 0.0, 0.0, shipped_dist=44.1)
check("pad 45 m out, shipped at 44.1 m: warned", far(pc), pc["warns"])
p = CR.plan((0.0, 0.0), (0.0, 34.0), ground_for(-40.0))
check("planner accepts a low pad", not p["problems"], p["problems"])
p = CR.plan((0.0, 0.0), (0.0, 34.0), ground_for(9.0))
check("planner rejects a high pad", any("at most" in m for m in p["problems"]), p["problems"])
check("pad_height_ok", CR.pad_height_ok(-100.0) and CR.pad_height_ok(hi) and not CR.pad_height_ok(hi + 0.1))

print("the editor's limit on added cranes")
import re  # noqa: E402
sys.path.insert(0, str(REPO / "scrapworld" / "src"))
from scrapworld import core as SWC  # noqa: E402
js = (REPO / "editor" / "static" / "js" / "cranes.js").read_text(encoding="utf-8")
m = re.search(r"export const MAX_ADDED_CRANES = (\d+);", js)
check("cranes.js MAX_ADDED_CRANES is scrapworld core.py's", m is not None and int(m.group(1)) == SWC.MAX_ADDED_CRANES,
      (m and m.group(1), SWC.MAX_ADDED_CRANES))
# a level loaded with more than the limit keeps every crane and says so (Validation and a message on load); the
# browser check of the refresh suite loads a level with 33
check("craneIssues warns about a level over the editor's limit", "const over = overLimitIssue();\n  if (over) issues.push(over);" in js
      and "more than the editor's limit of ${MAX_ADDED_CRANES}" in js)
check("syncAddedCranes keeps every added crane (no cut at the limit)", "MAX_ADDED_CRANES" not in js[js.index("export function syncAddedCranes"):js.index("export function nextCraneName")])
mainjs = (REPO / "editor" / "static" / "js" / "main.js").read_text(encoding="utf-8")
check("loading a level over the limit says so", "const over = overLimitIssue();\n  if (over) toast(" in mainjs)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
