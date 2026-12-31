# SPDX-License-Identifier: GPL-3.0-or-later
"""Box3D, the physics library the game ships, as the engine of the builder's physics: tools/box3d.py (finding, checking
and loading the library), tools/physics_box3d.py (the tile job on it), physics.settle (which engine runs it) and the
build's log line and warning (tools/build_level.py).

  1. the structs tools/box3d.py declares have the sizes and field offsets the C compiler gives them, for Box3D 0.1 (the
     game's) and 0.2, and its quaternions agree with scipy's (no library needed)
  2. find() picks the library out of a scrapscrap_Data folder laid out as the Linux or the Windows build has it, and
     none on macOS; usable() says why it gives none: no game folder, the Windows build's folder seen from Linux, no
     library there, SCRAPSCRAP_BOX3D=off, a path that doesn't exist, a library that isn't Box3D, a file that isn't a
     library
  3. the game's library: usable() takes it (Box3D 0.1.0), load() keeps one per file, probe() lets it go again; read
     with Box3D 0.2's structs, each of the three structs checked is found misread
  4. boxes dropped onto flat ground and onto a slope come to rest on it on Box3D (none under it, none hanging above
     what is under it, none deep in another, those on the ground on it and not 5 mm above it) and the info names the
     engine; the contact forces on a box resting on a box carry their weight (the pin rule compares the two; Box3D 0.1
     counts each impulse twice); boxes on a twisted cell rest on the height field's triangles, which the ground guard
     measures against (physics_box3d.ground_tri), not on the bilinear grid; a barrel rolling across the ground is held
     back by the rolling friction (physics_box3d.inner_radius sets it per piece); test_physics's scenes come out on
     Box3D as they do there; the same boxes without Box3D come to rest on MuJoCo
  5. a library that isn't a usable Box3D (not Box3D, not there): the physics runs again on MuJoCo, with MuJoCo's own
     result, and the info says why
  6. the same scene twice gives the same result to the bit, and piles over several tiles, some boxes resting across a
     tile border, the same with 1 and with 3 processes (a tile doesn't depend on which process ran it, or on what that
     process ran before) and when each pass waits for the whole of the one before; and so with the parts of the game's
     settle code that SCRAPEDIT_YARD switches on (issue #131), which are off when it is not set, stop with an error on
     an unknown name or without Box3D, never take tiles saved without them, and bring the same boxes to rest
  7. one process runs more tiles than Box3D holds worlds at once: each tile's world is freed, also when its job fails
  8. the build's warning when the physics can't run still starts with the texts editor/static/js/problems.js reads
     back, and carries Box3D's note; the build log's engine for the game's library, another one (SCRAPSCRAP_BOX3D) and
     MuJoCo

The Box3D parts skip without the game's library for this system (the game folder in editor/config.json; the editor
uses Box3D on Linux and Windows), the MuJoCo parts without MuJoCo. With SCRAPSCRAP_BOX3D naming another library, the
boxes of 4 come to rest on that one too, its contact forces carry their weight, boxes rest on its triangles and a
barrel rolling on it is held back. Writes only to a temporary folder. Under a minute.

Run: python -I editor/tests/test_box3d.py
"""
import contextlib
import ctypes as C
import os
import re
import shutil
import sys
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
EDITOR = HERE.parent
sys.path[:0] = [str(HERE), str(EDITOR.parent / "tools")]
import needs  # noqa: E402
import box3d as B3  # noqa: E402
import physics as PH  # noqa: E402
import physics_box3d as PB  # noqa: E402

failures, passed, SKIPPED = [], 0, []


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def skip(what, why):
    SKIPPED.append(what)
    print(f"  skip  {what}: {why}")


@contextlib.contextmanager
def env(value):
    """SCRAPSCRAP_BOX3D set to value (None: not set) for a while."""
    saved = os.environ.pop(B3.ENV, None)
    if value is not None:
        os.environ[B3.ENV] = value
    try:
        yield
    finally:
        os.environ.pop(B3.ENV, None)
        if saved is not None:
            os.environ[B3.ENV] = saved


@contextlib.contextmanager
def system(name):
    """box3d's view of the system the editor runs on: "linux", "win32" or "darwin"."""
    saved = B3._system
    B3._system = lambda: name
    try:
        yield
    finally:
        B3._system = saved


ROOT = needs.temp_root("box3d-test-")
GAME = needs.game_dir()
LIB, VERSION, NOTE = B3.usable(GAME, env="")              # the game's own library, whatever SCRAPSCRAP_BOX3D says
MJ = PH.mujoco is not None
try:
    from numpy._core import _multiarray_umath as _mu      # numpy 2
except ImportError:                                        # numpy 1
    from numpy.core import _multiarray_umath as _mu
NOT_BOX3D = _mu.__file__                                   # a shared library on every system, and not Box3D

