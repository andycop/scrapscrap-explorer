# SPDX-License-Identifier: GPL-3.0-or-later
"""The Windows app's zip (packaging/windows/make_zip.py) from a stand-in of the built folder: the program is the last
entry and its .exe.config the one before it, everything under _internal comes first, every file and folder is in it
under the folder's own name, it unpacks to the same tree byte for byte, the same folder gives the same entries, and
a folder with a listed file missing (appfiles.py) or without its program is refused.

Run: python -I editor/tests/test_make_zip.py
"""
import filecmp
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "packaging" / "windows"))
import appfiles  # noqa: E402
import make_zip  # noqa: E402

TOP, PROGRAM = "SCRAPSCRAP Levels", "SCRAPSCRAP Levels.exe"
fails = 0


def check(msg, ok, extra=None):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    fails += 0 if ok else 1


def tree(root):
    """{relative path: bytes or None for a folder} of everything under root."""
    return {p.relative_to(root).as_posix(): (None if p.is_dir() else p.read_bytes()) for p in Path(root).rglob("*")}


def refused(folder, zip_path):
    try:
        make_zip.make(folder, zip_path)
    except SystemExit as e:
        return str(e)
    return None


with tempfile.TemporaryDirectory() as tmp:
    app = Path(tmp) / "dist" / TOP
    files = {PROGRAM: b"MZ" + bytes(range(256)) * 40, f"{PROGRAM}.config": b"<configuration/>",
             "LICENSE.txt": b"beside the program", "_internal/base_library.zip": b"PK" * 300,
             "_internal/python313.dll": b"MZ" * 500,
             "_internal/numpy/_core/_multiarray_umath.cp313-win_amd64.pyd": b"x" * 9,
             "_internal/numpy.libs/libscipy_openblas64_-x.dll": b"MZ" * 800, "_internal/Zeta/upper.txt": b"z",
             "_internal/empty.txt": b""}
    for rel, data in files.items():
        (app / rel).parent.mkdir(parents=True, exist_ok=True)
        (app / rel).write_bytes(data)
    (app / "_internal" / "empty-folder").mkdir()
    appfiles.write(app, PROGRAM)

    out = Path(tmp) / "app.zip"
    count = make_zip.make(app, out)
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        infos = z.infolist()
        check("no entry is damaged", z.testzip() is None)
    check("the program is the last entry", names[-1] == f"{TOP}/{PROGRAM}", names[-3:])
    check("its .exe.config the one before it", names[-2] == f"{TOP}/{PROGRAM}.config", names[-3:])
    inside = [i for i, n in enumerate(names) if n.startswith(f"{TOP}/_internal/")]
    check("everything under _internal comes first (after the top folder)",
          inside == list(range(1, len(inside) + 1)), names[:4])
    check("every entry is under the folder's own name", names[0] == f"{TOP}/" and all(n.startswith(f"{TOP}/")
                                                                                     for n in names), names[:2])
    check("each folder comes before what is in it", all(
        names.index(n.rsplit("/", 2)[0] + "/") < i for i, n in enumerate(names) if n.count("/") > 1), names)
    check("files are deflated, folders stored", all(
        (i.compress_type == zipfile.ZIP_STORED) == i.is_dir() for i in infos),
        [(i.filename, i.compress_type) for i in infos])
    check("the count it reports", count == len(names), (count, len(names)))

    unpacked = Path(tmp) / "unpacked"
    with zipfile.ZipFile(out) as z:
        z.extractall(unpacked)
    check("it unpacks to the same tree, byte for byte (with the list of the app's files)",
          tree(unpacked / TOP) == tree(app), sorted(set(tree(unpacked / TOP)) ^ set(tree(app))))
    check("the unpacked folder passes the start check", appfiles.check(unpacked / TOP) is None)

    again = Path(tmp) / "again.zip"
    make_zip.make(app, again)
    with zipfile.ZipFile(again) as z:
        same = [(i.filename, i.CRC, i.date_time) for i in z.infolist()] == [(i.filename, i.CRC, i.date_time)
                                                                             for i in infos]
    check("the same folder gives the same entries", same)
    check("nothing half written is left beside the zip", not list(Path(tmp).glob("*.partial")))

    (app / "_internal/numpy.libs/libscipy_openblas64_-x.dll").unlink()
    why = refused(app, Path(tmp) / "bad.zip") or ""
    check("a folder with a listed file missing is refused", "missing: _internal/numpy.libs/libscipy_openblas64_-x.dll"
          in why and not (Path(tmp) / "bad.zip").exists(), why)
    (app / PROGRAM).unlink()
    why = refused(app, Path(tmp) / "bad.zip") or ""
    check("a folder without its program is refused", "no program" in why, why)

print(f"\n{'FAIL' if fails else 'PASS'}: {fails} failed")
sys.exit(1 if fails else 0)
