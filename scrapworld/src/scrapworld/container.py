# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading the zip container of an untrusted world file: exact member names only, bounded reads (zip bombs), plain
files only, stored or deflated, nothing used as a path."""
import io
import struct
import zipfile

from .core import CAPS, EXACT_SIZE, MAX_FILE, MEMBER_SETS, MEMBERS, MEMBERS_TEXT, WorldError, size_text


def _eocd_entries(data):
    """Entry count from the end of central directory record, read before zipfile parses the directory."""
    i = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
    if i < 0 or i + 22 > len(data):
        raise WorldError("not a world file (not a zip)")
    return struct.unpack_from("<H", data, i + 10)[0]


def read_members(data, max_file=MAX_FILE, caps=None):
    """The members of an untrusted world file (bytes) as {name: bytes}, each within its cap (caps: {name: bytes},
    default CAPS) and the grids of exactly 600 x 600 cells. Raises WorldError."""
    caps = CAPS if caps is None else caps
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise WorldError("empty file")
    if len(data) > max_file:
        raise WorldError(f"file is larger than {size_text(max_file)}")
    data = bytes(data)
    if _eocd_entries(data) != len(MEMBERS):
        raise WorldError("world file must contain exactly: " + MEMBERS_TEXT)
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        infos = zf.infolist()
    except WorldError:
        raise
    except Exception:
        raise WorldError("not a world file (zip cannot be read)")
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