print("the structs, as the C compiler lays them out")
# sizeof (a size) and offsetof (a field) of the structs tools/box3d.py declares, for Box3D 0.1 and 0.2: printed by a
# small C program built (gcc, x86_64 Linux) against include/box3d/box3d.h of https://github.com/erincatto/box3d at its
# tag v0.1.0 (the game's version, docs/game-facts.md) and at commit 804557e of its main branch (0.2).
LAYOUT = """
b3Vec3 size                            12   12
b3Quat size                            16   16
b3Transform size                       28   28
b3WorldId size                          4    4
b3BodyId size                           8    8
b3ShapeId size                          8    8
b3ContactId size                       12   12
b3Capacity size                        20   20
b3Filter size                          24   24
b3SurfaceMaterial size                 40   40
b3SurfaceMaterial.friction              0    0
b3SurfaceMaterial.rollingResistance     8    8
b3SurfaceMaterial.userMaterialId       24   24
b3SurfaceMaterial.customColor          32   32
b3WorldDef size                       144  152
b3WorldDef.gravity                      0    0
b3WorldDef.contactHertz                20   28
b3WorldDef.contactSpeed                28   36
b3WorldDef.maximumLinearSpeed          32   40
b3WorldDef.frictionCallback            40   48
b3WorldDef.enableSleep                 56   64
b3WorldDef.enableContinuous            57   65
b3WorldDef.workerCount                 60   68
b3WorldDef.enqueueTask                 64   72
b3WorldDef.userDebugShapeContext      112  120
b3WorldDef.capacity                   120  128
b3WorldDef.internalValue              140  148
b3BodyDef size                        104  112
b3BodyDef.type                          0    0
b3BodyDef.position                      4    4
b3BodyDef.rotation                     16   16
b3BodyDef.linearVelocity               32   32
b3BodyDef.linearDamping                56   56
b3BodyDef.angularDamping               60   60
b3BodyDef.sleepThreshold               68   68
b3BodyDef.name                         72   80
b3BodyDef.userData                     80   88
b3BodyDef.enableSleep                  94   97
b3BodyDef.isAwake                      95   98
b3BodyDef.isBullet                     96   99
b3BodyDef.enableContactRecycling       99  102
b3BodyDef.internalValue               100  104
b3ShapeDef size                       112  120
b3ShapeDef.userData                     0    8
b3ShapeDef.materials                    8   16
b3ShapeDef.baseMaterial                24   32
b3ShapeDef.density                     64   72
b3ShapeDef.filter                      72   80
b3ShapeDef.enableCustomFiltering       96  104
b3ShapeDef.enableContactEvents         99  107
b3ShapeDef.updateBodyMass             103  111
b3ShapeDef.internalValue              104  116
b3ContactData size                     48   48
b3ContactData.manifolds                32   32
b3ContactData.manifoldCount            40   40
b3ManifoldPoint size                   56   56
b3ManifoldPoint.separation             24   24
b3ManifoldPoint.normalImpulse          32   28
b3ManifoldPoint.totalNormalImpulse     36   32
b3Manifold size                       268  268
b3Manifold.normal                     224  224
b3Manifold.pointCount                 264  264
b3HeightFieldDef size                  48   48
b3HeightFieldDef.scale                 16   16
b3HeightFieldDef.countX                28   28
b3HeightFieldDef.globalMinimumHeight   36   36
b3HeightFieldDef.clockwiseWinding      44   44
"""
FIXED = dict(b3Vec3=B3.Vec3, b3Quat=B3.Quat, b3Transform=B3.Transform, b3WorldId=B3.WorldId, b3BodyId=B3.BodyId,
             b3ShapeId=B3.ShapeId, b3ContactId=B3.ContactId, b3Capacity=B3.Capacity, b3Filter=B3.Filter,
             b3HeightFieldDef=B3.HeightFieldDef)       # the same in every version; the rest come from structs(version)
check("box3d.py has layouts for the table's versions, and no others", sorted(B3.LAYOUTS) == [(0, 1), (0, 2)],
      f"({sorted(B3.LAYOUTS)})")
rows = [ln.split() for ln in LAYOUT.strip().splitlines()]
if C.sizeof(C.c_void_p) != 8:
    skip("the struct layouts", "the table is for 64-bit systems")
else:
    for col, version in ((-2, (0, 1, 0)), (-1, (0, 2))):
        st = dict(FIXED, **{"b3" + k: v for k, v in B3.structs(version).items()})
        wrong = []
        for r in rows:
            s, _, f = r[0].partition(".")
            got = C.sizeof(st[s]) if r[1] == "size" else getattr(st[s], f).offset
            if got != int(r[col]):
                wrong.append(f"{r[0]} {got}, C {r[col]}")
        check(f"Box3D {version[0]}.{version[1]}: the {len(rows)} sizes and offsets", not wrong,
              f"({'; '.join(wrong[:3]) or 'as C has them'})")
# the structs only #131's switches use (box3d.YARD_FUNCTIONS, Box3D 0.1 only), from the same headers at v0.1.0
YARD_LAYOUT = dict(ShapeProxy=(16, dict(count=8, radius=12)), QueryFilter=(32, dict(maskBits=8, id=16, name=24)),
                   RayResult=(64, dict(point=8, normal=20, userMaterialId=32, fraction=40, triangleIndex=44, hit=60)),
                   TreeStats=(8, dict(leafVisits=4)))
if C.sizeof(C.c_void_p) == 8:
    wrong = [s for s, (size, fields) in YARD_LAYOUT.items() if C.sizeof(getattr(B3, s)) != size
             or any(getattr(getattr(B3, s), f).offset != at for f, at in fields.items())]
    check("Box3D 0.1: the structs of its casts (#131)", not wrong, f"({', '.join(wrong) or 'as C has them'})")
q = np.random.default_rng(3).normal(size=(200, 4))
turns = list(Rotation.from_quat(q / np.linalg.norm(q, axis=1, keepdims=True)).as_matrix()) + \
    [np.diag(d) for d in ((1.0, -1.0, -1.0), (-1.0, 1.0, -1.0), (-1.0, -1.0, 1.0))]   # (and half turns about x, y, z)
worst = 0.0
for Rm in turns:
    bq = PB._quat(Rm)
    mine, ref = np.array([bq.v.x, bq.v.y, bq.v.z, bq.s]), Rotation.from_matrix(Rm).as_quat()   # (x, y, z, w)
    worst = max(worst, min(np.abs(mine - ref).max(), np.abs(mine + ref).max()), np.abs(PB._rot(bq) - Rm).max())
check("rotations to Box3D's quaternions and back, as scipy has them", worst < 2e-6, f"(largest difference {worst:.1e})")

print("finding the library, and why not")


def game_folder(name, *files):
    """A scrapscrap_Data folder of our own with these files under it (text, not libraries)."""
    d = ROOT / name / "scrapscrap_Data"
    (d / "Plugins").mkdir(parents=True)
    for rel in files:
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text("not a library\n", encoding="utf-8")
    return d


