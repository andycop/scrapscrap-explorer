# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a build can run the physics, why not, and what the user is told (tools/physics_check.py). Stand-in game
folders in a temporary directory and stand-ins for the two engines; no game files, no build, no browser.

  1. check(): each cause on each system (win32, linux, darwin), in the packaged app and run from source: the engine
     when one can be used; the cause's code, whether the user can fix it and the next step when none can. MuJoCo
     where the editor does not use the game's library is not a problem. pip is named only when run from source.
     A check that stops with an error answers "check-failed" and raises nothing.
  2. the builder's warning carries the cause's code (tools/build_level.py physics_not_run_warning), cause_of() reads
     it back, as it does the failed step's warning and the two an older editor wrote; the builder asks check()
  3. the server: physics_check() is what physics_engine() and GET /api/physics answer from; the build's answer and
     the Install window's build state carry the same without_physics; a check that fails is caught
  4. the page's texts: the Build window's line before a build and its How to fix this, "Built without physics" after
     one and never a plain success, the list leaves the warning to that note, no pip advice in the page

Run: python -I editor/tests/test_physics_check.py
"""
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
TOOLS = REPO / "tools"
sys.path[:0] = [str(HERE), str(REPO / "editor"), str(TOOLS)]
import needs  # noqa: E402

ROOT = needs.temp_root("physics-check-test-")
CFG = ROOT / "editor" / "config.json"
CFG.parent.mkdir()
GAME = ROOT / "game" / "scrapscrap_Data"
CFG.write_text(json.dumps(dict(game_data_dir=str(GAME), pristine_dir=str(ROOT / "backup"), levels_dir=str(ROOT / "levels"),
                               base_cache_dir=str(ROOT / "base"), install_log=str(ROOT / "install_log.json"))))
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
os.environ.pop("SCRAPSCRAP_BOX3D", None)
import box3d as B3  # noqa: E402
import physics_check as PC  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def folder(name, *files):
    d = ROOT / name / "scrapscrap_Data"
    d.mkdir(parents=True)
    for rel in files:
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(b"not a library")
    return d


WIN, LIN, EMPTY = folder("win", "Plugins/x86_64/box3d.dll"), folder("lin", "Plugins/libbox3d.so"), folder("empty", "level2")
GONE = ROOT / "gone" / "scrapscrap_Data"
OTHER = ROOT / "other.so"
OTHER.write_bytes(b"not a library")
NO_MJ, BAD_MJ = ModuleNotFoundError("No module named 'mujoco'"), ImportError("DLL load failed\nmore")
REAL_PROBE = B3.probe


def probe_as(what):
    """box3d.probe stands in for a library: a version, or the error it raises."""
    def probe(path):
        if isinstance(what, BaseException):
            raise what
        return what
    B3.probe = probe


# ---------------------------------------------------------------- 1. the causes
print("1. check(): the engine, or the cause and the next step")
GAME_OF = {"win32": WIN, "linux": LIN, "darwin": EMPTY}
for system in ("win32", "linux", "darwin"):
    for frozen in (True, False):
        how = f"{system}, {'the app' if frozen else 'from source'}"
        kw = dict(env="", system=system, frozen=frozen)
        probe_as((0, 1, 0))
        r = PC.check(GAME_OF[system], mujoco_error=NO_MJ, **kw)
        if system == "darwin":                           # the editor's own choice: no Box3D from the game there
            check(f"{how}: no MuJoCo: no engine, cause no-engine",
                  r["available"] is False and r["cause"] == "no-engine" and r["user_fixable"] is (not frozen), r)
            r = PC.check(GAME_OF[system], mujoco_error=None, **kw)
            check(f"{how}: MuJoCo there: available on MuJoCo, and nothing is reported as a problem",
                  r["available"] is True and r["engine"] == "MuJoCo" and r["cause"] is None and r["why"] == "" and r["step"] == "", r)
        else:
            check(f"{how}: the game's library, no MuJoCo: available on Box3D 0.1.0",
                  r["available"] is True and r["engine"] == "Box3D 0.1.0" and r["cause"] is None and r["step"] == ""
                  and r["box3d_path"] is not None and r["box3d_version"] == (0, 1, 0), r)
        B3.probe = REAL_PROBE
        cases = [("box3d-off", GAME_OF[system], dict(env="off"), True, "Remove that setting"),
                 ("box3d-override", GAME_OF[system], dict(env=str(ROOT / "nowhere.so")), True, "Remove that setting"),
                 ("box3d-override", GAME_OF[system], dict(env=str(OTHER)), True, "or correct it")]
        if system != "darwin":
            cases += [("no-game-folder", None, {}, True, "choose Install or restore original"),
                      ("no-game-folder", GONE, {}, True, "choose Install or restore original"),
                      ("library-missing", EMPTY, {}, True, "Verify integrity of game files"),
                      ("library-not-loadable", GAME_OF[system], {}, True, "Verify integrity of game files"),
                      ("library-unknown", GAME_OF[system], dict(probe=B3.Unusable("Box3D 0.9.0: this editor knows Box3D 0.1 and 0.2")),
                       False, "Look for a newer version of the editor."),
                      ("library-not-loadable", GAME_OF[system], dict(probe=B3.NotBox3D("box3d.dll is not a Box3D library")),
                       True, "Verify integrity of game files")]
        if system == "linux":
            cases += [("wrong-system-library", WIN, {}, False, "Look for a newer version of the editor.")]
        for cause, game, opt, fixable_in_app, says in cases:
            opt = dict(opt)
            if "probe" in opt:
                probe_as(opt.pop("probe"))
            r = PC.check(game, mujoco_error=NO_MJ, **dict(kw, **opt))
            B3.probe = REAL_PROBE
            check(f"{how}: {cause}: no engine, that cause, {'the user can fix it' if fixable_in_app or not frozen else 'only the author can'}",
                  r["available"] is False and r["engine"] is None and r["cause"] == cause
                  and r["user_fixable"] is (fixable_in_app or not frozen) and bool(r["why"]) and bool(r["detail"]), r)
            if frozen:
                check("  the next step is the cause's, and the app is never told to use pip",
                      says in r["step"] and "pip" not in r["step"] + r["why"] and "MuJoCo" not in r["step"], r["step"])
            else:
                check("  run from source the step ends with how to install MuJoCo" + (", after the cause's own" if fixable_in_app else ""),
                      "pip install -r requirements.txt" in r["step"] and (says in r["step"]) is fixable_in_app, r["step"])
            m = PC.check(game, mujoco_error=None, **dict(kw, **opt))
            check("  with MuJoCo loaded the same case is no problem: available on MuJoCo",
                  m["available"] is True and m["engine"] == "MuJoCo" and m["cause"] is None and m["step"] == "", m)
r = PC.check(EMPTY, env="", system="win32", frozen=False, mujoco_error=BAD_MJ)
check("run from source, MuJoCo installed but not loading: the step reinstalls it, and the detail has its error",
      "--force-reinstall" in r["step"] and "MuJoCo is installed but would not load (ImportError: DLL load failed)" in r["detail"], r)
r = PC.check(EMPTY, env="", system="win32", frozen=True, mujoco_error=BAD_MJ)
check("the app, the same: the game's own fix only", r["cause"] == "library-missing" and "pip" not in r["step"], r["step"])
was = B3.check
try:
    B3.check = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    r = PC.check(WIN, env="", system="win32", frozen=True, mujoco_error=NO_MJ)
    check("Box3D's check stopping with an error: check-failed, nothing raised, only the author can fix it",
          r["available"] is False and r["cause"] == "check-failed" and r["user_fixable"] is False and "boom" in r["detail"], r)
    r = PC.check(WIN, env="", system="win32", frozen=True, mujoco_error=None)
    check("  with MuJoCo loaded: available on MuJoCo all the same", r["available"] is True and r["engine"] == "MuJoCo", r)
    r = PC.check(WIN, env="", system="win32", frozen=True, mujoco_error=object.__new__(type("Odd", (), {"__str__": lambda s: 1 / 0})))
    check("an error inside the check itself: check-failed, nothing raised", r["available"] is False and r["cause"] == "check-failed", r)
finally:
    B3.check = was
check("every cause has its text, for the app and for the source",
      all(PC.explain(c, f, m)["why"] and PC.explain(c, f, m)["step"] for c in PC.CAUSES for f in (True, False)
          for m in ("ready", "missing", "broken")))
check("no text of the app names pip, a terminal or a .venv",
      not any(re.search(r"pip|\.venv|terminal", PC.explain(c, True, m)["why"] + PC.explain(c, True, m)["step"])
              for c in PC.CAUSES for m in ("missing", "broken")))
check("only the author can fix: an unknown library, a failed check, a failed step, no engine in the app",
      [c for c in PC.CAUSES if not PC.explain(c, True)["user_fixable"]]
      == ["library-unknown", "wrong-system-library", "no-engine", "check-failed", "failed"])
check("a cause the editor does not know reads as check-failed", PC.explain("something-new", True) == PC.explain("check-failed", True))
check("the failed step's text names the log: the app's file, or the terminal",
      "app.log" in PC.explain("failed", True)["step"] and "terminal" in PC.explain("failed", False)["step"])

# ---------------------------------------------------------------- 2. the builder's warning
print("2. the builder's warning and its cause code")
import build_level as BL  # noqa: E402
can = PC.check(EMPTY, env="", system="win32", frozen=True, mujoco_error=NO_MJ)
lines = []
w = BL.physics_not_run_warning(can, lines.append)
check("the warning starts with the cause's code and ends with what the build did instead",
      w.startswith("physics: not run [library-missing]: Box3D: no Box3D library") and "MuJoCo is not installed" in w
      and w.endswith("so the moved pieces were only lowered straight down onto what is under them"), w)
check("the build log has the same in one line", lines == [x for x in lines if x.startswith("physics NOT RUN [library-missing]")] and len(lines) == 1, lines)
check("cause_of reads the code back", PC.cause_of(["under terrain: 5 poured pieces", w]) == ("library-missing", w))
for c in PC.CAUSES:
    if c != "failed":
        check(f"  and so for {c}", PC.cause_of([PC.not_run_warning(dict(cause=c, detail="x"))])[0] == c)
try:
    raise ValueError("a mesh the engine cannot take")
except ValueError as e:
    fw = BL.physics_failed_warning(e, lambda m: None)
check("the failed step's warning reads back as failed", PC.cause_of([fw]) == ("failed", fw), fw)
old = "physics: MuJoCo is not installed (and Box3D, the physics library the game ships, can't be used: x), so the moved pieces were only lowered"
check("a build of an older editor (its MuJoCo warnings) reads back as no-engine",
      PC.cause_of([old])[0] == "no-engine" and PC.cause_of(["physics: MuJoCo is installed but would not load (X: y), so"])[0] == "no-engine")
check("no such warning: no cause", PC.cause_of(["floating: 3 pieces", "obstacles: a moved piece"]) == (None, None) and PC.cause_of(None) == (None, None))
check("a code this editor does not know reads as check-failed", PC.cause_of(["physics: not run [from-the-future]: x"])[0] == "check-failed")
n = PC.without_physics([w], frozen=True, mujoco="missing")
check("without_physics: the cause, the texts and the warning as the detail",
      n == dict(cause="library-missing", detail=w, **PC.explain("library-missing", True, "missing")), n)
check("  None for a build whose physics ran", PC.without_physics(["floating: 3"], frozen=True) is None and PC.without_physics([], frozen=True) is None)
src = (TOOLS / "build_level.py").read_text(encoding="utf-8")
check("the builder asks check() for its engine, and records the cause in its stats too",
      'can = PC.check(data_dir) if physics else None' in src and 'warns.append(physics_not_run_warning(can, log))' in src
      and src.count('stats["physics_not_run"] = ') == 2 and "physics_missing_warning" not in src)

# ---------------------------------------------------------------- 3. the server
print("3. the server: one answer for the estimate, the Build window and the set-up")
import server  # noqa: E402
import localclient  # noqa: E402
client = localclient.client(server.app)
real_check = PC.check
try:
    seen = []

    def fake(data_dir, frozen=None, **kw):
        seen.append((data_dir, frozen))
        return real_check(EMPTY, env="", system="win32", frozen=True, mujoco_error=NO_MJ)
    PC.check = fake
    av = server.physics_check()
    check("physics_check asks for the game folder the build reads, as the app or the source it is",
          seen[-1] == (server.paths.game_data_dir(), server.paths.FROZEN) and av["cause"] == "library-missing", seen[-1:])
    check("physics_engine answers from it: no engine; and none asked when the level's Physics is off",
          server.physics_engine({}) is None and server.physics_engine({"settings": {"physics": False}}) is None)
    r = client.get("/api/physics")
    j = r.get_json()
    check("GET /api/physics: the same answer, in the page's fields, never kept by the browser",
          r.status_code == 200 and j == {k: av.get(k) for k in server.PHYSICS_KEYS} and j["user_fixable"] is True
          and "Verify integrity" in j["step"] and r.headers.get("Cache-Control") == "no-store", j)
    PC.check = lambda data_dir, frozen=None, **kw: real_check(WIN, env="", system="win32", frozen=True, mujoco_error=None)
    j = client.get("/api/physics").get_json()
    check("  asked again on every request: an engine now", j["available"] is True and j["engine"] == "MuJoCo" and j["cause"] is None, j)
    check("  and physics_engine names it", server.physics_engine({}) == "MuJoCo")

    def boom(*a, **k):
        raise RuntimeError("the check broke")
    PC.check = boom
    r = client.get("/api/physics")
    j = r.get_json()
    check("a check that stops with an error is caught: could not check, not an error page",
          r.status_code == 200 and j["available"] is False and j["cause"] == "check-failed" and j["user_fixable"] is False, j)
    check("  and the estimate goes on without an engine", server.physics_engine({}) is None)
finally:
    PC.check = real_check
n = server.without_physics([w])
check("the build's answer and the Install window's build state carry the cause and its next step (without_physics)",
      n is not None and n["cause"] == "library-missing" and n["detail"] == w and bool(n["step"]) and server.without_physics([]) is None, n)
ssrc = (REPO / "editor" / "server.py").read_text(encoding="utf-8")
check("both are filled from the build's warnings",
      'without_physics=without_physics(r["warnings"])' in ssrc and 'without_physics=without_physics(meta.get("warnings", []))' in ssrc)

# ---------------------------------------------------------------- 4. the page's texts
print("4. the page's texts")
JS = REPO / "editor" / "static" / "js"
problems, main = (JS / "problems.js").read_text(encoding="utf-8"), (JS / "main.js").read_text(encoding="utf-8")
css = (REPO / "editor" / "static" / "css" / "editor.css").read_text(encoding="utf-8")
m = re.search(r"^const WITHOUT_PHYSICS = /(.+)/;$", problems, re.M)
check("the page knows the three kinds of warning (problems.js WITHOUT_PHYSICS)",
      bool(m) and all(re.search(m.group(1), x) for x in (w, fw, old)) and not re.search(m.group(1), "physics: 12 moved pieces"), m and m.group(1))
check("  and leaves them out of its lists when the note above says it", 'WITHOUT_PHYSICS.test(raw)' in problems and "if (!r.without_physics) res[key].push(" in problems)
for what, text in (("the Build window's line before a build", 'const NO_PHYSICS_SOON = "This build will run without physics.";'),
                   ("its fix, opened in the window", '"How to fix this"'),
                   ("the heading after a build", 'const NO_PHYSICS_HEAD = "Built without physics";'),
                   ("what it means, in one sentence, and that it can be installed",
                    '"The scrap was only lowered straight down, so piles keep their poured shape. The level can still be installed."'),
                   ("the build report's tag", '"/ BUILT, WITHOUT PHYSICS:"'),
                   ("its Result row", '"built without physics: the scrap was only lowered"'),
                   ("the build state in the Install window", '", built without physics"'),
                   ("the heading is never the plain success", 'noPhys ? NO_PHYSICS_HEAD : r.built ? "Built, all checks passed"'),
                   ("the Install window says it in place of All build checks passed", "else if (b.built === true) body.append(el(\"p\", { class: \"ok\" }, `All build checks passed"),
                   ("the note asks the server before every build", "buildWindow(name, ctl, await physicsBefore())"),
                   ("only when the level's Physics is on", "settings || {}).physics === false) return null;")):
    check(f"  {what}", text in main, text)
check("  amber, not green or red: the heading, the row and the build state",
      '"step " + (noPhys ? "warn"' in main and 'noPhys ? "warn" : r.built ? "ok" : "err"' in main and '!noPhys ? "ok" : "warn"' in main)
check("the room for How to fix this is kept whether it shows or not (so nothing in the window moves)",
      ".physnote .physfix { visibility: hidden;" in css and ".physnote .physfix.open { visibility: visible; }" in css
      and "display" not in css.split(".physnote .physfix {")[1].split("}")[0])
check("the page itself holds no pip advice and no .venv: that text is the source run's, from the server",
      not re.search(r"pip install|\.venv", problems + main))
check("the player page gets no new line", "physics" not in (REPO / "editor" / "static" / "play.html").read_text(encoding="utf-8").lower()
      and not any("without_physics" in p.read_text(encoding="utf-8") or "api.physics" in p.read_text(encoding="utf-8") for p in (JS / "play").glob("*.js")))

print(f"\n{passed} checks passed, {len(failures)} failed")
if failures:
    print("FAILED: " + ", ".join(failures))
    sys.exit(1)
print("ALL PASSED")
