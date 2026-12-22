#!/usr/bin/env python3
"""
=============================================================================
CyberDeck-PUBLIC-CCTV v2.0.0 — SpoofingBrowser Multi-Grid 1x1 to 13x13 HUD
Repository : https://github.com/FuturisticSoftwares/CyberDeck-PUBLIC-CCTV
Platform   : CyberDeckOS PROFESSIONAL v2.2.0 (Native PyQt6 Holographic App)
Features   :
  • Exact SpoofingBrowser Live International CCTV HUD & Circuit Focus Frame
    (fs-square-frame.png) running natively inside CyberDeckOS.iso!
  • Configurable 1x1 up to 13x13 (169 simultaneous cells) Matrix Wall
  • Auto-Discovered Global Traffic & Municipal IP CCTVs (Singapore LTA,
    California Caltrans 7 districts 30fps HLS, Hong Kong TD, Finland
    Digitraffic, Austin TX, Calgary CA, Estonia, Iceland) + 24/7 Public
    Webcams, Volcanoes, Deep-Space/NASA/NOAA/Himawari-9 + Authorized Local IP
  • Built-In Loopback HTTP Server (127.0.0.1 ephemeral port) for zero CORS /
    localStorage / HLS / Circuit HUD asset issues + Multi-Monitor Detach!
=============================================================================
"""

import functools
import http.server
import os
import socketserver
import sys
import threading
from pathlib import Path

if sys.platform.startswith("linux") and not os.environ.get("QT_QPA_PLATFORM"):
    if os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"

APP_VERSION = "2.0.0"
APP_DIR = Path(__file__).resolve().parent


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, _fmt, *_args):
        pass


def start_local_ui_server(directory: Path) -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(QuietHandler, directory=str(directory))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def main() -> int:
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
    profile = QWebEngineProfile("CyberDeckPublicCCTV_v2", app)
    profile.setPersistentStoragePath(str(data_dir))
    detached_windows: list[QMainWindow] = []

    class CCTVPage(QWebEnginePage):
        def createWindow(self, _win_type):
            dw = QMainWindow()
            dw.setWindowTitle(f"CyberDeck-PUBLIC-CCTV v{APP_VERSION} // Detached Monitor")
            dw.setWindowIcon(app_icon)
            dw.resize(1340, 840)
            dv = QWebEngineView()
            dp = CCTVPage(profile, dv)
            dv.setPage(dp)
            _apply_settings(dv)
            dw.setCentralWidget(dv)
            dw.show()
            detached_windows.append(dw)
            return dp

    def _apply_settings(v: QWebEngineView):
        s = v.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)

    win = QMainWindow()
    win.setWindowTitle(f"CyberDeck-PUBLIC-CCTV v{APP_VERSION} // Live International 13x13 Multi-Grid CCTV & Traffic HUD")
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