LIN = game_folder("linux", "Plugins/libbox3d.so")
LIN64 = game_folder("linux-x86_64", "Plugins/x86_64/libbox3d.so")
WIN = game_folder("windows", "Plugins/x86_64/box3d.dll", "Plugins/x86_64/box3d_d.dll")    # as the Windows build has it
WIN_FLAT = game_folder("windows-flat", "Plugins/box3d.dll")
NONE = game_folder("none", "Plugins/libsteam_api.so")
ALL = game_folder("all", "Plugins/libbox3d.so", "Plugins/x86_64/libbox3d.so", "Plugins/x86_64/box3d.dll")
with system("linux"):
    check("Linux: Plugins/libbox3d.so", B3.find(LIN) == LIN / "Plugins" / "libbox3d.so", f"({B3.find(LIN)})")
    check("Linux: Plugins/x86_64/libbox3d.so", B3.find(LIN64) == LIN64 / "Plugins" / "x86_64" / "libbox3d.so")
    check("Linux: Plugins/ first", B3.find(ALL) == ALL / "Plugins" / "libbox3d.so", f"({B3.find(ALL)})")
    check("Linux: none in the Windows build's folder, none without a folder",
          B3.find(WIN) is None and B3.find(None) is None and B3.find("") is None)
with system("win32"):
    check("Windows: Plugins/x86_64/box3d.dll", B3.find(WIN) == WIN / "Plugins" / "x86_64" / "box3d.dll", f"({B3.find(WIN)})")
    check("Windows: Plugins/box3d.dll", B3.find(WIN_FLAT) == WIN_FLAT / "Plugins" / "box3d.dll")
    check("Windows: none in the Linux build's folder", B3.find(LIN) is None)
with system("darwin"):
    r = B3.usable(ALL, env="")
    check("macOS: none, even with libraries there", B3.find(ALL) is None and r[:2] == (None, None) and "this system" in r[2],
          f"({r[2]})")
with system("linux"):
    for what, args, want in (("no game folder", (None, ""), "no game folder set"),
                             ("the Windows build's folder seen from Linux", (WIN, ""), "Windows build's library (box3d.dll)"),
                             ("no library in the game's folder", (NONE, ""), "no Box3D library for this system"),
                             (f"{B3.ENV}=off", (LIN, "off"), f"turned off ({B3.ENV}=off)"),
                             (f"{B3.ENV}=' OFF '", (LIN, " OFF "), "turned off"),
                             (f"{B3.ENV}: a path that doesn't exist", (LIN, str(ROOT / "nowhere" / "libbox3d.so")),
                              "no such file"),
                             (f"{B3.ENV}: a library that isn't Box3D", (None, NOT_BOX3D), "is not a Box3D library"),
                             ("a file that isn't a library", (LIN, ""), "libbox3d.so would not load")):
        r = B3.usable(*args)
        check(f"{what}: no library, and the note says why", r[:2] == (None, None) and want in r[2], f"({r[2]})")
    if os.name == "posix" and os.geteuid() != 0:               # (permissions don't hold a superuser back)
        LOCKED = game_folder("locked", "Plugins/libbox3d.so")
        (LOCKED / "Plugins").chmod(0)
        try:
            r, raised = B3.usable(LOCKED, env=""), None
        except Exception as e:  # noqa: BLE001
            r, raised = (None, None, ""), f"{type(e).__name__}: {e}"
        finally:
            (LOCKED / "Plugins").chmod(0o755)
        check("a game folder it can't read: no library, a note, and no error", raised is None and r[:2] == (None, None)
              and bool(r[2]), f"({raised or r[2]})")
    with env("off"):
        r, over_off = B3.usable(LIN), B3.overridden()
    with env(NOT_BOX3D):
        over_lib = B3.overridden()
check(f"{B3.ENV} read from the environment: off, or another library", "turned off" in r[2] and not over_off and over_lib,
      f"({r[2]})")
check("overridden(): only by a path", not B3.overridden("") and not B3.overridden(" Off ") and B3.overridden("/x/libbox3d.so"))

print("the game's library")
if LIB is None:
    if B3.find(GAME) is not None:                          # there, but the editor can't use it: that fails
        check("usable() takes the game's library", False, f"({B3.find(GAME)}: {NOTE})")
    skip("the parts on the game's Box3D", NOTE)
else:
    check("usable() takes it: Box3D 0.1.0, no note", (LIB, VERSION, NOTE) == (B3.find(GAME), (0, 1, 0), ""),
          f"({LIB}, {B3.name(VERSION)})")
    B = B3.load(LIB)
    same = LIB.parent / ".." / LIB.parent.name / LIB.name  # the same file, spelt another way
    check("load() keeps one per file", B is B3.load(str(LIB)) and B is B3.load(same)
          and (B.version, B.name) == (VERSION, "Box3D 0.1.0"))
    wrong = B3.misread(C.CDLL(str(LIB)), (0, 2, 0))
    check("read with Box3D 0.2's structs: each one checked is found misread", wrong == ["WorldDef", "BodyDef", "ShapeDef"],
          f"({wrong})")
    copy = ROOT / "copy" / LIB.name
    copy.parent.mkdir()
    shutil.copyfile(LIB, copy)
    v = B3.probe(copy)
    if sys.platform.startswith("linux"):
        maps = Path("/proc/self/maps").read_text(encoding="utf-8", errors="replace")
        check("probe() lets the library go again", v == VERSION and os.path.realpath(copy) not in maps
              and os.path.realpath(LIB) in maps, "(a copy of it is no longer mapped after probe(); the one load() keeps is)")
    else:
        try:
            copy.unlink()
            gone = True
        except OSError:
            gone = False
        check("probe() lets the library go again", v == VERSION and gone, "(a copy of it can be deleted after probe())")

print("boxes dropped onto the ground come to rest on it")
CUBE = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)], float)
TRIS = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                 [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int64)
MESH = (CUBE, TRIS, np.array([0, 8]), np.array([0, 12]))      # one mesh: a unit box, sized by each piece's scale
GEO = (-60.0, -60.0, 1.0)                                       # 120 m square, 1 m cells
FLAT = np.zeros((121, 121))
_x = np.arange(121) + GEO[0]
SLOPE = 0.12 * _x[None, :] - 0.04 * _x[:, None]                 # rows along z, columns along x


def flat(x, z):
    return np.zeros_like(np.asarray(x, float))


def slope(x, z):                                                # SLOPE's ground: 12 cm up a metre along x, 4 down along z
    return 0.12 * np.asarray(x, float) - 0.04 * np.asarray(z, float)


