# SPDX-License-Identifier: GPL-3.0-or-later
"""The pairing store (editor/sitetoken.py): where the site token is kept, that it is written atomically and private to
the user, and that it never shows in repr, str, format, JSON or error text. Works in a temporary folder only; never
reads or writes the real per-user folder.

Run: python -I editor/tests/test_sitetoken.py
"""
import json
import os
import pickle
import stat
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
import sitetoken  # noqa: E402
from sitetoken import Pairing, StoreError, Token, TokenStore  # noqa: E402

ROOT = needs.temp_root("scrapedit-sitetoken-test-")
failures, passed = [], 0
SECRET = "swt1_" + "A" * 20 + "b-_" + "9" * 20                     # 43 characters after the prefix
OTHER = "swt1_" + "Z" * 43
POSIX = os.name == "posix"


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def pairing(token=SECRET, site="https://scrapscrap-explorer.com"):
    return Pairing(site_url=site, token=Token(token), token_id="tk_abcdefgh", member_id="m_4k2p9x7q",
                   display_name="ExampleMaker", scopes=("share", "play"), paired_at="2026-12-14T10:00:00Z")


# ---- the folder per platform
saved = (sys.platform, dict(os.environ))
try:
    os.environ.pop("SCRAPEDIT_PAIRING_DIR", None)
    os.environ.pop("XDG_CONFIG_HOME", None)
    sys.platform = "linux"
    check("Linux default: ~/.config/scrapedit", sitetoken.default_dir() == Path.home() / ".config" / "scrapedit")
    # an absolute path on the system running the test ("/xdg/conf" has no drive, so Windows counts it as relative)
    os.environ["XDG_CONFIG_HOME"] = str(ROOT / "xdg")
    check("Linux: $XDG_CONFIG_HOME/scrapedit", sitetoken.default_dir() == ROOT / "xdg" / "scrapedit")
    os.environ["XDG_CONFIG_HOME"] = "relative/conf"
    check("Linux: a relative XDG_CONFIG_HOME is ignored", sitetoken.default_dir() == Path.home() / ".config" / "scrapedit")
    sys.platform = "darwin"
    check("macOS: ~/Library/Application Support/scrapedit",
          sitetoken.default_dir() == Path.home() / "Library" / "Application Support" / "scrapedit")
    sys.platform = "win32"
    os.environ["APPDATA"] = str(ROOT / "Roaming")
    check("Windows: %APPDATA%\\scrapedit", sitetoken.default_dir() == ROOT / "Roaming" / "scrapedit")
    os.environ["SCRAPEDIT_PAIRING_DIR"] = str(ROOT / "override")
    check("SCRAPEDIT_PAIRING_DIR wins", sitetoken.default_dir() == ROOT / "override")
    check("the store is not in the editor's folder", EDITOR not in TokenStore().folder.parents)
finally:
    sys.platform = saved[0]
    os.environ.clear()
    os.environ.update(saved[1])

# ---- the folder on the system running the test (sys.platform not faked; only the folder name is worked out, nothing
# is read or written there)
saved = dict(os.environ)
try:
    os.environ.pop("SCRAPEDIT_PAIRING_DIR", None)
    if sys.platform == "win32":
        os.environ["APPDATA"] = str(ROOT / "Roaming")
        check("this system (Windows): %APPDATA%\\scrapedit", sitetoken.default_dir() == ROOT / "Roaming" / "scrapedit")
        os.environ.pop("APPDATA")
        check("this system (Windows): no APPDATA gives ~\\AppData\\Roaming\\scrapedit",
              sitetoken.default_dir() == Path.home() / "AppData" / "Roaming" / "scrapedit")
    elif sys.platform == "darwin":
        os.environ["XDG_CONFIG_HOME"] = str(ROOT / "xdg")
        check("this system (macOS): ~/Library/Application Support/scrapedit, XDG_CONFIG_HOME not used",
              sitetoken.default_dir() == Path.home() / "Library" / "Application Support" / "scrapedit")
    else:
        os.environ["XDG_CONFIG_HOME"] = str(ROOT / "xdg")
        check(f"this system ({sys.platform}): $XDG_CONFIG_HOME/scrapedit",
              sitetoken.default_dir() == ROOT / "xdg" / "scrapedit")
        os.environ.pop("XDG_CONFIG_HOME")
        check(f"this system ({sys.platform}): ~/.config/scrapedit",
              sitetoken.default_dir() == Path.home() / ".config" / "scrapedit")
finally:
    os.environ.clear()
    os.environ.update(saved)
for name, here in (("Windows", sys.platform == "win32"), ("macOS", sys.platform == "darwin"),
                   ("Linux", sys.platform not in ("win32", "darwin"))):
    if not here:
        print(f"  skip  this system ({name}) checks: this is {sys.platform} (its folder logic is checked above with the platform faked)")

# ---- the token hides itself
t = Token(SECRET)
shown = [repr(t), str(t), f"{t}", f"{t!r}", "%s" % t, repr(pairing()), str(pairing()), repr([t, {"k": t}])]
check("repr, str and format never show the token", all(SECRET not in s and "swt1_" not in s for s in shown), shown)
try:
    json.dumps({"t": t})
    check("json.dumps refuses a Token", False)
except TypeError as e:
    check("json.dumps refuses a Token, without its text", SECRET not in str(e))
try:
    pickle.dumps(t)
    check("pickle refuses a Token", False)
except TypeError as e:
    check("pickle refuses a Token, without its text", SECRET not in str(e))
try:
    Token("swt1_short")
    check("a malformed token is refused", False)
except ValueError as e:
    check("a malformed token is refused, without its text", "swt1_short" not in str(e))
