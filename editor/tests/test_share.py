# SPDX-License-Identifier: GPL-3.0-or-later
"""The Share window's routes (server.py /api/site/share/prepare, confirm, check and discard; siteshare.py) against a
fake site on 127.0.0.1 (fakesite.py), through Flask's test client: the local refusals before any upload (not paired,
too old, a site that takes no shares, a format the site does not take, a file over the site's limit); prepare sends
nothing to the site but GET info; the pending record is written before the upload and never holds the token; the
multipart body has exactly meta and file, and meta is a valid ShareRequest; a resend after a lost reply uses the same
key and the same bytes; reopening Share resumes; checking, ready, refused and failed; the site's errors (409
already_shared_by_other, 422 unsupported_world_format, 429 with its time, 503 site_busy, 410, an HTML 503) each come
back as a message in the editor's own reply with the prepared share kept for another Confirm; a resend keeps the
record unless the site proves nothing was made, and one send per level at a time; a look never uploads, even when the
record cannot be saved; a record knows its level and what was shown, and one that cannot be read is only discarded; New version of <title> only for the paired member's
own level; share, change, share again sends update_of the first share's slug (source.json written on ready), also for a
draft, a remix and an update, and nothing written for a refused, failed, discarded or replaced one; site text comes
back as plain text; a foreign page cannot share.

Most parts use the shipped example four-piles.scrapworld as the exported file and need no game files. The last part
exports a real level, which needs the editor's base data (made from the game files); without it that part is skipped
and said so. Temporary levels and pairing folders; a guard fails the run if anything tries to reach an address that is
not this computer.

Run: python -I editor/tests/test_share.py
"""
import contextlib
import hashlib
import io
import json
import logging
import os
import sys
import threading
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
import fakesite  # noqa: E402
from fakesite import FakeSite, Reply, edge, error  # noqa: E402

fakesite.guard_network()
EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-share-test-")
LEVELS = ROOT / "levels"
LEVELS.mkdir()
PAIRING = ROOT / "pairing"
FS = FakeSite()
REAL = needs.config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": absol(real.get("game_data_dir") or ROOT / "no-game"),      # read only
    "pristine_dir": absol(real.get("pristine_dir", "../backup")),              # read only
    "levels_dir": str(LEVELS),
    "base_cache_dir": absol(real.get("base_cache_dir", "data/base-{build}")),  # read only
    "tools_dir": absol(real.get("tools_dir", "../tools")),
    "install_log": str(ROOT / "install_log.json"),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),        # read only
    "site_url": FS.origin}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(PAIRING)
sys.path.insert(0, str(EDITOR))
import server  # noqa: E402
import firstrun  # noqa: E402
import sitelink  # noqa: E402
import siteshare  # noqa: E402
import siteclient as sc  # noqa: E402
import sitetoken  # noqa: E402

PORT = 8858
server.PORT = PORT
OWN = f"http://127.0.0.1:{PORT}"
O = FS.origin
failures, passed, skipped = [], 0, []
WORLD = (REPO / "levels" / "examples" / "four-piles.scrapworld").read_bytes()
SECRET = "swt1_" + "Sh4reT0ken" * 4 + "xyz"
ME = "m_me000001"
REPLIES = []

LOGS = io.StringIO()
_h = logging.StreamHandler(LOGS)
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.DEBUG)


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


web = server.app.test_client()


def post(path, body, origin=OWN):
    h = {"Content-Type": "application/json"}
    if origin:
        h["Origin"] = origin
    with contextlib.redirect_stderr(io.StringIO()):
        r = web.post(path, base_url=OWN, data=json.dumps(body), headers=h)
    REPLIES.append(r.get_data(as_text=True))
    return r.status_code, r.get_json(silent=True)


def restart():
    """A fresh client (as after a restart: no info read yet), without spacing or backoff sleeps."""
    sitelink.forget()
    sitelink._mem["client"] = sc.Client(site_url=O, store=sitetoken.TokenStore(PAIRING), pacer=sc.Pacer(gap=0),
                                        sleep=lambda s: None)
    siteshare.DRAFTS.clear()
    FS.clear()


def pair(member=ME, scopes=("share", "play")):
    sitetoken.TokenStore(PAIRING).save(sitetoken.Pairing(
        site_url=O, token=sitetoken.Token(SECRET), token_id="tk_share001", member_id=member, display_name="Me <b>",
        scopes=tuple(scopes), paired_at="2026-12-15T10:00:00Z"))


def unpair():
    sitetoken.TokenStore(PAIRING).delete()


def calls(method=None, part=""):
    return [r for r in FS.requests if r.path.startswith(fakesite.PREFIX) and (method is None or r.method == method)
            and part in r.path]


def shares_posts():
    return calls("POST", "shares")


def record(level="mine"):
    f = siteshare.record_file(level)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def info(**over):
    d = fakesite.example("info.response")
    lim = dict(d["limits"])
    lim.update(over.pop("limits", {}))
    d.update(over, limits=lim)
    return Reply(200, d)


def share(state, **over):
    name = {"checking": "share.checking.response", "ready": "share.ready.response",
            "refused": "share.refused.response"}.get(state, "share.checking.response")
    d = fakesite.example(name)
    d.update(state=state, **over)
    return Reply(200, d)


EXPORTS = []


def fake_host():
    """The saved level "mine" exports as the shipped four-piles example (no base data needed)."""
    def export(name):
        EXPORTS.append(name)
        if not (LEVELS / name / "level.json").exists():
            raise siteshare.Refusal(f"There is no saved level called {name}.", 404)
        return WORLD
    return siteshare.Host(export=export, level_dir=server.level_dir,
                          fingerprint=lambda n: server.source_fingerprint(server.level_dir(n)))


real_host = server.share_host
server.share_host = fake_host
MINE_JSON = '{"created": "2026-12-01T10:00:00Z"}'
(LEVELS / "mine").mkdir()
(LEVELS / "mine" / "level.json").write_text(MINE_JSON, encoding="utf-8")


def slow():
    """Send it again from another tab, in a thread; the answer in got["r"] (got is set by the part that uses it)."""
    with contextlib.redirect_stderr(io.StringIO()):
        got["r"] = server.app.test_client().post("/api/site/share/check", base_url=OWN, headers={
            "Origin": OWN, "Content-Type": "application/json"}, data=json.dumps({"level": "mine", "resend": True}))


def prepare(level="mine"):
    return post("/api/site/share/prepare", {"level": level})


def confirm(did, categories=(), update=False):
    return post("/api/site/share/confirm", {"id": did, "categories": list(categories), "update": update})