def settle(P, SC, R=None, H=FLAT, movable=None, **kw):
    """physics.settle on boxes: pivots P (their centres), sizes SC, rotations R; in one process unless told otherwise."""
    P, SC = np.array(P, float), np.array(SC, float)
    R = np.stack([np.eye(3)] * len(P) if R is None else R)
    kw.setdefault("workers", 1)
    kw.setdefault("log", lambda s: None)
    return PH.settle(P, R, SC, np.zeros(len(P), np.int64), MESH, H, GEO, list(range(len(P))) if movable is None else movable,
                     **kw)


def span(c, Rm, h, x, z):
    """Where the vertical line through (x, z) runs through a box (centre c, its axes the columns of Rm, half sizes h):
    (bottom, top), or None."""
    a, b = Rm.T @ (np.array([x, 0.0, z]) - c), Rm[1]       # the line's point at height 0 and its direction, box frame
    lo, hi = -np.inf, np.inf
    for k in range(3):
        if abs(b[k]) < 1e-12:
            if abs(a[k]) > h[k]:
                return None
        else:
            t0, t1 = sorted(((-h[k] - a[k]) / b[k], (h[k] - a[k]) / b[k]))
            lo, hi = max(lo, t0), min(hi, t1)
    return (lo, hi) if lo <= hi else None


def overlap(c1, R1, h1, c2, R2, h2):
    """How deep two boxes overlap: the least overlap along the 15 axes that could part them (0: apart)."""
    least = np.inf
    for u in [R1[:, i] for i in range(3)] + [R2[:, i] for i in range(3)] + \
            [np.cross(R1[:, i], R2[:, j]) for i in range(3) for j in range(3)]:
        n = np.linalg.norm(u)
        if n < 1e-9:
            continue
        u = u / n
        o = h1 @ np.abs(R1.T @ u) + h2 @ np.abs(R2.T @ u) - abs((c2 - c1) @ u)
        if o <= 0:
            return 0.0
        least = min(least, o)
    return least


def at_rest(P, R, SC, ground):
    """Boxes at pivots P (their centres), rotations R, sizes SC on ground(x, z): how far the deepest corner reaches under
    the ground, the gap under each box (from its lowest corner down to the ground or to a box under it, or from its
    underside down to a corner of a smaller box under it) and the deepest overlap of two boxes (m)."""
    SC = np.asarray(SC, float)
    h = SC / 2
    cs = np.einsum("vj,nij->nvi", CUBE, R * SC[:, None, :]) + P[:, None, :]
    lo, hi = cs.min(1), cs.max(1)
    under = max(0.0, max(float((ground(c[:, 0], c[:, 2]) - c[:, 1]).max()) for c in cs))
    gaps = np.empty(len(P))
    for i, c in enumerate(cs):
        near = [j for j in np.flatnonzero((lo[:, 0] <= hi[i, 0]) & (hi[:, 0] >= lo[i, 0]) & (lo[:, 2] <= hi[i, 2])
                                          & (hi[:, 2] >= lo[i, 2])) if j != i]
        best = np.inf
        for x, y, z in c:
            top = float(ground(x, z))
            for j in near:
                s = span(P[j], R[j], h[j], x, z)
                if s is not None and s[1] <= y + 0.05:       # (a box under this corner, not over it)
                    top = max(top, s[1])
            best = min(best, y - top)
        for j in near:                                       # (a box wider than the one it lies on: its corners overhang)
            for x, y, z in cs[j]:
                s = span(P[i], R[i], h[i], x, z)
                if s is not None and y <= s[0] + 0.05:
                    best = min(best, s[0] - y)
        gaps[i] = best
    deep = max([overlap(P[i], R[i], h[i], P[j], R[j], h[j]) for i in range(len(P)) for j in range(i)
                if (lo[i] <= hi[j]).all() and (lo[j] <= hi[i]).all()], default=0.0)
    return under, gaps, deep


UNDER, GAP, DEEP = 0.02, 0.03, 0.02     # m: at rest, a box reaches at most this far under the ground, hangs at most this
                                        # far above what is under it, and reaches at most this far into another box


def rests(label, P, R, SC, ground=flat):
    under, gaps, deep = at_rest(P, R, SC, ground)
    check(f"{label}: none under the ground", under <= UNDER, f"(deepest corner {under * 100:.1f} cm under it)")
    check(f"{label}: none hanging", gaps.max() <= GAP,
          f"(widest gap under a box {gaps.max() * 100:.1f} cm, box {int(gaps.argmax())})")
    check(f"{label}: none deep in another", deep <= DEEP, f"(deepest overlap {deep * 100:.1f} cm)")


def forces_carry(path):
    """A box resting on a box on the ground, on the Box3D library at path: the upward contact force each box feels and
    the weight it carries (N), as physics_box3d reads them for the pin rule."""
    o = dict(PH.DEFAULTS)
    sc = dict(ground=dict(heights=np.zeros((11, 11)), x0=0.0, z0=0.0, cell=1.0), walls=[], boxes=[], tris=[],
              hulls={0: PB._box(np.zeros(3), np.eye(3), np.array([0.5, 0.25, 0.5])),
                     1: PB._box(np.zeros(3), np.eye(3), np.array([0.3, 0.2, 0.3]))})
    E = PB._World(B3.load(path), sc, o)
    try:
        a = E.piece(0, np.array([5.0, 0.3, 5.0]), np.eye(3), True)
        b = E.piece(1, np.array([5.0, 0.8, 5.0]), np.eye(3), True)
        E.step(120)                                             # 2 s
        up = [sum(f * n[1] for _, n, _, _, f in E.contacts(h, forces=True) if n[1] > 0) for h in (a, b)]
    finally:
        E.close()
    upper = 0.6 * 0.4 * 0.6 * o["density"]
    return np.array(up), 9.81 * np.array([1.0 * 0.5 * 1.0 * o["density"] + upper, upper])


