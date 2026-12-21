# SPDX-License-Identifier: GPL-3.0-or-later
"""The brushes that act while the button is held (static/js/tools/stream.js, used by tools/pour.js and tools/sculpt.js):
how much a held pour pours as a function of the time held, and that a press is one undo step.

Under Node, with a made-up clock and an empty grid (the page's own stream.js, history.js, state.js and compose.js):
  the time held    a press counts as 1/60 s at once; from then on the seconds since the last step, so the total is the
                   time held (1/60 s at least) at 144, 60, 7 and 3 frames a second; one gap counts as 1 s at most;
                   the time the pointer is off the map is not counted
  the amount       Rate pieces for every second held, the same at every frame rate, also past what the ground under
                   the brush takes under the height cap (it goes to the ground around it; no cell above the cap);
                   with room, each cell gets its share by the brush's weight, as the brush always did
  rounding         a low rate under a wide brush pours its total too, and nothing lands outside the brush
  no room          a grid full to the cap takes nothing, and says so; a brush off the grid pours nothing
  undo             a press of many steps is one step of the undo history; undo gives back the grid to the bit, redo
                   the poured one

Without Node only the page's sources are read: that the pourer and Sculpt have what ends a press, and who calls it.
The amounts are the editor's own choices, not rules of the game. Needs nothing from the game.

Run: python -I editor/tests/test_pour_stream.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "static" / "js"
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


read = lambda rel: (JS / rel).read_text(encoding="utf-8")
pour, sculpt, physics, app, main, p3d = (read(f) for f in ("tools/pour.js", "tools/sculpt.js", "tools/physics.js", "app.js", "main.js", "preview3d.js"))
check("the pourer's time held comes from stream.js heldClock, not from a frame's length cut at 0.05 s",
      "stream.heldClock(" in pour and "Math.min(0.05" not in pour)
check("the pourer pours with stream.js pourStep and Move lays down with stream.js layDown", "stream.pourStep(" in pour and "stream.layDown(" in pour)
check("the pourer and Sculpt have stop(), the Physics brush (not a brush with a rate) has none and no loop",
      "\n  stop() {" in pour and "\n  stop() {" in sculpt and "stop()" not in physics and "requestAnimationFrame" not in physics)
check("a tool change ends a held press (app.js setTool)", "if (prev && prev.stop) prev.stop();" in app)
check("so do the window losing focus or being hidden, and Escape (main.js)",
      'window.addEventListener("blur", () => { stopStroke(); });' in main and "if (document.hidden) stopStroke();" in main
      and 'if (e.key === "Escape" && stopStroke())' in main)
check("and the 3D preview opening (preview3d.js open)", "stopStroke();" in p3d.split("export function open()")[1].split("export function close()")[0])
check("the pourer's loop is the only thing that asks for frames, and every way out of a press cancels it",
      pour.count("requestAnimationFrame(loop)") == 3 and pour.count("cancelAnimationFrame(raf)") == 2 and "setInterval" not in pour)

SCRIPT = r"""
import { N } from "./js/compose.js";
import { history, GridStroke } from "./js/history.js";
import * as stream from "./js/tools/stream.js";
const out = {};
const X0 = -300, Z0 = -300, CAP = 8 / 0.8459, R = 10, F = 0.5, RATE = 2500;
const total = (P) => { let t = 0; for (const v of P) t += v; return t; };

// ---- the time held
const heldFor = (T, fps, t0 = 1000) => { const c = stream.heldClock(t0); let s = c.take(t0);
  for (let t = t0 + 1000 / fps; t < t0 + T * 1000; t += 1000 / fps) s += c.take(t);
  return s + c.take(t0 + T * 1000); };
out.click = stream.CLICK_S; out.maxGap = stream.MAX_GAP_S;
{ const c = stream.heldClock(5000); out.first = c.take(5000); out.again = c.take(5000); out.early = c.take(5010); }
out.held = {}; for (const fps of [144, 60, 7, 3]) out.held[fps] = [heldFor(2, fps), heldFor(0.31, fps)];
out.quick = heldFor(0.004, 60);
{ const c = stream.heldClock(0); c.take(0); out.gap = c.take(5000); out.afterGap = c.take(5500); }
{ const c = stream.heldClock(0); let s = c.take(0); s += c.take(500); c.pause(500); const off = c.take(3000); c.resume(3000); s += c.take(3400); out.paused = [s, off]; }

