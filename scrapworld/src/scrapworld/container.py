# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading the zip container of an untrusted world file: exact member names only, bounded reads (zip bombs), plain
files only, stored or deflated, nothing used as a path."""
import io
import struct
import zipfile

from .core import CAPS, DIRECTORY_MAX, EXACT_SIZE, MAX_FILE, MEMBER_SETS, MEMBERS, MEMBERS_TEXT, WorldError, size_text


END_SIG = b"PK\x05\x06"
END_SIZE = 22                                          # the end record without its comment
END_SEARCH = END_SIZE + 0xFFFF                         # the record and the longest comment


def end_record_offset(data):
    """Where the end record zipfile will use starts (the bytes of a whole file), found the way zipfile finds it
    (zipfile._EndRecData): the last 22 bytes when they start with the signature and state no comment, else the last
    signature in the final 64 KB + 22 bytes. None when there is none with a whole record after it. Searching only for
    the last signature is not the same: the signature can stand inside the fields of the record zipfile uses."""
    n = len(data)
    if n >= END_SIZE and data[n - END_SIZE:n - END_SIZE + 4] == END_SIG and data[n - 2:] == b"\0\0":
        return n - END_SIZE
    i = data.rfind(END_SIG, max(0, n - END_SEARCH))
    return i if i >= 0 and i + END_SIZE <= n else None


def _check_end(data):
    """The zip's end record, read before zipfile parses the directory (zipfile reads every entry the directory's stated
    size holds, whatever count the end record gives, and follows a zip64 locator). The record checked is the one
    zipfile will use. A world file has no zip64 records, exactly five entries and a small directory that ends where
    the end record starts. Returns the entry count. Raises WorldError."""
    i = end_record_offset(data)
    if i is None:
        raise WorldError("not a world file (not a zip)")
    if i >= 20 and data[i - 20:i - 16] == b"PK\x06\x07":
        raise WorldError("world file uses zip64 records, which the world file format never needs")
    disk, directory_disk, here, total, size, offset = struct.unpack_from("<4H2L", data, i + 4)
    if (disk, directory_disk) != (0, 0) or here != total or offset + size != i:
        raise WorldError("world file's zip directory is not one the editor writes")
    if size > DIRECTORY_MAX:
        raise WorldError(f"world file's zip directory is larger than {DIRECTORY_MAX >> 10} KB, the editor's limit")
    if total != len(MEMBERS):
        raise WorldError("world file must contain exactly: " + MEMBERS_TEXT)
    return total


def read_members(data, max_file=MAX_FILE, caps=None):
    """The members of an untrusted world file (bytes) as {name: bytes}, each within its cap (caps: {name: bytes},
    default CAPS) and the grids of exactly 600 x 600 cells. Raises WorldError."""
    caps = CAPS if caps is None else caps
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise WorldError("empty file")
    if len(data) > max_file:
        raise WorldError(f"file is larger than {size_text(max_file)}")
    data = bytes(data)
    if _check_end(data) != len(MEMBERS):
        raise WorldError("world file must contain exactly: " + MEMBERS_TEXT)
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        infos = zf.infolist()
    except WorldError:
        raise
    except Exception:
        raise WorldError("not a world file (zip cannot be read)")
    if any("\0" in i.orig_filename for i in infos):      # zipfile cuts a name at the NUL, so world.json<NUL>x reads as world.json
        raise WorldError("world file member names must be plain names")
    names = [i.filename for i in infos]
    if len(infos) != len(MEMBERS) or not any(sorted(names) == sorted(m) for m in MEMBER_SETS):
        raise WorldError("world file must contain exactly: " + MEMBERS_TEXT)
    raw = {}
    for info in infos:
        if info.flag_bits & 0x1:
            raise WorldError("encrypted world files are not supported")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise WorldError("unsupported compression in world file")
        if info.is_dir() or (info.external_attr >> 16) & 0o170000 not in (0, 0o100000):
            raise WorldError("world file members must be plain files")
        cap = caps[info.filename]
        if info.file_size > cap:
            raise WorldError(f"{info.filename} is too large")
        try:
            with zf.open(info) as f:
                b = f.read(cap + 1)
        except Exception:
            raise WorldError(f"{info.filename} cannot be read (damaged file)")
        if len(b) > cap:
            raise WorldError(f"{info.filename} is too large")
        if len(b) != info.file_size:
            raise WorldError(f"{info.filename} has the wrong size")
        if info.filename in EXACT_SIZE and len(b) != EXACT_SIZE[info.filename]:
            raise WorldError(f"{info.filename} must be a 600 x 600 grid")
        raw[info.filename] = b
    return raw
