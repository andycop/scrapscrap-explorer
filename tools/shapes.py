# SPDX-License-Identifier: GPL-3.0-or-later
"""The box the editor's geometry uses for each baked scrap piece, and the way back to the piece record.

A baked piece record holds pos, rot and half (scrap.REC). The editor's geometry (pour, obstacles, checks) works on
boxes given as (centre, R, half). This module maps a record to such a box and a box centre back to a record pos:

    centre = pos + R @ c_local     half = half_true       (Shapes.box)
    pos    = centre - R @ c_local                         (Shapes.pivot)

c_local and half_true come from a table per template (the record's tmpl field). R is the record's rotation in both
directions: rot is never converted. A rigid move applied to the centre moves the pivot the same way, so moved
buildings and riders keep their shape whichever box they are carried in.

The bookkeeping that counts pieces per 1 m cell (scrap.f32, the kept and pour masks, the grid match) stays on the
record pos (the pivot); only geometry uses the box centre.

The real table (ShapeTable) is built from the game's templates when the base data is exported (build_table, called by
editor/export_base.py) and saved there as shapes.npz. Only templates named in ACTIVE take it (the two safe templates);
every other piece keeps the identity table (c_local = 0, half_true = record half), today's behaviour. Structures and
riders keep their record box whatever ACTIVE says (tools/build_level.py). use_override() is for tests only.

What is read and what is measured (evidence for the table):
  READ from the game's files: each SpawnableDefinition's Template (SpawnableBodyTemplate) with primitive, boxHalfExtents,
  cylinderRadius, cylinderHeight, shapeLocalOffset, shapeLocalEuler, parts[] (Primitive, LocalPosition,
  LocalEulerAngles, BoxHalfExtents, CylinderRadius, CylinderHeight), scalableInstances, randomizeBoxSize.
  MEASURED on the shipped map, at every export (build_table): the record half of most records of a template equals
  one half derived from its template (the template's "rule"); with the box built here (record pos = the template's
  pivot, cylinder axis = local y), the lowest pieces of each template with enough loose pieces rest on the ground
  (the resting test). A template that fails either keeps the record box.
  MEASURED (out/shapefix-notes/s2/euler_orders.py): part angles apply x, then y, then z (R = Rz Ry Rx). With it the
  1,138 records of SD_MetalFan01 carry the parts' bound and its lowest pieces rest at -0.015 m; with Unity's order
  (z, x, y) none of them do and they rest at -0.075 m. No other template tells the orders apart by more than 1.3 cm
  of box, and R = Ry Rz Rx fits as well (boxes within 5 mm).
  NOT SEEN in game yet: that the game's collider is this shape.
"""
import contextlib
from pathlib import Path

import numpy as np

FORMAT = 1                     # shapes.npz layout
FILE = "shapes.npz"
HALF_TOL = 0.01                # m: a record takes the table only if its record half is the template's rule half to 1 cm
RULE_MIN = 0.5                 # a template's rule must match more than this share of its records
REST_N, REST_Q, REST_TOL = 20, 0.05, 0.05   # resting test: templates with 20+ loose pieces, their lowest 5 percent,
                               # median lowest box corner within 5 cm of the ground (see build_table)
# Templates whose records take the true box in builds, by name (path ids differ between the Linux and Windows files
# of one game build; names do not). Only the safes: none of their records is a loose piece, so the base data export
# (pile heights, calibration) does not change with them.
ACTIVE = frozenset({"SD_DiskSafe_Large", "SD_DiskSafe_Small"})

# why a template or a record keeps its record box (status codes in shapes.npz; 0: takes the table)
OK = 0
REASONS = {1: "scalable (sized per instance)", 2: "random size", 3: "primitive not measured",
           4: "compound with a shape offset or angle", 5: "shape angle not a multiple of 90 degrees",
           6: "record half fits no rule", 7: "no records", 8: "template not readable or not in the table",
           9: "record half is not the template's rule half (second size)",
           10: "its box does not rest on the ground (resting test)"}


