# SPDX-License-Identifier: GPL-3.0-or-later
"""SCRAPSCRAP Levels: the level editor as a macOS app with its own window (unsigned).

The same design as the Windows app and the same code: this file runs main() of packaging/windows/app.py (the
launcher: editor server on this computer's loopback address in a thread, shown in a pywebview window, one copy at a
time, output to logs/app.log in the data folder). Read that file's text first. Only what differs on macOS is here.

Window: pywebview's Cocoa backend (WKWebView, part of macOS), not WebView2.

Outside links: guard_links_cocoa() below does for the Cocoa backend what guard_links() does for WebView2. The
shared rules (open_outside(), stays_in_window() in the launcher) decide; only the hook into pywebview differs.

Downloads (the level export): the launcher turns pywebview's ALLOW_DOWNLOADS on. The Cocoa backend then lets a link
with a download attribute become a download and asks where to save in a Save panel that opens on the Downloads
folder (webview/platforms/cocoa.py, BrowserDelegate and DownloadDelegate, pywebview 6.2.1).

Tab and buttons: WebKit on macOS stops Tab only at text fields and lists, and leaves out buttons and links, unless
the system's keyboard navigation setting is on (Option+Tab stops at the others). tab_to_buttons_cocoa() below turns
on the window's WKPreferences.tabFocusesLinks (public WebKit API, macOS 10.12.3 and later), with which WebKit's Tab
stops at buttons and links too, whatever the system setting.

Data folder: ~/Library/Application Support/SCRAPSCRAP Levels (editor/dataroot.py default_root()), unless
SCRAPEDIT_DATA_ROOT or SCRAPEDIT_CONFIG is set; logs/ and the single-copy lock are in it, as on Windows. The window's
own storage is not: pywebview's Cocoa backend uses WebKit's default store and ignores storage_path, so WebKit keeps it
under ~/Library/WebKit in a folder named after the app's bundle identifier.

Physics worker processes: tools/physics.py starts them with "forkserver" on macOS (else "spawn"). Frozen, the fork
server, its resource tracker and a spawned worker are this program started again with arguments that
multiprocessing.freeze_support(), the first thing done below, recognises, so none of them opens a window.

Start time: Python's HTTP server asks the system for the host name of the address it binds (http.server
HTTPServer.server_bind, socket.getfqdn). In the packaged app on the trial's build machine (macOS 27) that lookup of
127.0.0.1 waited 35 seconds in the system's mDNS search before the editor answered; the same call in a plain Python
there took no time. Nothing in the editor uses that name, so local_names() below answers it for this computer's own
loopback addresses without asking the system.
"""
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
if not FROZEN:                                           # from source: python packaging/macos/mac_app.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows"))

import app as launcher  # noqa: E402  (packaging/windows/app.py; from source it puts the editor's folders on sys.path)

LOOPBACK = ("127.0.0.1", "::1", "localhost")


def local_names(sock=None):
    """Make socket.getfqdn answer "localhost" for a loopback address itself (see "Start time" above); any other name
    is looked up as before."""
    if sock is None:
        import socket as sock
    asked = sock.getfqdn

    def getfqdn(name=""):
        return "localhost" if str(name).strip().lower() in LOOPBACK else asked(name)

    sock.getfqdn = getfqdn
    return getfqdn


CANCEL, LINK_ACTIVATED = 0, 0                            # WKNavigationActionPolicyCancel, WKNavigationTypeLinkActivated


def guarded_delegate(base, at, opener=None, objc_super=None):
    """A subclass of pywebview's BrowserDelegate (base) with the two places a page can leave the window replaced:
    a new-window request never opens a window, and a navigation of the window itself away from the editor's page is
    cancelled; either goes to the launcher's open_outside(), which opens only an http or https address of another
    site in the default browser and only for a click. at() gives the editor's address."""
    if objc_super is None:
        import objc
        objc_super = objc.super

    class GuardedBrowserDelegate(base):
        def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, webview, config, action,
                                                                                         features):
            clicked = action.navigationType() == LINK_ACTIVATED
            launcher.open_outside(str(action.request().URL().absoluteString()), at(), clicked, opener)
            return None                                  # no second window, and the request is not loaded here

        def webView_decidePolicyForNavigationAction_decisionHandler_(self, webview, action, handler):
            url = str(action.request().URL().absoluteString())
            frame = action.targetFrame()
            if (frame is None or frame.isMainFrame()) and not launcher.stays_in_window(url, at()):
                handler(CANCEL)                          # the window stays on the editor's page
                launcher.open_outside(url, at(), action.navigationType() == LINK_ACTIVATED, opener)
                return
            objc_super(GuardedBrowserDelegate, self).webView_decidePolicyForNavigationAction_decisionHandler_(
                webview, action, handler)

    return GuardedBrowserDelegate


def guard_links_cocoa(home, opener=None):
    """Route outside links to the default browser in pywebview's Cocoa window (pywebview 6.2.1).

    pywebview's own delegate (webview/platforms/cocoa.py, BrowserView.BrowserDelegate) hands the address of a clicked
    new-window link to webbrowser.open, whatever its scheme, and lets the window itself go to any address. The class
    the window makes its delegate from is replaced here, before the window is made, by guarded_delegate()'s subclass.
    home is the editor's address, or a function giving it (the port is chosen after the window opens).
    Returns False (and changes nothing) where that module or those methods are missing."""
    try:
        from webview.platforms import cocoa
        base = cocoa.BrowserView.BrowserDelegate
        base.webView_decidePolicyForNavigationAction_decisionHandler_      # noqa: B018 (present in the pinned version)
        base.webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_   # noqa: B018
        cocoa.BrowserView.BrowserDelegate = guarded_delegate(base, lambda: home() if callable(home) else home, opener)
    except Exception as e:                               # noqa: BLE001
        print(f"links: no guard ({type(e).__name__}: {e})", flush=True)
        return False
    print("links: outside links go to the default browser (the window keeps to the editor's page)", flush=True)
    return True


def tab_to_buttons(window, view_of=None):
    """Turn on WKPreferences.tabFocusesLinks for the web view of window (see "Tab and buttons" above). Run on the
    main thread once the web view is made. view_of(window) gives the WKWebView (default: pywebview's Cocoa window
    object of that window). Returns False (and changes nothing else) where any of it is missing."""
    try:
        if view_of is None:
            from webview.platforms import cocoa

            def view_of(w):
                return cocoa.BrowserView.instances[w.uid].webview
        view_of(window).configuration().preferences().setTabFocusesLinks_(True)
    except Exception as e:                               # noqa: BLE001
        print(f"keys: Tab as WebKit has it ({type(e).__name__}: {e})", flush=True)
        return False
    print("keys: Tab stops at buttons and links too", flush=True)
    return True


def tab_to_buttons_cocoa(window):
    """Have tab_to_buttons() run for window when pywebview has made its web view and before the window shows:
    pywebview's before_show event, which its Cocoa backend sets on the main thread (pywebview 6.2.1, webview/window.py
    and the end of BrowserView.__init__ in webview/platforms/cocoa.py)."""
    window.events.before_show += lambda: tab_to_buttons(window)


if __name__ == "__main__":
    if FROZEN:
        import multiprocessing
        multiprocessing.freeze_support()                 # a fork server, tracker or worker start runs here and exits
    launcher.helper_run(sys.argv)
    local_names()
    launcher.main(link_guard=guard_links_cocoa, on_window=tab_to_buttons_cocoa)
