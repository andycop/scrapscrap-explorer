# SPDX-License-Identifier: GPL-3.0-or-later
"""The site client (editor/siteclient.py) against a fake site on 127.0.0.1 (fakesite.py): headers, the token's
travels, redirects, edge replies, backoff and spacing, timeouts and caps, downloads, pairing, unpairing and share
uploads. Every request the client made is checked against the pinned contract (docs/site-contract/openapi.json), and
every default answer of the fake against its response schema. A guard fails the run if anything tries to reach an
address that is not this computer; waits are recorded on a fake clock, not slept.

Run: python -I editor/tests/test_siteclient.py
"""
import hashlib
import io
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
import fakesite  # noqa: E402
from fakesite import FakeSite, Reply, edge, error, redirect  # noqa: E402

fakesite.guard_network()
EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
ROOT = needs.temp_root("scrapedit-siteclient-test-")
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(ROOT / "never-used")      # no test may touch the real per-user folder
import release  # noqa: E402
import siteclient as sc  # noqa: E402
import sitetoken  # noqa: E402

LOG = io.StringIO()
_h = logging.StreamHandler(LOG)
_h.setLevel(logging.DEBUG)
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.DEBUG)

failures, passed = [], 0
RESULTS = []          # every Result, for the token search at the end
ALL_REQUESTS = []     # every request any fake saw, for the contract check at the end
SECRET = "swt1_" + "S3cr3t" * 7 + "x"


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


class Clock:
    """A fake monotonic clock; sleep() advances it and records the wait."""

    def __init__(self):
        self.t, self.waits = 1000.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.waits.append(round(s, 3))
        self.t += s


SITES = []


def site(**kw):
    s = FakeSite(**kw)
    SITES.append(s)
    return s


def store_for(name):
    return sitetoken.TokenStore(ROOT / name)


def client(fake_or_url, store=None, **kw):
    clk = Clock()
    url = fake_or_url.origin if isinstance(fake_or_url, FakeSite) else fake_or_url
    c = sc.Client(site_url=url, store=store or store_for(f"store-{uuid.uuid4().hex[:8]}"),
                  pacer=sc.Pacer(clock=clk, sleep=clk.sleep), sleep=clk.sleep, clock=clk,
                  connect_timeout=kw.pop("connect_timeout", 2), read_timeout=kw.pop("read_timeout", 2), long_read_timeout=2,
                  deadline=kw.pop("deadline", 5), long_deadline=5, **kw)
    c.clk = clk
    return c


def pair(c, token=SECRET):
    c.store.save(sitetoken.Pairing(site_url=c.origin, token=sitetoken.Token(token), token_id="tk_abcdefgh",
                                   member_id="m_4k2p9x7q", display_name="ExampleMaker", scopes=("share", "play"),
                                   paired_at="2026-12-14T10:00:00Z"))


def run(r):
    RESULTS.append(r)
    return r


def hdr_names(req):
    return sorted(k for k, _ in ((k.lower(), v) for k, v in req.header_items))


# ================================================================ basics
fs = site()
c = client(fs)
check("backoff schedule 5, 10, 20, 40, 60, 60", [sc.backoff_delay(i) for i in range(6)] == [5, 10, 20, 40, 60, 60])

r = run(c.info(platform="linux"))
check("info: Ok with the Info object", r.ok and r.data["editor"]["status"] == "update_available", repr(r))
q = fs.requests[-1]
check("info: exactly Host, Accept-Encoding, User-Agent, the two contract headers, and the first-check headers "
      "(test_firstcheck.py)",
      hdr_names(q) == ["accept-encoding", "cache-control", "host", "scrapworld-contract", "scrapworld-editor",
                       "scrapworld-first", "scrapworld-kind", "scrapworld-system", "user-agent"], hdr_names(q))
check("info: Accept-Encoding is identity (a request without the header gets the front end's challenge page)",
      q.headers.get("accept-encoding") == "identity", q.headers)
check("info: header values", q.headers["user-agent"] == "scrapedit" and q.headers["scrapworld-contract"] == "1.3"
      and q.headers["scrapworld-editor"] == release.RELEASE, q.headers)
check("info: platform query only", q.query == {"platform": ["linux"]}, q.query)
check("default platform is one of the contract's", sc.this_platform() in ("linux", "windows", "macos"))
n = len(fs.requests)
check("info is cached", c.info() is r and len(fs.requests) == n)
pair(c)
r = run(c.info(force=True))
check("info never carries the token, even when paired", r.ok and "authorization" not in fs.requests[-1].headers)
check("calls are spaced: one second between starts", c.clk.waits == [1.0], c.clk.waits)

