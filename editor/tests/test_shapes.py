# SPDX-License-Identifier: GPL-3.0-or-later
"""The shape table plumbing (tools/shapes.py) under made-up offsets: a piece's record pos is the template's pivot, and
the build's geometry may use another box (centre = pos + R c_local, its own half). With the identity table both are
the same, so a site that uses the wrong one of the two only shows with real offsets. This test gives three templates
made-up offsets (none of them measured; they only have to be large enough to expose mistakes) and checks exact
invariants against an identity build of the same level:

  A  the most common poured template: c_local (0, 0.5, 0), record half (a vertical offset)
  B  the second most common: c_local (0.4, 0, 0), half twice the record half (sideways, and a changed size)
  C  a rare template that is still poured: c_local (1.06, 0, 1.06), about 1.5 m diagonally (large)

Levels: "pour-move" (the full map, one building moved 12 m, an area emptied, a pile poured, so clones are added)
and "small" (the full map with a thin pour of added pieces on empty ground). Checked, per level:
  1. every piece the build did not change keeps its pristine pos and rot bytes
  2. poured pieces aim their pivot at their target cell, and the written pivot is the pour's box centre minus R c
  3. grid counts from the written pivots equal the build's own (Kc, Kk, read back), totals as the identity build
  4. Tn and the changed area are identical between the identity and the override build
  5. kept pieces (not riders) lie outside the changed area by their centre cell (the decision) and pivot cell
  6. moved buildings keep their shape (1e-4 m) and riders move with them; structure and rider bytes are identical
     between the identity and the override build (both stay on the record box)
  7. the written terrain heights are byte-identical between the identity and the override build
  8. the true box rests where the identity build's box rests; the record box is off by about the offset
  9. to_pivot(to_centre(x)) gives back the record bytes (the shipped records, rotated pieces, signed zeros)
 10. an offset larger than the change margin (CHANGE_DILATE) is handled: no kept piece's pivot cell is in the
     changed area
 11. the real table with only the safes switched on (base data shapes.npz, shapes.SAFES): a safe moved onto cleared
     ground rests with its true box on the written ground (5 cm), while the identity build leaves that box about
     1.9 m up; terrain and every piece away from the safe are as in the identity build
 12. the real table as builds use it (shapes.ACTIVE: the safes and the loose templates that passed the resting test)
     on "small": exactly the allow-list takes the table; terrain, Tn and the grid totals as in the identity build;
     unchanged pieces keep their shipped bytes; written pivot = pour box centre - R c; no poured true box more than
     2 cm under the ground; in the thin pour, listed pieces whose true box bottom differs from their record box
     bottom by more than 10 cm rest by the true box as the identity build's pieces rest by their record box (lower
     half medians within 3 cm), where the identity build leaves their true box more than 5 cm further off

Every build here leaves the pieces where the pour put them (build_level.build(settle=False)): the settle that follows
the pour (tools/physics.py, tools/settle.py) moves pieces by their visual meshes, and these invariants are about the
pour's boxes. test_floating and test_physics cover the settle.

Builds the full map eight times into a temporary folder (about 1 GB each, one at a time). About six minutes.

Run: python -I editor/tests/test_shapes.py
"""
import json
import shutil
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


require("test_shapes", base=True, pristine=True)
import compose as C  # noqa: E402
import paths  # noqa: E402
import server  # noqa: E402
import foundations as FN  # noqa: E402
import build_level as BL  # noqa: E402
import shapes as SH  # noqa: E402
from baked_layers import BakedLayers  # noqa: E402
from scrap import rot_rows  # noqa: E402
from ss import Game, ASSETS  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine
ROOT = needs.temp_root("scrapedit-shapes-test-")
b = C.load_base()
N = C.N
X, Z = np.meshgrid(b.xc, b.zc)
BW_NAME = "BakedWorld_ScrapCanyon_250k_Safes"


def offset(R, c):
    """R @ c per piece, computed here (not with tools/shapes.py) so the test does not share the code it checks."""
    return np.einsum("nij,nj->ni", R, c)


def cell_of(x, z):
    """The build's 1 m cell (j, i), in float64 like the build (float32 values would round near a cell edge)."""
    x, z = np.asarray(x, np.float64), np.asarray(z, np.float64)
    return (np.clip(np.floor(np.asarray(z) - b.z0).astype(int), 0, N - 1), np.clip(np.floor(np.asarray(x) - b.x0).astype(int), 0, N - 1))


def read_files(folder):
    """The baked world records per layer (copies) and the core tile's heights, from level2 and sharedassets2 in folder."""
    G = Game(str(paths.game_data_dir()), str(folder))
    abuf = G.raw[ASSETS]
    key = struct.pack("<i", len(BW_NAME)) + BW_NAME.encode()
    hits = [o for o in G.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour"
            and bytes(abuf[o.byte_start + 28:o.byte_start + 32 + len(BW_NAME)]) == key]
    assert len(hits) == 1
    recs = [L.rec.copy() for L in BakedLayers(G, hits[0]).layers]
    core = G.core()
    out = dict(recs=recs, raw_heights=core.raw_heights.tobytes(), H=core.world_heights().astype(np.float64),
               geo=(float(core.origin[0]), float(core.origin[2]), float(core.scale[0])))
    G.close()
    return out


