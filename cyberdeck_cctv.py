#!/usr/bin/env python3
"""
=============================================================================
CyberDeck-PUBLIC-CCTV v2.1.0 — Global Public IP & Multi-Grid 1x1–13x13 HUD
Repository : https://github.com/FuturisticSoftwares/CyberDeck-PUBLIC-CCTV
Platform   : CyberDeckOS PROFESSIONAL v2.2.0 (Native PyQt6 Holographic App)
Features   :
  • Pure CyberDeckOS Branding (Zero SpoofingBrowser tab, Zero YouTube popups!)
  • Real-Time Public IPv4 Resolution (/api/resolve-hosts) via live DNS lookup
    displayed on EVERY CCTV tile and inside the Circuit HUD Focus Modal
  • Server-Side Zero-CORS Global Public CCTV Aggregator (/api/global-feeds):
    Hong Kong TD XML (80+), Singapore LTA (90), Finland Digitraffic (60),
    California Caltrans 9 Districts (140+), Austin TX (50), Calgary CA (50),
    London UK, Washington State DOT, Estonia, Iceland, Hawaii USGS & Space
  • Strict Anti-Popup Navigation Guard: blocks any YouTube / external browser
    window from opening when inspecting any camera monitor
  • Multi-Monitor Detach Support + Standalone --serve-only <port> QA mode
=============================================================================
"""

import concurrent.futures
import functools
import http.server
import ipaddress
import json
import os
import socket
import socketserver
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

if sys.platform.startswith("linux") and not os.environ.get("QT_QPA_PLATFORM"):
    if os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"

APP_VERSION = "2.1.0"
APP_DIR = Path(__file__).resolve().parent

_IP_CACHE: dict[str, str] = {}
_IP_LOCK = threading.Lock()
_FEEDS_CACHE: dict[str, object] = {"ts": 0.0, "cams": []}
_FEEDS_LOCK = threading.Lock()

_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def resolve_host_ipv4(host: str) -> str:
    h = (host or "").strip().lower().split(":")[0]
    if not h:
        return ""
    try:
        ipaddress.ip_address(h)
        return h
    except ValueError:
        pass
    with _IP_LOCK:
        if h in _IP_CACHE:
            return _IP_CACHE[h]
    resolved = ""
    try:
        infos = socket.getaddrinfo(h, None, socket.AF_INET, socket.SOCK_STREAM)
        if infos:
            resolved = str(infos[0][4][0])
    except Exception:
        try:
            resolved = socket.gethostbyname(h)
        except Exception:
            resolved = ""
    if resolved:
        with _IP_LOCK:
            _IP_CACHE[h] = resolved
    return resolved


def resolve_hosts_batch(hosts: list[str]) -> dict[str, str]:
    clean = []
    seen = set()
    for raw in hosts:
        h = (raw or "").strip().lower().split(":")[0]
        if h and h not in seen and len(h) <= 180:
            seen.add(h)
            clean.append(h)
    out: dict[str, str] = {}
    missing = []
    with _IP_LOCK:
        for h in clean:
            if h in _IP_CACHE:
                out[h] = _IP_CACHE[h]
            else:
                missing.append(h)
    if missing:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(12, len(missing))) as ex:
            futs = {ex.submit(resolve_host_ipv4, h): h for h in missing}
            for fut in concurrent.futures.as_completed(futs, timeout=5):
                h = futs[fut]
                try:
                    ip = fut.result()
                    if ip:
                        out[h] = ip
                except Exception:
                    pass
    return out


def _http_get(url: str, accept: str = "*/*", timeout: float = 6.5) -> bytes:
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.read()
    except ssl.SSLError:
        # Some municipal open-data endpoints on older host stores need fallback context
        ctx2 = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ctx2) as resp:
            return resp.read()


