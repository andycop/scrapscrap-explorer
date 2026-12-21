# SPDX-License-Identifier: GPL-3.0-or-later
"""What the player page (static/play.html) keeps about levels it fetched for playing, and the editor's own disk rule for
their builds.

A level the player page fetched (a shipped example it imported, and later a level from the site) gets a small record,
levels/<name>/player.json (MARK), written right after the import: the level's name, what it was made from, and the
level's fingerprint (server.source_fingerprint) and "modified" time at that moment. The page stamps "played" in it each
time it puts the level in the game. No other level ever gets one, and the editor's level copy does not copy it.

A level counts as fetched only while that record is intact and the level is exactly as it was imported: same folder
name, same fingerprint, same "modified" time. Any save in the editor changes "modified", so a fetched level that was
opened and saved in the editor is the user's own from then on, for good (fetched() is False even if the changes are
undone). Anything that cannot be read counts as the user's own.

The disk rule (the editor's choice, not a rule of the game): a build is a full copy of the game's big file, about
1 GB. When the player page starts a build (server.play_start), the builds of fetched levels are removed beyond the
KEEP most recently played fetched levels. Never removed: the build of a level that is not fetched (made, edited or
imported in the editor), of the level being played now, of the level in the game now; and nothing at all while a
build, an install or a restore runs, or when what the game holds cannot be told. Only the build folder goes: the level
itself stays (and shows "not built yet"); the build's time is kept in the record so the page can still say how long
building it took. See plan() and server.play_start, which holds the locks.
"""
import json
import shutil
import time
from pathlib import Path

MARK = "player.json"
KEEP = 3                                                 # builds of fetched levels kept, by most recently played
GONE = "build.removing"                                  # a build folder being removed (left over if removal failed)


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def read_mark(d):
    """The record of a level the player page fetched, or None (none, unreadable, or not for this folder)."""
    try:
        m = json.loads((Path(d) / MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(m, dict) or m.get("kind") != "fetched" or m.get("name") != Path(d).name:
        return None
    if not isinstance(m.get("fingerprint"), str) or not isinstance(m.get("modified"), (str, type(None))):
        return None
    return m


def _write(d, m):
    p = Path(d) / MARK
    tmp = p.with_name(MARK + ".tmp")
    tmp.write_text(json.dumps(m, indent=1), encoding="utf-8")
    tmp.replace(p)


def _modified(d):
    doc = json.loads((Path(d) / "level.json").read_text(encoding="utf-8"))
    return doc.get("modified") if isinstance(doc, dict) else object()


def mark_fetched(d, fingerprint, source, maker=""):
    """Write the record for a level the player page has just imported. source: what it was made from, e.g.
    {"example": "scrap-scrap-welcome.scrapworld"}."""
    _write(d, dict(kind="fetched", name=Path(d).name, source=source, maker=maker or "", fingerprint=fingerprint,
                   modified=_modified(d), imported=now(), played=None))


def fetched(d, fingerprint):
    """True when the level in folder d is one the player page fetched and it is still exactly as imported.
    fingerprint: a function of the folder (server.source_fingerprint). Any doubt: False (the user's own)."""
    m = read_mark(d)
    if m is None:
        return False
    try:
        return fingerprint(Path(d)) == m["fingerprint"] and _modified(d) == m["modified"]
    except Exception:                                    # noqa: BLE001 (unreadable: the user's own)
        return False


def stamp_played(d, fingerprint):
    """Note that the player page is playing the level now (only for a fetched level). Returns True if stamped."""
    if not fetched(d, fingerprint):
        return False
    m = read_mark(d)
    m["played"] = now()
    _write(d, m)
    return True


def build_seconds(d):
    """How long the level's last build took (its stats.json timings total), else the time kept in the record from a
    build the disk rule removed, else None."""
    try:
        t = json.loads((Path(d) / "build" / "stats.json").read_text(encoding="utf-8"))["timings"]["total"]
        if isinstance(t, (int, float)) and 0 < t < 1e6:
            return float(t)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    m = read_mark(d)
    t = m.get("last_build_seconds") if m else None
    return float(t) if isinstance(t, (int, float)) and 0 < t < 1e6 else None


def plan(root, playing, in_game, fingerprint, keep=KEEP):
    """Which build folders the rule removes now: {"remove": [name, ...], "kept": [name, ...]} over the level folders
    in root. playing: the level the page is about to play; in_game: the level whose build is in the game (or None).
    Ranks the fetched levels by when they were last played (playing first), keeps the builds of the first keep of
    them, and lists the other fetched levels that have a build folder. Never lists playing, in_game, or a level that
    is not fetched (fetched())."""
    root = Path(root)
    rows = []
    if root.is_dir():
        for d in root.iterdir():
            if not d.is_dir() or not fetched(d, fingerprint):
                continue
            played = "9999" if d.name == playing else str(read_mark(d).get("played") or "")
            rows.append((played, d.name, (d / "build").is_dir()))
    rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
    kept = [r[1] for r in rows[:keep]]
    remove = [n for _, n, has in rows[keep:] if has and n != playing and n != in_game]
    return dict(remove=remove, kept=kept)


def set_aside(d):
    """Move a level's build folder aside (one rename, so the build is gone for the editor at once) and keep the
    build's time in the record. Returns the moved folder."""
    d = Path(d)
    secs = build_seconds(d)
    m = read_mark(d)
    if m is not None and secs:
        m["last_build_seconds"] = round(secs, 1)
        _write(d, m)
    to = d / f"{GONE}-{int(time.time() * 1000)}"
    (d / "build").rename(to)
    return to


def remove_aside(folders):
    """Delete folders moved aside by set_aside. A folder that cannot be deleted now is left for clean_leftovers."""
    for f in folders:
        shutil.rmtree(f, ignore_errors=True)


def clean_leftovers(root):
    """Delete build folders an earlier removal moved aside but could not delete (only those, only in level folders)."""
    root = Path(root)
    if not root.is_dir():
        return
    for d in root.iterdir():
        if d.is_dir():
            for f in d.glob(GONE + "-*"):
                if f.is_dir():
                    shutil.rmtree(f, ignore_errors=True)
