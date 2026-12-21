# SPDX-License-Identifier: GPL-3.0-or-later
"""Make the Windows app's zip from the built folder, with the program as the last entry (standard library only).

    python packaging/windows/make_zip.py "dist/SCRAPSCRAP Levels" SCRAPSCRAP-Levels-<version>-windows.zip

The zip holds the folder under its own name ("SCRAPSCRAP Levels/..."), as the hand-made zips before it did. Entries
in this order: everything under _internal (path order, each folder before what is in it), any other file beside the
program, then "<program>.exe.config", then the program "<program>.exe" last. Files are compressed with deflate
(level 9), folders are stored; times and order come from the folder only, so the same folder gives the same entries.

Why the program last: a tool that unpacks in the zip's own order (tar and Python's zipfile do; 7-Zip and most others
are expected to, not checked) then writes the program only once every file it needs is on disk, so a start during the
unpacking finds no program rather than a half-written app. Windows' own Extract All does not keep to the zip's order (measured on Windows 11 with
1.5.0-rc.7: it writes each folder's own files by name, then its subfolders, so the program comes first whatever the
zip's order); for it, the start check in app.py (appfiles.py) is what helps.

Before it writes anything it checks the folder against the build's list of the app's files (appfiles.py) and stops
if a file is missing or has another size.
"""
import os
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import appfiles  # noqa: E402

INTERNAL = appfiles.INTERNAL
LEVEL = 9                                                # deflate level: the hand-made zips were about this size


def program_of(folder):
    """The program's file name: "<folder name>.exe", the name the spec gives it."""
    exe = Path(folder) / f"{Path(folder).name}.exe"
    if not exe.is_file():
        raise SystemExit(f"make_zip: no program {exe.name} in {folder}")
    return exe.name


def entries(folder):
    """[(path in the zip, path on disk)] in the zip's order (see the top of this file); a folder's ends in "/"."""
    folder = Path(folder)
    top = folder.name
    program = program_of(folder)
    config = f"{program}.config"
    inside, beside = [], []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames.sort()
        rel = Path(dirpath).relative_to(folder).as_posix()
        if rel == ".":
            if INTERNAL not in dirnames:
                raise SystemExit(f"make_zip: no {INTERNAL} folder in {folder}")
            dirnames[:] = [INTERNAL] + [d for d in dirnames if d != INTERNAL]
            beside += [(f"{top}/{f}", Path(dirpath) / f) for f in sorted(filenames) if f not in (program, config)]
            continue
        target = inside if rel == INTERNAL or rel.startswith(INTERNAL + "/") else beside
        target.append((f"{top}/{rel}/", Path(dirpath)))
        target += [(f"{top}/{rel}/{f}", Path(dirpath) / f) for f in sorted(filenames)]
    tail = [(f"{top}/{config}", folder / config)] if (folder / config).is_file() else []
    return [(f"{top}/", folder)] + inside + beside + tail + [(f"{top}/{program}", folder / program)]


def make(folder, zip_path):
    """Write zip_path from folder (through a .partial file, renamed when complete). Returns the number of entries."""
    folder, zip_path = Path(folder).resolve(), Path(zip_path)
    program = program_of(folder)
    problem = appfiles.check(folder)
    if problem:
        raise SystemExit(f"make_zip: the folder is not the complete build: {problem}")
    if not (folder / INTERNAL / appfiles.NAME).is_file():
        print(f"make_zip: note: no {appfiles.NAME} in {folder / INTERNAL} (a build before the start check)")
    todo = entries(folder)
    partial = zip_path.with_name(zip_path.name + ".partial")
    with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=LEVEL) as z:
        for name, src in todo:
            info = zipfile.ZipInfo(name, date_time=_zip_time(src.stat().st_mtime))
            if name.endswith("/"):
                info.compress_type = zipfile.ZIP_STORED
                info.external_attr = 0o40755 << 16 | 0x10          # a folder (unix mode and the MS-DOS flag)
                z.writestr(info, b"")
            else:
                info.compress_type = zipfile.ZIP_DEFLATED
                info.compress_level = info._compresslevel = LEVEL   # an own ZipInfo takes no level from the zip
                info.external_attr = 0o100644 << 16
                with open(src, "rb") as fh, z.open(info, "w") as out:
                    while chunk := fh.read(1 << 20):
                        out.write(chunk)
    os.replace(partial, zip_path)
    print(f"make_zip: {zip_path} ({len(todo)} entries, {zip_path.stat().st_size:,} bytes; last: {program})")
    return len(todo)


def _zip_time(t):
    """A file time for the zip (local time, as zip tools write it; a zip cannot hold a time before 1980)."""
    import time
    return max((1980, 1, 1, 0, 0, 0), time.localtime(t)[:6])


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        sys.exit(2)
    make(sys.argv[1], sys.argv[2])