def on_triangles(path):
    """Boxes dropped onto one twisted cell (2 m, its far corner 0.4 m up), on the Box3D library at path: how far each
    one's lowest corner is above physics_box3d.ground_tri there, and above the bilinear ground_at (m)."""
    g = dict(heights=np.array([[0.0, 0.0], [0.0, 0.4]]), x0=0.0, z0=0.0, cell=2.0)
    hull = PB._box(np.zeros(3), np.eye(3), np.array([0.1, 0.1, 0.1]))
    E = PB._World(B3.load(path), dict(ground=g, walls=[], boxes=[], tris=[], hulls={0: hull}), dict(PH.DEFAULTS))
    try:
        hs = [E.piece(0, np.array([x, float(PB.ground_at(g, x, z)) + 0.15, z]), np.eye(3), True)
              for x, z in ((0.7, 0.7), (1.3, 1.3), (0.5, 1.2), (1.2, 0.5))]
        E.step(60)                                              # 1 s
        low = np.array([min(hull @ R.T + P, key=lambda c: c[1]) for P, R in (E.pose(h) for h in hs)])
    finally:
        E.close()
    return low[:, 1] - PB.ground_tri(g, low[:, 0], low[:, 2]), low[:, 1] - PB.ground_at(g, low[:, 0], low[:, 2])


def barrel_rolls(path, roll):
    """A barrel (0.7 m across, 1 m long) set rolling at 2 m/s across flat ground, on the Box3D library at path with the
    rolling friction roll (m): how far it rolls in 4 s, and its speed then."""
    o = dict(PH.DEFAULTS, roll=roll)
    a = np.linspace(0.0, 2 * np.pi, 24, endpoint=False)
    barrel = np.array([[0.35 * np.cos(t), 0.35 * np.sin(t), z] for t in a for z in (-0.5, 0.5)])   # its axis along z
    sc = dict(ground=dict(heights=np.zeros((11, 41)), x0=-5.0, z0=-5.0, cell=1.0), walls=[], boxes=[], tris=[],
              hulls={0: barrel})
    E = PB._World(B3.load(path), sc, o)
    try:
        h = E.piece(0, np.array([0.0, 0.36, 0.0]), np.eye(3), True)
        E.B.Body_SetLinearVelocity(E.ids[h], B3.Vec3(2.0, 0.0, 0.0))
        E.B.Body_SetAngularVelocity(E.ids[h], B3.Vec3(0.0, 0.0, -2.0 / 0.35))      # rolling along x
        E.step(240)
        return float(E.pose(h)[0][0]), float(E.velocities([h])[0][0])
    finally:
        E.close()


def boxes(P, R, SC):
    """World boxes (lo, hi) of the boxes, and how far each one's up axis leans from vertical (degrees)."""
    lo, hi = PH.boxes_of(P, R, np.array(SC, float), np.zeros(len(P), np.int64), CUBE, MESH[2])
    return lo, hi, np.degrees(np.arccos(np.clip(R[:, 1, 1], -1, 1)))


# boxes 4 m apart: cubes of 1 and 0.5 m, a slab, a tall box standing, a wide slab with a small box dropped onto it, and
# a cube turned 30° about z (it lands on an edge)
DROP = dict(P=[[0, 1.0, 5], [4, 0.8, 5], [8, 1.5, 5], [12, 1.0, 5], [16, 0.75, 5], [16, 2.6, 5.1], [20, 1.4, 5]],
            SC=[[1, 1, 1], [0.5, 0.5, 0.5], [2, 0.4, 1], [0.6, 1.2, 0.6], [2, 0.5, 2], [0.5, 0.5, 0.5], [0.8, 0.8, 0.8]],
            R=[np.eye(3)] * 6 + [Rotation.from_euler("z", 30, degrees=True).as_matrix()])
SPOTS = ((10, -10), (-10, 10), (20, 15), (-25, -5), (5, 30))      # where the ground grid turned round would be metres off
ON_SLOPE = dict(P=[[x, float(slope(x, z)) + 1.0, z] for x, z in SPOTS], SC=[[0.8, 0.8, 0.8]] * len(SPOTS), H=SLOPE)
if LIB is None:
    skip("boxes coming to rest on Box3D", NOTE)