# contract version: 1.3 until the site serves 1.4 (decision D4 option a)
info14 = fakesite.example("info.response")
info14["contract_max"] = "1.4"
fs.push("GET", "info", Reply(200, info14, contract="1.4"))
run(c.info(force=True))
run(c.level_version("seven-cranes", 2))
check("after info says contract_max 1.4, calls send 1.4", fs.requests[-1].headers["scrapworld-contract"] == "1.4")
info13 = fakesite.example("info.response")
info13["contract_max"] = "1.3"
fs.push("GET", "info", Reply(200, info13))
run(c.info(force=True))
run(c.level_version("seven-cranes", "current"))
check("and 1.3 again when the site serves 1.3", fs.requests[-1].headers["scrapworld-contract"] == "1.3")
too_old = fakesite.example("info.too-old.response")
fs.push("GET", "info", Reply(200, too_old))
run(c.info(force=True))
check("info too_old sets client.too_old", c.too_old is True)

# ================================================================ local refusals, no request made
n = len(fs.requests)
bad = [c.level_version("Seven Cranes", 2), c.level_version("seven-cranes", 0), c.level_version("seven-cranes", True),
       c.level_version("seven-cranes", "2"), c.level_version("../info", 1), c.version_by_hash("ABC"),
       c.share_status("../../token"), c.pair_poll("short")]
check("bad links, hashes and ids are refused locally", all(isinstance(x, sc.Refused) for x in bad), bad)
check("  without a request", len(fs.requests) == n)
check("  with the contract's sentence for links", bad[0].message == sc.BAD_LINK)
for url in ("http://example.com", "http://10.0.0.5:8000", "ftp://127.0.0.1", "https://user:pw@scrapscrap-explorer.com",
            "https://scrapscrap-explorer.com/path", "https://scrapscrap-explorer.com/?q=1", "", "not a url"):
    cc = client(url)
    r = run(cc.info())
    if not (isinstance(r, sc.Refused) and r.code == "bad_site_url"):
        check(f"site_url {url!r} refused", False, repr(r))
        break
else:
    check("plain http to a non-loopback host, other schemes, paths and user names: refused", True)
check("https and loopback http are accepted",
      sc.check_site_url("https://scrapscrap-explorer.com/")[0] == "https://scrapscrap-explorer.com"
      and sc.check_site_url("https://Example.org:443")[0] == "https://example.org"
      and sc.check_site_url("http://localhost:8080")[0] == "http://localhost:8080"
      and sc.check_site_url("http://127.0.0.1")[0] == "http://127.0.0.1")
for url in ("https://[::1]", "https://[::1]:8443/", "https://[2001:db8::1]"):
    o, m = sc.check_site_url(url)
    check(f"an IPv6 site_url {url!r} is refused with a message saying why", o is None and "IPv6" in m, (o, m))
check("default site_url is the canonical address", sc.DEFAULT_SITE_URL == "https://scrapscrap-explorer.com")
check("token call without a pairing: not_paired, no request",
      isinstance(run(client(fs).share_status("sh_abcdefgh12")), sc.Refused) and len(fs.requests) == n)

# ================================================================ edge replies (8.4)
fs.clear()
c = client(fs)
fs.push("GET", "info", edge(200), edge(403), edge(200))
r = run(c.info())
check("HTML 200 then HTML 403: not answering, never success", isinstance(r, sc.NotAnswering) and r.reason == "edge",
      repr(r))
check("  tried 3 times with waits of 5 s and 10 s", len(fs.requests) == 3 and c.clk.waits == [5.0, 10.0], c.clk.waits)
check("  with the contract's sentence", r.message == sc.NOT_ANSWERING)

fs.clear()
c = client(fs)
fs.push("GET", "info", edge(200), Reply(200, fakesite.example("info.response")))
r = run(c.info())
check("edge reply then the site: Ok on the second try", r.ok and len(fs.requests) == 2 and c.clk.waits == [5.0])

fs.clear()
c = client(fs)
fs.push("GET", "info", Reply(200, fakesite.example("info.response"), contract=None))
fs.push("GET", "info", Reply(200, fakesite.example("info.response"), contract=None))
fs.push("GET", "info", Reply(200, fakesite.example("info.response"), contract=None))
r = run(c.info())
check("JSON 200 without the contract header is never success", isinstance(r, sc.NotAnswering), repr(r))

fs.clear()
c = client(fs)
fs.push("GET", "info", Reply(503, "<html>busy</html>", ctype="text/html", contract=None, headers={"Retry-After": "30"}),
        edge(200))
