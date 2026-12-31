# SPDX-License-Identifier: GPL-3.0-or-later
"""Box3D, the physics library the game ships (docs/game-facts.md, F-186), called straight from Python through
ctypes: no compiled glue and nothing to install. Box3D is Erin Catto's, under the MIT licence
(https://github.com/erincatto/box3d). tools/physics_box3d.py simulates with it.

Which library: the game's own for the system the editor runs on (find), unless the environment variable
SCRAPSCRAP_BOX3D says otherwise: "off" never uses Box3D, a file path uses that library instead (a newer Box3D build,
say). usable() applies that and checks the library. When it gives no library the physics runs on MuJoCo, and its note
says why. check() is usable() with a short code for the reason (CODES), which tools/physics_check.py turns into what
the user is told.

The structs below are Box3D's own, field for field, for the versions in LAYOUTS. The library is asked its version
(b3GetVersion returns three ints in every version) before any call that passes a struct, and one this editor has no
layout for, or one built with double precision, is refused (Unusable). Only the functions physics_box3d.py calls are
declared.
"""
import ctypes as C
import os
import sys
from pathlib import Path

ENV = "SCRAPSCRAP_BOX3D"
# the game's library under its scrapscrap_Data folder, per system (the first that exists). The editor doesn't use
# Box3D on macOS yet: it is untested there.
LIBRARIES = {"linux": ("Plugins/libbox3d.so", "Plugins/x86_64/libbox3d.so"),
             "win32": ("Plugins/x86_64/box3d.dll", "Plugins/box3d.dll")}

c_f, c_i, c_u16, c_i16, c_i32, c_u32, c_u64, c_b, c_p = (C.c_float, C.c_int, C.c_uint16, C.c_int16, C.c_int32, C.c_uint32,
                                                         C.c_uint64, C.c_bool, C.c_void_p)
STATIC, KINEMATIC, DYNAMIC = 0, 1, 2                    # b3BodyType
COOKIE = 1152023                                        # B3_SECRET_COOKIE: what b3Default*Def put in internalValue
DEFAULTS = {"WorldDef": ("contactHertz", 30.0), "BodyDef": ("gravityScale", 1.0), "ShapeDef": ("density", 1000.0)}
# the functions physics_box3d.py calls (signatures in Box3D.__init__), and a body's centre of mass by version
FUNCTIONS = ("b3DefaultWorldDef", "b3CreateWorld", "b3DestroyWorld", "b3World_Step", "b3DefaultBodyDef", "b3CreateBody",
             "b3Body_SetType", "b3Body_GetTransform", "b3Body_SetTransform", "b3Body_GetLinearVelocity",
             "b3Body_GetAngularVelocity", "b3Body_SetLinearVelocity", "b3Body_SetAngularVelocity", "b3Body_SetAwake",
             "b3Body_GetContactCapacity", "b3Body_GetContactData", "b3DefaultShapeDef", "b3CreateHull", "b3DestroyHull",
             "b3CreateHullShape", "b3CreateHeightField", "b3DestroyHeightField", "b3CreateHeightFieldShape")
WORLD_CENTER = {(0, 1): "b3Body_GetWorldCenterOfMass", (0, 2): "b3Body_GetWorldCenter"}
# how many times a step counts a contact point's impulse in its totalNormalImpulse: 0.1 adds each substep's in both its
# solve and its relax pass (its own debug draw halves it, physics_world.c), 0.2 once
IMPULSE_COUNTED = {(0, 1): 2, (0, 2): 1}


class Unusable(OSError):
    """A library this editor can't use as Box3D; the message says why, and code which kind of reason it is (CODES)."""
    code = "unknown"


class NotBox3D(Unusable):
    """A file that loads but is not a Box3D library."""
    code = "not-loadable"


# Why check() gives no library, by its code. "off": SCRAPSCRAP_BOX3D=off; "override": SCRAPSCRAP_BOX3D names a file
# that is not there or cannot be used; "unsupported-system": the editor doesn't use Box3D on this system; "no-folder":
# no game folder, or one that is not there; "wrong-system": the game's folder holds only the library of another system;
# "missing": the game's folder has no library; "not-loadable": the file would not load, or is not a Box3D library;
# "unknown": a Box3D this editor has no layout for (its version, its precision, a function, a struct); "check-failed":
# the check itself stopped with an error.
CODES = ("off", "override", "unsupported-system", "no-folder", "wrong-system", "missing", "not-loadable", "unknown",
         "check-failed")


