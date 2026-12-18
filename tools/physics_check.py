# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a build can run the physics here, on which engine, and if not: why, whether the user can fix it, and the
next step in plain words.

check() is the one answer, used by the builder (tools/build_level.py) for its engine, by the editor's server for the
build's time estimate, the Build window's note and the first set-up's check, so that they never disagree. It is
cheap: it loads the game's Box3D library to look at it and lets it go again (tools/box3d.py check) and looks at
whether MuJoCo loaded (tools/physics.py IMPORT_ERROR). It writes nothing and simulates nothing, so a failure that
only shows while the physics runs is not found here; the builder reports that one itself (cause "failed").

The causes (CAUSES) are stable codes: the builder's warning carries one ("physics: not run [code]: ..."), the page
shows the text explain() gives for it. Which engine is used where is the editor's own choice (tools/box3d.py
LIBRARIES): Box3D from the game's folder on Windows and Linux, MuJoCo where that cannot be used.

The texts differ between the packaged app (sys.frozen) and the editor run from its source: only the second can
install MuJoCo with pip, so only it is told how; in the app nothing can be installed, and a cause the user cannot
change is answered with "look for a newer version of the editor".
"""
import re
import sys

# cause: what it is. The first six can come with either engine missing; "failed" is a build whose physics stopped.
CAUSES = {
    "box3d-off": "SCRAPSCRAP_BOX3D=off is set, and MuJoCo cannot be used",
    "box3d-override": "SCRAPSCRAP_BOX3D names a file that is not there or cannot be used, and MuJoCo cannot be used",
    "no-game-folder": "the game's folder is not set or not there",
    "library-missing": "the game's folder has no Box3D library",
    "library-not-loadable": "the game's Box3D library would not load, or is not a Box3D library",
    "library-unknown": "the game's Box3D library is one this editor has no layout for",
    "wrong-system-library": "the game's folder holds the library of another system only",
    "no-engine": "the editor does not use Box3D on this system, and MuJoCo cannot be used",
    "check-failed": "the check itself stopped with an error",
    "failed": "the physics stopped with an error during a build",
}
# tools/box3d.py check's code -> the cause when MuJoCo cannot be used either
FROM_BOX3D = {"off": "box3d-off", "override": "box3d-override", "no-folder": "no-game-folder", "missing": "library-missing",
              "not-loadable": "library-not-loadable", "unknown": "library-unknown", "wrong-system": "wrong-system-library",
              "unsupported-system": "no-engine", "check-failed": "check-failed"}
# what the user can change, whichever way the editor was started
GAME_SIDE = ("box3d-off", "box3d-override", "no-game-folder", "library-missing", "library-not-loadable")

LOWERED = "so the moved pieces were only lowered straight down onto what is under them"
NOT_RUN = re.compile(r"^physics: not run \[([a-z0-9-]+)\]")
FAILED = re.compile(r"^physics: failed")
LEGACY = re.compile(r"^physics: MuJoCo is (?:not installed|installed but would not load)")   # builds of older editors

THE_GAMES = "The editor uses the physics library that comes with the game"
VERIFY = ('In Steam, right-click SCRAPSCRAP, choose Properties, then Installed Files, then "Verify integrity of game '
          'files".')
NEWER = "Look for a newer version of the editor."
LOG_APP = ("the file app.log in the logs folder of the app's data folder (on Windows: %LOCALAPPDATA%\\SCRAPSCRAP "
           "Levels\\logs)")
LOG_SOURCE = "what the editor's terminal shows"
INSTALL = ("Close the editor and run in its folder .venv\\Scripts\\pip install -r requirements.txt (Windows) or "
           ".venv/bin/pip install -r requirements.txt (Linux, Mac), then start it again. MuJoCo has no ready-built "
           "package for Windows on Arm or Macs with an Intel processor: there, switch Physics off in Level settings.")
REINSTALL = ("Close the editor and run in its folder .venv\\Scripts\\pip install --force-reinstall -r requirements.txt "
             "(Windows) or .venv/bin/pip install --force-reinstall -r requirements.txt (Linux, Mac), then start it again.")
_UNSET = object()


def is_frozen():
    """Whether this is the packaged app (PyInstaller sets sys.frozen), not the editor run from its source."""
    return bool(getattr(sys, "frozen", False))


def mujoco_state(error=_UNSET):
    """"ready", "missing" (not installed) or "broken" (installed, would not load), from tools/physics.py
    IMPORT_ERROR (error: that value, for tests)."""
    if error is _UNSET:
        import physics as PH
        if getattr(PH, "mujoco", None) is not None:
            return "ready"
        error = PH.IMPORT_ERROR
    elif error is None:
        return "ready"
    return "missing" if error is None or isinstance(error, ModuleNotFoundError) else "broken"


def explain(cause, frozen=None, mujoco="missing"):
    """What the user is told for a cause: {"user_fixable", "why": the cause in a sentence, "step": the next step}.
    frozen: the packaged app (None: as this process is); mujoco: mujoco_state(). The step never says what to do
    after it ("then build again"): the page that shows it adds that. An unknown cause reads as "check-failed"."""
    frozen = is_frozen() if frozen is None else bool(frozen)
    log = LOG_APP if frozen else LOG_SOURCE
    if cause == "failed":
        return dict(user_fixable=False, why="The physics stopped with an error.",
                    step=f"Build again. If it fails again, report it to the author with the technical detail and the "
                         f"editor's log: {log}.")
    if cause not in CAUSES:
        cause = "check-failed"
    why, step = {
        "box3d-off": ("The setting SCRAPSCRAP_BOX3D=off is set on this computer. It tells the editor not to use the "
                      "game's physics library.",
                      "Remove that setting (an environment variable), then close the editor and start it again."),
        "box3d-override": ("The setting SCRAPSCRAP_BOX3D is set on this computer, and it names a file the editor cannot "
                           "use as the physics library.",
                           "Remove that setting (an environment variable) or correct it, then close the editor and start "
                           "it again."),
        "no-game-folder": (f"{THE_GAMES}, and it cannot find the game's folder.",
                           "In the Game menu at the top of the editor, choose Install or restore original, then press its install button: "
                           "the editor asks for the game's folder there."),
        "library-missing": (f"{THE_GAMES}, and that file is not in the game's folder.", VERIFY),
        "library-not-loadable": (f"{THE_GAMES}, and that file could not be opened.", VERIFY),
        "library-unknown": ("The physics library that comes with the game is not one this version of the editor can use.",
                            NEWER),
        "wrong-system-library": ("The game's folder holds the Windows version of the game, and the editor cannot use "
                                 "its physics library on this system.", NEWER),
        "no-engine": ("The editor's physics engine did not start.",
                      f"{NEWER} If there is none, report it to the author with the editor's log: {log}."),
        "check-failed": ("The editor could not check whether it can use physics.",
                         f"Report it to the author with the editor's log: {log}."),
    }[cause]
    fixable = cause in GAME_SIDE
    if not frozen and mujoco != "ready":                # run from source: MuJoCo can be installed, whatever the cause
        other = ("which is not installed in the editor's Python" if mujoco == "missing"
                 else "which is installed but would not load")
        pip = INSTALL if mujoco == "missing" else REINSTALL
        if fixable:
            step = f"{step} Or use MuJoCo, the editor's other physics engine, {other}. {pip}"
        else:
            why = ("Neither physics engine can be used: not Box3D, the physics library that comes with the game (the "
                   f"detail says why), nor MuJoCo, {other}.")
            step, fixable = pip, True
    return dict(user_fixable=fixable, why=why, step=step)


def check(data_dir, env=None, system=None, frozen=None, mujoco_error=_UNSET):
    """Whether a build can run the physics with the game's scrapscrap_Data folder data_dir, as a dict:
      available     True when an engine can be used
      engine        "Box3D 0.1.0" (as the build's stats.json names it), "MuJoCo", or None
      cause         None, or why no engine can be used (CAUSES)
      user_fixable, why, step   explain() for the cause (False, "", "" when available)
      detail        the technical reasons, for a "More detail" line and the log
      box3d_path, box3d_version, box3d_note   tools/box3d.py usable()'s answer, for the builder
      mujoco        mujoco_state()
    env: SCRAPSCRAP_BOX3D's value (None: the environment's); system, frozen, mujoco_error: another system, the
    packaged app or not, and tools/physics.py IMPORT_ERROR, for tests. Never raises: a check that stops with an
    error answers cause "check-failed"."""
    try:
        import box3d as B3
        try:
            path, version, note, code = B3.check(data_dir, env, system)
        except Exception as e:                          # noqa: BLE001 (then as without Box3D: MuJoCo may do it)
            path, version, note, code = None, None, f"the check for a Box3D library failed ({type(e).__name__}: {e})", "check-failed"
        mj = mujoco_state(mujoco_error)
        mj_note = {"ready": "", "missing": "MuJoCo is not installed", "broken": "MuJoCo is installed but would not load"}[mj]
        if mj == "broken":
            import physics as PH
            e = PH.IMPORT_ERROR if mujoco_error is _UNSET else mujoco_error
            mj_note += f" ({type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''})"
        out = dict(available=True, engine=None, cause=None, user_fixable=False, why="", step="", detail="",
                   box3d_path=path, box3d_version=version, box3d_note=note, mujoco=mj)
        if path is not None:
            return dict(out, engine=B3.name(version))
        if mj == "ready":                               # not a problem: the editor's other engine does it
            return dict(out, engine="MuJoCo", detail=f"not Box3D: {note}" if note else "")
        cause = FROM_BOX3D.get(code, "check-failed")
        return dict(out, available=False, cause=cause, detail=f"Box3D: {note}; {mj_note}",
                    **explain(cause, frozen, mj))
    except Exception as e:                              # noqa: BLE001 (a check never stops a build or the set-up)
        return dict(available=False, engine=None, cause="check-failed", box3d_path=None, box3d_version=None,
                    box3d_note="", mujoco="missing", detail=f"the check stopped: {type(e).__name__}: {e}",
                    **explain("check-failed", frozen))


def not_run_warning(av):
    """The build warning when the physics cannot run (av: check()'s answer with available False): the cause's code
    in brackets, then the technical reasons. cause_of() reads the code back."""
    return f"physics: not run [{av['cause']}]: {av['detail']}, {LOWERED}"


def cause_of(warnings):
    """(cause, the warning) of the first build warning that says the build ran without the physics, or (None, None):
    the builder's "physics: not run [code]" and "physics: failed", and the two an older editor's build wrote
    (read as "no-engine")."""
    for w in warnings or ():
        w = str(w)
        m = NOT_RUN.match(w)
        if m:
            return (m.group(1) if m.group(1) in CAUSES else "check-failed"), w
        if FAILED.match(w):
            return "failed", w
        if LEGACY.match(w):
            return "no-engine", w
    return None, None


def without_physics(warnings, frozen=None, mujoco=None):
    """For a build's warnings: None when its physics ran (or had nothing to do), else what the page shows for a
    build made without physics: {"cause", "user_fixable", "why", "step", "detail": the warning}. The step is the one
    that holds here and now (the app or the source, MuJoCo as it is in this process)."""
    cause, raw = cause_of(warnings)
    if cause is None:
        return None
    if mujoco is None:
        try:
            mujoco = mujoco_state()
        except Exception:                               # noqa: BLE001 (then as if it were not installed)
            mujoco = "missing"
    return dict(cause=cause, detail=raw, **explain(cause, frozen, mujoco))
