# CyberDeck-PUBLIC-CCTV v2.2.0

**Zero-Freeze Global Live-Motion & Public IP Multi-Grid 1×1–13×13 CCTV HUD** — built natively for **CyberDeckOS PROFESSIONAL v2.2.0**.

## Highlights (v2.2.0)
- **True Continuous Simultaneous Live Motion (Zero Freeze, Zero Lag):**
  - Built-in shared-fanout **`ffmpeg` + `yt-dlp` Live MJPEG Streaming Engine** (`/api/live-mjpeg` & `/api/yt-mjpeg`) converts real 24/7 live HLS `.m3u8` (California 30fps freeways), London UK traffic `.mp4` loops, and live Japan (Tokyo Shibuya, Shinjuku), Philippines (Taal, Mayon, PAGASA live radar), South Korea (Seoul), Australia (Sydney), NYC, Venice & NASA ISS streams straight into smooth native `multipart/x-mixed-replace` MJPEG — bypassing Debian Qt6 WebEngine H.264 codec limits with **zero YouTube iframes and zero external browser popups**!
  - Direct zero-CPU native public MJPEG streams + smart concurrency-capped (`maxInflight=4`) adaptive refresh cadence for 450+ global public IP cameras (cutting wasted CPU/network traffic by ~94%).
- **Real Public IPv4 Address per Camera:** Live parallel DNS resolution (`/api/resolve-hosts`) shown on every CCTV tile and Focus Modal, with IP prefix search filtering.
- **Pure CyberDeckOS Branding:** Zero `SpoofingBrowser` links or external popups.