class Version(C.Structure):
    _fields_ = [("major", c_i), ("minor", c_i), ("revision", c_i)]


class Vec3(C.Structure):
    _fields_ = [("x", c_f), ("y", c_f), ("z", c_f)]


class Quat(C.Structure):
    _fields_ = [("v", Vec3), ("s", c_f)]


class Transform(C.Structure):
    _fields_ = [("p", Vec3), ("q", Quat)]


class WorldId(C.Structure):
    _fields_ = [("index1", c_u16), ("generation", c_u16)]


class BodyId(C.Structure):
    _fields_ = [("index1", c_i32), ("world0", c_u16), ("generation", c_u16)]


class ShapeId(C.Structure):
    _fields_ = [("index1", c_i32), ("world0", c_u16), ("generation", c_u16)]


class ContactId(C.Structure):
    _fields_ = [("index1", c_i32), ("world0", c_u16), ("padding", c_i16), ("generation", c_u32)]


# Issue #131, an experiment (physics.YARD_ENV): the world queries and body setters the game's settle recipe needs,
# laid out as in Box3D 0.1.0's own headers (box3d.h, types.h at its tag v0.1.0), declared for 0.1 only (.yard False
# on another version; the switches then stop with an error).
class ShapeProxy(C.Structure):
    _fields_ = [("points", C.POINTER(Vec3)), ("count", c_i), ("radius", c_f)]


class QueryFilter(C.Structure):
    _fields_ = [("categoryBits", c_u64), ("maskBits", c_u64), ("id", c_u64), ("name", C.c_char_p)]


class RayResult(C.Structure):
    _fields_ = [("shapeId", ShapeId), ("point", Vec3), ("normal", Vec3), ("userMaterialId", c_u64), ("fraction", c_f),
                ("triangleIndex", c_i), ("childIndex", c_i), ("nodeVisits", c_i), ("leafVisits", c_i), ("hit", c_b)]


class TreeStats(C.Structure):
    _fields_ = [("nodeVisits", c_i), ("leafVisits", c_i)]


CastResultFcn = C.CFUNCTYPE(c_f, ShapeId, Vec3, Vec3, c_f, c_u64, c_i, c_i, c_p)
MAX_CAST_POINTS = 64                                    # B3_MAX_SHAPE_CAST_POINTS
YARD_FUNCTIONS = {(0, 1): {
    "b3World_CastShape": (TreeStats, [WorldId, Vec3, C.POINTER(ShapeProxy), Vec3, QueryFilter, CastResultFcn, c_p]),
    "b3World_CastRayClosest": (RayResult, [WorldId, Vec3, Vec3, QueryFilter]),
    "b3DefaultQueryFilter": (QueryFilter, []),
    "b3Body_SetLinearDamping": (None, [BodyId, c_f]), "b3Body_SetAngularDamping": (None, [BodyId, c_f])}}


class Capacity(C.Structure):
    _fields_ = [("staticShapeCount", c_i), ("dynamicShapeCount", c_i), ("staticBodyCount", c_i), ("dynamicBodyCount", c_i),
                ("contactCount", c_i)]


class Filter(C.Structure):
    _fields_ = [("categoryBits", c_u64), ("maskBits", c_u64), ("groupIndex", c_i)]


class HeightFieldDef(C.Structure):
    _fields_ = [("heights", C.POINTER(c_f)), ("materialIndices", C.POINTER(C.c_uint8)), ("scale", Vec3), ("countX", c_i),
                ("countZ", c_i), ("globalMinimumHeight", c_f), ("globalMaximumHeight", c_f), ("clockwiseWinding", c_b)]


