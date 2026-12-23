# SPDX-License-Identifier: GPL-3.0-or-later
"""A fake level site for the editor's tests: a small HTTP server on a free 127.0.0.1 port that plays back the pinned
contract examples (docs/site-contract/examples) and can be told to misbehave (edge pages, redirects, slow or oversized
bodies, bad JSON, wrong files). Also a guard that makes any connection to an address not on this computer fail, and a
checker for the pinned openapi document (a JSON Schema subset, enough for that document).

Never touches the live site: guard_network() refuses every name and address but 127.0.0.1, localhost and ::1.
"""
import json
import re
import socket
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

REPO = Path(__file__).resolve().parents[2]
CONTRACT_DIR = REPO / "docs" / "site-contract"
EXAMPLES = CONTRACT_DIR / "examples"
PREFIX = "/scrapworld-api/v1/"
LOCAL_NAMES = ("127.0.0.1", "localhost", "::1")


def example(name):
    """A pinned example as a Python value."""
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- the network guard

BLOCKED = []           # (what, host) of every refused attempt
_guard = {}


def guard_network():
    """Refuse any name lookup or connection to a host that is not this computer, for the rest of the process. Every
    refused attempt is recorded in BLOCKED (a test checks it stays empty)."""
    if _guard:
        return
    real_gai, real_cc, real_connect = socket.getaddrinfo, socket.create_connection, socket.socket.connect

    def _local(host):
        return str(host).strip("[]").lower() in LOCAL_NAMES

    def getaddrinfo(host, *a, **k):
        if host is not None and not _local(host):
            BLOCKED.append(("lookup", host))
            raise OSError(f"test guard: no lookup of {host}")
        return real_gai(host, *a, **k)

    def create_connection(address, *a, **k):
        if not _local(address[0]):
            BLOCKED.append(("connect", address[0]))
            raise OSError(f"test guard: no connection to {address[0]}")
        return real_cc(address, *a, **k)

    def connect(self, address):
        if isinstance(address, tuple) and not _local(address[0]):
            BLOCKED.append(("connect", address[0]))
            raise OSError(f"test guard: no connection to {address[0]}")
        return real_connect(self, address)

    socket.getaddrinfo, socket.create_connection, socket.socket.connect = getaddrinfo, create_connection, connect
    _guard["on"] = True


class _Server(ThreadingHTTPServer):
    """ThreadingHTTPServer, bound without asking the system for the host name of 127.0.0.1 (server.local_server says
    why: on some Macs that lookup waits about 35 seconds)."""

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "localhost", self.server_address[1]


# ---------------------------------------------------------------- replies

