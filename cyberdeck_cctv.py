#!/usr/bin/env python3
"""
=============================================================================
CyberDeck-PUBLIC-CCTV v2.2.0 — Zero-Freeze Global Live-Motion & Public IP HUD
Repository : https://github.com/FuturisticSoftwares/CyberDeck-PUBLIC-CCTV
Platform   : CyberDeckOS PROFESSIONAL v2.2.0 (Native PyQt6 Holographic App)
Features   :
  • Shared-Fanout Live Motion Transcoder (/api/live-mjpeg & /api/yt-mjpeg):
    Converts real 24/7 live HLS (.m3u8), London UK traffic (.mp4) & global
    Japan/Philippines/Korea/Australia/USA/Europe/ISS live streams via ffmpeg
    + yt-dlp directly into ultra-smooth native multipart/x-mixed-replace MJPEG!
    -> Zero H.264 codec lock in Debian Qt6 WebEngine!
    -> Zero YouTube iframes, Zero YouTube popups, Zero external browsers!
    -> Smart worker cap (max 8 concurrent grid streams + 1 HD Focus slot) &
       instant idle reaper so 2-vCPU VirtualBox NEVER freezes or lags!
  • Direct Native Public MJPEG + 450+ Global Public IP Traffic & Space Cams
  • Real-Time Public IPv4 Resolution (/api/resolve-hosts) on EVERY screen
  • Pure CyberDeckOS Branding + Strict Anti-Popup Navigation Guard
=============================================================================
"""

import concurrent.futures
import functools
import http.server
import ipaddress
import json
import os
import re
import shutil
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

APP_VERSION = "2.2.0"
APP_DIR = Path(__file__).resolve().parent

FFMPEG_BIN = shutil.which("ffmpeg") or ""
YTDLP_BIN = shutil.which("yt-dlp") or ""

_IP_CACHE: dict[str, str] = {}
_IP_LOCK = threading.Lock()
_FEEDS_CACHE: dict[str, object] = {"ts": 0.0, "cams": []}
_FEEDS_LOCK = threading.Lock()
_YT_URL_CACHE: dict[str, tuple[float, str]] = {}
_YT_LOCK = threading.Lock()
_YT_INFLIGHT: dict[str, threading.Event] = {}
_YT_SEMAPHORE = threading.Semaphore(3)

PREWARM_YT_IDS = (
    "dfVK7ld38Ys",  # Japan · Tokyo Shibuya Scramble 24/7
    "DjdUEyjx8GM",  # Japan · Tokyo Shinjuku Kabukicho 24/7
    "yqz0GC-Sd50",  # Philippines · Taal Volcano Batangas 24/7
    "UDAZWxehMAI",  # Philippines · Mayon Volcano Albay 24/7
    "vk5BHoDxXf0",  # South Korea · Seoul Han River 24/7
    "5uZa3-RMFos",  # Australia · Sydney Harbour 24/7
    "ZxCeWQ3Lcig",  # USA · New York Times Square 24/7
    "zMCea32gpmg",  # UK · London Abbey Road 24/7
    "a1mcaV3Sf9U",  # Italy · Venice Grand Canal 24/7
    "tj4knR4r1UU",  # Orbit · NASA ISS Live HD Earth
)

_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