def _layout_01():
    """The structs that differ between versions, as Box3D 0.1 (the game's) has them."""
    class SurfaceMaterial(C.Structure):
        _fields_ = [("friction", c_f), ("restitution", c_f), ("rollingResistance", c_f), ("tangentVelocity", Vec3),
                    ("userMaterialId", c_u64), ("customColor", c_u32)]

    class WorldDef(C.Structure):
        _fields_ = [("gravity", Vec3), ("restitutionThreshold", c_f), ("hitEventThreshold", c_f), ("contactHertz", c_f),
                    ("contactDampingRatio", c_f), ("contactSpeed", c_f), ("maximumLinearSpeed", c_f),
                    ("frictionCallback", c_p), ("restitutionCallback", c_p), ("enableSleep", c_b), ("enableContinuous", c_b),
                    ("workerCount", c_u32), ("enqueueTask", c_p), ("finishTask", c_p), ("userTaskContext", c_p),
                    ("userData", c_p), ("createDebugShape", c_p), ("destroyDebugShape", c_p), ("userDebugShapeContext", c_p),
                    ("capacity", Capacity), ("internalValue", c_i)]

    class BodyDef(C.Structure):
        _fields_ = [("type", c_i), ("position", Vec3), ("rotation", Quat), ("linearVelocity", Vec3), ("angularVelocity", Vec3),
                    ("linearDamping", c_f), ("angularDamping", c_f), ("gravityScale", c_f), ("sleepThreshold", c_f),
                    ("name", C.c_char_p), ("userData", c_p), ("motionLocks", c_b * 6), ("enableSleep", c_b), ("isAwake", c_b),
                    ("isBullet", c_b), ("isEnabled", c_b), ("allowFastRotation", c_b), ("enableContactRecycling", c_b),
                    ("internalValue", c_i)]

    class ShapeDef(C.Structure):
        _fields_ = [("userData", c_p), ("materials", c_p), ("materialCount", c_i), ("baseMaterial", SurfaceMaterial),
                    ("density", c_f), ("explosionScale", c_f), ("filter", Filter), ("enableCustomFiltering", c_b),
                    ("isSensor", c_b), ("enableSensorEvents", c_b), ("enableContactEvents", c_b), ("enableHitEvents", c_b),
                    ("enablePreSolveEvents", c_b), ("invokeContactCreation", c_b), ("updateBodyMass", c_b),
                    ("internalValue", c_i)]

    class ManifoldPoint(C.Structure):
        _fields_ = [("anchorA", Vec3), ("anchorB", Vec3), ("separation", c_f), ("baseSeparation", c_f),
                    ("normalImpulse", c_f), ("totalNormalImpulse", c_f), ("normalVelocity", c_f), ("featureId", c_u32),
                    ("triangleIndex", c_i), ("persisted", c_b)]
    return SurfaceMaterial, WorldDef, BodyDef, ShapeDef, ManifoldPoint


def _layout_02():
    """The same as Box3D 0.2 has them."""
    class SurfaceMaterial(C.Structure):
        _fields_ = [("friction", c_f), ("restitution", c_f), ("rollingResistance", c_f), ("tangentVelocity", Vec3),
                    ("userMaterialId", c_u64), ("customColor", c_u32), ("padding", c_u32)]

    class WorldDef(C.Structure):
        _fields_ = [("gravity", Vec3), ("restitutionThreshold", c_f), ("restitutionIterations", c_i),
                    ("enableRestitutionPropagation", c_b), ("hitEventThreshold", c_f), ("contactHertz", c_f),
                    ("contactDampingRatio", c_f), ("contactSpeed", c_f), ("maximumLinearSpeed", c_f),
                    ("isotropicInertiaTolerance", c_f), ("frictionCallback", c_p), ("restitutionCallback", c_p),
                    ("enableSleep", c_b), ("enableContinuous", c_b), ("workerCount", c_u32), ("enqueueTask", c_p),
                    ("finishTask", c_p), ("userTaskContext", c_p), ("userData", c_p), ("createDebugShape", c_p),
                    ("destroyDebugShape", c_p), ("userDebugShapeContext", c_p), ("capacity", Capacity), ("internalValue", c_i)]

    class BodyDef(C.Structure):
        _fields_ = [("type", c_i), ("position", Vec3), ("rotation", Quat), ("linearVelocity", Vec3), ("angularVelocity", Vec3),
                    ("linearDamping", c_f), ("angularDamping", c_f), ("gravityScale", c_f), ("sleepThreshold", c_f),
                    ("safetyFactor", c_f), ("name", C.c_char_p), ("userData", c_p), ("fixedRotation", c_b),
                    ("enableSleep", c_b), ("isAwake", c_b), ("isBullet", c_b), ("isEnabled", c_b), ("allowFastRotation", c_b),
                    ("enableContactRecycling", c_b), ("internalValue", c_i)]

    class ShapeDef(C.Structure):
        _fields_ = [("name", C.c_char_p), ("userData", c_p), ("materials", c_p), ("materialCount", c_i),
                    ("baseMaterial", SurfaceMaterial), ("density", c_f), ("explosionScale", c_f), ("filter", Filter),
                    ("enableCustomFiltering", c_b), ("isSensor", c_b), ("enableSensorEvents", c_b),
                    ("enableContactEvents", c_b), ("enableHitEvents", c_b), ("enablePreSolveEvents", c_b),
                    ("invokeContactCreation", c_b), ("updateBodyMass", c_b), ("enableSpeculativeContact", c_b),
                    ("internalValue", c_i)]

    class ManifoldPoint(C.Structure):
        _fields_ = [("anchorA", Vec3), ("anchorB", Vec3), ("separation", c_f), ("normalImpulse", c_f),
                    ("totalNormalImpulse", c_f), ("normalVelocity", c_f), ("baseSeparation", c_f), ("featureId", c_u32),
                    ("triangleIndex", c_i), ("persisted", c_b), ("triangleFeature", C.c_uint8), ("meshFlags", C.c_uint8)]
    return SurfaceMaterial, WorldDef, BodyDef, ShapeDef, ManifoldPoint