check("tokens compare by value", Token(SECRET) == Token(SECRET) and Token(SECRET) != Token(OTHER))
check("reveal gives the text back", t.reveal() == SECRET)
try:
    t._v = OTHER
    check("a Token cannot be changed", False)
except AttributeError:
    check("a Token cannot be changed", t.reveal() == SECRET)
pub = pairing().public()
check("public() has no token and no token id", "swt1_" not in json.dumps(pub) and "tk_" not in json.dumps(pub)
      and set(pub) == {"paired", "display_name", "scopes", "paired_at", "site_url"}, pub)

# ---- save, load, delete
os.umask(0o022)
st = TokenStore(ROOT / "user" / "scrapedit")
check("nothing stored yet", st.load() is None)
st.save(pairing())
p = st.load()
check("saved and loaded back", p == pairing(), repr(p))
check("the file holds the token (and only this file)", SECRET in st.file.read_text(encoding="utf-8"))
check("no temporary file left", [x.name for x in st.folder.iterdir()] == [sitetoken.FILE_NAME])
if POSIX:
    check("file mode 0600", stat.S_IMODE(st.file.stat().st_mode) == 0o600, oct(st.file.stat().st_mode))
    check("folder mode 0700", stat.S_IMODE(st.folder.stat().st_mode) == 0o700, oct(st.folder.stat().st_mode))
    os.umask(0o000)                                   # a careless umask still gives a private file
    st.save(pairing(OTHER))
    check("file mode 0600 with umask 000", stat.S_IMODE(st.file.stat().st_mode) == 0o600)
    os.umask(0o022)
    os.chmod(st.folder, 0o755)
    st.save(pairing(OTHER))
    check("an existing folder is made private again", stat.S_IMODE(st.folder.stat().st_mode) == 0o700)
    os.chmod(st.file, 0o644)
    st.load()
    check("a file made readable by others is made private on load", stat.S_IMODE(st.file.stat().st_mode) == 0o600)
    # the temporary file is private before any byte is written: os.open is asked for 0600 with O_EXCL
    seen = []
    real_open = os.open

    def spy_open(path, flags, mode=0o777, *a, **k):
        fd = real_open(path, flags, mode, *a, **k)
        if str(path).endswith(".tmp"):
            seen.append((mode, flags & os.O_EXCL, stat.S_IMODE(os.fstat(fd).st_mode), os.fstat(fd).st_size))
        return fd
    os.open = spy_open
    try:
        st.save(pairing())
    finally:
        os.open = real_open
    check("temporary file created 0600, exclusive, empty", seen == [(0o600, os.O_EXCL, 0o600, 0)], seen)
else:
    print("  skip  POSIX modes (Windows relies on the profile folder's access list)")
check("replaced atomically: the new pairing is there", st.load() == pairing())

real_replace = os.replace


def failing_replace(a, b):
    raise OSError(28, "No space left on device")


os.replace = failing_replace
try:
    st.save(pairing(OTHER))
    check("a failed save raises StoreError", False)
except StoreError as e:
    check("a failed save raises StoreError without the token", SECRET not in str(e) and OTHER not in str(e), str(e))
finally:
    os.replace = real_replace
check("  the old pairing is untouched", st.load() == pairing())
check("  and no temporary file is left", [x.name for x in st.folder.iterdir()] == [sitetoken.FILE_NAME])

check("load_for the same site", st.load_for("https://scrapscrap-explorer.com") == pairing())
check("load_for another site gives None", st.load_for("http://127.0.0.1:9999") is None)
check("  and leaves the pairing in place", st.load() == pairing())

for bad in (b"not json", b"[]", b'{"format": 2}', json.dumps(dict(format=1, site_url="x", access_token="swt1_bad",
            token_id="t", member_id="m", display_name="d", scopes=[])).encode(), b"\xff\xfe"):
    st.file.write_bytes(bad)
    if st.load() is not None:
        check(f"an unusable file is not a pairing: {bad[:20]!r}", False)
        break
else:
    check("unusable files read as not paired", True)

st.save(pairing())
(st.folder / f".{sitetoken.FILE_NAME}.abc.tmp").write_text("x")
check("delete says a pairing was there", st.delete() is True)
check("  file and stray temporary files gone", list(st.folder.iterdir()) == [])
check("delete again says nothing was there", st.delete() is False)
check("a store in a folder that does not exist reads as not paired", TokenStore(ROOT / "none").load() is None)
check("TokenStore repr names the folder only", "swt1_" not in repr(st))

st.file.write_bytes(b"[" * 100000 + b"]" * 100000)
try:
    check("a pairing file nested too deep reads as not paired", st.load() is None)
except RecursionError:
    check("a pairing file nested too deep reads as not paired", False, "RecursionError")

st.save(pairing())
check("delete_if with another token: kept", st.delete_if(Token(OTHER)) is False and st.load() == pairing())
check("delete_if with the stored token: removed", st.delete_if(Token(SECRET)) is True and st.load() is None)
check("delete_if when nothing is stored", st.delete_if(Token(SECRET)) is False)


class RacingStore(TokenStore):
    """Reads the old pairing, then another thread saves a new one before delete_if decides."""

    def load(self):
        p = super().load()
        if not getattr(self, "raced", False):
            self.raced = True
            self.saver = threading.Thread(target=TokenStore(self.folder).save, args=(pairing(OTHER),))
            self.saver.start()
            self.saver.join(0.5)                       # blocks on the store's lock, so it does not finish here
        return p


rs = RacingStore(ROOT / "race")
rs.save(pairing())
dropped = rs.delete_if(Token(SECRET))
rs.saver.join(10)
check("a pairing saved while delete_if runs is not deleted by it",
      dropped is True and TokenStore(ROOT / "race").load() == pairing(OTHER))

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
