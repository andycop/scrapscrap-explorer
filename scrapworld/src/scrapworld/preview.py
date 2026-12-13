# SPDX-License-Identifier: GPL-3.0-or-later
"""The preview picture of a world file: decoded with a size limit and re-encoded, so nothing from the original file
is passed on except pixels."""
import io
import struct

from .core import PREVIEW_MAX_PX, WorldError

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
# Chunks a preview may hold in the light check: the picture itself and fixed-size colour notes. Text, colour profiles
# (compressed, so they can expand) and animation are refused; the editor's own previews hold none of them.
PNG_CHUNKS = frozenset((b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND", b"gAMA", b"cHRM", b"sRGB", b"sBIT", b"pHYs",
                        b"bKGD", b"tIME"))


def png_chunk_problem(data, allowed=PNG_CHUNKS):
    """Why the PNG's chunk list is refused (a message), or None: a chunk not in allowed, or a chunk that runs past the
    end of the data. Reads only the 8 byte chunk headers."""
    pos, n = len(PNG_MAGIC), len(data)
    while pos < n:
        if pos + 12 > n:
            return "preview picture cannot be read"
        length, ctype = struct.unpack_from(">I4s", data, pos)
        if ctype not in allowed:
            return "preview picture holds parts that are not allowed (only the picture itself is)"
        pos += 12 + length
        if pos > n:
            return "preview picture cannot be read"
        if ctype == b"IEND":
            return None
    return "preview picture cannot be read"


def check_preview(data, max_px=PREVIEW_MAX_PX, strict=False):
    """Decode an untrusted PNG with bounded size (max_px on each side) and return a freshly encoded copy. strict: also
    refuse chunks outside PNG_CHUNKS before decoding."""
    from PIL import Image
    if not data.startswith(PNG_MAGIC):
        raise WorldError("preview is not a PNG")
    if strict:
        msg = png_chunk_problem(data)
        if msg:
            raise WorldError(msg)
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format != "PNG":
                raise WorldError("preview is not a PNG")
            w, h = im.size
            if not (1 <= w <= max_px and 1 <= h <= max_px):
                raise WorldError("preview picture is too large")
            im.load()
            rgb = im.convert("RGB")
    except WorldError:
        raise
    except Exception:
        raise WorldError("preview picture cannot be read")
    buf = io.BytesIO()
    rgb.save(buf, "PNG")
    return buf.getvalue()
