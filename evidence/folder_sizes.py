"""Total byte size of game or build folders (the `du -sb` figure).

Backs: F-163.
Read only.

Run (from the repository root):
  .venv/bin/python -I evidence/folder_sizes.py <folder> [<folder> ...]
Pass the game's data folder, a backup copy of it and a built level's folder. With no argument the folders the editor
is configured with (game data and the pristine backup) are measured.

Prints, per folder, the sum of its file sizes in bytes and in GB (1 GB = 10^9 bytes). This equals `du -sb` on a
file system whose directory entries have size 0 (btrfs); on ext4 `du -sb` adds a few KB per directory.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor")]
import paths  # noqa: E402


def size(folder):
    return sum(p.stat().st_size for p in Path(folder).rglob("*") if p.is_file() and not p.is_symlink())


args = [Path(a) for a in sys.argv[1:]] or [paths.game_data_dir(), paths.pristine_dir()]
for f in args:
    n = size(f)
    print(f"{n:>14,} B  {n / 1e9:.3f} GB  {paths.display(f) if hasattr(paths, 'display') else f.name}")