r = run(c.info(), )
check("Retry-After on an edge reply is honoured (30 s, not 5 s)", c.clk.waits[:1] == [30.0], c.clk.waits)
fs.clear()
c = client(fs)
fs.push("GET", "info", Reply(503, "<html>busy</html>", ctype="text/html", contract=None, headers={"Retry-After": "600"}))
r = run(c.info())
check("a Retry-After over 60 s is not waited for: one try", len(fs.requests) == 1 and c.clk.waits == []
      and isinstance(r, sc.NotAnswering) and r.retry_after == 600, (c.clk.waits, repr(r)))

# token calls: an edge 403 never drops the token; a site 403 is a refusal; 401 token_revoked drops it
fs.clear()
c = client(fs)
pair(c)
fs.push("GET", "shares/sh_abcdefgh12", edge(403))
r = run(c.share_status("sh_abcdefgh12"))
check("edge 403 on a token call: not answering", isinstance(r, sc.NotAnswering) and r.status == 403, repr(r))
check("  polls are not retried by the client (one request)", len(fs.requests) == 1)
check("  token kept", c.pairing() is not None)
fs.push("GET", "shares/sh_abcdefgh12", error(401, "token_revoked", "Revoked.", contract=None))
r = run(c.share_status("sh_abcdefgh12"))
check("401 token_revoked WITHOUT the header: not answering, token kept",
      isinstance(r, sc.NotAnswering) and c.pairing() is not None, repr(r))
fs.push("GET", "shares/sh_abcdefgh12", error(403, "scope_missing", "Pair again to share."))
r = run(c.share_status("sh_abcdefgh12"))
check("JSON 403 scope_missing with the header: a site refusal", isinstance(r, sc.SiteError) and r.code == "scope_missing"
      and r.message == "Pair again to share." and not r.token_dropped, repr(r))
check("  token kept", c.pairing() is not None)
fs.push("GET", "shares/sh_abcdefgh12", error(403, "member_suspended", "Suspended."))
r = run(c.share_status("sh_abcdefgh12"))
check("403 member_suspended keeps the token", isinstance(r, sc.SiteError) and c.pairing() is not None)
fs.push("GET", "shares/sh_abcdefgh12", Reply(401, fakesite.example("token-revoked.error")))
r = run(c.share_status("sh_abcdefgh12"))
check("401 token_revoked with the header drops the token", isinstance(r, sc.SiteError) and r.token_dropped
      and c.pairing() is None and c.store.load() is None, repr(r))
check("  and says so in the contract's words", r.message == sc.NO_LONGER_PAIRED)

# other site errors
fs.clear()
c = client(fs)
fs.push("GET", "levels/x/versions/1", Reply(426, fakesite.example("editor-too-old.error")))
r = run(c.level_version("x", 1))
check("426: TooOld with the download page", isinstance(r, sc.TooOld) and r.download_page_url.startswith("https://")
      and r.latest_version and c.too_old, repr(r))
fs.push("GET", "levels/x/versions/1", Reply(429, fakesite.example("rate-limited.error"), headers={"Retry-After": "3600"}))
r = run(c.level_version("x", 1))
check("429: shown with its time (the body's retry_after), no automatic retry", isinstance(r, sc.SiteError)
      and r.retry_after == 25200
      and len(fs.requests) == 2, repr(r))
fs.push("GET", "levels/x/versions/1", Reply(503, fakesite.example("site-busy.error")))
r = run(c.level_version("x", 1))
check("503 site_busy with JSON: its message, no retry", isinstance(r, sc.SiteError) and r.code == "site_busy"
      and len(fs.requests) == 3, repr(r))
fs.push("GET", "levels/x/versions/1", error(404, "brand_new_code", "Something new‮<b>x</b>\x07."))
r = run(c.level_version("x", 1))
check("unknown code: its message, control and direction characters removed",
      isinstance(r, sc.SiteError) and r.message == "Something new<b>x</b>.", repr(r.message))
fs.push("GET", "levels/x/versions/1", Reply(404, b"{not json", contract="1.3"), Reply(404, b"{not json"),
        Reply(404, b"{not json"))
r = run(c.level_version("x", 1))
check("bad JSON with the header: not answering", isinstance(r, sc.NotAnswering), repr(r))
fs.push("GET", "levels/x/versions/1", Reply(200, b'{"a": NaN}'), Reply(200, b'{"a": NaN}'), Reply(200, b'{"a": NaN}'))
check("NaN in JSON: not answering", isinstance(run(c.level_version("x", 1)), sc.NotAnswering))
fs.push("GET", "levels/x/versions/1", Reply(200, b"[1, 2]"), Reply(200, b"[1, 2]"), Reply(200, b"[1, 2]"))
check("a JSON array where an object is due: not answering", isinstance(run(c.level_version("x", 1)), sc.NotAnswering))

