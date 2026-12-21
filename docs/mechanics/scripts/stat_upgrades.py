"""Decode StatUpgradeConfig 'StatUpgrades' (resources.assets) by hand: per-stat Prices / RamPrices / FloppyPrices,
the PC levels and the mode flags. The generated typetree fails (read_l out of bounds), so this walks the raw bytes
in the field order the generator reports (Stat: Id, Tab, Family, Group, Requires, Levels, Prices, RamPrices,
FloppyPrices, NoRebootLevel; PcLevel: Version, Ram, Power, Floppy, Unlocks[Line, MaxLevel]) and requires the walk
to consume the object exactly."""
import sys, json, struct
sys.path.insert(0, "tools")
import typed

class R:
    def __init__(s, b): s.b, s.p = b, 0
    def i32(s): v = struct.unpack_from("<i", s.b, s.p)[0]; s.p += 4; return v
    def f32(s): v = struct.unpack_from("<f", s.b, s.p)[0]; s.p += 4; return v
    def u8(s): v = s.b[s.p]; s.p += 1; return v
    def align(s): s.p = (s.p + 3) & ~3
    def str(s): n = s.i32(); v = s.b[s.p:s.p + n].decode("utf-8"); s.p += n; s.align(); return v
    def pptr(s): fid = s.i32(); pid = struct.unpack_from("<q", s.b, s.p)[0]; s.p += 8; return (fid, pid)
    def arr(s, fn): return [fn() for _ in range(s.i32())]

def decode(raw):
    r = R(raw)
    t = {"m_GameObject": r.pptr()}; t["m_Enabled"] = r.u8(); r.align(); t["m_Script"] = r.pptr(); t["m_Name"] = r.str()
    def stat():
        d = {"Id": r.str()}; d["Tab"] = r.u8(); r.align()
        d["Family"] = r.str(); d["Group"] = r.str(); d["Requires"] = r.arr(r.str); d["Levels"] = r.arr(r.pptr)
        d["Prices"] = r.arr(r.i32); d["RamPrices"] = r.arr(r.i32); d["FloppyPrices"] = r.arr(r.i32); d["NoRebootLevel"] = r.i32()
        return d
    t["_stats"] = r.arr(stat)
    def pc():
        d = {"Version": r.str(), "Ram": r.i32(), "Power": r.i32(), "Floppy": r.i32()}
        d["Unlocks"] = r.arr(lambda: {"Line": r.str(), "MaxLevel": r.i32()}); return d
    t["_pcLevels"] = r.arr(pc)
    t["_megaUnlockShare"] = r.f32(); t["_unlockEverything"] = r.u8(); r.align(); t["_useRequirements"] = r.u8(); r.align()   # each bool is aligned
    t["_pcIcon"] = r.pptr(); t["_pcColor"] = [r.f32() for _ in range(4)]; t["_pcName"] = r.str(); t["_pcDescription"] = r.str()
    if r.p != len(raw): raise ValueError(f"decoded {r.p} of {len(raw)} bytes")
    return t

if __name__ == "__main__":
    env = typed.environment(sys.argv[1] if len(sys.argv) > 1 else "backup", files=("globalgamemanagers.assets", "resources.assets", "sharedassets2.assets"))
    files = {n.split("/")[-1]: f for n, f in env.files.items()}
    f = files["resources.assets"]
    o = next(o for o in f.objects.values() if o.type.name == "MonoBehaviour" and typed.cls_of(o) == "StatUpgradeConfig")
    t = decode(o.get_raw_data())
    def skill(p):
        fn = "resources.assets" if p[0] == 0 else f.externals[p[0] - 1].path.split("/")[-1]
        so = files.get(fn) and files[fn].objects.get(p[1])
        if so is None: return f"{fn}:{p[1]}"
        try:
            st = so.read_typetree(); return (st.get("m_Name"), st.get("cost"), st.get("ramCost"))
        except Exception: return typed.cls_of(so)
    print("path", o.path_id, "name", t["m_Name"], "| megaUnlockShare", t["_megaUnlockShare"], "unlockEverything", t["_unlockEverything"],
          "useRequirements", t["_useRequirements"], "| pcName", repr(t["_pcName"]))
    tot = {"power": 0, "ram": 0, "floppy": 0, "levels": 0}
    for s in t["_stats"]:
        lv = [skill(p) for p in s["Levels"]]
        print(f"{s['Id']:26s} tab {s['Tab']} fam {s['Family']!r} grp {s['Group']!r} req {s['Requires']} noReboot {s['NoRebootLevel']} levels {len(lv)}")
        print(f"   power {s['Prices']}\n   ram   {s['RamPrices']}\n   flop  {s['FloppyPrices']}\n   skills {lv}")
        tot["power"] += sum(s["Prices"]); tot["ram"] += sum(s["RamPrices"]); tot["floppy"] += sum(s["FloppyPrices"]); tot["levels"] += len(lv)
    print("TOTAL over all stats:", tot)
    print("== PC levels")
    for p in t["_pcLevels"]:
        print(f"  {p['Version']!r}: ram {p['Ram']} power {p['Power']} floppy {p['Floppy']} unlocks {[(u['Line'], u['MaxLevel']) for u in p['Unlocks']]}")
    print("PC totals: ram", sum(p["Ram"] for p in t["_pcLevels"]), "power", sum(p["Power"] for p in t["_pcLevels"]), "floppy", sum(p["Floppy"] for p in t["_pcLevels"]))
