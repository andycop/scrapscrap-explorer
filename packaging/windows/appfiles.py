# SPDX-License-Identifier: GPL-3.0-or-later
"""The list of the Windows app's own files, written by the build and checked at each start (standard library only).

Why: Windows' Extract All writes the program file first (a folder's own files come before its subfolders) and the
libraries under _internal over the next 20 seconds or so, and the folder looks complete from the first second. A
start in that time failed deep inside a library (numpy: "DLL load failed while importing _multiarray_umath"). With
this list the launcher (app.py) finds out first, in milliseconds, and says so plainly.

The build (scrapscrap-levels.spec, after COLLECT) writes _internal/app-files.json: every file of the app's folder
with its size, except the program itself (it is running, and a renamed program must not count as missing) and the
list. At a start, check() lists the folders once (os.scandir: on Windows the sizes come with the listing, nothing is
opened or read) and compares. A file that is missing or has another size makes the start stop with a plain message.
Files that are not in the list (an earlier copy's settings beside the program, say) are ignored. No list (a run from
source, the Mac app, a build before this one): nothing is checked.

Run: python packaging/windows/appfiles.py write <app folder> <program file name>   (what the spec does)
     python packaging/windows/appfiles.py check <app folder>
"""
import json
import os
import sys
from pathlib import Path

NAME = "app-files.json"                                  # in _internal; Extract All writes it among the first files
INTERNAL = "_internal"


def _sizes(app_dir, skip=()):
    """{relative path with "/": size} of every file under app_dir, listed with os.scandir."""
    out, todo = {}, [(Path(app_dir), "")]
    while todo:
        folder, rel = todo.pop()
        with os.scandir(folder) as it:
            for e in it:
                r = f"{rel}{e.name}"
                if e.is_dir(follow_symlinks=False):
                    todo.append((Path(e.path), r + "/"))
                elif r not in skip:
                    out[r] = e.stat(follow_symlinks=False).st_size
    return out


def write(app_dir, program):
    """Write the list into app_dir/_internal for the folder as it is now. program: the program's file name, left
    out. Returns the list's path."""
    app_dir = Path(app_dir)
    target = app_dir / INTERNAL / NAME
    files = dict(sorted(_sizes(app_dir, skip={program, f"{INTERNAL}/{NAME}"}).items()))
    target.write_text(json.dumps({"files": len(files), "bytes": sum(files.values()), "sizes": files}, indent=0),
                      encoding="utf-8")
    return target


def check(app_dir, internal_dir=None):
    """None when every listed file is there with its size, or when there is no list. Otherwise the technical detail
    (for the log): how many files are missing or of another size, and the first few of them."""
    app_dir = Path(app_dir)
    listed = Path(internal_dir or app_dir / INTERNAL) / NAME
    try:
        want = json.loads(listed.read_text(encoding="utf-8"))["sizes"]
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        return f"the list of the app's files ({listed}) cannot be read: {type(e).__name__}: {e}"
    try:
        have = {k.casefold(): v for k, v in _sizes(app_dir).items()}
    except OSError as e:
        return f"the app's folder ({app_dir}) cannot be listed: {type(e).__name__}: {e}"
    missing = [k for k in want if k.casefold() not in have]
    other = [k for k in want if k.casefold() in have and have[k.casefold()] != want[k]]
    if not missing and not other:
        return None
    say = [f"{len(missing)} of the {len(want)} files listed in {listed.name} are missing" if missing else "",
           f"{len(other)} have another size than listed" if other else ""]
    names = [f"missing: {k}" for k in missing[:5]] + [f"other size: {k} ({have[k.casefold()]} bytes, listed "
                                                      f"{want[k]})" for k in other[:5]]
    return f"in {app_dir}: " + ", ".join(s for s in say if s) + "\n  " + "\n  ".join(names)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "check":
        problem = check(sys.argv[2])
        print(problem or "complete (or no list)")
        sys.exit(1 if problem else 0)
    if len(sys.argv) == 4 and sys.argv[1] == "write":
        print(write(sys.argv[2], sys.argv[3]))
        sys.exit(0)
    print("usage: appfiles.py check <app folder> | write <app folder> <program file name>", file=sys.stderr)
    sys.exit(2)