# ================================================================ timeouts and caps
fs.clear()
c = client(fs, read_timeout=0.5)
fs.push("GET", "info", Reply(200, fakesite.example("info.response"), delay=1.5))
r = run(c.info())
check("no answer within the read timeout: not answering (timeout), not retried",
      isinstance(r, sc.NotAnswering) and r.reason == "timeout" and len(fs.requests) == 1, repr(r))
c = client(fs, read_timeout=1, deadline=1.0)
body = json.dumps(fakesite.example("info.response")).encode()
fs.push("GET", "info", Reply(200, body, drip=(40, 0.1)))
r = run(c.info())
check("a body that trickles past the reply deadline: timeout", isinstance(r, sc.NotAnswering) and r.reason == "timeout",
      repr(r))
c = client(fs, read_timeout=1, deadline=1.0)
fs.push("GET", "info", Reply(200, body, headers={"X-Pad": "p" * 200}, head_drip=(1, 0.05)))
t0 = time.monotonic()
r = run(c.info())
took = time.monotonic() - t0
check("headers that trickle past the reply deadline: timeout near the deadline, not after all of them",
      isinstance(r, sc.NotAnswering) and r.reason == "timeout" and took < 2.5, (repr(r), round(took, 2)))
c = client(fs)
big =b'{"x": "' + b"a" * (sc.CAP_JSON + 10) + b'"}'
fs.push("GET", "info", Reply(200, big))
r = run(c.info())
check("a JSON reply over 1 MiB: too_large", isinstance(r, sc.NotAnswering) and r.reason == "too_large", repr(r))
fs.push("GET", "info", Reply(200, big, length=False))
r = run(c.info())
check("  also without Content-Length (read is stopped at the cap)",
      isinstance(r, sc.NotAnswering) and r.reason == "too_large", repr(r))
fs.stop()
# the editor's own connect timeout here, not the 2 s of client(): Windows retries a refused connection for about 2 s
# (per address) before it reports the refusal, so a 2 s connect timeout would end first and read as "timeout"
c = client(fs, connect_timeout=sc.CONNECT_TIMEOUT)
t0 = time.monotonic()
r = run(c.info())
took = time.monotonic() - t0
check("site down: not answering (network), well before the connect timeout",
      isinstance(r, sc.NotAnswering) and r.reason == "network" and took < sc.CONNECT_TIMEOUT - 2, (repr(r), round(took, 2)))
check("  told as the site not answering", isinstance(r, sc.NotAnswering) and r.message == sc.NOT_ANSWERING, repr(r))

# ================================================================ redirects (principle 4)
a, b = site(), site()
c = client(a)
pair(c)
a.push("GET", "info", redirect(a.origin + "/scrapworld-api/v1/info?platform=linux"))
r = run(c.info(platform="linux"))
check("308 to the configured origin: followed once", r.ok and len(a.requests) == 2, repr(r))
check("  the repeat has the same headers", hdr_names(a.requests[0]) == hdr_names(a.requests[1]))
a.clear()
a.push("POST", "shares", redirect("/scrapworld-api/v1/shares"))
meta = fakesite.example("share.request.meta")
FILE = b"PK\x03\x04" + os.urandom(3000)
meta["file_sha256"] = hashlib.sha256(FILE).hexdigest()
key = str(uuid.uuid4())
r = run(c.share_upload(FILE, meta, key))
check("308 on a token POST to the same origin: repeated with method, body and token", r.ok and len(a.requests) == 2
      and a.requests[1].method == "POST" and a.requests[1].body == a.requests[0].body
      and a.requests[1].headers.get("authorization") == "Bearer " + SECRET, repr(r))
a.clear()
a.push("GET", "shares/sh_abcdefgh12", redirect(b.origin + "/scrapworld-api/v1/shares/sh_abcdefgh12"))
r = run(c.share_status("sh_abcdefgh12"))
check("308 of a token call to another origin: not followed", isinstance(r, sc.Refused) and r.code == "wrong_address"
      and len(b.requests) == 0, repr(r))
check("  the player is told the canonical address", sc.CANONICAL in r.message)
a.push("GET", "info", redirect(b.origin + "/scrapworld-api/v1/info"))
r = run(c.info(force=True))
check("308 of a call without token to an origin that is neither configured nor canonical: not followed",
      isinstance(r, sc.Refused) and len(b.requests) == 0, repr(r))
