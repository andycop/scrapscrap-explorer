# SPDX-License-Identifier: GPL-3.0-or-later
"""scrapworld: the .scrapworld share file format of the SCRAPSCRAP level editor, without game data.

Shared by the editor (editor/worldfile.py re-exports it and adds the checks that need the editor's base data) and the
level sharing website (light_check). Needs only the standard library, numpy and Pillow.
"""
from .container import read_members
from .contenthash import canonical_level, content_hash, content_hash_members, file_sha256, hashes
from .core import (ADDED_RE, CAPS, EXACT_SIZE, DIRECTORY_MAX, EXT, FORMAT, FORMATS, GAME_FILES, KIND, LEVEL_FORMAT, LEVEL_GAME_KEYS,
                   MAX_ADDED_CRANES, MAX_FILE, MEMBER_SETS, MEMBERS, MEMBERS_ABS, MEMBERS_TEXT, N, POUR_MAX,
                   PHYSICS_AREA_BYTES, PREVIEW_MAX_PX, SCRAP_MEMBERS, TEXT_MAX, FormatOnly, WorldError, check_grids,
                   check_level, check_stated_pieces, check_world, clean_text, free_name, physics_area_mask,
                   physics_area_text, safe_name, utc_now, valid_name)
from .light import Limits, light_check
from .preview import check_preview

__version__ = "1.4.3"

__all__ = [
    "ADDED_RE", "CAPS", "DIRECTORY_MAX", "EXACT_SIZE", "EXT", "FORMAT", "FORMATS", "GAME_FILES", "KIND", "LEVEL_FORMAT",
    "LEVEL_GAME_KEYS", "MAX_ADDED_CRANES", "MAX_FILE", "MEMBER_SETS", "MEMBERS", "MEMBERS_ABS", "MEMBERS_TEXT", "N",
    "PHYSICS_AREA_BYTES", "POUR_MAX", "PREVIEW_MAX_PX", "SCRAP_MEMBERS", "TEXT_MAX", "FormatOnly", "Limits", "WorldError",
    "canonical_level", "check_grids", "check_level", "check_preview", "check_stated_pieces", "check_world", "clean_text", "content_hash",
    "content_hash_members", "file_sha256", "free_name", "hashes", "light_check", "physics_area_mask", "physics_area_text", "read_members", "safe_name",
    "utc_now", "valid_name", "__version__",
]
