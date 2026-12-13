# SPDX-License-Identifier: GPL-3.0-or-later
"""The content hash and file hash of a world file, as the site contract defines them (contract.md, "Content hash";
the reference is the site's contract/tools/content_hash.py, which this gives the same bytes as).

content_hash is the SHA-256 of: the tag, then the canonical level.json, the name of the scrap grid member, sculpt.f32
and the scrap grid member, each part preceded by its length as an 8 byte big-endian integer. Canonical level.json:
parsed (NaN and Infinity refused; a duplicate key keeps the last value), top-level name, created and modified
removed, written with sorted keys, no whitespace and non-ASCII as UTF-8. world.json and preview.png are left out.
"""
import hashlib
import json

from .container import read_members
from .core import SCRAP_MEMBERS, WorldError, _no_constants

TAG = b"scrapworld-content-hash/1\n"
DROP = ("name", "created", "modified")


def canonical_level(raw):
    """The canonical bytes of a level.json member."""
    doc = json.loads(raw.decode("utf-8"), parse_constant=_no_constants)
    if not isinstance(doc, dict):
        raise WorldError("level.json must be an object")
    for k in DROP:
        doc.pop(k, None)
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _part(h, b):
    h.update(len(b).to_bytes(8, "big"))
    h.update(b)


def content_hash_members(members):
    """The content hash of one world file's members ({name: bytes})."""
    scrap = [m for m in SCRAP_MEMBERS if m in members]
    if len(scrap) != 1:
        raise WorldError("exactly one scrap grid member expected")
    h = hashlib.sha256()
    h.update(TAG)
    _part(h, canonical_level(members["level.json"]))
    _part(h, scrap[0].encode("ascii"))
    _part(h, members["sculpt.f32"])
    _part(h, members[scrap[0]])
    return h.hexdigest()


def file_sha256(data):
    return hashlib.sha256(data).hexdigest()


def content_hash(data):
    """The content hash of a world file (bytes), its members read with the container's caps. It does not check the
    file: run the light check (or the editor's import) first when the file is untrusted."""
    return content_hash_members(read_members(data))


def hashes(data):
    """{file_sha256, content_hash} of a world file (bytes)."""
    return {"file_sha256": file_sha256(data), "content_hash": content_hash(data)}