class Shapes:
    """A table template id -> (c_local[3], half_true[3]), optionally with the record half each template's records must
    carry to take it (rule). A template not in the table, and a record whose half is not its template's rule half
    (to HALF_TOL), keeps its record box (c_local 0, half_true = record half)."""

    def __init__(self, table=None, rule=None):
        self.table, self.rule = {}, {}
        for t, (c, h) in (table or {}).items():
            c, h = np.asarray(c, np.float64).reshape(3), np.asarray(h, np.float64).reshape(3)
            assert np.isfinite(c).all() and np.isfinite(h).all() and (h > 0).all(), f"template {t}: bad shape"
            self.table[int(t)] = (c, h)
        for t, r in (rule or {}).items():
            assert int(t) in self.table, f"template {t}: rule without a shape"
            self.rule[int(t)] = np.asarray(r, np.float64).reshape(3)

    @classmethod
    def identity(cls):
        """Every piece keeps its record box (behaviour of the editor before shapes)."""
        return cls()

    @classmethod
    def with_override(cls, table):
        """For tests: a made-up table {tmpl: (c_local, half_true)}."""
        return cls(table)

    @property
    def is_identity(self):
        return not self.table

    def local(self, tmpl, rec_half, use=None):
        """(c_local, half) per piece in the piece frame. use (bool per piece, optional): pieces that take the table;
        the others keep their record box (c_local 0, record half)."""
        tmpl = np.asarray(tmpl, np.int64)
        rec_half = np.asarray(rec_half, np.float64)
        c = np.zeros((len(tmpl), 3))
        h = rec_half.copy()
        if self.table:
            take = np.ones(len(tmpl), bool) if use is None else np.asarray(use, bool)
            for t, (ct, ht) in self.table.items():
                m = take & (tmpl == t)
                if t in self.rule:
                    m &= rule_match(rec_half, self.rule[t])
                if m.any():
                    c[m] = ct
                    h[m] = ht
        return c, h

    def box(self, tmpl, piv, R, rec_half, use=None):
        """(centre, half, c_local) per piece from the record pos (pivot), rotation rows R and record half."""
        c, h = self.local(tmpl, rec_half, use)
        return to_centre(piv, R, c), h, c

    def pivot(self, tmpl, centre, R, rec_half, use=None):
        """Record pos per piece from a box centre; the inverse of box() for the same pieces and use."""
        c, _ = self.local(tmpl, rec_half, use)
        return to_pivot(centre, R, c)


def world_offset(R, c_local):
    """R @ c_local per piece (rows of R as in scrap.rot_rows)."""
    return np.einsum("nij,nj->ni", np.asarray(R, np.float64), np.asarray(c_local, np.float64))


def _shift(p, R, c_local, sign):
    """p + sign * R @ c_local, leaving p untouched (bit for bit, signed zeros too) where c_local is 0."""
    p = np.array(p, np.float64)
    c_local = np.asarray(c_local, np.float64)
    m = c_local.any(axis=-1)
    if m.any():
        p[m] += sign * world_offset(np.asarray(R)[m], c_local[m])
    return p


def to_centre(piv, R, c_local):
    """Box centre from record pos, given each piece's c_local (as returned with box())."""
    return _shift(piv, R, c_local, 1.0)


def to_pivot(centre, R, c_local):
    """Record pos from a box centre, given each piece's c_local (as returned with box())."""
    return _shift(centre, R, c_local, -1.0)


def rule_match(rec_half, rule_half):
    """Per record: its record half equals the rule half on every axis to HALF_TOL."""
    return (np.abs(np.asarray(rec_half, np.float64) - np.asarray(rule_half, np.float64)) <= HALF_TOL).all(-1)


# ---------------------------------------------------------------- the table from the game's templates

def _v3(d):
    return np.array([d["x"], d["y"], d["z"]], np.float64)