LAYOUTS = {(0, 1): _layout_01, (0, 2): _layout_02}      # (major, minor): its structs
KNOWN = " and ".join(f"{a}.{b}" for a, b in LAYOUTS)


def structs(version):
    """The structs of Box3D version (major, minor[, revision]) that differ between versions, as a dict by their names
    without b3: SurfaceMaterial, WorldDef, BodyDef, ShapeDef, ManifoldPoint, Manifold, ContactData."""
    SurfaceMaterial, WorldDef, BodyDef, ShapeDef, ManifoldPoint = LAYOUTS[tuple(version[:2])]()

    class Manifold(C.Structure):
        _fields_ = [("points", ManifoldPoint * 4), ("normal", Vec3), ("twistImpulse", c_f), ("frictionImpulse", Vec3),
                    ("rollingImpulse", Vec3), ("pointCount", c_i)]

    class ContactData(C.Structure):
        _fields_ = [("contactId", ContactId), ("shapeIdA", ShapeId), ("shapeIdB", ShapeId),
                    ("manifolds", C.POINTER(Manifold)), ("manifoldCount", c_i)]
    return dict(SurfaceMaterial=SurfaceMaterial, WorldDef=WorldDef, BodyDef=BodyDef, ShapeDef=ShapeDef,
                ManifoldPoint=ManifoldPoint, Manifold=Manifold, ContactData=ContactData)


def name(version):
    """"Box3D 0.1.0" for version (0, 1, 0)."""
    return "Box3D " + ".".join(str(x) for x in version)


def _system():
    return "win32" if sys.platform == "win32" else "linux" if sys.platform.startswith("linux") else sys.platform


def find(data_dir, system=None):
    """The game's own Box3D library for the system the editor runs on (system: another, as LIBRARIES names them),
    given the game's scrapscrap_Data folder, or None (none there, or a system the editor doesn't use Box3D on)."""
    if not data_dir:
        return None
    for rel in LIBRARIES.get(system or _system(), ()):
        p = Path(data_dir) / rel
        if p.is_file():
            return p
    return None


def _missing(data_dir, system=None):
    """Why find() found nothing: (a few words, its code in CODES)."""
    system = system or _system()
    if system not in LIBRARIES:
        return "the editor doesn't use Box3D on this system yet (untested there)", "unsupported-system"
    if not data_dir:
        return "no game folder set", "no-folder"
    if system == "linux" and any((Path(data_dir) / r).is_file() for r in LIBRARIES["win32"]):
        return ("the game's folder has the Windows build's library (box3d.dll), which Python on Linux can't load",
                "wrong-system")
    if not Path(data_dir).is_dir():
        return "no Box3D library for this system in the game's folder (the folder is not there)", "no-folder"
    return "no Box3D library for this system in the game's folder", "missing"


def _open(path):
    """The library at path, and its version once it passed the checks (Unusable, or OSError: it would not load)."""
    lib = C.CDLL(str(Path(path).absolute()))             # (a bare name would be looked for on the loader's path)
    try:
        return lib, _checked(lib, path)
    except BaseException:
        _close(lib)
        raise


