# SPDX-License-Identifier: GPL-3.0-or-later
"""Crane geometry and placement rules, from the game's own crane code (CraneWork, CraneRegister, CraneView in
GameAssembly.so, read with objdump) and the shared crane settings asset (sharedassets2 'Actor_Crane', ActorCrane._config).

What the code does (heights are relative to the crane root Transform, the tower foot):
  * Every crane uses the same settings asset. Per crane, CraneRegister.PatchFromView overwrites only
    PadLocalOffset (= DumpPad position in the crane root's local space, all three axes, from
    CraneView.get_PadLocalOffset) and HomeYaw / HomeSlide (from the HomeFacing child). MastHeight, JibLength,
    cable limits etc. are NOT taken from the crane's own transforms.
  * Simulated trolley = root + rotation * (sin(yaw) * slide, MastHeight, cos(yaw) * slide)   (CraneWork.TrolleyFrom)
  * Head (magnet) = trolley - (0, cable, 0) (plus swing)                                      (CraneWork.HeadFrom)
  * cable is always clamped to [max(CableHigh, 0.4), max(CableHigh, CableLength)]            (CraneWork.ClampCable)
    so the head can never be higher than root + MastHeight - CableHigh, nor lower than root + MastHeight - CableLength.
  * Drop: level = max(PadLocalOffset.y, top of scrap already on the pad - rootY) + max(HangClearance, 0.2)
    + HangDepthBelowMagnet(cargo); cable = clamp(MastHeight - level)                          (CraneWork.DropCable)
    If the pad is too high above the tower foot, the cable clamp wins and the head stops below the needed height:
    the cargo is released inside the ground (what out/exp-crane-v1 did: pad 13.8 m above the root).
  * Pickup uses the scrap/floor surface under the aim point; with GroundY == 0 the fallback floor is the root's y
    (CraneWork.CableForPile).
  * Reach: MinReach = max(MinSlide, 0.05), MaxReach = max(JibLength, MinReach)                (CraneWork.Min/MaxReach)
The rendered jib (RigJib, ~27.8 m above the root) is higher than the simulated trolley (MastHeight); the
simulated numbers decide where scrap goes.
"""
import numpy as np

# Values of sharedassets2 'Actor_Crane' (ActorCrane._config) in the pristine game; read_config() re-reads them.
DEFAULT_CONFIG = dict(MastHeight=18.0, JibLength=40.0, MinSlide=3.2, CableLength=35.0, CableHigh=5.0,
                      HangClearance=2.0, HangJumbleDown=2.6, GroundY=0.0, CounterJibLength=6.5, HomeSlide=3.2)
HANG_BUDGET = 4.0     # metres reserved for cargo hanging below the magnet (HangDepthBelowMagnet grows with the load; not modelled)


def cls_of(o):
    """Script class name of a MonoBehaviour object, read without needing its full layout."""
    import struct
    from UnityPy.classes import PPtr
    file_id, path_id = struct.unpack_from("<iq", o.get_raw_data(), 16)
    try:
        return PPtr(m_FileID=file_id, m_PathID=path_id, assetsfile=o.assets_file).read().m_ClassName
    except Exception:
        return None


def read_config(env):
    """The crane settings from a typed UnityPy environment that has sharedassets2.assets loaded."""
    for name, f in env.files.items():
        if not name.endswith("sharedassets2.assets"):
            continue
        for o in f.objects.values():
            if o.type.name == "MonoBehaviour" and cls_of(o) == "ActorCrane":
                c = o.read_typetree()["_config"]
                return {k: c[k] for k in DEFAULT_CONFIG}
    raise KeyError("ActorCrane settings asset not found")


def limits(cfg=DEFAULT_CONFIG):
    lo = max(cfg["CableHigh"], 0.4)
    hi = max(lo, cfg["CableLength"])
    return dict(head_max=cfg["MastHeight"] - lo, head_min=cfg["MastHeight"] - hi,
                reach_min=max(cfg["MinSlide"], 0.05), reach_max=max(cfg["JibLength"], cfg["MinSlide"]),
                clearance=max(cfg["HangClearance"], 0.2))