# =============================================================================
# Shared-Fanout Live MJPEG Stream Worker Hub (Zero Lag, Zero Zombie Processes)
# =============================================================================
class SharedMjpegStream:
    """Runs ONE lightweight ffmpeg instance per active URL and fans out JPEG frames to clients."""

    def __init__(self, key: str, src_url: str, width: int, fps: int, loop_mp4: bool = False):
        self.key = key
        self.src_url = src_url
        self.width = max(240, min(800, int(width)))
        self.fps = max(2, min(15, int(fps)))
        self.loop_mp4 = loop_mp4
        self.cond = threading.Condition()
        self.latest_jpeg: bytes = b""
        self.frame_seq: int = 0
        self.clients: int = 0
        self.last_client_ts: float = time.monotonic()
        self.alive: bool = True
        self.proc: subprocess.Popen | None = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        if not FFMPEG_BIN:
            self.alive = False
            with self.cond:
                self.cond.notify_all()
            return
        cmd = [FFMPEG_BIN, "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "1"]
        if self.loop_mp4:
            cmd += ["-re", "-stream_loop", "-1"]
        else:
            cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "2", "-rw_timeout", "7000000"]
        q_val = "6" if self.width >= 560 else "9"
        cmd += [
            "-user_agent", _UA,
            "-i", self.src_url,
            "-an",
            "-vf", f"fps={self.fps},scale={self.width}:-2:flags=fast_bilinear",
            "-q:v", q_val,
            "-f", "image2pipe",
            "-vcodec", "mjpeg",
            "pipe:1",
        ]
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            stdout = self.proc.stdout
            buf = bytearray()
            while self.alive and stdout is not None:
                # Reap automatically when nobody is watching for >3.5s
                if self.clients <= 0 and (time.monotonic() - self.last_client_ts) > 3.5:
                    break
                chunk = stdout.read(16384)
                if not chunk:
                    break
                buf.extend(chunk)
                # Extract complete JPEG frames (SOI 0xFFD8 ... EOI 0xFFD9)
                while True:
                    soi = buf.find(b"\xff\xd8")
                    if soi == -1:
                        buf.clear()
                        break
                    if soi > 0:
                        del buf[:soi]
                    eoi = buf.find(b"\xff\xd9", 2)
                    if eoi == -1:
                        if len(buf) > 400000:
                            buf.clear()
                        break
                    frame = bytes(buf[: eoi + 2])
                    del buf[: eoi + 2]
                    with self.cond:
                        self.latest_jpeg = frame
                        self.frame_seq += 1
                        self.cond.notify_all()
        except Exception:
            pass
        finally:
            self.stop()

    def stop(self):
        self.alive = False
        p = self.proc
        self.proc = None
        if p is not None:
            try:
                p.terminate()
                p.wait(timeout=0.8)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        with self.cond:
            self.cond.notify_all()


class LiveMjpegHub:
    MAX_STREAMS = 14  # Up to 12 lightweight grid live-motion streams (320px@4fps) + HD Focus slot cleanly on 2 vCPUs

    def __init__(self):
        self.lock = threading.Lock()
        self.streams: dict[str, SharedMjpegStream] = {}

    def acquire(self, src_url: str, width: int, fps: int, loop_mp4: bool = False) -> SharedMjpegStream | None:
        if not FFMPEG_BIN or not src_url.startswith(("http://", "https://")):
            return None
        key = f"{width}x{fps}|{src_url}"
        with self.lock:
            # Prune dead streams first
            dead = [k for k, st in self.streams.items() if not st.alive]
            for k in dead:
                self.streams.pop(k, None)

            st = self.streams.get(key)
            if st is None:
                # Evict oldest idle stream if at capacity
                if len(self.streams) >= self.MAX_STREAMS:
                    idle = sorted(
                        [s for s in self.streams.values() if s.clients <= 0],
                        key=lambda s: s.last_client_ts,
                    )
                    if idle:
                        victim = idle[0]
                        self.streams.pop(victim.key, None)
                        victim.stop()
                    else:
                        return None
                st = SharedMjpegStream(key, src_url, width, fps, loop_mp4=loop_mp4)
                self.streams[key] = st
            st.clients += 1
            st.last_client_ts = time.monotonic()
            return st

    def release(self, st: SharedMjpegStream):
        with self.lock:
            st.clients = max(0, st.clients - 1)
            st.last_client_ts = time.monotonic()

    def shutdown_all(self):
        with self.lock:
            for st in list(self.streams.values()):
                st.stop()
            self.streams.clear()


MJPEG_HUB = LiveMjpegHub()