def _checked(lib, path):
    """The library's version, if this editor can use it (Unusable): a Box3D version it has the structs of, single
    precision, every function the physics calls, and the structs' layout as the library fills them in (misread)."""
    try:
        get = lib.b3GetVersion
    except AttributeError:
        raise NotBox3D(f"{Path(path).name} is not a Box3D library (no b3GetVersion)") from None
    get.restype, get.argtypes = Version, []
    v = get()
    version = (v.major, v.minor, v.revision)
    if version[:2] not in LAYOUTS:
        raise Unusable(f"{name(version)}: this editor knows Box3D {KNOWN}")
    dp = getattr(lib, "b3IsDoublePrecision", None)
    if dp is not None:
        dp.restype, dp.argtypes = c_b, []
        if dp():
            raise Unusable(f"{name(version)} built with double precision: this editor needs single precision")
    for fn in FUNCTIONS + (WORLD_CENTER[version[:2]],):
        if not hasattr(lib, fn):
            raise Unusable(f"{name(version)} has no {fn}")
    bad = misread(lib, version)
    if bad:
        raise Unusable(f"{name(version)}: its b3{bad[0]} isn't laid out as this editor's Box3D {version[0]}.{version[1]}")
    return version


def misread(lib, version):
    """The structs of library lib (a ctypes.CDLL) that this editor's structs for Box3D version would misread, of
    b3WorldDef, b3BodyDef and b3ShapeDef: b3Default*Def put COOKIE in their last field and the value in DEFAULTS in one
    field before it. (A struct read longer than the library's own ends in bytes the library never wrote, which can hold
    a cookie left by an earlier call: the default value is still wrong then.)"""
    st, bad = structs(version), []
    for k in ("WorldDef", "BodyDef", "ShapeDef"):
        class Roomy(C.Structure):                       # room to spare: a bigger struct than expected can't overrun
            _fields_ = [("s", st[k]), ("spare", C.c_byte * 4096)]   # (returned through a pointer either way)
        f = getattr(lib, f"b3Default{k}")
        f.restype, f.argtypes = Roomy, []
        d, (field, value) = f().s, DEFAULTS[k]
        if d.internalValue != COOKIE or getattr(d, field) != value:
            bad.append(k)
    return bad


def _close(lib):
    """Let go of a library opened only to look at it: Windows keeps a loaded DLL's file from being replaced (the game
    updating while the editor runs)."""
    try:
        import _ctypes
        (_ctypes.FreeLibrary if sys.platform == "win32" else _ctypes.dlclose)(lib._handle)
    except Exception:                                   # noqa: BLE001 (it then stays loaded: harmless)
        pass


def probe(path):
    """The version of the Box3D library at path, after the checks load() makes (Unusable, or OSError: it would not
    load). The library is let go again."""
    lib, version = _open(path)
    _close(lib)
    return version


def overridden(env=None):
    """Whether SCRAPSCRAP_BOX3D (env: its value, None: the environment's) names a library to use instead of the
    game's."""
    env = (os.environ.get(ENV, "") if env is None else env).strip()
    return bool(env) and env.lower() != "off"


def usable(data_dir, env=None):
    """(path, version, note): the Box3D library the physics will use and its version, or (None, None, why not).
    env: SCRAPSCRAP_BOX3D's value (None: the environment's). The note is "" when Box3D will be used. Never raises: a
    check that fails (a folder it can't read, say) means no Box3D."""
    return check(data_dir, env)[:3]


def check(data_dir, env=None, system=None):
    """usable(), with the kind of reason: (path, version, note, code). code is "" when Box3D will be used, else one
    of CODES. system: look for the game's library of another system than the one the editor runs on (as LIBRARIES
    names them; for tests). Never raises. Loads the library to look at it and lets it go again; writes nothing."""
    try:
        env = (os.environ.get(ENV, "") if env is None else env).strip()
        if env.lower() == "off":
            return None, None, f"turned off ({ENV}=off)", "off"
        if env:
            path = Path(env).expanduser().absolute()
            if not path.is_file():
                return None, None, f"{ENV}={env}: no such file", "override"
        else:
            path = find(data_dir, system)
            if path is None:
                return (None, None) + _missing(data_dir, system)
        try:
            return path, probe(path), "", ""
        except Unusable as e:
            return None, None, str(e), "override" if env else e.code
        except OSError as e:
            return None, None, f"{path.name} would not load ({_first_line(e)})", "override" if env else "not-loadable"
    except Exception as e:                              # noqa: BLE001 (then the physics goes by MuJoCo)
        return None, None, f"the check for a Box3D library failed ({_first_line(e)})", "check-failed"