else:
    P2a, R2a, info = settle(**DROP, box3d=LIB)
    check("Box3D: settle says it ran on the game's library", (info["engine"], info["engine_note"]) == (B3.name(VERSION), ""),
          f"({info['engine']!r}, note {info['engine_note']!r}, ground guard lifts {info.get('ground_guard_lifts')})")
    rests("Box3D, flat ground", P2a, R2a, DROP["SC"])
    lo = boxes(P2a, R2a, DROP["SC"])[0][:5, 1]                  # the bottoms of the five boxes dropped onto the ground
    check("Box3D: the boxes stand on the ground itself, not on Box3D's 5 mm rest offset above it",
          np.abs(lo).max() <= 0.002, f"(bottoms at {np.round(lo * 1000, 1).tolist()} mm)")
    up, carried = forces_carry(LIB)
    check("Box3D: a box resting on a box: the contact forces carry their weight", np.allclose(up, carried, rtol=0.01),
          f"({np.round(up).tolist()} N for {np.round(carried).tolist()} N)")
    slab = np.array([[x, y, z] for x in (-1.0, 1.0) for y in (-0.5, 0.5) for z in (-0.3, 0.3)])
    check("inner_radius: a 2 x 1 x 0.6 box's is 0.3 m", abs(PB.inner_radius(slab) - 0.3) < 1e-9, PB.inner_radius(slab))
    (held, v_held), (free, v_free) = barrel_rolls(LIB, PH.DEFAULTS["roll"]), barrel_rolls(LIB, 0.0)
    check("Box3D: a barrel rolling across the ground is held back by the rolling friction",
          held < 0.8 * free and v_held < v_free and free > 0.5,
          f"({held:.2f} m with it, {free:.2f} m without, in 4 s; then {v_held:.2f} and {v_free:.2f} m/s)")
    tri, bil = on_triangles(LIB)
    check("Box3D: boxes on a twisted cell rest on the height field's triangles (ground_tri), below the bilinear grid",
          np.abs(tri).max() <= 0.002 and bil.min() < -0.04,
          f"(lowest corners {np.round(tri * 1000, 1).tolist()} mm above ground_tri, {np.round(bil * 100, 1).tolist()} cm "
          f"above ground_at)")
    check("Box3D: the small box came to rest on the slab", P2a[5, 1] > 0.6,
          f"(its centre {P2a[5, 1]:.3f} m up, the slab's top {P2a[4, 1] + 0.25:.3f} m)")
    P2, R2, info = settle(**ON_SLOPE, box3d=LIB)
    rests("Box3D, a slope (its x and z the right way round)", P2, R2, ON_SLOPE["SC"], slope)

    print("test_physics's scenes, on Box3D")
    SC = [[2, 1, 2], [3, 0.2, 0.6], [0.9, 0.9, 0.9]]
    P2, R2, info = settle([[0, 0.5, 5], [0.9, 1.102, 5], [2.1, 1.95, 5]], SC, movable=[1, 2], wave=1, box3d=LIB)
    lo, hi, tilt = boxes(P2, R2, SC)
    check("a heavy box landing on a plank's free end tips it off its block", tilt[1] > 15 and lo[2, 1] < 0.05,
          f"(plank tilted {tilt[1]:.0f}°, box bottom at {lo[2, 1]:.2f} m)")
    SC = [[2, 1, 2], [3, 0.2, 0.6], [0.4, 0.4, 0.4], [0.9, 0.9, 0.9], [0.5, 0.5, 0.5]]
    P2, R2, info = settle([[0, 0.5, 5], [0.9, 1.102, 5], [0.3, 1.402, 5], [2.1, 1.95, 5], [10, 3, 5]], SC, movable=[1, 2, 3, 4],
                          wave=1, box3d=LIB)
    lo, hi, tilt = boxes(P2, R2, SC)
    check("the same with a small box at rest on the plank's other end: it still tips", tilt[1] > 15 and lo[3, 1] < 0.05,
          f"(plank tilted {tilt[1]:.0f}°, heavy box bottom at {lo[3, 1]:.2f} m, {info['woken']} woken)")
    SC = [[4, 0.3, 4], [1, 1, 1]]
    P2, R2, info = settle([[0, 1.15, 5], [0, 0.53, 5]], SC, movable=[1], box3d=LIB)
    lo, hi, tilt = boxes(P2, R2, SC)
    check("a box poured 3 cm into a fixed slab above it stays under the slab", hi[1, 1] < 1.05 and lo[1, 1] > -0.05,
          f"(box at y {lo[1, 1]:.2f}..{hi[1, 1]:.2f}, slab from 1.0)")
    block = (np.array([[0.0, 0.5, 5.0]]), np.eye(3)[None], np.array([[1.5, 0.5, 1.5]]))   # fixed, 3 x 1 x 3, top at 1.0
    P2, R2, info = settle([[0.2, 1.6, 5.1]], [[0.8, 0.8, 0.8]], boxes=block, box3d=LIB)
    lo, hi, tilt = boxes(P2, R2, [[0.8, 0.8, 0.8]])
    check("a box poured onto a fixed box rests on it, not in it",
          abs(lo[0, 1] - 1.0) < 0.05 and info["into_fixed_boxes_m"]["max"] <= 0.05,
          f"(bottom at {lo[0, 1]:.3f} m, into the box {info['into_fixed_boxes_m']['max']} m)")
    P2, R2, info = settle([[1.8, 0.45, 5.0]], [[0.8, 0.8, 0.8]], boxes=block, box3d=LIB)    # x 1.4..2.2: 10 cm in
    lo, hi, tilt = boxes(P2, R2, [[0.8, 0.8, 0.8]])
    check("a box poured 10 cm into a fixed box's side is pushed out sideways",
          lo[0, 0] > 1.45 and info["pushed_aside_at_release_m"]["max"] >= 0.1 and info["into_fixed_boxes_m"]["max"] <= 0.05,
          f"(at x {lo[0, 0]:.3f}..{hi[0, 0]:.3f}, the fixed box's side at 1.5; "
          f"pushed aside {info['pushed_aside_at_release_m']['max']} m)")

print("the same boxes without Box3D")
if not MJ:
    skip("the parts on MuJoCo", f"MuJoCo is not installed ({PH.IMPORT_ERROR})")
else:
    P2m, R2m, info = settle(**DROP, engine_note="what usable() said")
    check("box3d=None: MuJoCo, with the note given", info["engine"] == PH.mujoco_name() and info["engine"].startswith("MuJoCo ")
          and info["engine_note"] == "what usable() said", f"({info['engine']!r}, note {info['engine_note']!r})")
    rests("MuJoCo, flat ground", P2m, R2m, DROP["SC"])
if B3.overridden():
    path, version, note = B3.usable(GAME)
    if path is None:
        check(f"{B3.ENV} names a library the physics can use", False, f"({note})")
    else:
        P2, R2, info = settle(**DROP, box3d=path)
        check(f"{B3.ENV}: settle ran on {B3.name(version)}", (info["engine"], info["engine_note"]) == (B3.name(version), ""),
              f"({path})")
        rests(f"{B3.name(version)}, flat ground", P2, R2, DROP["SC"])
        up, carried = forces_carry(path)
        check(f"{B3.name(version)}: a box resting on a box: the contact forces carry their weight",
              np.allclose(up, carried, rtol=0.01), f"({np.round(up).tolist()} N for {np.round(carried).tolist()} N)")
        if version[:2] == (0, 2):
            wrong = B3.misread(C.CDLL(str(path)), (0, 1, 0))
            check("Box3D 0.2.0 read with Box3D 0.1's structs: each one checked is found misread",
                  wrong == ["WorldDef", "BodyDef", "ShapeDef"], f"({wrong})")
        tri, bil = on_triangles(path)
        check(f"{B3.name(version)}: boxes on a twisted cell rest on the height field's triangles (ground_tri)",
              np.abs(tri).max() <= 0.002, f"(lowest corners {np.round(tri * 1000, 1).tolist()} mm above ground_tri)")
        (held, v_held), (free, v_free) = barrel_rolls(path, PH.DEFAULTS["roll"]), barrel_rolls(path, 0.0)
        check(f"{B3.name(version)}: a barrel rolling across the ground is held back by the rolling friction",
              held < 0.8 * free and v_held < v_free and free > 0.5,
              f"({held:.2f} m with it, {free:.2f} m without, in 4 s; then {v_held:.2f} and {v_free:.2f} m/s)")
