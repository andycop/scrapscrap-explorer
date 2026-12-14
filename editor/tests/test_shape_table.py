# SPDX-License-Identifier: GPL-3.0-or-later
"""The shape table (tools/shapes.py ShapeTable): built from the game's templates at base data export (shapes.npz),
switched on per template only through the allow-list (shapes.ACTIVE: the two safe templates and the loose templates
that passed the resting test), and kept off a record whose record half is not its template's rule half.

  1. build_table on made-up templates: every fallback reason, the per-record rule, the resting test
  2. the configured base data holds a table of this format; builds get exactly the allow-list switched on (safes and
     the loose templates that passed the resting test, none untested or failed); the base data export measures the
     original piles on the same boxes (shapes.EXPORT = ACTIVE, base data format 4)
  3. switching on the two safe templates: records with the rule half or the template's own half take it (issue #46);
     the safes' box sits about 0.93 m above the pivot; every other template keeps its record box
  4. on the shipped map, every template the table can use passes the resting test or has too few loose pieces for it
  5. base data without shapes.npz (an older format): no table, builds keep the record box

Reads the configured base data (read only); writes only to a temporary folder.
Run: python -I editor/tests/test_shape_table.py
"""
import shutil
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_shape_table", base=True)

EDITOR = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(EDITOR), str(EDITOR.parent / "tools")]
import compose  # noqa: E402
import paths  # noqa: E402
import shapes as SH  # noqa: E402

passed, failures = 0, []


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def v(x, y, z):
    return {"x": x, "y": y, "z": z}


def tmpl(prim=0, box=(0.5, 0.25, 0.5), off=(0, 0, 0), eul=(0, 0, 0), parts=(), r=0.3, h=1.0, scal=0, rnd=0):
    return dict(primitive=prim, boxHalfExtents=v(*box), cylinderRadius=r, cylinderHeight=h, shapeLocalOffset=v(*off),
                shapeLocalEuler=v(*eul), parts=list(parts), scalableInstances=scal, randomizeBoxSize=rnd)


def part(prim=0, pos=(0, 0, 0), eul=(0, 0, 0), box=(0.5, 0.5, 0.5), r=0.1, h=0.2):
    return dict(Primitive=prim, LocalPosition=v(*pos), LocalEulerAngles=v(*eul), BoxHalfExtents=v(*box),
                CylinderRadius=r, CylinderHeight=h)


print("1. build_table on made-up templates")
T_ = {
    1: ("box_off", tmpl(off=(0, 0.25, 0))),                       # own half rule
    2: ("box_origin", tmpl(off=(0, 0.5, 0))),                     # origin bound rule
    3: ("scal", tmpl(scal=1)),
    4: ("rnd", tmpl(rnd=1)),
    5: ("sphere", tmpl(prim=1)),
    6: ("cmp_off", tmpl(prim=4, off=(0, 1, 0), parts=[part()])),
    7: ("angle45", tmpl(eul=(0, 45, 0))),
    8: ("norule", tmpl()),
    9: ("unused", tmpl()),
    10: ("unreadable", None),
    11: ("tank", tmpl(prim=3, r=1.0, h=6.0, eul=(90, 0, 0))),     # record half ignores the angle
    12: ("cmp", tmpl(prim=4, parts=[part(pos=(1, 0, 0)), part(pos=(-0.5, 0, 0), box=(0.25, 0.25, 0.25))])),
    13: ("sinks", tmpl(off=(0, 0.25, 0))),                       # its pieces lie 0.3 m into the ground
}
recs = [(1, (0.5, 0.25, 0.5))] * 9 + [(1, (0.4, 0.2, 0.4))] + [(2, (0.5, 0.75, 0.5))] * 3 + [(3, (1, 1, 1))] + \
       [(4, (0.5, 0.25, 0.5)), (5, (0.3, 0.3, 0.3)), (6, (0.5, 0.5, 0.5)), (7, (0.5, 0.25, 0.5))] + \
       [(8, (2, 2, 2))] * 2 + [(8, (0.5, 0.25, 0.5))] + [(11, (1, 3, 1))] * 2 + [(12, (1.5, 0.5, 0.5))] * 2 + \
       [(13, (0.5, 0.25, 0.5))] * 30