a.clear()
a.push("GET", "info", redirect("/scrapworld-api/v1/info"), redirect("/scrapworld-api/v1/info"))
r = run(c.info(force=True))
check("a second redirect is refused", isinstance(r, sc.NotAnswering) and r.reason == "redirect"
      and len(a.requests) == 2, repr(r))
a.clear()
for st_ in (301, 302, 303, 307):
    a.push("GET", "info", redirect("/scrapworld-api/v1/info", status=st_))
    r = run(c.info(force=True))
    if not (isinstance(r, sc.NotAnswering) and r.reason == "redirect"):
        check(f"{st_} is not followed", False, repr(r))
        break
else:
    check("301, 302, 303 and 307 are never followed nor retried", len(a.requests) == 4, len(a.requests))
a.clear()
a.push("GET", "info", redirect(a.origin + "/somewhere/else"))
r = run(c.info(force=True))
check("308 out of the API prefix: not followed", isinstance(r, sc.NotAnswering) and len(a.requests) == 1, repr(r))

# 308 to the canonical address: the connection to scrapscrap-explorer.com:443 is aimed at fake b over loopback http
aimed = []


def aim(scheme, host, port, timeout):
    if (scheme, host, port) == ("https", "scrapscrap-explorer.com", 443):
        aimed.append(host)
        return sc.http.client.HTTPConnection("127.0.0.1", b.port, timeout=timeout)
    return sc._connect(scheme, host, port, timeout)


a.clear()
b.clear()
c2 = client(a, connect=aim)
pair(c2)
a.push("GET", "info", redirect("https://scrapscrap-explorer.com/scrapworld-api/v1/info?platform=linux"))
r = run(c2.info(platform="linux"))
check("308 of a call without token to the canonical address: followed", r.ok and aimed == ["scrapscrap-explorer.com"]
      and len(b.requests) == 1 and "authorization" not in b.requests[0].headers, repr(r))
a.push("GET", "shares/sh_abcdefgh12", redirect("https://scrapscrap-explorer.com/scrapworld-api/v1/shares/sh_abcdefgh12"))
r = run(c2.share_status("sh_abcdefgh12"))
check("308 of a token call to the canonical address when paired with another origin: not repeated",
      isinstance(r, sc.Refused) and r.code == "wrong_address" and len(b.requests) == 1, repr(r))

# ================================================================ the token goes only to its own site
d = site()
c = client(d)
c.store.save(sitetoken.Pairing(site_url="https://scrapscrap-explorer.com", token=sitetoken.Token(SECRET),
                               token_id="tk_abcdefgh", member_id="m_4k2p9x7q", display_name="X", scopes=("share",)))
r = run(c.share_status("sh_abcdefgh12"))
check("a pairing made for another site is not used: not_paired, nothing sent",
      isinstance(r, sc.Refused) and r.code == "not_paired" and len(d.requests) == 0, repr(r))
r = run(c.unpair())
check("unpair of a pairing for another site: deleted locally, nothing sent", r.ok and r.deleted_locally
      and not r.revoked_on_site and len(d.requests) == 0 and c.store.load() is None, repr(r))

# ================================================================ downloads (2.3)
e = site()
c = client(e)
FILEB = b"PK" + bytes(i % 251 for i in range(5000))   # fixed bytes: a random tail could end in the "wrong" byte
meta = dict(fakesite.example("level-version.response"), file_url="/scrapworld-api/v1/levels/seven-cranes/versions/2/file",
            file_sha256=hashlib.sha256(FILEB).hexdigest(), size_bytes=len(FILEB))
e.put_file(meta["file_url"], FILEB)
r = run(c.download(meta))
check("download: the bytes, hash checked", r.ok and r.data == FILEB, repr(r))
check("  no token on a download, even when paired", "authorization" not in e.requests[-1].headers)
e.push("GET", meta["file_url"], Reply(200, FILEB[:-1] + bytes([FILEB[-1] ^ 1]), ctype="application/zip"))
r = run(c.download(meta))
check("wrong hash: not answering (hash_mismatch)", isinstance(r, sc.NotAnswering) and r.reason == "hash_mismatch", repr(r))
e.push("GET", meta["file_url"], edge(200), edge(200), edge(200))
r = run(c.download(meta))
check("HTML 200 in place of the file: not answering", isinstance(r, sc.NotAnswering), repr(r))
e.push("GET", meta["file_url"], Reply(200, FILEB, ctype="application/json"), Reply(200, FILEB, ctype="application/json"),
       Reply(200, FILEB, ctype="application/json"))
