# SPDX-License-Identifier: GPL-3.0-or-later
"""A Flask test client that sends what the editor's own page sends: Host 127.0.0.1 with the server's port and the
page's Origin, so the local guard (server.local_guard) lets the tests' requests through. A test that checks the guard
itself passes its own headers, which win."""
from flask.testing import FlaskClient


class LocalClient(FlaskClient):
    def open(self, *args, **kw):
        import server
        here = f"http://127.0.0.1:{server.PORT}"
        kw.setdefault("base_url", here)
        headers = dict(kw.pop("headers", None) or {})
        headers.setdefault("Origin", here)
        kw["headers"] = headers
        return super().open(*args, **kw)


def client(app):
    return LocalClient(app, app.response_class, use_cookies=True)