rt = np.array([t for t, _ in recs]); rh = np.array([h for _, h in recs], float)
# resting: template 13's 30 pieces lie flat with the pivot 0.3 m below the ground at height 0 (true box bottom
# 0.25 - 0.25 - 0.3 = -0.3 m); template 1's 20 loose pieces rest exactly (pivot at 0, true box from 0 to 0.5)
lt = np.array([13] * 30 + [1] * 20)
lp = np.zeros((50, 3)); lp[:30, 1] = -0.3
lR = np.repeat(np.eye(3)[None], 50, 0)
lh = np.tile([0.5, 0.25, 0.5], (50, 1))


def low(c, R, h):
    return c[:, 1] - np.einsum("nij,nj->ni", np.abs(R), h)[:, 1]


tab = SH.build_table(T_, rt, rh, resting=dict(tmpl=lt, piv=lp, R=lR, half=lh, ground=lambda x, z: np.zeros(len(x)), low=low))
st = {str(n): int(s) for n, s in zip(tab.name, tab.status)}
want = {"box_off": 0, "box_origin": 0, "scal": 1, "rnd": 2, "sphere": 3, "cmp_off": 4, "angle45": 5, "norule": 6,
        "unused": 7, "unreadable": 8, "tank": 0, "cmp": 0, "sinks": 10}
check("status of each made-up template", st == want, {k: (st[k], want[k]) for k in want if st[k] != want[k]})
r = tab.row
check("box with an offset: c_local = shapeLocalOffset, half = boxHalfExtents, rule own half",
      np.allclose(tab.c_local[r[1]], [0, 0.25, 0]) and np.allclose(tab.half_true[r[1]], [0.5, 0.25, 0.5])
      and str(tab.rule[r[1]]) == "own half", (tab.c_local[r[1]], tab.half_true[r[1]], tab.rule[r[1]]))
check("box whose records carry the origin bound: rule origin bound (0.5, 0.75, 0.5)",
      str(tab.rule[r[2]]) == "origin bound" and np.allclose(tab.rule_half[r[2]], [0.5, 0.75, 0.5]))
check("cylinder turned 90 degrees about x: half (r, r, h/2), its records' half (r, h/2, r) ignores the angle",
      np.allclose(tab.half_true[r[11]], [1, 1, 3]) and np.allclose(tab.rule_half[r[11]], [1, 3, 1])
      and str(tab.rule[r[11]]) == "own half, angle ignored", (tab.half_true[r[11]], tab.rule_half[r[11]]))
check("compound: the parts' bound in the piece frame (centre 0.375, half 1.125 in x)",
      np.allclose(tab.c_local[r[12]], [0.375, 0, 0]) and np.allclose(tab.half_true[r[12]], [1.125, 0.5, 0.5])
      and str(tab.rule[r[12]]) == "origin bound", (tab.c_local[r[12]], tab.half_true[r[12]]))
check("resting test: a template resting on the ground passes (median 0)", abs(float(tab.rest_med[r[1]])) < 1e-9
      and int(tab.rest_n[r[1]]) == 20, tab.rest_med[r[1]])
check("resting test: a template lying 0.3 m in the ground falls back", abs(float(tab.rest_med[r[13]]) + 0.3) < 1e-9)
rs = tab.record_status(rt, rh)
check("a record of another size than its template's rule half keeps its record box (9)", rs[9] == 9 and (rs[:9] == 0).all())
check("records of fallen back templates carry the template's reason", rs[13] == 1 and rs[14] == 2 and (rs[rt == 13] == 10).all())
check("a template not in the table: 8", tab.record_status([99], [[1, 1, 1]])[0] == 8)
rep = tab.report(rt, rh)
check("the report gives templates and records by reason", any("record half is not the template's rule half" in x and ": 1" in x for x in rep)
      and any("templates falling back, scalable" in x for x in rep), rep)