check("wrong content type for the file: not answering", isinstance(run(c.download(meta)), sc.NotAnswering))
e.push("GET", meta["file_url"], Reply(200, FILEB + b"more", ctype="application/zip", length=False))
r = run(c.download(meta))
check("a body longer than size_bytes: too_large", isinstance(r, sc.NotAnswering) and r.reason == "too_large", repr(r))
e.push("GET", meta["file_url"], Reply(200, FILEB[:100], ctype="application/zip"))
r = run(c.download(meta))
check("a body shorter than size_bytes: hash_mismatch", isinstance(r, sc.NotAnswering) and r.reason == "hash_mismatch")
n = len(e.requests)
for bad_url in ("https://evil.example/scrapworld-api/v1/x/file", "//evil.example/scrapworld-api/v1/x",
                "/scrapworld-api/v1/../../etc/passwd", "/elsewhere/file", None):
    r = run(c.download(dict(meta, file_url=bad_url)))
    if not (isinstance(r, sc.Refused) and r.code == "bad_file_url"):
        check(f"file_url {bad_url!r} refused", False, repr(r))
        break
else:
    check("a file_url that is not a path under the prefix on this origin: refused", len(e.requests) == n)
r = run(c.download(dict(meta, size_bytes=33 * 1024 * 1024)))
check("size_bytes over the editor's MAX_FILE: refused without downloading",
      isinstance(r, sc.Refused) and r.code == "too_large" and len(e.requests) == n, repr(r))
r = run(c.download(meta, max_bytes=100))
check("size over a caller's cap: refused", isinstance(r, sc.Refused) and len(e.requests) == n)
saved_wf = sys.modules.get("worldfile")
sys.modules["worldfile"] = None                      # "import worldfile" now raises ImportError
try:
    r = run(c.download(meta))
    check("the size limit cannot be read: refused, nothing raised, nothing sent",
          isinstance(r, sc.Refused) and len(e.requests) == n, repr(r))
except Exception as ex:                              # noqa: BLE001
    check("the size limit cannot be read: refused, nothing raised, nothing sent", False, repr(ex))
finally:
    if saved_wf is None:
        del sys.modules["worldfile"]
    else:
        sys.modules["worldfile"] = saved_wf

# ================================================================ pairing (4.1) and unpairing (4.3)
p = site()
c = client(p)
r = run(c.pair_start())
check("device/start: Ok with a code", r.ok and r.data["user_code"] and json.loads(p.requests[-1].body) == {}, repr(r))
dc = r.data["device_code"]
p.push("POST", "device/token", Reply(400, fakesite.example("device-token.pending.error")))
r = run(c.pair_poll(dc))
check("pending: a SiteError with its code", isinstance(r, sc.SiteError) and r.code == "authorization_pending", repr(r))
p.push("POST", "device/token", edge(403))
r = run(c.pair_poll(dc))
check("an edge reply while polling: not answering, one request", isinstance(r, sc.NotAnswering)
      and sum(1 for q in p.requests if q.path.endswith("device/token")) == 2, repr(r))
tok = fakesite.example("device-token.response")
p.push("POST", "device/token", Reply(200, dict(tok, access_token=SECRET)))
r = run(c.pair_poll(dc))
check("allowed: stored, and the result holds no token", r.ok and "swt1_" not in json.dumps(r.data)
      and r.data["display_name"] == tok["member"]["display_name"], repr(r))
got = c.store.load()
check("  stored for this site with the token", got is not None and got.site_url == c.origin
      and got.token.reveal() == SECRET and got.scopes == tuple(tok["scopes"]))
p.push("POST", "device/token", Reply(200, dict(tok, access_token="swt1_tooShort")))
check("a malformed token in the reply is not stored", isinstance(run(c.pair_poll(dc)), sc.NotAnswering)
      and c.store.load().token.reveal() == SECRET)
r = run(c.unpair())
check("unpair: DELETE token with the token, then deleted", r.ok and r.revoked_on_site and r.deleted_locally
      and c.store.load() is None and p.requests[-1].method == "DELETE"
      and p.requests[-1].headers.get("authorization") == "Bearer " + SECRET, repr(r))
pair(c)
p.push("DELETE", "token", Reply(401, fakesite.example("token-revoked.error")))
r = run(c.unpair())
check("unpair: 401 token_revoked counts as done", r.ok and r.revoked_on_site and c.store.load() is None, repr(r))
pair(c)
p.push("DELETE", "token", edge(403), edge(403), edge(403))
r = run(c.unpair())
check("unpair through edge replies: deleted locally, the site not told", r.ok and r.deleted_locally
      and not r.revoked_on_site and "may stay listed" in r.message and c.store.load() is None, repr(r))