def written(T, F):
    """Per piece of the build (trace order: shipped pieces, then clones): the written pos and rot (float32) from the
    files, matched by layer and key. Removed pieces get NaN."""
    n = len(T["keys"])
    wpos = np.full((n, 3), np.nan, "<f4"); wrot = np.full((n, 4), np.nan, "<f4")
    for li, rec in enumerate(F["recs"]):
        m = np.flatnonzero((T["lay"] == li) & ~T["removed"])
        assert len(m) == len(rec), f"layer {li}: {len(rec)} records in the file, {len(m)} expected"
        o = np.argsort(rec["key"], kind="stable"); k = rec["key"][o]
        at = np.searchsorted(k, T["keys"][m])
        assert (k[np.minimum(at, len(k) - 1)] == T["keys"][m]).all(), f"layer {li}: pieces missing from the file"
        wpos[m] = rec["pos"][o[at]]; wrot[m] = rec["rot"][o[at]]
    return wpos, wrot


PRIS = read_files(paths.pristine_dir())
pris_pos = np.concatenate([r["pos"] for r in PRIS["recs"]])
pris_rot = np.concatenate([r["rot"] for r in PRIS["recs"]])
n_ship = len(pris_pos)


def build(name, doc, pour, shapes=None, real=False):
    """Build a level with the identity table (default), the given override, or (real) the table builds use (the base
    data's, with shapes.ACTIVE switched on); returns (result, trace, files)."""
    lv = ROOT / name
    shutil.rmtree(lv, ignore_errors=True); lv.mkdir()
    (lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
    (lv / "sculpt.f32").write_bytes(np.zeros((N, N), "<f4").tobytes())
    (lv / "pour.f32").write_bytes(pour.astype("<f4").tobytes())
    out = ROOT / f"{name}-out"
    BL.TRACE = {}
    if real:
        r = BL.build(lv, out, log=lambda *a: None, images=False, settle=False)
    else:
        with SH.use_override(SH.Shapes.identity() if shapes is None else shapes):
            r = BL.build(lv, out, log=lambda *a: None, images=False, settle=False)
    T, BL.TRACE = BL.TRACE, None
    F = read_files(out) if r.get("ok") and not r.get("crashed") else None
    shutil.rmtree(out, ignore_errors=True)
    return r, T, F


# ---------------------------------------------------------------- levels
def pour_move_level():
    """The "pour-move" level (floating pieces investigation): building L1:60 moved 12 m in x, a 7 x 7 m area
    emptied, 16 pieces per cell added over a 5 x 5 m area."""
    doc = server.shipped_document("pour-move")
    oid = "building:L1:60"
    o = b.objects[oid]
    doc["objects"][oid].update(x=o["x"] + 12.0, z=o["z"], yaw=o["yaw"])
    g = b.grid("scrap.f32").astype(np.float64).copy()
    J, I = np.nonzero(g > 3)
    j0, i0 = J[len(J) // 3], I[len(J) // 3]
    g[max(j0 - 3, 0):j0 + 4, max(i0 - 3, 0):i0 + 4] = 0
    j1, i1 = J[2 * len(J) // 3], I[2 * len(J) // 3]
    g[j1 - 2:j1 + 3, i1 - 2:i1 + 3] += 16.0
    return doc, g


def small_level():
    """The shipped map with a thin pour: 0.3 pieces per cell over a 60 x 60 m block of empty, gentle ground away from
    the base and every object (the block with the least scrap and slope there). The pieces are clones of shipped
    loose pieces, so they come in the shipped mix, and most land one by one on the ground.
    Returns (doc, grid, (x0, x1, z0, z1) of the block)."""
    from scipy.ndimage import uniform_filter
    doc = server.shipped_document("small")
    bb = b.meta["base"]
    g = b.grid("scrap.f32").astype(np.float64).copy()
    gz_, gx_ = np.gradient(b.H0)
    score = uniform_filter(g, 60, mode="constant") + 2 * uniform_filter(np.hypot(gx_, gz_), 60, mode="constant")
    d = np.hypot(X - bb["x"], Z - bb["z"])
    ok = (d > 70) & (d < 220)
    for o in b.meta["objects"]:
        ok &= np.hypot(X - o["x"], Z - o["z"]) > (60 if o["kind"] == "building" else 45)
    ok[:60] = ok[-60:] = False; ok[:, :60] = ok[:, -60:] = False
    j, i = np.unravel_index(np.argmin(np.where(ok, score, np.inf)), score.shape)
    g[j - 30:j + 30, i - 30:i + 30] = 0.3
    print(f"small: thin pour over x {b.xc[i]:.0f}, z {b.zc[j]:.0f} (shipped scrap there: {b.grid('scrap.f32')[j - 30:j + 30, i - 30:i + 30].sum():.0f})")
    return doc, g, (b.x0 + i - 30, b.x0 + i + 30, b.z0 + j - 30, b.z0 + j + 30)


# The three templates the made-up table changes are pinned, not picked from the build. Picking the second most often
# poured template made B depend on the ground of the pour-move build: a change to that ground flipped B from 8869 to
# 8786, and a threshold in the small level then moved by one piece. The ids are the same in the Linux and Mac game files.
PINNED_A, PINNED_B, PINNED_C = 8836, 8869, 8828


def table_for(T):
    """The made-up table, from the identity build's trace: the pinned templates A, B and C."""
    tm, Q = T["tmpl"], T["Q"]
    loose = T["budget_mask"] & T["true_box"] & ~T["is_clone"]
    u = np.unique(tm[Q])
    A, B_, Cc = PINNED_A, PINNED_B, PINNED_C
    for t in (A, B_, Cc):
        if t not in u:
            raise SystemExit(f"template {t} is not in this build: the pinned templates are {A}, {B_}, {Cc}")
    nl = {int(t): int((loose & (tm == t)).sum()) for t in (A, B_, Cc)}

    def modal(t):
        hu, hc = np.unique(T["half_rec"][loose & (tm == t)], axis=0, return_counts=True)
        return hu[np.argmax(hc)]
    tab = {A: ((0.0, 0.5, 0.0), modal(A)), B_: ((0.4, 0.0, 0.0), 2.0 * modal(B_)), Cc: ((1.06, 0.0, 1.06), modal(Cc))}
    print(f"made-up table: A {A} ({nl[A]} loose) vertical 0.5 m; B {B_} ({nl[B_]} loose) sideways 0.4 m, half x2; "
          f"C {Cc} ({nl[Cc]} loose) 1.5 m diagonal")
    return tab, A, B_, Cc


def c_of(T, tab):
    """c_local and half per piece as the table says (pieces on their record box: 0 and record half)."""
    c = np.zeros((len(T["tmpl"]), 3)); h = T["half_rec"].copy()
    for t, (ct, ht) in tab.items():
        m = T["true_box"] & (T["tmpl"] == t)
        c[m] = ct; h[m] = ht
    return c, h


def bottom_gap(pos, R, half, F):
    """Lowest corner of each box minus the written ground under that corner."""
    ox, oz, tc = F["geo"]
    SG = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], float)
    corners = pos[:, None, :] + np.einsum("nij,nkj->nki", R, SG[None] * half[:, None, :])
    g = FN.bilinear(F["H"], ox, oz, tc, corners[..., 0], corners[..., 2])
    return (corners[..., 1] - g).min(1)


def low_median(v):
    """Median of the lower half: pieces resting on the ground rather than on other pieces."""
    v = np.sort(v)
    return float(np.median(v[:max(1, len(v) // 2)]))


def level_checks(lname, r0, T0, F0, r1, T1, F1, tab, A, B_, Cc, thin=None):
    print(f"{lname}: invariants (identity build vs override build)")
    check(f"{lname}: both build", r0["ok"] and r1["ok"] and not r0["fails"] and not r1["fails"], (r0["fails"][:2], r1["fails"][:2]))
    if F1 is None or F0 is None:
        return
    c1, h1 = c_of(T1, tab)
    check(f"{lname}: the trace's c_local is the table's", np.array_equal(T1["cl"], c1) and np.array_equal(T1["half"], h1))
    check(f"{lname}: identity trace has no offset", not T0["cl"].any())
    w0, wr0 = written(T0, F0)
    w1, wr1 = written(T1, F1)
    Q, kept, travel = T1["Q"], T1["kept"], T1["travel"]
    ship = ~T1["is_clone"]

    # 1. unchanged pieces keep their bytes
    un = ~T1["changed"] & ship & ~T1["removed"]
    si = np.flatnonzero(un)
    check(f"{lname} 1: unchanged pieces keep their pristine pos bytes", np.array_equal(w1[si].view(np.uint32), pris_pos[si].view(np.uint32)), f"{len(si):,} pieces")
    check(f"{lname} 1: and rot bytes", np.array_equal(wr1[si].view(np.uint32), pris_rot[si].view(np.uint32)))
    check(f"{lname} 1: every kept piece is unchanged", not T1["changed"][kept].any(), int(T1["changed"][kept].sum()))
    n_off = int((un & c1.any(1)).sum())
    check(f"{lname} 1: unchanged pieces with an offset exist (the check means something)", n_off > 1000, n_off)

    # 2. pour targets and the written pivot
    R0 = rot_rows(T1["rot0"])
    oq = offset(R0[Q], c1[Q])
    tpiv = T1["tgt"] - oq[:, [0, 2]]                     # where the pour aimed the pivot
    own = T1["ident"]
    check(f"{lname} 2: cq is the pivot cell of every own-cell piece", np.array_equal(T1["cq"][own], (T1["cell_piv"][0] * N + T1["cell_piv"][1])[Q][own]))
    dj = np.abs(tpiv[own] - T1["piv0"][Q][own][:, [0, 2]]).max() if own.any() else 0.0
    check(f"{lname} 2: own-cell pieces aim their pivot at their own pivot", dj < 1e-9, f"max {dj:.1e} m")
    rest = ~own
    if rest.any():
        tj, ti = cell_of(tpiv[rest, 0], tpiv[rest, 1])
        fr = np.c_[tpiv[rest, 0] - b.x0 - ti, tpiv[rest, 1] - b.z0 - tj]
        check(f"{lname} 2: re-matched pieces aim their pivot inside a cell (slot centre +-0.45 m)", (np.abs(fr - 0.5) <= 0.45 + 1e-9).all(),
              f"{int(rest.sum())} pieces")
        # per cell, the re-matched pivot targets fill exactly the slots the grid left: Tn - Kc - own-cell pieces
        # (exact when no travelling rider landed where the grid has less scrap, i.e. no deficit moved)
        got = np.zeros(N * N, np.int64); np.add.at(got, tj * N + ti, 1)
        if r1["stats"]["scrap"]["rider_deficit_moved_to_nearby_cells"] == 0:
            slots = (T1["Tn"] - T1["Kc"]).ravel().copy(); np.subtract.at(slots, T1["cq"][own], 1)
            check(f"{lname} 2: re-matched pivot targets fill the grid's open slots, cell by cell", np.array_equal(got, slots),
                  f"{int(np.abs(got - slots).sum())} differ")
        else:
            print(f"        a rider deficit was moved: open slots not checked cell by cell")
    wq = w1[Q].astype(np.float64)
    exp = T1["new_pos"][Q] - offset(R0[Q], c1[Q])         # the pour's box centre minus R c
    err = np.abs(wq - exp).max()
    check(f"{lname} 2: written pivot = poured box centre - R c (float32)", err < 1e-4, f"max {err:.1e} m")
    check(f"{lname} 2: poured rotation is the shipped one", np.array_equal(wr1[Q].view(np.uint32), T1["rot0"][Q].astype("<f4").view(np.uint32)))
    def in_cell(p, t):                                   # share of pieces whose pivot p (x, z) is in the cell of t (x, z)
        a, b2 = cell_of(p[:, 0], p[:, 1]), cell_of(t[:, 0], t[:, 1])
        return float(np.mean((a[0] == b2[0]) & (a[1] == b2[1])))
    inc0 = in_cell(w0[T0["Q"]][:, [0, 2]].astype(np.float64), T0["tgt"])     # identity: the target is the pivot's
    for t, nm in ((A, "A"), (B_, "B"), (Cc, "C")):
        mt = T1["tmpl"][Q] == t
        if mt.sum() < 50:                                # about half land in their own cell even with no offset
            print(f"        template {nm}: {int(mt.sum())} poured, too few for the share")
            continue
        share = in_cell(wq[mt][:, [0, 2]], tpiv[mt])
        check(f"{lname} 2: template {nm}: written pivots in their target cell about as often as with no offset", share >= inc0 - 0.1,
              f"{share:.3f} vs {inc0:.3f} overall in the identity build ({int(mt.sum())} pieces)")

    # 3. grid counts from the written pivots
    kj, ki = cell_of(w1[kept, 0], w1[kept, 2])
    Kk = np.zeros((N, N), np.int64); np.add.at(Kk, (kj, ki), 1)
    check(f"{lname} 3: Kk from the written pivots of kept pieces equals the build's", np.array_equal(Kk, T1["Kk"]))
    Kc = Kk.copy(); tj_, ti_ = cell_of(w1[travel, 0], w1[travel, 2]); np.add.at(Kc, (tj_, ti_), 1)
    check(f"{lname} 3: Kc (kept and travelling riders) from the written pivots equals the build's", np.array_equal(Kc, T1["Kc"]))
    lm = T1["budget_mask"] & T1["present"]
    fj, fi = cell_of(w1[lm, 0], w1[lm, 2])
    got = np.zeros((N, N), np.int64); np.add.at(got, (fj, fi), 1)
    gf0, gf1 = r0["stats"]["grid_fidelity"], r1["stats"]["grid_fidelity"]
    check(f"{lname} 3: pieces in the grid from the file equal the build's read back", int(got.sum()) == gf1["pieces_in_grid"], (int(got.sum()), gf1["pieces_in_grid"]))
    check(f"{lname} 3: totals as the identity build (target, placed, added, left out)",
          gf1["target"] == gf0["target"] and gf1["pieces_in_grid"] == gf0["pieces_in_grid"]
          and all(r1["stats"]["scrap"][k] == r0["stats"]["scrap"][k] for k in ("placed", "added", "left_out", "grid_total")),
          (gf0["target"], gf1["target"], gf0["pieces_in_grid"], gf1["pieces_in_grid"]))
    check(f"{lname} 3: grid match about as good as the identity build (statistic, not an invariant)",
          gf1["misplaced_share_1m"] <= gf0["misplaced_share_1m"] + 0.005, (round(gf0["misplaced_share_1m"], 4), round(gf1["misplaced_share_1m"], 4)))

    # 4. what depends only on the grid and the shipped scrap
    check(f"{lname} 4: Tn identical", np.array_equal(T0["Tn"], T1["Tn"]))
    check(f"{lname} 4: the changed area identical (no offset on safes or buildings)", np.array_equal(T0["chg_d"], T1["chg_d"]))
    check(f"{lname} 4: pivot cells identical", all(np.array_equal(a, b_) for a, b_ in zip(T0["cell_piv"], T1["cell_piv"])))

    # 5. kept pieces lie outside the changed area. Riders are left out: they stay with their building whatever the
    # ground around them does (an untouched building's riders may sit in a changed cell, S0 found such cases), so the
    # changed-area rule is not theirs.
    chg = T1["chg_d"]
    jc, ic = T1["cell_centre"]; jj, ii = T1["cell_piv"]
    kn = kept & ~T1["riders"]
    check(f"{lname} 5: kept pieces' centre cells are outside the changed area", not chg[jc[kn], ic[kn]].any(), int(chg[jc[kn], ic[kn]].sum()))
    check(f"{lname} 5: kept pieces' pivot cells are outside the changed area", not chg[jj[kn], ii[kn]].any(), int(chg[jj[kn], ii[kn]].sum()))
    cand = T1["budget_mask"] & ~T1["riders"] & ~T1["gone"] & ship
    cen_in = cand & chg[jc, ic]
    check(f"{lname} 5: the decision uses the centre cell (every piece whose centre cell changed is poured)", not (cen_in & kept).any())
    split = cand & (chg[jc, ic] != chg[jj, ii])
    print(f"        pieces whose centre and pivot cells disagree about the changed area: {int(split.sum())}"
          f" (centre in: {int((split & chg[jc, ic]).sum())}, pivot in: {int((split & chg[jj, ii]).sum())})")
    check(f"{lname} 5: such pieces exist (the check can tell centre from pivot)", split.any() or lname == "small", int(split.sum()))

    # 6. moved buildings and their riders: rigid, and the same bytes as the identity build
    for bi in np.flatnonzero(T1["active"]):
        m = ((T1["struct_body"] == bi) | (travel & (T1["body"] == bi))) & T1["present"]
        if m.sum() < 2:
            continue
        d1 = w1[m].astype(np.float64) - pris_pos[np.flatnonzero(m)].astype(np.float64)
        spread = float(np.abs(d1 - d1[0]).max())          # yaw unchanged here: a rigid move is one translation
        check(f"{lname} 6: building {bi} and its {int((travel & (T1['body'] == bi)).sum())} riders moved rigidly", spread < 1e-4, f"{spread:.1e} m")
    st = (T1["in_struct"] | T1["riders"]) & T1["present"]
    check(f"{lname} 6: riders and travel identical between the builds", np.array_equal(T0["riders"], T1["riders"]) and np.array_equal(T0["travel"], T1["travel"]))
    check(f"{lname} 6: structure and rider pos bytes identical between the builds", np.array_equal(w0[st].view(np.uint32), w1[st].view(np.uint32)), int(st.sum()))
    check(f"{lname} 6: and rot bytes", np.array_equal(wr0[st].view(np.uint32), wr1[st].view(np.uint32)))

    # 7. terrain
    check(f"{lname} 7: written terrain heights byte-identical to the identity build", F0["raw_heights"] == F1["raw_heights"])

    # 8. geometry uses the true box: it rests where the identity build's box rests. Only for pieces aimed inside a
    # thin pour (3 m in from its edge): in a pile pieces rest on each other, and B's larger boxes make a whole pile
    # higher than the identity build's.
    def inside(TT):
        if thin is None:
            return np.zeros(len(TT["Q"]), bool)
        x0, x1, z0, z1 = thin
        oq_ = offset(rot_rows(TT["rot0"][TT["Q"]]), TT["cl"][TT["Q"]])[:, [0, 2]]
        tp = TT["tgt"] - oq_
        return (tp[:, 0] > x0 + 3) & (tp[:, 0] < x1 - 3) & (tp[:, 1] > z0 + 3) & (tp[:, 1] < z1 - 3)
    for t, nm in ((A, "A"), (B_, "B")) if thin else ():
        m1 = np.flatnonzero((T1["tmpl"][Q] == t) & inside(T1)); m0 = np.flatnonzero((T0["tmpl"][T0["Q"]] == t) & inside(T0))
        if len(m1) < 20 or len(m0) < 20:
            check(f"{lname} 8: template {nm}: enough pieces in the thin pour", False, (len(m1), len(m0)))
            continue
        q1, q0 = Q[m1], T0["Q"][m0]
        Rw = rot_rows(wr1[q1]); pw = w1[q1].astype(np.float64)
        ct = pw + offset(Rw, c1[q1])                      # the true box from the file, by the test's own sum
        g_true = bottom_gap(ct, Rw, h1[q1], F1)
        g_rec = bottom_gap(pw, Rw, T1["half_rec"][q1], F1)
        g_id = bottom_gap(w0[q0].astype(np.float64), rot_rows(wr0[q0]), T0["half_rec"][q0], F0)
        lt, lr, li = low_median(g_true), low_median(g_rec), low_median(g_id)
        if nm == "A":
            # the vertical offset points up for upright pieces and down for upturned ones: check each side on its own,
            # else a sign error (the box 2 R c off) could cancel out in the median
            dy = offset(Rw, c1[q1])[:, 1]
            dy0 = offset(rot_rows(wr0[q0]), np.tile(c1[q1][0], (len(q0), 1)))[:, 1]
            for sgn, side in ((1, "centre above the pivot"), (-1, "centre below the pivot")):
                s1, s0 = sgn * dy > 0.2, sgn * dy0 > 0.2
                if s1.sum() < 5 or s0.sum() < 5:
                    print(f"        template A, {side}: too few pieces ({int(s1.sum())}, {int(s0.sum())})")
                    continue
                a1, a0 = low_median(g_true[s1]), low_median(g_id[s0])
                check(f"{lname} 8: template A, {side}: the true box rests as the identity build's box does", abs(a1 - a0) < 0.05,
                      f"true {a1:+.3f} m, identity {a0:+.3f} m ({int(s1.sum())}, {int(s0.sum())} pieces)")
            d = (g_rec - g_true) + dy                     # same half: the record box is the true box moved by -R c
            check(f"{lname} 8: template A: the record box bottom is off by the offset", abs(float(np.median(d))) < 0.05,
                  f"median rest {float(np.median(d)):+.3f} m; offsets {dy.min():+.2f} to {dy.max():+.2f} m")
        else:
            check(f"{lname} 8: template {nm}: the true box rests as the identity build's box does", abs(lt - li) < 0.05,
                  f"true {lt:+.3f} m, identity {li:+.3f} m ({len(q1)}, {len(q0)} pieces)")
            check(f"{lname} 8: template B: the record box (half the size) bottom sits higher", lr - lt > 0.05, f"{lr - lt:+.3f} m")


# ---------------------------------------------------------------- 9. round trip, no build
print("round trip")
rng = np.random.default_rng(3)
n = 2000
q = rng.normal(size=(n, 4)); q /= np.linalg.norm(q, axis=1, keepdims=True)
Rr = rot_rows(q.astype("<f4"))
piv = (rng.normal(size=(n, 3)) * 300).astype("<f4")
piv[:20] = -0.0; piv[20:40] = 0.0; piv[40:60, 1] = -0.0
cz = np.zeros((n, 3)); cz[n // 2:] = rng.normal(size=(n // 2, 3))
back = SH.to_pivot(SH.to_centre(piv.astype(np.float64), Rr, cz), Rr, cz).astype("<f4")
zero = ~cz.any(1)
check("9: pieces with no offset: bit for bit (signed zeros too)", np.array_equal(back[zero].view(np.uint32), piv[zero].view(np.uint32)))
nz = ~zero
neg0 = (piv.view(np.uint32) == 0x80000000) & nz[:, None]
same = back.view(np.uint32) == piv.view(np.uint32)
check("9: rotated pieces with an offset: every float32 equal in value", np.array_equal(back[nz], piv[nz]))
check("9: and in bytes, except -0.0 (comes back +0.0; the write path never converts unchanged pieces, see 1)",
      same[nz & ~neg0.any(1)].all() and same[~neg0].all(), f"{int((~same).sum())} values differ, {int(neg0.sum())} were -0.0")
Rs = rot_rows(pris_rot)
cs = rng.normal(size=(n_ship, 3)) * 0.8
back_s = SH.to_pivot(SH.to_centre(pris_pos.astype(np.float64), Rs, cs), Rs, cs).astype("<f4")
neg0s = pris_pos.view(np.uint32) == 0x80000000
ok_s = (back_s.view(np.uint32) == pris_pos.view(np.uint32)) | neg0s
check("9: every shipped record, random offsets: the record pos bytes come back", ok_s.all(),
      f"{int((~ok_s).sum())} values differ; {int(neg0s.sum())} shipped -0.0 values")

# ---------------------------------------------------------------- the builds
doc_pm, g_pm = pour_move_level()
print("building pour-move with the identity table")
r0, T0, F0 = build("pour-move-id", doc_pm, g_pm)
tab, A, B_, Cc = table_for(T0)
S1 = SH.Shapes.with_override(tab)
print("building pour-move with the made-up table")
r1, T1, F1 = build("pour-move-ov", doc_pm, g_pm, S1)
level_checks("pour-move", r0, T0, F0, r1, T1, F1, tab, A, B_, Cc)
del F0, F1

doc_s, g_s, blk = small_level()
print("building small with the identity table")
r0s, T0s, F0s = build("small-id", doc_s, g_s)
print("building small with the made-up table")
r1s, T1s, F1s = build("small-ov", doc_s, g_s, S1)
level_checks("small", r0s, T0s, F0s, r1s, T1s, F1s, tab, A, B_, Cc, thin=blk)
del F1s                                                  # F0s: kept for 12

# ---------------------------------------------------------------- 10. an offset beyond the change margin
print(f"10. an offset larger than the change margin ({BL.CHANGE_DILATE} m): template A 3 m sideways")
big = dict(tab); big[A] = ((3.0, 0.0, 0.0), tab[A][1])
r2, T2, F2 = build("pour-move-big", doc_pm, g_pm, SH.Shapes.with_override(big))
if not r2["ok"] or r2["fails"]:
    msg = " ".join(r2["fails"])
    check("10: refused with a plain reason naming the offset", "offset" in msg and not r2.get("crashed"), msg[:200])
else:
    chg = T2["chg_d"]; jj, ii = T2["cell_piv"]; jc, ic = T2["cell_centre"]
    kn = T2["kept"] & ~T2["riders"]
    cand = T2["budget_mask"] & ~T2["riders"] & ~T2["gone"] & ~T2["is_clone"]
    split = cand & chg[jj, ii] & ~chg[jc, ic]
    print(f"        pieces with the pivot cell in the changed area and the centre cell out: {int(split.sum())}")
    check("10: such pieces exist (the case is exercised)", split.any(), int(split.sum()))
    check("10: handled: no kept piece's pivot cell is in the changed area", not chg[jj[kn], ii[kn]].any(), int(chg[jj[kn], ii[kn]].sum()))
    check("10: and no kept piece's centre cell", not chg[jc[kn], ic[kn]].any(), int(chg[jc[kn], ic[kn]].sum()))
    w2, _ = written(T2, F2)
    kj, ki = cell_of(w2[T2["kept"], 0], w2[T2["kept"], 2])
    Kk = np.zeros((N, N), np.int64); np.add.at(Kk, (kj, ki), 1)
    check("10: Kk from the written pivots equals the build's", np.array_equal(Kk, T2["Kk"]))
    check("10: Tn as the identity build", np.array_equal(T2["Tn"], T0["Tn"]))

# ---------------------------------------------------------------- 11. the safes on the real table
print("11. the safes take the real table (shapes.SAFES)")
TAB = b.shapes
REAL = SH.current(TAB, SH.SAFES)
check("11: the safes-only table switches on the two safe templates only",
      sorted(str(TAB.name[TAB.row[t]]) for t in REAL.table) == ["SD_DiskSafe_Large", "SD_DiskSafe_Small"])
pr0 = PRIS["recs"][0]
safes = [o for o in b.meta["objects"] if o["kind"] == "safe"]


def safe_rec(o):
    return int(np.flatnonzero(pr0["key"] == o["key"])[0])


def flatness(x, z):
    j, i = cell_of(x, z)
    w = b.H0[max(j - 3, 0):j + 4, max(i - 3, 0):i + 4]
    return float(w.max() - w.min())


# a safe whose record takes the table, moved 8 m in x to the flattest such spot, with the pour emptied around it
# (records with the rule half: the identity check below needs the tall record box; since issue #46 the three safe
# records with the template's own half take the table too, and one of them stands on a building, where it stays)
cands = [o for o in safes if TAB.record_status([pr0["tmpl"][safe_rec(o)]], [pr0["half"][safe_rec(o)]])[0] == SH.OK
         and SH.rule_match([pr0["half"][safe_rec(o)]], TAB.rule_half[TAB.row[int(pr0["tmpl"][safe_rec(o)])]])[0]]
so = min(cands, key=lambda o: (flatness(o["x"] + 8.0, o["z"]), o["id"]))
doc_sf = server.shipped_document("safe-seat")
doc_sf["objects"][so["id"]].update(x=so["x"] + 8.0, z=so["z"], yaw=so["yaw"])
g_sf = b.grid("scrap.f32").astype(np.float64).copy()
js, is_ = cell_of(so["x"] + 8.0, so["z"])
g_sf[js - 5:js + 6, is_ - 5:is_ + 6] = 0
print(f"        {so['id']} moved 8 m in x (ground within 7 m varies {flatness(so['x'] + 8.0, so['z']):.2f} m), pour emptied 11 x 11 m around it")
rI, TI, FI = build("safe-seat-id", doc_sf, g_sf)
rR, TR, FR = build("safe-seat-real", doc_sf, g_sf, REAL)
check("11: both builds pass", rI.get("ok") and rR.get("ok") and not rI["fails"] and not rR["fails"], (rI.get("fails"), rR.get("fails")))
if FI is not None and FR is not None:
    wI, rotI = written(TI, FI); wR, rotR = written(TR, FR)
    i = int(np.flatnonzero((TR["lay"] == 0) & (TR["keys"] == so["key"]))[0])
    t = int(TR["tmpl"][i])
    c_t, h_t = TAB.c_local[TAB.row[t]], TAB.half_true[TAB.row[t]]

    def true_gap(w, rot, F):
        R = rot_rows(rot[i:i + 1].astype(np.float64))
        centre = w[i:i + 1].astype(np.float64) + offset(R, c_t[None])
        return float(bottom_gap(centre, R, h_t[None], F)[0])
    gR, gI = true_gap(wR, rotR, FR), true_gap(wI, rotI, FI)
    check("11: real table: the moved safe's true box rests on the written ground (within 5 cm)", abs(gR) <= 0.05, f"{gR:+.3f} m")
    check("11: identity table: the same box is left about 1.9 m up (the record box rests instead)", 1.5 < gI < 2.3, f"{gI:+.3f} m")
    check("11: the written terrain is byte identical between the two builds", FI["raw_heights"] == FR["raw_heights"])
    other_safes = (TR["lay"] == 0) & np.isin(TR["keys"], [o["key"] for o in safes if o["key"] != so["key"]])
    os_ = np.flatnonzero(other_safes)                    # shipped pieces come first in the trace, in file order
    same_pristine = (wR[os_].view(np.uint32) == pris_pos[os_].view(np.uint32)).all()
    check("11: the other safes keep their shipped bytes", bool(same_pristine))
    far = np.hypot(wR[:, 0] - wR[i, 0], wR[:, 2] - wR[i, 2]) > 4.0
    far &= ~np.isnan(wR[:, 0]) & ~np.isnan(wI[:, 0])
    diff_far = far & ((wR.view(np.uint32) != wI.view(np.uint32)).any(1) | (rotR.view(np.uint32) != rotI.view(np.uint32)).any(1))
    check("11: every piece more than 4 m from the safe is written as in the identity build", not diff_far.any(), int(diff_far.sum()))
del FI, FR

# ---------------------------------------------------------------- 12. the real table as builds use it
print("12. loose pieces take the real table (shapes.ACTIVE)")
ACT = SH.current(TAB)
tnames = [str(n) for n in TAB.name]
on12 = sorted(str(TAB.name[TAB.row[t]]) for t in ACT.table)
check("12: the builds' table switches on exactly the allow-list", on12 == sorted(SH.ACTIVE & set(tnames)), len(on12))
print("building small with the real table")
r2s, T2s, F2s = build("small-real", doc_s, g_s, real=True)
check("12: the build passes", r2s.get("ok") and not r2s["fails"], r2s.get("fails"))
if F2s is not None:
    w0s, wr0s = written(T0s, F0s); w2s, wr2s = written(T2s, F2s)
    check("12: written terrain heights byte-identical to the identity build", F0s["raw_heights"] == F2s["raw_heights"])
    check("12: Tn and the changed area as the identity build", np.array_equal(T0s["Tn"], T2s["Tn"]) and np.array_equal(T0s["chg_d"], T2s["chg_d"]))
    check("12: the same number of pieces poured and kept", len(T2s["Q"]) == len(T0s["Q"]) and int(T2s["kept"].sum()) == int(T0s["kept"].sum()),
          (len(T2s["Q"]), len(T0s["Q"]), int(T2s["kept"].sum()), int(T0s["kept"].sum())))
    sh = np.arange(len(T2s["keys"])) < n_ship
    un = sh & ~T2s["changed"] & ~T2s["removed"]
    check("12: every piece the build did not change keeps its shipped pos and rot bytes",
          np.array_equal(w2s[un].view(np.uint32), pris_pos[un[:n_ship]].view(np.uint32))
          and np.array_equal(wr2s[un].view(np.uint32), pris_rot[un[:n_ship]].view(np.uint32)), int(un.sum()))
    # who takes the table: listed templates with the rule half, outside structures and riders

    def want_of(TT):
        row = np.array([TAB.row.get(int(t), -1) for t in TT["tmpl"]])
        listed = (row >= 0) & np.isin(np.array([tnames[r] if r >= 0 else "" for r in row]), sorted(SH.ACTIVE))
        fits = listed & np.array([r >= 0 and bool(SH.rule_match([TT["half_rec"][k]], SH.rule_halves(tnames[r], TAB.rule_half[r], TAB.half_true[r]))[0])
                                  for k, r in enumerate(row)])          # (the safes: also their own half, issue #46)
        return fits & TT["true_box"], row
    want, row = want_of(T2s)
    has = np.abs(T2s["cl"]).sum(1) > 0
    exp_c = np.where(want[:, None], TAB.c_local[np.maximum(row, 0)], 0.0)
    check("12: pieces of listed templates with the rule half (safes: or their own half) carry the table's offset, every other piece none",
          np.allclose(T2s["cl"], exp_c, atol=1e-6) and int(has.sum()) > 0, (int(want.sum()), int(has.sum())))
    check("12: structures and riders keep their record box", not has[~T2s["true_box"]].any())
    Q2 = T2s["Q"]
    R2 = rot_rows(wr2s[Q2]); cen = w2s[Q2].astype(np.float64) + offset(R2, T2s["cl"][Q2])
    check("12: the written pivot is the pour's box centre minus R c (1e-4 m)", np.abs(cen - T2s["new_pos"][Q2]).max() < 1e-4,
          f"{np.abs(cen - T2s['new_pos'][Q2]).max():.2e}")
    gq = bottom_gap(cen, R2, T2s["half"][Q2], F2s)
    sq = np.asarray(T2s.get("single_q", np.zeros(len(Q2), bool)))   # single pieces sunk on purpose (issue #46)
    ht2 = 2 * np.einsum("nj,nj->n", np.abs(R2[:, 1, :]), T2s["half"][Q2])
    check("12: no poured piece's true box more than 2 cm under the written ground, but the single pieces sunk on purpose",
          gq[~sq].min() >= -0.02, f"{gq[~sq].min():+.3f} m")
    check("12: those single pieces no deeper than the editor's limit, half their height (2 cm)",
          not sq.any() or (gq[sq] >= -(BL.PIECE_SINK_MAX * ht2[sq] + 0.02)).all(), f"({int(sq.sum())} sunk)")
    # thin pour: listed pieces whose true box bottom differs from their record box bottom by more than 10 cm
    x0, x1, z0, z1 = blk

    def thin_sel(TT, w):
        q = TT["Q"]
        p = w[q].astype(np.float64)
        return q[(p[:, 0] > x0 + 3) & (p[:, 0] < x1 - 3) & (p[:, 2] > z0 + 3) & (p[:, 2] < z1 - 3)]

    def true_and_record(TT, w, wr, q):
        R_ = rot_rows(wr[q]); p = w[q].astype(np.float64)
        wt, rw = want_of(TT)
        wt, rw = wt[q], rw[q]
        c_ = np.where(wt[:, None], TAB.c_local[np.maximum(rw, 0)], 0.0)
        h_ = np.where(wt[:, None], TAB.half_true[np.maximum(rw, 0)], TT["half_rec"][q])
        ct = p + offset(R_, c_)
        e_t = np.einsum("nij,nj->ni", np.abs(R_), h_)[:, 1]; e_r = np.einsum("nij,nj->ni", np.abs(R_), TT["half_rec"][q])[:, 1]
        return ct, R_, h_, (ct[:, 1] - e_t) - (p[:, 1] - e_r)
    q2 = thin_sel(T2s, w2s); q0 = thin_sel(T0s, w0s)
    ct2, Rq2, hq2, d2 = true_and_record(T2s, w2s, wr2s, q2)
    ct0, Rq0, hq0, d0 = true_and_record(T0s, w0s, wr0s, q0)
    s2, s0 = np.abs(d2) > 0.1, np.abs(d0) > 0.1
    if s2.sum() < 20 or s0.sum() < 20:
        check("12: enough listed pieces with a true box bottom 10 cm off the record box in the thin pour", False, (int(s2.sum()), int(s0.sum())))
    else:
        g2 = bottom_gap(ct2[s2], Rq2[s2], hq2[s2], F2s); g0 = bottom_gap(ct0[s0], Rq0[s0], hq0[s0], F0s)
        g0r = bottom_gap(w0s[q0][s0].astype(np.float64), Rq0[s0], T0s["half_rec"][q0][s0], F0s)
        l2, l0, l0r = low_median(g2), low_median(g0), low_median(g0r)
        check("12: thin pour: those pieces rest by their true box as the identity build's rest by their record box "
              "(lower half medians within 3 cm)", abs(l2 - l0r) <= 0.03,
              f"true {l2:+.3f} m over {int(s2.sum())} pieces, identity record box {l0r:+.3f} m over {int(s0.sum())}")
        check("12: the identity build leaves their true boxes more than 5 cm further off", abs(l0 - l0r) > 0.05,
              f"{l0:+.3f} m")
del F0s, F2s

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