S = tab.shapes(active={"box_off", "scal"})
check("the allow-list switches on only usable templates it names", sorted(S.table) == [1])
c, h, _ = S.box([1, 1, 2], np.zeros((3, 3)), np.repeat(np.eye(3)[None], 3, 0), [[0.5, 0.25, 0.5], [0.4, 0.2, 0.4], [0.5, 0.75, 0.5]])
check("switched on: a record with the rule half takes the table, another size and other templates keep the record box",
      np.allclose(c, [[0, 0.25, 0], [0, 0, 0], [0, 0, 0]]) and np.allclose(h, [[0.5, 0.25, 0.5], [0.4, 0.2, 0.4], [0.5, 0.75, 0.5]]), (c, h))
check("nothing in the allow-list: the identity table", tab.shapes(active=set()).is_identity)

print("2. the configured base data")
base = compose.load_base()
T = base.shapes
check("the base data holds a shape table of this format", T is not None and (base.dir / SH.FILE).exists())
if T is None:
    print(f"\n{passed} passed, {len(failures)} failed")
    sys.exit(1)
check("the allow-list is the two safe templates and the loose list", SH.ACTIVE == SH.SAFES | SH.LOOSE
      and SH.SAFES == frozenset({"SD_DiskSafe_Large", "SD_DiskSafe_Small"}) and not SH.SAFES & SH.LOOSE, sorted(SH.SAFES))
tnames = [str(n) for n in T.name]
missing = sorted(SH.ACTIVE - set(tnames))
check("every allow-listed template is in this base data's table", not missing, missing)
lrow = [tnames.index(n) for n in sorted(SH.LOOSE) if n in tnames]
check("every loose template on the list is usable and passed the resting test with enough loose pieces",
      all(T.status[i] == SH.OK and T.rest_n[i] >= SH.REST_N and abs(T.rest_med[i]) <= SH.REST_TOL for i in lrow),
      [(tnames[i], int(T.status[i]), int(T.rest_n[i])) for i in lrow if not (T.status[i] == SH.OK and T.rest_n[i] >= SH.REST_N)])
passed_all = sorted(n for i, n in enumerate(tnames) if T.status[i] == SH.OK and T.rest_n[i] >= SH.REST_N)
check("the loose list is every template that passed the resting test (no more, no fewer)", sorted(SH.LOOSE) == passed_all,
      (sorted(set(passed_all) - SH.LOOSE), sorted(SH.LOOSE - set(passed_all))))
untested = sorted(n for i, n in enumerate(tnames) if T.status[i] == SH.OK and T.rest_n[i] < SH.REST_N and n not in SH.SAFES)
check("usable templates with too few loose pieces for the test stay off", not set(untested) & SH.ACTIVE, untested)
check("templates that failed the resting test or fit no rule stay off",
      not {n for i, n in enumerate(tnames) if T.status[i] in (6, 10)} & SH.ACTIVE)
cur = SH.current(T)
on = sorted(str(T.name[T.row[t]]) for t in cur.table)
check("builds get exactly the allow-list switched on, each with its rule half (the safes also with their own half)",
      on == sorted(SH.ACTIVE & set(tnames))
      and all(np.allclose(cur.rule[t], SH.rule_halves(T.name[T.row[t]], T.rule_half[T.row[t]], T.half_true[T.row[t]])) for t in cur.table)
      and all(len(cur.rule[t]) == (2 if str(T.name[T.row[t]]) in SH.SAFES else 1) for t in cur.table), len(on))
check("without a table builds get the identity table", SH.current(None).is_identity)
check("the export measures the original piles on the boxes builds use", SH.EXPORT == SH.ACTIVE)
check("base data of this format was exported with them", paths.BASE_FORMAT >= 4 and base.meta.get("format") == paths.BASE_FORMAT,
      base.meta.get("format"))
with SH.use_override(SH.Shapes.identity()):
    check("a test's override replaces the allow-list", SH.current(T).is_identity)
check("every template the table can use has a rule and finite shape",
      all(np.isfinite(T.c_local[i]).all() and np.isfinite(T.rule_half[i]).all() and str(T.rule[i])
          for i in range(len(T.tmpl)) if T.status[i] == SH.OK))