def _first_line(e):
    return f"{str(e).splitlines()[0] if str(e) else type(e).__name__}"


_LOADED = {}


def load(path):
    """The Box3D library at path, loaded and kept for the life of the process (once per path)."""
    key = str(Path(path).resolve())
    if key not in _LOADED:
        _LOADED[key] = Box3D(path)
    return _LOADED[key]


LogFcn = C.CFUNCTYPE(None, C.c_char_p)


class Box3D:
    """One loaded library: .version, .name, the version's structs, and its C functions with their argument and
    result types set, by their names without b3 (b3CreateWorld: .CreateWorld). Box3D's warnings (a hull over its
    corner limit, say) go to .warnings (the first 100), not to the console."""

    def __init__(self, path):
        L, self.version = _open(path)
        self.name = name(self.version)
        for k, v in structs(self.version).items():
            setattr(self, k, v)
        ContactData = self.ContactData
        P = C.POINTER
        sig = {
            "b3DefaultWorldDef": (self.WorldDef, []), "b3CreateWorld": (WorldId, [P(self.WorldDef)]),
            "b3DestroyWorld": (None, [WorldId]), "b3World_Step": (None, [WorldId, c_f, c_i]),
            "b3DefaultBodyDef": (self.BodyDef, []), "b3CreateBody": (BodyId, [WorldId, P(self.BodyDef)]),
            "b3Body_SetType": (None, [BodyId, c_i]), "b3Body_GetTransform": (Transform, [BodyId]),
            "b3Body_SetTransform": (None, [BodyId, Vec3, Quat]),
            "b3Body_GetLinearVelocity": (Vec3, [BodyId]), "b3Body_GetAngularVelocity": (Vec3, [BodyId]),
            "b3Body_SetLinearVelocity": (None, [BodyId, Vec3]), "b3Body_SetAngularVelocity": (None, [BodyId, Vec3]),
            "b3Body_SetAwake": (None, [BodyId, c_b]),
            "b3Body_GetContactCapacity": (c_i, [BodyId]), "b3Body_GetContactData": (c_i, [BodyId, P(ContactData), c_i]),
            "b3DefaultShapeDef": (self.ShapeDef, []), "b3CreateHull": (c_p, [P(Vec3), c_i, c_i]),
            "b3DestroyHull": (None, [c_p]), "b3CreateHullShape": (ShapeId, [BodyId, P(self.ShapeDef), c_p]),
            "b3CreateHeightField": (c_p, [P(HeightFieldDef)]), "b3DestroyHeightField": (None, [c_p]),
            "b3CreateHeightFieldShape": (ShapeId, [BodyId, P(self.ShapeDef), c_p]),
        }
        assert set(sig) == set(FUNCTIONS)
        for fn, (res, args) in sig.items():                 # (_open checked that each is there)
            f = getattr(L, fn)
            f.restype, f.argtypes = res, args
            setattr(self, fn[2:], f)
        self.WorldCenter = getattr(L, WORLD_CENTER[self.version[:2]])   # a body's centre of mass in the world
        self.impulse_counted = IMPULSE_COUNTED[self.version[:2]]
        self.WorldCenter.restype, self.WorldCenter.argtypes = Vec3, [BodyId]
        yard = YARD_FUNCTIONS.get(self.version[:2], {})     # #131's (see YARD_FUNCTIONS)
        self.yard = bool(yard) and all(hasattr(L, fn) for fn in yard)
        if self.yard:
            for fn, (res, args) in yard.items():
                f = getattr(L, fn)
                f.restype, f.argtypes = res, args
                setattr(self, fn[2:], f)
        self.warnings = []

        def log(msg):
            if len(self.warnings) < 100:
                self.warnings.append(msg.decode("utf-8", "replace") if msg else "")
        self._log = LogFcn(log)                             # kept: Box3D holds the pointer
        set_log = getattr(L, "b3SetLogFcn", None)
        if set_log is not None:
            set_log.restype, set_log.argtypes = None, [LogFcn]
            set_log(self._log)
        self.lib = L