else:
    print(f"  (with {B3.ENV} naming another Box3D library, these boxes come to rest on that one too)")

print("a library the physics can't use: MuJoCo does it")
if not MJ:
    skip("falling back to MuJoCo", "MuJoCo is not installed")
else:
    for what, lib, want in (("isn't Box3D", NOT_BOX3D, "not a Box3D library"),
                            ("isn't there", ROOT / "nowhere" / "libbox3d.so", "")):
        said, shown = [], []
        P2, R2, info = settle(**DROP, box3d=lib, log=said.append, progress=lambda *a: shown.append(a))
        check(f"a library that {what}: MuJoCo's own result, and the info says Box3D failed",
              info["engine"] == PH.mujoco_name() and info["engine_note"].startswith("Box3D failed")
              and want in info["engine_note"]
              and np.array_equal(P2, P2m) and np.array_equal(R2, R2m), f"({info['engine_note'][:150]})")
        check("  the log says so", any(s.startswith("physics: Box3D failed") for s in said),
              f"({next((s for s in said if 'Box3D' in s), 'not a word')[:100]})")
        check("  the display is told it starts again, on MuJoCo", shown[:1] == [("physics_again", PH.mujoco_name())]
              and len(shown) > 1 and shown[1][0] == "physics", f"({shown[:2]})")

print("the same result every time")
if LIB is None:
    skip("the same result every time", NOTE)
else:
    P2, R2, info = settle(**DROP, box3d=LIB)
    check("the same boxes again: the same to the bit", np.array_equal(P2, P2a) and np.array_equal(R2, R2a),
          f"(largest difference {np.abs(P2 - P2a).max():.1e} m)")
    # leaning columns in nine tiles; and on tile borders a box poured onto a box of a tile simulated later, which holds
    # it up standing where it was poured until its own tile is simulated: the first three were poured a metre in the
    # air, and the box on each falls again with it then (it is watched); the fourth right onto the ground, and the box
    # on it stays (its support points, handed from tile to tile, are read in the right frame; and the box under it
    # stays put, as Box3D's rest offset above the ground is taken off: else it is pushed up 5 mm and wakes the box on
    # it by the pin rule). In the last pair the lower box's tile is simulated first.
    P, SC = [], []
    for (lx, ly, lz), (ux, uz) in (((24.2, 1.5, 10.0), (23.9, 10.0)), ((10.0, 1.5, 24.2), (10.0, 23.9)),
                                   ((24.2, 1.5, -30.0), (23.9, -30.0)), ((24.2, 0.5, -10.0), (23.9, -10.0)),
                                   ((0.2, 1.5, 0.2), (-0.1, -0.1))):
        P += [[lx, ly, lz], [ux, ly + 0.9, uz]]
        SC += [[1.0, 1.0, 1.0], [0.6, 0.6, 0.6]]
    for cx, cz in ((-30, -30), (0, -30), (30, -30), (-30, 0), (0, 0), (30, 0), (-30, 30), (0, 30), (30, 30)):
        for k in range(12):                                     # each box 0.2 m further out
            P.append([cx + 3 + 0.2 * k, 0.3 + 0.62 * k, cz + 3])
            SC.append([0.6, 0.6, 0.6])
    a = settle(P, SC, box3d=LIB)
    b = settle(P, SC, box3d=LIB, workers=3)
    check("piles over several tiles: the same with 1 and with 3 processes", np.array_equal(a[0], b[0])
          and np.array_equal(a[1], b[1]) and a[2]["tiles"] > 1 and b[2]["processes"] == 3,
          f"({a[2]['tiles']} tiles, {b[2]['processes']} processes; largest difference {np.abs(a[0] - b[0]).max():.1e} m)")
    check("  the boxes held up by a later tile's boxes in the air fell again with them, and only those",
          a[2]["simulated_again"] == 3, f"({a[2]['simulated_again']} fell again)")
    w = settle(P, SC, box3d=LIB, overlap=False)
    check("  the same when each pass waits for the whole of the one before", np.array_equal(a[0], w[0])
          and np.array_equal(a[1], w[1]) and w[2]["tiles_started_early"] == 0,
          f"({a[2]['tiles_started_early']} of {a[2]['tiles']} tiles started before the passes before theirs were done; "
          f"largest difference {np.abs(a[0] - w[0]).max():.1e} m)")
    rests("  the piles", a[0], a[1], SC)

print("parts of the game's settle code, switched on by SCRAPEDIT_YARD (issue #131)")


@contextlib.contextmanager
def yard(value):
    """physics.YARD_ENV set to value for a while."""
    saved = os.environ.get(PH.YARD_ENV)
    os.environ[PH.YARD_ENV] = value
    try:
        yield
    finally:
        os.environ.pop(PH.YARD_ENV)
        if saved is not None:
            os.environ[PH.YARD_ENV] = saved


def refused(f):
    """The message of the ValueError f() ends in, or None."""
    try:
        f()
    except ValueError as e:
        return str(e)
    return None


with yard("place,plaice"):
    why = refused(PH.yard_switches)
check("an unknown name is an error that says so", why is not None and "plaice" in why, f"({why})")
with yard("place"):
    why = refused(lambda: settle([[0, 1, 0]], [[1, 1, 1]]))
check("without Box3D they are an error, not left out", why is not None and "Box3D only" in why, f"({why})")
if LIB is None:
    skip("the switches on Box3D", NOTE)
else:
    check("not set: none is on", "yard" not in a[2])
    keep = ROOT / "yard-tiles"
    settle(P, SC, box3d=LIB, cache_dir=keep)
    for on in ("place,under,climb", "place,under,climb,rest"):
        with yard(on):
            y = settle(P, SC, box3d=LIB, cache_dir=keep)
            y3 = settle(P, SC, box3d=LIB, workers=3)
            yw = settle(P, SC, box3d=LIB, overlap=False)
        check(f"{on}: it ran on Box3D with them, and took no tile saved without them", y[2]["engine"] == B3.name(VERSION)
              and y[2]["yard"] == ",".join(sorted(on.split(","))) and y[2]["tiles_reused"] == 0,
              f"({y[2].get('yard')}, {y[2].get('tiles_reused')} tiles reused)")
        check("  the result is another one than without them", not np.array_equal(y[0], a[0]))
        check("  the same with 3 processes, and when each pass waits for the whole of the one before",
              all(np.array_equal(y[0], r[0]) and np.array_equal(y[1], r[1]) for r in (y3, yw)),
              f"(largest difference {max(np.abs(y[0] - r[0]).max() for r in (y3, yw)):.1e} m)")
        rests("  the piles", y[0], y[1], SC)
        up = y[0].copy(); up[2, 1] += 0.1
        check("  (a box lifted 10 cm off what it lies on counts as hanging)", at_rest(up, y[1], SC, flat)[1][2] > GAP)