class Reply:
    """One scripted answer. body: bytes, str, or a JSON value (dict or list, sent as JSON). contract: the
    Scrapworld-Contract header value, or None to leave it out (as the edge does). delay: seconds before the status
    line. drip: (chunk size, seconds between chunks) to send the body slowly. head_drip: the same for the status line
    and headers. length: a Content-Length to announce other than the body's (None: the body's; False: none)."""

    def __init__(self, status=200, body=b"", ctype="application/json", contract="1.3", headers=None, delay=0.0,
                 drip=None, length=None, head_drip=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.status, self.body, self.ctype, self.contract = status, body, ctype, contract
        self.headers, self.delay, self.drip, self.length = dict(headers or {}), delay, drip, length
        self.head_drip = head_drip


def edge(status=200):
    """What the edge in front of the site answers by itself: an HTML page, no contract header."""
    return Reply(status, "<!DOCTYPE html><html><body>Just a moment...</body></html>", ctype="text/html; charset=utf-8",
                 contract=None)


def error(status, code, message="Refused.", retry_after=None, details=None, contract="1.3"):
    """The site's uniform error body (contract 7)."""
    h = {"Retry-After": str(retry_after)} if retry_after is not None else {}
    return Reply(status, {"error": {"code": code, "message": message, "retry_after": retry_after, "details": details,
                                    "request_id": "r_test0001"}}, contract=contract, headers=h)


def redirect(location, status=308):
    return Reply(status, b"", ctype="text/plain", contract=None, headers={"Location": location})


DEFAULTS = [   # (method, path pattern under the prefix, status, example name or None for no body)
    ("GET", r"info", 200, "info.response"),
    ("GET", r"levels/[a-z0-9-]+/versions/(?:[0-9]+|current)", 200, "level-version.response"),
    ("GET", r"versions/by-hash/[0-9a-f]{64}", 200, "version-by-hash.response"),
    ("POST", r"device/start", 200, "device-start.response"),
    ("POST", r"device/token", 200, "device-token.response"),
    ("DELETE", r"token", 204, None),
    ("POST", r"shares", 202, "share.checking.response"),
    ("GET", r"shares/sh_[A-Za-z0-9]+", 200, "share.ready.response"),
    ("GET", r"levels", 200, "levels.response"),
]
PNG = b"\x89PNG\r\n\x1a\n" + b"fake preview"          # what a preview answer starts with (not a drawable image)


class Request:
    def __init__(self, method, target, headers, body):
        u = urlsplit(target)
        self.method, self.target, self.path, self.query = method, target, u.path, parse_qs(u.query)
        self.at = time.monotonic()                       # when it arrived (tests check calls one at a time)
        self.header_items = list(headers.items())
        self.headers = {k.lower(): v for k, v in headers.items()}
        self.body = body

    def __repr__(self):
        return f"Request({self.method} {self.target})"


class FakeSite:
    """The fake site. push(method, path, *replies) queues answers for one path (path under the prefix, or a full path);
    unqueued requests get the default answer of DEFAULTS, a file put with put_file, or 404 not_found."""

    def __init__(self, contract="1.3"):
        self.contract = contract
        self.requests = []
        self.history = []     # every request, never cleared
        self.queues = {}
        self.files = {}
        self.types = {}       # path -> content type of a file put with put_file (default application/zip)
        self.catalogue = None  # a list of LevelListItem: GET levels pages through it (else the pinned example)
        self.lock = threading.Lock()
        site = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _any(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                req = Request(self.command, self.path, self.headers, body)
                with site.lock:
                    site.requests.append(req)
                    site.history.append(req)
                rep = site._answer(req)
                try:
                    site._send(self, rep)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

            do_GET = do_POST = do_DELETE = do_PUT = _any

        self.server = _Server(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def push(self, method, path, *replies):
        full = path if path.startswith("/") else PREFIX + path
        with self.lock:
            self.queues.setdefault((method, full), []).extend(replies)

    def put_file(self, path, data, ctype="application/zip"):
        full = path if path.startswith("/") else PREFIX + path
        self.files[full] = data
        self.types[full] = ctype

    def put_preview(self, slug, number, data=PNG):
        """Serve a preview image for a version (contract 2.12)."""
        self.put_file(f"levels/{slug}/versions/{number}/preview", data, "image/png")

    def _levels(self, req):
        """GET levels over self.catalogue, as the site pages it (contract 2.11): sort newest only, limit 1 to 50
        (default 24), the cursor an index this fake gives; any other query parameter is 422 unknown_field."""
        q = req.query
        if set(q) - {"sort", "limit", "cursor"}:
            return error(422, "unknown_field", "Unknown query parameter.", contract=self.contract)
        if q.get("sort", ["newest"])[0] != "newest":
            return error(400, "bad_request", "Unknown sort.", details={"field": "sort"}, contract=self.contract)
        try:
            limit = int(q.get("limit", ["24"])[0])
            start = int(q["cursor"][0].split("-")[1]) if "cursor" in q else 0
        except (ValueError, IndexError):
            return error(400, "bad_request", "Bad query.", details={"field": "cursor"}, contract=self.contract)
        if not 1 <= limit <= 50:
            return error(400, "bad_request", "Bad limit.", details={"field": "limit"}, contract=self.contract)
        page = self.catalogue[start:start + limit]
        nxt = f"c-{start + limit}" if start + limit < len(self.catalogue) else None
        return Reply(200, {"sort": "newest", "levels": page, "next_cursor": nxt}, contract=self.contract,
                     headers={"Cache-Control": "public, max-age=30"})

    def clear(self):
        with self.lock:
            self.requests.clear()
            self.queues.clear()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def default_reply(self, method, path):
        """The default answer for a request, from the pinned examples (None if there is none)."""
        if method == "GET" and path in self.files:
            return Reply(200, self.files[path], ctype=self.types.get(path, "application/zip"), contract=self.contract)
        rel = path[len(PREFIX):] if path.startswith(PREFIX) else None
        for m, pat, status, name in DEFAULTS:
            if rel is not None and m == method and re.fullmatch(pat, rel):
                return Reply(status, example(name) if name else b"", contract=self.contract,
                             ctype="application/json" if name else "text/plain")
        return None

    def _answer(self, req):
        with self.lock:
            q = self.queues.get((req.method, req.path))
            if q:
                return q.pop(0)
        if self.catalogue is not None and req.method == "GET" and req.path == PREFIX + "levels":
            return self._levels(req)
        return self.default_reply(req.method, req.path) or error(404, "not_found", "No such path.", contract=self.contract)

    def _send(self, h, rep):
        if rep.delay:
            time.sleep(rep.delay)
        h.send_response(rep.status)
        h.send_header("Content-Type", rep.ctype)
        if rep.contract is not None:
            h.send_header("Scrapworld-Contract", rep.contract)
        for k, v in rep.headers.items():
            h.send_header(k, v)
        if rep.length is not False:
            h.send_header("Content-Length", str(len(rep.body) if rep.length is None else rep.length))
        if rep.head_drip:
            head = b"".join(h._headers_buffer) + b"\r\n"
            h._headers_buffer = []
            size, pause = rep.head_drip
            for i in range(0, len(head), size):
                h.wfile.write(head[i:i + size])
                h.wfile.flush()
                time.sleep(pause)
        else:
            h.end_headers()
        if rep.drip:
            size, pause = rep.drip
            for i in range(0, len(rep.body), size):
                h.wfile.write(rep.body[i:i + size])
                h.wfile.flush()
                time.sleep(pause)
        elif rep.body:
            h.wfile.write(rep.body)


# ---------------------------------------------------------------- the pinned openapi document

_doc = {}


def openapi():
    if "doc" not in _doc:
        _doc["doc"] = json.loads((CONTRACT_DIR / "openapi.json").read_text(encoding="utf-8"))
    return _doc["doc"]


def _resolve(s):
    while isinstance(s, dict) and "$ref" in s:
        ref = s["$ref"]
        node = openapi()
        for part in ref.lstrip("#/").split("/"):
            node = node[part]
        extra = {k: v for k, v in s.items() if k != "$ref"}
        s = {**node, **extra}
    return s


def _type_ok(v, t):
    return {"object": isinstance(v, dict), "array": isinstance(v, list), "string": isinstance(v, str),
            "boolean": isinstance(v, bool), "null": v is None,
            "integer": isinstance(v, int) and not isinstance(v, bool),
            "number": isinstance(v, (int, float)) and not isinstance(v, bool)}.get(t, False)


def validate(v, schema, where="$"):
    """Errors (a list of strings) of value v against an openapi 3.1 schema, for the keywords the pinned document
    uses: $ref, type, properties, required, additionalProperties, items, oneOf, enum, const, pattern, minimum,
    maximum, minLength, maxLength, minItems, maxItems, uniqueItems. format and contentMediaType are not checked."""
    s = _resolve(schema)
    errs = []
    if "oneOf" in s:
        ok = [o for o in s["oneOf"] if not validate(v, o, where)]
        if len(ok) != 1:
            errs.append(f"{where}: matches {len(ok)} of oneOf")
    if "type" in s:
        ts = s["type"] if isinstance(s["type"], list) else [s["type"]]
        if not any(_type_ok(v, t) for t in ts):
            return errs + [f"{where}: not {s['type']}"]
    if "const" in s and v != s["const"]:
        errs.append(f"{where}: not {s['const']!r}")
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{where}: not one of {s['enum']}")
    if isinstance(v, str):
        if "pattern" in s and not re.search(s["pattern"], v):
            errs.append(f"{where}: does not match {s['pattern']}")
        if "maxLength" in s and len(v) > s["maxLength"]:
            errs.append(f"{where}: longer than {s['maxLength']}")
        if "minLength" in s and len(v) < s["minLength"]:
            errs.append(f"{where}: shorter than {s['minLength']}")
    if _type_ok(v, "number"):
        if "minimum" in s and v < s["minimum"]:
            errs.append(f"{where}: below {s['minimum']}")
        if "maximum" in s and v > s["maximum"]:
            errs.append(f"{where}: above {s['maximum']}")
    if isinstance(v, list):
        if "maxItems" in s and len(v) > s["maxItems"]:
            errs.append(f"{where}: more than {s['maxItems']} items")
        if "minItems" in s and len(v) < s["minItems"]:
            errs.append(f"{where}: fewer than {s['minItems']} items")
        if s.get("uniqueItems") and len({json.dumps(x, sort_keys=True) for x in v}) != len(v):
            errs.append(f"{where}: items not unique")
        if "items" in s:
            for i, x in enumerate(v):
                errs += validate(x, s["items"], f"{where}[{i}]")
    if isinstance(v, dict):
        props = s.get("properties", {})
        for k in s.get("required", []):
            if k not in v:
                errs.append(f"{where}: missing {k}")
        for k, x in v.items():
            if k in props:
                errs += validate(x, props[k], f"{where}.{k}")
            elif s.get("additionalProperties") is False:
                errs.append(f"{where}: unknown field {k}")
    return errs


def operation(method, path):
    """(path template, operation) of the pinned document for a request path (with the prefix), or (None, None)."""
    if not path.startswith(PREFIX):
        return None, None
    rel = "/" + path[len(PREFIX):]
    for tpl, ops in openapi()["paths"].items():
        if re.fullmatch(re.sub(r"\{[a-z_]+\}", r"[^/]+", tpl), rel) and method.lower() in ops:
            return tpl, ops[method.lower()]
    return None, None


def check_request(req):
    """Errors of one recorded request against the pinned document: a known operation, the required headers with
    their patterns, User-Agent scrapedit, Authorization exactly on the token operations, and the JSON or multipart
    body against its schema."""
    tpl, op = operation(req.method, req.path)
    if op is None:
        return [f"{req.method} {req.path}: not an operation of the contract"]
    errs = []
    for p in op.get("parameters", []):
        p = _resolve(p)
        if p["in"] == "header":
            v = req.headers.get(p["name"].lower())
            if v is None:
                if p.get("required"):
                    errs.append(f"{tpl}: header {p['name']} missing")
            else:
                errs += validate(v, p["schema"], f"{tpl} header {p['name']}")
        elif p["in"] == "query":
            for v in req.query.get(p["name"], []):
                if _resolve(p["schema"]).get("type") == "integer" and re.fullmatch(r"-?[0-9]{1,12}", v):
                    v = int(v)                           # a query value is text; an integer parameter is its digits
                errs += validate(v, p["schema"], f"{tpl} query {p['name']}")
    known_q = {_resolve(p)["name"] for p in op.get("parameters", []) if _resolve(p)["in"] == "query"}
    errs += [f"{tpl}: unknown query {k}" for k in req.query if k not in known_q]
    if req.headers.get("user-agent") != "scrapedit":
        errs.append(f"{tpl}: User-Agent is {req.headers.get('user-agent')!r}")
    token_op = bool(op.get("security"))
    if token_op != ("authorization" in req.headers):
        errs.append(f"{tpl}: Authorization {'missing' if token_op else 'sent'} on this call")
    rb = op.get("requestBody")
    if rb is None:
        if req.body:
            errs.append(f"{tpl}: a body on a call that takes none")
        return errs
    ctype = req.headers.get("content-type", "").split(";")[0].strip()
    if ctype not in rb["content"]:
        return errs + [f"{tpl}: content type {ctype!r}"]
    media = rb["content"][ctype]
    if ctype == "application/json":
        try:
            errs += validate(json.loads(req.body), media["schema"], tpl)
        except ValueError:
            errs.append(f"{tpl}: body is not JSON")
    elif ctype == "multipart/form-data":
        parts = parse_multipart(req.body, req.headers["content-type"])
        names = [p["name"] for p in parts]
        if sorted(names) != sorted(media["schema"]["required"]) or len(names) != 2:
            errs.append(f"{tpl}: parts {names}")
        for p in parts:
            want = media.get("encoding", {}).get(p["name"], {}).get("contentType")
            if want and p["ctype"] != want:
                errs.append(f"{tpl}: part {p['name']} is {p['ctype']}")
            if p["name"] == "meta":
                try:
                    errs += validate(json.loads(p["data"]), media["schema"]["properties"]["meta"], f"{tpl} meta")
                except ValueError:
                    errs.append(f"{tpl}: meta is not JSON")
    return errs


def parse_multipart(body, content_type):
    """[{name, filename, ctype, data}] of a multipart/form-data body."""
    m = re.search(r"boundary=([^;]+)", content_type)
    b = b"--" + m.group(1).strip().encode()
    out = []
    for chunk in body.split(b)[1:]:
        if chunk.startswith(b"--"):
            break
        head, _, data = chunk[2:].partition(b"\r\n\r\n")
        data = data[:-2] if data.endswith(b"\r\n") else data
        hd = head.decode("latin-1")
        name = re.search(r'name="([^"]*)"', hd)
        fn = re.search(r'filename="([^"]*)"', hd)
        ct = re.search(r"(?im)^content-type:\s*(\S+)", hd)
        out.append(dict(name=name.group(1) if name else None, filename=fn.group(1) if fn else None,
                        ctype=ct.group(1) if ct else None, data=data))
    return out


def check_reply(method, path, status, body):
    """Errors of a JSON answer against the response schema of its operation and status in the pinned document."""
    tpl, op = operation(method, path)
    if op is None:
        return [f"{method} {path}: not an operation"]
    resp = op["responses"].get(str(status))
    if resp is None:
        return [f"{tpl}: status {status} not in the contract"]
    resp = _resolve(resp)
    content = resp.get("content", {})
    if not content:
        return [] if not body else [f"{tpl} {status}: a body where none is described"]
    media = content.get("application/json")
    if media is None:
        return []
    return validate(json.loads(body), media["schema"], f"{tpl} {status}")