def cannot_save(_pairing):
    raise sitetoken.StoreError("The pairing could not be stored.")


c.store.save = cannot_save
p.push("POST", "device/token", Reply(200, dict(tok, access_token=SECRET)))
p.push("DELETE", "token", Reply(204, b""))
r = run(c.pair_poll(dc))
dels = [q for q in p.requests if q.method == "DELETE"]
check("a token the editor cannot store is revoked on the site at once", isinstance(r, sc.Refused)
      and r.code == "store_failed" and "told to forget" in r.message and dels[-1].path.endswith("/token")
      and dels[-1].headers.get("authorization") == "Bearer " + SECRET, repr(r))
n_before = len(p.requests)
p.push("POST", "device/token", Reply(200, dict(tok, access_token=SECRET)))
p.push("DELETE", "token", edge(503), edge(503), edge(503))
r = run(c.pair_poll(dc))
check("  if the site cannot be told, the message says the pairing may still be listed there",
      isinstance(r, sc.Refused) and r.code == "store_failed" and "may still be listed" in r.message
      and sum(1 for q in p.requests[n_before:] if q.method == "DELETE") == 1, repr(r))
del c.store.save
check("  nothing stored", c.store.load() is None)
p.stop()
pair(c)
r = run(c.unpair())
check("unpair with the site down (offline): deleted locally, and said", r.ok and r.deleted_locally
      and not r.revoked_on_site and c.store.load() is None and "Paired editors" in r.message, repr(r))
r = run(c.unpair())
check("unpair when not paired", r.ok and not r.was_paired and r.message == sc.NOT_PAIRED, repr(r))

# ================================================================ share upload (2.8)
s = site()
c = client(s)
pair(c)
meta = fakesite.example("share.request.meta")
meta["file_sha256"] = hashlib.sha256(FILE).hexdigest()
key = str(uuid.uuid4())
s.push("POST", "shares", edge(200), edge(403))
r = run(c.share_upload(FILE, meta, key))
check("share: Ok after two edge replies", r.ok and r.status == 202 and r.data["state"] == "checking", repr(r))
ups = [q for q in s.requests if q.method == "POST"]
check("  three tries, same key and same bytes each time", len(ups) == 3 and len({q.body for q in ups}) == 1
      and {q.headers["idempotency-key"] for q in ups} == {key}, len(ups))
parts = fakesite.parse_multipart(ups[0].body, ups[0].headers["content-type"])
check("  exactly the parts meta and file", [(x["name"], x["ctype"]) for x in parts]
      == [("meta", "application/json"), ("file", "application/zip")] and parts[1]["data"] == FILE, parts)
check("  meta is exactly what was given", json.loads(parts[0]["data"]) == meta)
check("  the file part names no level and no path", parts[1]["filename"] == "world.scrapworld")
check("  meta validates against ShareRequest", fakesite.validate(json.loads(parts[0]["data"]),
                                                                  {"$ref": "#/components/schemas/ShareRequest"}) == [])
n = len(s.requests)
refusals = [c.share_upload(FILE, meta, "not-a-uuid"), c.share_upload(FILE, dict(meta, extra=1), key),
            c.share_upload(FILE, {k: v for k, v in meta.items() if k != "licence"}, key),
            c.share_upload(FILE + b"x", meta, key), c.share_upload(b"", meta, key),
            c.share_upload(FILE, meta, key, max_upload_bytes=100)]
check("share refusals before sending: bad key, extra or missing field, changed file, empty, too large",
      all(isinstance(x, sc.Refused) for x in refusals) and len(s.requests) == n, refusals)
loop = []
loop.append(loop)
try:
    odd = [c.share_upload(FILE, dict(meta, categories=object()), key), c.share_upload(FILE, dict(meta, remix_of=loop), key)]
    check("a meta value JSON cannot hold: refused, nothing raised, nothing sent",
          all(isinstance(x, sc.Refused) and x.code == "bad_request" for x in odd) and len(s.requests) == n, odd)
except Exception as ex:                              # noqa: BLE001
    check("a meta value JSON cannot hold: refused, nothing raised, nothing sent", False, repr(ex))