print("more tiles in one process than Box3D holds worlds at once")
if LIB is None:
    skip("Box3D's worlds freed", NOTE)
else:
    o = dict(PH.DEFAULTS)
    P, R, SC, mi = np.array([[0.0, 1.0, 0.0]]), np.eye(3)[None], np.array([[0.5, 0.5, 0.5]]), np.zeros(1, np.int64)
    lo, hi = PH.boxes_of(P, R, SC, mi, CUBE, MESH[2])
    ukey, key = np.unique(np.round(np.c_[mi, SC], 5), axis=0, return_inverse=True)
    hv = PH.hull_points(CUBE * SC[0], o["hull_tol"])
    wd = ROOT / "world"                                         # the world's arrays, as physics._settle writes them
    wd.mkdir()
    for k, v in dict(P=P, R=R, lo=lo, hi=hi, V=CUBE, vo=MESH[2], H=np.zeros((9, 9)), key=key.ravel(), ukey=ukey, hv=hv,
                     ho=np.array([0, len(hv)]), bc=np.zeros((0, 3)), bR=np.zeros((0, 3, 3)), bh=np.zeros((0, 3)),
                     geo=np.array([-4.0, -4.0, 1.0])).items():
        np.save(wd / f"{k}.npy", v)
    PH._init(str(wd), [], o, LIB)                               # this process as one of the physics' processes, on Box3D
    job = (np.array([0], np.int64), (-3.0, -3.0, 3.0, 3.0), [], [], {}, {})     # a box dropped onto 6 x 6 m of ground
    done, err = [], None
    try:
        for _ in range(200):
            done.append(PH._job(job)[1][0])
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
    check("200 tiles one after another", err is None and all(np.array_equal(p, done[0]) for p in done),
          f"({len(done)} ran" + (f", then {err}" if err else ", all to the same place") + ")")
    B = PH._W["box3d"]
    n_said, held = len(B.warnings), []
    try:                                                        # how many worlds Box3D holds at once (fewer than 200?)
        while len(held) < 300:
            w = B.CreateWorld(C.byref(B.DefaultWorldDef()))
            if w.index1 == 0:
                break
            held.append(w)
    finally:
        for w in held:
            B.DestroyWorld(w)
    check("  more than Box3D holds at once", len(held) < 200,
          f"(it holds {len(held)}" + (f"; it said {B.warnings[n_said]!r}" if len(B.warnings) > n_said else "") + ")")
    bad = (job[0], job[1], [(0, "nowhere", np.eye(3))], [], {}, {})   # fails once its world is made: a static piece's place
    errors = set()
    for _ in range(200):
        try:
            PH._job(bad)
            errors.add("none")
        except Exception as e:  # noqa: BLE001
            errors.add(type(e).__name__)
    check("200 tiles that fail part-way, then one that doesn't", errors == {"ValueError"} and bool(done)
          and np.array_equal(PH._job(job)[1][0], done[0]), f"({', '.join(sorted(errors))})")
    PH._W.clear()

print("the build's warning and log line")
import build_level as BL  # noqa: E402
import physics_check as PC  # noqa: E402
js = (EDITOR / "static" / "js" / "problems.js").read_text(encoding="utf-8")
m_js = re.search(r"^const WITHOUT_PHYSICS = /(.+)/;$", js, re.M)   # the warnings the page leaves to the note above its lists
note = "no Box3D library for this system in the game's folder"
for what, err, state in (("not installed", ModuleNotFoundError("No module named 'mujoco'"), "MuJoCo is not installed"),
                         ("would not load", ImportError("libGL.so.1: cannot open shared object file\nmore"),
                          "MuJoCo is installed but would not load (ImportError: libGL.so.1: cannot open shared object file)")):
    with system("linux"):
        can = PC.check(NONE, env="", mujoco_error=err)
    lines = []
    w = BL.physics_not_run_warning(can, lines.append)
    check(f"MuJoCo {what}, no Box3D: the warning starts with the cause's code, and has both reasons",
          w.startswith("physics: not run [library-missing]: ") and note in w and state in w and w.endswith(PC.LOWERED), f"({w[:140]}...)")
    check("  the editor reads the cause back, and the page leaves the warning to its note",
          PC.cause_of([w]) == ("library-missing", w) and bool(m_js) and re.search(m_js.group(1), w) is not None)
    check("  the build log has it in one line", len(lines) == 1 and lines[0].startswith("physics NOT RUN [library-missing]"), lines)
with env(None):
    game = BL.engine_line(LIN / "Plugins" / "libbox3d.so", (0, 1, 0), "")
with env(str(ROOT / "other" / "libbox3d.so")):
    other = BL.engine_line(ROOT / "other" / "libbox3d.so", (0, 2, 0), "")
mj = BL.engine_line(None, None, note)
check("the log's engine: the game's library", game.startswith("Box3D 0.1.0") and "the game's own library" in game, f"({game})")
check(f"the log's engine: another library ({B3.ENV})", other.startswith("Box3D 0.2.0") and f"from {B3.ENV}" in other,
      f"({other})")
check("the log's engine: MuJoCo, and why not Box3D", mj.startswith(PH.mujoco_name()) and mj.endswith(f"not Box3D: {note}"),
      f"({mj})")
check("physics.available(): MuJoCo, or a Box3D library given", PH.available(LIN) and PH.available(None) == MJ)

print(f"\n{passed} passed, {len(failures)} failed" + (f", SKIPPED: {'; '.join(SKIPPED)}" if SKIPPED else ""))
sys.exit(1 if failures else 0)