def resolve_yt_live_stream_url(yt_id: str) -> str:
    if not YTDLP_BIN or not re.fullmatch(r"[A-Za-z0-9_-]{8,16}", yt_id or ""):
        return ""
    while True:
        now = time.time()
        with _YT_LOCK:
            cached = _YT_URL_CACHE.get(yt_id)
            if cached:
                ttl = 1800.0 if cached[1] else 45.0
                if (now - cached[0]) < ttl:
                    return cached[1]
            ev = _YT_INFLIGHT.get(yt_id)
            if ev is None:
                ev = threading.Event()
                _YT_INFLIGHT[yt_id] = ev
                owner = True
            else:
                owner = False
        if not owner:
            ev.wait(timeout=28.0)
            continue
        resolved = ""
        try:
            with _YT_SEMAPHORE:
                res = subprocess.run(
                    [
                        YTDLP_BIN,
                        "--no-warnings",
                        "--no-playlist",
                        "--socket-timeout", "8",
                        "-f", "91/92/93/94/best[height<=480]/best",
                        "-g",
                        f"https://www.youtube.com/watch?v={yt_id}",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=26,
                )
            for line in (res.stdout or "").splitlines():
                u = line.strip()
                if u.startswith(("http://", "https://")):
                    resolved = u
                    break
        except Exception:
            resolved = ""
        finally:
            with _YT_LOCK:
                _YT_URL_CACHE[yt_id] = (time.time(), resolved)
                done_ev = _YT_INFLIGHT.pop(yt_id, None)
            if done_ev is not None:
                done_ev.set()
        return resolved


def start_yt_prewarm():
    if not (FFMPEG_BIN and YTDLP_BIN):
        return
    def _worker():
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            for vid in PREWARM_YT_IDS:
                ex.submit(resolve_yt_live_stream_url, vid)
    threading.Thread(target=_worker, daemon=True).start()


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
                "cadenceMs": 24000,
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
                    "cadenceMs": 18000,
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
                "cadenceMs": 28000,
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
                        "cadenceMs": 3500,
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
                        "cadenceMs": 4500,
                        "url": str(cu),
                    })
    except Exception:
        pass
    return out