try:
    print("refused here, before any upload")
    restart()
    unpair()
    code, r = prepare()
    check("not paired: refused with a message", code == 409 and r["error"] == siteshare.NOT_PAIRED, (code, r))
    check("  the site was not contacted", calls() == [], calls())

    pair(scopes=("play",))
    code, r = prepare()
    check("a pairing without the share scope: refused", code == 409 and r["error"] == siteshare.NO_SCOPE, (code, r))
    pair()

    sitelink.client().too_old = True
    code, r = prepare()
    check("too old (known already): refused without a call", code == 409 and r["error"] == siteshare.TOO_OLD
          and calls() == [], (code, r, calls()))
    restart()
    FS.push("GET", "info", Reply(200, fakesite.example("info.too-old.response")))
    code, r = prepare()
    check("too old (GET info says so): refused, nothing exported", code == 409 and r["error"] == siteshare.TOO_OLD
          and EXPORTS == [], (code, r))

    restart()
    FS.push("GET", "info", info(features=["open_link", "pairing"]))
    code, r = prepare()
    check("a site that takes no shares: refused", code == 409 and r["error"] == siteshare.NOT_OFFERED, (code, r))

    restart()
    FS.push("GET", "info", info(world_formats=[1]))
    code, r = prepare()
    check("a world format the site does not take: refused", code == 409 and "format 2" in r["error"], (code, r))

    restart()
    FS.push("GET", "info", info(limits={"max_upload_bytes": 1000}))
    code, r = prepare()
    check("a file over the site's upload limit: refused, with both sizes", code == 413 and "at most 1 KB" in r["error"],
          (code, r))
    check("  none of these uploaded anything", shares_posts() == [] and record() is None, shares_posts())

    code, r = prepare("nosuch")
    check("a level that is not saved: refused", code == 404, (code, r))

    print("what will be sent")
    restart()
    EXPORTS.clear()
    code, r = prepare()
    d = r.get("draft") or {}
    check("prepare: the draft", code == 200 and r["ok"] is True and isinstance(d.get("id"), str), (code, r))
    check("  name, preview, stated counts, notes, size, format", d.get("name") == "four-piles"
          and d["preview"].startswith("data:image/png;base64,") and d["counts"].get("pieces", 0) > 0
          and d["size_bytes"] == len(WORLD) and d["format"] == 2 and isinstance(d["notes"], str), d)
    check("  the site's categories and their limit", [c["slug"] for c in d["categories"]]
          == ["clear-by-hand", "crane-chains", "starting-points", "big-builds"] and d["max_categories"] == 2, d)
    check("  the licence line, the paired name", d["licence"]["id"] == "CC-BY-4.0" and "CC BY 4.0" in d["licence"]["statement"]
          and d["display_name"] == "Me <b>", d)
    check("  no source.json: New level only, no remix line", d["update"] is None and d["remix_line"] == "", d)
    check("  the content hash is the file's", d["content_hash"] == server.worldfile.content_hash(WORLD), d)
    check("nothing is sent without Confirm: only GET info reached the site",
          [(c.method, c.path) for c in calls()] == [("GET", fakesite.PREFIX + "info")], calls())
    check("  and no pending record yet", record() is None)
    did = d["id"]

    code, r = confirm(did, ["no-such-category"])
    check("Confirm with a category the site does not have: refused", code == 400, (code, r))
    code, r = confirm(did, ["clear-by-hand", "crane-chains", "big-builds"])
    check("Confirm with too many categories: refused", code == 400 and "at most 2" in r["error"], (code, r))
    code, r = confirm(did, [], update=True)
    check("Confirm as a new version when none was offered: refused", code == 400, (code, r))
    code, r = post("/api/site/share/confirm", {"id": did, "categories": [], "update": False},
                   origin="https://evil.example")
    check("Confirm from another web page: refused by the guard", code == 403, (code, r))
    check("  none of these uploaded anything", shares_posts() == [] and record() is None, shares_posts())

    print("Confirm: the record first, then the upload")
    seen = {}
    client = sitelink.client()
    real_upload = client.share_upload

    def spy(data, meta, key, *a, **k):
        seen["record"] = record()
        return real_upload(data, meta, key, *a, **k)
    client.share_upload = spy
    FS.push("POST", "shares", edge(503), edge(503), edge(503))
    code, r = confirm(did, ["crane-chains"])
    client.share_upload = real_upload
    rec0 = seen.get("record") or {}
    check("the pending record existed before the upload, with share_id null", rec0.get("share_id", 1) is None
          and rec0.get("level") == "mine", rec0)
    check("  it holds the key, the exact bytes and the ShareRequest", rec0.get("file")
          and __import__("base64").b64decode(rec0["file"]) == WORLD and rec0["request"]["categories"] == ["crane-chains"]
          and rec0["file_sha256"] == hashlib.sha256(WORLD).hexdigest(), sorted(rec0))
    check("the site did not answer (an HTML 503): said in the window, the record kept",
          code == 200 and r["state"] == "not_answering" and r["message"] == sc.NOT_ANSWERING
          and r["pending"]["sent"] is False and record() is not None, (code, r))
    check("  the reply does not call its own send still under way (the window offers Send it again)",
          r["pending"]["sending"] is False and not siteshare.SENDING, r["pending"])
    posts = shares_posts()
    keys = {p.headers.get("idempotency-key") for p in posts}
    check("  the tries after the edge page used the same key", len(posts) == 3 and keys == {record()["key"]}, keys)
    errs = [e for p in posts for e in fakesite.check_request(p)]
    check("  each request is valid against the pinned contract (meta a ShareRequest)", errs == [], errs)
    parts = fakesite.parse_multipart(posts[0].body, posts[0].headers["content-type"])
    meta = json.loads(parts[0]["data"])
    check("  the body has exactly meta and file", [p["name"] for p in parts] == ["meta", "file"]
          and parts[0]["ctype"] == "application/json" and parts[1]["ctype"] == "application/zip"
          and parts[1]["data"] == WORLD, [p["name"] for p in parts])
    check("  meta exact", meta == {"content_hash": server.worldfile.content_hash(WORLD),
                                   "file_sha256": hashlib.sha256(WORLD).hexdigest(), "update_of": None,
                                   "remix_of": None, "categories": ["crane-chains"], "licence": "CC-BY-4.0",
                                   "editor_version": server.worldfile.EDITOR_RELEASE}, meta)
    check("  the token went only in the Authorization header", all(p.headers.get("authorization") == "Bearer " + SECRET
                                                                   for p in posts))
    raw = siteshare.record_file("mine").read_text(encoding="utf-8")
    check("the pending record holds no token", SECRET not in raw and "swt1_" not in raw and "tk_share001" not in raw)
    if os.name == "posix":
        check("  and only this user can read it", (siteshare.record_file("mine").stat().st_mode & 0o777) == 0o600)

    print("reopening Share resumes")
    EXPORTS.clear()
    FS.clear()
    code, r = prepare()
    check("prepare with a pending record: the record, no export, no site call", code == 200 and "pending" in r
          and r["pending"]["sent"] is False and r["pending"]["categories"] == ["crane-chains"]
          and EXPORTS == [] and calls() == [], (code, r))
    code, r = confirm(did, ["crane-chains"])
    check("a second Confirm meanwhile: refused (the prepared share is used up)", code in (409, 410)
          and len(shares_posts()) == 0, (code, r))
    key = record()["key"]
    for _ in range(3):
        code, r = post("/api/site/share/check", {"level": "mine"})
    check("a look without the resend flag (the page's timer): no upload, the share offered to send again",
          code == 200 and r["state"] == "unsent" and r["pending"]["sent"] is False and shares_posts() == []
          and calls() == [], (code, r, calls()))
    code, r = post("/api/site/share/check", {"level": "mine", "resend": True})
    p2 = shares_posts()
    check("Send it again: the same key", code == 200 and len(p2) == 1 and p2[0].headers["idempotency-key"] == key,
          (code, r))
    parts2 = fakesite.parse_multipart(p2[0].body, p2[0].headers["content-type"])
    check("  and the same bytes and request", parts2[1]["data"] == WORLD and json.loads(parts2[0]["data"]) == meta)
    check("  the site answered checking: share_id stored, poll_after given", r["state"] == "checking"
          and record()["share_id"] == "sh_5n8q2w7e" and r["poll_after"] == 3 and r["queue_position"] == 1, r)
    FS.clear()
    FS.push("GET", "shares/sh_5n8q2w7e", share("checking", poll_after=999))
    code, r = post("/api/site/share/check", {"level": "mine"})
    check("Look again while checking: one GET shares/{id}, a poll_after kept in bounds", code == 200
          and r["state"] == "checking" and r["poll_after"] == siteshare.POLL_DEFAULT
          and [c.method for c in calls()] == ["GET"], (r, calls()))
    FS.clear()
    FS.push("GET", "shares/sh_5n8q2w7e", edge(200))
    code, r = post("/api/site/share/check", {"level": "mine"})
    check("an edge page while checking: not answering, record kept", r["state"] == "not_answering"
          and record()["share_id"] == "sh_5n8q2w7e", r)
    FS.push("GET", "shares/sh_5n8q2w7e", share("ready", result=dict(fakesite.example("share.ready.response")["result"],
                                                                     page_url=f"{O}/levels/four-piles/versions/1",
                                                                     warnings=["<i>w</i>"])))
    code, r = post("/api/site/share/check", {"level": "mine"})
    check("ready: the draft link on the site, the record gone", code == 200 and r["state"] == "ready"
          and r["page_url"] == f"{O}/levels/four-piles/versions/1" and r["draft"] is True
          and r["warnings"] == ["<i>w</i>"] and record() is None, r)
    check("  and its share id no longer kept in memory", key not in siteshare.SENT_IDS, siteshare.SENT_IDS)
    code, r = post("/api/site/share/check", {"level": "mine"})
    check("  nothing left to resume", r["state"] == "none", r)

    print("the site's answers to the upload")
    for name, rep, want_code, want in (
            ("409 already_shared_by_other", error(409, "already_shared_by_other", "Another member's level has this content.",
                                                  details={"page_url": f"{O}/levels/theirs"}), 409, "Another member"),
            ("422 unsupported_world_format", error(422, "unsupported_world_format", "The site does not take format 2."),
             409, "does not take format 2"),
            ("429 rate_limited", error(429, "rate_limited", "You have shared 10 levels today.", retry_after=3600), 409,
             "Wait about 60 minutes"),
            ("503 site_busy", Reply(503, fakesite.example("site-busy.error")), 409,
             "Many levels are waiting"),
            ("410 level_removed", error(410, "level_removed", "That level was removed."), 409, "was removed")):
        restart()
        code, r = prepare()
        did = r["draft"]["id"]
        FS.push("POST", "shares", rep)
        code, r = confirm(did, ["big-builds"])
        k1 = shares_posts()[0].headers["idempotency-key"]
        check(f"{name}: the site's message in the window, as the editor's own reply (not the site's status)",
              code == want_code and r["ok"] is False and want in r["error"] and r.get("code") != "draft_gone"
              and r.get("site_code") == name.split()[1], (code, r))
        if name.startswith("409"):
            check("  with the link to the other level's page", r.get("page_url") == f"{O}/levels/theirs", r)
        if name.startswith("429"):
            check("  with the time", r.get("retry_after") == 3600, r)
        check("  the record gone, the prepared share kept for another Confirm", record() is None
              and did in siteshare.DRAFTS, sorted(siteshare.DRAFTS))
        code, r = confirm(did, ["big-builds"])
        k2 = shares_posts()[-1].headers["idempotency-key"]
        check("  Confirm again works, with a new key", code == 200 and r["state"] == "checking" and k1 != k2, (code, r))
        post("/api/site/share/discard", {"level": "mine"})

    code, r = confirm("no-such-draft")
    check("a prepared share the editor no longer has: its own reply, which the page tells apart", code == 410
          and r.get("code") == "draft_gone", (code, r))
    restart()
    code, r = prepare()
    FS.push("POST", "shares", error(409, "already_shared_by_other", "Shared by another.",
                                    details={"page_url": "https://evil.example/x"}))
    code, r = confirm(r["draft"]["id"])
    check("a page link that is not on the site: not passed on", code == 409 and "page_url" not in r, r)

    restart()
    code, r = prepare()
    did = r["draft"]["id"]
    FS.push("POST", "shares", Reply(503, "<html>busy</html>", ctype="text/html", contract=None),
            edge(503), edge(503))
    code, r = confirm(did, ["big-builds"])
    check("an HTML 503: not answering, the record kept for Try again", code == 200 and r["state"] == "not_answering"
          and record() is not None and record()["request"]["categories"] == ["big-builds"], (code, r))
    key = record()["key"]
    for name, rep in (("429", error(429, "rate_limited", "Too many uploads this hour.", retry_after=60)),
                      ("503 site_busy", Reply(503, fakesite.example("site-busy.error"))),
                      ("401", error(401, "token_invalid", "Pair again.")),
                      ("409", error(409, "already_shared_by_other", "Another member's level has this content."))):
        pair()                                           # a 401 token_invalid deletes the pairing
        FS.clear()
        FS.push("POST", "shares", rep)
        code, r = post("/api/site/share/check", {"level": "mine", "resend": True})
        check(f"Send it again answered {name}: the message, the record and its key kept", r["ok"] is False
              and len(shares_posts()) == 1 and record() is not None and record()["key"] == key, (code, r))
        code, r = prepare()
        check("  Share again offers Send it again for the same share", code == 200 and r.get("pending", {}).get("sent")
              is False, r)
    pair()
    for name, rep in (("400", error(400, "bad_request", "The meta part is not JSON.")),
                      ("422 hash_mismatch", error(422, "hash_mismatch", "The file is not the one described."))):
        FS.clear()
        FS.push("POST", "shares", rep)
        code, r = post("/api/site/share/check", {"level": "mine", "resend": True})
        check(f"Send it again answered {name} after an earlier answer was lost: no proof, the record and key kept",
              r["ok"] is False and record() is not None and record()["key"] == key
              and r.get("pending", {}).get("sent") is False, (code, r))
    post("/api/site/share/discard", {"level": "mine"})
    code, r = prepare()
    did = r["draft"]["id"]
    FS.push("POST", "shares", edge(503), edge(503), edge(503))
    confirm(did, ["big-builds"])
    FS.clear()
    FS.push("POST", "shares", Reply(202, fakesite.example("share.checking.response"), delay=1.5))
    got = {}
    t = threading.Thread(target=slow)
    t.start()
    for _ in range(100):
        if siteshare.SENDING:
            break
        __import__("time").sleep(0.02)
    code, r = prepare()
    check("a send under way: Share shows it as still being sent", r.get("pending", {}).get("sending") is True, r)
    code, r = post("/api/site/share/check", {"level": "mine", "resend": True})
    t.join()
    check("  a second Send it again meanwhile: still sending, not posted again", code == 409
          and r["error"] == siteshare.SENDING_NOW and len(shares_posts()) == 1, (code, r, len(shares_posts())))
    check("  the first send's answer is kept", got["r"].get_json()["state"] == "checking"
          and record()["share_id"] == "sh_5n8q2w7e", got["r"].get_json())
    code, r = post("/api/site/share/discard", {"level": "mine"})
    check("Discard forgets it", code == 200 and record() is None, (code, r))
    check("  and its share id kept in memory", siteshare.SENT_IDS == {}, siteshare.SENT_IDS)

    print("an edge answer on the first Confirm, then a refusal of the client's own retry")
    for name, rep in (("429", error(429, "rate_limited", "Too many uploads this hour.", retry_after=60)),
                      ("503 site_busy", Reply(503, fakesite.example("site-busy.error"))),
                      ("401", error(401, "token_invalid", "Pair again.")),
                      ("409", error(409, "already_shared_by_other", "Another member's level has this content."))):
        pair()
        restart()
        code, r = prepare()
        did = r["draft"]["id"]
        FS.push("POST", "shares", edge(504), rep)
        code, r = confirm(did, ["big-builds"])
        rec1 = record() or {}
        keys = {p.headers.get("idempotency-key") for p in shares_posts()}
        check(f"edge 504, then {name}: the message, the record and its key kept, marked as it may have arrived",
              code == 409 and r["ok"] is False and len(shares_posts()) == 2 and keys == {rec1.get("key")}
              and rec1.get("may_exist") is True and rec1.get("share_id", 1) is None, (code, r, rec1.get("may_exist")))
        check("  the window offers Send it again and Discard (the reply carries the unsent share)",
              r.get("pending", {}).get("sent") is False and r["pending"].get("sending") is False
              and r["pending"].get("level") == "mine"
              and not r["pending"].get("other_level") and did not in siteshare.DRAFTS, r)
        code, r = confirm(did, ["big-builds"])
        check("  Confirm again cannot start a new key", code in (409, 410) and len(shares_posts()) == 2, (code, r))
        code, r = prepare()
        check("  Share again resumes it", r.get("pending", {}).get("sent") is False, r)
        pair()
        FS.clear()
        code, r = post("/api/site/share/check", {"level": "mine", "resend": True})
        check("  a later Send it again succeeds with the same key", code == 200 and r["state"] == "checking"
              and [p.headers["idempotency-key"] for p in shares_posts()] == [rec1.get("key")], (code, r))
        post("/api/site/share/discard", {"level": "mine"})
    pair()

    print("Discard while a send is under way")
    restart()
    code, r = prepare()
    FS.push("POST", "shares", edge(503), edge(503), edge(503))
    confirm(r["draft"]["id"], ["big-builds"])
    FS.clear()
    FS.push("POST", "shares", Reply(202, fakesite.example("share.checking.response"), delay=1.5))
    got = {}
    t = threading.Thread(target=slow)
    t.start()
    for _ in range(100):
        if siteshare.SENDING:
            break
        __import__("time").sleep(0.02)
    code, r = post("/api/site/share/discard", {"level": "mine"})
    check("Discard while Send it again is under way: still being sent, the record kept", code == 409
          and r["error"] == siteshare.SENDING_NOW and record() is not None, (code, r))
    code, r = prepare()
    check("  Share meanwhile shows it as being sent, no new share", "draft" not in r
          and r.get("pending", {}).get("sending") is True, r)
    t.join()
    check("  the send's answer is kept in its record", got["r"].get_json()["state"] == "checking"
          and record()["share_id"] == "sh_5n8q2w7e", got["r"].get_json())
    keyA = record()["key"]
    FS.clear()
    FS.push("GET", "shares/sh_5n8q2w7e", Reply(200, fakesite.example("share.ready.response"), delay=1.5))

    def slow_look():
        with contextlib.redirect_stderr(io.StringIO()):
            got["look"] = server.app.test_client().post("/api/site/share/check", base_url=OWN, headers={
                "Origin": OWN, "Content-Type": "application/json"}, data=json.dumps({"level": "mine"}))
    t = threading.Thread(target=slow_look)
    t.start()
    for _ in range(100):
        if calls("GET", "shares/"):
            break
        __import__("time").sleep(0.02)
    post("/api/site/share/discard", {"level": "mine"})
    code, r = prepare()
    FS.push("POST", "shares", edge(503), edge(503), edge(503))
    code, r = confirm(r["draft"]["id"], ["big-builds"])
    keyB = record()["key"]
    t.join()
    check("a look that finishes after Discard and a new share: the new share's record untouched",
          got["look"].get_json()["state"] == "ready" and record() is not None and record()["key"] == keyB
          and keyB != keyA and record()["share_id"] is None, (got["look"].get_json(), record() and record()["key"]))
    check("  and no share id kept for the discarded one", siteshare.SENT_IDS == {}, siteshare.SENT_IDS)
    stale = dict(siteshare.load_record("mine"), key=keyA)       # a send of the discarded share, answered late
    siteshare._take_share(sitelink.client(), stale, fakesite.example("share.checking.response"), sent=True)
    check("  a checking answer for an old key is not written into the new record", record()["key"] == keyB
          and record()["share_id"] is None and keyA not in siteshare.SENT_IDS, record() and record()["share_id"])
    post("/api/site/share/discard", {"level": "mine"})

    print("the share's progress cannot be saved")
    restart()
    code, r = prepare()
    FS.push("POST", "shares", edge(503), edge(503), edge(503))
    confirm(r["draft"]["id"], ["big-builds"])
    real_save = siteshare.save_record

    def no_space(rec):
        raise OSError(28, "No space left on device")
    siteshare.save_record = no_space
    try:
        FS.clear()
        code, r = post("/api/site/share/check", {"level": "mine", "resend": True})
        check("Send it again: the site has it, the window says the progress could not be saved", code == 200
              and r["state"] == "checking" and "could not save" in r.get("note", "") and record()["share_id"] is None
              and len(shares_posts()) == 1, (code, r))
        for _ in range(4):
            FS.push("GET", "shares/sh_5n8q2w7e", share("checking"))
            code, r = post("/api/site/share/check", {"level": "mine"})
        check("  the page's looks after that never upload: GET shares/{id} only, share_id kept in memory",
              len(shares_posts()) == 1 and len(calls("GET", "shares/sh_5n8q2w7e")) == 4 and r["state"] == "checking"
              and r["pending"]["sent"] is True, (r, [(c.method, c.path) for c in calls()]))
    finally:
        siteshare.save_record = real_save
    post("/api/site/share/discard", {"level": "mine"})

    print("the level a pending share was made from")
    restart()
    code, r = prepare()
    shown = r["draft"]
    FS.push("POST", "shares", edge(503), edge(503), edge(503))
    confirm(shown["id"], ["big-builds"])
    code, r = prepare()
    p = r.get("pending") or {}
    check("Share again shows what would be sent: preview, name, counts, notes and format as shown before",
          all(p.get(k) == shown[k] for k in ("name", "preview", "counts", "notes", "format"))
          and not p.get("other_level"), sorted(p))
    check("  the record knows the level's created stamp and content", record()["identity"] == {
        "created": "2026-12-01T10:00:00Z", "content": server.source_fingerprint(LEVELS / "mine")}, record()["identity"])
    lj = LEVELS / "mine" / "level.json"
    for how, change, undo in (
            ("made again under the same name", lambda: lj.write_text('{"created": "2026-12-15T12:00:00Z"}', encoding="utf-8"),
             lambda: lj.write_text(MINE_JSON, encoding="utf-8")),
            ("without a created stamp now", lambda: lj.write_text("{}", encoding="utf-8"),
             lambda: lj.write_text(MINE_JSON, encoding="utf-8")),
            ("deleted", lambda: (LEVELS / "mine").rename(LEVELS / "mine-away"),
             lambda: (LEVELS / "mine-away").rename(LEVELS / "mine"))):
        change()
        try:
            FS.clear()
            code, r = prepare()
            p = r.get("pending") or {}
            check(f"the level {how}: the earlier share is not offered to send, only Discard", p.get("other_level")
                  is True and "different one" in p.get("message", ""), r)
            code, r = post("/api/site/share/check", {"level": "mine", "resend": True})
            check("  Send it again is not done for it", code == 200 and r["state"] == "unsent"
                  and r["pending"].get("other_level") is True and calls() == [], (code, r, calls()))
        finally:
            undo()
    lj.write_text('{"created": "2026-12-01T10:00:00Z", "notes": "changed since"}', encoding="utf-8")
    try:
        FS.clear()
        code, r = prepare()
        p = r.get("pending") or {}
        check("the same level (same stamp), changed since: said, the stored details shown, not another level",
              p.get("changed") is True and not p.get("other_level") and p.get("message") == siteshare.CHANGED
              and p.get("name") == shown["name"] and p.get("preview") == shown["preview"], r)
        key = record()["key"]
        code, r = post("/api/site/share/check", {"level": "mine", "resend": True})
        check("  Send it again sends it as it was then, with the same key", code == 200 and r["state"] == "checking"
              and [c.headers["idempotency-key"] for c in shares_posts()] == [key]
              and fakesite.parse_multipart(shares_posts()[0].body, shares_posts()[0].headers["content-type"])[1]["data"]
              == WORLD, (code, r))
    finally:
        lj.write_text(MINE_JSON, encoding="utf-8")
    post("/api/site/share/discard", {"level": "mine"})
    lj.write_text("{}", encoding="utf-8")
    try:
        restart()
        code, r = prepare()
        FS.push("POST", "shares", edge(503), edge(503), edge(503))
        confirm(r["draft"]["id"], ["big-builds"])
        code, r = prepare()
        check("a level without a created stamp on both sides: only Discard (no stamp is no identity)",
              r.get("pending", {}).get("other_level") is True, r)
        post("/api/site/share/discard", {"level": "mine"})
    finally:
        lj.write_text(MINE_JSON, encoding="utf-8")

    print("records kept by age only while nothing can exist on the site")
    restart()
    code, r = prepare()
    FS.push("POST", "shares", edge(503), edge(503), edge(503))
    confirm(r["draft"]["id"], ["big-builds"])
    old = __import__("time").time() - 8 * 86400
    os.utime(siteshare.record_file("mine"), (old, old))
    code, r = prepare()
    check(f"a record older than {siteshare.RECORD_KEEP_DAYS} days whose upload may have arrived: kept",
          "pending" in r and record() is not None and record()["may_exist"] is True, r)
    d = record()
    d["share_id"], d["may_exist"] = "sh_5n8q2w7e", True
    siteshare.record_file("mine").write_text(json.dumps(d), encoding="utf-8")
    os.utime(siteshare.record_file("mine"), (old, old))
    code, r = prepare()
    check("  one with a share id: kept", r.get("pending", {}).get("sent") is True and record() is not None, r)
    d["share_id"], d["may_exist"] = None, False
    siteshare.record_file("mine").write_text(json.dumps(d), encoding="utf-8")
    os.utime(siteshare.record_file("mine"), (old, old))
    tmp = siteshare.record_dir() / ".left-over.tmp"
    tmp.write_bytes(b"x")
    os.utime(tmp, (old, old))
    code, r = prepare()
    check("  one never sent: removed, and so is an old temporary file", "draft" in r and record() is None
          and not tmp.exists(), r)

    print("a record that cannot be read")
    restart()
    code, r = prepare()
    FS.push("POST", "shares", edge(503), edge(503), edge(503))
    confirm(r["draft"]["id"], ["big-builds"])
    if os.name == "posix":
        os.chmod(siteshare.record_dir(), 0o755)
        siteshare.save_record(siteshare.load_record("mine"))
        check("every write makes the folder and the file user-only again",
              (siteshare.record_dir().stat().st_mode & 0o777) == 0o700
              and (siteshare.record_file("mine").stat().st_mode & 0o777) == 0o600)
    good = record()
    bad_ones = {"an extra request field": lambda d: d["request"].update(extra="x"),
                "a key that is not a UUID": lambda d: d.update(key="not-a-key"),
                "categories that are not slugs": lambda d: d["request"].update(categories=[{"a": 1}]),
                "a request hash that is not the file's": lambda d: d["request"].update(content_hash="0" * 64),
                "an unknown field": lambda d: d.update(token="x"),
                "bytes that do not match": lambda d: d.update(file=__import__("base64").b64encode(b"other").decode()),
                "a remix sent that the window does not name": lambda d: (
                    d["request"].update(remix_of={"slug": "someone-elses-level", "number": 3}), d.update(remix_line="")),
                "a remix line for another version": lambda d: (
                    d["request"].update(remix_of={"slug": "someone-elses-level", "number": 3}),
                    d.update(remix_line="Remix of Something (version 2)")),
                "an update the window does not name": lambda d: d["request"].update(update_of="someone-elses-level"),
                "a shown name that is not the file's": lambda d: d["shown"].update(name="A different level"),
                "shown notes that are not the file's": lambda d: d["shown"].update(notes="not in the file"),
                "a may_exist that is not true or false": lambda d: d.update(may_exist="yes")}
    for name, spoil in bad_ones.items():
        d = json.loads(json.dumps(good))
        spoil(d)
        siteshare.record_file("mine").write_text(json.dumps(d), encoding="utf-8")
        FS.clear()
        code, r = prepare()
        code2, r2 = post("/api/site/share/check", {"level": "mine", "resend": True})
        check(f"{name}: an unfinished share that cannot be read, only Discard, nothing sent",
              r.get("pending", {}).get("unreadable") is True and r2["state"] == "unreadable" and calls() == [], (r, r2))
    siteshare.record_file("mine").write_text(json.dumps(good), encoding="utf-8")
    real_max = siteshare.RECORD_MAX_BYTES
    siteshare.RECORD_MAX_BYTES = 1000
    try:
        code, r = prepare()
        check("a record over the size the editor reads: cannot be read", r.get("pending", {}).get("unreadable") is True, r)
    finally:
        siteshare.RECORD_MAX_BYTES = real_max
    siteshare.record_file("mine").write_text("{", encoding="utf-8")
    restart()
    code, r = prepare()
    did = (r.get("draft") or {}).get("id")
    check("  Share does not start a new share over it", did is None and r["pending"]["unreadable"] is True, r)
    code, r = post("/api/site/share/discard", {"level": "mine"})
    check("  Discard removes it", record() is None and not siteshare.record_file("mine").exists(), r)

    print("refused, failed, gone")
    restart()
    code, r = prepare()
    FS.push("POST", "shares", share("refused", messages=["<script>alert(1)</script> too many cranes"]))
    code, r = confirm(r["draft"]["id"])
    check("refused: the check's messages as plain text, the record gone", code == 200 and r["state"] == "refused"
          and r["messages"] == ["<script>alert(1)</script> too many cranes"] and record() is None, r)
    restart()
    code, r = prepare()
    code, r = confirm(r["draft"]["id"])
    k1 = shares_posts()[0].headers["idempotency-key"]
    FS.push("GET", "shares/sh_5n8q2w7e", share("failed", message="The check crashed.", poll_after=None))
    code, r = post("/api/site/share/check", {"level": "mine"})
    check("failed: said, the record gone", r["state"] == "failed" and r["message"] == "The check crashed."
          and record() is None, r)
    code, r = prepare()
    code, r = confirm(r["draft"]["id"])
    check("  Share again uses a new key", shares_posts()[-1].headers["idempotency-key"] != k1)
    FS.push("GET", "shares/sh_5n8q2w7e", error(404, "share_not_found", "No such share."))
    code, r = post("/api/site/share/check", {"level": "mine"})
    check("a share the site no longer has: said, the record gone", r["state"] == "gone" and record() is None, r)
    restart()
    code, r = prepare()
    FS.push("POST", "shares", Reply(200, dict(fakesite.example("share.ready.response"), already_shared=True)))
    code, r = confirm(r["draft"]["id"])
    check("already shared by me: ready, nothing new, a link only on the site", r["state"] == "ready"
          and r["already_shared"] is True and r["page_url"] == "" and record() is None, r)
    restart()
    code, r = prepare()
    FS.push("POST", "shares", share("checking", share_id="not an id"))
    code, r = confirm(r["draft"]["id"])
    check("an answer that is not a Share: not answering, the record kept", r["state"] == "not_answering"
          and record()["share_id"] is None, r)
    unpair()
    pair(member="m_someone")
    code, r = post("/api/site/share/check", {"level": "mine"})
    check("resume by another paired account: refused, the record kept", code == 409
          and r["error"] == siteshare.OTHER_MEMBER and record() is not None, (code, r))
    unpair()
    code, r = post("/api/site/share/check", {"level": "mine"})
    check("resume when not paired: refused, the record kept", code == 409 and record() is not None, (code, r))
    pair()
    post("/api/site/share/discard", {"level": "mine"})

    print("New level or New version of <title>")
    src = {"site_url": O, "slug": "seven-cranes", "number": 2, "content_hash": "a" * 64, "file_sha256": "b" * 64,
           "imported_at": "2026-12-15T10:00:00Z", "local_fingerprint": "c" * 64}
    (LEVELS / "mine" / "source.json").write_text(json.dumps(src), encoding="utf-8")
    mine = fakesite.example("level-version.response")
    mine["maker"] = {"member_id": ME, "display_name": "Me"}
    mine["title"] = "Seven <cranes>"
    restart()
    FS.push("GET", "levels/seven-cranes/versions/2", Reply(200, mine))
    code, r = prepare()
    d = r["draft"]
    check("my own level on the site: New version of <title> offered", d["update"] == {"slug": "seven-cranes",
                                                                                      "title": "Seven <cranes>"}, d)
    check("  and the remix line for a new level", d["remix_line"] == "Remix of Seven <cranes> by Me (version 2)", d)
    code, r = confirm(d["id"], update=True)
    m = json.loads(fakesite.parse_multipart(shares_posts()[0].body, shares_posts()[0].headers["content-type"])[0]["data"])
    check("  as a new version: update_of the slug, no remix_of", m["update_of"] == "seven-cranes"
          and m["remix_of"] is None, m)
    post("/api/site/share/discard", {"level": "mine"})
    restart()
    code, r = prepare()                                  # the default answer: ExampleMaker's level
    d = r["draft"]
    check("someone else's level: no New version, the remix line fixed", d["update"] is None
          and d["remix_line"] == "Remix of Seven cranes by ExampleMaker (version 2)", d)
    code, r = confirm(d["id"], update=True)
    check("  Confirm as a new version refused", code == 400, (code, r))
    code, r = confirm(d["id"])
    m = json.loads(fakesite.parse_multipart(shares_posts()[0].body, shares_posts()[0].headers["content-type"])[0]["data"])
    check("  as a new level: remix_of the version it came from", m["update_of"] is None
          and m["remix_of"] == {"slug": "seven-cranes", "number": 2}, m)
    check("  every request valid against the pinned contract", all(not fakesite.check_request(c) for c in calls()),
          [fakesite.check_request(c) for c in calls()])
    post("/api/site/share/discard", {"level": "mine"})
    src["site_url"] = "https://other.example"
    (LEVELS / "mine" / "source.json").write_text(json.dumps(src), encoding="utf-8")
    restart()
    code, r = prepare()
    check("a source.json for another site: ignored, no call about it", r["draft"]["update"] is None
          and r["draft"]["remix_line"] == "" and not calls("GET", "levels/"), r)
    (LEVELS / "mine" / "source.json").unlink()

    print("share, change, share again: a new version of the same level")
    SRC = LEVELS / "mine" / "source.json"

    def source():
        return json.loads(SRC.read_text(encoding="utf-8")) if SRC.exists() else None

    def ready(slug="desolate-spiral", number=1, draft=True, **over):
        d = fakesite.example("share.ready.response")
        d.update(over, result=dict(d["result"], slug=slug, number=number, draft=draft,
                                   page_url=f"{O}/levels/{slug}/versions/{number}"))
        return Reply(200, d)

    def version_of(slug, number, member=ME, title="Desolate Spiral"):
        v = dict(fakesite.example("level-version.response"), slug=slug, number=number, current_number=number,
                 title=title, maker={"member_id": member, "display_name": "Me"})
        return Reply(200, v)

    def sent_meta():
        p = shares_posts()[-1]
        return json.loads(fakesite.parse_multipart(p.body, p.headers["content-type"])[0]["data"])

    def edit(notes):
        lj.write_text(json.dumps({"created": "2026-12-01T10:00:00Z", "notes": notes}), encoding="utf-8")

    edit("first")
    restart()
    code, r = prepare()
    fp1 = server.source_fingerprint(LEVELS / "mine")
    check("a level without source.json: New level only", r["draft"]["update"] is None and source() is None, r)
    FS.push("POST", "shares", share("checking"))
    confirm(r["draft"]["id"])
    edit("changed while the site was checking")
    FS.clear()
    FS.push("GET", "shares/sh_5n8q2w7e", ready())
    code, r = post("/api/site/share/check", {"level": "mine"})
    s = source() or {}
    check("the share ends ready: source.json names the level and version the site made",
          r["state"] == "ready" and s.get("site_url") == O and s.get("slug") == "desolate-spiral" and s.get("number") == 1
          and s.get("shared_by") == ME, (r, s))
    check("  it names what was sent, not the level as changed since (content hash, file, fingerprint at Share)",
          s.get("content_hash") == server.worldfile.content_hash(WORLD) and s.get("file_sha256") == hashlib.sha256(WORLD).hexdigest()
          and s.get("local_fingerprint") == fp1 and fp1 != server.source_fingerprint(LEVELS / "mine"), s)
    check("  the contract's fields are all there and checked as the editor reads them",
          server.siteopen.read_source(LEVELS / "mine") == {k: s[k] for k in server.siteopen.SOURCE_FIELDS}, s)
    check("  the site was not asked anything more for it", [c.path for c in calls()]
          == [fakesite.PREFIX + "shares/sh_5n8q2w7e"], [c.path for c in calls()])

    edit("changed again")
    restart()
    FS.push("GET", "levels/desolate-spiral/versions/1", error(404, "level_not_found", "No level."))
    code, r = prepare()
    d = r["draft"]
    check("Share again while the level is a draft on the site (404 to the editor): New version of it offered",
          d["update"] == {"slug": "desolate-spiral", "title": "desolate-spiral"}, d)
    js = (EDITOR / "static" / "js" / "siteshare.js").read_text(encoding="utf-8")
    check("  and picked in the window unless the maker picks New level", "d.chosenUpdate = !!d.update" in js
          and 'value: "new", checked: !d.chosenUpdate' in js)
    FS.push("POST", "shares", ready(number=2, draft=False))
    code, r = confirm(d["id"], update=True)
    m = sent_meta()
    check("  the request: update_of the first share's slug, no remix_of", m["update_of"] == "desolate-spiral"
          and m["remix_of"] is None, m)
    check("  the update ends ready: source.json moves on to version 2", r["state"] == "ready"
          and (source() or {}).get("number") == 2 and source()["slug"] == "desolate-spiral", (r, source()))

    restart()
    FS.push("GET", "levels/desolate-spiral/versions/2", version_of("desolate-spiral", 2))
    code, r = prepare()
    d = r["draft"]
    check("published: New version of <title> by the site's title, New level still offered with the remix line",
          d["update"] == {"slug": "desolate-spiral", "title": "Desolate Spiral"}
          and d["remix_line"] == "Remix of Desolate Spiral by Me (version 2)", d)
    FS.push("POST", "shares", ready("desolate-spiral-2", 1))
    code, r = confirm(d["id"])
    m = sent_meta()
    check("  the maker picks New level: no update_of, a new level", m["update_of"] is None
          and m["remix_of"] == {"slug": "desolate-spiral", "number": 2} and source()["slug"] == "desolate-spiral-2", m)

    restart()
    FS.push("GET", "levels/desolate-spiral-2/versions/1", error(410, "level_hidden", "Hidden."))
    code, r = prepare()
    check("hidden by the site's moderators (410 level_hidden): still offered to its maker",
          r["draft"]["update"] is not None, r)
    restart()
    FS.push("GET", "levels/desolate-spiral-2/versions/1", error(410, "level_removed", "Removed."))
    code, r = prepare()
    check("removed (410 level_removed): New level only", r["draft"]["update"] is None, r)

    unpair()
    pair(member="m_other0001")
    restart()
    FS.push("GET", "levels/desolate-spiral-2/versions/1", error(404, "level_not_found", "No level."))
    code, r = prepare()
    check("paired as another member: a draft shared by the first is not offered as theirs", r["draft"]["update"] is None, r)
    restart()
    FS.push("GET", "levels/desolate-spiral-2/versions/1", version_of("desolate-spiral-2", 1))
    code, r = prepare()
    check("  nor a published one (the site's maker wins)", r["draft"]["update"] is None
          and r["draft"]["remix_line"].startswith("Remix of Desolate Spiral"), r)
    unpair()
    pair()

    src_other = {"site_url": O, "slug": "seven-cranes", "number": 2, "content_hash": "a" * 64, "file_sha256": "b" * 64,
                 "imported_at": "2026-12-15T10:00:00Z", "local_fingerprint": "c" * 64}
    SRC.write_text(json.dumps(src_other), encoding="utf-8")
    restart()
    FS.push("GET", "levels/seven-cranes/versions/2", error(404, "version_not_found", "No version."))
    code, r = prepare()
    check("a source.json without shared_by whose level the site does not show: New level only",
          r["draft"]["update"] is None, r)
    restart()
    code, r = prepare()                                  # the default answer: ExampleMaker's level
    FS.push("POST", "shares", ready("my-remix", 1))
    code, r = confirm(r["draft"]["id"])
    m = sent_meta()
    check("a remix of someone else's level shared as a new level: remix_of sent (the site records the parent)",
          m["remix_of"] == {"slug": "seven-cranes", "number": 2} and m["update_of"] is None, m)
    check("  source.json now names the maker's own new level", (source() or {}).get("slug") == "my-remix"
          and source()["shared_by"] == ME, source())
    restart()
    FS.push("GET", "levels/my-remix/versions/1", error(404, "level_not_found", "No level."))
    code, r = prepare()
    FS.push("POST", "shares", ready("my-remix", 2, draft=True))
    code, r = confirm(r["draft"]["id"], update=True)
    check("  the next share is a new version of the remix (its parent stays on the site, set by its first version)",
          sent_meta()["update_of"] == "my-remix" and sent_meta()["remix_of"] is None and source()["number"] == 2,
          (sent_meta(), source()))

    before = SRC.read_text(encoding="utf-8")
    for name, rep in (("refused", share("refused", messages=["no"])), ("failed", share("failed", message="Crashed."))):
        restart()
        code, r = prepare()
        FS.push("POST", "shares", rep)
        code, r = confirm(r["draft"]["id"])
        check(f"a share {name}: source.json untouched", r["state"] == name and SRC.read_text(encoding="utf-8") == before, r)
    restart()
    code, r = prepare()
    FS.push("POST", "shares", error(429, "rate_limited", "Too many.", retry_after=60))
    code, r = confirm(r["draft"]["id"])
    check("a share the site refuses outright: source.json untouched", code == 409 and SRC.read_text(encoding="utf-8") == before,
          (code, r))
    post("/api/site/share/discard", {"level": "mine"})
    SRC.unlink()

    restart()
    code, r = prepare()
    FS.push("POST", "shares", share("checking"))
    confirm(r["draft"]["id"])
    lj.write_text('{"created": "2026-12-16T09:00:00Z"}', encoding="utf-8")
    FS.push("GET", "shares/sh_5n8q2w7e", ready("not-this-one", 1))
    code, r = post("/api/site/share/check", {"level": "mine"})
    check("the level made again under the name before the share ended: nothing written into the new one",
          r["state"] == "ready" and source() is None, (r, source()))
    edit("back")
    restart()
    code, r = prepare()
    FS.push("POST", "shares", share("checking"))
    confirm(r["draft"]["id"])
    (LEVELS / "mine").rename(LEVELS / "mine-away")
    try:
        FS.push("GET", "shares/sh_5n8q2w7e", ready("not-this-one", 1))
        code, r = post("/api/site/share/check", {"level": "mine"})
        check("  the level deleted (or renamed away) before the share ended: no folder made, nothing written",
              r["state"] == "ready" and not (LEVELS / "mine").exists()
              and not (LEVELS / "mine-away" / "source.json").exists(), r)
    finally:
        (LEVELS / "mine-away").rename(LEVELS / "mine")

    restart()
    code, r = prepare()
    FS.push("POST", "shares", share("checking"))
    confirm(r["draft"]["id"])
    stale = siteshare.load_record("mine")
    post("/api/site/share/discard", {"level": "mine"})
    late = fakesite.example("share.ready.response")
    late["result"] = dict(late["result"], slug="discarded")
    siteshare._take_share(sitelink.client(), stale, late, sent=False, host=fake_host())
    check("  a ready answer for a share discarded meanwhile: nothing written", source() is None, source())

    real_write = server.siteopen.write_source

    def cannot_write(d, rec):
        raise OSError(13, "Permission denied")
    server.siteopen.write_source = cannot_write
    try:
        restart()
        code, r = prepare()
        FS.push("POST", "shares", ready("cannot-note", 1))
        code, r = confirm(r["draft"]["id"])
        check("source.json cannot be written: said in the window's outcome, the share still ready",
              r["state"] == "ready" and any("could not note" in w for w in r["warnings"]) and source() is None, r)
    finally:
        server.siteopen.write_source = real_write

    restart()
    code, r = prepare()
    FS.push("POST", "shares", Reply(200, dict(fakesite.example("share.ready.response"), already_shared=True,
                                              result=dict(fakesite.example("share.ready.response")["result"],
                                                          slug="had-it", number=3, draft=False))))
    code, r = confirm(r["draft"]["id"])
    check("already shared by me: source.json names that version", r["already_shared"] is True
          and (source() or {}).get("slug") == "had-it" and source()["number"] == 3, (r, source()))

    code, r = post("/api/levels/mine/copy", {"to": "mine-copy"})
    restart()
    FS.push("GET", "levels/had-it/versions/3", version_of("had-it", 3))
    code, r = prepare("mine-copy")
    check("a copy of the level keeps source.json (as Copy does for a level from the site): New version offered",
          r.get("draft", {}).get("update", {}) and r["draft"]["update"]["slug"] == "had-it", r)
    __import__("shutil").rmtree(LEVELS / "mine-copy")
    SRC.unlink()
    lj.write_text(MINE_JSON, encoding="utf-8")

    print("the window and the manual")
    js = (EDITOR / "static" / "js" / "siteshare.js").read_text(encoding="utf-8")
    manual = (REPO / "docs" / "manual.md").read_text(encoding="utf-8")
    check("the window lists what else the file holds (game version marks, editor version) and says it holds no times",
          "Also in the file" in js and "game version" in js and "No times" in js and "editor's version" in js)
    check("  and so does the manual", "the marks of the game version the level was made on" in manual
          and "the editor's version" in manual)
    main_js = (EDITOR / "static" / "js" / "main.js").read_text(encoding="utf-8")
    check("the window's buttons go in its footer beside Close, and Enter does nothing there",
          'document.getElementById("modal-actions").append(foot)' in js and '{ noEnter: true }' in js
          and "site-actions" not in js)
    check("  messages sit at the top of the body, which scrolls to them", "body.append(err, main)" in js
          and "sc.scrollTop = 0" in js)
    check("  only the Share and Send it again presses upload", js.count("api.shareConfirm(") == 1
          and 'btn("Share", () => runConfirm(send), true)' in js and js.count("look(resend === true)") == 1
          and '() => runCheck(go, !p.sent)' in js)
    check("categories by their names when the window has the site's list, else the slug",
          "CATEGORY_NAMES.set(c.slug, c.name)" in js and "CATEGORY_NAMES.get(s) || s" in js
          and "categoryText(p.categories)" in js)
    check("a message about the Site window offers Open the Site window, which closes Share and opens it",
          siteshare.NOT_PAIRED.find("the Site window") > 0 and siteshare.NO_SCOPE.find("the Site window") > 0
          and "/the Site window/.test(msg)" in js and '"Open the Site window"' in js and '.done("site")' in js
          and '=== "site") return siteWindow();' in main_js)
    check("  and the manual says so", "**Open the Site window**" in manual and "Enter never sends" in manual)
    check("the manual's remix line is the window's", '"Remix of <title> by <maker> (version N)"' in manual
          and "(version {number})" in (EDITOR / "siteshare.py").read_text(encoding="utf-8"))

    print("an exported level (needs base data)")
    server.share_host = real_host
    if firstrun.needed():
        skipped.append("export of a saved level")
        print("  SKIP  the export part: no base data for this game version here (made from the game files on the "
              "editor's first start); CI runs it")
    else:
        with contextlib.redirect_stderr(io.StringIO()):
            rr = web.post("/api/world/import?name=fp", base_url=OWN, data=WORLD,
                          headers={"Origin": OWN, "Content-Type": "application/octet-stream"})
        check("four-piles imported as a level", rr.status_code == 200, rr.get_json())
        restart()
        code, r = prepare("fp")
        d = r.get("draft") or {}
        check("prepare exports the saved level", code == 200 and d.get("name") == "fp"
              and d["content_hash"] == server.worldfile.content_hash(WORLD), (code, r))
        code, r = confirm(d["id"])
        p = shares_posts()
        sent = fakesite.parse_multipart(p[0].body, p[0].headers["content-type"])[1]["data"] if p else b""
        with zipfile.ZipFile(io.BytesIO(sent)) as z:
            wj = json.loads(z.read("world.json"))
        check("  the shared file's author is empty", wj["author"] == "", wj.get("author"))
        check("  its hashes are the ones sent", json.loads(fakesite.parse_multipart(p[0].body, p[0].headers["content-type"])[0]["data"])["file_sha256"]
              == hashlib.sha256(sent).hexdigest() and server.worldfile.content_hash(sent) == d["content_hash"])
        post("/api/site/share/discard", {"level": "fp"})
finally:
    FS.stop()

check("the token is in no reply and no log line", not any(SECRET in t or "swt1_" in t for t in REPLIES)
      and SECRET not in LOGS.getvalue(), [t[:80] for t in REPLIES if "swt1_" in t])
check("nothing tried to reach another computer", fakesite.BLOCKED == [], fakesite.BLOCKED)
print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else "")
      + (f"; skipped: {', '.join(skipped)}" if skipped else ""))
sys.exit(1 if failures else 0)