// ---- a press on an empty grid: steps at fps for T seconds, the pointer still at (x, z)
function press(P, T, fps, rate = RATE, radius = R, x = 0.5, z = 0.5, onRect = null) {
  const c = stream.heldClock(0); let owed = 0, placed = 0, full = false, steps = 0;
  const step = (t) => { const dt = c.take(t); if (dt <= 0) return;
    const r = stream.pourStep(P, CAP, x, z, radius, F, X0, Z0, rate * dt, owed, onRect); owed = r.owed; placed += r.placed; full = full || r.full; steps++; };
  step(0);
  for (let t = 1000 / fps; t < T * 1000; t += 1000 / fps) step(t);
  step(T * 1000);
  return { placed, full, steps, sum: total(P), max: P.reduce((a, v) => Math.max(a, v), 0) };
}
out.amount = {};
for (const T of [0.5, 4]) for (const fps of [144, 60, 7]) out.amount[`${T}s@${fps}`] = press(new Float32Array(N * N), T, fps);
out.capacity = stream.brushCells(0.5, 0.5, R, F, X0, Z0).cells.length * CAP;
out.quickPour = press(new Float32Array(N * N), 0.004, 60).sum;
out.cap = CAP;

// with room, a step gives each cell its share by the brush's weight
{ const P = new Float32Array(N * N), { cells } = stream.brushCells(12.2, -40.7, R, F, X0, Z0);
  let sw = 0; for (const [, w] of cells) sw += w;
  stream.pourStep(P, CAP, 12.2, -40.7, R, F, X0, Z0, 100, 0, null);
  let dev = 0; for (const [k, w] of cells) dev = Math.max(dev, Math.abs(P[k] - Math.fround(100 * w / sw)));
  out.share = { dev, cells: cells.length, sum: total(P) }; }

// a low rate under a wide brush: the total holds and nothing lands outside the brush
{ const P = new Float32Array(N * N), rects = [];
  const r = press(P, 3, 60, 50, 80, 0.5, 0.5, (q) => rects.push(q));
  let outside = 0; for (let k = 0; k < N * N; k++) if (P[k] > 0 && Math.hypot(X0 + (k % N) + 0.5 - 0.5, Z0 + Math.floor(k / N) + 0.5 - 0.5) >= 80) outside++;
  out.low = { sum: r.sum, outside, wide: rects.filter((q) => q[1] - q[0] > 162).length, full: r.full }; }

// no room; a brush off the grid
{ const P = new Float32Array(N * N).fill(CAP), before = total(P), r = press(P, 0.5, 60); out.fullGrid = { same: total(P) === before, full: r.full, placed: r.placed }; }
{ const P = new Float32Array(N * N), r = press(P, 0.5, 60, RATE, R, X0 - 50, 0.5); out.offGrid = { sum: r.sum, full: r.full }; }

// ---- one undo step for a press
{ const P = new Float32Array(N * N); for (let k = 0; k < N * N; k += 7) P[k] = 1.25;
  const before = P.slice(); let pushes = 0; const push = history.push.bind(history); history.push = (c) => { pushes++; push(c); };
  const st = new GridStroke("Pour scrap", () => P, null);
  const r = press(P, 3, 60, RATE, R, 0.5, 0.5, (q) => st.touch(...q));
  const cmd = st.finish(); if (cmd) history.push(cmd);
  const after = P.slice(), same = (a, b) => a.every((v, i) => v === b[i]);
  const u = { steps: r.steps, pushes, canUndo: history.canUndo, label: history.peekUndo(), changed: !same(after, before) };
  u.undone = history.undo(); u.back = same(P, before); u.noMore = !history.canUndo;
  u.redone = history.redo(); u.again = same(P, after);
  out.undo = u; }