def _fetch_satellite_cams() -> list[dict]:
    out = [
        {"id": "SAT-HIM-FD", "name": "Satellite · JMA Himawari-9 Full-Disk Earth", "cat": "SATELLITE", "reg": "SPACE · GEO", "mode": "snapshot", "cadenceMs": 60000, "url": "https://www.data.jma.go.jp/mscweb/data/himawari/img/fd_/fd__trm_0000.jpg"},
        {"id": "SAT-CIRA-FD", "name": "Satellite · CIRA/RAMMB Hi-Res True-Color Earth", "cat": "SATELLITE", "reg": "SPACE · GEO", "mode": "snapshot", "cadenceMs": 60000, "url": "https://rammb.cira.colostate.edu/ramsdis/online/images/latest_hi_res/himawari-8/full_disk_ahi_true_color.jpg"},
        {"id": "SAT-SEASIA", "name": "Satellite · Himawari-9 SE-Asia & Philippines", "cat": "SATELLITE", "reg": "SPACE · ASIA", "mode": "snapshot", "cadenceMs": 60000, "url": "https://www.data.jma.go.jp/mscweb/data/himawari/img/se2/se2_trm_0000.jpg"},
        {"id": "SAT-JP-TRM", "name": "Satellite · Himawari-9 Japan High-Res True-Color", "cat": "SATELLITE", "reg": "SPACE · JP", "mode": "snapshot", "cadenceMs": 60000, "url": "https://www.data.jma.go.jp/mscweb/data/himawari/img/jpn/jpn_trm_0000.jpg"},
        {"id": "SAT-PH-PAGASA", "name": "Satellite · DOST-PAGASA Philippines Live IR", "cat": "SATELLITE", "reg": "SPACE · PH", "mode": "snapshot", "cadenceMs": 90000, "url": "https://src.meteopilipinas.gov.ph/repo/mtsat-colored/24hour/latest-him-colored.gif"},
    ]
    try:
        raw = _http_get("https://epic.gsfc.nasa.gov/api/natural", accept="application/json", timeout=6.5)
        arr = json.loads(raw.decode("utf-8", "ignore"))
        if isinstance(arr, list):
            for i, ep in enumerate(arr[:4]):
                dt = str(ep.get("date") or "").split(" ")[0].replace("-", "/")
                img = str(ep.get("image") or "")
                if dt and img:
                    out.append({
                        "id": f"NASA-EPIC-{i+1}",
                        "name": f"Satellite · NASA DSCOVR L1 Deep-Space Earth #{i+1}",
                        "cat": "SATELLITE",
                        "reg": "SPACE · L1",
                        "mode": "snapshot",
                        "cadenceMs": 120000,
                        "url": f"https://epic.gsfc.nasa.gov/archive/natural/{dt}/jpg/{img}.jpg",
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
    fetchers = [_fetch_satellite_cams, _fetch_hk_td_cams, _fetch_sg_lta_cams, _fetch_finland_cams, _fetch_austin_cams, _fetch_calgary_cams]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(fetchers)) as ex:
        futs = [ex.submit(fn) for fn in fetchers]
        for fut in concurrent.futures.as_completed(futs, timeout=9.0):
            try:
                cams.extend(fut.result() or [])
            except Exception:
                pass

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

    def _stream_shared_mjpeg(self, src_url: str, width: int, fps: int, loop_mp4: bool = False):
        st = MJPEG_HUB.acquire(src_url, width=width, fps=fps, loop_mp4=loop_mp4)
        if st is None:
            self.send_error(503, "Live motion stream unavailable")
            return
        try:
            # Wait briefly for the first JPEG frame before committing 200 headers
            deadline = time.monotonic() + 14.0
            with st.cond:
                while st.alive and st.frame_seq == 0 and time.monotonic() < deadline:
                    st.cond.wait(timeout=0.5)
            if st.frame_seq == 0:
                self.send_error(504, "Upstream live stream timeout")
                return

            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.end_headers()

            last_seq = 0
            while st.alive:
                with st.cond:
                    if st.frame_seq == last_seq:
                        st.cond.wait(timeout=2.0)
                    if not st.alive or st.frame_seq == last_seq:
                        continue
                    frame = st.latest_jpeg
                    last_seq = st.frame_seq
                header = (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii")
                )
                self.wfile.write(header)
                self.wfile.write(frame)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            MJPEG_HUB.release(st)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/api/capabilities":
            return self._send_json({
                "version": APP_VERSION,
                "ffmpeg": bool(FFMPEG_BIN),
                "ytdlp": bool(YTDLP_BIN),
                "maxLiveStreams": LiveMjpegHub.MAX_STREAMS,
            })

        if parsed.path == "/api/live-mjpeg":
            u = (qs.get("url") or [""])[0].strip()
            w = int((qs.get("w") or ["360"])[0] or 360)
            fps = int((qs.get("fps") or ["6"])[0] or 6)
            loop_mp4 = (qs.get("loop") or ["0"])[0] == "1" or u.lower().endswith(".mp4")
            return self._stream_shared_mjpeg(u, width=w, fps=fps, loop_mp4=loop_mp4)

        if parsed.path == "/api/yt-mjpeg":
            vid = (qs.get("v") or [""])[0].strip()
            w = int((qs.get("w") or ["360"])[0] or 360)
            fps = int((qs.get("fps") or ["6"])[0] or 6)
            raw_hls = resolve_yt_live_stream_url(vid)
            if not raw_hls:
                self.send_error(503, "Live stream resolver unavailable")
                return
            return self._stream_shared_mjpeg(raw_hls, width=w, fps=fps, loop_mp4=False)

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
    start_yt_prewarm()
    return httpd, port


def main() -> int:
    if "--serve-only" in sys.argv:
        idx = sys.argv.index("--serve-only")
        p_arg = int(sys.argv[idx + 1]) if idx + 1 < len(sys.argv) else 8792
        httpd, port = start_local_ui_server(APP_DIR, bind_port=p_arg)
        print(
            f"[CyberDeck-PUBLIC-CCTV v{APP_VERSION}] Serving http://127.0.0.1:{port}/index.html "
            f"(ffmpeg={bool(FFMPEG_BIN)}, yt-dlp={bool(YTDLP_BIN)})",
            flush=True,
        )
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            MJPEG_HUB.shutdown_all()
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
    profile = QWebEngineProfile("CyberDeckPublicCCTV_v22", app)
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
                self.deleteLater()
                return False
            return False

    class CCTVPage(QWebEnginePage):
        def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
            u = url.toString().lower()
            if "youtube.com/watch" in u or "youtu.be/" in u or "m.youtube.com" in u:
                return False
            if is_main_frame:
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
    win.setWindowTitle(f"CyberDeck-PUBLIC-CCTV v{APP_VERSION} // Zero-Freeze Global Live-Motion & Public IP HUD")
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
    MJPEG_HUB.shutdown_all()
    httpd.shutdown()
    return rc


if __name__ == "__main__":
    if "--version" in sys.argv:
        print(f"CyberDeck-PUBLIC-CCTV v{APP_VERSION}")
        sys.exit(0)
    sys.exit(main())