print("3. the two safe templates switched on")
names = [str(n) for n in T.name]
safes = [n for n in names if n.startswith("SD_DiskSafe")]
check("two safe templates, both usable", len(safes) == 2 and all(T.status[names.index(n)] == SH.OK for n in safes), safes)
for n in safes:
    i = names.index(n)
    check(f"{n}: box about 0.93 m above the pivot, within 5 cm sideways",
          abs(T.c_local[i, 1] - 0.934) < 0.01 and np.hypot(T.c_local[i, 0], T.c_local[i, 2]) < 0.05, T.c_local[i])
S = T.shapes(active=set(safes))
check("only the safe templates are switched on", sorted(S.table) == sorted(int(T.tmpl[names.index(n)]) for n in safes))
i = names.index(safes[0])
rule = T.rule_half[i]
other = rule * 0.5                                       # a size neither form has
c, h, _ = S.box([T.tmpl[i]] * 3, np.zeros((3, 3)), np.repeat(np.eye(3)[None], 3, 0), [rule, T.half_true[i], other])
# Until issue #46 a record with the template's own half (the form three shipped safe records store) kept its record
# box, centred on its position, and was built about 0.9 m high; both forms are records of the same template, so both
# now take its shape (tools/shapes.py rule_halves). Any other size still keeps its record box.
check("a safe record with the rule half or with the template's own half takes the box, one of another size keeps its record box",
      np.allclose(c[0], T.c_local[i]) and np.allclose(h[0], T.half_true[i]) and np.allclose(c[1], T.c_local[i])
      and np.allclose(h[1], T.half_true[i]) and np.allclose(c[2], 0) and np.allclose(h[2], other))
check("record_status agrees: both forms take the table, the other size is status 9",
      list(T.record_status([T.tmpl[i]] * 3, [rule, T.half_true[i], other])) == [SH.OK, SH.OK, 9])
loose_ok = [k for k in range(len(T.tmpl)) if T.status[k] == SH.OK and names[k] in SH.LOOSE
            and not np.allclose(T.rule_half[k], T.half_true[k], atol=SH.HALF_TOL)]
check("a loose template takes only its rule half (the second form is for the safes alone)",
      bool(loose_ok) and T.record_status([T.tmpl[loose_ok[0]]], [T.half_true[loose_ok[0]]])[0] == 9, names[loose_ok[0]] if loose_ok else None)

print("4. the resting test on the shipped map")
tested = (T.status == SH.OK) & (T.rest_n >= SH.REST_N)
check("every usable template with enough loose pieces rests within 5 cm", (np.abs(T.rest_med[tested]) <= SH.REST_TOL).all(),
      [(names[i], float(T.rest_med[i])) for i in np.flatnonzero(tested) if abs(T.rest_med[i]) > SH.REST_TOL])
check("templates that failed it are recorded with that reason", all(abs(T.rest_med[i]) > SH.REST_TOL for i in np.flatnonzero(T.status == 10)))
print(f"        {int(tested.sum())} usable templates tested, {int(((T.status == SH.OK) & ~tested).sum())} usable with fewer "
      f"than {SH.REST_N} loose pieces, {int((T.status == 10).sum())} failed the test")

print("5. base data of an older format (no shapes.npz)")
ROOT = needs.temp_root("scrapedit-shape-table-")
old = ROOT / "base-old"
old.mkdir()
for f in ("meta.json", "height.f32"):
    shutil.copy2(base.dir / f, old / f)
ob = compose.Base(old)
check("no table", ob.shapes is None)
check("builds keep every record box", SH.current(ob.shapes).is_identity)
(old / SH.FILE).write_bytes(b"not a table")
try:
    SH.ShapeTable.load(old)
    check("a damaged shapes.npz is refused", False, "loaded")
except Exception as e:
    check("a damaged shapes.npz is refused (not read as a table)", True, type(e).__name__)
shutil.rmtree(ROOT, ignore_errors=True)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