console.log(JSON.stringify(out));
"""

node = shutil.which("node")
if node:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "js" / "tools").mkdir(parents=True)
        (work / "package.json").write_text('{"type": "module"}', encoding="utf-8")
        for rel in ("compose.js", "state.js", "history.js", "tools/stream.js"):
            shutil.copyfile(JS / rel, work / "js" / rel)
        (work / "run.js").write_text(SCRIPT, encoding="utf-8")
        p = subprocess.run([node, str(work / "run.js")], capture_output=True, text=True)
    check("stream.js and history.js run under Node", p.returncode == 0, p.stderr.strip()[-600:])
    if p.returncode == 0:
        o = json.loads(p.stdout.strip().splitlines()[-1])
        near = lambda a, b, tol: abs(a - b) <= tol * abs(b)
        check("a press counts as 1/60 s at once, and one gap as 1 s at most", o["click"] == 1 / 60 and o["maxGap"] == 1)
        check("the first step is 1/60 s; a step at the same time, or inside that 1/60 s, adds nothing",
              o["first"] == 1 / 60 and o["again"] == 0 and o["early"] == 0, o)
        for fps, (two, short) in o["held"].items():
            check(f"at {fps} frames a second a press held 2 s counts 2 s, and one held 0.31 s counts 0.31 s",
                  near(two, 2, 1e-9) and near(short, 0.31, 1e-9), (two, short))
        check("a click of 4 ms counts 1/60 s", o["quick"] == 1 / 60, o["quick"])
        check("a gap of 5 s counts 1 s, and the next half second counts half a second", o["gap"] == 1 and near(o["afterGap"], 0.5, 1e-9), o)
        check("2.5 s off the map between 0.5 s and 0.4 s on it: 0.9 s counted, nothing while off", near(o["paused"][0], 0.9, 1e-9) and o["paused"][1] == 0, o["paused"])
        for key, r in o["amount"].items():
            T = float(key.split("s@")[0])
            check(f"held {key} frames a second: Rate x the time held, {2500 * T:.0f} pieces (within 0.1%), no cell above the cap",
                  near(r["sum"], 2500 * T, 1e-3) and near(r["placed"], r["sum"], 1e-4) and r["max"] <= o["cap"] * 1.000001 and not r["full"], r)
        check("4 s is more than the ground under the brush takes under the cap: the rest went around it",
              o["amount"]["4s@60"]["sum"] > o["capacity"] * 1.5 and o["amount"]["0.5s@60"]["sum"] < o["capacity"], o["capacity"])
        check("a quick click pours 1/60 s worth", near(o["quickPour"], 2500 / 60, 1e-4), o["quickPour"])
        check("with room, each cell gets its share by the brush's weight", o["share"]["dev"] == 0 and o["share"]["cells"] > 250 and near(o["share"]["sum"], 100, 1e-5), o["share"])
        check("50 pieces a second under an 80 m brush for 3 s: 150 pieces, none outside the brush, no wider radius tried",
              near(o["low"]["sum"], 150, 5e-3) and o["low"]["outside"] == 0 and o["low"]["wide"] == 0 and not o["low"]["full"], o["low"])
        check("a grid full to the cap takes nothing and says there is no room", o["fullGrid"]["same"] and o["fullGrid"]["full"] and o["fullGrid"]["placed"] == 0, o["fullGrid"])
        check("a brush off the grid pours nothing, and that is not 'no room'", o["offGrid"]["sum"] == 0 and not o["offGrid"]["full"], o["offGrid"])
        u = o["undo"]
        check("a press of 3 s (about 180 steps) is one step of the undo history", u["steps"] > 150 and u["pushes"] == 1 and u["canUndo"] and u["label"] == "Pour scrap" and u["changed"], u)
        check("one undo gives the grid back to the bit and leaves nothing to undo; redo pours it again",
              u["undone"] == "Pour scrap" and u["back"] and u["noMore"] and u["redone"] == "Pour scrap" and u["again"], u)
else:
    print("  (Node is not installed: stream.js is not run here)")

print(f"\n{passed} passed, {len(failures)} failed")
if failures:
    print("FAILED: " + "; ".join(failures))
    sys.exit(1)