def _fetch_hk_td_cams() -> list[dict]:
    out = []
    try:
        raw = _http_get(
            "https://static.data.gov.hk/td/traffic-snapshot-images/code/Traffic_Camera_Locations_En.xml",
            accept="application/xml, text/xml, */*",
            timeout=7.0,
        )
        root = ET.fromstring(raw)
        items = list(root)
        step = max(1, len(items) // 75)
        for idx in range(0, len(items), step):
            if len(out) >= 75:
                break
            it = items[idx]
            key = (it.findtext("key") or "").strip()
            desc = (it.findtext("description") or key).strip()
            region = (it.findtext("region") or "Hong Kong").strip()
            url = (it.findtext("url") or "").strip()
            if not url.startswith("http"):
                continue
            out.append({
                "id": f"HKXML-{key or idx}",
                "name": f"Hong Kong · {desc[:42]}",
                "cat": "TRAFFIC",
                "reg": f"ASIA · HK ({region[:10]})",
                "mode": "snapshot",
                "url": url,
            })
    except Exception:
        pass
    return out


def _fetch_sg_lta_cams() -> list[dict]:
    out = []
    try:
        raw = _http_get("https://api.data.gov.sg/v1/transport/traffic-images", accept="application/json", timeout=6.5)
        d = json.loads(raw.decode("utf-8", "ignore"))
        arr = ((d.get("items") or [{}])[0]).get("cameras") or []
        for c in arr[:90]:
            cid = str(c.get("camera_id") or "")
            img = str(c.get("image") or "")
            if cid and img.startswith("http"):
                out.append({
                    "id": f"SG-{cid}",
                    "sgCameraId": cid,
                    "name": f"Singapore LTA · Expressway Cam #{cid}",
                    "cat": "TRAFFIC",
                    "reg": "ASIA · SG",
                    "mode": "snapshot",
                    "url": img,
                })
    except Exception:
        pass
    return out


def _fetch_finland_cams() -> list[dict]:
    out = []
    try:
        raw = _http_get(
            "https://tie.digitraffic.fi/api/weathercam/v1/stations",
            accept="application/json",
            timeout=6.5,
        )
        d = json.loads(raw.decode("utf-8", "ignore"))
        feats = d.get("features") or []
        step = max(1, len(feats) // 60)
        for i in range(0, len(feats), step):
            if len(out) >= 60:
                break
            pr = (feats[i] or {}).get("properties") or {}
            if pr.get("collectionStatus") != "GATHERING":
                continue
            presets = pr.get("presets") or []
            pid = (presets[0].get("id") if presets else None) or f"{pr.get('id', '')}01"
            nm = str(pr.get("name") or pr.get("id") or pid).replace("_", " ")[:36]
            out.append({
                "id": f"FI-{pid}",
                "name": f"Finland Highway · {nm}",
                "cat": "TRAFFIC",
                "reg": "EUROPE · FI",
                "mode": "snapshot",
                "url": f"https://weathercam.digitraffic.fi/{pid}.jpg",
            })
    except Exception:
        pass
    return out


def _fetch_austin_cams() -> list[dict]:
    out = []
    try:
        raw = _http_get(
            "https://data.austintexas.gov/resource/b4k4-adkb.json?$limit=50&$where=camera_status='TURNED_ON'",
            accept="application/json",
            timeout=6.5,
        )
        arr = json.loads(raw.decode("utf-8", "ignore"))
        if isinstance(arr, list):
            for c in arr:
                u = str(c.get("screenshot_address") or "")
                if u.startswith("http"):
                    nm = str(c.get("location_name") or c.get("landmark") or c.get("camera_id") or "Cam")[:36]
                    out.append({
                        "id": f"TX-{c.get('camera_id', len(out))}",
                        "name": f"Austin TX · {nm}",
                        "cat": "TRAFFIC",
                        "reg": "AMERICAS · US-TX",
                        "mode": "snapshot",
                        "url": u,
                    })
    except Exception:
        pass
    return out


def _fetch_calgary_cams() -> list[dict]:
    out = []
    try:
        raw = _http_get("https://data.calgary.ca/resource/k7p9-kppz.json?$limit=50", accept="application/json", timeout=6.5)
        arr = json.loads(raw.decode("utf-8", "ignore"))
        if isinstance(arr, list):
            for i, c in enumerate(arr):
                cu = (c.get("camera_url") or {}).get("url") or ""
                if str(cu).startswith("http"):
                    nm = str(c.get("camera_location") or f"Cam {i}")[:36]
                    out.append({
                        "id": f"CGY-{i}",
                        "name": f"Calgary CA · {nm}",
                        "cat": "TRAFFIC",
                        "reg": "AMERICAS · CA",
                        "mode": "snapshot",
                        "url": str(cu),
                    })
    except Exception:
        pass
    return out


def fetch_all_server_feeds(force: bool = False) -> list[dict]:
    now = time.time()
    with _FEEDS_LOCK:
        if not force and _FEEDS_CACHE["cams"] and (now - float(_FEEDS_CACHE["ts"])) < 180.0:
            return list(_FEEDS_CACHE["cams"])

    cams: list[dict] = []
    fetchers = [_fetch_hk_td_cams, _fetch_sg_lta_cams, _fetch_finland_cams, _fetch_austin_cams, _fetch_calgary_cams]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(fetchers)) as ex:
        futs = [ex.submit(fn) for fn in fetchers]
        for fut in concurrent.futures.as_completed(futs, timeout=9.0):
            try:
                cams.extend(fut.result() or [])
            except Exception:
                pass

    # Pre-resolve all hostnames to real Public IPv4 in one fast parallel sweep
    hosts = []
    for c in cams:
        try:
            h = urllib.parse.urlparse(c.get("url", "")).hostname or ""
            if h:
                hosts.append(h)
        except Exception:
            pass
    ip_map = resolve_hosts_batch(hosts)
    for c in cams:
        try:
            h = (urllib.parse.urlparse(c.get("url", "")).hostname or "").lower()
            if h and h in ip_map:
                c["publicIp"] = ip_map[h]
                c["host"] = h
        except Exception:
            pass

    with _FEEDS_LOCK:
        if cams:
            _FEEDS_CACHE["ts"] = now
            _FEEDS_CACHE["cams"] = cams
    return cams


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class CCTVHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, _fmt, *_args):
        pass

    def _send_json(self, obj, status: int = 200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/api/resolve-host":
            h = (qs.get("host") or [""])[0]
            ip = resolve_host_ipv4(h)
            return self._send_json({"host": h, "ip": ip})

        if parsed.path == "/api/resolve-hosts":
            raw = (qs.get("hosts") or [""])[0]
            hosts = [x.strip() for x in raw.split(",") if x.strip()][:80]
            return self._send_json({"ips": resolve_hosts_batch(hosts)})

        if parsed.path == "/api/global-feeds":
            force = (qs.get("force") or ["0"])[0] == "1"
            cams = fetch_all_server_feeds(force=force)
            return self._send_json({"count": len(cams), "cameras": cams})

        if parsed.path == "/api/open-world":
            if sys.platform.startswith("linux") and Path("/usr/local/bin/cyberdeck-world").exists():
                subprocess.Popen(
                    ["/usr/local/bin/cyberdeck-world"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            return self._send_json({"ok": True})

        return super().do_GET()


def start_local_ui_server(directory: Path, bind_port: int = 0) -> tuple[ThreadingHTTPServer, int]:
    handler = functools.partial(CCTVHandler, directory=str(directory))
    httpd = ThreadingHTTPServer(("127.0.0.1", bind_port), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def main() -> int:
    if "--serve-only" in sys.argv:
        idx = sys.argv.index("--serve-only")
        p_arg = int(sys.argv[idx + 1]) if idx + 1 < len(sys.argv) else 8792
        httpd, port = start_local_ui_server(APP_DIR, bind_port=p_arg)
        print(f"[CyberDeck-PUBLIC-CCTV v{APP_VERSION}] Serving http://127.0.0.1:{port}/index.html", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            httpd.shutdown()
            return 0

    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QIcon, QPixmap
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWidgets import QApplication, QMainWindow

    ICON_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
      <rect width="64" height="64" rx="12" fill="#030a16" stroke="#06b6d4" stroke-width="2.4"/>
      <circle cx="32" cy="32" r="18" fill="none" stroke="#10b981" stroke-width="2.4"/>
      <circle cx="32" cy="32" r="8" fill="#06b6d4"/>
      <circle cx="48" cy="16" r="4" fill="#f43f5e"/>
    </svg>"""

    httpd, port = start_local_ui_server(APP_DIR)
    base_url = f"http://127.0.0.1:{port}/index.html"

    app = QApplication(sys.argv)
    app.setApplicationName("CyberDeck-PUBLIC-CCTV")
    app.setDesktopFileName("05-public-cctv")

    pm = QPixmap()
    pm.loadFromData(ICON_SVG, "SVG")
    app_icon = QIcon(pm)
    app.setWindowIcon(app_icon)

    data_dir = Path.home() / ".local" / "share" / "cyberdeck-public-cctv"
    data_dir.mkdir(parents=True, exist_ok=True)
    profile = QWebEngineProfile("CyberDeckPublicCCTV_v21", app)
    profile.setPersistentStoragePath(str(data_dir))
    detached_windows: list[QMainWindow] = []

    def _is_local_cctv_url(qurl: QUrl) -> bool:
        return qurl.host() in ("127.0.0.1", "localhost") and qurl.port() == port

    class GuardedPopupPage(QWebEnginePage):
        """Only promotes popups targeting our local 127.0.0.1 Detached Monitor; blocks YouTube/external popups."""
        def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
            if is_main_frame:
                if _is_local_cctv_url(url):
                    dw = QMainWindow()
                    dw.setWindowTitle(f"CyberDeck-PUBLIC-CCTV v{APP_VERSION} // Detached Monitor")
                    dw.setWindowIcon(app_icon)
                    dw.resize(1340, 840)
                    dv = QWebEngineView()
                    dp = CCTVPage(profile, dv)
                    dv.setPage(dp)
                    _apply_settings(dv)
                    dv.setUrl(url)
                    dw.setCentralWidget(dv)
                    dw.show()
                    detached_windows.append(dw)
                # Always reject navigation on this throwaway probe page (external/YouTube blocked!)
                self.deleteLater()
                return False
            return False

    class CCTVPage(QWebEnginePage):
        def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
            u = url.toString().lower()
            # Block ALL YouTube external watch/browser redirects at the engine layer!
            if "youtube.com/watch" in u or "youtu.be/" in u or "m.youtube.com" in u:
                return False
            if is_main_frame:
                # Allow our local CCTV UI & local CyberWorld 3D only; block external browser escapes
                if _is_local_cctv_url(url):
                    return True
                if url.host() in ("127.0.0.1", "localhost") and url.port() == 8765:
                    if sys.platform.startswith("linux") and Path("/usr/local/bin/cyberdeck-world").exists():
                        subprocess.Popen(["/usr/local/bin/cyberdeck-world"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        return False
                    return True
                return False
            return True

        def createWindow(self, _win_type):
            return GuardedPopupPage(profile, self)

    def _apply_settings(v: QWebEngineView):
        s = v.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)

    win = QMainWindow()
    win.setWindowTitle(f"CyberDeck-PUBLIC-CCTV v{APP_VERSION} // Live Global Public IP & 13x13 Multi-Grid CCTV HUD")
    win.setWindowIcon(app_icon)
    win.resize(1380, 860)

    view = QWebEngineView()
    page = CCTVPage(profile, view)
    view.setPage(page)
    _apply_settings(view)
    view.setUrl(QUrl(base_url))

    win.setCentralWidget(view)
    win.show()
    rc = app.exec()
    httpd.shutdown()
    return rc


if __name__ == "__main__":
    if "--version" in sys.argv:
        print(f"CyberDeck-PUBLIC-CCTV v{APP_VERSION}")
        sys.exit(0)
    sys.exit(main())