def euler_R(e):
    """Rotation matrix of a template's Euler angles in degrees (x, y, z): x first, then y, then z (R = Rz Ry Rx; the
    order measured on the shipped map, see the module notes)."""
    x, y, z = np.radians(np.asarray(e, np.float64))
    Rx = np.array([[1, 0, 0], [0, np.cos(x), -np.sin(x)], [0, np.sin(x), np.cos(x)]])
    Ry = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]])
    Rz = np.array([[np.cos(z), -np.sin(z), 0], [np.sin(z), np.cos(z), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def _own_half(prim, box, radius, height):
    """Half size of one primitive about its own centre: box (0) as given, cylinder (3) with its axis on local y. Other
    primitives (sphere 1, capsule 2) are not used by the shipped map, so their layout is not measured: None."""
    if prim == 0:
        return np.asarray(box, np.float64)
    if prim == 3:
        return np.array([radius, height / 2, radius], np.float64)
    return None


def _right_angles(e):
    return all(abs((a + 45.0) % 90.0 - 45.0) < 0.01 for a in np.asarray(e, np.float64))


def template_shape(bt):
    """One template's box in the piece frame and the record halves it can explain.
    bt: the Template's fields as read from the game (SpawnableBodyTemplate type tree).
    Returns (status, c_local, half_true, candidates), candidates {rule name: record half}; status 0 or a REASONS code
    (c_local and half_true are still filled when they can be computed, for the report)."""
    nan = np.full(3, np.nan)
    prim = int(bt["primitive"])
    off, eul = _v3(bt["shapeLocalOffset"]), _v3(bt["shapeLocalEuler"])
    status = 1 if bt.get("scalableInstances") else 2 if bt.get("randomizeBoxSize") else OK
    parts = bt.get("parts") or []
    if prim != 4:
        own = _own_half(prim, _v3(bt["boxHalfExtents"]), float(bt["cylinderRadius"]), float(bt["cylinderHeight"]))
        if own is None:
            return status or 3, nan, nan, {}
        E = np.abs(euler_R(eul))
        half = E @ own                     # exact for angles that are multiples of 90 degrees (axes only swap)
        cands = {"own half": half, "origin bound": half + np.abs(off)}
        if not np.allclose(E, np.eye(3)):
            cands["own half, angle ignored"] = own
        if status == OK and not _right_angles(eul):
            status = 5
        return status, off, half, cands
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for q in parts:
        own = _own_half(int(q["Primitive"]), _v3(q["BoxHalfExtents"]), float(q["CylinderRadius"]), float(q["CylinderHeight"]))
        if own is None:
            return status or 3, nan, nan, {}
        c, e = _v3(q["LocalPosition"]), np.abs(euler_R(_v3(q["LocalEulerAngles"]))) @ own
        lo, hi = np.minimum(lo, c - e), np.maximum(hi, c + e)
    if not parts:
        return status or 3, nan, nan, {}
    if status == OK and (np.abs(off).max() > 1e-6 or np.abs(eul).max() > 1e-6):
        status = 4
    cands = {"parts bound": (hi - lo) / 2, "origin bound": np.maximum(np.abs(lo), np.abs(hi))}
    return status, (lo + hi) / 2, (hi - lo) / 2, cands


class ShapeTable:
    """The per-template table of one game build (base data shapes.npz). Arrays over templates: tmpl (path id), name,
    status (0: usable, else a REASONS code), rule (name of the record half rule), c_local, half_true, rule_half,
    n_rec (records of the template on the shipped map, all layers), n_rule (of those, records with the rule half),
    rest_n (loose pieces of the template, the resting test needs REST_N), rest_med (the resting test's median: lowest
    box corner minus ground, m; nan when not measured)."""
    KEYS = ("tmpl", "name", "status", "rule", "c_local", "half_true", "rule_half", "n_rec", "n_rule", "rest_n", "rest_med")

    def __init__(self, **a):
        for k in self.KEYS:
            setattr(self, k, np.asarray(a[k]))
        self.row = {int(t): i for i, t in enumerate(self.tmpl)}

    def save(self, folder):
        import os
        folder = Path(folder)
        tmp = folder / (FILE + ".tmp.npz")
        np.savez(tmp, format=np.int64(FORMAT), **{k: getattr(self, k) for k in self.KEYS})
        os.replace(tmp, folder / FILE)

    @classmethod
    def load(cls, folder):
        """The table in a base data folder, or None when there is none (base data of an older format) or it has
        another layout."""
        f = Path(folder) / FILE
        if not f.is_file():
            return None
        try:
            with np.load(f, allow_pickle=False) as d:
                if int(d["format"]) != FORMAT:
                    return None
                return cls(**{k: d[k] for k in cls.KEYS})
        except (OSError, ValueError, KeyError) as e:
            raise ValueError(f"the base data's {FILE} cannot be read ({type(e).__name__}); export the base data again "
                             "(Settings, Base data, Re-export base data)") from e

    def shapes(self, active=None):
        """Shapes for the templates named in active (default ACTIVE) that the table can use; each with its rule half,
        so a record of another size keeps its record box."""
        active = ACTIVE if active is None else frozenset(active)
        tab, rule = {}, {}
        for i, (t, nm) in enumerate(zip(self.tmpl, self.name)):
            if str(nm) in active and int(self.status[i]) == OK:
                tab[int(t)] = (self.c_local[i], self.half_true[i])
                rule[int(t)] = self.rule_half[i]
        return Shapes(tab, rule)

    def record_status(self, tmpl, rec_half):
        """Per record: 0 when it would take the table, else its template's status code, 9 for a record whose half is
        not its template's rule half, 8 for a template not in the table."""
        tmpl = np.asarray(tmpl, np.int64)
        out = np.full(len(tmpl), 8, np.int64)
        for i, t in enumerate(self.tmpl):
            m = tmpl == int(t)
            if not m.any():
                continue
            s = int(self.status[i])
            if s == OK:
                out[m] = np.where(rule_match(np.asarray(rec_half)[m], self.rule_half[i]), OK, 9)
            else:
                out[m] = s
        return out

    def report(self, tmpl, rec_half):
        """Lines: templates and records that take the table and those that fall back, by reason."""
        rs = self.record_status(tmpl, rec_half)
        why = REASONS
        used = np.isin(self.tmpl, np.unique(np.asarray(tmpl, np.int64)))
        lines = [f"shape table: {int((self.status[used] == OK).sum())} of {int(used.sum())} templates in use can take "
                 f"their true box; {int((rs == OK).sum()):,} of {len(rs):,} records"]
        for code in sorted(set(self.status[used].tolist()) - {OK}):
            lines.append(f"  templates falling back, {why[code]}: {int((self.status[used] == code).sum())}")
        for code in sorted(set(rs.tolist()) - {OK}):
            lines.append(f"  records falling back, {why[code]}: {int((rs == code).sum()):,}")
        return lines


def build_table(templates, rec_tmpl, rec_half, resting=None):
    """The table from the game's templates and the shipped map's records.
    templates: {template path id: (name, Template fields or None when not readable)}; rec_tmpl, rec_half: every baked
    record (all layers). Each template's rule is the candidate record half (template_shape) that most of its records
    carry to HALF_TOL, if that is more than RULE_MIN of them (a majority).
    resting (optional): the shipped map's loose pieces, dict tmpl, piv (record pos), R (rotation rows), half (record
    half), ground(x, z) -> terrain height and low(centre, R, half) -> lowest box corner minus the terrain under it. A template with REST_N or
    more loose pieces is then measured: its lowest REST_Q of them by pivot height, each on the box it would take (the
    table's box when its record half is the rule half, else the record box); a median lowest corner further than
    REST_TOL from the ground means the one box does not describe how these pieces lie (status 10). On the shipped map
    this catches compounds and long or wide cylinders whose single box sticks out of the real shape
    (out/shapefix-notes/s2/investigate.py: the same pieces' true part corners and cylinder rims rest within a few cm)."""
    rec_tmpl = np.asarray(rec_tmpl, np.int64)
    rec_half = np.asarray(rec_half, np.float64)
    rows = {k: [] for k in ShapeTable.KEYS}
    nan = np.full(3, np.nan)
    for t in sorted(templates):
        name, bt = templates[t]
        hm = rec_half[rec_tmpl == int(t)]
        if bt is None:
            status, c, h, cands = 8, nan, nan, {}
        else:
            status, c, h, cands = template_shape(bt)
        rule, rh, n_rule = "", nan, 0
        for k, v in cands.items():                     # first candidate wins a tie
            n = int(rule_match(hm, v).sum()) if len(hm) else 0
            if n > n_rule:
                rule, rh, n_rule = k, np.asarray(v, np.float64), n
        if status == OK:
            if not len(hm):
                status = 7
            elif n_rule <= RULE_MIN * len(hm):
                status = 6
        rest_n, rest_med = 0, np.nan
        if resting is not None:
            m = np.flatnonzero(np.asarray(resting["tmpl"]) == int(t))
            rest_n = len(m)
            if status == OK and rest_n >= REST_N:
                piv, R, hr = (np.asarray(resting[k], np.float64)[m] for k in ("piv", "R", "half"))
                lowest = np.argsort(piv[:, 1] - resting["ground"](piv[:, 0], piv[:, 2]), kind="stable")
                sel = lowest[:max(1, rest_n // round(1 / REST_Q))]
                take = rule_match(hr[sel], rh)
                cen = piv[sel] + np.where(take[:, None], np.einsum("nij,j->ni", R[sel], c), 0.0)
                hh = np.where(take[:, None], h, hr[sel])
                rest_med = float(np.median(resting["low"](cen, R[sel], hh)))
                if abs(rest_med) > REST_TOL:
                    status = 10
        for k, v in (("tmpl", int(t)), ("name", str(name)), ("status", status), ("rule", rule), ("c_local", c),
                     ("half_true", h), ("rule_half", rh), ("n_rec", len(hm)), ("n_rule", n_rule), ("rest_n", rest_n),
                     ("rest_med", rest_med)):
            rows[k].append(v)
    return ShapeTable(tmpl=np.array(rows["tmpl"], np.int64), name=np.array(rows["name"], str),
                      status=np.array(rows["status"], np.int64), rule=np.array(rows["rule"], str),
                      c_local=np.array(rows["c_local"], np.float64).reshape(-1, 3),
                      half_true=np.array(rows["half_true"], np.float64).reshape(-1, 3),
                      rule_half=np.array(rows["rule_half"], np.float64).reshape(-1, 3),
                      n_rec=np.array(rows["n_rec"], np.int64), n_rule=np.array(rows["n_rule"], np.int64),
                      rest_n=np.array(rows["rest_n"], np.int64), rest_med=np.array(rows["rest_med"], np.float64))


_override = None


def current(table=None):
    """The shapes builds use: a test's override (use_override), else the given ShapeTable (the base data's) with only
    the ACTIVE templates switched on, else the identity table."""
    if _override is not None:
        return _override
    return table.shapes() if table is not None else Shapes.identity()


@contextlib.contextmanager
def use_override(shapes):
    """Test only: builds in this process use the given Shapes until the block ends."""
    global _override
    old, _override = _override, shapes
    try:
        yield shapes
    finally:
        _override = old