def pad_height_window(cfg=DEFAULT_CONFIG, hang=HANG_BUDGET):
    """(lo, hi): DumpPad heights relative to the root (tower foot) at which the crane lowers the cargo to its normal
    drop height over the pad. Above hi the cargo is released below the pad surface: an error (pad_height_ok).
    Below lo the head stops at its lowest (cable fully out) and the cargo is released there and falls the rest:
    allowed, at any depth (release() gives the release height and the fall)."""
    L = limits(cfg)
    return L["head_min"] - L["clearance"] - hang, L["head_max"] - L["clearance"] - hang


def pad_height_ok(pad_local_y, cfg=DEFAULT_CONFIG, hang=HANG_BUDGET):
    """True unless the pad is too high above the tower foot (the only height limit; a low pad is fine)."""
    return pad_local_y <= pad_height_window(cfg, hang)[1]


def release(pad_local_y, cfg=DEFAULT_CONFIG, hang=HANG_BUDGET, pile_top=None):
    """Where a drop over the pad is released, relative to the root: head height, bottom of the cargo (head - hang),
    the fall from there to the pad (or the scrap already on it), and whether the cable is at its full length (pad
    below the window: the head is at its lowest and the cargo falls further than the normal clearance)."""
    L = limits(cfg)
    head = float(drop_head_height(pad_local_y, cfg, hang, pile_top))
    floor = max(pad_local_y, pile_top if pile_top is not None else -1e9)
    return dict(head=head, cargo_bottom=head - hang, fall=head - hang - floor, clamped_low=head <= L["head_min"] + 1e-6)


def drop_head_height(pad_local_y, cfg=DEFAULT_CONFIG, hang=HANG_BUDGET, pile_top=None):
    """Head height (relative to root) at release over the pad, per CraneWork.DropCable."""
    L = limits(cfg)
    level = max(pad_local_y, pile_top if pile_top is not None else -1e9) + L["clearance"] + hang
    cable = np.clip(cfg["MastHeight"] - level, cfg["MastHeight"] - L["head_max"], cfg["MastHeight"] - L["head_min"])
    return cfg["MastHeight"] - cable


def yaw_rotate(local_xz, yaw_deg):
    """Unity yaw: local (x, z) -> world offset (x, z)."""
    c, s = np.cos(np.radians(yaw_deg)), np.sin(np.radians(yaw_deg))
    x, z = local_xz
    return np.array([c * x + s * z, -s * x + c * z])


def plan(root_xz, pad_xz, ground, root_lift=-0.34, pad_lift=-0.04, pad_bearing_local=None, cfg=DEFAULT_CONFIG):
    """Everything a crane placement must set.

    root_xz, pad_xz: world x, z of tower foot and dump pad. ground(x, z): terrain height.
    root_lift / pad_lift: height above the terrain for root and pad (the originals: about -0.3 and -0.04..-0.3).
    pad_bearing_local: angle (deg, atan2(x, z)) of the pad in the crane's local frame; the crane is turned so the
    pad lies at that angle (Machine_Crane uses -36.1). None keeps yaw 0.
    Returns dict with root world position, yaw, pad local position, and the checks.
    """
    rx, rz = root_xz; px, pz = pad_xz
    root = np.array([rx, ground(rx, rz) + root_lift, rz])
    pad = np.array([px, ground(px, pz) + pad_lift, pz])
    bearing = np.degrees(np.arctan2(px - rx, pz - rz))
    yaw = 0.0 if pad_bearing_local is None else bearing - pad_bearing_local
    lx, lz = yaw_rotate((px - rx, pz - rz), -yaw)
    pad_local = np.array([lx, pad[1] - root[1], lz])
    L = limits(cfg)
    lo, hi = pad_height_window(cfg)
    dist = float(np.hypot(lx, lz))
    problems = []
    if pad_local[1] > hi:                               # a low pad is fine: the cargo is released and falls
        problems.append(f"pad is {pad_local[1]:+.1f} m from the tower foot; at most {hi:+.1f}")
    if not (L["reach_min"] <= dist <= L["reach_max"]):
        problems.append(f"pad is {dist:.1f} m from the tower; reach is {L['reach_min']:.1f}..{L['reach_max']:.1f}")
    return dict(root=root, yaw=yaw, pad=pad, pad_local=pad_local, pad_dist=dist, problems=problems,
                drop_head=root[1] + drop_head_height(pad_local[1], cfg),
                transit_head=root[1] + L["head_max"], lowest_head=root[1] + L["head_min"],
                trolley=root[1] + cfg["MastHeight"])