small = fakesite.example("info.response")
small["limits"]["max_upload_bytes"] = 100
s.push("GET", "info", Reply(200, small))
check("  (info read, with a site cap of 100 bytes)", c.info(force=True).ok)
n = len(s.requests)
r = run(c.share_upload(FILE, meta, key))
check("with no max_upload_bytes given, the cap from the last info applies: refused, nothing sent",
      isinstance(r, sc.Refused) and r.code == "too_large" and len(s.requests) == n, repr(r))
r = run(c.share_upload(FILE, meta, key, max_upload_bytes=len(FILE)))
check("  a cap the caller gives still wins", r.ok and len(s.requests) == n + 1, repr(r))
r = run(c.share_status("sh_abcdefgh12"))
check("share status: the Share", r.ok and r.data["state"] == "ready", repr(r))

# ================================================================ the token never shows
for h in logging.getLogger().handlers:
    h.flush()
texts = [LOG.getvalue()] + [repr(x) for x in RESULTS] + [str(x) for x in RESULTS] + [x.message for x in RESULTS]
check("the token is in no log line, result, repr or message", not any("swt1_" in t for t in texts),
      [t[:200] for t in texts if "swt1_" in t][:3])
check("the client logged its calls (so the search above means something)", "site call" in LOG.getvalue())

# ================================================================ the pinned contract
for f in SITES:
    ALL_REQUESTS.extend(f.history)
errs = []
for q in ALL_REQUESTS:
    if q.path.startswith("/somewhere"):
        continue                                     # the deliberately wrong redirect target is never requested
    errs += fakesite.check_request(q)
check(f"every request ({len(ALL_REQUESTS)}) matches the pinned contract", not errs and len(ALL_REQUESTS) > 50, errs[:5])
answers = [("GET", "/scrapworld-api/v1/info"), ("GET", "/scrapworld-api/v1/levels/seven-cranes/versions/2"),
           ("GET", "/scrapworld-api/v1/versions/by-hash/" + "a" * 64), ("POST", "/scrapworld-api/v1/device/start"),
           ("POST", "/scrapworld-api/v1/device/token"), ("DELETE", "/scrapworld-api/v1/token"),
           ("POST", "/scrapworld-api/v1/shares"), ("GET", "/scrapworld-api/v1/shares/sh_abcdefgh12")]
f = FakeSite()
errs = []
for m, pth in answers:
    rep = f.default_reply(m, pth)
    errs += fakesite.check_reply(m, pth, rep.status, rep.body)
f.stop()
check("every default answer of the fake matches its response schema", not errs, errs[:5])
errs = []
for m, pth, st_, name in [("GET", "/scrapworld-api/v1/info", 200, "info.too-old.response"),
                          ("POST", "/scrapworld-api/v1/device/token", 400, "device-token.pending.error"),
                          ("GET", "/scrapworld-api/v1/shares/sh_abcdefgh12", 200, "share.refused.response"),
                          ("GET", "/scrapworld-api/v1/shares/sh_abcdefgh12", 401, "token-revoked.error"),
                          ("POST", "/scrapworld-api/v1/shares", 503, "site-busy.error"),
                          ("POST", "/scrapworld-api/v1/plays", 426, "editor-too-old.error"),
                          ("POST", "/scrapworld-api/v1/plays", 429, "rate-limited.error")]:
    errs += fakesite.check_reply(m, pth, st_, json.dumps(fakesite.example(name)).encode())
check("the scripted error answers used above match the contract", not errs, errs[:5])
broken = fakesite.validate({"content_hash": "x", "extra": 1}, {"$ref": "#/components/schemas/ShareRequest"})
check("the schema checker does find errors", len(broken) >= 3, broken)
try:
    import yaml
    same = yaml.safe_load((fakesite.CONTRACT_DIR / "openapi.yaml").read_text(encoding="utf-8")) == fakesite.openapi()
    check("openapi.json is the pinned openapi.yaml", same)
except ImportError:
    print("  skip  openapi.json against openapi.yaml (PyYAML not installed)")

# ================================================================ the guard
check("nothing tried to reach an address off this computer", fakesite.BLOCKED == [], fakesite.BLOCKED)
r = sc.Client(site_url="https://scrapscrap-explorer.com", store=store_for("guard"), pacer=sc.Pacer(gap=0)).info()
check("the guard works: a call to the live address is stopped here", isinstance(r, sc.NotAnswering)
      and fakesite.BLOCKED and fakesite.BLOCKED[0][1] == "scrapscrap-explorer.com", fakesite.BLOCKED)
check("the real per-user folder was never used", not (ROOT / "never-used").exists())

for f in SITES:
    try:
        f.stop()
    except Exception:                                    # noqa: BLE001
        pass
print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
